"""Settings → Hotkeys (Petal pc-08 settings2/hotkeys, user 12-29 "they look good"): a key for going live, clips, blooms,
sounds, plugins and the rest, on cards. Each sound is one line of a table: its four keys side by side."""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.audio_page import KeyBox
from sprigcast.app.hotkeys import (
    MUTE_ALL,
    SCENE_PREFIX,
    SOUND_PREFIX,
    STATE_PREFIX,
    heard_everywhere,
    sections,
    taken_by,
    to_pynput,
)
from sprigcast.app.live_stage import Elided
from sprigcast.app.segmented import Segmented
from sprigcast.app.settings_cards import GAP, LEVEL, PageCards, SetCard, hidden
from sprigcast.app.settings_parts import CardRow
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import SceneCollection

KEY_W = 132  # every key box in a list, so the column reads straight down; a long combo widens its own
LINE = 48
KINDS = (("all", "All"), ("stream", "Stream"), ("blooms", "Blooms"), ("sound", "Sound"), ("plugins", "Plugins"))
CARDS = {  # section (hotkeys.sections) -> its card's icon and name
    "Going live": ("live", "Going Live"), "Clips and screenshots": ("clip", "Clips and Screenshots"),
    "SprigCast": ("sprig", "SprigCast"), "Plugins": ("plugleaf", "Plugins"), "Show a bloom": ("bloom", "Blooms"),
    "Sound": ("speaker", "Sound"), "Sprig looks": ("palette", "Sprig Looks"), "Sound files": ("sound", "Sound Files"),
    "Videos": ("film", "Videos"), "Game capture": ("gamepad", "Game Capture"), "Stand By": ("clock", "Stand By"),
    "Lights": ("light", "Lights"), "Gardens and paths": ("garden", "Gardens and Paths")}
TABLE = (("toggle", "Mute / Unmute"), ("mute", "Mute"), ("unmute", "Unmute"), ("vod", "VOD-Safe"))


def shown_name(action: str, label: str) -> str:
    """A hotkey's words as the page shows them: our own in Title Case ("Mic: Mute / Unmute"), names people gave their
    blooms, sounds and gardens as they wrote them."""
    if action.startswith((SCENE_PREFIX, "garden:", "path:")):
        return label
    name, colon, what = label.rpartition(": ")
    if action.startswith(STATE_PREFIX) and not action.endswith(":"):  # a sprig's own look, by its name
        return label
    return f"{name}{colon}{tt(what)}"


