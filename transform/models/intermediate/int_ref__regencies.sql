{{ config(materialized='view') }}
-- geoBoundaries ADM2 without the water bodies it lists as units (DATA_SOURCES.md).
select
    shape_id as regency_id,
    name as regency_name,
    province_shape_id as province_id,
    source_version,
    geom
from {{ source('ref', 'regency') }}
where name not in ({{ "'" ~ var('boundary_water_units') | join("', '") ~ "'" }})
