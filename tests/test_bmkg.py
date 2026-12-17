from datetime import UTC, datetime
from pathlib import Path

import httpx
import psycopg
import pytest

from bara.ingest import bmkg
from bara.ingest.http import HttpClient, RateLimiter

TEMPLATE = "https://www.bmkg.go.id/publik/cuaca/{adm4}"
FIXTURE_VILLAGES = ["15.71.01.1001", "16.71.01.1001", "62.71.01.1001"]
SEED = Path(__file__).parent.parent / "transform" / "seeds" / "seed_villages.csv"


def test_build_url_validates_code() -> None:
    assert bmkg.build_url(TEMPLATE, "62.71.01.1001") == (
        "https://www.bmkg.go.id/publik/cuaca/62.71.01.1001"
    )
    with pytest.raises(ValueError):
        bmkg.build_url(TEMPLATE, "62.71.01")


def test_seed_has_50_unique_valid_villages() -> None:
    villages = bmkg.load_villages(SEED)
    assert len(villages) == 50
    assert {v[:2] for v in villages} == {"14", "15", "16", "61", "62"}


@pytest.mark.parametrize("adm4", FIXTURE_VILLAGES)
def test_forecast_entries_flattens_days(fixtures_dir: Path, adm4: str) -> None:
    content = (fixtures_dir / "bmkg" / f"bmkg_{adm4}.json").read_bytes()
    entries = bmkg.forecast_entries(content)
    assert entries is not None and len(entries) == 17
    start, end = bmkg.valid_window(entries)
    assert start == datetime(2026, 12, 17, 16, tzinfo=UTC)
    assert end is not None and end > start


def test_forecast_entries_rejects_error_body(fixtures_dir: Path) -> None:
    content = (fixtures_dir / "bmkg" / "error_404_14.71.01.1001.json").read_bytes()
    assert bmkg.forecast_entries(content) is None
    assert bmkg.forecast_entries(b"<html>") is None


def make_client(fixtures_dir: Path, calls: list[str]) -> HttpClient:
    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        adm4 = request.url.path.rsplit("/", 1)[-1]
        path = fixtures_dir / "bmkg" / f"bmkg_{adm4}.json"
        if not path.exists():
            path = fixtures_dir / "bmkg" / "error_404_14.71.01.1001.json"
            return httpx.Response(404, content=path.read_bytes())
        return httpx.Response(200, content=path.read_bytes())

    return HttpClient(
        source="bmkg",
        requests_per_minute=6000,
        transport=httpx.MockTransport(handle),
        sleep=lambda s: None,
        now=lambda: datetime(2026, 12, 17, 13, 0, tzinfo=UTC),
        limiter=RateLimiter(6000, sleep=lambda s: None),
    )


@pytest.mark.integration
def test_rerun_adds_nothing_and_404_is_an_error(
    tmp_path: Path, fixtures_dir: Path, db_conn: psycopg.Connection[tuple[object, ...]]
) -> None:
    calls: list[str] = []
    villages = [*FIXTURE_VILLAGES, "14.71.01.1001"]  # last one 404s
    with make_client(fixtures_dir, calls) as client:
        kwargs = {"client": client, "writer": bmkg.BronzeWriter(tmp_path), "conn": db_conn}
        first = bmkg.ingest(url_template=TEMPLATE, villages=villages, run_id="r1", **kwargs)  # type: ignore[arg-type]
        second = bmkg.ingest(url_template=TEMPLATE, villages=villages, run_id="r2", **kwargs)  # type: ignore[arg-type]
    assert [o.status for o in first] == ["new", "new", "new", "error"]
    assert [o.status for o in second] == ["duplicate", "duplicate", "duplicate", "error"]
    assert len(list(tmp_path.rglob("*.json.meta.json"))) == 6  # 404 bodies are not stored
