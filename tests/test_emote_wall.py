"""The Emote wall store plugin: emotes from chat float across the stream, drawn by SprigCast (no web page)."""

import random
import sys
from types import SimpleNamespace

import pytest

from sprigcast import plugin_store
from sprigcast.chat import ChatMessage
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.core import drawn
from sprigcast.core.source import create_source, known_kinds

pytest.importorskip("PySide6.QtWidgets")

URL = "https://static-cdn.jtvnw.net/emoticons/v2/25/default/dark/2.0"


@pytest.fixture
def ew(tmp_path):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "emote_wall")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    FEED.clear()
    yield sys.modules["sprigcast_plugin_emote_wall"]
    FEED.clear()
    plugin_store.remove(tmp_path / "plugins", "emote_wall")
    assert "emote_wall" not in known_kinds()


def _message(**kw):
    base = {"platform": "twitch", "user": "a", "text": "Kappa Kappa hi", "emotes": [(0, 4, "25"), (6, 10, "25")]}
    base.update(kw)
    return ChatMessage(**base)


def test_a_wall_keeps_chat_read(ew):
    assert "emote_wall" in CHAT_READERS


def test_emote_links_from_a_message(ew):
    assert ew.emote_urls(_message(), {}) == [URL, URL]
    assert ew.emote_urls(_message(), {"per_message": 1}) == [URL]
    assert ew.emote_urls(_message(), {"platform_twitch": False}) == []
    assert ew.emote_urls(_message(notice=True), {}) == []


def test_every_move_starts_and_fades_out(ew):
    rnd = random.Random(3)
    for move in ew.MOVES:
        settings = {f"move_{m}": m == move for m in ew.MOVES}
        f = ew.spawn(URL, 100.0, settings, (1920, 1080), rnd)
        assert f.move == move and f.life == 10
        _x, _y, scale, _turn, opacity = ew.place(f, 100.0, 6, (1920, 1080))
        assert opacity == 0 and scale > 0
        assert ew.place(f, 105.0, 6, (1920, 1080))[4] == 1
        assert ew.place(f, 110.0, 6, (1920, 1080))[4] == 0
    bounce = ew.spawn(URL, 0.0, {f"move_{m}": m == "bounce" for m in ew.MOVES}, (1920, 1080), rnd)
    for t in range(10):
        x, y, *_ = ew.place(bounce, float(t), 30, (1920, 1080))
        assert 0 <= x <= 1920 and 0 <= y <= 1080  # bounces stay on the canvas


def test_no_move_picked_still_floats(ew):
    assert ew.chosen_moves({f"move_{m}": False for m in ew.MOVES}) == ("float",)


def _picture(ew, monkeypatch):
    from PIL import Image

    from sprigcast.sources import chat

    monkeypatch.setattr(chat.EMOTES, "get", lambda url: Image.new("RGBA", (56, 56), (255, 0, 0, 255)))


