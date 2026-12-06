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
PLACES = ("twitch", "youtube", "kick", "tiktok", "facebook")  # output/stream.py TOP_SERVICES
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

    sounds = [t.name for t in sound_types() if t.key in plan_sound(answers)]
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

class Choice(QPushButton):
    """A rounded chip with a line icon and a word; picked: green edge and fill."""

    def __init__(self, text: str, icon_name: str, key: str):
        super().__init__(tt(text))  # Title Case, like every V1 button
        self.key = key
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIcon(badge_icon(icon_name, HUES.get(key, theme.ACCENT), 24))
        self.setIconSize(QSize(24, 24))
        # (user 2026-12-04 "the buttons here need some love") the pearl button; picked wears the colour sheet's
        # "where you are" (silver in Dark, charcoal in Light) with its icon in the same ink
        pick = theme.PICK_FILL
        self.setStyleSheet(
            theme.button_style(18, "5px 16px 5px 6px", extra="text-align: left; min-height: 24px;")
            + f"QPushButton:checked {{ background: {theme.pearl_fill(pick)}; color: {theme.PICK_TEXT};"
            f" border: 1px solid {theme.shade(pick, -0.3)}; font-weight: 800; }}"
            f"QPushButton:checked:hover {{ background: {theme.pearl_fill(theme.mix(pick, '#ffffff', 0.08))}; }}")


