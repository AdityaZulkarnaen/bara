# Bara on a small Ubuntu VPS

The VPS runs the ingestion CLIs and dbt sequentially under systemd. Keep Dagster
schedules off for this database. The Dagster UI and webhook sensor are inactive.
Check failures with journalctl. The timers use UTC and catch up after downtime.

Each pipeline has its own `OnFailure` handler. The handler logs the service name,
invocation ID and exit reason to the journal. To opt into Discord or Slack delivery,
set `ALERT_WEBHOOK_URL` in the private VPS .env. Only the two pipeline units send
webhooks. The optional URL stays out of Git and the dashboard.

```bash
sudo journalctl -u bara-alert@firms -u bara-alert@bmkg --since '14 days ago'
# Exercise the handler locally without publishing or running the ingestion jobs.
sudo systemd-run --collect --unit=bara-probe -p OnFailure=bara-alert@selftest.service /usr/bin/false
sudo journalctl -u bara-alert@selftest --since '1 minute ago'
```

The deployed checkout lives in /home/ubuntu/bara. It uses Python 3.12 from
uv sync --frozen --no-dev and a mode 0600 .env containing FIRMS_MAP_KEY,
POSTGRES_HOST=127.0.0.1 and POSTGRES_PASSWORD. Use plain KEY=value lines
compatible with systemd. PostgreSQL 18 listens only on loopback. The bara role
owns the bara database with PostGIS installed by the administrator.

PostgreSQL settings in /etc/postgresql/18/main/conf.d/bara.conf include 64 MB
shared buffers, 3 MB work_mem, 32 MB maintenance_work_mem, 20 connections,
max_parallel_workers_per_gather=0, jit=off and 512 MB max_wal_size.

Before enabling timers on a fresh instance, activate the venv, export the database
settings, run migrations and load both sources. Use SIMPLIFIED=1 with
scripts/download_boundaries.sh before running python -m bara.ingest.boundaries.
The smaller polygons can change assignments near borders. Run dbt deps and a
full dbt build --threads 1 with --profiles-dir . in transform to initialize
seeds and dimensions. Repeat the full build after reference or seed changes.

From the project root, install or refresh the units with

```bash
sudo install -m 644 deploy/vps/bara* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now bara-firms.timer bara-bmkg.timer
systemctl list-timers 'bara*'
sudo journalctl -u bara@firms -u bara@bmkg --since '14 days ago' -g 'Finished|Failed|ERROR|memory peak'
df -h /
du -sh data/bronze transform/logs
```

To pause future runs, use sudo systemctl disable --now bara-firms.timer bara-bmkg.timer.
Manual runs use sudo systemctl start bara@firms or sudo systemctl start bara@bmkg.
Both jobs share a lock. Each job stops before dbt if fetching or validation fails.
Raw files are retained. Check disk usage regularly.

## 14-day reliability check

From the project root, read the pipeline journals starting at the first scheduled
FIRMS run. Use UTC. The first 14-day window ends on 6 January 2027 at 12:15 UTC.

```bash
sudo journalctl -u bara@firms -u bara@bmkg --since '2026-12-23 12:15 UTC' -o json --no-pager \
  | .venv/bin/python -m bara.orchestration.audit --start 2026-12-23T12:15Z
```

Exit 2 means the window is still open, 1 means evidence is missing or a slot failed,
and 0 means all 140 slots have evidence. The check allows two minutes for timer
coalescing. A start, a successful publication and a finish must share an invocation
ID. Journal retention gaps and late catch-up runs need investigation. A manual
start within a scheduled slot is indistinguishable from a timer start in these
logs. Review interventions separately before claiming uninterrupted operation.
