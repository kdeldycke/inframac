"""launchd: the services that macOS ships, and what runs, on a machine.

{func}`survey` reads, as root, in one round trip:

- each launchd property list of the `LaunchDaemons` and `LaunchAgents` folders
  of `/System/Library` and `/Library/Apple/System/Library`, the services of
  macOS;
- the services of the `system` domain, and of the `gui` and `user` domains of
  each account, with the process of each one that runs;
- every process, with its memory.

A daemon runs once for the machine, as root or as a role account. An agent runs
in the session of each account. What starts a service comes from its property
list: at load, kept alive, on a schedule, on a path or an event, or on demand,
when a client asks for one of its Mach services or sockets.
"""

from __future__ import annotations

import json
import plistlib
import re
from dataclasses import dataclass, field
from secrets import token_hex
from typing import Any, Final
from xml.parsers.expat import ExpatError

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..transport.base import Target


SURVEY_SCRIPT: Final = """\
set -u
marker=$1 running=$2
echo "$marker version"
/usr/bin/sw_vers -productVersion
/usr/bin/sw_vers -buildVersion
for folder in /System/Library/LaunchDaemons /System/Library/LaunchAgents \
  /Library/Apple/System/Library/LaunchDaemons \
  /Library/Apple/System/Library/LaunchAgents; do
  for file in "$folder"/*.plist; do
    [ -f "$file" ] || continue
    echo "$marker plist $file"
    /usr/bin/plutil -convert xml1 -o - "$file"
  done
done
[ "$running" = running ] || exit 0
echo "$marker accounts"
/usr/bin/dscl . -list /Users UniqueID
echo "$marker domain system"
/bin/launchctl print system
uids=$(/usr/bin/dscl . -list /Users UniqueID | /usr/bin/awk '$2 >= 500 {print $2}')
for uid in $uids; do
  echo "$marker domain gui/$uid"
  /bin/launchctl print "gui/$uid" 2>/dev/null
  echo "$marker domain user/$uid"
  /bin/launchctl print "user/$uid" 2>/dev/null
done
echo "$marker processes"
/bin/ps -axww -o pid=,uid=,rss=,comm=
"""
"""Print the version of macOS, each property list of the services of macOS, and,
with `running`, the services of each domain and every process. A line with the
marker, a word and an argument opens each part."""

KINDS: Final = {
    "/System/Library/LaunchDaemons": "daemon",
    "/System/Library/LaunchAgents": "agent",
    "/Library/Apple/System/Library/LaunchDaemons": "daemon",
    "/Library/Apple/System/Library/LaunchAgents": "agent",
}
"""The kind of the services of each folder. Apple installs some services, like
`usbmuxd`, outside the sealed system volume, in `/Library/Apple`."""

SERVICE_RE: Final = re.compile(r"^\t\t *(\d+) +(\S+)\s+(\S.*)$")
"""A service in the `services` block of `launchctl print`: its process, the
exit code of its last run, and its label."""


@dataclass(frozen=True)
class Plist:
    """A service that macOS ships, from its property list."""

    kind: str
    """`daemon` or `agent`."""

    label: str

    program: str
    """The executable that launchd starts."""

    starts: tuple[str, ...]
    """What starts the service, like `at load` or `on demand`."""

    sessions: tuple[str, ...] = ()
    """The sessions an agent loads in, like `Aqua` or `LoginWindow`."""


@dataclass(frozen=True)
class Process:
    """A process of the machine."""

    pid: int
    uid: int
    rss_kb: int
    """The resident memory, in KiB."""

    path: str
    """The executable."""


@dataclass
class Survey:
    """The services of a machine, and what runs."""

    version: str
    """The version of macOS, like `27.2.1`."""

    build: str
    """The build of macOS, like `26B131`."""

    plists: list[Plist] = field(default_factory=list)

    domains: dict[str, dict[int, str]] = field(default_factory=dict)
    """The label of each process that runs a service, by domain, like `gui/501`."""

    processes: list[Process] = field(default_factory=list)

    accounts: dict[int, str] = field(default_factory=dict)
    """The name of each account, by its user ID."""

    @property
    def running(self) -> dict[str, set[str]]:
        """The domains that run each label."""
        found: dict[str, set[str]] = {}
        for domain, services in self.domains.items():
            for label in services.values():
                found.setdefault(label, set()).add(domain)
        return found


def starts_of(plist: dict[str, Any]) -> tuple[str, ...]:
    """What starts a service, from the keys of its property list."""
    starts = []
    if plist.get("RunAtLoad"):
        starts.append("at load")
    if plist.get("KeepAlive"):
        starts.append("kept alive")
    if "StartInterval" in plist:
        starts.append(f"every {plist['StartInterval']} s")
    if "StartCalendarInterval" in plist:
        starts.append("on a schedule")
    if plist.get("WatchPaths") or plist.get("QueueDirectories"):
        starts.append("on a path")
    if plist.get("LaunchEvents"):
        starts.append("on an event")
    if plist.get("MachServices") or plist.get("Sockets"):
        starts.append("on demand")
    return tuple(starts) or ("on request",)


