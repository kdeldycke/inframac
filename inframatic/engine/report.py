"""Reports: the table of outcomes, its summary, and the log of each run.

Each run of a machine command also writes its full log, at `DEBUG` level, to a
file of `~/Library/Logs/inframatic/`, whatever the verbosity of the terminal.
The terminal can lose the end of a run, and an agent can read the file.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Final

from click_extra import AUTO_WIDTH, ColumnSpec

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
    return Path.home() / "Library" / "Logs" / "inframatic"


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
