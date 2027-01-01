"""Sources no scene on screen shows rest: no frames, no texture, no work."""

import numpy as np

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.core.source import Source
from sprigcast.render.engine import CAMERA_SLEEP_AFTER, SLEEP_AFTER, UNTAKEN_SLEEP_AFTER, Engine
from sprigcast.render.pictures import Pictures


class FakePictures(Pictures):
    def __init__(self):
        super().__init__()
        self.uploaded, self.forgotten = [], []

    def put(self, source_id, *a):
        super().put(source_id, *a)
        self.uploaded.append(source_id)

    def forget(self, source_id):
        super().forget(source_id)
        self.forgotten.append(source_id)


class Sleeper(Source):
    sleeps = True
    kind = "window_capture"

    def __init__(self, source_id):
        super().__init__(source_id, {})
        self.log = []

    size = (8, 8)

    def start(self):
        self.log.append("start")

    def sleep(self):
        self.log.append("sleep")

    def wake(self):
        self.log.append("wake")

    def video_frame(self):
        return np.zeros((8, 8, 4), dtype=np.uint8)


def _engine():
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id=i, kind="color", name=i) for i in ("game", "soon", "cam")],
        scenes=[
            Scene(id="a", name="Gameplay", canvas="h", items=[SceneItem(source="game"), SceneItem(source="cam")]),
            Scene(id="b", name="Starting soon", canvas="h", items=[SceneItem(source="soon", visible=False)]),
        ],
        active_scenes={"h": "a"},
    )
    engine = Engine(col)
    engine.previews = frozenset({"h"})  # the canvas is shown: its sources count as seen
    engine._sources = {i: Sleeper(i) for i in ("game", "soon", "cam")}
    engine._sources["cam"].kind = "camera"
    return engine, engine._collection


def test_only_sources_on_screen_work_and_the_rest_sleep_after_a_moment():
    engine, col = _engine()
    fake = FakePictures()
    engine._tick(fake, 100.0)
    assert set(fake.uploaded) == {"game", "cam"}  # off air (its bloom isn't on screen): asleep at once
    assert engine._sources["soon"].asleep and fake.forgotten == ["soon"]

    col.active_scenes["h"] = "b"  # a cut: what's on air now wakes, what left sleeps as the cut lands
    col.scenes[1].items[0].visible = True
    engine._walks_of = None  # (edited in place: the app sends a new collection)
    fake.uploaded.clear()
    engine._tick(fake, 101.0)
    assert engine._sources["soon"].log == ["sleep", "wake"] and "soon" in fake.uploaded
    assert engine._sources["game"].asleep and "game" in fake.forgotten  # no wait in case you switch back
    assert not engine._sources["cam"].asleep  # cameras stay ready by default


def test_an_eye_off_source_on_air_sleeps_after_a_moment():
    engine, col = _engine()
    fake = FakePictures()
    col.scenes[0].items[0].visible = False  # game's eye off, in the bloom on air
    engine._walks_of = None  # (edited in place: the app sends a new collection)
    engine._tick(fake, 100.0)
    assert not engine._sources["game"].asleep  # a quick hide and show stays instant
    engine._tick(fake, 100.0 + SLEEP_AFTER + 0.1)
    assert engine._sources["game"].asleep  # then it lets everything go
    col.scenes[0].items[0].visible = True
    engine._walks_of = None  # (edited in place: the app sends a new collection)
    engine._tick(fake, 110.0)
    assert engine._sources["game"].log == ["sleep", "wake"]


def test_policy_all_pauses_cameras_and_off_wakes_everything():
    engine, col = _engine()
    fake = FakePictures()
    col.active_scenes["h"] = "b"
    engine.sleep_policy = "all"
    engine._tick(fake, 1.0)
    engine._tick(fake, 1.0 + SLEEP_AFTER + 0.1)
    assert engine._sources["game"].asleep and not engine._sources["cam"].asleep  # cameras wait longer
    engine._tick(fake, 1.0 + CAMERA_SLEEP_AFTER + 0.1)
    assert engine._sources["cam"].asleep
    engine.sleep_policy = "off"
    engine._tick(fake, 20.0)
    assert not any(s.asleep for s in engine._sources.values())
    assert engine._sources["cam"].log == ["sleep", "wake"]


