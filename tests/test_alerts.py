"""The Alerts store plugin: a card and a sound on stream for each Twitch event, one at a time."""

import sys
import wave
from types import SimpleNamespace

import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core import painted
from sprigcast.core.source import create_source, known_kinds
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def al(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "alerts")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_alerts"]
    module._PAUSED[0] = False
    monkeypatch.setattr(module.AlertsSource, "_ready_place", lambda self, showing, now: True)  # (tested on its own)
    yield module
    module._WALLS.clear()
    plugin_store.remove(tmp_path / "plugins", "alerts")
    assert "alerts" not in known_kinds()


def ev(kind, **kw):
    return StreamEvent(kind, "twitch", **{"user": "Fern", "user_id": "1", **kw})


def test_alerts_keep_events_read(al):
    assert "alerts" in EVENT_READERS


def test_words_for_each_kind(al):
    s = al.AlertsSource.defaults
    assert al.words(ev("follow"), s) == ("Fern followed!", "")
    assert al.words(ev("gift", amount=1), s)[0] == "Fern gifted a sub!"
    assert al.words(ev("gift", amount=10, user=""), s)[0] == "Someone gifted 10 subs!"
    assert al.words(ev("cheer", amount=1500, text="gg"), s) == ("Fern cheered 1,500 bits!", "gg")
    assert al.words(ev("raid", amount=1), s)[0] == "Fern is raiding with a viewer!"
    assert al.words(ev("resub", amount=6), s)[0] == "Fern subscribed for 6 months!"
    assert al.words(ev("redeem", reward="Hydrate"), s)[0] == "Fern redeemed Hydrate"
    assert al.words(ev("follow"), {"follow_text": "Hi {name} {oops} {"})[0] == "Hi {name} {oops} {"
    assert al.words(ev("follow"), {"follow_text": "Hi {name} ({tier})"})[0] == "Hi Fern (Tier 1)"


def test_which_events_get_an_alert(al):
    s = dict(al.AlertsSource.defaults)
    assert al.wanted(ev("follow"), s)
    assert not al.wanted(ev("online"), s)
    assert not al.wanted(ev("follow"), {**s, "follow_on": False})
    assert not al.wanted(ev("cheer", amount=50), {**s, "min_bits": 100})
    assert al.wanted(ev("cheer", amount=100), {**s, "min_bits": 100})
    assert not al.wanted(ev("raid", amount=2), {**s, "min_raid": 5})


def test_one_card_at_a_time_then_hidden(al, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(al.time, "monotonic", lambda: clock[0])
    source = create_source("alerts", "a", {"show_for": 4})
    clear = source.video_frame()
    assert clear is not None and not clear[..., 3].any()
    assert source.video_frame() is None  # nothing new: nothing drawn
    EVENTS.push(ev("follow", id="f1"))
    EVENTS.push(ev("gift", amount=5, id="g1"))
    EVENTS.push(ev("gift", amount=3, id="g2"))  # the same viewer while waiting: one card
    EVENTS.push(ev("cheer", amount=100, id="c1"))
    assert len(source._waiting) == 3 and source._waiting[1].event.amount == 8
    card = source.video_frame()
    assert card is not None and card.shape[0] == al.H and card[..., 3].any()
    assert source._now.event.kind == "follow"
    clock[0] += 4
    gone = source.video_frame()
    assert gone is not None and not gone[..., 3].any()  # a short gap between two
    clock[0] += 1
    source.video_frame()
    assert source._now.event.kind == "gift" and al.words(source._now.event, source.settings)[0] == "Fern gifted 8 subs!"
    source.skip()
    clock[0] += 0.1
    source.video_frame()
    assert source._now is None
    source.sleep()
    assert not source._waiting
    EVENTS.push(ev("follow", id="f2"))
    assert not source._waiting  # off air: nothing saved up


def test_the_kinds_sound_plays_once_through_the_mixer(al, tmp_path, monkeypatch):
    path = tmp_path / "ding.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes((np.full(4800, 16000, dtype=np.int16)).tobytes())  # 0.1 s
    samples = al.read_sound(str(path))
    assert samples.shape == (4800, 2) and samples.dtype == np.float32 and samples.max() > 0.3
    monkeypatch.setattr(al.SOUNDS, "get", lambda p: samples if p == str(path) else None)
    source = create_source("alerts", "a", {"follow_sound": str(path), "sound_level": 50})
    assert not source.read_block(1024).any()
    source.offer(ev("follow"))
    source.video_frame()
    first = source.read_block(4096)
    assert abs(first.max() - samples.max() / 2) < 1e-4
    tail = source.read_block(1024)
    assert tail[:704].any() and not tail[704:].any()
    assert not source.read_block(1024).any()


def test_apps_test_skip_pause_and_resume(al):
    from sprigcast.control.native import ApiError

    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="alerts")]))
    with pytest.raises(ApiError):
        al._test(SimpleNamespace(col=SimpleNamespace(sources=[])), {"kind": "follow"})
    source = create_source("alerts", "a", {"follow_on": False})
    assert al._test(api, {"kind": "follow"}) == {"sent": "follow"}  # a test shows even when the kind is off
    with pytest.raises(ApiError):
        al._test(api, {"kind": "nope"})
    al._pause(api, {})
    source.video_frame()
    assert source._now is None and len(source._waiting) == 1
    al._resume(api, {})
    source.video_frame()
    assert source._now is not None
    al._skip(api, {})
    source.video_frame()
    assert source._now is None


