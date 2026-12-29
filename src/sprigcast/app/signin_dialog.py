"""The one Sign In pop-up for Twitch, YouTube, Kick, TikTok and Discord (Petal CHAT-SETUP-SPEC, user OK 2026-12-29).

Sign In opens the browser at the platform's own approve page; the pop-up shows a small ring and "Approve It in Your
Browser", then closes by itself (user 2026-12-29: "go straight to authorize, to save a step"). Use a Code, on Twitch
only, shows a code to type on another device. A failure is a plain sentence and Try Again; the technical words go to
the log, which Send Report carries.

Threads: the window, the browser and the sign-in's settings stay on the UI thread. Only the waiting and
the web calls run on a worker, and that worker gets plain Python objects (the flow, a cancel Event and a
Job to put its answer in), never this window. A worker holding the window could drop the last reference
to it and free Qt objects off the UI thread, which crashes Windows with heap corruption (2026-11-16).
"""

from __future__ import annotations

import html
import logging
import re
import sys
import threading

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr, tt
from sprigcast.output import oauth_loopback, service_signin, twitch_auth
from sprigcast.output.oauth_loopback import Cancelled, SignInError
from sprigcast.output.stream import SERVICES

log = logging.getLogger(__name__)

# What one sign-in really turns on: only these get a tick.
GIVES = {"twitch": ("Streaming", "Chat", "Alerts"), "youtube": ("Streaming", "Chat", "Alerts"),
         "kick": ("Streaming", "Chat", "Alerts")}


WIDE = 430
# up to four buttons in the foot of a small pop-up: a little smaller than a big window's
FOOT_SHAPE = "QPushButton { border-radius: 17px; padding: 7px 18px; font-size: 14px; font-weight: 800; min-height: 18px; }"


class Job:
    """The worker's answer, handed back to the UI thread: fetched, or what went wrong."""

    def __init__(self) -> None:
        self.fetched: service_signin.Fetched | None = None
        self.error: str | None = None  # a sentence for the person
        self.not_saved = False  # signed in, but this PC wouldn't store it


class TwitchCode:
    """Twitch's sign-in by code, run like service_signin.Flow: the worker asks for the code (`code`, picked up by the
    window), then waits until it's approved and reads the stream key. No Qt objects."""

    url = ""  # not known until Twitch answers

    def __init__(self) -> None:
        self.code: twitch_auth.DeviceCode | None = None

    def finish(self, cancelled: threading.Event) -> service_signin.Fetched:
        code = twitch_auth.start_device_flow()
        self.code = code
        while True:
            if cancelled.wait(code.interval):
                raise Cancelled("Sign-in canceled.")
            try:
                account = twitch_auth.poll_device_flow(code)
                break
            except twitch_auth.Pending:
                continue
        try:
            key = twitch_auth.fetch_stream_key()
        except Exception as exc:  # noqa: BLE001 - signed in all the same: the key is read again at Go Live
            log.warning("sign-in: twitch signed in, but its stream key couldn't be read: %s", exc)
            key = ""
        return service_signin.Fetched(account=account["login"], key=key)


def _begin(service: str, by_code: bool = False):
    """The flow for a platform. On the UI thread."""
    if service != "twitch":
        return service_signin.begin(service)
    if by_code or not twitch_auth.browser_ready():
        return TwitchCode()
    return service_signin.begin("twitch")


def _store_refused(exc: BaseException) -> bool:
    """The password store said no (Windows' CredWrite, a locked keyring), not the platform."""
    if isinstance(exc, (oauth_loopback.NotSaved, twitch_auth.NotSaved)):
        return True
    if isinstance(exc, (SignInError, twitch_auth.TwitchAuthError)):
        return False
    kind = type(exc)
    return kind.__module__.split(".")[0] in ("keyring", "pywintypes", "win32ctypes") or "Cred" in str(exc)


def _work(finish, cancel: threading.Event, job: Job) -> None:
    """Runs on the worker. Only plain objects come in: no window, no Qt."""
    try:
        job.fetched = finish(cancel)
    except Cancelled:
        pass
    except Exception as exc:  # noqa: BLE001
        job.not_saved = _store_refused(exc)
        if isinstance(exc, (SignInError, twitch_auth.TwitchAuthError)):
            job.error = str(exc)
        else:  # never a raw error on screen: its words are in the log
            job.error = "Something went wrong."
        log.warning("sign-in: didn't finish: %s: %s", type(exc).__name__, getattr(exc, "detail", "") or exc)


