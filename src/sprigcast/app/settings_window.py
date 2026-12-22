"""The Settings window: one place for every option, a page for each topic picked from the side.

Seven pages, each answering one question: General (how the app behaves, and This PC), Appearance (theme, text
size and colors), Stream (where you go live and how good), Audio, Video (canvases and the virtual camera), Recording (where recordings and clips
go, and how good) and Connections. Hotkeys has a window of its own (General opens it), and the plugin store is in Tools → Plugins.

Rows most people never need (encoder internals, output scaling, ports...) show only with Expert settings
on, a tick at the bottom that's remembered. OK and Apply write the changes into the scene collection and
QSettings; the main window then refreshes itself (see MainWindow._after_settings).
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

from PySide6.QtCore import QSettings, QSize, QStringListModel, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QBoxLayout,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QGridLayout,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import autostart, priority, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.core import systems
from sprigcast.app import message as msgbox
from sprigcast.app.badged import BadgedGroup
from sprigcast.app.segmented import Segmented, room_for_bold
from sprigcast.app.live_stage import Switch, heading
from sprigcast.app.output_page import (  # noqa: F401 (stream_delay and apply_naming are imported from here)
    CameraTab,
    RecordingTabs,
    StreamQuality,
    _scrolled,
    apply_naming,
    stream_delay,
)
from sprigcast.app.recording_dialog import RecordingPage
from sprigcast.app.stream_dialog import StreamPage
from sprigcast.app.theme import THEMES, chosen_theme
from sprigcast.core.scene import SceneCollection
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

TABS = ["General", "Appearance", "Stream", "Audio", "Video", "Recording", "Connections"]
# Older names, and the windows that left Settings, land somewhere sensible ("Tab/Sub": a page's own tab).
TAB_ALIASES = {"Output": "Stream/Quality", "Clips": "Recording/Clips", "Replay": "Recording/Clips",
               "Advanced": "General", "Camera": "Video/Virtual camera", "Hotkeys": "General", "Plugins": "General",
               "Accounts": "Stream/Destinations"}  # sign-in is on each place now (user, 2026-11-19)
ABOUT = {  # one line under each page's title
    "General": "How SprigCast behaves, and how much this PC carries.",
    "Appearance": "How SprigCast looks: theme, text size and colors.",
    "Stream": "Where you go live, and how good it looks.",
    "Recording": "Where recordings and clips go, and how good they look.",
    "Audio": "Devices, sounds and the tracks they go on.",
    "Video": "Your canvases and the virtual camera.",
    "Connections": "Let other apps control SprigCast, and pair the Twitch extension.",
}
EXPERT = "settings/expert"  # QSettings: show the expert rows
PREVIEW_LIVE = "general/preview_live"  # QSettings: how the previews draw while live or recording
PREVIEW_SHOWN = "live/preview"  # QSettings: the Live screen's previews on or off, any time (right-click → Preview)
PREVIEW_CHOICES = {"smooth": "Smooth (30 fps)", "light": "Light (15 fps)"}  # while live; "off" is the switch
PREVIEW_PICKS = {"smooth": "Smooth 30 fps", "light": "Light 15 fps"}  # the quick picks' own words (mockup 26)
PREVIEW_FPS = {"smooth": 30, "light": 15, "off": 0}

# Settings search: what you might type, and where it lives ("Tab/Sub"). expert: shown only with Expert on.
SEARCH: list[tuple[str, str, bool]] = [
    ("Theme", "Appearance", False), ("Text size", "Appearance", False), ("Colors", "Appearance", False),
    ("Language", "Appearance", False),
    ("Color-Blind friendly", "Appearance", False), ("High contrast", "Appearance", False), ("Start with Windows", "General", False), ("Start minimized", "General", False),
    ("Updates", "General", False), ("Hotkeys", "General", False), ("Ask before ending the stream", "General", False),
    ("Ask before going live", "General", False), ("Keep recording when the stream ends", "General", False),
    ("Start Instant replay when I go live", "General", False), ("Snapping", "General", False),
    ("Snap distance", "General", False),
    ("Outside canvas", "General", False), ("Projectors", "General", False),
    ("Always on top", "General", False), ("Reopen projectors", "General", False), ("Hide the mouse pointer", "General", False),
    ("Hide from screen capture", "General", False), ("Privacy", "General", False),
    ("System tray", "General", False), ("Import from OBS", "General", False),
    ("Import from Streamlabs", "General", False), ("Import from Meld", "General", False), ("Minimize to the tray", "General", False),
    ("Close to the tray", "General", False),
    ("Ask before stopping a recording", "General", False), ("Keep logs", "General", False),
    ("This PC", "General", False), ("Optimize for this PC", "General", False),
    ("Priority", "General", False), ("Graphics card", "General", False),
    ("Hidden sources", "General", False),
    ("Preview", "General", False), ("Preview while live", "General", False), ("Preview speed", "General", False),
    ("Plugin motion", "General", False),
    ("Places to stream", "Stream/Destinations", False), ("Stream key", "Stream/Destinations", False),
    ("Server", "Stream/Destinations", False), ("Resolution", "Stream/Destinations", False),
    ("Frame rate (stream)", "Stream/Destinations", False), ("Bitrate (stream)", "Stream/Destinations", False),
    ("Auto-pilot bitrate", "Stream/Destinations", False), ("Twitch Enhanced Broadcasting", "Stream/Destinations", False),
    ("Bandwidth test (Test only)", "Stream/Destinations", False), ("Ignore service recommendations", "Stream/Destinations", True),
    ("Stream encoder", "Stream/Quality", False), ("Stream quality", "Stream/Quality", False),
    ("Stream delay", "Stream/Quality", False), ("Rate control", "Stream/Quality", True),
    ("Keyframe interval", "Stream/Quality", True), ("Preset", "Stream/Quality", True),
    ("B-frames", "Stream/Quality", True), ("Look-ahead", "Stream/Quality", True),
    ("Audio bitrate (stream)", "Stream/Quality", True),
    ("Recordings folder", "Recording", False), ("File type", "Recording", False), ("Repot as MP4", "Recording", False),
    ("Recording size", "Recording", False), ("Recording bitrate", "Recording", False),
    ("Same as stream", "Recording", False), ("Record when I go live", "General", False),
    ("Split files", "Recording", False), ("Leaf record", "Recording", False), ("Recording encoder", "Recording", False),
    ("Recording quality", "Recording", False), ("Space", "Recording", False), ("Keep screenshots", "Recording", False),
    ("File names", "Recording", True), ("Audio bitrate (recordings)", "Recording", True),
    ("Clips", "Recording/Clips", False), ("Clip length", "Recording/Clips", False),
    ("Replay buffer", "Recording/Clips", False), ("Clips folder", "Recording/Clips", False),
    ("Sound devices", "Audio/Devices", False), ("Mic", "Audio/Devices", False), ("Desktop sound", "Audio/Devices", False),
    ("Tracks", "Audio/Tracks", False), ("Advanced audio", "Audio/Sounds", False), ("Ducking", "Audio/Sounds", False),
    ("Volume", "Audio/Sounds", False), ("Balance", "Audio/Sounds", False),
    ("Push to talk", "Audio/Devices", False), ("Push to mute", "Audio/Devices", False),
    ("Listen through", "Audio/Devices", False), ("Monitoring device", "Audio/Devices", False),
    ("Windows ducking", "Audio/Devices", False),
    ("Canvas size", "Video/Canvases", False), ("Canvas frame rate", "Video/Canvases", False),
    ("Vertical canvas", "Video/Canvases", False), ("Sent out at", "Video/Canvases", True),
    ("Output size", "Video/Canvases", True),
    ("Scaling", "Video/Canvases", True), ("Downscale filter", "Video/Canvases", True),
    ("Virtual camera", "Video/Virtual camera", False),
    ("Accounts", "Stream/Destinations", False), ("Sign in", "Stream/Destinations", False), ("Sign out", "Stream/Destinations", False),
    ("Twitch account", "Stream/Destinations", False), ("YouTube account", "Stream/Destinations", False),
    ("Kick account", "Stream/Destinations", False),
    ("Control API", "Connections", False), ("Password (API)", "Connections", False),
    ("Pair a device", "Connections", False), ("Streamer.bot", "Connections", False),
    ("OBS-style connection", "Connections", False), ("Port", "Connections", False),
    ("Phones on my network", "Connections", True), ("Web links", "Connections", True),
    ("Twitch extension", "Connections", False),
]
# Each system shows only what works there (user 2026-11-29): a setting that isn't here isn't found either.
ONLY_WITH = {"Priority": "process_priority", "Twitch Enhanced Broadcasting": "enhanced_broadcasting",
             "Virtual camera": "virtual_camera", "Windows ducking": "windows", "Hide from screen capture": "windows",
             "Privacy": "windows", "Graphics card": "graphics_card"}


def searchable() -> list[tuple[str, str, bool]]:
    """SEARCH without what this system doesn't have."""
    def here(label: str) -> bool:
        need = ONLY_WITH.get(label)
        if need == "graphics_card":  # two or more cards, on Windows or Linux
            from sprigcast.core import graphics_card

            return graphics_card.offered()
        return need is None or (sys.platform == "win32" if need == "windows" else systems.has(need))

    return [entry for entry in SEARCH if here(entry[0])]


def window_style() -> str:
    """The Settings look: a pill menu on the left, titled section cards that stand off the window (a leaf
    before each title), fields that sink into the card with an edge that reads, bright labels."""
    t = theme
    try:
        arrow = t.combo_arrow_rule("#settingsWindow QComboBox")
        ticks = t.v1_controls("#settingsWindow")  # V1's sliders
        ticks += t.v1_switches("#settingsWindow")  # every tick box a switch (user 2026-12-03, mockups 26-39)
    except OSError:  # can't write the pictures
        arrow = ticks = ""
    ink = t.TEXT_BRIGHT  # crisp words that pop: brightest in Dark, deepest ink in Light (user 2026-12-02, 12-03)
    light = t.mode_in_use == "light"
    tab_ink, tab_weight = (t.TEXT_BRIGHT, 600) if light else (t.MUTED, 500)  # Light: tab words crisp (user 2026-12-02)
    # Light: the words in fields and lists are full ink too, and a switched-off one still reads (user 2026-12-02)
    # Dark too (user 2026-12-03): brightest in Dark, deepest in Light.
    crisp = (f"#settingsWindow QLineEdit, #settingsWindow QSpinBox, #settingsWindow QComboBox {{ color: {t.TEXT_BRIGHT};"
             f" font-weight: 600; }}"
             f"#settingsWindow QLineEdit:disabled, #settingsWindow QComboBox:disabled {{ color: {t.LABEL}; }}")
    return f"""
#settingsWindow {{ background: {t.BG}; border: none; }}
#settingsSide {{ background: {t.SECTION}; border: 1px solid {t.SECTION_EDGE}; border-radius: 20px; }}
#settingsNav {{ background: transparent; border: none; padding: 0px; outline: none; }}
#settingsNav::item {{ color: {t.TEXT_BRIGHT}; padding: 9px 10px; margin: 3px 0px; border-radius: 12px; border: none; }}
#settingsNav::item:hover {{ background: {t.PANEL}; }}
#settingsNav::item:selected {{ background: {t.SELECT_BG}; color: {t.SELECT_TEXT}; }}
#settingsSearch {{ padding-left: 8px; }}
#expertLabel {{ color: {t.TEXT}; }}
#settingsWindow QGroupBox {{ background: {t.SECTION}; border: 1px solid {t.SECTION_EDGE}; border-radius: 20px;
    margin-top: 0px; padding: 52px 18px 16px 18px; font-size: {SECTION_TITLE_PX}px; font-weight: 800; }}
#settingsWindow QGroupBox::title {{ subcontrol-origin: padding; subcontrol-position: top left; left: 18px;
    top: 16px; padding: 0px; color: {t.TEXT_BRIGHT}; font-size: {SECTION_TITLE_PX}px; font-weight: 800;
    background: transparent; padding-left: 0px; }}
#settingsWindow QGroupBox QLabel {{ color: {ink}; }}
#settingsWindow QGroupBox QCheckBox, #settingsWindow QGroupBox QRadioButton {{ color: {ink}; }}
#settingsWindow QLineEdit, #settingsWindow QSpinBox, #settingsWindow QDoubleSpinBox,
#settingsWindow QComboBox, #settingsWindow QPlainTextEdit {{ background: {t.FIELD}; border: 1px solid {t.FIELD_EDGE};
    border-radius: 10px; padding: 6px 13px; min-height: 20px; }}
#settingsWindow QSpinBox, #settingsWindow QDoubleSpinBox {{ padding-right: 24px; }}
{crisp}
#settingsWindow QLabel#valueChip {{ background: {t.FIELD}; border: 1px solid {t.FIELD_EDGE}; border-radius: 10px;
    padding: 6px 13px; }}
#settingsWindow QLineEdit:focus, #settingsWindow QSpinBox:focus, #settingsWindow QDoubleSpinBox:focus,
#settingsWindow QComboBox:focus {{ border-color: {t.ACCENT}; }}
#settingsWindow QComboBox::drop-down {{ border: none; width: 34px; background: transparent; }}
{arrow}
{ticks}
#settingsWindow QSpinBox::up-button, #settingsWindow QSpinBox::down-button,
#settingsWindow QDoubleSpinBox::up-button, #settingsWindow QDoubleSpinBox::down-button {{
    border: none; background: transparent; width: 18px; }}
#settingsWindow QTabWidget::pane {{ border: none; background: transparent; top: 8px; }}
#settingsWindow QTabBar::tab {{ background: transparent; color: {tab_ink}; font-weight: {tab_weight}; border: none; border-radius: 15px;
    padding: 7px 18px; margin-right: 6px; min-height: 18px; }}
#settingsWindow QTabBar::tab:hover {{ background: {t.PANEL}; color: {t.TEXT}; }}
#settingsWindow QTabBar::tab:selected {{ background: {t.SELECT_BG}; color: {t.SELECT_TEXT}; font-weight: 600;
    border: none; }}
#settingsWindow QScrollArea {{ background: transparent; border: none; }}
#settingsWindow QScrollArea > #qt_scrollarea_viewport, #settingsWindow QScrollArea > #qt_scrollarea_viewport > QWidget
    {{ background: transparent; }}
"""
FPS_CHOICES = [24, 25, 30, 48, 50, 60, 120]
# Output (scaled) resolution: the short side viewers and recordings get. None = the base size.
OUTPUT_SIDES = [None, 1440, 1080, 936, 900, 864, 720, 540, 480, 360]
DOWNSCALE_LABELS = {
    "bilinear": "Bilinear (fastest, a little soft)",
    "area": "Area (smooth, no shimmer)",
    "bicubic": "Bicubic (sharp, 16 samples)",
    "lanczos": "Lanczos (sharpest, 36 samples)",
}
AUDIO_KINDS = ("audio_input", "audio_output", "app_audio")

# QSettings keys
SAVE_STYLE = theme.PILL_STYLE + theme.SAVE_COLORS  # every Save is the same light green (user 2026-12-02)
APPLY_STYLE = theme.PILL_STYLE + theme.APPLY_COLORS

