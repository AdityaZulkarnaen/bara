# CLAUDE.md — Bara

Bara is a solo data-engineering project: an early-warning data platform for forest and land fires
(karhutla) in Indonesia. It ingests satellite fire detections, weather forecasts and geospatial
reference data, models them on an H3 grid, and serves fire-risk features, maps and an API.

The goal is twofold: a working platform, and a portfolio piece that proves data-engineering
skills (pipelines, modelling, data quality, orchestration, lakehouse, streaming) to recruiters.
Every decision should be explainable in an interview.

## Read first

- `docs/PLAN.md` — the build plan. Work on the current phase only. Tick tasks when done.
- `docs/ARCHITECTURE.md` — components, layers and why each tool exists.
- `docs/DATA_SOURCES.md` — source APIs, limits, licences, quirks.
- `docs/DATA_MODEL.md` — every table: grain, keys, columns, layer.
- `docs/DATA_CONTRACTS.md` — what each source must look like, and what happens when it doesn't.
- `docs/adr/` — architecture decision records. Add one for every non-obvious choice.
- `docs/RUNBOOK.md` — how to run, backfill, re-run and recover.

## Current phase

Phase 1 remains in production during the reliability run. Isolated Phase 2 lakehouse work
is approved in parallel (see `docs/PLAN.md`). Keep optional dependencies off the VPS.
Later phases remain gated.

## Rules

### Data
- **Bronze is immutable.** Raw API responses are saved byte-for-byte with load metadata
  (`_source`, `_request_url`, `_fetched_at`, `_file_sha256`). Never edit or delete bronze files.
- **Every load is idempotent.** Re-running any job for the same window must not create
  duplicates. Use natural keys plus `MERGE`/`INSERT ... ON CONFLICT`, and the `load_log` table.
- **Never lose history.** Revised data (FIRMS NRT → SP, newer BMKG forecast runs) is added as a
  new version, not written over the old one.
- **Point-in-time correctness.** Anything used as a model feature must only use data that was
  available at prediction time. Forecasts are keyed by `issued_at`, not just `valid_at`.
- **All timestamps are UTC `timestamptz`.** Convert BMKG local times (WIB/WITA/WIT) on ingest.
  Keep the original string in bronze.
- **Geometry:** WGS 84 (EPSG:4326). Spatial joins go through H3 cells (default resolution 7,
  see ADR 0003). Store H3 indexes as `UBIGINT`/`BIGINT`, not strings, in silver and gold.

### Code
- Python 3.12, managed with `uv`. Type hints everywhere; `ruff` + `mypy --strict` on `src/`.
- Ingestion code is plain Python modules under `src/bara/ingest/`; orchestration wraps them
  (Dagster assets in `src/bara/orchestration/`). Ingest code must run without Dagster.
- SQL transformations live in dbt (`transform/`). No business logic in Python that belongs in SQL.
- HTTP: one shared client with timeouts, retries with exponential backoff and jitter, and
  per-source rate limiting. Respect each source's limit in `docs/DATA_SOURCES.md`.
- Validate every API response against its contract before writing silver. A failed contract
  stops downstream models; it never silently drops rows.

### Secrets
- Secrets live only in `.env` (git-ignored). `.env.example` has placeholders only.
- Never print, log or commit a key. Never put a key in a URL that gets logged — redact
  `MAP_KEY` in `_request_url` before storing it.

### Testing
- Unit tests (`pytest`) for parsing, key generation and time conversion, using fixtures saved
  from real responses in `tests/fixtures/`.
- dbt tests for every model: `unique` + `not_null` on keys, accepted values, ranges, and
  freshness on sources.
- One "chaos" test per source: feed malformed records and assert the pipeline stops before gold.

### Git
- Conventional commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`). Small commits.
- Update `docs/PLAN.md` checkboxes and, if a choice changed, add an ADR in the same PR.

## Commands (planned — create these as the project grows)

```bash
make setup          # uv sync, pre-commit install, copy .env.example -> .env if missing
make up / make down # docker compose: postgres, dagster (later: minio, redpanda)
make ingest-firms DATE=2026-12-01 DAYS=1
make ingest-bmkg
make dbt-build      # dbt build (run + test)
make test           # pytest + dbt test
make lint           # ruff, mypy, sqlfluff
make backfill SOURCE=firms START=2024-01-01 END=2024-12-31
```

## Repository layout (target)

```
bara/
├── CLAUDE.md
├── README.md
├── docker-compose.yml
├── Makefile
├── pyproject.toml
├── .env.example
├── src/bara/
│   ├── ingest/          # firms.py, bmkg.py, boundaries.py, http.py, storage.py
│   ├── contracts/       # pydantic/pandera schemas per source
│   ├── geo/             # h3 helpers, polygon -> cells
│   └── orchestration/   # dagster definitions, schedules, sensors
├── transform/           # dbt project: models/staging, intermediate, marts
├── data/                # local bronze landing zone (git-ignored)
├── tests/               # pytest + fixtures
├── dashboards/          # streamlit or metabase exports
└── docs/
```

## When unsure

Prefer the simplest thing that keeps the rules above. If a new tool is tempting, first write
the ADR explaining what Postgres/DuckDB alone cannot do. If an API behaves differently from
`docs/DATA_SOURCES.md`, update the doc before writing code around it.
