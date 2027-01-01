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
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

STEPS = ("Camera and Mic", "Bloom", "Timer and Plugins", "Shortcuts")
CAMERA_KINDS = ("camera", "capture_card")
MIC_KINDS = ("audio_input",)
WIDE = 980
STEPS_W, PREVIEW_COL_W = 200, 190  # (PLUGIN-POPUP-SPEC) the side columns
MID_PAD = 14
BAR_H, ROW_H = 36, 56
PREVIEW_W, PREVIEW_H = 162, 126  # the box 150 high with its frame
INK = "#eef4ef"  # the preview is always a dark picture: light ink in both themes (Petal)
INK_SOFT = "#b9c7bf"
INK_RED = "#ff6b6b"


def _rule():
    from PySide6.QtWidgets import QFrame

    line = QFrame()
    line.setFixedWidth(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    return line


def _disc(press, on: bool) -> None:
    """(PLUGIN-POPUP-SPEC) the step you're on: a solid green disc and heavier words; the rest a muted ring."""
    press.disc.setStyleSheet(f"background: {theme.ACCENT}; color: {theme.ACCENT_TEXT}; border-radius: 10px;"
                             " font-weight: 800; font-size: 12px;" if on else
                             f"background: transparent; color: {theme.LABEL}; border: 1.5px solid {theme.LABEL};"
                             " border-radius: 10px; font-weight: 800; font-size: 12px;")
    press.words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: {800 if on else 700};"
                              " background: transparent;")


class _Panel(QWidget):
    """(PLUGIN-POPUP-SPEC) a panel on the dark middle: a 36 px tinted title bar, then rows exactly 56 high with a
    1 px line between them (inset 14), none under the last. Help goes in a row's tooltip."""

    def __init__(self, title: str):
        from PySide6.QtWidgets import QFrame

        super().__init__()
        self.setObjectName("awayPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"#awayPanel {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                           " border-radius: 12px; }")
        box = self.box = QVBoxLayout(self)
        box.setContentsMargins(1, 1, 1, 1)
        box.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("awayBar")
        bar.setFixedHeight(BAR_H)
        bar.setStyleSheet(f"#awayBar {{ background: {theme.PANE_TITLE}; border: none;"
                          f" border-bottom: 1px solid {theme.PANE_LINE}; border-top-left-radius: 11px;"
                          " border-top-right-radius: 11px; }")
        head = QHBoxLayout(bar)
        head.setContentsMargins(14, 0, 14, 0)
        self.title = QLabel(tt(title))
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 13.5px; font-weight: 800;"
                                 " background: transparent; border: none;")
        head.addWidget(self.title)
        box.addWidget(bar)
        self.rows: list[QWidget] = []

    def add(self, name: str, control: QWidget, tip: str = "") -> QWidget:
        from PySide6.QtWidgets import QFrame

        if self.rows:
            holder = QWidget()
            inset = QHBoxLayout(holder)
            inset.setContentsMargins(14, 0, 14, 0)
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
            inset.addWidget(line)
            self.box.addWidget(holder)
            self.rows[-1].line_under = holder
        row = QWidget()
        row.setFixedHeight(ROW_H)
        row.setStyleSheet("background: transparent;")
        line_box = QHBoxLayout(row)
        line_box.setContentsMargins(14, 0, 14, 0)
        line_box.setSpacing(12)
        words = QLabel(tt(name))
        words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;")
        line_box.addWidget(words, 1)
        line_box.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        if tip:
            row.setToolTip(tip)
        row.words = words
        self.box.addWidget(row)
        self.rows.append(row)
        return row

    def set_row_shown(self, row: QWidget, shown: bool) -> None:
        row.setVisible(shown)
        at = self.rows.index(row)
        if at > 0:
            self.rows[at - 1].line_under.setVisible(shown)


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


