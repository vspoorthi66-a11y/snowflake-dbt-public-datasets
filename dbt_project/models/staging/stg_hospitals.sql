{{ config(materialized='view') }}

/*
  Staging for the hospital file metadata header. Grain: one row per
  hospital file loaded. Populated by scripts/load_hospital_prices.py
  from the first two rows of the MRF (metadata header + values).
*/
select
    hospital_name,
    hospital_ein,
    location_name,
    hospital_address,
    license_number,
    file_version,
    file_last_updated_on,
    attester_name
from {{ source('raw', 'HOSPITALS') }}
