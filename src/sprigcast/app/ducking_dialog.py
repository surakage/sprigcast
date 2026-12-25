"""The Ducking window: when you talk, the other sounds glide down so your voice stays clear."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.card import CardDialog
from sprigcast.app.labels import literal
from sprigcast.core.scene import AudioSettings, SceneCollection
from sprigcast.core.lang import tr, tt

AUDIO_KINDS = ("audio_input", "audio_output", "app_audio", "media")


def is_voice(settings: dict, kind: str) -> bool:
    return bool(settings.get("duck_voice", kind == "audio_input" or (kind == "browser" and bool(settings.get("phone")))))


KIND_ICONS = {"audio_input": "mic", "audio_output": "speaker", "app_audio": "monitor", "media": "note"}


def _value_box(fmt, value: int, widest: str) -> QLabel:
    from sprigcast.app.sound_pop import VALUE_BOX, _value_width

    box = QLabel(fmt(value))
    box.setStyleSheet(f"QLabel {{ {VALUE_BOX} }} QLabel:disabled {{ color: {theme.LABEL}; }}")
    box.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)  # (as the sound pop-up's)
    box.setFixedWidth(_value_width(widest))  # one width for all: the sliders line up
    return box


def _slider(low: int, high: int, value: float, fmt, name: str = "") -> tuple[QWidget, QSlider]:
    """fmt(value) is what its box says."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(14)
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(low, high)
    slider.setValue(int(round(value)))
    slider.setAccessibleName(name)
    label = _value_box(fmt, slider.value(), "3000 ms")
    slider.valueChanged.connect(lambda v: label.setText(fmt(v)))
    layout.addWidget(slider, 1)
    layout.addWidget(label)
    return row, slider


def _chip(text: str, icon: str, colour: str, on_x=None) -> QFrame:
    """A sound as the mockup's chip: its icon, its name, and a little red × that moves it out."""
    chip = QFrame()
    chip.setObjectName("duckChip")
    chip.setStyleSheet(f"#duckChip {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE_STRONG};"
                       " border-radius: 16px; }")
    chip.setFixedHeight(34)
    row = QHBoxLayout(chip)
    row.setContentsMargins(12, 0, 8 if on_x else 14, 0)
    row.setSpacing(8)
    mark = QLabel()
    mark.setPixmap(icons.icon(icon, colour, 15).pixmap(15, 15))
    words = QLabel(literal(text))
    words.setStyleSheet(f"QLabel {{ color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent; }}"
                        f" QLabel:disabled {{ color: {theme.LABEL}; }}")
    mark.setStyleSheet("background: transparent;")
    row.addWidget(mark)
    row.addWidget(words)
    if on_x is not None:
        row.addSpacing(6)
        x = QPushButton()  # the plain ×, as the mockup's chips (the red × is only a pop-up's Close)
        x.setIcon(theme.cross_icon(theme.LABEL, 9, 1.6))
        x.setIconSize(QSize(9, 9))
        x.setFixedSize(20, 20)
        x.setStyleSheet(theme.BARE_ICON_STYLE)
        x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.setToolTip(tr("Move to Background"))
        x.setAccessibleName(tr("Move {name} to Background", name=text))
        x.clicked.connect(on_x)
        row.addWidget(x)
    return chip


