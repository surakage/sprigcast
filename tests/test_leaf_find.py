"""Find a leaf (user 2026-12-16 "finding everything easily"): a long Leaves list gets a search box and kind chips,
the stack reads On top / At the back, and nothing is rebuilt while filtering."""

import pytest

pytest.importorskip("PySide6.QtWidgets")

LEAVES = [("cam", "camera", "Face Cam"), ("game", "display_capture", "Game"), ("chat", "browser", "Chat"),
          ("logo", "image", "Logo"), ("bg", "image", "Background"), ("words", "text", "Welcome Text"),
          ("cam2", "camera", "Hand Cam")]


def _window(tmp_path, monkeypatch, leaves=LEAVES):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastLeafFindTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id=i, kind=k, name=n) for i, k, n in leaves],
        scenes=[Scene(id="a", name="A", canvas="horizontal"),
                Scene(id="p", name="Gameplay", canvas="horizontal", kind="part",
                      items=[SceneItem(source=i) for i, _k, _n in leaves])],
        active_scenes={"horizontal": "a"},
    )
    w = MainWindow(col, tmp_path / "scenes.json")
    w.resize(1600, 1000)
    w.show()
    w._set_mode("build")
    w.selected_scene_id = "p"
    w._refresh_sources()
    _pump()
    return w


def _pump():
    from PySide6.QtWidgets import QApplication

    for _ in range(3):
        QApplication.processEvents()


def _shown(w):
    return [w.source_list.item(i).data(w_role()) for i in range(w.source_list.count())
            if not w.source_list.item(i).isHidden()]


def w_role():
    from sprigcast.app.build_stage import ROLE_NAME

    return ROLE_NAME


def test_search_and_chips_show_for_a_long_list(tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        f = w.leaf_finder
        assert not f.isHidden() and f.chips["all"].text() == "All 7"
        assert list(f.chips)[1] in ("cameras", "pictures")  # the kinds with most leaves come first
        sizes = w.build_stage.left_split.sizes()  # (0.8) the lists on the left: Blooms on top, Leaves under it
        w.build_stage.left_split.setSizes([200, sum(sizes) - 200])  # room for every row and the words
        _pump()
        w._stack_words()
        # (left column 12-27) the Inside list works out of sight: the tree shows the order, so no On Top words
        assert w.on_top_word.isHidden() and w.at_back_word.isHidden()
        f.field.setText("cam")
        assert _shown(w) == ["Hand Cam", "Face Cam"]
        f.field.clear()
        f.pick("pictures")
        assert _shown(w) == ["Background", "Logo"]
        f.pick("")
        assert len(_shown(w)) == 7
    finally:
        w.close()


def test_kind_words_match_too(tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        w.leaf_finder.field.setText("web page")
        assert _shown(w) == ["Chat"]
    finally:
        w.close()


def test_no_match_says_so(tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        w.leaf_finder.field.setText("zebra")
        _pump()
        assert _shown(w) == [] and not w.no_match.isHidden() and w.source_list.isHidden()
        assert w.on_top_word.isHidden()
    finally:
        w.close()


def test_a_short_list_has_no_search(tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch, LEAVES[:3])
    try:
        assert w.leaf_finder.isHidden()
        assert w.on_top_word.isHidden()  # (left column 12-27) the tree shows the order
    finally:
        w.close()


def test_filter_kept_when_the_list_refreshes(tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        w.leaf_finder.pick("cameras")
        w._refresh_sources()
        assert _shown(w) == ["Hand Cam", "Face Cam"]
    finally:
        w.close()


def test_stack_words_give_way_when_the_list_scrolls(tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        w.resize(1600, 1000)
        _pump()
        sizes = w.build_stage.left_split.sizes()
        w.build_stage.left_split.setSizes([sum(sizes) - 150, 150])  # a short Leaves card: rows come first
        w._stack_words()
        _pump()
        assert w.on_top_word.isHidden() and w.at_back_word.isHidden()
    finally:
        w.close()


def test_more_holds_the_rest(tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        f = w.leaf_finder
        assert not f.more.isHidden() and f.hidden_groups
        group = f.hidden_groups[0]
        f._pick_hidden(group)
        assert group in f.chips and f.chips[group].isChecked()
    finally:
        w.close()


def test_a_narrow_leaves_row_folds_its_three_buttons_into_more():
    """(0.8, Petal pc-08) in the narrow left pane a row's Lock, Settings and Remove fold into one More at the end, so
    the name keeps its room; a wide row keeps the three."""
    from PySide6.QtCore import QRectF

    from sprigcast.app import build_stage

    narrow, wide = QRectF(0, 0, 200, 42), QRectF(0, 0, 300, 42)
    assert build_stage.row_actions(narrow) == ("more",) and len(build_stage.action_rects(narrow)) == 1
    assert build_stage.row_actions(wide) == build_stage.ACTIONS and len(build_stage.action_rects(wide)) == 3
