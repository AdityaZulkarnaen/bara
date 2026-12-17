-- Lineage rule (DATA_MODEL.md): every silver row traces to a bronze file that was loaded.
-- Returns offending rows; the test passes when it returns none.
select v.detection_key, v.product, v.latest_file_sha256, l.status
from {{ ref('int_firms__detection_versions') }} as v
left join {{ source('ops', 'load_log') }} as l on l.file_sha256 = v.latest_file_sha256
where l.file_sha256 is null or l.status <> 'loaded'
