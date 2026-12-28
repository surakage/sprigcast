"""Hotkeys page: a key for going live, clips, blooms, sounds, sprig looks and videos, in soft cards."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import pop_look, theme
from sprigcast.app.card import FIELD_STYLE, section_title
from sprigcast.app.hotkeys import SCENE_PREFIX, STATE_PREFIX, heard_everywhere, sections, taken_by, to_pynput
from sprigcast.core.scene import SceneCollection
from sprigcast.core.lang import tr, tt

KEY_W = 160  # every key box the same width, so the column reads straight down
KEY_LEAST = 112  # (Poppy 12-27) a tight row gives the name room from its key box first, down to this


def _key_style() -> str:
    # (user 2026-12-03, V1 pass) a box you can see: the fields' own fill and edge, the keys bold and bright
    return (f"QKeySequenceEdit QLineEdit {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
            f" border-radius: 10px; padding: 6px 12px; min-height: 20px; qproperty-alignment: AlignCenter;"
            f" color: {theme.TEXT_BRIGHT}; font-size: {pop_look.BODY_PX}px; font-weight: 700;"
            f" placeholder-text-color: {theme.LABEL}; }}"
            f"QKeySequenceEdit QLineEdit:focus {{ border-color: {theme.ACCENT}; }}")


def shown_name(action: str, label: str) -> str:
    """A hotkey's words as the page shows them: our own in Title Case ("Mic: Mute / Unmute"), names people gave their
    blooms, sounds and gardens as they wrote them."""
    if action.startswith((SCENE_PREFIX, "garden:", "path:")):
        return label
    name, colon, what = label.rpartition(": ")
    if action.startswith(STATE_PREFIX) and not action.endswith(":"):  # a sprig's own look, by its name
        return label
    return f"{name}{colon}{tt(what)}"


class HotkeyRow(QWidget):
    """One action: its name, the key box, and a small × to clear it."""

    def __init__(self, action: str, label: str, combo: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.action, self.label = action, label
        # (0.8 flat, Petal set13, user OK 12-24) a flat line split from the next by a hairline
        self.setObjectName("hotkeyRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 5, 2, 5)
        row.setSpacing(10)
        from sprigcast.app.live_stage import Elided

        # One line, ending in "…" when it hasn't room (all of it on hover): a word-wrapped label is measured
        # again for its height on every layout, and each step of rows laid the whole page out again (PC
        # 2026-11-18, about 280 ms of the open while live).
        name = self.name = Elided(shown_name(action, label))
        name.setStyleSheet(pop_look.NAME)
        row.addWidget(name, 1)
        self._key_w = KEY_W
        self.edit = QKeySequenceEdit(QKeySequence(combo))
        self.edit.setMaximumSequenceLength(1)
        self.edit.setFixedWidth(KEY_W)  # styled by the page (one style sheet for every row, see HotkeysPage)
        line = self.edit.findChild(QLineEdit)
        if line is not None:
            line.setPlaceholderText(tt("Press keys…"))
            line.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.edit)
        self.clear = theme.make_cross(QPushButton(), 34, styled=False)  # the page's one style sheet styles it
        self.clear.setObjectName("hotkeyClear")
        self.clear.setToolTip(tr("Clear this hotkey"))
        self.clear.clicked.connect(self.edit.clear)
        row.addWidget(self.clear)
        self.edit.keySequenceChanged.connect(self._mark)
        self._mark()

    def _mark(self, *_):
        self.clear.setVisible(not self.edit.keySequence().isEmpty())

    def resizeEvent(self, event) -> None:  # noqa: N802
        """(Names are never cut) a row too narrow for its whole name takes the room from its key box, down to
        KEY_LEAST; every roomy row keeps KEY_W so the column still reads straight down."""
        super().resizeEvent(event)
        m, spacing = self.layout().contentsMargins(), self.layout().spacing()
        need = self.name.fontMetrics().horizontalAdvance(self.name.text()) + 4
        cross = spacing + self.clear.width() if self.clear.isVisibleTo(self) else 0
        room = self.width() - m.left() - m.right() - spacing - cross - need
        key = max(KEY_LEAST, min(KEY_W, room))
        if key != self._key_w:
            self._key_w = key
            self.edit.setFixedWidth(key)
        self._two_lines(room < KEY_LEAST)

    def _two_lines(self, on: bool) -> None:
        """Still short of room at KEY_LEAST: the name wraps onto two lines (a wrapped label only on the rows that
        need it, since measuring wrapped heights on every row slowed the page's open)."""
        wrapped = getattr(self, "_wrapped", None)
        if on == (wrapped is not None and wrapped.isVisibleTo(self)):
            return
        if on and wrapped is None:
            wrapped = self._wrapped = QLabel(self.name.text())
            wrapped.setWordWrap(True)
            wrapped.setStyleSheet(pop_look.NAME)
            wrapped.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            wrapped.setMinimumWidth(30)
            self.layout().insertWidget(0, wrapped, 1)
        self.name.setVisible(not on)
        if wrapped is not None:
            wrapped.setVisible(on)


class HotkeysPage(QWidget):
    """Every hotkey, a card per section. cards_later: the cards are made one per tick (cards_made fires once
    they all are), so the window keeps drawing; made all at once, with a style sheet on each row's key box
    and × button, they held the window 427 ms on the PC (2026-11-18 pop-up sweep, live)."""

    CARD_GAP_MS = 15
    ROWS_PER_STEP = 4

    def __init__(self, collection: SceneCollection, parent: QWidget | None = None, cards_later: bool = False):
        super().__init__(parent)
        self.setStyleSheet(_key_style() + theme.button_style(16, "0", selector="QPushButton#hotkeyClear",
                                                             extra="font-size: 16px;")
                           # (0.8 flat) sections are a title over flat lines, no card
                           + "QFrame#hotkeyCard { background: transparent; border: none; border-radius: 0px; }"
                           + f"QWidget#hotkeyRow {{ background: transparent; border: none;"
                             f" border-bottom: 1px solid {theme.PANE_LINE}; }}"
                           + f"QLabel#hotkeyTitle {{ border-bottom: 1px solid {theme.PANE_LINE}; padding: 4px 0px 8px 0px; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tt("Find an action…"))
        self.search.setClearButtonEnabled(True)
        self.search.setStyleSheet(FIELD_STYLE)
        self.search.setMinimumHeight(36)
        self.search.textChanged.connect(self._filter)
        top.addWidget(self.search, 1)
        self.count = QLabel()
        self.count.setStyleSheet(pop_look.NOTE)
        top.addWidget(self.count)
        layout.addLayout(top)
        # (accurate words: on a Wayland desktop without the system's shortcuts feature they don't reach games)
        intro = pop_look.text("Click a box and press keys. They work in games too." if heard_everywhere() else
                              "Click a box and press keys. They only work in SprigCast here.", pop_look.NOTE)
        if not heard_everywhere():
            intro.setToolTip(tr("On this desktop they work only while SprigCast is the focused window."))
        layout.addWidget(intro)
        self._kind = "all"
        self.nothing = pop_look.text("None of your plugins has a hotkey yet.", pop_look.NOTE)
        layout.addWidget(self.nothing)
        self.nothing.hide()

        from sprigcast.app.settings_window import CardColumns

        self._columns = CardColumns()
        self._columns.MIN_COLUMN = 380
        layout.addWidget(self._columns)
        self.edits: dict[str, QKeySequenceEdit] = {}
        self.rows: list[HotkeyRow] = []
        self.cards: list[tuple[QFrame, list[HotkeyRow]]] = []
        self._layout, self._hotkeys = layout, dict(collection.hotkeys)
        # Made a few rows at a time (ROWS_PER_STEP): a whole card at once was still 60-80 ms on the PC while live.
        found = sections(collection)
        self._waiting = [(title, items[i:i + self.ROWS_PER_STEP], i == 0)
                         for title, items in found
                         for i in range(0, max(1, len(items)), self.ROWS_PER_STEP)]
        layout.addStretch(1)
        self.on_done = None  # called once every card is made
        made = {action for _t, items in found for action, _label in items}
        self._say_count(sum(1 for a, combo in self._hotkeys.items() if combo and a in made))
        if cards_later:
            self._next_card()
        else:
            self.finish()

    def _add_card(self, title: str, items, new: bool = True) -> None:
        """A section's card (new) with its first rows, or more rows for the last card."""
        if new or not self.cards:
            card = QFrame()
            card.setObjectName("hotkeyCard")
            card.setProperty("section", title)
            box = self._box = QVBoxLayout(card)
            box.setContentsMargins(0, 4, 0, 8)
            box.setSpacing(0)
            heading = section_title(tr(title))
            heading.setObjectName("hotkeyTitle")
            box.addWidget(heading)
            self.cards.append((card, []))
            self._columns.add(card)  # (0.8 flat) two columns when there's room
        card, rows = self.cards[-1]
        box = self._box
        for action, label in items:
            row = HotkeyRow(action, label, self._hotkeys.get(action, ""))
            row.edit.keySequenceChanged.connect(self._update_count)
            box.addWidget(row)
            rows.append(row)
            self.rows.append(row)
            self.edits[action] = row.edit
        if self.search.text() or self._kind != "all":
            self._filter(self.search.text())

    def _next_card(self) -> None:
        if not self._waiting:
            return
        self._add_card(*self._waiting.pop(0))
        if self._waiting:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(self.CARD_GAP_MS, self, self._next_card)  # not after the page is gone
        else:
            self._update_count()  # once, not each step (it reads every key box made so far)
            if self.on_done is not None:
                self.on_done()

    def finish(self) -> None:
        """Make every card still waiting, now (before reading or saving the keys)."""
        while self._waiting:
            self._add_card(*self._waiting.pop(0))
        self._update_count()

    # Which cards each kind shows (Settings → Hotkeys: All, Stream, Blooms, Sound, Plugins)
    KINDS = {"stream": ("Going live", "Clips and screenshots", "Stand By", "Gardens and paths", "SprigCast"),
             "blooms": ("Show a bloom", "Sprig looks", "Videos", "Game capture", "Lights"),
             "sound": ("Sound", "Sound files"), "plugins": ("Plugins",)}

    def show_kind(self, kind: str) -> None:
        """Only that kind's cards ("all": every one)."""
        self._kind = kind
        self.finish()
        self._filter(self.search.text())
        none = kind != "all" and not any(card.property("section") in self.KINDS[kind] for card, _rows in self.cards)
        self.nothing.setVisible(none)

    def _filter(self, text: str) -> None:
        words = text.lower().split()
        kinds = self.KINDS.get(self._kind)
        for card, rows in self.cards:
            shown = 0
            for row in rows:
                hit = all(w in row.label.lower() for w in words) and (kinds is None or card.property("section") in kinds)
                row.setVisible(hit)
                shown += hit
            card.setVisible(shown > 0)

    def _update_count(self, *_):
        self._say_count(sum(1 for e in self.edits.values() if not e.keySequence().isEmpty()))

    def _say_count(self, n: int) -> None:
        self.count.setText((tt("No keys set") if n == 0 else (tt("1 key set") if n == 1 else tt("{n} keys set", n=n))))

    def result_hotkeys(self) -> dict[str, str]:
        self.finish()
        out = {}
        for action, edit in self.edits.items():
            combo = edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
            if combo:
                out[action] = combo
        return out

    def problem(self) -> str | None:
        """Why the chosen hotkeys can't be saved, or None when they're fine."""
        seen: dict[str, str] = {}
        for action, combo in self.result_hotkeys().items():
            if to_pynput(combo) is None:
                return f"{combo} can't be used as a hotkey. Add a letter, number or F-key."
            if combo in seen:
                return f"{combo} is used twice."
            why = taken_by(combo)
            if why:
                return f"{combo} can't be a hotkey: {why}."
            seen[combo] = action
        return None
