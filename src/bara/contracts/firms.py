"""FIRMS CSV contract (docs/DATA_CONTRACTS.md § FIRMS).

File level: parses as CSV; the header has exactly the instrument's columns (any order).
Record level: ranges and enums below. Values are typed, never silently fixed: the only rule
applied to a value is left-padding `acq_time` to 4 digits for the range check, as documented.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from bara.contracts.common import ContractResult, RejectedRecord, describe

CONTRACT = "firms_csv_v1"

VIIRS_COLUMNS = frozenset(
    [
        "latitude",
        "longitude",
        "bright_ti4",
        "scan",
        "track",
        "acq_date",
        "acq_time",
        "satellite",
        "instrument",
        "confidence",
        "version",
        "bright_ti5",
        "frp",
        "daynight",
    ]
)
MODIS_COLUMNS = frozenset(
    [
        "latitude",
        "longitude",
        "brightness",
        "scan",
        "track",
        "acq_date",
        "acq_time",
        "satellite",
        "instrument",
        "confidence",
        "version",
        "bright_t31",
        "frp",
        "daynight",
    ]
)

# Satellite codes per product. N20/N21/Aqua seen in real responses (2026-12-17);
# `N` for S-NPP and `Terra` per FIRMS documentation.
SATELLITES: dict[str, frozenset[str]] = {
    "VIIRS_SNPP_NRT": frozenset({"N"}),
    "VIIRS_NOAA20_NRT": frozenset({"N20"}),
    "VIIRS_NOAA21_NRT": frozenset({"N21"}),
    "MODIS_NRT": frozenset({"Aqua", "Terra"}),
}

FIRST_DATE = date(2000, 11, 1)
ARCHIVE_SATELLITES = {name.removesuffix("_NRT") + "_SP": s for name, s in SATELLITES.items()}


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    latitude: float = Field(ge=-11.5, le=6.5)
    longitude: float = Field(ge=94.5, le=141.5)
    scan: float = Field(gt=0)
    track: float = Field(gt=0)
    acq_date: date
    acq_time: str = Field(pattern=r"^\d{1,4}$")
    satellite: str
    instrument: str
    version: str
    frp: float = Field(ge=0)
    daynight: Literal["D", "N"]

    @field_validator("acq_date")
    @classmethod
    def _date_in_range(cls, value: date) -> date:
        if value < FIRST_DATE:
            raise ValueError(f"before {FIRST_DATE}")
        return value

    @field_validator("acq_time")
    @classmethod
    def _time_is_hhmm(cls, value: str) -> str:
        padded = value.zfill(4)
        if int(padded[:2]) > 23 or int(padded[2:]) > 59:
            raise ValueError(f"not a valid HHMM time after padding: {padded}")
        return value  # original kept; staging builds acquired_at


class ViirsRecord(_Base):
    bright_ti4: float = Field(gt=0)
    bright_ti5: float = Field(gt=0)
    confidence: Literal["l", "n", "h"]
    instrument: Literal["VIIRS"]


class ModisRecord(_Base):
    brightness: float = Field(gt=0)
    bright_t31: float = Field(gt=0)
    confidence: int = Field(ge=0, le=100)
    instrument: Literal["MODIS"]


class ViirsArchiveRecord(ViirsRecord):
    type: int = Field(ge=0, le=3)


class ModisArchiveRecord(ModisRecord):
    type: int = Field(ge=0, le=3)


def validate_file(content: bytes, product: str, fetched_at: datetime) -> ContractResult:
    """Validate one FIRMS CSV. `fetched_at` bounds `acq_date` (no future dates)."""
    return _validate(content, product, fetched_at, archive=False)


def validate_archive(content: bytes, product: str, fetched_at: datetime) -> ContractResult:
    """Opt-in SP contract. Preserve the archive's numeric source classification."""
    return _validate(content, product, fetched_at, archive=True)


def _validate(
    content: bytes, product: str, fetched_at: datetime, *, archive: bool
) -> ContractResult:
    result = ContractResult(contract="firms_sp_csv_v1" if archive else CONTRACT)
    satellites = ARCHIVE_SATELLITES if archive else SATELLITES
    if product not in satellites:
        result.file_error = f"unknown product {product!r}"
        return result
    is_modis = product.startswith("MODIS")
    expected = MODIS_COLUMNS if is_modis else VIIRS_COLUMNS
    model: type[_Base] = ModisRecord if is_modis else ViirsRecord
    if archive:
        expected = expected | {"type"}
        model = ModisArchiveRecord if is_modis else ViirsArchiveRecord

    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        result.file_error = f"not UTF-8: {exc}"
        return result
    reader = csv.DictReader(io.StringIO(text))
    header = set(reader.fieldnames or [])
    if header != expected or len(reader.fieldnames or []) != len(expected):
        missing = sorted(expected - header)
        extra = sorted(header - expected)
        result.file_error = f"header mismatch: missing {missing}, unexpected {extra}"
        return result

    latest_date = fetched_at.date() + timedelta(days=1)  # allow for timezone edges
    allowed_satellites = satellites[product]
    for row_number, raw in enumerate(reader, start=1):
        record: dict[str, Any] = dict(raw)
        if None in record:  # more cells than header columns
            result.rejected.append(RejectedRecord(row_number, _jsonable(record), "extra cells"))
            continue
        try:
            parsed = model.model_validate(record)
        except ValidationError as exc:
            result.rejected.append(RejectedRecord(row_number, record, describe(exc)))
            continue
        problems = []
        if parsed.acq_date > latest_date:
            problems.append(f"acq_date: in the future ({parsed.acq_date})")
        if parsed.satellite not in allowed_satellites:
            problems.append(f"satellite: {parsed.satellite!r} not in {sorted(allowed_satellites)}")
        if problems:
            result.rejected.append(RejectedRecord(row_number, record, "; ".join(problems)))
            continue
        result.rows.append({"row_number": row_number, **parsed.model_dump()})
    return result


def _jsonable(record: dict[Any, Any]) -> dict[str, Any]:
    return {str(k): v for k, v in record.items()}
