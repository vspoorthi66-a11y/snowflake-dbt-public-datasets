{{ config(materialized='view') }}

/* Staging for the NYC TLC taxi zone lookup. Grain: one row per zone. */
select
    locationid as location_id,
    borough,
    zone,
    service_zone
from {{ source('raw', 'TAXI_ZONES') }}
