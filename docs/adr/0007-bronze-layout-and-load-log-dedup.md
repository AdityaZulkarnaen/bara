# ADR 0007 — Bronze layout and content-hash dedup in `load_log`

- Status: accepted
- Date: 2026-12-17

## Context
Bronze must be immutable and every load idempotent. FIRMS is polled every 3 hours over the same
days, and BMKG twice a day; many fetches return exactly the same bytes (e.g. a header-only
FIRMS file for a satellite with no data, or a BMKG forecast run that has not changed yet).
Each run also makes many requests (4 FIRMS products × N days, ~50 BMKG villages).

## Decision
- **Layout:** `data/bronze/{source}/{yyyy}/{mm}/{dd}/{run_id}/{part}.{ext}` with a sidecar
  `{part}.{ext}.meta.json` (`_source`, `_source_product`, `_run_id`, `_request_url` redacted,
  `_fetched_at`, `_file_sha256`, http status, bytes, row count, data window). The date is the
  UTC fetch date; `run_id` is `{yyyymmddThhmmssZ}-{8 hex}`; `part` names one request in the run.
  This refines the plan's `{run_id}.{ext}`: one run makes many files, so the run is a folder.
- **Every fetch is written to bronze**, opened in exclusive mode so nothing is ever overwritten.
- **`ops.load_log` is keyed by `file_sha256`** and inserted with `ON CONFLICT DO NOTHING`.
  Only the first file with a given content is registered and loaded to silver.

## Alternatives considered
- **Skip writing bronze when the hash is already known:** saves disk, but loses the record that
  a window was fetched and was empty or unchanged — useful evidence for freshness questions.
- **Key `load_log` by path or run:** would load identical content twice and rely on silver
  merges alone for idempotency. The hash gate makes "re-run = zero new rows" cheap to prove.

## Consequences
- Bronze holds some byte-identical files; at Phase 1 volumes (KB per file) this is negligible.
  Phase 2 can compact them when bronze moves to MinIO.
- `load_log.path` points at the first file with that content; later identical files are found
  through the sidecars, not the table.
