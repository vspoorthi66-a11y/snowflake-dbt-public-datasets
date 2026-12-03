"""Load both public datasets into a local DuckDB file — NO Snowflake needed.

This is the no-account path for the snowflake-dbt-public-datasets project.
It loads exactly the same slices the Snowflake loaders load, into the same
RAW table names, so the dbt models run unchanged on either warehouse
(see dbt_project/macros/cross_adapter.sql for the two SQL differences):

  * NYC yellow taxi, Jan 2024 — 2,964,624 rows, 19 cols
    https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2024-01.parquet
  * NYC taxi zone lookup — 265 zones (committed copy data/taxi_zone_lookup.csv)
  * CMS hospital price transparency, Tall CSV v3.0 — West Tennessee
    Healthcare Rehabilitation Hospital Jackson, 50,330 charge rows.
    Parsed in Python with scripts/load_hospital_prices.py:parse_mrf_csv
    because the file has a 2-row metadata header before the charge header
    and is Windows-1252 encoded (see DATASETS.md).

The DuckDB file is created at duckdb/public_data.duckdb (repo root).
The filename matters: DuckDB names its catalog after the file stem, so
the dbt sources (database PUBLIC_DATA, schema RAW) resolve against it
unchanged. Run dbt with `--target duckdb` afterwards.

No credentials of any kind are used or needed. Downloaded files go to a
temp dir and are NOT committed (see .gitignore).

Usage (from the repo root):
    python scripts/load_duckdb.py                 # load everything
    python scripts/load_duckdb.py --only taxi     # taxi trips + zones only
    python scripts/load_duckdb.py --only hospital # hospital prices only
    python scripts/load_duckdb.py --limit 10000   # first N rows of each
    python scripts/load_duckdb.py --dry-run       # download + parse, no writes
    python scripts/load_duckdb.py --db /tmp/my.duckdb
"""

import argparse
import datetime
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import download  # noqa: E402
from load_hospital_prices import DEFAULT_EIN, DEFAULT_URL, parse_mrf_csv  # noqa: E402
from load_nyc_taxi import TRIP_URL, ZONES_URL  # noqa: E402

REPO = os.path.join(os.path.dirname(__file__), "..")
DEFAULT_DB = os.path.normpath(os.path.join(REPO, "duckdb", "public_data.duckdb"))
DEFAULT_ZONES = os.path.join(REPO, "data", "taxi_zone_lookup.csv")

# RAW table columns, in the same order as snowflake/setup.sql.
# All hospital charge values are VARCHAR on purpose (the source mixes
# numbers, percentages and algorithm text); dbt staging casts with
# try_cast / try_to_number.
CHARGE_COLUMNS = [
    "hospital_name", "hospital_ein", "description", "code", "code_type",
    "modifiers", "setting", "drug_unit_of_measurement",
    "drug_type_of_measurement", "gross_charge", "discounted_cash_price",
    "payer_name", "plan_name", "negotiated_dollar",
    "negotiated_percentage", "negotiated_algorithm", "median_amount",
    "p10_amount", "p90_amount", "charge_count", "charge_methodology",
    "deidentified_min_charge", "deidentified_max_charge",
    "additional_generic_notes", "file_last_updated_on",
]
HOSPITAL_COLUMNS = [
    "hospital_name", "hospital_ein", "location_name", "hospital_address",
    "license_number", "file_version", "file_last_updated_on",
    "attester_name",
]
DATE_COLUMNS = {"file_last_updated_on"}


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default=DEFAULT_DB,
                   help="DuckDB file to create (default: duckdb/public_data.duckdb).")
    p.add_argument("--only", choices=["taxi", "hospital"], default=None,
                   help="Load only one dataset.")
    p.add_argument("--file", help="Local taxi Parquet file (skips the download).")
    p.add_argument("--url", default=TRIP_URL, help="Taxi Parquet URL to download.")
    p.add_argument("--zones-file", default=DEFAULT_ZONES,
                   help="Local taxi_zone_lookup.csv (default: committed copy).")
    p.add_argument("--skip-zones", action="store_true",
                   help="Do not load the zone lookup table.")
    p.add_argument("--hospital-file", help="Local hospital standard-charges CSV.")
    p.add_argument("--hospital-url", default=DEFAULT_URL,
                   help="Hospital MRF CSV URL to download.")
    p.add_argument("--ein", default=None,
                   help="Hospital EIN (defaults to the leading number in the MRF filename).")
    p.add_argument("--limit", type=int, default=None,
                   help="Load only the first N rows of each dataset.")
    p.add_argument("--dry-run", action="store_true",
                   help="Download + parse the files and print what would be loaded, "
                        "but do not create or write the DuckDB file.")
    return p.parse_args(argv)


def _to_date(value):
    """'2026-01-01' -> datetime.date, '' / None -> None."""
    if not value:
        return None
    return datetime.date.fromisoformat(value)


def _row_values(row, columns):
    values = []
    for c in columns:
        v = row.get(c) or None
        values.append(_to_date(v) if c in DATE_COLUMNS else v)
    return values


