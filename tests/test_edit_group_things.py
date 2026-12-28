"""(user 2026-12-28, 0.7 test build 6: "i cant select any of these" / "i literally cant edit any of the sprigs") a
group sprig's things in a bloom that isn't on air: picking one opens the group in place in that bloom and picks the
thing, as in the bloom on air."""

import os

import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


@pytest.mark.parametrize("on_air", ["jc", "brb"])
def test_a_groups_thing_is_picked_in_any_bloom(tmp_path, monkeypatch, on_air):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("EditGroupThings")
    QSettings().clear()
    from sprigcast.app.library import ROLE_ID, ROLE_ROW
    from sprigcast.app.main_window import MainWindow

    def item(s, **k):
        return SceneItem(source=s, x=0, y=0, width=400, height=300, **k)

    things = [SourceConfig(id=f"t{i}", kind="color", name=f"Thing {i}", settings={"color": "#112233"})
              for i in range(3)]
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=things + [SourceConfig(id="s_brb", kind="scene", name="Be Right Back", settings={"scene": "pbrb"})],
        scenes=[Scene(id="pbrb", name="Be Right Back", canvas="horizontal", kind="part",
                      items=[item(f"t{i}", locked=True) for i in range(3)]),
                Scene(id="brb", name="Be Right Back", canvas="horizontal", items=[item("s_brb")]),
                Scene(id="jc", name="Just Chatting", canvas="horizontal")],
        active_scenes={"horizontal": on_air})
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.resize(1280, 800)
        w.show()
        w._set_mode("build")
        w._pick_bloom("brb")
        app.processEvents()
        w._refresh_kids()
        app.processEvents()
        tree = w.scene_tree
        rows, todo = [], [tree.invisibleRootItem()]
        while todo:
            it = todo.pop()
            for i in range(it.childCount()):
                rows.append(it.child(i))
                todo.append(it.child(i))
        thing = next(r for r in rows if r.data(0, ROLE_ROW) == "inner" and r.data(0, ROLE_ID) == "t1")
        tree.setCurrentItem(thing)
        for _ in range(10):
            app.processEvents()
        assert w.in_place is not None and w.in_place[1] == "brb"  # still in Be Right Back, its group open in place
        assert w._item() is not None and w._item().source == "t1"  # the thing is picked: its settings show
        assert col.active_scenes["horizontal"] == on_air  # Build put nothing on air
    finally:
        w.close()
