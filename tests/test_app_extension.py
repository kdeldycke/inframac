"""The `app-extension` records: the election of an app extension in PlugInKit."""

from __future__ import annotations

import pytest

from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.inventory import Account

from .fake_mac import FakeMac
from .test_engine import apply, machine, plan, records

EXTENSION = "org.example.orchard.autofill"

APP_EXTENSION = """
[[app-extension]]
extension = "org.example.orchard.autofill"
enabled = {value}
roles = ["owner"]
"""

READ = ("/usr/bin/pluginkit", "-m", "-i", EXTENSION)
"""The command that reads the election."""


@pytest.mark.parametrize(
    ("enabled", "before", "after", "election"),
    [(True, "-", "+", "use"), (False, "+", "-", "ignore"), (True, " ", "+", "use")],
)
def test_an_app_extension_record_sets_the_election(enabled, before, after, election):
    """The record writes as the account of the connection, with no root."""
    mac = FakeMac(app_extensions={EXTENSION: before})
    (outcome,) = apply(mac, APP_EXTENSION.format(value=str(enabled).lower()))
    assert outcome.status is Status.APPLIED
    assert mac.app_extensions[EXTENSION] == after
    writes = [
        call for call in mac.calls if call.argv[:2] == ("/usr/bin/pluginkit", "-e")
    ]
    assert [(call.argv, call.root, call.account) for call in writes] == [
        (("/usr/bin/pluginkit", "-e", election, "-i", EXTENSION), False, None)
    ]


@pytest.mark.parametrize(
    ("election", "current"), [("-", "off"), (" ", "default"), ("=", "superseded")]
)
def test_an_app_extension_record_reports_the_election(election, current):
    mac = FakeMac(app_extensions={EXTENSION: election})
    (outcome,) = plan(mac, APP_EXTENSION.format(value="true"))
    assert (outcome.status, outcome.current, outcome.desired) == (
        Status.CHANGE,
        current,
        "on",
    )


def test_an_app_extension_record_that_holds_changes_nothing():
    mac = FakeMac(app_extensions={EXTENSION: "+"})
    (outcome,) = plan(mac, APP_EXTENSION.format(value="true"))
    assert (outcome.status, outcome.current, outcome.desired) == (
        Status.OK,
        "on",
        "on",
    )


def test_an_app_extension_record_waits_for_its_app():
    """`pluginkit -e` exits 0 for an extension that no app holds: no write."""
    mac = FakeMac()
    (outcome,) = apply(mac, APP_EXTENSION.format(value="true"))
    assert (outcome.status, outcome.current) == (Status.BLOCKED, "absent")
    assert "install its app" in outcome.note
    assert not [
        call for call in mac.calls if call.argv[:2] == ("/usr/bin/pluginkit", "-e")
    ]


def test_an_app_extension_record_sets_another_account_through_its_bootstrap():
    """`sudo -u` alone does not reach the PlugInKit of another account."""
    mac = FakeMac(app_extensions={EXTENSION: "-"})
    target = machine(Account("alice", ("admin",)), Account("bob", ("owner",)))
    (outcome,) = apply(mac, APP_EXTENSION.format(value="true"), target)
    assert outcome.status is Status.APPLIED
    assert mac.app_extensions[EXTENSION] == "+"
    bootstrap = ("/bin/launchctl", "asuser", "501", "/usr/bin/sudo", "-H", "-u", "bob")
    write = (*bootstrap, "/usr/bin/pluginkit", "-e", "use", "-i", EXTENSION)
    calls = [call for call in mac.calls if "/usr/bin/pluginkit" in call.argv]
    assert [(call.argv, call.root, call.account) for call in calls] == [
        ((*bootstrap, *READ), True, None),
        (write, True, None),
        ((*bootstrap, *READ), True, None),
    ]


@pytest.mark.parametrize(
    ("answer", "note"),
    [
        ((1, "match: Connection invalid"), "exited with 1: match: Connection invalid"),
        ((0, "maybe\n"), "Cannot read the answer of pluginkit: maybe"),
    ],
)
def test_an_app_extension_record_reports_a_read_that_fails(answer, note):
    mac = FakeMac(outputs={READ: answer})
    (outcome,) = plan(mac, APP_EXTENSION.format(value="true"))
    assert outcome.status is Status.ERROR
    assert note in outcome.note


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ('extension = "orchard autofill"\nenabled = true', "not a bundle identifier"),
        (f'extension = "{EXTENSION}"\nenabled = "yes"', "takes true or false"),
        (f'extension = "{EXTENSION}"\nenabled = true\nroot = true', "drop root"),
    ],
)
def test_an_app_extension_record_refuses_a_bad_table(table, message):
    with pytest.raises(RecordError, match=message):
        records(f'[[app-extension]]\n{table}\nroles = ["owner"]\n')
