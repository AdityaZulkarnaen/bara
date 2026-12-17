import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bara.ingest.storage import BronzeWriter, new_run_id, sha256_hex

FETCHED = datetime(2026, 12, 17, 3, 15, tzinfo=UTC)


def write(writer: BronzeWriter, content: bytes = b"a,b\n1,2\n", part: str = "P_2026-12-16"):  # type: ignore[no-untyped-def]
    return writer.write(
        content=content,
        source="firms",
        source_product="MODIS_NRT",
        run_id="20261217T031500Z-abcd1234",
        part=part,
        ext="csv",
        request_url="https://firms.example/api/***/x",
        fetched_at=FETCHED,
        http_status=200,
        content_type="text/plain",
        row_count=1,
        window_start=datetime(2026, 12, 16, tzinfo=UTC),
        window_end=datetime(2026, 12, 17, tzinfo=UTC),
    )


def test_layout_bytes_and_sidecar(tmp_path: Path) -> None:
    bronze = write(BronzeWriter(tmp_path))
    expected = tmp_path / "firms/2026/12/17/20261217T031500Z-abcd1234/P_2026-12-16.csv"
    assert bronze.path == expected
    assert expected.read_bytes() == b"a,b\n1,2\n"
    meta = json.loads(bronze.meta_path.read_text(encoding="utf-8"))
    assert meta["_file_sha256"] == sha256_hex(b"a,b\n1,2\n")
    assert meta["_source"] == "firms"
    assert meta["_fetched_at"] == "2026-12-17T03:15:00+00:00"
    assert meta["_request_url"].endswith("/***/x")
    assert meta["row_count"] == 1 and meta["bytes"] == 8


def test_never_overwrites(tmp_path: Path) -> None:
    writer = BronzeWriter(tmp_path)
    write(writer)
    with pytest.raises(FileExistsError):
        write(writer, content=b"different")
    assert next(tmp_path.rglob("*.csv")).read_bytes() == b"a,b\n1,2\n"


def test_rejects_unsafe_part_and_naive_time(tmp_path: Path) -> None:
    writer = BronzeWriter(tmp_path)
    with pytest.raises(ValueError):
        write(writer, part="../escape")
    with pytest.raises(ValueError):
        writer.write(
            content=b"",
            source="firms",
            source_product="X",
            run_id="r",
            part="p",
            ext="csv",
            request_url="u",
            fetched_at=datetime(2026, 12, 17),  # noqa: DTZ001 - deliberately naive
            http_status=200,
            content_type=None,
            row_count=0,
        )


def test_run_id_is_sortable_and_unique() -> None:
    a, b = new_run_id(FETCHED), new_run_id(FETCHED)
    assert a.startswith("20261217T031500Z-") and a != b
