"""Get started: a few taps on first start set up a garden, a path and the blooms to go with them.

    What do you make?        Gaming · Just chatting · Music · Podcasts · Tutorials · Esports · Sports · IRL · Other
    Go live, record or both  Go live · Record
    Shape                    Landscape · Portrait · Both
    Where to                 Twitch · YouTube · Kick · TikTok · X            (only with Go live)

The answers name a garden after what you make and a path after where it goes ("Twitch + TikTok",
"Recording"), put a place on that path for each pick and switch on the canvases for the shape. Going live
adds "Connect your places": one Connect for each picked platform whose sign-in is set up (Twitch, YouTube,
Kick), a tick once connected, and Skip. Places without one (a stream key to paste) aren't listed. Nothing opens
until you press Connect. The last step ("Your gear") takes the camera, capture card and mic and makes the blooms that fit with the
Starter kit's builder. Devices are listed only when step 2 opens.

`plan_*` functions are plain data in, data out, so they're tested without a screen. Offered once on a
fresh install, and any time from Tools → Get started.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.menu_look import line_mark
from sprigcast.core.scene import Output, SceneCollection
from sprigcast.output.stream import SERVICES, preset_size
from sprigcast.core.lang import tr, tt

DONE = "setup/getting_started_done"  # QSettings: offered once

# key, label, icon
CONTENT = (
    ("gaming", "Gaming", "gamepad"),
    ("chatting", "Just chatting", "chat"),
    ("music", "Music", "note"),
    ("podcasts", "Podcasts", "mic"),
    ("tutorials", "Tutorials", "monitor"),
    ("esports", "Esports", "trophy"),
    ("sports", "Sports", "ball"),
    ("irl", "IRL", "camera"),
    ("other", "Other", "plus"),
)
SHAPES = (("horizontal", "Landscape", "landscape"), ("vertical", "Portrait", "portrait"), ("both", "Both", "dual"))
PLACES = ("twitch", "youtube", "kick", "tiktok", "facebook")  # output/stream.py TOP_SERVICES; the rest: Show All
# (user 2026-12-04 "get started looks dead") each choice's icon sits on a small round badge of its own colour, so
# the step reads lively at a glance; the buttons themselves keep the colour sheet's look
HUES = {"gaming": "#8a55d6", "chatting": "#3d7fd6", "music": "#e8702e", "podcasts": "#2fae6b",
        "tutorials": "#2aa596", "esports": "#e09a2a", "sports": "#5560e8", "irl": "#c75b39", "other": "#7f948a",
        "live": "#2fae6b", "record": "#e43a48", "horizontal": "#3d7fd6", "vertical": "#3d7fd6", "both": "#3d7fd6"}
# the platforms' own colours: a picked place takes a soft tint of its brand
BRAND = {"twitch": "#9146ff", "youtube": "#ff0033", "kick": "#3ccf12", "tiktok": "#25c4d0", "facebook": "#1877f2"}
_BADGES: dict = {}


def badge_icon(icon_name: str, hue: str, size: int = 24) -> QIcon:
    """A line icon in white on a round badge of `hue`, sharp at every screen scale, drawn once."""
    from PySide6.QtGui import QIcon, QPixmap

    key = (icon_name, hue, size)
    if key not in _BADGES:
        made = QIcon()
        for ratio in (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0):
            pix = QPixmap(round(size * ratio), round(size * ratio))
            pix.fill(Qt.GlobalColor.transparent)
            p = QPainter(pix)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(theme.shade(hue, -0.18)), ratio))
            p.setBrush(QColor(hue))
            p.drawEllipse(QRectF(0.5 * ratio, 0.5 * ratio, (size - 1) * ratio, (size - 1) * ratio))
            inner = round(size * 0.6)
            mark = icons.pixmap(icon_name, "#ffffff", inner, ratio)
            off = (size - inner) / 2 * ratio
            p.drawPixmap(QRectF(off, off, inner * ratio, inner * ratio).toRect(), mark)
            p.end()
            pix.setDevicePixelRatio(ratio)
            made.addPixmap(pix)
        _BADGES[key] = made
    return _BADGES[key]

# Which starter blooms each kind of show gets, and the name a bloom takes for it.
NO_SCREEN = ("Starting soon", "Just Chatting", "Be right back", "Ending")
ALL_BLOOMS = ("Starting soon", "Just Chatting", "Gaming", "Be right back", "Ending")
# (user 2026-12-04 "make sure the choices are accurate so a podcast will get a podcast setup, music gets music
# etc.. i want choices to mean something") each kind of show gets its own blooms, named for that show, and only
# the PC sounds that kind of show uses. "Gaming" is the screen (or capture card) bloom with the camera in a
# corner; "Just Chatting" is the camera filling the canvas (starter.build_starter).
BLOOMS_FOR = {
    "gaming": (ALL_BLOOMS, {}),
    "esports": (ALL_BLOOMS, {"Just Chatting": "Casters", "Gaming": "Match"}),
    "chatting": (NO_SCREEN, {}),
    "music": (NO_SCREEN, {"Just Chatting": "Performance"}),
    "podcasts": (NO_SCREEN, {"Just Chatting": "Podcast"}),
    "irl": (NO_SCREEN, {"Just Chatting": "IRL"}),
    "tutorials": (ALL_BLOOMS, {"Gaming": "Screen", "Just Chatting": "Intro"}),
    "sports": (ALL_BLOOMS, {"Gaming": "Game Feed", "Just Chatting": "Talk"}),
    "other": (ALL_BLOOMS, {"Gaming": "Screen"}),
}
# The PC sounds each show catches (sources/app_audio.SOUND_TYPES keys). A podcast hears its guests' call and
# alerts, not a game; music hears the music player; IRL only alerts.
SOUNDS_FOR = {
    "gaming": ("games", "voice", "music", "sfx", "tts"),
    "esports": ("games", "voice", "sfx"),
    "chatting": ("music", "sfx", "tts", "browser"),
    "music": ("music", "sfx"),
    "podcasts": ("voice", "sfx", "tts"),
    "irl": ("sfx", "tts"),
    "tutorials": ("browser", "sfx"),
    "sports": ("browser", "voice", "sfx", "tts"),
}
# A sensible shape for a show, picked for you only while you haven't picked one (IRL is filmed on a phone).
SHAPE_FOR = {"irl": "vertical"}


@dataclass
class Answers:
    content: str = "gaming"
    live: bool = True
    record: bool = False
    shape: str = "horizontal"  # horizontal, vertical or both
    places: list[str] = field(default_factory=list)  # service keys, in PLACES order
    tour: bool = False  # "Tour with Pip after" (only offered on a first start)


def content_label(key: str) -> str:
    return next((label for k, label, _ in CONTENT if k == key), "Other")


LIVE_ONLY_BLOOMS = ("Starting soon", "Be right back")  # screens for viewers waiting: a recording skips them


def plan_blooms(answers: Answers) -> tuple[list[str], dict[str, str]]:
    """The starter blooms to pick and their names for this kind of show.

    (user 2026-12-04 "set up for record, live or both ... if its there it should mean something") Recording only:
    no Starting Soon or Be Right Back (nobody is waiting on a video) and the Ending screen is the video's Outro."""
    blooms, names = BLOOMS_FOR.get(answers.content, BLOOMS_FOR["other"])
    blooms, names = list(blooms), dict(names)
    if not answers.live:
        blooms = [b for b in blooms if b not in LIVE_ONLY_BLOOMS]
        names["Ending"] = "Outro"
    return blooms, names


