"""Run the pipeline end to end on committed fixtures, so CI can `dbt build` against real data.

bronze (temp dir) → ops.load_log → contracts → raw.*, plus boundaries from a directory
prepared by `SIMPLIFIED=1 scripts/download_boundaries.sh <dir>`.

    uv run python scripts/ci_load_fixtures.py data/reference/geoboundaries-simplified
"""

from __future__ import annotations

import sys
import tempfile
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

from bara.db.connection import connect, migrate
from bara.ingest import boundaries, raw_loader
from bara.ingest.load_log import register
from bara.ingest.storage import BronzeWriter

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
FIRMS_DAY = date(2026, 12, 16)
FIRMS_FETCHED = datetime(2026, 12, 17, 3, 0, tzinfo=UTC)
BMKG_FETCHED = datetime(2026, 12, 17, 16, 45, tzinfo=UTC)


def main(boundaries_dir: str) -> int:
    with tempfile.TemporaryDirectory() as tmp, connect() as conn:
        migrate(conn)
        writer = BronzeWriter(Path(tmp))
        start = datetime.combine(FIRMS_DAY, time(0), tzinfo=UTC)
        for path in sorted((FIXTURES / "firms").glob("*_2026-12-16.csv")):
            product = path.stem.removesuffix("_2026-12-16")
            register(conn, writer.write(
                content=path.read_bytes(), source="firms", source_product=product,
                run_id="ci-fixtures", part=path.stem, ext="csv",
                request_url="fixture://" + path.name, fetched_at=FIRMS_FETCHED, http_status=200,
                content_type="text/plain", row_count=None,
                window_start=start, window_end=start + timedelta(days=1),
            ))  # fmt: skip
        for path in sorted((FIXTURES / "bmkg" / "seeded").glob("*.json")):
            register(conn, writer.write(
                content=path.read_bytes(), source="bmkg", source_product="prakiraan-cuaca",
                run_id="ci-fixtures", part=path.stem, ext="json",
                request_url="fixture://" + path.name, fetched_at=BMKG_FETCHED, http_status=200,
                content_type="application/json", row_count=None,
            ))  # fmt: skip
        results = raw_loader.load_pending(conn, ["firms", "bmkg"])

        root = Path(boundaries_dir)
        boundaries.load(
            conn, boundaries.Layer.read(root, "ADM1"), boundaries.Layer.read(root, "ADM2")
        )
        conn.commit()

    bad = [r for r in results if r.status != "loaded"]
    print(
        f"ci fixtures: {len(results)} files, {sum(r.loaded_rows for r in results)} rows, "
        f"{len(bad)} not loaded"
    )
    return 1 if bad or not results else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
