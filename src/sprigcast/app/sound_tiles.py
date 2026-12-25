"""Live's Sound card, the everyday view: a flat line per sound (0.8 flat layout, user OK 12-23): its type's dot, its
name, its level and a speaker, in columns split by hairlines. A click mutes it, a right-click opens its menu (user's 0.7
Live layout: Live shows, Edit changes)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QPushButton, QSizePolicy, QWidget

from sprigcast.app import icons, theme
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
# (0.8 flat layout) lines, not boxes: a line ROW_H tall (ROW_H_SMALL on a small screen), ROW_GAP between, columns at
# least COLUMN_LEAST wide with a hairline between them, filled top to bottom then the next column.
ROW_H, ROW_H_SMALL, ROW_GAP, COLUMN_LEAST, MOST_COLUMNS = 32, 26, 4, 180, 3
LINE_NAME_W = 150  # the names' column, so the bars line up (user 12-25 "the sound text are really small": wider)
NAME_PX = 14  # (user 2026-12-25) a sound's name; one long name takes them all down one px at most, then "…"
METER_LEAST = 48  # a line's level bar is never shorter (Petal: themes in the flat look, Large text + Roomy)


class SoundTile(QPushButton):
    """One sound: its type's dot and its name on one line, its level and a speaker (green on, red muted) under it."""

    def __init__(self, tiles: "SoundTiles"):
        super().__init__(tiles)
        self.sid, self.name, self.colour = "", "", theme.MUTED
        self.lit = self.muted = False
        self.strip, self.px = False, NAME_PX  # one look for every tile (SoundTiles._lay_out)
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

    def _name_w(self) -> int:
        """The names' column: LINE_NAME_W, less on a narrow column, always leaving the bar 36 px."""
        # (Petal, themes in the flat look) the column is as wide as the widest name shown, up to LINE_NAME_W: short
        # names leave the bar more room; every line shares it, so the bars still line up
        # (Petal 12-25: "names never cut") the widest name shown whole, the bar giving way down to METER_LEAST
        want = getattr(self, "names_need", None) or LINE_NAME_W
        return max(56, min(want, self.width() - NAME_AT - 6 - 8 - METER_LEAST - SPEAKER - 14))

    def _place_meter(self) -> None:
        thick = 6  # (0.8) a slim bar on a line
        self.meter.setFixedHeight(thick)
        left = 6 + NAME_AT + self._name_w() + 8
        self.meter.setGeometry(left, (self.height() - thick) // 2, max(10, self.width() - left - SPEAKER - 14), thick)

    def _behind(self) -> QColor:
        return QColor(theme.RAISED if self.underMouse() else theme.PANEL)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        if self.meter.geometry().contains(event.rect()):  # only the bar moved: just what's behind it
            p.fillRect(event.rect(), self._behind())
            p.end()
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # (0.8 flat layout) a line on the pane: a soft fill only under the pointer; a ring only for focus
        if self.underMouse() or self.hasFocus():
            p.setPen(QPen(QColor(theme.TEXT_BRIGHT), 1.0) if self.hasFocus() else Qt.PenStyle.NoPen)
            p.setBrush(self._behind())
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        mid = self.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.colour))
        p.drawEllipse(QRectF(6, mid - 4, 8, 8))
        speaker = icons.pixmap("volume-off" if self.muted else "volume-on",
                               theme.MUTE_OFF_INK if self.muted else theme.MUTE_ON_INK, SPEAKER, self.devicePixelRatioF())
        p.drawPixmap(self.width() - 6 - SPEAKER, round(mid - SPEAKER / 2), speaker)
        lit = self.lit and not self.muted
        font = QFont(self.font())
        font.setPixelSize(self.px)
        font.setWeight(QFont.Weight.Bold if lit else QFont.Weight.DemiBold)
        p.setPen(QColor(theme.TEXT_BRIGHT if lit else theme.MUTED))
        # one line, never wrapped: a point or two smaller first, then "…" (the whole name is in the tooltip)
        room = self._name_w()  # (the size is shared: SoundTiles._lay_out takes every name down together)
        p.setFont(font)
        p.drawText(QRectF(6 + NAME_AT, 0, room, self.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(font).elidedText(self.name, Qt.TextElideMode.ElideRight, room))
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
        self.more.setStyleSheet(f"QPushButton {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE_STRONG};"
                                f" border-radius: 9px; color: {theme.TEXT}; font-weight: 700; padding: 0;"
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

    def row_h(self) -> int:
        return ROW_H_SMALL if self.width() < 2 * COLUMN_LEAST + 17 else ROW_H

    def rows(self) -> int:
        """(0.8) as many lines as the pane's height holds (at least ROWS)."""
        return max(ROWS, (self.height() + ROW_GAP) // (self.row_h() + ROW_GAP))

    def across(self) -> int:
        """(0.8) columns of lines, each at least COLUMN_LEAST wide, never more than the sounds fill."""
        fits = max(1, min(MOST_COLUMNS, (self.width() + 2 * GAP + 1) // (COLUMN_LEAST + 2 * GAP + 1)))
        return max(1, min(fits, len(self.order)))  # (a few sounds spread across, never one long bar)

    def _place(self) -> None:
        across = self.across()
        slots = across * self.rows()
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
        """(0.8 flat layout) lines top to bottom, then the next column; a hairline between columns (paintEvent)."""
        boxes: list[QWidget] = [self.tiles[sid] for sid in self.shown]
        if not self.more.isHidden():
            boxes.append(self.more)
        rows = max(1, -(-len(boxes) // across))
        line = self.row_h()
        font = QFont(self.font())
        font.setWeight(QFont.Weight.Bold)
        font.setPixelSize(NAME_PX)
        for sid in self.shown:
            self.tiles[sid].set_look(False, NAME_PX)
        need = max((QFontMetrics(font).horizontalAdvance(self.tiles[sid].name) for sid in self.shown), default=0) + 2
        for sid in self.shown:
            self.tiles[sid].names_need = need
        w = self.width()
        self._columns = []
        # (Petal, Large text + Roomy) a bar never under METER_LEAST: the room comes from the gap between columns,
        # never from the names
        gap = GAP
        if across > 1:
            column = (w + 2 * GAP + 1) / across - 2 * GAP - 1
            bar = column - (6 + NAME_AT + need + 8) - SPEAKER - 14
            if bar < METER_LEAST:
                gap = max(2, GAP - -(-(METER_LEAST - bar) * across // (2 * (across - 1))))
        for i, box in enumerate(boxes):
            col, row = divmod(i, rows)
            left, right = (round(k * (w + 2 * gap + 1) / across) for k in (col, col + 1))
            box.setGeometry(left, row * (line + ROW_GAP), right - left - 2 * gap - 1, line)
            if row == 0 and col:
                self._columns.append(left - gap - 1)
            if box.isHidden():
                box.show()
        # one long name takes every name down a point or two, so they all match (then "…", the tooltip has it)
        if self.shown:
            room = self.tiles[self.shown[0]]._name_w()
            px = NAME_PX
            while px > NAME_PX - 1:
                font.setPixelSize(px)
                if all(QFontMetrics(font).horizontalAdvance(self.tiles[sid].name) <= room for sid in self.shown):
                    break
                px -= 1
            for sid in self.shown:
                self.tiles[sid].set_look(False, px)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        """The hairlines between the columns of lines."""
        if not getattr(self, "_columns", None):
            return
        p = QPainter(self)
        h = min(self.height(), max(1, -(-(len(self.shown) + (0 if self.more.isHidden() else 1)) // max(1, self.across())))
                * (self.row_h() + ROW_GAP))
        for x in self._columns:
            p.fillRect(x, 0, 1, h, QColor(theme.PANE_LINE))
        p.end()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def sizeHint(self) -> QSize:  # noqa: N802
        rows = min(ROWS, max(1, len(self.order)))
        return QSize(2 * TILE_W + GAP, rows * ROW_H + (rows - 1) * ROW_GAP)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(TILE_W, self.sizeHint().height())
