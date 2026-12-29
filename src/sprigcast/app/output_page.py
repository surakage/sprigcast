"""Encoding in Settings: the stream's quality (Stream → Quality), recordings and clips (Recording), and the
virtual camera (Video → Virtual camera).

Each encoder card leads with one Quality choice, Lightest to Best. The rows behind it (rate control,
presets, B-frames...) show only with Expert settings on.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QPushButton,
    QComboBox,
    QFrame,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.segmented import Segmented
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


CLIP_LENGTHS = (15, 30, 45, 60)
CLIP_CUSTOM = (5, 600)  # Custom: your own seconds, up to 10 minutes (user 2026-12-14: past the 60 s cap)


def _hint(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {theme.TEXT}")  # crisp, not faded, in both looks (user 2026-12-03)
    return label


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


# The three quick picks on the Quality row; the other steps (and Custom) are under Fine tuning (expert).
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


class EncoderForm(QGroupBox):
    """The encoder settings card: the encoder and one Quality choice; with expert on, every row the chosen
    encoder uses.

    values() returns a new EncoderSettings.
    """

    def __init__(self, title: str, settings: EncoderSettings, encoder_name: str = "", streaming: bool = False,
                 parent: QWidget | None = None):
        super().__init__(title, parent)
        from sprigcast.output.recorder import codec_label, encoder_choices, resolve_codec

        form = QFormLayout(self)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(10)
        self._form = form
        self.encoder = QComboBox()
        best = resolve_codec(None, streaming)  # (a laptop with two chips: the built-in one's for recordings)
        from sprigcast.output.recorder import codec_short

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
        # Its longest name (longer in some languages) mustn't widen the page past the window; the list shows it all.
        self.encoder.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.encoder.setMinimumContentsLength(16)  # "Automatic (NVENC HEVC)" whole, the box no wider (mockup 36)
        self.encoder.view().setMinimumWidth(self.encoder.view().sizeHintForColumn(0) + 24)
        self._best = best
        from sprigcast.app.card import FIELD_SIDES, ARROW_W, _metrics

        def snug_to_pick(*_):  # as wide as the encoder shown, not the longest in the list
            text = self.encoder.currentText()
            self.encoder.setFixedWidth(max(120, _metrics(self.encoder).horizontalAdvance(text) + FIELD_SIDES + ARROW_W))

        self.encoder.currentIndexChanged.connect(snug_to_pick)
        snug_to_pick()
        encoder_row = QHBoxLayout()
        encoder_row.setSpacing(10)
        encoder_row.addWidget(self.encoder)
        self.chip = QLabel()
        self.chip.setObjectName("encoderChip")
        # (0.8 flat, Petal pc-08) status chips are quiet: words only, no pill
        self.chip.setStyleSheet(f"QLabel#encoderChip {{ background: transparent; color: {theme.MUTED};"
                                " border: none; padding: 4px 0px; font-weight: 600; }")
        # (Dew's sweep 13) a small chip, as tall as its words: in a tall row it stretched into a big grey block
        self.chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        encoder_row.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignVCenter)
        encoder_row.addStretch(1)
        form.addRow(tt("Video encoder"), encoder_row)
        self.quick = Segmented(list(QUICK_QUALITY))
        self.quick.picked.connect(self._quick_picked)
        form.addRow(tt("Encoder effort"), self.quick)
        # what the three picks trade, on the page: the encoder's effort against sharpness, at the same bitrate
        self.trade = _hint("")
        self.trade.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        form.addRow(self.trade)  # spanning, as every hint: one left edge (Petal) and no guessed extra height
        self.load_row = QWidget()
        load = QVBoxLayout(self.load_row)
        load.setContentsMargins(0, 0, 0, 0)
        load.setSpacing(4)
        from PySide6.QtWidgets import QProgressBar

        self.load_bar = QProgressBar()
        self.load_bar.setRange(0, 100)
        self.load_bar.setTextVisible(False)
        self.load_bar.setFixedHeight(8)
        self.load_text = _hint("")
        load.addWidget(self.load_bar)
        load.addWidget(self.load_text)
        form.addRow(tt("Load"), self.load_row)
        self._room: tuple[float, bool, str] | None = None
        self.quality = QComboBox()
        for key, label, _gpu, _x264 in QUALITY_STEPS:
            self.quality.addItem(tr(label), key)
        self.quality.addItem(tr("Custom"), "custom")
        self.quality.setToolTip(tr("Lighter leaves more of your PC for games. Better looking costs more of the "
                                "graphics card (or the CPU with x264)."))
        self._expert = False
        self.rate_control = _combo(RATE_CONTROLS, settings.rate_control)
        self.cq_level = QSpinBox()
        self.cq_level.setRange(1, 51)
        self.cq_level.setValue(settings.cq_level)
        self.cq_level.setToolTip(tr("Lower is better quality and bigger files. 18 to 23 suits most recordings."))
        form.addRow(tt("Quality level"), self.cq_level)
        self.keyint = QSpinBox()
        self.keyint.setRange(0, 10)
        self.keyint.setPrefix("Every ")
        self.keyint.setSuffix(" s")
        self.keyint.setSpecialValueText(tr("Auto (2 s)"))
        self.keyint.setValue(settings.keyint_sec)
        self.preset = _combo(PRESETS, settings.preset)
        self.x264_preset = _combo(X264_PRESETS, settings.x264_preset)
        self.x264_preset.setToolTip(tr("How hard the CPU works on each frame. Slower presets look better but "
                                    "take CPU time away from your game."))
        self.tuning = _combo(TUNINGS, settings.tuning)
        self.x264_tune = _combo(X264_TUNES, settings.x264_tune)
        self.multipass = _combo(MULTIPASS, settings.multipass)
        self.profile = _combo(PROFILES, settings.profile)
        self.b_frames = QSpinBox()
        self.b_frames.setRange(0, 4)
        self.b_frames.setValue(settings.b_frames)
        self.b_frames.setToolTip(tr("0 keeps SprigCast's lighter NVENC path, which uses less memory."))
        self.lookahead = QCheckBox(tt("On"))
        self.lookahead.setToolTip(tr("Lets the encoder look a few frames ahead to spend bits where motion starts. "
                                  "Uses more GPU time."))
        self.lookahead.setChecked(settings.lookahead)
        self.adaptive_quant = QCheckBox(tt("Adaptive quantization"))
        self.adaptive_quant.setToolTip(tr("Spends more bits on flat areas (skies, walls) where blockiness shows most."))
        self.adaptive_quant.setChecked(settings.adaptive_quant)
        self.steady_bitrate = QCheckBox(tt("Steady bitrate"))
        self.steady_bitrate.setToolTip(tr("Always sends the full bitrate, even on a still picture. Off sends only "
                                       "what the picture needs, which uses less upload."))
        self.steady_bitrate.setChecked(settings.steady_bitrate)
        self.audio = QComboBox()
        for kbps in sorted({*AUDIO_KBPS, settings.audio_kbps}):
            self.audio.addItem(tr("{kbps} kbps", kbps=kbps), kbps)
        self.audio.setCurrentIndex(self.audio.findData(settings.audio_kbps))
        self.reset = QPushButton(tt("Reset to defaults"))
        self.reset.setStyleSheet(theme.LINK_STYLE)
        self.reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset.setAutoDefault(False)
        self.reset.clicked.connect(self.reset_to_defaults)
        self.note = _hint("")
        form.addRow("", self.note)
        from sprigcast.app.settings_parts import rows_of

        self.encoder.setAccessibleName(tr("Video encoder"))
        rows_of(form)
        self._make_fine()
        self.rate_control.currentIndexChanged.connect(self._update_rows)
        self.encoder.currentIndexChanged.connect(self._update_rows)
        self.encoder.currentIndexChanged.connect(self._show_quality)
        self.quality.activated.connect(self._quality_picked)
        for combo in (self.preset, self.x264_preset, self.multipass):
            combo.currentIndexChanged.connect(self._show_quality)
        self.b_frames.valueChanged.connect(self._show_quality)
        self.lookahead.toggled.connect(self._show_quality)
        self._show_quality()
        self._update_rows()

    def set_expert(self, on: bool) -> None:
        self._expert = on
        self._update_rows()

    # Fine tuning: the encoder's own settings, two to a row, in a card of their own (expert only) ----------------

    FINE_LABELS = (("quality", "Quality steps"), ("rate_control", "Rate control"), ("keyint", "Keyframes"),
                   ("preset", "Preset"), ("x264_preset", "CPU usage preset"), ("profile", "Profile"),
                   ("tuning", "Tune"), ("x264_tune", "Tune"), ("multipass", "Multipass"), ("b_frames", "B-frames"),
                   ("lookahead", "Look-ahead"), ("audio", "Audio bitrate"))

    def _make_fine(self) -> None:
        from PySide6.QtWidgets import QGridLayout

        self._show_audio = True  # Stream → Quality shows the audio bitrate in its own Sound card
        self.fine = QGroupBox(tt("Fine tuning"), self)  # (the page puts it in its own place, under this card)
        self.fine.setObjectName("fineTuning")
        outer = QVBoxLayout(self.fine)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)
        self._fine_grid = QGridLayout()
        self._fine_grid.setHorizontalSpacing(14)
        self._fine_grid.setVerticalSpacing(10)
        outer.addLayout(self._fine_grid)
        self._fine_pairs: dict[QWidget, QLabel] = {}
        for name, text in self.FINE_LABELS:
            label = QLabel(tt(text), self.fine)  # owned by the card from the start: a row this encoder doesn't use
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            widget = getattr(self, name)
            widget.setParent(self.fine)  # is never laid out, and a widget with no parent outlives the window
            widget.hide()
            label.hide()
            self._fine_pairs[widget] = label
        outer.addWidget(self.adaptive_quant)
        outer.addWidget(self.steady_bitrate)
        outer.addWidget(self.reset, 0, Qt.AlignmentFlag.AlignLeft)
        self.fine.setVisible(False)

    def _lay_out_fine(self, shown: list[QWidget]) -> None:
        """Put the rows this encoder reads two to a row; the rest are taken out (they'd do nothing)."""
        grid = self._fine_grid
        for widget, label in self._fine_pairs.items():
            grid.removeWidget(widget)
            grid.removeWidget(label)
            widget.setVisible(False)
            label.setVisible(False)
        for i, widget in enumerate(shown):
            row, col = divmod(i, 2)
            label = self._fine_pairs[widget]
            grid.addWidget(label, row, col * 2)
            grid.addWidget(widget, row, col * 2 + 1)
            label.setVisible(True)
            widget.setVisible(True)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)

    def set_room(self, load_pct: float | None, has_room: bool = True, text: str = "") -> None:
        """The encoder's load right now (from Garden check's reading); None hides the Load row."""
        self._room = None if load_pct is None else (load_pct, has_room, text)
        if self._room is not None:
            self.load_bar.setValue(int(max(0, min(100, load_pct))))
            colour = theme.ACCENT if has_room else theme.WARN
            self.load_bar.setStyleSheet(f"QProgressBar {{ background: {theme.TRACK}; border: none; border-radius: 4px; }}"
                                        f"QProgressBar::chunk {{ background: {colour}; border-radius: 4px; }}")
            self.load_text.setText(tr(text))
        self._update_rows()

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
        # (Dew's V1 check: no pick lit looked broken) Lightest lights Faster and Best lights Sharper, the end of the
        # row they sit past; Custom (the expert rows) lights none and says so.
        self.quick.set_value({"lightest": "lighter", "best": "better"}.get(key, key))
        self.quick.setToolTip(tr("Custom: set under Fine Tuning") if key == "custom" else "")
        self.chip.setText(encoder_chip(self.codec()))
        self.encoder.setToolTip(encoder_chip(self.codec()))
        from sprigcast.output.recorder import on_cpu

        part = tr("the CPU") if on_cpu(self.codec()) else tr("the graphics card")
        self.trade.setText(tr("High looks cleaner at the same bitrate and works {part} harder. Low leaves {part} "
                              "the most room, a little softer.", part=part))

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

    def _update_rows(self) -> None:
        """Show the rows the chosen encoder reads; the rest would do nothing."""
        from sprigcast.output.recorder import family

        fam = family(self.codec())
        gpu = fam != "x264"
        x = self._expert
        rows = {
            self.quick: self.codec() != "prores_videotoolbox",  # ProRes has one fixed quality
            self.trade: self.codec() != "prores_videotoolbox",
            self.load_row: self._room is not None,
            self.cq_level: self.rate_control.currentData() == "cqp",
        }
        from sprigcast.app.settings_parts import show_row

        for widget, visible in rows.items():
            show_row(self._form, widget, visible)
        fine = {
            self.quality: True,
            self.rate_control: True,
            self.keyint: True,
            self.preset: gpu and fam != "mf",
            self.x264_preset: not gpu,
            self.tuning: fam in ("nvenc", "amf", "qsv"),
            self.x264_tune: not gpu,
            self.multipass: fam == "nvenc",
            self.profile: self.codec() in ("h264_nvenc", "h264_amf", "h264_qsv", "h264_vaapi", "libx264"),
            self.b_frames: fam == "nvenc",
            self.lookahead: fam in ("nvenc", "qsv"),
            self.audio: self._show_audio,
        }
        self._lay_out_fine([w for w, show in fine.items() if show])
        self.adaptive_quant.setVisible(fam in ("nvenc", "amf", "x264"))
        self.steady_bitrate.setVisible(fam in ("nvenc", "amf", "x264") and self.rate_control.currentData() == "cbr")
        self.fine.setVisible(x)
        notes = {
            # x264: the chip already says it runs on the CPU (one line, not two: user 12-23); the why is its tip
            "x264": ("", "x264 encodes on the CPU. It looks great but competes with your game for CPU time."),
            "mf": ("A basic encoder with few options",
                   "Windows Media Foundation has few options of its own. Use NVENC, AMF or Quick Sync if you have them."),
            "svtav1": ("Heavy on the CPU: try a short one first",
                       "SVT-AV1 makes small AV1 files on the CPU. It's heavy: on a slower PC the recording can drop "
                       "frames, so try a short one first."),
        }
        if self.codec() == "prores_videotoolbox":
            text, more = ("For editing: about 1 GB a minute",
                          "ProRes is for editing: about 1 GB a minute at 1080p60. It's recorded as MOV or MKV.")
        elif self.codec().startswith(("hevc", "av1")):
            text, more = ("Smaller files. Old players can't play AV1.",
                          "HEVC and AV1 make smaller files at the same quality. Most editors open them; some older "
                          "players and phones can't play AV1.")
        else:
            text, more = notes.get(fam, ("", ""))
        self.note.setText(tr(text) if text else "")
        self.note.setToolTip(tr(more) if more else "")
        self.chip.setToolTip(tr(more) if more and not text else "")
        self._form.setRowVisible(self.note, bool(text))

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


