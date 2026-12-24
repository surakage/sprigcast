"""System Requirements on a plugin's Store page (user 2026-12-24): only what its header and real measurements say."""

from sprigcast import plugin_store


def test_rows_come_from_the_header_only(monkeypatch):
    monkeypatch.setattr(plugin_store, "_costs", {})
    rows = plugin_store.requirements({})
    assert rows[:2] == (("Systems", "Windows 10 or 11, macOS 14 or newer, and Linux"), ("Needs", "Nothing extra"))
    assert rows[-1] == ("Plugin Uses", "Not measured yet")
    rows = plugin_store.requirements({"systems": ["win32"], "platforms": ["twitch", "kick"],
                                      "needs": ("A microphone", "The internet"), "download": "Model, 32 MB"})
    assert rows[:4] == (("Systems", "Windows 10 or 11 only"), ("Sign-In", "Twitch or Kick (any one)"),
                        ("Needs", "A microphone\nThe internet"), ("Download", "Model, 32 MB"))
    assert plugin_store.requirements({"needs": "A webcam"})[1] == ("Needs", "A webcam")


def test_measured_costs_and_weight_words(monkeypatch):
    monkeypatch.setattr(plugin_store, "_costs", {"x": {"memory_mb": 13.4, "cpu": 1.2, "measured": "on a PC, 12-24"}})
    assert plugin_store.cost_rows("x")[1] == (
        "Plugin Uses", "Light: about 13 MB of memory and 1.2% of one core (measured on a PC, 12-24)")
    assert plugin_store.weight(30, 1) == "Medium" and plugin_store.weight(10, 12) == "Heavy"
    assert plugin_store.weight(24, 2.9) == "Light"
    monkeypatch.setattr(plugin_store, "_costs", {"y": {"memory_mb": 40, "measured": "in a test machine, 12-24"}})
    assert plugin_store.cost_rows("y")[1] == (
        "Plugin Uses", "About 40 MB of memory (measured in a test machine, 12-24); processor not measured yet")


def test_every_store_plugin_has_requirements():
    for plugin in plugin_store.catalog():
        assert plugin.requirements and plugin.requirements[0][0] == "Systems", plugin.id
        assert plugin.requirements[-1][0] == "Plugin Uses", plugin.id
