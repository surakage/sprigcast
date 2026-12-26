"""Sound file playlists (user 2026-12-19 "Go ahead" on OBS's VLC-style playlist with shuffle)."""

import random
from types import SimpleNamespace

import pytest

from sprigcast import playlist
from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig

FILES = ["C:/m/a.mp3", "C:/m/b.mp3", "C:/m/c.mp3", "C:/m/d.mp3"]


def test_tracks_leave_out_blanks_and_repeats():
    assert playlist.tracks({"playlist": ["a.mp3", "", "a.mp3", "b.mp3"]}) == ["a.mp3", "b.mp3"]
    assert playlist.tracks({"playlist": "a.mp3"}) == [] and not playlist.is_playlist({"playlist": ["a.mp3"]})
    assert playlist.is_playlist({"playlist": FILES}) and playlist.loops({}) is True


def test_in_order_it_steps_and_loops_or_stops_at_the_end():
    order = playlist.Order()
    s = {"playlist": FILES}
    assert order.step(s, FILES[0], 1) == FILES[1]
    assert order.step(s, FILES[3], 1) == FILES[0]  # the list loops by default
    assert order.step(s, FILES[0], -1) == FILES[3]
    assert order.step({**s, "loop_list": False}, FILES[3], 1) is None
    assert order.step({**s, "loop_list": False}, FILES[0], -1) is None
    assert order.step(s, "C:/m/gone.mp3", 1) == FILES[0]  # a file no longer listed: the list from its start


def test_shuffle_plays_each_once_a_round_and_never_one_twice_in_a_row():
    order = playlist.Order(random.Random(7))
    s = {"playlist": FILES, "shuffle": True}
    for _ in range(30):
        first = order.order(s)
        assert sorted(first) == sorted(FILES)
        at = first[0]
        heard = [at]
        for _ in range(3):
            at = order.step(s, at, 1)
            heard.append(at)
        assert sorted(heard) == sorted(FILES)  # each once before any again
        again = order.step(s, at, 1)
        assert again != at and sorted(order.order(s)) == sorted(FILES)


def test_label_names_the_song_and_where_it_is():
    assert playlist.label({"playlist": FILES}, FILES[1]) == "b (2 of 4)"
    assert playlist.label({"playlist": FILES}, "C:/m/other.ogg") == "other"


class _Source:
    def __init__(self, path):
        self.settings = {"path": path}
        self.state = "playing"
        self.position = 10.0
        self.played = self.restarted = 0

    def play(self):
        self.played += 1
        self.state = "playing"

    def restart(self):
        self.restarted += 1
        self.position = 0.0

    def info(self):
        return {"state": self.state, "position": self.position, "duration": 60.0, "video": False}


def _window(settings):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    config = SourceConfig(id="m1", kind="media", name="Lofi", settings=settings)
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=64, height=36)], sources=[config])
    source = _Source(settings["path"])
    window = QObject()
    window.collection = col
    window.media_source = lambda _id: source
    window.changed = 0

    def changed(sources):  # the light way: only this leaf's settings, no Undo step
        assert sources == [config]
        window.changed += 1
        source.settings = dict(config.settings)  # the engine hands the player its new file
        source.state = "stopped"

    window._settings_changed = changed
    return window, config, source


def test_when_a_file_ends_the_next_one_plays():
    from sprigcast.app.playlists import Playlists

    window, config, source = _window({"path": FILES[0], "playlist": FILES, "loop": True})
    lists = Playlists(window)
    lists.watch()
    assert lists.timer.isActive()
    lists.look()
    source.state = "ended"
    lists.look()
    assert config.settings["path"] == FILES[1] and config.settings["loop"] is False and window.changed == 1
    lists.look()  # its player has the file now: it plays
    assert source.played == 1 and source.state == "playing"
    lists.look()
    assert config.settings["path"] == FILES[1]  # nothing more while it plays
    config.settings = {"path": FILES[1]}  # the list taken away
    lists.watch()
    assert not lists.timer.isActive()


