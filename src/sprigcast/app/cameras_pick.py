"""Pick Cameras (user 2026-12-28: "the option to add both vertical and horizontal so they both get trigger"): a plugin
worn on the webcam can be worn on several at once, such as the horizontal bloom's camera and the vertical one's.

A plugin declares it with a list setting named in its `camera_keys` (Critter Faces: "cameras"), holding the picked
camera leaves' ids; an empty list is every camera. Its row looks and works as Shows In (app/shows_in.py): what's picked
under the name, and a button that opens a tick per camera. A picked camera that isn't in this garden (another garden's)
keeps its tick, as Missing Camera, so opening the settings here never unpicks it there.
"""

from __future__ import annotations

from collections import Counter

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt


def camera_names(collection) -> list[tuple[str, str]]:
    """(id, name) of each camera leaf in the garden. Cameras that share a name also say which canvas they're on."""
    from sprigcast.app.settings_dialog import camera_leaves

    leaves = camera_leaves(collection)
    same = Counter(leaf.name for leaf in leaves)
    out = []
    for leaf in leaves:
        name = leaf.name
        if same[name] > 1:
            on = collection.canvases_showing(leaf) if hasattr(collection, "canvases_showing") else []
            words = [tt(w) for key, w in (("horizontal", "Horizontal"), ("vertical", "Vertical")) if key in on]
            if words:
                name = f"{name} ({', '.join(words)})"
        out.append((str(leaf.id), name))
    return out


class CamerasPick(QWidget):
    """The Pick Cameras button and what it holds. pick_value(): the picked cameras' ids, [] for every camera."""

    changed = Signal()

    def __init__(self, collection, picked, title: str = "Cameras", parent: QWidget | None = None):
        super().__init__(parent)
        self.title = title
        self.cameras = camera_names(collection)
        self._picked = [str(k) for k in (picked or [])]
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.button = QPushButton(tt("Pick Cameras"))
        self.button.setObjectName("pickCameras")
        self.button.setStyleSheet(theme.button_style(14, "5px 14px"))
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setAutoDefault(False)
        self.button.clicked.connect(self.open_panel)
        box.addWidget(self.button)
        self.name = QLabel()  # the row's name with what's picked under it (the row takes it as its label)
        self.name.setTextFormat(Qt.TextFormat.RichText)
        self.name.setWordWrap(True)
        self._say()

    def pick_value(self) -> list[str]:
        return list(self._picked)

    def summary(self) -> str:
        if not self._picked:
            return tt("Any Camera")
        names = dict(self.cameras)
        shown = [name for key, name in self.cameras if key in self._picked]
        missing = any(key not in names for key in self._picked)
        return ", ".join(shown + ([tr("Missing Camera")] if missing and not shown else []))

    def _say(self) -> None:
        def esc(text: str) -> str:
            return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.name.setText(f"{esc(tt(self.title))}<br><span style='color:{theme.MUTED}; font-weight: 600;'>"
                          f"{esc(self.summary())}</span>")
        self.button.setAccessibleDescription(self.summary())

    def open_panel(self) -> None:
        from sprigcast.app.modal import modal

        panel = cameras_panel(self.title, self.cameras, self._picked, self.window())
        if modal(panel):
            self._picked = panel.picked()
            self._say()
            self.changed.emit()


def cameras_panel(title: str, cameras: list[tuple[str, str]], picked: list[str], parent: QWidget | None = None):
    """The small panel: an Any Camera switch, a tick per camera, and Done. Nothing ticked is Any Camera."""
    from sprigcast.app import pop_look
    from sprigcast.app.card import CardDialog

    panel = CardDialog(title, parent, width=340)
    panel.flat_shell(None)
    row, panel.every = pop_look.switch_row("Any Camera", not picked)
    panel.body.addLayout(row)
    known = dict(cameras)
    panel.ticks = []
    for key, name in [*cameras, *((key, tr("Missing Camera")) for key in picked if key not in known)]:
        tick = QCheckBox(name.replace("&", "&&"))
        tick.setChecked(key in picked)
        tick.setCursor(Qt.CursorShape.PointingHandCursor)
        tick.setStyleSheet(f"QCheckBox {{ color: {theme.TEXT_BRIGHT}; font-weight: 700; padding: 3px 0px; }}"
                           f" QCheckBox:disabled {{ color: {theme.MUTED}; }}")
        panel.body.addWidget(tick)
        panel.ticks.append((key, tick))
    if not panel.ticks:
        none = QLabel(tr("No cameras yet."))
        none.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        panel.body.addWidget(none)

    def greyed(on: bool) -> None:
        for _key, tick in panel.ticks:
            tick.setEnabled(not on)
    panel.every.toggled.connect(greyed)
    greyed(not picked)
    panel.picked = lambda: [] if panel.every.isChecked() else [key for key, tick in panel.ticks if tick.isChecked()]
    panel.add_buttons("Done", cancel=None, close=True)
    return panel
