"""The guests of a server: the account block of the machine file, the lock of an
account, its SSH keys, its share, the signature of its devices, and the
`account` commands that tie them together."""

from __future__ import annotations

import json
import time
from dataclasses import replace

import pytest

from inframac.cli.accounts import PASSWORD_MAX_BYTES, guest_message
from inframac.cli.main import inframac
from inframac.engine.plan import Status
from inframac.engine.records import RecordError, load_records
from inframac.engine.run import (
    RECORD_KINDS,
    RunOptions,
    bundled_roles,
    for_account,
    run_machine,
)
from inframac.inventory import (
    Account,
    AccountBlock,
    InventoryError,
    Machine,
    hand_written,
    parse_machine,
    read_block,
    with_block,
    write_block,
)
from inframac.ops import tailnet
from inframac.ops.accounts import FIRST_UID, SYSADMINCTL
from inframac.ops.tailnet import CONTROLLER_TAILSCALE, CURL, TailnetError
from inframac.secrets import SecretReference
from inframac.transport.base import CommandResult

from .fake_mac import FakeMac

KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOrangeTreeInTheGardenOfTheBakery00000000"
    " bob@laptop"
)
NODE = "nodekey:" + "ab" * 32
ROTATION = "tlpub:" + "cd" * 32
NO_SESSION = {
    ("/bin/launchctl", "bootout", "gui/501"): (
        112,
        "Could not find domain for user gui: 501\n",
    )
}
"""What `launchctl bootout gui/501` answered on macOS 27.3.1 for an account with
no session since the last restart."""

ORCHARD = """\
roles = ["server"]
host = "orchard-mac"

# The owner of the machine.
[[accounts]]
name = "alice"
roles = ["admin"]
"""


def block(**changes) -> AccountBlock:
    return replace(
        AccountBlock(
            name="bob",
            roles=("guest",),
            machine_roles=("server",),
            full_name="Bob Apple",
            ssh_keys=(KEY,),
            services=("remote-login", "screen-sharing"),
            share="bob@example.com",
            node_keys=((NODE, ROTATION),),
        ),
        **changes,
    )


def records(text: str):
    return load_records([("test.toml", text)], RECORD_KINDS)


# The block of the machine file.


def test_a_block_reads_back_as_written():
    text = with_block(ORCHARD, "bob", block())
    assert text.startswith(ORCHARD)
    assert read_block(text, "bob") == block()
    machine = parse_machine("orchard", text)
    assert machine.accounts[1] == Account(
        "bob", ("guest",), None, "Bob Apple", (KEY,), False
    )
    assert [table["service"] for table in machine.records["remote-access-account"]] == [
        "remote-login",
        "screen-sharing",
    ]
    assert machine.records["tailnet-lock-node"] == [
        {
            "account": "bob",
            "node-key": NODE,
            "rotation-key": ROTATION,
            "roles": ["server"],
        }
    ]


def test_a_locked_block_keeps_the_account_out_of_its_access_lists():
    text = with_block(ORCHARD, "bob", block(locked=True))
    machine = parse_machine("orchard", text)
    assert machine.accounts[1].locked
    assert {table["allowed"] for table in machine.records["remote-access-account"]} == {
        False
    }


def test_a_new_block_replaces_the_old_one_and_keeps_the_rest_of_the_file():
    first = with_block(ORCHARD + "\n# Tea at four.\n", "bob", block())
    second = with_block(first, "bob", block(full_name="Robert Apple"))
    assert second.count("# >>> inframac account bob") == 1
    assert '"Robert Apple"' in second
    assert "# Tea at four." in second
    assert "# The owner of the machine." in second
    assert with_block(second, "bob", None) == ORCHARD + "\n# Tea at four.\n"


def test_an_account_written_by_hand_is_left_to_the_hand():
    text = ORCHARD + '\n[[accounts]]\nname = "bob"\nroles = ["guest"]\n'
    text += '\n[[tailscale-share]]\naccount = "bob"\nlogin = "bob@example.com"\n'
    text += 'roles = ["server"]\n'
    assert hand_written(text, "bob") == [
        "an [[accounts]] table named bob",
        "a [[tailscale-share]] record of bob",
    ]
    assert hand_written(with_block(ORCHARD, "bob", block()), "bob") == []


def test_a_block_that_never_closes_is_refused():
    text = ORCHARD + "\n# >>> inframac account bob\n"
    with pytest.raises(InventoryError, match="never closes"):
        read_block(text, "bob")


@pytest.mark.parametrize(
    ("line", "key"),
    [
        ('service = "remote-login"\n', "service"),
        ('allowed = true\nroles = ["server"]\n', "roles"),
        ('login = "bob@example.com"\n', "login"),
        (f'node-key = "{NODE}"\n', "node-key"),
    ],
    ids=["service", "roles", "login", "node-key"],
)
def test_a_block_with_a_table_that_lacks_a_key_is_refused(line, key):
    """A hand edit of the block can drop a key that the machine file does not
    check, but that the account commands read."""
    text = with_block(ORCHARD, "bob", block())
    assert line in text
    edited = text.replace(line, "allowed = true\n" if key == "roles" else "", 1)
    parse_machine("orchard", edited)
    with pytest.raises(InventoryError, match=f"a table lacks '{key}'"):
        read_block(edited, "bob")