def test_previous_a_few_seconds_in_starts_the_file_over():
    from sprigcast.app.playlists import Playlists

    window, config, source = _window({"path": FILES[2], "playlist": FILES})
    lists = Playlists(window)
    assert lists.step("m1", -1) and source.restarted == 1 and config.settings["path"] == FILES[2]
    source.position = 1.0
    assert lists.step("m1", -1) and config.settings["path"] == FILES[1]
    assert lists.step("m1", 1) and config.settings["path"] == FILES[2]
    config.settings = {**config.settings, "loop_list": False, "path": FILES[3]}
    assert not lists.step("m1", 1)  # the end of a list that doesn't loop


def test_next_and_previous_without_a_list():
    from sprigcast.app.main_window import MainWindow

    source = _Source("C:/m/a.mp3")
    config = SourceConfig(id="m1", kind="media", name="Lofi", settings={"path": "C:/m/a.mp3"})
    window = SimpleNamespace(media_source=lambda _id: source, control=None,
                             collection=SimpleNamespace(sources=[config]),
                             playlists=SimpleNamespace(step=lambda *_a: False))
    window._with_track = lambda sid, info: MainWindow._with_track(window, sid, info)
    MainWindow.media_control(window, "m1", "next")
    assert source.restarted == 0
    MainWindow.media_control(window, "m1", "previous")
    assert source.restarted == 1  # a single file: Previous starts it over
    config.settings = {"path": FILES[1], "playlist": FILES}
    info = MainWindow.media_control(window, "m1", "info")
    assert info["track"] == "b (2 of 4)" and info["tracks"] == 4


def test_a_playlist_gets_next_and_previous_keys():
    from sprigcast.app.hotkeys import MEDIA_PREFIX, sections

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=64, height=36)],
                          sources=[SourceConfig(id="m1", kind="media", name="Lofi",
                                                settings={"path": FILES[0], "playlist": FILES}),
                                   SourceConfig(id="m2", kind="media", name="Ding", settings={"path": "C:/s/d.mp3"})])
    sounds = dict(dict(sections(col))["Sound files"])
    assert sounds[f"{MEDIA_PREFIX}m1:next"] == "Lofi: next" and f"{MEDIA_PREFIX}m1:previous" in sounds
    assert f"{MEDIA_PREFIX}m2:next" not in sounds


def test_the_api_steps_and_shuffles_a_playlist():
    from test_control_native import _api, _ok

    api, host = _api()
    host.collection.sources.append(SourceConfig(id="m9", kind="media", name="Lofi",
                                                settings={"path": FILES[0], "playlist": FILES}))
    host.media["m9"] = {"state": "playing", "position": 1.0, "duration": 60.0, "video": False}
    status = _ok(api, "media.status", media="Lofi")
    assert status["playlist"] == FILES and status["shuffle"] is False
    asked = []
    real = host.media_control
    host.media_control = lambda sid, what, seconds=None: asked.append(what) or real(sid, what, seconds)
    _ok(api, "media.next", media="Lofi")
    _ok(api, "media.previous", media="m9")
    assert asked == ["next", "previous"]
    assert _ok(api, "media.shuffle", media="Lofi")["shuffle"] is True and "sources" in host.commits
    assert _ok(api, "media.shuffle", media="Lofi", on=True)["shuffle"] is True
    assert _ok(api, "media.shuffle", media="Lofi")["shuffle"] is False


def test_the_settings_card_holds_the_list(monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QFileDialog

    QApplication.instance() or QApplication([])
    from sprigcast.app.media_dialog import MediaDialog

    one = MediaDialog("Lofi", {"path": FILES[0]}, only="sound")
    one.show()
    assert one.playlist_list.count() == 1 and not one.shuffle_row.isVisible()
    assert one.rows["loop"][0].text() == "Loop" and one.values()["playlist"] == []
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: (FILES[1:3], ""))
    one._add_files()
    assert one.playlist_list.count() == 3 and one.shuffle_row.isVisible()
    assert one.rows["loop"][0].text() == "Loop the List"
    values = one.values()
    assert values["playlist"] == FILES[:3] and values["loop"] is False and values["path"] == FILES[0]

    d = MediaDialog("Lofi", {"path": FILES[1], "playlist": FILES, "shuffle": True, "loop_list": False}, only="sound")
    d.show()
    assert d.shuffle.isChecked() and not d.loop.isChecked()  # the list's loop, not the file's
    d.playlist_list.item(1).setSelected(True)
    d._remove_files()
    values = d.values()
    assert FILES[1] not in values["playlist"] and values["path"] == FILES[0] and values["loop_list"] is False
    assert MediaDialog("Clip", {"path": "C:/v/a.mp4"}).playlist_box is None  # a video has none


