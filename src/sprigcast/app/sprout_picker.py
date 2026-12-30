"""+ Add beside When and + Add Step (Petal's sprouts-add): groups left, tiles three across, search over all of them.
One that can't be used yet is dim, and a click on it goes to its sign-in or its plugin."""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from sprigcast import sprouts
from sprigcast.app import platform_logos, theme
from sprigcast.app import sprout_look as look
from sprigcast.app import sprout_words as words
from sprigcast.app.card import CardWindow
from sprigcast.core.lang import tr, tt

SIZE = (760, 550)
SIDE_W, TILE_H, ACROSS = 180, 58, 3


@dataclass
class Tile:
    label: str
    icon: str
    row: dict[str, Any]
    group: str
    logo: str = ""
    why: str = ""  # why it can't be used yet
    go: Callable[[], None] | None = field(default=None, repr=False)  # what gets it ready


def when_tiles(ctx) -> dict[str, list[Tile]]:
    from sprigcast.app import shown_places

    gone = shown_places.chat_hidden()
    out: dict[str, list[Tile]] = {}
    for group, kinds in words.WHEN_GROUPS.items():
        if group.lower() in gone:  # (user 12-30) Twitch's own and TikTok's own only while you're there
            continue
        out[group] = []
        for kind in kinds:
            if words.WHEN_ONLY.get(kind) in gone:
                continue
            why = sprouts.when_needs({"kind": kind})
            out[group].append(Tile(words.when_label(kind), words.WHEN_ICONS[kind], {"kind": kind}, group,
                                   why=why, go=ctx.sign_in if why else None))
    return out


# A step of its own does these already; Any SprigCast Action still finds them
_SAID = {"filter.set", "item.toggle", "sound.toggle", "item.place", "item.place:by", "source.rotate", "alerts.play"}


def step_tiles(ctx, inside: tuple[str, ...]) -> dict[str, list[Tile]]:
    from sprigcast import light_steps, sprout_actions

    ready = sprout_actions.ready()
    out: dict[str, list[Tile]] = {}
    for group, entries in words.STEP_GROUPS.items():
        out[group] = []
        for entry in entries:
            if isinstance(entry, tuple):
                label, icon, kind, given = entry
                out[group].append(Tile(tt(label), icon, {"kind": kind, **given}, group))
                continue
            if entry.startswith("api:"):
                entry = entry[4:]
                out[group].append(Tile(tt(ready[entry].label), "filters", {"kind": "api", "do": entry}, group))
                continue
            if entry == "lights" and not light_steps.available():
                continue  # (Lights office) only once a light is added
            plugin = sprouts.needs({"kind": entry})
            tile = Tile(tt(sprouts.STEPS[entry][0]), words.STEP_ICONS[entry], {"kind": entry}, group)
            if plugin:
                tile.why, tile.go = tr("Needs {plugin}", plugin=plugin), lambda p=plugin: ctx.add_plugin(p)
            elif entry in ("next", "leave") and not set(inside) & set(words.LOOPS):
                tile.why = tr("Only inside a loop")
            elif entry in sprouts.BLOCKS and len(inside) >= sprouts.DEEPEST:
                tile.why = tr("Two levels deep at most")
            out[group].append(tile)
        out[group] += [Tile(tt(r.label), words.API_ICONS.get(r.key, words.GROUP_ICONS[group]), {"kind": "api", "do": r.key}, group) for r in ready.values()
                       if r.group == group and r.key not in _SAID]
    return {group: tiles for group, tiles in out.items() if tiles}


class TileButton(look.Row):
    def __init__(self, tile: Tile):
        super().__init__(TILE_H, True, 12, 8, "sproutTile")
        self.tile = tile
        self.setFixedHeight(TILE_H)
        off = bool(tile.why)
        self.line.addWidget(look.Mark(tile.icon, 17, theme.MUTED if off else None, tile.logo))
        label = QLabel(tile.label)
        label.setObjectName("tileName")
        label.setWordWrap(True)
        label.setProperty("off", "true" if off else "false")
        self.line.addWidget(label, 1)
        self.setToolTip(tr(tile.why) if off else "")
        self.setAccessibleName(tile.label)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor if not off or tile.go else Qt.CursorShape.ArrowCursor)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(event)