def test_waiting_says_to_connect_twitch_again_when_follows_cant_come(al):
    """V1 build 8: a sign-in from before Alerts can't hear follows (MissingScope); the card said only "waiting"."""
    from sprigcast import events

    src = al.AlertsSource("a1", dict(al.AlertsSource.defaults))
    try:
        events.TWITCH_MISSING[0] = "follows and subs"
        src.video_frame()
        assert src.status == "Connect Twitch again once so follows and subs show (Settings › Going Live › Destinations)"
        events.TWITCH_MISSING[0] = ""
        src._hidden_key = None
        src.video_frame()
        assert src.status == "waiting for an alert"
    finally:
        events.TWITCH_MISSING[0] = ""
        src.stop()


def test_each_place_has_its_own_alerts():
    """(user 2026-12-06) Twitch, YouTube and Kick tabs, each with the alerts that place has."""
    from sprigcast.events import StreamEvent
    from sprigcast.store import alerts

    s = dict(alerts.AlertsSource.defaults)
    member = StreamEvent(kind="sub", platform="youtube", user="Pal")
    assert alerts.wanted(member, s) and alerts.words(member, s)[0] == "Pal became a member!"
    s["youtube_sub_on"] = False
    assert not alerts.wanted(member, s)
    assert alerts.wanted(StreamEvent(kind="sub", platform="twitch", user="Pal"), s)  # Twitch's own switch
    assert not alerts.wanted(StreamEvent(kind="raid", platform="kick", user="Pal", amount=5), s)  # no Kick hosts
    host = StreamEvent(kind="cheer", platform="kick", user="Pal", amount=100)
    assert alerts.words(host, s)[0] == "Pal sent 100!"  # Kicks (the money line comes with #1286)
    assert alerts.wanted(host, {**s, "min_bits": 500})  # Fewest Bits is Twitch's alone
    assert [t for t, _ in alerts.AlertsSource.tabs] == ["Twitch", "YouTube", "Kick", "TikTok", "All Alerts"]
    s["kick_cheer_own_look"], s["kick_cheer_card_color"] = True, "#123456"
    assert alerts.event_settings(s, host)["card_color"] == "#123456"  # its Own Look
    assert alerts.event_settings(s, member)["card_color"] == s["card_color"]  # All Alerts' look


def _gif(path, colours=((255, 0, 0), (0, 0, 255))):
    from PIL import Image

    frames = [Image.new("RGBA", (40, 20), (*c, 255)) for c in colours]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, loop=0)


def test_a_gif_is_read_at_its_height_frame_by_frame(al, tmp_path):
    path = tmp_path / "party.gif"
    _gif(path)
    frames, seconds = al.read_picture(str(path), 60)
    assert len(frames) == 2 and frames[0].shape == (60, 120, 4) and seconds == [0.1, 0.1]
    assert tuple(frames[0][30, 60]) == (0, 0, 255, 255)  # red, as B, G, R, A
    assert tuple(frames[1][30, 60]) == (255, 0, 0, 255)