class _NowAway(QFrame):
    """The preview's Now / Away: the quick pick's look, its two halves sharing one set width (the words shrink a
    little where a language runs long, never the column)."""

    def __init__(self, width: int):
        from sprigcast.app.segmented import segmented_style

        super().__init__()
        self.setObjectName("segmented")
        self.setStyleSheet(segmented_style() + "QFrame#segmented QPushButton { padding: 5px 2px; }")
        self.setFixedWidth(width)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.buttons: dict[str, QPushButton] = {}
        half = (width - 6 - 2) // 2
        for data, label in (("now", tt("Now")), ("away", tt("Away||mode"))):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setAutoDefault(False)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedWidth(half)
            button.setProperty("snug", True)  # (card.fit_texts: the font is already fitted to the half)
            font = button.font()
            font.setBold(True)
            size = 13
            font.setPixelSize(size)
            while QFontMetrics(font).horizontalAdvance(label) > half - 8 and size > 10:
                size -= 1
                font.setPixelSize(size)
            plain = button.font()
            plain.setPixelSize(size)
            button.setFont(plain)
            if QFontMetrics(font).horizontalAdvance(label) > half - 8:
                log.info("away mode: Now / Away's words are wider than their half (%d px)", half)
            button.clicked.connect(lambda _=False, d=data: self.picked_now(d))
            row.addWidget(button)
            self.buttons[data] = button
        self.buttons["away"].setChecked(True)
        self.on_pick = None

    def picked_now(self, data: str) -> None:
        if callable(self.on_pick):
            self.on_pick(data)

    def value(self) -> str:
        return next((d for d, b in self.buttons.items() if b.isChecked()), "away")

    def set_value(self, value: str) -> None:
        self.buttons[value].setChecked(True)


