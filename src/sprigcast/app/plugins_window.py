"""Tools › Plugins (user 2026-12-27 "lets try the cards looks the neatest", Petal pc-08 plugins4): one window, no rail
and no page per plugin. Under the title one bar: Your Plugins | Store at the left, Search Plugins at the right.

- Your Plugins: a wall of cards on the well, as many across as fit (three at the usual width, never cut). Each card:
  the plugin's own line icon, its name and its On switch; one quiet state line ("On · Gameplay"); a raised Settings
  button (its settings pop-up, as from its leaf), the plugin's own buttons, and a trash that asks before removing.
  The last card, Get More, opens the Store. Plugins you made yourself (.py files in the plugins folder) are cards too.
- Store: the Plugin Store (app/plugin_store_page.PluginStorePage), searched from the bar.

Only what's real: a switch only where the plugin can be turned off (its leaves shown or hidden everywhere, or a Tool
plugin's own on_key), no made-up numbers. The store's list is read on a worker after the window shows."""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout, QWidget)

from sprigcast.app import a11y
from sprigcast.app import theme
from sprigcast.app.list_cards import Short
from sprigcast.app.rail_window import RailWindow
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

CARD_W = 268  # a card's least width: three across in the usual window, fewer when narrow, never cut
GAP = 14  # (Petal) between cards
MOST_ACROSS = 3  # (Petal: three across at the usual width; a wider window gives roomier cards, not a fourth)
REVEAL_MS = 1500  # the window shows by then even if the store read is slow (its cards follow)
CARDS_A_TICK = 3  # the cards below the first screen, one row a tick once the window shows
ICON = 18
BIN_W = 36  # Remove as its bin


