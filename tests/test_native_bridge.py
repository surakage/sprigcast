"""SPRIGCAST_ENGINE=native: the native engine drawing the previews (render/native_bridge.py) and how the render
thread hands over to it and takes back from it."""

import sys
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from sprigcast import sprigcore
from sprigcast.core.scene import Canvas, Filter, Scene, SceneCollection, SceneItem, SourceConfig, item_key
from sprigcast.render import native_bridge
from sprigcast.render.engine import Engine


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36), Canvas(id="v", width=36, height=64)],
        sources=[
            SourceConfig(id="red", kind="color", name="Red", settings={"color": "#ff0000ff", "width": 8, "height": 8}),
            SourceConfig(id="cam", kind="scene", name="Cam frame", settings={"scene": "p-cam"}),
            SourceConfig(id="inner", kind="scene", name="Badge", settings={"scene": "p-badge"}),
        ],
        scenes=[
            Scene(id="show-h", name="Gaming", canvas="h", items=[SceneItem(source="cam"), SceneItem(source="red")]),
            Scene(id="show-v", name="Gaming (v)", canvas="v", items=[SceneItem(source="cam", scale=0.5)]),
            Scene(id="p-cam", name="Cam frame", canvas="h", kind="part",
                  items=[SceneItem(source="red"), SceneItem(source="inner")]),
            Scene(id="p-badge", name="Badge", canvas="h", kind="part"),
        ],
        active_scenes={"h": "show-h", "v": "show-v"},
    )


def _plain_state(collection, layout):
    return layout, None


def test_the_snapshot_holds_what_is_on_air_and_every_sprig():
    col = _collection()
    draws, parts, shows = native_bridge.snapshot_draws(col, _plain_state)
    keys = [d.key for d in draws]
    assert keys == ["canvas:h", "canvas:v", "part:p-cam", "part:p-badge"]
    assert {d.key: d.size for d in draws}["canvas:v"] == (36, 64)
    assert {d.key: d.size for d in draws}["part:p-cam"] == (64, 36)  # a sprig is drawn at its canvas's size
    assert parts == {("cam", "canvas:h"): "part:p-cam", ("cam", "canvas:v"): "part:p-cam",
                     ("inner", "part:p-cam"): "part:p-badge"}
    assert shows == {"h": "canvas:h", "v": "canvas:v"}


def test_a_switched_off_canvas_or_an_empty_one_shows_nothing():
    col = _collection()
    col.canvases[1].enabled = False
    col.active_scenes.pop("h")
    draws, _parts, shows = native_bridge.snapshot_draws(col, _plain_state)
    assert shows == {"h": None}
    assert not [d for d in draws if d.key.startswith("canvas:")]


def test_a_transitions_outgoing_bloom_is_in_the_snapshot():
    col = _collection()
    old = Scene(id="old", name="Old", canvas="h", items=[SceneItem(source="cam")])
    draws, parts, shows = native_bridge.snapshot_draws(col, _plain_state, {"h": old})
    assert "from:h" in [d.key for d in draws]
    assert parts[("cam", "from:h")] == "part:p-cam"
    assert shows["h"] == "canvas:h"


def test_which_transitions_the_native_engine_draws(monkeypatch):
    from sprigcast.core.scene import Transition
    from sprigcast.render.engine import Running

    def running(kind, began=1.0, stinger=None):
        return Running(None, began, 0.3, Transition(kind=kind), stinger=stinger)

    for kind in ("fade", "slide", "swipe", "wipe", "leaf", "bloom"):
        assert native_bridge.native_transition(running(kind))
    assert native_bridge.native_transition(running("move")) == sprigcore.use_native_move()  # every engine draws it, unless switched off
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_MOVE", "1")
    assert not native_bridge.native_transition(running("move"))  # left to Python, as before
    assert not native_bridge.native_transition(running("stinger", stinger=object()))  # a clip Python decodes
    clip = SimpleNamespace(id="stinger:x", engine_player=object())
    assert native_bridge.native_transition(running("stinger", stinger=clip))  # its clip plays in the engine
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_STINGER", "1")
    assert not native_bridge.native_transition(running("stinger", stinger=clip))
    assert not native_bridge.native_transition(running("fade", began=None))  # waiting for a camera
    spec = sprigcore.transition_spec(Transition(kind="wipe", direction="up", softness=2.0, duration_ms=500), "w")
    assert (spec.mode, round(spec.seconds, 3), tuple(spec.direction), spec.softness) == (4, 0.5, (0.0, -1.0), 1.0)
    assert spec.wipe_map == sprigcore.key("w")
    assert sprigcore.transition_spec(Transition(kind="cut")) is None


def test_a_sprig_is_drawn_as_its_live_state_shows_it():
    col = _collection()

    def state(collection, layout):
        return collection.hide_items(layout, {"red"}), {"inner": 0.5}

    draws, _parts, _shows = native_bridge.snapshot_draws(col, state)
    cam = next(d for d in draws if d.key == "part:p-cam")
    assert [i.source for i in cam.scene.items if i.visible] == ["inner"] and cam.fades == {"inner": 0.5}


# ---- the render thread with a stand-in native engine -----------------------------------------------------------

class FakeCompositor:
    def __init__(self):
        self.rendered, self.parts, self.uploaded = [], {}, []

    def upload(self, source_id, *a):
        self.uploaded.append(source_id)

    def render(self, canvas, scene, sizes, **extra):
        self.rendered.append(canvas.id)

    def read(self, key):
        return b"x"


class FakeNative:
    """Stands in for NativeCanvases: draws every canvas it is shown, and its pictures are always ready."""

    def __init__(self):
        self.failed = False
        self.uploads, self.watching, self.synced = [], {}, 0
        self.outputs, self.python_served, self.clock = {}, [], 0.0
        self.attached = {}
        self.lost = 0
        self.worn_parts, self.lists = set(), []

    def rest(self, source_id):
        pass

    shown_again = rest

    def upload(self, source_id, frame, order, size):
        self.uploads.append(source_id)
        self.upload_sizes = {**getattr(self, "upload_sizes", {}), source_id: size}

    def attach_media(self, source_id, player, held=False):
        if player is not None:
            self.attached[source_id] = player
        else:
            self.attached.pop(source_id, None)
        return player is not None

    def media_size(self, source_id, size):
        self.media_sizes = {**getattr(self, "media_sizes", {}), source_id: size}

    def draw_list(self, name, drawing):
        self.lists.append(name)

    def forget_gone(self, ids):
        pass

    def sync(self, collection, effects, state_view, fading, transitions=None, wipe_picture=None, views=None,
             held=None, move_pieces=None, holds=None, split=frozenset(), worn=None, without=None):
        self.synced += 1
        if without:
            self.without = dict(without)
        self.worn = dict(worn or {})
        self.holds = dict(holds or {})
        self.move_pieces = move_pieces
        self.transitions = dict(transitions or {})
        self.views = dict(views or {})
        self.held = dict(held or {})

    def handles(self, extra):
        return native_bridge.NativeCanvases.handles(self, extra)

    def check(self, now):
        pass

    def draws(self, canvas_id):
        return not self.failed

    def watch(self, canvas_id, size, fps):
        self.watching[canvas_id] = size

    def take(self, canvas_id):
        size = self.watching.get(canvas_id)
        return (b"n" * (size[0] * size[1] * 4), *size) if size else None

    can_share = True

    def output_key(self, size, on_card):
        return native_bridge.NativeCanvases.output_key(self, size, on_card)

    def serves(self, canvas_id, keys):
        return native_bridge.NativeCanvases.serves(self, canvas_id, keys)

    def set_outputs(self, canvas_id, keys, scale="bilinear"):
        self.outputs[canvas_id] = (sorted(set(keys)), scale)

    def pause_outputs(self, canvas_id, keys, scale="bilinear"):
        self.set_outputs(canvas_id, keys, scale)
        self.paused = getattr(self, "paused", 0) + 1

    def take_outputs(self, canvas_id, key):
        self.clock += 1.0  # one frame a tick, each drawn later than the last
        size, on_card = key
        if on_card:
            return [native_bridge.CardFrame(canvas_id, size, self.clock, native_bridge.CardPool(1), 0xABC, 0,
                                            lambda *a: None)]
        return [(b"o" * (size[0] * size[1] * 3 // 2), self.clock)]

    def served(self, canvas_id, size, drawn):
        self.python_served.append((canvas_id, size))

    resets = 0

    stuck = False

    def reset_outputs(self):
        if self.stuck:
            return False
        self.resets += 1
        self.outputs = {}
        return True

    def close(self):
        pass


@pytest.fixture(autouse=True)
def every_tick_works(monkeypatch):
    """These checks count ticks: none of them rests (the checks of resting ask for it themselves)."""
    monkeypatch.setenv("SPRIGCAST_NO_REST", "1")


def _engine():
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36), Canvas(id="v", width=36, height=64)],
        scenes=[Scene(id="a", name="A", canvas="h"), Scene(id="b", name="B", canvas="v")],
        active_scenes={"h": "a", "v": "b"},
    )
    engine = Engine(col)
    engine._native = FakeNative()
    return engine


def _run(engine, fake, seconds=1.0, fps=60):
    for i in range(int(seconds * fps)):
        engine._tick(fake, 10.0 + i / fps)


def test_previews_come_from_the_native_engine_and_python_draws_nothing():
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    _run(engine, fake)
    assert fake.rendered == [] and engine.readbacks == 0
    frame = engine.frames["h"].take()
    assert frame is not None and frame.data[:1] == b"n" and frame.canvas_size == (64, 36)
    assert engine._native.watching == {"h": (64, 36), "v": None}  # an unwatched preview isn't copied back
    assert engine._native.synced == 60


def test_a_full_size_rgba_output_is_still_drawn_by_python_while_the_preview_is_native():
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    got = []
    engine.add_frame_tap("h", got.append)
    _run(engine, fake)
    assert len(got) == 60 and fake.rendered.count("h") == 60
    assert engine.frames["h"].take().data[:1] == b"n"  # the preview is the native engine's
    assert engine._native.outputs["h"] == ([], "bicubic")


def test_the_log_says_when_python_draws_and_when_the_native_engine_takes_the_picture_back(caplog):
    """PC 2026-11-30: Python drew from the moment Filters opened, and nothing in the log said whether the native
    engine ever took the picture back."""
    caplog.set_level("INFO", logger="sprigcast.render.engine")
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    got = []
    engine.add_frame_tap("h", got.append)  # full size RGBA: only Python's compositor makes it
    _run(engine, fake, 0.5)
    assert "Python draws the picture too, for h" in caplog.text
    assert "carries the picture again" not in caplog.text
    engine.remove_frame_tap("h", got.append)
    _run(engine, fake, 11.0)
    assert not engine._python_drew
    assert "the native engine carries the picture again" in caplog.text
    assert caplog.text.count("Python draws the picture too") == 1


