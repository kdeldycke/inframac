"""The rules of the LuLu firewall."""

from __future__ import annotations

import plistlib
from datetime import UTC, datetime

import pytest

from inframac.engine.plan import Status
from inframac.engine.records import RecordError
from inframac.ops.lulu import (
    APP_STORE,
    APPLE,
    DEVELOPER_ID,
    Signature,
    add_rule,
    parse_signature,
    rule_actions,
    rule_key,
)

from .fake_mac import FakeMac
from .test_engine import apply, plan, records

ORCHARD = "/Applications/Orchard.app"
"""A program that a Developer ID signs."""

ORCHARD_SIGNATURE = """\
Executable=/Applications/Orchard.app/Contents/MacOS/Orchard
Identifier=org.example.orchard
Format=app bundle with Mach-O thin (arm64)
Authority=Developer ID Application: Orchard Growers (A1B2C3D4E5)
Authority=Developer ID Certification Authority
Authority=Apple Root CA
TeamIdentifier=A1B2C3D4E5
"""

ORCHARD_KEY = (
    "org.example.orchard:Developer ID Application: Orchard Growers (A1B2C3D4E5)"
)

TIDES = "/Applications/Tides.app"
"""A second program that a Developer ID signs."""

TIDES_SIGNATURE = (
    ORCHARD_SIGNATURE
    .replace("Orchard.app", "Tides.app")
    .replace("MacOS/Orchard", "MacOS/Tides")
    .replace("org.example.orchard", "org.example.tides")
)

RULE = """
[[lulu-rule]]
path = "{path}"
roles = ["desktop"]
"""


def empty_rules() -> dict:
    """A keyed archive of LuLu that holds no rule."""
    return {
        "$version": 100000,
        "$archiver": "NSKeyedArchiver",
        "$top": {"root": plistlib.UID(1)},
        "$objects": [
            "$null",
            {"NS.keys": [], "NS.objects": [], "$class": plistlib.UID(2)},
            {
                "$classname": "NSMutableDictionary",
                "$classes": ["NSMutableDictionary", "NSDictionary", "NSObject"],
            },
        ],
    }


def with_rule(archive: dict, signature_text: str, action: str) -> dict:
    """`archive` with a rule for the program that signed `signature_text`."""
    signature = parse_signature(signature_text)
    assert signature is not None
    return add_rule(
        archive,
        signature,
        action=action,
        created=datetime(2026, 12, 21, tzinfo=UTC),
        rule_id="0D1E2F30-4152-6374-8596-A7B8C9D0E1F2",
    )


def lulu_mac(archive: dict | None) -> FakeMac:
    """A Mac with LuLu, its rules, and the two signed programs."""
    return FakeMac(
        lulu_rules=None
        if archive is None
        else plistlib.dumps(archive, fmt=plistlib.FMT_BINARY),
        signatures={ORCHARD: ORCHARD_SIGNATURE, TIDES: TIDES_SIGNATURE},
    )


def with_key(signature_text: str) -> str:
    """The key of LuLu for the program that signed `signature_text`."""
    signature = parse_signature(signature_text)
    assert signature is not None
    return rule_key(signature)[0]


def stored_rules(mac: FakeMac) -> dict:
    assert mac.lulu_rules is not None
    return plistlib.loads(mac.lulu_rules)


def test_parse_signature_names_the_bundle_of_an_app():
    assert parse_signature(ORCHARD_SIGNATURE) == Signature(
        "org.example.orchard",
        (
            "Developer ID Application: Orchard Growers (A1B2C3D4E5)",
            "Developer ID Certification Authority",
            "Apple Root CA",
        ),
        ORCHARD,
    )


def test_parse_signature_needs_an_identifier():
    assert parse_signature("Executable=/usr/local/bin/weather\n") is None


