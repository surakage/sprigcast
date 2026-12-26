"""Live captions (store/live_captions.py): hearing, the words, captions files, the helper's talk, staying quiet."""

import sys
import textwrap
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from sprigcast import plugin_hooks, plugin_store
from sprigcast.core.source import create_source

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def cap(tmp_path):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "live_captions")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    yield sys.modules["sprigcast_plugin_live_captions"]
    plugin_store.remove(tmp_path / "plugins", "live_captions")


def tone(seconds: float, loud: float = 0.2, rate: int = 16_000) -> np.ndarray:
    t = np.arange(int(seconds * rate)) / rate
    return (np.sin(2 * np.pi * 220 * t) * loud).astype(np.float32)


def test_it_is_offered_again_in_the_store():
    assert "live_captions" not in plugin_store.RETIRED
    assert any(p.id == "live_captions" for p in plugin_store.catalog())


def test_a_line_is_handed_on_when_you_pause(cap):
    seg = cap.Segmenter(partial_every=0)
    events = seg.feed(np.zeros(8000, np.float32)) + seg.feed(tone(1.2)) + seg.feed(np.zeros(16_000, np.float32))
    finals = [a for kind, a in events if kind == "final"]
    assert len(finals) == 1 and 1.0 < len(finals[0]) / 16_000 < 2.0


def test_a_click_is_not_a_line(cap):
    seg = cap.Segmenter(partial_every=0)
    events = seg.feed(tone(0.1)) + seg.feed(np.zeros(16_000, np.float32))
    assert events == []


def test_muted_mid_sentence_writes_what_was_said(cap):
    seg = cap.Segmenter(partial_every=0)
    assert seg.feed(tone(1.0)) == []
    assert seg.talking
    finals = seg.flush()
    assert [k for k, _ in finals] == ["final"] and not seg.talking


def test_the_mix_becomes_speech_rate(cap):
    block = np.ones((1024 * 3, 2), np.float32) * 0.5
    out = cap.to_speech_rate(block)
    assert out.shape == (1024,) and np.allclose(out, 0.5)


def test_a_muted_sound_is_not_kept(cap):
    ear = cap.Ear()
    for _ in range(cap.Ear.MUTED_AFTER):
        ear.on_block(np.zeros((1024, 2), np.float32))
    ear.take()
    ear.on_block(np.zeros((1024, 2), np.float32))
    assert ear.muted and ear.take() is None
    ear.on_block(np.full((1024, 2), 0.1, np.float32))
    assert not ear.muted and ear.take().shape == (1024, 2)


def test_a_cleaned_mics_silence_between_words_is_a_pause_not_mute(cap):
    """(the user's PC, 2026-12-25) NVIDIA Broadcast sends exact zeros between words: a short run is quiet, kept for
    the line, so a sentence isn't cut off at every pause."""
    ear = cap.Ear()
    ear.on_block(np.full((1024, 2), 0.1, np.float32))
    for _ in range(10):  # about 0.2 s of exact zeros
        ear.on_block(np.zeros((1024, 2), np.float32))
    assert not ear.muted and ear.take().shape == (11 * 1024, 2)


def test_the_board_keeps_the_newest_and_drops_made_up_words(cap):
    board = cap.Board()
    board.say("Hello there", True, 1.0)
    board.say("Thanks for watching!", True, 2.0)  # what Whisper says to silence
    board.say("how are", False, 3.0)
    assert board.text(3.5, 4.0) == "Hello there how are"
    board.say("how are you", True, 4.0)
    assert board.text(9.0, 4.0) == ""  # quiet for a while: the card clears


def test_after_a_pause_the_card_starts_fresh(cap):
    """Build 47 (user's test): after a pause the old words came back with the new ones."""
    board = cap.Board()
    board.say("How is everybody doing today?", True, 1.0, 4.0)
    board.say("Hello everyone", True, 10.0, 4.0)  # spoken after the card cleared, nobody drew it meanwhile
    assert board.text(10.5, 4.0) == "Hello everyone"
    board.say("this is", False, 11.0, 4.0)
    assert board.text(11.5, 4.0) == "Hello everyone this is"  # no pause: the line goes on
    board.say("this is a test", True, 12.0, 4.0)
    assert board.text(17.0, 4.0) == ""  # drawn while cleared
    board.say("Awesome", True, 18.0, 4.0)
    assert board.text(18.5, 4.0) == "Awesome"
    assert cap.Board().say("kept", True, 1.0) == "kept"  # no hide_after: as before


