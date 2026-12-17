-- Provinces (geoBoundaries ADM1, 34 units, pre-2022 Papua split). Simplified geometry for maps.
select
    shape_id as province_id,
    name as province_name,
    iso_code,
    source_version,
    st_simplifypreservetopology(geom, 0.005) as geom_simplified
from {{ source('ref', 'province') }}
