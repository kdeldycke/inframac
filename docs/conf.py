"""Sphinx configuration of the documentation site."""

from __future__ import annotations

import tomllib
from pathlib import Path

from inframatic.catalog import load_catalog, render_page
from inframatic.engine.run import bundled_records

project_path = Path(__file__).parent.parent.resolve()

# Read the project metadata from the one file that declares it.
toml_config = tomllib.loads(
    (project_path / "pyproject.toml").read_text(encoding="UTF-8")
)

project = toml_config["project"]["name"]
version = release = toml_config["project"]["version"]
author = ", ".join(a["name"] for a in toml_config["project"]["authors"])

# Canonical origin of the published site. Sphinx joins each page path onto it
# verbatim to build the `<link rel="canonical">` of the page, so it must end
# with a slash.
html_baseurl = toml_config["project"]["urls"]["Documentation"].rstrip("/") + "/"

extensions = ["myst_parser", "sphinx.ext.todo", "sphinxcontrib.mermaid"]

# Render a ```mermaid``` fence as a diagram, without the curly braces of a
# directive.
myst_fence_as_directive = ["mermaid"]

# A `{todo}` admonition shows where it stands, and on the to-do list page.
todo_include_todos = True

# Anchors for the headings down to the third level, so that a link can point at
# a section of another page.
myst_heading_anchors = 3

html_theme = "furo"
html_title = project

# Copied verbatim to the root of the build: see the comment in `404.html`.
html_extra_path = ["404.html"]


def _catalog_tables(app, docname: str, source: list[str]) -> None:
    """Append the tables of the catalog of services to its page."""
    if docname == "services":
        source[0] += "\n" + render_page(load_catalog(), bundled_records())


def setup(app) -> None:
    """Render the catalog of services from its data, at each build."""
    app.connect("source-read", _catalog_tables)