def test_live_cameras_stay_open_off_screen():
    """PC 2026-11-21: a camera reopened at each switch held the switch up to 2 s and came up in another format.
    Live, a camera that is open stays open; other sources still rest."""
    engine, col = _engine()
    fake = FakePictures()
    engine.sleep_policy = "all"
    engine._tick(fake, 1.0)  # on air: open
    engine.live = True
    col.active_scenes["h"] = "b"
    engine._tick(fake, 20.0)
    assert not engine._sources["cam"].asleep and engine._sources["game"].asleep
    engine._tick(fake, 20.0 + CAMERA_SLEEP_AFTER + 0.1)
    assert not engine._sources["cam"].asleep
    engine.live = False  # off air again: it pauses after its wait (longer for a camera woken soon after a pause)
    engine._tick(fake, 1000.0)
    assert engine._sources["cam"].asleep


def test_a_source_not_on_screen_is_never_started(monkeypatch):
    from sprigcast.render import engine as module

    engine, _ = _engine()
    engine._sources = {}
    monkeypatch.setattr(module, "create_source", lambda kind, sid, settings: Sleeper(sid))
    fake = FakePictures()
    engine._sync_sources(fake)
    assert engine._sources["soon"].log == ["sleep"] and engine._sources["soon"].asleep
    assert engine._sources["game"].log == ["start"]


def test_image_is_decoded_only_when_asked_and_again_after_waking(tmp_path):
    from PySide6.QtGui import QColor, QImage

    from sprigcast.core.source import create_source

    path = tmp_path / "pic.png"
    image = QImage(40, 20, QImage.Format.Format_RGBA8888)
    image.fill(QColor(10, 20, 30, 255))
    assert image.save(str(path))
    src = create_source("image", "i", {"path": str(path)})
    assert src.size == (40, 20)  # from the header
    frame = src.video_frame()
    assert frame.shape == (20, 40, 4) and tuple(frame[5, 5]) == (10, 20, 30, 255)
    assert src.video_frame() is None
    src.wake()
    assert src.video_frame().shape == (20, 40, 4)


def test_a_camera_set_to_pause_off_screen_sleeps_like_the_rest():
    engine, col = _engine()
    fake = FakePictures()
    engine._sources["cam"].settings = {}  # cameras made before the setting existed pause too
    col.active_scenes["h"] = "b"
    engine._tick(fake, 1.0)
    engine._tick(fake, 1.0 + SLEEP_AFTER + 0.1)
    assert not engine._sources["cam"].asleep  # a camera gets 30 s: they take a second to open again
    engine._tick(fake, 1.0 + CAMERA_SLEEP_AFTER + 0.1)
    assert engine._sources["cam"].asleep
    engine._sources["cam"].settings = {"pause_off_screen": False}  # this camera is set to stay ready
    engine.sleep_policy = "not_cameras"
    engine._tick(fake, 40.0)
    assert not engine._sources["cam"].asleep
    engine.sleep_policy = "not_cameras"
    engine._sources["cam"].settings = {}
    engine.sleep_policy = "off"  # "never pause" still wins
    engine._tick(fake, 20.0)
    assert not engine._sources["cam"].asleep


def test_a_removed_plugins_sources_stop_now_not_at_restart(monkeypatch):
    from sprigcast.core import source as source_module

    engine, _col = _engine()
    pictures = FakePictures()
    engine._sync_sources(pictures)  # real colour sources in place of the test sleepers
    pictures.forgotten.clear()
    game = engine._sources["game"]
    stopped = []
    monkeypatch.setattr(game, "stop", lambda: stopped.append("game"))
    monkeypatch.setitem(source_module._REGISTRY, "color", None)  # as if its plugin was taken out
    monkeypatch.delitem(source_module._REGISTRY, "color")
    engine._sync_sources(pictures)
    from sprigcast.core import retire

    assert retire.RETIRER.wait(2.0)  # closed on the closing helper, not the render thread
    assert stopped and "game" not in engine._sources and "game" in pictures.forgotten
    engine._sync_sources(pictures)  # no new attempt (and no error) every time the blooms change
    assert "game" not in engine._sources and engine.events.empty()


def test_a_switch_waits_for_a_closed_camera_to_open(monkeypatch):
    """The bloom on air stays until the camera of the next one has a picture, so the cut lands on it."""
    from sprigcast.render import engine as module

    engine, col = _engine()
    fake = FakePictures()
    engine.previews = None
    col.scenes[1].items.append(SceneItem(source="cam"))  # "Starting soon" shows the camera too
    col.scenes[0].items = [SceneItem(source="game")]
    engine._tick(fake, 1.0)
    engine._tick(fake, 1.0 + CAMERA_SLEEP_AFTER + 0.1)
    cam = engine._sources["cam"]
    assert cam.asleep and "cam" not in fake
    cam.video_frame = lambda: None  # opening: no picture yet
    new = col.model_copy(deep=True)
    new.active_scenes["h"] = "b"
    engine._start_transitions(col, new)
    engine._collection = new
    clock = [module.time.perf_counter()]
    monkeypatch.setattr(module.time, "perf_counter", lambda: clock[0])
    engine._tick(fake, 40.0)
    assert "h" in engine._waking and not cam.asleep  # still the old bloom, camera opening
    cam.video_frame = lambda: np.zeros((8, 8, 4), dtype=np.uint8)
    engine._tick(fake, 40.1)
    assert "h" not in engine._waking  # its first picture is in: switch