class SpaceBox(QGroupBox):
    """Space: how big the recordings folder is, how much the drive has left, and how many screenshots and
    clips to keep. The size is counted off the UI thread (a folder of long recordings can be big)."""

    def __init__(self, collection: SceneCollection, folder_edit=None, parent: QWidget | None = None):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QFormLayout

        super().__init__(tr("Space"), parent)
        self._folder_edit = folder_edit
        self._fallback = collection.recording.folder
        form = QFormLayout(self)
        form.setVerticalSpacing(12)
        self.usage = QLabel(tr("Counting…"))
        self.usage.setWordWrap(False)  # (Petal 408) one line
        form.addRow(tt("Recordings"), self.usage)
        rec = collection.recording
        self.keep_screenshots = self._keep_box(rec.keep_screenshots, "screenshots")
        form.addRow(tt("Screenshots"), self.keep_screenshots)
        self.keep_clips = self._keep_box(rec.keep_clips, "clips")
        form.addRow(tt("Clips"), self.keep_clips)
        self.keep_clips.setToolTip(tr("Screenshots and clips go in a folder for each day. With a limit, the oldest "
                                   "are deleted as new ones arrive.\nRecordings are never deleted."))
        self.keep_screenshots.setToolTip(self.keep_clips.toolTip())
        from sprigcast.app.settings_parts import rows_of

        rows_of(form)
        self._result: list = []
        self._poll = QTimer(self, interval=200)
        self._poll.timeout.connect(self._show)
        self._counted = False  # counted once it's seen (Expert): a folder of long recordings is a lot to read
        if folder_edit is not None:
            folder_edit.editingFinished.connect(self.count)

    @staticmethod
    def _keep_box(value: int, what: str) -> QSpinBox:
        box = QSpinBox()
        box.setRange(0, 10000)
        box.setSingleStep(10)
        box.setSpecialValueText(tt("Keep all"))  # (Petal 408) Title Case, as every short value
        box.setPrefix("Keep the last ")
        box.setSuffix(f" {what}")
        box.setValue(max(0, value))
        from sprigcast.app.card import snug_number

        snug_number(box, "Keep the last 10000 screenshots")  # the longest reading of either box: both one width
        return box

    def folder(self):
        from pathlib import Path

        text = self._folder_edit.text().strip() if self._folder_edit is not None else self._fallback
        return Path(text) if text else None

    def count(self) -> None:
        from sprigcast.output import storage

        self._counted = True
        folder = self.folder()
        if folder is None:
            self.usage.setText(tr("Pick a folder above."))
            return
        self.usage.setText(tr("Counting…"))
        result: list = []
        self._result = result

        def work():
            used = storage.folder_size(folder) if folder.is_dir() else 0
            result.append((used, storage.free_bytes(folder)))

        from sprigcast.core import workers

        workers.run(work, name="folder-size")
        self._poll.start()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._counted:
            self.count()

    def _show(self) -> None:
        from sprigcast.output import storage

        if not self._result:
            return
        self._poll.stop()
        used, free = self._result[0]
        # (0.8 flat, Petal 408) short, on one line; the tip says it in full
        text = tt("{size} here", size=storage.size_text(used))
        full = tr("{size} in this folder", size=storage.size_text(used))
        if free is not None:
            text += " · " + tt("{size} free", size=storage.size_text(free))
            full += tr("  ·  {size} free on the drive", size=storage.size_text(free))
        self.usage.setToolTip(full)
        self.usage.setText(text)

    def apply_to(self, collection: SceneCollection) -> None:
        collection.recording.keep_screenshots = self.keep_screenshots.value()
        collection.recording.keep_clips = self.keep_clips.value()


