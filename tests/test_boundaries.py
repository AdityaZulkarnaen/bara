"""Boundary loader on a tiny synthetic dataset (the real files are 15 MB and 159 MB)."""

import json
from pathlib import Path

import psycopg
import pytest

from bara.ingest import boundaries

pytestmark = pytest.mark.integration


def square(x0: float, y0: float, size: float) -> dict[str, object]:
    ring = [[x0, y0], [x0 + size, y0], [x0 + size, y0 + size], [x0, y0 + size], [x0, y0]]
    return {"type": "Polygon", "coordinates": [ring]}


def feature(
    shape_id: str, name: str, geometry: dict[str, object], iso: str = ""
) -> dict[str, object]:
    props = {"shapeName": name, "shapeISO": iso, "shapeID": shape_id}
    return {"type": "Feature", "properties": props, "geometry": geometry}


def write_layer(
    root: Path, level: str, version: str, count: int, features: list[dict[str, object]]
) -> None:
    folder = root / level
    folder.mkdir(parents=True)
    meta = {"boundaryID": version, "boundaryLicense": "test", "admUnitCount": count}
    (folder / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    doc = {"type": "FeatureCollection", "features": features}
    (folder / f"geoBoundaries-IDN-{level}.geojson").write_text(json.dumps(doc), encoding="utf-8")


@pytest.fixture
def dataset(tmp_path: Path) -> Path:
    write_layer(
        tmp_path,
        "ADM1",
        "TEST-ADM1-1",
        2,
        [
            feature("P1", "Riau", square(100, 0, 2), "ID-RI"),
            feature("P2", "Jambi", square(102, 0, 2), "ID-JA"),
        ],
    )
    bowtie = {
        "type": "Polygon",
        "coordinates": [[[102.2, 0.2], [102.8, 0.8], [102.8, 0.2], [102.2, 0.8], [102.2, 0.2]]],
    }
    write_layer(
        tmp_path,
        "ADM2",
        "TEST-ADM2-1",
        3,
        [
            feature("R1", "Pelalawan", square(100.5, 0.5, 0.5)),
            feature("R2", "Muaro Jambi", bowtie),  # self-intersecting: needs ST_MakeValid
            feature("R3", "Offshore", square(104.1, 0.5, 0.2)),  # outside every province polygon
        ],
    )
    return tmp_path


def test_loads_assigns_provinces_and_is_idempotent(
    dataset: Path, db_conn: psycopg.Connection[tuple[object, ...]]
) -> None:
    adm1 = boundaries.Layer.read(dataset, "ADM1")
    adm2 = boundaries.Layer.read(dataset, "ADM2")
    assert boundaries.load(db_conn, adm1, adm2) is True
    rows = db_conn.execute(
        "select shape_id, province_shape_id, ST_IsValid(geom), GeometryType(geom)"
        " from ref.regency order by shape_id"
    ).fetchall()
    assert rows == [
        ("R1", "P1", True, "MULTIPOLYGON"),
        ("R2", "P2", True, "MULTIPOLYGON"),
        ("R3", "P2", True, "MULTIPOLYGON"),  # nearest province
    ]
    assert boundaries.load(db_conn, adm1, adm2) is False


def test_count_mismatch_fails_the_contract(
    dataset: Path, db_conn: psycopg.Connection[tuple[object, ...]]
) -> None:
    meta_path = dataset / "ADM1" / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["admUnitCount"] = 3
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(boundaries.BoundaryContractError, match="2 provinces, metadata says 3"):
        boundaries.load(
            db_conn, boundaries.Layer.read(dataset, "ADM1"), boundaries.Layer.read(dataset, "ADM2")
        )
