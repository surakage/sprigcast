"""Moderation › People and Bot Defense (Petal pc-08 mod-people-*.png, mod-bots-*.png; user "Build" 2026-12-28).

People: Left Alone (who Auto Mod never acts on), the Ignore List as cards (Ignored = names you added, Hidden = your
own bot accounts SprigCast leaves out by itself), Auto Mod's Bans with Undo, and Mod Notes (local, never sent).
Bot Defense: Follow Floods, Hate Raids, Offline Lock and Known Bots as cards, then Unfollows (Twitch only)."""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.moderation_pages import (  # noqa: I001
    mini_x,
    AMBER,
    CARD_GAP,
    Card,
    ModPage,
    _thread_run,
    automod,
    button,
    card_style,
    logo,
    words,
)
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)
LIST_ROW_H = 48


def when_words(epoch: float) -> str:
    """11:42 today, Yesterday, Dec 24."""
    if not epoch:
        return ""
    stamp = time.localtime(epoch)
    today = time.localtime()
    if stamp[:3] == today[:3]:
        return time.strftime("%H:%M", stamp)
    if time.localtime(time.time() - 86400)[:3] == stamp[:3]:
        return tr("Yesterday")
    return time.strftime("%b %d", stamp).replace(" 0", " ")


def add_link(text: str = "Add") -> QPushButton:
    """(Petal) a plain green + Add in a card's bar."""
    b = QPushButton("+ " + tt(text))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.ACCENT};"
                    " font-size: 14px; font-weight: 800; padding: 0px 2px; min-height: 28px; }"
                    f"QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; }}")
    return b


def scroller(inner: QWidget) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    scroll.viewport().setStyleSheet("background: transparent;")
    scroll.setWidget(inner)
    return scroll


def clear_box(box) -> None:
    while box.count():
        item = box.takeAt(0)
        if item.widget() is not None:
            item.widget().deleteLater()


def cross(tip: str) -> QPushButton:
    b = mini_x()
    b.setFixedSize(QSize(26, 26))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setToolTip(tr(tip))
    b.setAccessibleName(tr(tip))
    b.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.MUTED};"
                    " font-size: 16px; font-weight: 700; min-height: 24px; max-height: 24px; padding: 0px; margin: 0px; }"
                    f"QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; }}")
    return b


