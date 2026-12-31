"""The Phone Camera leaf: a web page leaf (kind "browser", settings["phone"] = its code) that shows a phone's camera
sent over Wi-Fi (app/phone_server.py), and its pop-up with the QR code to scan."""

from __future__ import annotations

import sys
import time

import logging
from typing import Any

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog, combo, field_label, section
from sprigcast.app.pick_rows import ComboSegments
from sprigcast.app.reach_note import ReachNote
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

SHAPES = (("Landscape", (1280, 720)), ("Portrait", (720, 1280)))
FOLLOW = "follow"  # settings: the leaf turns with the phone (user 2026-11-26), the default for new leaves
_server = None


KIND_KEY = "phone_kind"  # settings: "camera" (or missing: leaves made before) or "screen" (user 2026-12-09, Briar)
SCREEN = "screen"
TEST_S = 8.0  # Test Phone: how long it watches the phone


def is_phone(config) -> bool:
    return config.kind == "browser" and bool((config.settings or {}).get("phone"))


def on_air_codes(col, sending: bool) -> set[str]:
    """The codes of Phone leaves showing in a bloom on air now (sprigs too), while live or recording: their
    phones show On Air (phone.tally, phone.cameras onAir)."""
    if not sending:
        return set()
    from sprigcast.plugin_hooks import on_air_sources

    shown = on_air_sources(col)
    return {s.settings["phone"] for s in col.sources if is_phone(s) and s.id in shown}


def blooms_of(col, source_ids) -> dict[str, str]:
    """For the companion app's leaf cards (phone.cameras bloom): the bloom each of these sources shows in, by name.
    A bloom on air showing it wins; else the first bloom in the list holding it, however deep in sprigs. Sources in
    no bloom are left out. Each bloom and sprig is walked once per bloom (as plugin_hooks._walk_on_air)."""
    wanted = set(source_ids)
    if not wanted:
        return {}
    configs = {s.id: s for s in col.sources}
    scenes = {s.id: s for s in col.scenes}
    on_air = [scenes[i] for i in col.active_scenes.values() if i in scenes]
    blooms = on_air + [s for s in col.scenes if s.kind == "show" and s not in on_air]
    found: dict[str, str] = {}
    for bloom in blooms:
        stack, walked = [bloom], set()
        while stack and len(found) < len(wanted):
            scene = stack.pop()
            if scene is None or scene.id in walked:
                continue
            walked.add(scene.id)
            for item in scene.items:
                if item.source in wanted and item.source not in found:
                    found[item.source] = bloom.name
                config = configs.get(item.source)
                part = col.part_of(config) if config is not None else None
                if part is not None:
                    stack.append(col.shape_for(part, scene.canvas))
        if len(found) == len(wanted):
            break
    return found


def phone_kind(settings: dict[str, Any] | None) -> str:
    """ "screen" for a Phone Screen (Wi-Fi) leaf, "camera" for a Phone Camera (and every leaf made before)."""
    return SCREEN if str((settings or {}).get(KIND_KEY) or "") == SCREEN else "camera"


def leaf_name(settings: dict[str, Any] | None) -> str:
    return "Phone Screen" if phone_kind(settings) == SCREEN else "Phone Camera"


def server():
    """The one server (made the first time a Phone Camera leaf needs it)."""
    global _server
    if _server is None:
        from pathlib import Path

        from PySide6.QtCore import QStandardPaths

        from sprigcast.app.phone_server import PhoneServer

        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        _server = PhoneServer(Path(base) / "phone")
    return _server


def new_settings(vertical: bool = False, screen: bool = False) -> dict[str, Any]:
    """A new Phone Camera leaf's settings: a page of its own (the view on this PC), its sound to the mixer, asleep
    while no bloom on screen shows it (user 2026-12-09 "Sleep when off screen": nothing uses resources when it isn't
    shown; the phone takes a few seconds to come back when shown again; Keep running per leaf for instant switches).
    screen: a Phone Screen (Wi-Fi) leaf, which the
    companion app's Screen tab sends the phone's screen to; its sound is the phone's, not a mic."""
    from sprigcast.app.phone_server import VIEW_PORT, new_code
    from sprigcast.sources.browser import DEFAULTS

    code = new_code()
    w, h = SHAPES[1 if vertical else 0][1]
    return {**DEFAULTS, "phone": code, "url": f"http://127.0.0.1:{VIEW_PORT}/view/{code}" + ("?screen=1" if screen else ""), "width": w, "height": h,
            FOLLOW: True, "keep_running": False, "audio_to_mixer": True, "css": "body { background: transparent; margin: 0; }",
            "duck_voice": not screen,  # the phone's mic is a mic: on the Voice recording track, and Mic first ducks for it
            KIND_KEY: SCREEN if screen else "camera", **sound_home(screen),
            **({"monitor": True} if screen else {})}  # the phone's game/app sound: heard here too, like a capture card


