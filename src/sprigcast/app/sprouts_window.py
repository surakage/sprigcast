"""Tools → Sprouts: things that happen by themselves. A Sprout is When (a reward, a !command, a gift, going live...),
Only If and Do (steps in order: a flash, a sound, a webcam that jumps in, words in chat...). The runner is
sprigcast/sprouts.py. Drawn from Petal's pc-08/SPROUTS-SPEC.md: your Sprouts in folders on the left, the open one on
the right (sprout_rows.Page), and My Values and History beside them.

Everything saves by itself as it's changed. A Sprout with a problem (a command word another one uses) says so in that
row, and the rest of it is still kept. Light: nothing runs while it's open but one cheap timer that reads
sprouts.version, and the window is let go when it closes."""

from __future__ import annotations

import copy
import json
import logging
from typing import Any

from PySide6.QtCore import QPoint, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast import sprouts
from sprigcast.app import sprout_look as look
from sprigcast.app import sprout_words as words
from sprigcast.app import theme
from sprigcast.app.segmented import Segmented
from sprigcast.app.sprout_boxes import switch_box
from sprigcast.app.sprout_picker import Picker, Tile, line, pop_under, scroll_area
from sprigcast.app.sprout_rows import Page
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

SIZE = (1160, 800)
LEFT_W, LEFT_SMALL = 250, 200
SMALL_BELOW = 1060
WATCH_MS, TEST_MS = 700, 200
FOLDED = "sprouts/folded"
SHARED = "sprigcast sprout"


class SproutPick(look.Row):
    """A Sprout in the list: its icon and name, dim when it's off."""

    def __init__(self, window: SproutsWindow, sprout: dict[str, Any]):
        super().__init__(38, True, 22 if sprout["folder"] else 10, 8, "sproutPick")
        self.sprout, self.window_ = sprout["id"], window
        off = not sprout["on"]
        self.mark = look.Mark(words.sprout_icon(sprout), 16, theme.mix(theme.MUTED, theme.PANE_FILL, 0.35) if off else None)
        self.line.addWidget(self.mark)
        self.name = look.Words(sprout["name"], "rowName", stretch=True)
        self.name.setProperty("off", "true" if off else "false")
        self.line.addWidget(self.name, 1)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(sprout["name"])
        self._from: QPoint | None = None
        self.moving = False

    def mousePressEvent(self, event) -> None:
        super().mousePressEvent(event)
        self._from, self.moving = event.position().toPoint(), False
        if event.button() == Qt.MouseButton.RightButton:
            self.window_.sprout_menu(self.sprout, event.globalPosition().toPoint())

    def mouseMoveEvent(self, event) -> None:
        far = self._from is not None and (event.position().toPoint() - self._from).manhattanLength() > 8
        if event.buttons() & Qt.MouseButton.LeftButton and (self.moving or far):
            self.moving = True
            self.window_.carry(self, event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event) -> None:
        if self.moving:
            self.moving = self._pressed = False
            self.window_.put_down(self, event.globalPosition().toPoint())
            return
        super().mouseReleaseEvent(event)


