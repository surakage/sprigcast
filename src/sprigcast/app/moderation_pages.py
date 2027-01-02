"""The Chat window's Moderation pages (Petal pc-08 mod-*.png, MODERATION-SPEC.md; user "Build" 2026-12-28).

Home: Protection (Auto Mod on, its level, which chats, act on the platform), Today's counts, Needs You (Twitch's held
lines, unban requests and likely ban evaders, hidden while empty), Quick Modes (Twitch chat modes) and Recent.

Light: nothing here runs until the page is open. The counts and lists are read when the page shows and when Auto Mod
or the Needs You store says something changed; the Twitch calls go to a worker."""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import platform_logos, theme
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

CARD_GAP = 12  # between cards (Petal: 14 px around, 12 between)
ROW_H = 44  # a row in a card (Protection)
NEED_H = 48  # a Needs You row
RECENT_H = 40  # a Recent row
BAR_H = 40  # a card's title bar
NEEDS_SHOWN = 3  # Needs You rows before its list scrolls inside the card (the page never does)
RECENT_SHOWN = 5
AMBER, AMBER_TEXT = "#f4b740", "#2a1d04"  # (Petal) "waits on you" and a Quick Mode that's on: one amber, both looks
CHATS = (("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"))  # TikTok has no moderation API

LEVELS = (("light", "Light"), ("balanced", "Balanced"), ("strict", "Strict"))  # Fir's automod.LEVELS, worded

# Quick Modes (Twitch only): (key, words, what it does). Lock 10 Min = chat_bot.lock_chat (followers-only, then open)
MODES = (("shield", "Shield", "Shield Mode: Twitch's stricter settings for a raid or a flood"),
         ("slow_mode", "Slow", "One message every 30 seconds"),
         ("follower_mode", "Followers Only", "Only followers can chat"),
         ("emote_mode", "Emote Only", "Emotes only"),
         ("subscriber_mode", "Subs Only", "Only subscribers can chat"),
         ("lock", "Lock 10 Min", "Only followers can chat for 10 minutes, then it opens again"))

# Needs You kinds: (words, (main button words, its colour), other button words)
NEEDS = {
    "held": ("Held by AutoMod", ("Allow", "good"), "Deny"),
    "unban": ("Unban Request", ("Unban", "good"), "Keep Ban"),
    "suspicious": ("Likely Ban Evader", ("Ban", "bad"), "Leave Alone"),
    "golive": ("Go Live Check", ("Turn Off", "good"), "Leave On"),  # (Petal seven-golive) a mode left on
    "reconnect": ("", ("Connect", "good"), "Later"),  # (Petal: its words say why: no gray label)  # (Fir/Dew build 7) a sign-in from before 2791
}
DONE_WORDS = {"warn": "Warned", "delete": "Deleted", "timeout": "Timeout", "ban": "Banned", "unban": "Unbanned",
              "untimeout": "Timeout Ended", "clear": "Chat Cleared", "permit": "Link Allowed", "lock": "Locked",
              "unlock": "Unlocked", "mod": "Made a Mod", "unmod": "Mod Removed", "vip": "Made a VIP",
              "unvip": "VIP Removed", "held": "Held"}


def automod():
    from sprigcast.chat import automod as am

    return am.one()


def needs_store():
    """Root's store of what waits on you (chat/twitch_mod.NEEDS), or None when it can't load."""
    try:
        from sprigcast.chat import twitch_mod
    except ImportError:
        return None
    return getattr(twitch_mod, "NEEDS", None)


def helpers():
    """Fir's Stream Helpers (chat_aids.one()), or None when they can't load."""
    try:
        from sprigcast import chat_aids
    except ImportError:
        return None
    return chat_aids.one()


# (Fir, Dew build 7) a Twitch sign-in from before the moderation tools lacks their scopes: Twitch leaves held lines
# and unban requests out without a word, so Needs You looked empty. Read on a worker (the password store), kept here.
_reconnect = {"need": False, "later": False}


def twitch_needs_reconnect() -> bool:
    """Signed in to Twitch, but without the moderation (or polls, predictions, blocked words) scopes. Worker."""
    from sprigcast.output import twitch_auth

    try:
        if not twitch_auth.connected_account():
            return False
        return any(not twitch_auth.has_scope(s)
                   for s in twitch_auth.TWITCH_MOD_SCOPES + twitch_auth.CHAT_TOOL_SCOPES)
    except Exception:  # noqa: BLE001 - an unreadable sign-in asks nothing
        return False


def check_reconnect(done: Callable[[], None] | None = None, run: Callable | None = None) -> None:
    """Read it again on a worker; done() (on that worker) once it's known."""
    def job():
        _reconnect["need"] = twitch_needs_reconnect()
        return _reconnect["need"]

    (run or _thread_run)(job, (lambda _r, _e: done()) if done is not None else None)


def reconnect_rows() -> list[dict[str, Any]]:
    if not _reconnect["need"] or _reconnect["later"]:
        return []
    return [{"kind": "reconnect", "id": "twitch", "user_id": "", "user": "Twitch", "platform": "twitch", "at": 0.0,
             "text": tr("Connect again to use the new moderation tools.")}]


def golive_rows() -> list[dict[str, Any]]:
    """(Petal seven-golive) one row per chat mode the go-live check found still on, on top of Needs You."""
    aids = helpers()
    try:
        modes = aids.modes_on() if aids is not None else []
    except Exception:  # noqa: BLE001
        return []
    return [{"kind": "golive", "id": m["key"], "user_id": "", "user": tr(m["name"]),
             "text": tr("still on from last stream"), "platform": "", "at": 0.0} for m in modes]


