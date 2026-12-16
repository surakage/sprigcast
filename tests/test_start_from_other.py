"""Start From Horizontal (user 2026-12-16, faster setup): an empty layout of a sprig, whose other canvas has leaves,
gets a button on its empty card that brings them over, placed as there and fitted to this shape."""

import pytest

pytest.importorskip("PySide6.QtWidgets")


def _window(tmp_path, monkeypatch, vertical_items=()):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastStartFromTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="cam", kind="color", name="Cam", settings={"color": "#ff0000ff"}),
                 SourceConfig(id="bg", kind="color", name="Back", settings={"color": "#00ff00ff"})],
        scenes=[Scene(id="a", name="A", canvas="horizontal"),
                Scene(id="p", name="Frame", canvas="horizontal", kind="part",
                      items=[SceneItem(source="bg"), SceneItem(source="cam", x=1400, y=700, scale=0.25)]),
                Scene(id="pv", name="Frame", canvas="vertical", kind="part", shape_of="p",
                      items=[SceneItem(source=s) for s in vertical_items])],
        active_scenes={"horizontal": "a"},
    )
    w = MainWindow(col, tmp_path / "scenes.json")
    w._set_mode("build")
    w.selected_scene_id = "pv"
    return col, w


def test_button_brings_the_leaves_over(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch)
    try:
        layout = col.scene("pv")
        assert w._start_from_words(layout) == "Start From Horizontal"
        w._fill_from_other()
        assert [i.source for i in layout.items] == ["bg", "cam"]
        cam = layout.items[1]
        assert 0 <= cam.x < 1080 and 0 <= cam.y < 1920  # fitted to the tall canvas
        assert w._start_from_words(layout) is None  # not empty any more
    finally:
        w.close()


def test_no_button_when_it_has_leaves_or_the_other_is_empty(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch, ("cam",))
    try:
        assert w._start_from_words(col.scene("pv")) is None
        col.scene("p").items = []
        col.scene("pv").items = []
        assert w._start_from_words(col.scene("pv")) is None
    finally:
        w.close()


def test_the_card_button_is_clicked(tmp_path, monkeypatch):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.preview import Preview

    QApplication.instance() or QApplication([])
    p = Preview("vertical", "Vertical", (1080, 1920))
    p.resize(500, 700)
    p.hint = ("Empty sprig", "+ Add a camera")
    p.hint_button = "Start From Horizontal"
    p.grab()  # paints the card
    assert isinstance(p._hint_button_rect, QRectF)
    got = []
    p.hint_clicked.connect(got.append)
    at = p._hint_button_rect.center()
    p.mousePressEvent(QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(at), QPointF(at),
                                  Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    assert got == ["vertical"]
