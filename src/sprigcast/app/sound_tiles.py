"""Live's Sound card, the everyday view: a tile per sound, its type's color round it while it makes noise, its level
under its name. A click mutes it, a right-click opens its menu (user's 0.7 Live layout: Live shows, Edit changes)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from sprigcast.app import icons, theme
from sprigcast.app.fit import draw_name
from sprigcast.app.live_stage import ThinMeter
from sprigcast.core.lang import tr, tt

if TYPE_CHECKING:
    from sprigcast.app.sound_card import Sound

ROWS = 3
MOST_ACROSS = 4
TILE_W, TILE_H = 118, 46  # the least a tile needs; they share whatever room the card has
GAP = 8
PAD = 11


class SoundTile(QPushButton):
    """One sound: its type's dot, its name, a speaker (green on, red muted) and its level."""

    def __init__(self, tiles: "SoundTiles"):
        super().__init__(tiles)
        self.sid, self.name, self.colour = "", "", theme.MUTED
        self.lit = self.muted = False
        self.meter = ThinMeter(self)
        self.meter.banded = True
        self.meter.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        # (the app's button style has a least size and padding of its own: the tile draws itself)
        self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0; min-height: 0; min-width: 0; }")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: tiles.on_menu(self.sid, self.mapToGlobal(pos)))
        self.clicked.connect(lambda: tiles.on_mute(self.sid, not self.muted))

    def show_sound(self, sound: "Sound", colour: str, recolour: Callable[[], str]) -> None:
        self.recolour = recolour  # (a new theme on Apply, restyle.py)
        if sound.id != self.sid:
            self.meter.level = 0.0  # the last sound's level isn't this one's
            self.meter.update()
            self.lit = False
        look = (sound.id, sound.name, colour, sound.muted, sound.desktop)
        if look == getattr(self, "_look", None):
            return
        self._look = look
        self.sid, self.name, self.colour, self.muted = sound.id, sound.name, colour, sound.muted
        if self.meter.muted != sound.muted:
            self.meter.muted = sound.muted
            self.meter.update()
        self.setAccessibleName(tr("{name}, muted", name=sound.name) if sound.muted else sound.name)
        tip = tr("Unmute {name}", name=sound.name) if sound.muted else tr("Mute {name}", name=sound.name)
        if sound.desktop:  # not in SprigCast's mix: its bar can't move
            tip += "\n" + tr("It plays on your desktop, so its level doesn't show here")
        self.setToolTip(tip)
        self.update()

    def set_lit(self, lit: bool) -> None:
        if lit != self.lit:
            self.lit = lit
            self.update()

    def _line(self) -> int:
        """The name's height: a tall tile has room for a long name on two lines."""
        return 34 if self.height() >= 62 else 20

    def _top(self) -> int:
        """Where the name's line starts: the name and the bar sit together in the middle of the tile."""
        return max(5, (self.height() - self._line() - 16) // 2)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.meter.setGeometry(PAD, self._top() + self._line() + 6, max(10, self.width() - 2 * PAD), 10)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        if self.meter.geometry().contains(event.rect()):  # only the bar moved: just what's behind it
            p.fillRect(event.rect(), QColor(theme.RAISED_HOVER if self.underMouse() else theme.RAISED))
            p.end()
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        lit = self.lit and not self.muted
        edge = theme.LIVE if self.muted else self.colour if lit else theme.CARD_EDGE
        wide = 2.0 if lit or self.hasFocus() else 1.0
        if self.hasFocus() and not lit and not self.muted:
            edge = theme.TEXT_BRIGHT
        p.setPen(QPen(QColor(edge), wide))
        p.setBrush(QColor(theme.RAISED_HOVER if self.underMouse() else theme.RAISED))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(wide / 2, wide / 2, -wide / 2, -wide / 2), 12, 12)
        top, line = self._top(), self._line()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.colour))
        p.drawEllipse(QRectF(PAD, top + line / 2 - 5, 10, 10))
        speaker = icons.pixmap("volume-off" if self.muted else "volume-on",
                               theme.MUTE_OFF_INK if self.muted else theme.MUTE_ON_INK, 16, self.devicePixelRatioF())
        p.drawPixmap(self.width() - PAD - 16, top + line // 2 - 8, speaker)
        font = QFont(self.font())
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.Bold)
        p.setPen(QColor(theme.TEXT_BRIGHT if lit else theme.LABEL))
        draw_name(p, QRectF(PAD + 16, top, self.width() - 2 * PAD - 16 - 20, line).toRect(), self.name, font, 0.92)
        p.end()