def test_chat_emotes_fly_then_the_wall_is_clear_again(ew, monkeypatch):
    _picture(ew, monkeypatch)
    clock = [5000.0]
    monkeypatch.setattr(ew.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(sys.modules["sprigcast.chat.feed"].time, "monotonic", lambda: clock[0])
    source = create_source("emote_wall", "e", {"show_for": 3, "on_screen": 3})
    clear = source.video_frame()
    assert clear is not None and not clear[..., 3].any()
    assert source.video_frame() is None  # nothing on screen: nothing drawn
    clock[0] += 1
    FEED.push(_message())
    FEED.push(_message())
    clock[0] += 1
    monkeypatch.setattr(drawn, "wanted", lambda: True)
    source.video_frame()  # they come in (fading in from nothing)
    assert len(source._flying) == 3  # 4 sent, at most 3 on screen
    clock[0] += 0.2
    d = source.video_frame()
    assert isinstance(d, drawn.Drawn) and len(d.places) == 3
    assert source.video_frame() is None  # 30 a second at most
    clock[0] += 0.5
    monkeypatch.setattr(drawn, "wanted", lambda: False)
    picture = source.video_frame()
    assert picture.shape[:2] == (1080, 1920) and picture[..., 3].any()
    clock[0] += 4
    gone = source.video_frame()
    assert gone is not None and not gone[..., 3].any()


def test_apps_send_a_burst_and_clear(ew, monkeypatch):
    from sprigcast.control.native import ApiError

    _picture(ew, monkeypatch)
    source = create_source("emote_wall", "e", {})
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="emote_wall")]))
    with pytest.raises(ApiError):
        ew._burst(api, {"emote": "http://x"})
    with pytest.raises(ApiError):
        ew._burst(SimpleNamespace(col=SimpleNamespace(sources=[])), {"emote": URL})
    assert ew._burst(api, {"emote": URL, "count": 7}) == {"sent": 7}
    source.video_frame()
    assert len(source._flying) == 7
    ew._clear_all(api, {})
    source._next_look = 0
    source.video_frame()
    assert source._flying == []
    later = create_source("emote_wall", "f", {})
    later.video_frame()
    assert later._flying == []  # a wall added later doesn't replay old bursts


def test_a_vertical_canvas_gets_a_twin_its_own_shape(ew):
    """Dew, build 50: on the vertical canvas the wall was a 1080x608 band (emotes cut at its edges). A twin
    shaped for it flies emotes across the whole picture, with its leader's settings and Simulate."""
    from sprigcast.core.scene import SourceConfig
    from test_control_api import _collection

    col = _collection()
    col.sources.append(SourceConfig(id="ew", kind="emote_wall", name="Emote wall", settings={}))
    cls = ew.EmoteWallSource if hasattr(ew, "EmoteWallSource") else type(create_source("emote_wall", "x", {}))
    part = col.own_sprig(col.scene("chat-h"), "ew", cls.own_sprig, "Emote wall")
    tall = next(s for s in col.shapes(part) if col.canvas(s.canvas).height > col.canvas(s.canvas).width)
    twin_id = tall.items[0].source
    twin_cfg = next(s for s in col.sources if s.id == twin_id)
    assert twin_cfg.settings == {"follows": "ew"}
    leader = cls("ew", {**cls.defaults, "size": 150})
    twin = cls(twin_id, dict(twin_cfg.settings))
    assert twin.size == (ew.TALL_W, ew.TALL_H) and leader.size == (ew.W, ew.H)
    assert twin._look["size"] == 150  # the leader's settings
    assert leader.simulate("twitch:chat") and twin._flying and leader._flying


def test_simulate_flies_real_emotes_from_that_place(ew, monkeypatch):
    """User 2026-12-06: Simulate should use real Twitch, YouTube and Kick emotes, "not defaults": chat's latest
    for that place, else the channel's own list, else Twitch's well-known ones; critters only when none."""
    from sprigcast.chat import extra_emotes

    for kept in ew._SEEN.values():
        kept.clear()
    monkeypatch.setattr(extra_emotes.EXTRA, "emotes", lambda platform: {})
    cls = type(create_source("emote_wall", "x", {}))
    leaf = cls("w1", dict(cls.defaults))
    assert leaf.simulate("twitch:chat")
    assert all(f.url.startswith("https://static-cdn.jtvnw.net/") for f in leaf._flying)
    leaf._flying.clear()
    assert leaf.simulate("kick:chat")  # nothing from Kick yet: critters stand in
    assert all(f.url.startswith(ew.SAMPLE_URL) for f in leaf._flying)
    ew.seen("kick", "https://files.kick.com/emotes/1/fullsize")
    leaf._flying.clear()
    assert leaf.simulate("kick:chat")
    assert {f.url for f in leaf._flying} == {"https://files.kick.com/emotes/1/fullsize"}
    seven = extra_emotes.Emote("7tv-a", "https://cdn.7tv.app/emote/a/2x.webp")
    monkeypatch.setattr(extra_emotes.EXTRA, "emotes", lambda platform: {"a": seven} if platform == "youtube" else {})
    assert ew.real_emotes("youtube") == [seven.url]


