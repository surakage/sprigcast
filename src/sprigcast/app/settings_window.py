"""The Settings window: one place for every option, a page for each topic picked from the side.

My Setup opens first: whether you're ready to stream, and a card for each part with its main settings (settings_home.py). Then
General, Look, Stream, Sound, Video, Recording, Hotkeys, Connections and Updates, each a few short tabs
(settings_parts.short_tabs) of cards of rows. The plain pages are in settings_pages.py.

Rows most people never need (encoder internals, output scaling, ports...) show only with Expert on, a switch at the
foot of the rail that's remembered. Save and Apply write the changes into the scene collection and QSettings; the
main window then refreshes itself (see MainWindow._after_settings).
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

from PySide6.QtCore import QEvent, QObject, QSettings, QSize, QStringListModel, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QGridLayout,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import a11y
from sprigcast.app import theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.core import systems
from sprigcast.app import message as msgbox
from sprigcast.app.segmented import Segmented, room_for_bold
from sprigcast.app.live_stage import Switch, heading
from sprigcast.app.output_page import (  # noqa: F401 (stream_delay and apply_naming are imported from here)
    CameraTab,
    _scrolled,
)
from sprigcast.app.recording_dialog import RecordingPage
from sprigcast.app.settings_pages import SimplePages
from sprigcast.app.settings_parts import CardRow, Experts, SetRow, row_of, short_tabs
from sprigcast.app.settings_cards import PageCards, SetCard, held, hidden, line
from sprigcast.app.settings_parts import style as parts_style
from sprigcast.app.stream_dialog import StreamPage
from sprigcast.app.theme import chosen_theme
from sprigcast.core.scene import SceneCollection
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

# Settings 0.8 (Petal's plan, user OK 2026-12-23 "one page per job"): eleven pages, one job each.
TABS = ["My Setup", "Going Live", "Recording", "Canvas", "Sound", "Look", "Building", "Performance", "Hotkeys",
        "Connections", "App", "Account"]  # (Petal ACCOUNT-SPEC) Account last; its row shows only in a build with accounts
# Older names, and the windows that left Settings, land somewhere sensible ("Tab/Sub": a page's own tab).
TAB_ALIASES = {"Output": "Going Live/Picture and Encoder", "Clips": "Recording/Clips", "Replay": "Recording/Clips",
               "Advanced": "App", "Camera": "Canvas/Virtual Camera", "Plugins": "App",
               "Accounts": "Going Live/Destinations",  # sign-in is on each place now (user, 2026-11-19)
               "Audio": "Sound", "About": "App/Updates", "Stream": "Going Live", "Video": "Canvas", "General": "App", "Updates": "App/Updates",
               # (0.8) every tab that moved, by its old address
               "Stream/Quality": "Going Live/Picture and Encoder", "Stream/Destinations": "Going Live/Destinations",
               "Video/Canvases": "Canvas/Canvases", "Video/Virtual Camera": "Canvas/Virtual Camera",
               "Video/This PC": "Performance", "General/This PC": "Performance",
               "General/Startup": "App/Startup", "General/Going Live": "Going Live/Start and Stop",
               "General/Editing": "Building", "General/Privacy": "App/Your Data", "General/Backup": "App/Your Data",
               "General/Updates": "App/Updates", "Updates/Updates": "App/Updates", "Updates/About": "App/Updates",
               "Recording/Where": "Recording/What to Record", "Recording/Record": "Recording/What to Record",
               "Recording/Quality": "Recording/Picture and Encoder", "Recording/Recording Quality": "Recording/Picture and Encoder"}
PAGE_ALIASES = {"Appearance": "Look", "Home": "My Setup", "Stream": "Going Live", "Video": "Canvas",
                "General": "App", "Updates": "App"}  # pages renamed, any tab of theirs
SUB_ALIASES = {"places": "destinations", "recording/recording": "recording/what to record",
               "recording/where": "what to record", "recording/record": "what to record",
               "recording/quality": "picture and encoder", "recording/recording quality": "picture and encoder", "going live/quality": "picture and encoder", "going live/stream quality": "picture and encoder"}


def sound_page(tab: str) -> str:
    """The Sound window's page for a name that used to be in Settings ("Audio/Sounds"): "" for any other."""
    page, _, sub = TAB_ALIASES.get(tab, tab).partition("/")
    return (sub or "devices").lower() if page in ("Sound", "Audio") else ""


def where_is(tab: str) -> tuple[str, str]:
    """(page, its tab or "") for a page's name, today's or an older one."""
    tab = TAB_ALIASES.get(tab, tab)
    page, _, sub = tab.partition("/")
    page = PAGE_ALIASES.get(page, page)
    if page not in TABS:
        return "App", ""
    sub = SUB_ALIASES.get(sub.lower(), SUB_ALIASES.get(f"{page}/{sub}".lower(), sub).rpartition("/")[2])
    return page, sub


# A page's old tab -> the card it is now (one page each, no tabs: user 12-29)
OLD_TABS = {"canvases": "Horizontal", "virtual camera": "SprigCast Camera", "startup": "When your PC starts", "your data": "Settings File",
            "picture and encoder": "Picture", "start and stop": "Ask me first", "what to record": "What gets recorded"}

ABOUT = {  # one line about each page, for screen readers
    "My Setup": "What's ready, and what still needs setting up.",
    "Going Live": "Where you go live, how good it looks, and what starts and stops with it.",
    "Recording": "What gets recorded, where it's saved, how good it looks, and clips.",
    "Canvas": "Your canvases and the virtual camera.",
    "Sound": "Your mic, desktop sound and apps, and how loud they are.",
    "Look": "How SprigCast looks and reads: theme, text size, colors and language.",
    "Building": "Snapping, what shows on the canvas, and projectors.",
    "Performance": "How much of this computer SprigCast uses, and while you're live.",
    "Hotkeys": "Keys for going live, blooms, sounds and plugins.",
    "Connections": "Apps on this computer, the Twitch extension, and remote control.",
    "App": "How SprigCast starts, its updates, and your data.",
    "Account": "Your optional SprigCast account: its backup, sign-ins and privacy.",
}
EXPERT = "settings/expert"  # QSettings: show the expert rows
PREVIEW_LIVE = "general/preview_live"  # QSettings: how the previews draw while live or recording
PREVIEW_SHOWN = "live/preview"  # QSettings: the Live screen's previews on or off, any time (right-click → Preview)
PREVIEW_CHOICES = {"smooth": "Smooth (30 fps)", "light": "Light (15 fps)"}  # while live; "off" is the switch
PREVIEW_PICKS = {"smooth": "Smooth 30 fps", "light": "Light 15 fps"}  # the quick picks' own words (mockup 26)
PREVIEW_FPS = {"smooth": 30, "light": 15, "off": 0}

