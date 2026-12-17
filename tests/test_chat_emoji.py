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


def test_an_emoji_drawn_only_in_black_is_lit_for_the_dark_card():
    """(Dew, build 18) flags on Windows came out near-black on the dark chat card (Segoe UI Emoji draws their letters
    in black): a glyph with no colour is drawn light, colour emoji are left as they are."""
    from PIL import Image

    black = Image.new("RGBA", (8, 8), (10, 10, 10, 255))
    lit = chat._lit_if_plain(black)
    assert lit.getpixel((2, 2))[:3] == (0xF2, 0xF7, 0xF3) and lit.getpixel((2, 2))[3] == 255
    red = Image.new("RGBA", (8, 8), (220, 40, 40, 255))
    assert chat._lit_if_plain(red) is red
