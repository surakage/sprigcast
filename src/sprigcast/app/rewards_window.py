"""Tools → Rewards (user 2026-12-06): your channel point rewards on Twitch and Kick in one V1 window.

Like Twitch's "Edit a Custom Reward": the place's rewards on the left (SprigCast's first, another app's greyed and
read only), the chosen one's settings in the middle, and the card viewers will see on the right, updated as you
type. Every web call (sprigcast/rewards.py) runs on a worker thread; nothing runs on a timer.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import replace
from typing import Callable

import time

from PySide6.QtCore import QMimeData, QObject, QPointF, QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QPen, QFont, QFontMetrics, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from sprigcast import rewards
from sprigcast.app import a11y
from sprigcast.app import icons, platform_logos, reward_folders, theme
from sprigcast.app.card import FIELD_STYLE, CardDialog, flat_section, screen_room
from sprigcast.app.leaf_pops import ColorPill, _number, field_label
from sprigcast.app.live_stage import Switch
from sprigcast.app.media_dialog import Choice
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PLACE_NAMES = {"twitch": "Twitch", "kick": "Kick"}
DEFAULT_COLOR = {"twitch": "#9147FF", "kick": "#53FC18"}
LIST_W, FORM_W, CARD_W = 290, 480, 236
# (U1 size check, 1024x768: the window was 1126 wide) on a screen narrower than the full window, the list, the
# editor and What Viewers See each give up a little room; the editor 8 px more than it needs, so a scroll bar or
# a late row on a Mac (964 in 960 at 1024x768, runs after PR 1813) still fits inside the screen
SNUG_W = (252, 438, 190)
# (petal/pc-07 README s18) on a small screen (1024 wide) What Viewers See folds away: the eye beside Cost shows
# it in a card of its own, so nothing is lost and the list and the editor keep their room
FOLDED_W = (270, 500, 0)
FOLDED_FORM_LEAST = 470  # the editor's rows: Cost's box, points, Color and its 128 px pick
# the gaps between the cards (2 x 16), the pop-up's own edges (48) and the body's margins (24 + 20): 40 for the
# margins left the body 4 px past its scroll at 1024x768 on Windows (Oak's CI, 2026-12-10: 960 of 964)
EXTRA_W = 2 * 1 + 2 + 8  # (0.8 flat) two hairlines between the panes, the card's edge, the window's margins


def _widths(parent: QWidget | None) -> tuple[int, int, int]:
    side = getattr(parent, "HOST_SIDE", None)
    if side is not None and parent.width() > side:
        # (Dew, 0.7 test build 4: Chat > Rewards cut Apply at the right edge) inside the Chat window the panes
        # share the room its rail leaves, not the screen's: full, then snug, then What Viewers See folded away.
        # The pages' own width once it's on screen (its rail shrinks to icons in a narrow window), else a guess
        stack = getattr(parent, "stack", None)
        shown = stack.width() if stack is not None and parent.isVisible() else 0
        room = (shown if shown > 100 else parent.width() - side) - 4
        for widths in ((LIST_W, FORM_W, CARD_W), SNUG_W):
            if sum(widths) + 2 <= room:
                return widths
        list_w = max(220, min(FOLDED_W[0], room - 2 - FOLDED_W[1]))
        return list_w, max(FOLDED_FORM_LEAST, room - 2 - list_w), 0
    room = screen_room(parent)
    if room is not None and room.width() < LIST_W + FORM_W + CARD_W + EXTRA_W:
        return FOLDED_W
    return LIST_W, FORM_W, CARD_W
COST_MOST = 1_000_000  # points
LIMITS = (("max_per_stream", "Limit per Stream", "times", 9_999), ("max_per_viewer", "Limit per Viewer", "each", 9_999),
          ("cooldown_s", "Cooldown", "s", 604_800))  # "Limits" heads them: per stream, per viewer, a wait  # Twitch only; a week of seconds at most
TEXT_BOX = (f"QPlainTextEdit {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; font-weight: 700;"
            f" border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px; padding: 6px 8px; }}"
            f"QPlainTextEdit:focus {{ border-color: {theme.ACCENT}; }}")
PROMPT_ONE = 36  # Description, one line tall (a short screen)
RELOAD_EVERY_S = 5.0  # back to the window: the list is read again at most this often
NOTE_CSS = "background: transparent; font-weight: 700;"


class _Runner(QObject):
    """A web call on a worker thread; its answer back on the window's thread."""

    done = Signal(object, object, object)  # callback, result, error

    def __init__(self, parent: QObject):
        super().__init__(parent)
        self.done.connect(lambda back, result, error: back(result, error))

    def __call__(self, job: Callable, back: Callable) -> None:
        def work() -> None:
            try:
                result, error = job(), None
            except Exception as exc:  # noqa: BLE001 (said in plain words in the window)
                result, error = None, exc
            try:
                self.done.emit(back, result, error)
            except RuntimeError:  # the window closed while the place was still answering: nobody to tell
                log.info("rewards: an answer came after the window closed")

        threading.Thread(target=work, name="rewards", daemon=True).start()


def _words(error: Exception) -> str:
    text = str(error).strip() or tr("Something went wrong. Try again.")
    return text if isinstance(error, rewards.RewardError) else tr("Couldn't reach the place: {why}", why=text)


def _colour(reward: rewards.Reward) -> QColor:
    colour = QColor(reward.color or DEFAULT_COLOR.get(reward.platform, "#9147FF"))
    return colour if colour.isValid() else QColor(DEFAULT_COLOR["twitch"])


def _ink_on(colour: QColor) -> QColor:
    return QColor("#0b0f0d") if colour.lightnessF() > 0.78 else QColor("#ffffff")  # white on most, as the places draw it


TWITCH_DEFAULT_ICON = "https://static-cdn.jtvnw.net/custom-reward-images/default-4.png"  # Twitch's own default
ICONS: dict[str, bytes] = {}  # web address -> the picture's bytes, read once a run
_ASKED: set[str] = set()


def icon_url(reward: rewards.Reward) -> str:
    """(user 2026-12-06) the icon the place shows: the reward's own on Twitch, else Twitch's round default.
    Kick has no reward icons: "" (its tile keeps its colour and our glyph)."""
    if reward.platform != "twitch":
        return ""
    return reward.image or TWITCH_DEFAULT_ICON


def fetch_icon(url: str, then: Callable[[], None], run: Callable) -> None:
    """Read a reward icon once (on a worker thread), then call `then` to repaint."""
    if not url or url in ICONS or url in _ASKED:
        return
    _ASKED.add(url)

    def job() -> bytes:
        import urllib.request

        with urllib.request.urlopen(url, timeout=8) as reply:  # a small PNG from Twitch's picture server
            return reply.read(512 * 1024)

    def back(data, error) -> None:
        if error is None and data:
            ICONS[url] = data
            then()
        else:
            log.info("rewards: icon not read (%s)", type(error).__name__ if error else "empty")

    run(job, back)


def _art(reward: rewards.Reward, size: int, ratio: float) -> QPixmap:
    """The place's icon for it (read once from Twitch), or a round glyph in the ink that reads on its colour."""
    data = ICONS.get(icon_url(reward))
    if data:
        picture = QPixmap()
        if picture.loadFromData(data):
            picture = picture.scaled(round(size * ratio), round(size * ratio), Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
            picture.setDevicePixelRatio(ratio)
            return picture
    return icons.pixmap("pack:record", _ink_on(_colour(reward)).name(), size, ratio)


class RewardTile(QWidget):
    """The reward's square, as viewers see it: its colour, its picture, its cost under it."""

    def __init__(self, size: int, parent: QWidget | None = None):
        super().__init__(parent)
        self.side = size
        self.reward: rewards.Reward | None = None
        self.setFixedSize(size, size)

    def show_reward(self, reward: rewards.Reward | None) -> None:
        self.reward = reward
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if self.reward is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = _colour(self.reward)
        if not self.reward.enabled:
            colour.setAlphaF(0.45)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QColor(0, 0, 0, 60))
        p.setBrush(colour)
        p.drawRoundedRect(r, self.side * 0.18, self.side * 0.18)
        art = round(self.side * 0.56)
        ratio = max(1.0, self.devicePixelRatioF())
        picture = _art(self.reward, art, ratio)
        w, h = picture.width() / ratio, picture.height() / ratio
        p.drawPixmap(round(r.center().x() - w / 2), round(r.center().y() - h / 2), picture)
        if self.reward.paused:  # two bars over it, as the places show a paused reward
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 120))
            p.drawRoundedRect(r, self.side * 0.18, self.side * 0.18)
            bar = self.side * 0.09
            p.setBrush(QColor("#ffffff"))
            for dx in (-bar * 1.2, bar * 0.2):
                p.drawRoundedRect(QRectF(r.center().x() + dx, r.center().y() - bar * 2, bar, bar * 4), 2, 2)


