"""(user 2026-12-08 "chat to be resize freely so it can shape to any chat border") Chat's handles shape it freely; let
go, the size it was dragged to becomes its own Width and Height at 100%, so its lines lay out again, never stretched."""

import pytest

pytest.importorskip("PySide6.QtWidgets")

from sprigcast.core.scene import Scene, SceneItem  # noqa: E402


@pytest.fixture
def preview():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.preview import Preview

    p = Preview("main", "Main", (1920, 1080))
    p.scene = Scene(id="b", name="Bloom", canvas="main", items=[SceneItem(source="chat-1", x=100, y=50, scale=1.5,
                                                                          scale_y=0.5)])
    p.sizes = {"chat-1": (480, 640)}
    p.selected_index = 0
    yield p
    p.deleteLater()


def test_let_go_it_lays_itself_out_at_that_size(preview):
    got = []
    preview.reflows = lambda source: source == "chat-1"
    preview.reflowed.connect(lambda *a: got.append(a))
    preview._reflow_selected()
    item = preview.scene.items[0]
    assert got == [("main", "chat-1", 720, 320)]
    assert (item.scale, item.scale_y, item.x, item.y) == (1.0, None, 100, 50)  # same box, drawn at 100%
    assert preview.sizes["chat-1"] == (720, 320)


def test_other_leaves_still_scale(preview):
    got = []
    preview.reflowed.connect(lambda *a: got.append(a))
    preview._reflow_selected()  # reflows: nothing by default
    assert not got and preview.scene.items[0].scale == 1.5


def test_a_cropped_chat_keeps_its_scale(preview):
    preview.reflows = lambda source: True
    preview.scene.items[0].crop = (10, 0, 0, 0)
    preview._reflow_selected()
    assert preview.scene.items[0].scale == 1.5


def test_chat_says_it_reflows():
    from sprigcast.sources.chat import ChatSource

    assert ChatSource.reflows == ("width", "height")
    assert all(k in ChatSource.defaults for k in ChatSource.reflows)
