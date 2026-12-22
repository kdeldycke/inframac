"""Sphinx configuration of the documentation site."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from extra_platforms import is_github_ci

from inframac.catalog import load_catalog
from inframac.engine.run import bundled_files, bundled_records
from inframac.pages import (
    RECORD_FOLDER,
    REPORT_FORM,
    SERVICE_FOLDER,
    record_pages,
    service_pages,
    write_pages,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any

    from sphinx.application import Sphinx
    from sphinx.config import Config

project_path = Path(__file__).parent.parent.resolve()

# Read the project metadata from the one file that declares it.
toml_config = tomllib.loads(
    (project_path / "pyproject.toml").read_text(encoding="UTF-8")
)

project = toml_config["project"]["name"]
version = release = toml_config["project"]["version"]
author = ", ".join(a["name"] for a in toml_config["project"]["authors"])

# GitHub account that owns the repository, for the URLs below.
github_user = "kdeldycke"

# Canonical origin of the published site. Sphinx joins each page path onto it
# verbatim to build the `<link rel="canonical">` of the page, so it must end
# with a slash.
html_baseurl = toml_config["project"]["urls"]["Documentation"].rstrip("/") + "/"

extensions = [
    "click_extra.sphinx",
    "myst_parser",
    "sphinx.ext.todo",
    # Adds a copy button to code blocks.
    "sphinx_copybutton",
    # Makes the table of the binaries catalog searchable and sortable.
    "sphinx_datatables",
    # Draws the octicon of each page title.
    "sphinx_design",
    # Emits sitemap.xml from html_baseurl, so a crawler reaches every page.
    "sphinx_sitemap",
    # jQuery must be listed explicitly: sphinx-datatables only activates it
    # from a html-page-context callback, too late for the jquery.js static
    # file to be registered and copied, leaving `$` undefined at runtime.
    "sphinxcontrib.jquery",
    "sphinxcontrib.mermaid",
    "sphinxext.opengraph",
]

# Render the GitHub alerts of the readme and of the changelog, like
# `> [!NOTE]`, as admonitions, and the facts of each service page as a
# definition list.
myst_enable_extensions = ["alert", "deflist"]

# Render a ```mermaid``` fence as a diagram, without the curly braces of a
# directive.
myst_fence_as_directive = ["mermaid"]

# Register every heading as a cross-reference target, so that the build
# resolves each `[text](page.md#anchor)` link. The `docutils` preset gives each
# anchor the ID that docutils gives its section, which the published page
# carries.
myst_heading_anchors = 6
myst_heading_slug_func = "docutils"

# Zoom and pan only in a diagram whose fence sets `:zoom:`, like the dependency
# graph of the packaging page. Over a diagram with zoom, the mouse wheel zooms
# instead of scrolling the page, which a small diagram does not need.
mermaid_d3_zoom = False

# Applies to each table with the `sphinx-datatable` class: the binaries catalog.
# An empty `order` keeps the newest-first row order of the CSV, and a page holds
# 25 rows. The render callback adds a relative hint, like "9 days ago", to the
# Released column (index 2 of docs/assets/binaries.csv) on display only, so
# sorting and search still read the ISO dates, and the CSV holds no hint that
# goes stale. A raw JS string, because a JSON dict cannot carry the function.
datatables_options = r"""
{
    "order": [],
    "pageLength": 25,
    "columnDefs": [
        {
            "targets": 2,
            "render": function (data, type, row) {
                if (type !== "display" || !data) {
                    return data;
                }
                // Cells arrive as rendered HTML (<p>2026-07-02</p>), so
                // extract the date instead of parsing the markup.
                const match = /\d{4}-\d{2}-\d{2}/.exec(data);
                if (!match) {
                    return data;
                }
                const days = Math.floor(
                    (Date.now() - Date.parse(match[0])) / 86400000);
                if (!isFinite(days)) {
                    return data;
                }
                let hint;
                if (days <= 0) {
                    hint = "today";
                } else if (days === 1) {
                    hint = "a day ago";
                } else if (days < 30) {
                    hint = days + " days ago";
                } else if (days < 350) {
                    const months = Math.round(days / 30.44);
                    hint = months === 1 ? "a month ago" : months + " months ago";
                } else {
                    const years = Math.round(days / 365.25);
                    hint = years === 1 ? "a year ago" : years + " years ago";
                }
                // Inject inside the paragraph so the hint stays on the
                // same line as the date.
                const label = " (" + hint + ")";
                return data.includes("</p>")
                    ? data.replace("</p>", label + "</p>")
                    : data + label;
            }
        }
    ]
}
"""

# Run the `{click:tree}`, `{click:run}` and `{python:render}` blocks of the CLI,
# install, records, roles and services pages. click-extra turns them off by
# default, because they run Python at build time.
click_extra_enable_exec_directives = True

# Anchor each release of the changelog on its version, like `#v1-4-2`, in place
# of a positional `#idN`.
click_extra_release_anchors = True

# A `{todo}` admonition shows where it stands, and on the to-do list page.
todo_include_todos = True

exclude_patterns = ["_build", "_linkcheck", "html", "Thumbs.db", ".DS_Store"]

suppress_warnings = [
    # Example: "Document headings start at H2, not H1"
    # Explanation: readme.md opens on its banner, which carries the name, so its
    # headings start at H2, like the readme of each sibling project.
    # docs/index.md includes it as it is.
    "myst.header",
]

# Fail a build run without `--fail-on-warning` on a warning that would publish
# something broken. CI fails every warning through `[tool.repomatic]
# sphinx.fail-on-warning`, so this list reaches a local run.
click_extra_fail_on_warnings = [
    "click_extra.todo_unrendered",
    "myst.xref_missing",
]

# Report each cross-reference that resolves to nothing.
nitpicky = True

html_theme = "furo"
html_title = project
html_favicon = "assets/favicon.svg"
html_theme_options = {
    # Sidebar logo: Furo swaps this pair, the light and dark exports of the
    # square logo, with its own theme toggle. It looks for both under _static/.
    "light_logo": "logo-square-light.png",
    "dark_logo": "logo-square-dark.png",
    # The square logo carries the name already.
    "sidebar_hide_name": True,
    # The "Edit this page" link of each page.
    "source_repository": f"https://github.com/{github_user}/{project}",
    "source_branch": "main",
    "source_directory": "docs/",
}

# Footer.
html_last_updated_fmt = "%Y-%m-%d"
copyright = f"{author} and contributors"
html_show_sphinx = False

# Publish no copy of the source documents under `_sources/`: no page links to
# it. `html_copy_source` gates the files and `html_show_sourcelink` the link, so
# a theme that reads only the second offers no link to files that are gone.
html_copy_source = False
html_show_sourcelink = False

# Each file is listed alone, so that it lands at the root of _static/: Furo
# looks for the logo pair there, and the social card reaches the site only
# through this entry. Listing docs/assets/ whole would copy each screenshot too.
html_static_path = [
    "_static",
    "assets/banner-social-light.png",
    "assets/logo-square-dark.png",
    "assets/logo-square-light.png",
]
html_css_files = ["custom.css"]

# Copied verbatim to the root of the build: see the comment in `404.html`.
html_extra_path = ["404.html", "robots.txt"]
# sphinx-sitemap defaults to a `{lang}{version}{link}` layout meant for sites
# publishing translations or versions side by side. This one publishes a single
# tree, so anything but the bare link yields sitemap entries that 404.
sitemap_url_scheme = "{link}"
# The generated navigation pages hold no content a crawler should index.
sitemap_excludes = ["genindex.html", "py-modindex.html", "search.html"]

# GitHub renders the anchors of line ranges, readme sections and issue comments
# with JavaScript, and so does the developer documentation of Apple. The
# linkcheck builder cannot find them in the static HTML, so it skips the anchor
# checks of these URLs.
linkcheck_anchors_ignore_for_url = [
    r"https://github\.com/",
    r"https://developer\.apple\.com/documentation/",
]
# Retry a host that times out before reporting its links as broken.
linkcheck_retries = 3
linkcheck_ignore = [
    # The page of each service links to the service report form with its label in
    # the query: hundreds of URLs to one form, which GitHub throttles. The
    # contributing page links the form without that query, so linkcheck still
    # checks it.
    re.escape(f"{REPORT_FORM}&"),
    # npmjs.com returns 403 to bots.
    r"https://www\.npmjs\.com/package/",
    # VirusTotal returns 429 to bots, so each linkcheck build waits about 5
    # minutes for it. The binaries page links one analysis per released binary.
    r"https://www\.virustotal\.com/gui/",
]

# sphinxext.opengraph builds the absolute URLs of the social cards from this
# origin.
ogp_site_url = html_baseurl
# The social card, served by the site itself from its html_static_path entry.
ogp_image = "_static/banner-social-light.png"

# Copy only the commands of a session block, without their prompt: `$ ` for a
# shell, `>>> ` and `... ` for Python. A block with no prompt is copied whole.
copybutton_prompt_text = r"\$ |>>> |\.\.\. "
copybutton_prompt_is_regexp = True
# Also copy the line after a trailing backslash, which continues the command.
copybutton_line_continuation_character = "\\"


def write_generated_pages(app: Sphinx, config: Config) -> None:
    """Write the pages of the services and of the files of records.

    The build writes them before Sphinx finds the sources. They come from the
    catalog and the records alone, so git ignores their folders. Committed pages
    would go stale each time `lint-services --update` adds a service: no job of
    this repository refreshes them, since the `update-docs` job of repomatic runs
    only for docs that use autodoc. Only a page whose text changed is written: an
    incremental build reads the others from its cache.
    """
    source = Path(app.srcdir)
    records = bundled_records()
    write_pages(service_pages(load_catalog(), records), source / SERVICE_FOLDER)
    write_pages(record_pages(bundled_files(), records), source / RECORD_FOLDER)


def link_source_file(
    app: Sphinx,
    pagename: str,
    templatename: str,
    context: dict[str, Any],
    doctree: Any,
) -> None:
    """Point the view and edit links of a page at the file that its `edit-path` names.

    The build writes the page of a service and the page of a file of records:
    their notes live in a file of the catalog, or in the file of records. Git
    ignores the pages, so the default links of Furo return 404.
    """
    path = (context.get("meta") or {}).get("edit-path")
    if path:
        options = app.config.html_theme_options
        repository = options["source_repository"]
        branch = options["source_branch"]
        context["theme_source_view_link"] = f"{repository}/blob/{branch}/{path}"
        context["theme_source_edit_link"] = f"{repository}/edit/{branch}/{path}"


def prune_build_artifacts(app: Sphinx, exception: Exception | None) -> None:
    """Delete what Sphinx leaves in the output tree that is not content.

    Sphinx creates `_sources/` even when `html_copy_source` is off, and leaves
    it empty: an empty one is deleted. The `.buildinfo` and `.buildinfo.bak`
    markers record the configuration of the build, and `wrangler pages deploy`
    uploads dot files. They are deleted in a GitHub Actions build alone, which
    starts from an empty tree and is the one deployed. A local build keeps them:
    an incremental build that lacks `.buildinfo` compares only the times of the
    files, and misses a change of an HTML setting.
    """
    if exception:
        return
    outdir = Path(app.outdir)
    if is_github_ci():
        for marker in (".buildinfo", ".buildinfo.bak"):
            (outdir / marker).unlink(missing_ok=True)
    sources = outdir / "_sources"
    if sources.is_dir() and not any(sources.iterdir()):
        sources.rmdir()


def setup(app: Sphinx) -> None:
    """Write the generated pages first, and delete the build artifacts last."""
    app.connect("config-inited", write_generated_pages)
    app.connect("html-page-context", link_source_file)
    app.connect("build-finished", prune_build_artifacts)