def needs_rows() -> list[dict[str, Any]]:
    """[{"kind": golive|held|unban|suspicious, "id", "user", "text", "platform", "at"}, ...]: the go-live check's
    rows first, then the rest oldest first."""
    store = needs_store()
    if store is None:
        return reconnect_rows() + golive_rows()
    try:
        snap = store.snapshot() or {}
    except Exception:  # noqa: BLE001 - a store that can't be read shows nothing waiting
        log.debug("moderation: needs store couldn't be read", exc_info=True)
        return reconnect_rows()
    rows = []
    for kind in NEEDS:
        for item in snap.get(kind) or []:
            item = dict(item) if isinstance(item, dict) else {}
            text = item.get("text") or " / ".join((item.get("lines") or [])[-1:])
            rows.append({"kind": kind, "id": str(item.get("id") or item.get("user_id") or ""),
                         "user_id": str(item.get("user_id") or ""), "user": str(item.get("user", "")),
                         "text": str(text or ""), "platform": "twitch", "at": float(item.get("at", 0) or 0)})
    rows.sort(key=lambda r: r["at"])
    return reconnect_rows() + golive_rows() + rows


def needs_count() -> int:
    store = needs_store()
    try:
        held = int(store.count()) if store is not None else 0
    except Exception:  # noqa: BLE001
        held = 0
    return held + len(golive_rows()) + len(reconnect_rows())


def own_twitch() -> str:
    from sprigcast.chat.automod import _channel

    return _channel("twitch")


def answer(item: dict[str, Any], yes: bool) -> None:
    """A Needs You row's main (yes) or other button. Worker; raises moderation.ModerationError, worded."""
    from sprigcast.chat import twitch_mod

    kind = item["kind"]
    if kind == "golive":  # Turn Off asks Twitch on Fir's own helper thread; Leave On only drops the row
        aids = helpers()
        if aids is not None:
            (aids.turn_off if yes else aids.leave_on)(item["id"])
        return
    if kind == "held":
        twitch_mod.held_answer(item["id"], yes)
    elif kind == "unban":
        twitch_mod.unban_answer(item["id"], yes)
    elif yes:  # a likely ban evader: Ban
        from sprigcast.chat import moderation

        moderation.act("twitch", own_twitch(), "ban", user_id=item["user_id"])
        twitch_mod.NEEDS.drop("suspicious", item["user_id"])
    else:  # Leave Alone: Twitch stops treating them as suspicious
        twitch_mod.mark_suspicious(item["user_id"], "")


def reconnect_answer(parent, yes: bool, done: Callable[[], None]) -> None:
    """Connect opens Twitch's sign-in, then reads the scopes again; Later hides the row until SprigCast restarts."""
    if not yes:
        _reconnect["later"] = True
        done()
        return
    from sprigcast.app.modal import modal
    from sprigcast.app.twitch_connect import TwitchConnectDialog

    modal(TwitchConnectDialog(parent.window() if parent is not None else None))
    check_reconnect(done)


def recent_rows(limit: int = RECENT_SHOWN) -> list[dict[str, Any]]:
    """The newest of the moderation log (Fir's mod_log): {at, by, mod, place, action, user, why, seconds}."""
    try:
        from sprigcast.chat import mod_log

        return list(mod_log.one().rows(limit=limit))
    except Exception:  # noqa: BLE001 - an unreadable log shows as empty
        log.debug("moderation: log couldn't be read", exc_info=True)
        return []


def today_counts() -> tuple[int, int, int]:
    """(caught, deleted, banned) since SprigCast opened."""
    status = automod().status()
    return int(status.get("matched", 0)), int(status.get("delete", 0)), int(status.get("ban", 0))


# Looks ---------------------------------------------------------------------------------------------------------


def card_style() -> str:
    return (f"#modCard {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE}; border-radius: 12px; }}"
            f"#modBar {{ background: {theme.PANE_TITLE}; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
            " border-top-left-radius: 11px; border-top-right-radius: 11px; }"
            f"#modRow {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}"
            f"#modRowLast {{ background: transparent; border: none; }}")


def words(text: str, size: int = 13, weight: int = 600, colour: str | None = None) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"color: {colour or theme.TEXT}; font-size: {size}px; font-weight: {weight};"
                        " background: transparent;")
    return label


class _Wraps(QLabel):
    """One line while there's room, else a second one; never narrower than its longest word, so nothing is cut."""

    def _wide(self, texts) -> int:
        self.ensurePolished()
        return max((self.fontMetrics().horizontalAdvance(t) for t in texts), default=0) + 2

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._wide([self.text()]), self.fontMetrics().height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._wide(self.text().split(" ")), self.fontMetrics().height())


def wrapped(text: str, size: int = 13, weight: int = 600, colour: str | None = None) -> QLabel:
    """words() that takes a second line where its card is narrow (Petal 01-02: cut at 1024 in Spanish and French)."""
    label = _Wraps(text)
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {colour or theme.TEXT}; font-size: {size}px; font-weight: {weight};"
                        " background: transparent;")
    return label


def badge(n: int) -> QLabel:
    """(Petal) amber, only when something waits: never a 0."""
    chip = QLabel(str(n))
    chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
    chip.setFixedSize(QSize(22, 22))
    chip.setStyleSheet(f"background: {AMBER}; color: {AMBER_TEXT}; border-radius: 11px; font-size: 12px;"
                       " font-weight: 900;")
    chip.setVisible(n > 0)
    return chip


