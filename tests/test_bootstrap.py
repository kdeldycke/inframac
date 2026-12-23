"""The first contact with a machine whose Remote Login is on."""

from __future__ import annotations

import subprocess

import pytest

from inframac.inventory import Account, Machine
from inframac.ops.remote_access import (
    INSTALL_KEY_SCRIPT,
    SSH_KEYGEN,
    BootstrapError,
    known_hosts_name,
    pinned_host_key,
    prepare,
    public_key,
)
from inframac.secrets import SecretReference
from inframac.transport.ssh import SSH

RULE = (
    "{account} ALL=(ALL) NOPASSWD: ALL\n",
    "/etc/sudoers.d/agent",
    "440",
    "root:wheel",
)

KEY = "ecdsa-sha2-nistp256 AAAAE2VjZHNh orchard@controller"

PINNED = (
    "# Host lab found: line 3 \n"
    "lab ECDSA SHA256:pearECDSA\n"
    "# Host lab found: line 4 \n"
    "lab ED25519 SHA256:plumED25519\n"
)
"""What `ssh-keygen -F lab -l` prints for a host with two keys."""

HOST_KEY_LINE = (
    "known_hosts pins the host key SHA256:plumED25519 (ED25519). Compare it with"
    " the output of `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` at the"
    " screen of the machine."
)

ACCESS_LINE = "The SSH session has full disk access."


def lab(password: str | None = "keychain:lab-alice") -> Machine:
    return Machine(
        name="lab",
        roles=("server",),
        transport="ssh",
        host="lab",
        accounts=(
            Account(
                "alice",
                ("admin",),
                SecretReference.parse(password) if password else None,
            ),
        ),
    )


class FakeSSH:
    """The answers of `ssh` for a new machine, which learns as it goes."""

    def __init__(
        self, tmp_path, *, key_known=False, sudo_known=False, full_disk_access=True
    ):
        self.identity = tmp_path / "id.pub"
        self.identity.write_text(KEY + "\n", encoding="UTF-8")
        self.known_hosts = tmp_path / "known_hosts"
        self.known_hosts.write_text("", encoding="UTF-8")
        self.key_known = key_known
        self.sudo_known = sudo_known
        self.full_disk_access = full_disk_access
        self.calls = []

    def __call__(self, argv, input, env, secrets):
        self.calls.append((argv, input, env, secrets))

        def answer(code, stdout=""):
            return subprocess.CompletedProcess(argv, code, stdout, "")

        if argv[1] == "-G":
            return answer(
                0,
                f"user alice\nhostname 192.0.2.10\nport 22\nhostkeyalias lab\n"
                f"identityfile {self.identity}\n"
                f"userknownhostsfile {self.known_hosts} {self.known_hosts}2\n",
            )
        if argv[0] == SSH_KEYGEN:
            assert argv[1:] == ["-F", "lab", "-l", "-f", str(self.known_hosts)]
            return answer(0, PINNED)
        command = argv[-1]
        if command.startswith("/usr/bin/head -c 1"):
            return answer(0 if self.full_disk_access else 1, "S")
        if command == "/usr/bin/true":
            return answer(0 if self.key_known else 255)
        if "authorized_keys" in command:
            assert env and env["SSH_ASKPASS_REQUIRE"] == "force"
            self.key_known = True
            return answer(0)
        if command == "/usr/bin/sudo -n /usr/bin/true":
            return answer(0 if self.sudo_known else 1)
        if command.startswith("/usr/bin/sudo -S"):
            self.sudo_known = True
            return answer(0)
        raise AssertionError(command)


@pytest.fixture
def password(monkeypatch):
    monkeypatch.setattr(SecretReference, "reveal", lambda self: "pear tart")


def test_a_new_machine_gets_the_key_then_the_sudo_rule(tmp_path, password):
    ssh = FakeSSH(tmp_path)
    assert prepare(lab(), RULE, ssh) == [
        "Installed the key of the controller, with the password.",
        HOST_KEY_LINE,
        ACCESS_LINE,
        "Installed the sudo rule /etc/sudoers.d/agent, checked by visudo.",
    ]
    argv, input, _, secrets = ssh.calls[-2]
    assert "pear tart" not in " ".join(argv)
    assert input == "pear tart\nalice ALL=(ALL) NOPASSWD: ALL\n"
    assert secrets == ("pear tart",)
    connections = [argv for argv, *_ in ssh.calls if argv[:2] != [SSH, "-G"]]
    assert all(
        "StrictHostKeyChecking=accept-new" in argv
        for argv in connections
        if argv[0] == SSH
    )


