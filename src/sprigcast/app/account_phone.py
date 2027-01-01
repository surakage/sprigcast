"""Settings > Account's phone half (Petal ACCOUNT-SPEC part 3, user OK 2027-01-01 "looks good").

- devices_card(): the Devices card. This PC first (no button), then the others newest use first, each with Sign Out
  (at once, no question); past six, the rest wait under Show All; All Devices > Sign Out All last. Its head has the
  green Sign In a Phone. Shown only once the service keeps devices (account.state()["devices"] is a list).
- PhonePopup: Sign In a Phone, 400 wide. A QR on white (both themes) and the same code in eight boxes, with the time
  it has left; Let This Phone In? (Deny is the default button); the phone is signed in; the code ran out (New Code);
  while live or recording, hidden until Show Code, since the code opens the account and the screen may be on stream.

The code and its link never go to the log: only the step, and the phone's kind.
"""

from __future__ import annotations

import datetime
import logging
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from sprigcast.app import account_link as account
from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PHONE_WIDE = 400
SHOWN_AT_ONCE = 6  # (Petal) past six devices, the rest under Show All
QR_SIDE = 200
CODE_LENGTH = 8


def device_name(kind: str) -> str:
    """The kind's own name: not Title Cased ("IPhone") and not the platform words ("Linux computer", Petal)."""
    from sprigcast.core import lang

    name = account.KINDS.get(kind, "Device")
    return name if lang.chosen() == lang.ENGLISH else tr(name)


def month_day(day) -> str:
    """(Poppy) "Dec 12", "12 dic": the order is the language's own."""
    return tt("{month} {day}||date", month=tt(day.strftime("%b")), day=day.day)


def device_icon(kind: str) -> str:
    return "monitor" if kind in ("windows", "mac", "linux") else "phone"


def used_words(last_used: float, now: float | None = None) -> str:
    """"Used Today" or "Last Used Dec 12". The service keeps only the day (its UTC start), so the day is UTC's."""
    if not last_used:
        return ""
    day = datetime.datetime.fromtimestamp(last_used, datetime.timezone.utc).date()
    today = datetime.datetime.fromtimestamp(time.time() if now is None else now, datetime.timezone.utc).date()
    if day >= today:
        return tt("Used Today")
    return tt("Last Used {date}", date=month_day(day))


def ordered(devices: list[dict]) -> list[dict]:
    """This PC first, then newest use first."""
    here = [d for d in devices if d.get("this")]
    rest = sorted((d for d in devices if not d.get("this")), key=lambda d: -float(d.get("last_used") or 0))
    return here + rest


def _icon(name: str, size: int, ink: str | None = None) -> QLabel:
    from sprigcast.app.menu_look import line_icon

    mark = QLabel()
    mark.setPixmap(line_icon(name, size, ink or theme.TEXT_BRIGHT).pixmap(size, size))
    mark.setFixedSize(size + 2, size + 2)
    mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
    mark.setStyleSheet("background: transparent;")
    return mark


def devices_card(window: QWidget, state: dict, busy: Callable[[], bool] = lambda: False):
    from sprigcast.app.account_ui import _pill, _try
    from sprigcast.app.settings_cards import CardRow, SetCard, line

    phone = _pill("Sign In a Phone", theme.SAVE_COLORS)
    phone.clicked.connect(lambda: PhonePopup.ask(window, busy()))
    card = SetCard("phone", "Devices", "", phone)
    card.sign_in_phone = phone
    rows = []
    for device in ordered(list(state.get("devices") or ())):
        kind = str(device.get("kind") or "unknown")
        if device.get("this"):
            here = QLabel(tt("This PC"))
            here.setObjectName("thisPc")
            here.setStyleSheet(f"QLabel#thisPc {{ color: {theme.ACCENT}; font-weight: 800; background: transparent; }}")
            press: QWidget = here
        else:
            press = _pill("Sign Out", theme.CANCEL_COLORS)
            press.clicked.connect(lambda _=False, i=str(device.get("id") or ""): _try(window, lambda: account.sign_out_device(i)))
        row = CardRow(device_name(kind), press, lead=_icon(device_icon(kind), 20))
        row.set_sub(used_words(float(device.get("last_used") or 0)))
        row.device_id = str(device.get("id") or "")
        rows.append(row)
        card.add(row)
    later = rows[SHOWN_AT_ONCE:]
    if later:
        for row in later:
            row.hide()
        more = _pill("Show All")
        show_all = line("Show All", more, say=tt("{n} more||devices", n=len(later)))
        show_all.label.hide()

        def reveal() -> None:
            for row in later:
                row.show()
            show_all.hide()
            if card.changed is not None:
                card.changed()

        more.clicked.connect(reveal)
        card.add(show_all)
    everywhere = _pill("Sign Out All", theme.CANCEL_COLORS)
    everywhere.clicked.connect(lambda: _try(window, account.sign_out_everywhere))
    last = line("All Devices", everywhere)
    last.set_sub(tr("This PC too"))
    card.add(last)
    card.device_rows = rows
    return card


