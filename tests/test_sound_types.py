"""Sound types: seven to start, A to Z, and you can add, rename, recolor and remove them and put sounds in them."""

import os

import pytest

from sprigcast.core.scene import SOUND_TYPES, AudioSettings, SceneCollection
from tests.test_sound_per_bloom import _collection

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def _default_types():
    pytest.importorskip("PySide6.QtWidgets")
    from sprigcast.app.sound_card import use_types

    use_types(list(SOUND_TYPES))
    yield
    use_types(list(SOUND_TYPES))


@pytest.fixture
def window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("SoundTypesTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes.json")
    w._set_mode("build")
    yield w
    w.close()
    QSettings().clear()


def test_a_garden_starts_with_eight_types_a_to_z():
    assert [t["name"] for t in AudioSettings().sound_types] == ["Game", "Music", "Other", "Plugins", "SFX",
                                                                 "TTS", "Voice", "Web Pages"]


def test_old_alerts_type_moves_to_the_new_types():
    old = [{"name": "Voice", "color": "green"}, {"name": "Game", "color": "blue"},
           {"name": "Alerts", "color": "yellow"}, {"name": "Music", "color": "violet"},
           {"name": "Other", "color": "gray"}, {"name": "Friends", "color": "teal"}]
    data = _collection().model_dump(mode="json")
    data["audio"]["sound_types"] = old
    data["sources"] += [
        {"id": "pop", "kind": "app_audio", "name": "Sound alerts", "settings": {"group": "Alerts"}},
        {"id": "tts", "kind": "app_audio", "name": "TTS", "settings": {"group": "Alerts"}},
        {"id": "page", "kind": "browser", "name": "Overlay", "settings": {"group": "Alerts"}},
        {"id": "pal", "kind": "app_audio", "name": "Pal", "settings": {"group": "Friends"}}]
    col = SceneCollection.model_validate(data)
    assert [t["name"] for t in col.audio.sound_types] == ["Game", "Music", "Other", "Plugins", "SFX",
                                                          "TTS", "Voice", "Web Pages", "Friends"]  # yours stay
    assert {s: col.source(s).settings["group"] for s in ("pop", "tts", "page", "pal")} == {
        "pop": "SFX", "tts": "TTS", "page": "Web Pages", "pal": "Friends"}


def test_use_types_and_a_missing_type():
    from sprigcast.app.sound_card import GROUP_COLOURS, GROUPS, TYPE_COLORS, type_of, use_types

    assert use_types([{"name": "Friends", "color": "teal"}, {"name": "Rest", "color": "gray"}])
    assert GROUPS == ["Friends", "Rest"]
    assert GROUP_COLOURS["Friends"] == TYPE_COLORS["teal"]
    assert type_of("Game") == "Rest"  # its type is gone: it shows under the last one
    assert not use_types([])  # a garden with none keeps what's shown


def _dialog(editing=None, add=False):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.sound_type_dialog import SoundTypeDialog

    QApplication.instance() or QApplication([])
    sounds = [("desk", "Desktop", "Game"), ("game", "Game", "Game"), ("mic", "Mic", "Voice")]
    return SoundTypeDialog([dict(t) for t in SOUND_TYPES], sounds, editing, add=add)


def test_types_add_a_type_and_pick_its_sounds():
    d = _dialog(add=True)
    assert d.editing == "" and not d.editor.save.isEnabled()  # no name yet
    d.editor.name.setText("game")
    assert not d.editor.save.isEnabled()  # a type has that name
    d.editor.name.setText("  Background  ")
    assert d.editor.save.isEnabled()
    d.save_edit()
    assert d.current == "Background" and d.editing is None
    d.ticks["desk"].click()
    assert d.picked.text() == "1 picked"
    types, moves = d.result_types()
    assert types[-1] == {"name": "Background", "color": "gray"}  # every color has a type now (Plugins: brown)
    assert moves == {"desk": "Background"}


