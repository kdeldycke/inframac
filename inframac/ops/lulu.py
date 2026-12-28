"""LuLu records: a rule of the LuLu firewall for a signed program, added once.

```{code-block} toml
[[lulu-rule]]
path = "/Applications/Helium.app/Contents/Frameworks/Helium Framework.framework/Helpers/Helium Helper.app"
roles = ["workstation"]
```

LuLu 4.6.0 keeps its rules in `/Library/Objective-See/LuLu/rules.plist`, a keyed
archive of `NSKeyedArchiver` that root owns. Its system extension reads the file
at start only, and writes it at each change of a rule. LuLu files the rules of a
program under a key: the signing identifier for a program that Apple or the App
Store signs, and the identifier with the first authority of the signature for a
program signed with a Developer ID, like
`net.imput.helium.helper:Developer ID Application: imput LLC (S4Q33XPHB4)`.
The path of a program, which holds its version in an app like Helium, is not in
the key: so a rule holds across the updates of the app.

The facts are the signature of `path`, which `codesign` reads, and the rules,
which travel in base64: the XML of `plutil` holds the references of a keyed
archive as plain dictionaries, which `plistlib` cannot write back. The record adds a rule only for a program that has
no rule: a rule that the person changes in LuLu stays as it is. The rule allows
or blocks every address and port, like the buttons of an alert of LuLu with its
default options.

A change adds the program to the archive, then writes the file as root, with
the previous file kept beside it as `rules.plist.inframac-backup`. It then stops
the extension: launchd starts it again at once, and the extension reads the new
file. When no new extension keeps running, the change puts the previous file
back and fails: LuLu stops on rules that it cannot read, and an extension that
did not stop keeps the old rules, which it writes back at its next change. An
extension that does not run reads the new file at its next start. On macOS
27.2.1, LuLu 4.6.0 started again within seconds, wrote the rules back with the
new rule, and blocked the program of a new block rule at once.

Without a rules file, LuLu never started: its first start writes its default
rules, and the record waits for it. A LuLu profile keeps its rules in a folder
of its own, which the record does not write.
"""

from __future__ import annotations

import base64
import copy
import plistlib
import posixpath
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, ClassVar, Final
from xml.parsers.expat import ExpatError

from ..engine.plan import Status, Step
from ..engine.records import Record

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ..engine.plan import Outcome, Scope


LULU_FOLDER: Final = "/Library/Objective-See/LuLu"
"""Where LuLu keeps its preferences and its rules."""

RULES: Final = f"{LULU_FOLDER}/rules.plist"
"""The rules of LuLu, which no profile holds."""

PREFERENCES: Final = f"{LULU_FOLDER}/preferences.plist"
"""The preferences of LuLu: `currentProfile` names the folder of an active
profile."""

BASE64: Final = "/usr/bin/base64"
CODESIGN: Final = "/usr/bin/codesign"
PLUTIL: Final = "/usr/bin/plutil"

ACTIONS: Final = {"allow": 1, "block": 0}
"""The `action` of a rule of LuLu for each value of the record."""

APPLE_SIGNERS: Final = frozenset({"Software Signing", "macOS Software Signing"})
"""The first authority of a program that Apple signs: `Software Signing` on
macOS 15, `macOS Software Signing` on macOS 27.3. A report of 2026 says that
macOS 26.6 renamed it."""

APP_STORE_SIGNERS: Final = (
    "Apple Mac OS Application Signing",
    "Apple iPhone OS Application Signing",
)
"""The first authority of an app of the App Store."""

APPLE_ROOT: Final = "Apple Root CA"
"""The last authority of a chain that Apple issued, like a Developer ID."""

APPLE: Final = 1
APP_STORE: Final = 2
DEVELOPER_ID: Final = 3
"""The signers of LuLu that key a program by its signature: the values of its
`Signer` enumeration, which counts `None`, `Apple`, `AppStore`, `DevID` and
`AdHoc` from 0."""

USER_RULE: Final = 3
"""The `type` of a rule that the person creates, `RULE_TYPE_USER` of LuLu."""

