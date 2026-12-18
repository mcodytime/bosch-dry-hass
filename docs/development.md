# Development and security

## Set up a local environment

Use Python 3.14.2 or newer. From the repository root:

```shell
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements_dev.txt -r requirements_test.txt -r requirements_docs.txt
pre-commit install
```

Run the same core checks used by the pipeline:

```shell
pre-commit run --all-files
pytest --strict-config --strict-markers
sphinx-build -b html -W --keep-going docs docs/_build/html
```

The generated site is in `docs/_build/html/`. The `sphinx.ext.autodoc`
reference reads current integration docstrings, so code documentation is
regenerated each time the site is built.

## Python linting

Run `pre-commit run ruff-check --all-files` to check Python code for style
issues and common errors. Ruff uses the E, F and W rules configured in
`pyproject.toml`. Black handles formatting and line wrapping. Run
`pre-commit run mypy --all-files` to check integration types.

## Docstrings

[interrogate](https://github.com/econchick/interrogate) requires 100% docstring
coverage as configured in `pyproject.toml`. This includes modules, classes,
methods, async functions, private helpers and nested callbacks in the
integration, tests, scripts and documentation. Use a nonempty English
docstring as the first statement. Comments and blank strings do not count.

Run `pre-commit run interrogate --all-files --verbose` to see the coverage
report for all tracked Python files. Pre-commit installs the pinned tool in
an isolated environment. The commit hook checks staged Python files and
GitHub Actions runs the full check on every push and pull request.

## Secret scanning

Pre-commit runs Yelp's `detect-secrets` hook and checks for private keys. The
`.secrets.baseline` file records reviewed findings so existing false positives
do not block later commits. Do not add a finding to the baseline without
reviewing it. If the codebase intentionally changes and the baseline needs an
update, regenerate it and review the result:

```shell
detect-secrets scan --baseline .secrets.baseline
detect-secrets audit .secrets.baseline
```

The baseline is not a substitute for rotating a credential that was exposed.
If a real secret is found, remove it from the repository and revoke or rotate
it at the service that issued it.

## Snyk dependency scanning

The GitHub Actions pipeline runs Snyk against the Python development, test, and
documentation requirements. High and critical findings in the development and
documentation dependencies fail the workflow. The test-environment scan is
report-only because `pytest-homeassistant` installs Home Assistant and its
host dependencies, which are not shipped with this integration. Findings
remain visible in the Actions log so they can be revisited when the upstream
test environment is updated. The repository's Actions secret `SNYK_TOKEN` is
available to the workflow.

If you set up a fork or replace the token, obtain an API token from Snyk and
add it under **Settings → Secrets and variables → Actions** as `SNYK_TOKEN`.
Store the value in GitHub's secret store, not in the repository.

The workflow emits a warning and skips Snyk when that secret is absent. GitHub
does not pass repository secrets to workflows triggered by pull requests from
forks, so Snyk is skipped for those runs as well.

To run a scan locally, install the [Snyk CLI](https://docs.snyk.io/developer-tools/snyk-cli)
and authenticate it, then scan each requirements file:

```shell
snyk test --file=requirements_dev.txt --package-manager=pip --severity-threshold=high
snyk test --file=requirements_test.txt --package-manager=pip --severity-threshold=high
snyk test --file=requirements_docs.txt --package-manager=pip --severity-threshold=high
```

Keep the token in an environment variable or an approved local secret manager;
never commit it to the repository.

## Dashboard tests

Run `node --test tests/card.test.mjs` with Node.js 22 or later. These tests use
simulated Home Assistant and DOM objects. Check rendering and accessibility
in a live dashboard before release, including a device with unavailable sensors.

## GitHub Actions and Pages

The validation workflow runs pre-commit, tests, Hassfest, HACS validation,
documentation builds, and the configured security scans. A successful push to
`main` or `feat/bosch-dry-integration` publishes the Sphinx site to GitHub
Pages. Pull requests build and check the documentation but do not publish it.

GitHub Pages must use **GitHub Actions** as its publishing source. The workflow
uses the `github-pages` environment and publishes the generated Sphinx HTML.
