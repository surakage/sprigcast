"""(user 2026-12-09) filters added in the Filters window show in the open sound pop-up's Filters card at once,
not only after Done and opening it again."""
import pytest


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_sound_pop_lists_new_filters_while_open(qapp, tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings

    from sprigcast.app import main_window as mw
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.app.sound_pop import SoundPop
    from sprigcast.core.scene import Filter, SourceConfig

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("FiltersCardLive")
    QSettings().clear()
    col = load_collection(tmp_path / "scenes.json")
    col.sources.append(SourceConfig(id="phone", kind="browser", name="Phone Screen", settings={"url": "about:blank"}))
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        config = col.source("phone")
        w._sound_pop = SoundPop(w._sound_item(config), lambda *a: None, lambda *a: None, None, w)
        assert w._sound_pop.tune.filters.isVisibleTo(w._sound_pop)  # "None yet"

        def filters_window(dialog):  # the streamer adds two filters, each edit calling its on_change
            config.filters.append(Filter(id="f1", kind="compressor", name="Compressor"))
            dialog._on_change(save=False)
            assert w._sound_pop.tune.filter_rows.count() == 1  # shown before the window closes
            config.filters.append(Filter(id="f2", kind="limiter", name="Limiter"))
            dialog._on_change(save=True)
            return True

        monkeypatch.setattr(mw, "modal", filters_window)
        w._open_filters("phone", "audio")
        assert w._sound_pop.tune.filter_rows.count() == 2
        assert not w._sound_pop.tune.filters.isVisibleTo(w._sound_pop)
    finally:
        w._sound_pop = None
        w.close()
