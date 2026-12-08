"""Goal tracker: up to three goals in one small card, each a line with its count and a bar.

Add Goal tracker (+ → Plugins → Goal tracker): it gets a sprig of its own in the top right corner of your bloom,
in every shape. Move or resize it like anything else.

Each goal (Goal 1, 2 and 3; leave one at Off and its line goes) tracks:
    Follows     new follows (Twitch, Kick) and subscribers (YouTube)
    Subs        new subs and resubs (Twitch, Kick) and members (YouTube); five gifted subs count five
    Bits        Twitch bits cheered
    My own      what you count yourself: hotkeys, a right-click, or an app (below)
from All your places together, or from one of Twitch, YouTube or Kick. Count is where it is now (set it to start
from where you are), Target where it's going, Name the words on its line (empty: the kind, "Follows").

It counts while SprigCast reads your chats (your own channels, the ones in Settings → Stream), so a Goal tracker in
your garden keeps them read, like the Chat panel does. Nothing is asked of the platforms on a timer for it: it
hears the same subs, follows and cheers the Activity tab lists. The count is kept with your blooms.

Hotkeys (Tools → Hotkeys → Plugins): Goal 1, 2 or 3 add one / take one. Right-click the card for the same, and
Reset. Apps:
    {"do": "goal.add", "goal": 1, "amount": 5}      ("amount" below 0 takes off)
    {"do": "goal.set", "goal": 2, "count": 40}      (and/or "target": 100)
    {"do": "goal.get"}                              every goal's name, count and target

The Style tab dresses it like the other cards (colors, font, corners, Looks and Brand kit). It's light: the card
is painted on the pictures lane only when a number changes, and off screen it does nothing.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import math
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, commit_settings, register_action, send_event
from sprigcast.core import cards, family, painted, style
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import register_event_watcher, register_hotkeys, register_item_menu

log = logging.getLogger(__name__)

PLUGIN = {"id": "goal_tracker", "name": "Goal tracker", "version": 2, "adds": "Source",
          "works_with": "Twitch, YouTube and Kick, or your own count",
          "about": "Up to three goals (follows, subs, bits or your own) in one small card, each with a bar.",
          "new": "New card look like the other overlays: the first goal big with its bar, the others as tiles under it."}

KIND = "goal_tracker"
GOALS = (1, 2, 3)
MOST = 99_999_999
W = 560  # the card's width (box units); its height grows with the number of goals
PAD = 30  # the card's edge to the first and after the last line
ROW = 66  # one goal's line to the next
LINE = 56  # one goal's words and bar
BAR = 12
NAME_PX, COUNT_PX = 30, 34

TRACKS = [("", "Off"), ("follows", "Follows"), ("subs", "Subs"), ("bits", "Bits"), ("own", "My own")]
NAMES = {key: label for key, label in TRACKS if key}
FROM = [("all", "All places"), ("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick")]
KINDS_OF = {  # what each goal hears: the chat event kinds (chat.ChatMessage.kind)
    "follows": {"Follow"},
    "subs": {"Sub", "Gift Subs", "Member", "Gift Memberships"},
    "bits": {"Cheer"},
}


def _key(n: int, part: str) -> str:
    return f"goal_{n}" if not part else f"goal_{n}_{part}"


def _int(value: Any, default: int = 0) -> int:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return int(max(0, min(MOST, number))) if math.isfinite(number) else default


def goals(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """The goals switched on, in order: n, tracks, from, name, count, target, share (0..1) and done."""
    out = []
    for n in GOALS:
        tracks = str(settings.get(_key(n, ""), "") or "")
        if tracks not in NAMES:
            continue
        count = _int(settings.get(_key(n, "count")))
        target = max(1, _int(settings.get(_key(n, "target")), 1))
        name = str(settings.get(_key(n, "name"), "") or "").strip()[:40] or NAMES[tracks]
        out.append({"n": n, "tracks": tracks, "from": str(settings.get(_key(n, "from"), "all") or "all"),
                    "name": name, "count": count, "target": target, "share": min(1.0, count / target),
                    "done": count >= target})
    return out


def heard(settings: dict[str, Any], kind: str, platform: str, amount: int) -> dict[str, Any] | None:
    """The settings after one chat event (None: no goal counts it)."""
    if amount <= 0:
        return None
    changed = None
    for n in GOALS:
        tracks = settings.get(_key(n, ""), "")
        if kind not in KINDS_OF.get(tracks, ()):
            continue
        where = settings.get(_key(n, "from"), "all") or "all"
        if where not in ("all", platform):
            continue
        changed = changed or dict(settings)
        changed[_key(n, "count")] = min(MOST, _int(changed.get(_key(n, "count"))) + amount)
    return changed


def number_text(n: int) -> str:
    return f"{n:,}"


def line_text(goal: dict[str, Any]) -> str:
    return f"{number_text(goal['count'])} / {number_text(goal['target'])}"


def card_height(rows: int, look=None) -> int:
    if look is not None and family.wanted(look):
        return cards.H  # the family card: one size, the first goal big, the next ones as tiles
    return 2 * PAD + (max(1, rows) - 1) * ROW + LINE + 2 * cards.EDGE


def family_card(rows: list[dict[str, Any]], look, detail: float = 1.0):
    """The first goal big (count / target, its name, its bar), up to three more as tiles under it."""
    if not rows:
        card = family.Card(W, 220, family.LEAF, "Goal", (), (), "0 / 0", False, "Pick a goal in Settings",
                           ("bar", 0.0))
        return family.paint(card, look, cards.H, detail)
    first, more = rows[0], rows[1:4]
    pills = (("Done", ""),) if first.get("done") else ()
    foot = ("tiles", [(g["name"], line_text(g)) for g in more]) if more else ("bar", float(first.get("share") or 0))
    tall = 220 if not more else 250  # room for the tiles; as wide on the canvas either way (W)
    card = family.Card(round(W * tall / 220), tall, family.LEAF, "Goals" if more else "Goal", pills, (),
                       line_text(first), False, str(first.get("name") or ""), foot)
    return family.paint(card, look, cards.H, detail)


# The card -----------------------------------------------------------------------------------------


def paint(settings: dict[str, Any], rows: list[dict[str, Any]], detail: float = 1.0):
    """The card: each goal a line (its name left, count / target right) with its bar under it."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF

    look = cards.look_of(settings)
    if family.wanted(look):  # (Dew, 0.6 test build 2) the overlay family's card, like the others (mockup 173)
        return family_card(rows, look, detail)
    height = card_height(len(rows))
    image, p = painted.canvas(W, height, detail)
    x, y, w, h, _card, ink, look = cards.body(p, W, height, look, detail)
    name_font, count_font = QFont(), QFont()
    name_font.setFamilies(look.families(look.small_font))
    name_font.setWeight(QFont.Weight(look.small_weight) if look.small_weight else QFont.Weight.Bold)
    name_font.setPixelSize(look.px(NAME_PX))
    count_font.setFamilies(look.families(look.big_font))
    count_font.setWeight(QFont.Weight(look.big_weight) if look.big_weight else QFont.Weight.ExtraBold)
    count_font.setPixelSize(look.px(COUNT_PX))
    soft = QColor(ink)
    soft.setAlphaF(0.82 * ink.alphaF())
    if look.label:
        soft = style.qcolor(look.label)
    left, right = x + 30, x + w - 30
    shown = rows or [{"name": "Pick a goal in Settings", "count": 0, "target": 1, "share": 0.0, "done": False,
                      "empty": True}]
    name_m, count_m = QFontMetricsF(name_font), QFontMetricsF(count_font)
    line = count_m.capHeight() + 18 + BAR  # one goal: its words, then its bar
    top = y + (h - (len(shown) - 1) * ROW - line) / 2
    for goal in shown:
        base = top + count_m.capHeight()
        number = "" if goal.get("empty") else cards.cased(line_text(goal), look.big_case)
        number_w = count_m.horizontalAdvance(number)
        p.setFont(name_font)
        p.setPen(soft)
        room = max(10.0, right - left - number_w - 16)
        p.drawText(QPointF(left, base), name_m.elidedText(cards.cased(goal["name"], look.small_case),
                                                          Qt.TextElideMode.ElideRight, room))
        if number:
            p.setFont(count_font)
            p.setPen(style.qcolor(look.accent) if goal["done"] else ink)
            p.drawText(QPointF(right - number_w, base), number)
        if look.shows("vine"):
            cards._vine(p, QRectF(left, base + 18, right - left - 16, BAR), goal["share"], ink, look.accent, look)
        top += ROW
    p.end()
    return image


