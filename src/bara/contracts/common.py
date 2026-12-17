"""Shared contract types and the failure policy from docs/DATA_CONTRACTS.md."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

# Record-level failures up to this share of a file: bad rows go to quarantine, the rest loads.
# Above it, the whole file is quarantined and nothing loads.
MAX_BAD_SHARE = 0.01


@dataclass(frozen=True)
class RejectedRecord:
    row_number: int | None  # 1-based data row (after the header); None for file-level problems
    raw_record: dict[str, Any] | None
    reason: str


@dataclass
class ContractResult:
    """Outcome of validating one bronze file."""

    contract: str
    rows: list[dict[str, Any]] = field(default_factory=list)  # validated, typed records
    rejected: list[RejectedRecord] = field(default_factory=list)
    file_error: str | None = None  # wrong columns, not parseable, wrong location ...

    @property
    def total(self) -> int:
        return len(self.rows) + len(self.rejected)

    @property
    def bad_share(self) -> float:
        return len(self.rejected) / self.total if self.total else 0.0

    @property
    def decision(self) -> str:
        """`failed` (file-level), `quarantined` (too many bad rows) or `loaded`."""
        if self.file_error is not None:
            return "failed"
        if self.bad_share > MAX_BAD_SHARE:
            return "quarantined"
        return "loaded"


def describe(error: ValidationError) -> str:
    """One line per problem, e.g. `latitude: Input should be less than or equal to 6.5`."""
    parts = []
    for err in error.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "record"
        parts.append(f"{loc}: {err['msg']}")
    return "; ".join(parts)
