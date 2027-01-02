"""The tour with Pip: a short walk through SprigCast that dims the window, lights up one spot at a time and says
what it's for, in Live, Build, Settings, then the garden and path chip, the Tools menu (Sprouts, Voices, critters,
Rewards, Chat Bot, Sound) and Help. Thirteen stops ask the person
to do it themselves (make a bloom, open its sprig, add a camera, add a screen, make a sprig, fill it, put it in
their blooms, add an audio file, put the bloom on air, make a reward, a command and a timed message, put an app
in an App Split channel), so they finish with a basic scene and a working Chat Bot of their own. The Tools
stops are said inside the window itself (Stop.inside), opened for them as Settings is.

Offered once, after the first start's set-up (main_window.first_run_optimizer); never started on its own again.
Help → Take the tour with Pip starts it any time.

Kept true with every build (user 2026-12-25 "automatically update pip to match anything that changes and
locations"): a change that moves, renames or takes away what a stop lights up, the menus it draws open or the
entries it rings fails tests/test_tour.py::test_every_stop_still_finds_what_it_points_at, so the stop here is
updated in the same change. Words that name a place in the app (a menu, a button) are checked by hand.

Light on any PC: nothing moves and nothing is drawn while a stop is showing. The shade and the card are two plain
widgets inside the window (no extra windows, no blur, no animation), drawn once per stop. The only timer runs
during a "try it" stop, twice a second, to see whether it's done. Pip's pictures are 300 px PNGs read on a worker
(empty.ArtPicture). All of it is let go when the tour ends.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QMenu,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import pop_look, theme
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

OFFERED = "tour/offered"  # QSettings: the first-start offer was made (taken or skipped)
PLAIN_S, TRY_S = 15, 45  # about how long a stop takes to read, and to do (the estimate on the welcome card)
CHECK_MS = 500  # a "try it" stop looks this often for it to be done
PAD = 8  # the lit-up spot reaches this far past the widget
CARD_W = 500  # four buttons (End Tour, Back, Skip, Next) side by side, none cut short
# (user 2026-12-20 "not that black") the dimming is the app's own panel green, not black, and lighter still on a
# try-it stop, where the person works in the window under it
SHADE_ALPHA, TRY_SHADE_ALPHA = 140, 80


@dataclass
class Opens:
    """A button and the menu it opens. `left`: the menu opens leftward from the button's right edge (a button at
    the right of the window) and its submenus open to the left, as the real ones there do. `owned`: the menu was
    made for the tour and is let go after."""
    button: QWidget | None  # None: the Mac's menu bar, at the top of the screen (above the window)
    menu: QMenu
    left: bool = True
    owned: bool = True
    skip_first: bool = False  # the first menu isn't drawn (the Mac's menu bar is the first step there)


@dataclass
class Stop:
    area: str  # Live, Build, Settings, Menus
    title: str
    text: str
    target: Callable[[Tour], tuple[QWidget, QRect] | None] | None = None  # the spot to light up, in host coords
    mode: str | None = None  # the main window's mode this stop shows (live or build)
    settings: str | None = None  # Settings open on this page; None: Settings closed
    done: Callable[[Tour], bool] | None = None  # a "try it" stop: Next waits until this is true
    pip: str = "pip-idle"
    prepare: Callable[[Tour], None] | None = None  # set the window up for this stop first (the Sprigs tab, say)
    # (user 2026-12-08 "dive deep into the sub menus") the way there, shown open: `opens` gives the button and
    # the menu it opens; `path` names the submenus opened one after another; `ring` the entries ringed at the end.
    opens: Callable[[Tour], Opens | None] | None = None
    path: tuple[str, ...] = ()
    ring: tuple[str, ...] = ()
    # (user 2026-12-20 "how to create a command, how to create a reward, how to create timed messages") a Tools
    # window open for this stop, said inside it like Settings: "chat_bot/commands", "chat_bot/timed", "rewards",
    # "audio_split". None: closed
    inside: str | None = None
    # (user 2026-12-20 "if a user does not have it available pip will just explain and not do an hands on") a try
    # stop that needs something first (signed in to Twitch, say): `can` says if it's there now; when it isn't,
    # Pip says `plain` instead and nothing waits
    can: Callable[["Tour"], bool] | None = None
    plain: str = ""
    # (Petal, short tour) the opening of `text`, all the short tour says: one text, its first part
    lead: str = ""
    # (Lichen, 0.7 build 15) what a said stop rings instead, when its try spot isn't there (None: nothing)
    plain_target: Callable[["Tour"], tuple[QWidget, QRect] | None] | None = None
    # (user 2026-12-20 "dont let pip cover the area it is working with") where the person does the work (the
    # command editor, say), kept clear of the card as the lit spot is
    work: Callable[["Tour"], tuple[QWidget, QRect] | None] | None = None


# The Tools windows a stop can be said inside: (module, class, the main window's opener)
TOOL_WINDOWS = {
    "chat_bot": ("sprigcast.app.chat_window", "ChatWindow", "open_chat_bot"),  # (0.8) one Chat window
    "rewards": ("sprigcast.app.chat_window", "ChatWindow", "open_rewards"),
    "sound": ("sprigcast.app.sound_window", "SoundWindow", "open_sound"),
}


def minutes(stops: list[Stop]) -> int:
    seconds = sum(TRY_S if s.done else PLAIN_S for s in stops)
    return max(1, round(seconds / 60))


# Where each stop points. Each returns None when that part isn't showing (switched off in Settings → Features,
# say): the stop is then said in the middle of the window instead.

def _shown(widget) -> tuple[QWidget, QRect] | None:
    if widget is None or not widget.isVisible() or widget.width() <= 0:
        return None
    return widget, widget.rect()


def _attr(*path: str):
    def find(tour: Tour):
        obj = tour.window
        for name in path:
            obj = getattr(obj, name, None)
            if obj is None:
                return None
        return _shown(obj)

    return find


def _named(name: str):
    return lambda tour: _shown(tour.window.findChild(QWidget, name))


def _menu(title: str):
    """A menu's title in the menu bar (Gardens, Paths, Tools, Help); off a Mac the menus sit behind the header's
    menu button (Version 1), so that's what lights up."""
    def find(tour: Tour):
        if _on_mac():  # the Mac's own menu bar is outside the window: nothing in it to light up
            return None
        bar = tour.window.menuBar()
        button = getattr(tour.window, "menu_button", None)
        if not bar.isVisible() and button is not None:
            return _shown(button)
        for action in bar.actions():
            if action.text().replace("&", "") == title:
                return bar, bar.actionGeometry(action)
        return None

    return find


def _tour_button(tour: Tour):
    """The top bar's compass disc left of Search (PR 3280). It gives way on a narrow window and while live or
    recording: then Help, where Take the tour with Pip is too."""
    if (slot := getattr(tour.window, "_tour_slot", None)) is not None and slot.isVisible():
        if found := _attr("tour_button")(tour):
            return found
    return _menu(tr("Help"))(tour)


def _chip_or_menu(title: str):
    """The header's garden and path chip (Version 1); the menu bar's menu where there is no chip."""
    def find(tour: Tour):
        return _shown(tour.window.findChild(QWidget, "shelfChip")) or _menu(title)(tour)

    return find


def _settings_tab(page: str):
    """A page's row in Settings' side menu."""
    def find(tour: Tour):
        settings = tour.settings_window()
        if settings is None:
            return None
        from sprigcast.app.settings_window import TABS

        tabs = settings.tabs  # (a narrow window shows only the icons: found by its place, not its words)
        return tabs.viewport(), tabs.visualItemRect(tabs.item(TABS.index(page)))

    return find


def _content_of(stack) -> tuple[QWidget, QRect] | None:
    """What's on a stacked page's screen, not the empty room under it: its scroll area's words and boxes, cut to
    what shows. (Lichen, 0.7 build 4: Pip's card sat on Settings' and Sound's pages, lit as a whole.)"""
    from PySide6.QtWidgets import QScrollArea

    page = stack.currentWidget() if stack is not None else None
    if page is None or not page.isVisible():
        return None
    scroll = page if isinstance(page, QScrollArea) else page.findChild(QScrollArea)
    inner = scroll.widget() if scroll is not None else None
    if inner is None:
        return _shown(page)
    used = inner.childrenRect()
    shows = QRect(inner.mapFrom(scroll.viewport(), QPoint(0, 0)), scroll.viewport().size())
    used = used.intersected(shows)
    return (inner, used) if used.isValid() and not used.isEmpty() else _shown(scroll)


def _settings_page(tour: Tour) -> tuple[QWidget, QRect] | None:
    """The open Settings page's own rows (kept clear of Pip's card)."""
    settings = tour.settings_window()
    return _content_of(getattr(settings, "stack", None)) if settings is not None else None


def _tool_page(tour: Tour) -> tuple[QWidget, QRect] | None:
    """The open Tools window page's own rows (Sound's Devices, App Split)."""
    tool = tour.tool_window()
    return _content_of(getattr(tool, "stack", None)) if tool is not None else None


def _united(tool, widgets) -> tuple[QWidget, QRect] | None:
    """The showing ones of `widgets` as one spot, in `tool`'s coords."""
    rects = [QRect(w.mapTo(tool, QPoint(0, 0)), w.size()) for w in widgets
             if w is not None and w.isVisible() and w.width() > 0]
    if not rects:
        return None
    spot = rects[0]
    for rect in rects[1:]:
        spot = spot.united(rect)
    return tool, spot


def _mic_rows(tour: Tour) -> tuple[QWidget, QRect] | None:
    """Sound › Devices' own switch and its mic and desktop sound picks (not the whole page, so Pip's card has
    room under them: Lichen, 0.7 build 4)."""
    tool = tour.tool_window()
    page = getattr(tool, "_parts", {}).get("devices") if tool is not None else None
    if page is None:
        return _tool_page(tour)
    rows = [getattr(page, "global_on", None)] + [c.parentWidget() for c in getattr(page, "global_rows", [])]
    return _united(tool, rows) or _tool_page(tour)


def _split_top(tour: Tour) -> tuple[QWidget, QRect] | None:
    """App Split's switch and its first channel, Music: the rest of the page can sit under Pip's card."""
    tool = tour.tool_window()
    split = tool.__dict__.get("split") if tool is not None else None
    if split is None:
        return _tool_page(tour)
    strips = list(getattr(split, "strips", {}).values())
    return _united(tool, [getattr(split, "master", None), *strips[:1]]) or _tool_page(tour)


def _library_tab(sprigs: bool):
    """Build's list on its Blooms or Sprigs tab."""
    def prepare(tour: Tour) -> None:
        from sprigcast.app.library import PART_ROOT

        library = getattr(tour.window, "library", None)
        if library is not None and library.tab != (PART_ROOT if sprigs else ""):
            library.set_tab(PART_ROOT if sprigs else "")

    return prepare


def _sprigs_section(tour: Tour) -> tuple[QWidget, QRect] | None:
    """(Lichen, 0.7 build 15) the Sprigs section of Build's list, under Blooms: its heading and the rows shown."""
    from sprigcast.app.library import PART_ROOT, ROLE_FOLDER

    library = getattr(tour.window, "library", None)
    tree = getattr(library, "tree", None)
    if tree is None or _shown(tree) is None:
        return None
    root = tree.invisibleRootItem()
    head = next((root.child(i) for i in range(root.childCount())
                 if root.child(i).data(0, ROLE_FOLDER) == PART_ROOT and not root.child(i).isHidden()), None)
    if head is None:
        return None
    rect = tree.visualItemRect(head)
    stack = [head]
    while stack:
        item = stack.pop()
        if item is not head:
            rect = rect.united(tree.visualItemRect(item))
        if item.isExpanded():
            stack.extend(item.child(i) for i in range(item.childCount()) if not item.child(i).isHidden())
    view = tree.viewport()
    rect = rect.intersected(view.rect())
    return (view, rect) if rect.isValid() and not rect.isEmpty() else None


def _tabs_and_add(tour: Tour) -> tuple[QWidget, QRect] | None:
    """Build's Blooms | Sprigs tabs with the green + beside them, lit up as one."""
    library = getattr(tour.window, "library", None)
    if library is None or _shown(library.tabs_pill) is None:
        return None
    parent = library.tabs_pill.parentWidget()
    return parent, library.tabs_pill.geometry().united(library.add.geometry())


def _open_bloom_rows(tour: Tour) -> tuple[QWidget, QRect] | None:
    """(Petal left-column-final) the open bloom and its sprigs under it, lit up as one."""
    from sprigcast.app.library import ROLE_OPEN, ROLE_ROW

    tree = getattr(tour.window, "scene_tree", None)
    if tree is None or _shown(tree) is None:
        return None
    todo = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while todo:
        row = todo.pop(0)
        if row.data(0, ROLE_ROW) == "bloom" and row.data(0, ROLE_OPEN):
            rect = tree.visualItemRect(row)
            last = row
            while last.childCount() and last.isExpanded():
                last = last.child(last.childCount() - 1)
            rect = rect.united(tree.visualItemRect(last)).intersected(tree.viewport().rect())
            return (tree.viewport(), rect) if rect.height() > 0 else None
        todo.extend(row.child(i) for i in range(row.childCount()))
    return _shown(tree)


