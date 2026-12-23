-- Feed psql -At output to regions.mjs. One public geometry per dashboard id.
select json_build_object(
  'type', 'Feature',
  'id', regency_id::text,
  'properties', '{}'::json,
  'geometry', st_asgeojson(st_simplifypreservetopology(geom_simplified, 0.006), 5)::json
)
from gold.dim_regency
order by regency_id;
