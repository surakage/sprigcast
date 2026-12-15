"""Tools → Audio Split (0.6): one strip per channel, every change applied at once (Bramble, on audio/split.py)."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig


def _garden() -> SceneCollection:
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")])
    col.sources += [
        SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "Mic", "volume_db": -3.0}),
        SourceConfig(id="mic2", kind="audio_input", name="Mic 2", settings={"device": "Mic 2", "volume_db": -9.0}),
        SourceConfig(id="m", kind="app_audio", name="Music",
                     settings={"preset": "music", "apps": ["spotify.exe"], "volume_db": -12.0}),
    ]
    return col


def _window(col, **kw):
    QApplication.instance() or QApplication([])
    from sprigcast.app.audio_split_window import AudioSplitWindow

    calls = []
    window = AudioSplitWindow(col, None, changed=lambda: calls.append(1), names=["Game", "Music", "Voice"], **kw)
    return window, calls


def test_one_strip_per_channel_and_where_it_goes():
    col = _garden()
    window, calls = _window(col)
    try:
        assert list(window.strips) == ["Game", "Music", "Voice"]
        voice = window.strips["Voice"]
        assert voice.where.value() == "stream" and voice.stream.isEnabled() and not voice.ears.isEnabled()
        voice.where._clicked("me")
        assert col.source("mic").settings["monitor"] == "only" and col.source("mic2").settings["monitor"] == "only"
        assert not voice.stream.isEnabled() and voice.ears.isEnabled() and calls
        voice.ears.setValue(-6)  # headphones only: the stream's level stays
        assert col.source("mic").settings["monitor_db"] == -6.0 and col.source("mic").settings["volume_db"] == -3.0
    finally:
        window.deleteLater()


def test_stream_volume_moves_the_channel_together():
    col = _garden()
    window, _calls = _window(col)
    try:
        window.strips["Voice"].stream.setValue(0)  # the first sound's -3 to 0: each goes up 3
        assert col.source("mic").settings["volume_db"] == 0.0 and col.source("mic2").settings["volume_db"] == -6.0
    finally:
        window.deleteLater()


def test_apps_move_between_channels():
    col = _garden()
    window, _calls = _window(col, running=lambda: ["spotify.exe", "Overwatch.exe"])
    try:
        window.put_app("Game", "spotify.exe")
        game = next(s for s in col.sources if s.kind == "app_audio" and s.settings.get("group") == "Game"
                    or s.settings.get("preset") == "games")
        assert "spotify.exe" in game.settings["apps"] and "spotify.exe" not in col.source("m").settings["apps"]
        texts = [w.text() for w in window.strips["Game"].findChildren(__import__("PySide6.QtWidgets").QtWidgets.QLabel)]
        assert "Spotify" in texts
        window.take_out("spotify.exe")
        assert "spotify.exe" not in game.settings["apps"]
    finally:
        window.deleteLater()


def test_plus_lists_apps_open_now_and_devices(monkeypatch):
    from sprigcast.app import menu_look

    col = _garden()
    window, _calls = _window(col, running=lambda: ["spotify.exe", "Overwatch.exe"], inputs=lambda: ["Elgato HD60 X"])
    seen = {}
    monkeypatch.setattr(menu_look.V1Menu, "exec", lambda self, *a: seen.setdefault("menu", self))
    try:
        strip = window.strips["Game"]
        window.add_menu(strip, strip.findChild(__import__("PySide6.QtWidgets").QtWidgets.QPushButton, ""))
        texts = [a.text() for a in seen["menu"].actions()]
        assert "Overwatch" in texts and "Spotify" in texts and "Devices" in texts
        spotify = next(a for a in seen["menu"].actions() if a.text() == "Spotify")
        assert spotify.property(menu_look.NOTE) == "Music"  # where it is now
    finally:
        window.deleteLater()


def test_low_delay_for_the_channels_mics_while_heard():
    """Creator list M3: a channel's mics and instruments heard straight from their capture ("monitor_low_delay")."""
    col = _garden()
    window, calls = _window(col)
    try:
        voice, music = window.strips["Voice"], window.strips["Music"]
        assert not music.low_delay_row.isVisibleTo(music) and voice.low_delay_row.isVisibleTo(voice)
        assert not voice.low_delay.isEnabled()  # Stream only: you don't hear it
        voice.where._clicked("both")
        voice.low_delay.setChecked(True)
        assert col.source("mic").settings["monitor_low_delay"] and col.source("mic2").settings["monitor_low_delay"]
        assert "monitor_low_delay" not in col.source("m").settings and calls
    finally:
        window.deleteLater()


