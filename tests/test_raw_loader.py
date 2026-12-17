"""Integration: bronze → contract → raw tables / quarantine. Everything is rolled back."""

from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from bara.ingest import raw_loader
from bara.ingest.load_log import register
from bara.ingest.storage import BronzeWriter

pytestmark = pytest.mark.integration
Conn = psycopg.Connection[tuple[object, ...]]
FIRMS_FETCHED = datetime(2026, 12, 17, 3, 0, tzinfo=UTC)
BMKG_FETCHED = datetime(2026, 12, 17, 16, 40, tzinfo=UTC)


def land(
    conn: Conn,
    root: Path,
    source: str,
    product: str,
    part: str,
    ext: str,
    content: bytes,
    fetched_at: datetime,
) -> raw_loader.PendingFile:
    bronze = BronzeWriter(root).write(
        content=content,
        source=source,
        source_product=product,
        run_id="test-run",
        part=part,
        ext=ext,
        request_url="https://example/***",
        fetched_at=fetched_at,
        http_status=200,
        content_type=None,
        row_count=None,
    )
    register(conn, bronze)
    return raw_loader.PendingFile(bronze.meta.file_sha256, source, product, bronze.path, fetched_at)


def status(conn: Conn, sha: str) -> tuple[object, ...] | None:
    return conn.execute(
        "select status, loaded_at is not null from ops.load_log where file_sha256 = %s", (sha,)
    ).fetchone()


def count(conn: Conn, table: str, sha: str) -> int:
    row = conn.execute(f"select count(*) from {table} where file_sha256 = %s", (sha,)).fetchone()  # noqa: S608
    return int(str(row[0])) if row else 0


def test_firms_file_loads_once(tmp_path: Path, fixtures_dir: Path, db_conn: Conn) -> None:
    content = (
        fixtures_dir / "firms" / "MODIS_NRT_2026-12-16.csv"
    ).read_bytes() + b"\n"  # unique sha
    f = land(
        db_conn,
        tmp_path,
        "firms",
        "MODIS_NRT",
        "MODIS_NRT_2026-12-16",
        "csv",
        content,
        FIRMS_FETCHED,
    )
    result = raw_loader.load_file(db_conn, f)
    assert (result.status, result.loaded_rows) == ("loaded", 40)
    assert status(db_conn, f.file_sha256) == ("loaded", True)
    assert count(db_conn, "raw.firms_detections", f.file_sha256) == 40
    # re-running: the file is no longer pending, and a forced reload inserts nothing new
    assert f.file_sha256 not in {p.file_sha256 for p in raw_loader.pending(db_conn, ["firms"])}
    raw_loader.load_file(db_conn, f)
    assert count(db_conn, "raw.firms_detections", f.file_sha256) == 40


def test_bmkg_file_loads(tmp_path: Path, fixtures_dir: Path, db_conn: Conn) -> None:
    adm4 = "62.71.01.1001"
    content = (fixtures_dir / "bmkg" / f"bmkg_{adm4}.json").read_bytes() + b" "
    f = land(db_conn, tmp_path, "bmkg", "prakiraan-cuaca", adm4, "json", content, BMKG_FETCHED)
    assert raw_loader.load_file(db_conn, f).loaded_rows == 17
    row = db_conn.execute(
        "select min(valid_at), min(issued_at) from raw.bmkg_forecasts where file_sha256 = %s",
        (f.file_sha256,),
    ).fetchone()
    assert row == (datetime(2026, 12, 17, 16, tzinfo=UTC), datetime(2026, 12, 17, 12, tzinfo=UTC))


def test_chaos_firms_malformed_rows_stop_the_file(
    tmp_path: Path, fixtures_dir: Path, db_conn: Conn
) -> None:
    lines = (
        (fixtures_dir / "firms" / "VIIRS_NOAA20_NRT_2026-12-16.csv")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    broken = [lines[0]] + [
        line.replace(",n,", ",BROKEN,").replace(",D", ",?") if i % 10 == 0 else line
        for i, line in enumerate(lines[1:])
    ]  # ~10 % of rows malformed
    f = land(
        db_conn,
        tmp_path,
        "firms",
        "VIIRS_NOAA20_NRT",
        "chaos",
        "csv",
        "\n".join(broken).encode(),
        FIRMS_FETCHED,
    )
    result = raw_loader.load_file(db_conn, f)
    assert result.status == "quarantined"
    assert count(db_conn, "raw.firms_detections", f.file_sha256) == 0  # nothing reaches raw
    assert count(db_conn, "ops.quarantine", f.file_sha256) == result.rejected_rows == 27
    reason = db_conn.execute(
        "select contract, reason from ops.quarantine where file_sha256 = %s limit 1",
        (f.file_sha256,),
    ).fetchone()
    assert reason is not None and reason[0] == "firms_csv_v1" and "confidence" in str(reason[1])


def test_chaos_firms_wrong_schema_fails(tmp_path: Path, db_conn: Conn) -> None:
    f = land(
        db_conn,
        tmp_path,
        "firms",
        "MODIS_NRT",
        "schema",
        "csv",
        b"lat,lon,when\n1,2,3\n",
        FIRMS_FETCHED,
    )
    assert raw_loader.load_file(db_conn, f).status == "failed"
    assert status(db_conn, f.file_sha256) == ("failed", False)
    assert count(db_conn, "ops.quarantine", f.file_sha256) == 1


def test_chaos_bmkg_garbage_fails(tmp_path: Path, db_conn: Conn) -> None:
    f = land(
        db_conn,
        tmp_path,
        "bmkg",
        "prakiraan-cuaca",
        "62.71.01.1001",
        "json",
        b"<html>Cloudflare error</html>",
        BMKG_FETCHED,
    )
    assert raw_loader.load_file(db_conn, f).status == "failed"
    assert count(db_conn, "raw.bmkg_forecasts", f.file_sha256) == 0
