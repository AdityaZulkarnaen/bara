# Build Plan — Bara

Five phases. Each phase ends in something complete that can go on a CV and be demoed.
Production promotion requires the previous phase's exit criteria. On 2026-12-27 the owner
approved isolated Phase 2 development alongside the ongoing Phase 1 reliability run.

| Phase | Name | Target length | Outcome |
|---|---|---|---|
| 1 | Foundation | 3–4 weeks | Daily, tested, scheduled batch pipeline on Postgres |
| 2 | Lakehouse | +4 weeks | Iceberg, multi-year backfill, H3 grid, NRT→SP revisions |
| 3 | Streaming | +4 weeks | Live hotspot stream, real-time map, alerts per province |
| 4 | Prediction | +4–8 weeks | Point-in-time feature tables and a next-day fire-risk model |
| 5 | Moonshot | open | Drone ground truth, public API, open-source release, write-up |

Status legend: `[ ]` todo · `[~]` in progress · `[x]` done

---

## Phase 0 — Setup (2–3 days)

- [x] Create the GitHub repo (public), add these docs, MIT licence, `.gitignore`.
- [x] Request a free NASA FIRMS `MAP_KEY` (email only — no Earthdata login). Store in `.env`.
- [x] Check the BMKG forecast endpoint by hand for 3 villages (adm4 codes) and save the
      responses as fixtures.
- [x] Download admin boundaries (provinces, regencies) — see `DATA_SOURCES.md` for licence.
      geoBoundaries gbOpen via `make boundaries` (ADR 0006).
- [x] `uv init`, `ruff`, `mypy`, `pre-commit`, `pytest` set up; CI runs lint + tests on push.
- [x] `docker-compose.yml` with Postgres 16 + PostGIS. `make up` works.

**Exit:** `make setup && make up && make test` passes on a clean clone.

---

## Phase 1 — Foundation (weeks 1–4)

Goal: one complete, boring, reliable batch pipeline. This is the CV-ready milestone.

### 1.1 Ingestion
- [x] Shared HTTP client: timeouts, retries (exponential backoff + jitter), rate limiter,
      `MAP_KEY` redaction in logged URLs.
- [x] Bronze writer: saves raw bytes to `data/bronze/{source}/{yyyy}/{mm}/{dd}/{run_id}/{part}.{ext}`
      with a sidecar `.meta.json` (source, url, fetched_at, sha256, http status, row count).
- [x] `load_log` table: one row per bronze file; a file with the same sha256 is never loaded twice.
- [x] FIRMS ingester: VIIRS_SNPP_NRT, VIIRS_NOAA20_NRT, VIIRS_NOAA21_NRT and MODIS_NRT over
      Indonesia's bounding box, `day_range` 1–5, chunked by day.
- [x] BMKG ingester: 3-day forecast for a configured list of villages (start with ~50 in
      Riau, Jambi, South Sumatra, West/Central Kalimantan). Respect 60 req/min.
- [x] Boundaries loader: provinces + regencies into PostGIS once (reference data).

### 1.2 Contracts and quality
- [x] Pydantic/pandera contract per source (see `DATA_CONTRACTS.md`); failures are written to
      `quarantine` with the reason, and the run is marked failed.
- [x] dbt sources with freshness checks (FIRMS warn > 6 h, error > 24 h; BMKG warn > 14 h).

### 1.3 Modelling (dbt on Postgres)
- [x] `stg_firms__detections`, `stg_bmkg__forecasts` (typed, renamed, UTC).
- [x] `int_firms__detections_dedup` — one row per detection key, latest version wins for
      "current" views, all versions kept in the history table.
- [x] `int_bmkg__forecast_versions` — one row per (village, valid_at, issued_at).
- [x] `fct_hotspot_daily_regency` — hotspot counts and FRP per regency per day.
- [x] `fct_forecast_latest` — latest forecast per village per valid hour.
- [x] ≥ 30 dbt tests total, all passing. (75)

### 1.4 Orchestration
- [x] Dagster assets for each ingester and the dbt project (`dagster-dbt`).
- [x] Schedules: FIRMS every 3 h, BMKG twice a day after BMKG's update.
- [x] Failure reporting via Dagster and systemd. The VPS logs failures locally.
      Discord/Slack delivery remains unverified until a webhook is configured.

