"""The engine's sound mixer (audio/native_mixer.py) against the same sums written out in numpy (plain_mixer.py): the
same blocks for the same sounds, block by block. Run unclocked (NativeMixer.tick), so each tick mixes one block."""

from __future__ import annotations

import numpy as np
import pytest
from test_native_media import (
    player_lib,  # noqa: F401 (builds or finds the engine's media library)
)

from sprigcast.audio import listen
from sprigcast.audio.mixer import BLOCK, Ducking
from sprigcast.audio.native_mixer import SYSTEM_NAME, NativeMixer
from tests.plain_mixer import PlainMixer


class Fake:
    def __init__(self, sid, values, kind="audio_output", name="", gain=1.0, **settings):
        self.id, self.kind, self.gain, self.name = sid, kind, gain, name
        self.values = values
        self.settings = settings
        self.n = 0

    def read_block(self, n):
        rng = np.random.default_rng(hash((self.id, self.n)) & 0xFFFF)
        self.n += 1
        return (rng.standard_normal((n, 2)) * self.values).astype(np.float32)


def both(make_sources, tracks, ticks, setup=None, between=None):
    """Runs the same sounds through the plain sums and the engine's mixer; returns both taps' blocks."""
    out = []
    for kind in (PlainMixer, NativeMixer):
        mixer = PlainMixer() if kind is PlainMixer else NativeMixer(lambda levels: None, clocked=False)
        try:
            sources = make_sources()
            mixer.set_sources(sources)
            got, monitor = [], []
            mixer.add_tap(got.append, tracks)
            mixer.add_monitor_tap(monitor.append)
            if setup:
                setup(mixer)
            for i in range(ticks):
                if between:
                    between(mixer, sources, i)
                mixer.tick()
            out.append((got, monitor, mixer.duck_gain))
        finally:
            if kind is NativeMixer:
                mixer._engine.close()
    return out


def same(a, b, tol=2e-6):
    a, b = np.asarray(a), np.asarray(b)
    assert a.shape == b.shape
    assert np.max(np.abs(a - b)) <= tol, float(np.max(np.abs(a - b)))


@pytest.mark.usefixtures("player_lib")
def test_tracks_volume_mono_balance_delay_and_the_monitor_mix_are_right():
    def sounds():
        return [Fake("game", 0.1, name="Game", balance=-0.5, track4=True),
                Fake("spotify", 0.2, name="Spotify", gain=0.5, monitor=True),
                Fake("mic", 0.3, kind="audio_input", name="Mic", mono=True, delay_ms=30),
                Fake("me", 0.05, monitor="only")]

    (py, py_mon, _), (nat, nat_mon, _) = both(sounds, ("stream", "recording", "vod", "voice", "track4"), 8)
    assert len(py) == len(nat) == 8
    for a, b in zip(py, nat):
        for x, y in zip(a, b):
            same(x, y)
    for a, b in zip(py_mon, nat_mon):
        same(a, b)


@pytest.mark.usefixtures("player_lib")
def test_ducking_and_sound_per_bloom_are_right():
    def sounds():
        return [Fake("mic", 0.3, kind="audio_input", name="Mic"), Fake("music", 0.3, name="Music")]

    def setup(mixer):
        mixer.set_ducking(Ducking(enabled=True, amount_db=-12.0, threshold_db=-40.0, attack_ms=50.0,
                                  release_ms=300.0, hold_ms=100.0))

    def between(mixer, sources, i):
        if i == 10:
            sources[0].values = 0.0  # stops talking: the music comes back up
        if i == 4:
            mixer.bloom_out = frozenset({"music"})
        if i == 20:
            mixer.bloom_out = frozenset()

    (py, _, py_duck), (nat, _, nat_duck) = both(sounds, ("stream",), 30, setup, between)
    for a, b in zip(py, nat):
        same(a, b, tol=2e-5)
    assert nat_duck == pytest.approx(py_duck, abs=1e-4) and py_duck < 1.0


@pytest.mark.usefixtures("player_lib")
def test_a_sound_ducking_leaves_alone_keeps_its_level_and_never_leads():
    """duck_keep (Settings > Audio > Ducking, 2026-12-16): the sound neither goes down under a voice nor counts as
    one."""
    def sounds():
        return [Fake("mic", 0.3, kind="audio_input", name="Mic"), Fake("music", 0.3, name="Music"),
                Fake("alerts", 0.2, name="Alerts", duck_keep=True),
                Fake("cam", 0.3, kind="audio_input", name="Cam mic", duck_voice=False, duck_keep=True)]

    def setup(mixer):
        mixer.set_ducking(Ducking(enabled=True, amount_db=-12.0, threshold_db=-40.0, attack_ms=50.0,
                                  release_ms=300.0, hold_ms=100.0))

    def between(mixer, sources, i):
        if i == 0:
            sources[0].values = 0.0  # the mic is quiet: a loud kept sound doesn't duck the music
        if i == 6:
            sources[0].values = 0.3  # talks: the music goes down, the kept ones don't

    (py, _, py_duck), (nat, _, nat_duck) = both(sounds, ("stream",), 20, setup, between)
    for a, b in zip(py, nat):
        same(a, b, tol=2e-5)
    assert nat_duck == pytest.approx(py_duck, abs=1e-4) and py_duck < 0.5
    for _, _, quiet_duck in both(sounds, ("stream",), 6, setup, between):
        assert quiet_duck == pytest.approx(1.0)  # kept sounds alone never lead


