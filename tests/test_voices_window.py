"""Tools → Voices (voices_window.py): the Voice Store, Your Voices and Make a Voice."""

from __future__ import annotations

import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core import voices  # noqa: E402
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(app):
    from sprigcast.app import voices_window as vw

    QSettings().remove("voices")
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")])
    col.sources += [SourceConfig(id="mic", kind="audio_input", name="Mic"),
                    SourceConfig(id="desk", kind="audio_output", name="Desktop audio")]
    saved, tried = [], []
    card = vw.VoicesWindow(col, "store", changed=lambda: saved.append(True),
                           try_voice=lambda voice, seconds: tried.append((voice.id, seconds)))
    card.saved, card.tried = saved, tried
    card.ensure("store")  # (made a moment after the window shows)
    yield card
    card.close()
    QSettings().remove("voices")


def test_every_voice_has_an_icon_and_a_tile_colour():
    from sprigcast.app import icon_pack, voice_icons

    for voice in voices.BUILT_IN:
        assert voice.icon in voice_icons.PATHS or voice.icon == "mic", voice.id
        assert voice.color in icon_pack.TILE and voice.color != "off", voice.id
    voice_icons.add()
    for name in voice_icons.PATHS:
        assert icon_pack.svg(voice_icons.PREFIX + name, "tile").startswith(b"<svg")


def test_every_voice_has_its_picture(app):
    from sprigcast.app import voices_window as vw

    for voice in voices.BUILT_IN:
        made = vw.picture(voice.icon, 44, 2.0)
        assert made is not None and made.width() == 88, voice.id
    assert vw.picture("nothing-by-this-name", 44, 1.0) is None  # (a voice without one gets the pack's tile)


def test_the_store_lists_every_voice_and_narrows(window):
    assert len(window.frames) == 67 and window.count.text() == "67 Voices"
    window.search.setText("ghost")
    assert [v.id for v in window._shown_voices()] == ["ghost"] and window.count.text() == "1 Voice"
    window.search.setText("")
    window.group.setCurrentIndex(window.group.findData("Scary"))
    assert {v.group for v in window._shown_voices()} == {"Scary"}


def _filled(window) -> None:
    while any(window._later.values()):
        window._fill_some()


def test_the_voices_out_of_view_are_made_a_few_at_a_time(app, window):
    """(Dew, PC build 11) the store held the window 0.7 to 0.9 s: only what is in view is made at once."""
    assert 0 < len(window.cells) < 40  # the ones in view
    shown = window._shown_voices()
    assert {v.id for v in shown[:4]} <= set(window.cells)
    last = shown[-1]
    window.search.setText(last.name)  # one not made yet: made as it's searched for
    assert last.id in window.cells and window.frames[last.id].isVisibleTo(window)
    window.search.setText("")
    _filled(window)
    assert len(window.cells) == 67


def test_viewer_prices_not_on_screen_yet_are_kept(window):
    from sprigcast import voice_viewers

    offered = [v.id for v in voice_viewers.offered()]
    voice_viewers.save({"on": True, "seconds": 30, "bits": {offered[-1]: 250}})
    window.open_page("viewers")
    window.ensure("viewers")
    assert offered[-1] not in window.viewer_bits
    first = window.viewer_bits[offered[0]]
    first.setCurrentIndex(first.findData(100))
    window._keep_viewers()
    bits = voice_viewers.load()["bits"]
    assert bits[offered[0]] == 100 and bits[offered[-1]] == 250
    _filled(window)
    assert list(window.viewer_bits) == offered and window.viewer_bits[offered[-1]].currentData() == 250


