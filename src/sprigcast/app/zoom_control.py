"""Build's zoom, in the top bar: − 100% + Fit and a lock. The % opens the scaling menu (Fit, lock, real size...).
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
    """The zoom strip: the sunken strip of Live | Build with pearl buttons in it."""
    pill = theme.pearl_fill(theme.PEARL, depth=2.2)
    return (
        f"#zoomControl {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 19px; }}"
        + theme.pearl_mute_disc(28, "#zoomControl QPushButton#zoomDisc")
        + f"#zoomControl QPushButton#zoomDisc:disabled {{ background: {theme.pearl_fill('#dcdad2', depth=2.2)}; }}"
        f"#zoomControl QPushButton#zoomFit {{ background: {pill}; border: 1px solid #6f6c63; border-radius: 14px;"
        f" padding: 0 12px; min-height: 26px; max-height: 26px; color: {theme.PEARL_INK}; font-weight: 800; }}"
        f"#zoomControl QPushButton#zoomFit:hover {{ background: {theme.pearl_fill('#fbfaf6', depth=2.2)}; }}"
        f"#zoomControl QPushButton#zoomFit:pressed {{ background: {theme.pearl_fill('#dedcd3', depth=2.2)}; }}"
        f"#zoomControl QPushButton#zoomFit:disabled {{ background: {theme.pearl_fill('#dcdad2', depth=2.2)};"
        f" color: {theme.mix(theme.PEARL_INK, theme.PEARL, 0.6)}; }}"
        "#zoomControl QPushButton#zoomWords { background: transparent; border: 1px solid transparent;"
        f" border-radius: 14px; padding: 0 6px; min-height: 26px; color: {theme.TEXT_BRIGHT}; font-weight: 800; }}"
        f"#zoomControl QPushButton#zoomWords:hover {{ background: {theme.RAISED}; }}"
    )


class ZoomControl(QFrame):
    def __init__(self, preview: Callable[[], object], previews: Callable[[], list] | None = None):
        super().__init__()
        self.preview = preview
        self.previews = previews or (lambda: [p for p in [preview()] if p is not None])  # all of Build's canvases
        self.setObjectName("zoomControl")
        self.setStyleSheet(zoom_style())
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(5)
        # (user 2026-12-04 "these need some love") − + and the lock are the off-white pearl discs of the Sound
        # mutes, dark icons; Fit a pearl pill; the % plain words in the strip (it opens the scaling menu)
        self.out = QPushButton()
        self.out.setObjectName("zoomDisc")
        self.out.setIconSize(QSize(14, 14))
        self.label = QPushButton("100%")
        self.label.setObjectName("zoomWords")
        self.label.setMinimumWidth(56)
        self.inn = QPushButton()
        self.inn.setObjectName("zoomDisc")
        self.inn.setIconSize(QSize(14, 14))
        self.fit = QPushButton(tt("Fit"))
        self.fit.setObjectName("zoomFit")
        self.lock = QPushButton()
        self.lock.setObjectName("zoomDisc")
        self.lock.setCheckable(True)
        self.lock.setIconSize(QSize(15, 15))
        # (user 2026-12-16, faster setup) Thirds Grid: lines a third of the way in while a leaf is picked, and
        # leaves snap to them; the same switch as Snapping > To thirds in the canvas's right-click menu
        self.thirds = QPushButton()
        self.thirds.setObjectName("zoomDisc")
        self.thirds.setCheckable(True)
        self.thirds.setIconSize(QSize(15, 15))
        self.thirds.toggled.connect(self._thirds)
        self.out.setToolTip(tr("Zoom out (Ctrl+-)"))
        self.inn.setToolTip(tr("Zoom in (Ctrl+=)"))
        self.label.setToolTip(tr("Scaling: fit, lock, real size"))
        self.fit.setToolTip(tr("Fit the canvas (Ctrl+0)"))
        for button, name in ((self.out, "Zoom out"), (self.label, "Scaling"), (self.inn, "Zoom in"),
                             (self.fit, "Fit"), (self.lock, "Lock zoom"), (self.thirds, "Thirds grid")):
            button.setAccessibleName(name)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(button)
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
        self.label.setText(tr("{value}%", value=format(preview.pixel_scale() * 100, '.0f')))
        self.label.setAccessibleName(tr("Scaling {value}", value=self.label.text()))  # screen readers hear the value too
        for button in (self.out, self.inn, self.fit):
            button.setEnabled(not locked)
        shade = theme.mix(theme.PEARL_INK, theme.PEARL, 0.6) if locked else theme.PEARL_INK  # icons don't dim
        self.out.setIcon(icons.icon("minus", shade, 14))
        self.inn.setIcon(icons.icon("plus", shade, 14))
        if self.lock.isChecked() != locked:
            blocked = self.lock.blockSignals(True)
            self.lock.setChecked(locked)
            self.lock.blockSignals(blocked)
        from PySide6.QtCore import QSettings

        thirds = QSettings().value("editing/snap_thirds", False, type=bool)  # (the right-click menu sets it too)
        if self.thirds.isChecked() != thirds:
            blocked = self.thirds.blockSignals(True)
            self.thirds.setChecked(thirds)
            self.thirds.blockSignals(blocked)
        for each in self.previews():
            each.thirds_shown = thirds
        self.thirds.setIcon(icons.icon("thirds", theme.ACCENT if thirds else theme.PEARL_INK, 15))
        self.thirds.setToolTip(tr("Thirds grid on: leaves snap to lines a third of the way in. Click to turn it off.")
                               if thirds else tr("Thirds grid: lines a third of the way in, good spots for faces and text"))
        # locked: an amber lock (held, as Pause's amber bars); open: the dark open lock
        self.lock.setIcon(icons.icon("lock" if locked else "unlock", LOCKED_INK if locked else theme.PEARL_INK, 15))
        self.lock.setToolTip((tr("Zoom locked: click to zoom and move the canvas again") if locked else tr("Lock the zoom: the canvas fits and stays put")))

