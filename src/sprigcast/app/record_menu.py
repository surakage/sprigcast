"""The Record button's right-click (Petal's Build pop-ups s16, user OK 2026-12-22 2:56 PM CT).

    RECORD
      ● Record Now                       (or Stop Recording)
      ▭ Record My Screen        Screen and Mic
      ⟲ Save Replay              Last 30 s   (only while clips are ready)
    LAST RECORDING
      [picture]  Today 2:21 PM
                 12:04 · 1.2 GB · MKV
      ▶ Play · ✂ Trim and Export… · ⇄ Repot as MP4 · ▣ Show in Folder
    ───
      ▣ Open Recordings Folder
      ⚙ Recording Settings…

The ≡ menu's File → Recordings entries stay as they are. The last recording is the one saved this run, else the newest
video in the recordings folder; its picture, length and size are read on a worker, so the menu opens at once.
"""

from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidgetAction
from sprigcast.app import icons, theme
from sprigcast.app.menu_look import NOTE, V1Menu, line_icon
from sprigcast.core.lang import tr, tt

VIDEO_TYPES = (".mkv", ".mp4", ".mov", ".flv", ".ts")
THUMB = (112, 63)
LOOK_DEPTH = 2  # the recordings folder and its day folders


def newest_video(folder: Path, skip: tuple = ()) -> Path | None:
    """The newest recording under folder (its day folders too, but not Screenshots or Clips); not those in skip."""
    skip = {os.path.normcase(os.path.abspath(str(p))) for p in skip}
    best, best_time = None, 0.0
    stack = [(folder, 0)]
    while stack:
        here, depth = stack.pop()
        try:
            with os.scandir(here) as found:
                for entry in found:
                    if entry.is_dir(follow_symlinks=False):
                        if depth + 1 < LOOK_DEPTH and entry.name not in ("Screenshots", "Clips"):
                            stack.append((Path(entry.path), depth + 1))
                    elif entry.name.lower().endswith(VIDEO_TYPES):
                        if skip and os.path.normcase(os.path.abspath(entry.path)) in skip:
                            continue  # (being written now)
                        when = entry.stat().st_mtime
                        if when > best_time:
                            best, best_time = Path(entry.path), when
        except OSError:
            continue
    return best


def length_of(path: Path) -> float | None:
    import av

    try:
        with av.open(str(path)) as f:
            if f.duration:
                return f.duration / 1_000_000
            video = next((s for s in f.streams if s.type == "video"), None)
            if video is not None and video.duration and video.time_base:
                return float(video.duration * video.time_base)
    except Exception:  # noqa: BLE001 (a file still being written, or not a video: no length shown)
        return None
    return None


def when_text(stamp: float, now: float | None = None) -> str:
    """Today 2:21 PM, Yesterday 9:05 AM, or Dec 18 2:21 PM."""
    then = datetime.fromtimestamp(stamp)
    today = datetime.fromtimestamp(now if now is not None else time.time()).date()
    clock = then.strftime("%I:%M %p").lstrip("0")
    days = (today - then.date()).days
    if days == 0:
        return tt("Today {time}", time=clock)
    if days == 1:
        return tt("Yesterday {time}", time=clock)
    return f"{then.strftime('%b')} {then.day} {clock}"


def detail_text(path: Path, length: float | None) -> str:
    from sprigcast.app.trim_window import clock
    from sprigcast.output import storage

    parts = [clock(length)] if length else []
    try:
        parts.append(storage.size_text(path.stat().st_size))
    except OSError:
        pass
    parts.append(path.suffix.lstrip(".").upper())
    return " · ".join(parts)


class _Found(QObject):
    done = Signal(object)  # (path, length, picture) or None


