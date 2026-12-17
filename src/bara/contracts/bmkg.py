"""BMKG forecast JSON contract (docs/DATA_CONTRACTS.md § BMKG).

File level: JSON parses; has location metadata and a non-empty forecast list; the location's
adm4 code equals the requested code.
Record level: ranges and enums below, relative to the file's fetch time.

Time conversion happens here, on ingest: `utc_datetime` (`YYYY-MM-DD HH:MM:SS`, no zone) and
`analysis_date` (ISO, no zone) are both UTC and become timezone-aware `valid_at` / `issued_at`.
`local_datetime` is kept as the original string.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from bara.contracts.common import ContractResult, RejectedRecord, describe

CONTRACT = "bmkg_json_v1"

COMPASS_16 = frozenset(
    [
        "N",
        "NNE",
        "NE",
        "ENE",
        "E",
        "ESE",
        "SE",
        "SSE",
        "S",
        "SSW",
        "SW",
        "WSW",
        "W",
        "WNW",
        "NW",
        "NNW",
    ]
)
VALID_AT_BEFORE_FETCH = timedelta(hours=6)
VALID_AT_AFTER_FETCH = timedelta(days=4)


def _naive_utc(value: object, fmt: str | None = None) -> datetime:
    if not isinstance(value, str):
        raise ValueError("expected a string")
    # BMKG sends UTC without a zone; UTC is attached explicitly below.
    parsed = datetime.strptime(value, fmt) if fmt else datetime.fromisoformat(value)  # noqa: DTZ007
    if parsed.tzinfo is not None:
        raise ValueError("expected no timezone (BMKG sends UTC without one)")
    return parsed.replace(tzinfo=UTC)


class BmkgEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    utc_datetime: datetime
    analysis_date: datetime
    local_datetime: str
    t: float = Field(ge=-5, le=45)
    hu: float = Field(ge=0, le=100)
    ws: float = Field(ge=0, le=200)
    tcc: float = Field(ge=0, le=100)
    wd: str
    wd_deg: float | None = Field(default=None, ge=0, le=360)
    wd_to: str | None = None
    weather: int
    weather_desc: str | None = None
    weather_desc_en: str | None = None
    vs: float | None = None
    vs_text: str | None = None
    time_index: str | None = None

    @field_validator("utc_datetime", mode="before")
    @classmethod
    def _utc(cls, value: object) -> datetime:
        return _naive_utc(value, "%Y-%m-%d %H:%M:%S")

    @field_validator("analysis_date", mode="before")
    @classmethod
    def _analysis(cls, value: object) -> datetime:
        return _naive_utc(value)

    @field_validator("wd")
    @classmethod
    def _compass(cls, value: str) -> str:
        if value not in COMPASS_16:
            raise ValueError(f"{value!r} is not a 16-point compass direction")
        return value


def validate_file(content: bytes, adm4: str, fetched_at: datetime) -> ContractResult:
    result = ContractResult(contract=CONTRACT)
    try:
        payload = json.loads(content)
        location = payload["lokasi"]
        days = payload["data"][0]["cuaca"]
        entries: list[dict[str, Any]] = [entry for day in days for entry in day]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        result.file_error = f"not a BMKG forecast document: {type(exc).__name__}: {exc}"
        return result
    if location.get("adm4") != adm4:
        result.file_error = f"location adm4 {location.get('adm4')!r} != requested {adm4!r}"
        return result
    if not entries:
        result.file_error = "no forecast entries"
        return result

    earliest = fetched_at - VALID_AT_BEFORE_FETCH
    latest = fetched_at + VALID_AT_AFTER_FETCH
    for row_number, raw in enumerate(entries, start=1):
        try:
            entry = BmkgEntry.model_validate(raw)
        except ValidationError as exc:
            result.rejected.append(RejectedRecord(row_number, raw, describe(exc)))
            continue
        problems = []
        if not earliest <= entry.utc_datetime <= latest:
            problems.append(f"utc_datetime: {entry.utc_datetime} outside [fetch-6h, fetch+4d]")
        if entry.analysis_date > fetched_at:
            problems.append(f"analysis_date: {entry.analysis_date} after fetch {fetched_at}")
        if problems:
            result.rejected.append(RejectedRecord(row_number, raw, "; ".join(problems)))
            continue
        row = entry.model_dump()
        row["valid_at"] = row.pop("utc_datetime")
        row["issued_at"] = row.pop("analysis_date")
        result.rows.append({"row_number": row_number, "adm4_code": adm4, **row})
    return result
