# Development and security

## Set up a local environment

Use Python 3.14.2 or newer. From the repository root:

```shell
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements_dev.txt -r requirements_test.txt -r requirements_docs.txt
pre-commit install
python -m venv .venv-release-tests
.venv-release-tests/bin/python -m pip install -r requirements_release_tests.txt
```

Run the same core checks used by the pipeline:

```shell
pre-commit run --all-files
pytest --strict-config --strict-markers
.venv-release-tests/bin/python -m pytest release_tests
make docs
```

The release tests use Bash, Git and jq. Run them in their own environment so
they can use a newer PyYAML than Home Assistant permits. The integration tests
and Sphinx both import Home Assistant and use its pinned dependencies.

`make docs` runs Graphify and Sphinx, then copies the interactive graph to
`docs/_build/html/graph.html`. Use this target for a complete site build.
The `sphinx.ext.autodoc`
reference reads current integration docstrings, so code documentation is
regenerated each time the site is built.

## Explore the code with Graphify

Run `make graph` at the repository root to generate or refresh the local
[Graphify](https://github.com/Graphify-Labs/graphify) code graph. The first
run installs the pinned CLI in `.venv-graphify` using Python 3. Override the
interpreter with `make graph PYTHON=python3.14` if needed.

Open `graphify-out/graph.html` in a browser to explore connections or read
`graphify-out/GRAPH_REPORT.md`. To inspect a class in the terminal, run
`.venv-graphify/bin/graphify explain DryCoordinator`.

Without Make, run the equivalent commands directly.

```shell
python3 -m venv .venv-graphify
.venv-graphify/bin/python -m pip install --only-binary=:all: -r requirements_graphify.txt
.venv-graphify/bin/graphify update .
```

The update uses local static analysis without an LLM. The root
`.graphifyignore` selects integration and dashboard code plus the Python
and JavaScript tests. Extend it when adding new source directories.
Keep private files outside the selected paths, including untracked files.
Generated graphs are ignored by Git and stay outside the Home Assistant
package. The Pages build publishes the interactive HTML, including node
names, source paths and relationships. Graphify caches, JSON and reports
stay outside the site. Clean CI builds use automatic names derived from
the source, so local Codex labels may differ.

### Codex review

Codex follows the repository's `AGENTS.md` during development sessions.
It reviews dependencies against the source and tests, and names graph
communities in the local output. Running `make graph` alone only refreshes
the static analysis. It does not start Codex or require a model server.
Codex sessions use the normal Codex quota.

## Python checks

Pre-commit installs Ruff in an isolated environment. The commit hook checks
staged Python files. GitHub Actions checks all tracked files on pushes and
pull requests. Run individual checks locally with these commands:

```shell
pre-commit run ruff-check --all-files
pre-commit run ruff-format --all-files
pre-commit run mypy --all-files
```

Ruff checks common errors and style issues (E, F and W), missing docstrings
on public definitions (D1) and empty docstrings (D419). Keep private helpers
and nested callbacks documented when adding or changing them. Ruff does not
enforce missing docstrings on every private or nested definition.

Ruff format applies the formatting settings in `pyproject.toml`. Review and
stage any formatting changes before committing. Mypy checks integration types.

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

The GitHub Actions pipeline scans release tools and release tests in separate environments
so Home Assistant's dependency pins cannot affect the release scan. High and
critical findings in development, documentation or release dependencies fail
the workflow. The test-environment scan is
report-only because `pytest-homeassistant` installs Home Assistant and its
host dependencies, which are not shipped with this integration. Findings
remain visible in the Actions log so they can be revisited when the upstream
test environment is updated.

Only the documentation scan uses `.github/snyk/docs.snyk`. It temporarily
ignores [SNYK-PYTHON-DOCUTILS-25035868](https://security.snyk.io/vuln/SNYK-PYTHON-DOCUTILS-25035868)
across the dependency paths to Docutils. The affected LaTeX writer is
unused by our HTML-only Sphinx build. The exception expires automatically
on 1 February 2027 at 11:31:41 UTC. Remove the policy file and both
`--policy-path` references as soon as the build resolves a fixed release
or before enabling LaTeX output. Verify the docs scan without the policy.

Configure `SNYK_TOKEN` in both **Settings → Secrets and variables → Actions**
and **Settings → Secrets and variables → Dependabot**. Use a dedicated,
least-privilege Snyk token for Dependabot. A missing secret skips the scan
and adds a warning to the workflow summary. Check the summary on fork and
Dependabot PRs before relying on the result.

To run a scan locally, install the [Snyk CLI](https://docs.snyk.io/developer-tools/snyk-cli)
and authenticate it. From the development environment, run:

```shell
snyk test --file=requirements_dev.txt --package-manager=pip --severity-threshold=high
snyk test --file=requirements_test.txt --package-manager=pip --severity-threshold=high
snyk test --file=requirements_docs.txt --package-manager=pip --severity-threshold=high --policy-path=.github/snyk/docs.snyk

snyk test --file=requirements_release_tests.txt --package-manager=pip --severity-threshold=high --command=.venv-release-tests/bin/python

python -m venv .venv-release
.venv-release/bin/python -m pip install -r requirements_release.txt
snyk test --file=requirements_release.txt --package-manager=pip --severity-threshold=high --command=.venv-release/bin/python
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
