"""(Maple, Mac 0.7-3) SprigCast › Settings… in the Mac app menu was greyed: on a Mac, File holds a Settings… with the
Preferences role (Qt moves it to the app menu), opening Settings as the gear does."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_mac_has_a_live_settings_item(tmp_path, monkeypatch):
    from PySide6.QtGui import QAction

    monkeypatch.setattr(sys, "platform", "darwin")
    from test_add_menu import _window

    col, w = _window(tmp_path, monkeypatch)
    try:
        opened = []
        monkeypatch.setattr(w, "_open_settings", lambda *a, **k: opened.append(a))
        found = [a for top in w.menuBar().actions() if top.menu() for a in top.menu().actions()
                 if a.menuRole() == QAction.MenuRole.PreferencesRole]
        assert len(found) == 1 and found[0].isEnabled()
        found[0].trigger()
        assert opened
    finally:
        w.close()
