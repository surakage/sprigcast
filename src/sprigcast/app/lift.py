"""Raised buttons lifted off the screen (user 2026-12-25: "i like the flat but the buttons should feel like its
elevated off the screen"; Petal's lift recipe, user "looks better").

A raised button (one whose style went through theme.raise_up) casts a hard, fading shadow under its foot: copies of
its rounded shape, each 1 px lower and fainter (Dark black 90, 66, 36, 15 %; Light warm brown 62, 40, 18, 7 %). Bar
buttons and small discs (28 px or less) take two steps (the first and third strengths) so their words keep room.
No blur and no QGraphicsEffect: the shadow is painted by the button's parent, after its own paint, in the 4 px under
the button, so no button changes size and nothing moves. Pressed, off and picked (checked) buttons cast none.

Lightweight on purpose: only buttons given a raised style sheet are watched (theme hooks setStyleSheet), and only
their parents' paint events come through here; the shapes are cached per size and corner. The same watch lays the
3D finish (app/bevel.py) over each button's own paint.
"""

from __future__ import annotations

import re

import shiboken6

from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath

MARK = "/*lift*/"  # theme.raise_up puts it in a raised style sheet
RAISED_PICK = "raisedPick"  # (Petal) Live | Build: the picked side is raised, the other is bare
_RADIUS = re.compile(r"border-radius:\s*(\d+)px")
_WATCH = {QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.EnabledChange,
          QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease}
SMALL = 28  # buttons this tall or less: two steps


def steps(mode: str, high: int) -> tuple[tuple[int, int, int, int], ...]:
    """(r, g, b, alpha) per step, nearest first."""
    if mode == "light":
        rgb, alphas = (84, 66, 30), (0.62, 0.40, 0.18, 0.07)
    else:
        rgb, alphas = (0, 0, 0), (0.90, 0.66, 0.36, 0.15)
    if high <= SMALL:
        alphas = (alphas[0], alphas[2])
    return tuple((*rgb, round(255 * a)) for a in alphas)


_PATHS: dict[tuple[int, int, float, int], tuple[QPainterPath, ...]] = {}


def _bands(w: int, h: int, radius: float, count: int) -> tuple[QPainterPath, ...]:
    """The shadow's bands under a w x h button: band i is its shape i+1 px lower, less the shape above it."""
    key = (w, h, radius, count)
    if key not in _PATHS:
        if len(_PATHS) > 400:
            _PATHS.clear()

        def shape(dy: int) -> QPainterPath:
            path = QPainterPath()
            path.addRoundedRect(QRectF(0.5, 0.5 + dy, w - 1, h - 1), radius, radius)
            return path

        bands, above = [], shape(0)
        for i in range(1, count + 1):
            this = shape(i)
            bands.append(this.subtracted(above))
            above = above.united(this)
        _PATHS[key] = tuple(bands)
    return _PATHS[key]


def _lifted(button) -> bool:
    return (button.isVisible() and button.isEnabled() and not button.isDown()
            and button.property("liftRadius") is not None
            and (button.isChecked() if button.property(RAISED_PICK) else not button.isCheckable()))  # a pick stays flat



def _own(widget, name: str):
    """What the widget itself has under this name, or None, without asking its __getattr__: a window that makes its
    parts when asked (Settings' pages, a sound window's More) made all of them at its first paint (build 15:
    Settings held 2.4 s)."""
    try:
        return object.__getattribute__(widget, name)
    except AttributeError:
        return None