class HotkeyBox(KeyBox):
    """Click it and press the keys: they're kept at once. Backspace, or the × while the mouse is over it, clears it."""

    def __init__(self, sequence, name: str, wide: int = 0):
        self.cross = None
        super().__init__(sequence)
        self.wide = wide
        self.setProperty("snug", True)
        self.setAccessibleName(name)
        cross = QPushButton(self)
        cross.setIcon(icons.icon("close", theme.LABEL, 12))
        cross.setIconSize(QSize(12, 12))
        cross.setFixedSize(22, 22)
        cross.setStyleSheet(theme.bare_icon_style(22))
        cross.setCursor(Qt.CursorShape.PointingHandCursor)
        cross.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cross.setToolTip(tr("Clear this hotkey"))
        cross.clicked.connect(self.clear)
        cross.hide()
        self.cross = cross
        self._show()

    def _show(self) -> None:
        super()._show()
        if self.cross is None:
            return
        self.setPlaceholderText(tr("Press a key") if self.hasFocus() else tt("Press keys"))
        words = re.sub(r"(?<=.)\+(?=.)", " + ", self.text())
        self.setText(words)
        self.setToolTip(words or tr("Click, then press the keys. Backspace clears it."))
        self.cross.setVisible(self.underMouse() and not self._kept.isEmpty())
        if self.wide:
            self.setFixedWidth(max(self.wide, self.fontMetrics().horizontalAdvance(words) + 30))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and not event.modifiers():
            self.clear()
            self.clearFocus()
            event.accept()
            return
        super().keyPressEvent(event)
        if self._waiting is not None:
            self.setKeySequence(self._waiting)
            self.clearFocus()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.cross is not None:
            self.cross.move(self.width() - 26, (self.height() - 22) // 2)

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.cross.setVisible(not self._kept.isEmpty())

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.cross.hide()


class HotkeyRow(CardRow):
    """One action and its key."""

    units = 1.0

    def __init__(self, action: str, label: str, combo: str):
        self.action = action
        name = shown_name(action, label)
        self.words = f"{label} {name}".lower()
        self.edits = {action: HotkeyBox(QKeySequence(combo), name, KEY_W)}
        super().__init__(name, self.edits[action])


class SoundRow(CardRow):
    """One sound: its name, then a key for each thing a hotkey can do to it. combos None: the table's head."""

    def __init__(self, name: str, source_id: str = "", combos: dict | None = None):
        super().__init__(name)
        self.units = 1.0 if combos is not None else 0.75
        self.edits: dict[str, HotkeyBox] = {}
        self.words = " ".join([name, *(what for _k, what in TABLE), *(tt(what) for _k, what in TABLE), "vod-safe on / off"]).lower()
        row = self.layout()
        while row.count():
            row.takeAt(0)
        self.sub.hide()
        row.setSpacing(10)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.label.setMinimumWidth(70)
        row.addWidget(self.label, 11)
        for key, what in TABLE:
            if combos is None:
                cell = QLabel(tt(what))
                cell.setObjectName("cardRowSay")
                cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            else:
                action = f"{SOUND_PREFIX}{source_id}:{key}"
                cell = self.edits[action] = HotkeyBox(QKeySequence(combos.get(action, "")), f"{name}: {tt(what)}")
            cell.setMinimumWidth(76)
            cell.setSizePolicy(QSizePolicy.Policy.Ignored, cell.sizePolicy().verticalPolicy())
            row.addWidget(cell, 10)


class HotkeysPage(QWidget):
    """Every hotkey. cards_later: its lines are made a few per tick (on_done once they all are), so the window keeps
    drawing: made in one go they held it 427 ms on the PC (2026-11-18, live)."""

    GAP_MS = 15
    ROWS_PER_STEP = 4
    # Which sections each kind shows
    KINDS = {"stream": ("Going live", "Clips and screenshots", "Stand By", "Gardens and paths", "SprigCast"),
             "blooms": ("Show a bloom", "Sprig looks", "Videos", "Game capture", "Lights"),
             "sound": ("Sound", "Sound files"), "plugins": ("Plugins",)}

    def __init__(self, collection: SceneCollection, parent: QWidget | None = None, cards_later: bool = False):
        super().__init__(parent)
        self._hotkeys = dict(collection.hotkeys)
        self._kind = "all"
        self.on_done = None
        self.edits: dict[str, HotkeyBox] = {}
        self.rows: list[CardRow] = []
        self.cards: dict[str, SetCard] = {}  # section -> its card, in the order made
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(GAP)
        top = QHBoxLayout()
        top.setSpacing(14)
        self.kinds = Segmented(list(KINDS), "all")
        self.kinds.setAccessibleName(tr("Show"))
        self.kinds.picked.connect(self.show_kind)
        top.addWidget(self.kinds)
        self.count = Elided()  # (it gives way first on a narrow window)
        self.count.setObjectName("cardRowSay")
        top.addWidget(self.count, 1)
        self.search = QLineEdit()
        self.search.setObjectName("settingsSearch")
        self.search.setPlaceholderText(tt("Find an action"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", theme.TEXT, 16), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setMinimumWidth(110)
        self.search.setMaximumWidth(280)
        self.search.setProperty("snug", True)
        self.search.textChanged.connect(self._filter)
        top.addWidget(self.search, 2)
        col.addLayout(top)
        if not heard_everywhere():  # (a Wayland desktop without the system's shortcuts feature)
            only = QLabel(tr("On this desktop they work only while SprigCast is the focused window."))
            only.setStyleSheet(f"color: {theme.WARN}; font-weight: 700; background: transparent;")
            only.setWordWrap(True)
            col.addWidget(only)
        self.nothing = QLabel(tr("None of your plugins has a hotkey yet."))
        self.nothing.setObjectName("cardRowSay")
        self.nothing.hide()
        col.addWidget(self.nothing)
        self.top, self.more = PageCards([], [], [], most=LINE), PageCards([], [], [], most=LINE)
        self.wide = QWidget()  # the sounds' table over two columns, the blooms in the third
        self.across = QHBoxLayout(self.wide)
        self.across.setContentsMargins(0, 0, 0, 0)
        self.across.setSpacing(GAP)
        for part in (self.top, self.wide, self.more):
            part.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            col.addWidget(part)
        col.addStretch(1)
        self._three: bool | None = None

        found = self._sections(collection)
        self._waiting = [(section, items[i:i + self.ROWS_PER_STEP]) for section, items in found
                         for i in range(0, len(items), self.ROWS_PER_STEP)]
        here = {action for _s, items in found for item in items for action in self._actions(item)}
        self._say_count(sum(1 for action, combo in self._hotkeys.items() if combo and action in here))
        if cards_later:
            self._step()
        else:
            self.finish()

    # Making it -------------------------------------------------------------------------

    @staticmethod
    def _sections(collection: SceneCollection) -> list[tuple[str, list[tuple]]]:
        """What hotkeys.sections lists, a sound's four actions as one item (its id, its name, None), and Mute
        Everything on SprigCast's card."""
        found, everything = [], []
        for section, items in sections(collection):
            if section != "Sound":
                found.append((section, [(action, label, "") for action, label in items]))
                continue
            sounds = []
            for action, label in items:
                if action == MUTE_ALL:
                    everything.append((action, label, ""))
                elif action.endswith(":toggle"):
                    source_id = action[len(SOUND_PREFIX):-len(":toggle")]
                    sounds.append((source_id, collection.source(source_id).name, None))
            if sounds:
                found.append((section, sounds))
        for i, (section, items) in enumerate(found):
            if section == "SprigCast":
                found[i] = (section, items + everything)
        order = list(CARDS)
        return sorted(found, key=lambda part: order.index(part[0]) if part[0] in order else len(order))

    @staticmethod
    def _actions(item: tuple) -> list[str]:
        key, _name, table = item
        return [key] if table is not None else [f"{SOUND_PREFIX}{key}:{what}" for what, _w in TABLE]

    def _add(self, section: str, items: list[tuple]) -> None:
        card = self.cards.get(section)
        new = card is None
        if new:
            icon, name = CARDS.get(section, ("keyboard", section))
            card = self.cards[section] = SetCard(icon, name, tr("Jump straight to one") if section == "Show a bloom" else "")
            card.setProperty("section", section)
            if section == "Sound":
                card.add(SoundRow(""))
        for key, name, table in items:
            row = SoundRow(name, key, self._hotkeys) if table is None else HotkeyRow(key, name, self._hotkeys.get(key, ""))
            for action, edit in row.edits.items():
                edit.keySequenceChanged.connect(self._update_count)
                self.edits[action] = edit
            self.rows.append(row)
            card.add(row)
        if new:
            self._place()
        else:
            self._level()
        if self.search.text() or self._kind != "all":
            self._filter()

    def _step(self) -> None:
        if not self._waiting:
            return
        self._add(*self._waiting.pop(0))
        if self._waiting:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(self.GAP_MS, self, self._step)
        elif self.on_done is not None:
            self.on_done()

    def finish(self) -> None:
        """Make every line still waiting, now (before reading or saving the keys)."""
        while self._waiting:
            self._add(*self._waiting.pop(0))

    # Laying out ------------------------------------------------------------------------

    def _place(self) -> None:
        """Three columns with the sounds' table over two of them; on a smaller window the table takes the width and
        the blooms join the other cards."""
        got = self.cards.get
        three = self._three is not False
        sound, blooms = got("Sound"), got("Show a bloom")

        def cards(*names: str) -> list[SetCard]:
            return [self.cards[n] for n in names if n in self.cards]

        while self.across.count():
            self.across.takeAt(0)
        beside = three and sound is not None and blooms is not None
        if beside:
            self.top.arrange(cards("Going live"), cards("Clips and screenshots"), cards("SprigCast", "Plugins"))
        elif three:
            self.top.arrange(cards("Going live"), cards("Clips and screenshots", "Show a bloom"),
                             cards("SprigCast", "Plugins"))
        else:
            self.top.arrange(cards("Going live", "Show a bloom"), cards("Clips and screenshots", "SprigCast", "Plugins"))
        if sound is not None:
            self.across.addWidget(sound, 2)
        if beside:
            self.across.addWidget(blooms, 1)
        rest: list[list[SetCard]] = [[] for _ in range(3 if three else 2)]
        for section, card in self.cards.items():
            if section not in list(CARDS)[:6]:
                min(rest, key=lambda column: sum(c.lines() + 2 for c in column)).append(card)
        self.more.arrange(*rest)
        self.more.setVisible(any(rest))
        self.wide.setVisible(sound is not None)
        self._level()

    def _level(self) -> None:
        """The table and the blooms beside it end on one line when they nearly do anyway."""
        cards = [self.across.itemAt(i).widget() for i in range(self.across.count())]
        shown = [c for c in cards if c is not None and not hidden(c)]
        for card in shown:
            card.set_line(LINE)
        lines = [c.lines() for c in shown]
        near = len(shown) < 2 or (max(lines) - min(lines)) * LINE <= LEVEL * max(1.0, min(lines))
        for card in shown:
            self.across.setAlignment(card, Qt.AlignmentFlag(0) if near else Qt.AlignmentFlag.AlignTop)
        if len(cards) == 2:
            cards[1].setFixedWidth(max(1, (self.width() - 2 * GAP) // 3))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() == event.oldSize().width():
            return
        three = event.size().width() >= 3 * PageCards.LEAST + 2 * GAP
        if three != self._three:
            self._three = three
            blooms = self.cards.get("Show a bloom")
            if blooms is not None and not three:
                blooms.setMinimumWidth(0)
                blooms.setMaximumWidth(16777215)
            self._place()
        else:
            self._level()

    # Finding ---------------------------------------------------------------------------

    def show_kind(self, kind: str) -> None:
        """Only that kind's cards ("all": every one)."""
        self._kind = kind
        self.kinds.set_value(kind)
        self.finish()
        self._filter()

    def _filter(self, *_args) -> None:
        words = self.search.text().lower().split()
        kinds = self.KINDS.get(self._kind)
        shown = 0
        for section, card in self.cards.items():
            here = 0
            for row in card.rows:
                if not getattr(row, "edits", None):
                    continue  # (the table's head)
                asked = kinds is None or section in kinds or (self._kind == "sound" and getattr(row, "action", "") == MUTE_ALL)
                hit = asked and all(w in row.words for w in words)
                row.setVisible(hit)
                here += hit
            card.setVisible(here > 0)
            shown += here
        self.nothing.setText(tr("None of your plugins has a hotkey yet.") if self._kind == "plugins" and not words else
                             tr("Nothing found. Try another word."))
        self.nothing.setVisible(not shown)
        self._level()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._level()

    def _update_count(self, *_args) -> None:
        self._say_count(sum(1 for e in self.edits.values() if not e.keySequence().isEmpty()))

    def _say_count(self, n: int) -> None:
        self.count.setText(tt("No keys set") if n == 0 else tt("1 key set") if n == 1 else tt("{n} keys set", n=n))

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