class PlaceCard(QPushButton):
    """A destination: the platform's logo, the service name and one short state line. Tap to pick it."""

    HEIGHT = 58

    def __init__(self, key: str):
        super().__init__()
        self.key = key
        self.note = ""
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(tr(SERVICES[key].label))
        self.setStyleSheet(f"QPushButton {{ background: transparent; border: none; padding: 0;"
                           f" min-height: {self.HEIGHT}px; max-height: {self.HEIGHT}px; }}")

    def sizeHint(self) -> QSize:
        return QSize(220, self.HEIGHT)

    def set_note(self, text: str) -> None:
        self.note = text
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()
        brand = BRAND.get(self.key, theme.ACCENT)
        hover = self.underMouse()
        # (user 2026-12-04 "looks dead") picked: a soft tint of the platform's own colour inside its colour's edge;
        # otherwise the raised button fill, the brand's edge on hover
        if on:
            fill, edge = theme.mix(theme.BUTTON_FILL, brand, 0.22), brand
        else:
            fill = theme.mix(theme.BUTTON_FILL, "#ffffff", 0.05) if hover else theme.BUTTON_FILL
            edge = brand if hover else theme.BUTTON_RIM
        p.setPen(QPen(QColor(edge), 2 if on else 1.2))
        p.setBrush(QColor(fill))
        p.drawRoundedRect(r, 18, 18)
        p.drawPixmap(QRectF(r.left() + 14, r.center().y() - 12, 24, 24).toRect(),
                     platform_logos.tile(self.key, 24, ratio=max(2.0, self.devicePixelRatioF())))
        font = p.font()
        font.setWeight(font.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT if on else theme.TEXT))
        text_left = r.left() + 50
        if self.note:
            p.drawText(QRectF(text_left, r.top() + 9, r.width() - 80, 20), Qt.AlignmentFlag.AlignVCenter,
                       tr(SERVICES[self.key].label))
            font.setWeight(font.Weight.Normal)
            font.setPixelSize(max(10, font.pixelSize() - 1) if font.pixelSize() > 0 else 11)
            p.setFont(font)
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(text_left, r.top() + 28, r.width() - 80, 18), Qt.AlignmentFlag.AlignVCenter, tr(self.note))
        else:
            p.drawText(QRectF(text_left, r.top(), r.width() - 80, r.height()), Qt.AlignmentFlag.AlignVCenter,
                       tr(SERVICES[self.key].label))
        if on:  # a tick on the right
            pen = QPen(QColor(theme.ACCENT), 2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            x, y = r.right() - 30, r.center().y()
            p.drawLine(QRectF(x, y, 0, 0).topLeft(), QRectF(x + 4, y + 4, 0, 0).topLeft())
            p.drawLine(QRectF(x + 4, y + 4, 0, 0).topLeft(), QRectF(x + 12, y - 5, 0, 0).topLeft())
        p.end()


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


class ConnectRow(QFrame):
    """One place on the Stream Keys step: its logo and name, Connect where it can sign in (a tick once it has),
    and a box for its stream key, plus its server only where that differs per streamer.

    (user 2026-12-04 "during getting started what about stream keys and stream url?") Keys go in here, so the first
    stream needs no trip to Settings; a server that's the same for everyone is filled in already."""

    def __init__(self, key: str, can_connect: bool = True):
        super().__init__()
        from sprigcast.app.starter import BOX_HEIGHT

        self.key = key
        service = SERVICES[key]
        self.setObjectName("connectRow")
        self.setStyleSheet(f"#connectRow {{ background: {theme.CARD}; border: 1px solid {theme.EDGE_STRONG};"
                           " border-radius: 18px; }")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 12, 14, 14)
        outer.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(14)
        logo = QLabel()
        logo.setFixedSize(28, 28)
        logo.setPixmap(platform_logos.tile(key, 28, ratio=max(2.0, self.devicePixelRatioF())))
        logo.setStyleSheet("background: transparent;")
        row.addWidget(logo)
        words = QVBoxLayout()
        words.setSpacing(2)
        name = QLabel(tr(service.label))
        name.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        words.addWidget(name)
        self.state = QLabel()
        self.state.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        words.addWidget(self.state)
        row.addLayout(words, 1)
        self.tick = QLabel()
        self.tick.setPixmap(_tick(20))
        self.tick.setStyleSheet("background: transparent;")
        row.addWidget(self.tick)
        self.chip = QLabel()  # connected: a green chip with the account, as in Settings
        row.addWidget(self.chip)
        self.connect_button = QPushButton(tt("Connect"))
        # (user 2026-12-04 "make sure the connect and eye button are color coded properly") as in Settings: the red
        # Connect means not connected yet, and once connected a green chip with the account takes its place
        self.connect_button.setStyleSheet(theme.REMOVE_PILL)
        self.connect_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.connect_button.setVisible(can_connect)
        self.can_connect = can_connect
        row.addWidget(self.connect_button)
        outer.addLayout(row)
        # the key (and a server only where each streamer's differs), hidden once signed in fills them in
        self.fields = QWidget()
        self.fields.setStyleSheet("background: transparent;")
        form = QVBoxLayout(self.fields)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        self.server_box: QLineEdit | None = None
        if not (service.server or service.default_server):
            self.server_box = QLineEdit()
            self.server_box.setPlaceholderText(tr("Server URL (rtmp://...)"))
            self.server_box.setAccessibleName(tr("{place} server URL", place=tr(service.label)))
            self.server_box.setStyleSheet(_field_style())
            self.server_box.setFixedHeight(BOX_HEIGHT)
            form.addWidget(self.server_box)
        line = QHBoxLayout()
        line.setSpacing(8)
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
        self.help.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        form.addWidget(self.help)
        outer.addWidget(self.fields)
        self.key_box.textChanged.connect(lambda _t: self._show_state())
        self.show_account("")

    def _reveal(self, on: bool) -> None:
        self.key_box.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password)
        word = tr("Hide the key") if on else tr("Show the key")
        self.show_key.setToolTip(word)
        self.show_key.setAccessibleName(word)
        self.show_key.setIcon(QIcon(icons.pixmap("eye-off" if on else "eye", "#ffffff", 16)))

    def show_account(self, account: str) -> None:
        from sprigcast.app.stream_dialog import CONNECTED_CHIP

        self.account = account
        self.connect_button.setVisible(self.can_connect and not account)
        self.fields.setVisible(not account)
        self.chip.setText(f"✓  {account}")
        self.chip.setStyleSheet(CONNECTED_CHIP)
        self.chip.setVisible(bool(account))
        self._show_state()

    def _show_state(self) -> None:
        self.tick.setVisible(not self.account and bool(self.key_box.text().strip()))
        self.state.setVisible(not self.account)
        if self.account:
            text = ""
        elif self.key_box.text().strip():
            text = tr("Key added")
        elif self.can_connect:
            text = tr("Connect, or paste your key")
        else:
            text = tr("Paste your key")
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
    """A little picture of a bloom Get started makes: what fills it and where its sprigs sit, with its name."""

    SHOT_H = 54
    COLOURS = {"Webcam": "#2aa596", "Guest": "#5d7a70", "Chat Box": "#3d7fd6", "Alerts": "#e8702e",
               "Socials Bar": "#8a55d6", "Lower Third": "#e09a2a", "Now Playing": "#c75b39",
               "Scoreboard": "#5560e8", "Topic Bar": "#e09a2a"}

    def __init__(self, bloom: str, shown: str, answers: Answers):
        super().__init__()
        from sprigcast.app.starter_templates import preview_boxes, layout_for

        self.shown = shown
        self.fill, self.boxes = preview_boxes(bloom, answers.content, answers.live, answers.places or None)
        if layout_for(bloom, answers.content).fill == "duo":
            self.fill = "duo"
        self.setToolTip(tr("{bloom}: {parts}", bloom=shown,
                           parts=", ".join(tr(p) for p, _b in self.boxes) or tr("title and sloth")))
        self.setFixedSize(round(self.SHOT_H * 16 / 9) + 14, self.SHOT_H + 26)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = min(self.width(), self.SHOT_H * 16 / 9)
        shot = QRectF((self.width() - w) / 2, 0.5, w, self.SHOT_H - 1)
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        p.setBrush(QColor("#16241d"))
        p.drawRoundedRect(shot, 7, 7)
        p.save()
        p.setClipRect(shot.adjusted(1, 1, -1, -1))
        if self.fill in ("camera", "game"):
            p.fillRect(shot, QColor("#3a6b5f" if self.fill == "camera" else "#34497a"))
            mark = icons.pixmap("camera" if self.fill == "camera" else "gamepad", "#ffffff", 16)
            p.setOpacity(0.55)
            p.drawPixmap(QPointF(shot.center().x() - 8, shot.center().y() - 8), mark)
            p.setOpacity(1.0)
        elif self.fill == "title":
            p.fillRect(QRectF(shot.left() + w * 0.08, shot.top() + shot.height() * 0.44, w * 0.4, 4),
                       QColor("#ffffff"))
            p.setBrush(QColor("#9c7a5b"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(shot.left() + w * 0.72, shot.top() + shot.height() * 0.5, w * 0.16, w * 0.16))
        for piece, (x, y, bw, bh) in self.boxes:
            r = QRectF(shot.left() + x * w, shot.top() + y * shot.height(), bw * w, bh * shot.height())
            colour = QColor(self.COLOURS.get(piece, theme.ACCENT))
            p.setPen(QPen(colour.lighter(130), 1))
            colour.setAlpha(215)
            p.setBrush(colour)
            p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 2, 2)
        p.restore()
        p.setPen(QColor(theme.TEXT))
        font = p.font()
        font.setWeight(font.Weight.DemiBold)
        p.setFont(font)
        p.drawText(QRectF(0, self.SHOT_H + 4, self.width(), 20), Qt.AlignmentFlag.AlignHCenter,
                   p.fontMetrics().elidedText(self.shown, Qt.TextElideMode.ElideRight, self.width()))