CONFIRM_STREAM = "general/confirm_end_stream"
CONFIRM_GO_LIVE = "general/confirm_go_live"  # off unless picked: Go live has always gone at once
KEEP_RECORDING = "general/keep_recording_after_stream"  # "Record when I go live" carries on past the stream
REPLAY_ON_LIVE = "general/replay_on_live"  # Instant replay (clips) starts with the stream
SNAP_DISTANCES = (5, 10, 20, 40)  # px on screen (the same as Build's right-click → Snapping → Sensitivity)
CONFIRM_RECORDING = "general/confirm_stop_recording"
PENDING_VIDEO = "video/pending"  # canvas changes saved here, applied at the next start


def appearance_waiting() -> bool:
    """A theme, text size or colors saved that this run isn't drawn with yet (they're read when SprigCast starts)."""
    size = theme.text_size_in_use
    room = theme.spacing_in_use
    picked = chosen_theme()
    return (theme.chosen_colors() != theme.colors_in_use or (size is not None and theme.chosen_text_size() != size)
            or (room is not None and theme.chosen_spacing() != room)
            or (picked != "system" and picked != theme.theme_in_use) or language_waiting())


def _theme_only_waiting() -> bool:
    from sprigcast.app import restyle

    return restyle.look_waiting()


def language_waiting() -> bool:
    """A language saved that this run doesn't speak yet (every window is built in it as SprigCast starts)."""
    from sprigcast.core import lang

    return str(QSettings().value(lang.KEY, lang.ENGLISH) or lang.ENGLISH) != lang.chosen()


def confirm_enabled(key: str) -> bool:
    return QSettings().value(key, True, type=bool)


def pending_video() -> dict[str, dict[str, Any]]:
    raw = QSettings().value(PENDING_VIDEO, "")
    try:
        return json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}


REOPEN_AT = "settings/reopen_at"  # the Settings page to open again after Apply reopened SprigCast for a new look
SLEEP_SETTING = "general/sleep_sources"
SLEEP_CHOICES = {
    "not_cameras": "Pause (cameras after 30 s)",  # (a camera set to stay ready never pauses: the tooltip)
    "all": "Pause everything (lowest memory)",
    "off": "Keep running",
}


def sleep_policy() -> str:
    """What to do with sources no scene on screen shows (Engine.sleep_policy)."""
    value = QSettings().value(SLEEP_SETTING, "not_cameras")
    return value if value in SLEEP_CHOICES else "not_cameras"


def preview_on() -> bool:
    """The Live screen's previews on (any time), from right-click → Preview or Settings → Preview."""
    return QSettings().value(PREVIEW_SHOWN, True, type=bool)


def preview_choice() -> str:
    """How the previews draw while live or recording: "smooth", "light" or "off". Never chosen: "light" on a PC
    Optimize found light (half the preview's copies, next to the stream the PC is already busy with), else
    "smooth"."""
    value = QSettings().value(PREVIEW_LIVE, "")
    if value in ("smooth", "light", "off"):
        return value
    try:
        from sprigcast.app import lowend

        return "light" if lowend.stored_tier() == "light" else "smooth"
    except Exception:  # noqa: BLE001
        return "smooth"


def expert_on() -> bool:
    return QSettings().value(EXPERT, False, type=bool)


def apply_pending_video(collection: SceneCollection) -> bool:
    """At startup, move canvas changes from Settings → Video into the collection. True if any applied."""
    pending = pending_video()
    if not pending:
        return False
    for canvas in collection.canvases:
        change = pending.get(canvas.id)
        if change:
            collection.resize_canvas(canvas.id, int(change.get("width", canvas.width)),
                                     int(change.get("height", canvas.height)))  # the blooms scale with it
            canvas.fps = int(change.get("fps", canvas.fps))
            canvas.enabled = bool(change.get("enabled", canvas.enabled))
    _grow_cards(collection)
    QSettings().remove(PENDING_VIDEO)
    # Said each time: a queued 30 fps went missing on the PC (2026-11-19) and nothing told where.
    log.info("video: queued canvas changes applied at start: %s; canvases now %s", pending,
             ", ".join(f"{c.id} {c.width}×{c.height} {c.fps} fps" for c in collection.canvases))
    return True


def _grow_cards(collection: SceneCollection) -> list[str]:
    """A canvas made bigger takes its capture cards along: one left at 640x480 under a 1280x720 canvas was blown
    up and looked soft whatever the bitrate (Mikedog151, 12-16)."""
    from sprigcast.sources.camera import grow_small_cards

    grown = []
    for canvas in collection.canvases:
        for sid in grow_small_cards(collection, canvas):
            source = collection.source(sid)
            log.info("video: capture card %s now read at %sx%s to cover the %s canvas", source.name,
                     source.settings["width"], source.settings["height"], canvas.id)
            grown.append(sid)
    return grown


