# Snowflake + dbt — Public Datasets

Two public datasets, one repo, one warehouse. Built as a portfolio project:
**NYC yellow taxi trips** (Jan 2024, ~3.0M trips) and **CMS hospital price
transparency** standard charges (one hospital, Tall CSV v3.0, ~50k charge rows).

```
                         ┌─────────────────────┐
  NYC TLC parquet ──────▶│  RAW  (bronze)      │
  CMS hospital CSV ─────▶│  PUBLIC_DATA.RAW    │
                         └────────┬────────────┘
                                  │ dbt staging (views)
                         ┌────────▼────────────┐
                         │  STAGING            │
                         │  stg_yellow_tripdata│
                         │  stg_taxi_zones     │
                         │  stg_hospital_prices│
                         │  stg_hospitals      │
                         └────────┬────────────┘
                                  │ dbt marts (tables)
                         ┌────────▼────────────┐
                         │  MARTS              │
                         │  fct_taxi_trips     │
                         │  dim_taxi_zones     │
                         │  fct_hospital_prices│
                         │  dim_hospitals      │
                         └─────────────────────┘
```

## Datasets

Full provenance, verified schemas and row counts: see [DATASETS.md](DATASETS.md).

| Dataset | Slice | Source file | Rows (verified) | Size |
|---|---|---|---|---|
| NYC yellow taxi trips | Jan 2024, one month only | `yellow_tripdata_2024-01.parquet` | 2,964,624 trips, 19 cols | ~48 MB |
| NYC taxi zones (lookup) | — | `taxi_zone_lookup.csv` | 265 zones, 4 cols | 13 KB |
| CMS hospital prices | West Tennessee Healthcare Rehabilitation Hospital, Jackson TN (Encompass Health) | `475297151_..._standardcharges.csv` (Tall CSV, schema v3.0.0, last updated 2026-01-01) | 50,330 charge rows, 22 cols | 7.5 MB |

Why these two? The taxi file is the canonical dbt/Snowflake demo (clean, well-known
schema). The hospital file is the interesting one for a healthcare data engineer:
it is the CMS Hospital Price Transparency machine-readable file format — the same
pricing-transparency world as Transparency in Coverage / chargemaster work — and
its real-world mess (a 2-row metadata header before the charge header, `code|1`
holding semicolon-separated codes, payer-specific rows) is exactly what the loader
and staging models have to handle.

## How to run

### 0. Run it locally without Snowflake (DuckDB) — the quick path

No Snowflake account needed. Everything runs on your laptop against a
local DuckDB file, using the same dbt models (two SQL functions dispatch
per warehouse — see `dbt_project/macros/cross_adapter.sql`).

```bash
python3 -m venv .venv-duckdb && source .venv-duckdb/bin/activate
pip install -r requirements-duckdb.txt

python scripts/load_duckdb.py
# NYC taxi Jan 2024: 2,964,624 rows; CMS hospital: 50,330 charge rows.
# Writes duckdb/public_data.duckdb (git-ignored).

cp dbt_project/profiles.yml.example ~/.dbt/profiles.yml
cd dbt_project
dbt run --target duckdb     # staging views + mart tables
dbt test --target duckdb    # data-quality tests
dbt docs generate --target duckdb && dbt docs serve --target duckdb
```

Verified 2026-12-03 on DuckDB 2.0.1 / dbt-duckdb 1.11.1:
`dbt run` 8/8 models ok, `dbt test` 32/32 pass, with
`fct_taxi_trips` 2,929,064 rows, `dim_taxi_zones` 265 rows,
`fct_hospital_prices` 50,330 rows, `dim_hospitals` 1 row.
(The taxi fact is smaller than the 2,964,624 raw trips because the mart
filters out anomalous rows — dropoff before pickup, negative distance /
total: 35,560 rows — exactly as documented in DATASETS.md.)

### 1. Create a Snowflake trial (the production path)

Sign up at https://signup.snowflake.com (free 30-day trial, $400 credit).
Note your **account identifier** (e.g. `xy12345.us-east-1`), username and password.

### 2. Create the warehouse / database / schemas

```sql
-- in a Snowflake worksheet, as ACCOUNTADMIN (or a role with CREATE privileges)
-- see snowflake/setup.sql for the full script
```

```bash
snowsql -a <account> -u <user> -f snowflake/setup.sql
# or paste snowflake/setup.sql into a worksheet and run it
```

This creates warehouse `COMPUTE_WH`, database `PUBLIC_DATA`, schemas
`RAW`, `STAGING`, `MARTS`, an internal stage `PUBLIC_DATA.RAW.PUBLIC_STAGE`,
and the RAW tables.

### 3. Load the raw data

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# check what each loader will do first (no Snowflake connection needed)
python scripts/load_nyc_taxi.py --dry-run
python scripts/load_hospital_prices.py --dry-run

