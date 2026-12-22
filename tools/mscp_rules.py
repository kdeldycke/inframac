#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Write the macOS rules of an mSCP release to `inframac/data/mscp.toml`.

The macOS Security Compliance Project tags each release in the
`usnistgov/macos_security` repository, like `release_27.1`. The run downloads
the archive of that tag and reads its baselines of macOS: `all_rules` gives
each rule and its section, and the others give the baselines that pick each
rule. The title of each rule comes from its own file. The mSCP page of the docs
compares the records with these rules.

    uv run --script tools/mscp_rules.py release_27.1
"""

from __future__ import annotations

import io
import json
import sys
import tarfile
import urllib.request
from pathlib import Path

import yaml

ARCHIVE_URL = (
    "https://codeload.github.com/usnistgov/macos_security/tar.gz/refs/tags/{release}"
)
"""The archive of a tag of mSCP."""

BASELINES = "src/mscp/data/baselines/macos/"
"""The folder of the baselines of macOS in the archive."""

RULES = "src/mscp/data/rules/"
"""The folder of the rules in the archive, one subfolder per section."""

ALL_RULES = "all_rules"
"""The baseline that lists every rule of macOS, by section."""

OUTPUT = Path(__file__).parents[1] / "inframac" / "data" / "mscp.toml"


def _string(text: str) -> str:
    """`text` as a TOML basic string: JSON escapes are valid in TOML."""
    return json.dumps(text, ensure_ascii=False)


def main() -> None:
    release = sys.argv[1]
    request = urllib.request.Request(
        ARCHIVE_URL.format(release=release), headers={"User-Agent": "mscp-rules"}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        payload = response.read()
    baselines: dict[str, dict] = {}
    titles: dict[str, str] = {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        for member in archive.getmembers():
            if not member.isfile() or not member.name.endswith(".yaml"):
                continue
            path = member.name.partition("/")[2]
            data = archive.extractfile(member)
            if path.startswith(BASELINES):
                name = path.removeprefix(BASELINES)
                baselines[name.rpartition("_macos_")[0]] = yaml.safe_load(data)
            elif path.startswith(RULES):
                rule = yaml.safe_load(data)
                titles[rule["id"]] = rule["title"]
    every = baselines.pop(ALL_RULES)
    sections = {
        rule: part["section"] for part in every["profile"] for rule in part["rules"]
    }
    picked: dict[str, list[str]] = {rule: [] for rule in sections}
    for name, baseline in sorted(baselines.items()):
        for part in baseline["profile"]:
            for rule in part["rules"]:
                picked[rule].append(name)
    lines = [
        f"# The macOS rules of mSCP {release}, and the baselines that pick each one.",
        "# tools/mscp_rules.py writes this file from the tag of the release in",
        "# https://github.com/usnistgov/macos_security: run it again for a new release.",
        f"release = {_string(release)}",
        f"macos = {_string(str(every['platform']['version']))}",
        "",
        "[rules]",
    ]
    for rule in sorted(sections):
        key = (
            rule if rule.replace("_", "").replace("-", "").isalnum() else _string(rule)
        )
        lines.append(
            f"{key} = {{ title = {_string(titles.get(rule, ''))},"
            f" section = {_string(sections[rule])},"
            f" baselines = [{', '.join(map(_string, picked[rule]))}] }}"
        )
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="UTF-8")
    print(f"{OUTPUT}: {len(sections)} rules, {len(baselines)} baselines")


if __name__ == "__main__":
    main()