def test_write_block_refuses_a_file_that_would_not_load(tmp_path):
    path = tmp_path / "orchard.toml"
    path.write_text(ORCHARD, encoding="UTF-8")
    path.chmod(0o640)
    with pytest.raises(InventoryError, match="an account appears twice"):
        write_block(path, "alice", block(name="alice"))
    assert path.read_text(encoding="UTF-8") == ORCHARD
    write_block(path, "bob", block())
    assert read_block(path.read_text(encoding="UTF-8"), "bob") == block()
    assert path.stat().st_mode & 0o777 == 0o640
    assert [entry.name for entry in tmp_path.iterdir()] == ["orchard.toml"]


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ('ssh-keys = ["not a key"]', "is not an OpenSSH public key"),
        ('ssh-keys = ["ssh-ed25519 AAAA\\nssh-rsa AAAA"]', "is not an OpenSSH"),
        ('locked = "yes"', "locked is true or false"),
    ],
)
def test_parse_machine_refuses_a_bad_key_or_lock(table, message):
    with pytest.raises(InventoryError, match=message):
        parse_machine(
            "orchard",
            f'host = "orchard-mac"\n[[accounts]]\nname = "bob"\n{table}\n',
        )


# The lock of an account.

ACCOUNT = """
[[account]]
admin = false
root = true
roles = ["guest"]
"""


def orchard(*accounts: Account) -> Machine:
    return Machine(
        name="orchard-mac",
        roles=("server",),
        transport="ssh",
        host="orchard-mac",
        accounts=accounts,
    )


def apply(mac: FakeMac, text: str, machine: Machine, **options):
    return run_machine(
        machine, mac, records(text), bundled_roles(), RunOptions(apply=True, **options)
    )


def test_a_lock_disables_the_password_and_stops_the_sessions():
    mac = FakeMac(users={"alice": True, "bob": False})
    (outcome,) = apply(mac, ACCOUNT, orchard(Account("bob", ("guest",), locked=True)))
    assert (outcome.status, outcome.current) == (Status.APPLIED, "standard, locked")
    assert mac.locked_users == {"bob"}
    commands = [call.argv for call in mac.calls if call.root]
    assert ("/usr/bin/pwpolicy", "-u", "bob", "-disableuser") in commands
    assert ("/bin/launchctl", "bootout", "gui/501") in commands
    assert ("/usr/bin/pkill", "-u", "bob") in commands


def test_a_lock_of_an_account_with_no_session_succeeds():
    mac = FakeMac(users={"alice": True, "bob": False}, outputs=dict(NO_SESSION))
    (outcome,) = apply(mac, ACCOUNT, orchard(Account("bob", ("guest",), locked=True)))
    assert (outcome.status, outcome.current) == (Status.APPLIED, "standard, locked")
    assert mac.locked_users == {"bob"}


def test_an_unlock_enables_the_password_and_nothing_else():
    mac = FakeMac(users={"alice": True, "bob": False}, locked_users={"bob"})
    (outcome,) = apply(mac, ACCOUNT, orchard(Account("bob", ("guest",))))
    assert (outcome.status, outcome.current) == (Status.APPLIED, "standard")
    assert mac.locked_users == set()
    assert not any(call.argv[0] == "/usr/bin/pkill" for call in mac.calls)


def test_the_account_of_the_connection_is_never_locked():
    mac = FakeMac(users={"alice": False})
    (outcome,) = apply(mac, ACCOUNT, orchard(Account("alice", ("guest",), locked=True)))
    assert outcome.status is Status.BLOCKED
    assert outcome.note == "The run connects as alice: a lock would stop it."
    assert mac.locked_users == set()


def test_a_new_locked_account_is_created_locked(monkeypatch):
    monkeypatch.setattr(SecretReference, "reveal", lambda _: "pear-tart-42")
    mac = FakeMac(users={"alice": True})
    entry = Account("bob", ("guest",), SecretReference("orchard-bob"), locked=True)
    (outcome,) = apply(mac, ACCOUNT, orchard(entry))
    assert (outcome.status, outcome.current) == (Status.APPLIED, "standard, locked")
    assert mac.locked_users == {"bob"}


def test_a_lock_state_that_pwpolicy_does_not_tell_is_an_error():
    mac = FakeMac(users={"alice": True, "bob": False})
    mac.outputs[("/usr/bin/pwpolicy", "-u", "bob", "-authentication-allowed")] = (
        0,
        "User <bob> is not allowed to authenticate: the password expired.\n",
    )
    (outcome,) = apply(mac, ACCOUNT, orchard(Account("bob", ("guest",))))
    assert outcome.status is Status.ERROR
    assert "pwpolicy did not tell whether bob logs in" in outcome.note


# The SSH keys of an account.

KEYS = """
[[authorized-keys]]
roles = ["guest"]
"""


def test_the_keys_of_the_machine_file_are_the_keys_of_the_account():
    mac = FakeMac(users={"alice": True, "bob": False})
    machine = orchard(Account("bob", ("guest",), ssh_keys=(KEY,)))
    (outcome,) = apply(mac, KEYS, machine)
    assert outcome.status is Status.APPLIED
    written = mac.files["/Users/bob/.ssh/authorized_keys"]
    assert (written.content, written.mode, written.owner) == (f"{KEY}\n", "600", "bob")


def test_an_account_without_keys_keeps_its_file():
    mac = FakeMac(users={"alice": True, "bob": False})
    (outcome,) = apply(mac, KEYS, orchard(Account("bob", ("guest",))))
    assert outcome.status is Status.SKIPPED
    assert "/Users/bob/.ssh/authorized_keys" not in mac.files


def test_an_authorized_keys_record_takes_no_path():
    with pytest.raises(RecordError, match="takes its keys from the machine file"):
        records('[[authorized-keys]]\npath = "/etc/motd"\nroles = ["guest"]\n')


# The share of the machine, and the signature of the devices of its guest.

SHARE = """
[[tailscale-share]]
account = "bob"
login = "bob@example.com"
roles = ["server"]
"""

