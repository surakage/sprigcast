"""Live mode's own screen: the stage with Chat beside it, and a row of cards under both.

    header: … ● 1:56:14 · 2 of 2 sending   [Garden check]  [Record]  [Go live]
    ┌ stage ─────────────────────────────────────┐ ┌ Chat ───────┐
    │ horizontal program   vertical program      │ │             │
    │ [Both|Horizontal|Vertical]  [Clip|Screenshot|Virtual Cam] │
    └────────────────────────────────────────────┘ └─────────────┘
    [Blooms] [Sound] [Transitions]                  [Destinations]

No docks: the main window moves its canvas previews and the bloom list in here when Live mode starts,
and back when Build mode starts. Panels you pick in the Panels menu (chat, activity) fill the column
beside the stage (app/panels.py). The header widgets (header_box) and the bar under the canvases
(stage_bar) belong to LiveSide; the main window and LiveStage place them.
"""

from __future__ import annotations

import html
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.style_calls import remember as _remember
from sprigcast.core.lang import tr, tt

SIDE_WIDTH = 380  # Chat: the whole right side of Live, top to bottom (0.8 flat layout)
STAGE_PAD, BAR_HEIGHT = 4, 48  # the room round the pictures, the slim row over them
SHORT_STAGE = 620  # (Dew, build 22) under this, the bottom row gives Chat the height its lines ask for
LOW_STAGE, LOW_SHARE = 760, 0.395  # under this height the bottom row keeps to its share, so the canvases get the rest
BOTTOM_HEIGHT = 268  # the Blooms | Sound | Destinations row under the canvas
# (user 12-29 "card is good") Chat, Blooms, Sound and Destinations are rounded cards on the dark well, GAP apart and
# GAP from the window's edges; a title bar CARD_BAR high on each.
GAP, CARD_ROUND, CARD_BAR = 10, 14, 42
# A window too narrow for those (a 1024x768 screen, user 2026-11-28): the gaps, Chat's column and each card's least
# width give up room so the canvases keep theirs. NARROW_UNDER is the stage's width where that starts.
NARROW_UNDER, NARROW_GAP, NARROW_SIDE = 1240, 8, 264  # (232: room for the bottom cards whole, real PC 2026-12-03)
NARROW_LEAST = {"blooms": 168, "sound": 180}
NARROW_MIN_WIDTH = 1000  # what the narrow layout needs across (a 1024-wide screen leaves 1008)
# Version 1, a half-screen window (960 on a 1920 screen): under SMALL_UNDER, Clip, Screenshot and Virtual Cam show
# their icons alone. SMALL_MIN_WIDTH is what that layout needs across.
SMALL_UNDER, SMALL_MIN_WIDTH, SMALL_SIDE = 1000, 780, 232
MID_UNDER, MID_SIDE = 1600, 312
BLOOMS_WIDTH, PLACES_WIDTH, NARROW_PLACES = 204, 300, 230  # Blooms is one column; Sound has the rest
BARE_PLACES_UNDER = 1000  # (0.8) Destinations shows logos and switches alone under this



QWIDGETSIZE_MAX = 16777215  # Qt's "no most"
WIDTHS_KEY = "live/card_widths"  # ("live/bottom_widths" was for Blooms two across)
_CARD_NAMES = ("blooms", "sound", "where")


class _RowDrag(QObject):
    """Drag the gap between two of Live's bottom cards to share the row your way (user 2026-12-04). Neither card goes
    under its least width (what its title, buttons and lines need whole), so a drag never clips, wraps or bleeds the
    one shrinking; a double-click on a gap puts the shares back. The shares are kept and follow the window's size."""

    def __init__(self, stage: "LiveStage"):
        super().__init__(stage)
        self.stage, self._drag = stage, None
        stage.bottom.setMouseTracking(True)
        stage.bottom.installEventFilter(self)

    def _cards(self) -> list[QWidget]:
        row = self.stage.bottom_row
        return [row.itemAt(i).widget() for i in range(row.count()) if row.itemAt(i).widget() is not None
                and row.itemAt(i).widget().isVisible()]

    def _gap_at(self, x: int) -> int | None:
        cards = self._cards()
        for i in range(len(cards) - 1):
            if cards[i].geometry().right() - 4 <= x <= cards[i + 1].geometry().left() + 4:  # (the hairline, and air to grab it)
                return i
        return None

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind == QEvent.Type.MouseMove:
            x = round(event.position().x())
            if self._drag is not None:
                i, start_x, start = self._drag
                cards = self._cards()
                if i + 1 >= len(cards):
                    return False
                left, right = cards[i], cards[i + 1]
                move = x - start_x
                # Each card stops at a comfortable width, not just its least (user 2026-12-04: Sound's bars were
                # "too small, prevent it from getting to that point"); one already under it can't be made smaller.
                floor_l = min(self.stage.drag_least(left), start[i])
                floor_r = min(self.stage.drag_least(right), start[i + 1])
                move = max(move, floor_l - start[i])
                move = min(move, start[i + 1] - floor_r)
                # A drag is your call: Blooms and Destinations may grow past their default most, so Sound can be
                # made narrower on a wide screen (user 2026-12-04: "sound cant shrink"). The floors above still
                # keep every card whole.
                widths = list(start)
                widths[i] += move
                widths[i + 1] -= move
                self.stage.set_card_widths(widths)
                return True
            gap = self._gap_at(x)
            if gap is None:
                self.stage.bottom.unsetCursor()
            else:
                self.stage.bottom.setCursor(Qt.CursorShape.SplitHCursor)
        elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            x = round(event.position().x())
            gap = self._gap_at(x)
            if gap is not None:
                self._drag = (gap, x, [c.width() for c in self._cards()])
                return True
        elif kind == QEvent.Type.MouseButtonRelease and self._drag is not None:
            self._drag = None
            self.stage.keep_card_widths()
            return True
        elif kind == QEvent.Type.MouseButtonDblClick and self._gap_at(round(event.position().x())) is not None:
            self.stage.reset_card_widths()
            return True
        elif kind == QEvent.Type.Leave and self._drag is None:
            self.stage.bottom.unsetCursor()
        return False



class Switch(QCheckBox):
    """An on/off switch (V1 mockup): a green pill with a round white knob when on, a quiet pill with a grey knob
    when off."""

    W, H = 40, 22
    _x = 0  # where the track starts (LabeledSwitch with its words first puts it at the right)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(self.W, self.H)

    def hitButton(self, pos) -> bool:  # noqa: N802 (Qt naming): the whole pill is clickable
        return self.rect().contains(pos)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(self._x, 0)
        p.setPen(Qt.PenStyle.NoPen)
        on = self.isChecked()
        track = QColor(theme.ACCENT if on else theme.EDGE_STRONG)
        knob_color = QColor("#ffffff" if on else theme.PEARL)  # (0.8 flat, Petal 407) a light knob in both themes
        if not self.isEnabled():
            track.setAlpha(110)
            knob_color.setAlpha(170)
        p.setBrush(track)
        if theme.colors_in_use == "contrast":  # (Petal, High contrast) the track gets an edge that reads (4.5:1)
            edge = QColor(theme.FIELD_EDGE if not on else theme.reach(theme.ACCENT, theme.PANE_FILL, 4.5))
            p.setPen(QPen(edge, 1))
            p.drawRoundedRect(QRectF(0.5, 0.5, self.W - 1, self.H - 1), (self.H - 1) / 2, (self.H - 1) / 2)
            p.setPen(Qt.PenStyle.NoPen)
        else:
            p.drawRoundedRect(QRectF(0, 0, self.W, self.H), self.H / 2, self.H / 2)
        size = self.H - 6
        p.setBrush(knob_color)
        p.drawEllipse(QRectF(self.W - 3 - size if on else 3, 3, size, size))
        p.end()


class LabeledSwitch(Switch):
    """A Switch with its words after it (instead of a tick box, user 2026-12-03); the words click it too."""

    GAP = 10

    def __init__(self, text: str, parent: QWidget | None = None, words_first: bool = False):
        super().__init__(parent)
        self.words_first = words_first  # (0.8 flat, Petal set 10) "Hide Picture [switch]": the words, then the switch
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self.setFixedSize(self.W + self.GAP + QFontMetrics(self.font()).horizontalAdvance(text) + 4, self.H)
        self._x = self.width() - self.W if getattr(self, "words_first", False) else 0

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        p = QPainter(self)
        p.setPen(QColor(theme.TEXT_BRIGHT if self.isEnabled() else theme.MUTED))
        words = (QRectF(0, 0, self.width() - self.W - self.GAP, self.H) if self.words_first
                 else QRectF(self.W + self.GAP, 0, self.width() - self.W - self.GAP, self.H))
        p.drawText(words, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())
        p.end()


def heading(text: str, size: int = 14) -> QLabel:
    label = QLabel(tr(text))
    font = label.font()
    font.setPixelSize(size + 3)
    font.setWeight(font.Weight.ExtraBold)  # (V1 mockup: card titles 17 px, heavy)
    label.setFont(font)
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
    label.setMinimumWidth(label.sizeHint().width())  # a card title is never cut, whatever the language
    return label


def pill(text: str, style: str = "") -> QPushButton:
    button = QPushButton(tt(text))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(style or theme.PILL_STYLE)
    return button


# The header's Record and Go live: shorter than the old card's big button, still round (radius = half).
HEADER_PILL_HEIGHT = 36  # (0.8 flat layout) one height across the header
# Their height is pinned in the style too: the app's QPushButton min-height otherwise won over setFixedHeight once
# the theme was applied, and Record came out 20 px tall, too short for its round ends (CI, 2026-12-02).
_PIN = f"min-height: {HEADER_PILL_HEIGHT - 2}px; max-height: {HEADER_PILL_HEIGHT - 2}px;"  # inside the 1 px edge
# (user 2026-12-04) Record is its icon alone on the plain grey round button, so the recording blink stands out;
# while recording its dot blinks red. Pause sits beside it the same way: amber with two bars, green to resume.
# (0.8 flat layout, user OK 12-23 9:08 PM CT: "Record and Go Live were round icon bubbles, now buttons with words")
# Record is a plain raised pill with its word; its ⌄ (the recording menu) sits beside it. The dot stays plain ink until
# it records (user 2026-12-04: a red dot looked like it was recording), then blinks red.
HEADER_RECORD_STYLE = theme.button_style(HEADER_PILL_HEIGHT // 2, "0px 44px 0px 14px", extra=_PIN + " font-weight: 800;")  # (room for its ⌄ inside)
RECORD_BLINK = "#e8203a"  # the red the recording dot blinks to
HEADER_RECORDING_STYLE = HEADER_RECORD_STYLE  # the same pill: the blinking red dot and "Recording" say it
# Pause (user 2026-12-03: "set a color for pause"): Defaults' amber, "hold on"; Resume is Save's green, "carry on"
# (user 2026-12-04) Pause wears the same off-white bubble: dark bars normally, amber bars while paused
HEADER_PAUSE_STYLE = HEADER_RESUME_STYLE = theme.button_style(HEADER_PILL_HEIGHT // 2, "0px", extra=_PIN + (
    f" min-width: {HEADER_PILL_HEIGHT - 2}px; max-width: {HEADER_PILL_HEIGHT - 2}px;"))
PAUSED_INK = "#e0901c"
# A place whose server won't connect, named beside Go live before it's pressed: amber, never pink (pink is Live).
HEADER_WARN_STYLE = theme.button_style(HEADER_PILL_HEIGHT // 2, "0 16px", extra=_PIN) + (  # (a radius past half the height drew square corners)
    f"QPushButton {{ color: {theme.WARN}; border-color: {theme.WARN}; background: transparent; }}"
    f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; border-color: {theme.WARN}; }}")
# (user 2026-12-04 "the same for go live just the icon and it blinks when its live ... so we can save space at the
# top ... same round buttons like the search, menu and settings") Go Live is its waves alone on a green bubble
# (Go's colour); while live the bubble turns On Air pink and the waves blink white / deep pink (a click ends it).
# (user 2026-12-04 "live should match the record color since it will be blinking as well") the same off-white
# bubble as Record: dark waves while waiting, blinking On Air pink while live
# (0.8 flat layout, user OK 12-23) the one loud button: Go Live in Go's green with its word; live, it turns On Air pink
# and says End Stream, its waves blinking white and pale pink.
# (Petal's 3D buttons, 2026-12-29) Go Live's own green in Dark and Light alike, in each theme's accent hue
GO_FACE = theme.ACCENT if theme.colors_in_use != "default" else theme.tint(
    "#33c87c", theme.THEME_LOOKS[theme.theme_in_use])
GO_FACE_HOVER = theme.ACCENT_HOVER if theme.colors_in_use != "default" else theme.mix(GO_FACE, "#ffffff", 0.08)
GO_INK = theme.ACCENT_TEXT if theme.colors_in_use != "default" else "#07130d"
HEADER_GO_STYLE = theme.button_style(HEADER_PILL_HEIGHT // 2, "0px 16px 0px 16px", extra=_PIN + " font-weight: 800;") + theme.raise_up(
    f"QPushButton {{ background: {theme.lit_fill(GO_FACE)}; color: {GO_INK}; border-color: #2fae6b;"
    f" border-bottom-color: {theme.foot_edge('#2fae6b')}; }}"
    f"QPushButton:hover {{ background: {theme.lit_fill(GO_FACE_HOVER)}; border-color: #2fae6b;"
    f" border-bottom-color: {theme.foot_edge('#2fae6b')}; }}"
    f"QPushButton:pressed {{ background: {theme.mix(GO_FACE, '#000000', 0.08)}; }}")
HEADER_END_STYLE = theme.button_style(HEADER_PILL_HEIGHT // 2, "0px 16px 0px 16px", extra=_PIN + " font-weight: 800;") + theme.raise_up(
    f"QPushButton {{ background: {theme.lit_fill(theme.LIVE)}; color: #ffffff; border-color: {theme.LIVE_EDGE};"
    f" border-bottom-color: {theme.foot_edge(theme.LIVE_EDGE)}; }}"
    f"QPushButton:hover {{ background: {theme.lit_fill(theme.LIVE_HOVER)}; border-color: {theme.LIVE_EDGE};"
    f" border-bottom-color: {theme.foot_edge(theme.LIVE_EDGE)}; }}")
LIVE_BLINK = "#ffd6e4"  # the waves' second step on the pink button

VIEWS = (  # (key, label, icon, tooltip): which canvases Live's stage shows
    ("both", "Both", "dual", "Show both canvases"),
    ("horizontal", "Horizontal", "landscape", "Show only the horizontal canvas, bigger"),
    ("vertical", "Vertical", "portrait", "Show only the vertical canvas, bigger"),
)


@lambda fn: _remember("_dot_icon", fn)  # (a new theme on Apply draws the dot again: restyle.py)
def _dot_icon(colour: str, size: int = 10) -> QIcon:
    pix = QPixmap(size * 2, size * 2)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(colour))
    p.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    p.end()
    return QIcon(pix)


BAR_HEIGHT = 32  # radius 16: round ends
ADD_TILE = 26  # an icon-only Add: its tile is the whole button
TILE_SIZE = 22  # a tool's colored icon tile in the bar (icons.tile_icon)
BAR_BUTTON_STYLE = (
    # The height lives here: the app's QPushButton min-height would otherwise win over setFixedHeight,
    # squash the pills to 18 px and turn their round ends square.
    f"QPushButton {{ background: transparent; color: {theme.SEG_TEXT}; border: none; border-radius: 13px;"
    f" padding: 0 18px; font-weight: 700; min-height: {BAR_HEIGHT}px; max-height: {BAR_HEIGHT}px; }}"
    f"QPushButton:hover {{ background: {theme.RAISED}; color: {theme.TEXT}; }}"
    f"QPushButton:checked:hover {{ color: {theme.PICK_TEXT}; }}"
    + theme.pick_checked("QPushButton")  # (user 2026-12-04) the same silver pick as Live | Build
)
# Clip, Screenshot, Virtual Cam and its gear are actions, not a pick-one switch: each gets the button shape.
BAR_ACTION_STYLE = theme.button_style(
    13, "0 14px", extra=f"min-height: {BAR_HEIGHT - 2}px; max-height: {BAR_HEIGHT - 2}px;")

