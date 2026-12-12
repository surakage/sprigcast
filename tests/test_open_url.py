"""Links open without holding the window on a Mac and Linux (Maple, Mac build 9: "Connect Twitch" froze it 1.6 s)."""

import subprocess
import sys

from sprigcast.core import open_url as module


def test_a_mac_hands_the_link_to_open(monkeypatch):
    ran = []
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kw: ran.append(args))
    assert module.open_url("https://www.twitch.tv/activate") is True
    assert ran == [["/usr/bin/open", "https://www.twitch.tv/activate"]]


def test_qt_is_asked_when_the_tool_is_missing(monkeypatch):
    from PySide6.QtGui import QDesktopServices

    asked = []
    monkeypatch.setattr(sys, "platform", "linux")

    def missing(*a, **k):
        raise FileNotFoundError("xdg-open")
    monkeypatch.setattr(subprocess, "Popen", missing)
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: asked.append(url.toString()) or True)
    assert module.open_url("https://example.com/") is True and asked == ["https://example.com/"]
