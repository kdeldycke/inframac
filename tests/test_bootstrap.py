"""The first contact with a machine whose Remote Login is on."""

from __future__ import annotations

import subprocess

import pytest

from inframatic.inventory import Account, Machine
from inframatic.ops.remote_access import (
    INSTALL_KEY_SCRIPT,
    BootstrapError,
    prepare,
    public_key,
)
from inframatic.secrets import SecretReference

RULE = (
    "{account} ALL=(ALL) NOPASSWD: ALL\n",
    "/etc/sudoers.d/agent",
    "440",
    "root:wheel",
)

KEY = "ecdsa-sha2-nistp256 AAAAE2VjZHNh orchard@controller"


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

    def __init__(self, tmp_path, *, key_known=False, sudo_known=False):
        self.identity = tmp_path / "id.pub"
        self.identity.write_text(KEY + "\n", encoding="UTF-8")
        self.key_known = key_known
        self.sudo_known = sudo_known
        self.calls = []

    def __call__(self, argv, input, env, secrets):
        self.calls.append((argv, input, env, secrets))

        def answer(code, stdout=""):
            return subprocess.CompletedProcess(argv, code, stdout, "")

        if argv[1] == "-G":
            return answer(0, f"user alice\nidentityfile {self.identity}\n")
        command = argv[-1]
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
        "Installed the sudo rule /etc/sudoers.d/agent, checked by visudo.",
    ]
    argv, input, _, secrets = ssh.calls[-2]
    assert "pear tart" not in " ".join(argv)
    assert input == "pear tart\nalice ALL=(ALL) NOPASSWD: ALL\n"
    assert secrets == ("pear tart",)
    assert all("StrictHostKeyChecking=accept-new" in call[0] for call in ssh.calls[1:])


def test_a_prepared_machine_needs_no_password(tmp_path):
    ssh = FakeSSH(tmp_path, key_known=True, sudo_known=True)
    assert prepare(lab(password=None), RULE, ssh) == [
        "The key of the controller logs in.",
        "sudo runs with no password.",
    ]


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
            ["/bin/sh", "-c", INSTALL_KEY_SCRIPT, "inframatic", KEY],
            env={"HOME": str(tmp_path)},
            check=True,
        )
    lines = (folder / "authorized_keys").read_text(encoding="UTF-8").splitlines()
    assert lines == [*([existing] if existing else []), KEY]