# Settings search: what you might type, and where it lives ("Tab/Sub"). expert: shown only with Expert on.
SEARCH: list[tuple[str, str, bool]] = [
    ("Stream Setup", "Going Live/Destinations", False), ("My setup", "My Setup", False),
    ("Theme", "Look/Theme", False), ("Text size", "Look/Theme", False), ("Colors", "Look/Theme", False),
    ("Color-Blind friendly", "Look/Theme", False), ("High contrast", "Look/Theme", False),
    ("Spacing", "Look/Theme", False), ("Look preview", "Look/Preview", False),
    ("Holiday effects", "Look/Theme", False), ("Birthday", "Look/Theme", False),
    ("Language", "Look", False), ("Open SprigCast", "App/Startup", False),
    ("Start with Windows", "App/Startup", False), ("Start minimized", "App/Startup", False),
    ("System tray", "App/Startup", False), ("Keep running in the tray", "App/Startup", False),
    ("Close to the tray", "App/Startup", False), ("Minimize to the tray", "App/Startup", False),
    ("Features", "App/Startup", False),
    ("Before going live", "Going Live/Start and Stop", False), ("Before ending the stream", "Going Live/Start and Stop", False),
    ("Before stopping a recording", "Going Live/Start and Stop", False), ("Ask me first", "Going Live/Start and Stop", False),
    ("Keep recording after the stream", "Going Live/Start and Stop", False), ("Record when I go live", "Going Live/Start and Stop", False),
    ("Instant replay", "Recording/Clips", False),
    ("Snapping", "Building", False), ("Snap distance", "Building", False),
    ("Show outside the canvas", "Building", False), ("Plugin samples", "Building", False),
    ("Keep original size", "Building", False),
    ("Projectors", "Building", False), ("Always on top", "Building", False),
    ("Reopen next time", "Building", False), ("Hide the mouse pointer", "Building", False),
    ("Hide SprigCast from capture", "Performance", False), ("Screen capture", "Performance", False), ("Privacy", "App/Your Data", False),
    ("Share logs", "App/Your Data", False), ("Keep logs", "App/Your Data", False),
    ("Install ID", "App/Your Data", False),
    ("Backup", "App/Your Data", False), ("Settings file", "App/Your Data", False),
    ("Save settings to a file", "App/Your Data", False), ("Load settings from a file", "App/Your Data", False),
    ("Export settings", "App/Your Data", False), ("Import settings", "App/Your Data", False), ("Import from OBS", "App/Your Data", False),
    ("Import from Streamlabs", "App/Your Data", False), ("Import from Meld", "App/Your Data", False),
    ("Clear my data", "App/Your Data", False),
    ("This PC", "Performance", False), ("Optimize for this PC", "Performance", False),
    ("Priority", "Performance", False), ("Graphics card", "Performance", False),
    ("Hidden sources", "Performance", False), ("Preview while live", "Performance", False),
    ("Preview speed", "Performance", False), ("Plugin motion", "Performance", False),
    ("Places to stream", "Going Live/Destinations", False), ("Stream key", "Going Live/Destinations", False),
    ("Server", "Going Live/Destinations", False), ("Resolution", "Going Live/Destinations", False),
    ("Frame rate (stream)", "Going Live/Destinations", False), ("Bitrate (stream)", "Going Live/Destinations", False),
    ("Auto-pilot bitrate", "Going Live/Destinations", False), ("Twitch Enhanced Broadcasting", "Going Live/Destinations", False),
    ("Bandwidth test (Test only)", "Going Live/Destinations", False), ("Ignore service recommendations", "Going Live/Destinations", True),
    ("Stream encoder", "Going Live/Picture and Encoder", False), ("Stream quality", "Going Live/Picture and Encoder", False),
    ("Video encoder (stream)", "Going Live/Picture and Encoder", False),
    ("Stream delay", "Going Live/Start and Stop", False), ("Rate control", "Going Live/Picture and Encoder", True),
    ("Keyframe interval", "Going Live/Picture and Encoder", True), ("Preset", "Going Live/Picture and Encoder", True),
    ("B-frames", "Going Live/Picture and Encoder", True), ("Look-ahead", "Going Live/Picture and Encoder", True),
    ("Audio bitrate (stream)", "Going Live/Picture and Encoder", True),
    ("Recordings folder", "Recording/What to Record", False), ("File type", "Recording/What to Record", False),
    ("Split files", "Recording/What to Record", False),
    ("Repot as MP4", "Recording/What to Record", False),
    ("Space", "Recording/What to Record", False), ("Keep screenshots", "Recording/What to Record", False),
    ("File names", "Recording/What to Record", True), ("Sound only", "Recording/What to Record", False),
    ("Sprig record", "Recording/What to Record", False),
    ("Recording size", "Recording/Picture and Encoder", False), ("Recording bitrate", "Recording/Picture and Encoder", False),
    ("Same as stream", "Recording/Picture and Encoder", False), ("Record with the stream's settings", "Recording/Picture and Encoder", False),
    ("While you're live", "Recording/Picture and Encoder", False), ("Encoding", "Recording/Picture and Encoder", False),
    ("Picture and encoder", "Recording/Picture and Encoder", False), ("What to record", "Recording/What to Record", False), ("Recording encoder", "Recording/Picture and Encoder", False),
    ("Recording quality", "Recording/Picture and Encoder", False), ("Audio bitrate (recordings)", "Recording/Picture and Encoder", True),
    # (Dew's settings review 12-23) rows search didn't find
    ("Canvases to record", "Recording/What to Record", False), ("Record horizontal", "Recording/What to Record", False),
    ("Record vertical", "Recording/What to Record", False), ("Video encoder (recording)", "Recording/Picture and Encoder", False),
    ("Sound tracks (recording)", "Recording/What to Record", False), ("Each mic as its own WAV", "Recording/What to Record", False),
    ("Clip shapes", "Recording/Clips", False), ("Sound tracks (clips)", "Recording/Clips", False),
    ("Check automatically for updates", "App/Updates", False),
    ("Clips", "Recording/Clips", False), ("Clip length", "Recording/Clips", False),
    ("Replay buffer", "Recording/Clips", False), ("Clips folder", "Recording/Clips", False),
    ("Sound devices", "Sound", False), ("Mic", "Sound", False), ("Desktop sound", "Sound", False),
    ("Tracks", "Sound", False), ("Advanced audio", "Sound/Sounds", False), ("Ducking", "Sound", False),
    ("App Split", "Sound", False), ("Loudness", "Sound", False),
    ("Volume", "Sound/Sounds", False), ("Balance", "Sound/Sounds", False),
    ("Push to talk", "Sound", False), ("Push to mute", "Sound", False),
    ("Listen through", "Sound", False), ("Monitoring device", "Sound", False),
    ("Windows ducking", "Sound/Devices", False),
    ("Canvas size", "Canvas/Canvases", False), ("Canvas frame rate", "Canvas/Canvases", False),
    ("Vertical canvas", "Canvas/Canvases", False), ("Sent out at", "Canvas/Canvases", True),
    ("Output size", "Canvas/Canvases", True),
    ("Scaling", "Canvas/Canvases", True), ("Downscale filter", "Canvas/Canvases", True),
    ("Virtual camera", "Canvas/Virtual Camera", False),
    ("Accounts", "Going Live/Destinations", False), ("Sign in", "Going Live/Destinations", False), ("Sign out", "Going Live/Destinations", False),
    ("Twitch account", "Going Live/Destinations", False), ("YouTube account", "Going Live/Destinations", False),
    ("Kick account", "Going Live/Destinations", False),
    ("Hotkeys", "Hotkeys", False), ("Keyboard shortcuts", "Hotkeys", False),
    ("Apps", "Connections/Apps", False), ("Stream Deck", "Connections/Apps", False),
    ("StreamBridge", "Connections/Apps", False), ("Streamer.bot", "Connections/Apps", False),
    ("Control API", "Connections/Remote Control", False), ("Password (API)", "Connections/Remote Control", False),
    ("Pair a device", "Connections/Remote Control", False),
    ("OBS-style connection", "Connections/Remote Control", False), ("Port", "Connections/Remote Control", False),
    ("Phones on my network", "Connections/Remote Control", True), ("Web links", "Connections/Remote Control", True),
    ("Twitch extension", "Connections/Apps", False),
    ("Updates", "App/Updates", False), ("Check for updates", "App/Updates", False),
    ("What's new", "App/Updates", False), ("About SprigCast", "App/Updates", False),
]
# What a search calls a setting -> its line on the page, "card/line" when two cards have it, "card/" for the card
FOUND_AS: dict[str, str] = {
    "Text size": "Text", "Look preview": "Preview", "Birthday": "Your birthday", "System tray": "Show in the tray",
    "Close to the tray": "Keep running in the tray", "Features": "When your computer starts",
    "Record when I go live": "Also start/Recording", "Instant replay": "Clips/Keep clips ready",
    "Snap distance": "Distance", "Screen capture": "Screen Capture/", "Privacy": "Your Data/",
    "Keep logs": "Keep for", "Backup": "Settings File/", "Save settings to a file": "Save to a file",
    "Load settings from a file": "Load from a file", "Export settings": "Save to a file",
    "Import settings": "Load from a file", "Import from OBS": "From Another App/", "Import from Streamlabs": "From Another App/",
    "Import from Meld": "From Another App/", "Clear my data": "Your Data/", "Optimize for this PC": "This Computer/",
    "This PC": "This Computer/", "Hidden sources": "Hidden sprigs", "Preview while live": "While You're Live/Preview",
    # A destination's own settings are behind its line
    **dict.fromkeys(("Places to stream", "Stream key", "Server", "Resolution", "Frame rate (stream)", "Bitrate (stream)",
                     "Auto-pilot bitrate", "Bandwidth test (Test only)", "Ignore service recommendations", "Accounts",
                     "Twitch Enhanced Broadcasting", "Sign in", "Sign out", "Twitch account", "YouTube account",
                     "Kick account"), "Destinations/"),
    "Stream encoder": "Picture/Encoder", "Stream quality": "Picture/", "Video encoder (stream)": "Picture/Encoder",
    "Stream delay": "Delay the stream", "Rate control": "Expert Picture/Rate control",
    "Keyframe interval": "Expert Picture/Keyframes", "Preset": "Expert Picture/CPU preset",
    "B-frames": "Expert Picture/B-frames", "Look-ahead": "Expert Picture/Look-ahead",
    "Audio bitrate (stream)": "Expert Sound/Bitrate", "Recordings folder": "Saved To/", "Space": "Saved To/",
    "File names": "Recording names", "Sprig record": "Sprigs on their own", "Recording size": "Picture/Size",
    "Recording bitrate": "Picture/Bitrate", "Same as stream": "Same as the stream",
    "Record with the stream's settings": "Same as the stream", "While you're live": "Same as the stream",
    "Encoding": "Picture/Encoder", "Picture and encoder": "Picture/", "What to record": "What Gets Recorded/",
    "Recording encoder": "Picture/Encoder", "Recording quality": "Picture/", "Video encoder (recording)": "Picture/Encoder",
    "Audio bitrate (recordings)": "Expert Picture/Sound bitrate", "Canvases to record": "Canvases",
    "Record horizontal": "Canvases", "Record vertical": "Canvases", "Sound tracks (recording)": "Sound tracks",
    "Clip shapes": "Clips/Shapes", "Sound tracks (clips)": "Clips/Sound", "Clip length": "Clips/Length", "Clips": "Clips/",
    "Replay buffer": "Clips/Keep clips ready", "Check automatically for updates": "Check automatically",
    "Check for updates": "Updates/", "Updates": "Updates/",
    "Sound devices": "Devices/", "Mic": "Devices/Mic", "Desktop sound": "Devices/Desktop sound",
    "Push to talk": "Talk Key/", "Push to mute": "Talk Key/", "Monitoring device": "Listen through",
    "Tracks": "Tracks/", "Ducking": "Ducking/", "App Split": "App Split/", "Loudness": "Loudness/",
    "Canvas size": "Horizontal/Size", "Canvas frame rate": "Horizontal/Frame rate", "Vertical canvas": "Vertical/",
    "Output size": "Sent out at", "Scaling": "Expert Scaling/", "Downscale filter": "Expert Scaling/Filter",
    "Virtual camera": "SprigCast Camera/", "Hotkeys": "Going Live/", "Keyboard shortcuts": "Going Live/",
    "Apps": "Apps on This Computer/", "Control API": "Remote Control/", "Password (API)": "Remote Control/Password",
    "Pair a device": "Paired Devices/", "Twitch extension": "Twitch Extension/",
}
# Each system shows only what works there (user 2026-11-29): a setting that isn't here isn't found either.
ONLY_WITH = {"Priority": "process_priority", "Twitch Enhanced Broadcasting": "enhanced_broadcasting",
             "Virtual camera": "virtual_camera", "Windows ducking": "windows", "Hide SprigCast from capture": "windows",
             "Start with Windows": "windows", "Graphics card": "graphics_card"}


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
#settingsWindow {{ background: {t.PANE_LINE}; border: none; }}
#settingsBar {{ background: {t.PANE_FILL}; border: none; }}
#settingsPage {{ background: {t.BG}; border: none; }}
#settingsSide {{ background: {t.PANE_FILL}; border: none; border-radius: 0px; }}
#settingsNav {{ background: transparent; border: none; padding: 0px; outline: none; font-weight: 700; }}
#settingsNav::item {{ color: {t.TEXT_BRIGHT}; padding: 9px 10px; margin: 3px 0px; border-radius: 12px;
    border: 1px solid transparent; }}
#settingsNav::item:hover {{ background: {t.RAISED}; }}
#settingsNav::item:selected {{ background: {t.RAISED}; color: {t.TEXT_BRIGHT}; border: 1px solid {t.shade(t.RAISED, 0.18 if t.mode_in_use != "light" else -0.14)};
    font-weight: 800; }}