class _Preview(QWidget):
    """A small canvas: Now, or Away (cameras hidden, a muted mark, or the bloom Away shows). Drawn, never the real
    stream."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(PREVIEW_W, 150)
        self.away, self.hides, self.mutes, self.bloom = True, True, True, ""

    def show_state(self, away: bool, hides: bool, mutes: bool, bloom: str) -> None:
        self.away, self.hides, self.mutes, self.bloom = away, hides, mutes, bloom
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        from sprigcast.app.menu_look import line_icon

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(theme.PANE_LINE), 1))  # (PLUGIN-POPUP-SPEC) 150 high, radius 10, the well's fill
        p.setBrush(QColor(theme.BG))
        p.drawRoundedRect(outer, 10, 10)
        box = QRectF(8, 8, PREVIEW_W - 16, 150 - 16)
        p.setPen(Qt.PenStyle.NoPen)
        font = p.font()
        if self.away and self.bloom:
            p.setBrush(QColor("#4b2a7a"))
            p.drawRoundedRect(box, 6, 6)
            p.setPen(QColor(INK))
            font.setPixelSize(12)
            font.setBold(True)
            p.setFont(font)
            p.drawText(box.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.bloom)
        else:
            p.setBrush(QColor("#27496b"))
            p.drawRoundedRect(box, 6, 6)
            chat = QRectF(box.left() + 8, box.top() + 8, 38, box.height() - 16)
            p.setBrush(QColor("#1c2b36"))
            p.drawRoundedRect(chat, 4, 4)
            p.setPen(QColor(INK))  # (Petal) the picture is always dark: light ink in both themes
            font.setPixelSize(10)
            font.setBold(True)
            p.setFont(font)
            p.drawText(chat.adjusted(0, 6, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, tr("Chat"))
            cam = QRectF(box.right() - 58, box.bottom() - 40, 50, 32)
            if self.away and self.hides:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(INK_SOFT), 1.2, Qt.PenStyle.DashLine))
                p.drawRoundedRect(cam, 4, 4)
                p.drawPixmap(int(cam.center().x() - 8), int(cam.center().y() - 8),
                             line_icon("eye-off", 16, INK).pixmap(16, 16))
            else:
                p.setBrush(QColor("#6fa0c9"))
                p.drawRoundedRect(cam, 4, 4)
        if self.away and self.mutes:  # (Petal) muted: the crossed-out speaker
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 110))
            spot = QRectF(box.right() - 28, box.top() + 6, 22, 22)
            p.drawEllipse(spot)
            p.drawPixmap(int(spot.left() + 3), int(spot.top() + 3), line_icon("speaker-off", 16, INK_RED).pixmap(16, 16))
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
        self.body.setContentsMargins(0, 0, 0, 0)  # (PLUGIN-POPUP-SPEC) three columns edge to edge, lines between
        self.body.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._steps_column())
        row.addWidget(_rule())
        self.pages: list[QWidget] = [self._camera_page(hidden, first), self._bloom_page(), self._timer_page(),
                                     self._shortcut_page()]
        self.middle = QScrollArea()
        self.middle.setObjectName("awayWell")
        self.middle.setWidgetResizable(True)
        self.middle.setFrameShape(QScrollArea.Shape.NoFrame)
        self.middle.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.middle.setStyleSheet(f"#awayWell {{ background: {theme.BG}; border: none; }}")
        inner = QWidget()
        inner.setObjectName("awayWellIn")
        inner.setStyleSheet(f"#awayWellIn {{ background: {theme.BG}; }}")
        stack = QVBoxLayout(inner)
        stack.setContentsMargins(MID_PAD, MID_PAD, MID_PAD, MID_PAD)
        stack.setSpacing(0)
        for page in self.pages:
            stack.addWidget(page)
            page.hide()
        stack.addStretch(1)
        self.middle.setWidget(inner)
        # every step the same height: the tallest one's, so step 1's five rows show whole
        tallest = max(page.sizeHint().height() for page in self.pages) + 2 * MID_PAD
        screen = (parent or window).screen() if hasattr(parent or window, "screen") else None
        room = screen.availableGeometry().height() - 240 if screen is not None else tallest
        self.middle.setFixedHeight(max(260, min(tallest, room)))
        row.addWidget(self.middle, 1)
        row.addWidget(_rule())
        row.addWidget(self._preview_column())
        self.body.addLayout(row)
        self.save_button = self.add_buttons("Save")
        self.save_button.clicked.connect(self._save)
        self.go(0)

    def _steps_column(self) -> QWidget:
        side = QWidget()
        side.setObjectName("awaySteps")
        side.setStyleSheet(f"#awaySteps {{ background: {theme.PANE_FILL}; }}")
        side.setFixedWidth(STEPS_W)
        box = QVBoxLayout(side)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(2)
        self.step_buttons = []
        for n, name in enumerate(STEPS):
            press = QPushButton()
            press.setObjectName("stepLine")
            press.setCheckable(True)
            press.setAutoExclusive(True)
            press.setAutoDefault(False)
            press.setCursor(Qt.CursorShape.PointingHandCursor)
            press.setAccessibleName(tr("Step {n}: {name}", n=n + 1, name=tt(name)))
            press.setFixedHeight(34)  # (PLUGIN-POPUP-SPEC) 34 high, 2 apart
            press.setStyleSheet("QPushButton#stepLine { background: transparent; border: none; border-radius: 9px;"
                                " padding: 0px; text-align: left; min-height: 34px; max-height: 34px; }"
                                f"QPushButton#stepLine:hover {{ background: {theme.RAISED}; }}"
                                f"QPushButton#stepLine:checked {{ background: {theme.RAISED}; }}")
            line = QHBoxLayout(press)
            line.setContentsMargins(8, 0, 8, 0)
            line.setSpacing(10)
            press.disc = QLabel(str(n + 1))
            press.disc.setFixedSize(20, 20)
            press.disc.setAlignment(Qt.AlignmentFlag.AlignCenter)
            press.words = QLabel(tt(name))
            press.words.setWordWrap(True)
            for part in (press.disc, press.words):
                part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            line.addWidget(press.disc)
            line.addWidget(press.words, 1)
            press.toggled.connect(lambda on, b=press: _disc(b, on))
            _disc(press, False)
            press.clicked.connect(lambda _=False, i=n: self.go(i))
            box.addWidget(press)
            self.step_buttons.append(press)
        box.addStretch(1)
        return side

    def _preview_column(self) -> QWidget:
        side = QWidget()
        side.setObjectName("awayLook")
        side.setStyleSheet(f"#awayLook {{ background: {theme.PANE_FILL}; }}")
        side.setFixedWidth(PREVIEW_COL_W)  # (Petal) one width in every language
        box = QVBoxLayout(side)
        box.setContentsMargins(14, 14, 14, 14)
        box.setSpacing(12)
        self.preview = _Preview()
        box.addWidget(self.preview)
        self.when = _NowAway(PREVIEW_COL_W - 28)  # (Petal) one width in every language
        self.when.on_pick = lambda _v: self._preview()
        box.addWidget(self.when, 0, Qt.AlignmentFlag.AlignHCenter)
        box.addStretch(1)
        return side

    # pages ------------------------------------------------------------------------------------------------------

    def _new_card(self, title: str) -> "_Panel":
        return _Panel(title)

    def _page(self, *cards) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        for card in cards:
            box.addWidget(card)
        return page

    def _switch(self, on: bool, enabled: bool = True):
        from sprigcast.app.phone_link import _switch

        return _switch(on, lambda _on: self._preview(), enabled)

    def _camera_page(self, hidden: set[str], first: bool) -> QWidget:
        cams = self._new_card("Hide These Cameras")
        self.hide_switches = {}
        for source in self.cameras:
            on = source.id in hidden or source.name in hidden or (first and source.kind == "camera")
            switch = self._switch(on)
            self.hide_switches[source.id] = switch
            cams.add(source.name, switch)
        mics = self._new_card("Mute These Mics")
        self.mute_switches = {}
        muted = set(self.saved["mute"])
        for n, source in enumerate(self.mics):
            switch = self._switch(source.name in muted or (first and n == 0))
            self.mute_switches[source.name] = switch
            mics.add(source.name, switch)
        cams.setVisible(bool(self.cameras))  # (Petal) an empty card isn't shown
        mics.setVisible(bool(self.mics))
        page = self._page(cams, mics)
        if not (self.cameras or self.mics):
            page.layout().addWidget(self._nothing(tr("No cameras or mics in this garden.")))
        return page

    def _nothing(self, words: str) -> QLabel:
        label = QLabel(words)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {theme.MUTED}; font-weight: 700; background: transparent;")
        return label

    def _bloom_page(self) -> QWidget:
        from PySide6.QtWidgets import QComboBox

        card = self._new_card("Bloom")
        self.show_other = self._switch(bool(self.saved["bloom"]), bool(self.blooms))
        card.add("Show Another Bloom", self.show_other, tr("While you're away, viewers see this bloom"))
        self.bloom_pick = QComboBox()
        self.bloom_pick.addItems(self.blooms)
        self.bloom_pick.setMinimumWidth(180)
        if self.saved["bloom"] in self.blooms:
            self.bloom_pick.setCurrentText(self.saved["bloom"])
        self.bloom_pick.currentTextChanged.connect(lambda _t: self._preview())
        self.bloom_row = card.add("Bloom", self.bloom_pick)
        self.bloom_card = card
        self.show_other.toggled.connect(self._bloom_row_shown)
        self._bloom_row_shown(self.show_other.isChecked())
        return self._page(card)

    def _bloom_row_shown(self, on: bool) -> None:
        self.bloom_card.set_row_shown(self.bloom_row, on)  # (Show Another Bloom off hides the Bloom row)

    def _timer_page(self) -> QWidget:
        timer = self._new_card("Timer")
        self.guard = self._switch(bool(self.saved["guard"]))
        timer.add("Pause Break & End Guard", self.guard, tr("Your stream won't end by itself"))
        keep = self._new_card("Keep Running")
        for source in self.plugins:  # (Away never stops a plugin: shown on, not switchable)
            switch = self._switch(True, False)
            keep.add(source.name, switch, tr("Away never stops a plugin"))
        keep.setVisible(bool(self.plugins))  # (Petal) no empty strip when the garden has none
        return self._page(timer, keep)

    def _shortcut_page(self) -> QWidget:
        from PySide6.QtGui import QKeySequence

        from sprigcast.app.account_ui import _pill
        from sprigcast.app.hotkeys import AWAY_TOGGLE
        from sprigcast.app.hotkeys_dialog import KEY_W, HotkeyBox

        card = self._new_card("Shortcuts")
        combo = (getattr(self.window_.collection, "hotkeys", None) or {}).get(AWAY_TOGGLE, "")
        self.key_box = HotkeyBox(QKeySequence(combo), tt("Away and Back"), KEY_W)
        card.add("Away and Back", self.key_box)
        self.deck_row = None
        if deck_paired(self.window_):
            add = _pill("Add Key||deck", theme.SAVE_COLORS)
            add.clicked.connect(self._deck_key)
            self.deck_row = card.add("Stream Deck", add)
        return self._page(card)

    def _deck_key(self) -> None:
        from sprigcast.app import message as msgbox

        msgbox.information(self, tt("Stream Deck"),
                           tr("In the Stream Deck app, drag SprigCast's Action onto a key and pick Away / Back."))

    # the rest ---------------------------------------------------------------------------------------------------

    def go(self, step: int) -> None:
        for n, page in enumerate(self.pages):
            page.setVisible(n == step)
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



