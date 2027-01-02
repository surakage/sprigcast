"""Video Requests list, opened from its item (right-click or its settings; user 2026-12-15 moved it out of Tools) (user 2026-12-08, mockup "Video Requests", user OK "make sure the design stick to the brand
design"): the list of YouTube videos viewers asked for, in one V1 window.

Left: Now Playing (its picture, title, who asked, how far along, Play or Pause and Skip) over Up Next (drag a row by
its grip to move it in line, Play Now, Remove, and a box to add a link yourself). Right: the rules (Settings) and the
reward each place uses, picked from the ones made in Tools → Chat → Rewards (user rule 2026-12-08: plugins never make their
own). Done alone at the bottom.

The list itself is the Video Requests plugin (store/video_requests.py, Root); this window only shows it and calls it.
While open it looks at the plugin's version() twice a second and fills the list again only when it moved; video
pictures are read once each from YouTube's picture server on a worker thread.
"""

from __future__ import annotations

import logging
import sys
from typing import Any, Callable

from PySide6.QtCore import QMimeData, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QDrag, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import platform_logos, theme
from sprigcast.app.card import FIELD_STYLE, PRIMARY_PILL, CardDialog, combo, screen_room
from sprigcast.app.leaf_pops import _number
from sprigcast.app.live_stage import Switch
from sprigcast.app.media_dialog import Choice
from sprigcast.app.rewards_window import _Runner, _tile_button
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

KIND = "video_requests"
WIDTH = 1000
SETTINGS_W = 340
THUMB_W, THUMB_H = 200, 113
ROW_THUMB_W, ROW_THUMB_H = 96, 54
ROW_H = 56  # (0.8 flat) a flat row over a hairline
EDGE = 14  # the panes' left edge: bars, rows and boxes
BAR_TALL = 36
SET_ROW = 44  # a Settings or Reward row
LIST_ROWS = 4  # Up Next shows this many rows before it scrolls
POLL_MS = 500
MIME = "application/x-sprigcast-video-request"
PICTURE_URL = "https://i.ytimg.com/vi/{video}/mqdefault.jpg"  # YouTube's own 320x180 picture of a video
PICTURES: dict[str, bytes] = {}  # video id -> its picture, read once a run
_ASKED: set[str] = set()
WHO_SKIPS = (("you", "You"), ("mods", "Mods"))
REWARD_PLACES = (("twitch", "Twitch", "reward_id"), ("kick", "Kick", "kick_reward_id"))
SMALL_PILL = ("QPushButton { border-radius: 14px; padding: 4px 14px; font-size: 13px; font-weight: 800;"
              " min-height: 18px; }")
# the round buttons' colours: Play the leaf green (Save's), Skip the slate (Cancel's), as the pills
MINE_REFUSED = {"no link": "that isn't a YouTube video link", "in list": "it's already in the list",
                "played": "it already played this stream", "full": "the list is full", "too long": "it's too long",
                "not embeddable": "it can't play outside YouTube", "live": "live streams can't be requested",
                "not found": "YouTube couldn't find it", "player broke": "YouTube's player couldn't play it",
                "stopped": "YouTube's player stopped it partway"}
ROUND = {"play": ("#7cebaa", "#43cf84", "#2a9a5c", "#0c2b1a"), "skip": ("#b3c2d3", "#8597ad", "#5d6f86", "#101b27"),
         # (petal/pc-07 s18) Pause is the header's amber: the colour that means "pause" everywhere in the app
         "pause": ("#ffdb90", "#efb34a", "#b07a1e", "#3a2504")}


def plugin():
    """The Video Requests plugin's module (added from the store, so never imported by name), or None."""
    from sprigcast.core.source import source_class

    cls = source_class(KIND)
    return sys.modules.get(cls.__module__) if cls is not None else None


def _quiet() -> str:
    return f"color: {theme.LABEL}; font-size: 13px; font-weight: 700; background: transparent;"


def _note_css() -> str:
    return f"color: {theme.MUTED}; font-size: 13px; font-weight: 700; background: transparent;"


def _name_css(size: int = 14, weight: int = 800) -> str:
    return f"color: {theme.TEXT_BRIGHT}; font-size: {size}px; font-weight: {weight}; background: transparent;"


def _pill(words: str, colours: str, tip: str = "") -> QPushButton:
    button = QPushButton(tt(words))
    button.setStyleSheet(PRIMARY_PILL + colours + SMALL_PILL)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    if tip:
        button.setToolTip(tr(tip))
    return button