def test_wrap_keeps_the_last_lines(cap):
    lines = cap.wrap("one two three four five six", lambda s: len(s) <= 9, 2)
    assert lines == ["four five", "six"]


def test_captions_file_beside_the_recording(cap, tmp_path):
    video = tmp_path / "SprigCast 2026-12-05 10-00-00 horizontal.mkv"
    writer = cap.SrtWriter([video])
    writer.add(1.25, 3.5, "Hello chat")
    writer.add(3.0, 3.2, "welcome in")  # overlaps the last: starts after it, and lasts long enough to read
    text = video.with_suffix(".srt").read_text(encoding="utf-8")
    assert text.startswith("1\n00:00:01,250 --> 00:00:03,500\nHello chat\n\n2\n00:00:03,500 --> 00:00:04,300\n")
    assert cap.srt_time(3723.5) == "01:02:03,500"


def test_only_each_pictures_first_file_gets_one(cap, tmp_path):
    session = SimpleNamespace(paths=[tmp_path / "a horizontal.mkv", tmp_path / "a horizontal part 2.mkv",
                                     tmp_path / "a vertical.mkv"])
    assert [p.name for p in cap.first_files(session)] == ["a horizontal.mkv", "a vertical.mkv"]


def test_recordings_are_handed_to_plugins():
    session = SimpleNamespace(paths=[], elapsed=3.0)
    plugin_hooks.output_changed("record", time.monotonic(), session)
    assert plugin_hooks.output_session("record") is session
    plugin_hooks.output_changed("record", None)
    assert plugin_hooks.output_session("record") is None


FAKE = textwrap.dedent('''
    import json, struct, sys
    out = sys.stdout.buffer
    out.write(json.dumps({"ready": True, "load_ms": 5, "system": "fake"}).encode() + b"\\n"); out.flush()
    inp = sys.stdin.buffer
    while True:
        head = inp.read(8)
        if len(head) < 8 or head[:4] != b"SCAU":
            break
        n = struct.unpack("<I", head[4:])[0]
        if n == 0:
            break
        inp.read(n * 4)
        out.write(json.dumps({"text": " heard %d" % n, "ms": 12, "no_speech": 0.01}).encode() + b"\\n"); out.flush()
''')


def fake_helper(tmp_path: Path) -> Path:
    script = tmp_path / "fake_helper.py"
    script.write_text(FAKE)
    if sys.platform == "win32":
        exe = tmp_path / "fake.cmd"
        exe.write_text(f'@"{sys.executable}" -I "{script}" %*\n')
    else:
        exe = tmp_path / "fake"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{script}" "$@"\n')
        exe.chmod(0o755)
    return exe


def test_the_helper_talk(cap, tmp_path):
    helper = cap.Helper(fake_helper(tmp_path), tmp_path / "model.bin", "en")
    try:
        assert helper.alive() and helper.system == "fake"
        text, ms, no_speech = helper.transcribe(np.zeros(16_000, np.float32))
        assert text == " heard 16000" and ms == 12 and no_speech == pytest.approx(0.01)
    finally:
        helper.close()
    assert not helper.alive()


def test_it_listens_only_on_air_and_hears_speech_into_words(cap, tmp_path, monkeypatch):
    from sprigcast.audio import listen

    monkeypatch.setenv(cap.ENV_EXE, str(fake_helper(tmp_path)))
    model = tmp_path / "model.bin"
    model.write_bytes(b"x")
    monkeypatch.setenv(cap.ENV_MODEL, str(model))
    monkeypatch.setattr(listen, "SOUNDS", [("mic-1", "Mic")])
    source = create_source("live_captions", "cc", {})
    assert not listen.LISTENERS.get("mic-1")
    source.start()
    try:
        assert source.ear.on_block in listen.LISTENERS.get("mic-1", ())  # "My mic": the first mic mixed
        speech = np.repeat(tone(1.2, rate=48_000)[:, None], 2, axis=1)
        for i in range(0, len(speech), 1024):
            source.ear.on_block(speech[i:i + 1024])
        for _ in range(40):
            source.ear.on_block(np.full((1024, 2), 1e-5, np.float32))  # a quiet room
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not source.board.done:
            time.sleep(0.05)
        assert source.board.done and source.board.done[0].startswith("heard")
    finally:
        source.sleep()
    assert not listen.LISTENERS.get("mic-1")  # off air: not listening
    source.stop()


