"""Publish complete months from the local FIRMS backfill log to budgeted R2."""

from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path

import duckdb
from pyiceberg.expressions import And, GreaterThanOrEqual, In, LessThan
from pyiceberg.table import Table

from bara.config import get_settings
from bara.contracts.firms import ARCHIVE_SATELLITES
from bara.ingest.storage import sha256_hex
from lakehouse.backfill import next_month
from lakehouse.r2 import Settings, budget
from lakehouse.warehouse import append, utc, warehouse


@dataclass(frozen=True)
class Month:
    start: date
    paths: list[Path]
    rows: int


def plan(root: Path, start: date, end: date, products: set[str], bbox: str) -> list[Month]:
    """Require contiguous committed UTC windows per product before opening R2."""
    if start.day != 1 or end.day != 1 or start > end or start.year < 2015:
        raise ValueError("choose an inclusive month range from 2015 onwards")
    if not products or not products <= ARCHIVE_SATELLITES.keys():
        raise ValueError("expected FIRMS SP products")
    root = root.resolve()
    ledger = (root / "backfill.sqlite").as_uri() + "?mode=ro"
    result = []
    warehouse_id = None
    month = start
    with closing(sqlite3.connect(ledger, uri=True)) as db:
        db.row_factory = sqlite3.Row
        while month <= end:
            stop = next_month(month)
            records = db.execute(
                """select * from backfill_log where bbox=? and month=?
                   order by product,window_start""",
                (bbox, month.isoformat()),
            ).fetchall()
            cursor = {product: month for product in products}
            paths = []
            total = 0
            for record in records:
                product = record["product"]
                if warehouse_id is None:
                    warehouse_id = record["warehouse"]
                left = date.fromisoformat(record["window_start"])
                right = date.fromisoformat(record["window_end"])
                if (
                    record["warehouse"] != warehouse_id
                    or record["status"] != "committed"
                    or cursor.get(product) != left
                    or not left < right <= stop
                ):
                    raise ValueError(
                        f"{product} {left}: unexpected, incomplete or overlapping window"
                    )
                path = (root / record["path"]).resolve()
                if not path.is_relative_to(root / "bronze" / "firms"):
                    raise ValueError("checkpoint outside the FIRMS bronze directory")
                meta = json.loads(Path(f"{path}.meta.json").read_bytes())
                if (
                    meta["_source_product"] != product
                    or meta["row_count"] != record["rows"]
                    or utc(meta["window_start"]) != datetime.combine(left, time.min, UTC)
                    or utc(meta["window_end"]) != datetime.combine(right, time.min, UTC)
                    or sha256_hex(path.read_bytes()) != meta["_file_sha256"]
                ):
                    raise ValueError(f"{path.name}: inconsistent checkpoint or checksum")
                cursor[product] = right
                paths.append(path)
                total += record["rows"]
            if any(day != stop for day in cursor.values()):
                raise ValueError(f"{month}: missing product or incomplete calendar month")
            result.append(Month(month, paths, total))
            month = stop
    return result


def verify(table: Table, months: list[Month], products: set[str]) -> dict[str, int]:
    """Check all source row identities in one scan of the selected SP partitions."""
    expected = {}
    for month in months:
        for path in month.paths:
            meta = json.loads(Path(f"{path}.meta.json").read_bytes())
            count = meta["row_count"]
            if count:
                key = (meta["_source_product"], meta["_file_sha256"])
                if key in expected:
                    raise ValueError("duplicate nonempty source file")
                expected[key] = (count, count, 1, count)
    start = datetime.combine(months[0].start, time.min, UTC)
    end = datetime.combine(next_month(months[-1].start), time.min, UTC)
    scan = table.scan(
        row_filter=And(
            GreaterThanOrEqual("acquired_at", start),
            LessThan("acquired_at", end),
            In("source_product", products),
        ),
        selected_fields=("source_product", "file_sha256", "row_number", "acquired_at"),
    )
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        db.execute("SET TimeZone = 'UTC'")
        db.register("observations", scan.to_arrow_batch_reader())
        db.execute("create temp table sample as select * from observations")
        rows = db.execute("""
            select source_product, file_sha256, count(*), count(distinct row_number),
                   min(row_number), max(row_number)
            from sample group by source_product, file_sha256
        """).fetchall()
        actual = {
            (p, digest): (count, distinct, first, last)
            for p, digest, count, distinct, first, last in rows
        }
        if actual != expected:
            raise ValueError("source file or row identity mismatch in Iceberg")
        count, days = db.execute(
            "select count(*), count(distinct acquired_at::date) from sample"
        ).fetchone()
        return {"verified_rows": count, "days_with_observations": days}


def parse_month(value: str) -> date:
    return date.fromisoformat(value + "-01")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/lakehouse-archive"))
    parser.add_argument("--start", required=True, type=parse_month)
    parser.add_argument("--end", required=True, type=parse_month)
    parser.add_argument("--products", required=True, nargs="+", choices=sorted(ARCHIVE_SATELLITES))
    parser.add_argument(
        "--r2", action="store_true", help="publish after local checks (default dry run)"
    )
    parser.add_argument(
        "--verify", action="store_true", help="read the selected data back after publishing"
    )
    args = parser.parse_args()
    if args.verify and not args.r2:
        parser.error("--verify requires --r2")
    months = plan(args.root, args.start, args.end, set(args.products), get_settings().firms_bbox)
    print(
        json.dumps(
            {
                "months": len(months),
                "files": sum(len(m.paths) for m in months),
                "rows": sum(m.rows for m in months),
                "dry_run": not args.r2,
            }
        ),
        flush=True,
    )
    if not args.r2:
        return
    endpoint = Settings().endpoint
    before = budget(endpoint)["used_upper_bound"]
    with warehouse(r2=True) as table:
        for month in months:
            added = append(table, month.paths)
            print(
                json.dumps({"month": str(month.start)[:7], "expected": month.rows, "added": added}),
                flush=True,
            )
        if args.verify:
            print(json.dumps(verify(table, months, set(args.products))), flush=True)
    after = budget(endpoint)["used_upper_bound"]
    print(json.dumps({"reserved": {k: after[k] - v for k, v in before.items()}}))


if __name__ == "__main__":
    main()
