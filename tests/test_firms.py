from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import psycopg
import pytest

from bara.ingest import firms
from bara.ingest.http import HttpClient, RateLimiter

KEY = "0123456789abcdef0123456789abcdef"
PRODUCTS = ["VIIRS_SNPP_NRT", "VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT", "MODIS_NRT"]
BBOX = "94.7,-11.2,141.1,6.3"


def test_build_url() -> None:
    url = firms.build_url(KEY, "MODIS_NRT", BBOX, date(2026, 12, 16))
    assert url == (
        "https://firms.modaps.eosdis.nasa.gov/api/area/csv/"
        f"{KEY}/MODIS_NRT/94.7,-11.2,141.1,6.3/1/2026-12-16"
    )


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("VIIRS_SNPP_NRT_2026-12-16.csv", 0),  # header only: valid, empty
        ("VIIRS_NOAA20_NRT_2026-12-16.csv", 263),
        ("VIIRS_NOAA21_NRT_2026-12-16.csv", 305),
        ("MODIS_NRT_2026-12-16.csv", 40),
    ],
)
def test_count_rows_on_real_fixtures(fixtures_dir: Path, name: str, expected: int) -> None:
    assert firms.count_rows((fixtures_dir / "firms" / name).read_bytes()) == expected


def test_count_rows_rejects_non_csv() -> None:
    assert firms.count_rows(b"Invalid MAP_KEY.") is None
    assert firms.count_rows(b"") is None


def test_days_to_fetch() -> None:
    assert firms.days_to_fetch(date(2026, 12, 30), 3) == [
        date(2026, 12, 30),
        date(2026, 12, 31),
        date(2027, 1, 1),
    ]
    with pytest.raises(ValueError):
        firms.days_to_fetch(date(2026, 12, 1), 6)


def fixture_transport(fixtures_dir: Path, calls: list[str]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        product = request.url.path.split("/")[5]
        body = (fixtures_dir / "firms" / f"{product}_2026-12-16.csv").read_bytes()
        return httpx.Response(200, content=body, headers={"content-type": "text/plain"})

    return httpx.MockTransport(handle)


def client(transport: httpx.MockTransport) -> HttpClient:
    return HttpClient(
        source="firms",
        requests_per_minute=6000,
        secrets=[KEY],
        transport=transport,
        sleep=lambda s: None,
        now=lambda: datetime(2026, 12, 17, 3, 0, tzinfo=UTC),
        limiter=RateLimiter(6000, sleep=lambda s: None),
    )


@pytest.mark.integration
def test_rerunning_a_day_adds_nothing(
    tmp_path: Path, fixtures_dir: Path, db_conn: psycopg.Connection[tuple[object, ...]]
) -> None:
    calls: list[str] = []
    kwargs = {
        "writer": firms.BronzeWriter(tmp_path),
        "conn": db_conn,
        "map_key": KEY,
        "products": PRODUCTS,
        "bbox": BBOX,
        "start": date(2026, 12, 16),
        "days": 1,
    }
    with client(fixture_transport(fixtures_dir, calls)) as c:
        first = firms.ingest(client=c, run_id="run-a", **kwargs)  # type: ignore[arg-type]
        second = firms.ingest(client=c, run_id="run-b", **kwargs)  # type: ignore[arg-type]

    assert len(calls) == 8
    assert {o.status for o in second} == {"duplicate"}
    assert sum(o.row_count or 0 for o in first) == 263 + 305 + 40
    # every fetch is kept in bronze, with the key redacted in the sidecar
    assert len(list(tmp_path.rglob("*.csv"))) == 8
    for meta in tmp_path.rglob("*.meta.json"):
        text = meta.read_text(encoding="utf-8")
        assert KEY not in text and "/***/" in text


def test_response_echoing_the_key_is_not_stored(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(200, text=f"bad key {KEY}"))

    class NoDb:  # the database is never touched when the fetch fails
        pass

    with client(transport) as c:
        outcomes = firms.ingest(
            client=c,
            writer=firms.BronzeWriter(tmp_path),
            conn=NoDb(),  # type: ignore[arg-type]
            map_key=KEY,
            products=["MODIS_NRT"],
            bbox=BBOX,
            start=date(2026, 12, 16),
            days=1,
        )
    assert [o.status for o in outcomes] == ["error"]
    assert KEY not in outcomes[0].detail
    assert not list(tmp_path.rglob("*"))