def test_a_long_big_gif_keeps_fewer_frames_but_its_whole_loop(al, tmp_path, monkeypatch):
    from PIL import Image

    path = tmp_path / "long.gif"
    frames = [Image.new("RGBA", (40, 20), (i * 20 % 255, 0, 0, 255)) for i in range(10)]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, loop=0)
    monkeypatch.setattr(al, "PICTURE_BYTES", 60 * 120 * 4 * 4)  # room for 4 of the 10 frames at 60 px
    kept, seconds = al.read_picture(str(path), 60)
    assert len(kept) == 4  # every 3rd frame: 0, 3, 6, 9
    assert sum(seconds) == pytest.approx(1.0)  # the loop still takes the GIF's own second
    assert sum(f.nbytes for f in kept) <= al.PICTURE_BYTES


def test_kept_pictures_stay_under_their_memory_budget(al, monkeypatch):
    one = ([np.zeros((100, 100, 4), dtype=np.uint8)], [0.1])  # 40,000 bytes
    monkeypatch.setattr(al, "KEPT_BYTES", 100_000)
    pictures = al._Pictures()
    monkeypatch.setattr(al, "read_picture", lambda path, tall: one)
    for name in "abc":
        pictures._read((name, 100))
    assert list(pictures._kept) == [("b", 100), ("c", 100)]  # the oldest went; the newest two fit


def test_the_words_sit_at_the_top_middle_or_bottom_of_the_picture(al):
    picture = np.zeros((100, 60, 4), dtype=np.uint8)
    picture[...] = (0, 255, 0, 255)
    card = np.zeros((20, 80, 4), dtype=np.uint8)
    card[...] = (255, 255, 255, 255)
    for at, row in (("top", 0), ("middle", 40), ("bottom", 80)):
        out = al.with_picture(card, picture, at)
        assert out.shape == (100, 80, 4)
        assert tuple(out[row + 10, 40]) == (255, 255, 255, 255)  # the words
        assert tuple(out[row + 10, 0]) == (255, 255, 255, 255)  # wider than the picture: still all there
        assert tuple(out[(row + 50) % 100, 40]) == (0, 255, 0, 255)  # the picture around them
        assert not out[(row + 50) % 100, 5, 3]  # beside the picture: see-through


