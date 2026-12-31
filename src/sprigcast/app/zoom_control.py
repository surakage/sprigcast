"""Build's zoom, in the top bar: [− 100% +] Fit [lock grid]. The % opens the scaling menu (Fit, lock, real size...).
Locked (user, 2026-11-20), the canvas fits and stays put: the wheel, these buttons and dragging leave it alone.

It drives whichever canvas Build is showing (the shape's, or an open sprig's).
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton

from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt


LOCKED_INK = "#d98a00"  # amber on the pearl: the zoom is held


def zoom_style() -> str:
    """(Petal's lighter canvas toolbar, user 12-25 "looks better") the zoom as one flat stepper (− % +, split by
    hairlines), Fit the one raised word button, Lock and Grid flat picks in one strip."""
    edge, well = theme.PANE_LINE, theme.FIELD
    flat = (f"background: transparent; border: none; border-radius: 0px; padding: 0px; min-height: 30px;"
            f" max-height: 30px; color: {theme.TEXT_BRIGHT}; font-weight: 800;")
    return (
        "#zoomControl { background: transparent; border: none; }"
        f"#zoomStep, #zoomPicks {{ background: {well}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 10px; }}"
        f"#zoomStep QPushButton, #zoomPicks QPushButton {{ {flat} min-width: 30px; max-width: 30px; }}"
        # (Dew, build 5 log) max-width 16777215 plus the 6 px padding each side passed Qt's limit at every start
        f"#zoomStep QPushButton#zoomWords {{ min-width: 58px; max-width: 4000px; padding: 0 6px; }}"
        f"#zoomStep QPushButton#zoomOut {{ border-right: 1px solid {edge}; }}"  # (a small window hides − and +:
        f"#zoomStep QPushButton#zoomIn {{ border-left: 1px solid {edge}; }}"  # their lines go with them)
        f"#zoomPicks QPushButton#zoomGrid {{ border-left: 1px solid {edge}; }}"
        f"#zoomStep QPushButton:hover, #zoomPicks QPushButton:hover {{ background: {theme.RAISED}; }}"
        f"#zoomPicks QPushButton:checked {{ background: {theme.pick_fill()}; }}"
        "#zoomStep QPushButton:disabled { background: transparent; }"
    )


def fit_style() -> str:
    """Fit's own style, on the button itself: a raised button is known by it (app/lift.py)."""
    return theme.button_style(16, "0px 16px", "QPushButton#zoomFit",
                              "font-size: 13px; font-weight: 800; min-height: 30px; max-height: 30px;")


