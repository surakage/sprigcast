"""File > Recordings > Trim and Export (C1, creator list 2026-12-09): cut the start and end off a recording or a
replay and save it as an MP4, as it is or cropped to vertical for Shorts, Reels and TikTok.

The cutting is Root's sprigcast.output.trim: "As Recorded" copies without re-encoding (seconds, no CPU), "Vertical"
makes a 720x1280 clip on a worker: Full Screen, or a round or square facecam over it (app/vertical_layout.py). This
window picks the times, the shape and the layout, shows the picture at the start (one frame, read on a worker when a
slider is let go), and reports progress.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSlider, QWidget

from sprigcast.app import pop_look, theme
from sprigcast.app.card import CardDialog, field_label
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PICTURE = (320, 180)
POLL_MS = 200
VIDEOS = "Videos (*.mp4 *.mkv *.mov *.flv *.ts);;All files (*)"


def clock(seconds: float) -> str:
    """0:07, 12:30, 1:02:03."""
    whole = max(0, int(round(seconds)))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def frame_at(src: Path, seconds: float, size: tuple[int, int] = PICTURE) -> QImage | None:
    """The picture at `seconds` (the first frame from the keyframe before it), fitted into size. None if unreadable.
    Run on a worker: it opens and decodes the file."""
    import av

    try:
        with av.open(str(src)) as f:
            video = next((s for s in f.streams if s.type == "video"), None)
            if video is None:
                return None
            f.seek(int(max(0.0, seconds) * 1_000_000), any_frame=False, backward=True)
            for frame in f.decode(video):
                picture = frame.to_ndarray(format="rgb24")
                h, w = picture.shape[:2]
                image = QImage(picture.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
                return image.scaled(*size, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
    except Exception:  # noqa: BLE001 - a picture we can't read: the window works without it
        log.debug("trim: no picture at %.1f s in %s", seconds, src, exc_info=True)
    return None


class TrimPicture(QLabel):
    """The picture at the start (As Recorded; Vertical shows it in the layout editor with its boxes)."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(*PICTURE)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(f"background: {theme.RAISED}; border-radius: 12px; color: {theme.LABEL};")
        self.image: QImage | None = None

    def show_image(self, image: QImage | None) -> None:
        self.image = image
        self.setText("" if image is not None else tr("No picture"))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.image is None:
            super().paintEvent(event)
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pic = QPixmap.fromImage(self.image)
        x = (self.width() - pic.width()) / 2
        y = (self.height() - pic.height()) / 2
        p.drawPixmap(int(x), int(y), pic)
        p.end()


def _slider(most: int) -> QSlider:
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(0, most)
    slider.setCursor(Qt.CursorShape.PointingHandCursor)
    return slider


