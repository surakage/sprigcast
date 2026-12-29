"""Encoding in Settings: the encoder's lines (Going Live's Picture card, going_live_cards.py; Recording's,
recording_cards.py), the stream delay and file names as they're saved, and the virtual camera (Canvas).

An encoder leads with one Effort choice, Low to High. The rows behind it (rate control, presets, B-frames...) are the
Expert Picture card.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QPushButton,
    QComboBox,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.segmented import Segmented
from sprigcast.app.settings_cards import SetCard, held, hidden, line, number
from sprigcast.core.scene import EncoderSettings, SceneCollection
from sprigcast.core.lang import tr, tt
from sprigcast.core import systems

RATE_CONTROLS = {"cbr": "Constant Bitrate (CBR)", "vbr": "Variable Bitrate (VBR)", "cqp": "Constant Quality (CQP)"}
PRESETS = {
    "p1": "P1: Fastest (Lowest Quality)",
    "p2": "P2: Faster (Lower Quality)",
    "p3": "P3: Fast (Low Quality)",
    "p4": "P4: Medium (Medium Quality)",
    "p5": "P5: Slow (Good Quality)",
    "p6": "P6: Slower (Better Quality)",
    "p7": "P7: Slowest (Best Quality)",
}
TUNINGS = {"hq": "High Quality", "ll": "Low Latency", "ull": "Ultra Low Latency"}
MULTIPASS = {"disabled": "Single Pass", "qres": "Two Passes (Quarter Resolution)", "fullres": "Two Passes (Full Resolution)"}
PROFILES = {"high": "High", "main": "Main", "baseline": "Baseline"}
AUDIO_KBPS = [96, 128, 160, 192, 256, 320]


def _combo(choices: dict[str, str], value: str) -> QComboBox:
    combo = QComboBox()
    for key, label in choices.items():
        combo.addItem(tr(label), key)
    combo.setCurrentIndex(max(0, combo.findData(value)))
    return combo


CLIP_SECONDS = (5, 600)  # up to 10 minutes (user 2026-12-14: past the 60 s cap)


X264_PRESETS = {
    "ultrafast": "ultrafast (lightest on the CPU)", "superfast": "superfast", "veryfast": "veryfast (recommended)",
    "faster": "faster", "fast": "fast", "medium": "medium", "slow": "slow (heaviest, best quality)",
}
X264_TUNES = {"": "None", "film": "Film", "animation": "Animation", "grain": "Grain",
              "stillimage": "Still image", "zerolatency": "Zero latency"}


# Quality, lightest first: what each step sets on graphics-card encoders and on x264 (the CPU).
# "Balanced" is EncoderSettings' own defaults; "Lighter" is what Garden check's Make it lighter gives.
QUALITY_STEPS = (
    ("lightest", "Lightest", {"preset": "p1", "multipass": "disabled", "lookahead": False, "b_frames": 0},
     {"x264_preset": "ultrafast"}),
    ("lighter", "Lighter", {"preset": "p3", "multipass": "disabled", "lookahead": False, "b_frames": 0},
     {"x264_preset": "superfast"}),
    ("balanced", "Balanced", {"preset": "p5", "multipass": "disabled", "lookahead": False, "b_frames": 0},
     {"x264_preset": "veryfast"}),
    ("better", "Better looking", {"preset": "p6", "multipass": "qres", "lookahead": False, "b_frames": 0},
     {"x264_preset": "faster"}),
    ("best", "Best", {"preset": "p7", "multipass": "qres", "lookahead": False, "b_frames": 2},
     {"x264_preset": "fast"}),
)


# The three quick picks on the Effort row; the other steps (and Custom) are in Expert Picture.
QUICK_QUALITY = (("lighter", "Low"), ("balanced", "Medium"), ("better", "High"))  # (user 12-23: "Faster"
# read as a faster recording; then "Lighter/Sharper" clashed with How It Looks' Light/Sharp: Petal 12-23)


def stream_settings_words(collection) -> str:
    """What a "Same as stream" recording really gets, read from Going Live: each ticked destination's canvas with
    the biggest size, then the highest bitrate (Stream.encoders_by_canvas picks the same), and the stream encoder."""
    from sprigcast.output.recorder import codec_short, resolve_codec

    canvases = {c.id: c for c in collection.canvases}
    best: dict = {}
    for o in collection.outputs:
        canvas = canvases.get(o.canvas)
        if o.type != "stream" or not o.enabled or canvas is None:
            continue
        size = tuple(o.size or canvas.output_size())
        worth = (size[0] * size[1], o.bitrate_kbps)
        if o.canvas not in best or worth > best[o.canvas][0]:
            best[o.canvas] = (worth, size, o.bitrate_kbps)
    if not best:
        return tr("No destination is ticked in Going Live yet, so a recording uses the settings below.")
    name = codec_short(resolve_codec(collection.stream_encoder, True)).replace(" (CPU)", "")
    shown = " · ".join(f"{w}x{h} · {kbps} kbps" for _worth, (w, h), kbps in best.values())
    return tr("Uses Going Live's {shown} · {encoder}. A sound track the stream doesn't carry makes it use the "
              "settings below.", shown=shown, encoder=name)


def encoder_chip(codec: str) -> str:
    """Where the encoder runs, in a few words, for the chip beside it."""
    from sprigcast.output.recorder import on_cpu

    # (Petal 12-27, Soft Panels) a sentence: it reads as the Video Encoder row's hint under its name
    return tr("CPU, uses your processor.") if on_cpu(codec) else tr("GPU, light on your game.")


def quality_of(enc: EncoderSettings, codec: str = "") -> str:
    """The Quality step these settings are, or "custom" when expert rows were set some other way."""
    from sprigcast.output.recorder import family

    cpu = family(codec) == "x264" if codec else False
    for key, _label, gpu, x264 in QUALITY_STEPS:
        wanted = x264 if cpu else gpu
        if all(getattr(enc, k) == v for k, v in wanted.items()):
            return key
    return "custom"


def quality_changes(key: str) -> dict:
    """Everything one Quality step sets (both the graphics-card and the CPU rows)."""
    for k, _label, gpu, x264 in QUALITY_STEPS:
        if k == key:
            return {**gpu, **x264}
    return {}


class EncoderForm(QObject):
    """The encoder: its lines for a Picture card (`rows`: which one, how hard it works and, off the everyday settings,
    its quality level and load) and the Expert Picture card (`fine`) with every row the chosen encoder uses.

    values() returns a new EncoderSettings.
    """

    # The encoder's own settings, a line each, in the Expert Picture card
    FINE_LABELS = (("quality", "Quality steps"), ("rate_control", "Rate control"), ("keyint", "Keyframes"),
                   ("preset", "Preset"), ("x264_preset", "CPU preset"), ("tuning", "Tune"), ("x264_tune", "Tune"),
                   ("multipass", "Multipass"), ("profile", "Profile"), ("b_frames", "B-frames"),
                   ("lookahead", "Look-ahead"), ("audio", "Sound bitrate"), ("adaptive_quant", "Adaptive quantization"),
                   ("steady_bitrate", "Steady bitrate"))

    def __init__(self, settings: EncoderSettings, streaming: bool = False, parent: QObject | None = None):
        super().__init__(parent)
        from PySide6.QtWidgets import QProgressBar

        from sprigcast.app.card import ARROW_W, FIELD_SIDES, _metrics, snug_combo
        from sprigcast.app.live_stage import Switch
        from sprigcast.output.recorder import codec_label, codec_short, encoder_choices, resolve_codec

        self.encoder = QComboBox()
        best = resolve_codec(None, streaming)  # (a laptop with two chips: the built-in one's for recordings)
        # "Automatic (NVENC HEVC)": SprigCast picks for this computer, which is no quality level (user 12-23,
        # "misleading"; it was "Best"). The whole name is its tip.
        self.encoder.addItem(tr("Automatic ({value})", value=codec_short(best).replace(" (CPU)", "")), "auto")
        self.encoder.setItemData(0, tr("Picked for this computer: {value}", value=tr(codec_label(best))),
                                 Qt.ItemDataRole.ToolTipRole)
        for codec in encoder_choices(streaming):
            self.encoder.addItem(tr(codec_label(codec)), codec)
        if self.encoder.findData(settings.encoder) < 0:
            self.encoder.addItem(tr("{value} (not on this computer: uses the automatic one)", value=tr(codec_label(settings.encoder))), settings.encoder)
        self.encoder.setCurrentIndex(self.encoder.findData(settings.encoder))
        self.encoder.view().setMinimumWidth(self.encoder.view().sizeHintForColumn(0) + 24)
        self._best = best

        def snug_to_pick(*_):  # as wide as the encoder shown, not the longest in the list (which shows it all)
            text = self.encoder.currentText()
            self.encoder.setFixedWidth(min(260, max(120, _metrics(self.encoder).horizontalAdvance(text) + FIELD_SIDES + ARROW_W)))

        self.encoder.currentIndexChanged.connect(snug_to_pick)
        snug_to_pick()
        self.encoder_row = line("Encoder", self.encoder)
        self.quick = Segmented(list(QUICK_QUALITY))
        self.quick.picked.connect(self._quick_picked)
        self.effort_row = line("Effort", self.quick)
        self.cq_level = number(settings.cq_level, 1, 51, "Quality level")
        self.level_row = line("Quality level", self.cq_level,
                              tip="Lower is better quality and bigger files. 18 to 23 suits most recordings.")
        self.load_bar = QProgressBar()
        self.load_bar.setRange(0, 100)
        self.load_bar.setTextVisible(False)
        self.load_bar.setFixedSize(150, 8)
        self.load_row = line("Load", self.load_bar)
        self.rows = [self.encoder_row, self.effort_row, self.level_row, self.load_row]
        self._room: tuple[float, bool, str] | None = None

        self.quality = QComboBox()
        for key, label, _gpu, _x264 in QUALITY_STEPS:
            self.quality.addItem(tt(label), key)
        self.quality.addItem(tr("Custom"), "custom")
        self.quality.setToolTip(tr("Lighter leaves more of your PC for games. Better looking costs more of the "
                                "graphics card (or the CPU with x264)."))
        self.rate_control = _combo(RATE_CONTROLS, settings.rate_control)
        self.keyint = number(settings.keyint_sec, 0, 10, "Keyframes", 64)
        self.keyint.setSpecialValueText(tr("Auto"))
        self.keyint.setToolTip(tr("Auto (2 s)"))
        self.preset = _combo(PRESETS, settings.preset)
        self.x264_preset = _combo(X264_PRESETS, settings.x264_preset)
        self.x264_preset.setToolTip(tr("How hard the CPU works on each frame. Slower presets look better but "
                                    "take CPU time away from your game."))
        self.tuning = _combo(TUNINGS, settings.tuning)
        self.x264_tune = _combo(X264_TUNES, settings.x264_tune)
        self.multipass = _combo(MULTIPASS, settings.multipass)
        self.profile = _combo(PROFILES, settings.profile)
        self.b_frames = number(settings.b_frames, 0, 4, "B-frames")
        self.b_frames.setToolTip(tr("0 keeps SprigCast's lighter NVENC path, which uses less memory."))
        self.lookahead, self.adaptive_quant, self.steady_bitrate = Switch(), Switch(), Switch()
        self.lookahead.setToolTip(tr("Lets the encoder look a few frames ahead to spend bits where motion starts. "
                                  "Uses more GPU time."))
        self.lookahead.setChecked(settings.lookahead)
        self.adaptive_quant.setToolTip(tr("Spends more bits on flat areas (skies, walls) where blockiness shows most."))
        self.adaptive_quant.setChecked(settings.adaptive_quant)
        self.steady_bitrate.setToolTip(tr("Always sends the full bitrate, even on a still picture. Off sends only "
                                       "what the picture needs, which uses less upload."))
        self.steady_bitrate.setChecked(settings.steady_bitrate)
        self.audio = QComboBox()
        for kbps in sorted({*AUDIO_KBPS, settings.audio_kbps}):
            self.audio.addItem(tr("{kbps} kbps", kbps=kbps), kbps)
        self.audio.setCurrentIndex(self.audio.findData(settings.audio_kbps))
        for combo in (self.quality, self.rate_control, self.preset, self.x264_preset, self.tuning, self.x264_tune,
                      self.multipass, self.profile, self.audio):
            snug_combo(combo)
        self.reset = QPushButton(tt("Defaults"))
        self.reset.setToolTip(tr("Reset to defaults"))
        self.reset.setStyleSheet(theme.SMALL_PILL_STYLE)
        self.reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset.setAutoDefault(False)
        self.reset.clicked.connect(self.reset_to_defaults)
        self.show_audio = True  # Going Live has the sound's bitrate in a card of its own
        self.fine = SetCard("gear", "Expert Picture", action=self.reset)
        self.fine_rows = {name: line(label, held(self.keyint, "s") if name == "keyint" else getattr(self, name))
                          for name, label in self.FINE_LABELS}
        self.fine_rows["keyint"].setToolTip(self.keyint.toolTip())
        self.fine.add(*self.fine_rows.values())
        self.fine.hide()

        self.rate_control.currentIndexChanged.connect(self.show_rows)
        self.encoder.currentIndexChanged.connect(self.show_rows)
        self.encoder.currentIndexChanged.connect(self._show_quality)
        self.quality.activated.connect(self._quality_picked)
        for combo in (self.preset, self.x264_preset, self.multipass):
            combo.currentIndexChanged.connect(self._show_quality)
        self.b_frames.valueChanged.connect(self._show_quality)
        self.lookahead.toggled.connect(self._show_quality)
        self._show_quality()
        self.show_rows()

    def hold(self, on: bool) -> None:
        """Live or recording now: nothing here can be changed."""
        for row in self.rows:
            row.setEnabled(not on)
        self.fine.hold(on)
        self.reset.setEnabled(not on)

    def set_expert(self, on: bool) -> None:
        self.fine.setVisible(on)

    def set_room(self, load_pct: float | None, has_room: bool = True, text: str = "") -> None:
        """The encoder's load right now (from Garden check's reading); None hides the Load row."""
        self._room = None if load_pct is None else (load_pct, has_room, text)
        if self._room is not None:
            self.load_bar.setValue(int(max(0, min(100, load_pct))))
            colour = theme.ACCENT if has_room else theme.WARN
            self.load_bar.setStyleSheet(f"QProgressBar {{ background: {theme.TRACK}; border: none; border-radius: 4px; }}"
                                        f"QProgressBar::chunk {{ background: {colour}; border-radius: 4px; }}")
            self.load_row.set_sub(tr(text), need=not has_room)
        self.show_rows()

    def _quick_picked(self, key: str) -> None:
        self.quality.setCurrentIndex(max(0, self.quality.findData(key)))
        self._quality_picked()

    def _quality_picked(self, _index: int = 0) -> None:
        key = self.quality.currentData()
        if key == "custom":
            self._show_quality()  # not a step to pick: it's what the expert rows say
            return
        for name, value in quality_changes(key).items():
            widget = getattr(self, name)
            if isinstance(widget, QCheckBox):
                widget.setChecked(value)
            elif isinstance(widget, QSpinBox):
                widget.setValue(value)
            else:
                widget.setCurrentIndex(max(0, widget.findData(value)))
        self._show_quality()

    def _show_quality(self, *_):
        key = quality_of(self.values(), self.codec())
        self.quality.blockSignals(True)
        self.quality.setCurrentIndex(self.quality.findData(key))
        self.quality.blockSignals(False)
        # "Custom" is only shown when the expert rows made it so
        self.quality.view().setRowHidden(self.quality.findData("custom"), key != "custom")
        # (Dew's V1 check: no pick lit looked broken) Lightest lights Low and Best lights High, the end of the
        # row they sit past; Custom (the expert rows) lights none and says so.
        self.quick.set_value({"lightest": "lighter", "best": "better"}.get(key, key))
        from sprigcast.output.recorder import on_cpu

        # what the three picks trade: the encoder's effort against sharpness, at the same bitrate
        part = tr("the CPU") if on_cpu(self.codec()) else tr("the graphics card")
        trade = tr("High looks cleaner at the same bitrate and works {part} harder. Low leaves {part} "
                   "the most room, a little softer.", part=part)
        self.quick.setToolTip(tr("Custom: set under Expert Picture") if key == "custom" else trade)
        self.effort_row.setToolTip(self.quick.toolTip())

    def reset_to_defaults(self) -> None:
        d = EncoderSettings()
        self.encoder.setCurrentIndex(max(0, self.encoder.findData(d.encoder)))
        for name in ("rate_control", "preset", "tuning", "multipass", "profile", "x264_preset", "x264_tune"):
            combo = getattr(self, name)
            combo.setCurrentIndex(max(0, combo.findData(getattr(d, name))))
        self.cq_level.setValue(d.cq_level)
        self.keyint.setValue(d.keyint_sec)
        self.b_frames.setValue(d.b_frames)
        self.lookahead.setChecked(d.lookahead)
        self.adaptive_quant.setChecked(d.adaptive_quant)
        self.steady_bitrate.setChecked(d.steady_bitrate)
        self.audio.setCurrentIndex(max(0, self.audio.findData(d.audio_kbps)))
        self._show_quality()

    def codec(self) -> str:
        chosen = self.encoder.currentData()
        return self._best if chosen == "auto" else chosen

    def show_rows(self, *_) -> None:
        """Show the rows the chosen encoder reads; the rest would do nothing."""
        from sprigcast.output.recorder import family

        fam = family(self.codec())
        gpu = fam != "x264"
        shown = {
            self.effort_row: self.codec() != "prores_videotoolbox",  # ProRes has one fixed quality
            self.load_row: self._room is not None,
            self.level_row: self.rate_control.currentData() == "cqp",
            self.fine_rows["preset"]: gpu and fam != "mf",
            self.fine_rows["x264_preset"]: not gpu,
            self.fine_rows["tuning"]: fam in ("nvenc", "amf", "qsv"),
            self.fine_rows["x264_tune"]: not gpu,
            self.fine_rows["multipass"]: fam == "nvenc",
            self.fine_rows["profile"]: self.codec() in ("h264_nvenc", "h264_amf", "h264_qsv", "h264_vaapi", "libx264"),
            self.fine_rows["b_frames"]: fam == "nvenc",
            self.fine_rows["lookahead"]: fam in ("nvenc", "qsv"),
            self.fine_rows["audio"]: self.show_audio,
            self.fine_rows["adaptive_quant"]: fam in ("nvenc", "amf", "x264"),
            self.fine_rows["steady_bitrate"]: fam in ("nvenc", "amf", "x264") and self.rate_control.currentData() == "cbr",
        }
        for row, on in shown.items():
            if not on:
                row.hide()
            elif hidden(row):  # (only then: a line shown before it's in its card would be a window of its own)
                row.show() if row.parentWidget() is not None else \
                    row.setAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide, False)
        say, more = "", encoder_chip(self.codec())
        if self.codec() == "prores_videotoolbox":
            say = "For editing: about 1 GB a minute"
            more = "ProRes is for editing: about 1 GB a minute at 1080p60. It's recorded as MOV or MKV."
        elif fam == "svtav1":
            say = "Heavy on the CPU: try a short one first"
            more = ("SVT-AV1 makes small AV1 files on the CPU. It's heavy: on a slower PC the recording can drop "
                    "frames, so try a short one first.")
        elif self.codec().startswith(("hevc", "av1")):
            more = ("HEVC and AV1 make smaller files at the same quality. Most editors open them; some older "
                    "players and phones can't play AV1.")
        elif fam == "x264":
            more = "x264 encodes on the CPU. It looks great but competes with your game for CPU time."
        elif fam == "mf":
            more = "Windows Media Foundation has few options of its own. Use NVENC, AMF or Quick Sync if you have them."
        self.encoder_row.set_sub(tr(say) if say else "", need=fam == "svtav1")
        self.encoder.setToolTip(tr(more))
        self.encoder_row.setToolTip(tr(more))

    def values(self) -> EncoderSettings:
        return EncoderSettings(
            encoder=self.encoder.currentData(),
            x264_preset=self.x264_preset.currentData(),
            x264_tune=self.x264_tune.currentData(),
            rate_control=self.rate_control.currentData(),
            cq_level=self.cq_level.value(),
            keyint_sec=self.keyint.value(),
            preset=self.preset.currentData(),
            tuning=self.tuning.currentData(),
            multipass=self.multipass.currentData(),
            profile=self.profile.currentData(),
            lookahead=self.lookahead.isChecked(),
            adaptive_quant=self.adaptive_quant.isChecked(),
            steady_bitrate=self.steady_bitrate.isChecked(),
            b_frames=self.b_frames.value(),
            audio_kbps=self.audio.currentData(),
        )


def _scrolled(inner: QWidget) -> QWidget:
    """A sub-tab that scrolls on its own (the Stream page doesn't scroll as a whole: its place list stays put)."""
    from PySide6.QtWidgets import QScrollArea

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    holder = QWidget()
    pad = QVBoxLayout(holder)
    pad.setContentsMargins(0, 0, 14, 0)
    pad.addWidget(inner)
    scroll.setWidget(holder)
    return scroll


STREAM_DELAY = "advanced/stream_delay_s"  # QSettings (the name it has had since it lived on Advanced)
FILENAME = "advanced/filename"
REPLAY_PREFIX = "advanced/replay_prefix"


def stream_delay() -> float:
    """Seconds every stream waits before it goes out (0: no delay)."""
    from PySide6.QtCore import QSettings

    from sprigcast.output.delay import MAX_DELAY

    return float(min(MAX_DELAY, max(0, QSettings().value(STREAM_DELAY, 0, type=int))))


def apply_naming() -> None:
    """Hand the saved file-name patterns to the recorders (at startup and after Settings)."""
    from PySide6.QtCore import QSettings

    from sprigcast.output import naming

    q = QSettings()
    naming.set_patterns(q.value(FILENAME, "", type=str), q.value(REPLAY_PREFIX, "", type=str))


CAMERA_ON = "camera/on"  # QSettings: show SprigCast as a camera while it runs
CAMERA_SHOWS = "camera/shows"  # "auto", "canvas:<id>", "bloom:<scene id>" or "source:<source id>"
CAMERA_SOUND = "camera/sound_to"  # a playback device that gets the stream mix while an app watches, or ""
VIDEO_KINDS_SKIP = ("audio_input", "audio_output", "app_audio", "scene")


def camera_choice() -> str:
    from PySide6.QtCore import QSettings

    return QSettings().value(CAMERA_SHOWS, "auto", type=str) or "auto"


def camera_sound() -> str:
    from PySide6.QtCore import QSettings

    return QSettings().value(CAMERA_SOUND, "", type=str) or ""


def camera_wanted() -> bool:
    from PySide6.QtCore import QSettings

    return QSettings().value(CAMERA_ON, False, type=bool)


CAMERA_BOX_W = 240  # Shows and Sound to (V1 mockup 35)


def needed_command(why: str) -> str:
    """The terminal line inside a "needs" note ("… (Ubuntu: sudo apt install v4l2loopback-dkms) …"), for its own
    box with Copy; "" when there's none."""
    import re

    found = re.search(r"(sudo [^()\n]+?)(?:\)|,|\.(?:\s|$)|$)", why or "")
    return found.group(1).strip() if found else ""


class CameraTab(SetCard):
    """SprigCast Camera's card: set it up once (administrator prompt), then switch it on or off. What this computer
    still needs shows only while it needs it."""

    def __init__(self, collection: SceneCollection | None = None, parent: QWidget | None = None):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QComboBox, QPushButton

        from sprigcast.app import features
        from sprigcast.app.card import snug_combo
        from sprigcast.app.live_stage import Switch
        from sprigcast.output import virtualcam

        own = ("TikTok LIVE Studio",) if systems.is_windows() else ("FaceTime",) if systems.is_mac() else ()
        apps = tr("For Zoom, Discord, OBS and browsers")
        super().__init__("vcam", "SprigCast Camera", apps, parent=parent)
        self.head.setToolTip(", ".join((*own, "Zoom", "Discord", "OBS", tr("Browsers"))) + "\n"
                             + tr("In the app, pick \u201cSprigCast Camera\u201d as the camera.") + "\n"
                             + tr("Lists it as \u201cSprigCast Camera\u201d. If the app wants another shape than what "
                                  "it shows, you get black bars instead of a stretched picture."))
        self.vc = virtualcam
        # (Settings 0.8, user OK 12-23) the virtual camera's own On switch, moved here from General › Features: off,
        # it's hidden from Live and nothing of it is loaded
        self.feature = Switch()
        self.feature.setChecked(features.on("camera"))
        self.feature.setToolTip(tr("Off: hidden from Live and nothing of it is loaded"))
        self.feature.setAccessibleName(tt("Virtual Camera On"))  # (Dew 12-23) read out by its name, not its tooltip
        self.on = Switch()
        self.on.setChecked(camera_wanted())
        # (Dew 12-23) apart from Virtual Camera On (loads it): this one starts the camera
        self.on.setAccessibleName(tt("Start Camera"))
        self.camera_row = line("Start Camera", self.on)
        self.status = self.camera_row.sub
        self.on.toggled.connect(lambda _on: self.refresh())
        self.shows = QComboBox()
        self.shows.addItem(tr("Live Output"), "auto")  # the same words as the camera pop-up (Dew's sweep 24)
        for canvas in (collection.canvases if collection else []):
            self.shows.addItem(tr("{value} canvas ({width}×{height})", value=canvas.id.capitalize(), width=canvas.width, height=canvas.height),
                               f"canvas:{canvas.id}")
        if collection is not None:
            for scene in collection.scenes:
                if scene.kind == "show" and not scene.shape_of:
                    self.shows.addItem(tr("Bloom: {name} ({canvas})", name=scene.name, canvas=scene.canvas), f"bloom:{scene.id}")
            for source in collection.sources:
                if source.kind not in VIDEO_KINDS_SKIP:
                    self.shows.addItem(tr("Source: {name}", name=source.name), f"source:{source.id}")
        self.shows.setCurrentIndex(max(0, self.shows.findData(camera_choice())))
        # as wide as its longest choice up to a line's room (names can be any length); its list always whole
        self.shows.setFixedWidth(min(CAMERA_BOX_W, snug_combo(self.shows)))
        self.shows.view().setMinimumWidth(self.shows.view().sizeHintForColumn(0) + 24)
        self.sound = QComboBox()
        self.sound.addItem(tt("Not sent"), "")
        from sprigcast.sources.audio import device_label

        chosen = camera_sound()
        if chosen:
            self.sound.addItem(device_label(chosen), chosen)
        self.sound.setCurrentIndex(max(0, self.sound.findData(chosen)))
        # The playback devices are listed on a worker: PortAudio's lock is held while Settings scans the sound
        # devices, and waiting for it here froze the window 300 ms on the PC (2026-11-17).
        self._devices: list = []
        from sprigcast.core import workers
        from sprigcast.sources.audio import list_playback_devices

        found = self._devices
        workers.run(lambda: found.append(list_playback_devices()), name="playback-devices")
        self._device_poll = QTimer(self, interval=100)
        self._device_poll.timeout.connect(self._fill_sound)
        self._device_poll.start()
        self.sound.setToolTip(tr("For TikTok LIVE Studio, send the sound to a virtual cable (like CABLE Input) and "
                              "pick its other end (CABLE Output) as the mic there.\n"
                              "It plays only while an app has the camera open."))
        self.sound.setFixedWidth(CAMERA_BOX_W)

        def pill(words: str, colors: str, slot) -> QPushButton:
            button = QPushButton(tt(words))
            button.setStyleSheet(theme.SMALL_PILL_STYLE + colors)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            button.clicked.connect(lambda: slot())
            return button

        # What this computer still needs before the camera works (Linux: v4l2loopback; a Mac: the app in
        # Applications): one amber line, with the command to copy when there is one.
        self.command = QLabel()
        self.command.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.command.hide()
        self.copy_command = pill("Copy", "", self._copy_command)
        self.needs_row = line("Needs", self.copy_command)
        self.needs = self.needs_row.sub
        self.setup = pill("Set up the camera", theme.SAVE_COLORS, self._set_up)
        self.remove = pill("Remove", theme.REMOVE_COLORS, self._remove)  # (user 2026-12-02: Remove buttons are red)
        self.setup_row = line("Camera Driver", held(self.setup, self.remove))
        self.privacy = pill("Open settings", "", lambda: self.vc.open_privacy_settings())
        self.privacy.setToolTip(tr("Windows Settings → Privacy & security → Camera"))
        self.privacy_row = line("Privacy", self.privacy)
        # A Mac turns the camera on only once it's allowed in System Settings (Login Items & Extensions); macOS
        # opens that page itself when it asks, and this button opens it again.
        self.allow = pill("Open System Settings", "", self._open_mac_settings)
        self.allow.setToolTip(tr("System Settings → General → Login Items & Extensions → Camera Extensions: "
                                 "turn SprigCast Camera on"))
        self.allow_row = line("Allow", self.allow)
        # (Lichen, Ubuntu build 21) each system's own setup: Program Files on Windows, a camera extension on a Mac,
        # the v4l2loopback camera module on Linux
        import sys

        how = {"win32": "Copies the camera into Program Files and registers it with Windows, which asks for "
                        "permission once.",
               "darwin": "Turns on SprigCast's camera extension. macOS asks you to allow it once in System "
                         "Settings."}.get(sys.platform, "Loads the v4l2loopback camera module, which asks for your "
                                                        "password once.")
        self.setup.setToolTip(tr(how) + "\n" + tr("It uses no memory or CPU until an app opens it."))
        self.add(line("Use It", self.feature), self.needs_row, self.setup_row, self.privacy_row, self.allow_row,
                 self.camera_row, line("Shows", self.shows), line("Sound to", self.sound))
        self._timer = QTimer(self, interval=1500)  # after the admin prompt: notice when setup finished
        self._timer.timeout.connect(self._tick)
        self._ticks = 0
        self.refresh()

    def _fill_sound(self) -> None:
        if not self._devices:
            return
        self._device_poll.stop()
        from sprigcast.sources.audio import device_label

        chosen = self.sound.currentData()
        for name in self._devices[0]:
            if self.sound.findData(name) < 0:
                self.sound.addItem(device_label(name), name)
        self.sound.setCurrentIndex(max(0, self.sound.findData(chosen)))

    def _tick(self) -> None:
        self._ticks += 1
        before = self.remove.isVisible()
        self.refresh()
        if self.remove.isVisible() != before or self._ticks > 40:  # finished, or the prompt was declined
            self._timer.stop()

    def refresh(self) -> None:
        ok, why = self.vc.supported()
        installed = self.vc.installed()
        command = needed_command(why) if not ok else ""
        self.command.setText(command)
        self.needs_row.setVisible(not ok)
        self.needs_row.set_sub(command or (tr(why) if not ok else ""), need=True)
        self.needs_row.setToolTip(tr(why) if not ok else "")
        self.copy_command.setVisible(bool(command))
        if not ok:
            text = ""
        elif not installed:
            text = "Not set up yet"
        elif self.vc.needs_update():
            text = "Set up, but this SprigCast has a newer camera. Press Update."
        else:
            text = "Ready" if self.on.isChecked() else ""
        blocked = self.vc.privacy_block() if ok else ""
        if blocked:
            text = f"{blocked} Windows won't add SprigCast Camera until you turn it on."
        elif installed and self.vc.state.privacy_failed:
            text = "Windows blocked the camera. Its camera settings may say why."
        self.camera_row.set_sub(tr(text) if text else "", need=bool(blocked) or bool(installed and self.vc.needs_update()))
        # Windows' camera privacy page: never offered on a Mac or Linux (Lichen, Ubuntu build 22)
        self.privacy_row.setVisible(systems.is_windows() and (bool(blocked) or self.vc.state.privacy_failed))
        self.setup.setVisible(ok and (not installed or self.vc.needs_update()))
        self.setup.setText((tt("Update the camera") if installed else tt("Set up the camera")))
        self.remove.setVisible(ok and installed)
        self.setup_row.setVisible(ok)
        self.allow_row.setVisible(systems.is_mac() and ok and not installed)
        self.on.setEnabled(ok)

    def _open_mac_settings(self) -> None:
        import subprocess

        from sprigcast.output import mac_camera

        try:
            subprocess.Popen(["open", mac_camera.SETTINGS_PAGE])
        except OSError:
            pass

    def _copy_command(self) -> None:
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.clipboard().setText(self.command.text())
        self.copy_command.setText(tr("Copied"))
        QTimer.singleShot(1500, self.copy_command, lambda: self.copy_command.setText(tt("Copy")))

    def _set_up(self) -> None:
        if self.vc.set_up():
            self.camera_row.set_sub(tr(systems.on_windows("Waiting for Windows… say Yes on its prompt.",
                                                      "Waiting for macOS… allow it in System Settings."
                                                      if systems.is_mac() else "Waiting for your password…")))
            self._ticks = 0
            self._timer.start()

    def _remove(self) -> None:
        self.on.setChecked(False)
        if self.vc.remove():
            self._ticks = 0
            self._timer.start()

    def apply(self) -> None:
        from PySide6.QtCore import QSettings

        from sprigcast.app import features

        features.set_on("camera", self.feature.isChecked())
        QSettings().setValue(CAMERA_ON, self.on.isChecked())
        QSettings().setValue(CAMERA_SHOWS, self.shows.currentData())
        QSettings().setValue(CAMERA_SOUND, self.sound.currentData() or "")
