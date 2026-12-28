# 🔥 Bara — fire early-warning data platform for Indonesia

**[Open the live map](https://bara-dun.vercel.app/)** · [Build plan](docs/PLAN.md) · [CI](https://github.com/AdityaZulkarnaen/bara/actions)

Phase 1.5 is live. The 14-day reliability check is in progress.

The separate [Phase 2 archive](docs/RUNBOOK.md#20232026-archive-verification) holds
**6,589,850 NASA FIRMS observations** in 142 monthly Iceberg snapshots on Cloudflare R2.
It spans January 2015 through October 2026. The final month contains MODIS only.
These counts include all source classes and locations in the regional bounding box.
The live dashboard still uses the Phase 1 pipeline.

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

## Dashboard

Choose a UTC date and a province. Click a district on the map to see its rank,
or select a ranked district to zoom in and compare its daily counts. The colors
encode satellite detections per district. A detection alone cannot confirm a fire.

### Run the demo with Node.js 22

```bash
git clone --depth 1 https://github.com/AdityaZulkarnaen/bara.git
cd bara/dashboard
npm ci
npm run build
npm start -- -p 3100
```

Open [localhost:3100](http://localhost:3100). The bundled December 2026 snapshot
runs without API keys or Docker. **Arsip lokal** identifies the sample. The live
site shows **Supabase** under **Sumber data**. [Dashboard setup and browser tests](dashboard/README.md).

![Bara dashboard](dashboard/preview-1360.png)

## Architecture

```mermaid
flowchart LR
  FIRMS[NASA FIRMS] --> I[Python ingest]
  BMKG[BMKG forecasts] --> I
  GEO[geoBoundaries] --> REF[(PostGIS boundaries)]
  I --> BR[(Bronze: raw files)]
  BR --> CT{Contracts}
  CT -- fail --> Q[(Quarantine)]
  CT -- pass --> RAW[(Raw)] --> SV[(dbt silver)] --> GD[(dbt gold)]
  REF --> SV
  GD --> PUB[Python export] --> SB[(Supabase)] --> DASH[Next.js and Leaflet on Vercel]
  SYS[systemd timers on VPS] -.-> I
```

The VPS runs one job at a time. The website reads a single public snapshot,
so the source Postgres database stays on loopback. [Architecture](docs/ARCHITECTURE.md)
and [VPS operations](deploy/vps/README.md).

## Stack

| Phase 1 | Phase 2 archive | Planned |
|---|---|---|
| Python, Postgres + PostGIS, dbt, Dagster, systemd, Next.js, Leaflet, Supabase, Vercel, GitHub Actions | H3, Iceberg, Parquet, DuckDB, Cloudflare R2, SQLite catalog | Redpanda, FastAPI, LightGBM |

## Run the full pipeline locally

Needs [uv](https://docs.astral.sh/uv/), Docker and GNU make (on Windows, use Git Bash with
`make` installed, or run the commands inside each `Makefile` target by hand).

After cloning, run these commands from the repository root. The first three
commands took [119 seconds on a fresh Ubuntu runner](https://github.com/AdityaZulkarnaen/bara/actions/runs/51365507926).
That timing excludes boundary imports and live API calls. Put a NASA FIRMS
`FIRMS_MAP_KEY` in `.env` after setup and before fetching live detections.

```bash
make setup     # uv sync, pre-commit hooks, .env from .env.example
make up        # Postgres 16 + PostGIS + Dagster (http://localhost:3000); `make up-db` = Postgres only
make test      # pytest, incl. a database check
make lint      # ruff + mypy --strict
make boundaries  # geoBoundaries provinces + regencies into data/reference/
make migrate     # ops tables: load_log, quarantine, ref boundaries
make load-boundaries            # provinces + regencies into PostGIS (once, ~6 min)
make ingest-firms DAYS=2        # FIRMS NRT → data/bronze + ops.load_log
make ingest-bmkg                # BMKG forecasts for 50 villages → data/bronze + ops.load_log
make load-raw                   # contracts → raw.* or ops.quarantine
make dbt-deps && make dbt-build # dbt seeds, models (silver, gold) + 75 tests
make dbt-freshness              # FIRMS / BMKG source freshness
```

Full instructions: [docs/RUNBOOK.md](docs/RUNBOOK.md)

## Design decisions

- Bronze retains every fetch. Identical content adds zero duplicate rows to raw.
- Revised FIRMS files and BMKG forecast runs retain their versions in silver.
- A file-level contract failure or more than 1% invalid rows stops the build for that source.
  [The CI chaos test](tests/ci_chaos.py) verifies quarantine and checks that gold stays intact.
- The VPS uses one dbt thread and a shared lock to fit within 908 MiB of RAM.

Each decision has an ADR in [docs/adr/](docs/adr/).

## VPS baseline · 23 December 2026

| Metric | Value |
|---|---|
| Full days of scheduled operation at baseline | 0 of 14 |
| FIRMS raw rows across the bounding box | 440 |
| UTC dates represented in gold | 2 |
| District-level detections across those dates | 343 |
| BMKG forecast versions stored | 900 |
| dbt tests | 75 |

The raw bounding box includes sea and neighboring countries. Gold counts only
deduplicated detections intersecting district polygons. The latest day was partial.

## Docs

- [Build plan](docs/PLAN.md) · [Architecture](docs/ARCHITECTURE.md) · [Data sources](docs/DATA_SOURCES.md)
- [Data model](docs/DATA_MODEL.md) · [Data contracts](docs/DATA_CONTRACTS.md) · [Runbook](docs/RUNBOOK.md)

## Data attribution

Fire data: NASA FIRMS. Weather forecasts: BMKG (Badan Meteorologi, Klimatologi, dan
Geofisika). Boundaries: geoBoundaries — provinces © OpenStreetMap contributors (ODbL 1.0),
regencies BPS / OCHA ROAP (CC BY 3.0 IGO).

## Author

Aditya Lucky Zulkarnaen — [github.com/AdityaZulkarnaen](https://github.com/AdityaZulkarnaen)
