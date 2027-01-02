"""The Gardens and Paths menus, and switching between them (see core/gardens.py for what they are).

    Gardens                       Paths
      New…                          New…
      Duplicate…                    Duplicate…
      Rename…                       Rename…
      Remove                        Remove
      Import…                       Import…
      Export…                       Export…
      ─────────                     ─────────
      Missing files…                ✓ Main
      ─────────                       Recording only
      Gaming                          Twitch only
      ✓ Main
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, QObject, QStandardPaths, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import card as popups
from sprigcast.app import message as msgbox
from sprigcast.app import theme
from sprigcast.app.modal import modal
from sprigcast.app.terms import COLLECTION, COLLECTIONS, PROFILE, PROFILES, cap
from sprigcast.core import convert, pack
from sprigcast.core.gardens import (
    Shelf,
    ShelfError,
    exports_folder,
    file_name,
    find_in_folder,
    missing_files,
    replace_file,
)
from sprigcast.core.lang import tr, tt

if TYPE_CHECKING:
    from sprigcast.app.main_window import MainWindow

log = logging.getLogger(__name__)


# A pop-up that only asks a question and keeps nothing of the garden ("Help improve SprigCast?") sets this on
# itself: gardens and paths can still be switched from apps and hotkeys while it is open (PC test, 2026-11-21).
FREE_OF_GARDEN = "free_of_garden"


def open_windows_holding_garden() -> list[str]:
    """The titles of the pop-ups open now that may hold the garden on screen (Settings saves into it), topmost
    first. A pop-up marked FREE_OF_GARDEN doesn't count."""
    found = []
    top = QApplication.activeModalWidget()
    others = [w for w in QApplication.topLevelWidgets() if w is not top and w.isVisible() and w.isModal()]
    for widget in ([top] if top is not None else []) + others:
        if widget.property(FREE_OF_GARDEN):
            continue
        heading = getattr(widget, "heading", None)
        title = heading.text() if heading is not None and hasattr(heading, "text") else ""
        if not title or "<" in title:
            title = widget.windowTitle()
        found.append("" if not title or title.startswith("SprigCast") else title)  # the app's own name says nothing
    return found

SHELF_HOTKEYS = ("garden:", "path:")  # hotkeys that switch gardens and paths
WORDS = {"garden": (COLLECTION, COLLECTIONS), "path": (PROFILE, PROFILES)}


class _GardenChip(QToolButton):
    """The header's garden and path button: its parts are labels in a layout, so its size is the layout's."""

    words = ""

    def text(self) -> str:  # "Garden  ·  Path": kept for readers, never drawn (the labels show the names)
        return self.words

    def setText(self, text: str) -> None:  # noqa: N802 (Qt)
        self.words = text
        self.setAccessibleName(text.replace("&&", "&"))

    def sizeHint(self):  # noqa: N802 (Qt)
        return self.layout().sizeHint().expandedTo(super().sizeHint()) if self.layout() else super().sizeHint()

    def minimumSizeHint(self):  # noqa: N802 (Qt)
        return self.sizeHint()


# A winding trail (user 2026-12-04: "give the path an icon as well same like the garden"): a warm earth path with
# a pale dashed middle, between two tufts of grass, on the same pale badge as the garden's leaf.
_TRAIL = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
          '<path d="M5 21.5C6.8 16.8 13.4 16.2 12.6 11.6C12.1 8.8 9.6 7.6 10.6 3.2H12.6C12.2 7 15.9 8.6 16.4 11.8'
          'C17.2 16.8 12.6 17.6 13.6 21.5Z" fill="#c48745" stroke="#8a5523" stroke-width="0.9"'
          ' stroke-linejoin="round"/>'
          '<path d="M9.4 20.6C10.6 17.6 15 16.6 14.5 11.8C14.2 9.2 11.6 7.8 11.6 4.4" fill="none" stroke="#f6e2b8"'
          ' stroke-width="1.1" stroke-linecap="round" stroke-dasharray="1.5 1.9"/>'
          '<path d="M3.6 15.4l.8-2.6.8 2.6M5.4 15.4l.6-1.8.6 1.8M17.8 20.4l.8-2.6.8 2.6M17.4 7.2l.6-2 .6 2"'
          ' fill="none" stroke="#2f9a4e" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/></svg>')
_PATH_ICONS: dict = {}


def path_icon(box: int = 26, badge: str = "") -> QIcon:
    """The path's badge, drawn like herb_icon(badge=...): sharp at every screen scale, drawn once."""
    key = (box, badge)
    if key in _PATH_ICONS:
        return _PATH_ICONS[key]
    from PySide6.QtCore import QByteArray
    from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
    from PySide6.QtSvg import QSvgRenderer

    art = QSvgRenderer(QByteArray(_TRAIL.encode()))
    made = QIcon()
    for ratio in (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0):
        pix = QPixmap(round(box * ratio), round(box * ratio))
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if badge:
            p.setPen(QPen(QColor(theme.shade(badge, -0.3)), ratio))
            p.setBrush(QColor(theme.mix(badge, "#ffffff", 0.88)))
            p.drawEllipse(round(ratio), round(ratio), round((box - 2) * ratio), round((box - 2) * ratio))
        inset = box * 0.16 * ratio
        from PySide6.QtCore import QRectF

        art.render(p, QRectF(inset, inset, pix.width() - 2 * inset, pix.height() - 2 * inset))
        p.end()
        pix.setDevicePixelRatio(ratio)
        made.addPixmap(pix)
    _PATH_ICONS[key] = made
    return made