def _unfold_open_bloom(tree) -> None:
    """(Dew, 0.7 build 6: Test Bloom was folded, so Add your camera lit nothing) the bloom being edited unfolded,
    with its folders, so its Add row shows."""
    from sprigcast.app.library import ROLE_OPEN, ROLE_ROW

    todo = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while todo:
        row = todo.pop(0)
        if row.data(0, ROLE_ROW) == "bloom" and row.data(0, ROLE_OPEN):
            above = row
            while above is not None:
                if not above.isExpanded():
                    above.setExpanded(True)
                above = above.parent()
            return
        todo.extend(row.child(i) for i in range(row.childCount()))


def _unfolded(row) -> bool:
    above = row.parent()
    while above is not None:
        if not above.isExpanded():
            return False
        above = above.parent()
    return True


def _add_row(tour: Tour) -> tuple[QWidget, QRect] | None:
    """The Add row ending the open bloom's sprigs."""
    from sprigcast.app.library import ROLE_ROW

    tree = getattr(tour.window, "scene_tree", None)
    if tree is None or _shown(tree) is None:
        return None
    _unfold_open_bloom(tree)
    todo = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while todo:
        row = todo.pop(0)
        if row.data(0, ROLE_ROW) == "add" and not row.isHidden() and _unfolded(row):
            tree.scrollToItem(row)
            rect = tree.visualItemRect(row).intersected(tree.viewport().rect())
            return (tree.viewport(), rect) if rect.height() > 0 else None
        todo.extend(row.child(i) for i in range(row.childCount()))
    return None


def _plain(words: str) -> str:
    return words.replace("&", "").replace("…", "").replace("...", "").strip().lower()


def _ringed(menu: QMenu, actions) -> QPixmap:
    """The menu drawn as it looks open, with `actions` ringed in green."""
    picture = menu.grab()
    p = QPainter(picture)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(theme.ACCENT), 2.5))
    for action in actions:
        p.drawRoundedRect(QRectF(menu.actionGeometry(action)).adjusted(2, 1, -2, -1), 10, 10)
    p.end()
    return picture


def _menu_path(opens: Opens, path: tuple[str, ...], ring: tuple[str, ...]) -> list[tuple[QPixmap, QRect | None]]:
    """Pictures of the menus along `path`, each with the row that leads on (ringed and picked), and the last with
    `ring` ringed. Drawn from the real menus (same look, same entries, plugins' too), never shown as menus: an open
    menu would take the mouse and keyboard from the tour's card. Stops early where a name isn't there."""
    pictures: list[tuple[QPixmap, QRect | None]] = []
    menu = opens.menu
    menu.aboutToShow.emit()  # menus that fill themselves as they open (+ Add, plugins' tools)
    for name in (*path, None):
        menu.ensurePolished()
        if hasattr(menu, "_ready"):  # V1Menu's width for each row's words and notes, now its rows are in
            menu._ready()
        menu.adjustSize()
        # (Lichen, 0.7 build 4) Qt keeps a menu to part of a short screen's height and scrolls the rest: its
        # picture lost Voices and Plugins at 1085 x 675. The picture is of the whole menu (drawn smaller to fit)
        whole = menu.sizeHint().height()
        if menu.height() < whole:
            menu.resize(menu.width(), whole)
        on = None if name is None else next((a for a in menu.actions() if a.menu() is not None
                                             and _plain(a.text()) == _plain(tr(name))), None)
        if name is not None and on is None:
            return []  # not the menu the stop speaks of (+ Add in a bloom, not a sprig): its button alone is lit
        if on is None:
            wanted = {_plain(tr(e)) for e in ring}
            pictures.append((_ringed(menu, [a for a in menu.actions() if a.text() and _plain(a.text()) in wanted]),
                             None))
            break
        menu.setActiveAction(on)
        pictures.append((_ringed(menu, [on]), menu.actionGeometry(on)))
        menu = on.menu()
        menu.aboutToShow.emit()
    if opens.skip_first and len(pictures) > 1:
        return pictures[1:]
    return pictures


def _menu_button_list(tour: Tour) -> Opens | None:
    """The header's menu button and its list (Version 1, off a Mac). A Mac has its menus in its own menu bar at
    the top of the screen (no menu button, user 2026-12-08): the menu is drawn open at the window's top left,
    under where that bar is, and the card says where to look."""
    if _on_mac():
        return Opens(None, tour.window.menus_popup(), left=False, skip_first=True)
    button = getattr(tour.window, "menu_button", None)
    if tour.window.menuBar().isVisible() or _shown(button) is None:
        return None
    return Opens(button, tour.window.menus_popup())


def _accounts() -> bool:
    """A build with the optional SprigCast account service (Settings > Account shows only then)."""
    try:
        from sprigcast.app import account_link
        return bool(account_link.available())
    except Exception:  # noqa: BLE001 - no account module: no Account stop
        return False


def _on_windows() -> bool:
    import sys

    return sys.platform == "win32"


def _on_mac() -> bool:
    import sys

    return sys.platform == "darwin"


def _key(keys: str) -> str:
    """A shortcut as this system writes it: Ctrl+K here, ⌘K on a Mac (Qt's Ctrl is the Mac's Command key)."""
    if not _on_mac():
        return keys
    signs = {"Ctrl": "⌘", "Shift": "⇧", "Alt": "⌥", "Meta": "⌃"}  # the Mac's own order and signs: ⌃⌥⇧⌘
    *mods, last = keys.split("+")
    order = "⌃⌥⇧⌘"
    return "".join(sorted((signs.get(m, m) for m in mods), key=lambda m: order.find(m))) + last


def _hold() -> str:
    """The key held to place freely (Qt's Ctrl, the Mac's Command)."""
    return "⌘" if _on_mac() else "Ctrl"


def _computer() -> str:
    """This system's word mid-sentence: PC, Mac, or "computer" in lower case (Lichen, Ubuntu build 22: tr("PC")
    alone read as a sentence's start, "on this Computer")."""
    from sprigcast.core import lang

    return tr("Mac") if _on_mac() else "PC" if not lang._machine() else lang._machine()


def _menus_at() -> str:
    """Where the menus are, said at the start of a menu stop."""
    return tr("In the menu bar at the top of your screen,") if _on_mac() else tr("Under ☰ at the top right,")


def _library_plus(sprigs: bool):
    """The + beside Blooms or Sprigs and its menu."""
    def opens(tour: Tour) -> Opens | None:
        from sprigcast.app.library import PART_ROOT

        library = getattr(tour.window, "library", None)
        if library is None or _shown(library.add) is None:
            return None
        return Opens(library.add, tour.window.library_plus_menu(PART_ROOT if sprigs else ""), left=False)

    return opens


def _sprig_opened(tour: Tour) -> bool:
    """Done once a sprig is open (in place or on its own)."""
    scene = tour.window._scene()
    return scene is not None and scene.kind == "part"


_sprig_opened.key, _sprig_opened.count = "sprig", lambda tour: 0  # read when the stop comes up (as _grew's)


def _bloom_count(tour: Tour) -> int:
    return sum(1 for s in tour.window.collection.scenes if s.kind == "show")


def _leaf_count(tour: Tour) -> int:
    window = tour.window
    try:
        return len(window.collection.scene(window.selected_scene_id).items)
    except Exception:  # noqa: BLE001 (no bloom picked)
        return 0


def _grew(count: Callable[[Tour], int], key: str):
    """Done once `count` went up since the stop came up (a bloom made, a leaf added)."""
    def done(tour: Tour) -> bool:
        now = count(tour)
        if now is None:  # still loading (Rewards reads its list from Twitch): not counted yet
            return False
        if tour.at_start.get(key) is None:  # (Dew, 0.7 build 5) counted once it has loaded, not as 0 before
            tour.at_start[key] = now
            return False
        return now > tour.at_start[key]

    done.key, done.count = key, count  # read when the stop comes up
    return done


def _sprig_count(tour: Tour) -> int:
    return sum(1 for s in tour.window.collection.scenes if s.kind == "part")


def _sprig_ids(tour: Tour) -> list[str]:
    return [s.id for s in tour.window.collection.scenes if s.kind == "part"]


def _sprig_made(tour: Tour) -> bool:
    """Make a sprig: done once a sprig was made on this stop, and that one kept as the tour's own (Fill your
    sprig and Put it in your blooms use it, and never a sprig that was already there)."""
    before = tour.at_start.get("sprig made")
    if before is None:
        return False
    new = [i for i in _sprig_ids(tour) if i not in before]
    if new:
        tour.made_sprig = new[-1]
    return bool(new)


_sprig_made.key, _sprig_made.count = "sprig made", lambda tour: set(_sprig_ids(tour))


def _made_one(tour: Tour) -> bool:
    """(Dew, 0.7 build 6: Make a sprig skipped, then Fill your sprig opened a real shared sprig as "your new one")
    the sprig made on this tour, if it's still there."""
    made = getattr(tour, "made_sprig", None)
    return made is not None and made in _sprig_ids(tour)


def _newest_sprig_in_a_bloom(tour: Tour) -> bool:
    """Done once the sprig made on this tour sits in a bloom. New Sprig's Put It In (PR 2251) can do that as it's
    made, so this asks where it is now, not whether it went up on this stop. (Dew, 0.7 build 6: with Make a
    sprig skipped, a bloom's own group counted and the stop said done by itself.)"""
    collection = tour.window.collection
    if not _made_one(tour):
        return False
    try:
        return any(u.kind == "show" for u in collection.part_uses(tour.made_sprig))
    except Exception:  # noqa: BLE001 (an older garden)
        return False


_newest_sprig_in_a_bloom.key, _newest_sprig_in_a_bloom.count = "sprig in bloom", lambda tour: 0


def _into_a_sprig(tour: Tour) -> None:
    """(Dew, 0.7 build 5: "press the green + beside Leaves" lit the + beside Sprigs) a bloom is open, not a sprig:
    open its first sprig, so the list says Leaves and its + opens Add a Leaf, as the words say."""
    window = tour.window
    scene = window._scene()
    if scene is None or scene.kind != "show":
        return
    rows = list(reversed(scene.items))  # the list's order, top-most first
    collection = window.collection
    for row, item in enumerate(rows):
        source = collection.source(item.source)
        if source is not None and collection.part_of(source) is not None:
            window._refresh_sources(keep_row=row)
            window._open_part_item()
            return


def _into_newest_sprig(tour: Tour) -> None:
    """Fill your sprig: the sprig made on Make a sprig open on the canvas (New Sprig may have left a bloom open).
    None made on this tour: nothing is opened (the stop is then only said)."""
    window = tour.window
    if not _made_one(tour):
        return
    scene = window._scene()
    if scene is not None and scene.id == tour.made_sprig:
        return
    if getattr(window, "in_place", None) is not None:
        window._exit_in_place()
    window.selected_scene_id = tour.made_sprig
    window._refresh_scenes()
    window._refresh_sources()
    window._show_part_editor()


def _pick_a_leaf(tour: Tour) -> None:
    """Pick a sprig with a card of its own (a camera, a text: not a group) in what's open, so its card, Place and
    Crop show. (Dew, 0.7 build 6: the bloom's group was picked, which has no card.) Only groups in the bloom: the
    first group is opened in place and its first thing picked."""
    window = tour.window
    collection = window.collection

    def own_card(item) -> bool:
        source = collection.source(item.source)
        return source is not None and collection.part_of(source) is None

    picked = window._item()
    if picked is not None and own_card(picked):
        return
    scene = window._scene()
    if scene is None or not scene.items:
        return
    rows = list(reversed(scene.items))  # the list's order, top-most first
    for row, item in enumerate(rows):
        if own_card(item):
            window._refresh_sources(keep_row=row)
            return
    _into_a_sprig(tour)
    inner = window._scene()
    if inner is not None and inner is not scene and inner.items:
        rows = list(reversed(inner.items))
        for row, item in enumerate(rows):
            if own_card(item):
                window._refresh_sources(keep_row=row)
                return


def _sound_files(tour: Tour) -> int:
    from sprigcast.sources.media import is_sound_file

    return sum(1 for c in tour.window.collection.sources
               if c.kind == "media" and is_sound_file(str((c.settings or {}).get("path") or "")))


def _newest_bloom_on_air(tour: Tour) -> bool:
    """Done once the newest bloom (the one made on this tour, most likely) is on air on a canvas."""
    collection = tour.window.collection
    blooms = [s for s in collection.scenes if s.kind == "show"]
    if not blooms:
        return False
    family = {s.id for s in collection.linked_with(blooms[-1].id)} | {blooms[-1].id}
    return any(on in family for on in (collection.active_scenes or {}).values())


