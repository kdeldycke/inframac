"""The versions of inframatic and of the tools that it calls."""

from __future__ import annotations

from inframatic.cli.main import inframatic
from inframatic.engine.facts import MPM
from inframatic.ops.network import TAILSCALE
from inframatic.ops.packages import BREW
from inframatic.ops.versions import ABSENT, read, runtime

from .fake_mac import FakeMac
from .test_cli import inventory  # noqa: F401

TOOLS = {
    ("/usr/bin/sw_vers",): (
        0,
        "ProductName:\t\tmacOS\nProductVersion:\t\t27.2.1\nBuildVersion:\t\t26B131\n",
    ),
    ("/usr/bin/uname", "-m"): (0, "arm64\n"),
    ("/usr/bin/ssh", "-V"): (0, "OpenSSH_10.5p1, LibreSSL 3.3.6\n"),
    ("/usr/bin/sudo", "-V"): (
        0,
        "Sudo version 1.9.17p2\nSudoers policy plugin version 1.9.17p2\n",
    ),
    ("/usr/sbin/pkgutil", "--pkg-info=com.apple.pkg.CLTools_Executables"): (
        1,
        "No receipt for 'com.apple.pkg.CLTools_Executables' found at '/'.\n",
    ),
    (BREW, "--version"): (0, "Homebrew 7.0.19\n"),
    (MPM, "--version"): (2, "Error: /Users/alice/.config is broken\n"),
    (TAILSCALE, "version"): (127, f"sh: {TAILSCALE}: No such file or directory\n"),
}


def test_read_parses_each_version_and_names_what_is_missing():
    assert read(FakeMac(outputs=TOOLS)) == {
        "macOS": "27.2.1 (26B131)",
        "Architecture": "arm64",
        "OpenSSH": "OpenSSH_10.5p1, LibreSSL 3.3.6",
        "sudo": "1.9.17p2",
        "Command Line Tools": ABSENT,
        "Homebrew": "7.0.19",
        "mpm": "exit code 2",
        "Tailscale": ABSENT,
    }


def test_read_takes_one_round_trip():
    mac = FakeMac(outputs=TOOLS)
    read(mac)
    assert mac.round_trips == 1


def test_runtime_lists_inframatic_python_and_its_dependencies():
    names = [name for name, _ in runtime("1.2.3")]
    assert names[:2] == ["inframatic", "Python"]
    assert "click-extra" in names
    assert ("inframatic", "1.2.3") in runtime("1.2.3")


def test_versions_compares_the_controller_and_a_machine(
    invoke,
    inventory,  # noqa: F811
    monkeypatch,
):
    """The table names neither the machine nor its account."""
    controller = FakeMac(machine="desk", outputs=TOOLS)
    machine = FakeMac(machine="desk", outputs={**TOOLS, (BREW, "--version"): (127, "")})
    monkeypatch.setattr(
        "inframatic.cli.machines.LocalTarget", lambda *args, **kwargs: controller
    )
    monkeypatch.setattr(
        "inframatic.cli.machines.make_target", lambda *args, **kwargs: machine
    )
    result = invoke(inframatic, "--table-format", "github", "versions", "desk")
    assert result.exit_code == 0, result.stderr
    assert "| Tool " in result.stdout
    assert "| Homebrew           | 7.0.19" in result.stdout
    assert "absent" in result.stdout
    for private in ("desk", "alice", "/Users"):
        assert private not in result.stdout
