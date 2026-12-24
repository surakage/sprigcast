"""Live's layout: the Both / Horizontal / Vertical switch, the bloom lists, the header and the short Transitions card."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("LiveLayoutTest")
    QSettings().clear()
    yield app
    QSettings().clear()


def _window(tmp_path, monkeypatch):
    import keyring

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    return MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")


def test_view_switch_shows_one_canvas_bigger_and_the_blooms_follow(app, tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        w._set_mode("live")
        side = w.live_side
        assert side.view_buttons["both"].isChecked() and side.view_group.isVisibleTo(side.stage_bar)
        assert all(w.canvas_columns[c].isVisibleTo(w.splitter) for c in ("horizontal", "vertical"))
        canvases = {w.collection.scene(sid).canvas for sid in w.live_panel.buttons}
        # Version 1: one list for both canvases; a linked twin has no row of its own (its partner's tag says Both)
        assert canvases == {"horizontal"} and any(w.live_panel._twins.values())
        side.view_buttons["vertical"].click()
        assert QSettings().value("live/canvas_view") == "vertical"
        assert not w.canvas_columns["horizontal"].isVisibleTo(w.splitter)
        assert w.canvas_columns["vertical"].isVisibleTo(w.splitter)
        assert {w.collection.scene(sid).canvas for sid in w.live_panel.buttons} == {"vertical"}
        assert side.view_buttons["vertical"].isChecked() and not side.view_buttons["both"].isChecked()
        w._set_mode("build")  # Build keeps its own tab: the Live view doesn't hide what you edit
        assert w.canvas_columns[w.build_canvas].isVisibleTo(w.splitter)
        w._set_mode("live")
        w.collection.canvas("vertical").enabled = False  # one canvas streaming: no choice to make
        w._apply_canvas_view()
        assert not side.view_group.isVisibleTo(side.stage_bar)
        assert w.canvas_columns["horizontal"].isVisibleTo(w.splitter)
    finally:
        w.close()


def test_header_holds_go_live_record_and_the_garden_check(app, tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        side = w.live_side
        assert side.live.accessibleName() == "Go Live" and not side.header_box.isVisible()  # Live only: Build's top bar is for building
        side.set_live(True)
        assert side.live.accessibleName() == "End Stream"
        side.set_live(False)
        w._set_mode("live")
        app.processEvents()  # the top bar lays its widgets out on the next pass
        assert side.header_box.isVisible()
        assert not w.screenshot_button.isVisible()  # Live has Screenshot under the canvases
        shots = []
        monkeypatch.setattr(w, "_screenshot", lambda *a, **k: shots.append(1))
        side.screenshot.click()
        assert shots == [1]
    finally:
        w.close()


def test_transitions_card_is_short_and_says_how_many_rules(app):
    from sprigcast.app.transitions_panel import TransitionsPanel
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, Transition, TransitionRule

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")])
    panel = TransitionsPanel(col.transition, lambda: None, collection=col, compact=True)
    panel.resize(300, 300)
    panel.show()
    assert panel.rules_row.isHidden()  # no rules: no Between blooms row (user 2026-11-25)
    assert panel.form.labelForField(panel.length).text() == "Duration"
    assert panel.kind_pick.text() == "Fade"  # no "Type" label, no ▾ text: a drawn chevron
    col.transition_rules = [TransitionRule(to_scene="a"), TransitionRule(from_scene="a", transition=Transition())]
    panel.show_rule_count()
    assert panel.rules_count.text() == "2 active" and not panel.rules_row.isHidden()
    before = panel.length.value()
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    top = QPointF(panel.length.width() - 10, 4)
    panel.length.mousePressEvent(QMouseEvent(QMouseEvent.Type.MouseButtonPress, top, panel.length.mapToGlobal(QPoint(0, 0)),
                                             Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                             Qt.KeyboardModifier.NoModifier))
    assert panel.length.value() == before + panel.length.singleStep()  # the up chevron
    panel.close()


def test_a_long_bloom_name_takes_two_lines_in_a_narrow_list(app):
    from sprigcast.app.live_panel import BloomTile

    tile = BloomTile("Just Chatting with a very long bloom name")
    tile.wrap = True
    tile.show()
    tile.resize(140, BloomTile.HEIGHT)
    assert tile.height() == BloomTile.TALL  # two lines instead of "Just…"
    first, second = tile._lines(tile._text_width())
    assert first.startswith("Just") and second
    tile.resize(600, tile.height())
    assert tile.height() == BloomTile.HEIGHT  # room again: back to one line
    short = BloomTile("Gaming")
    short.wrap = True
    short.show()
    short.resize(140, BloomTile.HEIGHT)
    assert short.height() == BloomTile.HEIGHT
    tile.close()
    short.close()


def test_a_bloom_tile_draws_a_word_smaller_before_breaking_it(app):
    """Sim PC 2026-11-28, 1024 x 768: "Starting soon" read "Startin / g soon" where the two shapes' tiles stand
    side by side."""
    from PySide6.QtGui import QFontMetrics

    from sprigcast.app.live_panel import BloomTile

    tile = BloomTile("Starting soon")
    tile.wrap = True
    word = QFontMetrics(tile.font()).horizontalAdvance("Starting")
    width = word - 2  # two pixels too narrow for the word at its usual size
    assert tile._name_font(width).pixelSize() < tile.font().pixelSize()
    assert tile._lines(width) == ["Starting", "soon"]
    assert tile._name_font(word + 20).pixelSize() == tile.font().pixelSize()  # with room: its usual size
    plain = BloomTile("Starting soon")  # a tile that doesn't wrap keeps its size and ends in "…"
    assert plain._name_font(width).pixelSize() == plain.font().pixelSize()
    assert tile._lines(word * 0.4)[0] != "Starting"  # far too narrow: broken as before, never drawn tiny


def test_edit_drags_blooms_into_order_without_switching(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from sprigcast.core.scene import Scene

    w = _window(tmp_path, monkeypatch)
    try:
        col = w.collection
        for name in ("Gameplay", "Just chatting"):
            col.scenes.append(Scene(id=name.lower().replace(" ", "-"), name=name, canvas="horizontal"))
        w.show()
        w._set_mode("live")
        panel = w.live_panel
        panel.show_scenes(col)
        box = next(b for b, ids in panel._groups.items() if "gameplay" in ids)
        before = list(panel._groups[box])
        on_air = dict(col.active_scenes)
        panel.edit_button.click()
        assert panel.editing and panel.edit_button.toolTip() == "Done" and panel.edit_button.property("editing")
        QTest.mouseClick(panel.buttons["gameplay"], Qt.MouseButton.LeftButton)  # Edit: a click switches nothing
        app.processEvents()
        assert col.active_scenes == on_air
        panel.move_bloom(box, "just-chatting", 0)  # drag it to the top
        QTest.qWait(20)
        horizontal = [s.id for s in col.scenes_for("horizontal")]
        assert horizontal[0] == "just-chatting" and sorted(horizontal) == sorted(before)
        assert col.active_scenes == on_air  # reordering never changes what's on air
        assert panel.number_order[0] == "just-chatting"  # 1 follows the new order
        assert panel.buttons["just-chatting"].key == ""  # rows show the name only (user 2026-12-04)
        assert panel.editing  # still editing after the lists rebuilt
        panel.edit_button.click()
        assert not panel.editing and not panel.edit_button.property("editing") and panel.edit_button.text() == ""
        assert panel.drop_index(next(iter(panel._groups)), -5) == 0
    finally:
        w.close()


def test_switching_a_canvas_off_centres_the_other_and_gives_it_the_stage(app, tmp_path, monkeypatch):
    """PC, 2026-11-22: with vertical switched off, horizontal stayed leaning right with an empty gap beside it."""
    from PySide6.QtTest import QTest

    w = _window(tmp_path, monkeypatch)
    try:
        w.resize(1920, 1000)  # (0.8: Chat runs the whole height, so the stage needs a wider window for spare room)
        w.show()
        w._set_mode("live")
        QTest.qWait(50)
        h, v = w.previews["horizontal"], w.previews["vertical"]
        assert h.align == "right" and v.align == "left"  # both: they lean together
        assert w.show_canvases("horizontal")
        QTest.qWait(50)
        assert h.align == "center"
        assert w.canvas_columns["horizontal"].width() >= w.splitter.width() - 2  # the whole stage
        assert w.show_canvases("both")
        QTest.qWait(50)
        assert h.align == "right" and v.align == "left"
        assert w.canvas_columns["vertical"].isVisibleTo(w.splitter) and w.canvas_columns["vertical"].width() > 50
        assert w.show_canvases("vertical")  # the other way round too
        QTest.qWait(50)
        assert v.align == "center" and not w.canvas_columns["horizontal"].isVisibleTo(w.splitter)
        assert w.canvas_columns["vertical"].width() >= w.splitter.width() - 2
        assert w.show_canvases("both")
        QTest.qWait(50)
        assert h.align == "right" and v.align == "left"
    finally:
        w.close()


def test_a_huge_one_word_name_is_laid_out_at_once(app):
    """A 100,000 letter name (sent through the Control API) froze the window for good: the long-word branch
    measured the whole name again for every letter it took off (sim PC, 2026-11-28)."""
    import time

    from sprigcast.app.live_panel import BloomTile

    tile = BloomTile("x" * 100_000)
    tile.wrap = True
    began = time.perf_counter()
    tile.resize(140, BloomTile.HEIGHT)
    lines = tile._lines(tile._text_width())
    assert time.perf_counter() - began < 1.0
    assert len(lines) == 2 and lines[1].endswith("…") and len(lines[0]) < 40
    short = BloomTile("Supercalifragilistic" * 2)  # an ordinary long word still breaks where it runs out of room
    short.wrap = True
    short.resize(140, BloomTile.HEIGHT)
    first, rest = short._lines(short._text_width())
    assert first and (first + rest.rstrip("…")).startswith(first) and "Supercalifragilistic".startswith(first[:10])


def test_the_window_fits_a_1024_wide_screen_and_goes_back_when_there_is_room(app, tmp_path, monkeypatch):
    """A 1024x768 screen leaves 1008x688 inside the window's frame: Build and Live each fit in that with a
    narrow layout (user 2026-11-28), and a wider window looks as it always did."""
    from sprigcast.app import build_stage, live_stage

    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        for mode in ("build", "live"):
            w._set_mode(mode)
            w.resize(1008, 688)
            for _ in range(10):
                app.processEvents()
            assert (w.width(), w.height()) == (1008, 688), (mode, w.size(), w.minimumSizeHint())
            assert (w.build_stage if mode == "build" else w.live_stage).narrow
        assert w.build_stage.rail_panel.width() == build_stage.NARROW_LEFT
        # (at least: wider when the Chat card's tabs need it)
        assert w.live_side.width() >= live_stage.NARROW_SIDE and w.live_side.add_place.text() == ""
        # (user 2026-12-22, under 1600 wide) the zoom's − and + rest and the tabs read 16:9 | 9:16 from the start
        assert not w.zoom_control.out.isVisibleTo(w.zoom_control) and w.canvas_tabs.tabText(0) == "16:9"
        assert "Horizontal" in w.canvas_tabs.tabToolTip(0)
        for mode in ("live", "build"):  # a stage hears of the new size when it is the one showing
            w._set_mode(mode)
            w.resize(1440, 860)
            for _ in range(10):
                app.processEvents()
            assert not (w.build_stage if mode == "build" else w.live_stage).narrow
        # (0.8) under 1600 wide Chat is MID_SIDE; Destinations' + is icon-only (V1)
        assert w.live_side.width() == live_stage.MID_SIDE and w.live_side.add_place.text() == ""
        assert not w._tools_level and "16:9" == w.canvas_tabs.tabText(0)  # (still under 1600 wide)
        w.resize(1700, 900)
        for _ in range(10):
            app.processEvents()
        assert not w._tools_level and "Horizontal" == w.canvas_tabs.tabText(0)
        assert w.zoom_control.out.isVisibleTo(w.zoom_control)
        w._set_mode("live")
        for _ in range(10):
            app.processEvents()
        assert w.live_side.width() == live_stage.SIDE_WIDTH
    finally:
        w.close()


def test_a_projector_keeps_its_picture_with_the_previews_off():
    """User 2026-11-28: "when preview is set to be off when live the projector freezes"."""
    from types import SimpleNamespace

    from sprigcast.app.main_window import watched_with_preview_off

    previews = {"horizontal": object(), "vertical": object()}
    watched = frozenset({"horizontal", "vertical", "next:horizontal", "part"})
    assert watched_with_preview_off(watched, previews, []) == {"part"}
    canvas = SimpleNamespace(canvas_id="horizontal", view=None)  # a projector of the canvas
    bloom = SimpleNamespace(canvas_id="vertical", view="projector-1")  # one of a bloom: its own view, not the canvas
    assert watched_with_preview_off(watched, previews, [canvas, bloom]) == {"horizontal", "part"}


def test_both_shape_tabs_stay_whole_when_the_words_run_wider_than_planned(app, tmp_path, monkeypatch):
    """On a 1366x768 laptop at 125% the words came out wider than planned: the tab bar squeezed and its scroll
    arrows covered "Vertical" (Dew's row 48). The tabs never scroll; the row over the canvas (V1) that is still
    too wide without the sizes takes padding off the tabs, then shows their names alone."""
    from sprigcast.app import main_window

    plain = main_window.canvas_tab_text
    monkeypatch.setattr(main_window, "canvas_tab_text",
                        lambda canvas, short=False, bare=False, ratio=False: plain(canvas, short, bare, ratio) + ("" if bare else "  wide  wider  widest  much  wider  still"))
    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        w._set_mode("build")
        w.resize(1008, 688)
        for _ in range(10):
            app.processEvents()
        tabs = w.canvas_tabs
        assert not tabs.usesScrollButtons()
        assert tabs.width() >= tabs.sizeHint().width(), (tabs.width(), tabs.sizeHint().width())
        bar = w.build_stage.tools_bar
        assert bar.needs() <= bar.width()
        # (user 2026-12-22) a window under 1600 wide shows the shapes, 16:9 | 9:16, at every step
        assert [tabs.tabText(i) for i in range(tabs.count())] == ["16:9", "9:16"]
        w.resize(1900, 1000)
        for _ in range(10):
            app.processEvents()
        # (0.8) Bloom › Sprig shares the row now: with these long words the sizes may rest, the names come back
        assert w._tools_level <= 1 and tabs.tabText(0).startswith("Horizontal")
    finally:
        w.close()


def test_the_row_over_the_canvas_keeps_the_sizes_when_there_is_room(app, tmp_path, monkeypatch):
    """With our own words at 1700 wide the tabs keep their names and the zoom its − and +; at 1008 only the
    first steps are taken."""
    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        w._set_mode("build")
        w.resize(1700, 900)
        for _ in range(10):
            app.processEvents()
        assert not w._tools_level and "Horizontal" == w.canvas_tabs.tabText(0)
        w.resize(1008, 688)
        for _ in range(10):
            app.processEvents()
        assert w._tools_level in (0, 1, 2), w._tools_level  # (16:9 | 9:16 and − + resting already save the room)
        assert w.link_button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    finally:
        w.close()


def test_the_vertical_tabs_extra_buttons_fit_a_1024_wide_screen(app, tmp_path, monkeypatch):
    """Vertical adds Link and Safe zones to Build's header: at 1008 wide they pushed Search and Settings off the
    end. Safe zones drops its choice, Link shows its mark, the garden chip shortens: everything stays on."""
    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        w._set_mode("build")
        w.resize(1008, 688)
        w.canvas_tabs.setCurrentIndex(1)
        for _ in range(10):
            app.processEvents()
        assert w.link_button.isVisible() and w.safe_zone_button.text() == "Safe Zones"
        assert w.mode_bar.sizeHint().width() <= w.width(), (w.mode_bar.sizeHint().width(), w._header_level)
        assert w.canvas_tabs.width() >= w.canvas_tabs.sizeHint().width()
        assert w.build_stage.tools_bar.needs() <= w.build_stage.tools_bar.width()
        w.resize(1900, 860)
        for _ in range(10):
            app.processEvents()
        assert w.safe_zone_button.text().startswith("Safe Zones: ") and "·" in w.gardens.chip.text()
        assert w.link_button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    finally:
        w.close()


def test_leaves_heading_names_the_bloom_just_picked(app, tmp_path, monkeypatch):
    """Dew row 62: the Leaves heading kept the bloom picked before and caught up one click later."""
    from PySide6.QtWidgets import QTreeWidgetItemIterator

    from sprigcast.app.main_window import ROLE_ID

    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        w._set_mode("build")
        shows = [s for s in w.collection.scenes if s.kind == "show" and s.canvas == w.build_canvas]
        assert len(shows) >= 2
        for scene in (shows[1], shows[0], shows[1]):
            rows = QTreeWidgetItemIterator(w.scene_tree)
            while rows.value() is not None and rows.value().data(0, ROLE_ID) != scene.id:
                rows += 1
            w.scene_tree.clearSelection()
            rows.value().setSelected(True)
            assert w.selected_scene_id == scene.id
            assert w.build_stage.inside_note.text() == f"in {scene.name}"
    finally:
        w.close()


def test_destinations_is_drawn_again_when_the_password_store_says_a_key_is_not_there(app, tmp_path, monkeypatch):
    """Dew row 71: Destinations said "Twitch · Ready" (the guess that a named key is saved) while Garden check,
    opened after the store was read, said "Needs a stream key"."""
    from sprigcast.output import keys

    monkeypatch.setattr(keys, "_present", {})
    w = _window(tmp_path, monkeypatch)
    try:
        drawn = []
        monkeypatch.setattr(w, "_live_destinations", lambda *a, **k: drawn.append(1))
        assert keys.probably_has_key("twitch/one")
        keys._learned("twitch/one", True)  # as guessed: nothing to draw again
        app.processEvents()
        assert not drawn
        keys._learned("twitch/one", False)
        assert not keys.probably_has_key("twitch/one")
        app.processEvents()
        assert drawn == [1]
        keys._learned("twitch/one", False)
        app.processEvents()
        assert drawn == [1]
    finally:
        w.close()
    assert w._key_learned not in keys.on_learned


def test_a_narrow_bloom_tile_shows_the_whole_name_on_three_lines_and_is_tall_enough_for_them(app):
    """Sim PC row 69: "Soon" was cut off at the bottom of a two-line tile, and on a 1024 x 768 screen (two shapes
    side by side, tiles 98 wide) a name behind an emoji was "🟠 / Startin…"."""
    from PySide6.QtGui import QFontMetricsF

    from sprigcast.app.live_panel import BloomTile

    tile = BloomTile("★ Starting Soon")
    tile.wrap = True
    tile.show()
    tile.resize(98, BloomTile.HEIGHT)
    width = tile._text_width()
    lines = tile._lines(width)
    assert lines == ["★", "Starting", "Soon"] and "…" not in tile._shown_text(width)
    needed = QFontMetricsF(tile._name_font(width)).lineSpacing() * 3
    assert tile.height() >= needed + 8 and tile.height() > BloomTile.TALL
    from PySide6.QtGui import QFontMetrics

    two = max(BloomTile.NARROW, QFontMetrics(tile.font()).horizontalAdvance("★ Starting") + 46 + 4)
    tile.resize(two, tile.height())  # wider: two lines again, at the two-line height
    assert tile._lines(tile._text_width()) == ["★ Starting", "Soon"] and tile.height() == BloomTile.TALL
    tile.close()


def test_a_half_screen_window_fits_with_nothing_cut_off(app, tmp_path, monkeypatch):
    """Version 1 (user 2026-12-02): a window snapped to half of a 1920 screen is 960 wide. Live and Build both fit:
    Clip, Screenshot and Virtual Cam show their icons alone, Build's blooms list narrows, the Transitions card is
    the chip in Blooms' title, and that title row (Blooms, the chip, Edit) stays inside its card."""
    from sprigcast.app import build_stage

    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        for mode in ("live", "build", "live"):
            w._set_mode(mode)
            w.resize(944, 1000)  # 960 less a window frame
            for _ in range(10):
                app.processEvents()
            assert w.width() == 944, (mode, w.minimumSizeHint())
            assert w.mode_bar.sizeHint().width() <= w.width(), (mode, w._header_level)
        stage, side = w.live_stage, w.live_side
        assert stage.small and side.clip.text() == "" and not side.clip.icon().isNull()
        assert not stage.transitions_card.isVisible()
        # (0.8) the chip sits in the slim row over the pictures; Edit stays in Blooms' title
        for part, card in ((w.live_panel.transition_chip, stage.card), (w.live_panel.edit_button, stage.blooms_card)):
            right = part.mapTo(card, part.rect().topRight()).x()
            assert part.isVisible() and right < card.width(), (part.text(), right, card.width())
        assert w.build_stage.rail_panel.width() == build_stage.SMALL_LEFT
        w.resize(1440, 860)
        for _ in range(10):
            app.processEvents()
        assert not stage.small and side.clip.text() == "" and side.clip.accessibleName() == "Clip"
    finally:
        w.close()


def test_the_transition_settings_open_from_the_blooms_chip_on_live(app, tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        w._set_mode("live")
        app.processEvents()
        w._show_transitions_panel()
        app.processEvents()
        card = w.live_stage.transitions_card
        assert card.isVisible() and card.isWindow() and w.live_transitions.isVisibleTo(card)
        card.close()
    finally:
        w.close()


def test_sound_can_be_dragged_narrower_on_a_wide_screen(app, tmp_path, monkeypatch):
    """(user 2026-12-04, "sound cant shrink") Blooms and Destinations stop at their default most until you drag;
    a drag may then make them wider so Sound narrows, and a double-click on a gap brings the defaults back."""
    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        w._set_mode("live")
        w.resize(1900, 1000)
        for _ in range(10):
            app.processEvents()
        stage = w.live_stage
        blooms, sound, where = stage.blooms_card, stage.side.sound_card, stage.side.where_card
        most = blooms.maximumWidth()
        assert most < 1000 and sound.width() > blooms.width()
        before = sound.width()
        widths = [blooms.width() + 300, sound.width() - 300, where.width()]
        stage.set_card_widths(widths)
        for _ in range(10):
            app.processEvents()
        assert sound.width() < before - 200, (sound.width(), before)
        assert blooms.width() > most
        assert sound.width() >= stage.drag_least(sound) - 2
        stage.reset_card_widths()
        for _ in range(10):
            app.processEvents()
        assert blooms.maximumWidth() == most and sound.width() > before - 20
    finally:
        w.close()


def test_a_short_window_with_many_blooms_keeps_the_bottom_cards_inside(app, tmp_path, monkeypatch):
    """(Dew, build 22 on the PC: 1083 x 644 inside, 8 blooms) Blooms asked 300 for its whole list and all three
    bottom cards ran past the window's bottom edge: a short window's row gives way to the canvases and Chat, down to
    what Sound needs, and Blooms' list scrolls."""
    w = _window(tmp_path, monkeypatch)
    try:
        w.show()
        canvases = [c.id for c in w.collection.canvases if c.enabled]
        for i in range(8):
            w._new_blooms(f"Bloom {i}", w.build_canvas, canvases)
            w._refresh_all()
        w._set_mode("live")
        stage = w.live_stage
        for size in ((1083, 644), (1083, 600)):
            w.resize(*size)
            for _ in range(10):
                app.processEvents()
            bottom = stage.bottom.mapTo(stage, stage.bottom.rect().bottomLeft()).y()
            assert bottom <= stage.height(), (size, bottom, stage.height())
            sound = stage.side.sound
            assert sound.mapTo(stage, sound.rect().bottomLeft()).y() <= stage.height()
        w.resize(1352, 900)
        for _ in range(10):
            app.processEvents()
        assert stage.bottom.height() >= 220  # room again: the row as tall as before
    finally:
        w.close()


def test_the_shape_tabs_say_their_names_and_their_shapes_only_when_nothing_else_fits():
    """User OK 2026-12-22 (Build screen): the size moved to the canvas's chip; tabs read 16:9 | 9:16 only when tight."""
    from types import SimpleNamespace

    from sprigcast.app.main_window import aspect_mark, canvas_tab_text

    wide, tall = SimpleNamespace(id="horizontal", width=1920, height=1080), SimpleNamespace(id="vertical", width=1080, height=1920)
    assert canvas_tab_text(wide) == "Horizontal" and canvas_tab_text(tall, short=True) == "Vertical"
    assert canvas_tab_text(wide, ratio=True) == "16:9" and canvas_tab_text(tall, ratio=True) == "9:16"
    assert aspect_mark(1366, 768) == "16:9" and aspect_mark(1000, 370) == ""
    assert canvas_tab_text(SimpleNamespace(id="horizontal", width=1000, height=370), ratio=True) == "Horizontal"
