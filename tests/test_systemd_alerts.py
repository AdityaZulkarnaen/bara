import logging
from unittest.mock import Mock

import pytest

from bara.orchestration import alerts


def test_systemd_missing_webhook_logs_locally(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("ALERT_WEBHOOK_URL", raising=False)
    send = Mock()
    monkeypatch.setattr(alerts, "send_alert", send)
    assert alerts.report_systemd_failure("firms") == 0
    assert "bara@firms.service" in caplog.text
    send.assert_not_called()


def test_systemd_webhook_uses_metadata_only(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "private-endpoint")
    monkeypatch.setenv("MONITOR_INVOCATION_ID", "run42")
    monkeypatch.setenv("MONITOR_SERVICE_RESULT", "timeout")
    send = Mock(return_value=False)
    monkeypatch.setattr(alerts, "send_alert", send)
    assert alerts.report_systemd_failure("selftest") == 0
    send.assert_not_called()
    assert alerts.report_systemd_failure("bmkg") == 1
    url, body = send.call_args.args
    assert url == "private-endpoint"
    assert "private-endpoint" not in body + caplog.text
    assert "run42" in body and "timeout" in body and "bara@bmkg.service" in body
