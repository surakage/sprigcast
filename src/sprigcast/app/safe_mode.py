"""Safe mode: one start with plugins and web panels off, after SprigCast didn't close properly. The engine is
the usual one (user 2026-12-30: one engine for everything), and starts again by itself if it stops.

A plugin or web panel that crashes SprigCast while it starts would otherwise do it again on every start.
After an unexpected close the next start asks first (not when it starts minimized with Windows). Starting
with ``--safe-mode`` does it without asking. Nothing is changed or removed: blooms keep their plugin
sprigs, which simply stay empty until the next normal start.
"""

from __future__ import annotations

import logging
from sprigcast.core.lang import tr

ARG = "--safe-mode"

log = logging.getLogger(__name__)
_on = False
_unattended = False  # the question after a crash went unanswered: nobody's at the PC (see unattended)


def on() -> bool:
    return _on


def unattended() -> bool:
    """This start went ahead on its own: the safe mode question counted down with no answer. Whatever else would
    wait for someone (the crash card) shouldn't sit over the window of a PC nobody is at (2026-11-20)."""
    return _unattended


def choose(argv: list[str], crashed, minimized: bool, ask) -> bool:
    """Whether this start is in safe mode: asked for on the command line, or picked after a crash."""
    global _on
    if ARG in argv:
        _on = True
    elif crashed is not None and not minimized:
        _on = bool(ask())
    else:
        _on = False
    if _on:
        log.warning("safe mode: plugins and web panels are off for this start")
    return _on


AUTO_START_S = 8  # the question starts normally on its own after this long, unless touched (15 s made a start
# after a crash take 16.6 s, with 17 Control API requests waiting behind it, PC 2026-11-27)


