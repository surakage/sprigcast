"""A chat link stuck opening (Wi-Fi coming back after sleep, a handshake that never finishes) is given up after
CONNECT_LIMIT and tried again, instead of saying "connecting" until the long silence check (Twitch 7 min, Kick 9)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6 import QtWebSockets  # noqa: E402
from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


class StuckSocket(QObject):
    connected = Signal()
    disconnected = Signal()
    textMessageReceived = Signal(str)
    made: list = []

    def __init__(self):
        super().__init__()
        self.aborted = False
        StuckSocket.made.append(self)

    def open(self, url):
        pass  # never connects

    def abort(self):
        self.aborted = True

    def close(self):
        self.aborted = True

    def sendTextMessage(self, line):
        pass


@pytest.fixture
def stuck(monkeypatch):
    QApplication.instance() or QApplication([])
    StuckSocket.made = []
    monkeypatch.setattr(QtWebSockets, "QWebSocket", StuckSocket)
    return StuckSocket


@pytest.mark.parametrize("platform", ["twitch", "kick"])
def test_a_link_stuck_opening_is_tried_again(stuck, platform):
    if platform == "twitch":
        from sprigcast.chat.twitch import TwitchChat as Reader
    else:
        from sprigcast.chat.kick import KickChat as Reader
    reader = Reader()
    said = []
    reader.status.connect(said.append)
    reader.start("slothbloom")
    try:
        assert reader._connecting.isActive() and len(stuck.made) == 1
        reader._connecting.timeout.emit()  # the limit passes
        assert stuck.made[0].aborted and reader.socket is None and reader._retry.isActive()
        assert said[-1].startswith("offline: ")
        reader._retry.timeout.emit()  # tried again
        assert len(stuck.made) == 2 and reader._connecting.isActive()
        reader.socket.connected.emit()  # opened this time: the limit is off
        assert not reader._connecting.isActive()
    finally:
        reader.stop()
    assert not reader._connecting.isActive()