_newest_bloom_on_air.key, _newest_bloom_on_air.count = "on air", lambda tour: 0


def _tool_button(tip: str):
    """A button in the open Tools window, found by its tooltip (the green + tiles: Add a command, and so on)."""
    def find(tour: Tour):
        from PySide6.QtWidgets import QAbstractButton

        tool = tour.tool_window()
        if tool is None:
            return None
        for button in tool.findChildren(QAbstractButton):
            if button.toolTip() in (tip, tr(tip)) and button.isVisible():
                return _shown(button)
        return None

    return find


def _tool_part(*path: str):
    """A part of the open Tools window by attribute (Chat Bot's editor)."""
    def find(tour: Tour):
        obj = tour.tool_window()
        for name in path:
            obj = getattr(obj, name, None) if obj is not None else None
        return _shown(obj) if isinstance(obj, QWidget) else None

    return find


def _section_of(tip: str):
    """The card a Tools window's button sits on (the timed messages list round its +)."""
    def find(tour: Tour):
        found = _tool_button(tip)(tour)
        widget = found[0].parentWidget() if found else None
        while widget is not None and not (isinstance(widget, QFrame) and widget.height() > 120):
            widget = widget.parentWidget()
        return _shown(widget) if widget is not None and not widget.isWindow() else None

    return find


def _timed_work(tour: Tour):
    """(Lichen, 0.7 build 15: the card cut When They Send's last line) the messages list and When They Send, as one."""
    from PySide6.QtWidgets import QLabel

    found = _section_of("Add a message")(tour)
    if found is None:
        return None
    widget, rect = found
    win = widget.window()
    area = QRect(widget.mapTo(win, rect.topLeft()), rect.size())
    for label in win.findChildren(QLabel):
        if label.isVisible() and label.text().replace("&", "") in (tt("When They Send"), tr("When They Send")):
            frame = label.parentWidget()
            while frame is not None and not (isinstance(frame, QFrame) and frame.height() > 120):
                frame = frame.parentWidget()
            if frame is not None and not frame.isWindow() and frame.isVisible():
                area = area.united(QRect(frame.mapTo(win, QPoint(0, 0)), frame.size()))
            break
    return win, area


def _first_strip(tour: Tour):
    """App Split's first channel (Music)."""
    tool = tour.tool_window()
    strips = list(getattr(tool, "strips", {}).values()) if tool is not None else []
    return _shown(strips[0]) if strips else None


def _can_reward(tour: Tour) -> bool:
    """Rewards can be made here: signed in to Twitch, or Kick Rewards turned on."""
    from PySide6.QtCore import QSettings

    from sprigcast import community, rewards

    return bool(community._account()) or QSettings().value(rewards.KICK_REWARDS, False, type=bool)


def _can_chat_bot(tour: Tour) -> bool:
    from sprigcast.app.chat_bot_here import has_chat_bot

    return has_chat_bot() and getattr(tour.window, "open_chat_bot", None) is not None


def _commands_made(tour: Tour) -> int:
    tool = tour.tool_window()
    return len(tool.data["commands"]) if tool is not None and hasattr(tool, "data") else 0


def _timed_written(tour: Tour) -> int:
    """Timed messages with words in them (a new one starts empty)."""
    tool = tour.tool_window()
    if tool is None or not hasattr(tool, "data"):
        return 0
    return sum(1 for item in tool.data["timed"]["items"]
               if str(item.get("text") or "").strip() or any(str(t).strip() for t in (item.get("texts") or {}).values()))


def _own_rewards(tour: Tour) -> int | None:
    """Your own rewards, None until the shown place's list has come back from Twitch or Kick."""
    tool = tour.tool_window()
    lists = getattr(tool, "lists", {}) if tool is not None else {}
    if getattr(tool, "place", None) not in lists:
        return None
    return sum(1 for rewards in lists.values() for r in rewards if r.ours and r.id)


def _split_apps(tour: Tour) -> int:
    """Apps and devices in App Split's channels (an app joins its channel's app sound, a device is a sound)."""
    from sprigcast.audio import split

    return sum(len((s.settings or {}).get("apps") or []) if s.kind == "app_audio" else 1
               for s in tour.window.collection.sources if split.split_member(s))


def stops() -> list[Stop]:
    from sprigcast.core import systems

    every = _stops()
    if not systems.has("screen_capture"):  # nothing to pick for a screen here yet (user 2026-11-29)
        log.info("tour: Add your screen left out: no screen capture on this system")
        every = [stop for stop in every if stop.title != tr("Add your screen")]
    return every


# (Petal's picks 2027-01-02 part 5, user "Yes to all") the Tour button's short tour: these full-tour stops, in this
# order, then its own last card. One text to keep current: the same Stop objects as the full tour.
SHORT = (("Live", "Live and Build"), ("Build", "Make a bloom"), ("Build", "Add your camera"),
         ("Build", "Add your screen"), ("Live", "Sound"), ("Live", "Destinations"), ("Live", "Go live"))


def short_stops() -> list[Stop]:
    """The short tour: SHORT's stops from stops() (a stop this PC doesn't have, like Add your screen, is left out),
    then You're all set! with Done and Full Tour."""
    from dataclasses import replace

    every = stops()
    short = []
    for area, title in SHORT:  # the first match: Live's Sound, never Build's
        found = next((stop for stop in every[:-1] if stop.area == tr(area) and stop.title == tr(title)), None)
        if found is not None:
            short.append(replace(found, text=found.lead) if found.lead else found)
        else:
            log.info("tour: the short tour leaves out %r: not on this system", title)
    end = every[-1]
    return short + [replace(end, text=tr("That's the short tour. Press Go live when you're ready, or Full Tour for "
                                        "everything else. Come back any time here, or from Help."))]