def herb_icon(size: int = 16, box: int = 24, badge: str = "") -> QIcon:
    """The garden chip's leaf: the very one in the V1 mockup (data/herb.png, drawn from Noto Color Emoji's herb,
    OFL), its own colours in every theme. Scaled once per screen scale, so it stays sharp; it sits in the middle of
    a clear `box`, the size a toolbar gives its buttons' icons, so the toolbar never stretches it."""
    from importlib import resources

    from PySide6.QtGui import QPainter, QPixmap
    made = QIcon()
    with resources.as_file(resources.files("sprigcast.data").joinpath("herb.png")) as path:
        full = QPixmap(str(path))
    if full.isNull():
        from sprigcast.app import icons

        return icons.icon("leaf", theme.ACCENT, size)
    for ratio in (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0):
        side = round(size * ratio)
        leaf = full.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        gap = 4 if badge else 0  # (badge) a little room after it, before the names
        pix = QPixmap(round((box + gap) * ratio), round(box * ratio))
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        if badge:  # the leaf on its own round badge (the Gardens picker's first part, user 2026-12-04)
            from PySide6.QtGui import QColor, QPen
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(theme.shade(badge, -0.3)), ratio))
            p.setBrush(QColor(theme.mix(badge, "#ffffff", 0.88)))
            p.drawEllipse(round(ratio), round(ratio), round((box - 2) * ratio), round((box - 2) * ratio))
        p.drawPixmap((round(box * ratio) - leaf.width()) // 2, (pix.height() - leaf.height()) // 2, leaf)
        p.end()
        pix.setDevicePixelRatio(ratio)
        made.addPixmap(pix)
    return made


class GardenControl:
    """Owns the Shelf for a window and does every garden and path change (menus and the API)."""

    def __init__(self, window: MainWindow, shelf: Shelf):
        self.w = window
        self.shelf = shelf
        self.last_notes: list[str] = []  # what the last import couldn't bring over
        self.working = False  # packing or unpacking in the background: no switching meanwhile
        from sprigcast.app import hotkeys

        hotkeys.shelf_actions = self.hotkey_actions

    def hotkey_actions(self) -> list[tuple[str, str]]:
        return [*((f"garden:{g.id}", f"{cap(COLLECTION)}: {g.name}") for g in self.shelf.gardens()),
                *((f"path:{p.id}", f"{cap(PROFILE)}: {p.name}") for p in self.shelf.paths())]

    # What the API sees --------------------------------------------------------------------------

    def lists(self) -> dict:
        return {"garden": self.shelf.garden().name, "gardens": [g.name for g in self.shelf.gardens()],
                "path": self.shelf.path().name, "paths": [p.name for p in self.shelf.paths()]}

    def do(self, kind: str, op: str, name: str = "", new_name: str = "") -> str | None:
        """op: switch, new, duplicate, rename or remove. Returns a problem in plain words, or None."""
        problem = self.blocked()
        if problem:
            return problem
        try:
            if op == "switch":
                return self.switch(kind, name)
            if op in ("new", "duplicate"):
                copy = self.shelf.find(kind, name) if op == "duplicate" else None
                self._new(kind, new_name if op == "duplicate" else name, copy)
            elif op == "rename":
                self.shelf.rename(kind, name, new_name)
            elif op == "remove":
                self.shelf.remove(kind, name)
            else:
                return f"Can't {op} a {kind}."
        except ShelfError as exc:
            return str(exc)
        except OSError as exc:
            return f"Couldn't save it: {exc.strerror or exc}"
        self._changed()
        return None

    # Switching ----------------------------------------------------------------------------------

    def busy(self) -> bool:
        return self.w.streaming is not None or self.w.recording is not None

    def blocked(self) -> str | None:
        """Why a hotkey or the API can't change gardens or paths right now (None when it can)."""
        if self.working:
            return "Wait for the pack to finish."
        holding = open_windows_holding_garden()
        if holding:  # e.g. Settings, which saves into the garden on screen
            return f"Close the open window first ({holding[0]})." if holding[0] else "Close the open window first."
        return None

    def switch(self, kind: str, wanted: str) -> str | None:
        if self.working:
            return "Wait for the pack to finish."
        try:
            entry = self.shelf.find(kind, wanted)
        except ShelfError as exc:
            return str(exc)
        current = self.shelf.garden() if kind == "garden" else self.shelf.path()
        if entry.id == current.id:
            return None
        return self._switch_garden(entry.id) if kind == "garden" else self._switch_path(entry.id)

    def _forget_undo(self, text: str | None = None) -> None:
        """text: the garden as it is now, when already written out (a switch just did): not written out again,
        304 ms on the window's thread for a big garden while live (PC, 2026-11-21)."""
        self.w._undo.clear()
        self.w._redo.clear()
        self.w._undo_current = text if text is not None else self.w.collection.to_text()

    def earlier_versions(self) -> list[tuple[Path, str]]:
        """The open garden's earlier versions, newest first: (file, words for the menu)."""
        from sprigcast.core import backups

        return backups.versions(Path(self.w.scenes_path))

    def restore_earlier(self, copy: Path) -> str | None:
        """Put an earlier version of the open garden back (Gardens > Restore Earlier Version). What it holds now
        is kept as the last save first, so restoring can be undone the same way. Returns a problem, or None."""
        from sprigcast.core.scene import SceneCollection

        w = self.w
        if self.busy():
            return f"Stop streaming and recording to restore an earlier version of this {COLLECTION}."
        try:
            earlier = SceneCollection.load(copy)
        except (OSError, ValueError) as exc:
            log.warning("gardens: %s can't be read (%s)", copy.name, exc)
            return "That copy can't be read."
        earlier.hotkeys = {**{k: v for k, v in earlier.hotkeys.items() if not k.startswith(SHELF_HOTKEYS)},
                           **{k: v for k, v in w.collection.hotkeys.items() if k.startswith(SHELF_HOTKEYS)}}
        w.collection.save(w.scenes_path)  # (the save before this one becomes the last good copy)
        text = earlier.to_text()
        w._restore_state(text, saved=False)
        w.collection.save(w.scenes_path, text)
        self._forget_undo(text)
        w.live_panel.show_scenes(w.collection)
        w.hotkeys.apply(w.collection.hotkeys)
        w._chat_sources_changed()
        self._changed()
        log.info("gardens: restored %s", copy.name)
        return None

    def _switch_path(self, entry_id: str) -> str | None:
        w = self.w
        if self.busy():
            return f"Stop streaming and recording to change {PROFILE}."
        from sprigcast.core import memory_map

        memory_map.switched()
        clips = w._clip_key()
        self.shelf.use_path(entry_id, w.collection)
        w._changed()
        self._forget_undo()  # undo never crosses a switch: the path list would disagree
        w._refresh_stream_boxes()
        w._restart_clips_if_changed(clips)
        self._changed()
        return None

    def _switch_garden(self, entry_id: str) -> str | None:
        w = self.w
        began = time.perf_counter()
        from sprigcast.core import memory_map

        memory_map.switched()
        dock = getattr(w, "_dock_canvas", None)
        if dock is not None:  # a popped-out canvas belongs to the garden you're leaving
            dock()
        w.collection.save(w.scenes_path)
        self.shelf.sync_path(w.collection)
        try:
            entry, incoming = self.shelf.use_garden(entry_id, w.collection)
        except (ShelfError, OSError, ValueError) as exc:
            return str(exc) if isinstance(exc, ShelfError) else "That garden's file can't be read."
        # Hotkeys that switch gardens and paths work from every garden: they come along.
        incoming.hotkeys = {**{k: v for k, v in incoming.hotkeys.items() if not k.startswith(SHELF_HOTKEYS)},
                            **{k: v for k, v in w.collection.hotkeys.items() if k.startswith(SHELF_HOTKEYS)}}
        w.scenes_path = self.shelf.garden_file(entry)
        w.selected_folder_id = None
        from sprigcast.app.main_window import name_plugin_leaves

        name_plugin_leaves(incoming)  # (user 2026-12-05) plugin leaves named after their words take the plugin's name
        text = incoming.to_text()  # written out once: read back, saved and kept for undo from this one text
        w._restore_state(text, saved=False, another_garden=True)  # hands it to the renderer, redraws
        # (Dew, overnight 01-02: "a browser leaf's box changed size by itself" at each switch) the sizes known so
        # far are the other garden's, whose leaves can have the same ids: the next sizes aren't compared with them
        w._sizes_from_other_garden = True
        from sprigcast.core.scene import save_text_later

        # The garden just opened, written back on a worker: copying its backups held the window 1.1 s (Dew, 0.7
        # build 11, switching Test Garden -> Main). The one being left (above) is written before the switch.
        save_text_later(w.scenes_path, text)
        self._forget_undo(text)
        w._drop_old_thumbs()
        w.live_panel.show_scenes(w.collection)
        w.hotkeys.apply(w.collection.hotkeys)
        w._chat_sources_changed()
        self._changed()
        self._say_missing(entry.name)
        # (Dew, overnight 01-02, G25) a garden switch left no line of its own: the log now says when, by id, and its size
        col = w.collection
        log.info("gardens: switched to garden %s (%d blooms, %d sprigs, %d sources) in %.0f ms", entry_id,
                 sum(1 for sc in col.scenes if sc.kind == "show"), sum(1 for sc in col.scenes if sc.kind == "part"),
                 len(col.sources), 1000 * (time.perf_counter() - began))
        return None

    def _say_missing(self, name: str) -> None:
        """After a switch: say if files are missing. Looked for on a worker (a slow drive takes its time)."""
        from sprigcast.core import workers
        from sprigcast.core.gardens import absent, wanted_files

        w = self.w
        found = _Found()

        def say(problems: list) -> None:
            from shiboken6 import isValid

            if problems and isValid(w):  # the window may have closed meanwhile
                w.statusBar().showMessage(tr("{value} missing file(s) in {name}: {value2} › Missing files…", value=len(problems), name=name, value2=cap(COLLECTIONS)), 15000)
        found.done.connect(say, Qt.ConnectionType.QueuedConnection)
        self._found = found  # kept until the next switch: the connection lives with it
        workers.run(lambda paths=wanted_files(w.collection): found.done.emit(absent(paths)), name="missing files")

    def _new(self, kind: str, name: str, copy=None):
        if kind == "garden":
            if copy is not None and copy.id == self.shelf.garden().id:
                self.w.collection.save(self.w.scenes_path)
            return self.shelf.new_garden(name, self.w.collection, copy)
        return self.shelf.new_path(name, self.w.collection, copy)

    def _changed(self) -> None:
        self.w.update_title()
        self.refresh_chip()
        control = getattr(self.w, "control", None)
        if control is not None:
            control.soon()

    def taken_output_ids(self) -> set[str]:
        return self.shelf.taken_output_ids()

    def close(self) -> None:
        from sprigcast.app import hotkeys

        if hotkeys.shelf_actions == self.hotkey_actions:  # a closed window's gardens aren't offered any more
            hotkeys.shelf_actions = hotkeys._no_shelf
        try:
            self.shelf.sync_path(self.w.collection)
        except OSError as exc:
            log.warning("couldn't save the %s: %s", PROFILE, exc)

    # Menus --------------------------------------------------------------------------------------

    def build_menus(self, bar) -> None:
        from sprigcast.app.menu_look import V1Menu

        for kind in ("garden", "path"):
            menu = V1Menu(cap(WORDS[kind][1]), self.w)
            bar.addMenu(menu)
            menu.aboutToShow.connect(lambda m=menu, k=kind: self.fill(m, k))
            self.fill(menu, kind)

    def fill(self, menu: QMenu, kind: str) -> None:
        """New…, Duplicate…, Rename…, Remove, then Import and Export. Switching is the header chip's job.
        Rebuilt only when Remove's state or the other apps' collections change (see menu_refresh)."""
        from sprigcast.app.menu_refresh import refresh

        entries = self.shelf.gardens() if kind == "garden" else self.shelf.paths()
        others = () if kind == "path" else tuple(
            (app, tuple(f.name for f in files)) for app, files in sorted(self._other_apps().items()))
        refresh(menu, (kind, len(entries) > 1, others), lambda: self._build(menu, kind, entries))

    def _build(self, menu: QMenu, kind: str, entries) -> None:
        from sprigcast.app.menu_look import clear_all

        clear_all(menu)  # with the Import, Export and Restore submenus of the last fill
        if kind == "path":  # one click: the settings for this path's places that fit this PC (app/wizard.py)
            from sprigcast.app import icons
            from sprigcast.app.wizard import SET_UP

            menu.addAction(icons.icon("bolt", theme.ACCENT), tr(SET_UP)).triggered.connect(lambda: self.w.open_optimizer())
            menu.addSeparator()
        from sprigcast.app.menu_look import V1Menu, line_icon

        menu.addAction(line_icon("add"), tt("New…")).triggered.connect(lambda: self._ask_new(kind, copy=False))
        menu.addAction(line_icon("copy"), tt("Duplicate…")).triggered.connect(lambda: self._ask_new(kind, copy=True))
        menu.addAction(line_icon("edit"), tt("Rename…")).triggered.connect(lambda: self._ask_rename(kind))
        remove = menu.addAction(line_icon("trash"), tt("Remove"))
        remove.setEnabled(len(entries) > 1)
        remove.triggered.connect(lambda: self._ask_remove(kind))
        menu.addSeparator()
        if kind == "path":
            menu.addAction(line_icon("in"), tt("Import…")).triggered.connect(lambda: self._import(kind))
            menu.addAction(line_icon("out"), tt("Export…")).triggered.connect(lambda: self._export(kind))
            return
        imports = V1Menu(tt("Import"), menu)
        imports.setIcon(line_icon("in"))
        menu.addMenu(imports)
        self.fill_imports(imports)
        exports = V1Menu(tt("Export"), menu)
        exports.setIcon(line_icon("out"))
        menu.addMenu(exports)
        exports.addAction(tt("Just the {COLLECTION}…", COLLECTION=COLLECTION)).triggered.connect(lambda: self._export(kind))
        exports.addAction(tt("With its files…")).triggered.connect(lambda: self._export_pack())
        # (upgrade Q4) the backup copies SprigCast already keeps, one click away: read each time the menu opens, as a
        # save makes a new one
        earlier = V1Menu(tt("Restore Earlier Version"), menu)
        earlier.setIcon(line_icon("refresh"))
        earlier.aboutToShow.connect(lambda: self._fill_earlier(earlier))
        menu.addMenu(earlier)
        menu.addSeparator()
        menu.addAction(line_icon("search"), tt("Missing files…")).triggered.connect(lambda: self.show_missing())
        menu.addAction(line_icon("folder"), tt("Show file")).triggered.connect(lambda: self.w._show_garden_file())

    def fill_imports(self, imports: QMenu, kind: str = "garden") -> None:
        """The Import window (0.7), From a file…, then the scene collections OBS and Streamlabs keep on this PC."""
        imports.addAction(tt("Import Window…")).triggered.connect(lambda: self.open_import_window())
        imports.addSeparator()
        imports.addAction(tt("From a file…")).triggered.connect(lambda: self._import(kind))
        for app, files in self._other_apps().items():
            names = convert.streamlabs_names(files[0].parent) if app == "streamlabs" else {}
            if names:  # files the manifest doesn't list are collections Streamlabs deleted
                files = sorted((f for f in files if f.stem in names), key=lambda f: names[f.stem].casefold())
            if not files:
                continue
            sub = imports.addMenu(convert.APP_NAMES[app])
            for file in files:
                label = names.get(file.stem, file.stem.replace("_", " "))
                sub.addAction(label.replace("&", "&&")).triggered.connect(
                    lambda _=False, f=file: self._report(self.import_garden(f)))

    def open_import_window(self) -> None:
        """Gardens › Import › Import Window…: From, Pick One, What Comes Over, then what came in (app/import_window)."""
        from sprigcast.app.import_window import ImportWindow

        modal(ImportWindow(self.w))

    def choose_import(self) -> None:
        """Settings › App → Backup: the same choices, at the pointer (Settings has closed by now, so the
        garden it was showing is never saved over the one just brought in)."""
        from PySide6.QtGui import QCursor

        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self.w)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.fill_imports(menu)
        menu.popup(QCursor.pos())

    def switch_choices(self) -> list[tuple[str, str, bool, object]]:
        """(group, name, in use, switch) for each garden and path: the palette lists them, as the chip does."""
        out = []
        for kind in ("garden", "path"):
            entries = self.shelf.gardens() if kind == "garden" else self.shelf.paths()
            current = (self.shelf.garden() if kind == "garden" else self.shelf.path()).id
            locked = kind == "path" and self.busy()
            for entry in entries:
                if locked and entry.id != current:
                    continue
                out.append((cap(WORDS[kind][0]), entry.name, entry.id == current,
                            lambda k=kind, e=entry.id: self._pick(k, e)))
        return out

    def _other_apps(self) -> dict[str, list[Path]]:
        """OBS and Streamlabs scene collections on this PC (Windows keeps them under %APPDATA%)."""
        appdata = os.environ.get("APPDATA")
        if not appdata:  # (0.7) OBS keeps them in ~/Library/Application Support on a Mac, ~/.config on Linux
            import sys

            home = Path.home()
            appdata = str(home / "Library" / "Application Support") if sys.platform == "darwin" else \
                os.environ.get("XDG_CONFIG_HOME") or str(home / ".config")
        return convert.scene_collection_files(Path(appdata))

    def _fill_earlier(self, menu: QMenu) -> None:
        menu.clear()
        versions = self.earlier_versions()
        if not versions:
            menu.addAction(tr("No earlier versions yet")).setEnabled(False)
            return
        for copy, words in versions:
            menu.addAction(words.replace("&", "&&")).triggered.connect(
                lambda _on=False, c=copy, w=words: self._ask_restore(c, w))

    def _ask_restore(self, copy: Path, words: str) -> None:
        if self.busy():
            return self._report(f"Stop streaming and recording to restore an earlier version of this {COLLECTION}.")
        answer = msgbox.question(self.w, tr("Restore Earlier Version"), tr(
            "Put back {when}? What's open now is kept as the version before the last save, so you can come back"
            " to it.", when=words))
        if answer == QMessageBox.StandardButton.Yes:
            self._report(self.restore_earlier(copy))

    def _report(self, problem: str | None) -> None:
        if problem:
            msgbox.information(self.w, tr("SprigCast"), tr(problem))

    def _pick(self, kind: str, entry_id: str) -> None:
        if kind == "garden" and self.w.streaming is not None:
            name = self.shelf.find("garden", entry_id).name
            answer = msgbox.question(self.w, tr("SprigCast"), tr("You're live. Switch to {name} now?", name=name))
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._report(self.switch(kind, entry_id))

    def hotkey(self, action: str) -> None:
        """A "garden:<id>" or "path:<id>" hotkey."""
        kind, _, entry_id = action.partition(":")
        problem = self.blocked() or self.switch(kind, entry_id)
        if problem:
            self.w.statusBar().showMessage(tr(problem), 6000)

    # The chip in the header: which garden and path are in use, and a quick way to switch ------

    def make_chip(self) -> QToolButton:

        chip = _GardenChip()
        chip.setObjectName("shelfChip")
        # (user 2026-12-04) the leaf on a pale badge and the garden's name, then the path's own badge and name, then
        # the chevron alone: no coloured edge, no coloured cap. The parts are labels laid inside the button (a tool
        # button shows only one icon); the button keeps "Garden  ·  Path" as its text for screen readers and tests.
        hue = theme.JOB_HUES["gardens"]
        # (Petal's 3D buttons, user 2026-12-29) a plain button like Record beside it; high contrast keeps its dark bubble
        plain = theme.colors_in_use != "contrast"
        ink = theme.TEXT if plain else "#ffffff"
        chip.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        chip.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(chip)
        row.setContentsMargins(5, 4, 34, 4)  # 34 tall: Qt drops a radius over half the height
        row.setSpacing(6)

        def part(widget: QLabel) -> QLabel:
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            widget.setStyleSheet("background: transparent; border: none; color: " + ink + "; font-weight: 700;")
            row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
            return widget

        chip.leaf = part(QLabel())
        chip.leaf.setPixmap(herb_icon(15, 26, badge=hue).pixmap(QSize(30, 26)))
        chip.garden_name = part(QLabel())
        row.addSpacing(6)
        chip.path_badge = part(QLabel())
        chip.path_badge.setPixmap(path_icon(26, badge=hue).pixmap(QSize(26, 26)))
        chip.path_name = part(QLabel())
        pic = theme.nature_pictures()
        # a dark grey bubble (user 2026-12-04 "too bright"), its own darker rim
        body = "#2f3936"
        flat = theme.job_style(body, 17, "4px 6px", "QToolButton#shelfChip", extra="font-weight: 700;")
        # (user 2026-12-04 "a light inner shadow ... lighter than the dark color ... to pop off the edges") the dark
        # grey lightens just inside its edge instead of darkening, with a soft lighter rim
        glow_in, hover_in = theme.pearl_fill(body, toward="#ffffff", depth=1.6), theme.pearl_fill(
            theme.mix(body, "#ffffff", 0.06), toward="#ffffff", depth=1.6)
        flat = flat.replace(theme.bubble(body), glow_in).replace(theme.bubble(theme.mix(body, "#ffffff", 0.1)), hover_in)
        flat = flat.replace(theme.bubble_rim(body), theme.mix(body, "#ffffff", 0.3))
        if plain:
            flat = theme.button_style(17, "4px 6px", "QToolButton#shelfChip")
        chevron = pic["chevron_ink" if plain and theme.mode_in_use == "light" else "chevron_white"]
        roomy = (flat
                 + f"QToolButton#shelfChip::menu-indicator {{ image: url({chevron});"
                 " subcontrol-origin: padding; subcontrol-position: right center; right: 8px;"
                 " width: 22px; height: 22px; background: transparent; border: none; }")
        # The sprig alone on the tightest header: no chevron, so nothing grows at 1024 wide.
        self._chip_styles = (roomy, flat)
        chip.setStyleSheet(roomy)
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", chip)  # (user 2026-12-03) the V1 menu: headings, and the picked one's ✓ at the right
        # (Petal's Build pop-ups s14, user OK 2026-12-22) it holds the two-column Gardens | Paths panel: switching,
        # renaming in place and every garden and path job in the one drop-down (the ≡ menus keep theirs)
        menu.aboutToShow.connect(lambda: self._fill_panel(menu))
        chip.setMenu(menu)
        self.chip = chip
        self.refresh_chip()
        return chip

    def refresh_chip(self) -> None:
        chip = getattr(self, "chip", None)
        if chip is not None:
            garden, path = self.shelf.garden().name, self.shelf.path().name
            brief = getattr(self, "chip_brief", 0)  # a tight header: the garden alone (1), then the leaf alone (2)
            bare = getattr(self, "chip_icons", False) and brief < 2  # (user 2026-12-22) smaller screens: both icons
            chip.setText("" if brief >= 2 or bare else (garden if brief else f"{garden}  ·  {path}").replace("&", "&&"))
            chip.garden_name.setText(garden)
            chip.path_name.setText(path)
            chip.garden_name.setVisible(brief < 2 and not bare)
            chip.path_badge.setVisible(brief < 1)
            chip.path_name.setVisible(brief < 1 and not bare)
            chip.layout().setContentsMargins(5, 4, 5 if brief >= 2 else 34, 4)
            style = self._chip_styles[1 if brief >= 2 else 0]
            if chip.styleSheet() != style:
                chip.setStyleSheet(style)
            chip.updateGeometry()
            chip.setToolTip(tr("{value}: {garden}\n{value2}: {path}", value=cap(COLLECTION), garden=garden, value2=cap(PROFILE), path=path))

    def _fill_panel(self, menu: QMenu) -> None:
        from sprigcast.app import gardens_panel

        self.panel = gardens_panel.fill(self, menu)

    def _ask_name(self, title: str, text: str = "") -> str | None:
        name, ok = popups.ask_text(self.w, tr(title), tr("Name"), text)
        return name if ok and name.strip() else None

    def _ask_new(self, kind: str, copy: bool) -> None:
        word = WORDS[kind][0]
        current = self.shelf.garden() if kind == "garden" else self.shelf.path()
        title = f"Duplicate {current.name}" if copy else f"New {word}"
        name = self._ask_name(tr(title), f"{current.name} copy" if copy else "")
        if name is None:
            return
        try:
            entry = self._new(kind, name, current if copy else None)
        except ShelfError as exc:
            return self._report(str(exc))
        self._changed()
        self._report(self.switch(kind, entry.id))

    def _ask_rename(self, kind: str) -> None:
        current = self.shelf.garden() if kind == "garden" else self.shelf.path()
        name = self._ask_name(tr("Rename {value}", value=WORDS[kind][0]), current.name)
        if name is not None:
            self._report(self.do(kind, "rename", current.id, name))

    def _ask_remove(self, kind: str) -> None:
        """Pick one that isn't in use (the one in use can't be removed)."""
        word = WORDS[kind][0]
        current = (self.shelf.garden() if kind == "garden" else self.shelf.path()).id
        others = [e for e in (self.shelf.gardens() if kind == "garden" else self.shelf.paths()) if e.id != current]
        if not others:
            return
        names = [e.name for e in others]
        at = popups.ask_choice(self.w, f"Remove {word}", cap(word), names, -1, "Remove")  # none picked for you
        if at is None or at < 0:
            return
        entry = others[at]
        answer = msgbox.question(self.w, tr("SprigCast"), tr("Remove {name}?", name=entry.name), go=tt("Remove"))
        if answer == QMessageBox.StandardButton.Yes:
            self._report(self.do(kind, "remove", entry.id))

    def _exports(self) -> Path:
        folder = exports_folder(Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)))
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            return Path.home()
        return folder

    def _import(self, kind: str) -> None:
        types = f"SprigCast, OBS, Streamlabs or Meld (*.json *{pack.PACK_SUFFIX} *{convert.OVERLAY_SUFFIX})" if kind == "garden" \
            else "SprigCast (*.json)"
        path, _ = QFileDialog.getOpenFileName(self.w, tr("Import {value}", value=WORDS[kind][0]), str(self._exports()), tr(types))
        if not path:
            return
        if kind == "garden":
            return self._report(self.import_garden(Path(path)))
        try:
            entry = self.shelf.import_file(kind, Path(path))
        except ShelfError as exc:
            return self._report(str(exc))
        self._changed()
        self.w.statusBar().showMessage(tr("Added {name} to {value}.", name=entry.name, value=WORDS[kind][1]), 6000)

    def _audio_names(self) -> list[str]:
        try:
            from sprigcast.sources.audio import list_audio_devices

            return [d.name for loop in (False, True) for d in list_audio_devices(loopback=loop, rescan=False)]
        except Exception:
            return []

    def import_garden(self, path: Path, show_notes: bool = True) -> str | None:
        """A SprigCast export or pack, or a scene collection from OBS, Streamlabs or Meld: added, then switched to."""
        try:
            path, notes = Path(path), []
            if convert.is_overlay_file(path):
                entry, notes = self._import_overlay(path)
            elif pack.is_pack(path):
                folder = pack.free_folder(self._media(), path.stem)
                garden = self._in_background(f"Unpacking {path.stem}…",
                                             lambda progress: pack.read_pack(path, folder, progress))
                entry = self.shelf.add_garden(path.stem, garden)
            elif (app := convert.detect(data := convert.read_json(path))) == "sprigcast":
                entry = self.shelf.import_file("garden", path)
            elif app:
                garden, notes = convert.convert(data, self.w.collection, audio_devices=self._audio_names())
                profile = convert.find_profile(path) if app == "obs" else None
                if profile is not None:  # frame rate, recording and encoder settings from OBS's profile (never keys)
                    convert.apply_profile(garden, profile, notes)
                # Types only, no names: which matches to build next (user 2026-11-27: "track what failed to carry over")
                log.info("import from %s: %d notes; didn't carry over: %s", convert.APP_NAMES.get(app, app),
                         len(notes), convert.missed_summary() or "nothing")
                from sprigcast.app import share_reports

                # Share logs automatically: what didn't carry over (types only) goes to the developer. Never while
                # live or recording (the privacy page: nothing is sent while you're live), and the garden is only
                # copied when a report really goes (a whole-collection deepcopy on this thread starves the render).
                missed = convert.missed_summary()
                if share_reports.wants_import_report(missed) and not self.busy():
                    share_reports.send_after_import(convert.APP_NAMES.get(app, app), missed, len(notes),
                                                    collection=garden.model_copy(deep=True))
                entry = self.shelf.add_garden(convert.guess_name(path, data), garden)
            else:
                return f"{path.name} isn't a scene collection from SprigCast, OBS, Streamlabs or Meld."
        except (convert.ConvertError, ShelfError, pack.PackError) as exc:
            return str(exc)
        except Exception:
            log.exception("importing %s", path)
            return f"{path.name} couldn't be turned into a {COLLECTION}."
        self._changed()
        self.last_notes = notes
        self.last_entry = entry  # the Import window says what came in and opens it
        if self.w.streaming is not None and msgbox.question(
                self.w, tr("SprigCast"), tr("Added {name}. You're live: switch to it now?", name=entry.name)) \
                != QMessageBox.StandardButton.Yes:
            self.w.statusBar().showMessage(tr("Added {name} to {COLLECTIONS}.", name=entry.name, COLLECTIONS=COLLECTIONS), 8000)
        else:
            problem = self.switch("garden", entry.id)
            if problem:
                return problem
        if show_notes:
            from sprigcast import plugin_store

            plugins = plugin_store.needed(self.w.collection, getattr(self.w, "plugins_dir", None))
            if notes or plugins:  # what to check, and the store plugins the import needs (user 2026-11-27)
                modal(ImportNotes(self.w, entry.name, notes, plugins))
        return None

    def _export(self, kind: str) -> None:
        current = self.shelf.garden() if kind == "garden" else self.shelf.path()
        start = self._exports() / f"{file_name(current.name)}.json"
        path, _ = QFileDialog.getSaveFileName(self.w, tr("Export {name}", name=current.name), str(start), tr("SprigCast (*.json)"))
        if not path:
            return
        target = Path(path)
        target = target.with_name(file_name(target.stem) + ".json")
        if kind == "garden":
            self.w.collection.save(self.w.scenes_path)
        try:
            self.shelf.export(kind, current.id, target, self.w.collection)
        except ShelfError as exc:
            return self._report(str(exc))
        except OSError as exc:
            return self._report(f"Couldn't save it: {exc.strerror or exc}")
        self.w.statusBar().showMessage(tr("Exported {name} to {target}", name=current.name, target=target), 8000)

    def _media(self) -> Path:
        return pack.media_folder(Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)))

    def _in_background(self, label: str, work):
        """Run work(progress) on its own thread with a progress bar, so the window and the stream stay
        smooth (zip and disk work let go of Python's lock); switching waits until it's done."""
        self.working = True
        try:
            return _Progress(self.w, label).run(work)
        finally:
            self.working = False

    def _import_overlay(self, path: Path):
        """A Streamlabs .overlay: its media unpack to Documents/SprigCast/Media/<name>, then it's converted."""
        import shutil

        folder = pack.free_folder(self._media(), path.stem)
        data = self._in_background(f"Unpacking {path.stem}…", lambda _progress: convert.unpack_overlay(path, folder))
        try:
            garden, notes = convert.convert(data, self.w.collection, audio_devices=self._audio_names())
            return self.shelf.add_garden(path.stem, garden), notes
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise

    def _export_pack(self) -> None:
        current = self.shelf.garden()
        start = self._exports() / f"{file_name(current.name)}{pack.PACK_SUFFIX}"
        path, _ = QFileDialog.getSaveFileName(self.w, tr("Export {name} with files", name=current.name), str(start),
                                              tr("SprigCast with files (*{PACK_SUFFIX})", PACK_SUFFIX=pack.PACK_SUFFIX))
        if not path:
            return
        target = Path(path)
        target = target.with_name(file_name(target.stem) + pack.PACK_SUFFIX)
        self.w.collection.save(self.w.scenes_path)
        snapshot = self.w.collection.snapshot()  # the garden as it is now, whatever happens meanwhile
        try:
            left_out = self._in_background(f"Packing {current.name}…",
                                           lambda progress: self.shelf.export_pack(current.id, target, snapshot,
                                                                                   progress))
        except ShelfError as exc:
            return self._report(str(exc))
        except OSError as exc:
            return self._report(f"Couldn't save it: {exc.strerror or exc}")
        if left_out:
            modal(ImportNotes(self.w, current.name, [f"Not found, left out: {f}" for f in left_out]))
        self.w.statusBar().showMessage(tr("Exported {name} to {target}", name=current.name, target=target), 8000)

    # Missing files ------------------------------------------------------------------------------

    def show_missing(self) -> None:
        modal(MissingFiles(self.w))