def test_off_air_the_speech_model_waits_for_a_voice(cap, tmp_path, monkeypatch):
    # (Dew, 0.7 build 4) the helper took 602 MB off air with nobody speaking
    from sprigcast.audio import listen

    monkeypatch.setenv(cap.ENV_EXE, str(fake_helper(tmp_path)))
    model = tmp_path / "model.bin"
    model.write_bytes(b"x")
    monkeypatch.setenv(cap.ENV_MODEL, str(model))
    monkeypatch.setattr(listen, "SOUNDS", [("mic-1", "Mic")])
    used = [False]
    monkeypatch.setattr(cap, "_in_use", lambda: used[0])

    def until(what, seconds=10.0) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not what():
            time.sleep(0.02)
        return bool(what())

    def say(sound) -> None:
        both = np.repeat(sound[:, None], 2, axis=1).astype(np.float32)
        for i in range(0, len(both), 1024):
            source.ear.on_block(both[i:i + 1024])

    source = create_source("live_captions", "cc", {})
    source.start()
    try:
        assert until(lambda: source.status == "Listening")
        say(np.full(48_000, 1e-5))
        say(tone(0.05, rate=48_000))  # a click
        say(np.full(48_000, 1e-5))
        assert until(lambda: not source.ear.blocks)
        time.sleep(0.6)
        assert source._helper is None and source.status == "Listening"
        say(tone(1.2, rate=48_000))
        assert until(lambda: source._helper is not None)
        say(np.full(48_000, 1e-5))
        assert until(lambda: source.board.done)
        assert int(source.board.done[0].split()[1]) >= 1.2 * cap.RATE  # the words said while it loaded are in it
    finally:
        source.sleep()
        source.stop()
    used[0] = True  # live, recording or on camera: loaded at once, so the first line isn't late
    source = create_source("live_captions", "cc", {})
    source.start()
    try:
        assert until(lambda: source._helper is not None)
    finally:
        source.sleep()
        source.stop()


def test_without_the_helper_it_says_so(cap, monkeypatch, tmp_path):
    monkeypatch.setenv(cap.ENV_EXE, str(tmp_path / "missing"))
    assert cap.helper_path() is None