def test_a_playlist_plays_from_a_folder(tmp_path, monkeypatch):
    """(user 2026-12-19) "for the playlist add a feature to play from a folder as well along with adding tracks"."""
    import os
    import time

    folder = tmp_path / "Lofi"
    folder.mkdir()
    for name in ("b.mp3", "A.wav", "notes.txt"):
        (folder / name).write_bytes(b"")
    s = {"path": str(folder / "A.wav"), "playlist_folder": str(folder)}
    assert playlist.tracks(s) == [str(folder / "A.wav"), str(folder / "b.mp3")]  # its sound files, A-Z
    assert playlist.is_playlist(s)
    (folder / "c.ogg").write_bytes(b"")  # a file put in later joins on its own
    later = time.time_ns() + 2_000_000_000
    os.utime(folder, ns=(later, later))
    assert len(playlist.tracks(s)) == 2  # looked at again only after FOLDER_LOOK_S (the window's thread asks 2/s)
    monkeypatch.setattr(playlist, "FOLDER_LOOK_S", 0.0)
    assert playlist.tracks(s)[-1] == str(folder / "c.ogg")

    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QFileDialog

    QApplication.instance() or QApplication([])
    from sprigcast.app.media_dialog import MediaDialog

    d = MediaDialog("Lofi", {"path": FILES[0]}, only="sound")
    d.show()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(folder))
    d._add_folder()
    assert d.playlist_list.count() == 3 and d.playlist_remove.text() == "Remove Folder"
    assert "Lofi" in d.playlist_note.text()
    values = d.values()
    assert values["playlist_folder"] == str(folder) and values["playlist"] == []
    assert values["path"] == str(folder / "A.wav") and values["loop"] is False
    # Adding files to it makes a list of its own, the folder's files first
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: (FILES[1:2], ""))
    d._add_files()
    values = d.values()
    assert values["playlist_folder"] == "" and values["playlist"][-1] == FILES[1] and len(values["playlist"]) == 4
    # Remove Folder takes the folder away
    d2 = MediaDialog("Lofi", s, only="sound")
    d2.show()
    d2._remove_files()
    assert d2.values()["playlist_folder"] == ""


def test_crossfade_seconds_stay_in_range():
    assert playlist.crossfade_seconds({}) == 0.0 and playlist.crossfade_seconds({"crossfade_s": "x"}) == 0.0
    assert playlist.crossfade_seconds({"crossfade_s": 4}) == 4.0
    assert playlist.crossfade_seconds({"crossfade_s": 99}) == playlist.CROSSFADE_MAX_S
    assert playlist.crossfade_seconds({"crossfade_s": -2}) == 0.0


class _Tail:
    def __init__(self):
        self.done = self.closed = False

    def finished(self, now=None):
        return self.done

    def close(self):
        self.closed = True


class _Mixer:
    def __init__(self):
        self.extras = []

    def add_extra(self, sound):
        self.extras.append(sound)

    def remove_extra(self, sound):
        self.extras.remove(sound)


def test_near_the_end_the_next_track_fades_in_over_it():
    """(user 2026-12-20 via Maple, 24/7 music) crossfade_s before the end the next track starts on its own player; the
    old one is mixed until it has faded out, then closed."""
    from sprigcast.app.playlists import Playlists

    window, config, source = _window({"path": FILES[0], "playlist": FILES, "crossfade_s": 4})
    window.engine = SimpleNamespace(mixer=_Mixer())
    asked, tails = [], []
    source.duration = 60.0
    source.crossfading = lambda: bool(tails) and not tails[-1].done

    def crossfade_to(path, seconds):
        asked.append((path, seconds))
        tails.append(_Tail())
        return tails[-1]

    source.crossfade_to = crossfade_to
    lists = Playlists(window)
    source.position = 50.0
    lists.look()
    assert not asked  # not yet
    source.position = 56.5
    lists.look()
    assert asked == [(FILES[1], 4.0)] and config.settings["path"] == FILES[1] and window.changed == 1
    assert window.engine.mixer.extras == tails
    source.state, source.position = "playing", 1.0
    lists.look()
    assert len(asked) == 1 and source.played == 0  # the new track already plays: nothing to start
    tails[0].done = True
    lists.look()
    assert tails[0].closed and window.engine.mixer.extras == []

    config.settings = {**config.settings, "crossfade_s": 0}  # off: the list changes at the end as before
    source.position = 59.5
    lists.look()
    assert len(asked) == 1
    source.duration = 6.0  # a track shorter than two crossfades just changes at its end
    config.settings = {**config.settings, "crossfade_s": 4}
    source.position = 5.0
    lists.look()
    assert len(asked) == 1