# Settings → Recording → Split files: (label, minutes, GB)
SPLITS = (("Never", 0, 0.0), ("Every 30 min", 30, 0.0), ("Every hour", 60, 0.0), ("Every 2 hours", 120, 0.0),
          ("Every 4 hours", 240, 0.0), ("At 4 GB (FAT32 drives)", 0, 3.9))


def _left(widget: QWidget) -> QWidget:
    """A control at its own width on the left of its row, never stretched or squeezed to the row's."""
    row = QWidget()
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.addWidget(widget)
    line.addStretch(1)
    return row


def _tab_box(widget: QWidget) -> QVBoxLayout:
    box = QVBoxLayout(widget)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(14)
    return box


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


AUDIO_PICKS = (128, 160, 192, 320)
DELAY_PICKS = ((0, "Off"), (10, "10 s"), (30, "30 s"), (60, "60 s"))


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


def place_rows(outputs, canvases) -> list[tuple[str, str, str, str, bool]]:
    """(place, picture, frame rate, bitrate, auto-pilot) for each stream that goes live, in the place list's order."""
    from sprigcast.output.stream import SERVICES

    rows = []
    for o in outputs:
        if o.type != "stream" or not o.enabled or not o.service:
            continue
        canvas = next((c for c in canvases if c.id == o.canvas), None)
        w, h = o.size or ((canvas.width, canvas.height) if canvas else (0, 0))
        fps = o.fps or (canvas.fps if canvas else 0)
        name = SERVICES.get(o.service, SERVICES["custom"]).label
        if o.service == "twitch" and o.enhanced:
            # (Dew's sweep 22) Twitch sets its own bitrate here: Auto-pilot's switch has nothing to do, so not "Off"
            rows.append((name, "Enhanced (Twitch picks)", "Auto", "Auto", None))
            continue
        rows.append((name, f"{o.canvas.capitalize()} {w}×{h}", f"{fps} fps", f"{o.bitrate_kbps} kbps",
                     bool(o.auto_bitrate)))
    return rows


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


