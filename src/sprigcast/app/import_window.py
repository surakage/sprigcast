"""Import (0.7, Petal's imp-pick / imp-done mockups): bring a scene collection over from OBS Studio, Streamlabs, Meld
or a file, in one window.

Pick: From (the apps, with how many collections this computer has of each), Pick One (that app's collections, each
with its scene count and when it last changed) and What Comes Over (counted from the picked file itself). Done: the
new garden, what was Brought In (counted from the garden made) and what Needs A Look (the import notes, with Open on
a line about one leaf, and Add for a store plugin it needs).

The import itself is GardensMenu.import_garden, as the Gardens menu's Import does (that menu keeps all its entries).
Nothing here is made up: a count that can't be read is left out.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import card as cards
from sprigcast.app import theme
from sprigcast.app.menu_look import line_mark
from sprigcast.core import convert
from sprigcast.core.lang import machine_words, tr, tt

if TYPE_CHECKING:
    from sprigcast.app.main_window import MainWindow

log = logging.getLogger(__name__)

SIDE_BY_SIDE = 900  # What Comes Over / Needs A Look beside the other cards from this width
FROM = (  # (key, name, tile letters, fill, ink)
    ("obs", "OBS Studio", "OBS", "#5b6b8f", "#ffffff"),
    ("streamlabs", "Streamlabs", "SL", "#31c3a2", "#08251e"),
    ("meld", "Meld", "M", "#7b4dff", "#ffffff"),
    ("file", "A File", "", "", ""),
)
# (0.8 flat, Petal pc-08 set 6) From's tiles keep a thin edge and wear a pearl ring when picked; Pick One's rows lie
# flat between hairlines, the picked one raised with a tick at its right
TILE_STYLE = (f"QPushButton#importRow {{ background: {theme.RAISED}; border: 1px solid {theme.PANE_LINE};"
              " border-radius: 12px; text-align: left; padding: 0; }"
              f"QPushButton#importRow:hover {{ background: {theme.RAISED_HOVER}; }}"
              f"QPushButton#importRow:checked {{ border: 2px solid {theme.TEXT_BRIGHT}; }}"
              "QPushButton#importRow QLabel { background: transparent; }")
FLAT_ROW_STYLE = (f"QPushButton#importRow {{ background: transparent; border: none; border-radius: 0;"
                  f" border-bottom: 1px solid {theme.PANE_LINE}; text-align: left; padding: 0; }}"
                  f"QPushButton#importRow:hover {{ background: {theme.SELECT_BG}; }}"
                  f"QPushButton#importRow:checked {{ background: {theme.RAISED}; }}"
                  "QPushButton#importRow QLabel { background: transparent; }")
EDGE = 24  # (flat) bars, rows and the foot words start here
SUB = f"color: {theme.LABEL}; font-weight: 600;"
NAME = f"color: {theme.TEXT_BRIGHT}; font-weight: 800;"
TICK = f"color: {theme.ACCENT}; font-weight: 900; background: transparent;"


def _tile(key: str, size: int = 40):
    from sprigcast.app import icons, platform_logos

    for k, _name, letters, fill, ink in FROM:
        if k == key and letters:
            return platform_logos.tile(None, size, letters, fill, ink)
    return icons.tile_icon("folder", "slate", size=size).pixmap(QSize(size, size))


def when_words(seconds_ago: float) -> str:
    """When a file last changed, the way people say it."""
    days = seconds_ago / 86400
    if days < 1:
        return "Changed Today"
    if days < 2:
        return "Changed Yesterday"
    if days < 7:
        return "Changed This Week"
    if days < 31:
        return "Changed This Month"
    if days < 62:
        return "Changed Last Month"
    if days < 365:
        return "Changed This Year"
    return "Changed Over a Year Ago"


SOUND_IDS = ("wasapi_input_capture", "wasapi_output_capture", "coreaudio_input_capture", "coreaudio_output_capture",
             "pulse_input_capture", "pulse_output_capture", "wasapi_process_output_capture")


def counts(path: Path) -> dict[str, Any] | None:
    """What a collection file holds, counted from the file: scenes, sources (all but scenes), sounds, the app, and
    whether OBS's profile beside it brings stream settings. None when it can't be read."""
    try:
        data = convert.read_json(path)
        app = convert.detect(data)
        if app == "streamlabs":
            data, _ = convert.streamlabs_to_obs(data)
        elif app == "meld":
            data, _ = convert.meld_to_obs(data)
        elif app != "obs":
            return {"app": app} if app else None
        raw = [s for s in data.get("sources", []) if isinstance(s, dict)]
        scenes = sum(1 for s in raw if s.get("id") == "scene")
        sources = sum(1 for s in raw if s.get("id") not in ("scene", "group"))
        sounds = sum(1 for s in raw if s.get("id") in SOUND_IDS)
        profile = convert.find_profile(path) if app == "obs" else None
        return {"app": app, "scenes": scenes, "sources": sources, "sounds": sounds, "profile": profile is not None,
                "name": convert.guess_name(path, convert.read_json(path) if app != "obs" else data)}
    except Exception:  # noqa: BLE001 (a file another app is writing, or not a collection)
        log.info("import window: %s couldn't be counted", path.name, exc_info=True)
        return None


class _Row(QPushButton):
    """A raised, checkable row: an optional tile or dot, a bold name and a line under it; outlined green when picked."""

    def __init__(self, name: str, line: str, tile=None, dot: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("importRow")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(FLAT_ROW_STYLE if dot else TILE_STYLE)
        row = QHBoxLayout(self)
        row.setContentsMargins(EDGE, 10, EDGE, 10) if dot else row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(14)
        self.dot = None
        if tile is not None:
            mark = QLabel()
            mark.setPixmap(tile)
            row.addWidget(mark)
        elif dot:
            self.dot = QLabel()
            self.dot.setFixedSize(22, 22)
            row.addWidget(self.dot)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.name = QLabel(name)
        self.name.setStyleSheet(NAME)
        self.line = QLabel(line)
        self.line.setStyleSheet(SUB)
        words.addWidget(self.name)
        words.addWidget(self.line)
        row.addLayout(words, 1)
        self.tick = None
        if dot:
            self.tick = QLabel("✓")
            self.tick.setStyleSheet(TICK)
            row.addWidget(self.tick)
        self.toggled.connect(self._dot)
        self._dot(False)

    def _dot(self, on: bool) -> None:
        if self.tick is not None:
            self.tick.setVisible(on)
        if self.dot is not None:
            # picked: a green ring round a dot; not picked: an empty ring (Petal: a solid dot read as filled)
            self.dot.setStyleSheet(f"background: {theme.ACCENT_TEXT if on else 'transparent'}; border-radius: 11px;"
                                   f" border: {'6px' if on else '2px'} solid {theme.ACCENT if on else theme.LABEL};")

    def sizeHint(self) -> QSize:  # noqa: N802 (the layout inside, never a text button's size)
        return self.layout().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.layout().minimumSize()


def _fact(icon: str, colour: str, name: str, line: str, ticked: bool = True) -> QFrame:
    """A raised row on What Comes Over / Brought In: a tile (or a tick), the count and what it becomes."""

    box = QFrame()
    box.setObjectName("importFact")
    # (0.8 flat) a flat row between hairlines, edge to edge
    box.setStyleSheet(f"#importFact {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}"
                      " QLabel { background: transparent; }")
    row = QHBoxLayout(box)
    row.setContentsMargins(EDGE, 10, EDGE, 10)
    row.setSpacing(14)
    mark = QLabel()
    if icon:
        line_mark(mark, icon, 26)  # (user 12-26) plain line icons
    else:
        mark.setText("✓")
        mark.setStyleSheet(TICK)
    row.addWidget(mark)
    words = QVBoxLayout()
    words.setSpacing(1)
    top = QLabel(name)
    top.setStyleSheet(NAME)
    under = QLabel(line)
    under.setStyleSheet(SUB)
    under.setWordWrap(True)
    words.addWidget(top)
    words.addWidget(under)
    row.addLayout(words, 1)
    if icon and ticked:
        tick = QLabel("✓")
        tick.setStyleSheet(TICK)
        row.addWidget(tick)
    return box


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()


class ImportWindow(cards.CardDialog):
    """Gardens › Import… : pick where from and which collection, see what comes over, then what came in."""

    def __init__(self, window: MainWindow, found: dict[str, list[Path]] | None = None):
        from sprigcast.app import pop_look

        room = cards.screen_room(window)
        self.wide = min(1160, room.width() - 24) if room is not None else 1160
        super().__init__("Import", window, width=self.wide)
        self.flat_shell(("in", "blue"))  # (0.8 flat, Petal set 6) head bar with its blue tile, foot bar, no shadow
        self.body.setContentsMargins(0, 0, 0, 0)
        self.window_ = window
        self.menu = getattr(window, "gardens", None)
        if found is None:
            found = self.menu._other_apps() if self.menu is not None else {}
        self.found = found
        self.picked_app = ""
        self.picked: Path | None = None
        self._counted: dict[Path, tuple[float, dict | None]] = {}
        self.pages = QStackedWidget()
        self.pages.addWidget(self._pick_page())
        self.pages.addWidget(self._done_page())
        self.body.addWidget(self.pages, 1)
        self.go = self.add_buttons("Import", cancel="Cancel", close=False)
        self.cancel = self.button_row.itemAt(1).widget()  # (after the stretch)
        self.go.setDefault(True)
        self.go.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        try:
            self.go.clicked.disconnect()
        except (RuntimeError, TypeError):
            pass
        self.go.clicked.connect(self._import)
        self.done_button = pop_look.button("Done", pop_look.CLOSE_PILL)
        self.done_button.clicked.connect(self.accept)
        self.done_button.hide()
        self.button_row.addWidget(self.done_button)
        first = next((k for k, _n, *_ in FROM if self.found.get(k)), "file")
        self._from(first)

    # Pick ---------------------------------------------------------------------------------

    def _columns(self) -> QBoxLayout:
        side = self.wide >= SIDE_BY_SIDE
        box = QBoxLayout(QBoxLayout.Direction.LeftToRight if side else QBoxLayout.Direction.TopToBottom)
        box.setSpacing(0)  # (flat) the panes are split by one line, not a gap
        return box

    def _split(self) -> QFrame:
        """(flat) the one line between the two panes, across or down as they stand."""
        line = QFrame()
        if self.wide >= SIDE_BY_SIDE:
            line.setFixedWidth(1)
        else:
            line.setFixedHeight(1)
        line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        return line

    @staticmethod
    def _well(text: str) -> QLabel:
        """(flat) a quiet sentence on the well shade, filling the rest of its pane."""
        note = QLabel(text)
        note.setObjectName("importWell")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        note.setStyleSheet(f"#importWell {{ background: {theme.BG}; color: {theme.MUTED}; border: none;"
                           f" padding: 12px 20px 12px {EDGE}px; }}")
        return note

    def _pick_page(self) -> QWidget:
        page = QWidget()
        cols = self.pick_cols = self._columns()
        page.setLayout(cols)
        cols.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        left.setSpacing(0)
        from_card, from_box = cards.flat_section("From", spacing=0, margins=(EDGE, 12, 20, 14))
        from_card.bar.setStyleSheet(from_card.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        grid = QGridLayout()
        grid.setSpacing(10)
        self.apps: dict[str, _Row] = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        for n, (key, name, *_rest) in enumerate(FROM):
            files = self.found.get(key) or []
            if key == "file":
                line = tr("SprigCast, OBS, Streamlabs or Meld")
            elif key == "meld":
                line = tr("Pick Its Session File")  # Meld's sessions aren't looked for: it has no one folder
            else:
                line = tr(machine_words("{n} Found on This PC", title=True), n=len(files)) if files else \
                    tr("None Found")
            row = _Row(tt(name), line, _tile(key))
            row.clicked.connect(lambda _=False, k=key: self._from(k))
            group.addButton(row)
            grid.addWidget(row, n // 2, n % 2)
            self.apps[key] = row
        from_box.addLayout(grid)
        left.addWidget(from_card)
        self.pick_card, self.pick_box = cards.flat_section("Pick One", spacing=0, margins=(0, 0, 0, 0))
        bar = cards.flat_bar_row(self.pick_card)
        bar.addStretch(1)
        self.pick_count = QLabel()
        self.pick_count.setStyleSheet(f"color: {theme.MUTED}; font-weight: 700; background: transparent; border: none;")
        bar.addWidget(self.pick_count)
        self.pick_rows = QVBoxLayout()
        self.pick_rows.setSpacing(0)
        self.pick_box.addLayout(self.pick_rows)
        left.addWidget(self.pick_card)
        left.addStretch(1)
        cols.addLayout(left, 3)
        cols.addWidget(self._split())
        right = QVBoxLayout()
        right.setSpacing(0)
        self.over_card, over = cards.flat_section("What Comes Over", spacing=0, margins=(0, 0, 0, 0))
        self.over_card.bar.setStyleSheet(
            self.over_card.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        self.over_rows = QVBoxLayout()
        self.over_rows.setSpacing(0)
        over.addLayout(self.over_rows)
        right.addWidget(self.over_card)
        right.addWidget(self._well(tr("Stream keys never come over.")), 1)
        cols.addLayout(right, 2)
        return page

    def _from(self, key: str) -> None:
        if key in ("file", "meld"):
            self.apps[key].setChecked(False)
            path = self._ask_file(key)
            if path is None:
                if self.picked_app in self.apps:
                    self.apps[self.picked_app].setChecked(True)
                elif not self.picked_app:
                    self._fill_pick([])
                return
            self.picked_app = key
            self.apps[key].setChecked(True)
            self._fill_pick([path])
            return
        self.picked_app = key
        self.apps[key].setChecked(True)
        self._fill_pick(self.found.get(key) or [])

    def _ask_file(self, key: str) -> Path | None:
        from sprigcast.core import pack

        types = (f"SprigCast, OBS, Streamlabs or Meld (*.json *{pack.PACK_SUFFIX} *{convert.OVERLAY_SUFFIX})"
                 if key == "file" else "Meld (*.json)")
        start = str(self.menu._exports()) if self.menu is not None else ""
        path, _ = QFileDialog.getOpenFileName(self, tr("Import"), start, tr(types))
        return Path(path) if path else None

    def _count(self, path: Path) -> dict | None:
        try:
            stamp = path.stat().st_mtime
        except OSError:
            return None
        known = self._counted.get(path)
        if known is None or known[0] != stamp:
            known = self._counted[path] = (stamp, counts(path))
        return known[1]

    def _fill_pick(self, files: list[Path]) -> None:
        _clear(self.pick_rows)
        self.choices = QButtonGroup(self)
        self.choices.setExclusive(True)
        names = {}
        if self.picked_app == "streamlabs" and files:
            names = convert.streamlabs_names(files[0].parent)
            files = [f for f in files if not names or f.stem in names]
        self.rows: dict[Path, _Row] = {}
        for path in files:
            info = self._count(path) if path.suffix == ".json" else None
            name = names.get(path.stem) or (info or {}).get("name") or path.stem.replace("_", " ")
            bits = []
            if info and "scenes" in info:
                bits.append(tr("{n} Scenes", n=info["scenes"]) if info["scenes"] != 1 else tr("1 Scene"))
            try:
                bits.append(tr(when_words(time.time() - path.stat().st_mtime)))
            except OSError:
                pass
            row = _Row(name, " · ".join(bits), dot=True)
            row.clicked.connect(lambda _=False, p=path: self._pick(p))
            self.choices.addButton(row)
            self.pick_rows.addWidget(row)
            self.rows[path] = row
        self.pick_count.setText(tr("{n} Found", n=len(files)) if len(files) > 1 else "")
        if not files:
            none = QLabel(machine_words(tr("No collections from this app on this PC. Pick A File to bring one in.")))
            none.setStyleSheet(theme.MUTED_STYLE + f"; padding: 12px 20px 12px {EDGE}px;")
            none.setWordWrap(True)
            self.pick_rows.addWidget(none)
        self.picked = None
        self._pick(files[0] if files else None)

    def _pick(self, path: Path | None) -> None:
        self.picked = path
        if path is not None and path in self.rows:
            self.rows[path].setChecked(True)
        self.go.setEnabled(path is not None)
        _clear(self.over_rows)
        info = self._count(path) if path is not None and path.suffix == ".json" else None
        if path is not None and (info is None or "scenes" not in info):
            # a SprigCast export, a pack or a Streamlabs overlay: comes over whole
            self.over_rows.addWidget(_fact("garden", "green", tr("The Whole Garden"),
                                           tr("Its blooms, groups, sprigs and sounds")))
            return
        if info is None:
            return
        self.over_rows.addWidget(_fact("bloom", "green", tr("{n} Scenes", n=info["scenes"]), tr("Become Blooms")))
        self.over_rows.addWidget(_fact("vcam", "teal", tr("{n} Sources", n=info["sources"]), tr("Become Sprigs")))
        if info["sounds"]:
            self.over_rows.addWidget(_fact("mixer", "orange", tr("{n} Sounds", n=info["sounds"]),
                                           tr("With Their Volume and Filters")))
        if info["profile"]:
            self.over_rows.addWidget(_fact("live", "green", tr("Stream Settings"),
                                           tr("Frame Rate, Recording and Encoder")))

    # Import and Done ------------------------------------------------------------------

    def _import(self) -> None:
        if self.picked is None or self.menu is None:
            return
        info = self._count(self.picked) if self.picked.suffix == ".json" else None
        col = self.window_.collection
        globals_ = set(col.global_device_ids())
        self._mine = {s.id for s in col.sources if s.id in globals_}  # your own mic and desktop sound come along
        problem = self.menu.import_garden(self.picked, show_notes=False)
        if problem:
            from sprigcast.app import message as msgbox

            msgbox.warning(self, tr("Import"), tr(problem))
            return
        self._fill_done(info)
        pick = self.pages.widget(0)
        self.pages.setCurrentIndex(1)
        self.pages.removeWidget(pick)  # the window hugs what came in, not the taller pick page
        pick.hide()
        self.cancel.hide()
        self.go.hide()
        self.done_button.show()
        self.done_button.setDefault(True)
        self.done_button.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)

    def _done_page(self) -> QWidget:
        page = QWidget()
        cols = self.done_cols = self._columns()
        page.setLayout(cols)
        cols.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        left.setSpacing(0)
        head, head_box = cards.flat_section("", spacing=0, margins=(EDGE, 14, 20, 14))
        row = QHBoxLayout()
        row.setSpacing(16)
        from sprigcast.app import platform_logos

        mark = QLabel()
        mark.setPixmap(platform_logos.tile(None, 40, "✓", theme.ACCENT, theme.ACCENT_TEXT))
        row.addWidget(mark)
        words = QVBoxLayout()
        words.setSpacing(1)
        self.ready = QLabel()
        self.ready.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 15pt;")
        self.ready_from = QLabel()
        self.ready_from.setStyleSheet(SUB)
        words.addWidget(self.ready)
        words.addWidget(self.ready_from)
        row.addLayout(words, 1)
        from sprigcast.app import pop_look

        self.open_it = pop_look.button("Open It", pop_look.GO_PILL)
        self.open_it.clicked.connect(self._open_it)
        row.addWidget(self.open_it)
        self.open_now = QLabel(tr("✓ Open Now"))
        self.open_now.setStyleSheet(f"color: {theme.ACCENT}; border: 1px solid {theme.SECTION_EDGE};"
                                    " border-radius: 13px; padding: 4px 12px; font-weight: 700; background: transparent;")
        row.addWidget(self.open_now, 0, Qt.AlignmentFlag.AlignVCenter)
        head_box.addLayout(row)
        left.addWidget(head)
        brought, brought_box = cards.flat_section("Brought In", spacing=0, margins=(0, 0, 0, 0))
        self.brought = QGridLayout()
        self.brought.setSpacing(0)
        brought_box.addLayout(self.brought)
        left.addWidget(brought)
        left.addStretch(1)
        cols.addLayout(left, 3)
        cols.addWidget(self._split())
        right = QVBoxLayout()
        right.setSpacing(0)
        self.look_card, look = cards.flat_section("Needs a Look", spacing=0, margins=(0, 0, 0, 0))
        self.look_card.bar.setStyleSheet(
            self.look_card.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        self.look_rows = QVBoxLayout()
        self.look_rows.setSpacing(0)
        look.addLayout(self.look_rows)
        right.addWidget(self.look_card)
        right.addWidget(self._well(tr("Shared logs get types only, never names.")), 1)
        cols.addLayout(right, 2)
        return page

    def _fill_done(self, info: dict | None) -> None:
        from sprigcast import plugin_store
        from sprigcast.app import gardens_menu

        w = self.window_
        shelf = self.menu.shelf
        entry = getattr(self.menu, "last_entry", None)
        name = entry.name if entry is not None else shelf.garden().name
        self.ready.setText(tr("{name} Is Ready", name=name))
        source = dict((k, n) for k, n, *_ in FROM).get(self.picked_app, "")
        self.ready_from.setText(tr("A New Garden From {app}", app=source) if source and source != "A File"
                                else tr("A New Garden"))
        is_open = entry is None or shelf.garden().id == entry.id
        self.open_it.setVisible(not is_open)
        self.open_now.setVisible(is_open)
        _clear(self.brought)
        col = w.collection if is_open else None
        facts = []
        if col is not None:
            leaves = [s for s in col.sources if s.id not in getattr(self, "_mine", set())]
            sounds = [s for s in leaves if s.kind in convert.SOUND_SHAPED[:3]]
            facts.append((tr("{n} Blooms", n=len(col.scenes)), tr("All Scenes") if info and info.get("scenes") ==
                          len(col.scenes) else tr("From {n} Scenes", n=info["scenes"]) if info else ""))
            facts.append((tr("{n} Sprigs", n=len(leaves)),
                          tr("Of {n} Sources", n=info["sources"]) if info and "sources" in info else ""))
            if sounds:
                facts.append((tr("{n} Sounds", n=len(sounds)), tr("Volume and Filters")))
        if info and info.get("profile"):
            facts.append((tr("Stream Settings"), tr("Frame Rate and Encoder")))
        for n, (top, line) in enumerate(facts):
            last_alone = n == len(facts) - 1 and n % 2 == 0  # (Petal 421) its line runs the full width
            self.brought.addWidget(_fact("", "", top, line), n // 2, n % 2, 1, 2 if last_alone else 1)
        _clear(self.look_rows)
        notes = list(getattr(self.menu, "last_notes", []) or [])
        plugins = plugin_store.needed(w.collection, getattr(w, "plugins_dir", None)) if is_open else []
        by_name = {c.name: c.id for c in w.collection.sources} if is_open else {}
        for plugin, names in plugins:
            self.look_rows.addWidget(self._look_row(tr("Add the {name} Plugin", name=plugin.name),
                                                    ", ".join(names[:3]), "Add",
                                                    lambda _=False, p=plugin: gardens_menu.add_store_plugin(w, p)))
        shown = 0
        for _title, lines in gardens_menu.report_groups(notes):
            for line in lines:
                if shown >= gardens_menu.REPORT_SHOWN:
                    break
                shown += 1
                head, _, rest = line.partition(":")
                sid = by_name.get(head.strip())
                self.look_rows.addWidget(self._look_row(head.strip() if rest else line, rest.strip(),
                                                        "Open" if sid else "",
                                                        (lambda _=False, s=sid: gardens_menu.open_source(w, s))
                                                        if sid else None))
        if len(notes) > shown:
            more = QLabel(tr("…and {value} more", value=len(notes) - shown))
            more.setStyleSheet(theme.MUTED_STYLE + f"; padding: 8px 20px 8px {EDGE}px;")
            self.look_rows.addWidget(more)
        if not notes and not plugins:
            fine = QLabel(tr("Nothing to check: everything came over."))
            fine.setStyleSheet(f"color: {theme.TEXT}; padding: 12px 20px 12px {EDGE}px;")
            self.look_rows.addWidget(fine)

    def _look_row(self, name: str, line: str, action: str, go) -> QFrame:
        box = QFrame()
        box.setObjectName("importLook")
        box.setStyleSheet(f"#importLook {{ background: transparent; border: none;"
                          f" border-bottom: 1px solid {theme.PANE_LINE}; }} QLabel {{ background: transparent; }}")
        row = QHBoxLayout(box)
        row.setContentsMargins(EDGE, 10, 20, 10)
        row.setSpacing(12)
        bang = QLabel("!")
        bang.setStyleSheet(f"color: {theme.WARN}; font-weight: 900;")
        row.addWidget(bang, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(1)
        top = QLabel(tr(name))
        top.setStyleSheet(NAME)
        top.setWordWrap(True)
        words.addWidget(top)
        if line:
            line = tr(line)
            under = QLabel(line[:1].upper() + line[1:])  # "the VLC Video Source…" under its name
            under.setStyleSheet(SUB)
            under.setWordWrap(True)
            words.addWidget(under)
        row.addLayout(words, 1)
        if action and go is not None:
            from sprigcast.app import pop_look

            button = pop_look.button(action, theme.button_style(14, "6px 16px") +
                                     (theme.SAVE_COLORS if action == "Add" else theme.INFO_COLORS))

            def pressed(_=False, b=button) -> None:
                result = go()
                if action == "Add":
                    b.setText(tr("✓ Added") if result is None else tr("Try Again"))
                    b.setEnabled(result is not None)
                elif result:
                    b.setText(tr("✓ Opened"))
            button.clicked.connect(pressed)
            row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        return box

    def _open_it(self) -> None:
        entry = getattr(self.menu, "last_entry", None)
        if entry is None:
            return
        problem = self.menu.switch("garden", entry.id)
        if problem:
            from sprigcast.app import message as msgbox

            msgbox.warning(self, tr("Import"), tr(problem))
            return
        self._fill_done(self._count(self.picked) if self.picked is not None and self.picked.suffix == ".json" else None)
