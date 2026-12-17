# Data Model — Bara

Naming: `stg_<source>__<entity>`, `int_<source>__<entity>`, `fct_<entity>`, `dim_<entity>`,
`feat_<entity>`. All timestamps UTC. Grain is written for every table — if you can't state the
grain, the table is wrong.

## Operational tables (schema `ops`)

### `ops.load_log`
Grain: one row per distinct bronze file **content** (sha256). A re-fetch that returns
byte-identical content still lands in bronze but is not logged again (ADR 0007).
DDL: `src/bara/db/migrations/`, applied by `make migrate`.
| Column | Type | Notes |
|---|---|---|
| file_sha256 | text PK | Same file is never loaded twice |
| source | text | `firms`, `bmkg`, ... |
| source_product | text | e.g. `VIIRS_SNPP_NRT` |
| run_id | text | `{yyyymmddThhmmssZ}-{8 hex}` — the fetch run |
| window_start, window_end | timestamptz | Data window requested |
| path | text | Bronze path of the first file with this content |
| request_url | text | Redacted (`MAP_KEY` → `***`) |
| fetched_at | timestamptz | |
| http_status | int | |
| row_count | int | 0 is valid; null if the body could not be counted |
| bytes | bigint | |
| loaded_at | timestamptz | null until silver load succeeds |
| status | text | `fetched`, `loaded`, `quarantined`, `failed` |

### `ops.quarantine`
Grain: one row per rejected record. `file_sha256`, `row_number`, `raw_record jsonb`,
`contract`, `reason`, `created_at`.

### `ops.backfill_log` (Phase 2)
Grain: one row per source × month. `status`, `attempts`, `started_at`, `finished_at`, `rows`.

## Raw (contract-checked landing, ADR 0008)

Written by `bara.ingest.raw_loader`; DDL in `src/bara/db/migrations/0003_raw_landing_tables.sql`.
These are dbt **sources**.

| Table | Grain | Key | Notes |
|---|---|---|---|
| `raw.firms_detections` | CSV row × bronze file | (`file_sha256`, `row_number`) | Source column names; VIIRS `bright_ti4/ti5` and MODIS `brightness/bright_t31` both kept (nullable); `acq_time` original string; `confidence` as sent; `source_product`, `fetched_at` from `load_log` |
| `raw.bmkg_forecasts` | forecast entry × bronze file | (`file_sha256`, `row_number`) | `valid_at`, `issued_at` = UTC `timestamptz`; `local_datetime` original string; `adm4_code` = requested code |

## dbt models (built, Phase 1.3)

| Model | Schema | Materialization | Grain |
|---|---|---|---|
| `stg_firms__detections` | silver | view | raw row; typed, UTC `acquired_at`, `detection_key`, normalised `confidence` |
| `stg_bmkg__forecasts` | silver | view | raw row; renamed |
| `int_firms__detection_versions` | silver | table | (`detection_key`, `product`) — the detection history (`silver.firms_detections` below) |
| `int_firms__detections_dedup` | silver | view | `detection_key`, current version only |
| `int_bmkg__forecast_versions` | silver | table | (`adm4_code`, `valid_at`, `issued_at`) — `silver.bmkg_forecasts` below |
| `int_ref__regencies` | silver | view | regency, water bodies removed, full geometry |
| `dim_province`, `dim_regency`, `dim_village` | gold | table | as below; simplified geometry for maps |
| `fct_hotspot_daily_regency` | gold | table | regency × UTC date |
| `fct_forecast_latest` | gold | view | village × valid hour |

Rules worth knowing:
- `fct_hotspot_daily_regency` is **dense over fetched dates**: every regency gets a row for every
  UTC date with a loaded FIRMS file (0 = fetched, no hotspot); a missing date = not fetched.
  Dates are UTC (a WIB evening fire can land on the next UTC date — documented, not converted).
- Detections outside every regency polygon (sea, neighbouring countries in the bbox) are not
  counted: 124 of the first 1,463. A singular test reconciles the fact total with located
  detections.
- `dim_village.regency_match`: `within`, or `nearest` (≤ 10 km) when BMKG's coordinate sits
  just offshore of the BPS coastline — 1 of 50 (Kendawangan Kiri, 3.6 km).

## Silver

### `silver.firms_detections`
Grain: one row per detection **version** (`detection_key`, `product`).
| Column | Type | Notes |
|---|---|---|
| detection_key | text | hash, see DATA_SOURCES.md |
| product | text | `NRT` or `SP` |
| source_product | text | e.g. `VIIRS_NOAA20_NRT` |
| satellite, instrument | text | |
| acquired_at | timestamptz | from `acq_date` + `acq_time` |
| latitude, longitude | double | |
| geom | geometry(Point, 4326) | |
| h3_r7 | bigint | Phase 2 |
| brightness_k | double | `bright_ti4` or `brightness` |
| frp_mw | double | Fire radiative power |
| confidence_raw | text | original value |
| confidence | text | `low`/`nominal`/`high` |
| daynight | text | `D`/`N` |
| first_seen_at | timestamptz | first fetch → `published_at` for point-in-time |
| is_current | boolean | SP supersedes NRT |
| file_sha256 | text | lineage to bronze |
Unique: (`detection_key`, `product`).

### `silver.bmkg_forecasts`
Grain: one row per village × valid hour × issue time.
| Column | Type | Notes |
|---|---|---|
| adm4_code | text | |
| valid_at | timestamptz | from `utc_datetime` |
| issued_at | timestamptz | from `analysis_date` |
| temperature_c | numeric | `t` |
| humidity_pct | numeric | `hu` |
| wind_speed_kmh | numeric | `ws` |
| wind_dir | text | `wd` |
| cloud_cover_pct | numeric | `tcc` |
| weather_code | int | `weather` |
| visibility_km_text | text | `vs_text` (keep as text, parse later) |
| file_sha256 | text | lineage |
Unique: (`adm4_code`, `valid_at`, `issued_at`).

## Reference (dimensions)

Raw reference tables, loaded by Python (`make load-boundaries`, replaced as a whole per
geoBoundaries version): `ref.province` (shape_id, name, iso_code, geom), `ref.regency`
(shape_id, name, province_shape_id, geom), `ref.boundary_version` (level, source_version,
file_sha256, licence, unit_count, loaded_at). The `dim_*` models below are built from them in dbt.

| Table | Grain | Notes |
|---|---|---|
| `dim_province` | province | code, name, geom |
| `dim_regency` | regency | code, name, province_code, geom |
| `dim_village` | polled village | adm4_code, name, regency_code, lat/lon centroid (from seed) |
| `dim_h3_cell` (P2) | H3 cell res 7 | province, regency, peat_share, land area |

## Gold

| Table | Grain | Key measures |
|---|---|---|
| `fct_hotspot_daily_regency` | regency × date | hotspot_count, high_conf_count, sum_frp, max_frp |
| `fct_forecast_latest` | village × valid hour | latest issued forecast only (view) |
| `fct_forecast_skill` (P2) | village × valid hour × lead time | difference between early and final forecasts |
| `fct_nrt_sp_reconciliation` (P2) | detection_key | matched / moved / dropped, distance_m, frp_delta |
| `fct_cell_day` (P2) | H3 cell × date | hotspots, max_frp, peat_share, nearest forecast |
| `feat_cell_day` (P4) | H3 cell × date | point-in-time features + label (hotspot on D+1) |
| `fct_cell_risk_daily` (P4) | H3 cell × date | model score, model_version |

## Lineage rule

Every silver and gold row can be traced to a `file_sha256` (directly or through dbt lineage).
If a number in the dashboard can't be traced to a bronze file, it's a bug.
