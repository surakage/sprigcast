"""Tools → Sound (0.7, mockup sound-*.png): everything about sound in one window. Devices (mic, desktop sound, push to
talk), App Split (apps in channels) and Loudness (the meter), then All Sounds, Ducking and Tracks, which used to sit in
Settings. It took the place of Settings → Sound, Tools → Audio Split and Tools → Loudness Meter.

Every change saves by itself a moment later; Done closes."""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QGroupBox, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.rail_window import RULE, RailWindow
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

SAVE_AFTER_MS = 200  # after the last change (a slider moving sends the sound along meanwhile)
# Names these pages had when they were in Settings, and the ones help pages and links use
OLD_NAMES = {"sounds": "sounds", "advanced audio": "sounds", "all sounds": "sounds", "app split": "split",
             "audio split": "split", "audio-split": "split", "loudness meter": "loudness", "mic": "devices"}


class SoundWindow(RailWindow):
    TITLE = "Sound"
    ICON = "mixer"
    LEAST = (940, 560)  # (user 12-27 size limits) All Sounds' table stays whole beside the rail's icons
    COMPACT_BELOW = 1080  # App Split's four cards fit beside the rail, or beside its icons
    PAGES = (("devices", "Devices", "mic"), ("split", "App Split", "appsound"), ("loudness", "Loudness", "speaker"), RULE,
             ("sounds", "All Sounds", "mixer"), ("ducking", "Ducking", "chat"), ("tracks", "Tracks", "layers"))
    PARTS = {"devices": "Devices", "sounds": "Sounds", "ducking": "Ducking", "tracks": "Tracks"}  # AudioPage's

    def __init__(self, collection, page: str = "devices", parent: QWidget | None = None, *, devices=None, levels=None,
                 mixer=None, streaming: bool = False, recording: bool = False, changed=None, moving=None,
                 running=None, inputs=None, keep_open=None, on_ducking=None):
        """devices: {"audio_input": [...], "audio_output": [...]}, or a Future of that. changed(): saves the garden
        and hands it to the engine; moving(): only the second, for a slider on its way. keep_open(): the meter in a
        window that stays."""
        self.collection = collection
        self.streaming, self.recording = streaming, recording
        self._devices, self._levels, self._mixer = devices or {}, levels, mixer
        self.changed = changed or (lambda: None)
        self.moving = moving or self.changed
        self._running, self._inputs, self._keep_open = running, inputs, keep_open
        self._on_ducking = on_ducking  # opens the Ducking window (More…) over a page
        self._parts: dict[str, QWidget] = {}  # the AudioPages made so far, by page
        self._save = None
        page = page.lower()
        super().__init__(OLD_NAMES.get(page, page) or "devices", parent)
        self._save = QTimer(self)
        self._save.setSingleShot(True)
        self._save.setInterval(SAVE_AFTER_MS)
        self._save.timeout.connect(self._keep)

    # Pages ---------------------------------------------------------------------------------------------------

    def _sound_page(self, key: str) -> QWidget:
        """One of AudioPage's parts, on its own page."""
        from sprigcast.app.audio_page import AudioPage
        from sprigcast.app.settings_window import _DeviceScan, _page, _scrolled

        self._keep_now()  # what another page has set, so this one starts from it
        part = self.PARTS[key]
        page = AudioPage(self.collection, _DeviceScan(self._devices), recording=self.recording,
                         streaming=self.streaming, first=part, levels=self._levels if key == "devices" else None,
                         only=True)
        page.on_change = self._soon
        page.on_ducking = self._on_ducking
        self._parts[key] = page
        holder = _page(stretch=False)  # (the page has its own room below)
        holder.layout().insertWidget(0, page)
        return _scrolled(holder)

    def page_devices(self) -> QWidget:
        return self._sound_page("devices")

    def page_sounds(self) -> QWidget:
        return self._sound_page("sounds")

    def page_ducking(self) -> QWidget:
        return self._sound_page("ducking")

    def page_tracks(self) -> QWidget:
        return self._sound_page("tracks")

    def page_split(self) -> QWidget:
        from sprigcast.app.app_split_page import AppSplitPage
        from sprigcast.app.settings_window import _scrolled

        self.split = AppSplitPage(self.collection, changed=self.changed, moving=self.moving, running=self._running,
                                  inputs=self._inputs)
        return _scrolled(self.split)

    @property
    def strips(self) -> dict:
        """App Split's channels (Pip's tour points at the first)."""
        split = self.__dict__.get("split")
        return split.strips if split is not None else {}

    def page_loudness(self) -> QWidget:
        from sprigcast.app.loudness_window import LoudnessPanel
        from sprigcast.app.settings_window import _page, _scrolled, fill_down

        card = QGroupBox()  # (0.8 flat, Petal pc-08 set 16) lined rows; the rail names the page
        card.setObjectName("bareGroup")
        card.setStyleSheet("QGroupBox#bareGroup { border: none; margin-top: 0px; padding-top: 0px; }")
        box = QVBoxLayout(card)
        box.setContentsMargins(0, 0, 0, 0)
        self.loudness = LoudnessPanel(self._mixer, flat=True)
        box.addWidget(self.loudness)
        if self._keep_open is not None:
            keep = QPushButton(tt("Keep Open"))
            keep.setStyleSheet(theme.SMALL_PILL_STYLE + theme.INFO_COLORS)
            keep.setCursor(Qt.CursorShape.PointingHandCursor)
            keep.setAutoDefault(False)
            keep.setToolTip(tr("Closes this and leaves the meter open in a small window beside SprigCast while you talk"))
            keep.clicked.connect(self._keep_meter_open)
            self.loudness.buttons.addWidget(keep)
        fill_down(card)
        return _scrolled(_page(card, stretch=False))

    def _keep_meter_open(self) -> None:
        after = self._keep_open
        self.accept()
        QTimer.singleShot(0, after)

    def page_shown(self, key: str) -> None:
        """A page that was made before shows what the others changed since."""
        holder = self._built.get(key)
        part = self._parts.get(key)
        if part is not None and part.stale:
            layout = self._holders[key].layout()
            del self._parts[key]
            layout.removeWidget(holder)
            holder.hide()
            holder.deleteLater()
            del self._built[key]
            self.ensure(key)

    # Saving ----------------------------------------------------------------------------------------------------

    def _soon(self) -> None:
        if self._save is not None:
            self._save.start()

    def _keep(self) -> None:
        """What's set so far, into the garden. A slider still held only sends the sound along; the garden is saved
        once it's let go."""
        self._save.stop()
        for page in self._parts.values():
            if page.touched:
                page.apply_to(self.collection, recording=self.recording, now=True)
        held = QApplication.mouseButtons() != Qt.MouseButton.NoButton
        for page in self._parts.values():
            page.touched = page.touched and held
        if held:
            self.moving()
            self._save.start()
            return
        self.changed()

    def _keep_now(self) -> None:
        if self._save is not None and self._save.isActive():
            self._keep()

    def done(self, result: int) -> None:
        """Closed: what's still on its way is saved, and a device set to None leaves the garden."""
        from sprigcast.app.audio_page import NO_DEVICE

        waiting = self._save is not None and self._save.isActive()
        if self._save is not None:
            self._save.stop()
        for page in self._parts.values():
            leaving = any(c.currentData() == NO_DEVICE for c in page.device_combos.values())
            if page.touched or leaving:
                page.apply_to(self.collection, recording=self.recording, leaving=True, now=True)
                waiting = True
        split = self.__dict__.get("split")
        if split is not None:
            split.drag_done()
        if waiting:
            self.changed()
        super().done(result)


