"""Voices (core/voices.py, the Voice filter, voice_actions.py): recipes of safe blocks, and viewers' timed voices."""

import json
import time

import pytest

from sprigcast.core import filters as f
from sprigcast.core import voices
from sprigcast.core.scene import Filter


def test_every_built_in_voice_is_its_own():
    assert len(voices.BUILT_IN) == 67
    assert len({v.id for v in voices.BUILT_IN}) == len({v.name for v in voices.BUILT_IN}) == 67
    recipes = {(v.pitch, v.formant, v.mix, tuple(v.graph())) for v in voices.BUILT_IN}
    assert len(recipes) == 67
    for v in voices.BUILT_IN:
        assert v.group in voices.GROUPS and len(v.blocks) <= voices.MAX_BLOCKS
        assert voices.PITCH_RANGE[0] <= v.pitch <= voices.PITCH_RANGE[1]
        assert voices.FORMANT_RANGE[0] <= v.formant <= voices.FORMANT_RANGE[1]
        assert v.shifts or v.blocks, v.id  # none is the plain voice


def test_every_built_in_voice_builds_in_ffmpeg():
    av = pytest.importorskip("av")
    import numpy as np

    block = (np.sin(np.arange(1024) * 0.05)[:, None] * 0.3).astype(np.float32).repeat(2, axis=1)
    for v in voices.BUILT_IN:
        graph = av.filter.Graph()
        last = graph.add_abuffer(sample_rate=48000, format="flt", layout="stereo", time_base="1/48000")
        for name, args in voices.fallback_pitch(v.pitch) + v.graph():
            step = graph.add(name, args) if args else graph.add(name)
            last.link_to(step)
            last = step
        sink = graph.add("abuffersink")
        last.link_to(sink)
        graph.configure()  # raises on a filter or a value FFmpeg refuses
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(block.T.reshape(1, -1, order="F")), "flt", "stereo")
        frame.sample_rate = 48000
        graph.push(frame)


def test_a_block_out_of_range_is_clamped_and_an_unknown_one_dropped():
    assert voices.clean_block({"block": "amovie", "filename": "/etc/passwd"}) is None
    low = voices.clean_block({"block": "low_cut", "hz": 1e9, "extra": "x"})
    assert low == {"block": "low_cut", "hz": voices.BLOCKS["low_cut"][0]["hz"][2]}


def test_a_shared_recipe_never_carries_ffmpeg_text():
    text = json.dumps({"name": "Mine <b>", "pitch": 99, "formant": -99, "mix": 5,
                       "blocks": [{"block": "echo", "delays": [50], "decays": [0.5]},
                                  {"block": "nope"}, {"block": "tone", "hz": "400,amovie=x", "db": 3}] * 9})
    voice = voices.from_json(text)
    assert voice.pitch == voices.PITCH_RANGE[1] and voice.formant == voices.FORMANT_RANGE[0] and voice.mix <= 1
    assert len(voice.blocks) <= voices.MAX_BLOCKS
    assert all("amovie" not in args for _name, args in voice.graph())
    for bad in ("not json", "[]"):  # nothing to read: the plain voice
        assert not voices.from_json(bad).shifts and not voices.from_json(bad).blocks
    again = voices.from_json(json.dumps(voice.to_json()))
    assert again.graph() == voice.graph()


def test_the_voice_filter_gives_the_engine_one_step():
    assert f.filter_kind("voice").english == "Voice"
    offered = {k.kind for k in f.filter_kinds("audio")}
    assert "voice" in offered and "voice_timed" not in offered and f.filter_kind("voice_timed") is not None
    proc = f.VoiceFilter({"voice": "robot"})
    shifts, text = proc.engine_step()
    robot = voices.BY_ID["robot"]
    assert shifts == (robot.pitch, robot.formant, robot.mix)
    assert text.splitlines()[0].split("\t")[0] == robot.graph()[0][0]
    none = f.VoiceFilter({"voice": ""})
    assert none.engine_step() == ((0.0, 0.0, 0.0), "") and none.graph_spec() == []


def test_a_voice_rests_and_a_timed_one_ends(monkeypatch):
    now = 1_800_000_000.0
    monkeypatch.setattr(time, "time", lambda: now)
    resting = f.VoiceFilter({"voice": "robot", "resting_until": now + 5})
    assert resting.voice() is None
    over = f.VoiceFilter({"voice": "robot", "until": now - 1})
    assert over.voice() is None
    on = f.VoiceFilter({"voice": "robot", "until": now + 9})
    assert on.voice().id == "robot"


def test_without_the_engine_step_the_pitch_falls_back():
    proc = f.VoiceFilter({"voice": "deep"})
    names = [name for name, _args in proc.graph_spec()]
    assert names[:2] == ["asetrate", "aresample"] and "atempo" in names


# Viewers' voices ---------------------------------------------------------------------------------------------

