"""BMKG village forecasts → bronze + `ops.load_log`.

One request per village (adm4 code) listed in `transform/seeds/seed_villages.csv`. BMKG allows
60 requests per minute per IP; the client is limited to `BMKG_MAX_REQUESTS_PER_MINUTE` (50).

Run without Dagster:

    uv run python -m bara.ingest.bmkg            # every seeded village
    uv run python -m bara.ingest.bmkg --limit 3  # first three (smoke test)
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg

from bara.config import Settings, get_settings
from bara.ingest.http import FetchError, HttpClient
from bara.ingest.load_log import register
from bara.ingest.storage import BronzeWriter, new_run_id

log = logging.getLogger(__name__)

SOURCE = "bmkg"
PRODUCT = "prakiraan-cuaca"
ADM4_RE = re.compile(r"^\d{2}\.\d{2}\.\d{2}\.\d{4}$")


def build_url(template: str, adm4: str) -> str:
    if not ADM4_RE.match(adm4):
        raise ValueError(f"not an adm4 code (PP.KK.CC.DDDD): {adm4!r}")
    return template.format(adm4=adm4)


def load_villages(seed: Path) -> list[str]:
    with seed.open(encoding="utf-8", newline="") as fh:
        codes = [row["adm4_code"].strip() for row in csv.DictReader(fh)]
    for code in codes:
        build_url("{adm4}", code)  # validates
    if len(set(codes)) != len(codes):
        raise ValueError(f"duplicate adm4 codes in {seed}")
    return codes


def forecast_entries(content: bytes) -> list[dict[str, Any]] | None:
    """Flattened `data[0].cuaca` entries, or None if the body is not a BMKG forecast."""
    try:
        payload = json.loads(content)
        days = payload["data"][0]["cuaca"]
        return [entry for day in days for entry in day]
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def valid_window(entries: list[dict[str, Any]]) -> tuple[datetime | None, datetime | None]:
    """First and last forecast hour (UTC) from the ISO `datetime` field."""
    try:
        times = [datetime.fromisoformat(str(e["datetime"])) for e in entries]
    except (KeyError, ValueError):
        return None, None
    times = [t for t in times if t.tzinfo is not None]
    return (min(times), max(times)) if times else (None, None)


@dataclass(frozen=True)
class VillageOutcome:
    adm4: str
    status: str  # "new", "duplicate", "error"
    row_count: int | None = None
    detail: str = ""


def ingest(
    *,
    client: HttpClient,
    writer: BronzeWriter,
    conn: psycopg.Connection[tuple[object, ...]],
    url_template: str,
    villages: Sequence[str],
    run_id: str | None = None,
) -> list[VillageOutcome]:
    """Fetch every village; land each 2xx response in bronze and `load_log`. No commit."""
    run_id = run_id or new_run_id()
    outcomes: list[VillageOutcome] = []
    for adm4 in villages:
        try:
            result = client.get(build_url(url_template, adm4))
        except FetchError as exc:
            log.error("%s: %s", adm4, exc)
            outcomes.append(VillageOutcome(adm4, "error", detail=str(exc)))
            continue
        if not result.ok:
            log.error("%s: HTTP %s from %s", adm4, result.status, result.url)
            outcomes.append(VillageOutcome(adm4, "error", detail=f"HTTP {result.status}"))
            continue
        entries = forecast_entries(result.content)
        if entries is None:
            log.warning("%s: body is not a BMKG forecast; kept for the contract", adm4)
        window_start, window_end = valid_window(entries or [])
        bronze = writer.write(
            content=result.content,
            source=SOURCE,
            source_product=PRODUCT,
            run_id=run_id,
            part=adm4,
            ext="json",
            request_url=result.url,
            fetched_at=result.fetched_at,
            http_status=result.status,
            content_type=result.content_type,
            row_count=None if entries is None else len(entries),
            window_start=window_start,
            window_end=window_end,
        )
        is_new = register(conn, bronze)
        rows = bronze.meta.row_count
        outcomes.append(VillageOutcome(adm4, "new" if is_new else "duplicate", rows))
        log.info("%s: %s entries, %s", adm4, rows, "new" if is_new else "duplicate")
    return outcomes


def run(settings: Settings, limit: int | None = None) -> list[VillageOutcome]:
    from bara.db.connection import connect, migrate

    villages = load_villages(Path(settings.bmkg_villages_seed))[:limit]
    with (
        HttpClient(
            source=SOURCE, requests_per_minute=settings.bmkg_max_requests_per_minute
        ) as client,
        connect(settings) as conn,
    ):
        migrate(conn)
        outcomes = ingest(
            client=client,
            writer=BronzeWriter(Path(settings.bronze_dir)),
            conn=conn,
            url_template=settings.bmkg_url_template,
            villages=villages,
        )
        conn.commit()
        return outcomes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch BMKG village forecasts into bronze.")
    parser.add_argument("--limit", type=int, help="only the first N seeded villages")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    outcomes = run(get_settings(), args.limit)
    new = sum(o.status == "new" for o in outcomes)
    dup = sum(o.status == "duplicate" for o in outcomes)
    errors = [o for o in outcomes if o.status == "error"]
    rows = sum(o.row_count or 0 for o in outcomes if o.status == "new")
    print(
        f"bmkg: {new} new file(s) with {rows} entries, {dup} duplicate(s), {len(errors)} error(s)"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
