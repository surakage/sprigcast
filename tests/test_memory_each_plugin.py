"""Nothing new may keep memory with each use. The user, 2027-01-02, after build 18 climbed: "track anything new that is
added and make sure it is not causing the memory spike ... so that newer updates dont keep bringing it back".

Every store plugin, one at a time, each in a program of its own: it goes on screen, its made-up events fire, it plays
them out, it goes off screen. That is one round. Two things are checked:

* more rounds leave nothing more, neither in the program nor as pictures left with the engine;
* off screen it holds about what tests/memory_each_plugin.json says it did. Build 18's climb stopped at 48 MB, so it
  was a plugin that held too much as well as one that kept more.

A new plugin is in this test by itself, and has to be written down in that file. One that fails keeps something it
should let go: a list nobody empties, a cache without a limit, a picture kept under a new name each time.

    pytest tests/test_memory_each_plugin.py -k pond_cast -s                what one plugin holds, round by round
    SPRIGCAST_MEMORY_RECORD=1 pytest tests/test_memory_each_plugin.py      write down what they hold now (say why in the
                                                                           pull request when a number goes up)
"""

from __future__ import annotations

import ctypes
import gc
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")

WARM, ROUNDS = 5, 8          # rounds not judged, then the ones that are
STEP_S, ROUND_S = 0.5, 90.0  # a round plays this long, one picture each STEP_S (on a clock of its own)
MOST_EVENTS = 10             # a plugin's made-up events fired in each round
MORE_KB = 150                # a round may leave this much more (a name in a list, a line in a history)
ROOM_MB, ROOM = 4.0, 1.3     # off screen it may hold this much more than is written down (machines differ a little)
WRITTEN = Path(__file__).with_name("memory_each_plugin.json")
INSIDE = "SPRIGCAST_MEMORY_INSIDE"  # set in the plugin's own program
RECORD = os.environ.get("SPRIGCAST_MEMORY_RECORD") == "1"


class _Mallinfo(ctypes.Structure):
    _fields_ = [(name, ctypes.c_size_t) for name in
                "arena ordblks smblks hblks hblkhd usmblks fsmblks uordblks fordblks keepcost".split()]


def _held_kb() -> float:
    """What the program holds now: every block in use, Python's objects, pictures and the engine's included (not what
    it gave back and the system has not taken yet, which comes and goes)."""
    from sprigcast import critter_rig, critter_stage

    _let_workers_finish()
    while not critter_rig._QUEUE.empty():  # (this clock runs faster than critters' moves are painted: no line builds up)
        critter_rig._WANTED.discard(critter_rig._QUEUE.get())
    for _ in range(500):
        if not critter_rig._WANTED:
            break
        time.sleep(0.01)
    critter_rig.rest(time.monotonic() + 3600)  # (every plugin's critters: let go of once none was drawn for a while)
    critter_stage.rest()
    gc.collect()
    libc = ctypes.CDLL(None)
    libc.mallinfo2.restype = _Mallinfo
    info = libc.mallinfo2()
    return (info.uordblks + info.hblkhd) / 1024 + sys.getallocatedblocks() * 0.09  # (about 90 bytes each)


class _Engine:
    """Notes what it was handed and never told to forget, as the real one keeps it."""

    def __init__(self):
        self.kept: dict[str, int] = {}

    def upload(self, source_id, frame, order, *_a, keep=False, **_k):
        self.kept[source_id] = frame.nbytes

    def forget(self, source_id):
        self.kept.pop(source_id, None)

    def __getattr__(self, name):
        return lambda *a, **k: None


def _bridge():
    from sprigcast.render import native_bridge

    bridge = native_bridge.NativeCanvases.__new__(native_bridge.NativeCanvases)
    bridge.engine, bridge.failed = _Engine(), False
    bridge._arts, bridge._last_upload, bridge._media, bridge._lists = {}, {}, {}, 0
    bridge._resting, bridge._media_sizes, bridge._held = set(), {}, set()
    return bridge


def _plugins() -> list[str]:
    from sprigcast import plugin_store

    return [p.id for p in plugin_store.catalog()]


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    """Every store plugin installed and loaded, as the app does it: plugin id -> its sources' kinds."""
    import sprigcast.plugins as plugins
    from sprigcast import plugin_store
    from sprigcast.core.source import known_kinds, source_class

    folder = tmp_path_factory.mktemp("plugins")
    for plugin in plugin_store.catalog():
        plugin_store.install(folder, plugin)
    plugins.load_plugins(folder)
    kinds: dict[str, list[str]] = {}
    for kind in known_kinds():
        module = sys.modules.get(getattr(source_class(kind), "__module__", ""))
        about = getattr(module, "PLUGIN", None)
        if about:
            kinds.setdefault(about["id"], []).append(kind)
    return kinds


