"""On-stream chat looks: the Chat Styles sheet (user 2026-12-08, mockup 174) plus the older Big Text, Clean Outline
and Minimal (user 2026-11-27)."""

import time

import numpy as np

from sprigcast.chat import ChatMessage
from sprigcast.chat.feed import Line
from sprigcast.sources import chat


def _lines(count: int = 1):
    words = ("hello there garden", "that jump was clean, how many tries?", "LET'S GOOO")
    return [Line(ChatMessage(platform=("twitch", "kick", "youtube")[i % 3], user=f"Moss{i}", text=words[i % 3],
                             color="#9b7bff", badges=("first",) if i == 1 else ()), time.monotonic())
            for i in range(count)]


def test_each_look_draws_its_own_way():
    boxes = {key: chat.ChatBox({"chat_look": key}) for key in chat.LOOKS}
    assert boxes["card"].bubble[3] and boxes["big"].bubble[3]
    assert not boxes["outline"].bubble[3] and not boxes["minimal"].bubble[3] and not boxes["lines"].bubble[3]
    assert boxes["big"].size == round(chat.ChatBox({"chat_look": "outline"}).size * 1.5)
    assert boxes["outline"].stroke[0] >= 2 and boxes["card"].stroke[0] == 0
    assert boxes["outline"].marks and boxes["minimal"].marks and boxes["critter"].marks and boxes["post"].marks
    assert boxes["critter"].bubble[:3] == (244, 243, 238)  # the pale speech bubble, dark words
    assert boxes["critter"].colour[:3] == (29, 38, 34)
    pictures = {key: box.draw(_lines(3)) for key, box in boxes.items()}
    assert all(p.shape == (640, 480, 4) and p[..., 3].any() for p in pictures.values())
    assert chat.ChatBox({"chat_look": "nonsense"}).look_key == "card"
    assert len({p.tobytes() for p in pictures.values()}) == len(pictures)  # no two looks the same


def test_the_look_is_a_drop_down_on_the_style_tab():
    from sprigcast.core import style

    labels = [label for _key, label in chat.ChatSource.choices["chat_look"]]
    assert labels == sorted(labels) and "Leaf Bubbles" in labels and "Ticker" in labels
    assert style.is_style_key("chat_look") and chat.DEFAULTS["chat_look"] == "card"
    assert set(chat.TILE_ORDER) == set(chat.LOOKS) - {"big"}


def test_new_looks_fade_old_lines_out_at_the_top_instead_of_stopping():
    lines = _lines(40)  # more than fit
    full = chat.ChatBox({"chat_look": "card"}).draw(lines)
    zone = round(640 * chat.FADE_SHARE)
    assert full[1, :, 3].max() < 30 and full[zone + 20, :, 3].max() > 200  # faint at the very top, solid lower
    old = chat.ChatBox({"chat_look": "big"}).draw(lines)
    assert old[:4, :, 3].max() == 0  # the older looks still stop where a whole message won't fit


def test_new_looks_are_as_wide_as_the_box():
    picture = chat.ChatBox({"chat_look": "card"}).draw(_lines(1)[:1])
    row = np.nonzero(picture[-30, :, 3])[0]
    assert row.min() < 30 and row.max() > 450  # a short message still gets a whole-width card


def test_ticker_stands_still_and_slides_only_for_a_new_message(monkeypatch):
    """(user 2026-12-13) "i just want it to stay still and only move when a message comes in so that i can always see
    the most recent message": the newest first, after the CHAT tab; a new one slides in, then all stands still."""
    clock = [100.0]
    monkeypatch.setattr(chat.time, "monotonic", lambda: clock[0])
    box = chat.ChatBox({"chat_look": "ticker", "width": 600, "height": 56})
    lines = _lines(6)
    first = box.draw(lines, 100.0)
    assert not box.moving and box.fps == chat.TICKER_FPS  # nothing new: it stays still, however long the chat
    assert np.array_equal(box.frame(100.0), box.frame(160.0))
    more = _lines(7)
    more[:6] = lines
    box.draw(more, 100.0)
    assert box.moving and box.scene[5] > 0  # the one before moves along by the new one's room
    assert np.array_equal(box.frame(100.0)[:, 200:], first[:, 200:])  # starts as it was ...
    halfway, settled = box.frame(100.0 + chat.TICKER_SLIDE_S / 2), box.frame(100.0 + chat.TICKER_SLIDE_S)
    assert not np.array_equal(halfway, settled)  # ... slides ...
    clock[0] = 101.0
    assert not box.moving and np.array_equal(box.frame(101.0), settled)  # ... and stands still again


