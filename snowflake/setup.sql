-- Snowflake setup for the snowflake-dbt-public-datasets project.
-- Run as ACCOUNTADMIN (or a role with CREATE WAREHOUSE / DATABASE).
-- Run once, in a worksheet or with:
--   snowsql -a <account> -u <user> -f snowflake/setup.sql
--
-- Creates: warehouse COMPUTE_WH, database PUBLIC_DATA, schemas RAW /
-- STAGING / MARTS, internal stage PUBLIC_STAGE, and the RAW tables that
-- scripts/load_nyc_taxi.py and scripts/load_hospital_prices.py fill.
-- dbt itself creates the STAGING (views) and MARTS (tables) objects.

use role ACCOUNTADMIN;

create warehouse if not exists COMPUTE_WH
    with warehouse_size = 'XSMALL'
    auto_suspend = 60
    auto_resume = true
    initially_suspended = true
    comment = 'Trial warehouse for the public-datasets dbt project';

create database if not exists PUBLIC_DATA;
create schema if not exists PUBLIC_DATA.RAW;
create schema if not exists PUBLIC_DATA.STAGING;
create schema if not exists PUBLIC_DATA.MARTS;

use database PUBLIC_DATA;
use schema RAW;

-- Internal stage used by load_nyc_taxi.py (PUT + COPY of the Parquet file).
create stage if not exists PUBLIC_STAGE
    comment = 'Staging area for public dataset files (NYC taxi Parquet)';

create file format if not exists PARQUET_FORMAT
    type = 'PARQUET';

-- NYC yellow taxi trips, Jan 2024. Column names match the Parquet file
-- (Snowflake folds unquoted identifiers to upper case; the loader uses
-- MATCH_BY_COLUMN_NAME so `Airport_fee` lands in AIRPORT_FEE).
-- No primary key: the source has no natural key; dbt builds trip_key.
create table if not exists YELLOW_TRIPDATA_2024_01 (
    VENDORID              NUMBER,
    TPEP_PICKUP_DATETIME  TIMESTAMP_NTZ,
    TPEP_DROPOFF_DATETIME TIMESTAMP_NTZ,
    PASSENGER_COUNT       NUMBER,
    TRIP_DISTANCE         FLOAT,
    RATECODEID            NUMBER,
    STORE_AND_FWD_FLAG    VARCHAR,
    PULOCATIONID          NUMBER,
    DOLOCATIONID          NUMBER,
    PAYMENT_TYPE          NUMBER,
    FARE_AMOUNT           FLOAT,
    EXTRA                 FLOAT,
    MTA_TAX               FLOAT,
    TIP_AMOUNT            FLOAT,
    TOLLS_AMOUNT          FLOAT,
    IMPROVEMENT_SURCHARGE FLOAT,
    TOTAL_AMOUNT          FLOAT,
    CONGESTION_SURCHARGE  FLOAT,
    AIRPORT_FEE           FLOAT,
    LOADED_AT             TIMESTAMP_NTZ default current_timestamp()
);

create table if not exists TAXI_ZONES (
    LOCATIONID   NUMBER,
    BOROUGH      VARCHAR,
    ZONE         VARCHAR,
    SERVICE_ZONE VARCHAR,
    LOADED_AT    TIMESTAMP_NTZ default current_timestamp()
);

-- CMS hospital price transparency, Tall CSV v3.0.
-- All charge values are VARCHAR here on purpose: the source file mixes
-- numbers, percentages and algorithm text in the same columns, and the
-- loader inserts the raw strings. dbt staging casts with TRY_TO_NUMBER.
create table if not exists HOSPITAL_STANDARD_CHARGES (
    HOSPITAL_NAME              VARCHAR,
    HOSPITAL_EIN               VARCHAR,
    DESCRIPTION                VARCHAR,
    CODE                       VARCHAR,
    CODE_TYPE                  VARCHAR,
    MODIFIERS                  VARCHAR,
    SETTING                    VARCHAR,
    DRUG_UNIT_OF_MEASUREMENT   VARCHAR,
    DRUG_TYPE_OF_MEASUREMENT   VARCHAR,
    GROSS_CHARGE               VARCHAR,
    DISCOUNTED_CASH_PRICE      VARCHAR,
    PAYER_NAME                 VARCHAR,
    PLAN_NAME                  VARCHAR,
    NEGOTIATED_DOLLAR          VARCHAR,
    NEGOTIATED_PERCENTAGE      VARCHAR,
    NEGOTIATED_ALGORITHM       VARCHAR,
    MEDIAN_AMOUNT              VARCHAR,
    P10_AMOUNT                 VARCHAR,
    P90_AMOUNT                 VARCHAR,
    CHARGE_COUNT               VARCHAR,
    CHARGE_METHODOLOGY         VARCHAR,
    DEIDENTIFIED_MIN_CHARGE    VARCHAR,
    DEIDENTIFIED_MAX_CHARGE    VARCHAR,
    ADDITIONAL_GENERIC_NOTES   VARCHAR,
    FILE_LAST_UPDATED_ON       DATE,
    LOADED_AT                  TIMESTAMP_NTZ default current_timestamp()
);

-- One row per hospital file loaded (from the MRF metadata header).
create table if not exists HOSPITALS (
    HOSPITAL_NAME        VARCHAR,
    HOSPITAL_EIN         VARCHAR,
    LOCATION_NAME        VARCHAR,
    HOSPITAL_ADDRESS     VARCHAR,
    LICENSE_NUMBER       VARCHAR,
    FILE_VERSION         VARCHAR,
    FILE_LAST_UPDATED_ON DATE,
    ATTESTER_NAME        VARCHAR,
    LOADED_AT            TIMESTAMP_NTZ default current_timestamp()
);
