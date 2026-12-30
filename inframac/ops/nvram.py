"""NVRAM records: a variable of the firmware, which lasts across restarts.

```{code-block} toml
[[nvram]]
name = "StartupMute"
value = "%01"
roles = ["server"]
```

`value` takes the form that `nvram` prints and sets: each byte that is not a
printable character is written `%` and two hex digits. The fact is the value
that `nvram {name}` prints after the name and a tab. A change sets the value as
root, with `nvram {name}={value}`.

On macOS 27.2.1, `nvram` answers `(iokit/common) data was not found`, and exits
with 1, for a variable that is not set. A write that does not run as root fails
with `(iokit/common) privilege violation`.

On macOS 27.2.1 on Apple silicon, the switch *Play sound on startup* of
System Settings > Sound reads `StartupMute`: the switch showed off with the
variable at `%01`, and on once `nvram -d StartupMute` deleted it. A setup
script of 2024 gives `%00` as the value that turns the chime on: no test
checked it.

Setup scripts for OS X 10.10 and 10.11 set `SystemAudioVolume` to a space, to
turn off the startup chime. A script of 2016 sets it to `%80`, and to `%00`
from 2017. A script of 2018 sets it to `%01`. A dotfiles repository of 2021
says that none of these four values turned the chime off on macOS 10.14. It
adds that macOS 11 has the switch *Play sound on startup*. A script of 2026
sets the variable to `%80`, and says that this switch writes that value to
turn the chime off. On a laptop with Apple silicon under macOS 27.3.1,
`nvram SystemAudioVolume` printed `%80` while `StartupMute` was not set, the
state of that switch when it is on: no test checked what a change of it does.

Reports on OS X 10.9 say that a space or `0` did not turn the chime off. A
report on OS X 10.10 says that a space did not either: after a restart, the
variable was back at its default, `L`. A report on that version, from a MacBook
Pro of 2012, says that `%00` turned the chime off at the next startup only,
then the variable held `[` again. Reports of 2015 say that a LaunchDaemon that
writes the variable at each startup did not help, and that the chime plays at
the volume set at the login window. A report of 2020, from an iMac of 2010,
says that `SystemAudioVolumeDB` at 0 with `SystemAudioVolume` at `%dd` turned
the chime off for one restart only.

The scripts for OS X 10.10 and 10.11 also set `boot-args` to `mbasd=1`, so that
the USB SuperDrive of Apple works on a Mac other than a MacBook Air: no test
checked it either. A report on macOS 10.12 says that
`sudo nvram boot-args="mbasd=1"` printed
`nvram: Error setting variable - 'boot-args': (iokit/common) general error`. A
report on macOS 10.15 shows
`nvram: Error setting variable - 'boot-args': (iokit/common) not permitted` for
the same command.

Other setup scripts set `boot-args` to `-v`, for a verbose startup. A report of
2017 says that the Mac then shows lines of text after the login and before the
progress bar, and that `sudo nvram boot-args=` undoes it. On a laptop with
Apple silicon under macOS 27.3.1, `boot-args` was not set. A setup script of
2026 says that on Apple silicon, the variable takes effect only with
*Reduced Security* set in Startup Security Utility, in recoveryOS, and that the
Mac ignores it under *Full Security*: no test checked it.

A server setup script for macOS 15.7.3 runs on an Intel Mac with 64 GB and SIP
off, with `serverperfmode=1` in `boot-args`. It says that Apple supports the
argument on Intel Macs only, and that a reset of the NVRAM clears it: no test
checked either claim. The source of the kernel of macOS 15.6,
`xnu-11417.140.69`, reads the argument in code that does not test the processor.
It also reads the property `kern.serverperfmode` of the device tree. The source
of macOS 26, `xnu-12377.121.6`, does the same.

With the argument and 16 GB or more, the kernel takes a scale: the memory
divided by 8 GB, at most 16. It sets `kern.maxproc` to 2500 times the scale, and
`kern.maxprocperuid` to three quarters of that. It sets `kern.maxfiles` and
`kern.maxvnodes` to 150000 times the scale, and `kern.maxfilesperproc` to half of
that. It sets `kern.ipc.somaxconn` to 512 times the scale up to a scale of 4, and
to 2048 above it. The script reads the values of 64 GB: 20000, 15000, 1200000,
1200000, 600000 and 2048.

The same source sets `net.inet.tcp.autorcvbufmax` and
`net.inet.tcp.autosndbufmax` to 8 MB in place of 4 MB, on a Mac with 4 GB or
more. On a Mac with 32 GB or more, it sets `vm.global_user_wire_limit`, the
memory that `mlock` can lock, to 95% of the memory. It sizes the hash table of
the packet scheduler `fq_codel` at 65536 entries in place of 256. It stops the
kernel from migrating timers to another CPU, and turns the queue of long-term
timers off.

The source of macOS 26 has two more settings, which that of macOS 15.6 lacks.
From macOS 26.0, the argument sets `mbuf_limit` to 0, as the boot argument of
that name can: the kernel then puts no limit on the number of its network
buffers. From macOS 26.2, it also sets `net.inet.tcp.syncookie` to 1 in place of
0: the kernel then uses SYN cookies when the backlog of a socket is full.

On macOS 27.3.1, a laptop with 128 GB and no argument read 128 for
`kern.ipc.somaxconn`. It read 1 for `net.inet.tcp.syncookie`, so that version
uses SYN cookies without the argument. It read 116823110451 for
`vm.global_user_wire_limit`, which is 85% of its memory. `sysctl -d` printed no
description for `kern.serverperfmode`, which the source of macOS 15.6 declares
read-only. The docstring of `inframac/ops/sysctl.py` gives the other limits with
no argument. No test set the argument.

Apple documents `BootPreference` for the laptops with Apple silicon, from macOS
15: `%00` keeps the Mac off when its lid opens or when it gets power, `%01` only
when its lid opens, and `%02` only when it gets power. `nvram -d BootPreference`
deletes the variable, and the Mac starts on both again. Reports say that a press
of a key or of the trackpad still starts the Mac. On a laptop under macOS
27.3.1, `auto-boot` read `true`. A report says not to write `auto-boot` on Apple
silicon: a Mac that then does not start needs a restore in DFU mode. On an
Intel MacBook Pro from 2016 on, reports set `AutoBoot` to `%00` to keep the Mac
off at lid open, and set it back to `%03`. A setup guide of 2023 sets it the
same way, and names no model of Mac. On a laptop with Apple silicon under
macOS 27.3.1, neither `AutoBoot` nor `BootPreference` was set: no test checked
whether such a Mac reads `AutoBoot`.

The readme of a setup script of 2020 starts macOS Recovery from Terminal with
`sudo nvram "recovery-boot-mode=unused"`, then `sudo reboot recovery`. On macOS
27.3.1, the usage text of `reboot` reads `usage: reboot [-lNnq]`, and its binary
carries no `recovery`. On a laptop with Apple silicon under that version,
`recovery-boot-mode` was not set: no test checked the command.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, ClassVar, Final

from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


NVRAM: Final = "/usr/sbin/nvram"

NAME_RE: Final = re.compile(r"[^-=][^=]*")
"""The name of a variable: `nvram` reads a first hyphen as an option, like `-c`,
which deletes every variable, and an equals sign as the value to write."""

NOT_SET: Final = "data was not found"
"""The answer of `nvram` for a variable that is not set."""


def parse_value(name: str, output: str) -> str | None:
    """The value of `name` in what `nvram {name}` printed, or `None` if it holds none."""
    found, tab, value = output.rstrip("\n").partition("\t")
    if not tab or found != name:
        return None
    return value


def _read(scope: Scope, records: Sequence[NvramRecord]) -> None:
    """Read the variable of each record, in one round trip.

    The fact of each variable is a pair: its value, or `None` when it is not
    set, then an error note, or `None`.
    """
    missing = [
        record for record in records if not scope.facts.known(("nvram", record.name))
    ]
    if not missing:
        return
    results = scope.target.run_batch([(NVRAM, record.name) for record in missing])
    for record, result in zip(missing, results, strict=True):
        output = f"{result.stdout} {result.stderr}"
        if result.ok:
            value = parse_value(record.name, result.stdout)
            note = (
                None
                if value is not None
                else f"Cannot read the answer of nvram: {result.stdout.strip()[:200]}"
            )
            fact = (value, note)
        elif NOT_SET in output:
            fact = (None, None)
        else:
            shown = " ".join(output.split())[:200]
            note = f"nvram {record.name} exited with {result.returncode}: {shown}"
            fact = (None, note)
        scope.facts.store(("nvram", record.name), fact)


@dataclass(frozen=True, kw_only=True)
class NvramRecord(Record):
    """A variable of the firmware, which lasts across restarts."""

    kind: ClassVar[str] = "nvram"

    name: str
    """The name of the variable, like `StartupMute`."""

    value: str
    """The value of the variable, as `nvram` prints it, like `%01`."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if not NAME_RE.fullmatch(self.name):
            msg = f"name {self.name!r} is not a variable of NVRAM."
            raise ValueError(msg)
        if not isinstance(self.value, str):
            msg = f"value takes a string, as nvram prints it, not {self.value!r}."
            raise TypeError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("nvram", self.name)

    @property
    def id(self) -> str:
        return f"nvram:{self.name}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read every variable of `records` in one round trip."""
        _read(scope, [record for record in records if isinstance(record, NvramRecord)])

    def resolve(self, scope: Scope) -> Outcome:
        planned = scope.facts.planned.get(("nvram", self.name))
        if planned is not None:
            current, note = planned, None
        else:
            _read(scope, [self])
            current, note = scope.facts.value(
                ("nvram", self.name), lambda: (None, None)
            )
        if note is not None:
            return scope.outcome(self, Status.ERROR, note=note)
        if current == self.value:
            return scope.outcome(self, Status.OK, current=current, desired=self.value)
        scope.facts.planned[("nvram", self.name)] = self.value
        return scope.outcome(
            self,
            Status.CHANGE,
            current=current if current is not None else "(not set)",
            desired=self.value,
            steps=(Step((NVRAM, f"{self.name}={self.value}"), root=True),),
        )
