"""(Petal's Build pop-ups s15, user OK 2026-12-22) The projector's hover bar and right-click: what it shows, size,
on top, full screen, safe zones on vertical canvases, and the pointer."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_hover_bar_and_right_click_change_this_projector(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    from sprigcast.app import projector as pj
    from sprigcast.app.main_window import MainWindow
    from sprigcast.app.menu_look import V1Menu
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080),
                                    Canvas(id="vertical", width=1080, height=1920)],
                          scenes=[Scene(id="b", name="Gaming", canvas="horizontal"),
                                  Scene(id="s", name="Cam", canvas="horizontal", kind="part")],
                          active_scenes={"horizontal": "b"})
    w = MainWindow(col, tmp_path / "scenes.json", tmp_path / "plugins")
    try:
        p = w.open_projector("horizontal", None)
        assert p.host is w and p.bar is None  # the bar only exists once the mouse moves
        p.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, QPointF(10, 10), QPointF(10, 10), Qt.MouseButton.NoButton,
                                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
        assert p.bar is not None and p.bar.isVisible() and p.showing_words() == "Gaming · Horizontal"
        p.set_fit(pj.ORIGINAL)
        assert p.bar.size_pick.words.text() == "Original"
        p.set_pointer_hidden(True)
        assert p.cursor().shape() == Qt.CursorShape.BlankCursor
        menu = V1Menu("", p)
        p.showing_menu(menu)
        words = [a.text() for a in menu.actions()]
        assert "Canvas · Vertical" in words and "A Bloom" in words and "A Sprig" in words
        p.show_instead("bloom", "s", "horizontal")
        app.processEvents()
        assert [q.target for q in w.projectors] == [("bloom", "s")]
        new = w.projectors[0]
        assert new.fit == pj.ORIGINAL and new.pointer_hidden
        new.show_instead("canvas", "vertical", "vertical")
        app.processEvents()
        assert w.projectors[0].vertical()
        for q in list(w.projectors):
            q.close()
    finally:
        w.close()