def test_plain_emoji_fly_too_in_the_order_typed(ew):
    """User 2026-12-06 "plain as well": 😂 🔥 ❤️ typed in chat fly with the emotes, in the order they came."""
    msg = _message(text="Kappa 😂 hi 🔥🔥 ❤️ 👍🏽 🇺🇸", emotes=[(0, 4, "25")])
    urls = ew.emote_urls(msg, {})
    assert urls[0] == URL
    assert [u[len(ew.EMOJI_URL):] for u in urls[1:]] == ["😂", "🔥", "🔥", "❤️", "👍🏽", "🇺🇸"]
    assert ew.emote_urls(msg, {"plain_emoji": False}) == [URL]
    assert len(ew.emote_urls(_message(text="😂" * 40, emotes=[]), {"per_message": 5})) == 5
    assert ew.emote_urls(_message(text="a ✓ b © c", emotes=[]), {}) == []  # plain symbols aren't emoji
    got = ew.PICTURES.get(ew.EMOJI_URL + "😂", False)  # drawn, or skipped where no emoji font: never a box
    assert got is None or got[0][0].width() == ew.EMOJI_PX


def test_movement_is_one_pick_or_a_random_mix(ew):
    """User 2026-12-06: the six switches didn't say whether they mix or all happen at once. Movement is one pick:
    Random Mix (each emote its own way) or one way for every emote."""
    cls = type(create_source("emote_wall", "x", {}))
    assert cls.defaults["movement"] == "random" and dict(cls.choices["movement"])["random"] == "Random Mix"
    assert not any(k.startswith("move_") for k in cls.defaults)
    assert ew.chosen_moves({"movement": "random"}) == ew.MOVES
    assert ew.chosen_moves({"movement": "spiral"}) == ("spiral",)
    rnd = random.Random(3)
    assert {ew.spawn(URL, 0.0, {"movement": "zoom"}, (1920, 1080), rnd).move for _ in range(20)} == {"zoom"}


def test_removing_a_plugin_added_only_on_vertical_takes_its_unplaced_leader_too(ew):
    """Dew, build 51: a plugin added in a vertical-only bloom makes a tall twin that follows a leader no bloom shows.
    sprig.remove took the twin and left the leader in the garden for good."""
    from sprigcast.core.scene import SourceConfig
    from test_control_api import _collection

    col = _collection()
    col.sources.append(SourceConfig(id="ew", kind="emote_wall", name="Emote wall", settings={}))
    made = col.own_sprig(col.scene("solo-v"), "ew", (1920, 1080), "Emote wall")
    twin = made.items[0].source
    assert twin != "ew" and any(s.id == "ew" for s in col.sources)
    gone = col.remove_sprig(made)
    ids = {s.id for s in col.sources}
    assert "ew" not in ids and twin not in ids
    assert "Emote wall (vertical)" in gone


def test_tiktok_emotes_and_emoji_fly_and_tiktok_can_be_switched_off():
    """(user 2026-12-27) TikTok chat through TikFinity: its emotes and plain emoji, under its own switch."""
    from sprigcast.chat.tikfinity import message_from
    from sprigcast.plugins import load_plugin_file
    from pathlib import Path
    import sys

    load_plugin_file(Path("src/sprigcast/store/emote_wall.py"))
    wall = sys.modules["sprigcast_plugin_emote_wall"]
    url = "https://p19-webcast.tiktokcdn.com/emote/a.image"
    line = message_from("chat", {"uniqueId": "moss", "comment": "gg 🔥",
                                 "emotes": [{"emoteId": "7", "emoteImageUrl": url, "placeInComment": 0}]})
    assert wall.emote_urls(line, {}) == [url, wall.EMOJI_URL + "🔥"]
    assert wall.emote_urls(line, {"platform_tiktok": False}) == []
    assert "platform_tiktok" in wall.EmoteWallSource.defaults
