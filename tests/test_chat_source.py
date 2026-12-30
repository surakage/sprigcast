"""The chat source: the shared feed drawn onto the canvas."""

import numpy as np
import pytest

from sprigcast.chat import ChatMessage, readable_colour
from sprigcast.chat.feed import Feed, FEED
from sprigcast.sources import chat as chat_source


def test_feed_keeps_recent_lines_and_follows_mod_actions():
    feed = Feed(keep=3)
    for i in range(5):
        feed.push(ChatMessage("twitch", "a", f"m{i}", id=str(i), user_id="u1" if i % 2 else "u2"))
    version, lines = feed.snapshot()
    assert [line.message.text for line in lines] == ["m2", "m3", "m4"] and version == 5
    feed.remove(platform="twitch", message_id="3")
    assert [line.message.text for line in feed.snapshot()[1]] == ["m2", "m4"]
    feed.remove(platform="youtube", user_id="u2")  # another platform's ban leaves Twitch alone
    assert len(feed.snapshot()[1]) == 2
    feed.remove(platform="twitch", user_id="u2")
    assert feed.snapshot()[1] == [] and feed.version == 7


def test_readable_colour_without_qt():
    assert readable_colour("#0000FF", "x") != "#0000ff"  # too dark: lifted
    assert readable_colour("#ffcc00", "x") == "#ffcc00"
    assert readable_colour("", "fern") == readable_colour("", "FERN")
    assert readable_colour("nonsense", "x").startswith("#")


def test_chat_box_draws_newest_at_the_bottom_and_wraps(monkeypatch):
    monkeypatch.setattr(chat_source.EMOTES, "get", lambda url: None)  # no network in tests
    box = chat_source.ChatBox({"width": 300, "height": 200, "size": 20, "background_color": "#00000000"})
    lines = []
    feed = Feed()
    feed.push(ChatMessage("twitch", "fern", "short"))
    feed.push(ChatMessage("youtube", "moss", "a much longer message that will need to wrap onto more lines " * 2,
                          emotes=[(0, 0, "yt-1")], images={"yt-1": "https://yt3.ggpht.com/emoji-1"}))
    lines = feed.snapshot()[1]
    frame = box.draw(lines)
    assert frame.shape == (200, 300, 4) and frame.dtype == np.uint8
    alpha = frame[:, :, 3]
    assert alpha[-30:].any() and alpha[0, 0] == 0  # drawn from the bottom; corners stay see-through
    wrapped = box._wrap(lines[1].message, 240)
    first = [run[0] for run in wrapped[0]]
    assert len(wrapped) > 2 and first[:3] == ["logo", "name", "emote"]  # the platform's logo leads
    assert all(sum(run[3] for run in ln) <= 240 + 1 for ln in wrapped)


def test_chat_source_redraws_only_when_chat_changes(monkeypatch):
    monkeypatch.setattr(chat_source.EMOTES, "get", lambda url: None)
    clock = [100.0]
    monkeypatch.setattr(chat_source.time, "monotonic", lambda: clock[0])
    FEED.clear()
    source = chat_source.ChatSource("chat1", {"width": 240, "height": 160})
    assert source.size == (240, 160)
    assert source.video_frame() is not None and source.status == "waiting for chat"  # an empty box first
    clock[0] += 1
    assert source.video_frame() is None  # nothing new: nothing drawn
    FEED.push(ChatMessage("youtube", "Canopy Kid", "hello"))
    clock[0] += 0.1
    assert source.video_frame() is None  # looks at most every 0.2 s
    clock[0] += 0.2
    assert source.video_frame() is not None and source.status == "ok"

    source.update({"width": 240, "height": 160, "hide_after": 5})
    clock[0] += 10  # older than "hide after": the box empties
    frame = source.video_frame()
    assert frame is not None and not frame[:, :, 3].any()
    FEED.clear()


