"""Streamer Punishments' Quick Start (user 2026-12-27: "have them as cards like the plugin store or how the deck on
mobile is, one empty one you press it to add a punishment"; Petal pc-08 plugins13): every punishment is a card, the
empty one adds, and a card opens to its own rows in the same panel.

    Filter     a leaf, then one of the filters already on it, and the seconds: it's switched on, then off again.
               Also On: a second sprig that gets the same filter with it, for a garden with two canvases.
               The filter's own settings are never shown or touched.
    Exercise   a name and the reps.

Both say how viewers get it: a Twitch reward (picked only: its price is set where it's made), a price in the Chat
Bot's points, a chat command for it (!punish <name>) and the Twitch extension.

A plugin asks for it with `punishment_cards = (step, effects key, exercises key)`. The two settings keep the plugin's
own text, one a line (store/punishments.py); a part is written only when it's changed here, so older lines stay as
they were. One set of rows is made and filled in for the card that's opened, so a long list stays light.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, settings_parts, theme
from sprigcast.app.card import FIELD_STYLE, SHORT_ROLE, ElideCombo, combo
from sprigcast.app.list_cards import CARD_H, Lines  # noqa: F401 (settings_dialog and tests take them from here)
from sprigcast.app.list_cards import Card as _Card
from sprigcast.app.list_cards import Short as _Short  # noqa: F401
from sprigcast.app.list_cards import number as _number
from sprigcast.core import filter_list
from sprigcast.core.lang import tr, tt

ACROSS = 3
FILTER, EXERCISE = "filter", "exercise"
ICONS = {FILTER: "pack:funnel", EXERCISE: "pack:health"}
# where each part sits in its line
PLACES = {FILTER: {"name": 0, "effect": 1, "leaf": 2, "amount": 3, "points": 4, "reward": 5, "ext": 6, "chat": 7,
                   "filter": 8, "kind": 9, "gift": 10, "kick": 11, "also": 12},
          EXERCISE: {"name": 0, "amount": 1, "points": 2, "reward": 3, "ext": 4, "chat": 5, "gift": 6, "kick": 7}}
NEW = {FILTER: ["New Filter", "filter", "", "10", "500", "none", "off", "chat", "", ""],
       EXERCISE: ["New Exercise", "10", "1000", "none", "off", "chat"]}
EXTENSION = (("off", "Off"), ("points", "Points"), ("bits", "Bits"), ("both", "Points or Bits"))
READY_PICK = "ready:"  # a Filter pick's data for a ready-made filter ("ready:blackout"), which SprigCast adds itself
MORE = "more:"  # the pick that opens the sprig's Filters window
PICK_W = 260



class _ElideEdit(QLineEdit):
    """The typing line of the gift box: while it isn't being typed in, a name longer than the box ends in "…"
    instead of being cut through a letter (Petal, 2026-12-30). The whole name stays its text and its tooltip."""

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.hasFocus() or self.fontMetrics().horizontalAdvance(self.text()) <= self._room().width():
            super().paintEvent(event)
            return
        from PySide6.QtGui import QPainter
        from PySide6.QtWidgets import QStyle, QStyleOptionFrame

        p = QPainter(self)
        frame = QStyleOptionFrame()
        self.initStyleOption(frame)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_PanelLineEdit, frame, p, self)
        room = self._room()
        words, box = self.text(), self.parent()
        if isinstance(box, QComboBox) and box.currentIndex() >= 0 and words == box.currentText():
            words = str(box.itemData(box.currentIndex(), SHORT_ROLE) or words)  # (Petal) the name alone: no cut price
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(room, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                   self.fontMetrics().elidedText(words, Qt.TextElideMode.ElideRight, room.width()))

    def _room(self):
        m = self.textMargins()
        return self.contentsRect().adjusted(m.left() + 2, m.top(), -m.right() - 2, -m.bottom())

class _Lines(QStyledItemDelegate):
    """The drop-down's lines between its groups, in the theme's own line colour (Qt's was lost on the dark one)."""

    def paint(self, painter, option, index) -> None:
        if index.data(Qt.ItemDataRole.AccessibleDescriptionRole) != "separator":
            return super().paint(painter, option, index)
        line = option.rect.adjusted(8, 0, -8, 0)
        painter.fillRect(line.x(), line.center().y(), line.width(), 1, QColor(theme.EDGE))

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        if index.data(Qt.ItemDataRole.AccessibleDescriptionRole) == "separator":
            return QSize(10, 9)
        return super().sizeHint(option, index)


class Punishment:
    """One line of either list."""

    def __init__(self, what: str, parts: list[str]):
        self.what, self.parts = what, parts

    def get(self, part: str) -> str:
        at = PLACES[self.what].get(part, 99)
        return self.parts[at] if at < len(self.parts) else ""

    def put(self, part: str, value: Any) -> None:
        at = PLACES[self.what][part]
        if part in ("gift", "kick", "also") and at >= len(self.parts) and str(value).strip() in ("", "none"):
            return  # (a line that never had one stays as it was, byte for byte)
        self.parts += [""] * (at + 1 - len(self.parts))
        self.parts[at] = " ".join(str(value).replace("|", "/").split())

    def line(self) -> str:
        return " | ".join(self.parts)


def read(effects: str, exercises: str) -> list[Punishment]:
    return [Punishment(what, [p.strip() for p in line.split("|")])
            for what, text in ((FILTER, effects), (EXERCISE, exercises))
            for line in str(text or "").splitlines() if line.strip()]


class PunishmentCards:
    """The step's cards, its Add page and the opened card's rows (the pop-up keeps it on the step's panel)."""

    def __init__(self, dialog, column: QVBoxLayout, frame: QWidget, head: QHBoxLayout, inner: QVBoxLayout,
                 effects: Lines, exercises: Lines):
        from sprigcast.app.event_list import BACK_ICON

        self.dialog, self.frame = dialog, frame
        self.fields = {FILTER: effects, EXERCISE: exercises}
        for field in self.fields.values():
            field.setParent(frame)
        self.items = read(effects.text(), exercises.text())
        self.opened: Punishment | None = None
        self.page = "cards"
        self._filling = False
        self.words = frame.title_words
        self.words.setText(tt("Punishments"))
        self.back_link = QPushButton()
        self.back_link.setObjectName("eventBack")
        self.back_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_link.setAutoDefault(False)
        self.back_link.setToolTip(tr("Back to {list}").replace("{list}", tt("Punishments")))
        self.back_link.setStyleSheet(
            f"#eventBack {{ background: transparent; border: none; padding: 3px 0px 0px 0px; text-align: left;"
            f" color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; }}"
            f"#eventBack:hover {{ color: {theme.ACCENT}; }}")
        self.back_link.setFixedHeight(26)
        self.back_link.setIcon(icons.icon("chevron-left", theme.TEXT_BRIGHT, BACK_ICON))
        self.back_link.setIconSize(QSize(BACK_ICON, BACK_ICON))
        self.back_link.clicked.connect(self.back)
        self.back_link.hide()
        head.insertWidget(max(0, head.indexOf(self.words)), self.back_link, 1)

        from sprigcast.app.leaf_pops import crisp_pill
        from sprigcast.app.media_dialog import Choice

        self.show_pick = crisp_pill(Choice([("", "All"), (FILTER, "Filters"), (EXERCISE, "Exercises")], "", pill=True,
                                           stretch=False))
        self.show_pick.setStyleSheet(self.show_pick.styleSheet() + " #segmented QPushButton { padding: 2px 13px;"
                                     " min-height: 18px; }")  # (its bar is 40 high) clear of the bar's line
        self.show_pick.layout().setContentsMargins(2, 2, 2, 2)
        self.show_pick.group.idClicked.connect(lambda _i: self._deal())
        head.addWidget(self.show_pick)

        self.cards_page, self.add_page, self.edit_page = QWidget(), QWidget(), QWidget()
        for page in (self.cards_page, self.add_page, self.edit_page):
            page.setStyleSheet("background: transparent;")
            inner.addWidget(page)
        self.grid = QGridLayout(self.cards_page)
        self.grid.setContentsMargins(0, 8, 0, 8)
        self.grid.setSpacing(10)
        for col in range(ACROSS):
            self.grid.setColumnStretch(col, 1)
        self.cards: list[_Card] = []
        both = QHBoxLayout(self.add_page)
        both.setContentsMargins(0, 8, 0, 8)
        both.setSpacing(10)
        self.kinds = {}
        for what, name, note in ((FILTER, "Filter", "Turns a Sprig's Filter On"),
                                 (EXERCISE, "Exercise", "Reps for You to Do")):
            card = _Card(ICONS[what], tt(name), tt(note), tall=120, middle=True)
            card.clicked.connect(lambda w=what: self.add(w))
            both.addWidget(card, 1)
            self.kinds[what] = card
        self._make_rows(column)
        self.delete_button = QPushButton(tt("Delete"))
        self.delete_button.setStyleSheet(theme.REMOVE_PILL)
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.setAutoDefault(False)
        self.delete_button.clicked.connect(self.delete)
        self._deal()
        self._turn("cards")

    # The opened card's rows ----------------------------------------------------------------

    def _make_rows(self, column: QVBoxLayout) -> None:
        from sprigcast import community
        from sprigcast.app.live_stage import Switch
        from sprigcast.app import shown_places
        from sprigcast.app.plugin_steps import _next_panel

        self.name = QLineEdit()
        self.name.setStyleSheet(FIELD_STYLE)
        self.name.setFixedWidth(PICK_W)
        self.name.setMaxLength(38)
        self.leaf, self.also, self.filter, self.reward, self.kick, self.ext = (combo(9, ElideCombo) for _ in range(6))
        for pick in (self.leaf, self.also, self.filter, self.reward, self.kick, self.ext):
            pick.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            pick.setFixedWidth(PICK_W)
        self.filter.view().setItemDelegate(_Lines(self.filter))
        self.none_here = QWidget()  # a sound with no filters: the one way to give it one
        line = QHBoxLayout(self.none_here)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        self.add_filter = QPushButton(tt("Add a Filter"))
        self.add_filter.setStyleSheet(theme.button_style(14, "6px 14px"))
        self.add_filter.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_filter.setAutoDefault(False)
        self.add_filter.clicked.connect(self._open_filters)
        line.addWidget(self.add_filter)
        either = QWidget()
        side = QHBoxLayout(either)
        side.setContentsMargins(0, 0, 0, 0)
        side.addWidget(self.filter)
        side.addWidget(self.none_here)
        self.none_here.hide()
        self.seconds, seconds = _number(1, 600, "s")
        self.reps, reps = _number(1, 10_000, "reps")
        self.points, points = _number(1, 1_000_000, "points")
        self.filter.setPlaceholderText(tt("Pick a Filter"))
        for pick in (self.leaf, self.also, self.filter):  # a long name whole, on hover
            pick.currentTextChanged.connect(pick.setToolTip)
        for box, place in ((self.reward, "twitch"), (self.kick, "kick")):
            for key, label in community.reward_choices(place):
                box.addItem(tt(label) if not key else str(label), key or "none")
            box.setToolTip(tr("Make rewards in Tools → Chat → Rewards, then pick one here."))
        for key, label in EXTENSION:
            self.ext.addItem(tt(label), key)
        self.chat = Switch()
        # (user 2026-12-30) the TikTok gift that plays it, through TikFinity (Windows only): picked from a list,
        # any other name typed in
        self.gift = combo(9, ElideCombo)
        self.gift.setFixedWidth(PICK_W)
        self.gift.setEditable(True)
        self.gift.setLineEdit(_ElideEdit(self.gift))
        self.gift.lineEdit().setTextMargins(-2, 0, 0, 0)  # (Petal) its words line up with the other drop-downs
        self.gift.addItem(tt("None"), "")
        from sprigcast.chat import tikfinity

        for gift, coins in tikfinity.gift_choices():
            self.gift.addItem(tr("{gift} ({coins} coins)", gift=gift, coins=f"{coins:,}") if coins > 1
                              else tr("{gift} (1 coin)", gift=gift) if coins else gift, gift)
            self.gift.setItemData(self.gift.count() - 1, gift, SHORT_ROLE)  # (Petal) never a cut price
        self.gift.setToolTip(tr("Sending this gift on TikTok plays it (needs TikFinity, Tools → TikFinity)."))
        self.rows = {name: settings_parts.SetRow(tt(label), widget) for name, label, widget in (
            ("name", "Name", self.name), ("leaf", "Sprig", self.leaf), ("filter", "Filter", either),
            ("also", "Also On", self.also),
            ("seconds", "Turns Off After", seconds), ("reps", "Reps", reps), ("reward", "Twitch Reward", self.reward),
            ("kick", "Kick Reward", self.kick),
            ("points", "Chat Bot Points", points), ("chat", "Chat Command", self.chat),
            ("ext", "Twitch Extension", self.ext), ("gift", "TikTok Gift", self.gift))}
        box = QVBoxLayout(self.edit_page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(settings_parts.ROW_GAP)
        for name in ("name", "leaf", "filter", "also", "seconds", "reps"):
            box.addWidget(self.rows[name])
        how = _next_panel(self.dialog, column, self.frame, "How Viewers Get It")
        self.how_panel = self.dialog.step_panels[self.frame][-1]
        for name in ("reward", "kick", "points", "chat", "ext"):
            how.addWidget(self.rows[name])
        how.addWidget(self.rows["gift"])
        gone = shown_places.hidden()  # (user 2026-12-30) only the signed-in platforms; the rest stays saved
        for name, place in (("reward", "twitch"), ("kick", "kick"), ("ext", "twitch"), ("gift", "tiktok")):
            if place in gone:
                self.rows[name].hide()
        self.name.textChanged.connect(lambda text: self._set("name", text.strip()))
        self.leaf.currentIndexChanged.connect(self._leaf_picked)
        self.filter.currentIndexChanged.connect(self._filter_picked)
        self.also.currentIndexChanged.connect(lambda _i: self._set("also", self.also.currentData()))
        self.seconds.valueChanged.connect(lambda n: self._set("amount", n))
        self.reps.valueChanged.connect(lambda n: self._set("amount", n))
        self.points.valueChanged.connect(lambda n: self._set("points", n))
        self.reward.currentIndexChanged.connect(lambda _i: self._set("reward", self.reward.currentData()))
        self.kick.currentIndexChanged.connect(lambda _i: self._set("kick", self.kick.currentData()))
        self.ext.currentIndexChanged.connect(lambda _i: self._set("ext", self.ext.currentData()))
        self.chat.toggled.connect(self._chat_set)
        self.gift.currentIndexChanged.connect(lambda _i: self._gift_set())
        self.gift.currentTextChanged.connect(lambda text: self.rows["gift"].setToolTip(text))  # whole, on hover
        self.gift.lineEdit().editingFinished.connect(self._gift_set)

    def _gift_set(self) -> None:
        typed = self.gift.currentText().strip()
        picked = self.gift.currentData()
        if picked is None or (typed and typed != self.gift.itemText(self.gift.currentIndex())):
            picked = "" if typed.lower() == tt("None").lower() else typed  # a name typed in
        self._set("gift", picked)

    def _chat_set(self, on: bool) -> None:
        self._set("chat", "chat" if on else "")
        self._chat_hint()

    def _chat_hint(self) -> None:
        """What to type, on hover, with the name as it is now."""
        name = self.opened.get("name") if self.opened is not None else ""
        self.rows["chat"].setToolTip(f"!punish {name}" if name else "")

    def _fill(self, item: Punishment) -> None:
        self._filling = True
        try:
            filters = item.what == FILTER
            for name, shown in (("leaf", filters), ("filter", filters), ("seconds", filters), ("reps", not filters)):
                self.rows[name].setVisible(shown)
            self.name.setText(item.get("name"))
            self.name.setCursorPosition(0)
            (self.seconds if filters else self.reps).setValue(_whole(item.get("amount"), 10))
            self.points.setValue(_whole(item.get("points"), 500 if filters else 1000))
            for part, box in (("reward", self.reward), ("kick", self.kick)):
                reward = item.get(part) or "none"
                gone = box.findData("gone")
                if gone >= 0:
                    box.removeItem(gone)
                if box.findData(reward) < 0:  # another account's, or not read from its platform yet
                    box.addItem(tt("A Reward Not Listed"), "gone")
                    reward = "gone"
                box.setCurrentIndex(box.findData(reward))
            self.ext.setCurrentIndex(max(0, self.ext.findData(item.get("ext").lower() or "off")))
            self.chat.setChecked(item.get("chat").lower() == "chat")
            self._chat_hint()
            gift = item.get("gift")
            at = self.gift.findData(gift)
            if at < 0 and gift:
                self.gift.addItem(gift, gift)
                at = self.gift.count() - 1
            self.gift.setCurrentIndex(max(0, at))
            self.gift.lineEdit().setCursorPosition(0)  # a long name shows from its start
            if filters:
                self._list_leaves(item)
            else:
                self.rows["also"].hide()
        finally:
            self._filling = False

    def _list_leaves(self, item: Punishment) -> None:
        self._leaves = filter_list.sprigs(self.dialog.collection)
        self._shown = filter_list.on_canvases(self.dialog.collection)
        self.leaf.clear()
        self.leaf.addItem(tt("Pick a Sprig"), "")
        for leaf, name, _filters, _kind in self._leaves:
            self.leaf.addItem(name, leaf)
        wanted = item.get("leaf")
        at = self.leaf.findData(wanted) if wanted else 0
        if at < 0:  # an older line names its leaf
            at = next((i + 1 for i, row in enumerate(self._leaves) if row[1] == wanted), -1)
        if at < 0:
            self.leaf.addItem(wanted, wanted)  # renamed or gone since: still named
            at = self.leaf.count() - 1
        self.leaf.setCurrentIndex(at)
        self._list_filters(item)

    def _list_filters(self, item: Punishment) -> None:
        """One list: the sprig's own filters, the ready-made ones SprigCast adds for it, then More Filters."""
        self.filter.clear()
        leaf = self.leaf.currentData()
        row = next((r for r in self._leaves if r[0] == leaf), None)
        own = row[2] if row else []
        effect = item.get("effect").lower()
        wanted = item.get("filter") if effect == "filter" else READY_PICK + effect
        if effect != "filter":  # its own one of that kind is the very filter a ready-made one plays
            kind = filter_list.READY.get(effect)
            wanted = next((key for key, _name, k in own if k == kind), wanted)
        ready = [(READY_PICK + e, name) for e, name in filter_list.ready_for(row[3], own)] if row else []
        if not row and effect != "filter":  # its sprig is gone: still named
            ready = [(wanted, tt(filter_list.ready_name(effect)))]
        for key, name, _kind in own:
            self.filter.addItem(name, key)
        if own and ready:
            self.filter.insertSeparator(self.filter.count())
        for key, name in ready:
            self.filter.addItem(name, key)
        opens = callable(getattr(self.dialog.parent(), "_open_filters", None))
        if ready and opens:
            self.filter.insertSeparator(self.filter.count())
            self.filter.addItem(tt("More Filters"), MORE)
        self.filter.setCurrentIndex(self.filter.findData(wanted) if wanted else -1)  # (-1: says Pick a Filter)
        self.filter.setVisible(self.filter.count() > 0 or not leaf)
        self.filter.setEnabled(self.filter.count() > 0)
        self._picked = self.filter.currentText()
        self.none_here.setVisible(bool(leaf) and self.filter.count() == 0)  # (a sound with none)
        self.add_filter.setVisible(opens)
        self._list_also(item)

    def _others(self, item: Punishment) -> list[tuple[str, str]]:
        """(user 2026-12-30 "Punishments should affect both canvases") the sprigs its filter can also play on: those
        on a canvas its own sprig isn't on, any for a ready-made filter, else those with one of that kind. None for a
        sprig that's on every canvas already (the same one placed, or linked, on both)."""
        leaf = self.leaf.currentData()
        kind = filter_list.READY.get(item.get("effect").lower(), item.get("kind"))
        if not leaf or not kind:
            return []
        here = {canvas for canvas, shown in self._shown.items() if leaf in shown}
        there = set().union(*(shown for canvas, shown in self._shown.items() if canvas not in here))
        return [(key, name) for key, name, filters, what in self._leaves
                if key != leaf and key in there
                and (what not in filter_list.SOUNDS if kind in filter_list.READY_OF
                     else any(k == kind for _i, _n, k in filters))]

    def _list_also(self, item: Punishment) -> None:
        filling, self._filling = self._filling, True
        others, wanted = self._others(item), item.get("also")
        if wanted and wanted not in dict(others):  # renamed, moved or gone since: still named
            others.append((wanted, next((row[1] for row in self._leaves if row[0] == wanted), wanted)))
        self.also.clear()
        self.also.addItem(tt("None"), "")
        for key, name in others:
            self.also.addItem(name, key)
        self.also.setCurrentIndex(max(0, self.also.findData(wanted)))
        self.rows["also"].setVisible(bool(others))
        self._filling = filling

    def _drop_also(self) -> None:
        """A new sprig or filter: a second sprig that can't play it goes back to None. With no filter picked yet it
        stays, for the one picked next."""
        key = self.opened.get("also")
        picked = self.opened.get("effect").lower() != "filter" or self.opened.get("kind")
        if key and (key == self.leaf.currentData() or picked and key not in dict(self._others(self.opened))):
            self.opened.put("also", "")

    def _leaf_picked(self, _index: int) -> None:
        if self._filling or self.opened is None:
            return
        self._filling = True
        self.opened.put("leaf", self.leaf.currentData() or "")
        self.opened.put("filter", "")
        self.opened.put("kind", "")
        was = self._picked
        self._list_filters(self.opened)
        self._filling = False
        if was and not self._picked and self.opened.get("name") == was:
            self.name.setText(NEW[FILTER][0])  # its name went with the filter
        if self.leaf.currentData() and not self._picked:
            self.opened.put("effect", "filter")  # (a sound can't have a ready-made one)
        self._drop_also()
        self._list_also(self.opened)
        self._write()
        self._refit()

    def _filter_picked(self, _index: int) -> None:
        if self._filling or self.opened is None:
            return
        key = self.filter.currentData() or ""
        if key == MORE:
            self._filling = True
            self._list_filters(self.opened)  # back to what was picked, whatever that window adds
            self._filling = False
            self._open_filters()
            return
        name = self.filter.currentText()
        was, self._picked = self._picked, name
        if ready := key.startswith(READY_PICK):
            self.opened.put("effect", key[len(READY_PICK):])
            key = ""
        elif key:
            self.opened.put("effect", "filter")
        row = next((f for leaf in self._leaves if leaf[0] == self.leaf.currentData() for f in leaf[2] if f[0] == key),
                   None)
        self.opened.put("filter", key)
        self.opened.put("kind", row[2] if row else "")
        if (row or ready) and self.opened.get("name") in ("", NEW[FILTER][0], was):
            self.name.setText(name)  # it goes by its filter's name till you give it yours
        self._drop_also()
        self._list_also(self.opened)
        self._write()
        self._refit()

    def _open_filters(self) -> None:
        """The leaf's own Filters window over this one; what's added there is listed on coming back."""
        leaf = self.leaf.currentData()
        source = next((s for s in self.dialog.collection.sources if s.id == leaf), None)
        if source is None:  # a sprig: one of the places it's in
            source = next((s for s in self.dialog.collection.sources if s.kind == "scene"
                           and getattr(self.dialog.collection.part_of(s), "id", None) == leaf), None)
        if source is None or self.opened is None:
            return
        had = {f.id for s in self.dialog.collection.sources for f in s.filters}
        self.dialog.parent()._open_filters(source.id)
        self._switch_off_new(source.id, had)
        self._filling = True
        self._list_leaves(self.opened)
        self._filling = False
        self._refit()

    def _switch_off_new(self, source_id: str, had: set[str]) -> None:
        """A filter added from here is for the punishment, so it starts off: on, every redeem would be refunded."""
        from sprigcast.core.filters import switch

        window = self.dialog.parent()
        garden = self.dialog.collection
        owner = next((s for s in garden.sources if s.id == source_id), None)
        places = [owner, *garden.filter_twins(owner)] if owner is not None else []  # (a sprig: on each canvas)
        new = [f for s in places for f in s.filters if f.id not in had and f.enabled]
        for flt in new:
            switch(flt, False)
        if new and callable(getattr(window, "_changed", None)):
            window._changed()

    def _set(self, part: str, value: Any) -> None:
        if self._filling or self.opened is None or value == "gone":
            return
        self.opened.put(part, value)
        if part == "name":
            self._title()
            self._chat_hint()
        self._write()

    def _write(self) -> None:
        for what, field in self.fields.items():
            field.setText("\n".join(item.line() for item in self.items if item.what == what and item.get("name")))
        self._preview()

    # The pages -------------------------------------------------------------------------------

    def _note(self, item: Punishment) -> tuple[str, str]:
        """The card's line, and the part of it that always shows."""
        if item.what == EXERCISE:
            return tr("{n} reps").replace("{n}", str(_whole(item.get("amount"), 10))), ""
        if item.get("effect").lower() == "filter" and not item.get("filter"):
            return tt("Pick a Filter"), ""
        wanted = item.get("leaf")
        leaf = next((name for key, name, _f, _k in self._named if wanted in (key, name)), wanted)
        if also := item.get("also"):
            leaf += " + " + next((name for key, name, _f, _k in self._named if also in (key, name)), also)
        return leaf, f" · {_whole(item.get('amount'), 10)} s"

    def _deal(self) -> None:
        """The cards, laid out again."""
        self._named = filter_list.sprigs(self.dialog.collection)
        for card in self.cards:
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []
        only = self.show_pick.value()
        for item in self.items:
            if only and item.what != only:
                continue
            note, tail = self._note(item)
            card = _Card(ICONS[item.what], item.get("name"), note, tail=tail)
            card.clicked.connect(lambda i=item: self.open(i))
            self.cards.append(card)
        empty = _Card("", tt("Add"), empty=True)
        empty.clicked.connect(lambda: self.add(only) if only else self._turn("add"))
        self.cards.append(empty)
        for n, card in enumerate(self.cards):
            self.grid.addWidget(card, *divmod(n, ACROSS))
        self._refit()

    def _turn(self, page: str) -> None:
        self.page = page
        self.cards_page.setVisible(page == "cards")
        self.add_page.setVisible(page == "add")
        self.edit_page.setVisible(page == "edit")
        self.how_panel.setVisible(page == "edit")
        self.words.setVisible(page == "cards")
        self.show_pick.setVisible(page == "cards")
        self.back_link.setVisible(page != "cards")
        self._title()
        self.foot()
        self._preview()
        self._refit()

    def foot(self) -> None:
        """The foot's left: the plugin's data buttons on the cards, a red Delete on an opened one."""
        row = getattr(self.dialog, "button_row", None)
        if row is None:
            return
        if row.indexOf(self.delete_button) < 0:
            row.insertWidget(0, self.delete_button)
        self.delete_button.setVisible(self.page == "edit")
        for name in ("back_up_button", "restore_button", "clear_button"):
            button = getattr(self.dialog, name, None)
            if button is not None:
                button.setVisible(self.page == "cards")

    def _title(self) -> None:
        name = tt("Add") if self.opened is None else self.opened.get("name")
        self.back_link.setText(f"{tt('Punishments')} · {name}" if name else tt("Punishments"))

    def open(self, item: Punishment) -> None:
        self.opened = item
        self._fill(item)
        self._turn("edit")

    def add(self, what: str) -> None:
        item = Punishment(what, list(NEW[what]))
        self.items.append(item)
        self._write()
        self.open(item)
        self.name.setFocus()
        self.name.selectAll()

    def delete(self) -> None:
        if self.opened in self.items:
            self.items.remove(self.opened)
        self.opened = None
        self._write()
        self.back()

    def back(self) -> None:
        """Back to the cards. One left without a name takes its kind's."""
        if self.opened is not None and not self.opened.get("name"):
            self.opened.put("name", NEW[self.opened.what][0])
            self._write()
        self.opened = None
        self._deal()
        self._turn("cards")

    def _preview(self) -> None:
        """The Preview shows the opened one."""
        focus = None
        if self.opened is not None:
            same = [i for i in self.items if i.what == self.opened.what and i.get("name")]
            if self.opened in same:
                focus = f"{self.opened.what}:{same.index(self.opened)}"
        if getattr(self.dialog, "preview_focus", None) != focus:
            self.dialog.preview_focus = focus
            grab = getattr(self.dialog, "_grab", None)
            if grab is not None and hasattr(grab, "focus"):
                grab.focus = focus

    def _refit(self) -> None:
        from PySide6.QtCore import QTimer

        from sprigcast.app import plugin_steps

        for part in (self.cards_page, self.add_page, self.edit_page, self.frame,
                     getattr(self.dialog, "step_stack", None)):
            if part is not None:
                part.updateGeometry()
        if hasattr(self.dialog, "step_page"):
            QTimer.singleShot(0, self.dialog, lambda: plugin_steps._fit_height(self.dialog))


def _whole(text: str, default: int) -> int:
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return default


def of(dialog) -> PunishmentCards | None:
    return next((frame.punishment_cards for frame in getattr(dialog, "step_cards", {}).values()
                 if getattr(frame, "punishment_cards", None) is not None), None)


def foot(dialog) -> None:
    """Once the foot is made: its Delete, and leaving the step closes the opened card."""
    cards = of(dialog)
    if cards is None:
        return
    cards.foot()
    stack = getattr(dialog, "step_stack", None)
    if stack is not None:
        stack.currentChanged.connect(lambda _i: cards.back() if cards.page != "cards" else None)