SIGNATURE = f"""
[[tailnet-lock-node]]
account = "bob"
node-key = "{NODE}"
rotation-key = "{ROTATION}"
roles = ["server"]
"""


class Tailnet:
    """The invites of the machine in the API, and the controller that changes
    them with `curl` and signs nodes with the Tailscale app."""

    def __init__(self, invites=(), *, status: int | None = None) -> None:
        self.invites = [dict(invite) for invite in invites]
        self.status = status
        self.controller = FakeMac(machine="controller", user="carol")
        answer = self.controller._answer

        def controller_answer(argv, root, account, input):
            result = answer(argv, root, account, input)
            if argv[0] == CURL:
                (invite,) = json.loads(argv[argv.index("--data") + 1])
                self.invites.append({"id": "7", **invite, "accepted": False})
                return CommandResult(argv, 0, "[]", "")
            if argv[0] == CONTROLLER_TAILSCALE:
                return CommandResult(argv, 0, "", "")
            return result

        self.controller._answer = controller_answer

    def fetch(self, method, path, token, body=None):
        if self.status is not None:
            msg = f"The Tailscale API answered {self.status}."
            raise TailnetError(msg, self.status)
        return [dict(invite) for invite in self.invites]


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setattr(SecretReference, "reveal", lambda _: "tskey-api-plum")


def run_tailnet(mac: FakeMac, text: str, tailnet: Tailnet, *, apply: bool = True):
    return run_machine(
        orchard(Account("bob", ("guest",))),
        mac,
        records(text),
        bundled_roles(),
        RunOptions(apply=apply),
        controller=tailnet.controller,
    )


def test_a_missing_share_posts_an_invite_from_the_controller(monkeypatch, token):
    tailnet_ = Tailnet()
    monkeypatch.setattr(tailnet, "fetch", tailnet_.fetch)
    mac = FakeMac(tailnet="Running")
    (outcome,) = run_tailnet(mac, SHARE, tailnet_)
    assert (outcome.status, outcome.current) == (Status.BLOCKED, "invite sent")
    assert outcome.note.startswith("The change ran. Tailscale emailed the invite")
    (post,) = tailnet_.controller.calls
    assert post.argv[0] == CURL
    assert post.argv[-1] == f"{tailnet.API}/device/nOrchard1CNTRL/device-invites"
    assert "tskey-api-plum" not in post.argv
    assert post.input == 'header = "Authorization: Bearer tskey-api-plum"\n'
    assert not any(call.argv[0] == CURL for call in mac.calls)


@pytest.mark.parametrize(
    ("invite", "status", "current"),
    [
        (
            {
                "email": "Bob@Example.com",
                "accepted": True,
                "acceptedBy": {"loginName": "bob@example.com"},
            },
            Status.OK,
            "accepted by bob@example.com",
        ),
        (
            {
                "email": "bob@example.com",
                "accepted": False,
                "created": "2026-12-21T10:00:00Z",
            },
            Status.BLOCKED,
            "invite sent",
        ),
        (
            {
                "email": "bob@example.com",
                "accepted": True,
                "acceptedBy": {"loginName": "mallory@example.net"},
            },
            Status.ERROR,
            "accepted by mallory@example.net",
        ),
    ],
)
def test_the_share_reads_the_invites_of_its_login(
    monkeypatch, token, invite, status, current
):
    tailnet_ = Tailnet([{"id": "1", **invite}])
    monkeypatch.setattr(tailnet, "fetch", tailnet_.fetch)
    (outcome,) = run_tailnet(FakeMac(tailnet="Running"), SHARE, tailnet_, apply=False)
    assert (outcome.status, outcome.current) == (status, current)
    assert tailnet_.controller.calls == []


def test_a_refused_token_blocks_the_share_with_the_way_to_a_new_one(monkeypatch, token):
    tailnet_ = Tailnet(status=401)
    monkeypatch.setattr(tailnet, "fetch", tailnet_.fetch)
    (outcome,) = run_tailnet(FakeMac(tailnet="Running"), SHARE, tailnet_, apply=False)
    assert outcome.status is Status.BLOCKED
    assert "-s inframac-tailscale-api -w" in outcome.note


@pytest.mark.parametrize(
    ("lock", "status", "signed"),
    [
        ({"Enabled": True, "VisiblePeers": [{"NodeKey": NODE}]}, Status.OK, False),
        ({"Enabled": True, "FilteredPeers": [{"NodeKey": NODE}]}, Status.FAILED, True),
        ({"Enabled": True}, Status.BLOCKED, False),
        ({"Enabled": False}, Status.SKIPPED, False),
    ],
)
def test_a_device_is_signed_once_the_machine_lists_it_locked_out(lock, status, signed):
    tailnet_ = Tailnet()
    mac = FakeMac(tailnet="Running", tailnet_lock=lock)
    (outcome,) = run_tailnet(mac, SIGNATURE, tailnet_)
    # The fake keeps the node locked out after the signature, so its read-back
    # fails: the test checks the command that the controller ran.
    assert outcome.status is status
    sign = [call.argv for call in tailnet_.controller.calls]
    assert sign == (
        [(CONTROLLER_TAILSCALE, "lock", "sign", NODE, ROTATION)] if signed else []
    )


def test_a_signed_device_reads_back_signed():
    tailnet_ = Tailnet()
    mac = FakeMac(
        tailnet="Running",
        tailnet_lock={"Enabled": True, "FilteredPeers": [{"NodeKey": NODE}]},
    )
    original = tailnet_.controller._answer

    def sign(argv, root, account, input):
        result = original(argv, root, account, input)
        if argv[0] == CONTROLLER_TAILSCALE:
            mac.tailnet_lock = {"Enabled": True, "VisiblePeers": [{"NodeKey": NODE}]}
        return result

    tailnet_.controller._answer = sign
    (outcome,) = run_tailnet(mac, SIGNATURE, tailnet_)
    assert (outcome.status, outcome.current) == (Status.APPLIED, "signed")


