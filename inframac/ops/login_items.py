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

On a laptop under macOS 27.3.1, while nobody answered the request, `osascript`
failed after 120 seconds with `AppleEvent timed out. (-1712)`, over SSH and from
a LaunchAgent. The record is then blocked too.

A script of February 2022 shows its password dialogs with `display dialog` in
`osascript` itself, not through System Events, so that macOS asks for no
permission of TCC. Its version of 2020 told System Events to `activate`, then to
show the dialog. A report of 2020 that names no version of macOS ran it as root,
from a management agent: the `activate` failed with
`35:43: execution error: An error of type -10810 has occurred. (-10810)`, and
the same script worked in Terminal. No test checked these claims.

`absent = true` removes the login item of the app instead, and needs no app:
System Events can list the item of an app that is gone with no path, so the
record also finds an item by the name of the app.

A profile can also open an app at login, with no Automation permission, but
macOS installs a profile only at the screen, as {mod}`inframac.ops.profiles`
says. The device management reference of macOS 27.3 lets a profile installed by
hand hold a `com.apple.loginitems.managed` payload: its
`AutoLaunchedApplicationDictionary-managed` key lists the `Path` of each item,
and `Hide` hides an item in the list of login items. A report on macOS 10.11
uses such a profile of the system to open an app at the login of each account.
On macOS 27.3.1, `loginwindow` carries this key, and its log lines name three
lists of login items: managed, global and local.

The same reference says that a person who holds the Shift key at login keeps
the login items from opening, unless `DisableLoginItemsSuppression` is true. On
macOS 27.3.1, `loginwindow` alone carries that key.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, ClassVar, Final

from ..engine.facts import CHECKS
from ..engine.plan import Status, Step
from ..engine.records import Record
from .privacy import SECURITY_PANE

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


LAUNCHCTL: Final = "/bin/launchctl"
OSASCRIPT: Final = "/usr/bin/osascript"
SUDO: Final = "/usr/bin/sudo"

READ_SCRIPT: Final = """\
function run() {
  const events = Application("System Events");
  return JSON.stringify(
    events.loginItems().map(item => [item.name(), item.path()])
  );
}
"""
"""Print the name and the path of each login item, as a JSON array of pairs."""

ADD_SCRIPT: Final = """\
function run(argv) {
  const events = Application("System Events");
  events.loginItems.push(
    events.LoginItem({path: argv[0], hidden: argv[1] === "true"})
  );
}
"""
"""Add a login item. Arguments: the path of the app, and `true` to hide it."""

DELETE_SCRIPT: Final = """\
function run(argv) {
  const events = Application("System Events");
  const names = events.loginItems()
    .filter(item => {
      const path = item.path();
      return path
        ? path.replace(/\\/$/, "") === argv[0]
        : item.name().replace(/\\.app$/, "") === argv[1];
    })
    .map(item => item.name());
  for (const name of names) {
    events.loginItems.byName(name).delete();
  }
}
"""
"""Delete the login items of an app. Arguments: the path of the app, and its name,
which an item with no path matches."""

NOT_AUTHORIZED: Final = "-1743"
"""The error of an Apple event that the Automation permission refuses."""

TIMED_OUT: Final = "-1712"
"""The error of an Apple event that nobody let through in time, like one that
waits on the Automation request."""


def _in_session(
    scope: Scope, script: str, *arguments: str
) -> tuple[tuple[str, ...], bool]:
    """The command that runs `script` of System Events in the session of the
    account of the scope, and whether it runs as root.

    On macOS 27.3.1, through `sudo -u` alone, the script of another account with
    a session failed with `Parameter is missing. (-1701)`.

    :raises LookupError: when the machine knows no such account.
    """
    command = (OSASCRIPT, "-l", "JavaScript", "-e", script, *arguments)
    account = scope.run_as
    if account is None:
        return command, False
    uid = str(scope.facts.uid(account))
    return (LAUNCHCTL, "asuser", uid, SUDO, "-H", "-u", account, *command), True


@dataclass(frozen=True, kw_only=True)
class LoginItemRecord(Record):
    """An app that opens when the account logs in."""

    kind: ClassVar[str] = "login-item"

    app: str
    """The path of the app, like `/Applications/Stats.app`."""

    hidden: bool = False
    """Open the app hidden."""

    absent: bool = False
    """Remove the login item of the app instead of adding it."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.app.startswith("/") or not self.app.endswith(".app"):
            msg = f"app {self.app!r} must be the absolute path of an .app bundle."
            raise ValueError(msg)
        if self.absent and self.hidden:
            msg = "hidden needs a login item to open: leave it out with absent = true."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("login-item", self.app)

    @property
    def id(self) -> str:
        return f"login-item:{self.app}"

    @property
    def app_name(self) -> str:
        """The name of the app, like `Stats`."""
        return PurePosixPath(self.app).stem

    def matches(self, name: str | None, path: str | None) -> bool:
        """Whether the login item of `name` and `path` opens this app."""
        if path:
            return path.rstrip("/") == self.app
        return (name or "").removesuffix(".app") == self.app_name

    def resolve(self, scope: Scope) -> Outcome:
        key = ("login-items", scope.account)
        planned = scope.facts.planned.get(key, set())
        if not self.absent and self.app in planned:
            return scope.outcome(self, Status.OK, current="present", desired="present")
        try:
            read, root = _in_session(scope, READ_SCRIPT)
        except LookupError:
            return scope.outcome(self, Status.ERROR, note="Unknown account.")
        installed, listed = scope.target.run_batch(
            [("/bin/test", "-d", self.app), read], root=root
        )
        if not self.absent and not installed.ok:
            return scope.outcome(
                self, Status.BLOCKED, note=f"{self.app} is not installed."
            )
        if NOT_AUTHORIZED in listed.stdout or TIMED_OUT in listed.stdout:
            return scope.outcome(
                self,
                Status.BLOCKED,
                note="Allow the process that runs the commands to control System"
                " Events: System Settings > Privacy & Security > Automation. In the"
                f" session at the screen, open '{SECURITY_PANE}?Privacy_Automation'"
                " shows it.",
            )
        try:
            items = [(name, path) for name, path in json.loads(listed.stdout)]
        except (TypeError, ValueError):
            # On macOS 27.3.1, `account add` of a new account, with no session,
            # got `Parameter is missing. (-1701)`.
            gate = CHECKS["gui-session"]
            if gate.test(scope) is not True:
                return scope.outcome(
                    self, Status.BLOCKED, note=f"{gate.name}: {gate.manual_step}"
                )
            return scope.outcome(
                self,
                Status.ERROR,
                note="System Events did not list the login items:"
                f" {listed.stdout[:200]}",
            )
        if self.absent:
            if not any(self.matches(name, path) for name, path in items):
                return scope.outcome(
                    self, Status.OK, current="absent", desired="absent"
                )
            delete, root = _in_session(scope, DELETE_SCRIPT, self.app, self.app_name)
            step = Step(delete, root=root)
            return scope.outcome(
                self, Status.CHANGE, current="present", desired="absent", steps=(step,)
            )
        # Only an item with the path of the app opens it: one with no path does not.
        if any(path and path.rstrip("/") == self.app for _name, path in items):
            return scope.outcome(self, Status.OK, current="present", desired="present")
        scope.facts.planned[key] = {*planned, self.app}
        add, root = _in_session(
            scope, ADD_SCRIPT, self.app, "true" if self.hidden else "false"
        )
        step = Step(add, root=root)
        return scope.outcome(
            self, Status.CHANGE, current="absent", desired="present", steps=(step,)
        )
