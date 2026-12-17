"""Bronze → contract → `raw.*` landing tables (or `ops.quarantine`).

For every `ops.load_log` row still in status `fetched`, oldest first:

1. read the bronze file and validate it against the source's contract;
2. file-level failure        → status `failed`, one quarantine row with the reason;
   bad rows > 1 % of the file → status `quarantined`, every bad row quarantined, nothing loaded;
   otherwise                  → good rows into `raw.*`, bad rows (≤ 1 %) quarantined,
                                status `loaded`, `loaded_at` set.

Each file is one transaction. Inserts use `ON CONFLICT DO NOTHING` on (file, row), and only
`fetched` files are picked up, so re-running never duplicates rows.

The run fails (exit code 1) if any file is `failed` or `quarantined`, so downstream dbt
models are skipped instead of built on partial data.

    uv run python -m bara.ingest.raw_loader --source all
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from bara.contracts import bmkg as bmkg_contract
from bara.contracts import firms as firms_contract
from bara.contracts.common import ContractResult

log = logging.getLogger(__name__)
Conn = psycopg.Connection[tuple[object, ...]]

FIRMS_COLUMNS = [
    "latitude", "longitude", "bright_ti4", "bright_ti5", "brightness", "bright_t31", "scan",
    "track", "acq_date", "acq_time", "satellite", "instrument", "confidence", "version", "frp",
    "daynight",
]  # fmt: skip
BMKG_COLUMNS = [
    "adm4_code", "valid_at", "issued_at", "local_datetime", "t", "hu", "ws", "wd", "wd_deg",
    "wd_to", "tcc", "weather", "weather_desc", "weather_desc_en", "vs", "vs_text", "time_index",
]  # fmt: skip


@dataclass(frozen=True)
class PendingFile:
    file_sha256: str
    source: str
    source_product: str
    path: Path
    fetched_at: datetime


@dataclass(frozen=True)
class FileResult:
    file_sha256: str
    source: str
    status: str
    loaded_rows: int
    rejected_rows: int
    reason: str = ""


def _validate_firms(f: PendingFile, content: bytes) -> ContractResult:
    return firms_contract.validate_file(content, f.source_product, f.fetched_at)


def _validate_bmkg(f: PendingFile, content: bytes) -> ContractResult:
    adm4 = f.path.name.removesuffix(".json")  # bronze part name is the requested adm4 code
    return bmkg_contract.validate_file(content, adm4, f.fetched_at)


VALIDATORS: dict[str, Callable[[PendingFile, bytes], ContractResult]] = {
    "firms": _validate_firms,
    "bmkg": _validate_bmkg,
}


def pending(conn: Conn, sources: Sequence[str]) -> list[PendingFile]:
    rows = conn.execute(
        "SELECT file_sha256, source, source_product, path, fetched_at FROM ops.load_log"
        " WHERE status = 'fetched' AND source = ANY(%s) ORDER BY fetched_at, file_sha256",
        (list(sources),),
    ).fetchall()
    return [
        PendingFile(str(r[0]), str(r[1]), str(r[2]), Path(str(r[3])), r[4])  # type: ignore[arg-type]
        for r in rows
    ]


def _insert_rows(conn: Conn, f: PendingFile, rows: list[dict[str, Any]]) -> None:
    if f.source == "firms":
        table, columns = "raw.firms_detections", ["source_product", *FIRMS_COLUMNS]
        extra = {"source_product": f.source_product}
        rows = [{**r, "confidence": str(r["confidence"])} for r in rows]
    else:
        table, columns, extra = "raw.bmkg_forecasts", BMKG_COLUMNS, {}
    all_columns = ["file_sha256", "row_number", "fetched_at", *columns]
    placeholders = ", ".join(["%s"] * len(all_columns))
    sql = (
        f"INSERT INTO {table} ({', '.join(all_columns)}) VALUES ({placeholders})"  # noqa: S608 - fixed names
        " ON CONFLICT (file_sha256, row_number) DO NOTHING"
    )
    values = [
        [f.file_sha256, r["row_number"], f.fetched_at, *[{**r, **extra}.get(c) for c in columns]]
        for r in rows
    ]
    with conn.cursor() as cur:
        cur.executemany(sql.encode(), values)


def _quarantine(conn: Conn, f: PendingFile, result: ContractResult) -> None:
    items = list(result.rejected)
    raw = [Jsonb(r.raw_record) if r.raw_record else None for r in items]
    values = [
        (f.file_sha256, r.row_number, record, result.contract, r.reason)
        for r, record in zip(items, raw, strict=True)
    ]
    if result.file_error is not None:
        values.append((f.file_sha256, None, None, result.contract, result.file_error))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO ops.quarantine (file_sha256, row_number, raw_record, contract, reason)"
            " VALUES (%s, %s, %s, %s, %s)",
            values,
        )


def load_file(conn: Conn, f: PendingFile) -> FileResult:
    """Validate and load one file. Caller commits."""
    try:
        content = f.path.read_bytes()
    except OSError as exc:
        result = ContractResult(contract=f"{f.source}_file", file_error=f"cannot read: {exc}")
    else:
        result = VALIDATORS[f.source](f, content)

    status = result.decision
    if status == "loaded" and result.rows:
        _insert_rows(conn, f, result.rows)
    if result.rejected or result.file_error:
        _quarantine(conn, f, result)
    conn.execute(
        "UPDATE ops.load_log SET status = %s,"
        " loaded_at = CASE WHEN %s = 'loaded' THEN now() END WHERE file_sha256 = %s",
        (status, status, f.file_sha256),
    )
    reason = result.file_error or (
        f"{len(result.rejected)}/{result.total} rows failed the contract" if result.rejected else ""
    )
    loaded = len(result.rows) if status == "loaded" else 0
    level = logging.INFO if status == "loaded" and not result.rejected else logging.WARNING
    log.log(level, "%s %s: %s, %d loaded %s", f.source, f.path.name, status, loaded, reason)
    return FileResult(f.file_sha256, f.source, status, loaded, len(result.rejected), reason)


def load_pending(conn: Conn, sources: Sequence[str]) -> list[FileResult]:
    results = []
    for f in pending(conn, sources):
        results.append(load_file(conn, f))
        conn.commit()
    return results


def run(sources: Sequence[str]) -> list[FileResult]:
    """Connect, migrate and load every pending file of `sources`. Commits per file."""
    from bara.config import get_settings
    from bara.db.connection import connect, migrate

    with connect(get_settings()) as conn:
        migrate(conn)
        return load_pending(conn, sources)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate bronze files and load raw tables.")
    parser.add_argument("--source", choices=["firms", "bmkg", "all"], default="all")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    sources = list(VALIDATORS) if args.source == "all" else [args.source]

    results = run(sources)
    by_status: dict[str, int] = {}
    for r in results:
        by_status[r.status] = by_status.get(r.status, 0) + 1
    rows = sum(r.loaded_rows for r in results)
    rejected = sum(r.rejected_rows for r in results)
    print(
        f"raw load: {len(results)} file(s) {by_status or '{}'}; {rows} rows loaded, "
        f"{rejected} rows quarantined"
    )
    return 1 if any(r.status in ("failed", "quarantined") for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
