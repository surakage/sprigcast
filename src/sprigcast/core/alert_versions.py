"""Alerts' versions and the streamer's own alerts (user 2026-12-29 "there is no option to create custom and different
variations of an alert", "Add all five"): which version of an alert an event gets, what each is called, and My Alerts.
Plain data in the plugin's settings; no Qt, no drawing.

settings["versions"]: [{"id", "for": "twitch:cheer", "rule", "value", "set": {part: value}}]. The everyday alert is
the settings' own keys (cheer_text...), never in the list. A part that isn't in `set` is the everyday alert's.
settings["my_alerts"]: [{"id", "name", "on", "command", "who", "wait", "set": {part: value}}].

Which one plays: an exact amount or a picked reward, then the highest amount reached, then a tier, then the random ones
sharing with the everyday alert. Two with the same rule share too. One event always gets the same answer: it's asked
many times while its alert shows.
"""

from __future__ import annotations

import uuid
import zlib
from typing import Any

VERSIONS = "versions"
MINE = "my_alerts"
MINE_KIND = "mine"  # the event kind one of My Alerts plays as (never on the event bus)
FORCED = "version:"  # a made-up event's ref: play this version ("version:" alone: the everyday one)
MOST_VERSIONS = 30  # of one alert
MOST_MINE = 60
MOST_NAME = 40
WHO = ("everyone", "subscribers", "vips", "moderators")

AMOUNTS = ("at_least", "exactly")
# the rules each kind can have, in the order the pick lists them
RULES: dict[str, tuple[str, ...]] = {
    "follow": ("random",), "sub": ("tier", "random"), "resub": (*AMOUNTS, "tier", "random"),
    "gift": (*AMOUNTS, "tier", "random"), "cheer": (*AMOUNTS, "random"), "raid": (*AMOUNTS, "random"),
    "redeem": ("reward", "random"), "share": ("random",), "likes": (*AMOUNTS, "random"),
    "hype": ("random",), "hello": ("random",)}  # (Twitch says a train started, not each level)
RULE_NAMES = {"at_least": "At Least", "exactly": "Exactly", "tier": "Tier", "reward": "Reward", "random": "Random"}
TIERS = (("1", "Tier 1"), ("2", "Tier 2"), ("3", "Tier 3"), ("prime", "Prime"))
_RANK = {"exactly": 4, "reward": 4, "at_least": 3, "tier": 2, "random": 1}


def rules_for(place: str, kind: str) -> tuple[str, ...]:
    """What Plays When offers for one alert: only Twitch has tiers."""
    return tuple(r for r in RULES.get(kind, ()) if r != "tier" or place == "twitch")


def _number(value: Any) -> int:
    try:
        return max(0, min(10 ** 9, int(float(value or 0))))
    except (TypeError, ValueError, OverflowError):
        return 0


def _rows(settings: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = settings.get(key)
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, (list, tuple)) else []


def _parts(row: dict[str, Any]) -> dict[str, Any]:
    return row["set"] if isinstance(row.get("set"), dict) else {}


def new_id() -> str:
    return uuid.uuid4().hex[:8]


# Exact Bits, the five slots before versions (bits1_amount...), are read as versions until the page saves them as such
OLD_SLOTS = 5
OLD_PARTS = ("text", "media", "sound", "scene")


