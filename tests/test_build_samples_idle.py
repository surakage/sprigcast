"""Build shows a plugin's sample where it sits while it has nothing to show, whatever its status says (Dew's app
sweep, 0.6 test build 2: Alerts, Chat Walkers, Critter Catch, Emote Wall and Punishments said "waiting for ..." and
so were never marked idle; the canvas showed nothing)."""

from sprigcast.core.events import SourceInfo


def test_a_waiting_plugin_with_a_clear_picture_is_reported_idle():
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.render.engine import Engine

    col = SceneCollection(canvases=[Canvas(id="h", width=64, height=36)],
                          sources=[SourceConfig(id="w", kind="color", name="W")],
                          scenes=[Scene(id="a", name="A", canvas="h", items=[SceneItem(source="w")])],
                          active_scenes={"h": "a"})
    engine = Engine(col)

    class Waiting:
        idle, status = True, "Waiting: walkers come when you go live."

    engine._sources = {"w": Waiting()}
    info = SourceInfo(sizes={}, statuses={"w": Waiting.status},
                      idle=frozenset(sid for sid, src in engine._sources.items() if src.idle))
    assert info.idle == {"w"} and info.statuses["w"].startswith("Waiting")  # the note is kept for the inspector


def test_build_samples_use_the_idle_set(monkeypatch):
    from types import SimpleNamespace

    from sprigcast.app import main_window

    monkeypatch.setattr(main_window, "sample_image", lambda kind, settings: f"sample of {kind}")
    window = SimpleNamespace(
        source_statuses={"walkers": "Waiting: walkers come when you go live.", "cam": "ok"},
        source_idle=frozenset({"walkers"}),
        collection=SimpleNamespace(sources=[SimpleNamespace(id="walkers", kind="chat_walkers", name="Chat Walkers",
                                                            settings={}),
                                            SimpleNamespace(id="cam", kind="camera", name="Cam", settings={})]),
        _build_drawn_sources=lambda: {"walkers", "cam"})
    got = main_window.MainWindow._idle_samples(window)
    assert got == {"walkers": ("sample of chat_walkers", "Chat Walkers")}


def test_build_paints_samples_only_for_what_it_shows(monkeypatch):
    """Maple, Mac 0.6 build 5: 37 plugin sprigs in a bloom nobody had open still had a sample painted and kept each
    (+1 GB, +13% CPU idle). Only what Build's canvases and sprig editor show gets one."""
    from types import SimpleNamespace

    from sprigcast.app import main_window
    from sprigcast.core.scene import Canvas, PART_KIND, Scene, SceneCollection, SceneItem, SourceConfig

    painted = []
    monkeypatch.setattr(main_window, "sample_image", lambda kind, settings: painted.append(kind) or kind)
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="a1", kind="alerts", name="Alerts"), SourceConfig(id="w1", kind="chat_walkers",
                                                                                  name="Walkers"),
                 SourceConfig(id="pa", kind=PART_KIND, name="Alerts", settings={"scene": "sa"}),
                 SourceConfig(id="pw", kind=PART_KIND, name="Walkers", settings={"scene": "sw"})],
        scenes=[Scene(id="open", name="Open", canvas="h", items=[SceneItem(source="pa")]),
                Scene(id="shut", name="T Plugins", canvas="h", items=[SceneItem(source="pw")]),
                Scene(id="sa", name="Alerts", canvas="h", kind="part", items=[SceneItem(source="a1")]),
                Scene(id="sw", name="Walkers", canvas="h", kind="part", items=[SceneItem(source="w1")])])
    shown = SimpleNamespace(scene=col.scene("open"), isVisible=lambda: True)
    hidden = SimpleNamespace(scene=col.scene("shut"), isVisible=lambda: False)
    window = SimpleNamespace(mode="build", collection=col, previews={"h": shown}, part_preview=hidden,
                             source_statuses={}, source_idle=frozenset({"a1", "w1"}))
    window._build_drawn_sources = lambda: main_window.MainWindow._build_drawn_sources(window)
    assert main_window.MainWindow._idle_samples(window) == {"a1": ("alerts", "Alerts")} and painted == ["alerts"]
    window.mode = "live"
    assert main_window.MainWindow._idle_samples(window) == {} and window._samples_kept == {}  # let go in Live


def test_empty_captions_are_marked_clear_at_their_own_size():
    from pathlib import Path

    from sprigcast.core.painted import Clear
    from sprigcast.core.source import source_class
    from sprigcast.plugins import load_plugin_file

    load_plugin_file(Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "store" / "live_captions.py")
    cls = source_class("live_captions")
    source = cls("cap-1", dict(cls.defaults))
    try:
        frame = source.video_frame()
        assert isinstance(frame, Clear) and frame.shape[0] > 2 and frame.shape[1] > 2
    finally:
        source.stop()


