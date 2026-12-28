"""Container records: the container of a sandboxed app, with its preferences folder.

macOS creates the container of a sandboxed app the first time the app opens,
and `defaults` refuses the domain of some of these apps, like Contacts, until
it exists. A container record opens the app once in the background, waits for
the container, quits the app, then creates the preferences folder, which a new
container can lack.

```{code-block} toml
[[container]]
app = "com.apple.AddressBook"
process = "Contacts"
roles = ["owner"]
```

Opening an app needs a session of the account, at the screen or a virtual one
of Screen Sharing: without one, the record is blocked. For another account than
the one of the connection, the script runs in that session through
`launchctl asuser`, as root: on macOS 27.2.1, an `open` that runs through `sudo -u` alone fails with
`Domain does not support specified action`.

A report on macOS 26 says that `open` passes the environment of its caller to
the app that it starts, and that a change of `HOME` alone, with `sudo -H`,
still leaves the `TMPDIR` of the caller. The script runs `open` through
`sudo -H -u`: no test read the environment of an app that a record opens. The
`{todo}` in the notes of `com.apple.lsd`, on the page of that service, names
that test.

A setup script of 2026 says that on macOS 27.0.1, `open -a {name}` fails with
`Unable to find application` right after Homebrew installs the app, as Launch
Services has not registered it yet: it opens the app by its path instead. The
record opens the app by its bundle ID, which Launch Services resolves too: no
test checked a record right after an install.

With `launch = false`, the record creates the preferences folder alone, with
no session, and the app takes that folder as its container at its first
start. On macOS 27.2.1, Safari kept each key that a record wrote there before
that start. After a first start in the background, Safari removed
`UniversalSearchEnabled` as soon as a record wrote it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.facts import CHECKS
from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


LAUNCHCTL: Final = "/bin/launchctl"
SUDO: Final = "/usr/bin/sudo"

READY: Final = "ready"
"""The container and its preferences folder exist."""

NO_PREFERENCES: Final = "no-preferences"
"""The container exists without its preferences folder."""

MISSING: Final = "missing"
"""The app never opened in this account: no container."""

LAUNCH_SCRIPT: Final = """\
/usr/bin/open -g -j -b "$1" || exit
count=0
until [ -d "$3/Library" ]; do
  count=$((count + 1))
  if [ "$count" -gt "$4" ]; then
    echo "No container for $1 after $4 seconds."
    exit 1
  fi
  /bin/sleep 1
done
/usr/bin/killall "$2" 2>/dev/null
/bin/mkdir -p "$3/Library/Preferences"
"""
"""Open an app hidden in the background, wait for its container, quit it, and
create its preferences folder. Arguments: the bundle ID, the process name, the
`Data` folder of the container and the seconds to wait."""


def data_folder(home: str, app: str) -> str:
    """The `Data` folder of the container of `app`."""
    return f"{home}/Library/Containers/{app}/Data"


def preferences_folder(home: str, app: str) -> str:
    """The preferences folder inside the container of `app`."""
    return f"{data_folder(home, app)}/Library/Preferences"


def _fact_key(scope: Scope, app: str) -> tuple[Any, ...]:
    return ("container", scope.account, app)


def _read_states(scope: Scope, apps: Sequence[str]) -> None:
    """Test the folders of the containers of `apps` in one round trip.

    The state of each container goes to the cache of the facts.
    """
    commands: list[tuple[str, ...]] = []
    for app in apps:
        commands.extend((
            ("/bin/test", "-d", data_folder(scope.home, app)),
            ("/bin/test", "-d", preferences_folder(scope.home, app)),
        ))
    results = scope.target.run_batch(commands, account=scope.run_as)
    for index, app in enumerate(apps):
        has_data, has_preferences = results[2 * index], results[2 * index + 1]
        if has_preferences.ok:
            state = READY
        else:
            state = NO_PREFERENCES if has_data.ok else MISSING
        scope.facts.store(_fact_key(scope, app), state)


def _state(scope: Scope, app: str) -> str:
    """{data}`READY`, {data}`NO_PREFERENCES` or {data}`MISSING`."""
    if not scope.facts.known(_fact_key(scope, app)):
        _read_states(scope, [app])
    return scope.facts.value(_fact_key(scope, app), lambda: MISSING)


def container_ready(scope: Scope, app: str, *, planned: bool = True) -> bool:
    """Whether the preferences folder of `app` exists in the account of `scope`.

    :param planned: also count a container that a planned change creates.
    """
    if planned and scope.facts.planned.get(_fact_key(scope, app)) == READY:
        return True
    return _state(scope, app) == READY


@dataclass(frozen=True, kw_only=True)
class ContainerRecord(Record):
    """The container of a sandboxed app, with its preferences folder."""

    kind: ClassVar[str] = "container"

    app: str
    """The bundle ID of the app, like `com.apple.AddressBook`."""

    process: str
    """The name of the app's process, to quit it once its container exists."""

    wait: int = 60
    """Seconds to wait for the container after the app opens."""

    launch: bool = True
    """Whether to open the app to create its container. `False` creates the
    preferences folder alone, which the app takes at its first start."""

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("container", self.app)

    @property
    def id(self) -> str:
        return f"container:{self.app}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Test the folders of every container in one round trip."""
        _read_states(
            scope,
            [record.app for record in records if isinstance(record, ContainerRecord)],
        )

    def resolve(self, scope: Scope) -> Outcome:
        state = _state(scope, self.app)
        if state == READY:
            return scope.outcome(self, Status.OK, current=READY, desired=READY)
        if state == NO_PREFERENCES or not self.launch:
            step = Step(
                ("/bin/mkdir", "-p", preferences_folder(scope.home, self.app)),
                account=scope.run_as,
            )
        else:
            gate = CHECKS["gui-session"]
            if gate.test(scope) is not True:
                return scope.outcome(
                    self,
                    Status.BLOCKED,
                    current=state,
                    desired=READY,
                    note=f"{gate.name}: {gate.manual_step}",
                )
            launch = (
                "/bin/sh",
                "-c",
                LAUNCH_SCRIPT,
                "inframac",
                self.app,
                self.process,
                data_folder(scope.home, self.app),
                str(self.wait),
            )
            account = scope.run_as
            if account is None:
                step = Step(launch)
            else:
                uid = str(scope.facts.uid(account))
                step = Step(
                    (LAUNCHCTL, "asuser", uid, SUDO, "-H", "-u", account, *launch),
                    root=True,
                )
        scope.facts.planned[_fact_key(scope, self.app)] = READY
        return scope.outcome(
            self, Status.CHANGE, current=state, desired=READY, steps=(step,)
        )