def _old_slots(settings: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for n in range(1, OLD_SLOTS + 1):
        bits = _number(settings.get(f"bits{n}_amount"))
        if bits:
            made = {p: str(settings.get(f"bits{n}_{p}") or "").strip() for p in OLD_PARTS}
            out.append({"id": f"bits{n}", "for": "twitch:cheer", "rule": "exactly", "value": bits,
                        "set": {p: v for p, v in made.items() if v}})
    return out


def adopt(settings: dict[str, Any]) -> dict[str, Any]:
    """What to save so Exact Bits are versions from now on ({} when there are none): the slots are emptied."""
    old = _old_slots(settings)
    if not old:
        return {}
    return {VERSIONS: [*_rows(settings, VERSIONS), *old], **{f"bits{n}_amount": 0 for n in range(1, OLD_SLOTS + 1)}}


def versions(settings: dict[str, Any], place: str, kind: str) -> list[dict[str, Any]]:
    """One alert's versions, without the everyday one."""
    which = f"{place or 'twitch'}:{kind}"
    out = [r for r in _rows(settings, VERSIONS) if r.get("for") == which and r.get("id")
           and r.get("rule") in rules_for(place or "twitch", kind)]
    return out + (_old_slots(settings) if which == "twitch:cheer" else [])


def _fits(row: dict[str, Any], event) -> bool:
    rule, value = row["rule"], row.get("value")
    if rule in AMOUNTS:
        amount = _number(value)
        return amount > 0 and (event.amount == amount if rule == "exactly" else event.amount >= amount)
    if rule == "tier":
        return str(value or "1") == str(event.tier or "1")
    if rule == "reward":
        want = str(value or "").strip().lower()
        return bool(want) and want in (str(event.reward or "").strip().lower(), str(event.reward_id or "").lower())
    return rule == "random"


def pick(settings: dict[str, Any], event) -> dict[str, Any] | None:
    """The version this event plays; None: the everyday alert."""
    rows = versions(settings, event.platform, event.kind)
    ref = str(event.ref or "")
    if event.test and ref.startswith(FORCED):
        return next((r for r in rows if r["id"] == ref[len(FORCED):]), None)
    best, fits = (0, 0), []
    for row in rows:
        if _fits(row, event):
            rank = (_RANK[row["rule"]], _number(row.get("value")) if row["rule"] == "at_least" else 0)
            if rank >= best:
                best, fits = rank, [*(fits if rank == best else ()), row]
    if best[0] == _RANK["random"]:
        fits = [None, *fits]  # the everyday alert takes its turn among the random ones
    if len(fits) < 2:
        return fits[0] if fits else None
    seed = f"{event.platform}|{event.kind}|{event.user_id or event.user}|{event.id}|{event.at}"
    return fits[zlib.crc32(seed.encode()) % len(fits)]


def amount_reached(settings: dict[str, Any], event) -> bool:
    """A version made for this amount: it shows even under Fewest Bits or Fewest Raiders."""
    row = pick(settings, event)
    return row is not None and row["rule"] in AMOUNTS


# Names --------------------------------------------------------------------------------------------------------

EVERYDAY = {"follow": "Every Follow", "sub": "Every Sub", "resub": "Every Resub", "gift": "Every Gift",
            "cheer": "Every Cheer", "raid": "Every Raid", "redeem": "Every Reward", "share": "Every Share",
            "likes": "Every Milestone", "hype": "Every Train", "hello": "Every Hello"}
EVERYDAY_AT = {("youtube", "follow"): "Every Subscriber", ("youtube", "sub"): "Every Member",
               ("youtube", "resub"): "Every Milestone", ("youtube", "cheer"): "Every Super Chat",
               ("kick", "cheer"): "Every Kicks", ("tiktok", "cheer"): "Every Gift"}


def everyday_name(place: str, kind: str) -> str:
    return EVERYDAY_AT.get((place, kind)) or EVERYDAY.get(kind, "Every Time")


def rule_words(row: dict[str, Any], reward_names: dict[str, str] | None = None) -> str:
    """A version's name, from its rule: "1,000 or More", "Exactly 69", "Tier 3", "6 Months or More", "Random"."""
    rule, value = row.get("rule"), row.get("value")
    if rule in AMOUNTS:
        n = _number(value)
        months = str(row.get("for", "")).endswith(":resub")
        what = f"{n:,} Month{'' if n == 1 else 's'}" if months else f"{n:,}"
        return f"Exactly {what}" if rule == "exactly" else f"{what} or More"
    if rule == "tier":
        return dict(TIERS).get(str(value or "1"), "Tier 1")
    if rule == "reward":
        value = str(value or "").strip()
        return (reward_names or {}).get(value, value) or "Pick a Reward"
    return "Random"


def names(rows: list[dict[str, Any]], reward_names: dict[str, str] | None = None) -> list[str]:
    """Every tile's name; a second one with the same rule gets a 2."""
    seen: dict[str, int] = {}
    out = []
    for row in rows:
        name = rule_words(row, reward_names)
        seen[name] = seen.get(name, 0) + 1
        out.append(f"{name} {seen[name]}" if seen[name] > 1 else name)
    return out


def new_version(place: str, kind: str, parts: dict[str, Any]) -> dict[str, Any]:
    """A new version, set as `parts` (a copy of the picked one's), with this alert's first rule."""
    rule = rules_for(place, kind)[0]
    start = {"at_least": {"cheer": 100, "resub": 6, "gift": 5, "raid": 10, "likes": 1000}.get(kind, 1),
             "tier": "1", "reward": ""}.get(rule, "")
    if place != "twitch" and kind == "cheer":
        start = 10
    return {"id": new_id(), "for": f"{place}:{kind}", "rule": rule, "value": start, "set": dict(parts)}


def sample_event(event, row: dict[str, Any] | None):
    """A made-up event that this version (None: the everyday one) would play for: Test plays the one picked."""
    from dataclasses import replace

    more: dict[str, Any] = {"ref": FORCED + (row["id"] if row else ""), "test": True}
    if row and row["rule"] in AMOUNTS and _number(row.get("value")):
        n = _number(row["value"])
        more["amount"] = n
        if event.money:  # "$5.00" for a Super Chat, "100 Kicks", "5 coins"
            more["money"] = f"${n:,}.00" if event.platform == "youtube" else f"{n:,} {event.money.split()[-1]}"
        if event.kind == "cheer" and event.platform in ("twitch", ""):
            more["text"] = ""  # ("Cheer500 nice play" wouldn't match)
    elif row and row["rule"] == "tier":
        more["tier"] = str(row.get("value") or "1")
    elif row and row["rule"] == "reward" and row.get("value"):
        more["reward"] = str(row["value"])
    return replace(event, **more)


# My Alerts ----------------------------------------------------------------------------------------------------


def word_of(row: dict[str, Any]) -> str:
    """Its chat command, without the "!" and small ("" when it has none)."""
    return "".join(str(row.get("command") or "").strip().lstrip("!").lower().split())[:30]


def mine(settings: dict[str, Any]) -> list[dict[str, Any]]:
    return [r for r in _rows(settings, MINE) if r.get("id")]


def find(settings: dict[str, Any], which: str) -> dict[str, Any] | None:
    """One of My Alerts by its id or its name (any capitals)."""
    rows, want = mine(settings), str(which or "").strip()
    return next((r for r in rows if r["id"] == want), None) or next(
        (r for r in rows if want and str(r.get("name") or "").strip().lower() == want.lower()), None)


def new_mine(settings: dict[str, Any], parts: dict[str, Any]) -> dict[str, Any]:
    taken, name, n = {str(r.get("name") or "").lower() for r in mine(settings)}, "My Alert", 1
    while name.lower() in taken:
        n += 1
        name = f"My Alert {n}"
    return {"id": new_id(), "name": name, "on": True, "command": "", "who": "everyone", "wait": 30,
            "set": dict(parts)}


def chat_words(settings: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """{command: its alert}, those switched on; the first one with a word has it."""
    out: dict[str, dict[str, Any]] = {}
    for row in mine(settings):
        word = word_of(row)
        if word and row.get("on", True):
            out.setdefault(word, row)
    return out


def overlay(settings: dict[str, Any], event, key, default_parts: dict[str, Any]) -> dict[str, Any]:
    """The settings with this event's version (or own alert) in place of the everyday alert's. `key(part)`: the
    everyday setting's name; `default_parts`: what an own alert starts from."""
    if event.kind == MINE_KIND:
        row = find(settings, event.reward_id) or {}
        return {**settings, **{key(p): v for p, v in {**default_parts, **_parts(row)}.items()}}
    row = pick(settings, event)
    if row is None or not _parts(row):
        return settings
    return {**settings, **{key(p): v for p, v in _parts(row).items()}}