ANY: Final = "*"
"""Any address, or any port, in a rule of LuLu."""

APPLE_EPOCH: Final = datetime(2001, 1, 1, tzinfo=UTC)
"""The origin of the time of an `NSDate` in a keyed archive."""

CLASSES: Final = {
    "NSDate": ["NSDate", "NSObject"],
    "NSMutableArray": ["NSMutableArray", "NSArray", "NSObject"],
    "NSMutableDictionary": ["NSMutableDictionary", "NSDictionary", "NSObject"],
    "NSMutableSet": ["NSMutableSet", "NSSet", "NSObject"],
    "Rule": ["Rule", "NSObject"],
}
"""The classes of the objects that the record adds to the archive, with their
ancestors, as LuLu 4.6.0 archives them."""

WRITE_SCRIPT: Final = """\
set -eu
rules=$1
new="$rules.inframac-new"
backup="$rules.inframac-backup"
pattern='/com[.]objective-see[.]lulu[.]extension$'
trap '/bin/rm -f "$new"' EXIT
/usr/bin/base64 -d > "$new"
/usr/bin/plutil -lint -s "$new"
/usr/sbin/chown root:wheel "$new"
/bin/chmod 644 "$new"
/bin/cp -p "$rules" "$backup"
/bin/mv -f "$new" "$rules"
trap - EXIT
old=$(/usr/bin/pgrep -f "$pattern" || true)
if [ -z "$old" ]; then exit 0; fi
/usr/bin/pkill -TERM -f "$pattern" || true
pid=
tries=0
while [ "$tries" -lt 30 ]; do
  pid=$(/usr/bin/pgrep -f "$pattern" || true)
  if [ -n "$pid" ] && [ "$pid" != "$old" ]; then break; fi
  tries=$((tries + 1))
  /bin/sleep 1
done
/bin/sleep 3
if [ -n "$pid" ] && [ "$pid" != "$old" ] &&
  [ "$(/usr/bin/pgrep -f "$pattern" || true)" = "$pid" ]; then
  exit 0
fi
echo "The extension of LuLu did not start again: the previous rules are back." >&2
/bin/cp -p "$backup" "$rules"
/usr/bin/pkill -TERM -f "$pattern" || true
exit 1
"""
"""Write the archive read in base64 from stdin over the rules, with the previous
rules kept beside them. Then stop the extension, which launchd starts again,
and check that a new one keeps running. Argument: the rules file."""

RESTART_TIMEOUT: Final = 120.0
"""Seconds before the change stops: the extension starts again within seconds."""


@dataclass(frozen=True)
class Signature:
    """What `codesign` reads of the signature of a program."""

    identifier: str
    """The signing identifier, like `net.imput.helium.helper`."""

    authorities: tuple[str, ...]
    """The chain of the signature, from the signer to the root."""

    path: str
    """The program: the app bundle of the executable, or the executable."""


def parse_signature(text: str) -> Signature | None:
    """The signature that `codesign -dv --verbose=2` prints on stderr, or `None`
    for a program with no identifier."""
    fields: dict[str, list[str]] = {}
    for line in text.splitlines():
        name, sign, value = line.partition("=")
        if sign:
            fields.setdefault(name, []).append(value)
    identifier = next(iter(fields.get("Identifier", ())), "")
    executable = next(iter(fields.get("Executable", ())), "")
    if not identifier or not executable:
        return None
    bundle, separator, _ = executable.partition(".app/Contents/MacOS/")
    return Signature(
        identifier,
        tuple(fields.get("Authority", ())),
        f"{bundle}.app" if separator else executable,
    )


