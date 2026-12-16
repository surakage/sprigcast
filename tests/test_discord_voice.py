"""(user 2026-12-16 guest PNGtubers, step 2) Who talks on Discord, read from Discord's own voice widget."""
import threading
import time

import pytest

from sprigcast.core import discord_voice

URL = "https://streamkit.discord.com/overlay/voice/123456789012345678/987654321098765432?icon=true"


class FakeHost:
    def __init__(self, answer):
        self.answer, self.opened, self.closed, self.asked = answer, [], [], threading.Event()

    def open(self, page_id, settings):
        self.opened.append((page_id, settings))

    def eval(self, page_id, code, timeout=1.0):
        self.asked.set()
        return True, self.answer

    def close(self, page_id):
        self.closed.append(page_id)


@pytest.fixture
def host(monkeypatch):
    from sprigcast.sources import browser

    fake = FakeHost([["111", "Zoosie", True], ["name:Bob", "Bob", False], ["bad"], 5])
    monkeypatch.setattr(browser, "_host", fake)
    monkeypatch.setattr(discord_voice, "IDLE_S", 0.3)
    monkeypatch.setattr(discord_voice, "EVERY_S", 0.02)
    yield fake
    discord_voice.set_widget("")


def test_only_a_voice_widget_address_is_taken():
    assert discord_voice.parse_widget(URL) == ("123456789012345678", "987654321098765432")
    assert discord_voice.parse_widget("https://evil.example/overlay/voice/1/2") is None
    assert not discord_voice.set_widget("https://discord.com/channels/1/2")
    assert discord_voice.widget() is None
    assert discord_voice.level("111") == 0.0  # off: nothing runs


def test_reads_who_talks_and_stops_when_nothing_asks(host):
    assert discord_voice.set_widget(URL)
    host.closed.clear()  # (a new address closes any page of the old one)
    discord_voice.level("111")
    assert host.asked.wait(2)
    time.sleep(0.1)
    assert discord_voice.level("111") == 1.0 and discord_voice.level("name:Bob") == 0.0
    assert [r[1] for r in discord_voice.people()] == ["Bob", "Zoosie"]
    page_id, settings = host.opened[0]
    assert page_id == discord_voice.PAGE_ID and settings["mute"] and settings["fps"] == 1
    deadline = time.monotonic() + 3
    while discord_voice.PAGE_ID not in host.closed and time.monotonic() < deadline:
        time.sleep(0.05)
    assert discord_voice.PAGE_ID in host.closed  # nobody asking: the page closes
    assert discord_voice._people["111"] == ("Zoosie", False)  # and nobody stays "talking"


def test_the_pngtuber_follows_someone_on_discord(host, tmp_path):
    import sys

    from PySide6.QtWidgets import QApplication

    from sprigcast import plugin_store

    class SceneCollection:  # no sounds of its own
        sources = []

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "pngtuber")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    try:
        pngtuber = sys.modules["sprigcast_plugin_pngtuber"]
        assert discord_voice.set_widget(URL)
        discord_voice.level("111")
        assert host.asked.wait(2)
        time.sleep(0.1)
        choices = dict(pngtuber._listen_choices(SceneCollection()))
        assert choices["discord:111"] == "Zoosie (Discord)"
        assert pngtuber.check_listen(SceneCollection(), "discord:111") == "discord:111"
        tuber = pngtuber.PngtuberSource("t", {**pngtuber.PngtuberSource.defaults, "listen_to": "discord:111"})
        assert tuber.sound_to_follow(SceneCollection()) is None
        db = pngtuber.to_db(tuber._level())
        assert -38 < db < -12 and tuber._mic is None  # talks, never yells, no mic opened
        tuber.settings["listen_to"] = "discord:name:Bob"
        assert tuber._level() == 0.0 and tuber._mic is None
    finally:
        plugin_store.remove(tmp_path / "plugins", "pngtuber")
