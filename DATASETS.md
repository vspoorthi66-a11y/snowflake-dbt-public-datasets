# Dataset provenance — verified 2026-12-02

Everything below was checked by downloading the file and reading it locally.
No row counts or schemas here are copied from a blog post — they are what the
files actually contain. Sample files were downloaded to /tmp only; they are
NOT committed to this repo (see .gitignore).

## 1. NYC yellow taxi trips — January 2024

- **Publisher:** NYC Taxi & Limousine Commission (TLC), Trip Record Data
- **Source page:** https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page
- **File URL:** https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2024-01.parquet
- **Format:** Parquet, **~48 MB** (49,961,641 bytes)
- **Verified rows:** **2,964,624** trips, **19 columns**
- **Slice:** one month only (Jan 2024). The full history is multi-GB; one month
  is enough for the demo and keeps the Snowflake trial load small.

### Verified schema (pyarrow, 2026-12-02)

| Column | Type | Nulls | Notes |
|---|---|---|---|
| VendorID | int32 | 0 | 1 = Creative Mobile, 2 = VeriFone |
| tpep_pickup_datetime | timestamp[us] | 0 | |
| tpep_dropoff_datetime | timestamp[us] | 0 | |
| passenger_count | int64 | 140,162 | nulls are real in the source |
| trip_distance | double | 0 | min 0.0, max 312,722.3 (bad rows exist — see below) |
| RatecodeID | int64 | 140,162 | values 1–6 and 99 |
| store_and_fwd_flag | string | 140,162 | Y/N |
| PULocationID | int32 | 0 | TLC zone id |
| DOLocationID | int32 | 0 | TLC zone id |
| payment_type | int64 | 0 | values 0–4 in this file (0 is undocumented in the TLC dictionary) |
| fare_amount | double | 0 | |
| extra | double | 0 | |
| mta_tax | double | 0 | |
| tip_amount | double | 0 | |
| tolls_amount | double | 0 | |
| improvement_surcharge | double | 0 | |
| total_amount | double | 0 | min −900.0, max 5,000.0 (negative totals exist) |
| congestion_surcharge | double | 140,162 | |
| Airport_fee | double | 140,162 | note the capital `A` in Jan 2024; later months use `airport_fee` |

**Data-quality notes (handled in staging/marts):** 140,162 rows share the same
null pattern (passenger_count, RatecodeID, store_and_fwd_flag,
congestion_surcharge, Airport_fee all null) — these look like a distinct
vendor/feed subset, not random missingness. `total_amount` goes negative
(min −900) and `trip_distance` reaches 312,722 miles, so `fct_taxi_trips`
filters to sane trips (`trip_distance >= 0`, `total_amount >= 0`,
dropoff >= pickup) and documents the drop. `payment_type = 0` and
`RatecodeID = 99` are kept and included in the accepted-values tests, with
this note, rather than silently dropped.

### Taxi zone lookup

- **File URL:** https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv
- **Format:** CSV, 13 KB, **265 zones** (+ 1 header row = 266 lines)
- **Columns:** `LocationID, Borough, Zone, service_zone`
- A copy is committed at `data/taxi_zone_lookup.csv` (public-domain lookup,
  small enough to ship; also loaded to `RAW.TAXI_ZONES` by the loader).

## 2. CMS hospital price transparency — one hospital, Tall CSV v3.0

- **Rule:** CMS Hospital Price Transparency, 45 CFR 180.50 — hospitals must
  publish standard charges as a machine-readable file (JSON/CSV), updated
  at least annually.
- **CMS templates / data dictionary:** https://github.com/CMSgov/hospital-price-transparency
  (CSV tall, CSV wide and JSON templates; v2.0 data dictionary)
- **Chosen hospital:** West Tennessee Healthcare Rehabilitation Hospital
  Jackson, a partnership with Encompass Health — Jackson, TN
  (616 West Forest Avenue, Jackson, TN 38301-3902). Chosen because its file
  is small (7.5 MB) and already in the CMS Tall CSV v3 layout, unlike the
  multi-GB files large systems publish (e.g. UC San Diego Health notes its
  file is 3 GB).
- **Source page:** https://www.encompasshealth.com/locations/jackson-rehab/financial-information/price-transparency
- **File URL:** https://edge.sitecorecloud.io/encompasshee178-encompasshed9db-prodb258-07da/media/Project/EncompassHealth/encompasshealth/Files/1-price-transparency/475297151_West-Tennessee-Healthcare-Rehabilitation-Hospital-Jackson-a-partnership-with-Encompass-Health_standardcharges.csv
- **Format:** CSV (Tall), **7.5 MB**, schema version **3.0.0**,
  `last_updated_on` **2026-01-01**, attester Ryan Wilson
- **Verified rows:** **50,330 charge rows** (50,333 lines total: 1 metadata
  header row + 1 metadata value row + 1 charge header row + 50,330 data rows)
- **Encoding:** Windows-1252 (a UTF-8 read fails on byte 0x92) — the loader
  reads it as `cp1252`.

### Verified charge columns (22)

`description`, `code|1`, `code|1|type`, `modifiers`, `setting`,
`drug_unit_of_measurement`, `drug_type_of_measurement`,
`standard_charge|gross`, `standard_charge|discounted_cash`,
`payer_name`, `plan_name`, `standard_charge|negotiated_dollar`,
`standard_charge|negotiated_percentage`,
`standard_charge|negotiated_algorithm`, `median_amount`,
`10th_percentile`, `90th_percentile`, `count`,
`standard_charge|methodology`, `standard_charge|min`,
`standard_charge|max`, `additional_generic_notes`

### Verified facts

- `setting` is `inpatient` on all 50,330 rows.
- `code|1|type` values: HCPCS 29,208 / CDM 13,882 / CMG 7,220 / RC 20.
- `code|1` often holds **several codes joined by `;`** (e.g.
  `118; 120; 128; 138; 148; 158`). The staging model keeps the full string
  and exposes `first_code` for joins.
- `standard_charge|gross` is populated on 43,090 rows; range $0.01–$190,276.80.
- Payer-specific rows dominate: e.g. CAREWORKS WORK COMP and Procura WC
  each appear on 21,545 rows; most other payers on 380 rows each.
- The file's first two rows are **hospital metadata, not charges** — a plain
  `COPY INTO` with `SKIP_HEADER=1` would misread it. The loader parses the
  file in Python (metadata rows → `RAW.HOSPITALS`, charge rows →
  `RAW.HOSPITAL_STANDARD_CHARGES`). This is the single most important
  quirk of this dataset and it is handled explicitly, not worked around.
- A 10-row fixture of the same layout is committed at
  `data/samples/hospital_charges_sample.csv` for the pytest suite.

### If this hospital's file moves

Hospital MRF URLs change when files are re-published. If the URL above 404s,
pick another small hospital from the Trilliant Health / Oria MRF directory
(https://oria-data.trillianthealth.com/docs — lists file size, format and
schema version per hospital) and pass it with
`python scripts/load_hospital_prices.py --url <new-url>`. The loader accepts
any CMS Tall CSV v2/v3 file; only the hospital name/EIN in the metadata
header changes.