def rule_key(signature: Signature) -> tuple[str, int]:
    """The key of the rules of a program in LuLu, and the signer of LuLu.

    Like `Process.m` of LuLu 4.6.0: the identifier for Apple and the App Store,
    the identifier and the first authority for another chain that Apple issued,
    like a Developer ID, and the path for any other program. LuLu picks the
    signer with code requirements, like `anchor apple generic`: the chain that
    `codesign` prints gives the same answer.
    """
    authorities = signature.authorities
    first = authorities[0] if authorities else ""
    if first in APPLE_SIGNERS:
        return signature.identifier, APPLE
    if first.startswith(APP_STORE_SIGNERS):
        return signature.identifier, APP_STORE
    if authorities and authorities[-1] == APPLE_ROOT:
        return f"{signature.identifier}:{first}", DEVELOPER_ID
    return signature.path, 0


def _object(archive: dict[str, Any], reference: Any) -> Any:
    """The object of the archive that `reference` points to."""
    objects = archive["$objects"]
    return objects[reference.data] if isinstance(reference, plistlib.UID) else reference


def _entries(archive: dict[str, Any]) -> dict[str, Any]:
    """The entries of the root dictionary of the archive, by key."""
    root = _object(archive, archive["$top"]["root"])
    return {
        _object(archive, key): value
        for key, value in zip(root["NS.keys"], root["NS.objects"], strict=True)
    }


def rule_actions(archive: dict[str, Any], key: str) -> list[str]:
    """The action of each rule that the archive holds for `key`."""
    entry = _entries(archive).get(key)
    if entry is None:
        return []
    fields = _object(archive, entry)
    named = {
        _object(archive, name): value
        for name, value in zip(fields["NS.keys"], fields["NS.objects"], strict=True)
    }
    rules = _object(archive, named.get("rules"))
    names = {number: name for name, number in ACTIONS.items()}
    actions = []
    for reference in rules.get("NS.objects", ()) if isinstance(rules, dict) else ():
        action = _object(archive, _object(archive, reference).get("action"))
        actions.append(names.get(action, str(action)))
    return actions


def add_rule(
    archive: dict[str, Any],
    signature: Signature,
    *,
    action: str,
    created: datetime,
    rule_id: str,
) -> dict[str, Any]:
    """A copy of the archive with a rule for the program of `signature`.

    The new objects go at the end of `$objects`: the objects of the other rules
    keep their place, and so the file that LuLu wrote.
    """
    archive = copy.deepcopy(archive)
    objects: list[Any] = archive["$objects"]
    classes = {
        item["$classname"]: index
        for index, item in enumerate(objects)
        if isinstance(item, dict) and "$classname" in item
    }

    def add(item: Any) -> plistlib.UID:
        objects.append(item)
        return plistlib.UID(len(objects) - 1)

    def of(name: str) -> plistlib.UID:
        if name not in classes:
            classes[name] = add({"$classname": name, "$classes": CLASSES[name]}).data
        return plistlib.UID(classes[name])

    def dictionary(values: dict[str, plistlib.UID]) -> plistlib.UID:
        return add({
            "NS.keys": [add(name) for name in values],
            "NS.objects": list(values.values()),
            "$class": of("NSMutableDictionary"),
        })

    key, signer = rule_key(signature)
    null = plistlib.UID(0)
    path = add(signature.path)
    signing = dictionary({
        "signatureAuthorities": add({
            "NS.objects": [add(authority) for authority in signature.authorities],
            "$class": of("NSMutableArray"),
        }),
        "signatureIdentifier": add(signature.identifier),
        "signatureSigner": add(signer),
        "signatureStatus": add(0),
    })
    rule = add({
        "$class": of("Rule"),
        "key": add(key),
        "uuid": add(rule_id),
        "pid": null,
        "path": path,
        "name": add(posixpath.splitext(posixpath.basename(signature.path))[0]),
        "csInfo": signing,
        "endpointAddr": add(ANY),
        "endpointHost": null,
        "endpointPort": add(ANY),
        "isEndpointAddrRegex": add(0),
        "type": add(USER_RULE),
        "scope": add(0),
        "action": add(ACTIONS[action]),
        "isDisabled": null,
        "creation": add({
            "NS.time": (created - APPLE_EPOCH).total_seconds(),
            "$class": of("NSDate"),
        }),
        "expiration": null,
    })
    entry = dictionary({
        "rules": add({"NS.objects": [rule], "$class": of("NSMutableArray")}),
        "signingInfo": signing,
        "paths": add({"NS.objects": [path], "$class": of("NSMutableSet")}),
    })
    root = _object(archive, archive["$top"]["root"])
    root["NS.keys"].append(add(key))
    root["NS.objects"].append(entry)
    return archive