#settingsSearch {{ padding-left: 8px; }}
#expertLabel {{ color: {t.TEXT}; }}
#settingsWindow QGroupBox {{ background: transparent; border: none; border-top: 1px solid {t.PANE_LINE};
    border-radius: 0px; margin-top: 27px; padding: 0px 0px 2px 0px; font-size: {SECTION_TITLE_PX}px;
    font-weight: 800; }}
#settingsWindow QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 0px;
    top: 4px; padding: 0px; color: {t.TEXT_BRIGHT}; font-size: {SECTION_TITLE_PX}px; font-weight: 800;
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
#settingsWindow QLabel#placeCell {{ padding: 7px 0px; }}
#settingsWindow QTabBar {{ background: {t.PANE_FILL}; border: 1px solid {t.PANE_LINE}; border-radius: 18px; }}
#settingsWindow QTabBar::tab {{ background: transparent; color: {tab_ink}; font-weight: {tab_weight}; border: none; border-radius: 15px;
    padding: 7px 16px; margin: 3px 2px 3px 3px; min-height: 18px; }}
#settingsWindow QTabBar::tab:hover {{ background: {t.PANEL}; color: {t.TEXT}; }}
#settingsWindow QTabBar::tab:selected {{ background: {t.pick_fill()}; color: {t.PICK_TEXT}; font-weight: 800;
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
FOOT_STYLE = ("QPushButton { font-size: 15px; font-weight: 900; min-height: 24px; border-radius: 18px;"
              " padding: 5px 20px; }")  # Close, Apply and Save: one size, bold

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
    # (a camera set to stay ready never pauses: the tooltip) (Oak, 01-02) one needed again soon waits longer the next
    # time, 60, 120, 240 s, at most 5 min, so it isn't opened and closed over and over
    "not_cameras": "Pause (cameras after 30 s to 5 min)",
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
    """At startup, move canvas changes from Settings › Canvas into the collection. True if any applied."""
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
    "Other" beside it)."""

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
            room_for_bold(button)

    def set_value(self, value) -> None:
        super().set_value(value)
        if hasattr(self, "_made"):
            self._label()


TAB_GAP = 6  # under a page's short tabs
SECTION_GAP = 14  # between a page's section cards
FLAT_SECTION_GAP = 16  # (0.8 flat) under a section's last line, before the next title
SHORT_STYLE = ("#settingsWindow QGroupBox { margin-top: 23px; padding: 0px; }"  # (0.8 flat) fits 1024×768
               "#settingsWindow QGroupBox::title { top: 1px; left: 0px; }"
               "#settingsWindow QTabWidget::pane { top: 2px; }"
               "#settingsWindow QLabel#placeCell { padding: 5px 0px; }")


def fill_down(card: QGroupBox) -> None:
    """The card reaches the bottom of its page, level with the rail; what's in it stays together at the top."""
    inside = QWidget()
    inside.setObjectName("cardInside")
    inside.setStyleSheet("#cardInside { background: transparent; }")
    inside.setLayout(card.layout())  # (Qt moves the layout and its widgets over)
    box = QVBoxLayout(card)
    box.setContentsMargins(0, 0, 0, 0)
    box.addWidget(inside)
    box.addStretch(1)
    card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)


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


# (user 12-27 picked Petal's "Soft Panels", pc-08/settings3) every section its own panel: 12 px corners, a 1 px
# edge, the pane's shade on the page's darker well, a 40 px tinted title bar inside with one line under it; no lines
# between rows, which are split by space (48 px at least); 16 px sides, 8 px over the first row, 12 px under the last
PANEL_BAR, PANEL_SIDE, PANEL_TOP, PANEL_FOOT, PANEL_RADIUS, PANEL_GAP, PANEL_ROW = 40, 16, 8, 12, 12, 16, 48


def soft_style() -> str:
    """Settings' own rules for Soft Panels (the rail windows that share window_style keep their flat look)."""
    t = theme
    return f"""
#settingsWindow QGroupBox[softPanel="true"] {{ background: transparent; border: none; margin-top: 0px;
    padding: 0px; }}
#settingsWindow QGroupBox[softPanel="true"]::title {{ subcontrol-origin: border; subcontrol-position: top left;
    left: {PANEL_SIDE}px; top: 11px; padding: 0px; }}
#settingsWindow QGroupBox[softPanel="true"] QGroupBox {{ border-top: none; }}
#settingsWindow QGroupBox[softPanel="true"] QFrame#setRow {{ border: none; min-height: {PANEL_ROW - 2}px; }}
#settingsWindow QGroupBox[softPanel="true"] QLabel[wordWrap="true"] {{ color: {t.LABEL}; }}
#settingsWindow QGroupBox[softPanel="true"] QLabel#setRowName {{ color: {t.TEXT_BRIGHT}; }}
"""


