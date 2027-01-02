"""Help → Keyboard shortcuts: every key in a V1 card pop-up, grouped, each key drawn as a small keycap.

It was one tall table in a message box, at its own big size and taller than a 1080p screen (Dew's V1 check,
2026-12-03). Now it's a card pop-up (card.CardDialog) that scrolls when the screen is short.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QWidget

from sprigcast.app import pop_look, theme
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr

KEYCAP = (f"color: {theme.TEXT_BRIGHT}; background: {theme.RAISED}; border: 1px solid {theme.BUTTON_EDGE};"
          f" border-bottom-width: 2px; border-radius: 7px; padding: 2px 8px; font-size: {pop_look.NOTE_PX}px;"
          " font-weight: 800;")
# Where the fixed keys belong; anything else comes from a menu
GROUPS = (
    ("Moving around", ("Live", "Build", "Search", "Settings")),
    ("Canvas", ("Zoom the canvas", "Pan the canvas", "Fit the canvas", "Crop",
                "Free shape (or keep it, if Keep Its Shape is off)")),
    ("Sprigs", ("Copy sprigs", "Paste sprigs", "Duplicate sprigs", "Paste as separate sprigs",
                "Copy a sprig's filters", "Paste filters onto a sprig")),
)


def grouped(lines: list[tuple[str, str]]) -> list[tuple[str, list[tuple[str, str]]]]:
    """(section title, its (keys, what) lines), menus first, empty sections left out."""
    placed = {what: title for title, whats in GROUPS for what in whats}
    out: dict[str, list[tuple[str, str]]] = {"Menus": []}
    for title, _whats in GROUPS:
        out[title] = []
    for keys, what in lines:
        out[placed.get(what, "Menus")].append((keys, what))
    return [(title, rows) for title, rows in out.items() if rows]


# (Maple, Mac build 21) a Mac's keys by their own marks: Qt's Ctrl is Command there, Alt is Option, Meta is Control
MAC_KEYS = {"Ctrl": "⌘", "Alt": "⌥", "Shift": "⇧", "Meta": "⌃", "Cmd": "⌘", "Option": "⌥", "wheel": "scroll"}
MAC_MARKS = "⌃⌥⇧⌘"


def on_mac() -> bool:
    import sys

    return sys.platform == "darwin"


def mac_bits(bits: list[str]) -> list[str]:
    """The same keys as a Mac shows them: ⌘ for Ctrl, ⌥ for Alt, and a menu's "⇧⌘V" one cap per key."""
    out: list[str] = []
    for bit in bits:
        while len(bit) > 1 and bit[0] in MAC_MARKS:  # Qt's native text runs the marks together: ⇧⌘V
            out.append(bit[0])
            bit = bit[1:]
        out.append(MAC_KEYS.get(bit, bit))
    return out


def _keys(keys: str) -> QWidget:
    """Each key in its own cap: Ctrl+Shift+D as three, "Space + drag" as a cap and the words after it."""
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(4)
    for alt, part in enumerate(keys.split(", ")):
        if alt:
            row.addWidget(pop_look.text("or", pop_look.NOTE, wrap=False))
        bits = [b.strip() for b in (part.split(" + ") if " + " in part else part.split("+"))]
        if part.endswith("+"):  # "Ctrl++"
            bits = [*part[:-2].split("+"), "+"]
        if on_mac():
            bits = mac_bits(bits)
        for i, bit in enumerate(b for b in bits if b):
            if i:
                row.addWidget(pop_look.text("+", pop_look.NOTE, wrap=False))
            is_key = len(bit) == 1 or bit[0].isupper() or bit[0] in MAC_MARKS  # Ctrl, Shift, F5, ",": a cap; "drag a side": words
            label = QLabel(tr(bit))
            label.setStyleSheet(KEYCAP if is_key else pop_look.NOTE)
            row.addWidget(label)
    row.addStretch(1)
    return holder


class ShortcutsWindow(CardDialog):
    def __init__(self, lines: list[tuple[str, str]], parent: QWidget | None = None):
        super().__init__("Keyboard shortcuts", parent, width=600)
        # (0.8 flat) head bar, a tinted bar per group, Done in the foot: a window, so Done only and no ×
        self.flat_shell(("keyboard", "slate"))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        caps = []
        for title, rows in grouped(lines):
            box = self.flat_section(title, 8, (24, 12, 20, 14))
            grid = QGridLayout()
            grid.setHorizontalSpacing(16)
            grid.setVerticalSpacing(8)
            grid.setColumnStretch(1, 1)
            for n, (keys, what) in enumerate(rows):
                cap = _keys(keys)
                caps.append(cap)
                grid.addWidget(cap, n, 0, Qt.AlignmentFlag.AlignVCenter)
                grid.addWidget(pop_look.text(what.rstrip("…").rstrip("."), pop_look.NAME), n, 1,
                               Qt.AlignmentFlag.AlignVCenter)
            box.addLayout(grid)
        widest = max((cap.sizeHint().width() for cap in caps), default=0)
        for cap in caps:  # one key column down every section, so the names line up
            cap.setMinimumWidth(widest)
        self.done_button = self.add_buttons("Done", None, close=True)

    def showEvent(self, event) -> None:  # noqa: N802
        """(Dew, overnight 01-02: it opened against the top of the screen, over the top bar) the whole list made it as
        tall as the screen: it takes at most most of it and sits in the middle, its list scrolling."""
        super().showEvent(event)
        from sprigcast.app.card import screen_room

        room = screen_room(self)
        if room is None or room.isEmpty():
            return
        tall = min(self.height(), int(room.height() * 0.84))
        if tall < self.height():
            self.setMinimumHeight(min(self.minimumHeight(), tall))
            self.resize(self.width(), tall)
        self.move(room.left() + (room.width() - self.width()) // 2, room.top() + (room.height() - self.height()) // 2)

