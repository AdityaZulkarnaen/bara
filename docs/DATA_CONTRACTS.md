# Data Contracts — Bara

A contract says what a source must look like before it reaches silver. Contracts live in
`src/bara/contracts/` (pydantic models for records, pandera for whole files) and are mirrored by
dbt tests on silver.

**Failure policy**
- **Record-level failure** (one bad row): row goes to `ops.quarantine`; load continues if the
  bad share is ≤ 1 % of the file. Above 1 % the whole file is quarantined.
- **File-level failure** (wrong columns, not CSV/JSON, HTTP error): file status `failed`,
  Dagster asset fails, downstream gold is skipped, alert is sent.
- Never coerce silently. If a value is fixed (e.g. `acq_time` padding), the rule is written here.

**Implementation** (ADR 0008): `src/bara/contracts/{firms,bmkg}.py`, run by
`bara.ingest.raw_loader` (`make load-raw`) on every `ops.load_log` row in status `fetched`.
Outcomes per file: `loaded` (good rows → `raw.*`, ≤ 1 % bad rows → quarantine), `quarantined`
(> 1 % bad rows; every bad row quarantined, nothing loaded), `failed` (file-level; one
quarantine row with `row_number` null). The run exits 1 if any file is `quarantined` or
`failed`. Contract versions: `firms_csv_v1`, `bmkg_json_v1` (stored in `quarantine.contract`).
Note: a 19-entry BMKG file with one bad entry is 5 % bad → the whole file is quarantined.

---

## FIRMS (CSV)

**File-level**
- Header contains exactly the expected columns for the instrument (VIIRS or MODIS), any order.
- The isolated SP reader uses `firms_sp_csv_v1` and also requires `type` (integer 0–3).
  The Phase 1 loader continues to accept only NRT products.
- Content type is CSV; first line is the header even when there are no rows.

**Record-level**
| Field | Rule |
|---|---|
| latitude | −11.5 ≤ x ≤ 6.5 (Indonesia box with margin) |
| longitude | 94.5 ≤ x ≤ 141.5 |
| acq_date | valid date, not in the future, ≥ 2000-11-01 |
| acq_time | 1–4 digits, 0000–2359 after left-padding (minutes ≤ 59); original string is stored |
| confidence (VIIRS) | in {`l`,`n`,`h`} |
| confidence (MODIS) | integer 0–100 |
| frp | ≥ 0 |
| daynight | in {`D`,`N`} |
| satellite | in the known set for the source product: SNPP `N`, NOAA-20 `N20`, NOAA-21 `N21`, MODIS `Aqua`/`Terra` |
| scan, track, brightness columns | > 0 |

**Freshness:** dbt source freshness on `raw.firms_detections.fetched_at` — warn 6 h, error 24 h:
no new FIRMS content loaded in that time. Acquisition time is not used: satellites pass over
Indonesia only a few times a day, so the newest detection is often > 6 h old. Check
`/api/missing_data/` before treating a quiet day as an outage.

---

## BMKG (JSON)

**File-level**
- JSON parses; contains location metadata and a non-empty list of forecast entries.
- The location's adm4 code equals the requested code.

**Record-level**
| Field | Rule |
|---|---|
| utc_datetime | `YYYY-MM-DD HH:MM:SS`, no zone (UTC); within [fetch − 6 h, fetch + 4 days] |
| analysis_date | ISO, no zone (UTC); ≤ fetch time |
| t | −5 ≤ x ≤ 45 °C |
| hu | 0 ≤ x ≤ 100 |
| ws | 0 ≤ x ≤ 200 km/h |
| tcc | 0 ≤ x ≤ 100 |
| wd | in the 16-point compass set (no other variant seen yet; a new one will be quarantined) |
| weather | integer |

**Freshness:** newest `issued_at` within 14 h (warn) / 24 h (error) — dbt source freshness on
`raw.bmkg_forecasts.issued_at`.

---

## Boundaries

- Geometries valid (`ST_IsValid`) after `ST_MakeValid`.
- Province count matches the expected number for the dataset version (record it).
- Every regency has a parent province.

---

## dbt test checklist (silver and gold)

- `unique` + `not_null` on every grain key.
- `accepted_values` on enums (`product`, `confidence`, `daynight`).
- Range tests (`dbt_utils.accepted_range`) mirroring the tables above.
- `relationships`: regency → province, village → regency, detections → regency (after spatial join).
- Source freshness as above.
- Custom: no `fct_*` row without lineage to `ops.load_log`.
