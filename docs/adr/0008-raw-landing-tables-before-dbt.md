# ADR 0008 — Contract-checked `raw` landing tables between bronze and dbt

- Status: accepted
- Date: 2026-12-17

## Context
Contracts must run on every response before anything reaches silver, and a failure must stop
downstream models instead of dropping rows. At the same time, `CLAUDE.md` puts all SQL
transformations in dbt. Something has to move validated bronze records into Postgres so dbt
can read them, without doing dbt's job (renaming, keys, dedup, versioning) in Python.

## Decision
Add a `raw` schema of landing tables — `raw.firms_detections`, `raw.bmkg_forecasts` —
written only by `bara.ingest.raw_loader`:
- One row per record per bronze file; primary key `(file_sha256, row_number)` = lineage.
- Columns are the source's own names and values, **typed** by the contract (pydantic), not
  transformed. The only conversions are the ones the rules require at ingest: BMKG
  `utc_datetime` / `analysis_date` → `timestamptz` UTC (`valid_at`, `issued_at`).
- Per file, in one transaction: file-level failure → `failed`; more than 1 % bad rows →
  `quarantined` and nothing loaded; otherwise good rows load and bad rows (≤ 1 %) go to
  `ops.quarantine`. The run exits non-zero if any file is `failed` or `quarantined`.
- dbt declares `raw` as sources (with freshness) and builds silver and gold from them.

## Alternatives considered
- **Validate in dbt only (load everything as text, test afterwards):** a test failure comes
  after bad rows are already in the warehouse, and record-level quarantine with reasons is
  awkward in SQL.
- **Python writes silver directly (`silver.firms_detections` with detection keys):** puts key
  generation, dedup and versioning — business logic — outside dbt, untested by dbt tests.
- **pandera for file-level checks:** another dependency for checks that are a few lines of
  Python here (header set, JSON shape). Revisit if contracts grow.

## Consequences
- One more layer to explain, but each layer has one job: bronze = what we fetched, raw = what
  passed the contract, silver/gold = what dbt made of it.
- Re-running is safe: only `fetched` files are picked up and inserts are `ON CONFLICT DO
  NOTHING`. A quarantined file stays quarantined until someone decides; re-processing it is a
  manual `UPDATE ops.load_log SET status = 'fetched'` after fixing the contract (RUNBOOK).
