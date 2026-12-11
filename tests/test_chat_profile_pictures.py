"""(user 2026-12-11 "chat does not pull the viewer profie pictures") Critter Speech shows the chatter's own profile
picture once read, their critter until then."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def test_the_chatter_s_picture_replaces_the_critter(monkeypatch):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.chat import ChatMessage
    from sprigcast.core import avatars
    from sprigcast.sources import chat

    message = ChatMessage(platform="twitch", user="JuggaloJamie", text="Love the shirt btw", user_id="4242")
    asked = []
    monkeypatch.setattr(avatars, "want", lambda m: asked.append(m.user))
    monkeypatch.setattr(avatars, "ready", lambda m: None)
    critter = chat.avatar(message, 48, (169, 112, 255, 255), 1.0)
    assert asked == ["JuggaloJamie"] and critter.size == (48, 48)
    red = QImage(160, 160, QImage.Format.Format_ARGB32)
    red.fill(QColor("#ff0000"))
    monkeypatch.setattr(avatars, "ready", lambda m: red)
    face = chat.avatar(message, 48, (169, 112, 255, 255), 1.0)
    r, g, b, a = face.getpixel((24, 24))
    assert r > 200 and g < 40 and b < 40 and a == 255  # their own picture in the middle


def test_youtube_and_kick_chat_bring_the_picture_url():
    from sprigcast.chat import kick, youtube

    item = {"liveChatTextMessageRenderer": {"id": "1", "authorName": {"simpleText": "Fern"},
                                            "message": {"runs": [{"text": "hi"}]},
                                            "authorPhoto": {"thumbnails": [{"url": "//yt3.example/a.jpg"}]}}}
    assert youtube.message_from_item(item).picture == "https://yt3.example/a.jpg"
    sent = kick.message_from_event("chat.message.sent", {"content": "hi", "message_id": "m",
                                                         "sender": {"username": "Fern", "user_id": 7,
                                                                    "profile_picture": "https://kick.example/p.png"}})
    assert sent.picture == "https://kick.example/p.png"


def test_nothing_shows_outside_the_ring(monkeypatch):
    """(user 2026-12-11 "image is not centered properly within the border, it is sticking out at the bottom")"""
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.chat import ChatMessage
    from sprigcast.core import avatars
    from sprigcast.sources import chat

    ring = (169, 112, 255, 255)
    message = ChatMessage(platform="twitch", user="Ringed", text="hi", user_id="77")
    red = QImage(160, 160, QImage.Format.Format_ARGB32)
    red.fill(QColor("#ff0000"))
    monkeypatch.setattr(avatars, "ready", lambda m: red)
    face = chat.avatar(message, 60, ring, 1.0)
    for x, y in ((30, 0), (30, 1), (30, 59), (30, 58), (0, 30), (59, 30)):  # the circle's edge: ring, never red
        r, g, b, a = face.getpixel((x, y))
        assert not (r > 180 and g < 60 and b < 60 and a > 120), (x, y, (r, g, b, a))