class caplog_at:
    """Collect one logger's lines (INFO and up) inside a with block."""

    def __init__(self, logger):
        import logging

        self.logger, self.lines = logger, []
        outer = self

        class Keep(logging.Handler):
            def emit(self, record):
                outer.lines.append(record.getMessage())
        self.handler = Keep(logging.INFO)

    def __enter__(self):
        import logging

        self.level = self.logger.level
        self.logger.setLevel(logging.INFO)
        self.logger.addHandler(self.handler)
        return self.lines

    def __exit__(self, *exc):
        self.logger.removeHandler(self.handler)
        self.logger.setLevel(self.level)


def test_one_long_frame_never_makes_a_source_drawn_less_often(monkeypatch):
    """PC 2026-11-18: one 237 ms media frame (Python's lock held elsewhere) had it drawn every 4th frame for 0.8 s.
    One frame counts at most CHARGE_CAP_MS."""
    from sprigcast.render import engine as module

    engine, _col = _engine()
    source = engine._sources["game"]
    for _ in range(30):
        engine._charge("game", source, 0.001)
    engine._charge("game", source, 0.237)
    assert engine._source_every.get("game", 1) == 1
    for _ in range(60):  # steadily slow: still drawn less often
        engine._charge("game", source, 0.03)
    assert engine._source_every["game"] == module.math.ceil(module.CHARGE_CAP_MS / module.SOURCE_BUDGET_MS)


def test_a_slow_source_is_drawn_less_often(monkeypatch):
    """A plugin that takes ~20 ms a frame is asked every 4th tick, so the canvas stays on time."""
    from sprigcast.render import engine as module

    engine, col = _engine()
    fake = FakePictures()
    calls = []
    clock = [0.0]
    slow = engine._sources["game"]

    def frame():
        calls.append(1)
        clock[0] += 0.02  # 20 ms of painting
        return np.zeros((8, 8, 4), dtype=np.uint8)
    slow.video_frame = frame
    real = module.time.perf_counter
    monkeypatch.setattr(module.time, "perf_counter", lambda: clock[0] + real() * 0)
    for i in range(200):
        engine._tick(fake, 1.0 + i / 60)
    assert engine._source_every["game"] == 4
    assert 50 <= len(calls) <= 80  # about a quarter of 200 once the average settled
    assert engine._source_every.get("cam", 1) == 1  # quick sources every tick
    def quick():
        clock[0] += 0.001  # its animation ended: 1 ms a frame
        return np.zeros((8, 8, 4), dtype=np.uint8)
    slow.video_frame = quick
    with caplog_at(module.log) as lines:
        for i in range(400):
            engine._tick(fake, 5.0 + i / 60)
    assert engine._source_every["game"] == 1
    assert any("back to every frame" in line for line in lines)


def test_a_camera_needed_again_soon_stays_open_longer_each_time():
    from sprigcast.render.engine import CAMERA_BACK_SOON_S, CAMERA_SLEEP_MAX

    engine, col = _engine()
    fake = FakePictures()
    engine.sleep_policy = "all"
    t = 1.0

    def away_until_closed():
        nonlocal t
        col.active_scenes["h"] = "b"  # a bloom without the camera
        engine._tick(fake, t)
        wait = engine._camera_wait.get("cam", CAMERA_SLEEP_AFTER)
        engine._tick(fake, t + wait - 1)
        assert not engine._sources["cam"].asleep
        t += wait + 0.1
        engine._tick(fake, t)
        assert engine._sources["cam"].asleep
        return wait

    def back():
        nonlocal t
        t += 20
        col.active_scenes["h"] = "a"
        engine._tick(fake, t)
        assert not engine._sources["cam"].asleep

    col.active_scenes["h"] = "a"
    engine._tick(fake, t)
    waits = []
    for _ in range(6):
        waits.append(away_until_closed())
        back()
    assert waits == [30.0, 60.0, 120.0, 240.0, CAMERA_SLEEP_MAX, CAMERA_SLEEP_MAX]
    away_until_closed()
    t += CAMERA_BACK_SOON_S + 1  # left closed a long while: back to the short wait
    col.active_scenes["h"] = "a"
    engine._tick(fake, t)
    assert "cam" not in engine._camera_wait


