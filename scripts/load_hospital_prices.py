"""Load a CMS hospital price transparency file (Tall CSV v3.0) into Snowflake RAW.

Default file: West Tennessee Healthcare Rehabilitation Hospital Jackson,
a partnership with Encompass Health (Jackson, TN).
URL: https://edge.sitecorecloud.io/encompasshee178-encompasshed9db-prodb258-07da/media/Project/EncompassHealth/encompasshealth/Files/1-price-transparency/475297151_West-Tennessee-Healthcare-Rehabilitation-Hospital-Jackson-a-partnership-with-Encompass-Health_standardcharges.csv
Verified: 50,330 charge rows, 22 columns, 7.5 MB, schema v3.0.0,
last_updated_on 2026-01-01 (see DATASETS.md).

Why this loader parses the CSV in Python instead of a plain COPY INTO:
the file has a 2-row metadata header (header row + values row) BEFORE the
charge header row, so COPY with SKIP_HEADER=1 would misread it. The parser
below splits the file into:
  * a 1-row hospital record  -> RAW.HOSPITALS
  * the charge rows           -> RAW.HOSPITAL_STANDARD_CHARGES

Other quirks handled: the file is Windows-1252 encoded (a UTF-8 read fails);
`code|1` often holds several codes joined by ';' (kept whole); the
hospital EIN is NOT in the file — it is the leading number in the
filename (475297151), so --ein defaults to that and can be overridden.

Credentials come from env vars only (see scripts/common.py).
No Snowflake connection is made in --dry-run mode.

Usage:
    python scripts/load_hospital_prices.py --dry-run
    python scripts/load_hospital_prices.py --limit 1000
    python scripts/load_hospital_prices.py --url <another-hospital-mrf-url> --ein 123456789
    python scripts/load_hospital_prices.py --file ./my_hospital_standardcharges.csv
"""

import argparse
import csv
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import connect, download  # noqa: E402

DEFAULT_URL = (
    "https://edge.sitecorecloud.io/encompasshee178-encompasshed9db-prodb258-07da"
    "/media/Project/EncompassHealth/encompasshealth/Files/1-price-transparency/"
    "475297151_West-Tennessee-Healthcare-Rehabilitation-Hospital-Jackson"
    "-a-partnership-with-Encompass-Health_standardcharges.csv"
)
DEFAULT_EIN = "475297151"

CHARGES_TABLE = "PUBLIC_DATA.RAW.HOSPITAL_STANDARD_CHARGES"
HOSPITALS_TABLE = "PUBLIC_DATA.RAW.HOSPITALS"
BATCH_SIZE = 1000

# CMS Tall CSV v3 header -> RAW table column (lowercase, as in setup.sql).
COLUMN_MAP = {
    "description": "description",
    "code|1": "code",
    "code|1|type": "code_type",
    "modifiers": "modifiers",
    "setting": "setting",
    "drug_unit_of_measurement": "drug_unit_of_measurement",
    "drug_type_of_measurement": "drug_type_of_measurement",
    "standard_charge|gross": "gross_charge",
    "standard_charge|discounted_cash": "discounted_cash_price",
    "payer_name": "payer_name",
    "plan_name": "plan_name",
    "standard_charge|negotiated_dollar": "negotiated_dollar",
    "standard_charge|negotiated_percentage": "negotiated_percentage",
    "standard_charge|negotiated_algorithm": "negotiated_algorithm",
    "median_amount": "median_amount",
    "10th_percentile": "p10_amount",
    "90th_percentile": "p90_amount",
    "count": "charge_count",
    "standard_charge|methodology": "charge_methodology",
    "standard_charge|min": "deidentified_min_charge",
    "standard_charge|max": "deidentified_max_charge",
    "additional_generic_notes": "additional_generic_notes",
}

# Metadata header (row 0) -> HOSPITALS column. The license column header
# is `license_number|TN` (state varies by hospital), matched by prefix.
META_MAP = {
    "hospital_name": "hospital_name",
    "location_name": "location_name",
    "hospital_address": "hospital_address",
    "version": "file_version",
    "last_updated_on": "file_last_updated_on",
    "attester_name": "attester_name",
}


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--file", help="Local standard-charges CSV (skips the download).")
    p.add_argument("--url", default=DEFAULT_URL, help="MRF CSV URL to download.")
    p.add_argument("--ein", default=None,
                   help="Hospital EIN. Defaults to the leading number in the filename.")
    p.add_argument("--limit", type=int, default=None,
                   help="Load only the first N charge rows (trial-friendly).")
    p.add_argument("--dry-run", action="store_true",
                   help="Download + parse the file and print a summary, but do not connect to Snowflake.")
    return p.parse_args(argv)


