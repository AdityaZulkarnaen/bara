from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from bara.db.connection import migrate
from bara.ingest.load_log import register
from bara.ingest.storage import BronzeWriter

pytestmark = pytest.mark.integration


def land(root: Path, run_id: str, content: bytes):  # type: ignore[no-untyped-def]
    return BronzeWriter(root).write(
        content=content,
        source="test",
        source_product="TEST_PRODUCT",
        run_id=run_id,
        part="part",
        ext="csv",
        request_url="https://example/***",
        fetched_at=datetime(2026, 12, 17, tzinfo=UTC),
        http_status=200,
        content_type="text/plain",
        row_count=0,
    )


def test_migrate_is_idempotent(db_conn: psycopg.Connection[tuple[object, ...]]) -> None:
    assert migrate(db_conn) == []


def test_same_content_is_registered_once(
    tmp_path: Path, db_conn: psycopg.Connection[tuple[object, ...]]
) -> None:
    content = f"header-only {tmp_path}\n".encode()  # unique per test run
    first = land(tmp_path, "run-1", content)
    again = land(tmp_path, "run-2", content)  # same bytes, new fetch
    other = land(tmp_path, "run-3", content + b"x")

    assert register(db_conn, first) is True
    assert register(db_conn, again) is False
    assert register(db_conn, other) is True
    rows = db_conn.execute(
        "select run_id, status from ops.load_log where file_sha256 in (%s, %s) order by run_id",
        (first.meta.file_sha256, other.meta.file_sha256),
    ).fetchall()
    assert rows == [("run-1", "fetched"), ("run-3", "fetched")]
