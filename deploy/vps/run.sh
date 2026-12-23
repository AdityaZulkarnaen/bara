#!/bin/bash
set -euo pipefail
exec 9>.pipeline.lock
flock -w 1200 9
source .venv/bin/activate
case "$1" in
  firms) python -m bara.ingest.firms --days 2 ;;
  bmkg) python -m bara.ingest.bmkg ;;
  *) exit 2 ;;
esac
python -m bara.ingest.raw_loader --source "$1"
cd transform
dbt build --profiles-dir . --threads 1 --select "source:raw.${1}_*+"
cd ..
python deploy/vps/export.py
