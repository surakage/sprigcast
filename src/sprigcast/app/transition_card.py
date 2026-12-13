"""Show and Hide on a plugin's Settings tab, and in a leaf's right-click menu (user 2026-12-09: "will the option to
pick transition be in its settings page?"). Root's leaf transitions (PR 1542, core/scene.LeafTransition): how the
leaf shows and hides, played when its eye, a hotkey or a sprig's state changes it, and when a plugin's alert starts
and ends.

    ┌ Show and Hide ─────────────────────────────────────────┐
    │ Show   [ None | Fade | Slide | Swipe ]  [From Left ▾]  [0.3] s │
    │ Hide   [ None | Fade | Slide | Swipe ]  [To Right ▾]   [0.3] s │
    └─────────────────────────────────────────────────────────┘

The keys live on each placement of the leaf (SceneItem.show_transition / hide_transition), not on the plugin's
settings: the card reads the first placement and writes every one.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDoubleSpinBox, QGridLayout, QLabel, QWidget

from sprigcast.app import theme
from sprigcast.app.card import combo
from sprigcast.app.card import section as card_section
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import LEAF_DIRECTIONS, LEAF_TRANSITIONS, LeafTransition

KIND_NAMES = {"none": "None", "fade": "Fade", "slide": "Slide", "swipe": "Swipe"}
FROM = {"left": "From Left", "right": "From Right", "up": "From Top", "down": "From Bottom"}
TO = {"left": "To Left", "right": "To Right", "up": "To Top", "down": "To Bottom"}
MOST_S = 5.0
DEFAULT_MS = 300


def placements(collection, source_id: str) -> list:
    """Every placement of the leaf (SceneItem whose source is it), in every bloom and sprig."""
    if collection is None or not source_id:
        return []
    return [item for scene in collection.scenes for item in scene.items if item.source == source_id]


class _Row:
    """One line: the kind as a pill, a side for Slide and Swipe, the time in seconds."""

    def __init__(self, grid: QGridLayout, row: int, name: str, sides: dict[str, str], now: LeafTransition | None):
        """Two lines in the grid: the name and the kind as a full-width pill, then the side (Slide and Swipe only)
        and the time under the pill."""
        from PySide6.QtWidgets import QHBoxLayout

        from sprigcast.app.leaf_pops import NUMBER_STYLE, crisp_pill
        from sprigcast.app.media_dialog import Choice

        now = now or LeafTransition()
        label = QLabel(tt(name))
        label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 15px; background: transparent;")
        grid.addWidget(label, row, 0, Qt.AlignmentFlag.AlignVCenter)
        self.kind = crisp_pill(Choice([(k, KIND_NAMES[k]) for k in LEAF_TRANSITIONS], now.kind, pill=True))
        self.kind.setMinimumWidth(360)
        grid.addWidget(self.kind, row, 1)
        line = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        self.side = combo(10)
        self.side.setFixedWidth(180)
        for direction in LEAF_DIRECTIONS:
            self.side.addItem(tt(sides[direction]), direction)
        self.side.setCurrentIndex(max(0, list(LEAF_DIRECTIONS).index(now.direction)))
        line.addWidget(self.side)
        time_label = QLabel(tt("Time"))
        time_label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        line.addWidget(time_label)
        self.time = QDoubleSpinBox()
        self.time.setRange(0.0, MOST_S)
        self.time.setSingleStep(0.1)
        self.time.setDecimals(1)
        self.time.setValue(now.duration_ms / 1000)
        # Its own number style, for decimals too (NUMBER_STYLE names QSpinBox only): the arrows hidden by the style,
        # never NoButtons, which with the app's style sheet left a 1 px text field on Windows: an empty box nobody
        # could type in (user, build 9, 2026-12-10).
        self.time.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # (Dew, build 10) with None picked it looked ready to type in but took nothing: grayed then
        self.time.setStyleSheet(NUMBER_STYLE.replace("QSpinBox", "QAbstractSpinBox")
                                + f"QAbstractSpinBox:disabled {{ background: transparent; color: {theme.MUTED}; }}")
        self.time.setFixedSize(64, 36)
        self.time.setAccessibleName(tt(f"{name} Time"))
        line.addWidget(self.time)
        unit = QLabel("s")  # (units outside the boxes, as on every V1 form)
        unit.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        line.addWidget(unit)
        line.addStretch(1)
        grid.addLayout(line, row + 1, 1)
        self.kind.group.idClicked.connect(lambda _i: self._follow())
        self._follow()

    def _follow(self) -> None:
        kind = self.kind.value()
        self.side.setVisible(kind in ("slide", "swipe"))
        self.time.setEnabled(kind != "none")

    def value(self) -> LeafTransition | None:
        kind = self.kind.value()
        if kind == "none":
            return None  # a plain pop, as before
        return LeafTransition(kind=kind, direction=self.side.currentData() or "left",
                              duration_ms=round(self.time.value() * 1000))  # (new model: its clamp runs)


class TransitionCard:
    """The titled card; frame is the widget to place, values() what to write."""

    def __init__(self, items: list):
        self.items = list(items)
        first = self.items[0] if self.items else None
        self.frame, box = card_section(tt("Show and Hide"), 10)
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self.show = _Row(grid, 0, "Show", FROM, getattr(first, "show_transition", None))
        grid.setRowMinimumHeight(2, 8)
        self.hide = _Row(grid, 3, "Hide", TO, getattr(first, "hide_transition", None))
        grid.setColumnStretch(1, 1)
        box.addWidget(holder)
        note = QLabel(tr("Plays when it shows or hides: its eye, a hotkey, a sprig's state, or an alert starting "
                         "and ending."))
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        box.addWidget(note)
        if len(self.items) > 1:
            many = QLabel(tr("Used in {count} places: each one changes.", count=len(self.items)))
            many.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
            box.addWidget(many)

    def values(self) -> tuple[LeafTransition | None, LeafTransition | None]:
        return self.show.value(), self.hide.value()

    def apply(self) -> bool:
        """Write to every placement. True when anything changed."""
        show, hide = self.values()
        changed = False
        for item in self.items:
            if _same(item.show_transition, show) and _same(item.hide_transition, hide):
                continue
            item.show_transition = show
            item.hide_transition = hide
            changed = True
        return changed


def _same(a: LeafTransition | None, b: LeafTransition | None) -> bool:
    plain = lambda t: None if t is None or t.kind == "none" else t.model_dump()  # noqa: E731
    return plain(a) == plain(b)


def menu(parent_menu, items: list, changed) -> None:
    """Show Transition and Hide Transition submenus in a leaf's right-click menu: None, Fade, Slide, Swipe (Slide
    and Swipe pick a side), each keeping the time already set. changed() runs after a pick."""
    if not items:
        return
    first = items[0]
    for name, attr, sides in (("Show Transition", "show_transition", FROM), ("Hide Transition", "hide_transition", TO)):
        now = getattr(first, attr, None) or LeafTransition()
        sub = parent_menu.addMenu(tt(name))
        for kind in LEAF_TRANSITIONS:
            if kind in ("slide", "swipe"):
                inner = sub.addMenu(tt(KIND_NAMES[kind]))
                for direction in LEAF_DIRECTIONS:
                    act = inner.addAction(tt(sides[direction]))
                    act.setCheckable(True)
                    act.setChecked(now.kind == kind and now.direction == direction)
                    act.triggered.connect(lambda _c=False, a=attr, k=kind, d=direction: _pick(items, a, k, d, changed))
            else:
                act = sub.addAction(tt(KIND_NAMES[kind]))
                act.setCheckable(True)
                act.setChecked(now.kind == kind)
                act.triggered.connect(lambda _c=False, a=attr, k=kind: _pick(items, a, k, "left", changed))


def _pick(items: list, attr: str, kind: str, direction: str, changed) -> None:
    for item in items:
        old = getattr(item, attr, None)
        ms = old.duration_ms if old is not None and old.duration_ms > 0 else DEFAULT_MS
        setattr(item, attr, None if kind == "none" else LeafTransition(kind=kind, direction=direction, duration_ms=ms))
    changed()


__all__ = ["TransitionCard", "menu", "placements"]