def test_types_rename_in_place_and_take_a_sound_out():
    d = _dialog("Game")
    assert d.ticks["desk"].isChecked() and d.ticks["game"].isChecked() and not d.ticks["mic"].isChecked()
    assert d.rows["Game"].pencil.isVisibleTo(d) and not d.rows["Voice"].pencil.isVisibleTo(d)
    d.start_edit("Game")
    assert "Game" not in d.rows  # the row turned into the name and color box
    d.editor.name.setText("Games")
    d.save_edit()
    d.ticks["desk"].click()
    types, moves = d.result_types()
    assert [t["name"] for t in types] == ["Games", "Music", "Other", "Plugins", "SFX", "TTS", "Voice", "Web Pages"]
    assert moves == {"game": "Games", "desk": "Other"}
    assert d.renamed == {"Game": "Games"}


def test_types_remove_moves_its_sounds_back():
    d = _dialog("Game")
    assert d.remove.text() == "Remove Game"
    d.remove.click()
    types, moves = d.result_types()
    assert "Game" not in [t["name"] for t in types]
    assert moves == {"desk": "Other", "game": "Other"}
    assert d.current == "Music"  # the first, A to Z


def test_type_pill_lists_types_and_types(window):
    from PySide6.QtWidgets import QApplication

    w = window
    strips = w.sound_strips
    texts = [a.text() for a in strips.kind_menu.actions() if not a.isSeparator()]
    # (V1 mockup 40) each type's count sits at the right of its row
    assert texts == ["All Types", "Game\t2", "Music\t0", "Other\t0", "Plugins\t0", "SFX\t0",
                     "TTS\t0", "Voice\t1", "Web Pages\t0", "Types…"]
    strips.kind_actions["Game"].trigger()
    assert sorted(sid for sid, s in strips.strips.items() if s.isVisibleTo(strips)) == ["desk", "game"]
    opened = []
    strips.on_types = opened.append
    next(a for a in strips.kind_menu.actions() if a.text() == "Types…").trigger()
    QApplication.processEvents()
    assert opened == ["Game"]  # Types opens on the type shown


def test_types_from_a_sound_menu_and_rename(window, monkeypatch):
    from PySide6.QtWidgets import QMenu

    from sprigcast.app import main_window as mw

    w = window
    seen = []

    def answer(dialog):
        seen.append(dialog.current)
        dialog.start_add()
        dialog.editor.name.setText("Background")
        dialog.save_edit()
        dialog.ticks["game"].click()
        return True

    monkeypatch.setattr(mw, "modal", answer)
    menu = QMenu(w)
    w._fill_sound_menu(menu, "game")
    kinds = next(a.menu() for a in menu.actions() if a.text().startswith("Type"))
    assert "Types…" in [a.text() for a in kinds.actions()]
    w._edit_sound_type("Game")
    assert seen == ["Game"]
    assert w.collection.audio.sound_types[-1]["name"] == "Background"
    assert w.collection.source("game").settings["group"] == "Background"
    assert w.collection.source("desk").settings["group"] == "Game"  # every sound's type is kept by name
    menu = QMenu(w)
    w._fill_sound_menu(menu, "game")
    kinds = next(a.menu() for a in menu.actions() if a.text().startswith("Type"))
    assert [a.text() for a in kinds.actions() if a.isChecked()] == ["Background"]

    w.sound_strips.kind_actions["Background"].trigger()

    def rename(dialog):
        dialog.start_edit("Background")
        dialog.editor.name.setText("Music bed")
        dialog.save_edit()
        return True

    monkeypatch.setattr(mw, "modal", rename)
    w._edit_sound_type("Background")
    assert w.collection.source("game").settings["group"] == "Music bed"
    assert w.sound_strips.type_shown == "Music bed"  # the filter follows the rename
    assert w.sound_strips.strips["game"].group == "Music bed"


