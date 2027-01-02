"""Settings → Hotkeys (Petal pc-08 settings2/hotkeys, user 12-29 "they look good"): a key for going live, clips, blooms,
sounds, plugins and the rest, on cards. Each sound is one line of a table: its four keys side by side. The effects are
one card with only those that have a key, and each plugin has a card of its own (HOTKEYS2-SPEC, "Looks way better")."""

from __future__ import annotations

import logging
import re
import sys
import time

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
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

from sprigcast.app import a11y
from sprigcast.app import effect_keys, icons, theme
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
from sprigcast.app.menu_look import line_icon
from sprigcast.app.segmented import Segmented
from sprigcast.app.settings_cards import GAP, PageCards, SetCard
from sprigcast.app.settings_parts import CardRow
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import SceneCollection

SEARCH_PAUSE_MS = 220  # the pause in typing a Hotkeys search waits for
KEY_W = 132  # every key box in a list, so the column reads straight down; a long combo widens its own
LINE = 48
KINDS = (("all", "All"), ("stream", "Stream"), ("blooms", "Blooms"), ("sound", "Sound"), ("plugins", "Plugins"))
CARDS = {  # section (hotkeys.sections) -> its card's icon and name
    "Going live": ("live", "Going Live"), "Clips and screenshots": ("clip", "Clips and Screenshots"),
    "SprigCast": ("sprig", "SprigCast"), "Show a bloom": ("bloom", "Blooms"), "Sound": ("speaker", "Sound"),
    "Effects": ("star", "Effects"), "Sprig looks": ("palette", "Sprig Looks"), "Sound files": ("sound", "Sound Files"),
    "Videos": ("film", "Videos"), "Game capture": ("gamepad", "Game Capture"), "Stand By": ("clock", "Stand By"),
    "Lights": ("light", "Lights"), "Gardens and paths": ("garden", "Gardens and Paths")}
PLUGIN = "plugin "  # a plugin's own card: "plugin death_count"
FOUND_MOST = 40  # effects without a key a search shows at once: more words find the rest
TABLE = (("toggle", "Mute / Unmute"), ("mute", "Mute"), ("unmute", "Unmute"), ("vod", "VOD-Safe"))

log = logging.getLogger(__name__)


def shown_name(action: str, label: str) -> str:
    """A hotkey's words as the page shows them: our own in Title Case ("Mic: Mute / Unmute"), names people gave their
    blooms, sounds and gardens as they wrote them."""
    if action.startswith((SCENE_PREFIX, "garden:", "path:")):
        return label
    name, colon, what = label.rpartition(": ")
    if action.startswith(STATE_PREFIX) and not action.endswith(":"):  # a sprig's own look, by its name
        return label
    return f"{name}{colon}{tt(what)}"


def plugin_look(plugin_id: str) -> tuple[str, str]:
    """A plugin's line icon and name, as the Plugins window shows them."""
    if plugin_id == "sprouts":
        return "sprig", "Sprouts"
    from sprigcast.app.build_stage import line_name
    from sprigcast.app.plugin_store_page import KIND_OF_ID, OWN_ICONS

    head = {}
    for module in (f"sprigcast_plugin_{plugin_id}", f"sprigcast.store.{plugin_id}"):
        head = head or getattr(sys.modules.get(module), "PLUGIN", None) or {}
    icon = OWN_ICONS[plugin_id][0] if plugin_id in OWN_ICONS else line_name(KIND_OF_ID.get(plugin_id, plugin_id))
    return icon, str(head.get("name") or plugin_id.replace("_", " ").title())


