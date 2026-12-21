"""(user 2026-12-21 "pressing fit and fill grows the leaf, center does nothing and align does nothing" on an Alerts
card; "the toolbar works normally just not for this") a plugin's card fills its own sprig, cut to hug it: the leaf
quick bar places it on the whole canvas the open sprig shows, and the hug follows it into the bloom."""
import pytest

pytest.importorskip("PySide6.QtWidgets")

from sprigcast.core.scene import Canvas, PART_KIND, Scene, SceneCollection, SourceConfig  # noqa: E402


def _bb(item, size):
    pts = item.box(size)
    xs, ys = [a for a, _ in pts], [b for _, b in pts]
    return round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))


@pytest.fixture
def window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("CardQuickBar")
    QSettings().clear()
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          sources=[SourceConfig(id="al", kind="color", name="Alerts",
                                                settings={"width": 900, "height": 220})],
                          scenes=[Scene(id="b", name="B", canvas="horizontal")], active_scenes={"horizontal": "b"})
    sprig = col.own_sprig(col.scene("b"), "al", (900, 220), "Alerts", "top_right", height_share=0.2)
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(col, tmp_path / "s.json")
    placed = col.scene("b").items[-1]
    w.source_sizes = {"al": (900, 220), placed.source: (1920, 1080)}
    w.last_bloom_id = "b"
    w.selected_scene_id = sprig.id
    w._refresh_scenes(); w._refresh_sources(); w._show_part_editor(); app.processEvents()
    w.source_list.setCurrentRow(0); app.processEvents()
    assert w._item() is sprig.items[0]
    yield w, placed, sprig.items[0]
    w.close()
    QSettings().clear()


def test_center_and_align_move_the_card_on_the_canvas(window):
    w, placed, leaf = window
    assert col_kind(w, placed) == PART_KIND and placed.crop != (0, 0, 0, 0)
    w._on_quick_action("horizontal", "center")
    l, t, r, b = _bb(leaf, (900, 220))
    assert abs((l + r) / 2 - 960) <= 2 and abs((t + b) / 2 - 540) <= 2
    assert w.collection.hug_cards({"al": (900, 220)})  # the bloom's place follows the card
    l, t, r, b = _bb(placed, (1920, 1080))
    assert abs((l + r) / 2 - 960) <= 4 and abs((t + b) / 2 - 540) <= 4
    w._on_quick_action("horizontal", "align:left")
    w._on_quick_action("horizontal", "align:bottom")
    l, t, r, b = _bb(leaf, (900, 220))
    assert l == 0 and b == 1080


def test_fit_and_fill_size_it_once(window):
    w, _placed, leaf = window
    w._on_quick_action("horizontal", "fit")
    once = _bb(leaf, (900, 220))
    assert (once[0], once[2]) == (0, 1920) and once[1] >= 0 and once[3] <= 1080
    w._on_quick_action("horizontal", "fit")
    assert _bb(leaf, (900, 220)) == once  # pressed again: no growing
    w._on_quick_action("horizontal", "fill")
    assert all(abs(a - e) <= 4 for a, e in zip(_bb(leaf, (900, 220)), (0, 0, 1920, 1080)))


def col_kind(w, item):
    return w.collection.source(item.source).kind