counted = pytest.mark.skipif(not sys.platform.startswith("linux") or not hasattr(ctypes.CDLL(None), "mallinfo2"),
                             reason="counted by Linux's memory allocator")


def _played(plugin: str, count: int, tmp_path) -> dict[str, list]:
    """A program of its own plays the plugin: kind -> (MB in the program, MB with the engine) after each round."""
    out = tmp_path / f"rounds-{count}.json"
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--no-header",
                           f"{__file__}::test_inside"], env={**os.environ, INSIDE: f"{plugin}|{out}|{count}"},
                          capture_output=True, text=True, timeout=240, check=False)
    assert out.exists(), f"{plugin} couldn't be played: {done.stdout[-3000:]}{done.stderr[-1000:]}"
    return json.loads(out.read_text())


def _judged(played: dict[str, list], warm: int) -> tuple[list[str], dict[str, list[float]]]:
    """(what is wrong, kind -> what it holds off screen)"""
    wrong, now = [], {}
    for kind, rounds in played.items():
        said = ", ".join(f"{program:.1f}+{engine:.1f}" for program, engine in rounds)
        print(f"\n{kind} holds, program + the engine's pictures, in MB: {said}")
        judged, half = rounds[warm:], (len(rounds) - warm) // 2
        # (written down: a usual round; compared with it: the least of them. Background work never makes one fail)
        now[kind] = [round(max(0.0, sorted(one[n] for one in judged)[half if RECORD else 0]), 1) for n in (0, 1)]
        for n, what in enumerate(("the program", "the engine's pictures")):
            # The least of some rounds: what is being made in the background at the end of one doesn't count. And the
            # usual round has to rise as well: Critter Catch went 6, 28, 28, 6 MB on GitHub, and that is no climb.
            then, later = (sorted(one[n] for one in part) for part in (judged[:half], judged[half:]))
            # And the usual round has to pass the most it held before: PNGtuber fills its store of pictures up to a limit and starts
            # over (3 up to 29 MB, again and again), which looked like a climb when the last rounds fell on the way up.
            most = max(one[n] for one in rounds[min(WARM, warm):warm + half])
            middle = len(later) // 2
            more = 1024 * min((later[0] - then[0]) / half, (later[middle] - then[len(then) // 2]) / half,
                              (later[middle] - most) / (middle + 1))
            if more > MORE_KB:
                wrong.append(f"{kind} leaves about {more:,.0f} KB more in {what} with each round: {said}")
    return wrong, now


def test_only_a_climb_is_called_one():
    """Every round 1 MB more is a climb; films that are there in most rounds and gone in a few aren't."""
    climb = [(10.0 + n, 0.0) for n in range(13)]
    assert "x leaves about 1,024 KB more in the program with each round" in _judged({"x": climb}, 5)[0][0]
    comes_and_goes = [(mb, 0.0) for mb in (27, 27, 28, 28, 6, 6, 29, 29, 31, 27, 29, 30, 6, 27, 28, 28, 27)]
    assert _judged({"critter_catch": comes_and_goes}, 9)[0] == []
    fills = [(mb, 0.0) for mb in (9.1, 14.9, 14.9, 16.1, 17.5, 19.2, 19.0, 19.7, 24.8, 29.1, 21.6, 20.1, 20.2, 21.6, 20.2,
                                  2.8, 3.1, 4.9, 9.0, 11.1, 12.0, 13.2, 14.4, 16.1, 17.8, 19.0, 21.8, 24.7, 26.1, 27.4, 28.0)]
    assert _judged({"pngtuber": fills}, 15)[0] == []  # a store that fills up to its limit and starts over
    assert _judged({"x": [*fills[:15], *((21.0 + n, 0.0) for n in range(16))]}, 15)[0]  # past that limit: a climb


@pytest.fixture(scope="module")
def played(request, tmp_path_factory):
    """plugin -> its rounds, for the plugins this run asks for: a few programs at once, as they mostly wait for one core."""
    asked = [item.callspec.params["plugin"] for item in request.session.items
             if item.module is request.module and hasattr(item, "callspec")]
    with ThreadPoolExecutor(max(1, min(4, (os.cpu_count() or 2) - 1))) as pool:
        yield {plugin: pool.submit(_played, plugin, ROUNDS, tmp_path_factory.mktemp("rounds")) for plugin in asked}


@counted
@pytest.mark.parametrize("plugin", _plugins())
def test_a_plugin_keeps_nothing_more_with_each_use(plugin, played, tmp_path):
    wrong, now = _judged(played[plugin].result(), WARM)
    if wrong:  # a cache still filling up, or background work: many more rounds tell, the last of them judged
        wrong, now = _judged(_played(plugin, 5 * ROUNDS, tmp_path), WARM + 3 * ROUNDS)
    assert not wrong, "; ".join(wrong)
    written = json.loads(WRITTEN.read_text()) if WRITTEN.exists() else {}
    if RECORD:
        written.update(now)
        WRITTEN.write_text("{\n" + ",\n".join(f' "{k}": {json.dumps(v)}' for k, v in sorted(written.items())) + "\n}\n")
        return
    for kind, held in now.items():
        assert kind in written, (f"{kind} is new: run SPRIGCAST_MEMORY_RECORD=1 pytest {Path(__file__).name} -k {plugin} "
                                 f"to write down what it holds off screen ({held[0]} + {held[1]} MB)")
        for n, what in enumerate(("the program", "the engine's pictures")):
            most = max(written[kind][n] + ROOM_MB, written[kind][n] * ROOM)
            assert held[n] <= most, (f"{kind} holds {held[n]} MB in {what} off screen, {written[kind][n]} MB is written "
                                     f"down in {WRITTEN.name}")


@counted
@pytest.mark.skipif(INSIDE not in os.environ, reason="run by the test above, in a program of its own")
def test_inside(store, monkeypatch, qapp):
    from sprigcast.core import drawn, previews
    from sprigcast.core.source import create_source, source_class

    plugin, out, count = os.environ[INSIDE].split("|")
    from sprigcast.core import workers

    workers.warm_qt_enums()  # as the app does at its start: a worker painting first (Snap) met this thread in them
    ahead, real, found = [0.0], time.monotonic, {}
    monkeypatch.setattr(time, "monotonic", lambda: real() + ahead[0])
    monkeypatch.setattr(drawn, "ENGINE", True)
    monkeypatch.setattr(drawn, "MARQUEE", True)
    for kind in store.get(plugin, []):  # (none: nothing of it is drawn on a bloom)
        cls, bridge = source_class(kind), _bridge()
        settings = dict(getattr(cls, "defaults", {}) or {})
        before = _held_kb()
        source = create_source(kind, f"{kind}-1", settings)
        fire = [one[0] for one in cls.simulations(settings)][:MOST_EVENTS]
        rounds = found[kind] = []
        source.start()
        try:
            for _ in range(WARM + int(count)):
                _one_round(source, fire, bridge, ahead, previews)
                rounds.append(((_held_kb() - before) / 1024, sum(bridge.engine.kept.values()) / 2**20))
        finally:
            source.stop()
    Path(out).write_text(json.dumps(found))


def _one_round(source, fire, bridge, ahead, previews) -> None:
    """On screen, its events fired a few seconds apart and played out, then off screen, as render/engine.py does it."""
    from sprigcast.core import workers

    source.asleep = False
    bridge.shown_again(source.id)
    source.wake()
    steps = int(ROUND_S / STEP_S)
    for step in range(steps):
        if step % 8 == 0 and step // 8 < len(fire):
            with previews.quiet():
                source.simulate(fire[step // 8])
            _let_workers_finish()
        ahead[0] += STEP_S
        _show(bridge, source)
        workers.picture(int).result(20)  # (a card painted off the render thread is there for the next step)
    source.asleep = True
    source.sleep()
    if getattr(source, "keeps_picture", False):
        bridge.rest(source.id)
    else:
        bridge.forget_asleep(source.id)


def _show(bridge, source) -> None:
    from sprigcast.core import drawn

    if hasattr(source, "read_block"):  # the mixer's turn: a sound is read to its end
        for _ in range(4):
            source.read_block(int(STEP_S * 48000 / 4))
    picture = source.video_frame()
    if isinstance(picture, drawn.Drawn):
        bridge.draw_list(source.id, picture)


def _let_workers_finish() -> None:
    import threading

    from sprigcast.core import workers

    pool = workers.pool()
    everyone = threading.Barrier(pool._max_workers + 1)
    for _ in range(pool._max_workers):
        pool.submit(everyone.wait, 20)
    everyone.wait(20)
