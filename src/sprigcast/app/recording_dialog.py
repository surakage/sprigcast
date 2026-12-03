"""Recording settings page: folder, quality, file type and which canvases to record."""

from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QWidget,
)

from sprigcast.core.systems import is_mac, on_windows
from sprigcast.app import theme
from sprigcast.core.scene import Canvas, RecordingSettings
from sprigcast.core.lang import tr, tt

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

        self.folder = QLineEdit(settings.folder or default_folder)
        browse = QPushButton(tt("Browse…"))
        browse.clicked.connect(self._browse)
        from sprigcast.app.card import snug_combo, snug_number, snug_text

        snug_text(self.folder)  # as long as the folder's name, not the card
        row = QHBoxLayout()
        row.addWidget(self.folder)
        row.addWidget(browse)
        row.addStretch(1)
        form.addRow(tt("Folder"), row)


        self.container = QComboBox()
        for key, label in CONTAINER_LABELS.items():
            if key != "mov" or is_mac():
                self.container.addItem(tr(label), key)
        self.container.setCurrentIndex(max(0, self.container.findData(settings.container)))
        # Its longest name ("MKV (recommended: ...)", longer in Spanish and with Linux's fonts) mustn't widen the
        # page past the window; the list shows it all.
        self.container.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.container.setMinimumContentsLength(24)
        self.container.view().setMinimumWidth(self.container.view().sizeHintForColumn(0) + 24)
        self.container.setFixedWidth(330)  # near the mockup's width; the list shows the long names
        form.addRow(tt("File type"), self.container)
        repot, delete = repot_choice()
        self.repot = QCheckBox(tt("Repot as MP4 when it stops"))
        self.repot.setToolTip(tr("Copies the MKV into an MP4 in seconds: same video and sound, no quality change"))
        self.repot.setChecked(repot)
        form.addRow("", self.repot)
        self.repot_delete = QCheckBox(tt("Then delete the MKV"))
        self.repot_delete.setChecked(delete)
        form.addRow("", self.repot_delete)

        def follow(*_):
            kind = self.container.currentData()
            mkv = kind in ("mkv", "mov")  # a Mac's MOV repots too (user 2026-12-02)
            self.repot.setEnabled(mkv)
            self.repot_delete.setEnabled(mkv and self.repot.isChecked())
            if kind == "mov":
                self.repot.setToolTip(tr("Copies the MOV into an MP4 in seconds: same video and sound, no quality change"))
                self.repot_delete.setText(tr("Then delete the MOV"))
            else:
                self.repot.setToolTip(tr("Copies the MKV into an MP4 in seconds: same video and sound, no quality change"))
                self.repot_delete.setText(tr("Then delete the MKV"))

        self.container.currentIndexChanged.connect(follow)
        self.repot.toggled.connect(follow)
        follow()

        form = self.picture_form
        self.canvas_boxes: dict[str, QCheckBox] = {}
        for i, canvas in enumerate(canvases):
            box = QCheckBox(tt("{value} ({width}×{height})", value=canvas.id.capitalize(), width=canvas.width, height=canvas.height))
            box.setChecked(canvas.id in settings.canvases)
            self.canvas_boxes[canvas.id] = box
            form.addRow((tt("Record") if i == 0 else ""), box)
        self.size = QComboBox()
        for short, label in SIZE_LABELS.items():
            self.size.addItem(tr(label), short)
        if self.size.findData(settings.short_side) < 0:
            self.size.addItem(tr("{short_side}p", short_side=settings.short_side), settings.short_side)
        self.size.setCurrentIndex(self.size.findData(settings.short_side))
        snug_combo(self.size)
        form.addRow(tt("Size"), self.size)
        self.bitrate = QSpinBox()
        self.bitrate.setRange(1000, 99000)  # five numbers at most (user 2026-12-03)
        self.bitrate.setSingleStep(1000)
        self.bitrate.setSuffix(" kbps")
        self.bitrate.setValue(settings.bitrate_kbps)
        snug_number(self.bitrate, "99000 kbps")
        self.bitrate.setToolTip(tr("12000 is good for 1080p60. Use 20000 or more for fast games."))
        form.addRow(tt("Video bitrate"), self.bitrate)
        hint = QLabel(tr("12000 is good for 1080p60. Use 20000 or more for fast games."))
        hint.setObjectName("recordHint")
        hint.setStyleSheet(f"color: {theme.TEXT}")  # crisp in both looks (user 2026-12-03: never faded)
        hint.setWordWrap(True)  # longer in Spanish: wraps rather than widen the page past the window
        form.addRow("", hint)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Recording folder"), self.folder.text())
        if folder:
            self.folder.setText(folder)

    def apply_to(self, settings: RecordingSettings, default_folder: str) -> None:
        folder = self.folder.text().strip()
        settings.folder = "" if folder == default_folder else folder
        settings.bitrate_kbps = self.bitrate.value()
        settings.container = self.container.currentData()
        q = QSettings()
        q.setValue(REPOT, self.repot.isChecked())
        q.setValue(REPOT_DELETE, self.repot_delete.isChecked())
        settings.short_side = self.size.currentData()
        if self.canvas_boxes:
            settings.canvases = [cid for cid, box in self.canvas_boxes.items() if box.isChecked()]