class StreamQuality(QWidget):
    """Stream → Quality: How It Looks (one pick for every place), the encoder, and what each place gets. Expert adds
    the encoder's quality steps, the full table, the audio bitrate, the stream delay and Fine tuning."""

    def __init__(self, collection: SceneCollection, encoder_name: str, streaming: bool = False,
                 parent: QWidget | None = None):
        from PySide6.QtWidgets import QGridLayout

        from sprigcast.app.settings_parts import ChoiceTile, Experts, tile_row
        from sprigcast.app.settings_window import CardColumns

        super().__init__(parent)
        box = _tab_box(self)
        self.streaming = streaming
        self._outputs, self._canvases = collection.outputs, collection.canvases
        self.live_ids: set[str] = set()
        self.looks_changed = lambda: None  # set by Settings: Destinations shows the change
        self.banner = QLabel(tr("Twitch Enhanced Broadcasting controls some of these settings"))
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet(theme.NOTE_STYLE + " padding: 10px;")
        self.banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.banner.setToolTip(tr("Twitch picks the resolutions, bitrates, keyframes and B-frames of the Twitch "
                               "output. These settings still apply to your other streams."))
        box.addWidget(self.banner)
        self.banner.setVisible(enhanced_in_use(collection))  # (Dew, build 16) once placed: no flash as a window
        if streaming:
            box.addWidget(_hint(tr("You're live. End the stream to change these.")))
        self.cards = CardColumns()
        self.cards.MIN_COLUMN = 590  # (0.8 flat, Petal) two columns only from a 1500 px window
        box.addWidget(self.cards)
        box.addStretch(1)
        self.experts = Experts()

        # How it looks
        self.looks_box = QGroupBox(tt("How it looks"))
        looks = QVBoxLayout(self.looks_box)
        looks.setContentsMargins(0, 0, 0, 0)
        self.looks: dict[str, ChoiceTile] = {}
        for key, name, side, fps, kbps, _tier in LOOKS:
            tile = self.looks[key] = ChoiceTile(tt(name), f"{side}p · {fps} fps · {kbps:,} kbps")
            tile.clicked.connect(lambda _=False, key=key: self._look_picked(key))
        looks.addWidget(tile_row(list(self.looks.values())))
        self.looks_box.setProperty("pinColumn", 0)  # (0.8 flat) two columns from 1500 px: picture | where it goes
        self.cards.add(self.looks_box)

        # The encoder, one for every place
        self.stream_form = EncoderForm(tt("Encoder"), collection.stream_encoder, encoder_name, streaming=True)
        self.stream_form.setEnabled(not streaming)
        self.stream_form._show_audio = False  # in the Sound card below
        self.stream_form._update_rows()
        self.stream_form.fine.setEnabled(not streaming)
        self.optimize = QPushButton(tt("Optimize again"))
        # (0.8 flat, Petal pc-08) sky blue: it runs a test, as every Apply-like job; beside the trade-off it answers
        self.optimize.setStyleSheet(theme.SMALL_PILL_STYLE + theme.APPLY_COLORS)
        self.optimize.setCursor(Qt.CursorShape.PointingHandCursor)
        self.optimize.setAutoDefault(False)
        self.optimize.setToolTip(tr("Check this PC and pick stream and recording settings that fit it"))
        form = self.stream_form._form
        at, _role = form.getWidgetPosition(self.stream_form.trade)
        if at >= 0:
            form.takeRow(at)
            beside = QWidget()
            line = QHBoxLayout(beside)
            line.setContentsMargins(2, 8, 2, 0)  # (Petal 407) the hint on the rows' left edge, the button clear
            line.setSpacing(14)
            line.addWidget(self.stream_form.trade, 1)
            line.addWidget(self.optimize, 0, Qt.AlignmentFlag.AlignVCenter)
            form.insertRow(at, beside)
        else:
            form.addRow(_left(self.optimize))
        self.stream_form.setProperty("pinColumn", 0)
        self.cards.add(self.stream_form)

        # What each destination gets, read from the place list (its unsaved choices too: show_places)
        self.places_box = QGroupBox(tt("What each destination gets"))
        places = QVBoxLayout(self.places_box)
        places.setContentsMargins(0, 0, 0, 0)
        places.setSpacing(10)
        self.places_grid_holder = QWidget()
        self.places_grid_holder.setObjectName("placesTable")
        # (0.8 flat) a table on the page: its rows split by hairlines, no box round it
        self.places_grid_holder.setStyleSheet("QWidget#placesTable { background: transparent; border: none; }")
        self.places_grid = QGridLayout(self.places_grid_holder)
        self.places_grid.setContentsMargins(2, 0, 2, 0)
        self.places_grid.setHorizontalSpacing(18)
        self.places_grid.setVerticalSpacing(0)
        places.addWidget(self.places_grid_holder)
        self.no_places = _hint(tr("No destinations go live yet."))
        places.addWidget(self.no_places)
        self.upload = QLabel()  # (0.8 flat) the table's last line, in show_places
        self.upload_name = QLabel(tt("Upload used"))
        # (0.8 flat, Petal pc-08) on the section's title line, at its right
        self.change_places = QPushButton(tt("Change in Destinations"), self.places_box)
        self.change_places.setStyleSheet(theme.button_style(11, "2px 11px"))  # LINK_STYLE, snug
        self.change_places.setFixedHeight(22)  # on the title's line, above its hairline
        self.change_places.setCursor(Qt.CursorShape.PointingHandCursor)
        self.change_places.setAutoDefault(False)
        self.go_to_places = lambda: None  # set by Settings: switches to the Places tab
        self.change_places.clicked.connect(lambda: self.go_to_places())
        self.places_box.installEventFilter(self)
        self.places_box.setProperty("pinColumn", 1)
        self.cards.add(self.places_box)

        # Sound: quick picks for the audio bitrate (the full list is under Fine tuning)
        sound = QGroupBox(tt("Sound"))
        sform = QFormLayout(sound)
        self.audio_quick = Segmented([(k, str(k)) for k in AUDIO_PICKS],  # (0.8 flat) the unit sits outside
                                     collection.stream_encoder.audio_kbps)
        self.audio_quick.picked.connect(self._audio_picked)
        self.audio_quick.setEnabled(not streaming)
        self.stream_form.audio.currentIndexChanged.connect(
            lambda _i: self.audio_quick.set_value(self.stream_form.audio.currentData()))
        picks = QWidget()
        picks_line = QHBoxLayout(picks)
        picks_line.setContentsMargins(0, 0, 0, 0)
        picks_line.setSpacing(10)
        picks_line.addWidget(self.audio_quick)
        unit = QLabel(tr("kbps"))
        unit.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        picks_line.addWidget(unit)
        sform.addRow(tt("Audio bitrate"), picks)

        from sprigcast.app.settings_parts import rows_of

        rows_of(sform)
        sound.setProperty("pinColumn", 1)
        self.cards.add(sound)  # (Settings 0.8) Delay is on Going Live › Start and Stop now: delay_card()
        self.cards.add(self.stream_form.fine, wide=True)
        self._expert = False
        self.show_places(collection.outputs, collection.canvases)
        self.set_expert(False)

    def set_expert(self, on: bool) -> None:
        self._expert = on
        self.stream_form.set_expert(on)
        self.experts.show(on)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent

        if watched is self.places_box and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            button = self.change_places  # on the title's line, at the right
            button.adjustSize()
            button.move(self.places_box.width() - button.width(), 0)
            button.raise_()
        return super().eventFilter(watched, event)

    def _audio_picked(self, kbps: int) -> None:
        combo = self.stream_form.audio
        combo.setCurrentIndex(max(0, combo.findData(kbps)))

    # How it looks ------------------------------------------------------------------

    def _follow(self, outputs) -> list:
        """The places a tile changes: those the same as above now (all of them, when none is). One sending right now,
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

    def _show_looks(self) -> None:
        from sprigcast.app import lowend

        lit, tier = look_in_use(self._outputs, self._canvases), lowend.stored_tier()
        places = self._follow(self._outputs)
        for key, _name, side, fps, _kbps, best_for in LOOKS:
            tile = self.looks[key]
            tile.setChecked(key == lit)
            fits = any(look_fits(key, o, self._canvases) is not None for o in places)
            tile.setEnabled(not self.streaming and (fits or key == lit))
            tile.setToolTip("" if fits or not places else
                            tr("Needs a canvas of {side}p at {fps} fps or more: Settings › Canvas", side=side, fps=fps))
            tile.set_chip(tt("Best for your PC") if tier == best_for else "")  # only once Optimize has checked it

    def show_places(self, outputs, canvases) -> None:
        """Fill in the tiles and what each place gets (and the upload it takes) from these places."""
        self._outputs, self._canvases = outputs, canvases
        self._show_looks()
        grid = self.places_grid
        while grid.count():
            item = grid.takeAt(0)
            if item.widget() is not None and item.widget() not in (self.upload, self.upload_name):
                item.widget().hide()  # (Petal 12-29) gone a moment later: until then it drew under the new rows
                item.widget().deleteLater()
        rows = place_rows(outputs, canvases)
        self.places_grid_holder.setVisible(bool(rows))
        self.no_places.setVisible(not rows)
        columns = 5

        def rule(at: int) -> None:  # (0.8 flat) the hairline under a row
            line = QFrame()
            line.setFixedHeight(1)
            line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
            grid.addWidget(line, at, 0, 1, columns)

        for col, title in enumerate(("Destination", "Picture", "Rate", "Bitrate", "Auto-pilot")):
            head = QLabel(tr(title).upper())
            head.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px;"
                               " background: transparent; border: none; padding: 2px 0px 6px 0px;")
            grid.addWidget(head, 0, col)
        rule(1)
        for r, (name, picture, fps, kbps, pilot) in enumerate(rows, start=1):
            cells = [name, picture, fps, kbps, "By Twitch" if pilot is None else "On" if pilot else "Off"]
            for col, text in enumerate(cells):
                label = QLabel(tr(text))
                label.setObjectName("placeCell")
                style = "background: transparent; border: none;"
                if col == 0:
                    style += f" color: {theme.TEXT_BRIGHT}; font-weight: 600;"
                elif col == 4:
                    style += f" color: {theme.ACCENT if pilot else theme.MUTED};"
                    if pilot:  # (0.8 flat) a status dot before On
                        label.setText("● " + label.text())
                        style += " font-weight: 700;"
                label.setStyleSheet(style)
                grid.addWidget(label, 2 * r, col)
            rule(2 * r + 1)
        last = 2 * len(rows) + 2
        self.upload_name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;"
                                       " border: none; padding: 9px 0px;")
        grid.addWidget(self.upload_name, last, 0, 1, 2)
        grid.addWidget(self.upload, last, 2, 1, columns - 2, Qt.AlignmentFlag.AlignRight)
        rule(last + 1)
        grid.setColumnStretch(1, 1)
        audio = self.stream_form.audio.currentData() or 0
        used = sum(o.bitrate_kbps + audio for o in outputs
                   if o.type == "stream" and o.enabled and o.service and not (o.service == "twitch" and o.enhanced))
        about = upload_about_kbps()
        text = f"<b>{used / 1000:.1f} Mbps</b>"
        if about:
            text += f" of about {about / 1000:.0f} Mbps"
        self.upload.setText(tr(text))
        self.upload.setStyleSheet("background: transparent; border: none; font-weight: 800;"
                                  + (f" color: {theme.WARN};" if about and used > about * 0.75 else ""))

    def apply_to(self, collection: SceneCollection) -> None:
        if not self.streaming:
            collection.stream_encoder = self.stream_form.values()


def delay_card(streaming: bool):
    """(Settings 0.8, user OK 12-23) the stream delay, on Going Live › Start and Stop: (card, the seconds box, the
    quick picks). The box is for any number of seconds (Expert); the picks cover most. Locked while live."""
    from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QSpinBox

    from sprigcast.app.segmented import Segmented
    from sprigcast.app.settings_parts import rows_of

    delay = QGroupBox(tt("Delay"))
    form = QFormLayout(delay)
    from sprigcast.output.delay import MAX_DELAY

    spin = QSpinBox()
    spin.setRange(0, MAX_DELAY)
    spin.setSingleStep(5)
    spin.setSpecialValueText(tr("Off"))
    spin.setSuffix(" s")
    spin.setValue(int(stream_delay()))
    spin.setFixedWidth(110)
    spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
    spin.setStyleSheet("QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }")
    spin.setToolTip(tr("Viewers see everything this many seconds late, so nobody can use your stream "
                       "to find you in a game.\nRecordings and clips aren't delayed."))
    spin.setEnabled(not streaming)
    quick = Segmented(list(DELAY_PICKS), spin.value())
    quick.setToolTip(spin.toolTip())
    quick.setEnabled(not streaming)
    quick.picked.connect(spin.setValue)
    spin.valueChanged.connect(quick.set_value)
    delay_row = QHBoxLayout()
    delay_row.setSpacing(12)
    delay_row.addWidget(quick)
    delay_row.addWidget(spin)
    spin.hide()  # (Expert shows it) measured without it: the row's name beside the picks, as Ask Me First's rows
    form.addRow(tt("Viewers see it"), delay_row)
    rows_of(form)
    return delay, spin, quick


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


class FileNamesBox(QGroupBox):
    """File names for recordings and clips (expert)."""

    def __init__(self, parent: QWidget | None = None):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QLineEdit

        from sprigcast.output import naming

        super().__init__(tr("File names"), parent)
        q = QSettings()
        form = QFormLayout(self)
        self.filename = QLineEdit(q.value(FILENAME, naming.RECORDING_PATTERN, type=str))
        self.filename.setPlaceholderText(tr(naming.RECORDING_PATTERN))
        self.filename.setToolTip(tr("Use {date} {time} {canvas}, or {year} {month} {day} {hour} {minute} {second}."))
        form.addRow(tt("Recordings"), self.filename)
        self.replay_prefix = QLineEdit(q.value(REPLAY_PREFIX, naming.REPLAY_PREFIX, type=str))
        self.replay_prefix.setPlaceholderText(tr(naming.REPLAY_PREFIX))
        form.addRow(tt("Clips start with"), self.replay_prefix)
        self.filename_example = _hint("")
        form.addRow("", self.filename_example)
        self.filename.textChanged.connect(self._example)
        self.replay_prefix.textChanged.connect(self._example)
        self._example()

    def _example(self, *_):
        from datetime import datetime

        from sprigcast.output import naming

        saved = dict(naming._patterns)
        naming.set_patterns(self.filename.text(), self.replay_prefix.text())
        when = datetime(2026, 11, 14, 19, 30, 5)
        self.filename_example.setText(tr("{value}.mkv   ·   {value2}.mkv", value=naming.recording_name('horizontal', when), value2=naming.replay_name('vertical', when)))
        naming._patterns.update(saved)

    def apply(self) -> None:
        from PySide6.QtCore import QSettings

        from sprigcast.output import naming

        q = QSettings()
        q.setValue(FILENAME, self.filename.text().strip() or naming.RECORDING_PATTERN)
        q.setValue(REPLAY_PREFIX, self.replay_prefix.text().strip() or naming.REPLAY_PREFIX)
        apply_naming()


class SavedTo(QGroupBox):
    """Recording → Where → Saved To: the folder, and what its drive has left. The drive is
    read off the UI thread; what can't be known (no drive there, recording at a quality, not a bitrate) isn't shown."""

    def __init__(self, page: QWidget, kbps, parent: QWidget | None = None):
        """page: the RecordingPage with the folder's box and its Browse. kbps(): what a recording writes now."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QProgressBar

        from sprigcast.app.settings_parts import rows_of

        super().__init__(tt("Saved to"), parent)
        self.folder_edit, self.kbps = page.folder, kbps
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        form = QFormLayout()
        taken = page.files_form.takeRow(0)
        form.addRow(taken.labelItem.widget(), taken.fieldItem.layout())
        box.addLayout(form)
        rows_of(form)
        # (Petal 12-23) the folder box fills the row and Browse sits at its end: at 1024 a short path left a gap
        line = form.itemAt(0, QFormLayout.ItemRole.SpanningRole) or form.itemAt(0, QFormLayout.ItemRole.FieldRole)
        row = line.widget() if line is not None else None
        if row is not None and row.layout() is not None and row.layout().count() == 2:
            row.layout().setStretch(0, 0)
            row.layout().setStretch(1, 1)
            row.layout().setAlignment(row.layout().itemAt(1).widget(), Qt.AlignmentFlag.AlignVCenter)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(10)
        self.bar.setAccessibleName(tr("Drive space used"))
        box.addWidget(self.bar)
        self.left = QLabel()
        self.left.setStyleSheet("font-weight: 700;")
        self.left.setWordWrap(True)
        box.addWidget(self.left)
        self._space: tuple[int, int] | None = None
        self._asked = None
        self._poll = QTimer(self, interval=80)
        self._poll.timeout.connect(self._answered)
        self.folder_edit.textChanged.connect(lambda _t: self.look())
        self.look()

    def look(self) -> None:
        """The folder changed: its drive, as soon as it answers."""
        import shutil
        from pathlib import Path

        from sprigcast.core import workers

        text = self.folder_edit.text().strip()
        self._space = None
        self.say()
        if not text:
            return

        def read() -> tuple[int, int] | None:
            path = Path(text)
            while not path.exists() and path.parent != path:
                path = path.parent
            try:
                usage = shutil.disk_usage(path)
            except OSError:
                return None
            return usage.free, usage.total

        self._asked = workers.run(read, name="drive-space")
        self._poll.start()

    def _answered(self) -> None:
        if self._asked is None or not self._asked.done():
            return
        self._poll.stop()
        try:
            self._space = self._asked.result()
        except Exception:  # noqa: BLE001 (a drive that went away: nothing said about it)
            self._space = None
        self.say()

    def say(self) -> None:
        from sprigcast.app.garden_check import disk_low, recording_hours
        from sprigcast.output import storage

        known = self._space is not None and self._space[1] > 0
        self.bar.setVisible(known)
        self.left.setVisible(known)
        if not known:
            return
        free, total = self._space
        hours = recording_hours(free / 2**30, self.kbps())
        low = disk_low(free / 2**30, hours)
        self.bar.setValue(round(1000 * (1 - free / total)))
        self.bar.setStyleSheet(f"QProgressBar {{ background: {theme.TRACK}; border: none; border-radius: 5px; }}"
                               f"QProgressBar::chunk {{ background: {theme.WARN if low else theme.ACCENT};"
                               " border-radius: 5px; }")
        text = tr("{size} free", size=storage.size_text(free))
        if hours is not None:
            text += " · " + (tr("about {n} hours", n=int(hours)) if hours >= 2 else
                             tr("about {n} minutes", n=int(hours * 60)))
        self.left.setText(tt(text))