def _rounded(picture: QPixmap, w: int, h: int, radius: float, ratio: float) -> QPixmap:
    """The video's picture filling w x h (cut to fit, never stretched), with round corners."""
    out = QPixmap(round(w * ratio), round(h * ratio))
    out.setDevicePixelRatio(ratio)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, w, h), radius, radius)
    p.setClipPath(clip)
    scaled = picture.scaled(round(w * ratio), round(h * ratio), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation)
    scaled.setDevicePixelRatio(ratio)
    p.drawPixmap(QPointF((w - scaled.width() / ratio) / 2, (h - scaled.height() / ratio) / 2), scaled)
    p.end()
    return out


class Thumb(QWidget):
    """A video's picture (16:9, round corners, a hairline edge); a soft leaf-green stand-in until it's read."""

    def __init__(self, w: int, h: int, radius: float):
        super().__init__()
        self.setFixedSize(w, h)
        self.radius = radius
        self.video = ""
        self._made: tuple[str, QPixmap] | None = None

    def show_video(self, video: str) -> None:
        if video != self.video:
            self.video = video
            self._made = None
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        data = PICTURES.get(self.video) if self.video else None
        if data:
            if self._made is None or self._made[0] != self.video:
                picture = QPixmap()
                picture.loadFromData(data)
                ratio = max(1.0, self.devicePixelRatioF())
                self._made = (self.video, _rounded(picture, self.width(), self.height(), self.radius, ratio))
            p.drawPixmap(0, 0, self._made[1])
        else:  # the mockup's stand-in: deep greens with a soft glow, and a play mark while there's a video
            fill = QLinearGradient(r.topLeft(), r.bottomRight())
            fill.setColorAt(0, QColor("#2c5a45"))
            fill.setColorAt(0.6, QColor("#14261d"))
            fill.setColorAt(1, QColor("#3a2f12"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(r, self.radius, self.radius)
            mark = QColor(theme.ACCENT if self.video else "#ffffff")
            mark.setAlphaF(0.55 if self.video else 0.22)
            p.setBrush(mark)
            s = min(r.width(), r.height()) * 0.2
            c = r.center()
            p.drawPolygon(QPolygonF([QPointF(c.x() - s * 0.6, c.y() - s), QPointF(c.x() - s * 0.6, c.y() + s),
                                     QPointF(c.x() + s, c.y())]))
        edge = QColor(255, 255, 255, 31) if theme.mode_in_use != "light" else QColor(0, 0, 0, 40)
        p.setPen(QPen(edge, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, self.radius, self.radius)


class Progress(QWidget):
    """How far the video is: a slim track with the leaf green filled in."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.part = 0.0

    def set_part(self, part: float) -> None:
        part = max(0.0, min(1.0, part))
        if abs(part - self.part) > 0.001:
            self.part = part
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        track = QColor(255, 255, 255, 26) if theme.mode_in_use != "light" else QColor(0, 0, 0, 26)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, 4, 4)
        if self.part > 0:
            done = QRectF(r.x(), r.y(), max(8.0, r.width() * self.part), r.height())
            fill = QLinearGradient(done.topLeft(), done.topRight())
            fill.setColorAt(0, QColor("#2f9b67"))
            fill.setColorAt(1, QColor("#4fd88f"))
            p.setBrush(fill)
            p.drawRoundedRect(done, 4, 4)


class RoundButton(QAbstractButton):
    """The mockup's round Play / Pause (leaf green) and Skip (slate) buttons: a raised disc with its mark."""

    def __init__(self, job: str, mark: str, tip: str):
        super().__init__()
        self.job = job
        self.mark = mark
        self.setFixedSize(44, 44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_mark(mark, tip)

    def set_mark(self, mark: str, tip: str) -> None:
        self.mark = mark
        self.setToolTip(tr(tip))
        self.setAccessibleName(tr(tip))
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(44, 44)

    def paintEvent(self, _event) -> None:  # noqa: N802
        top, bottom, edge, ink = ROUND["pause" if self.job == "play" and self.mark == "pause" else self.job]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        fill = QLinearGradient(r.topLeft(), r.bottomLeft())
        lift = 1.06 if self.underMouse() and self.isEnabled() else 1.0
        fill.setColorAt(0, QColor(top).lighter(round(100 * lift)))
        fill.setColorAt(1, QColor(bottom).darker(110 if self.isDown() else 100))
        p.setOpacity(1.0 if self.isEnabled() else 0.4)
        p.setPen(QPen(QColor(edge), 1))
        p.setBrush(fill)
        p.drawEllipse(r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ink))
        c = r.center()
        if self.mark == "pause":
            for dx in (-5.5, 1.5):
                p.drawRoundedRect(QRectF(c.x() + dx, c.y() - 7, 4, 14), 1.4, 1.4)
        elif self.mark == "play":
            p.drawPolygon(QPolygonF([QPointF(c.x() - 4.5, c.y() - 7.5), QPointF(c.x() - 4.5, c.y() + 7.5),
                                     QPointF(c.x() + 7.5, c.y())]))
        else:  # skip: a triangle up to a bar
            p.drawPolygon(QPolygonF([QPointF(c.x() - 7, c.y() - 7), QPointF(c.x() - 7, c.y() + 7),
                                     QPointF(c.x() + 3.5, c.y())]))
            p.drawRoundedRect(QRectF(c.x() + 3.5, c.y() - 7, 3.5, 14), 1.2, 1.2)
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.ACCENT), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))

    def enterEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.update()
        super().leaveEvent(event)


