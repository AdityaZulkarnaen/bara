"""Bronze landing zone: raw response bytes plus a sidecar `.meta.json`.

Layout (see ADR 0007):

    {bronze_dir}/{source}/{yyyy}/{mm}/{dd}/{run_id}/{part}.{ext}
    {bronze_dir}/{source}/{yyyy}/{mm}/{dd}/{run_id}/{part}.{ext}.meta.json

The date is the UTC fetch date. `part` names one request inside a run, e.g. the FIRMS product
and day (`VIIRS_NOAA20_NRT_2026-12-16`) or the BMKG village code (`62.71.01.1001`).

Files are created with exclusive mode: bronze is immutable and an existing file is never
overwritten.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SAFE_PART = re.compile(r"^[A-Za-z0-9._-]+$")


def new_run_id(now: datetime | None = None) -> str:
    """Sortable, unique run id, e.g. `20261217T120000Z-1a2b3c4d`."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    return f"{now:%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}"


def sha256_hex(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


@dataclass(frozen=True)
class BronzeMeta:
    """Load metadata stored next to every bronze file."""

    source: str
    source_product: str
    run_id: str
    request_url: str  # already redacted
    fetched_at: datetime
    http_status: int
    content_type: str | None
    file_sha256: str
    bytes: int
    row_count: int | None
    window_start: datetime | None = None
    window_end: datetime | None = None

    def to_json(self) -> dict[str, Any]:
        def ts(value: datetime | None) -> str | None:
            return value.astimezone(UTC).isoformat() if value else None

        return {
            "_source": self.source,
            "_source_product": self.source_product,
            "_run_id": self.run_id,
            "_request_url": self.request_url,
            "_fetched_at": ts(self.fetched_at),
            "_file_sha256": self.file_sha256,
            "http_status": self.http_status,
            "content_type": self.content_type,
            "bytes": self.bytes,
            "row_count": self.row_count,
            "window_start": ts(self.window_start),
            "window_end": ts(self.window_end),
        }


@dataclass(frozen=True)
class BronzeFile:
    path: Path
    meta_path: Path
    meta: BronzeMeta


class BronzeWriter:
    """Writes immutable raw files under `root`."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def path_for(self, source: str, run_id: str, part: str, ext: str, fetched_at: datetime) -> Path:
        for name, value in (("source", source), ("run_id", run_id), ("part", part), ("ext", ext)):
            if not _SAFE_PART.match(value):
                raise ValueError(f"unsafe {name} for a bronze path: {value!r}")
        day = fetched_at.astimezone(UTC)
        return (
            self.root / source / f"{day:%Y}" / f"{day:%m}" / f"{day:%d}" / run_id / f"{part}.{ext}"
        )

    def write(
        self,
        *,
        content: bytes,
        source: str,
        source_product: str,
        run_id: str,
        part: str,
        ext: str,
        request_url: str,
        fetched_at: datetime,
        http_status: int,
        content_type: str | None,
        row_count: int | None,
        window_start: datetime | None = None,
        window_end: datetime | None = None,
    ) -> BronzeFile:
        if fetched_at.tzinfo is None:
            raise ValueError("fetched_at must be timezone-aware (UTC)")
        path = self.path_for(source, run_id, part, ext, fetched_at)
        meta = BronzeMeta(
            source=source,
            source_product=source_product,
            run_id=run_id,
            request_url=request_url,
            fetched_at=fetched_at,
            http_status=http_status,
            content_type=content_type,
            file_sha256=sha256_hex(content),
            bytes=len(content),
            row_count=row_count,
            window_start=window_start,
            window_end=window_end,
        )
        meta_path = path.with_name(path.name + ".meta.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as fh:  # "x": fail if it exists — never overwrite bronze
            fh.write(content)
        with meta_path.open("x", encoding="utf-8") as fh:
            json.dump(meta.to_json(), fh, indent=2)
            fh.write("\n")
        return BronzeFile(path=path, meta_path=meta_path, meta=meta)
