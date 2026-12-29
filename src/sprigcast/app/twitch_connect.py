"""Twitch's sign-in: the same pop-up as every platform's (signin_dialog), with the names its callers read."""

from __future__ import annotations

from PySide6.QtWidgets import QWidget

from sprigcast.app.signin_dialog import SignInDialog


class TwitchConnectDialog(SignInDialog):
    """Run exec(); on success `account` is the login name and `stream_key` the fetched key."""

    def __init__(self, parent: QWidget | None = None, **more):
        super().__init__("twitch", parent, **more)

    @property
    def account(self) -> str | None:
        return self.fetched.account if self.fetched is not None else None

    @property
    def stream_key(self) -> str | None:
        return (self.fetched.key or None) if self.fetched is not None else None