def test_a_new_message_is_drawn_on_the_pictures_lane_not_on_the_render_thread(monkeypatch):
    import threading
    import time

    from sprigcast.core import painted

    monkeypatch.setattr(chat_source.EMOTES, "get", lambda url: None)
    monkeypatch.setattr(painted, "DRAW_ASIDE", True)
    FEED.clear()
    source = chat_source.ChatSource("chat2", {"width": 240, "height": 160})
    first = source.video_frame()  # the first box is drawn at once, so the source has a picture
    assert first is not None
    drew = []
    draw = chat_source.ChatBox.draw
    monkeypatch.setattr(chat_source.ChatBox, "draw",
                        lambda box, lines: (drew.append(threading.current_thread().name), draw(box, lines))[1])
    FEED.push(ChatMessage("twitch", "fern", "hello"))
    source._next = 0.0
    assert source.video_frame() is None  # being drawn: the box shows the one before meanwhile
    frame, deadline = None, time.monotonic() + 5
    while frame is None and time.monotonic() < deadline:
        time.sleep(0.01)
        frame = source.video_frame()
    assert frame is not None and not np.array_equal(frame, first)
    assert drew and all(name.startswith("sprigcast-pictures") for name in drew)
    FEED.push(ChatMessage("twitch", "moss", "again"))
    source._next = 0.0
    assert source.video_frame() is None
    source.update({"width": 200, "height": 160})  # a new look while one is being drawn: that one is let go
    while source._aside is not None and time.monotonic() < deadline:
        time.sleep(0.01)
        assert source.video_frame() is None
    frame = None
    while frame is None and time.monotonic() < deadline:
        time.sleep(0.01)
        frame = source.video_frame()
    assert frame is not None and frame.shape[1] == 200
    drew.clear()
    source.sleep()  # off screen, then back on a bloom switch: not drawn on the render thread either
    source.wake()
    assert source.video_frame() is None
    frame = None
    while frame is None and time.monotonic() < deadline:
        time.sleep(0.01)
        frame = source.video_frame()
    assert frame is not None and drew and all(name.startswith("sprigcast-pictures") for name in drew)
    FEED.clear()


