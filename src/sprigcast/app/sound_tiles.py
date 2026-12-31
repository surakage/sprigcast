"""Live's Sound card, the everyday view: Build's Rows cells (user 12-27 "match the style on build"): its type's icon,
its name, its level and gear, the slim fader under them, in columns split by hairlines. A click mutes it, a right-click opens its menu (user's 0.7
Live layout: Live shows, Edit changes)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QFrame, QPushButton, QScrollArea, QSizePolicy, QWidget

from sprigcast.app import icons, theme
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
# (0.8 flat layout) lines, not boxes: a line ROW_H tall (ROW_H_SMALL on a small screen), ROW_GAP between, columns at
# least COLUMN_LEAST wide with a hairline between them, filled top to bottom then the next column.
# (user 12-27 "match the style on build") Build's Rows cells: ROW_H tall (ROW_H_SMALL on a small screen), abutting with
# a 1 px line between, columns at least COLUMN_LEAST wide and wide enough for the longest name whole
ROW_H, ROW_H_SMALL, ROW_GAP, COLUMN_LEAST, MOST_COLUMNS = 52, 52, 1, 230, 5  # (Petal: 52 px at least, every size)
PAIR_LEAST = 200  # (Petal 12-29) two columns rather than one from this wide each: twice the sounds in sight
ROW_H_MOST = 66  # (Petal 12-29) the rows share the card's height up to this, Build's row
CELL_TOP, CELL_FOOT = 3, 6  # a cell's words from its top; its level bar this far clear of its bottom line
PILL_H = 26  # "+N More", in the last cell
LINE_NAME_W = 150  # the names' column, so the bars line up (user 12-25 "the sound text are really small": wider)
CELL_LEFT, CELL_RIGHT = 10, 8  # a cell's inner edges (sound_strips.CELL_LEFT)
ICON, ICON_BOX = 14, 20  # the type's icon (the mute) and the gear, as Build's
NUMBER_W = 40  # the plain level number (level_box.BARE_W)
NAME_PX = 14  # (user 2026-12-25) a sound's name; one long name takes them all down one px at most, then "…"
METER_LEAST = 48  # a line's level bar is never shorter (Petal: themes in the flat look, Large text + Roomy)
CELL_MOST_W = 420  # a column never asks for more than this for one very long name (it goes a point smaller, then "…")


class SoundTile(QPushButton):
    """(user 12-27 "update the audio to match the style on build") one sound as Build's Rows cell: its type's icon
    (red and crossed while muted), its name, its level as a plain number and a small gear on top; the slim fader
    across under them, its live level clear under the knob. A click mutes it, the fader sets its volume, the gear
    opens its settings, a right-click opens its menu (user's 0.7 Live layout: Live shows, Edit changes)."""

    def __init__(self, tiles: "SoundTiles"):
        super().__init__(tiles)
        from sprigcast.app.sound_strips import SLIM_ICON, SLIM_ICON_BOX, Fader, _plain_icon_style

        self.sid, self.name, self.colour, self.kind = "", "", theme.MUTED, ""
        self.lit = self.muted = False
        self.db = 0.0
        self.strip, self.px = False, NAME_PX  # one look for every tile (SoundTiles._lay_out)
        self.meter = Fader(0.0)  # (named meter: the card sets its level as it did the old bar's)
        self.meter.setParent(self)
        self.meter.set_across(True)
        self.meter.set_slim(True)
        self.meter.changed.connect(self._dragged)
        self.gear = QPushButton(self)
        self.gear.setIcon(icons.icon("gear-line", theme.LABEL, SLIM_ICON + 2))
        self.gear.setIconSize(QSize(SLIM_ICON + 2, SLIM_ICON + 2))
        self.gear.setStyleSheet(_plain_icon_style(SLIM_ICON_BOX))
        self.gear.setFixedSize(SLIM_ICON_BOX, SLIM_ICON_BOX)
        self.gear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gear.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.gear.clicked.connect(lambda: tiles.on_open(self.sid))
        # (the app's button style has a least size and padding of its own: the tile draws itself)
        self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0; min-height: 0; min-width: 0; }")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: tiles.on_menu(self.sid, self.mapToGlobal(pos)))
        self.clicked.connect(lambda: tiles.on_mute(self.sid, not self.muted))
        self._tiles = tiles

    def show_sound(self, sound: "Sound", colour: str, recolour: Callable[[], str]) -> None:
        self.recolour = recolour  # (a new theme on Apply, restyle.py)
        if sound.id != self.sid:
            self.meter.level = 0.0  # the last sound's level isn't this one's
            self.lit = False
        db = float(getattr(sound, "volume_db", 0.0) or 0.0)
        kind = getattr(sound, "kind", "") or ""
        look = (sound.id, sound.name, colour, sound.muted, sound.desktop, db, kind)
        if look == getattr(self, "_look", None):
            return
        self._look = look
        self.sid, self.name, self.colour, self.muted, self.db, self.kind = sound.id, sound.name, colour, sound.muted, db, kind
        if self.meter.muted != sound.muted or self.meter.db != db:
            self.meter.muted, self.meter.db = sound.muted, db
            self.meter.update()
        self.setAccessibleName(tr("{name}, muted", name=sound.name) if sound.muted else sound.name)
        tip = tr("Unmute {name}", name=sound.name) if sound.muted else tr("Mute {name}", name=sound.name)
        if sound.desktop:  # not in SprigCast's mix: its bar can't move
            tip += "\n" + tr("It plays on your desktop, so its level doesn't show here")
        self.setToolTip(tip)
        self.gear.setToolTip(tr("{name}'s settings", name=sound.name))
        self.gear.setAccessibleName(tr("{name}'s settings", name=sound.name))
        self.update()

    def _dragged(self, db: float) -> None:
        self.db = db
        self._tiles.on_volume(self.sid, db)
        self.update(self._number_rect().toRect().adjusted(-2, -2, 2, 2))

    def set_lit(self, lit: bool) -> None:
        if lit != self.lit:
            self.lit = lit
            self.update()

    def set_look(self, strip: bool, px: int) -> None:
        if (strip, px) != (self.strip, self.px):
            self.strip, self.px = strip, px
            self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_meter()

    GEAR_HIT = 32  # (Petal, build 16) the gear looks 20 px; a click that just missed it muted the sound while live

    def gear_zone(self) -> QRect:
        """Where a click opens the gear: 32 wide from the cell's right edge, from the cell's top down to the fader
        (never over the fader, the level number or a strip beside the gear that would mute)."""
        top, line = self._top()
        number_right = int(self._number_rect().right()) + 1
        left = max(number_right, self.width() - self.GEAR_HIT)
        return QRect(left, 0, self.width() - left, max(1, top + line))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.gear.isVisible() \
                and self.gear_zone().contains(event.position().toPoint()):
            self._gear_down = True
            event.accept()
            return
        self._gear_down = False
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if getattr(self, "_gear_down", False):
            self._gear_down = False
            event.accept()
            if self.gear_zone().contains(event.position().toPoint()):
                if not self.gear.geometry().contains(event.position().toPoint()):
                    import logging  # (log rule, user 12-31) how often the wider area saves a missed gear

                    logging.getLogger(__name__).info("sound: a click beside %s's gear opened its settings", self.name)
                self.gear.click()
            return
        super().mouseReleaseEvent(event)

    def _top(self) -> tuple[int, int]:
        """The top line's y and height. (Petal 12-27) the fader's level bar always CELL_FOOT clear of the cell's
        bottom line; a taller cell puts the spare room half above, half below."""
        from sprigcast.app.sound_strips import ROW_FADER_H

        line = 18
        least = CELL_TOP + line + ROW_FADER_H + CELL_FOOT
        return CELL_TOP + max(0, self.height() - least) // 2, line

    def _name_w(self) -> int:
        """Room for the name between the icon and the number."""
        return max(40, self.width() - CELL_LEFT - ICON_BOX - 6 - 6 - NUMBER_W - 6 - ICON_BOX - CELL_RIGHT)

    def _number_rect(self) -> QRectF:
        top, line = self._top()
        return QRectF(self.width() - CELL_RIGHT - ICON_BOX - 6 - NUMBER_W, top, NUMBER_W, line)

    def _place_meter(self) -> None:
        from sprigcast.app.sound_strips import ROW_FADER_H

        top, line = self._top()
        self.meter.setGeometry(CELL_LEFT, top + line, max(60, self.width() - CELL_LEFT - CELL_RIGHT), ROW_FADER_H)
        self.gear.move(self.width() - CELL_RIGHT - ICON_BOX, top)

    def _behind(self) -> QColor:
        return QColor(theme.PANE_TITLE if self.underMouse() else theme.PANEL)

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        if self.meter.geometry().contains(event.rect()):  # only the fader moved: just what's behind it
            if self.underMouse():
                p.fillRect(event.rect(), self._behind())
            p.end()
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # (as Build's Rows cell) the shade of the panes' title bars under the pointer; a ring only for focus
        if self.underMouse():
            p.fillRect(self.rect(), self._behind())
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.ACCENT), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
        top, line = self._top()
        from sprigcast.app.sound_strips import _kind_icon

        ratio = self.devicePixelRatioF()
        mark = (icons.pixmap("volume-off", theme.MUTE_OFF_INK, ICON, ratio) if self.muted
                else icons.pixmap(_kind_icon(self.kind), theme.LABEL, ICON, ratio))
        p.drawPixmap(CELL_LEFT + (ICON_BOX - ICON) // 2, top + (line - ICON) // 2, mark)
        lit = self.lit and not self.muted
        font = QFont(self.font())
        font.setPixelSize(self.px)
        font.setWeight(QFont.Weight.Bold if lit else QFont.Weight.DemiBold)
        p.setPen(QColor(theme.MUTED if self.muted else theme.TEXT_BRIGHT if lit else theme.TEXT))
        # one line, never wrapped: a point smaller first, then "…" (the whole name is in the tooltip)
        room = self._name_w()
        p.setFont(font)
        p.drawText(QRectF(CELL_LEFT + ICON_BOX + 6, top, room, line), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(font).elidedText(self.name, Qt.TextElideMode.ElideRight, room))
        number = QFont(self.font())
        number.setPixelSize(12)
        number.setWeight(QFont.Weight.Bold)
        p.setFont(number)
        p.setPen(QColor(theme.MUTED if self.muted else theme.TEXT))
        p.drawText(self._number_rect(), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{self.db:.1f}")
        p.end()


class SoundTiles(QWidget):
    """Up to 12 tiles, in as many columns as the sounds need and the card has room for. Past that the quiet ones wait
    under "+N Quiet": a sound that starts up takes a quiet one's place, and no other tile moves."""

    def __init__(self, on_mute: Callable[[str, bool], None], on_menu: Callable[[str, object], None],
                 on_more: Callable[[], None], on_open: Callable[[str], None] | None = None,
                 on_volume: Callable[[str, float], None] | None = None):
        super().__init__()
        self.on_mute, self.on_menu = on_mute, on_menu
        self.on_open = on_open or (lambda _sid: None)  # a cell's gear: that sound's settings
        self.on_volume = on_volume or (lambda _sid, _db: None)  # a cell's fader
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
        if len(self.order) > len(self.shown):  # a hidden one started or stopped: it may take a place, or the pill's words change
            self._place()
        for sid, tile in self.tiles.items():
            tile.set_lit(sid in lit)

    def row_h(self) -> int:
        return ROW_H_SMALL if self.width() < 2 * COLUMN_LEAST + 17 else ROW_H

    def room_h(self) -> int:
        """The height the card gives the cells: its scroll box's (TilesBox), or its own."""
        return getattr(self, "_room", None) or self.height()

    def set_room(self, height: int) -> None:
        if height != getattr(self, "_room", None):
            self._room = height
            self._place()

    def rows(self) -> int:
        """As many cells as the pane's height holds, one at least."""
        return max(1, (self.room_h() + ROW_GAP) // (self.row_h() + ROW_GAP))

    def _scrolls(self, across: int) -> bool:
        """(Petal 12-27) one column that can't hold every sound: every cell shown, the list scrolling in its box,
        rather than three cells and a pill."""
        return getattr(self, "_room", None) is not None and across == 1 and len(self.order) > self.rows()

    def _cell_need(self) -> int:
        """A cell's width with the longest name whole on one line, its icon, level and gear."""
        font = QFont(self.font())
        font.setWeight(QFont.Weight.Bold)
        font.setPixelSize(NAME_PX)
        name = max((QFontMetrics(font).horizontalAdvance(s.name) for s in self.order), default=0) + 4
        return CELL_LEFT + ICON_BOX + 6 + name + 6 + NUMBER_W + 6 + ICON_BOX + CELL_RIGHT

    def across(self) -> int:
        """Columns of cells, each at least COLUMN_LEAST wide and the longest name's width (Petal: names never cut),
        never more than the sounds fill."""
        least = max(COLUMN_LEAST, min(self._cell_need(), CELL_MOST_W))
        fits = max(1, min(MOST_COLUMNS, (self.width() + ROW_GAP) // (least + ROW_GAP)))
        if len(self.order) > fits * self.rows():
            fits = max(1, min(MOST_COLUMNS, (self.width() + ROW_GAP) // (COLUMN_LEAST + ROW_GAP)))  # rather than hide
            if fits == 1 and self.width() >= 2 * PAIR_LEAST + ROW_GAP:
                fits = 2
        return max(1, min(fits, len(self.order)))  # (a few sounds spread across, never one long bar)

    def _line_h(self) -> int:
        """A cell as drawn: the rows that fit share the card's height, so none is left empty under them."""
        if self._scrolls(self.across()):
            return self.row_h()
        return max(self.row_h(), min(ROW_H_MOST, (self.room_h() + ROW_GAP) // self.rows() - ROW_GAP))

    def _place(self) -> None:
        across = self.across()
        slots = across * self.rows()
        ids = [s.id for s in self.order]
        scrolls = self._scrolls(across)
        least = len(ids) * (self.row_h() + ROW_GAP) - ROW_GAP if scrolls else 0
        if self.minimumHeight() != least:
            self.setMinimumHeight(least)  # (the box scrolls when the cells are taller than it)
        if scrolls or len(ids) <= slots:
            shown = ids
        else:
            slots -= 1  # "+N" takes the last place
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
        if waiting:  # (Petal 12-27, accurate info) "Quiet" only when none of the hidden ones is playing
            hidden_playing = any(i in self._lit for i in ids if i not in self.tiles)
            self.more.setText(tt("+{count} more", count=waiting) if hidden_playing else tt("+{count} quiet", count=waiting))
            self.more.setToolTip(tr("{count} more sounds, some playing. Show every sound, ready to tune", count=waiting)
                                 if hidden_playing else tr("Show every sound, ready to tune"))
        self.more.setVisible(bool(waiting))
        self._lay_out(across)

    def _lay_out(self, across: int) -> None:
        """(as Build's Rows) cells top to bottom, then the next column, abutting with a 1 px line between (paintEvent)."""
        boxes: list[QWidget] = [self.tiles[sid] for sid in self.shown]
        if not self.more.isHidden():
            boxes.append(self.more)
        rows = max(1, -(-len(boxes) // across))
        line = self._line_h()
        w = self.width()
        self._columns, self._rows_drawn = [], rows
        for i, box in enumerate(boxes):
            col, row = divmod(i, rows)
            left, right = (round(k * (w + ROW_GAP) / across) for k in (col, col + 1))
            top = row * (line + ROW_GAP)
            if box is self.more:  # a pill in its cell's middle, not a whole cell
                box.setGeometry(left + CELL_LEFT, top + (line - PILL_H) // 2, min(110, right - left - ROW_GAP - 2 * CELL_LEFT), PILL_H)
            else:
                box.setGeometry(left, top, right - left - ROW_GAP, line)
            if row == 0 and col:
                self._columns.append(left - ROW_GAP)
            if box.isHidden():
                box.show()
        # one long name takes every name down a point, so they all match (then "…", the tooltip has it)
        if self.shown:
            font = QFont(self.font())
            font.setWeight(QFont.Weight.Bold)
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
        """The 1 px lines between columns and between cells, as Build's Rows."""
        boxes = len(self.shown) + (0 if self.more.isHidden() else 1)
        if not boxes:
            return
        p = QPainter(self)
        rows = getattr(self, "_rows_drawn", 1)
        line = self._line_h()
        h = min(self.height(), rows * (line + ROW_GAP) - ROW_GAP)
        colour = QColor(theme.PANE_LINE)
        for x in getattr(self, "_columns", ()):
            p.fillRect(x, 0, ROW_GAP, h, colour)
        for row in range(1, rows):
            p.fillRect(0, row * (line + ROW_GAP) - ROW_GAP, self.width(), ROW_GAP, colour)
        p.end()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def sizeHint(self) -> QSize:  # noqa: N802
        rows = min(ROWS, max(1, len(self.order)))
        return QSize(2 * TILE_W + GAP, rows * ROW_H_SMALL + (rows - 1) * ROW_GAP)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(TILE_W, self.sizeHint().height())


class TilesBox(QScrollArea):
    """The cells' own box on the card: it tells them its height, and scrolls them when one column can't hold them."""

    def __init__(self, tiles: SoundTiles):
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.viewport().setAutoFillBackground(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setWidget(tiles)
        self.tiles = tiles

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.tiles.set_room(self.viewport().height())

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.tiles.sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.tiles.minimumSizeHint()
