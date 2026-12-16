"""Sphinx configuration for the Bosch Dry documentation site."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

project = "Bosch Dry"
author = "Bosch Dry contributors"
copyright = "2026, Bosch Dry contributors"
release = "0.1.0"

extensions = ["myst_parser", "sphinx.ext.autodoc"]
root_doc = "index"
source_suffix = {".md": "markdown", ".rst": "restructuredtext"}
myst_heading_anchors = 3

autodoc_default_options = {
    "members": True,
    "member-order": "bysource",
    "show-inheritance": True,
}
autodoc_typehints = "description"

templates_path = []
exclude_patterns = ["_build"]

html_theme = "furo"
html_title = "Bosch Dry documentation"
html_baseurl = "https://mcodytime.github.io/bosch-dry-hass/"