@pytest.mark.parametrize(
    ("wraps", "status", "signed"),
    [
        (ROTATION, Status.OK, False),
        ("tlpub:" + "0" * 64, Status.FAILED, True),
        ("tlpub:" + "ef" * 32, Status.FAILED, True),
    ],
    ids=["its rotation key", "no rotation key", "another rotation key"],
)
def test_a_signed_device_is_signed_again_without_the_rotation_key_of_its_record(
    wraps, status, signed
):
    tailnet_ = Tailnet()
    peer = {"NodeKey": NODE, "NodeKeySignature": {"WrappingPublicKey": wraps}}
    mac = FakeMac(
        tailnet="Running", tailnet_lock={"Enabled": True, "VisiblePeers": [peer]}
    )
    (outcome,) = run_tailnet(mac, SIGNATURE, tailnet_)
    # The fake keeps the old signature after the new one, so its read-back
    # fails: the test checks the command that the controller ran.
    assert outcome.status is status
    sign = [call.argv for call in tailnet_.controller.calls]
    assert sign == (
        [(CONTROLLER_TAILSCALE, "lock", "sign", NODE, ROTATION)] if signed else []
    )


@pytest.mark.parametrize(
    "table",
    [
        'login = "bob"',
        'login = "bob@example.com"\ntoken = "vault:plum"',
    ],
)
def test_a_share_needs_an_email_and_a_keychain_token(table):
    with pytest.raises(RecordError):
        records(f'[[tailscale-share]]\naccount = "bob"\n{table}\nroles = ["server"]\n')


# A run of one account.


def test_a_run_of_one_account_keeps_its_records_and_those_that_name_it():
    machine = orchard(Account("alice", ("admin",)), Account("bob", ("guest",)))
    text = (
        ACCOUNT
        + KEYS
        + SHARE
        + SHARE.replace('"bob"', '"carol"')
        + """
[[remote-access-account]]
service = "screen-sharing"
account = "bob"
allowed = true
roles = ["server"]

[[spotlight]]
indexing = false
roles = ["server"]
"""
    )
    narrowed, kept = for_account(machine, records(text), bundled_roles(), "bob")
    assert [entry.name for entry in narrowed.accounts] == ["bob"]
    assert [record.id for record in kept] == [
        "account:standard",
        "remote-access-account:screen-sharing:bob",
        "authorized-keys",
        "tailscale-share:bob",
    ]


# The account commands.


@pytest.fixture
def guest_inventory(tmp_path, monkeypatch):
    folder = tmp_path / "inventory"
    folder.mkdir()
    (folder / "orchard.toml").write_text(ORCHARD, encoding="UTF-8")
    monkeypatch.setenv("INFRAMAC_INVENTORY", str(folder))
    mac = FakeMac(user="alice", users={"alice": True})
    monkeypatch.setattr("inframac.cli.accounts.make_target", lambda *args: mac)
    monkeypatch.setattr("inframac.engine.run.make_target", lambda *args: mac)
    # The records of the package become the two that a guest needs here.
    monkeypatch.setattr(
        "inframac.engine.run.bundled_files",
        lambda: [("accounts.toml", ACCOUNT + KEYS)],
    )
    return folder / "orchard.toml", mac


def test_add_writes_the_block_then_creates_the_account(invoke, guest_inventory):
    path, mac = guest_inventory
    result = invoke(
        inframac,
        "account",
        "add",
        "orchard",
        "bob",
        "--full-name",
        "Bob Apple",
        "--ssh-key",
        KEY,
        input="plum-jam-7\nplum-jam-7\n",
    )
    assert result.exit_code == 0, result.output
    assert read_block(path.read_text(encoding="UTF-8"), "bob") == block(
        share=None, node_keys=()
    )
    assert mac.created == {"bob": ("Bob Apple", "plum-jam-7\n")}
    assert mac.files["/Users/bob/.ssh/authorized_keys"].content == f"{KEY}\n"
    assert mac.access_lists == {
        "com.apple.access_screensharing": {"bob"},
        "com.apple.access_ssh": {"bob"},
    }
    again = invoke(inframac, "account", "add", "orchard", "bob")
    assert again.exit_code == 0, again.output
    assert "Password" not in again.stderr


def test_add_asks_again_for_a_password_too_long_for_screen_sharing(
    invoke, guest_inventory
):
    """Screen Sharing logs in with 63 bytes of password at most."""
    _, mac = guest_inventory
    long = "p" * (PASSWORD_MAX_BYTES + 1)
    result = invoke(
        inframac,
        "account",
        "add",
        "orchard",
        "bob",
        input=f"{long}\n{long}\nplum-jam-7\nplum-jam-7\n",
    )
    assert result.exit_code == 0, result.output
    assert f"{PASSWORD_MAX_BYTES} bytes at most" in result.stderr
    assert mac.created["bob"][1] == "plum-jam-7\n"


def test_lock_and_unlock_change_the_block_and_the_mac(invoke, guest_inventory):
    path, mac = guest_inventory
    path.write_text(
        with_block(ORCHARD, "bob", block(share=None, node_keys=())), encoding="UTF-8"
    )
    mac.users["bob"] = False
    mac.access_lists = {
        "com.apple.access_screensharing": {"bob"},
        "com.apple.access_ssh": {"bob"},
    }
    result = invoke(inframac, "account", "lock", "orchard", "bob")
    assert result.exit_code == 0, result.output
    written = read_block(path.read_text(encoding="UTF-8"), "bob")
    assert written is not None
    assert written.locked
    assert mac.locked_users == {"bob"}
    assert mac.access_lists == {
        "com.apple.access_screensharing": set(),
        "com.apple.access_ssh": set(),
    }
    result = invoke(inframac, "account", "unlock", "orchard", "bob")
    assert result.exit_code == 0, result.output
    assert mac.locked_users == set()
    assert mac.access_lists["com.apple.access_ssh"] == {"bob"}