def load_taxi(con, trip_path, zones_path, limit=None):
    """Load the taxi Parquet + zone lookup into RAW. Returns row counts."""
    import pyarrow.parquet as pq

    table = pq.read_table(trip_path)
    total = table.num_rows
    print(f"Trips file: {total:,} rows, {len(table.column_names)} columns")
    if limit is not None and limit < total:
        print(f"--limit {limit}: loading {limit:,} rows")

    # read_parquet keeps the source column names (incl. Jan-2024 `Airport_fee`);
    # DuckDB matches them case-insensitively, same as the staging model.
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    con.execute(
        "CREATE OR REPLACE TABLE raw.yellow_tripdata_2024_01 AS "
        "SELECT * FROM read_parquet(?)", [trip_path])
    if limit is not None:
        # read_parquet loaded everything; trim to the limit the same way
        # the Snowflake loader's --limit does (first N rows of the file).
        con.execute(
            "CREATE OR REPLACE TABLE raw.yellow_tripdata_2024_01 AS "
            "SELECT * FROM raw.yellow_tripdata_2024_01 LIMIT ?", [limit])
    trips = con.execute("SELECT count(*) FROM raw.yellow_tripdata_2024_01").fetchone()[0]

    zones = 0
    if zones_path:
        con.execute(
            "CREATE OR REPLACE TABLE raw.taxi_zones AS "
            "SELECT * FROM read_csv(?, header = true)", [zones_path])
        zones = con.execute("SELECT count(*) FROM raw.taxi_zones").fetchone()[0]
    print(f"  RAW.YELLOW_TRIPDATA_2024_01: {trips:,} rows")
    print(f"  RAW.TAXI_ZONES: {zones:,} rows")
    return trips, zones


def load_hospital(con, hospital, charges):
    """Insert one parsed MRF into RAW. Returns (hospital rows, charge rows).

    Charges go in via a Parquet bulk load, not executemany: on this VM
    DuckDB's Python executemany inserted only ~30 rows/sec (15,832 of
    50,330 rows in ~9 minutes before it was stopped), while writing the
    parsed rows to Parquet and doing CREATE TABLE ... AS SELECT FROM
    read_parquet takes seconds. The 1-row HOSPITALS insert stays as
    executemany — that one is fast.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    con.execute(
        "CREATE OR REPLACE TABLE raw.hospitals ("
        "hospital_name VARCHAR, hospital_ein VARCHAR, location_name VARCHAR, "
        "hospital_address VARCHAR, license_number VARCHAR, file_version VARCHAR, "
        "file_last_updated_on DATE, attester_name VARCHAR)")
    placeholders = ", ".join(["?"] * len(HOSPITAL_COLUMNS))
    con.execute(
        f"INSERT INTO raw.hospitals ({', '.join(HOSPITAL_COLUMNS)}) "
        f"VALUES ({placeholders})",
        _row_values(hospital, HOSPITAL_COLUMNS))

    # Bulk path: parsed rows -> Parquet (all VARCHAR except the DATE column)
    # -> CREATE TABLE AS SELECT. Column order matches CHARGE_COLUMNS.
    import tempfile
    fields = [
        pa.field(c, pa.date32() if c in DATE_COLUMNS else pa.string())
        for c in CHARGE_COLUMNS
    ]
    arrays = []
    for c in CHARGE_COLUMNS:
        vals = [_row_values(r, [c])[0] for r in charges]
        arrays.append(pa.array(vals, type=pa.date32() if c in DATE_COLUMNS else pa.string()))
    table = pa.Table.from_arrays(arrays, schema=pa.schema(fields))
    tmp = tempfile.NamedTemporaryFile(suffix=".parquet", delete=False)
    pq.write_table(table, tmp.name)
    tmp.close()
    con.execute(
        "CREATE OR REPLACE TABLE raw.hospital_standard_charges AS "
        "SELECT * FROM read_parquet(?)", [tmp.name])
    os.unlink(tmp.name)
    hosp = con.execute("SELECT count(*) FROM raw.hospitals").fetchone()[0]
    chg = con.execute("SELECT count(*) FROM raw.hospital_standard_charges").fetchone()[0]
    print(f"  RAW.HOSPITALS: {hosp:,} row(s)")
    print(f"  RAW.HOSPITAL_STANDARD_CHARGES: {chg:,} rows")
    return hosp, chg


def main(argv=None):
    args = parse_args(argv)
    tmpdir = tempfile.mkdtemp(prefix="duckdb_load_")
    load_taxi_flag = args.only in (None, "taxi")
    load_hosp_flag = args.only in (None, "hospital")

    trip_path = zones_path = None
    if load_taxi_flag:
        trip_path = args.file or download(
            args.url, os.path.join(tmpdir, "yellow_tripdata_2024-01.parquet"))
        zones_path = None if args.skip_zones else args.zones_file

    hospital = charges = None
    if load_hosp_flag:
        # Keep the URL's filename: parse_mrf_csv derives the EIN from it.
        hosp_path = args.hospital_file or download(
            args.hospital_url,
            os.path.join(tmpdir, os.path.basename(args.hospital_url)))
        hospital, charges = parse_mrf_csv(hosp_path, ein=args.ein)
        total = len(charges)
        if args.limit is not None:
            charges = charges[: args.limit]
        print(f"Hospital: {hospital.get('hospital_name')}")
        print(f"  EIN: {hospital.get('hospital_ein')}, file version: "
              f"{hospital.get('file_version')}, last updated: "
              f"{hospital.get('file_last_updated_on')}")
        print(f"Charge rows in file: {total:,}; loading: {len(charges):,}")

    if args.dry_run:
        print(f"\n--dry-run: would write DuckDB file {args.db}; nothing created.")
        return 0

    import duckdb

    os.makedirs(os.path.dirname(os.path.abspath(args.db)), exist_ok=True)
    con = duckdb.connect(args.db)
    try:
        if load_taxi_flag:
            load_taxi(con, trip_path, zones_path, limit=args.limit)
        if load_hosp_flag:
            load_hospital(con, hospital, charges)
        print(f"\nLoaded into {args.db}")
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