class ViewerCard(QFrame):
    """(Twitch's Edit a Custom Reward) the card viewers will see, kept up to date as you type."""

    def __init__(self):
        super().__init__()
        self.setObjectName("viewerCard")
        # (0.8 flat, Petal pc-08) the card sits on the pane itself: no box round it
        self.setStyleSheet("#viewerCard { background: transparent; border: none; }")
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 14, 14, 12)
        box.setSpacing(8)
        self.tile = RewardTile(84)
        box.addWidget(self.tile, 0, Qt.AlignmentFlag.AlignHCenter)
        self.cost = QLabel()
        self.cost.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cost.setObjectName("viewerCost")
        self.cost.setStyleSheet(f"#viewerCost {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE};"
                                f" border-radius: 11px; padding: 2px 12px; color: {theme.TEXT_BRIGHT};"
                                " font-weight: 800; }")
        box.addWidget(self.cost, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title = QLabel()
        self.title.setWordWrap(True)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 16px; font-weight: 800;"
                                 " background: transparent;")
        box.addWidget(self.title)
        self.prompt = QLabel()
        self.prompt.setWordWrap(True)
        self.prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prompt.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        box.addWidget(self.prompt)
        self.ask = QLabel(tr("Viewers type a message"))
        self.ask.setWordWrap(True)  # (a narrow card cut it: "wers type a mess")
        self.ask.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ask.setObjectName("viewerAsk")
        self.ask.setStyleSheet(f"#viewerAsk {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                               f" border-radius: 10px; padding: 6px; color: {theme.LABEL}; font-weight: 600; }}")
        box.addWidget(self.ask)
        self.state = QLabel()
        self.state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state.setStyleSheet(f"color: {theme.WARN}; font-weight: 800; background: transparent;")
        box.addWidget(self.state)
        box.addStretch(1)

    def show_reward(self, reward: rewards.Reward | None) -> None:
        self.tile.show_reward(reward)
        if reward is None:
            for label in (self.cost, self.title, self.prompt, self.ask, self.state):
                label.hide()
            return
        self.cost.setText(f"◆ {reward.cost:,}")
        self.cost.show()
        self.title.setText(reward.title.strip() or tr("Reward name"))
        self.title.show()
        self.prompt.setText(reward.prompt.strip())
        self.prompt.setVisible(bool(reward.prompt.strip()))
        self.ask.setVisible(reward.ask_text)
        state = tr("Off: viewers can't see it") if not reward.enabled else tr("Paused") if reward.paused else ""
        self.state.setText(state)
        self.state.setVisible(bool(state))