def test_the_settings_card_holds_the_crossfade():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.media_dialog import MediaDialog

    d = MediaDialog("Lofi", {"path": FILES[0], "playlist": FILES, "crossfade_s": 4}, only="sound")
    d.show()
    assert d.crossfade_row.isVisible() and d.crossfade.value() == 4.0
    d.crossfade.setValue(6.5)
    assert d.values()["crossfade_s"] == 6.5 and d.crossfade.slider.value() == 65  # its slider follows the box
    d.crossfade.slider.setValue(30)
    assert d.values()["crossfade_s"] == 3.0  # and the box follows the slider
    d.fade_in.slider.setValue(15)
    assert d.values()["fade_in_s"] == 1.5 and d.fade_out.slider.maximum() == round(d.fade_out.maximum() * 10)
    one = MediaDialog("Lofi", {"path": FILES[0]}, only="sound")
    one.show()
    assert not one.crossfade_row.isVisible()


def test_a_refused_crossfade_leaves_a_shuffled_round_alone():
    """(Dew, 0.7 deep dive) asked every half second near the end of the last track of a shuffled round and refused
    each time (a video, the Python player), the round was mixed again at each ask: tracks skipped or played twice."""
    import random

    from sprigcast.app.playlists import Playlists

    settings = {"path": FILES[0], "playlist": FILES, "crossfade_s": 4, "shuffle": True}
    window, config, source = _window(settings)
    lists = Playlists(window)
    order = lists.orders[config.id] = playlist.Order(random.Random(7))
    last = order.order(config.settings)[-1]
    config.settings = {**config.settings, "path": last}
    source.duration, source.position = 60.0, 57.0
    source.crossfading = lambda: False
    source.crossfade_to = lambda path, seconds: None  # this player can't
    for _ in range(10):
        lists.look()
    assert order._order == order.order(config.settings) and order._order[-1] == last  # the round wasn't mixed again
    first, mix = order.peek(config.settings, last, 1)
    assert mix is not None and first == mix[0] != last and order._order[-1] == last  # (peeking moves nothing)
    nxt = order.step(config.settings, last, 1)  # the real step starts a new round
    assert nxt != last and order._order[0] == nxt


def test_peek_says_the_next_file_without_moving_on():
    order = playlist.Order()
    settings = {"playlist": FILES}
    assert order.peek(settings, FILES[0], 1) == (FILES[1], None)
    assert order.peek(settings, FILES[-1], 1) == (FILES[0], None)
    assert order.peek({"playlist": FILES, "loop_list": False}, FILES[-1], 1) == (None, None)


def test_a_video_in_the_list_is_left_out_and_never_stops_it(caplog):
    # (Dew, 0.7 build 3 PC) a video typed into a sound playlist sat at 0:00 for good, after Next too
    from sprigcast.app.playlists import Playlists

    caplog.set_level("INFO", logger="sprigcast.playlist")
    playlist._SAID_LEFT_OUT.clear()
    listed = FILES[:2] + ["C:/m/c-video.mp4"]
    assert playlist.tracks({"playlist": listed}) == FILES[:2]
    assert "a .mp4 file was left out" in caplog.text and "c-video" not in caplog.text  # no file names
    window, config, source = _window({"path": "C:/m/c-video.mp4", "playlist": listed})
    lists = Playlists(window)
    lists.look()  # the leaf is on the video: on to the list's first sound file
    assert config.settings["path"] == FILES[0]


