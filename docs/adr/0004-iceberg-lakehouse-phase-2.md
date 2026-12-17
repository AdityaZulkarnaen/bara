# ADR 0004 — Iceberg on MinIO for history (Phase 2)

- Status: proposed
- Date: 2026-12-17

## Context
Phase 2 backfills 10+ years of FIRMS archive and keeps every NRT and SP version and every
forecast run. We need cheap storage, "as of date X" queries and safe schema changes.

## Decision
Apache Iceberg tables on MinIO (S3-compatible), catalog via PyIceberg's SQL catalog backed by
Postgres. Query with DuckDB (and Spark only if DuckDB proves too slow — write a new ADR first).
Postgres remains the serving database.

## Alternatives considered
- **Keep everything in Postgres:** works at this size, but no time travel, and storage/backups
  grow with every version. Good answer to "why not Postgres?" must be measured: record table
  sizes and query times before switching.
- **Delta Lake:** similar features; Iceberg chosen for engine-neutral spec and DuckDB/PyIceberg
  support. Either would be defensible.
- **Plain Parquet folders:** no transactions, no snapshot history.

## Consequences
- New moving parts (MinIO, catalog). Document setup in RUNBOOK.
- "As-of" queries become possible for reproducing old dashboards and leak-free training sets.