### 1.5 Show it
- [x] Next.js dashboard: daily hotspot map, regency trends, source timestamps and BMKG forecasts.
- [x] Publish the VPS snapshot to Supabase and verify [the public dashboard](https://bara-dun.vercel.app/).
- [x] README with architecture diagram, how to run, design decisions, and screenshots.
- [x] Chaos test in CI: malformed FIRMS rows → contract fails → gold models skipped.

**Exit criteria**
- [~] Pipeline has run on schedule for 14 consecutive days with no manual fixes.
- [x] Reprocessing unchanged input adds zero duplicate rows (FIRMS and BMKG tests).
- [x] Fresh checkout under 15 minutes with prerequisites installed. Dashboard demo
      took 33 s locally. CI ran setup, Compose startup and tests in 119 s.
      Live ingestion and full-resolution boundary import are separate steps.
- [x] Numbers recorded for the CV in the README baseline.

---

## Phase 2 — Lakehouse (weeks 5–8)

Goal: history at scale, revisions handled properly, everything on one spatial grid.

- [x] [ADR 0004](adr/0004-iceberg-lakehouse-phase-2.md) for Iceberg evaluation.
- [x] Local Iceberg, SQL catalog, monthly Parquet, DuckDB and as-of replay tests.
- [~] R2 Iceberg read/write verified with the budgeted adapter and local SQLite.
      Confirm bucket privacy and shared catalog recovery before production migration.
- [ ] Bronze moves to object storage; silver and gold become Iceberg tables. Postgres stays for
      serving and the API.
- [x] [Resumable SP import](RUNBOOK.md#import-archive-months) by month or range with `backfill_log`.
- [x] [2015 pilot](RUNBOOK.md#2015-archive-verification): 1,110,463 SP observations
      verified from R2 over 365 UTC dates. A full replay added zero rows.
- [x] [2016–2019 archive](RUNBOOK.md#20162019-archive-verification): 48 monthly
      snapshots and 1,825,225 verified rows, including NOAA-20 from April 2018.
- [x] [2020–2022 archive](RUNBOOK.md#20202022-archive-verification): 36 monthly
      snapshots, 581,925 verified rows, zero new rows on replay.
- [x] [2023–2026 archive](RUNBOOK.md#20232026-archive-verification): 46 months,
      3,072,237 verified rows. VIIRS through September 2026, MODIS through October.
- [~] The regional SP backfill covers all complete months available on 2026-12-28.
      Apply the national boundary filter and ingest later releases as they become available.
- [~] NRT → SP reconciliation: exact keys keep both versions and prefer SP via `is_current`.
      Shifted matches and a report of changed or disappeared NRT detections remain open.
- [~] H3 resolution 7 for detection points done. Polygon coverage still pending.
- [ ] Peatland layer (licence permitting) joined to cells.
- [ ] `fct_cell_day` — one row per H3 cell per day: hotspots, max FRP, peat share,
      admin area.
- [ ] Data catalog page generated from dbt docs, published on GitHub Pages.

**Exit:** ≥ 10 years of detections queryable; a query "as of" a past date via Iceberg time
travel works; NRT→SP report is reproducible.

---

## Phase 3 — Streaming (weeks 9–12)

Goal: minutes, not hours. Only start if Phase 2 is done.

- [ ] ADR: what latency is needed and why polling + Redpanda beats more cron.
- [ ] Redpanda in docker compose; topic `firms.detections.nrt` keyed by detection key.
- [ ] Poller publishes new detections every 10–15 min (dedup by key before publishing).
- [ ] Consumer writes to Iceberg (micro-batches) and Postgres (serving).
- [ ] Exactly-once-in-effect: replaying a topic from offset 0 does not change gold.
- [ ] Alert rule: N new hotspots in a regency within 6 h on peatland → webhook message.
- [ ] Live map (FastAPI + WebSocket + Leaflet/MapLibre), reusing Socket.IO experience.

**Exit:** a detection appears on the map within 20 min of FIRMS publishing it; replay test passes.

---

## Phase 4 — Prediction (weeks 13–20)

Goal: show data engineering for ML, not ML for its own sake.

- [ ] Feature table `feat_cell_day` built point-in-time: weather features use only forecasts
      issued before the prediction cut-off; hotspot features use only data published by then.
- [ ] Label: any hotspot in the cell on day D+1.
- [ ] Time-based train/validation/test split (no random split). Document leakage checks.
- [ ] Baseline (yesterday's hotspots) vs gradient boosting (LightGBM). Report precision/recall
      at a fixed alert budget.
- [ ] Daily batch scoring written to `fct_cell_risk_daily`; risk layer on the map.
- [ ] Model card in `docs/MODEL_CARD.md`.

**Exit:** model beats the baseline on the held-out season; scores are produced daily by the
pipeline, not a notebook.

---

## Phase 5 — Moonshot (optional)

- [ ] Ground truth from GAMAFORCE drone flights (needs team permission): compare drone
      coverage/burn footprints with satellite detections.
- [ ] Sentinel-2 burned-area index (dNBR) for selected regencies.
- [ ] Public read-only API with rate limiting and OpenAPI docs.
- [ ] Data quality dashboard over time (contract failures, freshness, row counts).
- [ ] Write-up: blog post / Medium article; short demo video.

---

## Weekly routine

1. Monday: pick ≤ 5 tasks from the current phase.
2. Daily: commit, tick boxes.
3. Friday: update README screenshots/metrics; note blockers in `docs/LOG.md`.