def test_ducking_save_keeps_the_other_audio_settings():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.ducking_dialog import DuckingDialog

    QApplication.instance() or QApplication([])
    c = _collection()
    c.audio.track_names = ["All", "VOD", "Voice", "4", "5"]
    c.audio.sound_types = [{"name": "Only", "color": "gray"}]
    c.audio.push_mode = "talk"
    d = DuckingDialog(c)
    d.apply_to(c)
    assert c.audio.track_names[0] == "All" and c.audio.push_mode == "talk"
    assert c.audio.sound_types == [{"name": "Only", "color": "gray"}]


def test_find_a_sound_and_this_bloom(window):
    w = window
    strips = w.sound_strips

    def shown():
        return sorted(sid for sid, s in strips.strips.items() if s.isVisibleTo(strips))

    strips.search.setText("mi")
    assert shown() == ["mic"]
    strips.search.setText("nothing like it")
    assert shown() == [] and strips.none_found.isVisibleTo(strips)
    strips.search.setText("")
    strips.set_here({"mic", "desk"})
    strips.chips["here"].click()
    assert shown() == ["desk", "mic"]
    strips.chips["all"].click()
    assert shown() == ["desk", "game", "mic"]


# Colors: every theme and color preset ----------------------------------------------------------------------

def _lab(rgb):
    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c) for c in rgb)
    x, y, z = ((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047, 0.2126 * r + 0.7152 * g + 0.0722 * b,
               (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883)

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


# Machado et al. (2009), full strength: how a color looks with each common kind of color blindness.
SEEN = {
    "normal": None,
    "deuteranopia": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413), (-0.01182, 0.04294, 0.968881)),
    "protanopia": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216), (-0.003882, -0.048116, 1.051998)),
    "tritanopia": ((1.255528, -0.076749, -0.178779), (-0.078411, 0.930809, 0.147602), (0.004733, 0.691367, 0.3039)),
}


def _seen(color, kind):
    rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    matrix = SEEN[kind]
    if matrix is None:
        return rgb

    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    def unlin(c):
        c = min(1.0, max(0.0, c))
        return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055

    lin_rgb = [lin(c) for c in rgb]
    return [unlin(sum(m * c for m, c in zip(row, lin_rgb, strict=True))) for row in matrix]


def _closest(colors, kind):
    import itertools
    import math

    return min(math.dist(_lab(_seen(a, kind)), _lab(_seen(b, kind))) for a, b in itertools.combinations(colors, 2))


def test_type_colors_read_on_every_theme_and_preset():
    from sprigcast.app import theme

    for preset in theme.COLOR_PRESETS:
        colors = theme.type_colors(preset)
        assert set(colors) == set(theme.TYPE_COLOR_SETS["default"])
        assert set(theme.type_color_names(preset)) == set(colors)
        for name in theme.THEME_LOOKS:
            surfaces = theme.palette(name, preset)
            for key, color in theme.type_colors(preset, name).items():  # (a light theme's are deeper)
                for surface in ("PANEL", "CARD", "SECTION", "RAISED", "CHROME"):
                    assert theme.contrast(color, surfaces[surface]) >= 3.0, (preset, name, key, surface)


def test_no_type_is_lives_pink():
    from sprigcast.app import theme

    for preset in theme.COLOR_PRESETS:
        for color in theme.type_colors(preset).values():
            assert _closest([color, theme.LIVE], "normal") > 25, (preset, color)


def test_type_colors_are_told_apart():
    from sprigcast.app import theme

    assert _closest(theme.type_colors("default").values(), "normal") > 20
    for kind in SEEN:  # the color-blind set, with each kind of color blindness
        assert _closest(theme.type_colors("colorblind").values(), kind) > 14, kind
    # The eight a garden starts with use the eight colors, each its own.
    assert len({t["color"] for t in SOUND_TYPES}) == len(SOUND_TYPES) == 8


def test_color_swatches_say_their_color():
    d = _dialog()
    from sprigcast.app import theme

    tips = [b.toolTip() for b in d.editor.colors.buttons()]
    assert tips == list(theme.type_color_names().values())