def test_recordings_and_streams_take_the_native_engines_frames():
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    big, small = [], []
    engine.add_frame_tap("h", big.append, nv12_size=(64, 36))
    engine.add_frame_tap("h", small.append, nv12_size=(32, 18))
    _run(engine, fake)
    assert fake.rendered == [] and engine.readbacks == 0  # Python draws and copies nothing
    assert len(big) == 60 and len(small) == 60
    assert (big[0].fmt, big[0].width, big[0].height, len(big[0].data)) == ("nv12", 64, 36, 64 * 36 * 3 // 2)
    assert [f.time for f in big] == sorted(f.time for f in big) and big[0].time < big[-1].time
    assert engine._native.outputs["h"] == ([((32, 18), False), ((64, 36), False)], "bicubic")
    assert engine._native.outputs["v"] == ([], "bicubic")


def _build_engine():
    col = _collection()
    col.scenes.append(Scene(id="next-h", name="Chatting", canvas="h", items=[SceneItem(source="cam")]))
    engine = Engine(col)
    engine._native = FakeNative()
    return engine


def test_the_bloom_build_edits_comes_from_the_native_engine():
    """Build with a bloom open that isn't on air: Python's compositor drew it, and with it every sprig in use a
    second time (the imported garden's Build, 86% of the graphics card, 2026-11-19)."""
    engine, fake = _build_engine(), FakeCompositor()
    engine.previews = frozenset({"h", "next:h"})
    engine.preview_sizes = {"next:h": (32, 18)}
    engine.staged = {"h": "next-h"}
    _run(engine, fake, 0.5)
    native = engine._native
    assert fake.rendered == [] and engine.readbacks == 0 and not engine._python_drew
    canvas, scene = native.views["~next:h"]
    assert (canvas.id, scene.id) == ("h", "next-h")
    assert native.watching["view:~next:h"] == (32, 18)  # copied back at the size Build shows it
    frame = engine.frames["next:h"].take()
    assert frame.data[:1] == b"n" and (frame.width, frame.height) == (32, 18) and frame.canvas_size == (64, 36)
    engine.previews = frozenset({"h"})  # Build's preview out of sight: no copy back
    _run(engine, fake, 0.1)
    assert native.watching["view:~next:h"] is None
    engine.staged = {"h": "show-h"}  # the bloom on air is open in Build: its canvas's own picture, no view
    _run(engine, fake, 0.1)
    assert "~next:h" not in native.views and fake.rendered == []


def test_the_sprig_open_in_build_comes_from_the_native_engine():
    engine, fake = _build_engine(), FakeCompositor()
    engine.previews = frozenset({"h", "part"})
    engine.editing_part = "p-cam"
    _run(engine, fake, 0.5)
    native = engine._native
    assert fake.rendered == [] and engine.readbacks == 0 and not engine._python_drew
    canvas, scene = native.views["~part"]
    assert canvas.id == "h" and scene is next(s for s in engine._collection.scenes if s.id == "p-cam")
    assert native.watching["view:~part"] == (64, 36)
    frame = engine.part_frames.take()
    assert frame.canvas_id == "part:p-cam" and (frame.width, frame.height) == (64, 36) and frame.data[:1] == b"n"
    engine.editing_part = None
    _run(engine, fake, 0.1)
    assert "~part" not in native.views


@pytest.mark.parametrize("what", ["sprig", "bloom"])
def test_opening_something_in_build_mid_tick_never_has_python_draw_it(what):
    """The window sets what is open in Build at any moment. Set just after a tick's views went to the engine, that
    tick had Python draw every sprig in use: one frame of 460 ms on the user's PC (Dew, 2026-12-30)."""
    engine, fake = _build_engine(), FakeCompositor()
    engine.previews = frozenset({"h", "part", "next:h"})
    _run(engine, fake, 0.1)
    native, sync, drew = engine._native, engine._native.sync, []

    def opens_now(*args, **kwargs):
        sync(*args, **kwargs)
        if what == "sprig":
            engine.editing_part = "p-cam"
        else:
            engine.staged = {"h": "next-h"}

    native.sync = opens_now
    engine._tick(fake, 11.0)
    drew.append(engine._python_drew)
    native.sync = sync
    for i in range(1, 6):
        engine._tick(fake, 11.0 + i / 60)
        drew.append(engine._python_drew)
    assert not any(drew) and fake.rendered == [] and engine.readbacks == 0
    assert ("~part" if what == "sprig" else "~next:h") in native.views  # the engine's from the next tick on
    got = (engine.part_frames if what == "sprig" else engine.frames["next:h"]).take()
    assert got is not None and got.data[:1] == b"n"


def test_python_still_draws_builds_pictures_when_the_engine_has_no_slot_for_them():
    class Full(FakeNative):
        def draws(self, canvas_id):
            return not canvas_id.startswith("view:")

    class Sprigs(FakeCompositor):
        def render_part(self, part_id, size, scene, sizes, fades=None):
            return part_id

    engine, fake = _build_engine(), Sprigs()
    engine._native = Full()
    engine.previews = frozenset({"h", "next:h"})
    engine.staged = {"h": "next-h"}
    engine._tick(fake, 10.0)
    assert engine._python_drew and "next:h" in fake.rendered
    assert "view:~next:h" not in engine._native.watching


class CardRecorder:
    """Stands in for a Recorder whose NVENC takes frames on the card."""

    def __init__(self):
        self.frames = []

    def wants_gpu_frames(self):
        return True

    def push_frame(self, frame):
        self.frames.append(frame)


def test_an_encoder_on_the_card_gets_the_native_engines_textures():
    engine, fake = _engine(), FakeCompositor()
    card, memory = CardRecorder(), []
    engine.add_frame_tap("h", card.push_frame, nv12_size=(64, 36))
    engine.add_frame_tap("h", memory.append, nv12_size=(64, 36))  # the same size through memory: its own output
    _run(engine, fake, seconds=0.25)
    assert fake.rendered == [] and engine.readbacks == 0
    assert card.frames and all(f.fmt == "gpu" and f.data is None and f.texture == 0xABC for f in card.frames)
    assert (card.frames[0].width, card.frames[0].height, card.frames[0].key) == (64, 36, ("native", 1, 0))
    assert memory and all(f.fmt == "nv12" for f in memory)
    assert engine._native.outputs["h"] == ([((64, 36), False), ((64, 36), True)], "bicubic")
    engine._native.can_share = False  # the card can't: the same recorder gets bytes from then on
    card.frames.clear()
    _run(engine, fake, seconds=0.1)
    assert card.frames and all(f.fmt == "nv12" for f in card.frames)


def test_a_switch_waiting_for_a_camera_keeps_the_engines_outputs(monkeypatch):
    """While a switch waits for a camera the engine draws the bloom held and its outputs go on. Dropped and made
    again each switch, every switch made new texture pools, and the writer on the card keeps each texture it was
    handed: graphics memory grew ~10 MB a minute with a switch every 15 s (PC soak 2026-11-18)."""
    engine, fake = _engine(), FakeCompositor()
    engine.add_frame_tap("h", lambda f: None, nv12_size=(64, 36))
    _run(engine, fake, seconds=0.1)
    kept = engine._native.outputs["h"]
    assert kept[0]
    old = engine._collection.scenes[0]
    engine._waking["h"] = (old, 1e9, set())
    monkeypatch.setattr(engine, "_switch_waits", lambda compositor, canvas_id, now: True)
    seen = []
    for i in range(30):
        engine._tick(fake, 20.0 + i / 60)
        seen.append(engine._native.outputs["h"])
    assert all(o == kept for o in seen)  # never dropped while it waits
    assert engine._native.held == {"h": old}  # the engine draws the bloom held
    monkeypatch.setattr(engine, "_switch_waits", lambda compositor, canvas_id, now: False)
    _run(engine, fake, seconds=0.1)
    assert engine._native.outputs["h"] == kept and engine._native.held == {}


def test_the_bloom_held_is_drawn_in_place_of_the_one_on_air():
    col = SceneCollection(canvases=[Canvas(id="h", width=64, height=36)],
                          scenes=[Scene(id="a", name="A", canvas="h"), Scene(id="b", name="B", canvas="h")],
                          active_scenes={"h": "b"})
    draws, _parts, shows = native_bridge.snapshot_draws(col, _plain_state, held={"h": col.scenes[0]})
    assert [d.scene.id for d in draws] == ["a"] and shows["h"] == native_bridge.canvas_key("h")


def test_outputs_go_back_to_python_while_it_draws_the_canvas(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_MOVE", "1")
    engine, fake = _engine(), FakeCompositor()
    got = []
    engine.add_frame_tap("h", got.append, nv12_size=(64, 36))
    _switch(engine, "move")  # a transition only Python draws
    engine._transitions["h"].began = 10.0
    fake.read_nv12_later = lambda canvas_id, size, tag, now: (b"p", now)
    fake.read_nv12 = lambda canvas_id, size: b"p"
    _run(engine, fake, seconds=0.25)
    assert got and all(f.data == b"p" for f in got)
    # kept (not stopped and made again) while Python draws it: the engine's frames are let go meanwhile
    assert engine._native.outputs["h"] == ([((64, 36), False)], "bicubic") and engine._native.paused > 0
    assert ("h", (64, 36)) in engine._native.python_served


def test_more_output_sizes_than_the_native_engine_has_room_for_stay_with_python():
    keys = [((2 * n, 2 * n), False) for n in range(1, sprigcore.ENGINE_OUTPUTS + 2)]
    fake = FakeNative()
    assert not fake.serves("h", keys) and fake.serves("h", keys[:-1])
    assert not fake.serves("h", [None]) and not fake.serves("h", [])
    assert fake.output_key(None, True) is None and fake.output_key((4, 4), True) == ((4, 4), True)
    fake.can_share = False
    assert fake.output_key((4, 4), True) == ((4, 4), False)


def test_the_virtual_camera_showing_the_bloom_on_air_rides_on_its_canvas():
    engine, fake = _engine(), FakeCompositor()
    engine.set_view("camera", "h", "bloom", "a")
    got = []
    engine.add_frame_tap("view:camera", got.append, nv12_size=(32, 18))
    _run(engine, fake)
    assert fake.rendered == [] and engine.readbacks == 0  # Python draws and copies nothing
    assert len(got) == 60 and got[0].fmt == "nv12" and (got[0].width, got[0].height) == (32, 18)
    assert engine._native.outputs["h"] == ([((32, 18), False)], "bicubic")
    assert engine._native.views == {}  # no slot of its own: the same picture as the canvas


def test_instant_replay_keeping_a_camera_is_drawn_by_the_engine_in_a_slot_of_its_own():
    engine, fake = _engine(), FakeCompositor()
    engine._collection.sources.append(SourceConfig(id="cam", kind="color", name="Cam",
                                                   settings={"width": 8, "height": 8}))
    engine.set_view("replay", "h", "source", "cam")
    got = []
    engine.add_frame_tap("view:replay", got.append, nv12_size=(64, 36))
    _run(engine, fake)
    assert "view:replay" not in fake.rendered and engine.readbacks == 0
    canvas, scene = engine._native.views["replay"]
    assert canvas.id == "h" and [item.source for item in scene.items] == ["cam"]
    assert engine._native.outputs["view:replay"] == ([((64, 36), False)], "bicubic")
    assert len(got) == 60 and all(f.canvas_id == "view:replay" and f.fmt == "nv12" for f in got)
    engine.set_view("replay", None)  # replays off: the engine lets the view go
    engine.remove_frame_tap("view:replay", got.append)
    _run(engine, fake, seconds=0.1)
    assert engine._native.views == {}


def test_a_source_tap_hands_one_source_at_its_own_size_from_a_slot_of_its_own():
    """Source record per source (Root, 2026-12-15): a capture card or camera into a file of its own, at its own size
    with its looks on, drawn by the engine in a slot of its own and nothing drawn when no tap is set."""
    engine, fake = _engine(), FakeCompositor()
    engine._collection.sources.append(SourceConfig(id="card", kind="color", name="Card",
                                                   settings={"width": 47, "height": 20}))
    got = []
    name = engine.add_source_tap("card", got.append, nv12_size=(48, 20))
    assert engine.views[name] == ("h", "own", "card")  # the first enabled canvas's rate
    _run(engine, fake)
    assert not any(r.startswith("view:") for r in fake.rendered) and engine.readbacks == 0
    canvas, scene = engine._native.views[name]
    assert [(item.source, item.x, item.y, item.scale) for item in scene.items] == [("card", 0.0, 0.0, 1.0)]
    assert engine._native.outputs[f"view:{name}"] == ([((48, 20), False)], "bicubic")
    assert got and all(f.canvas_id == f"view:{name}" and f.fmt == "nv12" for f in got)
    # Its own size once the source says it (until then the canvas's, so the scene wakes the source), made even
    canvas, _scene = engine._view_scene(name, {"card": (47, 20)})
    assert (canvas.width, canvas.height) == (48, 20) and canvas.fps == 60
    assert engine._view_scene(name)[0] is canvas  # asked without sizes: the same one
    engine._last_sizes = {"card": (47, 20)}
    assert engine.source_size("card") == (47, 20) and engine.source_size("nope") is None
    engine.remove_source_tap(name, got.append)
    _run(engine, fake, seconds=0.1)
    assert engine._native.views == {} and name not in engine.views


def test_a_projector_watching_a_view_is_drawn_by_the_engine():
    """User 2026-12-01: nothing else may slow SprigCast down the way Filters did. A projector (full-size RGBA, a
    screen) had Python's compositor draw the whole picture every frame; the engine draws it in a slot of its own
    and it is copied back like a preview."""
    engine, fake = _engine(), FakeCompositor()
    engine.set_view("screen", "h", "bloom", "a")
    got = []
    engine.add_frame_tap("view:screen", got.append)  # full-size RGBA: a screen
    _run(engine, fake, seconds=0.25)
    assert set(engine._native.views) == {"screen"}
    assert got and got[-1].data[:1] == b"n" and (got[-1].width, got[-1].height) == (64, 36)
    assert not any(str(r).startswith("view:") for r in fake.rendered)


def test_a_bloom_pictured_off_air_is_the_engines_and_python_draws_nothing():
    """PC 2026-11-21: a screenshot of a bloom off air had Python's compositor draw every sprig of it in one tick (a
    late frame of 35 to 57 ms). Its view is handed to the native engine, which draws it in a slot of its own; the
    screenshot reads it there. Nothing taps it, so Python draws nothing."""
    from types import SimpleNamespace

    engine, fake = _build_engine(), FakeCompositor()
    native = engine._native
    native._slots = {"view:apishot": 2}
    native.engine = SimpleNamespace(_sizes={2: (64, 36)}, read_bgra=lambda slot: b"e" * (64 * 36 * 4))
    assert engine.native_view_ready("apishot") is None  # no such view yet: nothing to wait for
    engine.set_view("apishot", "h", "bloom", "next-h", shot=True)
    assert engine.native_view_ready("apishot") is False  # the engine hasn't taken it yet
    _run(engine, fake, seconds=0.1)
    assert set(native.views) == {"apishot"} and native.views["apishot"][1].id == "next-h"
    assert fake.rendered == [] and engine.native_view_ready("apishot") is True
    data, w, h = engine.native_shot("view:apishot")
    assert (w, h) == (64, 36) and data[:1] == b"e"
    engine.set_view("apishot", None)
    _run(engine, fake, seconds=0.1)
    assert native.views == {} and engine.native_shot("view:apishot") is None and fake.rendered == []


def test_frames_the_engine_let_go_of_count_as_the_recordings_drops():
    from sprigcast.output.recorder import Recorder

    engine, fake = _engine(), FakeCompositor()

    class Counting:
        def __init__(self):
            self.dropped, self.frames = 0, []

        def push_frame(self, frame):
            self.frames.append(frame)

        frames_lost = Recorder.frames_lost
        error, paused_since, _opening = None, None, False
        _stop = SimpleNamespace(is_set=lambda: False)

        def _counts_drops(self):
            return True

    rec = Counting()
    engine.add_frame_tap("h", rec.push_frame, nv12_size=(64, 36))
    engine._native.lost = 4  # every take, the engine let 4 go
    _run(engine, fake, seconds=0.1)
    assert rec.frames and rec.dropped == 4 * len(rec.frames)


def test_the_engine_is_told_how_big_a_color_is():
    """A color's picture is 2 x 2 pixels stretched over its size. Sent without the size, the engine drew a dot:
    a purple 1920 x 1080 Color in a sprig showed nothing in Build or Live (build 44650482934, 2026-11-20)."""
    engine, fake = _engine(), FakeCompositor()
    from sprigcast.sources.color import ColorSource

    engine.previews = frozenset({"h"})
    engine._sources["wall"] = ColorSource("wall", {"color": "#aa00ffff", "width": 1920, "height": 1080})
    engine._collection.scenes[0].items.append(SceneItem(source="wall"))
    _run(engine, fake, seconds=0.2)
    assert engine._native.upload_sizes["wall"] == (1920, 1080)


def test_pictures_go_only_to_the_engine_while_python_draws_nothing():
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    camera = engine._sources["cam"] = EngineVideo()
    camera.engine_player = None  # a camera: Python takes its pictures and hands them on
    engine._collection.scenes[0].items.append(SceneItem(source="cam"))
    _run(engine, fake, seconds=0.5)
    assert engine._native.uploads.count("cam") == 30
    assert fake.uploaded.count("cam") == 1  # the first tick only, before Python knew it draws nothing
    got = []
    engine.add_frame_tap("h", got.append)  # a full-size RGBA tap: Python draws again, with the newest picture
    engine._tick(fake, 20.0)
    assert fake.uploaded.count("cam") == 2 and fake.rendered == ["h"] and engine._held_back == {}
    engine._tick(fake, 20.1)
    assert fake.uploaded.count("cam") == 3  # while it draws, every picture goes to both


def test_a_held_back_picture_that_fails_to_copy_is_let_go_and_the_frame_goes_on():
    """Native simple run (2026-11-18): a held-back Local time picture failed to copy on every tick, the graphics
    restarted once a minute for 5 minutes, and the stream got 0 frames: the same picture was copied again each
    time. Now it's let go; the tick (and the outputs after it) go on, and a sleeping source's picture isn't kept."""
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    camera = engine._sources["cam"] = EngineVideo()
    camera.engine_player = None
    engine._collection.scenes[0].items.append(SceneItem(source="cam"))
    _run(engine, fake, seconds=0.2)
    assert "cam" in engine._held_back
    resting = engine._rest_sources
    engine._rest_sources = lambda compositor, now: None  # it stays asleep for this tick (its bloom went off air)
    camera.asleep = True
    engine._tick(fake, 20.0)
    assert "cam" not in engine._held_back  # asleep: nothing kept for it
    engine._rest_sources = resting
    camera.asleep = False
    _run(engine, fake, seconds=0.1)
    assert "cam" in engine._held_back

    failures = []

    def broken(source_id, *a):  # the held-back picture is broken; the camera's next ones are fine
        if source_id == "cam" and not failures:
            failures.append(source_id)
            raise OSError("exception: access violation reading 0x000002662D259040")

    fake.upload = broken
    got = []
    engine.add_frame_tap("h", got.append)  # Python draws again: the held-back picture is copied, and fails
    engine._tick(fake, 30.0)
    assert failures and engine._held_back == {} and got  # let go, and the frame still reached its tap
    engine._tick(fake, 30.1)
    assert len(got) == 2


def test_an_output_that_gets_no_frames_is_made_again():
    engine, fake = _engine(), FakeCompositor()
    got = []
    engine.add_frame_tap("h", got.append, nv12_size=(64, 36))
    _run(engine, fake, seconds=0.1)
    fake.prune = lambda idle_s=3.0: 2
    engine.refresh_outputs()  # Recorder.check_flow found no frames arriving
    engine._tick(fake, 20.0)
    assert engine._native.resets == 1 and engine._native.outputs["h"] == ([((64, 36), False)], "bicubic")
    engine._tick(fake, 20.1)
    assert engine._native.resets == 1  # once


def test_outputs_are_made_again_only_once_a_stuck_engine_frame_is_going_again():
    """Stuck-frame crash run (2026-11-17): outputs made again under a stuck frame froze the stream for good."""
    engine, fake = _engine(), FakeCompositor()
    engine.add_frame_tap("h", [].append, nv12_size=(64, 36))
    _run(engine, fake, seconds=0.1)
    pruned = []
    fake.prune = lambda idle_s=3.0: pruned.append(idle_s) or 0
    engine._native.stuck = True
    engine.refresh_outputs()
    engine._tick(fake, 20.0)
    engine._tick(fake, 20.1)
    assert engine._native.resets == 0 and 0.0 not in pruned  # waits, and keeps asking
    engine._native.stuck = False
    engine._tick(fake, 20.2)
    assert engine._native.resets == 1 and 0.0 in pruned
    engine._tick(fake, 20.3)
    assert engine._native.resets == 1


class EngineVideo:
    """Stands in for a MediaSource the engine's own player decodes."""

    kind, asleep, channel_order, size, sleeps = "media", False, "RGBA", (8, 8), True

    def __init__(self):
        self.engine_player, self.asked, self.ticked = object(), 0, 0

    def video_frame(self):
        self.asked += 1
        return np.zeros((8, 8, 4), np.uint8)

    def engine_tick(self):
        self.ticked += 1

    def __getattr__(self, name):  # whatever else the render thread asks a source
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


def test_a_camera_on_a_shared_feed_is_laid_out_at_its_own_size():
    """PC 2026-11-21: the HD60 X saved at 720p shared the feed another source opened at 1080p, and the engine drew
    it 1080p big, past its selection border. The render thread tells the engine each such source's own size."""
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})

    class SharedCamera(EngineVideo):
        engine_layout = (1280, 720)

    engine._sources["clip"] = SharedCamera()
    engine._sources["film"] = EngineVideo()
    engine._collection.scenes[0].items += [SceneItem(source="clip"), SceneItem(source="film")]
    _run(engine, fake, seconds=0.2)
    assert engine._native.media_sizes == {"clip": (1280, 720)}  # a plain video isn't touched