def test_samples_painted_after_a_garden_switch_are_spread_over_polls(monkeypatch):
    """Dew, build 14: a garden switch painted every plugin's sample at once on the window's thread (345 ms)."""
    import time as clock
    from types import SimpleNamespace

    from sprigcast.app import main_window

    def slow(kind, settings):
        clock.sleep(main_window.SAMPLE_BUDGET_MS / 1000 + 0.002)
        return f"sample of {kind}"

    monkeypatch.setattr(main_window, "sample_image", slow)
    ids = ("a", "b", "c")
    window = SimpleNamespace(
        source_statuses={i: "idle" for i in ids}, source_idle=frozenset(ids),
        collection=SimpleNamespace(sources=[SimpleNamespace(id=i, kind=f"k{i}", name=i, settings={}) for i in ids]),
        _build_drawn_sources=lambda: set(ids))
    seen = [set(main_window.MainWindow._idle_samples(window)) for _ in ids]
    assert seen == [{"a"}, {"a", "b"}, {"a", "b", "c"}]  # one more each poll, the painted ones kept


def test_a_plugin_never_painted_goes_before_one_painted_again(monkeypatch):
    """Dew, build 15: Break & End Guard's sprig showed an empty sample box until the canvas was switched."""
    import time as clock
    from types import SimpleNamespace

    from sprigcast.app import main_window

    painted = []

    def slow(kind, settings):
        painted.append(kind)
        clock.sleep(main_window.SAMPLE_BUDGET_MS / 1000 + 0.002)
        return f"sample of {kind}"

    monkeypatch.setattr(main_window, "sample_image", slow)
    ticking = SimpleNamespace(id="t", kind="ticking", name="t", settings={"n": 0})
    guard = SimpleNamespace(id="g", kind="guard", name="g", settings={})
    window = SimpleNamespace(source_statuses={}, source_idle=frozenset({"t", "g"}),
                             collection=SimpleNamespace(sources=[ticking, guard]),
                             _build_drawn_sources=lambda: {"t", "g"})
    assert set(main_window.MainWindow._idle_samples(window)) == {"t"}
    ticking.settings = {"n": 1}  # its settings change every second
    got = main_window.MainWindow._idle_samples(window)
    assert painted == ["ticking", "guard"] and got["g"][0] == "sample of guard"
    assert got["t"][0] == "sample of ticking"  # its last sample still shows until it's painted again


def _break_guard_kind() -> None:
    """Break & End Guard's kind, registered: importing its module only registers it the first time, and a store
    test that removed the installed copy can leave it unregistered (it ran last in test_break_guard.py)."""
    from sprigcast.core import source
    from sprigcast.store import break_guard

    if source.source_class("break_guard") is None:
        source.register("break_guard")(break_guard.BreakGuardSource)


def test_a_plugin_the_engine_has_not_opened_shows_its_sample(monkeypatch):
    """Dew, build 16: Break & End Guard's sprig opened from the Sprigs list, with no bloom on view using it, showed an
    empty box (the engine hadn't opened it, so it had no status and wasn't idle). A plain leaf (a camera) doesn't."""
    from types import SimpleNamespace

    from sprigcast.app import main_window
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    _break_guard_kind()

    monkeypatch.setattr(main_window, "sample_image", lambda kind, settings: kind)
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="g", kind="break_guard", name="Guard"),
                 SourceConfig(id="c", kind="camera", name="Cam")],
        scenes=[Scene(id="sg", name="Guard", canvas="h", kind="part",
                      items=[SceneItem(source="g"), SceneItem(source="c")])])
    shown = SimpleNamespace(scene=col.scene("sg"), isVisible=lambda: True)
    window = SimpleNamespace(mode="build", collection=col, previews={}, part_preview=shown,
                             source_statuses={}, source_idle=frozenset())
    window._build_drawn_sources = lambda: main_window.MainWindow._build_drawn_sources(window)
    assert main_window.MainWindow._idle_samples(window) == {"g": ("break_guard", "Guard")}


def test_an_open_but_asleep_plugin_shows_its_sample(monkeypatch):
    """Dew, build 19: on Horizontal, Break & End Guard's sprig still showed an empty box. The engine had it open
    ("ok") but asleep, so it never drew and wasn't idle; viewing Vertical woke it. A camera asleep gets nothing."""
    from types import SimpleNamespace

    from sprigcast.app import main_window
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    _break_guard_kind()

    monkeypatch.setattr(main_window, "sample_image", lambda kind, settings: kind)
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="g", kind="break_guard", name="Guard"),
                 SourceConfig(id="c", kind="camera", name="Cam")],
        scenes=[Scene(id="sg", name="Guard", canvas="h", kind="part",
                      items=[SceneItem(source="g"), SceneItem(source="c")])])
    shown = SimpleNamespace(scene=col.scene("sg"), isVisible=lambda: True)
    window = SimpleNamespace(mode="build", collection=col, previews={}, part_preview=shown,
                             source_statuses={"g": "ok", "c": "ok"}, source_idle=frozenset(),
                             source_asleep=frozenset({"g", "c"}))
    window._build_drawn_sources = lambda: main_window.MainWindow._build_drawn_sources(window)
    assert main_window.MainWindow._idle_samples(window) == {"g": ("break_guard", "Guard")}
    assert window.source_idle == {"g"}  # so the previews paint it
    window.source_asleep, window.source_idle = frozenset(), frozenset()  # awake and drawing: its own picture
    assert main_window.MainWindow._idle_samples(window) == {}
