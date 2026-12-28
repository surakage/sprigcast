"""The Chat Box and Color pop-ups keep every setting their leaves read."""

import pytest

pytest.importorskip("PySide6")

from sprigcast.app.color_leaf import ColorCard  # noqa: E402
from sprigcast.app.leaf_pops import ChatBoxDialog  # noqa: E402
from sprigcast.sources.chat import DEFAULTS as CHAT  # noqa: E402
from sprigcast.sources.color import LOOKS  # noqa: E402


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_chat_box_gives_back_what_it_opened_with(qapp):
    settings = {**CHAT, "width": 300, "hide_after": 12, "chat_look": "outline", "corners": "square",
                "font": "georgia.ttf", "custom_look": "text: #fff8e7;", "platform_marks": False}
    dialog = ChatBoxDialog("Chat Box", settings)
    assert dialog.values() == settings
    dialog._show_page(1)
    dialog._reset_style()
    out = dialog.values()
    assert out["font"] == CHAT["font"] and out["corners"] == CHAT["corners"] and out["custom_look"] == ""
    assert out["width"] == 300 and out["chat_look"] == "outline"  # Reset Style leaves Settings alone


def test_chat_box_keeps_a_font_file_of_your_own(qapp):
    dialog = ChatBoxDialog("Chat", {"font": "C:/fonts/mine.ttf"})
    assert dialog.values()["font"] == "C:/fonts/mine.ttf"


def test_color_solid_shows_its_color_alone_and_keeps_it_as_a_gradients_start(qapp):
    dialog = ColorCard({"color": "#112233ff", "width": 800, "height": 600}, [("a", "Gameplay")])
    out = dialog.values()
    assert (out["fill"], out["color"], out["width"], out["height"]) == ("solid", "#112233ff", 800, 600)
    assert not dialog.solid_row.isHidden() and dialog.looks_row.isHidden() and dialog.angle_row.isHidden()
    dialog.fill._clicked("straight")
    assert dialog.values()["color"] == "#112233ff" and dialog.solid_row.isHidden()
    assert not dialog.angle_row.isHidden() and not dialog.looks_row.isHidden()
    dialog.start.set_value("#445566ff")
    dialog.fill._clicked("solid")
    assert dialog.values()["color"] == "#445566ff"


def test_color_round_hides_the_angle_and_looks_light_up(qapp):
    dialog = ColorCard({**LOOKS["Canopy"], "width": 1920, "height": 1080}, [])
    assert dialog.look_tiles["Canopy"].isChecked() and dialog.middle.isHidden()
    dialog._use_look(LOOKS["Spotlight"])
    assert dialog.values()["fill"] == "round" and dialog.angle_row.isHidden()
    assert dialog.look_tiles["Spotlight"].isChecked() and not dialog.look_tiles["Canopy"].isChecked()
    dialog.middle_on.setChecked(False)
    assert dialog.values()["middle_color"] == "" and not dialog.look_tiles["Spotlight"].isChecked()


def test_color_keeps_another_color_in_some_blooms(qapp):
    per = {"per_bloom_on": True, "per_bloom": {"a": {"color": "#ff0000ff"}}}
    dialog = ColorCard({"color": "#112233ff", **per}, [("a", "Gameplay"), ("b", "Ending")])
    assert {k: dialog.values()[k] for k in per} == per
    dialog.by_bloom.add_row("b", "#00ff00ff")
    assert dialog.values()["per_bloom"]["b"] == {"color": "#00ff00ff"} and dialog.by_bloom.add.isHidden()
    dialog.by_bloom.on.setChecked(False)
    assert not dialog.values()["per_bloom_on"] and dialog.by_bloom.rows["a"][0].isHidden()
    dialog.by_bloom._remove("a")
    assert list(dialog.values()["per_bloom"]) == ["b"]


def test_chat_look_pictures_are_drawn_off_the_window_thread(qapp, monkeypatch):
    """(Dew, build 9) the look tiles' Pillow pictures held the pop-up's first paint 317 ms on the PC: they're drawn
    on a worker and the tiles repaint when they're back."""
    import threading
    import time

    from sprigcast.app import leaf_pops

    monkeypatch.setattr(leaf_pops, "_CHAT_TILES", {})
    drawn_on = set()
    real = leaf_pops._chat_frame
    monkeypatch.setattr(leaf_pops, "_chat_frame", lambda key: (drawn_on.add(threading.current_thread().name),
                                                               real(key))[1])
    dialog = ChatBoxDialog("Chat Box", {})
    end = time.monotonic() + 10
    while len(leaf_pops._CHAT_TILES) < len(dialog.look_tiles) and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.01)
    assert set(leaf_pops._CHAT_TILES) >= set(dialog.look_tiles)
    assert threading.main_thread().name not in drawn_on
    dialog.grab()  # paints with the pictures in place
    dialog.deleteLater()
