"""(user 2026-12-05) "each plugins need better icons along with a better default name": every store plugin's leaf
has its own pack tile, and a new one is named after its plugin in Title Case, never after its words ("Back in")."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def _plugins() -> set[str]:
    """Every store plugin's leaf kind, read from the files (never imported here: a store module imported straight
    stays registered for every later test, and test_plugin_store / test_pngtuber expect a plugin absent until added)."""
    import re

    from sprigcast import plugin_store

    leaf = re.compile(r"""@register\(\s*["'](\w+)["']""")
    named = re.compile(r"""^KIND = ["'](\w+)["']""", re.M)  # most plugins: @register(KIND)
    kinds = set()
    for plugin in plugin_store.catalog():
        text = plugin.file.read_text("utf-8")
        kinds |= set(leaf.findall(text))
        if "@register(KIND)" in text:
            kinds |= set(named.findall(text))
    return kinds


def test_every_plugin_has_its_own_tile():
    from sprigcast.app import icon_pack
    from sprigcast.app.build_stage import KIND_TILES, PLUGIN_TILE, kind_tile

    for kind in _plugins():
        assert kind in KIND_TILES, kind
        name, colour = kind_tile(kind)
        assert name in icon_pack.PATHS and colour in icon_pack.TILE
    assert kind_tile("camera") == KIND_TILES["camera"]

    class Theirs:  # a plugin from the plugins folder: its own icon from the pack, else the plugin leaf
        __module__ = "my_plugin"
        icon = ("star", "violet")

    from sprigcast.core import source

    source._REGISTRY["test_theirs"] = Theirs
    try:
        assert kind_tile("test_theirs") == ("star", "violet")
        Theirs.icon = ("no-such-icon", "violet")
        assert kind_tile("test_theirs") == PLUGIN_TILE
    finally:
        source._REGISTRY.pop("test_theirs")


def test_plugin_leaves_are_named_after_their_plugin(tmp_path):
    from PySide6.QtWidgets import QApplication

    from sprigcast import plugin_store
    from sprigcast.core.source import source_class

    QApplication.instance() or QApplication([])
    wanted = ("break_guard", "ad_break")
    for plugin in plugin_store.catalog():
        if plugin.id in wanted:
            assert plugin_store.install(tmp_path / "plugins", plugin) is None
    try:
        _named_after_plugin(source_class("break_guard"))
    finally:
        for plugin_id in wanted:
            plugin_store.remove(tmp_path / "plugins", plugin_id)


def _named_after_plugin(guard_class):
    from types import SimpleNamespace

    from sprigcast.app.main_window import (
        _name_from,
        name_plugin_leaves,
        plugin_leaf_name,
    )
    from sprigcast.core.scene import SourceConfig

    assert plugin_leaf_name("break_guard") == "Break & End Guard"
    assert plugin_leaf_name("ad_break") == "Ad Break Countdown"
    guard = dict(guard_class.defaults)
    assert _name_from(guard, "Break & End Guard", "break_guard") == "Break & End Guard"
    assert _name_from({"text": "Hello there"}, "Text") == "Hello there"  # a Text leaf still follows its words
    garden = SimpleNamespace(sources=[SourceConfig(id="break_guard-1", kind="break_guard", name="Back in", settings=guard),
                       SourceConfig(id="break_guard-2", kind="break_guard", name="My Breaks", settings=guard),
                       SourceConfig(id="text-1", kind="text", name="Back in", settings={"text": "Back in"})])
    assert name_plugin_leaves(garden) == 1
    assert [s.name for s in garden.sources] == ["Break & End Guard", "My Breaks", "Back in"]