@pytest.mark.parametrize(
    ("authorities", "expected"),
    [
        (
            ("macOS Software Signing", "Apple Code Signing Certification Authority"),
            ("org.example.weather", APPLE),
        ),
        (("Software Signing", "Apple Root CA"), ("org.example.weather", APPLE)),
        (
            ("Apple Mac OS Application Signing", "Apple Root CA"),
            ("org.example.weather", APP_STORE),
        ),
        (
            ("Developer ID Application: Weather (A1B2C3D4E5)", "Apple Root CA"),
            (
                "org.example.weather:Developer ID Application: Weather (A1B2C3D4E5)",
                DEVELOPER_ID,
            ),
        ),
        ((), ("/usr/local/bin/weather", 0)),
    ],
)
def test_rule_key_follows_the_signer_of_the_program(authorities, expected):
    signature = Signature("org.example.weather", authorities, "/usr/local/bin/weather")
    assert rule_key(signature) == expected


def test_a_lulu_rule_waits_for_the_first_start_of_lulu():
    (outcome,) = plan(lulu_mac(None), RULE.format(path=ORCHARD))
    assert outcome.status is Status.BLOCKED
    assert "open it once" in outcome.note


@pytest.mark.parametrize(
    "rules",
    [
        b"",
        plistlib.dumps(empty_rules(), fmt=plistlib.FMT_BINARY)[:40],
        plistlib.dumps({"rain": "hail"}, fmt=plistlib.FMT_XML)[:80],
        plistlib.dumps(["rain", "hail"], fmt=plistlib.FMT_BINARY),
    ],
    ids=["empty", "cut-short", "cut-short-xml", "array"],
)
def test_a_lulu_rule_reports_rules_that_do_not_read(rules):
    mac = lulu_mac(empty_rules())
    mac.lulu_rules = rules
    (outcome,) = plan(mac, RULE.format(path=ORCHARD))
    assert outcome.status is Status.ERROR
    assert "rules.plist holds no keyed archive" in outcome.note


def test_a_lulu_rule_waits_for_its_program():
    (outcome,) = plan(
        lulu_mac(empty_rules()), RULE.format(path="/Applications/Hail.app")
    )
    assert outcome.status is Status.BLOCKED
    assert "/Applications/Hail.app is not installed" in outcome.note


def test_a_lulu_rule_leaves_the_rules_of_a_profile_alone():
    mac = lulu_mac(empty_rules())
    mac.lulu_profile = "/Library/Objective-See/LuLu/Profiles/Travel"
    (outcome,) = plan(mac, RULE.format(path=ORCHARD))
    assert outcome.status is Status.BLOCKED
    assert "Travel" in outcome.note


def test_a_lulu_rule_adds_its_rule_then_restarts_the_extension():
    mac = lulu_mac(with_rule(empty_rules(), TIDES_SIGNATURE, "block"))
    (outcome,) = apply(mac, RULE.format(path=ORCHARD))
    assert outcome.status is Status.APPLIED
    rules = stored_rules(mac)
    assert rule_actions(rules, ORCHARD_KEY) == ["allow"]
    # The rule that was there before stays as it was.
    assert rule_actions(rules, with_key(TIDES_SIGNATURE)) == ["block"]
    assert mac.lulu_restarts == 1
    (write,) = [call for call in mac.calls if call.argv[:2] == ("/bin/sh", "-c")]
    assert write.root


def test_a_lulu_rule_keeps_a_rule_that_the_person_changed():
    mac = lulu_mac(with_rule(empty_rules(), ORCHARD_SIGNATURE, "block"))
    (outcome,) = plan(mac, RULE.format(path=ORCHARD))
    assert outcome.status is Status.OK
    assert outcome.current == "block"
    assert outcome.steps == ()


def test_two_lulu_rules_of_one_run_build_on_each_other():
    mac = lulu_mac(empty_rules())
    text = RULE.format(path=ORCHARD) + RULE.format(path=TIDES)
    outcomes = apply(mac, text)
    assert [outcome.status for outcome in outcomes] == [Status.APPLIED] * 2
    rules = stored_rules(mac)
    assert rule_actions(rules, ORCHARD_KEY) == ["allow"]
    assert rule_actions(rules, with_key(TIDES_SIGNATURE)) == ["allow"]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ('path = "/Applications/Orchard.app"\naction = "ignore"', "action"),
        ('path = "Orchard.app"', "absolute"),
    ],
)
def test_a_lulu_rule_needs_a_known_action_and_an_absolute_path(fields, message):
    with pytest.raises(RecordError, match=message):
        records(f'[[lulu-rule]]\n{fields}\nroles = ["desktop"]\n')
