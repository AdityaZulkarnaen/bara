# Architecture — Bara

## Overview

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
| Bronze | Local files in `data/bronze/` | MinIO (S3) | Immutable, raw bytes + metadata |
| Raw | Postgres schema `raw` | Iceberg tables | Contract-passing records, typed, not transformed (ADR 0008) |
| Silver | Postgres schema `silver` | Iceberg tables | Typed, UTC, deduped, all versions kept |
| Gold | Postgres schema `gold` | Iceberg + Postgres serving copy | Business-ready facts and features |
| Serving | Postgres + PostGIS | Postgres + PostGIS | What the API and map read |

## Components and why they exist

Every tool must answer "why not just Postgres?". If it can't, it doesn't go in.

| Component | Phase | Why |
|---|---|---|
| Python ingesters | 1 | Simple, testable, run without the orchestrator |
| Postgres + PostGIS | 1 | Known tool; spatial joins; serving layer for the API |
| dbt | 1 | SQL models with tests, docs and lineage; standard in DE jobs |
| Dagster | 1 | Asset-based orchestration, built-in lineage, first-class dbt integration (ADR 0002) |
| Streamlit | 1 | Fastest way to show results; replaced by the live map later |
| H3 | 2 | One grid to join points, polygons and rasters of different resolutions (ADR 0003) |
| MinIO + Iceberg | 2 | Years of history cheaply; time travel for "as-of" queries; schema evolution (ADR 0004) |
| DuckDB | 2 | Fast local analytics over Iceberg/Parquet without a cluster |
| Redpanda | 3 | Replayable log of detections; decouples polling from consumers (ADR 0005) |
| FastAPI + WebSocket | 3 | Live map and public API; reuses Socket.IO experience |
| LightGBM | 4 | Strong tabular baseline; the point is the feature pipeline, not the model |

## Key design patterns

**Idempotent loads.** Each bronze file has a sha256 in `load_log`. Silver tables merge on
natural keys. Re-running a window = no change.

**Versioned facts.** Revised data never overwrites. FIRMS detections carry `product`
(`NRT`/`SP`) and `is_current`. Forecasts carry `issued_at`. "Latest" is a view, not the table.

**Point-in-time joins.** Features for day D join forecasts with `issued_at <= cutoff(D)` and
detections with `published_at <= cutoff(D)`. `published_at` = first time we fetched it.

**Contracts at the boundary.** Bad data stops at silver with a quarantine record. Gold models
depend on contract-passing assets, so failures skip downstream instead of polluting it.

**Zero-cost constraint.** Everything runs on one machine (laptop or a small VPS) with docker
compose. This is a design constraint, documented, not an apology.

## Deployment (target)

- Phase 1: laptop + GitHub Actions for CI. Optional: small VPS running docker compose so the
  pipeline runs every day.
- Phase 3+: VPS required for always-on streaming. Caddy for HTTPS, nightly backups of Postgres
  and the Iceberg catalog.
