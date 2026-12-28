from datetime import UTC, datetime
from pathlib import Path

import pytest

from bara.contracts import firms

FETCHED = datetime(2026, 12, 17, 3, 0, tzinfo=UTC)
VIIRS_HEADER = (
    "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,"
    "confidence,version,bright_ti5,frp,daynight"
)
GOOD_VIIRS = "-2.5,113.9,330.1,0.4,0.4,2026-12-16,453,N20,VIIRS,n,2.0NRT,290.2,3.1,D"


def csv(*rows: str, header: str = VIIRS_HEADER) -> bytes:
    return "\n".join([header, *rows, ""]).encode()


@pytest.mark.parametrize(
    ("name", "product", "rows"),
    [
        ("VIIRS_SNPP_NRT_2026-12-16.csv", "VIIRS_SNPP_NRT", 0),
        ("VIIRS_NOAA20_NRT_2026-12-16.csv", "VIIRS_NOAA20_NRT", 263),
        ("VIIRS_NOAA21_NRT_2026-12-16.csv", "VIIRS_NOAA21_NRT", 305),
        ("MODIS_NRT_2026-12-16.csv", "MODIS_NRT", 40),
    ],
)
def test_real_fixtures_pass(fixtures_dir: Path, name: str, product: str, rows: int) -> None:
    result = firms.validate_file((fixtures_dir / "firms" / name).read_bytes(), product, FETCHED)
    assert result.file_error is None
    assert result.rejected == []
    assert len(result.rows) == rows
    assert result.decision == "loaded"


def test_typed_values_and_original_acq_time() -> None:
    result = firms.validate_file(csv(GOOD_VIIRS), "VIIRS_NOAA20_NRT", FETCHED)
    row = result.rows[0]
    assert row["row_number"] == 1 and row["acq_time"] == "453"
    assert row["latitude"] == -2.5 and row["confidence"] == "n"


@pytest.mark.parametrize(
    ("product", "day", "count"),
    [
        ("MODIS_SP", "2015-01-01", 15),
        ("VIIRS_SNPP_SP", "2015-01-01", 57),
        ("VIIRS_NOAA20_SP", "2023-03-31", 71),
        ("VIIRS_NOAA21_SP", "2023-03-31", 62),
    ],
)
def test_archive_is_opt_in(fixtures_dir: Path, product: str, day: str, count: int) -> None:
    data = (fixtures_dir / "firms" / f"{product}_{day}.csv").read_bytes()
    result = firms.validate_archive(data, product, FETCHED)
    assert result.contract == "firms_sp_csv_v1"
    assert len(result.rows) == count and not result.rejected
    assert all(r["type"] in range(4) for r in result.rows)
    assert firms.validate_file(data, product, FETCHED).file_error
    assert firms.validate_file(data, product.replace("_SP", "_NRT"), FETCHED).file_error


def test_archive_requires_valid_type() -> None:
    assert firms.validate_archive(csv(GOOD_VIIRS), "VIIRS_NOAA20_SP", FETCHED).file_error
    invalid = csv(GOOD_VIIRS + ",4", header=VIIRS_HEADER + ",type")
    assert firms.validate_archive(invalid, "VIIRS_NOAA20_SP", FETCHED).rejected


@pytest.mark.parametrize(
    ("bad_row", "reason"),
    [
        (GOOD_VIIRS.replace("-2.5,", "12.0,", 1), "latitude"),
        (GOOD_VIIRS.replace(",453,", ",2460,"), "acq_time"),
        (GOOD_VIIRS.replace(",453,", ",12a,"), "acq_time"),
        (GOOD_VIIRS.replace(",n,", ",x,"), "confidence"),
        (GOOD_VIIRS.replace(",3.1,D", ",-1,D"), "frp"),
        (GOOD_VIIRS.replace(",D", ",X"), "daynight"),
        (GOOD_VIIRS.replace(",N20,", ",N21,"), "satellite"),
        (GOOD_VIIRS.replace("2026-12-16", "2027-01-05"), "future"),
        (GOOD_VIIRS.replace("2026-12-16", "1999-01-01"), "acq_date"),
        (GOOD_VIIRS + ",extra", "extra cells"),
    ],
)
def test_bad_records_are_rejected_with_reason(bad_row: str, reason: str) -> None:
    result = firms.validate_file(csv(GOOD_VIIRS, bad_row), "VIIRS_NOAA20_NRT", FETCHED)
    assert len(result.rows) == 1
    assert [r.row_number for r in result.rejected] == [2]
    assert reason in result.rejected[0].reason


def test_wrong_header_is_a_file_failure() -> None:
    result = firms.validate_file(
        csv(header=VIIRS_HEADER.replace("frp", "fire")), "VIIRS_NOAA20_NRT", FETCHED
    )
    assert result.decision == "failed"
    assert "missing ['frp']" in (result.file_error or "")


def test_error_text_is_a_file_failure() -> None:
    result = firms.validate_file(b"Invalid MAP_KEY.", "MODIS_NRT", FETCHED)
    assert result.decision == "failed"


def test_one_percent_rule() -> None:
    good = [GOOD_VIIRS] * 99
    bad = GOOD_VIIRS.replace(",n,", ",x,")
    assert firms.validate_file(csv(*good, bad), "VIIRS_NOAA20_NRT", FETCHED).decision == "loaded"
    assert (
        firms.validate_file(csv(*good[:98], bad, bad), "VIIRS_NOAA20_NRT", FETCHED).decision
        == "quarantined"
    )
