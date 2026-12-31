"""The menu button's menus as the Version 1 mockup draws them (mockups 22-25, v1.html "menuScreen").

- The top list: each menu with its colored tile (File, Edit, Gardens, Paths, Tools, Help) and a ›.
- Inside a menu: a line icon before each entry, bold words, small group headings (RECORDINGS, SETTINGS…),
  keyboard keys drawn as little key caps (Ctrl Shift D) and a › for a submenu.

V1Menu draws the headings, key caps and › itself, after Qt has drawn the rows: the app's style sheet draws
menu rows its own way, so a style can't add them. A menu is only painted while it is open, so this costs nothing
the rest of the time.
"""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QIcon, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import QApplication, QMenu, QProxyStyle, QStyle, QWidget

from sprigcast.app import icon_pack, icons, theme

GROUP = "menuGroup"  # an action with this property set is a group heading (disabled, drawn small)
DANGER = "menuDanger"  # an action with this property set is drawn in red (Remove, V1 mockup 40)
NOTE = "menuNote"  # a few small words at a row's right (a chat's channel name), before its ✓
TICKED = "menuTicked"  # V1's green ✓ at the right without making the action checkable (top menus keep no tick column)
DIM = "menuDim"  # on a disabled row: still answers a click, with the callable in its data() (a plugin needing a sign-in)
MAIN = "menuMain"  # on a row with a short list: a press on the row itself opens its own window, with the callable here
PLAIN = "menuPlain"  # on a menu: no job tiles on its rows (a list of names)
PILL = "menuPill"  # with NOTE: the words sit in a little rounded pill ("Soon") instead
PAD_LEFT, PAD_RIGHT = 12, 12
CAP_GAP, CAP_PAD, CAPS_LEFT = 3, 6, 18
MIN_WIDE = 160  # a short menu (one Clear row) stays snug (Dew, V1 build 9: 200 left Clear alone in a wide box)

MENU_STYLE = (
    # (Dew, V1 build 9 on Windows: the Simulate menu was see-through, the panels' menus flat near-black with thin
    # text) the menu's own panel, edge and words set here, never left to the app's sheet or Windows' own style
    # (0.8 flat, Petal pc-08 menus set 9/10, user OK 2026-12-23: "one panel one edge (radius 12), 1 px line
    # between groups") every menu is flat: rows and lines reach the panel's sides, a heading is a tinted bar
    f"QMenu {{ padding: 4px 0px 4px 0px; border-radius: 12px; background: {theme.PANEL};"
    f" border: 1px solid {theme.EDGE_STRONG}; color: {theme.TEXT}; }}"
    # rows: bold words; the right room is where the shortcut or the › go
    f"QMenu::item {{ padding: 7px 29px 7px {PAD_LEFT + 3}px; border: 1px solid transparent; border-radius: 0px;"
    " font-weight: 700; }"
    # the picked row: the shared highlight and, as in the mockup's Light, its edge
    f"QMenu::item:selected {{ background: {theme.SELECT_BG}; color: {theme.SELECT_TEXT}; border-color:"
    f" {theme.SELECT_EDGE if theme.mode_in_use == 'light' else 'transparent'}; }}"
    "QMenu::icon { padding-left: 12px; }"
    f"QMenu::item:disabled {{ color: {theme.MUTED}; }}"
    "QMenu::right-arrow { image: none; width: 0px; height: 0px; }"
    # a picked choice gets the mockup's ✓ at the right (drawn in paintEvent), not Qt's box at the left
    "QMenu::indicator { width: 0px; height: 0px; }"
    f"QMenu::separator {{ height: 1px; background: {theme.PANE_LINE}; margin: 4px 0px; }}"
)


FLAT_RADIUS = 12


def flat_style() -> str:
    """Kept for callers: every menu's sheet (MENU_STYLE) is the flat one now."""
    return ""


COMPACT_STYLE = (f"QMenu::item {{ padding-top: 3px; padding-bottom: 3px; }}"
                 " QMenu::separator { margin: 2px 0px; }")


class _BigIcons(QProxyStyle):
    """The top list's tiles at the mockup's size (a menu's icons are otherwise 16 px)."""

    def __init__(self, size: int):
        super().__init__()
        self._size = size

    def pixelMetric(self, metric, option=None, widget=None):  # noqa: N802
        if metric == QStyle.PixelMetric.PM_SmallIconSize:
            return self._size
        return super().pixelMetric(metric, option, widget)


_LINE_ICONS: dict[tuple, QIcon] = {}
_LINE_KEYS: set[int] = set()  # the line icons made here
ROW_ICON = 18  # (user 12-26 "yes i like it") a menu row's line icon: one ink, thin outline, no coloured tile


