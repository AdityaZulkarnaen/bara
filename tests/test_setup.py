"""Phase 0 smoke tests: package, config and fixtures are in place."""

import json
import re
from pathlib import Path

import bara
from bara.config import Settings

ROOT = Path(__file__).parent.parent


def test_package_imports() -> None:
    assert bara.__version__


def test_secrets_are_not_shown_in_repr() -> None:
    settings = Settings(firms_map_key="abc123secret", postgres_password="pw-secret")  # type: ignore[arg-type]
    assert "abc123secret" not in repr(settings)
    assert "pw-secret" not in repr(settings)
    assert settings.firms_map_key.get_secret_value() == "abc123secret"


def test_env_example_has_placeholders_only() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    map_key = re.search(r"^FIRMS_MAP_KEY=(.*)$", text, re.MULTILINE)
    assert map_key is not None
    assert map_key.group(1) == "your-map-key-here"


def test_bmkg_fixtures_match_requested_village(fixtures_dir: Path) -> None:
    files = sorted((fixtures_dir / "bmkg").glob("bmkg_[0-9]*.json"))
    assert len(files) >= 3
    for path in files:
        adm4 = path.stem.removeprefix("bmkg_")
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["lokasi"]["adm4"] == adm4
        rows = [row for day in payload["data"][0]["cuaca"] for row in day]
        assert rows, f"{path.name} has no forecast rows"
        assert all("analysis_date" in row and "utc_datetime" in row for row in rows)