class SproutsWindow(QDialog):
    """Tools → Sprouts."""

    LEAST, MOST = (900, 560), (1700, 1200)

    def __init__(self, parent: QWidget | None = None, collection=None, open_store=None, sign_in=None):
        from sprigcast.app import settings_window as sw

        theme.ui_burst()
        super().__init__(parent)
        self.setWindowTitle(tt("Sprouts"))
        self.setObjectName("settingsWindow")  # Settings' one look
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self._size_to_screen(parent)
        self.setStyleSheet(sw.window_style() + look.sheet() + f"#settingsWindow {{ background: {theme.PANE_LINE}; }}")
        self.garden = words.Garden(collection if collection is not None else getattr(parent, "collection", None))
        self.open_store, self.sign_in = open_store, sign_in
        self.items = sprouts.all_sprouts()
        self.current: dict[str, Any] | None = None
        self.folded = set(json.loads(str(QSettings().value(FOLDED, "[]") or "[]")))
        self._seen, self._tried, self._testing = -1, "", False

        # Head: the leaf, Sprouts, and the three pages
        head, top = self._bar(52)
        top.addWidget(look.Mark("leaf", 19))
        title = QLabel(tt("Sprouts"))
        title.setObjectName("sproutTitle")
        top.addWidget(title)
        top.addStretch(1)
        self.pages_pick = Segmented([("sprouts", tt("Sprouts")), ("values", tt("My Values")), ("history", tt("History||log"))], "sprouts")  # (its own word: not the past)
        self.pages_pick.picked.connect(self.open_page)
        top.addWidget(self.pages_pick)
        head.setObjectName("sproutBand")

        self.stack = QStackedWidget()
        self.stack.addWidget(self._sprouts_page(parent))
        self.values_page = self.history_page = None  # made when first opened

        # Foot
        foot, self.foot = self._bar(54)
        self.foot_left: list[QWidget] = []
        self.foot.addStretch(1)
        self.done_button = look.pill("Done", theme.CANCEL_COLORS, 34)
        self.done_button.clicked.connect(self.accept)
        self.foot.addWidget(self.done_button)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(1)  # (the window's own fill, the line's color, shows between them)
        root.addWidget(head)
        root.addWidget(self.stack, 1)
        root.addWidget(foot)

        self.watch = QTimer(self)
        self.watch.setInterval(WATCH_MS)
        self.watch.timeout.connect(self._look)
        self.fill_side()
        first = next((s for s in self.items if s["folder"] not in self.folded), self.items[0] if self.items else None)
        self.open_sprout(first["id"] if first else "")

    @staticmethod
    def _bar(high: int) -> tuple[QWidget, QHBoxLayout]:
        bar = QWidget()
        bar.setObjectName("sproutPane")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setFixedHeight(high)
        inside = QHBoxLayout(bar)
        inside.setContentsMargins(16, 0, 16, 0)
        inside.setSpacing(10)
        return bar, inside

    def _size_to_screen(self, parent) -> None:
        screen = (parent.screen() if parent is not None else None) or QGuiApplication.primaryScreen()
        width, height = SIZE
        if screen is not None:
            room = screen.availableGeometry()
            width, height = min(width, room.width() - 40), min(height, room.height() - 60)
        self.resize(max(width, 720), max(height, 480))

    def _sprouts_page(self, parent) -> QWidget:
        from sprigcast.app.empty import EmptyState
        from sprigcast.app.sound_pickers import search_field

        page = QWidget()
        across = QHBoxLayout(page)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(1)
        # Left: Search and the green plus, your Sprouts, Ready-Made
        self.side = QWidget()
        self.side.setObjectName("sproutPane")
        self.side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side = QVBoxLayout(self.side)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(0)
        top = QWidget()
        top.setFixedHeight(50)
        row = QHBoxLayout(top)
        row.setContentsMargins(12, 0, 6, 0)
        row.setSpacing(4)
        self.search = search_field("Search")
        self.search.setMinimumHeight(32)
        self.search.textChanged.connect(lambda _t: self.fill_side())
        row.addWidget(self.search, 1)
        self.new_button = look.plus("", "Add", self._new_menu)
        self.new_button.setFixedWidth(32)
        row.addWidget(self.new_button)
        side.addWidget(top)
        side.addWidget(line())
        self.side_scroll = scroll_area()
        holder = look.clear_widget()
        self.side_list = QVBoxLayout(holder)
        self.side_list.setContentsMargins(8, 8, 8, 8)
        self.side_list.setSpacing(2)
        self.side_scroll.setWidget(holder)
        side.addWidget(self.side_scroll, 1)
        self.wait_row = look.Row(40, False, 14, 12)
        self.wait_words = look.Words("", "rowName")
        self.wait_row.line.addWidget(look.Mark("hourglass", 16))
        self.wait_row.line.addWidget(self.wait_words)
        self.wait_row.line.addStretch(1)
        self.wait_row.setCursor(Qt.CursorShape.PointingHandCursor)
        self.wait_row.clicked.connect(self._waiting_menu)
        self.wait_row.hide()
        side.addWidget(self.wait_row)
        self.ready_row = look.Row(46, False, 14, 12)
        self.ready_row.line.addWidget(look.Mark("star", 16))
        self.ready_row.line.addWidget(look.Words(tt("Ready-Made"), "rowName"))
        self.ready_row.line.addStretch(1)
        self.ready_row.line.addWidget(look.arrow_button("chevron-right", "Ready-Made"))
        self.ready_row.line.itemAt(3).widget().clicked.connect(self.pick_ready)
        self.ready_row.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ready_row.clicked.connect(self.pick_ready)
        side.addWidget(self.ready_row)
        self.carried = QLabel(self)  # the name under the pointer while a Sprout is dragged
        self.carried.hide()
        across.addWidget(self.side)

        # Right: the open one
        self.right = QWidget()
        right = QVBoxLayout(self.right)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(1)
        self.head, bar = self._bar(50)
        bar.setSpacing(2)
        self.icon_button = look.bare("leaf", "Pick Its Icon", 19, theme.TEXT_BRIGHT, 30)
        self.icon_button.clicked.connect(self._pick_icon)
        self.name_box = QLineEdit()
        self.name_box.setObjectName("sproutName")
        self.name_box.setMaxLength(60)
        self.name_box.setAccessibleName(tr("Sprout name"))
        self.name_box.textChanged.connect(lambda _t: self._fit_name())
        self.name_box.editingFinished.connect(self._renamed)
        pencil = look.bare("pencil", "Rename")
        pencil.clicked.connect(lambda: (self.name_box.setFocus(), self.name_box.selectAll()))
        self.test_button = look.pill("Test", theme.APPLY_COLORS)
        self.test_button.clicked.connect(self._test)
        self.stop_button = look.pill("Stop Test", theme.CANCEL_COLORS)
        self.stop_button.clicked.connect(self._stop)
        self.stop_button.hide()
        self.on_switch = switch_box(True, self._switched)
        self.on_switch.setAccessibleName(tr("On"))
        self.more = look.MoreButton()
        self.more.clicked.connect(self._more_menu)
        for widget in (self.icon_button, self.name_box, pencil):
            bar.addWidget(widget)
        bar.addStretch(1)
        for widget in (self.test_button, self.stop_button, self.on_switch, self.more):
            bar.addWidget(widget)
            bar.addSpacing(10)
        right.addWidget(self.head)
        # (Dew, build 18, F6; Petal) a sprout that's on with no When and no Do said nothing about doing nothing
        self.idle_note = QLabel()
        self.idle_note.setObjectName("sproutIdle")  # (Petal) on the cards' well, amber that reads on it (sprout_look)
        self.idle_note.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.idle_note.hide()
        right.addWidget(self.idle_note)
        self._idle_missing = ""
        self.page = Page(self.garden, parent)
        self.page.edited.connect(self.commit)
        self.page.wants_plugin.connect(self._add_plugin)
        self.page.wants_sign_in.connect(self._sign_in)
        self.page.tested.connect(lambda _run: self._tested())
        right.addWidget(self.page, 1)
        across.addWidget(self.right, 1)
        self.empty = QWidget()
        self.empty.setObjectName("sproutWell")
        self.empty.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        nap = EmptyState("Start with one of your own, or a Ready-Made one.", "+ New Sprout", lambda: self.make_new(), green=True,
                         title="No Sprouts Yet")
        rest = QVBoxLayout(self.empty)
        rest.addStretch(1)
        rest.addWidget(nap)
        rest.addStretch(1)
        across.addWidget(self.empty, 1)
        return page

    # The three pages ---------------------------------------------------------------------------------------------

    def open_page(self, name: str) -> None:
        self.flush()
        self.pages_pick.set_value(name)
        for widget in self.foot_left:
            self.foot.removeWidget(widget)
            widget.hide()
        self.foot_left = []
        if name == "values":
            if self.values_page is None:
                from sprigcast.app.sprout_values_page import ValuesPage

                self.values_page = ValuesPage()
                self.stack.addWidget(self.values_page)
            self.values_page.fill()
            self.stack.setCurrentWidget(self.values_page)
            self.foot_left = self.values_page.foot()
            for n, widget in enumerate(self.foot_left):
                self.foot.insertWidget(n, widget)
                widget.show()
        elif name == "history":
            if self.history_page is None:
                from sprigcast.app.sprout_history_page import HistoryPage

                self.history_page = HistoryPage(self.garden)
                self.stack.addWidget(self.history_page)
            self.history_page.fill()
            self.stack.setCurrentWidget(self.history_page)
        else:
            self.stack.setCurrentIndex(0)
            self.items = sprouts.all_sprouts()
            if self.current is not None:  # (a renamed value is in its steps too)
                self.open_sprout(self.current["id"])

    # The left list -----------------------------------------------------------------------------------------------

    def fill_side(self) -> None:
        at = self.side_scroll.verticalScrollBar().value()
        look.empty_box(self.side_list)
        self.picks: dict[str, SproutPick] = {}
        self.heads: dict[str, look.Row] = {}
        asked = self.search.text().lower().split()
        for folder in ("", *sprouts.folders()):
            inside = [s for s in self.items if s["folder"] == folder]
            found = [s for s in inside if all(w in s["name"].lower() for w in asked)]
            if folder and (found or not asked):
                self._folder_row(folder, len(found))
            if folder in self.folded and folder and not asked:
                continue
            for sprout in found:
                pick = SproutPick(self, sprout)
                pick.clicked.connect(lambda i=sprout["id"]: self.open_sprout(i))
                self.side_list.addWidget(pick)
                self.picks[sprout["id"]] = pick
        self.side_list.addStretch(1)
        self._mark_open()
        self.side_scroll.verticalScrollBar().setValue(at)

    def _folder_row(self, folder: str, many: int) -> None:
        row = look.Row(34, True, 4, 10, "sproutPick")
        folded = folder in self.folded and not self.search.text().strip()
        arrow = look.arrow_button("chevron-right" if folded else "chevron-down", "Fold")
        arrow.clicked.connect(lambda: self._fold(folder))
        row.line.setSpacing(4)
        row.line.addWidget(arrow)
        row.line.addWidget(look.Words(folder, "rowName", stretch=True), 1)
        row.line.addWidget(look.Words(str(many)))
        row.setCursor(Qt.CursorShape.PointingHandCursor)
        row.clicked.connect(lambda: self._fold(folder))
        row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        row.customContextMenuRequested.connect(lambda at: self.folder_menu(folder, row.mapToGlobal(at)))
        self.side_list.addWidget(row)
        self.heads[folder] = row

    def _fold(self, folder: str) -> None:
        self.folded ^= {folder}
        QSettings().setValue(FOLDED, json.dumps(sorted(self.folded)))
        QTimer.singleShot(0, self, self.fill_side)

    def _mark_open(self) -> None:
        for sprout_id, pick in self.picks.items():
            pick.tell("picked", "true" if self.current is not None and sprout_id == self.current["id"] else "false")

    def folder_menu(self, folder: str, at: QPoint) -> None:
        from sprigcast.app.menu_look import V1Menu, danger, row_icon

        menu = V1Menu(parent=self)
        names = sprouts.folders()
        n = names.index(folder)
        menu.addAction(row_icon("edit"), tt("Rename")).triggered.connect(lambda: self._rename_folder(folder))
        up, down = menu.addAction(look.icons.icon("chevron-up", theme.TEXT, 16), tt("Move Up")), \
            menu.addAction(look.icons.icon("chevron-down", theme.TEXT, 16), tt("Move Down"))
        up.setEnabled(n > 0)
        down.setEnabled(n < len(names) - 1)

        def move(by: int) -> None:
            names.insert(n + by, names.pop(n))
            sprouts.set_folders(names)
            self.fill_side()
        up.triggered.connect(lambda: move(-1))
        down.triggered.connect(lambda: move(1))
        menu.addSeparator()
        gone = danger(menu.addAction(row_icon("trash", True), tt("Delete Folder")))  # (its Sprouts stay)
        gone.triggered.connect(lambda: (self.flush(), sprouts.set_folders([f for f in names if f != folder]), self.reload()))
        menu.exec(at)
        menu.deleteLater()

    def _rename_folder(self, folder: str) -> None:
        from sprigcast.app.card import ask_text

        new = ask_text(self, "Rename Folder", "Name", folder, "Save")
        if new and new.strip():
            self.flush()
            sprouts.rename_folder(folder, new)
            self.reload()

    def new_folder(self, sprout_id: str = "") -> None:
        from sprigcast.app.card import ask_text

        name = " ".join((ask_text(self, "New Folder", "Name", "", "Add") or "").split())[:40]
        if name:
            sprouts.set_folders([*sprouts.folders(), name])
            if sprout_id:
                self.move_to(sprout_id, name)
            self.reload()

    def reload(self) -> None:
        """The list and the open Sprout again, as they're saved."""
        self.items = sprouts.all_sprouts()
        self.fill_side()
        if self.current is not None:
            saved = next((s for s in self.items if s["id"] == self.current["id"]), None)
            if saved is not None:
                self.current["folder"] = saved["folder"]

    def move_to(self, sprout_id: str, folder: str) -> None:
        self.flush()
        sprout = sprouts.get(sprout_id)
        if sprout is not None:
            sprouts.save({**sprout, "folder": folder})
        self.reload()

    def carry(self, pick: SproutPick, at: QPoint) -> None:
        """A Sprout under the pointer: the folder or the Sprout it would go to is outlined."""
        self.carried.setText(pick.name.full)
        self.carried.setStyleSheet(f"background: {theme.RAISED}; color: {theme.TEXT_BRIGHT}; font-weight: 800; border-radius: 9px;"
                                   f" border: 1px solid {theme.PANE_LINE}; padding: 6px 12px;")
        self.carried.adjustSize()
        self.carried.move(self.mapFromGlobal(at) + QPoint(12, 6))
        self.carried.raise_()
        self.carried.show()
        over = self._over(at)
        for row in (*self.heads.values(), *self.picks.values()):
            row.tell("over", "true" if row is over and row is not pick else "false")

    def _over(self, at: QPoint) -> look.Row | None:
        return next((r for r in (*self.heads.values(), *self.picks.values()) if r.rect().contains(r.mapFromGlobal(at))), None)

    def put_down(self, pick: SproutPick, at: QPoint) -> None:
        self.carried.hide()
        over = self._over(at)
        if over is None or over is pick:
            self.fill_side()
            return
        folder = next((f for f, r in self.heads.items() if r is over), None)
        self.flush()
        order = [s["id"] for s in sprouts.all_sprouts() if s["id"] != pick.sprout]
        if folder is None:  # before the one it was put on, in that one's folder
            other = sprouts.get(over.sprout)
            folder = other["folder"]
            order.insert(order.index(over.sprout), pick.sprout)
            sprouts.reorder(order)
        sprouts.save({**sprouts.get(pick.sprout), "folder": folder})
        self.reload()

    # Opening, making and saving ------------------------------------------------------------------------------------

    def open_sprout(self, sprout_id: str) -> None:
        self.flush()
        self.items = sprouts.all_sprouts()
        self.current = next((copy.deepcopy(s) for s in self.items if s["id"] == sprout_id), None)
        self.right.setVisible(self.current is not None)
        self.empty.setVisible(self.current is None)
        self._mark_open()
        if self.current is None:
            return
        self._tried = ""
        self.icon_button.setIcon(look.icon(words.sprout_icon(self.current), 19))
        self.name_box.setText(self.current["name"])
        self.name_box.setCursorPosition(0)
        self.on_switch.blockSignals(True)
        self.on_switch.setChecked(self.current["on"])
        self.on_switch.blockSignals(False)
        self.page.show_sprout(self.current)
        self._say_idle()
        self._look(force=True)

    def _say_idle(self) -> None:
        """The amber "Does nothing yet" line while the open sprout is on and has no When or no Do."""
        sprout = self.current
        idle = bool(sprout and sprout.get("on") and (not sprout.get("when") or not sprout.get("do")))
        if idle:  # (Petal) only what's missing
            missing = ("When or Do" if not sprout.get("when") and not sprout.get("do")
                       else "When" if not sprout.get("when") else "Do")
            self.idle_note.setText({"When or Do": tr("Does nothing yet. Add a When and a Do."),
                                    "When": tr("Does nothing yet. Add a When."),
                                    "Do": tr("Does nothing yet. Add a Do.")}[missing])
            if self.idle_note.isHidden() or self._idle_missing != missing:
                log.info("sprouts: %s is on but has no %s yet", sprout.get("id"), missing)
            self._idle_missing = missing
        else:
            self._idle_missing = ""
        self.idle_note.setVisible(idle)

    def _add(self, raw: dict[str, Any]) -> dict[str, Any] | None:
        self.flush()
        try:
            saved = sprouts.save(sprouts.clean(raw))
        except ValueError as error:
            from sprigcast.app import message

            message.warning(self, tt("Sprouts"), tr(str(error)))
            return None
        self.items = sprouts.all_sprouts()
        self.folded.discard(saved["folder"])
        self.search.clear()
        self.fill_side()
        self.open_sprout(saved["id"])
        return saved

    def make_new(self, ready: tuple | None = None) -> None:
        folder = self.current["folder"] if self.current is not None else ""
        if ready is None:
            if self._add({"name": tr("New Sprout"), "when": [], "do": [], "folder": folder}):
                self.name_box.setFocus()
                self.name_box.selectAll()
            return
        name, icon, whens, steps = copy.deepcopy(ready)
        taken = {w for s in self.items for when in s["when"] if when["kind"] == "command" for w in sprouts.words_of(when)}
        whens = [w for w in whens if w.get("word") not in taken or w["kind"] != "command"]
        for step in sprouts.every_step([s for s in (sprouts.clean_step(x) for x in steps) if s]):
            if step["kind"] == "value" and step["name"] not in {r["name"] for r in _values()}:
                from sprigcast import sprout_values

                sprout_values.make(step["name"], "whole", "", False, "always" if step["keep"] else "run")
        for step in _raw_steps(steps):
            if step["kind"] == "mute" and self.garden.mics:
                step["sound"] = self.garden.mics[0]
            elif step["kind"] in ("brightness", "flip", "shake", "glide"):
                first = (self.garden.cameras if step["kind"] == "glide" else []) or self.garden.screens
                if first:  # the game or screen, or the webcam that jumps in
                    step.update(on_kind="source", on=first[0])
        self._add({"name": tr(name), "icon": icon, "when": whens, "do": steps, "folder": folder})

    def pick_ready(self) -> None:
        from sprigcast.app.modal import modal

        tiles = [Tile(tt(name), icon, {"n": n}, "Ready-Made") for n, (name, icon, _w, _d) in enumerate(words.READY)]
        picker = Picker("Ready-Made", {"Ready-Made": tiles}, self)
        got = picker.picked if modal(picker) else None
        picker.deleteLater()
        if got is not None:
            self.make_new(words.READY[got["n"]])

    def flush(self) -> None:
        """Save what's waiting to be saved now."""
        if self.page.saver.isActive():
            self.page.saver.stop()
            self.commit()

    def commit(self) -> bool:
        """Save the open Sprout. Whether nothing is wrong with it."""
        sprout = self.current
        if sprout is None:
            return False
        problem = sprouts.why_not(sprout)
        if problem:
            # Everything else is still kept: a rename or a step isn't lost to a command word. An unfinished When
            # starts nothing; one with a word that's taken is saved only if it was already (the Chat Bot's came later)
            before = (sprouts.get(sprout["id"]) or {}).get("when", [])
            whens = [w for w in sprout["when"] if w in before or not sprouts.taken(sprout, w)]
            sprouts.save({**sprout, "when": whens})
        else:
            sprouts.save(sprout)
        self.items = sprouts.all_sprouts()
        pick = self.picks.get(sprout["id"])
        if pick is not None:  # (its icon follows its first step)
            pick.mark.show_icon(words.sprout_icon(sprout), 16, None if sprout["on"] else theme.mix(theme.MUTED, theme.PANE_FILL, 0.35))
        self.icon_button.setIcon(look.icon(words.sprout_icon(sprout), 19))
        self._say_idle()
        return not problem

    def _fit_name(self) -> None:
        room = max(90, self.width() - self.side.width() - 330)
        want = self.name_box.fontMetrics().horizontalAdvance(self.name_box.text()) + 24
        self.name_box.setFixedWidth(max(70, min(room, want)))

    def _renamed(self) -> None:
        if self.current is None:
            return
        name = " ".join(self.name_box.text().split()) or tr("New Sprout")
        if name == self.current["name"]:
            return
        self.current["name"] = name
        self.commit()
        pick = self.picks.get(self.current["id"])
        if pick is not None:
            pick.name.say(name)

    def _switched(self, on: bool) -> None:
        if self.current is None:
            return
        self.current["on"] = on
        self.commit()
        self.fill_side()

    def _pick_icon(self) -> None:
        from sprigcast.app.menu_look import PLAIN, V1Menu

        menu = V1Menu(parent=self)
        menu.setProperty(PLAIN, True)
        for name in words.SPROUT_ICONS:
            action = menu.addAction(look.icon(name, 17), name.title())
            action.triggered.connect(lambda _c=False, n=name: self._set_icon(n))
        pop_under(menu, self.icon_button)

    def _set_icon(self, name: str) -> None:
        if self.current is not None:
            self.current["icon"] = name
            self.commit()

    # Menus -------------------------------------------------------------------------------------------------------

    def _new_menu(self) -> None:
        from sprigcast.app.menu_look import V1Menu, row_icon

        menu = V1Menu(parent=self)
        menu.addAction(row_icon("sprig"), tt("New Sprout")).triggered.connect(lambda: self.make_new())
        menu.addAction(row_icon("folder"), tt("New Folder")).triggered.connect(lambda: self.new_folder())
        menu.addAction(look.icon("file", 17, theme.TEXT), tt("Open a Shared Sprout")).triggered.connect(self.open_shared)
        pop_under(menu, self.new_button)

    def sprout_menu(self, sprout_id: str, at: QPoint) -> None:
        if self.current is None or self.current["id"] != sprout_id:
            self.open_sprout(sprout_id)
        menu = self._menu()
        menu.exec(at)
        menu.deleteLater()

    def _more_menu(self) -> None:
        if self.current is not None:
            pop_under(self._menu(), self.more)

    def _menu(self):
        from sprigcast.app.menu_look import (
            NOTE,
            PLAIN,
            TICKED,
            V1Menu,
            danger,
            row_icon,
        )

        sprout = self.current
        menu = V1Menu(parent=self)
        menu.addAction(row_icon("copy"), tt("Duplicate")).triggered.connect(self.copy_sprout)
        folders = menu.addMenu(tt("Move to Folder"))
        folders.setIcon(row_icon("folder"))
        folders.setProperty(PLAIN, True)
        for folder in sprouts.folders():
            to = folders.addAction(folder.replace("&", "&&"))
            to.setProperty(TICKED, folder == sprout["folder"])
            to.triggered.connect(lambda _c=False, f=folder: self.move_to(sprout["id"], f))
        if sprout["folder"]:
            folders.addAction(tt("No Folder")).triggered.connect(lambda: self.move_to(sprout["id"], ""))
        folders.addSeparator()
        folders.addAction(tt("New Folder")).triggered.connect(lambda: self.new_folder(sprout["id"]))
        menu.addAction(look.icon("out", 17, theme.TEXT), tt("Share")).triggered.connect(self.share)
        if not (sprout["when"] and all(w["kind"] in sprouts.STREAM for w in sprout["when"])):  # (they never wait)
            menu.addSeparator()
            one = menu.addAction(row_icon("layers"), tt("One at a Time"))
            one.setProperty(TICKED, sprout["one_at_a_time"])
            one.triggered.connect(lambda: self._put("one_at_a_time", not sprout["one_at_a_time"]))
            waits = menu.addAction(row_icon("stopwatch"), tt("Each Viewer Waits"))
            waits.setProperty(NOTE, words.seconds_words(sprout["viewer_wait_s"]) if sprout["viewer_wait_s"] else tt("No Wait"))
            waits.triggered.connect(self._ask_wait)
        menu.addSeparator()
        danger(menu.addAction(row_icon("trash", True), tt("Delete"))).triggered.connect(self.remove_sprout)
        return menu

    def _put(self, name: str, value: Any) -> None:
        self.current[name] = value
        self.commit()

    def _ask_wait(self) -> None:
        from sprigcast.app.modal import modal
        from sprigcast.app.sprout_boxes import number_box
        from sprigcast.app.sprout_values_page import _Form

        card = _Form("Each Viewer Waits", self)
        box = number_box(self.current["viewer_wait_s"], 0, 86_400, lambda _v: None, True, 90)
        row = card.row("Before They Can Again", box, last=True)
        unit = QLabel(tr("s"))
        unit.setObjectName("rowWords")
        row.layout().addSpacing(8)
        row.layout().addWidget(unit)
        card.add_buttons("Save")
        if modal(card):
            self._put("viewer_wait_s", int(box.value()))
        card.deleteLater()

    def copy_sprout(self) -> None:
        self.flush()
        raw = copy.deepcopy(self.current)
        raw.pop("id", None)
        raw["name"] = tr("{name} Copy", name=raw["name"])[:60]
        for when in raw["when"]:
            if when["kind"] == "command":
                when["word"] = when["more"] = ""  # two Sprouts can't share a word
        self._add(raw)

    def remove_sprout(self) -> None:
        from sprigcast.app import message as msgbox

        if self.current is None:
            return
        said = tr("Remove “{name}”? Anyone waiting for it gets their points back.", name=self.current["name"])
        if not msgbox.confirm(self, "Delete Sprout", said, tt("Delete"), tt("Keep It")):
            return
        self.page.saver.stop()
        gone = self.current["id"]
        order = list(self.picks)
        sprouts.delete(gone)
        self.current = None
        self.items = sprouts.all_sprouts()
        self.fill_side()
        n = order.index(gone) if gone in order else 0
        left = [i for i in order if i != gone] or [s["id"] for s in self.items]
        self.open_sprout(left[min(n, len(left) - 1)] if left else "")

    def share(self) -> None:
        """A file for a friend: the Sprout with no links in it (one can hold a key)."""
        self.flush()
        got, _ = QFileDialog.getSaveFileName(self, tt("Share"), f"{self.current['name']}.sprout", f"{tt('Sprouts')} (*.sprout)")
        if got:
            with open(got, "w", encoding="utf-8") as out:
                json.dump(shared(self.current), out, ensure_ascii=False, indent=1)

    def open_shared(self) -> None:
        from sprigcast.app import message

        got, _ = QFileDialog.getOpenFileName(self, tt("Open a Shared Sprout"), "", f"{tt('Sprouts')} (*.sprout *.json)")
        if not got:
            return
        try:
            with open(got, encoding="utf-8") as saved:
                raw = json.loads(saved.read(2_000_000))
            if not isinstance(raw, dict) or raw.get("sprigcast") != SHARED or not isinstance(raw.get("sprout"), dict):
                raise ValueError
        except (OSError, ValueError):
            message.warning(self, tt("Open a Shared Sprout"), tr("That file isn't a Sprout."))
            return
        sprout = sprouts.clean({**raw["sprout"], "id": "", "folder": ""})
        sprout["on"] = False  # someone else's: it does nothing until it's been looked at
        for when in list(sprout["when"]):
            if sprouts.taken(sprout, when):
                when["word"] = when["more"] = ""
        self._add(sprout)

    # Test, Stop and the waiting line -------------------------------------------------------------------------------

    def _test(self) -> None:
        if self.current is not None:
            self.page.test()

    def _tested(self) -> None:
        self._tried, self._testing = self.current["id"], True
        self.watch.setInterval(TEST_MS)
        self._look(force=True)

    def _stop(self) -> None:
        if self.current is not None:
            sprouts.stop(self.current["id"])
            self._look(force=True)

    def _look(self, force: bool = False) -> None:
        going = self.page.settle_marks() if self._testing else False
        if not force and sprouts.version == self._seen and not self._testing:
            return
        self._seen = sprouts.version
        state = sprouts.state()
        mine = [r for r in state["running"] if self.current is not None and r["sprout"] == self.current["id"]]
        self.stop_button.setVisible(bool(mine))
        self.test_button.setVisible(not mine)
        self._show_waiting(state["waiting"])
        if self.current is None or self._tried != self.current["id"]:
            return
        testing = next((r for r in mine if r["trying"]), None)
        if testing is not None:
            self.page.show_marks(testing["marks"])
        elif self._testing:
            result = sprouts.RESULTS.get(self.current["id"])
            if result is not None and result.get("marks"):
                self.page.show_marks(result["marks"])
            self._testing = going = False
        if not self._testing and not going:
            self.watch.setInterval(WATCH_MS)

    def _show_waiting(self, waiting: list[dict]) -> None:
        self.wait_row.setVisible(bool(waiting))
        self.wait_words.say(tt("{n} Waiting", n=len(waiting)))
        self._waiting = waiting

    def _waiting_menu(self) -> None:
        """Who's in the line; a click takes them out, and their points go back."""
        from PySide6.QtGui import QIcon

        from sprigcast.app import platform_logos
        from sprigcast.app.menu_look import NOTE, PLAIN, V1Menu

        menu = V1Menu(parent=self)
        menu.setProperty(PLAIN, True)
        menu.heading(tt("Take Out of the Line"))
        for row in self._waiting[:30]:
            action = menu.addAction(QIcon(platform_logos.tile(row.get("platform") or "twitch", 18)), row["user"].replace("&", "&&"))
            action.setProperty(NOTE, row["name"][:24])
            action.triggered.connect(lambda _c=False, i=row["id"]: (sprouts.drop(i), self._look(force=True)))
        menu.exec(self.wait_row.mapToGlobal(QPoint(8, -menu.sizeHint().height())))
        menu.deleteLater()

    def _add_plugin(self, plugin: str) -> None:
        if self.open_store is not None:
            self.open_store(plugin)
            self.page.draw()  # Needs <plugin> goes once it's added

    def _sign_in(self) -> None:
        if self.sign_in is not None:
            self.sign_in()
            self.page.draw()

    # The window --------------------------------------------------------------------------------------------------

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.watch.start()
        from sprigcast.app import size_limits
        from sprigcast.app.card import fit_window

        fit_window(self)
        size_limits.on_show(self)  # (user 12-27) a smallest and largest size to drag it to
        self._fit_name()

    def hideEvent(self, event) -> None:
        self.watch.stop()
        super().hideEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.setFocus()  # (Enter keeps what was typed; it never closes the window)
            return
        super().keyPressEvent(event)

    def done(self, result: int) -> None:
        self._renamed()
        self.flush()
        super().done(result)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.side.setFixedWidth(LEFT_SMALL if event.size().width() < SMALL_BELOW else LEFT_W)
        self._fit_name()

    def sizeHint(self) -> QSize:
        return QSize(*SIZE)