def test_a_prepared_machine_needs_no_password(tmp_path):
    ssh = FakeSSH(tmp_path, key_known=True, sudo_known=True)
    assert prepare(lab(password=None), RULE, ssh) == [
        "The key of the controller logs in.",
        HOST_KEY_LINE,
        ACCESS_LINE,
        "sudo runs with no password.",
    ]


def test_a_session_without_full_disk_access_names_the_setting(tmp_path):
    ssh = FakeSSH(tmp_path, key_known=True, sudo_known=True, full_disk_access=False)
    assert prepare(lab(password=None), RULE, ssh)[2] == (
        "The SSH session has no full disk access, so the records of the sandboxed"
        " apps report ✋ blocked. Turn on System Settings > General > Sharing >"
        " Remote Login > (i) > Allow full disk access for remote users."
    )


@pytest.mark.parametrize(
    ("settings", "name"),
    [
        ("hostname 192.0.2.10\nport 22\n", "192.0.2.10"),
        ("hostname 192.0.2.10\nport 2222\n", "[192.0.2.10]:2222"),
        ("hostname 192.0.2.10\nport 2222\nhostkeyalias orchard\n", "orchard"),
    ],
)
def test_known_hosts_keeps_a_key_under_the_alias_or_the_host_and_port(settings, name):
    assert known_hosts_name(settings) == name


def test_no_known_hosts_file_pins_no_host_key(tmp_path):
    def run(argv, input, env, secrets):
        raise AssertionError(argv)

    settings = f"hostname lab\nuserknownhostsfile {tmp_path / 'none'} /dev/null\n"
    assert pinned_host_key(settings, run) is None


def test_the_host_key_comes_from_ssh_keygen(tmp_path):
    """The real `ssh-keygen` reads a hashed file, and the Ed25519 key wins."""
    keys = {}
    for kind in ("ecdsa", "ed25519"):
        subprocess.run(
            [SSH_KEYGEN, "-q", "-t", kind, "-N", "", "-C", "", "-f", tmp_path / kind],
            check=True,
        )
        public = (tmp_path / f"{kind}.pub").read_text(encoding="UTF-8")
        keys[kind] = public
    known_hosts = tmp_path / "known_hosts"
    known_hosts.write_text(
        "".join(f"[192.0.2.10]:2222 {keys[kind]}" for kind in ("ecdsa", "ed25519")),
        encoding="UTF-8",
    )
    subprocess.run([SSH_KEYGEN, "-q", "-H", "-f", known_hosts], check=True)
    fingerprint = subprocess.run(
        [SSH_KEYGEN, "-l", "-f", tmp_path / "ed25519.pub"],
        capture_output=True,
        text=True,
        encoding="UTF-8",
        check=True,
    ).stdout.split()[1]
    settings = f"hostname 192.0.2.10\nport 2222\nuserknownhostsfile {known_hosts}\n"
    assert pinned_host_key(settings) == ("ED25519", fingerprint)


def test_a_new_machine_needs_the_password_of_its_account(tmp_path):
    with pytest.raises(BootstrapError, match="no password for alice"):
        prepare(lab(password=None), RULE, FakeSSH(tmp_path))


def test_the_public_key_comes_from_the_identity_file(tmp_path):
    (tmp_path / "id").write_text("private", encoding="UTF-8")
    (tmp_path / "id.pub").write_text(KEY + "\n", encoding="UTF-8")
    assert public_key(f"user alice\nidentityfile {tmp_path / 'id'}\n") == KEY
    with pytest.raises(BootstrapError, match="no IdentityFile"):
        public_key("user alice\n")


@pytest.mark.parametrize("existing", ["", "ssh-ed25519 AAAAC3 other@laptop"])
def test_the_key_script_adds_the_key_once_on_a_line_of_its_own(tmp_path, existing):
    folder = tmp_path / ".ssh"
    folder.mkdir()
    (folder / "authorized_keys").write_text(existing, encoding="UTF-8")
    for _ in range(2):
        subprocess.run(
            ["/bin/sh", "-c", INSTALL_KEY_SCRIPT, "inframac", KEY],
            env={"HOME": str(tmp_path)},
            check=True,
        )
    lines = (folder / "authorized_keys").read_text(encoding="UTF-8").splitlines()
    assert lines == [*([existing] if existing else []), KEY]
