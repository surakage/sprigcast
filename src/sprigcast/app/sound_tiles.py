"""Live's Sound card, the everyday view: a tile per sound, its type's color round it while it makes noise, its level
under its name. A click mutes it, a right-click opens its menu (user's 0.7 Live layout: Live shows, Edit changes)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from sprigcast.app import icons, theme
from sprigcast.app.fit import draw_name
from sprigcast.app.live_stage import ThinMeter
from sprigcast.core.lang import tr, tt

if TYPE_CHECKING:
    from sprigcast.app.sound_card import Sound

ROWS = 3
MOST_ACROSS = 4  # more only on a wide screen, where every tile stays a strip
TILE_W, TILE_H = 118, 46  # the least a tile needs; they share whatever room the card has
TILE_H_MOST = 72  # a few sounds are strips in the middle of the card, never tall boxes with nothing in them
STRIP_W = 200  # from this wide a tile is a strip: a bigger name and a thicker bar
WIDE_W = 210  # past MOST_ACROSS a wide card adds a column for every WIDE_W, so tiles stay about 210-250 px (Petal 2240)
GAP = 8
PAD = 10
SPEAKER = 16
NAME_AT = 13  # the name starts this far after its dot


class SoundTile(QPushButton):
    """One sound: its type's dot and its name on one line, its level and a speaker (green on, red muted) under it."""

    def __init__(self, tiles: "SoundTiles"):
        super().__init__(tiles)
        self.sid, self.name, self.colour = "", "", theme.MUTED
        self.lit = self.muted = False
        self.strip, self.px = False, 13  # one look for every tile (SoundTiles._lay_out)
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

    def set_look(self, strip: bool, px: int) -> None:
        if (strip, px) != (self.strip, self.px):
            self.strip, self.px = strip, px
            self._place_meter()
            self.update()

    def _rows(self) -> tuple[int, int, int]:
        """Where the name's line starts, its height, and where the bar's line starts: the two sit in the middle."""
        line, gap = (24, 6) if self.strip else (20, 4)
        top = max(3, (self.height() - line - gap - SPEAKER) // 2)
        return top, line, top + line + gap

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_meter()

    def _place_meter(self) -> None:
        thick = 13 if self.strip else 10
        self.meter.setFixedHeight(thick)
        self.meter.setGeometry(PAD, self._rows()[2] + (SPEAKER - thick) // 2,
                               max(10, self.width() - 2 * PAD - SPEAKER - 7), thick)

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
        top, line, under = self._rows()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.colour))
        p.drawEllipse(QRectF(PAD, top + line / 2 - 4.5, 9, 9))
        speaker = icons.pixmap("volume-off" if self.muted else "volume-on",
                               theme.MUTE_OFF_INK if self.muted else theme.MUTE_ON_INK, SPEAKER, self.devicePixelRatioF())
        p.drawPixmap(self.width() - PAD - SPEAKER, under, speaker)
        font = QFont(self.font())
        font.setPixelSize(self.px)
        font.setWeight(QFont.Weight.Bold)
        p.setPen(QColor(theme.TEXT_BRIGHT if lit else theme.LABEL))
        draw_name(p, QRectF(PAD + NAME_AT, top, self.width() - 2 * PAD - NAME_AT, line).toRect(), self.name, font, 0.84)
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
        self.more.setStyleSheet(f"QPushButton {{ background: {theme.RAISED}; border: 1px solid {theme.CARD_EDGE};"
                                f" border-radius: 12px; color: {theme.TEXT}; font-weight: 700; padding: 0;"
                                f" min-height: 0; min-width: 0; }} QPushButton:hover {{ background: {theme.RAISED_HOVER}; color: {theme.TEXT_BRIGHT};"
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
        """Up to MOST_ACROSS columns; a wide card adds columns instead of stretching tiles past about 250 px, so
        more sounds show in fewer rows."""
        w = self.width()
        wide = (w + GAP) // (WIDE_W + GAP)
        if wide > MOST_ACROSS:
            return max(1, min(wide, len(self.order)))
        fits = max(1, min(MOST_ACROSS, (w + GAP) // (TILE_W + GAP)))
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
        w, h = self.width(), min(self.height(), rows * TILE_H_MOST + (rows - 1) * GAP)
        start = (self.height() - h) // 2  # a few sounds sit together in the middle
        narrowest = (w + GAP) // across - GAP
        strip = narrowest >= STRIP_W and (h + GAP) // rows - GAP >= 60
        px = 15 if strip else 13
        font = QFont(self.font())
        font.setWeight(QFont.Weight.Bold)
        while px > 12:  # one long name takes every name down a point or two, so they all match
            font.setPixelSize(px)
            metrics = QFontMetrics(font)
            if all(metrics.horizontalAdvance(self.tiles[sid].name) <= narrowest - 2 * PAD - NAME_AT for sid in self.shown):
                break
            px -= 1
        for sid in self.shown:
            self.tiles[sid].set_look(strip, px)
        for i, box in enumerate(boxes):
            row, col = divmod(i, across)
            # every tile is the same width; a short last row starts at the left (Petal 2240)
            left, right = (round(k * (w + GAP) / across) for k in (col, col + 1))
            top, foot = (round(k * (h + GAP) / rows) for k in (row, row + 1))
            box.setGeometry(left, start + top, right - left - GAP, foot - top - GAP)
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
