"""The optional SprigCast account's screens (Petal ACCOUNT-SPEC part 1, user OK 2026-12-30 "they look good").

- AccountButton: the round picture last in the top bar. Signed out, the sloth; a click opens Sign In at once.
  Signed in, a click opens AccountMenu (picture, name, "Backed Up 2:14 PM"; Account, Back Up Now, Sign Out).
- SignInPopup: five plain buttons, one per sign-in, then the usual "Approve It in Your Browser" pop-up.
- account_cards(): Settings > Account's cards (Profile, Safety Net, Linked Sign-Ins, Privacy; signed out: Sign In
  and Privacy only).
- YourPicture, FitPicture, RestoreBackup and DeleteAccount: the small pop-ups.

The account itself is sprigcast.account; nothing here keeps any of it.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QRadioButton, QSlider, QVBoxLayout, QWidget, QWidgetAction)

from sprigcast.app import account_link as account
from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import clock, day_words, tr, tt

log = logging.getLogger(__name__)

SLOTH_FILL = "#2f6b4d"  # the signed-out picture's ground (Petal)
MENU_WIDE = 232
SIGN_IN_WIDE = 400  # (part 2: room for Can't Sign In? and Privacy in the foot)
DELETE_MOST_WIDE = 560  # (Petal 3b: up to 520, but never cut the link) the 24-hour Delete pop-up grows for its foot
BUTTON_TALL = 44


# Pictures -----------------------------------------------------------------------------------------------------

_sloth: dict[tuple, QPixmap] = {}


def sloth(size: int, ratio: float = 2.0) -> QPixmap:
    """The SprigCast sloth on its green, round: the picture of someone not signed in."""
    key = (size, ratio)
    if key in _sloth:
        return _sloth[key]
    from importlib import resources

    from PySide6.QtSvg import QSvgRenderer

    side = max(1, round(size * ratio))
    picture = QPixmap(side, side)
    picture.fill(Qt.GlobalColor.transparent)
    p = QPainter(picture)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addEllipse(QRectF(0, 0, side, side))
    p.setClipPath(path)
    p.fillRect(QRectF(0, 0, side, side), QColor(SLOTH_FILL))
    data = resources.files("sprigcast.data").joinpath("account-sloth.svg").read_bytes()
    QSvgRenderer(data).render(p, QRectF(side * 0.06, side * 0.1, side * 0.88, side * 0.88))
    p.end()
    picture.setDevicePixelRatio(ratio)
    _sloth[key] = picture
    return picture


def round_picture(source: str | QImage | QPixmap | None, size: int, ratio: float = 2.0) -> QPixmap:
    """A picture cut to a circle, filling it (the middle square of a wider one). None or unreadable: the sloth."""
    image = QImage(source) if isinstance(source, str) else source.toImage() if isinstance(source, QPixmap) else source
    if image is None or image.isNull():
        return sloth(size, ratio)
    side = max(1, round(size * ratio))
    square = min(image.width(), image.height())
    image = image.copy((image.width() - square) // 2, (image.height() - square) // 2, square, square)
    image = image.scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    picture = QPixmap(side, side)
    picture.fill(Qt.GlobalColor.transparent)
    p = QPainter(picture)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addEllipse(QRectF(0, 0, side, side))
    p.setClipPath(path)
    p.drawImage(0, 0, image)
    p.end()
    picture.setDevicePixelRatio(ratio)
    return picture


def picture_of(state: dict | None, size: int) -> QPixmap:
    return round_picture((state or {}).get("picture"), size)


def backed_up_words(at: float | None) -> str:
    """"Backed Up 2:14 PM" today, "Backed Up Dec 27" before; "Not Backed Up Yet" without one."""
    if not at:
        return tt("Not Backed Up Yet")
    return tt("Backed Up {time}", time=when_words(at, clock_only_today=True))


def when_words(at: float, clock_only_today: bool = False) -> str:
    """"Today, 2:14 PM", "Yesterday, 11:32 PM", "Dec 27, 6:05 PM" (the time from lang.clock)."""
    import datetime

    day = datetime.date.fromtimestamp(at)
    today = datetime.date.today()
    if day == today:
        return clock(at) if clock_only_today else tt("Today, {time}", time=clock(at))
    if day == today - datetime.timedelta(days=1):
        return tt("Yesterday, {time}", time=clock(at))
    date = day_words(day)  # (Poppy) "27 dic" in es/fr
    return f"{date}, {clock(at)}"


def deleting_words(at: float, banner: bool) -> str:
    """(Petal part 3b, Poppy: whole lines, not pieces) this PC's local time, today or tomorrow."""
    import datetime

    day = datetime.date.fromtimestamp(at)
    today = datetime.date.today()
    if day <= today:
        return tr("This account will be deleted today at {time}", time=clock(at)) if banner else \
            tt("Deleted Today, {time}", time=clock(at))
    # (the service waits 24 hours, so never later than tomorrow)
    return tr("This account will be deleted tomorrow at {time}", time=clock(at)) if banner else \
        tt("Deleted Tomorrow, {time}", time=clock(at))


# The top bar's picture ----------------------------------------------------------------------------------------

class AccountButton(QAbstractButton):
    """The account's round picture: a ring in the raised edge (the pick colour while its menu is open), and an amber
    dot when a backup failed or the sign-in ran out. Sized with the bar's other round buttons (set_size)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.open = False  # its menu is showing
        self._size = 38
        self.setFixedSize(38, 38)
        self.show_state()

    def set_size(self, size: int) -> None:
        if size != self._size:
            self._size = size
            self.setFixedSize(size, size)
            self.update()

    def show_state(self) -> None:
        state = account.state()
        if state is None:
            self.setToolTip(tr("Sign In"))
            self.setAccessibleName(tr("Sign In"))
        else:
            self.setToolTip(str(state.get("name") or ""))
            name = tr("Account: {name}", name=state.get("name") or "")
            if state.get("deleting_at"):  # (Petal 3b) said in words too, never the dot alone
                name = f"{name}. {deleting_words(state['deleting_at'], banner=False)}"
            self.setAccessibleName(name)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        state = account.state()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ring = 2
        inner = self._size - 2 * ring
        p.drawPixmap(QRectF(ring, ring, inner, inner), picture_of(state, inner), QRectF())
        lit = self.open or self.underMouse() or self.hasFocus()
        p.setPen(QPen(QColor(theme.ACCENT if self.open else theme.TEXT_BRIGHT if lit else theme.EDGE_STRONG), ring))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(ring / 2, ring / 2, self._size - ring, self._size - ring))
        if state is not None and (state.get("trouble") or state.get("deleting_at")):
            dot = max(8, self._size // 4)
            p.setPen(QPen(QColor(theme.PANEL), 2))
            p.setBrush(QColor(theme.WARN))
            p.drawEllipse(QRectF(self._size - dot - 1, 1, dot, dot))
        p.end()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._size, self._size)


def _words(text: str, size: int, weight: int = 800, colour: str = "") -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"color: {colour or theme.TEXT_BRIGHT}; font-size: {size}px; font-weight: {weight};"
                        " background: transparent;")
    return label


def _cut(text: str, px: int, room: int) -> str:
    """The words cut with … to fit `room` at the stylesheet's size (a label's fontMetrics don't know it yet)."""
    from PySide6.QtGui import QFont, QFontMetrics

    font = QFont(QApplication.font())
    font.setPixelSize(px)
    font.setWeight(QFont.Weight.Black)
    return QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideRight, room)


class _CutWords(QLabel):
    """Words in the account's bold that take only the room the row gives them: cut with … when it's short, whole on
    hover. Their own width never widens the card."""

    def __init__(self, text: str, px: int, parent: QWidget | None = None):
        super().__init__(text, parent)
        self.whole, self.px = text, px
        self.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: {px}px; font-weight: 900; background: transparent;")
        from PySide6.QtWidgets import QSizePolicy

        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(60)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        cut = _cut(self.whole, self.px, max(20, self.width()))
        if cut != self.text():
            self.setText(cut)
        self.setToolTip(self.whole if cut != self.whole else "")


