"""Plugin hooks for a Tools menu entry and sound levels (plugin_hooks.register_tool, register_level_watcher)."""

import pytest

from sprigcast import plugin_hooks

pytest.importorskip("PySide6.QtWidgets")


def test_level_watchers_get_levels_and_a_failing_one_is_dropped(monkeypatch):
    monkeypatch.setattr(plugin_hooks, "_LEVEL_WATCHERS", [])
    heard = []

    def watch(api, levels):
        heard.append(levels)

    plugin_hooks.register_level_watcher(watch)
    plugin_hooks.register_level_watcher(watch)  # loaded again: still one
    plugin_hooks.levels_heard(None, {"mic": (-10.0, -12.0)})
    assert heard == [{"mic": (-10.0, -12.0)}]

    def broken(api, levels):
        raise ValueError("oops")

    plugin_hooks.register_level_watcher(broken)
    plugin_hooks.levels_heard(None, {})
    assert broken not in plugin_hooks._LEVEL_WATCHERS and watch in plugin_hooks._LEVEL_WATCHERS


def test_tools_entries_are_listed_a_to_z_once(monkeypatch):
    monkeypatch.setattr(plugin_hooks, "_TOOLS", [])
    plugin_hooks.register_tool("Zebra…", lambda api: None)
    plugin_hooks.register_tool("Apple…", lambda api: None)
    plugin_hooks.register_tool("Zebra…", lambda api: None)
    assert [label for label, _ in plugin_hooks.tools()] == ["Apple…", "Zebra…"]


def test_the_tools_menu_shows_plugin_entries(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    monkeypatch.setattr(plugin_hooks, "_TOOLS", [])
    ran = []
    plugin_hooks.register_tool("My window…", lambda api: ran.append(api))
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    try:
        w._plugins_menu.aboutToShow.emit()
        w._plugins_menu.aboutToShow.emit()  # filled again, not twice
        actions = [a for a in w._plugins_menu.actions() if a.text() == "My window…"]
        assert len(actions) == 1
        actions[0].trigger()
        assert ran == [w.api]
        # (Dew, 0.7 test build 4) an entry Qt already deleted: no error, and the plugin's entry comes back
        import shiboken6

        shiboken6.delete(actions[0])
        plugin_hooks.register_tool("Another window…", lambda api: None)
        w._plugins_menu.aboutToShow.emit()
        names = [a.text() for a in w._plugins_menu.actions()]
        assert names.count("My window…") == 1 and names.count("Another window…") == 1
        # (Lichen, 0.7 build 5: one more of each every time Tools opened) the entries are found in the menu itself,
        # so even when the list kept aside loses track of them, and the plugin loads again, none is left twice
        for _ in range(5):
            w._plugin_tool_actions = []
            plugin_hooks.register_tool("My window…", lambda api: None)
            w._plugins_menu.aboutToShow.emit()
        names = [a.text() for a in w._plugins_menu.actions()]
        assert names.count("My window…") == 1 and names.count("Another window…") == 1
    finally:
        w.close()


def test_plugin_uses_and_failures_are_logged(caplog):
    """(user 2026-12-25 "make sure all plug-ins submit log entries if used") a plugin's Tools entry, right-click
    entry and chat event each write a line when used, and the error when they fail."""
    import logging

    from sprigcast import plugin_hooks

    def broken(api):
        raise RuntimeError("boom")

    plugin_hooks.register_tool("Broken Tool…", broken)
    run = dict(plugin_hooks.tools())["Broken Tool…"]
    with caplog.at_level(logging.INFO, logger="sprigcast.plugin_hooks"):
        run(None)
    words = caplog.text
    assert "plugin tool: Broken Tool…" in words and "plugin tool 'Broken Tool…' failed" in words

    picked = []
    menu = []
    add = plugin_hooks._logged(lambda label, cb: menu.append((label, cb)), "right-click entry")
    add("Spin", lambda: picked.append(1))
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="sprigcast.plugin_hooks"):
        menu[0][1]()
    assert picked == [1] and "plugin right-click entry: Spin" in caplog.text

    def watcher(api, message):
        raise ValueError("bad event")

    plugin_hooks.register_event_watcher(watcher)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="sprigcast.plugin_hooks"):
        plugin_hooks.event_heard(None, type("M", (), {"kind": "follow"})())
    assert "a follow event failed" in caplog.text
    plugin_hooks._EVENT_WATCHERS[:] = [w for w in plugin_hooks._EVENT_WATCHERS if w[0] is not watcher]
    plugin_hooks._TOOLS[:] = [t for t in plugin_hooks._TOOLS if t[0] != "Broken Tool…"]
