"""Recording settings page: folder, quality, file type and which canvases to record."""

from __future__ import annotations

import logging

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QWidget,
)

from sprigcast.core.systems import is_mac, on_windows
from sprigcast.app import theme
from sprigcast.core.scene import Canvas, RecordingSettings
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

# Short names in the box, as in mockup 36; what each means is its tip in the list (ToolTipRole).
SIZE_SHORT = {None: "Canvas size", 1080: "1080p", 720: "720p"}
CONTAINER_SHORT = {"mkv": "MKV", "mp4": "MP4", "mov": "MOV"}
SIZE_LABELS = {
    None: "Canvas size (best quality)",
    1080: "1080p at most",
    720: "720p (lighter: for slower PCs)",
}
CONTAINER_LABELS = {
    "mkv": on_windows("MKV (recommended: still plays if SprigCast or Windows crashes)",
                      "MKV (recommended: still plays if SprigCast or the computer crashes)"),
    "mp4": "MP4 (plays everywhere, but the file is lost if recording is cut off)",
    "mov": "MOV (Apple's QuickTime: for Final Cut and iMovie, ProRes too)",  # a Mac only (user 2026-12-02)
}
# Repot: copy a finished MKV into an MP4 (remux: same video and sound, a new file type, no quality change).
REPOT = "advanced/remux_mp4"  # keys kept from when this lived in Advanced, so the choice carries over
REPOT_DELETE = "advanced/remux_delete_mkv"


def pick_pill(text: str):
    """A choice that is on or off, as mockup 36 shows them (Record: Horizontal / Vertical, Source Record's
    sources): a small pill, lit green when on. Any number can be on."""
    from PySide6.QtWidgets import QPushButton

    pill = QPushButton(text)
    pill.setCheckable(True)
    pill.setCursor(Qt.CursorShape.PointingHandCursor)
    # (Dew's settings review 12-23) picked and not picked differed by a thin edge only: the same filled silver pick
    # as Sound Tracks and every other "where you are" choice
    pill.setStyleSheet(theme.SMALL_PILL_STYLE + theme.pick_checked("QPushButton"))
    from sprigcast.app.segmented import room_for_bold

    room_for_bold(pill)
    return pill


def switch_row(form, name: str, switch) -> "QLabel":
    """A switch with its name on the left, as mockup 36 lays out Repot as MP4 and Then Delete MKV."""
    label = QLabel(name)
    form.addRow(label, switch)
    return label


def repot_choice() -> tuple[bool, bool]:
    """(repot each MKV recording as an MP4 when it stops, delete the MKV afterwards)."""
    q = QSettings()
    return q.value(REPOT, False, type=bool), q.value(REPOT_DELETE, False, type=bool)