class _Found(QObject):
    """Carries the missing files from the worker back to the window."""

    done = Signal(list)


class MissingFiles(popups.CardDialog):
    """Files the garden can't find, each with Find… to point it at where the file is now."""

    def __init__(self, window: MainWindow):
        super().__init__("Missing files", window, width=560)
        self.w = window
        self.box = self.body
        self.rows = QWidget()
        self.rows_box = QVBoxLayout(self.rows)
        self.rows_box.setContentsMargins(0, 0, 0, 0)
        self.rows_box.setSpacing(8)
        self.box.addWidget(self.rows)
        close = QPushButton(tt("Done"))
        close.setStyleSheet(popups.PRIMARY_PILL + theme.CANCEL_COLORS)
        close.setDefault(True)
        close.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        close.clicked.connect(self.accept)
        self.look = QPushButton(tt("Look in a folder…"))
        self.look.setStyleSheet(theme.button_style(17, "9px 18px"))
        self.look.setAutoDefault(False)
        self.look.clicked.connect(self.look_in_folder)
        end = QHBoxLayout()
        end.addWidget(self.look)
        end.addStretch(1)
        end.addWidget(close)
        self.box.addLayout(end)
        self.fill()

    def fill(self) -> None:
        """Look for the files on a worker (a slow or sleeping drive answers in its own time), then list them.
        Looked for on the window's thread, opening this held the window 110 ms on the PC while live."""
        from sprigcast.core import workers
        from sprigcast.core.gardens import absent, wanted_files

        if not self.rows_box.count():
            self.rows_box.addWidget(QLabel(tr("Looking for the files…")))
        found = _Found()  # no parent: the worker may finish after this window closed
        found.done.connect(self._show_missing, Qt.ConnectionType.QueuedConnection)
        self.looked = workers.run(lambda paths=wanted_files(self.w.collection): found.done.emit(absent(paths)),
                                  name="missing files")

    def _show_missing(self, missing: list) -> None:
        while self.rows_box.count():
            item = self.rows_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if hasattr(self, "look"):
            self.look.setVisible(bool(missing))
        if not missing:
            self.rows_box.addWidget(QLabel(tr("Every file is there.")))
            return
        for value in missing:
            row = QHBoxLayout()
            label = QLabel(Path(value).name or value)
            label.setToolTip(tr(value))
            row.addWidget(label, 1)
            find = QPushButton(tt("Find…"))
            find.setStyleSheet(theme.button_style(15, "6px 14px"))
            find.setAutoDefault(False)
            find.clicked.connect(lambda _=False, v=value: self.locate(v))
            row.addWidget(find)
            holder = QWidget()
            holder.setLayout(row)
            row.setContentsMargins(0, 0, 0, 0)
            self.rows_box.addWidget(holder)

    def look_in_folder(self) -> None:
        """Find every missing file at once in a folder you pick (e.g. the drive they moved to)."""
        folder = QFileDialog.getExistingDirectory(self, tr("Look in a folder"), str(Path.home()))
        if not folder:
            return
        missing = missing_files(self.w.collection)
        self.relink(self.w.gardens._in_background(
            "Looking for the files…", lambda _progress: find_in_folder(missing, Path(folder))))

    def relink(self, found: dict[str, str]) -> None:
        changed = sum(replace_file(self.w.collection, old, new) for old, new in found.items())
        if changed:
            self.w._changed()
            self.w._refresh_sources()
        self.w.statusBar().showMessage((tr("Found {value} file(s).", value=len(found)) if found else tr("None of them are in that folder.")),
                                       6000)
        self.fill()

    def locate(self, old: str) -> None:
        start = Path(old).parent if Path(old).parent.exists() else Path.home()
        new, _ = QFileDialog.getOpenFileName(self, tr("Find {name}", name=Path(old).name), str(start))
        if not new:
            return
        if replace_file(self.w.collection, old, new):
            self.w._changed()
            self.w._refresh_sources()
        self.fill()


