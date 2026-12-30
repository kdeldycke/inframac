"""Sysctl records: a kernel setting, set now and at each startup.

```{code-block} toml
[[sysctl]]
name = "iogpu.wired_limit_mb"
value = 28672
roles = ["server"]
```

A setting that `sysctl -w` makes lasts until the next restart, so the record
also writes a LaunchDaemon that sets it again at each startup. On macOS 27.3.1
with SIP on, the startup also set the names that `/etc/sysctl.conf` listed:
`net.inet.tcp.delayed_ack`, a name of the kernel, read 2 in place of 3, and
`iogpu.wired_lwm_mb`, which the kernel extension `IOGPUFamily` adds, read 64 in
place of 0. The facts are the
value that `sysctl -n` reads and the content of that LaunchDaemon, read in one
round trip. A change sets the value, then writes the LaunchDaemon through a
checked temporary file, as root.

The kernel of macOS 27.2.1 lacks some names that setup scripts set:
`vm.swappiness`, which comes from Linux, `kern.sched.rt_max_pct`,
`kern.sched.rt_max_quantum` and `net.inet.tcp.nagle_enable`. `sysctl` answers
`sysctl: unknown oid 'vm.swappiness'` for the first. With no setting of its own,
a Mac with 128 GB under macOS 27.2.1 has a `kern.maxfiles` of 491520 and a
`kern.maxfilesperproc` of 245760: a record with a lower value shrinks them.

On macOS 27.3.1, `sysctl` also answers `unknown oid` for `net.inet.icmp.icmplim`
and `net.inet.tcp.tcp_keepalive`. On a Mac with 128 GB under that version,
`kern.maxproc` read 16000, `kern.maxprocperuid` 10666 and `kern.maxvnodes`
263168. A report on the source of the kernel says how it sizes these limits by
the memory, up to 64 GB. From 8 GB, it allows 1000 processes for each 4 GB, and
two thirds of them to one user. From 12 GB, it allows 30720 open files for each
4 GB, and half of them to one process. `kern.maxvnodes` stops at 263168, the
value of 16 GB. The values read match. The same report says that on Apple
silicon, a write of a `kern.maxproc` above that value fails with `EINVAL`, and
that `kern.ipc.nmbclusters` is read-only: only the boot argument `ncl` sets it.
The boot argument `serverperfmode` sets higher limits on a Mac with 16 GB or
more: see `inframac/ops/nvram.py`.

An audit tool of 2026 compares names of the kernels of BSD with values of its
own. On macOS 27.3.1, `sysctl` answers `unknown oid` for 14 of them, like
`security.bsd.see_other_uids`, `security.bsd.hardlink_check_uid`,
`net.inet.ip.random_id`, `net.inet.tcp.nolocaltimewait` and
`hw.kbd.keymap_restrict_change`. On a laptop under that version,
`net.inet.tcp.drop_synfin`, `net.inet.ip.check_interface`,
`net.inet.ip.redirect`, `net.inet6.ip6.redirect`,
`net.inet.icmp.drop_redirect`, `net.inet6.icmp6.rediraccept` and
`net.inet.icmp.bmcastecho` read 1, and `net.inet.ip.sourceroute`,
`net.inet.ip.accept_sourceroute`, `net.inet.icmp.timestamp` and
`kern.sugid_coredump` read 0. The notes of `com.apple.alf` give
`net.inet.tcp.blackhole` and `net.inet.udp.blackhole` with stealth mode on.

Setup scripts also raise the limit of open files with a LaunchDaemon that runs
`launchctl limit maxfiles {soft} {hard}`. A report on the source of `launchd`
842 says that `launchd` sets `kern.maxfilesperproc` to the soft limit and
`kern.maxfiles` to the hard limit, and refuses `unlimited` for them. On macOS
27.3.1, `launchctl limit maxfiles` printed 256 and `unlimited`, the limits of
`launchd` itself, while a Mac with 32 GB read a `kern.maxfiles` of 245760 and a
`kern.maxfilesperproc` of 122880. With SIP off, `launchctl limit maxfiles 256
unlimited` exited with 0 and set `kern.maxfilesperproc` to 256 and
`kern.maxfiles` to 2147483647: the first part of the report held, the second
did not. `launchctl limit maxfiles` still printed 256 and `unlimited`. Then the
`UserEventAgent` of root failed to watch a path, with
`errno = 24 (Too many open files)`. So a record must not run the command with
the limits that `launchctl limit maxfiles` prints. A report says
that on macOS 26, with SIP on, the command fails with
`Operation not permitted while System Integrity Protection is engaged`. On macOS
27.3.1 with SIP on, it exited with 0, set `kern.maxfiles` to 2147483647, and left
`kern.maxfilesperproc` as it was. With `csrutil enable --without fs`, it set
both, as with SIP off. A setup
script of December 2025 runs `launchctl limit maxfiles 65536 65536` from a
LaunchAgent of the account instead, at each login: no test checked whether an
agent, which does not run as root, raises the limit. A setup of 2026 says that
an app started from the Dock gets a soft limit of 256 open files, and that such
an app uses them up when it starts two `git` commands for each of a few hundred
repositories at once.

A setup script of 2020 also runs `launchctl limit maxproc 2048 2048` from a
second LaunchDaemon, and `ulimit -n 200000` and `ulimit -u 2048` in the startup
files of the shell. On a Mac with 128 GB under macOS 27.3.1,
`launchctl limit maxproc` printed 10666 and 16000, the values of
`kern.maxprocperuid` and `kern.maxproc`: a limit of 2048 is lower than both.

On macOS 27.3.1, the manual page of `launchd.plist` says that `NumberOfFiles`
in the `SoftResourceLimits` of a daemon of the whole system also sets
`kern.maxfiles`, and that the same key in its `HardResourceLimits` sets
`kern.maxfilesperproc`: the reverse of what `launchctl limit maxfiles` did
above. It says the same of `NumberOfProcesses`, for `kern.maxproc` and
`kern.maxprocperuid`. On that version, 9 daemons of macOS set `NumberOfFiles`,
from 512 to 10240. `launchctl print` showed `maxfiles (soft) => 512` and
`maxfiles (hard) => 512` for `com.apple.cfprefsd.xpc.daemon`, which ran, while
a Mac with 128 GB read a `kern.maxfiles` of 491520 and a `kern.maxfilesperproc`
of 245760, as with no setting of its own. No test checked whether a daemon with
a higher value raises them.

A `.bash_profile` for macOS 11 runs `ulimit -n 65536 65536`. On macOS 27.3.1,
`/bin/bash` 3.2.57 took the first value and ignored the second. With no `-S`
or `-H`, its `ulimit` set both the soft and the hard limit: the hard limit went
from `unlimited` to 65536, and a later `ulimit -n 70000` in that shell failed
with `ulimit: open files: cannot modify limit: Operation not permitted`. zsh 5.9
set the soft limit alone, and so did `ulimit -S -n 65536` in bash.

A dotfiles repository of 2026 runs `ulimit -n unlimited` from the startup files
of zsh. On macOS 27.3.1, from a soft limit of 256, that command exited with 0 in
zsh 5.9 and in `/bin/bash` 3.2.57. `ulimit -n` then printed `unlimited`, but
the kernel still capped the descriptors of the process at
`kern.maxfilesperproc`. With that name at 245760, `getdtablesize` returned
245760, `dup2` to the descriptor 245759 worked, and `dup2` to 245760 failed
with `Bad file descriptor`. `sysconf(_SC_OPEN_MAX)` returned
9223372036854775807.

A report on macOS 10.10 runs `launchctl limit core 0` to turn the core dumps
off. On macOS 27.3.1, `launchctl limit core` printed 0 and `unlimited`, and
`kern.coredump` read 1, with `kern.corefile` at `/cores/core.%P`. So the kernel
writes a core file only for a process that raises its own soft limit, like a
process started from a shell after `ulimit -c unlimited`.

A setup of 2026 runs `ulimit -s unlimited` from its `.zshrc`. On macOS 27.3.1,
`launchctl limit stack` printed 8372224 and 67092480, so a shell starts with a
stack limit of 8176 KB, and can raise it to 65520 KB at most. In zsh 5.9,
`ulimit -s unlimited` exited with 0 and set the limit to 65520 KB. In
`/bin/bash` 3.2.57, it failed with
`ulimit: stack size: cannot modify limit: Operation not permitted`. The same
setup links its C++ programs with `-Wl,-stack_size,0x10000000`. The manual page
of `ld` says that this option sets the largest stack of the main thread, 8 MB
by default. On macOS 27.3.1, such a program carried a `stacksize` of 268435456
in its `LC_MAIN` load command, which `otool -l` shows, and used 200 MiB of
stack, while `getrlimit` in it still read the limits of the shell.

Setup scripts also set `net.inet.tcp.delayed_ack` to 0. On macOS 27.3.1, it is
3 by default, and `sysctl -d` describes it as
`Delay ACK to try and piggyback it onto a data packet`. A server setup script
for macOS 15.7.3 gives the meaning of each value, from the source of the kernel.
With 0, the kernel sends each ACK at once, and with 1, it delays the ACKs. With
2, it delays them too, but not for a segment with the PUSH flag. With 3, it
adapts the delay to each connection, with stretch ACKs. The script adds that
Apple does not document these values: no test checked them.

The same script sets the TCP buffers and the window with
`net.inet.tcp.sendspace`, `net.inet.tcp.recvspace`,
`net.inet.tcp.autorcvbufmax`, `net.inet.tcp.autosndbufmax`,
`kern.ipc.maxsockbuf`, `net.inet.tcp.mssdflt`, `net.inet.tcp.win_scale_factor`,
`net.inet.tcp.slowstart_flightsize` and
`net.inet.tcp.local_slowstart_flightsize`. It also sets `net.inet.tcp.sack` and
`net.inet.tcp.always_keepalive`. It says that larger buffers keep more data in
flight on a fast network: no test checked it on a Mac.

On macOS 27.3.1, a laptop with 128 GB read 131072 for `net.inet.tcp.sendspace`
and `net.inet.tcp.recvspace`, and 4194304 for `net.inet.tcp.autorcvbufmax` and
`net.inet.tcp.autosndbufmax`. It read 8388608 for `kern.ipc.maxsockbuf`, 512 for
`net.inet.tcp.mssdflt`, 3 for `net.inet.tcp.win_scale_factor` and 8 for
`net.inet.tcp.local_slowstart_flightsize`. It read 1 for `net.inet.tcp.sack` and
0 for `net.inet.tcp.always_keepalive`. `sysctl -d` describes
`net.inet.tcp.sendspace` as `Maximum outgoing TCP datagram size`,
`net.inet.tcp.recvspace` as `Maximum incoming TCP datagram size` and
`net.inet.tcp.autosndbufmax` as `Maximum send socket buffer size`.

The script lists the defaults of macOS 15.6. They match these values for
`net.inet.tcp.mssdflt`, `net.inet.tcp.autorcvbufmax`,
`net.inet.tcp.autosndbufmax` and `net.inet.tcp.always_keepalive`. The script
gives 131702 for `net.inet.tcp.sendspace` and `net.inet.tcp.recvspace`, where an
earlier version of it gave 131072. It gives 4 for
`net.inet.tcp.local_slowstart_flightsize`, a name that `sysctl` reads but that
`sysctl -a` does not list. It gives 1 for `net.inet.tcp.slowstart_flightsize`,
for which `sysctl` answers `unknown oid` on macOS 27.3.1. On the Mac of the
script, under macOS 15.7.3, `kern.ipc.maxsockbuf` read 8388608 too.

On macOS 15.7.3 and on macOS 27.3.1, `sysctl` answers
`sysctl: unknown oid 'net.inet.tcp.rfc1323'`. The script says that OS X 10.11
removed that name. It adds that the kernel turns window scaling and timestamps
on with no setting: no test checked either claim. On macOS 27.3.1, the only
names of `net.inet.tcp` that start with `rfc` are `rfc3465` and `rfc3465_lim2`.
`net.inet.tcp.randomize_timestamps` read 1, which `sysctl -d` describes as
`Randomize TCP timestamps to prevent tracking (on: 1, off: 0)`.

A setup script of 2025 sets `net.inet.tcp.msl` to 2000, so that a closed TCP
connection leaves `TIME_WAIT` sooner: it stays there for twice that time. On
macOS 27.3.1, it is 15000 by default, in milliseconds, and `sysctl -d`
describes it as `Maximum segment lifetime`.

A dotfiles repository of 2026 sets `net.local.stream.sendspace` and
`net.local.stream.recvspace` to 65536, with a LaunchDaemon. They are the
sizes, in bytes, of the send and receive buffers of a stream socket of the
UNIX domain. The repository reports a hang of WezTerm
`20260117-154428-05343b38`. A new window attached to its mux server, which
held 17 panes, and showed each pane empty. The window sent about 10.7 KB of
requests while the server sent the contents of the panes. Each side finished a
write before it read again, so with both buffers full, each one waited on the
other. `netstat -f unix -n` showed 8145 bytes not read on the socket of the
window, and 7560 on the one of the server. The repository adds that a new
value applies only to the sockets that open after it. On a laptop under macOS
27.3.1, the two names read 8192, `net.local.dgram.recvspace` read 4096 and
`net.local.dgram.maxdgram` 2048. `sysctl -d` describes none of the four. No
test checked the hang.

Setup scripts also write `network_enable-l4s` to the global domain, to turn L4S
on. No system binary of macOS 27.3.1 carries that key: the shared cache carries
`network_enable_l4s`. On that version, `net.inet.tcp.l4s` reads 0, which
`sysctl -d` describes as `System L4S mode (0: disable, 1: enable L4S`, and
`net.classq.fq_codel.enable_l4s` reads 1.

Setup scripts also add a line like `kern.maxfiles=65536` to `/etc/sysctl.conf`.
On macOS 27.3.1, the manual page of `sysctl.conf` says that the system reads
this file when it goes into multi-user mode, maybe too early for a setting that
a kernel extension adds. The binary of `launchd` carries the path of the file.

`kern.memorypressure_manual_trigger` is a trigger, not a setting. On macOS
27.3.1, it reads 0, and the manual page of `memory_pressure` says that its `-S`
option holds the system at a simulated level of memory pressure for a time. A
report says that `-S` writes this name as root, and that the kernel stops its
own handling of memory pressure until a second write sets the level back to
normal. So a record must not set it.

`kern.memorystatus_vm_pressure_level` reads the level of memory pressure. On
macOS 27.3.1, `sysctl -a` does not list this name, but `sysctl` reads it by
name. It read 1, and `kern.memorystatus_level` read 92, the same number as the
free percentage that `memory_pressure -Q` printed. A report says that the level
is 1 for normal, 2 for warning and 4 for critical. The same report says that
the memory pressure graph of Activity Monitor follows it.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass
from secrets import token_hex
from typing import Any, ClassVar, Final
from xml.sax.saxutils import escape

from ..engine.plan import Status, Step
from ..engine.records import Record
from .files import CAT, WRITE_SCRIPT

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..engine.plan import Outcome, Scope


SYSCTL: Final = "/usr/sbin/sysctl"
PLUTIL: Final = "/usr/bin/plutil"

DAEMONS: Final = "/Library/LaunchDaemons"
"""The folder of the LaunchDaemons, which launchd loads at each startup."""

LABEL_PREFIX: Final = "inframac.sysctl."
"""The start of the label of each LaunchDaemon, which the name of its setting ends."""


def daemon_path(name: str) -> str:
    """The LaunchDaemon that sets the setting `name` at each startup."""
    return f"{DAEMONS}/{LABEL_PREFIX}{name}.plist"


def daemon(name: str, value: str) -> str:
    """The property list of the LaunchDaemon that sets `name` to `value`."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"'
        ' "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n'
        "<dict>\n"
        "    <key>Label</key>\n"
        f"    <string>{escape(LABEL_PREFIX + name)}</string>\n"
        "    <key>ProgramArguments</key>\n"
        "    <array>\n"
        f"        <string>{SYSCTL}</string>\n"
        f"        <string>{escape(f'{name}={value}')}</string>\n"
        "    </array>\n"
        "    <key>RunAtLoad</key>\n"
        "    <true/>\n"
        "</dict>\n"
        "</plist>\n"
    )


