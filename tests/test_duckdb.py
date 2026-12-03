"""Tests for the DuckDB loader. No Snowflake, no network needed.

Run from the repo root:
    python -m pytest tests/ -v

The DuckDB tests build a tiny in-memory database from the committed
10-row hospital fixture and a small synthetic taxi Parquet file, then
check the loader writes the RAW tables the dbt models expect.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from load_duckdb import load_hospital, load_taxi  # noqa: E402
from load_hospital_prices import parse_mrf_csv  # noqa: E402

duckdb = pytest.importorskip("duckdb")

REPO = os.path.join(os.path.dirname(__file__), "..")
SAMPLE = os.path.join(REPO, "data", "samples", "hospital_charges_sample.csv")
ZONES = os.path.join(REPO, "data", "taxi_zone_lookup.csv")


def test_load_hospital_fixture_into_duckdb():
    hospital, charges = parse_mrf_csv(SAMPLE, ein="475297151")
    assert len(charges) == 10
    con = duckdb.connect()
    try:
        hosp, chg = load_hospital(con, hospital, charges)
        assert hosp == 1
        assert chg == 10
        row = con.execute(
            "SELECT hospital_name, hospital_ein, file_last_updated_on "
            "FROM raw.hospitals").fetchone()
        assert row[0].startswith("West Tennessee Healthcare")
        assert row[1] == "475297151"
        assert str(row[2]) == "2026-01-01"
        n = con.execute(
            "SELECT count(*) FROM raw.hospital_standard_charges "
            "WHERE code_type = 'RC'").fetchone()[0]
        assert n == 10
        # Charges are stored as text in RAW, exactly like the Snowflake load.
        # This fixture's 10 rows are all payer rows: gross_charge is empty
        # in the file, so it lands as NULL (empty string -> null), while
        # negotiated_dollar is stored as the text '970' etc.
        assert con.execute(
            "SELECT count(*) FROM raw.hospital_standard_charges "
            "WHERE gross_charge IS NULL").fetchone()[0] == 10
        assert con.execute(
            "SELECT count(*) FROM raw.hospital_standard_charges "
            "WHERE negotiated_dollar IS NOT NULL").fetchone()[0] == 10
        coltype = [r for r in con.execute(
            "DESCRIBE raw.hospital_standard_charges").fetchall()
            if r[0] == "gross_charge"][0][1]
        assert coltype == "VARCHAR"
    finally:
        con.close()


def test_load_taxi_into_duckdb(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    # Tiny synthetic slice with the same columns / casing as the real file,
    # including Jan-2024 `Airport_fee`.
    table = pa.table({
        "VendorID": [2, 1],
        "tpep_pickup_datetime": ["2024-01-01 00:00:00", "2024-01-01 01:00:00"],
        "tpep_dropoff_datetime": ["2024-01-01 00:10:00", "2024-01-01 01:20:00"],
        "passenger_count": [1, 2],
        "trip_distance": [1.5, 3.0],
        "RatecodeID": [1, 1],
        "store_and_fwd_flag": ["N", "N"],
        "PULocationID": [161, 236],
        "DOLocationID": [237, 161],
        "payment_type": [1, 2],
        "fare_amount": [10.0, 15.0],
        "extra": [1.0, 1.0],
        "mta_tax": [0.5, 0.5],
        "tip_amount": [2.0, 0.0],
        "tolls_amount": [0.0, 0.0],
        "improvement_surcharge": [1.0, 1.0],
        "total_amount": [15.5, 18.5],
        "congestion_surcharge": [2.5, 2.5],
        "Airport_fee": [0.0, 0.0],
    })
    path = str(tmp_path / "yellow_tripdata_2024-01.parquet")
    pq.write_table(table, path)

    con = duckdb.connect()
    try:
        trips, zones = load_taxi(con, path, ZONES)
        assert trips == 2
        assert zones == 265
        assert con.execute(
            "SELECT count(*) FROM raw.yellow_tripdata_2024_01").fetchone()[0] == 2
        # DuckDB keeps the source column name; the staging model reads it
        # case-insensitively as airport_fee.
        cols = [r[1] for r in con.execute(
            "PRAGMA table_info('raw.yellow_tripdata_2024_01')").fetchall()]
        assert "Airport_fee" in cols
    finally:
        con.close()


def test_load_duckdb_arg_parsing():
    from load_duckdb import parse_args

    args = parse_args(["--dry-run", "--only", "taxi", "--limit", "100"])
    assert args.dry_run is True
    assert args.only == "taxi"
    assert args.limit == 100
    assert args.db.endswith("public_data.duckdb")
