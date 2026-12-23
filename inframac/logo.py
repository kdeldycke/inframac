"""The mark of inframac in half-blocks, and the `--version` screen that it decorates.

The mark is the pair of switches of `docs/assets/favicon.svg`: the upper one on, the
lower one off. A half-block character splits a terminal cell into two square
sub-pixels, so {data}`LOGO` paints as half as many lines as it has rows.
{class}`~click_extra.version.VersionScreen` puts the mark beside the facts of
{func}`facts`.

```{caution}
Color alone draws the mark: without ANSI codes, each switch is one solid shape.
click-extra draws the screen only when color reaches the output. Everywhere else, like
in a pipe, `--version` prints the plain `inframac, version …` line.
```
"""

from __future__ import annotations

from typing import Final

from click_extra import VersionScreen, default_facts, style

TAGLINE: Final = "Set up macOS machines and accounts from records"
"""The line under the name and the version, a part of the description of the
package."""

LOGO: Final = (
    "   ################   ",
    " #################### ",
    " ###############oooo# ",
    "###############oooooo#",
    "###############oooooo#",
    "###############oooooo#",
    " ###############oooo# ",
    " #################### ",
    "   ################   ",
    "                      ",
    "                      ",
    "   ================   ",
    " ==================== ",
    " =....=============== ",
    "=......===============",
    "=......===============",
    "=......===============",
    " =....=============== ",
    " ==================== ",
    "   ================   ",
)
"""The mark, one tone for each sub-pixel, two rows for each line of the terminal.

`#` is the switch that is on, and `o` its knob. `=` is the switch that is off, and
`.` its knob. A space leaves the background of the terminal. Each sub-pixel takes the
tone of the shape of the favicon under its center, with 22 sub-pixels across the 52
units of the favicon: `test_the_logo_is_the_favicon` draws the favicon again to check
it. At 20 sub-pixels, the knobs lose their round shape.
"""

TONES: Final = {"#": 36, "o": 231, "=": 240, ".": 188}
"""The index of each tone in the palette of 256 colors: the entry nearest to the
color of its shape in the favicon.

Indices, not 24-bit colors, because some terminals show only the palette of 256
colors.
"""

_UPPER: Final = "▀"
_LOWER: Final = "▄"
_FULL: Final = "█"


def render_logo() -> tuple[str, ...]:
    """Paint {data}`LOGO` as styled lines, one line for each pair of rows.

    When the two sub-pixels of a cell differ, the upper one is the foreground of `▀`
    and the lower one its background. A run of cells with the same colors takes one
    escape sequence.
    """
    lines = []
    for top in range(0, len(LOGO), 2):
        line = ""
        run = ""
        colors: tuple[int | None, int | None] = (None, None)
        for over, under in zip(LOGO[top], LOGO[top + 1], strict=True):
            upper, lower = TONES.get(over), TONES.get(under)
            if upper is None and lower is None:
                char, pair = " ", (None, None)
            elif lower is None:
                char, pair = _UPPER, (upper, None)
            elif upper is None:
                char, pair = _LOWER, (lower, None)
            elif upper == lower:
                char, pair = _FULL, (upper, None)
            else:
                char, pair = _UPPER, (upper, lower)
            if pair != colors:
                line += _paint(run, colors)
                run, colors = "", pair
            run += char
        lines.append(line + _paint(run, colors))
    return tuple(lines)


def _paint(run: str, colors: tuple[int | None, int | None]) -> str:
    """Style a run of cells, and leave a run of blank cells bare."""
    if not run or colors == (None, None):
        return run
    return style(run, fg=colors[0], bg=colors[1])


def facts() -> dict[str, str]:
    """The rows beside the mark, under the version: the Python and the platform
    that click-extra reads, then the address of the documentation."""
    # Deferred import: keeps the builder of the pages off the startup path of the CLI.
    from .pages import DOCS_URL

    return default_facts() | {"Docs": DOCS_URL}


VERSION_SCREEN: Final = VersionScreen(logo=render_logo, tagline=TAGLINE, facts=facts)
"""The `--version` screen. click-extra calls {func}`render_logo` and {func}`facts`
only when it draws the screen."""