def test_add_use_and_turn_off(window):
    from sprigcast.app import voices_window as vw

    mic = window.collection.source("mic")
    _filled(window)
    window.add("robot")
    assert vw.added_ids() == ["robot"] and not window.cells["robot"].add.isVisibleTo(window)
    window.open_page("yours")
    assert list(window.yours_rows) == ["robot"]
    window.use(voices.BY_ID["robot"])
    assert [f.kind for f in mic.filters] == ["voice"] and mic.filters[0].settings["voice"] == "robot"
    assert not window.collection.source("desk").filters  # only the mics
    assert window.now.text() == "Robot Is On" and window.saved
    window.use(None)
    assert mic.filters[0].settings["voice"] == "" and window.now.text() == "Normal Voice"  # kept: no gap next time
    window.remove("robot")
    assert vw.added_ids() == [] and not window.yours_rows


def test_try_plays_it_for_a_moment(window):
    _filled(window)
    window.cells["cave"].try_it.click()
    assert window.tried == [("cave", 8.0)] and not window.collection.source("mic").filters


def test_make_a_voice_and_share_it(window):
    from sprigcast.app import voices_window as vw

    window.open_page("make")
    window.start.setCurrentIndex(window.start.findData("wizard"))
    window._start_from(0)
    window.pitch.setValue(8)
    mine = vw.my_voice()
    assert mine.pitch == 4 and mine.blocks == voices.BY_ID["wizard"].blocks and mine.name == "My Own Voice"
    window.make_use.click()
    flt = window.collection.source("mic").filters[0]
    assert flt.settings["voice"] == voices.CUSTOM and json.loads(flt.settings["recipe"])["pitch"] == 4
    window.keep.setValue(30)  # it's on: the mic follows
    assert json.loads(window.collection.source("mic").filters[0].settings["recipe"])["mix"] == 0.3
    window.copy.click()
    assert json.loads(QApplication.clipboard().text())["pitch"] == 4
    QApplication.clipboard().setText('{"pitch": 99, "blocks": [{"block": "amovie"}]}')
    window.paste.click()
    assert vw.my_voice().pitch == voices.PITCH_RANGE[1] and vw.my_voice().blocks == []
    QApplication.clipboard().setText("hello")
    window.paste.click()
    assert window.make_note.text() == "That isn't a voice recipe."


def test_the_switch_turns_it_off_and_keeps_the_voice(window):
    """(user 2026-12-27) one on/off switch, as a voice changer's power button: off is your normal voice, and the
    voice picked is there again when it goes back on."""
    from sprigcast.core import filters as f

    mic = window.collection.source("mic")
    assert not window.power.isEnabled() and not window.power.isChecked()  # nothing picked yet
    window.use(voices.BY_ID["robot"])
    assert window.power.isEnabled() and window.power.isChecked()
    window.power.click()
    assert not mic.filters[0].enabled and mic.filters[0].settings["voice"] == "robot"
    assert window.now.text() == "Robot Is Off" and not window.power.isChecked()
    assert f.VoiceFilter(mic.filters[0].settings).voice().id == "robot"
    window.power.click()
    assert mic.filters[0].enabled and window.now.text() == "Robot Is On"
    window.use(voices.BY_ID["cave"])  # a voice picked while it's off goes on
    assert mic.filters[0].enabled and window.power.isChecked() and window.now.text() == "Cave Is On"