class Picker(CardWindow):
    """picked is the row to add after accept()."""

    LEAST, MOST = (620, 420), (1000, 760)

    def __init__(self, title: str, groups: dict[str, list[Tile]], parent: QWidget | None = None, first: str = ""):
        super().__init__(title, parent, SIZE, "settingsWindow")
        from sprigcast.app import settings_window as sw
        from sprigcast.app.sound_pickers import search_field

        self.card.setStyleSheet(sw.window_style() + look.sheet() + f"#settingsWindow {{ background: {theme.PANE_FILL};"
                                f" border: 1px solid {theme.EDGE_STRONG}; border-radius: 18px; }}")
        self.groups, self.picked = groups, None
        self.group = first if first in groups else next(iter(groups))
        root = QVBoxLayout(self.card)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(16, 8, 14, 8)
        name = QLabel(tt(title))
        name.setObjectName("sproutTitle")
        name.setFixedWidth(SIDE_W - 16)
        self.search = search_field("Search")
        self.search.textChanged.connect(lambda _t: self.fill())
        head.addWidget(name)
        head.addWidget(self.search, 1)
        root.addLayout(head)
        root.addWidget(line())
        middle = QHBoxLayout()
        middle.setSpacing(0)
        side = QWidget()
        side.setObjectName("sproutPane")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side.setFixedWidth(SIDE_W)
        rows = QVBoxLayout(side)
        rows.setContentsMargins(8, 8, 8, 8)
        rows.setSpacing(2)
        self.side: dict[str, look.Row] = {}
        for group in groups:
            row = look.Row(34, True, 10, 8, "sproutPick")
            logo = group.lower() if platform_logos.has_logo(group.lower()) else ""
            row.line.addWidget(look.Mark(words.GROUP_ICONS.get(group, "leaf"), 15, theme.MUTED, logo))
            row.line.addWidget(look.Words(tt(group), "rowName"))
            row.line.addStretch(1)
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            row.clicked.connect(lambda g=group: self.open_group(g))
            rows.addWidget(row)
            self.side[group] = row
        rows.addStretch(1)
        if len(groups) > 1:
            middle.addWidget(side)
            middle.addWidget(line(up=True))
        self.scroller = scroll_area(theme.BG)
        well = QWidget()
        well.setObjectName("sproutWell")
        well.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.grid = QGridLayout(well)
        self.grid.setContentsMargins(14, 14, 14, 14)
        self.grid.setSpacing(10)
        for col in range(ACROSS):
            self.grid.setColumnStretch(col, 1)
        self.scroller.setWidget(well)
        middle.addWidget(self.scroller, 1)
        root.addLayout(middle, 1)
        root.addWidget(line())
        foot = QHBoxLayout()
        foot.setContentsMargins(14, 10, 16, 12)
        foot.addStretch(1)
        cancel = look.pill("Cancel", theme.CANCEL_COLORS, 34)
        cancel.clicked.connect(self.reject)
        foot.addWidget(cancel)
        root.addLayout(foot)
        self.tiles: list[TileButton] = []
        self.fill()
        self.search.setFocus()

    def open_group(self, group: str) -> None:
        self.group = group
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.fill()

    def fill(self) -> None:
        asked = self.search.text().lower().split()
        if asked:
            seen: dict[str, Tile] = {}
            for tiles in self.groups.values():
                for tile in tiles:
                    if all(w in f"{tile.label} {tt(tile.group)}".lower() for w in asked):
                        seen.setdefault(tile.label, tile)
            tiles = list(seen.values())
        else:
            tiles = self.groups[self.group]
        for group, row in self.side.items():
            row.tell("picked", "true" if group == self.group and not asked else "false")
        look.empty_box(self.grid)
        for n in range(self.grid.rowCount()):
            self.grid.setRowStretch(n, 0)
        self.tiles = []
        for n, tile in enumerate(tiles):
            button = TileButton(tile)
            button.clicked.connect(lambda t=tile: self._press(t))
            self.grid.addWidget(button, n // ACROSS, n % ACROSS)
            self.tiles.append(button)
        if not tiles:
            none = QLabel(tt("Nothing Found"))
            none.setObjectName("rowWords")
            self.grid.addWidget(none, 0, 0, 1, ACROSS)
        self.grid.setRowStretch(max(1, (len(tiles) + ACROSS - 1) // ACROSS), 1)
        self.scroller.verticalScrollBar().setValue(0)

    def _press(self, tile: Tile) -> None:
        if tile.why:
            if tile.go is not None:
                self.reject()
                tile.go()
            return
        self.picked = copy.deepcopy(tile.row)
        self.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.search.hasFocus():
            if self.search.text().strip() and self.tiles:
                self._press(self.tiles[0].tile)
            return
        super().keyPressEvent(event)


def line(up: bool = False) -> QFrame:
    """A hairline."""
    rule = QFrame()
    rule.setObjectName("sproutLine")
    if up:
        rule.setFixedWidth(1)
    else:
        rule.setFixedHeight(1)
    return rule


def scroll_area(fill: str = "transparent") -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setStyleSheet(f"QScrollArea {{ background: {fill}; border: none; }}" + theme.SCROLL_BARS)
    scroll.viewport().setObjectName("sproutClear")  # (a sheet of its own would reach everything inside it)
    return scroll


def _ask(picker: Picker) -> dict[str, Any] | None:
    from sprigcast.app.modal import modal

    got = picker.picked if modal(picker) else None
    picker.deleteLater()
    return got


def pick_when(ctx, parent: QWidget) -> dict[str, Any] | None:
    return _ask(Picker("When", when_tiles(ctx), parent))


def pick_step(ctx, parent: QWidget, inside: tuple[str, ...] = ()) -> dict[str, Any] | None:
    return _ask(Picker("Add Step", step_tiles(ctx, inside), parent))


def pop_under(menu, anchor: QPushButton) -> None:
    menu.exec(anchor.mapToGlobal(QPoint(0, anchor.height() + 4)))
    menu.deleteLater()
