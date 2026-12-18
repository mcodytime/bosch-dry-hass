"""Require nonempty docstrings throughout the repository using Flake8's AST."""

import ast
from collections.abc import Iterator


class DocstringChecker:
    """Check all definitions, including private helpers and nested callbacks."""

    def __init__(self, tree: ast.Module) -> None:
        """Reuse the syntax tree supplied by Flake8."""
        self.tree = tree

    def run(self) -> Iterator[tuple[int, int, str, type]]:
        """Report missing or blank docstrings at the start of each definition."""
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Module):
                line, column, name = 1, 0, "module"
            elif isinstance(
                node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                line, column, name = node.lineno, node.col_offset, node.name
            else:
                continue
            if not (ast.get_docstring(node, clean=False) or "").strip():
                yield line, column, f"BDR100 Missing docstring for {name}", type(self)
