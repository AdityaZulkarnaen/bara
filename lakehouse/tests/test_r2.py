from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from lakehouse import r2
from pydantic import SecretStr

ENDPOINT = "https://" + "a" * 32 + ".r2.cloudflarestorage.com"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(r2, "LEDGER", tmp_path / "usage.sqlite")


def start(**usage: int) -> None:
    r2.initialize(
        ENDPOINT,
        datetime.now(UTC) + timedelta(days=2),
        {"class_a": 0, "class_b": 0, "storage_bytes": 0, **usage},
    )


def test_unknown_period_and_reset() -> None:
    with pytest.raises(r2.BudgetBlockedError):
        r2.budget(ENDPOINT, "GET")
    with pytest.raises(r2.BudgetBlockedError):
        start(class_b=-1)
    with pytest.raises(r2.BudgetBlockedError):
        r2.initialize(ENDPOINT, datetime.now(UTC) - timedelta(days=1), dict(r2.CAP))
    start()
    with pytest.raises(r2.BudgetBlockedError):
        start()
    with pytest.raises(r2.BudgetBlockedError):
        r2.budget("other-account", "GET")
    with pytest.raises(r2.BudgetBlockedError):
        r2.budget(ENDPOINT, "POST")


def test_concurrent_last_read() -> None:
    start(class_b=7_999_999)

    def read(_: int) -> bool:
        try:
            r2.budget(ENDPOINT, "GET")
        except r2.BudgetBlockedError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(read, range(12))) == 1
    assert r2.budget(ENDPOINT)["blocked"]
    with pytest.raises(r2.BudgetBlockedError):
        r2.budget(ENDPOINT, "PUT", 1)


@pytest.mark.parametrize("limit", ["class_a", "storage_bytes"])
def test_real_sdk_hook_without_network(monkeypatch: pytest.MonkeyPatch, limit: str) -> None:
    client = r2.R2(
        r2.Settings(
            endpoint=ENDPOINT,
            bucket="bara-test",
            access_key_id=SecretStr("fixture"),
            secret_access_key=SecretStr("fixture"),
        )
    )
    sent = []

    def send(request: Any) -> None:
        sent.append(request.method)
        raise TimeoutError

    monkeypatch.setattr(client._client._endpoint.http_session, "send", send)
    with pytest.raises(r2.BudgetBlockedError):
        client.get("foo")
    start(**{limit: r2.CAP[limit] - (3 if limit == "storage_bytes" else 1)})
    if limit == "storage_bytes":
        with pytest.raises(r2.BudgetBlockedError):
            client.put("foo", b"four")
    with pytest.raises(TimeoutError):
        client.get("foo")
    with pytest.raises(TimeoutError):
        client.put("foo", b"abc")
    with pytest.raises(r2.BudgetBlockedError):
        client.put("foo", b"a")
    assert sent == ["GET", "PUT"]
    status = r2.budget(ENDPOINT)
    assert status["used_upper_bound"][limit] == r2.CAP[limit]
    assert status["used_upper_bound"]["class_b"] == 1
    assert status["blocked"]
