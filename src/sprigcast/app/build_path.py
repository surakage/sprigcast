"""Build's path bar (Petal's 0.7 mockup, user OK 2026-12-22): Bloom › Sprig › Leaf over the canvas, so you always see
the level you're on and what's next. The level you're on is silver, the ones above it are a click away, and the next
one is faded. It takes the place of the Back beside the shape tabs."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics, QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt

HIGH, SHORT_HIGH = 34, 28
LEAST = 58  # a crumb never narrower than this: its tile and the start of its name


@dataclass(frozen=True)
class Crumb:
    kind: str  # "bloom", "sprig", "leaf", "back" (the bloom to go back to, which doesn't show this sprig), "next"
    name: str
    id: str = ""
    tile: tuple[str, str] | None = None
    on: bool = False
    tip: str = ""


def way_to(collection, bloom, part) -> list | None:
    """The sprigs from `bloom` down to the sprig `part`, itself last (the shortest way when it's placed twice), or
    None when that bloom doesn't show it."""
    part = collection.main_part(part)
    seen, line = set(), deque([(bloom, [])])
    sources = {s.id: s for s in collection.sources}
    while line:
        scene, way = line.popleft()
        for item in scene.items:
            source = sources.get(item.source)
            inner = collection.part_of(source) if source is not None else None
            if inner is None or inner.id in seen:
                continue
            seen.add(inner.id)
            if inner.id == part.id:
                return [*way, inner]
            line.append((collection.shape_for(inner, scene.canvas), [*way, inner]))
    return None


def _style(on: bool, following: bool, side: int) -> str:
    """(Petal's lighter canvas toolbar, user 12-25 "this area feel cluttered") a level is plain words with its tile, no
    box: the one you're on bold and bright, the ones above a click away, what's next quiet."""
    ink = theme.TEXT_BRIGHT if on else theme.MUTED if following else theme.TEXT
    return (f"QPushButton {{ background: transparent; color: {ink}; border: 1px solid transparent; border-radius: 8px;"
            f" padding: 0px {side}px; font-size: {14 if on else 13}px; font-weight: {800 if on else 600};"
            " text-align: left; min-width: 0px; }"
            + ("" if on else f"QPushButton:hover {{ background: {theme.RAISED}; color: {theme.TEXT_BRIGHT}; }}")
            + f"QPushButton:focus {{ border-color: {theme.ACCENT}; }}")


class PathBar(QWidget):
    went = Signal(str, str)  # a level clicked: its kind and id

    def __init__(self, parent=None):
        super().__init__(parent)
        self.crumbs: tuple[Crumb, ...] = ()
        self.buttons: list[QPushButton] = []
        self.short = False
        # never makes the window wider: it asks for every name, and gives way down to tiles (_fit)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)
        self.setFixedHeight(HIGH)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(8)

    def set_short(self, short: bool) -> None:
        if short != self.short:
            self.short = short
            self.setFixedHeight(SHORT_HIGH if short else HIGH)
            self._make()

    def show_path(self, crumbs: list[Crumb]) -> None:
        """Draw this path; nothing to do while it's the one shown."""
        if tuple(crumbs) != self.crumbs:
            self.crumbs = tuple(crumbs)
            self._make()

    def _make(self) -> None:
        had_focus = next((i for i, b in enumerate(self.buttons) if b.hasFocus()), None)
        while self.row.count():
            widget = self.row.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.buttons = []
        size = 18 if self.short else 22
        for i, crumb in enumerate(self.crumbs):
            if i and self.crumbs[i - 1].kind != "back":
                arrow = QLabel("›")
                arrow.setStyleSheet(f"color: {theme.MUTED}; font-size: 15px; font-weight: 900;")
                self.row.addWidget(arrow)
            button = QPushButton()
            button.setFixedHeight(self.height())
            button.setStyleSheet(_style(crumb.on, crumb.kind == "next", 8 if self.short else 10))
            if crumb.kind == "back":
                button.setIcon(icons.icon("chevron-left", theme.TEXT_BRIGHT))
            elif crumb.tile is not None and crumb.kind != "next":  # ("next" is words until there's no room for them)
                button.setIcon(icons.tile_icon(crumb.tile[0], crumb.tile[1], size))  # a label tile: words, not a button
            elif crumb.kind == "next":  # quiet words with a down arrow at their end: it opens a pick
                button.setIcon(icons.icon("chevron-down", theme.MUTED, 12))
                button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            button.setIconSize(QSize(size, size))
            button.setAccessibleName(crumb.name)
            tip = crumb.tip if crumb.name in crumb.tip or not crumb.tip else f"{crumb.name}: {crumb.tip}"
            button.setToolTip(tip or crumb.name)  # the whole name, whatever shows
            if crumb.on:
                button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # you're here: nowhere to go
            else:
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(lambda _=False, c=crumb: self.went.emit(c.kind, c.id))
            self.row.addWidget(button)
            self.buttons.append(button)
        self.row.addStretch(1)
        self.updateGeometry()
        self._fit()
        if had_focus is not None and self.buttons:
            self.buttons[min(had_focus, len(self.buttons) - 1)].setFocus()

    def sizeHint(self) -> QSize:  # noqa: N802
        """Every level with its name: what it asks for beside the tools on the row over the picture (0.8)."""
        side = 2 * (8 if self.short else 10) + 4
        need = 0
        for button, crumb in zip(self.buttons, self.crumbs):
            icon = button.iconSize().width()
            need += QFontMetrics(button.font()).horizontalAdvance(crumb.name) + side
            need += icon + 6 if crumb.kind == "back" or (crumb.tile is not None and crumb.kind != "next") else \
                18 if crumb.kind == "next" else 0
        arrows = sum(w.sizeHint().width() for w in self.findChildren(QLabel) if not w.isHidden())
        need += arrows + self.row.spacing() * max(0, self.row.count() - 1)
        return QSize(need, self.height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """Every name in full while there's room. When there isn't (user 2026-12-22 "utilize icons or something so it
        adjusts to smaller screens"), a level is just its tile, its name in the tooltip: what's next first, then the
        levels above from the outermost in, so where you are keeps its name the longest."""
        if not self.buttons or self.width() <= 0:
            return
        side = 2 * (8 if self.short else 10) + 4
        wide, small = [], []
        for button, crumb in zip(self.buttons, self.crumbs):
            button.ensurePolished()
            icon = button.iconSize().width()
            words = QFontMetrics(button.font()).horizontalAdvance(crumb.name) + side
            wide.append(words + (icon + 6 if crumb.kind == "back" or (crumb.tile is not None and crumb.kind != "next")
                                 else 18 if crumb.kind == "next" else 0))
            small.append(icon + side)
        arrows = sum(w.sizeHint().width() for w in self.findChildren(QLabel) if not w.isHidden())
        room = self.width() - arrows - self.row.spacing() * (self.row.count() - 1)
        here = next((i for i, crumb in enumerate(self.crumbs) if crumb.on), len(wide) - 1)
        given = list(wide)
        for i in [i for i in range(len(wide) - 1, here, -1)] + list(range(here)):
            if sum(given) <= room:
                break
            given[i] = small[i]
        if sum(given) > room:  # only where you are is left with words: they end in "…"
            given[here] = max(LEAST, given[here] - (sum(given) - room))
        for button, crumb, need, width in zip(self.buttons, self.crumbs, wide, given):
            words = crumb.name if width >= need else "" if not crumb.on else QFontMetrics(button.font()).elidedText(
                crumb.name, Qt.TextElideMode.ElideRight, width - (need - QFontMetrics(button.font()).horizontalAdvance(crumb.name)) + 2)
            if crumb.kind == "next":
                size = button.iconSize().width()
                button.setIcon(icons.icon("chevron-down", theme.MUTED, 12) if words else
                               icons.tile_icon(*crumb.tile, size) if crumb.tile is not None else QIcon())
            button.setText(words.replace("&", "&&"))
            button.setFixedWidth(width)


def crumbs_for(collection, scene, item, bloom, look=lambda source: source.kind) -> list[Crumb]:
    """The path to what's open in Build: `scene` (a bloom or a sprig) and its picked leaf `item`; `bloom`: the one an
    open sprig goes back to; `look`: the kind a leaf's tile shows, as in Leaves (a capture card isn't a camera)."""
    from sprigcast.app.build_stage import KIND_TILES, PLUGIN_TILE, kind_tile

    if scene is None:
        return []
    layers = KIND_TILES["nested"]
    out: list[Crumb] = []
    if scene.kind == "part":
        way = way_to(collection, bloom, scene) if bloom is not None else None
        back = tr("Back to {name} (Esc)", name=bloom.name) if bloom is not None else ""
        if bloom is not None:
            out.append(Crumb("bloom" if way else "back", bloom.name, bloom.id, ("bloom", "green"), tip=back))
        out += [Crumb("sprig", part.name, part.id, layers) for part in way or [collection.main_part(scene)]]
    else:
        out.append(Crumb("bloom", scene.name, scene.id, ("bloom", "green")))
    source = next((s for s in collection.sources if s.id == item.source), None) if item is not None else None
    part = collection.part_of(source) if source is not None else None
    opens = ""
    if part is not None:  # a sprig picked in the list: its leaves are the next level
        out.append(Crumb("sprig", source.name, part.id, layers))
        opens = part.id
    elif source is not None:
        out.append(Crumb("leaf", source.name, source.id, kind_tile(look(source)) or PLUGIN_TILE))
    last = out[-1]
    out[-1] = Crumb(last.kind, last.name, last.id, last.tile, True)
    if last.kind != "leaf":
        if scene.kind == "show" and part is None:  # a bloom holds sprigs (user 2026-12-22); leaves go in those
            out.append(Crumb("next", tt("Pick a Sprig"), "", layers, tip=tr("Pick one in Sprigs or on the canvas")))
        else:
            out.append(Crumb("next", tt("Pick a Leaf"), opens, PLUGIN_TILE, tip=tr("Open {name}", name=last.name) if opens
                             else tr("Pick one in Leaves or on the canvas")))
    return out
