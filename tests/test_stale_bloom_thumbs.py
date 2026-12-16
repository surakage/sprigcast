"""(Maple, 0.6 test build 4) a bloom's tile kept an old picture after the bloom changed: a picture notes what the
bloom held (THUMB_KEY); one that no longer matches is dropped, at start and after an edit, never shown wrong."""
import pytest


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_a_changed_bloom_loses_its_old_picture(qapp, tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtGui import QImage

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import THUMB_KEY, MainWindow
    from sprigcast.core.scene import SceneItem, SourceConfig

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("StaleThumbs")
    QSettings().clear()
    col = load_collection(tmp_path / "scenes.json")
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        shown = {p.scene.id for p in w.previews.values() if getattr(p, "scene", None) is not None}
        bloom = next(s for s in col.scenes if s.kind == "show" and s.id not in shown)
        picture = QImage(32, 18, QImage.Format.Format_RGB32)
        picture.fill(0xFF8800)
        picture.setText(THUMB_KEY, w._bloom_key(bloom.id))
        w.live_panel.set_thumb(bloom.id, picture)
        w._forget_stale_thumbs()
        assert bloom.id in w.live_panel.thumbs  # unchanged: kept

        w._save_thumbs()  # kept on close, with its note
        saved = QImage(str(w._thumbs_dir() / f"{bloom.id}.png"))
        assert saved.text(THUMB_KEY) == w._bloom_key(bloom.id)

        col.sources.append(SourceConfig(id="yellow", kind="color", name="Yellow", settings={"color": "#ffd800"}))
        bloom.items.append(SceneItem(source="yellow"))
        w._forget_stale_thumbs()
        assert bloom.id not in w.live_panel.thumbs  # changed: no picture rather than the old one

        w.live_panel.thumbs.clear()
        w._load_thumbs()
        wait_for_thumbs(w)  # the saved one is older than the bloom now
        assert bloom.id not in w.live_panel.thumbs
    finally:
        w.close()


def wait_for_thumbs(w, seconds: float = 5.0) -> None:
    """_load_thumbs reads on a worker (Dew, build 16): wait until its pictures reached the window."""
    import time

    from PySide6.QtWidgets import QApplication

    end = time.monotonic() + seconds
    while getattr(w, "_thumbs_done", 0) != getattr(w, "_thumbs_round", 0) and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)