@register(KIND)
class GoalTrackerSource(Source):
    label = "Goal tracker"
    defaults = {
        "goal_1": "follows", "goal_1_from": "all", "goal_1_name": "", "goal_1_count": 0, "goal_1_target": 50,
        "goal_2": "subs", "goal_2_from": "all", "goal_2_name": "", "goal_2_count": 0, "goal_2_target": 10,
        "goal_3": "", "goal_3_from": "all", "goal_3_name": "", "goal_3_count": 0, "goal_3_target": 100,
        "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#4fd88f", "font": "",
        "text_scale": 100, "corners": "leaf", "custom_look": "",
    }
    choices = {**{_key(n, ""): TRACKS for n in GOALS}, **{_key(n, "from"): FROM for n in GOALS}}
    placeholders = {_key(n, "name"): "Follows, Subs… (empty: the kind)" for n in GOALS}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Goal 1", ("goal_1", "goal_1_from", "goal_1_name", "goal_1_count", "goal_1_target")),
        ("Goal 2", ("goal_2", "goal_2_from", "goal_2_name", "goal_2_count", "goal_2_target")),
        ("Goal 3", ("goal_3", "goal_3_from", "goal_3_name", "goal_3_count", "goal_3_target")),
    )
    shows_when = {"goal_1_from": ("goal_1", ("follows", "subs", "bits", "own")),
                  "goal_1_name": ("goal_1", ("follows", "subs", "bits", "own")),
                  "goal_1_count": ("goal_1", ("follows", "subs", "bits", "own")),
                  "goal_1_target": ("goal_1", ("follows", "subs", "bits", "own")),
                  "goal_2_from": ("goal_2", ("follows", "subs", "bits", "own")),
                  "goal_2_name": ("goal_2", ("follows", "subs", "bits", "own")),
                  "goal_2_count": ("goal_2", ("follows", "subs", "bits", "own")),
                  "goal_2_target": ("goal_2", ("follows", "subs", "bits", "own")),
                  "goal_3_from": ("goal_3", ("follows", "subs", "bits", "own")),
                  "goal_3_name": ("goal_3", ("follows", "subs", "bits", "own")),
                  "goal_3_count": ("goal_3", ("follows", "subs", "bits", "own")),
                  "goal_3_target": ("goal_3", ("follows", "subs", "bits", "own"))}
    sleeps = True  # off screen it does nothing
    keeps_picture = True  # back on screen, drawn again only if a number changed meanwhile
    sharp = True  # drawn at the size it's shown
    own_sprig = (W, card_height(2))
    own_sprig_corner = "top_right"
    own_sprig_height = 0.16
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """Its goals part way there (the pop-up's Preview, and its sprig in Build): no counts change."""
        s = {**cls.defaults, **settings}
        rows = goals(s)
        for n, goal in enumerate(rows):
            goal["count"] = max(goal["count"], round(goal["target"] * (0.64 - 0.2 * n)))
            goal["share"] = min(1.0, goal["count"] / max(1, goal["target"]))
        return paint(s, rows, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)  # painted on the pictures lane, not the render thread
        self._h = card_height(len(goals(self.settings)))
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, self._h

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._card.forget()

    def wake(self) -> None:
        pass

    def sleep(self) -> None:
        self._frame.release()

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        rows = goals(settings)
        key = (tuple((g["name"], g["count"], g["target"]) for g in rows), cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint, dict(settings), rows, self.detail)
        if frame is not None and self._card.landed:
            self._h = card_height(len(self._card.landed[0]), cards.look_of(settings))  # the card that landed
        return frame


