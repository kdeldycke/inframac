"""Reports: the table and summary of outcomes, the run log and the status page.

Each run of a machine command also writes its full log, at `DEBUG` level, to a
file of `~/Library/Logs/inframac/`, whatever the verbosity of the terminal.
The terminal can lose the end of a run, and an agent can read the file.

The status page shows the report of the last run on the machine itself, for
someone at its screen: see {data}`PAGE_PATH`.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Final

from click_extra import AUTO_WIDTH, ColumnSpec

from .. import __version__
from ..pages import record_urls
from .plan import Status

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from .plan import Outcome
    from .records import Record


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

PAGE_ORDER: Final = tuple(reversed(REPORT_ORDER))
"""The order of the statuses on the status page: the records to act on come
first, under the summary."""

PAGE_WIDTHS: Final = {
    "account": 9,
    "record": 30,
    "status": 10,
    "current": 14,
    "desired": 14,
    "note": 23,
}
"""The columns of the status page, by the ID of their header, and their width in
percent of the window.

The page leaves out the machine, which its title names. The widths do not
depend on the values: a long value wraps at any character, and cannot push
the other columns out of the window.
"""

STATUS_EMOJIS: Final = {
    Status.OK: "✅",
    Status.CHANGE: "🔄",
    Status.BLOCKED: "✋",
    Status.SKIPPED: "➖",
    Status.ERROR: "❗",
    Status.APPLIED: "🔧",
    Status.FAILED: "❌",
}
"""The emoji before each status, on the status page and in the summary of a run."""

SYSTEM_MARK: Final = "system"
"""The account of a record of the whole machine, like a daemon of the `system`
domain of launchd, in the table and on the status page. The formats that
scripts read leave that account empty, as for a failure of the whole machine."""


def log_folder() -> Path:
    """Where each run writes its log, read from `HOME` at each call."""
    return Path.home() / "Library" / "Logs" / "inframac"


def _in_order(outcomes: Sequence[Outcome], order: Sequence[Status]) -> list[Outcome]:
    """The outcomes in the order of the statuses of `order`, then by machine,
    account and record ID, regardless of case."""
    return sorted(
        outcomes,
        key=lambda each: (
            order.index(each.status),
            each.machine.casefold(),
            (each.account or "").casefold(),
            (each.record.id if each.record else "").casefold(),
        ),
    )


def _cells(outcome: Outcome, *, plain: bool = True) -> list[str]:
    """The text of each column of `HEADERS`, for one outcome.

    :param plain: give the values that scripts read. Otherwise, the emoji of
        {data}`STATUS_EMOJIS` comes before the status, and {data}`SYSTEM_MARK`
        is the account of a record of the whole machine.
    """
    status = str(outcome.status)
    if outcome.account is not None:
        account = outcome.account
    elif outcome.record and not plain:
        account = SYSTEM_MARK
    else:
        account = ""
    return [
        outcome.machine,
        account,
        outcome.record.id if outcome.record else "",
        status if plain else f"{STATUS_EMOJIS[outcome.status]} {status}",
        outcome.current,
        outcome.desired,
        outcome.note,
    ]


def table_rows(outcomes: Sequence[Outcome], *, plain: bool = True) -> list[list[str]]:
    """The rows of the report, one per outcome, in the order of `REPORT_ORDER`.

    Within a status, the rows follow the machine, the account and the record ID.
    A record of the whole machine has no account, so it comes before the records
    of the accounts of its machine.

    :param plain: give the values that scripts read: see {func}`_cells`.
    """
    return [
        _cells(outcome, plain=plain) for outcome in _in_order(outcomes, REPORT_ORDER)
    ]


def summary(outcomes: Sequence[Outcome]) -> str:
    """The count of each status, after its emoji, like `✅ 12 ok, 🔄 2 change`."""
    counts = Counter(outcome.status for outcome in outcomes)
    if not counts:
        return "No record applies."
    return ", ".join(
        f"{STATUS_EMOJIS[status]} {counts[status]} {status}"
        for status in Status
        if counts[status]
    )


PAGE_PATH: Final = "Library/Application Support/inframac/status.html"
"""The status page of a machine, under the home folder of the account that runs
inframac there. `apply` writes it, and `check` with `--page`, without root: the
LaunchAgent of a daily drift check cannot type a password for `sudo`."""

PAGE_STYLE: Final = """\
:root { color-scheme: light dark; font: 13px -apple-system, sans-serif; }
body { margin: 1.5em; }
table { border-collapse: collapse; table-layout: fixed; width: 100%; }
th, td { border: 1px solid #8886; padding: 0.3em 0.6em; text-align: left;
  vertical-align: top; overflow-wrap: anywhere; }
