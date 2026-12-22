"""A sound's settings pop-up (V1 mockup 41): user 2026-12-05 "cant type in the volume box or left and right",
"i cant change the monitor", Balance as -/0/+."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import sound_pop  # noqa: E402
from sprigcast.app.sound_card import Sound  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _pop(sound):
    changes = []
    pop = sound_pop.SoundPop(sound, lambda sid, c: changes.append(c), lambda sid: None)
    pop.show()
    QApplication.processEvents()
    return pop, changes


def test_typing_in_volume_and_balance_moves_them(app):
    pop, changes = _pop(Sound(id="mic", name="Mic", group="Voice", volume_db=-12, balance=-0.02))
    try:
        pop._need_more()  # (Balance is under More)
        assert pop.values["volume"].text() == "-12 dB" and pop.values["balance"].text() == "-2"
        pop.values["volume"].setText("-6")
        pop.values["volume"].editingFinished.emit()
        assert {"volume_db": -6.0} in changes and pop.values["volume"].text() == "-6 dB"
        pop.values["balance"].setText("+15")
        pop.values["balance"].editingFinished.emit()
        assert {"balance": 0.15} in changes and pop.values["balance"].text() == "+15"
        pop.values["balance"].setText("0")
        pop.values["balance"].editingFinished.emit()
        assert pop.values["balance"].text() == "0"
        pop.values["volume"].setText("loud")  # no number: put back as it was
        pop.values["volume"].editingFinished.emit()
        assert pop.values["volume"].text() == "-6 dB"
    finally:
        pop.deleteLater()


def test_numbers_are_kept_in_range():
    assert sound_pop.read_number("+40 dB", -60, 12) == 12
    assert sound_pop.read_number("−200", -100, 100) == -100
    assert sound_pop.read_number("dB", -60, 12) is None


def test_monitor_changes_and_desktop_sound_says_why_it_cant(app):
    pop, changes = _pop(Sound(id="mic", name="Mic", group="Voice"))
    try:
        pop.tune.hear[True].click()
        assert {"monitor": True} in changes and not pop.no_monitor.isVisible()
    finally:
        pop.deleteLater()
    pop, changes = _pop(Sound(id="desk", name="Desktop", group="Game", can_monitor=False))
    try:
        assert pop.no_monitor.isVisible() and not pop.tune.hear[True].isEnabled()
    finally:
        pop.deleteLater()


def test_a_mics_source_is_a_drop_down_of_every_device(app):
    """(user 2026-12-05) "a drop down would be better… save space and time": every device listed, picking one
    switches the sound at once; no Change button, no picker window."""
    names = ["default", "USB Microphone", "Wave Link Stream", "Headset"]
    labels = ["Default (USB Microphone)", "USB Microphone", "Wave Link Stream", "Headset"]
    picked = []
    sound = Sound(id="mic", name="Mic", group="Voice", apps="USB Microphone", device="USB Microphone")
    pop = sound_pop.SoundPop(sound, lambda *a: None, lambda sid: None, None, None, lambda sid: None,
                             devices=lambda sid: (names, labels), on_device=lambda sid, d: picked.append((sid, d)))
    pop.show()
    QApplication.processEvents()
    try:
        box = pop.device
        assert box.isVisible() and not pop.change.isVisible() and not pop.tune.apps.isVisible()
        assert [box.itemText(i) for i in range(box.count())] == labels  # all of them, none left out
        assert box.currentText() == "USB Microphone"
        box.activated.emit(2)
        assert picked == [("mic", "Wave Link Stream")]
        pop.show_sound(Sound(id="mic", name="Mic", group="Voice", apps="x", device="Unplugged Mic"))
        assert box.currentText() == "Unplugged Mic"  # not plugged in: still shown, and picked
    finally:
        pop.close()


def test_an_app_sound_keeps_change(app):
    sound = Sound(id="app", name="Game", group="Game", apps="Game.exe")
    pop = sound_pop.SoundPop(sound, lambda *a: None, lambda sid: None, None, None, lambda sid: None,
                             devices=lambda sid: None, on_device=lambda *a: None)
    pop.show()
    QApplication.processEvents()
    try:
        assert not pop.device.isVisible() and pop.change.isVisible() and pop.tune.apps.isVisible()
    finally:
        pop.close()


def test_low_delay_for_mics_and_instruments_only_while_heard(app):
    """Creator list M3 (Oak's PR 1546): Low Delay (Instruments) beside Monitor, saved as "monitor_low_delay"."""
    pop, changes = _pop(Sound(id="gtr", name="Guitar", group="Voice", device="default", low_delay=False))
    pop.more.click()
    try:
        assert pop.low_delay_row.isVisible() and not pop.low_delay.isEnabled()  # Monitor Off: nothing to hear
        pop.tune.hear[True].click()
        assert pop.low_delay.isEnabled() and pop.low_delay_hint.text() == "Hears it before filters"
        pop.low_delay.setChecked(True)
        assert {"monitor_low_delay": True} in changes
    finally:
        pop.deleteLater()
    pop, _changes = _pop(Sound(id="m", name="Music"))  # not a mic: not offered
    pop.more.click()
    try:
        assert not pop.low_delay_row.isVisible()
    finally:
        pop.deleteLater()


def test_music_mode_has_a_switch_and_fades_what_it_turns_off(app):
    """Dew, build 7: Music Mode (Root PR 1522) had no switch. On: stereo and never leads ducking, so Mono and
    Lowers others fade."""
    pop, changes = _pop(Sound(id="gtr", name="Guitar", group="Voice", mono=True))
    assert not pop.music.isChecked() and pop.mono.isEnabled()
    pop.music.setChecked(True)
    assert changes[-1] == {"music_mode": True}
    assert not pop.mono.isEnabled() and not pop.tune.duck.isEnabled()
    pop.close()
    pop, _changes = _pop(Sound(id="gtr", name="Guitar", group="Voice", music=True))
    assert pop.music.isChecked() and not pop.mono.isEnabled()
    pop.close()


def test_a_sound_is_sent_to_a_leaf_record_from_its_goes_to():
    """(user 2026-12-15) Leaf Record: a pill per leaf that records on its own, lit when this sound is in its file."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_pop import SoundPop

    QApplication.instance() or QApplication([])
    sent = []
    pop = SoundPop(Sound(id="mic", name="Mic", leaf_files=(("card", "Cam Link", False), ("web", "Webcam", True))),
                   lambda sid, changes: sent.append((sid, changes)), lambda *a: None)
    try:
        assert not pop.leaf_row.isHidden() and pop.leaf_buttons["web"].isChecked()
        pop.leaf_buttons["card"].click()
        assert sent[-1] == ("mic", {"leaf_records": ["card", "web"]})
        pop.show_sound(Sound(id="mic", name="Mic"))
        assert pop.leaf_row.isHidden()
    finally:
        pop.deleteLater()


def test_the_main_settings_come_first_and_more_holds_the_rest(app):
    """0.7: Source, Volume, Monitor, Filters and Plays In on the first page; everything else one click away."""
    pop, _changes = _pop(Sound(id="mic", name="Mic", group="Voice", low_delay=False, filters=["Noise Gate", "EQ"]))
    try:
        for first in (pop.tune.volume, pop.tune.hear_pick, pop.filters_holder, pop.mute):
            assert first.isVisible()
        for rest in (pop.tune.balance, pop.mono, pop.tune.delay, pop.tune.goes["stream"], pop.tune.group, pop.low_delay):
            assert not rest.isVisible()
        assert "Low Delay" in pop.more.holds and pop.type_chip.text().endswith("Voice")
        size = pop.size()
        pop.more.click()
        for rest in (pop.tune.balance, pop.mono, pop.tune.delay, pop.tune.goes["stream"], pop.tune.group, pop.low_delay):
            assert rest.isVisible()
        assert pop.size() == size  # turning the page never moves the window
        pop.back.click()
        assert pop.tune.volume.isVisible()
    finally:
        pop.close()


def test_hear_it_shows_the_sound_before_and_after_its_filters(app):
    import numpy as np

    from sprigcast.audio import peek

    pop, _changes = _pop(Sound(id="mic", name="Mic", group="Voice", filters=["Noise Gate"]))
    peek.hand(peek.WATCHERS["mic"], np.full((1024, 2), 0.5, np.float32))  # -6 dB comes in
    pop.show_levels({"mic": (-20.0, -30.0)})
    assert pop.before.isVisible() and pop.before.level > pop.after.level > 0
    assert pop.loud.text() == "-30 dB"
    pop.show_filtered(False)
    assert "mic" not in peek.WATCHERS  # no filters: nothing to listen to
    assert not pop.before.isVisible() and pop.after_name.text() == "Level"  # no filters: one meter says it all
    pop.show_filtered(True)
    assert "mic" in peek.WATCHERS
    pop.reject()
    assert "mic" not in peek.WATCHERS  # nothing listens once it's closed
    pop.deleteLater()


def test_remove_is_there_but_says_where_a_placed_sound_is(app):
    gone = []
    pop = sound_pop.SoundPop(Sound(id="mic", name="Mic"), lambda *a: None, lambda sid: None, on_remove=gone.append)
    pop.remove.click()
    assert gone == ["mic"]
    pop = sound_pop.SoundPop(Sound(id="mic", name="Mic"), lambda *a: None, lambda sid: None, on_remove=gone.append,
                             kept_by="Gameplay")
    assert not pop.remove.isEnabled() and "Gameplay" in pop.remove.toolTip()
    pop.close()


def test_a_sound_files_picture_is_read_short_or_long(tmp_path):
    import math
    import struct
    import wave

    from sprigcast.app import waveform

    for seconds in (2, 40):
        path = str(tmp_path / f"{seconds}.wav")
        with wave.open(path, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(8000)
            half = 4000 * seconds  # quiet, then loud
            out.writeframes(b"".join(struct.pack("<h", int((3000 if i < half else 30000) * math.sin(i * 0.4)))
                                     for i in range(half * 2)))
        parts = waveform.loud_parts(path, bars=10)
        assert len(parts) == 10 and max(parts[:4]) < 0.2 and min(parts[6:]) > 0.9
    assert waveform.loud_parts(str(tmp_path / "missing.wav")) == []


def test_more_is_made_when_opened_and_never_makes_the_window_grow(app):
    """The first window of a kind makes More to learn its height; the next ones wait until it's opened."""
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_pop import _HEIGHTS, SoundPop

    _HEIGHTS.clear()
    sound = Sound("mic", "Mic", group="Voice", volume_db=-6.0, balance=-0.2, mono=True, low_delay=False, apps="USB Mic")
    tall = []
    for again in (False, True, True):
        pop = SoundPop(sound, lambda *_a: None, lambda _id: None)
        pop.show()
        app.processEvents()
        assert pop._more_made is not again
        before = pop.height()
        pop.more.click()
        app.processEvents()
        assert pop._more_made and pop.height() == before and pop.tune.balance.isVisible()
        assert pop.mono.isChecked() and pop.values["balance"].text() == "-20"
        pop.back.click()
        app.processEvents()
        tall.append((before, pop.height()))
        pop.close()
        pop.deleteLater()
    assert len({h for both in tall for h in both}) == 1
