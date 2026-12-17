"""(user 2026-12-17 "chat does not show emoji anymore") plain emoji in a chat message are drawn as pictures from the
system's emoji font, not as text in the card's font (Pillow has no fallback, so they drew a box)."""
import pytest

from sprigcast.sources import chat
from sprigcast.store import emote_wall


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _message(text):
    return chat.ChatMessage(platform="twitch", user="milkdog151", text=text)


def test_same_marker_as_the_emote_wall():
    assert chat.EMOJI_URL == emote_wall.EMOJI_URL


def test_emoji_become_their_own_pieces():
    pieces = chat._pieces(_message("deliciousness 😋 so🔥good"))
    assert pieces == [
        ("text", "deliciousness"),
        ("emote", chat.EMOJI_URL + "😋"),
        ("text", "so"),
        ("emote", chat.EMOJI_URL + "🔥"),
        ("text", "good"),
    ]


def test_plain_words_unchanged():
    assert chat._pieces(_message("hello there")) == [("text", "hello"), ("text", "there")]


def test_emoji_picture_is_rgba_or_none(app):
    picture = chat.emoji_picture("🔥")
    if picture is not None:  # no emoji font on this computer: left out, never a box
        assert picture.mode == "RGBA" and picture.width > 0 and picture.height > 0
        assert picture.getbbox() is not None  # something drawn
