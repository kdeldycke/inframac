"""Login item records: an app that opens when the account logs in.

```{code-block} toml
[[login-item]]
app = "/Applications/Stats.app"
roles = ["owner"]
```

System Events holds the login items of an account, and opens only in its
session at the screen. The process that runs the commands needs the Automation
permission for System Events: the first command shows the request on the
screen, and over SSH, where nobody can answer it, the record is blocked until
the permission is given by hand. An app that adds its own login item, like LuLu,
or that follows a setting of its own, like ProtonVPN, needs no record.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


OSASCRIPT: Final = "/usr/bin/osascript"

READ_SCRIPT: Final = """\
function run() {
  const events = Application("System Events");
  return JSON.stringify(events.loginItems().map(item => item.path()));
}
"""
"""Print the paths of the login items as a JSON array."""

ADD_SCRIPT: Final = """\
function run(argv) {
  const events = Application("System Events");
  events.loginItems.push(
    events.LoginItem({path: argv[0], hidden: argv[1] === "true"})
  );
}
"""
"""Add a login item. Arguments: the path of the app, and `true` to hide it."""

NOT_AUTHORIZED: Final = "-1743"
"""The error of an Apple event that the Automation permission refuses."""


@dataclass(frozen=True, kw_only=True)
class LoginItemRecord(Record):
    """An app that opens when the account logs in."""

    kind: ClassVar[str] = "login-item"

    app: str
    """The path of the app, like `/Applications/Stats.app`."""

    hidden: bool = False
    """Open the app hidden."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.app.startswith("/") or not self.app.endswith(".app"):
            msg = f"app {self.app!r} must be the absolute path of an .app bundle."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("login-item", self.app)

    @property
    def id(self) -> str:
        return f"login-item:{self.app}"

    def resolve(self, scope: Scope) -> Outcome:
        key = ("login-items", scope.account)
        planned = scope.facts.planned.get(key, set())
        if self.app in planned:
            return scope.outcome(self, Status.OK, current="present", desired="present")
        installed, listed = scope.target.run_batch(
            [
                ("/bin/test", "-d", self.app),
                (OSASCRIPT, "-l", "JavaScript", "-e", READ_SCRIPT),
            ],
            account=scope.run_as,
        )
        if not installed.ok:
            return scope.outcome(
                self, Status.BLOCKED, note=f"{self.app} is not installed."
            )
        if NOT_AUTHORIZED in listed.stdout:
            return scope.outcome(
                self,
                Status.BLOCKED,
                note="Allow the process that runs the commands to control System"
                " Events: System Settings > Privacy & Security > Automation.",
            )
        try:
            # System Events lists some login items with a null path.
            paths = {path.rstrip("/") for path in json.loads(listed.stdout) if path}
        except ValueError:
            return scope.outcome(
                self,
                Status.ERROR,
                note="System Events did not list the login items:"
                f" {listed.stdout[:200]}",
            )
        if self.app in paths:
            return scope.outcome(self, Status.OK, current="present", desired="present")
        scope.facts.planned[key] = {*planned, self.app}
        step = Step(
            (
                OSASCRIPT,
                "-l",
                "JavaScript",
                "-e",
                ADD_SCRIPT,
                self.app,
                "true" if self.hidden else "false",
            ),
            account=scope.run_as,
        )
        return scope.outcome(
            self, Status.CHANGE, current="absent", desired="present", steps=(step,)
        )
