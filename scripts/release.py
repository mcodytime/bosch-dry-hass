"""Publish validated main commits using merged PR labels and the GitHub CLI."""

import json
import os
import re
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

MANIFEST = Path("custom_components/bosch_dry/manifest.json")
CHANGELOG = Path("CHANGELOG.md")
VERSIONS = {Path("pyproject.toml"): "version", Path("docs/conf.py"): "release"}
LABELS = ("breaking-change", "feature", "bugfix", "documentation")


def run(*args):
    """Keep external data out of shell commands."""
    return subprocess.check_output(args, text=True).strip()


def git(*args):
    """Run Git in the current checkout and return its trimmed output."""
    return run("git", *args)


def next_version(version, labels):
    """Apply the PR label to the version or return None for a skipped release."""
    selected = set(labels).intersection(LABELS)
    if len(selected) > 1:
        raise ValueError("Choose only one release label")
    if not selected or "documentation" in selected:
        return None
    parts = list(map(int, version.split(".")))
    index = LABELS.index(selected.pop())
    parts[index] += 1
    parts[index + 1 :] = [0] * (2 - index)
    return ".".join(map(str, parts))


def merged_changes(base, repo):
    """Include earlier merges if another push overtook a validation run."""
    changes = {}
    for sha in git("rev-list", "--first-parent", f"{base}..HEAD").splitlines():
        pulls = json.loads(run("gh", "api", f"repos/{repo}/commits/{sha}/pulls"))
        for pr in pulls:
            if not (
                pr["merged_at"]
                and pr["base"]["ref"] == "main"
                and pr["merge_commit_sha"] == sha
            ):
                continue
            labels = [label["name"] for label in pr["labels"]]
            version = next_version(base[1:], labels)
            if version:
                title = " ".join(pr["title"].split())
                changes[pr["number"]] = (version, title)
    return changes


def prepare(version, changes):
    """Update all version declarations together and prepend the release notes."""
    new = max(
        (v for v, _ in changes.values()), key=lambda v: tuple(map(int, v.split(".")))
    )
    updates = {}
    for path, key in VERSIONS.items():
        text = path.read_text()
        old = f'{key} = "{version}"'
        if text.splitlines().count(old) != 1:
            raise ValueError(f"Version mismatch in {path}")
        updates[path] = text.replace(old, f'{key} = "{new}"', 1)
    manifest = json.loads(MANIFEST.read_text())
    manifest["version"] = new
    updates[MANIFEST] = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    notes = "\n".join(
        f"- {title} (#{number})" for number, (_, title) in changes.items()
    )
    header, rest = CHANGELOG.read_text().split("\n", 1)
    date = datetime.now(UTC).date()
    updates[CHANGELOG] = f"{header}\n\n## {new} ({date})\n\n{notes}\n{rest}"
    for path, content in updates.items():
        path.write_text(content)
    return f"v{new}"


def package(tag, path):
    """Build the same installation layout as v0.2.0 from tracked files only."""
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        files = git("ls-tree", "-r", "--name-only", tag, "--", str(MANIFEST.parent))
        for filename in files.splitlines():
            data = subprocess.check_output(["git", "show", f"{tag}:{filename}"])
            archive.writestr(filename.removeprefix("custom_components/"), data)


def publish(tag):
    """Resume a failed upload from the exact tag without incrementing again."""
    changelog = git("show", f"{tag}:CHANGELOG.md")
    section = changelog.split("\n## ", 2)[1]
    heading, notes = section.split("\n", 1)
    if not heading.startswith(tag[1:] + " ("):
        raise ValueError("Changelog does not match tag")
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / "bosch_dry.zip"
        package(tag, archive)
        body = Path(folder) / "notes.md"
        body.write_text(notes.strip() + "\n")
        run(
            "gh",
            "release",
            "create",
            tag,
            "--verify-tag",
            "--title",
            f"Bosch Dry {tag}",
            "--notes-file",
            str(body),
            str(archive),
        )


def main():
    """Publish validated changes or resume an interrupted release upload."""
    sha = os.environ["GITHUB_SHA"]
    if git("rev-parse", "HEAD") != sha:
        raise ValueError("Checkout does not match validated commit")
    version = json.loads(MANIFEST.read_text())["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a stable semantic version")
    base = f"v{version}"
    git("merge-base", "--is-ancestor", base, sha)
    latest = run("gh", "release", "view", "--json", "tagName", "--jq", ".tagName")
    head = git("ls-remote", "origin", "refs/heads/main").split()[0]
    if head != sha:
        # A retry checks out the original validated SHA, even after an atomic push.
        commits = git("rev-list", "--first-parent", "--reverse", f"{sha}..origin/main")
        if latest == base and commits:
            first = commits.splitlines()[0]
            subject = git("show", "-s", "--format=%s", first)
            match = re.fullmatch(r"Release (v[0-9]+\.[0-9]+\.[0-9]+)", subject)
            if (
                match
                and git("show", "-s", "--format=%P", first) == sha
                and git("rev-parse", match[1]) == first
            ):
                publish(match[1])
        print("Main has advanced. No new version needed.")
        return
    if latest != base:
        raise ValueError("Resolve the unpublished tag before creating a new release")
    changes = merged_changes(base, os.environ["GITHUB_REPOSITORY"])
    if not changes:
        print("No merged PR with a release label.")
        return
    tag = prepare(version, changes)
    git("add", str(MANIFEST), str(CHANGELOG), *map(str, VERSIONS))
    git("commit", "-m", f"Release {tag}")
    git("tag", tag)
    git("push", "--atomic", "origin", "HEAD:refs/heads/main", f"refs/tags/{tag}")
    publish(tag)


if __name__ == "__main__":
    main()
