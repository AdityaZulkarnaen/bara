"""Load geoBoundaries provinces (ADM1) and regencies (ADM2) into PostGIS `ref` tables.

Input is what `make boundaries` downloads: `{dir}/{ADM1,ADM2}/geoBoundaries-IDN-*.geojson`
plus the API `metadata.json`. A version (geoBoundaries `boundaryID`) is loaded once; loading
the same version again is a no-op. A new version replaces both tables in one transaction.

The GeoJSON is handed to Postgres as one `jsonb` value and unpacked in SQL, so the 159 MB
regency file is never turned into Python objects.

Contract (docs/DATA_CONTRACTS.md): geometries valid after `ST_MakeValid`; province count equals
the dataset's `admUnitCount`; every regency gets a parent province. A failed check raises and
nothing is committed.
"""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import sql

from bara.config import get_settings
from bara.ingest.storage import sha256_hex

log = logging.getLogger(__name__)

Conn = psycopg.Connection[tuple[object, ...]]
DEFAULT_DIR = Path("data/reference/geoboundaries")

# Every geometry is made valid, reduced to polygon parts and stored as MultiPolygon, EPSG:4326.


class BoundaryContractError(RuntimeError):
    """The boundary files do not meet the contract; nothing was loaded."""


@dataclass(frozen=True)
class Layer:
    level: str
    path: Path
    source_version: str
    licence: str
    unit_count: int
    sha256: str

    @classmethod
    def read(cls, root: Path, level: str) -> Layer:
        folder = root / level
        meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
        path = folder / f"geoBoundaries-IDN-{level}.geojson"
        return cls(
            level=level,
            path=path,
            source_version=str(meta["boundaryID"]),
            licence=str(meta["boundaryLicense"]),
            unit_count=int(meta["admUnitCount"]),
            sha256=sha256_hex(path.read_bytes()),
        )


def _loaded(conn: Conn, layer: Layer) -> bool:
    row = conn.execute(
        "SELECT 1 FROM ref.boundary_version WHERE level = %s AND source_version = %s",
        (layer.level, layer.source_version),
    ).fetchone()
    return row is not None


def _stage(conn: Conn, table: str, layer: Layer) -> None:
    name = sql.Identifier(table)
    conn.execute(sql.SQL("CREATE TEMP TABLE {} (doc jsonb) ON COMMIT DROP").format(name))
    conn.execute(
        sql.SQL("INSERT INTO {} (doc) VALUES (%s::jsonb)").format(name),
        (layer.path.read_text(encoding="utf-8"),),
    )


def load(conn: Conn, adm1: Layer, adm2: Layer) -> bool:
    """Load both layers. Returns False if these versions are already loaded. No commit."""
    if _loaded(conn, adm1) and _loaded(conn, adm2):
        log.info("boundaries %s + %s already loaded", adm1.source_version, adm2.source_version)
        return False

    _stage(conn, "gb_adm1", adm1)
    _stage(conn, "gb_adm2", adm2)
    conn.execute("DELETE FROM ref.regency")
    conn.execute("DELETE FROM ref.province")
    conn.execute(
        """
        INSERT INTO ref.province (shape_id, name, iso_code, source_version, geom)
        SELECT f->'properties'->>'shapeID', f->'properties'->>'shapeName',
               NULLIF(f->'properties'->>'shapeISO', ''), %s,
               ST_Multi(ST_CollectionExtract(ST_MakeValid(
                   ST_SetSRID(ST_GeomFromGeoJSON(f->'geometry'), 4326)
               ), 3))
        FROM gb_adm1, jsonb_array_elements(doc->'features') AS f
        """,
        (adm1.source_version,),
    )
    # Parent province: the province containing a point inside the regency; if the two
    # datasets' coastlines disagree and no province contains it, the nearest province.
    conn.execute(
        """
        WITH r AS (
            SELECT f->'properties'->>'shapeID' AS shape_id,
                   f->'properties'->>'shapeName' AS name,
                   ST_Multi(ST_CollectionExtract(ST_MakeValid(
                       ST_SetSRID(ST_GeomFromGeoJSON(f->'geometry'), 4326)
                   ), 3)) AS geom
            FROM gb_adm2, jsonb_array_elements(doc->'features') AS f
        )
        INSERT INTO ref.regency (shape_id, name, province_shape_id, source_version, geom)
        SELECT r.shape_id, r.name, p.shape_id, %s, r.geom
        FROM r
        CROSS JOIN LATERAL (
            SELECT shape_id FROM ref.province p
            ORDER BY NOT ST_Intersects(p.geom, ST_PointOnSurface(r.geom)),
                     p.geom <-> ST_PointOnSurface(r.geom)
            LIMIT 1
        ) p
        """,
        (adm2.source_version,),
    )
    _check(conn, adm1, adm2)
    for layer in (adm1, adm2):
        conn.execute(
            "INSERT INTO ref.boundary_version"
            " (level, source_version, file_sha256, licence, unit_count)"
            " VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (layer.level, layer.source_version, layer.sha256, layer.licence, layer.unit_count),
        )
    return True


def _scalar(conn: Conn, sql: bytes) -> int:
    row = conn.execute(sql).fetchone()
    return int(str(row[0])) if row else 0


def _check(conn: Conn, adm1: Layer, adm2: Layer) -> None:
    provinces = _scalar(conn, b"SELECT count(*) FROM ref.province")
    regencies = _scalar(conn, b"SELECT count(*) FROM ref.regency")
    problems = []
    if provinces != adm1.unit_count:
        problems.append(f"{provinces} provinces, metadata says {adm1.unit_count}")
    if regencies != adm2.unit_count:
        problems.append(f"{regencies} regencies, metadata says {adm2.unit_count}")
    invalid = _scalar(
        conn,
        b"SELECT (SELECT count(*) FROM ref.province WHERE NOT ST_IsValid(geom) OR ST_IsEmpty(geom))"
        b" + (SELECT count(*) FROM ref.regency WHERE NOT ST_IsValid(geom) OR ST_IsEmpty(geom))",
    )
    if invalid:
        problems.append(f"{invalid} invalid or empty geometries after ST_MakeValid")
    if problems:
        raise BoundaryContractError("; ".join(problems))


def main(argv: Sequence[str] | None = None) -> int:
    from bara.db.connection import connect, migrate

    parser = argparse.ArgumentParser(description="Load geoBoundaries into PostGIS (ref schema).")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    adm1, adm2 = Layer.read(args.dir, "ADM1"), Layer.read(args.dir, "ADM2")
    with connect(get_settings()) as conn:
        migrate(conn)
        changed = load(conn, adm1, adm2)
        conn.commit()
        counts = conn.execute(
            "SELECT (SELECT count(*) FROM ref.province), (SELECT count(*) FROM ref.regency)"
        ).fetchone()
    state = "loaded" if changed else "already loaded"
    print(f"boundaries {state}: {counts}  (provinces, regencies)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