def test_remove_deletes_the_account_and_its_block(invoke, guest_inventory):
    path, mac = guest_inventory
    path.write_text(
        with_block(ORCHARD, "bob", block(share=None, node_keys=())), encoding="UTF-8"
    )
    mac.users["bob"] = False
    refused = invoke(inframac, "account", "remove", "orchard", "bob", input="robert\n")
    assert refused.exit_code == 1
    assert "bob" in mac.users
    result = invoke(inframac, "account", "remove", "orchard", "bob", input="bob\n")
    assert result.exit_code == 0, result.output
    assert "bob" not in mac.users
    assert path.read_text(encoding="UTF-8") == ORCHARD
    deleted = [
        call.argv for call in mac.calls if call.argv[0] == "/usr/sbin/sysadminctl"
    ]
    assert deleted == [("/usr/sbin/sysadminctl", "-deleteUser", "bob")]


def test_remove_ends_the_launchd_domain_of_the_user_id(invoke, guest_inventory):
    """launchd keeps the domain `user/{uid}` of a deleted account, with agents
    that run on as that user ID: remove ends it once the account is gone."""
    path, mac = guest_inventory
    path.write_text(
        with_block(ORCHARD, "bob", block(share=None, node_keys=())), encoding="UTF-8"
    )
    mac.users["bob"] = False
    result = invoke(inframac, "account", "remove", "orchard", "bob", "--yes")
    assert result.exit_code == 0, result.output
    commands = [call.argv for call in mac.calls if call.root]
    deletion = commands.index(("/usr/sbin/sysadminctl", "-deleteUser", "bob"))
    assert commands.index(("/bin/launchctl", "bootout", "user/501")) > deletion


def test_remove_deletes_the_group_of_the_share_of_the_public_folder(
    invoke, guest_inventory
):
    """sysadminctl removes the share of the Public folder of the account, and
    keeps its group, which holds `everyone`: remove deletes the group."""
    path, mac = guest_inventory
    path.write_text(
        with_block(ORCHARD, "bob", block(share=None, node_keys=())), encoding="UTF-8"
    )
    mac.users["bob"] = False
    mac.users["carol"] = False
    mac.shares.update({
        "bob": "com.apple.sharepoint.group.2",
        "carol": "com.apple.sharepoint.group.3",
    })
    result = invoke(inframac, "account", "remove", "orchard", "bob", "--yes")
    assert result.exit_code == 0, result.output
    assert mac.shares == {"carol": "com.apple.sharepoint.group.3"}
    commands = [call.argv for call in mac.calls if call.root]
    deletion = commands.index(("/usr/sbin/sysadminctl", "-deleteUser", "bob"))
    group = ("/usr/bin/dscl", ".", "-delete", "/Groups/com.apple.sharepoint.group.2")
    assert commands.index(group) > deletion


def test_remove_restarts_the_preferences_daemon(invoke, guest_inventory):
    """The `cfprefsd` daemon keeps a source for the deleted account, and looks
    its name up again at each comparison: remove restarts the daemon last."""
    path, mac = guest_inventory
    path.write_text(
        with_block(ORCHARD, "bob", block(share=None, node_keys=())), encoding="UTF-8"
    )
    mac.users["bob"] = False
    result = invoke(inframac, "account", "remove", "orchard", "bob", "--yes")
    assert result.exit_code == 0, result.output
    commands = [call.argv for call in mac.calls if call.root]
    assert commands[-1] == (
        "/bin/launchctl",
        "kickstart",
        "-k",
        "system/com.apple.cfprefsd.xpc.daemon",
    )
    deletion = commands.index(("/usr/sbin/sysadminctl", "-deleteUser", "bob"))
    assert len(commands) - 1 > deletion


def test_remove_takes_the_account_out_of_the_lists_of_the_login_window(
    invoke, guest_inventory
):
    """`sysadminctl -deleteUser` leaves the name in `RecentUsers` and in
    `FirstLogins` of the login window: remove writes each list without it, after
    the deletion, and keeps the other keys."""
    path, mac = guest_inventory
    path.write_text(
        with_block(ORCHARD, "bob", block(share=None, node_keys=())), encoding="UTF-8"
    )
    mac.users["bob"] = False
    domain = "/Library/Preferences/com.apple.loginwindow"
    mac.domains[domain] = {
        "AccountInfo": {
            "FirstLogins": {"alice": 1, "bob": 1},
            "MaximumUsers": 6,
            "OnConsole": {},
        },
        "RecentUsers": ["bob", "alice"],
    }
    result = invoke(inframac, "account", "remove", "orchard", "bob", "--yes")
    assert result.exit_code == 0, result.output
    assert mac.domains[domain] == {
        "AccountInfo": {
            "FirstLogins": {"alice": 1},
            "MaximumUsers": 6,
            "OnConsole": {},
        },
        "RecentUsers": ["alice"],
    }
    commands = [call.argv for call in mac.calls if call.root]
    deletion = commands.index(("/usr/sbin/sysadminctl", "-deleteUser", "bob"))
    writes = [
        index
        for index, argv in enumerate(commands)
        if argv[:3] == ("/usr/bin/defaults", "write", domain)
    ]
    assert len(writes) == 2
    assert min(writes) > deletion
    assert commands[-1][:2] == ("/bin/launchctl", "kickstart")


