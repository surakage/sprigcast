"""A row of quick picks in one rounded box (Faster | Balanced | Sharper): one is lit, a click picks another.

Used where a short list of choices reads better laid out than hidden in a drop-down (Settings › Going Live › Destinations → Quality).
A value that none of the buttons stands for (set by hand under Fine tuning, say) lights none of them.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QPushButton, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt


def segmented_style() -> str:
    t = theme
    light = t.mode_in_use == "light"
    # Light: the words are crisp ink and a switched-off pick stays readable, never faded (user 2026-12-02)
    # Both modes: the choices pop off their field (user 2026-12-02: Dark brighter, Light darker), never faded
    words, off = (t.TEXT_BRIGHT, t.LABEL) if light else (t.TEXT_BRIGHT, t.LABEL)
    return (
        f"QFrame#segmented {{ background: {t.FIELD}; border: 1px solid {t.FIELD_EDGE}; border-radius: 12px; }}"
        f"QFrame#segmented QPushButton {{ background: transparent; color: {words}; border: none;"
        f" border-radius: 9px; padding: 5px {PAD_X}px; min-height: 18px; font-weight: 500; }}"
        f"QFrame#segmented QPushButton:hover {{ color: {t.TEXT_BRIGHT}; background: {t.RAISED}; }}"
        # the picked choice is "where you are": the silver pick, like Live | Build (colour sheet, user 2026-12-08)
        + t.pick_checked("QFrame#segmented QPushButton")
        + f"QFrame#segmented QPushButton:disabled {{ color: {off}; }}"
        + f"QFrame#segmented QPushButton:checked:disabled {{ color: {t.PICK_TEXT}; }}"
    )


LIT_WEIGHT = QFont.Weight.DemiBold  # the lit button's text (font-weight 600 above)
PAD_X = 14


def room_for_bold(button: QPushButton) -> None:
    """Wide enough for its text once lit: the lit one is bolder, and its size was worked out from the plain
    weight, so "250 ms" lost its edges when picked (user, test build 23, Tools → Sound → Let go after)."""
    font = QFont(button.font())
    # (Lichen, Ubuntu build 21: "Here on This Computer" lost its first and last letters when lit) measured at
    # full Bold, a little wider than the lit weight: where the system has no DemiBold face the bold is drawn
    # from the plain one and comes out wider than its own measure.
    font.setWeight(QFont.Weight.Bold)
    text = button.text().replace("&&", "&")
    need = QFontMetrics(font).horizontalAdvance(text) + len(text) // 4 + 2 * PAD_X + 6
    button.setMinimumWidth(need)


def same_width(buttons) -> None:
    """(user 2026-12-24 "make sure they stay flush") the sides of a pick all as wide as the widest, lit or not, so
    the picked one fills its share of the pill exactly and no side has more room at its end than another."""
    buttons = list(buttons)
    if len(buttons) < 2:
        return
    widest = max(getattr(button, "_own_least", button.minimumWidth()) for button in buttons)  # (room_for_bold's)
    for button in buttons:
        button._own_least = getattr(button, "_own_least", button.minimumWidth())
    for button in buttons:
        font = QFont(button.font())
        font.setWeight(QFont.Weight.Bold)  # the lit one's weight, so the words never outgrow it once picked
        text = button.text().replace("&&", "&")
        bold = QFontMetrics(font).horizontalAdvance(text) - button.fontMetrics().horizontalAdvance(text)
        widest = max(widest, button.sizeHint().width() + max(0, bold))
    for button in buttons:
        button.setMinimumWidth(widest)


class Segmented(QFrame):
    """Quick picks: choices is [(value, label), ...]. picked(value) when the person clicks one."""

    picked = Signal(object)

    def __init__(self, choices: list[tuple[Any, str]], value: Any = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("segmented")
        self.setStyleSheet(segmented_style())
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.group = QButtonGroup(self)
        self.buttons: dict[Any, QPushButton] = {}
        for data, label in choices:
            button = QPushButton(tt(label))
            button.setCheckable(True)
            # Told to screen readers and automation as a radio button, which is what it is: Qt calls a checkable
            # button a check box unless it's auto-exclusive, and these couldn't be switched off like one (PC
            # accessibility check, 2026-11-20). In a group the flag changes nothing else: the group decides.
            button.setAutoExclusive(True)
            button.setAutoDefault(False)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, d=data: self._clicked(d))
            room_for_bold(button)
            self.group.addButton(button)
            row.addWidget(button)
            self.buttons[data] = button
        if len(self.buttons) == 2:  # (user 2026-12-24 "make sure they stay flush") two sides, one width
            same_width(self.buttons.values())
        self.setSizePolicy(self.sizePolicy().Policy.Fixed, self.sizePolicy().Policy.Fixed)
        self.set_value(value)

    def value(self) -> Any:
        return next((d for d, b in self.buttons.items() if b.isChecked()), None)

    def set_value(self, value: Any) -> None:
        """Light the button for `value`; none for a value no button stands for. Never emits picked."""
        self.group.setExclusive(False)  # (an exclusive group can't have none lit)
        for data, button in self.buttons.items():
            button.setChecked(data == value)
        self.group.setExclusive(True)

    def _clicked(self, data: Any) -> None:
        self.set_value(data)
        self.picked.emit(data)