def line_icon(name: str, size: int = 17, ink: str | None = None) -> QIcon:
    """A pack line icon for a menu row: muted, and in the picked row's ink while it is picked. Drawn once per name,
    size, theme colours and screen scales, then kept: painted afresh (16 pictures each) on every open, the Sound
    strip menus froze the window 1.4 and 2.6 s on a 4 GB AMD E2 PC (user's report, build 13, 2026-12-13)."""
    ratios = icons._screen_ratios()
    normal = ink or theme.TEXT  # (user 12-26: plain line icons in the text's own ink, as the sheet they sent)
    key = (name, size, normal, theme.SELECT_TEXT, ratios)
    made = _LINE_ICONS.get(key)
    if made is not None:
        return made
    made = QIcon()
    # (user 12-26, Petal) plain outlines of one weight: no tinted or solid body
    drawn = (f"outline:{name}" if name in icon_pack.KIND
             else f"outline:{icon_pack.APP_NAMES[name]}" if name in icon_pack.APP_NAMES else name)
    for colour, modes in ((normal, (QIcon.Mode.Normal,)), (theme.MUTED, (QIcon.Mode.Disabled,)),
                          (theme.SELECT_TEXT, (QIcon.Mode.Active, QIcon.Mode.Selected))):
        for ratio in ratios:  # only the scales of the screens attached (and 100%), as icons.icon draws
            picture = icons.pixmap(drawn, colour, size, ratio)  # one picture for both modes of that ink
            for mode in modes:
                made.addPixmap(picture, mode)
    _LINE_ICONS[key] = made
    _LINE_KEYS.add(made.cacheKey())
    return made


def clear_all(menu: QMenu) -> None:
    """menu.clear(), and the submenus made for its last fill go too: clear() leaves them alive under the menu, so a
    menu filled each time it opens kept one more set per open (Mike's E2 PC, build 19: + Add took 1,035 ms)."""
    menu.clear()
    for old in menu.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly):
        old.deleteLater()


def plain_words(text: str) -> str:
    """A menu entry's words as they read: no underlined-letter mark, and && is one &."""
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&")


# (user 2026-12-23 "organize this to look a little more user friendly maybe categorized with icons", "all right
# clicks?") every menu entry wears a tile in its job's colour: an entry with no icon of its own gets one here from
# its first words. One colour per job, as the buttons (user 2026-12-04 COLOR PER JOB). Longest words first.
JOB_TILES: tuple[tuple[str, str, str], ...] = (
    ("open plugins folder", "folder", "amber"), ("show in live", "eye", "green"), ("show what hangs", "in", "teal"),
    ("just in this", "bloom", "green"), ("start recording", "record", "rose"), ("record my screen", "record", "rose"),
    ("go live", "live", "rose"), ("sign in", "globe", "teal"), ("keep on live", "pin", "green"),
    ("show transition", "fade", "magenta"), ("hide transition", "fade", "magenta"), ("comes in with", "fade", "magenta"),
    ("stand by", "hourglass", "yellow"), ("sprig record", "record", "rose"), ("safe zones", "target", "slate"),
    ("quick layout", "thirds", "orange"), ("start layout", "thirds", "orange"), ("pick blooms", "bloom", "green"),
    ("plugin store", "plug", "violet"), ("plugin samples", "plug", "violet"), ("brand kit", "palette", "cocoa"),
    ("my look", "palette", "cocoa"), ("this look", "palette", "cocoa"), ("load a look", "palette", "cocoa"),
    ("snooze", "hourglass", "rose"), ("pause", "pause", "amber"), ("resume", "play", "green"),
    ("open", "window", "green"), ("preview", "play", "green"), ("play", "play", "green"), ("interact", "gamepad", "green"),
    ("properties", "gear", "slate"), ("settings", "gear", "slate"), ("set a key", "keyboard", "slate"),
    ("filters", "funnel", "violet"), ("rename", "pencil", "teal"), ("edit", "pencil", "teal"),
    ("copy", "copy", "blue"), ("duplicate", "layers", "blue"), ("paste", "copy", "blue"), ("share", "share", "teal"),
    ("split", "layers", "blue"), ("transform", "shapes", "orange"), ("order", "bars", "orange"),
    ("align", "grip", "orange"), ("fit", "shapes", "orange"), ("snapping", "thirds", "orange"),
    ("crop", "shapes", "orange"), ("swap", "refresh", "orange"),
    # (Petal, build 16 row 26) a fitting icon on every Transform row: Move wore a water drop, Remove Crop a bin
    ("move to folder", "folder", "amber"), ("move", "grip", "orange"), ("remove crop", "shapes", "orange"),
    ("fill", "shapes", "orange"), ("stretch", "shapes", "orange"), ("center", "target", "orange"),
    ("start from", "copy", "blue"), ("reset", "refresh", "orange"), ("flip", "refresh", "orange"),
    ("left edge", "grip", "orange"), ("right edge", "grip", "orange"), ("top edge", "grip", "orange"),
    ("bottom edge", "grip", "orange"), ("middle", "grip", "orange"), ("bring", "layers", "orange"),
    ("send", "layers", "orange"),
    ("zoom", "search", "slate"), ("sort", "bars", "slate"), ("fold", "folder", "amber"),
    ("hide", "eye-off", "cocoa"), ("show", "eye", "cocoa"), ("lock", "lock", "amber"), ("unlock", "unlock", "amber"),
    ("group", "folder", "lime"), ("new folder", "folder", "amber"), ("folder", "folder", "amber"),
    ("projector", "monitor", "slate"), ("close projectors", "monitor", "slate"), ("screenshot", "shot", "blue"),
    ("save screenshot", "shot", "blue"), ("lights", "bulb", "yellow"), ("open lights", "bulb", "yellow"),
    ("sound", "speaker", "teal"), ("loop", "replay", "teal"), ("reload", "refresh", "slate"),
    ("refresh", "refresh", "slate"), ("link with", "in", "teal"), ("add", "add", "green"), ("new", "add", "green"),
    ("from a file", "folder", "amber"), ("load", "folder", "amber"), ("starter kit", "garden", "green"),
    ("types", "funnel", "slate"), ("channels", "chat", "blue"), ("chat link", "chat", "blue"),
    ("reply", "reply", "blue"), ("pin", "pinmsg", "blue"), ("timeout", "hourglass", "rose"), ("ban", "ban", "red"),
    ("block", "block", "red"), ("delete", "trash", "red"), ("remove", "trash", "red"), ("forget", "trash", "red"),
    ("clear", "trash", "red"), ("quit", "power", "red"), ("live states", "live", "rose"), ("canvas", "picture", "slate"),
    ("output", "picture", "slate"), ("mod log", "note", "slate"), ("used in", "in", "teal"), ("plays in", "bloom", "green"),
    ("playback", "clock", "teal"), ("keep", "pin", "green"),
    ("overlay", "star", "yellow"), ("just the", "bloom", "green"), ("every bloom", "bloom", "green"),
)
_BY_WORDS = sorted(JOB_TILES, key=lambda row: -len(row[0]))