def test_remove_deletes_an_account_with_no_session(invoke, guest_inventory):
    path, mac = guest_inventory
    path.write_text(
        with_block(ORCHARD, "bob", block(share=None, node_keys=())), encoding="UTF-8"
    )
    mac.users["bob"] = False
    mac.outputs.update(NO_SESSION)
    result = invoke(inframac, "account", "remove", "orchard", "bob", "--yes")
    assert result.exit_code == 0, result.output
    assert "bob" not in mac.users
    assert path.read_text(encoding="UTF-8") == ORCHARD


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (
            {
                "com.apple.access_screensharing": {"alice", "bob"},
                "com.apple.access_ssh": {"bob"},
            },
            {
                "com.apple.access_screensharing": {"alice"},
                "com.apple.access_ssh": set(),
            },
        ),
        ({"com.apple.access_ssh": {"bob"}}, {"com.apple.access_ssh": set()}),
    ],
)
def test_remove_takes_the_account_off_the_access_lists(
    invoke, guest_inventory, before, after
):
    """`sysadminctl -deleteUser` leaves the name in the access lists, where a new
    account of that name would get in: remove takes it out before the deletion.
    A service without an access list lets in every account, and has none to
    change."""
    path, mac = guest_inventory
    path.write_text(
        with_block(ORCHARD, "bob", block(share=None, node_keys=())), encoding="UTF-8"
    )
    mac.users["bob"] = False
    mac.access_lists = before
    result = invoke(inframac, "account", "remove", "orchard", "bob", "--yes")
    assert result.exit_code == 0, result.output
    assert mac.access_lists == after
    commands = [call.argv[0] for call in mac.calls if call.root]
    assert commands.index("/usr/sbin/dseditgroup") < commands.index(
        "/usr/sbin/sysadminctl"
    )


def test_a_run_of_one_account_names_its_machine_and_account_once(
    invoke, guest_inventory
):
    """Each row of an account run holds the same machine and account: the
    summary names them once, and only a format that scripts read keeps them."""
    result = invoke(
        inframac, "account", "add", "orchard", "bob", input="plum-jam-7\nplum-jam-7\n"
    )
    assert result.exit_code == 0, result.output
    header = next(line for line in result.stdout.splitlines() if "Record" in line)
    assert "Machine" not in header
    assert "Account" not in header
    assert any(line.startswith("orchard, bob: ") for line in result.stderr.splitlines())
    scripted = invoke(
        inframac, "--table-format", "json", "account", "add", "orchard", "bob"
    )
    assert scripted.exit_code == 0, scripted.output
    assert "🔧 applied" in result.stdout
    rows = json.loads(scripted.stdout)
    assert {(row["Machine"], row["Account"]) for row in rows} <= {
        ("orchard", "bob"),
        ("orchard", ""),
    }
    assert {row["Status"] for row in rows} <= {str(status) for status in Status}
    assert scripted.stderr.splitlines()[-1].startswith("✅ ")


HOST = "orchard-mac.tail1234.ts.net"
PAGE = "http://orchard-mac.tail1234.ts.net:8080/"


@pytest.mark.parametrize(
    ("changes", "page", "present", "absent"),
    [
        (
            {},
            PAGE,
            [
                "Your account bob on orchard-mac.tail1234.ts.net is ready.",
                (
                    "1. Accept the invite in the email from Tailscale, if you have not"
                    " yet. The Mac then needs a minute to let your device in."
                ),
                "2. I send you the password of your account on another channel.",
                f"3. Open {PAGE} and follow its steps.",
                f"SSH works with the key you sent: ssh bob@{HOST}",
            ],
            ["TigerVNC", "Connect to"],
        ),
        (
            {},
            None,
            [
                f"3. Connect to {HOST}:",
                (
                    "   - Desktop from a Mac: open Screen Sharing, choose Connection >"
                    f" New Connection, type {HOST} as the Server Address and bob as"
                ),
                "   - Desktop from Windows or Linux: run the viewer of TigerVNC 1.14.0",
                f"   - Shell: ssh bob@{HOST}",
            ],
            ["Open ", "SSH works"],
        ),
        (
            {"ssh_keys": ()},
            None,
            ["   - Shell: send me the public key of an SSH key"],
            ["SSH works"],
        ),
        (
            {"share": None, "node_keys": ()},
            None,
            ["1. I send you the password of your account on another channel."],
            ["Tailscale"],
        ),
        (
            {"node_keys": ()},
            PAGE,
            [
                "1. Accept the invite in the email from Tailscale, if you have not yet.\n"
            ],
            ["needs a minute"],
        ),
        (
            {"services": ("remote-login",), "ssh_keys": ()},
            None,
            ["   - Shell: send me the public key"],
            ["Desktop"],
        ),
    ],
    ids=[
        "page",
        "steps",
        "no key",
        "no share",
        "no device",
        "no screen sharing",
    ],
)
def test_the_message_to_a_guest_follows_the_block(changes, page, present, absent):
    message = guest_message(block(**changes), HOST, page)
    for text in present:
        assert text in message
    for text in absent:
        assert text not in message


def test_message_prints_the_message_again_from_the_block(invoke, guest_inventory):
    """The guest connects to the full tailnet name, which Tailscale ends with a dot."""
    path, mac = guest_inventory
    mac.tailnet = "Running"
    write_block(path, "bob", block())
    result = invoke(inframac, "account", "message", "orchard", "bob")
    assert result.exit_code == 0, result.output
    assert result.stdout == guest_message(block(), HOST)
    mac.tailnet = None
    without = invoke(inframac, "account", "message", "orchard", "bob")
    assert without.exit_code == 0, without.output
    assert "Your account bob on orchard-mac is ready." in without.stdout