def plan_path_name(answers: Answers) -> str:
    """Where the show goes: "Twitch + TikTok", "Multistream", "Live", "Recording"."""
    if not answers.live:
        return "Recording"
    labels = [SERVICES[p].label for p in answers.places if p in SERVICES]
    if not labels:
        return "Live"
    return " + ".join(labels) if len(labels) <= 3 else "Multistream"


def free_name(name: str, taken: list[str]) -> str:
    """`name`, or "name 2", "name 3"... when it's taken (any case)."""
    used = {t.casefold() for t in taken}
    if name.casefold() not in used:
        return name
    n = 2
    while f"{name} {n}".casefold() in used:
        n += 1
    return f"{name} {n}"


def shown_canvases(answers: Answers) -> list[str]:
    return ["horizontal", "vertical"] if answers.shape == "both" else [answers.shape]


def plan_outputs(answers: Answers, collection: SceneCollection, taken: set[str]) -> list[Output]:
    """One place per pick, set up the way its service likes, on a canvas that's on (its own if it can)."""
    if not answers.live:
        return []
    shapes = shown_canvases(answers)
    canvases = {c.id: c for c in collection.canvases}
    taken = set(taken) | {o.id for o in collection.outputs}
    outputs: list[Output] = []
    for key in answers.places:
        service = SERVICES.get(key)
        if service is None:
            continue
        canvas_id = service.canvas if service.canvas in shapes else shapes[0]
        canvas = canvases.get(canvas_id) or collection.canvases[0]
        n = 1
        while f"out-{n}" in taken:
            n += 1
        output_id = f"out-{n}"
        taken.add(output_id)
        kbps = min(service.kbps, service.max_kbps)
        outputs.append(Output(id=output_id, type="stream", service=key, canvas=canvas.id, bitrate_kbps=kbps,
                              key_ref=f"sprigcast/{output_id}", enabled=True, server=service.default_server,
                              size=preset_size(service, canvas), fps=min(service.fps, canvas.fps)))
    return outputs


def apply_path(answers: Answers, collection: SceneCollection, taken: set[str]) -> list[Output]:
    """Put the answers into the path on screen: its places, and which canvases record. Returns the places."""
    outputs = plan_outputs(answers, collection, taken)
    collection.outputs = [o for o in collection.outputs if o.type != "stream"] + outputs
    collection.recording.canvases = shown_canvases(answers)
    # (user 2026-12-04 "set up for record, live or both ... it should mean something") both: going live records
    # too, and ending the stream stops it; one pick only: the other never starts by itself
    collection.recording.record_when_live = answers.live and answers.record
    return outputs



# Gear ------------------------------------------------------------------------------------------------------

@dataclass
class Gear:
    """What's plugged in, listed once when the gear step opens (listing devices costs a moment)."""

    cameras: list = field(default_factory=list)  # CameraDevice: webcams and capture cards together
    mics: list[str] = field(default_factory=list)
    speakers: list[str] = field(default_factory=list)


@dataclass
class GearPicks:
    camera: object | None = None  # a CameraDevice
    capture: object | None = None  # a CameraDevice that's a capture card
    mic: str | None = "default"


def capture_audio(card: str, mics: list[str]) -> str | None:
    """The capture card's own sound input: one named after the card, else one that says it's a capture."""
    from sprigcast.sources.camera import is_capture_card

    plain = card.lower()
    return next((m for m in mics if plain and plain in m.lower()), None) or \
        next((m for m in mics if is_capture_card(m)), None)


def plan_sound(answers: Answers | None = None) -> dict:
    """PC sound for the Starter kit: one row per type this kind of show uses (games, music, voice chat...), each
    catching its usual apps; every type for "other" or no answers. Works the same with or without a mixer app like
    Wave Link, so there's nothing to ask."""
    from sprigcast.sources.app_audio import sound_types

    wanted = SOUNDS_FOR.get(answers.content) if answers is not None else None
    return {t.key: None for t in sound_types() if wanted is None or t.key in wanted}


def plan_summary(content: str | Answers) -> str:
    """What a show's pick sets up, in two lines: "Blooms: ...\nSounds: Mic, ...". Shown under the picks."""
    from sprigcast.sources.app_audio import sound_types

    answers = content if isinstance(content, Answers) else Answers(content=content)
    blooms, names = plan_blooms(answers)
    words = [tt(names.get(b, b)) for b in blooms]
    sounds = [t.name for t in sound_types() if t.key in plan_sound(answers)]
    return tr("Blooms: {blooms}\nSounds: Mic, {sounds}", blooms=", ".join(words), sounds=", ".join(sounds))


def plan_details(answers: Answers) -> list[tuple[str, str]]:
    """(icon, line) for each thing the answers set up besides the blooms: sounds, where it goes, recording."""
    from sprigcast.app.starter_templates import CHAT_PLACES
    from sprigcast.sources.app_audio import sound_types

    sounds = [tt(t.name) for t in sound_types() if t.key in plan_sound(answers)]  # (Petal 12-23) Title Case names
    lines = [("speaker", tr("Sound: Mic, {sounds}", sounds=", ".join(sounds)))]
    if answers.live:
        shapes = shown_canvases(answers)
        named = []
        for key in answers.places:
            service = SERVICES.get(key)
            if service is None:
                continue
            canvas = service.canvas if service.canvas in shapes else shapes[0]
            named.append(tr(service.label) + (" " + tr("(portrait)") if canvas == "vertical" else ""))
        lines.append(("broadcast", tr("Live on {places}", places=", ".join(named)) if named
                      else tr("Live: add a place any time in Settings")))
        chat = [SERVICES[k].label for k in answers.places if k in CHAT_PLACES]
        if chat:
            lines.append(("chat", tr("Chat Box shows {places} chat", places=", ".join(chat))))
    if answers.record:
        lines.append(("record", tr("Records every time you go live") if answers.live
                      else tr("Recording only: no chat or alerts, an Outro instead of Ending")))
    return lines


# Window ----------------------------------------------------------------------------------------------------
#
# (0.7, user OK 2026-12-22 via Petal, petal/pc-07 README §1 and gs-*.png) one window size for every step: the step
# bar top right (Your Show › Places › Equipment), the step on the left and, on the right, You Get: a picture of
# every bloom it makes with a colour key and the sound, places and chat lines, updating as you pick. Places picks
# and their sign-in or key are one page now (the old "Where do you go live?" and Stream Keys).

STEPS = (("show", "Your Show"), ("places", "Places"), ("gear", "Equipment"))
MODES = (("live", "Go Live"), ("record", "Record"), ("both", "Both"))
GAME_FILL = "#4a63b8"
# the colour key's word for each piece drawn on the pictures (BloomTile.COLOURS), in the order it's listed
KEY_WORDS = {"Webcam": "Camera", "game": "Game", "Guest": "Guest", "Chat Box": "Chat", "Alerts": "Alerts",
             "Socials Bar": "Socials", "Lower Third": "Lower Third", "Now Playing": "Now Playing",
             "Scoreboard": "Scoreboard", "Topic Bar": "Topic Bar"}


