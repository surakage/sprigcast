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

from PySide6.QtCore import QObject, QRectF, QSettings, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast import rewards
from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.card import FIELD_STYLE, CardDialog, section, section_title
from sprigcast.app.leaf_pops import NUMBER_STYLE, ColorPill, _number, field_label
from sprigcast.app.live_stage import Switch
from sprigcast.app.media_dialog import Choice
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PLACE_NAMES = {"twitch": "Twitch", "kick": "Kick"}
DEFAULT_COLOR = {"twitch": "#9147FF", "kick": "#53FC18"}
LIST_W, FORM_W, CARD_W = 290, 480, 236
COST_MOST = 1_000_000  # points
LIMITS = (("max_per_stream", "Stream", "times", 9_999), ("max_per_viewer", "Viewer", "each", 9_999),
          ("cooldown_s", "Cooldown", "sec", 604_800))  # "Limits" heads them: per stream, per viewer, a wait  # Twitch only; a week of seconds at most
TEXT_BOX = (f"QPlainTextEdit {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; font-weight: 700;"
            f" border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px; padding: 6px 8px; }}"
            f"QPlainTextEdit:focus {{ border-color: {theme.ACCENT}; }}")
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
            self.done.emit(back, result, error)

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
        self.setStyleSheet(f"#viewerCard {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                           " border-radius: 18px; }")
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(10)
        self.tile = RewardTile(120)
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


class RewardRow(QAbstractButton):
    """One reward in the list: its tile, name and cost; another app's greyed with who made it."""

    H = 58

    def __init__(self, reward: rewards.Reward):
        super().__init__()
        self.reward = reward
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
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.isChecked() or self.underMouse():
            p.setPen(QColor(theme.SELECT_EDGE) if self.isChecked() and theme.mode_in_use == "light"
                     else Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.pick_gray() if self.isChecked() else theme.RAISED))
            p.drawRoundedRect(r, 12, 12)
        faded = not self.reward.ours
        side = 38
        tile = QRectF(r.x() + 10, r.center().y() - side / 2, side, side)
        colour = _colour(self.reward)
        if faded or not self.reward.enabled:
            colour.setAlphaF(0.45)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(colour)
        p.drawRoundedRect(tile, 9, 9)
        ratio = max(1.0, self.devicePixelRatioF())
        art = _art(self.reward, 22, ratio)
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
        p.drawText(QRectF(x, r.y() + 9, width, metrics.height()), Qt.AlignmentFlag.AlignLeft,
                   metrics.elidedText(title, Qt.TextElideMode.ElideRight, width))
        small = QFont(self.font())
        small.setPixelSize(12)
        small.setWeight(QFont.Weight.DemiBold)
        p.setFont(small)
        p.setPen(QColor(theme.LABEL))
        bits = [f"◆ {self.reward.cost:,}"]
        if not self.reward.ours:
            bits.append(tr("Made by another app"))
        elif not self.reward.enabled:
            bits.append(tr("Off"))
        elif self.reward.paused:
            bits.append(tr("Paused"))
        p.drawText(QRectF(x, r.y() + 11 + metrics.height(), width, 18), Qt.AlignmentFlag.AlignLeft,
                   "  ·  ".join(bits))
        p.setOpacity(1.0)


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
    button.setIcon(icons.tile_icon(icon, shade, 28))
    button.setIconSize(QSize(28, 28))
    button.setFixedSize(32, 32)
    button.setStyleSheet(theme.bare_icon_style(28))
    button.setToolTip(tip)
    button.setAccessibleName(name)
    button.setAutoDefault(False)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def _switch_tile(text: str, tip: str) -> tuple[QFrame, Switch]:
    """An on/off as a small tile: its name and its switch on one line (more lines can go under it)."""
    tile = QFrame()
    tile.setObjectName("switchTile")
    tile.setStyleSheet(f"#switchTile {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                       " border-radius: 12px; }")
    box = QVBoxLayout(tile)
    box.setContentsMargins(12, 9, 10, 9)
    box.setSpacing(8)
    line = QHBoxLayout()
    line.setSpacing(8)
    name = QLabel(tt(text))
    name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;")
    name.setToolTip(tr(tip))
    switch = Switch()
    switch.setToolTip(tr(tip))
    switch.setAccessibleName(tt(text))
    switch.setCursor(Qt.CursorShape.PointingHandCursor)
    line.addWidget(name, 1)
    line.addWidget(switch)
    box.addLayout(line)
    return tile, switch