def _hint(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {theme.MUTED}")
    return label


def _devices(devices) -> dict[str, list[str]]:
    """The audio devices: a dict, or a Future of one (scanned on a worker); waited for with the window drawing."""
    if hasattr(devices, "result"):
        from sprigcast.core.workers import wait_answering

        try:
            return wait_answering(devices.result) if not devices.done() else devices.result()
        except Exception as exc:  # noqa: BLE001 (no sound system: empty lists)
            log.warning("settings: couldn't list sound devices: %s", exc)
            return {}
    return devices


class _TierLabel(QLabel):
    """This PC's tier, read again each time it's shown: Optimize run after the page was made left it saying
    "(not optimized yet)" until a restart (Ubuntu VM, build 32, Dew row 178)."""

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        from sprigcast.app import lowend

        stored = lowend.stored_tier()
        if stored:
            self.setText(tr(lowend.TIERS[stored]))
            self.setToolTip("")


class _DeviceScan:
    """The audio devices for the Audio page: called, they're waited for (_devices); ready() says whether that's
    without a wait, so the page can make its Devices tab once they're found instead of holding the window."""

    def __init__(self, devices):
        self.devices = devices

    def __call__(self) -> dict[str, list[str]]:
        return _devices(self.devices)

    def ready(self) -> bool:
        return not hasattr(self.devices, "done") or self.devices.done()


LINED_UP = "settingsLinedUp"  # a form label already set level with its box
TALL_FIELD = 48  # a box taller than this (text areas, lists) keeps its label at the top


def line_up_labels(root: QWidget) -> None:
    """Every form label in `root` sits level with its box. Qt puts a label at the top of its row, so next to
    a padded box it rode high (Settings redesign, 2026-11-19). Cheap to run again: done labels are skipped."""
    import shiboken6

    if not shiboken6.isValid(root):
        return
    label_role, field_role = QFormLayout.ItemRole.LabelRole, QFormLayout.ItemRole.FieldRole
    for form in root.findChildren(QFormLayout):
        for row in range(form.rowCount()):
            label, field = form.itemAt(row, label_role), form.itemAt(row, field_role)
            widget = label.widget() if label is not None else None
            if not isinstance(widget, QLabel) or field is None or widget.property(LINED_UP):
                continue
            if field.sizeHint().height() > TALL_FIELD:
                continue
            if not widget.text():  # a note's empty label: a wrapped note's guessed height would push it down
                continue
            widget.setProperty(LINED_UP, True)
            # as tall as its box, not Expanding: an Expanding label took all the room a taller card beside it left,
            # pushing its rows apart (user 2026-12-15 Recording "too much space")
            widget.setMinimumHeight(field.sizeHint().height())
            flags = widget.alignment() & ~Qt.AlignmentFlag.AlignVertical_Mask
            widget.setAlignment(flags | Qt.AlignmentFlag.AlignVCenter)


EVERYDAY_FPS = (30, 60)
# A canvas runs from 720p up to 1440p, picked from a list, and is 1080p unless you pick another (user, 2026-11-20).
# Lighter output sizes for viewers and recordings are picked under Output, below.
CANVAS_SIZES = ((1280, 720, "720p"), (1366, 768, ""), (1600, 900, ""), (1920, 1080, "1080p"),
                (2048, 1152, ""), (2560, 1440, "1440p"))
DEFAULT_CANVAS = "1080p"


def canvas_sizes(width: int, height: int) -> list[tuple[int, int, str]]:
    """The sizes offered for a canvas of this shape, 720p to 1440p, turned on their side for a tall canvas."""
    if height > width:
        return [(h, w, name) for w, h, name in CANVAS_SIZES]
    return list(CANVAS_SIZES)


class FpsPick(Segmented):
    """Frame rate as quick picks: 30 and 60, and the one in use if it's another (24, 25, 48, 50, 120: picked from
    "Other" beside it, with Expert settings on)."""

    def __init__(self, fps: int, parent: QWidget | None = None):
        choices = sorted({*FPS_CHOICES, int(fps)})
        super().__init__([(c, str(c)) for c in choices], int(fps), parent)
        self._made = True
        self.picked.connect(lambda _fps: self._label())
        self._label()

    def currentData(self) -> int:  # noqa: N802 (read like the drop-down this was)
        return self.value()

    def _label(self) -> None:
        current = self.value()
        for fps, button in self.buttons.items():
            button.setVisible(fps in EVERYDAY_FPS or fps == current)
            button.setText((tr("{fps} fps", fps=fps) if fps == current else str(fps)))
            room_for_bold(button)

    def set_value(self, value) -> None:
        super().set_value(value)
        if hasattr(self, "_made"):
            self._label()


class CanvasShape(QWidget):
    """A canvas's shape in small: an outlined box, wide for horizontal and tall for vertical."""

    def __init__(self, width: int, height: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(100, 56)
        self.shape = (width, height)

    def set_size(self, width: int, height: int) -> None:
        if (width, height) != self.shape:
            self.shape = (width, height)
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QPainter, QPen

        w, h = self.shape
        k = min((self.width() - 2) / max(1, w), (self.height() - 2) / max(1, h))  # (as big as the tile allows)
        box = QRectF(0, 0, w * k, h * k)
        box.moveCenter(QRectF(self.rect()).center())
        box.moveLeft(1)  # lined up on the left, beside its size (V1 mockup 34)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Filled like a small picture of the canvas (V1 mockup 34): deep green, a soft light from the top left.
        from PySide6.QtGui import QLinearGradient

        fill = QLinearGradient(box.topLeft(), box.bottomRight())
        fill.setColorAt(0, QColor(theme.SELECT_BG).lighter(118))
        fill.setColorAt(1, QColor(theme.SELECT_BG).darker(135))
        p.setPen(QPen(QColor(theme.FIELD_EDGE), 1))
        p.setBrush(fill)
        p.drawRoundedRect(box, 5, 5)
        p.end()


SECTION_GAP = 14  # between a page's section cards
SHORT_STYLE = (f"#settingsWindow QGroupBox {{ padding: 44px 16px 10px 16px; }}"
               f"#settingsWindow QGroupBox::title {{ top: 12px; left: 16px; }}")


def _page(*widgets: QWidget, stretch: bool = True) -> QWidget:
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(SECTION_GAP)
    for widget in widgets:
        layout.addWidget(widget)
    if stretch:
        layout.addStretch(1)
    return page


def _put_away(widget: QWidget) -> bool:
    """Hidden on purpose (Privacy where it isn't offered), not merely not shown yet."""
    return widget.isHidden() and widget.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)


class CardColumns(QWidget):
    """A page's cards two to a row, most important first (user 2026-12-02: two columns and a scroll, every card
    the same size, evenly spaced). Each row's two cards are the same height; a narrow window has one column."""

    MIN_COLUMN = 340
    MOST = 2

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.cards: list[QWidget] = []
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(SECTION_GAP + 2)
        self.grid.setVerticalSpacing(SECTION_GAP + 2)
        self.count = self.MOST
        for column in range(self.MOST):
            self.grid.setColumnStretch(column, 1)

    def add(self, card: QWidget, _column: int = 0, wide: bool = False, at: int | None = None) -> None:
        """wide: the card takes a whole row (a preview, a list). at: its place among the cards (one made a tick
        later, Audio → Devices' Hearing It Yourself, still lands beside Devices); None: after the others."""
        for box in card.findChildren(QComboBox):  # a long choice never widens its column past the other
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(8)
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        inside = card.layout()
        if isinstance(inside, QBoxLayout):  # beside a taller card, its rows stay together at the top
            inside.addStretch(1)
        elif isinstance(inside, QFormLayout):
            spacer = QWidget()
            spacer.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
            inside.addRow(spacer)
        self.cards.insert(len(self.cards) if at is None else min(at, len(self.cards)), card)
        card.setProperty("wideCard", wide)
        card.installEventFilter(self)  # shown or hidden later (Expert rows, a Twitch-only card): laid out again
        self._lay_out(self._wanted(self.width()) if self.isVisible() else self.count, force=True)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent

        if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent) and not self._relaying:
            self._relaying = True
            QTimer.singleShot(0, self, self._relay)
        return False

    _relaying = False

    def _relay(self) -> None:
        self._relaying = False
        self._lay_out(self.count, force=True)

    def _wanted(self, width: int) -> int:
        need = max([self.MIN_COLUMN] + [card.minimumSizeHint().width() for card in self.cards if not _put_away(card)])
        return max(1, min(self.MOST, (width + self.grid.horizontalSpacing()) // (need + self.grid.horizontalSpacing())))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._lay_out(self._wanted(event.size().width()))

    def _lay_out(self, count: int, force: bool = False) -> None:
        if count == self.count and not force:
            return
        self.count = count
        while self.grid.count():
            self.grid.takeAt(0)
        row = column = 0
        for card in (c for c in self.cards if not _put_away(c)):
            if card.property("wideCard"):
                if column:
                    row, column = row + 1, 0
                self.grid.addWidget(card, row, 0, 1, count)
                row += 1
                continue
            self.grid.addWidget(card, row, column)
            column += 1
            if column == count:
                row, column = row + 1, 0
        row += 1 if column else 0
        for at, card in enumerate(c for c in self.cards if _put_away(c)):  # kept in the page, out of sight
            self.grid.addWidget(card, row + at, 0, 1, count if card.property("wideCard") else 1)
        for column in range(self.MOST):
            self.grid.setColumnStretch(column, 1 if column < count else 0)
        self.grid.setRowStretch(self.grid.rowCount(), 1)


class _FitCombo(QComboBox):
    """A combo exactly as wide as its longest choice, plus room for the arrow (Settings → Language)."""

    def _fit(self) -> QSize:
        self.ensurePolished()
        metrics = self.fontMetrics()
        widest = max((metrics.horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0)
        hint = super().sizeHint()
        return QSize(widest + 56, hint.height())

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return self._fit()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return self._fit()


class _Picks(Segmented):
    """Quick picks that answer like the drop-down they replaced (currentData, findData, setCurrentIndex)."""

    def currentData(self):  # noqa: N802
        return self.value()

    def findData(self, value) -> int:  # noqa: N802
        keys = list(self.buttons)
        return keys.index(value) if value in keys else -1

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        keys = list(self.buttons)
        if 0 <= index < len(keys):
            self.set_value(keys[index])


PLACE_ROW_HEIGHT = 66  # Stream → Places: the row of place cards along the top
PLACE_GAP = 6  # between place cards
THEME_TILES_ACROSS = 3  # theme tiles a row: the Theme card is half the page (two columns)
SECTION_TITLE_PX = 17  # card titles: bold, no leaf (V1 mockup 26)
SIDE_WIDTH = 236  # the side panel (V1 mockup 26)
SIDE_COMPACT = 76  # folded to its icon tiles on a narrow window
NAV_ICON = 28
NAV_ICONS = {"General": "home", "Appearance": "palette", "Stream": "live", "Audio": "mixer", "Video": "monitor",
             "Recording": "record", "Connections": "plug"}
FILL_AFTER_MS = 30  # the window shows first, then its page is made (fill_after_show)
STAND_IN = "settingsStandIn"
PAGE_LATE_MS = 400  # a picked page still not in its place this long after: put it in now (_make_sure_shown)
SLICE_GAP_MS = 20  # between the parts of a page made a tick apart (SettingsWindow._slice)


class SettingsWindow(QDialog):
    applied = Signal()
    optimize_requested = Signal()  # This PC → Optimize again (the main window opens it once Settings closes)
    restart_requested = Signal()  # the restart bar's Restart now
    back_to_stable_requested = Signal()  # a test build's Go Back to Stable: the window's updater offers the newest stable
    go_back_requested = Signal()  # (S3) Go Back to the version kept by the last update: the window closes SprigCast

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        from sprigcast.app.card import takes_enter

        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and takes_enter(self.focusWidget()):
            event.accept()  # (user 2026-12-17) Enter stays in a box that takes it, the window stays open
            return
        super().keyPressEvent(event)

    def __init__(
        self,
        collection: SceneCollection,
        *,
        default_recordings_folder: str,
        encoder: str,
        audio_devices,  # {"audio_input": [...], "audio_output": [...]}, or a Future of that
        streaming: bool = False,
        recording: bool = False,
        live_places=None,  # while streaming: the ids of the places sending now (the others can be changed)
        control=None,
        check_updates=None,
        tab: str = "General",
        parent: QWidget | None = None,
        fill_after_show: bool = False,
        **_old,  # plugin_report, open_plugins_folder, plugins_dir: the plugin store has its own window now
    ):
        theme.ui_burst()  # from the first line: Python's lock comes back quickly while the window is made
        super().__init__(parent)
        self.setWindowTitle(tt("Settings"))
        self.setObjectName("settingsWindow")
        self.setStyleSheet(window_style())
        self._size_to_screen(parent)
        self.collection = collection
        self.default_recordings_folder = default_recordings_folder
        self.streaming, self.recording = streaming, recording
        self.live_places = set(live_places or ())  # ids of the places sending right now
        self.check_updates = check_updates
        self._expert = expert_on()

        self.tabs = QListWidget()  # the side menu (a list, so keys and screen readers work)
        self.tabs.setObjectName("settingsNav")
        self.tabs.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tabs.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tabs.setIconSize(QSize(NAV_ICON, NAV_ICON))
        self.tabs.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tabs.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        font = self.tabs.font()
        font.setPointSizeF(font.pointSizeF() * 1.05)
        font.setWeight(font.Weight.DemiBold)
        self.tabs.setFont(font)
        self.stack = QStackedWidget()
        # each page, once shown, has every box as wide as its words in this PC's fonts (card.fit_texts)
        self.stack.currentChanged.connect(lambda *_: QTimer.singleShot(0, self, self._fit_page_texts))
        # Each page is made when it's first shown, the rest one at a time once the window is up: making all
        # of them before showing anything kept the window from answering 2.4 s on the PC (2026-11-16).
        self._makers = {
            "General": self._general_page,
            "Appearance": self._appearance_page,
            "Stream": lambda: self._stream_page(encoder),
            "Recording": lambda: self._recording_page(encoder),
            "Audio": lambda: self._audio_page(_DeviceScan(audio_devices)),
            "Video": self._video_page,
            "Connections": lambda: self._connections_page(control),
        }
        self._built: set[str] = set()
        self._slices: list = []  # parts of pages still to make, one per tick (_slice)
        self._audio_devices = audio_devices
        self._subs: dict[str, str] = {}  # page -> its own tab to open on once it's made
        self.on_hotkeys = None  # General's Hotkeys card (the main window opens the Hotkeys window over this one)
        self.on_ducking = None  # passed on to the Audio page (the main window opens the Ducking window)
        self.on_clear_data = None  # the main window's clear_all_data(parent)
        self.on_import = None  # the main window's: closes Settings, then offers what can be imported
        from sprigcast.app import icons

        for name in TABS:
            QListWidgetItem(icons.tile_icon(NAV_ICONS[name], size=NAV_ICON), tr(name), self.tabs)
            stand_in = QWidget()  # stands in until the page is made
            stand_in.setObjectName(STAND_IN)
            self.stack.addWidget(stand_in)
        self.tabs.currentRowChanged.connect(self._show_row)

        self.search = QLineEdit()
        self.search.setObjectName("settingsSearch")
        self.search.setPlaceholderText(tt("Search settings"))
        self.search.setClearButtonEnabled(True)
        self.search.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # not lit up the moment Settings opens
        self.search.addAction(icons.icon("search", theme.TEXT, 16), QLineEdit.ActionPosition.LeadingPosition)
        completer = QCompleter(QStringListModel([tr(label) for label, _where, _x in searchable()]), self.search)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.activated.connect(self.find)
        self.search.setCompleter(completer)
        self.search.returnPressed.connect(lambda: self.find(self.search.text()))

        # Only this page is made, the others when their tab is picked (making them all up front held SprigCast up
        # for seconds while live). fill_after_show: not even this one before the window is up. The window shows at
        # once and its page fills in a moment later; made first, a click on a destination took 352 ms to show
        # anything on the PC (2026-11-18), the canvas preview standing still meanwhile.
        self._fill_tab: str | None = tab if fill_after_show else None
        self._after_fill: list = []
        if self._fill_tab is None:
            self.open_tab(tab)
        else:
            name = TAB_ALIASES.get(tab, tab).partition("/")[0]
            row = TABS.index(name) if name in TABS else 0
            self.tabs.blockSignals(True)
            self.tabs.setCurrentRow(row)
            self.tabs.blockSignals(False)
            self.stack.setCurrentIndex(row)

        # V1 mockup 26: a side panel (title, search, the pages with their icon tiles, Expert at the foot) with an
        # edge on its right; the page's title, the restart note and Close / Apply / Save across the top.
        side_panel = QWidget()
        side_panel.setObjectName("settingsSide")
        side_panel.setFixedWidth(SIDE_WIDTH)
        side_panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side = QVBoxLayout(side_panel)
        side.setContentsMargins(16, 22, 16, 18)
        side.setSpacing(14)
        self._side_title = heading(tr("Settings"), 20)
        side.addWidget(self._side_title)
        side.addWidget(self.search)
        side.addSpacing(2)
        side.addWidget(self.tabs, 1)
        self.expert = Switch()
        self.expert.setToolTip(tr("Encoder internals, output scaling, ports and other rows most people never need"))
        self.expert.setCursor(Qt.CursorShape.PointingHandCursor)
        self.expert.setChecked(self._expert)
        self.expert.toggled.connect(self.set_expert)
        expert_label = QLabel(tt("Expert settings"))
        expert_label.setObjectName("expertLabel")
        expert_label.setToolTip(self.expert.toolTip())
        expert_label.setCursor(Qt.CursorShape.PointingHandCursor)
        expert_label.mousePressEvent = lambda _event: self.expert.toggle()
        expert_row = QHBoxLayout()
        expert_row.setSpacing(10)
        expert_row.addWidget(self.expert)
        expert_row.addWidget(expert_label)
        self._expert_label = expert_label
        expert_row.addStretch(1)
        side.addLayout(expert_row)

        self.page_title = heading(tr(self.current_tab()), 24)
        self.page_title.setMinimumWidth(0)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(self.page_title)
        top.addSpacing(16)
        self.restart_note = QLabel("")
        self.restart_note.setStyleSheet(f"color: {theme.MUTED}")
        # Wraps (and gives up its width first) so a long note never pushes Close / Apply / Save off a small
        # screen (1024x768, Dew's V1 check row 4).
        self.restart_note.setWordWrap(True)
        self.restart_note.setMinimumWidth(0)
        self.restart_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(self.restart_note, 1)
        self.restart_button = QPushButton(tt("Restart now"))
        self.restart_button.setStyleSheet(theme.SMALL_PILL_STYLE)
        self.restart_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restart_button.setAutoDefault(False)
        self.restart_button.clicked.connect(self._restart)
        top.addWidget(self.restart_button)
        top.addStretch(1)
        self.cancel_button = QPushButton(tt("Close"))
        self.apply_button = QPushButton(tt("Apply"))
        self.save_button = QPushButton(tt("Save"))
        for button, style, slot in ((self.cancel_button, theme.REMOVE_PILL + theme.CANCEL_COLORS, self.reject),  # slate (user 2026-12-03)
                                    (self.apply_button, APPLY_STYLE, self.apply),
                                    (self.save_button, SAVE_STYLE, self._ok)):
            button.setStyleSheet(style)
            button.setMinimumWidth(88)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            top.addWidget(button)
        self.save_button.setDefault(True)
        main = QVBoxLayout()
        short = getattr(self, "_short", False)
        main.setContentsMargins(*((22, 14, 22, 12) if short else (26, 20, 26, 18)))
        main.setSpacing(10 if short else 16)
        main.addLayout(top)
        main.addWidget(self.stack, 1)
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 0, 14)  # the side panel is a card of its own, off the window's edges
        root.setSpacing(0)
        root.addWidget(side_panel)
        root.addLayout(main, 1)
        self._side_panel, self._side_layout = side_panel, side
        self._compact: bool | None = None
        self._show_restart_note()

    # A narrow window (snapped to half a screen, a small laptop) folds the side panel to its icon tiles, so the page
    # keeps its own look instead of squeezing, bleeding or cutting off (user 2026-12-03).
    COMPACT_BELOW = 1180

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt
        super().resizeEvent(event)
        self._set_compact(event.size().width() < self.COMPACT_BELOW)

    def _set_compact(self, compact: bool) -> None:
        if compact == self._compact or not hasattr(self, "_side_panel"):
            return
        self._compact = compact
        self._side_panel.setFixedWidth(SIDE_COMPACT if compact else SIDE_WIDTH)
        self._side_layout.setContentsMargins(*((10, 22, 10, 18) if compact else (16, 22, 16, 18)))
        for widget in (self._side_title, self.search, self._expert_label):
            widget.setVisible(not compact)
        for row, name in enumerate(TABS):
            item = self.tabs.item(row)
            if item is not None:
                item.setText("" if compact else tr(name))
                item.setToolTip(tr(name) if compact else "")

    def _size_to_screen(self, parent) -> None:
        """Wide enough for the cards side by side (V1 mockup 26), never past the screen it opens on."""
        screen = (parent.screen() if parent is not None else None) or QGuiApplication.primaryScreen()
        room = screen.availableGeometry() if screen is not None else None
        width, height = 1600, 900  # the mockup's size
        if room is not None:
            width, height = min(width, room.width() - 40), min(height, room.height() - 60)
        window = parent.window() if parent is not None else None
        if window is not None and window.isVisible() and not (window.isMaximized() or window.isFullScreen()):
            # (Dew's sweep 12) never bigger than the app it opens from: a small app window got a 1600 x 930 Settings
            # standing past it. It opens over the app, the same size or smaller.
            width, height = min(width, window.width()), min(height, window.height())
        self.resize(max(width, 720), max(height, 480))
        # A short screen (a laptop at 125%: 864 high, less the taskbar): the cards' titles and edges a little
        # snugger, so a page's last card shows whole rather than below the fold (PC check, V1 build 3).
        self._short = room is not None and room.height() < 900
        if self._short:
            self.setStyleSheet(window_style() + SHORT_STYLE)

    @staticmethod
    def _titled(name: str, page: QWidget) -> QWidget:
        """A page with its title and a one-line note about what it holds."""
        holder = QWidget()
        holder.setAccessibleDescription(tr(ABOUT.get(name, "")))  # the title sits in the window's top row now
        col = QVBoxLayout(holder)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(page, 1)
        return holder

    # Opening a page ----------------------------------------------------------------

    def open_tab(self, tab: str) -> None:
        """Show a page, or one of its own tabs ("Audio/Sounds"). Older names are taken too."""
        tab = TAB_ALIASES.get(tab, tab)
        tab, _, sub = tab.partition("/")
        if tab not in TABS:
            tab = "General"
        if sub:
            self._subs[tab] = sub
            if tab in self._built:
                self._show_sub(tab)
        row = TABS.index(tab)
        if self.tabs.currentRow() == row:
            self._show_row(row)  # already current: no change signalled
        else:
            self.tabs.setCurrentRow(row)

    def find(self, text: str) -> None:
        """Search: go to the page (and tab) that holds what was typed."""
        words = text.lower().split()
        if not words:
            return
        # In the language picked and in English (Dew's Ubuntu PC in French, build 30: "language" found nothing).
        def said(label: str) -> str:
            return f"{label}\n{tr(label)}".lower()

        hits = [(label, where, x) for label, where, x in searchable() if all(w in said(label) for w in words)]
        if not hits:
            hits = [(label, where, x) for label, where, x in searchable() if any(w in said(label) for w in words)]
        if not hits:
            return
        label, where, expert = next((h for h in hits if text.lower() in (h[0].lower(), tr(h[0]).lower())), hits[0])
        if expert and not self.expert.isChecked():
            self.expert.setChecked(True)
        self.open_tab(where)
        self._reveal(label)

    def _reveal(self, label: str) -> QWidget | None:
        """Scroll the page to the row a search found and put the keyboard there. Dew's Ubuntu PC (build 30, row
        147): "language" opened Appearance, and Language sat out of sight at the bottom of Text and colors."""
        from PySide6.QtWidgets import QAbstractButton, QFormLayout, QGroupBox, QLabel, QScrollArea

        if self.__dict__.get("_slices"):
            self._flush_slices()
        page = self.stack.currentWidget()
        if page is None:
            return None
        wanted = {label.lower(), tr(label).lower()}

        def text_of(w) -> str:
            text = w.title() if isinstance(w, QGroupBox) else w.text() if isinstance(w, (QLabel, QAbstractButton)) else ""
            return text.replace("&", "").rstrip(":").strip().lower()

        found = next((w for w in page.findChildren(QWidget) if w.isVisibleTo(page) and text_of(w) in wanted), None)
        if found is None:
            return None
        target = found
        form = found.parentWidget().layout() if found.parentWidget() is not None else None
        if isinstance(form, QFormLayout) and isinstance(found, QLabel):  # a form's label: its field takes the keys
            for row in range(form.rowCount()):
                item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                if item is not None and item.widget() is found:
                    field = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
                    if field is not None and field.widget() is None and field.layout() is not None:
                        inner = field.layout()  # a row (a box and a stretch): the first thing in it
                        field = next((inner.itemAt(i) for i in range(inner.count()) if inner.itemAt(i).widget()),
                                     None)
                    target = field.widget() if field is not None and field.widget() is not None else found
                    break
        holder = found.parentWidget()
        while holder is not None and not isinstance(holder, QScrollArea):
            holder = holder.parentWidget()
        if holder is not None:
            holder.ensureWidgetVisible(found, 50, 50)
        if target.focusPolicy() != Qt.FocusPolicy.NoFocus:
            target.setFocus(Qt.FocusReason.OtherFocusReason)
        return target

    def _show_sub(self, tab: str) -> None:
        sub = self._subs.pop(tab, "")
        sub = {"Places": "Destinations"}.get(sub, sub)  # the tab's old name (renamed 2026-12-03)
        holder = {"Stream": "stream_tabs", "Recording": "recording_tabs", "Audio": "audio_page",
                  "Video": "video_tabs"}.get(tab)
        page = self.__dict__.get(holder) if holder else None
        if page is None or not sub:
            return
        if isinstance(page, QTabWidget):
            for i in range(page.count()):
                if page.tabText(i).lower() == sub.lower():  # (tabs are in Title Case; links may not be)
                    page.setCurrentIndex(i)
        elif hasattr(page, "show_tab"):
            page.show_tab(sub)

    # Making pages ------------------------------------------------------------------

    _PAGE_OF = {"stream_page": "Stream", "stream_quality": "Stream", "stream_tabs": "Stream",
                "recording_tabs": "Recording", "recording_page": "Recording", "audio_page": "Audio",
                "video_tabs": "Video", "camera_tab": "Video", "video_fields": "Video", "video_output": "Video",
                "connections_page": "Connections", "theme": "Appearance", "text_size": "Appearance", "spacing": "Appearance",
                "color_preset": "Appearance"}

    def __getattr__(self, name: str):
        """A page's widgets asked for before the page was made: make that page (not knowing which: up to the one)."""
        makers = self.__dict__.get("_makers")
        if makers is None or name.startswith("_"):
            raise AttributeError(name)
        if self.__dict__.get("_slices"):  # part of a page made a tick later: now, it's wanted
            self._flush_slices()
            if name in self.__dict__:
                return self.__dict__[name]
        if len(self.__dict__.get("_built", ())) == len(TABS):
            raise AttributeError(name)
        page = self._PAGE_OF.get(name)
        if page is not None and page not in self._built:
            self.ensure(page)
        else:  # page by page, stopping at the one that has it
            if name not in self.__dict__.setdefault("_asked_blind", set()):
                self._asked_blind.add(name)  # said once: a probe from outside made every page at once (2026-11-19)
                log.info("settings: '%s' asked for before its page was made; making pages to find it", name)
            for page in TABS:
                if name in self.__dict__:
                    break
                self.ensure(page)
        return object.__getattribute__(self, name)

    def ensure(self, name: str) -> None:
        """Make this page now if it isn't yet."""
        if name in self._built:
            return
        self._built.add(name)
        import time

        began = time.perf_counter()
        page = self._makers[name]()
        if name == "Audio":
            self.audio_page.on_ducking = lambda page: self.on_ducking and self.on_ducking(page)
        if hasattr(page, "set_expert"):
            page.set_expert(self._expert)
        if name not in ("Stream", "Recording", "Video"):  # those scroll each of their own tabs
            page = _scrolled(page)

        def put_in() -> None:
            import shiboken6

            if not shiboken6.isValid(self.stack):
                return
            index = TABS.index(name)
            current = self.stack.currentIndex()
            placeholder = self.stack.widget(index)
            self.stack.insertWidget(index, self._titled(name, page))
            self.stack.removeWidget(placeholder)
            placeholder.deleteLater()
            self.stack.setCurrentIndex(current)
            self._show_sub(name)
            self._tab_changed(current)
            line_up_labels(page)

        if self.isVisible():
            # Made now, put in its place (titled, styled, laid out) first thing next tick: both at once were the
            # General page's 106-131 ms and the Sound gear's 62-122 ms on the PC while live (2026-11-18).
            self._slice_first(put_in)
        else:
            put_in()
        took = 1000 * (time.perf_counter() - began)
        if took >= 100:
            log.info("settings: the %s page took %.0f ms to make", name, took)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._fill_tab is not None:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(FILL_AFTER_MS, self._fill)  # after the window's first paint
        from sprigcast.app.card import fit_window

        fit_window(self)  # (user 2026-12-03) its words never cut, never bigger than the screen

    def _fit_page_texts(self) -> None:
        from sprigcast.app.card import fit_texts

        page = self.stack.currentWidget()
        if page is not None:
            fit_texts(page)

    def _fill(self) -> None:
        tab, self._fill_tab = self._fill_tab, None
        if tab is None or getattr(self, "_closed", False):
            return
        self.open_tab(tab)
        later, self._after_fill = self._after_fill, []
        for call in later:
            call()

    def _slice(self, call) -> None:
        """Part of a page made a tick later, one part per tick: the window answers and the canvases get their
        turn in between (a whole Audio or Stream page at once held both 200+ ms on the PC, 2026-11-18)."""
        from PySide6.QtCore import QTimer

        self._slices.append(call)
        if len(self._slices) == 1:
            QTimer.singleShot(SLICE_GAP_MS, self._next_slice)

    def _slice_first(self, call) -> None:
        """Like _slice, but ahead of every part already waiting."""
        if self._slices:
            self._slices.insert(0, call)
        else:
            self._slice(call)

    def _next_slice(self) -> None:
        if not self._slices:
            return
        if getattr(self, "_closed", False):
            self._slices.clear()
            return
        call = self._slices.pop(0)
        try:
            call()
        except Exception:  # noqa: BLE001  one part going wrong never stops the parts after it (pages stay blank)
            log.exception("settings: part of a page failed to make")
        line_up_labels(self.stack)
        if self._slices:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(SLICE_GAP_MS, self._next_slice)

    def _flush_slices(self) -> None:
        while self._slices:
            call = self._slices.pop(0)
            try:
                call()
            except Exception:  # noqa: BLE001
                log.exception("settings: part of a page failed to make")
        line_up_labels(self.stack)

    def soon(self, call) -> None:
        """call() once the first page is made (now, if it is)."""
        if self._fill_tab is None:
            call()
        else:
            self._after_fill.append(call)

    def done(self, result: int) -> None:  # Save, Cancel, Esc or the window's X
        self._closed = True
        super().done(result)
        self._drop_loose()
        from sprigcast.core import pacing

        pacing.popup_closed("Settings")  # its memory goes back to the system a moment later (U3)

    def _drop_loose(self) -> None:
        """Widgets this window made but never put inside itself (the other mode's theme tiles, the Recording page
        whose tabs moved out): parentless, they outlived the window, and their signals kept the whole window alive
        with them, about 2 MB and 40 widgets each time Settings was opened (Lichen, 0.6 test build 2: memory
        climbed after Settings, Rewards and Optimize)."""
        from PySide6.QtWidgets import QWidget

        seen: set[int] = {id(self)}
        found: list = []

        def walk(value, depth: int) -> None:  # this window's attributes, and its pages' and forms', a few deep
            if id(value) in seen or depth > 3:
                return
            seen.add(id(value))
            if isinstance(value, QWidget):
                found.append(value)
            if isinstance(value, dict):
                items = list(value.values())
            elif isinstance(value, (list, tuple)):
                items = list(value)
            elif type(value).__module__.startswith("sprigcast"):
                items = list(getattr(value, "__dict__", {}).values())
            else:
                return
            for item in items:
                walk(item, depth + 1)

        for value in list(self.__dict__.values()):
            walk(value, 1)
        for widget in found:
            try:
                if widget.parent() is None and not widget.isVisible():
                    widget.deleteLater()
            except RuntimeError:  # already gone
                pass

    def ensure_all(self) -> None:
        for name in TABS:
            self.ensure(name)
        self._flush_slices()

    def _show_row(self, row: int) -> None:
        if 0 <= row < len(TABS):
            if self._fill_tab is not None:
                # Picked before the window's first page was filled in (a busy PC can be late with it): fill in this
                # one, not the page it opened on. Filled in later, it took the window back to General (2026-11-18).
                self._fill_tab = TABS[row]
            self.ensure(TABS[row])
            self.stack.setCurrentIndex(row)
            if "page_title" in self.__dict__:
                self.page_title.setText(tr(TABS[row]))
            self._tab_changed(row)
            if self.isVisible() and self._stand_in(row):
                from PySide6.QtCore import QTimer

                QTimer.singleShot(PAGE_LATE_MS, self, lambda: self._make_sure_shown(row))

    def _stand_in(self, row: int) -> bool:
        widget = self.stack.widget(row)
        return widget is not None and widget.objectName() == STAND_IN

    def _make_sure_shown(self, row: int) -> None:
        """The picked page is made but not yet in its place: its parts wait on timers that a busy UI can hold
        back. Put everything waiting in now, so a picked page never stays blank or on the last one."""
        if getattr(self, "_closed", False) or self.tabs.currentRow() != row or not self._stand_in(row):
            return
        log.warning("settings: the %s page was still waiting after %d ms; putting it in now", TABS[row], PAGE_LATE_MS)
        self._flush_slices()
        if self.stack.currentIndex() != row:
            self.stack.setCurrentIndex(row)

    def current_tab(self) -> str:
        return TABS[self.tabs.currentRow()]

    def set_expert(self, on: bool) -> None:
        """Show or hide the expert rows on every page made so far (and on the ones made later)."""
        self._expert = bool(on)
        QSettings().setValue(EXPERT, self._expert)
        for holder in ("stream_quality", "stream_page", "recording_tabs", "connections_page"):
            page = self.__dict__.get(holder)
            if page is not None and hasattr(page, "set_expert"):
                page.set_expert(self._expert)
        if "Video" in self._built:
            self._video_expert()

    # Pages -------------------------------------------------------------------------

    def _general_page(self) -> QWidget:
        q = QSettings()
        startup = QGroupBox(tt("Startup"))
        start_box = QVBoxLayout(startup)
        on_windows = sys.platform == "win32"
        self.start_with_windows = QCheckBox(tt("Start SprigCast when Windows starts") if on_windows
                                            else tr("Start SprigCast when you sign in"))
        self.start_with_windows.setChecked(autostart.enabled())
        self.start_with_windows.setEnabled(autostart.supported())
        self.start_with_windows.setToolTip(tr("When Windows starts it, SprigCast always opens minimized to the taskbar")
                                           if on_windows else tr("Started this way, SprigCast opens minimized"))
        start_box.addWidget(self.start_with_windows)
        if not autostart.supported():
            self.start_with_windows.hide()
        self.start_minimized = QCheckBox(tt("Start minimized"))
        self.start_minimized.setChecked(q.value(autostart.START_MINIMIZED, False, type=bool))
        start_box.addWidget(self.start_minimized)

        page = CardColumns()
        page.add(self._this_pc_card())

        def rest() -> None:
            """Features, Updates, Confirmations, Logs and Your data: a tick after the page (Save, or asking for one
            of their boxes, makes them first)."""
            import shiboken6

            if not shiboken6.isValid(page):
                return
            from sprigcast import build_label, display_version
            from sprigcast.app.updates import CHANNEL_NAMES, auto_check_enabled, channel, channel_choice_shown

            updates = QGroupBox(tt("Updates"))
            up_box = QVBoxLayout(updates)
            self.auto_updates = QCheckBox(tt("Check automatically"))
            self.auto_updates.setChecked(auto_check_enabled())
            self.auto_updates.setToolTip(tr("Updates never install while you're live or recording"))
            up_box.addWidget(self.auto_updates)
            self.update_channel = None
            if channel_choice_shown():
                self.update_channel = QComboBox()
                for text, value in CHANNEL_NAMES:
                    self.update_channel.addItem(tr(text), value)
                self.update_channel.setCurrentIndex(max(0, self.update_channel.findData(channel())))
                channel_row = QHBoxLayout()
                channel_row.setSpacing(12)
                channel_row.addWidget(QLabel(tr("Get")))
                # (user 2026-12-10, "is the length needed") as wide as its longest choice, not the whole card
                from sprigcast.app.card import snug_combo

                snug_combo(self.update_channel)
                channel_row.addWidget(self.update_channel)
                channel_row.addStretch(1)
                up_box.addLayout(channel_row)
            up_row = QHBoxLayout()
            up_row.setSpacing(12)
            self.check_updates_button = QPushButton(tt("Check now"))
            self.check_updates_button.setStyleSheet(theme.SMALL_PILL_STYLE)
            self.check_updates_button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.check_updates_button.setAutoDefault(False)
            self.check_updates_button.setEnabled(self.check_updates is not None)
            self.check_updates_button.clicked.connect(lambda: self.check_updates and self.check_updates())
            shown = build_label()
            from sprigcast import build_stamp
            from sprigcast.update import private_copy

            stamp = build_stamp()
            if stamp and private_copy(stamp):  # not the run's long id (Dew, V1 build 2 on the PC, 2026-12-04)
                commit = str(stamp.get("commit") or "").strip()
                name = str(stamp.get("name") or "").strip()  # Pollen's build_name, e.g. "V1 build 6" (#1184)
                shown = f"{display_version()} · " + (name or tt("Private build")) + (f" ({commit})" if commit else "")
            up_row.addWidget(_hint(shown))
            up_row.addWidget(self.check_updates_button)
            up_row.addStretch(1)
            up_box.addLayout(up_row)
            self._add_go_back(up_box)

            # (0.7, Petal's mockup) Hotkeys left the Tools menu: its window opens from here
            keys = QGroupBox(tt("Hotkeys"))
            keys_box = QVBoxLayout(keys)
            keys_row = QHBoxLayout()
            self.hotkeys_button = QPushButton(tt("Edit Hotkeys…"))
            self.hotkeys_button.setStyleSheet(theme.SMALL_PILL_STYLE)
            self.hotkeys_button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.hotkeys_button.setAutoDefault(False)
            self.hotkeys_button.clicked.connect(lambda: self.on_hotkeys and self.on_hotkeys())
            keys_row.addWidget(self.hotkeys_button)
            keys_row.addStretch(1)
            keys_box.addLayout(keys_row)
            keys_box.addStretch(1)

            safety = QGroupBox(tt("Going live"))
            box = QVBoxLayout(safety)
            self.confirm_go_live = QCheckBox(tt("Ask before going live"))
            self.confirm_go_live.setChecked(q.value(CONFIRM_GO_LIVE, False, type=bool))
            box.addWidget(self.confirm_go_live)
            self.confirm_stream = QCheckBox(tt("Ask before ending the stream"))
            self.confirm_stream.setChecked(confirm_enabled(CONFIRM_STREAM))
            box.addWidget(self.confirm_stream)
            self.confirm_recording = QCheckBox(tt("Ask before stopping a recording"))
            self.confirm_recording.setChecked(confirm_enabled(CONFIRM_RECORDING))
            box.addWidget(self.confirm_recording)
            # Going live and recording together (user 2026-12-02): only here now, not on the Recording page.
            self.record_with_live = QCheckBox(tt("Record when I go live"))
            self.record_with_live.setToolTip(tr("Recording starts with the stream and stops when it ends."))
            self.record_with_live.setChecked(self.collection.recording.record_when_live)
            box.addWidget(self.record_with_live)
            self.keep_recording = QCheckBox(tt("Keep recording when the stream ends"))
            self.keep_recording.setToolTip(tr("With \"Record when I go live\": the recording carries on"))
            self.keep_recording.setChecked(q.value(KEEP_RECORDING, False, type=bool))
            box.addWidget(self.keep_recording)
            self.replay_on_live = QCheckBox(tt("Start Instant replay when I go live"))
            self.replay_on_live.setChecked(q.value(REPLAY_ON_LIVE, False, type=bool))
            box.addWidget(self.replay_on_live)

            from sprigcast.app.preview import snap_settings

            snap_now = snap_settings()
            snapping = QGroupBox(tt("Snapping"))
            sform = QFormLayout(snapping)
            sform.setVerticalSpacing(12)
            self.snap_on = Switch()
            self.snap_on.setToolTip(tr("Hold Ctrl while dragging to place a part without snapping"))
            self.snap_on.setChecked(snap_now["enabled"])
            self.snap_distance = QComboBox()
            self.snap_distance.setToolTip(tr("How close a part comes before it snaps"))
            for px in SNAP_DISTANCES:
                self.snap_distance.addItem(tr("{px} px", px=px), float(px))
            near = min(SNAP_DISTANCES, key=lambda px: abs(px - snap_now["distance"]))
            self.snap_distance.setCurrentIndex(SNAP_DISTANCES.index(near))
            on_row = QHBoxLayout()
            on_row.setSpacing(12)
            on_row.addWidget(self.snap_on)
            on_row.addWidget(self.snap_distance)
            on_row.addStretch(1)
            sform.addRow(tt("Snap"), on_row)
            snap_row = QHBoxLayout()
            snap_row.setSpacing(18)
            self.snap_to: dict[str, QCheckBox] = {}
            for key, label in (("edges", "Edges"), ("sources", "Parts"), ("center", "Center")):
                tick = QCheckBox(tt(label))
                tick.setProperty("tick", True)  # three picks in a row: tick boxes read better than switches
                tick.setChecked(snap_now[key])
                snap_row.addWidget(tick)
                self.snap_to[key] = tick
            snap_row.addStretch(1)
            sform.addRow(tt("Snap to"), snap_row)

            def snap_follow(on: bool) -> None:
                self.snap_distance.setEnabled(on)
                for tick in self.snap_to.values():
                    tick.setEnabled(on)
            self.snap_on.toggled.connect(snap_follow)
            snap_follow(self.snap_on.isChecked())

            from sprigcast.app import projector, privacy

            popouts = QGroupBox(tt("Projectors"))
            pbox = QVBoxLayout(popouts)
            self.projector_hide_pointer = QCheckBox(tt("Hide the mouse pointer"))
            self.projector_hide_pointer.setToolTip(tr("On full-screen projectors"))
            self.projector_hide_pointer.setChecked(projector.hide_pointer())
            pbox.addWidget(self.projector_hide_pointer)
            self.projector_on_top = QCheckBox(tt("Always on top"))
            self.projector_on_top.setToolTip(tr("Projector windows stay above other windows"))
            self.projector_on_top.setChecked(projector.on_top())
            pbox.addWidget(self.projector_on_top)
            self.projector_reopen = QCheckBox(tt("Reopen them next time"))
            self.projector_reopen.setToolTip(tr("The projectors open when you close SprigCast come back when it starts"))
            self.projector_reopen.setChecked(projector.reopen())
            pbox.addWidget(self.projector_reopen)

            from sprigcast.app import tray

            # (user 2026-12-18: each system's own words) a Mac calls it the menu bar
            mac = sys.platform == "darwin"
            in_tray = QGroupBox(tt("Menu bar") if mac else tt("System tray"))
            tbox = QVBoxLayout(in_tray)
            self.tray_show = QCheckBox(tt("Show in the menu bar") if mac else tt("Show in the tray"))
            self.tray_show.setChecked(tray.wanted())
            tbox.addWidget(self.tray_show)
            self.tray_minimize = QCheckBox(tt("Minimize to the menu bar") if mac else tt("Minimize to the tray"))
            self.tray_minimize.setToolTip(tr("With Start minimized, SprigCast starts there"))
            self.tray_minimize.setChecked(q.value(tray.MINIMIZE_TO, False, type=bool))
            tbox.addWidget(self.tray_minimize)
            self.tray_close = QCheckBox(tt("Close to the menu bar") if mac else tt("Close to the tray"))
            self.tray_close.setToolTip(tr("The window's × hides it and SprigCast keeps running. Quit is on its menu "
                                          "bar icon.") if mac else
                                       tr("The window's × hides it and SprigCast keeps running. Quit is on the tray icon."))
            self.tray_close.setChecked(q.value(tray.CLOSE_TO, False, type=bool))
            tbox.addWidget(self.tray_close)

            kept = self._tray_kept = {}  # what the two were before the tray was unticked

            def tray_on(on: bool) -> None:
                # Without the tray icon there's nowhere to go: the two show as off, and come back as they
                # were when it's ticked again.
                for tick in (self.tray_minimize, self.tray_close):
                    if on:
                        tick.setChecked(kept.pop(tick, tick.isChecked()))
                    else:
                        kept[tick] = tick.isChecked()
                        tick.setChecked(False)
                    tick.setEnabled(on)

            self.tray_show.toggled.connect(tray_on)
            tray_on(self.tray_show.isChecked())
            from PySide6.QtWidgets import QSystemTrayIcon

            if not QSystemTrayIcon.isSystemTrayAvailable():
                # (Lichen, build 19 Ubuntu) GNOME shows no tray icons on its own: say why the three do nothing
                for tick in (self.tray_show, self.tray_minimize, self.tray_close):
                    tick.setEnabled(False)
                no_tray = QLabel(tr("This desktop has no tray. On GNOME, turn on the AppIndicator extension, "
                                    "then open Settings again."))
                no_tray.setWordWrap(True)
                no_tray.setStyleSheet(f"color: {theme.LABEL};")
                tbox.addWidget(no_tray)

            private = QGroupBox(tt("Privacy"))
            prbox = QVBoxLayout(private)
            self.hide_from_capture = QCheckBox(tt("Hide SprigCast from screen capture"))
            self.hide_from_capture.setToolTip(tr("Display captures and screen sharing leave out SprigCast's own windows."
                                              "\nProjectors still show."))
            self.hide_from_capture.setChecked(privacy.hidden())
            self.hide_from_capture.setEnabled(privacy.supported())
            prbox.addWidget(self.hide_from_capture)
            if not privacy.supported():  # Windows' own window setting. Only ever hidden here: shown before it has a
                private.hide()  # parent, Windows flashed it as a window of its own (Dew, build 15)

            from sprigcast.app import logbook

            logs = QGroupBox(tt("Logs"))
            lform = QFormLayout(logs)
            self.keep_logs = QComboBox()
            for days in logbook.KEEP_CHOICES:
                self.keep_logs.addItem((tr("{days} days", days=days) if days else tr("Forever")), tr(days))
            self.keep_logs.setCurrentIndex(max(0, self.keep_logs.findData(logbook.keep_days())))
            lform.setVerticalSpacing(12)
            keep_row = QHBoxLayout()
            keep_row.addWidget(self.keep_logs)
            keep_row.addStretch(1)
            lform.addRow(tt("Keep for"), keep_row)
            from sprigcast.app import share_reports

            self.share_streams = Switch()
            self.share_streams.setAccessibleName(tr(share_reports.LABEL))
            self.share_streams.setChecked(share_reports.enabled())
            self.share_streams.setToolTip(tr("After each stream, a crash, or an import that missed something: the log "
                                          "and your PC's details. Keys, passwords, names, addresses and chat are "
                                          "removed first. Kept 30 days"))
            lform.addRow(tt("Share logs"), self.share_streams)
            install = QLabel(share_reports.install_id()[:8] + "…")
            install.setToolTip(share_reports.install_id())
            install.setStyleSheet(f"color: {theme.MUTED}")
            copy = QPushButton(tt("Copy"))
            copy.setStyleSheet(theme.SMALL_PILL_STYLE)
            copy.setCursor(Qt.CursorShape.PointingHandCursor)
            copy.setAutoDefault(False)
            copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(share_reports.install_id()))
            install_row = QHBoxLayout()
            install_row.setSpacing(12)
            install_row.addWidget(install)
            install_row.addWidget(copy)
            install_row.addStretch(1)
            lform.addRow(tt("Install ID"), install_row)

            from sprigcast.app import features

            used = QGroupBox(tt("Features"))
            used_box = QVBoxLayout(used)
            off = features.off()
            self.feature_ticks: dict[str, QCheckBox] = {}
            for name, label in sorted(features.FEATURES.items(), key=lambda kv: kv[1]):
                tick = QCheckBox(tt(label))
                tick.setChecked(name not in off)
                tick.setToolTip(tr("Off: hidden from Live and nothing of it is loaded"))
                used_box.addWidget(tick)
                self.feature_ticks[name] = tick

            for card in (safety, startup, updates, keys, snapping, used, in_tray, popouts, self._data_card(), logs, private):
                page.add(card)  # in order of importance, two to a row

        if self.isVisible():
            self._slice(rest)
        else:
            rest()
        return page

    def _appearance_page(self) -> QWidget:
        """Appearance: the theme, text size and a color preset. Text size and colors show after a restart: every
        style in the app is built from them as SprigCast starts (theme.py)."""

        from sprigcast.app.look_preview import LookPreview, ThemeTile

        look = QGroupBox(tt("Theme"))
        box = QVBoxLayout(look)
        box.setSpacing(14)
        self.theme = QComboBox()  # what is picked; the tiles below are how you pick it
        for key, label in THEMES.items():
            self.theme.addItem(tr(label), key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(chosen_theme())))
        self.theme.hide()
        box.addWidget(self.theme)
        # Dark or Light: each has its own themes, and only that list shows (user 2026-11-28).
        self.theme_mode = Segmented(list(theme.MODES.items()), theme.mode_of(self.theme.currentData()))
        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.addWidget(self.theme_mode)
        mode_row.addStretch(1)
        box.addLayout(mode_row)
        tiles = QGridLayout()
        tiles.setContentsMargins(0, 0, 0, 0)
        tiles.setSpacing(10)
        self.theme_tiles: dict[str, ThemeTile] = {}
        for i, (key, label) in enumerate(THEMES.items()):
            tile = ThemeTile(key, label, theme.chosen_colors())
            tile.setChecked(key == self.theme.currentData())
            tile.clicked.connect(lambda _=False, k=key: self.theme.setCurrentIndex(self.theme.findData(k)))
            self.theme_tiles[key] = tile
        for column in range(THEME_TILES_ACROSS):
            tiles.setColumnStretch(column, 1)
        box.addLayout(tiles)
        last_in: dict[str, str] = {theme.mode_of(self.theme.currentData()): self.theme.currentData()}

        def show_mode(mode: str, pick: bool = True) -> None:
            shown = [key for key in self.theme_tiles if theme.mode_of(key) == mode]
            for tile in self.theme_tiles.values():
                tiles.removeWidget(tile)
                tile.hide()
            for i, key in enumerate(shown):
                tiles.addWidget(self.theme_tiles[key], i // THEME_TILES_ACROSS, i % THEME_TILES_ACROSS)
                self.theme_tiles[key].show()
            if pick and theme.mode_of(self.theme.currentData()) != mode:  # the theme last picked in this mode
                self.theme.setCurrentIndex(self.theme.findData(last_in.get(mode, shown[0])))

        show_mode(self.theme_mode.value() or "dark", pick=False)
        self.theme_mode.picked.connect(show_mode)
        self.theme.currentIndexChanged.connect(  # coming back to a mode brings back the theme last picked in it
            lambda *_: last_in.__setitem__(theme.mode_of(self.theme.currentData()), self.theme.currentData()))
        self.color_preview = LookPreview(self.theme.currentData(), theme.chosen_colors(), theme.chosen_text_size())

        def theme_picked() -> None:
            key = self.theme.currentData()
            last_in[theme.mode_of(key)] = key
            for name, tile in self.theme_tiles.items():
                tile.setChecked(name == key)
            self.color_preview.show_theme(key)

        self.theme.currentIndexChanged.connect(theme_picked)

        text = QGroupBox(tt("Text and colors"))
        form = QFormLayout(text)
        form.setVerticalSpacing(12)
        self.text_size = Segmented([(key, label) for key, (label, _scale) in theme.TEXT_SIZES.items()],
                                   theme.chosen_text_size())
        self.text_size.picked.connect(self.color_preview.show_text_size)
        form.addRow(tt("Text size"), self.text_size)
        self.spacing = Segmented([(key, label) for key, (label, _scale) in theme.SPACINGS.items()],
                                 theme.chosen_spacing())
        self.spacing.setToolTip(tr("The room between and around things. Takes effect the next time SprigCast opens."))
        form.addRow(tt("Spacing"), self.spacing)
        self.color_preset = Segmented(list(theme.COLOR_PRESETS.items()), theme.chosen_colors())
        self.color_preset.picked.connect(self.color_preview.show_preset)
        self.color_preset.picked.connect(lambda preset: [t.show_preset(preset) for t in self.theme_tiles.values()])
        form.addRow(tt("Colors"), self.color_preset)
        from sprigcast.core import lang

        self.language = _FitCombo()
        self.language.setObjectName("languagePick")
        self.language.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        for code, name in lang.LANGUAGES.items():  # each by its own name, so anyone finds theirs
            self.language.addItem(name, code)
        saved = str(QSettings().value(lang.KEY, lang.chosen()) or lang.ENGLISH)
        self.language.setCurrentIndex(max(0, self.language.findData(saved)))
        language_row = QHBoxLayout()
        language_row.addWidget(self.language)
        language_row.addStretch(1)
        form.addRow(tt("Language"), language_row)
        preview = QGroupBox(tt("Preview"))  # how the picked theme, size and colors look (not in mockup 27: kept)
        preview_box = QVBoxLayout(preview)
        preview_box.addWidget(self.color_preview)
        page = CardColumns()
        for card in (look, text):
            page.add(card)
        page.add(preview, wide=True)
        return page

    def _apply_appearance(self) -> None:
        settings = QSettings()
        def looks() -> list[str]:  # as SprigCast reads them (a setting never saved counts as its default)
            return [theme.chosen_theme(), theme.chosen_text_size(), theme.chosen_spacing(), theme.chosen_colors()]

        before = looks()
        settings.setValue(theme.THEME_KEY, self.theme.currentData())
        settings.setValue(theme.TEXT_SIZE_KEY, self.text_size.value() or "normal")
        settings.setValue(theme.SPACING_KEY, self.spacing.value() or "normal")
        settings.setValue(theme.COLORS_KEY, self.color_preset.value() or "default")
        after = looks()
        # (user 2026-12-04) a new theme or colors only: painted in place on Apply (restyle.py), live or not; text
        # size and spacing are measured into every layout, so those still reopen SprigCast
        self._looks_live = after != before and after[1:3] == before[1:3]
        self._looks_changed = after != before and not self._looks_live
        from sprigcast.core import lang

        settings.setValue(lang.KEY, self.language.currentData() or lang.ENGLISH)

    def _data_card(self) -> QGroupBox:
        """Your Data: scenes from OBS, Streamlabs or Meld (where people look for it, beside the Gardens menu's
        Import), and Clear My Data (keys, sign-ins, settings and files go, then SprigCast closes)."""
        card = QGroupBox(tt("Your data"))
        box = QVBoxLayout(card)
        box.setSpacing(12)
        box.addWidget(_hint("Bring your scenes over from OBS, Streamlabs or Meld."))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.import_button = QPushButton(tt("Import"))
        self.import_button.setStyleSheet(theme.SMALL_PILL_STYLE)
        self.import_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_button.setAutoDefault(False)
        self.import_button.setToolTip(tr("Settings closes first. Changes you haven't applied are dropped."))
        self.import_button.clicked.connect(lambda: self.on_import and self.on_import(self))
        row.addWidget(self.import_button)
        self.clear_data_button = QPushButton(tt("Clear my data…"))
        self.clear_data_button.setStyleSheet(theme.REMOVE_PILL)
        self.clear_data_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_data_button.setAutoDefault(False)
        self.clear_data_button.setToolTip(tr("Delete everything SprigCast keeps on this PC."))
        self.clear_data_button.clicked.connect(lambda: self.on_clear_data and self.on_clear_data(self))
        row.addWidget(self.clear_data_button)
        row.addStretch(1)
        box.addLayout(row)
        box.addStretch(1)
        return card

    def _this_pc_card(self) -> QGroupBox:
        """This PC: the tier Optimize picked, and the settings that decide how much of the PC SprigCast uses."""
        from sprigcast.app import lowend

        card = QGroupBox(tt("This PC"))
        form = QFormLayout(card)
        form.setVerticalSpacing(12)
        tier_row = QHBoxLayout()
        tier_row.setSpacing(12)
        self.tier = _TierLabel(tr("Checking…"))
        self.tier.setObjectName("valueChip")
        tier_row.addWidget(self.tier)
        self.optimize_button = QPushButton(tt("Optimize again"))
        self.optimize_button.setStyleSheet(theme.SMALL_PILL_STYLE)
        self.optimize_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.optimize_button.setAutoDefault(False)
        self.optimize_button.setToolTip(tr("Check this PC and pick stream and recording settings that fit it"))
        self.optimize_button.setEnabled(not (self.streaming or self.recording))
        self.optimize_button.clicked.connect(self._optimize)
        tier_row.addWidget(self.optimize_button)
        tier_row.addStretch(1)
        form.addRow(tt("Settings for"), tier_row)
        stored = lowend.stored_tier()
        if stored:
            self.tier.setText(tr(lowend.TIERS[stored]))
        else:  # never optimized: worked out from the PC on a worker (reading the registry can take a moment)
            from sprigcast.core import workers

            found: list[str] = []
            workers.run(lambda: found.append(lowend.tier(lowend.pc_facts())), name="pc-tier")

            def show() -> None:
                if found:
                    self._tier_poll.stop()
                    stored_now = lowend.stored_tier()  # Optimize may have run meanwhile (row 178)
                    self.tier.setText(tr(lowend.TIERS[stored_now] if stored_now else lowend.TIERS[found[0]]))
                    self.tier.setToolTip("" if stored_now else tr("Not optimized yet: Optimize again checks this PC "
                                                                  "and picks settings that fit it"))

            self._tier_poll = QTimer(self, interval=100)
            self._tier_poll.timeout.connect(show)
            self._tier_poll.start()

        self.priority = QComboBox()
        for key, label in priority.LEVELS.items():
            self.priority.addItem(tr(label), key)
        self.priority.setCurrentIndex(max(0, self.priority.findData(priority.chosen())))
        self.priority.setToolTip(tr("Above normal keeps the stream smooth while a game uses the CPU"))
        if systems.has("process_priority"):  # a Mac or Linux won't raise an app's priority without admin rights
            form.addRow(tt("Priority"), self.priority)
        from sprigcast.core import graphics_card

        self.graphics_card = None
        gpus = graphics_card.cards()
        if graphics_card.offered(gpus):  # two or more cards, on Windows or Linux (core/graphics_card.py)
            self.graphics_card = QComboBox()
            self.graphics_card.addItem(tr("Automatic"), graphics_card.AUTOMATIC)
            for gpu in sorted(gpus, key=lambda c: c.name.lower()):
                self.graphics_card.addItem(gpu.name, gpu.key)
            self.graphics_card.setCurrentIndex(max(0, self.graphics_card.findData(graphics_card.chosen())))
            self.graphics_card.setToolTip(tr("Automatic uses the fastest card.\nA new choice is used after a restart."))
            self.graphics_card.currentIndexChanged.connect(lambda _i: self._show_restart_note())
            form.addRow(tt("Graphics card"), self.graphics_card)
        self.sleep_sources = QComboBox()
        for key, label in SLEEP_CHOICES.items():
            self.sleep_sources.addItem(tr(label), key)
        self.sleep_sources.setCurrentIndex(max(0, self.sleep_sources.findData(sleep_policy())))
        self.sleep_sources.setToolTip(tr("Paused sources use no memory or CPU and start again when their bloom is "
                                      "shown.\nA paused camera takes about a second to come back, unless it's set to stay ready."))
        form.addRow(tt("Hidden sources"), self.sleep_sources)
        now = preview_choice()
        self.preview_live_on = Switch()  # Preview while live: on or off, then how smooth (user 2026-11-27)
        self.preview_live_on.setChecked(now != "off")
        self.preview_live_on.setToolTip(tr("Off: the previews stop drawing while you're live or recording, leaving more\n"
                                        "of the graphics card for the stream. Your stream looks the same."))
        form.addRow(tt("Preview while live"), self.preview_live_on)
        self.preview_live = _Picks(list(PREVIEW_PICKS.items()), now if now != "off" else "smooth")
        self.preview_live.setToolTip(tr("Light draws the preview half as often: lighter on a slower PC."))
        form.addRow(tt("Preview speed"), self.preview_live)
        speed_row = form.rowCount() - 1
        self.preview_live_on.toggled.connect(lambda on: form.setRowVisible(speed_row, on))
        form.setRowVisible(speed_row, now != "off")
        from sprigcast.core import motion

        self.plugin_motion = _Picks([(k, tr(v)) for k, v in motion.PICKS.items()], motion.chosen())
        self.plugin_motion.setToolTip(tr("Light: plugins that move (Emote wall, Ticker, Critter Catch, Now playing, "
                                         "Audio visualizer)\ndraw fewer pictures a second. Lighter on a slower PC."))
        form.addRow(tt("Plugin motion"), self.plugin_motion)
        from sprigcast.app.preview import show_overflow_setting

        self.show_overflow = Switch()
        self.show_overflow.setToolTip(tr("In Build, the parts of things hanging off the canvas are drawn hatched"))
        self.show_overflow.setChecked(show_overflow_setting())
        form.addRow(tt("Outside canvas"), self.show_overflow)
        from sprigcast.app.preview import show_samples_setting

        self.show_samples = Switch()
        self.show_samples.setToolTip(tr("In an open sprig, plugins with nothing to show yet are drawn as a faded sample. "
                                        "Off: they show only when they pop up, or while picked."))
        self.show_samples.setChecked(show_samples_setting())
        form.addRow(tt("Plugin samples"), self.show_samples)
        return card

    def _v1_stream_places(self) -> None:
        """Stream → Places as V1 mockup 28 (user's Settings layout, 2026-12-02): the places as a row of cards
        along the top with the add tile; the picked place's logo, name and a ▾ for its service, Active, Test only
        and a red Remove; Connection, Picture and Enhanced Broadcasting in two columns of same-height cards. The
        rows, rules and saving are StreamPage's own (and the place pop-up's)."""
        import shiboken6

        page = self.__dict__.get("stream_page")
        if page is None or not shiboken6.isValid(page) or getattr(page, "_v1", False):
            return
        page.finish()
        page._v1 = True
        from sprigcast.app import icons

        # The places along the top
        root = page.layout()
        left = root.itemAt(0).layout()
        for i in range(root.count()):
            item = root.itemAt(i)
            if item.widget() is not None and item.widget().objectName() == "streamDivider":
                item.widget().hide()
        scroll = next(root.itemAt(i).widget() for i in range(root.count())
                      if root.itemAt(i).widget() is not None and root.itemAt(i).widget().objectName() == "streamScroll")
        root.removeWidget(scroll)
        while left.count():
            item = left.takeAt(0)
            if item.widget() is not None and item.widget().objectName() == "streamListTitle":
                item.widget().hide()
        root.removeItem(left)
        while root.count():
            root.takeAt(0)
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        top = QHBoxLayout()
        top.setSpacing(10)
        places = page.list
        places.setFlow(QListWidget.Flow.LeftToRight)
        places.setWrapping(False)
        places.setMinimumWidth(0)
        places.setMaximumWidth(16777215)
        places.setSpacing(4)
        places.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        places.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        places.setSizeAdjustPolicy(QListWidget.SizeAdjustPolicy.AdjustIgnored)
        def row_width() -> int:
            """Every card at the width its words need (the delegate's own measure, which counts the card's padding
            and the bold-free text), plus their gaps: a card was cut off ("Horizontal · Enhanced · Test" lost its
            end on Windows, user 2026-12-10) when the row was measured before its words changed or were laid out."""
            model, total = places.model(), 0
            for i in range(places.count()):
                hint = places.sizeHintForIndex(model.index(i, 0)).width()
                total += max(hint, places.visualItemRect(places.item(i)).width()) + 2 * places.spacing()
            return total + 4

        def fit_row(*_args) -> None:  # as wide as its cards, so the Add Place button sits just after the last one
            QTimer.singleShot(0, places, lambda: places.setFixedWidth(min(row_width(), max(200, holder.width() - 180))))

        page._fit_list = fit_row  # (it fitted the list's height to a column of cards)
        places.setMaximumHeight(16777215)
        # Two lines of the card's words (name, then shape) plus its padding and edge, at the system's text size: at
        # a fixed 66 px GNOME's 11 pt text (Lichen's Ubuntu, build 19) left room for one, so it read "Twitch…"
        places.ensurePolished()
        row_h = max(PLACE_ROW_HEIGHT, 2 * places.fontMetrics().lineSpacing() + 2 * 10 + 2 + 14)
        places.setFixedHeight(row_h)
        places.setStyleSheet(f"#placeCards::item {{ margin-bottom: 0px; margin-right: {PLACE_GAP}px; min-width: 150px; }}")
        places.model().dataChanged.connect(fit_row)  # a card's words changed (Enhanced, Test): it's measured again
        top.addWidget(places)
        # Add Place: a button of its own beside the cards, not a green tile glued to them (user 2026-12-10). A dashed
        # outline in the card's shape says "a new card goes here"; no fill colour, so no colour of another job.
        page.add_button.setText(tt("Add Place"))
        page.add_button.setObjectName("streamAdd")
        page.add_button.setIcon(icons.icon("plus", theme.LABEL, 16))
        page.add_button.setIconSize(QSize(16, 16))
        page.add_button.setMinimumSize(0, 0)
        page.add_button.setMaximumSize(16777215, 16777215)
        page.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        page.add_button.setStyleSheet(
            f"QPushButton#streamAdd {{ background: transparent; color: {theme.LABEL}; border: 1px dashed {theme.FIELD_EDGE};"
            f" border-radius: 14px; padding: 0px 18px; font-weight: 600;"
            f" min-height: {row_h - 14}px; max-height: {row_h - 14}px; }}"
            f"QPushButton#streamAdd:hover {{ color: {theme.TEXT_BRIGHT}; border-color: {theme.LABEL};"
            f" background: {theme.RAISED_HOVER}; }}")
        page.add_button.setToolTip(tr("Add place"))
        page.add_button.setAccessibleName(tr("Add place"))
        top.addSpacing(4)
        top.addWidget(page.add_button, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addStretch(1)
        column.addLayout(top)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {theme.EDGE};")
        column.addWidget(line)
        column.addWidget(scroll, 1)
        root.addWidget(holder, 1)
        fit_row()

        # The picked place's heading: logo, name ▾ (its service), Active, Test only … Remove
        form = page.form_widget
        groups = form.layout()
        hero = groups.itemAt(0).layout()
        hero.setStretchFactor(page.hero, 0)
        pick = QPushButton("")
        pick.setIcon(icons.icon("chevron-down", theme.MUTED, 16))
        pick.setFixedSize(26, 26)
        pick.setCursor(Qt.CursorShape.PointingHandCursor)
        pick.setToolTip(tr("Service"))
        pick.setAccessibleName(tr("Service"))
        pick.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0; }")
        pick.clicked.connect(lambda: self._service_menu(pick))
        self.service_pick = pick
        hero.insertWidget(hero.indexOf(page.hero) + 1, pick)
        hero.insertSpacing(hero.indexOf(pick) + 1, 18)
        for label in (page.enabled_label, page.bandwidth_label):
            label.setWordWrap(False)
            label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
        hero.addStretch(1)
        foot = next(groups.itemAt(i).layout() for i in range(groups.count()) if groups.itemAt(i).layout() is not None
                    and groups.itemAt(i).layout().indexOf(page.remove_button) >= 0)
        foot.removeWidget(page.remove_button)
        page.remove_button.setStyleSheet(theme.REMOVE_PILL)
        hero.addWidget(page.remove_button)
        font = page.hero.font()
        font.setPixelSize(22)
        font.setWeight(font.Weight.Black)
        page.hero.setFont(font)

        # The cards: titles without the leaf, labels on the left, no helper lines (their words become tooltips)
        for leaf in form.findChildren(QLabel, "streamLeaf"):
            leaf.setParent(page._spare)
        cards = (page._connection, page.video_box, page.enhanced_box)
        for card in cards:
            head = card.layout().itemAt(0).layout()
            head.setContentsMargins(20, 16, 20, 0)
            for i in range(head.count()):
                title = head.itemAt(i).widget()
                if isinstance(title, QLabel) and title.text():
                    font = title.font()
                    font.setPixelSize(SECTION_TITLE_PX)
                    font.setWeight(font.Weight.ExtraBold)
                    title.setFont(font)
                    title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        for layout in form.findChildren(QFormLayout):
            layout.setContentsMargins(20, 0, 20, 0)
            layout.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for label in form.findChildren(QLabel, "streamLabel"):
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            label.setStyleSheet(f"color: {theme.TEXT_BRIGHT if theme.mode_in_use == 'light' else theme.LABEL};"
                                " background: transparent;")
        page.enhanced.setToolTip(page.enhanced_intro.text().split("<a")[0].strip())
        page.key.setToolTip(page.key.toolTip())
        for widget in (page.service, page.help, page.limits, page.video_note, page.enhanced_intro, page.enhanced_note):
            for layout in form.findChildren(QFormLayout):
                if layout.indexOf(widget) >= 0:
                    row = layout.takeRow(widget)
                    for item in (row.labelItem, row.fieldItem):
                        if item is not None and item.widget() is not None:
                            item.widget().setParent(page._spare)
                    break
        for combo in (page.size_box, page.fps):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
        at = groups.indexOf(page._connection)
        for card in cards:
            groups.removeWidget(card)
        columns = CardColumns()
        for card in cards:
            columns.add(card)
        groups.insertWidget(at, columns)
        self.stream_cards = columns

    def _v1_stream_quality(self) -> None:
        """Stream → Quality in the Settings layout (mockup 29, user 2026-12-02): Encoder and Per Place side by side,
        Sound and Delay under them, Fine tuning (Expert) across the page; Twitch's note stays on top."""
        quality = self.stream_quality
        box = quality.layout()
        cards = [quality.stream_form, quality.places_box]
        sound_delay = [box.itemAt(i).widget() for i in range(box.count())
                       if isinstance(box.itemAt(i).widget(), QGroupBox) and box.itemAt(i).widget() not in
                       (quality.stream_form, quality.places_box, quality.stream_form.fine)]
        at = box.indexOf(quality.stream_form)
        for card in [*cards, *sound_delay, quality.stream_form.fine]:
            box.removeWidget(card)
        quality.places_box.setTitle(tt("Per place"))
        columns = CardColumns()
        for card in [*cards, *sound_delay]:
            columns.add(card)
        columns.add(quality.stream_form.fine, wide=True)
        box.insertWidget(at, columns)
        self.quality_cards = columns

    def _service_menu(self, button: QPushButton) -> None:
        """The ▾ beside a place's name: its service (Stream's Service list, the same choices)."""

        page = self.stream_page
        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        for i in range(page.service.count()):
            if not page.service.itemData(i):
                continue  # ("Pick a service": a new place's starting line)
            action = menu.addAction(page.service.itemIcon(i), page.service.itemText(i))
            action.setCheckable(True)
            action.setChecked(i == page.service.currentIndex())
            action.triggered.connect(lambda _=False, i=i: page.service.setCurrentIndex(i))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _optimize(self) -> None:
        self.optimize_requested.emit()
        self.reject()

    def _stream_page(self, encoder: str) -> QWidget:
        self.stream_page = StreamPage(self.collection, later=True)  # the list now, the form a part a tick
        for _part in range(StreamPage.PARTS):
            self._slice(self.stream_page.take_part)
        self._slice(self._v1_stream_places)  # once the form is all made: laid out as mockup 28
        gardens = getattr(self.parent(), "gardens", None)
        if gardens is not None:
            self.stream_page.other_paths_ids = gardens.taken_output_ids()
        places = QWidget()
        box = QVBoxLayout(places)
        box.setContentsMargins(0, 4, 0, 0)
        if self.streaming:  # only the places sending right now are locked; the rest can be fixed and started
            self.stream_page.set_live(self.live_places)
        box.addWidget(self.stream_page, 1)
        self.stream_tabs = QTabWidget()
        self.stream_tabs.addTab(places, tt("Destinations"))
        self.stream_tabs.addTab(QWidget(), tr("Quality"))  # made a tick later (_slice), or now if it's the one asked
        self.stream_tabs.currentChanged.connect(self._stream_tab_changed)

        def quality(now: bool = False):
            # Owned by the page from the start: made a tick before it's put in its tab, it was left behind (with
            # its drop-downs' lists) when the window went in between (the warm-up one, on a busy PC).
            self.stream_quality = StreamQuality(self.collection, encoder, streaming=self.streaming,
                                                parent=self.stream_tabs)
            self.stream_quality.hide()
            if hasattr(self.stream_quality, "set_expert"):
                self.stream_quality.set_expert(self._expert)
            self.stream_quality.go_to_places = lambda: self.stream_tabs.setCurrentIndex(0)
            self._v1_stream_quality()
            self.stream_quality.show_places(self.stream_page.outputs, self.collection.canvases)
            self._show_encoder_room()
            if now:
                put_in()
            else:  # made, then put in its tab (laid out and styled) a tick later: both at once were 150 ms
                self._slice(put_in)

        def put_in():
            import shiboken6

            if not shiboken6.isValid(self.stream_tabs):
                return
            tabs = self.stream_tabs
            current = tabs.currentIndex()
            stand_in = tabs.widget(1)
            tabs.removeTab(1)
            self.stream_quality.setHidden(False)  # (hidden while it waited to be put in)
            tabs.insertTab(1, _scrolled(self.stream_quality), tr("Quality"))
            tabs.setCurrentIndex(current)
            stand_in.deleteLater()
            self._tab_changed(self.stack.currentIndex())
        if self._subs.get("Stream") == "Quality":
            quality(now=True)
        else:
            self._slice(quality)
        return self.stream_tabs

    def _stream_tab_changed(self, index: int) -> None:
        """Quality shows what each place gets from the place list as it is now, unsaved choices too."""
        quality = self.__dict__.get("stream_quality")
        if index == 1 and quality is not None:
            quality.show_places(self.stream_page.outputs, self.collection.canvases)
            self._show_encoder_room()

    def _show_encoder_room(self) -> None:
        """The encoder's load (Garden check's last reading) on Quality's Load row; hidden when there is none."""
        from sprigcast.app.destinations import encoder_room, room_line

        main = self.parent()
        load = (getattr(main, "last_resources", None) or {}).get("encoder")
        sessions = main._encode_sessions() if hasattr(main, "_encode_sessions") else 0
        line = room_line(load, sessions)
        form = self.stream_quality.stream_form
        if line is None or not load:
            form.set_room(None)
        else:
            form.set_room(load, (encoder_room(load, sessions) or 0) > 0, line[1])

    def _recording_page(self, encoder: str) -> QWidget:
        self.recording_page = RecordingPage(
            self.collection.recording, self.default_recordings_folder, encoder, self.collection.canvases
        )
        self.recording_tabs = RecordingTabs(self.collection, encoder, self.recording_page, recording=self.recording,
                                            parts_later=True)
        for _part in self.recording_tabs.later:  # one part a tick (_slice); Save makes any left first
            self._slice(self.recording_tabs.take_part)
        tabs = self.recording_tabs.tabs
        for i in range(tabs.count()):  # each of its tabs scrolls on its own
            name, widget = tabs.tabText(i), tabs.widget(i)
            tabs.removeTab(i)
            widget.setHidden(False)  # (taking a tab out hides its page: left hidden, the Recording page was blank)
            tabs.insertTab(i, _scrolled(widget), name)
        tabs.setCurrentIndex(0)
        return self.recording_tabs

    def _tab_changed(self, row: int) -> None:
        quality = self.__dict__.get("stream_quality")  # (made a tick after the page: then this runs again)
        if 0 <= row < len(TABS) and TABS[row] == "Stream" and quality is not None:
            # the banner follows the place list's unsaved choices
            quality.banner.setVisible(any(
                o.enabled and o.service == "twitch" and o.enhanced for o in self.stream_page.outputs
            ))

    def _audio_page(self, audio_devices) -> QWidget:
        from sprigcast.app.audio_page import AudioPage

        # The tab asked for (the Sound card's gear: Sounds) now, the others a tick apart (_slice)
        first = self._subs.get("Audio") or "Devices"
        main = self.parent()
        levels = (lambda: main._last_levels) if hasattr(main, "_last_levels") else None  # the Devices meters
        # Made inside its page from the start: put in afterwards, Qt went through every field again to hand it the
        # page's look (51 ms of the Sound gear's first open on the PC, 2026-11-19).
        page = _page()
        self.audio_page = AudioPage(self.collection, audio_devices, recording=self.recording,
                                    streaming=self.streaming, first=first, levels=levels, parent=page)
        page.layout().insertWidget(0, self.audio_page)
        for name in list(self.audio_page.later):
            self._slice(lambda name=name: self.audio_page.build_tab(name, later=self._slice_first))
        return page

    def _show_fps_warning(self, canvas_id: str, fps: int) -> None:
        """Under the frame rate: a short line when it's more than this PC can encode, the reasons on hover."""
        label = self._fps_warnings.get(canvas_id)
        if label is None:
            return
        from sprigcast.app import lowend
        from sprigcast.output.recorder import pick_codec

        try:
            cpu = self.collection.stream_encoder.encoder == "libx264" or pick_codec() == "libx264"
            why = lowend.fps_too_high(fps, cpu)
        except Exception:  # noqa: BLE001 (only a note)
            why = ""
        label.setText(tr("Too much for this PC: try {fps} fps", fps=lowend.LIGHT_FPS) if why else "")
        label.setToolTip(tr(why) if why else "")
        label.setVisible(bool(why))

    def _video_page(self) -> QWidget:
        """Canvases (a card each, side by side: on, size, frame rate; "Sent out at" for experts) and the camera."""
        from sprigcast.app.live_stage import Switch

        pending = pending_video()
        locked = self.streaming or self.recording
        self.video_fields: dict[str, tuple[QCheckBox, QSpinBox, QSpinBox, FpsPick]] = {}
        self.video_output: dict[str, tuple[QComboBox, QComboBox]] = {}
        self.video_sizes: dict[str, QComboBox] = {}
        self.video_other_fps: dict[str, QComboBox] = {}
        self.video_heads: dict[str, tuple[QLabel, QLabel]] = {}
        self._fps_warnings: dict[str, QLabel] = {}
        side_by_side = QHBoxLayout()
        side_by_side.setContentsMargins(0, 0, 0, 0)
        side_by_side.setSpacing(SECTION_GAP)
        sent = self.sent_out = BadgedGroup("Sent out at", "Expert")
        sent_form = QFormLayout(sent)
        sent_form.setVerticalSpacing(12)
        sent_form.setHorizontalSpacing(18)
        scaling = self.scaling = QComboBox()
        for key, label in DOWNSCALE_LABELS.items():
            scaling.addItem(tr(label), key)
        first = self.collection.canvases[0].downscale if self.collection.canvases else None
        scaling.setCurrentIndex(max(0, scaling.findData(first)))
        self._scaling_was = scaling.currentData()

        def scaling_needed(_=None) -> None:
            scaling.setEnabled(not locked and any(out.currentData() is not None for out, _s in self.video_output.values()))

        for canvas in self.collection.canvases:
            values = {"width": canvas.width, "height": canvas.height, "fps": canvas.fps}
            values.update({k: v for k, v in pending.get(canvas.id, {}).items() if k in values})
            card = QGroupBox(tt("{value} canvas", value=canvas.id.capitalize()))
            box = QVBoxLayout(card)
            box.setSpacing(14)
            head = QHBoxLayout()
            head.setSpacing(14)
            shape = CanvasShape(int(values["width"]), int(values["height"]))
            head.addWidget(shape)
            words = QVBoxLayout()
            words.setSpacing(2)
            big, small = QLabel(), QLabel()
            big.setObjectName("canvasSize")
            small.setObjectName("canvasNote")
            words.addWidget(big)
            words.addWidget(small)
            head.addLayout(words)
            head.addStretch(1)
            enabled = Switch()
            enabled.setChecked(canvas.enabled)
            enabled.setToolTip(tr("Off: this canvas stops rendering and leaves the window right away"))
            on_text = QLabel((tr("On") if canvas.enabled else tr("Off")))
            enabled.toggled.connect(lambda on, label=on_text: label.setText((tr("On") if on else tr("Off"))))
            head.addWidget(enabled)
            head.addWidget(on_text)
            box.addLayout(head)
            form = QFormLayout()
            form.setVerticalSpacing(12)
            form.setHorizontalSpacing(18)
            form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            size = QComboBox()
            size.setFixedWidth(250)  # the mockup's width, not the card's (V1 mockup 34)
            for w, h, name in canvas_sizes(int(values["width"]), int(values["height"])):
                size.addItem(f"{w}×{h} ({name})" if name else f"{w}×{h}", f"{w}x{h}")
            form.addRow(tt("Size"), size)
            width, height = QSpinBox(), QSpinBox()
            for number, value in ((width, values["width"]), (height, values["height"])):
                number.setRange(16, 7680)
                number.setSingleStep(2)
                number.setValue(int(value))
                number.setFixedWidth(96)
                # NoButtons + the window stylesheet collapses the text to nothing, so hide the arrows instead.
                number.setStyleSheet("QSpinBox { padding: 7px 14px; }"
                                     " QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }")
                number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            custom = QWidget()
            size_row = QHBoxLayout(custom)
            size_row.setContentsMargins(0, 0, 0, 0)
            size_row.setSpacing(10)
            size_row.addWidget(width)
            times = QLabel("×")
            times.setStyleSheet(f"color: {theme.MUTED}")
            size_row.addWidget(times)
            size_row.addWidget(height)
            size_row.addStretch(1)
            form.addRow("", custom)
            fps = FpsPick(int(values["fps"]))
            other = QComboBox()  # the rarer frame rates, for experts
            other.addItem(tr("Other"), None)
            for choice in FPS_CHOICES:
                if choice not in EVERYDAY_FPS:
                    other.addItem(tr("{choice} fps", choice=choice), choice)
            other.setFixedWidth(104)

            def other_picked(_=None, other=other, fps=fps):
                if other.currentData() is not None:
                    fps.set_value(other.currentData())
                    fps.picked.emit(other.currentData())
                    other.setCurrentIndex(0)

            other.currentIndexChanged.connect(other_picked)
            self.video_other_fps[canvas.id] = other
            fps_row = QHBoxLayout()
            fps_row.setSpacing(10)
            fps_row.addWidget(fps)
            fps_row.addWidget(other)
            fps_row.addStretch(1)
            form.addRow(tt("Frame rate"), fps_row)
            too_much = QLabel()  # a weak PC encoding on its CPU: 60 fps comes out choppy (report 2026-12-13)
            too_much.setStyleSheet(f"color: {theme.WARN}")
            form.addRow("", too_much)
            self._fps_warnings[canvas.id] = too_much
            self._show_fps_warning(canvas.id, int(values["fps"]))
            box.addLayout(form)
            box.addStretch(1)
            out = QComboBox()
            out.setMinimumWidth(240)
            out.setToolTip(tr("What viewers and recordings get. Smaller is lighter on the encoder and upload.\n"
                           "Each place in Stream can still pick its own size."))
            sent_form.addRow(canvas.id.capitalize(), out)

            def fill(_=None, out=out, width=width, height=height, current=canvas.output_short_side,
                     shape=shape, big=big, small=small, fps=fps, canvas_id=canvas.id):
                keep = out.currentData() if out.count() else current
                w, h = width.value(), height.value()
                short = min(w, h)
                out.blockSignals(True)
                out.clear()
                out.addItem(tr("Same as the canvas ({w}×{h})", w=w, h=h), None)
                for side in OUTPUT_SIDES[1:]:
                    if side < short:
                        k = side / short
                        out.addItem(tr("{value}×{value2}", value=round(w * k / 2) * 2, value2=round(h * k / 2) * 2), side)
                out.setCurrentIndex(max(0, out.findData(keep)))
                out.blockSignals(False)
                shape.set_size(w, h)
                big.setText(f"{w}×{h}")
                small.setText(tr("{value} · {value2} fps", value=tr('Landscape' if w > h else 'Portrait' if h > w else 'Square'), value2=fps.value()))
                scaling_needed()
                self._show_fps_warning(canvas_id, fps.value())

            def picked(_=None, size=size, width=width, height=height):
                wanted = size.currentData()
                if wanted is not None:
                    w, h = wanted.split("x")
                    width.setValue(int(w))
                    height.setValue(int(h))

            form.setRowVisible(custom, False)  # no sizes of your own: the boxes only carry the picked size
            at = size.findData(f"{int(values['width'])}x{int(values['height'])}")
            if at < 0:  # any other size (4K, an old custom one) comes back to 1080p when you save
                at = next(i for i in range(size.count()) if size.itemText(i).endswith(f"({DEFAULT_CANVAS})"))
            size.setCurrentIndex(at)
            size.currentIndexChanged.connect(picked)
            width.valueChanged.connect(fill)
            height.valueChanged.connect(fill)
            out.currentIndexChanged.connect(fill)
            fps.picked.connect(fill)
            self.video_fields[canvas.id] = (enabled, width, height, fps)
            self.video_output[canvas.id] = (out, scaling)
            self.video_sizes[canvas.id] = size
            self.video_heads[canvas.id] = (big, small)
            picked()
            fill()
            if locked:
                for widget in (enabled, size, width, height, fps, other, out):
                    widget.setEnabled(False)
            side_by_side.addWidget(card, 1)
        sent_form.addRow(tt("Scaling"), scaling)
        scaling_needed()
        canvases = QWidget()
        canvases.setLayout(side_by_side)
        canvases.setStyleSheet(
            f"QLabel#canvasSize {{ color: {theme.TEXT_BRIGHT}; font-size: 16px; font-weight: 700; }}"
            f"QLabel#canvasNote {{ color: {theme.MUTED}; }}")
        widgets: list[QWidget] = [canvases, sent]
        if locked:
            widgets.insert(0, _hint(tr("Stop streaming and recording to change the canvases.")))
        self._video_expert()
        self.video_tabs = QTabWidget()
        self.video_tabs.addTab(_scrolled(_page(*widgets)), tr("Canvases"))
        if not systems.has("virtual_camera"):
            return self.video_tabs
        self.video_tabs.addTab(QWidget(), tt("Virtual camera"))  # made a tick later (_slice), or now if it's asked

        def camera():
            self.camera_tab = CameraTab(self.collection)
            tabs = self.video_tabs
            current = tabs.currentIndex()
            stand_in = tabs.widget(1)
            tabs.removeTab(1)
            tabs.insertTab(1, _scrolled(self.camera_tab), tt("Virtual camera"))
            tabs.setCurrentIndex(current)
            stand_in.deleteLater()
        if self._subs.get("Video", "").lower() == "virtual camera":
            camera()
        else:
            self._slice(camera)
        return self.video_tabs

    def _video_expert(self) -> None:
        """Sent out at (output size and scaling): for experts, unless a size is already set (then it's shown, so
        it's never hidden while it changes what viewers get). Experts also get every frame rate."""
        outputs = self.__dict__.get("video_output", {})
        if outputs:
            self.sent_out.setVisible(self._expert or any(out.currentData() is not None for out, _s in outputs.values()))
        for other in self.__dict__.get("video_other_fps", {}).values():
            other.setVisible(self._expert)

    def _connections_page(self, control) -> QWidget:
        from sprigcast.app.connections_page import ConnectionsPage

        self.connections_page = ConnectionsPage(control)
        return _page(self.connections_page)

    # Restart -----------------------------------------------------------------------

    def _apply_general(self) -> None:
        settings = QSettings()
        self.collection.recording.record_when_live = self.record_with_live.isChecked()
        settings.setValue(CONFIRM_STREAM, self.confirm_stream.isChecked())
        settings.setValue(CONFIRM_RECORDING, self.confirm_recording.isChecked())
        settings.setValue(CONFIRM_GO_LIVE, self.confirm_go_live.isChecked())
        settings.setValue(KEEP_RECORDING, self.keep_recording.isChecked())
        settings.setValue(REPLAY_ON_LIVE, self.replay_on_live.isChecked())
        settings.setValue("editing/snap", self.snap_on.isChecked())
        settings.setValue("editing/snap_distance", self.snap_distance.currentData())
        for key, tick in self.snap_to.items():
            settings.setValue(f"editing/snap_{key}", tick.isChecked())
        from sprigcast.app.preview import OVERFLOW_KEY

        settings.setValue(OVERFLOW_KEY, self.show_overflow.isChecked())
        from sprigcast.app.preview import set_show_samples

        set_show_samples(self.show_samples.isChecked())
        from sprigcast.app import projector, privacy

        settings.setValue(projector.HIDE_POINTER, self.projector_hide_pointer.isChecked())
        settings.setValue(projector.ON_TOP, self.projector_on_top.isChecked())
        settings.setValue(projector.REOPEN, self.projector_reopen.isChecked())
        settings.setValue(privacy.HIDE_FROM_CAPTURE, self.hide_from_capture.isChecked())
        from sprigcast.app import tray

        settings.setValue(tray.SHOW, self.tray_show.isChecked())
        for key, tick in ((tray.MINIMIZE_TO, self.tray_minimize), (tray.CLOSE_TO, self.tray_close)):
            settings.setValue(key, self._tray_kept.get(tick, tick.isChecked()))  # kept for when the tray is back
        settings.setValue(autostart.START_MINIMIZED, self.start_minimized.isChecked())
        from sprigcast.app.updates import AUTO_CHECK, CHANNEL

        settings.setValue(AUTO_CHECK, self.auto_updates.isChecked())
        if getattr(self, "update_channel", None) is not None:
            settings.setValue(CHANNEL, self.update_channel.currentData())
        if autostart.supported() and self.start_with_windows.isChecked() != autostart.enabled():
            try:
                autostart.set_enabled(self.start_with_windows.isChecked())
            except OSError as exc:
                msgbox.warning(self, tr("Startup"), tr("That couldn't be changed: {exc}", exc=exc))
        settings.setValue(SLEEP_SETTING, self.sleep_sources.currentData())
        settings.setValue(PREVIEW_LIVE, self.preview_live.currentData() if self.preview_live_on.isChecked() else "off")
        from sprigcast.core import motion

        motion.save(self.plugin_motion.currentData())
        from sprigcast.app import features

        features.set_off({name for name, tick in self.feature_ticks.items() if not tick.isChecked()}, settings)
        from sprigcast.app import logbook

        settings.setValue(logbook.KEEP_SETTING, self.keep_logs.currentData())
        from sprigcast.app import share_reports

        if self.share_streams.isChecked() != share_reports.enabled(settings):  # untouched: still asked after a stream
            share_reports.set_enabled(self.share_streams.isChecked(), settings)
        from sprigcast.core import graphics_card

        if self.graphics_card is not None and self.graphics_card.currentData() != graphics_card.chosen():
            graphics_card.choose(self.graphics_card.currentData(), settings)
            log.info("graphics card: %s chosen, used from the next start", self.graphics_card.currentText())
        level = self.priority.currentData()
        if level != priority.chosen():
            priority.remember(level, settings)
            priority.set_cpu_priority(level)

    def _apply_video(self) -> None:
        settings = QSettings()
        on = {cid for cid, fields in self.video_fields.items() if fields[0].isChecked()}
        if on:  # switching a canvas on or off happens right away; at least one stays on
            for canvas in self.collection.canvases:
                canvas.enabled = canvas.id in on
        changes = {}
        for canvas in self.collection.canvases:
            enabled, width, height, fps = self.video_fields[canvas.id]
            wanted = {
                "width": width.value(),
                "height": height.value(),
                "fps": fps.currentData(),
            }
            current = {"width": canvas.width, "height": canvas.height, "fps": canvas.fps}
            if wanted != current:
                changes[canvas.id] = wanted
        for canvas in self.collection.canvases:
            out, scaling = self.video_output[canvas.id]
            canvas.output_short_side = out.currentData()
            if scaling.currentData() != self._scaling_was:  # one Scaling for every canvas: only when it was changed
                canvas.downscale = scaling.currentData()
        self._scaling_was = self.scaling.currentData()
        before = pending_video()
        if changes:
            settings.setValue(PENDING_VIDEO, json.dumps(changes))
        else:
            settings.remove(PENDING_VIDEO)
        if changes != before:
            log.info("video: Settings changed what waits for a restart: %s (was %s)", changes or "nothing",
                     before or "nothing")

    def _show_restart_note(self) -> None:
        from sprigcast.core import graphics_card

        canvas = bool(pending_video())
        looks = appearance_waiting()
        box = self.__dict__.get("graphics_card")  # (getattr would make the General page to find it)
        card = graphics_card.STARTED_WITH is not None and box is not None and \
            box.currentData() != graphics_card.STARTED_WITH
        # A new language waits for a restart too: it said nothing, and Restart now wasn't offered (Dew's row 107).
        waiting = canvas or looks or language_waiting() or card
        text = tr("Canvas changes wait for a restart") if canvas else \
            tr("Language changes after a restart") if language_waiting() else \
            tr("Graphics card changes after a restart") if card else \
            tr("The new theme shows when your stream ends") if self.streaming and _theme_only_waiting() else \
            tr("Theme, text size, spacing and colors change after a restart")
        self.restart_note.setText((tr(text) if waiting else ""))
        self.restart_note.setVisible(waiting)
        self.restart_button.setVisible(waiting and not (self.streaming or self.recording))

    def _add_go_back(self, box: QVBoxLayout) -> None:
        """(S3, user 2026-12-09) one click back to the version the last update replaced: shown only when one is kept
        (Windows installs), never while live or recording."""
        from sprigcast import go_back

        try:
            kept = go_back.kept()
        except Exception:  # noqa: BLE001 - a folder we can't read: no button, never a broken page
            log.debug("go back: couldn't look at the kept version", exc_info=True)
            kept = None
        self.go_back_button = None
        self.stable_button = None
        row = QHBoxLayout()
        row.setSpacing(12)
        from sprigcast import update

        if update.is_test_copy() and not update.private_copy():
            # (user 2026-12-10 "add rollback to stable build") a test build can go back to the newest stable
            # version: the update pop-up offers it, and updates follow Stable after
            stable = self.stable_button = QPushButton(tt("Go Back to Stable"))
            stable.setStyleSheet(theme.SMALL_PILL_STYLE + theme.RESET_COLORS)
            stable.setCursor(Qt.CursorShape.PointingHandCursor)
            stable.setAutoDefault(False)
            busy = self.streaming or self.recording
            stable.setEnabled(not busy and self.check_updates is not None)
            stable.setToolTip(tr("Stop streaming and recording first") if busy else
                              tr("Install the newest stable version over this test build. Your gardens and settings "
                                 "stay, and updates follow Stable from then on."))
            stable.clicked.connect(self._back_to_stable)
            row.addWidget(stable)
        if kept is None:
            if self.stable_button is not None:
                row.addStretch(1)
                box.addLayout(row)
            return
        row.setSpacing(12)
        button = self.go_back_button = QPushButton(tt("Go Back to {label}", label=kept.label))
        button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.RESET_COLORS)  # amber: "put it back", like Defaults
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAutoDefault(False)
        busy = self.streaming or self.recording
        button.setEnabled(not busy)
        button.setToolTip(tr("Stop streaming and recording first") if busy else
                          tr("SprigCast closes, swaps back to {label} and opens again. Your gardens and settings stay.",
                             label=kept.label))
        button.clicked.connect(lambda: self._go_back(kept.label))
        row.addWidget(button)
        if kept.kept_on:
            row.addWidget(_hint(tr("Kept {when}", when=kept.kept_on[:10])))
        row.addStretch(1)
        box.addLayout(row)

    def _back_to_stable(self) -> None:
        if self.streaming or self.recording:
            return
        self.back_to_stable_requested.emit()
        self.reject()

    def _go_back(self, label: str) -> None:
        from sprigcast.app.message import confirm

        if self.streaming or self.recording:
            return
        if confirm(self, "Go Back a Version", tr("SprigCast will close and open again as {label}. Your gardens, paths "
                   "and settings stay as they are. You can go forward again the same way.", label=label),
                   tt("Go Back"), tt("Stay"), danger=False, log_as="go back a version"):
            self.go_back_requested.emit()
            self.reject()

    def _restart(self) -> None:
        if self.apply():
            self.restart_requested.emit()
            self.accept()

    # Saving ------------------------------------------------------------------------

    def _ok(self) -> None:
        if self.apply():
            self.accept()

    def apply(self) -> bool:
        """Write back every page that was made (one never opened still matches what's saved). Returns False
        (and shows why) if something can't be saved. Making every page here held Save up for seconds while live."""
        self._flush_slices()  # the parts of made pages still waiting for their tick
        built = self._built
        if "Stream" in built:
            if not self.stream_page.apply_to(self.collection):
                self.open_tab("Stream/Destinations")
                return False
            self.stream_quality.apply_to(self.collection)
        if "Recording" in built:
            if not self.recording:
                self.recording_page.apply_to(self.collection.recording, self.default_recordings_folder)
            self.recording_tabs.apply_to(self.collection)
        if "Video" in built and systems.has("virtual_camera"):
            self.camera_tab.apply()
        if "Connections" in built:
            self.connections_page.apply()
        if "Audio" in built:
            self.audio_page.apply_to(self.collection, recording=self.recording)
        if "General" in built:
            self._apply_general()
        if "Appearance" in built:
            self._apply_appearance()
        if "Video" in built and not (self.streaming or self.recording):
            self._apply_video()
        # (user 2026-12-04 "if i am streaming then no ... recording yes incase i want to showcase it") never while
        # live: the new look waits (the restart note says so); while recording it is painted straight away
        if getattr(self, "_looks_live", False) and not self.streaming:
            self._looks_live = False
            from PySide6.QtWidgets import QApplication

            from sprigcast.app import restyle

            if not restyle.apply_new_look(QApplication.instance()):
                self._looks_changed = True  # couldn't: SprigCast reopens with it as before
        self._show_restart_note()
        self.applied.emit()
        if getattr(self, "_looks_changed", False) and not (self.streaming or self.recording):
            # (user 2026-12-03: "once you press apply it should update the theme instead of asking to restart")
            # SprigCast reopens by itself, back on this page, with the new look. While live or recording the
            # restart note stays and it waits for Restart now.
            self._looks_changed = False
            QSettings().setValue(REOPEN_AT, self.current_tab())
            QTimer.singleShot(0, self, self._reopen_with_new_look)
        return True

    def _reopen_with_new_look(self) -> None:
        log.info("settings: a new look applied: SprigCast reopens with it")
        self.restart_requested.emit()
        self.accept()
