"""One look for the Tools and Help windows (Stream doctor, Hotkeys, Plugin store, Seeds, Keyboard shortcuts,
Report a problem, About, Support): the same title, text sizes, cards and buttons as the Version 1 pop-ups.

The user found them all different on the PC (2026-12-03): some text 9-10 px and grey, some huge, headings in
sentence case and a tick box where the app uses switches. Every one of them takes its pieces from here.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt

TITLE_PX = 22  # (V1 mockup .ttl, as card.CardDialog's heading)
BODY_PX = 14  # ordinary words
NOTE_PX = 13  # a line under a name, help text: never smaller, never the pale grey
NAME_PX = 14  # the name of a thing in a row, bold

BODY = f"color: {theme.TEXT_BRIGHT}; font-size: {BODY_PX}px; font-weight: 600; background: transparent;"
NOTE = f"color: {theme.LABEL}; font-size: {NOTE_PX}px; font-weight: 600; background: transparent;"
NAME = f"color: {theme.TEXT_BRIGHT}; font-size: {NAME_PX}px; font-weight: 700; background: transparent;"
# A small kind tag beside a name (Source, Effect): its own lit chip, words bold and bright
TAG = (f"color: {theme.SELECT_TEXT}; background: {theme.SELECT_BG}; border: 1px solid {theme.SELECT_EDGE};"
       " border-radius: 9px; padding: 1px 9px; font-size: 12px; font-weight: 800;")

from sprigcast.app.card import PILL_SHAPE  # noqa: E402 (the one pop-up button shape)

_PILL = theme.button_style(20, "9px 30px") + PILL_SHAPE
PLAIN_PILL = _PILL  # an ordinary button (Check again, See what's sent)
CLOSE_PILL = theme.button_style(20, "9px 30px") + theme.CANCEL_COLORS + PILL_SHAPE  # Close and Cancel: slate (user 2026-12-03)
GO_PILL = theme.button_style(20, "9px 30px") + theme.SAVE_COLORS + PILL_SHAPE  # Done, Save, Add, Send: green
REMOVE_PILL = _PILL + theme.REMOVE_PILL.replace("border-radius: 15px; padding: 5px 16px;", "") \
    .replace("min-height: 20px;", "") + PILL_SHAPE  # red, as every Remove


def title(text: str) -> QLabel:
    """A window's own heading: Title Case, 22 px, the heaviest weight."""
    label = QLabel(tt(text))
    font = label.font()
    font.setPixelSize(TITLE_PX)
    font.setWeight(font.Weight.Black)
    label.setFont(font)
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
    label.setMinimumWidth(label.sizeHint().width())  # never cut, whatever the language
    return label


def text(words: str, style: str = BODY, wrap: bool = True, centre: bool = False) -> QLabel:
    label = QLabel(tr(words))
    label.setWordWrap(wrap)
    label.setStyleSheet(style)
    if centre:
        label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    return label


def button(words: str, style: str = PLAIN_PILL) -> QPushButton:
    pressed = QPushButton(tt(words))
    pressed.setStyleSheet(style)
    pressed.setCursor(Qt.CursorShape.PointingHandCursor)
    pressed.setAutoDefault(False)
    return pressed


def switch_row(words: str, on: bool, tip: str = "", wrap: bool = False):
    """A name and its on/off switch (the app's switches, never a tick box: user 2026-12-03).
    Returns (the row's layout, the switch)."""
    from PySide6.QtWidgets import QHBoxLayout

    from sprigcast.app.live_stage import Switch

    row = QHBoxLayout()
    row.setSpacing(12)
    name = QLabel(tt(words))
    name.setWordWrap(wrap)
    name.setStyleSheet(NAME)
    switch = Switch()
    switch.setChecked(bool(on))
    switch.setCursor(Qt.CursorShape.PointingHandCursor)
    switch.setAccessibleName(tt(words))
    if tip:
        name.setToolTip(tr(tip))
        switch.setToolTip(tr(tip))
    row.addWidget(name, 1 if wrap else 0)
    row.addWidget(switch)
    if not wrap:
        row.addStretch(1)  # the switch right after its words; anything added later sits at the far end
    return row, switch
