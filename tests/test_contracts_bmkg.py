import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bara.contracts import bmkg

FETCHED = datetime(2026, 12, 17, 16, 40, tzinfo=UTC)  # when the fixtures were fetched
ADM4 = "62.71.01.1001"


def fixture(fixtures_dir: Path, adm4: str = ADM4) -> dict:  # type: ignore[type-arg]
    return json.loads((fixtures_dir / "bmkg" / f"bmkg_{adm4}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("adm4", ["15.71.01.1001", "16.71.01.1001", "62.71.01.1001"])
def test_real_fixtures_pass(fixtures_dir: Path, adm4: str) -> None:
    content = (fixtures_dir / "bmkg" / f"bmkg_{adm4}.json").read_bytes()
    result = bmkg.validate_file(content, adm4, FETCHED)
    assert result.file_error is None and result.rejected == []
    assert len(result.rows) == 17


def test_times_become_utc(fixtures_dir: Path) -> None:
    doc = fixture(fixtures_dir)
    result = bmkg.validate_file(json.dumps(doc).encode(), ADM4, FETCHED)
    first = result.rows[0]
    assert first["valid_at"] == datetime(2026, 12, 17, 16, 0, tzinfo=UTC)
    assert first["issued_at"] == datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    assert first["local_datetime"] == "2026-12-17 23:00:00"  # original string kept
    assert first["adm4_code"] == ADM4


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("t", 60, "t:"),
        ("hu", -1, "hu:"),
        ("ws", 500, "ws:"),
        ("tcc", 101, "tcc:"),
        ("wd", "NORTH", "compass"),
        ("weather", "cloudy", "weather:"),
        ("utc_datetime", "2026-12-25 00:00:00", "outside"),
        ("utc_datetime", "2026-12-17T16:00:00Z", "utc_datetime"),
        ("analysis_date", "2026-12-17T18:00:00", "after fetch"),
    ],
)
def test_bad_entries_are_rejected(
    fixtures_dir: Path, field: str, value: object, reason: str
) -> None:
    doc = fixture(fixtures_dir)
    doc["data"][0]["cuaca"][0][0][field] = value
    result = bmkg.validate_file(json.dumps(doc).encode(), ADM4, FETCHED)
    assert [r.row_number for r in result.rejected] == [1]
    assert reason in result.rejected[0].reason
    assert result.decision == "quarantined"  # 1 of 17 is more than 1 %


def test_wrong_location_is_a_file_failure(fixtures_dir: Path) -> None:
    content = (fixtures_dir / "bmkg" / f"bmkg_{ADM4}.json").read_bytes()
    result = bmkg.validate_file(content, "15.71.01.1001", FETCHED)
    assert result.decision == "failed" and "!= requested" in (result.file_error or "")


def test_error_document_is_a_file_failure(fixtures_dir: Path) -> None:
    content = (fixtures_dir / "bmkg" / "error_404_14.71.01.1001.json").read_bytes()
    assert bmkg.validate_file(content, "14.71.01.1001", FETCHED).decision == "failed"
