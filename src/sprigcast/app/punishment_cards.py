"""Streamer Punishments' Quick Start (user 2026-12-27: "have them as cards like the plugin store or how the deck on
mobile is, one empty one you press it to add a punishment"; Petal pc-08 plugins13): every punishment is a card, the
empty one adds, and a card opens to its own rows in the same panel.

    Filter     a leaf, then one of the filters already on it, and the seconds: it's switched on, then off again.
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

from PySide6.QtCore import QPointF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, settings_parts, theme
from sprigcast.app.card import FIELD_STYLE, combo
from sprigcast.core.lang import tr, tt

ACROSS = 3
CARD_H = 96
FILTER, EXERCISE = "filter", "exercise"
ICONS = {FILTER: "pack:funnel", EXERCISE: "pack:health"}
# where each part sits in its line
PLACES = {FILTER: {"name": 0, "effect": 1, "leaf": 2, "amount": 3, "points": 4, "reward": 5, "ext": 6, "chat": 7,
                   "filter": 8, "kind": 9},
          EXERCISE: {"name": 0, "amount": 1, "points": 2, "reward": 3, "ext": 4, "chat": 5}}
NEW = {FILTER: ["New Filter", "filter", "", "10", "500", "none", "off", "chat", "", ""],
       EXERCISE: ["New Exercise", "10", "1000", "none", "off", "chat"]}
EXTENSION = (("off", "Off"), ("points", "Points"), ("bits", "Bits"), ("both", "Points or Bits"))
OLD = "old:"  # a Filter pick's data for an effect from before filters could be picked ("old:blackout")
OLD_EFFECTS = {"blackout": "Blackout", "pixelate": "Hide It", "roll": "Barrel Roll", "freeze": "Freeze Frame",
               "flip": "Hang"}
PICK_W = 200


class Lines(QWidget):
    """The setting's text, held for the pop-up (its cards write it)."""

    textChanged = Signal(str)  # noqa: N815 (Qt's name, so the form treats it like a text box)

    def __init__(self, text: str):
        super().__init__()
        self._text = str(text or "")
        self.hide()

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:  # noqa: N802
        if text != self._text:
            self._text = str(text or "")
            self.textChanged.emit(self._text)


class Punishment:
    """One line of either list."""

    def __init__(self, what: str, parts: list[str]):
        self.what, self.parts = what, parts

    def get(self, part: str) -> str:
        at = PLACES[self.what].get(part, 99)
        return self.parts[at] if at < len(self.parts) else ""

    def put(self, part: str, value: Any) -> None:
        at = PLACES[self.what][part]
        self.parts += [""] * (at + 1 - len(self.parts))
        self.parts[at] = " ".join(str(value).replace("|", "/").split())

    def line(self) -> str:
        return " | ".join(self.parts)


def read(effects: str, exercises: str) -> list[Punishment]:
    return [Punishment(what, [p.strip() for p in line.split("|")])
            for what, text in ((FILTER, effects), (EXERCISE, exercises))
            for line in str(text or "").splitlines() if line.strip()]


def leaves(collection) -> list[tuple[str, str, list[tuple[str, str, str]]]]:
    """(id, name, its filters as (what picks it, name, kind)): the garden's leaves and placed sprigs, those with
    filters first, A to Z."""
    from sprigcast.core.filters import filter_kind

    def named(flt) -> str:
        info = filter_kind(flt.kind)
        return str(flt.name or "") or (tt(info.label) if info is not None else flt.kind)

    out, placed = [], {}
    for source in getattr(collection, "sources", None) or ():
        if source.kind == "scene":
            part = collection.part_of(source)
            if part is not None:
                placed.setdefault(part.id, (part.name, source))
            continue
        out.append((source.id, source.name, [(f.id, named(f), f.kind) for f in source.filters]))
    for sprig, (name, source) in placed.items():  # by kind: each place it's in has a filter of its own
        out.append((sprig, name, [(f.kind, named(f), f.kind) for f in source.filters]))
    return sorted(out, key=lambda row: (not row[2], row[1].lower()))


