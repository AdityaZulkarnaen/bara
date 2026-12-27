"""Single-writer local Iceberg catalog. Read existing immutable Bara bronze files."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import h3.api.basic_int as h3
import pyarrow as pa
from filelock import FileLock
from pyiceberg.catalog.sql import SqlCatalog
from pyiceberg.exceptions import NoSuchTableError
from pyiceberg.io.pyarrow import schema_to_pyarrow
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.table import Table
from pyiceberg.transforms import MonthTransform
from pyiceberg.types import (
    DoubleType,
    IntegerType,
    LongType,
    NestedField,
    StringType,
    TimestamptzType,
)

from bara.contracts.firms import validate_archive, validate_file
from bara.ingest.storage import sha256_hex

DEFAULT_ROOT = Path("data/lakehouse")
R2_ROOT = Path(__file__).resolve().parents[1] / "data" / "lakehouse-r2"
TABLE = "silver.firms_observations"
SCHEMA = Schema(
    NestedField(1, "acquired_at", TimestamptzType(), required=True),
    NestedField(2, "fetched_at", TimestamptzType(), required=True),
    NestedField(3, "source_product", StringType(), required=True),
    NestedField(4, "file_sha256", StringType(), required=True),
    NestedField(5, "row_number", LongType(), required=True),
    NestedField(6, "latitude", DoubleType(), required=True),
    NestedField(7, "longitude", DoubleType(), required=True),
    NestedField(8, "cell", LongType(), required=True),
    NestedField(9, "satellite", StringType(), required=True),
    NestedField(10, "instrument", StringType(), required=True),
    NestedField(11, "version", StringType(), required=True),
    NestedField(12, "frp_mw", DoubleType(), required=True),
    NestedField(13, "confidence_raw", StringType(), required=True),
    NestedField(14, "daynight", StringType(), required=True),
    NestedField(15, "brightness_k", DoubleType(), required=True),
    NestedField(16, "brightness_2_k", DoubleType(), required=True),
    NestedField(17, "scan", DoubleType(), required=True),
    NestedField(18, "track", DoubleType(), required=True),
    NestedField(19, "source_type", IntegerType(), required=False),
)
COLUMNS = schema_to_pyarrow(SCHEMA, include_field_ids=False)
MONTH = PartitionSpec(
    PartitionField(source_id=1, field_id=1000, transform=MonthTransform(), name="acquired_month")
)


@contextmanager
def warehouse(root: Path = DEFAULT_ROOT, *, r2: bool = False) -> Iterator[Table]:
    options = {}
    if r2:
        from lakehouse.r2 import Settings, budget

        settings = Settings()
        settings.check()
        if budget(settings.endpoint)["blocked"]:
            raise RuntimeError("R2 budget exhausted")
        root = R2_ROOT / settings.bucket
        options["py-io-impl"] = "lakehouse.r2_io.BudgetFileIO"
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(root / "writer.lock", timeout=1):
        # PyArrowFileIO concatenates netloc and path. Keep the Windows drive before the slash.
        catalog = SqlCatalog(
            "bara",
            uri=f"sqlite:///{root.as_posix()}/catalog.sqlite",
            warehouse=f"s3://{settings.bucket}/warehouse"
            if r2
            else f"file://{root.as_posix()}/warehouse",
            **options,
        )
        try:
            catalog.create_namespace_if_not_exists("silver")
            try:
                table = catalog.load_table(TABLE)
            except NoSuchTableError:
                table = catalog.create_table(
                    TABLE, schema=SCHEMA, partition_spec=MONTH, properties={"format-version": "2"}
                )
            yield table
        finally:
            catalog.engine.dispose()


def utc(value: str) -> datetime:
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError("expected an explicit UTC offset")
    return instant.astimezone(UTC)


def observations(path: Path, content: bytes, meta: dict[str, Any]) -> Iterator[dict[str, Any]]:
    product = meta["_source_product"]
    fetched = utc(meta["_fetched_at"])
    start, end = utc(meta["window_start"]), utc(meta["window_end"])
    validate = validate_archive if product.endswith("_SP") else validate_file
    result = validate(content, product, fetched)
    if result.file_error or result.rejected:
        raise ValueError(f"{path.name}: {result.file_error or result.rejected[0].reason}")
    if meta["row_count"] != len(result.rows) or start >= end:
        raise ValueError(f"{path.name}: inconsistent row count or window")
    for row in result.rows:
        hhmm = row["acq_time"].zfill(4)
        acquired = datetime.combine(row["acq_date"], datetime.min.time(), tzinfo=UTC).replace(
            hour=int(hhmm[:2]), minute=int(hhmm[2:])
        )
        if not start <= acquired < end:
            raise ValueError(f"{path.name}: acquisition outside requested window")
        yield {
            **row,
            "acquired_at": acquired,
            "fetched_at": fetched,
            "source_product": product,
            "file_sha256": meta["_file_sha256"],
            "cell": h3.latlng_to_cell(row["latitude"], row["longitude"], 7),
            "frp_mw": row["frp"],
            "confidence_raw": str(row["confidence"]),
            "source_type": row.get("type"),
            "brightness_k": row.get("bright_ti4", row.get("brightness")),
            "brightness_2_k": row.get("bright_ti5", row.get("bright_t31")),
        }


def append(table: Table, paths: Iterable[Path]) -> int:
    """Validate one bounded batch before commit. Store dedup keys in the same snapshot."""
    seen: set[str] = set()
    for snapshot in table.snapshots():
        if snapshot.summary:
            seen.update(json.loads(snapshot.summary.get("bara.files", "[]")))
    # Convert each window before parsing the next. A busy month can contain hundreds
    # of thousands of rows, and retaining all Python dictionaries dominates memory.
    batches: list[pa.Table] = []
    pending: set[str] = set()
    inputs = [(path, json.loads(Path(f"{path}.meta.json").read_bytes())) for path in paths]
    for path, meta in sorted(inputs, key=lambda item: utc(item[1]["_fetched_at"])):
        content = path.read_bytes()
        digest = sha256_hex(content)
        if (
            meta["_source"] != "firms"
            or meta["http_status"] != 200
            or digest != meta["_file_sha256"]
            or len(content) != meta["bytes"]
        ):
            raise ValueError(f"{path.name}: invalid source, status or checksum")
        key = f"{meta['_source_product']}:{digest}"
        if key in seen or key in pending:
            continue
        rows = list(observations(path, content, meta))
        if rows:
            batches.append(pa.Table.from_pylist(rows, schema=COLUMNS))
        del rows
        pending.add(key)
    if batches:
        batch = pa.concat_tables(batches)
        table.append(
            batch,
            snapshot_properties={"bara.files": json.dumps(sorted(pending))},
        )
        return len(batch)
    return 0


@contextmanager
def query(table: Table, as_of: datetime | None = None) -> Iterator[duckdb.DuckDBPyConnection]:
    """Pin the selected Iceberg snapshot and stream its Arrow batches into DuckDB."""
    snapshot = table.current_snapshot()
    if as_of is not None:
        if as_of.tzinfo is None:
            raise ValueError("expected an explicit UTC offset")
        snapshot = table.snapshot_as_of_timestamp(int(as_of.timestamp() * 1000))
    if snapshot is None:
        raise ValueError("no snapshot at the requested time")
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        db.execute("SET TimeZone = 'UTC'")
        db.register(
            "observations", table.scan(snapshot_id=snapshot.snapshot_id).to_arrow_batch_reader()
        )
        db.execute(Path(__file__).with_name("models.sql").read_text(encoding="utf-8"))
        yield db
