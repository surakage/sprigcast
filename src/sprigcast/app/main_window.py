"""Main window: the Live and Build screens, their panels (app/panels.py), menus and the stats strip."""

from __future__ import annotations

import contextlib
import html
import logging
import os
import queue
import re
import time
import sys
import threading
import types
import zlib
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QSettings, QSize, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QCursor,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QImage,
    QKeySequence,
    QPainter,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QToolBar,
    QToolButton,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from sprigcast.core import systems
from sprigcast.app import message as msgbox
from sprigcast.app.lift import RAISED_PICK
from sprigcast.app.menu_look import PLAIN, ROW_ICON, V1Menu, line_icon, row_icon
from sprigcast.app.modal import modal
from sprigcast.app.open_folder import open_folder
from sprigcast.app.task_dot import task_dot
from sprigcast.app.labels import literal
from sprigcast.app import card as popups
from sprigcast.app import a11y
from sprigcast.app import custom_docks, doctor, health_cause, icons, safe_zones, theme
# Imported with the window, not at the first engine second: the first start after an install froze the window for
# 4.1-4.3 s on that import line, its thread idle (2-4% of a core) while it waited (PC, build 40 and V1 build 4,
# 2026-12-04). Loading it here does any such wait before the window is up.
from sprigcast.app.health_word import START_S, HealthJudge, Second
from sprigcast.app.camera_dialog import CameraDialog
from sprigcast.app.destinations import live_line
from sprigcast.app.filters_dialog import FiltersDialog
from sprigcast.app.fit import FitButton
from sprigcast.app.hotkeys import (
    SAVE_REPLAY,
    SCENE_PREFIX,
    GAME_PREFIX,
    STAND_BY_PREFIX,
    MEDIA_PREFIX,
    SCREENSHOT,
    STATE_PREFIX,
    TOGGLE_RECORD,
    TOGGLE_STREAM,
    PAUSE_RECORD,
    CHAPTER_MARK,
    Hotkeys,
)
from sprigcast.app.build_stage import (
    KIND_NAMES,
    ROLE_CHILDREN,
    ROLE_KIND,
    ROLE_NAME,
    ROLE_OPENS,
    ROLE_SPRIG,
    ROLE_LOCKED,
    ROLE_SWATCH,
    ROLE_TAG,
    BuildBar,
    BuildStage,
    InsideList,
)
from sprigcast.app.library import (
    end_item,
    PART_ROOT,
    ROLE_COLOUR,
    ROLE_FOLDER,
    ROLE_ID,
    ROLE_ON_AIR,
    ROLE_ROW,
    ROLE_SOURCE_KIND,
    Library,
    LibraryTree,
    heading_item,
)
from sprigcast.app.card import colour_row
from sprigcast.app.library import ROLE_NAME as LIB_NAME
from sprigcast.app.library import ROLE_TAG as LIB_TAG
from sprigcast.app.library import (
    ROLE_BLOOM,
    ROLE_GROUP,
    ROLE_COUNT,
    ROLE_ICON,
    ROLE_LOCK,
    ROLE_OPEN,
    ROLE_PLACED,
    ROLE_SHOWN,
    ROLE_TICK,
    ROLE_UNFOLDED,
    ROLE_UNGROUP,
    ROLE_UNUSED,
)
from sprigcast.app.live_panel import LivePanel
from sprigcast.app.live_stage import Destination, LiveSide, LiveStage
from sprigcast.app.palette import Command, CommandPalette
from sprigcast.app.preview import Preview
from sprigcast.app.resources import ResourceMeter, describe, memory_tip, ram_warning
from sprigcast.app.settings_dialog import SettingsDialog
from sprigcast.app.settings_window import (
    CONFIRM_RECORDING,
    CONFIRM_STREAM,
    SettingsWindow,
    confirm_enabled,
)
from sprigcast.app.states_dialog import StatesDialog
from sprigcast.app.panels import Panel, Panels
from sprigcast.app.stats_panel import StatsPanel, StatsStrip
from sprigcast.app.terms import COLLECTION, PART, PARTS, SHOW, SHOWS, a, cap
from sprigcast import plugin_hooks
from sprigcast.audio.mixer import planned_tracks
from sprigcast.audio.split import sound_home
from sprigcast.core.events import (
    AudioLevels,
    EngineError,
    ReplaceCollection,
    SourceInfo,
    Stats,
    SwitchBlooms,
)
from sprigcast.core import awake, hurry, previews
from sprigcast.core import screens as screen_power
# Loaded with the window, not at the first internet check a moment after it shows: on the first start after an
# update that load held the window for 4 s (PC, 2026-11-28).
from sprigcast.core import workers as _workers_now  # noqa: F401
from sprigcast.output import preflight as _preflight_now  # noqa: F401
from sprigcast.core.capture_sound import CAPTURE_KINDS
from sprigcast.core.edit import cover
from sprigcast.core.scene import (
    FOLDER_COLOURS,
    Output,
    PART_KIND,
    start_how,
    PORTRAIT_TOP,
    Scene,
    SceneCollection,
    SceneItem,
    SourceConfig,
)
from sprigcast.core.source import Source, known_kinds, source_class
from sprigcast.output.keys import get_key, set_key
from sprigcast.output.recorder import FLOW_STALL_S, codec_label, codec_short, pick_codec, rate_limits, resolve_codec
from sprigcast.output.shared import EncoderPool, SharedRecording, SharedReplay
from sprigcast.output.stream import SERVICES, StreamSession, StreamTarget
from sprigcast.render.engine import Engine
from sprigcast.core.device_makers import label as camera_label
from sprigcast.sources.browser import DESKTOP_SOUND
from sprigcast.sources.audio import device_label as sound_label
from sprigcast.sources.audio import list_audio_devices
from sprigcast.sources.camera import is_capture_card, list_cameras
from sprigcast.sources.media import file_filter as media_file_filter, is_sound_file
from sprigcast.sources.win32_enum import list_monitors, list_windows
from sprigcast.core.lang import machine_words, tr, tt

REACH_EVERY_MS = 300_000  # offline on Live: how often each place's server is tried (output/preflight.py)
LEARNED_AFTER = 5  # sessions before Build's hints stop showing
CARD_ENCODER_FULL, CARD_ENCODER_FULL_S = 85.0, 15.0  # graphics-card encoder this busy this long: warn once
BLOOM_FLAGS = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDragEnabled
FOLDER_FLAGS = (Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled
                | Qt.ItemFlag.ItemIsDragEnabled)




def _dot(colour: str, size: int = 12) -> QIcon:
    """A small filled circle, the colour tag of a folder and its blooms."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(colour))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pix)
from sprigcast.app.sound_card import GROUP_COLOURS, GROUPS, Sound, is_voice, type_of, use_types
from sprigcast.app.names import (ask_name, plain_problem, plugin_note, short_name, short_status, sound_name,
                                 sound_name_is_ours, status_summary, status_words, window_name)

log = logging.getLogger(__name__)
HYBRID_PREVIEW = (1280, 720)  # a hybrid laptop's previews: at most this many pixels each, 15 a second


SHARP_PREVIEW_PIXELS = 1280 * 720  # a preview on a Retina or 200% screen off Windows: at most this many pixels


def sharp_screen_cap(width: float, height: float, dpr: float, platform: str | None = None) -> float:
    """How much of a sharp screen's extra pixels a preview gets copied at (1.0: all of them). Off Windows Python's
    engine draws and copies each preview back itself: on the 2018 MacBook Pro's Retina screen that was the whole
    1920x1080 canvas 30 times a second, 9-32 ms a copy, with the graphics card at 100% and nothing live (V1 build
    7, 2026-12-05). 1280x720 worth of pixels still looks sharp at a preview's size."""
    if (platform or sys.platform) == "win32" or dpr <= 1.0:
        return 1.0
    pixels = max(1.0, width * dpr) * max(1.0, height * dpr)
    cap = max(1.0 / dpr, min(1.0, (SHARP_PREVIEW_PIXELS / pixels) ** 0.5))
    if cap < 1.0 and abs(dpr - round(dpr)) < 0.01 and not os.environ.get("SPRIGCAST_PREVIEW_SMOOTH_UP"):
        # A whole-number screen scale (2x Retina): one picture pixel a point, which the window doubles as it is, or
        # all of the screen's pixels, which it copies as it is. A copy in between had Qt smooth every pixel of it up
        # on every frame: ~25 points of a core on the 2018 MacBook Pro with a News Ticker moving (Maple, build 22).
        cap = 1.0 if cap >= 0.75 else 1.0 / dpr
    return cap


def _hybrid() -> bool:
    """A hybrid laptop (sprigcore.hybrid_split): SprigCast draws on the NVIDIA or AMD card, the screen is on the small
    chip, and every preview picture is copied back off the card to be shown there (CRGPlays, GTX 1070 + HD 630, 2026-11-27: 100% with the
    previews on, and it dropped with them off)."""
    from sprigcast import sprigcore

    return sprigcore.HYBRID is not None


PREVIEW_EASE_PCT, PREVIEW_EASE_AFTER_S = 90.0, 10.0  # a card this busy this long: previews at 15 a second
PREVIEW_CALM_PCT, PREVIEW_CALM_AFTER_S = 70.0, 30.0  # and back to 30 once it stays under this
PREVIEW_SLOW_PCT, PREVIEW_SLOW_AFTER_S, PREVIEW_SLOW_FPS = 97.0, 20.0, 5  # still pinned at 15: a few a second
# The engine leaves frames undrawn so a card that is behind can catch up, which also keeps the card's load number
# under "pinned": the previews then never eased, while 14 of every 30 frames went undrawn for a whole hour's
# stream (a Radeon R2, a tester, 2026-11-28). This share of frames undrawn counts as busy, like a pinned card.
PREVIEW_EASE_UNDRAWN, PREVIEW_CALM_UNDRAWN = 0.10, 0.02
# Eased for that: back to 30 only after a longer calm, or it goes back and forth. From a few a second it first steps
# back to 15 after PREVIEW_CALM_AFTER_S. The PC on 2026-11-30 waited 300 s at 5 a second for one step straight to
# 30, and the previews looked stuck until a restart.
PREVIEW_CALM_AFTER_BEHIND_S = 120.0


# Kinds that have their own button or dock; everything else with a `label` goes under + → Plugins.
BUILT_IN_KINDS = {"display_capture", "window_capture", "camera", "color", "image", "text", "audio_input", "audio_output", "game_capture",
                  "app_audio", "scene", "browser", "chat", "media"}


def _name_from(settings: dict, fallback: str, kind: str = "text") -> str:
    """A text source is named after its first line (or the file it reads), so the sources list is readable. Only a
    Text leaf: a plugin with words of its own keeps its name (user 2026-12-05: a Break & End Guard was "Back in")."""
    if kind != "text":
        return fallback
    if "text" in settings and settings.get("read_file", True) and str(settings.get("file", "") or "").strip():
        return Path(str(settings["file"]).strip()).stem or fallback
    first = str(settings.get("text", "")).strip().splitlines()
    if not first:
        return fallback
    return first[0] if len(first[0]) <= 30 else first[0][:29] + "…"


def plugin_leaf_name(kind: str, fallback: str = "") -> str:
    """A new plugin leaf's name: its plugin's own, in Title Case ("Break & End Guard", "Ad Break Countdown")."""
    from sprigcast.core.lang import title_case

    try:
        label = str(getattr(source_class(kind), "label", "") or "")
    except Exception:  # noqa: BLE001 - a kind whose plugin isn't installed now
        label = ""
    return title_case(label or fallback or kind.replace("_", " ").capitalize())


SAMPLE_BUDGET_MS = 12  # plugin samples painted per engine poll at most this long (the rest next poll)
MEDIA_KEY_PREFIX = "media:"  # app/hotkeys.MEDIA_PREFIX: "media:<source id>:<toggle|restart|stop>"
SIDE_SOUND_W = 250  # Sound's width beside a tall canvas in a short window (_sound_side)
STACKED_INSPECTOR = 0  # (Petal's lighter inspector, user 12-25) Place, Crop and Look always one under another
SHORT_CANVAS = 860  # a window this short gets Build's short look (shorter Sound strips, tighter gaps): the canvas was under ~390 px
SHORT_WINDOW = 800  # a window this short gets the header's tight gaps whatever its width (U1 size check)


def lost_device(status: str) -> bool:
    """A sound's status that says its device is gone: the engine's "no device named ..." / "... went away (...),
    retrying", or a capture's "disconnected"."""
    said = str(status or "").lower()
    return said.startswith("no device named") or " went away (" in said or "disconnected" in said


RESIZE_SAY_S = 10.0  # one line a leaf in this long at most: a ticker or a clock card can change often


def resized_by_itself(before: dict, now: dict) -> list[tuple[str, tuple[int, int], tuple[int, int]]]:
    """The leaves whose own size changed between two SourceInfos (a new window size, a camera's new mode, a card
    that grew): (id, was, is). A leaf just added or gone isn't a change."""
    return [(sid, tuple(before[sid]), tuple(size)) for sid, size in now.items()
            if sid in before and tuple(before[sid]) != tuple(size)]


def measured_sizes(event) -> dict[str, tuple[int, int]]:
    """The sizes in a SourceInfo that are a leaf's own: one that hasn't drawn a picture yet (unmeasured) reports a
    stand-in, a plugin card's start width, and cards were moved for it (Maple, build 19)."""
    unmeasured = getattr(event, "unmeasured", frozenset())
    if not unmeasured:
        return event.sizes
    return {sid: size for sid, size in event.sizes.items() if sid not in unmeasured}


def sample_sizes(samples: dict[str, tuple], unmeasured) -> dict[str, tuple[int, int]]:
    """The box of each plugin that hasn't drawn its card yet, from its sample picture (in box units): its start
    size is only a stand-in. Leaves that have drawn keep the engine's size; a sample that isn't a picture is skipped."""
    from sprigcast.core import painted

    out: dict[str, tuple[int, int]] = {}
    for sid in unmeasured:
        picture = samples.get(sid, (None, ""))[0]
        if picture is None or not hasattr(picture, "isNull") or picture.isNull():
            continue
        box = painted.box_of(picture) or (picture.width(), picture.height())
        if box[0] > 0 and box[1] > 0:
            out[sid] = (int(box[0]), int(box[1]))
    return out


def _has_sample(collection, source_id: str) -> bool:
    """Whether a leaf's kind paints a sample of its own (a plugin's), not the plain stand-in."""
    source = next((s for s in collection.sources if s.id == source_id), None)
    cls = source_class(source.kind) if source is not None else None
    if cls is None:
        return False
    own = getattr(getattr(cls, "sample", None), "__func__", None) is not Source.sample.__func__
    return getattr(cls, "canvas_sample", None) is not None or own


def player_template(name: str, size: tuple[int, int], words: str):
    """(user 2026-12-17 "show a sample of the clips and video request actual box maybe the green template") a
    player's box in Build while nothing plays: soft green, a play mark, its name. Build only; never on stream."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QFont, QPainterPath

    w, h = max(160, int(size[0] or 1280)), max(90, int(size[1] or 720))
    k = 640 / max(w, h)  # painted at most 640 across: Build shows it small, and it's kept per settings
    w, h = max(64, round(w * k)), max(36, round(h * k))
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(79, 216, 143, 56))
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    side = min(w, h)
    r = side * 0.11
    cx, cy = w / 2, h / 2 - r * 0.6
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(theme.ACCENT))
    p.drawEllipse(QPointF(cx, cy), r, r)
    t = r * 0.45
    mark = QPainterPath()
    mark.moveTo(cx - t * 0.7, cy - t)
    mark.lineTo(cx - t * 0.7, cy + t)
    mark.lineTo(cx + t, cy)
    mark.closeSubpath()
    p.setBrush(QColor("#14241c"))
    p.drawPath(mark)
    font = QFont(QGuiApplication.font())  # the app's own font (Nunito)
    font.setPixelSize(max(11, round(side * 0.075)))
    font.setWeight(QFont.Weight.Bold)
    p.setFont(font)
    p.setPen(QColor(theme.TEXT_BRIGHT))
    line = QRectF(0, cy + r * 1.25, w, font.pixelSize() * 1.4)
    p.drawText(line, Qt.AlignmentFlag.AlignCenter, name)
    font.setPixelSize(max(9, round(side * 0.048)))
    font.setWeight(QFont.Weight.DemiBold)
    p.setFont(font)
    p.setPen(QColor(theme.MUTED))
    p.drawText(QRectF(0, line.bottom(), w, font.pixelSize() * 1.5), Qt.AlignmentFlag.AlignCenter, words)
    p.end()
    return image


def _idle_players(collection, idle: set[str]) -> set[str]:
    """Video Requests players whose Now Playing card shows nothing (so neither does the player)."""
    return {str(s.settings.get("player")) for s in collection.sources
            if s.kind == "video_requests" and s.id in idle and s.settings.get("player")}


def _player_size(settings: dict) -> tuple[int, int]:
    try:
        return int(settings.get("width") or 1280), int(settings.get("height") or 720)
    except (TypeError, ValueError):
        return 1280, 720


def hear_plugins(collection) -> None:
    """A plugin whose sound you should hear too (Alerts: `heard`) goes to your headphones as well as the stream until
    its Monitor is picked. Unset meant Off: the streamer heard nothing (user 2026-12-22)."""
    for source in getattr(collection, "sources", ()):  # (nothing to send: passed on as it came)
        if "monitor" not in source.settings and getattr(source_class(source.kind), "heard", False):
            source.settings = {**source.settings, "monitor": True}


def sample_image(kind: str, settings: dict, simulation: str | None = None):
    """A plugin's sample (Source.sample) as a QImage, or None when it has none or painting it failed. simulation: one
    of its previews (Source.simulations) instead."""
    try:
        cls = source_class(kind)
        full = dict(getattr(cls, "defaults", {}) or {}) | dict(settings) if cls is not None else {}
        # canvas_sample: the leaf's whole picture, true to size (a pop-up's sample can be a close-up)
        make = getattr(cls, "canvas_sample", None) or getattr(cls, "sample", None) if cls is not None else None
        with hurry.unwaiting():
            if simulation and cls is not None:
                frame = cls.sample(full, simulation=simulation)
            else:
                frame = make(full) if make is not None else None
    except Exception:  # noqa: BLE001 - a sample never gets in the way
        log.exception("sample of %s could not be painted", kind)
        return None
    from PySide6.QtGui import QImage

    if isinstance(frame, QImage):
        return None if frame.isNull() else frame
    if frame is None or getattr(frame, "ndim", 0) != 3 or not frame.shape[0] or not frame.shape[1]:
        return None

    h, w = frame.shape[:2]
    order = getattr(cls, "channel_order", "RGBA")
    fmt = QImage.Format.Format_ARGB32_Premultiplied if order == "BGRA" else QImage.Format.Format_RGBA8888_Premultiplied
    return QImage(frame.tobytes(), w, h, w * 4, fmt).copy()


def name_plugin_leaves(collection) -> int:
    """Plugin leaves an older SprigCast named after their words (a Break & End Guard called "Back in", a Hydration
    "Time for a sip") take their plugin's name. A name the streamer typed is kept. Returns how many changed."""
    changed = 0
    for source in collection.sources:
        if source.kind == "text" or "text" not in source.settings:
            continue
        words = _name_from(source.settings, "", "text")
        cls = source_class(source.kind)
        if words and source.name == words and getattr(cls, "label", ""):  # (a plugin not installed now: left alone)
            name = plugin_leaf_name(source.kind)
            if name and name != source.name:
                source.name = name
                changed += 1
    return changed


def _toolbar(*entries) -> QWidget:
    """A row of small buttons under a list, like OBS. Each entry is (text, tooltip, slot or QMenu); None is a gap."""
    bar = QWidget()
    row = QHBoxLayout(bar)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(2)
    for entry in entries:
        if entry is None:
            row.addStretch(1)
            continue
        text, tip, target = entry
        b = QToolButton()
        b.setText(tr(text))
        b.setToolTip(tr(tip))
        b.setAutoRaise(True)
        b.setMinimumSize(30, 28)
        if len(text) <= 2:  # symbol buttons (+ − ⚙ ▲ ▼) read better a bit larger
            font = b.font()
            font.setPointSizeF(font.pointSizeF() * 1.35)
            b.setFont(font)
        if isinstance(target, QMenu):
            b.setMenu(target)
            b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        else:
            b.clicked.connect(lambda _=False, f=target: f())
        row.addWidget(b)
    if entries and entries[-1] is not None and None not in entries:
        row.addStretch(1)
    return bar


def _button(text: str, slot) -> QPushButton:
    b = FitButton(tr(text))
    b.clicked.connect(slot)
    return b


class _Repotted(QObject):
    """Carries the repot result from its thread back to the window."""

    done = Signal(list)


class _ReportSaved(QObject):
    """Carries Export report's outcome (None, or the OSError) from its worker back to the window."""

    done = Signal(object)



class _ResizeSplitter(QSplitter):
    """A splitter that calls on_resize() when its size changes (and on nothing else)."""

    on_resize = None

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        if self.on_resize is not None:
            self.on_resize()


class GearWatch(QObject):
    """The Settings gear opens Settings when it's pressed, not when the click is let go: on the PC about every
    other click did nothing (2026-11-20: the press landed, the button never saw its release, so no click). The
    press is taken here, so the button itself never half-presses. Keyboard (Space) still clicks it."""

    def __init__(self, button, opener=None):
        super().__init__(button)
        self.opener = opener
        button.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt naming)
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            log.info("settings: gear pressed (%s)", "enabled" if obj.isEnabled() else "disabled")
            if self.opener is not None and obj.isEnabled() and event.button() == Qt.MouseButton.LeftButton:
                QTimer.singleShot(0, self.opener)  # after the press is done with: Settings runs its own loop
                return True
        elif kind in (QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick) and self.opener is not None \
                and event.button() == Qt.MouseButton.LeftButton:
            return True  # the press opened it already
        return False


# + Add's entries (user, 2026-11-20: professional names; one click adds the leaf, double-click picks what it shows).
BLANK_KINDS = {
    "Application Audio": "app_audio", "Audio File": "media:sound",
    "Audio Input": "audio_input",
    "Audio Output": "audio_output", "Camera": "camera:camera", "Capture Card": "camera:card",
    "Chat": "chat", "Color": "color",
    "Display Capture": "display_capture", "Game Capture": "game_capture", "Image": "image",
    "Phone Camera": "browser:phone", "Phone Screen (USB)": "android_screen",
    "Phone Screen (Wi-Fi)": "browser:phone_screen", "Text": "text",
    "Video File": "media:video", "Web Pages": "browser",  # (user 2026-12-09) was "Browser"
    "Window Capture": "window_capture",
}
# (0.6) Video Capture became Camera and Capture Card: a blank leaf saved by an older build still gets its name
BLANK_NAMES = {**BLANK_KINDS, "Video Capture": "camera", "Phone Screen": "android_screen", "Browser": "browser",
               "Web Page": "browser"}
def kind_here(kind: str) -> bool:
    """Whether + Add offers this kind on this system (user 2026-11-29: only what works here is shown)."""
    if kind in ("display_capture", "window_capture"):
        return systems.has("screen_capture")
    if kind == "game_capture":
        return systems.has("game_capture")
    return True


def fit_window(rect: tuple[int, int, int, int], free: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """A window's inside (x, y, width, height) made to fit a screen's free area with its frame and title bar:
    no bigger than the area, and wholly on it. Windows refuses a window whose frame is larger than that."""
    side, top, bottom = 8, 32, 8  # the frame Windows draws around the inside
    x, y, width, height = rect
    fx, fy, fw, fh = free
    width = max(200, min(width, fw - side * 2))
    height = max(150, min(height, fh - top - bottom))
    x = min(max(x, fx + side), fx + fw - side - width)
    y = min(max(y, fy + top), fy + fh - bottom - height)
    return x, y, width, height


SMALL_SCREEN = 1600  # (user 2026-12-22) under this wide, words give way to icons and tooltips (_small_saves)
MODE_GAP, MODE_WORD_GAP = 4, 4  # Live | Build: the room after the icon, and Qt's own before the word
TINY_SCREEN = 1100  # and under this, Live | Build show their icons alone


def canvas_tab_text(canvas, short: bool = False, bare: bool = False, ratio: bool = False) -> str:
    """A shape tab's words in Build's header: its name ("Horizontal"). The size shows on the canvas's own chip
    (user OK 2026-12-22, Build screen), so the tab doesn't repeat it. When nothing else fits, its shape alone:
    "16:9" or "9:16" (the name when the size is no common shape). short and bare are kept for old callers."""
    if ratio:
        mark = aspect_mark(canvas.width, canvas.height)
        if mark:
            return mark
    return canvas.id.capitalize()


_ASPECTS = ((16, 9), (9, 16), (4, 3), (3, 4), (1, 1), (21, 9), (4, 5), (3, 2), (2, 3))


def aspect_mark(width: int, height: int) -> str:
    """"16:9" for 1920×1080, "9:16" for 1080×1920; "" for a size close to no common shape."""
    if width <= 0 or height <= 0:
        return ""
    for a, b in _ASPECTS:
        if abs(width / height - a / b) <= 0.02 * a / b:
            return f"{a}:{b}"
    return ""


def shape_tabs_style(padding: int = 16) -> str:
    """The look of Build's shape tabs; the padding beside the words is the first thing a tight header gives up."""
    return ("#shapeTabs { background: transparent; }"
            # (user 2026-12-24 "make sure they stay flush") no margin round a tab: the pill's own even inset
            # holds the pick, the same gap above, below and at both ends
            f"#shapeTabs::tab {{ padding: 0px {padding}px; margin: 0px; height: 26px;"
            f" border: 1px solid transparent; border-radius: 14px; background: transparent; color: {theme.SEG_TEXT};"
            " font-weight: 700; }"
            f"#shapeTabs::tab:hover {{ color: {theme.TEXT}; }}"
            # (user 2026-12-04) the same silver pick as Live | Build
            f"#shapeTabs::tab:selected {{ background: {theme.pick_fill()}; color: {theme.PICK_TEXT};"
            f" border: 1px solid {theme.shade(theme.PICK_FILL, -0.3)}; font-weight: 800; }}")


def first_place(size: tuple[int, int], free: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Where a window of this size goes on its first start: in the middle of the screen's free area, made
    smaller when the area is (fit_window)."""
    width, height = size
    fx, fy, fw, fh = free
    return fit_window((fx + (fw - width) // 2, fy + (fh - height) // 2, width, height), free)


ADD_ICON_KINDS = {"camera:camera": "camera", "camera:card": "capture_card", "media:video": "media", "media:sound": "sound_file", "browser:phone": "phone", "browser:phone_screen": "phone"}  # + Add's chips for the two file entries
BLANK_TIPS = {
    "Application Audio": "The sound of the apps you pick: games, music, voice chat…",
    "Audio File": "Music or a sound clip from your PC: a sprig that plays while its bloom is on air, with its strip in Sound",
    "Audio Input": "A mic: plays in every bloom unless you pick some",
    "Audio Output": "Everything a speaker or headset plays",
    "Web Pages": "A web page: alerts, widgets, overlays",
    "Display Capture": "A whole screen",
    "Game Capture": "A game: the full-screen one in front, or a game's window. Its sound comes with it",
    "Mirror": "Show a sprig from another bloom here too. It's the same sprig: change one, both change",
    "Phone Camera": "Your phone's camera over Wi-Fi: scan a code, nothing to install",
    # One entry for every phone (user 2026-11-29): Android everywhere, iPhones and iPads too on a Mac
    "Phone Screen (Wi-Fi)": "Your phone's screen over Wi-Fi, sent from the SprigCast phone app's Screen tab",
    "Phone Screen (USB)": ("An Android phone's or iPhone's screen over its USB cable, for mobile games"
                     if sys.platform == "darwin" else "An Android phone's screen over its USB cable, for mobile games"),
    "Camera": "A webcam, or a camera another app makes",
    "Capture Card": "A console or second PC through a capture card (Elgato, AVerMedia...)",
    "Video File": "A video, with its own sound",
    "Window Capture": "One app's window",
}


MAC_PICKER_AGE_S = 120.0  # a Mac's sound picker reuses a listing this fresh (made when the sound was shown)


def close_reason(user: bool, app=None) -> str:
    """Why the window is closing, for the log: a restart, an installer or Windows signing out, or the window's
    own close (×, Alt+F4, the tray's Quit). StreamBridge 2026-11-20 couldn't tell a deliberate close from a crash."""
    if app is not None and app.property("sprigcast_restart"):
        return "SprigCast restarts (Settings' Restart now)"
    if app is not None and app.property("sprigcast_update"):
        return "SprigCast closes to install its update (Update now)"
    if app is not None and app.property("sprigcast_signal"):
        return f"the system asked it to close ({app.property('sprigcast_signal')}: signing out, shutting down or kill)"
    if app is not None and app.property("sprigcast_session_end"):
        if sys.platform == "darwin":  # every Mac quit comes this way, Quit in the menu or the Dock too (row 139)
            return "macOS asked it to close (Quit in the menu or the Dock, an update, or logging out / shutting down)"
        if sys.platform.startswith("linux"):
            return "the desktop asked it to close (logging out or shutting down)"
        return "Windows asked it to close (an installer or update, or signing out / shutting down)"
    if user:
        return "the window was closed (×, Alt+F4 or Quit)"
    return "SprigCast closed itself (Quit, Clear all my data, or an app's request)"


def _split_desktop(collection) -> None:
    """Desktop sound leaves out what app sounds catch (audio/split.sync_desktop), kept right before each send so a
    change made anywhere (App Split, the Sound card, an undo) splits the sound the same way."""
    try:
        from sprigcast.audio import split

        changed = split.sync_desktop(collection)
    except Exception:  # noqa: BLE001 (never stops a send)
        log.exception("audio split: desktop sound couldn't be kept in step")
        return
    if changed:
        log.info("audio split: desktop sound now leaves out %s",
                 ", ".join(split.split_off(collection)["split_apps"]) or "nothing")


def _show_sprigcast_to_captures(window) -> None:
    """A screen or window capture's Show SprigCast reaches SprigCast's open windows as soon as it's set (and when
    it's taken off or its capture removed, the Privacy setting is back). Checked on every send to the engine."""
    from sprigcast.app import privacy

    if privacy.set_shown_by_capture(privacy.shows_sprigcast(window.collection)) and privacy.supported() \
            and privacy.hidden():
        privacy.apply_to(window)
        window._privacy_to_open_windows()



def kind_needs_sign_in(kind: str) -> str:
    """"Sign in to Twitch" when a plugin kind needs a platform you're not signed in to, else "" (main's
    plugin_store.kind_needs_sign_in; "" on a build from before it)."""
    try:
        from sprigcast.plugin_store import kind_needs_sign_in as needs
    except ImportError:
        return ""
    try:
        return needs(kind)
    except Exception:  # noqa: BLE001 - a plugin that can't say is never blocked
        return ""


def keep_scroll(view, value: int) -> None:
    """A list rebuilt from scratch stays where it was scrolled to, instead of jumping back to the top: dragging a
    bloom, sprig or leaf far down the list sent the view to the top on every drop (user 2026-11-25). Set now and
    once more after Qt lays the new rows out (until then the scroll range may still be too short)."""
    bar = view.verticalScrollBar()
    bar.setValue(value)
    if bar.value() != value:
        QTimer.singleShot(0, view, lambda: bar.setValue(value))

def recording_start_words(session, settings) -> str:
    """What a recording starts with, for the log: the encoder really used and the preset that belongs to it. The
    line said "preset p2" (a graphics-card preset) for a recording made on the CPU (sim PC, 2026-11-28)."""
    recorders = getattr(session, "recorders", None) or []
    codec = getattr(recorders[0][1], "codec", "") if recorders else ""
    enc = settings.encoder
    preset = enc.x264_preset if codec == "libx264" else enc.preset
    # The files' real sizes: "size canvas" hid that a 1920x1080 canvas set to send 720p records 1280x720 (2026-11-28).
    sizes = []
    for _, rec in recorders:
        out = (getattr(rec, "out_width", 0), getattr(rec, "out_height", 0))
        if all(out):
            full = (getattr(rec, "width", 0), getattr(rec, "height", 0))
            sizes.append(f"{out[0]}x{out[1]}" + (f" (canvas {full[0]}x{full[1]})" if all(full) and full != out else ""))
    size = " and ".join(sizes) or (f"{settings.short_side}p" if settings.short_side else "each canvas's output size")
    # The sound asked of the files' encoders (Dew, 0.7 build 3: Music Mode's 320 kbps of #2277 couldn't be checked)
    sound = []
    for _, rec in recorders:
        kbps = getattr(getattr(rec, "encoder", None), "audio_kbps", None)
        # the tracks the file keeps: a shared encoder's `tracks` also has the Clips mix (Dew, 0.7 build 11: "x 3
        # tracks" for a file with 2)
        tracks = len(getattr(rec, "file_tracks", None) or getattr(rec, "tracks", ()) or ()) or 1
        if kbps:
            sound.append(f"{kbps} kbps" + (f" x {tracks} tracks" if tracks > 1 else ""))
    sound_words = f", sound {' and '.join(dict.fromkeys(sound))}" if sound else ""
    # "Same as the stream": the stream's encoder writes the file, at the stream's bitrate (Dew, 0.7 build 12: "up to
    # 12000 kbps" for files at 7,500 and 5,000)
    lent = getattr(session, "borrowed", None) or {}
    # A variable bitrate is an average with a higher peak: "up to 12000 kbps" was said of 25 s of busy motion that
    # came out at 17,491 (Dew, 0.7 build 14). Constant Quality has no bitrate at all.
    peak = rate_limits(codec, enc, settings.bitrate_kbps)[0]
    own = (f"constant quality {enc.cq_level}" if enc.rate_control == "cqp"
           else f"{settings.bitrate_kbps} kbps" if enc.rate_control == "cbr"
           else f"about {settings.bitrate_kbps} kbps" + (f" (peaks to {peak})" if peak else ""))
    rates = dict.fromkeys(
        f"the stream's {lent[cid].bitrate_kbps} kbps" if hasattr(lent.get(cid), "bitrate_kbps")
        else own for cid, _ in recorders) or [own]
    # ...and with the stream's own settings: "vbr, preset p5" was said of a cbr one (Dew, 0.7 build 13)
    how = ("the stream's settings" if recorders and all(cid in lent for cid, _ in recorders)
           else f"{enc.rate_control}, preset {preset}")
    return (f"{' and '.join(rates)}, {settings.container}, size {size}, encoder "
            f"{codec_short(codec) if codec else 'unknown'} ({how}){sound_words}")


PREVIEW_WAIT_S = 3.0  # right-click > Preview: how long a plugin just brought on screen gets to wake
PREVIEW_HEARD_S = 60.0  # and how long its sound may play in a bloom that isn't on air (the longest alert)
RECORD_SHORT_SAY = 0.02  # this share of a recording left out by a busy encoder is said while recording
RECORD_DROPPED_SAY = 0.01  # this share of a recording dropped by the encoder is said while recording
RECORD_STEP_DOWN = 0.25  # a recording that lost this share of its frames makes the next one a step lighter
OVERLOAD_RESAY_S = 120  # an encoder still behind is said again this often
RECORD_MISSED_SAY = 0.05  # this share of a recording's frames not drawn in time is said while recording


def _with_draft(window, collection):
    """A pop-up's preview: the leaf it is drawing rides along to the engine, never in the garden itself
    (app/source_preview.py)."""
    if collection is not None:  # (nothing to send: passed on as it came, as before)
        collection.with_overlay()  # the Overlay rides along the same way: on top of every bloom, only for the engine
    draft = getattr(window, "_draft_leaf", None)
    if draft is None:
        return collection
    from sprigcast.app.source_preview import with_draft

    return with_draft(collection, draft)


def watched_with_preview_off(watched, previews, projectors) -> frozenset:
    """The pictures the engine still copies back with the previews off: none for the window's own previews, but a
    projector of a canvas keeps its canvas's picture. It was dropped with the preview's (same key, the canvas id),
    so a projector froze as soon as the stream started with Preview while live: Off (user 2026-11-28)."""
    projected = {p.canvas_id for p in projectors if p.view is None}
    return frozenset(k for k in watched if k in projected or (k not in previews and not k.startswith("next:")))


# The menu button while its menu is open (mockup ".btn.icon.menuon"): lit in the gray every pick wears (user
# 2026-12-03: picks gray, not green).
MENU_OPEN_STYLE = (f"QToolButton:checked {{ background: {theme.SELECT_BG}; border-color: {theme.SELECT_EDGE}; }}"
                   if theme.mode_in_use != "light" else  # light: the dark disc stays dark, a gray step up
                   f"QToolButton:checked {{ background: {theme.SELECT_EDGE}; border-color: {theme.shade(theme.SELECT_EDGE, -0.12)}; }}")

def _lighter_hint(collection) -> str:
    """What's left to try when a recording is as light as it goes. Not "30 fps" when the canvas is already there
    (Ubuntu build 36: the note said try 30 fps on a 30 fps canvas)."""
    if all(int(c.fps or 30) <= 30 for c in collection.canvases):
        return "Try a smaller canvas in Settings › Canvas, or close other apps while recording"
    return "Try a smaller canvas or 30 fps in Settings › Canvas"


MUSIC_KBPS = 320  # a recording's sound while any sound is in Music Mode (M1)
MIC_QUIET_S = 120.0  # Garden check: a sound quiet this long is quiet (mics: app/ready.py QUIET_S, the same)


def _page_sound_listed(settings: dict) -> bool:
    """A web page leaf has a strip in Sound (sources/browser.sound_to_mixer)."""
    from sprigcast.sources.browser import sound_to_mixer

    return sound_to_mixer(settings)


def _from_plugin(config) -> bool:
    """A leaf a plugin made (its kind registered by a store plugin or your own), not one of SprigCast's own kinds."""
    from sprigcast.core.source import source_class

    cls = source_class(getattr(config, "kind", ""))
    if cls is None:
        return False
    module = getattr(cls, "__module__", "") or ""
    return module.startswith("sprigcast.store") or not module.startswith("sprigcast.")


def _settings_elsewhere(config) -> bool:
    """A leaf with no settings of its own, added by its plugin beside another leaf (menu_hidden, no defaults): the
    clip player's frame. Its settings are that other leaf's."""
    from sprigcast.core.source import source_class

    cls = source_class(getattr(config, "kind", ""))
    return bool(cls is not None and getattr(cls, "menu_hidden", False) and not getattr(cls, "defaults", None))


class _ShownThen(QObject):
    """Runs `then` as the widget it watches is shown."""

    def __init__(self, parent, then):
        super().__init__(parent)
        self._then = then

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Show:
            self._then()
        return False


class StartWatch(QObject):
    """(user, build 14: "the blinking screen bug again", then "update the logs to track those blinking across the
    app") a line in the log for what blinks:
    - any widget shown with no parent, whenever it happens: it is a window of its own for that moment, and Windows
      flashes it ("a stray window"), with what showed it and, once it is put in place or hidden, for how long;
    - SprigCast's own window hidden, shown or minimized and back;
    - for the first 20 s, every window that shows.
    One line a kind per 10 s at most.

    Never an event filter on the whole app: Qt then asks Python about every event of every widget, and each ask waits
    its turn for Python's lock while helper threads run. A sound's settings took 11.6 s to open on Mikedog151's PC
    while live (report SC-5RJ2HK); in the cloud, with one thread busy, 3.9 s with that filter and 0.6 s without. So the
    calls that show a widget are looked at instead, and only the window's own and a stray's events."""

    _one: "StartWatch | None" = None
    START_S = 20.0

    @classmethod
    def begin(cls, window: QWidget) -> None:
        app = QApplication.instance()
        if app is None:
            return
        if cls._one is None:
            watch = cls._one = cls(app)
            watch.started = time.perf_counter()
            watch.stray: dict[int, tuple[float, str]] = {}
            watch.said: dict[str, float] = {}
            cls._look_at_shows(watch)
        window.installEventFilter(cls._one)

    @staticmethod
    def _look_at_shows(watch: "StartWatch") -> None:
        """QWidget.show() and setVisible() called from Python, where every stray so far came from."""
        show, set_visible = QWidget.show, QWidget.setVisible

        def seen_show(widget) -> None:
            show(widget)
            watch.shown(widget)

        def seen_set_visible(widget, visible) -> None:
            set_visible(widget, visible)
            if visible:
                watch.shown(widget)

        QWidget.show, QWidget.setVisible = seen_show, seen_set_visible

    def _say(self, kind: str, text: str, *args) -> None:
        now = time.perf_counter()
        if now - self.said.get(kind, -60.0) < 10.0:
            return
        self.said[kind] = now
        log.info(text, *args)

    @staticmethod
    def _caller() -> str:
        import traceback

        frames = [f for f in traceback.extract_stack(limit=12)[:-1] if "PySide6" not in f.filename
                  and f.name not in ("seen_show", "seen_set_visible", "shown", "eventFilter", "_seen")]
        return " < ".join(f"{Path(f.filename).stem}.{f.name}:{f.lineno}" for f in reversed(frames[-5:]))

    def shown(self, obj: QWidget) -> None:
        """A widget was just shown by a call from Python."""
        try:
            if not obj.isWindow() or id(obj) in self.stray or isinstance(obj, (QMainWindow, QMenu)):
                return
            now = time.perf_counter()
            name = f"{type(obj).__name__} {obj.objectName()}".strip()
            # (a widget shown with no parent takes the plain Window type then: real windows have a title)
            if (obj.isVisible() and obj.parentWidget() is None and not obj.windowTitle()
                    and obj.windowType() in (Qt.WindowType.Widget, Qt.WindowType.Window)
                    and not obj.inherits("QDialog")):
                self.stray[id(obj)] = (now, name)
                obj.installEventFilter(self)  # until it is put in place or hidden
                self._say("stray " + name, "blink: a stray window shows: %s %dx%d, from %s", name, obj.width(),
                          obj.height(), self._caller())
            if now - self.started < self.START_S:
                log.info("start: %.2f s, a window shows: %s %s %dx%d", now - self.started, name,
                         obj.windowTitle()[:40], obj.width(), obj.height())
        except Exception:  # noqa: BLE001 (a log line must never break the app)
            pass

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        """SprigCast's own window, and a stray until it is gone."""
        try:
            self._seen(obj, event.type())
        except Exception:  # noqa: BLE001 (a log line must never break the app)
            pass
        return False

    def _seen(self, obj: QWidget, kind) -> None:
        if isinstance(obj, MainWindow):
            if kind == QEvent.Type.Show:
                if getattr(self, "main_seen", False):  # (its first show is the start itself, not a blink: Dew, b15)
                    self._say("main shown", "blink: SprigCast's window shows again, from %s", self._caller())
                self.main_seen = True
            elif kind == QEvent.Type.Hide and not obj.isMinimized():
                self._say("main hidden", "blink: SprigCast's window hides, from %s", self._caller())
            elif kind == QEvent.Type.WindowStateChange:
                self._say("main state", "blink: SprigCast's window is now %s", "minimized" if obj.isMinimized()
                          else "full screen" if obj.isFullScreen() else "maximized" if obj.isMaximized() else "normal")
        elif kind in (QEvent.Type.Hide, QEvent.Type.ParentChange):
            began, name = self.stray.pop(id(obj), (None, ""))
            obj.removeEventFilter(self)
            if began is not None:
                self._say("stray gone " + name, "blink: the stray %s was a window for %d ms", name,
                          round(1000 * (time.perf_counter() - began)))


MODE_SLOW_MS = 120  # a switch between Main and Build slower than this is logged, part by part


class _SwitchWatch(QObject):
    """Logs a slow switch between Live and Build: its parts, then how long the window took to lay out and draw it."""

    def __init__(self, window, name: str, here: float, parts: str, ended: float):
        super().__init__(window)
        self.window, self.name, self.here, self.parts, self.ended = window, name, here, parts, ended
        self.painted: float | None = None
        self.done = False
        window.installEventFilter(self)
        QTimer.singleShot(2000, self, self.finish)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if self.painted is None and event.type() in (QEvent.Type.Paint, QEvent.Type.UpdateRequest):
            self.painted = time.perf_counter()
            QTimer.singleShot(0, self, self.finish)
        return False

    def finish(self) -> None:
        if self.done:
            return
        self.done = True
        try:
            self.window.removeEventFilter(self)
        except RuntimeError:
            return
        now = time.perf_counter()
        until_paint = 1000 * ((self.painted or now) - self.ended)
        after = 1000 * (now - self.ended)
        level = logging.INFO if self.here + after >= MODE_SLOW_MS else logging.DEBUG
        log.log(level, "mode: the switch to %s held %.0f ms (%s), then %.0f ms laying out and drawing (%.0f before "
                "its first paint%s)", self.name, self.here, self.parts, after, until_paint,
                "" if self.painted is not None else ", none within 2 s")
        self.deleteLater()



class _PackedBack(QObject):
    """Brings an Undo step packed on a worker back to the window's thread."""

    done = Signal(object, object, object)

    def __init__(self) -> None:
        super().__init__()
        self.done.connect(self.put)  # a slot of this window-thread object: the worker's emit is queued to it

    def put(self, steps: list, text: str, packed: bytes) -> None:
        for i, step in enumerate(steps):  # by identity: steps may have been trimmed or popped while it was packed
            if step is text:
                steps[i] = packed
                return


class MainWindow(QMainWindow):
    _record_finished = Signal(object, bool)  # a recording's files are closed (from the thread that waited)
    _phone_turn_wake = Signal()  # a phone's stream changed size (render thread): refit its leaf now
    _phone_event = Signal(str, object)  # a phone-link event (phone server threads) for the Control API's apps
    _clip_written = Signal(list, list)  # a clip's files are written (files, problems), from the thread that wrote
    _marker_problem = Signal(str)  # a Twitch stream marker failed (from the worker that asked)
    muted_talk_heard = Signal(str)  # a muted mic heard talking while on air: its name (the Live screen's amber note)

    def __init__(self, collection: SceneCollection, scenes_path: Path, plugins_dir: Path | None = None,
                 shelf=None):
        super().__init__()
        self._laps = [("", time.perf_counter())]  # (Dew, build 14: making the window took 1.8 s, unsplit) its parts
        StartWatch.begin(self)
        name_plugin_leaves(collection)  # (user 2026-12-05) "Back in" -> "Break & End Guard"
        self.collection = collection
        self.scenes_path = scenes_path
        from sprigcast.app.gardens_menu import GardenControl
        from sprigcast.core.gardens import Shelf

        if shelf is None:  # tests and tools: gardens.json beside the scenes file
            shelf = Shelf(scenes_path.parent)
            shelf.sync_path(collection)
        self.gardens = GardenControl(self, shelf)  # Gardens and Paths menus (scene collections, profiles)
        self.plugins_dir = plugins_dir
        self._report_future = None  # Export report, while it is being made on a worker
        self.plugin_report = None  # set by main.run() after loading plugins
        self.selected_scene_id = collection.active_scenes.get(collection.canvases[0].id)
        self.last_bloom_id = self.selected_scene_id  # where a sprig's ← Back goes
        self.selected_sound_id: str | None = None  # a sound picked in Build's library
        self._leaf_clipboard: list = []  # (item, its source) pairs copied from the Leaves list (Ctrl+C)
        self._undo: list[bytes | str] = []  # earlier collections (_packed), oldest first (Edit → Undo, Ctrl+Z)
        self._redo: list[bytes | str] = []
        self._undo_current: str | None = collection.to_text()
        self._undo_at = 0.0
        # Hints and tips show for your first few sessions, then get out of the way.
        sessions = QSettings().value("build/sessions", 0, type=int) + 1
        QSettings().setValue("build/sessions", sessions)
        self.learned = sessions > LEARNED_AFTER
        # A part being edited in place inside a show: canvas id, show id, placement source id, layout id.
        self.in_place: tuple[str, str, str, str] | None = None
        self._updating = False  # True while we fill widgets, so their signals do not echo back
        self.source_sizes: dict[str, tuple[int, int]] = {}
        self._start_sizes: dict[str, list[str]] = {}  # new source id -> its layouts' ids, until sized (_place_new_sources)
        self.source_statuses: dict[str, str] = {}
        self.recording: SharedRecording | None = None
        self._hand_popup_memory_back()
        self.replay: SharedReplay | None = None
        self.streaming: StreamSession | None = None
        self._stream_status_at = 0.0
        # Build mode edits one canvas at a time, picked with the Horizontal / Vertical tabs.
        canvas_ids = [c.id for c in collection.canvases]
        saved = QSettings().value("build/canvas", canvas_ids[0])
        self.build_canvas: str = saved if saved in canvas_ids else canvas_ids[0]
        # The canvas whose sprigs the Sprigs list shows: only the canvas tabs change it. Opening a sprig made for
        # the other shape moves the canvas there (_tabs_follow), and re-listing by that canvas made a sprig of
        # this one vanish from under the mouse and come back on the next click (user's recording, 2026-12-05).
        self.sprig_canvas: str = self.build_canvas
        self.selected_folder_id: str | None = None  # the folder last picked in the Scenes list
        if self.selected_scene_id is not None:
            self.selected_scene_id = collection.active_scenes.get(self.build_canvas, self.selected_scene_id)

        self.update_title()
        self.resize(1440, 860)

        # Previews ------------------------------------------------------------
        self.previews: dict[str, Preview] = {}
        self.projectors: list = []  # full-screen canvases (app/projector.py)
        self.canvas_columns: dict[str, QSplitter] = {}
        splitter = _ResizeSplitter(Qt.Orientation.Horizontal)
        for canvas in collection.canvases:
            preview = Preview(canvas.id, canvas.id.capitalize(), (canvas.width, canvas.height))
            preview.output_size = lambda c=canvas.id: self.collection.canvas(c).output_size()
            preview.zoom_locked = QSettings().value("build/zoom_locked", False, type=bool)
            preview.show_zoom_bar = False  # Build's zoom is in the top bar
            preview.zoom_changed.connect(self._zoom_moved)
            preview.selected.connect(self._on_preview_selected)
            preview.edited.connect(self._on_preview_edited)
            preview.reflows = self._reflows
            preview.reflowed.connect(self._on_reflowed)
            preview.opened.connect(self._on_preview_opened)
            preview.menu_requested.connect(self._on_preview_menu)
            preview.quick_action.connect(self._on_quick_action)
            preview.hint_clicked.connect(self._fill_from_other)
            preview.swap_requested.connect(self._swap_shape)
            preview.sprig_dropped.connect(self._sprig_dropped)
            self.previews[canvas.id] = preview
            column = QSplitter(Qt.Orientation.Vertical)
            column.addWidget(preview)
            self.canvas_columns[canvas.id] = column
            splitter.addWidget(column)
            splitter.setStretchFactor(splitter.count() - 1, 3 if canvas.width >= canvas.height else 1)
        # While a part is open in Build mode, the canvases make way for the part, edited in place.
        self.part_preview = Preview("part:", "Part", (16, 9))
        self.part_preview.zoom_locked = QSettings().value("build/zoom_locked", False, type=bool)
        self.part_preview.show_zoom_bar = False
        self.part_preview.zoom_changed.connect(self._zoom_moved)
        self.part_preview.selected.connect(self._on_preview_selected)
        self.part_preview.edited.connect(self._on_preview_edited)
        self.part_preview.reflows = self._reflows
        self.part_preview.reflowed.connect(self._on_reflowed)
        self.part_preview.sprig_dropped.connect(self._sprig_dropped)
        self.part_preview.menu_requested.connect(self._on_preview_menu)
        self.part_preview.quick_action.connect(self._on_quick_action)
        self.part_preview.hint_clicked.connect(self._fill_from_other)
        # The sprig's canvas gets the whole card: no header, no note (user, 2026-11-20: "the canvas is crowded").
        # The library opens and closes sprigs; Esc goes back to the bloom you came from.
        self.part_preview.show_title = False
        self.part_preview.back_requested.connect(self._close_part)
        part_panel = QWidget()
        part_layout = QVBoxLayout(part_panel)
        part_layout.setContentsMargins(0, 0, 0, 0)
        part_layout.addWidget(self.part_preview, 1)
        self.splitter = splitter
        splitter.on_resize = self._splitter_resized  # Live re-shares the stage when it changes size
        # Build's shape tabs: one shape at a time, each with its own blooms (they sit at the top of the library).
        self.canvas_tabs = QTabBar()
        self.canvas_tabs.setObjectName("shapeTabs")
        self.canvas_tabs.setDrawBase(False)
        self.canvas_tabs.setExpanding(False)
        self.canvas_tabs.setCursor(Qt.CursorShape.PointingHandCursor)
        # Never the tab bar's own scroll arrows: they covered "Vertical" on a 1366x768 laptop at 125% (the header
        # makes room for both tabs: _fit_header).
        self.canvas_tabs.setUsesScrollButtons(False)
        self.canvas_tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.canvas_tabs.setStyleSheet(shape_tabs_style())
        for canvas in collection.canvases:
            self.canvas_tabs.addTab(canvas_tab_text(canvas))
            self.canvas_tabs.setTabToolTip(self.canvas_tabs.count() - 1,
                                           tr("Build the {id} {SHOWS} ({width}×{height}). Sound and {PARTS} are shared by both shapes.", id=canvas.id, SHOWS=SHOWS, width=canvas.width, height=canvas.height, PARTS=PARTS))
        self.canvas_tabs.setCurrentIndex(canvas_ids.index(self.build_canvas))
        self.canvas_tabs.currentChanged.connect(self._on_canvas_tab)
        canvas_page = QWidget()
        self.canvas_page = canvas_page
        page_layout = QVBoxLayout(canvas_page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        tabs_row = QHBoxLayout()
        tabs_row.setContentsMargins(8, 4, 8, 0)
        tabs_row.addStretch(1)
        # Safe zones: where TikTok / Shorts / Reels draw their own buttons over a vertical stream.
        self.safe_zone_button = QToolButton()
        self.safe_zone_button.setToolTip(tr("Show where TikTok, YouTube Shorts and Reels put their buttons and captions, "
                                         "so faces and text stay clear of them. Approximate; not on the stream."))
        self.safe_zone_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.safe_zone_button.setIcon(icons.icon("safe-zone", theme.LABEL, 16))
        self.safe_zone_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        zone_menu = V1Menu("", self)
        zone_group = QActionGroup(self)
        self.zone_actions: dict[str, QAction] = {}
        saved_zone = QSettings().value("preview/safe_zones", safe_zones.ALL)
        if saved_zone not in safe_zones.CHOICES:
            saved_zone = safe_zones.ALL
        for choice in safe_zones.CHOICES:
            action = zone_menu.addAction(tt(choice))
            action.setCheckable(True)
            action.setChecked(choice == saved_zone)
            zone_group.addAction(action)
            self.zone_actions[choice] = action
            action.triggered.connect(lambda _=False, c=choice: self._set_safe_zones(c))
        self.safe_zone_button.setMenu(zone_menu)
        tabs_row.addWidget(self.safe_zone_button)
        self.canvas_tabs_row = QWidget()
        self.canvas_tabs_row.setLayout(tabs_row)
        page_layout.addWidget(self.canvas_tabs_row)
        page_layout.addWidget(splitter, 1)
        self._set_safe_zones(saved_zone)
        self._apply_preview_settings()
        self._set_live_safe_zones(QSettings().value("live/safe_zones", "Off"))
        self.center = QStackedWidget()
        self.center.addWidget(canvas_page)
        self.center.addWidget(part_panel)
        self.center.currentChanged.connect(lambda _i: self._zoom_moved())
        # Build's screen (build_stage.py) holds the canvases; Live's screen is added by _build_live_stage.
        self.new_menu = V1Menu("", self)
        self.new_menu.addAction(tt("New {SHOW}…", SHOW=SHOW)).triggered.connect(lambda: self._add_scene())
        self.new_menu.addAction(tt("New {PART}…", PART=PART)).triggered.connect(lambda: self._add_part())
        self.new_menu.addAction(tt("New {PART} folder…", PART=PART)).triggered.connect(lambda: self._add_folder(holds="part"))
        self.scene_tree = LibraryTree()  # every bloom and sprig, on Build's left (app/library.py)
        self.scene_tree.itemDoubleClicked.connect(self._library_double_click)  # (user 2026-12-03) rename in place
        self.library = Library(self.scene_tree)
        self.library.tab_picked.connect(self._library_tab_picked)
        self.build_bar = BuildBar()
        self.build_stage = BuildStage(self.library, self.build_bar)
        self.build_stage.card_slot.addWidget(self.center)
        self.build_stage.edit_once.copy_here.connect(self.copy_sprig_just_here)
        from sprigcast.app import canvas_window

        self.canvas_window = None  # Build's canvas in a window of its own (the monitor button in the top bar)
        self.canvas_away = canvas_window.placeholder(self._dock_canvas)  # straight back: no toggle in between
        self.build_stage.card_slot.addWidget(self.canvas_away)
        from sprigcast.app.sound_strips import SoundStrips

        # (mockup 41) the gear opens a sound's settings pop-up; a click on its name only picks it
        self.sound_strips = SoundStrips(self._on_sound_changed, self._open_sound_pop, self._sound_strip_menu,
                                        self._edit_sound_type, self._set_sound_name,
                                        lambda sid: self._open_filters(sid, "audio"), self._open_build_sound)
        self.sound_strips.on_media = self.media_control  # sound files' Play / Pause, time left, Start Over
        from sprigcast.app.playlists import Playlists

        self.playlists = Playlists(self)  # a sound file's playlist: the next file when one ends, Next / Previous
        QTimer.singleShot(0, self.playlists, self.playlists.watch)  # the garden it opened with
        self.build_stage.below_card.addWidget(self.sound_strips)
        self.sound_strips.on_fold = self.build_stage._cap_card
        self.modes = QStackedWidget()
        self.modes.addWidget(self.build_stage)
        self.setCentralWidget(self.modes)

        # No floating docks: extra panels sit in one fixed card per screen (app/panels.py).
        self.panels = Panels(self)
        self.panels.menu_extras = lambda: [self.custom_docks_action, self.reset_layout_action]
        self._build_scenes_dock()
        self._lap("build_scenes_dock")
        self._build_sources_dock()
        self._lap("build_sources_dock")
        self._build_chat_panel()
        self._lap("build_chat_panel")
        self._build_transitions_dock()
        self._lap("build_transitions_dock")
        self._build_live_stage()
        self._lap("build_live_stage")
        self.live_side.panel_slot.addWidget(self.panels.cards["live"])
        self.live_side.on_show_chat = self._show_chat
        self.panels.changed.connect(self._live_column)
        self._sync_chat_hold()
        self._live_column()
        self._build_properties_dock()
        self._lap("build_properties_dock")
        self._build_item_actions()
        self._lap("build_item_actions")
        self._fill_bloom_tools()
        self.stats_panel = StatsPanel()
        self._last_stats = None
        self.peak_watch = doctor.PeakWatch()
        self._last_levels: tuple[float, dict] = (0.0, {})  # (when, {sound id: (peak, rms)}): Settings meters
        self.status = QLabel(tr("Starting renderer…"))
        self.meter = ResourceMeter(gpu=not os.environ.get("SPRIGCAST_NO_GPU_METER"))
        self._warned_ram = False
        self.meter_label = QLabel("")
        self._meter_tip = ("What SprigCast uses right now, its helpers included: its share of the whole CPU, its "
                           "memory, and how busy the graphics card is (all apps)")
        self.meter_label.setToolTip(tr(self._meter_tip))
        self.stats_strip = StatsStrip(self.status, self.meter_label, self.stats_panel)
        self.stats_strip.on_open = self._refresh_stats_panel
        self.stats_panel.on_garden_check = lambda: (self.stats_strip.card.hide(), self._open_garden_check())
        # Version 1: no status bar. Its messages show in a small card at the bottom (app/notes.py); the numbers it
        # showed are in the status pill, which (and Ctrl+Shift+S) opens the same "all the numbers" card.
        from sprigcast.app.notes import Notes

        self.notes = Notes(self)
        self.stats_strip.hide()
        self.stats_strip.anchor = lambda: (self.live_side.garden if self.live_side.garden.isVisible()
                                           else getattr(self, "mode_bar", None))
        self._build_menu()
        self._lap("build_menu")
        self.meter_timer = QTimer(self)
        self.meter_timer.timeout.connect(self._refresh_meter)
        self.meter_timer.start(2000)

        # Engine --------------------------------------------------------------
        from sprigcast.app.browser_host import start_host

        self.browser_host = start_host(self)  # draws browser sources; Chromium loads with the first one
        if self.browser_host is not None:
            self.browser_host.state_of = self._page_state
        self.engine = Engine(collection.snapshot().with_overlay())  # (as every later send: _with_draft)
        from sprigcast.app.output_page import apply_naming
        from sprigcast.app.settings_window import sleep_policy

        self.engine.sleep_policy = sleep_policy()
        from sprigcast.core import motion

        motion.load()  # Plug-in motion: Smooth or Light (Settings → General)
        self._apply_preview_settings()
        apply_naming()  # file-name patterns from Settings → Recording
        # Nothing is on screen yet: don't copy full-size frames back until _poll_engine says which
        # previews are showing and how big they are (each early one was an 8 MB frame).
        self.engine.previews = frozenset()
        self.engine.start()
        self.encoders = EncoderPool(self.engine)  # one encoder per canvas, shared by recording and replay
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll_engine)
        self.timer.start(33)  # about 30 preview updates per second

        self.hotkeys = Hotkeys(self)
        self.hotkeys.pressed.connect(self._on_hotkey)
        self.hotkeys.apply(self.collection.hotkeys)
        from sprigcast.app.hotkeys import PushKey

        self.push_key = PushKey(self.engine.push_key)  # push to talk: pynput's thread straight to the mixer
        self._sync_push_key()
        from sprigcast.app.tray import Tray

        self.tray = Tray(self)  # Settings → General → Startup; the icon only while that is on
        self.tray.sync()
        from sprigcast.app import needs_you_alert

        needs_you_alert.attach(self)  # Needs You: a card + chime when a viewer sends something for your yes or no
        self.camera = None  # SprigCast Camera (Settings → Video → Virtual camera), see _sync_camera
        self._camera_timer = QTimer(self, interval=1000)
        self._camera_timer.timeout.connect(self._poll_camera)
        self._rest_check = QTimer(self, interval=2000)  # rest mode (app/priority.py): step down when nothing goes out
        self._rest_check.timeout.connect(self._check_rest)
        self._quiet_since: float | None = None
        QTimer.singleShot(20_000, self._rest_check.start)  # after start-up, which wants the boost
        QTimer.singleShot(1500, self._sync_camera)

        self.mode = "build"
        self._drop_old_thumbs()
        self._build_mode_bar()
        self._lap("build_mode_bar")
        self._refresh_all()
        self._lap("refresh_all")
        from sprigcast.app import safe_mode

        # Before the saved panels are put back. None in safe mode (a web panel may be what crashed).
        custom_docks.apply(self, [] if safe_mode.on() else custom_docks.load())
        self._restore_layout()
        self._sync_canvas_choice()
        self._show_part_editor()
        from sprigcast.app.control_server import start_for

        self.control = start_for(self)  # Streamer.bot, Stream Deck... (Settings → Connections; off by default)
        try:
            from sprigcast import anywhere_alerts, away_mode

            away_mode.register_actions()  # away.start / away.back (phone, Deck, hotkey, Your Phones)
            self.control.start_anywhere()  # Control From Anywhere: nothing runs while every phone's switch is off
            anywhere_alerts.attach(self.control)  # stream health alerts to those phones
            anywhere_alerts.register_actions()
            from sprigcast import anywhere_peek

            anywhere_peek.register_actions()
            from sprigcast import phone_actions

            phone_actions.register_actions()  # needs.list/allow/skip, handoff.start/cancel (phone_actions.py)
            phone_actions.attach(self.control)
        except Exception:  # noqa: BLE001 - the link never stops the window opening
            log.exception("anywhere: couldn't start")
        self._chat_to_apps()  # (the chat panel was built before the server)
        # Seeds (Tools → Brand Kit → Seeds): small scripts in a helper of their own, which only runs while one is switched on.
        # None in safe mode (one may be what went wrong) and without a settings folder (tests).
        self.seeds = None
        if self.plugins_dir is not None and not safe_mode.on():
            from sprigcast.scripting.host import ScriptHost

            self.seeds = ScriptHost(self.plugins_dir.parent / "seeds", self.control, self)
        # A place shown "Ready" on the guess that its key is saved is drawn again once the password store said
        # otherwise (it may be read on another thread: the redraw is posted to the window's).
        from sprigcast.output import keys

        self._key_learned = lambda: QTimer.singleShot(0, self, self._keys_learned)
        keys.on_learned.append(self._key_learned)
        from sprigcast.app.updates import Updater

        # New versions from GitHub Releases (app/updates.py); never shown or installed while live or recording.
        self.updater = Updater(self, busy=lambda: self.streaming is not None or self.recording is not None)
        self.updater.start()
        QTimer.singleShot(2500, self._plugin_updates)  # say which store plugins updated at this start
        from sprigcast.app.art_fetch import ArtFetcher

        self.art_fetcher = ArtFetcher(self, busy=lambda: self.streaming is not None or self.recording is not None)
        QTimer.singleShot(5000, self._game_pictures)
        if sys.platform == "darwin":  # opened from Downloads or the disk image: offer to move to Applications
            from sprigcast.app import mac_move

            QTimer.singleShot(3500, lambda: mac_move.offer(self))
        QTimer.singleShot(3000, self._needed_plugins_note)  # leaves waiting on a plugin this PC hasn't added
        QTimer.singleShot(4000, self._ready_live_cheer)  # "You're live!" built before Go Live (Mike b19: 723 ms there)
        from sprigcast.app import features

        if self.collection.recording.clips_on_start and features.on("clips"):  # once the renderer has frames
            QTimer.singleShot(1500, self, lambda: self.replay is None and self._toggle_replay(True))
        self._clips_used_at = time.monotonic()
        self._clips_idle_paused = False  # clips paused for being unused: back when a stream or recording starts
        self._clips_timer = QTimer(self)
        self._clips_timer.timeout.connect(self._check_clips_idle)
        self._clips_timer.timeout.connect(self._give_back_after_switch)  # Linux: freed memory back after a switch
        self._clips_timer.start(10_000)
        self._clips_follow = QTimer(self)
        self._clips_follow.timeout.connect(self._follow_stream_with_clips)
        self._clips_follow.start(1000)
        self.set_discord_widget(None)  # Discord mode for PNGtubers: the saved voice widget (nothing runs until used)
        self._lap("the rest")
        laps = self._laps
        log.info("start: the window was made in %d ms (%s)", round(1000 * (laps[-1][1] - laps[0][1])),
                 ", ".join(f"{name} {round(1000 * (at - laps[i][1]))}" for i, (name, at) in enumerate(laps[1:])))

    def _lap(self, name: str) -> None:
        self._laps.append((name, time.perf_counter()))

    def set_discord_widget(self, url: str | None) -> bool:
        """(user 2026-12-16 guest PNGtubers, step 2) The StreamKit Voice Widget address PNGtubers read who talks on
        Discord from (streamkit.discord.com/overlay, Voice Widget, your server and voice channel); "" turns it off.
        None: the saved one. False when it isn't a voice widget address (nothing changes)."""
        from sprigcast.core import discord_voice

        saved = QSettings().value("discord/voice_widget", "", type=str) if url is None else url
        if not discord_voice.set_widget(saved):
            return False
        if url is not None:
            QSettings().setValue("discord/voice_widget", str(url).strip())
            log.info("discord voice widget %s", "set" if str(url).strip() else "off")
        return True

    # Building the UI ------------------------------------------------------

    def _build_scenes_dock(self) -> None:
        self.scene_tree.dropped.connect(lambda: QTimer.singleShot(0, self._scenes_dropped))
        self.scene_tree.restacked.connect(lambda *where: QTimer.singleShot(0, self, lambda: self._restack(*where)))
        self.scene_tree.delegate.plus_clicked.connect(self._library_plus)
        self.scene_tree.delegate.icon_clicked.connect(self._tree_icon_clicked)
        self.scene_tree.escaped.connect(lambda: self._grouping is not None and self._stop_grouping())
        self._shut_blooms: set[str] = set()  # the open bloom folded by its arrow
        self._open_groups: set[str] = set()  # groups opened by their arrow (placement ids)
        self._grouping: dict | None = None  # (Petal ONE-PANEL-SPEC) making a group: the bloom, the ticked sprigs
        self._grouping_widgets = None
        self._kids_soon = QTimer(self)
        self._kids_soon.setSingleShot(True)
        self._kids_soon.setInterval(0)
        self._kids_soon.timeout.connect(self._refresh_kids)
        self.library.search.textChanged.connect(lambda _text: self._refresh_scenes())
        self.scene_tree.itemSelectionChanged.connect(self._on_scene_selected)
        self._open_on_release = False
        self.scene_tree.let_go.connect(self._list_let_go)
        self.scene_tree.drag_ended.connect(self._list_drag_ended)
        # No double-click to put on air: Build never changes what's on air (user, 2026-11-19). Live does that.
        self.scene_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.scene_tree.dot_clicked.connect(self._pick_folder_colour)
        self.scene_tree.customContextMenuRequested.connect(self._scene_context_menu)
        # (user 2026-12-09) Delete on a picked bloom or sprig opens the same Remove pop-up as right-click Remove.
        # Build's own Remove action takes the key and hands it here when the list has focus (_delete_key): a
        # second shortcut on the list, inside Build, made Qt see two and do neither ("Ambiguous shortcut overload:
        # Del", Mike's log 2026-12-16).
        self.scene_tree.itemExpanded.connect(lambda item: self._folder_expanded(item, True))
        self.scene_tree.itemCollapsed.connect(lambda item: self._folder_expanded(item, False))
        add_menu = V1Menu("", self)
        add_menu.addAction(tt("New {SHOW}…", SHOW=SHOW)).triggered.connect(self._add_scene)
        add_menu.addAction(tt("New folder…")).triggered.connect(self._add_folder)
        add_menu.addAction(tt("New {PART}…", PART=PART)).triggered.connect(self._add_part)
        add_menu.addSeparator()
        add_menu.addAction(tt("Starter kit…")).triggered.connect(lambda: QTimer.singleShot(0, self, self.open_starter))
        bar = _toolbar(
            ("+", f"Add {a(SHOW)} (a scene you switch to on air) or {a(PART)} (a reusable piece for {SHOWS})", add_menu),
            ("−", "Remove the selected scene", self._remove_scene),
            ("✎", "Rename the selected scene", self._rename_scene),
            None,
            ("▶ Show", "Show this scene on its canvas (or double-click it)", self._make_active),
        )
        self.link_menu = V1Menu("", self)
        self.link_menu.aboutToShow.connect(lambda: self._fill_link_menu(self.link_menu))
        self.link_button = QToolButton()
        self.link_button.setText(tr("Link"))
        self.link_button.setIcon(icons.icon("swap", theme.LABEL, 16))
        self.link_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.link_button.setAutoRaise(True)
        self.link_button.setMinimumSize(30, 28)
        self.link_button.setMenu(self.link_menu)
        self.link_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        bar.layout().insertWidget(bar.layout().count() - 1, self.link_button)
        self.panels.shelve(bar)  # the list itself is Build's left rail; its old buttons stay off screen

    def _sound_strip_menu(self, source_id: str | None, at) -> None:
        """Right-click a sound strip, or a sound on Live. None: the + beside Sound, Add a Sound's sheet."""
        if source_id is None:
            from sprigcast.app import add_sound

            add_sound.open_sheet(self)
            return
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self)  # (V1 mockup 40)
        self._fill_sound_menu(menu, source_id, live=self.mode == "live")
        theme.ui_burst()  # (as modal() does: a menu coming up builds its window)
        menu.exec(at)
        menu.deleteLater()  # a new menu each time: kept, each held a window handle for good

    def _library_plus(self, key: str) -> None:
        """The round + beside Blooms or Sprigs."""
        menu = self.library_plus_menu(key)
        theme.ui_burst()  # (as modal() does: a menu coming up builds its window)
        menu.exec(QCursor.pos())
        menu.deleteLater()  # a new menu each time: kept, each held a window handle for good

    def library_plus_menu(self, key: str) -> QMenu:
        """What the + beside Blooms or Sprigs offers (the tour with Pip shows it too). The caller lets it go."""
        menu = V1Menu("", self)
        if key == PART_ROOT:
            self._fill_sprig_plus(menu)
        else:
            # (user 2026-12-28 "i cant add sprigs when i press the +"; Petal ONE-PANEL-SPEC) the panel's one +: a
            # sprig into the open bloom first, saying which, then a new bloom and the starter kit. No folders.
            from sprigcast.app.menu_look import NOTE

            bloom = next((b for b in self.collection.scenes if b.id == self._open_bloom_id()), None)
            sprig = menu.addAction(row_icon("add"), tt("Add a Sprig…"))
            sprig.setEnabled(bloom is not None)
            if bloom is not None:
                sprig.setProperty(NOTE, tr("To {name}", name=bloom.name))
                sprig.triggered.connect(lambda _=False, b=bloom.id: QTimer.singleShot(
                    0, self, lambda: self._tree_row_picked(("add", b), [])))
            else:
                sprig.setToolTip(tr("Pick a bloom first"))
            menu.addSeparator()
            menu.addAction(tt("New {SHOW}…", SHOW=SHOW)).triggered.connect(lambda: self._add_scene())
            # After the menu has closed: a window opened from inside a closing menu could swallow the click.
            menu.addAction(tt("Starter kit…")).triggered.connect(lambda: QTimer.singleShot(0, self, self.open_starter))
        return menu

    def _fill_sprig_plus(self, menu: QMenu) -> None:
        """+ beside Sprigs: New sprig, New sprig folder, then Plugins (user 2026-12-06: "plugins are added like
        sprigs and not leaves"). A plugin picked here comes as a sprig of its own in the Plugins folder, with a
        layout on every canvas, ready to go into any bloom like other sprigs."""
        from sprigcast.app.menu_look import V1Menu

        menu.addAction(tt("New {PART}…", PART=PART)).triggered.connect(lambda: self._add_part())
        menu.addAction(tt("New Folder")).triggered.connect(lambda: self._add_folder(holds="part"))
        menu.addSeparator()
        plugins = V1Menu(tt("Plugin Sprig"), menu)  # (goes in the Plugins folder)
        plugins.menuAction().setIcon(row_icon("plug"))  # (user 12-26) as every row, a plain line icon
        menu.addMenu(plugins)
        self.more_menu = plugins
        plugins.aboutToShow.connect(self._fill_more_menu)  # store plugins can arrive while SprigCast runs
        self._fill_more_menu()

    def _plugins_folder(self):
        """The sprig folder plugins go in (user 2026-12-05: each plugin in its own sprig in the Plugins folder)."""
        return self.collection.plugins_folder(self.build_canvas)

    def _build_chat_panel(self) -> None:
        """Chat on Live: your Twitch, YouTube and Kick chats mixed, or any chat link, in this one panel."""
        from sprigcast.app.chat_panel import KEY, ChatPanel

        self.chat_panel = ChatPanel()
        self.chat_panel.main = self
        self.chat_panel.signed_in.connect(self._signed_in_from_chat)
        self.panels.add(Panel(KEY, "Chat", self.chat_panel, on_show=self.chat_panel.activate), shown_in=("live",))
        # Version 1: Activity, a built-in tab beside Chat (subs, raids, cheers, Super Chats), fed by the same readers.
        from sprigcast.app import activity_panel

        self.activity_panel = activity_panel.ActivityPanel()
        self.chat_panel.hub.message.connect(self.activity_panel.add)
        self.chat_panel.hub.activity.connect(self.activity_panel.add)
        self.chat_panel.hub.follow_note.connect(self.activity_panel.set_note)
        self.chat_panel.hub.message.connect(self._plugin_event)  # subs, cheers... for plugins (a Goal tracker)
        self.chat_panel.hub.activity.connect(self._plugin_event)
        self.panels.add(Panel(activity_panel.KEY, "Activity", self.activity_panel, on_show=self.chat_panel.activate),
                        shown_in=("live",))

        def chat_in_use() -> None:  # off every screen and not popped out: stop reading until it's back
            keys = (KEY, activity_panel.KEY)
            if not any(self.panels.is_popped(k) for k in keys) and not any(
                    k in shown for shown in self.panels.state.shown.values() for k in keys):
                self.chat_panel.sleep()

        self.panels.changed.connect(chat_in_use)
        self.panels.released.connect(self._chat_released)
        self._chat_sources_changed()
        from sprigcast import chat_bot

        chat_bot.start(self.chat_panel.hub, self._chat_sources_changed)  # Tools > Chat > Chat Bot: commands, timed lines
        from sprigcast import sprouts

        sprouts.start()  # Sprouts: what they left changed goes back, then their triggers are heard
        from sprigcast import extension_link

        extension_link.start()  # the Twitch extension: sends while paired and live (Tools → Twitch Extension)
        from sprigcast import reward_blooms

        reward_blooms.start()  # Tools > Chat > Rewards > Show In: rewards on only in the blooms picked
        from sprigcast import key_lights

        key_lights.start(self)  # Tools > Brand Kit > Lights (0.7): nothing runs until a light is added
        self._chat_to_apps()

    def _chat_to_apps(self) -> None:
        """Chat lines to apps that ask for them (the phone chat page, Tools › Phone & Guests › Add a Phone). Needs both the chat
        panel's hub and the control server: the panel is built before the server, so this ran with no server and
        the phone page never got a line (user 2026-12-09: "the chat does not show on phone"). Called again once
        the server exists."""
        control, panel = getattr(self, "control", None), getattr(self, "chat_panel", None)
        if control is None or panel is None or getattr(self, "chat_to_apps", None) is not None:
            return
        from sprigcast.chat.to_apps import ChatToApps

        self.chat_to_apps = ChatToApps(panel.hub, control.native_broadcast)
        control.on_chat_wanted = self.chat_to_apps.wanted
        self.chat_to_apps.wanted(control.wants_chat())

    CHAT_BY_HAND = "chat/by_hand"  # Chat asked for with no place that has chat: it stays until closed

    def _chat_wanted(self) -> bool:
        """A place whose chat SprigCast shows (Twitch, YouTube, Kick), a chat already picked in the panel, or Chat
        asked for by hand."""
        from sprigcast.app.starter_templates import CHAT_PLACES

        if any(o.type == "stream" and o.service in CHAT_PLACES for o in self.collection.outputs):
            return True
        panel = getattr(self, "chat_panel", None)
        if panel is not None and panel.source()[0]:
            return True
        return bool(QSettings().value(self.CHAT_BY_HAND, False, type=bool))

    def _sync_chat_hold(self) -> None:
        """(user 2026-12-04 "when the user is not using a platform with no chat ... it disappears and the canvas
        takes up that area so it doesnt look blank and when the chat is added it goes back to normal") Chat and
        Activity are held off Live while nothing has chat, never while live; they keep their place for later."""
        from sprigcast.app import activity_panel
        from sprigcast.app.chat_panel import KEY

        if getattr(self, "chat_panel", None) is None or self.streaming is not None:
            return
        held = not self._chat_wanted()
        for key in (KEY, activity_panel.KEY):
            self.panels.hold(key, held)
        if held:
            self.chat_panel.sleep()

    def _chat_released(self, key: str) -> None:
        """Chat shown by hand while it was held: it stays (Show Chat on the Live bar, or the Panels menu)."""
        from sprigcast.app import activity_panel
        from sprigcast.app.chat_panel import KEY

        if key in (KEY, activity_panel.KEY):
            QSettings().setValue(self.CHAT_BY_HAND, True)
            for other in (KEY, activity_panel.KEY):
                self.panels.hold(other, False)

    def _show_chat(self) -> None:
        from sprigcast.app.chat_panel import KEY

        self.panels.set_shown(KEY, True, "live")
        self.panels.select(KEY, "live")

    def _live_column(self) -> None:
        """The Live screen's right column only while it has a panel: else the canvas takes that room. Show Chat
        sits under the canvas while Chat isn't on Live."""
        from sprigcast.app.chat_panel import KEY

        side = getattr(self, "live_side", None)
        if side is None:
            return
        side.setVisible(self.panels.has_panels("live"))
        side.chat_group.setVisible(KEY in self.panels.panels and not self.panels.on_screen(KEY, "live"))
        self._center_stage_bar()  # the bar's width changed

    def _chat_sources_changed(self) -> None:
        """A chat source on any bloom keeps your chats read, even with the Chat panel closed."""
        panel = getattr(self, "chat_panel", None)
        if panel is not None:
            from sprigcast.chat.feed import CHAT_READERS

            panel.hub.want("source", any(s.kind in CHAT_READERS for s in self.collection.sources))
            panel.hub.want("plugin", plugin_hooks.chat_wanted(self.collection))  # a Goal tracker counting subs
        self._events_wanted()

    def _plugin_event(self, message) -> None:
        if message.kind:
            plugin_hooks.event_heard(self.api, message)

    def _events_wanted(self) -> None:
        """Your stream events are read while a bloom has a source that reacts to them or a plugin wants them: Twitch's
        (follows, subs, cheers, raids, redemptions) when Twitch is connected, YouTube's and Kick's with their chat.
        Nothing wants them: no connection."""
        from sprigcast.events import EVENT_READERS, EVENTS
        from sprigcast.output import twitch_auth

        if EVENTS.on_want_changed is None:
            EVENTS.on_want_changed = self._events_wanted
            from sprigcast.chat.polls import POLLS

            POLLS.listen(lambda kind: QTimer.singleShot(0, self, lambda: self._polls_changed(kind)))
            from sprigcast.chat import tikfinity

            tikfinity.on_changed(self._tikfinity_changed)
            self._tikfinity_send()
            EVENTS.listen(self._event_to_apps)
            from sprigcast import quick_looks
            from sprigcast.events import register_actions

            register_actions()
            quick_looks.register_actions()  # look.flash, look.shake, look.blur, look.tint (Sprouts)
            from sprigcast import voice_actions

            voice_actions.register_actions()  # voice.set, voice.stop, voice.list
            from sprigcast import voice_viewers

            voice_viewers.listen()  # (TikTok gifts a voice names, through TikFinity: Windows only)
            twitch_auth.account_events().changed.connect(lambda _login: self._events_wanted())
        login = twitch_auth.remembered_login()
        if login is None:  # older installs never recorded it
            login = twitch_auth.connected_account() or ""
        any_want = EVENTS.wanted() or any(s.kind in EVENT_READERS for s in self.collection.sources)
        # Twitch's link also carries what waits on you as a moderator (held lines, unban requests, ban evaders:
        # chat/twitch_mod.py), so it runs whenever Twitch is connected. Twitch only speaks when something happens.
        want = bool(login)
        # YouTube's members, milestones, gifts and Super Chats and Kick's follows, subs, gifts and Kicks come with
        # their chat: it's read while something wants events too. New YouTube subscribers: SubscriberWatch, only
        # while streaming and signed in to YouTube.
        panel = getattr(self, "chat_panel", None)
        if panel is not None:
            panel.hub.want("events", any_want)
        watch = getattr(self, "youtube_subscribers", None)
        if any_want and watch is None:
            from sprigcast.output.youtube_subscribers import SubscriberWatch

            watch = self.youtube_subscribers = SubscriberWatch(self)
        if watch is not None:
            watch.start() if any_want else watch.stop()
        link = getattr(self, "twitch_events", None)
        if want and link is None:
            from sprigcast.chat.twitch_events import TwitchEvents

            link = self.twitch_events = TwitchEvents(self)
            link.status.connect(lambda state: log.info("twitch events: %s", state))
            from sprigcast.chat import twitch_mod

            twitch_mod.NEEDS.listen(lambda kind: QTimer.singleShot(0, self, lambda: self._needs_you_changed(kind)))
        if link is not None:
            link.start() if want else link.stop()

    def _polls_changed(self, kind: str) -> None:
        """A poll or prediction changed: apps hear poll.changed / prediction.changed (group "chat"), and an open
        poll is ended everywhere when its time runs out (YouTube's doesn't end itself)."""
        from sprigcast.chat.polls import POLLS
        from sprigcast.control.native import send_event

        found = POLLS.status()
        if kind == "poll" and found["poll"] and found["poll"]["open"]:
            timer = getattr(self, "_poll_timer", None)
            if timer is None:
                timer = self._poll_timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(self._end_poll_now)
            timer.start(int(max(0.0, found["poll"]["ends"] - time.time()) * 1000) + 500)
        if getattr(self, "control", None) is not None:
            try:
                send_event(self.api, f"{kind}.changed", found[kind] or {}, group="chat")
            except Exception:
                log.debug("%s.changed event not sent", kind, exc_info=True)

    def _end_poll_now(self) -> None:
        from sprigcast.chat.polls import POLLS
        from sprigcast.core import workers

        if POLLS.ends_now():
            workers.run(POLLS.end, name="poll-end")

    def _needs_you_changed(self, kind: str) -> None:
        """Held lines, unban requests or suspicious users changed on Twitch: apps hear moderation.needs (group
        "chat") with how many wait, and ask moderation.needs for the list."""
        from sprigcast.chat import twitch_mod
        from sprigcast.control.native import send_event

        if getattr(self, "control", None) is not None:
            try:
                send_event(self.api, "moderation.needs", {"kind": kind, "count": twitch_mod.NEEDS.count()}, group="chat")
            except Exception:
                log.debug("moderation.needs event not sent", exc_info=True)

    def _event_to_apps(self, event) -> None:
        """Each stream event goes to apps too (Control API group "alert"): Stream Deck, StreamBridge, bots."""
        from sprigcast.control.native import send_event

        control = getattr(self, "control", None)
        if control is not None:
            try:
                send_event(self.api, f"alert.{event.kind}", event.data(), group="alert")
            except Exception:
                log.debug("alert event not sent", exc_info=True)

    def _signed_in_from_chat(self, service: str, fetched) -> None:
        """Sign In in the Chat panel turns on streaming there too: its key goes to that platform's destination. With
        none yet, one is added, switched off when you already go live somewhere else (nobody goes live on a new
        platform without choosing to)."""
        def theirs() -> list:
            return [o for o in self.collection.outputs if o.type == "stream" and o.service == service]

        places = theirs()
        if not places:
            others = any(o.type == "stream" and o.enabled for o in self.collection.outputs)
            self._new_destination(service)
            places = theirs()
            for output in places:
                output.enabled = not others and self.streaming is None
        for output in places:
            if service == "twitch":
                output.twitch_account = True
            else:
                output.account = fetched.account
            if service == "youtube" and output.canvas == "vertical":
                continue  # its own key, made for the vertical stream
            if fetched.server:
                output.server = fetched.server
            if fetched.key and not self._has_key(output.key_ref):
                try:
                    set_key(output.key_ref, fetched.key)
                except Exception as exc:  # noqa: BLE001 - no password store: the key is read again at Go Live
                    log.warning("places: couldn't save the fetched %s key: %s", service, exc)
        self.collection.save(self.scenes_path)
        self._refresh_stream_boxes()

    def open_stream_details(self) -> None:
        """Stream details: title, category and the rest, saved straight to Twitch, YouTube and Kick."""
        from sprigcast.app.stream_details_dialog import StreamDetailsDialog, places_for

        streams = [o for o in self.collection.outputs if o.type == "stream"]  # in the order you set on Live
        modal(StreamDetailsDialog(self, places_for(streams)))

    def _build_transitions_dock(self) -> None:
        from sprigcast.app.transitions_panel import TransitionsPanel
        from sprigcast.render.stinger import probe

        self.transitions_panel = TransitionsPanel(self.collection.transition,
                                                  lambda: self._transition_edited(self.transitions_panel), probe,
                                                  collection=self.collection)
        scroll = QScrollArea()  # a short card (Build's left column) scrolls instead of squashing the pills
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet(theme.CLEAR_SCROLL)
        scroll.setWidget(self.transitions_panel)
        # On Live, transitions have their own card under the canvas (see _build_live_transitions).
        self.panels.add(Panel("transitions", "Transitions", self._dock("Scene Transitions", scroll), modes=("build",)))
        self._build_transition_menu()

    def _transition_edited(self, source=None) -> None:
        """One transitions view changed the settings: show them in the others, then save."""
        for panel in (getattr(self, "transitions_panel", None), getattr(self, "live_transitions", None)):
            if panel is not None and panel is not source:
                panel.load(self.collection.transition)
        self._show_transition_chip()
        self._changed()

    def _build_live_transitions(self) -> None:
        """Live's Transitions card: the choices and their settings; the bloom-to-bloom table is a pop-up."""
        from sprigcast.app.live_stage import heading
        from sprigcast.app.transitions_panel import TransitionsPanel
        from sprigcast.render.stinger import probe

        card = self.live_stage.transitions_card
        # (V1 mockup) No title and no gear: the A-to-B picture, the nine choices, Duration and the picked
        # transition's own settings, then Between Blooms. It opens from the Blooms card's chip.
        self.live_transitions = TransitionsPanel(self.collection.transition,
                                                 lambda: self._transition_edited(self.live_transitions), probe,
                                                 collection=self.collection, pop=True)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(theme.CLEAR_SCROLL)
        scroll.setWidget(self.live_transitions)
        self._live_transitions_scroll = scroll
        card.layout().setContentsMargins(1, 1, 1, 1)  # (0.8 flat, Petal set 10) rows and lines reach the card's edge
        card.layout().addWidget(scroll, 1)

    def _show_transition_chip(self) -> None:
        from sprigcast.app.transitions_panel import summary

        chip = getattr(getattr(self, "live_panel", None), "transition_chip", None)
        if chip is not None:
            words = summary(self.collection.transition)
            # On a 1024 screen the chip says just "Fade" (its length in the tooltip): "Fade · 300 ms" left the
            # Sound card no room for its bars. The chip's own text says the same, or it reads as cut (test_lang).
            stage = getattr(self, "live_stage", None)
            short = stage is not None and stage.narrow
            shown = words.split(" · ")[0] if short else words
            chip.setText(shown)  # (its chevron is the chip's icon, on the right)
            self.live_panel.chip_words.setText(shown)
            chip.setToolTip(words + "\n" + tr("How blooms change on air") if short else tr("How blooms change on air"))
            chip.setFixedWidth(chip.layout().sizeHint().width())
            self._hold_blooms_width()

        moves = getattr(self, "bloom_moves", None)
        if moves is not None:
            moves.setText(summary(self.collection.transition))

    def _hold_blooms_width(self) -> None:
        """The Blooms card never narrower than its title row (Blooms, the transition chip, Edit): in a half-screen
        window the chip and Edit were cut off behind the card's edge (Version 1)."""
        tiles = getattr(self, "live_tiles", None)
        if tiles is None:
            return
        self.live_panel.layout().activate()
        # plus the scroll bar beside the list: without it the tiles ran under the bar and the picked one's
        # "Horizontal" tag was cut at the right on a 1024 px screen (real PC pictures, 2026-12-03)
        bar = tiles.verticalScrollBar().sizeHint().width() if tiles.verticalScrollBarPolicy() != \
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff else 0
        tiles.setMinimumWidth(self.live_panel.minimumSizeHint().width() + bar)
        stage = getattr(self, "live_stage", None)
        if stage is not None:
            stage._set_least()

    def _build_transition_menu(self) -> None:
        """The Live chip's menu: pick a transition in one click, or open the panel for its settings."""
        from sprigcast.app.transitions_panel import KINDS

        if not hasattr(self, "transitions_panel") or not hasattr(self, "live_panel"):
            return  # called again once both exist
        chip = self.live_panel.transition_chip
        # (V1 mockup) The chip opens the transition's pop-up: every choice and its settings in one place, where
        # a list of names and "Settings…" used to be.
        if not getattr(self, "_chip_opens_pop", False):
            self._chip_opens_pop = True
            chip.clicked.connect(self._open_live_transitions)
        self._show_transition_chip()

    def _show_transitions_panel(self) -> None:
        if self.mode == "live" and getattr(self, "live_stage", None) is not None:
            self._open_live_transitions()
            return
        self.panels.set_shown("transitions", True)
        self.panels.select("transitions")

    def _open_live_transitions(self) -> None:
        """Live: the transition's settings (type, length, the bloom-to-bloom table's gear) in a card under the
        Blooms chip; it closes on a click anywhere else, like a menu."""
        card = self.live_stage.transitions_card
        chip = self.live_panel.transition_chip
        card.setParent(self, Qt.WindowType.Popup | Qt.WindowType.NoDropShadowWindowHint)
        panel = self.live_transitions
        panel.on_shape = self._fit_live_transitions
        self._fit_live_transitions(move=True)
        card.show()

    def _fit_live_transitions(self, move: bool = False) -> None:
        """The transition pop-up's size: one column (340), or two for a stinger's clips (mockup 19, 820), never
        wider or taller than the screen. move: place it under the chip (or above it, low on the screen)."""
        card = self.live_stage.transitions_card
        chip = self.live_panel.transition_chip
        panel = self.live_transitions
        if not move and not card.isVisible():
            return
        screen = (chip.screen() or self.screen()).availableGeometry()
        margins = card.layout().contentsMargins()
        width = min(820 if panel.wants_wide else 340, screen.width() - 16)
        panel.picture.setFixedHeight(panel.PICTURE_H)
        panel.layout().activate()
        # As tall as what it shows, up to the screen: a short screen scrolls inside the card.
        tall = panel.sizeHint().height() + margins.top() + margins.bottom() + 2
        card.setMinimumSize(300, 0)
        card.resize(width, min(tall, screen.height() - 16))
        corner = chip.mapToGlobal(chip.rect().bottomLeft())
        screen = (chip.screen() or self.screen()).availableGeometry()
        x = max(screen.left() + 8, min(corner.x(), screen.right() - width - 8))
        y = corner.y() + 6
        if y + card.height() > screen.bottom() - 8:  # no room under it (the chip is low on the screen): above
            # (Petal, 0.7) under the header, so Live | Build and the garden stay in sight: a short window's picture
            # gives up some of its height first
            top = max(screen.top() + 8, self.live_stage.mapToGlobal(QPoint(0, 0)).y() + 8)
            foot = chip.mapToGlobal(chip.rect().topLeft()).y() - 6
            over = top - (foot - card.height())
            if over > 0:
                less = min(over, panel.PICTURE_H - panel.PICTURE_LEAST)
                panel.picture.setFixedHeight(panel.PICTURE_H - less)
                card.resize(width, card.height() - less)
            y = max(top, foot - card.height())
            y = max(screen.top() + 8, min(y, screen.bottom() - card.height() - 8))
        card.move(x, y)  # (a taller kind grows up, away from the chip)

    # Window layout ---------------------------------------------------------------

    def _restore_layout(self) -> None:
        """Put the window and docks back where they were last time (if the screen still fits them)."""
        settings = QSettings()
        place = settings.value("window/place")  # x, y, width, height of the un-maximized window, then maximized
        if place is not None:
            try:
                x, y, width, height, maximized = (int(v) for v in str(place).split(","))
            except ValueError:
                place = None
        if place is not None:
            # Set here, sized to fit its screen. Qt's restoreGeometry asked Windows for a window whose frame was
            # bigger than the screen's free area when it had been maximized ("Unable to set geometry
            # 1918x1006…" at every start, PC test 2026-11-20).
            screen = QGuiApplication.screenAt(QPoint(x + width // 2, y + height // 2)) or QGuiApplication.primaryScreen()
            if screen is not None:
                x, y, width, height = fit_window((x, y, width, height), screen.availableGeometry().getRect())
            self.setGeometry(x, y, width, height)
            if maximized:
                self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        elif (geometry := settings.value("window/geometry")) is not None:  # saved by an older SprigCast
            self.restoreGeometry(geometry)
            maximized = self.isMaximized()
            normal = self.normalGeometry() if maximized else self.geometry()
            screen = QGuiApplication.screenAt(normal.center()) or QGuiApplication.primaryScreen()
            if normal.isValid() and screen is not None:  # the same fit, before the window is first shown
                self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMaximized)
                self.setGeometry(*fit_window(normal.getRect(), screen.availableGeometry().getRect()))
                if maximized:
                    self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        elif (screen := QGuiApplication.primaryScreen()) is not None:
            # A first start: the window as designed (1440x860), or as much of it as the screen has free. On a
            # 768-pixel-high screen its status bar sat under the taskbar (virtual PC test, 2026-11-28).
            self.setGeometry(*first_place((self.width(), self.height()), screen.availableGeometry().getRect()))
        if settings.value("window/mode", "build") == "live":
            self._set_mode("live")
        self.panels.set_mode(self.mode)
        self.panels.restore_popped()

    def _save_layout(self) -> None:
        settings = QSettings()
        settings.setValue("window/geometry", self.saveGeometry())
        normal = self.normalGeometry() if self.isMaximized() or self.isFullScreen() else self.geometry()
        rect = normal.getRect() if normal.isValid() else tuple(str(settings.value("window/place") or "").split(",")[:4])
        if len(rect) == 4:  # maximized with no un-maximized size known: the last one saved
            settings.setValue("window/place", ",".join(str(v) for v in (*rect, int(self.isMaximized()))))

    def _build_sources_dock(self) -> None:
        self.source_list = InsideList()
        # After the drop, never inside it: the list is rebuilt, and rebuilt while Qt was still finishing the drop
        # it can be left holding rows already deleted (the library does the same, line ~937).
        self.source_list.moved.connect(lambda a, b: QTimer.singleShot(0, lambda: self._on_inside_moved(a, b)))
        self.source_list.action_clicked.connect(self._row_action)
        self.source_list.sprig_dropped.connect(
            lambda part_id: QTimer.singleShot(0, lambda: self._sprig_dropped("", part_id)))
        self.source_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.source_list.itemSelectionChanged.connect(self._refresh_properties)
        self.source_list.itemSelectionChanged.connect(lambda: self._kids_soon.start())  # (a pick on the canvas)
        # Nothing current any more, with no selection change to say so: the inspector kept the last leaf's size
        # line ("1920x96", tester row 104).
        self.source_list.currentRowChanged.connect(lambda row: row < 0 and self._refresh_properties())
        self.source_list.itemChanged.connect(self._on_source_toggled)
        self.source_list.itemDoubleClicked.connect(lambda *_: self._edit_source_settings())
        self.source_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.source_list.customContextMenuRequested.connect(self._source_context_menu)
        from sprigcast.app.menu_look import click_list

        # (V1 mockup 13) bold rows with 24 px tiles; Plugins and the other submenus open on a click too
        self.add_source_menu = click_list(self)
        self.add_source_menu.aboutToShow.connect(self._fill_add_if_stale)
        # Build's left column: "Inside" with + Add, the list, then a quiet row of tools.
        self.source_list.setObjectName("insideList")
        self.source_list.setStyleSheet(
            "#insideList { background: transparent; border: none; padding: 0px; }"  # (bands reach the pane's edges)
            "#insideList::item, #insideList::item:hover, #insideList::item:selected { background: transparent; }")
        add = self.add_button = QPushButton()  # (the tour points at it)
        # (V1 mockup 10) the green Add tile, like the one beside Blooms | Sprigs
        add.setIcon(icons.press_tile_icon("add", theme.TOOL_TILES["add"], 26))
        add.setIconSize(QSize(26, 26))
        add.setFixedSize(30, 30)
        add.setAccessibleName(tr("Add"))
        add.setStyleSheet(theme.BARE_ICON_STYLE + "QPushButton::menu-indicator { image: none; width: 0px; }")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        # (Dew b19) fill the menu BEFORE Qt places it: QPushButton measures the menu as it opens, and an
        # empty menu was placed as if tiny, so the first open ran off the right edge. Connected before
        # setMenu so this runs ahead of Qt's own pressed -> popup slot.
        add.pressed.connect(self._plus_pressed)
        add.setMenu(self.add_source_menu)
        self.add_source_menu.anchor_right = add  # (Petal README 13b) hangs under the +, toward the window
        self.build_stage.add_slot.addWidget(add)
        from sprigcast.app import leaf_find

        # Find a leaf (user 2026-12-16): a search box and kind chips once the list is long, and the stack in words
        self.leaf_finder = leaf_find.LeafFinder()
        self.leaf_finder.changed.connect(self._filter_leaves)
        # (Petal's lighter column) one Search for both lists: the library's box narrows Leaves too, so the second
        # box goes (its field stays, hidden, and follows the library's words)
        self.leaf_finder.field.hide()
        self.library.search.textChanged.connect(self.leaf_finder.field.setText)
        self.leaf_finder.hide()
        self.build_stage.left.addWidget(self.leaf_finder)
        self.on_top_word = leaf_find.stack_word("On top")
        self.on_top_word.setToolTip(tr("The first row is drawn over everything below it"))
        self.build_stage.left.addWidget(self.on_top_word)
        self.build_stage.left.addWidget(self.source_list, 1)
        # (Petal left-column-final, user 12-27) one list: the open bloom's sprigs are under it in the Blooms card,
        # so the second pane goes (its list stays, hidden, doing the work behind those rows)
        self.build_stage.inside_card.hide()
        self.no_match = QLabel(tr("No sprig here matches. Clear the search to see them all."))
        self.no_match.setWordWrap(True)
        self.no_match.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px; background: transparent;")
        self.no_match.hide()
        self.build_stage.left.addWidget(self.no_match)
        self.at_back_word = leaf_find.stack_word("At the back")
        self.at_back_word.setToolTip(tr("The last row is drawn behind everything. Drag a row to change the order."))
        self.build_stage.left.addWidget(self.at_back_word)
        for words in (self.leaf_finder, self.on_top_word, self.no_match, self.at_back_word):
            words.setContentsMargins(12, 0, 10, 0)  # (Petal's lighter column) the list itself runs edge to edge
        self._leaves_watch = leaf_find.ResizeWatch(self.source_list.parentWidget(), self._stack_words)
        # rows that wrap onto another line once the list has its width: the words follow its new height
        self.source_list.verticalScrollBar().rangeChanged.connect(
            lambda *_: QTimer.singleShot(0, self, self._stack_words))
        from sprigcast.app.empty import EmptyState

        self.inside_empty = EmptyState(tr("Add a camera, screen, text or sprig."), tt("Add a Sprig"),
                                       lambda: self.add_source_menu.exec(QCursor.pos()), scale=0.8, green=True,
                                       title=tt("Nothing Here Yet"))
        self.inside_empty.hide()
        # Stretches around the empty note: with the list hidden nothing else took the spare height, so it was
        # shared out and the Leaves title sat a third of the way down the card (user's Mac, 2026-12-02). They
        # take nothing while the list (stretch 1) shows.
        self.build_stage.left.addStretch(0)
        self.build_stage.left.addWidget(self.inside_empty)
        self.build_stage.left.addWidget(self.panels.cards["build"], 1)  # panels you choose for Build
        self.build_stage.left.addStretch(0)

    def _fill_bloom_add_menu(self, menu: QMenu, parts: list[Scene]) -> None:
        """+ Add in a bloom: its sprigs, by folder, and New sprig. Sources are added inside a sprig."""
        scene = self._scene()
        if scene is not None and hasattr(menu, "heading"):  # (Petal README 13b: "Add to Gaming")
            menu.heading(tt("Add to {name}", name=scene.name))
        if scene is not None and len(parts) > 1:
            self._sprig_finder(menu)
        self._fill_sprig_picks(menu, parts, bloom=scene if scene is not None and scene.kind == "show" else None)
        if menu.actions():
            menu.addSeparator()
        menu.addAction(tt("New {PART}…", PART=PART)).triggered.connect(lambda: self._add_part())
        self._add_bloom_plugin_menu(menu)
        self._add_co_stream_entries(menu)

    def _add_bloom_plugin_menu(self, menu: QMenu) -> None:
        """(user 2026-12-16 "build up their blooms with less hassle"; mockup 289/3) + Add in a bloom → Plugin: the
        plugin is made as its own sprig in the Plugins folder and put in this bloom (and its twins) in one step."""
        from sprigcast.app.menu_look import NOTE, V1Menu

        scene = self._scene()
        if scene is None or scene.kind != "show":
            return
        plugins = V1Menu(tt("Plugin Sprig"), menu)
        plugins.menuAction().setProperty(NOTE, tr("Adds Its Own Sprig"))
        plugins.menuAction().setIcon(row_icon("plug"))
        plugins.menuAction().setToolTip(tr("Makes the plugin's own sprig and puts it in this bloom in one step"))
        menu.addSeparator()
        menu.addMenu(plugins)
        bloom_id = scene.id
        plugins.aboutToShow.connect(lambda m=plugins: self._fill_plugin_entries(
            m, lambda k, n: self._add_plugin_to_bloom(k, n, bloom_id)))

    def _add_plugin_to_bloom(self, kind: str, label: str, bloom_id: str) -> None:
        """A plugin's own sprig, made as + beside Sprigs makes it, then placed in the bloom (and its twins)."""
        before = {p.id for p in self.collection.parts()}
        self._add_from_class(kind, label, sprig=True)
        made = [p for p in self.collection.parts() if p.id not in before]
        bloom = next((s for s in self.collection.scenes if s.id == bloom_id and s.kind == "show"), None)
        if not made or bloom is None:
            return  # cancelled, or the bloom went meanwhile
        self._add_part_source(made[0].id, bloom_id)
        self._say(tr("{name} is in {bloom}, and in Sprigs, in Plugins.", name=repr(made[0].name),
                     bloom=repr(bloom.name)))

    def _add_co_stream_entries(self, menu: QMenu) -> None:
        """+ Add's Co-Stream Bloom (user 2026-12-11: two people, two cameras, two screens). Guest Link is only in Tools
        (user 2026-12-14 "move it out of the sprigs area"; 2026-12-16 "do we need guest link here": no pointer row)."""
        from sprigcast.app import co_stream_card

        menu.addSeparator()
        both = menu.addAction(row_icon("people"), tt("Co-Stream Bloom…"))
        both.setToolTip(tr("One bloom with both screens on top and both cameras below"))
        both.triggered.connect(lambda: QTimer.singleShot(0, self, lambda: co_stream_card.ask_co_stream(self)))

    def _sprig_finder(self, menu: QMenu) -> None:
        """(Petal README 13b) "Find a Sprig" at the top of a bloom's +: typing hides the sprigs (and folders) whose
        names don't have the words."""
        from PySide6.QtWidgets import QLineEdit, QWidgetAction

        field = QLineEdit()
        field.setPlaceholderText(tt("Find a sprig"))
        field.setClearButtonEnabled(True)
        a11y.name_field(field)  # (Dew, trial 3) its search and clear buttons named for screen readers
        field.setMinimumWidth(220)
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(10, 6, 10, 6)
        row.addWidget(field)
        action = QWidgetAction(menu)
        action.setDefaultWidget(holder)
        menu.addAction(action)

        def find(text: str) -> None:
            # (Dew, PC 0.7-3: "video req" found nothing) every word, anywhere in the name, in folders and in the
            # Plugin Sprig list too, so a plugin not made into a sprig yet is found where it's added
            words = text.lower().split()

            def hit(name: str) -> bool:
                name = name.replace("&&", "&").lower()
                return all(w in name for w in words)

            def walk(into: QMenu, shown_whole: bool) -> int:
                hits = 0
                for act in into.actions():
                    if act is action:
                        continue
                    if act.isSeparator():
                        act.setVisible(not words)
                        continue
                    sub = act.menu()
                    if sub is not None:
                        whole = shown_whole or (bool(words) and hit(act.text()))
                        inner = walk(sub, whole)
                        act.setVisible(not words or whole or inner > 0)
                        hits += act.isVisible()
                        continue
                    on = not words or shown_whole or hit(act.text())
                    act.setVisible(on)
                    hits += on
                return hits
            walk(menu, False)
        field.textChanged.connect(find)
        # Dew 0.7-3: the menu is filled again and again, and each fill deletes the old field. Connect the focus
        # once per menu and look up its newest field when it opens, so no deleted field is ever touched.
        menu._sprig_find_field = field
        if not getattr(menu, "_sprig_find_hooked", False):
            menu._sprig_find_hooked = True

            def focus_find(m=menu) -> None:
                import shiboken6
                newest = getattr(m, "_sprig_find_field", None)
                if newest is not None and shiboken6.isValid(newest):
                    QTimer.singleShot(0, newest, newest.setFocus)
            menu.aboutToShow.connect(focus_find)

    def _fill_sprig_picks(self, menu: QMenu, parts: list[Scene], bloom: Scene | None = None) -> None:
        """The sprigs made for the shape you're editing (user, 2026-11-20: Horizontal lists only horizontal
        sprigs, Vertical only vertical ones), loose ones first, then one submenu per folder, A to Z. With a bloom,
        the sprigs already in it say "In <bloom>" with a ✓ and the rest "+ Add" (Petal README 13b)."""
        from sprigcast.app.menu_look import NOTE, TICKED

        placed = set()
        if bloom is not None:
            by_id = {c.id: c for c in self.collection.sources}
            for it in bloom.items:
                owner = self.collection.part_of(by_id[it.source]) if it.source in by_id else None
                if owner is not None:
                    placed.add(owner.id)

        def pick(into: QMenu, part: Scene) -> None:
            act = into.addAction(sprig, literal(part.name))
            act.setData(part.id)
            act.setProperty("sprigPick", True)
            if bloom is not None and part.id in placed:  # placed in it (not only inside one of its sprigs)
                act.setProperty(NOTE, tt("In {name}", name=bloom.name))
                act.setProperty(TICKED, True)
                act.setEnabled(False)
                return
            if bloom is not None:
                act.setProperty(NOTE, tr("+ Add"))
            if bloom is not None and self.collection.contains(part, bloom.id):
                act.setEnabled(False)  # it holds the bloom: it can't go inside it
                return
            act.triggered.connect(lambda _=False, pid=part.id: self._add_part_source(pid))
        sprig = row_icon("sprig")  # (user 12-26) plain line icons, as every menu
        folders = {f.id: f for f in self.collection.part_folders()}
        scene = self._scene()
        canvas_id = scene.canvas if scene is not None else self.build_canvas
        parts = sorted((p for p in parts if any(s.canvas == canvas_id for s in self.collection.shapes(p))),
                       key=lambda p: p.name.lower())
        for part in parts:
            if part.folder not in folders:
                pick(menu, part)
        for folder in sorted(folders.values(), key=lambda f: f.name.lower()):
            inside = [p for p in parts if p.folder == folder.id]
            if not inside:
                continue
            # (user 12-26) a line folder in the folder's own colour, where a dot was
            sub = menu.addMenu(line_icon("folder", ROW_ICON, folder.colour), literal(folder.name))
            sub.menuAction().setProperty("sprigFolder", True)
            for part in inside:
                pick(sub, part)

    def _plus_pressed(self) -> None:
        """The + beside Leaves: a bloom's menu of sprigs, or (Petal's Build pop-ups, user OK 2026-12-22) the Add a
        Leaf sheet while a sprig is open. Its menu is taken off first then, so Qt's own press doesn't open it too."""
        scene = self._scene()
        if scene is not None and scene.kind != "show":
            self.add_button.setMenu(None)
            QTimer.singleShot(0, self, self.open_add_leaf)
            return
        if self.add_button.menu() is None:
            self.add_button.setMenu(self.add_source_menu)
        self._fill_add_source_menu()

    def open_add_leaf(self) -> None:
        """Add a Leaf, then what was picked: a kind goes in as + Add's New… does (the leaf, then its picker), a
        chip nests its sprig or shares its leaf, Get More lists every plugin (each one gets a sprig of its own)."""
        from sprigcast.app import add_leaf

        if self._scene() is None:
            return
        picked = add_leaf.ask(self)
        if picked is None:
            return
        if picked.kind is not None:
            self._add_new(*add_leaf.label_of(picked))
        elif picked.chip is not None:
            if picked.chip.what == "sprig":
                self._add_part_source(picked.chip.id)
            else:
                self._add_mirror(picked.chip.id)
        elif picked.then == "plugins":
            from PySide6.QtGui import QCursor

            from sprigcast.app.menu_look import V1Menu

            menu = V1Menu("", self)
            scene = self._scene()
            if scene is not None and scene.kind == "show":  # (Dew, build 6) it lands in the bloom you started from
                bloom_id = scene.id
                self._fill_plugin_entries(menu, lambda k, n: self._add_plugin_to_bloom(k, n, bloom_id))
            else:
                self._fill_plugin_entries(menu, lambda k, n: self._add_from_class(k, n, sprig=True))
            menu.popup(QCursor.pos())
            menu.aboutToHide.connect(lambda: QTimer.singleShot(0, menu.deleteLater))
        elif picked.then == "co_stream":
            from sprigcast.app import co_stream_card

            co_stream_card.ask_co_stream(self)

    def _fill_add_if_stale(self) -> None:
        """aboutToShow: skip the refill when the + Add button press just filled it."""
        if time.monotonic() - getattr(self, "_add_filled_at", -10.0) > 0.5:
            self._fill_add_source_menu()

    def _fill_add_source_menu(self) -> None:
        """+ Add: your real cameras, screens and windows by name (one click adds them), then the rest.
        The device lists are read when their submenu opens, so opening + Add stays instant."""
        menu = self.add_source_menu
        self._add_filled_at = time.monotonic()
        from sprigcast.app.menu_look import clear_all

        clear_all(menu)  # its old submenus too (13 more stayed alive on every press: Mike's E2 PC, build 19)
        if systems.is_mac():  # screens listed on a worker now, not when the Display capture card opens (row 189)
            from sprigcast.sources import mac_screen

            mac_screen.warm()
        scene = self._scene()
        if scene is not None and scene.kind == "show":  # blooms hold sprigs only
            self._fill_bloom_add_menu(menu, list(self.collection.parts()))  # ones in it say so (Petal 13b)
            return
        parts = [p for p in self.collection.parts() if scene is None or not self.collection.contains(p, scene.id)]
        from sprigcast.app.menu_look import top_list

        def submenu(icon, title: str) -> QMenu:
            """A submenu drawn as the list (mockup 13: bold words, 24 px tiles)."""
            made = top_list(menu)
            made.setTitle(title)
            made.setIcon(icon)
            menu.addMenu(made)
            return made

        parts_menu = submenu(row_icon("sprig"), cap(PART))
        self._fill_sprig_picks(parts_menu, parts)
        if not parts_menu.actions():
            parts_menu.addAction(tr("No {PARTS} yet: + beside {value} on the left", PARTS=PARTS, value=cap(PARTS))).setEnabled(False)
        menu.addSeparator()

        def mirrors(sub: QMenu) -> None:
            here = {i.source for i in scene.items} if scene is not None else set()
            placed = {i.source for s in self.collection.scenes for i in s.items}
            seen = [c for c in self.collection.sources if c.id in placed and c.id not in here
                    and c.kind != PART_KIND and c.kind not in self.AUDIO_KINDS and self._shows_on_canvas(c)]
            for config in sorted(seen, key=lambda c: c.name.lower()):
                sub.addAction(literal(config.name)).triggered.connect(
                    lambda _=False, sid=config.id: self._add_mirror(sid))
            if not seen:
                sub.addAction(tt("Nothing to mirror yet")).setEnabled(False)

        # A to Z (sprigs stay on top: they're SprigCast's own). Each kind opens to New… (adds the leaf and opens
        # its picker straight away) and the leaves of that kind you already have (user, 2026-11-20, from a
        # video of the menu they liked). Sounds list what's in Sound; picking one opens its controls.
        from sprigcast.app.build_stage import kind_icon

        # Sounds are not here (user, 2026-11-20): the + on the Sound card adds them, and a sound's inspector
        # changes its mic, device, apps or file.
        entries = [(label, kind) for label, kind in BLANK_KINDS.items()
                   if kind not in self.AUDIO_KINDS and kind != "media:sound" and kind_here(kind)] + [("Mirror", None)]
        for label, kind in sorted(entries, key=lambda e: e[0].lower()):
            sub = submenu(QIcon(), tt(label))
            sub.setToolTipsVisible(True)
            sub.menuAction().setToolTip(BLANK_TIPS.get(label, ""))
            if kind is None:
                sub.setIcon(row_icon("copy"))
                sub.aboutToShow.connect(lambda s=sub: (s.clear(), mirrors(s)))
            else:
                sub.setIcon(kind_icon(ADD_ICON_KINDS.get(kind, kind), 24))
                sub.aboutToShow.connect(lambda s=sub, k=kind, n=label: (s.clear(), self._fill_add_kind_menu(s, k, n)))
        self._add_co_stream_entries(menu)
        menu.setToolTipsVisible(True)
        # Plugins are not here (user 2026-12-06): they're added like sprigs, from + beside Sprigs (_fill_sprig_plus)

    def _tree_item_menu(self, under: QTreeWidgetItem, pos) -> None:
        """Right-click on the open bloom's sprigs: their usual menu, with Group for several picked and Ungroup on a
        group (user 12-27)."""
        began = time.perf_counter()
        kind = under.data(0, ROLE_ROW)
        where = self.scene_tree.viewport().mapToGlobal(pos)
        key = self._tree_row_key(under)
        picks = [self._tree_row_key(r) for r in self.scene_tree.selectedItems() if r.data(0, ROLE_ROW) == kind]
        if key not in picks:
            picks = [key]
        group = bool(under.data(0, ROLE_GROUP))
        if self._focus_tree_row(key, picks) is None:
            return
        menu = self._source_menu(True)
        first = menu.actions()[0] if menu.actions() else None
        extra = []
        if len(picks) > 1:
            act = QAction(row_icon("layers"), tt("Group||verb"), menu)
            act.triggered.connect(lambda: QTimer.singleShot(0, self, self._group_picked))
            extra.append(act)
        if group and len(picks) == 1:
            act = QAction(row_icon("layers"), tt("Ungroup"), menu)
            act.triggered.connect(lambda: QTimer.singleShot(0, self, self._ungroup_picked))
            extra.append(act)
        if extra:
            menu.insertActions(first, extra)
            from sprigcast.app import menu_look

            if first is not None and not first.property(menu_look.GROUP):  # (a headed group brings its own line)
                menu.insertSeparator(first)
        theme.ui_burst()
        menu.filling_since = began
        menu.exec(where)
        menu.deleteLater()

    def _source_context_menu(self, pos) -> None:
        on_item = self.source_list.itemAt(pos) is not None
        menu = self._source_menu(on_item)
        theme.ui_burst()  # (as modal() does: a menu coming up builds its window)
        menu.exec(self.source_list.viewport().mapToGlobal(pos))
        menu.deleteLater()  # a new menu each right-click: kept, each one held a window handle for good

    def _on_preview_menu(self, canvas_id: str, index: int, where) -> None:
        began = time.perf_counter()
        menu = self._preview_menu(canvas_id, index)
        menu.filling_since = began
        theme.ui_burst()  # (as modal() does: a menu coming up builds its window)
        menu.exec(where)
        menu.deleteLater()

    def _preview_menu(self, canvas_id: str, index: int) -> QMenu:
        """Right-click in a preview: the same menu as the Sources list for what's under the mouse.
        In Live (nothing to edit) it offers Projector and this canvas's settings."""
        part = canvas_id.startswith("part:")
        if part and index < 0:  # an open sprig's empty space: the sprig's Projector, and Snapping
            # (PC 2026-12-08: right-click on the open sprig in Build showed only Snapping, so no Projector.)
            menu = V1Menu("", self)
            if self.mode != "live":  # (Petal README 13) the empty canvas offers Add a Leaf first
                menu.addAction(row_icon("add"), tt("Add a Sprig…")).triggered.connect(
                    lambda: QTimer.singleShot(0, self, self.open_add_leaf))
                menu.addSeparator()
            self._projector_menu(menu, "bloom", canvas_id[5:])
            self._snap_menu(menu)
            return menu
        if self.mode == "live" and canvas_id in self.previews:
            menu = V1Menu("", self)
        else:  # a leaf in an open sprig gets the same menu as one in a bloom (PC test, 2026-11-20)
            menu = self._source_menu(index >= 0 and self._item() is not None)
        if index < 0:
            if menu.actions():
                menu.addSeparator()
            if self.mode == "live":
                self._live_canvas_menu(menu, canvas_id)
                return menu
            if self.mode != "live":
                self._canvas_view_entries(menu, canvas_id)
            self._fill_projector_menu(self._pop_out_menu(menu), canvas_id)
            if self.mode != "live":
                self._snap_menu(menu)
                canvas = menu.addAction(tt("Canvas…"))
                canvas.setToolTip(tr("Canvas size and frame rate"))
                canvas.triggered.connect(
                    lambda: QTimer.singleShot(0, self, lambda: self._open_settings("Video")))  # once the menu is gone
                shot = menu.addAction(tt("Screenshot"))
                shot.triggered.connect(lambda: QTimer.singleShot(0, self, self.screenshot_button.click))
        return menu

    def _canvas_view_entries(self, menu: QMenu, canvas_id: str) -> None:
        """(Petal README 13, user OK 2026-12-22) the empty canvas's right-click: Fit to View, Zoom, Safe Zones and
        Show What Hangs Off, the same switches as the bar over the canvas and Settings → Preview."""
        from sprigcast.app.preview import OVERFLOW_KEY, show_overflow_setting

        zoom = getattr(self, "zoom_control", None)
        if zoom is not None:
            menu.addAction(tt("Fit to View")).triggered.connect(lambda: zoom._fit())
            sub = menu.addMenu(tt("Zoom"))
            sub.addAction(tt("Zoom In")).triggered.connect(lambda: zoom._zoom(1.25))
            sub.addAction(tt("Zoom Out")).triggered.connect(lambda: zoom._zoom(0.8))
            sub.addAction(tt("Fit")).triggered.connect(lambda: zoom._fit())
        canvas = next((c for c in self.collection.canvases if c.id == canvas_id), None)
        if canvas is not None and canvas.height > canvas.width and getattr(self, "zone_actions", None):
            zones = menu.addMenu(tt("Safe Zones"))
            for action in self.zone_actions.values():
                zones.addAction(action)
        hangs = menu.addAction(tt("Show What Hangs Off"))
        hangs.setCheckable(True)
        hangs.setChecked(show_overflow_setting())
        hangs.setToolTip(tr("Show the parts of sprigs that hang off the canvas"))
        hangs.toggled.connect(lambda on: (QSettings().setValue(OVERFLOW_KEY, bool(on)), self._apply_preview_settings()))
        menu.addSeparator()

    SNAP_DISTANCES = (5, 10, 20, 40)

    def _snap_menu(self, menu: QMenu) -> QMenu:
        """Build's right-click → Snapping (it used to be five rows in Settings › App)."""
        from sprigcast.app.preview import snap_settings

        now = snap_settings()
        snap = menu.addMenu(tt("Snapping"))
        snap.setToolTipsVisible(True)

        def tick(label: str, key: str, on: bool, tip: str = "") -> None:
            act = snap.addAction(tt(label))
            act.setCheckable(True)
            act.setChecked(on)
            if tip:
                act.setToolTip(tr(tip))
            act.toggled.connect(lambda checked, k=key: QSettings().setValue(k, checked))

        tick("Snap", "editing/snap", now["enabled"], "Hold Ctrl while dragging to place a source without snapping")
        snap.addSeparator()
        tick("To canvas edges", "editing/snap_edges", now["edges"])
        tick("To other sources", "editing/snap_sources", now["sources"])
        tick("To the center", "editing/snap_center", now["center"])
        tick("To thirds", "editing/snap_thirds", now["thirds"], "Lines a third of the way in: good spots for faces and text")
        tick("Keep Away From Edges", "editing/snap_margin", now["margin"],
             "Sprigs also snap a little in from each edge, so nothing sits right on it")
        snap.addSeparator()
        reach = snap.addMenu(tt("Sensitivity"))
        for px in self.SNAP_DISTANCES:
            act = reach.addAction(tt("{px} px", px=px))
            act.setCheckable(True)
            act.setChecked(abs(now["distance"] - px) < 0.5)
            act.triggered.connect(lambda _=False, v=px: QSettings().setValue("editing/snap_distance", float(v)))
        for act in snap.actions()[1:]:
            act.setEnabled(now["enabled"])
        return snap

    def _live_canvas_menu(self, menu: QMenu, canvas_id: str) -> None:
        """Right-click a canvas on Live: things about this canvas only (nothing here edits a bloom)."""
        from sprigcast.app.menu_look import NOTE, line_icon

        canvas = self.collection.canvas(canvas_id)
        menu.setToolTipsVisible(True)
        self._preview_live_menu(menu).setIcon(line_icon("eye"))
        menu.addSeparator()
        projector = self._pop_out_menu(menu)
        projector.setIcon(line_icon("monitor"))
        self._fill_projector_menu(projector, canvas_id)
        if canvas is not None and canvas.height > canvas.width:  # the vertical apps' buttons and captions
            zones = menu.addMenu(line_icon("panel"), tt("Safe zones"))
            zones.setToolTip(tr("Where TikTok, Shorts and Reels draw over your stream (only you see these)"))
            current = QSettings().value("live/safe_zones", "Off")
            zones.menuAction().setProperty(NOTE, tt(current))
            for choice in safe_zones.CHOICES:
                act = zones.addAction(tt(choice))
                act.setCheckable(True)
                act.setChecked(choice == current)
                act.triggered.connect(lambda _=False, c=choice: self._set_live_safe_zones(c))
        preview = self.previews.get(canvas_id)
        fit = menu.addAction(line_icon("search"), tt("Fit to view"))
        fit.setProperty(NOTE, tt("Ctrl+0"))
        fit.setEnabled(preview is not None and preview.zoom > 1.0)
        if preview is not None:
            fit.triggered.connect(preview.fit_view)
        menu.addSeparator()
        settings = menu.addAction(line_icon("gear"), tr("Canvas…"))
        settings.setToolTip(tr("Size and frame rate (Settings › Canvas)"))
        if canvas is not None:
            settings.setProperty(NOTE, f"{canvas.width}×{canvas.height} · {canvas.fps} fps")
        # Settings opens once the menu has closed, not inside the menu's own loop (CRGPlays, 2026-11-27: the
        # preview's right-click held the window 2 s while Settings came up inside it).
        settings.triggered.connect(lambda: QTimer.singleShot(0, self, lambda: self._open_settings("Video")))

    def _preview_live_menu(self, menu: QMenu):
        """Right-click a canvas on Live → Preview, on or off any time: the same switch as Settings › Performance ›
        Preview While Live (a tester on a slow PC asked to turn the preview off, 2026-11-27). Both canvases; Preview while
        live (Smooth, Light, Off) is its own setting."""
        from sprigcast.app.settings_window import preview_on

        act = menu.addAction(tt("Preview"))
        act.setCheckable(True)
        act.setChecked(preview_on())
        act.setToolTip(tr("Off leaves more of the graphics card for the stream; Build and projectors keep drawing"))
        act.toggled.connect(self._set_preview_shown)
        return act

    def _set_preview_shown(self, on: bool) -> None:
        from sprigcast.app.settings_window import PREVIEW_SHOWN

        QSettings().setValue(PREVIEW_SHOWN, bool(on))
        self._preview_live = None  # read again on the next poll: both canvases follow
        for preview in self.previews.values():
            preview.update()

    # Projectors ------------------------------------------------------------------------

    def _fill_projector_menu(self, menu: QMenu, canvas_id: str, kind: str = "canvas", ref: str = "") -> None:
        """Monitors to show this on full screen, or a window. kind: "canvas" (canvas_id is what's on air),
        "bloom" (ref is a bloom or sprig id) or "source" (ref is a source id)."""
        from sprigcast.app.menu_look import NOTE, danger, line_icon

        target = (kind, ref or canvas_id)
        menu.setToolTipsVisible(True)
        menu.heading(tr("Full screen"))
        for i, screen in enumerate(QGuiApplication.screens()):
            act = menu.addAction(line_icon("monitor"), tr("Screen {n}", n=i + 1))
            size = f"{screen.geometry().width()}×{screen.geometry().height()}"
            act.setProperty(NOTE, f"{tr('Main')} · {size}" if screen is QGuiApplication.primaryScreen() else size)
            act.setToolTip(tr("Fills that screen. Press Esc to close it."))
            act.triggered.connect(lambda _=False, sc=screen: self.open_projector(canvas_id, sc, kind, ref))
        menu.addSeparator()
        menu.addAction(line_icon("panel"), tt("In a window")).triggered.connect(
            lambda: self.open_projector(canvas_id, None, kind, ref))
        if any(p.target == target for p in self.projectors):
            close = danger(menu.addAction(tt("Close projectors")))
            close.setIcon(icons.icon("close", theme.BAD, 17))
            close.triggered.connect(lambda: [p.close() for p in list(self.projectors) if p.target == target])

    def _live_bloom_menu(self, menu: QMenu, scene_id: str) -> None:
        """Live's bloom tile menu (clicking the tile puts it on air): how it comes in, a screenshot, pop out,
        its name and key."""
        from sprigcast.app.transitions_panel import KINDS
        from sprigcast.core.scene import ANY

        scene = next((sc for sc in self.collection.scenes if sc.id == scene_id), None)
        if scene is None:
            return
        into = menu.addMenu(icons.icon("leaf", theme.MUTED), tt("Comes in with"))
        into.setToolTipsVisible(True)
        into.setProperty(PLAIN, True)  # (Petal, build 16 row 26) a list of transitions: no icons on any row
        rule = next((r for r in self.collection.transition_rules
                     if r.from_scene == ANY and r.to_scene == scene_id), None)
        usual = into.addAction(tt("Usual ({value})", value=self.collection.transition.kind.capitalize()))
        usual.setCheckable(True)
        usual.setChecked(rule is None)
        usual.triggered.connect(lambda: self._bloom_transition(scene_id, None))
        into.addSeparator()
        for kind, label, tip in KINDS:
            if kind == "stinger":  # needs a clip: set it up in the rules
                continue
            act = into.addAction(tt(label))
            act.setToolTip(tr(tip))
            act.setCheckable(True)
            act.setChecked(rule is not None and rule.transition.kind == kind)
            act.triggered.connect(lambda _=False, k=kind: self._bloom_transition(scene_id, k))
        into.addSeparator()
        more = getattr(self, "live_transitions", None)
        if more is not None:
            into.addAction(tt("More, like a stinger…")).triggered.connect(more.open_rules)
        shot = menu.addAction(icons.icon("camera", theme.MUTED), tt("Save screenshot"))
        shot.setToolTip(tr("A PNG of this bloom, on air or not, in your Screenshots folder"))
        shot.triggered.connect(lambda: self._bloom_screenshot(scene_id))
        self._projector_menu(menu, "bloom", scene_id)
        if scene.kind == "show" and sum(c.enabled for c in self.collection.canvases) > 1:
            link = menu.addMenu(icons.icon("link"), tr("Link With"))  # (user 2026-12-03, Dew's V1 check)
            self._fill_link_menu(link, scene)
        menu.addSeparator()
        menu.addAction(tt("Rename…")).triggered.connect(lambda: self._rename_bloom(scene_id))
        menu.addAction(icons.icon("key", theme.MUTED), tt("Set a key…")).triggered.connect(
            lambda: self.open_hotkeys())

    def _bloom_transition(self, scene_id: str, kind: str | None) -> None:
        """Going to this bloom uses `kind` (None: the usual transition), from any bloom."""
        from sprigcast.core.scene import ANY, Transition, TransitionRule

        rules = [r for r in self.collection.transition_rules if not (r.from_scene == ANY and r.to_scene == scene_id)]
        if kind is not None:
            usual = self.collection.transition
            rules.append(TransitionRule(from_scene=ANY, to_scene=scene_id,
                                        transition=Transition(kind=kind, duration_ms=usual.duration_ms)))
        self.collection.transition_rules = rules
        panel = getattr(self, "live_transitions", None)
        if panel is not None:
            panel.show_rule_count()
        self._changed()

    def _bloom_screenshot(self, scene_id: str) -> None:
        """Save a PNG of one bloom, drawn once off air if need be (an engine view, gone right after)."""
        from sprigcast.app import screenshot

        scene = next((sc for sc in self.collection.scenes if sc.id == scene_id), None)
        if scene is None:
            return
        from sprigcast.core import workers

        folder = self._recordings_folder() / "Screenshots"

        def take():  # on a worker, the window drawing meanwhile: waiting for the frame and the PNG took it 50-200 ms
            image = screenshot.grab(self.engine, ["view:screenshot"]).get("view:screenshot")
            return None if image is None else screenshot.save(image, folder, scene.name)

        self.engine.set_view("screenshot", scene.canvas, "bloom", scene_id)
        try:
            path = workers.wait_answering(take)
        finally:
            self.engine.set_view("screenshot", None)
        if path is None:
            self._say(tr("Couldn't take a screenshot: nothing is drawing."))
            return
        self._say(tr("Screenshot saved to {path}", path=path))
        self._saved_note(tr("Screenshot saved"), file=path)
        self._tidy_saves()

    def _rename_bloom(self, scene_id: str) -> None:
        scene = next((sc for sc in self.collection.scenes if sc.id == scene_id), None)
        if scene is None:
            return

        def keep(name: str) -> None:
            if name.strip() and name.strip() != scene.name:
                self._name_scene(scene, name)

        if self._rename_row(ROLE_ID, scene_id, scene.name, keep):  # (user 2026-12-03) on its own row
            return
        if self._rename_tile(scene_id, scene.name, keep):  # (user 2026-12-03) or on its Live tile
            return
        what = cap(SHOW) if scene.kind == "show" else cap(PART)
        name, ok = popups.ask_text(self, tr("Rename"), tr("{what} name", what=what), scene.name, "Rename")
        if ok:
            keep(name)

    def _rename_tile(self, scene_id: str, text: str, keep) -> bool:
        """A bloom's Live tile turns into a text box, when Live is showing it."""
        panel = getattr(self, "live_panel", None)
        return panel is not None and panel.isVisible() and panel.rename_tile(scene_id, text, keep)

    def _library_double_click(self, item, _column: int = 0) -> None:
        """A double-click on a bloom's, sprig's or folder's name renames it right there, as on a sound's strip."""
        if item is None:
            return
        row = item.data(0, ROLE_ROW)
        if row in ("bloom", "sprig"):
            self._rename_bloom(item.data(0, ROLE_ID))
        elif row == "item":  # after Qt is done with the press: both build the list's rows again
            key, group = self._tree_row_key(item), bool(item.data(0, ROLE_GROUP))
            QTimer.singleShot(0, self, lambda: self._tree_double(key, group))
        elif row == "inner":
            return  # (a group's thing opened in place with its first press)
        elif row == "folder":
            item.setExpanded(not item.isExpanded())  # the two clicks folded it and back: leave it as it was
            self._rename_folder(item.data(0, ROLE_FOLDER))

    def _tree_double(self, key: tuple, group: bool) -> None:
        """A double-click on a sprig in the open bloom: a group opens in place, as its Open Group; any other is renamed."""
        if not self.scene_tree.isVisible():  # (the page changed since)
            return
        if group:
            if self._focus_tree_row(key) is not None and self.in_place is None:
                self._open_part_item()
                self._refresh_scenes()
            return
        row = next((r for r in self._library_rows() if r.data(0, ROLE_ROW) == "item" and self._tree_row_key(r) == key),
                   None)
        if row is not None:
            self._rename_tree_thing(row)

    def _rename_row(self, role, value: str, text: str, keep) -> bool:
        """Rename a bloom, sprig or folder right on its row in Build's library, when it's showing there."""
        from sprigcast.app.inline_rename import rename_in_place
        from sprigcast.app.library import name_left

        tree = self.scene_tree
        if not tree.isVisible():
            return False
        # Rows walked by hand, never with QTreeWidgetItemIterator: each one stays registered with the tree, and the
        # next drag-reorder moved a row under a leftover one pointing at a deleted row (Qt6Widgets crash, PC
        # 0.6 build 5, 2026-12-09: rename in place, then drag a bloom).
        stack = [tree.topLevelItem(i) for i in reversed(range(tree.topLevelItemCount()))]
        while stack:
            item = stack.pop()
            stack.extend(item.child(i) for i in reversed(range(item.childCount())))
            if item.data(0, role) == value and item.data(0, ROLE_ROW) in ("bloom", "sprig", "folder", "item", "inner"):
                parent = item.parent()
                while parent is not None:  # open the folders it's in, so the row can be seen
                    parent.setExpanded(True)
                    parent = parent.parent()
                tree.scrollToItem(item)
                rect = tree.visualItemRect(item)
                if rect.isEmpty():
                    return False
                left = name_left(tree, item)
                if item.data(0, ROLE_ROW) in ("bloom", "item", "inner"):  # where the delegate draws the name now
                    from PySide6.QtWidgets import QStyleOptionViewItem

                    option = QStyleOptionViewItem()
                    option.initFrom(tree.viewport())
                    option.rect, option.widget = rect, tree
                    option.font = tree.font()
                    left = int(tree.delegate.geometry(option, tree.indexFromItem(item))["name"].x())
                rename_in_place(tree, rect, left, text, keep)
                return True
        return False

    def _pop_out_menu(self, menu: QMenu) -> QMenu:
        """ "Projector" (user, 2026-11-20: one professional word, not "Pop out"): show it big on another screen,
        or in its own window."""
        sub = menu.addMenu(tr("Projector"))  # (Dew's sweep 41) no lone icon: the menu has none elsewhere
        sub.menuAction().setToolTip(tr("Show it on its own: full screen on a monitor, or in a window"))
        return sub

    def _projector_menu(self, menu: QMenu, kind: str, ref: str) -> None:
        """Add "Projector" for a bloom, sprig or source."""
        if kind == "bloom":
            scene = next((sc for sc in self.collection.scenes if sc.id == ref), None)
            if scene is None:
                return
            canvas_id = scene.canvas
        else:  # a source: on the shape of the bloom it's in
            scene = self._scene()
            canvas_id = scene.canvas if scene is not None else self.collection.canvases[0].id
        self._fill_projector_menu(self._pop_out_menu(menu), canvas_id, kind, ref)

    def open_projector(self, canvas_id: str, screen, kind: str = "canvas", ref: str = ""):
        """Show a canvas (or a bloom, sprig or source on that canvas's size) full screen on `screen`
        (None: in a window). One per screen: a new one replaces it."""
        from sprigcast.app.projector import Projector

        if screen is not None:
            for old in [p for p in self.projectors if p.screen() is screen and p.isFullScreen()]:
                old.close()
        if kind == "canvas":
            canvas = self.collection.canvas(canvas_id)
            projector = Projector(canvas_id, canvas_id.capitalize() if canvas else canvas_id, screen,
                                  self._projector_closed)
        else:
            self._projector_count = getattr(self, "_projector_count", 0) + 1
            view = f"projector{self._projector_count}"
            if kind == "bloom":
                title = next((sc.name for sc in self.collection.scenes if sc.id == ref), ref)
            else:
                config = next((c for c in self.collection.sources if c.id == ref), None)
                title = config.name if config is not None else ref
            projector = Projector(canvas_id, title, screen, self._projector_closed, view=view)
            self.engine.set_view(view, canvas_id, kind, ref)
            self.engine.add_frame_tap(f"view:{view}", projector.tap)
        projector.target = (kind, ref or canvas_id)
        projector.host = self
        self.projectors.append(projector)
        QTimer.singleShot(0, self, self._pace_poll)  # once it's shown: a projector wants every picture
        return projector

    def _projector_closed(self, projector) -> None:
        if projector in self.projectors:
            self.projectors.remove(projector)
        if projector.view is not None:
            self.engine.remove_frame_tap(f"view:{projector.view}", projector.tap)
            self.engine.set_view(projector.view, None)
        self._pace_poll()

    def _fill_capture_sound_menu(self, menu: QMenu, capture_id: str) -> None:
        """A capture's own sound, like OBS's Capture audio: none, the app's own, an output such as Elgato Wave
        Link's Game channel, or (a video capture) an input such as a capture card's own sound."""
        from sprigcast.core.capture_sound import APP, INPUT, sound_choice
        from sprigcast.sources.audio import device_label

        current = sound_choice(self.collection, capture_id)
        camera = self.collection.source(capture_id).kind == "camera"
        group = QActionGroup(menu)
        rows: list[tuple[str | None, str]] = [(None, tt("No sound of its own"))]
        if not camera:
            rows.append((APP, tt("The app's own sound")))
        lists = []
        if camera:  # a capture card's sound is an input of its own
            inputs = [INPUT + d.name for d in list_audio_devices(loopback=False, rescan=False)]
            lists.append(("From an input", inputs))
            log.info("capture sound menu for %s: inputs: %s", capture_id,
                     "; ".join(name[len(INPUT):] for name in inputs) or "none listed")
        lists.append(("From an output", [d.name for d in list_audio_devices(loopback=True, rescan=False)]))
        if current not in (None, APP) and all(current not in names for _, names in lists):
            lists[0 if current.startswith(INPUT) else -1][1].append(current)  # unplugged now: still shown, ticked
        for value, text in rows:
            self._capture_sound_row(menu, group, capture_id, value, text, current)
        for title, names in lists:
            menu.addSeparator()
            note = menu.addAction(tt(title))
            note.setEnabled(False)
            for value in names:
                name = value[len(INPUT):] if value.startswith(INPUT) else value
                self._capture_sound_row(menu, group, capture_id, value, device_label(name), current)

    def _capture_sound_row(self, menu, group, capture_id: str, value, text: str, current) -> None:
        act = menu.addAction(tr(text))
        act.setCheckable(True)
        act.setChecked(value == current)
        group.addAction(act)
        act.triggered.connect(lambda _=False, v=value: self._set_capture_sound(capture_id, v))

    def _pair_capture_card_sound(self, config, say: bool = True) -> None:
        """A capture card (Elgato HD60 X...) lists its sound as an input of its own: a new video capture takes it
        along when one fits its name, the way OBS's device audio does. Right-click → Sound changes it. say: point
        there when none fits."""
        from sprigcast.core.capture_sound import INPUT, capture_sound, paired_input

        if config.id not in {s.id for s in self.collection.sources} or capture_sound(self.collection, config.id):
            return
        inputs = [d.name for d in list_audio_devices(loopback=False, rescan=False)]
        device = str(config.settings.get("name") or config.name)
        found = paired_input(device, inputs)
        from sprigcast.sources.camera import is_capture_card

        # (Names only, as the mixer's own lines have them: which inputs a tester's PC offers says why a card's
        # sound wasn't found. Mikedog151, 2026-11-27: the log had nothing to go on.)
        log.info("capture sound: %r pairs with %s; inputs: %s", device, repr(found) if found else "none of them",
                 "; ".join(inputs) or "none listed")
        if found:
            self._set_capture_sound(config.id, INPUT + found)
        elif say and is_capture_card(device):
            self.statusBar().showMessage(tr("For this card's sound, right-click it and pick Sound."), 12000)

    def _set_capture_sound(self, capture_id: str, choice: str | None) -> None:
        from sprigcast.core.capture_sound import set_capture_sound

        capture = self.collection.source(capture_id)
        sound = set_capture_sound(self.collection, capture, choice)
        self._changed()
        self._refresh_audio()
        if sound is not None:
            self.statusBar().showMessage(tr("{name} is in Sound now, with its own volume and tracks.", name=repr(sound.name)), 6000)

    def _add_copy_paste(self, menu: QMenu, on_item: bool) -> None:
        acts = self.item_actions
        if on_item:
            menu.addAction(tt(acts["copy"]))
        acts["paste"].setEnabled(bool(self._leaf_clipboard))
        if self._leaf_clipboard:  # nothing copied yet: no Paste row making the menu longer
            menu.addAction(tt(acts["paste"]))
        if on_item:
            menu.addAction(tt(acts["duplicate"]))  # one step, no Copy first (Ctrl+Shift+V pastes copies as their own)

    def _add_filter_copy_paste(self, menu: QMenu, item: SceneItem | None) -> None:
        """Copy filters when the leaf has some; Paste filters once copied ones fit it (picture or sound)."""
        from sprigcast.app.filters_dialog import pasteable

        config = self.collection.source(item.source) if item is not None else None
        if config is None:
            return
        if config.filters:
            menu.addAction(tt(self.item_actions["copy_filters"]))
        if pasteable(self._filter_medias(config)):
            menu.addAction(tt(self.item_actions["paste_filters"]))

    def _source_menu(self, on_item: bool) -> QMenu:
        menu = V1Menu("", self)
        if not on_item:
            self._fill_add_source_menu()
            menu.addMenu(tt(self.add_source_menu)).setText(tr("Add"))
            self._add_quick_layouts(menu)
            if self._other_layouts(self._scene()):  # (user 2026-12-16) a draft of this canvas from the other one
                menu.addAction(tt("Start Layout From Other Canvas")).triggered.connect(
                    lambda _=False: self._layout_from_other())
            if self._leaf_clipboard:
                menu.addSeparator()
                self._add_copy_paste(menu, False)
        else:
            item = self._item()
            if item is not None and self.collection.source(item.source).kind == PART_KIND and \
                    self._only_thing(self.collection.source(item.source)) is None:  # (a one-thing sprig is the thing)
                menu.addAction(tt("Open Group")).triggered.connect(self._open_part_item)
                self._fill_tweaks_menu(menu.addMenu(tt("Just in this " + SHOW)), item.source)
            if item is not None and self.collection.source(item.source).kind in CAPTURE_KINDS:
                self._fill_capture_sound_menu(menu.addMenu(tt("Sound")), item.source)
            if item is not None and self.collection.source(item.source).kind == "camera":
                self._fill_swap_camera_menu(menu.addMenu(tt("Swap camera")), item.source)
            if item is not None:  # (user 2026-12-16) any leaf for another of its kind, keeping its place
                from sprigcast.app.leaf_groups import swap_choices

                choices = swap_choices(self.collection, item.source)
                if choices:
                    swap = menu.addMenu(tt("Swap With"))
                    swap.setProperty("menuPlain", True)  # names of leaves: no job tiles
                    for other in choices[:25]:
                        swap.addAction(literal(other.name)).triggered.connect(
                            lambda _=False, sid=other.id: self._swap_leaf(sid))
            # A web page, or a sprig holding only a web page (it shows as that page): Refresh and Interact (user
            # 2027-01-01: a game page in its own sprig had neither, so it couldn't be played with the keyboard)
            page = self._page_of(item) if item is not None else None
            if page is not None and self.browser_host:
                menu.addAction(tt("Refresh page")).triggered.connect(
                    lambda _=False, sid=page.id: self.browser_host.reload(sid))
                menu.addAction(tt("Interact…")).triggered.connect(
                    lambda _=False, sid=page.id: self._interact(sid))
            if item is not None and self.collection.source(item.source).kind == "media":
                self._fill_media_menu(menu, item.source)
            if item is not None:  # (user 2026-12-11) the joke "Please Stand By" card in place of a camera
                from sprigcast.app import stand_by_menu

                config = self.collection.source(item.source)
                if stand_by_menu.can_stand_by(config):
                    stand_by_menu.fill(menu, config, lambda sid=item.source: self._stand_by_changed(sid),
                                       lambda now: popups.ask_text(self, tr("Stand By Card"), tr("Your own line"),
                                                                   now, "Save"))
                self._add_leaf_record(menu, config)
            # By how often it's used (user, 2026-11-20): the item's own settings first, then Transform and
            # Order, then looks, then the rarer moves, and Remove last.
            if menu.actions():
                menu.addSeparator()
            acts = self.item_actions
            if item is not None:
                self._add_show_sample(menu, item.source)
                self._add_plugin_previews(menu, self._plugin_leaves(item.source, self._scene().canvas))
            for key in ("settings", "filters", "rename"):
                menu.addAction(tt(acts[key]))
            if item is not None:  # (Petal README 12) how many filters are on, at the row's right
                from sprigcast.app.menu_look import NOTE

                config = self.collection.source(item.source)
                on = sum(1 for f in (config.filters if config is not None else []) if getattr(f, "enabled", True))
                acts["filters"].setProperty(NOTE, tt("{count} On", count=on) if on else None)
            menu.addSeparator()
            self._add_copy_paste(menu, True)
            self._add_filter_copy_paste(menu, item)
            menu.addSeparator()
            transform = menu.addMenu(tt("Transform"))
            for key in ("fit", "fill", "stretch", "center"):
                transform.addAction(tt(acts[key]))
            align = transform.addMenu(tt("Align"))
            for n, key in enumerate(("align_left", "align_h", "align_right", "align_top", "align_v", "align_bottom")):
                if n == 3:
                    align.addSeparator()
                align.addAction(tt(acts[key]))
            transform.addAction(tt(acts["copy_place"]))
            self._add_quick_layouts(transform)
            from_other = transform.addAction(tt("Start From Other Canvas"))
            from_other.setEnabled(self._counterpart(self._scene(), item) is not None)
            from_other.triggered.connect(lambda _=False: self._start_from_other())
            acts["paste_place"].setEnabled(bool(getattr(self, "_place_clipboard", None)))
            transform.addAction(tt(acts["paste_place"]))
            transform.addSeparator()
            for key in ("reset", "uncrop"):
                transform.addAction(tt(acts[key]))
            transform.addSeparator()
            # (user 2026-12-08) Flip in the Transform menu too, the same switch as Place's Flip buttons
            for axis, words in (("flip_x", "Flip Horizontal"), ("flip_y", "Flip Vertical")):
                flip = transform.addAction(tt(words))
                flip.setCheckable(True)
                flip.setChecked(bool(item is not None and getattr(item, axis, False)))
                flip.setEnabled(item is not None)
                flip.toggled.connect(lambda on, a=axis: self.flip_buttons[a].setChecked(on))
            transform.addSeparator()
            hint = transform.addAction(tr("Crop: hold Alt and drag a side"))
            hint.setEnabled(False)
            order = menu.addMenu(tt("Order"))
            for key in ("front", "up", "down", "back"):
                order.addAction(tt(acts[key]))
            if item is not None:  # (user 2026-12-09) how this placement shows and hides (Root's leaf transitions)
                from sprigcast.app.transition_card import menu as transition_menu

                transition_menu(menu, [item], self._changed)
            acts["hide"].setText((tr("Show") if item is not None and not item.visible else tr("Hide")))
            acts["lock"].setCheckable(True)
            acts["lock"].setChecked(bool(item and item.locked))
            menu.addAction(tt(acts["hide"]))
            menu.addAction(tt(acts["lock"]))
            visual = item is not None and self.collection.source(item.source).kind not in self.AUDIO_KINDS
            # No filters or effects listed here (Shape, Color look, Pixelate, Black out, Freeze...): Filters…
            # opens them all (user, 2026-11-20). A plugin's own actions on its source (Add a minute...) stay.
            if item is not None:
                self._fill_plugin_menu(menu, item.source)
            menu.addSeparator()
            here = self._scene()
            if here is None or here.kind != "show":  # (a bloom's list has Group at the top for several picked)
                turn = menu.addAction(tt("Group…"))  # one word (user 2026-11-26); it asks the new sprig's name
                turn.setToolTip(tr("Move the selected sources into a new reusable {PART}, right where they are",
                                   PART=PART))
                turn.triggered.connect(self._turn_into_part)
            if visual:
                if self.collection.source(item.source).kind == PART_KIND:
                    part = self.collection.source(item.source).settings.get("scene", "")
                    self._projector_menu(menu, "bloom", part)
                else:
                    self._projector_menu(menu, "source", item.source)
            menu.addSeparator()
            from sprigcast.app.menu_look import danger

            menu.addAction(danger(tt(acts["remove"])))  # (Petal README 12: Remove in red, last)
            from sprigcast.app.menu_look import group_rows

            group_rows(menu, ((tr("Set Up"), (tr("Preview"), acts["settings"].text(), acts["filters"].text(),
                                             acts["rename"].text())),
                              (tr("Copy"), (tr("Copy"), tr("Duplicate"), tr("Paste"))),
                              (tr("Place"), (tr("Transform"),)),
                              (tr("More"), (tr("Group"), tr("Projector")))))
        return menu

    def _scene_context_menu(self, pos) -> None:
        under = self.scene_tree.itemAt(pos)
        if under is not None and under.data(0, ROLE_ROW) in ("item", "inner"):
            self._tree_item_menu(under, pos)
            return
        menu = V1Menu("", self)
        # A heading's key (the Sprigs heading's is PART_ROOT) isn't a folder: it gets the plain menu (CRGPlays,
        # 2026-11-27: StopIteration three times on right-clicking there).
        folder = self.collection.find_folder(under.data(0, ROLE_FOLDER) if under is not None else None)
        if folder is not None:
            self._folder_menu(menu, folder)
            theme.ui_burst()  # (as modal() does: a menu coming up builds its window)
            menu.exec(self.scene_tree.viewport().mapToGlobal(pos))
            menu.deleteLater()
            return
        if under is not None and under.data(0, ROLE_ROW) == "sound":
            self._fill_sound_menu(menu, under.data(0, ROLE_ID))
            theme.ui_burst()  # (as modal() does: a menu coming up builds its window)
            menu.exec(self.scene_tree.viewport().mapToGlobal(pos))
            menu.deleteLater()
            return
        if under is not None and under.data(0, ROLE_ROW) == "heading":
            under = None  # a heading: only New, not the selected bloom's actions
        picked = self._picked_rows()
        if under is not None and len(picked) > 1 and under in picked:  # (user 2026-12-17) several picked
            gone = menu.addAction(tt("Remove {count} Selected", count=len(picked)))
            gone.triggered.connect(self._remove_picked)
            menu.addSeparator()
            under = None
        if under is not None and self._scene() is not None:
            scene = self._scene()
            if scene.kind == "show":  # (Dew, build 7) the bloom's own menu adds to it too, not only New > Sprig
                add = menu.addAction(row_icon("add"), tt("Add a Sprig…"))
                add.triggered.connect(lambda _=False, sid=scene.id: self._tree_row_picked(("add", sid), []))
                menu.addSeparator()
            menu.addAction(tt("Rename…")).triggered.connect(self._rename_scene)  # (Petal README 13: near the top)
            if scene.kind == "show":
                menu.addAction(tt("Duplicate")).triggered.connect(lambda _=False, sid=scene.id: self._copy_bloom(sid))
                # (Petal ONE-PANEL-SPEC: no bloom folders) a folder's Live switch said which blooms Live lists: now each
                # bloom says it for itself
                on_live = menu.addAction(tt("Show on Live"))
                on_live.setCheckable(True)
                on_live.setChecked(any(s.show_on_live for s in self.collection.linked_with(scene.id)))
                on_live.setToolTip(tr("A button for this {SHOW} in Live", SHOW=SHOW))
                on_live.triggered.connect(lambda on, sid=scene.id: self._show_on_live(sid, on))
                if self.collection.overlay:  # there is an Overlay: this bloom can leave it out
                    keeps = menu.addAction(tt("Overlay"))
                    keeps.setCheckable(True)
                    keeps.setChecked(scene.overlay)
                    keeps.setToolTip(tr("Draw the Overlay on top of this {SHOW}", SHOW=SHOW))
                    keeps.triggered.connect(lambda on, sid=scene.id: self._keep_overlay(sid, on))
                if sum(c.enabled for c in self.collection.canvases) > 1:
                    link = menu.addMenu(icons.icon("link"), tr("Link With"))
                    self._fill_link_menu(link, scene)
                from sprigcast import key_lights

                if key_lights.has_lights():  # (user 2026-12-20) only for a streamer who added a light
                    from sprigcast.app.lights_window import fill_bloom_menu

                    fill_bloom_menu(menu.addMenu(tt("Lights")), scene.id, self)
            else:
                part = self.collection.main_part(scene)
                self._add_plugin_previews(menu, self._leaves_of(part, self.build_canvas))
                for leaf in self._leaves_of(part, self.build_canvas):  # its plugins' own entries (Snooze Next Ad)
                    self._add_plugin_entries(menu, leaf)
                # (Petal 371: one Add To, Pick Blooms… last; it keeps the sprig's name, user 2026-12-09)
                add_to = menu.addMenu(tt("Add “{value}” To", value=literal(part.name)))
                self._fill_add_to(add_to, part)
                add_to.addSeparator()
                # (user 2026-12-16; mockup 289/3b) several blooms at once, ticked in one list
                add_to.addAction(tt("Pick Blooms…")).triggered.connect(
                    lambda _=False, pid=part.id: QTimer.singleShot(0, self, lambda: self._pick_blooms_for(pid)))
                self._fill_used_in(menu.addMenu(tt("Used In")), part)  # (Petal README 13 rclib)
                menu.addSeparator()
                states = menu.addAction(tt("Live states…") + (f"  ({len(part.states)})" if part.states else ""))
                states.setToolTip(tr("Looks for this {PART} that you switch between in Live, like “Alert showing”", PART=PART))
                states.triggered.connect(lambda _=False, pid=part.id: self._edit_states(pid))
                on_top = menu.addAction(tt("Overlay"))
                on_top.setCheckable(True)
                on_top.setChecked(self.collection.overlay == part.id)
                on_top.setToolTip(tr("Draw this {PART} on top of every {SHOW}", PART=PART, SHOW=SHOW))
                on_top.triggered.connect(lambda on, pid=part.id: self._set_overlay(pid if on else None))
                self._fill_move_menu(menu.addMenu(tt("Move to Folder")), part)
                menu.addSeparator()
                # (user 2026-12-09) a sprig's layout for the other canvas can become a sprig of its own
                for shape in self.collection.shapes(part)[1:]:
                    split = menu.addAction(tt("Split {value} Into Its Own Sprig", value=shape.canvas.title()))
                    split.setToolTip(tr("Makes “{name} ({side})” its own {PART}; the {side} {SHOWS} use it",
                                        name=part.name, side=shape.canvas.title(), PART=PART, SHOWS=SHOWS))
                    split.triggered.connect(lambda _=False, sid=shape.id: self._split_shape(sid))
                    menu.addSeparator()
            self._projector_menu(menu, "bloom", scene.id)
            menu.addSeparator()
            from sprigcast.app.menu_look import NOTE, danger

            # (Petal README 13 rclib) Delete in red, saying how many blooms lose the sprig
            gone = danger(menu.addAction(tt("Delete")))
            if scene.kind != "show":
                uses = len(self.collection.part_uses(self.collection.main_part(scene).id))
                if uses:
                    gone.setProperty(NOTE, tt("In {count} {value}", count=uses, value=cap(SHOW if uses == 1 else SHOWS)))
                    gone.setToolTip(tr("It leaves the {count} {SHOWS} it's in", count=uses, SHOWS=SHOWS))
            gone.triggered.connect(self._remove_scene)
            menu.addSeparator()
        new = menu.addMenu(tt("New"))
        new.addAction(cap(SHOW)).triggered.connect(lambda: self._add_scene())
        new.addSeparator()
        new.addAction(cap(PART)).triggered.connect(lambda: self._add_part())
        new.addAction(tt("{value} folder", value=cap(PART))).triggered.connect(lambda: self._add_folder(holds="part"))
        from sprigcast.app.menu_look import group_rows

        group_rows(menu, ((tr("Set Up"), (tr("Rename"), tr("Preview"))),
                          (tr("Where It's Used"), ("Add “", tr("Used In"))),
                          (tr("Looks"), (tr("Live states"), tr("Overlay"), tr("Link With"), tr("Lights"))),
                          (tr("Organize"), (tr("Move to Folder"), tr("Split"))),
                          (tr("More"), (tr("Projector"),))))
        theme.ui_burst()  # (as modal() does: a menu coming up builds its window)
        menu.exec(self.scene_tree.viewport().mapToGlobal(pos))
        menu.deleteLater()

    # Sounds in Build's library --------------------------------------------------------

    def _fill_sound_menu(self, menu: QMenu, source_id: str, live: bool = False) -> None:
        """A sound's right-click menu, on Build's strips and Live's card (Petal's 0.7 mockup, user OK 2026-12-22): its mute
        and Monitor on top, its windows, its type and where it plays by name, Keep On Live, then Remove in red. live: only
        what you'd touch mid-show (user 2026-12-22: Live shows sound, with no editing there)."""
        from sprigcast.app import sound_menu
        from sprigcast.app.menu_look import V1Menu, danger, line_icon
        from sprigcast.app.sound_strips import group_colour

        config = next((c for c in self.collection.sources if c.id == source_id), None)
        if config is None:
            return
        sound = self._sound_item(config)
        menu.setToolTipsVisible(True)
        # Windows open once the menu has closed: one opened inside the menu's own loop showed Windows' UI Automation
        # an empty pane (PC 2026-11-21: the Filters window had no parts, and + Add filter listed nothing).
        later = lambda f: QTimer.singleShot(0, self, f)  # noqa: E731
        sound_menu.add_top(menu, sound, lambda changes: self._build_tune_changed(source_id, changes))
        menu.addSeparator()
        if live:
            self._add_keep_on_live(menu, sound)
            return
        menu.addAction(line_icon("gear"), tt("Settings…")).triggered.connect(
            lambda _=False: later(lambda: self._select_sound(source_id)))
        menu.addAction(line_icon("tune"), tt("Filters…")).triggered.connect(
            lambda _=False: later(lambda: self._open_filters(source_id, "audio")))
        menu.addAction(line_icon("pencil"), tt("Rename…")).triggered.connect(
            lambda _=False: later(lambda: self._rename_sound(source_id)))
        kinds = V1Menu(f"{tt('Type')}: {tt(sound.group)}".replace("&", "&&"), menu)
        kinds.setIcon(_dot(group_colour(sound.group), 12))
        menu.addMenu(kinds)
        self._fill_type_menu(kinds, source_id)
        blooms = self.collection.sound_blooms(config)
        where = tt("Every Bloom") if not blooms else self.collection.scene(blooms[0]).name if len(blooms) == 1 else \
            tr("{n} Blooms", n=len(blooms))
        if len(where) > 24:
            where = where[:23].rstrip() + "…"
        plays = menu.addAction(line_icon("bloom"), f"{tt('Plays In')}: {where}…".replace("&", "&&").replace("……", "…"))
        plays.setToolTip(self._sound_plays_in(source_id))
        plays.triggered.connect(lambda _=False: later(lambda: self._plays_in_popup(source_id)))
        if config.kind == "media":
            playback = V1Menu(tt("Playback"), menu)
            playback.setIcon(line_icon("clock"))
            menu.addMenu(playback)
            self._fill_media_menu(playback, source_id)
        self._add_keep_on_live(menu, sound)
        menu.addSeparator()
        remove = danger(menu.addAction(tt("Remove")))
        placed = [s for s in self.collection.scenes if any(i.source == source_id for i in s.items)]
        if placed:
            remove.setEnabled(False)
            remove.setToolTip(tr("It's in {value}: remove it there", value=self._names(placed)))
        else:
            remove.triggered.connect(lambda _=False: self._remove_sound(source_id))
        from sprigcast.app.menu_look import group_rows

        group_rows(menu, ((tr("Set Up"), (tr("Settings"), tr("Filters"), tr("Rename"))),
                          (tr("Where It Plays"), (tr("Type"), tr("Plays In"), tr("Playback"), tr("Keep")))))

    def _add_keep_on_live(self, menu: QMenu, sound: Sound) -> None:
        from sprigcast.app import sound_menu

        card = getattr(getattr(self, "live_side", None), "sound", None)
        if card is None:
            return
        group = type_of(sound.group)
        sound_menu.add_switch(menu, "pack:pin", tr("Keep {type} On Live", type=tt(group)), group in card.main_types(),
                              lambda on: card.set_main(group, on),
                              tr("Shown on the Live screen even when quiet. Off: it waits under More."))

    def _fill_type_menu(self, menu: QMenu, source_id: str) -> None:
        """Put a sound in one of your types (the Sound card's groups and Build's Type filter), or a new one."""
        now = self._sound_item(self.collection.source(source_id)).group
        from sprigcast.app.sound_strips import group_colour

        for group in GROUPS:
            action = menu.addAction(_dot(group_colour(group), 12), tt(group))  # (mockup 40) its color dot
            action.setCheckable(True)
            action.setChecked(group == now)
            action.triggered.connect(lambda _=False, g=group: self._build_tune_changed(source_id, {"group": g}))
        menu.addSeparator()
        # After the menu has closed: a window opened from inside a closing menu could swallow the click.
        menu.addAction(tt("Types…")).triggered.connect(
            lambda _=False: QTimer.singleShot(0, self, lambda: self._edit_sound_type(now)))

    def _edit_sound_type(self, name: str | None = None, add: bool = False) -> None:
        """The Types pop-up (Petal's sound types v1, user OK 2026-12-02), opened on `name` (or the first type), with
        a new type's box ready when `add`. Every sound's type is saved by name afterwards, so a renamed or removed
        type takes its sounds along."""
        from sprigcast.app.sound_type_dialog import SoundTypeDialog

        audio = self.collection.audio
        use_types(audio.sound_types)
        sounds = sorted((s for s in self.collection.sources if self._has_sound(s)), key=lambda s: s.name.lower())
        now = {s.id: self._sound_item(s).group for s in sounds}
        homes = {s.id: sound_home(s.name, s.kind) for s in sounds}
        dialog = SoundTypeDialog(audio.sound_types, [(s.id, s.name, now[s.id], s.kind) for s in sounds], name,
                                 self, homes=homes, add=add)
        if not modal(dialog):
            return
        types, moves = dialog.result_types()
        audio.sound_types = types
        use_types(types)
        for source in sounds:
            source.settings = {**source.settings, "group": moves.get(source.id, now[source.id])}
        strips = getattr(self, "sound_strips", None)
        if strips is not None and strips.type_shown:
            shown = dialog.renamed.get(strips.type_shown, strips.type_shown)
            strips._pick_type(shown if shown in [t["name"] for t in types] else "")  # follow a rename
        self._changed()
        self._refresh_audio()

    def _set_sound_blooms(self, source_id: str, blooms: list[str]) -> None:
        config = self.collection.source(source_id)
        order = [b.id for b in self.collection.bloom_choices()]
        settings = {k: v for k, v in config.settings.items() if k != "blooms"}
        if blooms and set(blooms) != set(order):  # every bloom ticked is the same as Every bloom
            settings["blooms"] = sorted(blooms, key=order.index)
        config.settings = settings
        self._changed()
        self._refresh_scenes()
        self._refresh_audio()
        if self.selected_sound_id == source_id:
            self._open_build_sound(source_id)


    def _plays_in_tag(self, config) -> str:
        """The quiet words on a sound's row: nothing for every bloom, else the bloom or how many."""
        blooms = self.collection.sound_blooms(config)
        if not blooms:
            return ""
        return self.collection.scene(blooms[0]).name if len(blooms) == 1 else f"{len(blooms)} {SHOWS}"

    @staticmethod
    def _names(scenes) -> str:
        names = [s.name for s in scenes]
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]

    def _select_sound(self, source_id: str) -> None:
        """Right-click → Settings…: the sound's settings pop-up."""
        self._open_sound_pop(source_id)

    def _rename_sound(self, source_id: str) -> None:
        """(user 2026-12-03 "change all in place") the name turns into a text box where it is: at the top of the
        sound's open pop-up, else on its strip; the small Rename window only when neither is showing."""
        config = self.collection.source(source_id)
        if config is None:
            return
        side = getattr(getattr(self, "live_side", None), "sound", None)
        for pop in (getattr(self, "_sound_pop", None), getattr(side, "pop", None)):
            if pop is not None and pop.isVisible() and hasattr(pop, "rename_here"):
                pop.rename_here(lambda name: self._set_sound_name(source_id, name))
                return
        strip = getattr(getattr(self, "sound_strips", None), "strips", {}).get(source_id)
        if strip is not None and strip.isVisible() and strip.on_rename is not None:
            strip.start_rename()
            return
        name, ok = popups.ask_text(self, tr("Rename sound"), tr("Name"), config.name, "Rename")
        if ok:
            self._set_sound_name(source_id, name)

    def _set_sound_name(self, source_id: str, name: str) -> None:
        """A sound's new name (Rename… or double-clicking its strip's name). Only the sound changes: its id stays,
        so apps that use it through the Control API by id keep working."""
        config = self.collection.source(source_id)
        if config is not None and name.strip() and name.strip() != config.name:
            config.name = self._free_name(name, "leaf", config)
            self._changed()
            self._refresh_scenes()
            self._refresh_audio()
            if self.selected_sound_id == source_id:
                self._open_build_sound(source_id)

    def _remove_sound(self, source_id: str) -> None:
        """Remove a sound that isn't placed in any bloom (a mic, desktop or app sound, a sound file)."""
        if self.selected_sound_id == source_id:
            self._close_build_sound(refresh=False)
        audio = self.collection.audio
        if audio.global_sources is not None and source_id in audio.global_sources:
            audio.global_sources = [i for i in audio.global_sources if i != source_id]
        elif audio.global_sources is None and source_id in self.collection.global_device_ids():
            audio.global_sources = [i for i in self.collection.global_device_ids() if i != source_id]
        self.collection.remove_source_if_unused(source_id, sounds_too=True)
        self._changed()
        self._refresh_scenes()
        self._refresh_audio()

    # Folders -------------------------------------------------------------------------

    def _folder_menu(self, menu: QMenu, folder) -> None:
        sprigs = folder.holds == "part"
        add = self._add_part if sprigs else self._add_scene
        menu.addAction(tt("New {KIND} Here…", KIND=PART if sprigs else SHOW)).triggered.connect(
            lambda: (setattr(self, "selected_folder_id", folder.id), add()))
        menu.addSeparator()
        if not sprigs:
            live = menu.addAction(tt("Show in Live"))
            live.setCheckable(True)
            live.setChecked(folder.live)
            live.setToolTip(tr("Its {SHOWS} become the buttons in Live mode", SHOWS=SHOWS))
            live.toggled.connect(lambda on: self._set_folder_live(folder.id, on))
        menu.addAction(tt("Rename…")).triggered.connect(lambda: self._rename_folder(folder.id))
        if sprigs:  # user, 2026-11-20: "organize your sprig folders in alphabetic order either a-z or z-a"
            menu.addSeparator()
            menu.addAction(tt("Sort A–Z")).triggered.connect(lambda: self._sort_folder(folder.id, False))
            menu.addAction(tt("Sort Z–A")).triggered.connect(lambda: self._sort_folder(folder.id, True))
        menu.addSeparator()
        menu.addAction(colour_row(menu, folder.colour, lambda c: self._recolour_folder(folder.id, c)))
        menu.addAction(tt("Fold All Folders")).triggered.connect(self._fold_all_folders)  # (Petal README 13)
        menu.addSeparator()
        from sprigcast.app.menu_look import NOTE, danger

        remove = danger(menu.addAction(tt("Delete Folder")))
        remove.setProperty(NOTE, tt("Keeps Its {value}", value=cap(PARTS if sprigs else SHOWS)))
        remove.setToolTip(tr("Its {value} stay, out of the folder", value=PARTS if sprigs else SHOWS))
        remove.triggered.connect(lambda: self._remove_folder(folder.id))

    def _fold_all_folders(self) -> None:
        """Every folder in the list folded, so a long list reads as its folders alone."""
        tree = self.scene_tree
        for i in range(tree.topLevelItemCount()):
            top = tree.topLevelItem(i)
            stack = [top]
            while stack:
                item = stack.pop()
                if item.data(0, ROLE_FOLDER):
                    item.setExpanded(False)
                stack.extend(item.child(k) for k in range(item.childCount()))

    def _fill_move_menu(self, menu: QMenu, scene: Scene) -> None:
        # (Petal, build 16 row 26) every row a dot or a line icon: No Folder an empty dot, New Folder a plus
        loose = menu.addAction(_dot(theme.MUTED, 14), tt("No folder"))
        loose.setCheckable(True)
        loose.setChecked(scene.folder is None)
        loose.triggered.connect(lambda: self._move_to_folder(scene.id, None))
        folders = self.collection.part_folders() if scene.kind == "part" else self.collection.folders_for(scene.canvas)
        if folders:
            menu.addSeparator()
        for folder in folders:
            action = menu.addAction(_dot(folder.colour, 14), literal(folder.name))
            action.setCheckable(True)
            action.setChecked(scene.folder == folder.id)
            action.triggered.connect(lambda _=False, fid=folder.id: self._move_to_folder(scene.id, fid))
        menu.addSeparator()
        menu.addAction(line_icon("add"), tt("New folder…")).triggered.connect(
            lambda: self._add_folder(move=scene.id, holds=scene.kind))

    def _add_folder(self, move: str | None = None, holds: str = "show") -> None:
        example = "Browser Scenes" if holds == "part" else f"Main {cap(SHOWS)}"
        title = f"New {PART} folder" if holds == "part" else "New folder"
        name, ok = popups.ask_text(self, tr(title), tr("Folder name"), primary="Add", placeholder=example)
        if not ok or not name.strip():
            return
        folder = self.collection.add_folder(self.build_canvas, name.strip(), holds=holds)
        self.selected_folder_id = folder.id
        if move is not None:
            self.collection.scene(move).folder = folder.id
        else:
            self.selected_scene_id = None  # select the new folder, ready for "New bloom"
        self._changed()
        self._refresh_scenes()
        self._refresh_sources()

    def _rename_folder(self, folder_id: str) -> None:
        folder = self.collection.folder(folder_id)

        def keep(name: str) -> None:
            if name.strip():
                folder.name = name.strip()
                self._changed()
                self._refresh_scenes()

        if self._rename_row(ROLE_FOLDER, folder_id, folder.name, keep):  # (user 2026-12-03) on its own row
            return
        name, ok = popups.ask_text(self, tr("Rename folder"), tr("Folder name"), folder.name, "Rename")
        if ok:
            keep(name)

    def _set_folder_live(self, folder_id: str, on: bool) -> None:
        self.collection.folder(folder_id).live = on
        self._changed()
        self._refresh_scenes()

    def _pick_folder_colour(self, folder_id: str, at) -> None:
        """Click a folder's dot: a small palette to recolour it."""
        menu = V1Menu("", self)
        menu.addAction(colour_row(menu, self.collection.folder(folder_id).colour,
                                  lambda c: self._recolour_folder(folder_id, c)))
        theme.ui_burst()  # (as modal() does: a menu coming up builds its window)
        menu.exec(at)
        menu.deleteLater()  # a new menu each time: kept, each held a window handle for good

    def _sort_folder(self, folder_id: str, backwards: bool = False) -> None:
        """A folder's contents in name order (A–Z, or Z–A). They keep the places they held among all scenes, so
        other lists stay put. Numbers count as numbers: "Chat 2" comes before "Chat 10", and a leading emoji or
        symbol is skipped: "🟣 Elgato" sorts under E."""
        from sprigcast.app.names import sort_key

        scenes = self.collection.scenes
        slots = [i for i, sc in enumerate(scenes) if sc.folder == folder_id]
        ordered = sorted((scenes[i] for i in slots), key=lambda sc: sort_key(sc.name), reverse=backwards)
        if [scenes[i].id for i in slots] == [sc.id for sc in ordered]:
            return  # in that order already: nothing to save or undo
        for slot, scene in zip(slots, ordered, strict=True):
            scenes[slot] = scene
        self._changed()
        self._refresh_scenes()

    def _recolour_folder(self, folder_id: str, colour: str) -> None:
        self.collection.folder(folder_id).colour = colour
        self._changed()
        self._refresh_scenes()

    def _remove_folder(self, folder_id: str) -> None:
        self.collection.remove_folder(folder_id)
        if self.selected_folder_id == folder_id:
            self.selected_folder_id = None
        self._changed()
        self._refresh_scenes()

    def _move_to_folder(self, scene_id: str, folder_id: str | None) -> None:
        self.collection.scene(scene_id).folder = folder_id
        self.selected_folder_id = folder_id
        self._changed()
        self._refresh_scenes()

    def _reorder_blooms(self, ids: list[str]) -> None:
        """Live's Edit: one list's blooms in a new order. They keep the places they held among all scenes,
        so other lists stay put; what's on air doesn't change, and 1-9 follow the new order."""
        scenes = self.collection.scenes
        slots = sorted(i for i, s in enumerate(scenes) if s.id in ids)
        if len(slots) != len(ids):
            return  # a bloom went meanwhile
        by_id = {s.id: s for s in scenes}
        for slot, scene_id in zip(slots, ids):
            scenes[slot] = by_id[scene_id]
        self._changed()
        self._refresh_scenes()

    def _move_scene(self, scene_id: str, step: int) -> None:
        """Swap with the neighbour in the same list (same canvas and folder)."""
        scenes = self.collection.scenes
        scene = self.collection.scene(scene_id)
        group = [i for i, s in enumerate(scenes)
                 if s.kind == "show" and s.canvas == scene.canvas and s.folder == scene.folder]
        at = group.index(scenes.index(scene))
        if not 0 <= at + step < len(group):
            return
        i, j = group[at], group[at + step]
        scenes[i], scenes[j] = scenes[j], scenes[i]
        self._changed()
        self._refresh_scenes()

    def _scenes_dropped(self) -> None:
        """Read the order, folders and folder order back from the library after a drag. Anything odd is undone."""
        def read(heading_key: str) -> tuple[list[tuple[str, str | None]], list[str]] | None:
            top = next((self.scene_tree.topLevelItem(i) for i in range(self.scene_tree.topLevelItemCount())
                        if self.scene_tree.topLevelItem(i).data(0, ROLE_FOLDER) == heading_key), None)
            placed: list[tuple[str, str | None]] = []
            folder_order: list[str] = []
            if top is None:
                return placed, folder_order
            def kids_ok(row) -> bool:  # a bloom holds only its own sprig rows (the open one)
                return all(row.child(k).data(0, ROLE_ROW) in ("item", "add") for k in range(row.childCount()))

            for i in range(top.childCount()):
                row = top.child(i)
                if row.data(0, ROLE_ROW) in ("item", "inner", "add"):
                    return None  # a bloom's sprig dragged out of it
                if row.data(0, ROLE_ID):
                    if not kids_ok(row):
                        return None  # dropped onto a bloom or sprig
                    placed.append((row.data(0, ROLE_ID), None))
                elif row.data(0, ROLE_FOLDER):
                    folder_id = row.data(0, ROLE_FOLDER)
                    folder_order.append(folder_id)
                    for j in range(row.childCount()):
                        child = row.child(j)
                        if not child.data(0, ROLE_ID) or child.data(0, ROLE_ROW) != "bloom" and \
                                child.data(0, ROLE_ROW) != "sprig" or not kids_ok(child):
                            return None  # a folder in a folder, or something dropped onto a row
                        placed.append((child.data(0, ROLE_ID), folder_id))
            return placed, folder_order

        # What the library listed: this shape's blooms and sprigs only (#623). Checked against everything, a
        # sprig or sprig folder of the other shape made every drop look wrong and it was put back (PC, 2026-11-20).
        bloom_groups = self.collection.grouped_scenes(self.build_canvas)
        sprig_groups = self._listed_sprigs()
        shows = [s for _f, group in bloom_groups for s in group]
        parts = [p for _f, group in sprig_groups for p in group]
        show_folders = [f.id for f, _g in bloom_groups if f is not None]
        part_folders = [f.id for f, _g in sprig_groups if f is not None]
        got_shows, got_parts = read(""), read(PART_ROOT)
        if (got_shows is None or got_parts is None
                or sorted(sid for sid, _ in got_shows[0]) != sorted(s.id for s in shows)
                or sorted(pid for pid, _ in got_parts[0]) != sorted(p.id for p in parts)
                or sorted(got_shows[1]) != sorted(show_folders) or sorted(got_parts[1]) != sorted(part_folders)):
            self._refresh_scenes()  # dropped somewhere it can't go (a bloom among sprigs, onto a row): put it back
            return
        for group, placed in ((shows, got_shows[0]), (parts, got_parts[0])):
            slots = [i for i, s in enumerate(self.collection.scenes) if s in group]
            by_id = {s.id: s for s in group}
            for slot, (scene_id, folder_id) in zip(slots, placed, strict=True):
                scene = by_id[scene_id]
                scene.folder = folder_id
                self.collection.scenes[slot] = scene
        self.collection.mirror_order(self.build_canvas)  # the other shape's twins line up the same way
        for order in (got_shows[1], got_parts[1]):  # folders keep their new order, in the slots they had
            folders = self.collection.folders
            slots = [i for i, f in enumerate(folders) if f.id in order]
            by_id = {f.id: f for f in folders}
            for slot, folder_id in zip(slots, order, strict=True):
                folders[slot] = by_id[folder_id]
        self._changed()
        self._refresh_scenes()
        self.live_panel.show_scenes(self.collection)

    def _restack(self, bloom_id: str, placed: str, ids: list) -> None:
        """Sprigs dragged into a new order (top = front): a bloom's own, or the things in one of its groups. A lock
        keeps a sprig's place on the canvas, not its place in the list, so locked ones move here too."""
        scene = next((s for s in self.collection.scenes if s.id == bloom_id), None)
        if scene is not None and placed:
            config = next((c for c in self.collection.sources if c.id == placed), None)
            scene = self._group_inside(config, scene.canvas)
        now = [i.source for i in reversed(scene.items)] if scene is not None else []
        shown = set(ids)
        if ids == [i for i in now if i in shown] or len(shown) != len(ids) or len(set(now)) != len(now) \
                or not shown <= set(now):
            return
        order = iter(ids)  # (while the list is searched, the ones not shown keep their places)
        order = [next(order) if i in shown else i for i in now]
        by_source = {i.source: i for i in scene.items}
        scene.items = [by_source[i] for i in reversed(order)]
        self._changed()
        self._refresh_sources()
        self._refresh_scenes()
        self._refresh_previews()

    def _folder_expanded(self, item: QTreeWidgetItem, expanded: bool) -> None:
        # (user 2026-12-28, build 6) a folded group kept its open card's foot: a cut-off sliver under it. The tree
        # keeps each row's height until told, so the feet and gaps are measured again once it has folded.
        QTimer.singleShot(0, self.scene_tree, self.scene_tree.doItemsLayout)
        folder = self.collection.find_folder(item.data(0, ROLE_FOLDER))
        if self._updating or folder is None:
            return
        folder.collapsed = not expanded
        self._changed()

    def _rename_selected(self) -> None:
        """F2 (user 2026-11-25): renames what's picked where you are. In the library, the bloom, sprig or folder;
        anywhere else in Build, the leaf."""
        from PySide6.QtWidgets import QApplication

        tree = self.scene_tree
        focus = QApplication.focusWidget()
        if focus is not None and (focus is tree or tree.isAncestorOf(focus)):
            row = tree.currentItem()
            if row is None or not row.isSelected():  # (the list is built again after a pick: the picked sprig then)
                row = next((r for r in tree.selectedItems() if r.data(0, ROLE_ROW) in ("item", "inner")), row)
            kind = row.data(0, ROLE_ROW) if row is not None else None
            if kind in ("bloom", "sprig"):
                self._rename_bloom(row.data(0, ROLE_ID))
            elif kind == "folder":
                self._rename_folder(row.data(0, ROLE_FOLDER))
            elif kind in ("item", "inner"):  # (Dew, build 6) a bloom's sprig or a group's thing: F2, right-click Rename
                self._rename_tree_thing(row)
            return
        self._rename_item()

    def _rename_tree_thing(self, row: QTreeWidgetItem) -> None:
        """Rename a sprig (or a group's thing) on its own row in the list; the old Inside list it used is hidden."""
        key = self._tree_row_key(row)
        if self._focus_tree_row(key) is None:
            return
        config = self.collection.source(key[2])
        if config is None:
            return

        def keep(name: str) -> None:
            if name.strip() and name.strip() != config.name and not self._same_sprig(config, name):
                if self._name_one_sprig(config, name):
                    return
                config.name = self._free_name(name, "leaf", config)
                self._changed()
                self._refresh_sources(keep_row=self.source_list.currentRow())
                self._refresh_kids()

        if not self._rename_row(ROLE_ID, key[2], config.name, keep):
            name, ok = popups.ask_text(self, tr("Rename"), tr("Name"), config.name, "Rename")
            if ok:
                keep(name)

    def _rename_item(self) -> None:
        item = self._item()
        if item is None:
            return
        config = self.collection.source(item.source)
        listed = next((r for r in self.scene_tree.selectedItems() if r.data(0, ROLE_ROW) in ("item", "inner")), None)
        if listed is not None and self.scene_tree.isVisible():  # on its own row in the Blooms list, as F2 does
            self._rename_tree_thing(listed)
            return

        def keep(name: str) -> None:
            if name.strip() and name.strip() != config.name and not self._same_sprig(config, name):
                if self._name_one_sprig(config, name):
                    return
                config.name = self._free_name(name, "leaf", config)
                self._changed()
                self._refresh_sources(keep_row=self.source_list.currentRow())

        rows = self.source_list
        row = rows.currentItem()
        if rows.isVisible() and row is not None:  # (user 2026-12-03) on its own row in Inside, no pop-up
            from PySide6.QtCore import QRect

            from sprigcast.app.build_stage import EYE_W, ICON, row_top_height
            from sprigcast.app.inline_rename import rename_in_place

            rows.scrollToItem(row)
            rect = rows.visualItemRect(row)
            if not rect.isEmpty():
                high = row_top_height(rect.width(), rows.indexFromItem(row), rows.font())
                rename_in_place(rows, QRect(rect.x(), rect.y(), rect.width(), high), EYE_W + ICON + 8, config.name,
                                keep)
                return
        name, ok = popups.ask_text(self, tt("Rename {KIND}", KIND=cap(PART)), tr("Name"), config.name, "Rename")
        if ok:
            keep(name)


    def _build_properties_dock(self) -> None:
        """Build's inspector (right column): the selected thing's name, where it sits, its look,
        and which shapes show it."""
        from sprigcast.app.sound_card import TunePage

        self.build_tune = TunePage(self._build_tune_changed, lambda sid: self._open_filters(sid, "audio"),
                                   self._close_build_sound, self._change_sound_source,
                                   on_blooms=lambda _sid: self._plays_in_popup())
        # In a scroll area: the titled sections are taller than a short window (a 768 px laptop screen).
        tune_scroll = QScrollArea()
        tune_scroll.setWidgetResizable(True)
        tune_scroll.setFrameShape(QFrame.Shape.NoFrame)
        tune_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tune_scroll.setStyleSheet(theme.CLEAR_SCROLL)
        tune_holder = QWidget()
        tune_col = QVBoxLayout(tune_holder)
        tune_col.setContentsMargins(0, 0, 6, 0)  # room for the scroll bar
        tune_col.addWidget(self.build_tune)
        tune_col.addStretch(1)
        tune_scroll.setWidget(tune_holder)
        self.build_tune_scroll = tune_scroll
        self.build_stage.sound_slot.addWidget(tune_scroll, 1)
        right = self.build_stage.right
        panel = QWidget()
        panel.setObjectName("inspRows")
        # (Petal BUILD3-SPEC, user 12-29 "looks good") one card: the name on top, its sections under banners, scrolling
        panel.setStyleSheet(theme.SOFT_FIELD_STYLE + "#inspRows { background: transparent; }")
        col = QVBoxLayout(panel)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        self.prop_sections: list[QWidget] = []  # hidden while nothing is selected
        self.prop_section_toggles: dict[str, tuple[QPushButton, QWidget]] = {}

        from sprigcast.app.inspector_fields import (
            BAR_ROOM,
            CARD_PAD,
            HEAD_H,
            InspCard,
            NumberField,
            PropHead,
            SideScroll,
            align_row,
            bar_button,
            card_label,
            field_pick,
            go_button,
            link_button,
            strip_style,
        )

        # the picked thing's own rows first (its main pick, where it shows, Filters, its Settings), then Place (Fit on
        # its banner) and Crop (Uncrop on its banner). No tabs, no Look or Device sections.
        self.leaf_card = InspCard("", banner=False)
        self.place_card = InspCard(tt("Place||spot"))
        self.crop_card = InspCard(tt("Crop"))
        self.prop_sections += [self.leaf_card, self.place_card, self.crop_card]
        self.bloom_card = InspCard("", banner=False)  # a bloom picked, or nothing: the open bloom's own switches

        self._prop_extras = QWidget()  # a problem, a plugin's word, Open Group: over the rows, only when there is one
        top = QVBoxLayout(self._prop_extras)
        top.setSpacing(8)
        top.setContentsMargins(CARD_PAD, 10, CARD_PAD, 10)
        from sprigcast.app.card import ShrinkEdit

        self.prop_name = ShrinkEdit(16, 13)  # a long name draws smaller rather than being cut
        self.prop_name.setPlaceholderText(tr("Pick something to change it"))
        self.prop_name.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: none; border-radius: 6px; padding: 0px;"
            f" margin: 0px; min-height: 21px; max-height: 21px; color: {theme.TEXT_BRIGHT}; }}"
            f" QLineEdit:focus {{ background: {theme.FIELD}; }}")
        self.prop_name.editingFinished.connect(self._on_name_edited)
        # (V1 mockup 10) Also in Vertical: the same leaf in the other shape's twin (a linked bloom, or the sprig's
        # layout for that shape).
        self.prop_also = QPushButton("")
        # (Petal's lighter inspector) a pick in the field look: it says where this leaf shows, it isn't a job
        self.prop_also.setStyleSheet(
            f"QPushButton {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 8px;"
            f" padding: 0px 12px; min-height: 28px; max-height: 28px; color: {theme.TEXT_BRIGHT}; font-weight: 700;"
            f" font-size: 13px; text-align: left; }} QPushButton:hover {{ border-color: {theme.EDGE_STRONG}; }}" + theme.menu_arrow_style()
            + "QPushButton { padding-left: 12px; }")
        self.prop_also.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prop_also_menu = V1Menu("", self)
        self.prop_also_menu.aboutToShow.connect(self._fill_also_menu)
        self.prop_also.setMenu(self.prop_also_menu)
        self.prop_also.hide()
        # (user 2026-12-29) a sprig on the vertical side linked with a horizontal one: one sprig, its own place here
        self.prop_link = QPushButton("")
        self.prop_link.setStyleSheet(self.prop_also.styleSheet())
        self.prop_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prop_link_menu = V1Menu("", self)
        self.prop_link_menu.aboutToShow.connect(self._fill_sprig_link_menu)
        self.prop_link.setMenu(self.prop_link_menu)
        self.prop_link.hide()
        from sprigcast.app.live_stage import Elided

        self.prop_status = Elided("")  # how it's doing, after its kind ("Camera · 1080p120 → 720p30")
        self.prop_head = PropHead(self.prop_name, self.prop_status)
        self.prop_head.hide()
        self._prop_head_h = HEAD_H
        right.addWidget(self.prop_head)
        # A problem, said plainly, with the one button that fixes it.
        self.prop_problem = QFrame()
        self.prop_problem.setObjectName("propProblem")
        self.prop_problem.setStyleSheet(f"#propProblem {{ background: {theme.CARD}; border-radius: 14px; }}")
        problem_box = QVBoxLayout(self.prop_problem)
        problem_box.setContentsMargins(12, 10, 12, 10)
        problem_box.setSpacing(8)
        self.prop_problem_text = QLabel()
        self.prop_problem_text.setWordWrap(True)
        self.prop_problem_text.setStyleSheet(f"color: {theme.WARN};")
        problem_box.addWidget(self.prop_problem_text)
        self.prop_fix = QPushButton(tt("Fix"))
        self.prop_fix.setStyleSheet(theme.SMALL_PILL_STYLE)
        self.prop_fix.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prop_fix.clicked.connect(self._fix_problem)
        problem_box.addWidget(self.prop_fix, 0, Qt.AlignmentFlag.AlignLeft)
        self.prop_problem.hide()
        top.addWidget(self.prop_problem)
        # A plugin's own word on how it's doing ("Off air: walkers come while live."): an info note, not a problem
        self.prop_note = QFrame()
        self.prop_note.setObjectName("propNote")
        self.prop_note.setStyleSheet(f"#propNote {{ background: {theme.CARD}; border: 1px solid {theme.EDGE};"
                                     " border-radius: 14px; }")
        note_row = QHBoxLayout(self.prop_note)
        note_row.setContentsMargins(12, 10, 12, 10)
        note_row.setSpacing(10)
        note_icon = QLabel()
        note_icon.setPixmap(icons.tile_icon("info", "blue", 22).pixmap(22, 22))
        note_icon.setStyleSheet("background: transparent;")
        note_row.addWidget(note_icon, 0, Qt.AlignmentFlag.AlignTop)
        self.prop_note_text = QLabel()
        self.prop_note_text.setWordWrap(True)
        self.prop_note_text.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        note_row.addWidget(self.prop_note_text, 1)
        self.prop_note.hide()
        top.addWidget(self.prop_note)
        # A camera another app makes (Camera Hub, OBS...): the real one is much lighter on the GPU.
        self.prop_vcam = QFrame()
        self.prop_vcam.setObjectName("propVcam")
        self.prop_vcam.setStyleSheet(f"#propVcam {{ background: {theme.SELECT_BG}; border-radius: 16px; }}"
                                     f"QLabel {{ color: {theme.SELECT_TEXT}; background: transparent; }}")
        vcam_box = QVBoxLayout(self.prop_vcam)
        vcam_box.setContentsMargins(14, 12, 12, 12)
        vcam_box.setSpacing(10)
        vcam_text = QLabel(tr("Virtual cameras use extra GPU. Your real camera is much lighter."))
        vcam_text.setWordWrap(True)
        vcam_box.addWidget(vcam_text)
        vcam_row = QHBoxLayout()
        vcam_row.setSpacing(8)
        self.prop_vcam_use = QPushButton(tt("Use the real camera"))
        self.prop_vcam_use.setStyleSheet(theme.PRIMARY_STYLE + "QPushButton { border-radius: 15px; padding: 7px 14px; }")
        self.prop_vcam_use.clicked.connect(self._use_real_camera)
        vcam_hide = QPushButton(tt("Hide"))
        vcam_hide.setStyleSheet(theme.LINK_STYLE + f"QPushButton {{ color: {theme.SELECT_TEXT}; }}")
        vcam_hide.clicked.connect(self._hide_vcam_tip)
        for button in (self.prop_vcam_use, vcam_hide):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            vcam_row.addWidget(button)
        vcam_row.addStretch(1)
        vcam_box.addLayout(vcam_row)
        self.prop_vcam.hide()
        top.addWidget(self.prop_vcam)
        from sprigcast.app.inspector_fields import UsedIn

        self.prop_used_in = UsedIn(self._jump_to_bloom, word=SHOW)
        from sprigcast.app.empty import EmptyState

        self.prop_empty = EmptyState(tr("Click something on the canvas or in the list to move it, change its look, "
                                     "or see which shapes show it."), scale=0.8)
        col.addWidget(self.prop_empty)
        col.addWidget(self._prop_extras)
        col.addWidget(self.bloom_card)
        col.addWidget(self.leaf_card)
        col.addWidget(self.place_card)
        col.addWidget(self.crop_card)

        from sprigcast.app.pin_grid import PinGrid
        from sprigcast.app.starter import combo_style

        self.spin: dict[str, QDoubleSpinBox] = {}

        def field(key: str, letter: str, low: float, high: float, decimals: int = 0, unit: str = "") -> NumberField:
            made = NumberField("", low, high, decimals, "", lambda value, k=key: self._on_transform_edited(k, value),
                               prefix=letter, unit=unit)
            self.spin[key] = made.box
            return made

        place = self.place_card
        self.prop_fit = bar_button("Fit", tr("Fit to canvas (Ctrl+F)"), self._fit_item)
        place.slot.addWidget(self.prop_fit, 0, Qt.AlignmentFlag.AlignVCenter)
        place.add_row("Position", field("x", "X", -20000, 20000), field("y", "Y", -20000, 20000))
        self.keep_shape = link_button(QSettings().value("edit/keep_aspect", True, type=bool), self._set_keep_shape)
        size_label = QWidget()
        size_line = QHBoxLayout(size_label)
        size_line.setContentsMargins(0, 0, 0, 0)
        size_line.setSpacing(3)
        size_label.words = card_label("Size")
        size_line.addWidget(size_label.words)
        size_line.addWidget(self.keep_shape)
        size_line.addStretch(1)
        width, height = field("w", "W", 0, 40000), field("h", "H", 0, 40000)
        for key in ("w", "h"):
            self.spin[key].setSpecialValueText("–")  # shown until the source's size is known
        place.add_row(size_label, width, height)
        keys = {"left": "Ctrl+Alt+Left", "right": "Ctrl+Alt+Right", "top": "Ctrl+Alt+Up", "bottom": "Ctrl+Alt+Down"}
        self.align_buttons = align_row(self._align_item, lambda side: tr(keys.get(side, "")))
        place.add_row("Align", self.align_buttons)
        place.add_row("Turn", field("rotation", "", -360, 360, 1, "°"))
        # (user 2026-12-06 "transforms should have the option to flip horizontal axis or vertical") a two-part
        # strip, each with its words (Petal inspector2: Sideways | Upside)
        flips = QFrame()
        flips.setObjectName("flipStrip")
        flips.setStyleSheet(strip_style("flipStrip") + f"#flipStrip QPushButton {{ color: {theme.TEXT_BRIGHT};"
                            " font-size: 12px; font-weight: 700; }")
        flips.setFixedHeight(30)
        flip_row = QHBoxLayout(flips)
        flip_row.setContentsMargins(1, 1, 1, 1)
        flip_row.setSpacing(0)
        self.flip_buttons: dict[str, QPushButton] = {}
        for axis, words, tip in (("flip_x", "Sideways", "Mirror it left to right"),
                                 ("flip_y", "Upside", "Turn it upside down")):
            button = QPushButton(tt(words))
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(28)
            button.setProperty("first", axis == "flip_x")
            button.words = tt(words)
            button.tip = tr(tip)
            button.icon_name = "flip-h" if axis == "flip_x" else "flip-v"
            button.setIcon(icons.icon(button.icon_name, theme.TEXT_BRIGHT, 15))
            button.setIconSize(QSize(15, 15))
            button.setToolTip(button.tip)
            button.setAccessibleName(tr("Flip {value}", value=button.words))
            button.toggled.connect(lambda on, a=axis: self._on_flip(a, on))
            self.flip_buttons[axis] = button
            flip_row.addWidget(button, 1)
        place.add_row("Flip", flips)
        # (user 2026-12-08 "take it outside the container and just leave it with the dots") no box around it
        self.pin_grid = PinGrid(lambda align: self._on_pin_picked("align", align), compact=True, bare=True)
        self.pin_grid.setToolTip(tr("Pin point: it turns around here"))
        self.pin_grid.setProperty("grow", False)
        place.add_row("Pin Point", self.pin_grid, None, high=48)
        from sprigcast.app.card import ElideCombo

        self.bounds_mode = ElideCombo()
        self.bounds_mode.wheelEvent = lambda event: event.ignore()  # the wheel scrolls the card, never changes the pick
        self.bounds_mode.setStyleSheet(combo_style() + f"QComboBox {{ background: {theme.FIELD};"
                                       f" border: 1px solid {theme.FIELD_EDGE}; border-radius: 8px; padding: 0px 28px 0px 10px;"
                                       f" color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: 700; min-height: 28px; max-height: 28px; }}")
        self.bounds_mode.setFixedHeight(30)
        self.bounds_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.bounds_mode.setMinimumContentsLength(4)  # a long choice elides in a narrow inspector, never cut off
        self.bounds_mode.setCursor(Qt.CursorShape.PointingHandCursor)
        for key, text in (("off", "Off"), ("fit", "Fit inside"), ("fill", "Fill and crop"),
                          ("fill_same", "Fill, fit when turned"), ("stretch", "Stretch")):
            self.bounds_mode.addItem(tr(text), key)
        self.bounds_mode.currentIndexChanged.connect(lambda _i: self._on_bounds_mode())
        self.bounds_grid = PinGrid(lambda align: self._on_pin_picked("bounds_align", align), compact=True, bare=True)
        self.bounds_grid.setToolTip(tr("Where it sits in its box"))
        self.bounds_grid.setProperty("grow", False)
        self.bounds_box = self.bounds_grid  # just the dots, like Pin Point (user 2026-12-08); shows while bounded
        place.add_row("Bounds", self.bounds_mode, self.bounds_box, high=48)

        crop = self.crop_card
        self.prop_uncrop = bar_button("Uncrop", tr("Show the whole picture again"), self._reset_crop)
        crop.slot.addWidget(self.prop_uncrop, 0, Qt.AlignmentFlag.AlignVCenter)  # shows while something is cropped
        self.crop_spin: dict[int, QDoubleSpinBox] = {}
        sides = {}
        for i, letter in enumerate(("L", "T", "R", "B")):  # (Left, Top, Right, Bottom: the engine's order)
            made = NumberField("", 0, 20000, 0, "", lambda value, side=i: self._on_crop_edited(side, int(value)),
                               prefix=letter)
            made.setToolTip(tr("Or hold Alt and drag a side on the canvas"))
            self.crop_spin[i] = made.box
            sides[letter] = made
        self._crop_rows = (crop.add_row("Left, Right", sides["L"], sides["R"]),
                           crop.add_row("Top, Bottom", sides["T"], sides["B"]))
        self.prop_locked = QCheckBox(tt("Locked (clicks pass through it)"))
        self.prop_locked.toggled.connect(self._on_locked_toggled)
        self.prop_locked.hide()  # kept for Ctrl+L; the lock lives on each Leaves row

        # The leaf's own card: its main pick (opens its own pop-up there), Filters "2 on", "<Kind> Settings".
        leaf = self.leaf_card
        self.prop_pick = field_pick(lambda: self._edit_source_settings())
        self.prop_pick_row = leaf.add_row("Device", self.prop_pick)
        self.prop_also_row = leaf.add_row("Shows In", self.prop_also)
        self.prop_link_row = leaf.add_row("Link With", self.prop_link)
        self.prop_sprig = leaf.add_row("Used In", self.prop_used_in)  # the other blooms this sprig is in, to jump to
        self.prop_font = field_pick(lambda: self._edit_source_settings())
        self.prop_font_row = leaf.add_row("Font", self.prop_font)
        self.prop_inside = go_button(self._open_part_item)
        self.prop_inside_row = leaf.add_row("Inside", self.prop_inside)
        self.prop_filters = go_button(self._edit_filters)
        self.prop_filters.setToolTip(tr("Color fix, chroma key, blur and more"))
        self.prop_filters_row = leaf.add_row("Filters", self.prop_filters)
        self.prop_extra = go_button(lambda: self._open_item_settings())
        self.prop_extra_row = leaf.add_row("Settings", self.prop_extra)
        self.prop_extra_row.label.setMinimumWidth(84)  # "Capture Card Settings" whole, past the label column
        self.prop_extra_row.label.setMaximumWidth(16777215)
        self.prop_extra_row.line.setStretch(0, 1)
        self.prop_extra_row.line.setStretch(1, 0)

        self._build_bloom_card()
        col.addStretch(1)
        cards = (self.leaf_card, self.place_card, self.crop_card, self.bloom_card)

        def give_room(scrolls: bool) -> None:
            for card in cards:
                card.set_room(scrolls)
            top.setContentsMargins(CARD_PAD, 10, BAR_ROOM if scrolls else CARD_PAD, 10)

        self.prop_scroll = SideScroll(give_room)
        self.prop_scroll.setWidget(panel)
        right.addWidget(self.prop_scroll, 1)
        self._right_fit = _RowsNeed(panel, self.prop_scroll, self._fit_right_column)
        self.build_stage.on_right = self._small_side
        self._small_side(self.build_stage.narrow)

    def _small_side(self, small: bool) -> None:
        """(Petal) the picked thing's card on a 1024 px screen: a narrower label column, shorter rows and words."""
        if getattr(self, "_side_small", None) is small:
            return
        from sprigcast.app.inspector_fields import hold_label

        self._side_small = small
        for card in (self.leaf_card, self.place_card, self.crop_card, self.bloom_card):
            card.set_small(small)
        for row, words, short in zip(self._crop_rows, ("Left, Right", "Top, Bottom"), ("Sides", "Ends||top and bottom")):
            row.label.setText(tr(short if small else words))
            hold_label(row.label, row.label.minimumWidth())
        for button in self.flip_buttons.values():
            button.setText("" if small else button.words)

    def _build_bloom_card(self) -> None:
        """(Petal BUILD3-SPEC) a bloom picked, or nothing: what its right-click menu has, laid out."""
        from sprigcast.app.inspector_fields import go_button
        from sprigcast.app.live_stage import Switch

        card = self.bloom_card
        self.bloom_live = Switch()
        self.bloom_live.setToolTip(tr("A button for this {SHOW} in Live", SHOW=SHOW))
        self.bloom_live.clicked.connect(lambda on: self._on_bloom_side(self._show_on_live, on))
        self.bloom_overlay = Switch()
        self.bloom_overlay.setToolTip(tr("Draw the Overlay on top of this {SHOW}", SHOW=SHOW))
        self.bloom_overlay.clicked.connect(lambda on: self._on_bloom_side(self._keep_overlay, on))
        self.bloom_link = QPushButton("")
        self.bloom_link.setStyleSheet(self.prop_also.styleSheet())
        self.bloom_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bloom_link_menu = V1Menu("", self)
        self.bloom_link_menu.aboutToShow.connect(lambda: self._fill_link_menu(self.bloom_link_menu))
        self.bloom_link.setMenu(self.bloom_link_menu)
        self.bloom_moves = go_button(lambda: self.live_transitions.open_rules())
        self.bloom_moves.setToolTip(tr("How blooms change on air"))
        self.bloom_projector = go_button(self._bloom_projector)
        for switch, words in ((self.bloom_live, "Show on Live"), (self.bloom_overlay, "Overlay")):
            switch.setProperty("grow", False)
            switch.setAccessibleName(tt(words))
        self.bloom_live_row = self._long_row(card, "Show on Live", self.bloom_live)
        self.bloom_overlay_row = self._long_row(card, "Overlay", self.bloom_overlay)
        self.bloom_link_row = card.add_row("Link With", self.bloom_link)
        self.bloom_moves_row = self._long_row(card, "Transitions", self.bloom_moves)
        self.bloom_projector_row = self._long_row(card, "Projector", self.bloom_projector)

    @staticmethod
    def _long_row(card, words: str, control: QWidget) -> QFrame:
        """A row whose words may run past the label column: its control sits at the right end alone."""
        row = card.add_row(words, *((None,) if control.property("grow") is False else ()), control)
        row.label.setText(tt(words))
        row.label.setMinimumWidth(0)
        row.label.setMaximumWidth(16777215)
        return row

    def _on_bloom_side(self, act, on: bool) -> None:
        scene = self._scene()
        if scene is not None and not self._updating:
            act(scene.id, on)

    def _bloom_projector(self) -> None:
        scene = self._scene()
        if scene is None:
            return
        menu = V1Menu("", self)
        self._fill_projector_menu(menu, scene.canvas, "bloom", scene.id)
        button = self.bloom_projector
        menu.exec(button.mapToGlobal(QPoint(0, button.height() + 4)))
        menu.deleteLater()

    def _fill_bloom_card(self) -> None:
        """The open bloom's (or group's) name and rows, while no sprig is picked."""
        from sprigcast.app.transitions_panel import summary

        scene = self._scene()
        self.bloom_card.setVisible(scene is not None)
        if scene is None:
            return
        bloom = scene.kind == "show"
        named = scene if bloom else self.collection.main_part(scene)
        self.prop_name.setText(named.name)
        self.prop_name.setCursorPosition(0)
        self.prop_name.setToolTip(named.name)
        n = len(scene.items)
        count = tr("{n} sprigs", n=n) if n != 1 else tr("1 sprig")
        inner = [c for i in scene.items for c in self.collection.sources if c.id == i.source]
        own = [c for c in inner if not _settings_elsewhere(c)]
        if not bloom and n >= 2 and len(inner) == n and len(own) == 1 and own[0].kind != PART_KIND:
            # (Lichen, Linux build 17: "Group · 2 sprigs") a plugin's own sprig and its frame: the plugin's sprig
            self.prop_head.show_icon(self._tree_icon(own[0], scene.canvas))
            self.prop_head.show_kind(tt("Plugin Sprig"), True)
        else:
            self.prop_head.show_icon("bloom" if bloom else "layers")
            self.prop_head.show_kind(f"{tt('Bloom') if bloom else tt('Group')} · {count}", True)
        card = self.bloom_card
        card.show_row(self.bloom_live_row, bloom)
        card.show_row(self.bloom_overlay_row, bloom and bool(self.collection.overlay) and self.collection.overlay != scene.id)
        card.show_row(self.bloom_link_row, bloom and sum(c.enabled for c in self.collection.canvases) > 1)
        card.show_row(self.bloom_moves_row, bloom)
        if bloom:
            linked = self.collection.linked_with(scene.id)
            self.bloom_live.setChecked(any(s.show_on_live for s in linked))
            self.bloom_overlay.setChecked(scene.overlay)
            partner = next((s for s in linked if s.id != scene.id and s.canvas != scene.canvas), None)
            self._field_words(self.bloom_link, partner.name if partner is not None else tr("None"))
            self.bloom_moves.setText(summary(self.collection.transition))

    def _field_words(self, button: QPushButton, words: str) -> None:
        """A drop-down's pick, cut with … to its box. (Petal) with its menu in the window Qt drops the button's own left
        padding, so an em space stands in for it; the name read out stays the plain words."""
        room = max(60, button.width() - 46) if button.width() > 60 and button.isVisible() else 150
        shown = button.fontMetrics().elidedText(words, Qt.TextElideMode.ElideRight, room)
        button.setText("\u2002\u2004" + shown)
        button.setAccessibleName(words)

    def _fit_right_column(self) -> None:
        """The Build screen's right column wide enough for the inspector's rows, its scroll bar's room among them."""
        from sprigcast.app.inspector_fields import BAR_ROOM, CARD_PAD

        stage = getattr(self, "build_stage", None)
        scroll = self.prop_scroll
        if stage is None or not scroll.isVisible() or scroll.width() <= 0:
            return
        chrome = stage.right_panel.width() - scroll.width()  # the card's own edges around the scroll area
        bar = 0 if scroll.scrolls else BAR_ROOM - CARD_PAD
        stage.fit_right(scroll.widget().minimumSizeHint().width() + bar + chrome)

    def _fill_bloom_tools(self) -> None:
        """Above the canvas, on the right: Link (vertical blooms) and Safe zones. No Put on air: what's on air
        is picked on Live, so editing in Build while streaming never changes the show (user, 2026-11-19)."""
        style = theme.SMALL_PILL_STYLE
        for button in (self.link_button, self.safe_zone_button):
            button.setStyleSheet(style)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(34)  # (Petal BUILD3-SPEC) every tool over the canvas is as tall
            self.build_bar.tools.addWidget(button)

    def _edit_destination(self, output_id: str | None) -> None:
        """Open a destination's pop-up (V1). None: the first one's. "setup" (Live's + Add), or none yet: Stream Setup."""
        if output_id == "details":  # Live's Destinations card: title, category and the rest
            self.open_stream_details()
            return
        output_id = output_id or next((o.id for o in self.collection.outputs if o.type == "stream"), "setup")
        if output_id == "setup":
            self.open_stream_setup()
        else:
            self._open_place(output_id)

    def _open_place(self, output_id: str, tab: str | None = None, parent: QWidget | None = None, places=None,
                    get_key: bool = False) -> bool:
        """The gear on a Destinations row: that place's pop-up (app/place_dialog.py). True when it was saved.
        places: Settings' own list with what's changed there and not saved yet. get_key: opened from Go Live's
        used-key card, with Get Key pressed as it shows."""
        from sprigcast.app.modal import modal
        from sprigcast.app.place_dialog import PlaceDialog

        gardens = getattr(self, "gardens", None)
        dialog = PlaceDialog(self.collection, output_id, parent or self, live_ids=self._sending_ids() if self.streaming else (),
                             other_paths_ids=gardens.taken_output_ids() if gardens is not None else (), tab=tab, places=places)
        if get_key:
            QTimer.singleShot(0, dialog, dialog.page.get_key_button.click)
        if not modal(dialog):
            return False
        log.info("places: %s %s in its pop-up", output_id, "removed" if dialog.removed else "saved")
        self._keep_path_file()
        self._sync_canvas_choice()
        self._changed()
        self._refresh_stream_boxes()
        return True

    def _settle_new_place(self, output_id: str, saved: bool) -> None:
        """A place just made by + Add, once Settings has closed on it. Closed without saving: it was never
        wanted, so it goes (it stayed in the list, switched on with no key; PC, 2026-11-20). Saved without
        its server or key: it stays, switched off until it has them."""
        from sprigcast.app.destinations import problem

        output = next((o for o in self.collection.outputs if o.id == output_id), None)
        if output is None:
            return
        if not saved:
            if self.streaming is not None:
                return
            log.info("places: %s (%s) added and Settings closed without saving, removed", output.id, output.service)
            self._place_action(output_id, "remove")
            self._keep_path_file()
            return
        why = problem(output, self.collection, self._has_key)
        if output.enabled and why and why.startswith("Needs"):
            log.info("places: %s (%s) saved switched off: %s", output.id, output.service, why)
            output.enabled = False
            self.collection.save(self.scenes_path)
            self._refresh_stream_boxes()
            self._keep_path_file()

    def _new_destination(self, service_key: str) -> str | None:
        """Add a place to stream. Returns its id when it still needs a key or server (Settings opens on it)."""
        from sprigcast.output import twitch_auth

        service = SERVICES.get(service_key, SERVICES["custom"])
        taken = {o.id for o in self.collection.outputs} | self.gardens.taken_output_ids()  # ids name stream keys
        n = 1
        while f"out-{n}" in taken:
            n += 1
        canvas = service.canvas if any(c.id == service.canvas for c in self.collection.canvases) \
            else self.collection.canvases[0].id
        output = Output(id=f"out-{n}", type="stream", service=service_key, canvas=canvas,
                        bitrate_kbps=service.kbps, key_ref=f"sprigcast/out-{n}", enabled=True)
        if service_key == "twitch" and twitch_auth.connected_account():
            output.twitch_account = True
        self.collection.outputs.append(output)
        self.collection.save(self.scenes_path)
        self._refresh_stream_boxes()
        return None if output.twitch_account else output.id

    def _place_action(self, output_id: str, action: str) -> None:
        """Live's Edit mode: remove a place, swap its canvas, or flip Twitch's bandwidth test; and the order."""
        output = next((o for o in self.collection.outputs if o.id == output_id), None)
        if output is None:
            return
        if action in ("up", "down") or action.startswith("to:"):  # only the list's order: fine while live too
            self._order_place(output, action)
            return
        if self.streaming is not None:
            return
        if action == "remove":
            self.collection.outputs.remove(output)
            if output.key_ref and not any(o.key_ref == output.key_ref for o in self.collection.outputs) \
                    and output.key_ref not in self.gardens.shelf.other_key_refs():
                try:
                    set_key(output.key_ref, "")  # its saved key goes too
                except Exception:  # no credential store: nothing saved to delete
                    log.debug("could not delete key %s", output.key_ref, exc_info=True)
        elif action == "shape":
            ids = [c.id for c in self.collection.canvases]
            output.canvas = ids[(ids.index(output.canvas) + 1) % len(ids)] if output.canvas in ids else ids[0]
            output.size = None  # the old size was for the other shape
        elif action == "test":
            output.bandwidth_test = not output.bandwidth_test
        self.collection.save(self.scenes_path)
        self._refresh_stream_boxes()

    def _order_place(self, output, action: str) -> None:
        """Move a place up, down or to a spot in the list. Its order is the outputs' order, so Settings,
        Stream details and the control API's places.list all show it the same way."""
        outputs = self.collection.outputs
        slots = [i for i, o in enumerate(outputs) if o.type == "stream"]
        streams = [outputs[i] for i in slots]
        at = streams.index(output)
        if action == "up":
            to = at - 1
        elif action == "down":
            to = at + 1
        else:
            try:
                to = int(action[3:])
            except ValueError:
                return
        to = max(0, min(len(streams) - 1, to))
        if to == at:
            return
        streams.insert(to, streams.pop(at))
        for i, o in zip(slots, streams):
            outputs[i] = o
        self.collection.save(self.scenes_path)
        self._live_destinations()  # now, live or not: only the order changed

    def _build_live_stage(self) -> None:
        """Live mode's own screen (app/live_stage.py): no docks, the stage, bloom tiles and a side column."""
        self.live_panel = LivePanel(self._switch_to_scene, self._set_sprig_state, on_edit=self._edit_in_build)
        self.live_panel.on_peek = self._peek_bloom
        self.live_panel.on_project = self._live_bloom_menu
        self.live_panel.on_reorder = self._reorder_blooms
        self._build_transition_menu()
        self.live_side = LiveSide(self._on_live_clicked, self._on_record_clicked, self._on_clip_clicked,
                                  self._edit_destination, self._on_stream_toggled, self._place_action,
                                  lambda: self._open_settings(), self._on_sound_changed,
                                  lambda sid: self._open_filters(sid, "audio"), self._set_mic_first,
                                  *((self._toggle_camera, self._camera_settings) if systems.has("virtual_camera")
                                    else (None, None)))
        self.live_side.on_pause = lambda: self.pause_recording(None)
        self.live_side.record.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.live_side.record.customContextMenuRequested.connect(self._record_menu)
        self.live_side.record_more.clicked.connect(lambda: self._record_menu(None))  # (0.8) its ⌄ opens it too
        self.live_side.sound.on_settings = lambda: self.open_sound("sounds")
        self.live_side.sound.on_rename = self._rename_sound
        self.live_side.sound.on_menu = self._sound_strip_menu  # right-click, as on Build's strips
        self.live_side.sound.on_apps = self._change_sound_source
        self.live_side.sound.file_parts_for = self._sound_file_parts
        self.live_side.sound.devices = self._sound_devices
        self.live_side.sound.on_device = self._set_sound_device
        self.live_side.on_health = lambda: self._open_health()
        self._show_last_stream()
        self.live_side.on_screenshot = lambda: self._screenshot(background=True)
        self.live_side.on_view = self._set_live_view
        self.live_side.on_unreachable = self._open_doctor
        # Offline on Live: each place's server is tried now and then (output/preflight.py; no key is used), so a
        # place that won't connect is named beside Go live before it's pressed. Never while live or hidden.
        self._unreachable: dict[str, str] = {}  # output id -> why its server wouldn't connect
        self._unreachable_lines: list[str] = []
        self._reach_job = None
        self._reach_key: tuple = ()
        self._reach_timer = QTimer(self)
        self._reach_timer.setInterval(REACH_EVERY_MS)
        self._reach_timer.timeout.connect(self._check_reach)
        self._reach_timer.start()
        self._reach_poll = QTimer(self)
        self._reach_poll.setInterval(100)
        self._reach_poll.timeout.connect(self._reach_done)
        self._apply_features()  # Settings → General → Startup: hide what's switched off
        QTimer.singleShot(4000, self, self._sync_phones)  # a garden with a Phone Camera: its page server starts
        self.live_side.garden.clicked.connect(self._open_status_drop)  # (0.8, Petal set 6) the quick view first
        self.live_stage = LiveStage(self.live_side)
        self.live_stage.card.anchor = self._stage_anchor
        def narrow_live(narrow: bool) -> None:
            self.live_panel.rows.setSpacing(6 if narrow else 10)  # four blooms whole on a small screen
            self.live_panel.layout().setSpacing(8 if narrow else 10)
            QTimer.singleShot(0, self, self._show_transition_chip)
        self.live_stage.on_narrow = narrow_live
        self.live_tiles = QScrollArea()
        self.live_tiles.setWidgetResizable(True)
        self.live_tiles.setFrameShape(QFrame.Shape.NoFrame)
        self.live_tiles.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.live_tiles.setStyleSheet(theme.CLEAR_SCROLL)
        self.live_tiles.setWidget(self.live_panel)
        self.live_stage.tiles_slot.addWidget(self.live_panel.head)  # the title above the scroll, not in it
        self.live_stage.tiles_slot.addSpacing(14)  # (clear of the title bar's line)
        self.live_stage.tiles_slot.addWidget(self.live_tiles, 1)
        # Version 1: the transition is a chip; its settings open from the chip's pop-up. (0.8 flat layout) The chip sits
        # beside the shapes in the slim row over the pictures, not in Blooms' title.
        self.live_side.view_slot.addWidget(self.live_panel.transition_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self._build_live_transitions()
        self._hold_blooms_width()
        self.modes.addWidget(self.live_stage)  # page 1
        self.live_side.set_clip(False, self.collection.recording.replay_seconds)

    def _splitter_resized(self) -> None:
        # (A resizeEvent, not an event filter on the window: the filter saw every event of the splitter and the
        # tiles' viewport through Python, 69 ms of a Garden check's open on the PC while live, 2026-11-18.)
        if self.mode == "live":
            QTimer.singleShot(0, self, self._share_stage)

    def _fit_tiles(self) -> None:
        """Nothing to fit any more (kept for older callers)."""
        # The blooms now sit in their own card of fixed height under the canvas and scroll inside it.

    def _pop_out_canvas(self) -> None:
        """Build's canvas goes to a window of its own; the library, Leaves and the inspector stay here."""
        if self.canvas_window is not None:
            return
        from sprigcast.app.canvas_window import CanvasWindow

        shortcuts = [a for a in self.findChildren(QAction) if not a.shortcut().isEmpty()]
        self.build_stage.card_slot.removeWidget(self.center)
        self.canvas_window = CanvasWindow(self.center, shortcuts)
        self.canvas_window.closed.connect(self._dock_canvas)
        self.canvas_away.show()
        if self.mode == "build":
            self.canvas_window.show()
        self._show_canvas_out(True)
        log.info("build canvas popped out")

    def _dock_canvas(self) -> None:
        """The canvas comes back to its card (closing its window does this too)."""
        window, self.canvas_window = self.canvas_window, None
        if window is None:
            return
        window.card.removeWidget(self.center)
        self.build_stage.card_slot.insertWidget(0, self.center)
        self.center.show()
        self.canvas_away.hide()
        window.take_back()
        window.deleteLater()
        self._show_canvas_out(False)
        log.info("build canvas back in its card")

    def _show_canvas_out(self, out: bool) -> None:
        """The monitor button shows where the canvas is, without asking for another move."""
        blocked = self.pop_canvas_button.blockSignals(True)
        self.pop_canvas_button.setChecked(out)
        self.pop_canvas_button.blockSignals(blocked)

    def _place_canvases(self) -> None:
        """The canvas previews sit on Live's stage in Live mode and on Build's canvas card in Build mode."""
        if self.mode == "live":
            if self.splitter.parent() is not self.live_stage.card:
                self.live_stage.card.holder.addWidget(self.splitter)
                self.splitter.show()
            for preview in self.previews.values():
                preview.live_look = True
                preview.show_title = False  # Live: just the picture, no name or size above it
            QTimer.singleShot(0, self._fit_tiles)
            QTimer.singleShot(0, self, self._share_stage)
        else:
            if self.splitter.parent() is not self.canvas_page:
                self.canvas_page.layout().addWidget(self.splitter, 1)
                self.splitter.show()
            for preview in self.previews.values():
                preview.live_look = False
                preview.align = "center"
                preview.show_title = preview.twin
        self.modes.setCurrentIndex(1 if self.mode == "live" else 0)
        if self.canvas_window is not None:  # Live borrows the canvases for its stage: the window waits for Build
            self.canvas_window.setVisible(self.mode == "build")
        self._sync_engine_staged()
        for preview in self.previews.values():
            preview.update()

    @staticmethod
    def _mode_icon(mode: str) -> QIcon:
        """Live | Build's icon in the words' ink: the soft one when not picked, the pick's own ink when picked. With
        a little room at its right, before the word."""
        mode_icon = QIcon()

        def spaced(ink, ratio: float) -> QPixmap:
            drawn = icons.pixmap(shape, ink, 16, ratio)
            wide = QPixmap(round((16 + MODE_GAP) * ratio), drawn.height())
            wide.setDevicePixelRatio(ratio)
            wide.fill(Qt.GlobalColor.transparent)
            p = QPainter(wide)
            p.drawPixmap(0, 0, drawn)
            p.end()
            return wide

        shape = "broadcast" if mode == "live" else "pack:wrench"
        for state, ink in ((QIcon.State.Off, theme.SEG_TEXT), (QIcon.State.On, theme.PICK_TEXT)):
            for ratio in (1.0, 1.5, 2.0, 3.0):
                mode_icon.addPixmap(spaced(ink, ratio), QIcon.Mode.Normal, state)
                mode_icon.addPixmap(spaced(ink, ratio), QIcon.Mode.Active, state)
        return mode_icon

    def _center_mode_words(self) -> None:
        """(user 2026-12-29 "make sure everything is aligned evenly inside the buttons") a tool button starts its icon
        and word at its left; both halves are as wide as the wider one, so each gets its own even start."""
        for button in self.mode_buttons.values():
            if button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly:
                left = MODE_GAP  # Qt centers the icon itself: this evens out the room drawn at its right
            else:
                word = button.fontMetrics().horizontalAdvance(button.text()) + MODE_WORD_GAP
                left = max(0, (button.minimumWidth() - 16 - MODE_GAP - word) // 2 - 3)
            own = f"QToolButton {{ border-radius: 14px; padding-left: {left}px; padding-right: 0px; text-align: left; }}"
            if theme.colors_in_use != "contrast":  # (Petal) the picked side raised like the buttons beside it
                own = theme.raise_up(own + f"QToolButton:checked {{ background: {theme.lit_fill(theme.PICK_FILL)};"
                                     f" color: {theme.PICK_TEXT}; border: 1px solid transparent; }}")
            button.setStyleSheet(own)

    def _paint_mode_icons(self) -> None:
        for mode, action in self.mode_actions.items():
            action.setIcon(self._mode_icon(mode))

    def _share_stage(self) -> None:
        """Give each canvas stage width in proportion to its shape, so a 16:9 and a 9:16 both fill the height."""
        shown = [c for c in self.collection.canvases if c.enabled and self.canvas_columns[c.id].isVisibleTo(self.splitter)]
        if len(shown) < 2:
            for preview in self.previews.values():
                preview.align = "center"  # one canvas: in the middle of the stage
                preview.beside = ()
            self._center_stage_bar()
            return
        total = self.splitter.width()
        order = [self.splitter.widget(i) for i in range(self.splitter.count())]
        by_column = {id(self.canvas_columns[c.id]): c for c in self.collection.canvases}
        ratios = {c.id: c.width / c.height for c in shown}
        if self.mode == "build":  # one shape at a time: it gets the whole card
            return
        canvases = [by_column[id(w)] for w in order]
        visible = [c for c in canvases if c in shown]
        # Each canvas as wide as the stage's height allows; any width left over goes to the outer
        # sides, half each, and the two canvases lean together so the gap between them stays small.
        height = max(1, self.splitter.height() - 24 - 6)
        needed = {c.id: ratios[c.id] * height + 12 for c in visible}
        spare = total - self.splitter.handleWidth() * (len(visible) - 1) - sum(needed.values())
        if spare > 0:
            sizes = [int(needed[c.id] + spare / 2) if c is visible[0] or c is visible[-1] else int(needed[c.id])
                     if c in shown else 0 for c in canvases]
        else:
            # one height for every picture: the room round each (its pad) comes off before the rest is shared
            pads = {c.id: 2 * self.previews[c.id]._edge_pad() if self.previews.get(c.id) is not None else 0 for c in visible}
            room = total - self.splitter.handleWidth() * (len(visible) - 1) - sum(pads.values())
            tall = max(1, room) / sum(ratios.values())
            sizes = [round(ratios[c.id] * tall + pads[c.id]) if c in shown else 0 for c in canvases]
        self.splitter.setSizes(sizes)
        for c in canvases:
            preview = self.previews.get(c.id)
            if preview is not None:
                lean = "right" if c is visible[0] else "left" if c is visible[-1] else "center"
                preview.align = lean if spare > 0 else "center"
                preview.beside = tuple(p for o in visible if o is not c and (p := self.previews.get(o.id)) is not None)
                preview.update()
        self._center_stage_bar()

    def _stage_anchor(self):
        """The preview the bar under the canvases centres under on Live (user 2026-12-04): the horizontal canvas
        when both show, else whichever one shows (Vertical alone: under the vertical). None: centred on the card."""
        shown = [c for c in self.collection.canvases if c.enabled and c.id in self.previews
                 and self.canvas_columns.get(c.id) is not None and self.canvas_columns[c.id].isVisibleTo(self.splitter)]
        wide = [c for c in shown if c.width >= c.height]
        pick = (wide or shown)[:1]
        return self.previews[pick[0].id] if pick else None

    def _center_stage_bar(self) -> None:
        stage = getattr(self, "live_stage", None)
        if stage is not None and getattr(self, "mode", "") == "live":
            QTimer.singleShot(0, stage.card, stage.card.center_bar)

    def _on_clip_clicked(self) -> None:
        """Save clip, or first start keeping the last seconds in memory."""
        if self.replay is None:
            self._toggle_replay(True)
        else:
            self._save_replay()

    def _drop_old_thumbs(self) -> None:
        """(user 12-26 "remove the preview, this draws resources that is not needed or used") blooms no longer keep
        small pictures: clear out the ones earlier versions saved, on a worker, once per garden opened."""
        if self.scenes_path.name == "scenes.json":
            folder = self.scenes_path.parent / "thumbs"
            pictures = list(folder.glob("*.png")) if folder.is_dir() else []
        else:
            folder = self.scenes_path.parent / "thumbs" / self.scenes_path.stem
            pictures = list(folder.glob("*.png")) if folder.is_dir() else []
        if not pictures:
            return

        def drop() -> None:
            for path in pictures:
                path.unlink(missing_ok=True)
            try:
                folder.rmdir()  # only once empty: the first garden's folder also holds the others'
            except OSError:
                pass

        from sprigcast.core import workers

        workers.run(drop, name="old bloom pictures")

    def _keys_learned(self) -> None:
        if self.streaming is None:  # (live, the places' rows are drawn from the stream itself)
            self._live_destinations()

    def _live_destinations(self, levels: dict[str, str] | None = None, notes: dict[str, str] | None = None) -> None:
        from sprigcast.app.destinations import problem
        from sprigcast.output.keys import probably_has_key

        places = []
        streams = [o for o in self.collection.outputs if o.type == "stream"]
        sending = self._sending_ids() if self.streaming is not None else None
        levels = dict(levels or {})
        for output in streams:
            service = SERVICES.get(output.service or "custom", SERVICES["custom"])
            issue = problem(output, self.collection, probably_has_key) if output.enabled else None
            if not issue and output.enabled and sending is None and output.id in getattr(self, "_unreachable", {}):
                issue = "Won't connect"
                levels.setdefault(output.id, "warning")
            note = (notes or {}).get(output.id) or issue or ("Ready" if output.enabled else "Off")
            name = service.label
            if sum(1 for o in streams if o.service == output.service) > 1:  # two Twitch rows: say which shape
                name += f" · {output.canvas.capitalize()}"
            on = output.enabled if sending is None else output.id in sending  # live: on means sending now
            detail = getattr(self, "_unreachable", {}).get(output.id, "") if note == "Won't connect" else ""
            places.append(Destination(output.id, name, on, note, output.canvas,
                                      output.bandwidth_test if service.bandwidth_test else None,
                                      output.service or "custom", detail))
        self.live_side.show_destinations(places, levels)
        key = tuple((o.id, o.enabled, o.service, o.server, o.canvas) for o in streams)
        if key != getattr(self, "_reach_key", key) and self.streaming is None:  # a place added, switched or moved: try it soon
            self._reach_key = key
            QTimer.singleShot(1500, self, self._check_reach)
        if self.streaming is None and hasattr(self, "mode_clock"):
            ready = sum(1 for p in places if p.on and p.note == "Ready")
            self._set_header_clock(tr("Ready to go live") if ready else tr("Offline"), False)

    def _build_view(self) -> dict[str, str]:
        """Build mode: canvas id -> the bloom being edited there when it isn't the one on air.

        Editing a bloom doesn't put it on air: the engine draws it for the preview only, so you can build "Be right back" while "Just Chatting" stays live."""
        scene = self._scene()
        if getattr(self, "in_place", None) is not None:  # a sprig open in place: its bloom stays on the canvas
            scene = self.collection.scene(self.in_place[1])
        if getattr(self, "mode", "build") != "build" or scene is None or scene.kind != "show":
            return {}
        view = {}
        for shown in self.collection.linked_with(scene.id):
            if shown.id != self.collection.active_scenes.get(shown.canvas):
                view[shown.canvas] = shown.id
        return view

    def _shown_scene(self, canvas_id: str) -> Scene | None:
        """The bloom a canvas preview shows: the one being edited in Build, else the one on air."""
        scene_id = self._build_view().get(canvas_id)
        return self.collection.scene(scene_id) if scene_id else self.collection.active_scene(canvas_id)

    def _sync_engine_staged(self) -> None:
        staged = self._build_view()
        if staged != self.engine.staged:
            self.engine.staged = staged  # a fresh dict: the render thread reads it without a lock
            for canvas_id in staged:
                self.previews[canvas_id]._image = None  # don't show the on-air picture as if it were this bloom

    PEEK_AFTER_MS = 250  # pointed at this long (not just passed over) before its pages open
    PEEK_KEEP_MS = 4000  # and kept open this long after the pointer leaves

    def _peek_bloom(self, scene_id: str | None) -> None:
        """A bloom pointed at in Live: its sources (web pages, cameras) open ahead, so a click switches to pages
        already loaded. Its linked twins too, since they switch with it."""
        timer = getattr(self, "_peek_timer", None)
        if timer is None:
            timer = self._peek_timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda: self._set_peek(self._peek_next))
        self._peek_next = scene_id
        timer.start(self.PEEK_AFTER_MS if scene_id is not None else self.PEEK_KEEP_MS)

    def _set_peek(self, scene_id: str | None) -> None:
        ids = set()
        if scene_id is not None:
            ids.add(scene_id)
            ids |= {s.id for s in self.collection.scenes if s.linked_to == scene_id}
            scene = next((s for s in self.collection.scenes if s.id == scene_id), None)
            if scene is not None and scene.linked_to:
                ids.add(scene.linked_to)
        engine = getattr(self, "engine", None)
        if engine is not None:
            engine.peek = frozenset(ids)  # a fresh object: the render thread reads it without a lock

    def _switch_to_scene(self, scene_id: str) -> None:
        self.selected_scene_id = scene_id
        self._make_active()
        self._refresh_sources()

    def _edit_in_build(self, scene_id: str) -> None:
        """From Live: open this scene in Build mode, on its own canvas tab."""
        scene = next((sc for sc in self.collection.scenes if sc.id == scene_id), None)
        if scene is None:
            return
        self._set_mode("build")
        ids = [c.id for c in self.collection.canvases]
        if scene.kind == "show" and scene.canvas in ids:
            self.canvas_tabs.setCurrentIndex(ids.index(scene.canvas))
        self.selected_scene_id = scene.id
        self._refresh_scenes()
        self._refresh_sources()
        self._show_part_editor()

    # Modes -------------------------------------------------------------------------

    MODES = {"live": "Live", "build": "Build"}  # Live first: it's where the show runs

    def _build_mode_bar(self) -> None:
        """The header: logo, the Live | Build pill, search, and the on-air clock (or Offline)."""
        bar = QToolBar("Mode")
        bar.setObjectName("modeBar")
        bar.setMovable(False)
        # (0.8 flat layout) the header is a pane too: the pane colour, flush with the window; the hairline under it is Live's
        bar.setStyleSheet(f"QToolBar#modeBar {{ background: {theme.PANEL}; border: none; padding: 8px 14px; spacing: 12px; }}")
        brand = QWidget()
        brand_row = QHBoxLayout(brand)
        brand_row.setContentsMargins(0, 0, 0, 0)
        brand_row.setSpacing(10)
        logo = QLabel()
        from sprigcast.app.main import header_mark

        icon = header_mark()
        if icon.isNull():
            icon = QApplication.windowIcon()
        if not icon.isNull():
            logo.setPixmap(icon.pixmap(30, 30))
        brand_row.addWidget(logo)
        name = QLabel(tr("SprigCast"))
        font = name.font()
        font.setPixelSize(21)
        font.setWeight(font.Weight.Black)  # (V1 mockup: the name is 21 px at the heaviest weight)
        name.setFont(font)
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT};")
        brand_row.addWidget(name)
        self.brand_name = name
        bar.addWidget(brand)
        pills = QFrame()
        pills.setObjectName("modePills")
        pills.setStyleSheet(
            # (V1 mockup ".seg": a sunken strip with an edge; the picked one wears the picked green, so it is seen.)
            f"#modePills {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 18px; }}"
            f"#modePills QToolButton {{ border: 1px solid transparent; border-radius: 14px; padding: 5px 14px;"
            f" color: {theme.SEG_TEXT}; background: transparent; font-weight: 700; }}"
            f"#modePills QToolButton:hover {{ color: {theme.TEXT}; }}"
            # (user 2026-12-04, option A) the picked side fills with the app's green, lit from above as Go Live is,
            # so which screen you're on reads at a glance; each side has its icon (broadcast, wrench)
            # (user 2026-12-04: not green, a colour sheet with one job per colour) silver = "where you are"
            + theme.pick_checked("#modePills QToolButton")
        )
        pill_row = QHBoxLayout(pills)
        pill_row.setContentsMargins(4, 4, 4, 4)
        pill_row.setSpacing(0)
        group = QActionGroup(self)
        group.setExclusive(True)
        self.mode_actions: dict[str, QAction] = {}
        for mode, label in self.MODES.items():
            action = QAction(tt(label), self)
            action.setCheckable(True)
            action.setToolTip(tr({"build": "Make and edit blooms (Ctrl+2)",
                                  "live": "Run the show (Ctrl+1)"}[mode]))
            action.setShortcut(QKeySequence("Ctrl+1" if mode == "live" else "Ctrl+2"))
            action.triggered.connect(lambda _=False, m=mode: self._set_mode(m))
            group.addAction(action)
            self.addAction(action)  # keeps the shortcut working
            action.setIcon(self._mode_icon(mode))
            button = QToolButton()
            button.setDefaultAction(action)
            button.setIconSize(QSize(16 + MODE_GAP, 16))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            pill_row.addWidget(button)
            button.setProperty(RAISED_PICK, True)
            button.toggled.connect(lambda _on: pills.update())  # its shadow is drawn by the pill
            self.mode_actions[mode] = action
            self.mode_buttons = getattr(self, "mode_buttons", {})
            self.mode_buttons[mode] = button
        self.mode_actions["build"].setChecked(True)
        from sprigcast.app.segmented import same_width

        same_width(self.mode_buttons.values())  # (user 2026-12-24) Live and Build halves the same: the pick sits flush
        self._center_mode_words()
        from sprigcast.app import restyle

        restyle.on_new_look(self._paint_mode_icons)  # (a new theme on Apply: the icons' inks follow)
        bar.addWidget(pills)
        bar.addWidget(self.gardens.make_chip())  # the garden and path in use; click to switch
        # Build only: the shape you're editing, its tools, and the zoom. Live only: the clock, Garden check,
        # Record and Go live (Build is for making things; the show runs in Live).
        shapes = QFrame()
        shapes.setObjectName("shapePill")
        shapes.setStyleSheet(f"#shapePill {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                             " border-radius: 17px; }")
        shapes.setFixedHeight(34)  # tabs 28 high + the edge + 2 each side: the highlight sits evenly inside the pill
        shapes_row = QHBoxLayout(shapes)
        shapes_row.setContentsMargins(2, 2, 2, 2)
        shapes_row.addWidget(self.canvas_tabs)
        # (V1) The shape tabs and the canvas tools sit over Build's canvas, not in the top bar; the top bar keeps
        # the status pill in Build too.
        over = self.build_stage.tools_row
        shapes.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)  # every tab in full, never squeezed
        over.addWidget(shapes)
        # (Petal BUILD3-SPEC) the canvas's size and rate here, off the picture; it goes first when room is short
        self.canvas_size = QLabel("")
        self.canvas_size.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; font-weight: 700;"
                                       " background: transparent; padding-left: 2px;")
        over.addWidget(self.canvas_size)
        over.addStretch(1)
        # (user 12-26 "remove it", the Layouts pills over the canvas; Quick Layout stays in the right-click menus)
        self.build_stage.tools_bar.lead = shapes
        self._build_only = []
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(spacer)
        # Live: the status pill in the middle (Version 1): where things stand, this PC, the numbers; it opens
        # Garden check. The header clock ("Ready to go live", "LIVE 1:24:07") is its first words.
        self.mode_clock = QLabel("")
        self.mode_clock.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.live_side.garden.set_state_label(self.mode_clock)
        bar.addWidget(self.live_side.garden)
        self._live_only = []
        spacer_live = QWidget()
        spacer_live.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(spacer_live)
        tools = QWidget()
        self._header_tools = tools
        tools_row = QHBoxLayout(tools)
        tools_row.setContentsMargins(0, 0, 0, 0)
        tools_row.setSpacing(8)
        from PySide6.QtWidgets import QLayout

        for button in (self.link_button, self.safe_zone_button):
            # out of the rows they sat in before (the old list bar, Build's bar): a widget still listed in an old
            # layout gets its size from there too, and Link was squeezed to a blank pill (build 19 Ubuntu)
            for layout in self.findChildren(QLayout):
                layout.removeWidget(button)
            tools_row.addWidget(button)
        from sprigcast.app.zoom_control import ZoomControl

        self.zoom_control = ZoomControl(self._build_preview,
                                        lambda: [p for p in [self._build_preview(), *self.previews.values(),
                                                             self.part_preview] if p is not None])
        tools_row.addWidget(self.zoom_control)
        over.addWidget(tools)
        self.build_stage.tools_bar.resized.connect(self._fit_tools)
        from sprigcast.app.phone_link import LinkMarks

        self.link_marks = LinkMarks(self)  # (Petal pc-08/link) Away's chip and the phone linked from anywhere
        self.link_marks.action = bar.addWidget(self.link_marks)
        self.link_marks._shown = None  # its action now shows it
        self.link_marks.look()
        self._live_only.append(bar.addWidget(self.live_side.header_box))
        self.screenshot_button = QToolButton()
        # (user 2026-12-04) Screenshot's cocoa disc, as under Live's canvases (one colour per job)
        self.screenshot_button.setIcon(icons.icon("shutter", "#ffffff", 17))
        self.screenshot_button.setIconSize(QSize(17, 17))
        self.screenshot_button.setFixedSize(34, 34)
        self.screenshot_button.setToolTip(tr("Screenshot every canvas, to your Screenshots folder"))
        self.screenshot_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.screenshot_button.clicked.connect(lambda: self._screenshot(background=True))
        over.addWidget(self.screenshot_button)  # Live has Screenshot under its canvases
        self.pop_canvas_button = QToolButton()
        self.pop_canvas_button.setIcon(icons.icon("pop-out", theme.PEARL_INK, 17))
        self.pop_canvas_button.setIconSize(QSize(17, 17))
        self.pop_canvas_button.setFixedSize(34, 34)
        self.pop_canvas_button.setCheckable(True)
        self.pop_canvas_button.setToolTip(tr("Edit the canvas in its own window"))
        # (user 2026-12-04 "these need some love") the off-white pearl of the zoom's buttons, a dark arrow
        self.pop_canvas_button.setStyleSheet(theme.pearl_mute_disc(34, "QToolButton"))
        self.pop_canvas_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pop_canvas_button.clicked.connect(
            lambda: self._dock_canvas() if self.canvas_window is not None else self._pop_out_canvas())
        over.addWidget(self.pop_canvas_button)
        self.palette_button = QToolButton()
        self.palette_button.setIcon(icons.icon("search", "#ffffff", 18))
        self.palette_button.setIconSize(QSize(18, 18))
        self.palette_button.setFixedSize(38, 38)
        self.palette_button.setToolTip(tr("Search commands, blooms and settings (Ctrl+K)"))
        self.palette_button.setStyleSheet(theme.hue_disc_style(38, theme.HEADER_HUES["search"]))
        self.palette_button.setCursor(Qt.CursorShape.PointingHandCursor)
        # Opened once the click has finished, so the pop-up doesn't take the mouse in the middle of it
        self.palette_button.clicked.connect(lambda: QTimer.singleShot(0, self, self._open_palette))
        # The first click after start-up opened nothing and logged nothing once (PC 2026-11-26): say when the button
        # itself first hears a press, so the next log tells a lost click from a pop-up that didn't show.
        self.palette_button.pressed.connect(self._palette_first_press)
        from sprigcast.app.live_stage import SHOT_HUE

        self.screenshot_button.setStyleSheet(theme.color_disc(34, SHOT_HUE, "QToolButton"))
        bar.addWidget(self.palette_button)
        # Version 1: the menus live behind one round button beside search and settings (the menu bar is gone off
        # a Mac; a Mac keeps its own menu bar too).
        self.menu_button = QToolButton()
        self.menu_button.setIcon(icons.icon("menu", "#ffffff", 18))
        self.menu_button.setIconSize(QSize(18, 18))
        self.menu_button.setFixedSize(38, 38)
        self.menu_button.setCheckable(True)  # green while its menu is open
        self.menu_button.setToolTip(tr("Menu"))
        self.menu_button.setStyleSheet(theme.hue_disc_style(38, theme.HEADER_HUES["menu"]) + MENU_OPEN_STYLE)
        self.menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_button.clicked.connect(lambda: QTimer.singleShot(0, self, self._open_menus))
        menu_slot = bar.addWidget(self.menu_button)
        if sys.platform == "darwin":
            # a Mac keeps its own menu bar at the top of the screen, and that alone: the button showed the same
            # menus a second time in the window (user 2026-12-08). The toolbar's slot is hidden: a toolbar shows
            # its widgets again by itself
            menu_slot.setVisible(False)
        self.settings_button = QToolButton()
        self.settings_button.setIcon(icons.icon("outline:gear", "#ffffff", 18))
        self.settings_button.setIconSize(QSize(18, 18))
        self.settings_button.setFixedSize(38, 38)
        self.settings_button.setToolTip(tr("Settings (Ctrl+,)"))
        self.settings_button.setStyleSheet(theme.hue_disc_style(38, theme.HEADER_HUES["settings"]))
        self.settings_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_button.clicked.connect(self._gear_clicked)
        self._gear_watch = GearWatch(self.settings_button, self._gear_clicked)  # logs presses that reach it (PC test: clicks did nothing)
        bar.addWidget(self.settings_button)
        # (Petal ACCOUNT-SPEC, user 12-30 "they look good") the optional account's picture, last on the right; only
        # in a build that has accounts
        from sprigcast.app import account_link as account
        from sprigcast.app.account_ui import AccountButton

        self.account_button = AccountButton()
        self.account_button.clicked.connect(lambda: QTimer.singleShot(0, self, self._account_clicked))
        account_slot = bar.addWidget(self.account_button)
        account_slot.setVisible(account.available())
        self._account_slot = account_slot
        self._account_stop = account.listen(lambda: QTimer.singleShot(0, self, self.account_button.show_state))
        # (Petal part 3b) a delete started on a phone shows here in time: the account read again every 6 hours and
        # when SprigCast comes back to the front, at most once every 15 minutes (account_link.reread_if_due)
        self._account_reread = QTimer(self, interval=int(account.REREAD_EVERY_S * 1000))
        self._account_reread.timeout.connect(lambda: account.reread_if_due("every 6 hours", least=0))
        self._account_reread.start()
        QApplication.instance().applicationStateChanged.connect(
            lambda st: account.reread_if_due("back to the front") if st == Qt.ApplicationState.ApplicationActive else None)
        if account.available():
            self._account_watch = QTimer(self)
            self._account_watch.setInterval(60_000)
            self._account_watch.timeout.connect(self._account_tick)
            # (Myrtle) the account read is one ask on a worker: soon after the window shows, not 8 s later (the
            # page stayed locked and the picture old until then)
            QTimer.singleShot(1000, self, self._account_start)
        self._set_header_clock("Offline", False)
        self._show_pc_tier()
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, bar)
        self.mode_bar = bar
        # (user 2026-12-27) a small holiday effect behind the bar's buttons; rests while live or recording
        from sprigcast.app.holiday_effect import HolidayEffect

        self.holiday_effect = HolidayEffect(bar, busy=lambda: bool(self.__dict__.get("_side_parts")), title=brand)
        self._show_mode_bar(self.mode)

    def _show_pc_tier(self) -> None:
        """The status pill's quiet words while offline and all is well: this PC's settings from Optimize
        ("Light on this PC"), or nothing before Optimize has run."""
        from sprigcast.app import lowend

        tier = lowend.stored_tier()
        self.live_side.garden.set_detail(tr("{tier} on this PC", tier=tr(lowend.TIERS[tier])) if tier else "")

    def _show_mode_bar(self, mode: str) -> None:
        for action in getattr(self, "_build_only", []):
            action.setVisible(mode == "build")
        for action in getattr(self, "_live_only", []):
            action.setVisible(mode == "live")
        # The header has other parts now: fit it again (only a resize did, so Live's header kept Build's fit and
        # ran past a 944 window's edge when no resize followed the switch). Again once the parts have their sizes.
        self._fit_header()
        QTimer.singleShot(0, self, self._fit_header)

    def _zoom_moved(self) -> None:
        control = getattr(self, "zoom_control", None)
        if control is not None:
            control.refresh()

    def _build_preview(self):
        """The canvas Build is showing now: the open sprig's, or the shape's."""
        if self.center.currentIndex() == 1:
            return self.part_preview
        return self.previews.get(self.build_canvas)

    def _set_header_clock(self, text: str, live: bool) -> None:
        for panel in (getattr(self, "live_panel", None), getattr(self, "live_tiles", None)):
            if hasattr(panel, "set_streaming"):
                panel.set_streaming(live)
        if not live:
            self._offline_clock = text
            if getattr(self, "_side_parts", None):
                return  # recording: the clock stays (see _side_status)
        # The same words again (each change to a place, a filter or a leaf asks): nothing to restyle or fit. Each
        # ask restyled the clock and refitted the whole header; on a software-drawn Linux PC that was 13 of the
        # window's 32 freezes while filters were changed (Dew, build 33).
        # (Only while the clock still shows what was set here: recording writes its own time into it.)
        said = (text, live, getattr(self, "_header_is_short", False), self.mode_clock.text())
        if said == getattr(self, "_clock_said", None) and not getattr(self, "_fitting", False):
            return
        self.mode_clock.setTextFormat(Qt.TextFormat.PlainText)
        short = not live and getattr(self, "_header_is_short", False)
        self.mode_clock.setText((text.split("  ·  ")[0] if short else tr(text)))
        if not live:
            self.mode_clock.setToolTip((tr(text) if short and "  ·  " in text else ""))
        font = self.mode_clock.font()
        font.setPixelSize(15 if live else 14)
        font.setWeight(font.Weight.Bold if live else font.Weight.DemiBold)
        self.mode_clock.setFont(font)
        self.mode_clock.setStyleSheet(f"color: {theme.LIVE_TEXT if live else theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;")
        self.live_side.garden.set_on_air(live)  # the status pill's edge and dot turn pink only while live
        self._hold_clock_width()
        self._clock_said = (text, live, getattr(self, "_header_is_short", False), self.mode_clock.text())
        if not getattr(self, "_fitting", False):  # (asked by the fit itself: _header_short)
            QTimer.singleShot(0, self, self._fit_header)

    def start_in_live(self) -> None:
        """SprigCast opens on Live (Destinations, Go live) every time, whatever screen it closed on: after an
        update it opened on Build with no Destinations (soak, 2026-11-19)."""
        self._set_mode("live")

    def notes_anchor(self):
        """The card the window's notes sit at the foot of: the canvas card of the screen showing (see notes.py)."""
        if self.mode == "build":
            return getattr(getattr(self, "build_stage", None), "card", None)
        return getattr(getattr(self, "live_stage", None), "card", None)

    def _set_mode(self, mode: str) -> None:
        if mode == self.mode:
            self.mode_actions[mode].setChecked(True)
            return
        self.mode = mode
        # (Dew, build 16: the switch to Main held 342 and 922 ms) each part of a switch, timed, and how long until
        # the window was free again (what it laid out and drew after): logged when the whole is slow
        laps = [("", time.perf_counter())]

        def lap(name: str) -> None:
            laps.append((name, time.perf_counter()))
        typing = QApplication.focusWidget()
        if mode == "live":
            QTimer.singleShot(1500, self, self._check_reach)
        self.mode_actions[mode].setChecked(True)
        self.panels.set_mode(mode)
        lap("panels")
        editable = mode == "build"
        self._exit_in_place()
        self._place_canvases()
        lap("canvases")
        self._show_part_editor()
        lap("part editor")
        # Live shows what's on air, Build the bloom picked there: the "Empty bloom" card of a bloom picked in
        # Build stayed over the on-air picture in Live (2026-11-20).
        self._refresh_previews()
        for preview in self.previews.values():
            preview.editable = editable
            preview.update()
        lap("previews")
        self._apply_canvas_view()
        lap("canvas view")
        self._show_mode_bar(mode)
        lap("mode bar")
        if self.notes.isVisible():
            self.notes._place()  # to the foot of this screen's canvas card
        # Qt hands the keyboard on as the other screen's parts hide, and it ended in the bloom's name on Build: a text
        # cursor blinked there unasked (typing would have renamed the bloom), and a Display Capture of this window
        # drew everything again for each blink (Lichen, build 17: 3 to 9 times a second, 60% of a core)
        now_typing = QApplication.focusWidget()
        if isinstance(now_typing, QLineEdit) and now_typing is not typing and self.isAncestorOf(now_typing):
            now_typing.clearFocus()
        QSettings().setValue("window/mode", mode)
        lap("the rest")
        here = 1000 * (laps[-1][1] - laps[0][1])
        parts = ", ".join(f"{name} {round(1000 * (at - laps[i][1]))}" for i, (name, at) in enumerate(laps[1:]))

        # (Dew, build 17 trial: a 303 ms hold in a switch to Live left no line) the time is read once the window has
        # drawn the new screen (its first paint after the switch, then the turn after it), or after 2 s at most
        _SwitchWatch(self, self.MODES.get(mode, mode), here, parts, laps[-1][1])

    # Build mode's canvas tabs ---------------------------------------------------------

    def _live_view(self) -> str:
        """Which canvases Live's stage shows: "both", or one canvas id (only one that is switched on)."""
        enabled = [c.id for c in self.collection.canvases if c.enabled]
        view = str(QSettings().value("live/canvas_view", "both") or "both")
        if len(enabled) < 2:
            return enabled[0] if enabled else "both"
        return view if view == "both" or view in enabled else "both"

    def _set_live_view(self, view: str) -> None:
        QSettings().setValue("live/canvas_view", view)
        self._apply_canvas_view()
        if self.mode == "live":
            QTimer.singleShot(0, self, self._share_stage)
        self.live_panel.show_scenes(self.collection)

    def _apply_canvas_view(self) -> None:
        """Build shows only the canvas of the current tab; Live shows every canvas side by side."""
        build = self.mode == "build"
        self.canvas_tabs_row.setVisible(False)
        # The shape tabs only show when both shapes are on (nothing to switch between otherwise). Their pill goes
        # too: left showing, it was an empty sliver of a pill over the canvas (user 2026-12-16 "what is this for").
        several = sum(c.enabled for c in self.collection.canvases) > 1
        self.canvas_tabs.setVisible(several)
        if self.canvas_tabs.parentWidget() is not None and self.canvas_tabs.parentWidget() is not self:
            self.canvas_tabs.parentWidget().setVisible(several)
        stage = getattr(self, "build_stage", None)
        if stage is not None and hasattr(stage, "set_aspect"):
            shown = next((c for c in self.collection.canvases if c.id == self.build_canvas), None)
            stage.set_aspect(shown.height / shown.width if shown is not None and shown.width else 0.0)
        view = self._live_view()
        self.live_side.set_view(view, sum(c.enabled for c in self.collection.canvases) > 1)
        self.live_stage.set_blooms_wide(view == "both")
        self.live_panel.set_view(view)
        for canvas in self.collection.canvases:
            column = self.canvas_columns[canvas.id]
            # Build shows just the shape on the tab you're on; the other one isn't drawn (or rendered) at all.
            # Live shows both, or just the one picked under the stage.
            column.setVisible(canvas.enabled and (canvas.id == self.build_canvas if build else
                                                  view in ("both", canvas.id)))
            preview = self.previews[canvas.id]
            twin = build and canvas.id != self.build_canvas
            preview.twin = twin
            preview.editable = build and not twin
            preview.title = f"{canvas.id.capitalize()} {canvas.width}×{canvas.height}"
            preview.setToolTip((tr("Click to edit the {id} shape", id=canvas.id) if twin else ""))
            preview.keep_aspect = self.keep_shape.isChecked()
            preview.setCursor(Qt.CursorShape.PointingHandCursor if twin else Qt.CursorShape.ArrowCursor)
            preview.update()
        # Build: the shape being edited comes first and the twin sits to its right; Live: canvas order.
        first = self.build_canvas if build else self.collection.canvases[0].id
        if self.splitter.indexOf(self.canvas_columns[first]) != 0:
            self.splitter.insertWidget(0, self.canvas_columns[first])
        # Now, so the swap doesn't show a frame of the old sizes, and again once the columns have their new sizes.
        # Live too: switching a canvas off (Settings, the canvas menu) left the other one leaning to the side
        # where its twin had been, with the twin's space empty (PC, 2026-11-22).
        self._share_stage()
        QTimer.singleShot(0, self, self._share_stage)
        primary = self.collection.canvases[0].id
        self.link_button.setVisible(self.build_canvas != primary)
        canvas = self.collection.canvas(self.build_canvas)
        self.safe_zone_button.setVisible(canvas.height > canvas.width)  # only vertical canvases get zones
        self._fit_tools()  # Link and Safe zones take room in the row over the canvas
        self._zoom_moved()
        # (Dew's sweep 8) and again once the new canvas has its size: the % read the size the other canvas had
        # (Vertical said 47% while it was 26%) until a bloom was picked
        QTimer.singleShot(0, self, self._zoom_moved)
        QTimer.singleShot(150, self, self._zoom_moved)

    # One canvas or both ----------------------------------------------------------------

    def canvas_choice(self) -> str:
        """"both", or the id of the only canvas switched on."""
        on = [c.id for c in self.collection.canvases if c.enabled]
        return on[0] if len(on) == 1 else "both"

    def show_canvases(self, choice: str) -> bool:
        """Keep "both" canvases, or just one (by id). A canvas switched off isn't rendered, previewed,
        recorded or streamed, and leaves Build's tabs and the Live dock until it's switched back on."""
        for canvas in self.collection.canvases:
            wanted = choice == "both" or canvas.id == choice
            if canvas.enabled and not wanted and (self.streaming is not None or canvas.id in self.encoders.encoders):
                msgbox.information(self, tr("SprigCast"), tr("The {id} canvas is recording or live. Stop that first, then switch it off.", id=canvas.id))
                self._sync_canvas_choice()
                return False
        changed = False
        for canvas in self.collection.canvases:
            wanted = choice == "both" or canvas.id == choice
            changed |= canvas.enabled != wanted
            canvas.enabled = wanted
        self._sync_canvas_choice()
        if changed:
            self._changed()
            self._refresh_scenes()
            self._refresh_stream_boxes()
        return True

    def _sync_canvas_choice(self) -> None:
        """Bring tabs, previews, the record boxes and the menu in line with which canvases are on."""
        for i, canvas in enumerate(self.collection.canvases):
            self.canvas_tabs.setTabVisible(i, canvas.enabled)
        self.canvas_tabs.updateGeometry()  # the pill around the tabs grows to hold a tab that just came back
        if self.canvas_tabs.parentWidget() is not None:
            self.canvas_tabs.parentWidget().adjustSize()
        self._fit_tools()
        if not self.collection.canvas(self.build_canvas).enabled:
            first = next((i for i, c in enumerate(self.collection.canvases) if c.enabled), None)
            if first is not None:
                self.canvas_tabs.setCurrentIndex(first)  # moves Build to a canvas that's on
        choice = self.canvas_choice()
        self._apply_canvas_view()

    def _privacy_to_open_windows(self) -> None:
        """Hide from screen capture reaches the windows already open (Settings itself, on Apply), not only the
        next one opened. Pop-out projectors are never hidden: they're there to be captured."""
        from sprigcast.app import privacy
        from sprigcast.app.projector import Projector

        for window in QApplication.topLevelWidgets():
            if (window is self or isinstance(window, Projector) or not window.isVisible()
                    or not window.testAttribute(Qt.WidgetAttribute.WA_WState_Created)):
                continue
            if window.windowType() in (Qt.WindowType.Dialog, Qt.WindowType.Window, Qt.WindowType.Tool):
                privacy.apply_to(window)

    def _apply_preview_settings(self) -> None:
        """Settings → Preview: "Show what's outside the canvas" on Build's canvases."""
        from sprigcast.app.preview import show_overflow_setting

        on = show_overflow_setting()
        for preview in self.previews.values():
            if preview.show_overflow != on:
                preview.show_overflow = on
                preview.update()

    def _set_safe_zones(self, choice: str) -> None:
        for preview in self.previews.values():
            preview.safe_zones = choice
            preview.update()
        self._safe_zones_choice = choice
        self._set_safe_zones_text()
        if choice in self.zone_actions:
            self.zone_actions[choice].setChecked(True)
        QSettings().setValue("preview/safe_zones", choice)

    def _set_live_safe_zones(self, choice: str) -> None:
        """Live's own safe zones choice (Build's is the button over its canvas); off by default."""
        choice = choice if choice in safe_zones.CHOICES else "Off"
        for preview in self.previews.values():
            preview.live_safe_zones = choice
            preview.update()
        QSettings().setValue("live/safe_zones", choice)

    def _on_canvas_tab(self, index: int) -> None:
        canvas_id = self.collection.canvases[index].id
        if canvas_id == self.build_canvas:
            return
        from sprigcast.app.inline_rename import finish_rename

        finish_rename(self.scene_tree)  # (user 2026-12-09) a rename open on the other canvas's row keeps its name
        self._exit_in_place()
        self.build_canvas = self.sprig_canvas = canvas_id
        self.selected_folder_id = None
        QSettings().setValue("build/canvas", canvas_id)
        self._sound_side()
        scene = self._scene()
        if scene is not None and scene.kind == "part" and scene.canvas != canvas_id:
            # A sprig is open: its layout for this canvas when it has one, else this canvas's bloom. It stayed on
            # the sprig's other layout, so Vertical still showed the horizontal picture (user 2026-11-28).
            layout = self.collection.shape_for(scene, canvas_id)
            if layout.canvas == canvas_id:
                self.selected_scene_id = layout.id
            else:
                scene = None
        if scene is None or (scene.kind == "show" and scene.canvas != canvas_id):
            # Keep editing the same bloom in its other shape when it has one (its linked partner).
            partner = next((s for s in self.collection.linked_with(scene.id) if s.canvas == canvas_id),
                           None) if scene is not None and scene.kind == "show" else None
            active = partner or self.collection.active_scene(canvas_id)
            shows = self.collection.scenes_for(canvas_id)
            self.selected_scene_id = active.id if active else (shows[0].id if shows else None)
        self._apply_canvas_view()
        self._refresh_scenes()
        self._refresh_sources()
        self._refresh_previews()
        self._show_part_editor()
        self._show_sound_where()

    def _tabs_follow(self, canvas_id: str, scene_id: str) -> None:
        """The canvas tabs go to the canvas of the sprig layout that was just opened (one it has no layout of its
        own for), so the tabs always name the canvas on screen. Blooms listed are that canvas's."""
        ids = [c.id for c in self.collection.canvases]
        scene = self._scene()
        if (scene is None or scene.id != scene_id or scene.canvas != canvas_id or canvas_id == self.build_canvas
                or canvas_id not in ids or not self.collection.canvas(canvas_id).enabled or self.mode != "build"):
            return
        self.build_canvas = canvas_id
        QSettings().setValue("build/canvas", canvas_id)
        self.canvas_tabs.blockSignals(True)
        self.canvas_tabs.setCurrentIndex(ids.index(canvas_id))
        self.canvas_tabs.blockSignals(False)
        self._apply_canvas_view()
        self._refresh_scenes()

    def _link_target(self, scene: Scene) -> Scene | None:
        return next((s for s in self.collection.scenes if s.id == scene.linked_to), None) if scene.linked_to else None

    def _link_label(self, scene: Scene) -> str:
        """'⇄ Other name' for the scenes that switch together with this one (⇄ like the Link button)."""
        target = self._link_target(scene)
        names = [target.name] if target else [s.name for s in self.collection.scenes if s.linked_to == scene.id]
        return f"   ⇄ {', '.join(names)}" if names else ""

    def _fill_link_menu(self, menu: QMenu, scene: Scene | None = None) -> None:
        """Pick which bloom on the other canvas this one switches together with. (user 2026-12-03, Dew's V1
        check: a Horizontal bloom offers it too, and so does Live's bloom menu.) A link is kept on the bloom of
        the second canvas, as before, so picking from a Horizontal bloom links the Vertical one to it."""
        menu.clear()
        scene = scene or self._scene()
        if scene is None or scene.kind != "show":
            menu.addAction(tt("Select a {SHOW} first", SHOW=SHOW)).setEnabled(False)
            return
        first = self.collection.canvases[0].id
        others = [s for s in self.collection.scenes if s.kind == "show" and s.canvas != scene.canvas]
        if scene.canvas == first:  # its partners hold the link
            partner = next((s.id for s in others if s.linked_to == scene.id), None)
        else:
            partner = scene.linked_to
        none = menu.addAction(tt("Not Linked"))
        none.setCheckable(True)
        none.setChecked(partner is None)
        none.triggered.connect(lambda: self._link_pair(scene.id, None))
        if others:
            menu.addSeparator()
        from sprigcast.app.menu_look import twin_names

        names = twin_names(others, scene.canvas, always=True)  # (Petal, build 16 row 24: "(vertical) (vertical)")
        for other in others:
            action = menu.addAction(literal(names[other.id]))
            action.setCheckable(True)
            action.setChecked(partner == other.id)
            action.triggered.connect(lambda _=False, oid=other.id: self._link_pair(scene.id, oid))

    def _link_pair(self, scene_id: str, other_id: str | None) -> None:
        """Link `scene_id` with `other_id` (None: unlink it), whichever canvas each is on."""
        first = self.collection.canvases[0].id
        scene = self.collection.scene(scene_id)
        if scene.canvas != first:
            self._link_scene(scene_id, other_id)
            return
        for partner in [s for s in self.collection.scenes if s.linked_to == scene_id]:
            partner.linked_to = None  # one partner at a time from this side
        if other_id is not None:
            self._link_scene(other_id, scene_id)
        else:
            self._changed()
            self._refresh_scenes()
            self._refresh_previews()

    def _link_scene(self, scene_id: str, target_id: str | None) -> None:
        """Switching to the target (on any canvas) also switches to this scene, and the other way round."""
        scene = self.collection.scene(scene_id)
        scene.linked_to = target_id
        if target_id is not None:
            target = self.collection.scene(target_id)
            if self.collection.active_scenes.get(target.canvas) == target_id:
                self.collection.active_scenes[scene.canvas] = scene.id
        self._changed()
        self._refresh_scenes()
        self._refresh_previews()
        linked = f"linked to “{self.collection.scene(target_id).name}”" if target_id else "not linked"
        self.statusBar().showMessage(tr("“{name}” is {linked}.", name=scene.name, linked=linked), 4000)

    def _dock(self, title: str, body: QWidget, toolbar: QWidget | None = None) -> QWidget:
        """Wrap a view with its toolbar. It stays off screen unless it's offered as a panel."""
        wrapper = QWidget()
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(body, 1)
        if toolbar is not None:
            layout.addWidget(toolbar)
        if isinstance(body, QScrollArea):
            # Contents shrink to the panel's width (see app/fit.py); only scroll up and down.
            body.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.panels.shelve(wrapper)
        return wrapper

    def update_title(self) -> None:
        """SprigCast — the garden and path in use, so you always know which setup is on screen."""
        shelf = self.gardens.shelf
        self.setWindowTitle(tt("SprigCast  ·  {name}  ·  {name2}", name=shelf.garden().name, name2=shelf.path().name))

    def _build_menu(self) -> None:
        """File · Edit · Panels · Gardens · Paths · Tools · Help. Only what has no button on screen: Live and
        Build are the header tabs, the canvas choice is the Both/Horizontal/Vertical pills, Pop out is on the
        canvas right-click and each panel's ↗, Settings is the gear, the palette is the search button, the
        selected thing's actions are its right-click menu, switching gardens and paths is the header chip,
        Stats is the line along the bottom, Optimize, Hotkeys and Check for updates are in Settings › App and the
        Starter kit is on the + beside Blooms (their keys and the palette still reach them)."""
        from sprigcast.app.menu_look import V1Menu, line_icon

        bar = self.menuBar()

        def menu(title: str) -> V1Menu:  # (V1 mockups 22-25: line icons, group headings, key caps)
            made = V1Menu(title, self)
            bar.addMenu(made)
            return made

        def entry(into: QMenu, icon: str, text: str):
            return into.addAction(line_icon(icon), text)

        # (Settings 0.8, user OK 12-23: File and Record's right-click repeated each other) File keeps only the
        # Settings File and Quit; everything about recordings lives in the Record button's menu (record_menu.py)
        file_menu = menu(tr("&File"))
        # (user, 0.7-3: "import settings and export settings wording makes no sense since it does not actually open
        # a settings") they save your choices to a file and load them back: said so, the same words everywhere
        file_menu.heading(tt("Settings File"))
        entry(file_menu, "out", tt("Save Settings to a File…")).triggered.connect(lambda: self.export_settings())
        entry(file_menu, "in", tt("Load Settings from a File…")).triggered.connect(lambda: self.import_settings())
        file_menu.addSeparator()
        if sys.platform == "darwin":
            # (Maple, Mac 0.7-3) macOS keeps its own SprigCast › Settings… item in the app menu, and it stayed greyed
            # with nothing behind it: this one takes its place there (Qt moves it out of File), the gear's opener.
            # Its key stays on the window's own Ctrl+, (⌘,) shortcut, so it isn't set twice.
            prefs = QAction(tt("Settings…"), self)
            prefs.setMenuRole(QAction.MenuRole.PreferencesRole)
            prefs.triggered.connect(lambda: self._open_settings())
            file_menu.addAction(prefs)
        quit_action = QAction(line_icon("power"), tt("Quit"), self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        # Edit: Undo and Redo. The selected thing's actions are its right-click menu (their keys work in Build).
        edit_menu = menu(tr("&Edit"))
        undo = entry(edit_menu, "undo", tt("Undo"))
        undo.setShortcut(QKeySequence.StandardKey.Undo)
        undo.triggered.connect(self.undo)
        redo = entry(edit_menu, "redo", tt("Redo"))
        redo.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        redo.triggered.connect(self.redo)

        # Keys for things that are buttons on screen, so they need no menu.
        # (Ctrl+1 and Ctrl+2 are on the Live and Build tabs' own actions.)
        for keys, slot in ((["Ctrl+K", "Ctrl+Shift+P"], lambda: self._open_palette()),
                           (["Ctrl+,"], lambda: self._open_settings()),
                           (["Ctrl+B"], lambda: self._quick_switch())):
            action = QAction(self)
            action.setShortcuts([QKeySequence(k) for k in keys])
            action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
            action.triggered.connect(lambda _=False, f=slot: f())
            self.addAction(action)

        self.docks_menu = menu(tr("&Panels"))
        self.stats_action = QAction(tt("Stats"), self)  # the line along the bottom; the key still opens it
        self.stats_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.stats_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        self.stats_action.triggered.connect(lambda: self.stats_strip.toggle())
        self.addAction(self.stats_action)
        self.reset_layout_action = QAction(tt("Reset panels"), self)
        self.reset_layout_action.triggered.connect(lambda: self.panels.reset())
        self.custom_docks_action = QAction(tt("Web panels…"), self)
        self.custom_docks_action.setToolTip(tr("A web page as a panel: activity feed, Streamer.bot, TikFinity…"))
        self.custom_docks_action.triggered.connect(lambda: self._edit_custom_docks())
        from sprigcast.app.menu_look import line_icon

        self.reset_layout_action.setIcon(line_icon("refresh"))  # (Dew, V1 build 9) icons in the panels' + menu
        self.custom_docks_action.setIcon(line_icon("globe"))
        self.docks_menu.aboutToShow.connect(self._fill_docks_menu)
        self._fill_docks_menu()

        self.gardens.build_menus(bar)

        self._build_tools_menu(bar)

        help_menu = menu(tr("&Help"))
        help_menu.heading(tt("Learn"))
        help_entry = entry(help_menu, "search", tt("Search Help…"))  # A3: offline, from docs/help
        help_entry.setShortcut("F1")
        help_entry.triggered.connect(lambda: self.open_help())
        entry(help_menu, "eye", tt("Take the tour with Pip")).triggered.connect(lambda: self.take_tour())
        keys_action = entry(help_menu, "hotkey", tt("Keyboard shortcuts"))
        keys_action.setShortcut(QKeySequence("Ctrl+/"))  # (Lichen, build 19: Ctrl+/ did nothing) ⌘/ on a Mac
        keys_action.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
        keys_action.triggered.connect(lambda: self._show_shortcuts())
        entry(help_menu, "chat", tt("Get help on Discord")).triggered.connect(lambda: self._open_discord())
        help_menu.heading(tt("Problems"))
        entry(help_menu, "flag", tt("Send Feedback…")).triggered.connect(lambda: self.report_problem())
        entry(help_menu, "out", tt("Export report")).triggered.connect(lambda: self.export_report())
        entry(help_menu, "folder", tt("Open logs folder")).triggered.connect(lambda: self._open_logs())
        help_menu.addSeparator()
        entry(help_menu, "info", tt("About SprigCast")).triggered.connect(lambda: self._show_about())
        entry(help_menu, "health", tt("Support SprigCast")).triggered.connect(lambda: self._open_tip_page())
        self._hide_menu_bar()

    def _build_tools_menu(self, bar) -> None:
        """Tools: 8 entries in 4 groups, each with the icon it always had (Petal's 0.7 mockup, user OK 2026-12-22; it was 17 in one
        list). What belongs together is behind one entry, which opens what's in it. Hotkeys and Check for updates
        are in Settings, and a plugin's own tools are under Plugins."""
        from sprigcast.app.chat_bot_here import has_chat_bot
        from sprigcast.app.menu_look import MAIN, NOTE, tiled, top_list
        from sprigcast.chat import tikfinity

        tools = self._tools_menu = top_list(self)
        tools.setTitle(tr("&Tools"))
        bar.addMenu(tools)

        def words(text: str) -> str:
            return text.replace("&", "&&")  # a menu's own & is the underlined letter

        # The tiles are drawn the first time Tools opens, not while SprigCast starts (user: windows and menus stay light).
        # (user 12-26 "make sure the icons are drawn ... not missing any") Each open walks the rows the menu really
        # has, and gives every row its tile by its words: no list of entries made at start is kept, so an entry
        # that went away (Dew, build 5: ten "gone" after store plugins updated at start) can't leave others bare.
        tiles: dict[str, tuple[str, str | None]] = {}  # a row's words -> its tile (icon, colour)
        self._tools_tiles = tiles  # (kept for tests)

        def draw_tiles(menu: QMenu | None = None) -> None:
            import shiboken6

            menu = tools if menu is None else menu
            if not shiboken6.isValid(menu):
                return
            for action in menu.actions():
                if not shiboken6.isValid(action) or action.isSeparator():
                    continue
                tile = tiles.get(action.text())
                if tile is not None and action.property("toolsTile") != "|".join(map(str, tile)):
                    try:  # one tile that can't be drawn never leaves the rows after it bare
                        action.setIcon(row_icon(tile[0]))  # (user 12-26) a line icon, not a tile
                        action.setProperty("toolsTile", "|".join(map(str, tile)))
                    except Exception:  # noqa: BLE001
                        log.warning("Tools: tile %s not drawn", tile[0], exc_info=True)
                inside = action.menu()
                if inside is not None and inside is not menu:
                    draw_tiles(inside)

        tools.aboutToShow.connect(lambda: draw_tiles())
        tools.before_ready = draw_tiles  # also when it shows (menu_look._ready), whichever way it opened

        def one(tile: tuple[str, str | None], text: str, slot):
            action = tools.addAction(words(text))
            tiles[action.text()] = tile
            action.triggered.connect(lambda _=False: slot())
            return action

        def several(tile: tuple[str, str | None], text: str, note: str, inside: list[tuple]):
            """An entry that opens a short list: (its tile, words, what it does) each. A press on the entry itself opens
            the first one's window."""
            sub = tiled(tools.addMenu(words(text)))
            sub.before_ready = lambda: draw_tiles(sub)  # its rows' tiles even if opened before Tools drew them
            tiles[sub.menuAction().text()] = tile
            sub.menuAction().setProperty(NOTE, note)
            sub.menuAction().setProperty(MAIN, lambda: inside[0][2]())
            for its_tile, label, slot in inside:
                action = sub.addAction(label)
                tiles[action.text()] = its_tile
                action.triggered.connect(lambda _=False, f=slot: f())
            return sub

        tools.heading(tt("Set Up"))
        one(("play", None), tt("Get Started"), self._get_started_from_menu)  # (Petal) not Sprouts' sprout
        doctor = one(("health", "green"), tt("Garden Check"), self._open_doctor)  # (Lichen b4) the window it opens is Garden Check, which holds Stream Doctor's findings
        doctor.setShortcut(QKeySequence("Ctrl+Shift+D"))

        tools.heading(words(tt("Chat & Viewers")))
        chat = [(("star", None), tt("AI…"), self.open_ai), (("star", None), tt("Rewards…"), self.open_rewards)]
        if has_chat_bot():
            chat.insert(0, (("chat", None), tt("Chat Bot…"), self.open_chat_bot))
        chat.insert(0, (("outline:shield", None), tt("Moderation…"), self.open_moderation))  # (user 12-28) first
        if tikfinity.SUPPORTED:  # TikFinity's desktop app is Windows only: Mac and Linux don't offer it
            chat.append((("plug", None), tt("TikFinity…"), self.open_tikfinity))
        several(("chat", None), tt("Chat"), tt("Moderation · Bot · AI · Rewards"), chat)
        # (0.8) Sprouts: When something happens (a reward, a !command, going live...), Do these steps
        one(("sprig", "amber"), tt("Sprouts"), self.open_sprouts)
        # (user 2026-12-15) the extension's setup page on Twitch says "Tools → Twitch Extension": it stays right here
        one(("people", None), tt("Twitch Extension"), self.open_twitch_extension)
        # (0.7 batch 2) one Phone & Guests window: Your Phones, Add a Phone, Guest Link. (Petal, build 16 row 28) under
        # Chat & Viewers: its own heading stood over one row of the same name
        one(("phone", "teal"), tt("Phone & Guests"), self.open_phone_guests)

        tools.heading(words(tt("Look & Sound")))
        several(("palette", None), tt("Brand Kit"), tt("Seeds · Lights"), [
            (("palette", None), tt("Brand Kit…"), self.open_brand_kit),
            (("leaf", "green"), tt("Seeds…"), self.open_seeds),
            (("bulb", None), tt("Lights…"), self.open_lights)])
        # (0.7) one Sound window holds devices, App Split and the loudness meter (#2234): one entry, no list
        one(("mixer", None), tt("Sound"), self.open_sound)
        one(("mic", "teal"), tt("Voices"), self.open_voices)  # (0.8) the voice changer
        # (user 12-27 "the cards", Petal pc-08) one row that opens the Plugins window: no sub-menu. A plugin's own
        # entries (register_tool) are buttons on its card there.
        self._plugins_entry = one(("plug", None), tt("Plugins"), lambda: self.open_plugins("yours"))

    # (V1 mockup) each menu's tile: icon and its colour
    MENU_ICONS = {"File": ("folder", "blue"), "Edit": ("edit", "slate"), "Panels": ("shapes", "teal"),
                  "Gardens": ("garden", "green"), "Paths": ("dest", "amber"), "Tools": ("wrench", "violet"),
                  "Help": ("info", "blue")}

    def menus_popup(self) -> QMenu:
        """The menu button's list: each menu of the menu bar, with its icon (File, Edit, Gardens, Paths, Tools,
        Help). The same menus, so everything in them, their keys and plugins' entries, is the same."""
        from sprigcast.app.menu_look import plain_words, top_list

        popup = top_list(self)
        theme.rounded_menus(popup)
        alert = getattr(self, "needs_you", None)
        for action in self.menuBar().actions():
            menu = action.menu()
            if menu is None:
                continue
            name = plain_words(action.text())
            entry = popup.addMenu(menu)
            entry.setText(name)
            icon, _colour = self.MENU_ICONS.get(name, ("shapes", "slate"))  # (12-26: menu rows wear line icons)
            entry.setIcon(row_icon(icon))
        if alert is not None:
            alert.menu_entry(popup)  # "Waiting for You (3)" first, while viewers' things wait for your yes
        return popup

    def _open_menus(self) -> None:
        button = self.menu_button
        popup = self.menus_popup()
        button.setChecked(True)
        try:
            width = popup.sizeHint().width()
            popup.exec(button.mapToGlobal(QPoint(button.width() - width, button.height() + 6)))
        finally:
            button.setChecked(False)
            popup.deleteLater()

    def _hide_menu_bar(self) -> None:
        """Off a Mac the menu bar is gone (the menu button has its menus). Its keys stay: each menu's actions
        with a key are the window's own too, since a hidden menu bar's keys stop working."""
        import sys

        bar = self.menuBar()
        if sys.platform == "darwin":
            return  # the Mac's own menu bar at the top of the screen stays

        def keyed(menu: QMenu) -> None:
            for action in menu.actions():
                if action.menu() is not None:
                    keyed(action.menu())
                elif not action.shortcut().isEmpty() and action not in self.actions():
                    self.addAction(action)

        for action in bar.actions():
            if action.menu() is not None:
                keyed(action.menu())
        bar.setVisible(False)

    def _run_plugin_tool(self, fn) -> None:
        try:
            fn(self.api)
        except Exception:
            log.exception("a plugin's Tools entry failed")
            self.statusBar().showMessage(tr("That plugin hit a problem (it's in the log)."), 6000)

    def export_report(self, target: Path | None = None, reveal: bool = True) -> Path | None:
        """File → Export report: one .zip with the recent logs, stream reports, crash notes, this PC and the
        settings that matter, private things hidden (app/tester_report.py), saved to the desktop and shown in
        its folder. Made on a worker: building it on the window's thread, after a save box that took a while to
        come up on its own, froze the window 310 ms on the PC (2026-11-18 pop-up sweep). Returns where it goes;
        it's there once self._report_future is done."""
        from sprigcast.app import tester_report
        from sprigcast.core import workers

        if self._report_future is not None and not self._report_future.done():
            self.statusBar().showMessage(tr("Still saving the report…"), 4000)
            return None
        if target is None:
            target = tester_report.default_folder() / tester_report.default_name()
        if target.suffix.lower() != ".zip":
            target = target.with_name(target.name + ".zip")
        # The worker reads a copy: the window may change the collection while the report is made.
        collection = self.collection.model_copy(deep=True)
        plugins_dir = self.plugins_dir
        self.statusBar().showMessage(tr("Saving the report…"))

        def make():
            try:
                tester_report.build(target, collection=collection, settings=QSettings(), plugins_dir=plugins_dir)
            except OSError as exc:
                return exc
            if reveal and sys.platform == "win32":
                import subprocess

                subprocess.Popen(["explorer", "/select,", str(target)])
            return None

        saved = _ReportSaved(self)
        saved.done.connect(lambda failed: self._report_saved(target, failed, reveal, saved),
                           Qt.ConnectionType.QueuedConnection)  # emitted on the worker
        self._report_future = workers.run(lambda: saved.done.emit(make()), name="export report")
        return target

    def _report_saved(self, target: Path, failed: OSError | None, reveal: bool, saved) -> None:
        saved.deleteLater()
        if failed is not None:
            log.warning("report: couldn't save %s: %s", target.name, failed)
            self.statusBar().showMessage(tr("Couldn't save the report: {value}", value=failed.strerror or failed), 8000)
            return
        log.info("report exported")
        where = "Report saved to your Desktop" if target.parent.name.lower() == "desktop" else "Report saved"
        self.statusBar().showMessage(tr("{where}: {name}", where=where, name=target.name), 8000)
        if reveal and sys.platform != "win32":
            open_folder(target.parent)

    def report_problem(self):
        """Help → Send feedback: "Help SprigCast Grow" (app/feedback_card.py): a bug, an idea or a question, with
        pictures, a screenshot or a short clip, sent with the log (app/problem_report.py)."""
        from sprigcast.app import feedback_card

        return feedback_card.ask(self)

    def _ask_trim(self) -> None:
        """File → Trim and Export (C1): cut a recording or replay down and save it as an MP4, or as a vertical clip."""
        from sprigcast.app.trim_window import ask_trim

        ask_trim(self, self._recordings_folder())

    def _ask_repot(self) -> None:
        """File → Repot as MP4: pick recordings (MKV, FLV, MOV, TS) and copy each into an MP4 beside it."""
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Repot as MP4", str(self._recordings_folder()), "Videos (*.mkv *.flv *.mov *.ts);;All files (*)")
        files = [Path(p) for p in paths if Path(p).suffix.lower() != ".mp4"]
        if files:
            self.repot(files)

    def repot(self, files: list[Path], delete_original: bool = False, then=None):
        """Remux each file into an MP4 next to it on a background thread (no re-encoding, so it takes seconds
        and keeps the quality), then say how it went in the status bar."""
        from sprigcast.output.naming import remux_later

        word = "file" if len(files) == 1 else "files"
        self.statusBar().showMessage(tr("Repotting {value} {word} as MP4…", value=len(files), word=word))
        reporter = _Repotted(self)
        reporter.done.connect(lambda made: self._repotted(files, made, reporter, then),
                              Qt.ConnectionType.QueuedConnection)  # emitted on the repot thread
        return remux_later(files, delete_original, done=reporter.done.emit)

    def _repotted(self, files: list[Path], made: list, reporter, then=None) -> None:
        reporter.deleteLater()
        if then is not None:
            then(made)
        missed = len(files) - len(made)
        if not missed:
            text = f"Repotted {made[0].name}" if len(made) == 1 else f"Repotted {len(made)} files as MP4"
        else:
            text = f"Couldn't repot {missed} of {len(files)} (details in the log)"
        self.statusBar().showMessage(tr(text), 10000)

    def _open_discord(self) -> None:
        """Help → Get help on Discord: the SprigCast server's invite in the browser."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from sprigcast.app.support import DISCORD_URL

        QDesktopServices.openUrl(QUrl(DISCORD_URL))

    def _open_tip_page(self) -> None:
        """Help → Support SprigCast: what the project is and why a tip helps, then Close or the tip page."""
        from sprigcast.app.support import support_dialog

        dialog = support_dialog(self)
        modal(dialog)

    def _show_garden_file(self) -> None:
        """Explorer, open on this garden's file and with it selected."""
        self._reveal(Path(self.scenes_path))

    def _reveal(self, path: Path) -> None:
        """Explorer, open on the file's folder with the file selected."""
        if sys.platform == "win32" and path.exists():
            import subprocess

            subprocess.Popen(["explorer", "/select,", str(path)])
            return
        open_folder(path.parent)

    def shortcut_lines(self) -> list[tuple[str, str]]:
        """(keys, what) for Help → Keyboard shortcuts: every menu action with a shortcut, plus canvas moves."""
        lines: list[tuple[str, str]] = []

        def walk(menu: QMenu, prefix: str) -> None:
            for action in menu.actions():
                if action.menu() is not None:
                    walk(action.menu(), prefix)
                elif action.shortcut().toString():
                    lines.append((action.shortcut().toString(QKeySequence.SequenceFormat.NativeText),
                                  f"{prefix}{action.text().replace('&', '')}"))

        for top in self.menuBar().actions():
            if top.menu() is not None:
                walk(top.menu(), "")
        lines += [("Ctrl+1", "Live"), ("Ctrl+2", "Build"), ("Ctrl+K", "Search"), ("Ctrl+,", "Settings"),
                  ("Ctrl + wheel", "Zoom the canvas"), ("Space + drag, middle drag", "Pan the canvas"),
                  ("Ctrl+0", "Fit the canvas"), ("Alt + drag a side", "Crop"),
                  ("Ctrl+C", "Copy sprigs"), ("Ctrl+V", "Paste sprigs"), ("Ctrl+D", "Duplicate sprigs"),
                  ("Ctrl+Shift+V", "Paste as separate sprigs"),
                  ("Ctrl+Alt+C", "Copy a sprig's filters"), ("Ctrl+Alt+V", "Paste filters onto a sprig"),
                  ("Shift + drag a corner", "Free shape (or keep it, if Keep Its Shape is off)")]
        seen, unique = set(), []
        for keys, text in lines:
            if (keys, text) not in seen:
                seen.add((keys, text))
                unique.append((keys, text))
        return unique

    def _show_shortcuts(self) -> None:
        from sprigcast.app.shortcuts_window import ShortcutsWindow

        modal(ShortcutsWindow(self.shortcut_lines(), self))

    def _show_about(self) -> None:
        from sprigcast.app.about import show_about

        show_about(self)

    def _fill_docks_menu(self) -> None:
        """Each panel this screen offers (ticked when shown), then Web panels… and Reset panels."""
        self.panels.fill_menu(self.docks_menu, [self.custom_docks_action, self.reset_layout_action])

    def _edit_custom_docks(self) -> None:
        if not custom_docks.web_engine_available():
            msgbox.warning(self, tr("SprigCast"), tr("Web panels need SprigCast's page helper, which isn't installed."))
            return
        dialog = custom_docks.CustomDocksDialog(custom_docks.load(), self)
        if modal(dialog):
            custom_docks.apply(self, dialog.result_docks())

    # Engine link ------------------------------------------------------------

    def _refresh_meter(self) -> None:
        self.last_resources = self.meter.sample()
        self.stats_panel.remember(cpu=self.last_resources.get("cpu"))
        self._watch_encoders()
        self.meter_label.setText(describe(self.last_resources))
        self.live_side.stats.setText(describe(self.last_resources))
        warning = ram_warning(self.last_resources)
        self._refresh_garden(bool(warning))
        style = f"color: {theme.WARN}" if warning else ""
        if self.meter_label.styleSheet() != style:  # every 2 s: restyle only when the warning comes or goes
            self.meter_label.setStyleSheet(style)
        self.meter_label.setToolTip(tr(warning or self._meter_tip))
        if warning and not self._warned_ram:
            log.warning(warning)
            self._warn_note(warning, 12000)
        self._warned_ram = bool(warning)
        self._check_busy_pc()
        from sprigcast.core import pacing

        pacing.SHOW_ON = self.streaming is not None or self.recording is not None
        pacing.hold_working_set(pacing.SHOW_ON)  # low-memory PCs only

    def _undrawn_share(self) -> float:
        """The share of the stream's frames the engine left undrawn since the last look (0 to 1)."""
        from sprigcast.core.scene import drawing_fps

        now, late = time.monotonic(), int(getattr(self.engine, "late_ticks", 0) or 0)
        before = getattr(self, "_undrawn_seen", None)
        self._undrawn_seen = (now, late)
        if before is None or now <= before[0] or late < before[1]:
            return 0.0
        frames = (now - before[0]) * max(1, drawing_fps(self.collection.canvases))
        return min(1.0, (late - before[1]) / frames)

    def _ease_previews(self, gpu: float | None, undrawn: float = 0.0) -> None:
        """A graphics card that stays pinned gets the previews at 15 a second until it calms down: on a hybrid
        laptop each preview frame also crosses to the chip the screen is on (CRGPlays, 2026-11-27: the card was
        pinned at 100% and the render thread waited on it 593 times while SprigCast's own frame work took 2 ms).
        The stream and the recording aren't touched.

        A card still pinned with the previews at 15 gets them at PREVIEW_SLOW_FPS: what it can draw goes to the
        stream first (Mikedog151's Radeon R2 with a capture card, 2026-11-27: 97-100% for half an hour at 15)."""
        now = time.monotonic()
        behind = undrawn >= PREVIEW_EASE_UNDRAWN  # the engine is leaving frames undrawn for the card
        pinned = (gpu is not None and gpu >= PREVIEW_SLOW_PCT) or behind
        if not pinned:
            self._gpu_pinned_since = None
        elif getattr(self, "_gpu_pinned_since", None) is None:
            self._gpu_pinned_since = now
        hot = (gpu is not None and gpu >= PREVIEW_EASE_PCT) or behind
        calm = (gpu is None or gpu < PREVIEW_CALM_PCT) and undrawn < PREVIEW_CALM_UNDRAWN
        from sprigcast.app.lowend import software_drawing
        from sprigcast.render import card

        cpu_draws = software_drawing(card.RENDERER)  # llvmpipe: no card, the CPU draws
        drawer = f"the CPU's drawing ({cpu_draws})" if cpu_draws else "graphics card"
        why = (f"{drawer} behind ({100 * undrawn:.0f}% of frames not drawn)" if behind
               else f"graphics card at {gpu or 0:.0f}%")
        if not hot:
            self._gpu_hot_since = None
        elif getattr(self, "_gpu_hot_since", None) is None:
            self._gpu_hot_since = now
        if not calm:
            self._gpu_calm_since = None
        elif getattr(self, "_gpu_calm_since", None) is None:
            self._gpu_calm_since = now
        eased = getattr(self, "_previews_eased", False)
        if not eased and hot and now - self._gpu_hot_since >= PREVIEW_EASE_AFTER_S:
            from sprigcast.app import gpu_usage

            self._previews_eased = True
            self._eased_behind = behind
            log.info("%s for %.0f s: previews at 15 a second until it calms down%s",
                     why, PREVIEW_EASE_AFTER_S,
                     "" if cpu_draws else f"; by card: {gpu_usage.cards_line() or 'unknown'}")
        elif eased and calm and getattr(self, "_eased_behind", False) and getattr(self, "_previews_slow", False) \
                and now - self._gpu_calm_since >= PREVIEW_CALM_AFTER_S:
            self._previews_slow = False  # a step at a time: 15 a second now, 30 after another calm spell
            self._gpu_calm_since = now
            log.info("%s caught up: previews back to 15 a second", drawer)
        elif eased and calm and now - self._gpu_calm_since >= (
                PREVIEW_CALM_AFTER_BEHIND_S if getattr(self, "_eased_behind", False) else PREVIEW_CALM_AFTER_S):
            self._previews_eased = self._previews_slow = self._eased_behind = False
            log.info("%s calm again: previews back to 30 a second", drawer)
        elif eased and pinned and not getattr(self, "_previews_slow", False) \
                and now - self._gpu_pinned_since >= PREVIEW_SLOW_AFTER_S:
            self._previews_slow = True
            self._eased_behind = self._eased_behind or behind
            log.info("still %s with the previews at 15 a second: previews at %d a second until it calms down",
                     why, PREVIEW_SLOW_FPS)

    def _watch_gpu_hogs(self) -> None:
        """Another app using the graphics card in bursts while frames go undrawn (busy_pc.GpuHogWatch): named once
        the GPU meter's per-app reads line up with the missed frames, from the reads the meter takes anyway."""
        from sprigcast.app import busy_pc, gpu_usage

        counter = gpu_usage._counter
        read_at = getattr(counter, "read_at", 0.0) if counter else 0.0
        if not read_at or read_at == getattr(self, "_hog_read_at", 0.0):
            return  # no new read (or no counters: not Windows)
        self._hog_read_at = read_at
        late = int(getattr(self.engine, "late_ticks", 0) or 0)
        undrawn, self._hog_late = max(0, late - getattr(self, "_hog_late", late)), late
        watch = getattr(self, "_hog_watch", None)
        if watch is None:
            watch = self._hog_watch = busy_pc.GpuHogWatch()
        due = watch.feed(undrawn, list(counter.processes))
        if due is None:
            return
        pid, frames, reads = due

        def look() -> None:
            import psutil

            try:
                name = psutil.Process(pid).name()
            except Exception:  # noqa: BLE001 (gone already: nothing to name)
                return
            from sprigcast.core import processes

            try:
                mine = busy_pc._own_family(os.getpid(), {p.pid: p.parent for p in processes.snapshot()})
            except OSError:
                mine = {os.getpid()}
            if pid in mine or busy_pc.system_part(name) \
                    or name.lower() in busy_pc.IGNORE:
                log.info("graphics card: %d frames missed in %d reads while %s used it (%s, not named)", frames,
                         reads, name, "SprigCast's own" if pid in mine else "the system's own")
                watch.let_off(pid)
                return
            speech = busy_pc.runs_speech_on_card(pid)
            note = busy_pc.hog_message(busy_pc.friendly(name), frames, busy_pc.HOG_WINDOW_S / 60, speech)
            log.info("graphics card shared: %s (pid %d%s) used it in %d of the reads with frames missed",
                     name, pid, ", speech to text on the card" if speech else "", reads)
            self._busy_note = note

        from sprigcast.core import workers

        workers.run(look, name="gpu-hog")

    def _keep_up(self, cpu: float | None) -> None:
        """Live to several places on a PC that can't make every frame for them: say it once, with what helps
        (app/keep_up.py, report SC-QEEB52). Only words: a live stream is never changed by itself."""
        from sprigcast.app import keep_up

        watch = getattr(self, "_keep_up_watch", None)
        if watch is None:
            watch = self._keep_up_watch = keep_up.KeepUpWatch()
        session = self.streaming
        if session is None:
            watch.reset()
            return
        said = watch.feed(list(getattr(session, "streamers", []) or []), cpu)
        if said is None:
            return
        title, detail = said
        log.warning("%s: %s", title, detail)
        self._saved_note(title, detail=detail, kind="warn", link="Places",
                         on_click=lambda: self._set_mode("live"), ms=20000)

    def _check_busy_pc(self) -> None:
        """When the whole PC stays busy, name the other apps using it (looked up off the UI thread)."""
        from sprigcast.app import busy_pc

        note = getattr(self, "_busy_note", None)
        if note:
            self._busy_note = None
            log.warning(note)
            self._warn_note(note, 12000)
        try:
            import psutil

            cpu = psutil.cpu_percent(None)  # whole PC since the last call (every couple of seconds)
        except Exception:
            cpu = None
        gpu = self.meter.gpu_pct
        self._keep_up(cpu)
        self._ease_previews(gpu, self._undrawn_share())
        self._watch_gpu_hogs()
        watch = getattr(self, "_busy_watch", None)
        if watch is None:
            watch = self._busy_watch = busy_pc.BusyWatch()
        if watch.feed(cpu, gpu):
            if gpu is not None and gpu >= busy_pc.BUSY_PCT:
                from sprigcast.app import gpu_usage

                log.info("graphics load by card: %s", gpu_usage.cards_line() or "unknown")

            own = (getattr(self, "last_resources", None) or {}).get("cpu")  # SprigCast and its helpers

            def look() -> None:
                self._busy_note = busy_pc.busy_message(busy_pc.heavy_apps(), cpu, gpu, own)

            from sprigcast.core import workers

            workers.run(look, name="busy-pc")
        spike = getattr(self, "_spike_watch", None)
        if spike is None:
            spike = self._spike_watch = busy_pc.spike_watch()
        if spike.feed(cpu, None):
            on_air = self.streaming is not None or self.recording is not None

            def name_them() -> None:
                apps = busy_pc.heavy_apps(with_use=True)
                log.info(busy_pc.spike_line(apps, cpu))
                # On air, a job of Windows' own that can wait is said at once, not after a busy minute.
                jobs = busy_pc.background_jobs(apps) if on_air else []
                if jobs and time.monotonic() - getattr(self, "_job_said", float("-inf")) >= busy_pc.WARN_EVERY_S:
                    self._job_said = time.monotonic()
                    self._busy_note = tr("Your {machine} is busy (CPU {cpu}%). ", machine=busy_pc.MACHINE, cpu=format(cpu or 0, ".0f")) + tr(busy_pc.job_message(*jobs[0]))

            from sprigcast.core import workers

            workers.run(name_them, name="busy-pc-log")

    def _preview_mode(self) -> str:
        """Preview off (right-click on Live, or Settings): the Live screen's previews are off any time; Build keeps
        drawing (you're placing things there). Preview while live (Smooth, Light, Off) is how both draw while
        live or recording, as before."""
        known = getattr(self, "_preview_live", None)
        if known is None:
            from sprigcast.app.settings_window import preview_choice, preview_on

            known = self._preview_live = (preview_on(), preview_choice())
        shown, choice = known
        if not shown and self.mode != "build":
            return "off"
        if self.streaming is None and self.recording is None:
            return "smooth"
        return choice

    def _watched_previews(self) -> frozenset[str]:
        """Previews on screen right now; the engine skips copying back the rest (or everything when minimised)."""
        projected = {p.canvas_id for p in self.projectors if p.view is None}
        if self.isMinimized() or not self.isVisible():
            return frozenset(projected)  # a projector keeps showing while the main window is down
        keys = projected | {cid for cid, p in self.previews.items() if p.isVisible() and p.width() > 1}
        if self.mode == "build":  # a canvas showing the bloom being edited doesn't show its on-air picture:
            edited = {cid for cid in self.engine.staged if self.previews[cid].isVisible()}  # that one isn't copied
            keys = (keys - (edited - projected)) | {f"next:{cid}" for cid in edited}
        if self.part_preview.isVisible() or self.in_place is not None:
            keys.add("part")
        return frozenset(keys)

    def _preview_pixel_sizes(self) -> dict[str, tuple[int, int]]:
        """How many physical pixels each preview's canvas area covers, so the engine copies no more."""
        sizes = {}
        edited = [(f"next:{c}", self.previews[c]) for c in self.engine.staged] if self.mode == "build" else []
        for key, preview in [*self.previews.items(), *edited]:
            if preview.isVisible():
                r, dpr = preview.canvas_rect(snap=False), preview.devicePixelRatioF()  # never from the last picture
                aw, ah = preview.aspect  # zoomed in, never ask for more pixels than the canvas has
                if _hybrid():  # each preview picture comes back off the card: at most 1280x720 of it
                    dpr *= min(1.0, HYBRID_PREVIEW[0] / max(1.0, r.width() * dpr),
                               HYBRID_PREVIEW[1] / max(1.0, r.height() * dpr))
                dpr *= sharp_screen_cap(r.width(), r.height(), dpr)
                # (round: a rect on whole pixels times the screen's scale lands a hair under the whole number)
                sizes[key] = (min(round(r.width() * dpr), int(aw)), min(round(r.height() * dpr), int(ah)))
        for projector in [p for p in self.projectors if p.view is None]:  # a screen's worth of pixels
            pw, ph = projector.pixel_size()
            old = sizes.get(projector.canvas_id, (0, 0))
            sizes[projector.canvas_id] = (max(old[0], pw), max(old[1], ph))
        return sizes

    def _flip_back_hand_hangs(self) -> None:
        """A Hang switched on in the Filters window flips back after its "Flip back after", as a redeem's does:
        switched off, so the Filters window shows it off too (row 105)."""
        from sprigcast.core.filters import hand_hangs_due

        due = {getattr(flt, "id", None) for flt in hand_hangs_due()}
        if not due:
            return
        # The engine draws from a copy: the filter is found again by its id in the garden (a source's own, or one
        # placement's in a bloom).
        col = self.collection
        found = [f for s in col.sources for f in s.filters] + [
            f for scene in col.scenes for item in scene.items for f in getattr(item, "effects", ())]
        hung = [f for f in found if f.kind == "hang" and f.enabled and f.id in due and "until" not in f.settings]
        if not hung:
            return
        for flt in hung:
            flt.enabled = False
        log.info("Hang: %d switched on by hand flipped back after its time", len(hung))
        self._changed()
        self._refresh_sources()

    def _poll_engine(self) -> None:
        from sprigcast.app.menu_look import note_poll

        began = time.perf_counter()
        try:
            self._poll_engine_now()
        finally:
            note_poll(began)  # (a menu coming up runs this in its own loop)

    def _say_resized(self, before: dict, now: dict) -> None:
        """(Dew, build 17 live test: the log never said a sprig's box changed size by itself) one light line per leaf
        whose own size changed, at most every RESIZE_SAY_S for the same leaf; its kind and sizes, never its name."""
        import time

        changed = resized_by_itself(before, now)
        if not changed:
            return
        said = self.__dict__.setdefault("_resize_said", {})
        at = time.monotonic()
        kinds = {s.id: s.kind for s in self.collection.sources}
        for sid, was, size in changed:
            if at - said.get(sid, -RESIZE_SAY_S) < RESIZE_SAY_S:
                continue
            said[sid] = at
            log.info("preview: a %s leaf's box changed size by itself, %dx%d -> %dx%d", kinds.get(sid, "gone"),
                     was[0], was[1], size[0], size[1])

    def _engine_events(self):
        """The engine's news since the last poll. (Dew, build 17 live: a right-click menu held the window 355 and
        686 ms while the poll worked out every sprig's box and crop from a SourceInfo) while a menu or other pop-up
        is up, the newest SourceInfo waits until it has gone; frames, sound levels and the rest go on as ever."""
        from PySide6.QtWidgets import QApplication

        up = QApplication.activePopupWidget() is not None
        held = getattr(self, "_info_held", None)
        if held is not None and not up:
            self._info_held = None
            waited = 1000 * (time.monotonic() - self._info_held_at)
            if waited >= 500:
                # (Dew, build 18) by design, not a fault: the time the menu was open
                log.info("preview: sprig sizes waited for a menu (open %.1f s), read as it closed", waited / 1000)
            yield held
        while True:
            try:
                event = self.engine.events.get_nowait()
            except queue.Empty:
                return
            if up and isinstance(event, SourceInfo):
                if getattr(self, "_info_held", None) is None:
                    self._info_held_at = time.monotonic()
                self._info_held = event  # (only the newest counts: each one is the whole picture)
                continue
            yield event

    def _poll_engine_now(self) -> None:
        tray = getattr(self, "tray", None)
        if tray is not None and tray.icon is not None:
            tray.show_state(self.streaming is not None, self.recording is not None)
        dot = task_dot()  # (user 2027-01-01) the taskbar icon's red dot while live or recording
        if dot is not None:
            dot.show(self.streaming is not None, self.recording is not None, self)
        from sprigcast.core import showing

        # Hide After cards stay up in Build so they can be placed and styled; never while anything goes out.
        showing.EDITING = self.mode == "build" and self.streaming is None and self.recording is None
        for projector in self.projectors:
            if projector.view is not None:
                projector.take_pending()
        mode = self._preview_mode()
        fps = 15 if mode == "light" or getattr(self, "_previews_eased", False) or _hybrid() else 30
        if getattr(self, "_previews_slow", False):
            fps = PREVIEW_SLOW_FPS
        if getattr(self.engine, "preview_fps", fps) != fps:
            self.engine.preview_fps = fps
        off = mode == "off"
        for preview in self.previews.values():
            if preview.paused != off:
                preview.paused = off
                preview.update()
        self._flip_back_hand_hangs()
        watched = self._watched_previews()
        if off:  # Preview while live: Off. Projectors still draw (they're what you asked to see).
            watched = watched_with_preview_off(watched, self.previews, self.projectors)
        if watched != self.engine.previews:
            self.engine.previews = watched
        may_ease = not watched and not plugin_hooks.levels_followed()  # (a move on air to the sound: in time)
        if self._may_ease != may_ease:
            self._may_ease = may_ease
            self._pace_poll()
        self._rest_untouched()
        # Measured four times a second, not on every poll: it asks Qt for each preview's size and screen scale
        # while holding Python's lock, which the render thread was seen waiting for (PC soak 2026-11-19).
        measured = time.monotonic()
        if measured - getattr(self, "_sizes_measured", 0.0) >= 0.25:
            self._sizes_measured = measured
            sizes = self._preview_pixel_sizes()
            if sizes != self.engine.preview_sizes:
                self.engine.preview_sizes = sizes
        for canvas_id, mailbox in list(self.engine.frames.items()):
            frame = mailbox.take()
            if frame is None:
                continue
            self.engine.preview_rate.shown(canvas_id)
            view = self.engine.staged if self.mode == "build" else {}
            for projector in self.projectors:
                if projector.view is None and projector.canvas_id == canvas_id:
                    projector.set_frame(frame.data, frame.width, frame.height)
            if canvas_id in self.previews:
                if canvas_id not in view:  # else the preview shows the bloom being edited (next:)
                    self.previews[canvas_id].set_frame(frame.data, frame.width, frame.height, frame.canvas_size)
            elif canvas_id.startswith("next:") and canvas_id[5:] in view:
                self.previews[canvas_id[5:]].set_frame(frame.data, frame.width, frame.height, frame.canvas_size)
        part_frame = self.engine.part_frames.take()
        if part_frame is not None:
            self.engine.preview_rate.shown("part")
        if part_frame is not None and part_frame.canvas_id == self.part_preview.canvas_id:
            self.part_preview.set_frame(part_frame.data, part_frame.width, part_frame.height)
        elif part_frame is not None and self.in_place is not None and part_frame.canvas_id == f"part:{self.in_place[3]}":
            self.previews[self.in_place[0]].set_inner_frame(part_frame.data, part_frame.width, part_frame.height)
        levels: dict = {}  # the loudest of each sound since the last poll: the meters move once, however many came
        for event in self._engine_events():
            if isinstance(event, Stats):
                self._last_stats = event
                self.stats_panel.remember(frame_ms=event.render_ms)
                if self.stats_strip.is_open():
                    self._refresh_stats_panel()
                self._show_render_health(event)
            elif isinstance(event, AudioLevels):
                heard = self.__dict__.setdefault("_heard_at", {})
                now = time.monotonic()
                self._last_levels = (now, event.levels)  # Tools → Sound → Devices shows them
                from sprigcast.app import ready

                ready.note_levels(heard, event.levels, now)  # above the hiss: something was heard
                for sid, level in event.levels.items():
                    if sid not in levels or level[0] > levels[sid][0]:
                        levels[sid] = level
                self.peak_watch.feed(event.levels)
                self.control.meters(event.levels)  # only when a connected app asked for meters
                from sprigcast import anywhere_peek

                anywhere_peek.remember(event.levels)  # a phone's Peek reads the last ones
                if plugin_hooks._LEVEL_WATCHERS:  # plugins following sound levels (register_level_watcher)
                    plugin_hooks.levels_heard(self.api, event.levels)
            elif isinstance(event, SourceInfo):
                sized = set(event.sizes) != set(self.source_sizes)
                self._say_resized(self.source_sizes, measured_sizes(event))
                self.source_sizes, self.source_statuses = event.sizes, event.statuses
                self._say_picture_leaves()
                # An empty chat counts as idle too: Build shows its sample lines (Dew, 0.6 test build 4)
                self.source_idle = frozenset(getattr(event, "idle", frozenset())) | frozenset(
                    sid for sid, st in event.statuses.items() if st == "waiting for chat")
                self.source_asleep = frozenset(getattr(event, "asleep", frozenset()))
                desk = frozenset(sid for sid, st in event.statuses.items() if st == DESKTOP_SOUND)
                if desk != getattr(self, "_desktop_sounds", frozenset()):
                    self._desktop_sounds = desk  # a page's sound went to desktop audio: the Sound card says so
                    self._refresh_audio_soon()
                if self._start_sizes:
                    self._place_new_sources(event.sizes)
                self._say_share_question(event.statuses)
                self._say_lost_sounds(event.statuses)
                self._say_sound_notes()
                turned = self._turn_phone_screens(event.sizes, event.statuses) | self._turn_phone_cameras()
                turned = self._follow_hdr() or turned
                card_sizes = measured_sizes(event)  # not a card's start width before it first drew
                samples = self._idle_samples()
                # (user 2026-12-19 "the border does not actually cover the leaf properly") a card that hasn't drawn yet
                # reports a start width (Ad Break 560) while its sample, and the card itself, are wider (638): its box,
                # its sprig's crop and its selection follow the sample until the real card has drawn
                drawn_sizes = sample_sizes(samples, getattr(event, "unmeasured", frozenset()))
                # ...for the box and selection only: never to move or save its places. A sample isn't the card (its
                # words differ), so places laid out for it moved again once the real card drew, and were saved there
                # (Maple, Mac build 21: Hydration 216 -> 94, Streamer Punishments 0 -> 191 on first opening T Plugins)
                moved, touched = self.collection.keep_cards_put(card_sizes)  # a clock card's box grew or shrank
                # a plugin card's crop follows its card (#1308; lost when V1 joined main, so boxes kept an old card's
                # size: user 2026-12-08 "why is the outline longer than the actual overlay")
                moved = self.collection.hug_cards(card_sizes) or moved or turned
                # ...and one placed whole gets its crop: added before its size was known, or by an older version
                moved = self.collection.fit_boxes(card_sizes, event.sizes) or moved
                moved = self.collection.fit_tickers() or moved  # a Bottom Ticker chat runs the canvas's full width
                if moved:
                    self._changed(by_itself=True)  # its places moved so the card stays put
                elif touched:
                    self._settings_changed(touched)  # only the width it's laid out for: the light way
                shown_sizes = {**self.source_sizes, **drawn_sizes} if drawn_sizes else self.source_sizes
                # (user 12-27) a plugin's sample shows on Build only while its right-click Show Sample is on (or
                # for a right-click Preview): its box keeps the sample's size either way
                self._all_samples = samples
                samples = self._samples_on(samples)
                for preview in [*self.previews.values(), self.part_preview]:
                    preview.sizes, preview.statuses = shown_sizes, self.source_statuses
                    preview.samples = samples
                    preview.edge_only = self._edge_only()
                    preview.idle_ids = self.source_idle
                    # (the sprig editor's preview is "part:<id>": its sprigs are drawn in the layout for the canvas
                    # of the shape being edited; the horizontal one's places showed on a vertical sprig, user 12-16)
                    edited = getattr(preview, "scene", None)
                    preview.sprig_insides = self._sprig_insides(
                        edited.canvas if edited is not None else preview.canvas_id, samples)
                    preview.shown_area = self._snap_area(edited)
                self._follow_inks(shown_sizes, samples)
                self._refresh_source_labels()
                selected = self._item()
                shown = getattr(self, "_problem_for", None)  # (source, status) the Properties card last showed
                if selected is not None and shown is not None and shown[0] == selected.source and \
                        shown[1] != self.source_statuses.get(selected.source, ""):
                    # its state changed under the card: a picture picked after "no picture picked" kept saying
                    # so (Ubuntu VM, build 31, row 176)
                    self._refresh_properties()
                if selected is not None and selected.source in self.source_sizes and \
                        self._spin_key(selected) != getattr(self, "_spin_shown", None) and \
                        not any(box.hasFocus() for box in self.spin.values()):  # (never under your typing)
                    # its size became known, or changed (a 4K picture's first size, then its real one), or it was
                    # placed again: X 20000, Y 12150, W 4000, H 2430 stayed for a picture drawn right (row 186)
                    self._updating = True
                    self._show_spin_values(selected)
                    self._updating = False
            elif isinstance(event, EngineError):
                graphics = event.graphics
                # No picture at all stays said until SprigCast closes (it went after 10 s, and a virtual PC with
                # no graphics driver showed a black preview and nothing else, test build 16, 2026-11-28).
                from sprigcast import sprigcore

                if graphics and event.message == sprigcore.missing_message():
                    # (Petal, build 16 row 14) the window's red engine line already says it and how to fix it: a
                    # second, blue line without "Install SprigCast again" stayed beside it
                    log.info("graphics: engine file missing; its red line says it, not the status bar")
                else:
                    self.statusBar().showMessage(event.message.split("\n")[0], 0 if graphics else 10000)
                if graphics:
                    log.warning("graphics: no picture; telling the streamer: %s", " ".join(event.message.split()))
                    msgbox.critical(self, tr("SprigCast"), event.message)
                    log.info("graphics: the message was answered")
        if levels:
            self._move_meters(levels)
        if self.recording is not None:
            self._refresh_recording_status()
        if self.streaming is not None:
            self._refresh_stream_status()
        self._muted_talk_tick()
        awake.hold(self.recording is not None or self.streaming is not None)

    def _move_meters(self, levels: dict) -> None:
        """The sound meters on screen, at the loudest reading since the last poll. Not while the window is minimised or in the tray."""
        if self.isVisible() and not self.isMinimized():
            if theme.bursting():
                pass  # a pop-up opening: the meters skip a few beats (moving them was 69 ms of its build)
            elif self.mode == "live":
                self.live_side.set_levels(levels)
            else:
                self.sound_strips.set_levels(levels)
        for pop in (getattr(self, "_sound_pop", None), self.live_side.sound.pop):  # a sound's settings, open: its Hear It
            if pop is not None:
                pop.show_levels(levels)

    def _muted_talk_tick(self) -> None:
        """Twice a second: a muted mic that hears you talk while live or recording says "You're muted" (Q1)."""
        now = time.monotonic()
        if now - getattr(self, "_muted_talk_at", 0.0) < 0.5:
            return
        self._muted_talk_at = now
        talk = getattr(self, "muted_talk", None)
        on_air = self.recording is not None or self.streaming is not None
        if talk is None:
            if not on_air:
                return
            from sprigcast.audio.muted_talk import MutedTalk

            talk = self.muted_talk = MutedTalk()
        for name in talk.sync(self.collection.sources, on_air):
            log.info("sound: %s is muted but hears talking", name)
            self.muted_talk_heard.emit(name)
            self._warn_note(tr("You're muted. {name} hears you talking but is muted.", name=name), 8000)
            self.live_stage.card.show_muted(name, lambda n=name: self._unmute_named(n))

    def _unmute_named(self, name: str) -> None:
        """Unmute on the "You're Muted" note: the muted sound of that name, as its own mute button would."""
        for source in self.collection.sources:
            if (getattr(source, "name", None) or source.id) == name and (source.settings or {}).get("muted"):
                self._on_sound_changed(source.id, {"muted": False})  # (the Sound card catches up by itself)
                return

    def _send_whole(self, another_garden: bool = False) -> None:
        hear_plugins(self.collection)
        self._engine_dump = None  # the next send is whole too: the engine's copy isn't the last one compared
        self.engine.send(ReplaceCollection(_with_draft(self, self.collection.snapshot()), another_garden))

    def _follow_inks(self, sizes: dict[str, tuple], samples: dict[str, tuple]) -> None:
        """What the picked leaf's border goes round (app/leaf_border.py): the solid part of each text and plugin card in
        the open bloom or sprig. Read once per size and settings, one picture a report, and only in Build."""
        from sprigcast.app import leaf_border
        from sprigcast.app.settings_dialog import _store_plugin
        from sprigcast.core.source import source_class

        scene = self._scene() if self.mode == "build" else None
        known = self.__dict__.setdefault("_inks", {})  # source id -> (what it was read for, its ink)
        if scene is None:
            known.clear()
            return
        configs = {c.id: c for c in self.collection.sources}
        out: dict[str, tuple] = {}
        asked = False
        for item in scene.items:
            config, placed = configs.get(item.source), None
            part = self.collection.part_of(config) if config is not None else None
            if part is not None:  # a plugin's own sprig: its one card, where it sits in the sprig
                shown = [i for i in self.collection.shape_for(part, scene.canvas).items if i.visible]
                placed = shown[0] if len(shown) == 1 else None
                config = configs.get(placed.source) if placed is not None else None
            size = sizes.get(config.id) if config is not None else None
            if not size or min(size) <= 0 or not item.visible:
                continue
            if config.kind != "text" and not _store_plugin(source_class(config.kind)):
                continue
            sample = samples.get(config.id, (None, ""))[0]
            key = (tuple(size), id(config.settings), id(sample) if sample is not None else 0)
            have = known.get(config.id)
            if have is None or have[0] != key:
                if sample is not None and hasattr(sample, "isNull"):
                    ink = leaf_border.ink_of_image(sample)
                    known[config.id] = (key, leaf_border.scaled(ink, (sample.width(), sample.height()), size))
                elif not asked:
                    asked = True
                    self._read_ink(config.id, key, size)
            ink = known.get(config.id, (None, None))
            if ink[1] is None or ink[0][0] != tuple(size):
                continue
            if placed is None:
                out[item.source] = ink[1]
            elif not placed.rotation and not placed.bounded:
                left, top, right, bottom = ink[1]
                cl, ct, cr, cb = placed.crop
                out[item.source] = (placed.x + (max(left, cl) - cl) * placed.scale,
                                    placed.y + (max(top, ct) - ct) * placed.sy,
                                    placed.x + (min(right, size[0] - cr) - cl) * placed.scale,
                                    placed.y + (min(bottom, size[1] - cb) - ct) * placed.sy)
        for preview in (*self.previews.values(), self.part_preview):
            if preview.scene is scene and preview.inks != out:
                preview.inks = dict(out)
                preview.update()

    def _read_ink(self, source_id: str, key: tuple, size: tuple) -> None:
        """One leaf's own picture from the engine, for _follow_inks. Its answer comes on another thread."""
        from sprigcast.app import leaf_border

        known = self._inks

        def got(pixels) -> None:
            ink = leaf_border.ink_of(pixels) if pixels is not None else None
            known[source_id] = (key, leaf_border.scaled(ink, (pixels.shape[1], pixels.shape[0]), size)
                                if ink is not None else None)

        self.engine.grab_source(source_id, got)

    def _idle_samples(self) -> dict[str, tuple]:
        """Plugins showing nothing right now: (sample picture or None, name) each, for Build's canvas. A sample is
        painted once per settings and kept; nothing is painted for a leaf that shows something."""
        idle = {sid for sid, status in self.source_statuses.items() if status == "idle"} | \
            set(getattr(self, "source_idle", ()))
        # Only the ones Build is drawing now: a garden with 37 plugin sprigs off screen painted and kept a sample
        # for each (Maple, Mac 0.6 build 5: +1 GB and +13% CPU with nothing of it shown; user: plugins not shown
        # mustn't stress the system).
        drawn = self._build_drawn_sources()
        idle &= drawn
        # A plugin in a sprig opened from the Sprigs list that no bloom on view uses: the engine hasn't opened it, so
        # it has no status at all, and Break & End Guard's box stayed empty until the canvas changed (Dew, build
        # 16). One that shows nothing yet shows its sample too (only kinds that have one).
        idle |= {sid for sid in drawn - set(self.source_statuses) if _has_sample(self.collection, sid)}
        # One the engine has open but asleep (no bloom on view uses its sprig) isn't drawing anything, whatever its
        # idle said when it last drew: Break & End Guard's sprig on Horizontal stayed an empty box until Vertical was
        # viewed, which woke it (Dew, build 19). Marked idle for the previews too, so they paint its sample.
        sleepy = {sid for sid in set(getattr(self, "source_asleep", ())) & drawn - idle
                  if _has_sample(self.collection, sid)}
        if sleepy:
            idle |= sleepy
            self.source_idle = frozenset(getattr(self, "source_idle", frozenset())) | sleepy
        # (Dew, 0.7 build 5 PC: Acorn Toss's "A Viewer Throws" preview showed nothing in 30 stills) a leaf that is
        # awake but couldn't play the preview itself shows the preview's picture for its few seconds too, not only
        # an asleep one
        trying = {sid for sid, (_moment, until) in self.__dict__.get("_previewing", {}).items()
                  if time.monotonic() < until} & drawn
        if trying - idle:
            idle |= trying
            self.source_idle = frozenset(getattr(self, "source_idle", frozenset())) | trying
        # (user 2026-12-17) Video Requests' player is a web page that draws nothing until a request plays: while its
        # Now Playing card is idle, its own box shows the green template (Dew: the sprig's outline was all you saw)
        players = _idle_players(self.collection, idle) & drawn
        idle |= players
        kept = getattr(self, "_samples_kept", None)
        if kept is None:
            kept = self._samples_kept = {}
        out: dict[str, tuple] = {}
        if not idle:
            kept.clear()
            return out
        began = time.perf_counter()
        due: list[tuple] = []  # (never painted?, source, key): the ones without a sample first
        draft, focus = getattr(self, "_draft_leaf", None), getattr(self, "_draft_focus", None) or (None, None)
        previewing = self.__dict__.get("_previewing", {})
        looks: dict[str, tuple] = {}  # source id -> (its settings, the preview picked or None)
        for source in self.collection.sources:
            if source.id not in idle:
                continue
            settings, moment = source.settings, None
            if draft is not None and draft.id == source.id:  # its settings are open: as they stand, before Save
                settings, moment = draft.settings, focus[1] if focus[0] == source.id else None
            picked = previewing.get(source.id)
            if picked is not None and time.monotonic() < picked[1]:  # right-click > Preview of one asleep
                moment = picked[0]
            looks[source.id] = (settings, moment) if moment else (settings,)
            key = (source.kind, repr(sorted(settings.items(), key=lambda kv: kv[0])), moment)
            got = kept.get(source.id)
            if got is not None:
                out[source.id] = (got[1], source.name)  # (its last one until it's painted again)
            if got is None or got[0] != key:
                due.append((got is not None, source, key))
        # A garden switch had every plugin's sample painted in one go on the window's thread (Dew, build 14: held
        # 345 ms in Break & End Guard's): the rest wait for the next poll. Ones never painted go first: a plugin
        # whose settings change each second was repainted first every poll and used the budget up, and Break & End
        # Guard's sprig showed an empty sample box until the canvas was switched (Dew, build 15).
        due.sort(key=lambda entry: entry[0])
        for _stale, source, key in due:
            if 1000 * (time.perf_counter() - began) >= SAMPLE_BUDGET_MS:
                break
            picture = (player_template(tr("Video Requests Player"), _player_size(source.settings),
                                       tr("Requested videos play here")) if source.id in players
                       else sample_image(source.kind, *looks[source.id]))
            from sprigcast.app.source_preview import sample_waiting

            if source.id not in players and sample_waiting(source_class(source.kind)):
                key = None  # (part of it still being painted: painted again on the next poll)
            got = kept[source.id] = (key, picture)
            out[source.id] = (got[1], source.name)
        for gone in set(kept) - idle:
            kept.pop(gone, None)
        return out

    def _shown_samples(self) -> set[str]:
        """Leaves whose sample shows on Build (right-click Show Sample), kept between sessions."""
        got = getattr(self, "_samples_shown", None)
        if got is None:
            raw = QSettings().value("build/samples_shown", []) or []
            got = self._samples_shown = {str(x) for x in (raw if isinstance(raw, list) else [raw])}
            from sprigcast.core import showing
            showing.SAMPLES = got  # (the plugins' own Build cards follow it too: Alerts, Roll Call...)
        return got

    def _samples_on(self, samples: dict[str, tuple]) -> dict[str, tuple]:
        """Only the samples to draw: Show Sample on, or a right-click Preview playing."""
        shown = self._shown_samples()
        now = time.monotonic()
        trying = {sid for sid, (_m, until) in self.__dict__.get("_previewing", {}).items() if now < until}
        out = {sid: v for sid, v in samples.items() if sid in shown or sid in trying}
        names = {c.id: c.name for c in self.collection.sources}
        for sid in shown - set(out):  # a plugin that draws its own Build card (Alerts, Roll Call): its edge and chip
            if sid in names:
                out[sid] = (None, names[sid])
        return out

    def _edge_only(self) -> set[str]:
        """Shown samples whose plugin draws its own card on Build's canvas: the canvas adds only the edge and chip."""
        return self._shown_samples() - set(getattr(self, "_all_samples", {}))

    def _show_samples(self, source_ids: list[str], on: bool) -> None:
        """Right-click Show Sample: the plugin's sample and box on Build's canvas, or not. Build only: never on
        stream or in a recording."""
        shown = self._shown_samples()
        if on:
            shown.update(source_ids)
        else:
            shown.difference_update(source_ids)
        live = {c.id for c in self.collection.sources}
        shown &= live  # (removed leaves leave the list)
        QSettings().setValue("build/samples_shown", sorted(shown))
        from sprigcast.core import showing
        showing.SAMPLES = shown
        samples = self._samples_on(getattr(self, "_all_samples", {}))
        for preview in [*self.previews.values(), self.part_preview]:
            preview.samples = samples
            preview.edge_only = self._edge_only()
            preview.update()
        self._refresh_previews()

    def _add_show_sample(self, menu, source_id: str) -> None:
        """Show Sample, ticked while it shows, for a leaf (or the sprig holding it) whose plugin paints a sample."""
        scene = self._scene()
        if scene is None:
            return
        ids = [c.id for c in self._plugin_leaves(source_id, scene.canvas) if _has_sample(self.collection, c.id)]
        if not ids:
            return
        act = menu.addAction(tt("Show Sample"))
        act.setCheckable(True)
        act.setChecked(all(i in self._shown_samples() for i in ids))
        act.setToolTip(tr("Shows where it sits and how it will look, on Build only"))
        act.toggled.connect(lambda on, ids=ids: self._show_samples(ids, on))

    def _build_drawn_sources(self) -> set[str]:
        """Sources placed in what Build's canvases and sprig editor show right now (sprigs inside included)."""
        if getattr(self, "mode", "build") != "build":
            return set()
        stack = []
        for preview in [*getattr(self, "previews", {}).values(), getattr(self, "part_preview", None)]:
            scene = getattr(preview, "scene", None)
            if scene is not None and preview.isVisible():
                stack.append(scene)
        seen = {s.id for s in stack}
        out: set[str] = set()
        while stack:
            scene = stack.pop()
            out.update(item.source for item in scene.items)
            for inner in self.collection.inner_shapes(scene):
                if inner.id not in seen:
                    seen.add(inner.id)
                    stack.append(inner)
        return out

    def _sprig_insides(self, canvas_id: str, samples: dict[str, tuple]) -> dict[str, list]:
        """Each sprig placement with idle plugins in it (their sprig's layout for this canvas): the bloom's canvas
        draws their samples through the sprig's place. Plugins live in sprigs of their own (scene.own_sprig), so
        without this most showed nothing in Build (user 2026-12-06). A sprig placed inside another sprig counts
        when idle plugins are in it, at any depth: a Break & End Guard sprig inside Be Right Back's sprig drew
        blank on the bloom (user 2026-12-16)."""
        if not samples:
            return {}
        out: dict[str, list] = {}
        done: set[str] = set()
        scenes = {s.id: s for s in self.collection.scenes}
        configs = {c.id: c for c in self.collection.sources}

        def inside(config, path: frozenset) -> bool:
            if config.id in done:
                return config.id in out
            part = scenes.get(config.settings.get("scene", "")) if config.kind == PART_KIND else None
            if part is None or part.id in path:
                return False
            got = []
            for item in self.collection.shape_for(part, canvas_id).items:
                inner = configs.get(item.source)
                if item.source in samples or (inner is not None and inner.kind == PART_KIND
                                              and inside(inner, path | {part.id})):
                    got.append(item)
            done.add(config.id)
            if got:
                out[config.id] = got
            return bool(got)

        for config in self.collection.sources:
            inside(config, frozenset())
        return out

    def _form_grab(self, cls, kind: str):
        """A plugin form's Preview pictures: its own sample (nothing started), a draft in the engine for the plugins
        that are safe to run twice, or None for no Preview card (app/source_preview.py)."""
        from sprigcast.app.settings_dialog import _store_plugin
        from sprigcast.app.source_preview import has_sample, wants_preview

        if _store_plugin(cls):  # (user 2026-12-22) on the canvas itself too: right-click > Preview, and CanvasDraft
            # (user 12-27 "preview on the right ... make sure the preview actually works") and in the pop-up's own
            # Preview column: its sample, painted only when a choice changes, nothing started
            from sprigcast.app import plugin_steps

            return self._sample_grab(cls) if has_sample(cls) and plugin_steps.wanted(cls) else None
        if has_sample(cls):
            return self._sample_grab(cls)
        return self._draft_grab(kind) if wants_preview(cls) else None

    def _sample_grab(self, cls):
        """A plugin's sample for its form, its Test heard where you listen (never while live or recording)."""
        from sprigcast.app.source_preview import SampleGrab

        grab = SampleGrab(cls)
        grab.device = self.collection.audio.monitor_device or None
        grab.on_air = lambda: self.streaming is not None or self.recording is not None
        return grab

    def _draft_grab(self, kind: str, source_id: str | None = None):
        """The pictures for a leaf pop-up's Preview card (app/source_preview.py), or None without an engine."""
        if getattr(self, "engine", None) is None:
            return None
        from sprigcast.app.source_preview import DraftGrab

        return DraftGrab(self, kind, source_id)

    def _send_to_engine(self) -> None:
        """The collection to the engine: only the blooms on air when nothing else changed since the last send (a
        switch: the engine skips comparing every source in the switch frame), else a whole copy."""
        _show_sprigcast_to_captures(self)
        _split_desktop(self.collection)
        hear_plugins(self.collection)
        dump = self.collection.model_dump()
        last = getattr(self, "_engine_dump", None)
        if last is not None and dump["active_scenes"] != last["active_scenes"]:
            from sprigcast.core import pacing

            pacing.bloom_switched()  # no Python clean-up in the switch's frames
        if last is not None and dump["active_scenes"] != last["active_scenes"] \
                and {**dump, "active_scenes": None} == {**last, "active_scenes": None}:
            self.engine.send(SwitchBlooms(dict(dump["active_scenes"])))
        else:
            self.engine.send(ReplaceCollection(_with_draft(self, type(self.collection).model_validate(dump))))
        self._engine_dump = dump

    def _changed(self, save: bool = True, by_itself: bool = False, undo_later: bool = False) -> None:
        """Hand a copy of the collection to the engine after every edit, and save it unless mid-drag. by_itself: nobody
        edited (a card grew, a phone turned): no Undo step, Undo goes back to your own last edit. undo_later: an app's
        change over the Control API: its Undo step is taken once things settle (_undo_soon)."""
        if save:
            self._sync_phones()
            self._tidy_guests()
            self._tidy_screen_recording()
            playlists = getattr(self, "playlists", None)
            if playlists is not None:
                playlists.watch()
        if not save:  # mid-drag: at most one copy per frame, the newest (copying on every mouse move lagged)
            timer = getattr(self, "_drag_send", None)
            if timer is None:
                timer = self._drag_send = QTimer(self)
                timer.setSingleShot(True)
                timer.setInterval(16)
                timer.timeout.connect(self._send_whole)
            if not timer.isActive():
                timer.start()
            return
        timer = getattr(self, "_drag_send", None)
        if timer is not None:
            timer.stop()  # this full send carries the drag's end
        self._save_soon()
        if by_itself:
            self._undo_current = self.collection.to_text()
        elif undo_later:
            self._undo_soon()
        else:
            self._remember_for_undo()
        self._send_to_engine()
        self._sync_push_key()
        self._keys_follow()
        if getattr(self, "_audio_on_air", None) != self.collection.active_scenes:
            self._audio_shown = None  # another bloom on air: Live's Sound card lists its sounds
        # Every edit: a leaf with sound added or taken out of a bloom brings or takes its strip (Dew, 0.6 test
        # build 14: a new web page had no strip until Silent was switched; a removed one stayed, meter stuck).
        # Debounced 100 ms, and _refresh_audio redoes nothing when what it shows is the same.
        self._refresh_audio_soon()
        self._chat_sources_changed()
        control = getattr(self, "control", None)
        if control is not None:
            control.soon()  # apps connected to the control server hear what changed

    def _keys_follow(self) -> None:
        """The listener takes the garden's keys whenever they changed: linking lends a sprig's keys, removing a
        sprig drops them, Undo brings them back, an app's edit... (Dew, build 16: a lent Freeze key said "That
        hotkey's plugin isn't added any more" until Settings was applied, as the listener still had the old one)."""
        if getattr(self, "hotkeys", None) is None:
            return
        live, had = self.collection.live_hotkeys(), getattr(self, "_keys_applied", None)
        if live != had:
            if had is not None:  # (not before the first keys are applied at start)
                log.info("hotkeys: the listener follows the garden's keys (%d new, %d gone, %d changed)",
                         len(live.keys() - had.keys()), len(had.keys() - live.keys()),
                         sum(1 for a in live.keys() & had.keys() if live[a] != had[a]))
            self._apply_hotkeys()

    def _settings_changed(self, sources) -> None:
        """Only these sources' settings changed, as a plugin keeps its own state (a stream timer started from a
        hotkey, a death counted): the engine gets just those settings, the garden is saved soon, apps hear of it.
        No whole copy of the garden for the engine and none for undo (it isn't an edit): on the PC (2026-11-18)
        that froze the window 544 ms on a timer hotkey and the stream skipped ~440 frames."""
        from sprigcast.core.events import UpdateSourceSettings

        self.engine.send(UpdateSourceSettings({s.id: dict(s.settings) for s in sources}))
        self._save_soon()
        control = getattr(self, "control", None)
        if control is not None:
            control.soon()

    SAVE_AFTER_MS = 2000  # the garden file is written this long after the last change

    def _save_soon(self) -> None:
        """Save the garden once changes settle, on a worker. Saving (and backing up) on every change was
        most of the window's pauses in the 2026-11-17 heavy run: a bloom switch every 15 s, a plugin hotkey
        every 5 s, each one wrote the whole garden on the window's thread."""
        timer = getattr(self, "_save_timer", None)
        if timer is None:
            timer = self._save_timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(self.SAVE_AFTER_MS)
            timer.timeout.connect(lambda: (self.collection.save_later(self.scenes_path), self._keep_path_file()))
        timer.start()

    def _keep_path_file(self) -> None:
        """The path's own file follows the garden's copy as soon as places, recording or encoder settings
        change (PC 2026-11-19: two places added at 21:49, the path file still as written at 21:26). Only
        written when it differs from what this run last wrote: a few lines of text, compared in memory."""
        from sprigcast.core.gardens import PathSettings

        try:
            shelf = self.gardens.shelf
            text = PathSettings.of(self.collection).model_dump_json(indent=2)
            key = (str(shelf.path_file()), text)
            if key == getattr(self, "_path_file_written", None):
                return
            shelf.sync_path(self.collection)
            self._path_file_written = key
        except Exception as exc:  # noqa: BLE001 (the garden holds the newest copy either way)
            log.warning("could not save the path: %s", exc)

    def _save_pending(self) -> None:
        """A save still waiting (_save_soon): write it now, here (closing, or before switching gardens)."""
        timer = getattr(self, "_save_timer", None)
        if timer is not None and timer.isActive():
            timer.stop()
            self.collection.save(self.scenes_path)
            self._keep_path_file()

    # Undo and redo ------------------------------------------------------------------------

    UNDO_STEPS = 50
    UNDO_MERGE_S = 0.8  # changes this close together (a slider, nudging with arrows) are one step

    def _say_who_changed(self) -> None:
        """The first Undo step from each place in the code is named in the log, so a garden that changes with nobody
        at it can be traced (a plugin, a timer)."""
        frame = sys._getframe(1)
        while frame is not None and frame.f_code.co_name in ("_remember_for_undo", "_changed", "commit", "<lambda>"):
            frame = frame.f_back
        if frame is None:
            return
        who = f"{Path(frame.f_code.co_filename).name} {frame.f_code.co_name}"
        waited = self.__dict__.pop("_undo_for", None)
        if waited and frame.f_code.co_name in ("_undo_when_settled", "_undo_now"):
            who = waited  # a change that waited for its step: the one who made it
        said = self.__dict__.setdefault("_undo_from", set())
        if who not in said:
            said.add(who)
            log.info("undo: a step for a change from %s (said once for each)", who)

    @staticmethod
    def _packed(text: str) -> bytes:
        """A step kept small. Each is the whole garden as text, and a bloom switch or a plugin's change adds one too:
        the 24/7 Mac added one every 2.5 minutes by itself, 375 KB each with an emoji in the garden
        (Maple 2026-12-22)."""
        return zlib.compress(text.encode("utf-8", "surrogatepass"), 1)

    @staticmethod
    def _unpacked(step: bytes | str) -> str:
        if isinstance(step, str):  # (not packed yet: its worker hasn't come back)
            return step
        return zlib.decompress(step).decode("utf-8", "surrogatepass")

    def _keep_step(self, steps: list, text: str) -> None:
        """(Dew, build 17 PC: an app's change landed during a switch to Main and packing it for Undo held the window
        396 ms) the step goes in as it is, and is packed on a worker (zlib lets the window's thread run meanwhile).
        The packed copy is put back on the window's thread, so a trim or a pop can't land between finding it and
        writing it (Dew's review of 3178)."""
        steps.append(text)
        from sprigcast.core import workers

        back = getattr(self, "_pack_back", None)
        if back is None:
            back = self._pack_back = _PackedBack()  # made on the window's thread, kept with the window
        packed_by = self._packed

        def pack() -> None:
            began = time.perf_counter()
            packed = packed_by(text)
            took = 1000 * (time.perf_counter() - began)
            if took >= 100:
                log.info("undo: a step of %d KB took %.0f ms to pack (on a worker)", len(text) // 1024, took)
            back.done.emit(steps, text, packed)

        workers.run(pack, name="undo pack")

    def _remember_for_undo(self, now_json: str | None = None) -> None:
        timer = getattr(self, "_undo_timer", None)
        if timer is not None:
            timer.stop()  # this step carries an app's change that was waiting for one
        now_json = now_json if now_json is not None else self.collection.to_text()
        if self._undo_current is None or now_json == self._undo_current:
            self._undo_current = now_json
            return
        at = time.monotonic()
        if not (self._undo and at - self._undo_at < self.UNDO_MERGE_S):
            self._keep_step(self._undo, self._undo_current)
            del self._undo[:-self.UNDO_STEPS]
            self._say_who_changed()
        self._undo_at = at
        self._undo_current = now_json
        self._redo.clear()

    UNDO_LATER_MS = 1500  # an app's changes in a row (a source.set a second) make one step, taken once they stop

    def _undo_soon(self) -> None:
        """An app's change gets its Undo step a moment later, once a bloom switch has settled: packing the whole
        garden for it at once held the window 396 ms in a switch to Main (Dew, build 17: a source.set over the
        Control API). Your own edit, Undo or Redo takes it first (_undo_now), so no change is left out of a step."""
        from sprigcast.app.control_server import caller_outside_api

        self._undo_for = caller_outside_api()  # named when its step is taken (_say_who_changed), not the timer
        timer = getattr(self, "_undo_timer", None)
        if timer is None:
            timer = self._undo_timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._undo_when_settled)
        timer.start(self.UNDO_LATER_MS)

    def _undo_when_settled(self) -> None:
        from sprigcast.core import pacing

        wait = pacing._quiet_until - time.monotonic()
        if wait > 0:
            self._undo_timer.start(int(1000 * wait) + 50)
            return
        self._remember_for_undo()

    def _undo_now(self) -> None:
        timer = getattr(self, "_undo_timer", None)
        if timer is not None and timer.isActive():
            timer.stop()
            self._remember_for_undo()

    def undo(self) -> None:
        self._undo_now()
        if not self._undo:
            self.statusBar().showMessage(tr("Nothing to undo."), 3000)
            return
        self._keep_step(self._redo, self._undo_current)
        self._restore_state(self._unpacked(self._undo.pop()))
        self.statusBar().showMessage(tr("Undone. Ctrl+Y puts it back."), 3000)

    def redo(self) -> None:
        self._undo_now()
        if not self._redo:
            self.statusBar().showMessage(tr("Nothing to redo."), 3000)
            return
        self._keep_step(self._undo, self._undo_current)
        self._restore_state(self._unpacked(self._redo.pop()))

    def _restore_state(self, text: str, saved: bool = True, another_garden: bool = False) -> None:
        """Put the whole collection back as it was (in place: everything holding it sees the change).
        saved=False: the caller saves it (a garden switch saves the same text to the new garden's file).
        another_garden: a garden switch (the engine cuts to it)."""
        from sprigcast.app import playlists

        restored = SceneCollection.model_validate_json(text)
        if not another_garden and playlists.keep_playing(self.collection.sources, restored.sources):
            text = restored.to_text()
        for name in type(self.collection).model_fields:
            setattr(self.collection, name, getattr(restored, name))
        # The Transitions cards edit the collection's transition object itself: after undo, redo or a garden
        # switch that is a new one, and picks on the card went to the old one, so switches never used them
        # (user 2026-11-25: "when i select the transition from the card it does not register").
        for panel in (getattr(self, "transitions_panel", None), getattr(self, "live_transitions", None)):
            if panel is not None:
                panel.load(self.collection.transition)
        self._show_transition_chip()
        self._undo_current = text
        self._undo_at = 0.0
        if saved:
            self.collection.save(self.scenes_path, text)  # the text it was read from: not written out again
        self._send_whole(another_garden)
        if not another_garden:  # Undo or Redo: keys a step brought back or took away (a garden switch applies its own)
            self._keys_follow()
        if another_garden and hasattr(self, "sound_strips"):
            self.sound_strips.start_later = True  # Sound's rows from the next turn on, not in this one's redraw
        if another_garden:  # the next rest looks through everything: the old garden's cycles were frozen
            self._garden_left = True
            self._garden_left_at = time.monotonic()
            self._settle_blooms = None
        ids = {s.id for s in self.collection.scenes}
        if another_garden or self.selected_scene_id not in ids:
            self.selected_scene_id = self.collection.active_scenes.get(self.build_canvas)
        if another_garden or self.last_bloom_id not in ids:  # (Dew, build 16) after a garden switch Sound still
            # said "Plays in <a bloom of the old garden>": the bloom picked now, as Leaves shows it
            picked = next((sc for sc in self.collection.scenes if sc.id == self.selected_scene_id), None)
            self.last_bloom_id = picked.id if picked is not None and picked.kind == "show" else None
        if self.selected_sound_id not in {c.id for c in self.collection.sources}:
            self._close_build_sound(refresh=False)
        self._exit_in_place()
        keep = self.source_list.currentRow()
        self._refresh_all()
        if 0 <= keep < self.source_list.count():
            self.source_list.setCurrentRow(keep)
        self._show_part_editor()
        self.live_panel.show_scenes(self.collection)

    def request_close(self) -> None:
        """Close as if you'd clicked the window's ×: the tray and "You're live" questions still apply. Used when
        the × was clicked while a pop-up was open (Windows doesn't pass that click on: modal.py)."""
        self._user_close = True
        try:
            self.close()
        finally:
            self._user_close = False

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        from sprigcast.app import logbook

        tray = getattr(self, "tray", None)
        user = event.spontaneous() or getattr(self, "_user_close", False)
        with logbook.crash_notes_paused():  # (the tray and "You're live" questions: COM's 0x8001010d, Dew build 11)
            to_tray = user and tray is not None and tray.closing()
            stays = not to_tray and user and not self._may_close()
        if to_tray:
            event.ignore()  # Close to the tray: hidden, and everything carries on
            self._pace_poll()
            return
        if stays:
            event.ignore()
            return
        log.info("closing: %s", close_reason(user, QApplication.instance()))  # who ended this run, in the log
        logbook.crash_notes_off_for_closing()  # Windows: COM's handled 0x8001010d isn't a crash (Dew, 0.7 build 4)
        if tray is not None:
            tray.remove()
        if not getattr(self, "_forgetting", False):
            # Where the window is, before it's hidden: on Ubuntu (GNOME, X11) a hidden window is no longer
            # maximized, so the next start came back un-maximized (Dew's V1 check, 2026-12-03).
            self._save_layout()
        self.hide()  # gone at once; what follows only tidies up
        self.art_fetcher.close()
        from sprigcast.core import pacing

        pacing.ui_rest()  # a hidden window isn't one that doesn't answer
        pacing.exit_guard()  # whatever gets stuck from here on, SprigCast ends (after saving, below)
        awake.hold(False)
        from sprigcast.app import projector as pop_outs

        pop_outs.save_open(self.projectors)  # Reopen them next time (General → Pop-out views)
        for projector in list(self.projectors):
            projector.close()
        self.panels.close_windows()
        self._dock_canvas()
        self.chat_panel.shutdown()
        forgetting = getattr(self, "_forgetting", False)  # Clear all my data: save nothing on the way out
        if not forgetting:
            from sprigcast.chat import automod

            made = automod._ONE.get("it")  # only when chat was read: Auto Mod's regulars seen since the last save
            if made is not None:
                try:
                    made.save_regulars()
                except Exception:  # noqa: BLE001
                    pass
        if forgetting:
            timer = getattr(self, "_save_timer", None)
            if timer is not None:
                timer.stop()
        else:
            if getattr(self, "_guest_session", None) is not None:  # the guest leaf isn't kept past its link
                from sprigcast.app import guest

                self._guest_session = None
                if guest.remove_leaves(self.collection):
                    self.collection.save(self.scenes_path)  # the guest's page closing tells the guest "left"
            self._save_pending()
            self.gardens.close()
        away = sys.modules.get("sprigcast.app.phone_away")
        if away is not None and away._away is not None:
            away._away.close()  # Camera From Anywhere's sockets and timers
        self.hotkeys.stop()
        self.push_key.stop()
        self.meter.stop()
        if self.seeds is not None:
            self.seeds.shutdown()
        from sprigcast.output import keys

        if self._key_learned in keys.on_learned:
            keys.on_learned.remove(self._key_learned)
        self.control.stop()
        if self.camera is not None:
            self._camera_timer.stop()
            self.camera.stop()
            self.camera = None
        self.engine.set_sound_out(None)
        if self.streaming is not None:
            self._stop_streaming()
        if self.recording is not None:
            self._stop_recording(wait=True)
        self._wait_for_stopped_recording()
        if self.replay is not None:
            self.replay.stop(wait=True)
            self.replay = None
        self.timer.stop()
        self.engine.stop(wait=False)  # the render thread lets go of the card on its own time (main waits)
        if self.browser_host is not None:
            self.browser_host.shutdown()
        from sprigcast.app import plugin_helper

        plugin_helper.shutdown()  # your plugins' sources end with SprigCast
        if not forgetting:
            self.updater.install_on_quit()  # a downloaded update runs once SprigCast has closed
        super().closeEvent(event)

    # Selection helpers -----------------------------------------------------

    def _scene(self) -> Scene | None:
        if self.selected_scene_id is None:
            return None
        try:
            return self.collection.scene(self.selected_scene_id)
        except StopIteration:
            return None

    def _canvas_size_now(self) -> tuple[int, int] | None:
        """The size of the canvas being built on: the selected bloom's, else the Build canvas's."""
        try:
            scene = self._scene()
            canvas = self.collection.canvas(scene.canvas if scene is not None else self.build_canvas)
            return int(canvas.width), int(canvas.height)
        except Exception:  # noqa: BLE001  only a size for a pick list
            return None

    def _item_index(self) -> int | None:
        """Index into scene.items of the selected row. The list shows the top-most item first."""
        scene, row = self._scene(), self.source_list.currentRow()
        if scene is None or row < 0:
            return None
        current = self.source_list.item(row)
        if current is not None and not current.isSelected():
            return None  # deselected (Ctrl+click, or the list cleared): the row stays current but isn't picked
        return len(scene.items) - 1 - row

    def _item(self) -> SceneItem | None:
        scene, index = self._scene(), self._item_index()
        if scene is None or index is None or not 0 <= index < len(scene.items):
            return None  # the list can briefly still show another scene's rows while it's rebuilt
        return scene.items[index]

    # Refreshing widgets ------------------------------------------------------

    def _refresh_all(self) -> None:
        self._refresh_audio()
        self._refresh_scenes()
        self._refresh_sources()
        self._refresh_previews()
        self._refresh_stream_boxes()
        self._show_sound_where()  # "Plays in <bloom>" with its new name after a rename (Dew's V1 check)

    def _has_content(self, scene: Scene, seen: frozenset = frozenset()) -> bool:
        """Anything to see: a source, or a sprig with something in it (at any depth)."""
        sources = {c.id: c for c in self.collection.sources}
        for item in scene.items:
            config = sources.get(item.source)
            part = self.collection.part_of(config) if config is not None else None
            if part is None:
                return True
            if part.id not in seen and self._has_content(self.collection.shape_for(part, scene.canvas), seen | {part.id}):
                return True
        return False

    def _empty_hint(self, scene: Scene | None) -> tuple[str, str] | None:
        """The card in the middle of an empty bloom or sprig."""
        if scene is None or self._has_content(scene):
            return None
        if scene.kind == "part":
            return tt("Empty Sprig"), tt("Add a Camera, Screen, Text or Another Sprig")
        sprig = self.collection.bloom_sprig(scene)
        if sprig is None:  # (Petal 2026-12-23) empty states in Title Case
            return tt("Empty Bloom"), tt("Add a Sprig to Fill It")
        return tr("{name} is empty", name=sprig.name), tr("Double-click to open it and add things")

    def _fill_from_source(self, scene: Scene | None) -> Scene | None:
        """The other canvas's layout an empty sprig layout can start from (it has leaves), or None."""
        if scene is None or scene.kind != "part" or scene.items or scene.id != self.selected_scene_id:
            return None
        return next((o for o in self._other_layouts(scene) if o.items), None)

    def _start_from_words(self, scene: Scene | None) -> str | None:
        """The empty card's button (user 2026-12-16): "Start From Horizontal" when the other canvas has leaves."""
        other = self._fill_from_source(scene)
        if other is None:
            return None
        return tr("Start From {canvas}", canvas=self.collection.canvas(other.canvas).id.capitalize())

    def _fill_from_other(self, _canvas_id: str = "") -> None:
        """Start From Horizontal: an empty layout gets the other canvas's leaves, each placed as there and fitted to
        this shape (place_from), a draft to move freely. A nested sprig gets its own placement, as add_shape gives
        one (a placement's size follows the layout it sits in). One Undo takes it back."""
        scene = self._scene()
        other = self._fill_from_source(scene)
        if other is None:
            return
        done = 0
        for placed in other.items:
            source = self.collection.source(placed.source)
            if source is None:
                continue
            source_id = placed.source
            if source.kind == PART_KIND:
                own = source.model_copy(deep=True, update={"id": self.collection.new_id("part-src")})
                self.collection.sources.append(own)
                source_id = own.id
            item = SceneItem(source=source_id, visible=placed.visible, locked=placed.locked)
            scene.items.append(item)
            self.collection.place_from(item, scene, placed, other, self.source_sizes.get(placed.source))
            done += 1
        self.statusBar().showMessage(tr("{n} sprigs placed as on {canvas}. Move them freely from here.", n=done,
                                        canvas=other.canvas.capitalize()), 5000)
        self._changed()
        self._refresh_all()

    def _refresh_previews(self) -> None:
        self._sync_engine_staged()
        in_place = self._in_place_state()
        part_names = {s.id: s.name for s in self.collection.sources if s.kind == PART_KIND}
        names = {s.id: s.name for s in self.collection.sources}
        for canvas_id, preview in self.previews.items():
            preview.part_names = part_names
            preview.names = names
            canvas = self.collection.canvas(canvas_id)
            preview.size_words = f"{canvas.width}×{canvas.height} · {canvas.fps:g}"
            if canvas_id == self.build_canvas and hasattr(self, "canvas_size"):
                self.canvas_size.setText(f"{canvas.width} × {canvas.height} · {canvas.fps:g} fps")
            scene = self._shown_scene(canvas_id)
            if in_place is not None and in_place[0] == canvas_id:
                _show, placement, layout, size = in_place[1:]
                preview.subtitle = tr("Esc to finish")  # the path bar over the canvas says which sprig
                preview.show_title = False  # the size chip says it, with Esc
                preview.set_inner(placement, size)
                preview.set_scene(layout, self._item_index() if layout.id == self.selected_scene_id else None)
                continue
            if preview.inner is not None:
                preview.set_inner(None, None)
            preview.hint = None
            preview.subtitle = scene.name if scene else "no scene"
            if scene is not None and scene.id != self.collection.active_scenes.get(canvas_id):
                preview.subtitle += tr("  ·  not on air")
            if preview.twin:
                preview.subtitle = ""  # small: just the shape and its size (the tooltip says click to edit)
            # Build's big canvas: the bloom's name and "on air" are right above the card already.
            preview.show_title = self.mode == "build" and preview.twin  # Live shows just the picture
            index = self._item_index() if scene is not None and scene.id == self.selected_scene_id else None
            preview.hint = self._empty_hint(scene) if self.mode == "build" else None
            preview.hint_button = self._start_from_words(scene) if preview.hint is not None else None
            preview.set_scene(scene, index)
            selected = self._item()
            preview.ghost_index = next((i for i, it in enumerate(scene.items) if it.source == selected.source),
                                       None) if preview.twin and scene is not None and selected is not None else None
        part = self._scene()
        if part is not None and part.kind == "part" and self.part_preview.canvas_id == f"part:{part.id}":
            self.part_preview.hint = self._empty_hint(part)
            self.part_preview.hint_button = self._start_from_words(part) if self.part_preview.hint else None
            self.part_preview.set_scene(part, self._item_index())
        self.live_panel.show_scenes(self.collection)
        if getattr(self, "mode", "build") == "live":
            QTimer.singleShot(0, self._fit_tiles)

    def _listed_sprigs(self) -> list:
        """The Sprigs list: the sprigs with a layout made for the tab's canvas, by folder. (user 2026-12-05
        "vertical sprigs should only show on the vertical list") a vertical sprig placed in a horizontal bloom
        stays off the Horizontal list; a folder whose sprigs are all the other shape's is left out."""
        canvas = self.sprig_canvas
        out = []
        for folder, parts in self.collection.grouped_parts_on(canvas):
            here = [p for p in parts if any(s.canvas == canvas for s in self.collection.shapes(p))]
            if folder is None or here or not parts:
                out.append((folder, here))
        return out

    def _refresh_scenes(self) -> None:
        """Build's left rail: Blooms (this shape's, by folder), then Sprigs (by folder). Never while a row is being
        dragged: drag.exec runs its own event loop, and a rebuild there deleted the rows Qt's drop then moved, a
        crash in Qt6Widgets (SC-XJR3BE, 0.6 test build 1). It's rebuilt once the drag ends."""
        # (held too: a rebuild between the press and the release lost the row pressed, so its click or drag did nothing)
        if getattr(self.scene_tree, "dragging", False) or getattr(self.scene_tree, "holding", False):
            self._scenes_after_drag = True
            return
        self._updating = True
        scrolled = self.scene_tree.verticalScrollBar().value()  # kept: a drop rebuilds the list
        picked = self._picked_ids()  # (user 2026-12-17) several picked with Shift/Ctrl stay picked
        self.scene_tree.clear()
        canvas_id = self.build_canvas
        searching = bool(self.library.search.text().strip())
        active = self.collection.active_scenes.get(canvas_id)
        folder_items: list[tuple[QTreeWidgetItem, object]] = []

        def folder_row(holder: QTreeWidgetItem, folder, count: int) -> QTreeWidgetItem:
            row = QTreeWidgetItem([f"{folder.name}   ({count})" + ("   · Live" if folder.live else "")])
            row.setData(0, ROLE_ROW, "folder")
            row.setData(0, ROLE_FOLDER, folder.id)
            row.setData(0, LIB_NAME, folder.name)
            row.setData(0, LIB_TAG, "on Live" if folder.live else "")  # no count: open it to see
            row.setData(0, ROLE_COLOUR, folder.colour)
            row.setFlags(FOLDER_FLAGS)
            row.setToolTip(0, "Folder: click to open or fold it, drag things in, right-click to rename, "
                              "recolour or remove.")
            holder.addChild(row)
            folder_items.append((row, folder))
            if folder.id == self.selected_folder_id and self.selected_scene_id is None:
                row.setSelected(True)
            return row

        open_bloom = self._open_bloom_id()
        blooms = heading_item(cap(SHOWS), "", "")
        blooms.setToolTip(0, f"{cap(SHOWS)} are the scenes you put on air. + adds one, or a folder.")
        self.scene_tree.addTopLevelItem(blooms)
        for folder, scenes in self.collection.grouped_scenes(canvas_id):
            # (user 2026-12-28 "we dont need bloom folder"; Petal ONE-PANEL-SPEC) every bloom in one list, in the
            # order folders kept them
            holder = blooms
            for scene in scenes:
                label = scene.name + self._link_label(scene)
                child = QTreeWidgetItem([("▶ " if scene.id == active else "") + label])
                child.setData(0, ROLE_ID, scene.id)
                child.setData(0, ROLE_ROW, "bloom")
                child.setData(0, LIB_NAME, scene.name)
                child.setData(0, LIB_TAG, "⇄" if self._link_label(scene) else "")  # the other shape's name: tooltip
                child.setData(0, ROLE_COLOUR, None)
                child.setData(0, ROLE_ON_AIR, scene.id == active)
                child.setFlags(BLOOM_FLAGS)
                child.setToolTip(0, tr("{name}: click to edit it", name=scene.name) + (tr("  ·  on air") if scene.id == active else "")
                                 + (f"  ·  switches with{self._link_label(scene).replace('⇄', '')}"
                                    if self._link_label(scene) else ""))
                holder.addChild(child)
                opened = scene.id == open_bloom
                child.setData(0, ROLE_OPEN, opened)
                if opened:  # (Petal left-column-final) the bloom being edited lists its sprigs under it
                    child.setFlags(BLOOM_FLAGS | Qt.ItemFlag.ItemIsDropEnabled)  # its sprigs restack in it
                    self._fill_bloom_kids(child, scene)
                    child.setExpanded(scene.id not in self._shut_blooms)
                self._light_bloom(child)
        blooms.addChild(end_item())  # (Petal folder cards) the last card's foot
        blooms.setExpanded(True)

        sprigs = heading_item(cap(PARTS), "", PART_ROOT)
        sprigs.setToolTip(0, f"{cap(PARTS)} are scenes you build once and put inside {SHOWS} (nested scenes). "
                             f"Change one and every {SHOW} using it changes too.")
        self.scene_tree.addTopLevelItem(sprigs)
        selected = self._scene()
        selected_part = self.collection.main_part(selected) if selected is not None and selected.kind == "part" else None
        users = self.collection.part_users()
        for folder, parts in self._listed_sprigs():  # the tab's shape's sprigs only
            holder = sprigs if folder is None else folder_row(sprigs, folder, len(parts))
            for part in parts:
                uses = len(users.get(part.id, ()))
                on_top = part.id == self.collection.overlay  # the Overlay: on top of every bloom
                shapes = " + ".join(s.canvas for s in self.collection.shapes(part))
                child = QTreeWidgetItem([f"{part.name}   ({shapes} · " + ("Overlay)" if on_top else f"used in {uses})")])
                child.setIcon(0, icons.icon("sprig", theme.ACCENT))
                child.setData(0, ROLE_ID, part.id)
                child.setData(0, ROLE_ROW, "sprig")
                kind = self._sprig_icon(part, canvas_id)
                child.setData(0, ROLE_SOURCE_KIND, kind)
                child.setData(0, ROLE_COLOUR, self._sprig_colour(part, canvas_id) if kind == "color" else None)
                child.setData(0, LIB_NAME, part.name)
                child.setData(0, LIB_TAG, "Overlay" if on_top else "")  # else no words: an unused sprig is dimmed
                child.setData(0, ROLE_UNUSED, not uses and not on_top)
                child.setFlags(BLOOM_FLAGS)
                child.setToolTip(0, f"{cap(a(PART))} ({shapes}), " + (f"the Overlay: on top of every {SHOW}" if on_top
                                    else f"in {uses} {SHOW if uses == 1 else SHOWS}" if uses
                                    else f"not in any {SHOW} yet") + ". Click to "
                                    f"edit it: every {SHOW} using it changes too.")
                holder.addChild(child)
                if part is selected_part:
                    child.setSelected(True)
        sprigs.addChild(end_item())
        sprigs.setExpanded(True)

        for holder, folder in folder_items:
            holder.setExpanded(searching or not folder.collapsed)
        if len(picked) > 1:
            for row in self._library_rows():
                if row.data(0, ROLE_ID) in picked:
                    row.setSelected(True)
        self.library.apply_filter()
        keep_scroll(self.scene_tree, scrolled)
        self._updating = False
        self.live_panel.show_scenes(self.collection)
        self._refresh_build_bar()

    def _name_inside(self, bloom: bool) -> None:
        """The list on the right, by what it holds. (User 2026-12-27: "leaf" left the screen; it says Sprigs in a bloom
        and in a group alike, replacing 2026-12-22's Sprigs/Leaves split.)"""
        if getattr(self, "_inside_bloom", None) is bloom:
            return
        self._inside_bloom = bloom
        title = self.build_stage.inside_title
        title.setText(tr("Sprigs"))  # (user 2026-12-27 "just blooms and sprigs") in a bloom and in a group alike
        title.setToolTip(tr("What this bloom shows: sprigs and groups.") if bloom else
                         tr("The sprigs in this group: camera, screen, text..."))
        self.add_button.setToolTip(tr("Add a sprig or a plugin") if bloom else
                                   tr("Add a camera, screen, window, image, text, sound or sprig"))
        self.leaf_finder.field.setPlaceholderText(tr("Find a sprig"))
        self.no_match.setText(tr("No sprig here matches. Clear the search to see them all."))
        self.inside_empty.set_text(tr("Add a sprig to this bloom.") if bloom else
                                   tr("Add a camera, screen, text or sprig."), tt("Add a Sprig"))
        self.prop_empty.set_text(tr("Click something on the canvas or in the list to move it, change its look, or see "
                                    "which shapes show it."))

    def _refresh_build_bar(self) -> None:
        """Above the canvas: the bloom you're editing and whether it's on air."""
        active = self.collection.active_scenes.get(self.build_canvas)
        selected = self._scene()
        self._name_inside(selected is not None and selected.kind == "show")
        if selected is None:
            self.build_bar.show_place("", f"Pick {a(SHOW)} or {a(PART)} on the left")
        elif selected.kind == "part":
            main = self.collection.main_part(selected)
            uses = len(self.collection.part_uses(main.id))
            self.build_bar.show_place(main.name, f"{PART}  ·  in {uses} {SHOW if uses == 1 else SHOWS}", sprig=True)
        else:
            self.build_bar.show_place(selected.name, tr("on air") if selected.id == active else tr("not on air"))

    def _quick_switch(self) -> None:
        """(user 2026-12-16) Ctrl+B in Build: from a sprig back to the bloom you came from, and from that bloom to
        the sprig you were last editing."""
        if self.mode != "build":
            return
        scene = self._scene()
        ids = {s.id: s for s in self.collection.scenes}
        if scene is not None and scene.kind == "part":
            bloom = ids.get(getattr(self, "last_bloom_id", None) or "")
            if bloom is not None:
                self._pick_bloom(bloom.id)
            return
        sprig = ids.get(getattr(self, "_last_sprig_id", None) or "")
        if sprig is not None:
            self.selected_scene_id = sprig.id
            self._refresh_scenes()
            self._refresh_sources()
            self._show_part_editor()

    def _library_tab_picked(self, key: str) -> None:
        """(user 2026-12-23 "when on blooms it should show sprigs on that side and when i select sprigs it should
        show leaves", "it does not update right away") Blooms | Sprigs picks what Build has open, at once: Blooms
        goes back to a bloom (its sprigs on the right), Sprigs opens a sprig (its leaves on the right): the one
        picked in the bloom, else the last one edited, else the bloom's first, else the first there is."""
        if self.mode != "build":
            return
        scene = self._scene()
        if key == "" and scene is not None and scene.kind == "part":
            if self.in_place is not None:
                self._exit_in_place()
            else:
                bloom = self._back_bloom()
                if bloom is not None:
                    self._pick_bloom(bloom.id)
            return
        if key != PART_ROOT or (scene is not None and scene.kind == "part"):
            return
        parts = [s for s in self.collection.scenes if s.kind == "part"]
        if not parts:
            return
        by_id = {s.id: s for s in parts}
        configs = {c.id: c for c in self.collection.sources}

        def part_of(item) -> object:
            config = configs.get(item.source) if item is not None else None
            part = self.collection.part_of(config) if config is not None else None
            return by_id.get(getattr(part, "id", "")) if part is not None else None

        sprig = part_of(self._item())
        if sprig is None:
            sprig = by_id.get(getattr(self, "_last_sprig_id", None) or "")
        if sprig is None and scene is not None:
            sprig = next((p for p in map(part_of, scene.items) if p is not None), None)
        sprig = sprig or parts[0]
        if scene is not None and scene.kind == "show":
            self.last_bloom_id = scene.id  # ← Back and Blooms come back here
        self.selected_scene_id = sprig.id
        self._refresh_scenes()
        self._refresh_sources()
        self._show_part_editor()

    def _pick_bloom(self, scene_id: str) -> None:
        """A bloom pill: edit that bloom. It never goes on air from here: Live picks what's on air."""
        if scene_id != self._open_bloom_id():
            self._shut_blooms.discard(scene_id)  # (user 2026-12-29) folded earlier, its arrow took two presses
        self.selected_scene_id = scene_id
        self.selected_folder_id = self.collection.scene(scene_id).folder
        self.last_bloom_id = scene_id
        self._show_sound_where()
        if self.in_place is not None:
            self._exit_in_place()
        self._refresh_scenes()
        self._refresh_sources()
        self._show_part_editor()

    def _swap_shape(self, canvas_id: str) -> None:
        """The twin was clicked: edit that shape instead (the old one becomes the twin)."""
        ids = [c.id for c in self.collection.canvases]
        if canvas_id in ids and self.mode == "build":
            selected = self._item()
            self.setUpdatesEnabled(False)  # swap in one repaint, not a flicker of half-done layouts
            try:
                self.canvas_tabs.setCurrentIndex(ids.index(canvas_id))
            finally:
                self.setUpdatesEnabled(True)
            scene = self._scene()
            if selected is not None and scene is not None:  # keep the same thing selected if it's here too
                for row, item in enumerate(reversed(scene.items)):
                    if item.source == selected.source:
                        self._refresh_sources(keep_row=row)
                        break

    def _refresh_sources(self, keep_row: int | None = None) -> None:
        self._updating = True
        scene = self._scene()
        items = list(reversed(scene.items)) if scene is not None else []  # top-most first, like OBS
        ids = [(scene.id, item.source) for item in items] if scene is not None else []
        if ids and ids == getattr(self, "_inside_ids", None) and self.source_list.count() == len(ids):
            # The same leaves in the same order: each row updated where it is. Rebuilding cleared the list, so a
            # plugin saving its settings through the Control API (many times a minute) threw the scroll back to
            # the top and the picked row back into view: the wheel stopped at Text to Speech and the list jumped
            # (Dew, 0.6 build 7, T Plugins with 15 sprigs).
            for row, item in zip((self.source_list.item(i) for i in range(len(ids))), items):
                text = self._source_label(item.source)
                if row.text() != text:
                    row.setText(text)
                self._inside_roles(row, item.source, scene.canvas)
                check = Qt.CheckState.Checked if item.visible else Qt.CheckState.Unchecked
                if row.checkState() != check:
                    row.setCheckState(check)
                if row.data(ROLE_LOCKED) != bool(item.locked):
                    row.setData(ROLE_LOCKED, bool(item.locked))
        else:
            scrolled = self.source_list.verticalScrollBar().value()  # kept: a drop or a rename rebuilds the list
            self.source_list.clear()
            for item in items:
                row = QListWidgetItem(self._source_label(item.source))
                self._inside_roles(row, item.source, scene.canvas)
                row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled)
                row.setCheckState(Qt.CheckState.Checked if item.visible else Qt.CheckState.Unchecked)
                row.setData(ROLE_LOCKED, bool(item.locked))
                self.source_list.addItem(row)
            keep_scroll(self.source_list, scrolled)
        self._inside_ids = ids
        if keep_row is not None and 0 <= keep_row < self.source_list.count():
            self.source_list.setCurrentRow(keep_row)  # scrolls only if that row is out of view
        empty = self.source_list.count() == 0
        self.source_list.setVisible(not empty)
        self.inside_empty.setVisible(empty)
        self._filter_leaves()
        self._refresh_edit_once(scene)
        self._updating = False
        self._refresh_sprig_icons()
        self._refresh_properties()
        if hasattr(self, "_kids_soon"):
            self._kids_soon.start()  # the open bloom's rows in the one list follow

    def _refresh_edit_once(self, scene: Scene | None) -> None:
        """The edit-once line over the canvas: shown while editing a sprig other blooms show too."""
        line = self.build_stage.edit_once
        if scene is None or scene.kind != "part":
            line.hide()
            return
        others = self.sprig_shared_with(scene)
        if not others:
            line.hide()
            return
        part = self.collection.main_part(scene)
        last_id = getattr(self, "last_bloom_id", None)
        here = next((s for s in self.collection.scenes if s.id == last_id and s.kind == "show"), None)
        if here is not None and not self.collection.contains(here, part.id):
            here = None  # the sprig was opened from the list, not from this bloom
        line.show_for(part.name, [b.name for b in others], here.name if here is not None else None)

    def _filter_leaves(self) -> None:
        """Find a leaf: rows that don't match the search or the picked kind are hidden (nothing is rebuilt). The
        box and chips show only for a long list, or while a search is still typed in."""
        finder = getattr(self, "leaf_finder", None)
        if finder is None:
            return
        from sprigcast.app import leaf_find

        count = self.source_list.count()
        rows = [self.source_list.item(i) for i in range(count)]
        kinds = [str(row.data(ROLE_KIND) or "") for row in rows]
        long_list = count >= leaf_find.SHOW_FROM
        if not long_list and finder.active() and count == 0:
            finder.clear()
        finder.setVisible(long_list or finder.active())
        if not finder.isHidden():
            finder.set_kinds(kinds)
        text, group = finder.text(), finder.group
        shown = 0
        for row, kind in zip(rows, kinds):
            hide = not leaf_find.row_matches(str(row.data(ROLE_NAME) or row.text()), kind, text, group)
            if row.isHidden() != hide:
                row.setHidden(hide)
            shown += not hide
        self.no_match.setVisible(count > 0 and shown == 0)
        if count:
            self.source_list.setVisible(shown > 0)  # the note sits under the search, not under an empty list
        self._stack_words_want = count >= 2 and shown > 0
        QTimer.singleShot(0, self, self._stack_words)

    def _stack_words(self) -> None:
        """On top / At the back (user 2026-12-16 mockup): the words over the first row and right under the last,
        only while every row fits with them: a list that scrolls keeps its height for rows."""
        listed = self.source_list
        want = getattr(self, "_stack_words_want", False)
        layout = self.build_stage.left
        card = listed.parentWidget()
        if want and card is not None:
            rows_h = sum(listed.sizeHintForRow(i) for i in range(listed.count()) if not listed.item(i).isHidden())
            rows_h += 2 * listed.spacing() * listed.count() + 4  # (the list's gaps too)
            # and whatever the list keeps around its rows (its frame and margins): the rows' own height was 12 px
            # short of the list's, so a list that fitted scrolled
            rows_h += max(2 * listed.frameWidth(), listed.height() - listed.viewport().height())
            words = (self.on_top_word, self.at_back_word)
            others = 0
            shown = 0
            for i in range(layout.count()):
                widget = layout.itemAt(i).widget()
                if widget is None or widget is listed or widget.isHidden() and widget not in words:
                    continue
                others += widget.sizeHint().height()
                shown += 1
            margins = layout.contentsMargins()
            room = card.height() - margins.top() - margins.bottom() - layout.spacing() * shown - others
            room -= layout.itemAt(0).sizeHint().height() if layout.itemAt(0).widget() is None else 0  # the title row
            want = rows_h <= room
            listed.setMaximumHeight(rows_h if want else 16777215)  # the words sit right under the last row
        else:
            listed.setMaximumHeight(16777215)
        for word in (self.on_top_word, self.at_back_word):
            if word.isHidden() == want:
                word.setVisible(want)

    def _refresh_sprig_icons(self) -> None:
        """The Sprigs list's icons say what each sprig holds: kept right as leaves come and go (user's PC,
        2026-11-21: a leaf was added and the sprig still showed the empty +). Only rows that changed are touched."""
        tree = getattr(self, "scene_tree", None)
        if tree is None:
            return
        canvas_id = self.build_canvas
        was, self._updating = self._updating, True
        try:
            stack = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
            while stack:
                row = stack.pop()
                stack.extend(row.child(i) for i in range(row.childCount()))
                if row.data(0, ROLE_ROW) != "sprig":
                    continue
                part = next((s for s in self.collection.scenes if s.id == row.data(0, ROLE_ID)), None)
                if part is None:
                    continue
                kind = self._sprig_icon(part, canvas_id)
                colour = self._sprig_colour(part, canvas_id) if kind == "color" else None
                if row.data(0, ROLE_SOURCE_KIND) != kind:
                    row.setData(0, ROLE_SOURCE_KIND, kind)
                if row.data(0, ROLE_COLOUR) != colour:
                    row.setData(0, ROLE_COLOUR, colour)
        finally:
            self._updating = was

    def _inside_roles(self, row: QListWidgetItem, source_id: str, canvas_id: str) -> None:
        """What the Inside list draws: the plain name, a quiet tag, and a sprig's own contents."""
        config = self.collection.source(source_id)
        tags = []
        hidden = len(self.collection.hidden_here(config)) if config.kind == PART_KIND else 0
        if hidden:
            tags.append(f"{hidden} hidden here")
        if any(f.enabled for f in config.filters):
            tags.append("filters")
        if (config.settings or {}).get("stand_by"):
            tags.append("on stand by")
        status = self.source_statuses.get(source_id, "ok")
        if short_status(status, config.kind):  # a plugin's own note ("off air: ...") is no problem badge
            tags.append(short_status(status, config.kind))
        row.setData(ROLE_NAME, config.name)
        row.setData(ROLE_TAG, " · ".join(tags))  # only what needs saying: problems, hidden bits, filters
        row.setData(ROLE_SPRIG, config.kind == PART_KIND)
        row.setData(ROLE_OPENS, config.kind == PART_KIND and self._plugin_inside(config, canvas_id) is None)
        kind, swatch = self._kind_and_swatch(config, canvas_id)
        row.setData(ROLE_KIND, kind)  # a sprig: what it shows (camera, chat...), so it reads at a glance
        row.setData(ROLE_SWATCH, swatch)
        row.setData(ROLE_CHILDREN, [])  # a sprig is one row, its icon and name: what's inside shows when it's open
        detail = "" if status in ("ok", "", "idle") else f"\n{status_words(status)}"
        if hidden:
            detail += "\n" + tr("{n} hidden here", n=hidden)
        if "filters" in tags:
            detail += "\n" + tr("Has filters")
        what = PART if config.kind == PART_KIND else KIND_NAMES.get(self._look_kind(config), config.kind)
        row.setToolTip(tr("{name}  ({what}){detail}", name=config.name, what=what, detail=detail))

    def _tidy_guests(self) -> None:
        """Guest link (P4): its leaf is there only while a link is in use; one left over (a garden saved mid-call,
        SprigCast closed) goes. Loaded only when the garden has one."""
        if getattr(self, "_guest_session", None) is not None:
            return
        if not any(c.kind == "browser" and c.settings.get("guest") for c in self.collection.sources):
            return
        from sprigcast.app import guest

        if guest.tidy(self.collection):
            QTimer.singleShot(0, self, self._changed)
            QTimer.singleShot(0, self, lambda: self._refresh_sources(keep_row=0))

    def _tidy_screen_recording(self) -> None:
        """Record My Screen (R2): its blooms are there only while it records; ones left over (a garden saved
        mid-recording, SprigCast closed) go."""
        if getattr(self, "_screen_session", None) is not None:
            return
        from sprigcast.app import record_screen

        if not any(s.id.startswith(record_screen.PREFIX) for s in self.collection.scenes) and \
                not any(record_screen.is_ours(c) for c in self.collection.sources):
            return
        if record_screen.tidy(self.collection):
            QTimer.singleShot(0, self, self._changed)
            QTimer.singleShot(0, self, self._refresh_scenes)

    def record_my_screen(self, monitor: int = 1) -> dict:
        """Record My Screen (R2, menu and tray): record the main display and the mic with the streamer's own
        recording settings, without changing their garden. Called again while it records, it stops. Returns
        {"started": True}, {"stopped": True} or {"problem": words to show}."""
        from sprigcast.app import record_screen

        if getattr(self, "_screen_session", None) is not None:
            log.info("record my screen: stop asked (%s)", self._from())
            self._stop_recording()
            return {"stopped": True}
        if self.recording is not None:
            return {"problem": tr("SprigCast is already recording.")}
        settings = self.collection.recording
        canvases = [c.id for c in self.collection.canvases if c.enabled and c.id in settings.canvases]
        if not canvases:
            return {"problem": tr("Tick at least one canvas to record.")}
        log.info("record my screen: start asked (%s)", self._from())
        self._screen_session = record_screen.add(self.collection, canvases, monitor)
        self._changed(save=False)  # to the engine now; the garden on disk stays as it was
        self._refresh_scenes()
        answer = self._start_recording(remote=True, force=True)
        if not answer.get("started"):
            self._end_screen_recording()
        else:  # (Petal's Build pop-ups s16) a small bar says it's recording, with Pause and Stop
            from sprigcast.app import screen_record_bar

            self._screen_bar = screen_record_bar.show(self)
        return answer

    def _record_my_screen_clicked(self) -> None:
        """File → Record My Screen (or the tray's): start or stop it; a reason it can't goes in a note."""
        answer = self.record_my_screen()
        if answer.get("problem"):
            self._saved_note(tr("Can't record your screen"), detail=answer["problem"], kind="warn")
        self._name_screen_record()

    def _name_screen_record(self) -> None:
        """Record My Screen, or Stop Recording My Screen while it runs (the menu and the tray say the same)."""
        on = getattr(self, "_screen_session", None) is not None
        text = tt("Stop Recording My Screen") if on else tt("Record My Screen")
        from shiboken6 import isValid

        for action in (getattr(self, "screen_record_action", None),
                       getattr(getattr(self, "tray", None), "screen_action", None)):
            # (Dew, build 7) a menu rebuilt since let its action go: "Internal C++ object already deleted"
            if action is not None and isValid(action):
                action.setText(text)

    def _end_screen_recording(self) -> None:
        """Record My Screen stopped: its blooms and leaves go, and the blooms on screen before come back."""
        session, self._screen_session = getattr(self, "_screen_session", None), None
        bar, self._screen_bar = getattr(self, "_screen_bar", None), None
        if bar is not None:
            bar.finish()
        if session is None:
            return
        from sprigcast.app import record_screen

        record_screen.remove(self.collection, session)
        log.info("record my screen: finished, garden as it was")
        self._changed(save=False)
        self._refresh_scenes()

    def open_guest_link(self):
        """Tools → Phone & Guests → Guest Link (app/co_stream_card.GuestLinkCard)."""
        from sprigcast.app import co_stream_card

        return co_stream_card.open_guest_link(self)

    def start_guest_link(self):
        """Guest link (P4): a new link with its leaf in the current bloom. Returns the guest.Session (its guest_url
        is what the streamer sends) or raises guest.GuestError with words to show. One link at a time."""
        from sprigcast.app import guest

        scene = self._scene()
        if scene is None:
            raise guest.GuestError(tr("Select a scene first."))
        if getattr(self, "_guest_session", None) is not None:
            return self._guest_session
        return self._add_guest_session(guest.new_link())  # (start_guest_link_soon: the same without the wait)

    def start_guest_link_soon(self, done) -> None:
        """start_guest_link without the wait: the link is asked for on a worker (opening Guest Link held the window
        491 ms on that call, Dew, build 16), then its leaf is added here and done(session) runs on the window's
        thread, or done(guest.GuestError) with words to show. A link already open: done(it) straight away."""
        from sprigcast.app import guest

        if getattr(self, "_guest_session", None) is not None:
            done(self._guest_session)
            return
        if self._scene() is None:
            done(guest.GuestError(tr("Select a scene first.")))
            return
        carrier = _ReportSaved(self)  # (one signal carrying an object back to this thread)

        def back(made) -> None:
            carrier.deleteLater()
            if isinstance(made, Exception):
                done(made if isinstance(made, guest.GuestError) else
                     guest.GuestError(tr("Couldn't make a link right now. Try again.")))
                return
            try:
                done(self._add_guest_session(made))
            except guest.GuestError as exc:
                done(exc)

        carrier.done.connect(back)

        def ask() -> None:
            try:
                made = guest.new_link()
            except Exception as exc:  # noqa: BLE001 (handed back as words)
                made = exc
            carrier.done.emit(made)

        from sprigcast.core import workers

        workers.run(ask, name="guest link")

    def _add_guest_session(self, made):
        """A link made off the window's thread gets its leaf in the bloom now (one link at a time: if one opened
        meanwhile, that one stays)."""
        from sprigcast.app import guest

        if getattr(self, "_guest_session", None) is not None:
            return self._guest_session
        scene = self._scene()
        if scene is None:
            raise guest.GuestError(tr("Select a scene first."))
        self._guest_session = guest.add_leaf(self.collection, scene, made)
        log.info("guest link %s: started for this bloom (%s)", guest.short(made.room), self._from())
        self._changed()
        self._refresh_sources(keep_row=0)
        self._refresh_audio()
        return self._guest_session

    def make_co_stream_bloom(self, partner: str, camera=None, mic: str | None = None, capture=None):
        """Co-Stream (user 2026-12-11): a bloom for two people, both screens on top and both cameras below.
        partner: "here" (on this PC: camera and capture are its camera and capture card, each a camera device
        from camera.list_cameras or its name; mic an input device name) or "link" (a new guest link whose camera
        and shared screen fill the partner's side; then guest_session holds it). Returns the bloom, not switched
        to. Raises costream.CoStreamError or guest.GuestError with words to show."""
        from sprigcast.app import costream, guest

        devices = None

        def device(pick):
            nonlocal devices
            if not pick:
                return None
            if hasattr(pick, "name") and hasattr(pick, "path"):
                return pick.name, pick.path
            if devices is None:
                from sprigcast.sources.camera import list_cameras

                devices = list_cameras()
            found = next((d for d in devices if d.name == pick), None)
            if found is None:
                raise costream.CoStreamError(tr("{name} isn't plugged in right now.", name=pick))
            return found.name, found.path

        session = None
        if partner == "link":  # the link already open (the Guest Link card) is used, else a new one is made
            session = getattr(self, "_guest_session", None)
            if session is None:
                session = guest.new_link()
                log.info("co-stream: new guest link %s for the bloom", guest.short(session.room))
        bloom = costream.make_bloom(self.collection, partner, camera=device(camera), mic=mic,
                                    capture=device(capture), session=session)
        if session is not None:
            leaf = next((c.id for c in self.collection.sources
                         if guest.is_guest(c) and c.settings.get("guest") == session.room), "")
            self._guest_session = guest.Session(**{**session.__dict__, "source_id": leaf})
        log.info("co-stream: bloom made (%s)", "partner here" if partner == "here"
                 else f"partner by guest link {guest.short(session.room)}")
        self._changed()
        self._refresh_scenes()
        self._refresh_sources(keep_row=0)
        self._refresh_audio()
        self._refresh_previews()
        return bloom

    def end_guest_link(self, why: str = "the streamer ended it") -> None:
        """Ends the link (the guest is told) and removes its leaf. why: for the log (Guest Link's auto-off says
        nobody joined)."""
        session = getattr(self, "_guest_session", None)
        if session is None:
            return
        from sprigcast.app import guest

        self._guest_session = None
        guest.end(self.collection, session, why=why, wait=False)
        self._changed()
        self._refresh_sources(keep_row=0)
        self._refresh_audio()

    def guest_link_ended(self, why: str) -> None:
        """The link ended on the service (it turned off with nobody on it, ran out, or ended elsewhere): its leaf
        goes, as with End Link."""
        session = getattr(self, "_guest_session", None)
        if session is None:
            return
        from sprigcast.app import guest

        self._guest_session = None
        if guest.gone(self.collection, session, why):
            self._changed()
            self._refresh_sources(keep_row=0)
            self._refresh_audio()

    def add_guest_here(self) -> bool:
        """Tools → Phone & Guests → Guest Link's Add to This Bloom: the guest's leaf in the bloom (its sprig) open in Build. False
        when it was there already. Raises guest.GuestError with words to show."""
        from sprigcast.app import guest

        session = getattr(self, "_guest_session", None)
        if session is None:
            raise guest.GuestError(tr("Make a guest link first."))
        scene = self._scene()
        if scene is None:
            raise guest.GuestError(tr("Select a scene first."))
        self._guest_session, added = guest.place(self.collection, scene, session)
        if added:
            self._changed()
            self._refresh_sources(keep_row=0)
            self._refresh_audio()
        return added

    def _sync_phones(self) -> None:
        """Phone Camera leaves: their page server runs while there is one (app/phone_camera.py). Loaded only once
        the garden has one."""
        if not any(c.kind == "browser" and c.settings.get("phone") for c in self.collection.sources) \
                and "sprigcast.app.phone_camera" not in sys.modules:
            return
        from sprigcast.app import phone_camera

        changed = phone_camera.sync(self.collection)
        changed = self._sync_phones_away() or changed
        if changed:
            QTimer.singleShot(0, self, self._changed)  # a leaf's address moved to the port it got
        has_phone = any(c.kind == "browser" and c.settings.get("phone") for c in self.collection.sources)
        server = getattr(phone_camera, "_server", None)
        if server is not None and getattr(server, "on_new_size", 1) is None:
            if not getattr(self, "_phone_turn_wired", False):
                self._phone_turn_wired = True
                self._phone_turn_wake.connect(self._phone_turn_tick, Qt.ConnectionType.QueuedConnection)
            server.on_new_size = self._phone_turn_wake.emit  # queued to this thread: refit on the first new frame
        if server is not None and getattr(server, "on_event", 1) is None:
            if not getattr(self, "_phone_event_wired", False):
                self._phone_event_wired = True
                self._phone_event.connect(self._tell_phone_apps, Qt.ConnectionType.QueuedConnection)
            server.on_event = self._phone_event.emit  # phone.keyframe, phone.health: queued to this thread
        if has_phone or "sprigcast.app.phone_usb" in sys.modules:
            from sprigcast.app import phone_usb

            # A phone plugged in by cable reaches the page and the Control API through adb reverse (only while
            # adb already runs on this PC: app/phone_usb.py)
            control = getattr(self, "control", None)
            phone_usb.sync([getattr(server, "phone_port", 0), getattr(control, "port", 0)] if has_phone else [])
        timer = getattr(self, "_phone_turn_timer", None)
        if has_phone and timer is None:
            # A turned phone reshapes its leaf within a quarter second, not on the next once-a-second source report.
            timer = self._phone_turn_timer = QTimer(self)
            timer.setInterval(250)
            timer.timeout.connect(self._phone_turn_tick)
        if timer is not None:
            if has_phone and not timer.isActive():
                timer.start()
            elif not has_phone:
                timer.stop()

    def _sync_phones_away(self) -> bool:
        """Camera From Anywhere (app/phone_away.py): a watch for each Phone Camera leaf with the switch on, and no
        leaf left showing a call that's over (or from before SprigCast closed). True when a leaf changed."""
        from sprigcast.app import phone_away

        if phone_away._away is None:
            # phone.away makes it later: wired at once then (a knock must switch the leaf from the first switch-on)
            phone_away.on_made = lambda made: QTimer.singleShot(0, self, self._sync_phones)
            if getattr(self, "_away_looked", False):
                return False
            self._away_looked = True  # the saved switches are read once; phone.away makes it after that
            try:
                if not phone_away.saved_codes():
                    return self._drop_away_flags(set())
            except Exception:  # noqa: BLE001 (a settings file that can't be read: no switch on)
                log.warning("camera from anywhere: saved switches couldn't be read", exc_info=True)
                return False
        away = phone_away.away()
        if not getattr(self, "_away_wired", False):
            self._away_wired = True
            away.leaf_changed.connect(lambda code: self._phone_away_leaf(code))
            away.state_changed.connect(lambda code: self._tell_phone_apps("phone.away", {"code": code,
                                                                                          **away.state(code)}))
            from sprigcast.app import phone_camera

            away.is_home = lambda code: bool(phone_camera.server().connected(code))
        away.sync(c.settings["phone"] for c in self.collection.sources
                  if c.kind == "browser" and c.settings.get("phone") and c.settings.get("phone_kind") != "screen")
        return self._drop_away_flags(set(away.in_use))

    def _drop_away_flags(self, in_use: set[str]) -> bool:
        from sprigcast.app.phone_away import LEAF_KEY

        changed = False
        for config in self.collection.sources:
            code = config.kind == "browser" and config.settings.get("phone")
            if code and bool(config.settings.get(LEAF_KEY)) != (code in in_use):
                settings = {k: v for k, v in config.settings.items() if k != LEAF_KEY}
                config.settings = {**settings, LEAF_KEY: True} if code in in_use else settings
                changed = True
        return changed

    def _phone_away_leaf(self, code: str) -> None:
        """A call from anywhere began or ended: the leaf shows the guest link's host page, or its own page again."""
        if self._sync_phones_away():
            self._changed()

    def _phone_tally(self) -> None:
        """phone.tally when a Phone leaf goes on or off air (showing in a bloom on air while live or recording),
        so the phone shows its On Air dot."""
        from sprigcast.app import phone_camera

        sending = self.streaming is not None or self.recording is not None
        now = phone_camera.on_air_codes(self.collection, sending)
        was = getattr(self, "_phones_on_air", None)
        self._phones_on_air = now
        if was is None:
            was = set()
        for code in sorted(now ^ was):
            self._tell_phone_apps("phone.tally", {"code": code, "onAir": code in now})

    def _tell_phone_apps(self, name: str, data: object) -> None:
        control = getattr(self, "control", None)
        if control is not None and isinstance(data, dict):
            control.native_broadcast(name, data)

    def _phone_turn_tick(self) -> None:
        self._phone_tally_ticks = getattr(self, "_phone_tally_ticks", 0) + 1
        if self._phone_tally_ticks % 4 == 0:  # once a second: phones show On Air
            self._phone_tally()
        if self._turn_phone_cameras():
            # The new shape goes to the engine at once; saving, undo and the rest follow a moment later (a whole
            # _changed() first held the refit back behind serialising the garden).
            self._send_to_engine()
            self._changed_later()

    def _changed_later(self, ms: int = 300) -> None:
        QTimer.singleShot(ms, self, self._changed)

    @staticmethod
    def _look_kind(config) -> str:
        """The kind a row's icon shows: a camera that is a capture card (Elgato HD60 X...) shows as one, a Phone
        Camera as a phone."""
        if config.kind == "camera" and is_capture_card(str(config.settings.get("name") or config.name)):
            return "capture_card"
        if config.kind == "browser" and config.settings.get("phone"):
            return "phone"
        return config.kind

    def _kind_and_swatch(self, config, canvas_id: str | None) -> tuple[str, str | None]:
        """The kind a row's icon shows, and a colour source's colour. A sprig shows what it holds."""
        kind = self._look_kind(config)
        part = self.collection.part_of(config) if kind == PART_KIND else None
        if part is not None:
            kind = self._sprig_icon(part, canvas_id)
            return kind, self._sprig_colour(part, canvas_id) if kind == "color" else None
        return kind, config.settings.get("color") if kind == "color" else None

    def _sprig_icon(self, part, canvas_id: str | None) -> str:
        """A sprig's icon (user 2026-11-28): the stacked layers when it holds two or more leaves, its one leaf's own
        icon when it holds just one, the + while it holds nothing. It used to be worked out from what the leaves
        showed (a globe for two web pages, tiles for a mix), so a folder of nested scenes looked like five
        different things."""
        layout = self.collection.shape_for(part, canvas_id) if canvas_id else self.collection.main_part(part)
        leaves = len(layout.items)
        if leaves >= 2:
            return "nested"
        return self.collection.sprig_kind(part, canvas_id, look=self._look_kind) if leaves else "empty"

    def _sprig_colour(self, part, canvas_id: str | None) -> str | None:
        layout = self.collection.shape_for(part, canvas_id) if canvas_id else part
        for item in layout.items:
            source = next((c for c in self.collection.sources if c.id == item.source), None)
            if source is not None and source.kind == "color":
                return source.settings.get("color")
        return None

    def _on_inside_moved(self, source_row: int, target_row: int) -> None:
        """A row was dragged in Inside: reorder the bloom (rows are top-most first, items bottom-most first)."""
        scene = self._scene()
        if scene is None or not (0 <= source_row < len(scene.items)) or not (0 <= target_row < len(scene.items)):
            return
        rows = list(reversed(scene.items))
        rows.insert(target_row, rows.pop(source_row))
        scene.items = list(reversed(rows))
        self._changed()
        self._refresh_sources(keep_row=target_row)

    def _source_label(self, source_id: str) -> str:
        config = self.collection.source(source_id)
        label = f"{config.name}   [{PART}]" if config.kind == PART_KIND else f"{config.name}   [{config.kind}]"
        if any(f.enabled for f in config.filters):
            label += "   ✦ filters"
        hidden = len(self.collection.hidden_here(config)) if config.kind == PART_KIND else 0
        if hidden:
            label += f"   · {hidden} hidden here"
        tag = short_status(self.source_statuses.get(source_id, "ok"), config.kind)
        return f"{label}   ({tag})" if tag else label

    def _refresh_source_labels(self) -> None:
        scene = self._scene()
        if scene is None or self.source_list.count() != len(scene.items):
            return
        self._updating = True
        for row, item in enumerate(reversed(scene.items)):
            text = self._source_label(item.source)
            if self.source_list.item(row).text() != text:
                self.source_list.item(row).setText(tr(text))
                self._inside_roles(self.source_list.item(row), item.source, scene.canvas)
        self._updating = False
        item = self._item()
        if item is not None:
            self._show_kind(item)

    # Also in the other shape (V1 mockup 10) ------------------------------------------------

    def _also_twin(self):
        """(the other shape's id, the scene there that matches the one open, or None)."""
        scene = self._scene()
        if scene is None:
            return None, None
        here = scene.canvas
        if self.in_place is not None:  # (Dew, build 6) a group open in place: the canvas showing is its bloom's, so
            bloom = self.collection.scene(self.in_place[1])  # "Also in" names the other one, never this one
            here = bloom.canvas if bloom is not None else here
        others = [c.id for c in self.collection.canvases if c.enabled and c.id != here]
        if not others:
            return None, None
        other = others[0]
        if scene.kind == "part":
            main = self.collection.main_part(scene)
            twin = next((s for s in [main, *self.collection.shapes(main)] if s.canvas == other), None)
        else:
            twin = next((s for s in self.collection.linked_with(scene.id) if s.canvas == other), None)
        return other, twin

    def _same_leaf(self, a: str, b: str) -> bool:
        """The same leaf in both shapes: one source, or two sprig leaves that place the same sprig (Dew, 0.7 build 5:
        a new Plugin Sprig put its own sprig leaf on the vertical bloom, the inspector still said Only Here, and
        Also in Vertical added a second one)."""
        if a == b:
            return True
        one, two = self.collection.source(a), self.collection.source(b)
        if one is None or two is None or one.kind != PART_KIND or two.kind != PART_KIND:
            return False
        part_a, part_b = self.collection.part_of(one), self.collection.part_of(two)
        return (part_a is not None and part_b is not None
                and self.collection.main_part(part_a).id == self.collection.main_part(part_b).id)

    def _show_also(self, item) -> None:
        other, twin = self._also_twin()
        self.prop_also.setVisible(other is not None)
        self.leaf_card.show_row(self.prop_also_row, other is not None)
        if other is None:
            return
        there = twin is not None and any(self._same_leaf(i.source, item.source) for i in twin.items)
        name = other.capitalize()
        words = tr("Also in {shape}", shape=name) if there else self._only_here()
        self._field_words(self.prop_also, words)
        self.prop_also.setToolTip(tr("Whether this sprig shows in the {shape} shape too", shape=name) if twin is not None
                                  else tr("Link this to a {shape} one first (Link, over the canvas)", shape=name))

    def _only_here(self) -> str:
        scene = self._scene()
        return tt("Only This {SHOW}", SHOW=SHOW) if scene is not None and scene.kind == "show" else tt("Only Here")

    def _fill_also_menu(self) -> None:
        menu = self.prop_also_menu
        menu.clear()
        item = self._item()
        other, twin = self._also_twin()
        if item is None or other is None:
            return
        there = twin is not None and any(self._same_leaf(i.source, item.source) for i in twin.items)
        here = menu.addAction(self._only_here())
        here.setCheckable(True)
        here.setChecked(not there)
        also = menu.addAction(tt("Also in {shape}", shape=other.capitalize()))
        also.setCheckable(True)
        also.setChecked(there)
        for action in (here, also):
            action.setEnabled(twin is not None)
        here.triggered.connect(lambda: self._set_also(False))
        also.triggered.connect(lambda: self._set_also(True))

    def _set_also(self, on: bool) -> None:
        """Put the picked leaf in the other shape's twin too (scaled to that shape), or take it out of it."""
        item = self._item()
        scene = self._scene()
        other, twin = self._also_twin()
        if item is None or scene is None or twin is None:
            return
        there = next((i for i in twin.items if self._same_leaf(i.source, item.source)), None)
        if on and there is None:
            here_canvas = self.collection.canvas(scene.canvas)
            there_canvas = self.collection.canvas(twin.canvas)
            fx, fy = there_canvas.width / here_canvas.width, there_canvas.height / here_canvas.height
            copy = item.model_copy(deep=True)
            copy.x, copy.y = item.x * fx, item.y * fy
            copy.scale = item.scale * min(fx, fy)
            if item.scale_y is not None:
                copy.scale_y = item.scale_y * min(fx, fy)
            copy.bounds_size = (item.bounds_size[0] * fx, item.bounds_size[1] * fy)
            twin.items.append(copy)
        elif not on and there is not None:
            twin.items.remove(there)
        else:
            return
        log.info("also in: %s %s %s", item.source, "added to" if on else "taken out of", twin.id)
        self._changed()
        self._refresh_previews()
        self._show_also(item)

    # One sprig on both canvases (user 2026-12-29) -------------------------------------------

    def _link_layout(self, config: SourceConfig | None) -> Scene | None:
        """The picked sprig's own layout for the tall canvas showing: what can be linked with a horizontal sprig,
        a group too (user 2026-12-29). None on a wide canvas, and for a sprig with no layout of its own here."""
        part = self.collection.part_of(config) if config is not None and config.kind == PART_KIND else None
        scene = self._scene()
        if part is None or scene is None or scene.kind != "show":
            return None
        canvas = self.collection.canvas(scene.canvas)
        layout = self.collection.shape_for(part, scene.canvas)
        if canvas.height <= canvas.width or layout.canvas != scene.canvas:
            return None
        return layout

    def _show_link(self, config: SourceConfig | None) -> None:
        layout = self._link_layout(config)
        linked = self.collection.linked_sprig(layout) if layout is not None else None
        shows = linked is not None or (layout is not None and bool(self.collection.link_choices(layout)))
        self.prop_link.setVisible(shows)
        self.leaf_card.show_row(self.prop_link_row, shows)
        words = tr("Linked with {name}", name=linked.name) if linked is not None else tr("Link with Horizontal")
        self._field_words(self.prop_link, linked.name if linked is not None else tr("None"))
        self.prop_link.setAccessibleName(words)
        self.prop_link.setToolTip(
            tr("Same settings as {name}. Its place and size here are its own.", name=linked.name)
            if linked is not None else tr("Use a horizontal sprig's settings here. Its place and size stay."))

    def _fill_sprig_link_menu(self) -> None:
        menu = self.prop_link_menu
        menu.clear()
        item = self._item()
        layout = self._link_layout(self.collection.source(item.source)) if item is not None else None
        if layout is None:
            return
        if self.collection.linked_sprig(layout) is not None:
            menu.addAction(tt("Unlink")).triggered.connect(lambda _=False: self._unlink_sprig())
            return
        for other in self.collection.link_choices(layout):
            menu.addAction(literal(other.name)).triggered.connect(
                lambda _=False, to=other.id: self._link_sprig(to))

    def _link_sprig(self, to_id: str) -> None:
        """The picked vertical sprig becomes this horizontal one's: its settings and name, its own place kept."""
        item, to = self._item(), self.collection.scene(to_id)
        layout = self._link_layout(self.collection.source(item.source)) if item is not None else None
        if layout is None or to is None:
            return
        name = self._tall_name(to.name, layout.canvas)
        self.collection.link_sprig(layout, to)
        self.collection.source(item.source).name = name
        log.info("sprig link: %s linked with %s", layout.id, to.id)
        self._link_changed()

    def _unlink_sprig(self) -> None:
        item = self._item()
        layout = self._link_layout(self.collection.source(item.source)) if item is not None else None
        if layout is None or self.collection.linked_sprig(layout) is None:
            return
        self.collection.unlink_sprig(layout)
        log.info("sprig link: %s unlinked", layout.id)
        self._link_changed()

    def _link_changed(self) -> None:
        row = self.source_list.currentRow()
        self._changed()
        self._refresh_scenes()
        self._refresh_sources(keep_row=row)
        self._refresh_properties()
        self._refresh_previews()

    def _same_sprig(self, config: SourceConfig, name: str) -> bool:
        """(user 2026-12-29 "treat it as one in multiple places") A sprig or group given the name of another
        holding the same kinds of things: asks if it's that sprig, and makes it so. False when it isn't one, or the answer is no."""
        part = self.collection.part_of(config) if config.kind == PART_KIND else None
        if part is None or getattr(self, "_asking_same", False):
            return False
        wanted = name.strip().casefold()
        for other in self.collection.parts():
            if other is part or other.canvas != part.canvas or other.name.casefold() != wanted \
                    or not self.collection.same_things(part, other):
                continue
            self._asking_same = True  # (the question takes the name box's focus, which says "edited" again)
            try:
                answer = msgbox.question(
                    self, tr("Same Sprig?"),
                    tr("You already have {name}. Use the same one here? Its settings are shared, and its place and"
                       " size here stay.", name=repr(other.name)))
            finally:
                self._asking_same = False
            if answer != QMessageBox.StandardButton.Yes:
                return False
            self.collection.join_sprig(part, other)
            config.name = other.name
            log.info("sprig link: %s joined into %s", part.id, other.id)
            self._link_changed()
            return True
        return False

    def _name_one_sprig(self, config: SourceConfig, name: str) -> bool:
        """A sprig or group is one wherever it shows (user 2026-12-29): its new name goes to every place."""
        part = self.collection.part_of(config) if config.kind == PART_KIND else None
        if part is None:
            return False
        scene = self._scene()
        layout = self.collection.shape_for(part, scene.canvas) if scene is not None else part
        row = self.source_list.currentRow()
        if name.strip() == layout.name:  # only this place was called something else
            config.name = layout.name
            self._changed()
        else:
            self._name_scene(layout, name)
        self._refresh_sources(keep_row=row)
        self._refresh_properties()
        return True

    def _show_kind(self, item) -> None:
        """The line under the name: its kind, then its size, or how it's doing when that says more."""
        config = self.collection.source(item.source)
        status = self._status_text(item.source)
        self.prop_status.setText(status)
        self.prop_status.setVisible(bool(status))
        kind = self.leaf_card.title.text()
        only = self._only_thing(config)
        size = self.source_sizes.get(item.source) or (self.source_sizes.get(only.id) if only is not None else None)
        group = config.kind == PART_KIND and only is None
        if group:
            kind += f" · {self.prop_inside.text()}"
        elif not status and size:
            kind += f" · {size[0]:g} × {size[1]:g}"
        self.prop_head.show_icon("layers" if group else self._tree_icon(config, self.build_canvas))
        self.prop_head.show_kind(kind, not status)

    def _status_text(self, source_id: str) -> str:
        """Short: '1080p120 → 720p30'. The full status is the label's tooltip."""
        status = self.source_statuses.get(source_id, "")
        self.prop_status.setToolTip(status_words(status))
        config = self.collection.source(source_id)
        text = status_summary(status, self.source_sizes.get(source_id), config.kind if config else "")
        # (user 12-27 "redundant information", Petal) a bare "1920×1080" only repeats W and H just below
        return "" if re.fullmatch(r"\d+×\d+", text) else text

    def _refresh_properties(self) -> None:
        scroll = getattr(self, "prop_scroll", None)
        if scroll is not None and self.isVisible() and not scroll.isVisible():
            # (Dew, build 17 trial 3: the first garden switch after start held 376 ms here, on Live, where Build's
            # inspector isn't seen) put off until the inspector shows
            if not getattr(self, "_props_owed", False):
                self._props_owed = True
                watch = getattr(self, "_props_watch", None)
                if watch is None:
                    watch = self._props_watch = _ShownThen(self, self._owed_properties)
                    scroll.installEventFilter(watch)
                log.debug("inspector: its refresh waits until Build's inspector shows")
            return
        self._props_owed = False
        self._refresh_properties_main()

    def _owed_properties(self) -> None:
        if not getattr(self, "_props_owed", False):
            return
        began = time.perf_counter()
        self._props_owed = False
        self._refresh_properties_main()
        took = 1000 * (time.perf_counter() - began)
        log.log(logging.INFO if took >= 50 else logging.DEBUG, "inspector: the refresh put off until it showed took %.0f ms",
                took)

    def _refresh_properties_main(self) -> None:
        self._refresh_properties_now()
        # (the inspector's rows settle in this call, not a turn of the loop later: the right column was measured
        # with the old rows' width, 350 for 310, test_lichen_06_5_layout)
        from PySide6.QtCore import QEvent

        panel = self.prop_scroll.widget() if getattr(self, "prop_scroll", None) is not None else None
        if panel is not None:
            # (Dew, build 17 live: a canvas tab change held 306 ms here) only the inspector's own layouts, never
            # every waiting layout in the app (None laid out the whole window, the Live page's too)
            began = time.perf_counter()
            for widget in [*reversed(panel.findChildren(QWidget)), panel]:  # inner ones first, as Qt would
                QApplication.sendPostedEvents(widget, QEvent.Type.LayoutRequest)
            took = 1000 * (time.perf_counter() - began)
            if took >= 50:
                log.info("inspector: its rows settled in %.0f ms", took)

    PICK_LABELS = {"camera": "Device", "capture_card": "Device", "game_capture": "Game", "display_capture": "Screen",
                   "window_capture": "Window", "phone": "Phone", "android_screen": "Phone", "text": "Text",
                   "image": "Picture", "media": "Video", "browser": "Address", "color": "Color"}

    def _fill_leaf_card(self, config) -> None:
        """(Petal inspector2) the leaf's own card: titled by its kind, its main pick (the device, window, words,
        file, address or colour, opening its own pop-up there), Font for text, Inside for a sprig, Filters with how
        many are on, and "<Kind> Settings"."""
        import os

        from sprigcast.app.build_stage import KIND_NAMES
        from sprigcast.app.inspector_fields import hold_label, set_elided
        from sprigcast.sources.color import is_gradient

        filters_of = config  # Filters are the placement's own, whatever it shows
        only = self._only_thing(config)
        if only is not None:  # (Petal, user 12-27) a one-thing sprig is that thing: its own card
            config = only
        kind = config.kind
        card = self.leaf_card
        sprig = kind == PART_KIND
        plugin = kind not in KIND_NAMES and not sprig
        title = tt(KIND_NAMES[kind].title()) if kind in KIND_NAMES else tt("Plugin")
        card.set_title(title)
        st = config.settings or {}
        label = self.PICK_LABELS.get(kind)
        value = ""
        if kind in ("camera", "capture_card", "phone", "android_screen"):
            value = str(st.get("name", "") or "")
        elif kind == "game_capture":
            value = str(st.get("title", "") or st.get("window", "") or tr("Any Full-Screen Game"))
        elif kind == "display_capture":
            value = tr("Screen {n}", n=st.get("monitor", 1))
        elif kind == "window_capture":
            value = window_name(str(st.get("title", "")), str(st.get("process", "")))
        elif kind == "text":
            value = str(st.get("text", "") or "").splitlines()[0] if str(st.get("text", "") or "").strip() else ""
        elif kind in ("image", "media"):
            value = os.path.basename(str(st.get("path", "") or "")) or tr("Choose a File")
        elif kind == "browser":
            value = re.sub(r"^https?://", "", str(st.get("url", "") or ""))
        elif kind == "color":
            value = tr("Gradient") if is_gradient(st) else str(st.get("color", "") or "")
        card.show_row(self.prop_pick_row, bool(label))
        self.prop_pick.chevron.setVisible(kind not in ("text", "browser", "color"))
        if label:
            self.prop_pick_row.label.setText(tt(label))
            hold_label(self.prop_pick_row.label, self.prop_pick_row.label.minimumWidth())
            room = self.prop_pick.width() - 40 if self.prop_pick.width() > 60 else 170
            set_elided(self.prop_pick, value, room)
            if kind == "color" and value:
                from sprigcast.app.color_leaf import color_dot

                self.prop_pick.setIcon(QIcon(color_dot(st)))
            else:
                self.prop_pick.setIcon(QIcon())
        font = str(st.get("font", "") or st.get("font_family", "") or "") if kind == "text" else ""
        card.show_row(self.prop_font_row, kind == "text")
        if kind == "text":
            set_elided(self.prop_font, font or tr("Default"), 170)
        card.show_row(self.prop_inside_row, sprig)
        if sprig:
            part = self.collection.part_of(config)
            layout = self.collection.shape_for(part, self.build_canvas) if part is not None else None
            n = len(layout.items) if layout is not None else 0
            self.prop_inside.setText(tr("{n} sprigs", n=n) if n != 1 else tr("1 sprig"))
            card.set_title(tt("Group"))
        on = sum(1 for f in filters_of.filters if f.enabled)
        self.prop_filters.setText(tr("{n} on", n=on) if on else tr("None"))
        # a sprig has no Settings of its own; a plugin's Settings row names the plugin and comes first
        card.show_row(self.prop_extra_row, not sprig)
        # (Petal) "Camera Settings >" as the row's label, nothing repeated on the right; a plugin: Settings, its name
        # (Petal) a plugin's too: one row, "Goal Tracker Settings >", as "Text Settings >"
        own = (getattr(source_class(kind), "label", "") or config.name) if plugin else title
        self.prop_extra_row.label.setText(tr("{kind} Settings", kind=own))
        self.prop_extra.setText("")
        rows = card.body
        if plugin:
            rows.removeWidget(self.prop_extra_row)
            rows.insertWidget(0, self.prop_extra_row)
        elif rows.indexOf(self.prop_extra_row) != rows.count() - 1:
            rows.removeWidget(self.prop_extra_row)
            rows.addWidget(self.prop_extra_row)
        card.rows.sort(key=rows.indexOf)
        card.relines()

    def _only_thing(self, config):
        """The one thing a sprig holds (it shows as that thing), else None."""
        if config is None or config.kind != PART_KIND:
            return None
        part = self.collection.part_of(config)
        if part is None:
            return None
        layout = self.collection.shape_for(part, self.build_canvas)
        if len(layout.items) != 1:
            return None
        return next((c for c in self.collection.sources if c.id == layout.items[0].source), None)

    def _page_of(self, item):
        """The web page leaf an item shows: the item's own source, or the one thing in its sprig; else None."""
        config = self.collection.source(item.source)
        if config is not None and config.kind != "browser":
            config = self._only_thing(config)
        return config if config is not None and config.kind == "browser" else None

    def _open_item_settings(self) -> None:
        """The card's Settings row: a one-thing sprig opens its thing's own settings."""
        item = self._item()
        config = self.collection.source(item.source) if item is not None else None
        self._edit_source_settings(self._only_thing(config))

    def _refresh_properties_now(self) -> None:
        item = self._item()
        enabled = item is not None
        self._updating = True
        for box in self.spin.values():
            box.setEnabled(enabled)
        named = enabled or self._scene() is not None  # (Petal) nothing picked: the open bloom's own card
        self.prop_name.setEnabled(named)
        self.prop_head.setVisible(named)
        self.build_stage.right_panel.bar = self._prop_head_h if named else 0
        self.build_stage.right_panel.update()
        self.prop_extra.setEnabled(enabled)
        self.prop_fit.setEnabled(enabled)
        self.prop_filters.setEnabled(enabled)
        self.prop_extra.setVisible(enabled)
        # Nothing picked: no Filters button and no empty status line. A greyed Filters floated above the sloth
        # with a gap over it (user's Mac, 2026-12-02); it shows again with the leaf's name.
        self.prop_filters.setVisible(enabled)
        self.prop_status.setVisible(enabled and bool(self.prop_status.text()))
        for holder in self.prop_sections:
            holder.setVisible(enabled)
        self.bloom_card.hide()
        self.prop_empty.setVisible(not named and not self.learned)  # after a few sessions: just a quiet column
        self.prop_name.setVisible(named)
        self.prop_locked.setEnabled(enabled)
        if item is not None:
            self.prop_locked.setChecked(item.locked)
            config = self.collection.source(item.source)
            self.prop_name.setText(config.name)
            self.prop_name.setCursorPosition(0)  # a long name shows its start, not its end (Dew's V1 check)
            self.prop_name.setToolTip(config.name)
            self._show_spin_values(item)
            hugging = self.collection.hugging(item)  # (a group's box round its things, not a crop anyone made)
            self.crop_card.setVisible(not hugging)
            self.prop_uncrop.setVisible(any(item.crop) and not hugging)
            self._fill_leaf_card(config)
            self._show_also(item)
            self._show_link(config)
            self._show_kind(item)
            self._problem_for = (item.source, self.source_statuses.get(item.source, ""))
            problem = plain_problem(self._problem_for[1], config.kind)
            note = plugin_note(self._problem_for[1], config.kind)  # (Dew, V1 build 9) a plugin's calm word
            self.prop_note_text.setText(note)
            self.prop_note.setVisible(bool(note))
            self.prop_problem.setVisible(problem is not None)
            if problem is not None:
                self.prop_problem_text.setText(problem[0])
                self._problem_fix = problem[1]
                self.prop_fix.setVisible(bool(problem[1]))
                self.prop_fix.setText({"pick": tr("Pick it again"), "retry": tr("Try again")}.get(problem[1], tr("Fix")))
            self.prop_vcam.setVisible(self._vcam_tip_due(config))
            part = self.collection.part_of(config) if config.kind == PART_KIND else None
            self.leaf_card.show_row(self.prop_sprig, False)  # (a group opens by its Inside row)
            if part is not None:
                here = self._scene()
                # (Dew's sweep 30) not this bloom's own other shape either: the Vertical twin of NC Watch Party
                # said "Also in NC Watch Party"
                def root(scene):  # a bloom and the bloom on the other canvas it switches with count as one
                    return getattr(scene, "shape_of", None) or getattr(scene, "linked_to", None) or scene.id

                others = [s for s in self.collection.part_uses(part.id) if here is None or root(s) != root(here)]
                seen = set()
                others = [s for s in others if not (root(s) in seen or seen.add(root(s)))]  # one line per bloom
                self.prop_used_in.set_blooms([(s.id, s.name) for s in others])
                # (Petal inspector2) "Only in this bloom so far." left: the Only Here pick already says it
                self.leaf_card.show_row(self.prop_sprig, bool(others))
        else:
            self.prop_sprig.hide()
            self.prop_problem.hide()
            self.prop_note.hide()
            self.prop_vcam.hide()
            self.prop_name.clear()
            self.prop_extra.setText("")
            self.prop_also.hide()
            self.prop_link.hide()
            self.prop_status.setText("")
            self.prop_locked.setChecked(False)
            self._fill_bloom_card()
        self._prop_extras.setVisible(any(not w.isHidden() for w in (self.prop_problem, self.prop_note, self.prop_vcam)))
        self._updating = False
        self._refresh_previews()

    # Audio -------------------------------------------------------------------------

    AUDIO_KINDS = ("audio_input", "audio_output", "app_audio")

    def _turn_phone_cameras(self) -> bool:
        """Phone Camera leaves that follow the phone: turned, the leaf takes the new shape and its places fit
        their canvas again."""
        if "sprigcast.app.phone_camera" not in sys.modules:
            return False
        from sprigcast.app import phone_camera

        moved = False
        for config, old, new in phone_camera.turned(self.collection):
            log.info("phone camera: the phone turned to %s", "landscape" if new[0] > new[1] else "portrait")
            self.collection.fit_places(config.id, new)
            moved = True
        return moved

    def _turn_phone_screens(self, sizes: dict, statuses: dict) -> bool:
        """An Android Screen whose shape changed (turned, or its black edges trimmed): its places fit their
        canvas again (Collection.fit_places). Only sizes it is capturing at count (before its first picture it
        says a size of its own)."""
        seen = self.__dict__.setdefault("_phone_shapes", {})
        turned = False
        for config in self.collection.sources:
            if config.kind != "android_screen":
                continue
            size = sizes.get(config.id)
            if not size or not str(statuses.get(config.id, "")).startswith("capturing"):
                continue
            before = seen.get(config.id)
            seen[config.id] = tuple(size)
            if before is not None and before != tuple(size) \
                    and self.collection.fit_places(config.id, tuple(size), fill=bool(config.settings.get("fill", True))):
                turned = True  # turned, or its black edges trimmed: fits its canvas again
        return turned

    def _has_sound(self, config) -> bool:
        """Sounds the Sound card lists: mics, desktop audio, and browser pages whose sound comes here
        (audio/split.has_sound, the same list Tools > Sound > App Split shows)."""
        from sprigcast.audio.split import has_sound

        return has_sound(self.collection, config)

    def _refresh_audio_soon(self) -> None:
        """A sound changed: refresh the Sound card and strips once things settle (100 ms). Muting a group, a
        fader drag or a filter edit used to redo both for every change, holding the window up to 2 s."""
        timer = getattr(self, "_audio_refresh", None)
        if timer is None:
            timer = self._audio_refresh = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(100)
            timer.timeout.connect(self._refresh_audio)
        timer.start()

    def _refresh_audio(self) -> None:
        timer = getattr(self, "_audio_refresh", None)
        if timer is not None:
            timer.stop()  # this refresh covers any that were waiting
        use_types(self.collection.audio.sound_types)  # the garden's sound types, before each sound is put in one
        sounds = [s for s in self.collection.sources if self._has_sound(s)]
        items = [self._sound_item(s) for s in sounds]
        ordered = sorted(sounds, key=lambda s: s.name.lower())  # A to Z, like the Sound list on the left
        kinds = {s.id: s.kind for s in ordered}
        tags = {s.id: self._plays_in_tag(s) for s in ordered}
        # Live lists the sounds of the blooms on air: one placed only in other blooms, or picked to play in
        # other blooms only, waits for them (user 2026-11-20: Starting Soon's music showed on Ending Soon).
        # "Always show" keeps one listed anyway.
        away = self.collection.sounds_off_here() | self.collection.sounds_off_air()
        here = self._sounds_here_now()
        shown = (items, kinds, tags, self.collection.audio.ducking, hasattr(self, "sound_strips"),
                 tuple(GROUP_COLOURS.items()), frozenset(away), here)
        if shown == getattr(self, "_audio_shown", None):
            return  # nothing changed (Save in Settings redid every strip, holding SprigCast up ~0.7 s while live)
        self._audio_shown = shown
        self._audio_on_air = dict(self.collection.active_scenes)
        listed = [i for i in items if i.id not in away or i.pinned]
        self.live_side.show_sound(listed, len(items) - len(listed))
        if hasattr(self, "sound_strips"):
            by_id = {item.id: item for item in items}
            self.sound_strips.show_sound([by_id[s.id] for s in ordered], kinds, tags)
            self._show_sound_where()
        self.live_side.sound.set_mic_first(self.collection.audio.ducking)

    def _set_mic_first(self, on: bool) -> None:
        """Live's "Mic first" switch: ducking on or off (amounts stay as set in the Ducking window)."""
        self.collection.audio.ducking = on
        self._changed()

    def _sounds_here_now(self):
        """The sounds in the bloom the Sound card's "Plays in" names (None: no bloom picked), so a leaf taken out
        of that bloom drops its strip there too."""
        if not hasattr(self, "sound_strips"):
            return None
        sprig = self._sprig_open()
        if sprig is not None:
            return frozenset(self._sprig_sounds(sprig))
        bloom_id = getattr(self, "last_bloom_id", None)
        if not any(s.id == bloom_id for s in self.collection.scenes):
            return None
        return frozenset(self.collection.sounds_in(bloom_id))

    @property
    def selected_scene_id(self) -> str | None:
        """The bloom or sprig open in Build."""
        return self.__dict__.get("_selected_scene_id")

    @selected_scene_id.setter
    def selected_scene_id(self, scene_id: str | None) -> None:
        changed = self.__dict__.get("_selected_scene_id") != scene_id
        self.__dict__["_selected_scene_id"] = scene_id
        if changed and "_last_bloom_id" in self.__dict__:  # a sprig opened or closed: the Sound panel follows
            # (Dew, build 18) a bloom picked any way (a Live tile, an app's switch) is the bloom ← Back and the Sound
            # card's "Plays in" name: after a bloom change in Live, Build's Leaves said one bloom and Sound another
            scene = next((sc for sc in self.collection.scenes if sc.id == scene_id), None) if scene_id else None
            if scene is not None and scene.kind == "show":
                self.__dict__["_last_bloom_id"] = scene_id
            self._show_sound_where()

    def _sprig_open(self):
        """The sprig open in Build, or None (a bloom is)."""
        scene = self._scene() if self.__dict__.get("_selected_scene_id") else None
        return scene if scene is not None and scene.kind == "part" else None

    def _sprig_sounds(self, sprig) -> set[str]:
        """(user 2026-12-16 "when i go to a sprig ... it should show this sprig") The sounds of a sprig's own
        leaves: placed in it (or the sprigs inside it), and a capture's own sound (capture_of) beside its capture."""
        placed = self.collection.placed_under([sprig.id])
        return placed | {s.id for s in self.collection.sources if (s.settings or {}).get("capture_of") in placed}

    @property
    def last_bloom_id(self) -> str | None:
        """The bloom last picked or jumped to in Build: where a sprig's ← Back goes, and the Sound panel's
        "Plays in <bloom>"."""
        return self.__dict__.get("_last_bloom_id")

    @last_bloom_id.setter
    def last_bloom_id(self, bloom_id: str | None) -> None:
        changed = self.__dict__.get("_last_bloom_id") != bloom_id
        self.__dict__["_last_bloom_id"] = bloom_id
        if changed:  # every way there (Add To's jump too, Dew build 14) tells the Sound panel
            self._show_sound_where()

    def _show_sound_where(self) -> None:
        """The Sound card's "Plays in <bloom>": the bloom you last picked in Build."""
        if not hasattr(self, "sound_strips"):
            return
        # The bloom's own shape for the canvas on screen: after Vertical -> Horizontal the header still named
        # "Be right back (vertical)" (Lichen, 0.6 test build 5). With no linked shape there, the bloom Back goes to
        # (Dew, build 15: a sprig open, Horizontal -> Vertical still named the horizontal bloom).
        sprig = self._sprig_open()
        if sprig is not None:  # a sprig open: This Sprig, its own leaves' sounds
            self.sound_strips.set_where(sprig.name, sprig=True)
            self.sound_strips.set_here(self._sprig_sounds(sprig))
            return
        bloom = self._back_bloom()
        self.sound_strips.set_where(bloom.name if bloom else "")
        self.sound_strips.set_here(self.collection.sounds_in(bloom.id) if bloom else None)

    def _sound_item(self, config) -> Sound:
        st = config.settings
        monitor = st.get("monitor", False)
        return Sound(
            id=config.id, name=config.name, muted=bool(st.get("muted", False)),
            group=type_of(str(st.get("group") or sound_home(config.name, config.kind))),
            pinned=bool(st.get("pinned", False)),
            volume_db=float(st.get("volume_db", 0.0)),
            monitor="only" if monitor == "only" else bool(monitor),
            mono=bool(st.get("mono", False)), balance=float(st.get("balance", 0.0) or 0.0),
            delay_ms=int(st.get("delay_ms", 0) or 0), voice=is_voice(st, config.kind),
            filters=[f.name for f in config.filters if f.enabled],
            can_monitor=config.kind != "audio_output",  # desktop audio already plays on your speakers
            tracks=planned_tracks(config),  # Just me shows where it goes once it is back
            apps=self._sound_source_text(config),
            device=(str(config.settings.get("device", "default") or "default")
                    if config.kind in ("audio_input", "audio_output") else None),
            desktop=config.kind == "browser" and self.source_statuses.get(config.id) == DESKTOP_SOUND,
            low_delay=bool(st.get("monitor_low_delay", False)) if config.kind == "audio_input" else None,
            music=bool(st.get("music_mode", False)),
            leaf_files=self._leaf_files(config),
            split=self._split_channel(config),
            kind=config.kind,
        )

    def _leaf_files(self, config) -> tuple:
        """(leaf id, name, goes in) for each leaf that records on its own: the sound's pills under Goes To."""
        from sprigcast.app import leaf_record

        return tuple((leaf.id, leaf.name, any(s.id == config.id for s in leaf_record.sounds_in(self.collection, leaf.id)))
                     for leaf in leaf_record.recorded(self.collection))

    def _split_channel(self, config) -> str | None:
        """(user 2026-12-15 "would this not be doubling it up") a sound App Split holds is heard as its channel
        says: its own pop-up points there rather than showing a second Monitor pick."""
        from sprigcast.audio import split

        if not split.split_enabled(self.collection) or not split.split_member(config):
            return None
        return split.channel_of(config)

    def _sound_source_text(self, config) -> str | None:
        """The inspector's Source card: the apps, device or file a sound comes from (None: nothing to change)."""
        if config.kind == "app_audio":
            return self._app_sound_text(config)
        if config.kind in ("audio_input", "audio_output"):
            device = str(config.settings.get("device", "default") or "default")
            return systems.default_device_label(config.kind) if device == "default" else sound_label(device)
        if config.kind == "media":
            path = str(config.settings.get("path", "") or "")
            return Path(path).name if path else "No file yet"
        return None

    def _change_sound_source(self, source_id: str) -> None:
        """The inspector's Source → Change: another mic or output, other apps, another file (user, 2026-11-20:
        "so I can change the mic to a different"). The sound keeps its volume, filters and where it plays."""
        config = next((c for c in self.collection.sources if c.id == source_id), None)
        if config is None:
            return
        if config.kind == "app_audio":
            self._pick_app_sound_apps(source_id)
            return
        if config.kind in ("audio_input", "audio_output"):
            old = str(config.settings.get("device", "default") or "default")
            device = self._pick_audio_device(config.kind, old, config.name, "Save")
            if device is None or device == old:
                return
            if sound_name_is_ours(config.name, config.kind, old):  # a name you chose stays
                config.name = sound_name(config.kind, device)
            config.settings = {**config.settings, "device": device}
        elif config.kind == "media":
            from sprigcast.app.media_dialog import MediaDialog

            only = config.settings.get("only") or ("sound" if is_sound_file(str(config.settings.get("path", ""))) else None)
            dialog = MediaDialog(config.name, config.settings, self, only=only, hotkey=self._media_key(config.id),
                                 sound_blooms=self._sound_bloom_choices(),
                                 on_media=lambda what, sid=config.id: self.media_control(sid, what))
            if not modal(dialog):
                return
            old_stem = Path(str(config.settings.get("path", "") or "")).stem
            config.settings = {**config.settings, **dialog.values()}
            self._keep_media_key(config.id, dialog)
            new_stem = Path(str(config.settings.get("path", "") or "")).stem
            if new_stem and config.name in (old_stem, old_stem.replace("_", " ")):  # named after its file: follows it
                config.name = new_stem.replace("_", " ")
        else:
            return
        self._changed()
        self._refresh_audio()
        self._refresh_scenes()
        if self.selected_sound_id == source_id:
            self._open_build_sound(source_id)

    @staticmethod
    def _app_sound_text(config) -> str:
        from sprigcast.sources.app_audio import describe, follows_game

        text = describe(config.settings)
        if follows_game(config.settings) and config.settings.get("apps"):
            text += ", and the full-screen game in front"
        return text

    def _add_app_sound(self, key: str) -> None:
        """A type of sound (Games, Music, Voice chat...) on its own row, catching only its apps."""
        from sprigcast.audio import split

        same = split.type_sound(self.collection, key)  # App Split's channel for this type counts too
        if same is not None:
            self.statusBar().showMessage(tr("{name} is already in Sound. Change its apps there.", name=repr(same.name)), 6000)
            if self.mode == "build":
                self._open_build_sound(same.id)
                self._refresh_scenes()
            return
        if not split.type_offered(self.collection, key):  # off in App Split: not added (a Stream Deck key...)
            self.statusBar().showMessage(tr("That type is off in App Split. Turn it on there first."), 6000)
            return
        config = split.add_type_sound(self.collection, key)
        self._changed()
        self._refresh_audio()
        self._refresh_scenes()
        if self.mode == "build":
            self._open_build_sound(config.id)

    def _pick_app_sound_apps(self, source_id: str) -> None:
        """Pick the apps an app sound catches (V1 mockup 44): the game in front or apps open now; or a whole output
        instead."""
        from sprigcast.app.sound_pickers import AppSoundPicker
        from sprigcast.sources.app_audio import follows_game, running_apps
        from sprigcast.sources.audio import device_label

        config = self.collection.source(source_id)
        picked = [str(a) for a in config.settings.get("apps") or []]
        outputs = [d.name for d in list_audio_devices(loopback=True, rescan=False)]
        device = str(config.settings.get("device") or "")
        if device and device not in outputs:
            outputs.append(device)  # not plugged in right now: still shown, picked
        apps = sorted(set(running_apps() or []) | set(picked), key=str.lower)
        dialog = AppSoundPicker(
            follows_game(config.settings),
            [(a, tr(a[:-4]) if a.lower().endswith(".exe") else tr(a)) for a in apps], picked,
            [(name, device_label(name)) for name in outputs], device, self)
        if modal(dialog):
            changes = dialog.changes()
            if changes:
                self._set_app_sound(source_id, **changes)

    def _set_app_sound(self, source_id: str, **changes) -> None:
        config = self.collection.source(source_id)
        if "device" not in changes and ("apps" in changes or "auto_game" in changes):
            changes["device"] = ""  # picking apps takes the sound from apps again, not an output
        settings = {**config.settings, **changes}
        if "apps" in changes:
            settings["apps_own"] = True  # none picked is none: the apps it plays are the ones put in it (2026-12-15)
        if "apps" in changes and "auto_game" not in config.settings:  # picking apps by hand: just those
            from sprigcast.sources.app_audio import follows_game

            settings["auto_game"] = follows_game(config.settings) and not changes["apps"]
        config.settings = settings
        self._changed()
        self._refresh_audio()
        if self.selected_sound_id == source_id:
            self._open_build_sound(source_id)

    def _on_sound_changed(self, source_id: str, changes: dict) -> None:
        """Live's Sound card changed a sound; volume and left/right apply without rebuilding the card."""
        config = self.collection.source(source_id)
        config.settings = {**config.settings, **changes}
        self._changed()
        if set(changes) & {"muted", "group", "pinned", "monitor", "duck_voice"}:
            self._refresh_audio_soon()

    def _on_audio_changed(self, source_id: str, changes: dict) -> None:
        """A mixer control changed: volume_db, muted, monitor, hidden or duck_voice."""
        config = self.collection.source(source_id)
        config.settings = {**config.settings, **changes}
        self._changed()
        if "hidden" in changes or "duck_voice" in changes or "muted" in changes:
            self._refresh_audio_soon()
        if changes.get("hidden"):
            self.statusBar().showMessage(tr("Hid {name} from the mixer. It still plays.", name=repr(config.name)), 5000)

    def _set_source_now(self, source_id: str, changes: dict) -> None:
        """A source's settings changed for you (Garden Check's Use 1280 x 720 on a capture card): saved, and the
        engine opens it again with them."""
        try:
            source = self.collection.source(source_id)
        except KeyError:
            return
        was = self.source_sizes.get(source_id) or (int(source.settings.get("width", 1280)),
                                                   int(source.settings.get("height", 720)))
        source.settings = {**(source.settings or {}), **changes}
        if "width" in changes and "height" in changes:
            from sprigcast.sources.camera import keep_leaf_boxes

            keep_leaf_boxes(self.collection, source_id, was, (int(changes["width"]), int(changes["height"])))
        log.info("garden check: %s set to %s", source.name, changes)
        self._changed()

    def _on_audio_changed_now(self, source_id: str, changes: dict) -> None:
        """A mixer change made for you (Stream doctor's Fix Level): saved, and the mixer shows it at once."""
        self._on_audio_changed(source_id, changes)
        self._refresh_audio_soon()

    def _mac_devices_now(self, kind: str) -> tuple[list, bool]:
        """A Mac's mics (or loopback inputs) from the last listing, at once: (devices, fresh enough). A stale or
        missing listing is made again on a worker, for the next look."""
        import time

        from sprigcast.sources import avfoundation
        from sprigcast.sources.audio import AudioDevice, is_mac_loopback

        last = avfoundation.last_listing()
        fresh = last is not None and time.monotonic() - last[0] < MAC_PICKER_AGE_S
        if not fresh:
            self._warm_mac_sound_list()
        mics = [AudioDevice(name, False) for _i, name in (last[1][1] if last is not None else [])]
        return ([d for d in mics if is_mac_loopback(d.name)] if kind == "audio_output" else mics), last is not None

    def _audio_device_choices(self, kind: str, current: str = "default",
                              quiet: bool = False) -> tuple[list[str], list[str]] | None:
        """Every mic (or every output) this computer has, Default first: (names, labels). Never pre-picked by
        a name (a Wave Link channel is listed like any other). quiet: no message when there's nothing to list
        (a drop-down filling itself); Default and the sound's own device still show."""
        if systems.is_mac() and quiet:  # a drop-down filling itself: the last listing, never a wait (the + menu's
            # list and the Source drop-down held the window 632 and 362 ms on a listing, Mac V1 build 7, 2026-12-05)
            devices, _listed = self._mac_devices_now(kind)
        elif systems.is_mac():  # the listing a sound's controls asked for on showing: a fresh one held the window
            # 710 ms at Change (Mac build 29, row 137)
            devices = list_audio_devices(loopback=(kind == "audio_output"), rescan=False, max_age=MAC_PICKER_AGE_S)
        elif sys.platform == "win32":
            # The last scan, at once: a fresh one restarts PortAudio and held this picker 0.6-0.8 s (Dew,
            # 2026-12-03). A worker rescans after, and when SprigCast comes back to the front, for what's plugged in.
            devices = list_audio_devices(loopback=(kind == "audio_output"), rescan=False)
            from sprigcast.sources.audio import rescan_in_background

            rescan_in_background()
        else:
            devices = list_audio_devices(loopback=(kind == "audio_output"))
        if not devices and not quiet and systems.is_linux():
            from sprigcast.sources import pulse

            if not pulse.available():  # Default still works once they're in; nothing to pick without them
                msgbox.information(self, tr("SprigCast"), tr("Sound needs PipeWire's tools (the pipewire-bin "
                                                             "package) or pulseaudio-utils."))
                return None
        elif not devices and not quiet and not systems.is_linux() and not (systems.is_mac() and kind == "audio_output"):
            msgbox.information(self, tr("SprigCast"), tr("Audio capture is only available on Windows."))
            return None
        names = ["default"] + [d.name for d in devices]
        log.info("sound list (%s): %d listed: %s", "outputs" if kind == "audio_output" else "inputs", len(devices),
                 "; ".join(names[1:]))
        if current not in names:  # not plugged in right now: still listed, and picked
            names.append(current)
        labels = [systems.default_device_label(kind)] + [sound_label(n) for n in names[1:]]
        return names, labels

    def _pick_audio_device(self, kind: str, current: str = "default", title: str = "",
                           primary: str = "OK") -> str | None:
        choices = self._audio_device_choices(kind, current)
        if choices is None:
            return None
        names, labels = choices
        start = names.index(current) if current in names else 0
        from sprigcast.app.sound_pickers import ask_device

        at = ask_device(self, kind, labels, start, primary)  # (V1 mockup 44: Audio Input / Audio Output)
        return None if at is None else names[at]

    def _sound_devices(self, source_id: str) -> tuple[list[str], list[str]] | None:
        """A sound's Source drop-down (user 2026-12-05 "a drop down would be better… save space and time"):
        every device of its kind, its own included."""
        config = self.collection.source(source_id)
        if config is None or config.kind not in ("audio_input", "audio_output"):
            return None
        current = str(config.settings.get("device", "default") or "default")
        return self._audio_device_choices(config.kind, current, quiet=True)

    def _set_sound_device(self, source_id: str, device: str) -> None:
        """A device picked in a sound's Source drop-down. It keeps its volume, filters and where it plays; a
        name SprigCast made follows the device, a name you chose stays."""
        config = self.collection.source(source_id)
        if config is None or config.kind not in ("audio_input", "audio_output"):
            return
        old = str(config.settings.get("device", "default") or "default")
        if device == old:
            return
        if sound_name_is_ours(config.name, config.kind, old):
            config.name = sound_name(config.kind, device)
        config.settings = {**config.settings, "device": device}
        self._changed()
        self._refresh_audio()
        self._refresh_scenes()
        pop = getattr(self, "_sound_pop", None)
        if pop is not None and pop.sound.id == source_id:  # Build's pop-up: its name may follow the device
            pop.show_sound(self._sound_item(config))

    def _add_audio(self, kind: str, device: str | None = None) -> None:
        """Add a mic or desktop sound. Sound belongs to no bloom or shape: it plays everywhere, once."""
        if device is None:
            device = self._pick_audio_device(kind)
        if device is None:
            return
        same = next((c for c in self.collection.sources
                     if c.kind == kind and str(c.settings.get("device", "default")) == device
                     and not self.collection.device_off(c)), None)
        if same is not None:  # already here: one source serves every bloom on both shapes
            self.statusBar().showMessage(tr("{name} is already in Sound: it plays in every bloom, on both shapes, so there's no need to add it again.", name=repr(same.name)), 8000)
            if self.mode == "build":
                self._open_build_sound(same.id)
                self._refresh_scenes()
            return
        name = sound_name(kind, device)  # (user 2026-12-05 "save time") no name window: rename in place any time
        self.collection.sources.append(
            SourceConfig(
                id=self.collection.new_id("desktop" if kind == "audio_output" else "mic"),
                kind=kind,
                name=name,
                settings={"device": device, "volume_db": 0.0, "muted": False},
            )
        )
        self._changed()
        self._refresh_audio()
        self._refresh_scenes()

    def _edit_filters(self) -> None:
        item = self._item()
        if item is None:
            msgbox.information(self, tr("SprigCast"), tr("Select a source first."))
            return
        self._open_filters(item.source)

    def _open_filters(self, source_id: str, media: str | None = None) -> None:
        sounds = sorted(((c.id, c.name) for c in self.collection.sources if self._has_sound(c)),
                        key=lambda pair: pair[1].lower())
        from sprigcast.app.filters_dialog import EngineGrab

        engine = getattr(self, "engine", None)
        grab = None if engine is None else EngineGrab(engine, self.collection)
        hear = None
        if engine is not None and getattr(engine, "mixer", None) is not None:
            from sprigcast.audio.preview import Preview

            device = self.collection.audio.monitor_device or None  # Listen through, as the sound card's headphones

            def hear(sid: str, filters: list) -> Preview:
                return Preview(sid, filters, device=device)
        from sprigcast.app.theme import ui_burst

        ui_burst()  # from the start: making the window's widgets hands Python's lock to the renderer quickly too
        listed = [self._filter_names(source_id)]

        def changed(*args, **kwargs) -> None:  # every edit: the garden; a filter added, removed, turned on or off
            self._changed(*args, **kwargs)     # or moved: the open sound pop-up's Filters card and Leaves rows too
            names = self._filter_names(source_id)
            if names != listed[0]:  # (not on every slider move)
                listed[0] = names
                self._show_filters_in_pops(source_id)
                if self.mode == "build":
                    self._refresh_sources(keep_row=self.source_list.currentRow())

        modal(FiltersDialog(self.collection.source(source_id), changed, self, media, sounds=sounds,
                            collection=self.collection, grab=grab, hear=hear))
        self._show_filters_in_pops(source_id)
        if self._has_sound(self.collection.source(source_id)):
            self._refresh_audio_soon()  # the Sound card lists filter names
        self._refresh_sources(keep_row=self.source_list.currentRow())

    def _filter_names(self, source_id: str) -> list[str]:
        config = next((c for c in self.collection.sources if c.id == source_id), None)
        return [f.name for f in config.filters if f.enabled] if config is not None else []

    def _show_filters_in_pops(self, source_id: str) -> None:
        """A sound pop-up open behind the Filters window lists the filters as they are now (user 2026-12-09:
        "None yet" stayed until Done and opening it again)."""
        names = self._filter_names(source_id)
        live = getattr(getattr(self, "live_side", None), "sound", None)
        for pop in (getattr(self, "_sound_pop", None), getattr(live, "pop", None)):
            if pop is not None and getattr(pop, "sound", None) is not None and pop.sound.id == source_id:
                pop.sound.filters = list(names)
                pop.tune._show_filters(names)
                pop.show_filtered(bool(names))
        tune = getattr(self, "build_tune", None)
        if tune is not None and getattr(tune, "sound_id", None) == source_id:
            tune._show_filters(names)
        sounds = getattr(live, "sounds", None)
        if isinstance(sounds, dict) and source_id in sounds:
            sounds[source_id].filters = list(names)

    # Preview editing -------------------------------------------------------------

    def _on_preview_selected(self, canvas_id: str, index: int) -> None:
        """A click in a preview selects that canvas's active scene and the item under the mouse."""
        if self.in_place is not None and self.in_place[0] != canvas_id:
            self._exit_in_place()
        state = self._in_place_state()
        if state is not None:
            scene = state[3]  # the part layout being edited in place
        elif canvas_id.startswith("part:"):
            scene = next((s for s in self.collection.part_scenes() if s.id == canvas_id[5:]), None)
        else:
            scene = self._shown_scene(canvas_id)
        if scene is None:
            return
        if scene.id != self.selected_scene_id:
            self.selected_scene_id = scene.id
            self._refresh_scenes()
        row = len(scene.items) - 1 - index if index >= 0 else None
        self._refresh_sources(keep_row=row)

    def _on_preview_edited(self, canvas_id: str, finished: bool) -> None:
        self._changed(save=finished)
        item = self._item()
        if item is None:
            return
        self._updating = True
        self._show_spin_values(item)
        self._updating = False

    def _reflows(self, source_id: str) -> bool:
        """(user 2026-12-08 "chat to be resize freely so it can shape to any chat border") a leaf that lays itself out
        at any size (its class says `reflows = (width key, height key)`): Chat."""
        from sprigcast.core.source import source_class

        config = self.collection.source_by_id(source_id)
        return config is not None and bool(getattr(source_class(config.kind), "reflows", None))

    def _on_reflowed(self, canvas_id: str, source_id: str, width: int, height: int) -> None:
        """Its handles let go: the size it was dragged to becomes its own Width and Height (at 100%), so it draws its
        lines again at that size, sharp, instead of stretching the old picture."""
        from sprigcast.core.source import source_class

        config = self.collection.source_by_id(source_id)
        keys = getattr(source_class(config.kind), "reflows", None) if config is not None else None
        if not keys:
            return
        config.settings[keys[0]], config.settings[keys[1]] = int(width), int(height)
        self._settings_changed([config])  # (the drag's own edited signal saves the garden and the Place numbers)

    def _row_action(self, row: int, action: str) -> None:
        """An icon at the end of a Leaves row: lock, settings (gear) or remove (bin)."""
        if action == "lock":
            self._toggle_lock_row(row)
            return
        if action == "more":  # (0.8) a narrow row's More: the same three in a menu
            self._row_more_menu(row)
            return
        self.source_list.setCurrentRow(row)
        if action == "settings":
            item, scene = self._item(), self._scene()
            config = self.collection.source(item.source) if item is not None else None
            inner = self._plugin_inside(config, scene.canvas) if scene is not None else None
            # (Dew's sweep 1) a plugin's own sprig holds just its leaf: the row's gear opens that leaf's settings,
            # as its inner gear does, not the sprig
            self._edit_source_settings(inner)
        elif action == "remove":
            self._remove_item(ask=True)  # (as Delete and right-click do)

    def _row_more_menu(self, row: int) -> None:
        """A narrow Leaves row folds Lock, Settings and Remove into More (Petal pc-08): they open here, under it."""
        from sprigcast.app.menu_look import V1Menu, line_icon

        scene = self._scene()
        if scene is None or not 0 <= row < len(scene.items):
            return
        self.source_list.setCurrentRow(row)
        item = list(reversed(scene.items))[row]
        listed = self.source_list.item(row)
        opens = bool(listed.data(ROLE_OPENS)) if listed is not None else False
        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        menu.addAction(line_icon("unlock" if item.locked else "lock"), tt("Unlock") if item.locked else tt("Lock")
                       ).triggered.connect(lambda: self._row_action(row, "lock"))
        menu.addAction(line_icon("sprig" if opens else "gear"), tt("Open Sprig") if opens else tt("Settings")
                       ).triggered.connect(lambda: self._row_action(row, "settings"))
        menu.addSeparator()
        menu.addAction(line_icon("trash"), tt("Remove")).triggered.connect(lambda: self._row_action(row, "remove"))
        rect = self.source_list.visualItemRect(listed) if listed is not None else self.source_list.rect()
        menu.exec(self.source_list.viewport().mapToGlobal(rect.bottomRight()) - QPoint(menu.sizeHint().width(), 0))

    def _toggle_lock_row(self, row: int) -> None:
        """The lock at the end of a Leaves row: locked leaves can't be moved or picked on the canvas."""
        scene = self._scene()
        if scene is None or not 0 <= row < len(scene.items):
            return
        item = list(reversed(scene.items))[row]
        item.locked = not item.locked
        self._changed()
        self._refresh_sources(keep_row=row)

    def _on_locked_toggled(self, locked: bool) -> None:
        item = self._item()
        if self._updating or item is None:
            return
        item.locked = locked
        self._changed()
        row = self.source_list.currentItem()
        if row is not None:
            row.setData(ROLE_LOCKED, locked)

    # Scene actions ---------------------------------------------------------------

    def _on_scene_selected(self) -> None:
        if self._updating:
            return
        if self.scene_tree.holding:  # a press may still turn into a drag: open the row on release
            self._open_on_release = True
            return
        current = self.scene_tree.currentItem()
        if current is not None and current.isSelected() and current.data(0, ROLE_ROW) in ("item", "inner", "add"):
            picks = [self._tree_row_key(r) for r in self.scene_tree.selectedItems()
                     if r.data(0, ROLE_ROW) == current.data(0, ROLE_ROW)]
            key = self._tree_row_key(current)
            QTimer.singleShot(0, self, lambda: self._tree_row_picked(key, picks))  # never while Qt is in the click
            return
        selected = [r for r in self.scene_tree.selectedItems() if r.data(0, ROLE_ROW) not in ("item", "inner", "add")]
        if len(selected) > 1:  # (user 2026-12-17) Shift/Ctrl picks several: the row just clicked opens
            current = self.scene_tree.currentItem()
            if current is None or not current.isSelected():
                return  # Ctrl+click took a row out of the pick: what's open stays
            selected = [current]
        if selected and selected[0].data(0, ROLE_ROW) == "sound":
            self._open_build_sound(selected[0].data(0, ROLE_ID))
            return
        if self.selected_sound_id is not None:
            self._close_build_sound(refresh=False)
        scene_id = selected[0].data(0, ROLE_ID) if selected else None
        folder_id = selected[0].data(0, ROLE_FOLDER) if selected else None
        if folder_id:
            self.selected_folder_id = folder_id  # new blooms go in here
        if scene_id:
            scene = self.collection.scene(scene_id)
            self.selected_folder_id = self.collection.main_part(scene).folder if scene.kind == "part" else scene.folder
            if scene.kind == "show":
                if scene.id != self._open_bloom_id():
                    self._shut_blooms.discard(scene.id)  # picked again, it shows its sprigs (its arrow, or its name)
                self.last_bloom_id = scene.id
                self._show_sound_where()
            if self.in_place is not None:
                self.in_place = None
                self.engine.editing_part = None
                self._refresh_previews()
            if scene.kind == "part":  # a sprig opens in its layout for the canvas the tabs are on, when it has one
                scene = self.collection.shape_for(scene, self.build_canvas)
                scene_id = scene.id
            again = scene_id == self.selected_scene_id
            self.selected_scene_id = scene_id
            self._refresh_sources()
            if again and self._item() is not None:  # (Petal BUILD3-SPEC) the open bloom picked itself: its own card
                self.source_list.clearSelection()
                self.source_list.setCurrentRow(-1)
            self._show_part_editor()
            self._refresh_build_bar()  # the Leaves heading names what was just picked, not the pick before it
            if scene.kind == "part" and scene.canvas != self.build_canvas:
                QTimer.singleShot(0, self, lambda c=scene.canvas, s=scene_id: self._tabs_follow(c, s))

    # Build's one list (Petal left-column-final, user 12-27): the open bloom's sprigs right under it, a group's
    # things under the group. The rows stand for the old Sprigs/Leaves list (source_list, now hidden), which still
    # does the work: a row picked here points it at the same thing, so the canvas, inspector and menus follow.

    def _open_bloom_id(self) -> str | None:
        """The bloom whose sprigs the list shows: the one picked, or the one a sprig open in place belongs to."""
        if self.in_place is not None:
            return self.in_place[1]
        scene = self._scene()
        if scene is None:
            return None
        if scene.kind == "show":
            return scene.id
        back = getattr(self, "last_bloom_id", None)
        bloom = next((b for b in self.collection.scenes if b.id == back and b.kind == "show"), None)
        part = self.collection.main_part(scene)
        return bloom.id if bloom is not None and self.collection.contains(bloom, part.id) else None

    def _tree_icon(self, config, canvas_id: str) -> str:
        from sprigcast.app.build_stage import kind_tile

        kind, _swatch = self._kind_and_swatch(config, canvas_id)
        tile = kind_tile(kind or "scene")
        return tile[0] if tile is not None and tile[0] is not None else "layers"

    def _group_inside(self, config, canvas_id: str):
        """A sprig's own layout on this canvas when it holds two or more things (a group), else None."""
        if config is None or config.kind != PART_KIND:
            return None
        part = self.collection.part_of(config)
        if part is None:
            return None
        layout = self.collection.shape_for(part, canvas_id)
        if layout is None or len(layout.items) < 2:
            return None
        if self._sprig_settings_leaf(config, canvas_id) is not None:
            # (Lichen, Linux build 17) a plugin's own sprig (Random Clip Player and its frame) is one thing with a
            # gear, not "Group · 2 sprigs": its frame has no settings of its own
            return None
        return layout

    def _fill_bloom_kids(self, bloom_row: QTreeWidgetItem, bloom: Scene) -> None:
        """The bloom's sprigs, front at the top: a one-thing sprig shows as that thing, a group opens to its things,
        and under them Add a Sprig and Group (or, while making a group, its name and buttons)."""
        sources = {c.id: c for c in self.collection.sources}
        picked = set()
        in_place = self.in_place
        if in_place is None and self.selected_scene_id == bloom.id:
            picked = {self.source_list.row(r) for r in self.source_list.selectedItems()}
        inner_picked = set()
        if in_place is not None and in_place[1] == bloom.id:
            layout = self._scene()
            if layout is not None:
                rows = {self.source_list.row(r) for r in self.source_list.selectedItems()}
                inner_picked = {layout.items[len(layout.items) - 1 - r].source for r in rows
                                if 0 <= len(layout.items) - 1 - r < len(layout.items)}
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        grouping = self._grouping if self._grouping is not None and self._grouping["bloom"] == bloom.id else None
        ticking = grouping["ticked"] if grouping is not None else None
        group_picked = False
        for row_no, item in enumerate(reversed(bloom.items)):
            config = sources.get(item.source)
            if config is None:
                continue
            group = self._group_inside(config, bloom.canvas)
            if config.kind == PART_KIND and group is None:  # one thing: its own icon
                part = self.collection.part_of(config)
                layout = self.collection.shape_for(part, bloom.canvas) if part is not None else None
                only = self._sprig_settings_leaf(config, bloom.canvas) or (
                    sources.get(layout.items[0].source) if layout is not None and layout.items else None)
                icon = self._tree_icon(only, bloom.canvas) if only is not None else "layers"
            else:
                icon = "layers" if group is not None else self._tree_icon(config, bloom.canvas)
            row = QTreeWidgetItem([config.name])
            row.setData(0, ROLE_ROW, "item")
            row.setData(0, ROLE_ID, item.source)
            row.setData(0, LIB_NAME, config.name)
            row.setData(0, ROLE_ICON, icon)
            row.setData(0, ROLE_SHOWN, bool(item.visible))
            row.setData(0, ROLE_LOCK, bool(item.locked))
            row.setData(0, ROLE_GROUP, group is not None)
            row.setData(0, ROLE_COUNT, len(group.items) if group is not None else None)
            if ticking is not None:  # (Petal ONE-PANEL-SPEC) making a group: tick boxes where the eyes were
                row.setData(0, ROLE_TICK, None if group is not None else item.source in ticking)
            row.setData(0, ROLE_BLOOM, bloom.id)
            row.setToolTip(0, config.name)  # (a narrow column ends a long name in "...")
            row.setFlags(flags | Qt.ItemFlag.ItemIsDragEnabled)  # (Petal) dragged up or down to restack it
            bloom_row.addChild(row)
            if row_no in picked and ticking is None:
                row.setSelected(True)
                group_picked = group is not None and len(picked) == 1
            if group is None:
                continue
            hidden = self.collection.hidden_here(config)
            for thing in reversed(group.items):
                inner_config = sources.get(thing.source)
                if inner_config is None:
                    continue
                kid = QTreeWidgetItem([inner_config.name])
                kid.setData(0, ROLE_ROW, "inner")
                kid.setData(0, ROLE_ID, thing.source)
                kid.setData(0, LIB_NAME, inner_config.name)
                kid.setData(0, ROLE_ICON, self._tree_icon(inner_config, bloom.canvas))
                kid.setData(0, ROLE_SHOWN, bool(thing.visible) and thing.source not in hidden)
                kid.setData(0, ROLE_LOCK, bool(thing.locked))
                kid.setData(0, ROLE_BLOOM, bloom.id)
                kid.setData(0, ROLE_PLACED, item.source)
                kid.setToolTip(0, inner_config.name)
                kid.setFlags(flags | Qt.ItemFlag.ItemIsDragEnabled)  # (dragged up or down inside its group)
                row.addChild(kid)
                if in_place is not None and in_place[2] == item.source and thing.source in inner_picked:
                    kid.setSelected(True)
                    group_picked = ticking is None  # Ungroup takes apart the group you're in, too
            opened = item.source in self._open_groups or (in_place is not None and in_place[2] == item.source)
            row.setData(0, ROLE_UNFOLDED, opened)
            row.setExpanded(opened)
        if grouping is not None:  # the name, then Cancel and Group N, in the list itself
            row = QTreeWidgetItem([""])
            row.setData(0, ROLE_ROW, "grouping")
            row.setData(0, ROLE_BLOOM, bloom.id)
            row.setFlags(Qt.ItemFlag.ItemIsEnabled)
            bloom_row.addChild(row)
            QTimer.singleShot(0, self, lambda r=row: self._grouping_bar(r))
            return
        # (Petal ONE-PANEL-SPEC; user 12-28 "a little less intrusive") under the open bloom's sprigs, always: two quiet
        # words, Add a Sprig and Group (Ungroup with a group picked)
        add = QTreeWidgetItem([tt("Add a Sprig")])
        add.setData(0, ROLE_ROW, "add")
        add.setData(0, LIB_NAME, tt("Add a Sprig"))
        add.setData(0, ROLE_BLOOM, bloom.id)
        add.setData(0, ROLE_UNGROUP, group_picked)
        # (Petal) Group is dim until there are two sprigs that could go together (a group doesn't go in a group)
        add.setData(0, ROLE_COUNT, sum(1 for k in range(bloom_row.childCount())
                                       if bloom_row.child(k).data(0, ROLE_ROW) == "item"
                                       and not bloom_row.child(k).data(0, ROLE_GROUP)))
        add.setFlags(Qt.ItemFlag.ItemIsEnabled)
        bloom_row.addChild(add)

    def _light_bloom(self, row: QTreeWidgetItem) -> None:
        """The bloom being edited stays picked in the list (Delete, its menu), unless one of its sprigs is."""
        scene_id = row.data(0, ROLE_ID)
        mine = scene_id == self.selected_scene_id or (self.in_place is not None and scene_id == self.in_place[1])
        stack, kid_picked = [row.child(i) for i in range(row.childCount())], False
        while stack and not kid_picked:
            kid = stack.pop()
            kid_picked = kid.isSelected()
            stack.extend(kid.child(i) for i in range(kid.childCount()))
        row.setSelected(mine and not kid_picked and self._grouping is None)  # (Petal) ticking: no bright row

    @staticmethod
    def _tree_row_key(row: QTreeWidgetItem) -> tuple:
        """What a tree row stands for, kept as plain values: the rows are made again as the list follows."""
        return (row.data(0, ROLE_ROW), row.data(0, ROLE_BLOOM), row.data(0, ROLE_ID), row.data(0, ROLE_PLACED))

    def _focus_tree_row(self, key: tuple, picks: list | None = None) -> int | None:
        """Point the hidden sprigs list at a tree row (its bloom picked, or its group open in place) and pick it
        there, with any others picked beside it. Returns its row in that list."""
        kind, bloom_id, source_id, placed = key
        bloom = next((b for b in self.collection.scenes if b.id == bloom_id), None)
        if bloom is None:
            return None
        want = placed if kind == "inner" else source_id
        if self.in_place is not None and (kind != "inner" or self.in_place[2] != placed):
            self._exit_in_place()
        if kind != "inner" or self.in_place is None:
            if self.selected_scene_id != bloom.id:
                self._pick_bloom(bloom.id)
            row = next((r for r, it in enumerate(reversed(bloom.items)) if it.source == want), None)
            if row is None:
                return None
            if kind == "inner":
                self.source_list.setCurrentRow(row)
                self._open_part_item()  # in place when its bloom is on a canvas, else the sprig's own editor
                if self.in_place is None:
                    return None
            else:
                return self._pick_list_rows(row, [k[2] for k in picks or () if k[0] == "item"], bloom)
        layout = self._scene()
        if layout is None:
            return None
        row = next((r for r, it in enumerate(reversed(layout.items)) if it.source == source_id), None)
        if row is None:
            return None
        return self._pick_list_rows(row, [k[2] for k in picks or () if k[0] == "inner" and k[3] == placed], layout)

    def _pick_list_rows(self, row: int, also: list, scene: Scene) -> int:
        listed = self.source_list
        ids = [it.source for it in reversed(scene.items)]
        listed.blockSignals(True)
        try:
            listed.clearSelection()
            listed.setCurrentRow(row)
            for source_id in also:
                if source_id in ids:
                    listed.item(ids.index(source_id)).setSelected(True)
        finally:
            listed.blockSignals(False)
        self._refresh_properties()
        self._kids_soon.start()
        return row

    def _tree_row_picked(self, key: tuple, picks: list) -> None:
        if key[0] == "add":
            if self.in_place is not None:
                self._exit_in_place()
            if self.selected_scene_id != key[1]:
                self._pick_bloom(key[1])
            self.open_add_leaf()  # (user 12-27) a camera, screen, text or plugin goes in as a sprig of its own
            return
        self._focus_tree_row(key, picks)

    def _tree_icon_clicked(self, part: str, index) -> None:
        row = self.scene_tree.itemFromIndex(index)
        if row is None:
            return
        if part == "add_sprig":
            bloom = row.data(0, ROLE_BLOOM) or ""  # (Dew, build 7) the bloom's id: its Scene found nothing
            QTimer.singleShot(0, self, lambda: self._tree_row_picked(("add", bloom), []))
            return
        if part == "group":
            QTimer.singleShot(0, self, self._group_button)
            return
        if part == "tick" and self._grouping is not None:
            ticked = self._grouping["ticked"]
            ticked ^= {row.data(0, ROLE_ID)}
            row.setData(0, ROLE_TICK, row.data(0, ROLE_ID) in ticked)
            self._grouping_count()
            return
        key = self._tree_row_key(row)
        kind = key[0]
        if kind == "bloom":
            bloom_id = row.data(0, ROLE_ID)
            if part == "arrow" and row.data(0, ROLE_OPEN):
                self._shut_blooms ^= {bloom_id}
                row.setExpanded(bloom_id not in self._shut_blooms)
            elif part == "arrow":
                QTimer.singleShot(0, self, lambda: self._pick_bloom(bloom_id))
            elif part == "menu":
                rect = self.scene_tree.visualItemRect(row)
                QTimer.singleShot(0, self, lambda: self._scene_context_menu(rect.center()))
            return
        if part == "arrow" and kind == "item":
            source_id = key[2]
            self._open_groups ^= {source_id}
            opened = source_id in self._open_groups
            row.setData(0, ROLE_UNFOLDED, opened)
            row.setExpanded(opened)
            return
        QTimer.singleShot(0, self, lambda: self._tree_icon_act(part, key))

    def _tree_icon_act(self, part: str, key: tuple) -> None:
        kind, bloom_id, source_id, placed = key
        if part == "eye" and kind == "inner":  # a group's thing hides in this bloom only (as Hide Here)
            placement = next((c for c in self.collection.sources if c.id == placed), None)
            if placement is not None:
                self._set_hidden_here(placed, source_id, source_id not in self.collection.hidden_here(placement))
                self._refresh_scenes()
                self._refresh_previews()
            return
        row = self._focus_tree_row(key)
        if row is None:
            return
        if part == "eye":
            listed = self.source_list.item(row)
            shown = listed.checkState() == Qt.CheckState.Checked
            listed.setCheckState(Qt.CheckState.Unchecked if shown else Qt.CheckState.Checked)
            self._kids_soon.start()
        elif part == "lock":
            self._row_action(row, "lock")
            self._kids_soon.start()
        elif part == "trash":
            self._row_action(row, "remove")

    def _kids_wait_for_popup(self) -> bool:
        """(Dew, build 17 New Year log: "Remove 'Window Capture'?" held the window 357 ms) a pick queued the open
        bloom's rows again, and they were made inside the question's own loop as it opened. While a pop-up waits for
        an answer the rows wait too (the list is behind it), and are made once it has gone."""
        import time

        from PySide6.QtWidgets import QApplication

        if QApplication.activeModalWidget() is None:
            began = self.__dict__.pop("_kids_waited_at", None)
            if began is not None:
                waited = 1000 * (time.monotonic() - began)
                if waited >= 500:
                    log.info("blooms list: a bloom's rows waited for a pop-up (open %.1f s), made as it closed",
                             waited / 1000)
            return False
        self.__dict__.setdefault("_kids_waited_at", time.monotonic())
        later = self.__dict__.get("_kids_later")
        if later is None:
            later = self._kids_later = QTimer(self)
            later.setSingleShot(True)
            later.setInterval(150)
            later.timeout.connect(self._refresh_kids)
        later.start()
        return True

    def _refresh_kids(self) -> None:
        """The open bloom's rows again (a sprig added, hidden, locked, picked): only those, not the whole list."""
        if getattr(self.scene_tree, "dragging", False) or getattr(self.scene_tree, "holding", False):
            self._kids_after_drag = True  # (once the mouse is up)
            return
        if self._updating:
            self._kids_soon.start()
            return
        if self._kids_wait_for_popup():
            return
        open_id = self._open_bloom_id()
        rows = [r for r in self._library_rows() if r.data(0, ROLE_ROW) == "bloom"]
        target = next((r for r in rows if r.data(0, ROLE_ID) == open_id), None)
        if target is None or any(r.data(0, ROLE_OPEN) and r is not target for r in rows):
            self._refresh_scenes()  # the open bloom changed: the whole list follows
            return
        bloom = next((b for b in self.collection.scenes if b.id == open_id), None)
        if bloom is None:
            return
        was, self._updating = self._updating, True
        try:
            while target.childCount():  # not takeChildren(): Qt lets those rows go, but PySide keeps them for good
                target.removeChild(target.child(0))
            self._fill_bloom_kids(target, bloom)
            target.setExpanded(bloom.id not in self._shut_blooms)
            self._light_bloom(target)
            self.library.apply_filter()
        finally:
            self._updating = was

    def _show_on_live(self, scene_id: str, on: bool) -> None:
        scene = self.collection.scene(scene_id)
        if scene is None:
            return
        for one in self.collection.linked_with(scene.id):  # its other canvas's bloom shares its button (Lichen, build
            one.show_on_live = bool(on)  # 7: off, the linked one's name still stood in Live)
        self._changed()
        self._refresh_scenes()

    def _group_picked(self) -> None:
        """(user 12-27 "highlighting multiple sprigs then right clicking gives you the group option") Sprigs picked in
        the open bloom: the list starts ticking with them ticked (as the Group button). Things inside a group are
        grouped there, by name."""
        if self.in_place is None and self._open_bloom_id():
            self._start_grouping(self._picked_sprigs())
            return
        self._turn_into_part()
        self._refresh_scenes()

    def _picked_sprigs(self) -> set:
        """The open bloom's picked sprigs (their placement ids), groups left out: a group doesn't go in a group."""
        rows = [r for r in self.scene_tree.selectedItems() if r.data(0, ROLE_ROW) == "item"]
        return {r.data(0, ROLE_ID) for r in rows if not r.data(0, ROLE_GROUP)}

    def _group_button(self) -> None:
        """Group under the open bloom's sprigs: Ungroup with one group (or a thing in one) picked, else tick the sprigs to put together
        (the ones already picked come ticked; two or more picked and it's straight to the name)."""
        rows = [r for r in self.scene_tree.selectedItems() if r.data(0, ROLE_ROW) == "item"]
        if not rows:
            rows = list({id(r.parent()): r.parent() for r in self.scene_tree.selectedItems()
                         if r.data(0, ROLE_ROW) == "inner"}.values())
        if len(rows) == 1 and rows[0].data(0, ROLE_GROUP):
            if self._focus_tree_row(self._tree_row_key(rows[0])) is not None:
                self._ungroup_picked()
            return
        open_id = self._open_bloom_id()  # (Dew, build 7: collection.scene raises on no bloom open)
        bloom = next((s for s in self.collection.scenes if s.id == open_id), None)
        sources = {c.id: c for c in self.collection.sources}
        if bloom is None or sum(1 for it in bloom.items if it.source in sources
                                and self._group_inside(sources[it.source], bloom.canvas) is None) < 2:
            return  # (dim: fewer than two sprigs to put together)
        self._start_grouping(self._picked_sprigs())

    def _start_grouping(self, ticked: set) -> None:
        bloom_id = self._open_bloom_id()
        if not bloom_id:
            return
        self._grouping = {"bloom": bloom_id, "ticked": set(ticked)}
        self.scene_tree.clearSelection()
        self._refresh_kids()

    def _stop_grouping(self) -> None:
        self._grouping = None
        self._grouping_widgets = None
        self._refresh_kids()

    def _grouping_bar(self, row: QTreeWidgetItem) -> None:
        """The making-a-group row: "Name this group", then Cancel and Group N (dim until two are ticked)."""
        try:
            row.treeWidget()
        except RuntimeError:  # (the list was built again meanwhile)
            return
        if row.treeWidget() is None or self._grouping is None:
            return
        bar = QWidget()
        bar.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        lay = QVBoxLayout(bar)
        lay.setContentsMargins(14, 6, 6, 6)
        lay.setSpacing(8)
        name = QLineEdit(self._grouping.get("name", ""))
        name.setPlaceholderText(tt("Name this group"))
        name.setFixedHeight(30)
        name.textChanged.connect(lambda t: self._grouping is not None and self._grouping.__setitem__("name", t))
        lay.addWidget(name)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        cancel = QPushButton(tt("Cancel"))
        go = QPushButton()
        for b, extra in ((cancel, theme.CANCEL_COLORS), (go, theme.SAVE_COLORS)):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(theme.button_style(14, "0px 8px") + extra
                            + "QPushButton { min-height: 26px; max-height: 26px; font-size: 12px; }")
        cancel.clicked.connect(lambda: QTimer.singleShot(0, self, self._stop_grouping))
        go.clicked.connect(lambda: QTimer.singleShot(0, self, self._finish_grouping))
        name.returnPressed.connect(go.click)
        buttons.addWidget(cancel, 1)
        buttons.addWidget(go, 1)
        lay.addLayout(buttons)
        self._grouping_widgets = (name, go)
        self.scene_tree.setItemWidget(row, 0, bar)
        self._grouping_count()
        name.setFocus()

    def _grouping_count(self) -> None:
        widgets = getattr(self, "_grouping_widgets", None)
        if self._grouping is None or widgets is None:
            return
        n = len(self._grouping["ticked"])
        try:
            widgets[1].setText(tr("Group {n}", n=n) if n else tt("Group||verb"))
            widgets[1].setEnabled(n >= 2)
            widgets[1].setToolTip("" if n >= 2 else tr("Tick two or more sprigs"))
        except RuntimeError:
            self._grouping_widgets = None

    def _finish_grouping(self) -> None:
        """The ticked sprigs become one group where they were, so nothing moves on screen (Collection.group)."""
        grouping, self._grouping = self._grouping, None
        self._grouping_widgets = None
        bloom = self.collection.scene(grouping["bloom"]) if grouping else None
        if bloom is None or len(grouping["ticked"]) < 2:
            self._refresh_kids()
            return
        indices = [i for i, it in enumerate(bloom.items) if it.source in grouping["ticked"]]
        name = (grouping.get("name") or "").strip() or self._next_group_name(bloom)
        _part, placement = self.collection.group(bloom, indices, name)
        self._changed()
        self._refresh_scenes()
        index = next(i for i, it in enumerate(bloom.items) if it.source == placement.id)
        if self._scene() is bloom:
            self._refresh_sources(keep_row=len(bloom.items) - 1 - index)
        self._refresh_previews()

    def _next_group_name(self, bloom) -> str:
        names = {c.name for c in self.collection.sources}
        n = 1
        while tr("Group {n}", n=n) in names:
            n += 1
        return tr("Group {n}", n=n)

    def _ungroup_picked(self) -> None:
        """A group taken apart where it is: its things go straight into the bloom (Root's ungroup)."""
        scene, item = self._scene(), self._item()
        if scene is None or item is None:
            return
        index = scene.items.index(item)
        try:
            self.collection.ungroup(scene, index)
        except ValueError as exc:  # worded for the streamer: turned, cropped, has filters...
            msgbox.information(self, tt("Ungroup"), tr(str(exc)))  # (in the status bar it looked like nothing happened)
            return
        self._open_groups.discard(item.source)
        self._changed()
        self._refresh_scenes()
        self._refresh_sources()
        self._refresh_previews()

    def _list_let_go(self) -> None:
        """A click on the list ended without a drag: now open the row it picked."""
        if getattr(self, "_scenes_after_drag", False):
            self._scenes_after_drag = False
            QTimer.singleShot(0, self, self._refresh_scenes)
        if getattr(self, "_kids_after_drag", False):
            self._kids_after_drag = False
            self._kids_soon.start()
        if self._open_on_release:
            self._open_on_release = False
            self._on_scene_selected()

    def _list_drag_ended(self) -> None:
        """A drag from the list is over: the row stays shut and the list points back at what's being edited (and a
        rebuild asked for during the drag happens now)."""
        waiting = getattr(self, "_scenes_after_drag", False)
        self._scenes_after_drag = False
        if getattr(self, "_kids_after_drag", False):
            self._kids_after_drag = False
            self._kids_soon.start()
        if self._open_on_release or waiting:
            self._open_on_release = False
            QTimer.singleShot(0, self._refresh_scenes)  # after the drop has been read back from the rows

    def _make_active(self) -> None:
        scene = self._scene()
        if scene is None:
            return
        if scene.kind == "part":
            self.statusBar().showMessage(
                tr("{value} don't go on air by themselves: add them to {value2} with Sources › + › {value3}.", value=cap(PARTS), value2=a(SHOW), value3=cap(PART)), 6000)
            return
        self.collection.set_active(scene.id)
        self._changed()
        self._refresh_scenes()
        self._refresh_previews()

    def _tall_name(self, name: str, canvas_id: str) -> str:
        """(user 2026-12-09) A bloom or sprig made on the vertical side ends in " (Vertical)", like "Starting Soon
        (Vertical)", so the two sides read apart in lists; never twice."""
        name = name.strip()
        canvas = self.collection.canvas(canvas_id)
        if canvas.height <= canvas.width or name.lower().endswith("(vertical)"):
            return name
        return f"{name} (Vertical)"

    def _add_scene(self) -> None:
        """New Bloom: the sheet (app/new_bloom.py), then the bloom, its sprig and its leaves in one step."""
        from sprigcast.app import new_bloom

        choice = new_bloom.ask(self)
        if choice is not None:
            self.make_bloom(choice)

    def make_bloom(self, choice) -> Scene:
        """The bloom New Bloom's sheet asks for, on each picked canvas (switched on first if it was off)."""
        from sprigcast.app import new_bloom

        self._exit_in_place()
        turned_on = [c for c in self.collection.canvases if c.id in choice.canvases and not c.enabled]
        for canvas in turned_on:
            canvas.enabled = True
        here = self.build_canvas if self.build_canvas in choice.canvases else choice.canvases[0]
        bloom = self._new_blooms(choice.name, here, choice.canvases, folder=choice.folder)
        made = new_bloom.make_leaves(self.collection, self.collection.linked_with(bloom.id)[0]
                                     if bloom.linked_to is None else self.collection.scene(bloom.linked_to), choice,
                                     self._device_source_settings, self.source_sizes)
        for config in made:
            if config.kind == "camera":
                self._pair_capture_card_sound(config, say=False)  # the new bloom is what to look at
            elif config.kind == "game_capture":
                from sprigcast.core.capture_sound import APP, set_capture_sound

                set_capture_sound(self.collection, config, APP)  # the game's own sound, as + Add's Game Capture
        for part, kind in new_bloom.PLUGINS.items():
            if part in choice.parts:
                self._plugin_in_bloom(kind, bloom)
        first = self.collection.canvases[0].id
        if bloom.canvas != first and len(choice.canvases) == 1:
            # only on this side: it switches with the main canvas's bloom of that name, if there's one without a twin here
            same = next((s for s in self.collection.scenes if s.kind == "show" and s.canvas == first and s.linked_to is None
                         and s.name.lower() == choice.name.strip().lower()), None)
            if same is not None and all(t.canvas != bloom.canvas for t in self.collection.linked_with(same.id)):
                bloom.linked_to = same.id
        if turned_on:
            self._sync_canvas_choice()
        if here != self.build_canvas:
            self.canvas_tabs.setCurrentIndex(next(i for i, c in enumerate(self.collection.canvases) if c.id == here))
        self.selected_scene_id = self.last_bloom_id = bloom.id
        self._changed()
        self._refresh_all()
        self._show_part_editor()
        self._refresh_audio()
        return bloom

    def _plugin_in_bloom(self, kind: str, bloom: Scene) -> None:
        """A plugin's sprig on a new bloom: the one the garden already has, else one made at its usual settings. The
        plugin comes from the store first when it isn't added yet."""
        from sprigcast import plugin_store

        cls = source_class(kind)
        if cls is None:
            plugin = next((p for p in plugin_store.catalog() if p.id == kind), None)
            if plugin is None or self.plugins_dir is None:
                return
            try:
                error = plugin_store.install(self.plugins_dir, plugin, self.plugin_report)
            except OSError as exc:
                error = str(exc)
            cls = source_class(kind)
            if error is not None or cls is None:
                self.statusBar().showMessage(tr("{name} couldn't be added: {why}", name=tt(plugin.name), why=error), 8000)
                return
            self._fill_more_menu()
        kinds = {c.id: c.kind for c in self.collection.sources}
        part = next((p for p in self.collection.parts() if p.items and all(kinds.get(i.source) == kind for i in p.items)),
                    None)
        if part is not None:
            for show in self.collection.linked_with(bloom.id):
                self._place_part_in(part, show)
            return
        label = str(getattr(cls, "label", kind))
        config = SourceConfig(id=self.collection.new_source_id(kind), kind=kind, name=plugin_leaf_name(kind, label),
                              settings=dict(getattr(cls, "defaults", {}) or {}))
        if callable(getattr(cls, "starts_with", None)):
            config.settings.update(cls.starts_with(self.collection))
        self.collection.sources.append(config)
        part = self.collection.own_sprig(bloom, config.id, tuple(cls.own_sprig), config.name,
                                         getattr(cls, "own_sprig_corner", None), getattr(cls, "own_sprig_height", None),
                                         getattr(cls, "own_sprig_band", None))
        part.folder = self.collection.plugins_folder().id

    def _new_blooms(self, name: str, canvas_id: str, canvases: list[str], folder=...) -> Scene:
        """(user 2026-12-16 "get live faster") New Bloom makes it on every canvas that's on, already linked, so a
        scene is made once, not once per canvas. What's in it is still set up on each canvas on its own. The
        bloom on the main canvas comes first; the others are linked to it ("Starting Soon (Vertical)")."""
        here = None  # (Petal ONE-PANEL-SPEC, user 12-28 "we dont need bloom folder") blooms are one plain list
        main: Scene | None = None
        made: dict[str, Scene] = {}
        for canvas in canvases:
            folder = None
            if here is not None:  # the folder of that name on each canvas, if it has one
                folder = next((f.id for f in self.collection.folders_for(canvas) if f.name == here.name), None)
            label = self._tall_name(main.name if main is not None else name, canvas)
            bloom = Scene(id=self.collection.new_id("scene"), name=label, canvas=canvas,
                          linked_to=main.id if main is not None else None, folder=folder)
            self.collection.scenes.append(bloom)
            # a name no other bloom has; its own twins may share it
            bloom.name = self._free_name(label, "bloom", bloom)
            main = main or bloom
            self.collection.active_scenes.setdefault(canvas, bloom.id)
            made[canvas] = bloom
        return made[canvas_id]

    def _plugin_bloom(self, scene: Scene | None) -> Scene | None:
        """Where a new plugin's sprig goes: the bloom being built. Blooms hold sprigs only, so + Add often runs
        with a sprig open; a plugin went inside that sprig then (Dew 2026-12-07: Roll Call landed inside the
        Chat Walkers sprig). Plugins are added like sprigs (user 2026-12-06): on the bloom you came from."""
        if scene is None or scene.kind == "show":
            return scene
        canvas = self.collection.canvas(scene.canvas).id
        shows = {s.id: s for s in self.collection.scenes if s.kind == "show"}
        for bloom_id in (getattr(self, "last_bloom_id", None), self.collection.active_scenes.get(canvas)):
            bloom = shows.get(bloom_id or "")
            if bloom is not None:
                return bloom
        return scene

    def _add_part(self) -> None:
        """New Sprig: the sheet (app/new_sprig.py), then the sprig, its first leaf and the blooms it goes in."""
        from sprigcast.app import new_sprig

        choice = new_sprig.ask(self)
        if choice is not None:
            self.make_sprig(choice)

    def make_sprig(self, choice) -> Scene | None:
        """The sprig New Sprig's sheet asks for: a layout on each picked canvas, its first leaf, in the picked blooms
        (and their twins), then opened. Plugin hands over to the Plugin Sprig menu instead."""
        from sprigcast.app import new_sprig

        if choice.start == "plugin":
            if getattr(self, "more_menu", None) is not None:
                QTimer.singleShot(0, self, lambda: self.more_menu.popup(QCursor.pos()))
            return None
        canvas_id = self.sprig_canvas if self.sprig_canvas in choice.canvases else choice.canvases[0]
        folder = choice.folder
        if folder is not None and all(f.id != folder for f in self.collection.part_folders()):
            folder = None
        part = Scene(id=self.collection.new_id("part"), name=self._free_name(self._tall_name(choice.name, canvas_id),
                                                                              "sprig"),
                     canvas=canvas_id, kind="part", folder=folder)
        self.collection.scenes.append(part)
        for canvas in choice.canvases:
            if canvas != canvas_id:
                self.collection.add_shape(part, canvas, self.collection.new_id("part"))
        new_sprig.fill(self.collection, part, choice, self._device_source_settings, self.source_sizes)
        for config in [c for c in self.collection.sources if c.kind == "camera"]:
            if any(i.source == config.id for i in part.items):
                self._pair_capture_card_sound(config, say=False)
        back = self.last_bloom_id
        if choice.blooms:
            self._add_part_to_blooms(part.id, choice.blooms)
            back = choice.blooms[0] if back not in choice.blooms else back
        if back is not None:
            self.last_bloom_id = back
        self.selected_scene_id = part.id
        self._changed()
        self._refresh_all()
        self._show_part_editor()
        return part

    def _fill_add_to(self, menu, part) -> None:
        """A sprig's right-click "Add “Starting Soon” To ›": every bloom, under its canvas, with the one you're building
        first. It named only the bloom on air, so right-clicking Starting Soon offered "Add to “Be Right Back”"
        and read as if it were about Be Right Back (user 2026-12-09)."""
        canvases = [c for c in self.collection.canvases if c.enabled and self.collection.scenes_for(c.id)]
        building = getattr(self, "last_bloom_id", None)
        by_id = {c.id: c for c in self.collection.sources}

        def holds(bloom) -> bool:
            return any(self.collection.part_of(by_id[i.source]) is part for i in bloom.items if i.source in by_id)
        for canvas in canvases:
            if len(canvases) > 1:
                menu.heading(tt(canvas.id))
            blooms = self.collection.scenes_for(canvas.id)
            blooms.sort(key=lambda b: b.id != building)  # the bloom you're building first, the rest in list order
            for bloom in blooms:
                action = menu.addAction(literal(bloom.name))
                if self.collection.contains(part, bloom.id) or holds(bloom):
                    action.setEnabled(False)  # already in it, or it would hold itself
                action.triggered.connect(lambda _=False, pid=part.id, sid=bloom.id: self._add_part_source(pid, sid))

    def _fill_used_in(self, menu, part) -> None:
        """A sprig's "Used In ›": the blooms (and sprigs) that place it; picking one opens it."""
        uses = self.collection.part_uses(part.id)
        if not uses:
            menu.addAction(tt("No {SHOW} Yet", SHOW=SHOW)).setEnabled(False)
            return
        for user in uses:
            menu.addAction(literal(user.name)).triggered.connect(
                lambda _=False, sid=user.id: self._open_used_in(sid))

    def _open_used_in(self, scene_id: str) -> None:
        self.selected_scene_id = scene_id
        self._refresh_all()

    def _add_part_source(self, part_id: str, target_id: str | None = None) -> None:
        """Place a part in the selected scene (or in `target_id`, which becomes the selected scene)."""
        if target_id is not None:
            self._exit_in_place()
            self.selected_scene_id = target_id
            target = self.collection.scene(target_id)
            if target is not None and target.kind == "show":
                self.last_bloom_id = target_id  # the editor jumped there: Back and Sound's "Plays in" follow
            self._show_part_editor()
            self._refresh_sources()
        scene, part = self._scene(), self.collection.scene(part_id)
        if scene is None:
            msgbox.information(self, tr("SprigCast"), tr("Select a scene first."))
            return
        if self.collection.contains(part, scene.id):
            msgbox.information(self, tr("SprigCast"), tr("{name} already contains this scene, so it can't go inside it.", name=repr(part.name)))
            return
        config = SourceConfig(id=self.collection.new_id("part-src"), kind=PART_KIND, name=part.name,
                              settings={"scene": part.id})
        self._add_item(config)
        canvas = self.collection.canvas(self.collection.shape_for(part, scene.canvas).canvas)
        self._fit_item(size=(canvas.width, canvas.height))  # a horizontal-only part fits a vertical show too
        self._hug_placed(config, part, scene)
        if scene.kind == "show":
            self._place_in_twins(part, scene)
        self._refresh_scenes()

    def _place_in_twins(self, part: Scene, bloom: Scene) -> None:
        """(user 2026-12-16 "single sprigs can be added", "add it to both") a sprig placed in a bloom goes in the
        bloom's twins on the other canvases too, unless one already shows it: its layout for that canvas filling
        it, or else its layout fitted inside, shape kept. What's in the sprig is set up per canvas by hand."""
        by_id = {c.id: c for c in self.collection.sources}
        for twin in self.collection.linked_with(bloom.id)[1:]:
            if any(self.collection.part_of(by_id[i.source]) is self.collection.main_part(part)
                   for i in twin.items if i.source in by_id) or self.collection.contains(part, twin.id):
                continue
            self._place_part_in(part, twin)
        self._changed()

    def _place_part_in(self, part: Scene, show: Scene) -> None:
        """A sprig on top of this bloom, its layout for that canvas filling it, a plugin's card hugged."""
        config = SourceConfig(id=self.collection.new_id("part-src"), kind=PART_KIND, name=part.name,
                              settings={"scene": part.id})
        self.collection.sources.append(config)
        item = SceneItem(source=config.id)
        show.items.append(item)
        canvas = self.collection.canvas(self.collection.shape_for(part, show.canvas).canvas)
        self.collection.fit_start(item, show, (canvas.width, canvas.height), 1.0)
        self._hug_placed(config, part, show)

    def _pick_blooms_for(self, part_id: str) -> None:
        """Add to Blooms…: tick the blooms, one Add puts the sprig in each (and their twins)."""
        from sprigcast.app import blooms_pick

        part = self.collection.scene(part_id)
        if part is None:
            return
        part = self.collection.main_part(part)
        dialog = blooms_pick.BloomsPickDialog(part.name, blooms_pick.families(self.collection, part), self)
        if not modal(dialog) or not dialog.picked():
            return
        picked = dialog.picked()
        self._add_part_to_blooms(part.id, picked)
        self.statusBar().showMessage(tr("{name} is in 1 more bloom.", name=repr(part.name)) if len(picked) == 1
                                     else tr("{name} is in {n} more blooms.", name=repr(part.name), n=len(picked)),
                                     5000)

    def _add_part_to_blooms(self, part_id: str, bloom_ids: list[str]) -> None:
        """(user 2026-12-16) One sprig into several blooms at once (ticked in a list, one Add); each goes in its twins
        too, never twice in one bloom."""
        by_id = {c.id: c for c in self.collection.sources}
        part = self.collection.scene(part_id)
        for bloom_id in bloom_ids:
            bloom = next((s for s in self.collection.scenes if s.id == bloom_id and s.kind == "show"), None)
            if bloom is None or self.collection.contains(part, bloom.id) or any(
                    self.collection.part_of(by_id[i.source]) is self.collection.main_part(part)
                    for i in bloom.items if i.source in by_id):
                continue
            self._add_part_source(part_id, bloom_id)
            by_id = {c.id: c for c in self.collection.sources}

    def sprig_shared_with(self, part: Scene | None) -> list[Scene]:
        """For the edit-once line (user 2026-12-16): the other blooms that show this sprig (twins of the bloom being
        built left out), so changing it changes them too. Empty: it's only here."""
        if part is None or part.kind != "part":
            return []
        last_id = getattr(self, "last_bloom_id", None)
        family = {s.id for s in self.collection.linked_with(last_id)} if last_id and any(
            s.id == last_id for s in self.collection.scenes) else set()
        seen, out = set(), []
        for bloom in self.collection.part_uses(self.collection.main_part(part).id):
            root = bloom.linked_to or bloom.id
            if bloom.kind == "show" and bloom.id not in family and root not in seen:
                seen.add(root)
                out.append(bloom)
        return out

    def copy_sprig_just_here(self) -> None:
        """The edit-once line's button: the sprig being edited becomes a copy only the bloom being built shows."""
        scene = self._scene()
        last_id = getattr(self, "last_bloom_id", None)
        bloom = next((s for s in self.collection.scenes if s.id == last_id and s.kind == "show"), None)
        if scene is None or scene.kind != "part" or bloom is None:
            return
        copy = self.collection.copy_sprig_for(scene, bloom)
        self.selected_scene_id = self.collection.shape_for(copy, scene.canvas).id
        self._changed()
        self._refresh_all()
        self._show_part_editor()
        self.statusBar().showMessage(tr("{name} is now only in {bloom}.", name=repr(copy.name),
                                        bloom=repr(bloom.name)), 5000)

    def _hug_placed(self, config: SourceConfig, part, scene) -> None:  # noqa: ARG002 (an app's call names it)
        """A plugin card's sprig placed by hand starts cropped to its card, as one made by + Add (own_sprig): its
        box is the card, not the whole canvas (user 2026-12-08 "why is the outline longer than the actual
        overlay"); the crop then follows the card (hug_cards)."""
        if self.collection.fit_box(config, scene, self.source_sizes, self.source_sizes):
            self._changed()

    def _copy_bloom(self, scene_id: str) -> None:
        """A second bloom with the same things inside, in the same place and folder (sources are shared)."""
        scene = self.collection.scene(scene_id)
        names = {s.name for s in self.collection.scenes}
        name, n = f"{scene.name} copy", 2
        while name in names:
            name, n = f"{scene.name} copy {n}", n + 1
        copy = scene.model_copy(deep=True, update={"id": self.collection.new_id("scene"), "name": name,
                                                   "linked_to": None})
        for item in copy.items:  # a sprig's "just in this bloom" tweaks live on its placement: give the copy its own
            config = self.collection.source(item.source)
            if config.kind == PART_KIND:
                own = config.model_copy(deep=True, update={"id": self.collection.new_id("part-src")})
                self.collection.sources.append(own)
                item.source = own.id
        self.collection.scenes.insert(self.collection.scenes.index(scene) + 1, copy)
        self.selected_scene_id = copy.id
        self.last_bloom_id = copy.id
        self._changed()
        self._refresh_all()

    def _vcam_tip_due(self, config: SourceConfig) -> bool:
        from sprigcast.sources.camera import is_virtual

        from sprigcast.core.device_makers import is_effects

        name = str(config.settings.get("name", ""))
        return (config.kind == "camera" and is_virtual(name) and not is_effects(name)  # effects are the point
                and not QSettings().value(f"tips/vcam_hidden/{config.id}", False, type=bool))

    def _hide_vcam_tip(self) -> None:
        item = self._item()
        if item is not None:
            QSettings().setValue(f"tips/vcam_hidden/{item.source}", True)
        self.prop_vcam.hide()

    def _fill_swap_camera_menu(self, menu: QMenu, source_id: str) -> None:
        """Every other camera (NVIDIA Broadcast, Streamfog, Camera Hub...): one click swaps the device and
        keeps the placement, filters and size."""
        config = self.collection.source(source_id)
        here = str(config.settings.get("path", "")), str(config.settings.get("name", ""))
        others = [c for c in list_cameras() if not ((c.path and c.path == here[0]) or c.name == here[1])]
        for cam in others:
            menu.addAction(literal(camera_label(cam.name))).triggered.connect(
                lambda _=False, c=cam, sid=source_id: self._swap_camera(sid, c))
        if not others:
            menu.addAction(tt("No other camera")).setEnabled(False)

    def _swap_leaf(self, other_id: str) -> None:
        """Swap With: the picked placement shows another leaf instead, keeping its place, size, turn, crop and its
        own effects. Both leaves stay in the garden."""
        scene, item = self._scene(), self._item()
        other = next((c for c in self.collection.sources if c.id == other_id), None)
        if scene is None or item is None or other is None or item.locked:
            return
        before = next((c for c in self.collection.sources if c.id == item.source), None)
        size = self.source_sizes.get(other_id)
        old = self.source_sizes.get(item.source)
        if size and old and size[0] and size[1] and old[0] and old[1] and not item.bounded:
            # the same box on screen: its width kept, its own shape (crop is in the old picture's pixels: dropped)
            shown_w = (old[0] - item.crop[0] - item.crop[2]) * item.scale
            item.crop = (0, 0, 0, 0)
            item.scale, item.scale_y = shown_w / size[0], None
        item.source = other_id
        log.info("leaf swapped in place (%s -> %s)", before.kind if before else "?", other.kind)
        self._changed()
        self._refresh_sources(keep_row=self.source_list.currentRow())
        self.statusBar().showMessage(tr("Now showing {name} here.", name=repr(other.name)), 4000)

    def _use_real_camera(self) -> None:
        """Swap the virtual camera for the physical one behind it (same size and frame rate where it can)."""
        from sprigcast.sources.camera import real_camera

        item = self._item()
        if item is None:
            return
        config = self.collection.source(item.source)
        device = real_camera(list_cameras(), str(config.settings.get("name", "")))
        if device is None:
            self._edit_source_settings()  # nothing obvious: let them pick
            return
        self._swap_camera(config.id, device, "the Use the real camera button")

    def _swap_camera(self, source_id: str, device, why: str = "the Swap camera menu") -> None:
        """Point a camera source at another device, keeping its size and frame rate where that device can."""
        config = self.collection.source(source_id)
        log.info("%s: camera picked by hand from %s: %r", source_id, why, device.name)
        wanted = {k: config.settings[k] for k in ("width", "height", "fps", "mirror", "pause_off_screen", "delay_ms")
                  if k in config.settings}
        dialog = CameraDialog([device], {"name": device.name, "path": device.path, **wanted}, self,
                              max_fps=self._camera_max_fps(), canvas_size=self._camera_canvas_size())
        settings = dialog.settings()
        dialog.deleteLater()
        config.settings = {**config.settings, **settings, "name": device.name, "path": device.path}
        self._changed()
        self.statusBar().showMessage(tr("Now using {name}.", name=device.name), 4000)
        self._refresh_properties()

    def _fix_problem(self) -> None:
        """The inspector's fix button: pick the device/window/file again, or start the source again."""
        item = self._item()
        if item is None:
            return
        config = self.collection.source(item.source)
        if getattr(self, "_problem_fix", "") == "retry":
            if config.kind == "browser" and self.browser_host:
                self.browser_host.reload(config.id)
            else:  # any settings change makes the engine start the source afresh
                config.settings = {**config.settings, "retry": int(config.settings.get("retry", 0)) + 1}
                self._changed()
            self.source_statuses.pop(config.id, None)
            self.statusBar().showMessage(tr("Starting {name} again…", name=repr(config.name)), 4000)
            self._refresh_properties()
        else:
            self._edit_source_settings()


    def _jump_to_bloom(self, scene_id: str) -> None:
        """A bloom link: leave any sprig and edit that bloom (on its own shape)."""
        if scene_id not in {s.id for s in self.collection.scenes if s.kind == "show"}:
            return
        canvas_id = self.collection.scene(scene_id).canvas
        if canvas_id != self.build_canvas and canvas_id in self.previews:
            self._swap_shape(canvas_id)
        self._pick_bloom(scene_id)

    def _open_build_sound(self, source_id: str) -> None:
        """A sound picked (a click on its strip's name, or one just added): its strip gets the green ring. Its
        settings are a pop-up now (Petal + user 2026-12-02, mockup 41): the gear or Settings… opens it, and
        the inspector keeps showing the leaf."""
        config = next((c for c in self.collection.sources if c.id == source_id), None)
        if config is None:
            return
        self.selected_sound_id = source_id
        self.sound_strips.set_selected(source_id)
        if config.kind in ("audio_input", "audio_output") and systems.is_mac():
            self._warm_mac_sound_list()

    def _sound_plays_in(self, source_id: str) -> str:
        config = self.collection.source(source_id)
        blooms = self.collection.sound_blooms(config) if config is not None else []
        return self._names([self.collection.scene(b) for b in blooms]) if blooms else tt("Every Bloom")

    def _open_sound_pop(self, source_id: str) -> None:
        """A sound's settings in their own pop-up (V1 mockup 41), the same one Live's Sound card opens, with
        Plays in under its source (Build)."""
        from sprigcast.app.sound_pop import SoundPop

        config = next((c for c in self.collection.sources if c.id == source_id), None)
        if config is None or getattr(self, "_sound_pop", None) is not None:
            return
        self._open_build_sound(source_id)
        parts, on_file = self._sound_file_parts(source_id) or (None, None)
        placed = [s for s in self.collection.scenes if any(i.source == source_id for i in s.items)]
        self._sound_pop = SoundPop(self._sound_item(config), self._build_tune_changed,
                                   lambda sid: self._open_filters(sid, "audio"), self._rename_sound, self,
                                   self._change_sound_source, on_blooms=self._plays_in_popup,
                                   devices=self._sound_devices, on_device=self._set_sound_device,
                                   plays_in=lambda: self._sound_plays_in(source_id), file_parts=parts,
                                   on_file=on_file, on_remove=self._remove_sound,
                                   kept_by=self._names(placed) if placed else "")
        try:
            modal(self._sound_pop)
        finally:
            self._sound_pop = None
        self._refresh_audio_soon()

    def _is_sound_file(self, config) -> bool:
        """A media leaf that is a sound file (picked as one, or its file is one)."""
        if config is None or config.kind != "media":
            return False
        path = str(config.settings.get("path", "") or "")
        return is_sound_file(path) if path else config.settings.get("only") == "sound"

    def _sound_file_parts(self, source_id: str):
        """A sound file's own controls for its one settings window (user 2026-12-19: "it should not have
        two separate settings, combine both settings"), and what keeps their changes; None for other sounds."""
        config = self.collection.source(source_id)
        if not self._is_sound_file(config):
            return None
        from sprigcast.app.media_dialog import MediaDialog

        parts = MediaDialog(config.name, config.settings, self, only="sound", hotkey=self._media_key(config.id),
                            sound_blooms=self._sound_bloom_choices(),
                            on_media=lambda what, at=None, sid=config.id: self.media_control(sid, what, at))
        return parts, self._keep_sound_file

    def _keep_sound_file(self, source_id: str, changes: dict, parts) -> None:
        """A change to a sound file's own settings, kept as it's made."""
        config = self.collection.source(source_id)
        if config is None:
            return
        if changes:
            old_stem = Path(str(config.settings.get("path", "") or "")).stem
            config.settings = {**config.settings, **changes}
            new_stem = Path(str(config.settings.get("path", "") or "")).stem
            if new_stem and config.name in (old_stem, old_stem.replace("_", " ")):  # named after its file: follows it
                config.name = new_stem.replace("_", " ")
        self._keep_media_key(config.id, parts)
        self._changed()
        self._refresh_audio_soon()

    def _warm_mac_sound_list(self) -> None:
        """A Mac's mic listing, made on a worker while a sound's controls show, for Change to pick from at once."""
        from sprigcast.core import workers
        from sprigcast.sources import avfoundation

        running = getattr(self, "_mac_listing", None)
        if running is not None and not running.done():  # one at a time: a second one only waited on the first
            return
        self._mac_listing = workers.run(avfoundation.list_devices, True, name="mac-sound-list")

    def _plays_in_popup(self, source_id: str | None = None) -> None:
        """Blooms (V1 mockup 44): the blooms a sound plays in, as a pop-up with Save (it was a menu)."""
        from sprigcast.app.sound_pickers import BloomsPicker

        source_id = source_id or self.selected_sound_id
        if source_id is None:
            return
        config = self.collection.source(source_id)
        several = len(self.collection.canvases) > 1
        first = self.collection.canvases[0].id
        blooms = [(b.id, tr(b.name if not several or b.canvas == first else f"{b.name}  ({b.canvas})"))
                  for b in self.collection.bloom_choices()]
        dialog = BloomsPicker(blooms, list(self.collection.sound_blooms(config)), f"Every {SHOW}", self)
        if modal(dialog):
            self._set_sound_blooms(source_id, dialog.picked())

    def _close_build_sound(self, refresh: bool = True) -> None:
        self.selected_sound_id = None
        self.sound_strips.set_selected(None)
        self.build_stage.right_stack.setCurrentIndex(0)
        if refresh:
            self._refresh_scenes()

    def _build_tune_changed(self, source_id: str, changes: dict) -> None:
        self._on_sound_changed(source_id, changes)
        self._refresh_audio_soon()  # Live's Sound card shows the same sound
        if "muted" in changes:
            self._refresh_scenes()

    def _sprig_dropped(self, _canvas_id: str, part_id: str) -> None:
        """A sprig dragged from the library onto the canvas or into Inside: put it in what you're editing."""
        if self.mode != "build" or part_id not in {p.id for p in self.collection.parts()}:
            return
        self._add_part_source(part_id)

    # Live states ---------------------------------------------------------------------

    def _edit_states(self, part_id: str) -> None:
        part = self.collection.main_part(self.collection.scene(part_id))
        dialog = StatesDialog(self.collection, part, self)
        if modal(dialog):
            dialog.apply_to(part)
            self._changed()
            self._refresh_scenes()
            self.live_panel.show_scenes(self.collection)

    def _set_overlay(self, part_id: str | None) -> None:
        """This sprig is the Overlay, drawn on top of every bloom (None: there is none)."""
        self.collection.overlay = part_id
        self._changed()
        self._refresh_scenes()

    def _split_shape(self, shape_id: str) -> None:
        """A sprig's layout for the other canvas becomes a sprig of its own (core: SceneCollection.split_shape)."""
        shape = next((s for s in self.collection.scenes if s.id == shape_id), None)
        if shape is None or self.collection.split_shape(shape) is None:
            return
        self._changed()
        self._refresh_scenes()

    def _keep_overlay(self, scene_id: str, on: bool) -> None:
        """Whether this bloom has the Overlay drawn on top of it."""
        self.collection.scene(scene_id).overlay = bool(on)
        self._changed()

    def _set_sprig_state(self, part_id: str, name: str | None) -> None:
        """From Live (or a hotkey): switch a sprig's look everywhere it's used. The engine fades it."""
        self.collection.set_state(part_id, name)
        self._changed()
        self.live_panel.show_scenes(self.collection)

    # Per-placement tweaks ------------------------------------------------------------

    def _fill_tweaks_menu(self, menu: QMenu, placement_id: str) -> None:
        """Tick what this placement shows. Unticked items are hidden here only; the sprig itself is unchanged."""
        placement = self.collection.source(placement_id)
        part = self.collection.part_of(placement)
        if part is None:
            return
        menu.setToolTipsVisible(True)
        hidden = self.collection.hidden_here(placement)
        seen: set[str] = set()
        for shape in self.collection.shapes(part):
            for inner in reversed(shape.items):  # top-most first, like the Sources list
                if inner.source in seen:
                    continue
                seen.add(inner.source)
                action = menu.addAction(literal(self.collection.source(inner.source).name))
                action.setCheckable(True)
                action.setChecked(inner.source not in hidden)
                action.setToolTip(tr("Untick to hide it in this {SHOW} only. Other {SHOWS} using the {PART} still show it.", SHOW=SHOW, SHOWS=SHOWS, PART=PART))
                action.toggled.connect(lambda on, sid=inner.source: self._set_hidden_here(placement_id, sid, not on))
        if not seen:
            menu.addAction(tt("The {PART} is empty", PART=PART)).setEnabled(False)
        menu.addSeparator()
        reset = menu.addAction(tt("Show everything (undo tweaks)"))
        reset.setEnabled(bool(hidden))
        reset.triggered.connect(lambda: self._reset_tweaks(placement_id))

    def _set_hidden_here(self, placement_id: str, inner_id: str, hide: bool) -> None:
        placement = self.collection.source(placement_id)
        hidden = self.collection.hidden_here(placement)
        hidden = hidden | {inner_id} if hide else hidden - {inner_id}
        settings = {k: v for k, v in placement.settings.items() if k != "hide"}
        if hidden:
            settings["hide"] = sorted(hidden)
        placement.settings = settings
        self._changed()
        self._refresh_source_labels()

    def _reset_tweaks(self, placement_id: str) -> None:
        placement = self.collection.source(placement_id)
        placement.settings = {k: v for k, v in placement.settings.items() if k != "hide"}
        self._changed()
        self._refresh_source_labels()

    def _turn_into_part(self) -> None:
        """Move the selected sources into a new part, placed where they were, so nothing moves on screen."""
        scene = self._scene()
        rows = sorted({self.source_list.row(r) for r in self.source_list.selectedItems()})
        if scene is None or not rows:
            return
        indices = [len(scene.items) - 1 - row for row in rows]
        first = self.collection.source(scene.items[indices[0]].source).name
        name, ok = popups.ask_text(
            self, tr("Turn into {value}", value=a(PART)), tr("{value} name", value=cap(PART)), first if len(rows) == 1 else "", "Make")
        if not ok or not name.strip():
            return
        part, placement = self.collection.make_part(scene, indices, name.strip())
        self._changed()
        index = next(i for i, it in enumerate(scene.items) if it.source == placement.id)
        self._refresh_scenes()
        self._refresh_sources(keep_row=len(scene.items) - 1 - index)
        self._refresh_previews()
        self.statusBar().showMessage(
            tr("Made the {PART} {name}. Double-click it to edit.", PART=PART, name=repr(part.name)), 8000)

    def _show_part_editor(self) -> None:
        """A selected part opens in place of the canvases (Build mode only); selecting a show closes it."""
        scene = self._scene()
        if scene is None or scene.kind != "part" or self.mode != "build" or self.in_place is not None:
            # A sprig open in place keeps being read back: this ran again after a leaf's pop-up closed (Save, a
            # new link) and stopped it, so the open sprig's picture froze on its last frame (Dew 2026-12-08)
            self.engine.editing_part = self.in_place[3] if self.in_place is not None and self.mode == "build" else None
            self.part_preview.canvas_id = "part:"
            self.center.setCurrentIndex(0)
            return
        self._last_sprig_id = scene.id  # Ctrl+B comes back to it (_quick_switch)
        canvas = self.collection.canvas(scene.canvas)
        if self.part_preview.canvas_id != f"part:{scene.id}":
            self.part_preview._image = None
        self.part_preview.canvas_id = f"part:{scene.id}"
        self.part_preview.title = scene.name
        self.part_preview.aspect = (canvas.width, canvas.height)
        self.part_preview.output_size = lambda c=canvas.id: self.collection.canvas(c).output_size()
        self.engine.editing_part = scene.id
        self.center.setCurrentIndex(1)
        self._refresh_previews()

    def _edit_shape(self, canvas_id: str) -> None:
        """Switch the part editor to the part's layout for a canvas, making that layout first if needed."""
        scene = self._scene()
        if scene is None or scene.kind != "part":
            return
        main = self.collection.main_part(scene)
        shape = next((s for s in self.collection.shapes(main) if s.canvas == canvas_id), None)
        if shape is None:
            shape = self.collection.add_shape(main, canvas_id, self.collection.new_id(f"{main.id}-{canvas_id}"),
                                              sizes=self.source_sizes)
            self._changed()
            self.statusBar().showMessage(
                tr("Made a {canvas_id} layout for {name}, copied from its {canvas} one.", canvas_id=canvas_id, name=repr(main.name), canvas=main.canvas), 6000)
        self.selected_scene_id = shape.id
        self._refresh_scenes()
        self._refresh_sources()
        self._show_part_editor()

    def _remove_shape(self) -> None:
        scene = self._scene()
        if scene is None or scene.shape_of is None:
            return
        main = self.collection.main_part(scene)
        question = (f"Remove the {scene.canvas} layout of {main.name!r}?\n\n"
                    f"{scene.canvas.capitalize()} {SHOWS} will use its {main.canvas} layout, scaled to fit.")
        if msgbox.question(self, tr("Remove layout"), tr(question), go=tt("Remove")) != QMessageBox.StandardButton.Yes:
            return
        self.collection.remove_shape(scene)
        self.selected_scene_id = main.id
        self._changed()
        self._refresh_all()
        self._show_part_editor()

    # Editing a part in place -------------------------------------------------------

    def _in_place_state(self):
        """(canvas id, show, placement item, part layout, layout size) while editing in place, else None.

        Drops the in-place edit when what it pointed at has gone (the show left the canvas, the
        placement or part was removed, or the part got another layout for this canvas).
        """
        if self.in_place is None:
            return None
        canvas_id, show_id, placement_id, layout_id = self.in_place
        show = self._shown_scene(canvas_id)
        placement = next((i for i in show.items if i.source == placement_id), None) if show else None
        part = self.collection.part_of(self.collection.source(placement_id)) if placement else None
        layout = self.collection.shape_for(part, canvas_id) if part else None
        if show is None or show.id != show_id or layout is None or layout.id != layout_id:
            self.in_place = None
            self.engine.editing_part = None
            if self.selected_scene_id == layout_id:
                self.selected_scene_id = show.id if show else None
            return None
        canvas = self.collection.canvas(layout.canvas)
        return canvas_id, show, placement, layout, (canvas.width, canvas.height)

    def _on_preview_opened(self, canvas_id: str, index: int) -> None:
        """Double-click in a preview: on a part, edit it in place; outside the part being edited, finish."""
        if self.in_place is not None:
            if index < 0 or self.in_place[0] != canvas_id:
                self._exit_in_place()
            return
        show = self._shown_scene(canvas_id)
        if show is None or not 0 <= index < len(show.items):
            return
        placed = self.collection.source(show.items[index].source)
        inner = self._sprig_settings_leaf(placed, canvas_id) if placed is not None and placed.kind == PART_KIND else None
        if inner is not None and not _from_plugin(inner):
            inner = None  # a sprig of your own with one thing in it still opens in place, to move that thing
        if inner is not None:  # a plugin's own sprig (Random Clip Player and its frame): its settings, as its gear
            log.info("double-click on %s's sprig: its settings open", inner.kind)
            self._edit_source_settings(inner)  # (Dew, build 16: it opened as a group, "Esc to finish")
            return
        self._enter_in_place(canvas_id, show, show.items[index])

    def _open_part_item(self) -> None:
        """Open the selected part placement: in place when its show is on a canvas, else in the part editor."""
        scene, item = self._scene(), self._item()
        if scene is None or item is None:
            return
        part = self.collection.part_of(self.collection.source(item.source))
        if part is None:
            return
        # (user 2026-12-28 "i cant select any of these") Build shows the bloom you picked, on air or not: a group's
        # things open in place in it. Only the on-air bloom did, so a thing in any other bloom jumped to the sprig.
        if scene.kind == "show" and (self.collection.active_scenes.get(scene.canvas) == scene.id
                                     or self.mode == "build"):
            self._enter_in_place(scene.canvas, scene, item)
            return
        if self.in_place is not None:
            # A sprig inside the one open in place: finish in place first, else the canvas kept drawing the old
            # sprig's last picture over the show, frozen (Dew 2026-12-08, Watch Party Video inside NC Watch Party)
            self._exit_in_place()
        self.selected_scene_id = self.collection.shape_for(part, scene.canvas).id
        self._refresh_scenes()
        self._refresh_sources()
        self._show_part_editor()

    def _enter_in_place(self, canvas_id: str, show: Scene, item: SceneItem) -> None:
        part = self.collection.part_of(self.collection.source(item.source))
        if part is None:
            return
        layout = self.collection.shape_for(part, canvas_id)
        if item.rotation % 360 != 0:
            # Editing through a rotated placement would turn every drag sideways: use the part editor.
            self.selected_scene_id = layout.id
            self._refresh_scenes()
            self._refresh_sources()
            self._show_part_editor()
            return
        self.in_place = (canvas_id, show.id, item.source, layout.id)
        self.selected_scene_id = layout.id
        self._show_part_editor()  # closes the part editor if it was open: the show stays on screen
        self.engine.editing_part = layout.id  # read the part back alone, to draw it bright over the dimmed show
        self._refresh_scenes()
        self._refresh_sources()
        self._refresh_previews()
        self.previews[canvas_id].setFocus()

    def _exit_in_place(self) -> None:
        """Finish editing in place: back to the show, with the part's placement selected."""
        if self.in_place is None:
            return
        canvas_id, show_id, placement_id, _layout = self.in_place
        self.in_place = None
        self.engine.editing_part = None
        show = next((s for s in self.collection.scenes if s.id == show_id), None)
        row = None
        if show is not None:
            self.selected_scene_id = show.id
            index = next((i for i, it in enumerate(show.items) if it.source == placement_id), None)
            row = None if index is None else len(show.items) - 1 - index
        self._refresh_scenes()
        self._refresh_sources(keep_row=row)
        self._refresh_previews()

    def _close_part(self) -> None:
        """Back to the bloom you came from (or the one on air)."""
        # The bloom on the canvas the tabs show (Dew, 0.6 test build 4: after switching Horizontal/Vertical with a
        # sprig open, Back went to the other canvas's bloom, or to the first canvas's on-air one)
        back = self._back_bloom()
        self.selected_scene_id = back.id if back is not None else None
        if back is not None:
            self.last_bloom_id = back.id
        self._refresh_scenes()
        self._refresh_sources()
        self._show_part_editor()

    def _back_bloom(self):
        """The bloom ← Back goes to, on the canvas the tabs show: the one you came from, its linked twin for this
        canvas, else this canvas's on-air bloom, else its first."""
        canvas_id = getattr(self, "build_canvas", None)
        shows = {s.id: s for s in self.collection.scenes if s.kind == "show"}
        back = shows.get(getattr(self, "last_bloom_id", None) or "")
        if back is not None and canvas_id and back.canvas != canvas_id:
            back = next((s for s in self.collection.linked_with(back.id) if s.canvas == canvas_id), None)
        if back is None and canvas_id:
            back = self.collection.active_scene(canvas_id)
        if back is None and canvas_id:
            back = next((s for s in self.collection.scenes_for(canvas_id)), None)
        return back

    def _rename_scene(self) -> None:
        scene = self._scene()
        if scene is None:
            return

        def keep(name: str) -> None:
            self._name_scene(scene, name)

        # (user 2026-12-03 "change all in place") on its library row or Live tile when one is showing
        if self._rename_row(ROLE_ID, scene.id, scene.name, keep) or self._rename_tile(scene.id, scene.name, keep):
            return
        kind = PART if scene.kind == "part" else SHOW
        name, ok = popups.ask_text(self, tt("Rename {KIND}", KIND=kind), tt("Name"), scene.name, "Rename")
        if ok:
            keep(name)

    def _free_name(self, name: str, what: str, me=None) -> str:
        """A name no other bloom, sprig or leaf has (see SceneCollection.free_name), saying so when it changed."""
        free = self.collection.free_name(name, what, me)
        if free != name.strip():
            self.statusBar().showMessage(tr("{name} is taken, so this one is {free}.", name=repr(name.strip()),
                                            free=repr(free)), 6000)
        return free

    def _name_scene(self, scene, name: str) -> None:
        if name.strip() and name.strip() != scene.name:
            own = self.collection.own_sprig_of(scene) if scene.kind == "show" else None
            old = scene.name
            family = scene if scene.kind == "part" else own  # the sprig that is renamed, by its first layout's name
            old_part = self.collection.main_part(family).name if family is not None else ""
            if scene.shape_of is not None and scene.name == self._tall_name(old_part, scene.canvas):
                # a linked vertical layout: "Cam (Vertical)" renames the one sprig "Cam"
                scene = self.collection.main_part(scene)
                name = re.sub(r"\s*\(vertical\)$", "", name.strip(), flags=re.IGNORECASE) or old_part
            scene.name = self._free_name(name, "sprig" if scene.kind == "part" else "bloom", scene)
            if scene.kind == "show" and scene.linked_to is None:
                # (user 2026-12-16 "things feel redundant") one rename: its twins that carried its name follow
                # ("Main (Vertical)" -> "Stream (Vertical)"), and so does its own sprig
                for twin in self.collection.linked_with(scene.id)[1:]:
                    if twin.name in (old, self._tall_name(old, twin.canvas)):
                        twin.name = self._free_name(self._tall_name(scene.name, twin.canvas), "bloom", twin)
                if own is not None:
                    scene, name = own, scene.name
                    scene.name = self._free_name(name, "sprig", scene)
            if scene.kind == "part":
                main = self.collection.main_part(scene)
                tall = {}  # a linked layout, and its places, keep " (Vertical)" (user 2026-12-29)
                for shape in self.collection.shapes(main):
                    was = shape.name
                    shape.name = scene.name
                    if shape is not main and was == self._tall_name(old_part, shape.canvas) != old_part:
                        shape.name = tall[was] = self._tall_name(scene.name, shape.canvas)
                for source in self.collection.sources:
                    if self.collection.part_of(source) is main:
                        source.name = tall.get(source.name, scene.name)
            self._changed()
            self._refresh_all()

    def _delete_key(self) -> None:
        """Build's Delete: in the Blooms / Sprigs list it's the list's (a bloom or sprig), elsewhere the leaf's."""
        from PySide6.QtWidgets import QApplication

        focus = QApplication.focusWidget()
        if focus is not None and (focus is self.scene_tree or self.scene_tree.isAncestorOf(focus)):
            self._delete_key_in_list()
            return
        self._remove_item(ask=True)

    def _delete_key_in_list(self) -> None:
        """The Delete key in the Blooms / Sprigs list: a picked bloom or sprig asks to be removed (a folder, a
        heading or a sound row is left alone; a rename box open in the list keeps its own Delete)."""
        if self.scene_tree.state() == self.scene_tree.State.EditingState:
            return
        if len(self._picked_rows()) > 1:
            self._remove_picked()
            return
        item = self.scene_tree.currentItem()
        if item is None or not item.isSelected():  # (the list is built again after a pick: the picked sprig then)
            item = next((r for r in self.scene_tree.selectedItems() if r.data(0, ROLE_ROW) in ("item", "inner")),
                        item)
        if item is not None and item.data(0, ROLE_ROW) in ("item", "inner"):  # (Dew, build 6) a sprig in the list
            kind = item.data(0, ROLE_ROW)  # every one picked goes, after one pop-up that names them all
            picks = [self._tree_row_key(r) for r in self.scene_tree.selectedItems() if r.data(0, ROLE_ROW) == kind]
            if self._focus_tree_row(self._tree_row_key(item), picks) is not None:
                self._remove_item(ask=True)
            return
        if item is None or item.data(0, ROLE_ROW) not in ("bloom", "sprig"):
            return
        self._remove_scene()

    def _library_rows(self) -> list:
        out, todo = [], [self.scene_tree.topLevelItem(i) for i in range(self.scene_tree.topLevelItemCount())]
        while todo:
            row = todo.pop(0)
            out.append(row)
            todo[:0] = [row.child(i) for i in range(row.childCount())]
        return out

    def _picked_rows(self) -> list:
        """The blooms and sprigs picked in the list (folders, headings and sound rows left out), in list order."""
        return [r for r in self._library_rows() if r.isSelected() and r.data(0, ROLE_ROW) in ("bloom", "sprig")]

    def _picked_ids(self) -> set:
        return {r.data(0, ROLE_ID) for r in self._picked_rows()} if hasattr(self, "scene_tree") else set()

    def _remove_picked(self) -> None:
        """(user 2026-12-17 "select multiple sprigs at once so the user can delete multiple") every picked bloom
        and sprig goes after one pop-up that names them all."""
        blooms, sprigs = [], []
        for row in self._picked_rows():
            scene = self.collection.scene(row.data(0, ROLE_ID))
            if scene is None:
                continue
            if scene.kind == "part":
                part = self.collection.main_part(scene)
                if part not in sprigs:
                    sprigs.append(part)
            elif scene not in blooms:
                blooms.append(scene)
        if len(blooms) + len(sprigs) <= 1:
            self._remove_scene()
            return
        for canvas in {b.canvas for b in blooms}:
            if all(s in blooms for s in self.collection.scenes_for(canvas)):
                msgbox.information(self, tr("SprigCast"), tr("Each canvas needs at least one bloom."))
                return
        names = [b.name for b in blooms] + [p.name for p in sprigs]
        count = len(names)
        kind = (tr("Blooms") if not sprigs else tr("Sprigs") if not blooms else tr("Blooms and Sprigs"))
        question = tr("Remove these {count} {kind}?", count=count, kind=kind.lower()) + "\n\n" + \
            "\n".join(f"•  {n}" for n in names[:12]) + (f"\n•  … +{count - 12}" if count > 12 else "")
        used = sorted({s.name for p in sprigs for s in self.collection.part_uses(p.id) if s not in blooms})
        if used:
            question += "\n\n" + tr("They disappear from: {names}.", names=", ".join(used))
        going = self.collection.would_remove(blooms + [sh for p in sprigs for sh in self.collection.shapes(p)])
        if going:
            question += "\n\n" + tr("These go with them (nothing else uses them): {names}.", names=", ".join(going))
        if msgbox.question(self, tr("Remove {count} {kind}", count=count, kind=kind), question, go=tt("Remove")) \
                != QMessageBox.StandardButton.Yes:
            return
        for part in sprigs:
            if any(s.id == part.id for s in self.collection.scenes):
                self.collection.remove_sprig(part)
        gone = {b.id for b in blooms}
        self.collection.scenes = [s for s in self.collection.scenes if s.id not in gone]
        for other in self.collection.scenes:
            if other.linked_to in gone:
                other.linked_to = None
        for canvas, active in list(self.collection.active_scenes.items()):
            if active in gone or (active is not None and self.collection.scene(active) is None):
                left = self.collection.scenes_for(canvas)
                if left:
                    self.collection.active_scenes[canvas] = left[0].id
        for bloom in blooms:
            for item in bloom.items:
                self.collection.remove_source_if_unused(item.source)
        if getattr(self, "last_bloom_id", None) in gone or self.collection.scene(getattr(self, "last_bloom_id", None) or "") is None:
            self.last_bloom_id = self.collection.active_scenes.get(self.build_canvas)
        self.selected_scene_id = self.collection.active_scenes.get(self.build_canvas)
        self.scene_tree.clearSelection()
        self._show_sound_where()
        self._changed()
        self._refresh_all()
        self._show_part_editor()

    def _remove_scene(self) -> None:
        scene = self._scene()
        if scene is None:
            return
        if scene.kind == "part":
            self._remove_part(self.collection.main_part(scene))
            return
        if len(self.collection.scenes_for(scene.canvas)) == 1:
            msgbox.information(self, tr("SprigCast"), tr("Each canvas needs at least one bloom."))
            return
        twin = next((o for o in self.collection.linked_with(scene.id)[1:]
                     if len(self.collection.scenes_for(o.canvas)) > 1), None)
        gone = [scene]
        if twin is not None:  # (Dew, build 7: "test" was removed, "test (Vertical)" stayed) both at once, or this one
            where = self._remove_where(scene.name, scene, twin, self.collection.would_remove([scene, twin]))
            if where is None:
                return
            if where == "both":
                gone.append(twin)
        question = f"Remove {scene.name!r}?"
        going = self.collection.would_remove(gone)
        if going:
            question += f"\n\nThese go with it (nothing else uses them): {', '.join(going)}."
        # (Maple, build 19 Mac: the title said "Remove Scene"; the app says bloom)
        if twin is None and msgbox.question(self, tr("Remove Bloom"), tr(question), go=tt("Remove")) != QMessageBox.StandardButton.Yes:
            return
        for one in gone:
            self._drop_bloom(one)
        self.selected_scene_id = self.collection.active_scenes.get(scene.canvas)
        self._changed()
        self._refresh_all()

    def _drop_bloom(self, scene: Scene) -> None:
        """One bloom out of the garden, with what only it used."""
        self.collection.scenes = [s for s in self.collection.scenes if s.id != scene.id]
        if "sprigcast.key_lights" in sys.modules:  # its Lights rule goes with it (a new bloom may get its id)
            sys.modules["sprigcast.key_lights"].forget_bloom(scene.id)
        for other in self.collection.scenes:
            if other.linked_to == scene.id:
                other.linked_to = None
        if self.collection.active_scenes.get(scene.canvas) == scene.id:
            self.collection.active_scenes[scene.canvas] = self.collection.scenes_for(scene.canvas)[0].id
        for item in scene.items:
            self.collection.remove_source_if_unused(item.source)

    def _manage_loose_sprig(self, part_id: str, what: str, parent=None):
        """Add a Sprig's Not in a Bloom chips: "rename" gives the new name (or None), "delete" True once it's gone."""
        part = next((sc for sc in self.collection.scenes if sc.id == part_id), None)
        if part is None:
            return None
        parent = parent or self
        if what == "rename":
            name, ok = popups.ask_text(parent, tt("Rename {KIND}", KIND=PART), tt("Name"), part.name, "Rename")
            if not ok or not name.strip() or name.strip() == part.name:
                return None
            self._name_scene(part, name)
            return part.name
        if what == "delete":
            question = tr("Delete the {PART} {name}? It isn't in any bloom.", PART=PART, name=repr(part.name))
            going = self.collection.would_remove(self.collection.shapes(part))
            if going:
                question += "\n\n" + tr("These go with it (nothing else uses them): {names}.", names=", ".join(going))
            if msgbox.question(parent, tr("Delete {PART}", PART=PART), question, go=tt("Delete")) != QMessageBox.StandardButton.Yes:
                return False
            self.collection.remove_sprig(part)
            self._changed()
            self._refresh_all()
            return True
        return None

    def _remove_part(self, part: Scene) -> None:
        uses = self.collection.part_uses(part.id)
        question = f"Remove the {PART} {part.name!r}?"
        if uses:
            names = ", ".join(s.name for s in uses)
            question += f"\n\nIt's used in {len(uses)} bloom{'s' if len(uses) != 1 else ''} ({names}) and will disappear from them."
        going = self.collection.would_remove(self.collection.shapes(part))
        if going:
            question += f"\n\nThese go with it (nothing else uses them): {', '.join(going)}."
        if msgbox.question(self, tr("Remove {PART}", PART=PART), tr(question), go=tt("Remove")) != QMessageBox.StandardButton.Yes:
            return
        back = self._back_bloom()  # (Dew, build 16) the open sprig removed: back to the bloom you came from, so
        self.collection.remove_sprig(part)  # Leaves and Sound's "Plays in" name the same bloom
        back = back if back is not None and any(sc.id == back.id for sc in self.collection.scenes) else None
        self.selected_scene_id = back.id if back is not None else \
            self.collection.active_scenes.get(self.collection.canvases[0].id)
        if back is not None:
            self.last_bloom_id = back.id
        self._show_sound_where()
        self._changed()
        self._refresh_all()
        self._show_part_editor()

    # Source actions --------------------------------------------------------------

    def _add_item(self, config: SourceConfig) -> None:
        scene = self._scene()
        if scene is None:
            msgbox.information(self, tr("SprigCast"), tr("Select a scene first."))
            return
        if scene.kind == "show" and config.kind != PART_KIND:
            # (user 12-27 "like obs scenes and sources", Root's plan) a thing added to a bloom is a sprig of its own:
            # a one-thing sprig, shown as that thing in the list
            scene = self._open_new_thing_sprig(scene, config.name)
        if config.kind in self.CANVAS_SIZED_KINDS:  # (user 2026-12-08) a web page overlay lays out for this canvas
            _k, _vx, _vy, _left, _top, region_w, region_h = self.collection.view_region(scene)
            plain = {"width": 800, "height": 600}  # the page's own start size: never picked by the user
            if all(config.settings.get(key, value) == value for key, value in plain.items()):
                config.settings = {**config.settings, "width": round(region_w), "height": round(region_h)}
        if config.kind != PART_KIND:
            config.name = self._free_name(config.name, "leaf")
        self.collection.sources.append(config)
        item = SceneItem(source=config.id)
        if config.kind == "text":  # a little in from the corner, readable (Maple, build 16: + Add's Text sat at 0, 0)
            self.collection.starting_place(item, config.kind, scene)
        scene.items.append(item)
        # (user 2026-12-16 "single sprigs can be added but leaves added to those sprigs should not be added to
        # both unless i set them up") a leaf stays on the canvas it was added on; a sprig placed in a bloom goes in
        # its twin too (_add_part_source)
        twins: list[Scene] = []
        # A sprig is placed by _add_part_source (filling the canvas, or hugging its card) before its size is known:
        # fitted again into START_SHARE once the engine said its size, every sprig came in shrunk to 2/3 of the
        # canvas (user 2026-12-16 "it always shrinks instead of fitting to the canvas").
        if config.kind not in (*self.AUDIO_KINDS, "text", "chat", PART_KIND):  # (chat: placed by _add_chat)
            # placed once its picture's size is known (_place_new_sources)
            self._start_sizes[config.id] = [scene.id] + [t.id for t in twins]
        self._changed()
        self._refresh_sources(keep_row=0)

    # (user 2026-12-08 "added to the horizontal gives the horizontal version while on vertical gives the vertical
    # version ... do not set placement to 1280 x 720") the start box is this share of the canvas (or of the part a
    # sprig covers) in ITS shape: 1280x720 on 1920x1080, 720x1280 on 1080x1920; a picture drawn for the canvas
    # (a web page, a plugin that fills it) fills it instead, so it starts at its best size, ready to adjust
    START_SHARE = 2 / 3
    CANVAS_SIZED_KINDS = ("browser",)

    PICTURE_LEAVES_EVERY_S = 30  # how often the leaves on air are looked at while streaming (said only on change)

    def _say_picture_leaves(self) -> None:
        """While streaming, the leaves drawn bigger than their source gives, or stretched, in the log once and again
        whenever that changes (output/picture_log.py). Mikedog151's earlier log read a capture card at 640x480
        onto a 1280x720 canvas: soft, smeared HUD text however high the bitrate."""
        if self.streaming is None:
            self._picture_leaves_said = {}
            return
        now = time.monotonic()
        if now - getattr(self, "_picture_leaves_at", 0.0) < self.PICTURE_LEAVES_EVERY_S:
            return
        self._picture_leaves_at = now
        from sprigcast.output.picture_log import flat_items, leaves_line, soft_leaves

        said = getattr(self, "_picture_leaves_said", None) or {}
        names = {s.id: s.name for s in self.collection.sources}
        sizes = self._sizes_that_can_be_soft()
        for canvas in self.collection.canvases:
            scene_id = self.collection.active_scenes.get(canvas.id)
            if not canvas.enabled or not scene_id:
                continue
            try:
                scene = self.collection.scene(scene_id)
                soft = soft_leaves(flat_items(self.collection, scene), sizes, names,
                                   (canvas.width, canvas.height), canvas.output_size())
                line = leaves_line(canvas.id, scene.name, soft)
            except Exception as exc:  # noqa: BLE001 - a log line never gets in the way
                log.debug("picture leaves: %s", exc)
                continue
            if said.get(canvas.id) != line:
                said[canvas.id] = line
                log.info(line)
        self._picture_leaves_said = said
    def _say_sound_notes(self) -> None:
        """Heads-ups from the sound side (audio/notes.py): a split-off app nobody heard, a microphone with no room
        left before it distorts."""
        from sprigcast.audio import notes

        for title, detail, mic in notes.take():
            more = {}
            if mic and any(s.id == mic for s in self.collection.sources):
                more = {"link": tr("Clean up"), "on_click": lambda sid=mic: self._clean_up_mic(sid)}
            self._saved_note(tr(title), detail=tr(detail) if detail else "", kind="warn", ms=20000, **more)

    def _clean_up_mic(self, source_id: str) -> None:
        """The sound note's Clean up: a Noise Gate, Noise Suppression and a Limiter, whichever the mic lacks."""
        from sprigcast.audio.mic_fix import clean_up_mic

        added = clean_up_mic(self.collection, source_id)
        if not added:
            self._say(tr("It already has a Noise Gate, Noise Suppression and a Limiter."))
            return
        log.info("sound %s: cleaned up with %s", source_id, ", ".join(added))
        self._changed()
        self._refresh_audio()
        self._say(tr("Added {filters}. Open its filters to fine-tune.", filters=", ".join(added)))

    def _say_share_question(self, statuses: dict) -> None:
        """Wayland: the desktop's "share your screen" question can open behind SprigCast's window (GNOME, Dew row
        185): a note says it's waiting there, once per question."""
        asking = {sid for sid, st in statuses.items() if "screen-share question" in str(st)}
        said = getattr(self, "_share_asked", set())
        if asking - said:
            self._saved_note(tr("Your desktop is asking which screen to share"),
                             detail="Its window may be behind SprigCast", kind="warn", ms=20000)
        elif said and not asking and getattr(self, "saved_note", None) is not None:
            # answered or canceled: the note goes with the question (it stayed its full 20 s, 0.6 test build 10)
            self.saved_note.let_go("Your desktop is asking which screen to share")
        self._share_asked = asking

    def _say_lost_sounds(self, statuses: dict) -> None:
        """A mic or desktop sound that was working and whose device went away: a note says so, and another when
        it's back. Mikedog151's mic was gone 2 min 50 s mid-stream (build 19, a USB hiccup) and only the Build
        list's tag said so."""
        from sprigcast.core.scene import AUDIO_DEVICE_KINDS

        working = getattr(self, "_sounds_working", set())
        gone = getattr(self, "_sounds_gone", {})
        now_working, now_gone = set(), {}
        for config in self.collection.sources:
            if config.kind not in AUDIO_DEVICE_KINDS or config.id not in statuses:
                continue
            status = str(statuses.get(config.id) or "")
            if status.startswith("capturing"):
                now_working.add(config.id)
            elif lost_device(status) and (config.id in working or config.id in gone):
                now_gone[config.id] = gone.get(config.id, time.monotonic())
        for sid in now_gone.keys() - gone.keys():
            name = self.collection.source(sid).name
            log.warning("sound %s: its device went away (%s); SprigCast takes it back as soon as it returns", sid,
                        statuses.get(sid))
            self._saved_note(tr("{name} is gone", name=name), kind="warn", ms=20000, detail=tr(
                "Its device went away (unplugged, or its USB connection dropped). SprigCast picks it up again as "
                "soon as this {machine} sees it.", machine=systems.MACHINE))
        for sid in gone.keys() & now_working:
            away = time.monotonic() - gone[sid]
            log.info("sound %s: its device is back after %.0f s", sid, away)
            self._saved_note(tr("{name} is back", name=self.collection.source(sid).name),
                             detail=tr("It was gone for {seconds} s.", seconds=f"{away:.0f}"), kind="info", ms=8000)
        self._sounds_working = (working | now_working) - now_gone.keys()
        self._sounds_gone = {sid: t for sid, t in now_gone.items() if sid not in now_working}

    def _start_size_of(self, source_id: str, size):
        """The size a new source is placed by. A picture is placed by its file's own size, read from the file:
        until one is picked the engine reports the 64 px missing-picture pattern, and fitting that into the
        start box scaled a 4K picture picked later 11x too big (Ubuntu sim, Dew row 186: X 20000, W 4000)."""
        config = next((c for c in self.collection.sources if c.id == source_id), None)
        if config is None or config.kind != "image":
            return size
        from sprigcast.sources.image import image_size, resolve

        path = str(config.settings.get("path", "") or "").strip()
        return image_size(resolve(path)) if path else None  # no picture yet (or unreadable): wait for one

    def _place_new_sources(self, sizes: dict) -> None:
        """New sources whose size just became known: fitted into START_SHARE of the canvas in its own shape (or of
        the part of the canvas a small sprig covers), or filling it when drawn in its shape, centred. Text keeps
        its own size."""
        for source_id, scene_ids in list(self._start_sizes.items()):
            size = self._start_size_of(source_id, sizes.get(source_id))
            if not size or not size[0] or not size[1]:
                continue
            waiting = getattr(self, "_sharp_wait", {}).get(source_id)
            if waiting is not None and tuple(size) == waiting[0] and time.monotonic() < waiting[1]:
                continue  # asked for a bigger size: still the old picture
            del self._start_sizes[source_id]
            for scene_id in scene_ids:
                self._place_new_source(source_id, scene_id, size)

    def _place_new_source(self, source_id: str, scene_id: str, size) -> None:
        """One layout's placement of a new source, now its size is known (see _place_new_sources)."""
        scene = next((s for s in self.collection.scenes if s.id == scene_id), None)
        item = next((i for i in scene.items if i.source == source_id), None) if scene is not None else None
        if item is None:
            return
        k, vx, vy, left, top, width, height = self.collection.view_region(scene)
        w, h = item.cropped_size(size)
        if not w or not h:
            return
        config = self.collection.source(source_id)
        cls = source_class(config.kind) if config is not None else None
        if getattr(cls, "own_sprig", None) and getattr(cls, "own_sprig_corner", None):
            # a plugin card placed as a leaf: readable in a free corner, as the Control API places it (Maple,
            # build 15: Goal Tracker's 560x190 card came in 1267x430 over the middle)
            self.collection.starting_place(item, config.kind, scene)
        else:
            how = self._start_place(config, w, h, width, height)
            self.collection.fit_start(item, scene, (w, h), None if how == "own" else
                                      1.0 if how in ("fill", "fit") else self.START_SHARE)
            if how == "fit" and config.kind == "camera" and self._read_camera_sharp(config, scene, (w, h)):
                self._start_sizes.setdefault(source_id, []).append(scene_id)  # placed again at its new size
        self._changed()
        if self._item() is item:
            self._refresh_properties()

    SHARP_WAIT_S = 4.0  # a camera asked for a bigger size: how long its placement waits for the new picture

    def _read_camera_sharp(self, config, scene, drawn: tuple[int, int]) -> bool:
        """A new camera fitted to the canvas but read smaller than the canvas sends is asked for the size that covers
        it (user 2026-12-25: resizing must not blur or lose quality; sources/camera.sharp_read_size). True when it was:
        it's fitted again once its picture comes at the new size (the device may answer with another mode), or after
        SHARP_WAIT_S at whatever it gives."""
        from sprigcast.sources.camera import sharp_read_size

        asked = getattr(self, "_sharp_wait", {}).get(config.id)
        if asked is not None:  # asked once already: another layout of it waits for the new picture too
            return tuple(int(v) for v in drawn) == asked[0] and time.monotonic() < asked[1]
        canvas = self.collection.canvas(scene.canvas)
        want = sharp_read_size(config, canvas) if canvas is not None else None
        if want is None:
            return False
        was = (int(config.settings.get("width", 1280) or 1280), int(config.settings.get("height", 720) or 720))
        config.settings = {**config.settings, "width": want[0], "height": want[1]}
        self.__dict__.setdefault("_sharp_wait", {})[config.id] = (tuple(int(v) for v in drawn),
                                                                    time.monotonic() + self.SHARP_WAIT_S)
        log.info("camera %s: asked for %dx%d (was %dx%d) so it isn't blown up on the %dx%d canvas", config.id,
                 *want, *was, *canvas.output_size())
        return True

    def _start_place(self, config, w: float, h: float, width: float, height: float) -> str:
        """How a new leaf starts (user 2026-12-22, after OBS: "show the size it supposed to or what you set it, do not
        let it auto set to size anymore"): "own", its real size (a web page's Width and Height), centred and shrunk
        only to fit the canvas; "fill" only for slide shows and plugins drawn for the canvas; "fit" for live video
        (cameras, captures, screens: as big as fits, user 2026-12-25)."""
        how = start_how(config.kind, config.settings) if config is not None else None
        if how == "fit":
            from sprigcast.app.preview import keep_original_size_setting

            if keep_original_size_setting():
                return "own"  # Settings › Building › Keep Original Size (user 2026-12-25)
        if how is not None:
            return how
        if self._overlay_kind(config) and abs(w / h - width / height) < 0.02:
            return "fill"  # a plugin drawn for the canvas: that is its size
        return "own"  # (user 2026-12-22) its real size, never a made-up 2/3 of the canvas

    def _overlay_kind(self, config) -> bool:
        """A web page or a plugin: an overlay drawn for the canvas it's on, which starts filling it."""
        if config is None:
            return False
        if config.kind in self.CANVAS_SIZED_KINDS:
            return True
        from sprigcast.app.settings_dialog import _store_plugin
        from sprigcast.core.source import source_class

        try:
            return _store_plugin(source_class(config.kind))
        except Exception:  # noqa: BLE001 (an unknown kind: an ordinary leaf)
            return False

    def _open_new_thing_sprig(self, show: Scene, name: str) -> Scene:
        """A new sprig for one thing, on top in this bloom, selected to take it (it reads as the thing itself)."""
        part = Scene(id=self.collection.new_id("part"), name=self.collection.free_name(tr(name), "sprig"),
                     canvas=show.canvas, kind="part")
        self.collection.scenes.append(part)
        placement = SourceConfig(id=self.collection.new_id("part-src"), kind=PART_KIND, name=part.name,
                                 settings={"scene": part.id})
        self.collection.sources.append(placement)
        show.items.append(SceneItem(source=placement.id))
        self.last_bloom_id = show.id
        self.selected_scene_id = part.id
        self._refresh_scenes()
        self._show_part_editor()
        return part

    def _open_bloom_sprig(self, show: Scene) -> Scene:
        """The sprig this bloom shows (made, named after it, if it has none yet), selected for editing."""
        part = self.collection.leaf_sprig(show)
        if part is None:
            part = Scene(id=self.collection.new_id("part"), name=self.collection.free_name(show.name, "sprig"),
                         canvas=show.canvas, kind="part")
            self.collection.scenes.append(part)
            placement = SourceConfig(id=self.collection.new_id("part-src"), kind=PART_KIND, name=part.name,
                                     settings={"scene": part.id})
            self.collection.sources.append(placement)
            # under the plugin sprigs already there (last is on top), so a new camera doesn't cover their cards
            show.items.insert(0, SceneItem(source=placement.id))
        shape = self.collection.shape_for(part, show.canvas)
        self.last_bloom_id = show.id
        self.selected_scene_id = shape.id
        self._refresh_scenes()
        self._show_part_editor()
        return shape

    def _existing_of_kind(self, kind: str) -> list:
        """+ Add's list for a kind: the leaves (or sounds) of that kind already in the garden, A to Z."""
        here = {i.source for i in scene.items} if (scene := self._scene()) is not None else set()
        placed = {i.source for s in self.collection.scenes for i in s.items}
        if kind in self.AUDIO_KINDS:
            found = [c for c in self.collection.sources if c.kind == kind and c.settings.get("capture_of") is None]
        elif kind in ("media:sound", "media:video"):  # placed files of that kind
            sound = kind == "media:sound"
            found = [c for c in self.collection.sources if c.kind == "media" and c.id in placed and c.id not in here
                     and (c.settings.get("only") == "sound" if not c.settings.get("path")
                          else is_sound_file(str(c.settings["path"]))) == sound]
        elif kind in ("camera:camera", "camera:card"):  # Camera and Capture Card each list their own
            card = kind == "camera:card"
            found = [c for c in self.collection.sources if c.kind == "camera" and c.id in placed and c.id not in here
                     and (c.settings.get("only") == "card" if not c.settings.get("name")
                          else is_capture_card(str(c.settings["name"]))) == card]
        elif kind in ("browser", "browser:phone", "browser:phone_screen"):  # Phone leaves are their own kinds
            from sprigcast.app.phone_camera import phone_kind

            want = {"browser": None, "browser:phone": "camera", "browser:phone_screen": "screen"}[kind]
            found = [c for c in self.collection.sources if c.kind == "browser" and c.id in placed
                     and c.id not in here
                     and (phone_kind(c.settings) if c.settings.get("phone") else None) == want]
        else:
            found = [c for c in self.collection.sources if c.kind == kind and c.id in placed and c.id not in here]
        if kind not in self.AUDIO_KINDS and kind != "media:sound":  # sounds play on every canvas
            found = [c for c in found if self._shows_on_canvas(c)]
        return sorted(found, key=lambda c: c.name.lower())

    def _shows_on_canvas(self, config: SourceConfig, canvas_id: str | None = None) -> bool:
        """(user 2026-12-06) on Horizontal only horizontal versions of leaves and plugins, on Vertical only
        vertical ones: by where it's placed (a plugin's tall twin sits only in vertical layouts), so a leaf used
        on both shapes (a camera, Alerts) is listed on both, and one placed nowhere is never hidden."""
        if canvas_id is None:
            scene = self._scene()
            canvas_id = scene.canvas if scene is not None else self.build_canvas
        shows = self.collection.canvases_showing(config)
        return not shows or canvas_id in shows

    def _fill_add_kind_menu(self, sub: QMenu, kind: str, label: str) -> None:
        """One kind in + Add: New…, then what you already have of it (a leaf goes in as a mirror: the same
        leaf again, nothing new running; a sound opens its controls in Sound)."""
        sub.addAction(row_icon("add"), tr("New…")).triggered.connect(
            lambda _=False: self._add_new(kind, label))
        found = self._existing_of_kind(kind)
        if not found:
            return
        sub.addSeparator()
        sound = kind in self.AUDIO_KINDS
        for config in found:
            act = sub.addAction(literal(config.name))
            if sound:
                act.triggered.connect(lambda _=False, sid=config.id: QTimer.singleShot(0, lambda: self._show_sound(sid)))
            else:
                act.triggered.connect(lambda _=False, sid=config.id: self._add_mirror(sid))

    def _show_sound(self, source_id: str) -> None:
        if self.mode == "build":
            self._open_build_sound(source_id)

    def _add_new(self, kind: str, label: str) -> None:
        """+ Add → a kind → New…: the leaf goes in, then its picker opens (after the menu has closed), so you
        choose the screen, window, camera or file right away. Cancel takes the leaf out again."""
        before = {c.id for c in self.collection.sources}
        self._add_blank(kind, label)
        new = [c for c in self.collection.sources if c.id not in before and c.kind not in self.AUDIO_KINDS]
        if not new or not new[0].settings.get("blank"):
            return
        if new[0].settings.get("wayland"):
            # Wayland: the system asks which screen or window as the leaf shows. Opening its picker here asked
            # "Share another screen?" by itself, and No took the new leaf out (Ubuntu test PC, build 47).
            return
        source_id = new[0].id

        def pick() -> None:
            item = self._item()
            if item is None or item.source != source_id:
                return
            if not self._edit_source_settings():  # Cancel leaves nothing behind (PC test of #796)
                item = self._item()
                if item is not None and item.source == source_id:
                    self._remove_item()
                    self.statusBar().clearMessage()

        QTimer.singleShot(0, pick)

    def _add_blank(self, kind: str, label: str) -> None:
        """+ Add: the leaf goes in at once, named after the entry; double-click it to pick its screen, window,
        camera, device or file (user, 2026-11-20). Sounds go in Sound, ready to use with Windows' default."""
        if kind == "browser" and label == "Web Pages":
            label = "Web Page"  # (Lichen b4) one leaf is one page: the entry's group name is plural, the leaf isn't
        label = tr(label)  # the new leaf's name in the language picked (build 30: "Display Capture" in French)
        if kind == "audio_input" or kind == "audio_output":
            has_default = any(c.kind == kind and str(c.settings.get("device", "default")) == "default"
                              and not self.collection.device_off(c) for c in self.collection.sources)
            self._add_audio(kind, None if has_default else "default")  # Windows' default first, then pick one
            return
        if kind == "chat":
            self._add_chat()
            return
        if kind == "app_audio":
            config = SourceConfig(id=self.collection.new_id("sound-custom"), kind="app_audio", name=label,
                                  settings={"preset": "custom", "apps": [], "volume_db": 0.0, "muted": False,
                                            "blank": True})
            self.collection.sources.append(config)
            self._changed()
            self._refresh_audio()
            self._refresh_scenes()
            self.statusBar().showMessage(tr("{label} is in Sound. Pick its apps there.", label=label), 6000)
            if self.mode == "build":
                self._open_build_sound(config.id)
            return
        scene = self._scene()
        if scene is None:
            msgbox.information(self, tr("SprigCast"), tr("Select a scene first."))
            return
        settings: dict = {"blank": True}
        if kind in ("media:video", "media:sound"):  # a leaf like the rest: plays while its bloom is on air
            settings.update(path="", volume_db=0.0, muted=False, loop=False, only=kind.split(":")[1])
            kind = "media"
        elif kind in ("browser:phone", "browser:phone_screen"):  # SprigCast's own page showing the phone
            from sprigcast.app import phone_camera

            canvas = self.collection.canvas(scene.canvas)
            screen = kind == "browser:phone_screen"
            settings.update(phone_camera.new_settings(vertical=canvas.height > canvas.width, screen=screen))
            if screen:
                label = tr("Phone Screen")
            kind = "browser"
        elif kind == "display_capture":
            settings.update(monitor=1, cursor=True)
        elif kind == "game_capture":
            settings.update(mode="any", cursor=False)
        elif kind == "window_capture":
            settings.update(title="", process="", cursor=True)
        elif kind.startswith("camera"):  # Camera or Capture Card: its pop-up lists that kind first
            settings.update(name="", path="")
            if ":" in kind:
                settings["only"] = kind.split(":")[1]
            kind = "camera"
        elif kind == "image":
            settings.update(path="")
        elif kind == "color":
            canvas = self.collection.canvas(scene.canvas)
            settings.update(color=theme.ACCENT + "ff", width=canvas.width, height=canvas.height)
        else:  # text, browser: their own starting settings
            cls = source_class(kind)
            settings.update(dict(getattr(cls, "defaults", {}) or {}))
        if kind in ("display_capture", "window_capture"):
            from sprigcast.sources import wayland_screen

            if wayland_screen.session():  # the system asks which one as soon as the leaf shows
                settings["wayland"] = True
        if kind == "android_screen":  # the entry says (USB); the leaf is just Phone Screen (user 2026-12-09)
            label = tr("Phone Screen")
        config = SourceConfig(id=self.collection.new_source_id(kind), kind=kind, name=label, settings=settings)
        self._add_item(config)
        if kind == "game_capture":
            from sprigcast.core.capture_sound import APP, set_capture_sound

            set_capture_sound(self.collection, config, APP)  # like OBS's Capture audio: the game's own sound
            self._changed()
            self._refresh_audio()
        self.statusBar().showMessage(tr("{label} added. Double-click it in the list to choose what it shows.", label=label), 6000)

    def _name_after_pick(self, config, label: str) -> None:
        """A leaf added from + Add keeps its entry's name until you first pick what it shows: then it's named
        after that (the screen, window, camera or file), unless you renamed it meanwhile."""
        settings = dict(config.settings)
        settings.pop("blank", None)
        config.settings = settings
        if config.name != label:
            return
        kind = config.kind
        if kind == "display_capture":
            config.name = f"Monitor {settings.get('monitor', 1)}"
        elif kind in ("window_capture", "game_capture") and (settings.get("title") or settings.get("process")):
            config.name = window_name(str(settings.get("title", "")), str(settings.get("process", "")))
        elif kind == "camera" and settings.get("name"):
            # (Dew, 0.7 build 5 PC) a Capture Card whose device name is all brand and model ("Elgato HD60 X")
            # was named Camera, and so was its sound: it keeps the name of what it is
            from sprigcast.sources.camera import is_capture_card

            card = settings.get("only") == "card" or is_capture_card(str(settings["name"]))
            config.name = short_name(str(settings["name"]), "Capture Card" if card else "Camera")
        elif kind in ("image", "media") and settings.get("path"):
            config.name = short_name(Path(str(settings["path"])).stem.replace("_", " "), label)
        elif kind == "browser" and not settings.get("phone"):  # a Phone Camera keeps its name
            from sprigcast.sources.browser import page_name

            config.name = page_name(settings) or label



    def _add_chat(self) -> None:
        """Your mixed chat drawn on the canvas (sources/chat.py). Sized to fit the canvas's shape."""
        scene = self._scene()
        if scene is None:
            msgbox.information(self, tr("SprigCast"), tr("Select a scene first."))
            return
        from sprigcast.sources.chat import DEFAULTS

        canvas = self.collection.canvas(scene.canvas)
        settings = dict(DEFAULTS)
        if canvas.height > canvas.width:  # vertical: a wide, short strip near the bottom, bigger words for phones
            settings.update(width=round(canvas.width * 0.8), height=round(canvas.height * 0.3),
                            size=round(canvas.width / 27))
        else:
            settings.update(width=round(canvas.width * 0.25), height=round(canvas.height * 0.6),
                            size=round(canvas.height / 40))
        config = SourceConfig(id=self.collection.new_id("chat"), kind="chat", name="Chat", settings=settings)
        self._add_item(config)
        scene = self._scene() or scene  # a bloom sends it into its sprig: the chat is there, not on the bloom
        item = next((i for i in scene.items if i.source == config.id), None)
        if item is None:
            return
        for layout in [scene] + [s for s in self.collection.shapes(scene) if s.id != scene.id]:
            placed = next((i for i in layout.items if i.source == config.id), None)
            if placed is None:
                continue
            canvas = self.collection.canvas(layout.canvas)  # each canvas's own corner for it
            tall = canvas.height > canvas.width
            placed.x = round(canvas.width * (0.1 if tall else 0.72))
            placed.y = round(canvas.height * (0.55 if tall else 0.3))
        self._changed()
        self._refresh_properties()
        if not self.chat_panel.reading():
            self.statusBar().showMessage(tr("Add your channels in the Chat panel (⋯ › Channels) to fill it."), 8000)

    def _interact(self, source_id: str, parent: QWidget | None = None):
        """Open a browser source's page on screen so you can click and type in it. From the page's settings card
        it belongs to that card, so the card being open doesn't block it."""
        source = next((s for s in self.collection.sources if s.id == source_id), None)
        if source is None or self.browser_host is None:
            return None
        window = self.browser_host.interact(source_id, source.settings, source.name, parent or self)
        if window is not None and parent is not None and parent is not self and hasattr(parent, "finished"):
            # Opened from the page's settings card: it stays open after the card goes, until it's closed itself
            # (user 2027-01-01: a keyboard game closed with the card when they clicked outside it)
            parent.finished.connect(lambda *_: self._keep_interact(window))
        return window

    def _keep_interact(self, window) -> None:
        """An Interact window whose settings card has gone: moved under SprigCast's window, still open."""
        try:
            if not window.isVisible():
                return
            where = window.geometry()
            log.info("interact: %s kept open after its settings card closed", getattr(window, "source_id", "?"))
            window.setParent(self, window.windowFlags() | Qt.WindowType.Window)
            window.setGeometry(where)
            window.show()
            window.raise_()
            window.activateWindow()
        except RuntimeError:  # already gone
            pass


    def _guest_for_pngtuber(self, guest_id: str | None = None):
        from sprigcast.app.pngtuber_dialog import tuber_module

        guests = tuber_module().guest_voices(self.collection)
        return next((c for c in guests if guest_id is None or c.id == guest_id), None)

    def guest_pngtuber(self, guest_id: str | None = None) -> str | None:
        """The name of the PNGtuber already following this guest's voice (the guest link's guest), or None."""
        from sprigcast.app.pngtuber_dialog import tuber_module

        pngtuber = tuber_module()
        guest = self._guest_for_pngtuber(guest_id)
        if guest is None:
            return None
        want = (pngtuber.GUEST, pngtuber.SOUND + guest.id)
        return next((c.name for c in self.collection.sources
                     if c.kind == pngtuber.KIND and (c.settings or {}).get("listen_to") in want), None)

    def add_guest_pngtuber(self, idle=None, talk=None, guest_id: str | None = None) -> str:
        """(user 2026-12-16 "guest link first") Guest Link's "Add a PNGtuber": a PNGtuber that follows only the
        guest's voice (their web page's own sound), in a sprig of its own in Plugins, on the bloom open in Build, in
        the next free corner (beside yours). It follows whoever is on the guest link, so it's still theirs on the
        next link (guest_id: only that page's voice). No pictures: the built-in Sloth until they pick their own on its
        settings card. Returns the new leaf's source id; GuestError when no guest link guest is in."""
        from sprigcast.app.guest import GuestError
        from sprigcast.app.pngtuber_dialog import tuber_module

        pngtuber = tuber_module()
        guest = self._guest_for_pngtuber(guest_id)
        if guest is None:
            raise GuestError(tr("There's no guest yet. Add your guest link to a bloom first."))
        cls = source_class(pngtuber.KIND)
        settings = {**cls.defaults, "listen_to": pngtuber.GUEST if guest_id is None else pngtuber.SOUND + guest.id,
                    "idle_picture": str(idle) if idle else "", "talk_picture": str(talk) if talk else ""}
        config = SourceConfig(id=self.collection.new_source_id(pngtuber.KIND), kind=pngtuber.KIND,
                              name=self._free_name(f"{guest.name} PNGtuber", "leaf"), settings=settings)
        self.collection.sources.append(config)
        part = self.collection.own_sprig(self._plugin_bloom(self._scene()), config.id, tuple(cls.own_sprig),
                                         config.name, getattr(cls, "own_sprig_corner", None))
        part.folder = self.collection.plugins_folder().id
        log.info("guest link: PNGtuber added for the guest")
        self._changed()
        self._refresh_all()
        return config.id

    def _pngtuber_dialog(self, title: str, settings: dict, source_id: str | None, primary: str = "Save"):
        """The PNGtuber's own card: a live meter of the sound it follows, and Try buttons for the one on screen."""
        from sprigcast.app.pngtuber_dialog import PngtuberDialog, tuber_module

        pngtuber = tuber_module()

        holder: list = []

        def level() -> float | None:
            if not holder:
                return None
            sid = pngtuber.sound_for(holder[0].listen.currentData() or "auto", self.collection)
            at, levels = getattr(self, "_last_levels", (0.0, {}))
            if sid is None or sid not in levels or time.monotonic() - at > 1.0:
                return None
            return float(levels[sid][0])

        def react(name: str) -> None:
            instance = self.engine._sources.get(source_id) if source_id else None
            if instance is not None and hasattr(instance, "react"):
                instance.react(name)

        def ask_name(title: str, label: str, suggested: str) -> str | None:
            text, ok = popups.ask_text(self, tr(title), tr(label), suggested, primary="Save")
            return text.strip() or None if ok else None

        made: list[str] = []

        def add_guest() -> tuple[bool, str]:
            """The card's "A Guest on Your Guest Link?" tile: the guest's own PNGtuber, its card opens after this one."""
            from sprigcast.app.guest import GuestError

            try:
                made.append(self.add_guest_pngtuber())
            except GuestError as exc:
                return False, str(exc)
            return True, tr("Added beside yours. Its card opens when you close this one, to pick their pictures.")

        def open_guest(*_) -> None:
            config = next((c for c in self.collection.sources if made and c.id == made[-1]), None)
            if config is not None:
                QTimer.singleShot(0, self, lambda: self._edit_source_settings(config))

        has_guest = self.guest_pngtuber() is not None
        dialog = PngtuberDialog(title, settings, self, listen_choices=pngtuber._listen_choices(self.collection),
                                level=level, react=react if source_id else None, primary=primary,
                                ask_name=ask_name, add_guest=None if has_guest else add_guest,
                                set_discord=self.set_discord_widget, collection=self.collection,
                                grab=self._form_grab(pngtuber.PngtuberSource, "pngtuber"))
        dialog.finished.connect(open_guest)
        holder.append(dialog)
        return dialog

    def _add_from_class(self, kind: str, name: str, sprig: bool = False) -> None:
        """Add a source whose settings form is described by its class's `defaults` (text and plugins).
        sprig: a plugin from + beside Sprigs, made as a sprig of its own in the Plugins folder (_new_plugin_sprig)."""
        if sprig:
            self._exit_in_place()
        elif self._scene() is None:
            msgbox.information(self, tr("SprigCast"), tr("Select a scene first."))
            return
        cls = source_class(kind)
        defaults = dict(getattr(cls, "defaults", {}) or {})
        starts = getattr(cls, "starts_with", None)  # (Petal 12-27) a new one comes filled in from this garden
        if callable(starts):
            defaults.update(starts(self.collection))
        fills = getattr(cls, "fills_canvas", False)  # like a slide show: starts the size of the canvas, at 0, 0
        canvas = self.collection.canvas(self.build_canvas if sprig else self._scene().canvas)
        # (user 2026-12-16) a new web page starts at the canvas's size, not 800 x 600; its Resolution stays theirs
        if (fills or kind == "browser") and {"width", "height"} <= set(defaults):
            defaults.update(width=canvas.width, height=canvas.height)
        elif kind == "browser" and not sprig:  # (user 2026-12-16) a new page is laid out for the canvas it fills
            _k, _vx, _vy, _left, _top, region_w, region_h = self.collection.view_region(self._scene())
            defaults.update(width=round(region_w), height=round(region_h))
        form_grab = self._form_grab(cls, kind)  # its live Preview card
        if kind == "browser":
            from sprigcast.app.web_page_dialog import WebPageDialog

            dialog = WebPageDialog("New Web Page", defaults, self, primary="Add", canvas=(canvas.width, canvas.height))
        elif kind == "text":
            from sprigcast.app.text_leaf_dialog import TextLeafDialog

            dialog = TextLeafDialog(f"New {name}", defaults, self, primary="Save")
        elif kind == "pngtuber":
            dialog = self._pngtuber_dialog(f"New {name}", defaults, None, primary="Add")
        else:
            more = {"grab": form_grab} if form_grab is not None else {}  # only a leaf with a Preview card has one
            dialog = SettingsDialog(f"New {name}", defaults, defaults, self, cls=cls, collection=self.collection,
                                    **more)
        try:
            if not modal(dialog):
                return
        finally:
            if form_grab is not None:
                form_grab.stop()
        settings = dialog.values()
        if kind == "browser" and str(settings.get("file", "") or "").strip() and \
                (settings.get("width"), settings.get("height")) == (defaults.get("width"), defaults.get("height")):
            from sprigcast.core.page_size import declared_size

            # (user 2026-12-16) a page from a file (an alert) comes in at the size it's built for, shape kept,
            # unless a size was typed; one that states no size is laid out for the canvas
            built = declared_size(str(settings["file"]).strip())
            if built:
                settings = {**settings, "width": built[0], "height": built[1]}
        name = name if kind in ("text", "browser") else plugin_leaf_name(kind, name)
        if kind == "browser" and getattr(dialog, "suggested_name", ""):  # a smart link's name (app/page_kinds.py)
            name = dialog.suggested_name
        config = SourceConfig(id=self.collection.new_source_id(kind), kind=kind, name=_name_from(settings, name, kind),
                              settings=settings)
        if sprig and self._new_plugin_sprig(cls, config):
            return
        scene = self._scene()
        place_new = getattr(cls, "place_new", None)  # a plugin that sets itself up (the clip player and its frame)
        if callable(place_new):
            self._place_itself(cls, config, scene)
            return
        size = getattr(cls, "own_sprig", None)  # overlays like Snap: a sprig of their own, filling the canvas
        if size:  # a sprig of its own, placed like a sprig: on the bloom, filed in the Plugins folder
            self.collection.sources.append(config)
            part = self.collection.own_sprig(self._plugin_bloom(scene), config.id, tuple(size), config.name,
                                             getattr(cls, "own_sprig_corner", None),
                                             getattr(cls, "own_sprig_height", None),
                                             getattr(cls, "own_sprig_band", None))
            part.folder = self.collection.plugins_folder().id
            self._changed()
            self._refresh_all()
            return
        self._add_item(config)
        scene = self._scene() or scene  # a bloom sends it into its sprig: place it there
        item = next((i for i in scene.items if i.source == config.id), None)
        if item is None:
            return
        canvas = self.collection.canvas(scene.canvas)
        # In a sprig shown small in its bloom, start it the size it would be on the canvas, in the part of the
        # canvas the sprig covers (else it comes out tiny where it shows).
        k, vx, vy, left, top_, width, height = self.collection.view_region(scene)
        if fills:
            w, h = int(settings.get("width") or canvas.width), int(settings.get("height") or canvas.height)
            fit = min(width / max(1, w), height / max(1, h))
            item.scale = fit / k
            item.scale_y = None
            item.x = (left + (width - w * fit) / 2 - vx) / k
            item.y = (top_ + (height - h * fit) / 2 - vy) / k
            self._changed()
            self._refresh_properties()
            return
        # Start each new one a little lower so several don't pile up in the corner.
        stacked = sum(1 for i in scene.items if i is not item and self.collection.source(i.source).kind == kind)
        short = min(canvas.width, canvas.height)
        if getattr(cls, "sharp", False):  # text: the same share of the canvas at 720p, 1080p or 4K (and crisp)
            item.scale, item.scale_y = short / 1080 / k, None
        whole = (k, vx, vy) == (1.0, 0.0, 0.0)
        top = canvas.height * (PORTRAIT_TOP if canvas.height > canvas.width else 0.05) if whole \
            else top_ + height * 0.05  # below TikTok's tabs
        x = round(canvas.width * 0.05) if whole else left + width * 0.05
        y = top + (stacked * 100 * short / 1080) % max(1, (canvas.height if whole else height) // 2)
        item.x, item.y = round((x - vx) / k, 2), round((y - vy) / k, 2)
        self._changed()
        self._refresh_properties()

    def _place_itself(self, cls, config: SourceConfig, scene) -> None:
        """A plugin that sets itself up (the clip player and its frame) in the bloom you're on."""
        self.collection.sources.append(config)
        before = {s.id for s in self.collection.scenes}
        cls.place_new(self.collection, scene, config)
        made = [s for s in self.collection.scenes if s.id not in before and s.kind == "part"]
        folder = self._plugins_folder()
        for part in made:  # (Lichen, Linux build 17: added from Tools > Plugins, it wasn't under Plugins in Add a
            part.folder = folder.id  # Sprig, so a search there didn't find it) filed as the Sprigs side files it
        log.info("plugin sprig: %s put its own sprig in %s, filed in Plugins (%d made)", config.kind,
                 repr(scene.name) if scene is not None else "no bloom", len(made))
        self._changed()
        self._refresh_all()

    def _new_plugin_sprig(self, cls, config: SourceConfig) -> bool:
        """A plugin added from the Sprigs side: its own sprig in the Plugins folder, placed in no bloom, opened
        in Build. One drawn as an overlay or a card (own_sprig) gets a fitted layout on every canvas. Others (a
        slide show) start an empty sprig on the canvas you're editing and are placed in it as leaves are: returns
        False then, with that sprig selected, and _add_from_class carries on."""
        folder = self._plugins_folder()
        size = getattr(cls, "own_sprig", None)
        place_new = getattr(cls, "place_new", None)
        if callable(place_new):
            # (Lichen, Linux build 16) a plugin that makes its own sprig (Random Clip Player and its frame): let it,
            # on a stand-in, so it isn't put inside an empty sprig of ours. It was: the sprig held only the clip
            # player's sprig, so it had no gear, Properties opened it as a group and its settings couldn't be found
            self.collection.sources.append(config)
            stand_in = Scene(id=self.collection.new_id("part"), name="", canvas=self.sprig_canvas, kind="part")
            before = {s.id for s in self.collection.scenes}
            place_new(self.collection, stand_in, config)
            made = [s for s in self.collection.scenes if s.id not in before and s.kind == "part"]
            placed = {i.source for i in stand_in.items}
            self.collection.sources = [c for c in self.collection.sources if c.id not in placed]  # (no bloom yet)
            if not made:
                log.warning("plugin sprig: %s made no sprig of its own", config.kind)
                return True
            made[0].folder = folder.id
            self.selected_scene_id = made[0].id
            log.info("plugin sprig: %s made its own sprig (%d things)", config.kind, len(made[0].items))
            self._changed()
            self._refresh_all()
            self._show_part_editor()
            self._say(tr("{name} is in Sprigs, in Plugins. Put it in a bloom with + Add.", name=repr(config.name)))
            return True
        if size:
            self.collection.sources.append(config)
            start = Scene(id="", name="", canvas=self.sprig_canvas)  # the canvas tab you're on (user 2026-12-09)
            part = self.collection.own_sprig(start, config.id, tuple(size), config.name,
                                             getattr(cls, "own_sprig_corner", None),
                                             getattr(cls, "own_sprig_height", None),
                                             getattr(cls, "own_sprig_band", None),
                                             canvases=[c.id for c in self.collection.canvases])
            part.folder = folder.id
            self.selected_scene_id = part.id
            self._changed()
            self._refresh_all()
            self._show_part_editor()
            self._say(tr("{name} is in Sprigs, in Plugins. Put it in a bloom with + Add.", name=repr(config.name)))
            return True
        part = Scene(id=self.collection.new_id("part"), name=self._tall_name(config.name, self.sprig_canvas),
                     canvas=self.sprig_canvas, kind="part", folder=folder.id)
        self.collection.scenes.append(part)
        self.selected_scene_id = part.id
        self._refresh_scenes()
        self._show_part_editor()
        return False

    def _fill_more_menu(self) -> None:
        """List source kinds from plugins (any registered class with a `label` that has no button of its own).

        The + menu (and its Plugins menu) is only built the first time it opens, and fills itself then: until
        that, a plugin installed or updated has no menu to refresh (PC test 2026-11-16: "no attribute
        'more_menu'" on every install)."""
        menu = getattr(self, "more_menu", None)
        if menu is None:
            return
        try:
            menu.actions()
        except RuntimeError:  # the + menu was rebuilt: the new Plugins menu fills itself when it opens
            return
        self._fill_plugin_entries(menu, lambda k, n: self._add_from_class(k, n, sprig=True))

    def _plugin_entries(self) -> tuple[list, dict]:
        """(label, kind) for each plugin + can add, A to Z, and which ones need a sign-in first."""
        entries = sorted(
            (tt(tr(getattr(source_class(kind), "label", None) or "")), kind)  # (user 2026-12-05) Title Case names
            for kind in known_kinds()
            # A kind with its own + Add entry (Phone Screen) isn't listed again here (Dew's row 103).
            if kind not in BUILT_IN_KINDS and kind not in BLANK_KINDS.values()
            and getattr(source_class(kind), "label", None)
            and not getattr(source_class(kind), "menu_hidden", False)  # a part another plugin adds (Clip frame)
            and kind != "example_countdown"  # (user 2026-12-05 "remove the example countdown") a leaf made from it stays
        )
        # (user 2026-12-06) a plugin for a platform you're not signed in to is grayed out and asks for the sign-in;
        # checked each time the menu opens (QSettings only), never on a timer
        return entries, {kind: kind_needs_sign_in(kind) for _label, kind in entries}

    def _fill_plugin_entries(self, menu: QMenu, pick) -> None:
        """A menu of plugins; pick(kind, label) runs once the menu has closed. Filled again only when the list
        changed (store plugins can arrive while SprigCast runs)."""
        entries, needs = self._plugin_entries()
        if menu.actions() and getattr(menu, "_entries", None) == (entries, needs):
            return  # rebuilding a menu as it opens swaps the entries under the pointer: the first click was lost
        menu._entries = (entries, needs)
        menu.clear()
        from sprigcast.app.menu_look import DIM, NOTE, PILL
        from sprigcast.plugin_store import kind_works_with as plugin_works_with

        menu.setToolTipsVisible(True)
        from sprigcast.app.build_stage import kind_tile

        for label, kind in entries:
            tile = kind_tile(kind)  # (user 12-26) each plugin's own pack drawing, as a plain line icon
            action = menu.addAction(row_icon(tile[0] if tile is not None and tile[0] is not None else "plug"),
                                    label.replace("&", "&&"))  # "Break & End Guard": & is no shortcut
            if needs[kind]:
                action.setEnabled(False)  # grayed out; a click still goes to Settings → Stream to sign in
                action.setProperty(DIM, True)
                action.setData(lambda: self._open_settings("Stream"))
                action.setProperty(NOTE, tr("Sign In"))
                action.setProperty(PILL, True)
                action.setToolTip(tr(needs[kind]))
                continue
            works = plugin_works_with(kind)
            if works:  # what it works with or needs (user 2026-12-04)
                action.setToolTip(tr(works) if works.strip().lower().startswith("works ")
                                  else tr("Works with: {what}", what=tr(works)))
            # After the menu has closed: a window opened from inside a closing menu could swallow the click.
            action.triggered.connect(lambda _=False, k=kind, n=label: QTimer.singleShot(0, lambda: pick(k, n)))
        if not entries:
            empty = menu.addAction(tt("No plugin sources installed"))
            empty.setEnabled(False)
        menu.addSeparator()
        menu.addAction(tt("Plugin store…")).triggered.connect(lambda: self.open_plugin_store())
        folder = menu.addAction(tt("Open plugins folder…"))
        folder.setEnabled(self.plugins_dir is not None)
        folder.triggered.connect(self._open_plugins_folder)

    def _open_plugins_folder(self) -> None:
        if self.plugins_dir is None:
            return
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        open_folder(self.plugins_dir)


    def _add_media(self, sound: bool = False, video: bool = False, path: str = "") -> None:
        """A video goes into the selected bloom like a picture; a sound file goes into Sound (every bloom).
        + Add lists them apart (user, 2026-11-20): Video file picks videos (played with their sound), Sound file
        picks sound files. With neither, either kind of file (older callers)."""
        only = "sound" if sound else "video" if video else None
        title = {"sound": "Choose a sound file", "video": "Choose a video"}.get(only, "Choose a video or sound file")
        from sprigcast.app.open_folder import pick_start

        # (Dew, build 18) the user's Music or Videos folder, not SprigCast's own program folder
        if not path:  # (dropped on Add a Sound: already picked)
            path, _ = QFileDialog.getOpenFileName(self, tr(title), pick_start("", "sound" if only == "sound" else "video"),
                                                  media_file_filter(only))
        if not path:
            return
        stem = Path(path).stem
        settings = {"path": path, "volume_db": 0.0, "muted": False, "loop": False}
        if is_sound_file(path):  # (Dew, build 18) a sound file is Music (or SFX by its name), not hidden under Other
            from sprigcast.audio.split import auto_group

            settings["group"] = "SFX" if auto_group(stem, "media") == "SFX" else "Music"
        fallback = {"sound": "Sound", "video": "Video"}.get(only, "Media")
        config = SourceConfig(id=self.collection.new_id("media"), kind="media",
                              name=ask_name(self, short_name(stem.replace("_", " "), fallback), stem),
                              settings=settings)
        if is_sound_file(path) and (only != "sound" or self._scene() is None):
            self.collection.sources.append(config)
            self._changed()
            self._say(tr("{name} is in Sound. Right-click it to play.", name=repr(config.name)))
        elif is_sound_file(path):
            # Sound's + Audio File (user 2026-12-16: "added an audio file but it does not play") plays while the
            # bloom in view is on air. (user 2026-12-19 "make sure when you add audio file it does not create a leaf
            # in the leaves area") it's in Sound only, with that bloom as its Plays In: the engine plays a sound
            # file with blooms picked while one of them is on air, placed or not.
            # The bloom Sound's "Plays in" names (the one you picked in Build; a sprig open in it: the bloom Back goes
            # to), not the bloom on air (Dew, build 22: "Plays in T Sound", and the file went to Test Bloom on air)
            shown = self._back_bloom()
            bloom_id = self.collection.bloom_key(shown.id) if shown is not None else None
            bloom = next((b for b in self.collection.scenes if b.id == bloom_id), None)
            config.settings.update(only="sound", plays="bloom", blooms=[bloom_id] if bloom_id else [])
            self.collection.sources.append(config)
            self._changed()
            self._say(tr("{name} plays while {bloom} is on air.", name=repr(config.name),
                         bloom=repr(bloom.name) if bloom is not None else tr("its bloom")))
        else:
            self._add_item(config)
        # The Sound strip and Build's list catch up on the next turns, so the click that added it answers at once:
        # doing both here held the window ~0.3 s on the PC (2026-11-20) with a garden of 89 blooms.
        self._refresh_audio_soon()
        QTimer.singleShot(1, self, self._refresh_scenes)

    def _with_track(self, source_id: str, info: dict | None) -> dict | None:
        """info with a playlist's track ("Song (2 of 5)") and its length, for Now Playing and the API."""
        from sprigcast import playlist

        config = next((c for c in self.collection.sources if c.id == source_id), None)
        if info is None or config is None or not playlist.is_playlist(config.settings):
            return info
        return {**info, "track": playlist.label(config.settings, str(config.settings.get("path", ""))),
                "tracks": len(playlist.tracks(config.settings))}

    def media_source(self, source_id: str):
        """The playing media source (from the engine), or None."""
        source = self.engine._sources.get(source_id)
        return source if getattr(source, "kind", "") == "media" else None

    def media_control(self, source_id: str, what: str, seconds: float | None = None) -> dict | None:
        """play, pause, toggle, restart, stop or seek a video or sound file, or "info" to only look. Returns where it is
        now (state, position, duration, plays, fade_s, fading_out: see MediaSource.info)."""
        source = self.media_source(source_id)
        if source is None:
            return None
        if what == "info":
            return self._with_track(source_id, source.info())
        if what in ("next", "previous"):  # a playlist's (sprigcast/playlist.py); a single file starts over
            if not self.playlists.step(source_id, 1 if what == "next" else -1):
                source.restart() if what == "previous" else None
            if getattr(self, "control", None) is not None:
                self.control.soon()
            return self._with_track(source_id, source.info())
        if what == "seek":
            source.seek(float(seconds or 0.0))
        else:
            {"play": source.play, "pause": source.pause, "toggle": source.toggle, "restart": source.restart,
             "stop": source.stop_playing}[what]()
        if getattr(self, "control", None) is not None:
            self.control.soon()
        return self._with_track(source_id, source.info())

    @property
    def api(self):
        """The SprigCast API, for plugins (the same one apps use)."""
        return self.control.native

    def _fill_plugin_menu(self, menu: QMenu, source_id: str) -> None:
        """Right-click entries plugins add for their own sources (Add a minute, Reset to 0, Stop replay...).
        Effects on one item (Pixelate, Black out, Freeze) are not listed: they're filters (user, 2026-11-20)."""
        config = self.collection.source(source_id)
        # (Thyme 2026-12-23) a plugin card in its own sprig: right-clicking the card is right-clicking the sprig,
        # so the plugin's entries (Snooze Next Ad, Add One) come from the leaves inside it
        inside = self._plugin_leaves(source_id, self._scene().canvas) if config is not None \
            and config.kind == PART_KIND else [config]
        for leaf in inside:
            self._add_plugin_entries(menu, leaf)

    def _add_plugin_entries(self, menu: QMenu, leaf) -> None:
        """A plugin's own entries under a heading with its name (user 2026-12-23 menus "categorized")."""
        entries: list[tuple[str, object]] = []
        plugin_hooks.fill_item_menu(self.api, leaf, lambda label, fn: entries.append((label, fn)))
        if not entries:
            return
        cls = source_class(leaf.kind) if leaf is not None else None
        if hasattr(menu, "heading"):
            menu.heading(tt(getattr(cls, "label", "") or leaf.name))
        else:
            menu.addSeparator()
        for label, fn in entries:
            menu.addAction(tt(label)).triggered.connect(lambda _=False, f=fn: self._plugin_menu_ran(f))

    def _plugin_menu_ran(self, fn) -> None:
        """A plugin's right-click entry; words it gives back ("Next ad pushed back 5 minutes...") go in the status
        bar, as a plugin hotkey's do."""
        said = fn()
        if isinstance(said, str) and said:
            self._say(said)

    def _plugin_leaves(self, source_id: str, canvas_id: str) -> list[SourceConfig]:
        """The leaves a right-clicked leaf stands for: itself, or the ones in a sprig (at any depth) as that canvas
        lays it out."""
        configs = {c.id: c for c in self.collection.sources}
        config = configs.get(source_id)
        if config is None or config.kind != PART_KIND:
            return [config] if config is not None else []
        part = next((s for s in self.collection.scenes if s.id == config.settings.get("scene", "")), None)
        return self._leaves_of(part, canvas_id) if part is not None else []

    def _leaves_of(self, part, canvas_id: str) -> list[SourceConfig]:
        """Every leaf in a sprig as that canvas lays it out, the ones in the sprigs inside it too."""
        configs = {c.id: c for c in self.collection.sources}
        out: list[SourceConfig] = []
        seen: set[str] = set()

        def walk(config) -> None:
            if config is None or config.id in seen:
                return
            seen.add(config.id)
            if config.kind != PART_KIND:
                out.append(config)
                return
            inner = next((s for s in self.collection.scenes if s.id == config.settings.get("scene", "")), None)
            for item in self.collection.shape_for(inner, canvas_id).items if inner is not None else ():
                walk(configs.get(item.source))

        for item in self.collection.shape_for(part, canvas_id).items:
            walk(configs.get(item.source))
        return out

    def _add_plugin_previews(self, menu: QMenu, leaves: list[SourceConfig]) -> None:
        """(user 2026-12-22 "place it as a right click with each having its own set of previews specific to that
        plugin") Preview: this plugin's own moments, each played on the canvas where the plugin sits."""
        from sprigcast.app.preview_menu import add_previews
        from sprigcast.app.source_preview import simulations_of

        found = []
        for config in leaves:
            cls = source_class(config.kind)
            sims = simulations_of(cls, {**(getattr(cls, "defaults", None) or {}), **config.settings})
            if sims:
                found.append((config, sims))
        if found:
            on_air = self.streaming is not None or self.recording is not None
            add_previews(menu, [(c.id, c.name, sims) for c, sims in found], self.preview_plugin, on_air)

    def preview_plugin(self, source_id: str, simulation: str) -> bool:
        """Play one of a plugin's previews on its leaf: the real card, motion and sound, with made-up names. Never
        while live or recording: viewers would see it."""
        config = next((s for s in self.collection.sources if s.id == source_id), None)
        if config is None or self.streaming is not None or self.recording is not None:
            return False
        pick = getattr(source_class(config.kind), "canvas_pick", None)
        if pick and config.settings.get(pick) != simulation:
            config.settings = {**config.settings, pick: simulation}  # the canvas stays on the alert just previewed
            self._send_whole()
            self._save_soon()
        self._preview_asked = (source_id, simulation)
        if not self._leaf_awake(source_id):  # not on the canvas now: its sprig opens, so the real one can play there
            self._open_sprig_of(source_id)
        self._play_preview(source_id, simulation, time.monotonic() + PREVIEW_WAIT_S)
        return True

    def _leaf_awake(self, source_id: str) -> bool:
        source = getattr(self.engine, "_sources", {}).get(source_id)
        return source is not None and not getattr(source, "asleep", False) and source_id in self._build_drawn_sources()

    def _open_sprig_of(self, source_id: str) -> None:
        shapes = [s for s in self.collection.scenes if s.kind == "part" and any(i.source == source_id for i in s.items)]
        shape = next((s for s in shapes if s.canvas == self.build_canvas), shapes[0] if shapes else None)
        if shape is None:
            return
        if self.in_place is not None:
            self._exit_in_place()
        self.selected_scene_id = shape.id
        self._refresh_scenes()
        self._refresh_sources()
        self._show_part_editor()

    def _play_preview(self, source_id: str, simulation: str, give_up: float) -> None:
        """The leaf itself plays it, once it's awake (a sprig just opened takes a moment). A leaf that never wakes
        shows the preview's picture instead."""
        if getattr(self, "_preview_asked", None) != (source_id, simulation) or self.streaming is not None \
                or self.recording is not None:  # another was picked, or it would now be seen
            return
        source = getattr(self.engine, "_sources", {}).get(source_id)
        if self._leaf_awake(source_id):
            self.engine.hear(source_id)
            if previews.play(source, simulation):
                self._preview_over = time.monotonic() + PREVIEW_HEARD_S
                QTimer.singleShot(int(1000 * PREVIEW_HEARD_S), self, self._end_preview)
                return
            self.engine.hear(None)
        elif time.monotonic() < give_up:
            QTimer.singleShot(100, self, lambda: self._play_preview(source_id, simulation, give_up))
            return
        log.info("preview: %s couldn't play %s itself, so its picture is shown", source_id, simulation)
        self.__dict__.setdefault("_previewing", {})[source_id] = (simulation, time.monotonic() + 8.0)

    def _end_preview(self) -> None:
        if time.monotonic() >= getattr(self, "_preview_over", 0.0) - 0.05:  # (a later one keeps its own time)
            self.engine.hear(None)

    def _fill_media_menu(self, menu: QMenu, source_id: str) -> None:
        source = self.media_source(source_id)
        playing = source is not None and source.state == "playing"
        for label, what in (("Pause" if playing else "Play", "toggle"), ("Start over", "restart"), ("Stop", "stop")):
            action = menu.addAction(tt(label))
            action.setEnabled(source is not None)
            action.triggered.connect(lambda _=False, w=what: self.media_control(source_id, w))
        config = self.collection.source(source_id)
        loop = menu.addAction(tt("Loop"))
        loop.setCheckable(True)
        loop.setChecked(bool(config.settings.get("loop")))
        loop.toggled.connect(lambda on: self._set_media_loop(source_id, on))

    def _sound_bloom_choices(self) -> list[tuple[str, str]]:
        """(id, name) of the blooms a sound file's Plays In can pick, as the strip's Plays In lists them."""
        several = len(self.collection.canvases) > 1
        first = self.collection.canvases[0].id if self.collection.canvases else ""
        return [(b.id, b.name if not several or b.canvas == first else f"{b.name}  ({b.canvas})")
                for b in self.collection.bloom_choices()]

    def _media_key(self, source_id: str) -> str:
        """A sound file's Play / Pause key (the Hotkeys page's media:<id>:toggle), "" for none."""
        return self.collection.hotkeys.get(f"{MEDIA_KEY_PREFIX}{source_id}:toggle", "")

    def _keep_media_key(self, source_id: str, dialog) -> None:
        """Save the key set in a sound file's card (none: the one it had goes)."""
        combo = dialog.key_combo() if hasattr(dialog, "key_combo") else None
        if combo is None or combo == self._media_key(source_id):
            return
        action = f"{MEDIA_KEY_PREFIX}{source_id}:toggle"
        hotkeys = {a: c for a, c in self.collection.hotkeys.items() if a != action}
        if combo:
            hotkeys[action] = combo
        self.collection.hotkeys = hotkeys
        self._apply_hotkeys()

    def _keep_alert_keys(self, dialog) -> None:
        """Save the hotkeys set for My Alerts (a deleted alert's goes)."""
        page = getattr(dialog, "alerts_page", None)
        changes = page.key_changes() if page is not None else {}
        hotkeys = {a: c for a, c in {**self.collection.hotkeys, **changes}.items() if c}
        if changes and hotkeys != self.collection.hotkeys:
            self.collection.hotkeys = hotkeys
            self._apply_hotkeys()

    def _set_media_loop(self, source_id: str, on: bool) -> None:
        config = self.collection.source(source_id)
        config.settings = {**config.settings, "loop": on}
        self._changed()

    def _wayland_pick(self, settings: dict, what: str) -> dict | None:
        """Wayland: the system itself asks which screen or window to share, once the leaf shows. A new leaf just
        starts; an existing one is asked whether to share another (the kept answer is left, the system asks)."""
        keep = {"monitor": settings.get("monitor", 1), "title": settings.get("title", ""),
                "process": settings.get("process", ""), "cursor": settings.get("cursor", True)}
        if not settings.get("wayland"):
            return {**settings, **keep, "wayland": True}
        question = tr("Share another screen? Your system will ask which one.") if what == "screen" else \
            tr("Share another window? Your system will ask which one.")
        if msgbox.question(self, tr("Pick again"), question) != QMessageBox.StandardButton.Yes:
            return None
        return {**settings, **keep, "pick": int(settings.get("pick", 0) or 0) + 1}

    def _display_dialog(self, settings: dict) -> dict | None:
        """Screen capture's card: which screen and the mouse pointer. None when cancelled or not on Windows."""
        from sprigcast.app.capture_dialog import DisplayCaptureDialog
        from sprigcast.sources import wayland_screen

        if wayland_screen.session():
            return self._wayland_pick(settings, "screen")

        monitors = list_monitors()
        if not monitors:
            msgbox.information(self, tr("SprigCast"), tr("SprigCast found no screens to capture."))
            return None
        grab = self._draft_grab("display_capture")
        dialog = DisplayCaptureDialog(settings, monitors, self, grab=grab)
        try:
            return dialog.values() if modal(dialog) else None
        finally:
            if grab is not None:
                grab.stop()

    def _window_dialog(self, settings: dict, has_sound: bool) -> tuple[dict, bool] | None:
        """Window capture's card: (settings, window sound on), or None when cancelled or not on Windows."""
        from sprigcast.app.capture_dialog import WindowCaptureDialog
        from sprigcast.sources import wayland_screen

        if wayland_screen.session():
            picked = self._wayland_pick(settings, "window")
            return None if picked is None else (picked, has_sound)

        windows = list_windows()
        if not windows and not settings.get("title"):
            msgbox.information(self, tr("SprigCast"), tr("SprigCast found no windows to capture."))
            return None
        grab = self._draft_grab("window_capture")
        dialog = WindowCaptureDialog(settings, windows, has_sound, self, list_windows=list_windows,
                                     list_own=lambda: list_windows(include_own=True), grab=grab)
        try:
            return dialog.values() if modal(dialog) else None
        finally:
            if grab is not None:
                grab.stop()


    def _add_mirror(self, source_id: str) -> None:
        """The same leaf again in this bloom (like OBS's Source Clone, without a second copy running)."""
        scene = self._scene()
        if scene is None:
            return
        scene.items.append(SceneItem(source=source_id))
        self._changed()
        self._refresh_sources(keep_row=0)

    def _add_game(self, window=None) -> None:
        """Game capture: the full-screen game in front, or one game's window, with the game's own sound."""
        from sprigcast.core.capture_sound import APP, set_capture_sound

        if self._scene() is None:
            msgbox.information(self, tr("SprigCast"), tr("Select a scene first."))
            return
        if window is None:
            settings = {"mode": "any", "cursor": False}
            name = "Game"
        else:
            settings = {"mode": "window", "title": window.title, "process": window.process, "cursor": False}
            name = window_name(window.title, window.process)
        config = SourceConfig(id=self.collection.new_id("game"), kind="game_capture", name=name, settings=settings)
        self._add_item(config)
        set_capture_sound(self.collection, config, APP)  # like OBS's Capture audio: the game's own sound
        self._changed()
        self._refresh_audio()

    def _game_grab(self, source_id: str) -> None:
        """A game capture's hotkey: take the window in front (and its sound, if it brings its own)."""
        from sprigcast.core.capture_sound import follow_capture
        from sprigcast.sources.win32_enum import foreground_window

        config = next((c for c in self.collection.sources if c.id == source_id and c.kind == "game_capture"), None)
        window = foreground_window()
        if config is None or window is None:
            return
        config.settings = {**config.settings, "title": window.title, "process": window.process}
        follow_capture(self.collection, config)
        self._changed()
        self._refresh_audio()
        self.statusBar().showMessage(tr("{name} now shows {value}.", name=config.name, value=window_name(window.title, window.process)), 5000)


    def _camera_max_fps(self) -> int:
        rates = [int(round(c.fps)) for c in self.collection.canvases if c.enabled]
        return max(rates) if rates else 60

    def _camera_canvas_size(self) -> tuple[int, int] | None:
        """The biggest canvas in use: a new capture card needn't take in more picture than that."""
        # (An upright canvas counts on its side: a console's picture is wide, and is cropped to fit it.)
        sizes = [(max(int(c.width), int(c.height)), min(int(c.width), int(c.height)))
                 for c in self.collection.canvases if c.enabled]
        return max(sizes, key=lambda s: s[0] * s[1]) if sizes else None

    def _camera_dialog(self, current: dict | None = None, source_id: str | None = None) -> dict | None:
        cameras = list_cameras()
        if not cameras:
            msgbox.information(self, tr("SprigCast"), tr("No cameras found. Is one plugged in and not in use by another app?"))
            return None
        source = self.engine._sources.get(source_id) if source_id else None
        modes = getattr(source, "modes_seen", None) or None
        grab = self._draft_grab("camera", source_id)
        dialog = CameraDialog(cameras, current, self, max_fps=self._camera_max_fps(),
                              canvas_size=self._camera_canvas_size(), modes=modes, grab=grab,
                              only=(current or {}).get("only"))
        try:
            return dialog.settings() if modal(dialog) else None
        finally:
            if grab is not None:
                grab.stop()

    def _add_camera(self, device=None) -> None:
        """Add a camera: pick one and its mode, or (from + Add's list) that camera at its usual mode."""
        scene = self._scene()
        if scene is None:
            msgbox.information(self, tr("SprigCast"), tr("Select a scene first."))
            return
        if device is not None:
            dialog = CameraDialog([device], {"name": device.name, "path": device.path}, self,
                                  max_fps=self._camera_max_fps(), canvas_size=self._camera_canvas_size())
            settings = dialog.settings()  # the mode it would suggest, without asking
            dialog.deleteLater()
        else:
            settings = self._camera_dialog()
            if settings is None:
                return
        name = short_name(settings["name"], "Capture Card" if is_capture_card(settings["name"]) else "Camera")
        if device is None:
            name = ask_name(self, name, settings["name"])
        config = SourceConfig(id=self.collection.new_source_id("camera"), kind="camera", name=name, settings=settings)
        self._add_item(config)
        self._pair_capture_card_sound(config)
        # Where it goes: 1280 x 720 in the middle once its picture arrives, like every source (_place_new_sources).

    def _shown_area(self, scene: Scene) -> tuple[float, float, float, float]:
        """What of this layout shows on its canvas, in the layout's own units: (x, y, width, height). The whole
        canvas for a bloom or a sprig shown full; only its visible part for a sprig shown cropped in its bloom, so
        Fit, Fill, Stretch and Center work on what you see (placement pass 2026-12-16)."""
        k, vx, vy, left, top, width, height = self.collection.view_region(scene)
        k = k or 1.0
        return (left - vx) / k, (top - vy) / k, width / k, height / k

    def _snap_area(self, scene: Scene | None) -> tuple[float, float, float, float] | None:
        """A sprig shown cropped in its bloom: the part that shows, for leaves dragged in it to snap to."""
        if scene is None or scene.kind != "part":
            return None
        area = self._shown_area(scene)
        canvas = self.collection.canvas(scene.canvas)
        whole = abs(area[0]) < 0.5 and abs(area[1]) < 0.5 and abs(area[2] - canvas.width) < 0.5 and \
            abs(area[3] - canvas.height) < 0.5
        return None if whole else area

    def _fit_item(self, checked: bool = False, size: tuple[int, int] | None = None, where=None) -> None:
        """Scale the selected item to fit what shows of its canvas and centre it (a turned one by its turned box).
        where: (layout, item, size) to act on instead (_card_place)."""
        scene, item = (where[0], where[1]) if where else (self._scene(), self._item())
        if scene is None or item is None:
            return
        size = size or (where[2] if where else self.source_sizes.get(item.source))
        if not size or not size[0] or not size[1]:
            self.statusBar().showMessage(tr("That source has no picture yet. Try again in a second."), 4000)
            return
        ox, oy, cw, ch = where[3] if where else self._shown_area(scene)
        w, h = item.cropped_size(size)
        if not w or not h:
            return
        if item.bounded:  # the box fills the canvas; the picture fits in it its own way
            item.bounds_size, item.rotation = (float(cw), float(ch)), 0.0
            item.x, item.y = ox, oy
            self._changed()
            self._refresh_properties()
            return
        turned = round(item.rotation / 90) % 2 == 1 and abs(item.rotation - 90 * round(item.rotation / 90)) < 0.01
        if not turned:
            item.rotation = 0.0
        tw, th = (h, w) if turned else (w, h)  # (a phone turned a quarter: its turned box fits)
        item.scale = min(cw / tw, ch / th)
        item.scale_y = None
        self._center_on(item, size, ox, oy, cw, ch)
        self._changed()
        self._refresh_properties()

    def _on_quick_action(self, canvas_id: str, action: str) -> None:
        """The leaf quick bar over the picked leaf (app/quick_bar.py): Fit, Fill, Center, Align, Lock."""
        item = self._item()
        if item is None:
            return
        if action == "lock":
            scene, index = self._scene(), self._item_index()
            if scene is None or index is None:
                return
            self._toggle_lock_row(len(scene.items) - 1 - index)  # as the lock at the end of its Leaves row
            self._refresh_properties()
            for preview in (*self.previews.values(), self.part_preview):
                preview.update()
            return
        if item.locked:  # said, not silent: Fit and Fill on a locked leaf looked broken (Mike, 12-16)
            self.statusBar().showMessage(tr("This sprig is locked. Unlock it (the lock in the quick bar) to move it."), 5000)
            return
        # (user 2026-12-21 "fit and fill grows the leaf, center does nothing and align does nothing"; "the toolbar
        # works normally just not for this") a plugin's card fills its own sprig, cut to hug it, so these worked in
        # that cut: nothing moved, or it grew by the hug's air every press. They work on the whole canvas the open
        # sprig shows; the hug follows the card, so it moves in its blooms too (hug_cards).
        where = self._card_place(item)
        if action == "fit":
            self._fit_item(where=where)
        elif action == "fill":
            self._fill_item(where=where)
        elif action == "center":
            self._center_item(where=where)
        elif action.startswith("align:"):
            self._align_item(action[6:], where=where)

    def _card_place(self, item: SceneItem):
        """A plugin card alone in its own sprig, cut to hug it (own_sprig, HUG): (its layout, the card, its size, the
        whole canvas (x, y, w, h)), for the quick bar to place it on. None for any other leaf."""
        from sprigcast.core.scene import HUG

        scene = self._scene()
        if scene is None or scene.kind != "part" or len(scene.items) != 1 or scene.items[0] is not item:
            return None
        sprigs = {s.id for s in self.collection.shapes(self.collection.main_part(scene))} | {scene.id}
        if not any(c.kind == PART_KIND and c.settings.get(HUG) and c.settings.get("scene") in sprigs
                   for c in self.collection.sources):
            return None
        size = self.source_sizes.get(item.source)
        canvas = self.collection.canvas(scene.canvas)
        return (scene, item, size, (0.0, 0.0, float(canvas.width), float(canvas.height))) if size else None

    def _center_on(self, item: SceneItem, size, ox: float, oy: float, cw: float, ch: float) -> None:
        """Move the item so its box (turned as it is) sits in the middle of the area."""
        points = item.box(size)
        if not points:
            return
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        item.x += ox + (cw - (max(xs) - min(xs))) / 2 - min(xs)
        item.y += oy + (ch - (max(ys) - min(ys))) / 2 - min(ys)
        item.x, item.y = round(item.x, 2), round(item.y, 2)

    def _reset_crop(self) -> None:
        item = self._item()
        if item is None:
            return
        self.collection.uncrop(item)
        self._changed()
        self._refresh_properties()

    def _edit_item(self, change, where=None) -> None:
        """Apply `change(item, canvas size, source size)` to the selected item (or where's: _card_place), then save
        and redraw."""
        scene, item = (where[0], where[1]) if where else (self._scene(), self._item())
        if scene is None or item is None:
            return
        size = where[2] if where else self.source_sizes.get(item.source)
        if not size or not size[0] or not size[1]:
            self.statusBar().showMessage(tr("That source has no picture yet. Try again in a second."), 4000)
            return
        ox, oy, cw, ch = where[3] if where else self._shown_area(scene)
        change(item, (cw, ch), size, (ox, oy))
        self._changed()
        self._refresh_properties()

    def _stretch_item(self) -> None:
        def change(item, canvas, size, at):
            cw, ch = item.cropped_size(size)
            item.rotation, item.bounds = 0.0, "off"
            item.x, item.y = at
            item.scale = canvas[0] / cw
            item.scale_y = None if abs(canvas[1] / ch - item.scale) < 1e-6 else canvas[1] / ch
        self._edit_item(change)

    def _fill_item(self, where=None) -> None:
        """Cover the whole canvas, keeping the shape: what sticks out is cropped evenly off both sides
        (a 4:3 or 5:3 camera on a 16:9 canvas: no empty strips, nothing squashed)."""
        def change(item, canvas, size, at):
            item.rotation, item.scale_y, item.bounds = 0.0, None, "off"
            item.x, item.y = at
            if self.collection.hugging(item):  # a sprig: what's in it covers the canvas, its box still round it
                w, h = item.cropped_size(size)
                item.scale = max(canvas[0] / w, canvas[1] / h)
                self._center_on(item, size, at[0], at[1], canvas[0], canvas[1])
                return
            item.crop, item.scale = cover(size, (round(canvas[0]), round(canvas[1])))
        self._edit_item(change, where)

    def _center_item(self, where=None) -> None:
        def change(item, canvas, size, at):
            self._center_on(item, size, at[0], at[1], canvas[0], canvas[1])
        self._edit_item(change, where)

    def _align_item(self, side: str, where=None) -> None:
        """Move the selected leaf flush to a side of what shows (left, right, top, bottom), or to its middle across
        (h_middle) or down (v_middle), keeping its size (user 2026-12-16: placement easy to use)."""
        def change(item, canvas, size, at):
            points = item.box(size)
            if not points:
                return
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            ox, oy = at
            cw, ch = canvas
            if side == "left":
                item.x += ox - min(xs)
            elif side == "right":
                item.x += ox + cw - max(xs)
            elif side == "h_middle":
                item.x += ox + (cw - (max(xs) - min(xs))) / 2 - min(xs)
            elif side == "top":
                item.y += oy - min(ys)
            elif side == "bottom":
                item.y += oy + ch - max(ys)
            elif side == "v_middle":
                item.y += oy + (ch - (max(ys) - min(ys))) / 2 - min(ys)
            item.x, item.y = round(item.x, 2), round(item.y, 2)
        self._edit_item(change, where)

    PLACE_FIELDS = ("x", "y", "scale", "scale_y", "rotation", "crop", "align", "bounds", "bounds_size",
                    "bounds_align", "flip_x", "flip_y")

    def _other_layouts(self, scene: Scene | None) -> list[Scene]:
        """The layouts on the other canvases that go with this one: the sprig's other shapes and, for a bloom's
        own sprig, the sprig each twin bloom uses (or the twin bloom itself, for a bloom)."""
        if scene is None:
            return []
        if scene.kind == "show":
            return self.collection.linked_with(scene.id)[1:]
        main = self.collection.main_part(scene)
        out = [s for s in self.collection.shapes(main) if s.canvas != scene.canvas]
        last_id = getattr(self, "last_bloom_id", None)
        last = next((s for s in self.collection.scenes if s.id == last_id), None)
        if last is not None and last.kind == "show" and self.collection.leaf_sprig(last) is main:
            for twin in self.collection.linked_with(last.id)[1:]:
                sprig = self.collection.leaf_sprig(twin)
                shape = self.collection.shape_for(sprig, twin.canvas) if sprig is not None else None
                if shape is not None and shape.canvas == twin.canvas and all(shape.id != o.id for o in out):
                    out.append(shape)
        return out

    def _counterpart(self, scene: Scene | None, item: SceneItem | None):
        """The same leaf on another canvas: (its item, its layout), or None."""
        if item is None:
            return None
        for other in self._other_layouts(scene):
            found = next((i for i in other.items if i.source == item.source), None)
            if found is not None:
                return found, other
        return None

    def _start_from_other(self) -> None:
        """(user 2026-12-16) The picked leaf takes its place from the other canvas, scaled to fit: a draft."""
        scene, item = self._scene(), self._item()
        found = self._counterpart(scene, item)
        if found is None or item.locked:
            return
        other, layout = found
        self.collection.place_from(item, scene, other, layout, self.source_sizes.get(item.source))
        self._changed()
        self._refresh_properties()

    def _add_quick_layouts(self, menu) -> None:
        """(user 2026-12-16 "get live faster") Quick Layout: the camera and the game or screen put in a common place
        in one click, made for this canvas's shape."""
        from sprigcast.core import quick_layouts

        sub = menu.addMenu(tt("Quick Layout"))
        for key, label, tip in quick_layouts.LAYOUTS:
            act = sub.addAction(tt(label))
            act.setToolTip(tr(tip))
            act.triggered.connect(lambda _=False, k=key: self._quick_layout(k))
        sub.setToolTipsVisible(True)
        sub.setEnabled(self._scene() is not None and bool(self._scene().items))

    def _quick_layout(self, key: str) -> None:
        from sprigcast.core import quick_layouts

        scene = self._scene()
        if scene is None:
            return
        kinds = {c.id: c.kind for c in self.collection.sources}
        moved = quick_layouts.arrange(scene, key, self._shown_area(scene), kinds, self.source_sizes)
        if not moved:
            self.statusBar().showMessage(tr("Add a camera or a game, screen or page first, then pick a layout."), 5000)
            return
        log.info("quick layout %s (%d leaves)", key, moved)
        self._changed()
        self._refresh_sources(keep_row=self.source_list.currentRow())
        self._refresh_properties()
        self.statusBar().showMessage(tr("Laid out. Undo puts it back."), 4000)

    def _layout_from_other(self) -> None:
        """Every leaf here that's also on the other canvas takes its place from there (one Undo puts it back)."""
        scene = self._scene()
        others = self._other_layouts(scene)
        if scene is None or not others:
            return
        done = self.collection.layout_from(scene, others[0], self.source_sizes)
        self.statusBar().showMessage(tr("{n} sprigs placed as on the other canvas. Adjust them from here.", n=done)
                                     if done else tr("Nothing here is on the other canvas yet."), 5000)
        if done:
            self._changed()
            self._refresh_properties()

    def _copy_place(self) -> None:
        """Copy the selected leaf's place, size, turn and crop, to paste onto another leaf (OBS's Copy Transform)."""
        item = self._item()
        if item is None:
            return
        self._place_clipboard = {f: getattr(item, f) for f in self.PLACE_FIELDS if hasattr(item, f)}
        if self.collection.hugging(item):
            del self._place_clipboard["crop"]  # the box of what's in this sprig, not a crop of yours
        self.statusBar().showMessage(tr("Copied its place and size."), 3000)

    def _paste_place(self) -> None:
        place = getattr(self, "_place_clipboard", None)
        item = self._item()
        if not place or item is None or item.locked:
            return
        hugs = self.collection.hugging(item)
        for field, value in place.items():
            if field != "crop" or not hugs or any(value):
                setattr(item, field, value)
        self._changed()
        self._refresh_properties()

    def _reset_item_size(self) -> None:
        def change(item, canvas, size, at):
            item.scale, item.scale_y, item.rotation, item.bounds = 1.0, None, 0.0, "off"
            if not self.collection.hugging(item):
                item.crop = (0, 0, 0, 0)
        self._edit_item(change)

    def _to_edge(self, front: bool) -> None:
        scene, index = self._scene(), self._item_index()
        if scene is None or index is None:
            return
        item = scene.items.pop(index)
        if front:
            scene.items.append(item)
        else:
            scene.items.insert(0, item)
        self._changed()
        self._refresh_sources(keep_row=0 if front else len(scene.items) - 1)

    def _twin_items(self, item: SceneItem) -> list[SceneItem]:
        """The same leaf in this bloom's or sprig's other shapes (its vertical twin, say): Hide and Show change
        it there too, found the way the Control API's item.hide finds it (PC 2026-11-26: Hide on a bloom's Webcam
        hid it on the horizontal canvas only). A bloom's vertical twin may show a sprig of its own, so the leaf is
        looked for in each linked bloom's sprig too, by id, by the sprig it places, or by name."""
        scene = self._scene()
        if scene is None:
            return []
        layouts: list[Scene] = []
        if scene.kind == "show":
            layouts += self.collection.linked_with(scene.id)
        else:
            main = self.collection.main_part(scene)
            layouts += self.collection.shapes(main)
            bloom = next((b for b in self.collection.scenes if b.id == self.last_bloom_id and b.kind == "show"), None)
            sprig = self.collection.bloom_sprig(bloom) if bloom is not None else None
            if sprig is not None and self.collection.main_part(sprig).id == main.id:  # editing a bloom's own sprig
                for twin in self.collection.linked_with(bloom.id):
                    own = self.collection.bloom_sprig(twin)
                    if own is not None:
                        layouts.append(self.collection.shape_for(own, twin.canvas))
        sources = {c.id: c for c in self.collection.sources}

        def keys(source_id: str) -> set:
            config = sources.get(source_id)
            if config is None:
                return {source_id}
            part = self.collection.part_of(config) if config.kind == PART_KIND else None
            if part is not None:
                return {source_id, ("sprig", self.collection.main_part(part).id), ("name", part.name)}
            return {source_id, ("name", config.name)}

        wanted, seen, out = keys(item.source), {id(scene)}, []
        for layout in layouts:
            if id(layout) in seen:
                continue
            seen.add(id(layout))
            out += [other for other in layout.items if other is not item and keys(other.source) & wanted]
        return out

    def _set_item_visible(self, item: SceneItem, visible: bool) -> None:
        twins = self._twin_items(item)
        for each in (item, *twins):
            each.visible = visible
        config = self.collection.source(item.source)
        # In the log (Dew 2026-12-08: a leaf's show / hide left no trace): which kind of leaf, never its name
        log.info("leaf %s %s by hand (%s, %d twin%s)", item.source, "shown" if visible else "hidden",
                 config.kind if config is not None else "?", len(twins), "" if len(twins) == 1 else "s")

    def _add_leaf_record(self, menu, config) -> None:
        """(user 2026-12-15) Leaf Record: this leaf records its own file next to the recording, for editing."""
        from sprigcast.app import leaf_record

        if not leaf_record.can_record(config):
            return
        on = leaf_record.is_on(config)
        toggle = menu.addAction(tt("Sprig Record"))
        toggle.setCheckable(True)
        toggle.setChecked(on)
        recording = getattr(self, "recording", None) is not None
        if recording:
            toggle.setEnabled(False)
            toggle.setToolTip(tr("Stop the recording to change this."))
        elif not on and not leaf_record.room_for_one_more(self.collection):
            toggle.setEnabled(False)
            toggle.setToolTip(tr("{count} sprigs record on their own already, the most this PC's encoder takes.",
                                 count=leaf_record.most(self.collection.recording.encoder)))
        else:
            toggle.setToolTip(tr("Records this sprig on its own, next to the recording, for editing. Send a sound to "
                                 "it from that sound's Goes To. It records while it's in a bloom."))
        toggle.toggled.connect(lambda now, sid=config.id: self._set_leaf_record(sid, now))

    def _set_leaf_record(self, source_id: str, on: bool) -> None:
        from sprigcast.app import leaf_record

        config = self.collection.source(source_id)
        leaf_record.set_on(config, on)
        log.info("leaf %s records on its own: %s", source_id, "on" if on else "off")
        self._changed()
        self._refresh_sources(keep_row=self.source_list.currentRow())
        self._refresh_audio_soon()  # its pill under every sound's Goes To

    def _stand_by_changed(self, source_id: str) -> None:
        """Stand By switched or its card changed: saved (the engine reads the leaf's settings), Inside row tag updated."""
        config = self.collection.source(source_id)
        log.info("leaf %s stand by %s (%s)", source_id, "on" if config.settings.get("stand_by") else "off",
                 config.settings.get("stand_by_style", "bars"))
        self._changed()
        self._refresh_sources(keep_row=self.source_list.currentRow())

    def _toggle_item_visible(self) -> None:
        item = self._item()
        if item is None:
            return
        self._set_item_visible(item, not item.visible)
        self._changed()
        self._refresh_sources(keep_row=self.source_list.currentRow())

    def _build_item_actions(self) -> None:
        """Shortcuts for the selected thing in Build. They show in its right-click menu and work while
        the Build screen has focus (typing in a box still types)."""
        self.item_actions: dict[str, QAction] = {}
        table = (
            ("fit", "Fit to canvas", "Ctrl+F", self._fit_item),
            ("fill", "Fill canvas (crop edges)", "Ctrl+Alt+F", self._fill_item),
            ("stretch", "Stretch to canvas", "Ctrl+Shift+F", self._stretch_item),
            ("center", "Center on canvas", "Ctrl+E", self._center_item),
            ("align_left", "Left edge", "Ctrl+Alt+Left", lambda: self._align_item("left")),
            ("align_h", "Middle across", "", lambda: self._align_item("h_middle")),
            ("align_right", "Right edge", "Ctrl+Alt+Right", lambda: self._align_item("right")),
            ("align_top", "Top edge", "Ctrl+Alt+Up", lambda: self._align_item("top")),
            ("align_v", "Middle down", "", lambda: self._align_item("v_middle")),
            ("align_bottom", "Bottom edge", "Ctrl+Alt+Down", lambda: self._align_item("bottom")),
            ("copy_place", "Copy place and size", "Ctrl+Alt+Shift+C", self._copy_place),
            ("paste_place", "Paste place and size", "Ctrl+Alt+Shift+V", self._paste_place),
            ("reset", "Reset transform", "Ctrl+R", self._reset_item_size),
            ("uncrop", "Remove crop", "Ctrl+Shift+R", self._reset_crop),
            ("front", "Bring to front", "Ctrl+Shift+Up", lambda: self._to_edge(True)),
            ("up", "Bring forward", "Ctrl+Up", lambda: self._move_item(+1)),
            ("down", "Send backward", "Ctrl+Down", lambda: self._move_item(-1)),
            ("back", "Send to back", "Ctrl+Shift+Down", lambda: self._to_edge(False)),
            ("hide", "Hide", "Ctrl+H", self._toggle_item_visible),
            ("lock", "Lock", "Ctrl+L", lambda: self.prop_locked.setChecked(not self.prop_locked.isChecked())),
            ("settings", "Settings…", "Ctrl+Return", self._edit_source_settings),  # (Petal b16 row 25: one word)
            ("filters", "Filters…", "Ctrl+Shift+E", self._edit_filters),
            ("rename", "Rename…", "F2", self._rename_selected),
            ("copy", "Copy", "Ctrl+C", self._copy_leaves),
            ("paste", "Paste", "Ctrl+V", lambda: self._paste_leaves()),
            ("paste_own", "Paste as separate sprigs", "Ctrl+Shift+V", lambda: self._paste_leaves(own=True)),
            ("duplicate", "Duplicate", "Ctrl+D", self._duplicate_leaves),
            ("copy_filters", "Copy filters", "Ctrl+Alt+C", self._copy_leaf_filters),
            ("paste_filters", "Paste filters", "Ctrl+Alt+V", self._paste_leaf_filters),
            ("remove", "Remove", "Delete", self._delete_key),
        )
        for key, text, shortcut, slot in table:
            action = QAction(tt(text), self)
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            action.setShortcutVisibleInContextMenu(True)
            if key in ("settings", "filters", "rename"):  # windows: opened once a right-click menu has closed
                action.triggered.connect(lambda _=False, f=slot: QTimer.singleShot(0, self, f))
            else:
                action.triggered.connect(lambda _=False, f=slot: f())
            self.build_stage.addAction(action)
            self.item_actions[key] = action

    # Copy and paste leaves (user 2026-11-26): from one sprig to another, with their place, size, crop and effects.
    # Paste puts the same leaf in (it runs once, its settings and filters stay shared); Duplicate makes
    # a separate leaf to change on its own, for the kinds that don't open a device (a camera or capture opened
    # twice breaks, so those are always shared).
    OWN_COPY_KINDS = ("text", "image", "color", "browser", "media", "chat", "pngtuber")

    def _copy_leaves(self) -> None:
        picked = self._picked_leaves()
        if picked:
            self._leaf_clipboard = picked
            count = len(picked)
            self.statusBar().showMessage(
                "Copied " + (f"{count} leaves" if count > 1 else picked[0][1].name) + ".", 3000)

    def _duplicate_leaves(self) -> None:
        """Duplicate (Ctrl+D): the selected leaves again in this sprig, in one step (no Copy first), a little down
        and right so the new one shows. A text, picture, page... is a separate leaf to change on its own; a camera
        or capture is the same leaf placed again (opened twice it breaks)."""
        picked = self._picked_leaves()
        if not picked:
            return
        for item, _ in picked:
            item.x += 40
            item.y += 40
        self._paste_leaves(own=True, leaves=picked)

    def _picked_leaves(self) -> list:
        """The selected leaves as (item, source) copies, bottom first as they're stacked."""
        scene = self._scene()
        rows = sorted({self.source_list.row(r) for r in self.source_list.selectedItems()}, reverse=True)
        if scene is None or not rows:
            row = self.source_list.currentRow()
            rows = [row] if scene is not None and row >= 0 else []
        indices = [len(scene.items) - 1 - row for row in rows] if scene is not None else []
        picked = [scene.items[i] for i in indices if 0 <= i < len(scene.items)]  # bottom first, as stacked
        sources = {c.id: c for c in self.collection.sources}
        return [(item.model_copy(deep=True), sources[item.source].model_copy(deep=True))
                for item in picked if item.source in sources]

    def _filter_medias(self, config: SourceConfig) -> set[str]:
        from sprigcast.app.filters_dialog import media_of

        return {media_of(config), "audio"} if config.kind == "browser" else {media_of(config)}  # a page: both

    def _copy_leaf_filters(self) -> None:
        """All the selected leaf's filters (picture and sound), to paste onto another leaf."""
        from sprigcast.app.filters_dialog import copy_filters

        item = self._item()
        config = self.collection.source(item.source) if item is not None else None
        if config is not None and config.filters:
            count = copy_filters(config.filters)
            self.statusBar().showMessage(tr("Copied {count} filter{value}.", count=count, value='s' if count > 1 else ''), 3000)

    def _paste_leaf_filters(self) -> None:
        """The copied filters onto the selected leaf: an effect it already has takes the copied settings."""
        from sprigcast.app.filters_dialog import paste_filters

        item = self._item()
        if item is None:
            return
        config = self.collection.source(item.source)
        pasted = paste_filters(config.filters, self._filter_medias(config))
        if not pasted:
            return
        if self.collection.filter_twins(config) and self.collection.shares_filters(config):
            self.collection.share_filters(config)  # a sprig's placement on each canvas
        self._changed()
        if self._has_sound(config):
            self._refresh_audio_soon()  # the Sound card lists filter names
        self._refresh_sources(keep_row=self.source_list.currentRow())
        self._refresh_previews()
        self.statusBar().showMessage(tr("Pasted {pasted} filter{value}.", pasted=pasted, value='s' if pasted > 1 else ''), 3000)

    def _paste_leaves(self, own: bool = False, leaves: list | None = None) -> None:
        """The copied leaves on top of the open bloom or sprig, where they were. (user 2026-12-29 "blooms keep grouping
        the sprigs automatically") In a bloom each is a sprig of its own: they went inside its top sprig, which
        made that a group, or in a new one called "<bloom> 2"."""
        scene = self._scene()
        leaves = self._leaf_clipboard if leaves is None else leaves
        if scene is None or not leaves:
            return
        sources = {c.id: c for c in self.collection.sources}
        names = {c.name.casefold() for c in self.collection.sources}
        pasted, refused = 0, []
        for item, copied in leaves:
            config = sources.get(copied.id)
            if copied.kind == PART_KIND:  # a sprig: its own placement (its "just in this bloom" tweaks live there)
                part = next((s for s in self.collection.scenes if s.id == copied.settings.get("scene")), None)
                if part is None:
                    continue
                if self.collection.contains(part, scene.id):
                    refused.append(part.name)
                    continue
                config = (config or copied).model_copy(deep=True, update={"id": self.collection.new_id("part-src")})
                self.collection.sources.append(config)
            elif own and copied.kind in self.OWN_COPY_KINDS:
                base, n, name = copied.name, 2, copied.name
                while name.casefold() in names:
                    name, n = f"{base} {n}", n + 1
                names.add(name.casefold())
                prefix = copied.id.rsplit("-", 1)[0] if "-" in copied.id else copied.kind
                config = (config or copied).model_copy(
                    deep=True, update={"id": self.collection.new_id(prefix), "name": name})
                self.collection.sources.append(config)
            elif config is None:  # removed since it was copied: it comes back as it was
                config = copied.model_copy(deep=True)
                self.collection.sources.append(config)
                sources[config.id] = config
            scene.items.append(item.model_copy(deep=True, update={"source": config.id}))
            pasted += 1
        if refused:
            msgbox.information(self, tr("SprigCast"), tr("{value} already contains this {PART}, so it can't go inside it.", value=repr(refused[0]), PART=PART))
        if not pasted:
            return
        self._changed()
        self._refresh_scenes()
        self._refresh_sources(keep_row=0)
        self._refresh_previews()
        self.statusBar().showMessage((tr("Pasted {pasted} sprigs.", pasted=pasted) if pasted > 1 else tr("Pasted.")), 3000)

    def _remove_item(self, ask: bool = False) -> None:
        """ask: the Remove pop-up first, as a bloom or sprig gets (user 2026-12-09: the Delete key and right-click
        Remove both ask)."""
        scene, index = self._scene(), self._item_index()
        if scene is None or index is None:
            return
        rows = sorted({self.source_list.row(i) for i in self.source_list.selectedItems()})
        picked = sorted({len(scene.items) - 1 - r for r in rows if 0 <= len(scene.items) - 1 - r < len(scene.items)},
                        reverse=True)
        if ask and len(picked) > 1:  # (user 2026-12-17) Shift/Ctrl picked several leaves: one pop-up for them all
            names = [self.collection.source(scene.items[i].source).name for i in sorted(picked, reverse=True)]
            listed = "\n".join(f"•  {n}" for n in names[:12]) + (f"\n•  … +{len(names) - 12}" if len(names) > 12 else "")
            twin = self._also_twin()[1]
            there = [i for i in twin.items if any(self._same_leaf(i.source, scene.items[at].source) for at in picked)] \
                if twin else []
            if there:  # (Dew, build 11: five went, their three copies on Vertical stayed) as removing one asks
                where = self._remove_where("", scene, twin, title=tr("Remove {count} Sprigs", count=len(names)),
                                           note=listed)
                if where is None:
                    return
                there = there if where == "both" else []
            elif msgbox.question(self, tr("Remove {count} Sprigs", count=len(names)),
                                 tr("Remove these {count} sprigs?", count=len(names)) + "\n\n" + listed, go=tt("Remove")) \
                    != QMessageBox.StandardButton.Yes:
                return
            had = self._capture_sounds()
            gone = [scene.items.pop(i) for i in picked] + there
            if there:
                twin.items[:] = [i for i in twin.items if not any(i is t for t in there)]
            for removed in gone:
                self.collection.remove_source_if_unused(removed.source)
            self.source_list.clearSelection()
            self._changed()
            self._refresh_sources()
            self._sounds_gone_with(had)
            return
        also = None
        if ask:
            source_id = scene.items[index].source
            name = self.collection.source(source_id).name
            question = tr("Remove {value}?", value=repr(name))
            # (Dew, 0.7 build 5 PC) its copy on the other canvas stays (each canvas has its own layout, user
            # 2026-12-16): the question says so, so nothing left behind is a surprise
            elsewhere = sorted({canvas_tab_text(self.collection.canvas(s.canvas)) for s in self.collection.scenes
                                if s is not scene and s.canvas != scene.canvas
                                and any(i.source == source_id for i in s.items)})
            if elsewhere:
                question += "\n\n" + tr("It stays on {canvas}: remove it there too to take it away.",
                                          canvas=" and ".join(elsewhere))
            twin = self._also_twin()[1]
            there = next((i for i in twin.items if self._same_leaf(i.source, source_id)), None) if twin else None
            if there is not None:  # (Dew, build 7: it took two removes, one for each canvas) both at once, or this one
                where = self._remove_where(name, scene, twin)
                if where is None:
                    return
                also = (twin, there) if where == "both" else None
            elif msgbox.question(self, tt("Remove Sprig"), question, go=tt("Remove")) != QMessageBox.StandardButton.Yes:
                return
        had = self._capture_sounds()
        removed = scene.items.pop(index)
        if also is not None:
            also[0].items.remove(also[1])
            self.collection.remove_source_if_unused(also[1].source)
        self.collection.remove_source_if_unused(removed.source)
        self._changed()
        self._refresh_sources()
        self._sounds_gone_with(had)

    def _remove_where(self, name: str, scene: Scene, twin: Scene, going: list[str] = (), *, title: str = "",
                      note: str = "") -> str | None:
        """A bloom or sprig (title and note: several) that is on both canvases: "both", "here", or None to keep it.
        going: what only they use."""
        here, there = (canvas_tab_text(self.collection.canvas(s.canvas)) for s in (scene, twin))
        if going:
            note = tr("These go with it (nothing else uses them): {names}.", names=", ".join(going))
        at = popups.ask_choice(self, title or tr("Remove {value}?", value=repr(name)), tt("Remove From"),
                               [tr("Both {here} and {there}", here=here, there=there), tr("Only {here}", here=here)],
                               0, primary="Remove", note=note)
        return None if at is None else "both" if at == 0 else "here"

    def _capture_sounds(self) -> set[str]:
        return {s.id for s in self.collection.sources if (s.settings or {}).get("capture_of")}

    def _sounds_gone_with(self, had: set[str]) -> None:
        """(Dew, 0.7 build 5 PC) a removed capture took its own sound out of the garden, but the Sound panel kept
        its strip ("Camera sound") until something else refreshed it: the sound strips follow at once."""
        if had - self._capture_sounds():
            self._refresh_audio()

    def _move_item(self, direction: int) -> None:
        """direction +1 moves the item up the list (drawn later, so on top)."""
        scene, index = self._scene(), self._item_index()
        if scene is None or index is None:
            return
        target = index + direction
        if not 0 <= target < len(scene.items):
            return
        scene.items[index], scene.items[target] = scene.items[target], scene.items[index]
        self._changed()
        self._refresh_sources(keep_row=len(scene.items) - 1 - target)

    def _on_source_toggled(self, row: QListWidgetItem) -> None:
        if self._updating:
            return
        scene = self._scene()
        if scene is None:
            return
        index = len(scene.items) - 1 - self.source_list.row(row)
        self._set_item_visible(scene.items[index], row.checkState() == Qt.CheckState.Checked)
        self._changed()

    def _spin_key(self, item: SceneItem) -> tuple:
        """What Place's numbers were worked out from: the source's size and where and how big the leaf is."""
        return (item.source, self.source_sizes.get(item.source), item.x, item.y, item.scale, item.scale_y,
                item.crop, item.bounded and item.bounds_size)

    def _show_spin_values(self, item: SceneItem) -> None:
        """Fill Place (X and Y are the pin point), Bounds and Crop for the selected item."""
        size = self.source_sizes.get(item.source)
        known = bool(size and size[0] and size[1])
        w, h = item.drawn_size(size) if known else (0.0, 0.0)
        x, y = item.pin(size) if known else (item.x, item.y)
        values = {"x": x, "y": y, "w": w, "h": h, "rotation": item.rotation}
        self._spin_shown = self._spin_key(item)
        for key, box in self.spin.items():
            if box.hasFocus() and round(box.value(), box.decimals()) == round(float(values[key]), box.decimals()):
                continue  # the box you're typing in already says it: refilling it would move the cursor
            box.blockSignals(True)
            box.setValue(float(values[key]))
            box.blockSignals(False)
        for key in ("w", "h"):
            self.spin[key].setEnabled(bool(w and h))
        self.pin_grid.set_current(item.align)
        for axis, button in self.flip_buttons.items():
            button.blockSignals(True)
            button.setChecked(bool(getattr(item, axis)))
            button.blockSignals(False)
        self.bounds_grid.set_current(item.bounds_align)
        self.bounds_mode.blockSignals(True)
        self.bounds_mode.setCurrentIndex(max(0, self.bounds_mode.findData(item.bounds if item.bounded else "off")))
        self.bounds_mode.blockSignals(False)
        self.bounds_box.setVisible(item.bounded and item.bounds != "stretch")
        for side, box in self.crop_spin.items():
            box.blockSignals(True)
            if known:
                box.setMaximum(max(0, (size[0] if side in (0, 2) else size[1]) - 2))
            box.setValue(float(item.crop[side]))
            box.blockSignals(False)

    def _item_and_size(self):
        """The selected item and its source's size, or (None, None) while either is missing."""
        item = self._item()
        size = self.source_sizes.get(item.source) if item is not None else None
        if item is None or not size or not size[0] or not size[1]:
            return None, None
        return item, size

    def _after_place_edit(self, item: SceneItem) -> None:
        self._changed()
        self._updating = True
        self._show_spin_values(item)
        self._updating = False
        self._refresh_previews()

    def _on_transform_edited(self, key: str, value: float) -> None:
        if self._updating:
            return
        item = self._item()
        if item is None:
            return
        size = self.source_sizes.get(item.source)
        known = bool(size and size[0] and size[1])
        if key in ("x", "y"):
            if not known:
                setattr(item, key, value)
            else:
                x, y = item.pin(size)
                item.set_pin(size, value if key == "x" else x, value if key == "y" else y)
            self._changed()
            self._refresh_previews()
            return
        if key in ("w", "h"):
            if not known or value < 1:
                return
            pin = item.pin(size)
            if item.bounded:
                bw, bh = item.bounds_size
                if key == "w":
                    bh = bh * value / bw if self.keep_shape.isChecked() else bh
                    bw = value
                else:
                    bw = bw * value / bh if self.keep_shape.isChecked() else bw
                    bh = value
                item.bounds_size = (max(2.0, bw), max(2.0, bh))
            else:
                cw, ch = item.cropped_size(size)
                if not cw or not ch:
                    return
                sx, sy = item.scale, item.sy
                if key == "w":
                    new_sx = max(0.01, value / cw)
                    sy = sy * new_sx / sx if self.keep_shape.isChecked() else sy
                    sx = new_sx
                else:
                    new_sy = max(0.01, value / ch)
                    sx = sx * new_sy / sy if self.keep_shape.isChecked() else sx
                    sy = new_sy
                item.scale, item.scale_y = sx, (None if abs(sx - sy) < 1e-6 else sy)
            item.set_pin(size, *pin)  # it grows and shrinks around its pin point
            self._after_place_edit(item)
            return
        setattr(item, key, value)
        self._changed()
        self._refresh_previews()

    def _on_flip(self, axis: str, on: bool) -> None:
        """Place's Flip: mirrored left to right (flip_x) or upside down (flip_y), in place on the canvas."""
        if self._updating:
            return
        item = self._item()
        if item is None:
            return
        setattr(item, axis, bool(on))
        self._after_place_edit(item)

    def _on_pin_picked(self, field: str, align: str) -> None:
        """A new pin point (stays put on the canvas) or a new spot for the picture in its box."""
        item, size = self._item_and_size()
        if item is None:
            return
        if field == "align":
            item.set_align(size, align)
        else:
            item.bounds_align = align
        self._after_place_edit(item)

    def _on_bounds_mode(self) -> None:
        if self._updating:
            return
        item, size = self._item_and_size()
        if item is None:
            return
        mode = self.bounds_mode.currentData()
        pin = item.pin(size)
        if mode != "off" and not item.bounded:
            item.bounds_size = item.drawn_size(size)  # the box starts where it is now
        elif mode == "off" and item.bounded:
            sx, sy = item.picture_scale(size)  # keep the picture's size
            item.scale, item.scale_y = sx, (None if abs(sx - sy) < 1e-6 else sy)
        item.bounds = mode
        item.set_pin(size, *pin)
        self._after_place_edit(item)

    def _on_crop_edited(self, side: int, value: int) -> None:
        if self._updating:
            return
        item, size = self._item_and_size()
        if item is None:
            return
        crop = list(item.crop)
        crop[side] = value
        limit = size[0] if side in (0, 2) else size[1]
        other = 2 if side == 0 else 0 if side == 2 else 3 if side == 1 else 1
        crop[side] = min(value, max(0, limit - crop[other] - 2))
        pin = item.pin(size)
        item.crop = tuple(crop)
        item.set_pin(size, *pin)
        self._after_place_edit(item)
        self.prop_uncrop.setVisible(any(item.crop) and not self.collection.hugging(item))

    def _set_keep_shape(self, on: bool) -> None:
        QSettings().setValue("edit/keep_aspect", on)
        for preview in [*self.previews.values(), self.part_preview]:
            preview.keep_aspect = on

    def _on_name_edited(self) -> None:
        item = self._item()
        if item is None and not self._updating and self._scene() is not None:  # the open bloom's name
            scene, name = self._scene(), self.prop_name.text().strip()
            named = scene if scene.kind == "show" else self.collection.main_part(scene)
            if name and name != named.name:
                self._name_scene(scene, name)
            return
        if self._updating or item is None or not self.prop_name.text().strip() \
                or getattr(self, "_asking_same", False):
            return
        config = self.collection.source(item.source)
        if self.prop_name.text().strip() == config.name:
            return
        if self._same_sprig(config, self.prop_name.text()):
            return
        if self._name_one_sprig(config, self.prop_name.text()):
            return
        # a group's placement keeps the name it's given; a leaf gets one no other leaf has
        config.name = self.prop_name.text().strip() if config.kind == PART_KIND else \
            self._free_name(self.prop_name.text(), "leaf", config)
        if config.name != self.prop_name.text().strip():
            self.prop_name.setText(config.name)
        self._changed()
        self._refresh_sources(keep_row=self.source_list.currentRow())

    def _sprig_settings_leaf(self, config: SourceConfig, canvas_id: str) -> SourceConfig | None:
        """The one leaf a sprig holds on this canvas (a plugin's own sprig), whose settings its row's gear opens;
        None for a sprig of several things (its row's tool opens the sprig)."""
        part = self.collection.part_of(config)
        if part is None:
            return None
        layout = self.collection.shape_for(part, canvas_id)
        if layout is None:
            return None
        inner = [c for i in layout.items for c in self.collection.sources if c.id == i.source]
        own = [c for c in inner if not _settings_elsewhere(c)]  # (a clip's frame: the clip player's settings)
        if len(layout.items) != 1 and not (len(own) == 1 and len(inner) == len(layout.items)):
            return None
        one = own[0] if own else None
        return one if one is not None and one.kind != PART_KIND else None

    def _plugin_inside(self, config: SourceConfig | None, canvas_id: str) -> SourceConfig | None:
        """The leaf whose settings a sprig's Settings opens, or None for a group of several things. Besides the one leaf
        a sprig holds: a plugin beside the leaves it made for itself (Video Requests and its player, named in its
        settings), and either of them inside a sprig that holds just that sprig. (user 2026-12-31 "when i press
        settings for video request nothing pops up": its sprig opened in place instead.)"""
        seen: set[str] = set()
        while config is not None and config.kind == PART_KIND and config.id not in seen:
            seen.add(config.id)
            if (one := self._sprig_settings_leaf(config, canvas_id)) is not None:
                return one
            part = self.collection.part_of(config)
            layout = self.collection.shape_for(part, canvas_id) if part is not None else None
            if layout is None:
                return None
            inner = [c for i in layout.items for c in self.collection.sources if c.id == i.source]
            if len(layout.items) == 1 and len(inner) == 1:
                config = inner[0]
                continue
            for c in inner:
                made = {v for v in (c.settings or {}).values() if isinstance(v, str)}
                if _from_plugin(c) and len(inner) == len(layout.items) and all(
                        o.id in made for o in inner if o is not c):
                    return c
            return None
        return None

    def _settings_owner(self, config: SourceConfig) -> SourceConfig:
        """The leaf whose settings this one's are: itself, or for a leaf with none of its own that its plugin put
        in a sprig with another (Random Clip Player's frame, on top so a double-click picks it), that other leaf.
        (Lichen, Linux build 15: the clip player's settings opened empty, the frame's.)"""
        if not _settings_elsewhere(config):
            return config
        for part in self.collection.scenes:
            if part.kind != "part":
                continue
            for shape in self.collection.shapes(part):
                if any(i.source == config.id for i in shape.items):
                    others = [c for i in shape.items if i.source != config.id for c in self.collection.sources
                              if c.id == i.source and c.kind != PART_KIND and not _settings_elsewhere(c)]
                    if len(others) == 1:
                        return others[0]
        home = getattr(source_class(config.kind), "settings_in", "")  # (Petal 12-31) not beside it: the first one there is
        owner = next((c for c in self.collection.sources if home and c.kind == home), None)
        if home:
            log.info("settings: %s has none of its own, %s", config.kind,
                     f"its {home}'s open" if owner is not None else f"and there is no {home}")
        return owner or config

    def _edit_source_settings(self, config: SourceConfig | None = None) -> bool:
        """Double-click or Properties: the leaf's pop-up (config: another leaf's, such as the one inside a
        plugin's sprig). False when it was cancelled (or there was none). A pop-up in the flat leaf shape
        (leaf_shell) also saves the leaf's Name, and Shape and Backdrop as its Frame and Backdrop filters."""
        from sprigcast.app import leaf_shell

        try:
            saved = self._edit_leaf_now(config)
            got, leaf = leaf_shell.take(), leaf_shell._editing
        finally:
            leaf_shell.editing(None)
        if got and leaf is not None and leaf_shell.apply(leaf, got):
            self._changed()
            self._refresh_all()
            saved = True
        return saved

    def _edit_leaf_now(self, config: SourceConfig | None = None) -> bool:
        if not isinstance(config, SourceConfig):  # a button's clicked(bool) or a menu's triggered(bool)
            config = None
        if config is None:
            item = self._item()
            if item is None:
                return False
            config = self.collection.source(item.source)
        if config.kind == PART_KIND:
            # a plugin's own sprig (one leaf): its settings, like its row's gear (Dew, 0.6 test build 4: Source
            # Settings on Alerts in a bloom opened the sprig the first time)
            scene = self._scene()
            inner = self._plugin_inside(config, scene.canvas) if scene is not None else None
            if inner is None:
                log.info("settings: %s is a group of things, so it opens in place, with no pop-up", config.id)
                self._open_part_item()
                return False
            config = inner
        config = self._settings_owner(config)
        if self._is_sound_file(config):  # (user 2026-12-19) a sound file has one settings window: its Sound one
            self._open_sound_pop(config.id)
            return False
        blank = config.settings.get("blank") and next((k for k, v in BLANK_NAMES.items() if config.name == k), None)
        before = dict(config.settings)
        from sprigcast.app import leaf_shell

        leaf_shell.editing(config)  # its pop-up reads the Name and filters from it
        if config.kind == "app_audio":
            self._pick_app_sound_apps(config.id)
            return False
        if config.kind in ("color", "image"):
            # Its colour or file, and another one in some blooms (Color / File per bloom).
            from sprigcast.app.by_bloom import PictureCard, bloom_list
            from sprigcast.app.color_leaf import ColorCard

            card = ColorCard if config.kind == "color" else PictureCard
            dialog = card(config.settings, bloom_list(self.collection), self)
            if not modal(dialog):
                return False
            changes = dialog.values()
            if config.kind == "image" and not changes.get("path"):
                return False
            config.settings = {**config.settings, **changes}
            scene = self._scene()
            if (config.kind == "image" and not str(before.get("path", "") or "").strip() and scene is not None
                    and any(i.source == config.id for i in scene.items)):
                # its first picture: placed by that picture's size, on every canvas it went on
                self._start_sizes[config.id] = [s.id for s in self.collection.shapes(scene)
                                                if any(i.source == config.id for i in s.items)] \
                    if scene.kind == "part" else [scene.id]
        elif config.kind == "display_capture":
            changes = self._display_dialog(config.settings)
            if changes is None:
                return False
            if config.name == f"Monitor {config.settings.get('monitor', 1)}":  # a name you chose stays
                config.name = f"Monitor {changes['monitor']}"
            config.settings = {**config.settings, **changes}
        elif config.kind == "camera":
            settings = self._camera_dialog(config.settings, config.id)
            if settings is None:
                return False
            old = str(config.settings.get("name", ""))
            was = self.source_sizes.get(config.id) or (int(config.settings.get("width", 1280)),
                                                       int(config.settings.get("height", 720)))
            config.settings = settings
            if "width" in settings and "height" in settings and settings.get("capture_mode") != "custom":
                from sprigcast.sources.camera import keep_leaf_boxes

                # a new Size keeps each leaf's box: the game no longer comes out twice the canvas (Mike, 12-16)
                keep_leaf_boxes(self.collection, config.id, was, (int(settings["width"]), int(settings["height"])))
            if config.name in (old, short_name(old, "Camera")):  # a name you chose stays
                config.name = short_name(settings["name"], "Camera")
        elif config.kind == "game_capture":
            from sprigcast.app.game_dialog import GameCaptureDialog
            from sprigcast.core.capture_sound import APP, capture_sound, follow_capture, set_capture_sound

            grab = self._draft_grab("game_capture", config.id)
            dialog = GameCaptureDialog(config.settings, list_windows(), capture_sound(self.collection, config.id)
                                       is not None, self, list_windows=list_windows, grab=grab)
            try:
                if not modal(dialog):
                    return False
            finally:
                if grab is not None:
                    grab.stop()
            changes, sound = dialog.values()
            config.settings = {**config.settings, **changes}
            if sound != (capture_sound(self.collection, config.id) is not None):
                set_capture_sound(self.collection, config, APP if sound else None)
            follow_capture(self.collection, config)
            self._refresh_audio()
        elif config.kind in ("audio_input", "audio_output"):
            # Pick the device, as + Add did (user 2026-11-20: double-click said "no settings to edit").
            old = str(config.settings.get("device", "default") or "default")
            device = self._pick_audio_device(config.kind, old, config.name, "Save")
            if device is None or device == old:
                return False
            if sound_name_is_ours(config.name, config.kind, old):  # a name you chose stays
                config.name = sound_name(config.kind, device)
            config.settings = {**config.settings, "device": device}
            self._refresh_audio()
        elif config.kind == "window_capture":
            from sprigcast.core.capture_sound import APP, capture_sound, follow_capture, set_capture_sound

            had_sound = capture_sound(self.collection, config.id) is not None
            picked = self._window_dialog(config.settings, had_sound)
            if picked is None:
                return False
            changes, sound = picked
            old = window_name(str(config.settings.get("title", "")), str(config.settings.get("process", "")))
            old_title = str(config.settings.get("title", ""))
            config.settings = {**config.settings, **changes}
            if config.name in (old, old_title, old_title[:37] + "…"):  # a name you chose stays
                config.name = window_name(str(changes["title"]), str(changes["process"]))
            if sound != had_sound:
                set_capture_sound(self.collection, config, APP if sound else None)
            follow_capture(self.collection, config)  # its own app sound follows the new window
            self._refresh_audio()
        else:
            leaf_grab = None  # a pop-up's view of the leaf as saved (let go when it closes)
            canvas_draft = None  # a plugin's choices shown on the canvas before Save
            cls = source_class(config.kind)
            defaults = getattr(cls, "defaults", None) if cls is not None else None
            if not defaults:
                msgbox.information(self, tr("SprigCast"), tr("{kind} sources have no settings to edit.", kind=repr(config.kind)))
                return False
            if config.kind == "browser" and config.settings.get("phone"):
                from sprigcast.app.phone_camera import PhoneDialog, sync

                sync(self.collection)  # its page is ready before the code is shown
                engine = getattr(self, "engine", None)
                grab = None
                if engine is not None:
                    from sprigcast.app.filters_dialog import EngineGrab

                    grab = EngineGrab(engine, self.collection)  # what SprigCast shows of it, live
                dialog = PhoneDialog(config.settings, self, source_id=config.id, grab=grab)
            elif config.kind == "android_screen":
                from sprigcast.app.android_screen_dialog import AndroidScreenDialog

                if getattr(self, "engine", None) is not None:
                    from sprigcast.app.source_preview import LeafGrab

                    leaf_grab = LeafGrab(self, config.id)  # the phone's picture as SprigCast has it now
                dialog = AndroidScreenDialog(config.settings, self, grab=leaf_grab)
            elif config.kind == "browser":
                from sprigcast.app.web_page_dialog import WebPageDialog

                host = self.browser_host
                # (user 2026-12-09) Browser is Web Pages now: a leaf still on the old default name says Web Page
                dialog = WebPageDialog("Web Page" if config.name == "Browser" else config.name, config.settings, self,
                                       on_reload=(lambda: host.reload(config.id)) if host else None,
                                       on_interact=(lambda card: self._interact(config.id, card)) if host else None,
                                       canvas=self._canvas_size_now())
            elif config.kind == "media":
                from sprigcast.app.media_dialog import MediaDialog

                from sprigcast.app.by_bloom import bloom_list

                dialog = MediaDialog(config.name, config.settings, self, only=config.settings.get("only"),
                                     blooms=bloom_list(self.collection), hotkey=self._media_key(config.id),
                                     sound_blooms=self._sound_bloom_choices(),
                                     on_media=lambda what, sid=config.id: self.media_control(sid, what))
            elif config.kind == "text":
                from sprigcast.app.text_leaf_dialog import TextLeafDialog

                dialog = TextLeafDialog(config.name, config.settings, self)
            elif config.kind == "pngtuber":
                dialog = self._pngtuber_dialog(config.name, config.settings, config.id)
            elif config.kind == "chat":  # (V1 mockups 49, 50) Settings | Style
                from sprigcast.app.leaf_pops import ChatBoxDialog

                dialog = ChatBoxDialog(config.name, config.settings, self)
            else:
                leaf_grab = self._form_grab(cls, config.kind)  # its live Preview card: a sample, or a draft beside it
                more = {"grab": leaf_grab} if leaf_grab is not None else {}
                from sprigcast.app.transition_card import placements

                # (user 2026-12-09) a plugin's own page picks how its leaf shows and hides (every placement)
                from sprigcast.app.settings_dialog import _store_plugin

                if _store_plugin(cls):
                    more["transitions"] = placements(self.collection, config.id)
                dialog = SettingsDialog(config.name, defaults, config.settings, self, cls=cls,
                                        collection=self.collection, **more)
                if _store_plugin(cls):  # its leaf on the canvas shows the choices as they're made
                    from sprigcast.app.source_preview import CanvasDraft

                    canvas_draft = CanvasDraft(self, config, dialog)
            saved = False
            try:
                saved = bool(modal(dialog))
                if not saved:
                    return False
            finally:
                if leaf_grab is not None:
                    leaf_grab.stop()
                if canvas_draft is not None:
                    canvas_draft.stop(saved)
            old_auto = _name_from(config.settings, config.name, config.kind)
            # volume, mute... aren't in the form; untouched boxes the leaf never had stay out (Dew, PC 0.7-3)
            config.settings = (dialog.to_save(config.settings) if hasattr(dialog, "to_save")
                               else {**config.settings, **dialog.values()})
            if canvas_draft is not None:
                config.settings.update(dialog.canvas_pick())  # the alert the canvas shows: the one just worked on
            self._keep_media_key(config.id, dialog)
            self._keep_alert_keys(dialog)
            if getattr(dialog, "transitions", None) is not None:
                dialog.transitions.apply()  # on the placements; saved with the garden below
            if config.kind == "chat":
                self.collection.fit_tickers()  # Bottom Ticker picked: full width, slim, right away
            if config.name == old_auto:  # the name followed the text, so keep it following
                config.name = _name_from(config.settings, config.name, config.kind)
        if blank and config.settings != before:
            self._name_after_pick(config, blank)
            if config.kind == "camera":  # a capture card picked from + Add brings its own sound, as Add camera does
                self._pair_capture_card_sound(config)
        self._changed()
        if config.kind == "android_screen" and config.settings.get("sound", True) != before.get("sound", True):
            self._refresh_audio_soon()  # Phone sound switched: listed in Sound or not
        if config.kind == "browser" and _page_sound_listed(config.settings) != _page_sound_listed(before):
            self._refresh_audio_soon()  # Sound in SprigCast or Silent switched: its strip comes or goes now
        if config.kind == "android_screen" and config.settings.get("fill", True) != before.get("fill", True):
            fill = bool(config.settings.get("fill", True))
            shape = self.__dict__.get("_phone_shapes", {}).get(config.id)
            if shape and self.collection.fit_places(config.id, shape, fill=fill):
                self._changed()
        self._refresh_sources(keep_row=self.source_list.currentRow())
        return True

    # Recording -----------------------------------------------------------------

    def _default_recordings_folder(self) -> str:
        videos = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
        return str(Path(videos or Path.home()) / "SprigCast")

    def _ready_live_cheer(self) -> None:
        """Build the "You're live!" card (and read its two sloth pictures on a worker) while nothing is happening,
        so pressing Go Live never waits on it: on a 4 GB E2 it held the window 723 ms (Mike's build 19 log)."""
        from sprigcast.app import empty

        if getattr(self, "live_cheer", None) is None:
            self.live_cheer = empty.LiveCheer(self.live_stage)
        for name in ("live", "ending"):
            empty._read_later(name)

    def _cheer_live(self) -> None:
        """A few seconds of "You're live!" over the Live screen, naming where it goes."""
        if self.streaming is None:  # asked a moment after the stream started; it ended already
            return
        self._ready_live_cheer()
        names = [st.name for _, st in self.streaming.streamers] if self.streaming is not None else []
        self.live_cheer.cheer(", ".join(dict.fromkeys(names)))

    def _cheer_goodbye(self, seconds: int) -> None:
        """A few seconds of "Nice stream!" with the goodnight sloth when a stream ends."""
        self._ready_live_cheer()
        length = f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}" if seconds >= 3600 \
            else f"{seconds // 60}:{seconds % 60:02d}"
        self.live_cheer.goodbye(f"Live for {length}")

    def _sizes_that_can_be_soft(self) -> dict[str, tuple[int, int]]:
        """Leaf sizes for the "picture leaves" log line, leaving out sharp leaves (text, Countdown and other cards):
        their size is a layout box, and they draw as many pixels as they're shown at, so a Countdown made bigger
        stays crisp. The owner's build 19 log called a 2x Countdown "soft" (Dew's deep dive, 12-19)."""
        from sprigcast.core.source import source_class

        kinds = {s.id: s.kind for s in self.collection.sources}
        sharp: dict[str, bool] = {}

        def is_sharp(kind: str | None) -> bool:
            if kind not in sharp:
                try:
                    sharp[kind] = bool(getattr(source_class(kind), "sharp", False)) if kind else False
                except Exception:  # noqa: BLE001 - an unknown kind is judged like a picture
                    sharp[kind] = False
            return sharp[kind]

        return {sid: size for sid, size in self.source_sizes.items() if not is_sharp(kinds.get(sid))}

    def _say(self, text: str) -> None:
        """A short note in the status bar, drawn now (the next step may keep the UI busy a moment)."""
        self.statusBar().showMessage(tr(text), 6000)
        self.statusBar().repaint()

    def _recordings_folder(self) -> Path:
        return Path(self.collection.recording.folder or self._default_recordings_folder())

    def _clips_folder(self) -> Path:
        """Settings → Recording → Clips' own folder, else the recordings folder's Clips."""
        own = (self.collection.recording.clips_folder or "").strip()
        return Path(own) if own else self._recordings_folder() / "Clips"

    def _screenshot(self, shapes: list[str] | None = None, width: int | None = None, save: bool = True,
                    as_data: bool = False, background: bool = False) -> list[dict]:
        """A PNG of what's on air in each shape (or just shapes), in the recordings folder's Screenshots.

        background (the buttons and hotkey): grab and save on a worker and return [] at once; the note and
        the plugins' screenshot hook follow when the files are written."""
        from sprigcast.app import screenshot

        ids = [c.id for c in self.collection.canvases if c.enabled and (not shapes or c.id in shapes)]
        folder = self._recordings_folder() / "Screenshots" if save else None
        # Plugins get ready first (Snap freezes the screen, so the picture is the moment it holds on stream).
        afters = plugin_hooks.screenshot_starting(self.api, ids) if save else []
        if background and save and not as_data:
            screenshot.take_in_background(self.engine, ids, folder, width,
                                          lambda shots, images: self._screenshot_saved(shots, images, folder, afters))
            return []
        from sprigcast.core import workers

        images: dict = {}
        try:
            # Grabbed and made into PNGs on a worker, the window drawing and answering meanwhile: the Control
            # API's screenshots (Streamer.bot, Stream Deck) waited for a frame and encoded on the window's thread
            # (54 ms+ on the PC while live, 2026-11-18).
            shots = workers.wait_answering(screenshot.take, self.engine, ids, folder, width, as_data, images)
        except Exception:
            plugin_hooks.screenshot_done(afters, [])
            raise
        if save:
            self._screenshot_saved(shots, images, folder, afters)
        return shots

    def _source_screenshot(self, source_id: str, name: str, width: int | None = None, save: bool = True,
                           as_data: bool = False) -> dict | None:
        """A PNG of one source or sprig drawn on its own (apps: screenshot.take with source or bloom)."""
        from sprigcast.app import screenshot

        from sprigcast.core import workers

        folder = self._recordings_folder() / "Screenshots" if save else None
        shot = workers.wait_answering(screenshot.take_one, self.engine, source_id, name, folder, width, as_data)
        if shot is not None and save:
            self._saved_note(tr("Screenshot saved"), file=shot["path"])
            self._tidy_saves()
        return shot

    def _bloom_shot_for_apps(self, scene_id: str, name: str, width: int | None = None, save: bool = True,
                             as_data: bool = False) -> dict | None:
        """A PNG of a bloom that isn't on air, on its own canvas (apps: screenshot.take with bloom). Nothing on
        air changes; its sources wake for the moment it takes (see screenshot.grab_scene)."""
        from sprigcast.app import screenshot
        from sprigcast.core import workers

        scene = next((sc for sc in self.collection.scenes if sc.id == scene_id), None)
        if scene is None:
            return None
        folder = self._recordings_folder() / "Screenshots" if save else None
        shot = workers.wait_answering(screenshot.take_scene, self.engine, scene, name, folder, width, as_data)
        if shot is not None and save:
            self._saved_note(tr("Screenshot saved"), file=shot["path"])
            self._tidy_saves()
        return shot

    # For the Control API (control/native.Later): the picture is made on a worker and handed back later; the
    # window's thread never waits for it (waiting there, events still handled, left the window not answering for
    # 514 ms on the PC, 2026-11-20).

    def _screenshot_later(self, shapes: list[str] | None, width: int | None, save: bool, as_data: bool):
        from functools import partial

        from sprigcast.app import screenshot
        from sprigcast.control.native import Later

        ids = [c.id for c in self.collection.canvases if c.enabled and (not shapes or c.id in shapes)]
        folder = self._recordings_folder() / "Screenshots" if save else None
        afters = plugin_hooks.screenshot_starting(self.api, ids) if save else []
        images: dict = {}

        def then(future):
            try:
                shots = future.result()
            except Exception:
                plugin_hooks.screenshot_done(afters, [])
                raise
            if save:
                self._screenshot_saved(shots, images, folder, afters)
            return shots

        return Later(partial(screenshot.take, self.engine, ids, folder, width, as_data, images), then)

    def _source_shot_later(self, source_id: str, name: str, width: int | None, save: bool, as_data: bool):
        from functools import partial

        from sprigcast.app import screenshot
        from sprigcast.control.native import Later

        folder = self._recordings_folder() / "Screenshots" if save else None

        def then(future):
            shot = future.result()
            if shot is not None and save:
                self._saved_note(tr("Screenshot saved"), file=shot["path"])
                self._tidy_saves()
            return shot

        return Later(partial(screenshot.take_one, self.engine, source_id, name, folder, width, as_data), then)

    def _phone_thumb_later(self, source_id: str, max_side: int):
        """phone.thumb: a small JPEG of a Phone leaf, made on a worker."""
        from functools import partial

        from sprigcast.app import screenshot
        from sprigcast.control.native import Later

        return Later(partial(screenshot.thumb, self.engine, source_id, max_side), lambda future: future.result())

    def _bloom_shots_later(self, scene_ids: list[str], name: str, width: int | None, save: bool, as_data: bool):
        """Blooms off air (each shape of one bloom), pictured together: one wait for their sources to wake."""
        from functools import partial

        from sprigcast.app import screenshot
        from sprigcast.control.native import Later

        scenes = [next((sc for sc in self.collection.scenes if sc.id == sid), None) for sid in scene_ids]
        folder = self._recordings_folder() / "Screenshots" if save else None

        def then(future):
            shots = future.result()
            saved = next((shot for shot in shots if shot is not None and shot.get("path")), None)
            if saved is not None:
                self._saved_note(tr("Screenshot saved"), file=saved["path"])
                self._tidy_saves()
            return shots

        return Later(partial(screenshot.take_scenes, self.engine, scenes, name, folder, width, as_data), then)

    def _screenshot_saved(self, shots: list[dict], images: dict, folder, afters=()) -> None:
        try:
            self._say((tr("Screenshot saved to {folder}", folder=folder) if shots else tr("Couldn't take a screenshot: nothing is drawing.")))
            if shots:
                first = shots[0].get("path")  # (user 2026-12-09) Show in Explorer picks it
                self._saved_note(tr("Screenshot saved") if len(shots) == 1 else tr("{count} screenshots saved", count=len(shots)),
                                 self._shot_folder(shots, folder), file=first or None)
            self._tidy_saves()
            if shots:  # plugins such as Snap show it off
                plugin_hooks.screenshot_taken(self.api, [{**s, "image": images.get(s["shape"])} for s in shots])
        finally:
            plugin_hooks.screenshot_done(afters, shots)  # Snap lets the screen go if nothing prints

    def _saved_note(self, title: str, folder=None, **more) -> None:
        """A clear "saved" note over the window for a few seconds: file= a file just saved (Show in Explorer, Open)."""
        note = getattr(self, "saved_note", None)
        if note is None:
            from sprigcast.app.empty import SavedNote

            note = self.saved_note = SavedNote(self)
        note.say(title, folder, **more)

    def _warn_note(self, text: str, ms: int) -> None:
        """A heads-up as a note over the window (the status bar cut long ones off): its first part as the
        title ("Your PC is busy (CPU 92%)"), the rest under it."""
        cut = max(text.find("): "), text.find("). "))
        title, detail = (text[:cut + 1], text[cut + 3:]) if cut > 0 else (text, "")
        self._saved_note(tr(title), detail=detail, kind="warn", ms=ms)

    def _needed_plugins_note(self) -> None:
        """Once at start: a note naming the store plugins the garden's leaves and effects wait on. A PNGtuber
        failed to start 30 times on the PC with nothing saying its plugin was missing (row 132, 2026-11-29)."""
        from sprigcast import plugin_store

        try:
            plugins = plugin_store.needed(self.collection, getattr(self, "plugins_dir", None))
        except Exception:  # noqa: BLE001 - a heads-up, never in the way of starting
            log.exception("plugin store: couldn't work out which plugins the garden needs")
            return
        if not plugins:
            return
        for plugin, names in plugins:
            log.warning("plugin store: %s waits on the %s plugin, not added on this PC", ", ".join(names), plugin.id)
        titles = ", ".join(plugin.name for plugin, _names in plugins)
        self._saved_note(tr("Add {value} for your sprigs to work", value=titles),
                         detail=tr("Tools › Plugins › Store"), kind="warn", ms=12000)

    def _plugin_updates(self) -> None:
        """Say which store plugins updated ("Death count updated" + what's new), and put in updates held while
        live or recording (Tools → Plugins → Store). Waits while on air, checking every few seconds."""
        from sprigcast import plugin_store

        if not plugin_store.updated_at_start and not plugin_store.waiting:
            return
        if self.streaming is not None or self.recording is not None:
            QTimer.singleShot(5000, self._plugin_updates)
            return
        done = list(plugin_store.updated_at_start)
        plugin_store.updated_at_start.clear()
        held = list(plugin_store.waiting.values())
        plugin_store.waiting.clear()
        for plugin in held:
            if self.plugins_dir is None:
                break
            try:
                error = plugin_store.install(self.plugins_dir, plugin, self.plugin_report)
            except OSError as exc:
                error = str(exc)
            if error is None:
                done.append(plugin.id)
            else:
                log.warning("plugin store: held update of %s failed: %s", plugin.id, error)
        if held:
            self._fill_more_menu()
            self._send_whole()
        note = plugin_store.update_note(done)
        if note is not None:
            self._saved_note(note[0], detail=note[1], link="Plugins", on_click=lambda: self.open_plugin_store(),
                             ms=8000)

    @staticmethod
    def _shot_folder(shots: list[dict], folder):
        """The folder the first screenshot landed in (a dated one under Screenshots)."""
        path = shots[0].get("path")
        return Path(path).parent if path else folder

    def _tidy_saves(self) -> None:
        """Settings → Recording → Space: keep only the newest screenshots and clips, if asked."""
        from sprigcast.output import storage

        rec, root = self.collection.recording, self._recordings_folder()
        storage.keep_newest(root / "Screenshots", rec.keep_screenshots, storage.SCREENSHOT_TYPES)
        own = bool((rec.clips_folder or "").strip())  # a folder you picked: only SprigCast's day folders in it
        storage.keep_newest(self._clips_folder(), rec.keep_clips, storage.CLIP_TYPES, days_only=own)

    def _open_recordings_folder(self) -> None:
        folder = self._recordings_folder()
        folder.mkdir(parents=True, exist_ok=True)
        open_folder(folder)

    def _record_menu(self, pos) -> None:
        """(Petal's Build pop-ups s16) Right-click Record: record now or your screen, save a replay, the last
        recording and what to do with it, the folder and the settings."""
        from sprigcast.app import record_menu
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self)
        menu.setMinimumWidth(330)
        record_menu.fill(self, menu)
        button = self.live_side.record
        at = button.mapToGlobal(button.rect().bottomLeft())
        # (Petal) under the button, but never touching the window's right edge
        right = self.mapToGlobal(self.rect().topRight()).x() - 8
        wide = max(menu.sizeHint().width(), menu.minimumWidth())
        at.setX(min(at.x(), right - wide))
        menu.exec(at)
        menu.deleteLater()

    def _on_record_clicked(self) -> None:
        if self.recording is not None and confirm_enabled(CONFIRM_RECORDING):
            if not msgbox.confirm(self, "Stop Recording?", "What's recorded so far is saved.", "Stop",
                                  "Keep Recording", log_as="Stop recording?"):
                return
        self._toggle_recording()

    def _toggle_recording(self) -> None:
        log.info("recording: %s asked (%s)", "start" if self.recording is None else "stop", self._from())
        if self.recording is None:
            self._start_recording()
        else:
            self._stop_recording()

    def _remind_pending_video(self, what: str) -> None:
        """A canvas size or frame rate picked in Optimize or Settings starts at the next start of SprigCast. A
        recording or stream begun before that still uses the old, heavier one: say so (a light PC recorded at
        1920x1080, 60 a second right after Optimize had picked 30, and lost most of its frames; sim PC,
        2026-11-28)."""
        from sprigcast.app.settings_window import pending_video

        if not pending_video():
            return
        log.info("%s started with canvas changes still waiting for a restart", what)
        self._warn_note(f"Your new canvas settings start after a restart (this {what} uses the old ones). Stop, "
                        "then restart SprigCast from Settings to use them.", 15000)

    def _record_path_name(self) -> str:
        try:
            return self.gardens.shelf.path().name
        except Exception:
            return ""

    def _tick_a_canvas_to_record(self) -> bool:
        """Record pressed with no canvas ticked on this path (the user, 0.7 test build 3: Main had none ticked since a
        Settings save a week before, and the pop-up had only OK). Names the path, and records a canvas with one
        press or opens Recording Settings. True when a canvas was ticked here and recording can go on."""
        shown = [c for c in self.collection.canvases if c.enabled]
        path = self._record_path_name()
        text = (tr("The {path} path has no canvas ticked for recording. Tick one now, or pick in Recording "
                   "Settings.", path=path) if path else
                tr("No canvas is ticked for recording. Tick one now, or pick in Recording Settings."))
        box = msgbox.MessageCard(tt("Nothing to Record"), text, self, "warn")
        cancel = box.add_button(tr("Cancel"))
        settings_button = box.add_button(tt("Recording Settings…"))
        # the first canvas (the main one) is the go button, at the right; the others sit before it
        picks = {box.add_button(tt("Record {canvas}", canvas=tt(c.id.capitalize())), primary=(c is shown[0])): c
                 for c in [*shown[1:], *shown[:1]]}
        cancel.setFocus()
        modal(box)
        if box.clicked in picks:
            canvas = picks[box.clicked]
            self.collection.recording.canvases = [canvas.id]
            log.info("recording: %s ticked to record from the Nothing to Record card", canvas.id)
            self._changed()
            return True
        if box.clicked is settings_button:
            # straight to the tab with the Record row (Dew: it opened on Where and the user had to hunt)
            QTimer.singleShot(0, self, lambda: self._open_settings("Recording/What to Record"))
        return False

    def _start_recording(self, remote: bool = False, force: bool = False) -> dict:
        """Start recording. From an app (remote) nothing waits on a pop-up: a problem or the low-space warning
        comes back in the answer ({"problem"} / {"warnings"}), and force records anyway."""
        self._wait_for_stopped_recording()
        settings = self.collection.recording
        if settings.sound_only != "off":
            return self._start_sound_recording(remote)
        canvases = [c for c in self.collection.canvases if c.enabled and c.id in settings.canvases]
        if not canvases:
            if remote or not self._tick_a_canvas_to_record():
                log.info("recording: not started: no canvas is ticked to record on this path (%s)",
                         ", ".join(settings.canvases) or "none ticked")
                return {"problem": "Tick at least one canvas to record."}
            canvases = [c for c in self.collection.canvases if c.enabled and c.id in settings.canvases]
        from sprigcast.output import storage

        # Room on the drive for every file this recording writes (each canvas, twice with source record).
        from sprigcast.output.source_record import iso_kbps, recorded_leaves, source_size

        kbps = (settings.bitrate_kbps + settings.encoder.audio_kbps) * len(canvases) + sum(
            iso_kbps(*source_size(self.engine, leaf)) for leaf in recorded_leaves(self.collection))
        self._space_watch = storage.SpaceWatch(self._recordings_folder(), kbps)
        space = self._space_watch.check()
        warnings: list[str] = []
        if space and (self._space_watch.left or 0) < 1:
            if remote:
                warnings = [space]
                if not force:
                    return {"warnings": warnings}
            else:
                answer = msgbox.question(self, tr("SprigCast"), tr("{space}\n\nRecord anyway?", space=space))
                if answer != QMessageBox.StandardButton.Yes:
                    return {"problem": "Canceled."}
        self._say(tr("Starting the recording…"))
        self._set_encoder_tracks()
        self._wake_up()
        try:
            borrowed = None
            if settings.same_as_stream and self.streaming is not None and hasattr(self.streaming, "encoders_by_canvas"):
                live = getattr(self.streaming, "clip_encoders", self.streaming.encoders_by_canvas)
                if os.environ.get("SPRIGCAST_OWN_RECORDING_ENCODER"):
                    live = self.streaming.encoders_by_canvas  # Twitch's qualities left out, as before
                kept = settings.track_ids()  # tracks picked after going live aren't there: its own encoder then
                borrowed = {cid: enc for cid, enc in live().items()
                            if all(t in getattr(enc, "tracks", ()) for t in kept)}
            from sprigcast.audio.mixer import is_music_mode

            encoder = settings.encoder
            if encoder.audio_kbps < MUSIC_KBPS and any(is_music_mode(s) for s in self.collection.sources):
                encoder = encoder.model_copy(update={"audio_kbps": MUSIC_KBPS})  # Music Mode: 320 kbps sound
            self.recording = SharedRecording.start(
                self.encoders, canvases, self._recordings_folder(), settings.bitrate_kbps, settings.container,
                encoder=encoder, short_side=settings.short_side, stream_encoders=borrowed,
                split_seconds=settings.split_minutes * 60, split_bytes=int(settings.split_gb * 1e9),
            )
        except Exception as exc:
            self.recording = None
            if not remote:
                msgbox.critical(self, tr("SprigCast"), tr("Could not start recording:\n{exc}", exc=exc))
            return {"problem": f"Could not start recording: {exc}"}
        plugin_hooks.output_changed("record", getattr(self.recording, "started_at", time.monotonic()), self.recording)
        self._start_source_record()
        if getattr(self, "updater", None) is not None:
            self.updater.on_air()
        log.info("recording started (%s): %s, %s", "from an app" if remote else self._from(), ", ".join(c.id for c in canvases),
                 recording_start_words(self.recording, settings))
        self._chapters_marked = 0
        self._start_mic_files()
        self.live_side.set_recording(True)
        self._refresh_recording_status()
        if space:
            log.warning("recording: %s", space)
            self.statusBar().showMessage(tr(space), 20000)
        self._remind_pending_video("recording")
        return {"started": True, "warnings": warnings}

    def _start_mic_files(self) -> None:
        """P2: each mic as its own WAV beside the recording, when Settings asks for it."""
        self._mic_files = None
        if not self.collection.recording.mic_files or self.recording is None:
            return
        from sprigcast.output.sound_record import MicFiles

        try:
            first = Path(self.recording.paths[0])
            self._mic_files = MicFiles.start(self.collection.sources, first.parent, first.stem)
        except Exception:  # noqa: BLE001 (the recording itself goes on)
            log.exception("mic files didn't start")

    def _start_sound_recording(self, remote: bool = False) -> dict:
        """Sound only (P1): the stream's sound to WAV, FLAC or MP3, no picture and no video encoder."""
        from sprigcast.output.sound_record import SoundRecording

        settings = self.collection.recording
        self._say(tr("Starting the recording…"))
        self._wake_up()
        try:
            self.recording = SoundRecording.start(self.engine.mixer, self._recordings_folder(), settings.sound_only)
        except Exception as exc:
            self.recording = None
            if not remote:
                msgbox.critical(self, tr("SprigCast"), tr("Could not start recording:\n{exc}", exc=exc))
            return {"problem": f"Could not start recording: {exc}"}
        from sprigcast.output import storage

        self._space_watch = storage.SpaceWatch(self._recordings_folder(), 1411 if settings.sound_only == "wav" else 320)
        plugin_hooks.output_changed("record", self.recording.started_at, self.recording)
        if getattr(self, "updater", None) is not None:
            self.updater.on_air()
        log.info("recording started (%s): sound only, %s", "from an app" if remote else self._from(),
                 settings.sound_only.upper())
        self._chapters_marked = 0
        self._start_mic_files()
        self.live_side.set_recording(True)
        self._refresh_recording_status()
        return {"started": True, "warnings": []}

    # Replay buffer ---------------------------------------------------------------------

    def _start_source_record(self) -> None:
        """Leaf Record: next to the recording, a file of each leaf that has one (output/source_record.py)."""
        from sprigcast.output.source_record import SourceRecording, WithSourceRecord, recorded_leaves

        if not recorded_leaves(self.collection) or self.recording is None:
            return
        settings = self.collection.recording
        try:
            extra = SourceRecording.start(self.engine, self.collection, self._recordings_folder(),
                                          encoder=settings.encoder, container=settings.container)
        except Exception as exc:
            log.exception("leaf record failed to start")
            self.statusBar().showMessage(tr("Recording, but Sprig Record could not start: {exc}", exc=exc), 10000)
            return
        if extra.skipped:
            self.statusBar().showMessage(tr("Sprig Record: {names} not recorded on their own (this PC keeps it to "
                                            "{count} at once).", names=", ".join(extra.skipped),
                                            count=len(extra.files) or 1), 10000)
        if extra.files:
            self.recording = WithSourceRecord(self.recording, extra)

    def _shed_leaf_records(self, session) -> None:
        """Leaf Record files stop first when the recording or stream loses frames (said once, as a note)."""
        streaming = self.streaming
        names, why = session.shed(int(getattr(streaming, "dropped", 0) or 0) if streaming is not None else None)
        if names:
            self._warn_note(tr("Sprig Record stopped for {names}: {why}, so they were let go first to keep "
                               "the recording and stream smooth.", names=", ".join(names), why=tr(why)), 12000)

    def _clip_key(self) -> tuple:
        """What clips are started with; a change while they're ready starts them again."""
        rec = self.collection.recording
        return (rec.replay_seconds, rec.clip_shapes, tuple(rec.audio_tracks), tuple(rec.clip_tracks),
                tuple(self.collection.audio.track_names),
                rec.clips_folder)

    def _set_encoder_tracks(self) -> None:
        """New encoders carry the sound tracks recordings keep (Tools → Sound), named as set there."""
        from sprigcast.core.scene import AUDIO_TRACKS

        self.encoders.recording_tracks = self.collection.recording.track_ids()
        self.encoders.clip_tracks = self.collection.recording.clip_track_ids()
        audio = self.collection.audio
        self.encoders.track_titles = {t: audio.track_name(i) for i, t in enumerate(AUDIO_TRACKS, 1)}

    def _clip_canvases(self) -> list:
        """The canvases a clip saves: Settings → Recording → Clips picks horizontal, vertical or both."""
        shapes = self.collection.recording.clip_shapes
        enabled = [c for c in self.collection.canvases if c.enabled]
        if shapes == "both":
            return enabled
        wanted = [c for c in enabled if (c.width >= c.height) == (shapes == "horizontal")]
        return wanted or enabled[:1]

    def _restart_clips_if_changed(self, before: tuple) -> None:
        """Clip length, shapes or folder changed in Settings while clips are ready: start again with the new ones."""
        if self.replay is not None and before != self._clip_key():
            began = time.monotonic()
            self._toggle_replay(False)
            self._toggle_replay(True)
            held = (time.monotonic() - began) * 1000
            if held >= 100:
                log.info("clips restarted for new settings or a new path: held the window %d ms", held)

    def _toggle_replay(self, on: bool) -> None:
        from sprigcast.app import features

        if on and self.replay is None and not features.on("clips"):
            self.statusBar().showMessage(tr(features.OFF_NOTE["clips"]), 5000)
            return
        if on and self.replay is None:
            settings = self.collection.recording
            canvases = self._clip_canvases()
            if not canvases:
                msgbox.information(self, tr("SprigCast"), tr("Turn on a canvas first (Settings › Canvas)."))
                return
            ending = getattr(self, "_clips_ending", None)
            if ending is not None and ending.is_alive():
                # Clips off and on again: the next encoder opens once the last has stopped, which the window no
                # longer waits for (Dew, build 16: ending.join held a switch to Main). Off meanwhile: stays off.
                self._clips_wanted = True
                if not getattr(self, "_clips_waiting", False):
                    self._clips_waiting = True
                    self._clips_wait_began = time.monotonic()
                    QTimer.singleShot(50, self, self._clips_when_ended)
                return
            self._set_encoder_tracks()
            self._wake_up()
            try:
                self.replay = SharedReplay.start(  # clips go in Clips/<day> (output/replay.py replay_path)
                    self.encoders, canvases, self._clips_folder(), settings.replay_seconds,
                    settings.bitrate_kbps, settings.container, encoder=settings.encoder,
                    short_side=settings.short_side, stream_encoders=self._clip_stream_encoders(),
                )
            except Exception as exc:
                msgbox.critical(self, tr("SprigCast"), tr("Could not get clips ready:\n{exc}", exc=exc))
                return
            self.statusBar().showMessage(tr("Clips ready: Save clip keeps the last {replay_seconds} s.", replay_seconds=settings.replay_seconds), 4000)
            self._clips_used_at, self._clips_idle_paused = time.monotonic(), False
        elif not on and getattr(self, "_clips_waiting", False):
            self._clips_wanted = False  # off again before the last encoder had stopped: the last wish wins
        elif not on and self.replay is not None:
            self._clips_ending = self.replay.stop()  # its encoder stops on a thread of its own, not here
            self.replay = None
            self._rest_soon()
        self.live_side.set_clip(self.replay is not None, self.collection.recording.replay_seconds)

    def _clips_when_ended(self) -> None:
        """Clips were turned on while the last encoder was still stopping: on once it has (at most 10 s)."""
        ending = getattr(self, "_clips_ending", None)
        if ending is not None and ending.is_alive() and time.monotonic() - self._clips_wait_began < 10:
            QTimer.singleShot(50, self, self._clips_when_ended)
            return
        self._clips_waiting = False
        if ending is not None and ending.is_alive():
            log.warning("clips: the last encoder took over 10 s to stop; starting the next one anyway")
        self._clips_ending = None
        if self._clips_wanted and self.replay is None:
            self._toggle_replay(True)
        else:
            self.live_side.set_clip(self.replay is not None, self.collection.recording.replay_seconds)

    def _stream_extra_tracks(self) -> tuple[str, ...]:
        """"Same as stream": the sound tracks recordings and clips keep (Settings → Recording), which the stream's
        encoder encodes too, so they share its picture and still keep only the tracks picked (game on track 3, mic
        on track 4: just those two in the file; user 2026-12-15). Off: the stream encodes only its own sound."""
        rec = self.collection.recording
        if not rec.same_as_stream:
            return ()
        tracks = [*rec.track_ids(), *(t for t in rec.clip_track_ids() if t != "clips")]
        return tuple(dict.fromkeys(tracks))

    def _clip_stream_encoders(self) -> dict:
        """Canvas id -> the stream's encoder clips may keep their seconds in ("Same as stream" on, and the
        clips track hearing exactly what the stream hears, and every other track clips keep encoded there too);
        empty when they keep their own encoder."""
        rec = self.collection.recording
        if not rec.same_as_stream or os.environ.get("SPRIGCAST_OWN_CLIP_ENCODER"):
            return {}
        streaming = self.streaming
        # A recording that went on after its stream ended still runs that stream's encoders. Clips leaving a later
        # stream go to those: a third set for them held the card's encoder at 98% for half a minute and the recording
        # lost 1,909 frames (PC, 2026-12-31).
        kept = {cid: enc for cid, enc in (getattr(self.recording, "borrowed", None) or {}).items()
                if getattr(enc, "running", False)}
        live = streaming is not None and hasattr(streaming, "encoders_by_canvas")
        if not live and not kept:
            return {}
        wanted = rec.clip_track_ids()
        if "clips" in wanted:  # the Clips mix comes from the stream's own sound: only while they hear the same
            mixer = getattr(self.engine, "mixer", None)
            same = getattr(mixer, "same_mix", None)
            if same is None or not same("stream", "clips"):
                return {}
        try:
            found = getattr(streaming, "clip_encoders", streaming.encoders_by_canvas)() if live else {}
        except Exception:  # clips keep their own encoder
            log.exception("clips: asking the stream for its encoders failed")
            return {}
        # Tracks picked after going live aren't in the stream's encoder: clips keep their own then, all tracks kept
        own = [t for t in wanted if t != "clips"]
        return {cid: enc for cid, enc in [*kept.items(), *found.items()]
                if all(t in getattr(enc, "tracks", ()) for t in own)}

    def _follow_stream_with_clips(self) -> None:
        """About once a second: clips move to the stream's encoder while live and back after (SharedReplay.follow)."""
        replay = self.replay
        if replay is None or not hasattr(replay, "follow"):
            return
        try:
            replay.follow(self._clip_stream_encoders())
        except Exception:  # clips stay where they are
            log.exception("clips: moving between encoders failed")

    GIVE_BACK_AFTER_S = 20.0

    def _give_back_after_switch(self) -> None:
        """Linux: once the blooms on air have stayed the same for GIVE_BACK_AFTER_S, hand back what the blooms
        that went off air freed (pacing.give_back_freed: glibc keeps it otherwise, 100-200 MB more each time a
        bloom full of plugins came back on air). Once per change; on the clips check's 10 s timer."""
        if not sys.platform.startswith("linux"):
            return
        now = time.monotonic()
        key = tuple(sorted(self.collection.active_scenes.items()))
        seen = getattr(self, "_on_air_seen", None)
        if seen is None or seen[0] != key:
            self._on_air_seen = (key, now, seen is None)  # the first look is SprigCast starting: nothing to give
            return
        if not seen[2] and now - seen[1] >= self.GIVE_BACK_AFTER_S:
            self._on_air_seen = (key, seen[1], True)
            from sprigcast.core import pacing

            pacing.give_back_freed_later("after a bloom switch")

    def _check_clips_idle(self) -> None:
        """Clips kept ready with nothing live or recording pause after a while without a clip saved; they
        come back by themselves when a stream or recording starts."""
        busy = self.streaming is not None or self.recording is not None
        now = time.monotonic()
        if busy:
            self._clips_used_at = now
            if self._clips_idle_paused and self.replay is None:
                self._clips_idle_paused = False
                self._toggle_replay(True)
            return
        minutes = self.collection.recording.clips_idle_minutes
        if self.replay is None or minutes <= 0 or now - self._clips_used_at < minutes * 60:
            return
        log.info("clips: paused after %d minutes unused (nothing live or recording)", minutes)
        self._toggle_replay(False)
        self._clips_idle_paused = True
        self.statusBar().showMessage(tr("Clips paused to save memory: unused for {minutes} minutes. Press Clip, go live or record to get them ready again.", minutes=minutes), 15000)

    def _save_replay(self) -> list:
        """Save a clip of the last seconds; returns the files (none when clips are off or it failed)."""
        if self.replay is None:
            from sprigcast.app import features

            self.statusBar().showMessage((tr(features.OFF_NOTE["clips"]) if not features.on("clips") else tr("Press Clip first to get clips ready.")), 4000)
            return []
        if not getattr(self, "_clip_written_wired", False):
            self._clip_written_wired = True
            self._clip_written.connect(self._clip_saved)
        try:
            # The files are written on a thread of their own (1.3 s with the window waiting on the PC,
            # 2026-11-17); _clip_saved says so when they're there. The names are known now.
            paths = self.replay.save_later(self._clip_written.emit)
        except Exception as exc:
            self.statusBar().showMessage(tr("Couldn't save the replay: {exc}", exc=exc), 6000)
            return []
        self._clips_used_at = time.monotonic()
        self.statusBar().showMessage(tr("Saving clip…"), 4000)
        log.info("clips: saving a clip (%s)", ", ".join(Path(p).name for p in paths) or "no files")
        return paths

    def _clip_saved(self, paths: list, problems: list) -> None:
        """A clip's files are written (or couldn't be)."""
        if problems:
            self.statusBar().showMessage("Couldn't save the replay: " + "; ".join(problems), 6000)
            log.warning("clips: a clip couldn't be saved (%s)", "; ".join(str(p) for p in problems))
        if not paths:
            return
        names = ", ".join(p.name for p in paths)
        log.info("clips: clip saved (%s)", names)
        self.statusBar().showMessage(tr("Saved clip: {names}", names=names), 8000)
        self._saved_note(tr("Clip saved"), file=paths[0] if paths else None)
        self._tidy_saves()
        self.live_side.clip_saved(len(paths))
        from sprigcast import sprouts

        sprouts.clip_made()
        self.control.replay_saved(paths)
        plugin_hooks.clip_saved(getattr(self, "api", None), paths)  # (Discord plugin, 2027-01-01) posts it to a channel

    def _stop_for_space(self) -> None:
        """The recordings drive is nearly full: stop now, files closed properly, rather than let it fill."""
        from sprigcast.output import storage

        free = storage.free_bytes(self._recordings_folder())
        log.warning("recording stopped: the drive is almost full (%s free)",
                    storage.size_text(free) if free is not None else "?")
        self._stop_recording(low_disk=True)
        from sprigcast import anywhere_alerts

        anywhere_alerts.recording_stopped_by_itself("disk")
        self._saved_note(tr("Recording stopped: the drive is almost full"), self._recordings_folder(),
                         detail="Your files are saved. Free up space to record again.", kind="warn", ms=30000, icon="disk")

    def _stop_recording(self, low_disk: bool = False, wait: bool = False) -> None:
        """Stop recording. The encoders get no more frames at once; waiting for what they still hold to be
        written and the files to close happens on a thread of its own (it took 583 ms on the PC, 2026-11-17, and
        the window didn't answer meanwhile), then _recording_stopped finishes up here. wait: finish before
        returning (SprigCast is closing)."""
        session, self.recording = self.recording, None
        if session is None:
            return
        if getattr(self, "_screen_session", None) is not None:
            self._end_screen_recording()  # Record My Screen: the garden goes back as it was at once
        plugin_hooks.output_changed("record", None)
        self._say(tr("Finishing files…"))
        finishing: list = []
        session.stop(None if wait else finishing)
        mics, self._mic_files = getattr(self, "_mic_files", None), None
        if mics is not None:
            mics.stop(None if wait else finishing)
        self.live_side.set_recording(False)
        self._side_status("rec", None)
        if not finishing:
            self._recording_stopped(session, low_disk)
            return

        def finish() -> None:
            for enc in finishing:
                try:
                    enc.stop()
                except Exception:  # noqa: BLE001 (its error shows in session.errors)
                    log.exception("finishing a recording")
            self._record_finished.emit(session, low_disk)

        if not getattr(self, "_record_finished_wired", False):
            self._record_finished_wired = True
            self._record_finished.connect(self._recording_stopped)
        self._record_pending = (session, low_disk)
        self._record_stopping = threading.Thread(target=finish, name="record-finish", daemon=True)
        self._record_stopping.start()

    def _wait_for_stopped_recording(self) -> None:
        """Before another recording starts or SprigCast closes: the last one's files are closed first."""
        thread = getattr(self, "_record_stopping", None)
        if thread is not None and thread.is_alive():
            thread.join(20)
        pending = getattr(self, "_record_pending", None)
        if pending is not None and not (thread is not None and thread.is_alive()):  # its thread's word may still be on its way (or never come, when closing)
            self._recording_stopped(*pending)

    def _recording_stopped(self, session, low_disk: bool = False) -> None:
        """The recording's files are closed: say so, and do what follows (plain MP4s, repotting)."""
        if getattr(session, "_wrapped_up", False):
            return
        session._wrapped_up = True
        self._record_pending = self._rec_note_for = None
        errors = session.errors
        names = ", ".join(p.name for p in session.paths)
        if session.paths:
            self.last_recording = Path(session.paths[0])  # the Record button's right-click shows it
        from sprigcast.core.pacing import log_with_memory

        eased = int(getattr(session, "eased", 0))
        missed = int(getattr(session, "missed", 0))
        missing = float(getattr(session, "missing_share", lambda: 0.0)())
        still = float(getattr(session, "stood_still", 0.0) or 0.0)
        log_with_memory(log, "recording stopped after %.0f s: %s; %d frames dropped%s%s%s%s%s; memory: %s",
                        session.elapsed, names or "no files", session.dropped,
                        f", {eased} left out while the encoder was behind" if eased else "",
                        f", {missed} not drawn in time (this {systems.MACHINE} drew slower than the frame rate; these counts "
                        "overlap)" if missed else "",
                        "; no picture reached the file, so nothing was saved" if missing >= 0.995 else
                        f"; about {missing:.0%} of the recording's frames are missing from the file"
                        if missing >= 0.01 and (eased or missed or session.dropped) else "",
                        f"; errors: {errors}" if errors else "",
                        f"; this {systems.MACHINE} stood still for {still:.0f} s meanwhile (not counted as missing)"
                        if still >= 1 else "")
        self._rest_soon()
        if missing >= RECORD_STEP_DOWN and not errors:
            self._step_down_recording(session, missing)
        from sprigcast.output.naming import finish_later

        from sprigcast.app.recording_dialog import repot_choice

        repot, delete = repot_choice()
        repot = repot and not errors and not low_disk  # a repotted copy needs room the drive hasn't got
        movs = [p for p in session.paths if p.suffix.lower() == ".mov"] if repot else []
        mkvs = [p for p in session.paths if p.suffix.lower() == ".mkv"]
        # record.saved names the files on disk once every step below is done (Dew, build 12: record.stop said the
        # .mkv, then "save as MP4" left only the .mp4s, and an app opening the answer found nothing)
        steps = {"left": 1 + (1 if repot and mkvs and not errors else 0), "made": []}

        def step_done(made) -> None:
            steps["made"] += list(made or [])
            steps["left"] -= 1
            if steps["left"] == 0:
                self._recording_saved(session.paths, steps["made"])

        # A MOV is repotted once it's whole: finish_mp4 rewrites it first, on its own thread.
        whole = _Repotted(self)  # carries "finished" back to the window

        def file_whole(_done) -> None:
            whole.deleteLater()  # it lives with the window, and kept every finished recording's encoders with it
            if movs:
                self.repot(movs, delete, then=step_done)
            else:
                step_done([])

        whole.done.connect(file_whole, Qt.ConnectionType.QueuedConnection)
        # MP4s and MOVs were written crash-safe: now plain files (with their chapter marks), in the background.
        if finish_later(session.paths, done=whole.done.emit, chapters=getattr(session, "chapters", None)) is None:
            whole.done.emit([])
        if errors:
            self.live_panel.set_recording("")
            msgbox.warning(self, tr("SprigCast"), "Recording stopped with an error:\n" + "\n".join(errors))
        else:
            self._say(tr("Saved {names}", names=names))
            self.live_panel.set_recording("")
            if session.paths:  # (user 2026-12-09) the saved note, with a button to the file
                self._saved_note(tr("Recording saved"), file=session.paths[0],
                                 detail=names if len(session.paths) > 1 else "")
            if repot and mkvs:
                self.repot(mkvs, delete, then=step_done)

    def _recording_saved(self, paths: list, made: list) -> None:
        """Every file of a stopped recording is closed, finished and repotted: record.saved names those on disk."""
        files = [str(p) for p in dict.fromkeys([*map(Path, paths), *map(Path, made)]) if Path(p).exists()]
        control = getattr(self, "control", None)
        if control is not None:
            control.native_broadcast("record.saved", {"files": files})

    def _step_down_recording(self, session, missing: float) -> None:
        """A recording that lost much of its picture: the next one is a whole step lighter by itself (smaller,
        lower bitrate, faster preset), and a note that stays a minute says so (row 175: 99% missing twice)."""
        from sprigcast.app.optimize import step_down_recording

        codec = str(getattr(session.recorders[0][1], "codec", "") or "") if getattr(session, "recorders", None) else ""
        done = step_down_recording(self.collection, codec)
        if done:
            self._changed()
        log.warning("recording lost about %.0f%% of its frames: %s", missing * 100,
                    "the next one is lighter: " + ", ".join(done) if done else "already as light as it goes")
        self._step_down_note = (tr("About {value}% of this recording's frames are missing", value=format(missing * 100, ".0f")),
                                ("Your next recording is lighter: " + ", ".join(done) if done else
                                 _lighter_hint(self.collection)))
        self._say_step_down()

    def _say_step_down(self) -> None:
        """The step-down note, said after the stop's own notes (Saved..., Repot) so they don't cover it."""
        note = getattr(self, "_step_down_note", None)
        if note is None:
            return
        self._step_down_note = None
        QTimer.singleShot(1500, self, lambda: self._saved_note(note[0], detail=note[1], kind="warn", ms=60000))

    def _refresh_recording_status(self) -> None:
        session = self.recording
        if session.errors:
            self._stop_recording()
            from sprigcast import anywhere_alerts

            anywhere_alerts.recording_stopped_by_itself("error")
            return
        if getattr(session, "shed", None) is not None:  # Leaf Record files on (WithSourceRecord)
            self._shed_leaf_records(session)
        seconds = int(session.elapsed)
        clock = f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
        codec = session.label if getattr(session, "sound_only", False) else \
            codec_short(session.recorders[0][1].codec) if session.recorders else codec_short(pick_codec())
        dropped = session.dropped
        text = f"{'❚❚ PAUSED' if getattr(session, 'paused', False) else '● REC'} {clock}  ·  {codec}"
        # Said once a real share of the file is short, not for a frame or two: "This recording is missing frames
        # (your PC is behind)" came up for 2 frames 52 minutes into a recording (about 1 in 190,000) and for 3 in
        # its first 48 s (user's PC, 2026-12-30; user: a report that turns out false costs their trust). The health
        # word says Busy from 1% (health_word.RECORD_SOME), and the stop line still counts every frame.
        due = sum(max(1.0, session.elapsed * getattr(rec, "fps", 30)) for _, rec in getattr(session, "recorders", ())) or 1.0
        short = dropped + int(getattr(session, "eased", 0))
        enough = seconds >= 10 and (dropped / due >= RECORD_DROPPED_SAY or
                                    getattr(session, "short_share", lambda: 0.0)() >= RECORD_SHORT_SAY)
        notes = [f"{short} frames left out: the encoder is behind"] if short and enough else []
        # What it missed as it started isn't this computer being behind: going live with a recording said so, with the
        # advice to pick a smaller size, for 58 frames of its first second (user's PC, build 16; 1 more in 570 s).
        if session.elapsed <= START_S + 1:  # the engine's count comes once a second
            self._rec_early = (session, int(getattr(session, "missed", 0)))
        early = getattr(self, "_rec_early", None)
        early = early[1] if early is not None and early[0] is session else 0
        missed = int(getattr(session, "missed", 0)) - early
        if seconds >= 10 and missed > 0 and \
                getattr(session, "missed_share", lambda: 0.0)() * missed / (missed + early) >= RECORD_MISSED_SAY:
            # This computer draws slower than the frame rate: the file is the right length but not as smooth.
            notes.append(f"{missed} frames not drawn in time: this {systems.MACHINE} is behind")
        warn = bool(notes)
        if notes and getattr(self, "_rec_note_for", None) is not session:
            # Said once per recording as a note over the window, in every mode: the running count sits in Live's
            # side column, and in Build only the timer showed while 28% of a recording went missing (sim PC,
            # 2026-11-28).
            self._rec_note_for = session
            log.warning("recording: %s", "; ".join(notes))
            if getattr(session, "wrote_nothing", lambda: False)():
                # Not a slow PC: nothing at all reaches the file. "Your PC is behind, pick a smaller size" sent
                # the person after the wrong cause (a virtual graphics device, sim PC, 2026-11-28).
                self._warn_note("This recording is getting no picture, so nothing is being saved. Stop it and "
                                "start it again. If it happens again, restart SprigCast.", 15000)
            else:
                self._warn_note(f"This recording is missing frames (your {systems.MACHINE} is behind). " + "; ".join(notes)
                                + ". A smaller size or a lower frame rate in Settings helps.", 12000)
        watch = getattr(self, "_space_watch", None)
        if watch is not None:
            if seconds % 15 == 0 and seconds != getattr(self, "_space_checked", -1):  # a disk check every 15 s
                self._space_checked = seconds
                written = sum(int(getattr(rec, "bytes_out", 0) or 0) for _, rec in session.recorders) \
                    + int(getattr(session, "bytes_out", 0) or 0)  # a sound-only recording counts its own
                space = watch.check(written or None)
                if watch.must_stop():
                    self._stop_for_space()
                    return
                if space:
                    log.warning("recording: %s", space)
                    self.statusBar().showMessage(tr(space), 20000)
            from sprigcast.output.storage import rec_note

            note = rec_note(watch.left)
            if note:
                notes.append(note)
                warn = True
        self.live_panel.set_recording("  ·  ".join([text, *notes]))
        self._side_status("rec", seconds, "  ·  ".join(notes), warn)
        self.mode_clock.setToolTip("  ·  ".join([f"Recording with {codec}", *notes]))

    def pause_recording(self, pause: bool | None = None) -> str | None:
        """Pause the recording (pause=True), carry on in the same file (False), or switch (None). Returns a
        problem, or None. The Live header's Pause button, the hotkey, the API and Stream Deck keys all come here."""
        session = self.recording
        if session is None:
            return "Not recording."
        if not hasattr(session, "pause"):
            return "This recording can't pause."
        pause = not session.paused if pause is None else pause
        if pause == session.paused:
            return None
        (session.pause if pause else session.resume)()
        mics = getattr(self, "_mic_files", None)
        if mics is not None:
            mics.pause(pause)
        log.info("recording %s at %.0f s", "paused" if pause else "resumed", session.elapsed)
        self._say((tr("Recording paused") if pause else tr("Recording again")))
        self.live_side.set_recording(True, paused=pause)
        if getattr(self, "_screen_bar", None) is not None:
            self._screen_bar.refresh()
        plugin_hooks.output_changed("record", getattr(session, "started_at", time.monotonic()), session)
        self._refresh_recording_status()
        return None

    def mark_chapter(self, name: str = "") -> str | None:
        """A chapter mark in the recording at this moment (hotkey, Stream Deck, API). Editors and players
        list them, so a long VOD can jump straight to the good parts. Returns a problem, or None."""
        return self.mark_moment(name)[0]

    def mark_moment(self, name: str = "") -> tuple[str | None, list[str]]:
        """mark_chapter, saying where the mark went: (problem or None, ["recording", "twitch"])."""
        session = self.recording
        on_twitch = self.streaming is not None and getattr(self, "_live_on_twitch", False)
        if session is None and not on_twitch:
            return "Not recording.", []
        self._chapters_marked = getattr(self, "_chapters_marked", 0) + 1
        name = (name or "").strip()[:80] or f"Chapter {self._chapters_marked}"
        where: list[str] = []
        if session is not None:
            if not getattr(session, "mark_chapter", lambda _n: False)(name):
                if not on_twitch:
                    return "The recording hasn't started writing yet.", []
            else:
                where.append("recording")
                log.info("chapter mark %r at %.0f s", name, session.elapsed)
        if on_twitch:
            self._twitch_marker(name)  # the same moment marked on the Twitch VOD (upgrade list Q5)
            where.append("twitch")
        self._say(tr("Marked: {name}", name=name))
        return None, where

    def _twitch_marker(self, name: str) -> None:
        """A Twitch stream marker, on a worker (a web call). A problem is said once, plainly."""
        from sprigcast.core import workers
        from sprigcast.output import stream_details

        def run() -> None:
            try:
                at = stream_details.twitch_marker(name)
                log.info("twitch: stream marker %r at %s s", name, at)
            except Exception as exc:  # noqa: BLE001 - not live yet on Twitch, no permission, the network
                log.info("twitch: no stream marker (%s)", exc)
                if not getattr(self, "_marker_said", False):
                    self._marker_said = True  # once a run: the chapter key still marks the recording
                    self._marker_problem.emit(f"No Twitch stream marker: {exc}")

        if not getattr(self, "_marker_connected", False):
            self._marker_connected = True
            self._marker_problem.connect(lambda text: self.statusBar().showMessage(tr(text), 10000))
        workers.run(run, name="twitch-marker")

    def _side_status(self, kind: str, seconds: int | None, details: str = "", warn: bool = False) -> None:
        """The header's one clock while live or recording (whichever has run longest, no label: the pink
        Record and End stream buttons beside it say which), then the details of both."""
        parts = self.__dict__.setdefault("_side_parts", {})
        if seconds is None:
            parts.pop(kind, None)
        else:
            parts[kind] = (seconds, details, warn)
        effect = self.__dict__.get("holiday_effect")
        if effect is not None:
            effect.refresh()
        if not parts:
            self._set_header_clock(getattr(self, "_offline_clock", "Offline"), False)
            return
        # The recording asks on every poll, 30 times a second, and the clock only ticks once: written each time, it
        # restyled and measured the clock and laid out the whole window about 60 times a second (4 now).
        same = (dict(parts), theme.LIVE_TEXT, theme.WARN, theme.MUTED, tr("LIVE"), getattr(self, "_header_level", 0))
        if (*same, self.mode_clock.text()) == getattr(self, "_side_said", None):
            return
        shown = [parts[k] for k in ("live", "rec") if k in parts]
        top = max(p[0] for p in shown)
        clock = f"{top // 3600}:{top // 60 % 60:02d}:{top % 60:02d}"
        # The status pill's own dot turns pink beside it (Version 1: "LIVE 1:24:07" while streaming; recording alone
        # shows just its time, and the pink Record button beside it says which).
        said = f"{html.escape(tr('LIVE'))}&nbsp;{clock}" if "live" in parts else clock
        self._clock_html = f'<span style="color:{theme.LIVE_TEXT}; font-weight:700; font-size:16px">{said}</span>'
        self.live_side.garden.set_on_air(True)
        # Beside the clock only the stream's short line ("2 of 2 sending"); anything about the recording
        # (dropped frames, low disk) turns the Garden check amber and is in the clock's tooltip, so the
        # header never grows past the window.
        live = parts.get("live")
        self._clock_details = ""
        if live and live[1]:
            self._clock_details = (f'<span style="color:{theme.WARN if live[2] else theme.MUTED}">'
                                   f"&nbsp;&nbsp;·&nbsp;&nbsp;{html.escape(live[1])}</span>")
        rec = parts.get("rec")
        self._rec_warning = rec[1] if rec and rec[2] else ""
        self.mode_clock.setStyleSheet("font-weight: 800; background: transparent;")
        self.mode_clock.setTextFormat(Qt.TextFormat.RichText)
        self._show_clock()
        self._side_said = (*same, self.mode_clock.text())

    def _show_clock(self) -> None:
        brief = getattr(self, "_header_level", 0) >= 1
        self.mode_clock.setText(self._clock_html + ("" if brief else self._clock_details))
        self._hold_clock_width()
        QTimer.singleShot(0, self, self._fit_header)

    def _hold_clock_width(self) -> None:
        """Room for the clock measured with every digit as an 8 (the widest), so the buttons beside it
        don't shift as the seconds tick (1:11:11 is narrower than 1:08:08 in this font)."""
        label = self.mode_clock
        text = label.text()
        widest = re.sub(r"\d(?![^<]*>)", "8", text)  # digits in the words, not in the tags' colours
        label.setMinimumWidth(0)
        if widest != text:
            label.setText(tr(widest))
        label.adjustSize()
        width = label.sizeHint().width()
        if widest != text:
            label.setText(tr(text))
        label.setMinimumWidth(width)

    def _header_short(self, short: bool) -> None:
        """The header's last saving on a narrow window: "Offline" without its note, a narrower Go live."""
        if short == getattr(self, "_header_is_short", False):
            return
        self._header_is_short = short
        if self.streaming is None and not getattr(self, "_side_parts", None):
            self._set_header_clock(getattr(self, "_offline_clock", "Offline"), False)

    def _header_tight(self, tight: int) -> None:
        """Past short: the garden chip gives up its path (2), then shows its leaf alone (3)."""
        if tight == getattr(self, "_header_is_tight", 0):
            return
        self._header_is_tight = tight
        self.gardens.chip_brief = max(0, tight - 1)
        self.gardens.refresh_chip()

    def _tools_step(self, step: int, wrap: bool | None = None) -> None:
        """Build's row over the canvas on a narrow canvas, a step at a time: the tabs without their sizes, the
        zoom's − and + resting and Safe zones without its choice (1); the tabs on a line of their own over the
        tools, sizes back (2); Link and Safe zones show their marks alone (3); the tabs without sizes and with less
        padding, the tools closer (4); the tabs' names alone (5); the tabs as their shapes, 16:9 | 9:16 (6). Both tab
        names always stay whole."""
        wrap = step >= 2 if wrap is None else wrap
        if (step, wrap) == (getattr(self, "_tools_level", 0), getattr(self, "_tools_wrap", False)):
            return
        self._tools_level, self._tools_wrap = step, wrap
        short = step >= 1
        tabs_short = step == 1 or step >= 4
        self.build_stage.tools_bar.wrap(wrap)
        self.build_stage.tools_row.setSpacing(5 if step >= 4 else 8)
        self.canvas_tabs.setStyleSheet(shape_tabs_style(9 if step >= 4 else 16))
        small = getattr(self, "_small_state", (False, False))[0]
        for i, canvas in enumerate(self.collection.canvases[:self.canvas_tabs.count()]):
            self.canvas_tabs.setTabText(i, canvas_tab_text(canvas, tabs_short, bare=step >= 5, ratio=step >= 6 or small))
            mark = aspect_mark(canvas.width, canvas.height)
            self.canvas_tabs.setTabToolTip(i, f"{canvas_tab_text(canvas)} {mark}".strip())
        self.canvas_tabs.updateGeometry()
        if self.canvas_tabs.parentWidget() is not None:
            self.canvas_tabs.parentWidget().adjustSize()
        zoom = getattr(self, "zoom_control", None)
        if zoom is not None:  # − and + rest: the wheel, Ctrl+- and Ctrl+=, and the % menu still zoom
            # Once the tools have a line of their own (step 2 on) there is room again: − and + come back, so a
            # half-screen window keeps the full zoom bar (Mac test, 840 wide, 2026-12-04).
            zoom_short = step == 1 or step >= 5 or small
            zoom.out.setVisible(not zoom_short)
            zoom.inn.setVisible(not zoom_short)
            zoom.thirds.setVisible(not zoom_short or (small and step == 0))  # (also in the canvas's right-click: Snapping > To thirds)
        for button in (self.link_button, self.safe_zone_button):  # their words stay in the tooltip and menu
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if step >= 3
                                      else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._set_safe_zones_text()

    def _set_safe_zones_text(self) -> None:
        choice = getattr(self, "_safe_zones_choice", "")
        self.safe_zone_button.setText(tt("Safe zones") if getattr(self, "_tools_level", 0) >= 1 or not choice
                                      else tt("Safe zones: {choice}", choice=choice))

    def _fit_tools(self) -> None:
        """Fit Build's row over the canvas to the canvas's width, a step at a time (see _tools_step)."""
        bar = getattr(getattr(self, "build_stage", None), "tools_bar", None)
        if bar is None or getattr(self, "_fitting_tools", False) or bar.width() <= 0:
            return
        self._fitting_tools = True
        try:
            size = self.canvas_size
            if not self.build_stage.narrow and not getattr(self, "_small_state", (False, False))[0]:
                size.show()
                self._tools_step(0)
                if bar.needs() <= bar.width():
                    return
            size.hide()
            if self.height() < SHORT_CANVAS:
                # (user 2026-12-17, build 19: the Vertical canvas still small in a short window) height is what's
                # short: the tabs stay beside the tools, with their marks alone and tighter, before they take a line
                # of their own over them (nothing is hidden: the zoom's − and + stay)
                for step in (0, 3, 4):
                    self._tools_step(step, wrap=False)
                    if bar.needs() <= bar.width():
                        return
            for step in range(7):  # (6: the tabs as 16:9 | 9:16, only when nothing else fits)
                self._tools_step(step)
                if bar.needs() <= bar.width():
                    break
        finally:
            self._fitting_tools = False
            # Lay the row out now at the step it ended on: needs() marks every layout dirty, and the tools could
            # keep the sizes of an earlier step (build 19 Ubuntu: Link squeezed to a blank pill, Safe zones still
            # as wide as its words, "20%" over Fit)
            from PySide6.QtWidgets import QLayout

            for layout in (*bar.findChildren(QLayout), bar.layout()):
                layout.activate()

    def _fit_header(self) -> None:
        """Keep Garden check, Record and Go live on screen: on a narrow window the header drops, in turn,
        the note beside the clock, the Garden check's numbers, then its name (the leaf and bars stay)."""
        bar = getattr(self, "mode_bar", None)
        if bar is None or getattr(self, "_fitting", False):
            return
        if not hasattr(self, "_header_parts"):  # innermost first
            self._header_parts = list(reversed(bar.findChildren(QWidget)))
        # Nothing to do when the window is as wide and the header says the same as after the last fit: a filter
        # change or a layout notice from a panel asked for a refit every time (build 34 stress: about 15 of 25
        # freezes were this measuring eleven levels over again).
        # Words alone (the clock ticks every second, the Garden check's numbers change) count only when the header no
        # longer fits: comparing them too still refit on every tick (build 36 cloud bed: 73 freezes in Filters, most
        # of them here). One size check is cheap; the eleven-level fit is not.
        # A window too narrow for even the tightest step stays over its width: fitted again only once the header takes
        # another width than it did then (it went through all eleven steps on every tick of the clock).
        if self._header_key() == getattr(self, "_header_fitted", None):
            takes = bar.sizeHint().width()
            if takes <= self.width() or takes == getattr(self, "_header_takes", None):
                return
        self._fitting = True
        try:
            for level in range(11):
                self._header_level = level
                self.live_side.set_header_bare(level >= 7)  # (0.8) a small window: Record and Go Live as their icons
                small = getattr(self, "_small_state", (False, False))[0]
                self.live_side.garden.set_compact(max(min(level, 6) - 1, 1 if small else -1))
                # Then tighter gaps, then the logo without its name.
                # (a toolbar's spacing is also the room above and below its items: on a short window, 18 kept the
                # header 16 px taller than Live's, and Build ran off a 1024x768 screen: U1 size check, 2026-12-09)
                spacing = 8 if level >= 4 or self.height() < SHORT_WINDOW else 12
                if getattr(self, "_bar_spacing", 12) != spacing:
                    self._bar_spacing = spacing
                    bar.setStyleSheet(f"QToolBar#modeBar {{ background: {theme.PANEL}; border: none;"
                                      f" padding: 8px {spacing + 2}px; spacing: {spacing}px; }}")
                    bar.ensurePolished()
                self.brand_name.setVisible(level < 5)
                self._round_buttons(32 if level >= 6 else 38)
                # Last, for a 1024-wide screen: "Offline" without its note.
                self._header_short(level >= 6)
                if getattr(self, "link_marks", None) is not None:
                    self.link_marks.set_compact(0 if level < 6 else 1 if level < 9 else 2)
                self._header_tight(level - 6 if level > 6 else 0)
                if getattr(self, "_side_parts", None) and hasattr(self, "_clock_html"):
                    self.mode_clock.setText(self._clock_html + ("" if level >= 1 else self._clock_details))
                    self._hold_clock_width()
                bar.layout().invalidate()
                # Measure what this level really takes: Qt's own notice of a part just hidden or reworded lands
                # after this pass, and a stale width sent the header further down than it had to go.
                for widget in self._header_parts:
                    widget.updateGeometry()
                if bar.sizeHint().width() <= self.width():
                    break
            bar.layout().activate()  # lay it out now, so nothing stays tucked away from a narrower moment
        finally:
            self._fitting = False
        self._header_fitted = self._header_key()
        self._header_takes = bar.sizeHint().width()


    def _round_buttons(self, size: int) -> None:
        """The header's round buttons (search, menu, settings) a little smaller on the
        tightest steps, so a 1024-wide screen keeps every one of them."""
        if getattr(self, "_round_size", 38) == size:
            return
        self._round_size = size
        checked = MENU_OPEN_STYLE
        for button, hue in ((self.palette_button, "search"), (self.menu_button, "menu"),
                            (self.settings_button, "settings")):
            # (style first: a style sheet's min/max sizes, when it's set again, put back the sizes from before the
            # old sheet, which undid a fixed size set ahead of it: Screenshot was left 23 px in an 870 px window)
            button.setStyleSheet(theme.hue_disc_style(size, theme.HEADER_HUES[hue])
                                 + (checked if button is self.menu_button else ""))
            button.setFixedSize(size, size)
        if getattr(self, "account_button", None) is not None:
            self.account_button.set_size(size)
        # The canvas's own round buttons (Screenshot, Pop out) beside them keep the same size, so the row reads as
        # one set at every width (they stayed 38 while the header's went to 32: a mixed row).
        from sprigcast.app.live_stage import SHOT_HUE

        # (Petal, build 16) Screenshot keeps its brown disc at every size: the plain style left a white icon on white
        self.screenshot_button.setStyleSheet(theme.color_disc(size, SHOT_HUE, "QToolButton"))
        if SHOT_HUE.lower() not in self.screenshot_button.styleSheet().lower():  # (log rule, user 12-31)
            log.warning("header: Screenshot lost its brown at %d px", size)
        self.pop_canvas_button.setStyleSheet(theme.pearl_mute_disc(size, "QToolButton"))  # (and Pop Out its pearl)
        for button in (self.screenshot_button, self.pop_canvas_button):
            button.setFixedSize(size, size)

    def _header_key(self) -> tuple:
        """What a header refit is needed for whatever the words say: the window's width, the font, the theme and
        which header parts show (not their changing words)."""
        said = [self.width(), self.height() < SHORT_WINDOW, self.font().key(), theme.mode_in_use]
        said += [widget.isHidden() for widget in self._header_parts]
        return tuple(said)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._small_saves()
        self._fit_header()
        strips = getattr(self, "sound_strips", None)
        if strips is not None:  # (user 2026-12-16 "why is this so small") a short window: the canvas gets the height
            short = self.height() < SHORT_CANVAS  # and Sound stays open ("so that everything is visible")
            strips.set_short(short)
            self.build_stage.set_short(short)
            self._sound_side()
        tabs = getattr(self, "inspector_tabs", None)
        if tabs is not None:  # (0.8, Petal pc-08) a tall window: Place, Crop and Look one under another, no tabs
            tabs.set_stacked(self.height() >= STACKED_INSPECTOR)

    def _small_saves(self) -> None:
        """(user 2026-12-22 "the more we can save the better the experience on smaller screens") under SMALL_SCREEN
        wide: words become icons or go to tooltips, nothing is hidden for good, and the room goes to the canvas and
        Sound. The shape tabs read 16:9 | 9:16, Flip is two icons, the status pill keeps its dot, word and bars,
        the gardens chip its two icons, Sound and Sprigs drop the bloom's name (the path bar says it), the zoom's
        − and + rest (the wheel and the % menu still zoom), and under TINY_SCREEN Live | Build are icons."""
        width = self.width()
        small, tiny = width < SMALL_SCREEN, width < TINY_SCREEN
        if (small, tiny) == getattr(self, "_small_state", (False, False)):
            return
        self._small_state = (small, tiny)
        for mode, button in getattr(self, "mode_buttons", {}).items():
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if tiny
                                      else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        if getattr(self, "mode_buttons", None):
            self._center_mode_words()
        for preview in getattr(self, "previews", {}).values():  # the canvas's quick bar: icons alone when tiny
            preview.quick_icons = tiny
            preview.update()
        gardens = getattr(self, "gardens", None)
        if gardens is not None and getattr(gardens, "chip_icons", False) != small:
            gardens.chip_icons = small
            gardens.refresh_chip()
        strips = getattr(self, "sound_strips", None)
        if strips is not None and hasattr(strips, "set_brief"):
            strips.set_brief(small)
        self._tools_level = -1  # the row over the canvas fits itself again (_fit_tools)
        self._header_fitted = None
        self._fit_tools()

    def _sound_side(self) -> None:
        """(user 2026-12-19 "in short windows move them to the side") a short window building a tall canvas: Sound
        beside it, its strips as rows, so the canvas gets the column's whole height (12% -> 20% at 1085x690)."""
        strips = getattr(self, "sound_strips", None)
        stage = getattr(self, "build_stage", None)
        if strips is None or stage is None:
            return
        try:
            canvas = self.collection.canvas(self.build_canvas)
            tall = canvas.height > canvas.width
        except Exception:
            tall = False
        on = tall and self.height() < SHORT_CANVAS
        stage.set_sound_beside(strips, on, SIDE_SOUND_W)
        strips.set_side(on)

    # Streaming -----------------------------------------------------------------

    def _refresh_stream_boxes(self) -> None:
        if self.streaming is None:
            self._live_destinations()
            self._sync_chat_hold()  # a place with chat added or taken off

    def _sending_ids(self) -> set[str]:
        """The places the stream is going to right now (none when offline)."""
        session = self.streaming
        return set() if session is None else {getattr(st, "output_id", st.name) for _, st in session.streamers}

    def _place_switched_live(self, output_id: str, on: bool) -> None:
        """A place's switch on the Live screen while live: off ends just that place, on starts it again (with
        whatever its settings say now), and the rest of the stream carries on (user, 2026-11-21)."""
        output = next((o for o in self.collection.outputs if o.id == output_id and o.type == "stream"), None)
        if output is None:
            return
        service = SERVICES.get(output.service or "custom", SERVICES["custom"]).label
        sending = self._sending_ids()
        if not on:
            if output_id not in sending:
                problem = None
            elif len(sending) == 1:
                self._live_destinations()  # the switch goes back: this is the whole stream
                self._on_live_clicked()  # End stream, with its "are you sure" if that's on
                return
            else:  # Twitch Enhanced whose qualities others send: they keep them (StreamSession.drop)
                problem = self.stop_place(output_id)
        else:
            problem = self.start_place(output_id)
        if problem:
            log.info("places: %s (%s) not switched %s while live: %s", output_id, service, "on" if on else "off",
                     problem)
            self._say(tr(problem))
            QTimer.singleShot(0, self, lambda: msgbox.warning(self, tr("SprigCast"), tr(problem)))  # (after the click)
        else:
            log.info("places: %s (%s) switched %s while live", output_id, service, "on" if on else "off")
            output.enabled = on
            self.collection.save(self.scenes_path)
            self._keep_path_file()
        self._stream_status_at = 0.0
        if self.streaming is not None:
            self._refresh_stream_status()

    def _on_stream_toggled(self, output_id: str, on: bool) -> None:
        if self.streaming is not None:
            self._place_switched_live(output_id, on)
            return
        for output in self.collection.outputs:
            if output.id == output_id and output.enabled != on:
                output.enabled = on
                log.info("places: %s (%s) switched %s for the next Go live", output_id, output.service or "custom",
                         "on" if on else "off")  # (a place back on with no line to say how: PC 2026-11-23)
        self.collection.save(self.scenes_path)
        self._keep_path_file()
        self._refresh_stream_boxes()

    def _on_live_clicked(self) -> None:
        from sprigcast.app.settings_window import CONFIRM_GO_LIVE

        shared: list = []
        if self.streaming is None and QSettings().value(CONFIRM_GO_LIVE, False, type=bool):
            # (Petal Batch 3, user OK 2026-12-22) the Go Live sheet is the "ask me first": title once for every
            # place, the Ready Check, where it goes and what starts with it
            from sprigcast.app.go_live_sheet import START_IN, GoLiveSheet

            sheet = GoLiveSheet(self)
            if modal(sheet) != sheet.DialogCode.Accepted:
                return
            shared = sheet.shared()
            self.collection.save(self.scenes_path)  # (Record's switch)
            start_in = QSettings().value(START_IN, "", type=str)
            if start_in and any(s.id == start_in for s in self.collection.scenes):
                self._switch_to_scene(start_in)
        if self.streaming is not None and confirm_enabled(CONFIRM_STREAM):
            card = getattr(self, "_end_card", None) or self._make_end_card()
            self._end_card = card
            if msgbox.ask(card) != QMessageBox.StandardButton.Yes:
                return
        self._toggle_streaming()
        if shared and self.streaming is not None:
            self._send_shared_details(shared)
        if self.streaming is not None and confirm_enabled(CONFIRM_STREAM):  # built while the stream settles: asking
            QTimer.singleShot(5000, self._ready_end_card)  # later makes no window (a PC paging took 21 s: SC-LYWWRD)

    def _send_shared_details(self, shared: list) -> None:
        """The Go Live sheet's title, category and tags to each place that shares them, on a worker (never the
        window's thread: each is a web call or two). A place that says no is told in the status bar; the stream
        carries on either way."""
        from sprigcast.app import go_live_sheet
        from sprigcast.app.stream_details_dialog import Jobs
        from sprigcast.output import stream_details as sd

        jobs = getattr(self, "_golive_jobs", None)
        if jobs is None:
            jobs = self._golive_jobs = Jobs(self)

        def told(service: str, sent, error) -> None:
            label = sd.LABELS.get(service, service)
            if error is not None:
                log.warning("go live sheet: %s didn't take the title: %s", service, error)
                self.statusBar().showMessage(tr("Live, but {place} didn't take the title: {why}", place=label,
                                                why=str(error)), 10000)
            else:
                log.info("go live sheet: %s %s", service, "title sent" if sent else "already had it")

        for service, title, category, tags, key_ref in shared:
            jobs.run(go_live_sheet.apply_shared, service, title, category, tags, key_ref,
                     done=lambda sent, error, s=service: told(s, sent, error))

    def _make_end_card(self):
        return msgbox.prepare_confirm(self, "End the Stream?", "You'll go offline everywhere you're live.",
                                      "End Stream", "Keep Streaming", log_as="End the stream?")

    def _ready_end_card(self) -> None:
        if self.streaming is not None and getattr(self, "_end_card", None) is None:
            self._end_card = self._make_end_card()

    def _drop_end_card(self) -> None:
        card, self._end_card = getattr(self, "_end_card", None), None
        if card is not None:
            card.drop()

    def _toggle_streaming(self) -> None:
        log.info("stream: %s asked (%s)", "go live" if self.streaming is None else "end", self._from())
        if self.streaming is None:
            self._start_streaming()
        else:
            self._stop_streaming()

    def _page_state(self) -> dict:
        """What Web page sources see in window.sprigcast: the bloom on air in each shape, which shape each page is
        shown in, and whether SprigCast is live or recording (app/browser_host.py)."""
        col = self.collection
        blooms, shapes = {}, {}
        sources = {s.id: s for s in col.sources}
        for canvas in col.canvases:
            if not canvas.enabled:
                continue
            scene = col.active_scene(canvas.id)
            if scene is None:
                continue
            blooms[canvas.id] = scene.name
            todo, seen = [scene], set()
            while todo:
                layout = todo.pop()
                if layout.id in seen:
                    continue
                seen.add(layout.id)
                for item in layout.items:
                    source = sources.get(item.source)
                    part = col.part_of(source) if source is not None else None
                    if part is not None:
                        todo.append(col.shape_for(part, canvas.id))
                    elif source is not None and source.kind == "browser":
                        shapes.setdefault(source.id, canvas.id)
        return {"blooms": blooms, "shapes": shapes, "streaming": self.streaming is not None,
                "recording": self.recording is not None}

    def _start_streaming(self, remote: bool = False, force: bool = False) -> dict:
        """Go live. From an app (remote) nothing ever waits on a pop-up: problems and the Stream doctor's
        warnings come back in the answer instead ({"problem"} / {"warnings"}), and force goes live past the
        warnings. Returns {"started": True, "warnings": [...]} when it went live."""
        outputs = [o for o in self.collection.outputs if o.type == "stream" and o.enabled]
        if not outputs:
            text = "Tick at least one place to stream to, or add one in Settings › Going Live › Destinations."
            if not remote:
                msgbox.information(self, tr("SprigCast"), tr(text))
            return {"problem": text}
        targets, problems = [], []
        for output in outputs:
            target, problem = self._stream_target(output, ask=not remote, quiet=remote)
            if problem:
                problems.append(problem)
            elif target is None:
                return {"problem": "Canceled."}  # the user chose not to go live
            else:
                targets.append(target)
        if problems:
            if not remote:
                msgbox.warning(self, tr("SprigCast"), "Not ready to go live:\n\n" + "\n".join(problems))
            return {"problem": "Not ready to go live: " + " ".join(problems)}
        from sprigcast.output.stream import same_key_warnings, used_key_places, used_key_warnings

        warnings: list[str] = []
        used = used_key_warnings(outputs)
        if used:
            log.info("going live: %d place(s) on a stream key a live already used (a fresh one is needed)", len(used))
        # (coordinator, 01-02: a move to the phone and back went on in one TikTok live on one key) an app going live,
        # a hand-off back included, is never held by it: only the PC's own Go Live asks
        same_key = same_key_warnings(targets) + ([] if remote else [tr(line) for line in used]) \
            + self._places_unreachable(targets)
        if remote:
            warnings = same_key + self._doctor_warnings()
            if warnings and not force:
                log.info("an app asked to go live; the Stream doctor said wait: %s", " | ".join(warnings))
                return {"warnings": warnings}
        elif not self._doctor_says_go(same_key, get_key=next((o.id for o in used_key_places(outputs)), None)
                                      if used else None):
            return {"problem": "Canceled."}
        self._say(tr("Connecting…"))
        self._wake_up()
        try:
            from sprigcast.app.output_page import stream_delay

            # A recording that runs already keeps its own encoders beside Twitch's, and so does one that doesn't use
            # the stream's settings.
            rec = self.collection.recording
            two_sets = self.recording is not None or not rec.same_as_stream and (
                rec.record_when_live or self.replay is not None)
            self.streaming = StreamSession.start(self.engine, targets,
                                                 resolve_codec(self.collection.stream_encoder, streaming=True),
                                                 self.collection.stream_encoder, delay_s=stream_delay(),
                                                 share_all=self.collection.recording.same_as_stream,
                                                 extra_tracks=self._stream_extra_tracks())
        except Exception as exc:
            self.streaming = None
            if not remote:
                msgbox.critical(self, tr("SprigCast"), tr("Could not go live:\n{exc}", exc=exc))
            else:
                self._say(tr("Could not go live: {exc}", exc=exc))
            return {"problem": f"Could not go live: {exc}"}
        self.live_side.set_live(True)
        self._blooms_live(True)
        self._note_viewers()
        plugin_hooks.output_changed("stream", getattr(self.streaming, "started_at", time.monotonic()))
        if getattr(self, "updater", None) is not None:  # an update pop-up that opened by itself doesn't stay up on air
            self.updater.on_air()
        from sprigcast.app import transitions_panel

        transitions_panel.set_quiet(True)  # its picture plays only when pointed at while live
        QTimer.singleShot(0, self._cheer_live)  # after Go Live has finished its own work
        # Chats still waiting for your stream to start look again once the platforms have noticed it.
        for seconds in (15, 45):
            QTimer.singleShot(seconds * 1000, self.chat_panel.hub.check_now)
        for preview in self.previews.values():
            preview.ring = theme.LIVE
            preview.update()
        from sprigcast.app.logbook import StreamReport

        self._stream_report = StreamReport(self.streaming, self.collection)
        from sprigcast.app.health import SessionHealth

        self._health = SessionHealth(self.streaming)
        services = {o.id: o for o in self.collection.outputs}
        self._live_on_twitch = any(getattr(services.get(t.output_id), "service", "") == "twitch" and
                                   getattr(services.get(t.output_id), "twitch_account", False) for t in targets)
        self._stream_status_at = 0.0
        self._refresh_stream_status()
        if two_sets and any(getattr(t, "enhanced", None) is not None for t in targets):
            self.encoders.make_room()
        self._record_with_stream()
        self._replay_with_stream()
        self._remind_pending_video("stream")
        self._note_keys_used(outputs)
        return {"started": True, "warnings": warnings}

    def _note_keys_used(self, outputs) -> None:
        """TikTok: the key this live went out on is used now (at its start and again at its end); a Go Live more
        than FRESH_AFTER_S after that says to get a fresh one."""
        from sprigcast.output.stream import FRESH_KEY_SERVICES

        used = [o for o in outputs if (o.service or "") in FRESH_KEY_SERVICES]
        for output in used:
            output.key_used_at = time.time()
        if used:
            self.collection.save_later(self.scenes_path)

    def _replay_with_stream(self) -> None:
        """Settings › App → "Start Instant replay when I go live"."""
        from sprigcast.app import features
        from sprigcast.app.settings_window import REPLAY_ON_LIVE

        if self.replay is None and features.on("clips") and QSettings().value(REPLAY_ON_LIVE, False, type=bool):
            self._toggle_replay(True)

    def _record_with_stream(self) -> None:
        """Settings › App → Going Live → "Record when I go live": the stream's own recording starts with it
        (from the stream's encoder when "Same as stream" is on too) and ends with it."""
        self._recording_for_stream = False
        if not self.collection.recording.record_when_live or self.recording is not None:
            return  # a recording you started yourself carries on as you left it
        answer = self._start_recording(remote=True, force=True)  # no pop-ups in the middle of going live
        self._recording_for_stream = bool(answer.get("started"))
        if not self._recording_for_stream:
            log.warning("record when live: %s", answer.get("problem", "didn't start"))
            self.statusBar().showMessage(tr("Live, but not recording: {value}", value=answer.get('problem', '')), 10000)

    def _stream_target(self, output, ask: bool = True, quiet: bool = False):
        """What going live sends to one place: (target, None), (None, problem), or (None, None) when the
        user said no to Twitch's question. ask=False (an app starting a place): no questions, one quality.
        quiet (an app going live): Enhanced Broadcasting still, but no questions (single quality if Twitch can't)."""
        service = SERVICES.get(output.service or "custom", SERVICES["custom"])
        server = service.server or output.server or service.default_server
        key = get_key(output.key_ref)
        if output.twitch_account and output.service == "twitch":
            key = self._fresh_twitch_key(output, key)
        elif output.service == "youtube" and output.account and key:
            key = self._fresh_youtube_key(output, key)
        canvas = next((c for c in self.collection.canvases if c.id == output.canvas and c.enabled), None)
        if not server:
            return None, f"{service.label}: paste the server URL in Settings › Going Live › Destinations"
        if not key:
            return None, f"{service.label}: add your stream key in Settings › Going Live › Destinations"
        if canvas is None:
            return None, f"{service.label}: the {output.canvas} canvas is not available"
        name = f"{service.label} ({canvas.id})" + (" test" if output.bandwidth_test and service.bandwidth_test else "")
        kbps = output.bitrate_kbps if output.ignore_recommendations else min(output.bitrate_kbps, service.max_kbps)
        target = StreamTarget(name, canvas, server, key, kbps, output.size, output.fps,
                              output.bandwidth_test and service.bandwidth_test, output_id=output.id,
                              auto_bitrate=output.auto_bitrate, max_kbps=service.max_kbps, audio_track=output.audio)
        if (ask or quiet) and output.enhanced and output.service == "twitch":
            return self._enhanced_target(output, target, quiet=quiet), None
        return target, None

    def start_place(self, output_id: str) -> str | None:
        """Send to one more place while live (apps: place.start). A problem, or None."""
        output = next((o for o in self.collection.outputs if o.id == output_id and o.type == "stream"), None)
        if output is None:
            return "No such place."
        if self.streaming is None:
            return "Not live."
        if self.streaming.find(output.id) is not None:
            return None  # already sending
        target, problem = self._stream_target(output, ask=False)
        if target is None:
            return problem or "Couldn't start it."
        from sprigcast.app.output_page import stream_delay

        try:
            self.streaming.add(target, resolve_codec(self.collection.stream_encoder, streaming=True),
                               self.collection.stream_encoder, delay_s=stream_delay())
        except Exception as exc:
            log.warning("could not start %s: %s", target.name, exc)
            return f"Couldn't start {target.name}: {exc}"
        from sprigcast.control.who import asker

        log.info("%s started %s while live", asker("the places list"), target.name)
        self._note_viewers()
        self._stream_status_at = 0.0
        self._refresh_stream_status()
        return None

    def _note_viewers(self) -> None:
        """Tell plugins whether this stream reaches a place viewers see: while every place is a test (Twitch's
        Test Only), plugins write nothing in chat, change no rewards and run no ads (plugin_hooks.live_for_viewers)."""
        session = self.streaming
        if session is None:
            return
        from sprigcast import chat_extras

        sending = {getattr(st, "output_id", None) for _, st in session.streamers}
        outputs = [o for o in self.collection.outputs if o.type == "stream" and o.id in sending]
        seen = None if not outputs else any(not chat_extras.test_only(o) for o in outputs)
        was = plugin_hooks.viewers_changed(seen)
        if seen is False and was is not False:
            log.info("streaming to Test Only places only: plugins stay quiet (no chat lines, rewards or ads)")

    def stop_place(self, output_id: str) -> str | None:
        """Stop one place while the rest stay live (apps: place.stop); the last one ends the stream."""
        if self.streaming is None:
            return "Not live."
        if self.streaming.find(output_id) is None:
            return None  # not sending there: nothing to stop
        if len(self.streaming.streamers) == 1:
            QTimer.singleShot(0, self._stop_streaming)  # just after replying, like stream.stop
            return None
        from sprigcast.control.who import asker

        self.streaming.drop(output_id)
        log.info("%s stopped %s while live", asker("the places list"), output_id)
        self._note_viewers()
        self._stream_status_at = 0.0
        self._refresh_stream_status()
        return None

    def _enhanced_target(self, output, target, quiet: bool = False):
        """Ask Twitch which qualities to send. Returns the target to use, or None to cancel going live.
        quiet: no questions (an app going live): single quality if it's unavailable, and Twitch's warnings logged."""
        from sprigcast import __version__
        from sprigcast.output import enhanced

        canvases = [target.canvas]
        if output.enhanced_vertical and not enhanced.vertical_allowed():
            log.info("Enhanced Broadcasting: the vertical canvas isn't sent to Twitch for now (%s=1 tries it)",
                     enhanced.VERTICAL_ENV)
        if enhanced.sends_vertical(output):
            vertical = next((c for c in self.collection.canvases if c.enabled and c.height > c.width
                             and c.id != target.canvas.id), None)
            if vertical is not None:
                canvases.append(vertical)
        self._say(tr("Asking Twitch for the Enhanced Broadcasting settings…"))
        try:
            request = enhanced.build_request(
                target.key, [enhanced.CanvasInfo(
                    c.width, c.height, (output.fps or c.fps) if c is target.canvas else c.fps,
                    enhanced.place_size(output.size, c) if c is target.canvas else
                    enhanced.extra_size(output.size, target.canvas, c)) for c in canvases], __version__,
                # Auto: two qualities a canvas (each more is another picture made and another encoder on the card;
                # at 4,500 kbps viewers lose little). A number picked in the place's settings wins.
                max_tracks=output.enhanced_max_tracks or enhanced.LIGHT_TRACKS * len(canvases),
                max_bitrate_kbps=output.enhanced_max_kbps or None,
            )
            log.info("Enhanced Broadcasting: asking Twitch for %s", enhanced.asked_line(request))
            from sprigcast.core.workers import wait_answering

            answer = wait_answering(enhanced.fetch_config, request)  # a web request: off the window's thread
            config = enhanced.parse_config(answer, target.key, pick_codec(),
                                           bandwidth_test=target.bandwidth_test)
        except Exception as exc:
            log.warning("Enhanced Broadcasting unavailable: %s", exc)
            if quiet:
                return target
            answer = msgbox.question(
                self, tr("SprigCast"),
                tr("Enhanced Broadcasting isn't available right now:\n\n{exc}\n\nGo live with a single quality instead?", exc=exc),
            )
            return target if answer == QMessageBox.StandardButton.Yes else None
        if config.warning and quiet:
            log.warning("Twitch says: %s (an app is going live, so no question)", config.warning)
        elif config.warning:
            answer = msgbox.question(self, tr("SprigCast"), tr("Twitch says:\n\n{warning}\n\nGo live anyway?", warning=config.warning))
            if answer != QMessageBox.StandardButton.Yes:
                return None
        log.info("Enhanced Broadcasting: %s", config.describe())
        log.info("Enhanced Broadcasting: Twitch asked for %s", enhanced.answer_summary(answer))
        fitted = enhanced.fit_to_limit(config, output.enhanced_max_kbps or 0)
        if fitted:
            log.info("Enhanced Broadcasting: %s", fitted)
        vertical = any(t.canvas_index > 0 for t in config.tracks)
        if enhanced.sends_vertical(output) and not vertical:
            # Twitch decides per channel and PC: a channel not yet allowed Dual Format, or a PC Twitch thinks can't
            # encode both, gets horizontal qualities only.
            why = ("Turn on a vertical canvas to send it to Twitch too." if len(canvases) < 2 else
                   "Twitch didn't ask for the vertical canvas this time, so it goes live horizontal only.")
            log.warning("Enhanced Broadcasting: vertical asked for but not sent (%s)", why)
            if not quiet:
                self.statusBar().showMessage(tr(why), 15000)
        target.name = f"Twitch Enhanced ({len(config.tracks)} qualities{', + vertical' if vertical else ''})"
        target.enhanced, target.canvases = config, canvases
        return target

    def _fresh_twitch_key(self, output, saved: str | None) -> str | None:
        """Ask Twitch for the current key (it changes if you reset it); fall back to the saved one."""
        from sprigcast.output import twitch_auth
        from sprigcast.output.keys import set_key

        self._say(tr("Getting your stream key from Twitch…"))
        try:
            from sprigcast.core.workers import wait_answering

            key = wait_answering(twitch_auth.fetch_stream_key)  # a web request: off the window's thread
        except Exception as exc:
            log.warning("could not fetch the Twitch stream key: %s", exc)
            self.statusBar().showMessage(tr("{exc} Using the saved stream key.", exc=exc), 15000)
            return saved
        if key != saved and output.key_ref:
            try:
                set_key(output.key_ref, key)
            except Exception as exc:
                log.warning("could not save the fetched Twitch key: %s", exc)
        return key

    def _reach_targets(self) -> list:
        """The switched-on places as preflight targets: their name as Destinations shows it, and their server."""
        streams = [o for o in self.collection.outputs if o.type == "stream"]
        targets = []
        for output in streams:
            service = SERVICES.get(output.service or "custom", SERVICES["custom"])
            server = service.server or output.server or service.default_server
            if not output.enabled or not server:
                continue
            name = service.label
            if sum(1 for o in streams if o.service == output.service) > 1:
                name += f" · {output.canvas.capitalize()}"
            targets.append(types.SimpleNamespace(name=name, server=server, output_id=output.id))
        return targets

    def _check_reach(self) -> None:
        """Try each switched-on place's server in the background (2 s at most). Only offline, on Live, shown."""
        if (self.streaming is not None or getattr(self, "mode", "") != "live" or not self.isVisible()
                or self.isMinimized() or (self._reach_job is not None and not self._reach_job.done())):
            return
        from sprigcast.core import workers
        from sprigcast.output import preflight

        targets = self._reach_targets()
        if not targets:
            self._show_reach({}, [])
            return
        self._reach_job = workers.run(lambda: (preflight.failing(targets), preflight.tried(targets)),
                                      name="place check")
        self._reach_poll.start()

    def _reach_done(self) -> None:
        job = self._reach_job
        if job is None or not job.done():
            return
        self._reach_poll.stop()
        if job.exception() is not None or self.streaming is not None:
            return
        from sprigcast.output import preflight

        failed, tried = job.result()
        unreachable = {t.output_id: why for sent, why in failed.values() for t in sent}
        if preflight.offline(failed, tried):
            lines = [machine_words("This PC can't reach the internet right now, so no place would connect.")]
        else:
            lines = [f"{' and '.join(t.name for t in sent)} would not connect: {where[0]} {why}."
                     for where, (sent, why) in failed.items()]
        if unreachable != self._unreachable:
            log.info("places that won't connect: %s", "; ".join(lines) or "none")
        self._show_reach(unreachable, lines, offline=preflight.offline(failed, tried))

    def _show_reach(self, unreachable: dict[str, str], lines: list[str], offline: bool = False) -> None:
        changed = unreachable != self._unreachable
        self._unreachable, self._unreachable_lines = unreachable, lines
        names = [t.name for t in self._reach_targets() if t.output_id in unreachable]
        self.live_side.set_unreachable(names, "\n".join(lines), "No internet" if offline else None)
        if changed:
            self._live_destinations()

    def _places_unreachable(self, targets) -> list[str]:
        """Going live: a line for each place whose server can't be reached right now (output/preflight.py; a
        connection is opened and closed, the key is never used). At most 2 s, with the window still answering.
        They show in the Stream doctor's card, or in the warnings an app gets, before anything is sent."""
        from sprigcast.output import preflight

        self._say(tr("Checking your places…"))
        try:
            from sprigcast.core.workers import wait_answering

            found = wait_answering(preflight.check_places, targets)
        except Exception as exc:  # noqa: BLE001 (the check failing never stops a stream)
            log.warning("could not check the places before going live: %s", exc)
            return []
        for line in found:
            log.warning("before going live: %s", line)
        return found

    def _fresh_youtube_key(self, output, saved: str) -> str:
        """A YouTube place whose key came from signing in: before going live, ask YouTube which key its stream
        is waiting on, since a channel can have several and a saved one can be an old one that shows nothing
        (it was refused five times, live 2026-11-21). Not signed in, or YouTube not answering: the saved key."""
        from sprigcast.output import service_signin, stream_details
        from sprigcast.output.keys import set_key

        if not stream_details.account("youtube"):
            return saved
        self._say(tr("Checking your stream key with YouTube…"))
        try:
            from sprigcast.core.workers import wait_answering

            fetched = wait_answering(service_signin.key_from_account, "youtube", output.canvas == "vertical", saved)
        except Exception as exc:  # noqa: BLE001 (any failure: go live with the saved key, as before)
            log.warning("could not check the YouTube stream key: %s", exc)
            return saved
        if not fetched.key or fetched.key == saved:
            return saved
        log.warning("YouTube (%s): the saved stream key isn't the one YouTube is waiting on; using the channel's "
                    "current key", output.canvas)
        self.statusBar().showMessage(tr("YouTube's stream key had changed. Using the current one."), 15000)
        if output.key_ref:
            try:
                set_key(output.key_ref, fetched.key)
            except Exception as exc:  # noqa: BLE001
                log.warning("could not save the fetched YouTube key: %s", exc)
        return fetched.key

    def _blooms_live(self, on: bool) -> None:
        """(Petal, build 16) the Blooms list's LIVE tag goes pink only while live."""
        from sprigcast.app import library

        library.set_live_now(on)
        log.info("blooms: the shown bloom's tag says %s", "LIVE" if on else "ON")
        tree = getattr(self, "scene_tree", None)
        if tree is not None:
            tree.viewport().update()

    def _stop_streaming(self) -> None:
        session, self.streaming = self.streaming, None
        if session is None:
            return
        self._blooms_live(False)
        self._drop_end_card()
        plugin_hooks.output_changed("stream", None)
        self._say(tr("Ending stream…"))
        session.stop(wait=False)  # the encoders and connections finish on their own thread
        ids = {getattr(st, "output_id", None) for _, st in session.streamers}
        self._note_keys_used([o for o in self.collection.outputs if o.id in ids])  # when its live on the key ended
        if getattr(self, "_recording_for_stream", False):
            self._recording_for_stream = False
            from sprigcast.app.settings_window import KEEP_RECORDING

            if self.recording is not None and not QSettings().value(KEEP_RECORDING, False, type=bool):
                self._stop_recording()  # it started with the stream: it ends with it (unless kept going)
        delayed = max((getattr(st, "delay_s", 0.0) for _, st in session.streamers), default=0.0)
        if delayed > 0:
            self.statusBar().showMessage(tr("Stream delay: the last {delayed} s still go out to viewers.", delayed=format(delayed, 'g')),
                                         int(delayed * 1000) + 3000)
        from sprigcast.app import transitions_panel

        transitions_panel.set_quiet(False)
        self.live_side.set_live(False)
        QTimer.singleShot(1500, self, self._check_reach)  # offline again: are the places still reachable?
        self._side_status("live", None)
        for preview in self.previews.values():
            preview.ring = None
            preview.update()
        self._refresh_stream_boxes()
        self.live_panel.set_clock("Offline", False)
        self._set_header_clock("Offline", False)
        self._live_destinations()  # "Offline · N ready to go live"
        seconds = int(session.elapsed)
        lines = [f"Offline. Last stream {seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"]
        lines += [st.summary() for _, st in session.streamers]
        # Places switched off before the end: their numbers too (the user's stream, 2026-11-27, ended with two of
        # its five places in the summary).
        lines += [f"{line} (switched off {at // 3600}:{at // 60 % 60:02d}:{at % 60:02d} in)"
                  for at, line in getattr(session, "left", [])]
        from sprigcast.output.stream import end_lines

        lines = end_lines(lines)  # one "never connected" a place (report SC-VCHAVB)
        late = int(getattr(session, "late", 0) or 0)
        if late and seconds:  # (Dew, owner's build 20: "0 dropped" said nothing of 2,432 frames drawn late)
            from sprigcast.core.scene import drawing_fps

            share = late / max(1.0, seconds * max(1, drawing_fps(self.collection.canvases)))
            lines.append(f"{late:,} frames drawn late ({share:.1%}): this {systems.MACHINE} couldn't draw"
                         " them on time, so the picture before stayed a moment longer")
        doctor.save_last_streams(QSettings(), session.streamers)
        from sprigcast.app import optimize

        streamers = [st for _, st in session.streamers]
        audio = self.collection.stream_encoder.audio_kbps
        proven = optimize.proven_kbps(streamers, audio, session.elapsed)
        # Each stream's outcome is kept too: Optimize plans from what real streams did, not the speed test alone
        optimize.remember_proven(QSettings(), proven, optimize.stream_outcome(streamers, audio, session.elapsed))
        if proven is not None:
            if proven:
                log.info("upload: this stream proved %d kbps fits", proven)
            else:
                trouble = optimize.network_trouble(streamers, time.monotonic() - session.elapsed)
                log.info("upload: this stream had network trouble: %s", " | ".join(trouble) or "no place said which")
        elif optimize.pc_was_the_trouble(streamers):  # the real cause first (accurate words, report 2026-12-13)
            trouble = optimize.network_trouble(streamers, time.monotonic() - session.elapsed)
            log.info("upload: this PC was too busy for this stream, not the network (the upload wasn't tested): %s",
                     " | ".join(trouble) or "no place said which")
        else:  # said too: a soak that left no line couldn't be told from one that never got here
            log.info("upload: this stream proves nothing (%d s, frames sent per place: %s)", seconds,
                     ", ".join(str(getattr(st, "frames", 0)) for st in streamers) or "none")
        self.statusBar().showMessage(tr(lines[0]), 10000)
        if seconds >= 60:  # not for a quick test that never really went out
            self._cheer_goodbye(seconds)
        for line in lines[1:]:
            log.info("stream summary: %s", line)
        from sprigcast.core.pacing import log_with_memory

        log_with_memory(log, "stream stopped; memory: %s")
        self._rest_soon()
        QTimer.singleShot(2000, self, self._new_look_after_stream)
        report, self._stream_report = getattr(self, "_stream_report", None), None
        if report is not None:
            report.finish(lines)
        # Help improve SprigCast (only when turned on): this stream's report and today's log, scrubbed, sent on a
        # worker. Asked once, after the first stream of a minute or more.
        from sprigcast.app import share_reports

        share_reports.send_after_stream(getattr(report, "path", None), seconds, collection=self.collection,
                                        written=getattr(report, "wait_written", None))
        if seconds >= share_reports.MIN_SECONDS and not share_reports.asked():
            QTimer.singleShot(share_reports.ASK_AFTER_MS, self, lambda: self._ask_to_share(seconds))
        health, self._health = getattr(self, "_health", None), None
        self.live_stage.card.set_notice("", "")
        if health is not None and seconds >= 10:  # not for a start that never got going
            health.finish(QSettings())
        self._show_last_stream()

    def _new_look_after_stream(self) -> None:
        """(user 2026-12-04) a theme or colors picked while live wait for the stream's end: painted in place now."""
        if self.streaming is not None:
            return
        from PySide6.QtWidgets import QApplication

        from sprigcast.app import restyle

        if restyle.look_waiting():
            restyle.apply_new_look(QApplication.instance())

    def _ask_to_share(self, seconds: float, tries: int = 0) -> None:
        """The one-time "Help improve SprigCast?" card, once SprigCast has settled after the stream and the person
        is looking at it: shown 2.5 s after a stream, the window didn't answer for 808 ms while it came up (PC,
        2026-11-21). Not while live or recording, with another pop-up open, or with another app in front."""
        from PySide6.QtWidgets import QApplication

        from sprigcast.app import share_reports

        from sprigcast.core import workers

        if self.streaming is not None or share_reports.asked():
            return  # asked after a later stream instead
        # Not inside a wait either: an app's stream.start waiting on the places opened the card there and hung
        # until a person answered it (sim PC, build 25, row 118).
        quiet = (self.recording is None and not workers.answering() and QApplication.activeModalWidget() is None
                 and self.isActiveWindow())
        if not quiet:
            if tries < share_reports.ASK_TRIES:
                QTimer.singleShot(share_reports.ASK_AFTER_MS, self, lambda: self._ask_to_share(seconds, tries + 1))
            return
        if share_reports.maybe_ask(self, seconds):
            self.statusBar().showMessage(tr("Thank you! A summary goes to the developer after each stream."), 8000)

    def _refresh_stream_status(self) -> None:
        now = time.monotonic()
        if now - self._stream_status_at < 1.0:
            return  # bitrate is measured over about a second
        self._stream_status_at = now
        session = self.streaming
        seconds = int(session.elapsed)
        clock = f"● LIVE {seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
        states, worst = {}, "good"
        rank = {"good": 0, "warning": 1, "bad": 2}
        for _, st in session.streamers:
            level, text = live_line(st)
            states[getattr(st, "output_id", st.name)] = (level, text)
            worst = max(worst, level, key=lambda lv: rank.get(lv, 0))
        if not theme.bursting():  # a pop-up being made: next second's (65 ms under Hotkeys on the PC)
            self._live_destinations({k: v[0] for k, v in states.items()},
                                    {k: v[1].split(" · ")[0] for k, v in states.items()})
        report = getattr(self, "_stream_report", None)
        if report is not None:
            try:
                report.tick(self._last_stats)
            except Exception:
                log.exception("stream report")
        health = getattr(self, "_health", None)
        if health is not None:
            from sprigcast.app.health import notice

            try:
                health.tick()
            except Exception:
                log.exception("stream health")
            self.live_stage.card.set_notice(*reversed(notice(session.streamers)))
        self.live_panel.set_clock(clock, True)
        import re

        sending = [int(m.group(1)) for _level, text in states.values() if (m := re.match(r"(\d+) kbps", text))]
        # How many places are getting the stream (the upload they add up to is in the tooltip).
        details = f"{len(sending)} of {len(states)} sending" if sending else ""
        if worst != "good":
            details = "  ·  ".join(filter(None, [details, "check Destinations"]))
        self._side_status("live", seconds, details, worst != "good")
        if sending:
            self.mode_clock.setToolTip(tr("{value} Mbps up in all", value=format(sum(sending) / 1000, '.1f')))

    # Hotkeys -----------------------------------------------------------------

    def _sync_push_key(self) -> None:
        """Push to talk listens for its key only while it's on (Tools → Sound → Devices)."""
        push = getattr(self, "push_key", None)
        if push is not None:
            audio = self.collection.audio
            push.apply(audio.push_key, active=audio.push_mode != "off")

    def _apply_hotkeys(self) -> None:
        self._keys_applied = live = self.collection.live_hotkeys()
        self.hotkeys.apply(live)
        stale = self.collection.keys_aimed_at_nothing()
        if stale != getattr(self, "_keys_stale", []):  # said once, when they change (Dew, build 15)
            self._keys_stale = stale
            if stale:
                log.warning("hotkeys: %d saved key(s) name a sprig or thing the garden no longer has: %s",
                            len(stale), ", ".join(stale[:8]) + (" ..." if len(stale) > 8 else ""))
        if self.collection.hotkeys and self.hotkeys.mode == "window":
            self.statusBar().showMessage(tr("Global hotkeys aren't available here; they work while SprigCast is focused."), 10000)

    # Settings window -------------------------------------------------------------

    def _account_clicked(self) -> None:
        """Signed out: Sign In at once. Signed in: the account's menu under the picture, right edges in line."""
        from sprigcast.app import account_link as account
        from sprigcast.app import account_ui

        if not account.signed_in():
            account_ui.sign_in(self)
            return
        button = self.account_button
        menu = account_ui.account_menu(self, lambda: self._open_settings("Account"),
                                       lambda: account_ui._try(self, account.back_up_now), account.sign_out)
        button.open = True
        button.update()
        try:
            menu.exec(button.mapToGlobal(QPoint(button.width() - account_ui.MENU_WIDE, button.height() + 6)))
        finally:
            button.open = False
            button.update()
            menu.deleteLater()

    def _account_start(self) -> None:
        """(Root's client) the account's own work: busy while live or recording, a backup after a change (its
        tick, on a worker), and the account read once at start."""
        from sprigcast.app import account_link

        try:
            client = account_link.one()
        except account_link.NotReady:
            return
        client.busy = lambda: self.streaming is not None or self.recording is not None
        self._account_seen = self._account_stamp()
        threading.Thread(target=self._account_read, name="account read", daemon=True).start()
        self._account_watch.start()

    @staticmethod
    def _account_read() -> None:
        from sprigcast.app import account_link

        try:
            if account_link.one().signed_in():
                account_link.one().refresh()
                account_link.fetch_pictures()
        except Exception:  # noqa: BLE001 (offline at start: the menu shows the last words it has)
            log.info("account: couldn't read the account at start", exc_info=True)

    def _account_stamp(self) -> tuple:
        """When the garden and the settings were last written: a change means a backup is due."""
        from PySide6.QtCore import QSettings

        stamps = []
        for path in (self.scenes_path, Path(QSettings().fileName())):
            try:
                stamps.append(path.stat().st_mtime)
            except OSError:
                stamps.append(0.0)
        return tuple(stamps)

    def _account_tick(self) -> None:
        from sprigcast.app import account_link

        client = account_link.one()
        if not client.signed_in():
            return
        stamp = self._account_stamp()
        if stamp != getattr(self, "_account_seen", None):
            self._account_seen = stamp
            client.something_changed()
        threading.Thread(target=client.tick, name="account backup", daemon=True).start()

    def _gear_clicked(self) -> None:
        log.info("settings: gear clicked (window %s)", "active" if self.isActiveWindow() else "not active")
        self._open_settings()

    def _open_settings(self, tab: str = "My Setup", output_id: str | None = None) -> bool | None:
        """Open Settings and wait for it. True when something was saved (Apply or Save), False when it was
        closed without; None when no Settings window of this call was shown and closed."""
        from sprigcast.core import workers

        if workers.when_free(lambda: self._open_settings(tab, output_id)):
            return  # mid-wait (a Control API screenshot, say): opens the moment it's done
        # (not the off-screen warm-up one: a gear click in its 2 s did nothing, "already open")
        open_now = next((w for w in QApplication.topLevelWidgets() if isinstance(w, SettingsWindow) and w.isVisible()
                         and not w.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)), None)
        if open_now is not None:  # already open (behind another window, say): bring it forward
            log.info("settings: already open, brought forward")
            open_now.raise_()
            open_now.activateWindow()
            return
        if tab == "Plugins":  # a window of its own; older links still land there
            self.open_plugin_store()
            return
        from sprigcast.app.settings_window import sound_page

        if sound_page(tab):  # so has Sound (0.7)
            self.open_sound(sound_page(tab))
            return
        self._clips_before = self._clip_key()
        window = SettingsWindow(
            self.collection,
            default_recordings_folder=self._default_recordings_folder(),
            encoder=codec_label(pick_codec()),
            streaming=self.streaming is not None,
            recording=self.recording is not None,
            live_places=self._sending_ids(),
            control=self.control,
            check_updates=lambda: self.updater.check(manual=True),
            tab=tab,
            parent=self,
            fill_after_show=True,  # the window is up at once; its page fills in just after
        )
        if output_id == "new":
            window.soon(window.add_place)
        elif output_id:
            window.soon(lambda: window.open_place(output_id))
        window.applied.connect(self._after_settings)
        saved = []
        window.applied.connect(lambda: saved.append(True))
        window.on_sound = lambda settings, page: self.open_sound(page, parent=settings)
        window.on_clear_data = self.clear_all_data

        def import_from(settings) -> None:
            settings.reject()  # first: an import switches gardens, and Settings must not save over it
            QTimer.singleShot(0, self, self.gardens.choose_import)

        window.on_import = import_from
        window.on_export_settings = lambda settings: self.export_settings(over=settings)

        def import_choices(settings) -> None:
            settings.reject()  # first: Settings must not save over what's coming in
            QTimer.singleShot(0, self, self.import_settings)

        window.on_import_settings = import_choices

        def tikfinity_over(settings) -> None:
            from sprigcast.app.tikfinity_card import TikFinityWindow

            modal(TikFinityWindow(settings))  # one of its own over Settings: the Tools one would be behind it

        window.on_tikfinity = tikfinity_over
        window.optimize_requested.connect(lambda: QTimer.singleShot(0, self, self.open_optimizer))
        window.stream_setup_requested.connect(lambda: QTimer.singleShot(0, self, self.open_stream_setup))
        window.restart_requested.connect(lambda: QTimer.singleShot(0, self, self.restart_app))
        window.go_back_requested.connect(lambda: QTimer.singleShot(0, self, self.go_back_a_version))
        window.back_to_stable_requested.connect(lambda: QTimer.singleShot(0, self, self.back_to_stable))
        modal(window)
        from sprigcast.app.settings_window import language_waiting

        if saved and language_waiting():  # saved and closed: said here, with the way to do it (Dew's row 107)
            self._saved_note(tr("Language changes after a restart"), link="Restart now",
                             on_click=lambda: QTimer.singleShot(0, self, self.restart_app), ms=20000)
        return bool(saved)


    def export_settings(self, path: str | None = None, over: QWidget | None = None) -> bool:
        """Export settings: your choices in one file (never keys, sign-ins or passwords). over: the open Settings,
        so the file picker comes up in front of it."""
        from PySide6.QtWidgets import QFileDialog

        from sprigcast.app import settings_file

        if path is None:
            start = str(Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))
                        / "SprigCast settings.json")
            path, _ = QFileDialog.getSaveFileName(over or self, tt("Save Settings to a File"), start, tr("SprigCast settings (*.json)"))
        if not path:
            return False
        try:
            settings_file.export_settings(self.collection, Path(path))
        except OSError as exc:
            msgbox.warning(over or self, tt("Save Settings to a File"), tr("Couldn't save it: {exc}", exc=exc))
            return False
        self._saved_note(tr("Settings saved to a file"), Path(path).parent,
                         detail="Your choices only: no gardens, blooms, sprigs, stream keys or passwords")
        return True

    def import_settings(self, path: str | None = None) -> bool:
        """File → Import settings: take another setup's choices (this PC's keys and sign-ins stay)."""
        from PySide6.QtWidgets import QFileDialog

        from sprigcast.app import settings_file

        if self.streaming is not None or self.recording is not None:
            msgbox.information(self, tt("Load Settings from a File"), tr("Stop streaming and recording first."))
            return False
        if path is None:
            start = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
            path, _ = QFileDialog.getOpenFileName(self, tt("Load Settings from a File"), start, tr("SprigCast settings (*.json)"))
        if not path:
            return False
        try:
            done = settings_file.import_settings(self.collection, Path(path))
        except ValueError as exc:
            msgbox.warning(self, tt("Load Settings from a File"), str(exc))
            return False
        log.info("settings imported from %s: %s", Path(path).name, ", ".join(done) or "nothing")
        self.collection.save(self.scenes_path)
        self._after_settings()
        self._saved_note(tr("Settings loaded from a file"), detail=", ".join(done) or "Nothing in it to change")
        return True

    def open_hotkeys(self) -> None:
        """Settings → Hotkeys."""
        self._open_settings("Hotkeys")

    def open_sprouts(self) -> None:
        """Tools → Sprouts (0.8): When something happens, Do these steps (app/sprouts_window.py on sprigcast/sprouts.py)."""
        from sprigcast.app.sprouts_window import open_sprouts

        open_sprouts(self)

    def open_plugin_store(self, find: str = "") -> None:
        """Tools › Plugins › Plugin Store: the Plugins window on its Store. find: shown searched for that plugin (a
        Sprout step's Add Plugin)."""
        self.open_plugins("store", find)

    def _game_pictures(self) -> None:
        """The big pictures of the games already added, when this PC doesn't have them (app/art_fetch.py)."""
        from sprigcast import art_packs, plugin_store

        if self.plugins_dir is None:
            return
        for plugin_id in sorted({p for _folders, plugins in art_packs.PACKS.values() for p in plugins}):
            if plugin_store.installed_path(self.plugins_dir, plugin_id).is_file():
                self.art_fetcher.want(plugin_id)

    def open_plugins(self, page: str = "yours", find: str = "") -> None:
        """Tools › Plugins: Your Plugins as cards, and the Store (app/plugins_window.py)."""
        from sprigcast.app.plugins_window import PluginsWindow, after_closing

        card = PluginsWindow(self, page)
        card._find = find  # the Store searched for that plugin once it's made
        modal(card)
        after_closing(self, card)

    def open_brand_kit(self) -> None:
        """Tools → Brand Kit: colours, fonts and pictures every card's Style can use by name, with Seeds and Lights
        in the same window (app/brand_kit_window.py). Cards using brand-… names follow the kit when it closes."""
        from sprigcast.app.brand_kit_window import open_brand_kit

        open_brand_kit(self, "brand")

    def open_moderation(self, page: str = "home") -> None:
        """Tools → Chat → Moderation: the Chat window on Moderation's Home (user 2026-12-28, Petal pc-08)."""
        from sprigcast.app.chat_window import open_chat

        open_chat(self, page)

    def open_rewards(self) -> None:
        """Tools → Chat → Rewards: your channel point rewards on Twitch and Kick (app/rewards_window.py)."""
        from sprigcast.app.chat_window import open_chat

        open_chat(self, "rewards")  # (0.8, Petal settings-07 item 1) one Chat window

    def open_phone_guests(self, page: str = "") -> None:
        """Tools › Phone & Guests: Your Phones, Add a Phone and Guest Link in one window (app/phone_guests.py)."""
        from sprigcast.app.phone_guests import open_phone_guests

        open_phone_guests(self, page)

    def open_phone_chat(self) -> None:
        """Pair a phone: Phone & Guests' Add a Phone page (the phone leaf's "Pair a Phone" opens it too)."""
        self.open_phone_guests("add")

    def open_chat_bot(self, page: str = "commands") -> None:
        """Tools → Chat → Chat Bot: SprigCast's own small chat bot (app/chat_bot_window.py on sprigcast/chat_bot.py).
        page "ignore": straight to its Ignore List tab."""
        from sprigcast.app.chat_window import open_chat, page_for

        open_chat(self, *page_for(page))  # (0.8, Petal settings-07 item 1) one Chat window

    def open_ai(self, page: str = "replies") -> None:
        """Tools → Chat → AI (0.7): free AI replies, Chat Summary and Chat Memory (app/ai_window.py on sprigcast/chat_ai.py).
        Help's "Go There" for docs/help/ai.md opens it too."""
        from sprigcast.app.chat_window import open_chat, page_for

        open_chat(self, *page_for(page, ai=True))  # (0.8, Petal settings-07 item 1) one Chat window

    def open_voices(self, page: str = "store") -> None:
        """Tools → Voices (0.8): the voice store, your voices and your own."""
        from sprigcast.app.voices_window import open_voices
        from sprigcast.core import workers

        if workers.when_free(lambda: self.open_voices(page)):
            return
        open_voices(self, page)

    def open_sound(self, page: str = "devices", parent: QWidget | None = None) -> None:
        """Tools → Sound (0.7): devices, App Split, the loudness meter, all sounds, ducking and tracks."""
        from sprigcast.core import workers
        from sprigcast.app.sound_window import open_sound

        if workers.when_free(lambda: self.open_sound(page)):
            return  # mid-wait (a Control API screenshot, say): opens the moment it's done
        open_sound(self, page, parent)

    def open_audio_split(self) -> None:
        """Tools → Sound → App Split (0.6): sound split into channels, each with its own headphone volume."""
        self.open_sound("split")

    def open_help(self, words: str = "") -> None:
        """Help → Search Help (A3): SprigCast's help, searched and read offline (app/help_window.py)."""
        from sprigcast.app.help_window import open_help

        open_help(self, words)

    def open_twitch_extension(self):
        """Tools → Twitch Extension: pair the SprigCast Twitch extension and see what it shows (app/extension_window.py)."""
        from sprigcast.app.extension_window import open_twitch_extension

        return open_twitch_extension(self)

    def open_tikfinity(self):
        """Tools → Chat → TikFinity: TikTok chat and events through the TikFinity app (app/tikfinity_card.py)."""
        from sprigcast.app.tikfinity_card import open_tikfinity

        return open_tikfinity(self)

    def _tikfinity_changed(self) -> None:
        """The TikFinity switch moved: chats are read again (TikTok joins or leaves) and plugin locks look again."""
        panel = getattr(self, "chat_panel", None)
        if panel is not None:
            panel.hub.refresh()
        self._events_wanted()
        self._tikfinity_send()

    def _tiktok_lost(self, why: str) -> None:
        """TikTok replies aren't getting out (New Year live 2026-12-31: TikFinity was closed and nobody was told)."""
        self.statusBar().showMessage(tr(why), 30000)

    def _tikfinity_send(self) -> None:
        """TikTok chat writing (chat/tikfinity_send.py) runs only while both TikFinity switches are on."""
        from sprigcast.chat import tikfinity_send

        tikfinity_send.ON_LOST[0] = lambda why: QTimer.singleShot(0, self, lambda: self._tiktok_lost(why))
        try:
            tikfinity_send.sync()
        except Exception:  # noqa: BLE001 (writing in TikTok chat is optional; reading carries on)
            log.exception("tiktok send: couldn't start")

    def open_lights(self):
        """Tools → Brand Kit → Lights (0.7): Wi-Fi lights on/off, brightness and temperature."""
        from sprigcast.app.brand_kit_window import open_brand_kit

        return open_brand_kit(self, "lights")

    def open_loudness(self) -> None:
        """Tools → Sound → Loudness (P3): the stream's loudness against a Podcast or YouTube target."""
        self.open_sound("loudness")

    def open_seeds(self) -> None:
        """Tools → Brand Kit → Seeds."""
        if self.seeds is None:
            self.statusBar().showMessage(tr("Seeds are off in safe mode."), 8000)
            return
        from sprigcast.app.brand_kit_window import open_brand_kit

        open_brand_kit(self, "seeds")

    def back_to_stable(self) -> None:
        """A test build's Settings > Updates > Go Back to Stable (user 2026-12-10): the updater offers the newest stable
        version and installs it over this one. Never while live or recording."""
        if self.streaming is not None or self.recording is not None:
            self.statusBar().showMessage(tr("Stop streaming and recording first, then go back."), 10000)
            return
        self.updater.back_to_stable()

    def go_back_a_version(self) -> None:
        """(S3) Settings' Go Back: the swap helper waits for this copy to close, swaps the program folders and opens
        the kept version. Never while live or recording."""
        if self.streaming is not None or self.recording is not None:
            self.statusBar().showMessage(tr("Stop streaming and recording first, then go back."), 10000)
            return
        from sprigcast import go_back

        try:
            started = go_back.start(os.getpid())
        except OSError:
            log.warning("go back: the helper didn't start", exc_info=True)
            started = False
        if not started:
            self.statusBar().showMessage(tr("Couldn't go back: the earlier version isn't there any more."), 10000)
            return
        self.close()

    def restart_app(self) -> None:
        """Close and start again (Settings' Restart now, for canvas changes). Never while live or recording."""
        if self.streaming is not None or self.recording is not None:
            self.statusBar().showMessage(tr("Stop streaming and recording first, then restart."), 10000)
            return
        app = QApplication.instance()
        app.setProperty("sprigcast_restart", True)  # main() starts the new copy once this one has let go
        if sys.platform != "win32":
            from sprigcast.app.restart import start_after_exit

            app.setProperty("sprigcast_restart_waiting", start_after_exit())
        self.close()

    def _poll_camera(self) -> None:
        """Once a second while SprigCast Camera is on: feed it, and send the sound along while an app watches."""
        if self.camera is None:
            self.engine.set_sound_out(None)
            return
        self.camera.poll()
        self.engine.set_sound_out(self._camera_sound_device() if self.camera.watched else None)

    def _camera_sound_device(self) -> str | None:
        """Settings › Canvas › Virtual Camera → Sound to, unless SprigCast also captures that device (an echo)."""
        from sprigcast.app.output_page import camera_sound

        device = camera_sound()
        if not device:
            return None
        captured = {str(s.settings.get("device", "")) for s in self.collection.sources_in_use() if s.kind == "audio_output"}
        if device in captured:
            if not getattr(self, "_sound_echo_said", False):
                self._sound_echo_said = True
                self._say(tr("Camera sound not sent: {device} is captured as desktop sound, so it would echo", device=device))
            return None
        self._sound_echo_said = False
        return device

    def _sync_camera(self) -> None:
        """Turn SprigCast Camera on or off to match Settings (it's only added while SprigCast runs)."""
        from sprigcast.app.output_page import camera_choice, camera_wanted
        from sprigcast.output import virtualcam

        from sprigcast.app import features

        virtualcam.look_ahead()  # the camera window then opens without reading the camera's files
        if features.on("camera") and camera_wanted() and not virtualcam.installed_known():
            # A Mac's first look runs a helper: on the window's thread it froze it 1.7 s (Dew row 172). The
            # worker look_ahead started answers soon; looked at again then.
            QTimer.singleShot(250, self, self._sync_camera)
            return
        want = (features.on("camera") and camera_wanted() and virtualcam.supported()[0]
                and virtualcam.installed())
        if want and self.camera is None:
            camera = virtualcam.VirtualCamera(self.engine, lambda: self.collection.canvases, choice=camera_choice,
                                              scenes=lambda: self.collection.scenes)
            if camera.start():
                self.camera = camera
                self._camera_timer.start()
                self._say(tr("SprigCast Camera is on"))
                # Turned on by itself (at start): an older camera than this build ships was never offered its
                # update, since updates skip Setup's prompt (#987). Ask once, a little after start.
                QTimer.singleShot(self.CAMERA_UPDATE_OFFER_MS, self._offer_camera_update)
            else:
                self._say(camera.error)
                self._camera_error = camera.error
        elif not want and self.camera is not None:
            self._camera_timer.stop()
            self.camera.stop()
            self.camera = None
            self.engine.set_sound_out(None)
        if self.camera is not None:
            self._camera_error = ""
        self.live_side.set_camera(self.camera is not None, getattr(self, "_camera_error", ""))

    def _toggle_camera(self) -> None:
        """Live's Virtual camera button: the same switch as Settings › Canvas › Virtual Camera."""
        from PySide6.QtCore import QSettings

        from sprigcast.app.output_page import CAMERA_ON
        from sprigcast.output import virtualcam

        from sprigcast.app import features

        turn_on = self.camera is None
        if turn_on and not features.on("camera"):
            self._say(tr(features.OFF_NOTE["camera"]))
            return
        self._camera_error = self._guide_camera() if turn_on else ""
        QSettings().setValue(CAMERA_ON, turn_on and not self._camera_error)
        self._sync_camera()
        if turn_on and self.camera is None:  # it didn't start: leave the switch off so the button matches
            QSettings().setValue(CAMERA_ON, False)
            self._camera_error = self._camera_error or "The camera didn't start."
            self.live_side.set_camera(False, self._camera_error)
            self._say(self._camera_error)
            if virtualcam.state.privacy_failed:  # Windows said no when it started: show the switch to flip
                self._offer_camera_privacy(virtualcam.privacy_block() or virtualcam.PRIVACY_HINT)

    CAMERA_SETUP_WAIT_S = 30.0
    CAMERA_SETUP_WAIT_MAC_S = 120.0
    CAMERA_UPDATE_OFFER_MS = 8000
    CAMERA_UPDATE_SKIPPED = "camera/update_skipped"  # the bundled camera someone said "Not now" to

    def _offer_camera_update(self) -> None:
        """SprigCast Camera is set up but older than the one this build ships: offer the update (one Windows
        prompt), with context. "Not now" is remembered for this camera; the gear beside Virtual camera still
        has the repair."""
        from sprigcast.output import virtualcam

        if self.camera is None or not virtualcam.needs_update() or QApplication.activeModalWidget() is not None:
            return
        src = virtualcam.bundled_dll()
        try:
            stat = src.stat() if src else None
        except OSError:
            stat = None
        key = f"{stat.st_size}:{stat.st_mtime_ns}" if stat else ""
        if key and QSettings().value(self.CAMERA_UPDATE_SKIPPED, "", type=str) == key:
            return
        box = msgbox.MessageCard(tr("SprigCast Camera"), tr("SprigCast Camera has an update.\nWindows will ask for "
                                 "permission. Apps using the camera may need to reopen it."), self)
        log.info("camera: update offered (SprigCast Camera is older than this build's)")
        later = box.add_button(tr("Not now"))
        update = box.add_button(tr("Update"), primary=True)
        modal(box)
        if box.clicked is update:
            log.info("camera: update offered and accepted")
            if not virtualcam.set_up():
                self._say(tr("SprigCast Camera wasn't updated. Use the gear beside Virtual camera to try again."))
        elif box.clicked is later or box.clicked is None:
            log.info("camera: update offered, not now")
            if key:
                QSettings().setValue(self.CAMERA_UPDATE_SKIPPED, key)

    def _guide_camera(self) -> str:
        """Turning the virtual camera on: set it up once if needed (one Windows prompt), check that Windows'
        camera privacy lets desktop apps in, and say plainly what to do when something is in the way.
        Returns what's wrong ('' when it can start)."""
        import time

        from sprigcast.output import virtualcam

        ok, why = virtualcam.supported()
        if not ok:
            return why
        if not virtualcam.installed() or virtualcam.needs_update():
            fresh = not virtualcam.installed()
            answer = msgbox.question(
                self, tr("SprigCast Camera"),
                ("SprigCast Camera needs setting up once so other apps can see it."
                 if fresh else "SprigCast Camera needs a quick update.")
                + ("\nmacOS will ask you to allow it in System Settings." if systems.is_mac() else
                   systems.on_windows("\nWindows will ask for permission.",
                                      "\nYour system will ask for your password.")),
                QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
            if answer != QMessageBox.StandardButton.Ok:
                return "The camera isn't set up yet." if fresh else ""
            if not virtualcam.set_up():
                return systems.on_windows("Setup didn't start. Try again and allow Windows' prompt.",
                                          "Setup didn't start. Try again and enter your password.")
            if fresh:  # the prompt runs on its own: wait for the camera to appear
                # (on a Mac the person goes to System Settings and switches it on, which takes longer)
                end = time.monotonic() + (self.CAMERA_SETUP_WAIT_MAC_S if systems.is_mac() else
                                          self.CAMERA_SETUP_WAIT_S)
                while not virtualcam.installed() and time.monotonic() < end:
                    QApplication.processEvents()
                    time.sleep(0.1)
                if not virtualcam.installed():
                    if systems.is_mac():
                        return ("Setup didn't finish. In System Settings › General › Login Items & Extensions, "
                                "switch on SprigCast Camera, then try again.")
                    return systems.on_windows("Setup didn't finish. Try again and allow Windows' prompt.",
                                              "Setup didn't finish. Try again and enter your password.")
        blocked = virtualcam.privacy_block()
        if blocked:
            self._offer_camera_privacy(blocked)
            return f"{blocked} Turn on camera access for desktop apps, then try again."
        return ""

    def _offer_camera_privacy(self, why: str) -> None:
        from sprigcast.output import virtualcam

        box = msgbox.MessageCard(tr("SprigCast Camera"), tr("{why}\nIn Windows Settings, turn on Camera access and Let desktop apps access your camera.", why=why), self)
        box.add_button(tr("Close"))
        open_button = box.add_button(tr("Open camera settings"), primary=True)
        modal(box)
        if box.clicked is open_button:
            virtualcam.open_privacy_settings()

    def _camera_settings(self) -> None:
        """The gear beside Virtual camera: a small pop-up to pick what it shows."""
        from sprigcast.app.camera_popup import camera_popup
        from sprigcast.output import virtualcam

        ok = virtualcam.supported()[0]
        repair = virtualcam.set_up if ok and (not virtualcam.installed() or virtualcam.needs_update()) else None
        status = getattr(self, "_camera_error", "") if self.camera is None else ""
        pop = camera_popup(self.collection, self, repair, status)
        modal(pop)

    def _after_settings(self) -> None:
        """Settings were applied: save, and bring every dock up to date."""
        self._keep_path_file()  # places added, removed or edited: in the path's own file right away
        from sprigcast.app import privacy

        if privacy.supported():
            privacy.apply_to(self)  # Hide from screen capture, as just set
            self._privacy_to_open_windows()
        self.tray.sync()  # Show in the tray, as just set
        self._apply_preview_settings()  # Show what's outside the canvas, as just set
        clips = getattr(self, "_clips_before", None)
        if clips is not None:
            self._restart_clips_if_changed(clips)
            rec = self.collection.recording
            self._clips_before = self._clip_key()
        self._apply_features()
        self.live_side.set_clip(self.replay is not None, self.collection.recording.replay_seconds)
        from sprigcast.app.theme import apply_theme

        apply_theme(QApplication.instance())
        from sprigcast.app.settings_window import sleep_policy

        self.engine.sleep_policy = sleep_policy()
        self._preview_live = None  # read again (Preview while live)
        self._sync_canvas_choice()  # Settings → Video may have switched a canvas on or off (and sizes changed)
        self._sync_camera()
        self._changed()
        self._refresh_stream_boxes()
        self._updating = True
        self._updating = False
        self._refresh_audio()
        self._apply_hotkeys()
        from sprigcast.app.control_server import apply_settings

        apply_settings(self.control, self)
        from sprigcast.app import settings_keeper
        from sprigcast.app.main import config_dir

        settings_keeper.keep_aside_soon(config_dir())  # the copy that brings settings back if they go missing

    def _apply_features(self) -> None:
        """Settings › App → Startup: a feature that's off leaves Live's bar and stops (nothing kept loaded)."""
        from sprigcast.app import features

        clips, camera = features.on("clips"), features.on("camera")
        if not clips and getattr(self, "replay", None) is not None:
            self._toggle_replay(False)
        self.live_side.clip.setVisible(clips)
        for w in (self.live_side.camera, self.live_side.camera_settings, self.live_side.camera_box):
            w.setVisible(camera)
        if not camera:
            self.live_side.camera_note.setVisible(False)
        # _sync_camera (run next by _after_settings, and at start) lets the camera go when it's off

    REST_AFTER_MS = 10_000

    def _hand_popup_memory_back(self) -> None:
        """Big pop-ups give their memory back when they close, never while something is going out (U3)."""
        from sprigcast.app import modal
        from sprigcast.core import pacing

        pacing.set_popup_busy(self._busy_with_outputs)
        pacing.set_window_open(modal.is_open)  # its parts stay where they can be freed once it closes

    def _rest_soon(self) -> None:
        """A recording, the stream or clips just stopped: once nothing is left running, give memory back.

        One timer for all of them: stopping everything at once stops several outputs, and the soak ran
        the clean-up three times in 0.4 s, once for each."""
        timer = getattr(self, "_rest_timer", None)
        if timer is None:
            timer = self._rest_timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._rest_if_idle)
        timer.start(self.REST_AFTER_MS)

    def _rest_if_idle(self) -> None:
        """Nothing is being recorded, streamed or kept for clips: let go of what the show left behind.

        After a 2-hour soak the app sat at ~415 MB at rest against ~200 MB fresh, flat for an hour: pages
        touched during the show (encoders, the clips buffer, frames in flight) and cached plugin art.
        Python's clean-up here only looks at what was made since its last tidy, a few ms. Looking through
        everything (pacing.settle) took 191 ms after the soak, 22 late preview frames, so that waits
        until SprigCast is minimized (see changeEvent)."""
        if self._busy_with_outputs():
            return
        from sprigcast.core import painted, pacing

        painted.forget_art()
        if getattr(self, "_garden_left", False):
            # A garden switch: the old garden's leaves, plugin cards and pages sit in reference cycles that tidy()
            # had already frozen, so only a look through everything frees them, and until then the heaps can't
            # give them back (PC build 6: 354 MB before Test Garden, ~790 MB private / 849 MB committed back in
            # Main 3 minutes later, as SprigCast wasn't minimized). Once per switch, at rest, nothing going out.
            self._garden_left = False
            before = pacing.private_mb()
            ms = pacing.settle()
            # (Dew, build 16: said 16 min after the switch, it read as if the switch had just come) how long since
            since = time.monotonic() - getattr(self, "_garden_left_at", time.monotonic())
            log.info("at rest %.0f min after a garden switch: looked through everything in %.0f ms (private %.0f MB "
                     "before)", since / 60, ms, before)
        else:
            pacing.tidy()
        self._sweep_due = True
        if self.isMinimized():
            self._sweep_if_due()
        pacing.trim_working_set_later(lambda trimmed: log.info(
            "at rest: let go of what the show held%s; memory: %s",
            " (and handed unused pages back to Windows)" if trimmed else "", pacing.memory_line()), compact=True)

    REST_AFTER_QUIET_S = 10.0

    def _going_out(self) -> bool:
        """Anything leaving SprigCast that wants the boosts: live, recording, clips, or SprigCast Camera watched."""
        camera = self.camera
        return self._busy_with_outputs() or bool(camera is not None and getattr(camera, "watched", False))

    def _wake_up(self) -> None:
        from sprigcast.app import priority

        self._quiet_since = None
        if priority.wake():
            log.info("rest mode over: something is going out")

    def _check_rest(self) -> None:
        """Every 2 s: rest mode once nothing has gone out for REST_AFTER_QUIET_S, awake as soon as something does;
        Windows' power saving only while the window is out of sight."""
        from sprigcast.app import priority

        engine, live = getattr(self, "engine", None), self.streaming is not None
        if engine is not None and getattr(engine, "live", None) is not live:
            engine.live = live  # cameras stay open while live (render/engine.py _may_sleep)
        if self._going_out():
            self._wake_up()
            return
        now = time.monotonic()
        if self._quiet_since is None:
            self._quiet_since = now
        if now - self._quiet_since >= self.REST_AFTER_QUIET_S:
            priority.rest(save_power=self.isMinimized() or not self.isVisible())
        self._rest_when_settled(now)

    SETTLED_S = 60.0

    def _rest_when_settled(self, now: float) -> None:
        """Nothing going out: a minute after start, and a minute after each bloom switch, give memory back as after
        a stream. From start to a switch back the app grew 380-430 MB and kept it, since only a stream or recording
        stopping gave it back (Dew's A/B, 2026-11-23)."""
        blooms = tuple(sorted(getattr(self.collection, "active_scenes", {}).items()))
        if blooms != getattr(self, "_settle_blooms", None):
            self._settle_blooms, self._settled_at, self._settle_due = blooms, now, True
        if (getattr(self, "_settle_due", False) and now - self._settled_at >= self.SETTLED_S
                and now - self._quiet_since >= self.SETTLED_S):
            self._settle_due = False
            self._rest_if_idle()

    def _busy_with_outputs(self) -> bool:
        return self.recording is not None or self.streaming is not None or self.replay is not None

    def _sweep_if_due(self) -> None:
        """Minimized and at rest: the one full look through Python's objects, where a hitch can't be seen."""
        if not getattr(self, "_sweep_due", False) or self._busy_with_outputs():
            return
        from sprigcast.core import pacing

        self._sweep_due = False
        log.info("python cleanup: looked through everything in %.0f ms while minimized", pacing.settle())

    def show_minimized_drawn(self, settle_ms: int = 300) -> None:
        """Start minimized, but drawn: shown see-through and without taking focus, drawn once, then minimized.
        A window minimized before it was ever drawn showed white in the taskbar preview and did all its
        first-time work (styles, fonts, icons, layouts) the moment it was opened, which took seconds."""
        began = time.perf_counter()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setWindowOpacity(0.0)
        self.show()

        def minimize() -> None:
            if self.windowOpacity() >= 1.0:  # opened meanwhile (changeEvent made it whole): leave it open
                return
            self.showMinimized()
            self.setWindowOpacity(1.0)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
            log.info("started minimized: drawn once first (%.0f ms)", 1000 * (time.perf_counter() - began))

        QTimer.singleShot(settle_ms, minimize)

    def _may_close(self) -> bool:
        """Closing the window while live or recording ends them: ask first (like OBS)."""
        doing = [what for what, on in (("live", self.streaming is not None),
                                       ("recording", self.recording is not None)) if on]
        if not doing:
            return True
        what = "live and recording" if len(doing) == 2 else doing[0]
        answer = msgbox.question(self, tr("SprigCast"), tr("You're {what}. Close SprigCast and end it?", what=what))
        return answer == QMessageBox.StandardButton.Yes

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.ThemeChange, QEvent.Type.FontChange):
            theme.keep_own_look()  # the system's look or font changed: SprigCast's font in menus and tips again (U4)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and sys.platform == "win32":
            # Back to the front (often after plugging something in): the sound pickers' list is rescanned on a
            # worker, so they open at once with it (sources/audio.py rescan_in_background).
            from sprigcast.sources.audio import rescan_in_background

            rescan_in_background()
        if event.type() == QEvent.Type.WindowStateChange:
            if not self.isMinimized() and (self.windowOpacity() < 1.0 or self.testAttribute(
                    Qt.WidgetAttribute.WA_ShowWithoutActivating)):
                # Opened (or maximised by another app) before show_minimized_drawn finished: never leave it
                # see-through or unable to take the focus.
                self.setWindowOpacity(1.0)
                self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
                log.info("window opened while still being drawn for a minimized start: made whole")
            if self.isMinimized() and getattr(self, "tray", None) is not None:
                QTimer.singleShot(0, self, self._minimized_to_tray)  # (not from inside the state change)
            self._pace_poll()
            if self.isMinimized():
                QTimer.singleShot(1000, self._sweep_if_due)

    def _minimized_to_tray(self) -> None:
        if self.isMinimized() and self.tray.minimized():
            self._pace_poll()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._pace_poll()
        theme.keep_own_look()  # (a desktop's font settings can arrive before the window: Ubuntu's GNOME, Lichen)
        if not getattr(self, "_privacy_set", False):
            self._privacy_set = True
            screen_power.install(int(self.winId()))  # Windows: when the screens turn off or on (stall lines)
            from sprigcast.app.card import name_icon_buttons

            QTimer.singleShot(0, self, lambda: name_icon_buttons(self))  # icon buttons heard by screen readers
            from sprigcast.app import privacy

            privacy.set_shown_by_capture(privacy.shows_sprigcast(self.collection))
            if privacy.hidden_now():  # Settings → General → Privacy (unless a capture shows SprigCast)
                privacy.apply_to(self, True)
            QTimer.singleShot(1500, self, self.reopen_projectors)  # once the window is up and drawn
            if systems.is_linux() and QApplication.platformName() == "xcb":  # (XWayland: the portal's question
                from sprigcast.sources import wayland_screen  # opens over this window, row 185)

                handle = f"x11:{int(self.winId()):x}"  # given once the desktop has it on screen (build 48)
                QTimer.singleShot(750, self, lambda: wayland_screen.set_parent(handle))

    def reopen_projectors(self) -> list:
        """Open the pop-outs that were open last time (Settings › App → Editing → Reopen them next
        time). One whose bloom, source, canvas or screen is gone is left out: nothing opens somewhere else."""
        from sprigcast.app import projector as pop_outs

        opened = []
        screens = QGuiApplication.screens()
        for was in pop_outs.saved():
            try:
                canvas_id, kind, ref = str(was.get("canvas", "")), str(was.get("kind", "canvas")), str(was.get("ref", ""))
                canvas = next((c for c in self.collection.canvases if c.id == canvas_id), None)
                if canvas is None or not canvas.enabled or kind not in ("canvas", "bloom", "sprig", "source"):
                    continue
                if kind == "bloom" and not any(sc.id == ref for sc in self.collection.scenes):
                    continue
                if kind in ("sprig", "source") and not any(
                        c.id == ref for c in [*self.collection.sources, *self.collection.scenes]):
                    continue
                name, window = str(was.get("screen", "")), was.get("window") or []
                screen = next((s for s in screens if s.name() == name), None) if name else None
                if name and screen is None:
                    continue  # that monitor isn't plugged in now
                if any(p.target == (kind, ref or canvas_id) and (p.screen() is screen if name else not p.isFullScreen())
                       for p in self.projectors):
                    continue  # already open (asked twice)
                projector = self.open_projector(canvas_id, screen, kind, "" if kind == "canvas" else ref)
                if not name and pop_outs.on_a_screen(window, screens):
                    projector.setGeometry(*(int(v) for v in window))
                opened.append(projector)
            except Exception:  # noqa: BLE001  a pop-out that can't come back never stops the others
                log.warning("pop-outs: couldn't reopen %r", was, exc_info=True)
        if opened:
            log.info("pop-outs: reopened %d from last time", len(opened))
        return opened

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._pace_poll()

    POLL_SHOWN_MS, POLL_HIDDEN_MS = 33, 250
    # A weak PC, shown with the previews off: only meters and words move, and each meter step paints its tile again. The
    # window's thread took 26 to 31% of a core that way while live (AMD E2-7110, report SC-QEEB52). (Twice as long, 66,
    # saved nothing that could be measured.)
    POLL_WEAK_MS = 133
    # ...and 4 times a second once the pointer hasn't moved over it for this long: 1.8 to 1.0% of a core in the cloud, live
    # screen with the meters moving. Back to the usual pace within one poll of the pointer moving over it.
    REST_AFTER_S = 60.0
    _untouched = False
    _may_ease = False  # no preview shows and nothing moves to the sound (_poll_engine)

    def _pace_poll(self) -> None:
        """Out of sight (minimised, or hidden to the tray) with no projector open, nothing needs 30 picture
        updates a second: the window looks for news 4 times a second instead (OBS stops its preview too).
        A weak PC with the previews off: about 8 times, and 4 while nobody touches it. SPRIGCAST_FULL_POLL=1: always 30.
        Shown again, it's back to 30 at once."""
        timer = getattr(self, "timer", None)
        if timer is None:
            return
        out_of_sight = self.isMinimized() or not self.isVisible()
        projecting = any(p.isVisible() for p in getattr(self, "projectors", []))
        wanted, why = self.POLL_SHOWN_MS, "shown"
        if projecting or os.environ.get("SPRIGCAST_FULL_POLL"):
            pass
        elif out_of_sight:
            wanted, why = self.POLL_HIDDEN_MS, "out of sight"
        elif self._may_ease:
            from sprigcast.core import engine_level

            if engine_level.light():
                wanted, why = self.POLL_WEAK_MS, "shown, previews off"
                if self._untouched:
                    wanted, why = self.POLL_HIDDEN_MS, "shown, previews off, nobody at it"
        if timer.interval() != wanted:
            timer.setInterval(wanted)
            log.info("window %s: checking for news every %d ms", why, wanted)

    def _rest_untouched(self) -> None:
        """Whether the pointer moved over the window (or a pop-up or menu of ours is open) in the last REST_AFTER_S.
        Asked on each poll that may be slow anyway: a filter on every event would cost more than it saves."""
        now = time.monotonic()
        if self._may_ease:
            at = QCursor.pos()
            app = QApplication.instance()
            moved = at != self.__dict__.get("_pointer_at") and self.frameGeometry().contains(at)
            self._pointer_at = at
            if not moved and app.activeModalWidget() is None and app.activePopupWidget() is None:
                untouched = now - self.__dict__.setdefault("_touched_at", now) >= self.REST_AFTER_S
            else:
                self._touched_at, untouched = now, False
        else:
            self._touched_at, untouched = now, False
        if untouched != self._untouched:
            self._untouched = untouched
            self._pace_poll()

    def _load_now(self) -> dict:
        """What Optimize reads once a second while it checks: how the open garden draws and how busy the card is."""
        from sprigcast.core.scene import drawing_fps

        stats = self._last_stats
        return {"draw_ms": getattr(stats, "render_ms", None), "fps": getattr(stats, "fps", None),
                "target": drawing_fps(self.collection.canvases), "gpu": getattr(self.meter, "gpu_pct", None)}

    def _output_second(self) -> dict:
        """What the stream and recording lost since the last second (for the status word, app/health_word.py)."""
        out: dict = {}
        before = getattr(self, "_out_before", {})
        now: dict = {}
        session = self.streaming
        if session is not None:
            streamers = list({id(st): st for _, st in session.streamers}.values())
            now["sent"] = max((int(getattr(st, "frames", 0) or 0) for st in streamers), default=0)
            now["dropped"] = max((int(getattr(st, "dropped", 0) or 0) for st in streamers), default=0)
            # Which places lost frames, for the word's cause (owner, build 19: only TikTok's connection dropped, and
            # it said "the connection or the encoder" with no place)
            for st in streamers:
                now[("dropped", id(st))] = int(getattr(st, "dropped", 0) or 0)
                now[("skipping", id(st))] = bool(getattr(st, "_congested", False))
            losing = tuple(str(getattr(st, "name", "") or "") for st in streamers
                           if now[("dropped", id(st))] > before.get(("dropped", id(st)), now[("dropped", id(st))]))
            out.update(live=True,
                       stream_places=tuple(p for p in losing if p),
                       # skipping now or at the last look: one that just caught up still lost them that way
                       stream_congested=any(now[("skipping", id(st))] or before.get(("skipping", id(st)), False)
                                            for st in streamers if str(getattr(st, "name", "") or "") in losing),
                       reconnecting_places=tuple(str(getattr(st, "name", "") or "") for st in streamers
                                                 if not getattr(st, "connected", True)
                                                 and float(getattr(st, "_connected_at", 0.0) or 0.0) > 0.0
                                                 and not getattr(st, "delay_left", lambda: 0.0)()),
                       stream_frames=max(0, now["sent"] - before.get("sent", now["sent"])),
                       stream_dropped=max(0, now["dropped"] - before.get("dropped", now["dropped"])),
                       # Seconds of picture waiting to be sent: the connection, not the encoder (Mikedog151's 4 s
                       # backlog read "the connection or the encoder", build 19)
                       stream_backlog=max((float(st.backlog_seconds()) for st in streamers
                                           if callable(getattr(st, "backlog_seconds", None))), default=0.0),
                       # Only a place that was live once is reconnecting: the first connect said "Struggling (the
                       # stream is reconnecting)" 0.5 s before it finished, with no reconnect all run (Mac, V1 build 6).
                       reconnecting=any(not getattr(st, "connected", True)
                                        and float(getattr(st, "_connected_at", 0.0) or 0.0) > 0.0
                                        and not getattr(st, "delay_left", lambda: 0.0)() for st in streamers))
        # YouTube shows a stream only in a broadcast waiting on its key: none, and viewers see nothing (Dew 01-01)
        from sprigcast.output import youtube_shown

        by_id = {o.id: o for o in getattr(getattr(self, "collection", None), "outputs", ())}
        youtube = [(o.canvas, o.key_ref) for _, st in (session.streamers if session is not None else ())
                   if (o := by_id.get(getattr(st, "output_id", None))) is not None and o.service == "youtube"]
        if youtube_shown.look(youtube):
            out["unseen_places"] = ("YouTube",)
        rec = self.recording
        if rec is not None and not getattr(rec, "paused", False):
            # Every file counts: two canvases recording hold twice the frames, and a frame the PC didn't draw is
            # missing from each of them.
            rates = [getattr(enc, "fps", 30) for _, enc in getattr(rec, "recorders", [])] or [30]
            now["rec_s"] = float(getattr(rec, "elapsed", 0.0))
            now["lost"] = (sum(int(getattr(rec, name, 0) or 0) for name in ("eased", "dropped"))
                           + int(getattr(rec, "missed", 0) or 0) * len(rates))
            out.update(recording=True,
                       record_due=max(0.0, now["rec_s"] - before.get("rec_s", now["rec_s"])) * sum(rates),
                       record_lost=max(0, now["lost"] - before.get("lost", now["lost"])),
                       # The whole second a recording's start reaches into: at 3.04 s it was past the start, and the
                       # frames missed at 2.5 s said Struggling (PC, build 15: 0 of 44,487 lost over that stream)
                       record_start=now["rec_s"] <= START_S or before.get("rec_s", START_S) < START_S)
        self._out_before = now
        return out

    def _show_render_health(self, event) -> None:
        """One plain word (Smooth / Busy / Struggling) that colors the status pill and is in its tooltip; the numbers are
        in the stats card (Ctrl+Shift+S)."""
        health = getattr(self, "_health", None)
        if health is not None:
            health.render(event)
        from sprigcast.core.scene import drawing_fps

        target = drawing_fps(self.collection.canvases)
        late = max(0, event.dropped_ticks - getattr(self, "_late_before", 0))  # the engine counts them up
        self._late_before = event.dropped_ticks
        budget = 1000 / target
        judge = getattr(self, "_judge", None)
        if judge is None:
            judge = self._judge = HealthJudge()
        try:
            output = self._output_second()
        except Exception:  # noqa: BLE001 (the word goes on from the drawing alone)
            output = {}
        meter = getattr(self, "meter", None)
        gpu = getattr(meter, "gpu_pct", None)
        watch = getattr(self, "_pc_cpu", None)
        if watch is None:
            from sprigcast.output.autopilot import CpuWatch

            watch = self._pc_cpu = CpuWatch()
        cpu = watch.share()  # the whole PC, since the last second (psutil.cpu_times: cheap)
        word, cause = judge.feed(Second(fps=float(event.fps), target=float(target), late=late,
                                        render_ms=float(event.render_ms),
                                        gpu=float(gpu) if isinstance(gpu, (int, float)) else None,
                                        cpu=100 * cpu if cpu is not None else None,
                                        screens=screen_power.changed_within(screen_power.NEAR_S), **output))
        if word != getattr(self, "_render_word", "Smooth"):
            log.info("status word: %s%s", word, f" ({cause})" if cause else "")
        colour = {"Struggling": theme.BAD, "Busy": theme.WARN}.get(word, theme.ACCENT)
        if word != getattr(self, "_render_word", "Smooth"):
            from sprigcast import anywhere_alerts

            anywhere_alerts.status_word(word, bool(output.get("stream_dropped") or output.get("stream_places")))
            # Struggling while live: a phone linked from anywhere buzzes
        self._render_word = word
        self.status.setText(f"<span style=\"color:{colour}\">●</span><span style=\"color:{theme.MUTED}\">&nbsp;&nbsp;{tr(word)}</span>")
        why = tr("Why: {cause}", cause=health_cause.said(cause)) + "\n" if cause else ""
        eased = int(getattr(event, "preview_fps", 0) or 0)
        if eased:  # the engine's frame budget at work: the stream keeps every frame (accurate, and not a problem)
            why += tr("Previews eased to {fps} pictures a second to keep the canvas frames on time", fps=eased) + "\n"
        self.stats_strip.setToolTip(why + tr("{fps} of {target} frames a second  ·  each frame takes {render_ms} ms of {budget}  ·  {late} late this second\nClick for all the numbers (Ctrl+Shift+S)", fps=format(event.fps, '.0f'), target=target, render_ms=format(event.render_ms, '.1f'), budget=format(budget, '.1f'), late=late))

    # Command palette -------------------------------------------------------------

    def _palette_commands(self) -> list[Command]:
        """Everything the palette offers: scenes, hotkey actions, modes, menus and the Add source menu."""
        hotkeys = self.collection.hotkeys
        commands: list[Command] = []
        for canvas in self.collection.canvases:
            for scene in self.collection.scenes_for(canvas.id):
                if scene.kind == "show":
                    commands.append(Command(scene.name if canvas.id in scene.name.lower() else f"{scene.name}  ·  {canvas.id.capitalize()}", tr("Scene"),
                                            lambda sid=scene.id: self._switch_to_scene(sid),
                                            hotkeys.get(SCENE_PREFIX + scene.id, ""),
                                            scene.id == self.collection.active_scenes.get(canvas.id)))
        from sprigcast.app import features

        live = self.streaming is not None
        recording = self.recording is not None
        commands += [
            Command((tr("End stream") if live else tr("Go live")), tr("Action"), self._on_live_clicked, hotkeys.get(TOGGLE_STREAM, "")),
            Command((tr("Stop recording") if recording else tr("Start recording")), tr("Action"), self._on_record_clicked,
                    hotkeys.get(TOGGLE_RECORD, "")),
        ]
        if features.on("clips"):
            commands += [
                Command(tr("Clips ready"), tr("Action"), lambda: self._toggle_replay(self.replay is None),
                        checked=self.replay is not None),
                Command(tr("Save replay"), tr("Action"), self._save_replay, hotkeys.get(SAVE_REPLAY, "")),
            ]
        commands += [
            Command(tr("Stream doctor"), tr("Action"), self._open_doctor, "Ctrl+Shift+D"),
            Command(tr("Stream details"), tr("Action"), lambda: self.open_stream_details()),
            Command(tr("Optimize for this PC"), tr("Action"), lambda: self.open_optimizer()),
            Command(tr("Starter kit"), tr("Action"), lambda: self.open_starter()),
            Command(tr("Check for updates"), tr("Action"), lambda: self.updater.check(manual=True)),
            # Dew 0.7-3: "numbers" found nothing, though the card is called All the Numbers; "stats" still finds it
            Command(tt("All the Numbers"), tr("Panel"), self.stats_strip.toggle, "Ctrl+Shift+S",
                    self.stats_strip.is_open(), also=" ".join(dict.fromkeys(("stats", tr("Stats").lower())))),
            Command(tr("Stream health"), tr("Action"), lambda: self._open_health()),
            Command(tr("Light settings for a slower PC"), tr("Action"), lambda: self.use_light_settings()),
            Command(tr("Ducking"), tr("Sound"), lambda: self.open_sound("ducking")),
            # pages of the one Sound window (#2234), still found by their own names
            Command(tr("App Split"), tr("Sound"), lambda: self.open_sound("split")),
            Command(tr("Loudness Meter"), tr("Sound"), lambda: self.open_sound("loudness")),
            # pages of the one Phone & Guests window (0.7 batch 2); "companion" still finds pairing
            Command(tr("Your Phones"), tr("Phone & Guests"), lambda: self.open_phone_guests("phones")),
            Command(tr("Add a Phone"), tr("Phone & Guests"), lambda: self.open_phone_guests("add"),
                    also=tr("Phone Companion").lower()),
            Command(tr("Guest Link"), tr("Phone & Guests"), lambda: self.open_phone_guests("guest")),
        ]
        choice = self.canvas_choice()
        for key, label in [("both", "both canvases"),
                           *((c.id, f"{c.id.capitalize()} only") for c in self.collection.canvases)]:
            commands.append(Command(tr("Show {value}", value=label.lower()), tr("Canvas"),
                                    lambda k=key: self.show_canvases(k), checked=key == choice))
        for canvas in self.collection.canvases:
            commands.append(Command(tr("{value} projector", value=canvas.id.capitalize()), tr("Canvas"),
                                    lambda cid=canvas.id: self.open_projector(cid, None)))
        # (0.8) the pages as Settings names them now (Dew's recheck 12-23); Ctrl+, opens My Setup
        for tab, label in (("My Setup", "My Setup"), ("Going Live/Destinations", "Destinations"),
                           ("Going Live/Picture and Encoder", "Stream Picture and Encoder"),
                           ("Going Live/Start and Stop", "Start and Stop"), ("Recording", "Recording"),
                           ("Recording/Clips", "Clips"), ("Canvas", "Canvases"),
                           ("Canvas/Virtual Camera", "Virtual Camera"), ("Sound", "Sound"), ("Look", "Look"),
                           ("Building", "Building"), ("Performance", "Performance"), ("Hotkeys", "Hotkeys"),
                           ("Connections", "Connections"), ("App", "App"), ("App/Your Data", "Your Data")):
            commands.append(Command(tr("Settings: {label}", label=label), tr("Settings"), lambda t=tab: self._open_settings(t),
                                    "Ctrl+," if tab == "My Setup" else ""))
        commands.append(Command(tr("Plugin Store"), tr("Plugins"), self.open_plugin_store))
        for part in self.collection.parts():
            if part.states:
                commands.append(Command(tr("{name}: as built", name=part.name), tr("Sprig"),
                                        lambda pid=part.id: self._set_sprig_state(pid, None), checked=not part.state))
            for state in part.states:
                commands.append(Command(tr("{name}: {name2}", name=part.name, name2=state.name), tr("Sprig"),
                                        lambda pid=part.id, n=state.name: self._set_sprig_state(pid, n),
                                        hotkeys.get(f"{STATE_PREFIX}{part.id}:{state.name}", ""),
                                        part.state == state.name))
        for mode, action in self.mode_actions.items():
            commands.append(Command(tr("Go to {value}", value=action.text().strip()), tr("Mode"), action.trigger,
                                    action.shortcut().toString(), self.mode == mode))
        commands += [Command(name, tr(group), switch, checked=on) for group, name, on, switch in self.gardens.switch_choices()]
        if self.mode == "build":  # the selected thing's right-click actions (they work in Build)
            commands += [Command(act.text().rstrip("…"), tr("Edit"), act.trigger, act.shortcut().toString())
                         for act in self.item_actions.values()]
        self._fill_add_source_menu()
        commands += self._menu_commands(self.add_source_menu, "Add")
        for menu_action in self.menuBar().actions():
            group = menu_action.text().replace("&", "")
            group = {"Panels": "Panel"}.get(group, group)
            commands += self._menu_commands(menu_action.menu(), group)
        return [c for c in commands if c.title and "Command palette" not in c.title]

    def _menu_commands(self, menu, group: str, prefix: str = "") -> list[Command]:
        from sprigcast.app.menu_look import NOTE, plain_words

        out = []
        if menu is None:
            return out
        for action in menu.actions():
            if action.isSeparator() or not action.isVisible():
                continue
            label, _, tail = action.text().partition("\t")  # "Main\t✓": the tick on the one in use
            text = prefix + plain_words(label).rstrip("…").strip()
            if action.menu() is not None:
                # (0.7) Tools' groups: each tool keeps its own name here, as before it moved into one
                out += self._menu_commands(action.menu(), group, prefix if action.property(NOTE) else text + ": ")
            elif action.isEnabled():
                checked = action.isChecked() if action.isCheckable() else ("✓" in tail or None)
                out.append(Command(tr(text), tr(group), action.trigger, action.shortcut().toString(), checked))
        return out

    def clear_all_data(self, parent=None) -> bool:
        """Settings › App → Clear all my data: ask, forget every secret and setting, delete SprigCast's
        folders once it has closed (app/clear_data.py), and close. True if it went ahead."""
        from sprigcast.app import clear_data

        if self.streaming is not None or self.recording is not None or self.replay is not None:
            msgbox.information(parent or self, tr("Clear all my data"), tr("Stop streaming, recording and clips first."))
            return False
        go, recordings = clear_data.ask(parent or self)
        if not go:
            return False
        self._forgetting = True
        clear_data.clear_all(self._recordings_folder() if recordings else None)
        for window in QApplication.topLevelWidgets():  # Settings and anything else open goes too
            if window is not self and window.isVisible():
                window.close()
        self.close()
        QApplication.quit()
        return True

    def use_light_settings(self, why: str = "") -> bool:
        """Offer the light settings (720p, 30 fps, fast encoder). True if they were applied."""
        if self.streaming is not None or self.recording is not None:
            msgbox.information(self, tr("Light settings"), tr("Stop streaming and recording first."))
            return False
        with self._clips_paused():
            return self._use_light_settings(why)

    @contextlib.contextmanager
    def _clips_paused(self):
        """(Dew, build 13: Optimize and Light settings refused while Clips was on, as it is for many people) Clips
        stop for the check and come back after it, with the settings it picked."""
        paused = self.replay is not None
        if paused:
            log.info("clips: paused for a check of this PC")
            self._toggle_replay(False)
        try:
            yield
        finally:
            if paused and self.replay is None and self.streaming is None and self.recording is None:
                self._toggle_replay(True)

    def _use_light_settings(self, why: str = "") -> bool:
        from sprigcast.app import lowend

        cpu = pick_codec() == "libx264"
        facts = lowend.pc_facts()
        older = bool(lowend.older_reasons(facts))
        to_cpu = lowend.cpu_encodes(facts)
        try:
            hdd = bool(lowend.on_hard_drive(self._recordings_folder()))
        except Exception:
            hdd = False
        lines, fps = lowend.light_changes(self.collection, pending_fps=lowend.waiting_fps(), cpu_encoding=cpu,
                                          older=older, hdd=hdd, cpu_encodes=to_cpu)
        if not lines:
            msgbox.information(self, tr("Light settings"), tr("You're already on light settings."))
            return False
        text = (why + "\n\n" if why else "") + "Light settings keep streaming smooth on a slower PC:\n\n"
        text += "\n".join(f"•  {line}" for line in lines)
        text += "\n\nYou can change any of it back in Settings."
        box = msgbox.MessageCard(tr("Light settings"), tr(text), self, "ask")
        box.add_button(tr("Not now"))
        use = box.add_button(tr("Use light settings"), primary=True)
        modal(box)
        if box.clicked is not use:
            return False
        _, fps = lowend.light_changes(self.collection, apply=True, pending_fps=lowend.waiting_fps(), cpu_encoding=cpu,
                                      older=older, hdd=hdd, cpu_encodes=to_cpu)
        waits = lowend.store_fps(fps, self.collection) if fps else False
        lowend.store_tier("light")
        self._show_pc_tier()
        self.collection.save(self.scenes_path)
        self._keep_path_file()  # the path's own file too, at once
        self._after_settings()  # a canvas switched off, clips and browser sources: bring the docks in line
        self.statusBar().showMessage(
            "Light settings are on." + (" Restart SprigCast for 30 fps." if waits else ""), 15000)
        return True

    def open_starter(self) -> bool:
        """Starter kit: the usual blooms from your camera, screen and mic. True if it made them."""
        from PySide6.QtWidgets import QDialog

        from sprigcast.app.starter import StarterDialog, build_starter, is_fresh

        both = sum(c.enabled for c in self.collection.canvases) > 1
        mics = [d.name for d in list_audio_devices(loopback=False)]
        speakers = [d.name for d in list_audio_devices(loopback=True, rescan=False)]
        from sprigcast.sources.app_audio import running_apps

        dialog = StarterDialog(list_cameras(), list_monitors(), mics, is_fresh(self.collection), both, self,
                               speakers=speakers, running_apps=running_apps())
        if modal(dialog) != QDialog.DialogCode.Accepted:
            return False

        return self._after_starter(build_starter(self.collection, dialog.choice(self._device_source_settings)))

    def _device_source_settings(self, device) -> dict:
        """A camera (or capture card) as source settings: its best mode, as the camera window picks it."""
        probe = CameraDialog([device], {"name": device.name, "path": device.path}, self,
                             max_fps=self._camera_max_fps(), canvas_size=self._camera_canvas_size())
        settings = probe.settings()
        probe.deleteLater()
        return settings

    def _after_starter(self, made: list[str]) -> bool:
        """Show the blooms the Starter kit just made."""
        self._sync_canvas_choice()  # vertical versions may have switched the vertical canvas on
        if not made:
            return False
        self._exit_in_place()
        self.selected_scene_id = next((sid for sid in made
                                       if self.collection.scene(sid).canvas == self.build_canvas), made[0])
        self.last_bloom_id = self.selected_scene_id
        self._changed()
        self._refresh_all()
        self._show_part_editor()
        self.live_panel.show_scenes(self.collection)
        self.statusBar().showMessage(tr("Made {value} blooms. Change anything you like; Ctrl+Z undoes it all.", value=len(made)),
                                     8000)
        return True

    def open_optimizer(self, first_run: bool = False, wants: tuple[bool, bool] | None = None) -> bool:
        """Optimize for this PC: check the PC, set what fits and say why (Fine-tune for the hands-on choices).
        Only the first start asks what SprigCast is for first. True if any settings were applied."""
        one_click = not first_run
        if self.streaming is not None or self.recording is not None:
            msgbox.information(self, tr("Optimize for this PC"), tr("Stop streaming and recording first."))
            return False
        with self._clips_paused():
            return self._optimize(first_run, wants, one_click)

    def _optimize(self, first_run: bool, wants: tuple[bool, bool] | None, one_click: bool) -> bool:
        from PySide6.QtWidgets import QDialog

        from sprigcast.app import lowend
        from sprigcast.app.wizard import OptimizeWizard

        wizard = OptimizeWizard(self.collection, lowend.waiting_fps(), first_run=first_run, parent=self,
                                one_click=one_click)
        wizard.loads = self._load_now  # the open garden as it draws now, and the graphics card
        if wants is not None:  # Get started already asked: live, record
            wizard.wants_stream.setChecked(wants[0])
            wizard.wants_record.setChecked(wants[1])
        accepted = modal(wizard) == QDialog.DialogCode.Accepted
        plan = getattr(wizard, "plan", None)
        height, fps_q = getattr(plan, "quality", (0, 0))
        log.info("optimize: %s; the PC carries up to %dp%d (canvases %s), %d of %d change(s) set",
                 "applied" if accepted and wizard.chosen else "closed without changes", height, fps_q,
                 ", ".join(f"{cv.id} {cv.width}x{cv.height}" for cv in self.collection.canvases if cv.enabled),
                 len(wizard.chosen) if accepted else 0, len(wizard.plan.changes) if wizard.plan else 0)
        self.last_optimize = {"applied": False, "changes": [], "restart": False}  # what optimize.finished says
        if not accepted or not wizard.chosen:
            return False
        self.apply_picture(wizard.plan, wizard.chosen)
        return True

    def apply_picture(self, plan, chosen: list | None = None) -> None:
        """Put an Optimize plan to use (Optimize's own, or the picture picked in Stream Setup): all its changes, or
        the ones `chosen`."""
        from sprigcast.app import lowend

        chosen = plan.changes if chosen is None else chosen
        self.last_optimize = {"applied": False, "changes": [str(change.label) for change in chosen], "restart": False}
        fps = plan.apply(chosen)
        for change in chosen:
            log.info("optimize: applied %s (was %s)", change.label, change.now)
        sizes = plan.sizes(chosen)
        waits = lowend.store_fps(fps, self.collection, sizes) if fps or sizes else False
        try:
            lowend.store_tier(lowend.tier(lowend.pc_facts()))
            self._show_pc_tier()
        except Exception:  # noqa: BLE001 (only the label on Settings → General)
            log.warning("optimize: this PC's tier couldn't be saved", exc_info=True)
        self.collection.save(self.scenes_path)
        self._keep_path_file()  # the path's own file too, at once
        self._after_settings()
        self.last_optimize.update(applied=True, restart=bool(waits))
        self.statusBar().showMessage(
            machine_words("Optimized for this PC.") + (" Restart SprigCast for the new canvas settings." if waits else ""), 15000)

    def open_stream_setup(self, step: str = "Channels", first: bool = False, record: bool = False) -> bool:
        """Stream Setup (app/stream_setup.py): channels, title, picture and what's still missing. True when saved."""
        from sprigcast.app.stream_setup import STEPS, StreamSetup

        dialog = StreamSetup(self, STEPS.index(step), first, record)
        saved = bool(modal(dialog))
        paste = dialog.paste_link
        dialog.deleteLater()
        log.info("stream setup: %s", "saved" if saved else "closed")
        if paste:
            self.chat_panel.ask_link()
        return saved

    def streams_changed(self) -> None:
        """Destinations were changed in a window of their own: saved, and shown everywhere."""
        self.collection.save(self.scenes_path)
        self._keep_path_file()
        self._sync_canvas_choice()
        self._changed()
        self._refresh_stream_boxes()

    def _health_records(self) -> list:
        from sprigcast.app import health

        return health.load(QSettings())

    def _show_last_stream(self) -> None:
        """Live's Destinations card: how the last stream went (opens Stream health)."""
        records = self._health_records()
        self.live_side.set_last_stream(records[0] if records else None)

    def _open_health(self):
        """How the last few streams went: the Garden check, on its Stream health tab."""
        return self._open_garden_check("health")

    def _dropped_now(self) -> int:
        return self._dropped_share()[0]

    def _dropped_share(self) -> tuple[int, int]:
        """(frames lost, frames due) so far by the streams and the recording: what viewers and the file are short
        of. A stream's are the frames it dropped; a recording's are dropped and left out (`eased`), so a file short
        of 264 more frames than "dropped" said is counted whole (sim PC, 2026-11-28)."""
        lost = due = 0
        if self.streaming is not None:
            for st in {id(st): st for _, st in self.streaming.streamers}.values():
                dropped = int(getattr(st, "dropped", 0) or 0)
                lost += dropped
                due += int(getattr(st, "frames", 0) or 0) + dropped
        rec = self.recording
        if rec is not None:
            lost += int(getattr(rec, "dropped", 0) or 0) + int(getattr(rec, "eased", 0) or 0)
            due += int(sum(max(1.0, rec.elapsed * getattr(enc, "fps", 30)) for _, enc in getattr(rec, "recorders", [])))
        return lost, max(due, lost)

    def _refresh_garden(self, ram_high: bool = False) -> None:
        """The header's Garden check pill: CPU, memory and dropped frames, coloured by how things are going."""
        sample = getattr(self, "last_resources", None) or {}
        dropped = self._dropped_now()
        parts = []
        if sample:
            parts += [tr("CPU {value}%", value=format(sample["cpu"], ".1f")), f"{sample['ram_mb']:.0f} MB"]
        parts.append(tt("{dropped} dropped", dropped=dropped))
        # The colour is how things are going now (the status word, judged over the last seconds by what viewers
        # get, app/health_word.py), not whether a frame was ever dropped: one dropped frame an hour ago kept the
        # pill amber for the rest of the stream (user 2026-12-03: nothing told to streamers may mislead).
        word = getattr(self, "_render_word", "Smooth")
        rec_warning = getattr(self, "_rec_warning", "") if self.recording is not None else ""
        level = ("bad" if ram_high or word == "Struggling" else
                 "warning" if word == "Busy" or rec_warning or self._overload_text() else "good")
        self.live_side.garden.setToolTip(tr("Garden check: how SprigCast and your streams are doing. Click for everything.")
                                         + " " + tr("Drawing: {word}.", word=tr(word))
                                         + (tr(" Recording: {warning}", warning=tr(rec_warning)) if rec_warning else "")
                                         + " " + tr("All the numbers: Ctrl+Shift+S")
                                         + ("\n" + memory_tip(sample) if sample else ""))
        self.live_side.garden.set_numbers("  ·  ".join(parts), level, sample.get("cpu"))
        QTimer.singleShot(0, self, self._fit_header)

    def _open_status_drop(self) -> None:
        """The status pill: the drop-down under it (app/status_drop.py), with Open Garden Check for everything."""
        from sprigcast.app.status_drop import StatusDrop

        drop = getattr(self, "_status_drop", None)
        if drop is not None and drop.isVisible():
            drop.hide()
            return
        if drop is None:
            drop = self._status_drop = StatusDrop(self._status_now, self._open_place, self._open_garden_check, self)
        drop.open_under(self.live_side.garden)

    def _status_now(self) -> dict:
        """What the status drop-down shows this second, all from what the window already measures: the status word
        and its why (health_word), the times, each switched-on place and this computer's four numbers."""
        import shutil

        from sprigcast.app import status_drop
        from sprigcast.app.resources import memory_tip

        judge = getattr(self, "_judge", None)
        parts = getattr(self, "_side_parts", None) or {}
        clock = []
        for kind, word in (("live", "Live"), ("rec", "Recording")):
            if kind in parts:
                top = parts[kind][0]
                clock.append(f"{tt(word)} {top // 3600}:{top // 60 % 60:02d}:{top % 60:02d}")
        watch = getattr(self, "_place_watch", None) or status_drop.PlaceWatch()
        self._place_watch = watch
        sending = {}
        if self.streaming is not None:
            for _, st in self.streaming.streamers:
                sending[getattr(st, "output_id", st.name)] = st
        places = []
        for target in self._reach_targets():
            output = next((o for o in self.collection.outputs if o.id == target.output_id), None)
            st = sending.get(target.output_id)
            if st is None:
                issue = ""
                if output is not None and output.enabled:
                    from sprigcast.app.destinations import problem
                    from sprigcast.output.keys import probably_has_key

                    issue = problem(output, self.collection, probably_has_key) or ""
                places.append(status_drop.place_line(target.name, getattr(output, "service", None), None,
                                                      output_id=target.output_id, issue=issue))
                continue
            try:
                stats = st.stats()
            except Exception:  # noqa: BLE001 (a place that just ended)
                continue
            kbps = target_kbps = None
            pilot = getattr(st, "autopilot", None)
            if pilot is not None:
                kbps, target_kbps = pilot.current_kbps, pilot.target_kbps
            else:
                try:
                    kbps = st.measure_kbps()
                except Exception:  # noqa: BLE001 (an output without its own measure)
                    kbps = None
            places.append(status_drop.place_line(
                target.name, getattr(output, "service", None), stats, kbps, target_kbps,
                watch.dropping(target.output_id, int(stats.get("dropped") or 0)), target.output_id))
        sample = getattr(self, "last_resources", None) or {}
        pc = {}
        try:
            import psutil

            pc["CPU"] = (f"{psutil.cpu_percent():.0f}%", tr("The whole computer, every app"))
        except Exception:  # noqa: BLE001 (no psutil)
            pc["CPU"] = ("—", "")
        gpu = sample.get("gpu")
        pc["Graphics"] = (f"{gpu:.0f}%" if gpu is not None else "—", tr("The whole graphics card, every app"))
        ram = sample.get("ram_mb")
        pc["Memory"] = ((f"{ram / 1024:.1f} GB" if ram >= 1024 else f"{ram:.0f} MB") if ram else "—", memory_tip(sample))
        try:
            folder = self._recordings_folder()
            folder = folder if folder.exists() else Path(folder.anchor or Path.home())
            free = shutil.disk_usage(folder).free / 2**30
            pc["Disk"] = (tr("{free} GB Free", free=format(free, ".0f" if free >= 10 else ".1f")), str(folder))
        except (OSError, ValueError):
            pc["Disk"] = ("—", "")
        # (Petal 421) the head says what the pill says at that moment: its dot is the pill's colour; offline its
        # word is the pill's own words ("Ready to go live"), on air the status word the pill is coloured by
        word = getattr(self, "_render_word", "") or getattr(judge, "word", "") or "Smooth"
        if not clock:
            offline = (getattr(self, "_offline_clock", "") or "").split("  ·  ")[0]
            word = tr(offline) if offline else word
        return {"word": word, "cause": getattr(judge, "cause", "") or "", "level": self.live_side.garden.level,
                "on_air": self.live_side.garden.on_air,
                "clock": " · ".join(clock), "places": places, "pc": pc}

    def _open_garden_check(self, tab: str = "now"):
        """How SprigCast and the streams are doing (tiles, stream health, quick checks), and the last streams."""
        from sprigcast.app.garden_check import garden_check_popup

        # Python's lock handed back quickly while it's made and shown, as modal() does for the other pop-ups: this
        # one opens with open(), and went without (Garden check 76 ms, Last stream 57 ms on the PC, 2026-11-18).
        theme.ui_burst()
        was = getattr(self, "_garden_pop", None)
        try:
            if was is not None and was.isVisible():
                was.raise_()
                was.activateWindow()
                return was
        except RuntimeError:  # (closed: Qt already deleted it)
            pass
        pop = garden_check_popup(self._garden_snapshot, self._health_records(), self, self._open_logs,
                                 "health" if tab == "health" else "now", make_lighter=self._make_encoding_lighter,
                                 copies=self._shareable_copies, share=self._share_copy, gather=self._checkup)
        # (Lichen b4) not modal: it only shows how things are, so the main window's x (and the rest of the app)
        # keeps working while it is open, and closing the main window closes it too
        pop.setWindowModality(Qt.WindowModality.NonModal)
        pop.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._garden_pop = pop
        from sprigcast.app.modal import over_popup

        over_popup(pop)  # (Help's Go There, or a pop-up's own link: takes clicks while that pop-up is open)
        pop.show()
        return pop

    def _shareable_copies(self) -> list[tuple[str, str, str]]:
        """Garden check: copies of a page, picture or camera that can share one (copy id, its name, the original's)."""
        return [(copy.id, copy.name, original.name) for copy, original, _ in self.collection.shareable_copies()]

    def _share_copy(self, copy_id: str) -> None:
        """Garden check → Share: the copy's places show the original (one page instead of two)."""
        found = next(((c, o, canvas) for c, o, canvas in self.collection.shareable_copies() if c.id == copy_id), None)
        if found is None:
            return
        copy, original, canvas = found
        self.collection.share_copy(copy, original, canvas)
        log.info("garden check: source %s now shows %s on the %s canvas (one source instead of two)",
                 copy.id, original.id, canvas)
        self._changed()
        self._refresh_all()

    def _disk_free_gb(self, folder: Path) -> float | None:
        """Free space where recordings go, as last measured (None until the first answer). Measured on a worker,
        at most every 10 s: a hard drive waking up held the window 3.3 s in Garden check (tester PC, 2026-11-22)."""
        import shutil

        from sprigcast.core import workers

        known = getattr(self, "_disk_free", None)  # (folder, GB, when)
        fresh = known is not None and known[0] == folder and time.monotonic() - known[2] < 10
        if not fresh and not getattr(self, "_disk_asking", False):
            self._disk_asking = True

            def ask() -> None:
                try:
                    gb = shutil.disk_usage(folder if folder.exists() else folder.anchor or Path.home()).free / 2**30  # GB as Windows Explorer counts them (GiB), like Settings > Recording
                    self._disk_free = (folder, gb, time.monotonic())
                except OSError:
                    pass
                finally:
                    self._disk_asking = False

            self._disk_job = workers.run(ask, name="disk-free")
        return known[1] if known is not None and known[0] == folder else None

    def _garden_snapshot(self):
        """Today's numbers for the Garden check: the meter, the render loop, each place and quick checks."""
        import re

        from sprigcast.app.destinations import live_line, problem
        from sprigcast.app.garden_check import GardenSnapshot, recording_hours, recording_row, share_text
        from sprigcast.output.keys import probably_has_key

        sample = getattr(self, "last_resources", None) or {}
        lost, due = self._dropped_share()
        snap = GardenSnapshot(cpu=sample.get("cpu"), ram_mb=sample.get("ram_mb"), own_ram_mb=sample.get("own_ram_mb"),
                              gpu=sample.get("gpu"),
                              dropped=lost, due=due, word=getattr(self, "_render_word", "Smooth"),
                              word_cause=getattr(self, "_judge", None) and self._judge.cause or "")
        stats = getattr(self, "_last_stats", None)
        if stats is not None:
            snap.render_ms = stats.render_ms
        snap.disk_gb = self._disk_free_gb(self._recordings_folder())
        snap.disk_hours = recording_hours(snap.disk_gb, self._recording_kbps())
        if self.streaming is not None:
            sending = 0
            for _, st in self.streaming.streamers:
                level, text = live_line(st)
                kbps = re.match(r"(\d+) kbps", text)
                sending += int(kbps.group(1)) if kbps else 0
                canvas = str(getattr(st, "canvas_id", "") or getattr(st, "canvas", "") or "").capitalize()
                lost = int(getattr(st, "dropped", 0) or 0)
                share = lost / max(1, lost + int(getattr(st, "frames", 0) or 0))
                dropped = f"{lost} dropped" + (f" ({share_text(share)})" if lost else "")
                detail = "  ·  ".join(filter(None, [canvas, text.split(" · ")[0], dropped]))
                snap.rows.append((st.name, detail, level, {"good": "Good", "warning": "Slow", "bad": "Trouble"}
                                  .get(level, "Waiting")))
            snap.upload_kbps = sending
        else:
            for output in [o for o in self.collection.outputs if o.type == "stream"]:
                service = SERVICES.get(output.service or "custom", SERVICES["custom"])
                issue = problem(output, self.collection, probably_has_key) if output.enabled else None
                word, level = ("Off", "idle") if not output.enabled else (issue, "warning") if issue else ("Ready", "good")
                snap.rows.append((service.label, output.canvas.capitalize(), level, word))
        if self.recording is not None:
            seconds = int(self.recording.elapsed)
            snap.recording = f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
            codec = self.recording.label if getattr(self.recording, "sound_only", False) else \
                codec_short(self.recording.recorders[0][1].codec) if self.recording.recorders else ""
            level, word, detail = recording_row(self.recording)
            snap.rows.append(("Recording", "  ·  ".join(filter(None, [codec, detail])), level, word))
        snap.checks = self._garden_checks(snap)
        snap.overload = self._overload_text()
        return snap

    def _watch_flow(self, streamers) -> None:
        """Every meter tick: has any stream, recording or replay stopped getting frames (Recorder.check_flow)?
        Said loudly, and when no frames arrive at all the render thread makes its outputs again."""
        import time as _time

        from sprigcast.output.encoder_load import _encoders

        now = _time.monotonic()
        for kind, enc in _encoders(streamers, self.recording, self.replay):
            check = getattr(enc, "check_flow", None)
            try:
                why = check(now) if check is not None else None
            except Exception:
                log.exception("frame flow check")
                continue
            if not why:
                continue
            name = getattr(getattr(enc, "path", None), "name", kind)
            from sprigcast.core import pacing

            if pacing.stalled_within(FLOW_STALL_S + 30.0) and "still, after" not in why:
                # The whole PC stood still just before (Mikedog151's E2, 12-16: 20.6 s at go-live): the frames
                # come back by themselves, so not an error (the stall watch's line says what held it up)
                log.warning("%s %s wrote no frames for %.0f s or more after the PC stood still %.1f s: %s", kind,
                            name, FLOW_STALL_S, pacing._last_stall["ms"] / 1000, why)
            else:
                log.error("%s %s is writing no frames while SprigCast runs (%.0f s or more): %s", kind, name,
                          FLOW_STALL_S, why)
            if why.startswith("no frames arrive") and self.engine is not None:
                refresh = getattr(self.engine, "refresh_outputs", None)
                if refresh is not None:
                    refresh()
            self._say_no_frames(enc, kind, why, streamers)

    def _say_no_frames(self, enc, kind: str, why: str, streamers) -> None:
        """Tell the streamer, once per stall, when it has gone on past the first try to put it right: a recording
        ran ten minutes writing nothing, with the timer counting and only the log saying so (sim PC, 2026-11-28)."""
        if "still, after" not in why or getattr(enc, "_no_frames_said", None) == enc.stalls:
            return
        recording = any(enc is e for _, e in getattr(self.recording, "recorders", None) or [])
        streaming = any(enc is (getattr(st, "shared", None) or st) for _, st in streamers or [])
        if not (recording or streaming):
            return  # the Clip button's buffer: the log has it
        enc._no_frames_said = enc.stalls
        what = "recording and stream" if recording and streaming else "recording" if recording else "stream"
        doing = "saved or sent" if recording and streaming else "saved" if recording else "sent"
        self._warn_note(f"Your {what} is getting no picture (nothing is being {doing}). Stop it and start it "
                        "again. If it keeps happening, restart SprigCast and send us a report from the Help menu.",
                        30000)

    def _watch_encoders(self) -> None:
        """Every meter tick: is each running encoder keeping up? (Garden check offers a lighter one if not.)"""
        from sprigcast.output.encoder_load import EncoderWatch

        watch = getattr(self, "_encoder_watch", None)
        if watch is None:
            watch = self._encoder_watch = EncoderWatch()
        streamers = self.streaming.streamers if self.streaming is not None else None
        # Sampled and judged on a worker, read here a tick later: on the UI thread, while recording, it was 62 ms
        # of a meter tick on the PC (2026-11-18). One at a time; a tick that finds the last still going skips.
        job = getattr(self, "_encoder_job", None)
        if job is None or job.done():
            from sprigcast.core import workers

            recording, replay = self.recording, self.replay

            def judge() -> list[str]:
                watch.tick(streamers, recording, replay)
                return watch.overloaded()

            self._encoder_job = workers.run(judge, name="encoder-watch")
        self._watch_flow(streamers)
        busy = getattr(self, "_encoder_busy", [])
        if job is not None and job.done():
            try:
                busy = self._encoder_busy = job.result()
            except Exception:
                log.exception("encoder watch")
        if busy and busy != getattr(self, "_overload_logged", None):
            log.warning("encoder can't keep up: %s (codec %s)", " and ".join(busy),
                        ", ".join(watch.codecs.get(k, "?") for k in busy))
        if busy:
            self._offer_lighter(busy)
        self._overload_logged = busy
        self._watch_card_encoder()

    def _watch_card_encoder(self) -> None:
        """The graphics card's video encoder nearly full (85% or more for 15 s while live or recording) can't
        take a busy moment: frames go missing. Said once a session (the 3-way multistream on 2026-11-18 ran NVENC
        at 89-91% with six encodes and dropped frames in both recordings)."""
        load = (getattr(self, "last_resources", None) or {}).get("encoder")
        now = time.monotonic()
        if load is None or load < CARD_ENCODER_FULL or (self.streaming is None and self.recording is None):
            self._card_full_since = None
            return
        since = getattr(self, "_card_full_since", None)
        if since is None:
            self._card_full_since = now
            return
        if now - since < CARD_ENCODER_FULL_S or getattr(self, "_card_full_said", False):
            return
        self._card_full_said = True
        log.warning("the graphics card's encoder is %.0f%% busy with %d encodes: frames may go missing", load,
                    self._encode_sessions())
        self._saved_note(tr("Your graphics card's encoder is {load}% busy", load=format(load, '.0f')),
                         detail="Fewer outputs or a lower frame rate frees it", kind="warn", ms=20000)

    def _offer_lighter(self, busy: list[str]) -> None:
        """An overload: say so right away with the one-tap fix, not only in Garden check, and again every
        OVERLOAD_RESAY_S while it lasts. Said once a session, a 46 min recording lost 99% of its frames with one
        note at the start (Ubuntu VM, build 31, row 175)."""
        now = time.monotonic()
        said = getattr(self, "_lighter_offered", None)
        if said is not None and now - said < OVERLOAD_RESAY_S:
            return
        self._lighter_offered = now

        smaller = self._stream_480_offer(busy)
        if smaller:
            def use_480() -> None:
                for _place, apply in smaller:
                    apply()
                self._changed()
                log.info("encoder: %d place(s) set to 480p from the next stream (the streamer's pick)", len(smaller))
                self._saved_note(tr("480p saved for your next stream"))

            self._saved_note(tr("The stream can't keep up"), detail="480p is lighter, a little softer",
                             link="Use 480p", on_click=use_480, kind="warn", ms=30000)
            return

        def tap() -> None:
            self._saved_note(self._make_encoding_lighter())

        self._saved_note(tr("The encoder can't keep up with the {value}", value=' and '.join(busy)),
                         detail="Frames are going missing. A faster preset fixes it", link="Make it lighter",
                         on_click=tap, kind="warn", ms=30000)

    def _stream_480_offer(self, busy: list[str]) -> list:
        """The streams to offer 480p: only when the processor's encoder (x264) is behind on the stream while already
        on its lightest preset, so a faster preset can't help any more (Hemlock, Mike's build 11 log)."""
        from sprigcast.app import optimize
        from sprigcast.output.encoder_load import lighter

        watch = getattr(self, "_encoder_watch", None)
        if "stream" not in busy or watch is None or watch.codecs.get("stream") != "libx264":
            return []
        if lighter(self.collection.stream_encoder, "libx264"):
            return []  # a faster preset first: it doesn't soften the picture
        try:
            return optimize.to_480(self.collection)
        except Exception as exc:  # noqa: BLE001 (only an offer)
            log.debug("480p offer: %s", exc)
            return []

    def _overload_text(self) -> str:
        watch = getattr(self, "_encoder_watch", None)
        busy = watch.overloaded() if watch is not None else []
        if not busy:
            return ""
        return f"The encoder can't keep up with the {' and '.join(busy)}."

    def _make_encoding_lighter(self) -> str:
        """Garden check's one tap: faster encoder settings for what was overloaded, from the next start."""
        from sprigcast.output.encoder_load import make_lighter

        watch = getattr(self, "_encoder_watch", None)
        busy = watch.overloaded() if watch is not None else []
        done = make_lighter(self.collection, busy or ["stream", "recording"], watch.codecs if watch else None)
        if not done:
            return "Already as light as it goes. Try a smaller size in Settings › Going Live › Destinations."
        self._changed()
        log.info("Garden check: made the %s encoder lighter: stream %s, recording %s", " and ".join(done),
                 self.collection.stream_encoder.preset, self.collection.recording.encoder.preset)
        return f"Lighter settings saved. They start with your next {' and '.join(done)}."

    def _garden_checks(self, snap) -> list[tuple[str, bool, str]]:
        """Quick yes/no checks, only for things this setup has (no camera: no camera check)."""
        from sprigcast.app import ready

        now = time.monotonic()
        heard = getattr(self, "_heard_at", {})
        checks = []
        for kind, label, ok_tip, bad_tip in (
                ("audio_input", "Mic heard", "Your mic picked up sound in the last two minutes",
                 "No sound from your mic in the last two minutes: is it unplugged, or turned down?"),
                ("audio_output", "Desktop sound", "Desktop sound is coming through",
                 "No desktop sound in the last two minutes (fine if nothing is playing)")):
            # Mics: the same answer Stream doctor gives (app/ready.py), so the two never disagree (sweep #25). A
            # capture card's own sound is an audio input too, but not a mic.
            if kind == "audio_input":
                watch = getattr(self, "peak_watch", None)
                states = ready.mic_states(self.collection.sources, heard, now, watch.loudest() if watch else None)
                sources = [s for s, _state in states]
                ok = any(state == ready.HEARD for _s, state in states)
                quiet = [s.name for s, state in states if state == ready.QUIET] if ok else []
                if quiet:
                    # (Poppy) each half its own words, so both are translated; the chip's tr() leaves them as they are
                    ok_tip = tr(ok_tip) + "; " + tr("{names} heard nothing in the last two minutes",
                                                    names=", ".join(quiet))
            else:
                sources = [s for s in self.collection.sources if s.kind == kind]
                ok = any(now - heard.get(s.id, -1e9) < MIC_QUIET_S for s in sources)
            if sources:
                if kind == "audio_input" and ok and quiet:
                    # (Lichen b4) one mic heard but another heard nothing: not under All Good, said as a quiet note
                    checks.append((label, None, ok_tip))
                    continue
                if not ok and all(s.settings.get("muted") for s in sources):
                    # Muted by the streamer on purpose: said as it is, never a bump (user 2026-12-03, "A few bumps"
                    # on a recording going fine). (Dew, 0.7 build 5 PC) its name says so too, not "Mic Heard"
                    checks.append(("Mic muted" if kind == "audio_input" else label,
                                   None, "Your mic is muted" if kind == "audio_input" else "Desktop sound is muted"))
                    continue
                # A quiet mic only matters on air, and only once it has been quiet a while: half a minute without
                # talking made a clean recording read "A few bumps" (user 2026-12-03). Desktop sound is fine quiet.
                on_air = kind == "audio_input" and (self.streaming is not None or self.recording is not None)
                if kind == "audio_input" and not ok and not on_air:
                    # (Dew, 0.7 build 5 PC: "Mic Heard" with a dot while nobody had spoken) it says what it is
                    checks.append(("Mic quiet", None, "Your mic heard nothing in the last two minutes. That's fine"
                                   " until you go live or record."))
                    continue
                checks.append((label, True if ok else False if on_air else None, ok_tip if ok else bad_tip))
        cameras = [s.id for s in self.collection.sources if s.kind == "camera"]
        if cameras:
            sizes = getattr(self, "source_sizes", {}) or {}
            ok = any((sizes.get(i) or (0, 0))[0] > 0 for i in cameras)
            checks.append(("Camera on", ok, "Your camera is sending pictures" if ok else "No picture from your camera"))
        if self.streaming is not None:
            backlog = max((float(st.stats().get("backlog_s", 0) or 0) for _, st in self.streaming.streamers
                           if hasattr(st, "stats")), default=0.0)
            checks.append(("Upload has room", backlog < 1.0, "Everything is going out on time" if backlog < 1.0
                           else f"{backlog:.1f} s waiting to upload: your connection is behind"))
        if snap.disk_gb is not None:
            from sprigcast.app.garden_check import disk_low

            ok = not disk_low(snap.disk_gb, snap.disk_hours)
            hours = (f": about {snap.disk_hours:.0f} hours of recording at your settings" if snap.disk_hours and
                     snap.disk_hours >= 2 else f": about {snap.disk_hours * 60:.0f} minutes of recording at your "
                     "settings" if snap.disk_hours is not None else "")
            checks.append(("Disk has room", ok, f"{snap.disk_gb:.0f} GB free for recordings{hours}"))
        from sprigcast.app.destinations import room_line

        load, sessions = (getattr(self, "last_resources", None) or {}).get("encoder"), self._encode_sessions()
        clips, give_way = self._clip_encodes() if hasattr(self, "_clip_encodes") else (0, False)
        room = room_line(load, sessions, clips, give_way)
        if room is not None:
            checks.append(("Encoder has room", room[0], room[1]))
            from sprigcast.app.destinations import log_room

            self._room_said = log_room(getattr(self, "_room_said", None), load, sessions, clips, give_way, room[0])
        from sprigcast.output.recorder import is_hardware, streams_here

        picked = pick_codec()
        codec = codec_short(picked)
        # Every graphics-chip encoder counts (VideoToolbox, VA-API and Media Foundation read as "none" before: a
        # Mac always showed the warning, 2026-11-29). An Intel Mac streams on it too since 2026-12-01.
        gpu = is_hardware(picked)
        tip = (f"Recording and streaming use {codec}" if gpu and streams_here(picked)
               else f"Recordings use {codec}; streams use x264 on the CPU, as Apple's encoder on an Intel Mac "
                    "can't hold a steady bitrate" if gpu
               else "No graphics-card encoder: the CPU does the encoding. That's fine while the encoder keeps up "
                    "(Garden check says when it doesn't)")
        # No graphics-card encoder is how this PC is, not something going wrong: quiet, not a warning that kept
        # Garden check at "A few bumps" for good on PCs without one. An encoder that can't keep up is said above.
        # (Lichen, Linux build 15) named for what it is: "GPU Encoder" with a grey dot read as if there were one
        checks.append(("GPU encoder", True, tip) if gpu else ("CPU encoding", None, tip))
        return checks

    def _recording_kbps(self) -> int | None:
        """What a recording writes a second, video and sound for every canvas it records, or None when it records
        at a quality rather than a bitrate (its size can't be told ahead)."""
        rec = self.collection.recording
        if rec.encoder.rate_control == "cqp":
            return None
        canvases = [cv for cv in self.collection.canvases if cv.enabled and cv.id in rec.canvases] or [None]
        tracks = max(1, len(rec.audio_tracks))
        return len(canvases) * (rec.bitrate_kbps + rec.encoder.audio_kbps * tracks)

    def _clip_encodes(self) -> tuple[int, bool]:
        """(Clips' own running video encodes, whether they give way to a stream's encoder when it goes live)."""
        replay = getattr(self, "replay", None)
        if replay is None:
            return 0, False
        lent = getattr(replay, "_borrowed", None) or set()
        ids = list(getattr(replay, "canvas_ids", None) or ())
        own = [enc for i, enc in enumerate(getattr(replay, "buffers", None) or [])
               if (ids[i] if i < len(ids) else None) not in lent]
        own += [enc for enc, borrowed in (getattr(replay, "_next", None) or {}).values() if not borrowed]
        own = {id(enc) for enc in own if getattr(enc, "running", True)}
        rec = self.collection.recording
        give_way = (bool(own) and self.streaming is None and bool(getattr(rec, "same_as_stream", False))
                    and not os.environ.get("SPRIGCAST_OWN_CLIP_ENCODER"))
        return len(own), give_way

    def _encode_sessions(self) -> int:
        """Video encodes running now, each once: recording and clips, shared stream groups, other destinations,
        each quality of Twitch Enhanced Broadcasting, and a stream's encoder that a recording or the clips kept
        running after it ended (six ran where the log said 2: PC, 2026-12-31)."""
        found = list((getattr(getattr(self, "encoders", None), "encoders", None) or {}).values())
        if self.streaming is not None:
            shared = getattr(self.streaming, "shared", [])
            linked = {id(link) for enc in shared for link in enc.links}
            found += shared
            for _, st in self.streaming.streamers:
                if id(st) not in linked:
                    found += [t.encoder for t in getattr(st, "tracks", None) or () if hasattr(t, "encoder")] or [st]
        found += (getattr(getattr(self, "recording", None), "borrowed", None) or {}).values()
        replay = getattr(self, "replay", None)
        found += getattr(replay, "buffers", None) or []
        found += [enc for enc, _borrowed in (getattr(replay, "_next", None) or {}).values()]
        return len({id(enc) for enc in found if getattr(enc, "running", True)})

    def _open_logs(self) -> None:
        from sprigcast.app.logbook import log_dir

        folder = log_dir()
        folder.mkdir(parents=True, exist_ok=True)
        open_folder(folder)

    def _remind_light(self) -> None:
        """A light PC where Optimize was closed and nothing light was ever applied: say so at each start, with
        the one tap, until it is."""
        from sprigcast.app import lowend

        try:
            why = lowend.light_unset()
        except Exception as exc:  # noqa: BLE001 (only a reminder)
            log.debug("light reminder: %s", exc)
            return
        if not why:
            return
        log.info("light reminder: this %s has %s and no light settings yet", systems.MACHINE, ", ".join(why))
        self._saved_note(tr("This {machine} runs smoother with lighter settings", machine=systems.MACHINE), detail="Optimize sets them in a minute",
                         link="Optimize", on_click=lambda: self.open_optimizer(), kind="warn", ms=30000)

    def take_tour(self) -> None:
        """Help → Take the tour with Pip (app/tour.py)."""
        from sprigcast.app import tour

        tour.start(self)

    def first_run_optimizer(self) -> None:
        """Once on a fresh install: Get started (which makes the blooms too), then Optimize for this PC
        (it also covers the old light-settings suggestion), each offered only once; then Pip offers the tour."""
        from sprigcast.app import getting_started, tour

        if QApplication.activeModalWidget() is not None:
            # A message is waiting for an answer (no graphics driver, a garden that couldn't be read): Get
            # started opened on top of it and hid it, so a PC with no picture showed a black preview behind a
            # welcome card (Windows virtual PC, test build 16, 2026-11-28). Wait until it is answered.
            QTimer.singleShot(1000, self.first_run_optimizer)
            return
        from sprigcast.app.settings_window import REOPEN_AT

        reopen = str(QSettings().value(REOPEN_AT, "") or "")
        if reopen:  # Apply reopened SprigCast for a new look: back on the Settings page it was on
            QSettings().remove(REOPEN_AT)
            self._open_settings(reopen)
            return
        answers = self._first_run_steps()
        # The tour is a switch on Get started now, not a pop-up of its own after the others (user 2026-11-28).
        if answers is not None and answers.tour and self.isVisible():
            tour.start(self)

    def _first_run_steps(self):
        """A first start's pop-ups, as few as they can be (user 2026-11-28, "Fold them": a new install showed
        four in a row). Get started, then Optimize fitted to its answers; the tour is a switch on Get started.
        "Not now" on Get started ends it there: a quiet note says where it lives, and nothing else opens.
        Returns Get started's answers when it was finished now, else None."""
        from sprigcast.app import getting_started, optimize, tour
        from sprigcast.app.starter import is_fresh

        settings = QSettings()
        answers = None
        asked = False
        if not settings.value(getting_started.DONE, False, type=bool):
            settings.setValue(getting_started.DONE, True)
            if is_fresh(self.collection):  # only the example blooms: a new install
                asked = True
                offer = not settings.value(tour.OFFERED, False, type=bool)
                settings.setValue(tour.OFFERED, True)
                answers = self.open_getting_started(offer_tour=offer)
        from sprigcast.app import modal as modal_state

        # SprigCast was closed with Get started open: Optimize and the Starter kit opened one after the other
        # during the close, which then took its whole 20 s (sim PC, 2026-11-28). Optimize is offered next time.
        if modal_state.closing():
            return None
        if settings.value(optimize.DONE, False, type=bool):
            self._remind_light()
            if answers is not None:
                self._after_get_started(answers)
            return answers
        settings.setValue(optimize.DONE, True)
        if answers is not None:
            self._after_get_started(answers)
            return answers
        if asked:  # "Not now": no Welcome, Starter kit and tour pop-ups after it. A light PC is reminded later.
            log.info("first start: Get started closed; nothing else opened")
            self._saved_note(tr("Set up whenever you like"), detail="Tools, then Get started", link="Get started",
                             on_click=lambda: self._get_started_from_menu(), ms=20000)
            return None
        self.open_optimizer(first_run=True)  # an older install that never saw Optimize
        return None

    def _after_get_started(self, answers) -> None:
        """Going live: Stream Setup, with Best for This PC picked. Only recording: Optimize, fitted to that."""
        if answers.live:
            self.open_stream_setup(first=True, record=answers.record)
        else:
            self.open_optimizer(wants=(False, answers.record))

    def _get_started_from_menu(self) -> None:
        """Tools → Get started: as on a first start, Stream Setup (or Optimize, for recording) follows."""
        from sprigcast.app import modal as modal_state

        answers = self.open_getting_started()
        if answers is not None and not modal_state.closing():
            self._after_get_started(answers)

    def open_getting_started(self, offer_tour: bool = False):
        """Get started: what you make, live or record, which shape. Sets up a garden named after the show,
        a path for how it goes out, the canvases, then makes the blooms that fit with the gear picked in step 2. Returns the answers, or None if closed."""
        from PySide6.QtWidgets import QDialog

        from sprigcast.app import getting_started as gs
        from sprigcast.app.starter import is_fresh
        from sprigcast.core.gardens import DEFAULT_GARDEN, DEFAULT_PATH, ShelfError

        if self.gardens.busy():
            msgbox.information(self, tr("Get started"), tr("Stop streaming and recording first."))
            return None

        def list_gear() -> gs.Gear:
            return gs.Gear(cameras=list_cameras(), mics=[d.name for d in list_audio_devices(loopback=False)],
                           speakers=[d.name for d in list_audio_devices(loopback=True, rescan=False)])

        dialog = gs.GettingStartedDialog(self, list_gear=list_gear, offer_tour=offer_tour)
        if modal(dialog) != QDialog.DialogCode.Accepted:
            log.info("get started: closed")
            return None
        answers = dialog.answers()
        log.info("get started: %s, live %s, record %s, %s", answers.content, answers.live, answers.record, answers.shape)
        shelf = self.gardens.shelf
        fresh = is_fresh(self.collection)
        try:
            # Garden: a fresh install's garden takes the show's name; otherwise a new one is made for it.
            garden_name = gs.free_name(gs.content_label(answers.content),
                                       [g.name for g in shelf.gardens() if g.id != shelf.garden().id])
            if fresh:
                if shelf.garden().name == DEFAULT_GARDEN:
                    shelf.rename("garden", shelf.garden().id, garden_name)
            else:
                garden_name = gs.free_name(garden_name, [g.name for g in shelf.gardens()])
                entry = self.gardens._new("garden", garden_name)
                problem = self.gardens.switch("garden", entry.id)
                if problem:
                    msgbox.information(self, tr("Get started"), tr(problem))
                    return None
            # Path: a new install's (or one with no places yet) takes the new name; otherwise a new one is made.
            path_name = gs.plan_path_name(answers)
            current = shelf.path()
            has_places = any(o.type == "stream" for o in self.collection.outputs)
            if (fresh or not has_places) and current.name == DEFAULT_PATH:
                shelf.rename("path", current.id,
                             gs.free_name(path_name, [p.name for p in shelf.paths() if p.id != current.id]))
            else:
                entry = self.gardens._new("path", gs.free_name(path_name, [p.name for p in shelf.paths()]))
                problem = self.gardens.switch("path", entry.id)
                if problem:
                    msgbox.information(self, tr("Get started"), tr(problem))
                    return None
        except ShelfError as exc:
            msgbox.information(self, tr("Get started"), str(exc))
            return None
        gs.apply_path(answers, self.collection)
        self.show_canvases(answers.shape)
        shelf.sync_path(self.collection)
        self._changed()
        self._refresh_stream_boxes()
        self.gardens._changed()
        self._grow_from_gear(answers, dialog.gear(), dialog.found or gs.Gear())
        self.show_canvases(answers.shape)  # vertical versions switch both canvases on: keep the shape picked
        self.statusBar().showMessage(tr("Set up {garden_name} on {name}.", garden_name=garden_name, name=shelf.path().name), 8000)
        return answers

    def _grow_from_gear(self, answers, picks, gear) -> list[str]:
        """Get started's step 2: the blooms for the show, made with the camera, capture card, mic and sound."""
        from sprigcast.app import getting_started as gs
        from sprigcast.app.starter import StarterChoice, build_starter, is_fresh

        blooms, names = gs.plan_blooms(answers)
        monitor = None
        if "Gaming" in blooms and picks.capture is None:  # the screen, for the Gaming (or Screen) bloom
            monitors = list_monitors()
            m = next((m for m in monitors if m.primary), monitors[0] if monitors else None)
            monitor = (m.index, m.width, m.height) if m is not None else None
        choice = StarterChoice(
            camera=self._device_source_settings(picks.camera) if picks.camera is not None else None,
            monitor=monitor, mic=picks.mic, desktop=None, app_sounds=gs.plan_sound(answers), blooms=blooms,
            vertical=answers.shape != "horizontal", replace_example=is_fresh(self.collection), names=names,
            capture=self._device_source_settings(picks.capture) if picks.capture is not None else None,
            capture_audio=gs.capture_audio(picks.capture.name, gear.mics) if picks.capture is not None else None,
            show=answers.content, live=answers.live)
        made = build_starter(self.collection, choice)
        self._after_starter(made)
        return made

    def _palette_first_press(self) -> None:
        if not getattr(self, "_palette_pressed", False):
            self._palette_pressed = True
            log.info("command search: button pressed (first time)")

    def _open_palette(self) -> CommandPalette:
        theme.ui_burst()  # (as modal() does)
        palette = CommandPalette(self._palette_commands(), self)
        palette.finished.connect(palette.deleteLater)  # every closed one used to stay, hidden, until SprigCast closed
        palette.open()
        log.info("command search opened")
        return palette

    def _hotkey_note(self, text: str) -> None:
        """A hotkey that couldn't do anything says why: in the status bar, and back to an app that ran it."""
        self._last_hotkey_note = text
        log.info("hotkey: couldn't: %s", text)
        self._say(tr(text))

    _via: str | None = None  # who asked for what's happening now: "a hotkey", "an app"; None: the window itself

    @contextlib.contextmanager
    def _asked_by(self, who: str):
        """Start, stop and switch lines say where they came from while this holds (row 199)."""
        before, self._via = self._via, who
        try:
            yield
        finally:
            self._via = before

    def _from(self) -> str:
        """"from a hotkey", "from an app" or "from the window", for the log."""
        return f"from {self._via or 'the window'}"

    def _where_am_i(self) -> str:
        """Whether SprigCast was in front, behind other windows or minimized (a global hotkey's line)."""
        if self.isMinimized():
            return "minimized"
        return "in front" if self.isActiveWindow() else "in the background"

    def _on_hotkey(self, action: str, how: str = "window") -> None:
        """A hotkey was pressed: said in the log (action only, never the keys), then done (row 199, user
        2026-12-02: presses weren't logged on any system)."""
        if how == "an app":  # Stream Deck, Streamer.bot... through the Control API
            log.info("hotkey: %s run by an app", action)
        else:
            log.info("hotkey: %s pressed (%s, SprigCast %s)", action, how, self._where_am_i())
        with self._asked_by("an app" if how == "an app" else "a hotkey"):
            if not self._run_hotkey(action):
                log.info("hotkey: %s did nothing: what it's for isn't here (removed, or not set up)", action)

    def _run_hotkey(self, action: str) -> bool:
        """Does a hotkey's action; False when there's nothing for it to act on."""
        from sprigcast.app.hotkeys import AWAY_TOGGLE, MUTE_ALL, SOUND_PREFIX, TOGGLE_CLIPS, TOGGLE_MODE

        self._last_hotkey_note = None
        if action == AWAY_TOGGLE:
            from sprigcast import away_mode
            from sprigcast.app.phone_link import end_away, start_away

            (end_away if away_mode.is_away() else start_away)(self, "a hotkey")
        elif action.startswith(("garden:", "path:")):
            self.gardens.hotkey(action)
        elif action == TOGGLE_CLIPS:
            self._toggle_replay(self.replay is None)
        elif action == TOGGLE_MODE:
            self._set_mode("live" if self.mode == "build" else "build")
        elif action == MUTE_ALL:
            sounds = [c for c in self.collection.sources if c.kind in self.AUDIO_KINDS]
            mute = any(not c.settings.get("muted", False) for c in sounds)
            for config in sounds:
                if bool(config.settings.get("muted", False)) != mute:
                    self._on_audio_changed(config.id, {"muted": mute})
        elif action.startswith(SOUND_PREFIX):
            source_id, _, what = action[len(SOUND_PREFIX):].rpartition(":")
            config = next((c for c in self.collection.sources if c.id == source_id), None)
            if config is None:
                return False
            if what == "vod":  # VOD-safe on / off: in or out of places set to VOD-safe sound
                from sprigcast.audio.mixer import is_music

                self._on_audio_changed(source_id, {"vod": not config.settings.get("vod", not is_music(config))})
                return True
            muted = bool(config.settings.get("muted", False))
            want = {"mute": True, "unmute": False}.get(what, not muted)
            if want != muted:
                self._on_audio_changed(source_id, {"muted": want})
        elif action == SAVE_REPLAY:
            self._save_replay()
        elif action == SCREENSHOT:
            self._screenshot(background=True)
        elif action.startswith("plugin:"):
            plugin_hooks.run_hotkey(self.api, action, self._hotkey_note)
        elif action.startswith("light:"):
            from sprigcast import key_lights

            return key_lights.run_hotkey(action)
        elif action.startswith(GAME_PREFIX):
            self._game_grab(action[len(GAME_PREFIX):])
        elif action.startswith(STAND_BY_PREFIX):
            from sprigcast.app import stand_by_menu

            source_id = action[len(STAND_BY_PREFIX):]
            config = next((c for c in self.collection.sources if c.id == source_id), None)
            if not stand_by_menu.can_stand_by(config):
                return False
            stand_by_menu.set_on(config, not stand_by_menu.is_on(config))
            self._stand_by_changed(source_id)
        elif action.startswith(MEDIA_PREFIX):
            source_id, _, what = action[len(MEDIA_PREFIX):].rpartition(":")
            self.media_control(source_id, what)
        elif action == TOGGLE_STREAM:
            self._toggle_streaming()
        elif action == TOGGLE_RECORD:
            self._toggle_recording()
        elif action == PAUSE_RECORD:
            self.pause_recording(None)
        elif action == CHAPTER_MARK:
            self.mark_chapter()
        elif action.startswith(STATE_PREFIX):
            part_id, _, name = action[len(STATE_PREFIX):].partition(":")
            part = next((p for p in self.collection.parts() if p.id == part_id), None)
            if part is None or (name and not any(s.name == name for s in part.states)):
                return False
            self._set_sprig_state(part_id, name or None)
        elif action.startswith(SCENE_PREFIX):
            scene_id = action[len(SCENE_PREFIX):]
            if not any(s.id == scene_id for s in self.collection.scenes):
                return False
            self.collection.set_active(scene_id)
            log.info("bloom switched to %s (%s)", scene_id, self._from())
            self._changed()
            self._refresh_scenes()
            self._refresh_previews()
        else:
            return False
        return True

    # Stats -----------------------------------------------------------------------

    def _has_key(self, ref) -> bool:
        try:
            return bool(ref and get_key(ref))
        except Exception:
            return False

    def _checkup(self) -> doctor.Checkup:
        """What the stream doctor looks at, gathered now."""
        stats = self._last_stats
        judge = getattr(self, "_judge", None)
        # Over the status word's last seconds, not one second's: a bloom switch's second isn't how the PC draws.
        drawing = judge.drawing() if judge is not None else None
        if drawing is None and stats is not None:
            drawing = (stats.fps, stats.render_ms)
        return doctor.Checkup(
            collection=self.collection,
            has_key=self._has_key,
            codec=pick_codec(),
            render_fps=drawing[0] if drawing else None,
            render_ms=drawing[1] if drawing else None,
            gpu_pct=doctor.gpu_load(),
            loudest=self.peak_watch.loudest(),
            heard_at=dict(getattr(self, "_heard_at", {})),
            statuses=dict(self.source_statuses),
            last_streams=doctor.load_last_streams(QSettings()),
            free_gb=doctor.free_space_gb(self._recordings_folder()),
            recording_kbps=self._recording_kbps(),
            recording_planned=bool(self.collection.recording.canvases),
            upload_kbps=doctor.usable_upload(QSettings()),
            unreachable=[] if self.streaming is not None else list(getattr(self, "_unreachable_lines", [])),
            camera_sizes=self._camera_sizes(),
            slow_sources=self.engine.slow_sources() if hasattr(self.engine, "slow_sources") else {},
            set_sound=self._on_audio_changed_now,
            set_source=self._set_source_now,
            weak=self._weak_pc(),
        )

    def _weak_pc(self) -> list[str]:
        from sprigcast.app import lowend

        try:
            return lowend.weak_now()
        except Exception as exc:  # noqa: BLE001 (only a check)
            log.debug("weak PC check: %s", exc)
            return []

    def _follow_hdr(self) -> bool:
        """A camera or capture card turned HDR or SDR: SprigCast's HDR look goes on or off (core/hdr_follow.py)."""
        from sprigcast.core import hdr_follow

        changed = False
        for source_id, source in list(self.engine._sources.items()):
            hdr = getattr(getattr(source, "_feed", None), "hdr", None)
            if hdr is None:
                continue
            config = next((s for s in self.collection.sources if s.id == source_id), None)
            if config is not None and hdr_follow.follow(config, hdr):
                changed = True
        return changed

    def _camera_sizes(self) -> dict:
        """Each open camera or capture card: (the size its device delivers, the size its source uses)."""
        sizes = {}
        for source_id, source in list(self.engine._sources.items()):
            feed = getattr(source, "_feed", None)
            given = getattr(feed, "given", None) or getattr(feed, "picture", None)
            used = getattr(source, "_size", None)  # (never `size`: a text would be drawn for it)
            if feed is not None and given and isinstance(used, tuple) and len(used) == 2 and min(used) > 0:
                sizes[source_id] = ((int(given[0]), int(given[1])), (int(used[0]), int(used[1])))
        return sizes

    def _doctor_warnings(self) -> list[str]:
        """The Stream doctor's quick check when going live: only serious problems."""
        checkup = self._checkup()
        checkup.gpu_pct = None  # nvidia-smi can take a moment; the full doctor checks it
        return [f.text for f in doctor.examine(checkup) if f.level == "bad"]

    def _doctor_says_go(self, first: list[str] | None = None, get_key: str | None = None) -> bool:
        """Quick check when going live: only serious problems ask first. first: what going live found itself
        (two places on one stream key), shown above the doctor's. get_key: a TikTok place on a used key; when
        that is all there is to say, the card's middle button is Get Key for it (Petal)."""
        bad = [*(first or []), *self._doctor_warnings()]
        if not bad:
            return True
        alone = get_key is not None and len(bad) == 1
        words = tr("This TikTok Stream Key was already used for a live. Get a new one if TikTok doesn't connect.") if alone \
            else "\n\n".join(bad)
        box = msgbox.MessageCard(tr("Stream doctor"), words, self, "warn", width=520)
        box.add_button(tr("Cancel"))
        doctor_button = box.add_button(tr("Get Key") if alone else tr("Open doctor"))
        go = box.add_button(tr("Go live anyway"), primary=True)
        modal(box)
        if box.clicked is go:
            if alone:
                log.info("going live: on the used stream key anyway")
            return True
        if box.clicked is doctor_button:
            if alone:
                log.info("going live: held for Get Key on place %s", get_key)
                self._open_place(get_key, get_key=True)
            else:
                self._open_doctor()
        return False

    def _open_doctor(self) -> None:
        """(0.8, Petal set 14) Stream Doctor and Garden Check are one window: the doctor's findings and their
        one-click fixes are its "Needs a Look" rows."""
        self._open_garden_check()

    def _refresh_stats_panel(self) -> None:
        """All the Numbers (Ctrl+Shift+S): only while it is open (once a second, with the engine's numbers)."""
        from sprigcast.core.scene import drawing_fps

        services = {o.id: o.service for o in self.collection.outputs if o.type == "stream"}
        outputs = []
        if self.streaming is not None:
            for _, st in self.streaming.streamers:
                outputs.append((st.name, st, services.get(getattr(st, "output_id", None)) or "custom"))
        if self.recording is not None:
            recorders = list(self.recording.recorders)
            for canvas_id, rec in recorders:
                label = tt("Recording") if len(recorders) == 1 else f"{tt('Recording')} · {tt(str(canvas_id).title())}"
                outputs.append((label, rec))
        parts = getattr(self, "_side_parts", None) or {}
        clock = ""
        for kind, word in (("live", "Live"), ("rec", "Recording")):
            if kind in parts:
                top = parts[kind][0]
                clock = f"{tt(word)} {top // 3600}:{top // 60 % 60:02d}:{top % 60:02d}"
                break
        judge = getattr(self, "_judge", None)
        canvases = self.collection.canvases
        self.stats_panel.refresh(self._last_stats, outputs, self._recordings_folder(),
                                 resources=getattr(self, "last_resources", None),
                                 word=getattr(judge, "word", "") or "Starting", clock=clock,  # (no word before the first second is judged)
                                 canvas=canvases[0] if canvases else None, drawing_fps=drawing_fps(canvases))


class _RowsNeed(QObject):
    """Tells `changed` when the inspector's rows ask for new room or its scroll area is resized (a font, a
    leaf's rows shown or hidden): once per turn of events."""

    def __init__(self, panel: QWidget, scroll: QWidget, changed) -> None:
        super().__init__(scroll)
        self._changed = changed
        self._queued = False
        panel.installEventFilter(self)
        scroll.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Resize, QEvent.Type.Show) and not self._queued:
            self._queued = True
            QTimer.singleShot(0, self, self._tell)
        return False

    def _tell(self) -> None:
        self._queued = False
        self._changed()
