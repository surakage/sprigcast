"""The "Connect Twitch" window: shows the sign-in code and waits while you approve it on twitch.tv."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QFontMetrics, QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.output import twitch_auth
from sprigcast.output.twitch_auth import Pending, TwitchAuthError
from sprigcast.core.lang import tr, tt


class TwitchConnectDialog(CardDialog):
    """Run exec(); on success `account` is the login name and `stream_key` the fetched key."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Connect Twitch", parent, width=480)
        self.account: str | None = None
        self.stream_key: str | None = None
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._job: Future | None = None
        self._code: twitch_auth.DeviceCode | None = None
        self._next_poll = 0

        layout = self.body
        self.message = QLabel(tr("Asking Twitch for a sign-in code…"))
        self.message.setWordWrap(True)
        self.message.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
        layout.addWidget(self.message)
        self.code = QLabel("")
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * 1.5)  # a check, not something to type: Twitch's page has it filled in
        font.setBold(True)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4)
        self.code.setFont(font)
        self.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.code.setMinimumHeight(QFontMetrics(font).height() + 24)
        self.code.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: {theme.CHROME}; border-radius: 16px;")
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.code)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.open_button = QPushButton(tr("Open Twitch Again"))
        self.open_button.clicked.connect(self._open_browser)
        self.open_button.setEnabled(False)
        self.copy_button = QPushButton(tr("Copy Code"))
        self.copy_button.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.code.text()))
        self.copy_button.setEnabled(False)
        for button in (self.open_button, self.copy_button):
            button.setStyleSheet(theme.button_style(17, "9px 18px"))
            button.setAutoDefault(False)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(button)
        layout.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        layout.addWidget(self.status)
        cancel = QPushButton(tt("Cancel"))
        cancel.setStyleSheet(theme.button_style(17, "9px 18px") + theme.CANCEL_COLORS)
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel, 0, Qt.AlignmentFlag.AlignRight)

        self._job = self._pool.submit(twitch_auth.start_device_flow)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(250)

    def _open_browser(self) -> None:
        if self._code is not None:
            from sprigcast.core.open_url import open_url

            open_url(self._code.verification_uri)  # (never waits on the Mac's Launch Services: core/open_url.py)

    def _come_back(self) -> None:
        """Approved: SprigCast to the front again, so nobody has to find their way back from the browser."""
        for window in (self.parentWidget().window() if self.parentWidget() is not None else None, self):
            if window is not None:
                window.raise_()
                window.activateWindow()

    def _fail(self, text: str) -> None:
        self.timer.stop()
        self.message.setText(tr(text))
        self.status.setText("")
        self.open_button.setEnabled(False)

    def _tick(self) -> None:
        """Runs on the UI thread: collect the background job's result and start the next one."""
        if self._job is not None and not self._job.done():
            return
        job, self._job = self._job, None
        if job is not None:
            try:
                result = job.result()
            except Pending:
                result = None
            except TwitchAuthError as exc:
                self._fail(str(exc))
                return
            except Exception as exc:  # unexpected reply shape, keyring trouble, ...
                self._fail(f"Something went wrong: {exc}")
                return
            if isinstance(result, twitch_auth.DeviceCode):
                self._code = result
                self.code.setText(result.user_code)
                # Twitch's page opens with the code already in it: Activate, then Authorize. The code stays here only to
                # check it matches (user 2026-12-05: "more seamless instead of code each time").
                self.message.setText(tr("Twitch is open in your browser with your code filled in. "
                                     "Click Activate, then Authorize, and SprigCast carries on by itself."))
                self.status.setText(tr("Waiting for you to approve on Twitch… The code on Twitch should match this one."))
                self.open_button.setEnabled(True)
                self.copy_button.setEnabled(True)
                self._open_browser()
                self._next_poll = result.interval * 4  # ticks are 250 ms
                return
            if isinstance(result, dict):
                self.account = result["login"]
                self._come_back()
                self.status.setText(tr("Connected as {account}. Fetching your stream key…", account=self.account))
                self._job = self._pool.submit(twitch_auth.fetch_stream_key)
                return
            if isinstance(result, str):
                self.stream_key = result
                self.timer.stop()
                self.accept()
                return
        if self._code is None:
            return
        self._next_poll -= 1
        if self._next_poll <= 0:
            self._next_poll = self._code.interval * 4
            self._job = self._pool.submit(twitch_auth.poll_device_flow, self._code)

    def done(self, result: int) -> None:  # noqa: D401 (Qt override)
        self.timer.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)
        super().done(result)