def job_tile(words: str) -> tuple[str, str] | None:
    """The (icon, tile colour) for a menu entry's words, from their first words; None for a name (a bloom, a font)."""
    said = plain_words(words).lower().split("\t")[0].strip()
    for start, name, kind in _BY_WORDS:
        if said == start or said.startswith(start + " ") or said.startswith(start + "…"):
            return name, kind
    return None


def caps_of(action: QAction) -> list[str]:
    keys = action.shortcut()
    if keys.isEmpty():
        return []
    text = keys.toString(QKeySequence.SequenceFormat.NativeText)
    return [k for k in text.replace("++", "+Plus").split("+") if k]


# How long a menu took to come up, said when that's slow: on the owner's PC (build 8) a sprig's right-click menu held the
# window 400-580 ms, and the log could only say "in exec", which is all of Qt's work (Dew 2026-12-29).
SLOW_MENU_MS = 150.0
log = logging.getLogger(__name__)
_opening: list["_Opening"] = []  # the menu coming up right now, until it's on screen


class _Opening:
    """One menu coming up: when each step ended (perf_counter), and the window's own timer run in the middle of it."""

    def __init__(self, began: float, built: float):
        self.began, self.built = began, built
        self.ready = self.shown = self.painted = None
        self.poll_ms = 0.0

    def line(self, now: float, rows: int) -> str | None:
        total = 1000 * (now - self.began)
        if total < SLOW_MENU_MS:
            return None
        parts, last = [], self.began
        for words, at in (("filled", self.built), ("made ready", self.ready), ("shown", self.shown),
                          ("painted", self.painted), ("put on screen", now)):
            if at is not None:
                parts.append(f"{words} {1000 * (at - last):.0f}")
                last = at
        poll = f"; the preview timer took {self.poll_ms:.0f} of it" if self.poll_ms >= 1 else ""
        return f"a menu of {rows} rows took {total:.0f} ms to come up: {', '.join(parts)}{poll}"


def note_poll(began: float) -> None:
    """The window's preview timer ran since `began` (perf_counter), maybe while a menu was coming up."""
    if _opening:
        _opening[0].poll_ms += 1000 * (time.perf_counter() - began)


