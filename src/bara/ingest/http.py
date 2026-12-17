"""Shared HTTP client for every source.

- Timeouts on every request.
- Retries on transport errors, 429 and 5xx, with exponential backoff and full jitter
  (honours `Retry-After` when the server sends it).
- A per-client rate limiter (requests per minute), so each source stays under its limit.
- Secrets (e.g. the FIRMS `MAP_KEY`, which sits in the URL path) are redacted from every URL
  that is logged or returned.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from types import TracebackType
from typing import Self

import httpx

log = logging.getLogger(__name__)

REDACTED = "***"
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


def redact(text: str, secrets: Iterable[str]) -> str:
    """Replace every non-empty secret in `text` with `***`."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    return text


class _RedactSecretsFilter(logging.Filter):
    """Redacts registered secrets from records of third-party loggers (httpx logs full URLs)."""

    def __init__(self) -> None:
        super().__init__()
        self.secrets: set[str] = set()

    def filter(self, record: logging.LogRecord) -> bool:
        if self.secrets:
            record.msg = redact(record.getMessage(), self.secrets)
            record.args = None
        return True


_secret_filter = _RedactSecretsFilter()
for _name in ("httpx", "httpcore"):
    _lib_logger = logging.getLogger(_name)
    _lib_logger.addFilter(_secret_filter)
    # httpx logs every request URL at INFO; the FIRMS key is part of that URL.
    if _lib_logger.level == logging.NOTSET:
        _lib_logger.setLevel(logging.WARNING)


class RateLimiter:
    """Spaces calls at least `60 / requests_per_minute` seconds apart. Thread-safe."""

    def __init__(
        self,
        requests_per_minute: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be > 0")
        self.interval = 60.0 / requests_per_minute
        self._clock = clock
        self._sleep = sleep
        self._next_allowed = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = self._clock()
            wait = self._next_allowed - now
            if wait > 0:
                self._sleep(wait)
                now += wait
            self._next_allowed = now + self.interval


@dataclass(frozen=True)
class FetchResult:
    """One HTTP response, with the URL already redacted."""

    url: str
    status: int
    content: bytes
    content_type: str | None
    fetched_at: datetime
    attempts: int

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


class FetchError(RuntimeError):
    """Raised when a request still fails after all retries. Message holds no secrets."""


class HttpClient:
    """`httpx.Client` wrapper with retries, rate limiting and URL redaction."""

    def __init__(
        self,
        *,
        source: str,
        requests_per_minute: float,
        secrets: Iterable[str] = (),
        timeout: float = 60.0,
        max_attempts: int = 5,
        backoff_base: float = 1.0,
        backoff_max: float = 60.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        rng: random.Random | None = None,
        limiter: RateLimiter | None = None,
    ) -> None:
        self.source = source
        self.max_attempts = max_attempts
        self.backoff_base = backoff_base
        self.backoff_max = backoff_max
        self._secrets = tuple(s for s in secrets if s)
        _secret_filter.secrets.update(self._secrets)
        self._sleep = sleep
        self._now = now
        self._rng = rng or random.Random()  # noqa: S311 - jitter, not crypto
        self._limiter = limiter or RateLimiter(requests_per_minute, sleep=sleep)
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            transport=transport,
            headers={"User-Agent": "bara-data-pipeline/0.1"},
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def redact(self, text: str) -> str:
        return redact(text, self._secrets)

    def _backoff(self, attempt: int, retry_after: str | None) -> float:
        if retry_after is not None and retry_after.isdigit():
            return min(float(retry_after), self.backoff_max)
        cap = min(self.backoff_max, self.backoff_base * 2 ** (attempt - 1))
        return self._rng.uniform(0, cap)  # full jitter

    def get(self, url: str) -> FetchResult:
        """GET with retries. Returns any final response (including 4xx such as 404).

        Raises `FetchError` if every attempt hit a transport error or a retryable status.
        """
        safe_url = self.redact(url)
        last_problem = "no attempt made"
        for attempt in range(1, self.max_attempts + 1):
            self._limiter.acquire()
            retry_after: str | None = None
            try:
                response = self._client.get(url)
            except httpx.TransportError as exc:
                last_problem = f"{type(exc).__name__}: {self.redact(str(exc))}"
            else:
                if response.status_code not in RETRY_STATUSES:
                    log.info(
                        "%s GET %s -> %s (attempt %d)",
                        self.source,
                        safe_url,
                        response.status_code,
                        attempt,
                    )
                    return FetchResult(
                        url=safe_url,
                        status=response.status_code,
                        content=response.content,
                        content_type=response.headers.get("content-type"),
                        fetched_at=self._now(),
                        attempts=attempt,
                    )
                last_problem = f"HTTP {response.status_code}"
                retry_after = response.headers.get("retry-after")
            if attempt < self.max_attempts:
                delay = self._backoff(attempt, retry_after)
                log.warning(
                    "%s GET %s failed (%s), retry %d/%d in %.1fs",
                    self.source,
                    safe_url,
                    last_problem,
                    attempt,
                    self.max_attempts - 1,
                    delay,
                )
                self._sleep(delay)
        raise FetchError(
            f"{self.source} GET {safe_url} failed after {self.max_attempts} attempts: "
            f"{last_problem}"
        )
