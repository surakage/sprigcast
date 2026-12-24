"""Tools → Sound → App Split (0.6): one strip per channel, every change applied at once (Bramble, on audio/split.py).

User 2026-12-15: App Split is for the apps on the computer only: Music, SFX, TTS and Voice, each empty until you
put something in it, and one switch for all of it. Mics, desktop sound, web pages and captures stay in Sound."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig


def _garden() -> SceneCollection:
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")])
    col.sources += [
        SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "Mic", "volume_db": -1.0}),
        SourceConfig(id="v", kind="app_audio", name="Voice Chat",
                     settings={"preset": "voice", "apps": ["discord.exe"], "volume_db": -3.0}),
        SourceConfig(id="line", kind="audio_input", name="Line In",
                     settings={"device": "Line In", "volume_db": -9.0, "group": "Voice", "split_made": True}),
        SourceConfig(id="m", kind="app_audio", name="Music",
                     settings={"preset": "music", "apps": ["spotify.exe"], "volume_db": -12.0}),
    ]
    return col


_APP = None  # kept: an app made here and let go was gone before the first widget (the first Qt test of its CI group)


def _window(col, **kw):
    global _APP
    _APP = QApplication.instance() or QApplication([])
    from sprigcast.app.app_split_page import AppSplitPage

    calls = []
    window = AppSplitPage(col, None, changed=lambda: calls.append(1), **kw)
    return window, calls


def test_four_channels_holding_only_what_you_put_in():
    col = _garden()
    window, calls = _window(col)
    try:
        assert list(window.strips) == ["Music", "SFX", "TTS", "Voice"]
        assert [s.id for s in window._members("Voice")] == ["v", "line"]  # the Mic stays in Sound only
        voice = window.strips["Voice"]
        assert voice.where.value() == "stream" and voice.stream.isEnabled() and not voice.ears.isEnabled()
        voice.where._clicked("me")
        assert col.source("v").settings["monitor"] == "only" and col.source("line").settings["monitor"] == "only"
        assert "monitor" not in col.source("mic").settings
        assert not voice.stream.isEnabled() and voice.ears.isEnabled() and calls
        voice.ears.setValue(-6)  # headphones only: the stream's level stays
        assert col.source("v").settings["monitor_db"] == -6.0 and col.source("v").settings["volume_db"] == -3.0
        assert window.findChild(QPushButton, "stripOn") is None  # one switch for all, not one a strip
    finally:
        window.deleteLater()


def test_one_switch_turns_audio_split_off_and_greys_the_strips():
    col = _garden()
    window, calls = _window(col)
    try:
        assert window.master.isChecked() and window.note.isHidden()
        window.master.setChecked(False)
        assert col.source("m").settings["muted"] is True and col.source("v").settings["muted"] is True
        assert not col.source("mic").settings.get("muted")  # not App Split's
        assert all(not s.isEnabled() for s in window.strips.values()) and not window.note.isHidden() and calls
        window.master.setChecked(True)
        assert not col.source("m").settings.get("muted") and all(s.isEnabled() for s in window.strips.values())
    finally:
        window.deleteLater()


def test_stream_volume_moves_the_channel_together():
    col = _garden()
    window, _calls = _window(col)
    try:
        window.strips["Voice"].stream.setValue(0)  # the first sound's -3 to 0: each goes up 3
        assert col.source("v").settings["volume_db"] == 0.0 and col.source("line").settings["volume_db"] == -6.0
        assert col.source("mic").settings["volume_db"] == -1.0
    finally:
        window.deleteLater()


def test_apps_move_between_channels():
    col = _garden()
    window, _calls = _window(col, running=lambda: ["spotify.exe", "Overwatch.exe"])
    try:
        window.put_app("SFX", "spotify.exe")
        sfx = next(s for s in col.sources if s.kind == "app_audio" and (s.settings.get("group") == "SFX"
                                                                         or s.settings.get("preset") == "sfx"))
        assert "spotify.exe" in sfx.settings["apps"] and "spotify.exe" not in col.source("m").settings["apps"]
        assert "Spotify" in [w.text() for w in window.strips["SFX"].findChildren(QLabel)]
        window.take_out("spotify.exe")
        assert "spotify.exe" not in sfx.settings["apps"]
    finally:
        window.deleteLater()


def test_plus_lists_apps_open_now_and_devices(monkeypatch):
    from sprigcast.app import menu_look

    col = _garden()
    window, _calls = _window(col, running=lambda: ["spotify.exe", "Overwatch.exe"], inputs=lambda: ["Elgato HD60 X"])
    seen = {}
    monkeypatch.setattr(menu_look.V1Menu, "exec", lambda self, *a: seen.setdefault("menu", self))
    try:
        strip = window.strips["SFX"]
        window.add_menu(strip, strip.findChild(QPushButton, ""))
        texts = [a.text() for a in seen["menu"].actions()]
        assert "Overwatch" in texts and "Spotify" in texts and "Recording Devices" in texts
        spotify = next(a for a in seen["menu"].actions() if a.text() == "Spotify")
        assert spotify.property(menu_look.NOTE) == "Music"  # where it is now
    finally:
        window.deleteLater()


def test_low_delay_for_the_channels_devices_while_heard():
    """Creator list M3: a channel's recording devices heard straight from their capture ("monitor_low_delay")."""
    col = _garden()
    window, calls = _window(col)
    try:
        voice, music = window.strips["Voice"], window.strips["Music"]
        assert not music.low_delay_row.isVisibleTo(music) and voice.low_delay_row.isVisibleTo(voice)
        assert not voice.low_delay.isEnabled()  # Stream only: you don't hear it
        voice.where._clicked("both")
        voice.low_delay.setChecked(True)
        assert col.source("line").settings["monitor_low_delay"]
        assert "monitor_low_delay" not in col.source("mic").settings and calls
    finally:
        window.deleteLater()