tr.blocked, tr.change { background: #e8a31733; }
tr.failed, tr.error { background: #d8333333; }
"""
"""The style of the status page, in the light or dark appearance of macOS. The
rows to act on take a color."""

CODE_RE: Final = re.compile(r"`([^`]+)`")
"""Text between backticks in a step of the status page, which shows as code."""


def _inline(text: str) -> str:
    """`text`, escaped for the page, with each span between backticks as code."""
    return CODE_RE.sub(r"<code>\1</code>", escape(text))


def render_page(
    machine: str,
    command: str,
    outcomes: Sequence[Outcome],
    *,
    when: datetime,
    skip: Sequence[str] = (),
    documented: Sequence[Record] = (),
    guide_title: str = "",
    guide_steps: Sequence[str] = (),
) -> str:
    """The report of one machine, as a page that a browser opens from the disk.

    The rows follow {data}`PAGE_ORDER`, in the columns of {data}`PAGE_WIDTHS`.
    An emoji of {data}`STATUS_EMOJIS` comes before each status, and the ID of
    each record that `documented` holds links to the docs of the record. The
    steps of the `status-page` table of the machine file come first, under the
    name of the machine.

    :param command: the command that ran, like `apply`.
    :param when: the time of the run, with its time zone.
    :param skip: the patterns of the records that the run left out.
    :param documented: the records of the package, which the docs describe.
    :param guide_title: the heading of the steps, or nothing for no steps.
    :param guide_steps: the steps, in order.
    """
    urls = record_urls(documented)
    held = {record.source: record for record in documented}
    at = {column.id: index for index, column in enumerate(HEADERS)}
    columns = [column for column in HEADERS if column.id in PAGE_WIDTHS]
    widths = "".join(
        f'<col style="width: {PAGE_WIDTHS[column.id]}%">' for column in columns
    )
    head = "".join(f"<th>{escape(column.label)}</th>" for column in columns)
    rows = []
    for outcome in _in_order(outcomes, PAGE_ORDER):
        cells = [escape(cell) for cell in _cells(outcome, plain=False)]
        record = outcome.record
        # The records of a machine file named like a file of the package take
        # the sources of its records: only a record that the package holds
        # links to the docs.
        if record and held.get(record.source) == record and record.source in urls:
            url = escape(urls[record.source])
            cells[at["record"]] = f'<a href="{url}">{cells[at["record"]]}</a>'
        rows.append(
            f'<tr class="{outcome.status}">'
            + "".join(f"<td>{cells[at[column.id]]}</td>" for column in columns)
            + "</tr>\n"
        )
    body = "".join(rows)
    left_out = (
        "<p>Left out: "
        + ", ".join(f"<code>{escape(pattern)}</code>" for pattern in skip)
        + "</p>\n"
        if skip
        else ""
    )
    guide = (
        f"<h2>{escape(guide_title)}</h2>\n<ol>\n"
        + "".join(f"<li>{_inline(step)}</li>\n" for step in guide_steps)
        + "</ol>\n"
        if guide_title
        else ""
    )
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f"<title>inframac: {escape(machine)}</title>\n"
        f"<style>\n{PAGE_STYLE}</style>\n</head>\n<body>\n"
        f"<h1>{escape(machine)}</h1>\n{guide}"
        f"<p>{escape(command)} at {when:%Y-%m-%d %H:%M %z}, inframac"
        f" {__version__}: {escape(summary(outcomes))}</p>\n"
        f"{left_out}<table>\n<colgroup>{widths}</colgroup>\n"
        f"<thead><tr>{head}</tr></thead>\n<tbody>\n{body}"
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
