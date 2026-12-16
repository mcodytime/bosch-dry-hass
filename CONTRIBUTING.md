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

- Add type hints to functions and public interfaces.
- Keep functions focused and prefer standard library features.
- Format with Black, lint with Flake8, and keep Mypy clean.
- Put translated user-facing text in `translations/`.
- Add or update tests when behavior changes.

## Pull requests

Describe the behavior change and relevant device models. Never include
credentials, access tokens, or private account data.