def test_double_click_a_mic_or_desktop_sound_picks_its_device(window, monkeypatch):
    """It said "'audio_input' sources have no settings to edit" (user 2026-11-20)."""
    from sprigcast.core.scene import SceneItem

    w = window
    asked = []

    def pick(kind, current, title="", primary="OK"):
        asked.append((kind, current, title, primary))
        return "Microphone (Voicemod)"

    monkeypatch.setattr(w, "_pick_audio_device", pick)
    monkeypatch.setattr(w, "_item", lambda: SceneItem(source="mic"))
    w._edit_source_settings()
    assert asked == [("audio_input", "default", "Mic", "Save")]
    assert w.collection.source("mic").settings["device"] == "Microphone (Voicemod)"
    assert w.collection.source("mic").name == "Microphone"  # the made-up name follows the device
    w.collection.source("desk").name = "[AOC] Game"
    monkeypatch.setattr(w, "_item", lambda: SceneItem(source="desk"))
    w._edit_source_settings()
    assert w.collection.source("desk").settings["device"] == "Microphone (Voicemod)"
    assert w.collection.source("desk").name == "[AOC] Game"  # a name you chose stays


def test_volume_and_sound_is_left_out_while_that_sound_is_open(window):
    from PySide6.QtWidgets import QMenu

    w = window

    def texts():
        menu = QMenu(w)
        w._fill_sound_menu(menu, "game")
        return [a.text() for a in menu.actions()]

    assert "Settings…" in texts()
    w._open_build_sound("game")  # picked: Settings… still opens its pop-up (mockup 41)
    assert "Settings…" in texts()


def test_a_sound_leaving_a_type_goes_back_to_its_own():
    """PC 2026-11-21: a "Mic" type held the mic; removing it should put the mic in Voice, not Other."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.sound_type_dialog import SoundTypeDialog

    QApplication.instance() or QApplication([])
    types = [dict(t) for t in SOUND_TYPES] + [{"name": "Mic", "color": "brown"}]
    sounds = [("mic", "Mic", "Mic"), ("pal", "Pal", "Mic")]
    d = SoundTypeDialog(types, sounds, "Mic", homes={"mic": "Voice", "pal": "Friends"})
    d.remove_current()
    assert d.result_types()[1] == {"mic": "Voice", "pal": "Other"}  # Friends isn't a type: Other
    d = SoundTypeDialog(types, sounds, "Mic", homes={"mic": "Voice"})
    d.ticks["mic"].click()
    assert d.result_types()[1] == {"mic": "Voice"}


def test_the_volume_bar_stands_off_its_strip():
    """The fader's track was drawn in the strip's own color: nothing to see but the knob (user 2026-11-28).
    It is a sunken well with an edge that reads on the strip."""
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import theme
    from sprigcast.app.sound_strips import Fader

    QApplication.instance() or QApplication([])
    fader = Fader(0.0)
    fader.resize(34, 160)
    image = fader.grab().toImage()
    middle, low = image.pixelColor(17, 130).name(), 130
    edges = [image.pixelColor(x, low).name() for x in (13, 14, 20, 21)]
    assert theme.contrast(middle, theme.RAISED) >= 1.3, middle
    assert max(theme.contrast(edge, theme.RAISED) for edge in edges) >= 1.8, edges
    assert QColor(middle) != QColor(theme.RAISED)


def test_plugin_sounds_have_their_own_type_once(tmp_path):
    """(user 2026-12-13) "when i add a plugin that uses sounds to appear in the sound section under a plugin type":
    an old garden gets Plugins once; removing it after stays removed; plugin leaves with sound go there."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    from sprigcast import plugin_store
    from sprigcast.audio.split import auto_group, has_sound, sound_home
    from sprigcast.core.scene import SourceConfig

    QApplication.instance() or QApplication([])

    data = _collection().model_dump(mode="json")
    data["audio"]["sound_types"] = [{"name": "Voice", "color": "green"}, {"name": "Game", "color": "blue"}]
    data["audio"].pop("plugins_type_added", None)
    col = SceneCollection.model_validate(data)
    assert [t["name"] for t in col.audio.sound_types] == ["Voice", "Game", "Plugins"] and col.audio.plugins_type_added
    data = col.model_dump(mode="json")
    data["audio"]["sound_types"] = data["audio"]["sound_types"][:2]  # you took it out
    assert "Plugins" not in [t["name"] for t in SceneCollection.model_validate(data).audio.sound_types]
    for pid in ("critter_catch", "text_to_speech"):
        plugin = next(p for p in plugin_store.catalog() if p.id == pid)
        assert plugin_store.install(tmp_path / "plugins", plugin) is None
    try:
        assert auto_group("Critter Catch", "critter_catch") == "Plugins"
        assert auto_group("Text to Speech", "text_to_speech") == "Plugins"
        assert auto_group("Mic", "audio_input") == "Voice" and auto_group("Spotify", "app_audio") == "Music"
        crit = SourceConfig(id="cc", kind="critter_catch", name="Critter Catch")
        assert has_sound(col, crit)  # listed in Sound now, not only Text to Speech
        # pages plugins make for their sound (raider's clip, Video Requests' player) go there too
        assert sound_home("Raider's clip", "browser") == sound_home("Video Requests player", "browser") == "Plugins"
        assert sound_home("Overlay", "browser") == "Web Pages"
    finally:
        for pid in ("critter_catch", "text_to_speech"):
            plugin_store.remove(tmp_path / "plugins", pid)