def ein_from_filename(path):
    """EIN is the leading digits of the MRF filename, e.g. 475297151_....csv."""
    m = re.match(r"(\d+)_", os.path.basename(path))
    return m.group(1) if m else ""


def parse_mrf_csv(path, ein=None):
    """Parse a CMS Tall CSV MRF.

    Returns (hospital: dict, charges: list[dict]).
    Raises ValueError if the expected 2-row metadata header + charge
    header structure is not found.
    """
    with open(path, newline="", encoding="cp1252", errors="replace") as f:
        rows = list(csv.reader(f))

    if len(rows) < 3 or rows[0][0] != "hospital_name" or rows[2][0] != "description":
        raise ValueError(
            "Unexpected file layout: expected row 0 = hospital metadata header, "
            "row 1 = metadata values, row 2 = charge header starting with "
            "'description'. Got first cells: "
            + repr([r[0] if r else "" for r in rows[:3]])
        )

    meta_header, meta_values = rows[0], rows[1]
    hospital = {}
    for header, value in zip(meta_header, meta_values):
        if header in META_MAP:
            hospital[META_MAP[header]] = value
        elif header.startswith("license_number"):
            hospital["license_number"] = value
    hospital["hospital_ein"] = ein or ein_from_filename(path)

    charge_header = rows[2]
    charges = []
    for raw in rows[3:]:
        if not raw or not any(c.strip() for c in raw):
            continue
        row = {"hospital_name": hospital.get("hospital_name", ""),
               "hospital_ein": hospital.get("hospital_ein", ""),
               "file_last_updated_on": hospital.get("file_last_updated_on", "")}
        for header, value in zip(charge_header, raw):
            if header in COLUMN_MAP:
                row[COLUMN_MAP[header]] = value
        charges.append(row)
    return hospital, charges


def insert_sql(table, columns):
    placeholders = ", ".join(["%s"] * len(columns))
    return (f"INSERT INTO {table} ({', '.join(columns)}) "
            f"VALUES ({placeholders})")


def main(argv=None):
    args = parse_args(argv)
    tmpdir = tempfile.mkdtemp(prefix="hospital_prices_")
    # Keep the URL's filename when downloading: the hospital EIN is the
    # leading number in the MRF filename (e.g. 475297151_...csv), and
    # parse_mrf_csv() derives it from the filename.
    path = args.file or download(
        args.url, os.path.join(tmpdir, os.path.basename(args.url)))

    hospital, charges = parse_mrf_csv(path, ein=args.ein)
    total = len(charges)
    if args.limit is not None:
        charges = charges[: args.limit]
    print(f"Hospital: {hospital.get('hospital_name')}")
    print(f"  EIN: {hospital.get('hospital_ein')}, file version: "
          f"{hospital.get('file_version')}, last updated: "
          f"{hospital.get('file_last_updated_on')}")
    print(f"Charge rows in file: {total:,}; loading: {len(charges):,}")
    if charges:
        print(f"Sample row: {charges[0]}")

    hosp_cols = list(hospital.keys())
    charge_cols = list(charges[0].keys()) if charges else []
    print("\nSQL that would run:")
    print(f"  {insert_sql(HOSPITALS_TABLE, hosp_cols)}  -- 1 row")
    if charge_cols:
        print(f"  {insert_sql(CHARGES_TABLE, charge_cols)}  "
              f"-- {len(charges):,} rows in batches of {BATCH_SIZE}")

    if args.dry_run:
        print("\n--dry-run: stopping here, no Snowflake connection made.")
        return 0

    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(insert_sql(HOSPITALS_TABLE, hosp_cols),
                    [hospital.get(c) or None for c in hosp_cols])
        for i in range(0, len(charges), BATCH_SIZE):
            batch = charges[i:i + BATCH_SIZE]
            cur.executemany(insert_sql(CHARGES_TABLE, charge_cols),
                            [[r.get(c) or None for c in charge_cols] for r in batch])
            print(f"  inserted rows {i + 1}-{i + len(batch)}")
        print(f"Loaded {len(charges):,} charge rows into {CHARGES_TABLE}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