class ListCard(Card):
    """A card whose body is a list that scrolls inside it."""

    def __init__(self, title: str):
        super().__init__(title)
        self.inner = QWidget()
        self.inner.setStyleSheet("background: transparent;")
        self.rows = QVBoxLayout(self.inner)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(0)
        self.scroll = scroller(self.inner)
        self.body.addWidget(self.scroll, 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        """(Petal) whole rows only: the list's window is a number of rows tall, never half a row."""
        super().resizeEvent(event)
        self._fit_rows()

    def _fit_rows(self) -> None:
        first = self.rows.itemAt(0).widget() if self.rows.count() else None
        step = first.minimumHeight() if first is not None and first.minimumHeight() == first.maximumHeight() else LIST_ROW_H
        room = self.height() - self.scroll.mapTo(self, self.scroll.rect().topLeft()).y() - 4
        self.scroll.setMaximumHeight(max(step, room // step * step))

    def line(self, last: bool) -> tuple[QFrame, QHBoxLayout]:
        row = QFrame()
        row.setObjectName("modRowLast" if last else "modRow")
        row.setFixedHeight(LIST_ROW_H)
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        return row, lay

    def empty(self, text: str) -> None:
        note = words(text, 14, 600, theme.MUTED)
        note.setWordWrap(True)
        note.setMinimumHeight(LIST_ROW_H)
        self.rows.addWidget(note)


# People --------------------------------------------------------------------------------------------------------


class PeoplePage(ModPage):
    """Moderation › People."""

    _undone = Signal(bool)

    def __init__(self, parent: QWidget | None = None):
        super().__init__("People", with_channel=True, parent=parent)
        top = QHBoxLayout()
        top.setSpacing(CARD_GAP)
        top.addWidget(self._left_alone(), 1)
        top.addWidget(self._ignore_card(), 1)
        self.well.addLayout(top)
        low = QHBoxLayout()
        low.setSpacing(CARD_GAP)
        self.bans = ListCard("Bans")
        self.bans.bar.addStretch(1)
        see = button("See All", height=30)
        see.setToolTip(tr("Every ban in the Log"))
        see.clicked.connect(self._see_all)
        self.bans.bar.addWidget(see)
        low.addWidget(self.bans, 1)
        self.notes = ListCard("Mod Notes")
        self.notes.bar.addStretch(1)
        add = add_link()
        add.clicked.connect(lambda: self._edit_note({}))
        self.notes.bar.addWidget(add)
        low.addWidget(self.notes, 1)
        self.well.addLayout(low, 1)
        self._undone.connect(lambda _ok: self.refresh())
        self.open_log: Callable[[str], None] = lambda _action: None

    # Left Alone ---------------------------------------------------------------------------------------------

    def _left_alone(self) -> Card:
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.moderation_pages import ROW_H

        card = Card("Left Alone")
        card.setToolTip(tr("Auto Mod never acts on these, wherever it watches"))
        self.subs = Switch()
        self.subs.setAccessibleName(tr("Subscribers"))
        self.subs.toggled.connect(lambda on: self._keep(trust_subs=bool(on)))
        card.row("Subscribers", self.subs)
        self.regulars = Switch()
        self.regulars.setAccessibleName(tr("Regulars"))
        self.regulars.toggled.connect(lambda on: self._keep(trust_regulars=bool(on)))
        card.row("Regulars", self.regulars)
        from PySide6.QtWidgets import QSpinBox

        from sprigcast.chat import automod as am

        self.streams = QSpinBox()
        self.streams.setRange(*am.LIMITS["regular_streams"])
        self.streams.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.streams.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from sprigcast.app.settings_dialog import CENTRED

        self.streams.setStyleSheet(CENTRED)
        self.streams.setFixedSize(60, 34)
        self.streams.editingFinished.connect(lambda: self._keep(regular_streams=int(self.streams.value())))
        card.row("Regular After", self.streams, words(tr("streams"), 13, 600, theme.MUTED), last=True)
        card.body.addStretch(1)
        return card

    def _keep(self, **values) -> None:
        mod = automod()
        whole = {**mod.get(), **values}
        whole.pop("level", None)
        mod.apply(whole)

    # Ignore List -------------------------------------------------------------------------------------------

    def _ignore_card(self) -> Card:
        from sprigcast.app.segmented import Segmented

        card = Card("Ignore List")
        card.setToolTip(tr("Chat on stream, plugins and alerts leave these accounts out"))
        card.bar.addStretch(1)
        self.ignore_kind = Segmented([("ignored", tt("Ignored")), ("hidden", tt("Hidden"))], "ignored")
        self.ignore_kind.picked.connect(lambda _k: self._fill_ignored())
        card.bar.addWidget(self.ignore_kind)
        self.ignore_add = add_link()
        self.ignore_add.clicked.connect(self._adding)
        card.bar.addWidget(self.ignore_add)
        holder = QWidget()
        holder.setObjectName("ignoreHolder")
        holder.setStyleSheet("#ignoreHolder { background: transparent; }"
                             f"#ignoreCard {{ background: {theme.RAISED}; border: 1px solid {theme.PANE_LINE};"
                             " border-radius: 10px; }")
        self.ignore_grid = QGridLayout(holder)
        self.ignore_grid.setContentsMargins(0, 12, 0, 12)
        self.ignore_grid.setHorizontalSpacing(10)
        self.ignore_grid.setVerticalSpacing(10)
        self.ignore_holder = holder
        card.body.addWidget(scroller(holder), 1)
        card.setMinimumHeight(220)
        return card

    def _fill_ignored(self, typing: bool = False) -> None:
        from sprigcast import ignored

        clear_box(self.ignore_grid)
        kind = self.ignore_kind.value()
        self.ignore_add.setVisible(kind == "ignored")
        if kind == "ignored":
            shown = [(n["name"], n["place"], True) for n in ignored.load()["names"]]
        else:
            shown = [(name, place, False) for place, name in sorted(ignored.bot_names().items())]
            if ignored.load().get("known_bots"):
                shown.append((tr("Known chat bots ({n})", n=len(ignored.KNOWN_BOTS)), "", False))
        at = 0
        for name, place, removable in shown:
            self.ignore_grid.addWidget(self._ignored(name, place, removable), at // 2, at % 2)
            at += 1
        if typing:
            field = QLineEdit()
            from sprigcast.app.settings_dialog import FIELD_STYLE

            field.setStyleSheet(FIELD_STYLE)
            field.setPlaceholderText(tt("Type a name, then Enter"))
            field.setFixedHeight(40)
            field.setMaxLength(50)
            field.returnPressed.connect(lambda: self._add(field.text()))
            self.ignore_grid.addWidget(field, at // 2, at % 2)
            field.setFocus()
            at += 1
        if not at:
            self.ignore_grid.addWidget(words(tr("No names yet.") if kind == "ignored" else
                                             tr("Your bot accounts show here once they're signed in."),
                                             14, 600, theme.MUTED), 0, 0, 1, 2)
        self.ignore_grid.setRowStretch(self.ignore_grid.rowCount(), 1)

    def _ignored(self, name: str, place: str, removable: bool) -> QFrame:
        card = QFrame()
        card.setObjectName("ignoreCard")
        card.setFixedHeight(40)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(10, 0, 6, 0)
        lay.setSpacing(10)
        lay.addWidget(logo(place, 20))
        label = words(name, 14, 800, theme.TEXT_BRIGHT)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        label.setMinimumWidth(80)
        label.setToolTip(name if place else tr("{name}, every place", name=name))
        lay.addWidget(label, 1)
        if removable:
            x = cross("Take Off the List")
            x.clicked.connect(lambda _=False: self._remove(name, place))
            lay.addWidget(x)
        return card

    def _adding(self) -> None:
        self._fill_ignored(typing=True)

    def _add(self, typed: str) -> None:
        from sprigcast import ignored

        name = ignored.clean(typed)
        if name:
            ignored.add(name, "")
        self._fill_ignored()

    def _remove(self, name: str, place: str) -> None:
        from sprigcast import ignored

        ignored.remove(name, place)
        self._fill_ignored()

    # Bans ---------------------------------------------------------------------------------------------------

    def _fill_bans(self) -> None:
        clear_box(self.bans.rows)
        try:
            rows = [r for r in automod().bans() if not r.get("undone")][:20]
        except Exception:  # noqa: BLE001
            rows = []
        from sprigcast.app.mod_filters import FILTERS

        for i, row in enumerate(rows):
            line, lay = self.bans.line(i == len(rows) - 1)
            line.setFixedHeight(56)
            lay.addWidget(logo(str(row.get("platform", "")), 20))
            who = QVBoxLayout()
            who.setSpacing(0)
            who.addWidget(words(str(row.get("user", "")), 14, 800, theme.TEXT_BRIGHT))
            rule = str(row.get("rule", ""))
            why = tt(FILTERS[rule][0]) if rule in FILTERS else (tr("By You") if rule == "you" else rule.title())
            who.addWidget(words(why, 13, 600, theme.MUTED))
            lay.addLayout(who, 1)
            lay.addWidget(words(when_words(float(row.get("when", 0) or 0)), 13, 600, theme.MUTED))
            undo = button("Undo", height=30)
            undo.setToolTip(tr("Unban everywhere this ban was made"))
            undo.clicked.connect(lambda _=False, r=row: self._undo(r))
            lay.addWidget(undo)
            self.bans.rows.addWidget(line)
        if not rows:
            self.bans.empty(tr("No bans."))
        self.bans.rows.addStretch(1)
        self.bans._fit_rows()

    def _undo(self, row: dict) -> None:
        automod().undo_soon(str(row.get("id", "")), lambda ok: self._undone.emit(bool(ok)))

    def _see_all(self) -> None:
        self.open_log("ban")

    # Mod Notes ----------------------------------------------------------------------------------------------

    def _fill_notes(self) -> None:
        clear_box(self.notes.rows)
        try:
            from sprigcast.chat import mod_notes

            rows = mod_notes.one().all()
        except Exception:  # noqa: BLE001
            rows = []
        for i, row in enumerate(rows):
            line, lay = self.notes.line(i == len(rows) - 1)
            lay.addWidget(logo(str(row.get("place", "")), 20))
            who = words(str(row.get("user", "")), 14, 800, theme.TEXT_BRIGHT)
            who.setFixedWidth(130)
            lay.addWidget(who)
            text = words(str(row.get("text", "")), 14, 600, theme.TEXT)
            text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            text.setToolTip(str(row.get("text", "")))
            lay.addWidget(text, 1)
            pencil = QPushButton()
            from sprigcast.app import icons

            pencil.setIcon(icons.icon("pencil", theme.MUTED, 16))
            pencil.setFixedSize(QSize(28, 28))
            pencil.setCursor(Qt.CursorShape.PointingHandCursor)
            pencil.setToolTip(tr("Edit Note"))
            pencil.setAccessibleName(tr("Edit Note"))
            pencil.setStyleSheet("QPushButton { background: transparent; border: none; min-height: 26px; max-height: 26px; padding: 0px; margin: 0px; }")
            pencil.clicked.connect(lambda _=False, r=row: self._edit_note(r))
            lay.addWidget(pencil)
            self.notes.rows.addWidget(line)
        if not rows:
            self.notes.empty(tr("No notes yet. Notes stay on this computer."))
        self.notes.rows.addStretch(1)

    def _edit_note(self, row: dict) -> None:
        from sprigcast.app.mod_filter_settings import keys_popup
        from sprigcast.chat import mod_notes

        from sprigcast.app import shown_places

        first = str(row.get("place") or next((p for p in shown_places.start() if p != "tiktok"), "twitch"))
        places = shown_places.offered([("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick")], first,
                                      gone=shown_places.chat_hidden())
        values = {"place": first, "user": str(row.get("user") or ""),
                  "text": str(row.get("text") or "")}
        got = keys_popup(self, "Mod Note", "pencil", values, (("Quick Start", ("place", "user", "text")),),
                         {"place": "Place", "user": "Name", "text": "Note"},
                         choices={"place": places},
                         panel_titles={"Quick Start": "Note"})
        if got is None:
            return
        new, _on = got
        user = str(new.get("user") or "").strip()
        if not user:
            return
        if row and (row.get("user") != user or row.get("place") != new.get("place")):
            mod_notes.one().set(str(row.get("place")), str(row.get("user")), "")
        mod_notes.one().set(str(new.get("place")), user, str(new.get("text") or ""))
        self._fill_notes()

    def refresh(self) -> None:
        s = automod().get()
        for switch, key in ((self.subs, "trust_subs"), (self.regulars, "trust_regulars")):
            switch.blockSignals(True)
            switch.setChecked(bool(s.get(key)))
            switch.blockSignals(False)
        self.streams.blockSignals(True)
        self.streams.setValue(int(s.get("regular_streams") or 3))
        self.streams.blockSignals(False)
        self._fill_ignored()
        self._fill_bans()
        self._fill_notes()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()


# Bot Defense ---------------------------------------------------------------------------------------------------


class DefenseCard(QFrame):
    """(Petal) as a filter card, with its icon before the name."""

    def __init__(self, name: str, icon: str, opened: Callable[[], None] | None, switched: Callable[[bool], None]):
        super().__init__()
        from sprigcast.app import icons
        from sprigcast.app.live_stage import Switch

        self.setObjectName("modCard")
        self.setStyleSheet(card_style())
        self.setFixedHeight(132)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 12, 14, 12)
        box.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(icons.pixmap(icon, theme.TEXT_BRIGHT, 18))
        mark.setStyleSheet("background: transparent;")
        top.addWidget(mark)
        top.addWidget(words(tt(name), 15, 800, theme.TEXT_BRIGHT), 1)
        self.switch = Switch()
        self.switch.setAccessibleName(tt(name))
        self.switch.toggled.connect(lambda on: switched(bool(on)))
        top.addWidget(self.switch)
        box.addLayout(top)
        self.limit = words("", 14, 600, theme.MUTED)
        box.addWidget(self.limit)
        box.addStretch(1)
        foot = QWidget()
        foot.setStyleSheet("background: transparent;")
        low = QHBoxLayout(foot)
        low.setContentsMargins(0, 0, 0, 0)
        self.action = words("", 14, 800, theme.TEXT_BRIGHT)
        low.addWidget(self.action, 1)
        if opened is not None:
            more = button("Settings", height=32)
            more.clicked.connect(opened)
            low.addWidget(more)
        else:
            low.addSpacing(32)
        box.addWidget(foot)

    def show_state(self, on: bool, limit: str, action: str, amber: bool = False) -> None:
        self.switch.blockSignals(True)
        self.switch.setChecked(on)
        self.switch.blockSignals(False)
        self.limit.setText(limit)
        self.action.setText(action)
        colour = theme.MUTED if not on else (theme.WARN if theme.mode_in_use == "light" else AMBER) if amber \
            else theme.TEXT_BRIGHT
        self.action.setStyleSheet(f"color: {colour}; font-size: 14px; font-weight: 800; background: transparent;")


def minutes_words(seconds: int) -> str:
    return tr("{n} min", n=max(1, seconds // 60)) if seconds >= 60 else tr("{n} s", n=seconds)


class BotsPage(ModPage):
    """Moderation › Bot Defense."""

    _changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Bot Defense", with_channel=True, parent=parent)
        grid = QGridLayout()
        grid.setHorizontalSpacing(CARD_GAP)
        grid.setVerticalSpacing(CARD_GAP)
        self.floods = DefenseCard("Follow Floods", "pack:people", self._flood_settings,
                                  lambda on: self._flood(enabled=on))
        self.raids = DefenseCard("Hate Raids", "outline:shield", self._raid_settings,
                                 lambda on: self._defense(hate_raid=on))
        self.lock = DefenseCard("Offline Lock", "pack:lock", self._lock_settings,
                                lambda on: self._defense(offline_lock=on))
        self.known = DefenseCard("Known Bots", "pack:block", None, self._known)
        for i, card in enumerate((self.floods, self.raids, self.lock, self.known)):
            grid.addWidget(card, i // 2, i % 2)
        self.well.addLayout(grid)
        self.unfollows = ListCard("Unfollows")
        mark = logo("twitch", 20)
        mark.setToolTip(tr("Twitch only"))
        self.unfollows.bar.addWidget(mark)
        self.unfollows.bar.addStretch(1)
        self.unfollow_status = words("", 13, 600, theme.MUTED)
        self.unfollows.bar.addWidget(self.unfollow_status)
        self.clear_all = button("Clear", height=30)
        self.clear_all.clicked.connect(self._clear_unfollows)
        self.unfollows.bar.addWidget(self.clear_all)
        self.check_now = button("Check Now", height=30)
        self.check_now.clicked.connect(self._check_now)
        self.unfollows.bar.addWidget(self.check_now)
        from sprigcast.app.live_stage import Switch

        self.track = Switch()
        self.track.setAccessibleName(tr("Track Unfollows"))
        self.track.toggled.connect(self._track)
        self.unfollows.bar.addWidget(self.track)
        self.well.addWidget(self.unfollows, 1)
        self._tick = QTimer(self, interval=2000)  # picks up a Check Now as it lands (a file read, no calls)
        self._tick.timeout.connect(self._fill_unfollows)

    # the four cards --------------------------------------------------------------------------------------------

    def _flood(self, **values) -> None:
        from sprigcast.chat import follow_flood

        flood = follow_flood.one()
        flood.apply({**flood.get(), **values})
        self.refresh()

    def _defense(self, **values) -> None:
        from sprigcast.chat import bot_defense

        one = bot_defense.one()
        one.apply({**one.get(), **values})
        self.refresh()

    def _known(self, on: bool) -> None:
        from sprigcast import ignored

        ignored.save({"known_bots": bool(on)})
        self.refresh()

    def _flood_settings(self) -> None:
        from sprigcast.app.mod_filter_settings import keys_popup
        from sprigcast.chat import follow_flood

        s = follow_flood.one().get()
        keys = ("count", "window_s", "hold", "shield", "remove", "new_days", "quiet_s")
        lim = follow_flood.LIMITS
        got = keys_popup(self, "Follow Floods", "pack:people", {k: s[k] for k in keys},
                         (("Quick Start", ("count", "window_s", "quiet_s")), ("What Happens", keys[2:6])),
                         {"count": "Follows", "window_s": "Within", "quiet_s": "Over After", "hold": "Hold Alerts",
                          "shield": "Shield Mode", "remove": "Remove New Accounts", "new_days": "New Means Under"},
                         {"window_s": "s", "quiet_s": "s", "new_days": "days"},
                         {k: (*lim[k], 1) for k in lim}, on=bool(s.get("enabled")),
                         panel_titles={"Quick Start": "A Flood Is"})
        if got is not None:
            values, on = got
            self._flood(**values, enabled=on)

    def _raid_settings(self) -> None:
        from sprigcast.app.mod_filter_settings import keys_popup
        from sprigcast.chat import bot_defense

        s = bot_defense.one().get()
        keys = ("raid_accounts", "raid_window_s", "raid_quiet_s", "raid_shield", "raid_ban", "raid_new_days")
        lim = bot_defense.LIMITS
        got = keys_popup(self, "Hate Raids", "outline:shield", {k: s[k] for k in keys},
                         (("Quick Start", keys[:3]), ("What Happens", keys[3:])),
                         {"raid_accounts": "New Accounts", "raid_window_s": "Within", "raid_quiet_s": "Over After",
                          "raid_shield": "Shield Mode", "raid_ban": "Ban Them", "raid_new_days": "New Means Under"},
                         {"raid_window_s": "s", "raid_quiet_s": "s", "raid_new_days": "days"},
                         {k: (*lim[k], 1) for k in keys if k in lim}, on=bool(s.get("hate_raid")),
                         panel_titles={"Quick Start": "A Raid Is"})
        if got is not None:
            values, on = got
            self._defense(**values, hate_raid=on)

    def _lock_settings(self) -> None:
        from sprigcast.app.mod_filter_settings import keys_popup
        from sprigcast.chat import bot_defense

        s = bot_defense.one().get()
        got = keys_popup(self, "Offline Lock", "pack:lock", {"offline_after_s": int(s["offline_after_s"]) // 60},
                         (("Quick Start", ("offline_after_s",)),), {"offline_after_s": "After the Stream"},
                         {"offline_after_s": "min"}, {"offline_after_s": (0, 60, 1)}, on=bool(s.get("offline_lock")),
                         panel_titles={"Quick Start": "Shield Mode Goes On"})
        if got is not None:
            values, on = got
            self._defense(offline_after_s=int(values["offline_after_s"]) * 60, offline_lock=on)

    def refresh(self) -> None:
        from sprigcast import ignored
        from sprigcast.chat import bot_defense, follow_flood

        f = follow_flood.one().get()
        does = [tr("Hold Alerts")] if f.get("hold") else []
        if f.get("shield"):
            does.append(tr("Shield Mode"))
        if f.get("remove"):
            does.append(tr("Remove"))
        self.floods.show_state(bool(f.get("enabled")), tr("{n} follows in {s} s", n=f["count"], s=f["window_s"]),
                               " · ".join(does) or tr("Only Noted"), amber=bool(f.get("remove")))
        d = bot_defense.one().get()
        raid = [tr("Shield Mode")] if d.get("raid_shield") else []
        if d.get("raid_ban"):
            raid.append(tr("Ban"))
        self.raids.show_state(bool(d.get("hate_raid")), tr("{n} new accounts, same line", n=d["raid_accounts"]),
                              tr(" and ").join(raid) or tr("Kept Off Stream"), amber=bool(d.get("raid_ban")))
        self.lock.show_state(bool(d.get("offline_lock")),
                             tr("{when} after the stream", when=minutes_words(int(d["offline_after_s"])))
                             if d["offline_after_s"] else tr("As the stream ends"), tr("Shield Mode"))
        self.known.show_state(bool(ignored.load().get("known_bots")),
                              tr("{n} accounts", n=f"{len(ignored.KNOWN_BOTS):,}"), tr("Ignored"))
        self.known.setToolTip(tr("Nightbot, StreamElements, Streamlabs, Moobot and other chat bots: their lines "
                                 "stay out of chat on stream, plugins and alerts"))
        self._fill_unfollows()

    # Unfollows ----------------------------------------------------------------------------------------------

    def _fill_unfollows(self) -> None:
        from sprigcast import chat_unfollows
        from sprigcast.app.unfollows_page import ago

        data = chat_unfollows.unfollows()
        on = bool(data.get("on"))
        busy = bool(getattr(chat_unfollows.RUN, "busy", False))
        self.track.blockSignals(True)
        self.track.setChecked(on)
        self.track.blockSignals(False)
        self.check_now.setEnabled(on and not busy)
        lines = list(data.get("unfollows") or [])
        self.clear_all.setVisible(bool(lines))
        self.unfollow_status.setText(tr("Checking…") if busy else "")
        key = (on, tuple((u.get("id"), u.get("left"), u.get("back")) for u in lines), int(time.time() // 60))
        if key == getattr(self, "_shown", None):
            return
        self._shown = key
        clear_box(self.unfollows.rows)
        for i, line in enumerate(lines[:100]):
            row, lay = self.unfollows.line(i == len(lines[:100]) - 1)
            lay.addWidget(words(str(line.get("name") or ""), 14, 800, theme.TEXT_BRIGHT), 1)
            if line.get("back"):
                tag = QLabel(tt("Came Back"))
                tag.setStyleSheet(f"color: {theme.ACCENT}; border: 1px solid {theme.ACCENT}; border-radius: 11px;"
                                  " padding: 1px 10px; font-size: 13px; font-weight: 800; background: transparent;")
                tag.setFixedHeight(24)
                lay.addWidget(tag)
                lay.addSpacing(30)
            lay.addWidget(words(ago(float(line.get("left") or 0)).capitalize(), 13, 600, theme.MUTED))
            self.unfollows.rows.addWidget(row)
        if not lines:
            self.unfollows.empty(tr("Turn it on to see who unfollows your Twitch channel.") if not on else
                                 tr("No one has unfollowed since tracking started."))
        self.unfollows.rows.addStretch(1)

    def _track(self, on: bool) -> None:
        from sprigcast import chat_unfollows

        chat_unfollows.set_on(bool(on))
        self._shown = None
        self._fill_unfollows()

    def _check_now(self) -> None:
        from sprigcast import chat_unfollows

        chat_unfollows.check_now()
        self.unfollow_status.setText(tr("Checking…"))

    def _clear_unfollows(self) -> None:
        from sprigcast import chat_unfollows
        from sprigcast.app.message import confirm

        if confirm(self, "Clear Unfollows?", "Every line goes from the Unfollows list.", tr("Clear"), tr("Keep")):
            chat_unfollows.forget(None)
            self._shown = None
            self._fill_unfollows()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()
        self._tick.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._tick.stop()
        super().hideEvent(event)
