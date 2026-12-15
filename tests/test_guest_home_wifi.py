"""The Guest link's host page may share this PC's home-network address (same Wi-Fi guests), no other page may."""

import pytest

pytest.importorskip("PySide6.QtWebEngineCore")

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtWebEngineCore import QWebEnginePermission, QWebEngineProfile  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import browser_host, guest  # noqa: E402

MIC = QWebEnginePermission.PermissionType.MediaAudioCapture
CAMERA = QWebEnginePermission.PermissionType.MediaVideoCapture


def test_only_the_guest_page_gets_the_mic_and_nothing_more():
    QApplication.instance() or QApplication([])
    profile = QWebEngineProfile("guest-home-wifi-test")  # off the record: nothing kept on disk
    browser_host.guest_calls_on_home_wifi(profile)
    state = QWebEnginePermission.State
    assert profile.queryPermission(QUrl(guest.SERVER), MIC).state() == state.Granted
    assert profile.queryPermission(QUrl(guest.SERVER + "/host#room.key"), MIC).state() == state.Granted
    assert profile.queryPermission(QUrl(guest.SERVER), CAMERA).state() != state.Granted
    assert profile.queryPermission(QUrl("https://overlay.example.com"), MIC).state() != state.Granted
