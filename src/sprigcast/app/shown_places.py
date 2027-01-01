"""Which platforms a plugin's settings show (user 2026-12-30: "depending on what is signed in show that, if all show
them all, if twitch only show twitch, if kick only that, tiktok if signed in and connected to tikfinity").

Signed in nowhere yet, they all show, so a plugin can be set up first (user 2026-12-06). A hidden one's settings stay
saved as they are and come back with its sign-in. A plugin for one platform alone keeps its page. Either way it says
Sign In once, at the top (sign_in_for), and only its reward lists are locked (lock).

The setting's own name says whose it is ("play_kick", "kick_reward_id", "extension_bits"); a plugin names the others in
`place_keys` {key: place}, or {key: ""} for one that only sounds like it.
"""

from __future__ import annotations

import sys
from typing import Any

PLACES = ("twitch", "youtube", "kick", "tiktok")
NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok"}


def signed_in() -> set[str]:
    """The platforms connected now: signed in, or for TikTok its TikFinity link switched on. Cheap: saved settings."""
    from sprigcast.app import accounts_page
    from sprigcast.chat import tikfinity

    found = {p for p in PLACES[:3] if accounts_page.signed_in_as(p)}
    return found | ({"tiktok"} if tikfinity.enabled() else set())


def hidden() -> set[str]:
    """The platforms whose settings don't show now."""
    from sprigcast.chat import tikfinity

    mine = signed_in()
    if mine:
        return set(PLACES) - mine
    return set() if tikfinity.SUPPORTED else {"tiktok"}  # (TikFinity is a Windows app)


def made_for(cls: type | None) -> tuple[str, ...]:
    plugin = getattr(sys.modules.get(getattr(cls, "__module__", "")), "PLUGIN", None) or {}
    return tuple(plugin.get("platforms") or ())


def place_of(cls: type, key: str) -> str:
    """The one platform a setting is about, "" for the rest."""
    from sprigcast.app.settings_dialog import _platform_of

    own = getattr(cls, "place_keys", None) or {}
    if key in own:
        return own[key]
    if key in (rows := getattr(cls, "row_places", None) or {}):
        return rows[key]
    if key in (picks := getattr(cls, "reward_picks", None) or {}):
        return picks[key][0]
    if (place := _platform_of(key)) in PLACES:
        return place
    first, _, rest = key.partition("_")
    if first in PLACES and rest:
        return first
    words = str((getattr(cls, "labels", None) or {}).get(key, "")).split()  # "Kick Rewards", whatever its saved name
    if len(words) > 1 and words[1] in ("Reward", "Rewards") and words[0].lower() in PLACES:
        return words[0].lower()
    if first in ("ext", "extension") or first == "bits" or key.endswith("_bits"):
        return "twitch"
    return ""


def away(cls: type | None, keys) -> set[str]:
    """The settings among these that aren't shown now."""
    if cls is None or len(made_for(cls)) == 1 or getattr(cls, "place_tabs", False):  # (Alerts: a tab for each)
        return set()
    own = getattr(cls, "linked_places", None)  # (Discord, user 2027-01-01 "only ... if they have them linked otherwise
    gone = set(PLACES) - set(own()) if callable(own) else hidden()  # those options are hidden"): even none signed in
    if not gone:
        return set()
    joined = {k for lead, (_name, pairs) in dict(getattr(cls, "joined", None) or {}).items() for k, _w in pairs}
    out = {k for k in keys if k not in joined and place_of(cls, k) in gone} if made_for(cls) else set()
    mine = set(PLACES) - gone
    steps = dict(getattr(cls, "steps", None) or ())
    for title, place in step_of(cls).items():  # a whole step for a platform
        if place not in mine:
            out |= {k for k in steps.get(title) or () if k in keys}
    return out