def sound_home(screen: bool) -> dict[str, Any]:
    """Where a phone leaf's sound sits on the Sound card: a phone's screen sound with Game (Live shows it, not
    under More), its camera's mic with Voice; a screen's sound comes in at the phone's full volume, so it starts
    10 dB down (user 2026-12-09: "no sound shows in the sound area"; Briar: peaks near -1 dB)."""
    return {"group": "Game", "volume_db": SCREEN_SOUND_DB} if screen else {"group": "Voice"}


SCREEN_SOUND_DB = -10.0


def sync(collection) -> bool:
    """Run the server while the garden has a Phone Camera leaf, and point each leaf at the port it got. True when
    a leaf's address changed (the caller saves)."""
    phones = [c for c in collection.sources if is_phone(c)]
    if not phones and _server is None:
        return False
    srv = server()
    try:
        srv.use(c.settings["phone"] for c in phones)
    except OSError as exc:
        log.warning("phone camera: couldn't start its page: %s", exc)
        return False
    changed = False
    for config in phones:
        if not config.settings.get("group"):  # made before phone leaves had a sound home: under More as "Browser" (now Web Pages)
            config.settings = {**config.settings, "group": sound_home(phone_kind(config.settings) == SCREEN)["group"]}
            changed = True
        url = srv.view_url(config.settings["phone"], phone_kind(config.settings) == SCREEN)
        if config.settings.get("url") != url:
            config.settings = {**config.settings, "url": url}
            changed = True
    return changed


def fitted(video: tuple[int, int], long_side: int = 1280) -> tuple[int, int]:
    """The phone's picture shape with its long side at long_side (even numbers): a 1080x2340 screen -> 590x1280."""
    w, h = video
    if w >= h:
        return long_side, max(2, round(long_side * h / w / 2) * 2)
    return max(2, round(long_side * w / h / 2) * 2), long_side


TURN_SETTLE_S = 0.4  # a turned phone's new shape must hold this long before the leaf turns (Briar/user 2026-12-09)
_settling: dict[str, tuple[tuple[int, int], float]] = {}  # leaf code -> (shape seen, since when)


def turned(collection) -> list[tuple[Any, tuple[int, int], tuple[int, int]]]:
    """Phone Camera leaves that follow the phone and whose picture now comes the other way up (the phone was
    turned): each one's shape is set to match, and (leaf, old size, new size) is returned so the window turns
    its places fit their canvas again (Collection.fit_places) and saves. The page only resizes: the phone stays connected."""
    if _server is None or not _server.running:
        return []
    out = []
    for config in collection.sources:
        if not is_phone(config) or not config.settings.get(FOLLOW, True):
            continue
        video = _server.video_size(config.settings["phone"])
        if video is None or video[0] == video[1]:
            continue
        code = config.settings["phone"]
        seen, since = _settling.get(code, (None, 0.0))
        now = time.monotonic()
        if video != seen:  # a new shape: wait until it holds, so quick back-and-forth turns don't refit each time
            _settling[code] = (video, now)
            since = now
        live = _server.stream_live(code)  # the engine's own picture size: a turn is a new keyframe, never a flicker
        if not live and now - since < TURN_SETTLE_S:  # of page reports, so it refits at once (Maple: 0.5-0.8 s late)
            continue
        old = (int(config.settings.get("width", 1280)), int(config.settings.get("height", 720)))
        if live:  # the engine draws the stream at the leaf's size: take
            new = fitted(video)  # the phone's own shape, not 16:9 (Oak 2026-12-09)
            if new == old:
                continue
        elif (old[0] > old[1]) == (video[0] > video[1]):
            continue
        else:
            new = SHAPES[0][1] if video[0] > video[1] else SHAPES[1][1]
        config.settings = {**config.settings, "width": new[0], "height": new[1]}
        out.append((config, old, new))
    return out