class PluginsWindow(RailWindow):
    TITLE = "Plugins"
    ICON = "plug"
    SIZE = (1240, 820)
    PAGES = (("yours", "Your Plugins", "plugleaf"), ("store", "Store", "plug"))
    EDGE_PAGES = frozenset({"store", "yours"})

    def __init__(self, window, page: str = "yours", parent: QWidget | None = None, known=None):
        """window: the main window (its plugins folder, garden, previews). known: (the store's plugins, their
        installed versions) when already read; else read on a worker once the window shows."""
        from sprigcast.app import plugin_store_page as psp

        self.window_ = window
        self.wants_sign_in = False
        self.changed_any = False
        self._known = known  # read on a worker once the window shows (a file read per plugin: 113-167 ms on the PC)
        self._psp = psp
        self._find = ""
        self._cards: list = []
        self._columns = 0
        self._cards_waiting: list = []  # makes each card still to come (the ones below the first screen)
        self._shown_whole = known is not None  # out of sight until its first screen of cards is in
        self._after: list = []  # what runs once the window has closed (a preview, a plugin's own window)
        super().__init__(page if page in ("yours", "store") else "yours", parent or window)
        self._side.hide()  # (Petal) no rail: the bar's pick says where you are
        from sprigcast.app import art_fetch

        if art_fetch.running() is not None:
            art_fetch.running().changed.connect(self._pictures_moved)
        self._make_bar()

    def _set_compact(self, compact: bool) -> None:
        super()._set_compact(compact)
        side = getattr(self, "_side", None)
        if side is not None:
            side.hide()

    def _make_bar(self) -> None:
        """Your Plugins | Store, then Search Plugins: one bar under the title, to the window's edges."""
        from sprigcast.app import icons
        from sprigcast.app.segmented import Segmented

        bar = QWidget()
        bar.setObjectName("pluginsBar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setStyleSheet(f"#pluginsBar {{ background: {theme.PANE_FILL}; border: none; }}")
        row = QHBoxLayout(bar)
        edge = 18 if self._short else 24
        row.setContentsMargins(edge, 10, edge, 10)
        row.setSpacing(12)
        self.pick = Segmented([("yours", "Your Plugins"), ("store", "Store")], self._first or "yours")
        self.pick.setAccessibleName(tt("Plugins"))
        self.pick.picked.connect(self.open_page)
        row.addWidget(self.pick)
        row.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName("pluginsSearch")
        self.search.setPlaceholderText(tt("Search Plugins"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", theme.LABEL, 16), QLineEdit.ActionPosition.LeadingPosition)
        a11y.name_field(self.search)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.search.setFixedWidth(240)
        self.search.textChanged.connect(self._searched)
        row.addWidget(self.search)
        self._bar_row = row
        self.layout().insertWidget(1, bar)

    def page_shown(self, key: str) -> None:
        pick = getattr(self, "pick", None)
        if pick is not None:
            pick.set_value(key)
        kinds = getattr(self.store, "kinds", None) if self.store is not None else None
        if kinds is not None:
            kinds.setVisible(key == "store")
        if hasattr(self, "search"):  # (Petal plugins4) "Search the Store" there
            self.search.setPlaceholderText(tt("Search the Store") if key == "store" else tt("Search Plugins"))
        self._searched(self.search.text() if hasattr(self, "search") else "")

    def _searched(self, words: str) -> None:
        if self.current_page() == "store":
            store = getattr(self, "store", None)
            if store is not None and store.search.text() != words:
                store.search.setText(words)
        else:
            if words.strip():
                self._finish_cards()
            self._lay_cards()

    # What's added ---------------------------------------------------------------------------------------------

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._known is None and not getattr(self, "_reading", False):
            # (user 2026-12-28, build 6: "a mini pop up that blinks before the page loads") the empty shell showed,
            # then its cards: the window shows once they're in (or after REVEAL_MS, whatever happens)
            self.setWindowOpacity(0.0)
            QTimer.singleShot(REVEAL_MS, self, self._reveal)
            self._reading = True
            from sprigcast.core import workers

            read = self._psp._StoreRead()  # no parent: the worker may finish after this window closed
            read.done.connect(self._read_back, Qt.ConnectionType.QueuedConnection)
            plugins_dir = getattr(self.window_, "plugins_dir", None)
            workers.run(lambda: read.done.emit(self._psp.read_store(plugins_dir)), name="plugin store")

    def _read_back(self, known) -> None:
        import shiboken6

        if not shiboken6.isValid(self):
            return
        theme.ui_burst()
        self._known = known if known is not None else ([], {})
        if "yours" in self._built:
            self._fill_yours()
        holder = getattr(self, "_store_holder", None)
        if holder is not None and getattr(self, "store", None) is None:
            self._make_store(holder)
        self._reveal_when_filled()

    def _show(self, key: str) -> None:
        super()._show(key)
        self._reveal_when_filled()

    def _reveal_when_filled(self) -> None:
        """(user 2026-12-28, build 7: "the loading bug is back") the window came into sight once the store was read,
        but its page is made a moment after it shows: a quick read showed the empty shell first. Both, now."""
        if not self._shown_whole and self._known is not None and self.current_page() in self._built:
            self._shown_whole = True
            QTimer.singleShot(0, self, self._reveal)  # (after the cards' first layout)

    def _reveal(self) -> None:
        self._shown_whole = True
        if self.windowOpacity() < 1.0:
            self.setWindowOpacity(1.0)

    def added(self) -> list:
        plugins, versions = self._known if self._known is not None else ([], {})
        return [p for p in plugins if versions.get(p.id) is not None]

    def _refresh(self, read: bool = True) -> None:
        """A plugin added or removed in the Store: Your Plugins follows at once."""
        if read:
            # (Dew, build 17 last trial: 311 ms after a save) the store is read again on a worker, as on the way in:
            # a file read per plugin on the window's thread; the cards follow once it's back
            from sprigcast.core import workers

            read_back = self._psp._StoreRead()  # no parent: the worker may finish after this window closed
            read_back.done.connect(self._read_back, Qt.ConnectionType.QueuedConnection)
            plugins_dir = getattr(self.window_, "plugins_dir", None)
            workers.run(lambda: read_back.done.emit(self._psp.read_store(plugins_dir)), name="plugin store")
            return
        if "yours" in self._built:
            self._fill_yours()

    def _plugin(self, plugin_id: str):
        return next((p for p in self.added() if p.id == plugin_id), None)

    def leaves_of(self, plugin_id: str) -> list:
        """The garden's leaves made with this plugin."""
        from sprigcast.core.source import known_kinds, source_class

        module = f"sprigcast_plugin_{plugin_id}"
        sources = getattr(getattr(self.window_, "collection", None), "sources", None) or []
        by_module = getattr(self, "_by_module", None)
        if by_module is not None:  # (while the cards are made: every kind and leaf sorted once, not once a card)
            return [s for k in by_module.get(module, ()) for s in by_module["\0leaves"].get(k, ())]
        kinds = {k for k in known_kinds() if getattr(source_class(k), "__module__", "") == module}
        return [s for s in sources if s.kind in kinds]

    def _sort_leaves(self) -> None:
        """Every kind by its plugin's module and every leaf by its kind, for one fill of the cards."""
        from sprigcast.core.source import known_kinds, source_class

        sources = getattr(getattr(self.window_, "collection", None), "sources", None) or []
        by_module: dict = {}
        for k in known_kinds():
            by_module.setdefault(str(getattr(source_class(k), "__module__", "")), []).append(k)
        leaves: dict = {}
        for leaf in sources:
            leaves.setdefault(leaf.kind, []).append(leaf)
        by_module["\0leaves"] = leaves
        self._by_module = by_module

    # Pages ----------------------------------------------------------------------------------------------------

    store = None

    def page_store(self) -> QWidget:
        """The Store, made once its list is read (a moment after the window shows)."""
        holder = self._store_holder = QWidget()
        QVBoxLayout(holder).setContentsMargins(0, 0, 0, 0)
        if self._known is not None:
            self._make_store(holder)
        return holder

    def _make_store(self, holder: QWidget) -> None:
        w = self.window_
        folder = getattr(w, "_open_plugins_folder", None) if getattr(w, "plugins_dir", None) is not None else None
        self.store = self._psp.PluginStorePage(
            getattr(w, "plugins_dir", None), getattr(w, "plugin_report", None), folder, getattr(w, "collection", None),
            on_air=getattr(w, "streaming", None) is not None or getattr(w, "recording", None) is not None,
            known=self._known, cards=True)
        self.store.changed.connect(self._store_changed)
        self.store.sign_in.connect(self._sign_in)
        self.store.search.hide()  # (Petal) the bar's Search Plugins searches the store
        self.store.kinds.setFixedWidth(170)
        self._bar_row.insertWidget(self._bar_row.indexOf(self.search), self.store.kinds)  # (Petal) All Kinds
        self.store.kinds.setVisible(self.current_page() == "store")
        mine = self.store.mine.parentWidget()  # (your own plugins are cards on Your Plugins: not twice)
        if mine is not None and mine is not self.store.browse:
            mine.hide()
        from sprigcast.app.rail_window import edge_page

        scroll, page = edge_page()  # (0.8 flat, Petal set 5) the store's bars and grid run to the pane's edges
        page.layout().addWidget(self.store)
        holder.layout().addWidget(scroll)
        self._sw.line_up_labels(self.store)
        words = self._find or (self.search.text() if hasattr(self, "search") else "")
        if words:
            self.search.setText(words)
            self.store.search.setText(words)

    def _store_changed(self) -> None:
        self.changed_any = True
        changed = getattr(self.window_, "_fill_more_menu", None)
        if changed is not None:
            changed()
        whole = getattr(self.window_, "_send_whole", None)
        if whole is not None:
            whole()  # a removed plugin's sources stop now (and an added one's start), not at the next restart
        QTimer.singleShot(0, self, self._refresh)

    def _sign_in(self) -> None:
        self.wants_sign_in = True
        self.accept()

    def page_yours(self) -> QWidget:
        from PySide6.QtWidgets import QScrollArea

        # (Petal pc-08 plugins4) the cards on the well, the window's deepest shade, so each card stands off it
        self._yours = QWidget()
        self._yours.setObjectName("pluginWall")
        self._yours.setStyleSheet(f"#pluginWall {{ background: {theme.BG}; }}" + card_style())
        self._grid = QGridLayout()
        self._grid.setSpacing(GAP)
        self._grid.setContentsMargins(GAP + 4, GAP + 4, GAP + 4, GAP + 4)
        box = QVBoxLayout(self._yours)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addLayout(self._grid)
        box.addStretch(1)
        self._fill_yours()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(f"QScrollArea {{ background: {theme.BG}; }} QScrollArea > QWidget > QWidget"
                             f" {{ background: {theme.BG}; }}")
        scroll.setWidget(self._yours)
        self._scroll = scroll
        return scroll

    def _first_screen(self) -> int:
        """How many cards fill the window."""
        return MOST_ACROSS * (self.height() // (CARD_H + GAP) + 1)

    def _fill_yours(self) -> None:
        self._where = None  # (the garden may have changed: walked again for these cards)
        self._placed = None
        self._sort_leaves()
        whole = bool(self._cards) and not self._cards_waiting  # every card was there already
        for card in self._cards:
            card.setParent(None)
            card.deleteLater()
        # On the way in, one screen of cards and the rest a row a tick, below what's in view (all 50 at once held the
        # app over a second on the PC); later (a plugin added or removed), all of them at once.
        make = [(lambda p=p: [self._card(p)]) for p in sorted(self.added(), key=lambda p: tt(p.name).lower())]
        make += [self._own_cards, lambda: [self._more_card()]]
        # (Dew, build 17 trial 2: saving a new plugin held the window 396 ms making every card again) once you're
        # back at the top, a refresh makes one screen now and the rest a row a tick, as on the way in
        scrolled = self._scroll.verticalScrollBar().value() if getattr(self, "_scroll", None) is not None else 0
        now = len(make) if whole and scrolled > 0 else min(len(make), self._first_screen())
        began = time.perf_counter()
        self._cards, self._cards_waiting = [], make[now:]
        try:
            for one in make[:now]:
                self._cards += one()
        finally:
            self._placed = self._by_module = None  # (kept only while the cards are made: later reads see the garden)
        self._columns = 0
        self._lay_cards()
        took = 1000 * (time.perf_counter() - began)
        if took >= 100:
            log.info("plugins: %d of %d cards made at once in %.0f ms (%s)", now, len(make), took,
                     "a refresh, scrolled down" if whole and scrolled > 0 else "the rest a row a tick")
        if self._cards_waiting:
            QTimer.singleShot(0, self, self._more_cards)

    def _more_cards(self) -> None:
        """The next row of the cards still to come."""
        if not self._cards_waiting:
            return
        if self._shown_whole:  # (not before the first screen is in sight)
            self._make_waiting(CARDS_A_TICK)
        if self._cards_waiting:
            QTimer.singleShot(15, self, self._more_cards)

    def _make_waiting(self, count: int) -> None:
        now, self._cards_waiting = self._cards_waiting[:count], self._cards_waiting[count:]
        self._sort_leaves()
        try:
            new = [card for one in now for card in one()]
        finally:
            self._placed = self._by_module = None
        at, page = len(self._cards), self._grid.parentWidget()
        self._cards += new
        columns = max(1, self._columns)
        self._fit_trash(new, columns)
        for i, card in enumerate(new, at):
            card.setParent(page)  # (never a window of its own, see _lay_cards)
            self._grid.addWidget(card, i // columns, i % columns)
            card.setVisible(True)
        if any(getattr(card, "least", 0) > CARD_W for card in new):  # one with longer buttons: fewer across, maybe
            self._lay_cards()

    def _finish_cards(self) -> None:
        """Every card still to come, now: a search looks through all of them."""
        if self._cards_waiting:
            self._make_waiting(len(self._cards_waiting))

    def _lay_cards(self) -> None:
        grid = getattr(self, "_grid", None)
        if grid is None:
            return
        words = self.search.text().strip().lower() if hasattr(self, "search") else ""
        shown = [c for c in self._cards if not words or c.property("more") or words in c.property("words")]
        room = self.width() - 14  # (the window, less the scroll bar: the viewport isn't laid out yet on the first pass)
        least = max([CARD_W, *(getattr(c, "least", 0) for c in shown)])
        columns = max(1, min(MOST_ACROSS, (room - 2 * (GAP + 4) + GAP) // (least + GAP)))
        while grid.count():
            grid.takeAt(0)
        # (Dew, build 7: a white blink on Tools > Plugins, some 25 card-sized windows for 0.7 s) a new card has no
        # parent yet, and showing it before it was in the grid made it a window of its own: in the grid first
        page = grid.parentWidget()
        for at, card in enumerate(shown):
            if card.parentWidget() is None and page is not None:
                card.setParent(page)
            grid.addWidget(card, at // columns, at % columns)
        self._fit_trash(shown, columns)
        for card in self._cards:
            if card.parentWidget() is not None or card not in shown:
                card.setVisible(card in shown)
        for column in range(MOST_ACROSS):
            grid.setColumnStretch(column, 1 if column < columns else 0)
        self._columns = columns

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if getattr(self, "_grid", None) is not None:
            QTimer.singleShot(0, self, self._lay_cards)

    # A card ---------------------------------------------------------------------------------------------------

    def _card(self, plugin) -> QFrame:
        """Its line icon, name and On switch; its state line; Settings, its own buttons and the trash."""
        tool = tool_class(plugin.id) if plugin.adds == "Tool" else None
        leaves = self.leaves_of(plugin.id) if plugin.adds == "Source" else []
        on = self._is_on(plugin, tool, leaves)
        if on is None and self._wants_add(plugin, tool, leaves):
            on = False  # (Petal 01-02) every card has the switch: turning this one on adds it
        card, foot = _card_frame(plugin_icon(plugin), tt(plugin.name), on,
                                 (lambda value, p=plugin, t=tool: self._switch(p, t, value)) if on is not None else None)
        card.setProperty("words", f"{tt(plugin.name)} {plugin.name}".lower())
        card.setProperty("plugin", plugin.id)
        card.say_state = lambda p=plugin, t=tool, c=leaves, o=on: self._state_line(p, t, c, o)
        self._say_state(card)
        made = []
        if tool is not None or leaves or plugin.adds == "Effect":
            settings = _foot_button(tt("Settings"), "pluginSettings")
            if tool is not None:
                settings.clicked.connect(lambda _=False, p=plugin, t=tool: self._tool_settings(p, t))
            elif leaves:
                settings.clicked.connect(lambda _=False, c=leaves[0], p=plugin: self._settings(c, p))
            else:  # an effect: set up in Filters, where it's used
                settings.setEnabled(False)
            made.append(settings)
        if self._wants_add(plugin, tool, leaves):
            # (user 12-27 "install, a few clicks, running", Petal) in no bloom yet: it goes in the bloom you're on, as
            # + Add would (a new one is set up first). (Petal 01-02) green on every card that isn't in a bloom
            add = _foot_button(tt("Add"), "pluginAdd")
            add.setStyleSheet(theme.button_style(14, "5px 14px") + theme.SAVE_COLORS)
            add.clicked.connect(lambda _=False, p=plugin: self._place(p))
            made.append(add)
        for words, method in tuple(getattr(tool, "page_buttons", None) or ()):
            button = _foot_button(tt(words))
            button.clicked.connect(lambda _=False, m=method, t=tool: self._run_page_button(t, m))
            made.append(button)
        for label, fn in plugin_tools(plugin.id):  # (its old Tools › Plugins entry, now on its card)
            button = _foot_button(tt(label) if label != plugin.name else tt("Open"))
            button.clicked.connect(lambda _=False, f=fn: self._run_after(f))
            made.append(button)
        for button in made:
            foot.addWidget(button)
        foot.addSpacing(theme.CLEAR_GAP - foot.spacing())
        foot.addStretch(1)
        trash = _foot_button(tt("Remove"), "removePlugin")  # (Petal 01-02) red words in a red outline, set apart
        trash.setToolTip(tr("Remove {name}", name=tt(plugin.name)))
        trash.setAccessibleName(trash.toolTip())
        trash.setStyleSheet(theme.CLEAR_LINE + "QPushButton { padding: 5px 12px; border-radius: 14px; }")
        wide = sum(b.sizeHint().width() + foot.spacing() for b in made) + theme.CLEAR_GAP + trash.sizeHint().width()
        card.trash, card.trash_wide, card.trash_word = trash, wide + 28, True
        card.least = card.trash_wide - trash.sizeHint().width() + BIN_W  # (Spanish "Galería de filtros" was cut)
        trash.clicked.connect(lambda _=False, p=plugin: self._remove(p))
        foot.addWidget(trash)
        return card

    def _fit_trash(self, cards: list, columns: int) -> None:
        """Remove's word, or its bin in the same outline where a card's other buttons leave no room (Filter Gallery)."""
        wide = (self.width() - 14 - 2 * (GAP + 4) - (columns - 1) * GAP) // columns
        for card in cards:
            trash = getattr(card, "trash", None)
            if trash is None or card.trash_word == (wide >= card.trash_wide):
                continue
            card.trash_word = not card.trash_word
            if card.trash_word:
                trash.setIcon(QIcon())
                trash.setText(tt("Remove"))
            else:
                from sprigcast.app import icons

                trash.setText("")
                trash.setIcon(icons.icon("pack:trash", theme.CLEAR_INK, 15))
                trash.setIconSize(QSize(15, 15))
            side = 12 if card.trash_word else 8
            trash.setStyleSheet(theme.CLEAR_LINE + f"QPushButton {{ padding: 5px {side}px; border-radius: 14px; }}")

    def _wants_add(self, plugin, tool, leaves) -> bool:
        """A plugin that shows on stream and is in no bloom."""
        if tool is not None or plugin.adds != "Source" or not plugin_kind(plugin.id):
            return False
        where = self._where_leaves()
        return not any(c.id in where for c in leaves)

    def _say_state(self, card) -> None:
        words, go, warn = card.say_state()
        card.state.say(words, go and (lambda: self._show_in_build(go)), warn)

    def _pictures_moved(self) -> None:
        """A game's big pictures are coming (app/art_fetch.py): its card's state line says how far."""
        for card in self._cards:
            if getattr(card, "say_state", None) is not None and card.state.full != card.say_state()[0]:
                self._say_state(card)

    def _own_cards(self) -> list:
        """Plugins you made yourself (.py files in the plugins folder): a card each, with no switch or trash."""
        report = getattr(self.window_, "plugin_report", None)
        if report is None:
            return []
        store = {f"{p.id}.py" for p in (self._known[0] if self._known is not None else [])}
        cards = []
        for name in sorted(n for n in report.loaded if n not in store):
            card, foot = _card_frame("plugleaf", own_name(name), None, None)
            card.state.say(tt("Made by You"))
            card.setProperty("words", name.lower())
            foot.addStretch(1)
            cards.append(card)
        for name, error in sorted((n, e) for n, e in report.failed.items() if n not in store):
            card, foot = _card_frame("plugleaf", own_name(name), None, None)
            card.state.say(tr("Couldn't load: {error}", error=str(error)))
            card.state.setStyleSheet(f"color: {theme.BAD}; background: transparent;")
            card.state.setToolTip(str(error))
            card.setProperty("words", name.lower())
            foot.addStretch(1)
            cards.append(card)
        return cards

    def _more_card(self) -> QFrame:
        """(Petal) the last cell: Get More, with a plus, opens the Store."""
        more = _MoreCard(lambda: self.open_page("store"))
        more.setProperty("more", True)
        more.setProperty("words", "")
        return more

    # On and off -----------------------------------------------------------------------------------------------

    def _is_on(self, plugin, tool, leaves) -> bool | None:
        """On, off, or None where it has no off: a Tool plugin's on_key, else its leaves shown anywhere."""
        if tool is not None:
            key = getattr(tool, "on_key", None)
            if not key:
                return None
            try:
                values = {**(getattr(tool, "defaults", None) or {}), **(tool.load_settings() or {})}
            except Exception:  # noqa: BLE001
                values = dict(getattr(tool, "defaults", None) or {})
            return bool(values.get(key))
        items = self._items_of(leaves)
        return any(item.visible for item in items) if items else None

    def _items_of(self, leaves) -> list:
        """Every place its leaves stand, in every bloom and sprig shape."""
        ids = {s.id for s in leaves}
        col = getattr(self.window_, "collection", None)
        if not ids or col is None:
            return []
        placed = getattr(self, "_placed", None)
        if placed is None:  # (Dew, build 6: every card walked every bloom) one walk for all the cards
            placed = self._placed = {}
            for scene in col.scenes:
                for item in scene.items:
                    placed.setdefault(item.source, []).append(item)
        return [item for i in ids for item in placed.get(i, ())]

    def _switch(self, plugin, tool, on: bool) -> None:
        if tool is None and on and not self._items_of(self.leaves_of(plugin.id)):
            QTimer.singleShot(0, self, lambda: self._place(plugin))  # (nothing to show yet) as its Add button
            return
        if tool is not None:
            key = tool.on_key
            try:
                values = dict(tool.load_settings() or {})
            except Exception:  # noqa: BLE001
                values = {}
            values[key] = bool(on)
            tool.save_settings(values)
            on = bool(self._is_on(plugin, tool, []))  # (the Voice Changer with no voice picked stays off)
        else:
            for item in self._items_of(self.leaves_of(plugin.id)):
                item.visible = bool(on)
            for name in ("_changed", "_refresh_sources"):
                step = getattr(self.window_, name, None)
                if step is not None:
                    try:
                        step()
                    except TypeError:  # (a stand-in window in tests)
                        pass
        self.changed_any = True
        card = next((c for c in self._cards if c.property("plugin") == plugin.id), None)
        if card is not None:
            leaves = self.leaves_of(plugin.id) if plugin.adds == "Source" else []
            card.say_state = lambda: self._state_line(plugin, tool, leaves, bool(on))
            self._say_state(card)
            switch = getattr(card, "switch", None)
            if switch is not None and switch.isChecked() != bool(on):  # (switched from its pop-up's head)
                switch.blockSignals(True)
                switch.setChecked(bool(on))
                switch.blockSignals(False)

    _where = None  # leaf id -> where it shows, for every plugin's leaves: one walk of the garden a fill

    def _where_leaves(self) -> dict:
        """(Dew, build 6 on the user's big garden: the cards' lines walked every bloom once a card, 2.2 s) where
        every plugin leaf shows, walked once and kept until the cards are made again."""
        if self._where is None:
            from sprigcast.core.source import known_kinds, source_class

            kinds = {k for k in known_kinds()
                     if str(getattr(source_class(k), "__module__", "")).startswith("sprigcast_plugin_")}
            col = getattr(self.window_, "collection", None)
            ids = [c.id for c in (getattr(col, "sources", None) or []) if c.kind in kinds]
            self._where = places_of(col, ids) if ids and col is not None else {}
        return self._where

    def _state_line(self, plugin, tool, leaves, on) -> tuple:
        """(the words, (leaf id, bloom id) they lead to in Build or None, amber). (Petal 01-02) one set of words on
        every card: On in <bloom>, On, Not in a Bloom, or Off; what a tool is on comes from the tool itself."""
        from sprigcast.app import art_fetch

        fetcher = art_fetch.running()
        pictures = fetcher.status(plugin.id) if fetcher is not None else ""
        if pictures:
            return pictures, None, False
        if plugin.adds == "Effect":
            return tt("Effect"), None, False
        if tool is not None:
            if on is False:
                return tt("Off||state"), None, False
            camera = self._camera_of(tool)
            if camera is None:
                return tt("On||state") if on else "", None, False
            leaf, name = camera
            if not leaf:
                return tr("On, No Camera"), None, True
            places = places_of(self.window_.collection, [leaf]).get(leaf)
            return tr("On {camera}", camera=name), (leaf, places[0][0].id) if places else None, False
        where = self._where_leaves()
        if not on:
            return tt("Off||state") if self._items_of(leaves) else tt("Not in a Bloom"), None, False
        places = [(leaf.id, bloom, seen) for leaf in leaves for bloom, seen in where.get(leaf.id, ())]
        if not places:
            return tr("On, Not in a Bloom"), None, True
        seen = [p for p in places if p[2]]
        leaf, bloom, _seen = (seen or places)[0]
        if not seen:  # (its sprig is hidden there) on, and viewers don't see it
            return tr("On, Hidden in {bloom}", bloom=bloom.name), (leaf, bloom.id), True
        more = len(dict.fromkeys(b.name for _l, b, _s in seen)) - 1  # (a bloom's twin has its name: one place)
        return tr("On in {bloom}", bloom=bloom.name) + (f" +{more}" if more else ""), (leaf, bloom.id), False

    def _camera_of(self, tool) -> tuple[str, str] | None:
        """(the camera leaf a tool is worn on, its name; "+1" for each other one), ("", "") with no camera in the
        garden, None for a tool that isn't worn on one."""
        keys = getattr(tool, "camera_keys", None)
        col = getattr(self.window_, "collection", None)
        if not keys or col is None:
            return None
        from sprigcast.app.cameras_pick import camera_names

        picked = (tool.load_settings() or {}).get(next(iter(keys))) or []
        cameras = [(i, name) for i, name in camera_names(col) if not picked or i in picked]
        if not cameras:
            return "", ""
        more = f" +{len(cameras) - 1}" if len(cameras) > 1 else ""
        return cameras[0][0], cameras[0][1] + more

    def _show_in_build(self, go: tuple) -> None:
        """A card's "On in Gaming": Build opens on that bloom with its sprig picked, once this window has closed."""
        show = getattr(self.window_, "show_leaf_in_build", None)
        if show is not None:
            log.info("plugins: a card's link opened its sprig in Build")
            self._after.append(lambda: show(*go))
            self.accept()

    def _place(self, plugin) -> None:
        """Its settings pop-up over this window, as Settings opens, then its own sprig in the bloom you're on. Cancel
        there: nothing is added and this window stays (Dew, build 16: it closed with the pop-up). One already set up,
        in no bloom: that sprig goes in, never a second one."""
        bloom = current_bloom(getattr(self.window_, "collection", None))
        leaves = self.leaves_of(plugin.id)
        add = getattr(self.window_, "_add_plugin_to_bloom", None)
        if bloom is not None and not (leaves and self._put_back(plugin, leaves[0], bloom)) and add is not None:
            add(plugin_kind(plugin.id), tt(plugin.name), bloom)
        if bloom is not None and ({c.id for c in self.leaves_of(plugin.id)} != {c.id for c in leaves}
                                  or places_of(self.window_.collection, [c.id for c in leaves])):
            self.changed_any = True
            self._refresh_card(plugin)  # added: its card says where now, and offers Settings
            return
        card = next((c for c in self._cards if c.property("plugin") == plugin.id), None)
        if card is not None and card.switch is not None and card.switch.isChecked() and not self._items_of(leaves):
            card.switch.blockSignals(True)  # (cancelled) its switch goes back to off
            card.switch.setChecked(False)
            card.switch.blockSignals(False)

    def _put_back(self, plugin, leaf, bloom: str) -> bool:
        """Its own sprig, in no bloom, placed in this one."""
        col = self.window_.collection
        part = next((s for s in col.scenes if s.kind == "part" and any(i.source == leaf.id for i in s.items)), None)
        put = getattr(self.window_, "_add_part_source", None)
        if part is None or put is None:
            return False
        put(part.id, bloom)
        log.info("plugins: %s's sprig was in no bloom, put in the one you're on", plugin.id)
        return True

    def _refresh_card(self, plugin) -> None:
        """(Dew, build 17 PC: saving a new Random Clip Player held the window 441 ms making every card again) only
        that plugin's card is made again, in its place; all of them only if it isn't there."""
        at = next((i for i, c in enumerate(self._cards) if c.property("plugin") == plugin.id), None)
        if at is None or "yours" not in self._built:
            self._refresh(read=False)
            return
        began = time.perf_counter()
        self._where = self._placed = None  # (the garden changed: walked again for this card)
        self._sort_leaves()
        try:
            new = self._card(plugin)
        finally:
            self._placed = self._by_module = None
        old = self._cards[at]
        self._cards[at] = new
        new.setParent(old.parentWidget())  # (in its page before it shows: never a window of its own)
        self._lay_cards()
        old.hide()
        old.setParent(None)
        old.deleteLater()
        log.info("plugins: %s's card made again after it was added (%.0f ms)", plugin.id,
                 1000 * (time.perf_counter() - began))

    def _run_after(self, fn) -> None:
        """A plugin's own window: opened once this one has closed (never a second window from a first)."""
        run = getattr(self.window_, "_run_plugin_tool", None)  # (its error goes to the log and the status bar)
        if getattr(fn, "over_plugins", False):
            # (Dew, build 18: Tier Vote > Open, then Done, landed on Live) a window that works over this one
            # (modal.over_popup) opens here, so closing it comes back to Plugins
            log.debug("plugins: %s opens over the Plugins window", getattr(fn, "__name__", "a tool"))
            run(fn) if run is not None else fn(getattr(self.window_, "api", None))
            return
        self._after.append((lambda: run(fn)) if run is not None else (lambda: fn(getattr(self.window_, "api", None))))
        self.accept()

    def _run_page_button(self, tool, method: str) -> None:
        """A Tool plugin's own window (the Filter Gallery, Voices). It stays open beside the main window, so this one,
        which blocks every other window while it's up, closes first (user 2026-12-28: the gallery couldn't be used
        "until i close the plugin page")."""
        self._run_after(lambda _api: getattr(tool, method)(self.window_))

    def _tool_card(self, plugin, tool) -> QWidget:
        """A Tool plugin's Settings and its own page_buttons, as on its card (kept for the plugin's own tests)."""
        holder = QWidget()
        line = QHBoxLayout(holder)
        settings = _foot_button(tt("Settings"), "toolSettings")
        settings.clicked.connect(lambda _=False: self._tool_settings(plugin, tool))
        line.addWidget(settings)
        for words, method in tuple(getattr(tool, "page_buttons", None) or ()):
            button = _foot_button(tt(words))
            button.clicked.connect(lambda _=False, m=method: self._run_page_button(tool, m))
            line.addWidget(button)
        return holder

    def _tool_settings(self, plugin, tool) -> bool:
        """Its pop-up, filled from tool.load_settings() and saved with tool.save_settings(dict) on Save."""
        from sprigcast.app.modal import modal
        from sprigcast.app.settings_dialog import SettingsDialog

        defaults = dict(getattr(tool, "defaults", None) or {})
        try:
            before = dict(tool.load_settings() or {})
        except Exception:  # noqa: BLE001 (its saved settings unreadable: it opens on its defaults)
            before = {}
        from sprigcast.app import plugin_steps

        on = self._is_on(plugin, tool, [])
        if on is not None:  # (Petal plugins6) the head's On switch and trash, as on its card
            plugin_steps.FRAME_HOOKS.update(on=on, switch=lambda now: self._switch(plugin, tool, now))
        plugin_steps.FRAME_HOOKS["remove"] = lambda: self._remove(plugin)
        try:
            dialog = SettingsDialog(plugin.name, defaults, {**defaults, **before}, self, cls=tool,
                                    collection=getattr(self.window_, "collection", None))
        finally:
            plugin_steps.FRAME_HOOKS.clear()
        if not modal(dialog):
            return False
        try:  # (its head's On switch may have saved meanwhile)
            before = {**before, **dict(tool.load_settings() or {})}
        except Exception:  # noqa: BLE001
            pass
        tool.save_settings(dialog.to_save(before))
        self.changed_any = True
        return True

    def _settings(self, config, plugin=None) -> None:
        edit = getattr(self.window_, "_edit_source_settings", None)
        if edit is None:
            return
        from sprigcast.app import plugin_steps

        if plugin is not None:  # (Petal plugins6) the pop-up's head has this card's On switch and trash
            on = self._is_on(plugin, None, self.leaves_of(plugin.id))
            if on is not None:
                plugin_steps.FRAME_HOOKS.update(on=on, switch=lambda now, p=plugin: self._switch(p, None, now))
            plugin_steps.FRAME_HOOKS["remove"] = lambda p=plugin: self._remove(p)
        try:
            edit(config)
        finally:
            plugin_steps.FRAME_HOOKS.clear()
        self.changed_any = True

    def _remove(self, plugin) -> None:
        """The trash: asks first (the store asks itself when leaves still use it), then removes it."""
        if "store" not in self._built:
            self.ensure("store")
        store = self.store
        if store is None:
            return
        if hasattr(store, "finish"):
            store.finish()
        if plugin.id not in store.rows:
            return
        if not store.used_by(plugin.id) and getattr(self, "_ask", True):
            from PySide6.QtWidgets import QMessageBox

            from sprigcast.app import message

            if message.question(self, tr("Remove Plugin"), tr("Remove {name}?", name=tt(plugin.name)), go=tt("Remove")) \
                    != QMessageBox.StandardButton.Yes:
                return
        store.remove(plugin)

    def done(self, result: int) -> None:
        after, self._after = self._after, []
        super().done(result)
        for job in after:
            QTimer.singleShot(0, job)


CARD_H = 112  # (Petal) name and switch, the state line, the foot


def card_style() -> str:
    """(Petal pc-08) 12 px corners, a 1 px edge, the pane's shade; Get More the same, quieter."""
    return (f"QFrame#pluginCard {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
            f" border-radius: 12px; }}"
            f"QFrame#getMore {{ background: {theme.mix(theme.BG, theme.PANE_FILL, 0.5)};"
            f" border: 1px solid {theme.PANE_LINE}; border-radius: 12px; }}"
            f"QFrame#getMore:hover, QFrame#getMore:focus {{ background: {theme.PANE_FILL}; }}")


class _MoreCard(QFrame):
    """Get More: a quiet card with a plus; a click (or Space) opens the Store."""

    def __init__(self, picked):
        super().__init__()
        self._picked = picked
        self.setObjectName("getMore")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setMinimumSize(CARD_W, CARD_H)
        self.setAccessibleName(tt("Get More"))
        box = QVBoxLayout(self)
        box.setSpacing(4)
        box.addStretch(1)
        plus = QLabel("+")
        plus.setStyleSheet(f"color: {theme.TEXT}; font-size: 20px; font-weight: 500; background: transparent;"
                           f" border: none;")
        box.addWidget(plus, 0, Qt.AlignmentFlag.AlignHCenter)
        words = QLabel(tt("Get More"))
        words.setStyleSheet(f"color: {theme.TEXT}; font-weight: 700; background: transparent; border: none;")
        box.addWidget(words, 0, Qt.AlignmentFlag.AlignHCenter)
        box.addStretch(1)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self._picked()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._picked()
        else:
            super().keyPressEvent(event)


def _card_frame(icon: str, name: str, on, switched):
    """A card's frame: icon, name and (when it has one) its switch; the state line; an empty foot to fill."""
    from sprigcast.app.live_stage import Switch
    from sprigcast.app.menu_look import line_mark

    card = QFrame()
    card.setObjectName("pluginCard")
    card.setMinimumWidth(CARD_W)
    card.setMinimumHeight(CARD_H)
    box = QVBoxLayout(card)
    box.setContentsMargins(14, 12, 12, 12)
    box.setSpacing(6)
    top = QHBoxLayout()
    top.setSpacing(10)
    mark = QLabel()
    mark.setFixedSize(ICON + 4, ICON + 4)
    line_mark(mark, icon, ICON, theme.TEXT_BRIGHT)
    mark.setStyleSheet("background: transparent; border: none;")
    top.addWidget(mark)
    title = QLabel(name)
    title.setObjectName("pluginName")
    title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent; border: none;")
    title.setMinimumWidth(40)
    top.addWidget(title, 1)
    card.switch = None
    if on is not None:
        switch = card.switch = Switch()
        switch.setObjectName("pluginOn")
        switch.setChecked(bool(on))
        switch.setCursor(Qt.CursorShape.PointingHandCursor)
        switch.setAccessibleName(tr("{name} On", name=name))
        switch.toggled.connect(switched)
        top.addWidget(switch)
    box.addLayout(top)
    card.state = StateWords()
    box.addWidget(card.state)
    box.addStretch(1)
    foot = QHBoxLayout()
    foot.setSpacing(8)
    box.addLayout(foot)
    title.setToolTip(name)
    return card, foot


class StateWords(Short):
    """A card's state: quiet words, amber when something's missing, or a link to where the plugin is."""

    def __init__(self):
        super().__init__("")
        self.setObjectName("pluginState")
        self._go = None
        self.say("")

    def say(self, words: str, go=None, warn: bool = False) -> None:
        self.full, self._go = words, go
        ink = theme.WARN if warn else theme.TEXT if go else theme.MUTED
        line = f"QLabel:hover, QLabel:focus {{ color: {theme.TEXT_BRIGHT}; text-decoration: underline; }}" if go else ""
        self.setStyleSheet(f"QLabel {{ color: {ink}; background: transparent; border: none; }}" + line)
        self.setCursor(Qt.CursorShape.PointingHandCursor if go else Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus if go else Qt.FocusPolicy.NoFocus)
        self.setAccessibleName(words)
        self.setToolTip(tr("Show It in Build") if go else "")
        room = self.width() if self.testAttribute(Qt.WidgetAttribute.WA_Resized) else 10000
        self.setText(self.fontMetrics().elidedText(words, Qt.TextElideMode.ElideRight, room))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._go is not None and event.button() == Qt.MouseButton.LeftButton \
                and self.rect().contains(event.position().toPoint()):
            self._go()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if self._go is not None and event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._go()
        else:
            super().keyPressEvent(event)


def places_of(col, source_ids) -> dict[str, list]:
    """{leaf id: [(bloom, viewers see it there)]}: every bloom each leaf is in, however deep in sprigs, the ones on
    air first. Not seen: the sprig it's in (or one round that) is hidden in that bloom. Each bloom is walked once."""
    wanted = set(source_ids)
    configs, scenes = {s.id: s for s in col.sources}, {s.id: s for s in col.scenes}
    on_air = [scenes[i] for i in (col.active_scenes or {}).values() if i in scenes]
    found: dict[str, list] = {}
    for bloom in on_air + [s for s in col.scenes if s.kind == "show" and s not in on_air]:
        here: dict[str, bool] = {}
        stack, walked = [(bloom, True)], {}
        while stack:
            scene, seen = stack.pop()
            if scene is None or walked.get(scene.id, False) or (scene.id in walked and not seen):
                continue
            walked[scene.id] = seen
            for item in scene.items:
                if item.source in wanted:  # (the leaf's own eye is its switch)
                    here[item.source] = here.get(item.source, False) or seen
                config = configs.get(item.source)
                part = col.part_of(config) if config is not None else None
                if part is not None:
                    stack.append((col.shape_for(part, scene.canvas), seen and item.visible))
        for leaf, seen in here.items():
            found.setdefault(leaf, []).append((bloom, seen))
    return found


def _foot_button(words: str, name: str = "") -> QPushButton:
    """A raised plain button (Settings, a plugin's own)."""
    button = QPushButton(words)
    if name:
        button.setObjectName(name)
    button.setStyleSheet(theme.button_style(14, "5px 14px"))  # (Petal) the plain raised button: slate means close
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def own_name(file_name: str) -> str:
    """A plugin you made: its NAME if it gives one, else its file's name in Title Case ("my_counter.py": My Counter)."""
    import sys

    stem = file_name.removesuffix(".py")
    given = getattr(sys.modules.get(f"sprigcast_plugin_{stem}"), "NAME", None)
    return str(given) if isinstance(given, str) and given.strip() else stem.replace("_", " ").replace("-", " ").title()


def plugin_kind(plugin_id: str) -> str | None:
    """The leaf kind a store plugin adds, once it's loaded: never a part it adds beside it (menu_hidden). Kinds are
    sorted, and "clip_frame" came before "clip_player": Add on Random Clip Player opened the frame's empty
    settings, and would have added a bare frame (Lichen, build 15)."""
    from sprigcast.core.source import known_kinds, source_class

    module = f"sprigcast_plugin_{plugin_id}"
    mine = [k for k in known_kinds() if getattr(source_class(k), "__module__", "") == module]
    return next((k for k in mine if not getattr(source_class(k), "menu_hidden", False)), mine[0] if mine else None)


def current_bloom(col) -> str | None:
    """The bloom on air on the main canvas, else the first bloom."""
    if col is None:
        return None
    shows = {s.id for s in col.scenes if s.kind == "show"}
    on = [i for i in (col.active_scenes or {}).values() if i in shows]
    return on[0] if on else next(iter(s.id for s in col.scenes if s.kind == "show"), None)


def plugin_icon(plugin) -> str:
    from sprigcast.app.plugin_store_page import tile_of

    return tile_of(plugin)[0]


def plugin_tools(plugin_id: str) -> list:
    """The Tools entries (register_tool) a plugin brought: shown on its card now, not in a Tools sub-menu."""
    from sprigcast import plugin_hooks

    module = (f"sprigcast_plugin_{plugin_id}", f"sprigcast.store.{plugin_id}")
    mine = {label for label, fn in plugin_hooks._TOOLS if getattr(fn, "__module__", "") in module}
    return [(label, fn) for label, fn in plugin_hooks.tools() if label in mine]


def tool_class(plugin_id: str):
    """A "Tool" plugin's class (its module's TOOL): its defaults, cards and steps as a leaf's class gives them, with
    load_settings() -> dict and save_settings(dict), and page_buttons ((words, classmethod name taking the window),)."""
    import sys

    for name in (f"sprigcast_plugin_{plugin_id}", f"sprigcast.store.{plugin_id}"):
        tool = getattr(sys.modules.get(name), "TOOL", None)
        if tool is not None:
            return tool
    return None


def open_plugins(window, page: str = "yours", find: str = "") -> PluginsWindow:
    """Tools › Plugins (page "yours" or "store"); find: the Store searched for that plugin."""
    from sprigcast.app.modal import modal

    card = PluginsWindow(window, page)
    card._find = find  # the Store searched for that plugin once it's made
    modal(card)
    after_closing(window, card)
    return card


def after_closing(window, card: PluginsWindow) -> None:
    """What waits for the window to close: Settings for a sign-in, held updates."""
    if card.wants_sign_in:  # a plugin needing a sign-in: Settings › Going Live › Destinations
        QTimer.singleShot(0, lambda: window._open_settings("Stream"))
    updates = getattr(window, "_plugin_updates", None)
    if updates is not None:
        updates()  # an Update pressed while on air waits until the stream and recording stop
