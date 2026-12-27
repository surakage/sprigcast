"""Shows In (user 2026-12-27 picked "Pick Button", Petal pc-08 plugins7): where a plugin that places itself shows.

Its row says what's picked under its name in muted words ("Gameplay, Just Chatting" or "Every Bloom") and has a plain
raised Pick Blooms button at the right. The button opens a small panel: an Every Bloom switch, then a tick per bloom
(greyed while Every Bloom is on), and Done.

The plugin declares it with two settings (agreed with Peony, PR 2706): `every_bloom` (bool) and a list key named in
its `bloom_keys` (Acorn Toss: "only_blooms"), holding the ticked blooms' keys (SceneCollection.bloom_key: a
vertical twin and its bloom are one tick). Only main blooms are listed; a key whose bloom is gone is dropped on Done.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt


def main_blooms(collection) -> list[tuple[str, str]]:
    """(key, name) of each main bloom (not a vertical twin), in the garden's order."""
    scenes = getattr(collection, "scenes", None) or []
    out = []
    for scene in scenes:
        if getattr(scene, "kind", "") != "show" or getattr(scene, "linked_to", None):
            continue
        key = collection.bloom_key(scene.id) if hasattr(collection, "bloom_key") else scene.id
        out.append((key or scene.id, scene.name))
    return out


class ShowsIn(QWidget):
    """The Pick Blooms button and what it holds. pick_value(): the ticked blooms' keys; `every` (the plugin's
    every_bloom switch, kept hidden) says Every Bloom."""

    changed = Signal()

    def __init__(self, collection, picked, every, parent: QWidget | None = None):
        super().__init__(parent)
        self.collection = collection
        self._every = every  # the plugin's every_bloom switch, or a function that finds it once it's made
        self._bound = False
        known = {key for key, _name in main_blooms(collection)}
        self._picked = [str(k) for k in (picked or []) if str(k) in known] if known else list(picked or [])
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.button = QPushButton(tt("Pick Blooms"))
        self.button.setObjectName("pickBlooms")
        self.button.setStyleSheet(theme.button_style(14, "5px 14px"))  # (Petal) the plain raised button
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setAutoDefault(False)
        self.button.clicked.connect(self.open_panel)
        box.addWidget(self.button)
        self.name = QLabel()  # the row's name with what's picked under it (the row takes it as its label)
        self.name.setTextFormat(Qt.TextFormat.RichText)
        self.name.setWordWrap(True)
        self._say()

    @property
    def every(self):
        switch = self._every() if callable(self._every) else self._every
        if switch is not None and not self._bound:
            self._bound = True
            switch.toggled.connect(lambda _on: self._say())
        return switch

    def showEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        self._say()  # the switch is made by now, wherever it came in the plugin's order
        super().showEvent(event)

    def pick_value(self) -> list[str]:
        return list(self._picked)

    def is_every(self) -> bool:
        every = self.every
        return every is None or every.isChecked()

    def summary(self) -> str:
        if self.is_every():
            return tt("Every Bloom")
        names = dict(main_blooms(self.collection))
        shown = [names[k] for k in self._picked if k in names]
        return ", ".join(shown) if shown else tt("No Blooms")

    def _say(self) -> None:
        def esc(text: str) -> str:
            return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.name.setText(f"{esc(tt('Shows In'))}<br><span style='color:{theme.MUTED}; font-weight: 600;'>"
                          f"{esc(self.summary())}</span>")
        self.button.setAccessibleDescription(self.summary())

    def open_panel(self) -> None:
        from sprigcast.app.modal import modal

        panel = PickBlooms(self.collection, self.is_every(), self._picked, self.window())
        if modal(panel):
            every = self.every
            if every is not None:
                every.setChecked(panel.every.isChecked())
            self._picked = panel.picked()
            self._say()
            self.changed.emit()


def PickBlooms(collection, every: bool, picked: list[str], parent: QWidget | None = None):  # noqa: N802
    """The small panel: a Shows In bar, an Every Bloom switch, a tick per bloom, and a slate Done."""
    from sprigcast.app import pop_look
    from sprigcast.app.card import CardDialog

    panel = CardDialog("Shows In", parent, width=340)
    panel.flat_shell(None)
    row, panel.every = pop_look.switch_row("Every Bloom", every)
    panel.body.addLayout(row)
    panel.ticks = []
    for key, name in main_blooms(collection):
        tick = QCheckBox(name)
        tick.setChecked(key in picked)
        tick.setCursor(Qt.CursorShape.PointingHandCursor)
        tick.setStyleSheet(f"QCheckBox {{ color: {theme.TEXT_BRIGHT}; font-weight: 700; padding: 3px 0px; }}"
                           f" QCheckBox:disabled {{ color: {theme.MUTED}; }}")
        panel.body.addWidget(tick)
        panel.ticks.append((key, tick))
    if not panel.ticks:
        none = QLabel(tr("No blooms yet."))
        none.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        panel.body.addWidget(none)

    def greyed(on: bool) -> None:
        for _key, tick in panel.ticks:
            tick.setEnabled(not on)
    panel.every.toggled.connect(greyed)
    greyed(every)
    panel.picked = lambda: [key for key, tick in panel.ticks if tick.isChecked()]
    panel.add_buttons("Done", cancel=None, close=True)
    return panel