class Choice(QPushButton):
    """A show tile: its icon on a round badge and a word; picked wears the colour sheet's "where you are"."""

    def __init__(self, text: str, icon_name: str, key: str):
        super().__init__(tt(text))  # Title Case, like every V1 button
        self.key = key
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIcon(badge_icon(icon_name, HUES.get(key, theme.ACCENT), 30))
        self.setIconSize(QSize(30, 30))
        self.setSizePolicy(self.sizePolicy().Policy.Expanding, self.sizePolicy().Policy.Expanding)
        self.setMinimumHeight(48)
        self.setMaximumHeight(124)
        # picked is bolder: room for its bold words (and badge) from the start, so its column never takes width
        # from the others
        from PySide6.QtGui import QFont, QFontMetrics

        bold = QFont(self.font())
        bold.setWeight(QFont.Weight.ExtraBold)
        self.setMinimumWidth(QFontMetrics(bold).horizontalAdvance(self.text()) + 62)
        # (user 2026-12-04 "the buttons here need some love") the pearl button; picked wears the colour sheet's
        # "where you are" (silver in Dark, charcoal in Light) with its icon in the same ink
        pick = theme.PICK_FILL
        self.setStyleSheet(
            theme.button_style(16, "6px 14px 6px 10px", extra="text-align: left; font-weight: 700;")
            + f"QPushButton:checked {{ background: {theme.pearl_fill(pick)}; color: {theme.PICK_TEXT};"
            f" border: 1px solid {theme.shade(pick, -0.3)}; font-weight: 800; }}"
            f"QPushButton:checked:hover {{ background: {theme.pearl_fill(theme.mix(pick, '#ffffff', 0.08))}; }}")


def _tick(size: int, ratio: float = 2.0):
    """A green tick, like the one on a picked place."""
    from PySide6.QtGui import QPixmap

    pix = QPixmap(int(size * ratio), int(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(theme.ACCENT), 2.2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    u = size / 20
    p.drawPolyline([QPointF(4 * u, 10.5 * u), QPointF(8.5 * u, 15 * u), QPointF(16 * u, 5.5 * u)])
    p.end()
    return pix


def _field_style() -> str:
    return (f"QLineEdit {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; border: 1px solid {theme.FIELD_EDGE};"
            " border-radius: 10px; padding: 6px 10px; min-height: 20px; }"
            f"QLineEdit:focus {{ border-color: {theme.ACCENT}; }}")


def _row_style(name: str) -> str:
    """(0.8 flat, Petal set 4) a flat row over a hairline, edge to edge in its pane."""
    return (f"#{name} {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
            " border-radius: 0px; }")


def _plain(label: QLabel, colour: str, weight: int = 400) -> QLabel:
    label.setStyleSheet(f"color: {colour}; font-weight: {weight}; background: transparent;")
    return label


class PlaceRow(QFrame):
    """One place on the Places step: its logo, name and state, Connected (green) or Connect (red) where it can sign
    in, and its switch. Switched on and not signed in, the boxes for its key (and its server, only where that
    differs per streamer) show under it; a place that can sign in keeps "Paste a Key" for those who'd rather.

    (user 2026-12-04 "during getting started what about stream keys and stream url?") Keys go in here, so the first
    stream needs no trip to Settings; a server that's the same for everyone is filled in already."""

    def __init__(self, key: str, can_connect: bool = True):
        super().__init__()
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.starter import BOX_HEIGHT

        self.key = key
        self.account = ""
        self.can_connect = can_connect
        self._paste = not can_connect
        service = SERVICES[key]
        self.setObjectName("placeRow")
        self.setStyleSheet(_row_style("placeRow"))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 8, 20, 8)
        outer.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(12)
        logo = QLabel()
        logo.setFixedSize(36, 36)
        logo.setPixmap(platform_logos.tile(key, 36, ratio=max(2.0, self.devicePixelRatioF())))
        logo.setStyleSheet("background: transparent;")
        row.addWidget(logo)
        words = QVBoxLayout()
        words.setSpacing(1)
        words.addWidget(_plain(QLabel(tr(service.label)), theme.TEXT_BRIGHT, 700))
        self.state = _plain(QLabel(), theme.MUTED)
        words.addWidget(self.state)
        row.addLayout(words, 1)
        # (Petal 12-23) connected: a quiet tick and word, so it never looks like the green Connect beside it
        self.chip = QLabel("✓  " + tt("Connected"))
        self.chip.setStyleSheet(f"QLabel {{ background: transparent; color: {theme.ACCENT}; font-weight: 700;"
                                f" border: 1px solid {theme.SECTION_EDGE}; border-radius: 13px; padding: 4px 12px; }}")
        row.addWidget(self.chip)
        self.paste_button = QPushButton(tt("Paste a Key"))
        self.paste_button.setStyleSheet(theme.LINK_STYLE)
        self.paste_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.paste_button.setToolTip(tr("Paste this place's stream key instead of signing in"))
        self.paste_button.clicked.connect(self._open_paste)
        row.addWidget(self.paste_button)
        self.connect_button = QPushButton(tt("Connect"))
        # a button that makes a link is green (settings_dialog.CONNECT_WORDS), as Connect is in Settings
        self.connect_button.setStyleSheet("QPushButton { border-radius: 15px; padding: 5px 16px; min-height: 20px;"
                                          " font-weight: 800; }" + theme.SAVE_COLORS)
        self.connect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(self.connect_button)
        self.switch = Switch()
        self.switch.setAccessibleName(tr(service.label))
        self.switch.setToolTip(tr("Go live on {place}", place=tr(service.label)))
        self.switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.switch.toggled.connect(lambda _on: self._show_state())
        row.addWidget(self.switch)
        outer.addLayout(row)
        self.fields = QWidget()
        self.fields.setStyleSheet("background: transparent;")
        form = QVBoxLayout(self.fields)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(6)
        line = QHBoxLayout()
        line.setSpacing(8)
        self.server_box: QLineEdit | None = None
        if not (service.server or service.default_server):
            self.server_box = QLineEdit()
            self.server_box.setPlaceholderText(tr("Server URL (rtmp://...)"))
            self.server_box.setAccessibleName(tr("{place} server URL", place=tr(service.label)))
            self.server_box.setStyleSheet(_field_style())
            self.server_box.setFixedHeight(BOX_HEIGHT)
            line.addWidget(self.server_box, 1)
        self.key_box = QLineEdit()
        self.key_box.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_box.setPlaceholderText(tr("Stream key"))
        self.key_box.setAccessibleName(tr("{place} stream key", place=tr(service.label)))
        self.key_box.setStyleSheet(_field_style())
        self.key_box.setFixedHeight(BOX_HEIGHT)
        line.addWidget(self.key_box, 1)
        self.show_key = QPushButton()
        self.show_key.setCheckable(True)
        self.show_key.setFixedSize(BOX_HEIGHT, BOX_HEIGHT)
        # the colour sheet's Information blue: it shows you something (the key), darker while showing it
        info = theme.JOB_HUES["info"]
        self.show_key.setIcon(QIcon(icons.pixmap("eye", "#ffffff", 16)))
        self.show_key.setToolTip(tr("Show the key"))
        self.show_key.setAccessibleName(tr("Show the key"))
        self.show_key.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_key.setStyleSheet(theme.color_disc(BOX_HEIGHT, info, "QPushButton", checked=theme.shade(info, -0.25)))
        self.show_key.toggled.connect(self._reveal)
        line.addWidget(self.show_key)
        form.addLayout(line)
        where = service.help
        if service.default_server:
            where += " " + tr("The server is filled in for you.")
        self.help = QLabel(tr(where))
        self.help.setWordWrap(True)
        _plain(self.help, theme.MUTED)
        form.addWidget(self.help)
        outer.addWidget(self.fields)
        self.key_box.textChanged.connect(lambda _t: self._show_state())
        self._show_state()

    def _reveal(self, on: bool) -> None:
        self.key_box.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)
        word = tr("Hide the key") if on else tr("Show the key")
        self.show_key.setToolTip(word)
        self.show_key.setAccessibleName(word)
        self.show_key.setIcon(QIcon(icons.pixmap("eye-off" if on else "eye", "#ffffff", 16)))

    def _open_paste(self) -> None:
        self._paste = True
        self._show_state()
        self.key_box.setFocus()

    def show_account(self, account: str) -> None:
        self.account = account or ""
        self._show_state()

    def _show_state(self) -> None:
        on = self.switch.isChecked()
        signed = bool(self.account)
        self.chip.setVisible(signed)
        self.connect_button.setVisible(on and self.can_connect and not signed)
        self.paste_button.setVisible(on and self.can_connect and not signed and not self._paste)
        self.fields.setVisible(on and not signed and self._paste)
        if signed:
            text = tt("Signed in as {name}", name=self.account)
        elif not on:
            text = tt("Off")
        elif self.key_box.text().strip():
            text = tt("Key added")
        elif self.can_connect and not self._paste:
            text = tt("Sign in to get your key")
        elif self.server_box is not None:
            text = tt("Paste your server and key")
        else:
            text = tt("Paste your key")
        self.state.setText(text)

    def pasted(self) -> tuple[str, str]:
        """(stream key, server) typed in; empty when signed in instead."""
        if self.account:
            return "", ""
        server = self.server_box.text().strip() if self.server_box is not None else ""
        return self.key_box.text().strip(), server


