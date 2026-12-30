"""(user 2026-12-28, build 6) folding a group left its open card's foot under it: a cut-off sliver. The rows are
measured again once something folds or opens. (One plain Blooms list, 2818: no bloom folders or card feet are
drawn any more, so an old folder's blooms sit in the list, and folding a bloom leaves nothing under it.)"""

import os

import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneFolder


@pytest.mark.parametrize("folded", [False, True])
def test_a_folded_group_keeps_no_foot(tmp_path, monkeypatch, folded):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("FolderFoot")
    QSettings().clear()
    from sprigcast.app.library import ROLE_ROW
    from sprigcast.app.main_window import MainWindow

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        folders=[SceneFolder(id="f1", name="Main Blooms", canvas="horizontal", collapsed=folded)],
        scenes=[Scene(id=f"b{i}", name=f"Bloom {i}", canvas="horizontal", folder="f1") for i in range(7)],
        active_scenes={"horizontal": "b0"})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.resize(1280, 800)
        w.show()
        w._set_mode("build")
        app.processEvents()
        tree = w.scene_tree
        head = tree.topLevelItem(0)
        kids = [head.child(i) for i in range(head.childCount())]
        assert not [k for k in kids if k.data(0, ROLE_ROW) == "folder"]  # the old folder isn't drawn
        assert [k.text(0).lstrip("▶ ") for k in kids if k.data(0, ROLE_ROW) == "bloom"] == [f"Bloom {i}" for i in range(7)]
        end = next(k for k in kids if k.data(0, ROLE_ROW) == "end")
        bloom = next(k for k in kids if k.data(0, ROLE_ROW) == "bloom" and k.childCount())
        for _ in range(2):
            bloom.setExpanded(not bloom.isExpanded())
            for _ in range(5):
                app.processEvents()
            assert tree.visualItemRect(end).height() == 0  # no card foot, folded or open
            add = bloom.child(bloom.childCount() - 1)
            assert (tree.visualItemRect(add).height() > 0) == bloom.isExpanded()
    finally:
        w.close()