def test_the_bridge_tells_the_engine_a_media_size_once():
    from sprigcast.render import native_bridge

    said = []
    bridge = native_bridge.NativeCanvases.__new__(native_bridge.NativeCanvases)
    bridge.failed, bridge._media_sizes = False, {}
    bridge.engine = SimpleNamespace(media_size=lambda source_id, size: said.append((source_id, size)))
    bridge._guard = lambda what, call, *a, **k: call(*a, **k)
    for size in ((1280, 720), (1280, 720), None, None, (0, 0), (640, 360)):
        bridge.media_size("cam", size)
    assert said == [("cam", (1280, 720)), ("cam", None), ("cam", (640, 360))]


def test_a_video_the_engine_plays_never_passes_through_python():
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    video = engine._sources["clip"] = EngineVideo()
    engine._collection.scenes[0].items.append(SceneItem(source="clip"))
    _run(engine, fake, seconds=0.5)
    native = engine._native
    assert native.attached == {"clip": video.engine_player}
    assert video.asked <= 1 and video.ticked >= 29  # only the first tick, before Python knew it draws nothing
    assert "clip" not in native.uploads  # the engine takes them itself
    # Python's compositor draws again (a screenshot): it takes the picture too, the engine keeps taking its own.
    before = video.asked
    engine._python_drew = True
    engine._tick(fake, 20.0)
    assert video.asked == before + 1 and "clip" in fake.uploaded and "clip" not in native.uploads
    # Off screen it sleeps: the engine keeps the picture it has.
    engine._collection.scenes[0].items.clear()
    fake.forget = lambda source_id: None
    engine._tick(fake, 20.1)
    assert video.asleep and native.attached == {}
    engine._collection.scenes[0].items.append(SceneItem(source="clip"))
    # The native engine failed: every picture is Python's again.
    native.failed, before = True, video.asked
    engine._tick(fake, 20.2)
    assert not video.asleep and video.asked == before + 1


def test_a_switch_waiting_on_one_source_leaves_the_engines_videos_alone(monkeypatch):
    """While a switch waited for a picture, every source was copied for Python's compositor again, on every
    canvas: a vertical-only switch cost the streamed horizontal canvas a read-back of its background video each
    frame (PC soak 2026-11-19). Only the sources the switch waits for are copied."""
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    video = engine._sources["clip"] = EngineVideo()
    awaited = engine._sources["cam"] = EngineVideo()
    engine._collection.scenes[0].items += [SceneItem(source="clip"), SceneItem(source="cam")]
    _run(engine, fake, seconds=0.2)
    engine._waking["h"] = (engine._collection.scenes[0], 1e9, {"cam"})
    monkeypatch.setattr(engine, "_switch_waits", lambda compositor, canvas_id, now: True)
    asked, ticked, cam_asked = video.asked, video.ticked, awaited.asked
    for i in range(10):
        engine._tick(fake, 20.0 + i / 60)
    assert video.asked == asked and video.ticked == ticked + 10  # stays with the engine
    assert awaited.asked == cam_asked + 10  # Python's compositor gets the one it waits for


class EngineCapture(EngineVideo):
    """Stands in for a capture the engine does itself: it says when the engine has shown a picture of it."""

    kind, shows = "display_capture", False

    @property
    def engine_shows(self):
        return self.shows


def test_a_switch_waiting_on_an_engine_capture_never_reads_it_back():
    """A switch waiting for a capture had its picture read back from the card and copied to Python's compositor
    every tick, only to learn it had one (PC soak 2026-11-19: display capture 22 to 130 ms on a switch frame).
    The engine's own count of pictures shown ends the wait."""
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    screen = engine._sources["screen"] = EngineCapture()
    engine._collection.scenes[0].items.append(SceneItem(source="screen"))
    _run(engine, fake, seconds=0.2)
    fake.textures = {}
    engine._waking["h"] = (engine._collection.scenes[0], 1e9, {"screen"})
    asked, ticked = screen.asked, screen.ticked
    for i in range(5):
        engine._tick(fake, 20.0 + i / 60)
    assert screen.asked == asked and screen.ticked == ticked + 5  # waited for, and still not read back
    assert "h" in engine._waking and engine._switch_waits(fake, "h", 21.0)
    screen.shows = True
    assert not engine._switch_waits(fake, "h", 21.0)
    engine._tick(fake, 21.0)
    assert "h" not in engine._waking and screen.asked == asked


def test_the_bridge_tells_the_engine_once_which_player_a_source_shows(monkeypatch):
    calls = []

    class Attaching(FakeEngine):
        def attach_media(self, source_id, player):
            calls.append(("attach", source_id, player))

        def forget(self, source_id):
            calls.append(("forget", source_id))

    monkeypatch.setattr(sprigcore, "Engine", Attaching)
    bridge = native_bridge.NativeCanvases(_collection())
    player = object()
    assert bridge.attach_media("clip", player) and bridge.attach_media("clip", player)
    assert not bridge.attach_media("other", None)
    assert calls == [("attach", "clip", player)]
    assert not bridge.attach_media("clip", None)
    assert bridge.attach_media("clip", player)
    bridge.forget_gone([])
    assert calls[1:] == [("attach", "clip", None), ("attach", "clip", player), ("forget", "clip")]
    bridge.failed = True
    assert not bridge.attach_media("clip", player)


def test_a_browser_page_is_attached_by_its_shared_block_and_let_go_the_right_way(monkeypatch):
    calls = []

    class Attaching(FakeEngine):
        def attach_media(self, source_id, player):
            calls.append(("media", source_id, player))

        def attach_shared(self, source_id, name):
            calls.append(("shared", source_id, name))

    monkeypatch.setattr(sprigcore, "Engine", Attaching)
    bridge = native_bridge.NativeCanvases(_collection())
    assert bridge.attach_media("page", "sprigcast-1-1") and bridge.attach_media("page", "sprigcast-1-1")
    assert calls == [("shared", "page", "sprigcast-1-1")]  # an equal name is the same block: told once
    assert bridge.attach_media("page", "sprigcast-2-1")  # the helper restarted: its new block
    player = object()
    assert bridge.attach_media("page", player)  # from a block to a player: the block is let go first
    assert bridge.attach_media("page", "sprigcast-2-1")  # and back: the player is let go first
    assert not bridge.attach_media("page", None)
    assert calls[1:] == [("shared", "page", "sprigcast-2-1"), ("shared", "page", None), ("media", "page", player),
                         ("media", "page", None), ("shared", "page", "sprigcast-2-1"), ("shared", "page", None)]