BAR_TIGHT = "QPushButton { padding: 0 8px; }"  # the narrow layout's pills (BarGroup.set_tight)

# (user 2026-12-04 "use the icons only instead of buttons for clip screenshot, and virtual cam ... make them pop like
# how we did with the heading rounded buttons") Clip, Screenshot and Virtual Cam: round discs, each in its own
# job colour with a white icon, raised like the header's; Virtual Cam's gear is Settings orange. While on (clips ready, the
# camera running) the disc deepens and wears a light ring, so on and off read at a glance.
TOOL_DISC = BAR_HEIGHT
# (user 2026-12-04, "Give each its own colour") Clip, Screenshot and Virtual Cam each their own job colour:
# Clip magenta, Screenshot cocoa, Virtual Cam teal (the colour sheet).
CLIP_HUE = "#c2369b"
SHOT_HUE = "#8f5e3c"
CAPTURE_HUE = "#2aa596"  # Virtual Cam (icon_pack TILE "teal")
if theme.colors_in_use == "default":  # (Petal's 3D buttons, 2026-12-29)
    CLIP_HUE, SHOT_HUE, CAPTURE_HUE = "#d736a5", "#98623d", "#23a997"
CHAT_HUE = "#8cbf26"  # the colour sheet's Chat job (icon_pack TILE "lime")


def tool_disc_style(colour: str, size: int = TOOL_DISC) -> str:
    on = theme.shade(colour, -0.16)
    return (theme.color_disc(size, colour, checked=on)
            + f"QPushButton:checked {{ border: 2px solid {theme.mix(colour, '#ffffff', 0.6)}; }}")


def tool_disc(icon_name: str, colour: str, tip: str, word: str = "", checkable: bool = False) -> QPushButton:
    """An icon-only round tool button; `word` is its name for screen readers (the tooltip says what it does)."""
    button = QPushButton()
    button.setIcon(icons.icon(icon_name, "#ffffff", 18))
    button.setIconSize(QSize(18, 18))
    button.setStyleSheet(tool_disc_style(colour))
    button.setFixedSize(TOOL_DISC, TOOL_DISC)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setCheckable(checkable)
    button.setToolTip(tr(tip))
    if word:
        button.setAccessibleName(tt(word))
        button.setProperty("word", tt(word))
    return button


class ToolBox(QFrame):
    """Virtual Cam and its gear in one rounded strip, a thin | between them (user 2026-12-04)."""

    def __init__(self, *buttons: QPushButton):
        super().__init__()
        self.setObjectName("toolBox")
        self.setStyleSheet(f"#toolBox {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                           f" border-radius: {TOOL_DISC // 2 + 3}px; }}"
                           f"#toolSplit {{ background: {theme.MUTED}; border: none; border-radius: 1px; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(6)
        for i, button in enumerate(buttons):
            if i:
                split = QFrame()
                split.setObjectName("toolSplit")
                split.setFixedSize(2, TOOL_DISC - 12)
                row.addWidget(split, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(button)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)


class BarGroup(QFrame):
    """A soft pill holding a few quiet buttons (icon and a word), like a segmented control."""

    def __init__(self, track: bool = True):
        """track=True: a pick-one switch in a dark rounded strip (Both | Horizontal | Vertical). False: separate
        raised buttons side by side with nothing behind them (Clip, Screenshot, Virtual Cam), as the V1 mockup."""
        super().__init__()
        self.setObjectName("barGroup")
        self.track = track
        self.setStyleSheet(f"#barGroup {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                           " border-radius: 16px; }" if track else "#barGroup { background: transparent; border: none; }")
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(*((3, 3, 3, 3) if track else (0, 0, 0, 0)))
        self.row.setSpacing(2 if track else 8)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.worded: list[tuple[QPushButton, str]] = []  # (button, its style) for each button with a word
        self.tight = False

    def set_tight(self, tight: bool) -> None:
        """Narrow layout: less room either side of each word. With Linux's larger fonts the full padding made
        the Live window 60 px wider than a 1024x768 screen beside GNOME's dock (Ubuntu test PC, build 23)."""
        if tight == self.tight:
            return
        self.tight = tight
        for button, style in self.worded:
            button.setStyleSheet(style + (BAR_TIGHT if tight else ""))

    def set_bare(self, bare: bool) -> None:
        """A half-screen window (Version 1): the buttons show their icons alone (their tooltips say what each does)."""
        if bare == getattr(self, "bare", False):
            return
        self.bare = bare
        for button, _style in self.worded:
            button.setText("" if bare else button.property("word"))
            shape = getattr(button, "_shape_icon", None)
            if shape is not None:  # a view's shape icon stands in for its word; with the word it isn't drawn
                button.setIcon(shape if bare else QIcon())

    def add(self, text: str, icon_name: str, tip: str, checkable: bool = False, tile: str = "") -> QPushButton:
        button = QPushButton(tt(text))
        if tile:  # icon style B: a white icon on its own colored tile (Clip, Screenshot, Virtual Cam)
            button.setIcon(icons.press_tile_icon(icon_name, tile, TILE_SIZE))
            button.setIconSize(QSize(TILE_SIZE, TILE_SIZE))
        elif checkable and text:  # Both | Horizontal | Vertical: words alone (mockup); the icon only when bare
            shape = icons.icon(icon_name, theme.SEG_TEXT, 16)
            shape.addPixmap(icons.icon(icon_name, theme.PICK_TEXT, 16).pixmap(16, 16), QIcon.Mode.Normal,
                            QIcon.State.On)  # dark on the silver pick
            button._shape_icon = shape
            button.setIconSize(QSize(16, 16))
        else:
            button.setIcon(icons.icon(icon_name, theme.TEXT_BRIGHT, 18))
            button.setIconSize(QSize(18, 18))
        style = BAR_BUTTON_STYLE if checkable else BAR_ACTION_STYLE
        button.setStyleSheet(style)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(BAR_HEIGHT)
        if not text:
            button.setFixedWidth(BAR_HEIGHT)  # a round icon button at the end of the pill
            button.setIcon(icons.icon(icon_name, theme.DISC_ICON, 18))
            button.setStyleSheet(theme.disc_style(BAR_HEIGHT))
        else:
            self.worded.append((button, style))
            button.setProperty("word", tt(text))
        button.setToolTip(tr(tip))
        button.setCheckable(True)  # the camera and clips show on/off; the view buttons pick one
        if not checkable:
            button.setCheckable(text in ("Clip", "Virtual Cam"))
        self.row.addWidget(button)
        return button


_POLISHED = Qt.WidgetAttribute.WA_WState_Polished
ADD_MENU_READY_MS = 4000  # after the Live screen is made: the + Add menu made ready (Destinations._ready_add_menu)


class Elided(QLabel):
    """A one-line label that ends in "…" when it hasn't room (the whole text is in its tooltip)."""

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self._full = ""
        self._hint = self._draft = None
        self._hint_look = 0
        self._fitted = None  # (text, width) last fitted
        self._shown = None  # the words on screen (the whole text, or cut short with "…")
        self._polished = False  # (once styled, always)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(30)
        self.setText(tr(text))

    def setText(self, text: str) -> None:  # noqa: N802
        if text != self._full:
            self._hint = self._draft = None
        self._full = text
        self._fit()  # (sets the tooltip too)

    def text(self) -> str:
        return self._full

    def resizeEvent(self, event) -> None:  # noqa: N802
        # (QLabel has no resizeEvent of its own: QWidget's does nothing, so it isn't called.)
        self._fit(event.size().width())

    def _fit(self, width: int | None = None) -> None:
        """What fits in its width. Only when the text or width changed: a pop-up opening lays its labels out a few
        times over, and fitting each every time was 93 ms of the Garden check's open on the PC (2026-11-18). A
        text known to fit (its measured width) is shown whole with no call into Qt: the Hotkeys page's rows,
        each fitted on every resize, were 52 ms of its open while live (2026-11-18)."""
        width = max(10, self.width() if width is None else width)
        if not self._polished:
            self._polished = self.testAttribute(_POLISHED)
        key = (self._full, width, self._polished, theme.looks_applied)  # (styled: its font is set)
        if self._fitted == key:
            return
        self._fitted = key
        hint = self._hint if self._hint is not None and self._hint_look == theme.looks_applied else None
        if hint is not None and width >= hint.width() - 4:
            shown = self._full
        else:
            shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, width)
        if shown != self._shown:
            self._shown = shown
            super().setText(tr(shown))
            self.setToolTip((tr(self._full) if shown != self._full else ""))

    def sizeHint(self) -> QSize:  # noqa: N802
        # Asked many times per layout pass (each from C++, through Python): worked out once per text, once the
        # label has its style (and font), and then answered with no call into Qt at all. Measured each time, a
        # Garden check's rows held the window 78 ms on the PC while live; asking for the font's key each time was
        # still 97 ms, and a Python changeEvent to notice new fonts 150 ms (2026-11-18). A new theme (the one
        # way its font changes later) measures again.
        if self._hint is not None and self._hint_look == theme.looks_applied:
            return self._hint
        polished = self.testAttribute(_POLISHED)
        if not polished and self._draft is not None:
            return self._draft  # not styled yet (its font may still change): measured once meanwhile
        hint = QSize(self.fontMetrics().horizontalAdvance(self._full) + 4, super().sizeHint().height())
        if polished:
            self._hint, self._hint_look = hint, theme.looks_applied
        else:
            self._draft = hint
        return hint


class GardenCheck(QPushButton):
    """The header's status pill (Version 1): a dot, where things stand ("Ready to go live", "LIVE 1:24:07"), then
    this PC's settings or the CPU, memory and dropped frames, a few small bars of recent CPU, and a ▾. Click it for
    Garden check: every number and the last stream's health."""

    def __init__(self):
        super().__init__()
        self.setObjectName("gardenCheck")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(HEADER_PILL_HEIGHT)
        self.on_air = False
        self._restyle()
        self.setToolTip(tr("Garden check: how SprigCast and your streams are doing. Click for everything."))
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 0, 14, 0)
        row.setSpacing(10)
        self._row = row
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        self.title = QLabel(tt("Garden check"))  # said by the state while there is one (set_state_label)
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
        self.state: QLabel | None = None
        self.sep = QFrame()
        self.sep.setFixedSize(1, 18)
        self.sep.setStyleSheet(f"background: {theme.EDGE_STRONG};")
        self.detail = QLabel("")  # this PC's settings ("Light on this PC") while all is well and offline
        self.detail.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        self.numbers = QLabel("")
        self.numbers.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        self.bars = _Bars()
        self.chevron = QLabel()
        self.chevron.setPixmap(icons.pixmap("chevron-down", theme.hue_ink(theme.JOB_HUES["info"]), 14))
        for w in (self.dot, self.title, self.sep, self.detail, self.numbers, self.bars, self.chevron):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
        self.level = "good"
        self._step = -1
        self._paint_dot()
        self._show_parts()

    def set_state_label(self, label: QLabel) -> None:
        """The header clock ("Ready to go live", "LIVE 1:24:07") sits in the pill, in Garden check's place."""
        label.setParent(self)
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._row.insertWidget(1, label, 0, Qt.AlignmentFlag.AlignVCenter)
        self.state = label
        self.title.hide()
        self._show_parts()

    def _restyle(self) -> None:
        # (colour sheet, user 2026-12-04) Information blue edge; the fill stays plain so the state's own colours
        # (the dot, the bars, LIVE's pink) still read. Pink edge only while live.
        info = theme.JOB_HUES["info"]
        edge = theme.LIVE if self.on_air else (info if theme.mode_in_use == "light" else theme.mix(info, "#ffffff", 0.2))
        fill = theme.PANEL
        if theme.mode_in_use == "light":  # (Light: a shade darker, like the buttons beside it)
            fill = theme.pearl_fill(theme.BUTTON_FILL)  # (user 2026-12-04) the pearl bubble, like Light's buttons
        self.setStyleSheet(f"#gardenCheck {{ background: {fill}; border: 2px solid {edge}; border-radius: {HEADER_PILL_HEIGHT // 2}px; }}"  # (half its height: more drew it square)
                           f"#gardenCheck:hover {{ background: {theme.BUTTON_HOVER}; }}")

    def set_on_air(self, on_air: bool) -> None:
        if on_air != self.on_air:
            self.on_air = on_air
            self._restyle()
            self._paint_dot()
            self._show_parts()

    def set_detail(self, text: str) -> None:
        """This PC's settings, said while offline and all is well ("Light on this PC")."""
        self.detail.setText(tr(text))
        self._show_parts()

    def _paint_dot(self) -> None:
        colour = theme.LIVE if self.on_air else {"warning": theme.WARN, "bad": theme.BAD}.get(self.level, theme.ACCENT)
        from sprigcast.app import status_mark

        # set_numbers runs every 2 s: show() restyles only when the colour changes
        status_mark.show(self.dot, "live" if self.on_air else self.level, colour, 10)

    def _show_parts(self) -> None:
        """Offline and well: this PC's settings. Live, or anything to watch: the numbers and the bars."""
        calm = not self.on_air and self.level == "good" and bool(self.detail.text())
        self.detail.setVisible(calm and self._step < 1)
        self.numbers.setVisible(not calm and self._step < 1)
        self.bars.setVisible(not calm and (self.state is None or self._step < 2))
        self.sep.setVisible(self._step < 1 and (self.detail.isVisibleTo(self) or self.numbers.isVisibleTo(self)
                                                or self.bars.isVisibleTo(self)))
        if self.state is not None:  # the state always shows: on a narrow window the bars give way instead
            self.state.setVisible(True)
        else:
            self.title.setVisible(self._step < 2)
        want = self.layout().sizeHint().width()  # the header never squeezes the words
        # (Dew, 0.7 test build 4: the Live screen kept moving "like it's breathing") the numbers change width
        # every 2 s ("CPU 4%" then "CPU 14%"), and the centred header moved with them each time: with the same
        # parts showing, the pill only grows to its widest numbers and never shrinks back
        parts = tuple(w.isVisibleTo(self) for w in (self.title, self.detail, self.numbers, self.bars, self.sep))
        if parts == getattr(self, "_parts_shown", None):
            want = max(want, self.minimumWidth())
        self._parts_shown = parts
        if self.minimumWidth() != want:  # a relayout only when the width really changed
            self.setMinimumWidth(want)
            self.updateGeometry()

    def set_numbers(self, text: str, level: str = "good", cpu: float | None = None) -> None:
        """text: "CPU 4% · 209 MB · 0 dropped"; level: good, warning or bad (colours the bars and the dot)."""
        self.numbers.setText(tr(text))
        # the bars and the ▾ beside the numbers stay put too: the numbers keep their widest width (Dew, build 4)
        self.numbers.setMinimumWidth(max(self.numbers.minimumWidth(), self.numbers.sizeHint().width()))
        self.level = level
        if cpu is not None:
            self.bars.push(cpu)
        self.bars.colour = {"warning": theme.WARN, "bad": theme.BAD}.get(level, theme.ACCENT)
        self.bars.update()
        self._paint_dot()
        self._show_parts()
        tip = self.toolTip().split("\n")[0]
        self.setToolTip(f"{tr(tip)}\n{text}")  # the numbers are always a hover away

    def set_compact(self, step: int) -> None:
        """-1 or 0: everything; 1: no settings or numbers (they're in the tooltip); 2: just the dot, the state and the ▾."""
        self._step = step
        self._show_parts()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.layout().sizeHint().width(), HEADER_PILL_HEIGHT)


