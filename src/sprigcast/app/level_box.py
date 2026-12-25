"""A sound's level as a small number box with "dB" outside it (0.8 flat, Petal pc-08: "level box with dB outside"),
the same look as the Sound window's All Sounds page, for Build's rows and faders and Live's Sound rows.

    [ -3.0 ] dB

Type a level and press Enter (or leave the box): any tenth of a dB from -60 to +12. The wheel only turns it while it
has the keyboard, so scrolling a list of sounds never changes one by accident. While the sound is muted the number
stays (so you see what it comes back at), drawn faint.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QLabel, QSizePolicy, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr

LOW, HIGH = -60.0, 12.0
BOX_W = 62  # "-60.0" in bold with the field's room (audio_page.DB_BOX_W), every row the same
SMALL_W = 54  # an upright fader's box: the strip is 116 wide
GAP = 4  # between the box and its unit


def style(muted: bool = False, small: bool = False) -> str:
    """Built when used: the theme's colours change on Apply."""
    ink = theme.MUTED if muted else theme.TEXT_BRIGHT
    return (f"QDoubleSpinBox {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE}; border-radius: 8px;"
            f" padding: {1 if small else 2}px 2px; color: {ink}; font-size: {11 if small else 12}px; font-weight: 700; }}"
            f"QDoubleSpinBox:hover, QDoubleSpinBox:focus {{ border: 1px solid {theme.ACCENT}; }}"
            # No arrows: NoButtons shrinks the number to 1 px wide with the app's style sheet (see audio_page)
            "QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { subcontrol-origin: margin; width: 0px;"
            " height: 0px; border: none; }")


class _Box(QDoubleSpinBox):
    def wheelEvent(self, event) -> None:  # noqa: N802
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()  # the list under it scrolls instead


class LevelBox(QWidget):
    """valueChanged(dB) when a level is typed (Enter or leaving the box), never while showing one."""

    valueChanged = Signal(float)  # noqa: N815 (as a spin box's)

    def __init__(self, db: float = 0.0, small: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.small = small
        self.muted = False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GAP)
        self.box = _Box()
        self.box.setRange(LOW, HIGH)
        self.box.setDecimals(1)
        self.box.setSingleStep(0.5)
        self.box.setKeyboardTracking(False)  # the level changes once, when typed in, not at each key
        self.box.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.box.setFixedWidth(SMALL_W if small else BOX_W)
        self.box.setProperty("snug", True)  # (fit_texts leaves its width alone)
        self.box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.box.setAccessibleName(tr("Volume in dB"))
        self.box.setToolTip(tr("Type a level in dB, then press Enter"))
        self.box.setStyleSheet(style(False, small))
        self.unit = QLabel(tr("dB"))
        self.unit.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-weight: 600;"
                                f" font-size: {11 if small else 12}px;")
        self.unit.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(self.box, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.unit, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.set_db(db)
        self.box.valueChanged.connect(self._typed)

    def value(self) -> float:
        return round(self.box.value(), 1)

    def set_db(self, db: float) -> None:
        """Show a level (from a drag or the garden) without sending it back."""
        db = round(min(HIGH, max(LOW, float(db))), 1)
        if self.box.value() != db:
            self.box.blockSignals(True)
            self.box.setValue(db)
            self.box.blockSignals(False)

    def set_small(self, on: bool) -> None:
        """An upright fader's narrower box, or a row's."""
        if on != self.small:
            self.small = on
            self.box.setFixedWidth(SMALL_W if on else BOX_W)
            self.restyle()

    def set_centred(self, on: bool) -> None:
        """(user 12-25 "the inside is offset") an upright fader's box on the strip's middle line, its "dB" hanging
        at its right: the same room left empty on its left, so the box, not box and unit, is centred."""
        room = (self.unit.sizeHint().width() + GAP) if on else 0
        self.layout().setContentsMargins(room, 0, 0, 0)

    def set_muted(self, on: bool) -> None:
        if on != self.muted:
            self.muted = on
            self.box.setStyleSheet(style(on, self.small))

    def restyle(self) -> None:
        """After a theme change."""
        self.box.setStyleSheet(style(self.muted, self.small))
        self.unit.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-weight: 600;"
                                f" font-size: {11 if self.small else 12}px;")

    def _typed(self, db: float) -> None:
        self.valueChanged.emit(round(db, 1))