def test_an_alert_with_a_gif_shows_the_words_on_it_and_moves(al, tmp_path, monkeypatch):
    path = tmp_path / "party.gif"
    _gif(path)
    clock = [100.0]
    monkeypatch.setattr(al.time, "monotonic", lambda: clock[0])
    made = al.read_picture(str(path), 400)
    monkeypatch.setattr(al.PICTURES, "get", lambda p, tall: made if p == str(path) and tall == 400 else None)
    source = create_source("alerts", "a", {"follow_media": str(path), "follow_media_size": 400, "follow_text_at": "top",
                                         "follow_layout": "card"})
    source.offer(ev("follow"))
    first = source.video_frame()
    assert first is not None and first.shape[0] == 400 and source.size[1] == 400
    assert tuple(first[399, first.shape[1] // 2]) == (0, 0, 255, 255)  # red under the words, at the bottom
    assert source.video_frame() is None  # the same GIF frame: nothing new
    clock[0] += 0.15
    second = source.video_frame()
    assert second is not None and tuple(second[399, second.shape[1] // 2]) == (255, 0, 0, 255)  # blue now
    clock[0] += 10
    gone = source.video_frame()
    assert gone is not None and gone.shape[0] == 400 and not gone[..., 3].any()
    source.sleep()


def test_a_video_alert_plays_its_own_sound_when_it_has_none(al):
    source = create_source("alerts", "a", {"raid_media": "/x/clip.mp4"})
    source.offer(ev("raid", amount=5))
    assert source._waiting[0].sound == "/x/clip.mp4" and source._waiting[0].media == "/x/clip.mp4"
    source.offer(ev("raid", amount=5), test=True)
    source.settings["raid_sound"] = "/x/horn.wav"
    source.offer(ev("raid", amount=5))
    assert source._waiting[-1].sound == "/x/horn.wav"
    source.stop()


def test_the_preview_shows_the_picture_with_the_words(al, tmp_path):
    path = tmp_path / "party.gif"
    _gif(path)
    plain = al.AlertsSource.sample({})
    shown = al.AlertsSource.sample({"resub_media": str(path), "resub_media_size": 300, "resub_layout": "card"})
    assert plain.height() == al.H and shown.height() == 300
    broken = al.AlertsSource.sample({"resub_media": str(tmp_path / "gone.gif"), "resub_layout": "card"})
    assert broken.height() == al.H


def test_a_video_plays_while_its_alert_shows(al, tmp_path):
    import time

    av = pytest.importorskip("av")
    path = tmp_path / "clip.mp4"
    with av.open(str(path), "w") as box:
        stream = box.add_stream("mpeg4", rate=10)
        stream.width, stream.height, stream.pix_fmt = 64, 32, "yuv420p"
        for i in range(5):
            picture = np.zeros((32, 64, 3), dtype=np.uint8)
            picture[..., 0] = 200
            for packet in stream.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")):
                box.mux(packet)
        for packet in stream.encode():
            box.mux(packet)
    assert al.first_picture(str(path), 100).shape == (100, 200, 4)
    player = al.VideoPlayer(str(path), 100)
    for _ in range(100):
        if player.latest is not None:
            break
        time.sleep(0.02)
    player.stop()
    assert player.latest is not None and player.latest.shape == (100, 200, 4) and player.count >= 1
    assert player.latest[50, 100, 2] > 150  # red


def test_in_build_with_nothing_going_out_the_sample_shows(al, monkeypatch):
    """(Dew, 0.6 test build 2) the plugin's sprig showed nothing in Build: its sample shows while editing."""
    from sprigcast.core import showing

    source = create_source("alerts", "a", {})
    monkeypatch.setattr(showing, "EDITING", True)
    monkeypatch.setattr(showing, "SAMPLES", {"a"})  # (user 12-27) its right-click Show Sample on
    frame = source.video_frame()
    assert frame is not None and frame[..., 3].any()
    monkeypatch.setattr(showing, "EDITING", False)
    clear = source.video_frame()
    assert clear is not None and not clear[..., 3].any()  # on air: hidden till an alert comes


def test_the_new_alert_card_kind_colour_number_and_big_moment():
    """(user OK 2026-12-08) a colour per kind on every place, the number big, a big raid's banner, and the old
    untouched purple own look counting as not picked."""
    import dataclasses

    from sprigcast.core import family
    from sprigcast.events import simulated
    from sprigcast.store import alerts

    s = dict(alerts.AlertsSource.defaults)
    raid = simulated("twitch:raid")
    card = alerts.alert_card(raid, s)
    assert card.accent == alerts.KIND_COLOURS["raid"] and (card.num, card.unit) == ("24", "Raiders")
    assert card.top == "New Raid" and card.place == "Twitch" and not card.flag
    assert alerts.alert_card(dataclasses.replace(raid, amount=300), s).flag == "Big Raid"
    kick = alerts.alert_card(simulated("kick:gift"), s)
    assert kick.accent == family.GOLD and kick.place_colour == family.PLATFORM["kick"]
    old = {**s, "raid_own_look": True, "raid_accent_color": "#a970ff"}
    assert alerts.alert_card(raid, old).accent == alerts.KIND_COLOURS["raid"]
    picked = {**s, "raid_own_look": True, "raid_accent_color": "#123456"}
    assert alerts.alert_card(raid, picked).accent == "#123456"


def _wav(path, seconds=0.1):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(np.full(int(48000 * seconds), 16000, dtype=np.int16).tobytes())
    return str(path)


def test_a_sound_read_after_the_alert_came_up_still_plays(al, tmp_path, monkeypatch):
    """(user 2026-12-22 "the sounds i added to alerts does not trigger") a sound still being read as its alert came on
    was skipped: the first alert of each kind was silent."""
    path = _wav(tmp_path / "ding.wav")
    samples, ready = al.read_sound(path), []
    monkeypatch.setattr(al.SOUNDS, "get", lambda p: samples if ready and p == path else None)
    source = create_source("alerts", "a", {"follow_sound": path})
    source.offer(ev("follow"))
    source.video_frame()
    assert not source.read_block(512).any()
    ready.append(1)
    source.video_frame()
    assert source.read_block(512).any()


def test_a_preview_is_the_real_alert_and_the_next_one_takes_its_place(al, tmp_path, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(al.time, "monotonic", lambda: clock[0])
    path = _wav(tmp_path / "ding.wav")
    samples = al.read_sound(path)
    monkeypatch.setattr(al.SOUNDS, "get", lambda p: samples if p == path else None)
    source = create_source("alerts", "a", {"raid_sound": path})
    source.video_frame()
    assert source.simulate("twitch:follow")
    assert source.video_frame()[..., 3].any() and source._now.event.kind == "follow"
    assert source.simulate("twitch:raid")
    source.video_frame()
    clock[0] += al.GAP_S + 0.01
    source.video_frame()
    assert source._now.event.kind == "raid" and source.read_block(512).any()  # with its sound
    source._skip = True
    source.offer(ev("follow"))  # a real one after it isn't cut short by a preview
    source.video_frame()
    clock[0] += 1
    source.video_frame()
    source.simulate("twitch:raid")
    source.video_frame()
    assert source._now.event.kind == "follow" and not source._now.made_up


def test_a_changed_picture_or_sound_is_taken_by_the_alert_showing(al, tmp_path):
    """(user 2026-12-22 "alerts does not adjust when changed")"""
    from PIL import Image

    for name, size in (("wide.png", (400, 100)), ("tall.png", (100, 400))):
        Image.new("RGB", size, (200, 30, 30)).save(tmp_path / name)
    source = create_source("alerts", "a", {**al.AlertsSource.defaults, "follow_media": str(tmp_path / "wide.png")})
    source.simulate("twitch:follow")
    source.video_frame()
    assert source._now.media.endswith("wide.png")
    source.update({**source.settings, "follow_media": str(tmp_path / "tall.png")})
    import time

    was, until = source.size, time.time() + 3
    frame = source.video_frame()
    while (frame is None or source.size == was) and time.time() < until:  # read off this thread
        time.sleep(0.02)
        frame = source.video_frame()
    assert source._now.media.endswith("tall.png") and frame is not None
    w, h = source.size
    assert abs(frame.shape[1] / frame.shape[0] - w / h) < 0.03 * w / h  # its box follows it: never stretched


def test_a_photo_and_a_video_keep_their_true_shape(al, tmp_path):
    from fractions import Fraction

    from PIL import Image

    av = pytest.importorskip("av")
    photo = Image.new("RGB", (400, 200), (10, 200, 10))
    exif = photo.getexif()
    exif[0x0112] = 6  # held upright: shown 200 x 400
    photo.save(tmp_path / "phone.jpg", exif=exif)
    assert al.first_picture(str(tmp_path / "phone.jpg"), 200).shape[:2] == (200, 100)
    path = tmp_path / "dvd.mp4"
    with av.open(str(path), "w") as box:
        stream = box.add_stream("mpeg4", rate=10)
        stream.width, stream.height, stream.pix_fmt = 64, 64, "yuv420p"
        stream.codec_context.sample_aspect_ratio = Fraction(2, 1)
        for packet in [*stream.encode(av.VideoFrame.from_ndarray(np.zeros((64, 64, 3), np.uint8), format="rgb24")),
                       *stream.encode()]:
            box.mux(packet)
    assert al.first_picture(str(path), 100).shape[:2] == (100, 200)


def test_builds_canvas_keeps_the_alert_last_worked_on(al):
    settings = {**al.AlertsSource.defaults, al.SHOWN: "twitch:raid"}
    a = np.asarray(al.AlertsSource.sample(settings)) if not hasattr(al.AlertsSource.sample(settings), "constBits") else None
    raid, plain = al.AlertsSource.sample(settings), al.AlertsSource.sample(dict(al.AlertsSource.defaults))
    if a is None:
        assert raid != plain
    else:
        assert raid.shape != plain.shape or (np.asarray(raid) != np.asarray(plain)).any()


def test_an_alert_shows_the_viewers_own_partner_or_no_critter(al, tmp_path, monkeypatch):
    """(user 2026-12-24) a viewer who picked a starter gets that critter on their alert; one who hasn't gets none
    (never a random one), and the words take the room."""
    from sprigcast import partners

    board = partners.Partners(tmp_path / "critter-partners.json")
    monkeypatch.setattr(partners, "PARTNERS", board)
    assert al.partner_art("twitch", "Fern") == ""
    assert al.alert_card(ev("follow"), {}).art == ""
    assert board.choose_starter("twitch:1", "Fern", 4)
    art = al.partner_art("twitch", "@fern")
    assert art.endswith(f"{partners.critter_id('twitch:1')}.webp")
    assert al.alert_card(ev("follow"), {}).art == art
    assert al.partner_art("youtube", "Fern") == ""  # the same name on another place is another viewer
    for name in ("Fern", "Nobody"):  # both draw, with or without a picture
        image = al.paint_alert(ev("follow", user=name), {}, 1.0)
        assert image is not None and not image.isNull()


def test_a_card_takes_its_alerts_own_words_look():
    """(Petal 2026-12-29) Text Style, Font, Text Size and Text Color change the card, not only a picture's words."""
    from sprigcast.events import StreamEvent
    from sprigcast.store import alerts as al

    event = StreamEvent(kind="follow", platform="twitch", user="Fern")
    base = al.AlertsSource.defaults

    def look(**own):
        return al.card_look(al.event_settings({**base, **own}, event))

    usual = al.cards.look_of(base)
    assert look() == usual  # left alone: the look every alert has
    got = look(follow_text_font="Pacifico", follow_text_size=120, follow_text_fill_color="#ff8800")
    assert (got.font, got.scale, got.text[:7], got.label[:7]) == ("Pacifico", usual.scale * 1.2, "#ff8800", "#ff8800")
    assert got.accent == usual.accent and got.scene == usual.scene
    got = look(follow_text_style="Pixel")
    assert got.font == "Press Start 2P" and got.text[:7] == "#ffd866"
    assert look(follow_own_look=True, follow_accent_color="#ff0000").accent[:7] == "#ff0000"  # over a season's own too
    neon = al.style.LOOKS["Neon"] if "Neon" in al.style.LOOKS else next(v for v in al.style.LOOKS.values() if v["custom_look"])
    assert look(**neon, follow_own_look=True, follow_card_color="#112233").card[:7] == "#112233"
    scene = al.event_settings({**base, "follow_text_font": "Pacifico", "follow_scene": al.alert_stage.SCENE_NAMES[1][0]}, event)
    assert not scene.get("own_font")  # a scene draws its own words


def test_a_garden_switch_reads_alert_sounds_one_at_a_time_and_no_more_than_are_kept(monkeypatch):
    """Dew, build 14: four workers decoding alert sounds at once in three of four 1.4-2.6 s waits."""
    import threading

    from sprigcast.store import alerts as al

    reading, most, seen = [0], [0], []
    lock = threading.Lock()

    def read(path):
        with lock:
            reading[0] += 1
            most[0] = max(most[0], reading[0])
        seen.append(path)
        threading.Event().wait(0.01)
        with lock:
            reading[0] -= 1
        return al.np.zeros((4, 2), dtype=al.np.float32)

    monkeypatch.setattr(al, "read_sound", read)
    sounds = al._Sounds()
    paths = [f"s{n}.wav" for n in range(al.SOUNDS_KEPT + 4)]
    monkeypatch.setattr(al, "PRELOAD_AFTER_S", 0.0)
    sounds.preload(["", *paths, paths[0]])
    al._sound_lane().submit(lambda: None).result(5)
    assert most[0] == 1 and seen == paths[:al.SOUNDS_KEPT]
    assert all(sounds.get(p) is not None for p in paths[:al.SOUNDS_KEPT])


def test_sounds_read_ahead_wait_between_and_one_an_alert_needs_goes_first(al, monkeypatch, caplog):
    """Dew, build 16 trial 3: the first load of Main read every alert's sound back to back, and every thread waited
    865 ms with alert-sounds in read_sound."""
    import logging
    import threading
    import time

    order, go = [], threading.Event()

    def read(path):
        if path == "a.wav":
            go.wait(5)  # the first read-ahead is still going when the alert asks for c
        order.append(path)
        return al.np.zeros((4, 2), dtype=al.np.float32)

    monkeypatch.setattr(al, "read_sound", read)
    monkeypatch.setattr(al, "PRELOAD_GAP_S", 0.05)
    monkeypatch.setattr(al, "PRELOAD_AFTER_S", 0.0)
    sounds = al._Sounds()
    with caplog.at_level(logging.INFO, logger=al.log.name):
        sounds.preload(["a.wav", "b.wav", "c.wav"])
        time.sleep(0.05)
        assert sounds.get("c.wav") is None  # asked for now: read on its own, not after a and b
        for _ in range(100):
            if "c.wav" in order:
                break
            time.sleep(0.01)
        assert order == ["c.wav"]
        go.set()
        al._sound_lane().submit(lambda: None).result(5)
    assert order == ["c.wav", "a.wav", "b.wav"]
    assert sounds.get("c.wav") is not None and sounds.get("b.wav") is not None
    assert "alert sounds: 2 read ahead in" in caplog.text and "(1 asked for by an alert first)" in caplog.text


def test_a_garden_switch_is_over_before_its_sounds_are_read(al, monkeypatch):
    """Dew, build 17: the first switch to Main read seven sounds in the middle of its own start. An alert that comes
    meanwhile still has its sound at once."""
    import time

    read = []
    monkeypatch.setattr(al, "read_sound", lambda path: read.append(path) or al.np.zeros((4, 2), dtype=al.np.float32))
    monkeypatch.setattr(al, "PRELOAD_AFTER_S", 0.4)
    monkeypatch.setattr(al, "PRELOAD_GAP_S", 0.0)
    sounds = al._Sounds()
    sounds.preload(["a.wav", "b.wav"])
    sounds.get("b.wav")
    for _ in range(30):
        if read:
            break
        time.sleep(0.01)
    assert read == ["b.wav"]
    al._sound_lane().submit(lambda: None).result(5)
    assert read == ["b.wav", "a.wav"]


def test_a_refunded_redeem_shows_no_alert(al, monkeypatch):
    """(user 2026-12-31) "when i redeemed roll call, and it said i already redeemed it the overlay still showed on
    screen that it was done": a redeem its plugin turns down has no Points card, whichever hears it first."""
    from sprigcast import community

    monkeypatch.setattr(community, "twitch_call", lambda *a: None)
    ours, kick = community.OwnReward("Roll Call", 100), community.KickReward("Roll Call", 100, key="test:kick")
    monkeypatch.setattr(community, "_REWARDS", [ours, kick])
    ours.id, kick.id = "R", "K"
    source = create_source("alerts", "a", {"kick_redeem_on": True})
    clock = [100.0]
    monkeypatch.setattr(al.time, "monotonic", lambda: clock[0])
    shown = lambda: (lambda s: s and s.event.ref)(source._next(clock[0]))  # noqa: E731

    assert source.offer(ev("redeem", reward="Roll Call", reward_id="R", ref="again"))
    assert shown() is None  # its plugin hasn't answered yet
    ours.settle("again", False)
    clock[0] += 1
    assert shown() is None and not source._waiting

    kick.settle("kick-again", False)  # the plugin heard it first
    source.offer(StreamEvent("redeem", "kick", user="Fern", user_id="1", reward="Roll Call", reward_id="K", ref="kick-again"))
    source.offer(ev("redeem", reward="Roll Call", reward_id="R", ref="first"))
    ours.settle("first", True)
    clock[0] += 1
    assert shown() == "first"  # one that counts shows as before, and the refunded one before it held nothing up

    clock[0] += 60
    shown()
    clock[0] += 5
    source.offer(ev("redeem", reward="Hydrate", reward_id="other", ref="o"))  # another app's: at once
    assert shown() == "o"