class _Bars(QWidget):
    """Five tiny bars: the last few CPU readings, so a climb shows at a glance."""

    def __init__(self):
        super().__init__()
        self.values: list[float] = []
        self.colour = theme.ACCENT
        self.setFixedSize(30, 14)

    def push(self, value: float) -> None:
        self.values = (self.values + [max(0.0, value)])[-5:]

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.colour))
        if not self.values:
            values = [0.45, 0.7, 0.55, 0.9, 0.65]  # before the first reading: a calm, even look
            top = 1.0
        else:
            values = ([self.values[0]] * 5 + self.values)[-5:]
            # Against the recent highest (at least 5 %), so a small change still shows as bars, not dots.
            top = max(5.0, *values) * 1.1
        for i, v in enumerate(values):
            h = max(4.0, 14 * v / top)
            p.drawRoundedRect(QRectF(i * 6.5, 14 - h, 3.5, h), 1.5, 1.5)
        p.end()

class ThinMeter(QWidget):
    """A 10 px rounded level bar in a sunken track (V1 mockup): green, yellow when loud, pink when it's about to clip."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.level = 0.0  # 0..1 of -60..0 dBFS
        self.muted = False
        self.colour: str | None = None  # one calm colour (a sound group's) instead of green/yellow
        self.banded = False  # green, then yellow, then red along the bar, so only its loud end is ever yellow
        self.setFixedHeight(10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_db(self, rms: float) -> None:
        target = (min(0.0, max(-60.0, rms)) + 60.0) / 60.0
        level = target if target > self.level else max(target, self.level - 0.02)  # falls back slowly
        if level == self.level:
            return
        before, self.level = self._px(self.level), level
        if self._px(level) != before:  # (Maple, Mac idle 2026-12-06) a repaint only when the bar moves a pixel
            self.update()

    def _px(self, level: float) -> int:
        """The bar's drawn width in pixels for a level (0 when nothing shows)."""
        if level <= 0 or self.muted:
            return 0
        return int(max(7.0, (self.width() - 3) * level))

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        light = theme.mode_in_use == "light"  # (Light: a deeper track, or an idle bar can't be seen on the white card)
        edge = theme.FIELD_EDGE if theme.colors_in_use == "contrast" else theme.EDGE_STRONG if light else theme.EDGE
        p.setPen(QPen(QColor(edge), 1))  # (High contrast: the same edge as the switch track, Petal)
        p.setBrush(QColor(theme.EDGE if light else theme.CHROME))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setPen(Qt.PenStyle.NoPen)
        r = r.adjusted(1, 1, -1, -1)
        round_by = r.height() / 2
        if self.level > 0 and not self.muted and self.banded:
            bar = QPainterPath()
            bar.addRoundedRect(QRectF(r.left(), r.top(), max(7.0, r.width() * self.level), r.height()), round_by, round_by)
            p.setClipPath(bar)
            for start, end, colour in ((0.0, theme.LOUD_LEVEL, theme.ACCENT), (theme.LOUD_LEVEL, theme.CLIP_LEVEL, theme.WARN),
                                       (theme.CLIP_LEVEL, 1.0, theme.LIVE)):
                p.fillRect(QRectF(r.left() + r.width() * start, r.top(), r.width() * (end - start), r.height()), QColor(colour))
        elif self.level > 0 and not self.muted:
            if self.colour:
                colour = self.colour if self.level < theme.CLIP_LEVEL else theme.LIVE  # pink only near clipping
            else:
                colour = theme.ACCENT if self.level < theme.LOUD_LEVEL else theme.WARN if self.level < theme.CLIP_LEVEL else theme.LIVE
            p.setBrush(QColor(colour))
            p.drawRoundedRect(QRectF(r.left(), r.top(), max(7.0, r.width() * self.level), r.height()), round_by, round_by)
        p.end()


@dataclass(frozen=True)
class Destination:
    id: str
    name: str
    on: bool
    note: str  # "Ready", "Needs a stream key", or the live bitrate
    canvas: str = "horizontal"
    test: bool | None = None  # Twitch bandwidth test on/off; None where the service has none
    service: str = ""  # a key of output/stream.py SERVICES: picks the little tile
    detail: str = ""  # more on the note, for its hover (why it won't connect)


PLACE_MIME = "application/x-sprigcast-place"  # a destination being dragged to a new spot in the list


def _sentence(note: str) -> str:
    """Each part of a tile's line starts with a capital: "Horizontal · Ready" (the user's call, 2026-11-17)."""
    return note[:1].upper() + note[1:]


SWITCH_TIP = "On: Go live sends here. Off: skipped."
SWITCH_TIP_LIVE = "Off: end the stream to this place only. On: start it again."
# + Add: the five everyday places and Custom RTMP; every other place is behind "Show all…" (app/place_picker.py).
# A-Z, as every list is (Dew's sweep 50); Custom RTMP last, as it isn't a place of its own
SERVICE_CHOICES = (("facebook", "Facebook"), ("kick", "Kick"), ("tiktok", "TikTok"), ("twitch", "Twitch"),
                   ("youtube", "YouTube"), ("custom", "Custom RTMP"))
# V1 Edit: tools sit bare inside a dark rounded group; the picked shape is the selected colour.
SEG_TOOL_STYLE = (
    "QPushButton { background: transparent; border: none; border-radius: 9px; padding: 0;"
    " min-width: 30px; max-width: 30px; min-height: 26px; max-height: 26px; }"
    f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; }}"
    f"QPushButton:checked {{ background: {theme.SELECT_BG}; }}"
    f"QPushButton:focus {{ border: 1px solid {theme.ACCENT}; }}")
SURE_STYLE = theme.button_style(9, "0px 10px", extra="min-height: 26px; max-height: 26px; font-size: 11px;") + (
    f"QPushButton {{ background: {theme.BAD}; color: #ffffff; border-color: {theme.BAD}; }}")


def paint_card(widget: QWidget, radius: int, bar: int) -> None:
    """A rounded card: the pane's fill, a tinted title bar `bar` high with a line under it, and a thin edge."""
    p = QPainter(widget)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    edge = QRectF(widget.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(theme.PANE_FILL))
    p.drawRoundedRect(edge, radius, radius)
    p.setClipRect(0, 0, widget.width(), bar)
    p.setBrush(QColor(theme.PANE_TITLE))
    p.drawRoundedRect(edge, radius, radius)
    p.setClipping(False)
    p.fillRect(1, bar, widget.width() - 2, 1, QColor(theme.PANE_LINE))
    p.setPen(QPen(QColor(theme.PANE_LINE), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(edge, radius, radius)
    p.end()


class FlatPane(QFrame):
    """(0.8 flat layout, user 12-23 "Strengthen them") a pane: the pane fill, and its title (the layout's first row) on
    a plain tinted bar with a line under it. Plain fills and lines only, painted once per resize or change."""

    titled = True
    round = 0  # over 0: a card of its own on the dark well, with these corners and a thin edge
    bar = 44  # the title bar's height: the title row sits in its middle (the card's top margin)

    def paintEvent(self, event) -> None:  # noqa: N802
        if self.round:
            paint_card(self, self.round, self.bar)
            return
        super().paintEvent(event)
        if not self.titled:
            return
        p = QPainter(self)
        p.fillRect(0, 0, self.width(), self.bar, QColor(theme.PANE_TITLE))
        p.fillRect(0, self.bar, self.width(), 1, QColor(theme.PANE_LINE))
        p.end()


def side_card() -> QFrame:
    """A rounded card for one of Live's sections, its title on a tinted bar. Padded so nothing touches its edges."""
    card = FlatPane()
    card.round, card.bar = CARD_ROUND, CARD_BAR
    card.setObjectName("sideCard")
    card.setStyleSheet("#sideCard { background: transparent; border: none; }")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(14, 8, 14, 10)  # (the title row in the middle of the bar)
    layout.setSpacing(14)  # (the title bar's line sits in this)
    return card


PLACES_HEIGHT = 4 * 45  # four destinations; more scroll inside the card


class _ToldLayout(QVBoxLayout):
    """A one-widget layout that calls told() when what's inside it changes size (rows came or went)."""

    def __init__(self, widget: QWidget, told: Callable[[], None]):
        super().__init__(widget)
        self._told = told

    def invalidate(self) -> None:
        super().invalidate()
        told = getattr(self, "_told", None)  # (invalidated once while it's made, before it has one)
        if told is not None:
            told()


class FitScroll(QScrollArea):
    """Scrolls its widget only when the column is too short: as tall as the content when there is room,
    down to SHORTEST when there isn't. Never scrolls sideways."""

    SHORTEST = 150

    def __init__(self, widget: QWidget, cap: int | None = None):
        super().__init__()
        self.cap = cap  # never taller than this either: past it, the content scrolls
        self.cap_rows: tuple[QVBoxLayout, int] | None = None  # or: this many rows of this layout
        self.fills = False  # True: its content takes all the room there is (Sound's tiles)
        self._wheel = 0  # a touchpad's part notches, until they add up to one row
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.setStyleSheet(theme.CLEAR_SCROLL)
        # Told when the rows change by a layout around them (its invalidate), not an event filter: a filter on
        # the scroll area heard every event of its rows through Python (Qt's own scroll area filter too, once
        # overridden), 63 ms of a Garden check's open on the PC while live (2026-11-18).
        self._fit_due = False
        self._content = widget  # (measured itself: the layout around it keeps an old answer while it's hidden)
        holder = QWidget()
        around = _ToldLayout(holder, self._fit_soon)
        around.setContentsMargins(0, 0, 0, 0)
        around.addWidget(widget)
        self.setWidget(holder)
        self._fit()

    def _fit_soon(self) -> None:
        if not self._fit_due:
            self._fit_due = True
            QTimer.singleShot(0, self, self._fit_now)

    def _fit_now(self) -> None:
        self._fit_due = False
        self._fit()

    def _cap(self) -> int | None:
        if self.cap_rows is None:
            return self.cap
        rows, count = self.cap_rows
        heights = [rows.itemAt(i).sizeHint().height() for i in range(min(count, rows.count()))]
        return sum(heights) + rows.spacing() * max(0, len(heights) - 1) if heights else self.cap

    def _fit(self) -> None:
        height = self._content.sizeHint().height()
        cap = self._cap()
        if cap is not None:
            height = min(height, cap)
        self.setMaximumHeight(QWIDGETSIZE_MAX if self.fills else max(1, height))  # never taller than the content
        self.updateGeometry()
        self._bar()

    def _bar(self) -> None:
        # The bar only when the rows really don't fit, so it never sits over them for a moment.
        fits = self.height() >= self._content.sizeHint().height()
        if self.viewportMargins().bottom():
            self.setViewportMargins(0, 0, 0, 0)  # (an older build hid a part row behind a blank band)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff if fits
                                        else Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def row_tops(self) -> list[int]:
        """With cap_rows: where each row starts, the stops the wheel moves between."""
        if self.cap_rows is None:
            return []
        rows, _count = self.cap_rows
        tops, at = [], 0
        for i in range(rows.count()):
            tops.append(at)
            at += rows.itemAt(i).sizeHint().height() + rows.spacing()
        return tops

    def wheelEvent(self, event) -> None:  # noqa: N802
        """With cap_rows, one wheel notch moves one whole row, so a short list always starts at a row's top
        and every row is drawn and clickable (PC test 2026-11-18: a blank band hid Edit's second row)."""
        bar = self.verticalScrollBar()
        tops = self.row_tops()
        if not tops or bar.maximum() <= 0:
            super().wheelEvent(event)
            return
        self._wheel += event.angleDelta().y()
        notches = int(self._wheel / 120)
        if not notches:
            event.accept()
            return
        self._wheel -= notches * 120
        stops = sorted({min(top, bar.maximum()) for top in tops} | {bar.maximum()})
        now = min(range(len(stops)), key=lambda i: abs(stops[i] - bar.value()))
        bar.setValue(stops[max(0, min(len(stops) - 1, now - notches))])
        event.accept()

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._bar()
        super().resizeEvent(event)

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = self._content.sizeHint()
        cap = self._cap()
        return QSize(hint.width(), hint.height() if cap is None else min(hint.height(), cap))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        shortest = self.SHORTEST if self.cap is None else 40  # a capped list may shrink and scroll
        return QSize(0, min(shortest, self._content.sizeHint().height()))


class _Bubble(QWidget):
    """A small rounded speech bubble above what the pointer rests on and off to its right, its tail down to it: why
    a place's ⚠ or ❗ is there (user 2026-12-02: "a small cloud popup ... states why"; then "pops above and not
    below and to the right away from it", so it never covers the rows or the switch)."""

    PAD, TAIL, WIDTH = 12, 7, 260
    _one: _Bubble | None = None

    def __init__(self):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.label = QLabel(self)
        self.label.setWordWrap(True)
        self.label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; font-size: 12px;"
                                 " font-weight: 600;")
        self._tail_x = 20

    @classmethod
    def show_for(cls, anchor: QWidget, text: str) -> None:
        if cls._one is None:
            cls._one = _Bubble()
        bubble = cls._one
        bubble.label.setText(text)
        width = min(cls.WIDTH, bubble.label.fontMetrics().horizontalAdvance(text) + 4)
        bubble.label.setFixedWidth(max(80, width))
        bubble.label.adjustSize()
        inner = bubble.label.size()
        bubble.resize(inner.width() + 2 * cls.PAD, inner.height() + 2 * cls.PAD - 4 + cls.TAIL)
        bubble.label.move(cls.PAD, cls.PAD - 2)
        point = anchor.mapToGlobal(QPoint(anchor.width() // 2, -2))
        x = point.x() - 20  # its tail near its left end, over the icon; the bubble runs off to the right
        y = point.y() - bubble.height()
        screen = anchor.screen().availableGeometry() if anchor.screen() else None
        if screen is not None:
            x = max(screen.left() + 4, min(x, screen.right() - bubble.width() - 4))
            y = max(screen.top() + 4, y)
        bubble._tail_x = max(14, min(bubble.width() - 14, point.x() - x))
        bubble.move(x, y)
        bubble.show()
        bubble.raise_()
        bubble.update()

    @classmethod
    def hide_now(cls) -> None:
        if cls._one is not None:
            cls._one.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        body = QRectF(0.5, 0.5, self.width() - 1, self.height() - self.TAIL - 1)
        path = QPainterPath()
        path.addRoundedRect(body, 12, 12)
        tail = QPainterPath()  # pointing down at the icon
        bottom = self.height() - 0.5
        tail.moveTo(self._tail_x - self.TAIL, body.bottom() - 1)
        tail.lineTo(self._tail_x, bottom)
        tail.lineTo(self._tail_x + self.TAIL, body.bottom() - 1)
        tail.closeSubpath()
        path = path.united(tail)
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        p.setBrush(QColor(theme.RAISED if theme.mode_in_use == "light" else theme.PANEL))
        p.drawPath(path)


class _ProblemIcon(QWidget):
    """A crisp ⚠ (warning, amber) or ⛔ (error, red) drawn as shapes at the screen's own sharpness, never a scaled
    picture (user 2026-12-02: "make the warning and error icons more crisp at that shrunken size"). Hover: _Bubble."""

    SIZE = 18

    def __init__(self):
        super().__init__()
        self.setFixedSize(self.SIZE + 4, self.SIZE + 4)
        self.kind, self.why = "", ""
        self.hide()

    def set_problem(self, kind: str, why: str) -> None:
        """kind: "warning", "error" or "" (none)."""
        if (kind, why) == (self.kind, self.why):
            return
        self.kind, self.why = kind, why
        self.setVisible(bool(kind))
        self.setAccessibleName(tr("Warning") if kind == "warning" else tr("Error") if kind else "")
        self.setAccessibleDescription(why)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        if self.why:
            _Bubble.show_for(self, self.why)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        _Bubble.hide_now()
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        _Bubble.hide_now()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.kind:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s = float(self.SIZE)
        ox = oy = 2.0
        if self.kind == "error":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.CLOSE_RED))
            p.drawEllipse(QRectF(ox, oy, s, s))
            ink = QColor("#ffffff")
        else:
            tri = QPainterPath()
            r = 2.2  # soft corners
            top, left, right, bottom = QPointF(ox + s / 2, oy + 0.8), ox + 0.6, ox + s - 0.6, oy + s - 1.2
            tri.moveTo(top.x() - r * 0.6, top.y() + r)
            tri.quadTo(top.x(), top.y() - 0.4, top.x() + r * 0.6, top.y() + r)
            tri.lineTo(right - r * 0.3, bottom - r)
            tri.quadTo(right + 0.3, bottom, right - r, bottom)
            tri.lineTo(left + r, bottom)
            tri.quadTo(left - 0.3, bottom, left + r * 0.3, bottom - r)
            tri.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#f5b82e"))  # amber in both modes, dark mark: reads on cream and on deep green
            p.drawPath(tri)
            ink = QColor("#2a1e00")
        pen = QPen(ink, 2.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        cx = ox + s / 2
        if self.kind == "error":
            p.drawLine(QPointF(cx, oy + s * 0.27), QPointF(cx, oy + s * 0.58))
            p.drawPoint(QPointF(cx, oy + s * 0.75))
        else:
            p.drawLine(QPointF(cx, oy + s * 0.36), QPointF(cx, oy + s * 0.62))
            p.drawPoint(QPointF(cx, oy + s * 0.80))


class _PlaceNote(QWidget):
    """A dot and a word by the switch, only while live: Good, Slow or Poor; its bitrate on hover. Problems are a
    _ProblemIcon by the switch, and its shape and on/off show in the switch and shape buttons (user 2026-12-02)."""

    def __init__(self):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.words = QLabel()
        self.words.setTextFormat(Qt.TextFormat.RichText)  # its colour inline: a new state re-polishes nothing
        self.words.setStyleSheet("background: transparent; font-size: 12px; font-weight: 700;")
        row.addWidget(self.words)
        self._parts = ("", "", "")
        self.hide()

    def full_text(self) -> str:
        """The whole note, however little of it shows."""
        return self._parts[1]

    def text(self) -> str:
        """What the row shows."""
        return self._parts[0]

    def set_parts(self, short: str, full: str, colour: str) -> None:
        if self._parts == (short, full, colour):
            return
        self._parts = (short, full, colour)
        self.setVisible(bool(short))
        words = theme.MUTED if colour == theme.ACCENT else colour
        self.words.setText(f'<span style="color:{colour}">●</span>&nbsp; <span style="color:{words}">{html.escape(short)}</span>')
        self.setToolTip(full if full != short else "")


class FootLine(QPushButton):
    """The foot of Destinations: how the last stream went (a click opens its report) or, while live, the total
    upload. Painted, so a new number every second is one small repaint."""

    HIGH = 34

    def __init__(self):
        super().__init__("")
        self.short, self.dot, self.upload = "", "", ""
        self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0;"
                           f" min-height: {self.HIGH}px; max-height: {self.HIGH}px; }}")
        self.setFixedHeight(self.HIGH)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def set_last(self, text: str, short: str, dot: str) -> None:
        self.short, self.dot = short, dot
        self.setText(text)
        self.update()

    def set_upload(self, text: str) -> None:
        if text != self.upload:
            self.upload = text
            self.setAccessibleName(tt("Upload") + " " + text if text else "")
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(0, 0, self.width(), 1, QColor(theme.PANE_LINE))
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        metrics = QFontMetrics(font)
        line = QRectF(0, 1, self.width(), self.height() - 1)
        middle = Qt.AlignmentFlag.AlignVCenter
        if self.upload:
            p.setPen(QColor(theme.TEXT_BRIGHT))
            p.drawText(line, Qt.AlignmentFlag.AlignRight | middle, self.upload)
            p.setPen(QColor(theme.MUTED))
            p.drawText(line, Qt.AlignmentFlag.AlignLeft | middle, metrics.elidedText(
                tt("Upload"), Qt.TextElideMode.ElideRight,
                self.width() - metrics.horizontalAdvance(self.upload) - 10))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.dot or theme.MUTED))
            p.drawEllipse(QRectF(1, line.center().y() - 4, 8, 8))
            p.setPen(QColor(theme.TEXT if self.underMouse() or self.hasFocus() else theme.MUTED))
            room = self.width() - 18 - 20
            text = tt(self.text())
            if metrics.horizontalAdvance(text) > room and self.short:
                text = tt(self.short)
            p.drawText(line.adjusted(18, 0, -20, 0), Qt.AlignmentFlag.AlignLeft | middle,
                       metrics.elidedText(text, Qt.TextElideMode.ElideRight, room))
            p.drawPixmap(QPoint(self.width() - 13, round(line.center().y() - 6)),
                         icons.pixmap("chevron-right", theme.MUTED, 12, self.devicePixelRatioF()))
        p.end()


