"""Chat levels: viewers gain XP beside their points, level up in chat, earn titles, and (Twitch) VIP at a level.

The user (2026-12-20): "they level up, so they gain xp beside the points ... a level up message, also have xp from
playing games and other features within the app, and it tracks them in the chat for kick, twitch and youtube
separately.. ignore bots and ur own accounts, and after a certain amount of level up they get a title in chat, so
whenever the bot respond to them they use the title and then there username", "depending on a certain level they
unlock vip status", "in twitch".

XP lives in each viewer's Chat Bot points row (chat-bot-points.json, per signed-in account), so each place keeps its
own: a Twitch viewer and a Kick viewer with the same name are two viewers. Plain math here, no Qt, no web calls; the
Chat Bot (chat_bot.py) gives XP and says the level-ups.

Where XP comes from (each a setting, 0 = none):
* per_message: a chat line, at most once per viewer every message_gap_s (no farming by spamming),
* per_watch: each time watching earns points (Points' every_min, for the ones who chatted lately),
* per_game: a points game played (Hickory's games), per_reward: a store plugin's thank-you (First Five, Roll Call...).

Settings (user 2026-12-20 "set it up in the settings ... tabbed for platform"): the XP rates, the level curve and
the titles are shared; each place's tab ("platforms") has its own on/off, level-up words and, Twitch only, the
level that gives VIP (0 = never: VIP is earned only once you pick a level).

Levels: level 1 needs `base` XP, each next level `growth` more than the one before (100, 150, 200... by default).
Titles: the highest title reached goes before the name wherever the bot names them ({user}): "Sprout Fern".
VIP (Twitch only, off until vip_level is set): reaching that level makes them a VIP of your channel, once. Kick's
public API has no VIP or OG role call and YouTube has no VIP role (only moderators), so there it's the title only.
"""

from __future__ import annotations

from typing import Any

PLACES = ("twitch", "youtube", "kick")
LEVEL_TEXT = "🎉 {user} reached level {level}!"
TITLE_TEXT = "🌱 {user} reached level {level} and is now a {title}!"
TITLES = [{"level": 5, "title": "Seedling"}, {"level": 10, "title": "Sprout"}, {"level": 20, "title": "Bloom"},
          {"level": 35, "title": "Grove Keeper"}, {"level": 50, "title": "Ancient Sloth"}]
MOST_TITLES = 20
TITLE_LEN = 24
MAX_LEVEL = 1000


VIP_PLACES = ("twitch",)  # where a level can give a role (Kick's API has no VIP/OG call; YouTube has no VIP)


def place_defaults(platform: str) -> dict[str, Any]:
    """One place's own tab: on there, its level-up words, and (Twitch) the level that gives VIP (0 = never)."""
    out = {"enabled": True, "announce": True, "text": LEVEL_TEXT, "title_text": TITLE_TEXT}
    if platform in VIP_PLACES:
        out["vip_level"] = 0
    return out


def defaults() -> dict[str, Any]:
    """Shared by every place (user 2026-12-20 "you can share the title and xp rate"): the XP rates, the level
    curve, the titles; each place has its own tab under "platforms". "places" = the ones on (made by clean())."""
    return {"enabled": False, "per_message": 5, "message_gap_s": 60, "per_watch": 20, "per_game": 10,
            "per_reward": 10, "base": 100, "growth": 50, "titles": [dict(t) for t in TITLES],
            "titles_in_replies": True, "level_word": "level",
            "platforms": {p: place_defaults(p) for p in PLACES}, "places": list(PLACES)}


def _int(value, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def clean(raw: Any, word_ok=lambda w: True) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    base = defaults()
    out = dict(base)
    out["enabled"] = bool(raw.get("enabled", False))
    for key, low, high in (("per_message", 0, 1000), ("message_gap_s", 0, 3600), ("per_watch", 0, 10000),
                           ("per_game", 0, 10000), ("per_reward", 0, 10000), ("base", 10, 100000),
                           ("growth", 0, 100000)):
        out[key] = _int(raw.get(key), base[key], low, high)
    out["titles_in_replies"] = bool(raw.get("titles_in_replies", True))
    given = raw.get("platforms") if isinstance(raw.get("platforms"), dict) else {}
    out["platforms"] = {}
    for platform in PLACES:
        mine = given.get(platform) if isinstance(given.get(platform), dict) else {}
        place = place_defaults(platform)
        place["enabled"] = bool(mine.get("enabled", True))
        place["announce"] = bool(mine.get("announce", True))
        place["text"] = str(mine.get("text") or "").strip()[:300] or LEVEL_TEXT
        place["title_text"] = str(mine.get("title_text") or "").strip()[:300] or TITLE_TEXT
        if "vip_level" in place:
            place["vip_level"] = _int(mine.get("vip_level"), 0, 0, MAX_LEVEL)
        out["platforms"][platform] = place
    out["places"] = [p for p in PLACES if out["platforms"][p]["enabled"]]
    titles, seen = [], set()
    for item in raw.get("titles", base["titles"]) or []:
        if not isinstance(item, dict):
            continue
        level = _int(item.get("level"), 0, 1, MAX_LEVEL)
        title = " ".join(str(item.get("title") or "").split())[:TITLE_LEN]
        if level and title and level not in seen:
            seen.add(level)
            titles.append({"level": level, "title": title})
    out["titles"] = sorted(titles, key=lambda t: t["level"])[:MOST_TITLES]
    word = str(raw.get("level_word") or base["level_word"]).strip().lstrip("!").lower()[:30]
    out["level_word"] = word if word and word_ok(word) else base["level_word"]
    return out


def need(level: int, setting: dict[str, Any]) -> int:
    """XP to go from `level` to the next one."""
    return setting["base"] + setting["growth"] * max(0, level)


def total(level: int, setting: dict[str, Any]) -> int:
    """XP in all to reach `level` from nothing (need() is one step; Dew, 0.7 test build 1: the window showed a
    step as the total)."""
    return sum(need(n, setting) for n in range(max(0, min(int(level), MAX_LEVEL))))


def level_of(xp: int, setting: dict[str, Any]) -> int:
    """The level `xp` in all has reached (0 until the first)."""
    level, left = 0, max(0, int(xp))
    while level < MAX_LEVEL and left >= need(level, setting):
        left -= need(level, setting)
        level += 1
    return level


def progress(xp: int, setting: dict[str, Any]) -> dict[str, int]:
    """{"level", "into" (XP into this level), "next" (XP this level takes)} for !level."""
    level, left = 0, max(0, int(xp))
    while level < MAX_LEVEL and left >= need(level, setting):
        left -= need(level, setting)
        level += 1
    return {"level": level, "into": left, "next": need(level, setting)}


def title_for(level: int, setting: dict[str, Any]) -> str:
    """The highest title `level` has reached, "" for none."""
    found = ""
    for item in setting["titles"]:
        if level >= item["level"]:
            found = item["title"]
    return found


def new_title(before: int, after: int, setting: dict[str, Any]) -> str:
    """The title a level-up from `before` to `after` just reached, "" when it reached none."""
    title = title_for(after, setting)
    return title if title and title != title_for(before, setting) else ""


def named(name: str, level: int, setting: dict[str, Any]) -> str:
    """How the bot names them: "Sprout Fern" with titles in replies on, else "Fern"."""
    title = title_for(level, setting) if setting.get("enabled") and setting.get("titles_in_replies") else ""
    return f"{title} {name}" if title and name else name
