-- Grain: regency x UTC date, for every date we fetched FIRMS for (dense: 0 = fetched, no
-- hotspot; a missing date = not fetched). Current detection versions only.
-- Detections outside every regency polygon (sea, neighbouring countries) are not counted.
with located as (
    select
        r.regency_id,
        (d.acquired_at at time zone 'UTC')::date as date_utc,
        d.confidence,
        d.frp_mw
    from {{ ref('int_firms__detections_dedup') }} as d
    inner join {{ ref('int_ref__regencies') }} as r on st_intersects(r.geom, d.geom)
),

daily as (
    select
        regency_id,
        date_utc,
        count(*) as hotspot_count,
        count(*) filter (where confidence = 'high') as high_conf_count,
        sum(frp_mw) as sum_frp_mw,
        max(frp_mw) as max_frp_mw
    from located
    group by 1, 2
),

fetched_dates as (
    select distinct (window_start at time zone 'UTC')::date as date_utc
    from {{ source('ops', 'load_log') }}
    where source = 'firms' and status = 'loaded'
)

select
    r.regency_id,
    r.province_id,
    f.date_utc,
    coalesce(d.hotspot_count, 0) as hotspot_count,
    coalesce(d.high_conf_count, 0) as high_conf_count,
    coalesce(d.sum_frp_mw, 0) as sum_frp_mw,
    d.max_frp_mw
from {{ ref('dim_regency') }} as r
cross join fetched_dates as f
left join daily as d on d.regency_id = r.regency_id and d.date_utc = f.date_utc