def test_a_switch_waits_for_a_slow_waking_source_too(monkeypatch):
    """A PNGtuber lets its pictures go asleep; a switch back waits for them like it does for a camera."""
    from sprigcast.render import engine as module

    engine, col = _engine()
    fake = FakePictures()
    engine.previews = None
    col.scenes[1].items = [SceneItem(source="soon")]
    tuber = engine._sources["soon"]
    tuber.slow_wake = True
    engine._tick(fake, 1.0)
    engine._tick(fake, 1.0 + SLEEP_AFTER + 0.1)
    assert tuber.asleep
    tuber.video_frame = lambda: None  # loading its pictures again
    new = col.model_copy(deep=True)
    new.active_scenes["h"] = "b"
    engine._start_transitions(col, new)
    engine._collection = new
    clock = [module.time.perf_counter()]
    monkeypatch.setattr(module.time, "perf_counter", lambda: clock[0])
    engine._tick(fake, 40.0)
    assert "h" in engine._waking and not tuber.asleep
    tuber.video_frame = lambda: np.zeros((8, 8, 4), dtype=np.uint8)
    engine._tick(fake, 40.1)
    assert "h" not in engine._waking


def test_a_source_near_its_budget_settles_instead_of_flapping(monkeypatch):
    """Instant replay at 5.1-5.2 ms switched between every frame and every 2nd one 6 times in 6 s (heavy run,
    2026-11-17). Back to every frame only once it's well under the budget."""
    from sprigcast.render import engine as module

    engine, col = _engine()
    fake = FakePictures()
    clock = [0.0]
    slow = engine._sources["game"]
    cost = [0.0053]

    def frame():
        clock[0] += cost[0]
        return np.zeros((8, 8, 4), dtype=np.uint8)
    slow.video_frame = frame
    real = module.time.perf_counter
    monkeypatch.setattr(module.time, "perf_counter", lambda: clock[0] + real() * 0)
    changes, last = 0, 1
    for phase in range(12):
        cost[0] = 0.0053 if phase % 2 == 0 else 0.0047
        for i in range(120):
            engine._tick(fake, 1.0 + phase * 2 + i / 60)
            now = engine._source_every.get("game", 1)
            changes += now != last
            last = now
    assert changes == 1 and last == 2
    cost[0] = 0.002  # well under: back to every frame
    for i in range(300):
        engine._tick(fake, 40.0 + i / 60)
    assert engine._source_every.get("game", 1) == 1


def test_a_bloom_coming_back_spreads_its_first_pictures_over_a_few_ticks(caplog):
    """PC 2026-11-18: switching back to a bloom of ~17 sources copied every first picture (GIFs, videos, cards) to the
    card in one tick, 130-220 ms. At most FIRST_UPLOAD_BYTES of first pictures go each tick, the rest the next; the
    switch waits for them (they had a picture when they went to sleep), and a log line names the slow ones."""
    import logging

    from sprigcast.render.engine import FIRST_UPLOAD_BYTES

    class Big(Sleeper):
        def video_frame(self):
            return np.zeros((1600, 1600, 4), dtype=np.uint8)  # ~10 MB, like a 1080p picture

    ids = ["g1", "g2", "g3", "g4"]
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id=i, kind="color", name=i) for i in ids + ["other"]],
        scenes=[Scene(id="heavy", name="Heavy", canvas="h", items=[SceneItem(source=i) for i in ids]),
                Scene(id="calm", name="Calm", canvas="h", items=[SceneItem(source="other")])],
        active_scenes={"h": "heavy"},
    )
    engine = Engine(col)
    engine.previews = frozenset({"h"})  # the canvas is shown: its sources count as seen
    engine._sources = {i: Big(i) for i in ids} | {"other": Sleeper("other")}
    col = engine._collection

    fake = FakePictures()
    engine._tick(fake, 1.0)
    assert set(ids) <= set(fake.uploaded)  # starting up: everything at once, as before
    col.active_scenes["h"] = "calm"
    engine._tick(fake, 2.0)
    assert all(engine._sources[i].asleep for i in ids) and engine._had_picture >= set(ids)
    back = col.model_copy(deep=True)
    back.active_scenes["h"] = "heavy"
    engine._wait_for_waking("h", col.scenes[1], back, "heavy")
    assert engine._waking["h"][2] == set(ids)  # the switch waits for their pictures
    engine._collection = back
    fake.uploaded.clear()
    with caplog.at_level(logging.INFO, logger="sprigcast.render.engine"):
        engine._tick(fake, 3.0)
    first = [i for i in fake.uploaded if i in ids]
    assert 0 < len(first) < len(ids) and len(first) * 1600 * 1600 * 4 <= FIRST_UPLOAD_BYTES + 1600 * 1600 * 4
    engine._tick(fake, 3.02)
    assert set(ids) <= set(fake.uploaded)  # the rest a tick later
    assert engine._still_waking(fake, "h", 3.03) is None  # all there: the switch lands


