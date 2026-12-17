"""Dagster wiring: lineage, contract failures stop the run, alerts never leak the webhook."""

import logging

import dagster as dg
import httpx
import pytest

from bara.ingest.raw_loader import FileResult
from bara.orchestration import alerts, definitions
from bara.orchestration.definitions import defs, firms_raw


def downstream_of(asset: dg.AssetsDefinition) -> set[dg.AssetKey]:
    return dg.AssetSelection.assets(asset).downstream().resolve(defs.resolve_asset_graph())


def test_definitions_resolve() -> None:
    assert {j.name for j in defs.jobs or []} >= {"firms_pipeline", "bmkg_pipeline", "full_rebuild"}
    crons = {s.name: s.cron_schedule for s in defs.schedules or []}
    assert crons == {"firms_every_3h": "15 */3 * * *", "bmkg_twice_daily": "0 4,16 * * *"}


def test_raw_assets_feed_the_right_dbt_models() -> None:
    firms = downstream_of(definitions.firms_raw)
    bmkg = downstream_of(definitions.bmkg_raw)
    assert dg.AssetKey(["gold", "fct_hotspot_daily_regency"]) in firms
    assert dg.AssetKey(["gold", "fct_forecast_latest"]) not in firms
    assert dg.AssetKey(["gold", "fct_forecast_latest"]) in bmkg
    assert dg.AssetKey(["gold", "fct_hotspot_daily_regency"]) not in bmkg


def fake_results(status: str) -> list[FileResult]:
    return [FileResult("a" * 64, "firms", status, 0 if status != "loaded" else 40, 3, "bad rows")]


def test_contract_failure_fails_the_asset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(definitions.raw_loader, "run", lambda sources: fake_results("quarantined"))
    result = dg.materialize([firms_raw], raise_on_error=False)
    assert not result.success


def test_clean_load_succeeds_with_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(definitions.raw_loader, "run", lambda sources: fake_results("loaded"))
    result = dg.materialize([firms_raw])
    assert result.success
    mat = result.asset_materializations_for_node("raw__firms_detections")[0]
    assert mat.metadata["rows_loaded"].value == 40


WEBHOOK = "https://discord.com/api/webhooks/123/SECRET-TOKEN"


def test_format_and_payload() -> None:
    message = alerts.format_failure(
        "firms_pipeline", "run-1", "Failure: 2 files\nTraceback", "http://localhost:3000/"
    )
    assert "firms_pipeline" in message and "Traceback" not in message
    assert message.endswith("http://localhost:3000/runs/run-1")
    assert alerts.payload_for(WEBHOOK, "m") == {"content": "m"}
    assert alerts.payload_for("https://hooks.slack.com/services/x", "m") == {"text": "m"}


def test_send_alert_posts_json() -> None:
    sent: list[httpx.Request] = []
    transport = httpx.MockTransport(lambda r: sent.append(r) or httpx.Response(204))
    assert alerts.send_alert(WEBHOOK, "hello", transport=transport)
    assert sent[0].read() == b'{"content":"hello"}'


def test_failed_webhook_never_logs_the_url(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}")

    assert not alerts.send_alert(WEBHOOK, "x", transport=httpx.MockTransport(boom))
    assert not alerts.send_alert(
        WEBHOOK, "x", transport=httpx.MockTransport(lambda r: httpx.Response(500))
    )
    assert "SECRET-TOKEN" not in caplog.text


def test_no_webhook_only_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    assert not alerts.send_alert("", "pipeline broke")
    assert "pipeline broke" in caplog.text
