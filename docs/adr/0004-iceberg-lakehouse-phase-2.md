# ADR 0004 — Iceberg for history (Phase 2)

- Status: accepted for local evaluation, 2026-12-27
- Date: 2026-12-17

## Context
Phase 2 backfills 10+ years of FIRMS archive and keeps every NRT and SP version and every
forecast run. We need cheap storage, "as of date X" queries and safe schema changes.

## Decision
Use Iceberg v2 with monthly Parquet partitions. PyIceberg resolves snapshots and passes
Arrow batches to DuckDB. A single writer uses a local SQLite SQL catalog and a file lock.
This lets the Phase 1 VPS continue serving Postgres without a new service or volume.
Evaluate a private S3-compatible bucket (Cloudflare R2) and a durable shared catalog before
moving data off the development machine. Defer MinIO on the memory-constrained VPS.

## Alternatives considered
- **Keep everything in Postgres:** works at this size, but no time travel, and storage/backups
  grow with every version. Good answer to "why not Postgres?" must be measured: record table
  sizes and query times before switching.
- **Delta Lake:** similar features; Iceberg chosen for engine-neutral spec and DuckDB/PyIceberg
  support. Either would be defensible.
- **Plain Parquet folders:** no transactions, no snapshot history.

## Consequences
- Keep every snapshot during the pilot. Snapshot summaries store each committed batch's
  product and file hashes atomically with its observations. Expiring snapshots or changing
  branches requires a durable replacement dedup index first. Store catalog and data together.
- Reject the entire incoming batch on a contract error. The original bronze and sidecars
  remain available for investigation without writing quarantine rows to production.
- "As-of" queries become possible for reproducing old dashboards and leak-free training sets.
