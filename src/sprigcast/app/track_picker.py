"""Pick the sound tracks a recording or a clip keeps (user 2026-12-14: "just need the selector in recordings and
clips"): a row of pills, each a track as Settings → Audio → Tracks names it, any number lit. One always stays lit,
since a file always has sound. Clips have one more, first: the Clips mix, what they kept before."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QWidget

from sprigcast.app.segmented import room_for_bold, segmented_style
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import AUDIO_TRACKS, TRACK_NAMES, SceneCollection


class TrackPicker(QFrame):
    """changed(list of picked numbers) after a click. Numbers: 1-5 the tracks, 0 the Clips mix (with_mix)."""

    changed = Signal(list)

    def __init__(self, collection: SceneCollection, picked: list[int], with_mix: bool = False,
                 always: tuple[int, ...] = (), parent: QWidget | None = None):
        """always: tracks kept whatever is picked (a recording's track 1: players play the first track)."""
        super().__init__(parent)
        self.setObjectName("segmented")
        self.setStyleSheet(segmented_style())
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.buttons: dict[int, QPushButton] = {}
        choices = [(0, tt("Clips mix"), tr("Everything clips hear, mixed into one track (Settings → Audio)"))] if with_mix else []
        choices += [(n, track_label(collection, n), tr("Track {n} as its own track in the file", n=n))
                    for n in range(1, len(AUDIO_TRACKS) + 1)]
        for number, label, tip in choices:
            button = QPushButton(label)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setToolTip(tip)
            button.setAccessibleName(label)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda on, n=number: self._clicked(n, on))
            room_for_bold(button)
            row.addWidget(button)
            self.buttons[number] = button
        self.always = tuple(n for n in always if n in self.buttons)
        for number in self.always:
            self.buttons[number].setEnabled(False)
            self.buttons[number].setToolTip(tr("Always kept: players play the first track"))
        self.setSizePolicy(self.sizePolicy().Policy.Fixed, self.sizePolicy().Policy.Fixed)
        self.set_value(picked)

    def set_value(self, picked: list[int]) -> None:
        wanted = ({n for n in picked if n in self.buttons} | set(getattr(self, "always", ()))) or {min(self.buttons)}
        for number, button in self.buttons.items():
            button.setChecked(number in wanted)

    def value(self) -> list[int]:
        return [n for n, b in self.buttons.items() if b.isChecked()]

    def _clicked(self, number: int, on: bool) -> None:
        if not on and not self.value():  # the last one lit stays: a file always has sound
            self.buttons[number].setChecked(True)
            return
        self.changed.emit(self.value())


def track_label(collection: SceneCollection, number: int) -> str:
    """ "Track 2" while it has its first name, "2 Game" once named (Settings → Audio → Tracks)."""
    name = collection.audio.track_name(number)
    return tr(name) if name == TRACK_NAMES[number - 1] else f"{number} {name}"
