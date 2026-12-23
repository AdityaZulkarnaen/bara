# Build Log — Bara

Weekly notes: what got done, what broke, what I learned. Interview gold — keep it honest.

## Template

### Week N (YYYY-MM-DD)
- Done:
- Broke / surprised me:
- Decision made (link ADR if any):
- Metrics: detections stored, forecast versions, tests, days of continuous runs
- Next week:

---

### Week 0 (2026-12-17)
- Done: project docs, build plan, ADRs 0001–0005.
- Next week: Phase 0 setup — repo, MAP_KEY, BMKG fixtures, docker compose.

### Week 0, continued (2026-12-17) — Phase 0 setup
- Done: git repo + public GitHub repo, MIT licence, uv project (Python 3.12), ruff, mypy
  --strict, pytest, pre-commit, GitHub Actions CI (lint + tests against a PostGIS service),
  docker compose Postgres 16 + PostGIS with `ops/ref/silver/gold` schemas, BMKG fixtures for
  3 villages (Jambi, Palembang, Palangka Raya), geoBoundaries ADM1 + ADM2 downloaded.
- Broke / surprised me:
  - BMKG's documented `api.bmkg.go.id` URL now 301-redirects to `www.bmkg.go.id/publik/cuaca/`.
    `cuaca` is a list of lists (one per day), only 17 three-hourly entries per run, and
    `analysis_date` has no timezone. Not every `PP.KK.CC.1001` code exists (Pekanbaru, Pontianak
    returned 404). Documented in `DATA_SOURCES.md`.
  - geoBoundaries is not CC BY 4.0: ADM1 is ODbL (OSM), ADM2 is CC BY 3.0 IGO, and both pre-date
    the 2022 Papua split → ADR 0006.
- Decision made: ADR 0006 (geoBoundaries gbOpen).
- MAP_KEY obtained. It only needs an email — the docs wrongly said Earthdata login. Limit is
  5,000 transactions / 10 min.
- Surprise: `VIIRS_SNPP_NRT` has no data after 2026-11-02; NOAA-20/21 and MODIS are live.
- Next: Phase 1.1 — shared HTTP client, bronze writer, `load_log`.

### Week 1, day 1 (2026-12-17) — Phase 1.1 ingestion
- Done: shared HTTP client (timeouts, retries with full jitter, Retry-After, rate limiter, key
  redaction), immutable bronze writer with sidecars (ADR 0007), `ops` migrations + `load_log`
  sha256 gate, FIRMS ingester (4 products × day), BMKG ingester + 50-village seed in 10
  peat-heavy regencies, boundary loader with contract checks (34 provinces, 519 regencies).
- Proved on real data: re-running FIRMS 2026-12-15..16 → 0 new files / 8 duplicates; BMKG
  second run → 0 new / 50 duplicates.
- Broke / surprised me:
  - httpx logs every request URL at INFO — that printed the FIRMS `MAP_KEY` in my terminal
    once. Fixed with a redacting log filter + httpx at WARNING, and a test that turns httpx
    logging to DEBUG and asserts the key never appears.
  - BMKG returns 17 *or* 19 entries per village, not a fixed count.
  - geoBoundaries ADM2 includes two lakes; Kepulauan Seribu falls outside the OSM Jakarta polygon.
- Decision made: ADR 0007 (bronze layout, sha256 dedup), ADR 0006 amendment.
- Metrics: 1,463 FIRMS detections (2 days), 944 BMKG forecast entries (1 run), 37 pytest tests.
- Next: Phase 1.2 — contracts + quarantine, dbt sources with freshness.

### Week 1, day 1 (cont.) — Phase 1.2 contracts
- Done: pydantic contracts for FIRMS (CSV) and BMKG (JSON), `raw` landing tables + loader with
  the 1 % quarantine rule (ADR 0008), chaos tests per source, dbt project with `raw`/`ops`
  sources, 22 source tests and freshness (FIRMS on `fetched_at`, BMKG on `issued_at`).
- Real data: all 57 bronze files passed (2,407 rows into `raw`, 0 quarantined); re-run loads 0.
- Learned: freshness on FIRMS acquisition time would warn every day — satellites pass only a
  few times a day — so it measures our loading instead (`fetched_at`).
- Metrics: 75 pytest tests, 22 dbt tests.
- Next: Phase 1.3 — staging, intermediate and mart models.

### Week 1, day 1 (cont.) — Phase 1.3 dbt models
- Done: staging, detection history (`int_firms__detection_versions`, SP-over-NRT `is_current`),
  forecast run history, dims, `fct_hotspot_daily_regency` (dense over fetched dates),
  `fct_forecast_latest`. 75 dbt tests incl. lineage and reconciliation tests.
- CI now runs the pipeline end to end on committed fixtures + simplified geoBoundaries, then
  `dbt build` — the same 87 nodes as locally.
- Real numbers (2 FIRMS days): 1,463 detections, 1,339 inside Indonesian regencies; top was
  Merauke (Papua) with 300 on 2026-12-15 — Sumatra is in its wet season.
- Surprise: one BMKG village coordinate sits 3.6 km offshore of the BPS coastline → nearest-
  regency fallback within 10 km, flagged in `dim_village.regency_match`.
- Next: Phase 1.4 — Dagster assets, schedules, failure alert.

### Week 1, day 1 (cont.) — Phase 1.4 orchestration
- Done: Dagster assets (bronze → raw → dbt via dagster-dbt; raw asset keys = dbt source keys,
  so lineage is automatic), jobs per source + `full_rebuild`, schedules (FIRMS 3-hourly, BMKG
  04:00/16:00 UTC), run-failure sensor → Discord/Slack webhook, docker compose webserver +
  daemon on Postgres storage, CI builds the image.
- Proved: `firms_pipeline` end to end (3 steps, 28 dbt nodes); `bmkg_pipeline` launched through
  the daemon in Docker (1 min 24 s). A failed contract fails the raw asset (test).
- Broke / surprised me: dagster rejects string annotations (`from __future__ import
  annotations`) on asset context; two compose services building one image tag race; BMKG
  re-published the same run with a shifted 3-hour grid for 7 villages.
- Next: turn on schedules and start the 14-day clock; Phase 1.5 — Streamlit, README, chaos CI.

### 2026-12-23 · Phase 1.5

- Shipped [Next.js + Leaflet](https://bara-dun.vercel.app/) with a Supabase snapshot.
  Both desktop and mobile checks exercised 517 district polygons, pagination,
  color preferences and weather sorting against the public site.
- The first scheduled FIRMS job started at 12:15 UTC and published at 12:16 UTC.
  The initial BMKG load was manual. Track both timers for 14 days.
- [CI run](https://github.com/AdityaZulkarnaen/bara/actions/runs/51364057819)
  passed the browser tests and the Dagster chaos test. Ten corrupt confidence values
  stopped the raw step. The dbt asset did not run and the gold table stayed intact.
- Verified the systemd failure handler with a separate probe. No external webhook set.
- Clean shallow clone, npm ci, production build and Chrome rendering took about 33 s
  on the development laptop with Node and Chrome installed. This measured the
  standalone dashboard only.
- On [a clean Ubuntu runner](https://github.com/AdityaZulkarnaen/bara/actions/runs/51365507926),
  `make setup`, `make up` and `make test` completed in 119 s. This covers Compose
  startup and tests, excluding a full-resolution import and live API calls.
- Added a journal audit for the 140 expected runs. Check the [VPS instructions](../deploy/vps/README.md)
  before marking the 14-day reliability criterion complete.
