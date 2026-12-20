"""Reports: the table and summary of outcomes, the run log and the status page.

Each run of a machine command also writes its full log, at `DEBUG` level, to a
file of `~/Library/Logs/inframac/`, whatever the verbosity of the terminal.
The terminal can lose the end of a run, and an agent can read the file.

The status page shows the report of the last run on the machine itself, for
someone at its screen: see {data}`PAGE_PATH`.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Final

from click_extra import AUTO_WIDTH, ColumnSpec

from .. import __version__
from .plan import Status

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from .plan import Outcome


HEADERS: Final = (
    ColumnSpec("machine", "Machine"),
    ColumnSpec("account", "Account"),
    ColumnSpec("record", "Record"),
    ColumnSpec("status", "Status"),
    ColumnSpec("current", "Current", max_width=AUTO_WIDTH),
    ColumnSpec("desired", "Desired", max_width=AUTO_WIDTH),
    ColumnSpec("note", "Note", max_width=AUTO_WIDTH),
)
"""The columns of the report.

The values and the note wrap to share the width that the other columns leave
on the terminal: one long value or note would otherwise widen every row.
"""

REPORT_ORDER: Final = (
    Status.SKIPPED,
    Status.OK,
    Status.APPLIED,
    Status.BLOCKED,
    Status.CHANGE,
    Status.FAILED,
    Status.ERROR,
)
"""The order of the statuses in the table: the records to act on come last,
next to the summary."""


def log_folder() -> Path:
    """Where each run writes its log, read from `HOME` at each call."""
    return Path.home() / "Library" / "Logs" / "inframac"


def table_rows(outcomes: Sequence[Outcome]) -> list[list[str]]:
    """The rows of the report, one per outcome, in the order of `REPORT_ORDER`.

    The sort keeps the order of the run within each status.
    """
    return [
        [
            outcome.machine,
            outcome.account or "",
            outcome.record.id if outcome.record else "",
            str(outcome.status),
            outcome.current,
            outcome.desired,
            outcome.note,
        ]
        for outcome in sorted(
            outcomes, key=lambda each: REPORT_ORDER.index(each.status)
        )
    ]


def summary(outcomes: Sequence[Outcome]) -> str:
    """The count of each status, like `12 ok, 2 change, 1 blocked`."""
    counts = Counter(outcome.status for outcome in outcomes)
    if not counts:
        return "No record applies."
    return ", ".join(
        f"{counts[status]} {status}" for status in Status if counts[status]
    )


PAGE_PATH: Final = "Library/Application Support/inframac/status.html"
"""The status page of a machine, under the home folder of the account that runs
inframac there. `apply` writes it, and `check` with `--page`, without root: the
LaunchAgent of a daily drift check cannot type a password for `sudo`."""

PAGE_STYLE: Final = """\
:root { color-scheme: light dark; font: 13px -apple-system, sans-serif; }
body { margin: 1.5em; }
table { border-collapse: collapse; }
th, td { border: 1px solid #8886; padding: 0.3em 0.6em; text-align: left;
  vertical-align: top; }
tr.blocked, tr.change { background: #e8a31733; }
tr.failed, tr.error { background: #d8333333; }
"""
"""The style of the status page, in the light or dark appearance of macOS. The
rows to act on take a color."""


def render_page(
    machine: str,
    command: str,
    outcomes: Sequence[Outcome],
    *,
    when: datetime,
    skip: Sequence[str] = (),
) -> str:
    """The report of one machine, as a page that a browser opens from the disk.

    :param command: the command that ran, like `apply`.
    :param when: the time of the run, with its time zone.
    :param skip: the patterns of the records that the run left out.
    """
    head = "".join(f"<th>{escape(column.label)}</th>" for column in HEADERS)
    body = "".join(
        f'<tr class="{escape(row[3])}">'
        + "".join(f"<td>{escape(cell)}</td>" for cell in row)
        + "</tr>\n"
        for row in table_rows(outcomes)
    )
    left_out = (
        "<p>Left out: "
        + ", ".join(f"<code>{escape(pattern)}</code>" for pattern in skip)
        + "</p>\n"
        if skip
        else ""
    )
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f"<title>inframac: {escape(machine)}</title>\n"
        f"<style>\n{PAGE_STYLE}</style>\n</head>\n<body>\n"
        f"<h1>{escape(machine)}</h1>\n"
        f"<p>{escape(command)} at {when:%Y-%m-%d %H:%M %z}, inframac"
        f" {__version__}: {escape(summary(outcomes))}</p>\n"
        f"{left_out}<table>\n<thead><tr>{head}</tr></thead>\n<tbody>\n{body}"
        "</tbody>\n</table>\n</body>\n</html>\n"
    )


def open_log(command: str) -> tuple[Path, Callable[[], None]]:
    """Start the log file of a run, at `DEBUG` level.

    The root logger drops a record below its own level before any handler sees
    it, so the root logger goes down to `DEBUG`, and each handler already in
    place takes the old level of the root logger instead: the terminal keeps
    its verbosity.

    :return: the path of the file, and the function that closes it.
    """
    folder = log_folder()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{datetime.now():%Y%m%d-%H%M%S}-{command}.log"
    handler = logging.FileHandler(path, encoding="UTF-8")
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s %(label)s%(message)s", defaults={"label": ""}
        )
    )
    root = logging.getLogger()
    previous = root.level
    lowered = [each for each in root.handlers if each.level == logging.NOTSET]
    for each in lowered:
        each.setLevel(previous)
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)

    def close() -> None:
        root.removeHandler(handler)
        handler.close()
        root.setLevel(previous)
        for each in lowered:
            each.setLevel(logging.NOTSET)

    return path, close
