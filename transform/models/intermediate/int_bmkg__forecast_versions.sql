{{ config(materialized='table', indexes=[{'columns': ['adm4_code', 'valid_at', 'issued_at'], 'unique': True}]) }}
-- One row per village x valid hour x forecast run. A run fetched more than once keeps the
-- values of its first fetch; first_seen_at is when we first had it (point-in-time).
with ranked as (
    select
        *,
        row_number() over (
            partition by adm4_code, valid_at, issued_at order by fetched_at, file_sha256
        ) as fetch_rank
    from {{ ref('stg_bmkg__forecasts') }}
)

select
    adm4_code,
    valid_at,
    issued_at,
    extract(epoch from valid_at - issued_at) / 3600 as lead_time_hours,
    temperature_c,
    humidity_pct,
    wind_speed_kmh,
    wind_dir,
    wind_dir_deg,
    cloud_cover_pct,
    weather_code,
    weather_desc,
    weather_desc_en,
    visibility_km_text,
    fetched_at as first_seen_at,
    file_sha256
from ranked
where fetch_rank = 1
