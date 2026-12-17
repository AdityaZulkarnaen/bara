"""Integration: the docker compose Postgres is up with PostGIS and the layer schemas."""

import psycopg
import pytest

from bara.config import Settings

pytestmark = pytest.mark.integration


def test_postgis_and_schemas_exist() -> None:
    settings = Settings()
    with psycopg.connect(settings.postgres_conninfo(), connect_timeout=5) as conn:
        version = conn.execute("select postgis_version()").fetchone()
        assert version is not None
        schemas = {
            row[0]
            for row in conn.execute(
                "select schema_name from information_schema.schemata"
            ).fetchall()
        }
    assert {"ops", "ref", "silver", "gold"} <= schemas
