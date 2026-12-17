-- One row per FIRMS record per bronze file: typed, renamed, UTC. No dedup here.
with source as (
    select * from {{ source('raw', 'firms_detections') }}
),

typed as (
    select
        file_sha256,
        row_number,
        fetched_at,
        source_product,
        case
            when source_product ~ '_NRT$' then 'NRT'
            when source_product ~ '_SP$' then 'SP'
        end as product,
        satellite,
        instrument,
        acq_date,
        lpad(acq_time, 4, '0') as acq_hhmm,
        latitude,
        longitude,
        coalesce(bright_ti4, brightness) as brightness_k,     -- I-4 (VIIRS) / channel 21 (MODIS)
        coalesce(bright_ti5, bright_t31) as brightness_2_k,   -- I-5 (VIIRS) / channel 31 (MODIS)
        frp as frp_mw,
        scan,
        track,
        confidence as confidence_raw,
        case
            when instrument = 'VIIRS' then
                case confidence when 'l' then 'low' when 'n' then 'nominal' when 'h' then 'high' end
            -- MODIS 0-100 uses the FIRMS classes: low < 30 <= nominal < 80 <= high
            when confidence::int < 30 then 'low'
            when confidence::int < 80 then 'nominal'
            else 'high'
        end as confidence,
        daynight,
        version
    from source
)

select
    -- Stable across fetches; NRT and SP versions of a detection share it only if nothing moved.
    -- Inputs per DATA_SOURCES.md: instrument, satellite, date, time, lat/lon rounded to 5 dp.
    md5(concat_ws('|',
        instrument, satellite, acq_date::text, acq_hhmm,
        round(latitude::numeric, 5)::text, round(longitude::numeric, 5)::text
    )) as detection_key,
    product,
    source_product,
    satellite,
    instrument,
    (acq_date + make_time(left(acq_hhmm, 2)::int, right(acq_hhmm, 2)::int, 0))
        at time zone 'UTC' as acquired_at,
    latitude,
    longitude,
    st_setsrid(st_makepoint(longitude, latitude), 4326) as geom,
    brightness_k,
    brightness_2_k,
    frp_mw,
    scan,
    track,
    confidence_raw,
    confidence,
    daynight,
    version,
    fetched_at,
    file_sha256,
    row_number
from typed
