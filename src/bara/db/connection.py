"""Postgres connections and a minimal, forward-only migration runner for `ops` tables.

dbt owns silver and gold. The `ops` tables are written by Python ingesters, so their DDL lives
here as numbered SQL files applied once each, tracked in `ops.schema_migrations`.
"""

from __future__ import annotations

import logging
from importlib import resources

import psycopg

from bara.config import Settings, get_settings

log = logging.getLogger(__name__)


def connect(settings: Settings | None = None) -> psycopg.Connection[tuple[object, ...]]:
    settings = settings or get_settings()
    return psycopg.connect(settings.postgres_conninfo(), connect_timeout=10)


def migrate(conn: psycopg.Connection[tuple[object, ...]]) -> list[str]:
    """Apply every migration not yet applied, in file-name order. Returns the applied names."""
    conn.execute("CREATE SCHEMA IF NOT EXISTS ops")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS ops.schema_migrations ("
        " version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    done = {row[0] for row in conn.execute("SELECT version FROM ops.schema_migrations")}
    files = sorted(
        (f for f in resources.files("bara.db").joinpath("migrations").iterdir()),
        key=lambda f: f.name,
    )
    applied: list[str] = []
    for file in files:
        if not file.name.endswith(".sql") or file.name in done:
            continue
        log.info("applying migration %s", file.name)
        conn.execute(file.read_text(encoding="utf-8").encode())
        conn.execute("INSERT INTO ops.schema_migrations (version) VALUES (%s)", (file.name,))
        applied.append(file.name)
    conn.commit()
    return applied


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    with connect() as conn:
        applied = migrate(conn)
    print(f"applied {len(applied)} migration(s): {', '.join(applied) or 'none'}")


if __name__ == "__main__":
    main()