def test_stream_volume_keeps_each_level_after_the_bottom():
    """Mic -3 and Mic 2 -9 pulled down to -60 and back up came back as 0 and 0: each keeps its own level."""
    col = _garden()
    window, _calls = _window(col)
    try:
        stream = window.strips["Voice"].stream
        stream.setValue(-60)
        assert col.source("mic").settings["volume_db"] == -60.0 and col.source("mic2").settings["volume_db"] == -60.0
        stream.setValue(-3)
        assert col.source("mic").settings["volume_db"] == -3.0 and col.source("mic2").settings["volume_db"] == -9.0
    finally:
        window.deleteLater()


def test_a_drag_is_saved_once_when_let_go():
    col = _garden()
    moves = []
    QApplication.instance() or QApplication([])
    from sprigcast.app.audio_split_window import AudioSplitWindow

    calls = []
    window = AudioSplitWindow(col, None, changed=lambda: calls.append(1), moving=lambda: moves.append(1),
                              names=["Game", "Music", "Voice"])
    try:
        stream = window.strips["Voice"].stream
        stream.setSliderDown(True)
        for value in range(-4, -20, -1):
            stream.setValue(value)
        assert moves and not calls  # the sound follows the knob, nothing saved yet
        assert col.source("mic").settings["volume_db"] == -19.0
        stream.setSliderDown(False)  # let go
        assert calls == [1]
        window.strips["Voice"].ears.setValue(-4)  # a key or the wheel: saved at once
        assert calls == [1, 1]
    finally:
        window.deleteLater()


def test_an_app_put_in_a_me_channel_stays_in_your_headphones():
    col = _garden()
    window, _calls = _window(col, running=lambda: ["Overwatch.exe"])
    try:
        game = window.strips["Game"]
        game.where._clicked("me")  # nothing in Game yet
        game.ears.setValue(-8)
        window.put_app("Game", "Overwatch.exe")
        sound = next(s for s in col.sources if s.kind == "app_audio" and s.settings.get("group") == "Game")
        assert sound.settings["monitor"] == "only" and sound.settings["monitor_db"] == -8.0
        voice = window.strips["Voice"]
        voice.where._clicked("both")
        window.put_device("Voice", "Line In")  # joins the two mics: Both, like them
        line = next(s for s in col.sources if s.settings.get("device") == "Line In")
        assert line.settings["monitor"] is True and voice.where.value() == "both"
    finally:
        window.deleteLater()


def _outs(strip):
    from PySide6.QtWidgets import QPushButton

    return [b for b in strip.findChildren(QPushButton)  # rows from before a refill are hidden, then deleted
            if b.accessibleName().startswith("Take ") and not b.parent().isHidden()]


def test_a_device_added_to_a_channel_has_an_x_that_takes_it_away():
    col = _garden()
    window, calls = _window(col)
    try:
        window.put_device("Game", "Game Capture HD60 X")
        card = next(s for s in col.sources if s.settings.get("device") == "Game Capture HD60 X")
        game = window.strips["Game"]
        assert any(b.accessibleName() == "Take Game Capture HD60 X out" for b in _outs(game))
        window.take_out(f"#{card.id}")
        assert all(s.id != card.id for s in col.sources) and calls
    finally:
        window.deleteLater()


def test_each_channel_has_a_switch_that_turns_it_off_and_on():
    col = _garden()
    window, calls = _window(col)
    try:
        music = window.strips["Music"]
        assert music.on.isChecked()
        music.on.setChecked(False)
        sound = col.source("m")
        assert sound.settings["muted"] is True and calls
        window.put_app("Music", "Tidal.exe")  # still off after a refill
        assert not window.strips["Music"].on.isChecked()
        window.strips["Music"].on.setChecked(True)
        assert not col.source("m").settings.get("muted")
    finally:
        window.deleteLater()


def test_browser_channel_moves_guest_and_web_page_sound_too():
    """(user 2026-12-14) a guest link's leaf and other web pages are in Browser: its stream slider moves them."""
    col = _garden()
    col.sources += [
        SourceConfig(id="guest", kind="browser", name="Guest",
                     settings={"url": "x", "guest": "abc", "audio_to_mixer": True, "group": "Web Pages",
                               "volume_db": -6.0}),
        SourceConfig(id="alerts", kind="browser", name="Alerts", settings={"url": "y", "volume_db": -10.0}),
        SourceConfig(id="desk", kind="browser", name="Desk page", settings={"url": "z", "audio_to_mixer": False}),
    ]
    QApplication.instance() or QApplication([])
    from sprigcast.app.audio_split_window import AudioSplitWindow

    window = AudioSplitWindow(col, None, changed=lambda: None, names=["Web Pages", "Game", "Music", "Voice"])
    try:
        assert [s.id for s in window._members("Web Pages")] == ["guest", "alerts"]  # "desk" plays on the desktop
        window.strips["Web Pages"].stream.setValue(-3)  # the first sound's -6 to -3: each goes up 3
        assert col.source("guest").settings["volume_db"] == -3.0
        assert col.source("alerts").settings["volume_db"] == -7.0
        window.set_mode("Web Pages", "both")
        assert col.source("guest").settings["monitor"] is True
    finally:
        window.deleteLater()
