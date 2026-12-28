"""Settings → Recording: Leaf Record (was Source record). It lists the leaves that record on their own; each is
switched on its leaf's right-click and gets its sounds from their Goes To (app/leaf_record.py), one place each."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGroupBox, QGridLayout, QLabel, QVBoxLayout

from sprigcast.app import theme
from sprigcast.app.audio_page import has_sound
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import SceneCollection


def pickable(collection: SceneCollection) -> list:
    """What the old copy could leave out: anything placed in a bloom (a whole sprig too) and every sound."""
    placed = {item.source for scene in collection.scenes if scene.kind == "show" for item in scene.items}
    return [s for s in collection.sources
            if s.id in placed or (has_sound(s) and not collection.device_off(s))]


class SourceRecordBox(QGroupBox):
    def __init__(self, collection: SceneCollection):
        super().__init__(tt("Sprig record"))
        from sprigcast.app import leaf_record
        from sprigcast.app.output_page import _hint

        box = QVBoxLayout(self)
        box.setContentsMargins(12, 0, 12, 4)  # the group box itself keeps room for its title
        box.setSpacing(10)
        box.addWidget(_hint(tr("Records a sprig to its own file next to the recording, so an editor gets your capture "
                               "card and webcam apart. Turn it on with Sprig Record in a sprig's right-click menu, then "
                               "send a sound to it from that sound's Goes To.")))
        rows = leaf_record.summary(collection)
        self.rows = rows
        if not rows:
            none = QLabel(tr("No sprig records on its own yet."))
            none.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
            box.addWidget(none)
            return
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        for row, (name, heard) in enumerate(rows):
            leaf = QLabel()
            leaf.setTextFormat(Qt.TextFormat.PlainText)
            leaf.setText(name)
            leaf.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
            grid.addWidget(leaf, row, 0)
            sound = QLabel()
            sound.setTextFormat(Qt.TextFormat.PlainText)
            sound.setText(tr("Sound: {names}", names=heard))
            sound.setWordWrap(True)
            sound.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")
            grid.addWidget(sound, row, 1)
        grid.setColumnStretch(1, 1)
        box.addLayout(grid)
        most = leaf_record.most(collection.recording.encoder)
        box.addWidget(_hint(tr("{count} of {most} at once.", count=len(rows), most=most)))

    def apply_to(self, collection: SceneCollection) -> None:
        """Nothing is set here: each leaf and sound keeps its own (Leaf Record is one place each)."""