def _heading(text: str) -> QLabel:
    label = QLabel(tr(text))
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")  # never faded
    return label


class BloomTile(QWidget):
    """A picture of a bloom Get Started makes (what fills it and where its sprigs sit) with its name under it, as
    wide as its column. No bloom: the quiet "Add More Later" tile that closes the last row."""

    NAME_H = 26
    COLOURS = {"Webcam": "#2aa596", "Guest": "#5d7a70", "Chat Box": "#3d7fd6", "Alerts": "#e8702e",
               "Socials Bar": "#8a55d6", "Lower Third": "#e09a2a", "Now Playing": "#c75b39",
               "Scoreboard": "#5560e8", "Topic Bar": "#e09a2a", "game": GAME_FILL}

    def __init__(self, bloom: str | None, shown: str, answers: Answers):
        super().__init__()
        from sprigcast.app.starter_templates import layout_for, preview_boxes

        self.shown = shown
        self.fill, self.boxes = "", []
        if bloom is not None:
            self.fill, self.boxes = preview_boxes(bloom, answers.content, answers.live, answers.places or None)
            if layout_for(bloom, answers.content).fill == "duo":
                self.fill = "duo"
            self.setToolTip(tr("{bloom}: {parts}", bloom=shown,
                               parts=", ".join(tr(p) for p, _b in self.boxes) or tr("title and sloth")))
        policy = self.sizePolicy()
        policy.setHorizontalPolicy(policy.Policy.Expanding)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setMinimumWidth(90)

    def pieces(self) -> list[str]:
        """What's drawn on it, for the colour key."""
        got = ["Webcam"] if self.fill == "camera" else ["game"] if self.fill == "game" else []
        return got + [p for p, _b in self.boxes]

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return round(width * 9 / 16) + (self.NAME_H if self.boxes or self.fill else 0)

    def sizeHint(self) -> QSize:
        return QSize(180, self.heightForWidth(180))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width() - 1
        h = round(w * 9 / 16)
        shot = QRectF(0.5, 0.5, w, h - 1)
        if not (self.boxes or self.fill):  # Add More Later
            p.setPen(QPen(QColor(theme.SECTION_EDGE), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(shot, 10, 10)
            p.setPen(QColor(theme.MUTED))
            font = p.font()
            font.setWeight(font.Weight.DemiBold)
            p.setFont(font)
            p.drawText(shot, Qt.AlignmentFlag.AlignCenter, self.shown)
            return
        p.setPen(QPen(QColor(theme.SECTION_EDGE), 1))
        p.setBrush(QColor(theme.mix(theme.FIELD, "#000000", 0.15)))
        p.drawRoundedRect(shot, 10, 10)
        p.save()
        from PySide6.QtGui import QPainterPath

        clip = QPainterPath()
        clip.addRoundedRect(shot.adjusted(1, 1, -1, -1), 9, 9)
        p.setClipPath(clip)
        if self.fill in ("camera", "game"):
            colour = QColor(self.COLOURS["Webcam" if self.fill == "camera" else "game"])
            p.fillRect(shot, colour)
            size = max(14, round(h * 0.22))
            mark = icons.pixmap("camera" if self.fill == "camera" else "gamepad", "#ffffff", size)
            p.setOpacity(0.5)
            p.drawPixmap(QPointF(shot.center().x() - size / 2, shot.center().y() - size / 2), mark)
            p.setOpacity(1.0)
        elif self.fill == "title":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.mix(theme.MUTED, theme.FIELD, 0.45)))
            p.drawRoundedRect(QRectF(shot.left() + w * 0.25, shot.top() + h * 0.3, w * 0.5, h * 0.22), 4, 4)
        for piece, (x, y, bw, bh) in self.boxes:
            r = QRectF(shot.left() + x * w, shot.top() + y * shot.height(), bw * w, bh * shot.height())
            colour = QColor(self.COLOURS.get(piece, theme.ACCENT))
            p.setPen(QPen(colour.lighter(125), 1))
            p.setBrush(colour)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        p.restore()
        p.setPen(QColor(theme.TEXT_BRIGHT))
        font = p.font()
        font.setWeight(font.Weight.DemiBold)
        p.setFont(font)
        p.drawText(QRectF(0, h + 4, self.width(), self.NAME_H - 4), Qt.AlignmentFlag.AlignHCenter,
                   p.fontMetrics().elidedText(self.shown, Qt.TextElideMode.ElideRight, self.width()))


BAR_TALL = 40  # (0.8 flat) a pane's tinted title bar