@pytest.mark.usefixtures("player_lib")
def test_the_clean_track_leaves_out_hidden_sounds():
    def sounds():
        return [Fake("game", 0.1, name="Game"), Fake("alert", 0.2, name="Alert")]

    def setup(mixer):
        mixer.clean_out = frozenset({"alert"})

    (py, _, _), (nat, _, _) = both(sounds, ("recording", "clean"), 3, setup)
    for a, b in zip(py, nat):
        same(a[0], b[0])
        same(a[1], b[1])


@pytest.mark.usefixtures("player_lib")
def test_levels_reach_the_meters_and_a_plugin_hears_the_mix():
    reports = []
    heard = []
    mixer = NativeMixer(reports.append, clocked=False)
    try:
        mixer.set_sources([Fake("game", 0.1, name="Game"), Fake("mic", 0.2, kind="audio_input", name="Mic")])
        listen.add(listen.MIX, heard.append)
        for _ in range(6):
            mixer.tick()
        assert reports and {"game", "mic", "master", "duck"} <= set(reports[-1])
        assert -40 < reports[-1]["mic"][1] < 0
        assert heard and heard[-1].shape == (BLOCK, 2)
    finally:
        listen.remove(listen.MIX, heard.append)
        mixer._engine.close()


@pytest.mark.usefixtures("player_lib")
def test_a_sound_that_fails_is_silent_and_the_rest_go_on():
    class Broken(Fake):
        def read_block(self, n):
            raise RuntimeError("unplugged")

    got = []
    mixer = NativeMixer(lambda levels: None, clocked=False)
    try:
        mixer.set_sources([Broken("bad", 0.1), Fake("ok", 0.0, name="Game")])
        mixer.add_tap(got.append, ("stream",))
        mixer.tick()
        mixer.tick()
        assert len(got) == 2 and np.allclose(got[-1], 0.0)
        mixer.set_sources([])  # gone: let go of in the engine too
        mixer.tick()
        assert mixer._known == {}
    finally:
        mixer._engine.close()


def test_clocked_a_file_plays_straight_from_its_player_and_closing_the_player_is_safe(player_lib, tmp_path):  # noqa: F811
    """The engine reads a sound file's player itself (no Python per block); the player closing while the mixer
    runs unlinks it first (MediaPlayer.before_close), never a read of a freed player."""
    import time

    import av

    from sprigcast import sprigcore

    path = tmp_path / "tone.wav"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("pcm_s16le", rate=48000, layout="stereo")
        t = np.arange(48000) / 48000
        wave = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        pcm = (np.stack([wave, wave], axis=0) * 32767).astype(np.int16)
        frame = av.AudioFrame.from_ndarray(pcm.reshape(1, -1), format="s16", layout="stereo")
        frame.sample_rate = 48000
        for packet in stream.encode(frame):
            out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)

    class FileSound:
        id, kind, name, gain, settings, asleep, audio_chain = "file", "media", "Tone", 1.0, {}, False, None

        def __init__(self):
            self.player = sprigcore.MediaPlayer(playing=True)
            self.player.set_file(str(path), False, True)
            self.player.control(sprigcore.MEDIA_START)
            self.blocks_read = 0

        def native_sound(self):
            return self.player

        def read_block(self, n):  # only while not linked
            self.blocks_read += 1
            return np.zeros((n, 2), np.float32)

    got = []
    sound = FileSound()
    mixer = NativeMixer(lambda levels: None)
    try:
        mixer.set_sources([sound])
        mixer.add_tap(got.append, ("stream",))
        mixer.start()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not any(np.abs(b).max() > 0.2 for b in got):
            time.sleep(0.02)
        assert any(np.abs(b).max() > 0.2 for b in got)
        assert sound.blocks_read == 0  # never through Python
        sound.player.close()  # while the mixer runs
        time.sleep(0.2)
    finally:
        mixer.stop()