class RecordingTabs(QWidget):
    """Settings → Recording: Where (the folder and the file), Quality (the picture and its encoder) and Clips. The
    folder, file and picture boxes are the RecordingPage's passed in. Each tab's page is in insides; Settings puts it
    in the tab in a scroll area."""

    TABS = ("What to Record", "Picture and Encoder", "Clips")  # (0.8) was Where, Quality, Clips

    def __init__(self, collection: SceneCollection, encoder_name: str, recording_page: QWidget,
                 recording: bool = False, parent: QWidget | None = None, parts_later: bool = False):
        """parts_later: the encoder, source, space and file name boxes and the Clips tab are made by later
        (one part each, Settings makes them a tick apart: SettingsWindow._slice) or by finish()."""
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.recording_dialog import switch_row
        from sprigcast.app.settings_parts import Experts, rows_of, short_tabs
        from sprigcast.app.settings_window import CardColumns

        super().__init__(parent)
        self.later: list = []
        self._expert = False
        self.experts = Experts()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.tabs = short_tabs()
        root.addWidget(self.tabs)
        self.insides = [QWidget() for _ in self.TABS]
        where_tab, quality_tab, clips_tab = self.insides
        for name in self.TABS:
            holder = QWidget()
            QVBoxLayout(holder).setContentsMargins(0, 0, 0, 0)
            self.tabs.addTab(holder, tt(name))
            self.tabs.tabBar().setTabData(self.tabs.count() - 1, name)
        rec = collection.recording
        self.cards, self.quality_cards = CardColumns(), CardColumns()
        for tab, cards in ((where_tab, self.cards), (quality_tab, self.quality_cards)):
            box = _tab_box(tab)
            if recording:
                box.addWidget(_hint(tr("Recording now. Stop the recording to change these.")))
            box.addWidget(cards)
            box.addStretch(1)
        files, picture = recording_page.files_card, recording_page.picture_card
        files_form, picture_form = recording_page.files_form, recording_page.picture_form
        what, what_form = recording_page.what_card, recording_page.what_form

        # Where: the folder and its drive
        def kbps() -> int | None:
            """What a recording writes a second as the page is set now; None at a quality rather than a bitrate."""
            form = self.__dict__.get("record_form")
            enc = form.values() if form is not None else rec.encoder
            if enc.rate_control == "cqp":
                return None
            shapes = sum(b.isChecked() for b in recording_page.canvas_boxes.values()) or 1
            return shapes * (recording_page.bitrate.value() + enc.audio_kbps * max(1, len(self.record_tracks.value())))

        # The file: its type, when a new one starts, and its sound
        self.split = QComboBox()
        for label, minutes, gb in SPLITS:
            self.split.addItem(tr(label), (minutes, gb))
        here = next((i for i, (_l, m, g) in enumerate(SPLITS) if (m, g) == (rec.split_minutes, rec.split_gb)), None)
        if here is None:  # set some other way (a file edited by hand): shown as it is
            self.split.addItem((tr("Every {split_minutes} min", split_minutes=rec.split_minutes) if rec.split_minutes else tr("At {split_gb} GB", split_gb=format(rec.split_gb, 'g'))),
                               (rec.split_minutes, rec.split_gb))
            here = self.split.count() - 1
        self.split.setCurrentIndex(here)
        from sprigcast.app.card import snug_combo

        snug_combo(self.split)  # as long as its longest choice (user 2026-12-03)
        self.split.setToolTip(tr("A new file starts with nothing lost between them.\n"
                              "Drives formatted FAT32 can't hold a file over 4 GB."))
        files_form.addRow(tt("Split files"), self.split)
        # Which tracks the file keeps, each its own in an editor (user 2026-12-14); also under Tools → Sound →
        # Tracks, "In recordings": the one changed is the one kept.
        from sprigcast.app.track_picker import TrackPicker

        self.record_tracks = TrackPicker(collection, rec.audio_tracks)  # any of them, track 1 too (user 2026-12-15)
        self._tracks_loaded = self.record_tracks.value()
        self.record_tracks.setToolTip(tr("Each track picked is its own track in the file, so an editor shows them "
                                         "apart.\nWhat goes on each track is set in Tools → Sound → Tracks."))
        what_form.addRow(tt("Sound tracks"), self.record_tracks)
        # (creator list P1) the recording as just its sound: no picture, no video encoder (podcasts, music)
        self.sound_only = Segmented([("off", "Off"), ("wav", "WAV"), ("flac", "FLAC"), ("mp3", "MP3")],
                                    rec.sound_only)
        self.sound_only.setAccessibleName(tt("Sound only"))
        self.sound_only.setToolTip(tr("Record just the sound, with no picture: lighter, and ready for a podcast.\n"
                                      "WAV is the best quality, FLAC is smaller with nothing lost, MP3 is smallest."))
        what_form.addRow(tt("Sound only"), self.sound_only)
        self.sound_only.picked.connect(lambda choice: recording_page.follow_sound_only(choice))
        # (creator list P2) each mic as its own WAV beside the recording, after its filters, for editing
        self.mic_files = Switch()
        self.mic_files.setAccessibleName(tr("Also save each mic as its own WAV (for editing)"))
        self.mic_files.setToolTip(tr("Each mic also gets its own WAV file beside the recording, after its filters "
                                     "and volume, so you can fix one voice without the rest."))
        self.mic_files.setChecked(rec.mic_files)
        switch_row(what_form, tt("Each mic as its own WAV"), self.mic_files)
        # (user 2026-12-15 "what does the each mic as its own wav toggle mean?") say it on the page, not only in a tip
        mic_note = _hint(tr("Saves one more WAV per mic next to the recording, after its filters, "
                            "so an editor can fix one voice without the rest."))
        mic_note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)  # right under its switch
        what_form.addRow(mic_note)
        self.saved_to = SavedTo(recording_page, kbps)
        rows_of(files_form)
        rows_of(what_form)
        page = recording_page

        # Picture and Encoder: first, what a recording made while live really uses (user 12-23: the cards below
        # looked in use while live, and they rest then). Its own card, with what it borrows read from Going Live.
        live_card = QGroupBox(tt("While you're live"))
        live_form = QFormLayout(live_card)
        live_form.setVerticalSpacing(12)
        self.same_as_stream = Switch()  # the mockup's switch (user 2026-12-03)
        self.same_as_stream.setAccessibleName(tt("Record with the stream's settings"))
        self.same_as_stream.setToolTip(tr("A recording made while you're live writes what the stream sends, with no "
                                          "second encoder: lighter on your computer."))
        self.same_as_stream.setChecked(rec.same_as_stream)
        switch_row(live_form, tt("Record with the stream's settings"), self.same_as_stream)
        self.same_note = _hint(stream_settings_words(collection))
        self.same_note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        live_form.addRow(self.same_note)
        rows_of(live_form)
        self.live_card = live_card

        def tag(on: bool) -> None:
            """With it on, the cards below are only for recording without going live: their titles say so."""
            rest = " · " + tr("Without Going Live") if on else ""
            picture.setTitle(tt("Picture") + rest)
            form = self.__dict__.get("record_form")
            if form is not None:
                form.setTitle(tt("Encoder") + rest)
            self.same_note.setText(stream_settings_words(collection) if on else
                                   tr("Off: a recording made while you're live uses its own encoder and the "
                                      "settings below, which works your computer harder."))
        self._tag = tag
        self.same_as_stream.toggled.connect(tag)
        tag(rec.same_as_stream)
        rows_of(picture_form)
        self.saved_to.setEnabled(not recording)
        files.setEnabled(not recording)
        picture.setEnabled(not recording)
        what.setEnabled(not recording)
        self.cards.add(what)  # (0.8) first: what gets recorded
        self.cards.add(self.saved_to)
        self.cards.add(files)
        live_card.setEnabled(not recording)
        self.quality_cards.add(live_card, wide=True)
        self.quality_cards.add(picture)
        self.recording = recording
        page.bitrate.valueChanged.connect(lambda _v: self.saved_to.say())
        self.record_tracks.changed.connect(lambda _v: self.saved_to.say())
        for pill in page.canvas_boxes.values():
            pill.toggled.connect(lambda _v: self.saved_to.say())

        def encoder():
            self.record_form = EncoderForm(tt("Encoder"), rec.encoder, encoder_name)
            self.record_form.setEnabled(not recording)
            self.record_form.set_expert(self._expert)
            self.record_form.fine.setEnabled(not recording)
            self.quality_cards.add(self.record_form)
            self.quality_cards.add(self.record_form.fine, wide=True)
            self._tag(self.same_as_stream.isChecked())
            self.record_form.rate_control.currentIndexChanged.connect(lambda _i: self.saved_to.say())

        def sources():
            from sprigcast.app.source_record_box import SourceRecordBox

            self.source_record = SourceRecordBox(collection)
            self.source_record.setEnabled(not recording)
            self.cards.add(self.source_record)

        def space():
            self.space = SpaceBox(collection, recording_page.folder)
            self.cards.add(self.space)

        def names():
            self.names = FileNamesBox()
            self.cards.add(self.names)
            self.experts.add(self.names)

        def clips():
            # (user 2026-12-15 "the clip section ... all clipped and all over the place and off brand") cards with
            # names on the left like the Recording tab, each control on a line of its own room
            clips_box = _tab_box(clips_tab)
            clip_cards = CardColumns()
            main_card, when_card = self._clips_group(collection)
            clip_cards.add(main_card, wide=True)
            clip_cards.add(when_card)
            clips_box.addWidget(clip_cards)
            clips_box.addStretch(1)

        parts = [encoder, sources, space, names, clips]
        if parts_later:
            self.later = parts
        else:
            for part in parts:
                part()

    def __getattr__(self, name: str):
        """A box asked for before its part was made (parts_later): make them now."""
        later = self.__dict__.get("later")
        if not later or name.startswith("_"):
            raise AttributeError(name)
        self.finish()
        return object.__getattribute__(self, name)

    def take_part(self) -> None:
        """Make the next part still waiting (parts_later)."""
        if self.later:
            self.later.pop(0)()

    def finish(self) -> None:
        while self.later:
            self.take_part()

    def set_expert(self, on: bool) -> None:
        self._expert = bool(on)
        if "record_form" in self.__dict__:
            self.record_form.set_expert(on)
        self.experts.show(on)

    def show_tab(self, name: str) -> None:
        self.tabs.setCurrentIndex(self.TABS.index(name) if name in self.TABS else 0)

    def apply_to(self, collection: SceneCollection) -> None:
        self.finish()
        if not self.recording:
            collection.recording.encoder = self.record_form.values()
            self.source_record.apply_to(collection)
            collection.recording.same_as_stream = self.same_as_stream.isChecked()
            collection.recording.split_minutes, collection.recording.split_gb = self.split.currentData()
            collection.recording.sound_only = self.sound_only.value() or "off"
            collection.recording.mic_files = self.mic_files.isChecked()
            if self.record_tracks.value() != self._tracks_loaded:
                collection.recording.audio_tracks = self.record_tracks.value()
                collection.recording.voice_track = 3 in collection.recording.audio_tracks
        picked = self.clip_length.checkedId()
        collection.recording.replay_seconds = self.clip_seconds.value() if picked == 0 else picked
        collection.recording.clips_folder = self.clips_folder.text().strip()
        collection.recording.clip_tracks = self.clip_tracks.value()
        collection.recording.clip_shapes = self.clip_shapes.checkedButton().property("shape")
        collection.recording.clips_on_start = self.clips_on_start.isChecked()
        collection.recording.clips_idle_minutes = int(self.clips_idle.currentData())
        if getattr(self, "clips_feature", None) is not None:
            from sprigcast.app import features

            features.set_on("clips", self.clips_feature.isChecked())
        self.space.apply_to(collection)
        self.names.apply()

    def _clips_group(self, collection: SceneCollection) -> tuple[QGroupBox, QGroupBox]:
        """Clips: how long, which shapes, their sound and folder in one card; ready when SprigCast opens and when
        they pause in another. Names on the left, as the Recording tab's cards (user 2026-12-15: nothing clipped)."""
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.recording_dialog import switch_row
        from sprigcast.app.segmented import Segmented

        group = QGroupBox(tt("Clips"))
        form = QFormLayout(group)
        form.setVerticalSpacing(12)
        form.setHorizontalSpacing(18)
        when = QGroupBox(tt("Ready and Paused"))
        when_form = QFormLayout(when)
        when_form.setVerticalSpacing(12)
        when_form.setHorizontalSpacing(18)
        seconds_now = collection.recording.replay_seconds
        current = seconds_now if seconds_now in CLIP_LENGTHS else 0  # 0: Custom, your own seconds
        lengths = Segmented([*((n, f"{n} s") for n in CLIP_LENGTHS), (0, "Custom")], current)
        self.clip_length = lengths.group
        for seconds, button in lengths.buttons.items():
            self.clip_length.setId(button, seconds)
        self.clip_seconds = QSpinBox()
        self.clip_seconds.setRange(*CLIP_CUSTOM)
        self.clip_seconds.setSuffix(" s")
        self.clip_seconds.setValue(max(CLIP_CUSTOM[0], min(CLIP_CUSTOM[1], seconds_now)) if current == 0 else 90)
        self.clip_seconds.setToolTip(tr("Your own clip length, 5 to 600 seconds (10 minutes).\n"
                                        "Longer clips use more disk space while clips are ready."))
        self.clip_seconds.setAccessibleName(tr("Clip length in seconds"))
        if current != 0:  # (only hidden here: shown before it's placed, Windows flashed it as a window, Dew build 15)
            self.clip_seconds.hide()
        # Snug and centred beside the length pills, the same height and roundness (user 2026-12-15: "the seconds is
        # not clipped to the edge with that long box size it properly").
        self.clip_seconds.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pill_height = lengths.sizeHint().height()
        self.clip_seconds.setFixedWidth(self.clip_seconds.fontMetrics().horizontalAdvance("600 s") + 44)
        self.clip_seconds.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)  # the pills' height
        self.clip_seconds.setStyleSheet(f"QSpinBox {{ border-radius: {pill_height // 2 - 2}px; padding: 0px; font-weight: 700; }}"
                                        "QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }")
        # The limit said where it's typed, not only in the tooltip (user 2026-12-15: "a message saying what the
        # limit is"); a number past it is shown at the limit when the box is left.
        self.clip_limit = QLabel(tr("{low} to {high} seconds", low=CLIP_CUSTOM[0],
                                    high=CLIP_CUSTOM[1]))
        self.clip_limit.setObjectName("hint")
        self.clip_limit.setStyleSheet(f"color: {theme.MUTED};")
        if current != 0:  # (as clip_seconds: hidden only, until it's placed)
            self.clip_limit.hide()
        lengths.picked.connect(lambda value: (self.clip_seconds.setVisible(value == 0),
                                              self.clip_limit.setVisible(value == 0),
                                              value == 0 and self.clip_seconds.setFocus()))
        length_row = QWidget()
        length_line = QHBoxLayout(length_row)
        length_line.setContentsMargins(0, 0, 0, 0)
        length_line.setSpacing(10)
        lengths.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)  # every pill whole, never squeezed
        length_line.addWidget(lengths)
        length_line.addWidget(self.clip_seconds)
        length_line.addWidget(self.clip_limit)
        length_line.addStretch(1)
        shapes = Segmented([("both", "Both"), ("horizontal", "Horizontal"), ("vertical", "Vertical")],
                           collection.recording.clip_shapes)
        shapes.setToolTip(tr("Both: two files from the same moment, one wide and one tall.\n"
                             "Horizontal for YouTube and highlights, Vertical for TikTok, Shorts and Reels."))
        self.clip_shapes = shapes.group
        for key, button in shapes.buttons.items():
            button.setProperty("shape", key)
        self.clips_on_start = Switch()
        self.clips_on_start.setToolTip(tr("Otherwise the first press of Clips on Live gets them ready"))
        self.clips_on_start.setChecked(collection.recording.clips_on_start)
        self.clips_idle = QComboBox()
        for minutes, label in ((5, "After 5 minutes"), (15, "After 15 minutes"), (30, "After 30 minutes"), (0, "Never")):
            self.clips_idle.addItem(tr(label), minutes)
        idle = collection.recording.clips_idle_minutes
        self.clips_idle.setCurrentIndex(max(0, self.clips_idle.findData(idle if idle in (0, 5, 15, 30) else 15)))
        from sprigcast.app.card import snug_combo

        snug_combo(self.clips_idle)
        self.clips_idle.setToolTip(tr("While nothing is streamed or recorded and no clip is saved, clips pause to\n"
                                   "save memory and the graphics card. They come back when you go live or record."))
        shapes.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        from sprigcast.app import features

        # (Settings 0.8, user OK 12-23) Clips' own On switch, moved here from General › Features
        self.clips_feature = Switch()
        self.clips_feature.setChecked(features.on("clips"))
        self.clips_feature.setToolTip(tr("Off: hidden from Live and nothing of it is loaded"))
        self.clips_feature.setAccessibleName(tt("Clips On"))  # (Dew 12-23) read out by its name, not its tooltip
        switch_row(form, tt("Clips On"), self.clips_feature)
        form.addRow(tt("Length"), length_row)
        form.addRow(tt("Shapes"), _left(shapes))
        from sprigcast.app.track_picker import TrackPicker

        self.clip_tracks = TrackPicker(collection, collection.recording.clip_tracks, with_mix=True)
        self.clip_tracks.setToolTip(tr("Which sound a clip keeps. Clips mix is everything clips hear as one track; "
                                       "each track picked is\nits own track in the file, so an editor shows them "
                                       "apart (game and mic only: pick those tracks).\nWhat goes on each track "
                                       "is set in Tools → Sound → Tracks."))
        self.clip_tracks.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        form.addRow(tt("Sound tracks"), _left(self.clip_tracks))
        form.addRow(tt("Save clips to"), self._clips_folder_row(collection))
        switch_row(when_form, tt("Ready when SprigCast opens"), self.clips_on_start)
        when_form.addRow(tt("Pause when unused"), _left(self.clips_idle))
        when_form.addRow("", _hint(tr("Paused clips save memory and graphics work. They come back when you go "
                                      "live or record.")))
        from sprigcast.app.settings_parts import rows_of

        for each in (form, when_form):
            rows_of(each)
        return group, when

    def _clips_folder_row(self, collection: SceneCollection) -> QWidget:
        """Save clips to: a folder of your own, or (empty) the recordings folder's Clips (user 2026-12-14)."""
        from PySide6.QtWidgets import QFileDialog

        from sprigcast.app.lowend import recordings_folder

        # (Petal 12-23) Saved To's shape: the box fills the row, Browse and Use Default at its end, one line
        row = QWidget()
        row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        self.clips_folder = QLineEdit(collection.recording.clips_folder)
        self.clips_folder.setPlaceholderText(str(recordings_folder(collection) / "Clips"))
        self.clips_folder.setToolTip(tr("Empty: the Clips folder inside your recordings folder"))
        self.clips_folder.setAccessibleName(tr("Clips folder"))
        self.clips_folder.setMinimumWidth(200)
        line.addWidget(self.clips_folder, 1)
        from sprigcast.app.card import browse_pill, default_pill

        browse = browse_pill()

        def pick() -> None:
            start = self.clips_folder.text().strip() or self.clips_folder.placeholderText()
            path = QFileDialog.getExistingDirectory(self, tr("Save clips to"), start)
            if path:
                self.clips_folder.setText(path)

        browse.clicked.connect(pick)
        line.addWidget(browse)
        default = default_pill()
        default.setToolTip(tr("Back to the Clips folder inside your recordings folder"))
        default.clicked.connect(self.clips_folder.clear)
        line.addWidget(default)
        return row


