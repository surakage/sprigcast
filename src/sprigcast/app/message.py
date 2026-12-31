"""Messages and yes/no questions as rounded cards, in place of Windows' square message boxes.

    ╭──────────────────────────────╮        ╭──────────────────────────────╮
    │ Select a scene first.        │        │ ● Couldn't go live           │
    │                       [ OK ] │        │ The key was refused.         │
    ╰──────────────────────────────╯        │                       [ OK ] │
                                            ╰──────────────────────────────╯

information(), warning(), critical() and question() take what QMessageBox's do and answer the same way (question
gives back a QMessageBox.StandardButton), so a caller only swaps the name. MessageCard is for anything with its
own buttons: add_button() returns the button, clicked is the one pressed (None for Esc).
"""

from __future__ import annotations

import re

import logging
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CANCEL_PILL, PILL_SHAPE, PRIMARY_PILL, CardDialog
from sprigcast.core.lang import tr, tt

Button = QMessageBox.StandardButton
# The buttons that leave things as they were wear Cancel's slate (user 2026-12-03, "update cancel across the app")
STEP_BACK = ("Cancel", "No", "Not now")
NAMES = {Button.Ok: "OK", Button.Yes: "Yes", Button.No: "No", Button.Cancel: "Cancel", Button.Close: "Close"}
ORDER = (Button.Cancel, Button.No, Button.Close, Button.Ok, Button.Yes)  # the way out on the left, the go on the right
GO = (Button.Yes, Button.Ok)
DOT = {"warn": theme.WARN, "bad": theme.BAD}
# A card's buttons take no press for this long after it shows. It can pop up while you're typing or clicking
# elsewhere (Record pressed from an app or UI Automation: PC test 2026-11-20, a recording stopped with no
# "Stop recording?" seen), and a stray Enter, Space or click mustn't answer it unread.
ARM_S = 0.5
log = logging.getLogger(__name__)
PLAIN_PILL = theme.button_style(20, "9px 30px") + PILL_SHAPE  # every pop-up's one button shape (card.PILL_SHAPE)
DANGER_PILL = PLAIN_PILL + theme.REMOVE_PILL.replace("border-radius: 15px; padding: 5px 16px;", "") \
    .replace("min-height: 20px;", "") + PILL_SHAPE  # red, as Remove


