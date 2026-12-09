"""Remote access records: Remote Login and Screen Sharing.

```{code-block} toml
[[remote-access]]
service = "screen-sharing"
enabled = true
roles = ["server"]
```

The fact of a service is its entry in `launchctl print-disabled system`, and
whether launchd runs it. A change enables and loads the service, or unloads and
disables it, as root.

Turning Remote Login off over SSH would cut the connection that carries the
run: the record is blocked, and the report says to do it at the machine.

{func}`prepare` makes the first contact with a machine whose Remote Login is on,
for `bootstrap`. It pins the host key of the machine, installs the key of the
controller with the password of the account, then the `sudo` rule: each step
that a machine already holds is skipped. The records of the machine then do the
rest, with no password.
"""

from __future__ import annotations

import logging
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Final

from click_extra import run_cli

from ..engine.plan import Status, Step
from ..engine.records import Record
from ..secrets import SecretReference, askpass_program
from ..transport.ssh import SSH
from .files import ACCOUNT_PLACEHOLDER

TYPE_CHECKING = False
if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable, Mapping, Sequence

    from ..engine.plan import Outcome, Scope
    from ..inventory import Machine


LAUNCHCTL: Final = "/bin/launchctl"

SERVICES: Final[dict[str, tuple[str, str]]] = {
    "remote-login": ("com.openssh.sshd", "/System/Library/LaunchDaemons/ssh.plist"),
    "screen-sharing": (
        "com.apple.screensharing",
        "/System/Library/LaunchDaemons/com.apple.screensharing.plist",
    ),
}
"""The launchd label and the property list of each service."""

DISABLED_RE: Final = re.compile(r'^\s*"([^"]+)" => (\w+)$', re.MULTILINE)
"""A line of `launchctl print-disabled`, like `"com.openssh.sshd" => enabled`."""

DISABLED_WORDS: Final = {
    "disabled": True,
    "true": True,
    "enabled": False,
    "false": False,
}
"""How `launchctl print-disabled` says that a service is off, across versions."""

ALREADY_LOADED: Final = frozenset({0, 5, 37})
"""Exit codes of `launchctl bootstrap` for a service that runs."""

NOT_LOADED: Final = frozenset({0, 3, 113})
"""Exit codes of `launchctl bootout` for a service that does not run.

On macOS 15, the code 3 came with `Boot-out failed: 3: No such process`."""

_FACT_KEY: Final = ("remote-access",)


def _read_states(scope: Scope) -> None:
    """Read whether each service is enabled and running, in one round trip."""
    commands = [(LAUNCHCTL, "print-disabled", "system")]
    commands.extend(
        (LAUNCHCTL, "print", f"system/{label}") for label, _ in SERVICES.values()
    )
    results = scope.target.run_batch(commands)
    disabled = {
        label: DISABLED_WORDS.get(word.lower())
        for label, word in DISABLED_RE.findall(results[0].stdout)
    }
    states = {}
    for (service, (label, _)), loaded in zip(
        SERVICES.items(), results[1:], strict=True
    ):
        states[service] = (disabled.get(label) is not True) and loaded.ok
    scope.facts.store(_FACT_KEY, states)


