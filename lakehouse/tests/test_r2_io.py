from pathlib import Path

import pytest
from lakehouse import r2
from lakehouse import warehouse as wh
from lakehouse.r2_io import Object
from lakehouse.tests.test_warehouse import bronze
from pydantic import SecretStr


def test_remote_reopen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = r2.Settings(
        endpoint="https://" + "a" * 32 + ".r2.cloudflarestorage.com",
        bucket="offline-fixture",
        access_key_id=SecretStr("fixture"),
        secret_access_key=SecretStr("fixture"),
    )
    monkeypatch.setattr(wh, "R2_ROOT", tmp_path / "remote")
    monkeypatch.setattr(r2, "Settings", lambda: settings)
    monkeypatch.setattr(r2, "budget", lambda endpoint: {"blocked": False})
    files: dict[str, bytes] = {}
    reads = []

    def put(self: r2.R2, key: str, data: bytes) -> None:
        assert key not in files
        files[key] = data

    def get(self: r2.R2, key: str) -> bytes:
        reads.append(key)
        return files[key]

    monkeypatch.setattr(r2.R2, "put", put)
    monkeypatch.setattr(r2.R2, "get", get)
    source = bronze(tmp_path, "MODIS_SP_2015-01-01")
    with wh.warehouse(r2=True) as table:
        assert wh.append(table, [source]) == 15
        assert table.metadata_location.startswith("s3://offline-fixture/warehouse/")
    assert any(k.endswith(".parquet") for k in files)
    count = len(files)
    reads.clear()
    with wh.warehouse(r2=True) as table:
        assert wh.append(table, [source]) == 0
        with wh.query(table) as db:
            assert db.execute("select sum(detections) from cell_day").fetchone() == (15,)
    assert any(k.endswith(".parquet") for k in reads)
    assert len(files) == count
    client = r2.R2(settings)
    with pytest.raises(ValueError):
        Object("s3://other/warehouse/foo", client)
    with (
        pytest.raises(RuntimeError),
        Object("s3://offline-fixture/warehouse/bad", client).create() as stream,
    ):
        stream.write(b"unfinished")
        raise RuntimeError
    assert len(files) == count
