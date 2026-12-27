"""Tools › Plugins (0.7 batch 2, user OK 2026-12-22): the Plugin Store, your plugins, and a page for each one you
added, in one window with a rail like Settings and Sound.

- Store: the Plugin Store as it was (app/plugin_store_page.PluginStorePage): shelves, cards, Add, Remove, Update.
- Your Plugins: what you added, each with its tile, what it adds and its version, a way to its page, and the
  plugins you made yourself (.py files in the plugins folder).
- A plugin's page: its tile, name and what it is, where it shows (the leaves made with it and the bloom each
  shows in), its settings (the plugin's own steps pop-up, with its Preview, as from its leaf), Preview (its own
  moments, played on the canvas once this window closes: never while live or recording), and Remove.

Only what's real: no on/off switch a plugin doesn't have, no made-up numbers. Pages are made when first opened,
and the store's list is read on a worker after the window shows."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.rail_window import RULE, RailWindow
from sprigcast.core.lang import tr, tt

TILE = 52
PLUGIN = "p:"  # a plugin's page key: "p:" + its id


class PluginsWindow(RailWindow):
    TITLE = "Plugins"
    ICON = "plug"
    SIZE = (1240, 820)
    BASE = (("store", "Store", "plug"), ("yours", "Your Plugins", "plugleaf"))
    EDGE_PAGES = frozenset({"store", "yours"})

    def __init__(self, window, page: str = "store", parent: QWidget | None = None, known=None):
        """window: the main window (its plugins folder, garden, previews). known: (the store's plugins, their
        installed versions) when already read; else read on a worker once the window shows."""
        from sprigcast.app import plugin_store_page as psp

        self.window_ = window
        self.wants_sign_in = False
        self.changed_any = False
        self._known = known  # read on a worker once the window shows (a file read per plugin: 113-167 ms on the PC)
        self.PAGES = self.BASE + self._plugin_rows()
        self._psp = psp
        super().__init__(page, parent or window)
        self._after: list = []  # what runs once the window has closed (a preview, Settings for a sign-in)

    # What's added ---------------------------------------------------------------------------------------------

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._known is None and not getattr(self, "_reading", False):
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
        self._refresh_rail(read=False)
        holder = getattr(self, "_store_holder", None)
        if holder is not None and getattr(self, "store", None) is None:
            self._make_store(holder)

    def added(self) -> list:
        plugins, versions = self._known if self._known is not None else ([], {})
        return [p for p in plugins if versions.get(p.id) is not None]

    def _plugin_rows(self) -> tuple:
        from sprigcast.app.plugin_store_page import tile_of

        rows = tuple((PLUGIN + p.id, p.name, tile_of(p)) for p in sorted(self.added(), key=lambda p: p.name.lower()))
        return ((RULE,) + rows) if rows else ()

    def _refresh_rail(self, read: bool = True) -> None:
        """A plugin added or removed in the Store (or the store's list just read): the rail follows at once."""
        if read:
            self._known = self._psp.read_store(getattr(self.window_, "plugins_dir", None))
        wanted = self.BASE + self._plugin_rows()
        have = {p[0] for p in self.PAGES if p != RULE}
        keep = {p[0] for p in wanted if p != RULE}
        for key in have - keep:  # removed: its line, holder and page go
            row = self._row_of(key)
            if row is not None:
                self.rail.takeItem(self.rail.row(row))
            holder = self._holders.pop(key, None)
            if holder is not None:
                self.stack.removeWidget(holder)
                holder.deleteLater()
            self._built.pop(key, None)
        # the dividers: taken out and put back where the new list has them
        for i in range(self.rail.count() - 1, -1, -1):
            if not self.rail.item(i).data(Qt.ItemDataRole.UserRole):
                self.rail.takeItem(i)
        self.PAGES = wanted
        for at, entry in enumerate(wanted):
            if entry == RULE:
                from PySide6.QtWidgets import QListWidgetItem

                from sprigcast.app.rail_window import _Rule

                row = QListWidgetItem()
                row.setFlags(Qt.ItemFlag.NoItemFlags)
                row.setSizeHint(QSize(0, 27))  # (as RailWindow: 25 left the line 0 px tall, Petal set 4)
                self.rail.insertItem(at, row)
                self.rail.setItemWidget(row, _Rule())
            elif entry[0] not in have:
                self._add_rail_row(entry, at)
        self.keys = [p[0] for p in wanted if p != RULE]
        compact, self._compact = self._compact, None
        self._set_compact(bool(compact))
        if "yours" in self._built:
            self._fill_yours()

    def _plugin(self, plugin_id: str):
        return next((p for p in self.added() if p.id == plugin_id), None)

    def leaves_of(self, plugin_id: str) -> list:
        """The garden's leaves made with this plugin."""
        from sprigcast.core.source import known_kinds, source_class

        module = f"sprigcast_plugin_{plugin_id}"
        kinds = {k for k in known_kinds() if getattr(source_class(k), "__module__", "") == module}
        sources = getattr(getattr(self.window_, "collection", None), "sources", None) or []
        return [s for s in sources if s.kind in kinds]

    # Pages ----------------------------------------------------------------------------------------------------

    def make_page(self, key: str) -> QWidget:
        if key.startswith(PLUGIN):
            return self._plugin_page(key[len(PLUGIN):])
        return super().make_page(key)

    store = None

    def page_store(self) -> QWidget:
        """The Store, made once its list is read (a moment after the window shows)."""
        holder = self._store_holder = QWidget()
        QVBoxLayout(holder).setContentsMargins(0, 0, 0, 0)
        if self._known is not None:
            self._make_store(holder)
        return holder

    def _make_store(self, holder: QWidget) -> None:
        from sprigcast.app.settings_window import _scrolled

        w = self.window_
        folder = getattr(w, "_open_plugins_folder", None) if getattr(w, "plugins_dir", None) is not None else None
        self.store = self._psp.PluginStorePage(
            getattr(w, "plugins_dir", None), getattr(w, "plugin_report", None), folder, getattr(w, "collection", None),
            on_air=getattr(w, "streaming", None) is not None or getattr(w, "recording", None) is not None,
            known=self._known)
        self.store.changed.connect(self._store_changed)
        self.store.sign_in.connect(self._sign_in)
        mine = self.store.mine.parentWidget()  # (Your Plugins › Made by You has them: not twice)
        if mine is not None and mine is not self.store.browse:
            mine.hide()
        from sprigcast.app.rail_window import edge_page

        scroll, page = edge_page()  # (0.8 flat, Petal set 5) the store's bars and grid run to the pane's edges
        page.layout().addWidget(self.store)
        holder.layout().addWidget(scroll)
        self._sw.line_up_labels(self.store)
        if getattr(self, "_find", ""):
            self.store.search.setText(self._find)

    def _store_changed(self) -> None:
        self.changed_any = True
        changed = getattr(self.window_, "_fill_more_menu", None)
        if changed is not None:
            changed()
        whole = getattr(self.window_, "_send_whole", None)
        if whole is not None:
            whole()  # a removed plugin's sources stop now (and an added one's start), not at the next restart
        QTimer.singleShot(0, self, self._refresh_rail)

    def _sign_in(self) -> None:
        self.wants_sign_in = True
        self.accept()

    def page_yours(self) -> QWidget:
        from PySide6.QtWidgets import QScrollArea

        # (0.8 flat, Petal set 4) tinted bars and flat rows to the pane's edges, as one scrolling page
        self._yours = QWidget()
        self._yours.setObjectName("flatYours")
        self._yours.setStyleSheet("#flatYours { background: transparent; }")
        box = QVBoxLayout(self._yours)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self._fill_yours()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget"
                             " { background: transparent; }")
        scroll.setWidget(self._yours)
        return scroll

    def _fill_yours(self) -> None:
        from sprigcast.app import card as card_parts
        from sprigcast.app.empty import EmptyState

        box = self._yours.layout()
        while box.count():
            item = box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        added = sorted(self.added(), key=lambda p: p.name.lower())
        section, rows = card_parts.flat_section("From the Store", spacing=0, margins=(0, 0, 0, 0))
        section.bar.setStyleSheet(section.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        if added:
            line = card_parts.flat_bar_row(section)
            line.addStretch(1)
            count = QLabel(tr("{n} Installed", n=len(added)))
            count.setStyleSheet(f"color: {theme.MUTED}; font-weight: 700; background: transparent; border: none;"
                                f" padding: 0px;")
            line.addWidget(count)
        if not added:
            empty = QWidget()
            pad = QVBoxLayout(empty)
            pad.setContentsMargins(24, 12, 20, 12)
            pad.addWidget(EmptyState("No plugins added yet. The Store has alerts, chat games, timers and more.",
                                     tt("Open the Store"), lambda: self.open_page("store"), green=True))
            rows.addWidget(empty)
        for i, plugin in enumerate(added):
            rows.addWidget(self._yours_row(plugin, last=i == len(added) - 1))
        box.addWidget(section)
        box.addWidget(self._own_card())
        box.addStretch(1)

    def _yours_row(self, plugin, last: bool = False) -> QWidget:
        from sprigcast.app.plugin_store_page import tile_of

        name, kind = tile_of(plugin)
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.RichText)
        what = tt("Overlay") if plugin.adds == "Source" else tt(plugin.adds)
        label.setText(f"<b>{_html(plugin.name)}</b>&nbsp;&nbsp;<span style='color:{theme.MUTED}'>{_html(what)} · "
                      f"{tr('Version {value}', value=plugin.version)}</span>")
        open_it = QPushButton(tt("Open"))
        open_it.setObjectName("openPlugin")
        open_it.setStyleSheet(theme.SMALL_PILL_STYLE + theme.APPLY_COLORS)
        open_it.setCursor(Qt.CursorShape.PointingHandCursor)
        open_it.setAutoDefault(False)
        open_it.clicked.connect(lambda _=False, k=PLUGIN + plugin.id: self.open_page(k))
        from PySide6.QtWidgets import QFrame

        row = QFrame()
        row.setObjectName("flatPluginRow")  # (0.8 flat) a flat row over a hairline, edge to edge
        under = "" if last else f" border-bottom: 1px solid {theme.PANE_LINE};"  # (the next bar draws the last line)
        row.setStyleSheet(f"#flatPluginRow {{ background: transparent; border: none;{under} }}")
        h = QHBoxLayout(row)
        h.setContentsMargins(24, 7, 20, 7)  # (flat_section's bar words sit 24 px in)
        h.setSpacing(12)
        tile = QLabel()
        from sprigcast.app.menu_look import line_mark

        line_mark(tile, name, 22)  # (user 12-27 "the simple ones") its plain line icon, not a coloured tile
        tile.setStyleSheet("background: transparent; border: none;")
        label.setStyleSheet("background: transparent; border: none;")
        h.addWidget(tile)
        h.addWidget(label, 1)
        h.addWidget(open_it)
        return row

    def _own_card(self) -> QWidget:
        """Plugins you made yourself (.py files in the plugins folder), as the Store said before."""
        from sprigcast.app import card as card_parts

        section, box = card_parts.flat_section("Made by You", spacing=6, margins=(24, 12, 20, 14))
        report = getattr(self.window_, "plugin_report", None)
        store = {f"{p.id}.py" for p in (self._known[0] if self._known is not None else [])}
        lines = []
        if report is not None:
            lines = [f"<span style='color:{theme.ACCENT}'>✓</span>&nbsp; {_html(name)}"
                     for name in report.loaded if name not in store]
            lines += [f"<span style='color:{theme.BAD}'>✗</span>&nbsp; {_html(name)}: {_html(str(error))}"
                      for name, error in report.failed.items() if name not in store]
        text = QLabel("<br>".join(lines) if lines else tr("None yet."))
        text.setTextFormat(Qt.TextFormat.RichText)
        text.setWordWrap(True)
        text.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        box.addWidget(text)
        hint = QLabel(tr("Made your own? Put its .py file in the plugins folder and restart SprigCast. Plugins can do "
                         "anything SprigCast can, so only add ones you trust."))
        hint.setWordWrap(True)
        hint.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
        box.addWidget(hint)
        folder = getattr(self.window_, "_open_plugins_folder", None)
        if folder is not None and getattr(self.window_, "plugins_dir", None) is not None:
            # (Petal set 3/4) Open Plugins Folder rides on the "Made by You" bar
            button = QPushButton(tt("Open Plugins Folder"))
            button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.CANCEL_COLORS + card_parts.BAR_BUTTON)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            button.clicked.connect(folder)
            line = card_parts.flat_bar_row(section)
            line.addStretch(1)
            line.addWidget(button)
        return section

    def _plugin_page(self, plugin_id: str) -> QWidget:
        from sprigcast.app.settings_window import _page, _scrolled

        plugin = self._plugin(plugin_id)
        page = _page(stretch=False)
        box = page.layout()
        if plugin is None:
            return _scrolled(page)
        box.addWidget(self._head_card(plugin))
        tool = tool_class(plugin.id) if plugin.adds == "Tool" else None
        box.addWidget(self._tool_card(plugin, tool) if tool is not None else self._shows_card(plugin))
        box.addStretch(1)
        return _scrolled(page)

    def _head_card(self, plugin) -> QGroupBox:
        from sprigcast.app.plugin_store_page import tile_of

        card = QGroupBox()
        card.setObjectName("pluginHead")
        card.setStyleSheet("#settingsWindow QGroupBox#pluginHead { padding: 18px 18px 18px 18px; }")
        row = QHBoxLayout(card)
        row.setSpacing(16)
        name, kind = tile_of(plugin)
        tile = QLabel()
        from sprigcast.app.menu_look import line_mark

        tile.setFixedSize(TILE, TILE)
        line_mark(tile, name, 36)  # (user 12-27 "the simple ones") its plain line icon, not a coloured tile
        tile.setStyleSheet("background: transparent;")
        row.addWidget(tile, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(4)
        title = QLabel(plugin.name)
        font = title.font()
        font.setPixelSize(20)
        font.setWeight(font.Weight.Black)
        title.setFont(font)
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        words.addWidget(title)
        what = tt("Overlay") if plugin.adds == "Source" else tt(plugin.adds)
        sub = QLabel(f"{what} · {tr('Version {value}', value=plugin.version)}"
                     + (f" · {plugin.works_with}" if plugin.works_with else ""))
        sub.setWordWrap(True)
        sub.setStyleSheet(theme.MUTED_STYLE + "; background: transparent; font-weight: 700;")
        words.addWidget(sub)
        if plugin.about:
            about = QLabel(plugin.about)
            about.setWordWrap(True)
            about.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")
            words.addWidget(about)
        row.addLayout(words, 1)
        remove = QPushButton(tt("Remove"))
        remove.setObjectName("removePlugin")
        remove.setStyleSheet(theme.REMOVE_PILL)
        remove.setCursor(Qt.CursorShape.PointingHandCursor)
        remove.setAutoDefault(False)
        remove.clicked.connect(lambda _=False, p=plugin: self._remove(p))
        row.addWidget(remove, 0, Qt.AlignmentFlag.AlignTop)
        return card

    def _shows_card(self, plugin) -> QGroupBox:
        """Where it shows: each leaf made with it, its bloom, its Settings and Preview."""
        from sprigcast.app.phone_camera import blooms_of
        from sprigcast.app.settings_parts import SetRow

        card = QGroupBox(tt("Where It Shows"))
        box = QVBoxLayout(card)
        box.setSpacing(8)
        leaves = self.leaves_of(plugin.id)
        if not leaves:
            note = QLabel(tr("Not on screen yet. In Build, + beside Sprigs › Plugins › {name} puts it in its own sprig.",
                             name=plugin.name) if plugin.adds == "Source" else
                          tr("It works across SprigCast: nothing to put on screen."))
            note.setWordWrap(True)
            note.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
            box.addWidget(note)
            return card
        blooms = blooms_of(self.window_.collection, [s.id for s in leaves])
        for leaf in leaves:
            where = blooms.get(leaf.id)
            name = QLabel(f"<b>{_html(leaf.name)}</b> · {_html(where) if where else tr('Not in a Bloom')}")
            name.setTextFormat(Qt.TextFormat.RichText)
            buttons = QWidget()
            buttons.setStyleSheet("background: transparent;")
            line = QHBoxLayout(buttons)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(8)
            preview = self._preview_button(leaf)
            if preview is not None:
                line.addWidget(preview)
            settings = QPushButton(tt("Settings"))
            settings.setObjectName("pluginSettings")
            settings.setStyleSheet(theme.SMALL_PILL_STYLE + theme.APPLY_COLORS)
            settings.setCursor(Qt.CursorShape.PointingHandCursor)
            settings.setAutoDefault(False)
            settings.setToolTip(tr("Its steps and Preview, as from its leaf in Build"))
            settings.clicked.connect(lambda _=False, c=leaf: self._settings(c))
            line.addWidget(settings)
            box.addWidget(SetRow(name, buttons))
        return card

    def _tool_card(self, plugin, tool) -> QGroupBox:
        """(user 12-27, Critter Faces) a plugin that puts nothing on screen: its settings live here, not on a leaf.
        Settings opens the same pop-up a leaf's gear does; the plugin's own page_buttons sit beside it."""
        card = QGroupBox(tt("Settings"))
        line = QHBoxLayout(card)
        line.setSpacing(8)
        settings = QPushButton(tt("Settings"))
        settings.setObjectName("toolSettings")
        settings.setStyleSheet(theme.SMALL_PILL_STYLE + theme.APPLY_COLORS)
        settings.setCursor(Qt.CursorShape.PointingHandCursor)
        settings.setAutoDefault(False)
        settings.clicked.connect(lambda _=False: self._tool_settings(plugin, tool))
        line.addWidget(settings)
        for words, method in tuple(getattr(tool, "page_buttons", None) or ()):
            button = QPushButton(tt(words))
            button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.RESET_COLORS)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, m=method: getattr(tool, m)(self.window_))
            line.addWidget(button)
        line.addStretch(1)
        return card

    def _tool_settings(self, plugin, tool) -> bool:
        """Its pop-up, filled from tool.load_settings() and saved with tool.save_settings(dict) on Save."""
        from sprigcast.app.modal import modal
        from sprigcast.app.settings_dialog import SettingsDialog

        defaults = dict(getattr(tool, "defaults", None) or {})
        try:
            before = dict(tool.load_settings() or {})
        except Exception:  # noqa: BLE001 (its saved settings unreadable: it opens on its defaults)
            before = {}
        dialog = SettingsDialog(plugin.name, defaults, {**defaults, **before}, self, cls=tool,
                                collection=getattr(self.window_, "collection", None))
        if not modal(dialog):
            return False
        tool.save_settings(dialog.to_save(before))
        self.changed_any = True
        return True

    def _preview_button(self, leaf) -> QPushButton | None:
        """Preview ▾: the plugin's own moments (as its right-click Preview), played once this window closes."""
        from sprigcast.app.source_preview import simulations_of
        from sprigcast.core.source import source_class

        cls = source_class(leaf.kind)
        sims = simulations_of(cls, {**(getattr(cls, "defaults", None) or {}), **leaf.settings}) if cls else []
        if not sims:
            return None
        button = QPushButton(tt("Preview") + "  ▾")
        button.setObjectName("pluginPreview")
        button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.TEST_COLORS)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAutoDefault(False)
        w = self.window_
        on_air = getattr(w, "streaming", None) is not None or getattr(w, "recording", None) is not None
        button.setEnabled(not on_air)
        button.setToolTip(tr("Not while live or recording: viewers would see it") if on_air else
                          tr("Plays it on the canvas, with made-up names"))
        from sprigcast.app.preview_menu import _fill

        menu = QMenu(button)
        _fill(menu, leaf.id, sims, self._preview)  # the same list as its right-click Preview
        button.setMenu(menu)
        return button

    def _preview(self, source_id: str, simulation: str) -> None:
        play = getattr(self.window_, "preview_plugin", None)
        if play is not None:
            self._after.append(lambda: play(source_id, simulation))
        self.accept()

    def _settings(self, config) -> None:
        edit = getattr(self.window_, "_edit_source_settings", None)
        if edit is not None:
            edit(config)
            self.changed_any = True

    def _remove(self, plugin) -> None:
        if "store" not in self._built:
            self.ensure("store")
        store = self.store
        if store is None:
            return
        if hasattr(store, "finish"):
            store.finish()
        if plugin.id in store.rows:
            store.remove(plugin)

    def done(self, result: int) -> None:
        after, self._after = self._after, []
        super().done(result)
        for job in after:
            QTimer.singleShot(0, job)


def tool_class(plugin_id: str):
    """A "Tool" plugin's class (its module's TOOL): its defaults, cards and steps as a leaf's class gives them, with
    load_settings() -> dict and save_settings(dict), and page_buttons ((words, classmethod name taking the window),)."""
    import sys

    for name in (f"sprigcast_plugin_{plugin_id}", f"sprigcast.store.{plugin_id}"):
        tool = getattr(sys.modules.get(name), "TOOL", None)
        if tool is not None:
            return tool
    return None


def _html(text: str) -> str:
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def open_plugins(window, page: str = "store", find: str = "") -> PluginsWindow:
    """Tools › Plugins (page "store", "yours", or "p:<id>"); find: the Store searched for that plugin."""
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
