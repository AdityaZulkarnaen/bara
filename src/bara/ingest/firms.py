"""NASA FIRMS area API → bronze + `ops.load_log`.

One request per (product, day): `/api/area/csv/{key}/{product}/{bbox}/1/{date}` returns the
detections acquired on `date` (UTC). Chunking by day keeps each bronze file tied to a clean
data window and makes re-running a single day cheap.

Run without Dagster:

    uv run python -m bara.ingest.firms --date 2026-12-16 --days 1
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import psycopg

from bara.config import Settings, get_settings
from bara.ingest.http import FetchError, FetchResult, HttpClient
from bara.ingest.load_log import register
from bara.ingest.storage import BronzeWriter, new_run_id

log = logging.getLogger(__name__)

SOURCE = "firms"
BASE_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
MAX_DAYS = 5


def build_url(map_key: str, product: str, bbox: str, day: date, day_range: int = 1) -> str:
    return f"{BASE_URL}/{map_key}/{product}/{bbox}/{day_range}/{day.isoformat()}"


def count_rows(content: bytes) -> int | None:
    """Data rows in a FIRMS CSV, or None if the body is not a FIRMS CSV (e.g. an error text)."""
    lines = [line for line in content.decode("utf-8", errors="replace").splitlines() if line]
    if not lines or not lines[0].startswith("latitude,longitude,"):
        return None
    return len(lines) - 1


def days_to_fetch(start: date, days: int) -> list[date]:
    if not 1 <= days <= MAX_DAYS:
        raise ValueError(f"days must be 1..{MAX_DAYS}, got {days}")
    return [start + timedelta(days=i) for i in range(days)]


@dataclass(frozen=True)
class FileOutcome:
    product: str
    day: date
    status: str  # "new", "duplicate", "error"
    row_count: int | None = None
    detail: str = ""


def ingest(
    *,
    client: HttpClient,
    writer: BronzeWriter,
    conn: psycopg.Connection[tuple[object, ...]],
    map_key: str,
    products: Sequence[str],
    bbox: str,
    start: date,
    days: int,
    run_id: str | None = None,
) -> list[FileOutcome]:
    """Fetch every product for every day; land each response in bronze and `load_log`.

    Does not commit: the caller owns the transaction (see `run`).
    """
    run_id = run_id or new_run_id()
    outcomes: list[FileOutcome] = []
    for day in days_to_fetch(start, days):
        window_start = datetime.combine(day, time(0), tzinfo=UTC)
        for product in products:
            try:
                result = client.get(build_url(map_key, product, bbox, day))
                _check(result, map_key)
            except FetchError as exc:
                log.error("%s %s: %s", product, day, exc)
                outcomes.append(FileOutcome(product, day, "error", detail=str(exc)))
                continue
            rows = count_rows(result.content)
            if rows is None:
                log.warning("%s %s: body is not a FIRMS CSV; kept for the contract", product, day)
            bronze = writer.write(
                content=result.content,
                source=SOURCE,
                source_product=product,
                run_id=run_id,
                part=f"{product}_{day.isoformat()}",
                ext="csv",
                request_url=result.url,
                fetched_at=result.fetched_at,
                http_status=result.status,
                content_type=result.content_type,
                row_count=rows,
                window_start=window_start,
                window_end=window_start + timedelta(days=1),
            )
            is_new = register(conn, bronze)
            outcomes.append(FileOutcome(product, day, "new" if is_new else "duplicate", rows))
            log.info("%s %s: %s rows, %s", product, day, rows, "new" if is_new else "duplicate")
    return outcomes


def _check(result: FetchResult, map_key: str) -> None:
    if not result.ok:
        raise FetchError(f"HTTP {result.status} for {result.url}")
    if map_key and map_key.encode() in result.content:
        # Never let the key reach disk, even inside a raw file.
        raise FetchError(f"response for {result.url} echoes the MAP_KEY; not stored")


def run(settings: Settings, start: date, days: int) -> list[FileOutcome]:
    from bara.db.connection import connect, migrate

    map_key = settings.firms_map_key.get_secret_value()
    if not map_key or map_key == "your-map-key-here":
        raise SystemExit("FIRMS_MAP_KEY is not set in .env")
    products = [p.strip() for p in settings.firms_sources.split(",") if p.strip()]
    with (
        HttpClient(
            source=SOURCE,
            requests_per_minute=settings.firms_max_requests_per_minute,
            secrets=[map_key],
        ) as client,
        connect(settings) as conn,
    ):
        migrate(conn)
        outcomes = ingest(
            client=client,
            writer=BronzeWriter(Path(settings.bronze_dir)),
            conn=conn,
            map_key=map_key,
            products=products,
            bbox=settings.firms_bbox,
            start=start,
            days=days,
        )
        conn.commit()
        return outcomes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch NASA FIRMS detections into bronze.")
    parser.add_argument("--date", type=date.fromisoformat, help="first day (UTC), default: today")
    parser.add_argument("--days", type=int, default=1, help=f"number of days, 1..{MAX_DAYS}")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    days: int = args.days
    start: date = args.date or (datetime.now(UTC).date() - timedelta(days=days - 1))
    outcomes = run(get_settings(), start, days)
    new = sum(o.status == "new" for o in outcomes)
    dup = sum(o.status == "duplicate" for o in outcomes)
    errors = [o for o in outcomes if o.status == "error"]
    rows = sum(o.row_count or 0 for o in outcomes if o.status == "new")
    print(f"firms: {new} new file(s) with {rows} rows, {dup} duplicate(s), {len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
