{{ config(materialized='table') }}

/*
  Fact: CMS hospital standard charges. Grain: one row per
  description + code + payer + plan, as published.
  - price_key is an MD5 surrogate key.
  - price_spread = de-identified max − min negotiated charge; null when
    either side is missing (most payer rows have no de-identified min/max).
  - Rows with no payer_name are hospital-level gross/cash rows, not
    payer-negotiated rows — both are kept, and the mart does not invent
    a payer for them.
*/
select
    md5(
        hospital_name || '|' || description || '|' || code
        || '|' || coalesce(payer_name, '') || '|' || coalesce(plan_name, '')
    ) as price_key,
    hospital_name,
    hospital_ein,
    description,
    code,
    first_code,
    code_type,
    setting,
    payer_name,
    plan_name,
    gross_charge,
    discounted_cash_price,
    negotiated_dollar,
    negotiated_percentage,
    negotiated_algorithm,
    median_amount,
    p10_amount,
    p90_amount,
    deidentified_min_charge,
    deidentified_max_charge,
    deidentified_max_charge - deidentified_min_charge as price_spread,
    case
        when gross_charge is not null and gross_charge > 0
            and negotiated_dollar is not null
        then negotiated_dollar / gross_charge
    end as negotiated_to_gross_ratio,
    file_last_updated_on
from {{ ref('stg_hospital_prices') }}