def test_stream_volume_keeps_each_level_after_the_bottom():
    """-3 and -9 pulled down to -60 and back up came back as 0 and 0: each keeps its own level."""
    col = _garden()
    window, _calls = _window(col)
    try:
        stream = window.strips["Voice"].stream
        stream.setValue(-60)
        assert col.source("v").settings["volume_db"] == -60.0 and col.source("line").settings["volume_db"] == -60.0
        stream.setValue(-3)
        assert col.source("v").settings["volume_db"] == -3.0 and col.source("line").settings["volume_db"] == -9.0
    finally:
        window.deleteLater()


def test_a_drag_is_saved_once_when_let_go():
    col = _garden()
    moves = []
    window, calls = _window(col, moving=lambda: moves.append(1))
    try:
        stream = window.strips["Voice"].stream
        stream.setSliderDown(True)
        for value in range(-4, -20, -1):
            stream.setValue(value)
        assert moves and not calls  # the sound follows the knob, nothing saved yet
        assert col.source("v").settings["volume_db"] == -19.0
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
        sfx = window.strips["SFX"]
        sfx.where._clicked("me")  # nothing in SFX yet
        sfx.ears.setValue(-8)
        window.put_app("SFX", "Overwatch.exe")
        sound = next(s for s in col.sources if s.kind == "app_audio" and "Overwatch.exe" in (s.settings.get("apps") or []))
        assert sound.settings["monitor"] == "only" and sound.settings["monitor_db"] == -8.0
        voice = window.strips["Voice"]
        voice.where._clicked("both")
        window.put_device("Voice", "Headset Mic")  # joins Voice: Both, like the rest
        line = next(s for s in col.sources if s.settings.get("device") == "Headset Mic")
        assert line.settings["monitor"] is True and voice.where.value() == "both"
    finally:
        window.deleteLater()


def _outs(strip):
    return [b for b in strip.findChildren(QPushButton)  # rows from before a refill are hidden, then deleted
            if b.accessibleName().startswith("Take ") and not b.parent().isHidden()]


def test_a_device_added_to_a_channel_has_an_x_that_takes_it_away():
    col = _garden()
    window, calls = _window(col)
    try:
        window.put_device("SFX", "Game Capture HD60 X")
        card = next(s for s in col.sources if s.settings.get("device") == "Game Capture HD60 X")
        sfx = window.strips["SFX"]
        assert any(b.accessibleName() == "Take Game Capture HD60 X out" for b in _outs(sfx))
        window.take_out(f"#{card.id}")
        assert all(s.id != card.id for s in col.sources) and calls
    finally:
        window.deleteLater()


def test_web_pages_stay_out_of_audio_split():
    """(user 2026-12-15) web pages bring their own sound: Sound handles them, not App Split."""
    col = _garden()
    col.sources += [SourceConfig(id="guest", kind="browser", name="Guest",
                                 settings={"url": "x", "guest": "abc", "audio_to_mixer": True, "group": "Voice"})]
    window, _calls = _window(col)
    try:
        assert "guest" not in [s.id for s in window._members("Voice")]
    finally:
        window.deleteLater()


def test_linked_sliders_move_together_keeping_their_gap():
    """(user 2026-12-15) linked, Stream and Me move by the same steps, never pulled to one level first; one held
    at its end gets its gap back; unlinked they move on their own."""
    from PySide6.QtCore import QSettings

    QSettings().remove("audio_split/linked/Voice")
    col = _garden()
    window, _calls = _window(col)
    try:
        voice = window.strips["Voice"]
        voice.where._clicked("both")
        assert voice.link.isEnabled() and not voice.link.isChecked()
        voice.ears.setValue(-10)
        start = voice.stream.value()
        voice.stream.setValue(start - 2)
        assert voice.ears.value() == -10  # not linked: on its own
        voice.link.setChecked(True)
        voice.stream.setValue(start - 6)  # 4 dB down from where the link began
        assert voice.ears.value() == -14
        voice.ears.setValue(-10)  # the other way too
        assert voice.stream.value() == start - 2
        voice._let_go()
        voice.ears.setValue(voice.ears.minimum())  # Me stops at its end, Stream follows the same steps
        low_gap = voice.ears.minimum() - (-10)
        assert voice.stream.value() == max(voice.stream.minimum(), start - 2 + low_gap)
        voice.where._clicked("stream")
        assert not voice.link.isEnabled() and not voice.linked()
    finally:
        window.deleteLater()
        QSettings().remove("audio_split/linked/Voice")


def test_a_split_sound_is_heard_as_its_channel_says_in_one_place():
    """(user 2026-12-15 "would this not be doubling it up") its own pop-up says where it's set, not a second pick."""
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_pop import SoundPop

    QApplication.instance() or QApplication([])
    pop = SoundPop(Sound(id="v", name="Voice Chat", monitor=True, split="Voice"), lambda *a: None, lambda *a: None)
    try:
        assert not pop.tune.hear_pick.isVisibleTo(pop) and pop.split_row.isVisibleTo(pop)
        assert "Voice" in pop.split_note.text() and "headphones" in pop.split_note.text()
        pop.show_sound(Sound(id="mic", name="Mic"))
        assert pop.tune.hear_pick.isVisibleTo(pop) and not pop.split_row.isVisibleTo(pop)
    finally:
        pop.deleteLater()