class RecordingPage(QWidget):
    def __init__(
        self,
        settings: RecordingSettings,
        default_folder: str,
        encoder: str,
        canvases: list[Canvas] = (),
        parent: QWidget | None = None,
        path: str = "",
    ):
        super().__init__(parent)
        # V1 mockup 36: two cards, Files (where and how it's saved) and Picture (what's recorded and how sharp).
        # Settings → Recording puts them among its other cards; on its own this page holds them one under the other.
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QGroupBox, QVBoxLayout

        own = QVBoxLayout(self)
        own.setContentsMargins(0, 0, 0, 0)
        self.files_card, self.picture_card = QGroupBox(tt("Files")), QGroupBox(tt("Picture"))
        self.files_form, self.picture_form = QFormLayout(self.files_card), QFormLayout(self.picture_card)
        for card, each in ((self.files_card, self.files_form), (self.picture_card, self.picture_form)):
            each.setVerticalSpacing(12)
            each.setHorizontalSpacing(18)
            each.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            own.addWidget(card)
        form = self.files_form

        from sprigcast.app.card import snug_combo, snug_number, snug_text

        self.folder = QLineEdit(settings.folder or default_folder)
        from sprigcast.app.card import browse_pill

        browse = browse_pill()
        browse.clicked.connect(self._browse)
        snug_text(self.folder)  # as long as the folder's name, not the card
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.folder)
        row.addWidget(browse)
        row.addStretch(1)
        form.addRow(tt("Folder"), row)  # (Settings → Recording puts it in its Saved To card)
        self.container = QComboBox()
        for key, label in CONTAINER_LABELS.items():
            if key != "mov" or is_mac():
                self.container.addItem(CONTAINER_SHORT[key], key)
                self.container.setItemData(self.container.count() - 1, tr(label), Qt.ItemDataRole.ToolTipRole)
        self.container.setCurrentIndex(max(0, self.container.findData(settings.container)))
        self.container.setToolTip(tr(CONTAINER_LABELS["mkv"]))
        self.container.currentIndexChanged.connect(
            lambda i: self.container.setToolTip(self.container.itemData(i, Qt.ItemDataRole.ToolTipRole) or ""))
        snug_combo(self.container)
        form.addRow(tt("File type"), self.container)
        self.container.setAccessibleName(tt("File type"))
        repot, delete = repot_choice()
        from sprigcast.app.live_stage import Switch

        self.repot = Switch()  # the mockup's switches, not tick boxes (user 2026-12-03)
        self.repot.setAccessibleName(tt("Repot as MP4"))
        self.repot.setToolTip(tr("Copies the MKV into an MP4 in seconds: same video and sound, no quality change"))
        self.repot.setChecked(repot)
        switch_row(form, tt("Repot as MP4"), self.repot)
        self.repot_delete = Switch()
        self.repot_delete.setAccessibleName(tt("Then delete the MKV"))
        self.repot_delete.setChecked(delete)
        self.repot_delete_label = switch_row(form, tt("Then delete the MKV"), self.repot_delete)

        def follow(*_):
            kind = self.container.currentData()
            mkv = kind in ("mkv", "mov")  # a Mac's MOV repots too (user 2026-12-02)
            self.repot.setEnabled(mkv)
            self.repot_delete.setEnabled(mkv and self.repot.isChecked())
            if kind == "mov":
                self.repot.setToolTip(tr("Copies the MOV into an MP4 in seconds: same video and sound, no quality change"))
                self.repot_delete_label.setText(tt("Then delete the MOV"))
            else:
                self.repot.setToolTip(tr("Copies the MKV into an MP4 in seconds: same video and sound, no quality change"))
                self.repot_delete_label.setText(tt("Then delete the MKV"))

        self.container.currentIndexChanged.connect(follow)
        self.repot.toggled.connect(follow)
        follow()

        form = self.picture_form
        self.canvas_boxes: dict = {}
        shapes = QHBoxLayout()
        shapes.setSpacing(8)
        for canvas in canvases:
            box = pick_pill(tt(canvas.id.capitalize()))
            box.setToolTip(tr("{width}×{height}", width=canvas.width, height=canvas.height))
            box.setChecked(canvas.id in settings.canvases)
            self.canvas_boxes[canvas.id] = box
            shapes.addWidget(box)
        shapes.addStretch(1)
        if canvases:
            form.addRow(tt("Record"), shapes)
            # (user, 0.7 test build 3) a path saved with nothing ticked records nothing: say so here, as it happens
            self.none_ticked = QLabel(tr("Nothing is ticked: Record won't work on this path until you tick one."))
            self.none_ticked.setWordWrap(True)
            self.none_ticked.setStyleSheet(f"color: {theme.WARN}; font-weight: 700; background: transparent;")
            form.addRow("", self.none_ticked)
            # (Dew's settings review 12-23) what's recorded is kept per path: say which one this is
            self.path_note = QLabel(tr("Kept for each path. This is the {path} path.", path=path) if path else "")
            self.path_note.setWordWrap(True)
            self.path_note.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
            form.addRow("", self.path_note)
            form.setRowVisible(self.path_note, bool(path))

            # (Dew) with Sound Only on, Record records the sound and needs no canvas: no warning then
            self.sound_only_now = settings.sound_only != "off"

            # (Dew) with Sound Only on, Record records the sound and needs no canvas: no warning then
            self.sound_only_now = settings.sound_only != "off"

            def say_none() -> None:
                form.setRowVisible(self.none_ticked, not self.sound_only_now
                                   and not any(b.isChecked() for b in self.canvas_boxes.values()))
            self._say_none = say_none
            for box in self.canvas_boxes.values():
                box.toggled.connect(lambda _=False: say_none())
            say_none()
        self.size_box = QComboBox()
        for short, label in SIZE_LABELS.items():
            self.size_box.addItem(tt(SIZE_SHORT[short]), short)
            self.size_box.setItemData(self.size_box.count() - 1, tr(label), Qt.ItemDataRole.ToolTipRole)
        if self.size_box.findData(settings.short_side) < 0:
            self.size_box.addItem(tr("{short_side}p", short_side=settings.short_side), settings.short_side)
        self.size_box.setCurrentIndex(self.size_box.findData(settings.short_side))
        snug_combo(self.size_box)
        form.addRow(tt("Size"), self.size_box)
        self.bitrate = QSpinBox()
        self.bitrate.setRange(1000, 99000)  # five numbers at most (user 2026-12-03)
        self.bitrate.setSingleStep(1000)
        # kbps beside the box, the number alone inside (user 2026-12-03), so the box stays small
        self.bitrate.setValue(settings.bitrate_kbps)
        snug_number(self.bitrate, "99000")
        self.bitrate.setToolTip(tr("12000 is good for 1080p60. Use 20000 or more for fast games."))
        rate = QHBoxLayout()
        rate.setSpacing(10)
        rate.addWidget(self.bitrate)
        unit = QLabel("kbps")
        unit.setObjectName("unit")
        rate.addWidget(unit)
        rate.addStretch(1)
        form.addRow(tt("Video bitrate"), rate)
        hint = QLabel(tr("12000 is good for 1080p60. Use 20000 or more for fast games."))
        hint.setObjectName("recordHint")
        hint.setStyleSheet(f"color: {theme.TEXT}")  # crisp in both looks (user 2026-12-03: never faded)
        hint.setWordWrap(True)  # longer in Spanish: wraps rather than widen the page past the window
        hint.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)  # a wrapped label's guessed
        # height is taller than its one line: centred, it floated well below its box (user 2026-12-15 "too much space")
        form.addRow("", hint)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Recording folder"), self.folder.text())
        if folder:
            self.folder.setText(folder)

    def follow_sound_only(self, choice: str) -> None:
        """The Where tab's Sound Only changed: the nothing-ticked warning shows only when a picture is recorded."""
        self.sound_only_now = (choice or "off") != "off"
        if hasattr(self, "_say_none"):
            self._say_none()

    def apply_to(self, settings: RecordingSettings, default_folder: str) -> None:
        folder = self.folder.text().strip()
        settings.folder = "" if folder == default_folder else folder
        settings.bitrate_kbps = self.bitrate.value()
        settings.container = self.container.currentData()
        q = QSettings()
        q.setValue(REPOT, self.repot.isChecked())
        q.setValue(REPOT_DELETE, self.repot_delete.isChecked())
        settings.short_side = self.size_box.currentData()
        if self.canvas_boxes:
            ticked = [cid for cid, box in self.canvas_boxes.items() if box.isChecked()]
            if ticked != list(settings.canvases):  # (Dew, 0.7-3: a week-old empty list had no line saying when)
                log.info("recording: canvases to record %s -> %s", ",".join(settings.canvases) or "none",
                         ",".join(ticked) or "none")
            settings.canvases = ticked