# Counting: chat events, hotkeys, right-click and apps (all on the UI thread) ----------------------


def _trackers(api) -> list:
    return [s for s in api.col.sources if s.kind == KIND]


def _save(api, changed: list) -> None:
    if not changed:
        return
    commit_settings(api.host, changed, "goal tracker")
    try:
        send_event(api, "goal.changed", _get(api, {}))
    except Exception:  # noqa: BLE001
        log.debug("couldn't tell apps about the goals", exc_info=True)


def _on_event(api, message) -> None:
    if api is None:
        return
    amount = int(getattr(message, "count", 0) or 0)
    changed = []
    for source in _trackers(api):
        settings = heard(dict(source.settings), message.kind, message.platform, amount)
        if settings is not None:
            source.settings = settings
            changed.append(source)
    _save(api, changed)


def _wants(collection) -> bool:
    """Chats are read for a Goal tracker only while one counts something chats tell (not only My own)."""
    for source in collection.sources:
        if source.kind == KIND and any(g["tracks"] in KINDS_OF for g in goals(source.settings)):
            return True
    return False


register_event_watcher(_on_event, wants=_wants)


def _change(api, sources, n: int, how) -> None:
    for source in sources:
        settings = dict(source.settings)
        key = _key(n, "count")
        settings[key] = max(0, min(MOST, how(_int(settings.get(key)))))
        source.settings = settings
    _save(api, list(sources))