def test_a_frozen_page_is_held_not_let_go(monkeypatch):
    """Snap's freeze (PC, 2026-11-18): letting go of a page's block left the page waiting for the engine, and it
    made its texture again every 3 s. Frozen, the block stays and is held; thawed, it shows again."""
    calls = []

    class Holding(FakeEngine):
        def attach_shared(self, source_id, name):
            calls.append(("shared", source_id, name))

        def hold_shared(self, source_id, held):
            calls.append(("hold", source_id, held))

        def forget(self, source_id):
            calls.append(("forget", source_id))

    monkeypatch.setattr(sprigcore, "Engine", Holding)
    bridge = native_bridge.NativeCanvases(_collection())
    assert bridge.attach_media("page", "sprigcast-1-1")
    assert bridge.attach_media("page", "sprigcast-1-1", held=True) and bridge.attach_media("page", "sprigcast-1-1",
                                                                                           held=True)
    assert bridge.attach_media("page", "sprigcast-1-1")
    assert calls == [("shared", "page", "sprigcast-1-1"), ("hold", "page", True), ("hold", "page", False)]
    calls.clear()
    assert bridge.attach_media("page", "sprigcast-1-1", held=True)
    bridge.forget_gone([])
    assert "page" not in bridge._held
    calls.clear()
    assert not bridge.attach_media("clip", None, held=True)  # nothing to hold: a player is simply let go
    assert calls == []


def test_a_failed_native_engine_hands_the_previews_back_to_python():
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    engine._native.failed = True
    _run(engine, fake)
    assert 29 <= fake.rendered.count("h") <= 31
    assert engine.frames["h"].take().data == b"x"


def _switch(engine, kind):
    from sprigcast.core.scene import Transition

    new = engine._collection.model_copy(deep=True)
    new.scenes.append(Scene(id="c", name="C", canvas="h"))
    new.active_scenes["h"] = "c"
    new.transition = Transition(kind=kind, duration_ms=500)
    old, engine._collection = engine._collection, new
    engine._start_transitions(old, new)


def test_a_fade_stays_in_the_native_engine():
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    _switch(engine, "fade")
    engine._transitions["h"].began = 10.0
    _run(engine, fake, seconds=0.25)
    assert fake.rendered == []  # Python draws nothing: the native engine runs the fade
    assert "h" in engine._native.transitions


@pytest.mark.skipif(not sprigcore.use_native_move(), reason="SPRIGCAST_NO_NATIVE_MOVE is set")
def test_a_move_transition_is_drawn_by_the_native_engine():
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    _switch(engine, "move")
    engine._transitions["h"].began = 10.0
    _run(engine, fake, seconds=0.25)
    assert fake.rendered == []  # Python draws nothing: the engine works out every frame itself
    assert "h" in engine._native.transitions
    canvas = engine._collection.canvases[0]
    old, new = engine._native.move_pieces(engine._native.transitions["h"], canvas)
    assert isinstance(old, list) and isinstance(new, list)