def open_sound(window, page: str = "devices", parent: QWidget | None = None) -> SoundWindow:
    """From the main window (parent: Settings, when it's opened from there)."""
    import sys

    from sprigcast.app.loudness_window import keep_open
    from sprigcast.app.modal import modal
    from sprigcast.core import workers
    from sprigcast.sources.app_audio import apps_to_pick
    from sprigcast.sources.audio import list_audio_devices

    def scan() -> dict[str, list[str]]:  # restarts PortAudio (a few hundred ms on Windows): on a worker
        found = {"audio_input": [d.name for d in list_audio_devices(loopback=False)],
                 "audio_output": [d.name for d in list_audio_devices(loopback=True, rescan=False)]}  # one rescan
        if sys.platform != "win32":  # a Mac's or Linux's speakers aren't its desktop sound list: Listen through
            from sprigcast.sources.audio import list_playback_devices

            found["playback"] = list_playback_devices()
        return found

    def changed() -> None:
        window._changed()
        window._refresh_audio_soon()

    def moving() -> None:
        window._changed(save=False)  # the engine gets the newest garden at most once a frame; saved on let go

    clips = window._clip_key()
    card = SoundWindow(window.collection, page, parent or window, devices=workers.run(scan, name="sound-devices"),
                       levels=lambda: window._last_levels, mixer=getattr(window.engine, "mixer", None),
                       streaming=window.streaming is not None, recording=window.recording is not None,
                       changed=changed, moving=moving, running=lambda: list(apps_to_pick() or []),
                       inputs=lambda: [d.name for d in list_audio_devices(loopback=False, rescan=False)],
                       keep_open=(lambda: keep_open(window)) if parent is None else None,
                       on_ducking=window._open_ducking)
    modal(card)
    window._restart_clips_if_changed(clips)  # clips keep the tracks they started with
    return card
