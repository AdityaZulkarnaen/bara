import logging
import random
from datetime import UTC, datetime

import httpx
import pytest

from bara.ingest.http import FetchError, HttpClient, RateLimiter, redact

KEY = "0123456789abcdef0123456789abcdef"
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


def make_client(handler: httpx.MockTransport, sleeps: list[float], **kw: object) -> HttpClient:
    return HttpClient(
        source="test",
        requests_per_minute=6000,
        secrets=[KEY],
        transport=handler,
        sleep=sleeps.append,
        now=lambda: NOW,
        rng=random.Random(42),
        limiter=RateLimiter(6000, sleep=lambda s: None),
        **kw,  # type: ignore[arg-type]
    )


def test_redact_replaces_secret_and_ignores_empty() -> None:
    url = f"https://firms.example/api/area/csv/{KEY}/MODIS_NRT/1,2,3,4/1"
    assert redact(url, [KEY, ""]) == "https://firms.example/api/area/csv/***/MODIS_NRT/1,2,3,4/1"


def test_rate_limiter_spaces_calls() -> None:
    clock = [100.0]
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    limiter = RateLimiter(60, clock=lambda: clock[0], sleep=sleep)  # 1 per second
    limiter.acquire()
    limiter.acquire()
    clock[0] += 0.25
    limiter.acquire()
    assert sleeps == [1.0, 0.75]


def test_rate_limiter_rejects_zero() -> None:
    with pytest.raises(ValueError):
        RateLimiter(0)


def test_retries_on_503_then_succeeds_with_redacted_url() -> None:
    calls: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if len(calls) < 3:
            return httpx.Response(503)
        return httpx.Response(
            200, text="latitude,longitude\n", headers={"content-type": "text/csv"}
        )

    sleeps: list[float] = []
    with make_client(httpx.MockTransport(handle), sleeps) as client:
        result = client.get(f"https://firms.example/api/{KEY}/x")
    assert result.ok and result.attempts == 3
    assert KEY in calls[0]  # the real request carries the key ...
    assert KEY not in result.url  # ... the returned URL does not
    assert result.url == "https://firms.example/api/***/x"
    assert result.fetched_at == NOW
    assert len(sleeps) == 2  # one backoff per retry
    assert 0 <= sleeps[0] <= 1.0 and 0 <= sleeps[1] <= 2.0  # full jitter under the cap


def test_honours_retry_after() -> None:
    responses = iter([httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(200)])
    sleeps: list[float] = []
    with make_client(httpx.MockTransport(lambda r: next(responses)), sleeps) as client:
        assert client.get("https://x.example/").ok
    assert sleeps == [7.0]


def test_404_is_returned_not_retried() -> None:
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(404, json={"error": True})

    with make_client(httpx.MockTransport(handle), []) as client:
        result = client.get("https://x.example/missing")
    assert result.status == 404 and not result.ok and len(calls) == 1


def test_gives_up_with_redacted_error() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}")

    with (
        make_client(httpx.MockTransport(handle), [], max_attempts=3) as client,
        pytest.raises(FetchError) as info,
    ):
        client.get(f"https://firms.example/{KEY}/x")
    assert KEY not in str(info.value)
    assert "after 3 attempts" in str(info.value)


def test_key_never_reaches_any_log(caplog: pytest.LogCaptureFixture) -> None:
    # Worst case: someone turns httpx logging up to DEBUG.
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger="httpx")
    responses = iter([httpx.Response(503), httpx.Response(200)])
    with make_client(httpx.MockTransport(lambda r: next(responses)), []) as client:
        client.get(f"https://firms.example/api/{KEY}/x")
    assert caplog.records, "expected some log output"
    assert KEY not in caplog.text
    assert "/***/" in caplog.text