class _MenuHead(QWidget):
    """The menu's top: the picture, the name (cut with … when long, whole on hover) and when it was backed up."""

    def __init__(self, state: dict, parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(9, 12, 14, 12)  # (Petal) the picture's left edge in line with the rows' icons
        row.setSpacing(12)
        mark = QLabel()
        mark.setPixmap(picture_of(state, 42))
        mark.setFixedSize(42, 42)
        mark.setStyleSheet("background: transparent;")
        row.addWidget(mark)
        words = QVBoxLayout()
        words.setSpacing(1)
        name = str(state.get("name") or "")
        self.name = _words(name, 15, 900)
        room = MENU_WIDE - 9 - 42 - 12 - 14 - 10  # (the menu's own edge and padding: 10)
        self.name.setText(_cut(name, 15, room))
        self.name.setToolTip(name if self.name.text() != name else "")
        words.addWidget(self.name)
        trouble = state.get("trouble")
        if state.get("deleting_at"):  # (Petal 3b) instead of the backup time, in amber
            self.when = _words(deleting_words(state["deleting_at"], banner=False), 12, 700, theme.WARN)
            words.addWidget(self.when)
            row.addLayout(words, 1)
            self.setStyleSheet("background: transparent;")
            return
        self.when = _words(tt("Sign In Again") if trouble == "expired" else tt("Backup Didn't Work")
                           if trouble == "backup_failed" else backed_up_words(state.get("last_backup")),
                           12, 700, theme.WARN if trouble else theme.MUTED)
        words.addWidget(self.when)
        row.addLayout(words, 1)
        self.setStyleSheet("background: transparent;")


def account_menu(parent: QWidget, open_account: Callable[[], None], back_up: Callable[[], None],
                 sign_out: Callable[[], None]):
    """The signed-in menu, 232 px: its head, then Account, Back Up Now, a line, Sign Out."""
    from sprigcast.app.menu_look import V1Menu, line_icon

    menu = V1Menu("", parent)
    menu.least_wide = MENU_WIDE
    menu.setFixedWidth(MENU_WIDE)
    head = QWidgetAction(menu)
    top = _MenuHead(account.state() or {}, menu)
    head.setDefaultWidget(top)
    # (Petal 3b) "Deleted Tomorrow, 11:05 AM" is longer than a backup time: the menu widens to keep 16 px after it
    from PySide6.QtGui import QFont, QFontMetrics

    font = QFont(QApplication.font())
    font.setPixelSize(12)
    font.setWeight(QFont.Weight.Bold)
    need = 9 + 42 + 12 + QFontMetrics(font).horizontalAdvance(top.when.text()) + 16 + 10
    if need > MENU_WIDE:
        menu.least_wide = need
        menu.setFixedWidth(need)
    menu.addAction(head)
    menu.addSeparator()
    menu.addAction(line_icon("person"), tt("Account")).triggered.connect(open_account)
    menu.addAction(line_icon("refresh"), tt("Back Up Now")).triggered.connect(back_up)
    menu.addSeparator()
    menu.addAction(line_icon("signout"), tt("Sign Out")).triggered.connect(sign_out)
    return menu


# Sign In --------------------------------------------------------------------------------------------------------

def _matte(service: str) -> QPushButton:
    """A full-width plain button: the sign-in's logo and name on one line from the left."""
    b = QPushButton("  " + tt(account.SIGN_IN_NAMES[service]))
    b.setIcon(QPixmap(platform_logos.tile(service, 28)))
    b.setIconSize(QSize(28, 28))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setAutoDefault(False)
    b.setStyleSheet(theme.button_style(BUTTON_TALL // 2, "0px 12px")
                    + f"QPushButton {{ text-align: left; font-size: 15px; font-weight: 800;"
                      f" min-height: {BUTTON_TALL - 2}px; max-height: {BUTTON_TALL - 2}px; }}")
    b.setFixedHeight(BUTTON_TALL)
    b.setAccessibleName(tr("Sign in with {name}", name=tt(account.SIGN_IN_NAMES[service])))
    return b


def privacy_link(text: str = "Privacy") -> QPushButton:
    from sprigcast.app.chat_connect import link_button

    link = _blue(link_button(tt(text)))
    link.clicked.connect(lambda _=False: _open_url(account.PRIVACY_URL))
    return link


def _open_url(url: str) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    QDesktopServices.openUrl(QUrl(url))


class SignInPopup(CardDialog):
    """Sign In to your SprigCast account (380 wide): one line, five sign-ins, Privacy and Cancel in the foot. `picked`
    is the sign-in pressed; the caller then runs the browser part (sign_in_with)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(tr("Sign In"), parent, width=SIGN_IN_WIDE + 40)
        self.picked: str | None = None
        _line_head(self, "person")
        line = _words(tr("Optional. Keeps a backup of your setup."), 14, 700, theme.TEXT)
        line.setAlignment(Qt.AlignmentFlag.AlignCenter)
        line.setWordWrap(True)
        self.body.addWidget(line)
        self.body.addSpacing(4)
        self.buttons: dict[str, QPushButton] = {}
        for service in account.SERVICES:
            b = self.buttons[service] = _matte(service)
            b.clicked.connect(lambda _=False, s=service: self._pick(s))
            self.body.addWidget(b)
            self.body.addSpacing(2)
        cancel = self.add_buttons("Cancel", None, close=True)
        cancel.clicked.disconnect()
        cancel.clicked.connect(self.reject)
        cancel.setDefault(False)
        self.cancel_button = cancel
        self.cant = _link_words("Can't Sign In?", self._cant)
        self.button_row.insertWidget(0, self.cant)
        self.button_row.insertWidget(1, privacy_link())
        self.recover = False

    def _cant(self) -> None:
        self.recover = True
        self.accept()

    def _pick(self, service: str) -> None:
        self.picked = service
        self.accept()


def sign_in(parent: QWidget | None = None) -> bool:
    """Sign In from the top bar or Settings: pick a sign-in, approve it in the browser, then the code (two-step on)
    or Make an Account? (no account yet; I Have One comes back here). True once signed in."""
    from sprigcast.app.modal import modal

    while True:
        pick = SignInPopup(parent)
        if not modal(pick):
            return False
        if pick.recover:
            return cant_sign_in(parent)
        if pick.picked is None:
            return False
        done = sign_in_with(pick.picked, parent)
        if done is not None:
            return done  # (None: I Have One, so Sign In again)


def _platform_sign_in(service: str, parent: QWidget | None) -> bool:
    """The account opens with a sign-in SprigCast already keeps. None kept for that platform: its own sign-in, in the
    usual "Approve It in Your Browser" pop-up, then the account call again."""
    from sprigcast.app import message as msgbox

    from sprigcast.app.signin_dialog import SignInDialog

    if service == "discord":  # (Root) Discord is the SlothBloom membership sign-in: the same one SlothBloom AI uses
        try:
            from sprigcast import slothbloom_ai
        except ImportError:
            msgbox.information(parent, tr("Sign In"), tr("Sign in with Discord in SlothBloom AI first, then try again."))
            return False
        # (user's build 14 try, 2026-12-31) Link said "Check your connection": now Discord's own sign-in, right here
        dialog = SignInDialog("discord", parent, begin=slothbloom_ai.begin, label="Discord")
    else:
        dialog = SignInDialog(service, parent, label=tt(account.NAMES[service]))
    try:
        return bool(dialog.exec())
    finally:
        dialog.deleteLater()


def _with_sign_in(service: str, parent: QWidget | None, call: Callable[[], object]) -> object:
    """Run an account call that needs the platform's kept sign-in; signs in to the platform first if it must."""
    try:
        return call()
    except account.NeedsSignIn:
        if not _platform_sign_in(service, parent):
            raise _Stopped() from None
        return call()


class _Stopped(Exception):
    """The person closed a step: nothing to say."""


def sign_in_with(service: str, parent: QWidget | None = None) -> bool | None:
    """One sign-in's whole way in. None: the person said I Have One on Make an Account?."""
    from sprigcast.app.modal import modal

    if not account.available():
        _say(parent, account.NotReady())
        return False
    try:
        _with_sign_in(service, parent, lambda: account.finish_sign_in(service))
    except account.NoAccount as missing:
        ask = MakeAccount(missing, parent)
        if not modal(ask):
            return None if ask.back else False
        if not _try(parent, lambda: account.finish_sign_in(service, create=True)):
            return False
    except account.CodeNeeded:
        if not ask_code(parent, "Enter Your Code", "Sign In", lambda code: account.finish_sign_in(service, code=code)):
            return False
    except _Stopped:
        return False
    except Exception as exc:  # noqa: BLE001
        _say(parent, exc)
        return False
    log.info("account: signed in with %s", service)
    return account.signed_in()


# Settings > Account ---------------------------------------------------------------------------------------------

def _pill(text: str, colors: str = "") -> QPushButton:
    from sprigcast.app.settings_pages import _pill as pill

    return pill(text, colors)


def _line_head(dialog: CardDialog, icon: str) -> None:
    """(Petal) a pop-up's head with a plain line icon before its title, no coloured tile."""
    dialog.flat_shell(None)
    mark = QLabel()
    from sprigcast.app.menu_look import line_icon

    mark.setPixmap(line_icon(icon, 24, theme.TEXT_BRIGHT).pixmap(24, 24))
    mark.setFixedSize(26, 26)
    mark.setStyleSheet("background: transparent;")
    dialog._head.layout().insertWidget(0, mark)


def _tall_red() -> str:
    """A red pop-up button the size of the Cancel and Save beside it (their pill, in Remove's red)."""
    from sprigcast.app.card import PILL_SHAPE

    return theme.button_style(20, "9px 30px") + theme.REMOVE_PILL + PILL_SHAPE


def _danger(text: str) -> QPushButton:
    b = QPushButton(tt(text))
    b.setStyleSheet(theme.REMOVE_PILL + "QPushButton { padding: 6px 16px; border-radius: 13px; }")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setAutoDefault(False)
    return b


def _bullets(items: tuple[str, ...], dot: str) -> QWidget:
    holder = QWidget()
    box = QVBoxLayout(holder)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(6)
    for item in items:
        row = QHBoxLayout()
        row.setSpacing(8)
        mark = QLabel("●")
        mark.setStyleSheet(f"color: {dot}; font-size: 8px; background: transparent;")
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(_words(tt(item), 13, 700, theme.TEXT), 1)
        box.addLayout(row)
    return holder


class AccountCards:
    """Settings > Account's cards, made again (fill) whenever the account changes. `window` opens the pop-ups over
    Settings; `busy()` is True while live or recording (no restore then)."""

    def __init__(self, window: QWidget, busy: Callable[[], bool] = lambda: False):
        self.window, self.busy = window, busy

    def cards(self) -> list[list]:
        from sprigcast.app.settings_cards import SetCard

        state = account.state()
        privacy = self.privacy_card(state is not None)
        if state is None:
            # (Petal, as drawn) the Sign In card holds the five sign-ins themselves
            sign = SetCard("person", "Sign In", tr("Optional. Keeps a backup of your setup."))
            from sprigcast.app.settings_cards import CardRow

            for service in account.SERVICES:
                button = _matte(service)
                button.clicked.connect(lambda _=False, s=service: self._sign_in_with(s))
                row = CardRow("", lead=button)
                row.setObjectName("signInRow")  # (Petal) no lines between the five sign-ins
                row.units = 0
                row.label.hide()
                row.layout().setStretch(1, 0)
                row.layout().setStretchFactor(button, 1)
                sign.add(row)
            return [[sign], [privacy]]
        if not state.get("loaded", True):  # signed in, the account not read yet: nothing to press until it is
            if not state.get("seen"):
                return [[self.loading_card(state)], [privacy]]
            # (user 2026-12-31 "the account load is not instant") the last account seen on this PC, at once, locked
            # until the service answers (pressing on old details is how the 400 came about)
            cards = [self.profile_card(state), self.safety_card(state), self.linked_card(state),
                     self.security_card(state)]
            if state.get("devices") is not None:
                from sprigcast.app.account_phone import devices_card

                cards.append(devices_card(self.window, state, self.busy))
            for card in cards:  # (Petal) words stay at full colour: only what can be pressed or typed in greys
                for control in card.findChildren(QAbstractButton) + card.findChildren(QLineEdit):
                    control.setEnabled(False)
            if not state.get("load_failed"):
                cards[0].set_say(tr("Updating…"))
            QTimer.singleShot(0, cards[0], account.load_in_background)
            right = [*cards[4:], privacy]
            if state.get("load_failed"):
                return [[self.loading_card(state), cards[0], cards[1]], [cards[2], cards[3]], right]
            return [[cards[0], cards[1]], [cards[2], cards[3]], right]
        right = [privacy]
        if state.get("devices") is not None:  # (Petal part 3) the right column, over Privacy
            from sprigcast.app.account_phone import devices_card

            right = [devices_card(self.window, state, self.busy), privacy]
        return [[self.profile_card(state), self.safety_card(state)], [self.linked_card(state), self.security_card(state)],
                right]

    def loading_card(self, state: dict):
        """(user's build 14 try, 2026-12-31) the page before the account is read: no blank name, no Link, no two-step
        switch to press (pressing one then is how the 400 came about)."""
        from sprigcast.app.settings_cards import SetCard, line

        card = SetCard("person", "Your Account")
        if state.get("load_failed"):  # (Bramble/Petal) sentences go in the card's say line, in sentence case
            card.set_say(tr("Couldn't reach SprigCast accounts."))
            again = _pill("Try Again")
            again.clicked.connect(account.load_in_background)
            card.add(line("Account", again))
        else:
            card.set_say(tr("Loading your account…"))
            QTimer.singleShot(0, card, account.load_in_background)  # a read already under way isn't started again
        out = _pill("Sign Out", theme.CANCEL_COLORS)
        out.clicked.connect(account.sign_out)
        card.add(line("Signed In on This PC", out))
        return card

    def _sign_in_with(self, service: str) -> None:
        if sign_in_with(service, self.window) is None:  # I Have One: the whole Sign In pop-up
            sign_in(self.window)

    def security_card(self, state: dict):
        from sprigcast.app.settings_cards import SetCard, line
        from sprigcast.app.settings_pages import _switch

        card = SetCard("shield", "Security")
        two = _switch(bool(state.get("two_step")))

        def flip(on: bool) -> None:
            done = turn_on_two_step(self.window) if on else turn_off_two_step(self.window)
            if not done:
                two.blockSignals(True)
                two.setChecked(not on)
                two.blockSignals(False)

        two.toggled.connect(lambda on: QTimer.singleShot(0, two, lambda: flip(on)))
        left = state.get("recovery_codes_left")
        codes = _pill("Get Codes" if left is None else "New Codes||button")
        codes.clicked.connect(lambda: new_codes(self.window))
        said = tt("None yet||codes") if left is None else tt("{n} left||codes", n=left)
        codes_line = line("Recovery Codes", codes, say=said)
        if not state.get("two_step"):  # (Petal) no codes to count while two-step is off
            codes_line.hide()  # (Dew, build 18) never setVisible(True) before it has a parent: a stray window flashed
        if left is not None and left <= 2:
            for label in codes_line.findChildren(QLabel):
                if label.text() == said:
                    label.setStyleSheet(f"color: {theme.WARN};")
        everywhere = _pill("Sign Out", theme.CANCEL_COLORS)
        everywhere.clicked.connect(lambda: _try(self.window, account.sign_out_everywhere))
        card.add(line("Two-Step Sign-In", two), codes_line)
        if state.get("devices") is None:  # (Petal part 3) the Devices card has All Devices once it shows
            card.add(line("All Devices", everywhere))
        return card

    def profile_card(self, state: dict):
        from sprigcast.app.settings_cards import SetCard, line

        card = SetCard("person", "Profile")
        top = QWidget()
        row = QHBoxLayout(top)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(18)
        self.picture = QLabel()
        self.picture.setPixmap(picture_of(state, 72))
        self.picture.setFixedSize(72, 72)
        self.picture.setStyleSheet("background: transparent;")
        row.addWidget(self.picture)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addStretch(1)
        name = str(state.get("name") or "")
        shown = _CutWords(name, 18)  # (Petal) a 40-letter name is cut with … to the room it has, never widens the card
        words.addWidget(shown)
        source = state.get("picture_from")
        words.addWidget(_words(tt("Picture From {name}", name=tt(account.NAMES.get(source, ""))) if source in account.NAMES
                               else tt("Your Own Picture") if source == "upload" else tt("SprigCast's Sloth"),
                               13, 700, theme.MUTED))
        words.addStretch(1)
        row.addLayout(words, 1)
        change = _pill("Change||picture")
        change.clicked.connect(lambda: YourPicture.ask(self.window))
        row.addWidget(change, 0, Qt.AlignmentFlag.AlignVCenter)
        from sprigcast.app.settings_cards import CardRow

        head = CardRow("", lead=top)
        head.label.hide()
        row.setContentsMargins(0, 10, 0, 10)  # (Petal) about 10 px over and under the picture
        top.setMinimumHeight(92)
        head.setMinimumHeight(92)
        head.layout().setStretch(1, 0)  # (the hidden name's room) the picture's row takes it all
        head.layout().setStretchFactor(top, 1)
        head.units = 0  # a block: as tall as the picture needs, whatever height the card's lines get
        card.add(head)
        self.name_box = QLineEdit(str(state.get("name") or ""))
        self.name_box.setMaxLength(40)
        self.name_box.setCursorPosition(0)  # (Petal) a long name shows from its start until it's clicked
        self.name_box.setMinimumWidth(200)
        self.name_box.editingFinished.connect(self._rename)
        sign_out = _pill("Sign Out", theme.CANCEL_COLORS)
        sign_out.clicked.connect(lambda: account.sign_out())
        card.add(line("Display Name", self.name_box), line("Signed In on This PC", sign_out))
        return card

    def _rename(self) -> None:
        name = self.name_box.text().strip()
        if name and name != (account.state() or {}).get("name"):
            _try(self.window, lambda: account.set_name(name))

    def safety_card(self, state: dict):
        from sprigcast.app.settings_cards import SetCard, line
        from sprigcast.app.settings_pages import _switch

        now = _pill("Back Up Now", theme.SAVE_COLORS)
        now.clicked.connect(lambda: _try(self.window, account.back_up_now))
        card = SetCard("refresh", "Safety Net", tt("Blooms, plugins and settings"), now)
        trouble = state.get("trouble")
        last = state.get("last_backup")
        said = (tt("Sign In Again") if trouble == "expired" else tt("Didn't Work, Tries Again Soon")
                if trouble == "backup_failed" else when_words(last) if last else tt("Not Yet"))
        last_line = line("Last Backup", say=said)
        if trouble:
            last_line.setProperty("warn", True)
            for label in last_line.findChildren(QLabel):
                if label.text() == said:
                    label.setStyleSheet(f"color: {theme.WARN};")
        auto = _switch(bool(state.get("auto_backup", True)))
        auto.toggled.connect(lambda on: _try(self.window, lambda: account.set_auto_backup(on)))
        choose = _pill("Choose")
        choose.clicked.connect(lambda: RestoreBackup.ask(self.window, self.busy()))
        choose.setEnabled(not self.busy())
        if self.busy():
            choose.setToolTip(tr("Stop streaming and recording first."))
        card.add(last_line, line("Back Up Automatically", auto), line("Restore", choose))
        return card

    def linked_card(self, state: dict):
        from sprigcast.app.settings_cards import CardRow, SetCard

        card = SetCard("link", "Linked Sign-Ins", tr("Any of these opens your account"))
        linked = {item.get("service"): item for item in state.get("linked") or ()}
        order = [s for s in account.SERVICES if s in linked] + [s for s in account.SERVICES if s not in linked]
        for service in order:
            item = linked.get(service)
            mark = QLabel()
            mark.setPixmap(platform_logos.tile(service, 32))
            mark.setFixedSize(32, 32)
            mark.setStyleSheet("background: transparent;")
            if item is not None:
                if len(linked) == 1:  # the last one left: no Unlink
                    press = None
                else:
                    press = _pill("Unlink")
                    press.clicked.connect(lambda _=False, s=service: self._unlink(s))
            else:
                press = _pill("Link||account", theme.SAVE_COLORS)
                press.clicked.connect(lambda _=False, s=service: link_service(s, self.window))
            row = CardRow(tt(account.NAMES[service]), press, lead=mark,
                          say=_cut(str(item.get("name") or ""), 13, 150) if item is not None else "")
            if item is not None and row.say.text() != str(item.get("name") or ""):
                row.say.setToolTip(str(item.get("name") or ""))  # (Petal) a long handle never widens the card
            card.add(row)
        return card

    def _unlink(self, service: str) -> None:
        if (account.state() or {}).get("two_step"):
            ask_code(self.window, tt("Unlink {name}?", name=account.NAMES[service]), "Unlink",
                     lambda code: account.unlink(service, code))
        else:
            _try(self.window, lambda: account.unlink(service))

    def privacy_card(self, signed_in: bool):
        from sprigcast.app.settings_cards import CardRow, SetCard, line

        card = SetCard("lock", "Privacy")
        lists = QWidget()
        grid = QGridLayout(lists)
        grid.setContentsMargins(0, 4, 0, 12)  # (Petal) room under the longest list before the line
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(6)
        shown = account.state() or {}
        kept = account.KEPT_ONLINE[:-1] + (account.PHONE_KEPT if shown.get("devices") is not None else ()) + \
            account.KEPT_ONLINE[-1:] + ((account.TWO_STEP_KEPT,) if shown.get("two_step") else ())
        # the heads share a grid row, so they stay in line whichever list is longer
        grid.addWidget(_words(tt("Kept Online"), 14, 900), 0, 0)
        grid.addWidget(_words(tt("Stays on This PC"), 14, 900), 0, 1)
        grid.addWidget(_bullets(kept, theme.ACCENT), 1, 0, Qt.AlignmentFlag.AlignTop)
        grid.addWidget(_bullets(account.STAYS_HERE, theme.MUTED), 1, 1, Qt.AlignmentFlag.AlignTop)
        grid.setRowStretch(2, 1)  # a taller row (beside the Sign In card) keeps the lists at its top
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        both = CardRow("", lead=lists)
        both.label.hide()
        both.layout().setStretch(1, 0)
        both.layout().setStretchFactor(lists, 1)
        both.units = 0  # a block: only as tall as its lists (Petal: no gap beside a taller Sign In card)
        card.add(both)
        policy = _pill("Open")
        policy.clicked.connect(lambda: _open_url(account.PRIVACY_URL))
        card.add(line("Privacy Policy", policy))
        if signed_in:
            download = _pill("Download")
            download.clicked.connect(self._download)
            delete = _danger("Delete")
            delete.clicked.connect(lambda: DeleteAccount.ask(self.window))
            card.add(line("My Data", download))
            if not (account.state() or {}).get("deleting_at"):  # (Petal 3b) hidden while the banner shows
                card.add(line("Delete Account", delete))
        return card

    def _download(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getSaveFileName(self.window, tr("Download My Data"), "sprigcast-account.json",
                                              "JSON (*.json)")
        if path:
            _try(self.window, lambda: account.download_my_data(path))


def _try(parent: QWidget | None, call: Callable[[], object]) -> bool:
    """Run an account call; a problem is one plain sentence (the details go to the log)."""

    try:
        call()
        return True
    except Exception as exc:  # noqa: BLE001
        _say(parent, exc)
    return False


def _say(parent: QWidget | None, exc: BaseException) -> None:
    """A failed account call, said in one plain sentence (the client's own words when it has them)."""
    from sprigcast.app import message as msgbox

    if isinstance(exc, _Stopped):
        return
    if not isinstance(exc, (account.NotReady, account.TooSoon)):  # (Dew, build 16) waiting isn't a failure: the
        # client already logged one quiet line
        log.warning("account: %s", type(exc).__name__, exc_info=exc)
    msgbox.information(parent, tr("Account"), tr(account.say(exc)))


def account_page(window: QWidget, busy: Callable[[], bool] = lambda: False) -> QWidget:
    """Settings > Account: its cards, made again whenever the account changes (signed in or out, a new backup). The
    page is the PageCards itself, so Settings scrolls it like the others when the window is small."""
    from sprigcast.app.settings_cards import PageCards

    class AccountPage(PageCards):
        def _shared(self, count: int):
            """(Petal) on two columns: Profile, Safety Net and Security left (Safety Net is the main thing),
            Linked Sign-Ins and Privacy right."""
            if count == 2 and len(self.columns) == 3:
                first, (linked, security), last = self.columns  # first: (a Try Again,) Profile, Safety Net
                # last: (Devices,) Privacy; at 1024 Devices goes under Linked Sign-Ins (Petal part 3)
                return [[c for c in (*first, security) if not hidden(c)],
                        [c for c in (linked, *last) if not hidden(c)]]
            return super()._shared(count)

    from sprigcast.app.settings_cards import hidden

    maker = AccountCards(window, busy)
    page = AccountPage(*maker.cards())
    page.setObjectName("accountCards")
    page.banner = None

    def put_banner() -> None:
        """(Petal 3b) a delete waiting its 24 hours: a banner over the cards, full width, that scrolls with them."""
        at = float((account.state() or {}).get("deleting_at") or 0)
        if page.banner is not None:
            page.banner.hide()
            page.banner.deleteLater()
            page.banner = None
        if at:
            page.banner = DeletingBanner(at, window)
            page.layout().insertWidget(0, page.banner)

    def fill() -> None:
        import shiboken6

        if not shiboken6.isValid(page):
            return
        put_banner()
        old = page.cards()
        page.arrange(*maker.cards())
        for card in old:
            card.hide()
            card.deleteLater()

    put_banner()
    stop = account.listen(lambda: QTimer.singleShot(0, page, fill))
    page.destroyed.connect(lambda *_: stop())
    page.account_cards = maker
    return page


class DeletingBanner(QFrame):
    """"This account will be deleted tomorrow at 11:05 AM" with Keep My Account, which stops it at once, with no
    question. If that fails, the banner stays and says so."""

    def __init__(self, at: float, window: QWidget | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("deletingBanner")
        self.setStyleSheet(f"QFrame#deletingBanner {{ background: {theme.PANEL}; border: 2px solid {theme.WARN};"
                           " border-radius: 14px; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 10, 12, 10)
        row.setSpacing(12)
        from sprigcast.app.menu_look import line_icon

        mark = QLabel()
        mark.setPixmap(line_icon("info", 22, theme.WARN).pixmap(22, 22))
        mark.setStyleSheet("background: transparent; border: none;")
        row.addWidget(mark)
        self.words = _words(deleting_words(at, banner=True), 15, 900)
        self.words.setWordWrap(True)
        self.words.setStyleSheet(self.words.styleSheet() + " border: none;")
        row.addWidget(self.words, 1)
        self.keep = _pill("Keep My Account", theme.SAVE_COLORS)
        self.keep.clicked.connect(self._keep)
        row.addWidget(self.keep)
        self.window_ = window

    def _keep(self) -> None:
        try:
            account.keep_account()
        except Exception:  # noqa: BLE001 (the link logged it)
            self.words.setText(tr("Keep My Account didn't work. Try again."))
            return
        self.hide()


# The pop-ups ----------------------------------------------------------------------------------------------------

class _Pick(QAbstractButton):
    """One picture to pick: round, its sign-in's logo and name under it; the ring marks the pick."""

    SIDE = 84

    def __init__(self, picture: QPixmap | None, words: str, service: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.picture, self.words, self.service = picture, words, service
        self.setFixedSize(112, self.SIDE + 40)
        self.setAccessibleName(words)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left = (self.width() - self.SIDE) / 2
        box = QRectF(left, 4, self.SIDE, self.SIDE)
        if self.picture is not None:
            p.drawPixmap(box.adjusted(6, 6, -6, -6), self.picture, QRectF())
        else:  # Upload: a dark round with a plus
            p.setPen(QPen(QColor(theme.EDGE_STRONG), 1.5))
            p.setBrush(QColor(theme.BG))
            p.drawEllipse(box.adjusted(6, 6, -6, -6))
            p.setPen(QPen(QColor(theme.TEXT_BRIGHT), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            mid = box.center()
            p.drawLine(QPointF(mid.x() - 9, mid.y()), QPointF(mid.x() + 9, mid.y()))
            p.drawLine(QPointF(mid.x(), mid.y() - 9), QPointF(mid.x(), mid.y() + 9))
        if self.isChecked():
            p.setPen(QPen(QColor(theme.TEXT_BRIGHT), 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(box.adjusted(1.5, 1.5, -1.5, -1.5))
        font = p.font()
        font.setPixelSize(13)
        font.setWeight(font.Weight.ExtraBold)
        p.setFont(font)
        under = QRectF(0, self.SIDE + 12, self.width(), 22)
        text_w = p.fontMetrics().horizontalAdvance(self.words)
        logo = 18 if self.service else 0
        start = (self.width() - text_w - (logo + 6 if logo else 0)) / 2
        if logo:
            p.drawPixmap(QRectF(start, under.top() + 2, logo, logo), platform_logos.tile(self.service, logo), QRectF())
            start += logo + 6
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(start, under.top(), text_w + 2, under.height()), Qt.AlignmentFlag.AlignVCenter, self.words)
        p.end()


class YourPicture(CardDialog):
    """Your Picture: each linked sign-in's picture, then Upload. Remove goes back to the sloth."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(tr("Your Picture"), parent, width=520)
        _line_head(self, "person")
        state = account.state() or {}
        self.group = QButtonGroup(self)
        grid = QGridLayout()
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(10)
        picks = [(item["service"], item.get("picture")) for item in state.get("linked") or () if item.get("picture")]
        self.picks: list[_Pick] = []
        for n, (service, picture) in enumerate(picks):
            pick = _Pick(round_picture(picture, 72), tt(account.NAMES.get(service, service)), service)
            pick.setChecked(state.get("picture_from") == service)
            self.group.addButton(pick)
            self.picks.append(pick)
        self.upload = _Pick(None, tt("Upload||picture"))
        self.upload.setCheckable(False)
        self.upload.clicked.connect(self._upload)
        columns = 4 if len(picks) <= 3 else 3  # five sign-ins + Upload: two rows of three
        for n, widget in enumerate([*self.picks, self.upload]):
            grid.addWidget(widget, n // columns, n % columns, Qt.AlignmentFlag.AlignHCenter)
        self.body.addLayout(grid)
        self.chosen: str | None = None
        save = self.add_buttons("Save")
        save.clicked.disconnect()
        save.clicked.connect(self._save)
        remove = _danger("Remove||picture")
        remove.setStyleSheet(_tall_red())  # (Petal) as tall as Cancel and Save beside it
        remove.clicked.connect(self._remove)
        self.button_row.insertWidget(0, remove)
        self.button_row.insertStretch(1, 1)

    def _upload(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(self, tr("Upload a Picture"), "", tr("Pictures (*.png *.jpg *.jpeg *.webp)"))
        if not path:
            return
        fit = FitPicture(path, self)
        from sprigcast.app.modal import modal

        if modal(fit) and fit.saved is not None and _try(self, lambda: account.set_picture(fit.saved)):
            self.accept()

    def _save(self) -> None:
        pick = next((p for p in self.picks if p.isChecked()), None)
        if pick is None or _try(self, lambda: account.set_picture(pick.service)):
            self.accept()

    def _remove(self) -> None:
        if _try(self, lambda: account.set_picture(None)):
            self.accept()

    @staticmethod
    def ask(parent: QWidget | None) -> None:
        from sprigcast.app.modal import modal

        modal(YourPicture(parent))


class _Framer(QWidget):
    """The picture under a round window: drag to move it, zoom with the slider. Saves the square inside the round."""

    SIDE = 300

    def __init__(self, image: QImage, parent: QWidget | None = None):
        super().__init__(parent)
        self.image = image
        self.zoom = 1.0
        self.middle = QPointF(image.width() / 2, image.height() / 2)  # the picture's point at the round's middle
        self._drag: QPointF | None = None
        self.setFixedSize(self.SIDE, self.SIDE)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def _scale(self) -> float:
        return self.SIDE / min(self.image.width(), self.image.height()) * self.zoom

    def set_zoom(self, zoom: float) -> None:
        self.zoom = zoom
        self._keep_in()
        self.update()

    def _keep_in(self) -> None:
        half = self.SIDE / 2 / self._scale()
        x = min(max(self.middle.x(), half), self.image.width() - half)
        y = min(max(self.middle.y(), half), self.image.height() - half)
        self.middle = QPointF(x, y)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._drag = event.position()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is not None:
            moved = (event.position() - self._drag) / self._scale()
            self.middle -= moved
            self._drag = event.position()
            self._keep_in()
            self.update()

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def _source(self) -> QRectF:
        half = self.SIDE / 2 / self._scale()
        return QRectF(self.middle.x() - half, self.middle.y() - half, 2 * half, 2 * half)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 12, 12)
        p.setClipPath(clip)
        p.drawImage(QRectF(self.rect()), self.image, self._source())
        p.fillRect(self.rect(), QColor(0, 0, 0, 110))  # outside the round, dimmed
        inside = QPainterPath()
        inside.addEllipse(QRectF(6, 6, self.SIDE - 12, self.SIDE - 12))
        p.setClipPath(inside)
        p.drawImage(QRectF(self.rect()), self.image, self._source())
        p.setClipping(False)
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.drawEllipse(QRectF(6, 6, self.SIDE - 12, self.SIDE - 12))
        p.end()

    def square(self, side: int = 512) -> QImage:
        """What's inside the round, as a square picture (shown round), re-drawn so nothing of the file's own data
        (where it was taken, the camera) goes with it."""
        out = QImage(side, side, QImage.Format.Format_ARGB32)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(0, 0, side, side), self.image, self._source())
        p.end()
        return out


class FitPicture(CardDialog):
    """Fit Your Picture (after Upload): drag to move, Zoom; Back returns to Your Picture. `saved`: the PNG file."""

    def __init__(self, path: str, parent: QWidget | None = None):
        super().__init__(tr("Fit Your Picture"), parent, width=420)
        _line_head(self, "person")
        self.saved: str | None = None
        image = QImage(path)
        if image.isNull():
            image = QImage(8, 8, QImage.Format.Format_ARGB32)
            image.fill(QColor(SLOTH_FILL))
        self.framer = _Framer(image)
        self.body.addWidget(self.framer, 0, Qt.AlignmentFlag.AlignHCenter)
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(_words(tt("Zoom"), 14, 800))
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(100, 400)
        self.zoom.setValue(100)
        self.zoom.valueChanged.connect(lambda v: self.framer.set_zoom(v / 100))
        row.addWidget(self.zoom, 1)
        self.body.addSpacing(8)
        self.body.addLayout(row)
        save = self.add_buttons("Save", "Back")
        save.clicked.disconnect()
        save.clicked.connect(self._save)

    def _save(self) -> None:
        import tempfile

        folder = Path(tempfile.gettempdir())
        path = folder / f"sprigcast-picture-{int(time.time())}.png"
        if self.framer.square(256).save(str(path), "PNG"):  # (accounts: square, 256 px at most, under 100 KB)
            self.saved = str(path)
            self.accept()


class RestoreBackup(CardDialog):
    """Restore a Backup: the last three, newest picked, each with its blooms and plugins. The client keeps this PC's
    setup as a copy first (Root); the backup is read at the next start, so SprigCast offers to restart. Not while
    live or recording."""

    def __init__(self, parent: QWidget | None = None, busy: bool = False):
        super().__init__(tr("Restore a Backup"), parent, width=520)
        _line_head(self, "refresh")
        self.kept = ""
        self.group = QButtonGroup(self)
        self.backups = account.backups()[:3]
        for n, backup in enumerate(self.backups):
            choice = QRadioButton(when_words(backup["at"]))
            choice.setStyleSheet(f"QRadioButton {{ color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800; }}")
            choice.setChecked(n == 0)
            self.group.addButton(choice, n)
            box = QVBoxLayout()
            box.setSpacing(2)
            box.addWidget(choice)
            held = (tt("{garden} · {blooms} blooms · {plugins} plugins", garden=backup["garden"],
                       blooms=backup.get("blooms", 0), plugins=backup.get("plugins", 0)) if backup.get("garden")
                    else tt("All gardens · {blooms} blooms · {plugins} plugins", blooms=backup.get("blooms", 0),
                            plugins=backup.get("plugins", 0)))
            counts = _words(held, 13, 700, theme.MUTED)
            counts.setContentsMargins(28, 0, 0, 0)
            box.addWidget(counts)
            self.body.addLayout(box)
            if n < len(self.backups) - 1:
                rule = QFrame()
                rule.setFixedHeight(1)
                rule.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
                self.body.addWidget(rule)
        if not self.backups:
            self.body.addWidget(_words(tr("No backups yet."), 14, 700, theme.MUTED))
        note = QFrame()
        note.setObjectName("restoreNote")
        note.setStyleSheet(f"#restoreNote {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                           " border-radius: 10px; }")
        note_row = QHBoxLayout(note)
        note_row.setContentsMargins(12, 10, 12, 10)
        note_row.setSpacing(10)
        info = QLabel()
        info.setPixmap(icons.icon("info", theme.WARN, 18).pixmap(18, 18))  # (Petal) the amber info mark
        info.setStyleSheet("background: transparent;")
        note_row.addWidget(info, 0, Qt.AlignmentFlag.AlignTop)
        said = _words(tr("This PC's setup is saved as a file first. Other gardens stay as they are."), 13, 700,
                      theme.TEXT_BRIGHT)
        said.setWordWrap(True)
        note_row.addWidget(said, 1)
        self.body.addSpacing(6)
        self.body.addWidget(note)
        self.restore_button = self.add_buttons("Restore")
        self.restore_button.clicked.disconnect()
        self.restore_button.clicked.connect(self._restore)
        self.restore_button.setEnabled(bool(self.backups) and not busy)
        if busy:
            self.restore_button.setToolTip(tr("Stop streaming and recording first."))

    def _restore(self) -> None:
        if not self.backups:
            return
        backup = self.backups[max(0, self.group.checkedId())]
        kept: list[str] = []
        if _try(self, lambda: kept.append(account.restore(backup["id"]))):
            self.kept = kept[0] if kept else ""
            self.accept()

    @staticmethod
    def ask(parent: QWidget | None, busy: bool = False) -> bool:
        """True once a backup is in place; SprigCast then restarts (asked) to read it."""
        from sprigcast.app import message as msgbox
        from sprigcast.app.modal import modal

        pick = RestoreBackup(parent, busy)
        if not modal(pick):
            return False
        log.info("account: restored; this PC's setup from before is kept in %s", pick.kept)
        main = parent
        while main is not None and not hasattr(main, "restart_app"):
            main = main.parentWidget()
        if main is not None and msgbox.question(parent, tr("Restore a Backup"),
                                                tr("Restored. Restart SprigCast now to use it?")) == msgbox.Button.Yes:
            main.restart_app()
        return True


class DeleteAccount(CardDialog):
    """Delete Your Account?: Cancel is the default button."""

    def __init__(self, parent: QWidget | None = None, wait: bool = False):
        super().__init__(tr("Delete Your Account?"), parent, width=500)
        _line_head(self, "trash")
        self.wait = wait  # (Petal 3b) signed in over 15 minutes ago: deleted in 24 hours, unless they sign in first
        first = _words(tr("Your picture, sign-ins and backups are deleted in 24 hours. You can stop it until then.")
                       if wait else tr("Your picture, sign-ins and backups are deleted for good."), 15, 800)
        first.setWordWrap(True)  # (Poppy) no room for it on one line in Spanish or French
        self.body.addWidget(first)
        self.body.addWidget(_words(tr("SprigCast on this PC stays as it is."), 13, 700, theme.MUTED))
        delete = self.add_buttons("Delete")
        delete.setStyleSheet(_tall_red())
        delete.setDefault(False)
        delete.setAutoDefault(False)
        delete.clicked.disconnect()
        delete.clicked.connect(self._delete)
        cancel = self.button_row.itemAt(1).widget()
        cancel.setAutoDefault(True)
        cancel.setDefault(True)
        cancel.setProperty("enterPresses", True)  # (card.EnterRule: Enter presses it)
        cancel.setFocus()
        self.delete_button, self.cancel_button = delete, cancel
        self.first = first
        self.now_link = _link_words("Sign In to Delete Now", self._sign_in_first)
        self.button_row.insertWidget(0, self.now_link)
        self.button_row.insertStretch(1, 1)
        self.now_link.setVisible(wait)
        self._fit_foot()

    def _fit_foot(self) -> None:
        """(Petal) the 24-hour foot grows the pop-up up to 520 wide for longer words (French): the link and the
        buttons are never cut or squeezed."""
        for widget in (self.now_link, self.cancel_button, self.delete_button):
            widget.ensurePolished()
            widget.setMinimumWidth(widget.sizeHint().width())
        if not self.now_link.isVisibleTo(self):
            return
        self.button_row.invalidate()
        need = self.button_row.minimumSize().width() + 8  # (the bar sits 4 px in from the card on each side)
        wide = min(max(self._card.width(), need), DELETE_MOST_WIDE - 40)
        if wide > self._card.width():
            self._card.setFixedWidth(wide)
            log.info("account: Delete's foot needs %d px: the pop-up grew to %d", need, wide + 40)

    def showEvent(self, event) -> None:  # noqa: N802 (the buttons' real sizes are known once shown)
        super().showEvent(event)
        self._fit_foot()

    def _to_wait(self) -> None:
        """The service says the sign-in here is too old: the same pop-up, in its 24-hour words."""
        self.wait = True
        self.first.setText(tr("Your picture, sign-ins and backups are deleted in 24 hours. You can stop it until then."))
        self.now_link.show()
        self._fit_foot()

    def _delete(self) -> None:
        try:
            when = account.delete_account(wait=self.wait)
        except account.SignInAgain as again:
            if again.can_wait:
                log.info("account: the sign-in here is over 15 minutes old: Delete waits 24 hours")
                self._to_wait()
            else:
                _say(self, again)
            return
        except Exception as exc:  # noqa: BLE001
            _say(self, exc)
            return
        log.info("account: delete %s", "starts in 24 hours" if when else "done at once")
        self.accept()

    def _sign_in_first(self) -> None:
        log.info("account: Sign In to Delete Now was pressed")
        if sign_in(self) and account.fresh_sign_in():
            self.wait = False
            self._delete()

    @staticmethod
    def ask(parent: QWidget | None) -> bool:
        """(Petal 3b) by the sign-in's age and two-step: two-step on = the code, deleted at once; signed in under 15
        minutes ago = one question, deleted at once; older = deleted in 24 hours (Sign In to Delete Now in the foot)."""
        from sprigcast.app.modal import modal

        if (account.state() or {}).get("two_step"):
            return ask_code(parent, "Delete Your Account?", "Delete", account.delete_account, danger=True)
        return bool(modal(DeleteAccount(parent, wait=not account.fresh_sign_in())))


# Two-step sign-in and recovery (ACCOUNT-SPEC part 2, user OK 2026-12-30 21:04Z) ---------------------------------

class CodeBoxes(QWidget):
    """Six one-digit boxes, a gap after the third. Typing moves on, Backspace goes back, a paste fills all six.
    `filled` with the six digits once the last is typed."""

    filled = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addStretch(1)
        self.boxes: list[QLineEdit] = []
        for n in range(6):
            if n == 3:
                row.addSpacing(10)
            box = _DigitBox(self, n)
            self.boxes.append(box)
            row.addWidget(box)
        row.addStretch(1)
        self.set_wrong(False)

    def code(self) -> str:
        return "".join(box.text() for box in self.boxes)

    def put(self, text: str, start: int = 0) -> None:
        digits = [c for c in text if c.isdigit()]
        for box, digit in zip(self.boxes[start:], digits):
            box.setText(digit)
        last = min(5, start + len(digits))
        self.boxes[last].setFocus()
        if len(self.code()) == 6:
            self.filled.emit(self.code())

    def clear(self) -> None:
        for box in self.boxes:
            box.clear()
        self.boxes[0].setFocus()

    def set_wrong(self, wrong: bool) -> None:
        edge = theme.BAD if wrong else theme.EDGE_STRONG
        for box in self.boxes:
            box.setStyleSheet(f"QLineEdit {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; font-size: 24px;"
                              f" font-weight: 900; border: 1.5px solid {edge}; border-radius: 10px; }}"
                              f"QLineEdit:focus {{ border: 2px solid {theme.BAD if wrong else theme.TEXT_BRIGHT}; }}")


class _DigitBox(QLineEdit):
    def __init__(self, boxes: CodeBoxes, n: int):
        super().__init__()
        self._boxes, self._n = boxes, n
        self.setFixedSize(46, 56)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMaxLength(1)
        self.setAccessibleName(tr("Digit {n} of 6", n=n + 1))
        self.textEdited.connect(self._typed)

    def _typed(self, text: str) -> None:
        if text and not text.isdigit():
            self.clear()
            return
        if text:
            self._boxes.set_wrong(False)
            if self._n < 5:
                self._boxes.boxes[self._n + 1].setFocus()
            elif len(self._boxes.code()) == 6:
                self._boxes.filled.emit(self._boxes.code())

    def insertFromMimeData(self, source) -> None:  # noqa: N802 (a paste in any box fills them all)
        self._boxes.put(source.text(), 0)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.matches(event.StandardKey.Paste) if hasattr(event, "StandardKey") else False:
            from PySide6.QtGui import QGuiApplication

            self._boxes.put(QGuiApplication.clipboard().text(), 0)
            return
        from PySide6.QtGui import QKeySequence

        if event.matches(QKeySequence.StandardKey.Paste):
            from PySide6.QtGui import QGuiApplication

            self._boxes.put(QGuiApplication.clipboard().text(), 0)
            return
        if event.key() == Qt.Key.Key_Backspace and not self.text() and self._n > 0:
            back = self._boxes.boxes[self._n - 1]
            back.clear()
            back.setFocus()
            return
        super().keyPressEvent(event)


def _link_colour() -> str:
    """(Petal) the blue of words that do something: deeper in Light, where the pale one was hard to read."""
    return "#2f6fc4" if theme.mode_of(theme.theme_in_use) == "light" else "#6fa8ff"


def _blue(link: QPushButton) -> QPushButton:
    link.setStyleSheet(link.styleSheet().replace(theme.ACCENT, _link_colour()))
    return link


def _link_words(text: str, run: Callable[[], None]) -> QPushButton:
    from sprigcast.app.chat_connect import link_button

    link = _blue(link_button(tt(text)))
    link.clicked.connect(lambda _=False: run())
    return link


class CodePopup(CardDialog):
    """One pop-up for every code (sign in, turn two-step off, Unlink, Delete Account, New Codes): the title and the
    button name the action. Six digits typed send it by themselves, except on a red action. `check(code)` says if
    it worked: wrong, the boxes ring red and "That code didn't work." shows under them. Use a Recovery Code swaps the
    boxes for one text box."""

    def __init__(self, title: str, action: str, check: Callable[[str], bool], parent: QWidget | None = None,
                 danger: bool = False, recovery: bool = True):
        super().__init__(tr(title), parent, width=520)
        _line_head(self, "shield")
        self.check, self.danger = check, danger
        self.code: str | None = None
        self.prompt = _words(tr("Code from your authenticator app"), 14, 700, theme.MUTED)
        self.prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body.addWidget(self.prompt)
        self.body.addSpacing(6)
        self.boxes = CodeBoxes()
        self.body.addWidget(self.boxes)
        self.long_box = QLineEdit()
        self.long_box.setPlaceholderText("XXXX-XXXX-XXXX-XXXX")
        self.long_box.setMaxLength(19)
        self.long_box.hide()
        self.body.addWidget(self.long_box)
        self.wrong = _words(tr("That code didn't work."), 13, 800, theme.BAD)
        self.wrong.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wrong.hide()
        self.body.addWidget(self.wrong)
        go = self.add_buttons(action)
        go.clicked.disconnect()
        go.clicked.connect(self._send)
        if danger:
            go.setStyleSheet(_tall_red())  # (Petal) as tall as Cancel beside it
            go.setDefault(False)
        self.go = go
        if recovery:
            # (Poppy) "Use a Recovery Code" doesn't fit beside two buttons in Spanish or French
            self.button_row.insertWidget(0, _link_words("Use a Recovery Code", self._use_recovery))
            self.button_row.insertStretch(1, 1)
        if not danger:
            self.boxes.filled.connect(lambda _code: self._send())
        QTimer.singleShot(0, self, lambda: self.boxes.boxes[0].setFocus())

    def _use_recovery(self) -> None:
        self.boxes.hide()
        self.long_box.show()
        self.prompt.setText(tt("Recovery Code"))
        self.long_box.setFocus()
        sender = self.sender()
        if sender is not None:
            sender.hide()

    def _send(self) -> None:
        code = self.long_box.text().strip().upper() if self.long_box.isVisible() else self.boxes.code()
        if (len(code) != 6 and not self.long_box.isVisible()) or not code:
            return
        ok = False
        try:
            ok = bool(self.check(code))
        except account.WrongCode:
            ok = False
        self.wrong.setVisible(not ok)
        self.boxes.set_wrong(not ok)
        if ok:
            self.code = code
            self.accept()
        elif self.boxes.isVisible():
            self.boxes.clear()


def ask_code(parent: QWidget | None, title: str, action: str, run: Callable[[str], object],
             danger: bool = False) -> bool:
    """A code pop-up whose code goes to `run`; WrongCode keeps it open with its red line."""
    from sprigcast.app.modal import modal

    def check(code: str) -> bool:
        run(code)
        return True

    return bool(modal(CodePopup(title, action, check, parent, danger)))


class RecoveryCodes(CardDialog):
    """Your Recovery Codes: shown once, two columns, Copy and Save As File. No Cancel and no x: only I Saved Them."""

    def __init__(self, codes: list[str], parent: QWidget | None = None):
        super().__init__(tr("Your Recovery Codes"), parent, width=560)
        _line_head(self, "shield")
        self.codes = list(codes)
        panel = QFrame()
        panel.setObjectName("codesPanel")
        panel.setStyleSheet(f"#codesPanel {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                            " border-radius: 12px; }")
        grid = QGridLayout(panel)
        grid.setContentsMargins(20, 14, 20, 14)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(10)
        half = (len(codes) + 1) // 2
        for n, code in enumerate(codes):
            label = QLabel(code)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-family: 'DejaVu Sans Mono', Consolas, Menlo, monospace;"
                                " font-size: 15px; font-weight: 700; background: transparent;")
            grid.addWidget(label, n % half, n // half)
        self.body.addWidget(panel)
        note = QHBoxLayout()
        note.addStretch(1)
        mark = QLabel()
        mark.setPixmap(icons.icon("info", theme.WARN, 18).pixmap(18, 18))
        mark.setStyleSheet("background: transparent;")
        note.addWidget(mark)
        note.addWidget(_words(tr("Shown once. Each code works one time."), 14, 700, theme.TEXT_BRIGHT))
        note.addStretch(1)
        self.body.addSpacing(6)
        self.body.addLayout(note)
        tools = QHBoxLayout()
        tools.addStretch(1)
        copy = _pill("Copy")
        copy.setIcon(icons.icon("copy", theme.TEXT, 16))
        copy.clicked.connect(self._copy)
        save = _pill("Save As File")
        save.setIcon(icons.icon("folder", theme.TEXT, 16))
        save.clicked.connect(self._save)
        tools.addWidget(copy)
        tools.addWidget(save)
        tools.addStretch(1)
        self.body.addLayout(tools)
        self.add_buttons("I Saved Them", None)

    def reject(self) -> None:  # (Escape) only I Saved Them closes it
        return

    def _copy(self) -> None:
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.clipboard().setText("\n".join(self.codes))

    def _save(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getSaveFileName(self, tr("Save As File"), "SprigCast recovery codes.txt", "Text (*.txt)")
        if path:
            Path(path).write_text("SprigCast recovery codes\n\n" + "\n".join(self.codes) + "\n", encoding="utf-8")


class TurnOnTwoStep(CardDialog):
    """Turn On Two-Step Sign-In: the QR code on white (both themes), the key as text with Copy, then the six boxes.
    It turns on after the right code; the recovery codes come next."""

    def __init__(self, setup: dict, parent: QWidget | None = None):
        super().__init__(tr("Turn On Two-Step Sign-In"), parent, width=480)
        _line_head(self, "shield")
        self.codes: list[str] = []
        line = _words(tr("Scan this with your authenticator app."), 14, 700, theme.MUTED)
        line.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body.addWidget(line)
        from sprigcast.app.phone_camera import qr_picture

        qr = QLabel()
        qr.setPixmap(qr_picture(str(setup.get("otpauth") or ""), 200))
        qr.setStyleSheet("background: #ffffff; border-radius: 12px; padding: 8px;")
        self.body.addWidget(qr, 0, Qt.AlignmentFlag.AlignHCenter)
        key_row = QHBoxLayout()
        key_row.addStretch(1)
        secret = str(setup.get("secret") or "")
        spaced = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
        self.key = QLineEdit(spaced)
        self.key.setReadOnly(True)
        self.key.setCursorPosition(0)
        # (Bramble's picture check: the key's first letters were cut) the box is as wide as the whole key
        self.key.setMinimumWidth(max(220, self.key.fontMetrics().horizontalAdvance(spaced) + 34))
        key_row.addWidget(self.key)
        copy = _pill("Copy")
        copy.clicked.connect(lambda: _clip(secret))
        key_row.addWidget(copy)
        key_row.addStretch(1)
        self.body.addLayout(key_row)
        self.body.addSpacing(6)
        self.boxes = CodeBoxes()
        self.body.addWidget(self.boxes)
        self.wrong = _words(tr("That code didn't work."), 13, 800, theme.BAD)
        self.wrong.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wrong.hide()
        self.body.addWidget(self.wrong)
        on = self.add_buttons("Turn On")
        on.clicked.disconnect()
        on.clicked.connect(self._send)
        self.boxes.filled.connect(lambda _c: self._send())

    def _send(self) -> None:
        code = self.boxes.code()
        if len(code) != 6 or self.codes:  # filling the boxes and Turn On both send: only the first one counts
            return
        try:
            self.codes = account.two_step_confirm(code)
        except account.WrongCode:
            self.wrong.show()
            self.boxes.set_wrong(True)
            self.boxes.clear()
            return
        except Exception as exc:  # noqa: BLE001
            log.warning("account: two-step didn't turn on: %s", exc)
            _say(self, exc)
            return
        self.accept()


def _clip(text: str) -> None:
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.clipboard().setText(text)


def link_service(service: str, parent: QWidget | None) -> bool:
    """Link: that platform's own sign-in first when SprigCast keeps none (Discord too), then the two-step code when
    two-step is on (linking is a careful action). (User's build 14 try, 2026-12-31: Discord's Link only said "Check
    your connection".)"""
    try:
        _with_sign_in(service, parent, lambda: account.link(service))
    except _Stopped:
        return False
    except account.CodeNeeded as exc:
        if (account.state() or {}).get("two_step"):
            log.info("account: asking for the two-step code to link %s", service)
            return ask_code(parent, tt("Link {name}?", name=account.NAMES[service]), "Link||account",
                            lambda code: account.link(service, code))
        _say(parent, exc)  # two-step off: a careful action wants a sign-in in the last 15 minutes
        return False
    except Exception as exc:  # noqa: BLE001
        _say(parent, exc)
        return False
    return True


def turn_on_two_step(parent: QWidget | None) -> bool:
    from sprigcast.app.modal import modal

    if (account.state() or {}).get("two_step"):
        return True  # already on (the page caught up): nothing to set up again
    setup: dict = {}
    if not _try(parent, lambda: setup.update(account.two_step_setup() or {})):
        return False
    step = TurnOnTwoStep(setup, parent)
    if not modal(step):
        return False
    modal(RecoveryCodes(step.codes, parent))
    return True


def turn_off_two_step(parent: QWidget | None) -> bool:
    return ask_code(parent, "Turn Off Two-Step Sign-In?", "Turn Off", account.two_step_off, danger=True)


def new_codes(parent: QWidget | None) -> bool:
    from sprigcast.app.modal import modal

    state = account.state() or {}
    got: list[str] = []
    if state.get("two_step"):
        if not ask_code(parent, "New Recovery Codes", "New Codes||button", lambda code: got.extend(account.new_recovery_codes(code))):
            return False
    elif not _try(parent, lambda: got.extend(account.new_recovery_codes())):
        return False
    modal(RecoveryCodes(got, parent))
    return True


class MakeAccount(CardDialog):
    """Make an Account?: the sign-in used opens no account yet, so nobody makes a second one by accident. I Have One
    goes back to Sign In (`back`)."""

    def __init__(self, missing: account.NoAccount, parent: QWidget | None = None):
        super().__init__(tr("Make an Account?"), parent, width=520)
        _line_head(self, "person")
        self.back = False
        row = QHBoxLayout()
        row.setSpacing(16)
        mark = QLabel()
        mark.setPixmap(round_picture(missing.picture, 64))
        mark.setFixedSize(64, 64)
        mark.setStyleSheet("background: transparent;")
        row.addWidget(mark)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addStretch(1)
        words.addWidget(_words(missing.name or tt(account.NAMES.get(missing.service, "")), 17, 900))
        new = QHBoxLayout()
        new.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(platform_logos.tile(missing.service, 20))
        logo.setStyleSheet("background: transparent;")
        new.addWidget(logo)
        new.addWidget(_words(tt("New to SprigCast"), 14, 700, theme.MUTED))
        new.addStretch(1)
        words.addLayout(new)
        words.addStretch(1)
        row.addLayout(words, 1)
        self.body.addLayout(row)
        self.body.addSpacing(6)
        age = _words(tr("You must be 13 or older to make an account."), 14, 700, theme.TEXT_BRIGHT)
        age.setWordWrap(True)
        self.body.addWidget(age)
        self.add_buttons("Make Account")
        self.button_row.insertWidget(0, _link_words("I Have One", self._have_one))
        self.button_row.insertStretch(1, 1)

    def _have_one(self) -> None:
        self.back = True
        self.reject()


class RecoverAccount(CardDialog):
    """Can't Sign In? 1: a recovery code. Back returns to Sign In; Next goes on to link any sign-in."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(tr("Recover Your Account"), parent, width=480)
        _line_head(self, "shield")

        self.code_box = QLineEdit()
        self.code_box.setPlaceholderText("XXXX-XXXX-XXXX-XXXX")
        self.code_box.setMaxLength(19)
        self.code_box.setMinimumWidth(230)
        row = QHBoxLayout()
        row.addWidget(_words(tt("Recovery Code"), 14, 800))
        row.addStretch(1)
        row.addWidget(self.code_box)
        self.body.addLayout(row)
        nxt = self.add_buttons("Next", "Back")
        nxt.setEnabled(False)
        self.code_box.textChanged.connect(lambda t: nxt.setEnabled(len(t.replace("-", "").strip()) >= 16))

    def code(self) -> str:
        return self.code_box.text().strip().upper()


class LinkNewSignIn(CardDialog):
    """Can't Sign In? 2: any sign-in, which then opens the account and is linked to it."""

    def __init__(self, parent: QWidget | None = None, state: dict | None = None):
        super().__init__(tr("Link a New Sign-In"), parent, width=SIGN_IN_WIDE + 60)
        _line_head(self, "link")
        self.picked: str | None = None
        if state:
            who = QHBoxLayout()
            who.addStretch(1)
            mark = QLabel()
            mark.setPixmap(picture_of(state, 44))
            mark.setStyleSheet("background: transparent;")
            who.addWidget(mark)
            who.addSpacing(10)
            who.addWidget(_words(str(state.get("name") or ""), 16, 900))
            who.addStretch(1)
            self.body.addLayout(who)
        for service in account.SERVICES:
            b = _matte(service)
            b.clicked.connect(lambda _=False, s=service: self._pick(s))
            self.body.addWidget(b)
        self.add_buttons("Cancel", None, close=True).clicked.connect(self.reject)

    def _pick(self, service: str) -> None:
        self.picked = service
        self.accept()


def cant_sign_in(parent: QWidget | None) -> bool:
    """Recovery code, then any sign-in. True once signed in."""
    from sprigcast.app.modal import modal

    first = RecoverAccount(parent)
    if not modal(first):
        return False
    pick = LinkNewSignIn(parent)
    if not modal(pick) or pick.picked is None:
        return False
    code = first.code()
    service = pick.picked
    return _try(parent, lambda: _with_sign_in(service, parent, lambda: account.recover(code, service)))