class _Card(QFrame):
    """A punishment's card: its kind's icon in a quiet square, its name and one short line. The empty one adds."""

    clicked = Signal()

    def __init__(self, icon: str, name: str, note: str = "", empty: bool = False, tall: int = CARD_H,
                 middle: bool = False, tail: str = ""):
        super().__init__()
        self.setObjectName("punishCard")
        self.setFixedHeight(tall)
        self.setMinimumWidth(96)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        note += tail
        self.setAccessibleName(f"{name}, {note}" if note else name)
        self.setToolTip(name)
        edge = f"1px dashed {theme.MUTED}" if empty else f"1px solid {theme.EDGE_STRONG}"
        self.setStyleSheet(f"#punishCard {{ background: {'transparent' if empty else theme.RAISED}; border: {edge};"
                           f" border-radius: 12px; }} #punishCard:hover, #punishCard:focus {{ border-color:"
                           f" {theme.ACCENT}; }}")
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 10, 12, 10)
        box.setSpacing(3)
        if empty:  # (user 12-27) a plain green "+ Add", no ring
            box.addWidget(self._add(name), 0, Qt.AlignmentFlag.AlignCenter)
            return
        where = Qt.AlignmentFlag.AlignHCenter if middle else Qt.AlignmentFlag.AlignLeft
        self.icon = QLabel()
        self.icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.icon.setPixmap(icons.pixmap(icon, theme.TEXT_BRIGHT, 26 if middle else 16, 2.0))
        self.icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if middle:
            self.icon.setStyleSheet("background: transparent; border: none;")
            box.addStretch(1)
        else:
            self.icon.setFixedSize(30, 30)
            self.icon.setStyleSheet(f"background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                                    " border-radius: 8px;")
        box.addWidget(self.icon, 0, where)
        self.words = []
        for text, look in ((name, f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px;"),
                           (note, f"color: {theme.LABEL}; font-weight: 700; font-size: 12px;")):
            if not text:
                continue
            label = _Short(text, tail if text == note else "")
            label.setStyleSheet(look + " background: transparent; border: none;")
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            if middle:
                label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            box.addWidget(label)
            self.words.append(label)
        box.addStretch(1)

    def _add(self, name: str) -> QWidget:
        """The empty card's green plus and its word."""
        holder = QWidget()
        holder.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        holder.setStyleSheet("background: transparent; border: none;")
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(7)
        self.icon = QLabel()
        plus = QPixmap(26, 26)
        plus.setDevicePixelRatio(2.0)
        plus.fill(Qt.GlobalColor.transparent)
        p = QPainter(plus)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.ACCENT), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(6.5, 2.3), QPointF(6.5, 10.7))
        p.drawLine(QPointF(2.3, 6.5), QPointF(10.7, 6.5))
        p.end()
        self.icon.setPixmap(plus)
        word = QLabel(name)
        word.setStyleSheet(f"color: {theme.ACCENT}; font-weight: 800; font-size: 14px;")
        line.addWidget(self.icon)
        line.addWidget(word)
        self.words = [word]
        return holder

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