class V1Menu(QMenu):
    """A menu that draws group headings, key caps and the submenu ›, as the V1 mockup."""

    heading_left = PAD_LEFT
    flat = True  # (0.8 flat, Petal pc-08 menus) every menu: one edge, radius 12, headings as tinted bars

    def __init__(self, title: str = "", parent: QWidget | None = None):
        super().__init__(title, parent)
        self.setStyleSheet(MENU_STYLE)
        # its own rounded card on a clear window: without this, the corners outside the card were the window's
        # square black (Lichen, Ubuntu V1 build 10: Destinations' + menu)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.NoDropShadowWindowHint)
        self.aboutToShow.connect(self._coming_up)

    def addMenu(self, *args):  # noqa: N802 (Qt naming)
        """A submenu made by name is a V1Menu too, so its picked choices get the ✓ (Dew's sweep 15: Chat's
        ⋯ > Look showed which look and which extras were on with no mark at all)."""
        if len(args) == 1 and isinstance(args[0], str):
            sub = V1Menu(args[0], self)
            if self.flat:  # (Petal set 4, Projector) a flat menu's sub-menus are flat panels too
                sub.set_flat()
            super().addMenu(sub)
            return sub
        if len(args) == 2 and isinstance(args[0], QIcon) and isinstance(args[1], str):
            sub = V1Menu(args[1], self)
            if self.flat:
                sub.set_flat()
            sub.setIcon(args[0])
            super().addMenu(sub)
            return sub
        return super().addMenu(*args)

    def set_flat(self) -> None:
        """(0.8 flat, Petal pc-08: "one panel one edge (radius 12), 1 px line between groups, picked row raised +
        tick right") rows and lines reach the menu's edge; a heading is a tinted title bar in Title Case."""
        self.flat = True  # every V1Menu is flat now (MENU_STYLE); kept so older callers still work

    def heading(self, text: str, before: QAction | None = None) -> QAction:
        """A small group heading (RECORDINGS, SETTINGS…): not an entry, it can't be picked."""
        action = QAction(text, self)
        action.setEnabled(False)
        action.setProperty(GROUP, True)
        if before is not None:
            self.insertAction(before, action)
        else:
            self.addAction(action)
        return action

    def _cap_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.ExtraBold)
        return font

    def _keys_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        return font

    def _caps_width(self, caps: list[str]) -> int:
        if self.flat:
            return QFontMetrics(self._keys_font()).horizontalAdvance("+".join(caps)) + 4
        metrics = QFontMetrics(self._cap_font())
        return sum(metrics.horizontalAdvance(c) + 2 * CAP_PAD + 2 for c in caps) + CAP_GAP * (len(caps) - 1)

    filling_since = None  # perf_counter when its rows began to be made, set by whoever opens it with exec

    def _coming_up(self) -> None:
        now = time.perf_counter()
        began, self.filling_since = self.filling_since or now, None
        _opening[:] = [_Opening(began, now)]
        self._time_up = _opening[0]
        self._ready()
        self._time_up.ready = time.perf_counter()

    def _on_screen(self) -> None:
        """Back in the event loop after the first paint: the menu can be seen."""
        up, self._time_up = self._time_up, None
        if up is None:
            return
        if up in _opening:
            _opening.remove(up)
        line = up.line(time.perf_counter(), len(self.actions()))
        if line is not None:
            log.info("%s", line)

    _time_up: _Opening | None = None

    def _ready(self) -> None:
        """Before it opens: Qt's own shortcut words give way to the key caps, and the menu is wide enough for
        each row's words, its caps and its ›."""
        theme.own_font(self)
        first = getattr(self, "before_ready", None)
        if first is not None:  # (user 12-26: Tools rows without tiles) a menu's own tiles, drawn even if aboutToShow
            first()            # never reached them; before the job-tile fallback below, so no 16 px stand-ins
        bold = QFont(self.font())
        bold.setWeight(QFont.Weight.Bold)
        metrics = QFontMetrics(bold)
        icon = self.style().pixelMetric(QStyle.PixelMetric.PM_SmallIconSize, None, self)
        need = 0
        tiles = self.property(PLAIN) is not True  # a menu of names (fonts, blooms) wears none
        for action in self.actions():
            if action.isSeparator() or not action.isVisible():
                continue
            if tiles and action.icon().isNull() and not action.property(GROUP):
                found = ("trash", "red") if action.property(DANGER) else job_tile(action.text())
                if found is not None:  # (user 12-26) its job's line icon, drawn once and kept
                    action.setIcon(row_icon(found[0], danger=bool(action.property(DANGER))))
            caps = caps_of(action)
            if caps:
                action.setShortcutVisibleInContextMenu(False)
            note = action.property(NOTE)
            width = (PAD_LEFT + 4 + icon + 12 + metrics.horizontalAdvance(plain_words(action.text()))
                     + (CAPS_LEFT + self._caps_width(caps) if caps else 0) + 30 + 12
                     + (CAPS_LEFT + self._note_width(note) if note else 0))
            need = max(need, width)
        self.setMinimumWidth(max(need, MIN_WIDE, self.least_wide))  # (least_wide: a menu drawn at a set width)
        self._fit_tall()

    def _fit_tall(self) -> None:
        """A long menu (a leaf's, with its group headings) on a short screen: rows a little closer together, so it
        still fits whole above the taskbar instead of scrolling (1366x768, 1024x768)."""
        from PySide6.QtGui import QCursor, QGuiApplication

        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        room = screen.availableGeometry().height() - 8
        style = self.styleSheet()
        base = style[:-len(COMPACT_STYLE)] if style.endswith(COMPACT_STYLE) else style  # a menu's own style kept
        if style != base:
            self.setStyleSheet(base)  # measured at the usual spacing first
        if self.sizeHint().height() > room or self._in_columns():
            self.setStyleSheet(base + COMPACT_STYLE)

    def _in_columns(self) -> bool:
        """(Lichen b4) too tall for the screen, Qt lays a menu out in two columns, and its sizeHint is then short
        enough: Remove sat alone in a second column on Ubuntu at 1280x800. A row to the right of the first says so."""
        self.ensurePolished()
        shown = [a for a in self.actions() if a.isVisible()]
        if len(shown) < 2:
            return False
        left = self.actionGeometry(shown[0]).x()
        return any(self.actionGeometry(a).x() > left + 4 for a in shown[1:])

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        """A grayed-out DIM row still answers a click: the menus close, then its data() runs (it signs you in). So
        does a row with a list and a window of its own (MAIN): its list opens by itself as the mouse comes over it, so
        a press on Tools' Chat did nothing (user 2026-12-28, build 7)."""
        action = self.actionAt(event.position().toPoint())
        run = None
        if action is not None and event.button() == Qt.MouseButton.LeftButton:
            if action.isEnabled():
                run = action.property(MAIN) if action.menu() is not None else None
            elif action.property(DIM):
                run = action.data()
        if callable(run):
            for menu in QApplication.topLevelWidgets():  # every open menu: the ≡ list Tools opened from isn't its parent
                if isinstance(menu, QMenu) and menu.isVisible():
                    menu.hide()

            QTimer.singleShot(0, run)  # after the menus are gone: a window opened from a closing menu lost clicks
            event.accept()
            return
        super().mouseReleaseEvent(event)

    least_wide = 0

    def showEvent(self, event) -> None:  # noqa: N802
        """Wholly above the taskbar: a long submenu (Build's + → Plugins) ran down under it, its last row cut at
        the edge (Dew's sweep 20). Qt fitted it to the whole screen; this keeps it in the free part."""
        # measured again now: a menu that fills itself on aboutToShow (+ Add's Plugin row and its "Adds Its Own Sprig"
        # note) added its rows after _ready had measured, and the note was drawn over the row's words
        self._ready()
        if self.width() < self.minimumWidth():
            self.resize(self.minimumWidth(), self.height())
        super().showEvent(event)
        self._hang_under()
        screen = self.screen()
        if screen is None:
            return
        room, box = screen.availableGeometry(), self.geometry()
        if box.width() > room.width():  # (Lichen, 0.7-3: 4 px past an 800 px screen) never wider than the screen
            self.setMinimumWidth(room.width())
            self.setMaximumWidth(room.width())
            self.resize(room.width(), box.height())
            box = self.geometry()
        if box.right() > room.right():
            self.move(max(room.left(), room.right() - box.width() + 1), box.y())
            box = self.geometry()
        if box.height() > room.height():
            self.setMaximumHeight(room.height())  # scrolls inside, as Qt's long menus do
            box = self.geometry()
        if box.bottom() > room.bottom() or box.top() < room.top():
            self._keep_in(room, box)

    def _keep_in(self, room, box) -> None:
        """(Dew, build 17 trial 2: a plugin sprig's right-click menu opened at the window's top edge, not at the
        pointer) a menu that doesn't fit where it was put opens above the pointer when it fits there, as Qt's own do;
        only one taller than that goes to the screen's edge."""
        from PySide6.QtGui import QCursor

        pointer = QCursor.pos()
        y = max(room.top(), min(box.y(), room.bottom() - box.height() + 1))
        if room.contains(pointer) and getattr(self, "anchor_right", None) is None:
            if pointer.y() + box.height() <= room.bottom() + 1:
                y = pointer.y()  # (fits under the pointer after all: grown rows were measured late)
            elif pointer.y() - box.height() >= room.top():
                y = pointer.y() - box.height()  # above the pointer, its bottom at it
        if y != box.y():
            log.info("menu: moved to fit the screen, %d rows %d px tall, from y %d to %d (pointer at %d, room %d-%d)",
                     len([a for a in self.actions() if a.isVisible()]), box.height(), box.y(), y, pointer.y(),
                     room.top(), room.bottom())
            self.move(box.x(), y)

    def _hang_under(self) -> None:
        """With anchor_right set (a button at a card's right, like Leaves' +): the menu hangs under it, right edges
        lined up, 8 px below, so it opens toward the window, not off its edge (Petal README 13b)."""
        anchor = getattr(self, "anchor_right", None)
        if anchor is None or not anchor.isVisible():
            return
        corner = anchor.mapToGlobal(QPoint(anchor.width(), anchor.height()))
        x = corner.x() - self.width()
        screen = anchor.screen()
        if screen is not None:  # (Lichen b4) a menu wider than the room left of its + opened off the screen's left edge
            room = screen.availableGeometry()
            x = max(room.left(), min(x, room.right() - self.width() + 1))
        self.move(x, corner.y() + 8)

    def resizeEvent(self, event) -> None:  # noqa: N802
        """Grown after it showed (rows filled or re-measured late): kept inside the screen's right edge, as on show
        (Dew, build 18: the Leaves + menu ran off the right edge once)."""
        super().resizeEvent(event)
        if self.isVisible():
            self._hang_under()
        screen = self.screen() if self.isVisible() else None
        if screen is None:
            return
        room, box = screen.availableGeometry(), self.geometry()
        if box.right() > room.right():
            self.move(max(room.left(), room.right() - box.width() + 1), box.y())
            box = self.geometry()
        # (Dew, 0.7 build 5 PC: Sprigs + → Plugin Sprig ran off the top of the screen, its first row cut) and
        # inside its top and bottom too, as on show
        if box.height() > room.height():
            self.setMaximumHeight(room.height())
            box = self.geometry()
        if box.top() < room.top() or box.bottom() > room.bottom():
            self._keep_in(room, box)

    def paintEvent(self, event) -> None:  # noqa: N802
        up = self._time_up
        if up is not None and up.painted is None:
            up.shown = time.perf_counter()
            self._paint_menu(event)
            up.painted = time.perf_counter()
            QTimer.singleShot(0, self, self._on_screen)
            return
        self._paint_menu(event)

    def _paint_menu(self, event) -> None:
        under = QPainter(self)  # a solid card first: nothing behind a see-through menu shows through its words
        under.setRenderHint(QPainter.RenderHint.Antialiasing)
        under.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        under.setBrush(QColor(theme.PANEL))
        radius = FLAT_RADIUS if self.flat else 16
        under.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        under.end()
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for action in self.actions():
            if not action.isVisible() or action.isSeparator():
                continue
            r = QRectF(self.actionGeometry(action))
            if r.isEmpty() or not r.intersects(QRectF(event.rect())):
                continue
            picked = action is self.activeAction() and action.isEnabled()
            if action.property(GROUP):
                self._paint_heading(p, r, action.text())
                continue
            if action.property(DANGER):
                self._paint_danger(p, r, action, picked)
                if action.property(NOTE):  # "Keeps Its Sprigs", "In 2": the red row still says what it does
                    self._paint_note(p, r, action, picked)
                continue
            if action.property(NOTE):
                self._paint_note(p, r, action, picked)
            if ((action.isCheckable() and action.isChecked()) or action.property(TICKED)) and action.menu() is None:
                p.setPen(QPen(QColor(theme.SELECT_TEXT if picked else theme.ACCENT), 2))
                x, y = r.right() - PAD_RIGHT - 12, r.center().y()
                p.drawPolyline([QPointF(x, y), QPointF(x + 4, y + 4), QPointF(x + 11, y - 4)])
                continue
            if action.menu() is not None:
                p.setPen(QColor(theme.SELECT_TEXT if picked else theme.MUTED))
                font = QFont(self.font())
                font.setPixelSize(16)
                font.setWeight(QFont.Weight.Black)
                p.setFont(font)
                p.drawText(r.adjusted(0, -1, -PAD_RIGHT - 2, 0),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "›")
                continue
            caps = caps_of(action)
            if caps and not action.isShortcutVisibleInContextMenu():
                self._paint_caps(p, r, caps)
        p.end()

    def _note_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Bold)
        return font

    def _note_width(self, note: str) -> int:
        return QFontMetrics(self._note_font()).horizontalAdvance(note) + 2 * CAP_PAD + 2

    def _paint_note(self, p: QPainter, r: QRectF, action: QAction, picked: bool) -> None:
        """The row's small words at its right, left of where the ✓ goes; as a pill when PILL is set."""
        note = str(action.property(NOTE))
        font = self._note_font()
        metrics = QFontMetrics(font)
        p.setFont(font)
        w = self._note_width(note)
        h = metrics.height() + 4
        box = QRectF(r.right() - PAD_RIGHT - 12 - CAPS_LEFT + 6 - w, r.center().y() - h / 2, w, h)
        if action.property(PILL):
            p.setPen(QPen(QColor(theme.EDGE), 1))
            p.setBrush(QColor(theme.CHROME))
            p.drawRoundedRect(box, h / 2, h / 2)
            p.setPen(QColor(theme.LABEL))
        else:
            p.setPen(QColor(theme.SELECT_TEXT if picked else theme.MUTED))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, note)

    def _paint_danger(self, p: QPainter, r: QRectF, action: QAction, picked: bool) -> None:
        """A Remove row: its words and icon in red (over what Qt drew)."""
        red = QColor(theme.BAD if action.isEnabled() else theme.MUTED)
        if picked:
            red = QColor(theme.SELECT_TEXT)
        self._paint_words(p, r, action, red, picked)

    def _paint_words(self, p: QPainter, r: QRectF, action: QAction, colour: QColor, picked: bool) -> None:
        """The row's words again in `colour` (over what Qt drew): red for Remove, gray for a row that needs
        something first."""
        icon = self.style().pixelMetric(QStyle.PixelMetric.PM_SmallIconSize, None, self)
        # the words start where Qt put them: the row's left padding, the icon and its gap
        left = r.left() + PAD_LEFT + 4 + icon + 4
        cover = QRectF(left - 1, r.top() + 2, r.right() - left - 8, r.height() - 4)
        p.fillRect(cover, QColor(theme.SELECT_BG if picked else theme.PANEL))
        bold = QFont(self.font())
        bold.setWeight(QFont.Weight.Bold)
        p.setFont(bold)
        p.setPen(colour)
        p.drawText(cover.adjusted(1, 0, 0, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   plain_words(action.text()))

    def _paint_heading(self, p: QPainter, r: QRectF, text: str) -> None:
        if self.flat:
            self._paint_bar(p, r, text)
            return
        # Over the disabled row Qt drew: the panel's fill, then the small uppercase words at its foot.
        p.fillRect(r, QColor(theme.PANEL))
        font = QFont(self.font())
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.Black)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.7)
        p.setFont(font)
        p.setPen(QColor(theme.LABEL))
        p.drawText(r.adjusted(self.heading_left, 0, -PAD_RIGHT, -3),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, plain_words(text).upper())

    def _paint_bar(self, p: QPainter, r: QRectF, text: str) -> None:
        """A flat menu's heading: a tinted bar edge to edge with a line under it (and over it, past the top), its
        words bold in Title Case; the menu's round corners are kept."""
        from PySide6.QtGui import QPainterPath

        p.save()
        edge = QPainterPath()
        edge.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), FLAT_RADIUS - 1, FLAT_RADIUS - 1)
        p.setClipPath(edge)
        if r.top() <= 6:  # the first row: the bar reaches the panel's top edge, over the menu's top padding
            r = QRectF(r.left(), 1, r.width(), r.bottom() - 1)
        r = QRectF(1, r.top(), self.width() - 2, r.height())  # side to side
        p.fillRect(r, QColor(theme.PANEL))
        p.fillRect(r, QColor(theme.PANE_TITLE))
        p.fillRect(QRectF(r.left(), r.bottom() - 0.0, r.width(), 1), QColor(theme.PANE_LINE))
        if r.top() > 2:
            p.fillRect(QRectF(r.left(), r.top() - 1, r.width(), 1), QColor(theme.PANE_LINE))
        p.restore()
        font = QFont(self.font())
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.ExtraBold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(r.adjusted(PAD_LEFT - 3, 0, -PAD_RIGHT, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   plain_words(text))

    def _paint_caps(self, p: QPainter, r: QRectF, caps: list[str]) -> None:
        if self.flat:  # (Petal pc-08 flat menus: "shortcuts quiet text") Ctrl+Shift+E in quiet words at the right
            p.setFont(self._keys_font())
            p.setPen(QColor(theme.MUTED))
            p.drawText(r.adjusted(0, 0, -PAD_RIGHT - 4, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       "+".join(caps))
            return
        font = self._cap_font()
        metrics = QFontMetrics(font)
        p.setFont(font)
        x = r.right() - PAD_RIGHT - self._caps_width(caps)
        h = metrics.height() + 4
        y = r.center().y() - h / 2
        for cap in caps:
            w = metrics.horizontalAdvance(cap) + 2 * CAP_PAD
            box = QRectF(x, y, w, h)
            p.setPen(QPen(QColor(theme.EDGE), 1))
            p.setBrush(QColor(theme.CHROME))
            p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, 1.5), 6, 6)  # the deeper bottom edge of a key
            p.setBrush(QColor(theme.CHROME))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(box.adjusted(1, 1, -1, -0.5), 5.5, 5.5)
            p.setPen(QColor(theme.LABEL))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, cap)
            x += w + 2 + CAP_GAP