def plugin_line(action: str, label: str, plugin: str) -> str:
    """A plugin's action on its own card: its name is the card's head, so it goes from the line."""
    if action.startswith("plugin:replay:"):  # ("Instant Replay", or "Instant Replay: Cam" when there are several)
        return ": ".join([tt("Play"), *label.split(": ", 1)[1:]])
    name, colon, what = label.partition(": ")
    if not colon or not plugin.lower().startswith(name.lower()):
        return label if action.startswith("plugin:sprout:") else shown_name(action, label)
    return what if action.startswith("plugin:alerts:play:") else tt(what)  # (an alert's name is the user's own)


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
        if self.wide:  # (room for the × on both sides, so a long combo stays whole and centred: Dew, build 15)
            self.setFixedWidth(max(self.wide, self.fontMetrics().horizontalAdvance(words) + 30 + 44))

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

    def __init__(self, action: str, label: str, combo: str, plugin: str = ""):
        self.action = action
        name = plugin_line(action, label, plugin) if plugin else shown_name(action, label)
        self.words = f"{label} {name} {plugin} {tt(plugin)}".lower()
        self.edits = {action: HotkeyBox(QKeySequence(combo), name, KEY_W)}
        super().__init__(name, self.edits[action])


class EffectRow(CardRow):
    """An effect with a key: its sprig, the effect and where, the key, and a trash. kept: it's on the list (it has a
    key, or had one when the page opened); one that isn't shows only while a search finds it."""

    def __init__(self, effect: effect_keys.Effect, combo: str):
        from sprigcast.app.build_stage import line_name

        self.effect, self.action, self.words = effect, effect.action, effect.words
        self.kept = bool(combo)
        self.edits = {effect.action: HotkeyBox(QKeySequence(combo), f"{effect.name}, {effect.line}", KEY_W)}
        mark = QLabel()
        mark.setFixedSize(18, 18)
        mark.setPixmap(line_icon(line_name(effect.kind), 18, theme.LABEL).pixmap(QSize(18, 18)))
        super().__init__(effect.name, self.edits[effect.action], lead=mark)
        self.units = 1.15
        self.sub.setWordWrap(False)  # one line, cut with … when narrow: wrapped, it ran into the row below (Dew, b15)
        self.sub.setMinimumWidth(1)
        # its own width never pushes the key box (Dew, build 16: it still ran into it): cut to the room it is given,
        # whenever that changes
        self.sub.setSizePolicy(QSizePolicy.Policy.Ignored, self.sub.sizePolicy().verticalPolicy())
        self.sub.installEventFilter(self)
        # (Dew, build 17 trial 2: "Sound check (label)" wrapped onto two lines beside its key) the sprig's name is
        # one line too, cut with … to its room, whole in its tooltip
        self._name_full = effect.name
        self.label.setWordWrap(False)
        self.label.setMinimumWidth(1)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, self.label.sizePolicy().verticalPolicy())
        self.label.setToolTip(effect.name)
        self.label.installEventFilter(self)
        self.set_sub(effect.line)
        self.sub.setToolTip(effect.line)
        trash = self.trash = QPushButton()
        trash.setIcon(line_icon("trash", 16, theme.MUTED))
        trash.setIconSize(QSize(16, 16))
        trash.setFixedSize(28, 28)
        trash.setStyleSheet(theme.bare_icon_style(28))
        trash.setCursor(Qt.CursorShape.PointingHandCursor)
        trash.setAutoDefault(False)
        trash.setToolTip(tr("Remove {name}", name=f"{effect.name}: {effect.line}"))
        trash.setAccessibleName(trash.toolTip())
        self.layout().addWidget(trash)  # (in its row first: shown before, it was a window of its own, build 15)
        trash.setVisible(self.kept)

    def set_sub(self, words: str, need: bool = False) -> None:
        self._sub_full = words
        super().set_sub(words, need)
        self._fit_sub()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_sub()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched in (self.sub, self.label) and event.type() == QEvent.Type.Resize:
            self._fit_sub()
        return False

    def _fit_sub(self) -> None:
        for line, full in ((self.sub, getattr(self, "_sub_full", "")), (self.label, getattr(self, "_name_full", ""))):
            if full and line.width() > 1:
                fitted = line.fontMetrics().elidedText(full, Qt.TextElideMode.ElideRight, line.width())
                if fitted != line.text():
                    line.setText(fitted)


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
             "blooms": ("Show a bloom", "Effects", "Videos", "Sprig looks", "Game capture", "Lights"),
             "sound": ("Sound", "Sound files"), "plugins": ()}  # (plugins: every plugin's own card)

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
        a11y.name_field(self.search)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.search.setMinimumWidth(110)
        self.search.setMaximumWidth(280)
        self.search.setProperty("snug", True)
        # (Dew, build 17 trial 3: each letter searched at once, "S" 257 ms then "Fr" 156 ms) on screen, the search waits
        # for a short pause in typing; one typed while the page isn't shown still filters at once
        self._typed = QTimer(self, singleShot=True, interval=SEARCH_PAUSE_MS)
        self._typed.timeout.connect(self._filter)
        self.search.textChanged.connect(lambda _t: self._typed.start() if self.isVisible() else self._filter())
        # (Dew, build 17 PC) Enter runs the waiting search at once and stays here: with no handler it went to
        # Settings' Save and closed the window
        self.search.returnPressed.connect(self._search_now)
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
        # the sounds' table under the first two columns' cards; the third column (side) runs on past it
        self.top, self.more, self.side = (PageCards([], [], [], most=LINE, even=True) for _ in range(3))
        self.below = PageCards([], [], [], most=LINE, even=True)  # the plugins; all of the Blooms and Plugins tabs, and a search
        self.wide = QWidget()
        self.across = QHBoxLayout(self.wide)
        self.across.setContentsMargins(0, 0, 0, 0)
        both, left = QHBoxLayout(), QVBoxLayout()
        both.setSpacing(GAP)
        left.setSpacing(GAP)
        for part in (self.top, self.wide, self.more):
            part.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            left.addWidget(part)
        left.addStretch(1)
        both.addLayout(left, 1)
        self.side.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.side.hide()
        both.addWidget(self.side, 0, Qt.AlignmentFlag.AlignTop)
        col.addLayout(both)
        self.below.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.below.hide()
        col.addWidget(self.below)
        col.addStretch(1)
        self._three: bool | None = None
        self._shown: set[str] = set()  # the sections with something to show
        self._beside = False  # the third column stands beside the sounds' table

        self.effects: dict[str, effect_keys.Effect] = {}
        self.plugins: dict[str, tuple[str, str]] = {}  # a plugin's section -> its icon and name
        found = self._sections(collection)
        self._waiting = [(section, items[i:i + self.ROWS_PER_STEP]) for section, items in found
                         for i in range(0, max(1, len(items)), self.ROWS_PER_STEP)]
        here = {action for _s, items in found for item in items for action in self._actions(item)} | set(self.effects)
        self._say_count(sum(1 for action, combo in self._hotkeys.items() if combo and action in here))
        if cards_later:
            self._step()
        else:
            self.finish()

    # Making it -------------------------------------------------------------------------

    def _sections(self, collection: SceneCollection) -> list[tuple[str, list[tuple]]]:
        """What hotkeys.sections lists, a sound's four actions as one item (its id, its name, None), Mute Everything on
        SprigCast's card, the effects that have a key on one card, and each plugin's on its own."""
        found, everything = [], []
        owners: dict[str, str] = {}
        for section, items in sections(collection, owners):
            if section == "Plugins":
                effects, others = effect_keys.read(collection, items)
                self.effects = {effect.action: effect for effect in effects}
                if effects:
                    found.append(("Effects", [(e.action, e.name, "") for e in effects if self._hotkeys.get(e.action)]))
                cards: dict[str, list[tuple]] = {}
                for action, label in others:
                    cards.setdefault(PLUGIN + owners.get(action, ""), []).append((action, label, ""))
                self.plugins = {name: plugin_look(name.removeprefix(PLUGIN)) for name in cards}
                found += sorted(cards.items(), key=lambda card: tt(self.plugins[card[0]][1]).lower())
            elif section != "Sound":
                if section == "Show a bloom" and collection.canvases:  # (the main canvas goes without saying)
                    items = [(action, label.removesuffix(f" ({collection.canvases[0].id})")) for action, label in items]
                found.append((section, [(action, label, "") for action, label in items]))
            else:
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
            icon, name = self.plugins.get(section) or CARDS.get(section, ("keyboard", section))
            card = self.cards[section] = SetCard(icon, name, tr("Jump straight to one") if section == "Show a bloom" else "",
                                                 self._add_button() if section == "Effects" else None)
            card.setProperty("section", section)
            if section == "Sound":
                card.add(SoundRow(""))
        for key, name, table in items:
            if section == "Effects":
                self._add_effect(self.effects[key])
                continue
            row = SoundRow(name, key, self._hotkeys) if table is None else HotkeyRow(
                key, name, self._hotkeys.get(key, ""), self.plugins.get(section, ("", ""))[1])
            self._keep(row)
            card.add(row)
        if section == "Effects":
            self._say_effects()
        if new:
            self._place()
        else:
            self._level()
        if not self._waiting and (self.search.text() or self._kind != "all"):
            self._filter()

    def _keep(self, row: CardRow) -> None:
        for action, edit in row.edits.items():
            edit.keySequenceChanged.connect(self._update_count)
            self.edits[action] = edit
        self.rows.append(row)

    # The effects -----------------------------------------------------------------------

    def _add_button(self) -> QPushButton:
        add = self.add_button = QPushButton(tt("Add"))
        add.setAccessibleName(tt("Add an Effect Key"))
        add.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
        add.setIcon(icons.icon("plus", theme.PICK_TEXT if theme.mode_in_use == "light" else "#0c2b1a", 14))
        add.setIconSize(QSize(14, 14))
        add.setAutoDefault(False)
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self.add_effect)
        return add

    def _add_effect(self, effect: effect_keys.Effect, combo: str | None = None) -> EffectRow:
        row = EffectRow(effect, self._hotkeys.get(effect.action, "") if combo is None else combo)
        self._keep(row)
        row.edits[effect.action].keySequenceChanged.connect(lambda key, row=row: self._effect_key(row, key))
        row.trash.clicked.connect(lambda: self._drop_effect(row))
        self.cards["Effects"].add(row)
        return row

    def _line_up(self) -> None:
        """A line without a trash keeps its room while another shows one, so the keys stay in one column."""
        shown = [r for r in self.cards["Effects"].rows if not r.isHidden()]
        some = any(r.kept for r in shown)
        for row in shown:
            policy = row.trash.sizePolicy()
            if policy.retainSizeWhenHidden() != some:
                policy.setRetainSizeWhenHidden(some)
                row.trash.setSizePolicy(policy)

    def _effect_row(self, action: str) -> EffectRow | None:
        return next((r for r in self.cards["Effects"].rows if r.action == action), None)

    def _effect_key(self, row: EffectRow, key) -> None:
        row.kept = row.kept or not key.isEmpty()  # (one a search found stays once it has a key)
        row.trash.setVisible(row.kept)
        self._say_effects()

    def _drop_effect(self, row: EffectRow) -> None:
        row.edits[row.action].clear()
        row.kept = False
        row.trash.hide()
        self._filter()

    def _say_effects(self) -> None:
        self.cards["Effects"].head_only(not any(r.kept for r in self.cards["Effects"].rows) and not self.search.text())
        n = sum(1 for r in self.cards["Effects"].rows if not r.edits[r.action].keySequence().isEmpty())
        self.cards["Effects"].set_say(tt("No Keys Yet") if n == 0 else tt("1 key") if n == 1 else tt("{n} keys", n=n))
        self._line_up()

    def add_effect(self) -> None:
        """Add in the Effects card's head: a pop-up picks the sprig, where, the effect and its key."""
        from sprigcast.app.add_effect_key import AddEffectKey
        from sprigcast.app.modal import modal

        self.finish()
        dialog = AddEffectKey(list(self.effects.values()), {a: e.keySequence() for a, e in self.edits.items()
                                                            if not e.keySequence().isEmpty()}, self.window())
        if modal(dialog):
            self.set_effect(*dialog.answer())

    def set_effect(self, effect: effect_keys.Effect, key: QKeySequence) -> None:
        row = self._effect_row(effect.action) or self._add_effect(effect)
        row.edits[effect.action].setKeySequence(key)
        self._filter()
        self._level()

    def saved(self) -> None:
        """The keys were saved: an effect whose key was cleared goes from the list."""
        if "Effects" in self.cards:
            for row in self.cards["Effects"].rows:
                row.kept = not row.edits[row.action].keySequence().isEmpty()
                row.trash.setVisible(row.kept)
            self._filter()

    def _find_effects(self, words: list[str]) -> None:
        """A line for each effect a search finds that has none yet."""
        if "Effects" not in self.cards or not words:
            return
        made = {r.action for r in self.cards["Effects"].rows}
        found = [e for e in self.effects.values() if all(w in e.words for w in words)][:FOUND_MOST]
        for effect in found:
            if effect.action not in made:
                self._add_effect(effect, "")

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

    def _as_list(self) -> bool:
        """The Blooms and Plugins tabs, and a search: just the cards that show, side by side."""
        return self._kind in ("blooms", "plugins") or bool(self.search.text().strip())

    def _place_list(self) -> None:
        order = [*self.KINDS.get(self._kind, ()), *self.cards]
        shown = sorted(self._shown, key=order.index)
        columns: list[list[SetCard]] = [[], [], []]
        for section in shown:
            if section != "Sound":
                min(columns, key=lambda of: sum(c.lines() + 2 for c in of)).append(self.cards[section])
        for part in (self.top, self.side, self.more):
            part.arrange([], [], [])
            part.hide()
        self._beside = False
        self.below.arrange(*columns)
        self.below.setVisible(any(columns))
        self.wide.setVisible("Sound" in shown)
        self._level()

    def _place(self) -> None:
        """Three columns with the sounds' table under the first two; on a smaller window the table takes the width and
        the blooms join the other cards. The rest go where there's room."""
        if self._as_list():
            self._place_list()
            return
        three = self._three is not False
        sound = self.cards.get("Sound")

        def cards(*names: str) -> list[SetCard]:
            return [self.cards[n] for n in names if n in self.cards]

        def tall(of: list[SetCard]) -> float:
            return sum(c.lines() + 2 for c in of)  # (a head and the gap are about two lines)

        if sound is not None and self.across.count() == 0:
            self.across.addWidget(sound, 1)
        rest = [card for section, card in self.cards.items() if section not in list(CARDS)[:5] and section not in self.plugins]
        beside = three and sound is not None
        self._beside = beside
        if beside:
            top, side = [cards("Going live"), cards("Clips and screenshots")], cards("SprigCast", "Show a bloom")
            under: list[list[SetCard]] = [[], []]
            over = max(tall(c) for c in top) + tall([sound])
            for card in rest:
                least = min(under, key=tall)
                (side if tall(side) <= over + tall(least) else least).append(card)
        else:
            top = ([cards("Going live"), cards("Clips and screenshots", "Show a bloom"), cards("SprigCast")]
                   if three else [cards("Going live", "Show a bloom"), cards("Clips and screenshots", "SprigCast")])
            side, under = [], [[] for _ in range(3 if three else 2)]
            for card in rest:
                min(under, key=tall).append(card)
        plugins: list[list[SetCard]] = [[], [], []]
        for card in cards(*self.plugins):
            min(plugins, key=tall).append(card)
        self.below.arrange(*plugins)
        self.below.setVisible(any(plugins))
        self.top.show()
        self.top.arrange(*top)
        self.side.arrange(side)
        self.more.arrange(*under)
        self.side.setVisible(bool(side))
        self.more.setVisible(any(under))
        self.wide.setVisible(sound is not None)
        self._level()

    def _level(self) -> None:
        sound = self.cards.get("Sound")
        if sound is not None:
            sound.set_line(LINE)
        if self._beside:
            self.side.setFixedWidth(max(1, (self.width() - 2 * GAP) // 3))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if event.size().width() == event.oldSize().width():
            return
        three = event.size().width() >= 3 * PageCards.LEAST + 2 * GAP
        if three != self._three:
            self._three = three
            self._place()
        else:
            self._level()

    # Finding ---------------------------------------------------------------------------

    def find(self, words: str) -> None:
        """Only the rows for these words (a bloom's Set a Key…: its own row, not the top of the whole list)."""
        log.info("hotkeys: opened on %r", words)
        self.search.setText(words)
        self._search_now()

    def show_kind(self, kind: str) -> None:
        """Only that kind's cards ("all": every one)."""
        self._kind = kind
        self.kinds.set_value(kind)
        self.finish()
        self._filter()

    def _search_now(self) -> None:
        if self._typed.isActive():
            self._typed.stop()
            self._filter()

    def _filter(self, *_args) -> None:
        from contextlib import ExitStack

        began = time.perf_counter()
        was_list = getattr(self, "_listed", False)  # (the search's words are already the new ones here)
        with ExitStack() as held:  # (each part laid out once at the end)
            for part in (self.top, self.side, self.more, self.below):
                held.enter_context(part.held())
            self._filter_now()
        took = 1000 * (time.perf_counter() - began)
        now_list, self._listed = self._as_list(), self._as_list()
        if took >= 100:  # (Dew, build 17 trial 2: "Sound check" held 392 ms, moving the cards into the one list)
            log.info("hotkeys: the search %r took %.0f ms (%s, %d cards shown, %d rows)", self.search.text(), took,
                     "cards moved into the one list" if now_list and not was_list else "cards moved back"
                     if was_list and not now_list else "the same layout",
                     len(self._shown), sum(len(c.rows) for c in self.cards.values()))

    def _filter_now(self) -> None:
        words = self.search.text().lower().split()
        kinds = self.KINDS.get(self._kind)
        if words and self._waiting:
            self.finish()
            return  # (that filtered it)
        if self._kind in ("all", "blooms"):
            self._find_effects(words)
        self._shown = set()
        for section, card in self.cards.items():
            here = 0
            mine = kinds is None or section in kinds or (self._kind == "plugins" and section in self.plugins)
            for row in card.rows:
                if not getattr(row, "edits", None):
                    continue  # (the table's head)
                asked = mine or (self._kind == "sound" and getattr(row, "action", "") == MUTE_ALL)
                hit = asked and all(w in row.words for w in words) and (bool(words) or getattr(row, "kept", True))
                if row.isHidden() == hit:  # (Dew, build 17 trial 2: "Sound check" held 392 ms; a row shown or hidden
                    row.setVisible(hit)    # sends Show or Hide to every part of it, so only the ones that change)
                here += hit
            if here or (mine and section == "Effects" and not words):  # (with no keys yet its Add is there)
                self._shown.add(section)
        if "Effects" in self.cards:
            self._say_effects()
        self._place()
        for section, card in self.cards.items():
            if card.isHidden() == (section in self._shown):
                card.setVisible(section in self._shown)
        if not self._as_list():  # (an empty part's gap pushed the sounds' table under the card beside it)
            shown = [self.cards[section] for section in self._shown]
            for part in (self.top, self.side, self.more, self.below):
                part.setVisible(any(card in shown for card in part.cards()))
            self.wide.setVisible("Sound" in self._shown)
        self.nothing.setText(tr("None of your plugins has a hotkey yet.") if self._kind == "plugins" and not words else
                             tr("Nothing found. Try another word."))
        self.nothing.setVisible(not self._shown)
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
