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
SIZE_SHORT = {None: "Same as each canvas", 1080: "1080p", 720: "720p"}
CONTAINER_SHORT = {"mkv": "MKV", "mp4": "MP4", "mov": "MOV"}
SIZE_LABELS = {
    None: "Each canvas's own output size",
    1080: "1080p at most",
    720: "720p (lighter: for slower PCs)",
}
CONTAINER_LABELS = {
    "mkv": on_windows("MKV (recommended: still plays if SprigCast or Windows crashes)",
                      "MKV (recommended: still plays if SprigCast or the computer crashes)"),
    "mp4": "MP4 (plays everywhere, but the file is lost if recording is cut off)",
    "mov": "MOV (Apple's QuickTime: for Final Cut and iMovie, ProRes too)",  # a Mac only (user 2026-12-02)
}
# A good video bitrate (kbps) for a short side at 30 fps; 60 fps takes half as much again, fast games more.
GOOD_KBPS_30 = ((480, 2500), (720, 5000), (1080, 8000), (1440, 14000), (2160, 30000))


def good_kbps(short: int, fps: int) -> tuple[int, int]:
    """(a good start, for fast games) at this short side and fps: 1080p60 is 12000 and 20000, as before."""
    base = next((k for side, k in GOOD_KBPS_30 if short <= side), GOOD_KBPS_30[-1][1])
    if fps > 30:
        base = base * 3 // 2
    fast = round(base * 5 / 3 / 1000) * 1000
    return base, max(fast, base + 1000)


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
        # (Settings 0.8) What Gets Recorded comes first on Recording › Record: the canvases, then the sound
        self.what_card = QGroupBox(tt("What gets recorded"))
        self.files_form, self.picture_form = QFormLayout(self.files_card), QFormLayout(self.picture_card)
        self.what_form = QFormLayout(self.what_card)
        for card, each in ((self.what_card, self.what_form), (self.files_card, self.files_form),
                           (self.picture_card, self.picture_form)):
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
        # (Petal 12-23) the box fills its row and Browse sits at the end: snug to the name, a short path left the
        # row half empty at 1024
        self.folder.setMinimumWidth(160)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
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

        form = self.what_form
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
            form.addRow(tt("Canvases"), shapes)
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

            def say_none() -> None:  # (its own form: `form` is the Picture card's by the time this runs)
                self.what_form.setRowVisible(self.none_ticked, not self.sound_only_now
                                   and not any(b.isChecked() for b in self.canvas_boxes.values()))
            self._say_none = say_none
            for box in self.canvas_boxes.values():
                box.toggled.connect(lambda _=False: say_none())
            say_none()
        form = self.picture_form
        self.size_box = QComboBox()
        # (user 12-23 "the options in quality does not truly support the settings") only sizes that change
        # something: 1080p and 720p show when they're smaller than a canvas; the canvases' real sizes are the tip
        outs = [c.output_size() for c in canvases]
        self._canvas_short = max((min(w, h) for w, h in outs), default=0)
        self._fps = max((c.fps for c in canvases), default=60)
        sizes = " · ".join(dict.fromkeys(f"{w}x{h}" for w, h in outs))
        for short, label in SIZE_LABELS.items():
            if short and self._canvas_short and short >= self._canvas_short:
                continue  # not smaller than any canvas: it would record the same as Same as Each Canvas
            self.size_box.addItem(tt(SIZE_SHORT[short]), short)
            tip = tr(label) + (f" ({sizes})" if short is None and sizes else "")
            self.size_box.setItemData(self.size_box.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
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
        rate = QHBoxLayout()
        rate.setSpacing(10)
        rate.addWidget(self.bitrate)
        unit = QLabel("kbps")
        unit.setObjectName("unit")
        rate.addWidget(unit)
        rate.addStretch(1)
        form.addRow(tt("Video bitrate"), rate)
        hint = QLabel()
        self.bitrate_hint = hint
        hint.setObjectName("recordHint")
        hint.setStyleSheet(f"color: {theme.TEXT}")  # crisp in both looks (user 2026-12-03: never faded)
        hint.setWordWrap(True)  # longer in Spanish: wraps rather than widen the page past the window
        hint.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)  # a wrapped label's guessed
        # height is taller than its one line: centred, it floated well below its box (user 2026-12-15 "too much space")
        form.addRow(hint)  # spanning: the same left edge as every hint on the page (Petal 12-23)
        self.size_box.currentIndexChanged.connect(self._say_good_kbps)
        self._say_good_kbps()

    def _say_good_kbps(self, *_):
        """The bitrate hint for the size picked and the canvases' fps (it was always "1080p60", user 12-23)."""
        short = self.size_box.currentData() or self._canvas_short or 1080
        short = min(short, self._canvas_short) if self._canvas_short else short
        good, fast = good_kbps(short, self._fps)
        text = tr("For {short}p at {fps} fps, {good} is a good start. Fast games look better at {fast} or more.",
                  short=short, fps=self._fps, good=good, fast=fast)
        self.bitrate_hint.setText(text)
        self.bitrate.setToolTip(text)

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
