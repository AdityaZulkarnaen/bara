{{ config(materialized='view') }}
-- One row per detection: the current version only (SP if it exists, else NRT).
select * from {{ ref('int_firms__detection_versions') }}
where is_current