def open_in_browser(url: str) -> bool:
    """Open the sign-in page. On the UI thread: Windows' ShellExecute wants a thread set up for COM (Mac and Linux
    hand it to a separate program: core/open_url.py)."""
    from sprigcast.core.open_url import open_url

    return open_url(url)


class Ring(QWidget):
    """A small turning ring: something is being waited for. It turns only while it shows."""

    def __init__(self, size: int = 24, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._turn = 0
        self._timer = QTimer(self, interval=60)
        self._timer.timeout.connect(self._step)

    def _step(self) -> None:
        self._turn = (self._turn + 24) % 360
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        p.setPen(QPen(QColor(theme.PANE_LINE), 3))
        p.drawEllipse(box)
        p.setPen(QPen(QColor(theme.ACCENT), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(box, (90 - self._turn) * 16, -90 * 16)


def tick(size: int = 14, colour: str = "", ratio: float = 2.0) -> QPixmap:
    """The drawings' ✓."""
    pix = QPixmap(round(size * ratio), round(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 24, size / 24)
    p.setPen(QPen(QColor(colour or theme.ACCENT), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.drawPolyline([QPointF(5, 12.5), QPointF(9.5, 17), QPointF(19, 7.5)])
    p.end()
    return pix


def _words(text: str, size: int, colour: str, weight: int = 800) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"color: {colour}; font-size: {size}px; font-weight: {weight}; background: transparent;")
    return label


class SignInDialog(CardDialog):
    """exec(); on success `fetched` holds the account, key and server.

    ``begin`` makes the flow (service_signin.begin); ``open_url`` opens the browser (both on the UI thread).
    ``gives``: what this sign-in turns on, when it isn't the platform's usual (GIVES)."""

    def __init__(self, service: str, parent: QWidget | None = None, begin=None, open_url=None, label: str = "",
                 gives: tuple[str, ...] | None = None):
        label = label or SERVICES[service].label
        super().__init__(tr("Sign In to {label}", label=label), parent, width=WIDE + 40)
        self.service, self.label = service, label
        self.fetched: service_signin.Fetched | None = None
        self._begin, self._open_url = begin, open_url or open_in_browser
        self._flow = None
        self._url = ""
        self._by_code = False
        self._again = False  # start over once the old worker has let go of its port
        self._cancel = threading.Event()
        self._job = Job()
        self._thread: threading.Thread | None = None
        self._error: str | None = None
        self.flat_shell()
        if platform_logos.has_logo(service):
            mark = QLabel()
            mark.setPixmap(platform_logos.tile(service, 28))
            mark.setStyleSheet("background: transparent;")
            self._head.layout().insertWidget(0, mark)
        gives = (GIVES.get(service, ()) if begin is None else ()) if gives is None else gives
        self.pages = QStackedWidget()
        self.pages.setStyleSheet("background: transparent;")
        self.body.addWidget(self.pages)
        self._waiting_page(gives)
        self._code_page()
        self._failed_page()
        self._foot()
        self._timer = QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._check)
        if service == "kick" and begin is None:
            self._ask_kick_for_chat()
        self._start()

    # What it shows ------------------------------------------------------------------------------------------

    def _page(self, spacing: int = 14) -> QVBoxLayout:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 6, 0, 6)
        box.setSpacing(spacing)
        self.pages.addWidget(page)
        return box

    def _waiting_page(self, gives) -> None:
        box = self._page(18)
        if gives:
            ticks = QHBoxLayout()
            ticks.setSpacing(6)
            ticks.addStretch(1)
            for n, word in enumerate(gives):
                if n:
                    ticks.addSpacing(12)
                mark = QLabel()
                mark.setPixmap(tick(14))
                mark.setStyleSheet("background: transparent;")
                ticks.addWidget(mark)
                ticks.addWidget(_words(tt(word), 13, theme.TEXT_BRIGHT))
            ticks.addStretch(1)
            box.addLayout(ticks)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addStretch(1)
        self.ring = Ring()
        row.addWidget(self.ring)
        self.message = _words("", 15, theme.TEXT_BRIGHT)
        row.addWidget(self.message)
        row.addStretch(1)
        box.addLayout(row)

    def _code_page(self) -> None:
        box = self._page()
        self.where = _words("twitch.tv/activate", 14, theme.TEXT_BRIGHT)
        self.where.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.where.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self.where)
        self.code = QLabel("")
        font = QFont(self.font())
        font.setPixelSize(25)
        font.setWeight(QFont.Weight.Black)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 6)
        self.code.setFont(font)
        self.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.code.setFixedHeight(58)
        self.code.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: {theme.BG}; border: 1px solid"
                                f" {theme.PANE_LINE}; border-radius: 12px;")
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(self.code)

    def _failed_page(self) -> None:
        box = self._page()
        row = QHBoxLayout()
        row.setSpacing(12)
        mark = QLabel()
        mark.setPixmap(icons.icon("info", theme.WARN, 22).pixmap(22, 22))
        mark.setStyleSheet("background: transparent;")
        row.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(3)
        words.addStretch(1)
        self.problem = _words("", 15, theme.TEXT_BRIGHT)
        self.problem.setWordWrap(True)
        self.why = _words("", 13, theme.MUTED, 700)
        self.why.setWordWrap(True)
        self.why.linkActivated.connect(self._open_url)
        words.addWidget(self.problem)
        words.addWidget(self.why)
        words.addStretch(1)
        row.addLayout(words, 1)
        box.addLayout(row)

    def _foot(self) -> None:
        self.again_button = self.add_buttons("Try Again")
        self.again_button.clicked.disconnect()
        self.again_button.clicked.connect(self._try_again)
        self.cancel_button = self.button_row.itemAt(1).widget()
        for button in (self.again_button, self.cancel_button):
            button.setStyleSheet(button.styleSheet() + FOOT_SHAPE)
        self.report_button = self._plain("Send Report", self._send_report)
        self.use_code_button = self._plain("Use a Code", self._use_code)
        self.copy_button = self._plain("Copy Code", lambda: QGuiApplication.clipboard().setText(self.code.text()))
        self.open_button = self._plain("Open Again", self._open_again)
        for n, button in enumerate((self.report_button, self.use_code_button, self.copy_button, self.open_button)):
            self.button_row.insertWidget(1 + n, button)

    def _plain(self, words: str, run) -> QPushButton:
        button = QPushButton(tt(words))
        button.setStyleSheet(theme.button_style(17, "7px 18px") + FOOT_SHAPE)
        button.setAutoDefault(False)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _=False: run())
        return button

    def _show(self, page: str) -> None:
        self.pages.setCurrentIndex(("waiting", "code", "failed").index(page))
        failed = page == "failed"
        self.again_button.setVisible(failed)
        self.report_button.setVisible(failed and self._reporter() is not None)
        self.copy_button.setVisible(page == "code")
        self.copy_button.setEnabled(bool(self.code.text()))
        # (also after a browser sign-in that failed, such as a busy port; not when this computer wouldn't store it)
        self.use_code_button.setVisible(self.service == "twitch" and self._begin is None and not self._by_code
                                        and (page == "waiting" or failed and not self._job.not_saved))
        self.open_button.setVisible(page == "waiting")
        self.open_button.setEnabled(bool(self._url))
        self._card.setFixedWidth(max(WIDE, self.button_row.sizeHint().width() + 48))  # longer words (French): wider
        for n in range(self.pages.count()):  # the card is only as tall as the page that shows
            widget = self.pages.widget(n)
            policy = widget.sizePolicy()
            policy.setVerticalPolicy(policy.Policy.Preferred if n == self.pages.currentIndex() else policy.Policy.Ignored)
            widget.setSizePolicy(policy)
        shown = self.pages.currentWidget()
        wide = self._card.width() - 24 - 20 - 2
        tall = shown.heightForWidth(wide) if shown.hasHeightForWidth() else shown.sizeHint().height()
        self.pages.setFixedHeight(max(tall, 64))

    # The sign-in --------------------------------------------------------------------------------------------

    def _ask_kick_for_chat(self) -> None:
        """One Kick sign-in asks for the stream key and writing in chat. A Kick that refused that once
        (service_signin._powers_refused) isn't asked again: the key alone then."""
        from PySide6.QtCore import QSettings

        if not QSettings().contains(service_signin.KICK_POWERS):
            QSettings().setValue(service_signin.KICK_POWERS, True)

    def _start(self) -> None:
        self._cancel, self._job = threading.Event(), Job()
        self._thread, self._url, self._error = None, "", None
        self.code.setText("")
        self.message.setText(tr("Approve It in Your Browser"))
        try:
            flow = self._begin(self.service) if self._begin is not None else _begin(self.service, self._by_code)
        except (SignInError, twitch_auth.TwitchAuthError) as exc:
            self._fail(str(exc))
            return
        self._flow = flow
        if flow.url:
            self._open(flow.url)
        self._show("code" if self._by_code else "waiting")
        self._thread = threading.Thread(target=_work, args=(flow.finish, self._cancel, self._job),
                                        name=f"{self.service}-sign-in", daemon=True)
        self._thread.start()
        self._timer.start()

    def _open(self, url: str) -> None:
        self._url = url
        opened = self._open_url(url)
        log.info("sign-in: %s browser %s", self.service, "opened" if opened is not False else "didn't open")
        if opened is False:
            self.message.setText(tr("Your Browser Didn't Open"))

    def _open_again(self) -> None:
        from PySide6.QtCore import QSettings

        if self.service == "kick" and self._begin is None \
                and QSettings().value(service_signin.KICK_POWERS, False, type=bool):
            self._restart()  # Kick may have refused writing in chat on its own page: this time the key alone
        elif self._url:
            self.message.setText(tr("Approve It in Your Browser"))
            self._open(self._url)

    def _use_code(self) -> None:
        """Another device, or a browser that didn't open."""
        self._by_code = True
        if isinstance(self._flow, TwitchCode):  # the code is there already
            self._show_code()
            self._show("code")
        else:
            self._restart()

    def _show_code(self) -> None:
        code = getattr(self._flow, "code", None)
        if code is None or self.code.text() == code.user_code:
            return
        self.code.setText(code.user_code)
        self.copy_button.setEnabled(True)
        if not self._by_code:
            self._open(code.verification_uri)  # the approve page, with the code filled in
            self.open_button.setEnabled(True)

    def _restart(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._start()
            return
        self._again = True
        self._cancel.set()  # the worker lets go of the port within a moment; _check starts over then
        self.open_button.setEnabled(False)

    def _try_again(self) -> None:
        self._by_code = False
        self._start()

    def _check(self) -> None:
        """On the UI thread: pick up the code, then the worker's answer once it's done."""
        if self._thread is None:
            return
        if self._thread.is_alive():
            if not self._again:
                self._show_code()
            return
        self._timer.stop()
        if self._job.fetched is not None:
            self.fetched = self._job.fetched
            self._come_back()
            self.accept()
        elif self._again:
            self._again = False
            self._start()
        elif self._job.error:
            self._fail(self._job.error, self._job.not_saved)

    def _come_back(self) -> None:
        """Approved: SprigCast to the front again, so nobody has to find their way back from the browser."""
        window = self.parentWidget().window() if self.parentWidget() is not None else None
        if window is not None and window.isVisible():
            window.raise_()
            window.activateWindow()

    @property
    def error(self) -> str | None:
        """What went wrong, worded for the person, once the sign-in ended without a key."""
        return self._error

    def _fail(self, text: str, not_saved: bool = False) -> None:
        self._timer.stop()
        self._error = text
        self.code.setText("")  # no use any more
        if not_saved:
            self.problem.setText(tr("Your Sign-In Wasn't Saved"))
            self.why.setText(tr("Windows refused to store it.") if sys.platform == "win32" else
                             tr("Your computer refused to store it."))
            self._error = self.why.text()
        else:
            self.problem.setText(tr("Your Sign-In Didn't Finish"))
            words = html.escape(tr(re.sub(r"^\w+ said \d{3}: ", "", text)), quote=False)
            link = "<a href='https://www.youtube.com/features' style='color:%s'>youtube.com/features</a>" % theme.ACCENT
            self.why.setText(words.replace("youtube.com/features", link))
        self._show("failed")

    def _reporter(self):
        """Help > Send Feedback, on the main window this was opened over (none in a bare pop-up)."""
        window = self.parentWidget()
        while window is not None:
            if hasattr(window, "collection") and hasattr(window, "gardens"):
                return window
            window = window.parentWidget()
        return None

    def _send_report(self) -> None:
        window = self._reporter()
        words = tr("Signing in to {label} didn't work.", label=self.label) + f" {self._error or ''}"
        self.reject()
        if window is not None:
            from sprigcast.app import feedback_card

            def ask() -> None:
                card = feedback_card.ask(window)
                card.note.setPlainText(words)

            QTimer.singleShot(0, window, ask)

    def done(self, result: int) -> None:  # noqa: D401 (Qt override)
        """Closing cancels the sign-in. The worker sees that within a moment and stops the loopback server itself;
        it touches nothing of the dialog's, so the window doesn't wait for it (it used to wait up to 0.5 s, and
        each Cancel froze the window that long: tester PC, build 28)."""
        self._cancel.set()
        self._timer.stop()
        super().done(result)


def sign_in(service: str, parent: QWidget | None = None) -> service_signin.Fetched | None:
    dialog = SignInDialog(service, parent)
    try:
        return dialog.fetched if dialog.exec() else None
    finally:
        dialog.deleteLater()  # freed by the UI thread's event loop, never by a worker