def _read(scope: Scope, records: Sequence[SysctlRecord]) -> None:
    """Read the value and the LaunchDaemon of each record, in one round trip."""
    missing = [
        record for record in records if not scope.facts.known(("sysctl", record.name))
    ]
    if not missing:
        return
    commands: list[tuple[str, ...]] = []
    for record in missing:
        commands.extend((
            (SYSCTL, "-n", record.name),
            (CAT, daemon_path(record.name)),
        ))
    results = scope.target.run_batch(commands)
    for index, record in enumerate(missing):
        value, content = results[2 * index], results[2 * index + 1]
        scope.facts.store(
            ("sysctl", record.name),
            (
                value.stdout.strip() if value.ok else None,
                content.stdout if content.ok else None,
            ),
        )


@dataclass(frozen=True, kw_only=True)
class SysctlRecord(Record):
    """A kernel setting, now and at each startup."""

    kind: ClassVar[str] = "sysctl"

    name: str
    """The name of the setting, like `iogpu.wired_limit_mb`."""

    value: int | str
    """The value of the setting."""

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("sysctl", self.name)

    @property
    def id(self) -> str:
        return f"sysctl:{self.name}"

    @classmethod
    def prefetch(cls, scope: Scope, records: Sequence[Record]) -> None:
        """Read every setting of `records` in one round trip."""
        _read(scope, [record for record in records if isinstance(record, SysctlRecord)])

    def resolve(self, scope: Scope) -> Outcome:
        value = str(self.value)
        expected = daemon(self.name, value)
        planned = scope.facts.planned.get(("sysctl", self.name))
        if planned is not None:
            current, content = planned
        else:
            _read(scope, [self])
            current, content = scope.facts.value(
                ("sysctl", self.name), lambda: (None, None)
            )
        at_startup = content == expected
        if current == value and at_startup:
            return scope.outcome(self, Status.OK, current=value, desired=value)
        shown = current if current is not None else "(unknown)"
        if not at_startup:
            shown += ", not at startup"
        steps: tuple[Step, ...] = ()
        if current != value:
            steps += (Step((SYSCTL, "-w", f"{self.name}={value}"), root=True),)
        if not at_startup:
            path = daemon_path(self.name)
            folder, name = posixpath.split(path)
            temporary = f"{folder}/.{name}.inframac-{token_hex(4)}"
            steps += (
                Step(
                    (
                        "/bin/sh",
                        "-c",
                        WRITE_SCRIPT,
                        "inframac",
                        temporary,
                        path,
                        "644",
                        "root:wheel",
                        PLUTIL,
                        "-lint",
                        temporary,
                    ),
                    root=True,
                    input=expected,
                ),
            )
        scope.facts.planned[("sysctl", self.name)] = (value, expected)
        return scope.outcome(
            self, Status.CHANGE, current=shown, desired=value, steps=steps
        )
