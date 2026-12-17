-- Villages polled for BMKG forecasts (seed), placed in a regency polygon. BMKG coordinates of
-- coastal villages can sit just offshore of the BPS coastline (Kendawangan Kiri: 3.6 km), so a
-- village outside every polygon takes the nearest regency within 10 km (regency_match).
with villages as (
    select
        adm4_code,
        village as village_name,
        district as district_name,
        regency as regency_name_kemendagri,
        province as province_name_kemendagri,
        latitude,
        longitude,
        st_setsrid(st_makepoint(longitude, latitude), 4326) as geom
    from {{ ref('seed_villages') }}
)

select
    v.*,
    r.regency_id,
    r.province_id,
    case
        when r.regency_id is null then 'none'
        when st_intersects(r.geom, v.geom) then 'within'
        else 'nearest'
    end as regency_match
from villages as v
left join lateral (
    select regency_id, province_id, geom
    from {{ ref('int_ref__regencies') }}
    where st_dwithin(geom::geography, v.geom::geography, 10000)
    order by not st_intersects(geom, v.geom), geom <-> v.geom
    limit 1
) as r on true
