"""Tests for the dataset loaders. No Snowflake connection needed.

Run from the repo root:
    python -m pytest tests/ -v
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

from load_hospital_prices import (  # noqa: E402
    COLUMN_MAP,
    ein_from_filename,
    insert_sql,
    parse_mrf_csv,
)
from load_nyc_taxi import copy_trips_sql, parse_args  # noqa: E402

REPO = os.path.join(os.path.dirname(__file__), "..")
SAMPLE = os.path.join(REPO, "data", "samples", "hospital_charges_sample.csv")


def test_parse_sample_mrf():
    hospital, charges = parse_mrf_csv(SAMPLE)
    assert hospital["hospital_name"].startswith("West Tennessee Healthcare")
    assert hospital["hospital_ein"] == ""  # fixture filename has no EIN prefix
    assert hospital["file_version"] == "3.0.0"
    assert hospital["file_last_updated_on"] == "2026-01-01"
    assert hospital["license_number"] == "188"
    assert len(charges) == 10
    row = charges[0]
    assert row["description"] == "Inpatient Rehab Per Diem Level 1"
    assert row["code"] == "118; 120; 128; 138; 148; 158"
    assert row["code_type"] == "RC"
    assert row["setting"] == "inpatient"
    assert row["payer_name"] == "AETNA"
    assert row["negotiated_dollar"] == "970"
    assert row["deidentified_min_charge"] == "416.15"


def test_parse_mrf_with_explicit_ein():
    hospital, _ = parse_mrf_csv(SAMPLE, ein="475297151")
    assert hospital["hospital_ein"] == "475297151"


def test_ein_from_filename():
    assert ein_from_filename("475297151_West-Tennessee_standardcharges.csv") == "475297151"
    assert ein_from_filename("hospital_charges_sample.csv") == ""


def test_parse_mrf_rejects_bad_layout(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("description,code\nfoo,123\n", encoding="utf-8")
    try:
        parse_mrf_csv(str(bad))
    except ValueError as e:
        assert "Unexpected file layout" in str(e)
    else:
        raise AssertionError("expected ValueError for a file without the metadata header")


def test_column_map_covers_charge_header():
    # Every column in the verified Tall CSV v3 header (DATASETS.md) maps somewhere.
    expected = {
        "description", "code|1", "code|1|type", "modifiers", "setting",
        "drug_unit_of_measurement", "drug_type_of_measurement",
        "standard_charge|gross", "standard_charge|discounted_cash",
        "payer_name", "plan_name", "standard_charge|negotiated_dollar",
        "standard_charge|negotiated_percentage",
        "standard_charge|negotiated_algorithm", "median_amount",
        "10th_percentile", "90th_percentile", "count",
        "standard_charge|methodology", "standard_charge|min",
        "standard_charge|max", "additional_generic_notes",
    }
    assert set(COLUMN_MAP) == expected


def test_insert_sql_uses_placeholders():
    sql = insert_sql("PUBLIC_DATA.RAW.HOSPITALS", ["hospital_name", "hospital_ein"])
    assert sql.startswith("INSERT INTO PUBLIC_DATA.RAW.HOSPITALS")
    assert sql.count("%s") == 2


def test_taxi_copy_sql_references_stage_file():
    sql = copy_trips_sql("yellow_tripdata_2024-01.parquet")
    assert "@PUBLIC_DATA.RAW.PUBLIC_STAGE/yellow_tripdata_2024-01.parquet" in sql
    assert "MATCH_BY_COLUMN_NAME" in sql


def test_taxi_arg_parsing():
    args = parse_args(["--dry-run", "--limit", "1000"])
    assert args.dry_run is True
    assert args.limit == 1000
    assert args.url.startswith("https://d37ci6vzurychx.cloudfront.net/")


def test_profiles_example_has_no_real_credentials():
    path = os.path.join(REPO, "dbt_project", "profiles.yml.example")
    text = open(path, encoding="utf-8").read()
    assert "env_var('SNOWFLAKE_ACCOUNT')" in text
    assert "env_var('SNOWFLAKE_PASSWORD')" in text
    # No literal account / password values.
    assert "xy12345" not in text
    assert "password:" not in text.lower().replace("password: \"{{", "")
