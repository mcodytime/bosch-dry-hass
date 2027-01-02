# Contributing

Thanks for contributing. Keep changes focused, typed, and covered by tests.

## Development setup

Use Python 3.14.2 or newer and install the test and development tools:

```shell
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements_dev.txt -r requirements_test.txt
pre-commit install
python -m venv .venv-release-tests
.venv-release-tests/bin/python -m pip install -r requirements_release_tests.txt
```

Optionally run `make graph` to explore the [local Graphify code graph](docs/development.md#explore-the-code-with-graphify).

Run the configured checks before opening a pull request:

```shell
pre-commit run --all-files
pytest
.venv-release-tests/bin/python -m pytest release_tests
```

GitHub Actions runs pre-commit, pytest, Hassfest, and HACS validation on pushes
and pull requests.

## Code conventions

- Write a nonempty English docstring for each Python module, class, function
  and method, including tests, private helpers and nested callbacks. Ruff checks
  public definitions for missing docstrings and flags empty docstrings.
- Add type hints to functions and public interfaces.
- Keep functions focused and prefer standard library features.
- Format and lint with Ruff, and keep mypy clean.
- Put translated user-facing text in `translations/`.
- Add or update tests when behavior changes.

## UI spacing

Use a golden-ratio scale for gaps, padding and margins in project interfaces.
Start from 16 CSS pixels and round each step of `16 × φⁿ` independently
(φ ≈ 1.618). Common values are 2, 4, 6, 10, 16, 26 and 42 px.
Reuse the `--dry-space-*` variables in dashboard cards and their editor.
Use smaller steps for closely related elements and larger steps between
sections. Preserve accessible touch targets, focus indicators and dial
geometry. Check both narrow mobile layouts and desktop widths.

## Pull requests

Describe the behavior change and relevant device models. Never include
credentials, access tokens, or private account data.

## Publishing releases

Choose one label before merging a pull request into `main`.

| Label | Example from 0.3.0 |
| --- | --- |
| `bugfix` | 0.3.1 |
| `feature` | 0.4.0 |
| `breaking-change` | 1.0.0 |
| `documentation` or no release label | No version change |

Use a descriptive PR title suitable for public release notes. Conflicting
release labels stop publication. Correct the labels and rerun the failed job.
Keep version numbers unchanged in feature PRs.

After validation, [Release Drafter](https://github.com/release-drafter/release-drafter)
runs in dry-run mode. The rules in `.github/release-drafter.yml` select merged
PRs since the last published tag. The highest applicable version bump wins.
Direct commits and documentation-only PRs do not trigger a release.

[Bump My Version](https://github.com/callowayproject/bump-my-version) updates
the project version in `pyproject.toml` and the configured manifest and Sphinx
files. To preview a minor bump in a clean checkout, install
`requirements_release.txt` in a virtual environment and run
`bump-my-version bump minor --dry-run --verbose`.

The workflow prepends the release notes to `CHANGELOG.md` and pushes the
version commit and tag atomically. GitHub CLI publishes the draft only after
uploading `bosch_dry.zip`, built with Git Archive from the tag. The archive
includes the integration directory, license and notice.

The Actions token needs permission to push to `main` and create version tags
and releases. If the upload fails after the push, rerun the original failed
job. It reuses the existing tag and replaces any incomplete archive in the
draft. A published version is left unchanged.
