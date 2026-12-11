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
