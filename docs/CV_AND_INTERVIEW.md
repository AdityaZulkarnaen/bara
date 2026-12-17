# CV and Interview Guide — Bara

Fill in the numbers from the README metrics table. Never put a number on the CV that the repo
can't show.

## CV bullets by phase

**After Phase 1**
- Built a scheduled pipeline that collects NASA FIRMS fire detections and BMKG forecasts for
  Indonesia and keeps their full history, which the sources do not (Python, Postgres/PostGIS,
  dbt, Dagster); [N] detections and [N] forecast versions over [N] days.
- Wrote [N] dbt tests and data contracts; bad records go to quarantine and stop downstream
  models, and re-running any day adds zero duplicate rows.

**After Phase 2**
- Backfilled [N] years ([N] million rows) of satellite fire data into an Iceberg lakehouse on
  MinIO; near-real-time detections are reconciled with reprocessed ones without losing history.
- Joined points, forecasts and peatland polygons on an H3 grid to build daily fire facts per
  ~5 km² cell across Indonesia.

**After Phase 3–4**
- Streamed new detections through Redpanda to a live map within ~[N] minutes; replaying the
  stream leaves results unchanged.
- Built point-in-time feature tables for next-day fire risk; model beats a persistence baseline
  ([metric]) on a held-out fire season.

## Questions to prepare (with where the answer lives)

| Question | Answer source |
|---|---|
| Why not just Postgres? | ADR 0004, measured table sizes/query times |
| Why Dagster and not Airflow? | ADR 0002 |
| How do you make loads idempotent? | `load_log` sha256 + merge on natural keys |
| What if the source changes its schema? | Contracts → quarantine → alert; RUNBOOK |
| How do you handle late or revised data? | NRT→SP versioning, `is_current`, reconciliation fact |
| What is point-in-time correctness and why does it matter? | `issued_at` / `first_seen_at`; TB app leakage story |
| How would this scale 100×? | Partitioning by date/cell, Iceberg + Spark, parallel ingestion within rate limits |
| What would you do differently? | Keep `docs/LOG.md` notes; pick one real mistake |
| What does it cost to run? | Zero-cost constraint: one VPS / laptop |

## 60-second pitch

"Bara is a data platform for forest-fire early warning in Indonesia. NASA publishes satellite
fire detections and BMKG publishes forecasts, but BMKG keeps no history and NASA revises its
data later. I built a pipeline that stores every version, checks every file against a
contract, and models it in dbt on an H3 grid, so you can ask what was known on any past day.
It runs on a schedule for free, and re-running it never creates duplicates."