# The pop-up -----------------------------------------------------------------------------------------------------

class _Answer(QObject):
    """Brings a worker's answer back to the window's thread."""
    came = Signal(object)


class _Pages(QWidget):
    """A stack whose height is the shown page's own (a QStackedWidget keeps the tallest page's)."""

    def __init__(self, pages: list[QWidget], parent: QWidget | None = None):
        super().__init__(parent)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.pages = pages
        for page in pages:
            box.addWidget(page)
            page.hide()
        self._at = 0
        pages[0].show()

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        if index != self._at:
            self.pages[self._at].hide()
            self._at = index
            self.pages[index].show()
            top = self.window()
            if top is not None:
                top.adjustSize()

    def currentIndex(self) -> int:  # noqa: N802
        return self._at


class _Round(QWidget):
    """The big round mark over a state's name: the phone (Let This Phone In?) or the check (signed in)."""

    def __init__(self, what: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.what = what
        self.setFixedSize(76, 76)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(1, 1, 74, 74)
        if self.what == "check":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.mix(theme.ACCENT, theme.PANEL, 0.72)))
            p.drawEllipse(box)
            pen = QPen(QColor(theme.ACCENT), 4.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPolyline([QPointF(27, 39), QPointF(34.5, 46.5), QPointF(50, 30)])
        else:
            p.setPen(QPen(QColor(theme.EDGE_STRONG), 1.2))
            p.setBrush(QColor(theme.CHROME))
            p.drawEllipse(box)
            from sprigcast.app.menu_look import line_icon

            line_icon("phone", 30, theme.TEXT_BRIGHT).paint(p, 23, 23, 30, 30)
        p.end()


class PhonePopup(CardDialog):
    """Sign In a Phone. One size for the code, Let This Phone In? and signed in (the pages share a stack); it grows
    only for longer words in other languages."""

    def __init__(self, parent: QWidget | None = None, busy: bool = False, two_step_code: str = ""):
        super().__init__(tr("Sign In a Phone"), parent, width=PHONE_WIDE)
        from sprigcast.app.account_ui import _line_head

        _line_head(self, "phone")
        self.busy, self.two_step_code = busy, two_step_code
        self.made: dict | None = None  # {"id", "code", "link", "expires_at"}: never logged
        self.kind = ""
        self.step = ""
        self._asking_state = False
        self._making = False
        self._shown_at = 0.0
        # no parent: a worker's answer can come after the pop-up is gone, and emitting on a deleted object crashes;
        # the worker's closure keeps this one alive, and its connection ends with the pop-up
        self._answer = _Answer()
        self._answer.came.connect(self._heard)
        # (Petal) each state as tall as what it holds: only the page on show is in the layout
        self.stack = _Pages([self._code_page(), self._ask_page(), self._done_page()])
        self.body.addWidget(self.stack)
        self._buttons()
        self.ticker = QTimer(self, interval=1000)
        self.ticker.timeout.connect(self._tick)
        self.poller = QTimer(self, interval=account.PHONE_POLL_MS)
        self.poller.timeout.connect(self._poll)
        if busy:
            self._show_hidden()
        else:
            QTimer.singleShot(0, self, self.new_code)

    # pages
    def _code_page(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 4, 0, 4)
        box.setSpacing(12)
        words = self._words(tr("Scan this in the SprigCast app on your phone."), 13, 700, theme.MUTED)
        box.addWidget(words)
        self.square = QStackedWidget()
        self.square.setFixedSize(QR_SIDE, QR_SIDE)
        self.qr = QLabel()
        self.qr.setObjectName("phoneQr")
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setStyleSheet("QLabel#phoneQr { background: #ffffff; border-radius: 12px; }")  # white, both themes
        self.square.addWidget(self.qr)
        cover = QFrame()
        cover.setObjectName("phoneCover")
        cover.setStyleSheet(f"QFrame#phoneCover {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE_STRONG};"
                            " border-radius: 12px; }")
        inner = QVBoxLayout(cover)
        inner.setSpacing(16)
        inner.addStretch(1)
        self.cover_mark = QLabel()
        self.cover_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover_mark.setStyleSheet("background: transparent; border: none;")
        inner.addWidget(self.cover_mark, 0, Qt.AlignmentFlag.AlignHCenter)
        from sprigcast.app.account_ui import _pill

        self.show_code = _pill("Show Code")
        self.show_code.clicked.connect(self._show_anyway)
        self.new_code_button = _pill("New Code", theme.SAVE_COLORS)
        self.new_code_button.clicked.connect(self.new_code)
        inner.addWidget(self.show_code, 0, Qt.AlignmentFlag.AlignHCenter)
        inner.addWidget(self.new_code_button, 0, Qt.AlignmentFlag.AlignHCenter)
        inner.addStretch(1)
        self.square.addWidget(cover)
        box.addWidget(self.square, 0, Qt.AlignmentFlag.AlignHCenter)
        self.or_type = self._words(tr("Or type this code"), 13, 700, theme.MUTED)
        box.addWidget(self.or_type)
        boxes = QHBoxLayout()
        boxes.setSpacing(6)
        boxes.addStretch(1)
        self.letters: list[QLabel] = []
        for n in range(CODE_LENGTH):
            if n == CODE_LENGTH // 2:
                boxes.addSpacing(10)
            letter = QLabel("•")
            letter.setObjectName("codeLetter")
            letter.setAlignment(Qt.AlignmentFlag.AlignCenter)
            letter.setFixedSize(32, 40)
            letter.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
            letter.setStyleSheet(f"QLabel#codeLetter {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE_STRONG};"
                                 f" border-radius: 9px; color: {theme.TEXT_BRIGHT}; font-size: 19px; font-weight: 900; }}")
            boxes.addWidget(letter)
            self.letters.append(letter)
        boxes.addStretch(1)
        box.addLayout(boxes)
        self.foot_words = self._words("", 13, 700, theme.MUTED)
        box.addWidget(self.foot_words)
        return page

    def _ask_page(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 4, 0, 4)
        box.setSpacing(10)
        box.addStretch(1)
        box.addWidget(_Round("phone"), 0, Qt.AlignmentFlag.AlignHCenter)
        box.addSpacing(6)
        self.ask_name = self._words("", 16, 900, theme.TEXT_BRIGHT)
        box.addWidget(self.ask_name)
        self.ask_note = self._words(tr("Only allow it if you just scanned the code."), 13, 700, theme.MUTED)
        box.addWidget(self.ask_note)  # (Poppy) wraps in French: the pop-up grows, never cuts it
        box.addSpacing(4)
        box.addWidget(self._anywhere_row())
        box.addStretch(1)
        return page

    def _anywhere_row(self) -> QWidget:
        """(Petal pc-08/link C1) Control From Anywhere for the phone being let in: off to start."""
        from PySide6.QtWidgets import QHBoxLayout

        from sprigcast.app.live_stage import Switch

        row = QWidget()
        row.setObjectName("anywhereRow")
        row.setStyleSheet(f"#anywhereRow {{ background: {theme.RAISED}; border: 1px solid {theme.SECTION_EDGE};"
                          " border-radius: 12px; }")
        line = QHBoxLayout(row)
        line.setContentsMargins(14, 10, 12, 10)
        words = QLabel(tt("Control From Anywhere"))
        words.setWordWrap(True)
        words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 700; background: transparent;")
        line.addWidget(words, 1)
        self.anywhere = Switch()
        self.anywhere.setChecked(False)
        self.anywhere.setAccessibleName(tt("Control From Anywhere"))
        line.addWidget(self.anywhere)
        return row

    def _done_page(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 4, 0, 4)
        box.setSpacing(10)
        box.addStretch(1)
        box.addWidget(_Round("check"), 0, Qt.AlignmentFlag.AlignHCenter)
        box.addSpacing(6)
        self.done_name = self._words("", 16, 900, theme.TEXT_BRIGHT)
        box.addWidget(self.done_name)
        box.addStretch(1)
        return page

    @staticmethod
    def _words(text: str, size: int, weight: int, colour: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setStyleSheet(f"color: {colour}; font-size: {size}px; font-weight: {weight}; background: transparent;")
        return label

    def _buttons(self) -> None:
        from sprigcast.app.card import CANCEL_PILL, SAVE_PILL

        self.allow = self.add_buttons("Allow", "Deny")
        self.allow.clicked.disconnect()
        self.allow.clicked.connect(self._allow)
        self.deny = self.button_row.itemAt(1).widget()
        self.deny.clicked.disconnect()
        self.deny.clicked.connect(self._deny)
        self.cancel = QPushButton(tt("Cancel"))
        self.cancel.setStyleSheet(CANCEL_PILL)
        self.cancel.clicked.connect(self.reject)
        self.done_button = QPushButton(tt("Done"))
        self.done_button.setStyleSheet(SAVE_PILL)
        self.done_button.clicked.connect(self.accept)
        for button in (self.cancel, self.done_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            self.button_row.addWidget(button)
        self._foot("code")

    def _foot(self, step: str) -> None:
        """Which buttons the foot shows: Cancel (code), Deny + Allow with Deny the default (asking), Done (signed in)."""
        for button, on in ((self.cancel, step == "code"), (self.deny, step == "ask"), (self.allow, step == "ask"),
                           (self.done_button, step == "done")):
            button.setVisible(on)
            button.setDefault(False)
            button.setAutoDefault(False)
            button.setProperty("enterPresses", False)
        main = {"code": self.cancel, "ask": self.deny, "done": self.done_button}[step]
        main.setDefault(True)
        main.setAutoDefault(True)
        main.setProperty("enterPresses", True)
        main.setFocus()
        self.heading.setText(tt("Let This Phone In?") if step == "ask" else tt("Sign In a Phone"))

    # states
    def _cover(self, icon: str, button: QPushButton, words: str) -> None:
        from sprigcast.app.menu_look import line_icon

        self.cover_mark.setPixmap(line_icon(icon, 44, theme.MUTED).pixmap(44, 44))
        self.show_code.setVisible(button is self.show_code)
        self.new_code_button.setVisible(button is self.new_code_button)
        self.square.setCurrentIndex(1)
        self._nothing_to_type(True)
        self.foot_words.setText(words)
        self.stack.setCurrentIndex(0)
        self._foot("code")

    def _nothing_to_type(self, empty: bool) -> None:
        """(Petal) hidden or ran out: "Or type this code" keeps its room but shows nothing, the dots at 45%."""
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        if not hasattr(self, "_or_type_sheet"):
            self._or_type_sheet = self.or_type.styleSheet()
        self.or_type.setStyleSheet(self._or_type_sheet.replace(f"color: {theme.MUTED}", "color: transparent") if empty
                                   else self._or_type_sheet)
        for letter in self.letters:
            if empty:
                letter.setText("•")
                fade = QGraphicsOpacityEffect(letter)
                fade.setOpacity(0.45)
                letter.setGraphicsEffect(fade)
            else:
                letter.setGraphicsEffect(None)

    def _show_hidden(self) -> None:
        self.step = "hidden"
        self._cover("eye-off", self.show_code, tr("Hidden while you're live. It opens your account."))
        log.info("account: the phone code is hidden (live or recording) until Show Code")

    def _show_anyway(self) -> None:
        self.busy = False
        log.info("account: Show Code was pressed while live or recording")
        if self.made and self.made.get("expires_at", 0) > time.time():
            self._show_code()
        else:
            self.new_code()

    def new_code(self) -> None:
        if self._making:  # (account.work keeps the window drawing: a second press or the opening timer waits)
            return
        self._making = True
        try:
            self._new_code()
        finally:
            self._making = False

    def _new_code(self) -> None:
        from sprigcast.app.account_ui import _say, ask_code

        self.poller.stop()
        self.ticker.stop()
        try:
            made = account.phone_code(self.two_step_code)
        except account.CodeNeeded:
            # (the service's rule) two-step on and the sign-in here over 15 minutes old: Enter Your Code first
            got: dict = {}

            def run(code: str) -> object:
                got["made"] = account.phone_code(code)
                return got["made"]

            if not ask_code(self, "Sign In a Phone", "Next", run) or "made" not in got:
                self.reject()
                return
            made = got["made"]
        except Exception as exc:  # noqa: BLE001
            _say(self, exc)
            self.reject()
            return
        self.made, self.modules = account.work(lambda: _with_qr(made))
        self._show_code()

    def _show_code(self) -> None:
        from sprigcast.app.phone_camera import qr_picture

        self.step = "code"
        code = str(self.made.get("code") or "").replace("-", "").upper()
        self.qr.setPixmap(qr_picture(str(self.made.get("link") or code), QR_SIDE - 16, self.modules))
        self.square.setCurrentIndex(0)
        self._nothing_to_type(False)
        for n, letter in enumerate(self.letters):
            letter.setText(code[n] if n < len(code) else "")
        self.stack.setCurrentIndex(0)
        self._foot("code")
        self._tick()
        self.ticker.start()
        self._shown_at = time.monotonic()
        self.poller.start(account.PHONE_POLL_MS)

    def _tick(self) -> None:
        if self.step != "code" or not self.made:
            return
        left = int(float(self.made.get("expires_at") or 0) - time.time())
        if left <= 0:
            self._ran_out()
            return
        self.foot_words.setText(tr("Works once, for {time}", time=f"{left // 60}:{left % 60:02d}"))

    def _ran_out(self) -> None:
        self.ticker.stop()
        self.poller.stop()
        self.step = "ran_out"
        self.made = None
        self._cover("clock", self.new_code_button, tr("That code ran out."))
        log.info("account: the phone sign-in code ran out")

    def _poll(self) -> None:
        """Ask the service what the code is doing, on a worker (every 2 s, only while the code is on screen)."""
        if self._asking_state or not self.made or self.step != "code" or not self.isVisible():
            return
        if time.monotonic() - self._shown_at > account.PHONE_POLL_FAST_S:  # (Cypress, free plan) then every 4 s
            self.poller.setInterval(account.PHONE_POLL_SLOW_MS)
        from sprigcast.core import workers

        self._asking_state = True
        code_id = str(self.made.get("id") or "")
        answer = self._answer

        def ask() -> None:
            try:
                said = account.phone_code_state(code_id)
            except Exception:  # noqa: BLE001 (offline for a moment: ask again at the next tick)
                log.debug("account: couldn't ask about the phone code", exc_info=True)
                said = {}
            answer.came.emit(said)

        workers.run(ask, name="phone code state")

    def _heard(self, said: dict) -> None:
        self._asking_state = False
        if self.step != "code":
            return
        state = str(said.get("state") or "waiting")
        if state == "asking":
            self.kind = str(said.get("kind") or "unknown")
            self.ticker.stop()
            self.poller.stop()
            self.step = "ask"
            self.ask_name.setText(device_name(self.kind))
            self.stack.setCurrentIndex(1)
            self._foot("ask")
            log.info("account: a phone asks to sign in (%s)", self.kind)
        elif state in ("allowed", "used"):
            self._signed_in(str(said.get("kind") or self.kind or "unknown"))
        elif state in ("ran_out", "denied"):
            self._ran_out()

    def _allow(self) -> None:
        from sprigcast.app.account_ui import _try

        code_id = str((self.made or {}).get("id") or "")
        said: dict = {}
        if self.made and _try(self, lambda: said.update(account.phone_allow(code_id) or {})):
            if self.anywhere.isChecked():
                from sprigcast.app.phone_link import let_in_anywhere

                let_in_anywhere(None, str(said.get("device") or ""))  # (the main window: this opens from Settings)
            self._signed_in(self.kind)

    def _signed_in(self, kind: str) -> None:
        self.ticker.stop()
        self.poller.stop()
        self.step = "done"
        self.made = None
        self.done_name.setText(tr("{device} Is Signed In", device=device_name(kind)))
        self.stack.setCurrentIndex(2)
        self._foot("done")

    def _deny(self) -> None:
        self._end("denied")
        super().reject()

    def _end(self, why: str, wait: bool = True) -> None:
        """A code still working ends when the pop-up closes, on a worker (closing never waits for the service)."""
        self.ticker.stop()
        self.poller.stop()
        made, self.made = self.made, None
        if made is None or self.step not in ("code", "ask", "hidden"):
            return
        self.step = ""
        code_id = str(made.get("id") or "")
        if why == "denied" and wait:
            from sprigcast.app.account_ui import _try

            _try(self, lambda: account.phone_deny(code_id, "denied"))
            return
        from sprigcast.core import workers

        workers.run(lambda: account.phone_deny(code_id, why), name="phone code end")

    def reject(self) -> None:
        """Cancel, Esc or the window closed. On Let This Phone In? that is Deny: the code ends either way."""
        self._end("denied" if self.step == "ask" else "canceled", wait=False)
        super().reject()

    @staticmethod
    def ask(parent: QWidget | None, busy: bool = False) -> None:
        from sprigcast.app.modal import modal

        modal(PhonePopup(parent, busy))


def _with_qr(made: dict) -> tuple[dict, list | None]:
    """The QR's squares worked out on the worker too (1.3 s on the window's thread on an AMD E2 laptop)."""
    try:
        from sprigcast.core.qr import encode

        modules = encode(str(made.get("link") or made.get("code") or ""))
    except Exception:  # noqa: BLE001 (qr_picture works it out itself)
        modules = None
    return dict(made), modules