def _stops() -> list[Stop]:
    from sprigcast.core import systems

    blooms_tab, sprigs_tab = _library_tab(False), _library_tab(True)
    return [
        # Live: running the show
        Stop(tr("Live"), tr("Live and Build"), tr("SprigCast has two sides. Build is where you set up your show, and Live is where "
             "you run it. Switch any time, or press {live} and {build}.", live=_key("Ctrl+1"), build=_key("Ctrl+2")), _named("modePills"), mode="live", pip="pip-hello"),
        Stop(tr("Live"), tr("What viewers see"), tr("Your canvases, as they go out: horizontal, and vertical if you use it. On a "
             "slower PC, right-click a canvas and switch Preview off; your stream looks the same."),
             _attr("live_stage", "card"), mode="live"),
        Stop(tr("Live"), tr("Go live"), tr("Starts your stream on every place that's switched on."),
             _attr("live_side", "live"), mode="live", pip="pip-live"),
        # (Dew, build 18: about 90 words; the user asked for less text) the saved note's Show button, sound-only
        # recording and Sprig Record are found where they are
        Stop(tr("Live"), tr("Record"), tr("Saves a copy on this {computer}, with or without a stream.", computer=_computer())
             # (C1 + 0.8, PR 2307) Trim and Export and Record My Screen are in Record's own menu now, not File
             + " " + tr("The arrow beside it has your last recording, Record My Screen, and Trim and Export for clips."),
             _attr("live_side", "record"), mode="live"),
        Stop(tr("Live"), tr("Garden check"), tr("How your PC and streams are doing. Green is good. Click it for the details."),
             _attr("live_side", "garden"), mode="live", pip="pip-garden-check"),
        Stop(tr("Live"), tr("Blooms"), tr("Click one to put it on air. Only Live puts a bloom on air, so you can "
             "change things in Build without viewers seeing a jump.") + " " + tr(
             # (PR 2818) one list of blooms: each bloom's own Show on Live in place of Live folders
             "Only blooms with Show on Live ticked are here. It's in each bloom's right-click menu in Build, so if one "
             "is missing, tick it there."),
             _attr("live_stage", "blooms_card"), mode="live"),
        Stop(tr("Live"), tr("Sound"), (sound_lead := tr("Your mic and desktop sound. Mute or turn them down here while "
             "you're live.")) + " " + tr("If you talk while your mic is muted, a yellow You're Muted note pops up with an "
             "Unmute button.") + " " + tr(
             # (tour rule) Music Mode switch, PR 1657
             "Music Mode, in a sound's own pop-up, keeps music or an instrument in full stereo.") + " " + tr(
             # (PR 2685) Live's Sound card in rows: the slider sets the volume, the gear opens the pop-up
             "Each row's icon mutes it, its slider sets the volume and its gear opens that pop-up. An audio file's has Play "
             "and Pause, a line to skip through it, and the time left."),
             _attr("live_side", "sound_card"), mode="live", lead=sound_lead),
        Stop(tr("Live"), tr("Destinations"), (where_lead := tr("Where you stream. Switch a place on or off for the next "
             "Go live.")) + " " + tr(
             # (tour 0.6.x) YouTube Latency in Stream Details, PR 2146
             "Details sets your title and category on each place, and YouTube's privacy and latency.") + " " + tr(
             # (Stream Setup) + and Add a Destination open it; the old add menu is gone
             "The + opens Stream Setup, which adds a place in four steps: Destinations, Your Stream, Picture and Ready."),
             _attr("live_side", "where_card"), mode="live", lead=where_lead),
        Stop(tr("Live"), tr("Chat and Activity"), tr("Chat from all your places in one list, and you can answer on one place or "
             "all of them. Activity, the tab beside it, shows follows, subs, gifts and raids.") + " " + tr(
             # (tour 0.6.x) slash commands, PR 2072
             "Typing /ban, /timeout, /slow or /clear runs it on that place, like on its own site."), _attr("chat_panel"),
             mode="live"),
        # Build: blooms, sprigs and groups (user 12-27 "add a group system": no "leaf" on screen, Root's plan)
        Stop(tr("Build"), tr("Blooms, sprigs and groups"), tr("Blooms are your scenes. Sprigs are the things in them: "
             "your camera, your screen, a text, a plugin.") + " " + tr(
             "A group holds several sprigs, so they move, hide and show as one, like a camera with its frame. Put a "
             "group in many blooms and a change to it shows in all of them. A new bloom comes with a group of its own, "
             "kept in the Nested Blooms folder."), _attr("library"), mode="build", prepare=blooms_tab),
        Stop(tr("Build"), tr("Make a bloom"), (bloom_lead := tr("Try it: press the green + beside Blooms, then New "
             "Bloom. Pick what to start from, switch on what goes in it, and press Create. Next lights up once it's "
             "made.")) + " " + tr(
             # (0.7) New Bloom's sheet makes the bloom, its group and its sprigs
             "Create also makes its group and puts your camera, game and chat in place. On Both, you get a Horizontal and "
             "a Vertical one that switch together."), _attr("library", "add"), mode="build", done=_grew(_bloom_count, "blooms"), prepare=blooms_tab,
             opens=_library_plus(False), ring=("New Bloom…",), lead=bloom_lead),
        Stop(tr("Build"), tr("Sprigs and groups"), tr("The bloom you're editing lists its sprigs right under it, front "
             "at the top: your camera, your screen, a plugin. A group's arrow shows the things in it. The eye "
             "hides one, and the lock keeps it in place.") + " " + tr(
             # (user 12-27 "highlighting multiple sprigs then right clicking gives you the group option")
             "Group, beside + Add a Sprig under them, puts tick boxes on the sprigs: tick two or more, name the group and "
             "press Group. Right-click a group to Ungroup it.") + " " + tr(
             # (tour rule) leaf Show/Hide transitions, PR 1656
             "Show Transition and Hide Transition on the right-click menu fade or slide a sprig in and out.") + " " + tr(
             # (PR 2560) one Search at the top of the column narrows Blooms, Sprigs and Leaves
             "The Search at the top of this column finds a bloom or sprig by name."),
             _open_bloom_rows, mode="build", prepare=blooms_tab),
        Stop(tr("Build"), tr("Open a group"), tr("Try it: pick a group under your bloom, then press Inside on its "
             "card, or double-click the group. The canvas lets you edit just that group. Next lights up once it's open."),
             _open_bloom_rows, mode="build", done=_sprig_opened),
        Stop(tr("Build"), tr("Add your camera"), (camera_lead := tr("Try it: press + Add a Sprig under your bloom. Pick "
             "Camera under Show Me, press Add Camera, and pick your camera. It comes in as a sprig of its own. Next "
             "lights up once it's in.")) + " " + tr(
             # (build 5: PRs 2571/2573) new leaves fill the canvas unless Keep Original Size is on
             "It comes in as big as fits the canvas. Settings › Building › Keep Original Size keeps its own size instead.") + " " + tr(
             # (tour 0.6.x) PNGtubers for a guest or a Discord call, PRs 1937/1938
             "No camera? The PNGtuber plugin moves when you talk, and can do the same for a guest or your Discord call."),
             _add_row, mode="build", done=_grew(_leaf_count, "camera"), work=_attr("center"), lead=camera_lead),
        Stop(tr("Build"), tr("Add your screen"), (screen_lead := tr("Try it: press + Add a Sprig again, pick Screen and press Add Screen. Game, "
             "beside it, is for a game.") if systems.has("game_capture") else tr(
             "Try it: press + Add a Sprig again, pick Screen and press Add Screen. A game shows the same way, or "
             "pick Window for just its window.")) + " " + tr(
             # (tour refresh 2026-12-16) Web Pages: smart links, live preview, Fit to Page, PRs 1912/1920
             "Web Page, under Decorate, shows an overlay link or a chat pop-out: paste the link and it names and sizes "
             "itself, with a live preview."), _add_row, mode="build",
             done=_grew(_leaf_count, "screen"), work=_attr("center"), lead=screen_lead),
        Stop(tr("Build"), tr("Your phone"), tr("Add a Sprig also has Phone: your phone's camera over Wi-Fi with a code to "
             "scan, or your phone's screen for mobile games, over Wi-Fi from the SprigCast phone app or over its USB "
             "cable.") + " " + tr(
             # (tour refresh 2026-12-16) Co-Stream Bloom, PRs 1738/1739; on Add a Leaf's top line since PR 2256
             "Streaming with a friend? Co-Stream Bloom…, beside Show Me, sets up two cameras and two screens, on this "
             "{computer} or by link.", computer=_computer()),
             _add_row, mode="build"),
        Stop(tr("Build"), tr("The canvas"), tr("Drag, resize and crop what's in your bloom or sprig right here. As you drag, "
             "things snap to the edges and to each other; hold {key} to place freely.", key=_hold()) + " " + tr(
             # (tour refresh 2026-12-16) leaf quick bar, click again, Quick Layout, PRs 1911/1916/1917/1922
             "A picked sprig gets a bar to Fit, Fill, Center, Align, Lock or Crop it, and clicking again picks the one under it. "
             "Right-click the canvas, then Quick Layout, to put your camera and game in a common spot in one click."),
             _attr("center"), mode="build"),
        # (Petal inspector2, user 12-27) the leaf's own card first, then Place and Crop
        Stop(tr("Build"), tr("Its Card, Place and Crop"), tr("Pick a sprig and this side shows one card, its name on top: its "
             "device or file, its Filters (like a background remover or color fixes) and its settings, then Place and "
             "Crop for where it sits, its size and turn, and its crop.") + " " + tr(
             # (BUILD3-SPEC) with nothing picked, the open bloom's own card
             "With nothing picked, it shows the open bloom's card: Show on Live, Overlay, Link With, Transitions and "
             "Projector."),
             # (Lichen, 0.7 build 4: an empty side lit up) the first leaf is picked if none is
             _named("inspectorCard"), mode="build", prepare=_pick_a_leaf),
        Stop(tr("Build"), tr("Sprigs and plugins"), tr("The Sprigs card keeps the sprigs and groups you share, in folders. "
             "Change one once and every bloom using it changes too. Plugins are added here: the green + beside Blooms, then Plugin Sprig, makes one, like Alerts or a Goal "
             "Tracker, as its own sprig in the Plugins folder. Plugin Store gets more.") + " " + tr(
             # (tour refresh 2026-12-16) Add to Blooms, + Add > Plugin, PRs 1916/1922
             "Right-click a sprig, then Add To, then Pick Blooms…, to put it in many blooms at once.") + " " + tr(
             # (PRs 2553/2583, 2717/2735) one pop-up frame for every plugin: steps left, settings middle, Preview right
             "A plugin's settings open with its steps on the left, starting with Quick Start, and a Preview on the right."), _tabs_and_add, mode="build",
             # (Lichen, 0.7 build 1) Pip's card kept off the Sprigs list it talks about
             # (Lichen, 0.7 build 4) a long Plugin Sprig list was cut at the bottom of small windows: the + menu
             # alone, with Plugin Sprig ringed
             prepare=sprigs_tab, opens=_library_plus(True), ring=("Plugin Sprig",),
             work=_attr("library")),
        # (user 2026-12-20 "walk them into adding single sprigs, add leaves to them and add them to the nested scenes")
        Stop(tr("Build"), tr("Make a sprig"), tr("Try it: press the green + beside Blooms, then New Sprig, and call it "
             "something like My Camera. It's for things you'll use in many blooms, and with a few things in it, it's a "
             "group; Put It In, at the "
             "bottom, can put it in your blooms right away. Next lights up once it's made."), _tabs_and_add, mode="build", done=_sprig_made, prepare=sprigs_tab,
             opens=_library_plus(True), ring=("New Sprig…",)),
        Stop(tr("Build"), tr("Fill your sprig"), tr("Try it: your new sprig is open on the canvas. Right-click the canvas "
             "and add something to it, like your camera or a Text. Next lights up once something is in it."),
             _attr("center"), mode="build", done=_grew(_leaf_count, "sprig leaf"), work=_attr("center"),
             prepare=_into_newest_sprig,
             # (Dew, 0.7 build 6) no sprig made on Make a sprig (skipped): said, and no real sprig is opened
             can=_made_one, plain=tr("A sprig you make with New Sprig opens on the canvas. Right-click the canvas and "
                                     "add something to it, like your camera or a Text.")),
        Stop(tr("Build"), tr("Put it in your blooms"), tr("Try it: right-click your sprig in the Sprigs card, then Add To, then "
             "Pick Blooms…, and tick the bloom you made. The sprig now sits in that bloom next to the bloom's own group, "
             "in every bloom you ticked. Change it once and it changes in all of them. Next lights up once it's in, "
             "or right away if Put It In did it."),
             _attr("library"), mode="build", done=_newest_sprig_in_a_bloom, prepare=sprigs_tab,
             can=_made_one, plain=tr("Right-click a sprig in the Sprigs card, then Add To, then Pick Blooms…, and tick "
                                     "the blooms it goes in. Change it once and it changes in all of them."),
             plain_target=_sprigs_section),
        Stop(tr("Build"), tr("Add an audio file"), tr("Try it: pick your bloom in Blooms, then press the + beside Sound, "
             "under the canvas. Pick Audio File, press Choose a File and open a song or sound clip. It goes in Sound, not "
             "on the canvas, and plays while that bloom is on air. Next lights up once it's in."), _attr("sound_strips"),
             mode="build", done=_grew(_sound_files, "audio file"), prepare=blooms_tab),
        Stop(tr("Build"), tr("Sound"), tr("Every sound in this bloom, with its own level and mute. The gear opens its settings: "
             "filters, who hears it, and where it goes.") + " " + tr(
             # (tour 0.6.x) audio files in Sound, playlists, auto-play, PRs 2066/2077/2083/2148
             "An audio file's gear shows its picture with Play, Loop and Start Over When Shown. More has its playlist "
             "with Shuffle and Crossfade, and Plays In picks the blooms it starts with.") + " " + tr(
             # (PR 2660) the Sound card's look pick
             "Faders or Rows, in its bar, shows them as upright faders or as rows."), _attr("sound_strips"), mode="build", prepare=blooms_tab),
        Stop(tr("Build"), tr("Search"), tr("Find any command, bloom or setting here, or press {key}.", key=_key("Ctrl+K")),
             _attr("palette_button"), mode="build"),
        # (user 2026-12-20 "show how it looks on air and off air")
        Stop(tr("Live"), tr("On air and off air"), tr("Try it: you're on Live now. Click the bloom you made to put it on "
             "air. The canvas at the top is what viewers see; your sprig and what's in it are there now. In Build you "
             "change a bloom off air, and viewers only see it once Live puts it on air. Next lights up once it's on."),
             _attr("live_stage", "blooms_card"), mode="live", done=_newest_bloom_on_air,
             work=_attr("live_stage", "card")),
        # Settings
        Stop(tr("Settings"), tr("My Setup"), tr("The line on top says Ready to Stream, or what's still left, with "
             "Optimize Now beside it to check this {computer}.", computer=_computer()) + " " + tr(
             # (PR 2911) six cards you change right here; a card's head opens its page
             "Six cards hold your main settings: going live, canvas, recording, sound, look and connections. Change "
             "them right here, or press a card's title to open its whole page.") + " " + tr(
             # (PR 2762) Settings > Look > Holiday Effects, on by default; rests while live or recording
             "Holiday Effects, in Look, drifts snow, hearts and more behind the top bar by the calendar, and can wish you "
             "a happy birthday."),
             _settings_tab("My Setup"), settings="My Setup", work=_settings_page),
        Stop(tr("Settings"), tr("Performance"), tr("Optimize picks the settings that fit your {computer} and your upload. Preview "
             "while live and other ways to save your {computer2}'s work are here too.", computer=_computer(),
             computer2=_computer()) + (
             # (S3) Go Back a version, Windows installs only
             " " + tr("After an update, Settings › App › Updates has Go Back, to return to the version before.") if _on_windows() else ""),
             _settings_tab("Performance"), settings="Performance", work=_settings_page),
        Stop(tr("Settings"), tr("Going Live"), tr("Add each place you stream to, with its key or sign-in."),
             _settings_tab("Going Live"), settings="Going Live", work=_settings_page),
        Stop(tr("Settings"), tr("Canvas"), tr("Your canvas size and frame rate. 720p30 is lightest; 1080p60 needs a strong {computer}.",
             computer=_computer()),
             _settings_tab("Canvas"), settings="Canvas/Canvases", work=_settings_page),
        # (Bramble PR 3053, ACCOUNT-SPEC) the optional SprigCast account: only in a build with the account service
        *([Stop(tr("Settings"), tr("Account"), tr("Your SprigCast account is optional. Signed in, it keeps a backup of "
             "your setup, so Restore puts it back on a new {computer}.", computer=_computer()) + " " + tr(
             "Its round picture is at the right end of the top bar, and Privacy here says what's kept online."),
             _settings_tab("Account"), settings="Account", work=_settings_page)] if _accounts() else []),
        # The header's chip and menu
        Stop(tr("Menus"), tr("Gardens and paths"), tr("A garden is a whole setup: blooms, sounds and places. Keep one per show or "
             "game. A path is a set of places to stream to, like Weekdays or Events. Both are named up here; click to "
             "switch. Made a change you regret? Gardens › Restore Earlier Version puts back an earlier save."),
             _chip_or_menu(tr("Gardens"))),
        # (0.8 Tools menu, PRs 2265/2308/2401; Petal build 16 row 28) three groups; what's in each said once, the rest at its own stop; Lights its own line (PR 3305)
        Stop(tr("Menus"), tr("Tools"), tr("{where} Tools, in three groups. Set Up has Get Started and Garden Check, which holds the Stream Doctor. "
             "Chat & Viewers has Chat, Sprouts, Twitch Extension and Phone & Guests. Look & Sound has Brand Kit, "
             "with your colors, fonts and Seeds, then Lights, Sound, Voices and Plugins.", where=_menus_at())
             + " " + tr("The Plugin Store adds overlays and games, like Alerts, Instant Replay, Word Bloom and Critter "
                        "Catch: search it or browse, and click a card to see everything about it."), _menu(tr("Tools")),
             opens=_menu_button_list, path=("Tools",), ring=("Plugins",)),
        # (0.8) Sprouts, PRs 2220-2223/2308; its new page, PR 2888
        Stop(tr("Menus"), tr("Sprouts"), tr("Sprouts make things happen by themselves. When there's a reward, a !command, "
             "a gift or a hotkey, its steps run from top to bottom: sounds, pictures, sprigs that move and grow, even "
             "If / Else. Test tries it, and Ready-Made has some to start with.") + " " + tr(
             # (PR 2888) the new Sprouts page: My Values and History beside Sprouts
             "My Values keeps text, numbers and lists for your stream or each viewer, and History says what ran and "
             "why something didn't."), _menu(tr("Tools")),
             opens=_menu_button_list, path=("Tools",), ring=("Sprouts",)),
        # (0.8) Voices, PR 2401
        Stop(tr("Menus"), tr("Voices"), tr("Voices is a voice changer for your mic. Voice Store has the ready-made "
             "ones, Your Voices picks one, and Make a Voice builds your own.") + " " + tr(
             # (PR 2908) fourth page, off by default
             "Viewer Voices lets viewers change your voice from your Twitch extension, for Bits or free, for as long "
             "as you set.") + " " + tr(
             # (PR 2710) the mic picker and one on/off switch at the top right, in place of Turn Off
             "Its window has the mic it changes and an on/off switch at the top right."),
             _menu(tr("Tools")), opens=_menu_button_list, path=("Tools",), ring=("Voices",)),
        # (user 2026-12-25 "critters an intricate part of sprigcast") starters, partners and the critter games
        Stop(tr("Menus"), tr("Critters"), tr("Critters are all through SprigCast. Each viewer picks a starter critter "
             "with !starter or in your Twitch extension. It levels up as they chat and play, grows into new forms, "
             "and joins them in every game.") + " " + tr("Add Critter Catch from the Plugin Store and chat catches "
             "all 151. Then Open on its card in Tools › Plugins shows the critter out now, every viewer's catches and the "
             # (Lichen, 0.7 build 5, 1085 x 675: the card covered half the Plugins menu) the games' list left out
             "critter guide. Chat Walkers, Pond Cast and more games bring them in too."), _menu(tr("Tools")), opens=_menu_button_list, path=("Tools",),
             ring=("Plugins",)),  # (user 12-27 "the cards") Plugins is one row now: Critter Catch's Open is on its card
        # (build 5: PRs 2590/2612/2632/2638/2595) its own stop: the Critters card was too long at 1085x675
        Stop(tr("Menus"), tr("Battles and the shop"), tr(
             "Critter Battles, from the Plugin Store, puts two viewers' teams of three against each other: !battle @name, then !accept, and "
             "!team picks yours. !baskets shows what a viewer carries and the shop, and !heal patches up their "
             "partner.") + " " + tr(
             # (build 5: PR 2595) viewers play from the phone app
             "Viewers play from your Twitch extension too, and from the SprigCast phone app once Let Viewers Play From "
             "the SprigCast App is on in Tools › Twitch Extension."), _menu(tr("Tools")), opens=_menu_button_list,
             path=("Tools",), ring=("Twitch Extension",)),
        # (user 2026-12-20 "the different areas of audio split, chat bot, timed messages and rewards")
        Stop(tr("Menus"), tr("Rewards"), tr("{where} Tools › Chat › Rewards opens the Chat window on Rewards: your channel "
             "point rewards on Twitch and Kick, made in SprigCast. Your rewards are listed in folders, and other apps' "
             "rewards are grayed. The one "
             "you pick is set up beside them: its name, cost, cooldown and the blooms it shows in, with viewers' card "
             "as you type. Plugins then pick a reward from a list.", where=_menus_at()),
             _menu(tr("Tools")), opens=_menu_button_list, path=("Tools", "Chat"), ring=("Rewards…",)),
        Stop(tr("Menus"), tr("Make a reward"), tr("Your turn. Press the green + at the top of the list to make a "
             "reward. Give it a name, like Hydrate, and a cost, pick the blooms it shows in, then press Apply. It's on "
             "your channel right away."),
             _tool_button("Make a new reward"), inside="rewards", work=_tool_part("main"), done=_grew(_own_rewards, "rewards"),
             can=_can_reward, plain=tr("Once you sign in to Twitch (Settings › Going Live › Destinations), or turn on Kick Rewards, the "
             "green + at the top of Rewards' list makes a reward: give it a name, like Hydrate, and a cost, pick the "
             "blooms it shows in, then press Apply. It's on your channel right away.")),
        Stop(tr("Menus"), tr("Chat Bot"), tr("{where} Tools › Chat › Chat Bot opens the same Chat window, a list of pages on "
             "its left. Start: Setup, with the bot account it answers as, and Messages, its hellos and thank-yous. "
             "Chat Bot: Commands, Timed Actions and Sap, for live numbers like your rank in a reply. AI: your own AI's "
             "replies, a chat summary and what it remembers. Viewers: Points & Games, Levels, Walk-Ons & Quotes and "
             "Rewards. Safety: Auto Mod and Ignore & Unfollows.", where=_menus_at()) + " " + tr(
             "The Chat Bot runs on your {computer} with no account.", computer=_computer()),
             _menu(tr("Tools")), opens=_menu_button_list, path=("Tools", "Chat"), ring=("Chat Bot…",)),
        Stop(tr("Menus"), tr("Make a command"), tr("Your turn. Press the green + to add a command. Type its name, "
             "like !discord, and its reply, like Join us at discord.gg/yours, then press Apply. Under it you pick who can "
             "use it and how long it waits between uses, and Test Chat tries it without sending anything."),
             _tool_button("Add a command"), inside="chat_bot/commands", work=_tool_part("editor"), done=_grew(_commands_made, "commands"),
             can=_can_chat_bot, plain=tr("In Chat Bot's Commands tab, the green + adds a command: type its name, "
             "like !discord, and its reply, then press Apply.")),
        Stop(tr("Menus"), tr("Timed messages"), tr("Chat Bot's Timed Actions tab sends messages while you're live, like "
             "a Discord link every 15 minutes. Each one picks its places and can wait until chat has said enough lines. "
             "They pause on breaks if you like. Messages, at the top of the list, has the first-time hello for new "
             "chatters and thank-yous for follows, subs and raids."), _menu(tr("Tools")), opens=_menu_button_list, path=("Tools", "Chat"),
             ring=("Chat Bot…",)),
        Stop(tr("Menus"), tr("Add a timed message"), tr("Your turn. Press the green + beside Messages, type a line "
             "like Follow so you never miss a stream!, and press Enter. Tick the places it goes to. When They Send, "
             "on the same tab, sets how often they go out and how busy chat must be first."),
             _tool_button("Add a message"), inside="chat_bot/timed", work=_timed_work, done=_grew(_timed_written, "timed"),
             can=_can_chat_bot, plain=tr("On Chat Bot's Timed Actions tab, the green + beside Messages adds a "
             "message: type the line and tick the places it goes to.")),
        Stop(tr("Menus"), tr("Sound"), tr("{where} Tools has Sound, for everything you hear: your mic and desktop sound, "
             "App Split, the loudness meter, ducking and tracks. Changes save by themselves.", where=_menus_at()),
             _menu(tr("Tools")), opens=_menu_button_list, path=("Tools",), ring=("Sound",)),
        Stop(tr("Menus"), tr("Mic and desktop sound"), tr("Pick your mic and the sounds SprigCast hears.") + (
             # (Rowan 2026-12-09) ASIO (PR 1555), Windows only: an audio interface's own driver
             " " + tr("Musicians: your audio interface's ASIO inputs are in the mic list, for the lowest delay.")
             if _on_windows() else ""),
             _mic_rows, inside="sound/devices"),
        Stop(tr("Menus"), tr("App Split"), tr("Turn App Split on at the top. It has four channels, Music, SFX, TTS and "
             "Voice: the + on each puts an app in it, like Spotify in Music or Discord in Voice. Each channel picks "
             "Stream, Me or Both, and has a Stream slider and a Me slider for your headphones, linked or apart. Playing "
             "an instrument? Low Delay lets you hear it with almost no wait. No extra drivers needed."),
             _split_top, inside="sound/split"),
        Stop(tr("Menus"), tr("Put an app in a channel"), tr("Your turn. Press the + on Music and pick an app that "
             "plays music, like Spotify or your browser. It's now in Music: pick Stream, Both or Me, and move the "
             "Me slider to set how loud you hear it."),
             _first_strip, inside="sound/split", done=_grew(_split_apps, "split apps")),
        Stop(tr("Menus"), tr("Help"), tr("{where} Help has shortcuts, help on Discord, reporting a problem, and this tour "
             "again.", where=_menus_at())
             # (A3) Help > Search Help
             + " " + tr("Search Help (F1) finds any help page as you type, even offline, and Go There opens what it talks about."),
             _menu(tr("Help")),
             opens=_menu_button_list, path=("Help",), ring=("Take the tour with Pip",)),
        # (PR 3280, Petal) the last step lights the top bar's tour button, or Help where it's hidden
        Stop(tr("Done"), tr("You're all set!"), tr("That's the tour. Press Go live when you're ready. Come back any time "
             "here, or from Help › Take the tour with Pip. No mouse? Tab moves between buttons and rows, and Enter or "
             "Space presses them."),
             _tour_button, pip="pip-live"),
    ]


