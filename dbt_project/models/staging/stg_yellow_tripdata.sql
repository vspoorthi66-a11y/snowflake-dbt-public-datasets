{{ config(materialized='view') }}

/*
  Staging for NYC yellow taxi trips, Jan 2024.
  - Normalises the Jan-2024 `Airport_fee` casing to `airport_fee`.
  - Casts to clean types; keeps the source's nulls (140,162 rows have
    passenger_count / ratecode / store_and_fwd_flag null — a real feed
    subset, documented in DATASETS.md, not random missingness).
  - No row filtering here: the mart decides which trips are sane.
  Grain: one row per trip as published.
*/
select
    vendorid as vendor_id,
    tpep_pickup_datetime as pickup_datetime,
    tpep_dropoff_datetime as dropoff_datetime,
    passenger_count,
    trip_distance as trip_distance_miles,
    ratecodeid as ratecode_id,
    store_and_fwd_flag,
    pulocationid as pickup_location_id,
    dolocationid as dropoff_location_id,
    payment_type,
    fare_amount,
    extra,
    mta_tax,
    tip_amount,
    tolls_amount,
    improvement_surcharge,
    total_amount,
    congestion_surcharge,
    airport_fee
from {{ source('raw', 'YELLOW_TRIPDATA_2024_01') }}
