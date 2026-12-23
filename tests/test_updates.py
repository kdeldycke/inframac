"""Updates by hand, against a Mac in memory."""

from __future__ import annotations

import socket

import pytest

from inframac.cli.main import inframac
from inframac.inventory import Account, Machine, Unlock
from inframac.ops import updates
from inframac.secrets import SecretReference

from .fake_mac import FakeMac
from .test_cli import inventory  # noqa: F401

LISTING = [
    "Software Update found the following new or updated software:\n",
    "* Label: macOS Orchard 27.3-26D50\n",
    (
        "\tTitle: macOS Orchard 27.3, Version: 27.3, Size: 3504562KiB, Recommended:"
        " YES, Action: restart, \n"
    ),
    "* Label: Command Line Tools for Xcode-27.3\n",
    (
        "\tTitle: Command Line Tools for Xcode, Version: 27.3, Size: 853459KiB,"
        " Recommended: YES, \n"
    ),
]


def test_parse_list_reads_each_update_and_its_restart():
    assert updates.parse_list("".join(LISTING)) == [
        updates.Update("macOS", "macOS Orchard 27.3-26D50", "27.3", restart=True),
        updates.Update(
            "macOS", "Command Line Tools for Xcode-27.3", "27.3", restart=False
        ),
    ]
    assert updates.parse_list("No new software available.\n") == []


@pytest.mark.parametrize(
    ("versions", "expected"),
    [((5377, 5378), "5378"), ((5378, 5378), None), ((5379, 5378), None)],
)
def test_parse_xprotect_offers_only_a_newer_version(versions, expected):
    installed, available = versions
    update = updates.parse_xprotect(
        f"Version: {installed} Installed: 2026-12-04\n",
        f"Current update: date: 2026-11-20 version: {available}\n",
    )
    assert (update.version if update else None) == expected


def test_a_run_wakes_the_daemons_that_are_off_then_turns_them_off_again():
    mac = FakeMac(disabled={"com.apple.cloudd": True, "com.apple.mobileassetd": False})
    mac.loaded = {"com.apple.mobileassetd"}
    asleep = updates.asleep(mac)
    assert asleep == ["com.apple.cloudd"]
    updates.wake(mac, asleep)
    assert "com.apple.cloudd" in mac.loaded
    assert mac.disabled["com.apple.cloudd"] is False
    updates.rest(mac, asleep)
    assert "com.apple.cloudd" not in mac.loaded
    assert mac.disabled["com.apple.cloudd"] is True


def test_asleep_reads_a_registered_daemon_that_is_not_running():
    report = (
        "system/com.apple.cloudd = {\n"
        "\tstate = not running\n"
        "\tresource = {\n"
        "\t\tstate = active\n"
        "\t}\n"
        "}\n"
    )
    mac = FakeMac(
        disabled={"com.apple.cloudd": True, "com.apple.mobileassetd": False},
        loaded={"com.apple.mobileassetd"},
        outputs={("/bin/launchctl", "print", "system/com.apple.cloudd"): (0, report)},
    )
    assert updates.asleep(mac) == ["com.apple.cloudd"]


def test_install_updates_xprotect_then_macos_with_the_password_on_stdin():
    mac = FakeMac(software=LISTING, xprotect=(5377, 5378))
    found = updates.pending(mac)
    assert [update.kind for update in found] == ["macOS", "macOS", "XProtect"]
    updates.install(mac, found, "alice", "pear-tart-42")
    assert mac.xprotect == (5378, 5378)
    ((argv, stdin),) = mac.installs
    assert argv[1:] == (
        "--install",
        "--all",
        "--restart",
        "--user",
        "alice",
        "--stdinpass",
    )
    assert stdin == "pear-tart-42\n"
    assert updates.pending(mac) == []


def test_an_update_without_a_restart_needs_no_password():
    mac = FakeMac(software=LISTING[:1] + LISTING[3:])
    updates.install(mac, updates.pending(mac), "alice", None)
    ((argv, stdin),) = mac.installs
    assert argv[1:] == ("--install", "--all")
    assert stdin is None