def top_list(parent: QWidget | None, kind: type | None = None) -> V1Menu:
    """The menu button's first list (and + Add's, mockup 13): tiles at 24 px."""
    return tiled((kind or V1Menu)("", parent))


def tiled(menu: V1Menu) -> V1Menu:
    """This menu with room for a 24 px tile before each entry."""
    menu.heading_left = 7  # over the tiles' left edge (Petal's 0.7 mockup)
    style = _BigIcons(24)
    style.setParent(menu)
    menu.setStyle(style)
    menu.setStyleSheet(MENU_STYLE + "QMenu::item { padding: 7px 29px 7px 9px; } QMenu::icon { padding-left: 14px; }")
    return menu


def sized(size: int) -> QSize:
    return QSize(size, size)



class V1ClickMenu(V1Menu):
    """A V1Menu whose submenus open on a click as well as on hover (as ClickMenu; one base class only:
    a class on both crashed on its first paint)."""

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        action = self.actionAt(event.position().toPoint())
        sub = action.menu() if action is not None else None
        if sub is not None and action.isEnabled():
            if not sub.isVisible():
                self.setActiveAction(action)
                sub.popup(self.mapToGlobal(self.actionGeometry(action).topRight()))
            event.accept()
            return
        super().mouseReleaseEvent(event)