def step_of(cls: type) -> dict[str, str]:
    """{step: its platform} of a plugin that works without one but for that step (Break & End Guard's Raid)."""
    return {} if made_for(cls) else {t: p for t, p in (getattr(cls, "step_platforms", None) or {}).items() if p in PLACES}


def sign_in_for(cls: type) -> tuple[str, ...]:
    """The platforms a plugin's one Sign In line names: its own, or (it works without any) its rewards'. () once one of
    them is signed in. (Petal 12-31, one rule for every plugin) only what needs the sign-in is locked, its reward lists
    (lock); the rest stays open, so a plugin can be set up first (user 2026-12-06)."""
    if callable(getattr(cls, "linked_places", None)):  # its platform rows just hide: nothing to sign in for
        return ()
    picks = dict(getattr(cls, "reward_picks", None) or {}).values()
    places = made_for(cls) or tuple(dict.fromkeys([*(place for place, _held in picks), *step_of(cls).values()]))
    if not places or signed_in() & set(places):
        return ()
    return tuple(p for p in places if p != "tiktok")


def lock(box, place: str) -> None:
    """A list of a platform's rewards while it isn't signed in: greyed, what's picked stays picked and saved. (One box
    for several platforms, as Alerts', is asked again for each.)"""
    from sprigcast.core.lang import tr

    mine = place in signed_in()
    box.setEnabled(mine)
    if not mine:
        box.setToolTip(tr("Sign in to {} to pick a reward").format(NAMES[place]))


def leads(marks: dict[str, Any], order: list[str], shown) -> dict[str, Any]:
    """{first key: something} kept on its group when that first setting is hidden: moved to the group's next one."""
    out: dict[str, Any] = {}
    for key, what in marks.items():
        if key not in order:
            out[key] = what
            continue
        for k in order[order.index(key):]:
            if k != key and k in marks:
                break
            if k in shown:
                out[k] = what
                break
    return out


def offered(options, picked: Any, cls: type | None = None, gone: set[str] | None = None) -> list:
    """A list of places ("Category From"): the ones shown now, and the one that's picked. A plugin says which other
    choices are one platform's in `place_choices` {choice: place} (Goal Tracker's Bits and TikTok Coins)."""
    ids = [o[0] for o in options]
    if own := getattr(cls, "place_choices", None):
        gone = hidden()
        options = [o for o in options if own.get(o[0]) not in gone or o[0] == picked]
        ids = [o[0] for o in options]
    if not ids or not set(ids) & set(PLACES) or set(ids) - {*PLACES, "all"}:
        return options
    gone = hidden() if gone is None else gone
    return [o for o in options if o[0] not in gone or o[0] == picked]


# Outside plugins (Chat, Rewards, Sprouts, Smart Lights) -------------------------------------------------------------


def chat_hidden() -> set[str]:
    """As hidden(), for pages about chat: a channel whose chat you read by its name alone, with no sign-in, shows too."""
    from sprigcast.app.chat_panel import saved_names

    gone = hidden()
    return gone - set(saved_names()) if gone else gone


def show_mine(widgets: dict[str, Any], gone: set[str] | None = None) -> None:
    """{place: its chip, tab or row}: only the places shown now. A hidden one keeps its own on or off."""
    gone = chat_hidden() if gone is None else gone
    for place, widget in widgets.items():
        if place in PLACES:
            widget.setHidden(place in gone)


def start() -> list[str]:
    """The place something new starts on: Twitch, or the first one shown when Twitch isn't (a command made by a Kick
    streamer never starts on Twitch alone, where they couldn't see it)."""
    gone = chat_hidden()
    return [next((p for p in PLACES if p not in gone), "twitch")]


def with_mine(places) -> list[str]:
    """These places as they are, and one of yours as well when none of them shows (a Kick streamer's new command, whose
    shared start is still Twitch, answers on Kick)."""
    gone = chat_hidden()
    places = list(places or ())
    return places if any(p not in gone for p in places) else [*places, *start()]
