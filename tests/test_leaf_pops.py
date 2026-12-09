"""V1 Chat Box and Gradient pop-ups (mockups 49, 50, 53) keep every setting their leaves read."""

import pytest

pytest.importorskip("PySide6")

from sprigcast.app.leaf_pops import ChatBoxDialog, GradientDialog  # noqa: E402
from sprigcast.sources.chat import DEFAULTS as CHAT  # noqa: E402
from sprigcast.store.gradient import GradientSource  # noqa: E402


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


def test_gradient_round_hides_the_angle_and_looks_light_up(qapp):
    dialog = GradientDialog("Gradient", dict(GradientSource.defaults))
    assert dialog.values() == GradientSource.defaults
    assert dialog.look_tiles["Canopy"].isChecked()
    dialog._use_look(GradientSource.looks["Spotlight"])
    assert dialog.values()["shape"] == "round" and dialog.angle_row.isHidden()
    assert dialog.look_tiles["Spotlight"].isChecked() and not dialog.look_tiles["Canopy"].isChecked()
    dialog.middle._clear()
    assert dialog.values()["middle_color"] == "" and not dialog.look_tiles["Spotlight"].isChecked()
