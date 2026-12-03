"""Load NYC TLC yellow taxi trips (Jan 2024) into Snowflake RAW.

Source: NYC Taxi & Limousine Commission, Trip Record Data.
File: https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2024-01.parquet
Verified: 2,964,624 rows, 19 columns, ~48 MB (see DATASETS.md).

Method: download the Parquet file, PUT it to the internal stage
PUBLIC_DATA.RAW.PUBLIC_STAGE, then COPY INTO RAW.YELLOW_TRIPDATA_2024_01
with MATCH_BY_COLUMN_NAME so the Jan-2024 `Airport_fee` casing lands in
AIRPORT_FEE. The taxi zone lookup CSV is loaded the same way into
RAW.TAXI_ZONES.

Credentials come from env vars only (see scripts/common.py).
No Snowflake connection is made in --dry-run mode.

Usage:
    python scripts/load_nyc_taxi.py --dry-run
    python scripts/load_nyc_taxi.py --limit 100000
    python scripts/load_nyc_taxi.py --file /tmp/yellow_tripdata_2024-01.parquet
"""

import argparse
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import connect, download  # noqa: E402

TRIP_URL = "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2024-01.parquet"
ZONES_URL = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"
TRIP_TABLE = "PUBLIC_DATA.RAW.YELLOW_TRIPDATA_2024_01"
ZONES_TABLE = "PUBLIC_DATA.RAW.TAXI_ZONES"
STAGE = "@PUBLIC_DATA.RAW.PUBLIC_STAGE"

def copy_trips_sql(filename):
    return (
        f"COPY INTO {TRIP_TABLE} FROM {STAGE}/{filename} "
        "FILE_FORMAT = (FORMAT_NAME = 'PUBLIC_DATA.RAW.PARQUET_FORMAT') "
        "MATCH_BY_COLUMN_NAME = 'CASE_INSENSITIVE'"
    )
COPY_ZONES_SQL = (
    f"COPY INTO {ZONES_TABLE} FROM {STAGE}/taxi_zone_lookup.csv "
    "FILE_FORMAT = (TYPE = 'CSV' SKIP_HEADER = 1 FIELD_OPTIONALLY_ENCLOSED_BY = '\"') "
    "ON_ERROR = 'SKIP_FILE'"
)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--file", help="Local Parquet file to load (skips the download).")
    p.add_argument("--url", default=TRIP_URL, help="Parquet URL to download.")
    p.add_argument("--zones-file", help="Local taxi_zone_lookup.csv (skips download).")
    p.add_argument("--skip-zones", action="store_true",
                   help="Do not load the zone lookup table.")
    p.add_argument("--limit", type=int, default=None,
                   help="Load only the first N trip rows (trial-friendly).")
    p.add_argument("--dry-run", action="store_true",
                   help="Download + inspect the file and print the SQL, but do not connect to Snowflake.")
    return p.parse_args(argv)


def inspect_parquet(path):
    """Return (row count, column names) for a Parquet file."""
    import pyarrow.parquet as pq

    table = pq.read_table(path)
    return table.num_rows, table.column_names


def sample_parquet(src_path, dest_path, limit):
    """Write the first `limit` rows of a Parquet file to a new Parquet file."""
    import pyarrow.parquet as pq

    table = pq.read_table(src_path).slice(0, limit)
    pq.write_table(table, dest_path)
    return dest_path


def main(argv=None):
    args = parse_args(argv)
    tmpdir = tempfile.mkdtemp(prefix="nyc_taxi_")

    trip_path = args.file or download(args.url, os.path.join(tmpdir, "yellow_tripdata_2024-01.parquet"))
    rows, columns = inspect_parquet(trip_path)
    print(f"Trips file: {rows:,} rows, {len(columns)} columns")
    print(f"Columns: {', '.join(columns)}")

    if args.limit is not None and args.limit < rows:
        limited = os.path.join(tmpdir, "yellow_tripdata_2024-01_limited.parquet")
        sample_parquet(trip_path, limited, args.limit)
        trip_path = limited
        rows = args.limit
        print(f"--limit {args.limit}: loading {rows:,} rows")

    zones_path = None
    if not args.skip_zones:
        zones_path = args.zones_file or download(
            ZONES_URL, os.path.join(tmpdir, "taxi_zone_lookup.csv"))
        print(f"Zones file: {zones_path}")

    print("\nSQL that would run:")
    print(f"  PUT file://{trip_path} {STAGE} AUTO_COMPRESS=FALSE OVERWRITE=TRUE;")
    print(f"  {copy_trips_sql(os.path.basename(trip_path))};")
    if zones_path:
        print(f"  PUT file://{zones_path} {STAGE} AUTO_COMPRESS=FALSE OVERWRITE=TRUE;")
        print(f"  {COPY_ZONES_SQL};")

    if args.dry_run:
        print("\n--dry-run: stopping here, no Snowflake connection made.")
        return 0

    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(f"PUT file://{trip_path} {STAGE} AUTO_COMPRESS=FALSE OVERWRITE=TRUE")
        cur.execute(copy_trips_sql(os.path.basename(trip_path)))
        print(f"Loaded trips: {cur.rowcount} rows into {TRIP_TABLE}")
        if zones_path:
            cur.execute(f"PUT file://{zones_path} {STAGE} AUTO_COMPRESS=FALSE OVERWRITE=TRUE")
            cur.execute(COPY_ZONES_SQL)
            print(f"Loaded zones into {ZONES_TABLE}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
