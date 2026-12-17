-- Reconciliation: the fact table's total equals the current detections inside a regency.
with fact as (
    select coalesce(sum(hotspot_count), 0) as n from {{ ref('fct_hotspot_daily_regency') }}
),
located as (
    select count(*) as n
    from {{ ref('int_firms__detections_dedup') }} as d
    inner join {{ ref('int_ref__regencies') }} as r on st_intersects(r.geom, d.geom)
)
select fact.n as fact_total, located.n as located_total
from fact cross join located
where fact.n <> located.n