def click_list(parent: QWidget | None) -> V1Menu:
    """top_list whose submenus also open on a click (+ Add, mockup 13)."""
    return top_list(parent, V1ClickMenu)


LIST_ICON = 20  # (user 12-26 "all 4") a line icon in a window's side list, Settings home, pickers, check rows


def line_mark(label, name: str, size: int = LIST_ICON, ink: str | None = None) -> None:
    """Put the pack's `name` as a plain line icon on `label`, centred in whatever box the label keeps (it took a
    coloured tile before: one small picture instead of a shaded tile per size, user 12-26)."""
    label.setPixmap(line_icon(name, size, ink).pixmap(QSize(size, size)))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)


def row_icon(name: str, danger: bool = False) -> QIcon:
    """(user 12-26 "can we use something simple like this ... same style", then "yes i like it") a menu row's icon:
    the pack's line drawing in one ink (red on a Remove row), in place of the coloured job tiles. Lighter too: one
    thin stroke per picture, no fill, rim or shading."""
    return line_icon(name, ROW_ICON, theme.BAD if danger else None)


def danger(action: QAction) -> QAction:
    """Draw this row in red (Remove), with the trash on a red tile (user 2026-12-23 menus with job tiles)."""
    action.setProperty(DANGER, True)
    action.setIcon(row_icon("trash", danger=True))
    return action