def test_critter_speech_uses_the_walker_pick():
    message = ChatMessage(platform="twitch", user="Moplet", text="hi", user_id="42")
    chat._PICKS.update(checked=time.monotonic() + 60, rows={"twitch:42": {"num": 1, "g": False}})
    try:
        assert chat._walker_num(message) == (1, False)
        other = ChatMessage(platform="kick", user="Someone", text="hi")
        assert chat._walker_num(other) == chat._walker_num(other) and chat._walker_num(other)[0] > 0
        assert chat._critter_file(1, False).name == "moplet.webp"
    finally:
        chat._PICKS.update(checked=-1e9, stamp=None, rows={})


def test_an_empty_ticker_shows_nothing_and_its_corners_are_clear():
    """(Dew, 0.6 test build 2) no empty CHAT bar on stream, and no square box behind the rounded bar."""
    box = chat.ChatBox({"chat_look": "ticker", "width": 600, "height": 56, "background": "#101010ff"})
    assert not box.draw([], 0.0)[..., 3].any() and not box.moving
    picture = box.draw(_lines(2), 0.0)
    assert picture[0, 0, 3] == 0 and picture[28, 300, 3] > 0


def test_words_sit_in_the_middle_of_their_line_in_every_look():
    """(user 2026-12-08, 0.6 test build 2: "make sure they are centered properly in their area") the capitals' middle
    is the line's middle, give or take a hair, for Nunito, the pixel font and Village Post's names."""
    for key in ("card", "lines", "critter", "tags", "pixel", "post"):
        box = chat.ChatBox({"chat_look": key})
        for font, size in ((box.font, box.text_size), (box.name_font, box.name_size)):
            top, bottom = font.getbbox("H", anchor="la")[1::2]
            middle = box._ink_top(font, size) + (top + bottom) / 2
            assert abs(middle - box.line_h / 2) <= size * 0.06, (key, middle, box.line_h)


def test_critter_speech_critters_sit_beside_their_bubbles_middle():
    box = chat.ChatBox({"chat_look": "critter"})
    side = box.avatar_side
    assert box._critter_foot(0, side - 4) == side - 4  # a short bubble: at its foot
    assert box._critter_foot(0, 200) == 100 + side / 2  # a tall one: its middle


def test_ticker_shows_the_newest_whole_at_the_right_end(monkeypatch):
    """(user 2026-12-16) "newest message is cut off ... find a way ... without cutting the message": read left to
    right, the newest sits whole at the right end; one longer than the bar shows its first words, rests, glides once
    at reading pace and rests on its last word, never cut."""
    clock = [100.0]
    monkeypatch.setattr(chat.time, "monotonic", lambda: clock[0])
    box = chat.ChatBox({"chat_look": "ticker", "width": 600, "height": 56})
    lines = _lines(3)
    box.draw(lines, 100.0)
    band, win = box.scene[2], box.scene[4]
    inked = np.nonzero((np.abs(band[..., :3].astype(int) - band[0, 0, :3].astype(int)).sum(axis=2) > 60).any(axis=0))[0]
    assert win - 40 < inked.max() < win  # the newest message's last word near the right end, inside the bar
    long = Line(ChatMessage(platform="twitch", user="milkdog151", text="I did say I'd show him how to do it too but "
                            "he's streaming right now so maybe later tonight after the raid is over", color="#ff8c42"),
                time.monotonic())
    box.draw([*lines, long], 100.0)
    v0, v1, slide, hold, glide = box.scene[7]
    shift = box.scene[5]
    assert v0 < v1 < shift and hold > 0 and glide > 0  # slides in, rests, reads through
    assert box.scene[2].shape[1] == win + shift  # the whole message is in the strip: nothing cut
    resting = box.frame(100.0 + slide + hold / 2)
    assert box.moving
    clock[0] = 100.0 + slide + hold + glide + 1.0
    assert not box.moving and not np.array_equal(box.frame(clock[0]), resting)  # it moved on to the last word
    assert np.array_equal(box.frame(clock[0]), box.frame(clock[0] + 60.0))  # and stands still there