def test_a_player_closing_after_its_sound_left_the_mixer_asks_nothing(player_lib, tmp_path, caplog):  # noqa: F811
    """Adding or editing a media leaf makes its sound again: the old sound leaves the mixer, and its player closes
    a little later. That close asked the mixer to let go of a sound it no longer had, and the engine logged
    "sc_mixer_source_media: no such sound" (PC, 2026-11-20). A sound that moved on to another player is left alone
    too; the one still reading the player is let go of."""
    import logging

    from sprigcast import sprigcore

    class FileSound:
        kind, name, gain, settings, asleep, audio_chain = "media", "Tone", 1.0, {}, False, None

        def __init__(self, sid):
            self.id = sid
            self.player = sprigcore.MediaPlayer(playing=False)

        def native_sound(self):
            return self.player

        def read_block(self, n):
            return np.zeros((n, 2), np.float32)

    mixer = NativeMixer(lambda levels: None, clocked=False)
    calls = []
    real = mixer._engine.link_media
    mixer._engine.link_media = lambda sid, player, asleep=False: (calls.append((sid, player)), real(sid, player, asleep))
    try:
        gone, moved, kept = FileSound("gone"), FileSound("moved"), FileSound("kept")
        mixer.set_sources([gone, moved, kept])
        mixer.tick()
        ids = {s.obj.id: s.id for s in mixer._known.values()}
        old_player = moved.player
        moved.player = sprigcore.MediaPlayer(playing=False)
        mixer.set_sources([moved, kept])  # "gone" leaves the mixer; "moved" reads its new player
        mixer.tick()
        calls.clear()
        with caplog.at_level(logging.WARNING):
            gone.player.close()
            old_player.close()
            assert calls == []  # nothing asked for sounds that no longer read those players
            kept.player.close()
            assert calls == [(ids["kept"], None)]  # the one still reading it is let go of first
        assert "no such sound" not in caplog.text
        moved.player.close()
    finally:
        mixer._engine.close()


def test_sounds_that_ran_dry_are_summed_up_in_the_log(caplog):
    """Viewers heard choppy voice live (PC, 2026-11-21) and the log said nothing about sound: a sound the mixer
    found empty (its next block hadn't come) is now counted and logged every 30 s, when it happened 3+ times."""
    import logging

    mixer = NativeMixer.__new__(NativeMixer)  # only the counting, no engine
    with caplog.at_level(logging.WARNING):
        assert mixer._note_short({"Mic": 5, "Music": 0}, now=0.0) is None  # the counts so far are the baseline
        assert mixer._note_short({"Mic": 9, "Music": 1}, now=10.0) is None
        line = mixer._note_short({"Mic": 12, "Music": 2}, now=31.0)
        assert line == "sound ran dry (gaps you hear) in the last 30 s: Mic 7 times"  # Music twice: a pause
        assert mixer._note_short({"Mic": 12, "Music": 2}, now=62.0) is None  # nothing new
        # a capture card with no signal: silent all along, so its gaps aren't heard and aren't said
        mixer._note_short({"Card": 0, "Mic": 12}, now=63.0, loud={"Card": -120.0, "Mic": -20.0})
        line = mixer._note_short({"Card": 9, "Mic": 16}, now=94.0, loud={"Card": -120.0, "Mic": -18.0})
        assert line is not None and "Mic 4 times" in line and "Card" not in line
    assert "Mic 7 times" in caplog.text
    # a web page's sound comes in bursts: its dry spells are said apart, as information, with no "gaps you hear"
    caplog.clear()
    with caplog.at_level(logging.INFO):
        mixer._note_short({"browser-2": 0, "Mic": 16}, now=95.0)
        assert mixer._note_short({"browser-2": 5, "Mic": 16}, now=126.0, bursts={"browser-2"}) is None
    told = [r for r in caplog.records if "browser-2 5 times" in r.getMessage()]
    assert len(told) == 1 and told[0].levelno == logging.INFO and "gaps you hear" not in told[0].getMessage()
    # a sound the engine captures says how fast its device really delivers, and what Windows said it lost
    mixer._capture_now = {"Elgato sound": (100.0, 48_000 * 100, 2, 48000, 2)}
    then = {"Elgato sound": (70.0, 48_000 * 70, 0, 48000, 2)}
    assert mixer._capture_note("Elgato sound", then) == (" (engine capture, 48000 Hz 2 ch: delivered 48,000 a second"
                                                   f" of 48,000, 2 lost by {SYSTEM_NAME})")
    assert mixer._capture_note("Mic", {}) == ""