def _ago(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes < 1:
        return tr("just now")
    if minutes < 60:
        return tr("{value} min ago", value=minutes)
    return tr("{value} h ago", value=minutes // 60)


class SessionList(QWidget):
    """This Session under What Viewers See: who redeemed the picked reward while you're live, newest first
    (community.session_redeems: cleared when the stream ends)."""

    SHOWN = 5

    def __init__(self):
        super().__init__()
        self.setStyleSheet("background: transparent;")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        # (0.8 flat) This Session on its own tinted bar, who redeemed it as flat rows under it
        bar, head, title = _pane_bar("This Session", top_line=True)
        self.count = QLabel("")
        self.count.setStyleSheet(f"color: {theme.MUTED}; font-weight: 700; background: transparent;")
        head.addWidget(self.count)
        head.addStretch(1)
        box.addWidget(bar)
        self.lines: list[tuple[QLabel, QLabel]] = []
        self.line_rows: list[QFrame] = []
        for _ in range(self.SHOWN):
            frame = QFrame()
            frame.setObjectName("sessionRow")
            frame.setStyleSheet(f"#sessionRow {{ background: transparent; border: none;"
                                f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
            frame.setFixedHeight(SESSION_ROW)
            line = QHBoxLayout(frame)
            line.setContentsMargins(14, 0, 14, 0)
            who, when = QLabel(), QLabel()
            who.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
            when.setStyleSheet(f"color: {theme.MUTED}; font-weight: 600; background: transparent;")
            who.setMinimumWidth(1)  # a long name is cut with …, never the card
            line.addWidget(who, 1)
            line.addWidget(when)
            box.addWidget(frame)
            self.lines.append((who, when))
            self.line_rows.append(frame)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setContentsMargins(14, 8, 14, 8)
        self.note.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; font-weight: 600; background: transparent;")
        box.addWidget(self.note)
        self.show_for(None)

    def show_for(self, reward: rewards.Reward | None) -> None:
        from sprigcast import community, plugin_hooks

        live = plugin_hooks.live_for_viewers() is not None
        found = community.session_redeems(reward.platform, reward.id) if reward is not None and reward.id else []
        self.count.setText(tr("{value} Redeemed", value=f"{len(found):,}") if found else "")
        now = time.monotonic()
        for frame, (who, when), hit in zip(self.line_rows, self.lines, found + [None] * self.SHOWN):
            frame.setVisible(hit is not None)
            if hit is not None:
                name = hit["user"] or tr("Someone")
                who.setText(who.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, 130))
                who.setToolTip(name)
                when.setText(_ago(now - hit["at"]))
        if not live:
            self.note.setText(tr("Shows who redeemed it while you're live."))  # (Petal: hints are sentences)
        elif not found:
            self.note.setText(tr("No one yet this stream. Clears when the stream ends."))
        else:
            self.note.setText(tr("Newest first. Clears when the stream ends."))


BAR_TALL = 42  # (0.8 flat) a pane's tinted title bar
FORM_ROW = 46  # a row of the reward's form
SESSION_ROW = 32


def _pane_bar(text: str, top_line: bool = False) -> tuple[QFrame, QHBoxLayout, QLabel]:
    """(0.8 flat, Petal pc-08) a pane's title bar: tinted, a hairline under it, its words at the pane's left edge
    (tools after them ride in the bar). Returns (the bar, its line, the words)."""
    bar = QFrame()
    bar.setObjectName("paneBar")
    top = f" border-top: 1px solid {theme.PANE_LINE};" if top_line else ""
    bar.setStyleSheet(f"#paneBar {{ background: {theme.PANE_TITLE}; border: none;{top}"
                      f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
    bar.setFixedHeight(BAR_TALL + (1 if top_line else 0))
    line = QHBoxLayout(bar)
    line.setContentsMargins(14, 0, 10, 0)
    line.setSpacing(8)
    words = QLabel(tt(text) if text else "")
    words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;")
    line.addWidget(words)
    return bar, line, words


def _split_line() -> QFrame:
    """The hairline between two panes, top to bottom."""
    line = QFrame()
    line.setFixedWidth(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    return line


class RewardRow(QAbstractButton):
    """One reward in the list: its tile, name and cost; another app's greyed with who made it."""

    H = 48  # (0.8 flat) rows split by hairlines, edge to edge
    INDENT = 18  # a reward inside a folder sits this far in

    def __init__(self, reward: rewards.Reward, indent: bool = False, move_to: Callable | None = None):
        super().__init__()
        self.reward = reward
        self.indent = indent
        self.move_to = move_to  # (reward, folder name or None): the window's; None for another app's reward
        self._press: QPointF | None = None
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(tr("Made by another app: only that app can change it") if not reward.ours else "")
        self.setAccessibleName(reward.title or tr("New reward"))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # (0.8 flat, Petal pc-08) a flat row over a hairline, edge to edge; the picked one raised
        _paint_flat_row(p, self, self.isChecked())
        r = QRectF(self.rect()).adjusted(4 + (self.INDENT if self.indent else 0), 0, -4, -1)
        faded = not self.reward.ours
        side = 32
        tile = QRectF(r.x() + 10, r.center().y() - side / 2, side, side)
        colour = _colour(self.reward)
        if faded or not self.reward.enabled:
            colour.setAlphaF(0.45)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(colour)
        p.drawRoundedRect(tile, 8, 8)
        ratio = max(1.0, self.devicePixelRatioF())
        art = _art(self.reward, 19, ratio)
        p.setOpacity(0.55 if faded else 1.0)
        p.drawPixmap(round(tile.center().x() - art.width() / ratio / 2),
                     round(tile.center().y() - art.height() / ratio / 2), art)
        x = tile.right() + 12
        name = QFont(self.font())
        name.setWeight(QFont.Weight.Bold)
        p.setFont(name)
        p.setPen(QColor(theme.TEXT_BRIGHT if self.isChecked() else theme.TEXT_BRIGHT if not faded else theme.LABEL))
        metrics = QFontMetrics(name)
        width = int(r.right() - x - 12)
        title = self.reward.title or tr("New reward")
        top = r.center().y() - (metrics.height() + 18) / 2
        p.drawText(QRectF(x, top, width, metrics.height()), Qt.AlignmentFlag.AlignLeft,
                   metrics.elidedText(title, Qt.TextElideMode.ElideRight, width))
        small = QFont(self.font())
        small.setPixelSize(12)
        small.setWeight(QFont.Weight.DemiBold)
        p.setFont(small)
        p.setPen(QColor(theme.LABEL))
        bits = [f"◆ {self.reward.cost:,}"]
        if not self.reward.ours and not self.indent:  # in Other Apps the folder already says so
            bits.append(tr("Made by another app"))
        elif not self.reward.enabled:
            bits.append(tr("Off"))
        elif self.reward.paused:
            bits.append(tr("Paused"))
        p.drawText(QRectF(x, top + metrics.height(), width, 18), Qt.AlignmentFlag.AlignLeft,
                   "  ·  ".join(bits))
        p.setOpacity(1.0)

    # Into a folder: dragged onto one, or right-click > Move To --------------------------------------------

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._press = event.position() if event.button() == Qt.MouseButton.LeftButton else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if (self._press is None or self.move_to is None or not self.reward.id
                or (event.position() - self._press).manhattanLength() < 8):
            super().mouseMoveEvent(event)
            return
        self._press = None
        self.setDown(False)
        data = QMimeData()
        data.setData(REWARD_MIME, self.reward.id.encode())
        drag = QDrag(self)
        drag.setMimeData(data)
        drag.setPixmap(self.grab())
        drag.setHotSpot(event.position().toPoint())
        drag.exec(Qt.DropAction.MoveAction)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self.move_to is None or not self.reward.id:
            return
        from sprigcast.app.menu_look import TICKED, V1Menu

        window = self.window()
        folders = window.folders.names() if isinstance(window, RewardsWindow) else []
        menu = V1Menu("", self)
        where = window.folders.folder_of(self.reward.id) if isinstance(window, RewardsWindow) else None
        move = menu.addMenu(tt("Move To"))
        for name in [None, *folders]:
            action = move.addAction(tr(name) if name else tt("No Folder"))
            action.setProperty(TICKED, name == where)
            action.triggered.connect(lambda _=False, n=name: self.move_to(self.reward, n))
        menu.addSeparator()
        menu.addAction(icons.icon("pack:folder", theme.TEXT, 16), tt("New Folder…")).triggered.connect(
            lambda: window.new_folder(self.reward) if isinstance(window, RewardsWindow) else None)
        menu.exec(event.globalPos())
        menu.deleteLater()


REWARD_MIME = "application/x-sprigcast-reward"


def _paint_flat_row(p: QPainter, row: QWidget, picked: bool) -> None:
    """(0.8 flat) a list row: no card, a hairline under it; the picked row raised, the one under the pointer lit."""
    r = QRectF(row.rect())
    p.setPen(Qt.PenStyle.NoPen)
    if picked or row.underMouse():
        p.setBrush(QColor(theme.RAISED if picked else theme.SELECT_BG))
        p.drawRect(r.adjusted(0, 0, 0, -1))
    p.setBrush(QColor(theme.PANE_LINE))
    p.drawRect(QRectF(r.x(), r.bottom() - 1, r.width(), 1))


class FolderRow(QAbstractButton):
    """(user 2026-12-06) A folder in Your Rewards: its arrow, folder tile, name and how many; a click opens or shuts
    it. Your own take rewards dropped on them; right-click renames or deletes. Other Apps is automatic."""

    H = 40

    def __init__(self, name: str, count: int, open_: bool, own: bool, window: "RewardsWindow"):
        super().__init__()
        self.name, self.count, self.open, self.own = name, count, open_, own
        self._window = window
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAcceptDrops(own)
        self._dropping = False
        self.setAccessibleName(tr(name))
        self.setToolTip(tr("Rewards other apps made: only those apps can change them") if not own
                        else tr("Drag a reward here to put it in this folder. Right-click to rename."))

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _paint_flat_row(p, self, False)
        if self._dropping:
            p.setPen(QPen(QColor(theme.ACCENT), 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(self.rect()).adjusted(1, 1, -1, -2))
        r = QRectF(self.rect()).adjusted(4, 0, -4, -1)
        # the arrow: right when shut, down when open
        c = QPointF(r.x() + 14, r.center().y())
        arrow = (QPolygonF([c + QPointF(-4, -3), c + QPointF(4, -3), c + QPointF(0, 3)]) if self.open
                 else QPolygonF([c + QPointF(-2.5, -5), c + QPointF(3.5, 0), c + QPointF(-2.5, 5)]))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.LABEL))
        p.drawPolygon(arrow)
        ratio = max(1.0, self.devicePixelRatioF())
        tile = icons.tile_pixmap("folder", "amber" if self.own else "slate", 24, ratio)
        p.drawPixmap(round(r.x() + 26), round(r.center().y() - 12), tile)
        x = r.x() + 58
        name = QFont(self.font())
        name.setWeight(QFont.Weight.ExtraBold)
        p.setFont(name)
        metrics = QFontMetrics(name)
        count = f"{self.count}"
        small = QFont(self.font())
        small.setPixelSize(12)
        small.setWeight(QFont.Weight.Bold)
        count_w = QFontMetrics(small).horizontalAdvance(count) + 14
        width = int(r.right() - x - count_w - 8)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(x, r.y(), width, r.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   metrics.elidedText(tr(self.name), Qt.TextElideMode.ElideRight, width))
        pill = QRectF(r.right() - count_w - 6, r.center().y() - 10, count_w, 20)  # (flat) the plain number
        p.setFont(small)
        p.setPen(QColor(theme.LABEL))
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, count)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if not self.own:
            return
        from sprigcast.app.menu_look import V1Menu, danger

        menu = V1Menu("", self)
        menu.addAction(icons.icon("pack:edit", theme.TEXT, 16), tt("Rename…")).triggered.connect(self.rename)
        gone = menu.addAction(tt("Delete Folder"))
        danger(gone)
        gone.triggered.connect(lambda: self._window.delete_folder(self.name))
        menu.exec(event.globalPos())
        menu.deleteLater()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self.own:
            self.rename()
        event.accept()

    def rename(self) -> None:
        from sprigcast.app.inline_rename import rename_in_place

        rename_in_place(self, self.rect().adjusted(54, 4, -40, -4), 54, self.name,
                        lambda new: self._window.rename_folder(self.name, new), "Folder Name")

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self.own and event.mimeData().hasFormat(REWARD_MIME):
            self._dropping = True
            self.update()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._dropping = False
        self.update()

    def dropEvent(self, event) -> None:  # noqa: N802
        self._dropping = False
        reward_id = bytes(event.mimeData().data(REWARD_MIME)).decode()
        event.acceptProposedAction()
        self._window.move_reward_id(reward_id, self.name)


def _switch_row(box: QVBoxLayout, text: str, tip: str = "") -> Switch:
    row = QHBoxLayout()
    row.setSpacing(12)
    name = QLabel(tt(text))
    name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;")
    name.setToolTip(tr(tip))
    switch = Switch()
    switch.setToolTip(tr(tip))
    switch.setAccessibleName(tt(text))
    switch.setCursor(Qt.CursorShape.PointingHandCursor)
    row.addWidget(name, 1)
    row.addWidget(switch)
    box.addLayout(row)
    return switch


def _tile_button(icon: str, shade: str, tip: str, name: str) -> QPushButton:
    """An icon-only button: its V1 tile alone (Add's green, Refresh's slate)."""
    button = QPushButton()
    button.setIcon(icons.press_tile_icon(icon, shade, 28))
    button.setIconSize(QSize(28, 28))
    button.setFixedSize(32, 32)
    button.setStyleSheet(theme.bare_icon_style(28))
    button.setToolTip(tip)
    button.setAccessibleName(name)
    button.setAutoDefault(False)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def _pane(width: int) -> tuple[QFrame, QVBoxLayout]:
    """(0.8 flat) one of the window's three panes: no card, a fixed width, its rows edge to edge."""
    frame = QFrame()
    frame.setObjectName("rewardsPane")
    frame.setStyleSheet("#rewardsPane { background: transparent; border: none; }")
    frame.setFixedWidth(width)
    box = QVBoxLayout(frame)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(0)
    return frame, box


def _count_label(widest: str) -> QLabel:
    """A box's letters count ("12 / 45") at the row's right, as wide as its widest so the box keeps its size."""
    count = QLabel()
    count.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; font-weight: 700; background: transparent;")
    count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    count.setFixedWidth(count.fontMetrics().horizontalAdvance(widest) + 4)
    return count


def _unit_label(words: str) -> QLabel:
    unit = QLabel(tr(words))
    unit.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px; font-weight: 700; background: transparent;")
    return unit


def _counted(text: str) -> tuple[QHBoxLayout, QLabel]:
    """A field's name with its letters count at the right ("12 / 45")."""
    row = QHBoxLayout()
    row.addWidget(field_label(text))
    row.addStretch(1)
    count = QLabel()
    count.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; font-weight: 700; background: transparent;")
    row.addWidget(count)
    return row, count


class _FitScroll(QScrollArea):
    """Its widget whole when there's room (a plain scroll area asks for at most ~24 lines); on a screen too short
    for it, the window can shrink and this scrolls instead of the cards running off the bottom."""

    def __init__(self, inner: QWidget):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet(theme.CLEAR_SCROLL)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidget(inner)

    def sizeHint(self) -> QSize:  # noqa: N802
        inner = self.widget().sizeHint()
        return QSize(inner.width(), inner.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.widget().minimumSizeHint().width(), 160)


def _stay_menu(parent: QWidget):
    """A V1 menu whose ticks don't close it: pick several blooms in one go."""
    from sprigcast.app.menu_look import V1Menu

    class _Stays(V1Menu):
        def mouseReleaseEvent(self, event) -> None:  # noqa: N802
            action = self.activeAction()
            if action is not None and action.isCheckable() and action.isEnabled():
                action.trigger()  # ticks it; the menu stays open for the next one
                return
            super().mouseReleaseEvent(event)

    return _Stays("", parent)


class RewardsWindow(CardDialog):
    """Tools → Rewards."""

    GIVES_BACK = True

    def __init__(self, parent: QWidget | None = None, run: Callable | None = None):
        self.list_w, self.form_w, self.card_w = _widths(parent)
        super().__init__("Rewards", parent, width=self.list_w + self.form_w + self.card_w + EXTRA_W)
        # (0.8 flat, Petal pc-08) the head bar: the star tile, the title, then Rewards | Queues and the place
        self.flat_shell(("star", "green"))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.run = run or _Runner(self)
        self.place = "twitch"
        self.lists: dict[str, list[rewards.Reward]] = {}
        self.picked: rewards.Reward | None = None
        self.busy = False
        self._loaded_at: dict[str, float] = {}  # platform -> when its list was last read
        self.folders = reward_folders.Folders("twitch")
        self._filling = False

        self.places = Choice(tuple(PLACE_NAMES.items()), "twitch", pill=True, stretch=False)
        self.places.setStyleSheet(
            f"#segmented {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 18px; }}"
            f"#segmented QPushButton {{ border: 1px solid transparent; border-radius: 14px; padding: 5px 18px;"
            f" color: {theme.SEG_TEXT}; background: transparent; font-weight: 700; }}"
            f"#segmented QPushButton:hover {{ color: {theme.TEXT}; }}" + theme.pick_checked("#segmented QPushButton"))
        self.places.layout().setContentsMargins(4, 4, 4, 4)
        for chip, place in zip(self.places.group.buttons(), PLACE_NAMES):
            chip.setMinimumHeight(30)
            chip.setIcon(QIcon(platform_logos.tile(place, 18)))
            chip.setIconSize(QSize(18, 18))
        self.places.group.idClicked.connect(lambda i: self.show_place(list(PLACE_NAMES)[i]))
        # on the title's line: one line less, so all of it fits a 1280 x 800 screen (Lichen)
        title = self._head.layout()
        title.setStretchFactor(self.heading, 0)
        title.addSpacing(6)
        # (user 2026-12-08, layout sheet 176) Rewards | Queues first, then the place (Rewards only)
        self.views = Choice((("rewards", "Rewards"), ("queues", "Queues")), "rewards", pill=True, stretch=False)
        self.views.setStyleSheet(self.places.styleSheet())
        self.views.layout().setContentsMargins(4, 4, 4, 4)
        for chip in self.views.group.buttons():
            chip.setMinimumHeight(30)
        self.views.group.idClicked.connect(lambda i: self.show_view(("rewards", "queues")[i]))
        from sprigcast.app.segmented import same_width

        same_width(self.places.group.buttons())  # (user 2026-12-24 "make sure they stay flush") in their own look
        same_width(self.views.group.buttons())
        title.addWidget(self.views)
        title.addSpacing(6)
        title.addWidget(self.places)
        title.addStretch(1)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT};")
        self.note.hide()
        self.body.addWidget(self.note)

        self.kick_off = self._kick_card()
        self.body.addWidget(self.kick_off)
        self.twitch_out = self._twitch_out_card()
        self.body.addWidget(self.twitch_out)
        self._read_for: dict[str, str] = {}  # place -> the account its list was read for (Twitch: the login)

        self.main = QWidget()
        self.main.setStyleSheet("background: transparent;")
        row = QHBoxLayout(self.main)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        # (0.8 flat, Petal pc-08) three panes split by hairlines, each as tall as the row, contents at the top
        row.addWidget(self._list_card())
        row.addWidget(_split_line())
        row.addWidget(self._form_card())
        self.folded = self.card_w == 0
        card_frame, card_box = _pane(self.card_w or CARD_W)
        self.viewer_frame = card_frame
        bar, _line, _words = _pane_bar("What Viewers See")
        card_box.addWidget(bar)
        self.viewer = ViewerCard()
        card_box.addWidget(self.viewer)
        self.session = SessionList()
        card_box.addWidget(self.session)
        card_box.addStretch(1)
        self.viewer_pop = None
        if self.folded:  # shown by the eye beside Cost, in a card of its own (Qt closes it on a click outside)
            self.viewer_pop = QFrame(self, Qt.WindowType.Popup)
            self.viewer_pop.setObjectName("viewerPop")
            self.viewer_pop.setStyleSheet(f"#viewerPop {{ background: {theme.PANEL}; border: 1px solid "
                                          f"{theme.EDGE_STRONG}; border-radius: 12px; }}")
            pop_box = QVBoxLayout(self.viewer_pop)
            pop_box.setContentsMargins(1, 1, 1, 8)
            pop_box.addWidget(card_frame)
        else:
            row.addWidget(_split_line())
            row.addWidget(card_frame)
        self.body.addWidget(self.main)
        from sprigcast.app.reward_queues import QueuesPage

        self.queues = QueuesPage(self._say)
        self.queues.setMinimumHeight(420)
        self.queues.setContentsMargins(20, 14, 20, 14)  # (flat body has no margins of its own)
        self.queues.hide()
        self.body.addWidget(self.queues)
        # (user 2026-12-06) Cancel and Save along the bottom, as every V1 pop-up: Cancel closes (so no red ×),
        # Save saves the reward shown and keeps the window open for the next
        # (user 2026-12-06 "need a way to save an update without closing the popup") Apply sits under the reward,
        # beside Delete, and keeps the window open; the bottom has one way out, Done (so no red ×)
        self.done_button = self.add_buttons("Done", cancel=None, close=True)
        self.done_button.setDefault(False)
        self.done_button.setAutoDefault(False)
        if getattr(self, "_cross", None) is not None:  # Done is the way out: one, not two
            self._cross.hide()
        # the "Saved" / "Reading" line beside Done, not a line of its own above the cards (fits 1280 x 800)
        self.body.removeWidget(self.note)
        self.note.setWordWrap(False)
        self.button_row.insertWidget(0, self.note, 1)
        self.save_button.setDefault(True)  # Enter in a box saves
        self.save_button.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        self.show_place("twitch")

    # Building ---------------------------------------------------------------------------------------------

    def _kick_card(self) -> QFrame:
        frame, box = flat_section("Kick Rewards", 10, (14, 12, 14, 16))
        frame.bar.setStyleSheet(frame.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        words = QLabel(tr("Turn this on to see and make your Kick rewards here. Then sign in to Kick again once "
                          "(Settings › Going Live › Destinations), so Kick lets SprigCast manage them."))
        words.setWordWrap(True)
        words.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(words)
        self.kick_switch = _switch_row(box, "Turn On Kick Rewards")
        self.kick_switch.toggled.connect(self._kick_turned)
        return frame

    def _twitch_out_card(self) -> QFrame:
        """(user 2026-12-16) rewards belong to the Twitch account that made them: signed out, there are none to show."""
        frame, box = flat_section("Twitch Rewards", 10, (14, 12, 14, 16))
        frame.bar.setStyleSheet(frame.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        words = QLabel(tr("Sign in to Twitch to see your rewards. Each Twitch account keeps its own rewards: sign in with "
                          "the account that made them and they come back just as you left them."))
        words.setWordWrap(True)
        words.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(words)
        # (Petal, build 18 B4) it named Settings › Going Live › Destinations: a Sign In button goes there
        self.sign_in = QPushButton(tt("Sign In"))
        self.sign_in.setStyleSheet(theme.button_style(15, "0px 16px") + theme.APPLY_COLORS
                                   + "QPushButton { min-height: 30px; max-height: 30px; font-weight: 800; }")
        self.sign_in.setFixedHeight(32)
        self.sign_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sign_in.setAutoDefault(False)
        self.sign_in.clicked.connect(self._sign_in)
        box.addWidget(self.sign_in, 0, Qt.AlignmentFlag.AlignHCenter)
        box.addStretch(1)  # (Hemlock) the words under the bar, the room below
        frame.hide()
        return frame

    def _list_card(self) -> QFrame:
        frame, box = _pane(self.list_w)
        # (user 2026-12-06 "refresh just need to be an icon only and move them in the rewards area") the list's
        # own tools beside its title: Refresh and Add as tiles, riding in the pane's title bar (0.8 flat)
        bar, head, _words = _pane_bar("Your Rewards")
        head.addStretch(1)
        self.refresh_button = _tile_button("refresh", "slate", tr("Read your rewards again"), tt("Refresh"))
        self.refresh_button.clicked.connect(lambda: self.load(self.place))
        head.addWidget(self.refresh_button)
        self.folder_button = _tile_button("folder", "amber", tr("Make a folder for your rewards"), tt("New Folder"))
        self.folder_button.clicked.connect(lambda: self.new_folder())
        head.addWidget(self.folder_button)
        self.add = _tile_button("add", theme.TOOL_TILES["add"], tr("Make a new reward"), tt("Add"))
        self.add.clicked.connect(self.new_reward)
        head.addWidget(self.add)
        box.addWidget(bar)
        # (petal/pc-07 README s18) Find a Reward: only the rewards whose name has the words, in their folders
        find_row = QFrame()
        find_row.setObjectName("findRow")
        find_row.setStyleSheet(f"#findRow {{ background: transparent; border: none;"
                               f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        find_box = QVBoxLayout(find_row)
        find_box.setContentsMargins(12, 8, 12, 8)
        self.find = QLineEdit()
        self.find.setStyleSheet(FIELD_STYLE)
        self.find.setMinimumHeight(34)
        self.find.setPlaceholderText(tt("Find a Reward"))
        self.find.setClearButtonEnabled(True)
        self.find.addAction(icons.icon("search", theme.MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        a11y.name_field(self.find)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.find.textChanged.connect(self._filter)
        find_box.addWidget(self.find)
        box.addWidget(find_row)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet(theme.CLEAR_SCROLL)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(RewardRow.H * 4)  # grows with the editor's height
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        self.rows_box = QVBoxLayout(holder)
        self.rows_box.setContentsMargins(0, 0, 0, 0)
        self.rows_box.setSpacing(0)  # (flat) the rows' own hairlines split them
        self.rows_box.addStretch(1)
        scroll.setWidget(holder)
        self.empty = QLabel()  # under the title, where the rows would start (not at the card's foot)
        self.empty.setWordWrap(True)
        self.empty.setContentsMargins(14, 10, 14, 0)
        self.empty.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        box.addWidget(self.empty)
        box.addWidget(scroll, 1)
        self.list_scroll = scroll
        return frame

    def _form_row(self, fields: QVBoxLayout, name: str = "") -> tuple[QFrame, QHBoxLayout]:
        """(0.8 flat, Petal pc-08) one of the form's rows: its name at the left, its box after it, a hairline
        under it, edge to edge."""
        frame = QFrame()
        frame.setObjectName("formRow")
        frame.setStyleSheet(f"#formRow {{ background: transparent; border: none;"
                            f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        frame.setFixedHeight(self.row_tall)  # one height for every row: a two-line note stays inside its row
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(14, 5, 14, 5)
        outer.setSpacing(4)
        line = QHBoxLayout()
        line.setSpacing(10)
        if name:
            label = field_label(name)
            label.setFixedWidth(self.label_w)
            line.addWidget(label)
        outer.addLayout(line)
        fields.addWidget(frame)
        return frame, line

    def _form_card(self) -> QFrame:
        frame, box = _pane(self.form_w)
        self.form_frame = frame
        bar, _line, self.form_title = _pane_bar("")
        self.form_title.setMinimumWidth(1)
        box.addWidget(bar)
        notes = QVBoxLayout()
        notes.setContentsMargins(14, 0, 14, 0)
        notes.setSpacing(0)
        self.owner = QLabel(tr("Made by another app, so only that app can change it. SprigCast shows it here so "
                               "you can see all your rewards in one place."))
        self.owner.setWordWrap(True)  # (0.8 flat) at the pane's foot, where Delete and Apply would be: one height
        self.owner.setStyleSheet(f"color: {theme.WARN}; font-size: 12px; font-weight: 700; background: transparent;")
        # (Lichen, 0.6 test build 2: with no rewards the form card hid and the other two floated apart) with
        # nothing picked the card stays, at its full size, with a line on what to do
        self.form_none = QLabel()
        self.form_none.setWordWrap(True)
        self.form_none.setContentsMargins(0, 10, 0, 10)
        self.form_none.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        self.form_none.hide()
        notes.addWidget(self.form_none)
        box.addLayout(notes)
        # (Petal, 1024x768) a short screen: the rows a little shorter, so Limits shows whole
        room = screen_room(self)
        self.short = room is not None and room.height() < 860
        self.row_tall = FORM_ROW  # (the boxes are 36 high: a shorter row crowds them)
        self.label_w = max(field_label(words).sizeHint().width() for words in ("Name", "Description", "Cost",
                                                                              "Show In")) + 6
        self.fields = QWidget()
        self.fields.setStyleSheet("background: transparent;")
        fields = QVBoxLayout(self.fields)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setSpacing(0)
        _row, line = self._form_row(fields, "Name")
        self.name = QLineEdit()
        self.name.setStyleSheet(FIELD_STYLE)
        self.name.setMinimumHeight(34)
        self.name.setPlaceholderText(tr("Hydrate!"))
        self.name.textChanged.connect(self._changed)
        line.addWidget(self.name, 1)
        self.name_count = _count_label("200 / 200")  # (both counts one width: the two boxes line up)
        line.addWidget(self.name_count)
        _row, line = self._form_row(fields, "Description")
        self.prompt = QPlainTextEdit()
        self.prompt.setStyleSheet(TEXT_BOX)
        # (0.8 flat) one line in the row, as the drawing; longer words scroll inside it
        self.prompt.setFixedHeight(PROMPT_ONE)
        self.prompt.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.prompt.setPlaceholderText(tr("What viewers get, in a sentence"))
        self.prompt.textChanged.connect(self._prompt_changed)
        line.addWidget(self.prompt, 1)
        self.prompt_count = _count_label("200 / 200")
        line.addWidget(self.prompt_count)
        # (user 2026-12-06 "shrink the boxes to match the max amount") Cost and Color on one row
        _row, line = self._form_row(fields, "Cost")
        self.cost = _number(100, 1, COST_MOST)
        # no thousands comma in the box (user 2026-12-06, the input bug: a comma got in the way of typing)
        self.cost.valueChanged.connect(self._changed)
        line.addWidget(self.cost)
        line.addWidget(_unit_label("points"))
        self.eye = None
        if self.card_w == 0:  # small screen: What Viewers See folded away, a click away here
            self.eye = _tile_button("eye", "blue", tr("What viewers see, and who redeemed it this stream"),
                                    tt("What Viewers See"))
            self.eye.clicked.connect(self.show_viewer_card)
            line.addWidget(self.eye)
        line.addStretch(1)
        line.addWidget(field_label("Color"))
        self.colour = ColorPill(DEFAULT_COLOR["twitch"], on_change=self._changed, alpha=False)
        self.colour.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.colour.setFixedWidth(128)
        line.addWidget(self.colour)
        # the on/offs two to a row (Petal: On | Paused, Type a Message | Skip the Queue)
        tiles = (("On", "Off: viewers don't see it"), ("Paused", "Viewers see it but can't redeem it for now"),
                 ("Type a Message", "Viewers must write something to redeem it"),
                 ("Skip the Queue", "Redemptions are marked done right away"))
        made = []
        for n in range(0, len(tiles), 2):
            _row, line = self._form_row(fields)
            line.setSpacing(0)
            for k, (words, tip) in enumerate(tiles[n:n + 2]):
                if k:
                    line.addSpacing(24)
                half = QHBoxLayout()
                half.setSpacing(8)
                name = field_label(words)
                name.setToolTip(tr(tip))
                switch = Switch()
                switch.setToolTip(tr(tip))
                switch.setAccessibleName(tt(words))
                switch.setCursor(Qt.CursorShape.PointingHandCursor)
                half.addWidget(name, 1)
                half.addWidget(switch)
                line.addLayout(half, 1)
                made.append(switch)
        self.on, self.paused, self.ask, self.skip = made
        for switch in made:
            switch.toggled.connect(self._changed)
        # (user 2026-12-12 "turns off rewards in certain scenes and show them in the ones you want in the rewards
        # area") Show In: the blooms this reward is on in; off, hidden from viewers, in every other bloom
        _row, line = self._form_row(fields, "Show In")
        self.blooms_button = QPushButton(tt("Every Bloom"))
        # (Petal 419) a pick: the field look of the other drop-downs, not a raised button
        self.blooms_button.setStyleSheet(
            f"QPushButton {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; border: 1px solid {theme.FIELD_EDGE};"
            " border-radius: 9px; padding: 0px 14px; min-height: 32px; max-height: 32px; font-weight: 700; }"
            f"QPushButton:hover, QPushButton:focus {{ border-color: {theme.ACCENT}; }}" + theme.menu_arrow_style(pad=12))
        self.blooms_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.blooms_button.setAutoDefault(False)
        self.blooms_menu = _stay_menu(self)
        self.blooms_menu.aboutToShow.connect(self._fill_blooms_menu)
        self.blooms_button.setMenu(self.blooms_menu)
        line.addWidget(self.blooms_button)
        line.addSpacing(4)
        self.blooms_note = QLabel()  # (0.8 flat) on the row, after the pick: the row keeps its height
        self.blooms_note.setWordWrap(True)
        self.blooms_note.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; background: transparent;")
        self.blooms_note.hide()
        line.addWidget(self.blooms_note, 1)
        line.addStretch(0)
        self.limits = QWidget()
        self.limits.setStyleSheet("background: transparent;")
        # (Dew's sweep 26) Twitch's Limits keep their room on the other places, so the window keeps one height
        # as you switch places instead of growing and shrinking under the pointer
        kept = self.limits.sizePolicy()
        kept.setRetainSizeWhenHidden(True)
        self.limits.setSizePolicy(kept)
        limits = QVBoxLayout(self.limits)
        limits.setContentsMargins(0, 0, 0, 0)
        limits.setSpacing(0)
        # (0.8 flat, Petal pc-08: the ONE change) the three Limits are three flat rows: name, value, unit, switch
        unit_w = max(_unit_label(words).sizeHint().width() for _k, _w, words, _m in LIMITS)
        self.limit_boxes = {}
        box_w = max(_number(1, 1, most).minimumWidth() for _k, _w, _u, most in LIMITS)  # one column of boxes
        for key, words, unit_words, most in LIMITS:
            _row, line = self._form_row(limits)
            name = field_label(words)
            line.addWidget(name, 1)
            number = _number(1, 1, most)  # as wide as its biggest value
            number.setFixedWidth(box_w)
            number.valueChanged.connect(self._changed)
            line.addWidget(number)
            unit = _unit_label(unit_words)
            unit.setFixedWidth(unit_w)
            line.addWidget(unit)
            switch = Switch()
            switch.setAccessibleName(tt(words))
            switch.setCursor(Qt.CursorShape.PointingHandCursor)
            line.addWidget(switch)
            switch.toggled.connect(number.setEnabled)
            switch.toggled.connect(self._changed)
            self.limit_boxes[key] = (switch, number)
        fields.addWidget(self.limits)
        # (Lichen, 0.6 test build 5: on Ubuntu at 1280x800 the bottom of the three cards was under the screen's
        # edge) the fields scroll when a short screen can't hold them; Delete and Apply stay at the card's foot
        self.fields_scroll = _FitScroll(self.fields)
        box.addWidget(self.fields_scroll)
        # the scroll bar, when there is one, beside the fields and not over their right edge: the card grows by it
        self.fields_scroll.verticalScrollBar().rangeChanged.connect(self._room_for_bar)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(14, 10, 14, 12)
        buttons.setSpacing(10)
        # (0.8 flat) what's wrong rides between Delete and Apply, so the pane never grows a line under the pointer
        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(NOTE_CSS + f"color: {theme.WARN}; font-size: 12px;")
        self.delete_button = QPushButton(tt("Delete"))
        from sprigcast.app.card import BAR_BUTTON

        self.delete_button.setStyleSheet(theme.REMOVE_PILL + BAR_BUTTON)  # (Petal 419) both foot buttons 28 px
        self.delete_button.setAutoDefault(False)
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.clicked.connect(self._delete)
        buttons.addWidget(self.delete_button)
        buttons.addWidget(self.owner, 1)
        buttons.addWidget(self.problem, 1)
        buttons.addStretch(0)
        from sprigcast.app.card import PRIMARY_PILL

        # (user 2026-12-06 "instead of save apply ... next to delete ... leave done by itself") Apply's sky blue:
        # it sends the change to the platform and the window stays open; Done alone closes
        self.save_button = QPushButton(tt("Apply"))
        self.save_button.setStyleSheet(PRIMARY_PILL + theme.APPLY_COLORS + BAR_BUTTON)
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.setToolTip(tr("Send this reward to the platform. The window stays open."))
        self.save_button.clicked.connect(self._save)
        buttons.addWidget(self.save_button)
        box.addLayout(buttons)
        box.addStretch(1)  # the rows and their buttons at the top when the pane is taller than them
        for kept in (self.fields, self.save_button):
            policy = kept.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            kept.setSizePolicy(policy)
        return frame

    # The list ---------------------------------------------------------------------------------------------

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # (0.8 flat) the Limits' boxes one column: each as wide as the widest once fitted to this PC's fonts
        # (Petal 419) Cost's box too: one number-box width in the form
        boxes = [number for _switch, number in self.limit_boxes.values()] + [self.cost]
        widest = max(number.width() for number in boxes)
        for number in boxes:
            number.setFixedWidth(widest)
        QTimer.singleShot(0, self, self._fit_screen)
        if getattr(self, "_session_timer", None) is None:  # This Session's "2 min ago": only while open
            self._session_timer = QTimer(self)
            self._session_timer.setInterval(5000)
            self._session_timer.timeout.connect(lambda: self.session.show_for(self.picked))
        self._session_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if getattr(self, "_session_timer", None) is not None:
            self._session_timer.stop()

    BAR = 14

    def _room_for_bar(self, _low: int, high: int) -> None:
        bar = self.BAR if high > 0 else 0
        if self.folded:  # no What Viewers See beside it to give up the room: the fields keep it for the bar
            over = self.fields_scroll.style().styleHint(QStyle.StyleHint.SH_ScrollBar_Transient, None,
                                                        self.fields_scroll)
            self.fields.layout().setContentsMargins(0, 0, bar if over else 0, 0)
            return
        # a bar drawn over the fields (Mac's own bars come and go over the content) needs room kept beside them;
        # one that takes its own room already narrows the view, and the room kept twice cut the fields' right
        # edge (Rewards at 1280x800: the Limits row 5 px under the bar)
        over = self.fields_scroll.style().styleHint(QStyle.StyleHint.SH_ScrollBar_Transient, None, self.fields_scroll)
        self.fields.layout().setContentsMargins(0, 0, bar if over else 0, 0)
        # (What Viewers See gives up the room: the window keeps its width) but never below what its own card needs:
        # at 1024x768 (snug widths) its card needs all 190 px, and the window's body ran 4 px sideways
        # past its scroll whenever the editor's fields scrolled (U1 size check, PR 1575's run)
        least = self.viewer_frame.layout().minimumSize().width() if self.viewer_frame.layout() is not None else 0
        viewer = max(self.card_w - bar, least) if bar else self.card_w
        given = self.card_w - viewer  # what it can't give, the fields give up to the bar instead
        if self.form_frame.width() != self.form_w + given or self.viewer_frame.width() != viewer:
            self.viewer_frame.setFixedWidth(viewer)
            self.form_frame.setFixedWidth(self.form_w + given)
            QTimer.singleShot(0, self, self._widen_to_fit)

    def _fit_screen(self) -> None:
        """(Lichen, 0.6 test build 5: on Ubuntu at 1280x800 the three cards ran under the screen's bottom edge) on
        a screen too short for the window, the cards row gives up the height it's over by: the editor's fields
        and the list scroll inside their cards, and Delete, Apply and Done stay on screen."""
        self.main.setMaximumHeight(16777215)
        scroll = self._scroll
        over = scroll._need() - scroll._room()
        if over > 0:
            self.main.setMaximumHeight(max(self.main.minimumSizeHint().height(), self.main.sizeHint().height() - over))
        scroll._needed = None
        scroll._refit()
        # (Mac size check, 1024x768: the body ran 4 px sideways, 964 in 960) a scroll bar or a row that comes after
        # the first fit takes width the card was measured without: widened again once it's laid out
        QTimer.singleShot(0, self, self._widen_to_fit)

    def show_view(self, view: str) -> None:
        """Rewards (the place's rewards) or Queues (which redemptions wait for each other)."""
        self.views.set_value(view)
        queues = view == "queues"
        self.places.setVisible(not queues)
        self.queues.setVisible(queues)
        self._say("")
        if queues:
            self.main.hide()
            self.kick_off.hide()
            self.twitch_out.hide()
            self.save_button.hide()
            self.queues.start()
        else:
            self.queues.stop()
            self.show_place(self.place)

    def show_place(self, place: str) -> None:
        self.place = place
        self.places.set_value(place)
        from sprigcast import community

        account = community._account() if place == "twitch" else place
        if place in self._read_for and self._read_for[place] != account:  # another account signed in since: its own
            self.lists.pop(place, None)
            self.picked = None
        twitch_out = place == "twitch" and not account
        self.twitch_out.setVisible(twitch_out)
        kick_off = place == "kick" and not QSettings().value(rewards.KICK_REWARDS, False, type=bool)
        self.kick_off.setVisible(kick_off)
        kick_off = kick_off or twitch_out  # (either way: no list, no tools)
        self.main.setVisible(not kick_off)
        self.refresh_button.setVisible(not kick_off)
        self.folder_button.setVisible(not kick_off)
        self.add.setVisible(not kick_off)
        self.save_button.setVisible(not kick_off and self.picked is not None and self.picked.ours)
        self.limits.setVisible(place == "twitch")
        if kick_off:
            self._say("")
            return
        if place in self.lists:
            self._fill(self.lists[place])
        else:
            self.load(place)

    def load(self, place: str, quiet: bool = False) -> None:
        """Read the platform's rewards. quiet: in the background (back to the window, after a save): no "Reading"
        line, and the reward being edited keeps what's typed in its form."""
        self._loaded_at[place] = time.monotonic()
        from sprigcast import community

        asked_for = community._account() if place == "twitch" else place
        if not quiet:
            self._say(tr("Reading your {place} rewards…", place=PLACE_NAMES[place]))
            self._busy(True)

        def back(found, error) -> None:
            if not quiet:
                self._busy(False)
            if error is not None:
                if quiet:
                    return  # the list on show stays; a Refresh says what's wrong
                self.lists.pop(place, None)
                if place == self.place:
                    self._fill([])
                    self._say(_words(error), warn=True)
                return
            self.lists[place] = list(found or [])
            self._read_for[place] = rewards.LAST_FOR.get(place) or asked_for
            if place == self.place:
                if not quiet:
                    self._say("")
                self._fill(self.lists[place], keep_form=quiet)

        self.run(lambda: rewards.list_rewards(place), back)

    def changeEvent(self, event) -> None:  # noqa: N802
        """(user 2026-12-06, a rename on Twitch didn't show) back to the window: the list is read again, at most once
        every few seconds, so names changed or freed on Twitch count straight away."""
        super().changeEvent(event)
        from PySide6.QtCore import QEvent

        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            if getattr(self, "queues", None) is not None and self.queues.isVisible():
                return
            place = getattr(self, "place", None)
            if place == "twitch" and not self.busy and self._account_changed(place):
                self.show_place(place)  # signed in, out or as someone else meanwhile: that account's rewards
                return
            if (place in self.lists and not self.busy
                    and time.monotonic() - self._loaded_at.get(place, 0.0) >= RELOAD_EVERY_S):
                self.load(place, quiet=True)

    def _account_changed(self, place: str) -> bool:
        from sprigcast import community

        account = community._account()
        if not account:
            return not self.twitch_out.isVisible()
        return self.twitch_out.isVisible() or self._read_for.get(place, account) != account

    def _fill(self, found: list[rewards.Reward], keep: str | None = None, keep_form: bool = False) -> None:
        """The list: your folders A-Z (each open one's rewards A-Z under it), then your rewards in no folder A-Z,
        then Other Apps (rewards another app made, by themselves). keep_form: the form isn't refilled."""
        # (user 2026-12-06) a save made the list again and it jumped to the bottom. Where it was before the first of
        # several quick fills (a save fills it, then reads Twitch's list and fills it again).
        was_at = getattr(self, "_list_at", None)
        if was_at is None:
            was_at = self._list_at = self.list_scroll.verticalScrollBar().value()
        while self.rows_box.count() > 1:
            item = self.rows_box.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()  # gone now, deleted later
                item.widget().deleteLater()
        self.rows: list[RewardRow] = []
        self.folder_rows: list[FolderRow] = []
        folders = self.folders = reward_folders.Folders(self.place)
        folders.prune({r.id for r in found if r.id})
        a_z = lambda rs: sorted(rs, key=lambda r: (r.title.lower(), r.id))  # noqa: E731
        ours = [r for r in found if r.ours]
        others = a_z([r for r in found if not r.ours])
        filed = {i for ids in folders.folders.values() for i in ids}
        for name in folders.names():
            inside = a_z([r for r in ours if r.id in folders.folders[name]])
            self._add_folder(name, inside, own=True)
        for reward in a_z([r for r in ours if r.id not in filed]):
            self._add_row(reward, indent=False)
        if others:
            self._add_folder(reward_folders.OTHER, others, own=False)
        self.empty.setText(tr("No rewards yet.") if not found else "")
        self.empty.setVisible(not found)
        wanted = keep or (self.picked.id if self.picked and self.picked.platform == self.place else None)
        listed = [row.reward for row in self.rows]
        chosen = (next((r for r in found if r.id == wanted), None) or (listed[0] if listed else None)
                  or (found[0] if found else None))
        if (keep_form and self.picked is not None and self.picked.ours
                and (not self.picked.id or chosen is not None and chosen.id == self.picked.id)):
            # your reward being edited stays in the form as typed; its row and the name check use the new list
            if self.picked.id:
                self.picked = replace(self.picked, image=chosen.image)
            for row in self.rows:
                row.setChecked(bool(self.picked.id) and row.reward.id == self.picked.id)
            self._changed()
            self._keep_place(was_at)
            return
        self.pick(chosen)
        self._filter()
        self._keep_place(was_at)

    def _keep_place(self, was_at: int) -> None:
        """After the list is made again: back where it was scrolled, and the picked reward in view. Once the new rows
        are laid out (focus leaving a removed row had sent the list to its last row)."""
        from PySide6.QtCore import QTimer

        def put_back(last: bool) -> None:
            holder, view = self.list_scroll.widget(), self.list_scroll.viewport()
            holder.layout().activate()  # the new rows' height now, so the scroll bar's range is right
            holder.resize(view.width(), max(view.height(), holder.sizeHint().height()))
            self.list_scroll.verticalScrollBar().setValue(was_at)
            picked = next((row for row in self.rows if row.isChecked()), None)
            if picked is not None:
                self.list_scroll.ensureWidgetVisible(picked, 0, 8)
            if last:
                self._list_at = None

        put_back(False)
        QTimer.singleShot(0, self, lambda: put_back(True))  # (with the window: closed first, it never fires)

    def _add_folder(self, name: str, inside: list[rewards.Reward], own: bool) -> None:
        open_ = name not in self.folders.shut
        row = FolderRow(name, len(inside), open_, own, self)
        row.inside = inside
        row.clicked.connect(lambda _=False, n=name: self._toggle_folder(n))
        self.rows_box.insertWidget(self.rows_box.count() - 1, row)
        self.folder_rows.append(row)
        if open_:
            for reward in inside:
                self._add_row(reward, indent=True)

    def _add_row(self, reward: rewards.Reward, indent: bool) -> None:
        row = RewardRow(reward, indent=indent, move_to=self.move_reward if reward.ours else None)
        row.clicked.connect(lambda _=False, r=reward: self.pick(r))
        self.rows_box.insertWidget(self.rows_box.count() - 1, row)
        self.rows.append(row)
        fetch_icon(icon_url(reward), self._repaint, self.run)  # Twitch's icon for it, read once

    # Folders (SprigCast's own: the platforms have none) ---------------------------------------------------

    def _toggle_folder(self, name: str) -> None:
        self.folders.toggle(name)
        self._fill(self.lists.get(self.place, []), keep_form=True)

    def new_folder(self, reward: rewards.Reward | None = None) -> str:
        """A new folder (with `reward` in it when given), its name ready to type over."""
        name = self.folders.add(tr("New Folder"))
        if reward is not None and reward.id:
            self.folders.move(reward.id, name)
        self._fill(self.lists.get(self.place, []), keep_form=True)
        row = next((r for r in self.folder_rows if r.name == name), None)
        if row is not None and self.isVisible():
            row.rename()
        return name

    def rename_folder(self, old: str, new: str) -> None:
        if self.folders.rename(old, new) != old:
            self._fill(self.lists.get(self.place, []), keep_form=True)

    def delete_folder(self, name: str) -> None:
        self.folders.remove(name)  # its rewards stay, out of any folder
        self._fill(self.lists.get(self.place, []), keep_form=True)

    def move_reward(self, reward: rewards.Reward, name: str | None) -> None:
        self.move_reward_id(reward.id, name)

    def move_reward_id(self, reward_id: str, name: str | None) -> None:
        if not reward_id:
            return
        self.folders.move(reward_id, name)
        if name in self.folders.shut:
            self.folders.toggle(name)  # open it, so you see where it went
        self._fill(self.lists.get(self.place, []), keep_form=True)

    def _repaint(self) -> None:
        for row in getattr(self, "rows", []):
            row.update()
        self.viewer.tile.update()

    def new_reward(self) -> None:
        draft = rewards.Reward(platform=self.place, title="", cost=100, color=DEFAULT_COLOR[self.place], ours=True)
        for row in getattr(self, "rows", []):
            row.setChecked(False)
        fetch_icon(icon_url(draft), self._repaint, self.run)
        self.pick(draft)
        self.name.setFocus()

    def pick(self, reward: rewards.Reward | None) -> None:
        self.picked = reward
        for row in getattr(self, "rows", []):
            row.setChecked(reward is not None and row.reward is reward)
        self.form_none.setVisible(reward is None)
        self.fields.setVisible(reward is not None)
        self._filling = True
        try:
            if reward is None:
                self.form_title.setText(tt("No Reward Picked"))
                self.form_none.setText(tr("Pick a reward on the left, or press + to make one.")
                                       if getattr(self, "rows", None) else tr("Press + to make your first reward."))
                self.owner.hide()
                self.problem.setText("")
                self.delete_button.hide()
                self.save_button.hide()
                self.viewer.show_reward(None)
                return
            self.form_title.setText(tr("New Reward") if not reward.id else reward.title or tr("Reward"))
            self.owner.setVisible(not reward.ours)
            self.fields.setEnabled(reward.ours)
            self.name.setMaxLength(rewards.TITLE_MAX[reward.platform])
            self.name.setText(reward.title)
            self.prompt.setPlainText(reward.prompt)
            self._fit_prompt()
            self.cost.setValue(max(1, reward.cost))
            self.colour.set_value(reward.color or DEFAULT_COLOR[reward.platform])
            self.on.setChecked(reward.enabled)
            self.paused.setChecked(reward.paused)
            self.ask.setChecked(reward.ask_text)
            self.skip.setChecked(reward.skip_queue)
            for key, (switch, number) in self.limit_boxes.items():
                value = int(getattr(reward, key) or 0)
                switch.setChecked(value > 0)
                number.setEnabled(value > 0)
                number.setValue(value if value > 0 else (60 if key == "cooldown_s" else 1))
            self.delete_button.setVisible(reward.ours and bool(reward.id))
            self.save_button.setVisible(reward.ours)
            self._show_blooms(reward)
        finally:
            self._filling = False
        self.session.show_for(reward)
        self._changed()

    # Find a Reward and the folded What Viewers See --------------------------------------------------------

    def _filter(self, *_args) -> None:
        """Only the rewards whose name has the typed words (and their folders); empty: every one."""
        words = self.find.text().strip().lower().split()
        hits = lambda r: all(w in r.title.lower() for w in words)  # noqa: E731
        for row in getattr(self, "rows", []):
            row.setVisible(hits(row.reward))
        for folder in getattr(self, "folder_rows", []):
            # a shut folder with a hit inside still shows, so you can open it
            folder.setVisible(not words or any(hits(r) for r in getattr(folder, "inside", [])))
        if words and not any(row.isVisibleTo(self) for row in getattr(self, "rows", [])) \
                and not any(f.isVisibleTo(self) for f in getattr(self, "folder_rows", [])):
            self.empty.setText(tr("No reward has those words."))
            self.empty.show()
        elif self.empty.text() == tr("No reward has those words."):
            self.empty.setText("")
            self.empty.hide()

    def show_viewer_card(self) -> None:
        """Small screens: What Viewers See (and This Session) in a card beside the eye, closed by a click away."""
        if self.viewer_pop is None or self.eye is None:
            return
        if self.viewer_pop.isVisible():
            self.viewer_pop.hide()
            return
        self.session.show_for(self.picked)
        self.viewer_pop.adjustSize()
        at = self.eye.mapToGlobal(self.eye.rect().topRight())
        x, y = at.x() + 10, at.y() - 40
        # (Petal) inside the window, 8 px from its edges: upward from the eye when there's no room under it
        card = getattr(self, "_card", None)
        inside = card.geometry().translated(self.geometry().topLeft()) if card is not None else self.geometry()  # the card, not its shadow
        x = max(inside.left() + 8, min(x, inside.right() - self.viewer_pop.width() - 8))
        y = max(inside.top() + 8, min(y, inside.bottom() - self.viewer_pop.height() - 8))
        self.viewer_pop.move(x, y)
        self.viewer_pop.show()

    # Show In ----------------------------------------------------------------------------------------------

    def _bloom_names(self) -> list[str]:
        """The garden's blooms, by name, in list order (a linked twin once: it switches with its partner)."""
        col = getattr(self.parent(), "collection", None)
        if col is None:
            return []
        seen, out = set(), []
        for bloom in col.bloom_choices():
            if bloom.name not in seen:
                seen.add(bloom.name)
                out.append(bloom.name)
        return out

    def _show_blooms(self, reward: rewards.Reward) -> None:
        """The Show In pill's words and whether it can be used for this reward."""
        from sprigcast import community, reward_blooms

        names = reward_blooms.blooms_of(reward.platform, reward.id)
        managed = community.managed_by_plugin(reward.platform, reward.id)
        self.blooms_button.setEnabled(reward.ours and bool(reward.id) and not managed)
        if not names or managed:
            words = tt("Every Bloom")
        elif len(names) == 1:
            words = names[0]
        else:
            words = tr("{count} Blooms", count=len(names))
        self.blooms_button.setText(QFontMetrics(self.blooms_button.font()).elidedText(
            words, Qt.TextElideMode.ElideRight, 220))
        self.blooms_button.setToolTip(", ".join(names) if names and not managed else "")
        if managed:
            note = tr("Its plugin turns this reward on and off itself.")
        elif reward.ours and not reward.id:
            note = tr("Apply first, then pick the blooms it shows in.")
        elif names:
            note = tr("On while one of these blooms is on air, hidden in the rest.")
        else:
            note = ""
        self.blooms_note.setText(note)
        self.blooms_note.setVisible(bool(note))

    def _fill_blooms_menu(self) -> None:
        """The garden's blooms with ticks; a click ticks or unticks and the menu stays open. Saved at once."""
        from sprigcast import reward_blooms

        menu = self.blooms_menu
        menu.clear()
        reward = self.picked
        if reward is None or not reward.id:
            return
        picked = set(reward_blooms.blooms_of(reward.platform, reward.id))
        names = self._bloom_names()
        gone = sorted(picked - set(names), key=str.lower)  # picked in another garden, or renamed since
        every = menu.addAction(tt("Every Bloom"))
        every.setCheckable(True)
        every.setChecked(not picked)
        every.setToolTip(tr("Always on, whatever bloom is on air"))
        menu.addSeparator()
        actions = {}
        for name in names + gone:
            action = menu.addAction(name if name in names else tr("{name} (not in this garden)", name=name))
            action.setCheckable(True)
            action.setChecked(name in picked)
            actions[name] = action

        def save() -> None:
            chosen = [n for n, a in actions.items() if a.isChecked()]
            every.setChecked(not chosen)
            reward_blooms.set_blooms(reward.platform, reward.id, chosen)
            self._show_blooms(reward)
            self._say(tr("“{name}” now shows in {where}.", name=reward.title,
                         where=", ".join(chosen) if chosen else tr("every bloom")))

        def all_blooms() -> None:
            for action in actions.values():
                action.setChecked(False)
            save()

        every.triggered.connect(all_blooms)
        for action in actions.values():
            action.triggered.connect(save)

    # Editing ----------------------------------------------------------------------------------------------

    def draft(self) -> rewards.Reward | None:
        """The picked reward as the form has it now."""
        if self.picked is None:
            return None
        if not self.picked.ours:
            return self.picked
        limits = {key: (number.value() if switch.isChecked() else 0)
                  for key, (switch, number) in self.limit_boxes.items()} if self.place == "twitch" else {}
        return replace(self.picked, title=self.name.text(), prompt=self.prompt.toPlainText()[:rewards.PROMPT_MAX],
                       cost=self.cost.value(), color=self.colour.value(), enabled=self.on.isChecked(),
                       paused=self.paused.isChecked(), ask_text=self.ask.isChecked(),
                       skip_queue=self.skip.isChecked(), **limits)

    def _prompt_changed(self) -> None:
        text = self.prompt.toPlainText()
        if len(text) > rewards.PROMPT_MAX:  # a box has no maxLength: drop what's typed past it
            # what was just typed or pasted past the limit is dropped where it went in, the rest of the text
            # stays whole and the caret stays there (never jumps to the end)
            at = self.prompt.textCursor().position()
            over = len(text) - rewards.PROMPT_MAX
            if at >= over:
                text, at = text[:at - over] + text[at:], at - over
            else:
                text = text[:rewards.PROMPT_MAX]
            self.prompt.setPlainText(text)
            cursor = self.prompt.textCursor()
            cursor.setPosition(at)
            self.prompt.setTextCursor(cursor)
            return
        self._fit_prompt()
        self._changed()

    def _fit_prompt(self) -> None:
        """A short screen: Description is one line tall, two once the words wrap past it."""
        if not getattr(self, "short", False):
            return
        lines = self.prompt.document().documentLayout().documentSize().height()  # (plain text: lines)
        height = PROMPT_ONE if lines <= 1 else 54
        if self.prompt.height() != height:
            self.prompt.setFixedHeight(height)

    def _changed(self, *_args) -> None:
        if self._filling:
            return
        draft = self.draft()
        self.viewer.show_reward(draft)
        if draft is None:
            return
        self.name_count.setText(f"{len(draft.title)} / {rewards.TITLE_MAX[draft.platform]}")
        self.prompt_count.setText(f"{len(draft.prompt)} / {rewards.PROMPT_MAX}")
        problem = rewards.check(draft, self.lists.get(self.place, [])) if draft.ours else ""
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.save_button.setEnabled(not problem and not self.busy and draft.ours)

    def _save(self) -> None:
        draft = self.draft()
        if draft is None or not draft.ours:
            return
        others = self.lists.get(self.place, [])
        self._busy(True)
        self._say(tr("Saving…"))

        def back(saved, error) -> None:
            self._busy(False)
            if error is not None:
                self._say(_words(error), warn=True)
                self.load(draft.platform, quiet=True)  # (user 2026-12-06) maybe the list changed on Twitch
                return
            listed = [r for r in self.lists.get(saved.platform, []) if r.id != saved.id] + [saved]
            self.lists[saved.platform] = sorted(listed, key=lambda r: (not r.ours, r.cost, r.title.lower()))
            self._say(tr("Saved “{name}” on {place}.", name=saved.title, place=PLACE_NAMES[saved.platform]))
            if saved.platform == self.place:
                self._fill(self.lists[saved.platform], keep=saved.id)
            self.load(saved.platform, quiet=True)  # what Twitch has now (another app's changes too)

        self.run(lambda: rewards.save(draft, others), back)

    def _delete(self) -> None:
        reward = self.picked
        if reward is None or not reward.ours or not reward.id:
            return
        from sprigcast.app.message import confirm

        if not confirm(self, tr("Delete Reward"), tr("Delete “{name}” from {place}? Viewers can't redeem it any more.",
                                                      name=reward.title, place=PLACE_NAMES[reward.platform]),
                       tr("Delete"), tr("Keep")):
            return
        self._busy(True)

        def back(_result, error) -> None:
            self._busy(False)
            if error is not None:
                self._say(_words(error), warn=True)
                return
            self.lists[reward.platform] = [r for r in self.lists.get(reward.platform, []) if r.id != reward.id]
            from sprigcast import reward_blooms

            reward_blooms.forget(reward.platform, reward.id)
            self._say(tr("Deleted “{name}”.", name=reward.title))
            self.picked = None
            if reward.platform == self.place:
                self._fill(self.lists[reward.platform])
            self.load(reward.platform, quiet=True)

        self.run(lambda: rewards.delete(reward), back)

    def _kick_turned(self, on: bool) -> None:
        if not on:
            return
        QSettings().setValue(rewards.KICK_REWARDS, True)
        self._say(tr("Kick rewards are on. Sign in to Kick again once (Settings › Going Live › Destinations) so Kick lets SprigCast "
                     "manage them, then press Refresh."))
        self.show_place("kick")

    def _sign_in(self) -> None:
        from sprigcast.app.modal import _main_window

        main = _main_window()
        log.info("rewards: Sign In pressed, so Settings opens on Destinations")
        if main is not None:
            QTimer.singleShot(0, main, lambda: main._open_settings("Going Live/Destinations"))

    # Little things ----------------------------------------------------------------------------------------

    def _busy(self, busy: bool) -> None:
        self.busy = busy
        self.refresh_button.setEnabled(not busy)
        self.folder_button.setEnabled(not busy)
        self.add.setEnabled(not busy)
        self.delete_button.setEnabled(not busy)
        self._changed()

    def _say(self, words: str, warn: bool = False) -> None:
        self.note.setText(words)
        self.note.setStyleSheet(NOTE_CSS + f"color: {theme.WARN if warn else theme.TEXT};")
        self.note.setVisible(bool(words))


def open_rewards(window) -> RewardsWindow:
    from sprigcast.app.modal import modal

    card = RewardsWindow(window)
    modal(card)
    return card