def button(text: str, kind: str = "plain", height: int = 30) -> QPushButton:
    """A raised pill: plain, good (Save's green), bad (red) or sky (Try a Line). Style first, then the size."""
    b = QPushButton(tt(text))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    style = theme.button_style(height // 2, "0px 14px")
    if kind == "good":
        style += theme.SAVE_COLORS
    elif kind == "sky":
        style += theme.APPLY_COLORS
    elif kind == "bad":
        style = theme.REMOVE_PILL + f"QPushButton {{ padding: 0px 14px; border-radius: {height // 2}px; }}"
    # (a window's own sheet holds some buttons to 20 px: the height in the button's own sheet wins)
    b.setStyleSheet(style + f"QPushButton {{ min-height: {height - 2}px; max-height: {height - 2}px; }}")
    b.setFixedHeight(height)
    return b


def mini_x() -> QPushButton:
    """A card's or row's small x: a drawn cross (a "×" letter sits low in most fonts), no padding, centred."""
    from sprigcast.app import icons

    b = QPushButton()
    b.setIcon(icons.icon("close", theme.MUTED, 14))
    b.setIconSize(QSize(14, 14))
    return b


MINI = " padding: 0px; margin: 0px;"  # (a window's sheet pads every button: these small ones are centred without)


class Card(QFrame):
    """A rounded card on the page's well: a title bar (title, then that card's own controls) and its body."""

    def __init__(self, title: str):
        super().__init__()
        self.setObjectName("modCard")
        self.setStyleSheet(card_style())
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("modBar")
        bar.setFixedHeight(BAR_H)
        self.bar = QHBoxLayout(bar)
        self.bar.setContentsMargins(14, 0, 14, 0)
        self.bar.setSpacing(8)
        self.title = words(tt(title), 14, 800, theme.TEXT_BRIGHT)
        self.bar.addWidget(self.title)
        box.addWidget(bar)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(14, 0, 14, 4)
        self.body.setSpacing(0)
        box.addLayout(self.body, 1)
        box.addStretch(0)  # (Petal) a card taller than its rows keeps its bar at the top; the room goes below

    def row(self, name: str, *right: QWidget, last: bool = False) -> QFrame:
        line = QFrame()
        line.setObjectName("modRowLast" if last else "modRow")
        line.setFixedHeight(ROW_H)
        lay = QHBoxLayout(line)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(words(tt(name), 14, 700, theme.TEXT_BRIGHT))
        lay.addStretch(1)
        for widget in right:
            lay.addWidget(widget)
        self.body.addWidget(line)
        return line


def place_chip(place: str, name: str, on: bool, toggled: Callable[[bool], None]) -> QPushButton:
    """A chat's chip: its logo and name, lit while that chat is watched."""
    chip = QPushButton(name)
    chip.setCheckable(True)
    chip.setChecked(on)
    chip.setCursor(Qt.CursorShape.PointingHandCursor)
    if platform_logos.has_logo(place):
        chip.setIcon(QIcon(platform_logos.tile(place, 18)))
        chip.setIconSize(QSize(18, 18))
    chip.setObjectName("placeChip")  # (its own name: a pop-up's sheet for every button never squares it)
    chip.setStyleSheet(
        f"QPushButton#placeChip {{ background: transparent; color: {theme.MUTED}; border: 1px solid {theme.EDGE};"
        " border-radius: 14px; padding: 0px 12px 0px 6px; font-size: 13px; font-weight: 700;"
        " min-height: 28px; max-height: 28px; }"
        + theme.pick_checked("QPushButton#placeChip"))
    chip.setFixedHeight(30)
    chip.toggled.connect(toggled)
    return chip


# The page (each Moderation page) ------------------------------------------------------------------------------


def channels() -> list[tuple[str, str]]:
    """(value, words): My Channel, then the Twitch channels you mod, once Root's list has been read."""
    return [("", tr("My Channel"))] + [(c, c) for c in KNOWN_MODDED]


KNOWN_MODDED: list[str] = []  # the channels you mod (logins), read once a run on a worker


class ModPage(QWidget):
    """(Petal) a head bar (the page's name left, its controls right), a hairline, then cards on the well, 14 px
    around and 12 between. An EDGE page: it draws its own bar to the pane's edges."""

    def __init__(self, title: str, with_channel: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("modPage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"#modPage {{ background: {theme.BG}; }}"
                           f"#modHead {{ background: {theme.PANE_FILL}; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }}" + card_style())
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("modHead")
        bar.setFixedHeight(52)
        self.head = QHBoxLayout(bar)
        self.head.setContentsMargins(18, 0, 14, 0)
        self.head.setSpacing(10)
        self.head.addWidget(words(tt(title), 17, 800, theme.TEXT_BRIGHT))
        self.head.addStretch(1)
        self.channel: QComboBox | None = None
        if with_channel:
            from sprigcast.app.card import combo

            self.channel = combo()
            for value, name in channels():
                self.channel.addItem(name, value)
            self.channel.setMinimumWidth(150)
            self.channel.setFixedHeight(32)
            self.channel.setToolTip(tr("Whose chat this shows: yours, or a channel you mod"))
            self.head.addWidget(self.channel)
        outer.addWidget(bar)
        self.well = QVBoxLayout()
        self.well.setContentsMargins(14, 14, 14, 14)
        self.well.setSpacing(CARD_GAP)
        outer.addLayout(self.well, 1)

    def picked_channel(self) -> str:
        """The Twitch login picked, "" = your own."""
        return str(self.channel.currentData() or "") if self.channel is not None else ""


# Home ----------------------------------------------------------------------------------------------------------


class HomePage(ModPage):
    """Moderation › Home."""

    changed = Signal()  # what waits changed (the rail's badge reads needs_count again)
    _modes_read = Signal(object, str)
    _mode_answer = Signal(str, bool, bool, str)  # a Quick Mode press: key, on, say it, Twitch's refusal ("" = done)
    _done = Signal(str)
    _needs_moved = Signal()

    def __init__(self, run: Callable | None = None, open_page: Callable[[str], None] | None = None,
                 parent: QWidget | None = None):
        super().__init__("Home", with_channel=True, parent=parent)
        self._run = run or _thread_run
        self._open_page = open_page or (lambda _key: None)
        top = QHBoxLayout()
        top.setSpacing(CARD_GAP)
        top.addWidget(self._protection(), 3)
        top.addWidget(self._today(), 2)
        self.well.addLayout(top)
        self.needs = self._needs_card()
        self.well.addWidget(self.needs)
        low = QHBoxLayout()
        low.setSpacing(CARD_GAP)
        from sprigcast.app import shown_places

        self.quick_card = self._quick_modes()
        self.quick_card.setHidden("twitch" in shown_places.hidden())  # (Twitch's own modes)
        low.addWidget(self.quick_card, 1)
        low.addWidget(self._recent(), 1)
        self.well.addLayout(low)
        self.well.addStretch(1)

        self._modes_read.connect(self._show_modes)
        self._mode_answer.connect(self._mode_answered)
        self._done.connect(self._said)
        self._needs_moved.connect(self.refresh)
        if self.channel is not None:
            self.channel.currentIndexChanged.connect(lambda _i: (self._read_modes(), self.refresh()))
        self._tick = QTimer(self, interval=5000)  # Today and Recent while the page shows (reads, no web calls)
        self._tick.timeout.connect(self.refresh)
        self._listening = False

    # Protection -----------------------------------------------------------------------------------------------

    def _protection(self) -> Card:
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.segmented import Segmented

        s = automod().get()
        card = Card("Protection")
        self.protection_card = card
        self.on = Switch()
        self.on.setChecked(bool(s.get("on")))
        self.on.setAccessibleName(tr("Protection"))
        self.on.toggled.connect(lambda on: self._keep(on=bool(on)))
        card.bar.addStretch(1)
        card.bar.addWidget(self.on)
        level = str(s.get("level") or "custom")
        self.level = Segmented([(k, tt(w)) for k, w in LEVELS] + [("custom", tt("Custom"))], level)
        self.level.buttons["custom"].setVisible(level == "custom")  # (Petal) a fourth pick only while it's true
        self.level.buttons["custom"].setEnabled(False)
        self.level.picked.connect(self._level_picked)
        card.row("Level", self.level)
        self.chips = {place: place_chip(place, name, place in (s.get("places") or []),
                                        lambda _on: self._places_changed()) for place, name in CHATS}
        from sprigcast.app import shown_places

        card.row("Chats", *self.chips.values())
        shown_places.show_mine(self.chips)
        self.act = Switch()
        self.act.setChecked(bool(s.get("act")))
        self.act.setAccessibleName(tr("Act on Platform"))
        self.act.setToolTip(tr("Delete, time out and ban on the platform itself, not only off your stream"))
        self.act.toggled.connect(lambda on: self._keep(act=bool(on)))
        card.row("Act on Platform", self.act, last=True)
        return card

    def _keep(self, **values) -> None:
        mod = automod()
        values.pop("level", None)
        mod.apply({**mod.get(), **values})

    def _level_picked(self, level: str) -> None:
        if level == "custom":
            return
        mod = automod()
        mod.apply({**mod.get(), **{"level": level}})
        self.show_level()

    def show_level(self) -> None:
        level = str(automod().get().get("level") or "custom")
        self.level.buttons["custom"].setVisible(level == "custom")
        self.level.set_value(level)

    def _places_changed(self) -> None:
        self._keep(places=[p for p, chip in self.chips.items() if chip.isChecked()])

    # Today ----------------------------------------------------------------------------------------------------

    def _today(self) -> Card:
        card = Card("Today")
        row = QHBoxLayout()
        row.setContentsMargins(0, 8, 0, 8)
        row.setSpacing(0)
        self.counts: list[QLabel] = []
        for i, name in enumerate(("Caught", "Deleted", "Banned||count")):
            if i:
                rule = QFrame()
                rule.setFixedWidth(1)
                rule.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
                row.addWidget(rule)
            cell = QVBoxLayout()
            cell.setSpacing(2)
            number = words("0", 30, 800, theme.TEXT_BRIGHT)
            number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label = words(tt(name), 13, 600, theme.MUTED)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.addStretch(1)
            cell.addWidget(number)
            cell.addWidget(label)
            cell.addStretch(1)
            row.addLayout(cell, 1)
            self.counts.append(number)
        card.body.addLayout(row, 1)
        return card

    # Needs You ------------------------------------------------------------------------------------------------

    def _needs_card(self) -> Card:
        card = Card("Needs You")
        card.body.setContentsMargins(14, 0, 14, 8)  # (Petal) the last row clear of the card's edge
        self.needs_badge = badge(0)
        card.bar.addWidget(self.needs_badge)
        card.bar.addStretch(1)
        self.needs_list = QWidget()
        self.needs_list.setStyleSheet("background: transparent;")
        self.needs_box = QVBoxLayout(self.needs_list)
        self.needs_box.setContentsMargins(0, 0, 0, 0)
        self.needs_box.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setWidget(self.needs_list)
        self.needs_scroll = scroll
        card.body.addWidget(scroll)
        card.hide()
        return card

    def _fill_needs(self, rows: list[dict[str, Any]]) -> None:
        while self.needs_box.count():
            item = self.needs_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for i, item in enumerate(rows):
            self.needs_box.addWidget(self._need_row(item, last=i == len(rows) - 1))
        self._needs_rows = len(rows)
        self._fit_needs()
        self.needs_badge.setText(str(len(rows)))
        self.needs_badge.setVisible(bool(rows))
        self.needs.setVisible(bool(rows))  # (Petal home-clear) hidden while nothing waits

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_needs()

    def _fit_needs(self) -> None:
        """(Petal) whole rows only: three while the page has the room, two on a short window, then it scrolls."""
        rows = getattr(self, "_needs_rows", 0)
        room = NEEDS_SHOWN if self.height() >= 620 or not self.isVisible() else 2
        if self.height() >= 820:  # (Petal 1920) a tall window shows a fourth row before it scrolls
            room += 1
        tall = self.height() >= 800  # (Petal 1920) rows 56 to 60 high on a tall window
        need_h, recent_h = (58, 52) if tall else (NEED_H, RECENT_H)
        for box, high in ((self.needs_box, need_h), (self.recent_box, recent_h)):
            for at in range(box.count()):
                row = box.itemAt(at).widget()
                if isinstance(row, QFrame):
                    row.setFixedHeight(high)
        self.needs_scroll.setFixedHeight(min(rows, room) * need_h + 2)
        self.recent_holder.setFixedHeight(3 * recent_h)
        for row in self.protection_card.findChildren(QFrame):
            if row.objectName() in ("modRow", "modRowLast"):
                row.setFixedHeight(56 if tall else ROW_H)
        for b in getattr(self, "mode_buttons", {}).values():
            b.setFixedHeight(40 if tall else 36)

    def _need_row(self, item: dict[str, Any], last: bool) -> QFrame:
        what, (main, kind), other = NEEDS[item["kind"]]
        line = QFrame()
        line.setObjectName("modRowLast" if last else "modRow")
        line.setFixedHeight(58 if self.height() >= 800 else NEED_H)
        lay = QHBoxLayout(line)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        if item["kind"] == "golive":  # a clock: it's about how the stream started, not a viewer
            from sprigcast.app import icons

            mark = QLabel()
            mark.setPixmap(icons.icon("clock", theme.TEXT, 20).pixmap(20, 20))
            mark.setFixedSize(20, 20)
            mark.setStyleSheet("background: transparent;")
            lay.addWidget(mark)
        else:
            lay.addWidget(logo(item["platform"], 20))
        who = words(item["user"], 14, 800, theme.TEXT_BRIGHT)
        who.setFixedWidth(130)
        lay.addWidget(who)
        said = words(item["text"], 13, 600, theme.TEXT)
        said.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        said.setToolTip(item["text"])
        lay.addWidget(said, 1)
        if what:
            lay.addWidget(words(tt(what), 13, 600, theme.MUTED))
        lay.addSpacing(24)
        for text, look, said_yes in ((main, kind, True), (other, "plain", False)):
            b = button(text, look, 30)
            b.clicked.connect(lambda _=False, i=item, y=said_yes: self._answer(i, y))
            lay.addWidget(b)
        return line

    def _answer(self, item: dict[str, Any], yes: bool) -> None:
        if item["kind"] == "reconnect":  # (on this thread: it opens the sign-in window)
            reconnect_answer(self, yes, self._needs_moved.emit)
            return

        def job():
            answer(item, yes)
            return ""

        self._run(job, lambda _r, error: self._done.emit(str(error or "")))

    def _said(self, error: str) -> None:
        if error:
            log.info("moderation: an answer didn't go (%s)", error)
        self.refresh()

    # Quick Modes ----------------------------------------------------------------------------------------------

    def _quick_modes(self) -> Card:
        card = Card("Quick Modes")
        mark = logo("twitch", 20)
        mark.setToolTip(tr("Twitch only"))
        card.bar.addWidget(mark)
        card.bar.addStretch(1)
        if helpers() is not None:  # (Petal seven-golive) the go-live check's one switch, in the title bar
            from sprigcast.app.live_stage import Switch

            card.bar.addWidget(words(tt("Check at Go Live"), 14, 800, theme.TEXT_BRIGHT))
            self.live_check = Switch()
            self.live_check.setAccessibleName(tr("Check at Go Live"))
            self.live_check.setToolTip(tr("When you go live, see if Slow Mode or another chat mode is still on "
                                          "from last time. Nothing is said in chat."))
            self.live_check.toggled.connect(self._live_check)
            card.bar.addWidget(self.live_check)
        grid = QGridLayout()
        grid.setContentsMargins(0, 10, 0, 10)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(12)
        self.mode_buttons: dict[str, QPushButton] = {}
        for i, (key, name, tip) in enumerate(MODES):
            b = QPushButton(tt(name))
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(tr(tip))
            b.setStyleSheet(theme.button_style(17, "0px 10px")
                            + f"QPushButton {{ font-size: 13px; font-weight: 800; }}"
                              f"QPushButton:checked {{ background: {theme.lit_fill(AMBER)}; color: {AMBER_TEXT};"
                              f" border-color: {theme.mix(AMBER, '#000000', 0.3)}; }}")
            b.setFixedHeight(36)  # (after the style: a 17 px radius on a 36 px pill)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda on, k=key: self._mode_clicked(k, on))
            grid.addWidget(b, i // 3, i % 3)
            self.mode_buttons[key] = b
        card.body.addLayout(grid)
        card.body.addWidget(self._mode_said_row())
        return card

    def _mode_said_row(self) -> QWidget:
        """(Dew, build 18, F1; Petal) one press still acts (a raid needs speed), and every press says what it did,
        with Undo beside it for a few seconds."""
        self.mode_said = QWidget()
        self.mode_said.setStyleSheet("background: transparent;")
        said = QHBoxLayout(self.mode_said)
        said.setContentsMargins(0, 0, 0, 12)  # (Petal) 12 px from the card's bottom edge
        said.setSpacing(10)
        self.mode_said_words = words("", 14, 800, theme.TEXT_BRIGHT)
        said.addWidget(self.mode_said_words, 1)
        self.mode_undo = button("Undo", height=30)
        self.mode_undo.clicked.connect(self._undo_mode)
        said.addWidget(self.mode_undo)
        self.mode_said.hide()
        self._mode_last: tuple[str, bool] | None = None
        self._mode_said_timer = QTimer(self, singleShot=True, interval=8000)
        self._mode_said_timer.timeout.connect(self.mode_said.hide)
        return self.mode_said

    def _say_mode(self, key: str, on: bool) -> None:
        name = next((n for k, n, _t in MODES if k == key), key)
        name = {"Shield": "Shield Mode", "Slow": "Slow Mode"}.get(name, name)
        self.mode_said_words.setText(tr("{mode} On", mode=tt(name)) if on else tr("{mode} Off", mode=tt(name)))
        self._mode_last = (key, on)
        self.mode_undo.show()
        self.mode_said.show()
        self._mode_said_timer.start()

    def _undo_mode(self) -> None:
        if self._mode_last is None:
            return
        key, on = self._mode_last
        self._mode_last = None
        self._mode_said_timer.stop()
        self.mode_said.hide()
        log.info("moderation: Undo put %s back %s", key, "off" if on else "on")
        b = self.mode_buttons.get(key)
        if b is not None:
            b.blockSignals(True)
            b.setChecked(not on)
            b.blockSignals(False)
        self._mode_clicked(key, not on, say=False)

    def _live_check(self, on: bool) -> None:
        from sprigcast import chat_bot

        try:
            chat_bot.set_helpers(live_check=bool(on))
        except Exception as error:  # noqa: BLE001 - a settings file that can't be written
            log.info("moderation: go-live check not saved (%s)", error)

    def _show_live_check(self) -> None:
        switch = getattr(self, "live_check", None)
        if switch is None:
            return
        from sprigcast import chat_bot

        switch.blockSignals(True)
        switch.setChecked(bool(chat_bot.helpers().get("live_check")))
        switch.blockSignals(False)

    def _twitch_channel(self) -> str:
        return self.picked_channel() or own_twitch()

    def _read_modes(self) -> None:
        channel = self._twitch_channel()
        if not channel:
            return

        def job():
            from sprigcast.output import twitch_auth

            return twitch_auth.chat_modes(channel)

        self._run(job, lambda modes, error: self._modes_read.emit(modes or {}, str(error or "")))

    def _show_modes(self, modes: dict, error: str) -> None:
        if error:
            log.info("moderation: chat modes couldn't be read (%s)", error)
            return
        from sprigcast import chat_bot

        locked = bool(getattr(chat_bot.RUN, "locked", False)) and not self.picked_channel()
        for key, b in self.mode_buttons.items():
            b.blockSignals(True)
            b.setChecked(locked if key == "lock" else bool(modes.get(key)))
            b.blockSignals(False)
        self.mode_buttons["lock"].setEnabled(not self.picked_channel())  # (Fir's lock: your own chat)

    def _mode_clicked(self, key: str, on: bool, say: bool = True) -> None:
        channel = self._twitch_channel()
        if not channel:
            self.mode_buttons[key].setChecked(not on)
            return
        log.info("moderation: %s turned %s from Quick Modes", key, "on" if on else "off")

        def job():
            from sprigcast.output import twitch_auth

            if key == "lock":
                from sprigcast import chat_bot

                chat_bot.lock_chat(on)
            else:
                twitch_auth.set_chat_mode(channel, key, on)
                from sprigcast.chat import mod_log

                mod_log.note(key, "twitch", by="you", why=("on" if on else "off"))
            try:  # (Petal) the change went through: a failed read after it mustn't say it didn't
                return twitch_auth.chat_modes(channel)
            except Exception as error:  # noqa: BLE001 - the web call that reads them back
                log.info("moderation: %s changed, but the modes couldn't be read back (%s)", key, error)
                return None

        def done(modes, error) -> None:  # (Petal) said once Twitch answers, never before
            self._mode_answer.emit(key, bool(on), bool(say), str(error or ""))
            if modes is not None or error:
                self._modes_read.emit(modes or {}, str(error or ""))

        self._run(job, done)

    def _mode_answered(self, key: str, on: bool, say: bool, error: str) -> None:
        if error:
            log.info("moderation: Twitch didn't change %s (%s); its button is put back", key, error)
            b = self.mode_buttons.get(key)
            if b is not None:
                b.blockSignals(True)
                b.setChecked(not on)
                b.blockSignals(False)
            if getattr(self, "mode_said", None) is not None:
                self._mode_last = None
                self.mode_said_words.setText(tt("Twitch Didn't Change It"))
                self.mode_undo.hide()
                self.mode_said.show()
                self._mode_said_timer.start()
            return
        if say and getattr(self, "mode_said", None) is not None:
            self._say_mode(key, on)

    # Recent ---------------------------------------------------------------------------------------------------

    def _recent(self) -> Card:
        card = Card("Recent")
        card.bar.addStretch(1)
        see = button("See Log", height=28)
        see.clicked.connect(lambda: self._open_page("log"))
        card.bar.addWidget(see)
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        self.recent_box = QVBoxLayout(holder)
        self.recent_box.setContentsMargins(0, 0, 0, 0)
        self.recent_box.setSpacing(0)
        holder.setFixedHeight(3 * RECENT_H)
        self.recent_holder = holder
        card.body.addWidget(holder)
        return card

    def _fill_recent(self, rows: list[dict[str, Any]]) -> None:
        while self.recent_box.count():
            item = self.recent_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if not rows:
            empty = words(tr("Nothing yet today."), 14, 600, theme.MUTED)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.recent_box.addWidget(empty, 1)
            return
        for i, row in enumerate(rows):
            line = QFrame()
            line.setObjectName("modRowLast" if i == len(rows) - 1 else "modRow")
            line.setFixedHeight(52 if self.height() >= 800 else RECENT_H)
            lay = QHBoxLayout(line)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(12)
            at = time.strftime("%H:%M", time.localtime(float(row.get("at", 0) or 0)))
            lay.addWidget(words(at, 13, 600, theme.MUTED))
            lay.addWidget(logo(str(row.get("place", "")), 18))
            name = str(row.get("why") or row.get("user") or "")
            lay.addWidget(words(name, 14, 800, theme.TEXT_BRIGHT), 1)
            action = str(row.get("action", ""))
            lay.addWidget(words(tt(DONE_WORDS.get(action, action.title())), 13, 600, theme.MUTED))
            self.recent_box.addWidget(line)
        self.recent_box.addStretch(1)

    # Reading -------------------------------------------------------------------------------------------------

    def refresh(self) -> None:
        for label, n in zip(self.counts, today_counts()):
            label.setText(str(n))
        self._fill_needs(needs_rows())
        self._fill_recent(recent_rows(3))
        self.changed.emit()

    def _store_changed(self, _kind: str) -> None:  # (any thread)
        self._needs_moved.emit()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        store = needs_store()
        if store is not None and not self._listening:
            store.listen(self._store_changed)
            self._listening = True
        aids = helpers()
        if aids is not None and not getattr(self, "_noting", False):  # the go-live check's rows come and go
            aids.on_note(self._store_changed)
            self._noting = True
        self._show_live_check()
        self.show_level()
        self.refresh()
        check_reconnect(self._needs_moved.emit, self._run)  # (the row shows once that's read)
        self._read_modes()
        self._tick.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._tick.stop()
        store = needs_store()
        if store is not None and self._listening:
            store.unlisten(self._store_changed)
            self._listening = False
        super().hideEvent(event)


def logo(place: str, size: int = 20) -> QLabel:
    mark = QLabel()
    mark.setStyleSheet("background: transparent;")
    if platform_logos.has_logo(place):
        mark.setPixmap(platform_logos.tile(place, size))
    mark.setFixedSize(QSize(size, size))
    return mark


def _thread_run(job: Callable, done: Callable | None = None) -> None:
    """A worker for one web call; done(result, error) on that worker (the page hands it on with a signal)."""
    import threading

    def go() -> None:
        try:
            result, error = job(), None
        except Exception as exc:  # noqa: BLE001 - worded errors go back to the page
            result, error = None, exc
        if done is not None:
            done(result, error)

    threading.Thread(target=go, name="moderation", daemon=True).start()


# Log -----------------------------------------------------------------------------------------------------------

LOG_SHOWN = 200  # lines read for the list (the newest)
LOG_ROW_H = 42
ACTION_PICKS = (("", "Every Action"), ("ban", "Banned"), ("timeout", "Timeout"), ("warn", "Warned"),
                ("delete", "Deleted"), ("unban", "Unbanned"), ("permit", "Link Allowed"), ("lock", "Locked"))
PLACE_PICKS = (("", "Every Place"), ("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"))
BY_PICKS = (("", "Everyone"), ("sprigcast", "SprigCast"), ("you", "You"), ("mod", "Your Mods"))
LOG_COLUMNS = (("Today", 72), ("Who", 0), ("What", 0), ("Why", 0), ("By", 130))  # 0 = shares what's left


def what_words(row: dict[str, Any]) -> str:
    action = str(row.get("action", ""))
    text = tt(DONE_WORDS.get(action, action.replace("_", " ").title()))
    seconds = int(row.get("seconds", 0) or 0)
    if action == "timeout" and seconds:
        text += " " + (f"{seconds // 60} min" if seconds >= 60 else f"{seconds} s")
    return text


def what_colour(action: str) -> str:
    """(Petal) Banned red; Timeout and Warned amber; the rest plain."""
    if action == "ban":
        return theme.BAD
    if action in ("timeout", "warn"):
        return theme.WARN
    return theme.TEXT_BRIGHT


def by_words(row: dict[str, Any]) -> str:
    by = str(row.get("by", ""))
    if by == "you":
        return tr("You")
    if by == "mod":
        return str(row.get("mod") or tr("A Mod"))
    return "SprigCast"


class LogPage(ModPage):
    """Moderation › Log: find a name, pick an action, a place, who did it. Clear Log and Clear Every Month sit in
    the window's foot while this page shows."""

    def __init__(self, run: Callable | None = None, parent: QWidget | None = None):
        super().__init__("Log", with_channel=True, parent=parent)
        from sprigcast.app.card import combo
        from sprigcast.app.sound_pickers import search_field

        self._run = run or _thread_run
        self.find = search_field("Find a Name")
        self.find.setFixedHeight(32)  # (Poppy, es/fr at 1024) the head's boxes give a little before they crowd
        self.find.setMinimumWidth(140)
        self.find.setMaximumWidth(170)
        self.find.textChanged.connect(lambda _t: self.refresh())
        self.picks: dict[str, QComboBox] = {}
        for at, (key, choices) in enumerate((("action", ACTION_PICKS), ("place", PLACE_PICKS), ("by", BY_PICKS))):
            pick = combo()
            for value, name in choices:
                pick.addItem(tt(name), value)
            pick.setFixedHeight(32)
            pick.setMinimumWidth(120)
            pick.setMaximumWidth(150)
            pick.currentIndexChanged.connect(lambda _i: self.refresh())
            self.picks[key] = pick
        if self.channel is not None:
            self.channel.setMinimumWidth(130)
            self.channel.setMaximumWidth(170)
        spot = self.head.indexOf(self.channel) if self.channel is not None else self.head.count()
        for widget in (self.find, *self.picks.values()):
            self.head.insertWidget(spot, widget)
            spot += 1

        card = QFrame()
        card.setObjectName("modCard")
        box = QVBoxLayout(card)
        box.setContentsMargins(14, 0, 14, 0)
        box.setSpacing(0)
        box.addWidget(self._line([(tt(name), 14, 800, theme.TEXT_BRIGHT) for name, _w in LOG_COLUMNS],
                                 "modRow", BAR_H, header=True))
        self.rows_holder = QWidget()
        self.rows_holder.setStyleSheet("background: transparent;")
        self.rows_box = QVBoxLayout(self.rows_holder)
        self.rows_box.setContentsMargins(0, 0, 0, 0)
        self.rows_box.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setWidget(self.rows_holder)
        box.addWidget(scroll, 1)
        self.well.addWidget(card, 1)

        # the window's foot, left (ChatWindow shows them only on this page)
        from sprigcast.app.live_stage import Switch

        self.clear_button = button("Clear Log", "bad", 32)
        self.clear_button.clicked.connect(self._clear)
        self.monthly = Switch()
        self.monthly.setChecked(bool(automod().get().get("log_monthly", True)))
        self.monthly.setAccessibleName(tr("Clear Every Month"))
        self.monthly.toggled.connect(self._monthly)
        monthly_words = words(tt("Clear Every Month"), 14, 700, theme.TEXT_BRIGHT)
        self.foot_widgets = [self.clear_button, monthly_words, self.monthly]

    def _line(self, cells, name: str, height: int, header: bool = False, place: str = "") -> QFrame:
        line = QFrame()
        line.setObjectName(name)
        line.setFixedHeight(height)
        lay = QHBoxLayout(line)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        for (text, size, weight, colour), (_column, width) in zip(cells, LOG_COLUMNS):
            cell = QWidget()
            cell.setStyleSheet("background: transparent;")
            inner = QHBoxLayout(cell)
            inner.setContentsMargins(0, 0, 0, 0)
            inner.setSpacing(8)
            if _column == "Who" and not header:
                inner.addWidget(logo(place, 20))
            label = words(text, size, weight, colour)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setToolTip(text if len(text) > 18 else "")
            inner.addWidget(label, 1)
            if width:
                if _column == "Today":  # (Poppy) fr "Aujourd'hui" was cut at 72 px: as wide as its word
                    from PySide6.QtGui import QFont, QFontMetrics

                    bold = QFont(label.font())
                    bold.setPixelSize(14)
                    bold.setWeight(QFont.Weight(800))
                    width = max(width, QFontMetrics(bold).horizontalAdvance(tt(_column)) + 6)
                cell.setFixedWidth(width)
                lay.addWidget(cell)
            else:
                lay.addWidget(cell, 1)
        return line

    def rows(self) -> list[dict[str, Any]]:
        try:
            from sprigcast.chat import mod_log

            found = mod_log.one().rows(place=str(self.picks["place"].currentData() or ""),
                                       action=str(self.picks["action"].currentData() or ""),
                                       by=str(self.picks["by"].currentData() or ""), limit=LOG_SHOWN)
        except Exception:  # noqa: BLE001
            log.debug("moderation: log couldn't be read", exc_info=True)
            return []
        name = self.find.text().strip().lower()
        return [r for r in found if not name or name in str(r.get("user", "")).lower()]

    def refresh(self) -> None:
        while self.rows_box.count():
            item = self.rows_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        rows = self.rows()
        today = time.strftime("%Y-%m-%d")
        for i, row in enumerate(rows):
            at = float(row.get("at", 0) or 0)
            stamp = time.localtime(at)
            when = time.strftime("%H:%M" if time.strftime("%Y-%m-%d", stamp) == today else "%b %d", stamp)
            action = str(row.get("action", ""))
            cells = [(when, 14, 600, theme.MUTED),
                     (str(row.get("user") or ""), 14, 800, theme.TEXT_BRIGHT),
                     (what_words(row), 14, 800, what_colour(action)),
                     (str(row.get("why") or ""), 14, 600, theme.MUTED),
                     (by_words(row), 14, 700, theme.TEXT_BRIGHT)]
            self.rows_box.addWidget(self._line(cells, "modRowLast" if i == len(rows) - 1 else "modRow", LOG_ROW_H,
                                               place=str(row.get("place", ""))))
        if not rows:
            empty = words(tr("Nothing in the log yet."), 14, 600, theme.MUTED)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setMinimumHeight(LOG_ROW_H * 2)
            self.rows_box.addWidget(empty)
        self.rows_box.addStretch(1)
        self.clear_button.setEnabled(bool(rows))

    def _clear(self) -> None:
        from sprigcast.app.message import confirm

        if not confirm(self, "Clear the Log?", "Every line of the moderation log goes. This can't be undone.",
                       tr("Clear Log"), tr("Keep It")):
            return
        from sprigcast.chat import mod_log

        mod_log.one().clear()
        self.refresh()

    def _monthly(self, on: bool) -> None:
        mod = automod()
        values = dict(mod.get())
        values.pop("level", None)
        values["log_monthly"] = bool(on)
        mod.apply(values)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()
