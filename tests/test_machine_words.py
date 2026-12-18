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
