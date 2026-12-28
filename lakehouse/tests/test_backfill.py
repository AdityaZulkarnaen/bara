import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

import httpx
import pytest
from lakehouse.backfill import available, backfill, backfill_range, next_month
from lakehouse.publish import plan, verify
from lakehouse.warehouse import warehouse
from pydantic import SecretStr

from bara.config import Settings
from bara.ingest.http import HttpClient

FIXTURES = Path("tests/fixtures/firms")
MONTH = date(2015, 1, 1)


def test_availability_respects_product_ranges() -> None:
    content = (FIXTURES / "data_availability.csv").read_bytes()
    assert available(content, MONTH) == ["MODIS_SP", "VIIRS_SNPP_SP"]
    february = set(available(content, date(2023, 2, 1)))
    assert february == {"MODIS_SP", "VIIRS_SNPP_SP", "VIIRS_NOAA20_SP"}
    assert set(available(content, date(2023, 3, 1))) == february | {"VIIRS_NOAA21_SP"}
    assert available(content, date(2026, 10, 1)) == ["MODIS_SP"]
    with pytest.raises(ValueError, match="No complete"):
        available(content, date(2026, 11, 1))
    assert next_month(date(2024, 2, 1)) == date(2024, 3, 1)
    assert next_month(date(2025, 12, 1)) == date(2026, 1, 1)


def test_resume_month_after_bad_response(tmp_path: Path) -> None:
    calls = []
    key = "dummy-for-redaction"
    sample = (FIXTURES / "MODIS_SP_2015-01-01.csv").read_bytes()

    def respond(request: httpx.Request) -> httpx.Response:
        if "data_availability" in request.url.path:
            return httpx.Response(
                200, content=b"data_id,min_date,max_date\nMODIS_SP,2000-11-01,2015-01-31\n"
            )
        calls.append(request.url.path.split("/")[-1])
        if len(calls) == 2:
            return httpx.Response(200, content=b"not a CSV")
        body = sample if calls[-1] == "2015-01-01" else sample.splitlines()[0] + b"\n"
        return httpx.Response(200, content=body)

    settings = Settings(firms_map_key=SecretStr(key))
    with (
        warehouse(tmp_path) as table,
        HttpClient(
            source="firms",
            requests_per_minute=10,
            secrets=[key],
            transport=httpx.MockTransport(respond),
            sleep=lambda _: None,
        ) as client,
    ):
        with pytest.raises(ValueError, match="header"):
            backfill(tmp_path, table, MONTH, settings, client)
        assert not table.snapshots()
        with pytest.raises(ValueError, match="incomplete"):
            plan(tmp_path, MONTH, MONTH, {"MODIS_SP"}, settings.firms_bbox)
        assert backfill(tmp_path, table, MONTH, settings, client) == {"MODIS_SP": 15}
        assert backfill(tmp_path, table, MONTH, settings, client) == {"MODIS_SP": 0}
        assert len(table.snapshots()) == 1
        assert len(calls) == 8 and calls.count("2015-01-01") == 1
        assert calls.count("2015-01-06") == 2 and calls[-1] == "2015-01-31"
    with closing(sqlite3.connect(tmp_path / "backfill.sqlite")) as log:
        assert log.execute(
            "select status,count(*),sum(rows) from backfill_log group by status"
        ).fetchall() == [("committed", 7, 15)]
    assert all(key not in p.read_text() for p in tmp_path.rglob("*.csv.meta.json"))
    (batch,) = plan(tmp_path, MONTH, MONTH, {"MODIS_SP"}, settings.firms_bbox)
    assert batch.rows == 15 and len(batch.paths) == 7
    with warehouse(tmp_path) as table:
        assert verify(table, [batch], {"MODIS_SP"}) == {
            "verified_rows": 15,
            "days_with_observations": 1,
        }
        with pytest.raises(ValueError, match="identity mismatch"):
            verify(table, [batch], {"VIIRS_SNPP_SP"})
    with pytest.raises(ValueError, match="missing product"):
        plan(tmp_path, MONTH, MONTH, {"MODIS_SP", "VIIRS_SNPP_SP"}, settings.firms_bbox)
    with pytest.raises(ValueError, match="missing product"):
        plan(tmp_path, MONTH, next_month(MONTH), {"MODIS_SP"}, settings.firms_bbox)
    batch.paths[0].write_bytes(b"damaged")
    with pytest.raises(ValueError, match="checksum"):
        plan(tmp_path, MONTH, MONTH, {"MODIS_SP"}, settings.firms_bbox)


def test_noaa20_starts_in_april_and_range_replays(tmp_path: Path) -> None:
    requests: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if "data_availability" in request.url.path:
            return httpx.Response(200, content=(FIXTURES / "data_availability.csv").read_bytes())
        product = "MODIS" if "MODIS_SP" in request.url.path else "VIIRS_SNPP"
        raw = (FIXTURES / f"{product}_SP_2015-01-01.csv").read_bytes()
        return httpx.Response(200, content=raw.splitlines()[0] + b"\n")

    settings = Settings(firms_map_key=SecretStr("offline-test"))
    march, april = date(2018, 3, 1), date(2018, 4, 1)
    with (
        warehouse(tmp_path) as table,
        HttpClient(
            source="firms",
            requests_per_minute=10,
            transport=httpx.MockTransport(respond),
            sleep=lambda _: None,
        ) as client,
    ):
        args = (tmp_path, table, march, april, settings, client)
        result = dict(backfill_range(*args))
        assert set(result[march]) == {"MODIS_SP", "VIIRS_SNPP_SP"}
        assert set(result[april]) == {*result[march], "VIIRS_NOAA20_SP"}
        assert len(requests) == 1 + 7 * 2 + 6 * 3
        requests.clear()
        assert dict(backfill_range(*args)) == result
        assert len(requests) == 1 and "data_availability" in requests[0]
        assert not table.snapshots()