def test_a_move_transition_is_drawn_by_python_when_asked(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_MOVE", "1")
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    _switch(engine, "move")
    engine._transitions["h"].began = 10.0
    _run(engine, fake, seconds=0.25)
    assert fake.rendered.count("h") >= 7
    assert engine.frames["h"].take().data == b"x"


class _EngineClip:
    """Stands in for render/stinger.py NativeStinger: a clip in the engine's own player."""

    def __init__(self):
        import threading

        self.id, self.duration, self.error, self.channel_order = "stinger:x", 1.0, None, "BGRA"
        self.ready = threading.Event()
        self.ready.set()
        self.engine_player, self.played, self.closed = object(), 0, False

    def play(self):
        self.played += 1

    def frame_at(self, t):
        raise AssertionError("Python read a picture of a clip the engine draws")

    def close(self):
        self.closed = True


def _stinger_switch(engine, monkeypatch, clip, matte="none"):
    from sprigcast.core.scene import Stinger, Transition

    monkeypatch.setattr(engine, "_new_stinger", lambda path, transition, collection: clip)
    monkeypatch.setattr(engine.mixer, "add_extra", lambda player: None)
    monkeypatch.setattr(engine.mixer, "remove_extra", lambda player: None)
    new = engine._collection.model_copy(deep=True)
    new.scenes.append(Scene(id="c", name="C", canvas="h"))
    new.active_scenes["h"] = "c"
    new.transition = Transition(kind="stinger", duration_ms=500,
                                stinger=Stinger(path="clip.webm", cut_ms=400, matte=matte))
    old, engine._collection = engine._collection, new
    engine._start_transitions(old, new)


def test_a_stinger_is_drawn_by_the_native_engine_from_its_player(monkeypatch):
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    clip = _EngineClip()
    _stinger_switch(engine, monkeypatch, clip)
    _run(engine, fake, seconds=0.5)
    assert fake.rendered == []  # Python draws nothing and reads no picture: the engine plays the clip itself
    assert clip.played > 0 and "h" in engine._native.transitions
    assert engine._native.attached.get("stinger:x") is clip.engine_player
    fake.end_transition = fake.forget = lambda key: None
    for i in range(40):  # over (the clip is a second long): it is let go
        engine._tick(fake, 10.5 + i / 60)
    assert clip.closed and "h" not in engine._transitions


def test_a_stinger_waiting_for_its_clip_stays_with_the_native_engine(monkeypatch):
    """Until the clip's first picture is there the engine shows the old bloom; Python's compositor drew it (and
    every sprig) for that wait and took the outputs over, at every switch."""
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    got = []
    engine.add_frame_tap("h", got.append, nv12_size=(64, 36))
    clip = _EngineClip()
    clip.ready.clear()
    _stinger_switch(engine, monkeypatch, clip)
    _run(engine, fake, seconds=0.25)
    native = engine._native
    assert fake.rendered == [] and not engine._python_drew and getattr(native, "paused", 0) == 0
    assert native.held["h"].id == "a" and clip.played == 0
    assert not native_bridge.native_transition(native.transitions["h"])  # not handed to the engine yet
    assert len(got) == 15 and native.outputs["h"][0] == [((64, 36), False)]  # the stream's frames go on
    clip.ready.set()  # the clip is there: the engine draws the transition
    for i in range(6):
        engine._tick(fake, 10.25 + i / 60)
    assert fake.rendered == [] and "h" not in native.held and clip.played > 0
    assert native_bridge.native_transition(native.transitions["h"])


def test_a_stinger_is_drawn_by_python_when_asked(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_STINGER", "1")
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    clip = _EngineClip()
    clip.frame_at = lambda t: None
    _stinger_switch(engine, monkeypatch, clip)
    _run(engine, fake, seconds=0.25)
    assert fake.rendered.count("h") >= 7 and "stinger:x" not in engine._native.attached


def test_a_stinger_hands_the_engine_its_clip_cut_and_matte(monkeypatch):
    from sprigcast.core.scene import Stinger, Transition
    from sprigcast.render.engine import Running

    calls = []

    class Stinging(FakeEngine):
        def transition(self, index, previous, spec):
            calls.append((index, previous, spec))

        def __getattr__(self, name):
            return lambda *a, **k: None

    monkeypatch.setattr(sprigcore, "Engine", Stinging)
    monkeypatch.setattr(native_bridge.native_snapshot, "hand_over", lambda *a, **k: None)
    col = _collection()
    bridge = native_bridge.NativeCanvases(col)
    clip = _EngineClip()
    settings = Transition(kind="stinger", duration_ms=500,
                          stinger=Stinger(path="clip.webm", cut_ms=400, matte="right", matte_only=True))
    running = Running(Scene(id="old", name="Old", canvas="h"), 1.0, 1.5, settings, stinger=clip)
    bridge.sync(col, {}, _plain_state, False, {"h": running})
    (_index, previous, spec), = calls
    assert previous == "from:h" and spec.mode == sprigcore.STINGER_MODE and round(spec.seconds, 3) == 1.5
    assert spec.overlay == sprigcore.key("stinger:x") and round(spec.cut_seconds, 3) == 0.4
    assert sprigcore.STINGER_MATTES[spec.matte] == "right" and spec.matte_only == 1


def test_an_item_frozen_on_its_own_is_drawn_from_a_still_copy(monkeypatch):
    """sync's holds: the engine is asked once per freeze for a copy of the item's source or sprig, the snapshot
    draws that item from it, and the copy goes only after a snapshot that no longer uses it."""
    calls, built = [], []

    class Holding(FakeEngine):
        def hold(self, held_id, source=None, scene=None):
            calls.append(("hold", held_id, source, scene))

        def forget(self, source_id):
            calls.append(("forget", source_id))

        def __getattr__(self, name):
            return lambda *a, **k: None

    def hand_over(engine, snapshot, resources):
        calls.append(("snapshot",))
        built.append(snapshot)

    monkeypatch.setattr(sprigcore, "Engine", Holding)
    monkeypatch.setattr(native_bridge.native_snapshot, "hand_over", hand_over)
    col, fx = _collection(), {}
    bridge = native_bridge.NativeCanvases(col)

    def drawn_from(snapshot, scene_key):
        s = snapshot.struct
        entry = next(s.scenes[i] for i in range(s.scene_count) if s.scenes[i].id == sprigcore.key(scene_key))
        return [(s.items[i].source, s.items[i].part)
                for i in range(entry.first_item, entry.first_item + entry.item_count)]

    bridge.sync(col, fx, _plain_state, False, holds={"show-h/red": ("filter", 1), "show-h/cam": ("filter", 1)})
    sprig = native_bridge.snapshot_draws(col, _plain_state)[1][("cam", "canvas:h")]
    assert calls == [("hold", "hold:show-h/cam:1", None, sprig), ("hold", "hold:show-h/red:2", "red", None),
                     ("snapshot",)]
    assert drawn_from(built[-1], "canvas:h") == [(sprigcore.key("hold:show-h/cam:1"), 0),
                                               (sprigcore.key("hold:show-h/red:2"), 0)]
    assert (sprigcore.key("red"), 0) in drawn_from(built[-1], sprig)  # inside the sprig the source is live
    bridge.sync(col, fx, _plain_state, False, holds={"show-h/red": ("filter", 1), "show-h/cam": ("filter", 1)})
    assert len(built) == 1  # nothing changed: nothing handed over, nothing copied again
    del calls[:]
    bridge.sync(col, fx, _plain_state, False, holds={"show-h/red": ("filter", 2)})  # frozen anew; the sprig let go
    assert calls == [("hold", "hold:show-h/red:3", "red", None), ("snapshot",),
                     ("forget", "hold:show-h/cam:1"), ("forget", "hold:show-h/red:2")]
    assert drawn_from(built[-1], "canvas:h")[1] == (sprigcore.key("hold:show-h/red:3"), 0)
    assert drawn_from(built[-1], "canvas:h")[0][1] == sprigcore.key(sprig)
    del calls[:]
    bridge.sync(col, fx, _plain_state, False)
    assert calls == [("snapshot",), ("forget", "hold:show-h/red:3")] and not bridge._item_holds


@pytest.mark.skipif(not sprigcore.use_native_move(), reason="SPRIGCAST_NO_NATIVE_MOVE is set")
def test_a_move_hands_the_engine_its_pieces_once(monkeypatch):
    """The bridge lays a Move out once, when it starts: every piece with its sprig's drawing or its filters, and
    which old piece each new one moves from (render/move.py pair)."""
    from sprigcast.core.filters import VideoEffects
    from sprigcast.core.scene import Transition
    from sprigcast.render import move
    from sprigcast.render.engine import Running

    calls = []

    class Moving(FakeEngine):
        def move(self, index, previous, seconds, spec):
            calls.append((index, previous, seconds, spec))

        def transition(self, index, previous, spec):
            calls.append((index, previous, spec))

        def __getattr__(self, name):  # the rest of the engine: nothing to check here
            return lambda *a, **k: None

    monkeypatch.setattr(sprigcore, "Engine", Moving)
    monkeypatch.setattr(native_bridge.native_snapshot, "hand_over", lambda *a, **k: None)
    col = _collection()
    bridge = native_bridge.NativeCanvases(col)
    quad = [(0, 0, 0, 0), (8, 0, 1, 0), (0, 8, 0, 1), (8, 8, 1, 1)]
    old = [move.Piece("cam", "cam frame", "cam", "h", quad), move.Piece("red", "red", "red", "h", quad, 0.5)]
    new = [move.Piece("red", "red", "red", "h", quad)]
    running = Running(Scene(id="old", name="Old", canvas="h"), 1.0, 0.4,
                      Transition(kind="move", easing="spring", unmatched="slide"))
    asked = []

    def pieces(r, canvas):
        asked.append((r, canvas.id))
        return old, new

    red = VideoEffects(brightness=0.25)
    for _ in range(3):
        bridge.sync(col, {"red": red}, _plain_state, False, {"h": running}, move_pieces=pieces)
    assert asked == [(running, "h")]  # laid out once
    moves = [c for c in calls if len(c) == 4]
    assert len(moves) == 1
    _index, previous, seconds, spec = moves[0]
    assert previous == "from:h" and seconds == 0.4
    assert (spec.old_count, spec.new_count, spec.effects_count) == (2, 1, 1)
    assert sprigcore.MOVE_EASINGS[spec.easing] == "spring" and sprigcore.MOVE_UNMATCHED[spec.unmatched] == "slide"
    cam, red_old, red_new = spec.pieces[0], spec.pieces[1], spec.pieces[2]
    assert cam.part == sprigcore.key("part:p-cam") and cam.effects == -1  # a sprig drawn whole
    assert red_old.part == 0 and red_old.source == sprigcore.key("red") and abs(red_old.opacity - 0.5) < 1e-6
    assert red_old.effects == red_new.effects == 0 and abs(spec.effects[0].brightness - 0.25) < 1e-6
    assert red_new.paired == 1 and cam.paired == -1
    assert [tuple(red_new.quad[i]) for i in range(4)] == [tuple(map(float, q)) for q in quad]
    bridge.sync(col, {"red": red}, _plain_state, False, {}, move_pieces=pieces)
    assert calls[-1][1:] == (None, None)  # over: stopped


def test_preview_pictures_are_the_size_shown():
    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    engine.preview_sizes = {"h": (32, 18)}
    _run(engine, fake, seconds=0.1)
    assert engine._native.watching["h"] == (32, 18)
    assert engine.frames["h"].take().width == 32


class FakeEngine:
    """Stands in for sprigcore.Engine: remembers the outputs it was set and hands back queued frames."""

    hung = 0

    def __init__(self, **_):
        self.set, self.queue, self.back = [], [], []

    def stats(self):
        return {"rebuilds": 0, "faulted": 0, "hung": self.hung}

    def set_output(self, index, slot, width, height, scale="bilinear", share=False):
        self.set.append((index, slot, width, height) + (("card",) if share else ()))

    def take_output(self, index, slot, width, height):
        return self.queue.pop(0) if self.queue else None

    def take_texture(self, index, slot):
        return self.queue.pop(0) if self.queue else (0, None, 0)

    def give_back(self, index, slot, pool, entry):
        self.back.append((index, slot, pool, entry))

    def device(self):
        return 0x1234, 0

    def close(self):
        pass


def test_a_plugin_with_nothing_to_show_sends_one_dot_at_its_size(monkeypatch):
    from sprigcast.core import painted

    sent = []
    monkeypatch.setattr(sprigcore, "Engine", FakeEngine)
    monkeypatch.setattr(FakeEngine, "upload", lambda self, source, frame, order, size, keep: sent.append(
        (source, frame.shape, size)), raising=False)
    bridge = native_bridge.NativeCanvases(_collection())
    empty = painted.clear_frame(300, 200)
    bridge.upload("a", empty, "RGBA", None)
    bridge.upload("b", empty, "RGBA", (150, 100))  # drawn sharp: its size on the canvas isn't its pixels
    bridge.upload("c", np.zeros((200, 300, 4), np.uint8), "RGBA", None)  # (any other picture goes as it is)
    assert sent == [("a", (1, 1, 4), (300, 200)), ("b", (1, 1, 4), (150, 100)), ("c", (200, 300, 4), None)]


def test_an_output_keeps_its_slot_and_its_frames_never_go_backwards(monkeypatch):
    monkeypatch.setattr(sprigcore, "Engine", FakeEngine)
    bridge = native_bridge.NativeCanvases(_collection())
    bridge._slots["h"] = 0
    big, small, tiny = ((64, 36), False), ((32, 18), False), ((16, 8), False)
    bridge.set_outputs("h", [big, small, big], "area")
    assert bridge.engine.set == [(0, 0, 32, 18), (0, 1, 64, 36)]
    bridge.set_outputs("h", [big, tiny], "area")  # one gone, one new: the kept one isn't touched
    assert bridge.engine.set[2:] == [(0, 0, 0, 0), (0, 0, 16, 8)]
    bridge.engine.queue = [(b"a", 5.0, 0), (b"b", 6.0, 0), (b"c", 7.0, 3)]
    bridge.served("h", (64, 36), 5.5)  # Python handed on a frame drawn at 5.5: the one from 5.0 is let go
    assert bridge.take_outputs("h", big) == [(b"b", 6.0), (b"c", 7.0)]
    assert bridge.output_drops == 3 and bridge.lost == 3 and bridge.take_outputs("h", big) == []
    assert bridge.lost == 0
    assert bridge._late == {"h 64x36": 3}  # the log names the picture ("3 of h 64x36"), not just a count
    assert bridge.take_outputs("h", ((2, 2), False)) == []  # not an output it makes
    bridge.set_outputs("h", [big], "lanczos")  # scaled another way: every output starts over
    assert bridge.engine.set[-3:] == [(0, 1, 0, 0), (0, 0, 0, 0), (0, 0, 64, 36)]
    bridge.set_outputs("h", ())
    assert bridge.engine.set[-1] == (0, 0, 0, 0) and not bridge.failed
    bridge.set_outputs("h", [big])
    bridge.served("h", (64, 36), 9.0)
    bridge.engine.hung, before = 1, len(bridge.engine.set)
    assert bridge.reset_outputs() is False and len(bridge.engine.set) == before  # never under a stuck frame
    bridge.engine.hung = 0
    assert bridge.reset_outputs()  # a feed that stopped: every output starts over, nothing remembered
    assert bridge.engine.set[-1] == (0, 0, 0, 0) and bridge._outputs[0] == {} and bridge._last_out == {}


def test_a_python_drawn_transition_keeps_the_outputs_and_their_textures(monkeypatch):
    """A Move or stinger transition: the recording is unlinked and its frames come from Python meanwhile, but the
    engine's output stays (its texture pool too) and its frames are let go. Dropped and made again each time,
    each transition made a new pool the writer on the card kept (PC soak 2026-11-18)."""
    monkeypatch.setattr(sprigcore, "Engine", FakeEngine)
    monkeypatch.setattr(sprigcore, "com_release", lambda pointer: None)
    bridge = native_bridge.NativeCanvases(_collection())
    bridge._slots["h"] = 0
    card = bridge.output_key((64, 36), True)
    bridge.set_outputs("h", [card])
    unlinked = []
    owner = SimpleNamespace(unlinked=unlinked.append)
    bridge.engine.unlink_output = lambda slot, out: (41, True)
    bridge._links[(0, 0)] = (owner, object(), ("settings",))
    bridge.engine.queue = [(1, (0xA, 7, 2, 5.0), 0), (1, (0xB, 7, 3, 6.0), 0)]
    bridge.pause_outputs("h", [card])
    assert bridge.engine.set == [(0, 0, 64, 36, "card")]  # never stopped and made again: the same textures
    assert unlinked == [41] and (0, 0) not in bridge._links  # the recording takes Python's frames meanwhile
    assert bridge._paused[(0, 0)][0] is owner  # linked again afterwards without saying so again in the log
    assert sorted(bridge.engine.back) == [(0, 0, 7, 2), (0, 0, 7, 3)] and bridge.lost == 0  # let go
    bridge.set_outputs("h", [card])  # the engine draws it again: nothing changes
    assert bridge.engine.set == [(0, 0, 64, 36, "card")]


def test_frames_on_the_card_go_back_to_the_engine_when_let_go(monkeypatch):
    monkeypatch.setattr(sprigcore, "Engine", FakeEngine)
    released = []
    monkeypatch.setattr(sprigcore, "com_release", released.append)
    bridge = native_bridge.NativeCanvases(_collection())
    bridge._slots["h"] = 0
    card = bridge.output_key((64, 36), True)
    assert bridge.encoder_device() == 0x1234
    bridge.set_outputs("h", [card])
    assert bridge.engine.set == [(0, 0, 64, 36, "card")]
    bridge.engine.queue = [(1, (0xA, 7, 2, 5.0), 0), (1, (0xB, 7, 3, 6.0), 1)]
    first, second = bridge.take_outputs("h", card)
    assert (first.fmt, first.texture, first.key, first.time) == ("gpu", 0xA, ("native", 7, 2), 5.0)
    assert first.pool is second.pool and bridge.output_drops == 1  # one pool: an encoder registers each texture once
    del first
    assert bridge.engine.back == [(0, 0, 7, 2)] and released == [0xA]
    bridge.engine.queue = [(-1, None, 0)]  # the card can't draw NV12 textures: outputs go through memory
    assert bridge.take_outputs("h", card) == [] and not bridge.can_share and not bridge.failed
    assert bridge.output_key((64, 36), True) == ((64, 36), False) and bridge.encoder_device() is None
    del second
    assert released == [0xA, 0xB]


def test_an_encoder_opens_on_the_native_engines_device_while_it_draws(monkeypatch):
    from sprigcast.render import gpu_share

    monkeypatch.setattr(sprigcore, "Engine", FakeEngine)
    nvenc = [True]
    monkeypatch.setattr(gpu_share, "_has_nvenc", lambda device: nvenc[0])
    let_go = []
    monkeypatch.setattr(gpu_share, "_release", lambda device: let_go.append(device.value))
    bridge = native_bridge.NativeCanvases(_collection())
    assert gpu_share.native_device() is None
    gpu_share.set_native(bridge)
    try:
        assert gpu_share.native_device().value == 0x1234 and let_go == []
        nvenc[0] = False  # drawing on the built-in chip: NVENC opens on the NVIDIA card instead
        assert gpu_share.native_device() is None and let_go == [0x1234] and bridge.can_share
        nvenc[0] = True
        gpu_share.native_give_up("a check")
        assert gpu_share.native_device() is None and not bridge.can_share
    finally:
        gpu_share.set_native(None)


def test_deliberate_faults_for_the_pc_crash_test(monkeypatch):
    plan = native_bridge.planned_faults
    assert plan(None) == [] and plan("") == [] and plan("nonsense, 9@5, 1@-2, 2@x") == []
    assert plan("3@60") == [(60.0, 3)]
    assert plan("1@30x3, 4@10") == [(10.0, 4), (30.0, 1), (31.0, 1), (32.0, 1)]

    class Faulting(FakeEngine):
        def __init__(self, **_):
            super().__init__()
            self.faults = []

        def debug_fault(self, kind):
            self.faults.append(kind)

        def stats(self):
            return {"rebuilds": 0, "faulted": 0, "hung": 0}

    monkeypatch.setattr(sprigcore, "Engine", Faulting)
    monkeypatch.setenv("SPRIGCAST_ENGINE_FAULT", "3@5x2")
    bridge = native_bridge.NativeCanvases(_collection())
    for second in range(100, 110):
        bridge.check(float(second))
    assert bridge.engine.faults == [3, 3] and not bridge.failed  # at 5 s and 6 s after the first check
    monkeypatch.delenv("SPRIGCAST_ENGINE_FAULT")
    quiet = native_bridge.NativeCanvases(_collection())
    quiet.check(100.0)
    quiet.check(200.0)
    assert quiet.engine.faults == []



def test_previews_eased_by_the_engine_are_said_plainly(monkeypatch, caplog):
    """Oak's frame budget (interface 52) slows the previews so the stream keeps every frame: the status bar's
    tooltip and the stats card say so, as a safeguard at work, not a problem (Root TODO 2026-12-10)."""
    import logging

    caps = iter([0, 15, 15, 0])

    class Budgeting(FakeEngine):
        def stats(self):
            return {"rebuilds": 0, "faulted": 0, "hung": 0, "preview_cap_fps": next(caps, 0)}

    monkeypatch.setattr(sprigcore, "Engine", Budgeting)
    caplog.set_level(logging.INFO, "sprigcast.render.native_bridge")
    bridge = native_bridge.NativeCanvases(_collection())
    seen = []
    for second in range(100, 104):
        bridge.check(float(second))
        seen.append(bridge.preview_cap_fps)
    assert seen == [0, 15, 15, 0]
    said = [r.getMessage() for r in caplog.records if "previews eased" in r.getMessage() or "full speed" in r.getMessage()]
    assert said == ["native engine: previews eased to 15 pictures a second to keep the canvas frames on time",
                    "native engine: previews back to full speed"]  # once each way, not every second


# ---- the real engine (Windows) ------------------------------------------------------------------------------

needs_engine = pytest.mark.skipif(not sprigcore.available(), reason="sprigcore.dll isn't built here")


@needs_engine
def test_the_bridge_draws_a_collection_like_the_device():
    col = SceneCollection(
        canvases=[Canvas(id="h", width=32, height=18)],
        sources=[SourceConfig(id="pic", kind="color", name="Pic", settings={"width": 8, "height": 8})],
        scenes=[Scene(id="a", name="A", canvas="h", items=[SceneItem(source="pic", x=4, y=2, align="top_left")])],
        active_scenes={"h": "a"},
    )
    rng = np.random.default_rng(5)
    pic = rng.integers(0, 256, (8, 8, 4), dtype=np.uint8)
    pic[..., 3] = 255
    bridge = native_bridge.NativeCanvases(col, warp=True)
    try:
        bridge.upload("pic", pic, "RGBA", None)
        bridge.sync(col, {}, _plain_state, False)
        bridge.watch("h", (32, 18), 0)
        import time

        got, deadline = None, time.monotonic() + 3
        while got is None and time.monotonic() < deadline:
            got = bridge.take("h")
            time.sleep(0.01)
        assert got is not None and not bridge.failed
        img = np.frombuffer(got[0], np.uint8).reshape(18, 32, 4)
        assert (img[2:10, 4:12] == pic).all()
        assert (img[0, 0] == 0).all()  # see-through where nothing is
        bridge.set_outputs("h", [((32, 18), False)])
        frames, deadline = [], time.monotonic() + 3
        while not frames and time.monotonic() < deadline:
            frames = bridge.take_outputs("h", ((32, 18), False))
            time.sleep(0.01)
        assert frames and not bridge.failed
        data, drawn = frames[0]
        assert abs(time.perf_counter() - drawn) < 3  # timed by the clock recorders use
        y = np.frombuffer(bytes(data), np.uint8)[:32 * 18].reshape(18, 32)
        luma = 16 + 219 * (pic[..., :3].astype(float) @ [0.2126, 0.7152, 0.0722]) / 255
        assert np.abs(y[2:10, 4:12] - luma).max() <= 1.5 and (y[0] == 16).all()
        # On the card: textures come out (where the device can draw NV12) and go back when let go.
        card = bridge.output_key((32, 18), True)
        bridge.set_outputs("h", [card])
        frames, deadline = [], time.monotonic() + 3
        while not frames and bridge.can_share and time.monotonic() < deadline:
            frames = bridge.take_outputs("h", card)
            time.sleep(0.01)
        assert not bridge.failed and (frames or not bridge.can_share)
        if frames:
            assert frames[0].fmt == "gpu" and frames[0].texture and frames[0].key[0] == "native"
            device = bridge.encoder_device()
            assert device
            sprigcore.com_release(device)
        del frames
    finally:
        bridge.close()


@needs_engine
def test_a_canvas_nobody_takes_a_picture_of_is_not_drawn():
    """The engine drew every canvas 60 times a second, watched or not (the imported garden: two canvases, one
    preview at 30 a second, 71% of the graphics card with nothing going on, 2026-11-19)."""
    import time

    col = SceneCollection(
        canvases=[Canvas(id="h", width=32, height=18), Canvas(id="v", width=18, height=32)],
        scenes=[Scene(id="a", name="A", canvas="h"), Scene(id="b", name="B", canvas="v")],
        active_scenes={"h": "a", "v": "b"},
    )
    bridge = native_bridge.NativeCanvases(col, warp=True)

    def span(seconds):
        before = bridge.engine.stats()
        time.sleep(seconds)
        after = bridge.engine.stats()
        return after["ticks"] - before["ticks"], after["canvas_draws"] - before["canvas_draws"]

    try:
        bridge.sync(col, {}, _plain_state, False)
        time.sleep(0.3)
        ticks, draws = span(0.5)
        assert ticks > 5 and draws == 0  # nobody looks at either canvas: frames go by, nothing is drawn
        bridge.watch("h", (32, 18), 5)
        time.sleep(0.3)
        ticks, draws = span(1.0)
        # A preview at 5 a second: drawn for those pictures only, and since nothing on it changes, kept after the
        # first (drawn again once a second all the same).
        assert 1 <= draws <= 3 and ticks > 3 * draws
        assert bridge.take("h") is not None
        bridge.set_outputs("v", [((18, 32), False)])
        time.sleep(0.3)
        ticks, draws = span(1.0)
        # A recording or stream takes every frame, but nothing on this bloom changes: drawn once, then kept (and
        # drawn again once a second all the same).
        assert ticks > 10 and draws <= 3
        assert not bridge.failed
    finally:
        bridge.close()


@needs_engine
def test_a_still_bloom_is_kept_and_a_moving_one_is_drawn_every_frame():
    """Starting Soon or BRB with nothing moving was drawn again 30-60 times a second, for the same picture."""
    import time

    col = SceneCollection(
        canvases=[Canvas(id="h", width=32, height=18)],
        sources=[SourceConfig(id="pic", kind="color", name="Picture")],
        scenes=[Scene(id="a", name="A", canvas="h", items=[SceneItem(source="pic")])],
        active_scenes={"h": "a"},
    )
    bridge = native_bridge.NativeCanvases(col, warp=True)
    frame = np.zeros((18, 32, 4), np.uint8)

    def span(seconds, moving):
        before = bridge.engine.stats()
        end = time.perf_counter() + seconds
        n, last, gaps = 0, time.perf_counter(), 0.0
        while time.perf_counter() < end:
            if moving:  # a new picture every few ms, as a video or a camera sends them
                n += 1
                frame[:, :, 0] = n % 255
                bridge.upload("pic", frame, "RGBA", (32, 18))
                now = time.perf_counter()
                if now - last > 1 / 60:  # this test was held up (a busy CI machine): frames with nothing new to draw
                    gaps += now - last
                last = now
            time.sleep(0.004)
        after = bridge.engine.stats()
        return after["ticks"] - before["ticks"], after["canvas_draws"] - before["canvas_draws"], int(gaps * 60 + 0.99)

    try:
        bridge.sync(col, {}, _plain_state, False)
        bridge.upload("pic", frame, "RGBA", (32, 18))
        bridge.set_outputs("h", [((32, 18), False)])
        time.sleep(0.3)
        bridge.engine.redraws_take()
        ticks, draws, _ = span(1.0, moving=False)
        assert ticks > 10 and draws <= 3  # kept: drawn again at most once a second
        assert set(bridge.engine.redraws_take()) <= {4}  # only the once-a-second refresh
        bridge.engine.redraws_take()  # start the count afresh
        ticks, draws, without = span(1.0, moving=True)
        assert ticks > 10 and draws >= ticks - 3 - min(without, ticks // 2)  # a picture that changes: drawn every frame, as before
        by = bridge.engine.redraws_take()
        assert abs(sum(by.values()) - draws) <= 2  # every draw is put down to something
        assert next(iter(by)) == sprigcore.key("pic") and by[sprigcore.key("pic")] >= ticks // 2  # the one to blame
        assert bridge.engine.redraws_take() == {}  # taken: the count starts again
        bridge.take_outputs("h", ((32, 18), False))
        got = 0
        for _ in range(10):
            time.sleep(0.05)
            got += len(bridge.take_outputs("h", ((32, 18), False)))
        assert got >= 5  # a stream still gets every frame while the picture is kept
        assert not bridge.failed
    finally:
        bridge.close()


def test_views_take_the_free_canvas_slots_and_give_them_back(monkeypatch, caplog):
    caplog.set_level("INFO", logger="sprigcast.render.native_bridge")
    class Slots(FakeEngine):
        def __init__(self, **_):
            super().__init__()
            self.canvases, self.shows = {}, {}

        def set_canvas(self, slot, width, height):
            self.canvases[slot] = (width, height)

        def show(self, slot, key):
            self.shows[slot] = key

        def transition(self, *a):
            pass

    monkeypatch.setattr(sprigcore, "Engine", Slots)
    monkeypatch.setattr(native_bridge.native_snapshot, "hand_over", lambda *a: None)
    col = _collection()
    bridge = native_bridge.NativeCanvases(col)
    h = col.canvases[0]
    camera = Scene(id="view:replay", name="replay", canvas="h", items=[SceneItem(source="red")])
    bridge.sync(col, {}, _plain_state, False, views={"replay": (h, camera)})
    assert bridge._slots == {"h": 0, "v": 1, "view:replay": 2}  # the canvases first, whatever comes in
    assert bridge.engine.canvases[2] == (64, 36) and bridge.engine.shows[2] == "view:replay"
    assert bridge.draws("view:replay")
    bridge.set_outputs("view:replay", [((64, 36), False)])
    bridge.sync(col, {}, _plain_state, False, views={})  # gone: its output stops and its slot is free
    assert "view:replay" not in bridge._slots and bridge.engine.shows[2] is None
    assert bridge.engine.canvases[2] == (0, 0) and bridge.engine.set[-1] == (2, 0, 0, 0)
    assert not bridge.draws("view:replay") and 2 not in bridge._outputs
    many = {f"v{n}": (h, camera) for n in range(sprigcore.ENGINE_CANVASES)}
    bridge.sync(col, {}, _plain_state, False, views=many)  # more than there are slots: the rest stay with Python
    assert sum(key.startswith("view:") for key in bridge._slots) == sprigcore.ENGINE_CANVASES - 2
    assert "no canvas slot left for v6, v7" in caplog.text  # the log says which view Python draws, and why


def test_filters_two_views_fit_beside_both_canvases_build_and_instant_replay():
    """PC 2026-11-30: with four slots, Filters' Before and After beside the two canvases and one more view left a
    view to Python's compositor, which then drew every source and sprig while Filters was open."""
    from sprigcast import sprigcore

    assert sprigcore.ENGINE_CANVASES >= 2 + 2 + 2


def test_a_screenshot_of_a_canvas_the_engine_draws_is_read_from_the_engine():
    """PC heavy run (2026-11-17): each Control API screenshot woke Python's compositor to draw the whole canvas
    (573-602 ms held, then the graphics restarted). Now it's read from the engine; Python draws only what the
    engine doesn't."""
    from types import SimpleNamespace

    from PySide6.QtGui import QImage

    from sprigcast.app import screenshot

    engine = _engine()
    native = engine._native
    native._slots = {"h": 0}
    native.draws = lambda canvas_id: canvas_id == "h"
    reads = []

    def read_bgra(slot):
        reads.append(slot)
        return bytes([10, 20, 30, 255]) * (64 * 36)

    native.engine = SimpleNamespace(_sizes={0: (64, 36)}, read_bgra=read_bgra)
    assert engine.native_shot("h")[1:] == (64, 36) and engine.native_shot("v") is None
    taps = []
    engine.add_frame_tap = lambda key, tap: taps.append(key)
    engine.remove_frame_tap = lambda key, tap: None
    images = screenshot.grab(engine, ["h"], timeout=0.1)
    assert taps == [] and reads == [0, 0]  # never asked Python to draw it
    image = images["h"]
    assert (image.width(), image.height()) == (64, 36)
    assert image.pixelColor(3, 3).getRgb() == (30, 20, 10, 255)  # BGRA in, the right colours out
    assert isinstance(image, QImage)
    screenshot.grab(engine, ["h", "v"], timeout=0.05)
    assert taps == ["shot:v"]  # the one the engine doesn't draw comes from Python, as before
    engine._sources["snap"] = SimpleNamespace(in_screenshots=False)
    # PC run 2026-11-18: a Snap source anywhere sent every screenshot to Python's compositor. Only one on air in
    # the canvas does now; one inside a sprig still has Python draw the canvas without it.
    assert engine.native_shot("h") is not None
    engine._on_air_sources = lambda collection, canvas_id=None: {"snap"} if canvas_id == "h" else set()
    assert engine.native_shot("h") is None


def _ticking(engine, fake, until, seconds=2.0):
    """Ticks the render thread's work here until until() is true (a picture taken on another thread waits for it)."""
    import time as _time

    end, i = _time.monotonic() + seconds, 0
    while not until() and _time.monotonic() < end:
        engine._tick(fake, 10.0 + i / 60)
        i += 1
        _time.sleep(0.005)


def _fake_engine_reads(native, sizes):
    """The native engine's slots read back as BGRA (10, 20, 30, 255), at the size each view's canvas has."""
    from types import SimpleNamespace

    from sprigcast.render.native_bridge import view_key

    def read_bgra(slot):
        w, h = sizes[slot]
        return bytes([10, 20, 30, 255]) * (w * h)

    native.engine = SimpleNamespace(_sizes=sizes, read_bgra=read_bgra)
    real_sync = native.sync

    def sync(*a, **kw):  # each view it is shown gets a slot at its canvas's size
        out = real_sync(*a, **kw)
        native.seen_views = {**getattr(native, "seen_views", {}), **native.views}
        for name, (canvas, _scene) in native.views.items():
            slot = native._slots.setdefault(view_key(name), 10 + len(native._slots))
            sizes[slot] = (canvas.width, canvas.height)
        return out

    native.sync = sync


def test_a_sources_picture_is_drawn_by_the_engine_and_python_draws_nothing():
    """Windows leftovers (user 2026-12-05): a single-source screenshot or a plugin's grab_picture woke Python's
    compositor to draw the whole tick next to the engine. The engine draws the source alone in a view of its own,
    at its own size (its longest side at most the limit), read back once; the view goes away after."""
    from types import SimpleNamespace

    engine, fake = _build_engine(), FakeCompositor()
    native = engine._native
    native._slots = {}
    _fake_engine_reads(native, {})
    engine._sources["red"] = SimpleNamespace(id="red", size=(40, 20), asleep=False, video_frame=lambda: None)
    got = []
    engine.grab_source("red", got.append, limit=20)
    _ticking(engine, fake, lambda: got)
    assert got, "no picture"
    picture = got[0]
    assert picture.shape == (10, 20, 4) and tuple(picture[0, 0]) == (30, 20, 10, 255)  # RGBA out
    assert "grab" not in fake.rendered and not engine._grabs
    _ticking(engine, fake, lambda: not native.views, 0.5)
    assert not any(name.startswith("~grab") for name in native.views) and not engine._shot_views


@pytest.mark.parametrize("more", [{"raw": True}, {"filters": []}, {"filters": [Filter(id="b", kind="blur", name="Blur", settings={"size": 9})]}])
def test_a_picture_with_other_looks_is_drawn_by_the_engine_too(more):
    """Leftovers (user 2026-12-30, one engine): a picture without the source's looks, or with looks not applied yet,
    was Python's. The view gets the looks asked for, only while it is pictured, and the Filters window's stay."""
    engine, fake = _build_engine(), FakeCompositor()
    native = engine._native
    native._slots = {}
    _fake_engine_reads(native, {})
    engine._sources["red"] = SimpleNamespace(id="red", size=(40, 20), asleep=False, video_frame=lambda: None)
    engine.set_view_effects({"view:filters/red": "theirs"})
    seen, real = [], engine._set_picture_look
    engine._set_picture_look = lambda key, look: (real(key, look), seen.append((key, look, dict(engine.view_effects))))
    got = []
    engine.grab_source("red", got.append, limit=20, room=0.5, **more)
    _ticking(engine, fake, lambda: got and len(seen) == 2)
    assert got[0].shape == (10, 20, 4) and not engine._grabs and fake.rendered == []
    (key, look, during), (_key, gone, after) = seen
    name, (_canvas, scene) = next((n, v) for n, v in native.seen_views.items() if n.startswith("~grab"))
    assert key == item_key(scene.id, "red") and scene.items[0].effects  # the snapshot looks its item's own look up
    assert look.active == bool(more.get("filters")) and during == {"view:filters/red": "theirs", key: look}
    assert gone is None and after == {"view:filters/red": "theirs"}
    item = scene.items[0]
    assert (item.scale, item.x, item.y) == (0.25, 5, 2.5)  # half the room, in the middle


def test_a_placed_sprigs_picture_is_drawn_by_the_engine_while_it_is_on_air():
    engine, fake = _build_engine(), FakeCompositor()
    native = engine._native
    native._slots = {}
    _fake_engine_reads(native, {})
    got = []
    engine.grab_source("cam", got.append, limit=32)
    _ticking(engine, fake, lambda: got)
    assert got[0].shape == (18, 32, 4) and not engine._grabs and fake.rendered == []  # its layout's canvas, 64 x 36
    engine._collection.active_scenes = {}
    engine.grab_source("cam", got.append)  # not on air: Python's compositor answers, as before
    assert [g[0] for g in engine._grabs] == ["cam"]


def test_a_picture_is_drawn_by_python_when_told_to(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_SHOTS", "1")
    engine, seen = _build_engine(), []
    engine.grab_source("red", seen.append, raw=True)
    engine.grab_source("cam", seen.append)
    engine.grab_source("red", seen.append)
    assert [g[0] for g in engine._grabs] == ["red", "cam", "red"]


def test_what_stays_out_of_a_screenshot_is_left_out_inside_sprigs_too():
    """Snap's polaroid placed in a sprig: the sprigs that hold it are drawn again without it, for that view only."""
    col = _collection()
    scene, canvas = col.scenes[0], col.canvases[0]
    col.scenes[3].items.append(SceneItem(source="red"))  # the badge, a sprig inside the cam's sprig
    draws, parts, _shows = native_bridge.snapshot_draws(
        col, _plain_state, views={"shot": (canvas, scene), "other": (canvas, scene)}, without={"shot": frozenset({"red"})})
    by = {d.key: d for d in draws}
    assert parts[("cam", "view:shot")] == "part:p-cam~shot"
    assert parts[("inner", "part:p-cam~shot")] == "part:p-badge~shot"
    assert not any(i.visible for i in by["part:p-badge~shot"].scene.items)
    assert [i.source for i in by["part:p-cam~shot"].scene.items if i.visible] == ["inner"]
    assert parts[("cam", "view:other")] == parts[("cam", "canvas:h")] == "part:p-cam"  # everything else as it was
    assert all(i.visible for i in by["part:p-cam"].scene.items)


def test_a_screenshot_with_snaps_polaroid_up_is_drawn_by_the_engine_without_it():
    """Windows leftovers: with Snap's polaroid on air every screenshot was drawn by Python's compositor. The engine
    draws the bloom on air without it in a view of its own."""
    from types import SimpleNamespace

    engine, fake = _build_engine(), FakeCompositor()
    native = engine._native
    native._slots = {"h": 0}
    sizes = {0: (64, 36)}
    _fake_engine_reads(native, sizes)
    engine._sources["red"] = SimpleNamespace(id="red", size=(8, 8), asleep=False, in_screenshots=False,
                                             video_frame=lambda: None)
    result = []
    worker = threading.Thread(target=lambda: result.append(engine.native_shot("h")))
    worker.start()
    _ticking(engine, fake, lambda: not worker.is_alive())
    worker.join(1)
    assert result and result[0] is not None and result[0][1:] == (64, 36)
    _canvas, scene = native.seen_views["~shot-clean:h"]
    assert [(i.source, i.visible) for i in scene.items] == [("cam", True), ("red", False)]  # without the polaroid
    assert "shot:h" not in fake.rendered
    assert native.without == {"~shot-clean:h": frozenset({"red"})}  # inside sprigs too


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own thread list (runs in CI with the engine checks)")
def test_thread_times_come_without_psutil_on_windows():
    """CPU by thread: psutil held Python's lock 434 ms on the PC (2026-11-17); these come through ctypes."""
    import threading

    from sprigcast.tools.cpuwhere import CpuWatch, _windows_thread_times

    times = _windows_thread_times()
    assert threading.get_native_id() in times and all(t >= 0 for t in times.values())
    whole, threads = CpuWatch().busiest()
    assert whole >= 0 and isinstance(threads, list)


def test_a_frame_stuck_for_good_hands_drawing_back_to_python(monkeypatch):
    """A frame that never ends (a call into Windows that never came back, PC test 2026-11-18): after the engine's
    own 2 s and 3 s more, Python draws everything again rather than showing nothing."""

    class Stuck(FakeEngine):
        ticks = 100

        def stats(self):
            return {"rebuilds": 0, "faulted": 0, "hung": self.hung, "ticks": self.ticks}

    monkeypatch.setattr(sprigcore, "Engine", Stuck)
    monkeypatch.setattr(native_bridge, "_software_here", lambda: False)  # a graphics card (CI may have llvmpipe)
    bridge = native_bridge.NativeCanvases(_collection())
    bridge.check(10.0)  # running
    bridge.engine.hung = 1
    bridge.engine.ticks = 101  # a slow frame that then finished: never given up on
    for second in range(11, 16):
        bridge.engine.ticks += 1
        bridge.check(float(second))
    assert not bridge.failed
    for second in range(16, 19):  # no frame finishes any more
        bridge.check(float(second))
    assert not bridge.failed
    bridge.check(19.0)
    assert bridge.failed


def test_one_of_the_first_frames_is_waited_on_longer(monkeypatch, caplog):
    """Build 10's Mac runners (Apple Software Renderer): the first bloom took over 5 s while the driver readied its
    shaders; the engine called that expected, but Python gave up at 3 s with an ERROR. A first frame gets 30 s."""

    class Starting(FakeEngine):
        ticks = 1

        def stats(self):
            return {"rebuilds": 0, "faulted": 0, "hung": self.hung, "ticks": self.ticks}

    monkeypatch.setattr(sprigcore, "Engine", Starting)
    monkeypatch.setattr(native_bridge, "_software_here", lambda: False)
    bridge = native_bridge.NativeCanvases(_collection())
    bridge.check(10.0)
    bridge.engine.hung = 1
    with caplog.at_level("INFO", logger="sprigcast.render.native_bridge"):
        for second in range(11, 40):
            bridge.check(float(second))
    assert not bridge.failed
    assert not [r for r in caplog.records if r.levelname in ("WARNING", "ERROR")]
    assert sum("first frames" in r.getMessage() for r in caplog.records) == 1
    bridge.engine.ticks = 2  # it finished: the next stuck frame is one of the first still
    bridge.engine.hung = 0
    bridge.check(40.0)
    bridge.engine.ticks = 50
    bridge.check(41.0)
    bridge.engine.hung = 1  # a later frame: the usual 3 s
    for second in range(42, 45):
        bridge.check(float(second))
    assert not bridge.failed
    bridge.check(45.0)
    assert bridge.failed
    bridge.close()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows' software renderer draws with Python")
def test_a_slow_frame_on_the_cpu_is_said_as_slow_and_waited_on_longer(monkeypatch, caplog):
    """Lichen's VM, build 14 (llvmpipe, CPU held to 5%): the engine said the frame was slow (drawn on the CPU), but
    the bridge still said "a frame is stuck" each second and would hand drawing to Python, slower still there."""

    class Slow(FakeEngine):
        ticks = 100

        def stats(self):
            return {"rebuilds": 0, "faulted": 0, "hung": self.hung, "ticks": self.ticks}

    monkeypatch.setattr(sprigcore, "Engine", Slow)
    monkeypatch.setattr(native_bridge, "_software_here", lambda: True)
    bridge = native_bridge.NativeCanvases(_collection())
    bridge.check(10.0)
    bridge.engine.hung = 1
    with caplog.at_level("INFO", logger="sprigcast.render.native_bridge"):
        for second in range(11, 30):
            bridge.check(float(second))
    assert not bridge.failed
    said = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert said == [said[0]] and "on the CPU" in said[0] and "stuck" not in said[0]
    bridge.check(45.0)
    assert bridge.failed  # a frame that never ends still hands over, after 30 s
    bridge.close()


# ---- resting ticks -------------------------------------------------------------------------------------------

class Linking(FakeNative):
    """A stand-in whose outputs are all linked: the engine hands their frames to the writers itself."""

    def link_taps(self, canvas_id, taps):
        return {id(getattr(callback, "__self__", None)) for callback, _key in taps}


class _Output:
    def __init__(self):
        self.got = []

    def push(self, frame):
        self.got.append(frame)


def _resting(monkeypatch, native=Linking):
    monkeypatch.delenv("SPRIGCAST_NO_REST")
    engine = _engine()
    engine._native = native()
    engine._interval = 1 / 60
    return engine


def test_ticks_rest_between_previews_while_the_engine_hands_every_frame_on(monkeypatch):
    engine, fake = _resting(monkeypatch), FakeCompositor()
    engine.previews = frozenset({"h"})
    out = _Output()
    engine.add_frame_tap("h", out.push, nv12_size=(64, 36))
    _run(engine, fake, seconds=0.5)
    assert engine.rested_ticks == 0 and engine._native.synced == 30  # calm is counted from the first tick
    shown = 0
    for i in range(60):  # a second more: one tick in two works, when a preview is due (30 a second)
        engine._tick(fake, 10.5 + i / 60)
        shown += engine.frames["h"].take() is not None
    assert 28 <= engine.rested_ticks <= 31 and 28 <= shown <= 31, (engine.rested_ticks, shown)
    assert out.got == [] and fake.rendered == []  # linked: no frame came through Python at all
    engine._native.pace = (5.0, 300, 0, 3.0)
    assert engine._engine_pace() == (5.0, 300, 0, 3.0)  # the frame rate shown is the engine's own
    engine.previews = frozenset()  # the window is hidden: a working tick only every 70 ms
    before = engine._native.synced
    for i in range(60):
        engine._tick(fake, 11.5 + i / 60)
    assert 12 <= engine._native.synced - before <= 16


class _Paints:
    """A plugin that makes a new picture every time it's asked, as walkers or a critter's film do."""

    def __init__(self, source):
        self.source, self.asked, self.size = source, 0, (32, 32)
        source.video_frame = self.video_frame

    def video_frame(self):
        self.asked += 1
        return np.full((self.size[1], self.size[0], 4), self.asked % 250, np.uint8)


def _painting(monkeypatch):
    from sprigcast.sources.color import ColorSource

    engine, fake = _resting(monkeypatch), FakeCompositor()
    engine.previews = frozenset()  # a whole tick only every 70 ms
    _run(engine, fake, seconds=0.6)
    source = engine._sources["wall"] = ColorSource("wall", {"color": "#aa00ffff", "width": 32, "height": 32})
    source.sleeps = False
    engine._stirred = True
    return engine, fake, _Paints(source)


def test_a_plugin_that_paints_is_asked_every_tick_without_the_rest_of_it(monkeypatch):
    """Critters coming on took the render thread from 8 to 28% of a core on a 4-core PC (SC-UAMXJJ): each picture
    made the whole tick work, every bloom and sprig walked."""
    engine, fake, plugin = _painting(monkeypatch)
    synced, rested = engine._native.synced, engine.rested_ticks
    for i in range(60):
        engine._tick(fake, 10.6 + i / 60)
    assert plugin.asked >= 55  # no picture of its is late
    assert engine._native.synced - synced <= 16 and engine.light_ticks >= 40
    plugin.source.video_frame = lambda: None  # it stands still: half a second later the ticks rest again
    for i in range(60, 120):
        engine._tick(fake, 10.6 + i / 60)
    assert engine.rested_ticks - rested >= 15


def test_a_picture_of_another_size_gets_a_whole_tick_next(monkeypatch):
    from sprigcast.render import engine as engine_module

    engine, fake, plugin = _painting(monkeypatch)
    for i in range(30):
        engine._tick(fake, 10.6 + i / 60)
    now, light = 11.1, engine.light_ticks
    while engine.light_ticks == light:
        engine._tick(fake, now)
        now, before = now + 1 / 60, engine._native.synced
    engine._worked_at = now  # (no whole tick is due by itself)
    real = engine_module.size_of
    monkeypatch.setattr(engine_module, "size_of", lambda s: (99, 9) if s is plugin.source else real(s))
    engine._tick(fake, now)
    assert engine._native.synced == before  # a light one, which sees the new size
    engine._tick(fake, now + 1 / 60)
    assert engine._native.synced == before + 1


def test_the_whole_ticks_switch(monkeypatch):
    from sprigcast.render import engine as engine_module

    monkeypatch.setattr(engine_module, "WHOLE_TICKS", True)
    engine, fake, _plugin = _painting(monkeypatch)
    for i in range(15):
        engine._tick(fake, 10.6 + i / 60)
    synced = engine._native.synced
    for i in range(15, 45):
        engine._tick(fake, 10.6 + i / 60)
    assert engine._native.synced - synced == 30 and engine.light_ticks == 0


def test_anything_asked_or_made_in_python_ends_the_rest_at_once(monkeypatch):
    from sprigcast.core.events import SwitchBlooms
    from sprigcast.render import engine as engine_module

    engine, fake = _resting(monkeypatch), FakeCompositor()
    engine.previews = frozenset()
    _run(engine, fake, seconds=0.6)
    now = 10.6

    def works(stir) -> bool:
        nonlocal now
        engine._tick(fake, now)  # a working tick, so the next one would rest
        engine._stirred = False
        engine._worked_at = now
        now += 1 / 60
        stir()
        before = engine._native.synced
        engine._tick(fake, now)
        now += 1 / 60
        return engine._native.synced > before

    assert not works(lambda: None)  # nothing asked: it rests
    engine.send(SwitchBlooms({"h": "a", "v": "b"}))
    assert works(lambda: engine._drain_commands(fake))  # a command
    assert works(engine_module.stir)  # a recording paused or went on
    assert works(lambda: engine.add_frame_tap("v", _Output().push, nv12_size=(36, 64)))
    assert works(lambda: engine.hold(["cam"], 1.0))
    assert works(lambda: engine.grab_source(None, lambda picture: None))


def test_frames_that_pass_through_python_keep_every_tick_working(monkeypatch):
    engine, fake = _resting(monkeypatch, FakeNative), FakeCompositor()  # no links: Python hands the frames on
    engine.previews = frozenset({"h"})
    out = _Output()
    engine.add_frame_tap("h", out.push, nv12_size=(64, 36))
    _run(engine, fake, seconds=2.0)
    assert engine.rested_ticks == 0 and len(out.got) == 120
    engine._native.pace = (5.0, 300, 0, 3.0)
    assert engine._engine_pace() is None  # a late tick can cost these frames: the ticks are what's counted


def test_the_off_switch_keeps_every_tick_working(monkeypatch):
    engine, fake = _resting(monkeypatch), FakeCompositor()
    monkeypatch.setenv("SPRIGCAST_NO_REST", "1")
    engine.previews = frozenset()
    _run(engine, fake, seconds=2.0)
    assert engine.rested_ticks == 0 and engine._native.synced == 120


# ---- Source record's copy from the engine ----------------------------------------------------------------------

def _clean_engine():
    engine = _engine()
    engine._collection.sources.append(SourceConfig(id="cam", name="Cam", kind="color"))
    engine._collection.scenes[0].items.append(SceneItem(source="cam"))
    return engine


def test_source_records_copy_is_an_engine_view_and_python_draws_nothing():
    engine, fake = _clean_engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    got = []
    engine.set_clean("h", {"cam"})
    engine.add_frame_tap("clean:h", got.append, nv12_size=(64, 36))
    _run(engine, fake, seconds=0.5)
    assert fake.rendered == [] and engine.readbacks == 0  # Python's compositor drew and copied nothing
    assert len(got) == 30 and got[0].fmt == "nv12" and got[0].canvas_id == "view:~clean:h"
    canvas, scene = engine._native.views["~clean:h"]
    assert canvas.id == "h" and [i.visible for i in scene.items if i.source == "cam"] == [False]
    assert engine._native.outputs["view:~clean:h"] == ([((64, 36), False)], "bicubic")
    _run(engine, fake, seconds=0.1)
    assert engine._native.views["~clean:h"][1] is scene  # the same bloom object: no new snapshot each frame
    engine.set_clean("h", None)
    engine.remove_frame_tap("clean:h", got.append)
    _run(engine, fake, seconds=0.1)
    assert "~clean:h" not in engine._native.views and engine._clean_scenes == {}


def test_source_records_copy_stays_pythons_when_switched_off(monkeypatch):
    class Copies(FakeCompositor):
        def read_nv12_later(self, key, size, now, drawn):
            return None, 0.0  # its first copy arrives a tick later

    engine, fake = _clean_engine(), Copies()
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_CLEAN", "1")
    got = []
    engine.set_clean("h", {"cam"})
    engine.add_frame_tap("clean:h", got.append, nv12_size=(64, 36))
    _run(engine, fake, seconds=0.1)
    assert "clean:h" in fake.rendered and "~clean:h" not in engine._native.views


def test_the_filters_window_views_draw_small_with_looks_of_their_own():
    """PC 2026-11-22: the Filters window's After showed nothing with Backdrop. Its Before and After are two small
    views the engine draws, with the window's unapplied filters as their items' looks, and the same scene each
    frame (no new snapshot for them every tick)."""
    from sprigcast.core.filters import VideoEffects, video_effects
    from sprigcast.core.scene import Filter, item_key

    engine, fake = _engine(), FakeCompositor()
    fake.effects = {}
    engine._collection.sources.append(SourceConfig(id="cam", kind="color", name="Cam",
                                                   settings={"width": 8, "height": 8}))
    looked = []
    sync = engine._native.sync

    def keep(collection, effects, *a, **k):
        looked.append(effects)
        sync(collection, effects, *a, **k)

    engine._native.sync = keep
    blur = video_effects([Filter(id="m", kind="blur", name="Mist", settings={"size": 9})])
    engine.set_view_effects({item_key("view:filters-after", "cam"): blur,
                             item_key("view:filters-before", "cam"): VideoEffects()})
    got = []
    for name in ("filters-before", "filters-after"):
        engine.set_view(name, "h", "draft", ("cam", 32))
        engine.add_frame_tap(f"view:{name}", got.append, nv12_size=(32, 18))
    _run(engine, fake, seconds=0.25)
    canvas, scene = engine._native.views["filters-after"]
    assert (canvas.width, canvas.height) == (32, 18)  # small: the window's picture, not the canvas's size
    assert scene.items[0].effects and scene.items[0].source == "cam"
    assert looked[-1][item_key("view:filters-after", "cam")] is blur
    sizes = {sid: s.size for sid, s in engine._sources.items()}
    assert engine._view_scene("filters-after", sizes)[1] is scene  # the same scene while nothing changed
    assert any(f.canvas_id == "view:filters-after" for f in got) and any(f.canvas_id == "view:filters-before" for f in got)
    engine.set_view_effects({})
    _run(engine, fake, seconds=0.05)
    assert item_key("view:filters-after", "cam") not in looked[-1]


def test_a_link_that_gets_no_frames_twice_running_hands_them_through_python(monkeypatch):
    """Mikedog (2026-11-22): a stream wrote no frames for its last 6 minutes; every 10 s its outputs were made again
    and it was linked to the engine again, 36 times, and never got a frame."""
    monkeypatch.setattr(sprigcore, "Engine", FakeEngine)
    clock = {"now": 100.0}
    monkeypatch.setattr(native_bridge.time, "perf_counter", lambda: clock["now"])
    bridge = native_bridge.NativeCanvases(_collection())
    bridge._slots["h"] = 0

    class Stream:
        path = SimpleNamespace(stem="stream-horizontal")

    stream = Stream()
    bridge._links[(0, 0)] = (stream, object(), ())
    assert bridge.reset_outputs()
    assert not bridge._refused(stream)  # once: tried again, linked
    bridge._links[(0, 0)] = (stream, object(), ())
    clock["now"] += 200  # long after: a feed that came back meanwhile, counted afresh
    assert bridge.reset_outputs() and not bridge._refused(stream)
    bridge._links[(0, 0)] = (stream, object(), ())
    clock["now"] += 11  # again 11 s later: the link gets nothing
    assert bridge.reset_outputs() and bridge._refused(stream)  # its frames go through Python from now on


def test_frames_let_go_while_every_taker_rests_are_not_counted_or_warned_about():
    from sprigcast.render.native_bridge import NativeCanvases

    native = object.__new__(NativeCanvases)
    native._dropped, native._late, native.output_drops = {}, {}, 0
    key = ((1280, 720), False)
    native._count_drops(0, 1, 100, "h", key)  # the first number seen is where the count starts
    native._count_drops(0, 1, 130, "h", key)
    assert native.output_drops == 30 and native._late == {"h 1280x720": 30}
    native.forgive("h", key, 30)  # the stream's places were all reconnecting: nobody wanted them
    assert native.output_drops == 0 and native._late == {}
    native.forgive("h", key, 5)  # never below nothing
    assert native.output_drops == 0

    # While the engine hands the frames over itself its count runs on; once Python takes them again the count
    # starts from what it reads then, not from two hours ago (1,342 "too late" at once, 2026-11-27).
    native._dropped.pop((0, 1), None)  # what linking and unlinking do
    native._count_drops(0, 1, 1472, "h", key)
    assert native.output_drops == 0


def test_a_picture_for_the_window_only_is_taken_when_due_and_the_ticks_between_rest(monkeypatch):
    """The Filters window's Before and After: handed over 60 times a second they kept every tick working, and the
    previews fell to 17-24 a second while it was open (the user's stream, 2026-11-27)."""
    engine, fake = _resting(monkeypatch, FakeNative), FakeCompositor()  # no links: Python hands the frames on
    engine.previews = frozenset()
    got = []

    def take(frame):
        got.append(frame)

    take.every_s = 1 / 15
    engine.add_frame_tap("h", take, nv12_size=(64, 36))
    _run(engine, fake, seconds=1.0)
    start = len(got)
    for i in range(120):
        engine._tick(fake, 11.0 + i / 60)
    assert 26 <= len(got) - start <= 34, len(got) - start  # about 15 a second, not 60
    # Each is a Frame, as every other tap gets: handed the engine's own (bytes, time) pair, the Filters window
    # failed with "'tuple' object has no attribute 'data'" and showed no picture (a tester's PC, 2026-11-28).
    assert all((f.width, f.height, f.fmt) == (64, 36, "nv12") and len(f.data) == 64 * 36 * 3 // 2 for f in got)
    assert engine.rested_ticks >= 60, engine.rested_ticks


def test_stream_doctor_hears_what_python_draws_and_since_when(monkeypatch):
    """Stream doctor says it when Python draws next to the native engine for a while (app/doctor.py)."""
    from sprigcast.render import engine as engine_module

    engine, fake = _engine(), FakeCompositor()
    engine.previews = frozenset({"h"})
    assert engine.slow_drawing() is None
    got = []
    engine.add_frame_tap("h", got.append)  # full size RGBA: only Python's compositor makes it
    _run(engine, fake, 0.5)
    monkeypatch.setattr(engine_module.time, "perf_counter", lambda: 40.0)
    assert engine.slow_drawing() == ("h", 30.0)  # since the first tick it drew, at 10.0
    engine.remove_frame_tap("h", got.append)
    _run(engine, fake, 0.5)
    assert engine.slow_drawing() is None


def test_stream_doctor_hears_which_sources_are_drawn_less_often():
    engine = _engine()
    engine._source_ms.update({"slow": 12.0, "fine": 2.0})
    engine._source_every.update({"slow": 3, "fine": 1})
    assert engine.slow_sources() == {"slow": 12.0}


@needs_engine
def test_the_engine_says_what_each_source_costs_its_frame_thread():
    """Next-level item 15: the frame thread's own time on each source's pictures, put down to that source."""
    import time

    col = SceneCollection(
        canvases=[Canvas(id="h", width=640, height=360)],
        sources=[SourceConfig(id="busy", kind="color", name="Busy"), SourceConfig(id="still", kind="color", name="Still")],
        scenes=[Scene(id="a", name="A", canvas="h", items=[SceneItem(source="busy"), SceneItem(source="still")])],
        active_scenes={"h": "a"},
    )
    bridge = native_bridge.NativeCanvases(col, warp=True)
    frame = np.zeros((360, 640, 4), np.uint8)
    try:
        bridge.sync(col, {}, _plain_state, False)
        bridge.upload("still", frame, "RGBA", (640, 360))
        bridge.set_outputs("h", [((640, 360), False)])
        time.sleep(0.3)
        bridge.engine.costs_take()
        end = time.perf_counter() + 1.0
        n = 0
        while time.perf_counter() < end:  # a new picture every few ms for one of them, none for the other
            n += 1
            frame[:, :, 0] = n % 255
            bridge.upload("busy", frame, "RGBA", (640, 360))
            time.sleep(0.004)
        time.sleep(0.1)
        costs = bridge.engine.costs_take()
        busy = costs.get(sprigcore.key("busy"), 0.0)
        assert busy > 0 and next(iter(costs)) == sprigcore.key("busy")  # most first
        assert costs.get(sprigcore.key("still"), 0.0) < busy / 4
        assert bridge.engine.costs_take().get(sprigcore.key("busy"), 0.0) < busy  # counted afresh after each take
        assert not bridge.failed
    finally:
        bridge.close()
