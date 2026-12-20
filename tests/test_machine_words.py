"""(user 2026-12-18) every system in its own words: "this PC" on Windows, "this Mac" on a Mac, "this computer"
on Linux, and ⌘ for Ctrl shortcuts on a Mac."""
import sys

import pytest

from sprigcast.core import lang


@pytest.fixture
def on(monkeypatch):
    def set_to(platform: str) -> None:
        monkeypatch.setattr(sys, "platform", platform)
        lang._machine.cache_clear()

    yield set_to
    lang._machine.cache_clear()


def test_windows_keeps_pc(on):
    on("win32")
    assert lang.machine_words("Optimize for this PC (Ctrl+K)") == "Optimize for this PC (Ctrl+K)"


def test_a_mac_says_mac_and_command(on):
    on("darwin")
    assert lang.machine_words("Is it open on your PC? Ctrl+Shift+S") == "Is it open on your Mac? ⇧⌘S"
    assert lang.tt("Optimize for this PC") == "Optimize for This Mac"


def test_linux_says_computer(on):
    on("linux")
    assert lang.tr("Checking your PC…") == "Checking your computer…"
    assert lang.tt("This PC") == "This Computer"
    assert lang.tr("{tier} on this PC", tier="Light") == "Light on this computer"
    assert lang.machine_words("Ctrl+Y") == "Ctrl+Y"


def test_help_puts_this_systems_steps_first():
    from sprigcast.app.help_search import own_system_first

    body = "Intro\n- **Windows:** run the .exe\n- **Mac:** open the .dmg\n- **Linux:** unpack the .tar.gz\nAfter"
    assert own_system_first(body, "linux").split("\n")[1].startswith("- **Linux:**")
    assert own_system_first(body, "darwin").split("\n")[1:4] == [
        "- **Mac:** open the .dmg", "- **Windows:** run the .exe", "- **Linux:** unpack the .tar.gz"]
    assert own_system_first(body, "win32") == body


def test_every_pc_left_says_this_systems_word(on):
    """(Maple, Mac build 21) only set phrases changed: "a slower PC", "PC name", "YOUR PC CAN GROW TO" stayed."""
    on("darwin")
    assert lang.machine_words("On a slower PC, keep it at 15") == "On a slower Mac, keep it at 15"
    assert lang.machine_words("PC room used") == "Mac room used"
    assert lang.machine_words("YOUR PC CAN GROW TO") == "YOUR MAC CAN GROW TO"
    assert lang.machine_words("PC name, Windows build") == "Mac name, Windows build"
    assert lang.machine_words("made on a Windows PC") == "made on a Windows PC"  # about Windows itself
    assert lang.machine_words("PCM sound, two PCs") == "PCM sound, two Macs"
    assert lang.machine_words("Hold Ctrl to snap freely") == "Hold ⌘ to snap freely"
    on("linux")
    assert lang.machine_words("PC room used") == "Computer room used"
    assert lang.machine_words("on a slower PC") == "on a slower computer"
    assert lang.machine_words("Hold Ctrl to snap freely") == "Hold Ctrl to snap freely"
    on("win32")
    assert lang.machine_words("PC room used") == "PC room used"


def test_the_log_file_says_this_systems_word(on):
    import logging

    from sprigcast.app.logbook import FORMAT, _Formatter

    on("darwin")
    record = logging.LogRecord("sprigcast.x", logging.INFO, __file__, 1, "phone link: phones can find this PC (%s)",
                               ("port 4467",), None)
    assert _Formatter(FORMAT).format(record).endswith("phones can find this Mac (port 4467)")
    on("win32")
    record = logging.LogRecord("sprigcast.x", logging.INFO, __file__, 1, "the PC carries up to 720p60", (), None)
    assert _Formatter(FORMAT).format(record).endswith("the PC carries up to 720p60")


def test_pc_alone_is_a_word_not_a_heading(on):
    """(Lichen, Ubuntu build 21) Stream Doctor's "PC" chip read "COMPUTER"."""
    on("linux")
    assert lang.machine_words("PC") == "Computer"
    assert lang.machine_words("YOUR PC CAN GROW TO") == "YOUR COMPUTER CAN GROW TO"
    on("darwin")
    assert lang.machine_words("PC") == "Mac"


def test_off_windows_a_graphics_card_is_the_gpu(on):
    """(Lichen, Ubuntu build 22) Macs and most Linux computers have no graphics card: tooltips say GPU there."""
    words = "Off leaves more of the graphics card for the stream"
    on("win32")
    assert lang.machine_words(words) == words
    on("linux")
    assert lang.machine_words(words) == "Off leaves more of the GPU for the stream"
    assert lang.machine_words("Your graphics card's encoder is busy") == "Your GPU's encoder is busy"
    assert lang.tt("Use graphics card") == "Use GPU"


def test_the_tour_says_computer_in_lower_case_mid_sentence(on, monkeypatch):
    """(Lichen, Ubuntu build 22, tour stops 4, 22, 25) "on this computer", never "on this Computer"."""
    from sprigcast.app import tour

    on("linux")
    monkeypatch.setattr(tour, "_on_mac", lambda: False)
    assert tour._computer() == "computer"
    on("win32")
    assert tour._computer() == "PC"
