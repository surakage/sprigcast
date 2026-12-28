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


def test_a_plugins_tools_entry_is_a_button_on_its_card(monkeypatch):
    """(user 12-27 "the cards") Tools › Plugins is one row; a plugin's own entry (register_tool) is on its card."""
    import types

    monkeypatch.setattr(plugin_hooks, "_TOOLS", [])
    mine = types.ModuleType("sprigcast_plugin_my_game")
    exec("def open_it(api):\n    api.append('opened')", mine.__dict__)
    import sys

    monkeypatch.setitem(sys.modules, "sprigcast_plugin_my_game", mine)
    plugin_hooks.register_tool("My Game", mine.open_it)
    plugin_hooks.register_tool("Not Mine", lambda api: None)
    from sprigcast.app.plugins_window import plugin_tools

    assert [label for label, _ in plugin_tools("my_game")] == ["My Game"]
    assert plugin_tools("other") == []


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