@dataclass(frozen=True, kw_only=True)
class RemoteAccessRecord(Record):
    """Remote Login or Screen Sharing, on or off."""

    kind: ClassVar[str] = "remote-access"

    service: str
    """`remote-login` or `screen-sharing`."""

    enabled: bool
    """Whether the service runs."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.service not in SERVICES:
            msg = f"service {self.service!r} is not one of {', '.join(SERVICES)}."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("remote-access", self.service)

    @property
    def id(self) -> str:
        return f"remote-access:{self.service}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read every service in one round trip."""
        if not scope.facts.known(_FACT_KEY):
            _read_states(scope)

    def resolve(self, scope: Scope) -> Outcome:
        planned = scope.facts.planned.get(("remote-access", self.service))
        if planned is not None:
            current = planned
        else:
            if not scope.facts.known(_FACT_KEY):
                _read_states(scope)
            current = scope.facts.value(_FACT_KEY, dict)[self.service]
        shown, desired = _on_off(current), _on_off(self.enabled)
        if current is self.enabled:
            return scope.outcome(self, Status.OK, current=shown, desired=desired)
        if self.service == "remote-login" and not self.enabled and scope.target.remote:
            return scope.outcome(
                self,
                Status.BLOCKED,
                current=shown,
                desired=desired,
                note="Turn Remote Login off at the machine: over SSH, it cuts the"
                " connection of the run.",
            )
        label, plist = SERVICES[self.service]
        if self.enabled:
            steps = (
                Step((LAUNCHCTL, "enable", f"system/{label}"), root=True),
                Step(
                    (LAUNCHCTL, "bootstrap", "system", plist),
                    root=True,
                    ok_codes=ALREADY_LOADED,
                ),
            )
        else:
            steps = (
                Step(
                    (LAUNCHCTL, "bootout", f"system/{label}"),
                    root=True,
                    ok_codes=NOT_LOADED,
                ),
                Step((LAUNCHCTL, "disable", f"system/{label}"), root=True),
            )
        scope.facts.planned[("remote-access", self.service)] = self.enabled
        return scope.outcome(
            self, Status.CHANGE, current=shown, desired=desired, steps=steps
        )


def _on_off(enabled: bool) -> str:
    return "on" if enabled else "off"


FIRST_CONTACT: Final = (
    "-o",
    "ControlPath=none",
    "-o",
    "StrictHostKeyChecking=accept-new",
)
"""Options of each connection of {func}`prepare`: no shared connection, and the
host key of a new machine pinned on first sight. A known machine whose key
changed stays refused."""

PASSWORD_LOGIN: Final = (
    "-o",
    "BatchMode=no",
    "-o",
    "PubkeyAuthentication=no",
    "-o",
    "PreferredAuthentications=keyboard-interactive,password",
    "-o",
    "NumberOfPasswordPrompts=1",
)
"""Options of the password login: one try, so that a wrong password never locks
the account."""

INSTALL_KEY_SCRIPT: Final = """\
set -eu
umask 077
key=$1
folder=$HOME/.ssh
file=$folder/authorized_keys
/bin/mkdir -p "$folder"
/usr/bin/touch "$file"
if ! /usr/bin/grep -qxF -- "$key" "$file"; then
  if [ -s "$file" ] && [ -n "$(/usr/bin/tail -c 1 "$file")" ]; then echo >> "$file"; fi
  printf '%s\\n' "$key" >> "$file"
fi
/bin/chmod 700 "$folder"
/bin/chmod 600 "$file"
"""
"""Add a public key to `authorized_keys` once, after a missing final newline.
Argument: the key."""

INSTALL_RULE_SCRIPT: Final = """\
set -eu
path=$1 mode=$2 owners=$3
tmp=$(/usr/bin/mktemp /etc/sudoers.d/.inframac.XXXXXX)
trap '/bin/rm -f "$tmp"' EXIT
/bin/cat > "$tmp"
/usr/sbin/visudo -c -q -f "$tmp"
/bin/chmod "$mode" "$tmp"
/usr/sbin/chown "$owners" "$tmp"
/bin/mv -f "$tmp" "$path"
trap - EXIT
"""
"""Write stdin to a `sudo` rule, once `visudo -c` accepts it. Arguments: the
path, the mode and the owner and group."""

SUDO_RULE_PATH: Final = "/etc/sudoers.d/agent"
"""The `sudo` rule of the account of the controller, which a `file` record of
the `server` role holds."""


def _run(
    argv: list[str],
    input: str | None,
    env: Mapping[str, str] | None,
    secrets: tuple[str, ...],
) -> subprocess.CompletedProcess[str]:
    """Run a command of {func}`prepare`, with its secrets masked in the log."""
    return run_cli(argv, input=input, extra_env=env, secrets=secrets, timeout=120)


class BootstrapError(RuntimeError):
    """A first contact that could not prepare the machine."""