def _values() -> list[dict[str, Any]]:
    from sprigcast import sprout_values

    return sprout_values.rows()


def _raw_steps(steps: list[dict]) -> list[dict]:
    return [x for s in steps for x in (s, *_raw_steps(s.get("do") or []), *_raw_steps(s.get("else") or []))]


def shared(sprout: dict[str, Any]) -> dict[str, Any]:
    """A Sprout as a file to give away: no links (one can hold a key), files by name only."""
    out = copy.deepcopy(sprout)
    for step in sprouts.every_step(out["do"]):
        if step["kind"] == "link":
            step["url"] = ""
        for name in ("file", "program"):
            if step.get(name):
                step[name] = ""  # (a path says whose PC it was on)
        if step["kind"] == "api":
            step["fields"] = {k: v for k, v in step["fields"].items() if k not in ("settings.url", "settings.path")}
    for when in out["when"]:
        if when["kind"] == "program":
            when["program"] = when["program"].replace("\\", "/").rpartition("/")[2]
    for name in ("id", "folder", "on"):
        out.pop(name, None)
    return {"sprigcast": SHARED, "sprout": out}


def open_sprouts(window) -> SproutsWindow:
    """From the main window: Tools › Sprouts."""
    from sprigcast.app.modal import modal

    def store(plugin: str) -> None:
        window.open_plugin_store(find=plugin)

    def sign_in() -> None:
        window._open_settings("Destinations")

    dialog = SproutsWindow(window, getattr(window, "collection", None), store if hasattr(window, "open_plugin_store") else None,
                           sign_in if hasattr(window, "_open_settings") else None)
    modal(dialog)
    return dialog