class ZoomControl(QFrame):
    def __init__(self, preview: Callable[[], object], previews: Callable[[], list] | None = None):
        super().__init__()
        self.preview = preview
        self.previews = previews or (lambda: [p for p in [preview()] if p is not None])  # all of Build's canvases
        self.setObjectName("zoomControl")
        self.setStyleSheet(zoom_style())
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)  # (Fit, lower than the strips, keeps its shadow's room under it)
        row.setSpacing(8)
        # (user 2026-12-04 "these need some love") − + and the lock are the off-white pearl discs of the Sound
        # mutes, dark icons; Fit a pearl pill; the % plain words in the strip (it opens the scaling menu)
        self.out = QPushButton()
        self.out.setObjectName("zoomOut")
        self.out.setIconSize(QSize(14, 14))
        self.label = QPushButton("100%")
        self.label.setObjectName("zoomWords")
        self.label.setMinimumWidth(56)
        self.inn = QPushButton()
        self.inn.setObjectName("zoomIn")
        self.inn.setIconSize(QSize(14, 14))
        self.fit = QPushButton(tt("Fit"))
        self.fit.setObjectName("zoomFit")
        self.fit.setStyleSheet(fit_style())
        self.lock = QPushButton()
        self.lock.setObjectName("zoomLock")
        self.lock.setCheckable(True)
        self.lock.setIconSize(QSize(15, 15))
        # (user 2026-12-16, faster setup) Thirds Grid: lines a third of the way in while a leaf is picked, and
        # leaves snap to them; the same switch as Snapping > To thirds in the canvas's right-click menu
        self.thirds = QPushButton()
        self.thirds.setObjectName("zoomGrid")
        self.thirds.setCheckable(True)
        self.thirds.setIconSize(QSize(15, 15))
        self.thirds.toggled.connect(self._thirds)
        self.out.setToolTip(tr("Zoom out (Ctrl+-)"))
        self.inn.setToolTip(tr("Zoom in (Ctrl+=)"))
        self.label.setToolTip(tr("Scaling: fit, lock, real size"))
        self.fit.setToolTip(tr("Fit the canvas (Ctrl+0)"))
        step, picks = QFrame(), QFrame()
        step.setObjectName("zoomStep")
        picks.setObjectName("zoomPicks")
        for strip, buttons in ((step, (self.out, self.label, self.inn)), (picks, (self.lock, self.thirds))):
            line = QHBoxLayout(strip)
            line.setContentsMargins(1, 1, 1, 1)
            line.setSpacing(0)
            for button in buttons:
                line.addWidget(button)
        for button, name in ((self.out, "Zoom out"), (self.label, "Scaling"), (self.inn, "Zoom in"),
                             (self.fit, "Fit"), (self.lock, "Lock zoom"), (self.thirds, "Thirds grid")):
            button.setAccessibleName(name)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(step, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.fit, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(picks, 0, Qt.AlignmentFlag.AlignVCenter)
        self.out.clicked.connect(lambda: self._zoom(0.8))
        self.inn.clicked.connect(lambda: self._zoom(1.25))
        self.fit.clicked.connect(self._fit)
        self.label.clicked.connect(self._menu)
        self.lock.toggled.connect(self._lock)
        self.refresh()

    def _zoom(self, factor: float) -> None:
        preview = self.preview()
        if preview is None:
            return
        if preview.zoom_locked:
            return
        preview.zoom_at(factor)
        self.refresh()

    def _fit(self) -> None:
        preview = self.preview()
        if preview is not None and not preview.zoom_locked:
            preview.fit_view()
        self.refresh()

    def _lock(self, on: bool) -> None:
        """Every canvas in Build locks or unlocks together, so switching shape or opening a sprig keeps it."""
        for preview in self.previews():
            if preview.zoom_locked != on:
                preview.set_zoom_locked(on, remember=False)
        from PySide6.QtCore import QSettings

        QSettings().setValue("build/zoom_locked", bool(on))  # remembered for next time
        self.refresh()

    def _thirds(self, on: bool) -> None:
        from PySide6.QtCore import QSettings

        QSettings().setValue("editing/snap_thirds", bool(on))
        for preview in self.previews():
            preview.thirds_shown = bool(on)
            preview.update()
        self.refresh()

    def _menu(self) -> None:
        preview = self.preview()
        if preview is not None:
            preview._scaling_menu(self.label.mapToGlobal(QPoint(0, self.label.height() + 6)), above=False)
        self.refresh()

    def refresh(self) -> None:
        preview = self.preview()
        if preview is None:
            return
        locked = bool(preview.zoom_locked)
        from PySide6.QtCore import QSettings

        thirds = QSettings().value("editing/snap_thirds", False, type=bool)  # (the right-click menu sets it too)
        value = format(preview.pixel_scale() * 100, '.0f')
        # (Dew, build 17 trial: a switch to Live held 303 ms in here, from each canvas's resize) nothing redrawn when
        # nothing changed: new icons on its five buttons laid the row out again on every resize
        key = (id(preview), value, locked, thirds, theme.TEXT_BRIGHT)
        if key == getattr(self, "_shown_key", None):
            return
        self._shown_key = key
        self.label.setText(tr("{value}%", value=value))
        self.label.setAccessibleName(tr("Scaling {value}", value=self.label.text()))  # screen readers hear the value too
        for button in (self.out, self.inn, self.fit):
            button.setEnabled(not locked)
        shade = theme.MUTED if locked else theme.TEXT_BRIGHT  # held: the steps' icons fade
        self.out.setIcon(icons.icon("minus", shade, 14))
        self.inn.setIcon(icons.icon("plus", shade, 14))
        if self.lock.isChecked() != locked:
            blocked = self.lock.blockSignals(True)
            self.lock.setChecked(locked)
            self.lock.blockSignals(blocked)
        if self.thirds.isChecked() != thirds:
            blocked = self.thirds.blockSignals(True)
            self.thirds.setChecked(thirds)
            self.thirds.blockSignals(blocked)
        for each in self.previews():
            each.thirds_shown = thirds
        self.thirds.setIcon(icons.icon("thirds", theme.PICK_TEXT if thirds else theme.TEXT_BRIGHT, 15))
        self.thirds.setToolTip(tr("Thirds grid on: sprigs snap to lines a third of the way in. Click to turn it off.")
                               if thirds else tr("Thirds grid: lines a third of the way in, good spots for faces and text"))
        # locked: an amber lock (held, as Pause's amber bars); open: the dark open lock
        self.lock.setIcon(icons.icon("lock" if locked else "unlock", LOCKED_INK if locked else theme.TEXT_BRIGHT, 15))
        self.lock.setToolTip((tr("Zoom locked: click to zoom and move the canvas again") if locked else tr("Lock the zoom: the canvas fits and stays put")))

