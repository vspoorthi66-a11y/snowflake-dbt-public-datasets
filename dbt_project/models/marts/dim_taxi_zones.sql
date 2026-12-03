{{ config(materialized='table') }}

/* Dimension: NYC TLC taxi zones. Grain: one row per zone (265). */
select
    location_id,
    borough,
    zone,
    service_zone
from {{ ref('stg_taxi_zones') }}