def _who(platform: str, name: str, words: str = "{name}") -> tuple[QHBoxLayout, QLabel, QLabel]:
    row = QHBoxLayout()
    row.setSpacing(6)
    mark = QLabel()
    mark.setStyleSheet("background: transparent;")
    if platform:
        mark.setPixmap(platform_logos.tile(platform, 18))
    mark.setVisible(bool(platform))
    who = QLabel(words.format(name=name))
    who.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px; font-weight: 700; background: transparent;")
    row.addWidget(mark)
    row.addWidget(who)
    row.addStretch(1)
    return row, mark, who


class _Elided(QLabel):
    """One line that ends in … when it doesn't fit (a long video title)."""

    def __init__(self, text: str = ""):
        super().__init__()
        self.full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)
        self.setText(text)

    def set_full(self, text: str) -> None:
        self.full = text
        self.setToolTip(text)
        self._fit()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        self.setText(self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight, max(20, self.width())))


class QueueRow(QFrame):
    """One request in Up Next: grip, picture, title and who asked, length, Play Now, Remove."""

    def __init__(self, entry: dict, window: "VideoRequestsWindow"):
        super().__init__()
        self.entry = entry
        self.owner = window
        self._press: QPointF | None = None
        self.setObjectName("vrRow")
        self.setFixedHeight(ROW_H)
        # (0.8 flat, Petal pc-08) a flat row split from the next by a hairline, edge to edge
        self.setStyleSheet(f"#vrRow {{ background: transparent; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(EDGE - 4, 0, EDGE, 1)
        row.setSpacing(10)
        self.grip = QLabel()
        from sprigcast.app import icons

        self.grip.setPixmap(icons.pixmap("pack:grip", theme.MUTED, 18))
        self.grip.setStyleSheet("background: transparent;")
        self.grip.setCursor(Qt.CursorShape.OpenHandCursor)
        self.grip.setToolTip(tr("Drag to move it in line"))
        row.addWidget(self.grip)
        self.thumb = Thumb(ROW_THUMB_W - 32, ROW_THUMB_H - 18, 6)
        self.thumb.show_video(str(entry.get("video") or ""))
        row.addWidget(self.thumb)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.title = _Elided()
        self.title.setStyleSheet(_name_css(14, 800))
        self.title.set_full(str(entry.get("title") or tr("A video")))
        words.addWidget(self.title)
        length = str(entry.get("length") or "")
        who, _mark, _name = _who(str(entry.get("platform") or ""), str(entry.get("by") or ""),
                                 "{name} · " + length if length else "{name}")
        words.addLayout(who)
        row.addLayout(words, 1)
        # (petal/pc-07 s18) icons with tooltips, so the title has the room: Play Now's play tile, Remove's red trash
        self.play_now = _tile_button("play", "blue", tr("Play it now, ahead of the one playing"), tt("Play Now"))
        self.play_now.clicked.connect(lambda: window.play_now(entry["id"]))
        row.addWidget(self.play_now)
        self.remove = _tile_button("trash", "red", tr("Take it off the list and give the points back") if window.gives_back()
                                   else tr("Take it off the list"), tt("Remove"))
        self.remove.clicked.connect(lambda: window.remove(entry["id"]))
        row.addWidget(self.remove)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.grip.geometry().contains(event.position().toPoint()):
            self._press = event.position()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._press is None or (event.position() - self._press).manhattanLength() < 6:
            return super().mouseMoveEvent(event)
        self._press = None
        drag = QDrag(self)
        data = QMimeData()
        data.setData(MIME, str(self.entry["id"]).encode())
        drag.setMimeData(data)
        drag.setPixmap(self.grab())
        drag.setHotSpot(event.position().toPoint())
        drag.exec(Qt.DropAction.MoveAction)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._press = None
        super().mouseReleaseEvent(event)


class QueueList(QWidget):
    """Up Next's rows; a row dropped here moves to where it was let go (a green line shows the spot)."""

    def __init__(self, window: "VideoRequestsWindow"):
        super().__init__()
        self.owner = window
        self.setAcceptDrops(True)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(0)  # (flat) the rows' own hairlines split them
        self.drop_at: int | None = None

    def rows(self) -> list[QueueRow]:
        return [w for i in range(self.box.count()) if isinstance(w := self.box.itemAt(i).widget(), QueueRow)]

    def index_at(self, y: float) -> int:
        rows = self.rows()
        for i, row in enumerate(rows):
            if y < row.geometry().center().y():
                return i
        return len(rows)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(MIME):
            self.drop_at = self.index_at(event.position().y())
            event.acceptProposedAction()
            self.update()

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self.drop_at = None
        self.update()

    def dropEvent(self, event) -> None:  # noqa: N802
        entry = bytes(event.mimeData().data(MIME)).decode()
        at = self.index_at(event.position().y())
        self.drop_at = None
        self.update()
        ids = [row.entry["id"] for row in self.rows()]
        if entry in ids and ids.index(entry) < at:
            at -= 1  # it leaves its own place first
        event.acceptProposedAction()
        self.owner.move(entry, at)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self.drop_at is None:
            return
        rows = self.rows()
        if not rows:
            return
        if self.drop_at < len(rows):
            y = rows[self.drop_at].geometry().top() - 4
        else:
            y = rows[-1].geometry().bottom() + 4
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.ACCENT), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(8, y), QPointF(self.width() - 8, y))