def test_the_voice_changer_is_linked_to_one_mic(app):
    """(user 2026-12-27 "allow it to link the mic") the voice on the mic picked only, moving with the pick; viewers'
    voices go there too."""
    from sprigcast import voice_actions
    from sprigcast.app import voices_window as vw

    QSettings().remove("voices")
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")])
    col.sources += [SourceConfig(id="mic", kind="audio_input", name="Mic"),
                    SourceConfig(id="guest", kind="audio_input", name="Guest Mic")]
    saved = []
    card = vw.VoicesWindow(col, "store", changed=lambda: saved.append(True))
    try:
        assert [card.mic.itemText(i) for i in range(card.mic.count())] == ["Every Voice Mic", "Mic", "Guest Mic"]
        card.use(voices.BY_ID["robot"])
        assert [len(col.source(i).filters) for i in ("mic", "guest")] == [1, 1]
        card.mic.setCurrentIndex(2)
        card._link(2)
        assert [len(col.source(i).filters) for i in ("mic", "guest")] == [0, 1]
        assert col.source("guest").filters[0].settings["voice"] == "robot" and card.now.text() == "Robot Is On"
        assert [s.id for s in voice_actions.mic_targets(col)] == ["guest"]
        card.use(voices.BY_ID["cave"])
        assert not col.source("mic").filters and col.source("guest").filters[0].settings["voice"] == "cave"
        col.sources[:] = [s for s in col.sources if s.id != "guest"]  # the mic is gone: as if it were unlinked
        assert [s.id for s in voice_actions.mic_targets(col)] == ["mic"]
    finally:
        card.close()
        QSettings().remove("voices")


def test_viewer_voices_keeps_the_switch_the_seconds_and_each_price(window):
    """(user 2026-12-29, the extension's Face & Voice page) off to start; a price is kept only where it was set."""
    from sprigcast import voice_viewers

    window.open_page("viewers")
    _filled(window)
    assert not window.viewers_on.isChecked() and window.viewers_seconds.value() == 30
    assert "clear" not in window.viewer_bits and len(window.viewer_bits) == 66
    assert window.viewer_bits["deep"].currentText() == "Free" and window.viewer_bits["robot"].currentText() == "50 Bits"
    assert [window.viewer_bits["robot"].itemData(i) for i in range(6)] == [0, 25, 50, 100, 250, 500]

    def pick(voice_id, bits):
        box = window.viewer_bits[voice_id]
        box.setCurrentIndex(box.findData(bits))
        box.activated.emit(box.currentIndex())

    window.viewers_on.click()
    window.viewers_seconds.setValue(45)
    pick("robot", 250)
    pick("deep", 25)
    pick("ghost", 0)
    assert voice_viewers.load() == {"on": True, "seconds": 45, "bits": {"robot": 250, "deep": 25, "ghost": 0}, "gifts": {}}
    pick("robot", 50)  # back to the usual: not kept
    assert voice_viewers.load()["bits"] == {"deep": 25, "ghost": 0}


def test_viewer_voices_keep_a_tiktok_gift_where_tikfinity_runs(app, monkeypatch):
    """(user 2026-12-30) on Windows each voice has a TikTok Gift box beside its price; picked, it's kept in small
    letters, and a gift saved on another PC stays picked. Elsewhere there is no box and saved gifts stay saved."""
    from sprigcast import voice_viewers
    from sprigcast.app import voices_window as vw

    QSettings().remove("voices")
    voice_viewers.save({"on": False, "seconds": 30, "bits": {}, "gifts": {"deep": "my own gift"}})
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")])
    from sprigcast.chat import tikfinity

    monkeypatch.setattr(voice_viewers, "GIFTS_ON", True)
    for on in (False, True):  # (only while TikFinity is on: the places you're connected to)
        monkeypatch.setattr(tikfinity, "enabled", lambda on=on: on)
        card = vw.VoicesWindow(col, "store", changed=lambda: None, try_voice=lambda voice, seconds: None)
        try:
            card.ensure("store")
            card.open_page("viewers")
            _filled(card)
            if not on:
                assert not card.viewer_gifts
                card.viewers_seconds.setValue(40)
                assert voice_viewers.load()["gifts"] == {"deep": "my own gift"}
                continue
            assert card.viewer_gifts["deep"].currentText() == "my own gift"
            box = card.viewer_gifts["robot"]
            assert box.itemText(0) == "None" and box.findData("rose") > 0
            box.setCurrentIndex(box.findData("rose"))
            box.activated.emit(box.currentIndex())
            assert voice_viewers.load()["gifts"] == {"deep": "my own gift", "robot": "rose"}
        finally:
            card.close()
    QSettings().remove("voices")