class MessageCard(CardDialog):
    """kind: "info", "ask", "warn" or "bad" (the last two get a yellow or red dot beside the title)."""

    def __init__(self, title: str, text: str, parent: QWidget | None = None, kind: str = "info", width: int = 440,
                 rich: bool = False):
        plain_title = not title or title == "SprigCast"  # the app's name says nothing: the message is the card
        if plain_title and _as_title(text):  # "Go live now?": the question is the card's title, nothing under it
            title, text = text, ""
            plain_title = False
        if width == 440 and not rich:  # a short message gets a small card (user 2026-12-03: "way too big")
            width = snug_width(title, text)
        # (Petal set 15) a quoted name stays whole: it may move to the next line, never split inside
        title = re.sub(r'"[^"]+"', lambda m: m.group(0).replace(" ", "\u00a0"), title or "")
        super().__init__(title, parent, width)
        self.clicked: QPushButton | None = None
        self._buttons: list[QPushButton] = []
        self._shown_at: float | None = None
        # (user 2026-12-09 "all warnings and popups... look similar") the kind's disc beside the title, as on every
        # note (app/notice.py): ! amber for a heads-up, × red for a problem, ? for a question, i for the rest
        from sprigcast.app import notice

        self.mark = notice.disc({"ask": "ask", "warn": "warn", "bad": "bad"}.get(kind, "info"), 28)
        # (0.8 flat, Petal set 15 "a yes or no pop-up") the disc and title in the head bar over a hairline, the
        # words on the pop-up, the buttons in the foot bar over another; no drawn shadow
        self.flat_shell(None)
        self.heading.setWordWrap(True)
        self._head.layout().insertWidget(0, self.mark, 0, Qt.AlignmentFlag.AlignVCenter)
        self._head.setVisible(not plain_title)
        self.heading.setVisible(not plain_title)
        self.mark.setVisible(not plain_title)
        self.label = QLabel(tr(text))
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.RichText if rich else Qt.TextFormat.PlainText)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; font-size: 15px;"
                                 " font-weight: 600;")  # (V1) never faded, the pop-ups' body size
        self.body.addWidget(self.label)
        self.label.setVisible(bool(text))  # (Dew, build 16) once placed: before, it flashed as its own window
        self._row = QHBoxLayout()
        self._row.setSpacing(8)
        self._row.addStretch(1)
        bar = QWidget()
        bar.setObjectName("popCardButtons")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setStyleSheet(f"#popCardButtons {{ background: transparent; border: none;"
                          f" border-top: 1px solid {theme.PANE_LINE}; }}")
        self._row.setContentsMargins(24, 12, 20, 14)
        bar.setLayout(self._row)
        self._card.layout().addWidget(bar)
        self._scroll.below.append((bar, 0))
        self.button_row = self._row

    def add_widget(self, widget: QWidget) -> None:
        """Something between the message and the buttons, such as a tick box."""
        self.body.insertWidget(self.body.indexOf(self.label) + 1, widget)

    def add_button(self, text: str, primary: bool = False, danger: bool = False, default: bool = False) -> QPushButton:
        """Buttons sit left to right in the order added. primary is the green one (and Enter's, unless another
        is default); danger is outlined red and never Enter's."""
        button = QPushButton(tt(text))
        back = text in STEP_BACK or text in [tr(b) for b in STEP_BACK] or text.startswith(("Keep ", "Stay "))
        button.setStyleSheet(PRIMARY_PILL if primary else DANGER_PILL if danger
                             else CANCEL_PILL if back else PLAIN_PILL)  # (user 2026-12-03) slate for the way back
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: self._press(button))
        self._row.addWidget(button)
        self._buttons.append(button)
        # a snug card still holds every button whole ("End Stream" was cut at the card's right edge)
        button.ensurePolished()
        need = sum(b.sizeHint().width() for b in self._buttons) + self._row.spacing() * (len(self._buttons) - 1)
        need += 24 + 20 + 4 + 4  # the body's sides and the scroll bar's room
        if need > self._card.width():
            self._card.setFixedWidth(need)
        if default or (primary and not any(b.isDefault() for b in self._buttons)):
            self.set_default(button)
        return button

    def set_default(self, button: QPushButton) -> None:
        for other in self._buttons:
            other.setDefault(other is button)
            other.setProperty("enterPresses", other is button)  # (card.EnterRule: Enter presses it)
        button.setFocus()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._shown_at is None:
            self._shown_at = time.monotonic()

    def armed(self) -> bool:
        return self._shown_at is None or time.monotonic() - self._shown_at >= ARM_S

    def _press(self, button: QPushButton) -> None:
        if not self.armed():
            log.info("ignored a press on %r: the card had only just shown", button.text())
            return
        self.clicked = button
        self.accept()


def _as_title(text: str) -> bool:
    """A short one-line question ("Stop recording?") reads as the card's title."""
    return bool(text) and "\n" not in text and text.endswith("?") and len(text) <= 40


def snug_width(title: str, text: str) -> int:
    """A card as wide as its words want, 360 to 480 px: a two-word message no longer sat in a 440 px card."""
    from PySide6.QtGui import QFont, QFontMetrics

    font = QFont()
    font.setPixelSize(22)
    font.setWeight(QFont.Weight.Black)
    heading = QFontMetrics(font).horizontalAdvance(tt(title)) if title and title != "SprigCast" else 0
    font.setPixelSize(15)
    font.setWeight(QFont.Weight.DemiBold)
    longest = max((QFontMetrics(font).horizontalAdvance(line) for line in tr(text).splitlines()), default=0)
    want = max(heading + 80, min(longest, 420)) + 2 * 24 + 40 + 8
    # (Petal set 15) a long title (a bloom's whole name) gets a wider card before it wraps
    return max(360, min(600 if heading + 80 > 420 else 480, want))


def _two_ways(card: "MessageCard", go: str, stay: str, danger: bool) -> tuple[QPushButton, QPushButton]:
    """confirm()'s buttons: the way back always slate, as Cancel (Petal, build 16: Keep was grey-green in Dark and
    cream in Light), the step green, or red when it ends something; then the "?" is red beside it too."""
    from sprigcast.app import notice

    no = card.add_button(stay)
    no.setStyleSheet(CANCEL_PILL)
    yes = card.add_button(go, primary=not danger, danger=danger)
    if danger:
        card.mark.setStyleSheet(notice.disc_style("ask", 28).replace(notice.colour("ask"), notice.colour("bad")))
    return no, yes


