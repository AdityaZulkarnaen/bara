-- Materialize once because the Arrow reader is a one-pass stream.
-- Mirror stg_firms__detections and int_firms__detection_versions for exact matches.
create temp table versions as
with keyed as (
    select *,
        md5(concat_ws('|', instrument, satellite, strftime(acquired_at, '%Y-%m-%d'),
            strftime(acquired_at, '%H%M'), cast(latitude as decimal(10,5))::varchar,
            cast(longitude as decimal(10,5))::varchar)) as detection_key,
        case when ends_with(source_product, '_SP') then 'SP' else 'NRT' end as product
    from observations
),
ranked as (
    select *,
        min(fetched_at) over v as first_seen_at,
        max(fetched_at) over v as last_seen_at,
        count(*) over v as times_seen
    from keyed
    window v as (partition by detection_key, product)
    qualify row_number() over (
        partition by detection_key, product order by fetched_at desc, file_sha256, row_number
    ) = 1
)
select *,
    product = 'SP' or not bool_or(product = 'SP') over (partition by detection_key) as is_current
from ranked;

-- Bounding-box detections, including all SP source classes. No national boundary filter yet.
create temp view cell_day as
select cell, acquired_at::date as day, count(*) as detections, max(frp_mw) as max_frp_mw
from versions
where is_current
group by cell, day;
