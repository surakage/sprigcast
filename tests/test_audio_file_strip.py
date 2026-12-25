"""(user 2026-12-16 "a more user friendly and improved way to play audio files") a sound file's strip has Play /
Pause, its time left and Start Over; its card has one Plays choice, a fade and its Play / Pause key."""

from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtWidgets import QApplication


def _app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastAudioFileTest")
    QSettings().clear()
    return app


def test_a_sound_file_strip_plays_pauses_and_starts_over():
    _app()
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    info = {"state": "stopped", "position": 0.0, "duration": 125.0, "speed": 1.0, "loop": False}
    calls = []

    def media(sid, what, seconds=None):
        calls.append((sid, what, seconds))
        if what == "toggle":
            info["state"] = "paused" if info["state"] == "playing" else "playing"
        elif what == "restart":
            info.update(state="playing", position=0.0)
        elif what == "seek":
            info["position"] = seconds
        return dict(info)

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    strips.on_media = media
    strips.show_sound([Sound(id="mic", name="Mic"), Sound(id="song", name="Intro Music")],
                      {"mic": "audio_input", "song": "media"})
    assert strips.strips["mic"].on_media is None  # only sound files get the controls
    song = strips.strips["song"]
    song.show_media(media("song", "info"))
    assert song.left.text() == "2:05" and song.play.toolTip() == "Play"
    song.play.click()
    assert calls[-1][:2] == ("song", "toggle") and song.play.toolTip() == "Pause"
    assert song.left.text().startswith("−")
    song._seek(0.5)
    assert calls[-1] == ("song", "seek", 62.5)
    song.again.click()
    assert calls[-1][:2] == ("song", "restart") and song.line.fraction < 0.05


def test_the_card_saves_plays_fade_and_its_key():
    _app()
    from sprigcast.app.media_dialog import MediaDialog

    old = MediaDialog("Song", {"path": "song.mp3", "play_on_start": True}, only="sound", hotkey="F8")
    assert old.plays.value() == "open"  # an older setup keeps what play_on_start said
    assert old.values()["fade_s"] == 0.0  # and gets no fade it didn't have
    assert old.key_combo() == "F8"
    old.plays.chip("hand").click()
    old.fade_in.setValue(1.5)
    old.fade_out.setValue(3.0)  # (user 2026-12-19) each its own number
    values = old.values()
    assert values["plays"] == "hand" and not values["play_on_start"]
    assert values["fade_in_s"] == 1.5 and values["fade_out_s"] == 3.0 and values["fade_s"] == 3.0
    new = MediaDialog("Song", {}, only="sound")
    assert new.values()["fade_in_s"] == 0.5 and new.values()["fade_out_s"] == 0.5 and new.key_combo() is None
    both = MediaDialog("Song", {"path": "song.mp3", "fade_s": 2.0}, only="sound")  # an older single fade: both
    assert both.fade_in.value() == 2.0 and both.fade_out.value() == 2.0
    video = MediaDialog("Clip", {"path": "clip.mp4"})
    assert "plays" not in video.values()


def test_a_sound_file_row_gets_play_without_a_layout_warning():
    """(Dew, 0.7 test build 4) a sound file laid out as a row before it got its Play button inserted it into the
    row's empty button line: "QBoxLayout::insert: index 1 out of range" at every start, and the grid look was lost."""
    _app()
    from PySide6.QtCore import qInstallMessageHandler
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import Strip

    said = []
    old = qInstallMessageHandler(lambda mode, ctx, msg: said.append(msg))
    try:
        strip = Strip(Sound(id="song", name="Intro Music"), "media", lambda *a: None, lambda *a: None)
        strip.set_row(True, True)
        strip.add_media(lambda sid, what, seconds=None: None)
    finally:
        qInstallMessageHandler(old)
    assert not [m for m in said if "QBoxLayout" in m]
    assert strip.row_mode and strip.in_grid
    assert strip.chip_row.indexOf(strip.play) > strip.chip_row.indexOf(strip.mute)  # Play beside mute
