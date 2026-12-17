-- One row per BMKG forecast entry per bronze file: renamed, UTC (converted on ingest).
select
    adm4_code,
    valid_at,
    issued_at,
    local_datetime as valid_at_local_text,
    t as temperature_c,
    hu as humidity_pct,
    ws as wind_speed_kmh,
    wd as wind_dir,
    wd_deg as wind_dir_deg,
    tcc as cloud_cover_pct,
    weather as weather_code,
    weather_desc,
    weather_desc_en,
    vs_text as visibility_km_text,
    fetched_at,
    file_sha256,
    row_number
from {{ source('raw', 'bmkg_forecasts') }}