def enhanced_in_use(collection: SceneCollection) -> bool:
    return any(o.type == "stream" and o.enabled and o.service == "twitch" and o.enhanced for o in collection.outputs)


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


CAMERA_BOX_W = 330  # Shows and Sound to (V1 mockup 35)


def needed_command(why: str) -> str:
    """The terminal line inside a "needs" note ("… (Ubuntu: sudo apt install v4l2loopback-dkms) …"), for its own
    box with Copy; "" when there's none."""
    import re

    found = re.search(r"(sudo [^()\n]+?)(?:\)|,|\.(?:\s|$)|$)", why or "")
    return found.group(1).strip() if found else ""


class CameraTab(QWidget):
    """Virtual camera: set it up once (administrator prompt), then switch it on or off."""

    def __init__(self, collection: SceneCollection | None = None, parent: QWidget | None = None):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QPushButton

        from sprigcast.output import virtualcam

        super().__init__(parent)
        self.vc = virtualcam
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 4, 0, 0)
        box.setSpacing(14)
        from sprigcast.app.live_stage import Switch

        group = QGroupBox(tt("SprigCast Camera"))
        inner = QVBoxLayout(group)
        inner.setSpacing(12)
        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        from sprigcast.app import features

        # (Settings 0.8, user OK 12-23) the virtual camera's own On switch, moved here from General › Features: off,
        # it's hidden from Live and nothing of it is loaded
        self.feature = Switch()
        self.feature.setChecked(features.on("camera"))
        self.feature.setToolTip(tr("Off: hidden from Live and nothing of it is loaded"))
        self.feature.setAccessibleName(tt("Virtual Camera On"))  # (Dew 12-23) read out by its name, not its tooltip
        form.addRow(tt("Virtual Camera On"), self.feature)
        self.on = Switch()  # a whole feature on or off: a switch (Settings redesign, 2026-11-19)
        self.on.setChecked(camera_wanted())
        self.on_text = QLabel()
        on_row = QHBoxLayout()
        on_row.setSpacing(10)
        on_row.addWidget(self.on)
        on_row.addWidget(self.on_text)
        on_row.addStretch(1)
        # (Dew 12-23) apart from Virtual Camera On (loads it): this one starts the camera
        self.on.setAccessibleName(tt("Start Camera"))
        form.addRow(tt("Start Camera"), on_row)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(tt("Status"), self.status)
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
        current = self.shows.findData(camera_choice())
        self.shows.setCurrentIndex(max(0, current))
        from sprigcast.app.card import ARROW_W, FIELD_SIDES, _metrics

        # the mockup's width, not the card's (V1 mockup 35); wider where this PC's font needs it for the first
        # choice, and its list as wide as its longest choice (Lichen, Ubuntu: "Shows" was cut at both sizes)
        self.shows.setFixedWidth(max(CAMERA_BOX_W, _metrics(self.shows).horizontalAdvance(self.shows.itemText(0))
                                     + FIELD_SIDES + ARROW_W))
        self.shows.view().setMinimumWidth(self.shows.view().sizeHintForColumn(0) + 24)
        form.addRow(tt("Shows"), self.shows)
        self.sound = QComboBox()
        self.sound.addItem(tr("Not sent"), "")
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
        form.addRow(tt("Sound to"), self.sound)
        inner.addLayout(form)
        inner.addStretch(1)
        # Setup, its own card beside the camera (V1 mockup 35): which apps list it, set up or update and remove,
        # and Windows' camera privacy when it blocks it.
        setup_card = QGroupBox(tt("Setup"))
        setup_box = QVBoxLayout(setup_card)
        setup_form = QFormLayout()
        setup_box.addLayout(setup_form)
        setup_box.addStretch(1)  # rows keep their height when the card matches the camera card's
        setup_form.setHorizontalSpacing(18)
        setup_form.setVerticalSpacing(12)
        setup_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setup_form = setup_form
        works = QHBoxLayout()
        works.setSpacing(8)
        self.works_with: list[QLabel] = []
        own = ("TikTok LIVE Studio",) if systems.is_windows() else ("FaceTime",) if systems.is_mac() else ()
        for name in own + ("Zoom", "Discord", "OBS", "Browsers"):
            chip = QLabel(tr(name))
            chip.setObjectName("worksWith")
            chip.setToolTip(tr("Lists it as \u201cSprigCast Camera\u201d. If the app wants another shape than what "
                            "it shows, you get black bars instead of a stretched picture."))
            works.addWidget(chip)
            self.works_with.append(chip)
        works.addStretch(1)
        setup_form.addRow(tt("Works with"), works)
        # How to use it, on every system (user 2026-12-03: Setup shouldn't sit half empty).
        self.how_to = QLabel(tr("In the app, pick \u201cSprigCast Camera\u201d as the camera."))
        self.how_to.setObjectName("setupNote")
        self.how_to.setWordWrap(True)
        setup_form.addRow(tt("How to"), self.how_to)
        # What this computer still needs before the camera works (Linux: v4l2loopback; a Mac: the app in
        # Applications), here rather than as a long line under Status.
        self.needs = QLabel()
        self.needs.setObjectName("setupNote")
        self.needs.setWordWrap(True)
        setup_form.addRow(tt("Needs"), self.needs)
        command_row = QHBoxLayout()
        command_row.setSpacing(10)
        self.command = QLabel()
        self.command.setObjectName("setupCommand")
        self.command.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        command_row.addWidget(self.command)
        self.copy_command = QPushButton(tt("Copy"))
        self.copy_command.setStyleSheet(theme.PILL_STYLE)
        self.copy_command.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_command.clicked.connect(self._copy_command)
        command_row.addWidget(self.copy_command)
        command_row.addStretch(1)
        command_row.setContentsMargins(0, 0, 0, 0)  # its name lines up with the buttons
        self.command_row = QWidget()
        self.command_row.setLayout(command_row)
        setup_form.addRow(tt("Command"), self.command_row)
        setup_card.setStyleSheet(f"QLabel#worksWith {{ color: {theme.TEXT_BRIGHT}; background: {theme.RAISED};"
                                 f" border: 1px solid {theme.FIELD_EDGE}; border-radius: 12px; padding: 4px 11px;"
                                 " font-weight: 600; }"
                                 f"QLabel#setupNote {{ color: {theme.TEXT}; }}"
                                 f"QLabel#setupCommand {{ color: {theme.TEXT_BRIGHT}; background: {theme.FIELD};"
                                 f" border: 1px solid {theme.FIELD_EDGE}; border-radius: 9px; padding: 6px 12px;"
                                 f" {theme.MONO_CSS} }}")
        row = QHBoxLayout()
        row.setSpacing(10)
        self.setup = QPushButton(tt("Set up the camera"))
        self.setup.setStyleSheet(theme.PILL_STYLE)
        self.setup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setup.clicked.connect(self._set_up)
        row.addWidget(self.setup)
        self.remove = QPushButton(tt("Remove"))
        self.remove.setStyleSheet(theme.REMOVE_PILL)  # (user 2026-12-02: Remove buttons are red)
        self.remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove.clicked.connect(self._remove)
        row.addWidget(self.remove)
        row.addStretch(1)
        row.setContentsMargins(0, 0, 0, 0)  # its name lines up with the buttons
        self.setup_row = QWidget()
        self.setup_row.setLayout(row)
        setup_form.addRow(tt("Camera"), self.setup_row)
        self.privacy = QPushButton(tt("Open settings"))
        self.privacy.setToolTip(tr("Windows Settings → Privacy & security → Camera"))
        self.privacy.setStyleSheet(theme.PILL_STYLE)
        self.privacy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.privacy.clicked.connect(lambda: self.vc.open_privacy_settings())
        privacy_row = QHBoxLayout()
        privacy_row.addWidget(self.privacy)
        privacy_row.addStretch(1)
        privacy_row.setContentsMargins(0, 0, 0, 0)  # its name lines up with the buttons
        self.privacy_row = QWidget()
        self.privacy_row.setLayout(privacy_row)
        setup_form.addRow(tt("Privacy"), self.privacy_row)
        # A Mac turns the camera on only once it's allowed in System Settings (Login Items & Extensions); macOS
        # opens that page itself when it asks, and this button opens it again.
        self.allow = QPushButton(tt("Open System Settings"))
        self.allow.setToolTip(tr("System Settings → General → Login Items & Extensions → Camera Extensions: "
                                 "turn SprigCast Camera on"))
        self.allow.setStyleSheet(theme.PILL_STYLE)
        self.allow.setCursor(Qt.CursorShape.PointingHandCursor)
        self.allow.clicked.connect(self._open_mac_settings)
        allow_row = QHBoxLayout()
        allow_row.addWidget(self.allow)
        allow_row.addStretch(1)
        allow_row.setContentsMargins(0, 0, 0, 0)  # its name lines up with the buttons
        self.allow_row = QWidget()
        self.allow_row.setLayout(allow_row)
        setup_form.addRow(tt("Allow"), self.allow_row)
        # (Lichen, Ubuntu build 21) each system's own setup: Program Files on Windows, a camera extension on a Mac,
        # the v4l2loopback camera module on Linux
        import sys

        how = {"win32": "Copies the camera into Program Files and registers it with Windows, which asks for "
                        "permission once.",
               "darwin": "Turns on SprigCast's camera extension. macOS asks you to allow it once in System "
                         "Settings."}.get(sys.platform, "Loads the v4l2loopback camera module, which asks for your "
                                                        "password once.")
        self.setup.setToolTip(tr(how) + "\n" + tr("It uses no memory or CPU until an app opens it."))
        from sprigcast.app.settings_window import CardColumns

        self.cards = CardColumns()
        self.cards.MIN_COLUMN = 590  # (0.8 flat, Petal) two columns only from a 1500 px window
        self.cards.add(group)
        self.cards.add(setup_card)
        box.addWidget(self.cards)
        box.addStretch(1)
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
        self.needs.setText(tr(why) if not ok else "")
        self.command.setText(command)
        self.setup_form.setRowVisible(self.needs, not ok)
        self.setup_form.setRowVisible(self.command_row, bool(command))
        if not ok:
            text = "Not ready yet. See Setup."
        elif not installed:
            text = "Not set up yet"
        elif self.vc.needs_update():
            text = "Set up, but this SprigCast has a newer camera. Press Update."
        else:
            text = "Ready" if self.on.isChecked() else "Set up"
        blocked = self.vc.privacy_block() if ok else ""
        if blocked:
            text = f"{blocked} Windows won't add SprigCast Camera until you turn it on."
        elif installed and self.vc.state.privacy_failed:
            text = "Windows blocked the camera. Its camera settings may say why."
        ready = text == "Ready"
        self.status.setText((f"\u25cf  {text}" if ready else tr(text)))
        self.on_text.setText((tr("On") if self.on.isChecked() else tr("Off")))
        # Windows' camera privacy page: never offered on a Mac or Linux (Lichen, Ubuntu build 22)
        self.privacy.setVisible(systems.is_windows() and (bool(blocked) or self.vc.state.privacy_failed))
        colour = theme.ACCENT if ready else theme.MUTED if installed or not ok else theme.TEXT
        self.status.setStyleSheet(f"color: {colour}; font-weight: {600 if ready else 400}")
        self.setup.setVisible(ok and (not installed or self.vc.needs_update()))
        self.setup.setText((tt("Update the camera") if installed else tt("Set up the camera")))
        self.remove.setVisible(ok and installed)
        self.setup_form.setRowVisible(self.setup_row, self.setup.isVisibleTo(self) or self.remove.isVisibleTo(self))
        self.setup_form.setRowVisible(self.privacy_row, self.privacy.isVisibleTo(self))
        self.setup_form.setRowVisible(self.allow_row, systems.is_mac() and ok and not installed)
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
            self.status.setText(tr(systems.on_windows("Waiting for Windows… say Yes on its prompt.",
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
