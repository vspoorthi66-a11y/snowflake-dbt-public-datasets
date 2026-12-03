{{ config(materialized='view') }}

/*
  Staging for CMS hospital price transparency standard charges (Tall CSV v3.0).
  Grain: one row per description + code + payer + plan, as published.

  Quirks handled here (see DATASETS.md):
  - `code` often holds several codes joined by ';' — kept whole, plus
    `first_code` for joins. Do NOT assume one code per row.
  - Payer rows have a payer/plan; hospital-level rows (gross / cash only)
    have payer_name null.
  - Charges are stored as text in the CSV and cast to NUMBER here; empty
    strings become null (try_to_number, not a hard cast, so one bad value
    cannot fail the whole model). On DuckDB this dispatches to
    try_cast(... as double) via macros/cross_adapter.sql; Snowflake
    behaviour is unchanged.
*/
select
    hospital_name,
    hospital_ein,
    description,
    code,
    split_part(code, ';', 1) as first_code,
    code_type,
    modifiers,
    setting,
    drug_unit_of_measurement,
    drug_type_of_measurement,
    {{ try_to_number('gross_charge') }} as gross_charge,
    {{ try_to_number('discounted_cash_price') }} as discounted_cash_price,
    payer_name,
    plan_name,
    {{ try_to_number('negotiated_dollar') }} as negotiated_dollar,
    negotiated_percentage,
    negotiated_algorithm,
    {{ try_to_number('median_amount') }} as median_amount,
    {{ try_to_number('p10_amount') }} as p10_amount,
    {{ try_to_number('p90_amount') }} as p90_amount,
    {{ try_to_number('charge_count') }} as charge_count,
    charge_methodology,
    {{ try_to_number('deidentified_min_charge') }} as deidentified_min_charge,
    {{ try_to_number('deidentified_max_charge') }} as deidentified_max_charge,
    additional_generic_notes,
    file_last_updated_on
from {{ source('raw', 'HOSPITAL_STANDARD_CHARGES') }}