class _Lifter(QObject):
    """Paints each lifted button's shadow in its host: the nearest of its parents with room under it for the shadow
    (a row of buttons is often exactly their height; the row's parent shows the shadow through it)."""

    def __init__(self):
        super().__init__()
        self.hosts: dict[int, list] = {}  # host id -> its lifted buttons
        self.host_of: dict[int, object] = {}  # button id -> its host

    def watch(self, button, sheet: str) -> None:
        if MARK not in sheet:
            if button.property("liftRadius") is not None:
                button.setProperty("liftRadius", None)
                self._redraw(button)
            return
        found = _RADIUS.findall(sheet)  # the last one wins, as in the style sheet
        button.setProperty("liftRadius", int(found[-1]) if found else 0)
        if not button.property("liftWatched"):
            button.setProperty("liftWatched", True)
            button.installEventFilter(self)
            button.destroyed.connect(lambda *_a, k=id(button): self._forget(k))
        self._place(button)

    def _forget(self, key: int) -> None:
        host = self.host_of.pop(key, None)
        if host is not None:
            kept = [b for b in self.hosts.get(id(host), []) if id(b) != key]
            self.hosts[id(host)] = kept

    def _host(self, button):
        parent, depth = button.parentWidget(), 0
        if parent is None:
            return None
        bottom = button.geometry().bottom() + 1 + 4
        while parent is not None and depth < 4:
            if bottom <= parent.height() or parent.isWindow():
                return parent
            nxt = parent.parentWidget()
            if nxt is None:
                return parent
            bottom = parent.mapTo(nxt, parent.rect().topLeft()).y() + bottom
            parent, depth = nxt, depth + 1
        return parent or button.parentWidget()

    def _place(self, button) -> None:
        host = self._host(button)
        if host is None:
            return
        old = self.host_of.get(id(button))
        if old is host:
            return
        if old is not None:
            self.hosts[id(old)] = [b for b in self.hosts.get(id(old), []) if b is not button]
            if shiboken6.isValid(old):
                old.update()
        self.host_of[id(button)] = host
        if id(host) not in self.hosts:
            self.hosts[id(host)] = []
            host.installEventFilter(self)
            host.destroyed.connect(lambda *_a, k=id(host): self.hosts.pop(k, None))
        self.hosts[id(host)].append(button)

    def _redraw(self, button) -> None:
        host = self.host_of.get(id(button))
        if host is not None and not shiboken6.isValid(host):
            self.host_of.pop(id(button), None)
            host = None
        if host is not None:
            spot = button.geometry().adjusted(-1, 0, 1, 5)
            parent = button.parentWidget()
            if parent is None or not (parent is host or host.isAncestorOf(parent)):
                self._place(button)
                return
            if parent is not host:
                spot.moveTopLeft(parent.mapTo(host, spot.topLeft()))
            host.update(spot)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        try:
            return self._filter(watched, event)
        except (RuntimeError, AttributeError, TypeError):  # a widget gone or moved mid-event: never in the way
            return False

    def _filter(self, watched, event) -> bool:
        kind = event.type()
        if kind == QEvent.Type.Paint and id(watched) in self.hosts:
            if self.hosts[id(watched)]:
                if _own(watched, "flat_title") is not None:  # a flat section's tinted bar (our True below
                    from sprigcast.app.card import paint_flat_bar  # skips the filters after this one)

                    (_own(watched, "paint_bar") or paint_flat_bar)(watched)  # (a panel card: its own)
                type(watched).paintEvent(watched, event)  # the host's own paint first, then the shadows on it
                self._paint(watched, self.hosts[id(watched)], event.rect())
                return True
            return False
        if watched.property("liftWatched"):
            if kind == QEvent.Type.Paint:
                return self._finish(watched, event)
            if kind in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.ParentChange):
                self._place(watched)
                host = self.host_of.get(id(watched))
                if host is not None:
                    host.update()  # its old place and its new one
            elif kind in _WATCH:
                self._redraw(watched)
        return False

    def _finish(self, button, event) -> bool:
        """The button's own paint, then the 3D finish on its edge."""
        from sprigcast.app import bevel

        radius = button.property("liftRadius")
        if radius is None or bevel.flat():
            return False
        if button.property(RAISED_PICK):
            if not button.isChecked():
                return False
        elif button.isCheckable() and button.isChecked() and button.width() != button.height():
            return False  # a pick stays flat
        if not button.isEnabled():
            from sprigcast.app import icons

            icons.greyed(button)  # before it paints; once per icon
        type(button).paintEvent(button, event)
        p = QPainter(button)
        bevel.paint(p, QRectF(button.rect()), float(radius), bevel.OFF if not button.isEnabled() else
                    bevel.PRESSED if button.isDown() else bevel.READY)
        p.end()
        return True

    def _paint(self, host, buttons, asked=None) -> None:
        from sprigcast.app import theme

        painter = None
        for child in buttons:
            if not _lifted(child):
                continue
            g = child.geometry()
            if g.width() < 8 or g.height() < 8:
                continue
            parent = child.parentWidget()
            if parent is None or not (parent is host or host.isAncestorOf(parent)):
                continue  # moved to another place since: its new host draws it
            if parent is not host:
                g.moveTopLeft(parent.mapTo(host, g.topLeft()))
            if asked is not None and not asked.intersects(g.adjusted(-1, 0, 1, 5)):
                continue  # only this part of the host is being drawn again
            radius = min(float(child.property("liftRadius") or 0), g.height() / 2, g.width() / 2)
            colours = steps(theme.mode_in_use, g.height())
            if painter is None:
                painter = QPainter(host)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.setPen(Qt.PenStyle.NoPen)
            painter.save()
            painter.translate(g.x(), g.y())
            for band, rgba in zip(_bands(g.width(), g.height(), radius, len(colours)), colours):
                painter.fillPath(band, QColor(*rgba))
            painter.restore()
        if painter is not None:
            painter.end()


LIFTER: _Lifter | None = None


def hook(mode: str) -> None:
    """Once: every QPushButton / QToolButton given a raised style sheet is lifted."""
    global LIFTER
    if LIFTER is not None:
        LIFTER.mode = mode
        return
    from PySide6.QtWidgets import QPushButton, QToolButton

    LIFTER = _Lifter()
    LIFTER.mode = mode
    for cls in (QPushButton, QToolButton):
        given = cls.setStyleSheet

        def set_style_sheet(self, sheet, _given=given):
            _given(self, sheet)
            try:
                LIFTER.watch(self, sheet or "")
            except (RuntimeError, AttributeError, TypeError):  # never in the way of a style
                pass
        setattr(cls, "setStyleSheet", set_style_sheet)  # (a hook on the Qt method, on purpose)
