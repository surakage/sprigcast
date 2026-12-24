"""System Requirements on a plugin's Store page (user 2026-12-24): only what its header says."""

from sprigcast import plugin_store


def test_rows_come_from_the_header_only():
    assert plugin_store.requirements({}) == (("Systems", "Windows, Mac and Linux"),)
    rows = plugin_store.requirements({"systems": ["win32"], "platforms": ["twitch", "kick"],
                                      "needs": ("A microphone", "The internet"), "download": "Model, 32 MB"})
    assert rows == (("Systems", "Windows only"), ("Sign-In", "Twitch or Kick (any one)"),
                    ("Needs", "A microphone\nThe internet"), ("Download", "Model, 32 MB"))
    assert plugin_store.requirements({"needs": "A webcam"})[-1] == ("Needs", "A webcam")


def test_every_store_plugin_has_requirements():
    for plugin in plugin_store.catalog():
        assert plugin.requirements and plugin.requirements[0][0] == "Systems", plugin.id
