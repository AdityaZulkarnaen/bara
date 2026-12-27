# Architecture — Bara

## Phase 1 deployment

The [public map](https://bara-dun.vercel.app/) reads the latest published snapshot.
The [VPS runner](../deploy/vps/run.sh) holds a lock across ingestion, validation,
dbt build and export. A nonzero exit stops the remaining steps. The systemd
failure handler writes to the journal and can forward a short alert.

Supabase holds one JSON document with up to 30 UTC dates, district summaries,
village forecasts and source timestamps. A successful upsert replaces the whole
document. The Next.js server reads it with a publishable key and caches the result
for five minutes. The dated demo is labeled when used as a fallback.

## Roadmap overview

```mermaid
flowchart LR
  subgraph Sources
    F[NASA FIRMS<br/>VIIRS / MODIS]
    B[BMKG<br/>3-day forecast]
    G[Boundaries<br/>+ peatland]
    D[GAMAFORCE drone<br/>Phase 5]
  end

  subgraph Ingest["Ingest (Python)"]
    I1[HTTP client<br/>retry · rate limit]
    C[Contracts<br/>pydantic / pandera]
    Q[(quarantine)]
  end

  subgraph Storage
    BR[(Bronze<br/>raw files)]
    SV[(Silver<br/>typed, deduped, versioned)]
    GD[(Gold<br/>facts · features)]
  end

  subgraph Serve
    API[FastAPI]
    MAP[Live map]
    DB[Dashboard]
    AL[Alerts]
  end

  F & B & G & D --> I1 --> BR
  BR --> C
  C -- fails --> Q
  C -- passes --> SV --> GD
  GD --> API & MAP & DB & AL
  O[Dagster<br/>schedules · sensors · lineage] -.-> Ingest & SV & GD
```

## Layers

| Layer | Phase 1 | Phase 2+ | Rule |
|---|---|---|---|
| Bronze | Local files in `data/bronze/` | Private object storage after local pilot | Immutable, raw bytes + metadata |
| Raw | Postgres schema `raw` | Iceberg tables | Contract-passing records, typed, not transformed (ADR 0008) |
| Silver | Postgres schema `silver` | Iceberg tables | Typed, UTC, deduped, all versions kept |
| Gold | Postgres schema `gold` | Iceberg + Postgres serving copy | Business-ready facts and features |
| Serving | Supabase snapshot | Postgres + PostGIS | Data for the dashboard and planned API |

## Components and why they exist

Every tool must answer "why not just Postgres?". If it can't, it doesn't go in.

| Component | Phase | Why |
|---|---|---|
| Python ingesters | 1 | Simple, testable, run without the orchestrator |
| Postgres + PostGIS | 1 | Known tool; spatial joins; serving layer for the API |
| dbt | 1 | SQL models with tests, docs and lineage; standard in DE jobs |
| Dagster | 1 | Asset-based orchestration, built-in lineage, first-class dbt integration (ADR 0002) |
| systemd | 1 | Low-memory VPS scheduling and failure reporting |
| Supabase, Vercel, Next.js and Leaflet | 1 | Public district map with the source database isolated on the VPS |
| H3 | 2 | One grid to join points, polygons and rasters of different resolutions (ADR 0003) |
| Iceberg | 2 | Monthly Parquet partitions, snapshot queries and schema evolution (ADR 0004) |
| DuckDB | 2 | Fast local analytics over Iceberg/Parquet without a cluster |
| Redpanda | 3 | Replayable log of detections; decouples polling from consumers (ADR 0005) |
| FastAPI + WebSocket | 3 | Live map and public API; reuses Socket.IO experience |
| LightGBM | 4 | Strong tabular baseline; the point is the feature pipeline, not the model |

## Key design patterns

**Idempotent loads.** Each distinct bronze payload has a SHA-256 in `load_log`.
Refetching identical bytes leaves raw unchanged. Revised payloads can add versions.

**Versioned facts.** Silver keeps FIRMS and forecast versions. The latest forecast
view selects the newest issue for each village and valid hour. Phase 2 will reconcile
FIRMS NRT with SP archive data.

**Planned point-in-time joins.** Features for day D will join forecasts with `issued_at <= cutoff(D)` and
detections with `published_at <= cutoff(D)`. `published_at` = first time we fetched it.

**Contracts at the boundary.** Rejected records enter quarantine before raw. Gold models
depend on contract-passing assets, so failures skip downstream instead of polluting it.

## Environments

- Phase 1: Docker Compose and Dagster locally, GitHub Actions for CI, native
  Postgres 18 + PostGIS with systemd on the 908 MiB VPS. Keep Dagster schedules
  disabled against that database to avoid duplicate ingestion.
- Phase 2 pilot: optional Python extra, local SQLite catalog, Iceberg observations and
  DuckDB views. See [local runbook](RUNBOOK.md#local-phase-2-pilot). The production VPS
  continues running Phase 1 independently.
- Phase 3+: VPS required for always-on streaming. Caddy for HTTPS, nightly backups of Postgres
  and the Iceberg catalog.