def test_add_and_message_close_the_connection_they_open(
    invoke, guest_inventory, monkeypatch
):
    """Both read the tailnet name last, after the run closed its connection.

    An SSH master left open stays until its `ControlPersist` delay ends.
    """
    _, mac = guest_inventory
    mac.tailnet = "Running"
    steps: list[str] = []
    monkeypatch.setattr(mac, "open", lambda: steps.append("open"))
    monkeypatch.setattr(mac, "close", lambda: steps.append("close"))
    added = invoke(
        inframac, "account", "add", "orchard", "bob", input="plum-jam-7\nplum-jam-7\n"
    )
    assert added.exit_code == 0, added.output
    assert steps[-1] == "close"
    steps.clear()
    again = invoke(inframac, "account", "message", "orchard", "bob")
    assert again.exit_code == 0, again.output
    assert steps == ["open", "close"]


def test_add_prints_the_message_for_a_new_account_only(invoke, guest_inventory):
    _, mac = guest_inventory
    mac.tailnet = "Running"
    created = invoke(
        inframac, "account", "add", "orchard", "bob", input="plum-jam-7\nplum-jam-7\n"
    )
    assert created.exit_code == 0, created.output
    assert created.stdout.endswith(
        guest_message(block(ssh_keys=(), share=None, node_keys=()), HOST)
    )
    assert "bob: send this to the guest" in created.stderr
    again = invoke(inframac, "account", "add", "orchard", "bob")
    assert again.exit_code == 0, again.output
    assert "Your account bob" not in again.stdout


def test_add_dry_run_prints_no_message_for_the_guest(invoke, guest_inventory):
    """A dry run creates no account, so no account is ready for the guest."""
    path, mac = guest_inventory
    mac.tailnet = "Running"
    result = invoke(inframac, "account", "add", "orchard", "bob", "--dry-run")
    assert result.exit_code == 0, result.output
    assert "Your account bob" not in result.stdout
    assert "send this to the guest" not in result.stderr
    assert "bob" not in mac.users
    assert path.read_text(encoding="UTF-8") == ORCHARD


def test_add_neither_messages_nor_waits_for_an_account_it_could_not_create(
    invoke, guest_inventory, monkeypatch
):
    """A failed creation leaves no account for the guest to reach."""
    from inframac.cli import accounts

    _, mac = guest_inventory
    mac.tailnet = "Running"
    create = (
        SYSADMINCTL,
        "-addUser",
        "bob",
        "-UID",
        str(FIRST_UID),
        "-fullName",
        "bob",
        "-password",
        "-",
    )
    mac.outputs[create] = (1, "")
    waits = []
    monkeypatch.setattr(
        accounts,
        "_wait",
        lambda *args, **kwargs: waits.append(args) or kwargs["outcomes"],
    )
    result = invoke(
        inframac,
        "account",
        "add",
        "orchard",
        "bob",
        "--wait",
        "1",
        input="plum-jam-7\nplum-jam-7\n",
    )
    assert result.exit_code == 1, result.output
    assert any(call.argv == create for call in mac.calls)
    assert "bob" not in mac.users
    assert "Your account bob" not in result.stdout
    assert "send this to the guest" not in result.stderr
    assert waits == []


def test_add_refuses_an_account_written_by_hand(invoke, guest_inventory):
    path, _ = guest_inventory
    path.write_text(
        ORCHARD + '\n[[accounts]]\nname = "bob"\nroles = ["guest"]\n', encoding="UTF-8"
    )
    result = invoke(inframac, "account", "add", "orchard", "bob")
    assert result.exit_code == 2
    assert "outside the block" in result.stderr


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (f"{NODE} {ROTATION}", ((NODE, ROTATION),)),
        (NODE, ((NODE, None),)),
        (
            json.dumps({"NodeKey": NODE, "PublicKey": ROTATION, "Enabled": False}),
            ((NODE, ROTATION),),
        ),
    ],
)
def test_add_reads_a_node_key_in_each_form(invoke, guest_inventory, value, expected):
    path, mac = guest_inventory
    mac.users["bob"] = False
    result = invoke(
        inframac, "account", "add", "orchard", "bob", "--node-key", value, "--dry-run"
    )
    assert result.exit_code == 0, result.output
    written = read_block(result.stdout, "bob")
    assert written is not None
    assert written.node_keys == expected
    assert path.read_text(encoding="UTF-8") == ORCHARD


@pytest.mark.parametrize(("listed", "found"), [(True, True), (False, False)])
def test_wait_reads_the_lock_status_until_the_device_shows_up(
    monkeypatch, listed, found
):
    from inframac.cli import accounts

    mac = FakeMac(tailnet="Running", tailnet_lock={"Enabled": True})
    reads = []
    answer = mac._answer

    def lock_status(argv, root, account, input):
        if argv[1:3] == ("lock", "status"):
            reads.append(argv)
            if listed and len(reads) == 2:
                mac.tailnet_lock = {
                    "Enabled": True,
                    "FilteredPeers": [{"NodeKey": NODE}],
                }
        return answer(argv, root, account, input)

    mac._answer = lock_status
    monkeypatch.setattr(accounts, "make_target", lambda *args: mac)
    monkeypatch.setattr(accounts, "POLL_SECONDS", 0)
    deadline = time.monotonic() + (60 if listed else 0.05)
    assert accounts._wait_for_devices(orchard(), block(), deadline, 5) is found
    assert len(reads) >= (2 if listed else 1)