pytest.importorskip("PySide6.QtWidgets")

from sprigcast import voice_actions  # noqa: E402
from sprigcast.control.native import ApiError, NativeApi  # noqa: E402
from test_control_api import FakeHost, _collection  # noqa: E402


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = 1000.0

        def later(self, seconds):
            end = self.now + seconds
            while self.due and min(self.due, key=lambda d: d[0])[0] <= end:
                job = min(self.due, key=lambda d: d[0])
                self.due.remove(job)
                self.now = max(self.now, job[0])
                job[1]()
            self.now = end

    c = Clock()
    c.due = []
    monkeypatch.setattr(voice_actions, "_clock", lambda: c.now)
    monkeypatch.setattr(voice_actions, "_later", lambda seconds, run: c.due.append((c.now + max(0.0, seconds), run)))
    monkeypatch.setattr(time, "time", lambda: 1_800_000_000 + c.now)
    voice_actions._line.clear()
    yield c
    voice_actions._line.clear()


@pytest.fixture
def api(clock):
    from sprigcast.control.native import unregister_actions

    voice_actions.register_actions()
    yield NativeApi(FakeHost(_collection()))
    unregister_actions("sprigcast.voice_actions")


def _timed(api, source="mic"):
    return [x for x in api.col.source(source).filters if x.kind == "voice_timed"]


def test_a_voice_goes_on_the_mic_and_comes_off(api, clock):
    out = api.run("voice.set", {"voice": "Robot", "seconds": 10})
    assert out["id"] == "robot" and out["on"] == ["Mic"] and out["startsIn"] == 0
    assert _timed(api)[0].settings["voice"] == "robot" and not _timed(api, "desk")
    assert voice_actions.playing()["voice"] == "Robot"
    clock.later(10.2)
    assert not _timed(api) and voice_actions.playing() is None


def test_the_streamers_own_voice_rests_meanwhile(api, clock):
    mic = api.col.source("mic")
    mic.filters.append(Filter(id="own", kind="voice", name="Voice", settings={"voice": "deep"}))
    api.run("voice.set", {"voice": "helium", "seconds": 5})
    assert mic.filters[0].settings["resting_until"] > time.time() and mic.filters[0].settings["voice"] == "deep"
    clock.later(5.2)
    assert [x.id for x in mic.filters] == ["own"] and not mic.filters[0].settings["resting_until"]


def test_one_at_a_time_then_busy(api, clock):
    assert api.run("voice.set", {"voice": "robot", "seconds": 10})["startsIn"] == 0
    assert api.run("voice.set", {"voice": "ghost", "seconds": 5})["startsIn"] == 10
    assert api.run("voice.set", {"voice": "alien", "seconds": 5})["startsIn"] == 15
    clock.later(10.2)
    assert _timed(api)[0].settings["voice"] == "ghost"
    for _ in range(voice_actions.VOICES_WAITING - 1):
        api.run("voice.set", {"voice": "robot", "seconds": 5})
    with pytest.raises(ApiError) as refused:
        api.run("voice.set", {"voice": "robot", "seconds": 5})
    assert refused.value.code == "busy"
    assert api.run("voice.stop", {}) == {"stopped": True}
    assert not _timed(api) and voice_actions.playing() is None
    clock.later(60)
    assert not _timed(api)


def test_what_it_refuses(api, clock):
    for data, code in (({"voice": "nobody"}, "not_found"), ({"voice": "robot", "seconds": 1}, "bad_request"),
                       ({"voice": "robot", "seconds": True}, "bad_request"),
                       ({"voice": "robot", "source": "Cam"}, "not_allowed")):
        with pytest.raises(ApiError) as refused:
            api.run("voice.set", data)
        assert refused.value.code == code, data
    assert api.run("voice.set", {"voice": "Surprise", "seconds": 5})["id"] in voices.BY_ID
    assert len(api.run("voice.list", {})["voices"]) == 67


def test_a_chat_command_can_change_the_voice(api, clock, monkeypatch):
    from sprigcast import chat_actions, chat_bot, community

    monkeypatch.setattr(community, "window_api", lambda: api)
    assert "voice" in chat_bot.ALSO_KINDS and chat_bot.ACTION_RUNNERS["voice"] is voice_actions.chat_runner
    voice_actions.chat_runner(None, [], target="robot", back_s=20)
    assert _timed(api)[0].settings["voice"] == "robot" and voice_actions.playing()["seconds"] == 20
    for _ in range(voice_actions.VOICES_WAITING):
        voice_actions.chat_runner(None, [], target="surprise")
    with pytest.raises(chat_actions.ActionError, match="waiting"):  # said in chat; the cost goes back
        voice_actions.chat_runner(None, [], target="ghost")
    with pytest.raises(chat_actions.ActionError):
        voice_actions.chat_runner(None, [], target="nobody")
