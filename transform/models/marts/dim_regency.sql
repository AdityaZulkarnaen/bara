-- Regencies and cities (geoBoundaries ADM2) without water bodies. Simplified geometry for maps;
-- spatial joins use the full geometry in int_ref__regencies.
select
    r.regency_id,
    r.regency_name,
    r.province_id,
    p.name as province_name,
    r.source_version,
    st_area(r.geom::geography) / 1e6 as area_km2,
    st_simplifypreservetopology(r.geom, 0.002) as geom_simplified
from {{ ref('int_ref__regencies') }} as r
inner join {{ source('ref', 'province') }} as p on p.shape_id = r.province_id