class _Shade(QWidget):
    """The dimmed window with the spot cut out and ringed in green. On a try-it stop clicks go through it; on the
    others only the lit spot takes clicks (Lichen, 0.7 build 4: a click on the dimmed window switched its tab).

    Drawn once per stop into a picture: the canvases under it repaint at their frame rate, and each repaint
    repaints this too, so that's one copy of the picture, not the shape worked out again (light PCs)."""

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hole: QRect | None = None
        self.more: list[QRect] = []  # other spots lit up with it (the button a shown menu opens from)
        self._picture: QPixmap | None = None
        self._made_for = None
        self.light = False  # a try-it stop: dimmed less

    def take_clicks(self, holes: list[QRect]) -> None:
        """A try-it stop (light): every click goes through. Otherwise the shade keeps them, but for `holes`."""
        from PySide6.QtGui import QRegion

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, self.light)
        if self.light:
            self.clearMask()
            return
        region = QRegion(self.rect())
        for hole in holes:
            region = region.subtracted(QRegion(hole.adjusted(3, 3, -3, -3)))  # the green ring stays drawn
        self.setMask(region)

    def _make(self) -> QPixmap:
        ratio = self.devicePixelRatioF()
        key = (self.size(), self.hole, tuple(self.more), ratio, self.light)
        if self._picture is None or self._made_for != key:
            picture = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
            picture.setDevicePixelRatio(ratio)
            picture.fill(Qt.GlobalColor.transparent)
            p = QPainter(picture)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            shade = QPainterPath()
            shade.addRect(QRectF(self.rect()))
            holes = [h for h in (self.hole, *self.more) if h is not None]
            for spot in holes:
                hole = QPainterPath()
                hole.addRoundedRect(QRectF(spot), 16, 16)
                shade = shade.subtracted(hole)
            colour = QColor(theme.PANEL)
            colour.setAlpha(TRY_SHADE_ALPHA if self.light else SHADE_ALPHA)
            p.fillPath(shade, colour)
            p.setPen(QPen(QColor(theme.ACCENT), 3))
            for spot in holes:
                p.drawRoundedRect(QRectF(spot), 16, 16)
            p.end()
            self._picture, self._made_for = picture, key
        return self._picture

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        rect = event.rect()
        p.drawPixmap(rect, self._make(), self._source(rect))  # only the part that's repainted
        p.end()

    def _source(self, rect: QRect) -> QRect:
        ratio = self.devicePixelRatioF()
        return QRect(round(rect.x() * ratio), round(rect.y() * ratio), round(rect.width() * ratio),
                     round(rect.height() * ratio))


class _Progress(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(6)
        self.part = 0.0

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.RAISED_HOVER))
        p.drawRoundedRect(QRectF(self.rect()), 3, 3)
        if self.part > 0:
            p.setBrush(QColor(theme.ACCENT))
            p.drawRoundedRect(QRectF(0, 0, self.width() * self.part, self.height()), 3, 3)
        p.end()


class _Keys(QObject):
    """(Dew, 0.7 build 6: Enter and the right arrow did nothing on the last card) the card's keys wherever the
    focus is, while the tour runs: Right is Next, Left is Back, and Enter or Space presses the card button in
    focus, else Next. A key typed in a box (a name, a search) or meant for a button or list outside the card is
    left alone."""

    def __init__(self, tour: "Tour"):
        super().__init__(tour)
        self.tour = tour

    def _risky(self) -> tuple:
        """Buttons a stray key must never press during the tour: Go live and Record."""
        side = getattr(self.tour.window, "live_side", None)
        return tuple(b for b in (getattr(side, "live", None), getattr(side, "record", None)) if b is not None)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() != QEvent.Type.KeyPress:
            return False
        card = self.tour.card
        if card is None or not card.isVisible() or event.modifiers() not in (
                Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier):
            return False
        from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSpinBox, QApplication,
                                       QComboBox, QLineEdit, QPlainTextEdit, QTextEdit)

        if QApplication.activePopupWidget() is not None or QApplication.activeModalWidget() not in (
                None, self.tour.host, self.tour._settings):
            return False  # a menu or a pop-up of the app's own is open: its keys
        focus = QApplication.focusWidget()
        in_card = focus is not None and (focus is card or card.isAncestorOf(focus))
        typing = isinstance(focus, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)) or (
            isinstance(focus, QComboBox) and focus.isEditable())
        if typing and not in_card:
            return False
        key = event.key()
        if key == Qt.Key.Key_Escape:  # (Dew, build 18) Esc leaves the tour, as it does a pop-up
            log.info("tour: Esc")
            self.tour.end()
            return True
        from PySide6.QtWidgets import QAbstractSlider

        if (key in (Qt.Key.Key_Right, Qt.Key.Key_Left) and not in_card
                and isinstance(focus, (QAbstractItemView, QAbstractSlider, QComboBox))):
            return False  # the arrows open a list's row or move a slider there
        if key == Qt.Key.Key_Right and card.next.isVisible() and card.next.isEnabled():
            card.next.click()
        elif key == Qt.Key.Key_Left and card.back.isVisible():
            card.back.click()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if in_card and isinstance(focus, QAbstractButton):
                if not focus.isEnabled():
                    return True
                focus.click()
            elif focus is not None and focus in self._risky():
                # (Dew, build 18) a stray Enter on the lit Go live or Record never starts them: it's Next
                if card.next.isEnabled():
                    card.next.click()
            elif focus is not None and not in_card and isinstance(focus, (QAbstractButton, QAbstractItemView)):
                return False  # Enter or Space on the app's own button or list
            elif card.next.isEnabled():
                card.next.click()
            else:
                return False
        else:
            return False
        return True