class _Progress:
    """A progress bar for packing and unpacking; shown only when it takes more than a moment."""

    def __init__(self, window: QWidget, label: str):
        self.window, self.label, self.bar = window, label, None

    def __enter__(self):
        if QApplication.instance() is not None:
            self.bar = QProgressDialog(self.label, "", 0, 1000, self.window)
            self.bar.setWindowTitle(tt("SprigCast"))
            self.bar.setCancelButton(None)
            self.bar.setMinimumDuration(400)
            self.bar.setWindowModality(Qt.WindowModality.WindowModal)
        return self

    def __call__(self, done: int, total: int) -> None:  # from the worker thread: just noted
        self.share = done / total if total else 1.0

    def __exit__(self, *exc) -> None:
        if self.bar is not None:
            self.bar.close()
            self.bar.deleteLater()

    def run(self, work):
        """work(self) on a thread; the window keeps running until it's done. Its error is raised here."""
        import threading

        from PySide6.QtCore import QEventLoop

        self.share = 0.0
        result: dict = {}

        def target() -> None:
            try:
                result["value"] = work(self)
            except BaseException as exc:  # noqa: BLE001 (handed back to the window's thread below)
                result["error"] = exc

        with self:
            thread = threading.Thread(target=target, name="sprigcast-pack", daemon=True)
            thread.start()
            while thread.is_alive():
                if self.bar is not None:
                    self.bar.setValue(int(1000 * self.share))
                QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)
                thread.join(0.03)
        if "error" in result:
            raise result["error"]
        return result.get("value")