class _Flow(QWidget):
    """Chips in rows, as many to a row as fit (the mockup's three or four)."""

    def __init__(self, per_row: int = 4):
        super().__init__()
        self.per_row = per_row
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(8)
        self.setStyleSheet("background: transparent;")

    def fill(self, chips: list[QWidget], empty: str) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if not chips:
            none = QLabel(tr(empty))
            none.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
            self.grid.addWidget(none, 0, 0)
            return
        for at, chip in enumerate(chips):  # (Hemlock 12-25) each chip its own width: one alone on a row stretched
            self.grid.addWidget(chip, at // self.per_row, at % self.per_row, Qt.AlignmentFlag.AlignLeft)
        self.grid.setColumnStretch(self.per_row, 1)


def _plus(tip: str) -> QPushButton:
    """Add as the app's other Adds (Add a Switch, + on Blooms): the pack's green add tile alone."""
    button = QPushButton()
    button.setStyleSheet(theme.BARE_ICON_STYLE)
    button.setFixedSize(32, 32)
    button.setIcon(icons.press_tile_icon("add", theme.TOOL_TILES["add"], 28))
    button.setIconSize(QSize(28, 28))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(tt(tip))
    button.setAccessibleName(tt(tip))
    return button


def _titled(title: str, button: QPushButton | None = None) -> tuple[QFrame, QVBoxLayout]:
    """(0.8 flat) a tinted title bar edge to edge, its + riding in the bar, the contents on the pane."""
    from sprigcast.app.card import flat_bar_row, flat_section

    frame, box = flat_section(tt(title), 12, (20, 12, 20, 14))
    if button is not None:
        row = flat_bar_row(frame)
        row.addStretch(1)
        row.addWidget(button)
    return frame, box


class DuckingDialog(CardDialog):
    """Ducking as Version 1 draws it (mockup 44): the switch, Priority and Background as chips, and How It Sounds
    with each value in its box. voice_boxes keeps a tick per sound (hidden): Priority is the ticked ones."""

    def __init__(self, collection: SceneCollection, parent: QWidget | None = None):
        from sprigcast.app.between_blooms import _room
        from sprigcast.app.live_stage import Switch

        super().__init__("Ducking", parent, width=min(680, _room(parent)))
        self.flat_shell(("mixer", "orange"))  # (0.8 flat, Hemlock 12-25) head and foot bars; Cancel, so no ×
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        audio = collection.audio
        self.enabled = Switch()
        self.enabled.setChecked(audio.ducking)
        self.enabled.setAccessibleName(tr("Lower other sounds while I talk"))
        top = QHBoxLayout()
        top.setContentsMargins(20, 12, 20, 12)
        said = QLabel(tr("Lower other sounds while I talk"))
        said.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        top.addWidget(said, 1)
        top.addWidget(self.enabled)
        self.body.addLayout(top)

        self.sources = [s for s in collection.sources if s.kind in AUDIO_KINDS]
        self.voice_boxes: dict[str, QCheckBox] = {}
        for source in self.sources:
            box = QCheckBox(literal(source.name), self)
            box.hide()  # the chips show it; the tick holds it
            box.setChecked(is_voice(source.settings, source.kind))
            box.toggled.connect(lambda _on: self._fill())
            self.voice_boxes[source.id] = box

        self.add_voice = _plus("Add to Priority")
        self.add_voice.clicked.connect(lambda: self._move_menu(self.add_voice, True))
        voices, voice_box = _titled("Priority", self.add_voice)
        self.voice_flow = _Flow()
        voice_box.addWidget(self.voice_flow)
        self.add_rest = _plus("Add to Background")
        self.add_rest.clicked.connect(lambda: self._move_menu(self.add_rest, False))
        rest, rest_box = _titled("Background", self.add_rest)
        self.rest_flow = _Flow()
        rest_box.addWidget(self.rest_flow)
        self._fill()

        sound, sound_box = _titled("How it sounds")
        form = QFormLayout()
        sound_box.addLayout(form)
        form.setHorizontalSpacing(22)
        form.setVerticalSpacing(10)
        row, self.amount = _slider(3, 30, -audio.duck_amount_db, "−{} dB".format, "Lower others by")
        form.addRow(self._name(tt("Lower others by")), row)
        row, self.threshold = _slider(-60, -10, audio.duck_threshold_db, lambda v: f"{v} dB".replace("-", "−"), "Talk sensitivity")
        self.threshold.setToolTip(tr("Lower = reacts to quieter speech. Raise it if background noise sets it off."))
        form.addRow(self._name(tt("Talk sensitivity")), row)
        row, self.attack = _slider(50, 1000, audio.duck_attack_ms, "{} ms".format, "Fade down")
        form.addRow(self._name(tt("Fade down")), row)
        row, self.release = _slider(200, 3000, audio.duck_release_ms, "{} ms".format, "Come back")
        form.addRow(self._name(tt("Come back")), row)
        row, self.hold = _slider(0, 2000, audio.duck_hold_ms, "{} ms".format, "Wait before")
        self.hold.setToolTip(tr("How long to wait after you stop talking, so it doesn't bounce between words"))
        form.addRow(self._name(tt("Wait before")), row)

        # Off: the voices and how it sounds can't be changed, and look it (PC 2026-11-20: the ticks looked
        # live but didn't respond).
        for part in (voices, rest, sound):
            part.setProperty("duckPart", True)  # its name stays the section card's (its look)
        self.setStyleSheet(
            f"QFrame[duckPart='true'] QLabel:disabled {{ color: {theme.LABEL}; }}"
            f"QFrame[duckPart='true'] QSlider::sub-page:horizontal:disabled {{ background: {theme.EDGE_STRONG}; }}")

        def toggle(on: bool) -> None:
            for part in (voices, rest, sound):
                part.setEnabled(on)

        self.enabled.toggled.connect(toggle)
        toggle(audio.ducking)
        self.body.addWidget(voices)
        self.body.addWidget(rest)
        self.body.addWidget(sound)
        self.ok = self.add_buttons(tr("Save"))

    @staticmethod
    def _name(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"QLabel {{ color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent; }}"
                            f" QLabel:disabled {{ color: {theme.LABEL}; }}")
        return label

    def _look(self, source) -> tuple[str, str]:
        from sprigcast.app.sound_card import GROUP_COLOURS

        group = str(source.settings.get("group", "") or "")
        colour = theme.ink_on(GROUP_COLOURS.get(group, theme.ACCENT), theme.RAISED, theme.INK_DOT)
        return KIND_ICONS.get(source.kind, "speaker"), colour

    def _fill(self) -> None:
        voices, rest = [], []
        for source in self.sources:
            icon, colour = self._look(source)
            if self.voice_boxes[source.id].isChecked():
                box = self.voice_boxes[source.id]
                voices.append(_chip(source.name, icon, colour, lambda _=False, b=box: b.setChecked(False)))
            else:
                rest.append(_chip(source.name, icon, colour))
        self.voice_flow.fill(voices, "Nothing yet: + adds your mic")
        self.rest_flow.fill(rest, "No other sounds yet." if self.sources else "No audio sources yet.")
        self.add_voice.setEnabled(bool(rest))
        self.add_rest.setEnabled(bool(voices))

    def _move_menu(self, button: QPushButton, to_voice: bool) -> None:
        """+ on Priority lifts a Background sound into it; + on Background moves a Priority sound down."""
        from sprigcast.app.menu_look import V1Menu, line_icon

        menu = V1Menu("", self)
        for source in self.sources:
            box = self.voice_boxes[source.id]
            if box.isChecked() != to_voice:
                icon, _colour = self._look(source)
                menu.addAction(line_icon({"speaker": "sound", "note": "sound"}.get(icon, icon)), literal(source.name)).triggered.connect(
                    lambda _=False, b=box: b.setChecked(to_voice))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
        menu.deleteLater()
    def settings(self, keep: AudioSettings | None = None) -> AudioSettings:
        """The ducking options, on top of the rest of the audio settings (track names, sound types...)."""
        return (keep or AudioSettings()).model_copy(update={
            "ducking": self.enabled.isChecked(),
            "duck_amount_db": -float(self.amount.value()),
            "duck_threshold_db": float(self.threshold.value()),
            "duck_attack_ms": float(self.attack.value()),
            "duck_release_ms": float(self.release.value()),
            "duck_hold_ms": float(self.hold.value()),
        })

    def apply_to(self, collection: SceneCollection) -> None:
        collection.audio = self.settings(collection.audio)
        for source in collection.sources:
            box = self.voice_boxes.get(source.id)
            if box is not None:
                source.settings = {**source.settings, "duck_voice": box.isChecked()}
