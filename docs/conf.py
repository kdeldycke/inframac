"""Sphinx configuration of the documentation site."""

from __future__ import annotations

import tomllib
from pathlib import Path

from sphinx.errors import ExtensionError

from inframatic.catalog import load_catalog, render_page
from inframatic.engine.run import bundled_records, bundled_roles

ROLES_TABLE = "% The table of the roles, from docs/conf.py."
"""The line of `index.md` that the table of the records by role replaces."""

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

# GitHub renders the anchors of line ranges, readme sections and issue comments
# with JavaScript, so the linkcheck builder cannot find them in the static HTML.
# Skip the anchor checks of the whole host.
linkcheck_anchors_ignore_for_url = [r"https://github\.com/"]
# Retry a host that times out before reporting its links as broken.
linkcheck_retries = 3


def _roles_table() -> str:
    """The number of records that each pair of roles applies, as a table."""
    columns, rows = bundled_roles().matrix(bundled_records())
    lines = [
        "| Records for | " + " | ".join(f"`{role}` machine" for role in columns) + " |",
        "| :-- | " + " | ".join("--:" for _ in columns) + " |",
    ]
    for scope, counts in rows.items():
        label = "The machine" if scope is None else f"Each `{scope}` account"
        lines.append(f"| {label} | " + " | ".join(map(str, counts)) + " |")
    return "\n".join(lines)


def _generated_tables(app, docname: str, source: list[str]) -> None:
    """Add the tables that the data of the package holds to their pages."""
    if docname == "services":
        source[0] += "\n" + render_page(load_catalog(), bundled_records())
    elif docname == "index":
        if ROLES_TABLE not in source[0]:
            msg = f"index.md has no line {ROLES_TABLE!r} for the table of the roles."
            raise ExtensionError(msg)
        source[0] = source[0].replace(ROLES_TABLE, _roles_table())


def setup(app) -> None:
    """Render the tables of the roles and of the services, at each build."""
    app.connect("source-read", _generated_tables)