# The import report's three groups (user 2026-11-27: an import report checklist with fix buttons).
_LEFT_OUT = ("has no match", "isn't supported", "isn't carried over", "can't flip", "blends normally", "left out")
_TO_CHECK = ("check where it sits", "muted until", "pick the apps", "pick its", "set each place", "needs the")
REPORT_SHOWN = 12  # lines shown per group before "…and n more"


def report_groups(notes: list[str]) -> list[tuple[str, list[str]]]:
    """(title, lines) for the import report: what didn't come over, what to check, what changed to fit."""
    left = [n for n in notes if any(w in n for w in _LEFT_OUT)]
    check = [n for n in notes if n not in left and any(w in n for w in _TO_CHECK)]
    rest = [n for n in notes if n not in left and n not in check]
    return [(t, lines) for t, lines in (("Didn't come over", left), ("Check these", check),
                                        ("Brought over differently", rest)) if lines]


def add_store_plugin(window: MainWindow, plugin) -> str | None:
    """Add a store plugin now (as Tools → Plugin store does); what waits on it starts working at once."""
    from sprigcast import plugin_store

    plugins_dir = getattr(window, "plugins_dir", None)
    if plugins_dir is None:
        return "No plugins folder"
    try:
        error = plugin_store.install(plugins_dir, plugin, getattr(window, "plugin_report", None))
    except OSError as exc:
        error = str(exc)
    if error is None:
        log.info("import: added the %s plugin it needed", plugin.id)
        for refresh in ("_fill_more_menu", "_send_whole"):  # + → Plugins lists it; the canvas makes its leaves
            if hasattr(window, refresh):
                getattr(window, refresh)()
    return error


