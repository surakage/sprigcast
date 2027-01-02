"""Pick a camera, the size and frame rate SprigCast takes from it, and how light it should run."""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog, combo, field_label

from sprigcast.core.device_makers import label as camera_label
from sprigcast.sources.camera import _rate as _camera_rate
from sprigcast.sources.camera import (
    MAX_DELAY_MS,
    SIZES,
    CameraDevice,
    choose_modes,
    delay_of,
    dshow_modes,
    is_capture_card,
    mode_cost,
    plain_mode,
)
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)
RATES = (60, 30, 15)


def _snug(box) -> None:
    """A drop-down never narrower than its longest choice, so none is cut short."""
    box.setMinimumContentsLength(max([4, *(len(box.itemText(i)) for i in range(box.count()))]) + 1)


def card_size(canvas_size: tuple[int, int] | None) -> tuple[int, int]:
    """The size a new capture card starts at: full HD, or the smallest size that still covers the canvas when
    that is smaller. Every card started at 1920x1080 at 60, so a 4 GB PC with an 854x480 canvas at 30 took in
    4.5 times the picture it could show and shrank each one (Mikedog151, 2026-11-27)."""
    from sprigcast.sources.camera import card_cover_size

    return card_cover_size(canvas_size)
TITLES = {"camera": "Camera", "card": "Capture Card"}
# (Petal set 11) Quality's three picks: (key, words, size, frame rate)
QUALITIES = (("light", "Light", (1280, 720), 30), ("balanced", "Balanced", (1920, 1080), 30),
             ("sharp", "Sharp", (1920, 1080), 60))
LEFT_PAD = 16  # + Add's entries (0.6: Video Capture split in two)
NONE_FOUND = {"camera": "No cameras found, so every device is listed.",
              "card": "No capture cards found, so every device is listed."}
FORMAT_NAMES = {"nv12": "NV12", "yuyv422": "YUY2", "mjpeg": "MJPEG", "uyvy422": "UYVY", "bgr24": "RGB24"}


def _roomy(parent: QWidget | None) -> bool:
    """Room for the two-column pop-up: a screen at least 820 points wide (else one column, as before)."""
    from sprigcast.app.card import screen_room

    try:
        room = screen_room(parent)
        return room is None or room.width() >= 820
    except Exception:  # noqa: BLE001
        return True


class _Modes(QObject):
    """Carries a camera's listed modes from the worker back to the pop-up."""

    done = Signal(str, list)


def _field(label: str, box: QWidget) -> QVBoxLayout:
    """A label over its drop-down."""
    col = QVBoxLayout()
    col.setSpacing(6)
    col.addWidget(field_label(tr(label)))
    col.addWidget(box)
    return col


