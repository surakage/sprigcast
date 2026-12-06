"""Every change to a store plugin raises its version, or people who already added it keep the old copy: SprigCast only
copies a store plugin over yours when the shipped version is higher (plugin_store.refresh_installed). Dew, build 48
(2026-12-06): Alerts, Emote Wall, Critter Catch, Punishments and others changed with no version bump.

When this fails: raise "version" in that plugin's PLUGIN (and its "new" line), then refresh the list with
    python tests/test_store_versions.py
"""

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "src" / "sprigcast" / "store"
LIST = Path(__file__).with_name("store_versions.json")


def current() -> dict[str, list]:
    out = {}
    for path in sorted(STORE.glob("*.py")):
        text = path.read_bytes()
        found = re.search(rb'PLUGIN = \{"id": "(\w+)".*?"version": (\d+)', text, re.S)
        if found:
            out[found.group(1).decode()] = [int(found.group(2)), hashlib.sha256(text.replace(b"\r\n", b"\n")).hexdigest()]
    return out


def test_a_changed_store_plugin_has_a_new_version():
    saved = json.loads(LIST.read_text("utf-8"))
    stale = [pid for pid, (version, digest) in current().items()
             if pid in saved and saved[pid][0] == version and saved[pid][1] != digest]
    behind = [pid for pid, (version, _) in current().items() if pid in saved and version < saved[pid][0]]
    assert not stale, f"changed without a new version: {', '.join(stale)} (see this file's top)"
    assert not behind, f"version went down: {', '.join(behind)}"


def test_the_list_knows_every_store_plugin():
    missing = sorted(set(current()) - set(json.loads(LIST.read_text("utf-8"))))
    assert not missing, f"not in tests/store_versions.json yet: {', '.join(missing)} (run python {Path(__file__).name})"


if __name__ == "__main__":
    LIST.write_text(json.dumps(current(), indent=1, sort_keys=True) + "\n", "utf-8")
    sys.stdout.write(f"{LIST.name}: {len(current())} plugins\n")
