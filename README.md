# 🔥 Bara — fire early-warning data platform for Indonesia

> Status: **Phase 1 — Foundation (in progress)**. See [docs/PLAN.md](docs/PLAN.md).

Bara collects satellite fire detections (NASA FIRMS) and weather forecasts (BMKG) every day,
keeps their full history — which the sources themselves do not — and turns them into tested,
query-ready tables, maps and (later) next-day fire-risk scores on an H3 grid.

It is a solo data-engineering project built to production habits: immutable raw data,
idempotent loads, data contracts, versioned facts, point-in-time correctness and lineage from
every number back to the file it came from.

## Why

Forest and land fires (karhutla) hit Indonesia every dry season. The raw signals are public,
but scattered, short-lived (BMKG keeps no forecast history) and revised after the fact (FIRMS
near-real-time data is later replaced). Bara makes them one reliable, historical dataset.

## Architecture

```mermaid
flowchart LR
  FIRMS[NASA FIRMS] --> I[Python ingest]
  BMKG[BMKG forecasts] --> I
  GEO[Boundaries / peatland] --> I
  I --> BR[(Bronze: raw files)]
  BR --> CT{Contracts}
  CT -- fail --> Q[(Quarantine)]
  CT -- pass --> SV[(Silver)] --> GD[(Gold)]
  GD --> DASH[Dashboard / Map / API]
  DAG[Dagster] -.-> I & SV & GD
```

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## Stack

| Phase 1 | Later phases |
|---|---|
| Python, Postgres + PostGIS, dbt, Dagster, Streamlit, Docker Compose, GitHub Actions | H3, MinIO + Iceberg, DuckDB, Redpanda, FastAPI, LightGBM |

## Quick start

```bash
make setup     # then put your FIRMS_MAP_KEY in .env
make up
make load-boundaries
make ingest-firms DAYS=3 && make ingest-bmkg
make dbt-build
make dashboard
```

Full instructions: [docs/RUNBOOK.md](docs/RUNBOOK.md)

## Design decisions

- Raw data is immutable; every load is idempotent (re-running a day adds zero rows).
- Revised data is versioned, never overwritten (FIRMS NRT → SP, every BMKG forecast run).
- Bad data stops at a contract and goes to quarantine; downstream models are skipped, not polluted.
- Features are point-in-time correct: only data available at prediction time is used.

Each decision has an ADR in [docs/adr/](docs/adr/).

## Metrics (updated weekly)

| Metric | Value |
|---|---|
| Days of continuous scheduled runs | – |
| FIRMS detections stored | – |
| BMKG forecast versions stored | – |
| dbt tests | – |

## Docs

- [Build plan](docs/PLAN.md) · [Architecture](docs/ARCHITECTURE.md) · [Data sources](docs/DATA_SOURCES.md)
- [Data model](docs/DATA_MODEL.md) · [Data contracts](docs/DATA_CONTRACTS.md) · [Runbook](docs/RUNBOOK.md)

## Data attribution

Fire data: NASA FIRMS. Weather forecasts: BMKG (Badan Meteorologi, Klimatologi, dan
Geofisika). Boundaries: geoBoundaries (CC BY 4.0).

## Author

Aditya Lucky Zulkarnaen — [github.com/AdityaZulkarnaen](https://github.com/AdityaZulkarnaen)