def _section(title: str, icon_name: str = "", hue: str = "") -> tuple[QFrame, QVBoxLayout]:
    """A question's own card (card.section), its title led by a small icon in the app's accent."""
    from sprigcast.app import card as cards

    frame, box = cards.section("", spacing=10)
    box.setContentsMargins(16, 12, 16, 14)
    head = QHBoxLayout()
    head.setSpacing(8)
    if icon_name:
        mark = QLabel()
        try:
            mark.setPixmap(badge_icon(icon_name, hue or theme.ACCENT, 26).pixmap(QSize(26, 26)))
        except Exception:  # noqa: BLE001 (an unknown icon name: the title alone)
            mark = None
        if mark is not None:
            mark.setStyleSheet("background: transparent;")
            head.addWidget(mark)
    head.addWidget(cards.section_title(title))
    head.addStretch(1)
    box.addLayout(head)
    return frame, box


class GettingStartedDialog(QDialog):
    """The questions, Connect your places (going live only), then your gear. `answers()` and `gear()` after exec();
    `twitch` holds (account, stream key) if Twitch was signed in."""

    def paintEvent(self, event) -> None:  # noqa: N802
        theme.paint_card_shadow(self, self._card)

    def __init__(self, parent: QWidget | None = None,
                 twitch_account: Callable[[], str | None] | None = None,
                 connect_twitch: Callable[[QWidget], tuple[str, str | None] | None] | None = None,
                 list_gear: Callable[[], Gear] | None = None,
                 can_sign_in: Callable[[str], bool] | None = None,
                 sign_in: Callable[[str, QWidget], object] | None = None, offer_tour: bool = False):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(tt("Get started"))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumWidth(720)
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
        outer.setContentsMargins(20, 14, 20, 26)  # room for the shadow
        card = QFrame()
        card.setObjectName("guideCard")
        card.setStyleSheet(f"#guideCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                           " border-radius: 24px; }")
        self._card = card  # its shadow: drawn once per size, under it (paintEvent, theme.paint_card_shadow)
        outer.addWidget(card)
        root = QVBoxLayout(card)
        root.setContentsMargins(30, 26, 30, 24)
        root.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(18)
        words = QVBoxLayout()
        words.setSpacing(6)
        self.title = QLabel(tr("Let's get you growing"))
        font = self.title.font()
        font.setPixelSize(22)
        font.setWeight(font.Weight.ExtraBold)  # the V1 titles' weight
        self.title.setFont(font)
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        words.addWidget(self.title)
        self.intro = QLabel(tr("A few taps and SprigCast sets itself up for you. Change anything later."))
        self.intro.setWordWrap(True)
        self.intro.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        words.addWidget(self.intro)
        self.step = QLabel(tr("1 of 2"))
        self.step.setStyleSheet(f"color: {theme.LABEL}; font-size: 10pt; font-weight: 700; background: transparent;")
        words.addWidget(self.step)
        words.addStretch(1)
        top.addLayout(words, 1)
        try:
            from sprigcast.app.empty import ArtPicture

            self.art = ArtPicture("welcome", 120)
            top.addWidget(self.art, 0, Qt.AlignmentFlag.AlignTop)
        except Exception:  # noqa: BLE001 (art is a nicety)
            self.art = None
        root.addLayout(top)
        root.addSpacing(6)

        self.pages = QStackedWidget()
        self.pages.setStyleSheet("QStackedWidget { background: transparent; }")
        self.questions_page = self._questions_page()
        self.pages.addWidget(self.questions_page)
        self.connect_page = QWidget()
        self.connect_page.setStyleSheet("background: transparent;")
        self._connect_list = QVBoxLayout(self.connect_page)
        self._connect_list.setContentsMargins(0, 0, 0, 0)
        self._connect_list.setSpacing(10)
        self.connect_rows: dict[str, ConnectRow] = {}
        self.pages.addWidget(self.connect_page)
        self.gear_page = QWidget()
        self.gear_page.setStyleSheet("background: transparent;")
        self.pages.addWidget(self.gear_page)
        # The steps scroll only where the screen is too short for the tallest one (745 px with every row: more
        # than a 768-high screen has free outside Windows, where SprigCast doesn't draw itself smaller).
        self.pages_scroll = QScrollArea()
        self.pages_scroll.setWidgetResizable(True)
        self.pages_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.pages_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pages_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.pages_scroll.viewport().setStyleSheet("background: transparent")
        self.pages_scroll.setWidget(self.pages)
        root.addWidget(self.pages_scroll)

        root.addSpacing(10)
        buttons = QHBoxLayout()
        self.skip = QPushButton(tt("Not now"))
        self.skip.setStyleSheet(theme.SMALL_PILL_STYLE + theme.CANCEL_COLORS)  # slate, like every Cancel
        self.skip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.skip.clicked.connect(self._back_or_close)
        buttons.addWidget(self.skip)
        buttons.addStretch(1)
        # A first start asked about Pip's tour in a pop-up of its own, the fourth in a row (user 2026-11-28:
        # "Fold them"): it is a switch here instead, and the tour starts once the set-up is done.
        from sprigcast.app.live_stage import Switch

        self.tour = Switch()
        self.tour.setChecked(offer_tour)
        self.tour.setAccessibleName(tr("Tour with Pip after"))
        self.tour.setToolTip(tr("Pip shows you around and helps you make your first bloom"))
        self.tour_label = QLabel(tt("Tour with Pip after"))
        self.tour_label.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        for widget in (self.tour, self.tour_label):
            widget.setVisible(offer_tour)
            buttons.addWidget(widget)
        buttons.addSpacing(10 if offer_tour else 0)
        self.go = QPushButton(tt("Next  →"))
        # Green: "go and keep" (colour sheet), the pearl look; faded green until a pick is made
        self.go.setStyleSheet("QPushButton { border-radius: 18px; padding: 10px 22px; font-weight: 800; }"
                              + theme.SAVE_COLORS)
        self.go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.go.setDefault(True)
        self.go.clicked.connect(self._next)
        buttons.addWidget(self.go)
        root.addLayout(buttons)
        self._changed()

    # Step 1: the questions ------------------------------------------------------------------------------

    def _questions_page(self) -> QWidget:
        """(user 2026-12-04 "break up the sections so that they dont look like one flat card") each question is its
        own titled section card (card.section), with an icon by its title; the two short ones share a row."""
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        make, box = _section("What do you make?", "heart", "#e8702e")
        self.content: dict[str, Choice] = {}
        self._content_group = QButtonGroup(self)  # one pick (auto-exclusive would span every chip on the card)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        for i, (key, label, icon_name) in enumerate(CONTENT):
            chip = self.content[key] = Choice(label, icon_name, key)
            self._content_group.addButton(chip)
            chip.toggled.connect(self._changed)
            grid.addWidget(chip, i // 5, i % 5)
        for column in range(5):
            grid.setColumnStretch(column, 1)
        box.addLayout(grid)
        # what this pick sets up, so the choice means something you can see
        self.plan_note = QLabel()
        self.plan_note.setWordWrap(True)
        self.plan_note.setStyleSheet(f"color: {theme.LABEL}; background: transparent; padding-top: 2px;")
        self.plan_note.setText(tr("Pick one to see the blooms and sounds you get."))
        # room for its two lines from the start: the pop-up never grows on the first pick
        self.plan_note.setMinimumHeight(self.plan_note.fontMetrics().lineSpacing() * 2 + 4)
        self.plan_note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        box.addWidget(self.plan_note)
        root.addWidget(make)

        pair = QHBoxLayout()
        pair.setSpacing(12)
        how, box = _section("Go live, record, or both?", "broadcast", "#2fae6b")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.live = Choice("Go live", "broadcast", "live")
        self.record = Choice("Record", "record", "record")
        for chip in (self.live, self.record):
            chip.toggled.connect(self._changed)
            row.addWidget(chip)
        row.addStretch(1)
        box.addLayout(row)
        pair.addWidget(how, 1)

        shape, box = _section("Shape", "landscape", "#3d7fd6")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.shapes: dict[str, Choice] = {}
        self._shape_group = QButtonGroup(self)
        for key, label, icon_name in SHAPES:
            chip = self.shapes[key] = Choice(label, icon_name, key)
            self._shape_group.addButton(chip)
            chip.toggled.connect(self._changed)
            row.addWidget(chip)
        row.addStretch(1)
        box.addLayout(row)
        pair.addWidget(shape, 1)
        root.addLayout(pair)

        self.places_box, places = _section("Where do you go live?", "globe", "#8a55d6")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self.places: dict[str, PlaceCard] = {}
        for i, key in enumerate(PLACES):
            place = self.places[key] = PlaceCard(key)
            place.toggled.connect(lambda on, k=key: self._place_toggled(k, on))
            grid.addWidget(place, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        places.addLayout(grid)
        root.addWidget(self.places_box)
        self._dim_places(True)  # there from the start, faded until Go live is picked (see _changed)
        root.addStretch(1)
        return page

    # Step 2: your gear ----------------------------------------------------------------------------------

    def _fill_gear_page(self) -> None:
        """Lists the devices once, the first time this step opens (Look Again lists them afresh)."""
        from sprigcast.app.starter import BOX_HEIGHT, combo_style

        self.found = self._list_gear()
        style = combo_style()
        # (user 2026-12-04 "improve the Your Gear ... change the name to one word that is professional") Equipment:
        # each device in its own card with how many were found and what it does in the blooms, side by side, then
        # "Your Setup" with a little picture of every bloom it makes and what else is set up
        page = QVBoxLayout(self.gear_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(12)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        hues = {"camera": "#2aa596", "gamepad": "#8a55d6", "mic": "#2fae6b"}
        self._device_rows: dict[str, tuple[QFrame, QComboBox, QLabel, QLabel]] = {}

        def device(key: str, icon_name: str, text: str) -> QComboBox:
            box, inner = _section(text, icon_name, hues[icon_name])
            head = inner.itemAt(0).layout()
            count = QLabel()
            count.setStyleSheet(f"color: {theme.MUTED}; background: transparent; font-weight: 600;")
            head.addWidget(count)
            pick = QComboBox()
            pick.setStyleSheet(style)
            pick.setFixedHeight(BOX_HEIGHT)
            pick.setCursor(Qt.CursorShape.PointingHandCursor)
            pick.setAccessibleName(tr(text))
            pick.currentIndexChanged.connect(lambda _i: self._refresh_setup())
            inner.addWidget(pick)
            role = QLabel()
            role.setWordWrap(True)
            role.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
            inner.addWidget(role)
            self._device_rows[key] = (box, pick, count, role)
            return pick

        self.camera_pick = device("camera", "camera", "Camera")
        self.mic_pick = device("mic", "mic", "Mic")
        self.capture_pick = device("capture", "gamepad", "Capture Card")
        grid.addWidget(self._device_rows["camera"][0], 0, 0)
        grid.addWidget(self._device_rows["mic"][0], 0, 1)
        grid.addWidget(self._device_rows["capture"][0], 1, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        page.addLayout(grid)
        again = QHBoxLayout()
        again.addStretch(1)
        self.look_again = QPushButton(tt("Look Again"))
        self.look_again.setIcon(QIcon(icons.pixmap("reload", theme.TEXT, 16)))
        self.look_again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.look_again.setToolTip(tr("Plugged something in? List the devices again."))
        self.look_again.setStyleSheet(theme.button_style(14, "5px 14px"))
        self.look_again.clicked.connect(self._look_again)
        again.addWidget(self.look_again)
        page.addLayout(again)

        made, inner = _section("Your Setup", "bloom", "#e8702e")
        self.bloom_tiles = QHBoxLayout()
        self.bloom_tiles.setSpacing(10)
        inner.addLayout(self.bloom_tiles)
        self.setup_lines = QVBoxLayout()
        self.setup_lines.setSpacing(6)
        inner.addLayout(self.setup_lines)
        page.addWidget(made)
        page.addStretch(1)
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
            return tr("None found") if n == 0 else tr("1 found") if n == 1 else tr("{n} found", n=n)

        self._device_rows["camera"][2].setText(found(len(webcams)))
        self._device_rows["mic"][2].setText(found(len(mics)))
        self._device_rows["capture"][2].setText(found(len(cards)))
        self._refresh_setup()

    def _look_again(self) -> None:
        self.found = self._list_gear()
        self._fill_devices()

    def _refresh_setup(self) -> None:
        """What each device does in the blooms, and Your Setup's pictures and lines, from the answers so far."""
        if not hasattr(self, "bloom_tiles"):
            return
        from sprigcast.app.starter_templates import layout_for

        answers = self.answers()
        blooms, names = plan_blooms(answers)
        shown = {b: tt(names.get(b, b)) for b in blooms}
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
        def drop(widget: QWidget | None) -> None:  # gone at once (deleteLater waits for the event loop)
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        while self.bloom_tiles.count():
            drop(self.bloom_tiles.takeAt(0).widget())  # (a stretch has no widget)
        for bloom in blooms:
            self.bloom_tiles.addWidget(BloomTile(bloom, shown[bloom], answers))
        self.bloom_tiles.addStretch(1)
        while self.setup_lines.count():
            item = self.setup_lines.takeAt(0)
            if item.layout() is not None:
                while item.layout().count():
                    drop(item.layout().takeAt(0).widget())
        for icon_name, text in plan_details(answers):
            row = QHBoxLayout()
            row.setSpacing(8)
            mark = QLabel()
            mark.setPixmap(icons.pixmap(icon_name, theme.LABEL, 16))
            mark.setStyleSheet("background: transparent;")
            row.addWidget(mark)
            line = QLabel(text)
            line.setWordWrap(True)
            line.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
            row.addWidget(line, 1)
            self.setup_lines.addLayout(row)

    def gear(self) -> GearPicks:
        if self.found is None:
            return GearPicks()
        card_row = self._device_rows["capture"][0]
        return GearPicks(camera=self.camera_pick.currentData(),
                         capture=self.capture_pick.currentData() if not card_row.isHidden() else None,
                         mic=self.mic_pick.currentData())

    # Moving between steps -------------------------------------------------------------------------------

    TITLES = {"questions": ("Let's get you growing",
                            "A few taps and SprigCast sets itself up for you. Change anything later."),
              "connect": ("Stream Keys", "Connect, or paste each place's key. Change them any time in Settings."),
              "gear": ("Equipment", "Pick what SprigCast builds your blooms around.")}

    def _steps(self) -> list[QWidget]:
        steps = [self.questions_page]
        if self.live.isChecked() and any(card.isChecked() for card in self.places.values()):
            steps.append(self.connect_page)  # every picked place: Connect where it can, its key where it can't
        return steps + [self.gear_page]

    def _go_to(self, page: QWidget) -> None:
        if page is self.gear_page and self.found is None:
            self._fill_gear_page()
        if page is self.gear_page:  # the show may have changed since
            self._refresh_setup()
        if page is self.connect_page:
            self._fill_connect_page()
        self.pages.setCurrentWidget(page)
        key = "gear" if page is self.gear_page else "connect" if page is self.connect_page else "questions"
        title, intro = self.TITLES[key]
        self.title.setText(tr(title))
        self.intro.setText(tr(intro))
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

    # Step 2: connect your places -------------------------------------------------------------------------

    def _connectable(self, key: str) -> bool:
        if key == "twitch":
            return self._connect_twitch is not None
        return self._sign_in is not None and self._can_sign_in(key)

    def _account(self, key: str) -> str:
        if key == "twitch":
            return (self.twitch[0] if self.twitch else self._twitch_account()) or ""
        return getattr(self.fetched.get(key), "account", "") or ""

    def _fill_connect_page(self) -> None:
        """A row per place picked, in the order they're listed. Made again when the picks change."""
        picked = [k for k in PLACES if self.places[k].isChecked()]
        if list(self.connect_rows) == picked:
            return
        typed = {k: (r.key_box.text(), r.server_box.text() if r.server_box is not None else "")
                 for k, r in self.connect_rows.items()}  # what was typed stays when a place is added or taken off
        while self._connect_list.count():
            item = self._connect_list.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().setParent(None)
                item.widget().deleteLater()
        self.connect_rows = {}
        for key in picked:
            row = self.connect_rows[key] = ConnectRow(key, self._connectable(key))
            row.key_box.textChanged.connect(lambda _t: self._changed())  # Skip becomes Next
            if key in typed:
                row.key_box.setText(typed[key][0])
                if row.server_box is not None:
                    row.server_box.setText(typed[key][1])
            row.show_account(self._account(key))
            row.connect_button.clicked.connect(lambda _=False, k=key: self._connect(k))
            self._connect_list.addWidget(row)
        self._connect_list.addStretch(1)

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
        account = self._account(key)
        self.connect_rows[key].show_account(account)
        self._changed()

    # Picks -----------------------------------------------------------------------------------------------

    def _picked(self, chips: dict[str, Choice]) -> str | None:
        return next((k for k, c in chips.items() if c.isChecked()), None)

    def _changed(self) -> None:
        if not hasattr(self, "go"):
            return
        here = self.pages.currentWidget()
        steps = self._steps()
        # The places are always there, faded and not clickable until Go live is picked: showing and hiding them
        # made the whole pop-up jump taller and shorter with each pick (user 2026-11-28).
        self._dim_places(not self.live.isChecked())
        show = self._picked(self.content)
        if hasattr(self, "plan_note"):
            if show is not None:  # always shown, so the pop-up never jumps taller on the first pick
                self.plan_note.setText(plan_summary(show))
                shape = SHAPE_FOR.get(show)
                if shape and self._picked(self.shapes) is None:
                    self.shapes[shape].setChecked(True)  # (its own toggled calls back in here)
        ready = (self._picked(self.content) is not None and self._picked(self.shapes) is not None
                 and (self.live.isChecked() or self.record.isChecked()))
        if here is self.gear_page:
            self.go.setText(tr("Get started  →"))
        elif here is self.connect_page:
            done = any(r.account or r.pasted()[0] for r in self.connect_rows.values())
            self.go.setText((tr("Next  →") if done else tr("Skip  →")))
        else:
            self.go.setText(tr("Next  →"))
        self.go.setAccessibleName(self.go.text().replace("→", "").strip())  # a screen reader read the arrow as "?"
        self.go.setEnabled(ready or here is not self.questions_page)
        self.skip.setText((tr("Not now") if here is self.questions_page else tr("Back")))
        number = steps.index(here) + 1 if here in steps else 1
        self.step.setText(tr("{number} of {value}", number=number, value=len(steps)))
        # Its rows counted, its width kept: adjustSize() here shrank the step to its narrowest, so every chip and
        # card pulled in on the first click (user, V1 build, 2026-12-03).
        if here.layout() is not None:
            here.layout().activate()
        # As tall as its tallest step so far, never shorter again: the pop-up holds its size from step to step.
        need = self._tallest = max(getattr(self, "_tallest", 0), here.sizeHint().height())
        self.pages.setFixedHeight(need)
        self.pages_scroll.setFixedHeight(need)
        self._card.layout().activate()
        self.layout().activate()
        from sprigcast.app.card import screen_room

        room = screen_room(self)
        around = self.sizeHint().height() - need  # the card's own parts and the shadow around it
        if room is not None and not room.isEmpty() and need + around > room.height():
            self.pages_scroll.setFixedHeight(max(200, room.height() - around))
            # (Lichen, Ubuntu 1280 x 800) the scroll bar took its width from the cards: Tutorials and "Both" were
            # cut at the right. The scroll keeps room for its bar beside the step.
            bar = self.pages_scroll.verticalScrollBar().sizeHint().width()
            self.pages_scroll.setMinimumWidth(self.pages.minimumSizeHint().width() + bar + 6)
        # Taller or shorter as rows come and go, never narrower: adjustSize() shrank the card (and every chip
        # with it) to its smallest width on the first pick (PC, 2026-11-19).
        self._card.layout().activate()  # the new step's rows count before the card is sized to them
        self.layout().activate()
        hint = self.sizeHint()
        self.resize(max(self.width(), hint.width(), self.minimumWidth()), max(hint.height(), self.minimumHeight()))

    def _dim_places(self, dim: bool) -> None:
        if dim == (not self.places_box.isEnabled()) and (self.places_box.graphicsEffect() is not None) == dim:
            return
        self.places_box.setEnabled(not dim)
        if dim:
            from PySide6.QtWidgets import QGraphicsOpacityEffect

            fade = QGraphicsOpacityEffect(self.places_box)
            fade.setOpacity(0.4)
            self.places_box.setGraphicsEffect(fade)
        else:
            self.places_box.setGraphicsEffect(None)

    def _place_toggled(self, key: str, on: bool) -> None:
        """Picking a place only picks it: signing in waits for its Connect on the next step."""
        # (user 2026-12-04 "remove the small text below the platforms just have them selected") no note: picked
        # shows by its colour and tick alone
        self.places[key].set_note("")
        # (user 2026-12-04 "the where do you go live selections, should actually mean something") a phone-shaped
        # place (TikTok) gets its own portrait canvas: Landscape becomes Both, so the landscape places keep theirs
        if on and SERVICES[key].canvas == "vertical" and self._picked(self.shapes) in (None, "horizontal"):
            self.shapes["both"].setChecked(True)
        self._changed()

    def pasted_keys(self) -> dict[str, tuple[str, str]]:
        """Stream keys (and servers) typed on the Stream Keys step: service -> (key, server), only those typed."""
        if not self.live.isChecked():
            return {}
        out = {}
        for key, row in self.connect_rows.items():
            if self.places[key].isChecked() and row.pasted()[0]:
                out[key] = row.pasted()
        return out

    def answers(self) -> Answers:
        return Answers(content=self._picked(self.content) or "other", live=self.live.isChecked(),
                       record=self.record.isChecked(), shape=self._picked(self.shapes) or "horizontal",
                       places=[k for k in PLACES if self.places[k].isChecked()] if self.live.isChecked() else [],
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
