"""Run from the repository root with uv run --extra lakehouse python -m lakehouse."""

import argparse
import json
from datetime import UTC, date, datetime
from pathlib import Path

from bara.config import get_settings
from bara.ingest.http import HttpClient
from lakehouse.backfill import backfill_range
from lakehouse.warehouse import DEFAULT_ROOT, append, query, utc, warehouse


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--r2", action="store_true", help="use budgeted R2 for Iceberg only")
    commands = parser.add_subparsers(dest="command", required=True)
    load = commands.add_parser("load", help="read FIRMS CSVs with Bara sidecars")
    load.add_argument("directory", type=Path)
    report = commands.add_parser("report")
    report.add_argument("--as-of", type=utc, help="Iceberg commit time, including UTC offset")
    commands.add_parser("snapshots")
    archive = commands.add_parser("backfill", help="download one or more SP archive months")
    archive.add_argument(
        "month", help="YYYY-MM", type=lambda value: date.fromisoformat(value + "-01")
    )
    archive.add_argument(
        "--through",
        help="last YYYY-MM, inclusive",
        type=lambda value: date.fromisoformat(value + "-01"),
    )
    args = parser.parse_args()
    if args.r2 and args.command == "backfill":
        parser.error("backfill locally first, then use --r2 load on the validated batch")
    if args.r2 and args.root != DEFAULT_ROOT:
        parser.error("R2 uses one fixed catalog per bucket")
    with warehouse(args.root, r2=args.r2) as table:
        if args.command == "backfill":
            settings = get_settings()
            with HttpClient(
                source="firms",
                requests_per_minute=settings.firms_max_requests_per_minute,
                secrets=[settings.firms_map_key.get_secret_value()],
            ) as client:
                for month, added in backfill_range(
                    args.root, table, args.month, args.through or args.month, settings, client
                ):
                    result = (
                        {"month": month.strftime("%Y-%m"), "added": added}
                        if args.through
                        else added
                    )
                    print(json.dumps(result), flush=True)
        elif args.command == "load":
            files = sorted(args.directory.rglob("*.csv"))
            if not files:
                parser.error("no CSV files found")
            print(json.dumps({"files": len(files), "added": append(table, files)}))
        elif args.command == "snapshots":
            for snapshot in table.snapshots():
                print(
                    snapshot.snapshot_id,
                    datetime.fromtimestamp(snapshot.timestamp_ms / 1000, UTC).isoformat(),
                    snapshot.summary.get("added-records"),
                )
        else:
            with query(table, args.as_of) as db:
                result = db.execute("""
                    select day, count(*) as cells, sum(detections) as detections,
                           max(max_frp_mw) as max_frp_mw from cell_day group by day order by day
                """)
                print(
                    json.dumps(
                        [
                            dict(zip([d[0] for d in result.description], row, strict=True))
                            for row in result.fetchall()
                        ],
                        default=str,
                    )
                )


if __name__ == "__main__":
    main()
