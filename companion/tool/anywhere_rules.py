"""Writes lib/api/anywhere_rules.dart and test/anywhere_rules_cases.json from the PC's away rules.

    python3 tool/anywhere_rules.py   (from companion/, with the PC's src/ beside it)
"""
import importlib.util
import json
import sys
from pathlib import Path

here = Path(__file__).resolve().parent.parent
pc = here.parent / "src/sprigcast/control/anywhere.py"
spec = importlib.util.spec_from_file_location("pc_anywhere", pc)
m = importlib.util.module_from_spec(spec)
sys.modules["pc_anywhere"] = m
spec.loader.exec_module(m)


def lst(x):
    if isinstance(x, frozenset):
        return "{" + ", ".join("'%s'" % i for i in sorted(x)) + "}"
    return "[" + ", ".join("'%s'" % i for i in x) + "]"


(here / "lib/api/anywhere_rules.dart").write_text(f"""// What an away phone may ask, as the PC judges it (src/sprigcast/control/anywhere.py, rule() and hotkey_rule()): the
// phone uses the same lists, so a home-only key leaves an empty slot and a hold key opens the hold sheet instead of
// asking and being refused. Made by tool/anywhere_rules.py; test/anywhere_rules_test.dart checks the PC's answers.

enum AwayRule {{ allowed, hold, homeOnly }}

const _allowedPrefixes = {lst(m._ALLOWED_PREFIXES)};
const _allowed = {lst(m._ALLOWED)};
const _needsHold = {lst(m._NEEDS_HOLD)};
const _neverPrefixes = {lst(m._NEVER_PREFIXES)};
const _hotkeyHold = {lst(m._HOTKEY_HOLD)};
const _hotkeyAllowed = {lst(m._HOTKEY_ALLOWED)};
const _hotkeyAllowedPrefixes = {lst(m._HOTKEY_ALLOWED_PREFIXES)};

/// How the PC treats [action] from a phone linked from anywhere ([hotkey] for hotkey.run).
AwayRule awayRule(String action, {{String? hotkey}}) {{
  if (action == 'hotkey.run') {{
    final h = hotkey ?? '';
    if (h.isEmpty) return AwayRule.homeOnly;
    if (_hotkeyHold.contains(h)) return AwayRule.hold;
    if (_hotkeyAllowed.contains(h) || _hotkeyAllowedPrefixes.any(h.startsWith)) return AwayRule.allowed;
    return AwayRule.homeOnly;
  }}
  if (action.isEmpty) return AwayRule.homeOnly;
  if (_needsHold.contains(action)) return AwayRule.hold;
  if (_allowed.contains(action)) return AwayRule.allowed;
  if (_neverPrefixes.any(action.startsWith)) return AwayRule.homeOnly;
  if (_allowedPrefixes.any(action.startsWith)) return AwayRule.allowed;
  return AwayRule.homeOnly;
}}
""")
extra = ["screenshot.take", "chat.send", "chat.ban", "break.start", "away.settings.set", "phone.anywhere",
         "source.new", "timer.start", "media.play", "bloom.new", "unknown.x", "", "roll.spin", "garden.new",
         "places.list", "replay.save", "settings.open", "clip.save", "lights.set"]
names = sorted(set(list(m._ALLOWED) + list(m._NEEDS_HOLD) + extra))
hotkeys = ["toggle_stream", "toggle_record", "pause_record", "scene:Main", "sound:x", "screenshot", "save_replay",
           "game:x", "", "mute_all", "stand-by:1"]
(here / "test/anywhere_rules_cases.json").write_text(json.dumps(
    {"rules": {n: m.rule(n) for n in names}, "hotkeys": {h: m.hotkey_rule(h) for h in hotkeys}}, indent=1) + "\n")
