{# Cross-adapter helpers.
   The models are written once and run on both targets:
   - Snowflake (primary / production target, `target.type == 'snowflake'`)
   - DuckDB (local, no-account target, `target.type == 'duckdb'`)
   Only the functions that differ between the two engines live here.
   Everything else in the models is plain SQL that both engines accept
   (datediff, date(), md5, split_part, ||, ...). #}

{# try_to_number(x): Snowflake has it natively; DuckDB's equivalent is
   try_cast(x as double). Both return NULL on empty / non-numeric input. #}
{% macro try_to_number(column) -%}
  {%- if target.type == 'duckdb' -%}
    try_cast({{ column }} as double)
  {%- else -%}
    try_to_number({{ column }})
  {%- endif -%}
{%- endmacro %}

{# timestamp_to_varchar(x): format a timestamp as 'YYYY-MM-DD HH:MM:SS'.
   Used only to build the md5 surrogate key in fct_taxi_trips, so the key
   just needs to be stable within one warehouse, not identical across them. #}
{% macro timestamp_to_varchar(column) -%}
  {%- if target.type == 'duckdb' -%}
    strftime({{ column }}, '%Y-%m-%d %H:%M:%S')
  {%- else -%}
    to_varchar({{ column }}, 'yyyy-mm-dd hh24:mi:ss')
  {%- endif -%}
{%- endmacro %}
