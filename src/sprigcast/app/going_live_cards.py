"""Settings › Going Live's cards beside Destinations (settings_places.py): Picture (one pick for every destination, and
the encoder), Expert Picture, Expert Sound and Delay."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QPushButton

from sprigcast.app import theme
from sprigcast.app.output_page import EncoderForm, stream_delay
from sprigcast.app.segmented import Segmented
from sprigcast.app.settings_cards import SetCard, held, line, number, ring_line
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import SceneCollection

AUDIO_PICKS = (128, 160, 192, 320)


def upload_about_kbps() -> int | None:
    """The upload to compare against: Optimize's test, or more when a clean stream carried more (optimize.py)."""
    import math

    from PySide6.QtCore import QSettings

    from sprigcast.app import optimize

    q = QSettings()
    try:
        measured = int(q.value(optimize.MEASURED, 0) or 0)
    except (TypeError, ValueError):
        measured = 0
    proven = optimize.load_proven(q)
    best = max(measured, math.ceil(proven / optimize.UPLOAD_SHARE) if proven else 0)
    return best or None

_LEFT_OUT = [0]


def upload_words(outputs, audio_kbps: int, ready: set[str] | None = None) -> tuple[str, bool]:
    """("15.5 Mbps upload", more than this connection should carry) for the destinations that go live. ready: the
    ids of places that can (a place that needs a key or a server URL sends nothing)."""
    going = [o for o in outputs if o.type == "stream" and o.enabled and o.service
             and not (o.service == "twitch" and o.enhanced)]
    left = [o for o in going if ready is not None and o.id not in ready]
    if ready is not None and len(left) != _LEFT_OUT[0]:  # said when it changes, not each time the card is drawn
        import logging

        _LEFT_OUT[0] = len(left)
        logging.getLogger(__name__).info("going live: the upload leaves out %d place(s) switched on but not ready "
                                         "(no key or server URL)", len(left))
    used = sum(o.bitrate_kbps + audio_kbps for o in going if o not in left)
    if not used:
        return "", False
    about = upload_about_kbps()
    if about:
        return (tr("{used} of about {about} Mbps upload", used=f"{used / 1000:.1f}", about=f"{about / 1000:.0f}"),
                used > about * 0.75)
    return tr("{used} Mbps upload", used=f"{used / 1000:.1f}"), False


def numbers(short: int, fps: int, kbps: int) -> str:
    return f"{short}p · {fps} fps · " + tr("{value} kbps", value=f"{kbps:,}")


# How It Looks: one pick for every place. (key, name, short side, fps, kbps, Optimize's word for that PC)
LOOKS = (("light", "Light", 720, 30, 3000, "light"), ("balanced", "Balanced", 720, 60, 4500, "balanced"),
         ("sharp", "Sharp", 1080, 60, 6000, "best"))


def _picture(output, canvases) -> tuple[int, int, int]:
    """(short side, fps, kbps) this place gets."""
    canvas = next((c for c in canvases if c.id == output.canvas), None)
    w, h = output.size or ((canvas.width, canvas.height) if canvas else (0, 0))
    return min(w, h), output.fps or (canvas.fps if canvas else 0), output.bitrate_kbps


def _picks_its_own(output) -> bool:
    """A place SprigCast sets the picture of (Twitch picks its own with Enhanced Broadcasting on)."""
    return output.type == "stream" and bool(output.service) and not (output.service == "twitch" and output.enhanced)


def look_of(output, canvases) -> str | None:
    got = _picture(output, canvases)
    return next((key for key, _n, side, fps, kbps, _t in LOOKS if got == (side, fps, kbps)), None)


def look_in_use(outputs, canvases) -> str | None:
    """The look most places that go live have (every place's, when none does); None when none of them has one."""
    from collections import Counter

    mine = [o for o in outputs if _picks_its_own(o)]
    looks = Counter(look_of(o, canvases) for o in ([o for o in mine if o.enabled] or mine))
    looks.pop(None, None)
    return looks.most_common(1)[0][0] if looks else None


def look_fits(key: str, output, canvases) -> tuple[tuple[int, int] | None, int | None] | None:
    """(size, fps) that gives this place the look, as an Output keeps them (None: the canvas's own), or None when its
    canvas is too small or too slow for it."""
    from sprigcast.output.stream import sizes_for

    _key, _name, side, fps, _kbps, _tier = next(look for look in LOOKS if look[0] == key)
    canvas = next((c for c in canvases if c.id == output.canvas), None)
    if canvas is None or canvas.fps < fps:
        return None
    size = next((s for s in sizes_for(canvas) if min(s) == side), None)
    if size is None:
        return None
    return (None if size == (canvas.width, canvas.height) else size), (None if fps == canvas.fps else fps)

def gets(output, canvases) -> str:
    """What this destination gets, for the line under its name."""
    if output.service == "twitch" and output.enhanced:
        return tr("Enhanced (Twitch picks)")
    return numbers(*_picture(output, canvases))