def test_undo_leaves_the_track_that_plays_alone():
    from sprigcast.app.playlists import keep_playing

    def leaf(path, files=FILES, name="m1"):
        return SourceConfig(id=name, kind="media", name=name, settings={"path": path, "playlist": files, "loop": False})

    back = leaf(FILES[0])
    assert keep_playing([leaf(FILES[1])], [back]) and back.settings["path"] == FILES[1]
    assert not keep_playing([leaf(FILES[1])], [back])  # the same already
    other = leaf("z.mp3", ["y.mp3", "z.mp3"])
    assert not keep_playing([leaf(FILES[1])], [other])  # undo brings back a list without it: that list's own file
    plain = SourceConfig(id="m1", kind="media", name="m1", settings={"path": "one.mp3"})
    assert not keep_playing([leaf(FILES[1])], [plain]) and plain.settings["path"] == "one.mp3"


def test_only_your_own_edits_are_undo_steps(tmp_path, monkeypatch):
    """(Maple, 0.7 build 3) nobody at the Mac, and Undo steps came from track changes and cards that grew."""
    from test_build_easy import _window as main_window

    col, w = main_window(tmp_path, monkeypatch, "PlaylistUndoTest")
    try:
        col.sources.append(SourceConfig(id="m1", kind="media", name="Lofi", settings={
            "path": FILES[0], "playlist": FILES}))
        w._changed()
        steps = len(w._undo)
        w.playlists.play_file("m1", FILES[1])
        assert len(w._undo) == steps
        w._undo_at = 0.0
        col.scenes[0].name = "Moved by itself"
        w._changed(by_itself=True)
        assert len(w._undo) == steps
        w._copy_bloom("h1")
        assert len(w._undo) == steps + 1
        w.undo()
        assert len(col.scenes_for("horizontal")) == 1 and col.scenes[0].name == "Moved by itself"
        assert col.source("m1").settings["path"] == FILES[1]  # the music plays on
    finally:
        w.close()
        from PySide6.QtCore import QSettings

        QSettings().clear()


def test_a_busy_engine_taking_the_next_file_late_still_plays_it(monkeypatch):
    """Maple, 0.7 build 4 Mac: a minute after going live (H+V) a track ended and the next didn't start; the list sat
    stopped at 0:00 until Play was pressed. The engine took the new file after the old 5 s wait: Play was never sent."""
    from sprigcast.app import playlists
    from sprigcast.app.playlists import Playlists

    window, config, source = _window({"path": FILES[0], "playlist": FILES, "loop": True})
    late = []
    window._settings_changed = lambda sources: late.append(dict(config.settings))  # the engine is busy
    clock = [1000.0]
    monkeypatch.setattr(playlists.time, "monotonic", lambda: clock[0])
    lists = Playlists(window)
    lists.look()
    source.state = "ended"
    lists.look()
    assert config.settings["path"] == FILES[1] and late
    clock[0] += 12.0  # well past the old 5 s
    lists.look()
    source.settings, source.state = late[-1], "stopped"  # now the player has it, stopped at 0:00
    clock[0] += 0.5
    lists.look()
    assert source.played == 1 and source.state == "playing"


def test_a_crossfaded_track_left_stopped_is_started(monkeypatch, caplog):
    """Maple, 0.7 build 4 Mac (crossfade_s 4): a minute after going live the next track sat stopped at 0:00 and the
    stream was silent until Play was pressed. A track the list changed to that isn't playing a few seconds later is
    pressed Play once, and the log says so (by its place in the list, never its name)."""
    import logging

    from sprigcast.app import playlists
    from sprigcast.app.playlists import Playlists

    window, config, source = _window({"path": FILES[0], "playlist": FILES, "crossfade_s": 4})
    window.engine = SimpleNamespace(mixer=_Mixer())
    source.duration = 60.0
    source.crossfading = lambda: False
    source.crossfade_to = lambda path, seconds: _Tail()
    clock = [500.0]
    monkeypatch.setattr(playlists.time, "monotonic", lambda: clock[0])
    lists = Playlists(window)
    source.position = 57.0
    lists.look()
    assert config.settings["path"] == FILES[1]
    source.state, source.position = "stopped", 0.0  # the new track never started
    clock[0] += 1.0
    lists.look()
    assert source.played == 0  # a moment to start
    clock[0] += 3.0
    with caplog.at_level(logging.INFO, logger=playlists.log.name):
        lists.look()
    assert source.played == 1 and source.state == "playing"
    assert "track 2 of" in caplog.text and FILES[1] not in caplog.text
    source.state = "stopped"  # stopped by hand later: left alone
    clock[0] += 10.0
    lists.look()
    assert source.played == 1