class _Short(QLabel):
    """Words that end in "…" when their card hasn't room (the whole name is the card's tooltip). `tail` always
    shows: a long leaf's name is cut, never its seconds."""

    def __init__(self, text: str, tail: str = ""):
        super().__init__(text)
        self.full, self.tail = text.removesuffix(tail), tail

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(20, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        fm = self.fontMetrics()
        room = event.size().width() - (fm.horizontalAdvance(self.tail) if self.tail else 0)
        self.setText(fm.elidedText(self.full, Qt.TextElideMode.ElideRight, room) + self.tail)


def _number(least: int, most: int, unit: str) -> tuple[QSpinBox, QWidget]:
    from sprigcast.app.settings_dialog import _snug_number

    box = QSpinBox()
    box.setRange(least, most)
    _snug_number(box, str(most), "")
    holder = QWidget()
    line = QHBoxLayout(holder)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(8)
    line.addWidget(box)
    words = QLabel(tr(unit))
    words.setMinimumWidth(40)
    words.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
    line.addWidget(words)
    holder.words = words
    return box, holder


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
        from sprigcast.app.plugin_steps import _next_panel

        self.name = QLineEdit()
        self.name.setStyleSheet(FIELD_STYLE)
        self.name.setFixedWidth(PICK_W)
        self.name.setMaxLength(38)
        self.leaf, self.filter, self.reward, self.ext = combo(9), combo(9), combo(9), combo(9)
        for pick in (self.leaf, self.filter, self.reward, self.ext):
            pick.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            pick.setFixedWidth(PICK_W)
        self.none_here = QWidget()  # a leaf with no filters: says so, with the one way to fix it
        line = QHBoxLayout(self.none_here)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        words = QLabel(tt("No Filters on This Sprig"))
        words.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        self.add_filter = QPushButton(tt("Add a Filter"))
        self.add_filter.setStyleSheet(theme.button_style(14, "6px 14px"))
        self.add_filter.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_filter.setAutoDefault(False)
        self.add_filter.clicked.connect(self._open_filters)
        line.addWidget(words)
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
        for key, label in community.reward_choices("twitch"):
            self.reward.addItem(tt(label) if not key else str(label), key or "none")
        self.reward.setToolTip(tr("Make rewards in Tools → Chat → Rewards, then pick one here."))
        for key, label in EXTENSION:
            self.ext.addItem(tt(label), key)
        self.chat = Switch()
        self.rows = {name: settings_parts.SetRow(tt(label), widget) for name, label, widget in (
            ("name", "Name", self.name), ("leaf", "Sprig", self.leaf), ("filter", "Filter", either),
            ("seconds", "Turns Off After", seconds), ("reps", "Reps", reps), ("reward", "Twitch Reward", self.reward),
            ("points", "Chat Bot Points", points), ("chat", "Chat Command", self.chat),
            ("ext", "Twitch Extension", self.ext))}
        box = QVBoxLayout(self.edit_page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(settings_parts.ROW_GAP)
        for name in ("name", "leaf", "filter", "seconds", "reps"):
            box.addWidget(self.rows[name])
        how = _next_panel(self.dialog, column, self.frame, "How Viewers Get It")
        self.how_panel = self.dialog.step_panels[self.frame][-1]
        for name in ("reward", "points", "chat", "ext"):
            how.addWidget(self.rows[name])
        self.name.textChanged.connect(lambda text: self._set("name", text.strip()))
        self.leaf.currentIndexChanged.connect(self._leaf_picked)
        self.filter.currentIndexChanged.connect(self._filter_picked)
        self.seconds.valueChanged.connect(lambda n: self._set("amount", n))
        self.reps.valueChanged.connect(lambda n: self._set("amount", n))
        self.points.valueChanged.connect(lambda n: self._set("points", n))
        self.reward.currentIndexChanged.connect(lambda _i: self._set("reward", self.reward.currentData()))
        self.ext.currentIndexChanged.connect(lambda _i: self._set("ext", self.ext.currentData()))
        self.chat.toggled.connect(self._chat_set)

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
            reward = item.get("reward") or "none"
            gone = self.reward.findData("gone")
            if gone >= 0:
                self.reward.removeItem(gone)
            if self.reward.findData(reward) < 0:  # another account's, or not read from Twitch yet
                self.reward.addItem(tt("A Reward Not Listed"), "gone")
                reward = "gone"
            self.reward.setCurrentIndex(self.reward.findData(reward))
            self.ext.setCurrentIndex(max(0, self.ext.findData(item.get("ext").lower() or "off")))
            self.chat.setChecked(item.get("chat").lower() == "chat")
            self._chat_hint()
            if filters:
                self._list_leaves(item)
        finally:
            self._filling = False

    def _list_leaves(self, item: Punishment) -> None:
        self._leaves = leaves(self.dialog.collection)
        self.leaf.clear()
        self.leaf.addItem(tt("Pick a Sprig"), "")
        for leaf, name, _filters in self._leaves:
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
        self.filter.clear()
        leaf = self.leaf.currentData()
        found = next((row[2] for row in self._leaves if row[0] == leaf), [])
        effect = item.get("effect").lower()
        if effect != "filter":  # from before filters could be picked: runs as it did, till one is
            self.filter.addItem(tt(OLD_EFFECTS.get(effect, effect)), OLD + effect)
        elif found:
            self.filter.addItem(tt("Pick a Filter"), "")
        for key, name, _kind in found:
            self.filter.addItem(name, key)
        if effect == "filter" and item.get("filter"):
            self.filter.setCurrentIndex(max(0, self.filter.findData(item.get("filter"))))
        self.filter.setVisible(self.filter.count() > 0 or not leaf)
        self.filter.setEnabled(self.filter.count() > 0)
        self.none_here.setVisible(bool(leaf) and self.filter.count() == 0)
        self.add_filter.setVisible(callable(getattr(self.dialog.parent(), "_open_filters", None)))

    def _leaf_picked(self, _index: int) -> None:
        if self._filling or self.opened is None:
            return
        self._filling = True
        self.opened.put("leaf", self.leaf.currentData() or "")
        self.opened.put("filter", "")
        self.opened.put("kind", "")
        self._list_filters(self.opened)
        self._filling = False
        self._write()
        self._refit()

    def _filter_picked(self, _index: int) -> None:
        if self._filling or self.opened is None:
            return
        key = self.filter.currentData() or ""
        if key.startswith(OLD):
            self.opened.put("effect", key[len(OLD):])
            key = ""
        elif key:
            self.opened.put("effect", "filter")
        row = next((f for leaf in self._leaves if leaf[0] == self.leaf.currentData() for f in leaf[2] if f[0] == key),
                   None)
        self.opened.put("filter", key)
        self.opened.put("kind", row[2] if row else "")
        if row and self.opened.get("name") in ("", NEW[FILTER][0]):
            self.name.setText(row[1])  # a new one takes its filter's name till you give it yours
        self._write()

    def _open_filters(self) -> None:
        """The leaf's own Filters window over this one; what's added there is listed on coming back."""
        leaf = self.leaf.currentData()
        source = next((s for s in self.dialog.collection.sources if s.id == leaf), None)
        if source is None:  # a sprig: one of the places it's in
            source = next((s for s in self.dialog.collection.sources if s.kind == "scene"
                           and getattr(self.dialog.collection.part_of(s), "id", None) == leaf), None)
        if source is None or self.opened is None:
            return
        self.dialog.parent()._open_filters(source.id)
        self._filling = True
        self._list_leaves(self.opened)
        self._filling = False
        self._refit()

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
        leaf = next((name for key, name, _f in self._named if wanted in (key, name)), wanted)
        return leaf, f" · {_whole(item.get('amount'), 10)} s"

    def _deal(self) -> None:
        """The cards, laid out again."""
        self._named = leaves(self.dialog.collection)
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
