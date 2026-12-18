"""Check the version and license files shipped with a Bosch Dry release."""

import json
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
INTEGRATION = ROOT / "custom_components/bosch_dry"


@pytest.mark.parametrize("filename", ["LICENSE", "NOTICE"])
def test_installed_notices_match_repository(filename: str) -> None:
    """HACS and manual copies only include the integration directory."""
    original = (ROOT / filename).read_bytes()
    assert original.strip()
    assert (INTEGRATION / filename).read_bytes() == original


def test_release_versions_agree() -> None:
    """Catch version drift before the release job touches the repository."""
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    assert json.loads((INTEGRATION / "manifest.json").read_text())["version"] == version
    assert f'release = "{version}"' in (ROOT / "docs/conf.py").read_text().splitlines()
    changelog = (ROOT / "CHANGELOG.md").read_text()
    assert changelog.splitlines()[2].startswith(f"## {version} (")
