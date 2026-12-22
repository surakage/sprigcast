"""Sound per bloom (a sound picked to play only in some blooms) and Build's Sound list menu."""

import os

import numpy as np
import pytest

from sprigcast.audio.mixer import BLOCK, BLOOM_FADE_S, Mixer
from sprigcast.core.scene import (
    Canvas,
    Output,
    Scene,
    SceneCollection,
    SceneItem,
    SourceConfig,
)
from sprigcast.sources.audio import SAMPLE_RATE


def _collection(game_blooms=None, mic_blooms=None):
    game = {"apps": ["game.exe"]} | ({"blooms": game_blooms} if game_blooms is not None else {})
    mic = {"device": "default"} | ({"blooms": mic_blooms} if mic_blooms is not None else {})
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080),
                  Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="bg", kind="color", name="Background"),
                 SourceConfig(id="mic", kind="audio_input", name="Mic", settings=mic),
                 SourceConfig(id="game", kind="app_audio", name="Game", settings=game),
                 SourceConfig(id="desk", kind="audio_output", name="Desktop", settings={"device": "default"})],
        scenes=[Scene(id="gaming", name="Gaming", canvas="horizontal", items=[SceneItem(source="bg")]),
                Scene(id="chat", name="Just Chatting", canvas="horizontal"),
                Scene(id="soon", name="Starting soon", canvas="horizontal"),
                Scene(id="v-gaming", name="Gaming", canvas="vertical", linked_to="gaming"),
                Scene(id="v-soon", name="Starting soon", canvas="vertical", linked_to="soon")],
        active_scenes={"horizontal": "soon", "vertical": "v-soon"},
        outputs=[Output(id="tw", type="stream", service="twitch", canvas="horizontal", key_ref="k/tw")],
    )


def test_sounds_play_only_in_their_blooms():
    col = _collection(game_blooms=["gaming"], mic_blooms=["gaming", "chat"])
    assert [b.id for b in col.bloom_choices()] == ["gaming", "chat", "soon"]  # twins aren't listed again
    assert col.sounds_off_here() == {"game", "mic"}  # nothing game related on Starting soon
    col.set_active("chat")
    assert col.sounds_off_here() == {"game"}
    col.set_active("v-gaming")  # switching the vertical twin switches the main bloom too
    assert col.sounds_off_here() == frozenset()
    assert col.sound_plays(col.source("desk"))  # no blooms picked: plays everywhere


def test_a_deleted_bloom_doesnt_silence_a_sound():
    col = _collection(game_blooms=["gone"])
    assert col.sound_blooms(col.source("game")) == []
    assert col.sounds_off_here() == frozenset()


def test_switched_off_shape_doesnt_keep_a_sound_on():
    col = _collection(game_blooms=["gaming"])
    col.active_scenes = {"horizontal": "soon", "vertical": "v-gaming"}  # unusual, but possible
    assert col.sounds_off_here() == frozenset()
    col.canvases[1].enabled = False
    assert col.sounds_off_here() == {"game"}


class Fake:
    def __init__(self, sid, value=0.5):
        self.id, self.value, self.kind, self.gain, self.settings = sid, value, "app_audio", 1.0, {}

    def read_block(self, n):
        return np.full((n, 2), self.value, dtype=np.float32)


def test_mixer_fades_a_sound_out_and_back_in():
    game, mic = Fake("game"), Fake("mic", 0.0)
    mixer = Mixer(report=lambda levels: None)
    mixer.set_sources([game, mic])
    assert mixer.tick()[0, 0] == pytest.approx(0.5)
    mixer.bloom_out = frozenset({"game"})
    first = mixer.tick()
    assert first[0, 0] == pytest.approx(0.5) and 0.0 < first[-1, 0] < 0.5  # a glide, no click
    blocks = int(BLOOM_FADE_S * SAMPLE_RATE / BLOCK) + 1
    for _ in range(blocks):
        out = mixer.tick()
    assert np.all(out == 0.0) and mixer._meters["game"][1] == -60.0
    mixer.bloom_out = frozenset()
    back = mixer.tick()
    assert back[0, 0] == pytest.approx(0.0) and back[-1, 0] > 0.0
    for _ in range(blocks):
        out = mixer.tick()
    assert out[0, 0] == pytest.approx(0.5) and mixer._bloom_gates == {}


