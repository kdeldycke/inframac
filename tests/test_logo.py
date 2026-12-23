"""The mark of inframac and the `--version` screen that it decorates."""

from __future__ import annotations

import math
import re
import tomllib
from pathlib import Path
from xml.etree import ElementTree

import pytest
from click import unstyle

from inframac import __version__
from inframac.cli.main import inframac
from inframac.logo import LOGO, TAGLINE, TONES
from inframac.pages import DOCS_URL

ROOT = Path(__file__).parents[1]

FAVICON = ROOT / "docs" / "assets" / "favicon.svg"

SVG = "{http://www.w3.org/2000/svg}"

TONE_OF_CLASS = {"switch-on": "#", "knob-on": "o", "switch-off": "=", "knob-off": "."}
"""The tone of `LOGO` that draws each class of shape of the favicon."""


def _hit(shape: ElementTree.Element, x: float, y: float) -> bool:
    """Whether the point `x`, `y` of the favicon is inside `shape`, a circle or a
    rectangle with round corners."""
    size = {key: float(value) for key, value in shape.attrib.items() if key != "class"}
    if shape.tag == f"{SVG}circle":
        return math.dist((x, y), (size["cx"], size["cy"])) <= size["r"]
    left, top, radius = size.get("x", 0.0), size.get("y", 0.0), size.get("rx", 0.0)
    right, bottom = left + size["width"], top + size["height"]
    if not (left <= x <= right and top <= y <= bottom):
        return False
    # The nearest point of the rectangle that the corners leave square.
    core = (
        min(max(x, left + radius), right - radius),
        min(max(y, top + radius), bottom - radius),
    )
    return math.dist((x, y), core) <= radius


def _xterm(index: int) -> tuple[int, int, int]:
    """The color of an entry of the palette of 256 colors, past the 16 of the theme."""
    if index >= 232:
        level = 8 + 10 * (index - 232)
        return (level, level, level)
    levels = (0, 95, 135, 175, 215, 255)
    index -= 16
    return (levels[index // 36], levels[index // 6 % 6], levels[index % 6])


def test_the_logo_is_the_favicon():
    """Each sub-pixel takes the tone of the top shape of the favicon under its center.

    The logo has the fewest even number of rows that holds the favicon, which it
    centers.
    """
    root = ElementTree.parse(FAVICON).getroot()
    _, _, width, height = map(float, root.attrib["viewBox"].split())
    shapes = [
        shape for shape in root.iter() if shape.tag in {f"{SVG}rect", f"{SVG}circle"}
    ]
    columns = len(LOGO[0])
    scale = width / columns
    assert len(LOGO) == math.ceil(height / scale / 2) * 2
    pad = (len(LOGO) * scale - height) / 2

    def tone(column: int, row: int) -> str:
        x, y = (column + 0.5) * scale, (row + 0.5) * scale - pad
        for shape in reversed(shapes):
            if _hit(shape, x, y):
                return TONE_OF_CLASS[shape.attrib["class"]]
        return " "

    drawn = tuple(
        "".join(tone(column, row) for column in range(columns))
        for row in range(len(LOGO))
    )
    assert drawn == LOGO


@pytest.mark.parametrize(("css_class", "tone"), TONE_OF_CLASS.items())
def test_each_tone_is_the_nearest_entry_to_its_color_in_the_favicon(css_class, tone):
    fills = dict(
        re.findall(
            r"\.([\w-]+)\s*\{\s*fill:\s*#([0-9A-Fa-f]{6});",
            FAVICON.read_text(encoding="UTF-8"),
        )
    )
    color = tuple(bytes.fromhex(fills[css_class]))
    nearest = min(range(16, 256), key=lambda index: math.dist(_xterm(index), color))
    assert TONES[tone] == nearest


def test_the_version_screen_draws_the_logo_beside_the_facts(invoke):
    result = invoke(inframac, "--version", force_color=True)
    assert result.exit_code == 0
    assert "▀" in result.stdout
    screen = unstyle(result.stdout)
    for text in ("inframac, version ", TAGLINE, "Python", "Platform", DOCS_URL):
        assert text in screen


def test_the_version_is_one_plain_line_without_color(invoke):
    result = invoke(inframac, "--version", color=False)
    assert result.exit_code == 0
    assert re.fullmatch(
        rf"inframac, version {re.escape(__version__)}(\+[0-9a-f]+)?\n", result.stdout
    )


def test_the_tagline_is_part_of_the_description_of_the_package():
    pyproject = ROOT / "pyproject.toml"
    project = tomllib.loads(pyproject.read_text(encoding="UTF-8"))["project"]
    assert TAGLINE in project["description"]