def test_desktop_sound_that_stopped_is_not_called_gaps(caplog):
    """"sound ran dry (gaps you hear): desktop-audio 4 times ... 0 lost by Windows" as a video ended (Dew, 0.7 build
    13): Windows sends nothing while nothing plays."""
    import logging

    def dry(seconds_that_came: float, lost: int = 0, played: bool = True) -> str | None:
        mixer = NativeMixer.__new__(NativeMixer)
        mixer._capture_played = {"desktop-audio"} if played else set()
        mixer._capture_now = {"desktop-audio": (10.0, 480_000, 0, 48000, 2)}
        mixer._note_short({"desktop-audio": 0}, now=0.0)
        mixer._note_short({"desktop-audio": 0}, now=31.0)  # a window ends: what had come by then
        mixer._capture_now = {"desktop-audio": (40.0, 480_000 + int(48_000 * seconds_that_came), lost, 48000, 2)}
        return mixer._note_short({"desktop-audio": 4}, now=62.0, loud={"desktop-audio": -15.0})

    with caplog.at_level(logging.INFO):
        assert dry(4.0) is None  # 26 of the 30 s never came, none lost: nothing played
    assert "sound stopped and started" in caplog.text and "gaps you hear" not in caplog.text
    assert "delivered 48,000 a second" in dry(30.0)  # it all came, late: real gaps
    assert "1 lost" in dry(4.0, lost=1)  # Windows lost some
    assert dry(4.0, played=False)  # a microphone or capture card that sends too little is choppy


def test_python_sounds_ask_the_engine_for_a_cushion_and_voices_do_not():
    from sprigcast.audio import native_mixer as nm

    class Engine:
        def __init__(self):
            self.asked = []

        def cushion(self, sid, frames):
            self.asked.append((sid, frames))

    mixer = nm.NativeMixer.__new__(nm.NativeMixer)
    mixer._engine = Engine()
    mixer._clocked = True

    class Page:
        id, kind, settings = "browser-24", "browser", {}

    class Mic:
        id, kind, settings = "mic-1", "audio_input", {}

    page, mic = nm._Sound(Page(), 1), nm._Sound(Mic(), 2)
    mixer._cushion(page.obj, page)
    mixer._cushion(mic.obj, mic)
    mixer._cushion(page.obj, page)  # asked once
    # A page keeps more than other pushed sounds: a clips page ran dry each time its bloom went on air (2026-11-27).
    assert mixer._engine.asked == [(1, nm.PAGE_CUSHION)] and nm.PAGE_CUSHION > nm.PY_CUSHION

    class AppSound:
        id, kind, settings = "sound-voice", "app_audio", {}

    app = nm._Sound(AppSound(), 3)
    mixer._cushion(app.obj, app)
    assert mixer._engine.asked[-1] == (3, nm.PY_CUSHION)


@pytest.mark.usefixtures("player_lib")
def test_a_plugin_hears_one_sound_after_its_volume_and_its_filters_stay_in_the_engine():
    """PC 2026-12-06: Live captions listening to the mic pulled its filters (and its capture) into Python, and back
    each time it stopped: 91 flips a day. A heard sound now stays in the engine and is handed on from a tap."""
    from sprigcast.core.filters import AudioChain
    from sprigcast.core.scene import Filter

    heard = {"py": [], "nat": []}
    for name, kind in (("py", PlainMixer), ("nat", NativeMixer)):
        mixer = PlainMixer() if kind is PlainMixer else NativeMixer(lambda levels: None, clocked=False)
        mic = Fake("mic", 0.2, kind="audio_input", name="Mic", gain=0.5)
        mic.audio_chain = AudioChain([Filter(id="f-gain", kind="gain", name="Gain", settings={"db": -6.0})])
        listen.add("mic", heard[name].append)
        try:
            mixer.set_sources([Fake("game", 0.1, name="Game"), mic])
            for _ in range(6):
                mixer.tick()
            if kind is NativeMixer:
                sound = mixer._known[id(mic)]
                assert sound.filters is not None  # the engine runs its gain filter while it's heard
        finally:
            listen.remove("mic", heard[name].append)
            if kind is NativeMixer:
                mixer._engine.close()
    assert heard["nat"] and heard["nat"][-1].shape == (BLOCK, 2)
    # the tap hands a block a tick later: compare the blocks both have
    same(heard["py"][0], heard["nat"][0], tol=1e-5)


def test_a_plugins_sound_effects_count_as_bursts():
    """Mallow (Pond Cast on the 24/7 Mac, 0.7 build 4): silent most of the time, a game's effects "ran dry (gaps you
    hear)" each time the whole app was held up a moment. A store plugin's sound is said apart, like a web page's."""
    import types

    from sprigcast.audio.native_mixer import _plugin_effects

    Game = type("PondCast", (), {"__module__": "sprigcast.store.pond_cast"})
    Mic = type("AudioInput", (), {"__module__": "sprigcast.sources.audio_input"})
    assert _plugin_effects(Game()) and not _plugin_effects(Mic()) and not _plugin_effects(types.SimpleNamespace())
    Installed = type("PondCast", (), {"__module__": "sprigcast_plugin_pond_cast"})  # run from the plugins folder
    assert _plugin_effects(Installed())