class _Card(QFrame):
    """Pip, where this is, the stop's title and words, how far along, and the buttons."""

    def __init__(self, host: QWidget, tour: Tour):
        super().__init__(host)
        from sprigcast.app.empty import ArtPicture

        self.setObjectName("tourCard")
        self.setFixedWidth(CARD_W)
        self.setStyleSheet(f"#tourCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                           " border-radius: 24px; }")
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(16)
        self.pip = ArtPicture("pip-idle", 64, height=90)
        top.addWidget(self.pip, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(4)
        self.where = QLabel()
        # (V1 pass, user 2026-12-03) nothing faded: the area in the label colour, the title heavy, words bright
        self.where.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px; font-weight: 800; background: transparent;")
        self.title = QLabel()
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 20px; font-weight: 900;"
                                 " background: transparent;")
        self.title.setWordWrap(True)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setStyleSheet(pop_look.BODY)
        for label in (self.where, self.title, self.text):
            words.addWidget(label)
        top.addLayout(words, 1)
        root.addLayout(top)
        self.progress = _Progress()
        root.addWidget(self.progress)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.end = QPushButton(tt("End tour"))
        self.end.setStyleSheet(pop_look.CLOSE_PILL)  # the way out: slate, as every Cancel
        self.back = QPushButton(tt("Back"))
        self.skip = QPushButton(tt("Skip"))
        for quiet in (self.back, self.skip):
            quiet.setStyleSheet(pop_look.PLAIN_PILL)
        self.full = QPushButton(tt("Full Tour"))  # the short tour's last card: quiet, beside the green Done
        self.full.setStyleSheet(pop_look.PLAIN_PILL)
        self.full.hide()
        self.next = QPushButton(tt("Next"))
        self.next.setStyleSheet(pop_look.GO_PILL + f"QPushButton:disabled {{ background: transparent; color: {theme.LABEL};"
                                f" border: 1px solid {theme.EDGE_STRONG}; }}")
        for button in (self.end, self.back, self.skip, self.full, self.next):
            # their own width, never squeezed: try-it stops show all four and "End Tour" came out "d To" (2026-12-08)
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
        row.addWidget(self.end)
        row.addStretch(1)
        row.addWidget(self.back)
        row.addWidget(self.skip)
        row.addWidget(self.full)
        row.addWidget(self.next)
        root.addLayout(row)
        self.end.clicked.connect(tour.end)
        self.back.clicked.connect(tour.back)
        self.skip.clicked.connect(tour.forward)
        self.next.clicked.connect(tour.forward)
        self.full.clicked.connect(tour.full_tour)
        self._short = tour.short
        self.dragged = False  # moved by hand on this stop: left where it was put
        self._grab: QPoint | None = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip(tr("Drag Pip's card if it's in the way"))

    # (user 2026-12-20 "make sure pip does not block anything") the card can be dragged out of the way
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._grab = event.globalPosition().toPoint() - self.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._grab is None:
            return super().mouseMoveEvent(event)
        at = event.globalPosition().toPoint() - self._grab
        room = (self.screen().availableGeometry() if self.isWindow()
                else self.parentWidget().rect() if self.parentWidget() is not None else None)
        if room is not None:
            at = QPoint(max(room.left(), min(at.x(), room.right() - self.width())),
                        max(room.top(), min(at.y(), room.bottom() - self.height())))
        self.move(at)
        self.dragged = True
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._grab is not None:
            self._grab = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def float_beside(self, host: QWidget) -> None:
        """Its own little window beside `host`, so nothing in a Tools window is under it."""
        if not self.isWindow():
            self.setParent(host, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                           | Qt.WindowType.NoDropShadowWindowHint)
            # (user 2026-12-20 "not that black") no see-through window: some systems fill those black, card and
            # all. The window is the card's own panel green, cut round by its mask
            self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.resizeEvent(QResizeEvent(self.size(), self.size()))

    def dock(self, host: QWidget) -> None:
        """Back inside `host`, as a part of it."""
        if self.isWindow():
            self.setParent(host, Qt.WindowType.Widget)
            self.clearMask()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.isWindow():  # its own window: cut to its rounded shape, so no square corners show where a system
            # draws see-through windows black (no compositor)
            from PySide6.QtGui import QRegion

            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), 24, 24)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def show_stop(self, stop: Stop, number: int, total: int, ready: bool) -> None:
        self.pip.set_art(stop.pip)
        last = number == total
        self.where.setText(("" if last else tr("{value}  ·  {number} OF {value2}", value=stop.area.upper(), number=number, value2=total - 1)))
        self.where.setVisible(not last)
        self.title.setText(tt(stop.title))
        self.text.setText(tr(stop.text))
        self.progress.part = number / total
        self.progress.update()
        self.back.setVisible(number > 1 and not last)
        self.skip.setVisible(stop.done is not None and not ready)
        self.end.setVisible(not last)
        self.full.setVisible(last and self._short)
        self.next.setText((tr("Done") if last else tr("Next")))
        self.next.setEnabled(ready)
        if stop is not getattr(self, "_shown_stop", None):  # a new stop: placed afresh
            self.dragged = False
            self._shown_stop = stop
            if stop.done is None:  # (Dew, 0.7 build 5) keys work at once on a stop with nothing to do in the app
                QTimer.singleShot(0, self, self._take_keys)
        self.fit()

    def _take_keys(self) -> None:
        if self.isVisible() and self.next.isEnabled():
            self.next.setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        """(Dew, 0.7 build 5: arrows and Enter did nothing) with the card's buttons in focus: Enter or Return
        presses the one in focus, Right is Next and Left is Back. The buttons keep autoDefault off, so Enter in a
        Settings field never presses them."""
        key = event.key()
        focused = self.focusWidget()
        buttons = (self.end, self.back, self.skip, self.full, self.next)
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and focused in buttons and focused.isEnabled():
            focused.click()
        elif key == Qt.Key.Key_Right and self.next.isVisible() and self.next.isEnabled():
            self.next.click()
        elif key == Qt.Key.Key_Left and self.back.isVisible():
            self.back.click()
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def fit(self, width: int = CARD_W) -> None:
        """As tall as its words wrap to at its width: adjustSize() went by a width it didn't have, and a stop's
        last line was cut off (Your phone, 2026-11-26). width: narrower beside a tall open menu (_place)."""
        width = max(self.least_width(), min(CARD_W, width))
        self.setFixedWidth(width)
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        self.adjustSize()
        layout = self.layout()
        height = self.height()
        if layout is not None and layout.hasHeightForWidth():
            height = max(height, layout.totalHeightForWidth(width))
        # (Dew, 0.7 build 6, Windows: "Unable to set geometry 500x246", the window took 302) the height is set as
        # its own least and most too: a card in its own window otherwise keeps the least height its words need at
        # their narrowest, and Windows refuses the smaller size
        self.setFixedHeight(height)

    def least_width(self) -> int:
        """The narrowest it gets: its shown buttons side by side, never squeezed, with Pip and room for words."""
        margins = self.layout().contentsMargins()
        buttons = [b for b in (self.end, self.back, self.skip, self.next) if not b.isHidden()]
        row = sum(b.sizeHint().width() for b in buttons) + 8 * max(0, len(buttons) - 1) + 24
        return max(380, row + margins.left() + margins.right())


