"""`ops.load_log`: the gate that stops the same bronze content being loaded twice."""

from __future__ import annotations

import psycopg

from bara.ingest.storage import BronzeFile

Conn = psycopg.Connection[tuple[object, ...]]


def register(conn: Conn, bronze: BronzeFile) -> bool:
    """Record a bronze file. Returns False if a file with the same sha256 is already logged.

    The new bronze file is kept either way (bronze records every fetch); only the first file
    with a given content is ever loaded to silver.
    """
    m = bronze.meta
    row = conn.execute(
        """
        INSERT INTO ops.load_log (
            file_sha256, source, source_product, run_id, window_start, window_end, path,
            request_url, fetched_at, http_status, row_count, bytes
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (file_sha256) DO NOTHING
        RETURNING file_sha256
        """,
        (
            m.file_sha256,
            m.source,
            m.source_product,
            m.run_id,
            m.window_start,
            m.window_end,
            bronze.path.as_posix(),
            m.request_url,
            m.fetched_at,
            m.http_status,
            m.row_count,
            m.bytes,
        ),
    ).fetchone()
    return row is not None
