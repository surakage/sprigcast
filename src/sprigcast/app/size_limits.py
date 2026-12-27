"""(user 2026-12-27: "when resizing pop-ups lock them so they cant shrink to a certain size or grow to a certain
size, i shrunk the plugin store and it clipped and warped") every pop-up you can drag to a new size gets a smallest
and a largest size the first time it shows.

- Smallest: the window's own LEAST (width, height) when it has one, else SHRINK of the size it opened at (each
  window opens at a size made to fit its screen), never below a floor it set itself, and never more than its
  screen's free room, so it always fits a small or scaled screen.
- Largest: its own MOST when it has one, else GROW of the size it opened at, and never past its screen's free room.

Each resizable window calls on_show from its showEvent (no filter on the whole app: that would see every event of
every widget). A pop-up with a fixed size (CardDialog's SetFixedSize) is left alone."""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication, QWidget

SHRINK = 0.8  # the smallest a window goes, as a share of the size it opened at
GROW = 1.35  # the largest, as a share of the size it opened at (a wide screen still gets room, not a sea)
EDGE = (40, 60)  # what the room keeps clear round a window (as RailWindow._size_to_screen)
OPENED = 1 << 20  # a LEAST side that stays at the size the window opened at (its pages already set that width)
DONE = "sizeLimits"  # the property marking a window already given its limits


def _room(window: QWidget) -> QSize | None:
    screen = window.screen() or QApplication.primaryScreen()
    if screen is None:
        return None
    free = screen.availableGeometry()
    return QSize(max(1, free.width() - EDGE[0]), max(1, free.height() - EDGE[1]))


def fixed(window: QWidget) -> bool:
    """Its size can't be dragged (a fixed-size pop-up, or one that sets its own fixed size)."""
    layout = window.layout()
    if layout is not None and layout.sizeConstraint() == layout.SizeConstraint.SetFixedSize:
        return True
    return window.minimumSize() == window.maximumSize()


def limit(window: QWidget) -> None:
    """Give `window` its smallest and largest sizes from the size it has now (call once it's sized to open). LEAST
    and MOST are read off its class: Settings makes its pages when asked for a name it doesn't have."""
    if fixed(window):
        return
    room = _room(window)
    opened = window.size()
    least = getattr(type(window), "LEAST", None) or (round(opened.width() * SHRINK), round(opened.height() * SHRINK))
    most = getattr(type(window), "MOST", None) or (round(opened.width() * GROW), round(opened.height() * GROW))
    need = window.minimumSize()  # (its own floor, if it set one: asking the layout would make lazy pages early)
    width, height = max(least[0], need.width()), max(least[1], need.height())
    most_w, most_h = max(most[0], width), max(most[1], height)
    if room is not None:
        width, height = min(width, room.width()), min(height, room.height())
        most_w, most_h = min(most_w, room.width()), min(most_h, room.height())
    # (never smaller than it opened when the screen gives it no more room: the opened size already fits)
    width, height = min(width, opened.width()), min(height, opened.height())
    most_w, most_h = max(most_w, opened.width()), max(most_h, opened.height())
    window.setMinimumSize(width, height)
    window.setMaximumSize(most_w, most_h)
    window.setProperty(DONE, True)


def on_show(window: QWidget) -> None:
    """From a window's showEvent: its limits, the first time it shows."""
    if not window.property(DONE):
        limit(window)