class LastCard(QFrame):
    """The last recording: its picture, when, length · size · type."""

    def __init__(self):
        super().__init__()
        self.setObjectName("lastRecording")
        # (0.8 flat, Petal pc-08 set 2) no card: the picture and its words lie on the menu, a line under them
        self.setStyleSheet("#lastRecording { background: transparent; border: none; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(12)
        self.picture = QLabel()
        self.picture.setFixedSize(*THUMB)
        self.picture.setStyleSheet(f"background: {theme.CARD}; border-radius: 6px;")
        row.addWidget(self.picture)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.when = QLabel(tr("Looking…"))
        self.when.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; background: transparent;")
        self.detail = QLabel("")
        self.detail.setStyleSheet(f"color: {theme.MUTED}; font-weight: 700; font-size: 12px; background: transparent;")
        words.addStretch(1)
        words.addWidget(self.when)
        words.addWidget(self.detail)
        words.addStretch(1)
        row.addLayout(words, 1)
        # Dew 0.7-3: the menu takes its width from "Looking…" and the found words came later and were cut
        # ("Press Record and it sh"). Room for the longest words it can show is kept from the start.
        self.when.setMinimumWidth(self._width_of((tr("No Recordings Yet"), tt("Yesterday {time}", time="12:59 PM"),
                                                  "Dec 31 12:59 PM"), 14, 800))
        self.detail.setMinimumWidth(self._width_of((tr("Press Record and it shows here"),
                                                    "12:59:59 · 999.9 GB · MKV"), 12, 700))

    def _width_of(self, texts, pixels: int, weight: int) -> int:
        from PySide6.QtGui import QFont, QFontMetrics

        font = QFont(self.font())
        font.setPixelSize(pixels)
        font.setWeight(QFont.Weight(weight))
        metrics = QFontMetrics(font)
        return max(metrics.horizontalAdvance(t) for t in texts) + 4

    def show_found(self, path: Path | None, length: float | None, picture: QImage | None) -> None:
        if path is None:
            self.when.setText(tr("No Recordings Yet"))
            self.detail.setText(tr("Press Record and it shows here"))
            self._fit_menu()
            return
        try:
            self.when.setText(when_text(path.stat().st_mtime))
        except OSError:
            self.when.setText(path.name)
        self.detail.setText(detail_text(path, length))
        self.setToolTip(str(path))
        self._fit_menu()
        if picture is not None and not picture.isNull():
            ratio = self.devicePixelRatioF()
            fitted = QPixmap.fromImage(picture).scaled(int(THUMB[0] * ratio), int(THUMB[1] * ratio),
                                                       Qt.AspectRatioMode.KeepAspectRatio,
                                                       Qt.TransformationMode.SmoothTransformation)
            fitted.setDevicePixelRatio(ratio)
            self.picture.setPixmap(fitted)
            self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)


    def _fit_menu(self) -> None:
        """Words longer than the room kept (another language, a long size): the open menu grows to fit them and
        moves left if that would take it past the screen's edge."""
        menu = self.window()
        if menu is self or not menu.isVisible():
            return
        more = self.sizeHint().width() - self.width()
        if more <= 0:
            return
        geo = menu.geometry()
        geo.setWidth(geo.width() + more)
        screen = menu.screen().availableGeometry() if menu.screen() is not None else None
        if screen is not None and geo.right() > screen.right():
            geo.moveRight(screen.right())
        menu.setGeometry(geo)


