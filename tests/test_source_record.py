"""Source record: a second recording without the sources you pick (picture and sound)."""

import time

import numpy as np
import pytest

from sprigcast.audio.mixer import Mixer
from sprigcast.core.scene import Canvas, RecordingSettings, Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.render.engine import Engine


class Fake:
    def __init__(self, sid, value, kind="audio_output", **settings):
        self.id, self.value, self.kind, self.gain, self.name = sid, value, kind, 1.0, sid
        self.settings = settings

    def read_block(self, n):
        return np.full((n, 2), self.value, dtype=np.float32)


def test_clean_track_is_the_recording_without_the_left_out_sounds():
    mixer = Mixer(report=lambda levels: None)
    mixer.set_sources([Fake("game", 0.25), Fake("alerts", 0.5), Fake("bgm", 0.125, tracks=["stream"])])
    mixer.clean_out = frozenset({"alerts"})
    got = []
    mixer.add_tap(got.append, ("recording", "clean"))
    mixer.tick()
    recording, clean = got[0]
    assert recording[0, 0] == pytest.approx(0.75) and clean[0, 0] == pytest.approx(0.25)


class FakeCompositor:
    def __init__(self):
        self.rendered, self.parts = [], {}

    def upload(self, *a):
        pass

    def render(self, canvas, scene, sizes, **kw):
        self.rendered.append((canvas.id, [i.source for i in scene.items if i.visible] if scene else []))

    def read(self, key):
        return key.encode()


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id=i, kind="color", name=i) for i in ("game", "cam", "alerts")],
        scenes=[Scene(id="a", name="A", canvas="h", items=[SceneItem(source=i) for i in ("game", "cam", "alerts")])],
        active_scenes={"h": "a"},
    )


def test_engine_draws_a_copy_without_the_left_out_sources_for_its_taps():
    engine, fake = Engine(_collection()), FakeCompositor()
    engine.previews = frozenset()
    main, clean = [], []
    engine.add_frame_tap("h", main.append)
    engine.add_frame_tap("clean:h", clean.append)
    engine._tick(fake, 10.0)
    assert ("clean:h", ["game", "cam", "alerts"]) not in fake.rendered and not clean  # not asked for yet
    engine.set_clean("h", {"alerts"})
    engine._tick(fake, 10.1)
    assert ("clean:h", ["game", "cam"]) in fake.rendered and ("h", ["game", "cam", "alerts"]) in fake.rendered
    assert clean[0].data == b"clean:h" and main[-1].data == b"h"
    engine.set_clean("h", None)
    fake.rendered.clear()
    engine._tick(fake, 10.2)
    assert [r[0] for r in fake.rendered] == ["h"]


