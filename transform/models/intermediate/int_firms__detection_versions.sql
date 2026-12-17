{{ config(materialized='table', indexes=[{'columns': ['detection_key', 'product'], 'unique': True}]) }}
-- History: one row per detection version (detection_key, product). The same NRT detection
-- comes back in every 3-hourly fetch of its day; it is one version, first seen at the
-- earliest fetch (= when it became available, for point-in-time features).
-- is_current: SP supersedes NRT for the same key (Phase 2 backfill brings SP).
with seen as (
    select
        *,
        min(fetched_at) over version as first_seen_at,
        max(fetched_at) over version as last_seen_at,
        count(*) over version as times_seen,
        first_value(file_sha256) over (
            partition by detection_key, product order by fetched_at, file_sha256
        ) as first_file_sha256,
        row_number() over (
            partition by detection_key, product order by fetched_at desc, file_sha256
        ) as latest_rank
    from {{ ref('stg_firms__detections') }}
    window version as (partition by detection_key, product)
)

select
    detection_key,
    product,
    source_product,
    satellite,
    instrument,
    acquired_at,
    latitude,
    longitude,
    geom,
    brightness_k,
    brightness_2_k,
    frp_mw,
    scan,
    track,
    confidence_raw,
    confidence,
    daynight,
    version,
    first_seen_at,
    last_seen_at,
    times_seen,
    first_file_sha256,
    file_sha256 as latest_file_sha256,
    product = case
        when bool_or(product = 'SP') over (partition by detection_key) then 'SP' else 'NRT'
    end as is_current
from seen
where latest_rank = 1