class CameraDialog(CardDialog):
    def __init__(self, cameras: list[CameraDevice], current: dict[str, Any] | None = None,
                 parent: QWidget | None = None, *, max_fps: int = 60, modes: list | None = None,
                 canvas_size: tuple[int, int] | None = None, grab=None, only: str | None = None):
        """max_fps: the canvas frame rate (a camera faster than that only costs more); modes: what the
        chosen camera said it offers, when it's already open (see CameraSource.modes_seen); only: "camera" or
        "card" when + Add's Camera or Capture Card opened it (0.6): that kind is listed, Show All Devices the rest."""
        # (mockup 47) two columns, Picture and Device Mode left, Preview and Options right; one on a narrow screen
        self.wide = _roomy(parent)
        self.only = only if only in TITLES else None
        super().__init__(TITLES.get(self.only, "Camera"), parent, width=640 if self.wide else 560)
        from sprigcast.app.leaf_shell import LeafShell, leaf_name

        # (0.8 flat, Petal set 11, user OK 2026-12-23) the one leaf shape: picture and Name left, rows right, More
        shell = self.shell = LeafShell(self, "capture_card" if self.only == "card" else "camera")
        from sprigcast.app.game_dialog import _row
        from sprigcast.app.icons import icon
        from sprigcast.app.live_stage import Switch

        self.cameras = cameras
        self._modes = {}  # camera path or name -> its listed modes, once known
        self._reading: set[str] = set()  # cameras whose modes are being read on a worker
        self._modes_in = _Modes(self)
        self._modes_in.done.connect(self._modes_read, Qt.ConnectionType.QueuedConnection)
        current = current or {}

        self.device = combo()
        # (Petal row 11) with no camera the list was an empty box: it says so
        self.device.setPlaceholderText(tr("No Capture Card Found") if self.only == "card" else tr("No Camera Found"))
        if not cameras:
            log.info("camera settings: no %s found to list", "capture card" if self.only == "card" else "camera")
        cam_icon = icon("camera", theme.TEXT, 16)
        for i, cam in enumerate(cameras):
            self.device.addItem(cam_icon, camera_label(cam.name), i)
        index = next((i for i, c in enumerate(cameras) if c.path and c.path == current.get("path")), None)
        if index is None:
            index = next((i for i, c in enumerate(cameras) if c.name == current.get("name")), None)
        if index is None:  # "EƖgato" saved as "Elgato" (or back): never the first camera listed in its place
            from sprigcast.sources.camera import _plain

            want = _plain(str(current.get("name") or ""))
            index = next((i for i, c in enumerate(cameras) if want and _plain(c.name) == want), 0)
        matching = [i for i in range(len(cameras)) if self._fits(i)]
        blank = not current.get("name") and not current.get("path")
        if blank and matching and index not in matching:  # a new Capture Card starts on a capture card
            index = matching[0]
        self.device.setCurrentIndex(index)
        if modes and cameras:
            self._modes[self._key(cameras[index])] = list(modes)
        self.device.setAccessibleName(tr("Device"))
        self.device.setMinimumWidth(200)
        shell.row(tt("Device") if self.only == "card" else tt("Camera"), self.device)
        more = shell.more_layout()
        # (user 2026-12-09) a brand drop-down, as Size is: the list of rows with a search box took half the card
        # (0.6) Camera lists cameras, Capture Card lists capture cards; the switch shows every device, and is on
        # by itself when none of that kind is plugged in or the leaf already uses another kind of device.
        self.show_all = Switch()
        self.show_all.setChecked(not matching or index not in matching)
        self.none_of_kind = QLabel(tr(NONE_FOUND.get(self.only, "")))
        self.none_of_kind.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        self.none_of_kind.setVisible(bool(self.only) and not matching)
        self.none_of_kind.setContentsMargins(16, 8, 16, 8)
        self.none_of_kind.setWordWrap(True)
        shell.rows_box.addWidget(self.none_of_kind)
        if self.only and len(matching) < len(cameras):
            shell.more_row(tt("Show All Devices"), self.show_all)
            self.show_all.toggled.connect(self._show_all_devices)
            self._show_all_devices(self.show_all.isChecked())

        self.size = combo(8)
        for w, h in SIZES:
            self.size.addItem(f"{w} x {h}", (w, h))
        wanted = (current.get("width", 1280), current.get("height", 720))
        self.size.setCurrentIndex(next((i for i, s in enumerate(SIZES) if s == wanted), SIZES.index((1280, 720))))

        self.rate = combo(6)
        rates = [r for r in RATES if r <= max_fps] or [min(RATES)]
        for r in rates:  # faster than the canvas only costs more: those frames are never shown
            self.rate.addItem(tr("{r} fps", r=r), r)
        card = "width" not in current and is_capture_card(cameras[index].name) if cameras else False
        if card and (1920, 1080) in SIZES:  # a console or second PC: full HD, filling the canvas
            self.size.setCurrentIndex(SIZES.index(card_size(canvas_size)))
        fps = min(int(current.get("fps", 60 if card else 30)), max(rates))
        self.rate.setCurrentIndex(next((i for i, r in enumerate(rates) if r == fps), rates.index(min(30, max(rates)))
                                       if min(30, max(rates)) in rates else 0))
        pair = QHBoxLayout()
        pair.setSpacing(12)
        pair.addLayout(_field(tr("Size"), self.size), 1)
        pair.addLayout(_field(tr("Frame rate"), self.rate), 1)  # (user 2026-12-09) a drop-down beside Size
        more.addLayout(pair)
        # (Petal set 11) Quality: three sizes and rates in one pick; Size and Frame Rate under More say exactly
        from sprigcast.app.segmented import Segmented

        self.quality = Segmented([(k, w) for k, w, *_ in QUALITIES], None)
        self.quality.setToolTip(tr("Light 1280 x 720 at 30 fps, Balanced 1920 x 1080 at 30, Sharp 1920 x 1080 at 60"))
        self.quality.picked.connect(self._set_quality)
        for box in (self.size, self.rate):
            box.currentIndexChanged.connect(lambda *_: self._show_quality())
        shell.row(tt("Quality"), self.quality)
        self._show_quality()

        # What the device itself is asked for, as it lists it (a capture card fed 1440p, a camera's MJPEG): off,
        # SprigCast picks from the device's list for the size and rate above.
        self.custom = Switch()
        self.custom.setChecked(current.get("capture_mode") == "custom")
        mode = more
        shell.more_row(tt("Custom device mode"), self.custom)
        self.device_size = combo(4)
        self.device_rate = combo(4)
        self.device_format = combo(4)
        self.custom_box = QWidget()
        # Size on its own line, rate and format under it: three side by side cut "2560 x 1440" to "2560 x 1"
        # and "Automatic" to "Automati" in the half-width column (user's PC, 2026-12-03)
        stack = QVBoxLayout(self.custom_box)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(10)
        stack.addLayout(_field(tr("Device size"), self.device_size))
        trio = QHBoxLayout()
        trio.setSpacing(12)
        trio.addLayout(_field(tr("Device rate"), self.device_rate), 1)
        trio.addLayout(_field(tr("Format"), self.device_format), 1)
        stack.addLayout(trio)
        mode.addWidget(self.custom_box)
        self._custom_wanted = (tuple(current.get("capture_size") or ()), current.get("capture_fps"),
                               current.get("capture_format"))
        self.custom.toggled.connect(self._show_custom)
        for box in (self.device_size, self.device_rate, self.device_format):
            box.currentIndexChanged.connect(lambda *_: self._explain())
        self.device.currentIndexChanged.connect(self._fill_custom)
        self.device_size.currentIndexChanged.connect(self._fill_rates)

        self.pause = Switch()
        self.pause.setToolTip(tr("Frees the camera and its memory while no bloom on screen shows it.\n"
                              "It takes a second to come back."))
        self.pause.setChecked(bool(current.get("pause_off_screen", True)))
        shell.more_row(tt("Pause when not on screen"), self.pause)
        self.mirror = Switch()
        self.mirror.setChecked(bool(current.get("mirror", False)))
        if self.only != "card":
            shell.filter_rows()  # Shape and Backdrop: the leaf's own Frame and Backdrop filters
        shell.row(tt("Mirror"), self.mirror)
        # Held back to meet a voice that arrives late through other apps (Wave Link, NVIDIA Broadcast, Voicemod:
        # about 0.4 s on the PC, 2026-11-25). A sound's own Delay can only make the sound later.
        # (user 2026-12-09) the V1 number box: snug to its widest value ("1000 ms"), the number in the middle
        from sprigcast.app.leaf_pops import _number

        self.delay = _number(round(delay_of(current) * 1000), 0, MAX_DELAY_MS, " ms")
        self.delay.setObjectName("videoDelay")
        self.delay.setSingleStep(10)
        self.delay.setAccessibleName(tr("Video delay"))
        self.delay.setToolTip(tr("Holds the picture back to line it up with a voice that arrives late"))
        self.delay.setValue(round(delay_of(current) * 1000))
        shell.more_row(tt("Video delay"), self.delay)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"{theme.NOTE_STYLE} padding: 10px 14px;")
        note_row = QWidget()  # a warning stays in sight, under the rows, not folded under More
        note_box = QVBoxLayout(note_row)
        note_box.setContentsMargins(16, 10, 16, 10)
        note_box.addWidget(self.note)
        shell.rows_box.addWidget(note_row)
        self.note.visible_row = note_row
        self.lighter = QPushButton(tt("Find a lighter camera"))
        self.lighter.setStyleSheet(theme.button_style(17, "8px 16px"))
        self.lighter.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lighter.setAutoDefault(False)
        self.lighter.setToolTip(tr("Checks what your other cameras offer at this size and frame rate"))
        self.lighter.clicked.connect(self._find_lighter)
        more.addWidget(self.lighter, 0, Qt.AlignmentFlag.AlignLeft)
        self.lighter.setVisible(len(cameras) > 1)
        shell.name(leaf_name() or tt(TITLES.get(self.only, "Camera")))
        shell.finish(["Size", "Frame Rate", "Device Mode", "Pause When Hidden", "Delay"])
        self.ok = self.add_buttons(tr("Save"))
        shell.dialog.foot_edge(LEFT_PAD)

        for box in (self.device, self.size, self.rate):
            box.currentIndexChanged.connect(self._explain)
        self.device.currentIndexChanged.connect(self._retitle)
        self._retitle()
        self._fill_custom()
        self._show_custom()
        self._explain()
        from sprigcast.app.source_preview import add_preview

        view = add_preview(self, grab, lambda: {**current, **self.settings()})
        if view is not None:  # the Preview at the top of the well, not a card of its own
            frame = view.parentWidget()
            self.body.removeWidget(frame)
            view.setFixedHeight(104)
            shell.picture(view)
            frame.deleteLater()

    def _set_quality(self, key: str) -> None:
        _k, _w, size, fps = next(q for q in QUALITIES if q[0] == key)
        at = self.size.findData(size)
        if at >= 0:
            self.size.setCurrentIndex(at)
        rates = [self.rate.itemData(i) for i in range(self.rate.count())]
        best = max((r for r in rates if r <= fps), default=rates[0] if rates else None)
        if best is not None:
            self.rate.setCurrentIndex(rates.index(best))
        self._show_quality()

    def _show_quality(self) -> None:
        """The Quality pick that says what Size and Frame Rate are now (none when they're something else)."""
        now = (self.size.currentData(), self.rate.currentData())
        top = max((self.rate.itemData(i) for i in range(self.rate.count())), default=60)
        key = next((k for k, _w, size, fps in QUALITIES if (size, min(fps, top)) == now), None)
        self.quality.set_value(key)

    def _two_columns(self, preview: QWidget | None) -> None:
        picture, mode, options = self._frames
        left, right = QVBoxLayout(), QVBoxLayout()
        for col, frames in ((left, (picture, mode)), (right, (preview, options))):
            col.setSpacing(self.body.spacing())
            for frame in frames:
                if frame is not None:
                    self.body.removeWidget(frame)
                    col.addWidget(frame)
            col.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(self.body.spacing())
        row.addLayout(left, 1)
        row.addLayout(right, 1)
        self.body.insertLayout(1, row)

    # The device's own mode (Custom device mode) -------------------------------------------------------------
    def _listed(self) -> list:
        return [m for m in (self._modes.get(self._key(self.device_choice())) or [])
                if m[0] == "pixel_format" or m[1] == "mjpeg"] if self.cameras else []

    def _fill_custom(self) -> None:
        """The device's sizes as it lists them, biggest first; read once the switch is on (a list takes a moment)."""
        if self.cameras and self.custom.isChecked() and self._key(self.device_choice()) not in self._modes:
            self._read_modes(self.device_choice())  # filled again when they're in
        sizes = sorted({(m[2], m[3]) for m in self._listed()}, key=lambda s: -s[0] * s[1])
        want = self._custom_wanted[0]
        self.device_size.blockSignals(True)
        self.device_size.clear()
        for w, h in sizes:
            self.device_size.addItem(f"{w} x {h}", (w, h))
        if not sizes and len(want) == 2:
            self.device_size.addItem(tr("{value} x {value2}", value=want[0], value2=want[1]), tuple(want))
        at = next((i for i in range(self.device_size.count()) if self.device_size.itemData(i) == want), 0)
        self.device_size.setCurrentIndex(at)
        self.device_size.blockSignals(False)
        _snug(self.device_size)
        self._fill_rates()

    def _fill_rates(self) -> None:
        size = self.device_size.currentData()
        here = [m for m in self._listed() if (m[2], m[3]) == size]
        rates = sorted({round(m[5]) for m in here} | {r for r in RATES for m in here if m[4] - 0.01 <= r <= m[5] + 0.01},
                       reverse=True) or [int(self._custom_wanted[1] or 60)]
        formats = sorted({m[1] for m in here}, key=lambda f: {"nv12": 0, "yuyv422": 1, "mjpeg": 2}.get(f, 9))
        _, want_fps, want_fmt = self._custom_wanted
        self.device_rate.clear()
        for r in rates:
            self.device_rate.addItem(tr("{r} fps", r=r), r)
        self.device_rate.setCurrentIndex(next((i for i, r in enumerate(rates) if r == want_fps), 0))
        self.device_format.clear()
        self.device_format.addItem(tr("Automatic"), "")
        for f in formats:
            self.device_format.addItem(FORMAT_NAMES.get(f, f.upper()), f)
        self.device_format.setCurrentIndex(next((i for i in range(self.device_format.count())
                                                 if self.device_format.itemData(i) == want_fmt and want_fmt), 0))
        _snug(self.device_rate)
        _snug(self.device_format)

    def _show_custom(self, *_args) -> None:
        on = self.custom.isChecked()
        if on and not self._listed():
            self._fill_custom()
        self.custom_box.setVisible(on)
        self._explain()
        self.adjustSize()

    def _fits(self, index: int) -> bool:
        """Whether a listed device is the kind this pop-up adds (any, when it isn't Camera or Capture Card)."""
        return self.only is None or is_capture_card(self.cameras[index].name) == (self.only == "card")

    def shown_devices(self) -> list[int]:
        """The devices the drop-down lists now (all of them, or only this pop-up's kind)."""
        view = self.device.view()
        return [i for i in range(self.device.count()) if not view.isRowHidden(i)]

    def _show_all_devices(self, on: bool) -> None:
        view = self.device.view()
        for i in range(self.device.count()):
            view.setRowHidden(i, not on and not self._fits(i))
        if not on and not self._fits(self.device.currentIndex()):
            first = next((i for i in range(len(self.cameras)) if self._fits(i)), None)
            if first is not None:
                self.device.setCurrentIndex(first)

    def _is_card(self) -> bool:
        return bool(self.cameras) and is_capture_card(self.device_choice().name)

    def _retitle(self) -> None:
        """(mockup 47) titled Video Capture, as + Add names it; Find a Lighter Camera is for cameras only."""
        self.lighter.setVisible(len(self.cameras) > 1 and not self._is_card())

    @staticmethod
    def _key(cam: CameraDevice) -> str:
        return cam.path or cam.name

    def _ask(self) -> tuple[int, int, int]:
        w, h = self.size.currentData()
        return w, h, int(self.rate.currentData())

    def _say(self, text: str) -> None:
        self.note.setText(tr(text))
        self.note.setVisible(bool(text))
        row = getattr(self.note, "visible_row", None)
        if row is not None:
            row.setVisible(bool(text))

    def _explain(self) -> None:
        """Say what the camera really sends for what's asked, when we know (it's open, or was checked)."""
        if not self.cameras:
            self._say("")
            return
        noun = "capture card" if self._is_card() else "camera"
        size = self.device_size.currentData()
        if self.custom.isChecked() and size:
            w, h, fps = self._ask()
            fmt = self.device_format.currentData() or ""
            mode = {"video_size": f"{size[0]}x{size[1]}", "framerate": str(self.device_rate.currentData() or fps)}
            if fmt:
                mode["vcodec" if fmt == "mjpeg" else "pixel_format"] = fmt
            shrink = f", and SprigCast shrinks it to {w} x {h}" if tuple(size) != (w, h) else ""
            self._say(tr("The {noun} is asked for {value}{shrink}.", noun=noun, value=plain_mode(mode), shrink=shrink))
            return
        modes = self._modes.get(self._key(self.device_choice()))
        self._say(describe_mode(modes, *self._ask(), noun=noun) if modes else "")

    @staticmethod
    def _list_modes(cam: CameraDevice) -> list:
        name = f"video=@device_pnp_{cam.path}" if cam.path.startswith("\\\\?\\") else f"video={cam.name}"
        return dshow_modes(name) or (dshow_modes(f"video={cam.name}") if "@device_pnp" in name else [])

    def _modes_of(self, cam: CameraDevice) -> list:
        key = self._key(cam)
        if key not in self._modes:
            self._modes[key] = self._list_modes(cam)
        return self._modes[key]

    def _read_modes(self, cam: CameraDevice) -> None:
        """A camera's modes read on a worker: FFmpeg asks the driver, which took the window 0.3-1 s per camera."""
        key = self._key(cam)
        if key in self._reading:
            return
        self._reading.add(key)
        from sprigcast.core import workers

        carrier = self._modes_in

        def read() -> None:
            try:
                modes = self._list_modes(cam)
            except Exception:  # noqa: BLE001 (no list: the wanted size stays)
                modes = []
            try:
                carrier.done.emit(key, modes)
            except RuntimeError:  # the pop-up closed meanwhile
                pass
        workers.run(read, name="camera modes")

    def _modes_read(self, key: str, modes: list) -> None:
        self._reading.discard(key)
        self._modes.setdefault(key, modes)
        if self.cameras and self._key(self.device_choice()) == key and self.custom.isChecked():
            self._fill_custom()
            self._explain()

    def _find_lighter(self) -> None:
        w, h, fps = self._ask()
        here = self.device_choice()
        best = lighter_camera(here, [c for c in self.cameras if c != here], self._modes_of, w, h, fps)
        self._explain()
        if best is None:
            self._say((self.note.text() + "\n" if self.note.text() else "")
                      + "None of your other cameras is lighter for this.")
            return
        cam, mode = best
        self._say((self.note.text() + "\n" if self.note.text() else "")
                  + f"Lighter: {cam.name} sends {plain_mode(mode)}.")
        self.device.setCurrentIndex(self.cameras.index(cam))

    def device_choice(self) -> CameraDevice:
        return self.cameras[self.device.currentIndex()]

    def settings(self) -> dict[str, Any]:
        cam = self.device_choice()
        w, h, fps = self._ask()
        out = {"name": cam.name, "path": cam.path, "width": w, "height": h, "fps": fps,
               "mirror": self.mirror.isChecked(), "pause_off_screen": self.pause.isChecked(),
               "delay_ms": self.delay.value()}
        size = self.device_size.currentData()
        if self.custom.isChecked() and size:
            out.update(capture_mode="custom", capture_size=list(size), capture_fps=int(self.device_rate.currentData()
                                                                                       or fps),
                       capture_format=self.device_format.currentData() or "")
        else:
            out["capture_mode"] = "auto"
        return out