def open_source(window: MainWindow, source_id: str) -> bool:
    """Show a leaf or sound by id in Build and open its settings, as a double-click would. False if it's gone."""
    col = window.collection
    config = col.source(source_id)
    if config is None:
        return False
    scene = next((sc for sc in col.scenes if any(i.source == source_id for i in sc.items)), None)
    if scene is None:  # a sound placed in no bloom: its own strip
        window._select_sound(source_id)
        return True
    index = next(i for i, item in enumerate(scene.items) if item.source == source_id)
    window.selected_scene_id = scene.id
    window._refresh_scenes()
    window._refresh_sources(keep_row=len(scene.items) - 1 - index)
    window._edit_source_settings()
    return True


class ImportNotes(popups.CardDialog):
    """The import report: each group in its own card, one line each, with Open on lines about one leaf or sound."""

    def __init__(self, window: MainWindow, name: str, notes: list[str], plugins=()):
        super().__init__(f"{name}: import report", window, width=640)
        self.window_ = window
        by_name = {c.name: c.id for c in window.collection.sources}
        self.opened: list[str] = []
        self.added: list[str] = []
        if plugins:  # first: adding these makes what waits on them work, with no second import
            box = self.section(tt("Add these plugins"), spacing=8)
            for plugin, names in plugins:
                box.addLayout(self._plugin_row(plugin, names))
        for title, lines in report_groups(notes):
            box = self.section(tr(title), spacing=8)
            for line in lines[:REPORT_SHOWN]:
                box.addLayout(self._row(tr(line), by_name.get(line.split(":", 1)[0].strip())))
            if len(lines) > REPORT_SHOWN:
                more = QLabel(tr("…and {value} more", value=len(lines) - REPORT_SHOWN))
                more.setStyleSheet(f"color: {theme.MUTED}")
                box.addWidget(more)
        done = QPushButton(tt("Done"))
        done.setStyleSheet(popups.PRIMARY_PILL + theme.CANCEL_COLORS)
        done.setDefault(True)
        done.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        done.clicked.connect(self.accept)
        end = QHBoxLayout()
        end.addStretch(1)
        end.addWidget(done)
        self.body.addLayout(end)

    def _plugin_row(self, plugin, names: list[str]) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        shown = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
        text = QLabel(tr("<b>{name}</b> for {shown}", name=plugin.name, shown=shown))
        text.setStyleSheet(f"color: {theme.TEXT}")
        text.setWordWrap(True)
        row.addWidget(text, 1)
        button = QPushButton(tt("Add"))
        button.setStyleSheet(popups.PRIMARY_PILL.replace("border-radius: 17px; padding: 9px 22px", "border-radius: 14px; padding: 6px 18px"))
        button.setCursor(Qt.CursorShape.PointingHandCursor)

        def go(_=False, b=button) -> None:
            error = add_store_plugin(self.window_, plugin)
            if error is None:
                self.added.append(plugin.id)
                b.setText(tr("✓ Added"))
                b.setEnabled(False)
            else:
                b.setText(tr("Try again"))
                b.setToolTip(error)
        button.clicked.connect(go)
        row.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _row(self, line: str, source_id: str | None) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        text = QLabel(tr(line))
        text.setStyleSheet(f"color: {theme.TEXT}")
        text.setWordWrap(True)
        text.setTextInteractionFlags(text.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(text, 1)
        if source_id is not None:
            button = QPushButton(tt("Open"))
            button.setStyleSheet(theme.button_style(14, "6px 16px"))
            button.setCursor(Qt.CursorShape.PointingHandCursor)

            def go(_=False, b=button, sid=source_id) -> None:
                if open_source(self.window_, sid):
                    self.opened.append(sid)
                    b.setText(tr("✓ Opened"))
            button.clicked.connect(go)
            row.addWidget(button, 0, Qt.AlignmentFlag.AlignTop)
        return row