def group_rows(menu: QMenu, groups: tuple[tuple[str, tuple[str, ...]], ...]) -> None:
    """(user 2026-12-23 "categorized") a small heading over each group of a built menu: before the first row whose
    words start with one of the group's, in place of the line before it. A group with no row there gets none."""
    rows = menu.actions()
    for title, starts in groups:
        for at, action in enumerate(rows):
            said = plain_words(action.text()).lower()
            if action.isSeparator() or action.property(GROUP) or not action.isVisible():
                continue
            if any(said.startswith(start.lower()) for start in starts):
                before = rows[at - 1] if at else None
                if before is not None and before.property(GROUP):
                    break  # already headed
                if before is not None and before.isSeparator():
                    menu.removeAction(before)
                if isinstance(menu, V1Menu):
                    menu.heading(title, action)
                break
        rows = menu.actions()


def twin_names(scenes, main_canvas: str, always: bool = False) -> dict[str, str]:
    """(Petal, build 16 row 24) each bloom or sprig's name as a menu row, {id: words}: "(vertical)" goes on only when
    the name lacks it and two names would read the same (always: on every row off the main canvas, as Link With's
    rows are all on the other canvas); two still alike on one canvas get "2", "3". Link With and
    Projector > A Sprig showed "Starting soon (vertical) (vertical)" and two rows both saying "Be right back"."""
    def mark(scene) -> str:
        return "" if scene.canvas == main_canvas else f"({scene.canvas})"

    counts: dict[str, int] = {}
    for scene in scenes:
        counts[scene.name.lower()] = counts.get(scene.name.lower(), 0) + 1
    out: dict[str, str] = {}
    for scene in scenes:
        name, tag = scene.name, mark(scene)
        if (always or counts[name.lower()] > 1) and tag and not name.lower().endswith(tag.lower()):
            name = f"{name} {tag}"
        out[scene.id] = name
    seen: dict[str, int] = {}
    for scene in scenes:
        key = out[scene.id].lower()
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            out[scene.id] = f"{out[scene.id]} {seen[key]}"
    if len({v.lower() for v in out.values()}) < len(out):  # (never: but a menu of alike rows would show it)
        log.warning("menus: rows still read alike: %s", sorted(out.values()))
    return out

