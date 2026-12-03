{{ config(materialized='table') }}

/* Dimension: hospitals whose price-transparency file was loaded. One row per hospital. */
select
    hospital_name,
    hospital_ein,
    location_name,
    hospital_address,
    license_number,
    file_version,
    file_last_updated_on,
    attester_name
from {{ ref('stg_hospitals') }}
