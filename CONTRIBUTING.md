# Contributing

Thanks for contributing. Keep changes focused, typed, and covered by tests.

## Development setup

Use Python 3.14.2 or newer and install the test and development tools:

```shell
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements_dev.txt -r requirements_test.txt
pre-commit install
```

Run the configured checks before opening a pull request:

```shell
pre-commit run --all-files
pytest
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

## Pull requests

Describe the behavior change and relevant device models. Never include
credentials, access tokens, or private account data.

## Publishing releases

Choose one label before merging a pull request into `main`.

| Label | Example from 0.2.0 |
| --- | --- |
| `bugfix` | 0.2.1 |
| `feature` | 0.3.0 |
| `breaking-change` | 1.0.0 |
| `documentation` or no release label | No version change |

Use a descriptive PR title suitable for public release notes. Conflicting
release labels stop publication. Correct the labels and rerun the failed job.
Keep version numbers unchanged in feature PRs.

After validation, the release job checks merged PRs since the last version
tag. If merges overlap, the newest validated main commit includes pending
changes using the largest requested bump. Direct pushes carry no release
label. The workflow updates the manifest, project metadata, Sphinx version
and changelog, then pushes the version commit and tag atomically. It publishes
a GitHub release with `bosch_dry.zip`, including the license and notice.

The release job requires the repository's Actions token to be able to push to
`main` and create version tags. No personal token is required. If the upload
fails after the push, rerun the original failed job to publish the existing
tag. Check for an incomplete GitHub draft before retrying an interrupted upload.