def parse_plist(path: str, text: str) -> Plist | None:
    """The service of a property list, or `None` for one without a label."""
    folder = path.rsplit("/", 1)[0]
    try:
        data = plistlib.loads(text.strip().encode("UTF-8"))
    except (ExpatError, ValueError, plistlib.InvalidFileException):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("Label"), str):
        return None
    arguments = data.get("ProgramArguments") or []
    program = data.get("Program") or (arguments[0] if arguments else "")
    sessions = data.get("LimitLoadToSessionType") or ()
    if isinstance(sessions, str):
        sessions = (sessions,)
    return Plist(
        KINDS.get(folder, "daemon"),
        data["Label"],
        str(program or data.get("BundleProgram", "")),
        starts_of(data),
        tuple(str(session) for session in sessions),
    )


def parse_services(text: str) -> dict[int, str]:
    """The label of each process in the `services` block of `launchctl print`."""
    found: dict[int, str] = {}
    inside = False
    for line in text.splitlines():
        if line == "\tservices = {":
            inside = True
        elif inside and line == "\t}":
            break
        elif inside:
            match = SERVICE_RE.match(line)
            if match and int(match.group(1)):
                found[int(match.group(1))] = match.group(3).strip()
    return found


def parse_processes(text: str) -> list[Process]:
    """The processes that `ps -o pid=,uid=,rss=,comm=` printed."""
    processes = []
    for line in text.splitlines():
        parts = line.split(None, 3)
        if len(parts) == 4 and parts[0].isdigit():
            processes.append(
                Process(int(parts[0]), int(parts[1]), int(parts[2]), parts[3])
            )
    return processes


def parse_survey(output: str, marker: str) -> Survey:
    """The survey that {data}`SURVEY_SCRIPT` printed.

    :raises ValueError: when the output holds no version of macOS.
    """
    pieces = re.split(rf"^{re.escape(marker)} (\w+) ?(.*)$", output, flags=re.MULTILINE)
    survey: Survey | None = None
    # The split alternates text, word, argument: a part follows its header.
    for index in range(1, len(pieces) - 2, 3):
        word, argument, text = pieces[index], pieces[index + 1], pieces[index + 2]
        if word == "version":
            lines = text.split()
            survey = Survey(
                lines[0] if lines else "", lines[1] if len(lines) > 1 else ""
            )
        elif survey is None:
            break
        elif word == "plist":
            plist = parse_plist(argument, text)
            if plist is not None:
                survey.plists.append(plist)
        elif word == "accounts":
            for line in text.splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[1].lstrip("-").isdigit():
                    survey.accounts[int(parts[1])] = parts[0]
        elif word == "domain":
            survey.domains[argument] = parse_services(text)
        elif word == "processes":
            survey.processes = parse_processes(text)
    if survey is None or not survey.version:
        msg = f"The survey printed no version of macOS: {output.strip()[:200]}"
        raise ValueError(msg)
    return survey


def survey(target: Target, *, running: bool = True) -> Survey:
    """Read the services of macOS on `target`, and, with `running`, what runs.

    :raises ValueError: when the survey does not run.
    """
    marker = f"@@inframac-{token_hex(6)}"
    result = target.run(
        (
            "/bin/sh",
            "-c",
            SURVEY_SCRIPT,
            "inframac",
            marker,
            "running" if running else "shipped",
        ),
        root=running,
    )
    return parse_survey(result.stdout, marker)


def dump_scan(scan: Survey) -> str:
    """The services that a survey found as JSON, to merge on another Mac."""
    return json.dumps(
        {
            "version": scan.version,
            "build": scan.build,
            "plists": [
                {
                    "kind": plist.kind,
                    "label": plist.label,
                    "program": plist.program,
                    "starts": list(plist.starts),
                    "sessions": list(plist.sessions),
                }
                for plist in scan.plists
            ],
        },
        indent=1,
    )


def load_scan(text: str) -> Survey:
    """A survey that {func}`dump_scan` wrote.

    :raises ValueError: on text that is no such scan.
    """
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("version"), str):
        msg = "A scan holds a version of macOS and its services."
        raise ValueError(msg)  # noqa: TRY004 the callers catch a bad scan file as ValueError.
    return Survey(
        data["version"],
        str(data.get("build", "")),
        [
            Plist(
                item["kind"],
                item["label"],
                item.get("program", ""),
                tuple(item.get("starts", ())),
                tuple(item.get("sessions", ())),
            )
            for item in data.get("plists", [])
        ],
    )