def public_key(settings: str) -> str:
    """The public key that the SSH configuration of a host offers first.

    :param settings: the output of `ssh -G`.
    :raises BootstrapError: when no `identityfile` has a `.pub` file.
    """
    for line in settings.splitlines():
        name, _, value = line.partition(" ")
        if name != "identityfile":
            continue
        path = Path(value).expanduser()
        for candidate in (path, path.with_name(path.name + ".pub")):
            if candidate.suffix == ".pub" and candidate.is_file():
                return candidate.read_text(encoding="UTF-8").strip()
    msg = "The SSH configuration names no IdentityFile with a .pub file to install."
    raise BootstrapError(msg)


def _setting(settings: str, name: str) -> str | None:
    """One value of the output of `ssh -G`."""
    for line in settings.splitlines():
        key, _, value = line.partition(" ")
        if key == name:
            return value
    return None


def prepare(
    machine: Machine,
    rule: tuple[str, str, str, str],
    run: Callable[..., subprocess.CompletedProcess[str]] = _run,
) -> list[str]:
    """Make a machine whose Remote Login is on ready for the engine.

    :param rule: the `sudo` rule as the `file` record holds it: its content,
        with `{account}` for the account, its path, its mode, and its owner and
        group as `chown` takes them.
    :param run: how to run a command, for the tests.
    :return: what each step found or did, for the report.
    :raises BootstrapError: when a step fails.
    """
    assert machine.host is not None
    host = machine.host

    def ssh(
        *options: str,
        command: Sequence[str],
        input: str | None = None,
        env: Mapping[str, str] | None = None,
        secrets: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess[str]:
        argv = [SSH, *FIRST_CONTACT, *options, "-T", "--", host, shlex.join(command)]
        return run(argv, input, env, secrets)

    def key_login() -> bool:
        return ssh("-o", "BatchMode=yes", command=["/usr/bin/true"]).returncode == 0

    done = []
    settings = run([SSH, "-G", "--", host], None, None, ()).stdout
    account_name = _setting(settings, "user")
    account = next(
        (account for account in machine.accounts if account.name == account_name),
        None,
    )
    if key_login():
        done.append("The key of the controller logs in.")
    else:
        if account is None or not isinstance(account.password, SecretReference):
            msg = (
                f"{machine.name}: the inventory gives no password for {account_name},"
                " the account of the connection."
            )
            raise BootstrapError(msg)
        key = public_key(settings)
        with askpass_program(account.password) as program:
            result = ssh(
                *PASSWORD_LOGIN,
                command=["/bin/sh", "-c", INSTALL_KEY_SCRIPT, "inframac", key],
                env={"SSH_ASKPASS": str(program), "SSH_ASKPASS_REQUIRE": "force"},
            )
        if result.returncode != 0 or not key_login():
            msg = f"{machine.name}: cannot install the key: {result.stderr.strip()}"
            raise BootstrapError(msg)
        done.append("Installed the key of the controller, with the password.")
    sudo = ssh("-o", "BatchMode=yes", command=["/usr/bin/sudo", "-n", "/usr/bin/true"])
    if sudo.returncode == 0:
        done.append("sudo runs with no password.")
        return done
    if account is None or account.password is None:
        msg = f"{machine.name}: sudo needs the password of {account_name}."
        raise BootstrapError(msg)
    content, path, mode, owners = rule
    content = content.replace(ACCOUNT_PLACEHOLDER, str(account_name))
    password = account.password.reveal()
    result = ssh(
        "-o",
        "BatchMode=yes",
        command=[
            "/usr/bin/sudo",
            "-S",
            "-p",
            "",
            "--",
            "/bin/sh",
            "-c",
            INSTALL_RULE_SCRIPT,
            "inframac",
            path,
            mode,
            owners,
        ],
        input=f"{password}\n{content}",
        secrets=(password,),
    )
    check = ssh("-o", "BatchMode=yes", command=["/usr/bin/sudo", "-n", "/usr/bin/true"])
    if result.returncode != 0 or check.returncode != 0:
        msg = f"{machine.name}: cannot install the sudo rule: {result.stderr.strip()}"
        raise BootstrapError(msg)
    done.append(f"Installed the sudo rule {path}, checked by visudo.")
    logging.info(f"{machine.name}: ready for the engine.")
    return done
