"""App extension records: whether an app extension runs for an account.

```{code-block} toml
[[app-extension]]
extension = "org.example.orchard.autofill"
enabled = true
roles = ["owner"]
```

`extension` is the bundle identifier of the extension, inside its app.
`enabled` is its switch in System Settings: a password manager under General >
AutoFill & Passwords > AutoFill from, or an extension of a category of General >
Login Items & Extensions.

PlugInKit holds that switch, as the election of the extension: use, ignore, or
the default when nobody chose. `pluginkit` manages the elections of the account
that runs it, as its manual says, so the record runs as the account of the
connection, and is blocked for another account. The fact is the line of
`pluginkit -m -i`, whose first character is the election: `+` for use, `-` for
ignore, and a space for the default. The change runs `pluginkit -e use` or
`pluginkit -e ignore`.

`pluginkit -m` prints nothing for an extension that no app holds, and
`pluginkit -e` then exits 0 without a change: the record is blocked until the app
is installed. Safari keeps the switches of its web extensions in its own
settings: on macOS 27.3.1, `pluginkit` lists them with the default election.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


PLUGINKIT: Final = "/usr/bin/pluginkit"

EXTENSION_RE: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]*")
"""A bundle identifier: letters, digits, dots and hyphens."""

LINE_RE: Final = re.compile(r"(?P<election>[ +\-!=?])\s*(?P<extension>[^\s(]+)\(")
"""A line of `pluginkit -m`: the election, then the identifier and its version,
like `+    org.example.orchard.autofill(1.2.0)`."""

ELECTIONS: Final = {
    "+": "on",
    "-": "off",
    " ": "default",
    "!": "on for a debugger",
    "=": "superseded",
    "?": "unknown",
}
"""The state that the report shows for each election of `pluginkit -m`."""


def _read(scope: Scope, extension: str) -> dict[str, Any]:
    """Ask PlugInKit for the election of an extension.

    :return: the state of the report under `state`, `None` for an extension
        that no app holds, or an `error` note.
    """
    result = scope.target.run_batch([(PLUGINKIT, "-m", "-i", extension)])[0]
    if not result.ok:
        output = " ".join(f"{result.stdout} {result.stderr}".split())[:200]
        return {"error": f"pluginkit exited with {result.returncode}: {output}"}
    for line in result.stdout.splitlines():
        match = LINE_RE.match(line)
        if match and match["extension"] == extension:
            return {"state": ELECTIONS[match["election"]]}
    if result.stdout.strip():
        answer = " ".join(result.stdout.split())[:200]
        return {"error": f"Cannot read the answer of pluginkit: {answer}"}
    return {"state": None}


@dataclass(frozen=True, kw_only=True)
class AppExtensionRecord(Record):
    """Whether an app extension runs for the account, like the AutoFill of a
    password manager."""

    kind: ClassVar[str] = "app-extension"

    extension: str
    """The bundle identifier of the extension, like `org.example.orchard.autofill`."""

    enabled: bool
    """Whether the extension runs: its switch in System Settings."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not isinstance(self.extension, str) or not EXTENSION_RE.fullmatch(
            self.extension
        ):
            msg = f"extension {self.extension!r} is not a bundle identifier."
            raise ValueError(msg)
        if not isinstance(self.enabled, bool):
            msg = f"enabled takes true or false, not {self.enabled!r}."
            raise TypeError(msg)
        if self.root:
            msg = "pluginkit sets the elections of the account that runs it: drop root."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("app-extension", self.extension)

    @property
    def id(self) -> str:
        return f"app-extension:{self.extension}"

    def resolve(self, scope: Scope) -> Outcome:
        desired = "on" if self.enabled else "off"
        if scope.run_as is not None:
            return scope.outcome(
                self,
                Status.BLOCKED,
                desired=desired,
                note=f"pluginkit sets the elections of its own account: run inframac"
                f" as {scope.run_as}, or set the switch of {self.extension} in"
                " System Settings.",
            )
        state = scope.facts.value(
            ("app-extension", scope.account, self.extension),
            lambda: _read(scope, self.extension),
        )
        if "error" in state:
            return scope.outcome(self, Status.ERROR, note=state["error"])
        current = state["state"]
        if current is None:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current="absent",
                desired=desired,
                note=f"No app holds {self.extension}: install its app.",
            )
        if current == desired:
            return scope.outcome(self, Status.OK, current=current, desired=desired)
        step = Step((
            PLUGINKIT,
            "-e",
            "use" if self.enabled else "ignore",
            "-i",
            self.extension,
        ))
        return scope.outcome(
            self, Status.CHANGE, current=current, desired=desired, steps=(step,)
        )
