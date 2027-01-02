"""(user 2027-01-01) SprigCast's taskbar icon has a red dot while it is live or recording: the Windows taskbar, the Mac
Dock and the Linux docks that show a window's own icon. The dot is drawn on the app icon itself (one
QApplication.setWindowIcon), so it needs nothing of each system's own; the tray icon has its own words."""
from __future__ import annotations

import logging

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

log = logging.getLogger(__name__)

RED = "#ef3340"  # a plain red: it's the dot people know from a recording light, at 16 px too
RING = "#ffffff"  # a thin light ring keeps it apart from the S and a dark taskbar
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)  # each drawn whole: Windows picks one, a scaled-down dot goes muddy
def dot_share(side: int) -> float:
    """(Petal) of the icon's side: 44% where it must be that big to be seen (16, 24 px); smaller above, so the S
    keeps reading as SprigCast."""
    return 0.44 if side <= 24 else 0.38 if side <= 32 else 0.34


def dotted(base: QIcon) -> QIcon:
    """The icon with the red dot in its lower right corner, at each size."""
    icon = QIcon()
    for side in SIZES:
        picture = base.pixmap(side, side)
        if picture.isNull():
            continue
        picture = picture.copy()  # (a pixmap from an icon can be shared)
        side = picture.width()  # (an icon made from a small picture gives it at its own size)
        painter = QPainter(picture)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = side * dot_share(side)
        ring = max(1.0, side / 20)
        spot = QRectF(side - size - ring / 2, side - size - ring / 2, size, size)
        painter.setPen(QPen(QColor(RING), ring))
        painter.setBrush(QColor(RED))
        painter.drawEllipse(spot)
        painter.end()
        icon.addPixmap(picture)
    return icon


class TaskDot:
    """show(live, recording), asked often by the window: the icon changes only when the dot comes or goes."""

    def __init__(self, app, base: QIcon):
        self.app = app
        self.base = base
        self._dotted: QIcon | None = None  # made the first time it's needed
        self.on = False

    def show(self, live: bool, recording: bool) -> None:
        on = bool(live or recording)
        if on == self.on:
            return
        self.on = on
        if on and self._dotted is None:
            self._dotted = dotted(self.base)
        self.app.setWindowIcon(self._dotted if on else self.base)
        doing = " and ".join(what for what, yes in (("live", live), ("recording", recording)) if yes)
        log.info("taskbar: the red dot %s", f"is on ({doing})" if on else "is off")


_DOT: list[TaskDot] = []


def task_dot() -> TaskDot | None:
    """The app's one TaskDot, made from the icon main.py gave the app; None before that."""
    if not _DOT:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None or app.windowIcon().isNull():
            return None
        _DOT.append(TaskDot(app, app.windowIcon()))
    return _DOT[0]
