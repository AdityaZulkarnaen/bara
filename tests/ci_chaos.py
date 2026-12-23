"""After dbt build, run the real Dagster job against a corrupt NASA response in CI."""

import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import SecretStr

from bara.config import get_settings
from bara.db.connection import connect
from bara.ingest.http import FetchResult, HttpClient
from bara.orchestration.definitions import defs

# This test commits bronze metadata and quarantine records in the disposable CI database.
pytestmark = pytest.mark.skipif(
    os.getenv("GITHUB_ACTIONS") != "true", reason="requires the disposable CI database"
)


def test_bad_firms_response_stops_gold(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    assert settings.postgres_host == "localhost" and settings.postgres_db == "bara"
    monkeypatch.setattr(settings, "bronze_dir", tmp_path)
    monkeypatch.setattr(settings, "firms_sources", "VIIRS_NOAA20_NRT")
    monkeypatch.setattr(settings, "firms_map_key", SecretStr("ci-placeholder"))
    fixture = Path("tests/fixtures/firms/VIIRS_NOAA20_NRT_2026-12-16.csv")
    broken = fixture.read_bytes().replace(b",n,", b",BROKEN,", 10)
    digest = hashlib.sha256(broken).hexdigest()
    reply = FetchResult(
        "fixture://invalid-confidence",
        200,
        broken,
        "text/plain",
        datetime(2026, 12, 17, 3, tzinfo=UTC),
        1,
    )
    gold = (
        "select 'gold.fct_hotspot_daily_regency'::regclass::oid, count(*) "
        "from gold.fct_hotspot_daily_regency"
    )
    with connect() as conn:
        before = conn.execute(gold).fetchone()
    assert before and before[1] > 0
    with patch.object(HttpClient, "get", return_value=reply):
        job = defs.resolve_job_def("firms_pipeline")
        run = job.execute_in_process(raise_on_error=False)
    assert not run.success
    assert run.is_node_success("bronze__firms")
    assert run.is_node_failed("raw__firms_detections")
    assert run.is_node_skipped("bara_dbt_assets") or run.is_node_untouched("bara_dbt_assets")
    with connect() as conn:
        assert conn.execute(gold).fetchone() == before
        assert conn.execute(
            "select status from ops.load_log where file_sha256 = %s", (digest,)
        ).fetchone() == ("quarantined",)
        assert conn.execute(
            "select count(*) from ops.quarantine where file_sha256 = %s", (digest,)
        ).fetchone() == (10,)
        assert conn.execute(
            "select count(*) from raw.firms_detections where file_sha256 = %s", (digest,)
        ).fetchone() == (0,)