def _counted(text: str) -> tuple[QHBoxLayout, QLabel]:
    """A field's name with its letters count at the right ("12 / 45")."""
    row = QHBoxLayout()
    row.addWidget(field_label(text))
    row.addStretch(1)
    count = QLabel()
    count.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; font-weight: 700; background: transparent;")
    row.addWidget(count)
    return row, count


class RewardsWindow(CardDialog):
    """Tools → Rewards."""

    def __init__(self, parent: QWidget | None = None, run: Callable | None = None):
        super().__init__("Rewards", parent, width=LIST_W + FORM_W + CARD_W + 2 * 16 + 48 + 40)
        self.add_close("pack:star", theme.ACCENT)
        self.run = run or _Runner(self)
        self.place = "twitch"
        self.lists: dict[str, list[rewards.Reward]] = {}
        self.picked: rewards.Reward | None = None
        self.busy = False
        self._filling = False

        top = QHBoxLayout()
        top.setSpacing(10)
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
        top.addWidget(self.places)
        top.addStretch(1)
        self.body.addLayout(top)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT};")
        self.note.hide()
        self.body.addWidget(self.note)

        self.kick_off = self._kick_card()
        self.body.addWidget(self.kick_off)

        self.main = QWidget()
        self.main.setStyleSheet("background: transparent;")
        row = QHBoxLayout(self.main)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        row.addWidget(self._list_card(), 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self._form_card(), 0, Qt.AlignmentFlag.AlignTop)
        card_frame, card_box = section(tt("What Viewers See"), 10)
        card_frame.setFixedWidth(CARD_W)
        self.viewer = ViewerCard()
        card_box.addWidget(self.viewer)
        row.addWidget(card_frame, 0, Qt.AlignmentFlag.AlignTop)
        self.body.addWidget(self.main)
        # (user 2026-12-06) Cancel and Save along the bottom, as every V1 pop-up: Cancel closes (so no red ×),
        # Save saves the reward shown and keeps the window open for the next
        self.save_button = self.add_buttons("Save")
        self.save_button.clicked.disconnect()
        self.save_button.clicked.connect(self._save)
        self.save_button.setDefault(True)  # Enter in a box saves (it never closes the window: Save is _save here)
        self.show_place("twitch")

    # Building ---------------------------------------------------------------------------------------------

    def _kick_card(self) -> QFrame:
        frame, box = section(tt("Kick Rewards"), 10)
        words = QLabel(tr("Turn this on to see and make your Kick rewards here. Then sign in to Kick again once "
                          "(Settings → Stream), so Kick lets SprigCast manage them."))
        words.setWordWrap(True)
        words.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(words)
        self.kick_switch = _switch_row(box, "Turn On Kick Rewards")
        self.kick_switch.toggled.connect(self._kick_turned)
        return frame

    def _list_card(self) -> QFrame:
        frame, box = section("", 8)
        frame.setFixedWidth(LIST_W)
        # (user 2026-12-06 "refresh just need to be an icon only and move them in the rewards area") the list's
        # own tools beside its title: Refresh and Add as tiles
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(section_title(tt("Your Rewards")))
        head.addStretch(1)
        self.refresh_button = _tile_button("refresh", "slate", tr("Read your rewards again"), tt("Refresh"))
        self.refresh_button.clicked.connect(lambda: self.load(self.place))
        head.addWidget(self.refresh_button)
        self.add = _tile_button("add", theme.TOOL_TILES["add"], tr("Make a new reward"), tt("Add"))
        self.add.clicked.connect(self.new_reward)
        head.addWidget(self.add)
        box.addLayout(head)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet(theme.CLEAR_SCROLL)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedHeight(RewardRow.H * 8 + 7 * 4)
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        self.rows_box = QVBoxLayout(holder)
        self.rows_box.setContentsMargins(0, 0, 0, 0)
        self.rows_box.setSpacing(4)
        self.rows_box.addStretch(1)
        scroll.setWidget(holder)
        box.addWidget(scroll)
        self.empty = QLabel()
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        box.addWidget(self.empty)
        return frame

    def _form_card(self) -> QFrame:
        frame, box = section("", 10)
        frame.setFixedWidth(FORM_W)
        self.form_frame = frame
        self.form_title = QLabel()
        self.form_title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 18px; font-weight: 900;"
                                      " background: transparent;")
        box.addWidget(self.form_title)
        self.owner = QLabel(tr("Made by another app, so only that app can change it. SprigCast shows it here so "
                               "you can see all your rewards in one place."))
        self.owner.setWordWrap(True)
        self.owner.setStyleSheet(f"color: {theme.WARN}; font-weight: 700; background: transparent;")
        box.addWidget(self.owner)
        self.fields = QWidget()
        self.fields.setStyleSheet("background: transparent;")
        fields = QVBoxLayout(self.fields)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setSpacing(10)
        name_row, self.name_count = _counted("Name")
        fields.addLayout(name_row)
        self.name = QLineEdit()
        self.name.setStyleSheet(FIELD_STYLE)
        self.name.setMinimumHeight(36)
        self.name.setPlaceholderText(tr("Hydrate!"))
        self.name.textChanged.connect(self._changed)
        fields.addWidget(self.name)
        prompt_row, self.prompt_count = _counted("Description")
        fields.addLayout(prompt_row)
        self.prompt = QPlainTextEdit()
        self.prompt.setStyleSheet(TEXT_BOX)
        self.prompt.setFixedHeight(76)
        self.prompt.setPlaceholderText(tr("What viewers get, in a sentence"))
        self.prompt.textChanged.connect(self._prompt_changed)
        fields.addWidget(self.prompt)
        # (user 2026-12-06 "shrink the boxes to match the max amount and organize it a bit more so it does not
        # look like a list") Cost and Color side by side, the on/offs as a 2 x 2 of tiles, the limits as 3 tiles
        pair = QHBoxLayout()
        pair.setSpacing(16)
        cost_col = QVBoxLayout()
        cost_col.setSpacing(6)
        cost_col.addWidget(field_label("Cost"))
        cost_row = QHBoxLayout()
        cost_row.setSpacing(8)
        self.cost = _number(100, 1, COST_MOST)
        self.cost.valueChanged.connect(self._changed)
        cost_row.addWidget(self.cost)
        unit = QLabel(tr("points"))
        unit.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        cost_row.addWidget(unit)
        cost_col.addLayout(cost_row)
        pair.addLayout(cost_col)
        pair.addStretch(1)
        colour_col = QVBoxLayout()
        colour_col.setSpacing(6)
        colour_col.addWidget(field_label("Color"))
        self.colour = ColorPill(DEFAULT_COLOR["twitch"], on_change=self._changed, alpha=False)
        self.colour.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.colour.setFixedWidth(150)
        colour_col.addWidget(self.colour)
        pair.addLayout(colour_col)
        fields.addLayout(pair)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        tiles = (("On", "Off: viewers don't see it"), ("Paused", "Viewers see it but can't redeem it for now"),
                 ("Type a Message", "Viewers must write something to redeem it"),
                 ("Skip the Queue", "Redemptions are marked done right away"))
        made = []
        for n, (words, tip) in enumerate(tiles):
            tile, switch = _switch_tile(words, tip)
            grid.addWidget(tile, n // 2, n % 2)
            made.append(switch)
        self.on, self.paused, self.ask, self.skip = made
        for switch in made:
            switch.toggled.connect(self._changed)
        fields.addLayout(grid)
        self.limits = QWidget()
        self.limits.setStyleSheet("background: transparent;")
        limits = QVBoxLayout(self.limits)
        limits.setContentsMargins(0, 4, 0, 0)
        limits.setSpacing(6)
        limits.addWidget(field_label("Limits"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.limit_boxes = {}
        for key, words, unit_words, most in LIMITS:
            tile, switch = _switch_tile(words, "")
            number = _number(1, 1, most)  # as wide as its biggest value
            number.valueChanged.connect(self._changed)
            line = QHBoxLayout()
            line.setSpacing(6)
            line.addWidget(number)
            unit = QLabel(tr(unit_words))
            unit.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
            line.addWidget(unit)
            line.addStretch(1)
            tile.layout().addLayout(line)
            switch.toggled.connect(number.setEnabled)
            switch.toggled.connect(self._changed)
            row.addWidget(tile, 1)
            self.limit_boxes[key] = (switch, number)
        limits.addLayout(row)
        fields.addWidget(self.limits)
        box.addWidget(self.fields)
        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(NOTE_CSS + f"color: {theme.WARN};")
        box.addWidget(self.problem)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.delete_button = QPushButton(tt("Delete"))
        self.delete_button.setStyleSheet(theme.REMOVE_PILL)
        self.delete_button.setAutoDefault(False)
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.clicked.connect(self._delete)
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        box.addLayout(buttons)
        return frame

    # The list ---------------------------------------------------------------------------------------------

    def show_place(self, place: str) -> None:
        self.place = place
        self.places.set_value(place)
        kick_off = place == "kick" and not QSettings().value(rewards.KICK_REWARDS, False, type=bool)
        self.kick_off.setVisible(kick_off)
        self.main.setVisible(not kick_off)
        self.refresh_button.setVisible(not kick_off)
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

    def load(self, place: str) -> None:
        self._say(tr("Reading your {place} rewards…", place=PLACE_NAMES[place]))
        self._busy(True)

        def back(found, error) -> None:
            self._busy(False)
            if error is not None:
                self.lists.pop(place, None)
                if place == self.place:
                    self._fill([])
                    self._say(_words(error), warn=True)
                return
            self.lists[place] = list(found or [])
            if place == self.place:
                self._say("")
                self._fill(self.lists[place])

        self.run(lambda: rewards.list_rewards(place), back)

    def _fill(self, found: list[rewards.Reward], keep: str | None = None) -> None:
        while self.rows_box.count() > 1:
            item = self.rows_box.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()  # gone now, deleted later
                item.widget().deleteLater()
        self.rows: list[RewardRow] = []
        for reward in found:
            row = RewardRow(reward)
            row.clicked.connect(lambda _=False, r=reward: self.pick(r))
            self.rows_box.insertWidget(self.rows_box.count() - 1, row)
            self.rows.append(row)
            fetch_icon(icon_url(reward), self._repaint, self.run)  # Twitch's icon for it, read once
        self.empty.setText(tr("No rewards yet. Press + to make one.") if not found else "")
        self.empty.setVisible(not found)
        wanted = keep or (self.picked.id if self.picked and self.picked.platform == self.place else None)
        chosen = next((r for r in found if r.id == wanted), None) or (found[0] if found else None)
        self.pick(chosen)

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
        self.form_frame.setVisible(reward is not None)
        self._filling = True
        try:
            if reward is None:
                self.viewer.show_reward(None)
                return
            self.form_title.setText(tr("New Reward") if not reward.id else reward.title or tr("Reward"))
            self.owner.setVisible(not reward.ours)
            self.fields.setEnabled(reward.ours)
            self.name.setMaxLength(rewards.TITLE_MAX[reward.platform])
            self.name.setText(reward.title)
            self.prompt.setPlainText(reward.prompt)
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
        finally:
            self._filling = False
        self._changed()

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
        self._changed()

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
                return
            listed = [r for r in self.lists.get(saved.platform, []) if r.id != saved.id] + [saved]
            self.lists[saved.platform] = sorted(listed, key=lambda r: (not r.ours, r.cost, r.title.lower()))
            self._say(tr("Saved “{name}” on {place}.", name=saved.title, place=PLACE_NAMES[saved.platform]))
            if saved.platform == self.place:
                self._fill(self.lists[saved.platform], keep=saved.id)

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
            self._say(tr("Deleted “{name}”.", name=reward.title))
            self.picked = None
            if reward.platform == self.place:
                self._fill(self.lists[reward.platform])

        self.run(lambda: rewards.delete(reward), back)

    def _kick_turned(self, on: bool) -> None:
        if not on:
            return
        QSettings().setValue(rewards.KICK_REWARDS, True)
        self._say(tr("Kick rewards are on. Sign in to Kick again once (Settings → Stream) so Kick lets SprigCast "
                     "manage them, then press Refresh."))
        self.show_place("kick")

    # Little things ----------------------------------------------------------------------------------------

    def _busy(self, busy: bool) -> None:
        self.busy = busy
        self.refresh_button.setEnabled(not busy)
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
