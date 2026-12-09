"""(Poppy 2026-12-09) a plugin pop-up's tab column never runs past the card: Alerts' All Alerts pill had seven
tabs needing 520 px in a 500 px column, and the column was made that wide, cut at the card's right edge."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def test_alerts_tabs_stay_inside_their_column(monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    from sprigcast.app.settings_dialog import SettingsDialog, _FitTabs
    from sprigcast.app.source_preview import SampleGrab
    from sprigcast.core.source import Source
    from sprigcast.store import alerts

    cls = next(c for c in vars(alerts).values() if isinstance(c, type) and issubclass(c, Source)
               and c.__module__ == alerts.__name__ and getattr(c, "defaults", None) is not None)
    d = SettingsDialog("Alerts", dict(cls.defaults), dict(cls.defaults), None, cls=cls, grab=SampleGrab(cls))
    d.show()
    for _ in range(30):
        app.processEvents()
    d._steady_size()
    try:
        tabs = d.tabs
        assert tabs.width() <= tabs.maximumWidth()
        for inner in [tabs, *tabs.findChildren(_FitTabs)]:
            for i in range(inner.count()):
                assert inner.widget(i).minimumSizeHint().width() <= tabs.maximumWidth(), inner.tabText(i)
    finally:
        d.close()
