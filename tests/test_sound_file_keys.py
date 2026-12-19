"""Hotkeys for sound files (user 2026-12-19: "setup hotkey for audio so they can use it to play and pause")."""

from sprigcast.app.hotkeys import MEDIA_PREFIX, sections
from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig


def test_sound_files_get_their_own_keys_with_play_and_pause():
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=64, height=36)], sources=[SourceConfig(id="m1", kind="media", name="Lofi", settings={"path": "C:/a/lofi.mp3"}),
                                   SourceConfig(id="m2", kind="media", name="Intro", settings={"path": "C:/a/intro.mp4"}),
                                   SourceConfig(id="m3", kind="media", name="New", settings={"only": "sound"})])
    groups = dict(sections(col))
    sounds = dict(groups["Sound files"])
    assert sounds[f"{MEDIA_PREFIX}m1:play"] == "Lofi: play" and sounds[f"{MEDIA_PREFIX}m1:pause"] == "Lofi: pause"
    assert f"{MEDIA_PREFIX}m1:toggle" in sounds and f"{MEDIA_PREFIX}m3:stop" in sounds
    assert all(":m2:" not in k and not k.startswith(f"{MEDIA_PREFIX}m2") for k in sounds)
    assert f"{MEDIA_PREFIX}m2:toggle" in dict(groups["Videos"])


def test_a_play_or_pause_key_runs_its_job():
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow

    done = []
    source = SimpleNamespace(play=lambda: done.append("play"), pause=lambda: done.append("pause"), info=lambda: {},
                             toggle=None, restart=None, stop_playing=None)
    window = SimpleNamespace(media_source=lambda _id: source, control=None, _with_track=lambda _id, info: info)
    for what in ("play", "pause"):
        MainWindow.media_control(window, "m1", what)
    assert done == ["play", "pause"]
