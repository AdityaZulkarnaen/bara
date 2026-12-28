# Runbook — Bara

## Local pipeline

For a dashboard-only demo, use the [Next.js quick start](../README.md#run-the-demo-with-nodejs-22).
For production timers, failure reports and the 14-day audit, see the
[VPS runbook](../deploy/vps/README.md). Do not enable two schedulers for one database.

```bash
git clone https://github.com/AdityaZulkarnaen/bara.git && cd bara
make setup              # creates .env from .env.example — fill in FIRMS_MAP_KEY
make up                 # postgres (+ dagster)
make test               # generates the dbt manifest and runs pytest
make boundaries         # download the boundary files
make migrate
make load-boundaries    # once
make ingest-firms DAYS=3
make ingest-bmkg
make load-raw           # validate contracts before building silver and gold
make dbt-build
```

The dashboard does not query local Postgres. For publishing to a dedicated Supabase
instance, follow the [publishing steps](../dashboard/README.md#publishing).

Dagster UI: http://localhost:3000 — turn on the schedules there (Overview → Schedules):

| Schedule | Cron (UTC) | Job |
|---|---|---|
| `firms_every_3h` | `15 */3 * * *` | FIRMS yesterday + today → bronze → contracts → dbt models downstream |
| `bmkg_twice_daily` | `0 4,16 * * *` | BMKG 50 villages → bronze → contracts → dbt models downstream |

Schedules ship **stopped**; their on/off state is kept in Dagster's Postgres database, so it
survives restarts. The `alert_on_failure` sensor ships **running** and posts every failed run to
`ALERT_WEBHOOK_URL` (Discord or Slack incoming webhook; empty = log only).
`full_rebuild` rebuilds every dbt model without fetching (after a boundary or model change).

`make up` builds the `bara-pipeline` image (ingest + dbt + Dagster) and starts postgres,
`dagster-webserver` and `dagster-daemon`. Runs execute in the daemon container, one at a time
(`QueuedRunCoordinator`, max 1). Bronze files land in `./data` on the host.
Launch a job by hand (Git Bash needs `MSYS_NO_PATHCONV=1` for the `/app` path):
```bash
docker compose exec dagster-webserver dagster job launch -w /app/workspace.yaml -j firms_pipeline
```

## Daily checks (2 minutes)

1. VPS: check `systemctl list-timers 'bara*'` and `journalctl -u bara@firms -u bara@bmkg --since yesterday`. For local runs, check Dagster.
2. Dashboard freshness panel: FIRMS < 6 h, BMKG < 14 h.
3. `select status, count(*) from ops.load_log where fetched_at > now() - interval '1 day' group by 1;`
4. `select count(*) from ops.quarantine where created_at > now() - interval '1 day';`

## Common failures

| Symptom | Likely cause | Fix |
|---|---|---|
| FIRMS 401/403 or "Invalid MAP_KEY" | Key wrong or expired | Check key status endpoint; update `.env`; re-run |
| FIRMS quota error | Too many requests on the key | Lower request rate in config; wait for quota reset; re-run window |
| FIRMS file with header only | No detections, or data not yet published | Normal; check `/api/data_availability/` before treating as missing |
| BMKG 429 | Over 60 req/min | Check rate limiter config; never parallelise BMKG beyond the limit |
| Dagster run failed at `raw/*` | Contract failure; downstream dbt skipped by design | See "Contract failures" below |
| No alert arrived | `ALERT_WEBHOOK_URL` empty or wrong | `docker compose logs dagster-daemon \| grep alert` (the URL itself is never logged) |
| BMKG `analysis_date` unchanged for > 14 h | BMKG update delayed | Wait; freshness test will warn; no action unless > 24 h |
| Contract failure, many rows | Source schema changed | Inspect quarantine; update `DATA_SOURCES.md` + contract; add ADR if the model changes |
| dbt unique test fails | Key collision or a non-idempotent load | Find duplicate keys; check `load_log` for double loads; fix and re-run |

## Contract failures

```sql
select l.source, l.path, q.contract, q.row_number, q.reason
from ops.quarantine q join ops.load_log l using (file_sha256)
order by q.created_at desc limit 50;
```
If the source changed (not a one-off glitch): update `DATA_SOURCES.md`, then the contract,
then re-queue the files and reload:
```sql
update ops.load_log set status = 'fetched' where status in ('quarantined', 'failed') and source = 'firms';
```
Old quarantine rows stay as history; a reload adds new ones for rows that still fail.
```bash
make load-raw
```

## Re-running a window

Safe by design (idempotent):
```bash
make ingest-firms DATE=2026-12-01 DAYS=1
make dbt-build SELECT="+fct_hotspot_daily_regency"
```
Expected: `load_log` shows the file as already loaded (same sha256) or new rows merge with no
duplicates. If counts change, investigate before continuing.

## Planned backfill (Phase 2)

```bash
make backfill SOURCE=firms PRODUCT=VIIRS_SNPP_SP START=2015-01-01 END=2025-12-31
```
- Runs month by month; progress in `ops.backfill_log`; safe to stop and resume.
- Throttle to stay within the `MAP_KEY` quota; run overnight.

## Rotating a key

1. Create a new key at the provider. 2. Update `.env` (and VPS secrets / GitHub Actions
secrets). 3. Restart services. 4. Revoke the old key. Never commit `.env`.

## Planned backups (VPS)

Nightly `pg_dump` of the serving database and the Iceberg catalog to MinIO plus one off-site
copy. Test a restore once a month.

## Local Phase 2 pilot

Run from the repo root with Python 3.12. Use a separate working directory for the catalog
and data via `--root` before the subcommand (default `data/lakehouse`). Pass only Bara FIRMS
bronze directories with matching CSV metadata sidecars. Bound each load to a small batch.

```bash
uv run --locked --extra lakehouse python -m pytest -q lakehouse/tests
uv run --locked --extra lakehouse python -m lakehouse load data/bronze/firms
uv run --locked --extra lakehouse python -m lakehouse snapshots
uv run --locked --extra lakehouse python -m lakehouse report
```

`report --as-of 2026-12-27T08:00:00Z` selects the latest commit at or before the given UTC
instant. Substitute a timestamp from your own snapshots. This is warehouse commit time.
For event-time analysis also restrict observations by `fetched_at` before ranking versions.
An earlier date than the first snapshot fails explicitly.

Treat the pilot directory as single-writer state. Keep the SQLite catalog, metadata and
Parquet together at the original absolute path. Pause writers before backup. Never expire
snapshots during the pilot (ADR 0004). The `cell_day` view counts detections across the
FIRMS bounding box including all source types. It has no Indonesian boundary or peat filter.
The optional workflow runs the same replay tests on Linux without credentials.

### Import archive months

Set `FIRMS_MAP_KEY` in the ignored `.env` and use a separate root for the monthly archive.
Avoid mixing overlapping daily samples with multi-day files. They have different file hashes.

```bash
uv run --locked --extra lakehouse python -m lakehouse --root data/lakehouse-archive backfill 2015-01
uv run --locked --extra lakehouse python -m lakehouse --root data/lakehouse-archive report
```

Use an inclusive range for longer runs, for example:

```bash
uv run --locked --extra lakehouse python -m lakehouse --root data/lakehouse-archive backfill 2016-01 --through 2019-12
```

Each run checks NASA FIRMS availability once and selects products covering each whole UTC
month. This adds NOAA-20 starting in April 2018. The same rate limiter covers the range.
If interrupted, repeat the command to reuse validated downloads. No R2 access is required.
It requests up to five days at a time through the shared rate-limited client. The daily
report includes all SP source classes. Product availability does not guarantee every
satellite pass was observed.

After interruption, repeat the same command. A validated window in
`data/lakehouse-archive/backfill.sqlite` (`backfill_log`) is `ready` until the product's
month is appended, then `committed`. Missing checkpoints are fetched again. If Iceberg
committed before a crash, the replay checks snapshot hashes. Retain the bronze directory
and ledger with the catalog. For damaged cached files, restore the original backup before
retrying. An invalid new response stays in bronze without a checkpoint.

Local verification on 2026-12-27 used 14 windows for January 2015. MODIS contributed 966
rows and VIIRS S-NPP 4,397. DuckDB returned 3,568 cell-day groups across 31 UTC dates.
Replaying the month added zero rows and left the two snapshots unchanged.

### R2 Standard safeguards

The local pilot stays offline. For future R2 reads and writes, use only
`lakehouse.r2.R2(Settings())` and its single-object `get` and `put` methods.
Direct PyIceberg S3 access, another checkout, a VPS, dashboard activity and third-party
clients bypass this ledger. Use a private Standard bucket, no lifecycle transitions to
Infrequent Access, and one checkout as the sole R2 client. Keep credentials out of Git.

The client stops at 800,000 Class A operations, 8,000,000 Class B operations or
8,000,000,000 bytes. These are 80% of the [Standard allowances](https://developers.cloudflare.com/r2/pricing/).
Storage uses a conservative byte ceiling instead of averaging daily peaks. The allowance
is shared across the account. This application control cannot guarantee a zero invoice.

Copy the four R2 settings from `.env.example` into `.env`. Use the account S3 endpoint
without a trailing slash and a bucket-scoped key. Both commands below are offline.

```bash
uv run --locked --extra lakehouse python -m lakehouse.r2 status
uv run --locked --extra lakehouse python -m lakehouse.r2 init --until <UTC-period-end> --class-a <A> --class-b <B> --storage-bytes <bytes>
```

Replace placeholders with the actual billing end (ISO 8601 with UTC offset), upper
bounds for account-wide operations already used in this period, and the highest
account-wide stored byte count so far this period, including retained objects.
Include any allowance needed for reporting delays or other users. If unsure, leave
access blocked. Never assume zero or use an estimated calendar reset date.

The ledger at `data/r2-budget.sqlite` reserves operations and full upload sizes before
transmission, including failed attempts. No automatic refunds or resets. Keep this file
intact. An expired period requires a fresh verified baseline. Missing state blocks access.
If other clients start using R2, stop Bara until usage can be reconciled.

### Iceberg on R2

Use the same checkout as the budget ledger. Check status first. The publisher reads
the local backfill log and verifies the selected products, contiguous UTC windows,
sidecars and CSV checksums for the whole range before opening R2. The first run below
checks the range offline. Adding `--r2` publishes one Iceberg batch per month.

```bash
uv run --locked --extra lakehouse python -m lakehouse.r2 status
uv run --locked --extra lakehouse python -m lakehouse.publish --start 2015-01 --end 2015-12 --products MODIS_SP VIIRS_SNPP_SP
uv run --locked --extra lakehouse python -m lakehouse.publish --start 2015-01 --end 2015-12 --products MODIS_SP VIIRS_SNPP_SP --r2 --verify
uv run --locked --extra lakehouse python -m lakehouse --r2 snapshots
uv run --locked --extra lakehouse python -m lakehouse --r2 report
```

Both endpoints are inclusive. Split the range when the set of available products
changes. If interrupted, repeat the command. The expected count includes files from
earlier runs. Only new hashes contribute to the added count. Avoid using a recursive
`load` on the archive directory, which can also contain failed responses.

`--verify` adds one readback scan of the selected product and month range. For each
nonempty source file, it compares the SHA-256 identifier and requires the exact set
of original row numbers 1 through N, each seen once. Additional files in this range
fail verification. Empty windows are covered by the local log. This scan consumes
Class B operations. Keep verification ranges bounded to fit local disk and memory.

The flag selects a single local SQL catalog at `data/lakehouse-r2/<bucket>/catalog.sqlite`.
Keep it backed up alongside the budget ledger while the writer is stopped. Never open the
same bucket from a different checkout or recreate a lost catalog. The catalog tracks the
current Iceberg metadata pointer. Bronze and backfill checkpoints stay local.

Under `warehouse/silver/firms_observations/`, Iceberg metadata, manifests and Parquet
are immutable R2 Standard objects. The adapter buffers each object in memory and uses
the budgeted client for all transfers. Reopening and reading consumes Class B operations.
Replaying committed hashes skips new writes. A failed commit can leave unreferenced
objects, which still count against storage. Never delete them automatically or refund
their budget. Check the ledger and restore access before retrying. Snapshot expiration,
deletion and unattended archive downloads to R2 are disabled for this pilot.

On 2026-12-27 the January 2015 archive produced one R2 snapshot with 5,363 observations.
Reopening the catalog and querying the remote objects yielded 3,568 cell-day groups over
31 dates. Replay added zero rows. The local ledger recorded 5 writes, 8 reads and
187,957 uploaded bytes for the import, replay and verification combined.

### 2015 archive verification

On 2026-12-27, the full-year run verified 1,110,463 NASA FIRMS observations across
365 UTC dates. The 158 committed CSVs used 87,215,977 bytes locally. The results
cover the entire requested bounding box and all source classes. They include
observations outside Indonesia and multiple observations of the same event.

| 2015 | MODIS SP | VIIRS S-NPP SP | Total |
|---|---:|---:|---:|
| Jan | 966 | 4,397 | 5,363 |
| Feb | 1,884 | 9,606 | 11,490 |
| Mar | 2,741 | 13,102 | 15,843 |
| Apr | 2,179 | 8,807 | 10,986 |
| May | 2,348 | 9,446 | 11,794 |
| Jun | 3,608 | 15,377 | 18,985 |
| Jul | 11,387 | 47,855 | 59,242 |
| Aug | 27,301 | 124,168 | 151,469 |
| Sep | 65,531 | 302,058 | 367,589 |
| Oct | 59,213 | 329,014 | 388,227 |
| Nov | 8,538 | 42,603 | 51,141 |
| Dec | 3,504 | 14,830 | 18,334 |
| **Year** | **189,200** | **921,263** | **1,110,463** |

The local R2 ledger measured the following increments, excluding the earlier
connectivity check. The first half was verified before the full-year verification.

| Operation | Class A | Class B | Bytes reserved |
|---|---:|---:|---:|
| January pilot | 5 | 8 | 187,957 |
| Publish February–June, verify January–June | 20 | 34 | 2,100,401 |
| Publish July–December, verify all 12 months | 24 | 50 | 26,777,057 |
| Replay all 12 months, zero new rows | 0 | 1 | 0 |
| **Total** | **49** | **93** | **29,065,415** |

The uploaded Iceberg objects used 0.36% of the 8 GB application ceiling. Raw CSVs
and the SQLite catalog remain local. September and October contributed 68% of rows.
Use actual monthly volumes for the next batches, especially as more satellites
become available. The ledger measures client reservations, not the account invoice.

### 2016–2019 archive verification

On 2026-12-27 the local archive added 770 validated NASA FIRMS CSVs
(144,446,052 bytes). Iceberg readback matched every source file and row identity.
All 1,461 UTC dates had observations, including 2016-02-29. This measures date
coverage, without establishing completeness of every satellite pass.

| Year | MODIS | VIIRS S-NPP | VIIRS NOAA-20 | Total | UTC dates |
|---|---:|---:|---:|---:|---:|
| 2016 | 32,020 | 152,241 | unavailable | 184,261 | 366 |
| 2017 | 22,101 | 107,458 | unavailable | 129,559 | 365 |
| 2018 | 44,555 | 218,200 | 204,684 | 467,439 | 365 |
| 2019 | 98,749 | 471,884 | 473,333 | 1,043,966 | 365 |

Use the publication command above with `--r2 --verify` for each range below.
For the first three ranges use `--products MODIS_SP VIIRS_SNPP_SP`. Add
`VIIRS_NOAA20_SP` from 2018-04 onward. A change in product coverage affects
cross-year comparisons. Counts include all thermal source classes in the bounding
box and can include multiple observations of the same location.

| Inclusive range | Class A | Class B | Bytes reserved |
|---|---:|---:|---:|
| 2016-01 to 2016-12 | 48 | 74 | 5,890,730 |
| 2017-01 to 2017-12 | 48 | 74 | 4,686,757 |
| 2018-01 to 2018-03 | 12 | 20 | 833,374 |
| 2018-04 to 2018-12 | 36 | 56 | 13,677,389 |
| 2019-01 to 2019-06 | 24 | 38 | 3,662,895 |
| 2019-07 to 2019-12 | 24 | 38 | 25,327,234 |
| Replay 48 months in one catalog session | 0 | 1 | 0 |
| **Total** | **192** | **301** | **54,078,379** |

Replay added zero rows. The archive remained at 60 snapshots with 2,935,688
observations for 2015–2019. All operation counts are local R2 ledger deltas.

### 2020–2022 archive verification

On 2026-12-28 the backfill added 711 validated NASA FIRMS CSVs (46,110,574 bytes
locally). R2 readback matched the row identities of all 581,925 observations.
Each year used 79 windows per product. All 1,096 UTC dates had observations.

| Year | MODIS | VIIRS S-NPP | VIIRS NOAA-20 | Total | UTC dates |
|---|---:|---:|---:|---:|---:|
| 2020 | 20,838 | 110,675 | 112,213 | 243,726 | 366 |
| 2021 | 17,744 | 81,528 | 84,785 | 184,057 | 365 |
| 2022 | 13,732 | 66,516 | 73,894 | 154,142 | 365 |

Run `backfill 2020-01 --through 2022-12` with the archive root. Publish and verify
each calendar year with `--products MODIS_SP VIIRS_SNPP_SP VIIRS_NOAA20_SP`.

| Batch | Class A | Class B | Bytes reserved |
|---|---:|---:|---:|
| 2020 | 48 | 74 | 9,047,547 |
| 2021 | 48 | 74 | 7,626,595 |
| 2022 | 48 | 74 | 7,170,849 |
| Replay all 36 months | 0 | 1 | 0 |
| **Total** | **144** | **223** | **23,844,991** |

Replay left the archive at 96 snapshots and 3,517,613 observations for 2015–2022.

### 2023–2026 archive verification

The 2026-12-28 NASA FIRMS availability response listed NOAA-21 SP from March 2023,
all three VIIRS SP products through September 2026 and MODIS SP through October 2026.
The October snapshot is partial across products. When VIIRS becomes available, rerun
the October backfill with all available products and verify the expanded product set.

| Year | MODIS | S-NPP | NOAA-20 | NOAA-21 | Total | UTC dates |
|---|---:|---:|---:|---:|---:|---:|
| 2023 | 57,133 | 272,546 | 270,323 | 265,966 | 865,968 | 365 |
| 2024 | 27,275 | 120,809 | 134,027 | 132,079 | 414,190 | 366 |
| 2025 | 20,090 | 108,482 | 107,166 | 105,519 | 341,257 | 365 |
| 2026 through October | 143,075 | 426,476 | 440,071 | 441,200 | 1,450,822 | 304 |

Use `backfill 2023-01 --through 2026-10` with the local archive root. For readback
use the publication command with the following inclusive ranges and `--r2 --verify`.
Use MODIS, S-NPP and NOAA-20 in the first range, add NOAA-21 for March 2023 through
September 2026, then select only MODIS for October 2026 with this availability feed.

| Batch | Class A | Class B | Bytes reserved |
|---|---:|---:|---:|
| January–February 2023 | 8 | 14 | 790,458 |
| March–December 2023 | 40 | 62 | 26,073,437 |
| 2024 | 48 | 74 | 15,364,159 |
| 2025 | 48 | 74 | 13,782,987 |
| January–August 2026 | 32 | 50 | 20,880,098 |
| September 2026 | 4 | 8 | 17,189,724 |
| October 2026 | 4 | 8 | 1,298,332 |
| Replay all 46 months | 0 | 1 | 0 |
| **Total** | **184** | **291** | **95,379,195** |

The 1,178 CSVs (245,061,215 bytes locally) yielded 3,072,237 verified observations.
Replay added zero rows. The 2015–2026 archive remained at **6,589,850 observations**
in 142 snapshots from 2,817 committed files. The figures cover the FIRMS bounding
box and all source classes. Apply the Indonesia boundary and account for satellite
coverage before comparing years. Raw files and the SQLite catalog remain local.