class StreamPicture(QObject):
    """card: How it looks (one pick for every destination) and the encoder. expert: every row the encoder uses, and
    the sound's bitrate."""

    def __init__(self, collection: SceneCollection, streaming: bool = False, parent: QObject | None = None):
        super().__init__(parent)
        self.streaming = streaming
        self._outputs, self._canvases = collection.outputs, collection.canvases
        self.live_ids: set[str] = set()
        self.looks_changed = lambda: None  # set by Settings: Destinations shows the change
        self.optimize = QPushButton(tt("Optimize"))
        # (0.8 flat, Petal pc-08) sky blue: it runs a test, as every Apply-like job
        self.optimize.setStyleSheet(theme.SMALL_PILL_STYLE + theme.APPLY_COLORS)
        self.optimize.setCursor(Qt.CursorShape.PointingHandCursor)
        self.optimize.setAutoDefault(False)
        self.optimize.setToolTip(tr("Check this PC and pick stream and recording settings that fit it"))
        self.card = SetCard("monitor", "Picture", action=self.optimize)
        self.looks = {}  # each look's ring
        self.look_rows = {}
        for key, name, side, fps, kbps, _tier in LOOKS:
            row = self.look_rows[key] = ring_line(name, numbers(side, fps, kbps))
            row.say.setObjectName("cardRowBest")
            self.looks[key] = row.control
            row.control.clicked.connect(lambda _=False, key=key: self._look_picked(key))
        self.stream_form = EncoderForm(collection.stream_encoder, streaming=True, parent=self)
        self.stream_form.show_audio = False  # it has a card of its own
        self.stream_form.show_rows()
        self.card.add(*self.look_rows.values(), *self.stream_form.rows)
        self.audio_quick = Segmented([(k, str(k)) for k in AUDIO_PICKS], collection.stream_encoder.audio_kbps)
        self.audio_quick.picked.connect(self._audio_picked)
        self.stream_form.audio.currentIndexChanged.connect(
            lambda _i: self.audio_quick.set_value(self.stream_form.audio.currentData()))
        self.sound = SetCard("sound", "Expert Sound").add(line("Bitrate", held(self.audio_quick, tr("kbps"))))
        self.sound.hide()
        if streaming:
            self.stream_form.hold(True)
            self.sound.hold(True)
        self.show_places(collection.outputs, collection.canvases)

    def set_expert(self, on: bool) -> None:
        self.stream_form.set_expert(on)
        self.sound.setVisible(on)

    def _audio_picked(self, kbps: int) -> None:
        combo = self.stream_form.audio
        combo.setCurrentIndex(max(0, combo.findData(kbps)))
        self.looks_changed()  # (the upload counts it)

    def audio_kbps(self) -> int:
        return self.stream_form.audio.currentData() or 0

    def _follow(self, outputs) -> list:
        """The places a pick changes: those the same as above now (all of them, when none is). One sending right now,
        and one Twitch picks the picture of, stay as they are."""
        mine = [o for o in outputs if _picks_its_own(o) and o.id not in self.live_ids]
        lit = look_in_use(outputs, self._canvases)
        return [o for o in mine if look_of(o, self._canvases) == lit] if lit else mine

    def _look_picked(self, key: str) -> None:
        kbps = next(look[4] for look in LOOKS if look[0] == key)
        for output in self._follow(self._outputs):
            fits = look_fits(key, output, self._canvases)
            if fits is not None:
                output.size, output.fps = fits
                output.bitrate_kbps = kbps
        self.show_places(self._outputs, self._canvases)
        self.looks_changed()

    def show_places(self, outputs, canvases) -> None:
        """The look these destinations have now (their unsaved changes too)."""
        from sprigcast.app import lowend

        self._outputs, self._canvases = outputs, canvases
        lit, tier = look_in_use(outputs, canvases), lowend.stored_tier()
        places = self._follow(outputs)
        for key, _name, side, fps, _kbps, best_for in LOOKS:
            row = self.look_rows[key]
            row.control.setChecked(key == lit)
            fits = any(look_fits(key, o, canvases) is not None for o in places)
            row.setEnabled(not self.streaming and (fits or key == lit))
            row.setToolTip("" if fits or not places else
                           tr("Needs a canvas of {side}p at {fps} fps or more: Settings › Canvas", side=side, fps=fps))
            row.set_say(tt("Best for Your Computer") if tier == best_for else "")  # only once Optimize has checked it
        look = next((look for look in LOOKS if look[0] == lit), None)
        self.card.set_say(tr("You're live. End the stream to change these.") if self.streaming else
                          numbers(*look[2:5]) if look else tr("Each destination has its own") if places else "")

    def apply_to(self, collection: SceneCollection) -> None:
        if not self.streaming:
            collection.stream_encoder = self.stream_form.values()


class DelayCard(SetCard):
    """The stream delay: a switch and typed seconds. Locked while live."""

    USUAL = 10

    def __init__(self, streaming: bool):
        from sprigcast.app.live_stage import Switch
        from sprigcast.output.delay import MAX_DELAY

        super().__init__("hourglass", "Delay", tr("Viewers see it later"))
        now = int(stream_delay())
        self.switch = Switch()
        self.switch.setChecked(now > 0)
        self.seconds = number(now or self.USUAL, 1, MAX_DELAY, "Seconds", 64)
        tip = ("Viewers see everything this many seconds late, so nobody can use your stream "
               "to find you in a game.\nRecordings and clips aren't delayed.")
        self.wait_row = line("Wait", held(self.seconds, "s"), tip=tip)
        self.add(line("Delay the stream", self.switch, tip=tip), self.wait_row)
        self.wait_row.setEnabled(now > 0)
        self.switch.toggled.connect(self.wait_row.setEnabled)
        if streaming:
            self.hold(True)

    def value(self) -> int:
        return self.seconds.value() if self.switch.isChecked() else 0