def confirm(parent: QWidget | None, title: str, text: str, go: str, stay: str, danger: bool = True,
            log_as: str = "") -> bool:
    """A yes/no card with its own words on the buttons: the way back (slate) left, the step (red when it ends
    something) right. True when the step was picked. (user 2026-12-03: Stop Recording and End Stream)"""
    from sprigcast.app.modal import modal

    card = MessageCard(tr(title), tr(text), parent, "ask")
    no, yes = _two_ways(card, go, stay, danger)
    if danger:
        card.set_default(no)  # (Petal, build 16) Enter keeps: it never removes, deletes or ends anything
    log.info("asked: %s", log_as or title)
    modal(card)
    picked = card.clicked is yes
    log.info("answered: %s", go if picked else stay)
    return picked


class Prepared:
    """A card built ahead and kept, shown with ask() as often as needed: "End the stream?" is built while the
    stream starts, so asking makes no window. On a PC out of memory building it held the window 21 s while the PC
    paged (Mikedog151, SC-LYWWRD). drop() lets it go."""

    def __init__(self, card: "MessageCard", made: dict, text: str, title: str, kind: str) -> None:
        self.card, self.made, self.text, self.title, self.kind = card, made, text, title, kind

    def drop(self) -> None:
        try:
            self.card.deleteLater()
        except RuntimeError:  # already gone with its window
            pass


def prepare(parent: QWidget | None, title: str, text: str, kind: str = "ask", buttons=None,
            default=None) -> Prepared:
    buttons = (Button.Yes | Button.No) if buttons is None else buttons
    card = MessageCard(tr(title), tr(text), parent, kind)
    made = {}
    for which in ORDER:
        if buttons & which:
            made[which] = card.add_button(NAMES[which], primary=which in GO)
    if default in made:
        card.set_default(made[default])
    return Prepared(card, made, text, title, kind)


def prepare_confirm(parent: QWidget | None, title: str, text: str, go: str, stay: str, danger: bool = True,
                    log_as: str = "") -> Prepared:
    """confirm()'s card built ahead (End the Stream?, made while the stream settles): ask() it, Yes = the step."""
    card = MessageCard(tr(title), tr(text), parent, "ask")
    no, yes = _two_ways(card, go, stay, danger)
    return Prepared(card, {Button.No: no, Button.Yes: yes}, log_as or title, title, "ask")


def ask(prepared: Prepared, keep: bool = True) -> Button:
    """Show a prepared card and wait for the answer. keep: it stays built for the next time."""
    from sprigcast.app.modal import modal

    card, made, text, kind = prepared.card, prepared.made, prepared.text, prepared.kind
    card.clicked, card._shown_at = None, None
    if kind == "ask":
        log.info("asked: %s", text.splitlines()[0][:80] if text else prepared.title)
    modal(card, keep=keep)
    picked = next((which for which, button in made.items() if button is card.clicked), None)
    if picked is None:  # Esc: the way out, else the only button
        picked = next((which for which in ORDER if which in made and which not in GO), next(iter(made)))
    if kind == "ask":
        log.info("answered: %s", NAMES.get(picked, "?"))
    return picked


def _show(parent: QWidget | None, title: str, text: str, kind: str, buttons, default) -> Button:
    return ask(prepare(parent, title, text, kind, buttons, default), keep=False)


def information(parent: QWidget | None, title: str, text: str, buttons=Button.Ok, default=Button.NoButton) -> Button:
    return _show(parent, title, text, "info", buttons, default)


def warning(parent: QWidget | None, title: str, text: str, buttons=Button.Ok, default=Button.NoButton) -> Button:
    return _show(parent, title, text, "warn", buttons, default)


def critical(parent: QWidget | None, title: str, text: str, buttons=Button.Ok, default=Button.NoButton) -> Button:
    return _show(parent, title, text, "bad", buttons, default)


def question(parent: QWidget | None, title: str, text: str, buttons=Button.Yes | Button.No,
             default=Button.NoButton, go: str = "") -> Button:
    """go: the step's own word when it removes or deletes something ("Remove", "Delete", "Clear"): the card asks
    with a red go beside a slate Keep, and Enter keeps (Petal, build 16: Yes was green and Enter's, so Enter removed).
    Answers Yes when go was picked, else No."""
    if go:
        return Button.Yes if confirm(parent, title, text, go, "Keep", danger=True) else Button.No
    if _GO_WORDS.match(tr(title)) or _GO_WORDS.match(text):
        log.warning("asked %r with a green Yes: a remove or delete wants question(go=...)", title)  # a new one
    return _show(parent, title, text, "ask", buttons, default)


_GO_WORDS = re.compile(r"(?i)\s*(remove|delete|clear)\b")