class Tour(QObject):
    """One run of the tour over `window` (the main window). start() shows the first stop; it ends itself."""

    def __init__(self, window, stop_list: list[Stop] | None = None, short: bool = False):
        super().__init__(window)
        self.window = window
        self.short = short
        self.stops = stop_list if stop_list is not None else (short_stops() if short else stops())
        self._asked = list(self.stops)  # each stop as written: a try stop said plainly (can) comes back from here
        self.at = -1
        self.at_start: dict[str, int] = {}
        self.host: QWidget | None = None
        self.shade: _Shade | None = None
        self.card: _Card | None = None
        self.opened: list[QLabel] = []  # a menu stop's pictures of the open menus (_open_menus)
        self._rows: list[QRect | None] = []
        self._menu_scale: float | None = None  # how much smaller the menu pictures are drawn (_fit_menus)
        self._full_rows: list[QRect | None] | None = None
        self._full_pictures: list[QPixmap] = []  # the menu pictures at their own size
        self._opens: Opens | None = None
        self._watching = False  # the app's clicks looked at (drawn menus showing)
        self._settings = None
        self._tool = None  # the Tools window a stop is said inside (Stop.inside)
        self._check = QTimer(self)
        self._check.setInterval(CHECK_MS)
        self._check.timeout.connect(self._look)
        self._keys = _Keys(self)

    # Moving along --------------------------------------------------------------------------------

    def start(self) -> None:
        # (Dew, 0.7 build 6: "of 47" on the cards, 48 in the log) the end card has no number
        log.info("tour: %s tour started (%d stops and the end card)", self._which(), len(self.stops) - 1)
        self.at = -1
        # (Dew, build 18) started in Build, End Tour puts you back there; the last card leaves you on Live to go live
        self._start_mode = getattr(self.window, "mode", None)
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self._keys)
        self.forward()

    def _which(self) -> str:
        return "short" if self.short else "full"

    def full_tour(self) -> None:
        """The short tour's last card: Full Tour starts the whole one."""
        window = self.window
        log.info("tour: Full Tour pressed at the end of the short tour")
        self.end(finished=True)
        QTimer.singleShot(0, window, lambda: start(window, full=True))

    def forward(self) -> None:
        if self.at + 1 >= len(self.stops):
            self.end(finished=True)
            return
        self._go(self.at + 1)

    def back(self) -> None:
        if self.at > 0:
            self._go(self.at - 1)

    def end(self, finished: bool = False) -> None:
        if self.at < 0 and self.card is None:
            return
        log.info("tour: %s tour %s at stop %d of %d (%s)", self._which(), "finished" if finished else "ended",
                 self.at + 1, len(self.stops), self.stops[self.at].title if 0 <= self.at < len(self.stops) else "-")
        self._check.stop()
        self._leave_settings()
        self._leave_tool()
        self._let_go()
        self.at = -1
        start = getattr(self, "_start_mode", None)
        if not finished and start is not None and getattr(self.window, "mode", None) != start:
            try:
                self.window._set_mode(start)
            except Exception:  # noqa: BLE001 (a window already closing)
                log.debug("tour: couldn't go back to %s", start, exc_info=True)
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self._keys)
        self.deleteLater()

    def _as_said(self, stop: Stop) -> Stop:
        """A try stop whose thing isn't there here (no Twitch or Kick sign-in for Rewards, no Chat Bot): said, not
        done (user 2026-12-20 "pip will just explain and not do an hands on")."""
        if stop.done is None or stop.can is None:
            return stop
        try:
            can = stop.can(self)
        except Exception:  # noqa: BLE001 (can't tell: explained, nothing waits)
            log.debug("tour: couldn't tell if %s can be tried", stop.title, exc_info=True)
            can = False
        if can:
            return stop
        from dataclasses import replace

        return replace(stop, text=stop.plain or stop.text, done=None, inside=None, target=stop.plain_target, can=None)

    def _go(self, index: int) -> None:
        self.at = index
        stop = self.stops[index] = self._as_said(self._asked[index] if index < len(self._asked) else self.stops[index])
        if stop.mode is not None and getattr(self.window, "mode", None) != stop.mode:
            self.window._set_mode(stop.mode)
        if stop.prepare is not None:
            try:
                stop.prepare(self)
            except Exception:  # noqa: BLE001 (a part that isn't there: the stop is still said)
                log.debug("tour: couldn't set up %s", stop.title, exc_info=True)
        if stop.settings is not None:
            self._leave_tool()
            self._in_settings(stop)
        elif stop.inside is not None:
            self._leave_settings()
            self._in_tool(stop)
        else:
            self._leave_settings()
            self._leave_tool()
            self._show(stop)

    def _show(self, stop: Stop) -> None:
        """Put the shade and card on the window this stop is about, then light up its spot."""
        host = (self.settings_window() if stop.settings is not None
                else self.tool_window() if stop.inside is not None else self.window)
        if host is None:
            host = self.window
        self._host(host)
        if stop.done is not None:
            self.at_start[stop.done.key] = stop.done.count(self)
            self._check.start()
        else:
            self._check.stop()
        self.card.show_stop(stop, self.at + 1, len(self.stops), ready=stop.done is None)
        self._open_menus(stop)
        self._place()
        QTimer.singleShot(0, self, self._place)  # again once a mode switch has laid the window out
        if host is not self.window:
            QTimer.singleShot(300, self, self._place)  # Settings fills its page in just after it shows

    def _look(self) -> None:
        stop = self.stops[self.at] if 0 <= self.at < len(self.stops) else None
        if stop is None or stop.done is None or self.card is None:
            self._check.stop()
            return
        if stop.done(self):
            self._check.stop()
            log.info("tour: %s done", stop.title)
            self.card.show_stop(stop, self.at + 1, len(self.stops), ready=True)
            self._place()

    # Settings stops -------------------------------------------------------------------------------

    def settings_window(self):
        if self._settings is not None:
            try:
                if self._settings.isVisible():
                    return self._settings
            except RuntimeError:  # closed and deleted
                pass
            self._settings = None
        from PySide6.QtWidgets import QApplication

        from sprigcast.app.settings_window import SettingsWindow

        self._settings = next((w for w in QApplication.topLevelWidgets() if isinstance(w, SettingsWindow)
                               and w.isVisible() and not w.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)), None)
        return self._settings

    def _in_settings(self, stop: Stop) -> None:
        settings = self.settings_window()
        if settings is not None:
            settings.open_tab(stop.settings)
            self._show(stop)
            return
        # Settings waits for itself (modal): opened a tick later, and the stop shown once it's up
        self._let_go()
        QTimer.singleShot(0, self.window, lambda: self.window._open_settings(stop.settings))
        QTimer.singleShot(150, self, lambda: self._when_settings_up(stop, 20))

    def _when_settings_up(self, stop: Stop, tries: int) -> None:
        if self.at < 0 or self.stops[self.at] is not stop:
            return
        if self.settings_window() is not None:
            self._show(stop)
        elif tries > 0:
            QTimer.singleShot(150, self, lambda: self._when_settings_up(stop, tries - 1))
        else:  # it didn't open (busy, say): said over the main window
            self._show(Stop(tr(stop.area), tr(stop.title), tr(stop.text), _attr("settings_button"), pip=stop.pip))

    def _leave_settings(self) -> None:
        settings = self.settings_window()
        if settings is not None:
            if self.host is settings:
                self._let_go()
            settings.reject()
            self._settings = None

    # Tools window stops (Chat Bot, Rewards, Sound) ------------------------------------------------

    def tool_window(self, kind: str | None = None):
        """The Tools window open for this stop (or of `kind`), if it's up."""
        if kind is None:
            stop = self.stops[self.at] if 0 <= self.at < len(self.stops) else None
            kind = (stop.inside or "").partition("/")[0] if stop is not None else ""
        if kind not in TOOL_WINDOWS:
            return None
        module, name, _opener = TOOL_WINDOWS[kind]
        if self._tool is not None:
            try:
                if self._tool.isVisible() and type(self._tool).__name__ == name:
                    return self._tool
            except RuntimeError:  # closed and deleted
                self._tool = None
        import importlib

        from PySide6.QtWidgets import QApplication

        cls = getattr(importlib.import_module(module), name)
        found = next((w for w in QApplication.topLevelWidgets() if isinstance(w, cls) and w.isVisible()
                      and not w.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)), None)
        if found is not None:
            self._tool = found
        return found

    def _turn_to(self, tool, page: str) -> None:
        """Chat Bot on the stop's tab (Commands, Timed Actions), Sound on its page."""
        from sprigcast.app.rail_window import RailWindow

        if isinstance(tool, RailWindow):
            if page:
                tool.open_page(page)
            return
        if not page or not hasattr(tool, "show_page"):
            return
        from sprigcast.app.chat_bot_window import PAGES

        keys = [key for key, _words in PAGES]
        if page in keys:
            tool.show_page(keys.index(page))

    def _in_tool(self, stop: Stop) -> None:
        kind, _, page = stop.inside.partition("/")
        tool = self.tool_window(kind)
        if tool is not None:
            self._turn_to(tool, page)
            self._show(stop)
            return
        self._leave_tool()  # another Tools window: closed first (they're modal)
        self._let_go()
        opener = getattr(self.window, TOOL_WINDOWS[kind][2], None)
        if opener is None:
            self._show(Stop(stop.area, stop.title, stop.text, pip=stop.pip, done=stop.done))
            return
        # modal: opened a tick later, and the stop shown once it's up
        QTimer.singleShot(0, self.window, (lambda: opener(page)) if page else opener)
        QTimer.singleShot(150, self, lambda: self._when_tool_up(stop, 20))

    def _when_tool_up(self, stop: Stop, tries: int) -> None:
        if self.at < 0 or self.stops[self.at] is not stop:
            return
        kind, _, page = stop.inside.partition("/")
        tool = self.tool_window(kind)
        if tool is not None:
            self._turn_to(tool, page)
            self._show(stop)
        elif tries > 0:
            QTimer.singleShot(150, self, lambda: self._when_tool_up(stop, tries - 1))
        else:  # it didn't open: said over the main window
            self._show(Stop(stop.area, stop.title, stop.text, pip=stop.pip))

    def _leave_tool(self) -> None:
        tool = self._tool
        self._tool = None
        if tool is None:
            return
        try:
            if not tool.isVisible():
                return
        except RuntimeError:
            return
        if self.host is tool:
            self._let_go()
        tool.reject()

    # Drawing --------------------------------------------------------------------------------------

    def _host(self, host: QWidget) -> None:
        if self.host is host and self.card is not None:
            return
        self._let_go()
        self.host = host
        host.installEventFilter(self)
        self.shade = _Shade(host)
        self.card = _Card(host, self)

    def _let_go(self) -> None:
        if self.host is not None:
            try:
                self.host.removeEventFilter(self)
            except RuntimeError:
                pass
        for widget in (self.shade, self.card, *self.opened):
            if widget is not None:
                try:
                    widget.hide()
                    widget.deleteLater()
                except RuntimeError:
                    pass
        self.host = self.shade = self.card = None
        self.opened = []
        self._watch_clicks(False)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.MouseButtonPress and self.opened and isinstance(watched, QWidget):
            # (Lichen, 0.7 build 4) a click anywhere but Pip's card (a real menu opening, a tab switch) takes the
            # drawn menus away, so they never stay over something else
            if watched is not self.shade and (self.card is None or (watched is not self.card
                                                                  and not self.card.isAncestorOf(watched))):
                QTimer.singleShot(0, self, self._drop_menus)
        if watched is self.host and event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Move):
            QTimer.singleShot(0, self, self._place)
        elif watched is self.host and watched is self._tool and event.type() == QEvent.Type.Hide:
            QTimer.singleShot(0, self, self._tool_closed)  # closed by hand: the card comes back to the window
        return False

    def _drop_menus(self) -> None:
        if not self.opened:
            return
        self._watch_clicks(False)
        for label in self.opened:
            label.hide()
            label.deleteLater()
        self.opened, self._rows, self._opens = [], [], None
        self._full_pictures = []
        self._place()

    def _watch_clicks(self, on: bool) -> None:
        """Clicks anywhere are looked at only while drawn menus show (one filter, gone with them)."""
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None or on == self._watching:
            return
        self._watching = on
        if on:
            app.installEventFilter(self)
        else:
            app.removeEventFilter(self)

    def _tool_closed(self) -> None:
        if self.at < 0 or self.host is None or self.host is not self._tool:
            return
        self._let_go()
        self._tool = None
        self._show(self.stops[self.at])

    def _open_menus(self, stop: Stop) -> None:
        """A stop with `opens`: its menus as pictures where they'd open, the way there ringed."""
        for label in self.opened:
            label.hide()
            label.deleteLater()
        self.opened, self._rows, self._opens = [], [], None
        self._menu_scale, self._full_rows, self._full_pictures = None, None, []
        self._watch_clicks(False)
        if stop.opens is None or self.host is not self.window:
            return
        opens = None
        try:
            opens = stop.opens(self)
            pictures = _menu_path(opens, stop.path, stop.ring) if opens is not None else []
        except Exception:  # noqa: BLE001 (the plain spot is lit up instead)
            log.debug("tour: no menu pictures for %s", stop.title, exc_info=True)
            pictures = []
        finally:
            if opens is not None and opens.owned:
                opens.menu.deleteLater()
        if not pictures:
            return
        for picture, row in pictures:
            label = QLabel(self.host)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            label.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            label.setStyleSheet("background: transparent;")
            label.setPixmap(picture)
            label.resize(picture.deviceIndependentSize().toSize())
            self._full_pictures.append(picture)
            self.opened.append(label)
            self._rows.append(row)
        self._opens = opens
        self._watch_clicks(True)

    def _place_menus(self) -> QRect | None:
        """Lay the menu pictures out as the real menus open: the first under its button, each next one beside
        the row that opens it, all inside the window. Returns the last menu's place (the one being shown)."""
        if not self.opened or self._opens is None:
            return None
        button, area = self._opens.button, self._room()
        if button is None:  # the Mac's menu bar is above the window: the menu hangs from the window's top left
            corner = QPoint(area.left() + 16, area.top() - 6)
        else:
            corner = button.mapTo(self.host, button.rect().bottomRight() if self._opens.left
                                  else button.rect().bottomLeft())
        self._fit_menus(area, corner.x())
        first = self.opened[0]
        x = corner.x() - first.width() if self._opens.left else corner.x()
        y = corner.y() + 6
        for at, label in enumerate(self.opened):
            if at:
                before, row = self.opened[at - 1], self._rows[at - 1]
                gap = PAD + 4  # clear of the ring around the one before
                x = before.x() - label.width() - gap if self._opens.left else before.x() + before.width() + gap
                y = before.y() + row.top() - 6
            x = max(area.left(), min(x, area.right() - label.width()))
            y = max(area.top(), min(y, area.bottom() - label.height()))
            label.move(x, y)
        return self.opened[-1].geometry()

    def _room(self) -> QRect:
        """Where menu pictures can go: the window, but only the part on its screen (Lichen, 0.7 build 4: a
        maximised window ran under the panel at the bottom and the Tools menu's last row was cut)."""
        area = self.host.rect()
        screen = self.host.screen()
        if screen is not None:
            seen = screen.availableGeometry()
            on_screen = QRect(self.host.mapFromGlobal(seen.topLeft()), seen.size())
            if on_screen.intersects(area):
                area = area.intersected(on_screen)
        return area.adjusted(8, 8, -8, -8)

    def _fit_menus(self, area: QRect, start: int) -> None:
        """(Lichen, 0.7 test build 3 at 1085 x 675: the Plugin Sprig list ran off the bottom and Pip's card sat on
        it) menu pictures that leave no room for the card beside them, or are taller than the window, are drawn
        smaller, all by one amount, so the list shows whole and the card stays clear of it."""
        fulls = list(self._full_pictures)
        if not fulls or len(fulls) != len(self.opened):
            return
        sizes = [p.deviceIndependentSize() for p in fulls]
        wide = sum(s.width() for s in sizes) + (PAD + 4) * (len(sizes) - 1)
        tall = max(s.height() for s in sizes)
        card = self.card.least_width() + 32 if self.card is not None else 0
        # the menus open from `start` towards the right (or left): the card needs its width on one side of them
        if self._opens.left:
            side = max(start - area.left() - wide, area.right() - start)  # (left of them, or right of the button)
            fit_w = (start - area.left() - card) / wide if side < card and wide else 1.0
        else:
            side = max(area.right() - start - wide, start - area.left())
            fit_w = (area.right() - start - card) / wide if side < card and wide else 1.0
        scale = min(1.0, fit_w, area.height() / tall if tall else 1.0)
        scale = max(0.6, scale)  # smaller than this can't be read: the card then sits where it's least in the way
        if abs(scale - (self._menu_scale or 1.0)) < 0.01:
            return
        self._menu_scale = scale
        for label, picture, size, row in zip(self.opened, fulls, sizes, [*self._rows]):
            shown = picture if scale >= 0.999 else picture.scaled(
                round(picture.width() * scale), round(picture.height() * scale),
                Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            shown.setDevicePixelRatio(picture.devicePixelRatio())
            label.setPixmap(shown)
            label.resize(round(size.width() * scale), round(size.height() * scale))
        if self._full_rows is None:
            self._full_rows = list(self._rows)
        full_rows = self._full_rows
        self._rows = [None if r is None else QRect(round(r.x() * scale), round(r.y() * scale),
                                                   round(r.width() * scale), round(r.height() * scale))
                      for r in full_rows]

    def _spot(self) -> QRect | None:
        """The lit-up spot: the last open menu on a stop that shows menus, else the stop's own part."""
        opened = self._place_menus()
        if opened is not None:
            return opened.adjusted(-PAD, -PAD, PAD, PAD).intersected(self.host.rect().adjusted(2, 2, -2, -2))
        return self._target_spot()

    def _work_spot(self) -> QRect | None:
        """The stop's work area, in host coords (Stop.work)."""
        stop = self.stops[self.at] if 0 <= self.at < len(self.stops) else None
        if stop is None or stop.work is None or self.host is None:
            return None
        try:
            found = stop.work(self)
        except Exception:  # noqa: BLE001 (not showing: only the spot is kept clear)
            return None
        if found is None or found[0].window() is not self.host.window():
            return None
        widget, rect = found
        return QRect(widget.mapTo(self.host, rect.topLeft()), rect.size())

    def _target_spot(self) -> QRect | None:
        stop = self.stops[self.at]
        if stop.target is None or self.host is None:
            return None
        try:
            found = stop.target(self)
        except Exception:  # noqa: BLE001 (a part that isn't there: said in the middle instead)
            log.debug("tour: no spot for %s", stop.title, exc_info=True)
            return None
        if found is None:
            return None
        widget, rect = found
        if widget.window() is not self.host.window():
            return None
        top_left = widget.mapTo(self.host, rect.topLeft())
        spot = QRect(top_left, rect.size()).adjusted(-PAD, -PAD, PAD, PAD)
        return spot.intersected(self.host.rect().adjusted(2, 2, -2, -2))

    def _place(self) -> None:
        if self.host is None or self.card is None or self.at < 0:
            return
        area = self.host.rect()
        self.shade.setGeometry(area)
        spot = self._spot()
        self.shade.hole = spot
        self.shade.more = []
        self.shade.light = self.stops[self.at].done is not None
        if self.opened and spot is not None:
            # the button lit up too, and the card kept clear of every open menu and the button
            button = self._target_spot()
            self.shade.more = [button] if button is not None else []
            for part in [*self.shade.more, *(label.geometry().adjusted(-PAD, -PAD, PAD, PAD) for label in self.opened)]:
                spot = spot.united(part)
        # the lit part (and the button a shown menu opens from) still takes clicks; a menu's picture doesn't
        self.shade.take_clicks([] if self.opened else [h for h in (self.shade.hole, *self.shade.more) if h is not None])
        self.card.fit()
        w, h = self.card.width(), self.card.height()
        outside = self._outside(w, h)
        if outside is not None:  # a Tools window: the card beside it, never over it
            self.card.float_beside(self.host)
            if not self.card.dragged:
                self.card.move(outside)
            self._show_parts()
            return
        self.card.dock(self.host)
        if self.card.dragged:
            self._show_parts()
            return
        if spot is None:  # in the middle
            x, y = area.center().x() - w // 2, area.center().y() - h // 2
        else:
            work = self._work_spot()
            x, y = self._clear_of(spot, area, w, h, work, self._never_cover())
            if QRect(x, y, w, h).intersects(spot):
                # (Lichen, 0.7 builds 1 and 2, 1085 x 675: the card covered the Plugins list) no room for the whole
                # card beside a tall open menu: a narrower one, as wide as the room right (or left) of it
                room = max(area.right() - 12 - (spot.right() + 16), spot.left() - 16 - (area.left() + 12))
                if self.card.least_width() <= room < CARD_W:
                    self.card.fit(room)
                    w, h = self.card.width(), self.card.height()
                    x, y = self._clear_of(spot, area, w, h, work)
                    if QRect(x, y, w, h).intersects(spot):  # still nowhere clear: the whole card, least in the way
                        self.card.fit()
                        w, h = self.card.width(), self.card.height()
                        x, y = self._clear_of(spot, area, w, h, work)
        x = max(area.left() + 12, min(x, area.right() - w - 12))
        y = max(area.top() + 12, min(y, area.bottom() - h - 12))
        self.card.move(x, y)
        self._show_parts()

    @staticmethod
    def _clear_of(spot: QRect, area: QRect, w: int, h: int, work: QRect | None = None,
                  never: tuple[QRect, ...] = ()) -> tuple[int, int]:
        """(user 2026-12-20 "dont let pip cover the area it is working with") the card's corner inside `area`,
        never over the lit spot: beside a small spot (a list stays readable), else below, above, right, left,
        then the window's corners, clear of the work area too; if nothing is, never on the spot and over as
        little of the work area as can be."""
        gap = 16
        inner = area.adjusted(12, 12, -12, -12)

        def kept(x: int, y: int) -> QRect:
            return QRect(max(inner.left(), min(x, inner.right() - w)), max(inner.top(), min(y, inner.bottom() - h)),
                         w, h)

        mid_x, mid_y = spot.center().x() - w // 2, spot.center().y() - h // 2
        tries = []
        if spot.width() < 260 and spot.top() > 40:
            tries.append(kept(spot.right() + gap, mid_y))
        tries += [kept(mid_x, spot.bottom() + gap), kept(mid_x, spot.top() - gap - h),
                  kept(spot.right() + gap, mid_y), kept(spot.left() - gap - w, mid_y),
                  kept(inner.right(), inner.bottom()), kept(inner.left(), inner.bottom()),
                  kept(inner.right(), inner.top()), kept(inner.left(), inner.top())]
        for place in tries:
            if (not place.intersects(spot) and (work is None or not place.intersects(work))
                    and not any(place.intersects(n) for n in never)):
                return place.left(), place.top()

        def covered(place: QRect, of: QRect) -> int:
            over = place.intersected(of)
            return over.width() * over.height() if over.isValid() else 0

        # (Dew, 0.7 build 6) `never`, like Settings' Apply and Save, counts as the spot: covered last of all
        best = min(tries, key=lambda place: (covered(place, spot) + sum(covered(place, n) for n in never),
                                             covered(place, work) if work is not None else 0))
        return best.left(), best.top()

    def _never_cover(self) -> tuple[QRect, ...]:
        """(Dew, 0.7 build 6: the card sat on Apply and Save on Going Live and Canvas) Settings' foot buttons."""
        if self.host is None or self.host is self.window:
            return ()
        rects = []
        # (Lichen, 0.7 build 15: the card sat on the Chat window's Done) a Tools window's Done too
        for name in ("apply_button", "save_button", "done_button"):
            button = getattr(self.host, name, None)
            if button is not None and button.isVisible():
                rects.append(QRect(button.mapTo(self.host, QPoint(0, 0)), button.size()).adjusted(-8, -8, 8, 8))
        return tuple(rects)

    def _outside(self, w: int, h: int) -> QPoint | None:
        """(user 2026-12-20 "pip is blocking") where the card goes outside a Tools window, on screen: right of
        it, else left, below, above. None: the main window, Settings with no clear room beside it (the card is
        then placed inside, clear of the spot and the page), or no room round it on this screen."""
        if self.host is None or self.host is self.window:
            return None
        # (Lichen, 0.7 build 4) Settings too, when the screen has clear room beside it; else inside, off its page
        clean_only = self.host is self._settings
        screen = self.host.screen()
        if screen is None:
            return None
        room = screen.availableGeometry().adjusted(8, 8, -8, -8)
        box = self.host.frameGeometry()
        gap = 12
        middle_y = box.center().y() - h // 2
        middle_x = box.center().x() - w // 2
        tries = [QPoint(box.right() + gap, middle_y), QPoint(box.left() - gap - w, middle_y),
                 QPoint(middle_x, box.bottom() + gap), QPoint(middle_x, box.top() - gap - h)]
        for n, at in enumerate(tries):
            spot = QRect(at, QSize(w, h))
            if n < 2:  # beside: slid up or down to stay on screen
                spot.moveTop(max(room.top(), min(spot.top(), room.bottom() - h)))
            else:
                spot.moveLeft(max(room.left(), min(spot.left(), room.right() - w)))
            if room.contains(spot) and not spot.intersects(box):
                return spot.topLeft()
        if clean_only:
            return None
        # no clear room (a small screen): at a screen edge, off the lit spot, over as little of the window as can be
        lit = self.shade.hole if self.shade is not None else None
        lit = QRect(self.host.mapToGlobal(lit.topLeft()), lit.size()) if lit is not None else QRect()
        work = self._work_spot()
        if work is not None:
            work = QRect(self.host.mapToGlobal(work.topLeft()), work.size())
            lit = work.united(lit) if lit.isValid() else work
        best, least = None, None
        for at in (QPoint(room.right() - w, middle_y), QPoint(room.left(), middle_y),
                   QPoint(room.right() - w, room.top()), QPoint(room.left(), room.top()),
                   QPoint(room.right() - w, room.bottom() - h), QPoint(room.left(), room.bottom() - h)):
            spot = QRect(at, QSize(w, h))
            spot.moveTop(max(room.top(), min(spot.top(), room.bottom() - h)))
            if lit.isValid() and spot.intersects(lit):
                continue
            over = spot.intersected(box)
            cost = over.width() * over.height() if over.isValid() else 0
            if least is None or cost < least:
                best, least = spot.topLeft(), cost
        return best

    def _show_parts(self) -> None:
        self.shade.show()
        self.shade.raise_()
        for label in self.opened:  # the open menus over the shade, under the card
            label.show()
            label.raise_()
        self.card.show()
        self.card.raise_()
        self.shade.update()


def offer(window) -> None:
    """The first start's question: take the tour or skip it. Asked once, ever."""
    from PySide6.QtCore import QSettings

    settings = QSettings()
    if settings.value(OFFERED, False, type=bool):
        return
    settings.setValue(OFFERED, True)
    if ask(window):
        start(window)
    else:
        log.info("tour: skipped at the first start")


def ask(window) -> bool:
    """Pip's welcome card: True for Take the tour."""
    from sprigcast.app.card import CardDialog
    from sprigcast.app.empty import ArtPicture
    from sprigcast.app.modal import modal

    every = stops()
    dialog = CardDialog(tr("Hi, I'm Pip!"), window, width=600)
    # (0.8 flat, Petal set 7) Pip on the well shade on top over one hairline, the words under it, three thin chips,
    # then the foot bar: the Help hint left, Skip for Now (slate) and Take the Tour (green) right
    dialog.flat_shell()
    head = dialog._head
    line = head.layout()
    line.removeWidget(dialog.heading)
    line.setContentsMargins(0, 16, 0, 12)
    line.addStretch(1)
    line.addWidget(ArtPicture("pip-hello", 104, height=140), 0, Qt.AlignmentFlag.AlignHCenter)
    line.addStretch(1)
    head.setStyleSheet(f"#popHead {{ background: {theme.BG}; border: none; border-top-left-radius: 17px;"
                       f" border-top-right-radius: 17px; border-bottom: 1px solid {theme.PANE_LINE}; }}")
    dialog.heading.setWordWrap(True)
    dialog.heading.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    dialog.body.insertWidget(0, dialog.heading)
    dialog.body.setContentsMargins(28, 18, 28, 18)
    words = QLabel(tr("Want a quick tour? I'll show you around and help you make your first bloom."))
    words.setWordWrap(True)
    words.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 600; background: transparent;")
    dialog.body.addWidget(words)
    chips = QHBoxLayout()
    chips.setSpacing(8)
    chips.addStretch(1)
    for said in (tr("About {value} Minutes", value=minutes(every)), tr("{value} Stops", value=len(every) - 1),
                 tr("Stop Any Time")):
        chip = QLabel(said)
        chip.setStyleSheet(f"color: {theme.ACCENT}; background: transparent; border: 1px solid {theme.ACCENT};"
                           " border-radius: 12px; padding: 3px 12px; font-size: 13px; font-weight: 700;")
        chips.addWidget(chip)
    chips.addStretch(1)
    dialog.body.addLayout(chips)
    take = dialog.add_buttons(tr("Take the Tour"), cancel="Skip for Now")
    hint = QLabel(tr("Help › {item} starts it again.", item=tt("Take the tour with Pip")))
    hint.setStyleSheet(pop_look.NOTE)
    hint.setWordWrap(True)
    hint.setMinimumWidth(hint.fontMetrics().horizontalAdvance(hint.text()) // 2 + 24)  # (two lines at most)
    dialog.button_row.insertWidget(0, hint, 1)
    dialog.foot_edge(28)
    take.setFocus()
    from PySide6.QtWidgets import QDialog

    return modal(dialog) == QDialog.DialogCode.Accepted


def start(window, full: bool = False) -> Tour | None:
    """Start the tour: the short one (the top bar's Tour button, Help → Take the tour with Pip, the first start's
    offer) or the full one (Help → Full Tour, or Full Tour on the short one's last card). One at a time."""
    running = getattr(window, "_tour", None)
    if running is not None and running.at >= 0:
        return running
    if getattr(window, "streaming", None) is not None or getattr(window, "recording", None) is not None:
        from sprigcast.app import msgbox

        msgbox.information(window, tr("Take the tour"), tr("Stop streaming and recording first."))
        return None
    tour = Tour(window, short=not full)
    window._tour = tour
    tour.start()
    return tour