@pytest.mark.parametrize(("logs_in", "found"), [(True, True), (False, False)])
def test_wait_finds_the_first_login_of_a_new_account_by_its_dock(
    monkeypatch, logs_in, found
):
    """The first login resets the Dock of the account: the run waits until the
    Dock writes its settings."""
    from inframac.cli import accounts

    mac = FakeMac(domains={"com.apple.dock": {"mod-count": 1}})
    reads = []
    answer = mac._answer

    def dock(argv, root, account, input):
        if argv[:3] == (accounts.DEFAULTS, "export", "com.apple.dock"):
            reads.append(account)
            if logs_in and len(reads) >= 3:
                mac.domains["com.apple.dock"] = {"mod-count": 2}
        return answer(argv, root, account, input)

    mac._answer = dock
    monkeypatch.setattr(accounts, "make_target", lambda *args: mac)
    monkeypatch.setattr(accounts, "POLL_SECONDS", 0)
    deadline = time.monotonic() + (60 if logs_in else 0.05)
    assert accounts._wait_for_first_login(orchard(), "bob", deadline, 5) is found
    assert len(reads) >= (3 if logs_in else 1)
    assert set(reads) == {"bob"}


@pytest.mark.parametrize(
    ("minutes", "words"),
    [
        (0.75, "45 seconds"),
        (1, "1 minute"),
        (2, "2 minutes"),
        (60, "1 hour"),
        (90, "1 hour 30 minutes"),
        (1440, "24 hours"),
    ],
)
def test_the_wait_of_add_reads_in_words(minutes, words):
    from inframac.cli import accounts

    assert accounts._span(minutes) == words


@pytest.mark.parametrize(
    ("logs_in", "line"),
    [
        (True, "bob: the account logged in for the first time"),
        (False, "bob: no first login yet: run the same command again after it"),
    ],
)
def test_add_wait_keeps_the_last_line_of_its_spinner(
    invoke, guest_inventory, monkeypatch, logs_in, line
):
    """Off a terminal, the spinner draws nothing, but its last line stays."""
    from inframac.cli import accounts

    _, mac = guest_inventory
    monkeypatch.setattr(accounts, "POLL_SECONDS", 0)
    mac.domains["com.apple.dock"] = {"mod-count": 2 if logs_in else 1}
    result = invoke(
        inframac,
        "account",
        "add",
        "orchard",
        "bob",
        "--wait",
        "0.001",
        input="plum-jam-7\nplum-jam-7\n",
    )
    assert result.exit_code == 0, result.output
    assert line in result.stderr


@pytest.mark.parametrize(
    ("listed", "runs", "line"),
    [
        (True, ["", "tailscale-share:*", ""], "bob: the guest accepted the share"),
        (False, ["", ""], "bob: no device yet: run the same command again later"),
    ],
)
def test_add_wait_runs_the_records_again_after_each_wait(
    invoke, guest_inventory, monkeypatch, listed, runs, line
):
    """The share records run again once a device of the guest shows up, then
    every record of the account once it logged in for the first time."""
    from inframac.cli import accounts

    done = []
    run = accounts._run

    def spy(ctx, machine, name, *, apply, timeout, only=()):
        done.append(only[0] if only else "")
        return run(ctx, machine, name, apply=apply, timeout=timeout, only=only)

    monkeypatch.setattr(accounts, "_run", spy)
    monkeypatch.setattr(accounts, "_waiting", lambda outcomes: True)
    monkeypatch.setattr(accounts, "_wait_for_devices", lambda *args: listed)
    monkeypatch.setattr(accounts, "_wait_for_first_login", lambda *args: True)
    result = invoke(
        inframac,
        "account",
        "add",
        "orchard",
        "bob",
        "--wait",
        "0.001",
        input="plum-jam-7\nplum-jam-7\n",
    )
    assert result.exit_code == 0, result.output
    assert done == runs
    assert line in result.stderr
    assert "bob: the account logged in for the first time" in result.stderr


@pytest.mark.parametrize(
    ("dock", "waits"),
    [({}, True), ({"mod-count": 1}, True), ({"mod-count": 2}, False)],
)
def test_add_wait_waits_for_an_account_that_never_logged_in(
    invoke, guest_inventory, monkeypatch, dock, waits
):
    """A second run waits for the first login too, while the Dock of the account
    never wrote its settings: `mod-count` then reaches 2."""
    from inframac.cli import accounts

    _, mac = guest_inventory
    monkeypatch.setattr(accounts, "POLL_SECONDS", 0)
    created = invoke(
        inframac, "account", "add", "orchard", "bob", input="plum-jam-7\nplum-jam-7\n"
    )
    assert created.exit_code == 0, created.output
    mac.domains["com.apple.dock"] = {**mac.domains.get("com.apple.dock", {}), **dock}
    again = invoke(inframac, "account", "add", "orchard", "bob", "--wait", "0.001")
    assert again.exit_code == 0, again.output
    assert ("bob: no first login yet" in again.stderr) is waits


def test_a_change_of_access_list_flushes_the_membership_cache():
    """On macOS 27.2.1, `dsmemberutil` can answer "not a member" after
    `dseditgroup` for an account with a new user ID, until the cache flush."""
    mac = FakeMac(users={"alice": True, "bob": False})
    text = (
        '[[remote-access-account]]\nservice = "screen-sharing"\naccount = "bob"\n'
        'allowed = true\nroles = ["server"]\n'
    )
    (outcome,) = apply(mac, text, orchard(Account("bob", ("guest",))))
    assert outcome.status is Status.APPLIED
    commands = [call.argv for call in mac.calls if call.root]
    edit = commands.index((
        "/usr/sbin/dseditgroup",
        "-o",
        "edit",
        "-a",
        "bob",
        "-t",
        "user",
        "com.apple.access_screensharing",
    ))
    assert commands[edit + 1] == ("/usr/bin/dsmemberutil", "flushcache")
