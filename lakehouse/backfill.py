"""Resumable FIRMS SP import, one complete calendar month at a time."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from pyiceberg.table import Table

from bara.config import Settings
from bara.contracts.firms import ARCHIVE_SATELLITES
from bara.ingest.firms import _check, build_url, count_rows
from bara.ingest.http import HttpClient
from bara.ingest.storage import BronzeWriter, new_run_id
from lakehouse.warehouse import append, observations

AVAILABILITY = "https://firms.modaps.eosdis.nasa.gov/api/data_availability/csv"
DAY = timedelta(days=1)


def next_month(month: date) -> date:
    return (month.replace(day=28) + 4 * DAY).replace(day=1)


def available(content: bytes, month: date) -> list[str]:
    products = []
    for row in csv.DictReader(io.StringIO(content.decode("utf-8"))):
        name = row["data_id"]
        if name not in ARCHIVE_SATELLITES:
            continue
        if date.fromisoformat(row["min_date"]) <= month and (
            date.fromisoformat(row["max_date"]) >= next_month(month) - DAY
        ):
            products.append(name)
    if not products:
        raise ValueError("No complete SP products for this month")
    return sorted(set(products))


def backfill(
    root: Path, table: Table, month: date, settings: Settings, client: HttpClient
) -> dict[str, int]:
    """Run an individual archive month."""
    return next(backfill_range(root, table, month, month, settings, client))[1]


def backfill_range(
    root: Path, table: Table, start: date, end: date, settings: Settings, client: HttpClient
) -> Iterator[tuple[date, dict[str, int]]]:
    """Use one availability response and one rate limiter for the inclusive range."""
    if start.day != 1 or end.day != 1 or start.year < 2015 or end < start:
        raise ValueError("Expected an ordered range starting January 2015 or later")
    key = settings.firms_map_key.get_secret_value()
    if not key or key == "your-map-key-here":
        raise ValueError("Set FIRMS_MAP_KEY in .env")
    response = client.get(f"{AVAILABILITY}/{key}/all")
    _check(response, key)
    batches = []
    month = start
    while month <= end:
        batches.append((month, available(response.content, month)))
        month = next_month(month)
    for month, products in batches:
        yield month, _download(root, table, month, products, settings, client)


def _download(
    root: Path,
    table: Table,
    month: date,
    products: list[str],
    settings: Settings,
    client: HttpClient,
) -> dict[str, int]:
    """Checkpoint each validated download. Commit a product's windows together in Iceberg."""
    key = settings.firms_map_key.get_secret_value()
    writer = BronzeWriter(root / "bronze")
    counts = {}
    end = next_month(month)
    bbox = settings.firms_bbox
    with closing(sqlite3.connect(root / "backfill.sqlite")) as log:
        log.execute("""create table if not exists backfill_log (
            warehouse text, bbox text, product text, month text, window_start text, window_end text,
            path text not null, status text not null, rows integer not null,
            primary key (warehouse,bbox,product,month,window_start,window_end)
        )""")
        for product in products:
            scope = (str(table.metadata.table_uuid), bbox, product, month.isoformat())
            paths = []
            start = month
            while start < end:
                stop = min(start + 5 * DAY, end)
                window = (*scope, start.isoformat(), stop.isoformat())
                cached = log.execute(
                    """select path from backfill_log
                    where warehouse=? and bbox=? and product=? and month=?
                    and window_start=? and window_end=?""",
                    window,
                ).fetchone()
                if cached:
                    path = root / cached[0]
                else:
                    result = client.get(build_url(key, product, bbox, start, (stop - start).days))
                    _check(result, key)
                    raw = writer.write(
                        content=result.content,
                        source="firms",
                        source_product=product,
                        run_id=new_run_id(),
                        part=f"{product}_{start}_{stop}",
                        ext="csv",
                        request_url=result.url,
                        fetched_at=result.fetched_at,
                        http_status=result.status,
                        content_type=result.content_type,
                        row_count=count_rows(result.content),
                        window_start=datetime.combine(start, time.min, UTC),
                        window_end=datetime.combine(stop, time.min, UTC),
                    )
                    path = raw.path
                    meta = json.loads(raw.meta_path.read_bytes())
                    rows = sum(1 for _ in observations(path, result.content, meta))
                    with log:
                        log.execute(
                            "insert into backfill_log values(?,?,?,?,?,?,?,'ready',?)",
                            (*window, str(path.relative_to(root)), rows),
                        )
                paths.append(path)
                start = stop
            counts[product] = append(table, paths)
            with log:
                log.execute(
                    """update backfill_log set status='committed'
                    where warehouse=? and bbox=? and product=? and month=?""",
                    scope,
                )
    return counts