def describe_mode(modes: list, w: int, h: int, fps: int, noun: str = "camera") -> str:
    """One plain line on what the camera sends for this ask and what SprigCast does with it."""
    options = choose_modes(modes, w, h, fps)
    if not options:
        return ""
    first = options[0]
    mw, mh = (int(v) for v in first["video_size"].split("x"))
    # A mode listed only faster than asked is first asked for the slower rate (camera.choose_modes), which the
    # camera may refuse: say what it surely sends, its own listed rate (Elgato Virtual Camera: 60 only).
    kind = "vcodec" if "vcodec" in first else "pixel_format"
    listed = [m for m in modes if (m[2], m[3]) == (mw, mh) and m[0] == kind and m[1] == first[kind]]
    if listed and _rate_value(first.get("framerate", str(fps))) < min(m[4] for m in listed) - 0.01:
        first = {**first, "framerate": _camera_rate(max(m[5] for m in listed))}
    parts = []
    if (mw, mh) != (w, h):
        parts.append(f"shrinks it to {w} x {h}")
    rate = _rate_value(first.get("framerate", str(fps)))
    if rate > fps * 1.1:
        parts.append(f"skips frames down to {fps} fps")
    sends = plain_mode(first)
    if not parts:
        return f"The {noun} sends {sends}, exactly what's needed."
    return f"The {noun} only sends {sends}, so SprigCast " + " and ".join(parts) + "."


def lighter_camera(here: CameraDevice, others: list[CameraDevice], modes_of, w: int, h: int, fps: int):
    """(camera, its mode) among `others` that gives this size and rate for clearly less data, or None."""
    mine = choose_modes(modes_of(here), w, h, fps)
    cost = mode_cost(mine[0], fps) if mine else float("inf")
    best = None
    for cam in others:
        options = choose_modes(modes_of(cam), w, h, fps)
        if not options:
            continue
        c = mode_cost(options[0], fps)
        if c < cost * 0.75 and (best is None or c < best[0]):
            best = (c, cam, options[0])
    return None if best is None else (best[1], best[2])


def _rate_value(text: str) -> float:
    num, _, den = text.partition("/")
    return float(num) / float(den) if den else float(num)