def test_an_update_that_restarts_needs_a_password():
    mac = FakeMac(software=LISTING)
    with pytest.raises(ValueError, match="Name the password of alice"):
        updates.install(mac, updates.pending(mac), "alice", None)
    assert not mac.installs


def test_install_refuses_a_restart_that_the_unlock_cannot_follow(
    invoke,
    inventory,  # noqa: F811
    monkeypatch,
):
    """The refusal comes before `softwareupdate`, and the woken daemons go off."""
    (inventory / "orchard.toml").write_text(
        'host = "orchard"\nroles = ["server"]\n\n[unlock]\nhost = "orchard-unlock"\n'
        'password = "keychain:orchard-fv"\n',
        encoding="UTF-8",
    )
    asleep = dict.fromkeys(updates.UPDATE_SERVICES, True)
    mac = FakeMac(software=LISTING, disabled=dict(asleep))
    monkeypatch.setattr(
        "inframac.cli.machines.make_target", lambda *args, **kwargs: mac
    )
    with socket.create_server(("127.0.0.1", 0)) as server:
        closed = server.getsockname()[:2]
    monkeypatch.setattr("inframac.ops.filevault.ssh_address", lambda _: closed)
    result = invoke(inframac, "update", "--install", "orchard")
    assert result.exit_code == 1
    assert "would keep the Mac locked" in result.stderr
    assert not mac.installs
    assert mac.disabled == asleep
    assert not mac.loaded


def test_install_reports_a_failed_update_that_would_restart(
    invoke,
    inventory,  # noqa: F811
    monkeypatch,
):
    """No restart follows the failure, so the run waits for none."""
    (inventory / "orchard.toml").write_text(
        'host = "orchard"\nroles = ["server"]\n\n[unlock]\nhost = "orchard-unlock"\n'
        'password = "keychain:orchard-fv"\n',
        encoding="UTF-8",
    )
    asleep = dict.fromkeys(updates.UPDATE_SERVICES, True)
    install = (
        updates.SOFTWAREUPDATE,
        "--install",
        "--all",
        "--restart",
        "--user",
        "alice",
        "--stdinpass",
    )
    mac = FakeMac(
        software=LISTING,
        disabled=dict(asleep),
        outputs={install: (1, "Failed to personalize the software update.\n")},
    )
    monkeypatch.setattr(
        "inframac.cli.machines.make_target", lambda *args, **kwargs: mac
    )
    monkeypatch.setattr(SecretReference, "reveal", lambda reference: "apple")
    waits = []
    monkeypatch.setattr(
        "inframac.cli.machines.come_back", lambda *args: waits.append(args)
    )
    with socket.create_server(("127.0.0.1", 0)) as server:
        monkeypatch.setattr(
            "inframac.ops.filevault.ssh_address", lambda _: server.getsockname()[:2]
        )
        result = invoke(inframac, "update", "--install", "orchard")
    assert result.exit_code == 1
    assert "Failed to personalize the software update." in result.stderr
    assert "restarts to install the update" not in result.stderr
    assert not waits
    assert mac.disabled == asleep
    assert not mac.loaded


@pytest.mark.parametrize(
    ("accounts", "unlock", "service"),
    [
        (
            (Account("alice", ("admin",), SecretReference("orchard-alice")),),
            None,
            "orchard-alice",
        ),
        (
            (Account("alice", ("admin",)),),
            Unlock("orchard-unlock", SecretReference("orchard-fv")),
            "orchard-fv",
        ),
    ],
)
def test_the_owner_password_comes_from_the_account_or_the_unlock_table(
    monkeypatch, accounts, unlock, service
):
    monkeypatch.setattr(SecretReference, "reveal", lambda reference: reference.service)
    machine = Machine("orchard", ("server",), "ssh", "orchard", accounts, unlock)
    assert updates.owner_password(machine, "alice") == service


def test_the_owner_password_must_be_named():
    machine = Machine(
        "orchard", ("server",), "ssh", "orchard", (Account("alice", ("admin",)),)
    )
    with pytest.raises(LookupError, match="Name the password of alice"):
        updates.owner_password(machine, "alice")