def _ring(on: bool):
    """A radio's ring (filled when picked), drawn: the flat rows' own pick mark."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

    from sprigcast.app import theme

    pixmap = QPixmap(40, 40)
    pixmap.setDevicePixelRatio(2.0)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(theme.TEXT_BRIGHT if on else theme.FIELD_EDGE), 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(1.5, 1.5, 17, 17))
    if on:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.TEXT_BRIGHT))
        p.drawEllipse(QRectF(5.5, 5.5, 9, 9))
    p.end()
    return pixmap


def _choice(name: str, words: str, tile: tuple[str, str]):
    """(0.8 flat, Petal set 7) one way to start: a flat row with its ring, tile, name and what it does; the picked
    row is raised. Returns (the row, the label at its right). Rows pick like radios (row.checked, row.picked)."""
    from PySide6.QtCore import QSize, Qt, Signal
    from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

    from sprigcast.app import icons, theme

    class Row(QFrame):
        picked = Signal()

        def __init__(self):
            super().__init__()
            self.checked = False

        def set_checked(self, on: bool) -> None:
            self.checked = on
            self.setProperty("on", "true" if on else "false")
            self.style().unpolish(self)
            self.style().polish(self)
            ring.setPixmap(_ring(on))

        def mousePressEvent(self, event) -> None:  # noqa: N802
            if event.button() == Qt.MouseButton.LeftButton:
                self.picked.emit()
            super().mousePressEvent(event)

        def keyPressEvent(self, event) -> None:  # noqa: N802
            if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.picked.emit()
                return
            super().keyPressEvent(event)

    row = Row()
    row.setObjectName("startRow")
    row.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    row.setCursor(Qt.CursorShape.PointingHandCursor)
    row.setAccessibleName(name)
    row.setStyleSheet(f"#startRow {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}"
                      f" #startRow:hover {{ background: {theme.PANE_TITLE}; }}"
                      f" #startRow[on=\"true\"] {{ background: {theme.RAISED}; }}")
    line = QHBoxLayout(row)
    line.setContentsMargins(20, 11, 20, 11)
    line.setSpacing(12)
    ring = QLabel()
    ring.setFixedSize(20, 20)
    line.addWidget(ring)
    mark = QLabel()
    mark.setPixmap(icons.tile_icon(*tile, 30).pixmap(QSize(30, 30)))
    mark.setFixedSize(30, 30)
    line.addWidget(mark)
    text = QVBoxLayout()
    text.setSpacing(1)
    for said, style in ((name, f"color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800;"),
                        (words, f"color: {theme.LABEL}; font-size: 13px; font-weight: 600;")):
        label = QLabel(said)
        label.setWordWrap(True)
        label.setStyleSheet(style + " background: transparent;")
        text.addWidget(label)
    line.addLayout(text, 1)
    right = QLabel()
    right.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
    line.addWidget(right)
    row.set_checked(False)
    return row, right


def ask(seconds: int | None = None) -> bool:
    """The question after an unexpected close. True: safe mode.

    Nobody there to answer (a crash while away, a PC that restarted) left SprigCast down: after the 12:05 crash
    on 2026-11-20 it sat unanswered for 30 minutes. So it starts normally on its own after AUTO_START_S, counting
    down where it can be seen. Any click or key on it stops the count; then it waits for an answer."""
    from PySide6.QtCore import QEvent, QObject, QTimer
    from PySide6.QtWidgets import QApplication, QLabel

    from sprigcast.app import theme
    from sprigcast.app.card import CardDialog

    left = [AUTO_START_S if seconds is None else seconds]
    # (0.8 flat, Petal set 7) the head bar, a sentence, two flat rows to pick from (Start Normally counts down at
    # its right), the foot bar with Start
    box = CardDialog(tr("SprigCast didn't close properly"), None, width=540)
    box.setProperty("safeMode", True)
    box.flat_shell(("info", "amber"))
    box.body.setContentsMargins(0, 0, 0, 0)
    box.body.setSpacing(0)
    words = QLabel(tr("Something stopped it last time. You can start like normal, or start in Safe Mode to find "
                      "out what's wrong."))
    words.setWordWrap(True)
    words.setContentsMargins(20, 12, 20, 12)
    words.setStyleSheet(f"color: {theme.TEXT}; font-size: 14px; background: transparent; border: none;"
                        f" border-bottom: 1px solid {theme.PANE_LINE};")
    box.body.addWidget(words)
    normal, count = _choice(tr("Start Normally"), tr("Everything on, just like last time."), ("play", "green"))
    safe, _right = _choice(tr("Safe Mode"), tr("Plugins and web panels off for this one start. Nothing is "
                                               "removed."), ("shield", "teal"))
    for row in (normal, safe):
        row.picked.connect(lambda r=row: (normal.set_checked(r is normal), safe.set_checked(r is safe)))
        box.body.addWidget(row)
    normal.set_checked(True)
    start = box.add_buttons(tr("Start"), cancel=None)
    box.foot_edge(20)
    timer = QTimer(box)
    timer.setInterval(1000)
    outcome = ["answered"]

    def show_count() -> None:
        count.setText(tr("Starts in {value} s", value=left[0]))

    def tick() -> None:
        left[0] -= 1
        if left[0] > 0:
            show_count()
            return
        timer.stop()
        outcome[0] = "no answer"
        normal.set_checked(True)
        safe.set_checked(False)
        box.accept()

    class Touch(QObject):
        """Any click or key on the card: the count stops and it waits for an answer."""

        def eventFilter(self, watched, event):  # noqa: N802
            if timer.isActive() and event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress) \
                    and isinstance(watched, QObject) and _inside(watched, box):
                timer.stop()
                outcome[0] = "answered after stopping the count"
                count.setText(tr("Waiting for Your Choice"))
            return False

    touch = Touch(box)
    app = QApplication.instance()
    show_count()
    timer.timeout.connect(tick)
    timer.start()
    app.installEventFilter(touch)
    start.setFocus()
    from sprigcast.app.logbook import crash_notes_paused

    try:
        with crash_notes_paused():  # COM's own handled 0x8001010d notes while it waits (see there)
            box.exec()
    finally:
        app.removeEventFilter(touch)
        timer.stop()
    chosen = safe.checked
    global _unattended
    _unattended = outcome[0] == "no answer"
    log.info("safe mode question: %s, %s", outcome[0], "safe mode" if chosen else "starting normally")
    box.deleteLater()
    return chosen


def _inside(widget, box) -> bool:
    while widget is not None:
        if widget is box:
            return True
        widget = widget.parent() if hasattr(widget, "parent") else None
    return False
