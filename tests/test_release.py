"""Check the version and license files shipped with a Bosch Dry release."""

import json
import subprocess
import tomllib
from itertools import combinations
from pathlib import Path

import pytest
import yaml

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


def test_release_labels() -> None:
    """Only release labels bump versions, and all conflicting pairs must block publication."""
    config = yaml.safe_load((ROOT / ".github/release-drafter.yml").read_text())
    rules = config["categories"]
    increments = {
        rule["when"]["label"]: rule["semver-increment"]
        for rule in rules
        if rule.get("type") == "version-resolver"
    }
    assert increments == {
        "breaking-change": "major",
        "feature": "minor",
        "bugfix": "patch",
    }
    include = next(rule for rule in rules if rule.get("type") == "pre-include")
    assert set(include["when"]["labels"]) == increments.keys()
    conflicts = next(
        rule for rule in rules if rule.get("title") == "Conflicting release labels"
    )
    labels = [*increments, "documentation"]
    assert {
        frozenset(rule["labels"])
        for rule in conflicts["when"]
        if rule["labels-mode"] == "all"
    } == {frozenset(pair) for pair in combinations(labels, 2)}


def test_release_retry(tmp_path: Path) -> None:
    """Resume an interrupted draft upload and leave an already published tag untouched."""
    workflow = yaml.safe_load((ROOT / ".github/workflows/validate.yml").read_text())
    steps = workflow["jobs"]["release"]["steps"]
    target = next(step["run"] for step in steps if step.get("id") == "target")
    publish = next(step["run"] for step in steps if "TAG" in step.get("env", {}))
    # Keep git local and replace the GitHub CLI with a recording test double.
    setup = r"""
    git init -q -b main
    git config user.name Test
    git config user.email test@example.org
    git remote add origin .
    mkdir -p custom_components/bosch_dry
    echo '{"version":"1.0.0"}' > custom_components/bosch_dry/manifest.json
    git add custom_components
    git commit -qm base
    git tag v1.0.0
    git commit --allow-empty -qm feature
    GITHUB_SHA=$(git rev-parse HEAD)
    echo '## 1.1.0 (2026-01-01)' > CHANGELOG.md
    echo 'New feature' >> CHANGELOG.md
    git add CHANGELOG.md
    git commit -qm 'Release v1.1.0'
    git tag v1.1.0
    git checkout -q --detach "$GITHUB_SHA"
    gh() { echo v1.0.0; }
    """
    env = {
        "RUNNER_TEMP": str(tmp_path),
        "GITHUB_OUTPUT": str(tmp_path / "output"),
        "HOME": str(tmp_path),
    }
    subprocess.run(["bash", "-ec", setup + target], cwd=tmp_path, env=env, check=True)
    retry = (tmp_path / "output").read_text().strip()
    assert retry == "retry=v1.1.0"
    stub = r"""
    gh() {
        echo "$2" >> calls
        case "$2" in
            view) echo "$DRAFT" ;;
            upload) test -s "$RUNNER_TEMP/bosch_dry.zip" && test "$FAIL" = no ;;
            edit) echo "$*" > published ;;
            *) exit 99 ;;
        esac
    }
    """
    for draft, fail in [("true", "yes"), ("true", "no"), ("false", "no")]:
        result = subprocess.run(
            ["bash", "-ec", stub + publish],
            cwd=tmp_path,
            env={
                **env,
                "TAG": retry.removeprefix("retry="),
                "DRAFT": draft,
                "FAIL": fail,
            },
        )
        assert result.returncode == int(fail == "yes")
    assert (tmp_path / "calls").read_text().splitlines() == [
        "view",
        "upload",
        "view",
        "upload",
        "edit",
        "view",
    ]
    assert "release edit v1.1.0 --draft=false" in (tmp_path / "published").read_text()
    assert (tmp_path / "notes.md").read_text().strip() == "New feature"
