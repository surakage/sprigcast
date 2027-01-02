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
BARE_W = 40  # (Petal sound-final) a plain number: "-60.0" at 12 px bold with a little room


def bare_style(muted: bool = False) -> str:
    """A plain number that only looks like a box while pointed at or typed in (Slimmest faders, Rows cells)."""
    ink = theme.MUTED if muted else theme.TEXT_BRIGHT
    return (f"QDoubleSpinBox {{ background: transparent; border: 1px solid transparent; border-radius: 6px;"
            f" padding: 0px 1px; color: {ink}; font-size: 12px; font-weight: 700; }}"
            f"QDoubleSpinBox:hover {{ border: 1px solid {theme.FIELD_EDGE}; }}"
            f"QDoubleSpinBox:focus {{ background: {theme.FIELD}; border: 1px solid {theme.ACCENT}; }}"
            "QDoubleSpinBox::up-button, QDoubleSpinBox::down-button { subcontrol-origin: margin; width: 0px;"
            " height: 0px; border: none; }")


def _fits(box, small: bool) -> int:
    """(Dew, overnight 01-02: "-10.(" in the Sound card on Windows) as wide as "-60.0" in the box's own bold font, and
    never under the usual width: the fixed widths were measured in another font."""
    from PySide6.QtGui import QFont, QFontMetrics

    font = QFont(box.font())
    font.setPixelSize(11 if small else 12)
    font.setBold(True)
    need = QFontMetrics(font).horizontalAdvance("-60.0") + (2 * 2 + 2 + 6)  # padding, edge, the cursor's room
    return max(SMALL_W if small else BOX_W, need)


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
        self.bare = False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(GAP)
        self.box = _Box()
        self.box.setRange(LOW, HIGH)
        self.box.setDecimals(1)
        self.box.setSingleStep(0.5)
        self.box.setKeyboardTracking(False)  # the level changes once, when typed in, not at each key
        self.box.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.box.setStyleSheet(style(False, small))
        self.box.ensurePolished()
        self.box.setFixedWidth(_fits(self.box, small))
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
            if not self.bare:
                self.box.setFixedWidth(SMALL_W if on else BOX_W)
            self.restyle()

    def set_bare(self, on: bool) -> None:
        """(Petal sound-final, user 12-26) a plain number with no box and no "dB" beside it (its tooltip and
        accessible name say dB); a box again while pointed at or typed in."""
        if on != self.bare:
            self.bare = on
            self.unit.setVisible(not on)
            self.box.setFixedWidth(BARE_W if on else SMALL_W if self.small else BOX_W)
            self.box.setToolTip(tr("Volume in dB: type a level, then press Enter") if on
                                else tr("Type a level in dB, then press Enter"))
            if on:
                self.layout().setContentsMargins(0, 0, 0, 0)
            self.restyle()

    def set_centred(self, on: bool) -> None:
        """(user 12-25 "the inside is offset") an upright fader's box on the strip's middle line, its "dB" hanging
        at its right: the same room left empty on its left, so the box, not box and unit, is centred."""
        room = (self.unit.sizeHint().width() + GAP) if on and not self.bare else 0
        self.layout().setContentsMargins(room, 0, 0, 0)

    def set_muted(self, on: bool) -> None:
        if on != self.muted:
            self.muted = on
            self.box.setStyleSheet(bare_style(on) if self.bare else style(on, self.small))

    def restyle(self) -> None:
        """After a theme change."""
        self.box.setStyleSheet(bare_style(self.muted) if self.bare else style(self.muted, self.small))
        self.unit.setStyleSheet(f"color: {theme.LABEL}; background: transparent; font-weight: 600;"
                                f" font-size: {11 if self.small else 12}px;")

    def _typed(self, db: float) -> None:
        self.valueChanged.emit(round(db, 1))