def test_browser_type_is_web_pages_now_with_its_sounds_and_split_state():
    """(user 2026-12-15 "we will be going with web pages for our app") a garden saved with Browser."""
    data = _collection().model_dump(mode="json")
    data["audio"]["sound_types"] = [{"name": "Browser", "color": "teal"}, {"name": "Game", "color": "blue"},
                                    {"name": "Other", "color": "gray"}]
    data["audio"]["split_off"] = ["Browser"]
    data["audio"]["web_pages_named"] = False
    data["sources"] += [{"id": "page", "kind": "browser", "name": "Overlay", "settings": {"group": "Browser"}}]
    col = SceneCollection.model_validate(data)
    assert [t for t in col.audio.sound_types if t["name"] == "Web Pages"] == [{"name": "Web Pages", "color": "teal"}]
    assert "Browser" not in [t["name"] for t in col.audio.sound_types]
    assert col.source("page").settings["group"] == "Web Pages" and col.audio.split_off == ["Web Pages"]
    # done once: a Browser type you make yourself afterwards stays
    again = col.model_dump(mode="json")
    again["audio"]["sound_types"].append({"name": "Browser", "color": "gray"})
    assert "Browser" in [t["name"] for t in SceneCollection.model_validate(again).audio.sound_types]


def test_a_capture_sound_saved_without_a_type_goes_to_game():
    """(user 2026-12-15) a game capture's own sound is in Game, for its filters and volume; a Cam Link's isn't."""
    data = _collection().model_dump(mode="json")
    data["sources"] += [
        {"id": "gc", "kind": "game_capture", "name": "Game", "settings": {"mode": "any"}},
        {"id": "gcs", "kind": "app_audio", "name": "Minecraft sound", "settings": {"capture_of": "gc"}},
        {"id": "moved", "kind": "app_audio", "name": "Other sound", "settings": {"capture_of": "gc", "group": "Music"}},
        {"id": "cam", "kind": "camera", "name": "Cam Link 4K", "settings": {"name": "Cam Link 4K"}},
        {"id": "cams", "kind": "audio_input", "name": "Cam Link 4K sound", "settings": {"capture_of": "cam"}}]
    col = SceneCollection.model_validate(data)
    assert col.source("gcs").settings["group"] == "Game"
    assert col.source("moved").settings["group"] == "Music"  # moved by you: stays
    assert "group" not in col.source("cams").settings
