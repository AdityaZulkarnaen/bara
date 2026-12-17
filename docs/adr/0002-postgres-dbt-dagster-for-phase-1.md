# ADR 0002 — Postgres + dbt + Dagster for Phase 1

- Status: accepted
- Date: 2026-12-17

## Context
Phase 1 needs a reliable daily batch pipeline that one person can build in ~4 weeks. Data
volume is small (thousands of detections and forecast rows per day).

## Decision
- **Postgres 16 + PostGIS** as warehouse and serving database.
- **dbt** for all SQL transformations and tests.
- **Dagster** for orchestration (software-defined assets, `dagster-dbt`).

## Alternatives considered
- **DuckDB as warehouse:** great for analytics, but Phase 1 also needs a serving DB with
  spatial queries for the dashboard/API. DuckDB joins in Phase 2 as the lakehouse query engine.
- **Airflow:** most common in job ads, but task-based; Dagster's asset model, lineage view and
  dbt integration fit a data-first project better and are quicker to set up solo. The
  concepts (DAGs, schedules, sensors, retries) transfer directly. Revisit if target employers
  require Airflow specifically.
- **GitHub Actions cron only:** fine for ingestion, but no lineage, asset view or backfill UI.

## Consequences
- Familiar stack (Postgres already used in SPE project) keeps Phase 1 fast.
- Postgres will not be the long-term store for 10+ years of history → Phase 2 (ADR 0004).
