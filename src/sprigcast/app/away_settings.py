"""Away Mode's settings (Petal pc-08/link C3, user OK 2027-01-01): what Away changes, set once on the PC.

The plugin pop-up's layout: steps on the left, cards in the middle, the preview on the right. It isn't a plugin,
so it has no On switch and no bin: Cancel and Save. The steps:

    Camera and Mic      the cameras to hide and the mics to mute (every webcam and the main mic to start)
    Bloom               Show Another Bloom (off to start) and which one
    Timer and Plugins   pause Break & End Guard (on to start); the chat plugins keep running, always
    Shortcuts           the Away / Back hotkey, and Stream Deck's Add Key while a Deck is paired

The lists hold only what's in this garden. The preview's Now and Away never touch the real stream.
Saved through sprigcast/away_mode.set_settings; the log says what changed, never names."""

from __future__ import annotations

import logging

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QScrollArea, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

STEPS = ("Camera and Mic", "Bloom", "Timer and Plugins", "Shortcuts")
CAMERA_KINDS = ("camera", "capture_card")
MIC_KINDS = ("audio_input",)
WIDE = 980
MIDDLE_HIGH = 330  # every step's middle the same height: long lists scroll inside it
PREVIEW_W, PREVIEW_H = 160, 90


def cameras_in(collection) -> list:
    """The garden's cameras: webcams, capture cards and phone cameras."""
    from sprigcast.app.phone_camera import is_phone, phone_kind

    return [s for s in collection.sources if s.kind in CAMERA_KINDS
            or (is_phone(s) and phone_kind(s.settings) != "screen")]


def mics_in(collection) -> list:
    return [s for s in collection.sources if s.kind in MIC_KINDS]


def chat_plugins_in(collection) -> list:
    """The plugins in this garden, by name (Away never stops one)."""
    from sprigcast.plugin_store import plugin_kinds

    kinds = plugin_kinds()
    seen, out = set(), []
    for source in collection.sources:
        if source.kind in kinds and source.kind not in seen and source.kind != "break_guard":
            seen.add(source.kind)
            out.append(source)
    return out


def blooms_in(collection) -> list[str]:
    return [s.name for s in collection.scenes if s.kind == "show"]


def deck_paired(window) -> bool:
    pairing = getattr(getattr(window, "control", None), "pairing", None)
    return any("deck" in str(getattr(d, "name", "")).lower() for d in getattr(pairing, "devices", None) or ())