def test_the_card_draws_the_words(cap):
    image = cap.paint("Hello chat, welcome in", dict(cap.LiveCaptionsSource.defaults), 0.5)
    assert image.width() == cap.W // 2
    assert image.pixelColor(image.width() // 2, image.height() - 10).alpha() > 0
    empty = cap.paint("", dict(cap.LiveCaptionsSource.defaults), 0.5)
    assert empty.pixelColor(empty.width() // 2, empty.height() - 10).alpha() == 0


def test_a_model_stuck_repeating_itself_is_said_once(cap):
    looped = ("And so my fellow Americans ask not what your country can do for you, ask what you can do for your "
              "country. And so my fellow Americans ask not what your country can do for you, ask what you can do for "
              "your country. Ask what you can do for your country. Ask what you can do for your country. Ask what you")
    assert cap.clean(looped) == ("And so my fellow Americans ask not what your country can do for you, ask what you "
                                 "can do for your country.")
    assert cap.clean("go go go team") == "go team"
    assert cap.clean("Hello chat, how are you") == "Hello chat, how are you"


def test_every_caption_style_draws_a_sample(cap):
    """Each ready-made look (V1's tiles, the Style tab's Looks) draws the sample line without listening."""
    from PySide6.QtGui import QImage

    assert set(cap.CAPTION_STYLES) == set(cap.STYLE_NAMES)
    for key, values in cap.CAPTION_STYLES.items():
        assert values["caption_style"] == key and set(values) <= set(cap.LiveCaptionsSource.defaults)
        image = cap.LiveCaptionsSource.sample(values, 0.5)
        assert isinstance(image, QImage) and not image.isNull()
        drawn = sum(1 for x in range(0, image.width(), 8) for y in range(0, image.height(), 8)
                    if image.pixelColor(x, y).alpha())
        assert drawn > 20, key


def test_the_newest_word_and_said_words_are_lit(cap):
    plain = {"text_color": "#ffffff", "word_color": "#ffd400", "word_on": True, "word_fill": False}
    assert cap._colours("one two", "three", plain, "#ffffffff") == [
        ("one", "#ffffffff"), ("two", "#ffffffff"), ("three", "#ffd400ff")]
    fill = {**plain, "word_fill": True}
    assert cap._colours("one two", "three four", fill, "#ffffffff") == [
        ("one", "#ffd400ff"), ("two", "#ffd400ff"), ("three", "#ffffffff"), ("four", "#ffd400ff")]
    assert cap._colours("one", "", {**plain, "word_on": False}, "#ffffffff") == [("one", "#ffffffff")]


def test_words_per_line_and_place(cap):
    assert cap.wrap("a b c d e f g", lambda s: True, 3, per_line=2) == ["c d", "e f", "g"]
    assert cap.wrap("a b c d e f g", lambda s: True, 2) == ["a b c d e f g"]

    def left_edge(place):
        image = cap.paint("hello there", {**cap.LiveCaptionsSource.defaults, "place": place}, 0.5)
        cols = [x for x in range(image.width()) if any(image.pixelColor(x, y).alpha()
                                                        for y in range(0, image.height(), 4))]
        return cols[0], cols[-1], image.width()

    l0, _, width = left_edge("bl")
    _, r1, _ = left_edge("br")
    c0, c1, _ = left_edge("bc")
    assert l0 < 4 and r1 > width - 5 and abs((c0 + c1) / 2 - width / 2) < 6


def test_the_preview_never_listens(cap, monkeypatch):
    calls = []
    monkeypatch.setattr(cap.LiveCaptionsSource, "_listen", lambda self: calls.append(self.id))
    draft = cap.LiveCaptionsSource(cap.DRAFT_ID, dict(cap.LiveCaptionsSource.defaults))
    draft.start()
    draft.wake()
    assert calls == []
    assert draft.video_frame() is not None or draft.video_frame() is not None
    draft.stop()
    film = cap.paint(cap.SAMPLE_SAID, {**cap.LiveCaptionsSource.defaults, **cap.CAPTION_STYLES["film"]}, 0.3,
                     backdrop=cap.BACKDROP)
    assert film.pixelColor(1, 1).alpha() == 255  # the Preview's backdrop: white words never sit on a light pop-up


def test_words_to_know_come_out_spelled_as_written():
    """V1 build 8: "SlothBloom" came out as "Slough Bloom". Near misses of the streamer's own names take the name's
    spelling; ordinary words stay; the model saying back only the names is dropped."""
    from sprigcast.store import live_captions as cap

    known = cap.known_words("SprigCast, SlothBloom, ,")
    assert known == ["SprigCast", "SlothBloom"]
    assert cap.fix_words("welcome to Slough Bloom, everyone", known) == "welcome to SlothBloom, everyone"
    assert cap.fix_words("I stream with spring cast.", known) == "I stream with SprigCast."
    for plain in ("the sloth is blooming", "we spring forward", "I love cats", ""):
        assert cap.fix_words(plain, known) == plain
    assert cap.only_the_prompt("SprigCast, SlothBloom.", known)
    assert not cap.only_the_prompt("hello SprigCast", known)


def test_a_vertical_canvas_gets_its_own_bigger_card(cap):
    """Build 47: on the vertical canvas the wide card's words were tiny (shown at 0.6). Added to a bloom linked to a
    vertical one, captions get a twin there, shaped for it, that shows the same words with nothing listening."""
    from sprigcast.core.scene import SourceConfig
    from test_control_api import _collection

    col = _collection()
    col.sources.append(SourceConfig(id="cc", kind=cap.KIND, name="Live captions", settings={}))
    cls = cap.LiveCaptionsSource
    part = col.own_sprig(col.scene("chat-h"), "cc", cls.own_sprig, "Live captions", cls.own_sprig_corner)
    shapes = {col.canvas(s.canvas).height > col.canvas(s.canvas).width: s for s in col.shapes(part)}
    assert shapes[False].items[0].source == "cc"
    twin_id = shapes[True].items[0].source
    twin = next(s for s in col.sources if s.id == twin_id)
    assert twin.kind == cap.KIND and twin.settings == {"follows": "cc"}

    leader = cls("cc", dict(cls.defaults))
    follower = cls(twin_id, dict(twin.settings))
    assert follower.size == (cap.TALL_W, cap.TALL_H) and leader.size == (cap.W, cap.H)
    calls = []
    leader._listen = lambda: calls.append("leader")
    follower._listen = lambda: calls.append("follower")
    leader.start()
    follower.start()
    assert calls == ["leader"]  # one listener
    leader.board.say("hello there everyone", True, time.monotonic(), 4.0)
    wide = cap.paint("hello there everyone", dict(cls.defaults), 1.0)
    tall = cap.paint("hello there everyone", {**cls.defaults, "_tall": True}, 1.0)
    assert (tall.width(), tall.height()) == (cap.TALL_W, cap.TALL_H)

    def text_height(image):
        rows = [y for y in range(image.height()) if any(image.pixelColor(x, y).alpha() for x in
                                                        range(0, image.width(), 6))]
        return rows[-1] - rows[0]
    # About the wide card's own size in pixels, on a canvas half as wide: bigger for its width, never the ~100 px
    # that ran over the name tags (user 2026-12-17, TALL_TEXT)
    assert 0.8 * text_height(wide) < text_height(tall) < 1.5 * text_height(wide)
    for _ in range(100):
        if follower.video_frame() is not None:
            break
        time.sleep(0.01)
    leader.stop()
    follower.stop()
    assert "cc" not in cap._LEADERS


def test_a_new_sentence_or_a_short_breath_starts_a_fresh_card(cap):
    """Build 48 (Dew and the user): with short gaps the card kept growing with the old words."""
    board = cap.Board()
    board.say("This is the first one.", True, 1.0, 4.0)
    board.say("and the", False, 1.4, 4.0)  # straight on, but the last one ended a sentence
    assert board.text(1.5, 4.0) == "and the"
    board.say("and the second", True, 2.0, 4.0)
    board.say("third", False, 3.6, 4.0)  # a breath of 1.6 s
    assert board.text(3.7, 4.0) == "third"
    board.say("third part", True, 4.0, 4.0)
    board.say("goes on", False, 4.5, 4.0)  # no breath, no sentence end: the line goes on
    assert board.text(4.6, 4.0) == "third part goes on"


def test_sharper_is_a_choice_and_light_stays_the_default(cap):
    """User 2026-12-06: a sharper model, but only as a choice, so captions don't eat up resources."""
    assert cap.LiveCaptionsSource.defaults["speech_model"] == "tiny"
    assert cap.model_for("en") == "en" and cap.model_for("fr") == "multi"
    assert cap.model_for("en", "base") == "base-en" and cap.model_for("fr", "base") == "base-multi"
    assert all(cap.MODELS[w][0].startswith("ggml-base") for w in ("base-en", "base-multi"))


def test_sharper_too_slow_on_this_pc_goes_back_to_light(cap, monkeypatch, tmp_path):
    made = []

    class FakeHelper:
        load_ms, system = 1, ""

        def __init__(self, exe, model, language, words=()):
            made.append(Path(model).name)

        def alive(self):
            return True

        def close(self):
            pass

    monkeypatch.setattr(cap, "Helper", FakeHelper)
    monkeypatch.setattr(cap, "helper_path", lambda: tmp_path / "helper")
    monkeypatch.setattr(cap, "model_ready", lambda which, folder=None: True)
    monkeypatch.setattr(cap, "model_file", lambda which, folder=None: tmp_path / cap.MODELS[which][0])
    source = cap.LiveCaptionsSource("cc", {**cap.LiveCaptionsSource.defaults, "speech_model": "base"})
    source._get_helper(threading.Event())
    assert made == ["ggml-base.en-q5_1.bin"] and source._listening_words() == "Listening"
    source._too_slow = True
    source._get_helper(threading.Event())
    assert made[-1] == "ggml-tiny.en-q5_1.bin" and "Sharper too slow" in source._listening_words()
    source.settings["speech_model"] = "tiny"  # picked again by hand: the next Sharper gets a new try
    source._get_helper(threading.Event())
    assert not source._too_slow


def test_it_rests_when_neither_live_nor_recording_and_comes_back(cap, monkeypatch):
    # (Dew, 0.7 build 3 stream) the captions helper ran on more than an hour after the stream, Ending Soon on screen
    from sprigcast.audio import listen

    monkeypatch.setattr(listen, "SOUNDS", [("mic-1", "Mic")])
    plugin_hooks.output_changed("stream", None)
    plugin_hooks.output_changed("record", None)
    source = create_source("live_captions", "cc", {})
    monkeypatch.setattr(source, "_life", lambda: None)  # no helper: only whether it listens
    source.start()
    try:
        start = source._idle_since
        source.rest_look(start + 60)
        assert source.ear.on_block in listen.LISTENERS.get("mic-1", ())  # a few minutes to try it in Build
        source.rest_look(start + cap.REST_AFTER_S + 1)
        assert not listen.LISTENERS.get("mic-1") and source.status == cap.RESTING
        plugin_hooks.output_changed("record", start + cap.REST_AFTER_S + 2)  # recording: it listens again
        source.rest_look(start + cap.REST_AFTER_S + 3)
        assert source.ear.on_block in listen.LISTENERS.get("mic-1", ())
        plugin_hooks.output_changed("record", None)
        source.rest_look(start + 2 * cap.REST_AFTER_S)  # five more minutes off air after the recording
        assert source.ear.on_block in listen.LISTENERS.get("mic-1", ())
        source.rest_look(start + 2 * cap.REST_AFTER_S + 10)
        assert not listen.LISTENERS.get("mic-1")
        source.wake()  # its bloom shown again: it listens again
        assert source.ear.on_block in listen.LISTENERS.get("mic-1", ())
    finally:
        plugin_hooks.output_changed("record", None)
        source.sleep()
        source.stop()


def test_it_keeps_listening_while_an_app_watches_sprigcast_camera(cap, monkeypatch):
    # (Dew) captions on SprigCast Camera in a Zoom or Discord call must not stop after 5 minutes
    from sprigcast.audio import listen
    from sprigcast.output import virtualcam

    monkeypatch.setattr(listen, "SOUNDS", [("mic-1", "Mic")])
    monkeypatch.setattr(virtualcam, "WATCHED", [True])
    plugin_hooks.output_changed("stream", None)
    plugin_hooks.output_changed("record", None)
    source = create_source("live_captions", "cc", {})
    monkeypatch.setattr(source, "_life", lambda: None)
    source.start()
    try:
        start = source._idle_since
        source.rest_look(start + 6 * 60)
        assert source.ear.on_block in listen.LISTENERS.get("mic-1", ())  # in a call: still listening
        virtualcam.WATCHED[0] = False  # the call ended
        source.rest_look(start + 6 * 60 + cap.REST_AFTER_S + 1)
        assert not listen.LISTENERS.get("mic-1")
    finally:
        source.sleep()
        source.stop()


def test_soft_talking_over_room_noise_is_still_heard(cap):
    """(user 2026-12-25 "sometimes don't register I am talking") a fan or music in the mic at -40 dBFS and a soft
    voice at about -33 dBFS: before, the quiet frames lifted the noise line over the voice and nothing was heard."""
    rng = np.random.default_rng(1)
    seg = cap.Segmenter(partial_every=0)

    def noise(seconds):
        return (rng.standard_normal(int(seconds * 16_000)) * 0.01).astype(np.float32)

    finals = []
    for _ in range(6):  # a minute-ish of room noise with soft lines in it
        for kind, audio in seg.feed(noise(4.0)) + seg.feed(noise(1.5) + tone(1.5, 0.032)) + seg.feed(noise(1.0)):
            finals += [audio] if kind == "final" else []
    assert len(finals) == 6
    assert seg.threshold() <= cap.Segmenter.MOST


def test_a_quick_yes_is_a_line(cap):
    seg = cap.Segmenter(partial_every=0)
    events = seg.feed(np.zeros(8000, np.float32)) + seg.feed(tone(0.25)) + seg.feed(np.zeros(16_000, np.float32))
    assert [k for k, _ in events] == ["final"]


def test_a_real_sentence_whisper_doubts_is_kept(cap):
    assert cap.doubted("", 0.7) and cap.doubted("you", 0.7)
    assert not cap.doubted("okay let's get started", 0.7)
    assert cap.doubted("okay let's get started", 0.9)
    assert not cap.doubted("hi", 0.3)