def _section(title: str, icon_name: str = "", hue: str = "", margins=(20, 12, 20, 14),
             spacing: int = 12, top_line: bool = False) -> tuple[QFrame, QVBoxLayout]:
    """(0.8 flat, Petal set 4) a pane's part: a tinted title bar over a hairline, then its contents, no card.
    frame.head is the bar's row (a button can ride at its right); `icon_name` puts a small badge before the title."""
    from sprigcast.app import card as cards

    frame = QFrame()
    frame.setObjectName("guidePart")
    frame.setStyleSheet("#guidePart { background: transparent; border: none; }")
    outer = QVBoxLayout(frame)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    bar = QFrame()
    bar.setObjectName("guideBar")
    bar.setFixedHeight(BAR_TALL + (1 if top_line else 0))
    over = f" border-top: 1px solid {theme.PANE_LINE};" if top_line else ""  # (a bar under another part)
    bar.setStyleSheet(f"#guideBar {{ background: {theme.PANE_TITLE}; border: none;{over}"
                      f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
    head = QHBoxLayout(bar)
    head.setContentsMargins(20, 0, 20, 0)
    head.setSpacing(8)
    if icon_name:
        mark = QLabel()
        mark.setPixmap(badge_icon(icon_name, hue or theme.ACCENT, 22).pixmap(QSize(22, 22)))
        mark.setStyleSheet("background: transparent;")
        head.addWidget(mark)
    words = cards.section_title(title)
    words.setStyleSheet(words.styleSheet() + f" font-size: {theme.SECTION_TITLE_PX - 1}px; background: transparent;")
    head.addWidget(words)
    head.addStretch(1)
    outer.addWidget(bar)
    box = QVBoxLayout()
    box.setContentsMargins(*margins)
    box.setSpacing(spacing)
    outer.addLayout(box)
    frame.head = head
    frame.bar = bar
    return frame, box


def _hairline(vertical: bool = False) -> QFrame:
    line = QFrame()
    if vertical:
        line.setFixedWidth(1)
    else:
        line.setFixedHeight(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    return line


class StepChip(QFrame):
    """One step on the bar: its number (a tick once done) and name. Done steps take you back there."""

    def __init__(self, number: int, name: str, go: Callable[[], None]):
        super().__init__()
        self.number, self._go, self.state = number, go, ""
        self.setObjectName("stepChip")
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 5, 14, 5)
        row.setSpacing(8)
        self.disc = QLabel(str(number))
        self.disc.setFixedSize(26, 26)
        self.disc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.disc)
        self.name = QLabel(tt(name))
        row.addWidget(self.name)
        self.set_state("next")

    def set_state(self, state: str) -> None:
        """now, done, next or skipped (Places while only recording)."""
        self.state = state
        now = state == "now"
        fill = theme.PICK_FILL if now else theme.RAISED
        edge = theme.shade(fill, -0.3) if now else theme.SECTION_EDGE
        self.setStyleSheet(f"#stepChip {{ background: {'transparent' if state == 'skipped' else fill}; border: 1px "
                           f"{'dashed' if state == 'skipped' else 'solid'} {edge}; border-radius: 18px; }}")
        ink = theme.PICK_TEXT if now else theme.MUTED if state == "skipped" else theme.TEXT_BRIGHT
        self.name.setStyleSheet(f"color: {ink}; font-weight: 700; background: transparent;")
        green = state in ("now", "done")
        self.disc.setText("✓" if state == "done" else str(self.number))
        self.disc.setStyleSheet(
            f"QLabel {{ background: {theme.ACCENT if green else theme.FIELD}; color: "
            f"{theme.ACCENT_TEXT if green else theme.MUTED if state == 'skipped' else theme.TEXT_BRIGHT};"
            f" border-radius: 13px; font-weight: 800; }}")
        self.setCursor(Qt.CursorShape.PointingHandCursor if state == "done" else Qt.CursorShape.ArrowCursor)
        self.setToolTip(tr("Only when going live") if state == "skipped" else "")

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.state == "done" and event.button() == Qt.MouseButton.LeftButton:
            self._go()
            event.accept()
            return
        super().mousePressEvent(event)