def fill(window, menu: V1Menu) -> dict:
    """Fill the Record button's menu. Returns its parts (for tests and the shot tool)."""
    from sprigcast.app import notice

    menu.setToolTipsVisible(True)
    if hasattr(menu, "set_flat"):
        menu.set_flat()
    parts: dict = {}
    menu.heading(tr("Record"))
    recording = window.recording is not None
    now = menu.addAction(icons.icon("record", theme.BAD, 17), tt("Stop Recording") if recording else tt("Record Now"))
    now.triggered.connect(window._on_record_clicked)
    parts["now"] = now
    screen_on = getattr(window, "_screen_session", None) is not None
    screen = menu.addAction(line_icon("monitor"), tt("Stop Recording My Screen") if screen_on else tt("Record My Screen"))
    screen.setProperty(NOTE, tt("Screen and Mic"))
    screen.setToolTip(tr("Your main screen and your mic, with your recording settings. Your garden stays as it is."))
    screen.triggered.connect(lambda: window._record_my_screen_clicked())
    window.screen_record_action = screen  # (its name follows a screen recording, _name_screen_record)
    parts["screen"] = screen
    if getattr(window, "replay", None) is not None:  # only while clips are ready: otherwise it can't save anything
        replay = menu.addAction(line_icon("replay"), tt("Save Replay"))
        replay.setProperty(NOTE, tr("Last {n} s", n=window.collection.recording.replay_seconds))
        replay.triggered.connect(lambda: window._save_replay())
        parts["replay"] = replay
    menu.heading(tr("Last Recording"))
    card = LastCard()
    room = QFrame()  # the card sits inside the menu's own edge, as its rows do
    room.setStyleSheet("background: transparent;")
    pad = QVBoxLayout(room)
    pad.setContentsMargins(0, 0, 0, 0)
    pad.addWidget(card)
    holder = QWidgetAction(menu)
    holder.setDefaultWidget(room)
    menu.addAction(holder)
    menu.addSeparator()
    parts["card"] = card
    play = menu.addAction(line_icon("play"), tt("Play"))
    trim = menu.addAction(line_icon("pack:clip"), tt("Trim and Export…"))
    repot = menu.addAction(line_icon("fade"), tt("Repot as MP4"))
    repot.setProperty(NOTE, tt("Same Quality"))
    repot.setToolTip(tr("Copies it into an MP4 beside it, without encoding again"))
    show = menu.addAction(line_icon("folder"), tt(notice.reveal_label()))
    for act in (play, trim, repot, show):
        act.setEnabled(False)
    parts.update(play=play, trim=trim, repot=repot, show=show)
    menu.addSeparator()
    # (Settings 0.8, Dew's check) an older file: Trim and Export… or Repot as MP4…, picked next (Repot waits while
    # recording: it copies the file the encoder may still be writing to the same disk)
    other = menu.addMenu(line_icon("film"), tt("Another Recording…"))
    other_trim = other.addAction(line_icon("pack:clip"), tt("Trim and Export…"))
    other_trim.triggered.connect(lambda: QTimer.singleShot(0, window, window._ask_trim))
    other_repot = other.addAction(line_icon("fade"), tt("Repot as MP4…"))
    other_repot.setEnabled(not recording)
    if recording:
        other_repot.setToolTip(tr("After the recording stops"))
    other_repot.triggered.connect(lambda: QTimer.singleShot(0, window, window._ask_repot))
    parts.update(other=other, other_trim=other_trim, other_repot=other_repot)
    menu.addAction(line_icon("folder"), tt("Open Recordings Folder")).triggered.connect(window._open_recordings_folder)
    settings = menu.addAction(line_icon("gear"), tt("Recording Settings…"))
    settings.triggered.connect(lambda: QTimer.singleShot(0, window,
                                                         lambda: window._open_settings("Recording/What to Record")))

    def found(result) -> None:
        from shiboken6 import isValid

        if not isValid(card):
            return
        path, length, picture = result if result else (None, None, None)
        card.show_found(path, length, picture)
        parts["path"] = path
        if path is None:
            return
        play.setEnabled(True)
        play.triggered.connect(lambda: notice.open_file(path))
        trim.setEnabled(True)
        trim.triggered.connect(lambda: QTimer.singleShot(0, window, lambda: open_trim(window, path, length)))
        repot.setEnabled(path.suffix.lower() != ".mp4" and window.recording is None)
        repot.triggered.connect(lambda: window.repot([path]))
        show.setEnabled(True)
        show.triggered.connect(lambda: notice.reveal(path))
        menu.adjustSize()

    signal = _Found(menu)
    signal.done.connect(found, Qt.ConnectionType.QueuedConnection)
    parts["signal"] = signal
    last = getattr(window, "last_recording", None)
    folder = window._recordings_folder()
    writing = [Path(p) for p in window.recording.paths] if window.recording is not None else []

    def look():
        from sprigcast.app.trim_window import frame_at

        path = Path(last) if last is not None and Path(last).exists() else None
        if path is None or path in writing:
            # (Dew, 0.7 build 5 PC: "No Recordings Yet" during the run's first recording, with older files there)
            # the one being written now is not done yet: the newest finished one shows instead
            path = newest_video(folder, tuple(writing))
        if path is None:
            signal.done.emit(None)
            return
        length = length_of(path)
        signal.done.emit((path, length, frame_at(path, min(2.0, (length or 0) / 3), (THUMB[0] * 2, THUMB[1] * 2))))

    from sprigcast.core import workers

    workers.run(look, name="last recording")
    return parts


def open_trim(window, path: Path, length: float | None):
    from sprigcast.app.modal import modal
    from sprigcast.app.trim_window import TrimWindow

    card = TrimWindow(path, window, length=length)
    modal(card)
    return card