def _card_head(title: str, top_line: bool = False) -> tuple[QFrame, QLabel]:
    """(0.8 flat, Petal pc-08) a pane part's tinted title bar over a hairline: its title, a quiet note at the right."""
    bar = QFrame()
    bar.setObjectName("vrBar")
    top = f" border-top: 1px solid {theme.PANE_LINE};" if top_line else ""
    bar.setStyleSheet(f"#vrBar {{ background: {theme.PANE_TITLE}; border: none;{top}"
                      f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
    bar.setFixedHeight(BAR_TALL + (1 if top_line else 0))
    row = QHBoxLayout(bar)
    row.setContentsMargins(EDGE, 0, EDGE, 0)
    title_words = QLabel(tt(title))
    title_words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;")
    row.addWidget(title_words)
    row.addStretch(1)
    note = QLabel()
    note.setStyleSheet(_note_css())
    row.addWidget(note)
    return bar, note


def _flat_row(box: QVBoxLayout) -> QHBoxLayout:
    """A Settings or Reward row: flat, a hairline under it, its name at the pane's left edge."""
    frame = QFrame()
    frame.setObjectName("vrSet")
    frame.setStyleSheet(f"#vrSet {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}")
    frame.setFixedHeight(SET_ROW)
    row = QHBoxLayout(frame)
    row.setContentsMargins(EDGE, 0, EDGE, 1)
    row.setSpacing(8)
    box.addWidget(frame)
    return row


def _setting_row(box: QVBoxLayout, name: str, *widgets, unit: str = "", tip: str = "") -> None:
    row = _flat_row(box)
    label = QLabel(tt(name))
    label.setStyleSheet(_name_css())
    if tip:
        label.setToolTip(tr(tip))
    row.addWidget(label, 1)
    for widget in widgets:
        row.addWidget(widget)
    if unit:
        words = QLabel(tr(unit))
        words.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px; font-weight: 700; background: transparent;")
        words.setFixedWidth(62)
        row.addWidget(words)


def _pane_part() -> tuple[QWidget, QVBoxLayout]:
    """(0.8 flat) a part of a pane: no card, its rows edge to edge."""
    frame = QWidget()
    frame.setStyleSheet("background: transparent;")
    box = QVBoxLayout(frame)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(0)
    return frame, box


class VideoRequestsWindow(CardDialog):
    """The Video Requests list."""

    def __init__(self, parent: QWidget | None = None, host=None, run: Callable | None = None, vr=None,
                 rules: bool = True):
        """rules False: only the list. Opened over the plugin's own settings, whose Save would undo a rule changed here."""
        super().__init__("Video Requests", parent, width=WIDTH if rules else WIDTH - SETTINGS_W)
        # (0.8 flat, Petal pc-08) the head bar with the play tile; Done in the foot is the one way out
        self.flat_shell(("play", "green"))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.vr = vr if vr is not None else plugin()
        self.host = host if host is not None else parent
        self.run = run or _Runner(self)
        self._seen = -1
        self._filling = False
        room = screen_room(self)
        self.short = room is not None and room.height() < 860  # 1024x768, 1366x768: a smaller picture, 3 rows

        cols = QHBoxLayout()
        cols.setSpacing(0)
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addWidget(self._now_card())
        left.addWidget(self._next_card())
        left.addStretch(1)
        cols.addLayout(left, 1)
        split = QFrame()
        split.setFixedWidth(1)
        split.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        cols.addWidget(split)  # (flat) the two panes split by one line
        self.rules = self._settings_card()
        cols.addWidget(self.rules)
        split.setVisible(rules)
        self.rules.setVisible(rules)
        self.body.addLayout(cols)

        self.done_button = self.add_buttons("Done", cancel=None, close=True)
        self.done_button.setAutoDefault(False)
        # what came of adding one, beside Done (Petal 2026-12-28: what Play Now and Remove do is in their tooltips)
        self.tip.setWordWrap(False)
        self.button_row.insertWidget(0, self.tip, 1)
        self.foot_edge(EDGE)  # (Petal, set 3) the tip starts on the bar titles' edge

        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self.look)
        self._timer.start()
        self.look()

    # Now Playing -----------------------------------------------------------------------------------------------

    def _now_card(self) -> QFrame:
        frame, box = _pane_part()
        head, self.now_note = _card_head("Now Playing")
        box.addWidget(head)
        row = QHBoxLayout()
        row.setContentsMargins(EDGE, 10, EDGE, 10)
        row.setSpacing(14)
        self.now_thumb = Thumb(*((128, 72) if self.short else (THUMB_W - 40, THUMB_H - 23)), 8)
        row.addWidget(self.now_thumb, 0, Qt.AlignmentFlag.AlignVCenter)
        side = QVBoxLayout()
        side.setSpacing(4)
        self.now_title = QLabel()
        self.now_title.setWordWrap(True)
        self.now_title.setStyleSheet(_name_css(17, 900))
        side.addWidget(self.now_title)
        who, self.now_mark, self.now_who = _who("", "")
        side.addLayout(who)
        side.addSpacing(4)
        self.bar = Progress()
        side.addWidget(self.bar)
        times = QHBoxLayout()
        self.at = QLabel()
        self.length = QLabel()
        for label in (self.at, self.length):
            label.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; font-weight: 800; background: transparent;")
        times.addWidget(self.at)
        times.addStretch(1)
        times.addWidget(self.length)
        side.addLayout(times)
        # (Petal pc-08) Pause and Skip at the right of the title, the state under them
        controls = QVBoxLayout()
        controls.setSpacing(4)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.play = RoundButton("play", "pause", "Pause")
        self.play.clicked.connect(self.pause_or_play)
        self.skip = RoundButton("skip", "skip", "Skip")
        self.skip.clicked.connect(self.skip_one)
        self.state = QLabel()
        self.state.setStyleSheet(_note_css())
        self.state.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        buttons.addWidget(self.play)
        buttons.addWidget(self.skip)
        controls.addStretch(1)
        controls.addLayout(buttons)
        controls.addWidget(self.state)
        controls.addStretch(1)
        row.addLayout(side, 1)
        row.addLayout(controls)
        box.addLayout(row)
        return frame

    # Up Next ---------------------------------------------------------------------------------------------------

    def _next_card(self) -> QFrame:
        frame, box = _pane_part()
        head, self.count = _card_head("Up Next", top_line=True)
        box.addWidget(head)
        self.rows = QueueList(self)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget"
                                " { background: transparent; }")
        self.area.setWidget(self.rows)
        self.list_rows = 3 if self.short else LIST_ROWS
        self.area.setFixedHeight(self.list_rows * ROW_H)
        box.addWidget(self.area)
        self.empty = QLabel()
        self.empty.setContentsMargins(EDGE, 10, EDGE, 0)
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(_note_css())
        self.empty.hide()
        box.addWidget(self.empty)
        add = QHBoxLayout()
        add.setContentsMargins(EDGE, 10, EDGE, 12)
        add.setSpacing(8)
        self.link = QLineEdit()
        self.link.setStyleSheet(FIELD_STYLE)
        self.link.setFixedHeight(36)
        self.link.setPlaceholderText(tt("Paste a YouTube Link"))
        self.link.textChanged.connect(self._link_changed)
        self.link.returnPressed.connect(self.add_link)
        self.add = _pill("Add", theme.SAVE_COLORS, "Add it to the list")  # Add is green, in words
        self.add.clicked.connect(self.add_link)
        add.addWidget(self.link, 1)
        add.addWidget(self.add)
        box.addLayout(add)
        self.tip = QLabel()  # (it rides in the foot, beside Done)
        self.tip.setWordWrap(True)
        self.tip.setStyleSheet(_note_css())
        self._link_changed()
        return frame

    # Settings --------------------------------------------------------------------------------------------------

    def _settings_card(self) -> QFrame:
        frame, box = _pane_part()
        frame.setFixedWidth(SETTINGS_W)
        head, _note = _card_head("Settings")
        box.addWidget(head)
        s = self.settings()
        self.only_live = Switch()
        self.only_live.setChecked(bool(s.get("only_live", True)))
        self.only_live.setAccessibleName(tt("Only While Live"))
        self.only_live.toggled.connect(lambda on: self.change("only_live", on))
        _setting_row(box, "Only While Live", self.only_live, tip="Take requests only while you're live")
        self.longest = _number(s.get("max_minutes", 10), 1, 600)
        self.longest.valueChanged.connect(lambda v: self.change("max_minutes", v))
        _setting_row(box, "Longest Video", self.longest, unit="min")
        self.per_viewer = _number(s.get("per_viewer", 2), 1, 50)
        self.per_viewer.valueChanged.connect(lambda v: self.change("per_viewer", v))
        _setting_row(box, "Most per Viewer", self.per_viewer, unit="videos")
        self.no_repeats = Switch()
        self.no_repeats.setChecked(bool(s.get("no_repeats", True)))
        self.no_repeats.setAccessibleName(tt("No Repeats"))
        self.no_repeats.toggled.connect(lambda on: self.change("no_repeats", on))
        _setting_row(box, "No Repeats", self.no_repeats, tip="A video already played this stream can't be asked again")
        self.who_skips = Choice(WHO_SKIPS, "mods" if s.get("mods_skip", True) else "you", pill=True, stretch=False)
        self.who_skips.group.idClicked.connect(lambda i: self.change("mods_skip", WHO_SKIPS[i][0] == "mods"))
        _setting_row(box, "Who Can Skip", self.who_skips, tip="Mods can type !skip in chat")

        reward, _note = _card_head("Reward")  # (flat) its own tinted bar
        reward.setToolTip(tr("Make rewards in Tools › Chat › Rewards, then pick one here"))
        box.addWidget(reward)
        self.rewards: dict[str, Any] = {}
        from sprigcast.app import shown_places

        rows: dict[str, QWidget] = {}
        for platform, name, key in REWARD_PLACES:
            pick = combo(10)
            pick.setAccessibleName(tr("{place} reward", place=name))
            pick.currentIndexChanged.connect(lambda _i, key=key, pick=pick: self.change(key, pick.currentData()))
            self.rewards[key] = pick
            rows[platform] = self._place_row(box, platform, name, pick)
        youtube = QLabel()
        youtube.setStyleSheet(_note_css())
        self.youtube = youtube
        rows["youtube"] = self._place_row(box, "youtube", "YouTube", youtube)
        shown_places.show_mine(rows)
        self.fill_rewards()
        # (Petal, build 18 B4) it named where to go and gave no way there: an Add button beside it
        self.no_leaf = QLabel(tr("Add Video Requests first to change these."))
        self.no_leaf.setWordWrap(True)
        self.no_leaf.setStyleSheet(f"color: {theme.WARN}; font-size: 13px; font-weight: 800; background: transparent;")
        self.add_leaf = QPushButton(tt("+ Add"))
        self.add_leaf.setStyleSheet(theme.button_style(14, "0px 14px") + theme.SAVE_COLORS
                                    + "QPushButton { min-height: 26px; max-height: 26px; font-weight: 800; }")
        self.add_leaf.setFixedHeight(28)
        self.add_leaf.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_leaf.setAutoDefault(False)
        self.add_leaf.clicked.connect(self._add_leaf)
        self.no_leaf_row = QWidget()
        self.no_leaf_row.setStyleSheet("background: transparent;")
        line = QHBoxLayout(self.no_leaf_row)
        line.setContentsMargins(EDGE, 8, EDGE, 10)  # (Petal) 10 px off the foot
        line.setSpacing(12)
        line.addWidget(self.no_leaf, 1)
        line.addWidget(self.add_leaf)
        box.addWidget(self.no_leaf_row)
        box.addStretch(1)
        placed = bool(self.sources())
        self.no_leaf_row.setVisible(not placed)
        for widget in (self.only_live, self.longest, self.per_viewer, self.no_repeats, self.who_skips,
                       *self.rewards.values()):
            widget.setEnabled(placed)
        return frame

    def _place_row(self, box: QVBoxLayout, platform: str, name: str, widget: QWidget) -> QWidget:
        row = _flat_row(box)
        mark = QLabel()
        mark.setPixmap(platform_logos.tile(platform, 24))
        mark.setStyleSheet("background: transparent;")
        row.addWidget(mark)
        label = QLabel(name)
        label.setStyleSheet(_name_css())
        label.setFixedWidth(70)
        row.addWidget(label)
        row.addWidget(widget, 1)
        return row.parentWidget()

    def fill_rewards(self) -> None:
        """Each place's drop-down: None, then the rewards made in Tools → Chat → Rewards (A-Z)."""
        from sprigcast import community

        s = self.settings()
        self._filling = True
        try:
            for platform, _name, key in REWARD_PLACES:
                pick = self.rewards[key]
                pick.clear()
                try:
                    choices = community.reward_choices(platform)
                except Exception:  # noqa: BLE001 (no sign-in yet: just None)
                    log.debug("video requests: rewards not listed", exc_info=True)
                    choices = [("", "None")]
                for value, title in choices:
                    pick.addItem(tr(title) if not value else title, value)
                held = self._picked(s, key)
                at = pick.findData(held)
                if at < 0 and held:
                    pick.addItem(tr("A reward not listed"), held)
                    at = pick.count() - 1
                pick.setCurrentIndex(max(0, at))
            self.youtube.setText(tt("In Chat: !sr") if s.get("chat_requests", True) else tr("No channel points"))
        finally:
            self._filling = False

    def _picked(self, settings: dict, key: str) -> str:
        from sprigcast import community

        vr = self.vr
        reward = getattr(vr, "KICK_REWARD" if key.startswith("kick") else "REWARD", None) if vr else None
        if reward is not None and hasattr(community, "picked_reward"):
            return community.picked_reward(settings, key, reward)
        return str(settings.get(key) or "")

    # The plugin's settings (on its leaf) -----------------------------------------------------------------------

    def _add_leaf(self) -> None:
        host = self.host
        log.info("video requests: + Add pressed, so its sprig is made in Plugins")
        self.reject()
        if host is not None and hasattr(host, "_add_from_class"):
            QTimer.singleShot(0, lambda: host._add_from_class(KIND, tr("Video Requests"), sprig=True))

    def sources(self) -> list:
        col = getattr(self.host, "collection", None)
        return [s for s in getattr(col, "sources", []) if s.kind == KIND] if col is not None else []

    def settings(self) -> dict:
        from sprigcast.core.source import source_class

        cls = source_class(KIND)
        found = self.sources()
        return {**(dict(cls.defaults) if cls is not None else {}), **(found[0].settings if found else {})}

    def change(self, key: str, value: Any) -> None:
        if self._filling:
            return
        found = self.sources()
        for source in found:
            source.settings[key] = value
        if found and hasattr(self.host, "_settings_changed"):
            self.host._settings_changed(found)
        self._seen = -1  # the notes follow (Remove's refund words)

    # The list --------------------------------------------------------------------------------------------------

    def look(self) -> None:
        """Twice a second while open: the one playing's place always (cheap), the list only when it changed."""
        if self.vr is None:
            return
        now = self.vr.current()
        self.show_now(now)
        version = self.vr.version()
        if version != self._seen:
            self._seen = version
            self.fill(self.vr.queue(), now)

    def show_now(self, now: dict | None) -> None:
        paused = bool(getattr(getattr(self.vr, "QUEUE", None), "paused", False)) if now is None else now["paused"]
        if now is None:
            self.now_thumb.show_video("")
            self.now_title.setText(tt("Nothing Playing"))
            self.now_mark.hide()
            self.now_who.setText(tr("The next request starts by itself."))
            self.bar.set_part(0)
            self.at.setText("")
            self.length.setText("")
            self.now_note.setText("")
        else:
            video = str(now.get("video") or "")
            self.now_thumb.show_video(video)
            self._ask_picture(video)
            self.now_title.setText(str(now.get("title") or tr("A video")))
            platform = str(now.get("platform") or "")
            if now.get("backup") and not now.get("title"):
                self.now_title.setText("")  # (its name is being read)
            if platform:
                self.now_mark.setPixmap(platform_logos.tile(platform, 18))
            self.now_mark.setVisible(bool(platform))
            self.now_who.setText(tr("From your Backup Playlist") if now.get("backup")
                                 else tr("Requested by {name}", name=str(now.get("by") or "")))
            duration = float(now.get("duration") or 0)
            position = float(now.get("position") or 0)
            self.bar.set_part(position / duration if duration else 0)
            self.at.setText(self._clock(position))
            self.length.setText(str(now.get("length") or ""))
            self.now_note.setText(tt("Paused") if paused else tt("Live on Stream"))
        self.play.set_mark("play" if paused or now is None else "pause", "Play" if paused or now is None else "Pause")
        waiting = bool(self.vr.queue()) if now is None else True
        self.play.setEnabled(now is not None or (paused and waiting) or waiting)
        self.skip.setEnabled(now is not None)
        self.state.setText(tr("Paused") if paused else (tr("Playing") if now is not None else tr("Waiting")))

    def _clock(self, seconds: float) -> str:
        clock = getattr(self.vr, "clock", None)
        if clock is not None:
            return clock(seconds)
        seconds = int(seconds)
        return f"{seconds // 60}:{seconds % 60:02d}"

    def fill(self, items: list[dict], now: dict | None = None) -> None:
        box = self.rows.box
        while box.count():
            item = box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        for entry in items:
            box.addWidget(QueueRow(entry, self))
            self._ask_picture(str(entry.get("video") or ""))
        box.addStretch(1)
        count = len(items)
        self.count.setText("" if not count else tt("{n} Waiting", n=count) if count != 1 else tt("1 Waiting"))
        settings = self.settings()
        in_chat = any(settings.get(key) for key in ("chat_twitch", "chat_requests", "chat_kick"))
        self.empty.setText(tr("Nothing waiting. Viewers ask with !sr in chat or with the reward you picked.") if in_chat
                           else tr("Nothing waiting. Viewers ask with the reward you picked."))
        self.area.setVisible(bool(items))
        self.empty.setVisible(not items)
        # (user rule: no empty patch in a card) as tall as the rows there are, up to LIST_ROWS, then it scrolls
        shown = max(1, min(count, self.list_rows))
        self.area.setFixedHeight(shown * ROW_H + (shown - 1) * 8)
        self.tip.setText("")

    def gives_back(self) -> bool:
        return bool(self.settings().get("refund_removed", True))

    def _ask_picture(self, video: str) -> None:
        if not video or video in PICTURES or video in _ASKED:
            return
        _ASKED.add(video)

        def job() -> bytes:
            import urllib.request

            with urllib.request.urlopen(PICTURE_URL.format(video=video), timeout=8) as reply:
                return reply.read(256 * 1024)

        def back(data, error) -> None:
            if error is None and data:
                PICTURES[video] = data
                self.now_thumb.update()
                for row in self.rows.rows():
                    if row.thumb.video == video:
                        row.thumb.update()
            else:
                log.info("video requests: a picture wasn't read (%s)", type(error).__name__ if error else "empty")

        self.run(job, back)

    # What the buttons do ---------------------------------------------------------------------------------------

    def pause_or_play(self) -> None:
        self.vr.pause(None)
        self.look()

    def skip_one(self) -> None:
        self.vr.skip()
        self.look()

    def play_now(self, entry: str) -> None:
        self.vr.play_now(entry)
        self.look()

    def remove(self, entry: str) -> None:
        self.vr.remove(entry)
        self.look()

    def move(self, entry: str, index: int) -> None:
        self.vr.move(entry, index)
        self.look()

    def _link_changed(self) -> None:
        self.add.setEnabled(self._can_add())

    def _can_add(self) -> bool:
        """A YouTube link (YouTube's rules allow no search by name)."""
        return self.vr is not None and bool(self.vr.video_id(self.link.text()))

    def add_link(self) -> None:
        if not self._can_add():
            return
        why = self.vr.request(self.link.text(), tr("You"), mine=True)
        if why:
            self.tip.setText(tr("Not added: {why}.", why=tr(MINE_REFUSED.get(why, why))))
            return
        self.link.clear()
        self.tip.setText(tr("Checking with YouTube…"))

    def done(self, result: int) -> None:  # noqa: D401 (Qt naming)
        self._timer.stop()
        super().done(result)


def open_video_requests(window, rules: bool = True) -> VideoRequestsWindow | None:
    """The Video Requests list (from its item's right-click or its settings). None when the plugin isn't added."""
    from sprigcast.app.modal import modal

    if plugin() is None:
        return None
    card = VideoRequestsWindow(window, host=window, rules=rules)
    modal(card)
    return card