class _PlaceDrag:
    """A place's row: a press and a pull starts dragging it (LiveSide._place_mouse). Its own mouse handlers, not an
    event filter: a filter ran Python for every event of every row, the Garden check's open among them (its
    window's deactivation reaches each row: 54 ms frames on the PC, sweep 13, 2026-11-19)."""

    owner = None

    def _told(self, event) -> bool:
        owner = self.owner
        return owner is not None and owner._place_mouse(self, event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._told(event)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._told(event):
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._told(event)
        super().mouseReleaseEvent(event)


class _PlaceButton(_PlaceDrag, QPushButton):
    pass


class _PlaceBox(_PlaceDrag, QWidget):
    pass


class _PlacesBox(QWidget):
    """The list of places: a dragged place drops here (LiveSide._places_drop), with its own drag handlers."""

    owner = None

    def _told(self, event) -> bool:
        return self.owner is not None and self.owner._places_drag(event)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if not self._told(event):
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if not self._told(event):
            super().dragMoveEvent(event)

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        if not self._told(event):
            super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        if not self._told(event):
            super().dropEvent(event)


class LiveSide(QWidget):
    """The right-hand column: the big stream button, Record and Save clip, where it goes, and sound."""

    def __init__(self, on_live: Callable[[], None], on_record: Callable[[], None], on_clip: Callable[[], None],
                 on_destination: Callable[[str | None], None],
                 on_toggle: Callable[[str, bool], None] | None = None,
                 on_place: Callable[[str, str], None] | None = None,
                 on_settings: Callable[[], None] | None = None,  # unused: Settings is the header's gear
                 on_sound: Callable[[str, dict], None] | None = None,
                 on_sound_filters: Callable[[str], None] | None = None,
                 on_mic_first: Callable[[bool], None] | None = None,
                 on_camera: Callable[[], None] | None = None,
                 on_camera_settings: Callable[[], None] | None = None):
        """on_destination(id): open Settings on a place (None: the first, "new:<service>": add one).
        on_place(id, action): Edit mode's quick changes: "remove", "shape", "test"; and the order: "up",
        "down", or "to:N" (dragged to position N)."""
        super().__init__()
        self.on_destination = on_destination
        self.on_toggle = on_toggle or (lambda _id, _on: None)
        self.on_place = on_place or (lambda _id, _action: None)
        self.is_live = False
        self.editing = False
        self._places: list[Destination] = []
        self._levels: dict[str, str] = {}
        self.setFixedWidth(SIDE_WIDTH)
        root = self.root_box = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(GAP)
        # Chat (and any other Live panels) on top, as tall as the canvas; the Go live card at the bottom,
        # level with Blooms, Sound and Transitions (LiveStage sizes it with them).
        self.panel_slot = QVBoxLayout()
        self.panel_slot.setContentsMargins(0, 0, 0, 0)
        root.addLayout(self.panel_slot, 1)

        # The Destinations card (bottom right). Go live, Record and the Garden check sit in the window's
        # header (header_box); Clip, Screenshot and Virtual Cam in a small bar under the canvases (stage_bar).
        where_card = side_card()
        where = where_card.layout()
        where.setSpacing(0)
        self.header_box = QWidget()
        head = QHBoxLayout(self.header_box)
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(12)
        self.garden = GardenCheck()  # the status pill: the window places it in the middle of the top bar
        self.record = pill("", HEADER_RECORD_STYLE)
        self.record.setFixedHeight(HEADER_PILL_HEIGHT)
        self.record.setProperty("word", tt("Record"))
        self.record.setText(" " + tt("Record"))
        self.record.setAccessibleName(tr("Record"))
        self._record_icon(on=False, lit=False)
        self.record.setToolTip(tr("Record the canvases ticked in Recording Settings, to your recordings folder"))
        self.record.clicked.connect(on_record)
        # (Settings 0.8, user OK 12-23) a small ⌄ beside Record opens its menu with a click (right-click still does):
        # the one home for recordings, now that File keeps only the Settings File
        self.record_more = QPushButton()
        self.record_more.setObjectName("recordMore")
        self.record_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.record_more.setFixedSize(22, HEADER_PILL_HEIGHT)
        self.record_more.setIcon(icons.icon("chevron-down", theme.TEXT, 16))
        self.record_more.setIconSize(QSize(16, 16))
        self.record_more.setAccessibleName(tr("Recording menu"))
        self.record_more.setToolTip(tr("Record your screen, the last recording, another recording and the folder"))
        self.record_more.setStyleSheet(
            f"QPushButton#recordMore {{ background: transparent; border: none; border-radius: 11px; padding: 0px;"
            f" min-height: {HEADER_PILL_HEIGHT - 2}px; max-height: {HEADER_PILL_HEIGHT - 2}px; }}"
            f"QPushButton#recordMore:hover {{ background: {theme.RAISED}; }}")
        # (user 12-24) the ⌄ sits inside Record's pill, so it reads as Record's own menu
        self.record_more.setParent(self.record)
        self.record_more.setFixedSize(29, HEADER_PILL_HEIGHT - 8)
        self.record_more.setStyleSheet(
            f"QPushButton#recordMore {{ background: transparent; border: none; border-left: 1px solid {theme.EDGE};"
            f" border-radius: 0px; padding: 0px; min-height: 0px; }}"
            f"QPushButton#recordMore:hover {{ background: {theme.RAISED_HOVER};"
            " border-top-right-radius: 13px; border-bottom-right-radius: 13px; }")
        inside = QHBoxLayout(self.record)  # (no event filter: a layout keeps it at the pill's right edge)
        inside.setContentsMargins(0, 0, 1, 0)  # its arrow in the middle of the part right of the line
        inside.addStretch(1)
        inside.addWidget(self.record_more, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.record)
        # Shown only while recording: pause and carry on in the same file.
        self.on_pause: Callable[[], None] = lambda: None
        self.pause = pill("", HEADER_PAUSE_STYLE)
        self.pause.setFixedSize(HEADER_PILL_HEIGHT, HEADER_PILL_HEIGHT)
        self.pause.setIcon(icons.icon("pack:pause", theme.TEXT, 18))
        self.pause.setIconSize(QSize(18, 18))
        self.pause.setAccessibleName(tr("Pause"))
        self.pause.setToolTip(tr("Pause the recording. Resume carries on in the same file."))
        self.pause.clicked.connect(lambda: self.on_pause())
        self.pause.hide()
        head.addWidget(self.pause)
        self.on_unreachable: Callable[[], None] = lambda: None  # opens the Stream doctor
        self.unreachable = pill("", HEADER_WARN_STYLE)
        from sprigcast.app import status_mark

        self.unreachable.setIcon(QIcon(status_mark.mark_pixmap("bang", theme.WARN, 12)) if status_mark.marks_on()
                                 else _dot_icon(theme.WARN))  # (Color-Blind friendly: the "!" mark, Petal)
        self.unreachable.setFixedHeight(HEADER_PILL_HEIGHT)
        self.unreachable.clicked.connect(lambda: self.on_unreachable())
        self.unreachable.hide()
        head.addWidget(self.unreachable)
        self._unreachable_names: list[str] = []
        self.live = pill("", HEADER_GO_STYLE)
        self.live.setFixedHeight(HEADER_PILL_HEIGHT)
        self.live.setAccessibleName(tt("Go live"))
        self.live.setText(" " + tt("Go live"))
        self.live.setToolTip(tr("Go live on every place that's switched on"))
        self.live.setIcon(icons.icon("broadcast", GO_INK, 18))  # Version 1: the on-air waves
        self.live.setIconSize(QSize(18, 18))
        self.live.clicked.connect(on_live)
        head.addWidget(self.live)
        for w in (self.record, self.live):
            w.setFixedHeight(HEADER_PILL_HEIGHT)

        # Under the canvases: which canvases to show, then Clip, Screenshot and Virtual Cam.
        self.stage_bar = QWidget()
        bar_box = QVBoxLayout(self.stage_bar)
        bar_box.setContentsMargins(0, 7, 0, 7)  # (0.8) centred in the slim row
        bar_box.setSpacing(6)
        bar = self.bar_row = QHBoxLayout()
        bar.setSpacing(12)
        bar_box.addLayout(bar)
        self.on_view: Callable[[str], None] = lambda _view: None
        self.view_group = BarGroup()
        self.view_buttons: dict[str, QPushButton] = {}
        for key, label, icon_name, tip in VIEWS:
            button = self.view_group.add(label, icon_name, tip, checkable=True)
            button.clicked.connect(lambda _=False, k=key: self._view_clicked(k))
            self.view_buttons[key] = button
        bar.addWidget(self.view_group)
        self.view_slot = QHBoxLayout()  # (0.8) the transition chip sits beside the shapes (the window fills it)
        self.view_slot.setContentsMargins(0, 0, 0, 0)
        bar.addLayout(self.view_slot)
        bar.addStretch(1)  # (0.8) the tools on the right of the slim row over the pictures
        self.tools_group = BarGroup(track=False)
        self.clip = tool_disc("clip", CLIP_HUE, "", "Clip", checkable=True)
        self.clip.clicked.connect(on_clip)
        self._clip_on, self._clip_seconds = False, 30
        self.on_screenshot: Callable[[], None] = lambda: None
        self.screenshot = tool_disc("shutter", SHOT_HUE, "Screenshot every canvas, to your Screenshots folder",
                                    "Screenshot")
        self.screenshot.clicked.connect(lambda: self.on_screenshot())
        self.camera = tool_disc("camera", CAPTURE_HUE, "", "Virtual Cam", checkable=True)
        if on_camera is not None:
            self.camera.clicked.connect(on_camera)
        self.camera_settings = tool_disc("outline:gear", theme.HEADER_HUES["settings"], "Virtual camera settings: what it shows",
                                         "Virtual Cam Settings")
        if on_camera_settings is not None:
            self.camera_settings.clicked.connect(on_camera_settings)
        self.camera_box = ToolBox(self.camera, self.camera_settings)
        for w in (self.clip, self.screenshot, self.camera_box):
            self.tools_group.row.addWidget(w, 0, Qt.AlignmentFlag.AlignVCenter)
        for w in (self.camera, self.camera_settings, self.camera_box):
            w.setVisible(on_camera is not None)
        bar.addWidget(self.tools_group)
        # (user 2026-12-04 "add an option somewhere that if the chat is not there it can be added back") Chat, a
        # round lime disc like Clip's (user 2026-12-04 "do the same for the chat as well"), only while Chat isn't on
        # the Live screen: one press puts it back beside the canvas
        self.on_show_chat: Callable[[], None] = lambda: None
        self.chat_group = BarGroup(track=False)
        self.show_chat = tool_disc("chat", CHAT_HUE, "Show Chat beside the canvas", "Show Chat")
        self.chat_group.row.addWidget(self.show_chat, 0, Qt.AlignmentFlag.AlignVCenter)
        self.show_chat.clicked.connect(lambda: self.on_show_chat())
        self.chat_group.hide()
        bar.addWidget(self.chat_group)
        self.camera_note = QLabel("")
        self.camera_note.setWordWrap(True)
        self.camera_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.camera_note.setStyleSheet(f"color: {theme.WARN}; background: transparent;")
        self.camera_note.setVisible(False)
        self.camera_note.setOpenExternalLinks(True)  # "Open settings" for Windows camera privacy
        bar_box.addWidget(self.camera_note)
        self.set_camera(False)
        self.set_clip(False, 30)
        top = self.where_top = QHBoxLayout()
        top.setSpacing(4)  # snug: title, Details, Edit and + share a narrow card
        title = heading(tr("Destinations"))  # never cut: Details gives way (an icon) when the card is narrow
        top.addWidget(title, 1)
        # Version 1: an icon-only Add, last in the row (Details, Edit, +), its plus on a green tile.
        self.add_place = QPushButton()
        # The green tile alone, no button behind it (user 2026-12-02).
        self.add_place.setIcon(icons.press_tile_icon("add", theme.TOOL_TILES["add"], ADD_TILE))
        self.add_place.setIconSize(QSize(ADD_TILE, ADD_TILE))
        self.add_place.setFixedSize(ADD_TILE + 4, ADD_TILE + 4)
        self.add_place.setStyleSheet(theme.bare_icon_style(ADD_TILE))
        self.add_place.setAccessibleName(tr("Add"))
        self.add_place.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_place.setToolTip(tr("Add another place to stream"))
        self.add_menu = V1Menu("", self)
        # (V1 mockup 03, "+ Add": the logos as 24 px tiles, roomy rows, the names heavier)
        from sprigcast.app.menu_look import _BigIcons

        big = _BigIcons(24)
        big.setParent(self.add_menu)
        self.add_menu.setStyle(big)
        self.add_menu.setStyleSheet("QMenu::item { padding: 8px 40px 8px 8px; font-weight: 600; }"
                                    " QMenu::icon { padding-left: 8px; }")
        for key, label in SERVICE_CHOICES:
            # A turn later, once the menu has closed: Settings opened from inside the menu's click came up with
            # nothing for screen readers to read (no controls listed at all; PC, 2026-11-20). Sound's menus: #784.
            self.add_menu.addAction(platform_logos.icon(key, 24, "RT" if key == "custom" else label[:2]),
                                    tr(label)).triggered.connect(
                lambda _=False, k=key: QTimer.singleShot(0, self, lambda: on_destination(f"new:{k}")))
        self.add_menu.addSeparator()

        def show_all() -> None:  # after the menu has closed: a pop-up opened from inside a menu's click fights it
            def ask() -> None:
                from sprigcast.app.place_picker import pick_place

                key = pick_place(self.window())
                if key:
                    on_destination(f"new:{key}")
            QTimer.singleShot(0, self, ask)

        from sprigcast.output.stream import SHOW_ALL

        self.show_all_places = self.add_menu.addAction(tt(SHOW_ALL))
        self.show_all_places.triggered.connect(lambda _=False: show_all())
        self.add_place.clicked.connect(self._show_add_menu)
        QTimer.singleShot(ADD_MENU_READY_MS, self, self._ready_add_menu)  # (once the window has settled)
        # (user 2026-12-04: "a proper icon for details") its own tile beside Edit and +, as they are: an info mark
        # on blue; the word is its tooltip and its name for screen readers.
        self.details = QPushButton()
        self.details.setIcon(icons.press_tile_icon("info", theme.TOOL_TILES["details"], theme.EDIT_TILE))
        self.details.setIconSize(QSize(theme.EDIT_TILE, theme.EDIT_TILE))
        self.details.setFixedSize(theme.EDIT_TILE + 4, theme.EDIT_TILE + 4)
        self.details.setStyleSheet(theme.bare_icon_style(theme.EDIT_TILE))
        self.details.setAccessibleName(tt("Details"))
        self.details.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details.setToolTip(tr("Details: title, category and tags on Twitch, YouTube and Kick"))
        self.details.clicked.connect(lambda: on_destination("details"))
        top.addWidget(self.details)
        self.manage = QPushButton(tt("Edit"))
        self.manage.setStyleSheet(theme.LINK_STYLE)
        self.manage.setCursor(Qt.CursorShape.PointingHandCursor)
        self.manage.setToolTip(tr("Switch places on or off, remove them, or change their shape, right here"))
        self.manage.clicked.connect(lambda: self.set_editing(not self.editing))
        theme.edit_icon(self.manage)
        top.addWidget(self.manage)
        top.addWidget(self.add_place)
        where.addLayout(top)
        where.addSpacing(10)
        places_box = _PlacesBox()
        # Drag a place up or down the list to set its order (Edit mode has Move up and Move down too).
        places_box.setAcceptDrops(True)
        places_box.owner = self
        self.places_box = places_box
        self.drop_line = QFrame(places_box)  # where a dragged place lands
        self.drop_line.setStyleSheet(f"background: {theme.ACCENT}; border-radius: 1px;")
        self.drop_line.setFixedHeight(2)
        self.drop_line.hide()
        self._drag: tuple[str, object] | None = None  # (place id, where the press was)
        self.places = QVBoxLayout(places_box)
        self.places.setContentsMargins(0, 0, 0, 0)
        self.places.setSpacing(0)  # (a thin line between the places: _row_high)
        self.places_scroll = FitScroll(places_box, cap=PLACES_HEIGHT)
        where.addWidget(self.places_scroll)
        # (V1: no "All stream settings…" link in Edit: each place's gear and Settings → Stream reach everything)
        self.on_health: Callable[[], None] = lambda: None  # the Garden check opens the last stream's health
        where.addStretch(1)
        # How the last stream went, under the places: a click opens Stream health.
        self.last_stream = FootLine()
        self.last_stream.setCursor(Qt.CursorShape.PointingHandCursor)
        self.last_stream.setToolTip(tr("Stream health: how your last streams went"))
        self.last_stream.clicked.connect(lambda: self.on_health())
        self.last_stream.setVisible(False)
        self.last_stream.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        where.addWidget(self.last_stream)  # at the card's foot, edge to edge of its rows
        where.setContentsMargins(14, 8, 14, 1)  # (its foot sits on the card's edge)
        self.where_card = where_card  # LiveStage puts it at the end of the row under the canvas
        self.place_rows: dict[str, tuple[QLabel, QLabel, QLabel, QCheckBox]] = {}
        self.place_tools: dict[str, dict[str, QPushButton]] = {}
        self.place_problems: dict[str, _ProblemIcon] = {}
        self._shape_key: tuple | None = None

        from sprigcast.app.sound_card import SoundCard

        sound_card = side_card()
        self.sound = SoundCard(on_sound or (lambda _id, _changes: None), on_sound_filters or (lambda _id: None),
                               on_mic_first)
        # A long sound list (Edit shows all of them) scrolls inside its card instead of pushing the
        # panels below (Chat, Transitions) off the bottom of the window.
        # A short list sits at the top, its title level with Blooms and Transitions; a long one fills the card.
        self.sound_scroll = FitScroll(self.sound)
        sound_card.layout().addWidget(self.sound_scroll, 1, Qt.AlignmentFlag.AlignTop)
        self.sound.on_fills = self._sound_fills
        self.sound_card = sound_card  # LiveStage shows it under the canvas, beside Blooms and Transitions
        self._sound_fills(True)

        # Panels you choose for Live (chat, activity feed...) go in panel_slot, above (app/panels.py).
        self.stats = QLabel("")
        self.stats.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        self.stats.setWordWrap(True)
        self.stats.hide()  # the stats strip along the bottom of the window shows these now
        root.addWidget(self.stats)

    # The buttons ------------------------------------------------------------------------


    def _sound_fills(self, fills: bool) -> None:
        """Sound's tiles share the whole card; Edit's list keeps its own height, at the top."""
        self.sound_scroll.fills = fills
        self.sound_scroll.setSizePolicy(QSizePolicy.Policy.Preferred,
                                        QSizePolicy.Policy.Expanding if fills else QSizePolicy.Policy.Maximum)
        self.sound_card.layout().setAlignment(self.sound_scroll, Qt.AlignmentFlag(0) if fills else Qt.AlignmentFlag.AlignTop)
        self.sound_scroll._fit()

    low = False  # a short window (LiveStage._bottom_height): closer, lower rows, so four places still show whole

    def set_low(self, on: bool) -> None:
        if on == self.low:
            return
        self.low = on
        self.places.setSpacing((4 if on else 6) if self.editing else 0)
        for box in self.where_card.findChildren(QPushButton, "placeRow"):
            if not self.editing:
                self._row_high(box)
        self.places_scroll._fit()

    def set_places_bare(self, bare: bool) -> None:
        """(0.8, Petal's flat plan) under 1100 px wide, Destinations shows each place's logo and switch alone; the name
        is in the row's tooltip."""
        if bare == getattr(self, "places_bare", False):
            return
        self.places_bare = bare
        for _tile, name, _note, _switch in getattr(self, "place_rows", {}).values():
            name.setVisible(not bare)

    def _row_high(self, box: QPushButton) -> None:
        """A destination's line at its height: flat on the card, a thin line under all but the last, a soft fill only
        under the pointer."""
        high = 34 if self.low else 44
        last = not self._places or box.property("place_id") == self._places[-1].id
        line = "" if last else f" border-bottom: 1px solid {theme.PANE_LINE};"
        box.setStyleSheet(f"#placeRow {{ background: transparent; border: none;{line}"
                          f" border-radius: 0px; padding: 0; text-align: left; min-height: {high}px;"
                          f" max-height: {high}px; }}#placeRow:hover {{ background: {theme.RAISED}; }}")
        box.setFixedHeight(high)

    def set_last_stream(self, record) -> None:
        """ "Last stream: smooth", or "bumpy · 12 drops" (app/health.HealthRecord; None hides it)."""
        self._has_last = record is not None
        if record is None:
            self.last_stream.setVisible(bool(self.last_stream.upload))
            return
        level, _line = record.verdict()
        # A stream with no drops and no reconnects read "bumpy" for a few late frames at Go Live (Maple, build 9
        # Mac, 2026-12-11): "bumpy" only when it really was (health.verdict "bad"); a few bumps say what they were,
        # short enough for the Destinations card's narrowest width.
        def drops(count: int) -> str:
            return tr("{count} drop", count=count) if count == 1 else tr("{count} drops", count=count)

        # (user 2026-12-17 "it is misleading") each word names what happened: "bumpy" only for lost frames
        if level == "good":
            how = tr("smooth")
        elif level == "bad" and record.lossy:
            how = tr("bumpy") + (f"  ·  {drops(record.dropped)}" if record.dropped else "")
        elif level == "bad":  # a place lost its connection and didn't come back quickly
            how = tr("connection lost")
        elif record.quick_comebacks():  # a place that blinked and came back by itself (user 2026-12-17)
            n = record.quick_comebacks()
            how = tr("1 quick reconnect") if n == 1 else tr("{count} quick reconnects", count=n)
        elif record.dropped:
            how = drops(record.dropped)
        elif record.stuttered:
            from sprigcast.app.busy_pc import MACHINE  # (Maple, build 19: "PC hitches" on a Mac)

            how = (tr("{count} {machine} hitch", count=record.hitches, machine=MACHINE) if record.hitches == 1 else
                   tr("{count} {machine} hitches", count=record.hitches, machine=MACHINE))
        else:
            how = tr("bitrate lowered")
        dot = {"good": theme.ACCENT, "warning": theme.WARN}.get(level, theme.BAD)
        self.last_stream.set_last(tr("Last stream: {how}", how=how), how[:1].upper() + how[1:], dot)
        self.last_stream.setVisible(True)

    def _show_upload(self) -> None:
        """While live, the foot adds up what goes to every place."""
        import re

        rates = [int(m.group(1)) for m in (re.search(r"(\d+) kbps", p.note) for p in self._places) if m] if self.is_live else []
        self.last_stream.set_upload(f"{sum(rates) / 1000:.1f} Mbps" if rates else "")
        self.last_stream.setVisible(bool(rates) or getattr(self, "_has_last", False))

    def set_live(self, live: bool) -> None:
        self.is_live = live
        self._show_upload()
        self.add_place.setEnabled(not live)
        if live and self.editing:
            self.set_editing(False)
        self.manage.setEnabled(not live)
        for *_, switch in self.place_rows.values():
            switch.setToolTip((tr(SWITCH_TIP_LIVE) if live else tr(SWITCH_TIP)))  # live: ends or starts just this place
        self.live.setAccessibleName(tt("End stream") if live else tt("Go live"))
        self.live.setToolTip(tr("Live. Click to end the stream.") if live else tr("Go live on every place that's switched on"))
        self.live.setStyleSheet(HEADER_END_STYLE if live else HEADER_GO_STYLE)
        self._live_word = tt("End stream") if live else tt("Go live")
        self.live.setText("" if getattr(self, "_header_bare", False) else " " + self._live_word)
        self.live.setIcon(icons.icon("broadcast", "#ffffff" if live else GO_INK, 18))
        # while live the waves blink, the same cheap swap as Record's dot (two cached icons, one small repaint)
        blink = getattr(self, "_live_blink", None)
        if live:
            if blink is None:
                blink = QTimer(self.live)
                blink.setInterval(500)
                blink.timeout.connect(self._live_blink_step)
                self._live_blink = blink
            self._live_dim = False  # starts pink
            blink.start()
        elif blink is not None:
            blink.stop()
        self.unreachable.setVisible(bool(self._unreachable_names) and not live)

    def _live_blink_step(self) -> None:
        self._live_dim = not getattr(self, "_live_dim", False)
        self.live.setIcon(icons.icon("broadcast", LIVE_BLINK if self._live_dim else "#ffffff", 18))

    def set_unreachable(self, names: list[str], why: str = "", text: str | None = None) -> None:
        """The places whose server wouldn't connect when last tried, named beside Go live (hidden while live:
        Destinations shows each place's health then). Go live still sends to the others."""
        self._unreachable_names = list(names)
        if names:
            text = tt(text) if text else (tt("{name} won't connect", name=names[0]) if len(names) == 1 else
                                          tt("{count} places won't connect", count=len(names)))  # short status: Title Case
            self.unreachable.setText("  " + text)
            self.unreachable.setToolTip((tr(why) + "\n\n" if why else "") +
                                        tr("Go live still sends to the others. Click for the Stream doctor."))
        self.unreachable.setVisible(bool(names) and not self.is_live)
    def set_view(self, view: str, choices: bool) -> None:
        """Which canvases the stage shows ("both", "horizontal", "vertical"); no choice with one canvas."""
        for key, button in self.view_buttons.items():
            button.setChecked(key == view)
        self.view_group.setVisible(choices)

    def _view_clicked(self, view: str) -> None:
        for key, button in self.view_buttons.items():
            button.setChecked(key == view)
        self.on_view(view)

    def set_camera(self, on: bool, error: str = "") -> None:
        """Camera on (highlighted, not pink: pink is only for Live and Recording), or off with a short reason."""
        self.camera.setToolTip((tr("Virtual camera on. Click to turn it off.") if on else tr("Virtual camera: show SprigCast as a camera in Zoom, Discord, TikTok LIVE Studio…")))
        self.camera.setChecked(on)
        from sprigcast.output.virtualcam import PRIVACY_HINT, PRIVACY_PAGE

        if error == PRIVACY_HINT:
            error = (f'{error} <a href="{PRIVACY_PAGE}" style="color: {theme.ACCENT};">Open settings</a>')
        self.camera_note.setText(error)
        self.camera_note.setVisible(bool(error) and not on)

    def set_header_bare(self, bare: bool) -> None:
        """The header's last saving in a half-screen window (Version 1): Record shows its dot alone (its tooltip
        says what it does) and Go live gives up a little of its width."""
        if bare == getattr(self, "_header_bare", False):
            return
        self._header_bare = bare
        # (0.8) a small window: Record and Go Live show their icons alone; their tooltips say what each does
        self.record.setText("" if bare else " " + str(self.record.property("word")))
        self.live.setText("" if bare else " " + getattr(self, "_live_word", tt("Go live")))

    def _record_icon(self, on: bool, lit: bool) -> None:
        """The icon pack's Record (Version 1): white on pink while recording, pink while paused."""
        # Petal's final record-icon mockups: the pack's plain Record icon, white on the pink button while recording.
        # Waiting: plain ink (a red dot "look like its actively recording": user 2026-12-04)
        colour = RECORD_BLINK if lit else theme.TEXT  # plain ink while waiting; red when recording
        self.record.setIcon(icons.icon("record", colour, 20))
        self.record.setIconSize(QSize(20, 20))
        # (user 2026-12-04) while recording the dot blinks red / the button's plain ink once a second: two cached icons
        # swapped on a 500 ms timer, one small button repainted, nothing else (no fade, no per-frame drawing)
        blink = getattr(self, "_record_blink", None)
        if lit:
            if blink is None:
                blink = QTimer(self.record)
                blink.setInterval(500)
                blink.timeout.connect(self._record_blink_step)
                self._record_blink = blink
            self._blink_red = True
            blink.start()
        elif blink is not None:
            blink.stop()

    def _record_blink_step(self) -> None:
        self._blink_red = not getattr(self, "_blink_red", False)
        self.record.setIcon(icons.icon("record", RECORD_BLINK if self._blink_red else theme.TEXT, 20))

    def set_recording(self, on: bool, paused: bool = False) -> None:
        """The button always says Record: pink means on (and plain again while paused). Pause shows beside it
        while recording."""
        lit = on and not paused
        self.record.setStyleSheet(HEADER_RECORDING_STYLE if lit else HEADER_RECORD_STYLE)
        self.record.setProperty("word", tt("Paused") if paused else (tt("Recording") if on else tt("Record")))
        if not getattr(self, "_header_bare", False):
            self.record.setText(" " + str(self.record.property("word")))
        self._record_icon(on, lit)
        self.record.setToolTip((tr("Paused. Click to stop and save.") if paused else (tr("Recording. Click to stop.") if on else tr("Record the canvases ticked in Recording Settings, to your recordings folder"))))
        self.pause.setVisible(on)
        self.pause.setIcon(icons.icon("pack:pause", PAUSED_INK if paused else theme.TEXT, 18))
        self.pause.setAccessibleName(tr("Resume") if paused else tr("Pause"))
        self.pause.setToolTip(tr("Resume: carry on in the same file") if paused
                              else tr("Pause the recording. Resume carries on in the same file."))
        self.pause.setStyleSheet(HEADER_RESUME_STYLE if paused else HEADER_PAUSE_STYLE)

    def set_clip(self, on: bool, seconds: int) -> None:
        """The button always says Clip: highlighted when ready (a click saves the last `seconds`)."""
        self._clip_on, self._clip_seconds = on, seconds
        self.clip.setToolTip((tr("Clips on. Click to save the last {seconds} s (length and shapes: Settings → Recording)", seconds=seconds) if on else tr("Get clips ready: SprigCast keeps the last {seconds} s, so Clip can save it", seconds=seconds)))
        self.clip.setChecked(on)

    def clip_saved(self, files: int) -> None:
        """A short flash of the button (the status bar names the files); the label stays Clip."""
        from PySide6.QtCore import QTimer

        if files:
            self.clip.setChecked(False)
            QTimer.singleShot(250, self, lambda: self.set_clip(self._clip_on, self._clip_seconds))

    # Destinations ---------------------------------------------------------------------------

    def _show_add_menu(self) -> None:
        # popup, not exec: no second event loop inside the click. Made ready ahead (_ready_add_menu) too: its first
        # open made, styled and measured it then and there, 67 ms on the PC while live (2026-11-18).
        self._ready_add_menu()
        # Its right edge under the button's (the + is last in the row, at the card's right edge).
        corner = self.add_place.mapToGlobal(self.add_place.rect().bottomRight())
        self.add_menu.popup(corner - QPoint(self.add_menu.sizeHint().width() - 1, 0))

    def _ready_add_menu(self) -> None:
        """The + Add menu styled, measured and given its window, once, before it's first wanted."""
        import shiboken6

        if getattr(self, "_add_menu_ready", False) or not shiboken6.isValid(self.add_menu):
            return
        self._add_menu_ready = True
        self.add_menu.ensurePolished()
        self.add_menu.adjustSize()
        # create(), not winId(): winId() marks it native, which makes its parent and the parent's other
        # children native too, and a native parent window warned "must be a top level window" (PC soak 2026-11-18).
        self.add_menu.create()

    def set_editing(self, on: bool) -> None:
        """Edit mode (V1): each place on its own raised card with a drag handle, its shape (Horizontal | Vertical),
        its gear and Remove, without leaving Live. Order by dragging; Twitch's test mode is in its gear."""
        self.editing = on and not self.is_live
        theme.edit_icon(self.manage, self.editing)
        self.show_destinations(self._places, self._levels)
        # (Lichen, build 19, 1085x675) Edit's rows are wider than the everyday ones: the card asks for their width,
        # or Remove was cut off at the card's edge; Sound beside it gives the room.
        stage = self.parentWidget()
        while stage is not None and not hasattr(stage, "_set_least"):
            stage = stage.parentWidget()
        if stage is not None:
            stage._set_least()

    def edit_rows_least(self) -> int:
        """How wide the card must be for Edit's rows to show whole (0 when not editing)."""
        if not self.editing or not self.place_rows:
            return 0
        rows = [self.places.itemAt(i).widget() for i in range(self.places.count())]
        need = max((r.minimumSizeHint().width() for r in rows if r is not None), default=0)
        if not need:
            return 0
        card = self.where_card
        edges = max(0, card.width() - self.places_scroll.viewport().width()) if card.width() > 0 else 0
        edges = max(edges, 2 * 14 + self.places_scroll.verticalScrollBar().sizeHint().width())
        return need + edges

    def show_destinations(self, places: list[Destination], levels: dict[str, str]) -> None:
        """levels: destination id -> health level ("good", "warning", "bad", "idle", "off")."""
        self._places, self._levels = list(places), dict(levels)
        self._show_upload()
        self.places.setSpacing((4 if self.low else 6) if self.editing else 0)
        shape = ([p.id for p in places], self.editing)
        if shape != self._shape_key:
            self._shape_key = shape
            while self.places.count():
                item = self.places.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    # (into a hidden holder, never no parent: see live_panel._rebuild, Dew V1 row 15)
                    widget.hide()
                    widget.setParent(theme.spare_holder())
                    widget.deleteLater()
            self.place_rows, self.place_tools, self.place_problems = {}, {}, {}
            self._row_shown: dict[str, tuple] = {}
            if not places:
                empty = QPushButton(tt("Add a Destination"))  # (user 12-22: Destinations is the name)
                # (Petal 12-25) the main step on an empty pane: a green raised button that hugs its words, at the
                # list's left edge, not a dark bar across the pane
                empty.setIcon(icons.icon("plus", "#0c2b1a", 14))  # the words' ink on the green
                empty.setStyleSheet(theme.button_style(15, "5px 14px") + theme.SAVE_COLORS)
                empty.setCursor(Qt.CursorShape.PointingHandCursor)
                empty.clicked.connect(self._show_add_menu)
                self.places.addWidget(empty, 0, Qt.AlignmentFlag.AlignLeft)
            for place in places:
                row = self._place_row(place)
                self.places.addWidget(row)
                row.show()  # now, so the list measures its rows straight away
            # Edit rows are taller: room for three, and the wheel moves a whole row at a time.
            self.places_scroll.cap_rows = (self.places, 3 if self.editing else 4) if places else None
            self.places_scroll._fit()
        from sprigcast.app.destinations import HEALTH_COLORS

        shown = getattr(self, "_row_shown", None)
        if shown is None:
            shown = self._row_shown = {}
        for place in places:
            tile, name, note, switch = self.place_rows[place.id]
            level = levels.get(place.id, "idle" if place.on else "off")
            colour = HEALTH_COLORS.get(level, HEALTH_COLORS['idle'])
            # No words for Ready, Off or the shape (the switch and shape buttons say them); a problem is an icon by
            # the switch with the why on hover; live, a dot and a word there, its bitrate and the why on hover.
            blocked = place.note.startswith(("Needs", "The "))  # can't go live at all: an error
            problem = ("error" if blocked or level == "bad" else
                       "warning" if place.note == "Won't connect" or level == "warning" else "")
            why = tr(_sentence(place.note))
            if place.detail:
                why += f"\n{tr(place.detail)}"
            live_words = ""
            if "kbps" in place.note:
                live_words = {"good": tr("Good"), "warning": tr("Slow"), "bad": tr("Poor")}.get(level, "")
                problem = ""  # (the word and its colour say it; the hover tells why)
            text = (live_words, why, colour, problem)
            key = (place.on, self.is_live, place.name, text, place.canvas, place.test)
            if switch.isChecked() != place.on:  # (also a switch flipped by hand that didn't take: it goes back)
                switch.blockSignals(True)
                switch.setChecked(place.on)
                switch.blockSignals(False)
            if shown.get(place.id) == key:
                continue  # every second while live: a restyle re-polishes the row (532 ms once on the PC)
            before = shown.get(place.id)
            shown[place.id] = key
            switch.setToolTip((tr(SWITCH_TIP_LIVE) if self.is_live else tr(SWITCH_TIP)))
            if name.text() != place.name:
                name.setText(place.name)
            if before is None or before[0] != place.on:
                name.setStyleSheet(f"color: {theme.TEXT_BRIGHT if place.on else theme.TEXT}; font-weight: 600;"
                                   " background: transparent;")
            note.set_parts(text[0], text[1], text[2])
            self.place_problems[place.id].set_problem(text[3], text[1] if text[3] else "")
            tools = self.place_tools.get(place.id)
            if tools:
                for shape in ("horizontal", "vertical"):
                    tools[shape].setChecked(place.canvas == shape)

    def _place_row(self, place: Destination) -> QWidget:
        if not self.editing:
            box = _PlaceButton()
            # The row's height in the style sheet too: the app's QPushButton min-height would win at polish.
            box.setObjectName("placeRow")  # a raised row with the card's edge, as the sounds beside it
            box.setCursor(Qt.CursorShape.PointingHandCursor)
            box.setToolTip(place.name + "\n" + tr("Open this place's settings"))
            box.clicked.connect(lambda _=False, pid=place.id: self.on_destination(pid))
        else:
            box = _PlaceBox()
            box.setObjectName("placeEdit")  # Edit: each place on its own raised card
            box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            box.setStyleSheet(f"#placeEdit {{ background: {theme.RAISED}; border: 1px solid {theme.CARD_EDGE};"
                              " border-radius: 14px; }")
            box.setCursor(Qt.CursorShape.OpenHandCursor)
            box.setToolTip(place.name + "\n" + tr("Drag to reorder"))
        box.owner = self  # a press and a pull starts dragging it (_PlaceDrag)
        outer = QVBoxLayout(box)
        outer.setContentsMargins(*((6, 8, 8, 8) if self.editing else (2, 0, 2, 0)))
        outer.setSpacing(10 if self.editing else 6)
        line = QHBoxLayout()
        line.setSpacing(5 if self.editing else 12)
        if self.editing:
            grip = QLabel()
            grip.setPixmap(icons.pixmap("grip", theme.MUTED, 16, max(2.0, self.devicePixelRatioF())))
            grip.setStyleSheet("background: transparent;")
            grip.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            line.addWidget(grip)
        tile = QLabel()
        logo = 26
        tile.setFixedSize(logo, logo)
        tile.setPixmap(platform_logos.tile(place.service, logo, place.name[:2], theme.RAISED_HOVER, theme.TEXT,
                                           ratio=max(2.0, self.devicePixelRatioF())))
        tile.setAccessibleName(place.name)
        tile.setStyleSheet("background: transparent;")
        name, note = Elided(), _PlaceNote()
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # a long name is cut, never the switch
        name.setMinimumWidth(40)
        # (mockup: heavy) (user 2026-12-25 "destination text seem small") 14 px, as Sound's names
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; font-weight: 700; font-size: 14px;")
        for label in (tile, name):  # (not the note: its hover tells the whole problem)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        switch = Switch()
        switch.setCursor(Qt.CursorShape.PointingHandCursor)
        switch.setToolTip((tr(SWITCH_TIP_LIVE) if self.is_live else tr(SWITCH_TIP)))
        switch.toggled.connect(lambda on, pid=place.id: self.on_toggle(pid, on))
        problem = _ProblemIcon()
        self.place_problems[place.id] = problem
        line.addWidget(tile)
        line.addWidget(name, 1)
        line.addWidget(note)
        line.addWidget(problem)
        tools_at = line.count()  # (Dew's sweep 45) Edit's tools go on this line, in place of the switch
        line.addWidget(switch)
        outer.addLayout(line)
        # (Dew, build 16) shown only once placed: shown before, it flashed as a window of its own on Windows
        switch.setVisible(not self.editing)  # Edit arranges places; on and off is the everyday view's
        # One line high in Edit too: the tools on a second line made each place twice as tall, and the card showed
        # under two of them. A QPushButton sizes to its text, not its layout: give it the row's height.
        if self.editing:
            box.setFixedHeight(50)
        else:
            box.setProperty("place_id", place.id)  # (the last one has no line under it)
            self._row_high(box)
        self.place_rows[place.id] = (tile, name, note, switch)
        name.setVisible(not getattr(self, "places_bare", False))  # (0.8: under 1100 the logo says it, in Edit too)
        box.setProperty("place_id", place.id)
        if self.editing:
            tools_row = QHBoxLayout()
            tools_row.setContentsMargins(0, 0, 0, 0)
            tools_row.setSpacing(4)
            tools: dict[str, QPushButton] = {}

            def group() -> QHBoxLayout:
                frame = QFrame()
                frame.setObjectName("placeTools")
                frame.setStyleSheet(f"#placeTools {{ background: {theme.CHROME}; border: 1px solid {theme.CARD_EDGE};"
                                    " border-radius: 11px; }")
                row = QHBoxLayout(frame)
                row.setContentsMargins(2, 2, 2, 2)
                row.setSpacing(2)
                tools_row.addWidget(frame)
                return row

            def tool(row: QHBoxLayout, key: str, icon_name: str, tip: str, colour: str = theme.TEXT) -> QPushButton:
                b = QPushButton()
                b.setStyleSheet(SEG_TOOL_STYLE)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setToolTip(tr(tip))
                b.setAccessibleName(tr(tip))
                b.setIcon(icons.icon(icon_name, colour, 16))
                b.setIconSize(QSize(16, 16))
                tools[key] = b
                row.addWidget(b)
                return b

            shapes = group()
            for shape, icon_name in (("horizontal", "landscape"), ("vertical", "portrait")):
                b = tool(shapes, shape, icon_name, shape.capitalize())
                b.setCheckable(True)
                b.setChecked(place.canvas == shape)
                b.clicked.connect(lambda _=False, pid=place.id, s=shape: self._pick_shape(pid, s))
            ends = group()
            tool(ends, "settings", "gear", "Key, bitrate and everything else").clicked.connect(
                lambda _=False, pid=place.id: self.on_destination(pid))
            remove = tool(ends, "remove", "trash", "Remove this place", theme.BAD)
            remove.clicked.connect(lambda _=False, pid=place.id, b=remove: self._remove_clicked(pid, b))
            line.insertLayout(tools_at, tools_row)
            self.place_tools[place.id] = tools
        return box

    # Dragging places into order ---------------------------------------------------------------

    def _places_drag(self, event) -> bool:
        """A drag over the list of places (_PlacesBox): True when it was a place's, handled here."""
        kind = event.type()
        if kind in (QEvent.Type.DragEnter, QEvent.Type.DragMove) and event.mimeData().hasFormat(PLACE_MIME):
            event.acceptProposedAction()
            self._show_drop(self.drop_index(event.position().y()))
            return True
        if kind == QEvent.Type.DragLeave:
            self.drop_line.hide()
            return True
        if kind == QEvent.Type.Drop and event.mimeData().hasFormat(PLACE_MIME):
            self.drop_line.hide()
            place_id = bytes(event.mimeData().data(PLACE_MIME)).decode()
            self.move_place(place_id, self.drop_index(event.position().y()))
            event.acceptProposedAction()
            return True
        return False

    def _place_mouse(self, row: QWidget, event) -> bool:
        """A mouse event on a place's row (_PlaceDrag): True when it started a drag (the row then ignores it)."""
        kind = event.type()
        place_id = row.property("place_id")
        if place_id and len(self._places) > 1:
            if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._drag = (place_id, event.position().toPoint())
            elif kind == QEvent.Type.MouseMove and self._drag and event.buttons() & Qt.MouseButton.LeftButton:
                from PySide6.QtWidgets import QApplication

                if (event.position().toPoint() - self._drag[1]).manhattanLength() >= QApplication.startDragDistance():
                    self._start_drag(row, self._drag[0])
                    return True
            elif kind == QEvent.Type.MouseButtonRelease:
                self._drag = None
        return False

    def _start_drag(self, row: QWidget, place_id: str) -> None:
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDrag

        self._drag = None
        data = QMimeData()
        data.setData(PLACE_MIME, place_id.encode())
        drag = QDrag(row)
        drag.setMimeData(data)
        drag.setPixmap(row.grab())
        drag.setHotSpot(row.mapFromGlobal(row.cursor().pos()))
        drag.exec(Qt.DropAction.MoveAction)
        if isinstance(row, QPushButton):
            row.setDown(False)  # the press went to the drag: no click, and the row isn't left pressed

    def drop_index(self, y: float) -> int:
        """Where a place dropped at height y goes: 0 is the top of the list."""
        rows = [self.places.itemAt(i).widget() for i in range(self.places.count())]
        rows = [r for r in rows if r is not None and r.property("place_id")]
        return sum(1 for r in rows if y > r.geometry().center().y())

    def _show_drop(self, index: int) -> None:
        rows = [self.places.itemAt(i).widget() for i in range(self.places.count())]
        rows = [r for r in rows if r is not None and r.property("place_id")]
        if not rows:
            return
        gap = self.places.spacing() // 2 + 1
        y = rows[index].geometry().top() - gap if index < len(rows) else rows[-1].geometry().bottom() + gap
        self.drop_line.setGeometry(0, max(0, y), self.places_box.width(), 2)
        self.drop_line.show()
        self.drop_line.raise_()

    def move_place(self, place_id: str, index: int) -> None:
        """Put a place at `index` in the list (counted before it's taken out)."""
        order = [p.id for p in self._places]
        if place_id not in order:
            return
        at = order.index(place_id)
        to = index - 1 if index > at else index
        if to != at:
            self.on_place(place_id, f"to:{to}")

    def _pick_shape(self, place_id: str, shape: str) -> None:
        """Horizontal | Vertical: picking the other one swaps the place's canvas; the shown one stays picked."""
        place = next((p for p in self._places if p.id == place_id), None)
        if place is not None and place.canvas != shape:
            self.on_place(place_id, "shape")
        else:
            self.place_tools.get(place_id, {}).get(shape) and self.place_tools[place_id][shape].setChecked(True)

    def _remove_clicked(self, place_id: str, button: QPushButton) -> None:
        """First click asks (the bin turns red: "Remove?"), the second removes."""
        if button.text() != tr("Remove?"):
            button.setIcon(QIcon())
            button.setText(tr("Remove?"))
            button.setStyleSheet(SURE_STYLE)
            return
        self.on_place(place_id, "remove")

    # Sound --------------------------------------------------------------------------------

    def show_sound(self, sources: list, waiting: int = 0) -> None:
        """Sound items for every audio source shown in Live (see app/sound_card.py); `waiting` are left out
        because no bloom they're in is on air."""
        self.sound.show_sound(sources, waiting)

    def set_levels(self, levels: dict[str, tuple[float, float]]) -> None:
        self.sound.set_levels(levels)


class StageCard(QFrame):
    """The rounded card that holds the program previews."""

    def __init__(self):
        super().__init__()
        self.setObjectName("stageCard")
        # (0.8) the well the pictures sit in: the window's deepest colour, flat, so the pictures stand out
        self.setStyleSheet(theme.flat_pane("stageCard", theme.BG) + "#stageCard QSplitter::handle { background: transparent; }")
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(STAGE_PAD, 0, STAGE_PAD, STAGE_PAD)
        self.root.setSpacing(0)
        self.holder = QVBoxLayout()  # the main window puts its canvas splitter in here
        self.holder.setContentsMargins(0, 0, 0, 0)
        self.root.addLayout(self.holder, 1)
        # While live: a small banner over the top of the stage when a destination reconnects or
        # auto-pilot has lowered its bitrate (it floats, so the canvases never jump).
        self.notice = QLabel("", self)
        self.notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.notice.hide()
        # (user 2026-12-04 "center it under the horizontal canvas") the bar under the canvases sits centred under
        # the horizontal canvas, not the whole card: `anchor` gives that canvas's preview (None: centred on the card)
        self.anchor: Callable[[], QWidget | None] = lambda: None
        self.bar_row = QHBoxLayout()
        self.bar_row.setContentsMargins(0, 0, 0, 0)
        self.bar_row.setSpacing(0)
        self._lead = QSpacerItem(0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.bar_row.addItem(self._lead)
        self._bar: QWidget | None = None

    def set_bar(self, bar: QWidget) -> None:
        """(0.8) The slim row over the pictures: shapes and the transition on the left, the tools on the right."""
        self._bar = bar
        self.bar_row.addWidget(bar, 1)
        self.bar_row.setContentsMargins(0, 0, 0, 0)
        bar.setMinimumHeight(BAR_HEIGHT)
        self.root.insertLayout(0, self.bar_row)

    def center_bar(self) -> None:
        """(0.8) The bar spans the stage's top now: nothing to centre."""



    def show_muted(self, name: str, unmute: Callable[[], None] | None = None) -> None:
        """(upgrade Q1) "You're Muted": an amber note at the top of the canvases when a muted mic hears you talk
        on air, with Unmute beside the words. It goes away after 10 s, or at once on Unmute or ×."""
        note = getattr(self, "muted_note", None)
        if note is None:
            note = self.muted_note = QFrame(self)
            note.setObjectName("mutedNote")
            note.setStyleSheet(
                f"#mutedNote {{ background: {theme.CHROME}; border: 1px solid {theme.WARN}; border-radius: 18px; }}"
                f"#mutedNote QLabel {{ background: transparent; color: {theme.WARN}; font-weight: 800; }}"
                f"#mutedNote QLabel#mutedWords {{ color: {theme.TEXT}; font-weight: 600; }}")
            row = QHBoxLayout(note)
            row.setContentsMargins(14, 4, 6, 4)
            row.setSpacing(8)
            icon = QLabel()
            icon.setPixmap(icons.icon("mic", theme.WARN, 16).pixmap(16, 16))
            row.addWidget(icon)
            title = QLabel(tt("You're Muted"))
            row.addWidget(title)
            note.words = QLabel()
            note.words.setObjectName("mutedWords")
            row.addWidget(note.words)
            note.unmute = QPushButton(tt("Unmute"))
            note.unmute.setCursor(Qt.CursorShape.PointingHandCursor)
            note.unmute.setFixedHeight(26)
            note.unmute.setStyleSheet(
                f"QPushButton {{ background: {theme.WARN}; color: #1b1405; border: none; border-radius: 13px;"
                " padding: 3px 14px; font-weight: 800; }")
            row.addWidget(note.unmute)
            close = QPushButton()
            close.setIcon(icons.icon("close", theme.LABEL, 14))
            close.setIconSize(QSize(14, 14))
            close.setAccessibleName(tt("Close"))
            close.setToolTip(tt("Close"))
            close.setCursor(Qt.CursorShape.PointingHandCursor)
            close.setFixedSize(26, 26)
            close.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-radius: 13px; }}"
                                f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; }}")
            close.clicked.connect(note.hide)
            row.addWidget(close)
            note.timer = QTimer(note)
            note.timer.setSingleShot(True)
            note.timer.timeout.connect(note.hide)
            note.unmute.clicked.connect(lambda: (note.hide(), note.act and note.act()))
        note.act = unmute
        note.unmute.setVisible(unmute is not None)
        note.words.setText(tr("{name} hears you talking.", name=name))
        note.setAccessibleName(tr("You're muted. {name} hears you talking but is muted.", name=name))
        self._place_muted()
        note.show()
        note.raise_()
        note.timer.start(10_000)

    def _place_muted(self) -> None:
        note = getattr(self, "muted_note", None)
        if note is None:
            return
        note.adjustSize()
        width = min(note.sizeHint().width(), max(160, self.width() - 80))
        note.resize(width, max(36, note.sizeHint().height()))
        top = 56 + (self.notice.height() + 8 if self.notice.isVisible() else 0)  # under the place banner
        note.move((self.width() - width) // 2, top)

    def set_notice(self, text: str, level: str = "warning") -> None:
        """Show (or with "" hide) the banner: amber for a lowered bitrate, red while reconnecting, green for a
        moment once a place is back."""
        if not text:
            self.notice.hide()
            return
        shown = ({"bad": "⟳  ", "good": "✓  "}.get(level, "↓  ") + text, level)
        if self.notice.isVisible() and getattr(self, "_notice_shown", None) == shown:
            return  # asked every second while live: the same words keep their size and place
        self._notice_shown = shown
        colour = {"bad": theme.BAD, "good": theme.ACCENT}.get(level, theme.WARN)
        self.notice.setText(tr(shown[0]))
        self.notice.setStyleSheet(f"QLabel {{ background: {theme.CHROME}; color: {colour}; border: 1px solid {colour};"
                                  " border-radius: 16px; padding: 0 18px; font-weight: 600; }")
        self.notice.setWordWrap(True)
        self.notice.ensurePolished()  # measured with its padding and bold font, not the plain ones
        self._place_notice()
        self.notice.show()
        self.notice.raise_()

    def _place_notice(self) -> None:
        """One line when it fits; a long one wraps onto more lines instead of being cut off."""
        label = self.notice
        room = max(160, self.width() - 80)
        metrics = label.fontMetrics()
        natural = metrics.horizontalAdvance(label.text()) + 36 + 4  # padding 18 each side, border
        width = min(natural, room)
        # Measured from the words, not label.heightForWidth: that counts the fixed height set last time, so a
        # wrapped banner grew by 12 px every second while live until it covered the preview (live 2026-11-22).
        lines = metrics.boundingRect(QRect(0, 0, width - 40, 10_000), Qt.TextFlag.TextWordWrap, label.text()).height()
        height = max(32, lines + 14) if natural > room else 32
        label.setFixedSize(width, height)  # 32 high with radius 16; taller wraps keep the same round ends
        label.move((self.width() - width) // 2, 56)  # just inside the top of the canvases

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.notice.isVisible():
            self._place_notice()
        if getattr(self, "muted_note", None) is not None and self.muted_note.isVisible():
            self._place_muted()
        QTimer.singleShot(0, self, self.center_bar)  # once the canvases have their new sizes

class LiveStage(QWidget):
    """The whole Live screen. The main window fills `card.holder` and `tiles_slot` when Live starts.

        ┌ stage ──────────────────────────────┐ ┌ Chat ──────┐
        │ the canvases                         │ │            │
        │ [Both|Horizontal|Vertical] [Clip|…]  │ │            │
        └──────────────────────────────────────┘ │            │
        [Blooms (Fade · 0.3 s ▾)] [Sound] [Destinations] │            │
                                                 └────────────┘
    Chat takes the whole right side, top to bottom (V1 mockup 01; user 2026-12-02).

    Version 1: the transition is the chip in Blooms' title; its settings open from the chip's menu (the old
    Transitions card is kept, unshown, as their pop-up's home)."""

    def __init__(self, side: LiveSide):
        super().__init__()
        self.setObjectName("liveStage")
        # the well the pictures and the cards sit on; the line is the header's foot
        self.setStyleSheet(f"#liveStage {{ background: {theme.BG}; border: none; border-top: 1px solid {theme.PANE_LINE}; }}")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(GAP, 1, GAP, GAP)  # (the 1 px: the line under the header)
        outer.setSpacing(GAP)
        root = self.root_box = QVBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(GAP)
        outer.addLayout(root, 1)
        self.side = side
        self.narrow, self.small, self._blooms_wide = False, False, False
        self.on_narrow: Callable[[bool], None] = lambda _narrow: None  # the window shortens the Blooms chip
        # Chat beside the canvases, level with them, and Blooms | Sound | Destinations across the whole width under
        # both (user 2026-12-04: "bring back the chat the way it was inline with the canvas and then space the
        # three cards at the bottom"; it had run the full height on the right since 2026-12-02).
        # (0.8 flat layout, user OK 12-23) Chat runs the whole height on the right again, and the bottom row is
        # under the stage only.
        top = self.top_row = QHBoxLayout()
        top.setSpacing(GAP)
        self.card = StageCard()
        self.card.set_bar(side.stage_bar)
        top.addWidget(self.card, 1)
        root.addLayout(top, 1)
        side.root_box.setContentsMargins(0, GAP, 0, 0)  # (the pictures' row of tools starts right under the header)
        outer.addWidget(side)  # Chat (and any other Live panels), top to bottom
        # Under the stage: Blooms | Sound | Destinations.
        self.bottom = QWidget()
        row = QHBoxLayout(self.bottom)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GAP)
        self.blooms_card, self.transitions_card = side_card(), side_card()
        # The transition pop-up (Version 1 mockups 18 and 19): the mockups' slider knob and tick box
        # (0.8) panes are flat, but this one opens as a pop-up: it keeps a pop-up's edge and corners, and no title bar
        self.transitions_card.titled, self.transitions_card.round = False, 0
        self.transitions_card.setStyleSheet(f"#sideCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                                            " border-radius: 16px; }" + theme.v1_controls())
        # (user 2026-12-03: "bloom is way too long, give some to sound") Sound has the biggest share
        # (user 2026-12-04, on the Mac: Destinations "does not need that much space") its title row and places only
        self.shares = {self.blooms_card: 4, side.sound_card: 6, side.where_card: 3}
        # Each card keeps enough room for its own controls; past that they share by these weights.
        self.least = {self.blooms_card: BLOOMS_WIDTH, side.sound_card: 225, side.where_card: 240}
        for card, share in self.shares.items():
            card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            card.setMinimumWidth(self.least[card])
            row.addWidget(card, share)
        self.bottom_row = row
        self._custom: dict[str, float] = self._read_widths()
        self._apply_shares()
        self._row_drag = _RowDrag(self)
        self.bottom.setFixedHeight(BOTTOM_HEIGHT)
        root.addWidget(self.bottom)
        self.tiles_slot = self.blooms_card.layout()
        self.tiles_slot.setContentsMargins(7, 8, 7, 7)  # (its rows' fills sit close to the card's edge)
        self.tiles_slot.setSpacing(0)
        self.side = side
        self._fit_side(SIDE_WIDTH)

    def set_blooms_wide(self, wide: bool) -> None:
        """Both canvases on the stage. Blooms is one column either way, so nothing to share again."""
        self._blooms_wide = wide

    def _named_cards(self) -> dict[str, QWidget]:
        return dict(zip(_CARD_NAMES, (self.blooms_card, self.side.sound_card, self.side.where_card)))

    def _custom_fits(self) -> bool:
        """Your dragged shares, at this window's width, leave every card at least its drag_least (a smaller window
        than the one you dragged in goes back to the default shares until there's room again)."""
        if not self._custom or self.bottom.width() <= 0:
            return bool(self._custom)
        if not self.bottom.isVisible():
            # In Build or behind Settings the cards aren't shown, and "every shown card fits" was always true then:
            # the row came back with other widths (Lichen, 0.6 test build 5). Keep the last call until it shows.
            return getattr(self, "_use_custom", True)
        cards = [c for c in self._named_cards().values() if self.bottom_row.indexOf(c) >= 0 and c.isVisible()]
        names = {c: n for n, c in self._named_cards().items()}
        room = self.bottom.width() - self.bottom_row.spacing() * max(0, len(cards) - 1)
        total = sum(self._custom.get(names[c], 0) for c in cards) or 1
        return all(self._custom.get(names[c], 0) / total * room >= self.drag_least(c) - 2 for c in cards)

    def _share(self, card: QWidget) -> int:
        """The card's stretch in the row: your dragged share when there is one, else the default."""
        name = next(n for n, c in self._named_cards().items() if c is card)
        if self._custom.get(name) and getattr(self, "_use_custom", True):
            return max(1, round(self._custom[name] * 1000))
        return self.shares[card] * (1000 // 13)  # (the same scale as a dragged share, so the two never mix oddly)

    def _apply_shares(self) -> None:
        self._use_custom = self._custom_fits() if not getattr(self._row_drag_or_none(), "_drag", None) else True
        row = self.bottom_row
        for i in range(row.count()):
            card = row.itemAt(i).widget()
            if card in self.shares:
                row.setStretch(i, self._share(card))
        self._apply_most()

    def _apply_most(self) -> None:
        """Blooms and Destinations stop at their default most (what they show plus air) until you drag the row;
        your dragged widths then hold, however wide (double-click a gap for the defaults again)."""
        most = getattr(self, "_default_most", {})
        dragged = bool(self._custom) and getattr(self, "_use_custom", True)
        for card, width in most.items():
            want = QWIDGETSIZE_MAX if dragged else width
            if card.maximumWidth() != want:
                card.setMaximumWidth(want)

    DRAG_BARS = 140  # Sound's level bars at least this long after a drag

    def drag_least(self, card: QWidget) -> int:
        """How narrow a drag may make a card: its least plus room to read it at ease. Sound keeps bars of
        DRAG_BARS px, Destinations its Details word."""
        least = card.minimumWidth()
        if card is self.side.sound_card:
            from sprigcast.app.sound_card import METER_LEAST

            return least + max(0, self.DRAG_BARS - METER_LEAST)
        if card is self.side.where_card:
            details = self.side.details
            if not details.text():  # (V1: Details is its icon tile)
                return least
            words = details.fontMetrics().horizontalAdvance(self._details_fit_words())
            return least + max(0, words + 44 - (theme.EDIT_TILE + 4))
        return least

    def _details_fit_words(self) -> str:
        fit = getattr(self.side, "_details_fit", None)
        return fit.words if fit is not None else tt("Details")

    def set_card_widths(self, widths: list[int]) -> None:
        """While dragging: the visible cards' widths in px, each already at or over its least."""
        cards = [c for c in self._row_drag._cards()]
        total = sum(widths) or 1
        names = {c: n for n, c in self._named_cards().items()}
        for card, width in zip(cards, widths):
            self._custom[names[card]] = width / total
        self._apply_shares()

    def _row_drag_or_none(self):
        return getattr(self, "_row_drag", None)

    def keep_card_widths(self) -> None:
        from PySide6.QtCore import QSettings

        try:
            QSettings().setValue(WIDTHS_KEY, ",".join(f"{n}={v:.4f}" for n, v in self._custom.items()))
        except Exception:  # noqa: BLE001  (a share is a comfort: never a reason to fail)
            pass

    def reset_card_widths(self) -> None:
        from PySide6.QtCore import QSettings

        self._custom = {}
        try:
            QSettings().remove(WIDTHS_KEY)
        except Exception:  # noqa: BLE001
            pass
        self._apply_shares()

    @staticmethod
    def _read_widths() -> dict[str, float]:
        from PySide6.QtCore import QSettings

        try:
            raw = str(QSettings().value(WIDTHS_KEY, "") or "")
            out = {}
            for part in raw.split(","):
                name, _, value = part.partition("=")
                if name in _CARD_NAMES and 0.05 < float(value) < 0.95:
                    out[name] = float(value)
            return out
        except (ValueError, Exception):  # noqa: BLE001
            return {}

    def _bottom_height(self) -> int:
        """The Blooms | Sound | Destinations row: as tall as its cards' own contents (Sound's title, Ducking and each
        type; Blooms' title and its blooms), between 220 and BOTTOM_HEIGHT. A bigger window gives the room past
        that to the canvases, so the row keeps the same look at every size rather than a blank band under its
        lines (user 2026-12-04: "for larger it increases and keep the same look"); a smaller one never cuts or
        scrolls a line that would fit (1440 x 900: a third of the height was a few pixels short and Voice's speaker
        was cut; Mac pictures, 2026-12-04). A half-screen window keeps its third: Destinations is under Chat there."""
        from PySide6.QtWidgets import QScrollArea

        low = 0 < self.height() < LOW_STAGE
        self.side.set_low(low and self.height() * LOW_SHARE < 270)  # (four whole places need 270)
        need = 0
        for card, content in ((self.side.sound_card, self.side.sound), (self.blooms_card, None),
                              (self.side.where_card, None)):
            margins = card.layout().contentsMargins()
            scrolled = [sc for sc in card.findChildren(QScrollArea) if sc.widget() is not None and sc.isVisibleTo(card)
                        and sc.parentWidget() is card]
            if content is not None:
                inside = content.sizeHint().height()
            elif card is self.blooms_card and scrolled and scrolled[0].widget().hasHeightForWidth():
                # its title, and its rows' height at the width they have
                inside = scrolled[0].widget().heightForWidth(scrolled[0].viewport().width())
                inside += sum(card.layout().itemAt(i).sizeHint().height() for i in range(card.layout().count())
                              if card.layout().itemAt(i).widget() is not scrolled[0])
            else:
                # its list whole: the list scrolls, so the card's own hint counts the scroller, not the rows in it
                # (with Sound's More line the row came out short and Blooms and Destinations scrolled; 2026-12-04)
                inside = card.layout().sizeHint().height() - margins.top() - margins.bottom()
                for scroll in card.findChildren(QScrollArea):
                    if scroll.widget() is not None and scroll.isVisibleTo(card):
                        # (0.8) at the width it has: Blooms' tiles sit two across, so its height follows the width
                        widget = scroll.widget()
                        tall = widget.heightForWidth(scroll.viewport().width()) if widget.hasHeightForWidth() else -1
                        inside += max(0, (tall if tall > 0 else widget.sizeHint().height()) - scroll.sizeHint().height())
            need = max(need, inside + margins.top() + margins.bottom() + 4)  # (+ its 1 px border, twice, and air)
        if self.narrow:  # (a 1024 screen: Blooms' list asks for less than its four wrapped rows, so it keeps 37%)
            need = max(need, int(self.height() * 0.37))
        height = max(220, min(BOTTOM_HEIGHT, need))
        sound = self.side.sound_card.layout().contentsMargins()
        own = self.side.sound.sizeHint().height() + sound.top() + sound.bottom() + 4
        if low:  # (user 2026-12-22 "shorter") a short, wide window: the picture first
            height = min(height, max(own, int(self.height() * LOW_SHARE)))
        # (Dew, build 22: 1083 x 644 inside, a garden of 8 blooms) a short window: the row asked 300 for Blooms'
        # whole list, the canvases and Chat (with its two Mod lines) couldn't shrink that far, and all three cards
        # ran past the window's bottom edge. The row gives the top what it needs, down to what Sound needs (Blooms'
        # and Destinations' lists scroll)
        margins = self.root_box.contentsMargins()
        room = (self.height() - margins.top() - margins.bottom() - self.root_box.spacing() - self._top_least())
        if self.height() > 0 and room < height:
            height = max(min(own, height), room)
        return height

    def _top_least(self) -> int:
        """The least height of the canvases' card and of Chat (or whichever Live panel shows) beside it: the height
        they can't go under, and on a short stage (under SHORT_STAGE) what Chat asks for its lines whole too."""
        least = self.card.minimumSizeHint().height()
        return least  # (0.8) Chat runs the whole height beside both now, so only the stage sits over the row

    def _set_least(self) -> None:
        """Each bottom card's least width, for the layout in use."""
        if self.narrow:
            # (0.8) a half-screen window: Blooms is one column of tiles that scrolls (Petal's flat plan)
            least = {self.blooms_card: NARROW_LEAST["blooms"],
                     # what its lines need whole (dot, name, a readable bar, the speaker) plus edges and a scroll
                     # bar: Mac's wider fonts pushed the speakers and the gear off the card at 180 (Mac, 2026-12-04)
                     self.side.sound_card: max(NARROW_LEAST["sound"], self.side.sound.minimumSizeHint().width()
                                               + 2 * 14 + 14),
                     # its title and three buttons whole: at 200 they were cut on a 1024 screen (real PC pictures)
                     self.side.where_card: max(200, self.side.where_card.layout().sizeHint().width())}
        else:
            least = dict(self.least)
        # Blooms and Destinations stop at what they show; the row's spare width goes to Sound, which carries the most
        # (user 2026-12-04: "sound is the only one that should be wider"; 12-29 "Bloom card can be one colum to save
        # space for the others"). A long bloom name goes on two lines.
        self._default_most = {self.blooms_card: least[self.blooms_card],
                              self.side.where_card: max(least[self.side.where_card],
                                                        NARROW_PLACES if self.narrow else PLACES_WIDTH)}
        self._apply_most()
        for card, width in least.items():
            if card is self.blooms_card:  # (its names wrap: it never asks for more)
                card.setMinimumWidth(width)
                continue
            # Never under what its contents need: with Linux's wider fonts the Transitions card's Fade box and
            # Duration ran past its edge at a fixed 190 (Ubuntu test PC, build 23, row 96).
            inside = card.layout().minimumSize().width() if card.layout() is not None else 0
            if card is self.side.where_card:
                inside = max(inside, self.side.edit_rows_least())
            card.setMinimumWidth(max(width, inside))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """As narrow as the narrow layout goes: the window can then be made that small, and set_narrow follows."""
        hint = super().minimumSizeHint()
        if self.small:
            return hint
        return QSize(min(hint.width(), SMALL_MIN_WIDTH), hint.height())

    def set_small(self, small: bool) -> None:
        if small == self.small:
            return
        self.small = small
        self.side.tools_group.set_bare(small)
        self.side.chat_group.set_bare(small)
        self._fit_side(self._side_width())
        self._set_least()
        # (The three cards have the whole width under the stage and Chat now: Destinations stays in the row, where it
        # used to go under Chat in a half-screen window.)
        self._measure_again()

    def _measure_again(self) -> None:
        """Forget every layout's remembered sizes after a change of arrangement: the window, sized in this same
        pass, otherwise read the wide layout's minimum and stayed 988 wide when asked for 944."""
        for box in (self.layout(), *self.findChildren(QLayout)):
            box.invalidate()

    def set_narrow(self, narrow: bool) -> None:
        if narrow == self.narrow:
            return
        self.narrow = narrow
        gap, side = (NARROW_GAP, NARROW_SIDE) if narrow else (GAP, SIDE_WIDTH)
        self.layout().setContentsMargins(gap, 1, gap, gap)
        self.layout().setSpacing(gap)
        self.side.root_box.setContentsMargins(0, gap, 0, 0)
        for box in (self.root_box, self.top_row, self.bottom_row, self.side.root_box):
            box.setSpacing(gap)
        self.side.bar_row.setSpacing(6 if narrow else 12)
        for group in (self.side.view_group, self.side.tools_group, self.side.chat_group):
            group.set_tight(narrow)
        # The three cards under the canvas a little tighter on a small screen, so four blooms, four sounds and
        # three places show whole without scroll bars (user's 1024 picture, 2026-12-04).
        edge = 10 if narrow else 14
        for card in (self.side.sound_card, self.side.where_card):
            card.layout().setContentsMargins(edge, 8, edge, 1 if card is self.side.where_card else 10)
        self.side.sound.set_tight(narrow)
        self.side.where_top.setSpacing(4 if narrow else -1)
        self.on_narrow(narrow)
        self._fit_side(self._side_width())
        self._set_least()

    def _side_width(self) -> int:
        """Chat's column: SIDE_WIDTH, NARROW_SIDE on a small screen, SMALL_SIDE in a half-screen window (0.8: Chat
        runs the whole height now, so the bottom row shares what's left of the width)."""
        if self.small:
            return SMALL_SIDE
        if self.narrow:
            return NARROW_SIDE
        return MID_SIDE if 0 < self.width() < MID_UNDER else SIDE_WIDTH  # (Petal's flat plan: 312 under 1600)

    def _fit_side(self, side: int) -> None:
        """Chat's column at `side`. Destinations sits under the stage now and never goes under what its title and
        three buttons need (_set_least): in French "+ Ajouter" covered the title's s once (Dew's row 106).
        Never under what the Chat card's tabs, ↗ and × need: at 232 "Chat" and "Activity" were cut."""
        cards = [self.side.panel_slot.itemAt(i).widget() for i in range(self.side.panel_slot.count())]
        cards = [c for c in cards if c is not None and hasattr(c, "set_tight")]
        for card in cards:
            card.set_tight(self.narrow)
            card.layout().activate()
        need = max((c.minimumSizeHint().width() for c in cards), default=0)
        self.side.setFixedWidth(max(side, need))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # Back from Build or Settings: measure the row again now its cards are on screen, so it comes back as it
        # was shown before, not as measured while hidden (Lichen, 0.6 test build 5).
        QTimer.singleShot(0, self, self._remeasure_row)

    def _remeasure_row(self) -> None:
        if self.isVisible():
            self._set_least()
            self._apply_shares()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.set_narrow(self.width() < NARROW_UNDER)
        self.set_small(self.width() < SMALL_UNDER)
        self.side.set_places_bare(0 < self.width() < BARE_PLACES_UNDER)
        self._fit_side(self._side_width())  # tabs may have come or gone since
        if self.narrow:
            # Measured again once the row has settled: Destinations' least was taken while its Details button still
            # had its word, and kept (271 for 228) after it turned into an icon, so the card ran past its right
            # edge and cut its + and toggles on a 1024 screen (Mac pictures, user 2026-12-04: "so it does not
            # wrap, warp or clip").
            QTimer.singleShot(0, self, self._set_least)
        if self.minimumSizeHint().width() > self.width():  # perhaps an old measure (see _measure_again)
            self._measure_again()
        self.bottom.setFixedHeight(self._bottom_height())
        if self._custom:
            QTimer.singleShot(0, self, self._apply_shares)  # your shares, or the defaults while they'd squeeze a card