class _Preview(QWidget):
    """A small canvas: Now, or Away (cameras hidden, a muted mark, or the bloom Away shows). Drawn, never the real
    stream."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(PREVIEW_W + 24, PREVIEW_H + 24)
        self.away, self.hides, self.mutes, self.bloom = True, True, True, ""

    def show_state(self, away: bool, hides: bool, mutes: bool, bloom: str) -> None:
        self.away, self.hides, self.mutes, self.bloom = away, hides, mutes, bloom
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        from sprigcast.app.menu_look import line_icon

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(theme.SECTION_EDGE), 1))
        p.setBrush(QColor(theme.BG))
        p.drawRoundedRect(outer, 12, 12)
        box = QRectF(12, 12, PREVIEW_W, PREVIEW_H)
        p.setPen(Qt.PenStyle.NoPen)
        if self.away and self.bloom:
            p.setBrush(QColor("#4b2a7a"))
            p.drawRoundedRect(box, 6, 6)
            p.setPen(QColor("#ffffff"))
            font = p.font()
            font.setPixelSize(12)
            font.setBold(True)
            p.setFont(font)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.bloom)
        else:
            p.setBrush(QColor("#27496b"))
            p.drawRoundedRect(box, 6, 6)
            chat = QRectF(box.left() + 6, box.top() + 6, 30, box.height() - 20)
            p.setBrush(QColor("#1c2b36"))
            p.drawRoundedRect(chat, 3, 3)
            p.setPen(QColor(theme.TEXT_BRIGHT))
            font = p.font()
            font.setPixelSize(8)
            p.setFont(font)
            p.drawText(chat.adjusted(0, 4, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, tr("Chat"))
            cam = QRectF(box.right() - 46, box.bottom() - 30, 40, 24)
            if self.away and self.hides:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(theme.TEXT), 1, Qt.PenStyle.DashLine))
                p.drawRoundedRect(cam, 3, 3)
                p.drawPixmap(int(cam.center().x() - 7), int(cam.center().y() - 7),
                             line_icon("eye-off", 14, theme.TEXT).pixmap(14, 14))
            else:
                p.setBrush(QColor("#6fa0c9"))
                p.drawRoundedRect(cam, 3, 3)
        if self.away and self.mutes:
            p.drawPixmap(int(box.right() - 20), int(box.top() + 5), line_icon("speaker", 13, theme.BAD).pixmap(13, 13))
        p.end()


class AwaySettings(CardDialog):
    """Cancel and Save. Only what's in this garden is listed."""

    def __init__(self, window, parent: QWidget | None = None):
        from sprigcast import away_mode
        from sprigcast.app.account_ui import _line_head

        super().__init__("Away Mode", parent or window, width=WIDE)
        self.window_ = window
        _line_head(self, "moon")
        self.heading.setText(tt("Away Mode"))
        self.saved = away_mode.settings()
        collection = window.collection
        self.cameras, self.mics = cameras_in(collection), mics_in(collection)
        self.plugins, self.blooms = chat_plugins_in(collection), blooms_in(collection)
        hidden = {str(e.get("item")) for e in self.saved["hide"]}
        first = not (self.saved["hide"] or self.saved["mute"])  # never set: every webcam and the main mic
        row = QHBoxLayout()
        row.setSpacing(14)
        self.step_buttons = []
        steps = QVBoxLayout()
        steps.setSpacing(4)
        for n, name in enumerate(STEPS):
            press = QPushButton(f"{n + 1}   {tt(name)}")
            press.setCheckable(True)
            press.setAutoExclusive(True)
            press.setCursor(Qt.CursorShape.PointingHandCursor)
            press.setAccessibleName(tt(name))
            press.setStyleSheet(f"QPushButton {{ text-align: left; padding: 8px 12px; border: none; border-radius: 9px;"
                                f" background: transparent; color: {theme.TEXT}; font-weight: 600; }}"
                                f"QPushButton:checked {{ background: {theme.RAISED}; color: {theme.TEXT_BRIGHT}; }}")
            press.clicked.connect(lambda _=False, i=n: self.go(i))
            steps.addWidget(press)
            self.step_buttons.append(press)
        steps.addStretch(1)
        side = QWidget()
        side.setFixedWidth(200)
        side.setLayout(steps)
        row.addWidget(side)
        self.pages: list[QWidget] = [self._camera_page(hidden, first), self._bloom_page(), self._timer_page(),
                                     self._shortcut_page()]
        middle = QWidget()
        stack = QVBoxLayout(middle)
        stack.setContentsMargins(0, 0, 0, 0)
        for page in self.pages:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setStyleSheet("QScrollArea { background: transparent; }")
            scroll.setWidget(page)
            scroll.setFixedHeight(MIDDLE_HIGH)
            page.scroll = scroll
            stack.addWidget(scroll)
            scroll.hide()
        row.addWidget(middle, 1)
        right = QVBoxLayout()
        right.setSpacing(10)
        self.preview = _Preview()
        right.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        from sprigcast.app.segmented import Segmented

        self.when = Segmented([("now", tt("Now")), ("away", tt("Away||mode"))], "away")
        self.when.picked.connect(lambda _v: self._preview())
        right.addWidget(self.when, 0, Qt.AlignmentFlag.AlignHCenter)
        right.addStretch(1)
        row.addLayout(right)
        self.body.addLayout(row)
        self.save_button = self.add_buttons("Save")
        self.save_button.clicked.connect(self._save)
        self.go(0)

    # pages ------------------------------------------------------------------------------------------------------

    def _new_card(self, title: str):
        from sprigcast.app.settings_cards import SetCard

        card = SetCard("", title)
        card.picture.hide()
        return card

    def _page(self, *cards) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 8, 0)
        box.setSpacing(12)
        for card in cards:
            box.addWidget(card)
        box.addStretch(1)
        return page

    def _switch(self, on: bool, enabled: bool = True):
        from sprigcast.app.phone_link import _switch

        return _switch(on, lambda _on: self._preview(), enabled)

    def _camera_page(self, hidden: set[str], first: bool) -> QWidget:
        from sprigcast.app.settings_cards import line

        cams = self._new_card("Hide These Cameras")
        self.hide_switches = {}
        for source in self.cameras:
            on = source.id in hidden or source.name in hidden or (first and source.kind == "camera")
            switch = self._switch(on)
            self.hide_switches[source.id] = switch
            cams.add(line(source.name, switch))
        if not self.cameras:
            cams.set_say(tr("No cameras in this garden."))
        mics = self._new_card("Mute These Mics")
        self.mute_switches = {}
        muted = set(self.saved["mute"])
        for n, source in enumerate(self.mics):
            switch = self._switch(source.name in muted or (first and n == 0))
            self.mute_switches[source.name] = switch
            mics.add(line(source.name, switch))
        if not self.mics:
            mics.set_say(tr("No mics in this garden."))
        return self._page(cams, mics)

    def _bloom_page(self) -> QWidget:
        from PySide6.QtWidgets import QComboBox

        from sprigcast.app.settings_cards import line

        card = self._new_card("Bloom")
        self.show_other = self._switch(bool(self.saved["bloom"]), bool(self.blooms))
        card.add(line("Show Another Bloom", self.show_other))
        self.bloom_pick = QComboBox()
        self.bloom_pick.addItems(self.blooms)
        if self.saved["bloom"] in self.blooms:
            self.bloom_pick.setCurrentText(self.saved["bloom"])
        self.bloom_pick.currentTextChanged.connect(lambda _t: self._preview())
        self.bloom_row = line("Bloom", self.bloom_pick)
        card.add(self.bloom_row)
        self.show_other.toggled.connect(self._bloom_row_shown)
        self._bloom_row_shown(self.show_other.isChecked())
        return self._page(card)

    def _bloom_row_shown(self, on: bool) -> None:
        self.bloom_row.setVisible(on)  # (Show Another Bloom off hides the Bloom row)

    def _timer_page(self) -> QWidget:
        from sprigcast.app.settings_cards import line

        timer = self._new_card("Timer")
        self.guard = self._switch(bool(self.saved["guard"]))
        timer.add(line("Pause Break & End Guard", self.guard))
        keep = self._new_card("Keep Running")
        for source in self.plugins:  # (Away never stops a plugin: shown on, not switchable)
            switch = self._switch(True, False)
            switch.setToolTip(tr("Away never stops a plugin"))
            keep.add(line(source.name, switch))
        if not self.plugins:
            keep.set_say(tr("No plugins in this garden."))
        return self._page(timer, keep)

    def _shortcut_page(self) -> QWidget:
        from PySide6.QtGui import QKeySequence

        from sprigcast.app.account_ui import _pill
        from sprigcast.app.hotkeys import AWAY_TOGGLE
        from sprigcast.app.hotkeys_dialog import KEY_W, HotkeyBox
        from sprigcast.app.settings_cards import line

        card = self._new_card("Shortcuts")
        combo = (getattr(self.window_.collection, "hotkeys", None) or {}).get(AWAY_TOGGLE, "")
        self.key_box = HotkeyBox(QKeySequence(combo), tt("Away and Back"), KEY_W)
        card.add(line("Away and Back", self.key_box))
        self.deck_row = None
        if deck_paired(self.window_):
            add = _pill("Add Key||deck", theme.SAVE_COLORS)
            add.clicked.connect(self._deck_key)
            self.deck_row = line("Stream Deck", add)
            card.add(self.deck_row)
        return self._page(card)

    def _deck_key(self) -> None:
        from sprigcast.app import message as msgbox

        msgbox.information(self, tt("Stream Deck"),
                           tr("In the Stream Deck app, drag SprigCast's Action onto a key and pick Away / Back."))

    # the rest ---------------------------------------------------------------------------------------------------

    def go(self, step: int) -> None:
        for n, page in enumerate(self.pages):
            page.scroll.setVisible(n == step)
        self.step_buttons[step].setChecked(True)
        self.step = step
        self._preview()

    def _preview(self) -> None:
        away = self.when.value() == "away" if hasattr(self, "when") else True
        bloom = self.bloom_pick.currentText() if self.show_other.isChecked() else ""
        self.preview.show_state(away, any(s.isChecked() for s in self.hide_switches.values()),
                                any(s.isChecked() for s in self.mute_switches.values()), bloom)

    def chosen(self) -> dict:
        by_id = {s.id: s for s in self.cameras}
        return {"hide": [{"item": by_id[i].name} for i, s in self.hide_switches.items() if s.isChecked()],
                "mute": [name for name, s in self.mute_switches.items() if s.isChecked()],
                "guard": self.guard.isChecked(),
                "bloom": self.bloom_pick.currentText() if self.show_other.isChecked() else ""}

    def _save(self) -> None:
        from PySide6.QtGui import QKeySequence

        from sprigcast import away_mode
        from sprigcast.app.hotkeys import AWAY_TOGGLE

        chosen = self.chosen()
        away_mode.set_settings(chosen)
        combo = self.key_box.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        keys = getattr(self.window_.collection, "hotkeys", None)
        if keys is not None and keys.get(AWAY_TOGGLE, "") != combo:
            if combo:
                keys[AWAY_TOGGLE] = combo
            else:
                keys.pop(AWAY_TOGGLE, None)
            for call in ("_changed", "_apply_hotkeys"):
                fn = getattr(self.window_, call, None)
                if callable(fn):
                    fn()
        log.info("away mode: settings saved (%d cameras to hide, %d mics to mute, guard %s, bloom %s, hotkey %s)",
                 len(chosen["hide"]), len(chosen["mute"]), "paused" if chosen["guard"] else "left",
                 "shown" if chosen["bloom"] else "none", "set" if combo else "none")
        self.accept()

    @classmethod
    def ask(cls, window, parent: QWidget | None = None) -> bool:
        from sprigcast.app.modal import modal

        dialog = cls(window, parent)
        done = modal(dialog) == dialog.DialogCode.Accepted
        if parent is not None and hasattr(parent, "_fill_phones"):
            parent._fill_phones()
        return done