# Build's Sound list ---------------------------------------------------------------------

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def window(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("SoundPerBloomTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes.json")
    w._set_mode("build")
    yield w
    w.close()
    QSettings().clear()


def _sound_rows(w):
    """The sound strips under the Build canvas: {id: strip}, names in order."""
    strips = w.sound_strips.strips
    return dict(strips), [s.full_name for s in strips.values()]


def _texts(menu):
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def test_sound_list_is_a_to_z_and_has_its_own_menu(window, monkeypatch):
    from PySide6.QtWidgets import QMenu

    from sprigcast.app import main_window

    w = window
    _, names = _sound_rows(w)
    assert names == ["Desktop", "Game", "Mic"]
    menu = QMenu(w)
    w._fill_sound_menu(menu, "game")
    assert _texts(menu) == ["", "Settings…", "Filters…", "Rename…", "Type: Game", "Plays In: Every Bloom…", "Keep Game On Live",
                            "Remove"]  # ("" is the mute and Monitor row)
    seen = []

    def pick(name):  # Blooms (V1 mockup 44) is a pop-up now: tick `name`, then Save
        def run(dialog):
            seen.append(([p.name for p in dialog.list.pills], dialog.every.isChecked()))
            next(p for p in dialog.list.pills if p.name == name).click()
            return True
        monkeypatch.setattr(main_window, "modal", run)

    pick("Gaming")
    w._plays_in_popup("game")
    assert seen[-1] == (["Gaming", "Just Chatting", "Starting soon"], True)
    assert w.collection.source("game").settings["blooms"] == ["gaming"]
    rows, _ = _sound_rows(w)
    assert rows["game"].tag_text == "Gaming"  # shown lightly on the row
    pick("Just Chatting")
    w._plays_in_popup("game")
    assert seen[-1][1] is False
    assert w.collection.source("game").settings["blooms"] == ["gaming", "chat"]
    assert _sound_rows(w)[0]["game"].tag_text == "2 blooms"  # (shortened to fit if the font is big)
    w._set_sound_blooms("game", [])  # Every bloom
    assert "blooms" not in w.collection.source("game").settings
    menu.actions()[0].defaultWidget().mute.click()
    assert w.collection.source("game").settings["muted"] is True
    from PySide6.QtTest import QTest

    # The strips refresh once changes settle (100 ms); a busy test run can take longer to get there.
    for _ in range(60):
        QTest.qWait(50)
        if _sound_rows(w)[0]["game"].db.text() == "Muted":
            break
    assert _sound_rows(w)[0]["game"].db.text() == "Muted"


def test_rename_keeps_a_to_z_and_remove_drops_a_sound(window, monkeypatch):
    from sprigcast.app import card as popups

    w = window
    monkeypatch.setattr(popups, "ask_text", lambda *a, **k: ("Alerts", True))
    w._rename_sound("mic")
    assert w.collection.source("mic").name == "Alerts"
    assert _sound_rows(w)[1] == ["Alerts", "Desktop", "Game"]
    w._remove_sound("game")
    assert "game" not in {s.id for s in w.collection.sources}
    assert _sound_rows(w)[1] == ["Alerts", "Desktop"]


def test_build_sound_note_says_where_it_plays(window):
    w = window
    w._set_sound_blooms("mic", ["gaming", "chat"])
    assert w._sound_plays_in("mic") == "Gaming and Just Chatting"  # (the settings pop-up's Plays in)
    w._set_sound_blooms("mic", [])
    assert w._sound_plays_in("mic") == "Every bloom"


def test_a_sound_placed_in_other_blooms_waits_off_air():
    col = _collection()
    col.sources.append(SourceConfig(id="bgm", kind="media", name="BG Music", settings={}))
    col.sources.append(SourceConfig(id="wrap", kind="scene", name="Music", settings={"scene": "p"}))
    col.scenes.append(Scene(id="p", name="Music", canvas="horizontal", kind="part", items=[SceneItem(source="bgm")]))
    col.scenes[2].items.append(SceneItem(source="wrap"))  # in Starting soon, one sprig deep
    assert "bgm" not in col.sounds_off_air()  # Starting soon is on air
    assert not {"mic", "game", "desk"} & col.sounds_off_air()  # placed nowhere: always listed
    col.set_active("chat")
    assert "bgm" in col.sounds_off_air()


def test_live_sound_card_lists_only_the_blooms_on_air(window):
    w = window
    col = w.collection
    col.sources.append(SourceConfig(id="bgm", kind="media", name="BG Music", settings={}))
    next(s for s in col.scenes if s.id == "soon").items.append(SceneItem(source="bgm"))
    col.set_active("soon")
    w._changed()
    w._refresh_audio()
    assert "bgm" in w.live_side.sound.sounds
    col.set_active("chat")
    w._changed()
    w._refresh_audio()
    assert "bgm" not in w.live_side.sound.sounds and "game" in w.live_side.sound.sounds


def test_a_sound_placed_only_in_blooms_off_air_is_left_out_of_the_mix():
    """Maple, build 13 Mac: a mic placed only in a test sprig peaked on stream with Starting soon on air, while Live
    said it wasn't on air. A sound placed nowhere still plays everywhere."""
    col = _collection()
    col.scenes[0].items.append(SceneItem(source="mic"))  # the mic is placed only in Gaming
    assert col.sounds_quiet_now() == {"mic", "bg"}  # Starting soon on air
    assert "desk" not in col.sounds_quiet_now() and "game" not in col.sounds_quiet_now()
    col.active_scenes = {"horizontal": "gaming", "vertical": "v-soon"}
    assert "mic" not in col.sounds_quiet_now()


def test_a_web_page_brings_and_takes_its_strip_on_add_and_remove(window):
    """Dew, 0.6 test build 14: a new web page with sound had no strip until Silent was switched, and a removed
    one kept its strip (meter stuck) until the whole sprig went. Any edit refreshes Sound now."""
    w = window
    col = w.collection
    w._refresh_audio()
    col.sources.append(SourceConfig(id="page", kind="browser", name="Alerts page",
                                    settings={"url": "https://example.com"}))
    soon = next(s for s in col.scenes if s.id == "soon")
    soon.items.append(SceneItem(source="page"))
    w._changed()
    assert w._audio_refresh.isActive()  # the edit asked Sound to refresh
    w._refresh_audio()  # what the 100 ms timer runs
    assert "page" in w.live_side.sound.sounds
    soon.items.pop()
    col.remove_source_if_unused("page")
    w._changed()
    assert w._audio_refresh.isActive()
    w._refresh_audio()
    assert "page" not in w.live_side.sound.sounds