# load (reads Snowflake credentials from env vars — see below)
export SNOWFLAKE_ACCOUNT='<account>' SNOWFLAKE_USER='<user>' \
       SNOWFLAKE_PASSWORD='<password>' SNOWFLAKE_ROLE='ACCOUNTADMIN'
python scripts/load_nyc_taxi.py            # downloads Jan 2024 parquet, PUT + COPY INTO RAW
python scripts/load_hospital_prices.py     # downloads the hospital CSV, parses it, INSERTs RAW
```

Loaders accept `--limit N` (load only the first N rows — useful on a trial),
`--file <path>` (use a local file instead of downloading), and `--dry-run`.

### 4. Run dbt

```bash
cp dbt_project/profiles.yml.example ~/.dbt/profiles.yml   # or set DBT_PROFILES_DIR
# profiles.yml reads the same SNOWFLAKE_* env vars, so export them first (step 3)
cd dbt_project
dbt deps        # no external packages — nothing to install
dbt run         # staging views + mart tables
dbt test        # data-quality tests (not_null, unique, accepted values, relationships)
dbt docs generate && dbt docs serve
```

## Project layout

```
.
├── DATASETS.md                  # source URLs, verified schemas + row counts
├── README.md
├── requirements.txt             # dbt-snowflake, snowflake-connector-python, pyarrow, pytest
├── requirements-duckdb.txt      # dbt-duckdb + duckdb + pyarrow + pytest (separate venv)
├── dbt_project/
│   ├── dbt_project.yml
│   ├── profiles.yml.example     # placeholders only — never put real credentials here
│   │                            # now has BOTH targets: dev (Snowflake) and duckdb
│   ├── macros/
│   │   └── cross_adapter.sql    # try_to_number / timestamp_to_varchar dispatch
│   │                            # (Snowflake vs DuckDB — Snowflake SQL unchanged)
│   ├── models/
│   │   ├── sources.yml          # RAW source definitions
│   │   ├── staging/             # stg_yellow_tripdata, stg_taxi_zones,
│   │   │                        # stg_hospital_prices, stg_hospitals (+ schema.yml tests)
│   │   └── marts/               # fct_taxi_trips, dim_taxi_zones,
│   │                            # fct_hospital_prices, dim_hospitals (+ schema.yml tests)
├── scripts/
│   ├── common.py                # Snowflake connection helper (env vars only)
│   ├── load_nyc_taxi.py         # parquet -> PUT -> COPY INTO RAW.YELLOW_TRIPDATA_2024_01
│   ├── load_hospital_prices.py  # Tall CSV -> parse -> INSERT RAW.HOSPITAL_STANDARD_CHARGES
│   └── load_duckdb.py           # BOTH datasets -> local duckdb/public_data.duckdb
├── duckdb/
│   └── public_data.duckdb       # created by load_duckdb.py — git-ignored, not committed
├── snowflake/
│   └── setup.sql                # warehouse, database, schemas, stage, RAW tables
├── data/
│   ├── taxi_zone_lookup.csv     # public TLC lookup (265 zones) — also loaded to RAW
│   └── samples/
│       └── hospital_charges_sample.csv   # 10-row fixture used by tests (not real load data)
├── tests/
│   ├── test_loaders.py          # pytest: CSV parsing, arg parsing, SQL generation (no Snowflake)
│   └── test_duckdb.py           # pytest: DuckDB loader on the fixture + synthetic parquet
└── .github/workflows/ci.yml     # dbt parse + pytest on every push; DuckDB load + dbt run/test
```

## Data dictionary

### `marts.fct_taxi_trips` — one row per yellow taxi trip, Jan 2024

| Column | Type | Description |
|---|---|---|
| trip_key | VARCHAR | MD5 of vendor + pickup datetime + dropoff datetime + pickup/dropoff zones (surrogate key) |
| trip_date | DATE | Pickup date |
| pickup_datetime / dropoff_datetime | TIMESTAMP | Trip start / end |
| trip_duration_minutes | NUMBER | Dropoff − pickup, in minutes |
| passenger_count | NUMBER | Passengers (may be null in source) |
| trip_distance_miles | NUMBER | Trip distance |
| pickup_location_id / dropoff_location_id | NUMBER | TLC zone IDs (join to `dim_taxi_zones`) |
| pickup_borough / pickup_zone, dropoff_borough / dropoff_zone | VARCHAR | Zone names from the lookup |
| ratecode_id | NUMBER | 1=Standard, 2=JFK, 3=Newark, 4=Nassau/Westchester, 5=Negotiated, 6=Group ride |
| payment_type | NUMBER | 1=Credit card, 2=Cash, 3=No charge, 4=Dispute, 5=Unknown, 6=Voided |
| fare_amount, tip_amount, tolls_amount, total_amount | NUMBER | USD; `total_amount` is the fare charged |
| is_airport_trip | BOOLEAN | Pickup or dropoff at a NYC airport zone (EWR/JFK/LaGuardia) |

### `marts.dim_taxi_zones` — one row per TLC zone (265)

`location_id` (PK), `borough`, `zone`, `service_zone` (Yellow Zone / Boro Zone / EWR).

### `marts.fct_hospital_prices` — one row per description + code + payer + plan

| Column | Type | Description |
|---|---|---|
| price_key | VARCHAR | MD5 of hospital + description + code + payer + plan (surrogate key) |
| hospital_name / hospital_ein | VARCHAR | Hospital name from the file's metadata header; EIN is the leading number in the MRF filename (475297151), since the file itself carries no EIN column |
| description | VARCHAR | Plain-language service description |
| code | VARCHAR | Billing code as published (`code\|1` — often several codes separated by `;`) |
| first_code | VARCHAR | First code in `code`, for joining |
| code_type | VARCHAR | HCPCS / CDM / CMG / RC |
| setting | VARCHAR | `inpatient` (all rows in this file) |
| payer_name / plan_name | VARCHAR | Payer-specific negotiated-charge row; blank = hospital-level gross/cash row |
| gross_charge / discounted_cash_price | NUMBER | Chargemaster rate / self-pay cash price (USD) |
| negotiated_dollar | NUMBER | Payer-specific negotiated charge, when expressed in dollars |
| negotiated_percentage / negotiated_algorithm | VARCHAR | When the negotiated charge is a % or formula instead of dollars |
| deidentified_min_charge / deidentified_max_charge | NUMBER | Min / max negotiated charge across payers |
| price_spread | NUMBER | `max − min` de-identified charge (NULL when either is missing) |
| file_last_updated_on | DATE | `last_updated_on` from the file header (2026-01-01) |

### `marts.dim_hospitals` — one row per hospital file loaded

`hospital_name`, `hospital_ein`, `location_name`, `hospital_address`,
`license_number`, `file_version`, `file_last_updated_on`, `attester_name`.

## Honest notes / what is NOT yet run live

- **DuckDB path is fully run end to end (2026-12-03):** load both
  datasets into `duckdb/public_data.duckdb`, `dbt run` 8/8 ok,
  `dbt test` 32/32 pass (see section 0 above). Two real findings from
  that run are fixed in the shared models, so they apply to Snowflake
  too: (1) `do` is a reserved word in DuckDB, so the dropoff join
  alias in `fct_taxi_trips` is `dr`; (2) the original 5-field
  `trip_key` collided on 8 real trips, so it is now a hash of the full
  published row (unique across all 2,929,064 fact rows).
- **No Snowflake account exists yet** (as of 2026-12-03). Nothing in this
  repo has been run against a live Snowflake warehouse: the trial
  signup was tried 3x on 2026-12-02 and Snowflake's own page kept
  failing with "Something went wrong: Your account hasn't been created
  yet" — no account, no verification, nothing paid. When a trial
  exists, run `snowflake/setup.sql`, both Snowflake loaders, then
  `dbt run` / `dbt test` with the default `dev` target. A `dbt compile`
  against Snowflake was attempted 2026-12-03 and could not connect
  (250001, no account) — not retried, and it needs no action until a
  trial exists. `dbt parse` on the Snowflake target is clean.
  What *was* verified locally: `dbt parse` succeeds on both targets
  (warning-free, 8 models, 32 data tests, 4 sources), both loaders pass
  `--help` / `--dry-run`, the sample files were downloaded and their
  schemas and row counts checked (see DATASETS.md), and the pytest
  suite passes (12/12: 9 loader tests + 3 DuckDB loader tests).
  Installed versions: dbt-core 1.13.0-b1, dbt-snowflake 1.10.8,
  snowflake-connector-python 4.8.0, pyarrow 26.0.1; DuckDB side:
  dbt-core 1.12.8, dbt-duckdb 1.11.1, duckdb 2.0.1 (separate venv,
  `.venv-duckdb`).
- The hospital loader parses the Tall CSV in Python instead of a plain
  `COPY INTO`, because the file has a 2-row metadata header *before* the
  charge header — a straight COPY would misread it. This is documented in
  the loader and in DATASETS.md.
- `code|1` in the hospital file often contains several codes joined by `;`
  (e.g. `118; 120; 128; 138; 148; 158`). The staging model keeps the full
  string in `code` and exposes `first_code` for joins; it does not pretend
  the file is one-code-per-row.
- The taxi slice is **one month only** (Jan 2024) on purpose — the full
  history is multi-GB and adds nothing for a portfolio demo.
- No credentials or secrets are in this repo. `profiles.yml` is git-ignored;
  only `profiles.yml.example` (placeholders) is committed.