def test_a_plugins_settings_reach_the_engine_without_a_whole_garden(monkeypatch):
    """PC 2026-11-18: a stream timer hotkey copied and checked the whole garden on the window's thread (544 ms) and
    the stream skipped ~440 frames. Only the changed settings travel now, applied on top of any garden sent before."""
    from types import SimpleNamespace

    from sprigcast.control.native import commit_settings
    from sprigcast.core.events import ReplaceCollection, UpdateSourceSettings

    engine, col = _engine()
    updated = []
    engine._sources["game"].update = lambda settings: updated.append(dict(settings))
    engine.send(UpdateSourceSettings({"game": {"seconds": 5}}))
    assert engine._drain_commands(FakePictures())
    assert next(s for s in engine._collection.sources if s.id == "game").settings == {"seconds": 5}
    assert updated == [{"seconds": 5}]
    # A whole garden queued before newer settings: the settings still win.
    older = engine._collection.model_copy(deep=True)
    next(s for s in older.sources if s.id == "game").settings = {"seconds": 1}
    monkeypatch.setattr(engine, "_sync_sources", lambda pictures, *_: None)
    engine.send(ReplaceCollection(older))
    engine.send(UpdateSourceSettings({"game": {"seconds": 9}}))
    engine._drain_commands(FakePictures())
    assert next(s for s in engine._collection.sources if s.id == "game").settings == {"seconds": 9}

    light, full = [], []
    commit_settings(SimpleNamespace(commit_settings=light.append, commit=full.append), [1])
    commit_settings(SimpleNamespace(commit=full.append), [1], "timer")
    assert light == [[1]] and full == ["timer"]  # hosts without it (apps' test hosts) get the whole commit


def test_slow_wakes_are_spread_over_ticks(monkeypatch):
    """A bloom's sources waking all in one tick held that frame for every canvas (PC soak 2026-11-19): once waking
    has taken WAKE_BUDGET_S of a tick, the rest wake on the next ticks."""
    from sprigcast.render import engine as module

    engine, col = _engine()
    fake = FakePictures()
    col.scenes[1].items = [SceneItem(source=i) for i in ("game", "soon", "cam")]
    col.scenes[0].items = []
    col.active_scenes["h"] = "a"
    engine._tick(fake, 1.0)
    engine._tick(fake, 1.0 + CAMERA_SLEEP_AFTER + SLEEP_AFTER + 0.1)
    assert all(s.asleep for s in engine._sources.values())
    clock = [100.0]
    monkeypatch.setattr(module.time, "perf_counter", lambda: clock[0])

    def slow_wake(source):
        def wake():
            source.log.append("wake")
            clock[0] += module.WAKE_BUDGET_S * 1.5
        return wake

    for source in engine._sources.values():
        source.wake = slow_wake(source)
    col.active_scenes["h"] = "b"
    awake = []
    for step in range(3):
        engine._tick(fake, 50.0 + step / 60)
        awake.append(sum(not s.asleep for s in engine._sources.values()))
    assert awake == [1, 2, 3]
    assert all(s.log.count("wake") == 1 for s in engine._sources.values())


