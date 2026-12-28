"""(Dew, 0.7 test build 6 log 2026-12-28) right-click menus held the window 1.5 to 3 s: asking whether a card is a
store plugin made the whole store catalog again each time, from the window's thread. The ids are kept per read."""

from sprigcast import plugin_store
from sprigcast.app import settings_dialog


def test_store_plugin_ids_are_made_once_per_read(monkeypatch):
    first = settings_dialog._store_ids()
    made = []
    real = plugin_store.catalog
    monkeypatch.setattr(plugin_store, "catalog", lambda *a, **k: made.append(1) or real(*a, **k))
    assert settings_dialog._store_ids() == first and not made
    monkeypatch.setattr(plugin_store, "_shipped", None)  # the folder read again: so are the ids
    assert settings_dialog._store_ids() == first and made
