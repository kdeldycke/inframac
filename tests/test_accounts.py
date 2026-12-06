"""Account records, against a Mac in memory."""

from __future__ import annotations

import pytest

from inframatic.engine.plan import Status
from inframatic.inventory import Account, Machine
from inframatic.secrets import SecretReference, TypedSecret

from .fake_mac import FakeMac
from .test_engine import apply, plan

ACCOUNTS = """
[[account]]
admin = true
root = true
roles = ["owner", "admin"]

[[account]]
admin = false
root = true
roles = ["guest"]

[[defaults]]
domain = "org.example.weather"
key = "Unit"
value = "celsius"
roles = ["guest"]
"""

PASSWORD = SecretReference("orchard-mac-bob")


def orchard(password: SecretReference | TypedSecret | None = PASSWORD) -> Machine:
    return Machine(
        name="orchard-mac",
        roles=("server",),
        transport="ssh",
        host="orchard-mac",
        accounts=(
            Account("alice", ("admin",)),
            Account("bob", ("guest",), password, "Bob Apple"),
        ),
    )


@pytest.fixture
def keychain(monkeypatch):
    """The keychain of the controller holds the password of bob."""
    monkeypatch.setattr(SecretReference, "reveal", lambda _: "pear-tart-42")


def test_a_missing_account_is_created_then_set_up_in_the_same_run(keychain):
    mac = FakeMac(users={"alice": True})
    outcomes = apply(mac, ACCOUNTS, orchard())
    assert [(o.account, o.record.id, o.status) for o in outcomes] == [
        ("alice", "account:admin", Status.OK),
        ("bob", "account:standard", Status.APPLIED),
        ("bob", "defaults:org.example.weather:Unit", Status.APPLIED),
    ]
    assert mac.created == {"bob": ("Bob Apple", "pear-tart-42\n")}
    (create,) = [call for call in mac.calls if call.argv[0] == "/usr/sbin/sysadminctl"]
    assert create.root
    assert "pear-tart-42" not in create.argv


def test_check_shows_the_records_of_a_missing_account_waiting(keychain):
    outcomes = plan(FakeMac(users={"alice": True}), ACCOUNTS, orchard())
    assert [outcome.status for outcome in outcomes] == [
        Status.OK,
        Status.CHANGE,
        Status.BLOCKED,
    ]
    assert (
        outcomes[2].note == "Waits for the account bob, which this run creates first."
    )


def test_a_missing_account_needs_its_password_in_the_machine_file():
    outcomes = plan(FakeMac(users={"alice": True}), ACCOUNTS, orchard(password=None))
    assert (outcomes[1].status, outcomes[1].current) == (Status.BLOCKED, "absent")
    assert "Name the password of bob" in outcomes[1].note


def test_a_missing_account_takes_the_password_typed_at_the_prompt():
    mac = FakeMac(users={"alice": True})
    outcomes = apply(mac, ACCOUNTS, orchard(TypedSecret("bob", "plum-jam-7")))
    assert outcomes[1].status is Status.APPLIED
    assert mac.created == {"bob": ("Bob Apple", "plum-jam-7\n")}


def test_a_run_that_asked_for_no_password_blocks_a_missing_account():
    outcomes = plan(
        FakeMac(users={"alice": True}), ACCOUNTS, orchard(TypedSecret("bob"))
    )
    assert (outcomes[1].status, outcomes[1].note) == (
        Status.BLOCKED,
        "apply asks for the password of bob, then creates it.",
    )


def test_an_account_of_the_other_kind_is_blocked():
    outcomes = plan(FakeMac(users={"alice": True, "bob": True}), ACCOUNTS, orchard())
    assert (outcomes[1].status, outcomes[1].current) == (Status.BLOCKED, "admin")
    assert "Make bob a standard account" in outcomes[1].note
    assert outcomes[2].status is Status.CHANGE
