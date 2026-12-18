"""Regression tests for the repository's Flake8 docstring policy."""

import ast

import pytest

from scripts.flake8_docstrings import DocstringChecker


@pytest.mark.parametrize(
    ("source", "name", "line", "column"),
    [
        ("# A comment is not a docstring", "module", 1, 0),
        ('"""  """', "module", 1, 0),
        ('"Module."\nclass Example: pass', "Example", 2, 0),
        ('"Module."\ndef _helper(): pass', "_helper", 2, 0),
        ('"Module."\nasync def update(): pass', "update", 2, 0),
        (
            '"Module."\nclass C:\n    "Class."\n    def __init__(self): pass',
            "__init__",
            4,
            4,
        ),
        (
            '"Module."\ndef outer():\n    "Outer."\n    def callback(): " "',
            "callback",
            4,
            4,
        ),
    ],
)
def test_missing_docstring(source: str, name: str, line: int, column: int) -> None:
    """Locate a missing or blank docstring without reporting its documented parent."""
    assert list(DocstringChecker(ast.parse(source)).run()) == [
        (line, column, f"BDR100 Missing docstring for {name}", DocstringChecker)
    ]


def test_documented_definitions() -> None:
    """Accept documented properties and methods without importing their module."""
    tree = ast.parse(""""Example module."
class Device:
    "Represent a device."

    @property
    def name(self):
        "Return the display name."
        return self._name
""")
    assert not list(DocstringChecker(tree).run())
