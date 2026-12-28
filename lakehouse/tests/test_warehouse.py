from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from lakehouse.warehouse import append, query, warehouse

from bara.ingest.storage import BronzeWriter, new_run_id

FIXTURES = Path("tests/fixtures/firms")


def bronze(root: Path, name: str, content: bytes | None = None) -> Path:
    product, day = name.rsplit("_", 1)
    start = datetime.fromisoformat(day).replace(tzinfo=UTC)
    data = content if content is not None else (FIXTURES / (name + ".csv")).read_bytes()
    return (
        BronzeWriter(root / "bronze")
        .write(
            content=data,
            source="firms",
            source_product=product,
            run_id=new_run_id(),
            part=name,
            ext="csv",
            request_url="fixture",
            fetched_at=datetime(2026, 12, 17, tzinfo=UTC),
            http_status=200,
            content_type="text/csv",
            row_count=len(data.splitlines()) - 1,
            window_start=start,
            window_end=start + timedelta(days=1),
        )
        .path
    )


def test_reopen_replay_and_time_travel(tmp_path: Path) -> None:
    nrt = [bronze(tmp_path, f.stem) for f in FIXTURES.glob("*_NRT_*.csv")]
    sp = [bronze(tmp_path, f.stem) for f in FIXTURES.glob("*_SP_2015-01-01.csv")]
    with warehouse(tmp_path) as table:
        assert append(table, nrt + nrt) == 608
        timestamp = datetime.fromtimestamp(table.current_snapshot().timestamp_ms / 1000, UTC)
    with warehouse(tmp_path) as table:
        assert append(table, sp) == 72
        assert append(table, nrt + sp) == 0
        assert len(table.snapshots()) == 2
        assert len(list(tmp_path.rglob("*.parquet"))) == 2
        with query(table, timestamp) as db:
            assert db.execute("select count(*),sum(detections) from cell_day").fetchone() == (
                321,
                608,
            )
            assert db.execute("""select cell, acquired_at from versions
                where source_product='MODIS_NRT' and row_number=1""").fetchone() == (
                610610187161567231,
                datetime(2026, 12, 16, 8, 7, tzinfo=UTC),
            )
        with query(table) as db:
            assert db.execute("select sum(detections) from cell_day").fetchone() == (680,)
            assert db.execute("select count(source_type) from versions").fetchone() == (72,)
        with (
            pytest.raises(ValueError, match="no snapshot"),
            query(table, timestamp - timedelta(seconds=1)),
        ):
            pass


def test_exact_sp_revision_keeps_both(tmp_path: Path) -> None:
    data = (FIXTURES / "MODIS_NRT_2026-12-16.csv").read_bytes().splitlines()
    nrt = bronze(tmp_path, "MODIS_NRT_2026-12-16", b"\n".join(data[:2]))
    revised = data[1].replace(b"6.1NRT", b"6.1").replace(b"13.7,D", b"12.1,D")
    sp = bronze(tmp_path, "MODIS_SP_2026-12-16", data[0] + b",type\n" + revised + b",0")
    with warehouse(tmp_path) as table:
        assert append(table, [nrt, sp]) == 2
        with query(table) as db:
            assert db.execute("select product, is_current from versions order by 1").fetchall() == [
                ("NRT", False),
                ("SP", True),
            ]
            assert db.execute("select detections, max_frp_mw from cell_day").fetchone() == (1, 12.1)


def test_fail_closed(tmp_path: Path) -> None:
    good = bronze(tmp_path, "MODIS_NRT_2026-12-16")
    bad = bronze(tmp_path, "VIIRS_SNPP_NRT_2026-12-16", b"bad,header\n")
    empty = bronze(tmp_path, "VIIRS_SNPP_NRT_2026-12-16")
    with warehouse(tmp_path) as table:
        assert append(table, [empty]) == 0
        with pytest.raises(ValueError, match="header"):
            append(table, [good, bad])
        bad.write_bytes(b"changed")
        with pytest.raises(ValueError, match="checksum"):
            append(table, [bad])
        assert not table.snapshots()
