{{ config(materialized='table') }}

/*
  Fact: NYC yellow taxi trips, Jan 2024. Grain: one row per trip.
  - trip_key is an MD5 surrogate key. The source has no natural key, so
    the key is a hash of the FULL published row (every staging column).
    An earlier version hashed only vendor + pickup/dropoff datetimes +
    zones, and that collided on 8 real trips: distinct trips by the same
    vendor in the same second between the same zones, differing in fare /
    distance. A full-row hash is unique across all 2,929,064 fact rows
    (verified 2026-12-03 on DuckDB; the same 8 collisions would fail the
    unique test on Snowflake too, since the key logic is shared).
  - Filters out anomalous rows documented in DATASETS.md: dropoff before
    pickup, negative distance / total (35,560 rows). Those rows stay in
    staging for audit; they do not belong in the fact.
  - Enriches pickup/dropoff with borough + zone names from dim_taxi_zones.
  - The dropoff join alias is `dr`, not `do`: `do` is a reserved word
    in DuckDB (Snowflake accepts it). Snowflake behaviour is unchanged.
*/
select
    md5(
        coalesce(cast(vendor_id as varchar), '') || '|'
        || {{ timestamp_to_varchar('pickup_datetime') }} || '|'
        || {{ timestamp_to_varchar('dropoff_datetime') }} || '|'
        || coalesce(cast(passenger_count as varchar), '') || '|'
        || coalesce(cast(trip_distance_miles as varchar), '') || '|'
        || coalesce(cast(ratecode_id as varchar), '') || '|'
        || coalesce(store_and_fwd_flag, '') || '|'
        || coalesce(cast(pickup_location_id as varchar), '') || '|'
        || coalesce(cast(dropoff_location_id as varchar), '') || '|'
        || coalesce(cast(payment_type as varchar), '') || '|'
        || coalesce(cast(fare_amount as varchar), '') || '|'
        || coalesce(cast(extra as varchar), '') || '|'
        || coalesce(cast(mta_tax as varchar), '') || '|'
        || coalesce(cast(tip_amount as varchar), '') || '|'
        || coalesce(cast(tolls_amount as varchar), '') || '|'
        || coalesce(cast(improvement_surcharge as varchar), '') || '|'
        || coalesce(cast(total_amount as varchar), '') || '|'
        || coalesce(cast(congestion_surcharge as varchar), '') || '|'
        || coalesce(cast(airport_fee as varchar), '')
    ) as trip_key,
    date(pickup_datetime) as trip_date,
    pickup_datetime,
    dropoff_datetime,
    datediff('minute', pickup_datetime, dropoff_datetime) as trip_duration_minutes,
    passenger_count,
    trip_distance_miles,
    pickup_location_id,
    pu.borough as pickup_borough,
    pu.zone as pickup_zone,
    dropoff_location_id,
    dr.borough as dropoff_borough,
    dr.zone as dropoff_zone,
    ratecode_id,
    payment_type,
    fare_amount,
    tip_amount,
    tolls_amount,
    total_amount,
    (pu.zone in ('JFK Airport', 'LaGuardia Airport', 'Newark Airport')
        or dr.zone in ('JFK Airport', 'LaGuardia Airport', 'Newark Airport'))
        as is_airport_trip
from {{ ref('stg_yellow_tripdata') }} t
left join {{ ref('dim_taxi_zones') }} pu
    on t.pickup_location_id = pu.location_id
left join {{ ref('dim_taxi_zones') }} dr
    on t.dropoff_location_id = dr.location_id
where dropoff_datetime >= pickup_datetime
  and trip_distance_miles >= 0
  and total_amount >= 0
