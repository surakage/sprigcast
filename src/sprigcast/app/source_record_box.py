"""Settings → Recording: Source record, a second file without the sources you pick."""

from __future__ import annotations

from PySide6.QtWidgets import QGroupBox, QLabel, QVBoxLayout

from sprigcast.app.labels import literal
from sprigcast.app.audio_page import has_sound
from sprigcast.core.scene import SceneCollection
from sprigcast.core.lang import tr, tt


def pickable(collection: SceneCollection) -> list:
    """What a source record can leave out: anything placed in a bloom (a whole sprig too) and every sound."""
    placed = {item.source for scene in collection.scenes if scene.kind == "show" for item in scene.items}
    return [s for s in collection.sources
            if s.id in placed or (has_sound(s) and not collection.device_off(s))]


class SourceRecordBox(QGroupBox):
    def __init__(self, collection: SceneCollection):
        super().__init__(tt("Source record"))
        settings = collection.recording
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 30, 18, 18)
        box.setSpacing(12)
        from PySide6.QtWidgets import QHBoxLayout, QWidget

        from sprigcast.app.live_panel import FlowLayout
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.recording_dialog import pick_pill

        # Mockup 36: a switch with its name, then the sources as pills that light when left out.
        self.on = Switch()
        self.on.setToolTip(tr("Another file per shape, next to the recording, e.g. game and webcam with no alerts.\n"
                           "It uses one more encoder while recording. Lit sources are left out of it."))
        self.on.setChecked(settings.source_record)
        top = QHBoxLayout()
        top.setSpacing(12)
        name = QLabel(tt("Also record a copy without"))
        top.addWidget(name)
        top.addWidget(self.on)
        top.addStretch(1)
        box.addLayout(top)
        holder = QWidget()
        flow = FlowLayout(holder, spacing=8)
        self.ticks: dict = {}
        hidden = set(settings.source_record_hide)
        # One pill per name: a bloom's horizontal and vertical parts (or a sprig in both shapes) are two sources
        # with one name, and were listed twice (Lichen, Ubuntu V1 build 10). Its pill leaves out all of them.
        by_name: dict[str, list[str]] = {}
        for source in pickable(collection):
            by_name.setdefault(source.name, []).append(source.id)
        for title, ids in by_name.items():
            tick = pick_pill(literal(title))
            tick.setChecked(any(i in hidden for i in ids))
            for source_id in ids:
                self.ticks[source_id] = tick
            flow.addWidget(tick)
        box.addWidget(holder)
        if not self.ticks:
            box.addWidget(QLabel(tr("Nothing to leave out yet.")))
        self.on.toggled.connect(self._toggled)
        self._toggled(self.on.isChecked())

    def _toggled(self, on: bool) -> None:
        for tick in self.ticks.values():
            tick.setEnabled(on)

    def apply_to(self, collection: SceneCollection) -> None:
        settings = collection.recording
        settings.source_record = self.on.isChecked()
        kept_unknown = [i for i in settings.source_record_hide if i not in self.ticks]  # not listed now
        settings.source_record_hide = kept_unknown + [i for i, t in self.ticks.items() if t.isChecked()]
