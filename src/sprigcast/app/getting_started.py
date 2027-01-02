"""Get started: a few taps on first start set up a garden, a path and the blooms to go with them.

    What do you make?        Gaming · Just chatting · Music · Podcasts · Tutorials · Esports · Sports · IRL · Other
    Go live, record or both  Go live · Record
    Shape                    Landscape · Portrait · Both

The answers name a garden after what you make and a path after how it goes out ("Live", "Recording") and switch on
the canvases for the shape. Where you go live is Stream Setup's (app/stream_setup.py), which opens next when you
picked Go Live. The last step here ("Equipment") takes the camera, capture card and mic and makes the blooms that fit with the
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
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.menu_look import line_mark
from sprigcast.core.scene import SceneCollection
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
SHAPES = (("horizontal", "Horizontal", "landscape"), ("vertical", "Vertical", "portrait"), ("both", "Both", "dual"))
# (user 2026-12-04 "get started looks dead") each choice's icon sits on a small round badge of its own colour, so
# the step reads lively at a glance; the buttons themselves keep the colour sheet's look
HUES = {"gaming": "#8a55d6", "chatting": "#3d7fd6", "music": "#e8702e", "podcasts": "#2fae6b",
        "tutorials": "#2aa596", "esports": "#e09a2a", "sports": "#5560e8", "irl": "#c75b39", "other": "#7f948a",
        "live": "#2fae6b", "record": "#e43a48", "horizontal": "#3d7fd6", "vertical": "#3d7fd6", "both": "#3d7fd6"}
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
NO_SCREEN = ("Starting Soon", "Just Chatting", "Be Right Back", "Ending")
ALL_BLOOMS = ("Starting Soon", "Just Chatting", "Gaming", "Be Right Back", "Ending")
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
    tour: bool = False  # "Tour with Pip after" (only offered on a first start)


def content_label(key: str) -> str:
    return next((label for k, label, _ in CONTENT if k == key), "Other")


LIVE_ONLY_BLOOMS = ("Starting Soon", "Be Right Back")  # screens for viewers waiting: a recording skips them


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
    """How the show goes out."""
    return "Live" if answers.live else "Recording"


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


def apply_path(answers: Answers, collection: SceneCollection) -> None:
    """Put the answers into the path on screen: which canvases record, and whether going live records. Its places
    start empty: Stream Setup adds them."""
    collection.outputs = [o for o in collection.outputs if o.type != "stream"]
    collection.recording.canvases = shown_canvases(answers)
    # (user 2026-12-04 "set up for record, live or both ... it should mean something") both: going live records
    # too, and ending the stream stops it; one pick only: the other never starts by itself
    collection.recording.record_when_live = answers.live and answers.record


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
    from sprigcast.sources.app_audio import sound_types

    sounds = [tt(t.name) for t in sound_types() if t.key in plan_sound(answers)]  # (Petal 12-23) Title Case names
    lines = [("speaker", tr("Sound: Mic, {sounds}", sounds=", ".join(sounds)))]
    if answers.live:
        lines.append(("broadcast", tr("Next: Your Channels, Title and Picture")))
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

STEPS = (("show", "Your Show"), ("gear", "Equipment"))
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


def _row_style(name: str) -> str:
    """(0.8 flat, Petal set 4) a flat row over a hairline, edge to edge in its pane."""
    return (f"#{name} {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
            " border-radius: 0px; }")


def _plain(label: QLabel, colour: str, weight: int = 400) -> QLabel:
    label.setStyleSheet(f"color: {colour}; font-weight: {weight}; background: transparent;")
    return label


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
            self.fill, self.boxes = preview_boxes(bloom, answers.content, answers.live, None)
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
        """now, done or next."""
        self.state = state
        now = state == "now"
        fill = theme.PICK_FILL if now else theme.RAISED
        edge = theme.shade(fill, -0.3) if now else theme.SECTION_EDGE
        self.setStyleSheet(f"#stepChip {{ background: {fill}; border: 1px solid {edge};"
                           f" border-radius: 18px; }}")
        ink = theme.PICK_TEXT if now else theme.TEXT_BRIGHT
        self.name.setStyleSheet(f"color: {ink}; font-weight: 700; background: transparent;")
        green = state in ("now", "done")
        self.disc.setText("✓" if state == "done" else str(self.number))
        self.disc.setStyleSheet(
            f"QLabel {{ background: {theme.ACCENT if green else theme.FIELD}; color: "
            f"{theme.ACCENT_TEXT if green else theme.TEXT_BRIGHT};"
            f" border-radius: 13px; font-weight: 800; }}")
        self.setCursor(Qt.CursorShape.PointingHandCursor if state == "done" else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.state == "done" and event.button() == Qt.MouseButton.LeftButton:
            self._go()
            event.accept()
            return
        super().mousePressEvent(event)


class GettingStartedDialog(QDialog):
    """Your Show, then Equipment. `answers()` and `gear()` after exec()."""

    SIZE = (1240, 780)  # the most it takes; smaller screens get it smaller, the same for every step
    SIDE_BY_SIDE = 1100  # narrower: Go Live or Record above Shape, so neither squeezes

    def paintEvent(self, event) -> None:  # noqa: N802
        """(0.8 flat, Petal 409) no drawn shadow round a flat pop-up: its 1 px edge only."""

    def __init__(self, parent: QWidget | None = None, list_gear: Callable[[], Gear] | None = None,
                 offer_tour: bool = False):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle(tt("Get started"))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._list_gear = list_gear or Gear
        self.found: Gear | None = None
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
        mark.setPixmap(icons.icon("button:bloom", None, 24).pixmap(QSize(24, 24)))  # (Petal B5 22) line icon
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
        # (Petal ACCOUNT-SPEC) a quiet link after the tour, on step 1 of a fresh install, in a build with accounts:
        # Sign In, then Restore a Backup; with no backup it comes back here
        from sprigcast.app import account_link as account
        from sprigcast.app.chat_connect import link_button

        from sprigcast.app.account_ui import _blue

        self.restore_link = _blue(link_button(tt("Restore From My Account")))  # (Petal) the account's links are blue
        self.restore_link.clicked.connect(self._restore_from_account)
        self._offers_restore = offer_tour and account.available()
        self.restore_link.setVisible(self._offers_restore)
        if offer_tour:
            buttons.addSpacing(8)
        buttons.addWidget(self.restore_link)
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
        self.go.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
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
        self.setMinimumSize(self.width(), min(self.height(), 640))  # (Dew: at 246 its choices were cut)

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
        from sprigcast.sources.camera import is_capture_card, is_virtual

        gear = self.found or Gear()
        cards = [c for c in gear.cameras if is_capture_card(c.name)]
        # (Dew, overnight 01-02: Elgato Virtual Camera picked over the Facecam) a real camera first, virtual ones after
        webcams = sorted((c for c in gear.cameras if c not in cards), key=lambda c: is_virtual(c.name))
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
        return {"show": self.questions_page, "gear": self.gear_page}[key]

    def _steps(self) -> list[QWidget]:
        return [self.questions_page, self.gear_page]

    def _go_to(self, page: QWidget) -> None:
        if page is self.gear_page and self.found is None:
            self._fill_gear_page()
        self.pages.setCurrentWidget(page)
        self.restore_link.setVisible(self._offers_restore and page is self.questions_page)
        self._changed()

    def _restore_from_account(self) -> None:
        """Sign In, then Restore a Backup. Restored: Get Started is done. No backup: step 1 again."""
        from sprigcast.app import account_link as account
        from sprigcast.app import account_ui

        if not account.signed_in() and not account_ui.sign_in(self):
            return
        if not account.backups():
            return
        if account_ui.RestoreBackup.ask(self.parent() or self):
            self.restored = True
            self.reject()

    restored = False  # a backup was put back instead of setting up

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
            self.go.setText(tt("Next") if self._mode() in ("live", "both") else tt("Get started"))
        else:
            self.go.setText(tt("Next"))
        self.go.setAccessibleName(self.go.text())
        self.go.setEnabled(ready or here is not self.questions_page)
        self.skip.setText(tt("Not now") if here is self.questions_page else tt("Back"))
        at = steps.index(here) if here in steps else 0
        for key, chip in self.step_chips.items():
            page = self._page_of(key)
            if page is here:
                chip.set_state("now")
            else:
                chip.set_state("done" if steps.index(page) < at else "next")
        self.you_get_title.setText(tt("Your setup") if here is self.gear_page else tt("You get"))
        self._refresh_setup()

    def answers(self) -> Answers:
        mode = self._mode()
        live = mode in ("live", "both")
        return Answers(content=self._picked(self.content) or "other", live=live, record=mode in ("record", "both"),
                       shape=self.shape_pick.value() or "horizontal",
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
