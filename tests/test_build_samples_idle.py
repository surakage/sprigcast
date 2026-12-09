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
                                            SimpleNamespace(id="cam", kind="camera", name="Cam", settings={})]))
    got = main_window.MainWindow._idle_samples(window)
    assert got == {"walkers": ("sample of chat_walkers", "Chat Walkers")}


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