class _PanelPainter(QObject):
    """Paints a Settings section as a Soft Panel under its own title and rows."""

    def eventFilter(self, card, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Paint:
            from PySide6.QtCore import QRectF
            from PySide6.QtGui import QPainter, QPainterPath, QPen

            p = QPainter(card)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(card.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            path = QPainterPath()
            path.addRoundedRect(rect, PANEL_RADIUS, PANEL_RADIUS)
            p.fillPath(path, QColor(theme.PANE_FILL))
            if (card.title() if isinstance(card, QGroupBox) else card.property("panelBar")):
                p.save()
                p.setClipPath(path)
                p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), PANEL_BAR), QColor(theme.PANE_TITLE))
                p.restore()
                p.fillRect(QRectF(rect.left(), PANEL_BAR, rect.width(), 1), QColor(theme.PANE_LINE))
            p.setPen(QPen(QColor(theme.PANE_LINE), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.end()
        return False


_panel_painter = None


def soft_panel(card: QWidget) -> None:
    """A section made a Soft Panel: its rows inside the panel's sides, under its bar."""
    global _panel_painter
    hotkeys = card.objectName() == "hotkeyCard"  # (Hotkeys: a card with its title as its first line)
    if not (isinstance(card, QGroupBox) or hotkeys) or card.property("softPanel"):
        return
    if _panel_painter is None:
        _panel_painter = _PanelPainter()
    card.setProperty("softPanel", True)
    lay = card.layout()
    if hotkeys:
        card.setProperty("panelBar", True)
        card.setStyleSheet(card.styleSheet() + "QWidget#hotkeyRow { border: none; }"
                           f"QLabel#hotkeyTitle {{ border: none; padding: 0px; min-height: {PANEL_BAR}px;"
                           f" max-height: {PANEL_BAR}px; }}")
        if lay is not None:
            lay.setContentsMargins(PANEL_SIDE, 0, PANEL_SIDE, PANEL_FOOT)
            if lay.count() > 1 and lay.itemAt(1).spacerItem() is None:
                lay.insertSpacing(1, PANEL_TOP)
    elif lay is not None:
        lay.setContentsMargins(PANEL_SIDE, (PANEL_BAR if card.title() else 0) + PANEL_TOP, PANEL_SIDE, PANEL_FOOT)
    for inner in card.findChildren(QGroupBox):  # a section inside it: a heading over its rows, on the panel's edge
        if inner.layout() is not None:
            m = inner.layout().contentsMargins()
            inner.layout().setContentsMargins(0, m.top(), 0, m.bottom())
    from sprigcast.app.settings_parts import hints_into_rows

    hints_into_rows(card)
    for tiles in card.findChildren(QWidget, "tileRow"):  # (Petal) presets 12 px under the bar, 10 px over the next row
        tiles.layout().setContentsMargins(0, 4, 0, 10)
    card.installEventFilter(_panel_painter)
    for widget in [card, *card.findChildren(QFrame, "setRow")]:  # (styled before it was a panel: again, once)
        widget.style().unpolish(widget)
        widget.style().polish(widget)


def _one_left_edge(card: QWidget) -> None:
    """(0.8 flat, Petal 408) a section has no card edge any more, so what's in it (hints, fields, a section inside it)
    starts where its rows' names do: the old card insets come off its layouts' sides."""
    for box in [card, *card.findChildren(QGroupBox)]:
        lay = box.layout()
        if lay is None or box.property("flatRows"):  # (Sound window, set 16) its rows keep their table edge
            continue
        m = lay.contentsMargins()
        if m.left() > 2 or m.right() > 2:
            lay.setContentsMargins(2, m.top(), 2, m.bottom())


def _put_away(widget: QWidget) -> bool:
    """Hidden on purpose (Privacy where it isn't offered), not merely not shown yet."""
    return widget.isHidden() and widget.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)


class CardColumns(QWidget):
    """A page's cards in two columns, most important first (user 2026-12-02: two columns and a scroll, evenly
    spaced). Each column stacks its own cards at their own height (0.8); a narrow window has one column."""

    MIN_COLUMN = 340
    MOST = 2
    fill = False  # the last row takes the room left under the cards

    def _soft(self) -> bool:
        """In the Settings window (Soft Panels), not a rail window that shares its parts."""
        window = self.window()
        return window is not self and bool(window.property("softPanels"))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._soft():
            for card in self.cards:
                soft_panel(card)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.cards: list[QWidget] = []
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(PANEL_GAP)  # (Soft Panels: 16 px apart; the flat look had 16 too)
        self.grid.setVerticalSpacing(FLAT_SECTION_GAP)  # (0.8 flat) a section's title line already sets it apart
        self.count = self.MOST
        for column in range(self.MOST):
            self.grid.setColumnStretch(column, 1)

    def add(self, card: QWidget, _column: int = 0, wide: bool = False, at: int | None = None) -> None:
        """wide: the card takes a whole row (a preview, a list). at: its place among the cards (one made a tick
        later, Audio → Devices' Hearing It Yourself, still lands beside Devices); None: after the others."""
        for box in card.findChildren(QComboBox):  # a long choice never widens its column past the other
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            longest = max((len(box.itemText(i)) for i in range(box.count())), default=8)
            in_row = row_of(box) is not box  # beside its name: there's room for its choices' own words
            box.setMinimumContentsLength(max(8, min(longest * 3 // 4, 22)) if in_row else 8)
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Maximum)  # (0.8) as tall as its rows
        _one_left_edge(card)
        if self._soft():
            soft_panel(card)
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
            item = self.grid.takeAt(0)
            inner = item.layout()
            if inner is not None:  # a column of last time: its cards come out, it goes
                while inner.count():
                    inner.takeAt(0)
                inner.deleteLater()
        # Settings 0.8 (Petal's plan, user OK 2026-12-23 "why so much empty space"): each column stacks its own
        # cards, each card as tall as its rows; no card is stretched to its neighbour's height any more. Cards
        # between two wide ones go, in order, to the column that's shortest so far.
        row = 0
        run: list[QWidget] = []

        def put_run() -> None:
            nonlocal row
            if not run:
                return
            if len(run) == 1 and count > 1:  # one card alone between wide ones: it spans, no empty half beside it
                self.grid.addWidget(run[0], row, 0, 1, count)
                row += 1
                run.clear()
                return
            columns = [QVBoxLayout() for _ in range(count)]
            tall = [0] * count
            gap = self.grid.verticalSpacing()
            for card in run:
                pin = card.property("pinColumn")  # (0.8 flat) a page that says which column a section is in
                at = min(int(pin), count - 1) if pin is not None else tall.index(min(tall))
                columns[at].addWidget(card)
                tall[at] += card.sizeHint().height() + gap
            for at, column in enumerate(columns):
                column.setContentsMargins(0, 0, 0, 0)
                column.setSpacing(gap)
                column.addStretch(1)
                self.grid.addLayout(column, row, at)
            row += 1
            run.clear()

        for card in (c for c in self.cards if not _put_away(c)):
            if card.property("wideCard"):
                put_run()
                self.grid.addWidget(card, row, 0, 1, count)
                row += 1
                continue
            run.append(card)
        put_run()
        for at, card in enumerate(c for c in self.cards if _put_away(c)):  # kept in the page, out of sight
            self.grid.addWidget(card, row + at, 0, 1, count if card.property("wideCard") else 1)
        for column in range(self.MOST):
            self.grid.setColumnStretch(column, 1 if column < count else 0)
        if self.fill:  # the last row of cards ends where the page does
            for at in range(self.grid.rowCount()):
                self.grid.setRowStretch(at, int(at == row - 1))
        else:
            self.grid.setRowStretch(self.grid.rowCount(), 1)


class _FitCombo(QComboBox):
    """A combo exactly as wide as its longest choice, plus room for the arrow (Settings → Language)."""

    def _fit(self) -> QSize:
        self.ensurePolished()
        metrics = self.fontMetrics()
        widest = max((metrics.horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0)
        hint = super().sizeHint()
        # (Dew, PC build 14: "Españo") what the style itself adds round the words (its padding and arrow at the
        # screen's scale), and a few pixels for how Windows draws the letters
        from PySide6.QtWidgets import QStyle, QStyleOptionComboBox

        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        styled = self.style().sizeFromContents(QStyle.ContentsType.CT_ComboBox, option,
                                               QSize(widest, metrics.height()), self)
        return QSize(max(widest + 56, styled.width()) + 6, hint.height())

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


THEME_TILES_ACROSS = 3  # theme tiles a row in the Theme card
SECTION_TITLE_PX = 15  # (0.8 flat) a section's title over its rows: bold, no card
SIDE_WIDTH = 236  # the side panel (V1 mockup 26)
SIDE_COMPACT = 76  # folded to its icon tiles on a narrow window
NAV_ICON = 28
RAIL_ROW = 54  # a page's row in the rail, on a window tall enough for all of them
NAV_ICONS = {"My Setup": "sprig", "Going Live": "live", "Recording": "record", "Canvas": "monitor", "Sound": "mixer",
             "Look": "palette", "Building": "edit", "Performance": "stopwatch", "Hotkeys": "keyboard",
             "Connections": "plug", "App": "home", "Account": "person"}
FILL_AFTER_MS = 30  # the window shows first, then its page is made (fill_after_show)
STAND_IN = "settingsStandIn"
PAGE_LATE_MS = 400  # a picked page still not in its place this long after: put it in now (_make_sure_shown)
SLICE_GAP_MS = 20  # between the parts of a page made a tick apart (SettingsWindow._slice)


def _say_nameless(name: str, page) -> None:
    """(Dew, trial 3) a button a screen reader would read as only "button": no words, no name, no tooltip."""
    from PySide6.QtWidgets import QAbstractButton

    nameless = [b for b in page.findChildren(QAbstractButton)
                if not b.text().strip() and not b.accessibleName() and not b.toolTip()]
    if nameless:
        log.info("screen reader: %d button(s) on Settings' %s page have no name (first: a %s in a %s)", len(nameless),
                 name, type(nameless[0]).__name__, type(nameless[0].parent()).__name__)


class SettingsWindow(SimplePages, QDialog):
    LEAST = (960, 560)  # (user 12-27 size limits) Going Live › Quality's preset tiles keep their words whole
    applied = Signal()
    stream_setup_requested = Signal()  # Destinations → Stream Setup (opened once Settings has saved and closed)
    optimize_requested = Signal()  # This PC → Optimize again (the main window opens it once Settings closes)
    restart_requested = Signal()  # the restart bar's Restart now
    back_to_stable_requested = Signal()  # a test build's Go Back to Stable: the window's updater offers the newest stable
    go_back_requested = Signal()  # (S3) Go Back to the version kept by the last update: the window closes SprigCast

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        from sprigcast.app.card import takes_enter

        searched, self._searched = getattr(self, "_searched", False), False
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (takes_enter(self.focusWidget()) or searched):
            # (Dew, PC build 14) Enter in the search goes to what it found and stays there: the search had moved
            # the keyboard to that setting by the time the key reached the window, which pressed Save and closed
            event.accept()  # (user 2026-12-17) Enter stays in a box that takes it, the window stays open
            focus = self.focusWidget()
            log.info("settings: Enter stayed in %s (Save not pressed)",
                     (focus.accessibleName() or focus.placeholderText()) if isinstance(focus, QLineEdit) else "the search")
            return
        super().keyPressEvent(event)

    def __init__(
        self,
        collection: SceneCollection,
        *,
        default_recordings_folder: str,
        encoder: str,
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
        self.setProperty("softPanels", True)  # (user 12-27 picked Petal's Soft Panels) its sections are panels
        self.setStyleSheet(window_style() + parts_style() + soft_style())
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
            "My Setup": lambda: self._setup_page(control),
            "Going Live": self._stream_page,
            "Recording": self._recording_page,
            "Canvas": self._video_page,
            "Sound": self._sound_page,
            "Look": self._look_page,
            "Building": self._building_page,
            "Performance": self._performance_page,
            "Hotkeys": self._hotkeys_page,
            "Connections": lambda: self._connections_page(control),
            "App": self._app_page,
            "Account": self._account_page,
        }
        self._built: set[str] = set()
        self._tabs_of: dict[str, QTabWidget] = {}  # page -> its short tabs
        self._late: dict[str, dict[int, Any]] = {}  # page -> the tabs not opened yet: their makers
        self._saves: dict[tuple[str, str], Any] = {}  # (page, tab) made so far -> how it saves itself
        self.experts = Experts(self._expert)
        self._slices: list = []  # parts of pages still to make, one per tick (_slice)
        self._subs: dict[str, str] = {}  # page -> its own tab to open on once it's made
        self.on_sound = None  # the main window's Sound window, over Settings: on_sound(settings, page)
        self.on_clear_data = None  # the main window's clear_all_data(parent)
        self.on_export_settings = self.on_import_settings = None  # the main window's: settings to and from a file
        self.on_tikfinity = None  # the main window's TikFinity window
        self.on_import = None  # the main window's: closes Settings, then offers what can be imported
        from sprigcast.app import icons
        from sprigcast.app.menu_look import LIST_ICON, line_icon

        from sprigcast.app import account_link as account

        for name in TABS:
            tile = line_icon(NAV_ICONS[name], LIST_ICON)  # (user 12-26) plain line icons, as the menus
            row = QListWidgetItem(tile, tr(name), self.tabs)
            row.setHidden(name == "Account" and not account.available())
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
        a11y.name_field(self.search)  # (Dew, trial 3) its search and clear buttons named for screen readers
        completer = QCompleter(self.search)
        # (Dew, overnight 01-02: only Enter answered) the list's model kept by the completer: made without a parent, Python
        # let it go at once and the list dropped down empty while typing
        completer.setModel(QStringListModel([tr(label) for label, _where, _x in searchable()], completer))
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.activated.connect(self.find)
        self.search.setCompleter(completer)
        self.search.returnPressed.connect(self._enter_search)
        self.search.textEdited.connect(self._say_none)  # (Dew, 0.7 test build 4) no list at all looked broken

        # Only this page is made, the others when their tab is picked (making them all up front held SprigCast up
        # for seconds while live). fill_after_show: not even this one before the window is up. The window shows at
        # once and its page fills in a moment later; made first, a click on a destination took 352 ms to show
        # anything on the PC (2026-11-18), the canvas preview standing still meanwhile.
        self._fill_tab: str | None = tab if fill_after_show else None
        self._after_fill: list = []
        if self._fill_tab is None:
            self.open_tab(tab)
        else:
            row = TABS.index(where_is(tab)[0])
            self.tabs.blockSignals(True)
            self.tabs.setCurrentRow(row)
            self.tabs.blockSignals(False)
            self.stack.setCurrentIndex(row)

        # The title and the search across the top, the rail of pages (Expert at its foot) beside the page, and the
        # restart note with Close / Apply / Save along the bottom (0.7, mockup set-*.png).
        side_panel = QWidget()
        side_panel.setObjectName("settingsSide")
        side_panel.setFixedWidth(SIDE_WIDTH)
        side_panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side = QVBoxLayout(side_panel)
        side.setContentsMargins(12, 12, 12, 14)
        side.setSpacing(10)
        side.addWidget(self.tabs, 1)
        self.expert = Switch()
        self.expert.setToolTip(tr("Encoder internals, output scaling, ports and other rows most people never need"))
        self.expert.setAccessibleName(tr("Expert settings"))
        self.expert.setCursor(Qt.CursorShape.PointingHandCursor)
        self.expert.setChecked(self._expert)
        self.expert.toggled.connect(self.set_expert)
        expert_label = QLabel(tt("Expert"))
        expert_label.setObjectName("expertLabel")
        expert_label.setToolTip(self.expert.toolTip())
        expert_label.setCursor(Qt.CursorShape.PointingHandCursor)
        expert_label.mousePressEvent = lambda _event: self.expert.toggle()
        expert_row = QHBoxLayout()
        expert_row.setContentsMargins(6, 0, 6, 0)
        expert_row.setSpacing(10)
        expert_row.addWidget(expert_label)
        expert_row.addStretch(1)
        expert_row.addWidget(self.expert)
        self._expert_label, self._expert_row = expert_label, expert_row
        side.addLayout(expert_row)

        self.page_title = heading(tr("Settings"), 20)
        self.page_title.setMinimumWidth(0)
        top = QHBoxLayout()
        top.setSpacing(16)
        top.addWidget(self.page_title)
        top.addStretch(1)
        # (Dew, overnight 01-02: "zzqq" said nothing) the tip under the box went with the next key: a quiet line
        # beside it says so instead, until the words change
        self.search_none = QLabel(tr("Nothing found. Try another word."))
        self.search_none.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        self.search_none.hide()
        top.addWidget(self.search_none)
        self.search.setFixedWidth(280)
        top.addWidget(self.search)
        self.restart_note = QLabel("")
        self.restart_note.setStyleSheet(f"color: {theme.LABEL}")
        # Wraps (and gives up its width first) so a long note never pushes Close / Apply / Save off a small
        # screen (1024x768, Dew's V1 check row 4).
        self.restart_note.setWordWrap(True)
        self.restart_note.setMinimumWidth(0)
        self.restart_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        foot = QHBoxLayout()
        foot.setSpacing(10)
        foot.addWidget(self.restart_note, 1)
        self.restart_button = QPushButton(tt("Restart now"))
        self.restart_button.setStyleSheet(theme.SMALL_PILL_STYLE)
        self.restart_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restart_button.setAutoDefault(False)
        self.restart_button.clicked.connect(self._restart)
        foot.addWidget(self.restart_button)
        foot.addStretch(1)
        self.cancel_button = QPushButton(tt("Close"))
        self.apply_button = QPushButton(tt("Apply"))
        self.save_button = QPushButton(tt("Save"))
        for button, style, slot in ((self.cancel_button, theme.REMOVE_PILL + theme.CANCEL_COLORS, self.reject),  # slate (user 2026-12-03)
                                    (self.apply_button, APPLY_STYLE, self.apply),
                                    (self.save_button, SAVE_STYLE, self._ok)):
            button.setStyleSheet(style + FOOT_STYLE)
            button.setMinimumWidth(104)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            button.clicked.connect(slot)
            foot.addWidget(button)
        self.save_button.setDefault(True)
        self.save_button.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        short = getattr(self, "_short", False)
        # (0.8 flat, user 12-23 "Flat style everywhere"): a header bar and a footer bar, the page rail as a flat pane,
        # the page on the well shade; one hairline between each (the window's own colour behind them)
        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(1)
        middle.addWidget(side_panel)
        page = QWidget()
        page.setObjectName("settingsPage")
        page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        page_box = QVBoxLayout(page)
        page_box.setContentsMargins(*((16, 8, 12, 4) if short else (24, 14, 16, 6)))
        page_box.addWidget(self.stack)
        middle.addWidget(page, 1)
        self._page_box = page_box
        head_bar, foot_bar = QWidget(), QWidget()
        for bar, box in ((head_bar, top), (foot_bar, foot)):
            bar.setObjectName("settingsBar")
            bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            bar.setLayout(box)
        top.setContentsMargins(*((16, 8, 16, 8) if short else (24, 12, 20, 12)))
        foot.setContentsMargins(*((16, 8, 16, 8) if short else (24, 10, 20, 10)))
        self._head_bar, self._foot_bar = head_bar, foot_bar
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(1)
        root.addWidget(head_bar)
        root.addLayout(middle, 1)
        root.addWidget(foot_bar)
        self._side_panel, self._side_layout = side_panel, side
        self._compact: bool | None = None
        self._show_restart_note()

    # A narrow window (snapped to half a screen, a small laptop) folds the side panel to its icon tiles, so the page
    # keeps its own look instead of squeezing, bleeding or cutting off (user 2026-12-03).
    COMPACT_BELOW = 1180

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt
        super().resizeEvent(event)
        self._set_compact(event.size().width() < self.COMPACT_BELOW)
        QTimer.singleShot(0, self, self._fit_rail)

    def _fit_rail(self) -> None:
        """Every page's row shows whole however short the window is: the rows close up, none scrolls out of sight."""
        height = min(RAIL_ROW, (self.tabs.viewport().height() - 2) // max(1, self.tabs.count()))
        if height == self.__dict__.get("_rail_row") or height < 20:
            return
        self._rail_row = height
        icon = min(NAV_ICON, height - 8)
        self.tabs.setIconSize(QSize(icon, icon))
        self.tabs.setStyleSheet("" if height == RAIL_ROW else "#settingsNav::item { padding: 2px 10px; margin: 1px 0px; }")
        for row in range(self.tabs.count()):
            self.tabs.item(row).setSizeHint(QSize(0, height))

    def _set_compact(self, compact: bool) -> None:
        if compact == self._compact or not hasattr(self, "_side_panel"):
            return
        self._compact = compact
        self._side_panel.setFixedWidth(SIDE_COMPACT if compact else SIDE_WIDTH)
        self._side_layout.setContentsMargins(*((10, 12, 10, 14) if compact else (12, 12, 12, 14)))
        # (Petal, build 16) folded, the switch keeps a short label: its word sits above it, small, not gone
        from PySide6.QtWidgets import QBoxLayout

        row = self._expert_row
        row.setDirection(QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight)
        row.setSpacing(2 if compact else 10)
        stretch = row.itemAt(1)
        if stretch is not None and stretch.spacerItem() is not None:
            grow = QSizePolicy.Policy.Minimum if compact else QSizePolicy.Policy.Expanding
            stretch.spacerItem().changeSize(0, 0, grow, QSizePolicy.Policy.Minimum)
            row.invalidate()
        align = Qt.AlignmentFlag.AlignHCenter if compact else Qt.AlignmentFlag(0)
        row.setAlignment(self._expert_label, align)
        row.setAlignment(self.expert, align)
        self._expert_label.setStyleSheet("font-size: 11px;" if compact else "")
        self._expert_label.setVisible(True)
        more = self._expert_label.toolTip()
        self.expert.setToolTip(more)
        self._say_page()
        for row, name in enumerate(TABS):
            item = self.tabs.item(row)
            if item is not None:
                item.setText("" if compact else tr(name))
                item.setToolTip(tr(name) if compact else "")

    def _say_page(self) -> None:
        """"Settings"; with the rail folded to its icons, the open page's name after it."""
        if "page_title" in self.__dict__:
            name = tr(self.current_tab()) if self.__dict__.get("_compact") else ""
            self.page_title.setText(f"{tr('Settings')} › {name}" if name else tr("Settings"))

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
            self.setStyleSheet(window_style() + parts_style() + SHORT_STYLE + soft_style())

    @staticmethod
    def _titled(name: str, page: QWidget) -> QWidget:
        """A page with a one-line note about what it holds (the title sits in the window's top row now). The page
        itself, not in a holder of its own: (Dew, build 17 last trial, Settings held 517 ms here) each move to a new
        parent sends every part of a page its new font and colours, and a holder made two moves of one."""
        page.setAccessibleDescription(tr(ABOUT.get(name, "")))
        return page

    # Opening a page ----------------------------------------------------------------

    def open_tab(self, tab: str) -> None:
        """Show a page, or one of its own tabs ("Audio/Sounds"). Older names are taken too."""
        page = sound_page(tab) if "/" in TAB_ALIASES.get(tab, tab) else ""
        if page:  # a page of Sound's own window (Tools → Sound); "Sound" itself is the page here
            self._open_sound(page)
            return
        tab, sub = where_is(tab)
        if sub:
            self._subs[tab] = sub
            if tab in self._built and not self._stand_in(TABS.index(tab)):  # (put in place later, it shows it then)
                self._show_sub(tab)
        row = TABS.index(tab)
        if self.tabs.currentRow() == row:
            self._show_row(row)  # already current: no change signalled
        else:
            self.tabs.setCurrentRow(row)

    def _open_sound(self, page: str) -> None:
        """Tools → Sound over Settings; My Setup then says what it set."""
        if self.on_sound is None:
            return
        setup = self.__dict__.get("setup_page")
        before = setup.saved_sound() if setup is not None else {}
        self.on_sound(self, page)
        if setup is not None:
            setup.sound_changed(before)
        if "sound_page" in self.__dict__:
            self.sound_page.load()
        if "recording_cards" in self.__dict__:
            self.recording_cards.tracks_again()

    @staticmethod
    def _hits(text: str) -> list[tuple[str, str, bool]]:
        words = text.lower().split()
        if not words:
            return []
        # In the language picked and in English (Dew's Ubuntu PC in French, build 30: "language" found nothing).
        def said(label: str) -> str:
            return f"{label}\n{tr(label)}".lower()

        hits = [(label, where, x) for label, where, x in searchable() if all(w in said(label) for w in words)]
        if not hits:
            hits = [(label, where, x) for label, where, x in searchable() if any(w in said(label) for w in words)]
        return hits

    def _say_none(self, text: str) -> None:
        """A search that finds nothing says so under the box, where its list would drop down."""
        none = len(text.strip()) >= 2 and not self._hits(text)
        if none and self.search_none.isHidden():
            log.info("settings: a search found nothing (%d letters)", len(text.strip()))
        self.search_none.setVisible(none)

    def _enter_search(self) -> None:
        self._searched = True  # the same key then reaches the window: keyPressEvent lets it go (only that one)
        QTimer.singleShot(0, self, lambda: setattr(self, "_searched", False))
        self.find(self.search.text())

    def find(self, text: str) -> None:
        """Search: go to the page (and tab) that holds what was typed."""
        hits = self._hits(text)
        if not hits:
            if text.strip():
                self._say_none(text)
            return
        label, where, expert = next((h for h in hits if text.lower() in (h[0].lower(), tr(h[0]).lower())), hits[0])
        if expert and not self.expert.isChecked():
            self.expert.setChecked(True)
        self.open_tab(where)
        self._find_turn = self.__dict__.get("_find_turn", 0) + 1
        self._reveal_soon(FOUND_AS.get(label, label), self._find_turn)

    def _reveal_soon(self, label: str, turn: int) -> None:
        """The found row, once its page is all made: its parts still waiting are made one a tick, not all at once
        (Dew, build 15: a search held the window 391 ms making the rest of Going Live in one go)."""
        if turn != self.__dict__.get("_find_turn") or getattr(self, "_closed", False):
            return  # (another search since)
        if self.__dict__.get("_slices"):
            from PySide6.QtCore import QTimer

            call = self._slices.pop(0)
            try:
                call()
            except Exception:  # noqa: BLE001
                log.exception("settings: part of a page failed to make")
            QTimer.singleShot(0, self, lambda: self._reveal_soon(label, turn))
            return
        self._reveal(label)

    def _reveal(self, label: str) -> QWidget | None:
        """Scroll the page to the row a search found and put the keyboard there. Dew's Ubuntu PC (build 30, row
        147): "language" opened Appearance, and Language sat out of sight at the bottom of Text and colors."""
        from PySide6.QtWidgets import QAbstractButton, QFormLayout, QGroupBox, QLabel

        if self.__dict__.get("_slices"):
            self._flush_slices()
        page = self.stack.currentWidget()
        if page is None:
            return None
        card, slash, name = label.partition("/")
        if slash:  # in that card; the card itself when the line isn't there now (it depends on the encoder)
            cards = page.findChildren(SetCard)
            within = next((c for c in cards if c.title().lower() in (card.lower(), tt(card).lower())), None)
            if within is None:
                return None
            if not name or not any(r.label.text().lower() in (name.lower(), tt(name).lower()) and not hidden(r)
                                   for r in within.rows):
                return self._show_whole(within)
            page, label = within, name
        wanted = {label.lower(), tr(label).lower(), tt(label).lower()}

        def text_of(w) -> str:
            text = w.title() if isinstance(w, (QGroupBox, SetCard)) else w.text() if isinstance(w, (QLabel, QAbstractButton)) else ""
            return text.replace("&", "").rstrip(":").strip().lower()

        # (a setting's own row before a card's title: "Language" is both)
        names = [w for w in page.findChildren(QWidget) if w.isVisibleTo(page) and text_of(w) in wanted]
        found = next((w for w in names if isinstance(w.parentWidget(), (SetRow, CardRow))), names[0] if names else None)
        if found is None:
            return None
        row = found.parentWidget()
        target = row.control if isinstance(row, (SetRow, CardRow)) and row.control is not None else found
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
        lit = found.parentWidget()
        while lit is not None and not isinstance(lit, SetCard):
            lit = lit.parentWidget()
        if lit is not None:
            lit.show_found()
        if target.focusPolicy() != Qt.FocusPolicy.NoFocus:
            target.setFocus(Qt.FocusReason.OtherFocusReason)
        return target

    @staticmethod
    def _show_whole(card: SetCard) -> QWidget:
        """A card a search found: in view, with the keyboard on the first thing in it."""
        holder = card.parentWidget()
        while holder is not None and not isinstance(holder, QScrollArea):
            holder = holder.parentWidget()
        if holder is not None:
            holder.ensureWidgetVisible(card, 0, 16)
        card.show_found()
        first = next((w for w in card.findChildren(QWidget) if w.isVisibleTo(card) and w.isEnabled()
                      and w.focusPolicy() & Qt.FocusPolicy.TabFocus), None)
        if first is not None:
            first.setFocus(Qt.FocusReason.OtherFocusReason)
        return card

    def _show_sub(self, tab: str) -> None:
        sub = self._subs.pop(tab, "")
        if not sub:
            return
        hotkeys = getattr(self, "hotkeys_page", None)
        if tab == "Hotkeys" and hotkeys is not None:  # (Dew, build 18, G4) "Hotkeys/<a bloom>": that bloom's row
            hotkeys.find(sub)
            return
        page = self.stack.widget(TABS.index(tab)).findChild(PageCards)
        if page is not None:  # (12-29) one page, no tabs: to the card that was its tab
            self._show_card(page, sub)
            return
        tabs = self._tabs_of.get(tab)
        if tabs is not None:
            for i in range(tabs.count()):
                if str(tabs.tabBar().tabData(i)).lower() == sub.lower():
                    tabs.setCurrentIndex(i)

    def _show_card(self, page: PageCards, sub: str) -> None:
        card = page.card(OLD_TABS.get(sub.lower(), sub))
        holder = page.parentWidget()
        while holder is not None and not isinstance(holder, QScrollArea):
            holder = holder.parentWidget()
        if card is not None and holder is not None:
            QTimer.singleShot(0, card, lambda: holder.ensureWidgetVisible(card, 0, 16))

    def _short_tabs(self, page: str, parts) -> QTabWidget:
        """A page's short tabs, [(name, maker)]: the one asked for (or the first) is made now, each other when it's
        first picked. Each scrolls on its own."""
        tabs = self._tabs_of[page] = short_tabs()
        late = self._late[page] = {}
        for i, (name, make) in enumerate(parts):
            stand_in = QWidget()  # the tab's own holder: its cards go in it once they're made
            box = QVBoxLayout(stand_in)
            box.setContentsMargins(0, TAB_GAP, 0, 0)
            tabs.addTab(stand_in, tt(name))
            tabs.tabBar().setTabData(i, name)
            late[i] = make
        if len(parts) == 1:  # (0.8) a page with one job (Building, Performance) shows no lone tab above it
            tabs.tabBar().hide()
        asked = self._subs.get(page, "").lower()
        first = next((i for i, (name, _m) in enumerate(parts) if name.lower() == asked), 0)
        tabs.setCurrentIndex(first)
        self._make_tab(page, first)
        tabs.currentChanged.connect(lambda i: self._make_tab(page, i))
        return tabs

    def _make_tab(self, page: str, index: int) -> None:
        make = self._late[page].pop(index, None)
        if make is None:
            return
        import time

        began = time.perf_counter()
        inner = _scrolled(make())
        self._tabs_of[page].widget(index).layout().addWidget(inner)
        line_up_labels(inner)
        if self.isVisible():
            QTimer.singleShot(0, self, self._fit_page_texts)
        took = 1000 * (time.perf_counter() - began)
        if took >= 100:
            log.info("settings: %s's tab %d took %.0f ms to make", page, index, took)

    def _make_tabs_for(self, name: str) -> bool:
        """The tabs not opened yet of the pages made so far, until one has `name`."""
        for page in list(self._late):
            for index in list(self._late[page]):
                self._make_tab(page, index)
                if name in self.__dict__:
                    return True
        return False

    # Making pages ------------------------------------------------------------------

    _PAGE_OF = {"stream_page": "Going Live", "stream_quality": "Going Live", "place_grid": "Going Live",
                "recording_cards": "Recording", "recording_page": "Recording",
                "camera_tab": "Canvas", "video_fields": "Canvas", "video_output": "Canvas",
                **dict.fromkeys(("tier", "priority", "priority_row", "optimize_button", "sleep_sources", "preview_live",
                                 "preview_live_on", "plugin_motion", "graphics_card", "hide_from_capture"),
                                "Performance"),
                "connections_page": "Connections",
                "hotkeys_page": "Hotkeys", "setup_page": "My Setup", "theme": "Look", "text_size": "Look",
                "spacing": "Look", "color_preset": "Look", "color_preview": "Look", "theme_tiles": "Look",
                "theme_mode": "Look", "language": "Look", "auto_updates": "App", "update_channel": "App",
                "check_updates_button": "App", "go_back_button": "App", "stable_button": "App",
                **dict.fromkeys(("confirm_go_live", "confirm_stream", "confirm_recording", "record_with_live",
                                 "keep_recording", "replay_on_live", "stream_delay", "delay_on"), "Going Live"),
                **dict.fromkeys(("snap_on", "snap_distance", "snap_to", "projector_on_top", "projector_hide_pointer",
                                 "projector_reopen", "show_overflow", "show_samples"), "Building"),
                **dict.fromkeys(("start_with_windows", "start_minimized", "tray_show", "tray_close", "tray_minimize",
                                 "keep_logs", "share_streams", "import_button", "clear_data_button",
                                 "export_button"), "App")}

    def __getattr__(self, name: str):
        """A page's widgets asked for before the page was made: make that page (not knowing which: up to the one)."""
        makers = self.__dict__.get("_makers")
        if makers is None or name.startswith("_"):
            raise AttributeError(name)
        if self.__dict__.get("_slices"):  # part of a page made a tick later: now, it's wanted
            self._flush_slices()
            if name in self.__dict__:
                return self.__dict__[name]
        page = self._PAGE_OF.get(name)
        if (page is None or page in self._built) and self._make_tabs_for(name):  # on a tab not opened yet
            return self.__dict__[name]
        if len(self.__dict__.get("_built", ())) == len(TABS):
            raise AttributeError(name)
        if page is not None and page not in self._built:
            self.ensure(page)
            if name not in self.__dict__:  # in a part of it that waits for its tick
                self._flush_slices()
            if name not in self.__dict__:
                self._make_tabs_for(name)
        else:  # page by page, stopping at the one that has it
            if name not in self.__dict__.setdefault("_asked_blind", set()):
                self._asked_blind.add(name)  # said once: a probe from outside made every page at once (2026-11-19)
                log.info("settings: '%s' asked for before its page was made; making pages to find it", name)
            for page in TABS:
                if name in self.__dict__:
                    break
                self.ensure(page)
                self._flush_slices()
                self._make_tabs_for(name)
        return object.__getattribute__(self, name)

    def ensure(self, name: str) -> None:
        """Make this page now if it isn't yet."""
        if name in self._built:
            return
        self._built.add(name)
        import time

        began = time.perf_counter()
        self._in_parts = False  # (a maker that leaves parts of its page for the next ticks says so)
        page = self._makers[name]()
        if hasattr(page, "set_expert"):
            page.set_expert(self._expert)
        if name in ("My Setup", "Hotkeys") or isinstance(page, PageCards):  # the others scroll each of their own tabs
            page = _scrolled(page)

        def put_in() -> None:
            import shiboken6

            if not shiboken6.isValid(self.stack):
                return
            index = TABS.index(name)
            current = self.stack.currentIndex()
            placeholder = self.stack.widget(index)
            placing = time.perf_counter()
            self.stack.insertWidget(index, self._titled(name, page))
            moved = 1000 * (time.perf_counter() - placing)
            if moved >= 50:  # (Dew, build 17 last trial: 517 ms in a holder's move)
                log.info("settings: putting the %s page in its place took %.0f ms", name, moved)
            self.stack.removeWidget(placeholder)
            placeholder.deleteLater()
            self.stack.setCurrentIndex(current)
            self._show_sub(name)
            self._tab_changed(current)
            line_up_labels(page)
            _say_nameless(name, page)

        if self.isVisible():
            # Made now, put in its place (titled, styled, laid out) first thing next tick: both at once were the
            # General page's 106-131 ms and the Sound gear's 62-122 ms on the PC while live (2026-11-18).
            (self._slice if self._in_parts else self._slice_first)(put_in)  # (its own parts first: it shows whole)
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
        from sprigcast.app import size_limits

        size_limits.on_show(self)  # (user 12-27) a smallest and largest size to drag it to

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
        # The search's list let go first: with its words kept (3288), a list that had dropped down crashed SprigCast
        # as the closed window was deleted (a null call in Qt's widget teardown, 3314's CI and here 5 runs in 6)
        completer = self.search.completer()
        if completer is not None:
            if completer.popup().isVisible():
                log.info("settings: the search list was open as Settings closed; closed with it")
            completer.popup().hide()
            self.search.setCompleter(None)  # the line edit owns it: this deletes it now, before the window goes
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
            for index in list(self._late.get(name, ())):
                self._make_tab(name, index)
        self._flush_slices()

    def _show_row(self, row: int) -> None:
        if 0 <= row < len(TABS):
            if self._fill_tab is not None:
                # Picked before the window's first page was filled in (a busy PC can be late with it): fill in this
                # one, not the page it opened on. Filled in later, it took the window back to General (2026-11-18).
                self._fill_tab = TABS[row]
            self.ensure(TABS[row])
            self.stack.setCurrentIndex(row)
            self._say_page()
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
        for holder in ("stream_page", "recording_cards", "connections_page"):
            page = self.__dict__.get(holder)
            if page is not None and hasattr(page, "set_expert"):
                page.set_expert(self._expert)
        self.experts.show(self._expert)
        if "stream_quality" in self.__dict__:
            self._show_live_expert()
        if "Canvas" in self._built:
            self._video_expert()

    # Pages -------------------------------------------------------------------------

    def _optimize(self) -> None:
        self.optimize_requested.emit()
        self.reject()

    def _stream_setup(self) -> None:
        if self.apply():  # it works on what's saved
            self.stream_setup_requested.emit()
            self.accept()

    def _stream_page(self) -> QWidget:
        """Destinations (settings_places.py), Picture and Delay (going_live_cards.py), Ask Me First and Also Start. A
        destination's line opens its pop-up, the same one as Live's (place_dialog.py).

        On screen it's made in parts, a tick apart, and put in its place once they're all there: at once it held
        everything 0.4 s on the PC, the stream too (Dew, build 12)."""
        stack = QStackedWidget()  # (its parts come a tick apart, the cards last)
        parts = (self._make_places, self._make_picture, lambda: self._make_live_cards(stack))
        if self.isVisible():
            self._in_parts = True
            for part in parts:
                self._slice(part)
        else:
            for part in parts:
                part()
        return stack

    def _make_places(self) -> None:
        from sprigcast.app.settings_places import PlacesCard

        self.stream_page = StreamPage(self.collection, later=True, parent=self.stack)  # the list, unsaved
        self.stream_page.hide()
        self.stream_page.set_expert(self._expert)
        gardens = getattr(self.parent(), "gardens", None)
        if gardens is not None:
            self.stream_page.other_paths_ids = gardens.taken_output_ids()
        if self.streaming:  # only the places sending right now are locked; the rest can be fixed and started
            self.stream_page.set_live(self.live_places)
        grid = self.place_grid = PlacesCard()
        grid.place_opened.connect(self.open_place)
        grid.add_wanted.connect(self.add_place)
        grid.setup_wanted.connect(self._stream_setup)
        grid.switched.connect(self._place_switched)
        grid.moved.connect(self._place_moved)

    def _make_picture(self) -> None:
        from sprigcast.app.going_live_cards import StreamPicture

        grid = self.place_grid
        q = self.stream_quality = StreamPicture(self.collection, streaming=self.streaming, parent=self)
        q.live_ids = self.live_places
        q.looks_changed = lambda: (self.stream_page.show_outputs(), grid.show_places(self.stream_page, q.audio_kbps()))
        q.optimize.setEnabled(not (self.streaming or self.recording))
        q.optimize.clicked.connect(self._optimize)

    def _make_live_cards(self, stack: QStackedWidget) -> None:
        grid, q = self.place_grid, self.stream_quality
        ask, also, delay = self._start_and_stop()
        self._live_cards = ([grid, delay], [q.card], [ask, also])
        self._live_expert = ([grid, also], [q.card, delay, ask], [q.stream_form.fine, q.sound])
        cards = self.live_cards = PageCards(*self._live_expert)
        self._show_live_expert()
        self.show_places()
        self._show_encoder_room()
        stack.addWidget(_scrolled(cards))

    def _show_live_expert(self) -> None:
        self.stream_quality.set_expert(self._expert)
        self.live_cards.arrange(*(self._live_expert if self._expert else self._live_cards))

    def show_places(self) -> None:
        """Destinations and Picture as the place list is now, unsaved choices too."""
        if "place_grid" in self.__dict__:
            self.place_grid.show_places(self.stream_page, self.stream_quality.audio_kbps())
            self.stream_quality.show_places(self.stream_page.outputs, self.collection.canvases)

    def _place_switched(self, output_id: str, on: bool) -> None:
        self.stream_page.set_enabled(output_id, on)
        QTimer.singleShot(0, self, self.show_places)  # (once its click is over: the lines are made again)

    def open_place(self, output_id: str) -> None:
        """That place's pop-up, the one Live opens (Dew, build 12: Settings had a page of its own for it, laid out
        another way). Its Save keeps this window's place list too: what was switched or moved here."""
        self._to_places()
        if self._place_pop(output_id):
            self.stream_page.load_from(self.collection)
        self.show_places()

    def _to_places(self) -> None:
        self.open_tab("Going Live/Destinations")
        self.ensure("Going Live")
        if "live_cards" not in self.__dict__:
            self._flush_slices()  # (its parts still waited for their ticks)

    def _place_pop(self, output_id: str) -> bool:
        main = self.parent()
        if hasattr(main, "_open_place"):  # (it keeps the path, the canvases and Live's own cards right)
            return main._open_place(output_id, "stream", self, self.stream_page)
        from sprigcast.app.modal import modal
        from sprigcast.app.place_dialog import PlaceDialog

        return bool(modal(PlaceDialog(self.collection, output_id, self, live_ids=self.live_places,
                                      other_paths_ids=self.stream_page.other_paths_ids, tab="stream",
                                      places=self.stream_page)))

    def _place_moved(self, output_id: str, to: int) -> None:
        self.stream_page.place_at(output_id, to)
        self.show_places()
        self.place_grid.cards[to].setFocus(Qt.FocusReason.OtherFocusReason)

    def add_place(self) -> None:
        """+ Add: the Add a Destination window (user 01-02, Petal pick 1), as on Live and in Stream Setup. Without
        the main window (a Settings on its own): which one first from a menu, then its pop-up, filled in for it."""
        from sprigcast.app import platform_logos
        from sprigcast.output.stream import SERVICES, SHOW_ALL, TOP_SERVICES

        self._to_places()
        main = self.parent()
        if hasattr(main, "_new_destination") and hasattr(main, "_open_place"):
            from sprigcast.app.add_destination import open_add_destination

            log.info("settings: + Add opens Add a Destination")
            if open_add_destination(main, self):
                self.stream_page.load_from(self.collection)
                self.show_places()
            return
        button = self.place_grid.add_button
        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        for key in (*TOP_SERVICES, "custom"):
            label = SERVICES[key].label
            icon = platform_logos.icon(key, 18, "RT" if key == "custom" else label[:2])
            menu.addAction(icon, tr(label)).triggered.connect(lambda _=False, key=key: self._add_place_on(key))
        menu.addSeparator()
        menu.addAction(tt(SHOW_ALL)).triggered.connect(lambda: self._add_place_on(None))
        menu.aboutToHide.connect(menu.deleteLater)  # (after the pick, which Qt hands on first)
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    def _add_place_on(self, key: str | None) -> None:
        if key is None:
            from sprigcast.app.place_picker import pick_place

            key = pick_place(self)
            if not key:
                return
        made = self.stream_page.add_place(key)
        self.open_place(made)
        if all(o.id != made for o in self.collection.outputs):  # closed without Save: it was never wanted
            self.stream_page.drop(made)
            self.show_places()
        elif hasattr(self.parent(), "_settle_new_place"):
            self.parent()._settle_new_place(made, True)  # still without its key: kept, switched off
            self.stream_page.load_from(self.collection)
            self.show_places()

    def _show_encoder_room(self) -> None:
        """The encoder's load (Garden check's last reading) on Picture's Load line; hidden when there is none."""
        from sprigcast.app.destinations import room_line

        main = self.parent()
        load = (getattr(main, "last_resources", None) or {}).get("encoder")
        sessions = main._encode_sessions() if hasattr(main, "_encode_sessions") else 0
        clips, give_way = main._clip_encodes() if hasattr(main, "_clip_encodes") else (0, False)
        line = room_line(load, sessions, clips, give_way)
        form = self.stream_quality.stream_form
        if line is None or not load:
            form.set_room(None)
        else:
            form.set_room(load, line[0], line[1])

    def _recording_page(self) -> QWidget:
        from sprigcast.app.recording_cards import RecordingCards

        gardens = getattr(self.parent(), "gardens", None)
        try:
            path = gardens.shelf.path().name if gardens is not None and len(gardens.shelf.paths()) > 1 else ""
        except Exception:  # noqa: BLE001 (no shelf yet: the page just doesn't name it)
            path = ""
        self.recording_page = RecordingPage(self.collection.recording, self.default_recordings_folder,
                                            self.collection.canvases, path=path)
        cards = RecordingCards(self.collection, self.recording_page, self.recording, self._records_with_live())
        cards.record_with_live.toggled.connect(self._same_with_live)
        self.recording_cards = cards
        sound = self.__dict__.get("sound_page")
        if sound is not None:
            cards.record_tracks.set_value(sound.tracks_kept())
        cards.record_tracks.changed.connect(self._tracks_from_recording)
        return cards

    def _tab_changed(self, row: int) -> None:
        if 0 <= row < len(TABS) and TABS[row] == "Going Live":
            self.show_places()

    def _show_fps_warning(self, canvas_id: str, fps: int) -> None:
        """Under Frame Rate: one amber line when it's more than this PC can encode, the reasons on hover."""
        row = self._fps_rows.get(canvas_id)
        if row is None:
            return
        from sprigcast.app import lowend
        from sprigcast.output.recorder import pick_codec

        try:
            cpu = self.collection.stream_encoder.encoder == "libx264" or pick_codec() == "libx264"
            why = lowend.fps_too_high(fps, cpu)
        except Exception:  # noqa: BLE001 (only a note)
            why = ""
        # (Petal, build 16) the reason in the line, as Garden Check says it: "Try 30" alone didn't say why
        row.set_sub(tr("Try {fps}: {target} is too much for this computer", fps=lowend.LIGHT_FPS, target=fps)
                    if why else "", need=bool(why))
        row.sub.setToolTip(tr(why) if why else "")
        if why and self.__dict__.setdefault("_fps_said", {}).get(canvas_id) != fps:  # (log rule, user 12-31)
            self._fps_said[canvas_id] = fps
            log.info("settings: %s at %d fps is more than this computer can encode (%s)", canvas_id, fps, why)

    def _video_page(self) -> QWidget:
        """Canvas: a card for each canvas (its size, frame rate, who gets it and, for experts, what's sent out) and
        SprigCast Camera."""
        columns = [[card] for card in self._canvas_cards()]
        self.scaling_card = SetCard("outline:place-fit", "Expert Scaling").add(line("Filter", self.scaling))
        columns[0].append(self.scaling_card)
        if systems.has("virtual_camera"):
            self.camera_tab = CameraTab(self.collection)
            self._saves["Canvas", "Virtual Camera"] = self.camera_tab.apply
            columns.append([self.camera_tab])
        self._video_expert()
        self._saves["Canvas", "Canvases"] = self._apply_video
        return PageCards(*columns)

    def _canvas_cards(self) -> list[SetCard]:
        from sprigcast.app.card import snug_combo

        pending = pending_video()
        locked = self.streaming or self.recording
        self.video_fields: dict[str, tuple[QCheckBox, QSpinBox, QSpinBox, FpsPick]] = {}
        self.video_output: dict[str, tuple[QComboBox, QComboBox]] = {}
        self.video_sizes: dict[str, QComboBox] = {}  # every size, out of sight: 1080p, 720p and Other pick from it
        self.video_tiles: dict[str, dict[str, QPushButton]] = {}
        self.video_other_size: dict[str, QComboBox] = {}
        self.video_other_fps: dict[str, QComboBox] = {}
        self._fps_rows: dict[str, Any] = {}
        self._out_rows: dict[str, Any] = {}
        cards = []
        scaling = self.scaling = QComboBox()
        for key, label in DOWNSCALE_LABELS.items():
            scaling.addItem(tt(label), key)
        snug_combo(scaling)
        first = self.collection.canvases[0].downscale if self.collection.canvases else None
        scaling.setCurrentIndex(max(0, scaling.findData(first)))
        self._scaling_was = scaling.currentData()

        def scaling_needed(_=None) -> None:
            scaling.setEnabled(not locked and any(out.currentData() is not None for out, _s in self.video_output.values()))

        for canvas in self.collection.canvases:
            values = {"width": canvas.width, "height": canvas.height, "fps": canvas.fps}
            values.update({k: v for k, v in pending.get(canvas.id, {}).items() if k in values})
            name = canvas.id.capitalize()
            card = SetCard("phone" if values["height"] > values["width"] else "monitor", name)
            sizes = canvas_sizes(int(values["width"]), int(values["height"]))
            size = QComboBox(card)
            size.hide()
            for w, h, label in sizes:
                size.addItem(f"{w}×{h} ({label})" if label else f"{w}×{h}", f"{w}x{h}")
            quick = Segmented([(f"{w}x{h}", label) for wanted in ("1080p", "720p") for w, h, label in sizes
                               if label == wanted])
            quick.picked.connect(lambda at, size=size: size.setCurrentIndex(size.findData(at)))
            self.video_tiles[canvas.id] = quick.buttons
            others = QComboBox()
            others.addItem(tr("Other"), None)
            for i in range(size.count()):
                if size.itemData(i) not in quick.buttons:
                    others.addItem(size.itemData(i).replace("x", " × "), size.itemData(i))
            snug_combo(others)
            others.setAccessibleName(tr("Size"))

            def size_picked(_=None, others=others, size=size) -> None:
                if others.currentData() is not None:
                    size.setCurrentIndex(size.findData(others.currentData()))

            others.activated.connect(size_picked)
            self.video_other_size[canvas.id] = others
            width, height = QSpinBox(card), QSpinBox(card)  # no sizes of your own: they only carry the picked size
            for number, value in ((width, values["width"]), (height, values["height"])):
                number.setRange(16, 7680)
                number.setValue(int(value))
                number.hide()
            fps = FpsPick(int(values["fps"]))
            other = QComboBox()  # the rarer frame rates
            other.addItem(tr("Other"), None)
            for choice in FPS_CHOICES:
                if choice not in EVERYDAY_FPS:
                    other.addItem(tr("{choice} fps", choice=choice), choice)
            snug_combo(other)
            other.setAccessibleName(tt("Frame rate"))

            def other_picked(_=None, other=other, fps=fps):
                if other.currentData() is not None:
                    fps.set_value(other.currentData())
                    fps.picked.emit(other.currentData())
                    other.setCurrentIndex(0)

            other.currentIndexChanged.connect(other_picked)
            self.video_other_fps[canvas.id] = other
            enabled = Switch()
            enabled.setChecked(canvas.enabled)
            enabled.setToolTip(tr("Off: this canvas stops rendering and leaves the window right away"))
            enabled.setAccessibleName(tt("Use {value} canvas", value=name))
            out = QComboBox()
            out.setToolTip(tr("What viewers and recordings get. Smaller is lighter on the encoder and upload.\n"
                           "Each place in Stream can still pick its own size."))
            size_row, fps_row = line("Size", held(quick, others)), line("Frame rate", held(fps, other))
            used, all_used = self._used_by(canvas.id)
            used_row = line("Used By", say=used)
            used_row.say.setToolTip(all_used)
            out_row = self._out_rows[canvas.id] = line("Sent Out At", out)
            self._fps_rows[canvas.id] = fps_row
            card.add(line("Use It", enabled), size_row, fps_row, used_row, out_row)

            def fill(_=None, out=out, width=width, height=height, current=canvas.output_short_side, fps=fps,
                     canvas_id=canvas.id, quick=quick, others=others, card=card):
                keep = out.currentData() if out.count() else current
                w, h = width.value(), height.value()
                short = min(w, h)
                out.blockSignals(True)
                out.clear()
                out.addItem(tt("Same as the canvas ({w}×{h})", w=w, h=h), None)
                for side in OUTPUT_SIDES[1:]:
                    if side < short:
                        k = side / short
                        out.addItem(tr("{value}×{value2}", value=round(w * k / 2) * 2, value2=round(h * k / 2) * 2), side)
                out.setCurrentIndex(max(0, out.findData(keep)))
                snug_combo(out)
                out.blockSignals(False)
                quick.set_value(f"{w}x{h}")
                others.setCurrentIndex(max(0, others.findData(f"{w}x{h}")))
                card.set_say(f"{w} × {h}")
                scaling_needed()
                self._show_fps_warning(canvas_id, fps.value())

            def picked(_=None, size=size, width=width, height=height):
                wanted = size.currentData()
                if wanted is not None:
                    w, h = wanted.split("x")
                    width.setValue(int(w))
                    height.setValue(int(h))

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
            picked()
            fill()
            if locked:
                why = tr("Stop streaming and recording to change the canvases.")
                card.setToolTip(why)
                for widget in (enabled, size, width, height, fps, other, others, quick, out):
                    widget.setEnabled(False)
                    widget.setToolTip(why)
            cards.append(card)
        scaling_needed()
        return cards

    def _used_by(self, canvas_id: str) -> tuple[str, str]:
        """The destinations sent from this canvas: short for its line, and all of them."""
        from sprigcast.output.stream import SERVICES

        names = []
        for out in self.collection.outputs:
            if out.type == "stream" and out.enabled and out.canvas == canvas_id:
                name = tr(SERVICES.get(out.service or "custom", SERVICES["custom"]).label)
                if name not in names:
                    names.append(name)
        whole = ", ".join(names)
        short = whole if len(names) <= 3 else ", ".join(names[:2]) + f" +{len(names) - 2}"
        return short or tr("No Destinations"), whole

    def _video_expert(self) -> None:
        """Sent Out At and the scaling's filter: for experts, unless a size is already set (then it's shown, so
        it's never hidden while it changes what viewers get)."""
        outputs = self.__dict__.get("video_output", {})
        for canvas_id, (out, _s) in outputs.items():
            self._out_rows[canvas_id].setVisible(self._expert or out.currentData() is not None)
        if outputs:
            self.scaling_card.setVisible(self._expert or any(o.currentData() is not None for o, _s in outputs.values()))

    # Restart -----------------------------------------------------------------------

    def _apply_video(self) -> None:
        if self.streaming or self.recording:
            return  # locked while they run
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

    def _go_back_rows(self) -> list[QWidget]:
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
        rows: list[QWidget] = []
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
            rows.append(line("Stable Version", stable))
        if kept is None:
            return rows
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
        rows.append(line("Last Version", button))
        if kept.kept_on:
            rows[-1].label.setToolTip(tr("Kept {when}", when=kept.kept_on[:10]))
        return rows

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
        if "setup_page" in self.__dict__:
            self.setup_page.keep_typed()
        built = self._built
        if "Hotkeys" in built:
            problem = self.hotkeys_page.problem()
            if problem:
                self.open_tab("Hotkeys")
                msgbox.warning(self, tr("Hotkeys"), tr(problem))
                return False
            self.collection.hotkeys = self.hotkeys_page.result_hotkeys()
            self.hotkeys_page.saved()
        if "Going Live" in built:
            if not self.stream_page.apply_to(self.collection):
                return False
            self.stream_quality.apply_to(self.collection)
        if "Recording" in built:
            if not self.recording:
                self.recording_page.apply_to(self.collection.recording, self.default_recordings_folder)
            self.recording_cards.apply_to(self.collection)
        for save in list(self._saves.values()):  # the plain pages' tabs, those that were opened
            save()
        if "setup_page" in self.__dict__:
            self.setup_page.refresh()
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