def _which(data: dict) -> int:
    n = data.get("goal", 1)
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 0
    if n not in GOALS:
        raise ApiError("bad_request", "goal must be 1, 2 or 3.")
    return n


def _number(data: dict, key: str) -> int:
    value = data.get(key)
    if isinstance(value, str):
        try:
            value = float(value.strip())  # web links send text
        except ValueError:
            pass
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ApiError("bad_request", f"{key} must be a number.")
    return int(value)


def _all(api) -> list:
    found = _trackers(api)
    if not found:
        raise ApiError("not_found", "Add a Goal tracker first (+ → Plugins → Goal tracker).")
    return found


def _add(api, data):
    amount = _number(data, "amount") if data.get("amount") is not None else 1
    _change(api, _all(api), _which(data), lambda c: c + amount)
    return _get(api, {})


def _set(api, data):
    n, sources = _which(data), _all(api)
    if data.get("count") is None and data.get("target") is None:
        raise ApiError("bad_request", "Send count, target or both.")
    count = _number(data, "count") if data.get("count") is not None else None
    target = _number(data, "target") if data.get("target") is not None else None
    for source in sources:
        settings = dict(source.settings)
        if count is not None:
            settings[_key(n, "count")] = max(0, min(MOST, count))
        if target is not None:
            settings[_key(n, "target")] = max(1, min(MOST, target))
        source.settings = settings
    _save(api, sources)
    return _get(api, {})


def _get(api, data):
    found = _trackers(api)
    rows = goals(found[0].settings) if found else []
    return {"goals": [{"goal": g["n"], "name": g["name"], "tracks": g["tracks"], "from": g["from"],
                       "count": g["count"], "target": g["target"], "done": g["done"]} for g in rows]}


register_action("goal.add", "Add to a goal (amount, default 1; below 0 takes off).",
                {"goal": "1, 2 or 3", "amount": "?how much (default 1)"}, _add)
register_action("goal.set", "Set a goal's count and/or target.",
                {"goal": "1, 2 or 3", "count": "?the count", "target": "?the target"}, _set)
register_action("goal.get", "Every goal's name, count and target.", {}, _get)


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    out = []
    for n in GOALS:
        out += [(f"goal:{n}:add", f"Goal {n}: add one"), (f"goal:{n}:take", f"Goal {n}: take one")]
    return out


def _run_hotkey(api, hid):
    parts = hid.split(":")
    if len(parts) != 3 or parts[0] != "goal" or not parts[1].isdigit() or int(parts[1]) not in GOALS:
        return None
    sources = _trackers(api)
    if not sources:
        return "Add a Goal tracker first."
    _change(api, sources, int(parts[1]), (lambda c: c + 1) if parts[2] == "add" else (lambda c: c - 1))
    return None


register_hotkeys(_hotkeys, _run_hotkey)


def _menu(api, source, add):
    if source is None or source.kind != KIND:
        return
    for goal in goals(source.settings):
        n = goal["n"]
        add(f"{goal['name']}: add one", lambda n=n: _change(api, [source], n, lambda c: c + 1))
        add(f"{goal['name']}: take one", lambda n=n: _change(api, [source], n, lambda c: c - 1))
        add(f"{goal['name']}: reset", lambda n=n: _change(api, [source], n, lambda c: 0))


register_item_menu(_menu)