def qr_picture(text: str, size: int = 220, modules: list | None = None) -> QPixmap:
    """The QR code, dark on white with its quiet zone, sharp at any screen scale. modules: the code already worked
    out (core/qr.encode, which can run on a worker: 1.3 s on the window's thread on an AMD E2 laptop)."""
    if modules is None:
        from sprigcast.core.qr import encode

        modules = encode(text)
    n = len(modules) + 8
    ratio = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
    pix = QPixmap(round(size * ratio), round(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(QColor("#ffffff"))
    p = QPainter(pix)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#000000"))
    cell = size / n
    for y, row in enumerate(modules):
        for x, dark in enumerate(row):
            if dark:
                p.drawRect(QRectF((x + 4) * cell, (y + 4) * cell, cell + 0.02, cell + 0.02))
    p.end()
    return pix


class _Grabbed(QObject):
    """Carries a picture from the render thread to the window (queued). No parent: a picture that lands after the
    pop-up closed reaches no one."""

    got = Signal(object)


DARK_STAGE = "#0b0f0d"  # Night Canopy's wells: what a stream's dark canvas looks like


class LiveView(QWidget):
    """What SprigCast shows of the leaf, live (user 2026-11-26: "show the camera view so we know what we're showing
    is what is shown"): its picture as the engine draws it, a few times a second, only while the pop-up is open.
    grab is the Filters window's EngineGrab."""

    HEIGHT = 230
    EVERY_MS = 200
    LIMIT = 480
    SLOWEST_MS = 1000  # a slow PC: the picture still moves, once a second
    BUDGET_MS = 12  # a picture that takes the window longer than this slows the view down

    def __init__(self, source_id: str, grab, parent: QWidget | None = None):
        super().__init__(parent)
        self.source_id, self.fetch = source_id, grab
        self.image: QImage | None = None
        self._waiting = False
        self.dark_stage = False  # (Petal) a plugin's step page keeps its stage dark in Light themes too
        self.stage_fill: str | None = None  # (0.8 flat) on a well: the well's own shade, so no box shows in it
        self.faded = False  # the picture drawn faint (Alerts: the picked alert is switched off)
        self.paused = False  # (row 38) the Larger Preview is open over it: this one draws nothing meanwhile
        self.setFixedHeight(self.HEIGHT)
        self.setAccessibleName(tr("What SprigCast shows"))
        self.bridge = _Grabbed()
        self.bridge.got.connect(self._take)
        self.base_ms = max(self.EVERY_MS, int(getattr(grab, "every_ms", 0) or 0))
        self.timer = QTimer(self, interval=self.base_ms)
        self.timer.timeout.connect(self.ask)
        self._play_at = 0.0  # (user 12-27 "make sure the preview actually works") Test plays the card in
        self._play_s = 0.0
        self._play_timer: QTimer | None = None

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.fetch is not None:
            QTimer.singleShot(150, self, self._start)  # once the pop-up is up (as the Filters window's)

    def _start(self) -> None:
        if self.isVisible():
            self.ask()
            self.timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)

    def stop(self) -> None:
        self.timer.stop()
        stop = getattr(self.fetch, "stop", None)
        if stop is not None:
            stop()

    def ask(self) -> None:
        if self._waiting or not self.isVisible() or self.fetch is None or self.paused:
            return
        bridge = self.bridge

        def back(picture) -> None:  # render thread (or right away with the native engine's views)
            image = None
            if picture is not None and getattr(picture, "ndim", 0) == 3 and picture.shape[0] and picture.shape[1]:
                h, w = picture.shape[:2]
                image = QImage(picture.tobytes(), w, h, w * 4, QImage.Format.Format_RGBA8888_Premultiplied).copy()
            bridge.got.emit(image)

        self._waiting = True
        started = time.perf_counter()
        try:
            self.fetch(self.source_id, back, False, self.LIMIT)
        except Exception:  # noqa: BLE001
            self._waiting = False
        self._paced((time.perf_counter() - started) * 1000.0)

    def _paced(self, took_ms: float) -> None:
        """Keep the preview a small share of the window's time (as the sound filters' view): a picture over budget
        halves the rate, down to once a second, and quick ones bring it back. A 4 GB PC paging while live held the
        window seconds turning pictures to RGB 15 times a second (Mikedog151, SC-LYWWRD)."""
        now = self.timer.interval()
        if took_ms > self.BUDGET_MS:
            wanted = min(self.SLOWEST_MS, max(now * 2, int(took_ms * 8)))
        elif took_ms < self.BUDGET_MS / 3:
            wanted = max(self.base_ms, now - 50)
        else:
            wanted = now
        if wanted != now:
            self.timer.setInterval(wanted)

    PLAY_IN, PLAY_OUT = 0.45, 0.4  # a Test: the card slides and fades in, holds, then fades out
    # (Dew, build 15: a Test looked as if it did nothing) a still picture is gone for a moment first, so the same
    # card coming in is seen; one that moves by itself (a film) starts right away
    PLAY_GAP = 0.35

    def play(self, seconds: float = 5.0) -> None:
        """A Test in the Preview: the card comes in as it does on stream, stays, and goes, then the plain picture is
        back. Drawn from the one picture it has (about 30 times a second, only for those few seconds)."""
        self._play_at, self._play_s = time.monotonic(), max(1.0, float(seconds))
        if self._play_timer is None:
            self._play_timer = QTimer(self, interval=33)
            self._play_timer.timeout.connect(self._played)
        self._play_timer.start()
        self.ask()  # the simulated event's own picture, straight away
        self.update()

    def playing(self) -> bool:
        return self._play_s > 0 and time.monotonic() - self._play_at < self._play_s

    def _played(self) -> None:
        if not self.playing():
            self._play_s = 0.0
            if self._play_timer is not None:
                self._play_timer.stop()
            self.ask()
        elif getattr(self.fetch, "film", None) is not None:
            self.ask()  # a plugin's preview that moves: its next picture
        self.update()

    def _play_look(self) -> tuple[float, float]:
        """(opacity, how far below its place, 0..1) now, while a Test plays."""
        if not self.playing():
            return 1.0, 0.0
        t = time.monotonic() - self._play_at
        gap = 0.0 if getattr(self.fetch, "film", None) is not None else self.PLAY_GAP
        if t < gap:
            return 0.0, 1.0
        t -= gap
        if t < self.PLAY_IN:
            k = t / self.PLAY_IN
            ease = 1 - (1 - k) ** 3
            return ease, 1 - ease
        left = self._play_s - gap - t
        if left < self.PLAY_OUT:
            return max(0.0, left / self.PLAY_OUT), 0.0
        return 1.0, 0.0

    def _take(self, image) -> None:
        self._waiting = False
        if image is not None or self.image is not None:
            self.image = image
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(box, 14, 14)
        p.setClipPath(clip)
        p.fillRect(box, QColor(self.stage_fill or (DARK_STAGE if self.dark_stage else theme.CHROME)))
        image = self.image
        if image is not None and not image.isNull():
            fade, below = self._play_look()
            p.setOpacity((0.4 if self.faded else 1.0) * fade)
            k = min(box.width() / image.width(), box.height() / image.height())
            w, h = image.width() * k, image.height() * k
            drop = below * box.height() * 0.12
            p.drawImage(QRectF(box.center().x() - w / 2, box.center().y() - h / 2 + drop, w, h), image)
        else:
            p.setPen(QColor(theme.MUTED))
            p.drawText(box.adjusted(16, 16, -16, -16), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       (tr("No picture yet") if self.fetch is not None else tr("Shows here while SprigCast runs")))
        p.end()


def _pin_text(pin: str) -> str:
    return f"{pin[:3]} {pin[3:]}"


def quiet_words(collection, source_id: str) -> str:
    """(user 2026-12-23) "the mic does not transfer": a phone leaf placed only in blooms that aren't on air is left
    out of the mix (Collection.sounds_quiet_now: hidden mics never reach a stream). Say where it plays, so the
    leaf's line never says "sound on" while nothing is heard. "" when its sound is in the mix."""
    if collection is None or not source_id:
        return ""
    try:
        if source_id not in collection.sounds_quiet_now():
            return ""
        homes = [b.name for b in collection.bloom_choices() if source_id in collection.sounds_in(b.id)]
    except Exception:  # never let the status line fail over a reading
        return ""
    if len(homes) == 1:
        return tr("sound plays when {bloom} is on air", bloom=homes[0])
    return tr("sound plays when its bloom is on air")


class PhoneDialog(CardDialog):
    """Scan to connect, then the 6-digit code; whether the phone is sending, and what SprigCast shows of it.
    Landscape or portrait sets the leaf's shape."""

    def __init__(self, settings: dict[str, Any], parent: QWidget | None = None, source_id: str = "",
                 grab=None):
        super().__init__(leaf_name(settings), parent, width=760)
        # (0.8 flat, Petal set 11) the leaf shape's title bar with the Phone tile and the foot bar; its pairing
        # sections stay, flat (a phone's camera, screen and USB are three leaf kinds, so no Show / Connect picks here)
        self.flat_shell(None)
        from sprigcast.app.add_leaf import _kind_pixmap

        mark = QLabel()
        mark.setPixmap(_kind_pixmap("phone", 28))
        mark.setFixedSize(28, 28)
        mark.setStyleSheet("background: transparent;")
        self._head.layout().insertWidget(0, mark)
        self.settings_in = dict(settings)
        self.code = str(settings.get("phone", ""))
        srv = server()
        url = srv.phone_url(self.code) if srv.running else ""

        columns = QHBoxLayout()
        columns.setSpacing(14)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(14)
        right.setSpacing(14)
        columns.addLayout(left, 0)
        columns.addLayout(right, 1)
        self.body.addLayout(columns)

        # (user 2026-12-10: "since we have a companion app that does not need qr or code rework the page") the
        # Companion app first: it finds this PC and lists this leaf on its own; the browser's QR and code fold away
        self.screen = phone_kind(settings) == "screen"
        frame, app = section(tt("Your Phone"))
        frame.setFixedWidth(326)
        left.addWidget(frame)
        self.phones_box = QVBoxLayout()
        self.phones_box.setSpacing(8)
        app.addLayout(self.phones_box)
        self.app_step = QLabel()
        self.app_step.setWordWrap(True)
        self.app_step.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")
        app.addWidget(self.app_step)
        self.link_app = QPushButton(tt("Link a Phone…"))
        self.link_app.setStyleSheet(theme.button_style(12, "6px 16px") + theme.SAVE_COLORS)  # a link made: green
        self.link_app.setCursor(Qt.CursorShape.PointingHandCursor)
        self.link_app.setAutoDefault(False)
        self.link_app.setToolTip(tr("Tools › Phone & Guests › Add a Phone: link the SprigCast Companion app once"))
        self.link_app.clicked.connect(self._open_companion)
        app.addWidget(self.link_app, 0, Qt.AlignmentFlag.AlignLeft)
        self.fold = QPushButton()
        self.fold.setCheckable(True)
        self.fold.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fold.setAutoDefault(False)
        self.fold.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.LABEL};"
                                f" font-weight: 700; text-align: left; padding: 2px 4px; }}"
                                f"QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; }}")
        self.fold.toggled.connect(self._show_browser)
        left.addWidget(self.fold, 0, Qt.AlignmentFlag.AlignLeft)
        self.browser = QWidget()
        self.browser.setStyleSheet("background: transparent;")
        browser = QVBoxLayout(self.browser)
        browser.setContentsMargins(0, 0, 0, 0)
        browser.setSpacing(14)
        left.addWidget(self.browser)

        # (mockup 47) the code left, "Same Wi-Fi as this PC" and Copy Address beside it
        frame, scan = section(tt("Scan with your phone"))
        frame.setFixedWidth(326)
        browser.addWidget(frame)
        holder = QHBoxLayout()
        holder.setSpacing(14)
        self.qr = QLabel()
        self.qr.setObjectName("phoneQr")
        self.qr.setStyleSheet("QLabel#phoneQr { background: #ffffff; border-radius: 12px; padding: 6px; }")
        holder.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignTop)
        side = QVBoxLayout()
        side.setSpacing(8)
        side.addStretch(1)
        self.address = QLabel()
        self.address.setWordWrap(True)
        self.address.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.address.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-size: 12px;")
        side.addWidget(self.address)
        self.copy = QPushButton(tt("Copy address"))
        self.copy.setStyleSheet(theme.button_style(12, "5px 12px"))
        self.copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy.setAutoDefault(False)
        self.copy.setToolTip(url)
        self.copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(url))
        side.addWidget(self.copy, 0, Qt.AlignmentFlag.AlignLeft)
        side.addStretch(1)
        holder.addLayout(side, 1)
        scan.addLayout(holder)

        frame, pair = section(tt("Then enter this code"))
        frame.setFixedWidth(326)
        browser.addWidget(frame)
        # (mockup 47) each digit in its own box; self.pin keeps the whole code for copying and screen readers
        self.pin = QLabel()
        self.pin.setAccessibleName(tr("Pairing code"))
        self.pin.hide()
        digits = QHBoxLayout()
        digits.setSpacing(8)
        self.digits: list[QLabel] = []
        for _ in range(6):
            box = QLabel()
            box.setObjectName("pinDigit")
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.setFixedSize(38, 46)
            font = box.font()
            font.setPixelSize(22)
            font.setWeight(font.Weight.Black)
            box.setFont(font)
            box.setStyleSheet(f"QLabel#pinDigit {{ color: {theme.TEXT_BRIGHT}; background: {theme.FIELD};"
                              f" border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px; }}")
            digits.addWidget(box)
            self.digits.append(box)
        digits.addStretch(1)
        pair.addLayout(digits)
        pair.addWidget(self.pin)
        left.addStretch(1)

        frame, show = section(tt("What SprigCast shows"))
        right.addWidget(frame)
        self.view = LiveView(str(source_id), grab)
        show.addWidget(self.view)
        self.view.setFixedHeight(172)  # (mockup 47) a wide box, the phone's picture fitted inside

        frame, state = section(tt("Phone"))
        right.addWidget(frame)
        row = QHBoxLayout()
        row.setContentsMargins(2, 0, 2, 0)
        self.dot = QLabel()
        self.dot.setFixedSize(12, 12)
        self.status = QLabel()
        self.status.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
        self.status.setWordWrap(True)  # (health words and the battery: never wider than the card)
        row.addWidget(self.dot)
        row.addSpacing(8)
        row.addWidget(self.status, 1)
        self.forget = QPushButton(tt("Forget phones"))
        self.forget.setStyleSheet(theme.REMOVE_PILL)  # a link undone: red (colour per job), on its own line
        self.forget.setCursor(Qt.CursorShape.PointingHandCursor)
        self.forget.setAutoDefault(False)
        self.forget.setToolTip(tr("Unlink every phone from this sprig: they need linking again to send"))
        self.forget.clicked.connect(self._forget)
        state.addLayout(row)
        self.away = QLabel()
        self.away.setWordWrap(True)
        self.away.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        self.away.linkActivated.connect(lambda _=None: self._open_your_phones())
        self.away.hide()
        state.addWidget(self.away)
        label = field_label(tr("Shape"))
        self.shape = combo(10)
        self.shape.addItem(tr("Follow the phone"), None)
        for name, size in SHAPES:
            self.shape.addItem(name, size)
        portrait = int(settings.get("height", 720)) > int(settings.get("width", 1280))
        self.shape.setCurrentIndex(0 if settings.get(FOLLOW, True) else 2 if portrait else 1)
        state.addWidget(label)
        # (mockup 47) the three shapes side by side in one pill
        self.shape_segments = ComboSegments(self.shape, lambda i: tt(("Follow phone", "Landscape", "Portrait")[i]))
        shapes = QHBoxLayout()
        shapes.addWidget(self.shape_segments)
        shapes.addStretch(1)
        state.addLayout(shapes)
        state.addWidget(self.shape)
        state.addWidget(self.forget, 0, Qt.AlignmentFlag.AlignLeft)
        self.note = QLabel(tr("Use the same Wi-Fi as this PC. The first time, your phone warns that the connection "
                           "isn't private: tap Show details (or Advanced), then visit the page."))
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"{theme.NOTE_STYLE} padding: 10px 14px;")
        right.addWidget(self.note)  # until the phone connects: it's for the first time
        # Windows Firewall, a Public network or a VPN keeping phones out: said, with the fix
        self.reach = ReachNote(self._ports)
        right.addWidget(self.reach)
        if url:
            self.reach.look()
        # Test Phone: picture, sound, sync and turning in one go (a phone streaming to the engine)
        self.test = QPushButton(tt("Test Phone"))
        self.test.setStyleSheet(theme.button_style(12, "5px 12px"))
        self.test.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test.setAutoDefault(False)
        self.test.setToolTip(tr("Watches the phone for {s} seconds. Turn it once while it does.", s=int(TEST_S)))
        self.test.clicked.connect(self._start_test)
        self.test.hide()
        right.addWidget(self.test, 0, Qt.AlignmentFlag.AlignLeft)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.TextFormat.RichText)
        self.result.setStyleSheet(f"{theme.NOTE_STYLE} padding: 10px 14px;")
        self.result.hide()
        right.addWidget(self.result)
        self._test = None  # a PhoneTest running, and when it ends
        self._test_ends = 0.0
        self._test_timer = QTimer(self, interval=500)
        self._test_timer.timeout.connect(self._test_tick)
        right.addStretch(1)

        if url:
            self.qr.setPixmap(qr_picture(srv.qr_url(self.code) or url, 132))  # (with the fingerprint, for the apps)
            self.address.setText(tr("Same Wi-Fi as this PC"))
        else:
            self.qr.hide()
            self.copy.hide()
            self.pin.parentWidget().hide()
            self.address.setText(tr("Connect this PC to your home network (Wi-Fi or a cable) to use a phone."))

        self.add_buttons(tr("Done"))
        self.foot_edge(24)
        from sprigcast.app.card import SECTION_NAME

        for frame in self.findChildren(QFrame):
            if frame.objectName() == SECTION_NAME:  # flat: a title over its rows on the well shade, a 1 px edge
                frame.setStyleSheet(f"#{SECTION_NAME} {{ background: {theme.BG}; border: 1px solid {theme.PANE_LINE};"
                                    " border-radius: 12px; }")
        self._show_browser(False)
        self._look()
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self._look)
        self._timer.start()

    def _companions(self) -> list:
        """The Companion apps linked to this PC (Tools → Phone & Guests → Phone Companion), newest first."""
        from sprigcast.app.phone_chat_window import PHONE_NAMES

        pairing = getattr(getattr(self.parent(), "control", None), "pairing", None)
        devices = list(getattr(pairing, "devices", None) or [])
        return [d for d in reversed(devices) if d.name in PHONE_NAMES and PHONE_NAMES[d.name] == "Companion App"]

    def _fill_app(self, on: bool) -> None:
        """Your Phone: each linked Companion app as a green chip and what to tap in it; none, Link a Phone."""
        from html import escape

        from sprigcast.app.stream_dialog import CONNECTED_CHIP

        apps = self._companions()
        names = ([tr("Companion App linked")] if len(apps) == 1 else
                 [tr("{n} Companion Apps linked", n=len(apps))] if apps else [])
        if names != getattr(self, "_shown_apps", None):
            self._shown_apps = names
            while self.phones_box.count():
                item = self.phones_box.takeAt(0)
                if item.widget() is not None:
                    item.widget().deleteLater()
            for name in names:
                chip = QLabel(f"✓&nbsp; <b>{escape(name)}</b>")
                chip.setTextFormat(Qt.TextFormat.RichText)
                chip.setStyleSheet(CONNECTED_CHIP)
                self.phones_box.addWidget(chip, 0, Qt.AlignmentFlag.AlignLeft)
        tab = tr("Screen") if self.screen else tr("Camera")
        if on:
            words = tr("Your phone is sending to this sprig.")
        elif apps:
            words = tr("In the app, open the {tab} tab and tap “{leaf}”.", tab=tab, leaf=self.windowTitle())
        else:
            words = tr("Get the free SprigCast Companion app, then link it once: it finds this PC on your Wi-Fi, "
                       "no code to type here.")
        self.app_step.setText(words)
        self.link_app.setVisible(not apps)

    def _open_companion(self) -> None:
        opener = getattr(self.parent(), "open_phone_chat", None)
        if opener is not None:
            opener()

    def _open_your_phones(self) -> None:
        opener = getattr(self.parent(), "open_phone_guests", None)
        if opener is not None:
            opener("phones")
        else:
            self._open_companion()

    def _show_away(self) -> None:
        """Camera From Anywhere on this leaf: how it is, and the way to its switch (on the phone's own card in Tools
        › Phone & Guests › Your Phones, so there's one place to change it)."""
        from sprigcast.app import phone_away

        words = "" if self.screen or phone_away._away is None else \
            phone_away.state_words(phone_away._away.state(self.code)["state"])
        self.away.setVisible(bool(words))
        if words:
            self.away.setText(f"{tr('Camera From Anywhere')}: {words}  "
                              f"<a href=\"#\" style=\"color: {theme.ACCENT};\">{tr('Open Your Phones')}</a>")

    def _show_browser(self, on: bool) -> None:
        """No app: the phone's browser page, by its QR and code (folded away until asked for)."""
        self.browser.setVisible(bool(on))
        self.fold.setText(("▾  " if on else "▸  ") + tr("No app? Use your phone's browser"))
        if self.isVisible():
            self.adjustSize()

    def _far(self) -> bool:
        """The phone is sending from anywhere now (app/phone_away.py): it isn't on the home link then."""
        away = sys.modules.get("sprigcast.app.phone_away")
        return not self.screen and away is not None and away._away is not None and self.code in away._away.in_use

    def _look(self) -> None:
        srv = server()
        far = self._far()  # (user 2026-12-22) it said "Waiting for your phone", with a firewall note, mid-call
        on = srv.connected(self.code) or far
        self._fill_app(on)
        colour = theme.ACCENT if on else theme.MUTED
        from sprigcast.app import status_mark

        status_mark.show(self.dot, "on" if on else "off", colour, 12)
        battery = srv.battery_words(self.code) if on else ""  # (phone.update from the companion app)
        words = tr("Waiting for your phone") if not on else tr("Sending from anywhere") if far \
            else tr("Connected, camera paused on the phone") if srv.paused(self.code) else tr("Connected and sending")
        self.status.setText(words
                            + (f" · {battery}" if battery else ""))
        pin = srv.pin(self.code)  # a new one after too many wrong tries
        self.pin.setText(_pin_text(pin))
        for box, digit in zip(self.digits, pin.ljust(6)):
            box.setText(digit)
        self.note.setVisible(not on and bool(self.address.text()) and self.qr.isVisibleTo(self))
        self.forget.setVisible(srv.paired(self.code))
        from sprigcast.sources import phone_stream

        h = phone_stream.health(self.view.source_id) if on else None
        if h is not None:  # the engine reads the phone's own stream: how it's coming, measured
            # (user 2026-12-23, iPhone on the Mac) the battery stays on this line too, and when the mix leaves this
            # leaf's sound out (no bloom it's in is on air) it says so instead of "sound on"
            quiet = quiet_words(getattr(self.parent(), "collection", None), self.view.source_id)
            words = phone_stream.health_words(h)
            if quiet:
                words = words.replace(tr("sound on"), quiet)
            self.status.setText(words + (f" · {battery}" if battery else ""))
            self.status.setToolTip(tr("The ms is how long SprigCast holds the phone's pictures before showing them."))
        self.test.setVisible(h is not None and self._test is None)
        self.reach.refresh(on)
        self._show_away()

    def _ports(self) -> list[int]:
        return phone_ports()

    def _start_test(self) -> None:
        from sprigcast.sources import phone_stream

        self._test = phone_stream.PhoneTest()
        self._test_ends = time.monotonic() + TEST_S
        self.test.hide()
        self.result.setText(tr("Testing for {s} seconds. Turn your phone once now.", s=int(TEST_S)))
        self.result.show()
        self._test_timer.start()

    def _test_tick(self) -> None:
        from sprigcast.sources import phone_stream

        test = self._test
        if test is None:
            self._test_timer.stop()
            return
        stream = phone_stream.for_source(self.view.source_id)
        test.take(phone_stream.health(self.view.source_id), stream.size if stream is not None else None)
        if time.monotonic() < self._test_ends:
            return
        self._test_timer.stop()
        self._test = None
        self._show_test(test.lines())
        self._look()

    def _show_test(self, lines: list[tuple[bool | None, str]]) -> None:
        from html import escape

        def mark(fine):
            colour, sign = (theme.ACCENT, "●") if fine else (theme.MUTED, "○") if fine is None else (theme.WARN, "▲")
            return f'<span style="color: {colour};">{sign}</span>'

        rows = "".join(f"<div>{mark(fine)}&nbsp; {escape(words)}</div>" for fine, words in lines)
        self.result.setText(rows)
        self.result.show()

    def _forget(self) -> None:
        server().forget(self.code)
        from sprigcast.app import phone_away

        phone_away.forget_phone(self.code)  # a forgotten phone can't send its camera from anywhere either
        self._look()

    def done(self, result: int) -> None:
        self._timer.stop()
        self.view.stop()
        super().done(result)

    def values(self) -> dict[str, Any]:
        size = self.shape.currentData()
        if size is None:  # follows the phone: the shape it has now, until the phone turns
            return {FOLLOW: True}
        w, h = size
        return {"width": w, "height": h, FOLLOW: False}


def phone_ports() -> list[int]:
    """What phones reach on this PC: the phone page, and the Control API's port when phones are told about it."""
    ports = [server().phone_port]
    mdns = sys.modules.get("sprigcast.app.phone_mdns")
    advert = getattr(mdns, "_advert", None)
    if advert is not None and advert.port:
        ports.append(advert.port)
    return ports