def test_settings_and_the_picker():
    """Which sources a file of its own can be made of."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.recording_cards import SprigsAlone

    QApplication.instance() or QApplication([])
    col = _collection()
    col.sources.append(SourceConfig(id="mic", kind="audio_input", name="Mic"))
    col.sources.append(SourceConfig(id="unused", kind="color", name="Unused"))
    col.sources.append(SourceConfig(id="webcam", kind="camera", name="Webcam"))
    alone = SprigsAlone(col)
    assert [s.id for s in alone.choices] == ["webcam"]
    assert alone.button.isEnabled() and alone.names.text() == "None"


def test_the_old_copy_without_is_read_once_and_dropped():
    """(user 2026-12-15) Leaf Record replaces "copy without"."""
    data = _collection().model_dump(mode="json")
    data["recording"]["source_record"], data["recording"]["source_record_hide"] = True, ["alerts"]
    col = SceneCollection.model_validate(data)
    assert not col.recording.source_record and col.recording.source_record_hide == []


def _leaf_collection():
    col = _collection()
    col.sources += [
        SourceConfig(id="card", kind="camera", name="HD60 X", settings={"width": 64, "height": 36, "fps": 30,
                                                                       "leaf_record": True}),
        SourceConfig(id="card-sound", kind="audio_input", name="HD60 X sound", settings={"capture_of": "card"}),
        SourceConfig(id="webcam", kind="camera", name="Webcam", settings={"width": 32, "height": 18,
                                                                         "leaf_record": True}),
        SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"leaf_records": ["webcam"]}),
        SourceConfig(id="chat", kind="audio_output", name="Discord", settings={"leaf_records": ["webcam"]})]
    return col


def test_each_leaf_records_its_own_sound_or_what_goes_to_it():
    from sprigcast.output import source_record as lr

    col = _leaf_collection()
    assert [s.id for s in lr.recorded_leaves(col)] == ["card", "webcam"]
    assert [s.id for s in lr.sounds_for(col, "card")] == ["card-sound"]  # its own sound, nothing sent to it
    assert [s.id for s in lr.sounds_for(col, "webcam")] == ["mic", "chat"]  # sent in Goes To
    assert lr.sounds_for(col, "game") == []


def test_bitrate_and_how_many_at_once():
    from sprigcast.output.source_record import iso_kbps, iso_max

    assert iso_kbps(1920, 1080, 30) == 8000 and iso_kbps(1920, 1080, 60) == 12000
    assert iso_kbps(640, 360, 30) == 4000 and iso_kbps(3840, 2160, 60) == 40000
    assert iso_max(codec="h264_nvenc") == 3 and iso_max(codec="libx264") == 1


def test_several_sounds_mix_into_one_track_and_a_quiet_one_is_not_waited_for_long():
    from sprigcast.output.source_record import SoundMix

    got = []
    mix = SoundMix(["mic", "chat"], got.append)
    one = np.full((4, 2), 0.25, dtype=np.float32)
    mix.add("mic", one)
    assert got == []  # waits for chat's block
    mix.add("chat", one)
    assert len(got) == 1 and got[0][0, 0] == pytest.approx(0.5)
    for _ in range(SoundMix.WAIT + 1):  # chat left the mix: mic goes on alone after a moment
        mix.add("mic", one)
    assert len(got) > 1 and got[-1][0, 0] == pytest.approx(0.25)


class LeafEngine:
    def __init__(self, sizes=None):
        self.taps, self.sizes = {}, sizes or {}

    def add_source_tap(self, source_id, cb, nv12_size=None, canvas_id=None):
        self.taps.setdefault(source_id, []).append(cb)
        return f"own:{source_id}"

    def remove_source_tap(self, name, cb):
        source_id = name.removeprefix("own:")
        self.taps[source_id].remove(cb)
        if not self.taps[source_id]:
            del self.taps[source_id]

    def source_size(self, source_id):
        return self.sizes.get(source_id)


def test_leaf_record_writes_a_file_per_leaf_with_its_sound(tmp_path):
    pytest.importorskip("av")
    from test_shared_encoder import _audio_tracks

    from sprigcast.audio import listen
    from sprigcast.output.source_record import SourceRecording, WithSourceRecord
    from sprigcast.render.engine import Frame

    col = _leaf_collection()
    engine = LeafEngine()
    rec = SourceRecording.start(engine, col, tmp_path, codec="libx264")
    assert list(engine.taps) == ["card"]  # one at a time on the CPU
    assert [f.source.id for f in rec.files] == ["card"] and rec.skipped == ["Webcam"]
    assert set(listen.LISTENERS) == {"card-sound"}
    start = time.perf_counter()
    for i in range(20):
        for cb in engine.taps["card"]:
            cb(Frame("card", 64, 36, bytes(64 * 36 * 4), start + 0.01 + i / 30))
        for fn in listen.LISTENERS["card-sound"]:
            fn(np.full((1600, 2), 0.25, dtype=np.float32))
        time.sleep(0.005)
    time.sleep(0.3)

    class Main:
        dropped, errors, paths, recorders, paused, elapsed = 0, [], [], [], False, 1.0

        def stop(self):
            pass

    session = WithSourceRecord(Main(), rec)
    assert session.shed(0) == ([], "")
    session.stop()
    assert rec.errors == [] and engine.taps == {} and "card-sound" not in listen.LISTENERS
    assert "HD60 X" in rec.paths[0].name
    assert _audio_tracks(rec.paths[0]) == [("HD60 X sound", 0.25)]


def test_leaf_records_stop_first_when_the_recording_loses_frames():
    from sprigcast.output.source_record import IsoFile, SourceRecording, WithSourceRecord

    class Rec:
        error, dropped, path = None, 0, None
        stopped = False

        def push_audio(self, block):
            pass

        def push_frame(self, frame):
            pass

        def stop(self):
            self.stopped = True

    class Main:
        dropped, errors, paths = 0, [], []

    engine = LeafEngine()
    col = _leaf_collection()
    files = [IsoFile(engine, col.source("card"), [], Rec()), IsoFile(engine, col.source("webcam"), [], Rec())]
    for f in files:
        f.tap = engine.add_source_tap(f.source.id, f.recorder.push_frame)
    main = Main()
    session = WithSourceRecord(main, SourceRecording(files, []))
    assert session.shed(0) == ([], "") and session.shed(0) == ([], "")
    main.dropped = 3
    names, why = session.shed(0)
    assert names == ["HD60 X", "Webcam"] and why == "the recording was losing frames"
    assert all(f.recorder.stopped for f in files) and engine.taps == {}
    assert session.shed(5) == ([], "")  # nothing left to let go


def test_leaf_record_is_set_on_the_leaf_and_its_sounds():
    """(user 2026-12-15) Leaf Record: switched on the leaf, sounds sent from their own Goes To; Recording lists it."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import leaf_record
    from sprigcast.app.recording_cards import SprigsAlone

    QApplication.instance() or QApplication([])
    col = _collection()
    col.sources += [SourceConfig(id="card", kind="camera", name="Cam Link"),
                    SourceConfig(id="card-sound", kind="audio_input", name="Cam Link sound",
                                 settings={"capture_of": "card"}),
                    SourceConfig(id="web", kind="camera", name="Webcam"),
                    SourceConfig(id="mic", kind="audio_input", name="Mic")]
    assert SprigsAlone(col).picked == set()
    for leaf in ("card", "web"):
        leaf_record.set_on(col.source(leaf), True)
    assert not leaf_record.can_record(col.source("mic"))
    col.source("mic").settings["leaf_records"] = ["web"]
    assert [s.id for s in leaf_record.sounds_in(col, "card")] == ["card-sound"]  # nothing sent: its own sound
    assert [s.id for s in leaf_record.sounds_in(col, "web")] == ["mic"]
    assert leaf_record.summary(col) == [("Cam Link", "Cam Link sound"), ("Webcam", "Mic")]
    alone = SprigsAlone(col)
    assert alone.picked == {"card", "web"} and alone.names.text() == "2 picked"
    alone.pick("web", False)
    assert alone.names.text() == "Cam Link" and len(leaf_record.recorded(col)) == 2  # waits for Save
    alone.apply_to(col)
    assert [s.id for s in leaf_record.recorded(col)] == ["card"]
    leaf_record.set_on(col.source("web"), True)
    col.sources.append(SourceConfig(id="desk", kind="display_capture", name="Screen", settings={"leaf_record": True}))
    assert len(leaf_record.recorded(col)) == 3 and not leaf_record.room_for_one_more(col)  # 3 at most, 1 on the CPU