def test_a_source_going_back_and_forth_is_logged_once_in_a_while(monkeypatch, caplog):
    """PC 2026-11-25: a window capture at 4-5 ms switched about 10 times a minute, 101 log lines in 10 minutes."""
    import logging

    from sprigcast.render import engine as module

    engine, col = _engine()
    source = engine._sources["game"]
    now = [1000.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    caplog.set_level(logging.INFO, logger=module.log.name)
    for _ in range(10):  # slow, then quick, ten times over a minute or two
        for _ in range(60):
            engine._charge("game", source, 0.012)
        for _ in range(120):
            engine._charge("game", source, 0.0005)
        now[0] += 10
    lines = [r.getMessage() for r in caplog.records if "game" in r.getMessage() and "frame" in r.getMessage()]
    assert len(lines) == 2, lines  # the first slow-down and the recovery after it
    now[0] += module.BUDGET_LOG_S
    for _ in range(60):
        engine._charge("game", source, 0.012)
    lines = [r.getMessage() for r in caplog.records if "game" in r.getMessage() and "frame" in r.getMessage()]
    assert len(lines) == 3 and "more times since its last line" in lines[-1]


def _changes_of_pace(module, engine, now, minutes):
    """A source going between 3.7 and 5.3 ms every 3 s, as Chat Walkers did on Mikedog151's PC (SC-UAMXJJ)."""
    source, changes, before = engine._sources["game"], 0, 1
    for frame in range(minutes * 60 * 30):
        engine._charge("game", source, 0.0055 if frame // 90 % 2 == 0 else 0.0035)
        now[0] += 1 / 30
        every = engine._source_every.get("game", 1)
        changes, before = changes + (every != before), every
    return changes


def test_a_source_near_its_limit_keeps_an_even_pace(monkeypatch):
    from sprigcast.render import engine as module

    now = [1000.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    monkeypatch.setenv("SPRIGCAST_NO_STEADY_PACE", "1")
    assert _changes_of_pace(module, _engine()[0], now, 5) > 80
    monkeypatch.delenv("SPRIGCAST_NO_STEADY_PACE")
    engine, _col = _engine()
    assert _changes_of_pace(module, engine, now, 5) <= 14
    now[0] += module.BUDGET_HOLD_S  # quick for good: back to every frame once the hold is over
    for _ in range(120):
        engine._charge("game", engine._sources["game"], 0.001)
    assert engine._source_every["game"] == 1


def test_a_source_is_drawn_less_often_only_when_frames_are_short_of_time(monkeypatch, caplog):
    """The 24/7 Mac (2026-12-31): Chat Walkers at 5.4 ms was slowed in every fight, on a canvas using 5 of 33 ms."""
    import logging

    from sprigcast.render import engine as module

    now = [1000.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    caplog.set_level(logging.INFO, logger=module.log.name)

    def play(engine, seconds, cost, rest):
        """The source costs cost(t) seconds when it's drawn, everything else in a tick rest."""
        source, seen = engine._sources["game"], []
        for frame in range(int(seconds * 30)):
            spent = 0.0
            if frame % engine._source_every.get("game", 1) == 0:
                spent = cost(frame / 30)
                engine._charge("game", source, spent)
            engine._note_tick(rest + spent)
            now[0] += 1 / 30
            seen.append(engine._source_every.get("game", 1))
        return seen

    def fight(t):  # as in the log: over 5 ms for a while, under 4 a second later
        return 0.0056 if t % 4 < 2 else 0.0035

    def said(words):
        return [m for m in (r.getMessage() for r in caplog.records) if words in m]

    engine, _col = _engine()
    engine._interval = 1 / 30
    assert set(play(engine, 60, fight, 0.002)) == {1}  # room to spare: smooth all along
    assert len(said("drawn every frame all the same")) == 1 and "of 33.3 ms used" in said("all the same")[0]
    seen = play(engine, 60, fight, 0.018)  # short of time: slowed, at one steady pace
    assert seen[-1] == 2 and sum(a != b for a, b in zip(seen, seen[1:])) <= 1
    assert "of 33.3 ms)" in said("to keep the canvas on time")[0]
    assert play(engine, 70, fight, 0.002)[-1] == 1  # room again, though it costs as much as before
    monkeypatch.setattr("sprigcast.render.engine.SLOW_WITH_ROOM", True)
    engine, _col = _engine()
    engine._interval = 1 / 30
    assert 2 in play(engine, 60, fight, 0.002)


def test_a_camera_is_never_drawn_every_second_frame():
    """Mac build 36 (row 214): a 30 fps camera on a 60 fps canvas averaged 3.6-6.1 ms and flipped between every
    frame and every 2nd, skipping and doubling its pictures. It costs only when its next picture comes."""
    engine, _col = _engine()
    source = engine._sources["cam"]
    source.kind = "camera"
    for _ in range(120):
        engine._charge("cam", source, 0.012)
    assert engine._source_every.get("cam", 1) == 1
    source.kind = "color"
    for _ in range(120):
        engine._charge("cam", source, 0.012)
    assert engine._source_every["cam"] > 1  # anything else that slow is still drawn less often


def test_a_leaf_changed_off_screen_sleeps_before_its_update():
    """A garden switch gives an id to another garden's leaf: changed while awake and off screen, it goes to sleep
    first, so a Sleep page isn't opened (starting the page helper) only to be put to sleep the next tick."""
    engine, col = _engine()
    fake = FakePictures()
    for source in engine._sources.values():
        source.kind = "color"
        source.update = lambda settings, source=source: source.log.append("update")
    col.sources[1].settings = {"color": "#102030ff"}  # "soon": its bloom isn't on air
    col.sources[0].settings = {"color": "#302010ff"}  # "game": on air
    engine._sync_sources(fake)
    assert engine._sources["soon"].log == ["sleep", "update"] and engine._sources["soon"].asleep
    assert "soon" in fake.forgotten
    assert engine._sources["game"].log == ["update"] and not engine._sources["game"].asleep


def test_a_garden_switch_cuts_and_leaves_nothing_of_the_old_garden_drawn():
    """Another garden's bloom never fades out over the new one: its leaf ids are the new garden's now, and drawing
    it woke the new garden's Sleep pages with the same ids (the page helper started on every switch, PC 2026-12-09)."""
    from sprigcast.core.events import ReplaceCollection
    from sprigcast.core.scene import Transition

    engine, col = _engine()
    fake = FakePictures()
    engine._tick(fake, 100.0)
    new = col.model_copy(deep=True)
    new.transition = Transition(kind="fade", duration_ms=300)
    new.active_scenes = {"h": "b"}
    new.scenes[0].name = "Another garden's bloom"
    engine.commands.put(ReplaceCollection(new, another_garden=True))
    engine._drain_commands(fake)
    assert not engine._transitions and not engine._waking
    assert [s.id for s in engine._drawn_scenes(engine._collection)] == ["b"]
    same = new.model_copy(deep=True)
    same.active_scenes = {"h": "a"}
    engine.commands.put(ReplaceCollection(same))  # a switch in the same garden still fades
    engine._drain_commands(fake)
    assert "h" in engine._transitions


def test_the_log_tells_a_garden_switch_from_a_settings_change(caplog, monkeypatch):
    """(Dew's PC, 12-31) 40 "settings changed" lines with nobody changing anything: another garden's plugin with the
    same id has settings of its own."""
    from sprigcast.core.events import ReplaceCollection
    from sprigcast.render import engine as module

    monkeypatch.setattr(module, "_plugin_kind", lambda source: True)
    caplog.set_level("INFO", logger="sprigcast.render.engine")
    engine, col = _engine()
    for source, config in zip(engine._sources.values(), col.sources, strict=True):
        source.kind = config.kind
    fake = FakePictures()
    said = []
    for another_garden, bubbles in ((True, 1), (False, 2)):
        new = col.model_copy(deep=True)
        new.sources[2].settings = {"bubbles": bubbles}
        caplog.clear()
        engine.commands.put(ReplaceCollection(new, another_garden=another_garden))
        engine._drain_commands(fake)
        said.append([r.getMessage() for r in caplog.records if "(bubbles" in r.getMessage()])
    assert said == [["plugin color cam: settings loaded with another garden (bubbles)"],
                    ["plugin color cam: settings changed (bubbles)"]]


# ---- a canvas nobody takes a picture of (next-level item 2) --------------------------------------------------------

def test_sources_on_a_canvas_nobody_shows_or_sends_rest_after_a_while_and_wake_when_it_is_shown(caplog):
    engine, col = _engine()
    fake = FakePictures()
    engine.previews = frozenset()  # the window minimised, nothing going out
    caplog.set_level("INFO", logger="sprigcast.render.engine")
    engine._tick(fake, 1.0)
    engine._tick(fake, 1.0 + SLEEP_AFTER + 0.1)
    assert not engine._sources["game"].asleep  # a quick minimise and restore wakes nothing
    engine._tick(fake, 1.0 + UNTAKEN_SLEEP_AFTER + 0.1)
    assert engine._sources["game"].asleep and not engine._sources["cam"].asleep  # cameras keep their own wait
    assert any("nothing shows or sends the h canvas" in r.message for r in caplog.records)
    engine._tick(fake, 1.0 + CAMERA_SLEEP_AFTER + 0.1)
    assert engine._sources["cam"].asleep
    engine.previews = frozenset({"h"})  # shown again
    engine._tick(fake, 40.0)
    assert not engine._sources["game"].asleep and not engine._sources["cam"].asleep
    assert any("every canvas is shown or sent again" in r.message for r in caplog.records)


def test_a_recording_or_stream_of_the_canvas_keeps_its_sources_awake():
    engine, col = _engine()
    fake = FakePictures()
    engine.previews = frozenset()
    engine.add_frame_tap("h", lambda frame: None)
    engine._tick(fake, 1.0)
    engine._tick(fake, 1.0 + UNTAKEN_SLEEP_AFTER + 0.1)
    assert not engine._sources["game"].asleep


def test_staged_previews_and_clean_copies_count_as_taking_the_canvas():
    engine, _col = _engine()
    engine.previews = frozenset({"next:h"})
    assert engine._untaken_canvases() == frozenset()
    engine.previews = frozenset()
    engine.add_frame_tap("clean:h", lambda frame: None)
    assert engine._untaken_canvases() == frozenset()


def test_the_off_switch_keeps_sources_on_an_untaken_canvas_awake(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_SLEEP_UNTAKEN", "1")
    engine, _col = _engine()
    fake = FakePictures()
    engine.previews = frozenset()
    engine._tick(fake, 1.0)
    engine._tick(fake, 1.0 + UNTAKEN_SLEEP_AFTER + 0.1)
    assert not engine._sources["game"].asleep


def test_go_live_does_not_open_a_paused_camera():
    """Maple, build 9 Mac, 2026-12-11: Go Live turned the FaceTime camera on with no camera on air. A paused
    camera stays paused live until its bloom shows, then stays open."""
    engine, col = _engine()
    fake = FakePictures()
    col.active_scenes["h"] = "b"
    engine.sleep_policy = "all"
    engine._tick(fake, 1.0)
    engine._tick(fake, 1.0 + CAMERA_SLEEP_AFTER + 0.1)
    assert engine._sources["cam"].asleep
    engine.live = True
    engine._tick(fake, 40.0)
    assert engine._sources["cam"].asleep and engine._sources["cam"].log == ["sleep"]
    col.active_scenes["h"] = "a"  # its bloom on air: it opens, and stays open after
    engine._tick(fake, 41.0)
    assert not engine._sources["cam"].asleep
    col.active_scenes["h"] = "b"
    engine._tick(fake, 41.0 + CAMERA_SLEEP_AFTER + 0.1)
    assert not engine._sources["cam"].asleep


def test_a_camera_added_live_off_screen_is_not_opened(monkeypatch):
    from sprigcast.render import engine as module

    engine, col = _engine()
    engine._sources = {}
    engine.live = True
    col.active_scenes["h"] = "b"
    def make(kind, sid, settings):
        source = Sleeper(sid)
        if sid == "cam":
            source.kind = "camera"
        return source
    monkeypatch.setattr(module, "create_source", make)
    engine._sync_sources(FakePictures())
    assert engine._sources["cam"].log == ["sleep"] and engine._sources["cam"].asleep


def test_a_web_page_with_its_eye_off_sleeps_at_once_and_opens_fresh_when_shown():
    """(user 2026-12-15) the eye works like a bloom switch for web pages: off sleeps the page now, on loads it again."""
    engine, col = _engine()
    fake = FakePictures()
    engine._sources["game"].eye_off_sleeps_now = True
    engine._tick(fake, 100.0)
    col.scenes[0].items[0].visible = False
    engine._walks_of = None  # (edited in place: the app sends a new collection)
    engine._tick(fake, 100.5)
    assert engine._sources["game"].asleep  # no 5 s wait
    col.scenes[0].items[0].visible = True
    engine._walks_of = None  # (edited in place: the app sends a new collection)
    engine._tick(fake, 101.0)
    assert engine._sources["game"].log == ["sleep", "wake"]


def test_a_garden_is_walked_once_until_it_changes(monkeypatch):
    """Every frame walked the whole garden again to see what shows: two thirds of the render thread's Python on a garden
    like the user's Main (185 blooms and sprigs), and a switch to it kept the window waiting (build 17, 2026-12-31)."""
    import sprigcast.render.engine as module
    from sprigcast.core.events import ReplaceCollection, UpdateSourceSettings

    monkeypatch.delenv("SPRIGCAST_WALK_ALWAYS", raising=False)
    engine, col = _engine()
    walks = []
    real = module._walk_visible
    monkeypatch.setattr(module, "_walk_visible", lambda *a: walks.append(a[3].id) or real(*a))
    for _ in range(5):
        assert engine._visible_sources() == {"game", "cam"} and engine._shown_sources() == {"game", "cam"}
    assert set(walks) == {"a"} and len(walks) == 1

    monkeypatch.setattr(engine, "_sync_sources", lambda pictures, *_: None)
    hidden = col.model_copy(deep=True)
    hidden.scenes[0].items[0].visible = False
    engine.send(ReplaceCollection(hidden))
    engine._drain_commands(FakePictures())
    assert engine._visible_sources() == {"cam"} and engine._shown_sources() == {"game", "cam"}
    before = len(walks)
    engine.send(UpdateSourceSettings({"game": {"seconds": 5}}))
    engine._drain_commands(FakePictures())
    engine._visible_sources()
    assert len(walks) > before  # a setting can show or hide what's in a sprig

    monkeypatch.setenv("SPRIGCAST_WALK_ALWAYS", "1")
    before = len(walks)
    engine._visible_sources()
    engine._visible_sources()
    assert len(walks) >= before + 2
