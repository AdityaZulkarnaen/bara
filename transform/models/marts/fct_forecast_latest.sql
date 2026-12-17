{{ config(materialized='view') }}
-- Grain: village x valid hour. Only the latest forecast run for each hour. A view, not a
-- table: the history stays in int_bmkg__forecast_versions.
select distinct on (adm4_code, valid_at)
    adm4_code,
    valid_at,
    issued_at,
    lead_time_hours,
    temperature_c,
    humidity_pct,
    wind_speed_kmh,
    wind_dir,
    cloud_cover_pct,
    weather_code,
    weather_desc_en,
    first_seen_at,
    file_sha256
from {{ ref('int_bmkg__forecast_versions') }}
order by adm4_code, valid_at, issued_at desc
