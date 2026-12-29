"""Recording settings page: folder, quality, file type and which canvases to record."""

from __future__ import annotations

import logging

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLineEdit,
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
    """A choice that is on or off (Record: Horizontal / Vertical): a small pill, lit when on. Any number can be on."""
    from PySide6.QtWidgets import QPushButton

    pill = QPushButton(text)
    pill.setCheckable(True)
    pill.setCursor(Qt.CursorShape.PointingHandCursor)
    # (Dew's settings review 12-23) picked and not picked differed by a thin edge only: the same filled silver pick
    # as Sound Tracks and every other "where you are" choice
    # and (12-29) not picked is a dark chip with a thin edge, never a raised button
    pill.setStyleSheet(f"QPushButton {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; border: 1px solid"
                       f" {theme.FIELD_EDGE}; border-radius: 15px; padding: 5px 13px; min-height: 18px;"
                       f" font-size: 13px; font-weight: 700; }} QPushButton:hover {{ background: {theme.RAISED}; }}"
                       f" QPushButton:disabled {{ color: {theme.MUTED}; }}" + theme.pick_checked("QPushButton"))
    from sprigcast.app.segmented import room_for_bold

    room_for_bold(pill)
    return pill


def repot_choice() -> tuple[bool, bool]:
    """(repot each MKV recording as an MP4 when it stops, delete the MKV afterwards)."""
    q = QSettings()
    return q.value(REPOT, False, type=bool), q.value(REPOT_DELETE, False, type=bool)


class RecordingPage(QWidget):
    """Recording's everyday cards: What Gets Recorded, Files and Picture (what_card, files_card, picture_card). The page
    (recording_cards.py) puts its own lines among them; on its own this holds them one under the other."""

    def __init__(
        self,
        settings: RecordingSettings,
        default_folder: str,
        canvases: list[Canvas] = (),
        parent: QWidget | None = None,
        path: str = "",
    ):
        """path: the path these are for, when there's more than one."""
        from PySide6.QtWidgets import QVBoxLayout

        from sprigcast.app.card import snug_combo
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.settings_cards import SetCard, held, line, number

        super().__init__(parent)
        own = QVBoxLayout(self)
        own.setContentsMargins(0, 0, 0, 0)
        # (user, 0.7: what's recorded is kept for each path: say which one this is)
        self.what_card = SetCard("record", "What gets recorded", tr("On the {path} path", path=path) if path else "")
        self.files_card, self.picture_card = SetCard("film", "Files"), SetCard("monitor", "Picture")
        for card in (self.what_card, self.files_card, self.picture_card):
            own.addWidget(card)
        self.folder = QLineEdit(settings.folder or default_folder, self)  # Saved To's Change sets it
        self.folder.hide()

        self.container = QComboBox()
        for key, label in CONTAINER_LABELS.items():
            if key != "mov" or is_mac():
                self.container.addItem(CONTAINER_SHORT[key], key)
                self.container.setItemData(self.container.count() - 1, tr(label), Qt.ItemDataRole.ToolTipRole)
        self.container.setCurrentIndex(max(0, self.container.findData(settings.container)))
        self.container.setToolTip(tr(CONTAINER_LABELS["mkv"]))
        self.container.currentIndexChanged.connect(
            lambda i: self.container.setToolTip(self.container.itemData(i, Qt.ItemDataRole.ToolTipRole) or ""))
        snug_combo(self.container, 80)
        repot, delete = repot_choice()
        self.repot = Switch()
        self.repot.setChecked(repot)
        self.repot_delete = Switch()
        self.repot_delete.setChecked(delete)
        self.repot_row = line("Repot as MP4", self.repot)
        self.repot_delete_row = line("Then delete the MKV", self.repot_delete)
        self.files_card.add(line("File type", self.container), self.repot_row, self.repot_delete_row)

        def follow(*_):
            kind = self.container.currentData()
            again = kind in ("mkv", "mov")  # a Mac's MOV repots too (user 2026-12-02)
            self.repot_row.setEnabled(again)
            self.repot_delete_row.setVisible(again and self.repot.isChecked())
            tip = tr("Copies the MOV into an MP4 in seconds: same video and sound, no quality change") if kind == "mov" \
                else tr("Copies the MKV into an MP4 in seconds: same video and sound, no quality change")
            self.repot.setToolTip(tip)
            self.repot_row.setToolTip(tip)
            self.repot_delete_row.label.setText(tt("Then delete the MOV") if kind == "mov" else tt("Then delete the MKV"))
            self.repot_delete.setAccessibleName(self.repot_delete_row.label.text())

        self.container.currentIndexChanged.connect(follow)
        self.repot.toggled.connect(follow)
        follow()

        self.canvas_boxes: dict = {}
        self.sound_only_now = settings.sound_only != "off"
        for canvas in canvases:
            box = pick_pill(tt(canvas.id.capitalize()))
            box.setToolTip(tr("{width}×{height}", width=canvas.width, height=canvas.height))
            box.setChecked(canvas.id in settings.canvases)
            box.toggled.connect(lambda _=False: self._say_none())
            self.canvas_boxes[canvas.id] = box
        self.canvases_row = line("Canvases", held(*self.canvas_boxes.values(), gap=6))
        self._say_none()
        if canvases:
            self.what_card.add(self.canvases_row)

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
        self.bitrate = number(settings.bitrate_kbps, 1000, 99000, "Bitrate", 74)  # (five numbers at most)
        self.bitrate_row = line("Bitrate", held(self.bitrate, tr("kbps")))
        self.picture_card.add(line("Size", self.size_box), self.bitrate_row)
        self.size_box.currentIndexChanged.connect(self._say_good_kbps)
        self._say_good_kbps()

    def _say_none(self) -> None:
        """(user, 0.7 test build 3) a path saved with nothing ticked records nothing: say so here, as it happens. With
        Sound Only on, Record needs no canvas (Dew)."""
        none = bool(self.canvas_boxes) and not self.sound_only_now \
            and not any(box.isChecked() for box in self.canvas_boxes.values())
        self.canvases_row.set_sub(tr("Record won't work until you pick one") if none else "", need=none)

    def _say_good_kbps(self, *_):
        """The bitrate's tip for the size picked and the canvases' fps (it was always "1080p60", user 12-23)."""
        short = self.size_box.currentData() or self._canvas_short or 1080
        short = min(short, self._canvas_short) if self._canvas_short else short
        good, fast = good_kbps(short, self._fps)
        text = tr("For {short}p at {fps} fps, {good} is a good start. Fast games look better at {fast} or more.",
                  short=short, fps=self._fps, good=good, fast=fast)
        self.bitrate.setToolTip(text)
        self.bitrate_row.setToolTip(text)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Recording folder"), self.folder.text())
        if folder:
            self.folder.setText(folder)

    def follow_sound_only(self, choice: str) -> None:
        """Sound Only changed: the nothing-ticked warning shows only when a picture is recorded."""
        self.sound_only_now = (choice or "off") != "off"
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