class GettingStartedDialog(QDialog):
    """Your Show, Places (going live only), then Equipment. `answers()` and `gear()` after exec();
    `twitch` holds (account, stream key) if Twitch was signed in."""

    SIZE = (1240, 780)  # the most it takes; smaller screens get it smaller, the same for every step
    SIDE_BY_SIDE = 1100  # narrower: Go Live or Record above Shape, so neither squeezes

    def paintEvent(self, event) -> None:  # noqa: N802
        """(0.8 flat, Petal 409) no drawn shadow round a flat pop-up: its 1 px edge only."""

    def __init__(self, parent: QWidget | None = None,
                 twitch_account: Callable[[], str | None] | None = None,
                 connect_twitch: Callable[[QWidget], tuple[str, str | None] | None] | None = None,
                 list_gear: Callable[[], Gear] | None = None,
                 can_sign_in: Callable[[str], bool] | None = None,
                 sign_in: Callable[[str, QWidget], object] | None = None, offer_tour: bool = False):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(tt("Get started"))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._twitch_account = twitch_account or (lambda: None)
        self._connect_twitch = connect_twitch
        self._list_gear = list_gear or Gear
        self.found: Gear | None = None
        self.twitch: tuple[str, str | None] | None = None
        self._can_sign_in = can_sign_in or (lambda _service: False)
        self._sign_in = sign_in
        self.fetched: dict[str, object] = {}  # YouTube / Kick: service -> Fetched (account, key, server)
        self._drag = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)  # (0.8 flat) no drawn shadow, just the card's 1 px edge
        card = QFrame()
        card.setObjectName("guideCard")
        card.setStyleSheet(f"#guideCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                           " border-radius: 18px; }")
        self._card = card
        outer.addWidget(card)
        root = QVBoxLayout(card)
        root.setContentsMargins(1, 1, 1, 1)  # the hairlines run edge to edge, inside the card's edge
        root.setSpacing(0)

        # (0.8 flat, Petal set 4) the head bar: the tile, the title, the steps at the right, a hairline under it
        head_bar = QWidget()
        head_bar.setObjectName("guideHead")
        head_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head_bar.setStyleSheet(f"#guideHead {{ background: transparent; border: none;"
                               f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        top = QHBoxLayout(head_bar)
        top.setContentsMargins(20, 12, 20, 12)
        top.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(icons.tile_icon("bloom", size=30).pixmap(QSize(30, 30)))
        mark.setStyleSheet("background: transparent;")
        top.addWidget(mark)
        self.title = QLabel(tt("Get started"))
        font = self.title.font()
        font.setPixelSize(22)
        font.setWeight(font.Weight.ExtraBold)  # the V1 titles' weight
        self.title.setFont(font)
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        top.addWidget(self.title)
        top.addStretch(1)
        self.step_chips: dict[str, StepChip] = {}
        for i, (key, name) in enumerate(STEPS):
            if i:
                joint = QFrame()
                joint.setFixedSize(16, 2)
                joint.setStyleSheet(f"background: {theme.SECTION_EDGE}; border: none;")
                top.addWidget(joint, 0, Qt.AlignmentFlag.AlignVCenter)
            self.step_chips[key] = StepChip(i + 1, name, lambda k=key: self._go_to(self._page_of(k)))
            top.addWidget(self.step_chips[key])
        root.addWidget(head_bar)

        body = QHBoxLayout()
        body.setSpacing(0)
        self.pages = QStackedWidget()
        self.pages.setStyleSheet("QStackedWidget { background: transparent; }")
        self.questions_page = self._questions_page()
        self.pages.addWidget(self.questions_page)
        self.connect_page = self._places_page()
        self.pages.addWidget(self.connect_page)
        self.gear_page = QWidget()
        self.gear_page.setStyleSheet("background: transparent;")
        self.pages.addWidget(self.gear_page)
        body.addWidget(self.pages, 1)
        body.addWidget(_hairline(vertical=True))  # (0.8 flat) two panes split by one line
        side = QVBoxLayout()  # (Petal 12-23) You Get hugs what's in it
        side.addWidget(self._you_get())
        side.addStretch(1)
        body.addLayout(side, 1)
        # the body scrolls only where the screen is too short for it (a 768-high screen outside Windows)
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        holder.setLayout(body)
        body.setContentsMargins(0, 0, 0, 0)
        self.pages_scroll = QScrollArea()
        self.pages_scroll.setWidgetResizable(True)
        self.pages_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.pages_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pages_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.pages_scroll.viewport().setStyleSheet("background: transparent")
        self.pages_scroll.setWidget(holder)
        root.addWidget(self.pages_scroll, 1)

        foot_bar = QWidget()  # (0.8 flat) the foot bar over its hairline
        foot_bar.setObjectName("guideFoot")
        foot_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        foot_bar.setStyleSheet(f"#guideFoot {{ background: transparent; border: none;"
                               f" border-top: 1px solid {theme.PANE_LINE}; }}")
        buttons = QHBoxLayout(foot_bar)
        buttons.setContentsMargins(20, 12, 20, 12)
        buttons.setSpacing(12)
        # A first start asked about Pip's tour in a pop-up of its own, the fourth in a row (user 2026-11-28:
        # "Fold them"): it is a switch here instead, and the tour starts once the set-up is done.
        from sprigcast.app.live_stage import Switch

        self.tour_label = QLabel(tt("Tour with Pip after"))
        self.tour_label.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        self.tour = Switch()
        self.tour.setChecked(offer_tour)
        self.tour.setAccessibleName(tr("Tour with Pip after"))
        self.tour.setToolTip(tr("Pip shows you around and helps you make your first bloom"))
        for widget in (self.tour_label, self.tour):  # (name first, as the mockup)
            widget.setVisible(offer_tour)
            buttons.addWidget(widget)
        buttons.addStretch(1)
        self.skip = QPushButton(tt("Not now"))
        self.skip.setStyleSheet("QPushButton { border-radius: 18px; padding: 10px 24px; font-weight: 800; }"
                                + theme.CANCEL_COLORS)  # slate, like every Cancel
        self.skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip.clicked.connect(self._back_or_close)
        buttons.addWidget(self.skip)
        self.go = QPushButton(tt("Next"))
        # Green: "go and keep" (colour sheet), the pearl look; faded green until a pick is made
        self.go.setStyleSheet("QPushButton { border-radius: 18px; padding: 10px 26px; font-weight: 800; }"
                              + theme.SAVE_COLORS)
        self.go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.go.setDefault(True)
        self.go.clicked.connect(self._next)
        buttons.addWidget(self.go)
        root.addWidget(foot_bar)
        self._size_to_screen()
        self._changed()

    def _size_to_screen(self) -> None:
        """The same size for every step: SIZE, or what the screen has room for."""
        from sprigcast.app.card import screen_room

        w, h = self.SIZE
        room = screen_room(self)
        if room is not None and not room.isEmpty():
            w, h = min(w, room.width() - 8), min(h, room.height() - 8)
        if w < self.SIDE_BY_SIDE:
            self._pair.setDirection(QBoxLayout.Direction.TopToBottom)
            self._pair_line.hide()  # (one above the other: the bars split them)
        self.resize(w, h)
        # no taller than its tallest step needs at that width, so no card holds an empty patch
        self.layout().activate()
        holder = self.pages_scroll.widget()
        inner = self.pages_scroll.viewport().width()
        need = max(holder.layout().totalHeightForWidth(inner), holder.minimumSizeHint().height())
        chrome = h - self.pages_scroll.height()
        self.resize(w, min(h, need + chrome))
        # (user 12-27 size limits) laid out for this width once: never narrower than it opened
        self.setMinimumWidth(self.width())

    # Step 1: your show ----------------------------------------------------------------------------------

    def _questions_page(self) -> QWidget:
        """What you make (3 across), then Go Live or Record and Shape side by side."""
        from sprigcast.app.segmented import Segmented

        page = QWidget()
        page.setStyleSheet("background: transparent;")
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        make, box = _section("What do you make?")
        self.content: dict[str, Choice] = {}
        self._content_group = QButtonGroup(self)  # one pick (auto-exclusive would span every chip on the card)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for i, (key, label, icon_name) in enumerate(CONTENT):
            chip = self.content[key] = Choice(label, icon_name, key)
            self._content_group.addButton(chip)
            chip.toggled.connect(self._changed)
            grid.addWidget(chip, i // 3, i % 3)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        box.addLayout(grid, 1)
        box.addStretch(0)
        root.addWidget(make, 1)

        # side by side, one above the other where the window is narrow (their picks never squeeze)
        self._pair = pair = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        pair.setSpacing(0)
        how, box = _section("Go live or record", top_line=True)
        self.mode_pick = Segmented(list(MODES))
        self.modes = self.mode_pick.buttons
        self.mode_pick.picked.connect(lambda _v: self._changed())
        box.addWidget(self.mode_pick)
        pair.addWidget(how, 1)
        self._pair_line = _hairline(vertical=True)
        pair.addWidget(self._pair_line)
        shape, box = _section("Shape", top_line=True)
        self.shape_pick = Segmented([(k, label) for k, label, _i in SHAPES])
        self.shapes = self.shape_pick.buttons
        self.shape_pick.picked.connect(lambda _v: self._changed())
        box.addWidget(self.shape_pick)
        pair.addWidget(shape, 1)
        for pick in (self.mode_pick, self.shape_pick):
            pick.setSizePolicy(pick.sizePolicy().Policy.Expanding, pick.sizePolicy().Policy.Fixed)
        root.addLayout(pair)
        return page

    # Step 2: places -------------------------------------------------------------------------------------

    def _places_page(self) -> QWidget:
        """Every everyday place with its switch and sign-in or key; Show All Places adds the rest."""
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        self.places_box, box = _section("Where do you go live?", margins=(0, 0, 0, 12))
        self._place_list = QVBoxLayout()
        self._place_list.setSpacing(0)
        box.addLayout(self._place_list)
        self.place_rows: dict[str, PlaceRow] = {}
        self.places: dict[str, object] = {}  # place -> its switch
        for key in PLACES:
            self._add_place(key)
        self.show_all = QPushButton("  " + tt("Show all places"))
        self.show_all.setIcon(icons.icon("plus", theme.LABEL, 14))
        self.show_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_all.setToolTip(tr("Every place SprigCast can go live on"))
        self.show_all.setStyleSheet(  # (Petal set 4) a quiet line, not a box
            f"QPushButton {{ background: transparent; color: {theme.LABEL}; border: none; border-radius: 13px;"
            " padding: 6px 14px; font-weight: 700; }"
            f"QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; background: {theme.SELECT_BG}; }}")
        self.show_all.clicked.connect(self._show_all_places)
        box.addSpacing(12)
        box.addWidget(self.show_all, 0, Qt.AlignmentFlag.AlignHCenter)
        box.addStretch(1)
        root.addWidget(self.places_box, 1)
        return page

    def _add_place(self, key: str) -> None:
        row = self.place_rows[key] = PlaceRow(key, self._connectable(key))
        self.places[key] = row.switch
        row.switch.toggled.connect(lambda on, k=key: self._place_toggled(k, on))
        row.key_box.textChanged.connect(lambda _t: self._changed())
        row.connect_button.clicked.connect(lambda _=False, k=key: self._connect(k))
        row.show_account(self._account(key))
        self._place_list.addWidget(row)

    def _show_all_places(self) -> None:
        from sprigcast.output.stream import all_services

        for key, _label in all_services():
            if key not in self.place_rows:
                self._add_place(key)
        self.show_all.hide()

    @property
    def connect_rows(self) -> dict[str, PlaceRow]:
        """The places switched on, in the order they're listed."""
        return {k: r for k, r in self.place_rows.items() if r.switch.isChecked()}

    # Step 3: equipment ----------------------------------------------------------------------------------

    def _fill_gear_page(self) -> None:
        """Lists the devices once, the first time this step opens (Look Again lists them afresh)."""
        from sprigcast.app.starter import BOX_HEIGHT, combo_style

        self.found = self._list_gear()
        style = combo_style()
        page = QVBoxLayout(self.gear_page)
        page.setContentsMargins(0, 0, 0, 0)
        frame, box = _section("Equipment", margins=(0, 0, 0, 12))
        self.look_again = QPushButton(tt("Look again"))
        self.look_again.setIcon(QIcon(icons.pixmap("reload", "#0b2236", 16)))
        self.look_again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.look_again.setToolTip(tr("Plugged something in? List the devices again."))
        from sprigcast.app.card import BAR_BUTTON

        self.look_again.setStyleSheet("QPushButton { border-radius: 15px; padding: 5px 16px; font-weight: 800; }"
                                      + theme.APPLY_COLORS + BAR_BUTTON)  # (0.8 flat) it rides in the bar
        self.look_again.clicked.connect(self._look_again)
        frame.head.addWidget(self.look_again)
        self._device_rows: dict[str, tuple[QFrame, QComboBox, QLabel, QLabel]] = {}

        def device(key: str, icon_name: str, text: str) -> QComboBox:
            row = QFrame()
            row.setObjectName("gearRow")
            row.setStyleSheet(_row_style("gearRow"))
            line = QHBoxLayout(row)
            line.setContentsMargins(20, 8, 20, 8)  # (Petal 12-23) as tall as a Places row
            line.setSpacing(12)
            mark = QLabel()
            mark.setFixedSize(36, 36)
            line_mark(mark, icon_name, 26)  # (user 12-26) plain line icons
            mark.setStyleSheet("background: transparent;")
            line.addWidget(mark)
            words = QVBoxLayout()
            words.setSpacing(1)
            words.addWidget(_plain(QLabel(tt(text)), theme.TEXT_BRIGHT, 700))
            role = _plain(QLabel(), theme.MUTED)
            role.setWordWrap(True)
            words.addWidget(role)
            line.addLayout(words, 1)
            count = QLabel()
            count.setStyleSheet(f"QLabel {{ background: {theme.FIELD}; color: {theme.LABEL}; border: 1px solid "
                                f"{theme.FIELD_EDGE}; border-radius: 10px; padding: 3px 10px; font-weight: 700; }}")
            line.addWidget(count, 0, Qt.AlignmentFlag.AlignVCenter)
            pick = QComboBox()
            pick.setStyleSheet(style)
            pick.setFixedHeight(BOX_HEIGHT)
            pick.setMinimumWidth(150)
            pick.setMaximumWidth(300)
            pick.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
            pick.setCursor(Qt.CursorShape.PointingHandCursor)
            pick.setAccessibleName(tr(text))
            pick.currentIndexChanged.connect(lambda _i: self._refresh_setup())
            line.addWidget(pick, 0, Qt.AlignmentFlag.AlignVCenter)
            box.addWidget(row)
            self._device_rows[key] = (row, pick, count, role)
            return pick

        self.camera_pick = device("camera", "camera", "Camera")
        self.capture_pick = device("capture", "capturecard", "Capture Card")
        self.mic_pick = device("mic", "mic", "Mic")
        note = _plain(QLabel(tr("Change your camera and capture card any time in Build, and your mic in Sound.")),
                      theme.MUTED)
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        note.setContentsMargins(20, 0, 20, 0)
        box.addWidget(note)
        page.addWidget(frame)
        page.addStretch(1)  # (Petal 12-23) the card hugs its rows
        self._fill_devices()

    def _fill_devices(self) -> None:
        """The pickers from what was found, keeping what was picked where it's still there."""
        from sprigcast.sources.audio import device_label
        from sprigcast.sources.camera import is_capture_card

        gear = self.found or Gear()
        cards = [c for c in gear.cameras if is_capture_card(c.name)]
        webcams = [c for c in gear.cameras if c not in cards]
        mics = [m for m in gear.mics if not is_capture_card(m)]

        def refill(pick: QComboBox, first: tuple[str, object], items: list[tuple[str, object]],
                   last: tuple[str, object] | None = None, default: int = 0) -> None:
            before = pick.currentText()
            pick.blockSignals(True)
            pick.clear()
            pick.addItem(tr(first[0]), first[1])
            for text, data in items:
                pick.addItem(text, data)
            if last is not None:
                pick.addItem(tr(last[0]), last[1])
            at = pick.findText(before) if before else -1
            pick.setCurrentIndex(at if at >= 0 else min(default, pick.count() - 1))
            pick.blockSignals(False)

        refill(self.camera_pick, ("No camera", None), [(c.name, c) for c in webcams], default=1 if webcams else 0)
        refill(self.capture_pick, ("Not now", None), [(c.name, c) for c in cards], default=1 if cards else 0)
        refill(self.mic_pick, ("Default mic", "default"), [(device_label(m), m) for m in mics], ("No mic", None))

        def found(n: int) -> str:
            return tt("None found") if n == 0 else tt("1 found") if n == 1 else tt("{n} found", n=n)

        self._device_rows["camera"][2].setText(found(len(webcams)))
        self._device_rows["mic"][2].setText(found(len(mics)))
        self._device_rows["capture"][2].setText(found(len(cards)))
        self._refresh_setup()

    def _look_again(self) -> None:
        self.found = self._list_gear()
        self._fill_devices()

    def gear(self) -> GearPicks:
        if self.found is None:
            return GearPicks()
        card_row = self._device_rows["capture"][0]
        return GearPicks(camera=self.camera_pick.currentData(),
                         capture=self.capture_pick.currentData() if not card_row.isHidden() else None,
                         mic=self.mic_pick.currentData())

    # You Get --------------------------------------------------------------------------------------------

    def _you_get(self) -> QFrame:
        frame, box = _section("You get")
        frame.setMinimumWidth(330)  # (room for 3 pictures) what's in it never moves the step's edge
        self.you_get_title = frame.head.itemAt(0).widget()
        self.bloom_tiles = QGridLayout()
        self.bloom_tiles.setHorizontalSpacing(12)
        self.bloom_tiles.setVerticalSpacing(10)
        for column in range(3):
            self.bloom_tiles.setColumnStretch(column, 1)
        box.addLayout(self.bloom_tiles)
        self.colour_key = QLabel()
        self.colour_key.setWordWrap(True)
        self.colour_key.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        box.addWidget(self.colour_key)
        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        box.addWidget(rule)
        self.setup_lines = QVBoxLayout()
        self.setup_lines.setSpacing(10)
        box.addLayout(self.setup_lines)
        # until a show and Go Live or Record are picked: Pip's welcome and what shows here, never a guess
        self.waiting = QWidget()
        self.waiting.setStyleSheet("background: transparent;")
        wait = QVBoxLayout(self.waiting)
        wait.setContentsMargins(0, 24, 0, 0)
        wait.setSpacing(12)
        try:
            from sprigcast.app.empty import ArtPicture

            wait.addWidget(ArtPicture("welcome", 150), 0, Qt.AlignmentFlag.AlignHCenter)
        except Exception:  # noqa: BLE001 (art is a nicety)
            pass
        note = _plain(QLabel(tr("Pick what you make and how it goes out, and the blooms you get show here.")),
                      theme.LABEL, 600)
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        wait.addWidget(note)
        box.addWidget(self.waiting)
        self._rule = rule
        return frame

    def _refresh_setup(self) -> None:
        """The pictures, colour key and lines from the answers so far, and what each device does in the blooms."""
        if not hasattr(self, "bloom_tiles"):
            return
        answers = self.answers()
        blooms, names = plan_blooms(answers)
        shown = {b: tt(names.get(b, b)) for b in blooms}
        if hasattr(self, "_device_rows"):
            self._device_roles(answers, blooms, shown)
        waiting = self._picked(self.content) is None or self._mode() is None
        self.waiting.setVisible(waiting)
        self._rule.setVisible(not waiting)
        if waiting:
            blooms = []

        def drop(widget: QWidget | None) -> None:  # gone at once (deleteLater waits for the event loop)
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        while self.bloom_tiles.count():
            drop(self.bloom_tiles.takeAt(0).widget())
        tiles = [BloomTile(b, shown[b], answers) for b in blooms]
        if tiles and len(tiles) % 3:  # (no empty gaps) the last row closes with where more go
            tiles.append(BloomTile(None, tt("Add more later"), answers))
        for i, tile in enumerate(tiles):
            self.bloom_tiles.addWidget(tile, i // 3, i % 3)
        seen = []
        for tile in tiles:
            for piece in tile.pieces():
                word = KEY_WORDS.get(piece, piece)
                if word not in [w for w, _c in seen]:
                    seen.append((word, BloomTile.COLOURS.get(piece, theme.ACCENT)))
        order = list(dict.fromkeys(KEY_WORDS.values()))
        seen.sort(key=lambda item: order.index(item[0]) if item[0] in order else len(order))
        self.colour_key.setText("&nbsp;&nbsp;&nbsp; ".join(
            f"<span style='color:{c}'>■</span>&nbsp;{tr(w).replace(' ', '&nbsp;')}" for w, c in seen))
        self.colour_key.setVisible(bool(seen))
        while self.setup_lines.count():
            item = self.setup_lines.takeAt(0)
            if item.layout() is not None:
                while item.layout().count():
                    drop(item.layout().takeAt(0).widget())
        for icon_name, text in ([] if waiting else plan_details(answers)):
            row = QHBoxLayout()
            row.setSpacing(10)
            mark = QLabel()
            mark.setFixedSize(24, 24)
            line_mark(mark, icon_name, 18)
            mark.setStyleSheet("background: transparent;")
            row.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
            line = _plain(QLabel(text), theme.TEXT, 600)
            line.setWordWrap(True)
            row.addWidget(line, 1)
            self.setup_lines.addLayout(row)

    def _device_roles(self, answers: Answers, blooms: list[str], shown: dict[str, str]) -> None:
        from sprigcast.app.starter_templates import layout_for

        has_camera = self.camera_pick.currentData() is not None
        game = [shown[b] for b in blooms if layout_for(b, answers.content).fill == "game"]
        # a capture card only when one is plugged in and the show has a game bloom for it (a podcast has none)
        self._device_rows["capture"][0].setVisible(self.capture_pick.count() > 1 and bool(game))
        card = self.capture_pick.currentData() is not None and not self._device_rows["capture"][0].isHidden()
        full = [shown[b] for b in blooms if layout_for(b, answers.content).fill == "camera"]
        side = [shown[b] for b in blooms if layout_for(b, answers.content).fill in ("game", "duo")]
        if has_camera:
            words = []
            if full:
                words.append(tr("Fills {blooms}", blooms=", ".join(full)))
            if side:
                words.append(tr("framed in {blooms}", blooms=", ".join(side)))
            camera_role = "; ".join(words) or tr("Ready for any bloom")
            camera_role = camera_role[:1].upper() + camera_role[1:]
        else:
            camera_role = tr("A \"Your Camera\" spot waits in the Webcam sprig")
        self._device_rows["camera"][3].setText(camera_role)
        mic = self.mic_pick.currentData()
        self._device_rows["mic"][3].setText(tr("Your voice, in every bloom") if mic is not None
                                            else tr("No voice: add a mic any time in Sound"))
        self._device_rows["capture"][3].setText(
            tr("Fills {blooms}, with its sound", blooms=", ".join(game)) if card and game
            else tr("Your console, with its sound") if card else tr("Not used: the screen is shown instead"))

    # Moving between steps -------------------------------------------------------------------------------

    def _page_of(self, key: str) -> QWidget:
        return {"show": self.questions_page, "places": self.connect_page, "gear": self.gear_page}[key]

    def _steps(self) -> list[QWidget]:
        steps = [self.questions_page]
        if self._mode() != "record":
            steps.append(self.connect_page)  # every place: Connect where it can, its key where it can't
        return steps + [self.gear_page]

    def _go_to(self, page: QWidget) -> None:
        if page is self.gear_page and self.found is None:
            self._fill_gear_page()
        self.pages.setCurrentWidget(page)
        self._changed()

    def _next(self) -> None:
        steps = self._steps()
        here = self.pages.currentWidget()
        if here is self.gear_page:
            self.accept()
            return
        self._go_to(steps[steps.index(here) + 1])

    def _back_or_close(self) -> None:
        steps = self._steps()
        here = self.pages.currentWidget()
        if here is self.questions_page:
            self.reject()
            return
        self._go_to(steps[steps.index(here) - 1])

    # Signing in -----------------------------------------------------------------------------------------

    def _connectable(self, key: str) -> bool:
        if key == "twitch":
            return self._connect_twitch is not None
        return self._sign_in is not None and self._can_sign_in(key)

    def _account(self, key: str) -> str:
        if key == "twitch":
            return (self.twitch[0] if self.twitch else self._twitch_account()) or ""
        return getattr(self.fetched.get(key), "account", "") or ""

    def _connect(self, key: str) -> None:
        """Only ever from a Connect press: the sign-in opens then, never by itself."""
        if key == "twitch":
            result = self._connect_twitch(self) if self._connect_twitch is not None else None
            if result:
                self.twitch = result
        elif self._sign_in is not None:
            fetched = self._sign_in(key, self)
            if fetched is not None:
                self.fetched[key] = fetched
        self.place_rows[key].show_account(self._account(key))
        self._changed()

    # Picks -----------------------------------------------------------------------------------------------

    def _picked(self, chips: dict[str, Choice]) -> str | None:
        return next((k for k, c in chips.items() if c.isChecked()), None)

    def _mode(self) -> str | None:
        return self.mode_pick.value()

    def _changed(self) -> None:
        if not hasattr(self, "go"):
            return
        here = self.pages.currentWidget()
        steps = self._steps()
        show = self._picked(self.content)
        shape = SHAPE_FOR.get(show)
        if shape and self.shape_pick.value() is None:
            self.shape_pick.set_value(shape)  # a sensible shape for the show while none is picked
        ready = show is not None and self.shape_pick.value() is not None and self._mode() is not None
        if here is self.gear_page:
            self.go.setText(tt("Get started"))
        elif here is self.connect_page:
            done = any(r.account or r.pasted()[0] for r in self.connect_rows.values())
            self.go.setText(tt("Next") if done else tt("Skip"))
        else:
            self.go.setText(tt("Next"))
        self.go.setAccessibleName(self.go.text())
        self.go.setEnabled(ready or here is not self.questions_page)
        self.skip.setText(tt("Not now") if here is self.questions_page else tt("Back"))
        at = steps.index(here) if here in steps else 0
        for key, chip in self.step_chips.items():
            page = self._page_of(key)
            if page not in steps:
                chip.set_state("skipped")
            elif page is here:
                chip.set_state("now")
            else:
                chip.set_state("done" if steps.index(page) < at else "next")
        self.you_get_title.setText(tt("Your setup") if here is self.gear_page else tt("You get"))
        self._refresh_setup()

    def _place_toggled(self, key: str, on: bool) -> None:
        """Switching a place on only picks it: signing in waits for its Connect."""
        # (user 2026-12-04 "the where do you go live selections, should actually mean something") a phone-shaped
        # place (TikTok) gets its own portrait canvas: Landscape becomes Both, so the landscape places keep theirs
        if on and SERVICES[key].canvas == "vertical" and self.shape_pick.value() in (None, "horizontal"):
            self.shape_pick.set_value("both")
        self._changed()

    def pasted_keys(self) -> dict[str, tuple[str, str]]:
        """Stream keys (and servers) typed on the Places step: service -> (key, server), only those typed."""
        if self._mode() not in ("live", "both"):
            return {}
        return {key: row.pasted() for key, row in self.connect_rows.items() if row.pasted()[0]}

    def answers(self) -> Answers:
        mode = self._mode()
        live = mode in ("live", "both")
        return Answers(content=self._picked(self.content) or "other", live=live, record=mode in ("record", "both"),
                       shape=self.shape_pick.value() or "horizontal",
                       places=list(self.connect_rows) if live else [],
                       tour=self.tour.isChecked() and not self.tour.isHidden())

    # Drag by any empty spot ------------------------------------------------------------------------------

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag = None
        super().mouseReleaseEvent(event)
