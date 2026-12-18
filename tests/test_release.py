"""Test release policy and the Git transaction without contacting GitHub."""

import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts import release


@pytest.mark.parametrize(
    "label,expected",
    [
        ("bugfix", "0.2.10"),
        ("feature", "0.3.0"),
        ("breaking-change", "1.0.0"),
        ("documentation", None),
        ("dependencies", None),
    ],
)
def test_version(label, expected):
    """Check version bumps and labels that leave the release unchanged."""
    assert release.next_version("0.2.9", [label]) == expected


def test_conflicting_labels():
    """Reject ambiguous release requests before changing any files."""
    with pytest.raises(ValueError):
        release.next_version("0.2.0", ["feature", "bugfix"])


@pytest.mark.parametrize("filename", ["LICENSE", "NOTICE"])
def test_installed_notices_match_repository(filename):
    """HACS and manual copies only include the integration directory."""
    original = Path(filename).read_bytes()
    assert original.strip()
    assert (release.MANIFEST.parent / filename).read_bytes() == original


def test_release_retry(tmp_path, monkeypatch):
    """Skip documentation merges and retry a failed feature upload only once."""
    git = release.git
    remote = tmp_path / "remote.git"
    monkeypatch.chdir(tmp_path)
    git("init", "--bare", str(remote))
    git("init", "-b", "main", "source")
    monkeypatch.chdir(tmp_path / "source")
    git("remote", "add", "origin", str(remote))
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.org")
    release.MANIFEST.parent.mkdir(parents=True)
    release.MANIFEST.write_text('{"version":"0.2.0"}')
    release.CHANGELOG.write_text("# Changelog\n\n## 0.2.0\n")
    for path, key in release.VERSIONS.items():
        path.parent.mkdir(exist_ok=True)
        path.write_text(f'{key} = "0.2.0"\n')
    for file in ("LICENSE", "NOTICE"):
        Path(file).write_text(file)
        (release.MANIFEST.parent / file).write_text(file)
    git("add", ".")
    git("commit", "-m", "Base")
    git("tag", "v0.2.0")
    git("commit", "--allow-empty", "-m", "Setup automation")
    setup = git("rev-parse", "HEAD")

    git("push", "origin", "main", "--tags")
    monkeypatch.setenv("GITHUB_SHA", setup)
    monkeypatch.setenv("GITHUB_REPOSITORY", "test/demo")
    real = release.run
    uploads = []
    latest = "v0.2.0"

    def fake(*args):
        """Run real Git commands and simulate a failed first GitHub upload."""
        nonlocal latest
        if args[0] == "git":
            return real(*args)
        if args[1] == "api":
            commit = args[2].split("/")[-2]
            label = "documentation" if commit == setup else "feature"
            return json.dumps(
                [
                    {
                        "merged_at": "today",
                        "base": {"ref": "main"},
                        "merge_commit_sha": commit,
                        "number": 4 if commit == setup else 5,
                        "title": "New cards",
                        "labels": [{"name": label}],
                    }
                ]
            )
        if args[2] == "view":
            return latest
        assert args[2:4] == ("create", "v0.3.0")
        with ZipFile(args[-1]) as archive:
            assert (
                json.loads(archive.read("bosch_dry/manifest.json"))["version"]
                == "0.3.0"
            )
            for filename in ("LICENSE", "NOTICE"):
                member = f"bosch_dry/{filename}"
                assert archive.namelist().count(member) == 1
                assert archive.read(member) == Path(filename).read_bytes()
        uploads.append(Path(args[-2]).read_text())
        if len(uploads) == 1:
            raise ConnectionError
        latest = args[3]

    monkeypatch.setattr(release, "run", fake)
    release.main()
    assert git("rev-parse", "HEAD") == setup
    assert not uploads

    git("commit", "--allow-empty", "-m", "New cards")
    sha = git("rev-parse", "HEAD")
    git("push", "origin", "main")
    monkeypatch.setenv("GITHUB_SHA", sha)
    with pytest.raises(ConnectionError):
        release.main()
    assert git("rev-parse", "origin/main") == git("rev-parse", "v0.3.0")
    for path, key in release.VERSIONS.items():
        assert path.read_text().strip() == f'{key} = "0.3.0"'
    git("checkout", "--detach", sha)
    release.main()
    release.main()
    assert uploads == ["- New cards (#5)\n"] * 2
    assert git("tag").splitlines() == ["v0.2.0", "v0.3.0"]