def _rules(scope: Scope) -> tuple[str | None, dict[str, Any] | None]:
    """The active profile of LuLu, and its rules, `None` when absent.

    :raises LookupError: when the rules file holds no keyed archive.
    """

    def read() -> tuple[str | None, dict[str, Any] | None]:
        profile, rules = scope.target.run_batch([
            (PLUTIL, "-extract", "currentProfile", "raw", "-o", "-", PREFERENCES),
            (BASE64, "-i", RULES),
        ])
        archive = None
        if rules.ok:
            try:
                archive = plistlib.loads(base64.b64decode(rules.stdout))
            except (ValueError, ExpatError):
                archive = None
            if not isinstance(archive, dict) or "$top" not in archive:
                msg = f"{RULES} holds no keyed archive."
                raise LookupError(msg)
        return profile.stdout.strip() or None if profile.ok else None, archive

    return scope.facts.value(("lulu", "rules"), read)


def _signature(scope: Scope, path: str) -> Signature | None:
    """The signature of `path`, `None` when no program is there."""

    def read() -> Signature | None:
        result = scope.target.run((CODESIGN, "-dv", "--verbose=2", path))
        return parse_signature(result.stderr) if result.ok else None

    return scope.facts.value(("signature", path), read)


@dataclass(frozen=True, kw_only=True)
class LuluRuleRecord(Record):
    """A rule of LuLu for a program, which every address and port share."""

    kind: ClassVar[str] = "lulu-rule"

    path: str
    """The program: an app bundle, or an executable. A link works, like the
    `Helpers` folder of a framework that points to its current version."""

    action: str = "allow"
    """`allow` or `block`."""

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.action not in ACTIONS:
            msg = f"action must be one of {', '.join(sorted(ACTIONS))}."
            raise ValueError(msg)
        if not self.path.startswith("/"):
            msg = "path must be absolute."
            raise ValueError(msg)

    @property
    def identity(self) -> tuple[Any, ...]:
        return ("lulu-rule", self.path)

    @property
    def id(self) -> str:
        return f"lulu-rule:{self.path}"

    def resolve(self, scope: Scope) -> Outcome:
        profile, archive = _rules(scope)
        archive = scope.facts.planned.get(("lulu", "rules"), archive)
        if archive is None:
            return scope.outcome(
                self,
                Status.BLOCKED,
                note="LuLu has no rules yet: open it once, and allow its extension.",
            )
        if profile:
            return scope.outcome(
                self,
                Status.BLOCKED,
                note=f"LuLu uses the profile {profile}: add the rule in LuLu.",
            )
        signature = _signature(scope, self.path)
        if signature is None:
            return scope.outcome(
                self,
                Status.BLOCKED,
                note=f"{self.path} is not installed, or not signed.",
            )
        key, _ = rule_key(signature)
        actions = rule_actions(archive, key)
        if actions:
            current = ", ".join(sorted(set(actions)))
            return scope.outcome(
                self, Status.OK, current=current, desired=f"a rule ({self.action})"
            )
        changed = add_rule(
            archive,
            signature,
            action=self.action,
            created=datetime.now(UTC),
            rule_id=str(uuid.uuid4()).upper(),
        )
        scope.facts.planned["lulu", "rules"] = changed
        encoded = base64.b64encode(plistlib.dumps(changed, fmt=plistlib.FMT_BINARY))
        step = Step(
            ("/bin/sh", "-c", WRITE_SCRIPT, "inframac", RULES),
            root=True,
            input=encoded.decode() + "\n",
            timeout=RESTART_TIMEOUT,
        )
        return scope.outcome(
            self,
            Status.CHANGE,
            current="no rule",
            desired=f"a rule ({self.action}) for {key}",
            steps=(step,),
        )