class TrimWindow(CardDialog):
    """Start, End, the shape (and the layout for Vertical), then Export."""

    def __init__(self, src: Path, parent: QWidget | None = None, length: float | None = None):
        from sprigcast.app.segmented import Segmented
        from sprigcast.output import trim

        super().__init__(tt("Trim and Export"), parent, width=620)
        self.add_close()
        self.src = Path(src)
        self.length = trim.duration(self.src) if length is None else float(length)
        self._job = None
        self._picture_job = None
        self._stop = False
        self._share = 0.0
        self.made: Path | None = None
        self.body.addWidget(pop_look.text(self.src.name, pop_look.NAME, wrap=False))
        self.picture = TrimPicture()
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.picture)
        row.addStretch(1)
        self.body.addLayout(row)
        most = max(1, int(self.length))
        self.start_slider, self.start_words = _slider(most), QLabel()
        self.end_slider, self.end_words = _slider(most), QLabel()
        self.end_slider.setValue(most)
        for name, slider, words in (("Start", self.start_slider, self.start_words),
                                    ("End", self.end_slider, self.end_words)):
            line = QHBoxLayout()
            line.setSpacing(10)
            label = field_label(name)
            label.setFixedWidth(44)
            line.addWidget(label)
            line.addWidget(slider, 1)
            words.setStyleSheet(pop_look.NAME)
            words.setFixedWidth(64)
            words.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            line.addWidget(words)
            self.body.addLayout(line)
            slider.valueChanged.connect(self._times_changed)
        self.start_slider.sliderReleased.connect(self._read_picture)
        self.length_words = pop_look.text("", pop_look.NOTE, wrap=False)
        self.body.addWidget(self.length_words)
        # (user 2026-12-10 "like a lightweight Shorts/TikTok creator") Full Screen, Round Cam or Square Cam, with the
        # game and the cam moved and resized by hand; the Layout pick sits beside Shape so the window fits 768 tall
        from sprigcast.app.vertical_layout import LayoutEditor

        self.layout_editor = LayoutEditor(own_kind_row=False)
        self.layout_editor.hide()
        self.shape = Segmented([("horizontal", tr("As Recorded")), ("vertical", tr("Vertical 9:16"))], "horizontal")
        self.shape.picked.connect(self._shape_picked)
        self.layout_label = field_label("Layout")
        picks = QGridLayout()
        picks.setHorizontalSpacing(16)
        picks.setVerticalSpacing(6)
        picks.addWidget(field_label("Shape"), 0, 0)
        picks.addWidget(self.layout_label, 0, 1)
        picks.addWidget(self.shape, 1, 0)
        picks.addWidget(self.layout_editor.kind, 1, 1)
        picks.setColumnStretch(2, 1)
        self.body.addLayout(picks)
        self.body.addWidget(self.layout_editor)
        self.shape_note = pop_look.text("", pop_look.NOTE)
        self.body.addWidget(self.shape_note)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        self.body.addWidget(self.progress)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.export_button = pop_look.button("Export", pop_look.GO_PILL)
        self.export_button.clicked.connect(self._export_or_stop)
        buttons.addWidget(self.export_button)
        self.body.addLayout(buttons)
        self._poll = QTimer(self, interval=POLL_MS)
        self._poll.timeout.connect(self._check_job)
        self._shape_picked("horizontal")
        self._times_changed()
        self._read_picture()

    # Picking -------------------------------------------------------------------------------------------------

    def times(self) -> tuple[float, float]:
        start, end = float(self.start_slider.value()), float(self.end_slider.value())
        if end >= self.length - 0.5:
            end = self.length  # the slider's last step is the very end, not a second short of it
        return start, end

    def _times_changed(self) -> None:
        start, end = self.times()
        self.start_words.setText(clock(start))
        self.end_words.setText(clock(end))
        ok = end > start
        self.length_words.setText(tr("Clip: {length}", length=clock(end - start)) if ok else
                                  tr("The end must come after the start"))
        self.export_button.setEnabled(ok or self._job is not None)

    def _shape_picked(self, shape) -> None:
        vertical = shape == "vertical"
        for part in (self.layout_editor, self.layout_label, self.layout_editor.kind):
            part.setVisible(vertical)
        self.picture.setVisible(not vertical)  # the editor shows the picture with its boxes instead
        self.shape_note.setText(tr("Made at 720x1280 for Shorts, Reels and TikTok. Takes about as long as the clip.")
                                if vertical else tr("Copied as it is: ready in seconds, no work for your PC. It may "
                                                     "start a second or two early (at the nearest keyframe)."))

    def _read_picture(self) -> None:
        from sprigcast.core import workers

        start = self.times()[0]
        self._picture_job = workers.run(frame_at, self.src, start, (640, 360), name="trim-picture")
        QTimer.singleShot(50, self, self._picture_ready)

    def _picture_ready(self) -> None:
        job = self._picture_job
        if job is None:
            return
        if not job.done():
            QTimer.singleShot(50, self, self._picture_ready)
            return
        self._picture_job = None
        image = None if job.exception() else job.result()
        self.picture.show_image(None if image is None else image.scaled(
            *PICTURE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.layout_editor.set_image(image)

    # Exporting -----------------------------------------------------------------------------------------------

    def _export_or_stop(self) -> None:
        if self._job is not None:
            self._stop = True
            self.export_button.setEnabled(False)
            return
        from sprigcast.core import workers
        from sprigcast.output import trim

        start, end = self.times()
        self._stop, self._share = False, 0.0

        def progress(share: float) -> None:
            self._share = share

        cancel = lambda: self._stop  # noqa: E731
        if self.shape.value() == "vertical":
            layout = self.layout_editor.layout_dict()
            self._job = workers.run(lambda: trim.trim_vertical(self.src, start, end, progress=progress, cancel=cancel,
                                                               layout=layout), name="trim")
        else:
            self._job = workers.run(lambda: trim.trim_copy(self.src, start, end, progress=progress, cancel=cancel),
                                    name="trim")
        self.export_button.setText(tt("Stop"))
        self.export_button.setStyleSheet(pop_look.CLOSE_PILL)
        for part in (self.start_slider, self.end_slider, self.shape, self.layout_editor):
            part.setEnabled(False)
        self.progress.setValue(0)
        self.progress.show()
        self._poll.start()

    def _check_job(self) -> None:
        job = self._job
        if job is None:
            return
        self.progress.setValue(int(self._share * 100))
        if not job.done():
            return
        self._poll.stop()
        self._job = None
        from sprigcast.output import trim

        error = job.exception()
        if error is None:
            self.made = job.result()
            self._saved(self.made)
            self.accept()
            return
        self.progress.hide()
        self.export_button.setText(tt("Export"))
        self.export_button.setStyleSheet(pop_look.GO_PILL)
        self.export_button.setEnabled(True)
        for part in (self.start_slider, self.end_slider, self.shape, self.layout_editor):
            part.setEnabled(True)
        if not isinstance(error, trim.Cancelled):
            self.shape_note.setText(tr("Couldn't export: {why}", why=str(error) or type(error).__name__))
            self.shape_note.setStyleSheet(pop_look.NOTE.replace(f"color: {theme.LABEL}", f"color: {theme.WARN}"))

    def _saved(self, made: Path) -> None:
        window = self.parent()
        note = getattr(window, "_saved_note", None)
        if note is not None:
            note(tr("Clip saved"), file=str(made))

    def reject(self) -> None:
        if self._job is not None:  # closing while it works stops it (the part-made file is removed)
            self._stop = True
        super().reject()


def ask_trim(window, folder: Path) -> TrimWindow | None:
    """File > Recordings > Trim and Export: pick a recording or replay, then the trim window."""
    from PySide6.QtWidgets import QFileDialog

    from sprigcast.app.modal import modal

    path, _ = QFileDialog.getOpenFileName(window, tt("Trim and Export"), str(folder), VIDEOS)
    if not path:
        return None
    card = TrimWindow(Path(path), window)
    modal(card)
    return card
