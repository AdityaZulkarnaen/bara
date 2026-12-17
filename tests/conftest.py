from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES


@pytest.fixture
def db_conn():  # type: ignore[no-untyped-def]
    """Migrated connection; everything a test writes is rolled back."""
    from bara.db.connection import connect, migrate

    with connect() as conn:
        migrate(conn)
        try:
            yield conn
        finally:
            conn.rollback()