class SoundTiles(QWidget):
    """Up to 12 tiles, in as many columns as the sounds need and the card has room for. Past that the quiet ones wait
    under "+N Quiet": a sound that starts up takes a quiet one's place, and no other tile moves."""

    def __init__(self, on_mute: Callable[[str, bool], None], on_menu: Callable[[str, object], None],
                 on_more: Callable[[], None]):
        super().__init__()
        self.on_mute, self.on_menu = on_mute, on_menu
        self.order: list["Sound"] = []
        self.shown: list[str] = []  # the sounds with a tile, in their places
        self.tiles: dict[str, SoundTile] = {}
        self._pool: list[SoundTile] = []
        self._colour: Callable[[str], str] = lambda _group: theme.MUTED
        self._lit: frozenset[str] = frozenset()
        self.keep: frozenset[str] = frozenset()
        self.more = QPushButton(self)
        self.more.setStyleSheet(f"QPushButton {{ background: {theme.CHROME}; border: 1px solid {theme.CARD_EDGE};"
                                f" border-radius: 12px; color: {theme.TEXT}; font-weight: 700; padding: 0;"
                                f" min-height: 0; min-width: 0; }} QPushButton:hover {{ color: {theme.TEXT_BRIGHT};"
                                f" border-color: {theme.BUTTON_EDGE_HOVER}; }}")
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.setToolTip(tr("Show every sound, ready to tune"))
        self.more.clicked.connect(lambda: on_more())
        self.more.hide()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def show_sounds(self, sounds: list["Sound"], keep: frozenset[str], colour: Callable[[str], str]) -> None:
        """sounds: in the order they're shown; keep: the ones that never wait under +N."""
        self.order, self.keep, self._colour = list(sounds), keep, colour
        self._place()

    def set_lit(self, lit: frozenset[str]) -> None:
        if lit == self._lit:
            return
        self._lit = lit
        if len(self.order) > len(self.shown) and any(s.id in lit and s.id not in self.tiles for s in self.order):
            self._place()
        for sid, tile in self.tiles.items():
            tile.set_lit(sid in lit)

    def across(self) -> int:
        fits = max(1, min(MOST_ACROSS, (self.width() + GAP) // (TILE_W + GAP)))
        return min(fits, max(1, -(-len(self.order) // ROWS)))

    def _place(self) -> None:
        across = self.across()
        slots = across * ROWS
        ids = [s.id for s in self.order]
        if len(ids) <= slots:
            shown = ids
        else:
            slots -= 1  # "+N Quiet" takes the last place
            wanted = sorted(ids, key=lambda i: (i not in self._lit, i not in self.keep, ids.index(i)))[:slots]
            stay = [i for i in self.shown if i in ids][:slots]
            coming = [i for i in wanted if i not in stay]
            # a quiet tile gives its place to one that started up; the rest stay where they are
            leaving = [i for i in reversed(stay) if i not in wanted]
            for new in coming:
                if len(stay) < slots:
                    stay.append(new)
                elif leaving:
                    stay[stay.index(leaving.pop(0))] = new
            shown = stay
            if set(shown) == set(ids[:slots]):
                shown = ids[:slots]
        by_id = {s.id: s for s in self.order}
        if shown != self.shown or set(shown) != set(self.tiles):
            self.shown = list(shown)
            while len(self._pool) < len(shown):
                self._pool.append(SoundTile(self))
            self.tiles = dict(zip(shown, self._pool))
            for tile in self._pool[len(shown):]:
                tile.hide()
        for sid, tile in self.tiles.items():
            group = by_id[sid].group
            tile.show_sound(by_id[sid], self._colour(group), lambda g=group: self._colour(g))
            tile.set_lit(sid in self._lit)
        waiting = len(ids) - len(shown)
        if waiting:
            self.more.setText(tt("+{count} quiet", count=waiting))
        self.more.setVisible(bool(waiting))
        self._lay_out(across)

    def _lay_out(self, across: int) -> None:
        boxes: list[QWidget] = [self.tiles[sid] for sid in self.shown]
        if not self.more.isHidden():
            boxes.append(self.more)
        rows = max(1, -(-len(boxes) // across))
        w, h = self.width(), self.height()
        last = len(boxes) - (rows - 1) * across  # the last row's tiles share its whole width
        for i, box in enumerate(boxes):
            row, col = divmod(i, across)
            many = last if row == rows - 1 else across
            left, right = (round(k * (w + GAP) / many) for k in (col, col + 1))
            top, foot = (round(k * (h + GAP) / rows) for k in (row, row + 1))
            box.setGeometry(left, top, right - left - GAP, foot - top - GAP)
            if box.isHidden():
                box.show()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def sizeHint(self) -> QSize:  # noqa: N802
        rows = min(ROWS, max(1, len(self.order)))
        return QSize(2 * TILE_W + GAP, rows * TILE_H + (rows - 1) * GAP)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(TILE_W, self.sizeHint().height())