def test_each_message_starts_with_its_platforms_logo(monkeypatch):
    """User 2026-12-06: the official Twitch, YouTube and Kick logos on each message, like StreamBridge's chat."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(chat_source.EMOTES, "get", lambda url: None)
    box = chat_source.ChatBox({"width": 400, "height": 120, "size": 24, "bubble_color": "#00000000",
                               "background_color": "#00000000"})
    feed = Feed()
    feed.push(ChatMessage("twitch", "fern", "hello"))
    frame = box.draw(feed.snapshot()[1])
    logo = frame[:, box.PAD + 6 + box.PX: box.PAD + 6 + box.PX + box.logo_side]
    seen = logo[logo[:, :, 3] > 200][:, :3].astype(int)
    assert len(seen) and (abs(seen - (0x91, 0x46, 0xff)).sum(axis=1) < 60).mean() > 0.5  # Twitch purple
    off = chat_source.ChatBox({"width": 400, "height": 120, "size": 24, "platform_marks": False})
    assert [run[0] for run in off._wrap(feed.snapshot()[1][0].message, 300)[0]][0] == "name"
    assert chat_source.platform_logo("nowhere", 20) is None


def test_a_long_message_scrolling_up_is_cut_at_the_top_not_dropped(monkeypatch):
    """User 2026-12-08: the chat box "lost its top half mid-stream" (Dew: a 500-letter message, then 4 short ones,
    left 60% of a 448x920 box empty)."""
    monkeypatch.setattr(chat_source.EMOTES, "get", lambda url: None)
    for width, height, size, letters, after in ((448, 920, 26, 500, 4), (780, 375, 30, 350, 1)):
        box = chat_source.ChatBox({"width": width, "height": height, "size": size, "background_color": "#00000000"})
        feed = Feed()
        feed.push(ChatMessage("twitch", "fern", ("word " * 200)[:letters]))
        for n in range(after):
            feed.push(ChatMessage("twitch", "moss", f"short {n}"))
        alpha = box.draw(feed.snapshot()[1])[:, :, 3]
        rows = np.flatnonzero(alpha.any(axis=1))
        assert rows[0] <= box.PAD + 1  # filled up to the top edge
        assert not alpha[:box.PAD].any()  # and cut there, inside the box's padding


def test_chat_has_a_sample_for_build():
    """(Dew, 0.6 test build 4) an empty chat or ticker shows sample lines in Build, top and bottom alike."""
    from sprigcast.sources.chat import ChatSource

    for settings in ({}, {"chat_look": "ticker", "width": 1920, "height": 64, "ticker_edge": "top"},
                     {"chat_look": "ticker", "width": 1920, "height": 64}):
        frame = ChatSource.sample(settings)
        assert frame.shape[1] == settings.get("width", 480)
        assert frame[..., 3].any()  # something drawn, not an empty box


def _moving_box(monkeypatch, look: str, height: int = 420):
    """A box of chat with a moving emote in every message, up into the part that fades."""
    from PIL import Image

    from sprigcast.sources import chat

    emote = chat.Moving([Image.new("RGBA", (40, 40), (250, 60 * i, 90, 255 - 40 * i)) for i in range(4)], [0.1] * 4)
    monkeypatch.setattr(chat.EMOTES, "get", lambda url: emote if url == "wave" else None)
    monkeypatch.setattr(chat, "emote_url", lambda message, key: key)
    lines = [chat.Line(chat.ChatMessage("twitch", f"Viewer{i}", "hello wave there", emotes=[(6, 9, "wave")]), 1.0 + i)
             for i in range(12)]
    box = chat.ChatBox({**chat.DEFAULTS, "chat_look": look, "width": 420, "height": height})
    return box, lines


@pytest.mark.parametrize("look", ["card", "pixel", "outline", "tags"])
def test_the_engine_draws_moving_emotes_as_they_are_painted(monkeypatch, look):
    box, lines = _moving_box(monkeypatch, look)
    box.draw(lines, 1000.0)
    assert box.scene[2]
    for now in (1000.0, 1000.11, 1000.23):
        was = box.frame(now).astype(float)
        was = np.concatenate([was[..., 2::-1] * was[..., 3:] / 255, was[..., 3:]], axis=2)  # RGBA -> pBGRA
        assert np.abs(was - box.listed(now).picture()).max() <= 3


def test_only_the_emote_that_moved_on_goes_to_the_engine(monkeypatch):
    box, lines = _moving_box(monkeypatch, "outline")
    box.draw(lines, 1000.0)
    first, again, later = (({p.key for p in box.listed(now).places}) for now in (1000.02, 1000.05, 1000.15))
    assert first == again
    assert {k.partition(":")[0] for k in later - first} == {"emote"}
    box.draw(lines[:-1], 1000.0)
    assert next(iter(box.listed(1000.02).places)).key not in first  # a new message: the box again


def test_an_emote_moving_at_the_top_leaves_the_fade_alone(monkeypatch):
    """The whole box was faded a second time with it: the oldest words went darker while an emote moved there."""
    for height in range(380, 480, 6):  # until one sits in the part that fades
        box, lines = _moving_box(monkeypatch, "pixel", height)
        box.draw(lines, 1000.0)
        _image, pixels, placed = box.scene
        if any(y < height * 0.12 for _p, _x, y, _w, _h in placed):
            break
    else:
        raise AssertionError("no emote in the fade")
    apart = np.abs(box.frame(1000.0).astype(int) - pixels).max(axis=2)
    for _p, x, y, w, h in placed:
        apart[y:y + h, x:x + w] = 0
    assert apart.max() == 0


def test_chat_hands_the_engine_a_list_only_while_it_moves(monkeypatch):
    from sprigcast.core import drawn
    from sprigcast.sources import chat

    box, lines = _moving_box(monkeypatch, "card")
    box.draw(lines, 1000.0)
    source = chat.ChatSource("chat-1", {})
    source._box, source._frame = box, box.frame(1000.0)
    monkeypatch.setattr(source, "_changed", lambda now: None)
    monkeypatch.setattr(drawn, "ENGINE", True)
    assert isinstance(source.video_frame(), drawn.Drawn)
    source._moved = 0.0
    monkeypatch.setattr(chat, "PAINTED", True)  # SPRIGCAST_CHAT_PAINTED=1 goes back
    assert isinstance(source.video_frame(), np.ndarray)
