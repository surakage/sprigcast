"""Shows and parts: the model rules and the GPU drawing a part inside scenes on both canvases."""

from pathlib import Path

import numpy as np
import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36), Canvas(id="v", width=36, height=64)],
        sources=[
            SourceConfig(id="red", kind="color", name="Red", settings={"color": "#ff0000ff", "width": 8, "height": 8}),
            SourceConfig(id="cam", kind="scene", name="Cam frame", settings={"scene": "p-cam"}),
            SourceConfig(id="cam2", kind="scene", name="Cam frame", settings={"scene": "p-cam"}),
            SourceConfig(id="inner", kind="scene", name="Badge", settings={"scene": "p-badge"}),
        ],
        scenes=[
            Scene(id="show-h", name="Gaming", canvas="h", items=[SceneItem(source="cam")]),
            Scene(id="show-v", name="Gaming (v)", canvas="v", items=[SceneItem(source="cam2", scale=0.5)]),
            Scene(id="p-cam", name="Cam frame", canvas="h", kind="part",
                  items=[SceneItem(source="red", x=0, y=0), SceneItem(source="inner")]),
            Scene(id="p-badge", name="Badge", canvas="h", kind="part"),
        ],
        active_scenes={"h": "show-h", "v": "show-v"},
    )


def test_shows_and_parts_are_separate():
    col = _collection()
    assert [s.id for s in col.scenes_for("h")] == ["show-h"]
    assert {p.id for p in col.parts()} == {"p-cam", "p-badge"}
    assert {s.id for s in col.part_uses("p-cam")} == {"show-h", "show-v"}
    assert [p.id for p in col.part_order()] == ["p-badge", "p-cam"]  # inner part first
    col.set_active("p-cam")
    assert col.active_scenes["h"] == "show-h"  # a part never goes on air by itself


def test_cycles_are_detected():
    col = _collection()
    badge = col.scene("p-badge")
    assert col.contains(col.scene("p-cam"), "p-badge")
    assert not col.contains(badge, "p-cam")
    col.sources.append(SourceConfig(id="loop", kind="scene", name="Cam frame", settings={"scene": "p-cam"}))
    badge.items.append(SceneItem(source="loop"))
    assert col.contains(badge, "p-cam") and col.contains(col.scene("p-cam"), "p-cam")
    col.part_order()  # must not recurse forever


def test_part_cannot_be_active():
    with pytest.raises(ValueError):
        SceneCollection(
            canvases=[Canvas(id="h", width=64, height=36)],
            scenes=[Scene(id="p", name="P", canvas="h", kind="part")],
            active_scenes={"h": "p"},
        )


moderngl = pytest.importorskip("moderngl")


@pytest.fixture(scope="module")
def compositor():
    from sprigcast.render.compositor import Compositor

    try:
        comp = Compositor()
    except Exception as exc:
        pytest.skip(f"no OpenGL context: {exc}")
    yield comp
    comp.release()


def test_part_drawn_inside_scenes_on_both_canvases(compositor):
    col = _collection()
    part = col.scene("p-cam")
    compositor.upload("red", np.full((8, 8, 4), (255, 0, 0, 255), dtype=np.uint8))
    sizes = {"red": (8, 8), "cam": (64, 36), "cam2": (64, 36), "inner": (64, 36)}
    compositor.parts = {}
    tex = compositor.render_part("p-cam", (64, 36), part, sizes)
    compositor.parts = {("cam", "h"): tex, ("cam2", "v"): tex}
    h, v = col.canvas("h"), col.canvas("v")
    compositor.render(h, col.scene("show-h"), sizes)
    img = np.frombuffer(compositor.read("h"), dtype=np.uint8).reshape(36, 64, 4)
    assert tuple(img[4, 4][:3]) == (255, 0, 0)  # the part's red square
    assert tuple(img[20, 40][:3]) == (0, 0, 0)  # transparent part area shows the canvas behind
    compositor.render(v, col.scene("show-v"), sizes)
    img = np.frombuffer(compositor.read("v"), dtype=np.uint8).reshape(64, 36, 4)
    assert tuple(img[2, 2][:3]) == (255, 0, 0)  # same part at half size on the vertical canvas
    assert tuple(img[6, 6][:3]) == (0, 0, 0)
    compositor.parts = {}


def test_half_transparent_part_keeps_its_color(compositor):
    col = _collection()
    compositor.upload("red", np.full((8, 8, 4), (255, 0, 0, 128), dtype=np.uint8))
    sizes = {"red": (8, 8), "cam": (64, 36), "inner": (64, 36)}
    compositor.parts = {}
    tex = compositor.render_part("p-cam", (64, 36), col.scene("p-cam"), sizes)
    compositor.parts = {("cam", "h"): tex}
    compositor.render(col.canvas("h"), col.scene("show-h"), sizes)
    img = np.frombuffer(compositor.read("h"), dtype=np.uint8).reshape(36, 64, 4)
    assert abs(int(img[4, 4][0]) - 128) <= 3  # 50% red over black, not darkened twice
    compositor.parts = {}


def test_engine_renders_parts_once_and_feeds_the_part_editor(compositor):
    from sprigcast.render.engine import Engine

    col = _collection()
    engine = Engine(col)
    engine.wait_free = False  # read what was just drawn (the tick-late reads: test_nv12)
    engine._sync_sources(compositor)
    assert engine._sources["cam"].size == (64, 36)  # the part's canvas size
    calls = []
    original = compositor.render_part
    compositor.render_part = lambda *a, **k: calls.append(a[0]) or original(*a, **k)
    try:
        engine.editing_part = "p-cam"
        engine._tick(compositor, 1.0)
    finally:
        compositor.render_part = original
    assert calls == ["p-badge", "p-cam"]  # each once, inner first, though p-cam is used on both canvases
    frame = engine.frames["h"].take()
    img = np.frombuffer(frame.data, dtype=np.uint8).reshape(36, 64, 4)
    assert img[4, 4][0] > 200 and img[4, 4][1] < 50  # red from inside the part
    part_frame = engine.part_frames.take()
    assert part_frame is not None and part_frame.canvas_id == "part:p-cam"
    for source in engine._sources.values():
        source.stop()
    compositor.parts = {}


def test_sprigs_are_drawn_only_on_ticks_that_draw_something(compositor):
    """Mac, V1 build 7 (2026-12-05): Python's engine drew every sprig 60 times a second while nothing was live and
    the previews were copied 15-30 times: the 2018 MacBook Pro's graphics card sat at 100% at rest."""
    import types

    from sprigcast.render.engine import Engine

    col = _collection()
    engine = Engine(col)
    engine.wait_free = False
    engine.preview_fps = 15
    engine._sync_sources(compositor)
    calls = []
    original = compositor.render_part
    compositor.render_part = lambda *a, **k: calls.append(a[0]) or original(*a, **k)
    try:
        for n in range(60):  # one second at 60 a second, previews at 15
            engine._tick(compositor, 1.0 + n / 60)
        assert 15 <= calls.count("p-cam") <= 17, calls.count("p-cam")
        calls.clear()
        engine.previews = set()  # no preview shown, nothing live: no sprig drawn
        for n in range(60):
            engine._tick(compositor, 3.0 + n / 60)
        assert calls == []
        cam = types.SimpleNamespace(tap_fps=30)
        engine._taps["h"] = [(types.SimpleNamespace(__self__=cam), None)]  # a 30 fps tap on a 60 fps canvas
        for n in range(60):
            engine._tick(compositor, 5.0 + n / 60)
        assert 29 <= calls.count("p-cam") <= 31, calls.count("p-cam")
    finally:
        compositor.render_part = original
        for source in engine._sources.values():
            source.stop()
        compositor.parts = {}


def test_part_shapes_model():
    col = _collection()
    part = col.scene("p-cam")
    col.sources.append(SourceConfig(id="box", kind="color", name="Box", settings={"width": 16, "height": 9}))
    part.items.append(SceneItem(source="box", x=48, y=0))  # top-right corner of the 64x36 layout
    shape = col.add_shape(part, "v", "p-cam-v", sizes={"box": (16, 9), "red": (8, 8)})
    assert shape.shape_of == "p-cam" and shape.kind == "part" and shape.canvas == "v"
    assert col.add_shape(part, "v", "again") is shape  # one layout per canvas
    assert col.parts() == [part, col.scene("p-badge")] and shape in col.part_scenes()
    assert col.shape_for(part, "v") is shape and col.shape_for(part, "h") is part
    assert col.shape_for(col.scene("p-badge"), "v").id == "p-badge"  # no vertical layout: main one
    box = next(i for i in shape.items if i.source == "box")
    assert box.scale == pytest.approx(36 / 64)  # the smaller ratio
    assert box.x + 16 * box.scale == pytest.approx(36) and box.y == pytest.approx(0)  # still top-right
    nested = [i for i in shape.items if col.source(i.source).kind == "scene"]
    assert nested and nested[0].source != "inner"  # the nested part got its own placement
    assert col.main_part(shape) is part and col.shapes(shape) == [part, shape]
    # a part used by both of another part's shapes counts that part once
    assert col.part_uses("p-badge") == [part]
    # cycles through a shape: the badge can't take the cam frame, since the frame's vertical layout holds it
    assert col.contains(col.scene("p-badge"), "p-cam") is False
    assert col.contains(shape, "p-badge") and col.contains(part, "p-cam-v")
    # the vertical show's placement was fitted for the 64x36 layout; now it fits the 36x64 one
    placement = col.scene("show-v").items[0]
    assert placement.scale == pytest.approx(0.5 / (36 / 64))
    SceneCollection.model_validate(col.model_dump())  # saves and loads
    col.remove_shape(shape)
    assert col.shapes(part) == [part] and placement.scale == pytest.approx(0.5)
    assert not any(s.settings.get("scene") == "p-badge" and s.id != "inner" for s in col.sources)


def test_each_canvas_gets_its_own_layout(compositor):
    from sprigcast.render.engine import Engine

    col = _collection()
    col.scene("p-cam").items = [SceneItem(source="red", x=0, y=0)]
    col.add_shape(col.scene("p-cam"), "v", "p-cam-v")
    col.scene("p-cam-v").items = [SceneItem(source="red", x=28, y=56)]  # bottom-right in the vertical layout
    col.scene("show-v").items = [SceneItem(source="cam2", scale=0.5)]
    engine = Engine(col)
    engine.wait_free = False  # read what was just drawn (the tick-late reads: test_nv12)
    engine._sync_sources(compositor)
    assert engine._sources["cam"].size == (64, 36) and engine._sources["cam2"].size == (36, 64)
    calls = []
    original = compositor.render_part
    compositor.render_part = lambda *a, **k: calls.append(a[0]) or original(*a, **k)
    try:
        engine._tick(compositor, 1.0)
    finally:
        compositor.render_part = original
    assert sorted(calls) == ["p-cam", "p-cam-v"]
    v = np.frombuffer(engine.frames["v"].take().data, dtype=np.uint8).reshape(64, 36, 4)
    # show-v draws the vertical layout at half scale: red at (14..18, 28..32), nothing at the top-left
    assert v[30, 16][0] > 200 and v[2, 2][0] < 50
    h = np.frombuffer(engine.frames["h"].take().data, dtype=np.uint8).reshape(36, 64, 4)
    assert h[4, 4][0] > 200
    for source in engine._sources.values():
        source.stop()
    compositor.parts = {}


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_main_window_parts(app, tmp_path, monkeypatch):
    """Make a part, place it in a show on each canvas, open it in the part editor, then remove it."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import message as msgbox

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("PartsTest")
    QSettings().clear()
    from sprigcast.app import new_sprig

    monkeypatch.setattr(new_sprig, "ask", lambda *a, **k: new_sprig.SprigChoice("Webcam frame", ["horizontal"]))
    monkeypatch.setattr(msgbox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    col = load_collection(tmp_path / "scenes.json")
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.show()
        w._add_part()
        part = w._scene()
        assert part.kind == "part" and part.name == "Webcam frame"
        # (user 2026-12-09) made on the vertical side: " (Vertical)" at the end, never twice
        assert w._tall_name("Starting Soon", "vertical") == "Starting Soon (Vertical)"
        assert w._tall_name("Starting Soon (Vertical)", "vertical") == "Starting Soon (Vertical)"
        assert w._tall_name("Starting Soon", "horizontal") == "Starting Soon"
        w._show_part_editor()
        assert w.center.currentIndex() == 1 and w.engine.editing_part == part.id
        shows = [col.active_scenes[c.id] for c in col.canvases]
        for show_id in shows:
            w.selected_scene_id = show_id
            w._refresh_sources()
            w._show_part_editor()
            assert w.center.currentIndex() == 0
            w._add_part_source(part.id)
        assert {s.id for s in col.part_uses(part.id)} == set(shows)
        # (user 2026-12-16 "it always shrinks instead of fitting to the canvas") the engine's first size for a
        # placed sprig leaves it filling its bloom: it was fitted again into 2/3 of the canvas
        for show_id in shows:
            show = col.scene(show_id)
            placed = next(i for i in show.items if col.source(i.source).settings.get("scene") == part.id)
            canvas = col.canvas(show.canvas)
            w._place_new_sources({placed.source: (1920, 1080)})
            assert placed.source not in w._start_sizes
            assert placed.picture_rect((1920, 1080))[2] == pytest.approx(canvas.width) or \
                placed.picture_rect((1920, 1080))[3] == pytest.approx(canvas.height)
        # give the part a vertical layout from the part editor, then remove it again
        w.selected_scene_id = part.id
        w._refresh_scenes()
        w._show_part_editor()
        w._edit_shape("vertical")
        shape = w._scene()
        assert shape.shape_of == part.id and shape.canvas == "vertical" and w.engine.editing_part == shape.id
        assert "horizontal + vertical" in w.scene_tree.topLevelItem(1).child(0).text(0)
        w._edit_shape("horizontal")
        assert w._scene() is part
        w._edit_shape("vertical")
        w._remove_shape()
        assert w._scene() is part and col.shapes(part) == [part]
        w._edit_shape("vertical")  # keep one for the removal below
        # Live lists shows only, never the part
        w._set_mode("live")
        tiles = set(w.live_panel.buttons)
        assert part.id not in tiles
        assert all(s in tiles or col.scene(s).linked_to in tiles for s in shows)  # linked ones share a tile
        w._set_mode("build")
        bloom_sprigs = {p.id for p in col.parts() if p is not part}  # each example bloom's own sprig
        w._remove_part(part)
        assert {s.id for s in col.scenes if s.kind == "part" and s.shape_of is None} == bloom_sprigs
        assert not any(col.part_of(src) is part for src in col.sources)
        assert all(it.source in {src.id for src in col.sources} for s in col.scenes for it in s.items)
    finally:
        w.close()
        QSettings().clear()


def test_preview_maps_mouse_into_the_part_in_place(app):
    from PySide6.QtCore import QPointF

    from sprigcast.app.preview import Preview

    preview = Preview("h", "Horizontal", (1920, 1080))
    preview.resize(990, 572)  # canvas drawn at 960x540 under the title line (and 8 px for the handles below)
    plain = preview.to_widget(960, 0)
    # the part fills the right half of the show, cropped 100 px on the left
    preview.set_inner(SceneItem(source="cam", x=960, y=0, scale=0.5, crop=(100, 0, 0, 0)), (1920, 1080))
    assert preview.inner_rect == (960, 0, 910, 540)
    corner = preview.to_widget(100, 0)  # the part's first visible pixel sits where the placement starts
    assert corner.x() == pytest.approx(plain.x()) and corner.y() == pytest.approx(plain.y())
    x, y = preview.to_canvas(QPointF(corner.x() + 50, corner.y() + 25))
    assert x == pytest.approx(100 + 50 / (0.5 * 0.5)) and y == pytest.approx(25 / 0.25)
    assert preview._bounds() == (1920, 1080)
    preview.set_inner(None, None)
    assert preview.inner is None and preview._bounds() == (1920, 1080)


def test_main_window_edits_a_part_in_place(app, tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("InPlaceTest")
    QSettings().clear()
    from sprigcast.app import new_sprig

    monkeypatch.setattr(new_sprig, "ask", lambda *a, **k: new_sprig.SprigChoice("Webcam frame", ["horizontal"]))
    col = load_collection(tmp_path / "scenes.json")
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.show()
        w._add_part()
        part = w._scene()
        col.sources.append(SourceConfig(id="frame", kind="color", name="Frame", settings={"width": 64, "height": 36}))
        part.items.append(SceneItem(source="frame", x=10, y=20))
        show = col.active_scene("horizontal")
        w.selected_scene_id = show.id
        w._refresh_sources()
        w._add_part_source(part.id)
        placement = show.items[-1]
        preview = w.previews["horizontal"]
        # double-click the part in the show
        w._on_preview_opened("horizontal", len(show.items) - 1)
        assert w.in_place == ("horizontal", show.id, placement.source, part.id)
        assert w._scene() is part and w.center.currentIndex() == 0  # the canvases stay; no part editor
        assert w.engine.editing_part == part.id  # read back alone, drawn bright over the dimmed show
        assert preview.scene is part and preview.inner is not None and preview.subtitle == "Esc to finish"
        assert w.source_list.count() == 1  # the Sources dock lists the part's items
        # clicking an item selects it inside the part, and edits land in the part
        w._on_preview_selected("horizontal", 0)
        assert w._item() is part.items[0]
        part.items[0].x = 99
        w._on_preview_edited("horizontal", True)
        assert part.items[0].x == 99 and placement.x == 0
        # double-clicking a part item does not leave; Esc (or a double-click outside) does
        w._on_preview_opened("horizontal", -1)
        assert w.in_place is None and w._scene() is show and preview.inner is None and preview.scene is show
        assert w.engine.editing_part is None
        assert w._item() is placement  # back on the show, with the part's placement selected
        # the Sources dock's double-click opens it in place too; Live mode closes it
        w._open_part_item()
        assert w.in_place is not None
        w._set_mode("live")
        assert w.in_place is None and w._scene() is show
        w._set_mode("build")
        # a sprig inside the one open in place opens in the part editor, and the canvas lets the old one go
        inner_part_id = part.id
        w._on_preview_opened("horizontal", len(show.items) - 1)
        assert w.engine.editing_part == inner_part_id
        w._show_part_editor()  # ran again (a leaf's pop-up closing): the open sprig is still read back
        assert w.engine.editing_part == inner_part_id
        w._on_preview_opened("horizontal", -1)  # finish, make a sprig to put inside it
        w._add_part()
        nested = w._scene()
        from sprigcast.core.scene import PART_KIND

        col.sources.append(SourceConfig(id="nest-src", kind=PART_KIND, name=nested.name,
                                        settings={"scene": nested.id}))
        part.items.append(SceneItem(source="nest-src"))
        w.selected_scene_id = show.id
        w._refresh_sources()
        w._on_preview_opened("horizontal", len(show.items) - 1)
        assert w.in_place is not None and w._scene() is part
        for row in range(w.source_list.count()):  # pick the sprig inside it in the Leaves list
            w.source_list.setCurrentRow(row)
            if w._item() is part.items[-1]:
                break
        assert w._item() is part.items[-1]
        w._open_part_item()
        assert w.in_place is None and preview.inner is None and w.engine.editing_part == nested.id
        w.selected_scene_id = show.id
        w._refresh_sources()
        # a rotated placement opens the part editor instead
        placement.rotation = 15
        w._on_preview_opened("horizontal", len(show.items) - 1)
        assert w.in_place is None and w._scene() is part and w.center.currentIndex() == 1
    finally:
        w.close()
        QSettings().clear()


def test_make_part_from_items_keeps_the_picture():
    col = _collection()
    col.sources += [SourceConfig(id=f"s{i}", kind="color", name=f"S{i}") for i in range(4)]
    show = col.scene("show-h")
    show.items = [SceneItem(source=f"s{i}", x=i * 10) for i in range(4)]
    part, placement = col.make_part(show, [1, 2], "Webcam frame")
    assert part.kind == "part" and part.canvas == "h" and [i.source for i in part.items] == ["s1", "s2"]
    assert part.items[1].x == 20  # positions kept: the part is laid out on the same canvas
    assert [i.source for i in show.items] == ["s0", placement.id, "s3"]  # in the moved items' place
    placed = show.items[1]
    assert (placed.x, placed.y, placed.scale) == (0, 0, 1)
    assert col.part_of(placement) is part and col.part_uses(part.id) == [show]
    SceneCollection.model_validate(col.model_dump())
    with pytest.raises(ValueError):
        col.make_part(show, [], "Nothing")


def test_new_sprig_sheet(app):
    from sprigcast.app.new_sprig import NewSprigSheet

    col = _collection()
    sheet = NewSprigSheet(None, col, "v", col.scene("show-v"), find=lambda: __import__("sprigcast.app.new_bloom",
                                                                                         fromlist=["Found"]).Found())
    assert not sheet.create.isEnabled()  # Blank: needs a name
    sheet.name.setText("  Brand bar ")
    assert sheet.create.isEnabled()
    choice = sheet.choice()
    assert (choice.name, choice.canvases, choice.start) == ("Brand bar", ["v"], "blank")
    # the open bloom is on under Put It In (one row a family: its twin goes with it)
    assert [r.bloom_id for r in sheet.blooms if r.switch.isChecked()] == choice.blooms and choice.blooms
    sheet.all.click()
    assert all(r.switch.isChecked() for r in sheet.blooms)
    sheet.all.click()
    assert sheet.choice().blooms == []
    # (user 2026-12-09) the shape starts on the canvas tab you're on, not the bloom's own shape
    assert NewSprigSheet(None, col, "h", col.scene("show-v")).choice().canvases == ["h"]
    sheet.canvas.buttons["both"].click()
    assert sheet.choice().canvases == [c.id for c in col.canvases]
    fresh = NewSprigSheet(None, col, "h")
    fresh.start_from("name_bar")
    assert fresh.name.text() == "Name Bar" and fresh.create.isEnabled()
    fresh.start_from("plugin")
    assert fresh.create.text() == "Pick a Plugin" and fresh.create.isEnabled()
    assert not fresh.name.isEnabled() and fresh.name.placeholderText() == "Named After the Plugin"


def test_a_new_sprig_starts_with_its_leaf_on_each_canvas():
    from sprigcast.app import new_bloom as nb
    from sprigcast.app import new_sprig as ns
    from sprigcast.core.scene import Canvas, Scene, SceneCollection
    from sprigcast.sources.camera import CameraDevice

    col = SceneCollection(canvases=[Canvas(id="h", width=1920, height=1080), Canvas(id="v", width=1080, height=1920)],
                          scenes=[Scene(id="b", name="Main", canvas="h")], active_scenes={"h": "b"})
    part = Scene(id="p", name="Face Cam", canvas="h", kind="part")
    col.scenes.append(part)
    tall = col.add_shape(part, "v", "p2")
    cam = CameraDevice(0, "Logitech C920", "cam")
    made = ns.fill(col, part, ns.SprigChoice("Face Cam", ["h", "v"], "face_cam", nb.Pick(cam.name, cam)),
                   lambda d: {"name": d.name, "path": d.path, "width": 1280, "height": 720})
    assert [c.kind for c in made] == ["camera"] and len(part.items) == len(tall.items) == 1
    assert part.items[0].x > 1300 and tall.items[0].y < 400  # a corner wide, a band up top when tall
    again = Scene(id="q", name="Cam 2", canvas="h", kind="part")
    col.scenes.append(again)
    assert ns.fill(col, again, ns.SprigChoice("Cam 2", ["h"], "face_cam", nb.Pick(cam.name, cam)), dict) == []  # used again
    bar = Scene(id="n", name="Name Bar", canvas="h", kind="part")
    col.scenes.append(bar)
    assert [c.kind for c in ns.fill(col, bar, ns.SprigChoice("Name Bar", ["h"], "name_bar"), dict)] == ["text"]


def test_main_window_friendly_part_flows(app, tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from sprigcast.app import card as popups

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.app import new_sprig

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("FriendlyTest")
    QSettings().clear()
    col = load_collection(tmp_path / "scenes.json")
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.show()
        show = col.active_scene("horizontal")
        w.selected_scene_id = show.id
        w._refresh_sources()
        # New part, added to the show in the same step; the part editor opens with the empty hint
        monkeypatch.setattr(new_sprig, "ask", lambda window, *a, **k: new_sprig.SprigChoice("Alerts box", ["horizontal"], blooms=[window._scene().id]))
        w._add_part()
        part = w._scene()
        # (user 2026-12-16 "single sprigs can be added") it goes in the bloom's vertical twin too
        twins = [s.id for s in col.linked_with(show.id)]
        assert part.kind == "part" and [s.id for s in col.part_uses(part.id)] == twins and len(twins) == 2
        assert w.center.currentIndex() == 1 and w.part_preview.hint is not None
        # select two sources in a show and turn them into a part: same picture, one placement
        w.selected_scene_id = show.id
        w._show_part_editor()
        col.sources += [SourceConfig(id="a", kind="color", name="A"), SourceConfig(id="b", kind="color", name="B")]
        show.items += [SceneItem(source="a", x=5), SceneItem(source="b", x=7)]
        w._refresh_sources()
        w.source_list.item(0).setSelected(True)  # top row: b
        w.source_list.item(1).setSelected(True)  # a
        monkeypatch.setattr(popups, "ask_text", lambda *a, **k: ("Cam corner", True))
        w._turn_into_part()
        made = next(s for s in col.parts() if s.name == "Cam corner")
        assert [i.source for i in made.items] == ["a", "b"] and made.items[1].x == 7
        assert col.part_of(col.source(show.items[-1].source)) is made
        assert w._item() is show.items[-1]  # the new placement is selected
        assert w.source_list.item(0).text().startswith("Cam corner") and "[sprig]" in w.source_list.item(0).text()
        # hovering a part in the preview names it
        assert w.previews["horizontal"].part_names[show.items[-1].source] == "Cam corner"
        # Scenes right-click on a part: "Add to <show>" places it there
        w._add_part_source(made.id, col.active_scenes["vertical"])
        assert w._scene().id == col.active_scenes["vertical"] and len(col.part_uses(made.id)) == 2
    finally:
        w.close()
        QSettings().clear()


def test_sprigs_of_blooms_not_on_air_are_not_rendered():
    from sprigcast.render.engine import Engine

    col = _collection()
    col.scenes.append(Scene(id="brb", name="BRB", canvas="h"))
    col.scenes.append(Scene(id="brb-v", name="BRB (v)", canvas="v"))
    col.active_scenes = {"h": "brb", "v": "brb-v"}
    engine = Engine(col)

    class Fake:
        parts: dict = {}

        def __init__(self):
            self.rendered = []

        def render_part(self, part_id, *a, **k):
            self.rendered.append(part_id)
            return object()

    fake = Fake()
    engine._render_parts(fake, {}, 1.0)
    assert fake.rendered == []  # nothing on air uses a sprig
    engine.staged = {"h": "show-h"}  # Studio mode lines up a bloom that does
    engine._render_parts(fake, {}, 1.0)
    assert fake.rendered == ["p-badge", "p-cam"]


def test_screenshot_pictures_the_program(compositor, app, tmp_path):
    import threading

    from sprigcast.app import screenshot
    from sprigcast.render.engine import Engine

    col = _collection()
    engine = Engine(col)
    engine._sync_sources(compositor)
    shots = []
    worker = threading.Thread(target=lambda: shots.extend(screenshot.take(engine, ["h", "v"], tmp_path, width=32)))
    worker.start()
    for n in range(20):  # the render thread's job: draw until both shapes were handed over
        if not worker.is_alive():
            break
        engine._tick(compositor, 1.0 + n / 30)
        worker.join(0.02)
    worker.join(2)
    assert [s["shape"] for s in shots] == ["h", "v"]
    assert (shots[0]["width"], shots[0]["height"]) == (32, 18)
    assert all(Path(s["path"]).stat().st_size > 0 for s in shots)


def test_screenshot_in_the_background_reports_on_the_ui_thread(compositor, app, tmp_path):
    import threading

    from sprigcast.app import screenshot
    from sprigcast.render.engine import Engine

    col = _collection()
    engine = Engine(col)
    engine._sync_sources(compositor)
    heard = []
    screenshot.take_in_background(engine, ["h"], tmp_path, 32,
                                  lambda shots, images: heard.append((threading.current_thread(), shots, images)))
    for n in range(40):  # draw (the render thread's job) and let queued signals through, until it's reported
        engine._tick(compositor, 1.0 + n / 30)
        app.processEvents()
        if heard:
            break
        threading.Event().wait(0.02)
    assert heard, "never reported"
    thread, shots, images = heard[0]
    assert thread is threading.main_thread()
    assert [s["shape"] for s in shots] == ["h"] and Path(shots[0]["path"]).stat().st_size > 0
    assert images["h"].width() == 64  # the full-size picture, for plugins


def test_window_screenshot_through_the_api(app, tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings

    from sprigcast.app.control_server import WindowHost
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.control.native import NativeApi

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("ScreenshotTest")
    QSettings().clear()
    col = load_collection(tmp_path / "scenes.json")
    col.recording.folder = str(tmp_path / "videos")
    w = MainWindow(col, tmp_path / "scenes.json")
    from sprigcast import plugin_hooks

    heard = []
    monkeypatch.setattr(plugin_hooks, "_ON_SCREENSHOT", [lambda api, shots: heard.append(shots)])
    try:
        api = NativeApi(WindowHost(w))
        shots = api.run("screenshot.take", {"width": 64})["shots"]
        assert {s["shape"] for s in shots} == {c.id for c in col.canvases if c.enabled}
        assert all(Path(s["path"]).parent.parent == tmp_path / "videos" / "Screenshots" for s in shots)  # per day
        assert all(Path(s["path"]).exists() and s["width"] == 64 for s in shots)
        # Plugins (Snap) hear about it, with the full-size picture; a screenshot only sent back as data isn't one.
        assert len(heard) == 1 and all(s["image"] is not None and s["image"].width() > 64 for s in heard[0])
        api.run("screenshot.take", {"save": False, "data": True})
        assert len(heard) == 1
    finally:
        w.close()


def test_wrap_blooms_keeps_the_look_and_shares_one_sprig_across_shapes():
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="h", width=1920, height=1080), Canvas(id="v", width=1080, height=1920)],
        sources=[SourceConfig(id="bg", kind="color", name="Bg", settings={}),
                 SourceConfig(id="cam", kind="color", name="Cam", settings={}),
                 SourceConfig(id="pp", kind=PART_KIND, name="Webcam", settings={"scene": "web"})],
        scenes=[Scene(id="web", name="Webcam", canvas="h", kind="part", items=[SceneItem(source="cam")]),
                Scene(id="ss", name="Starting soon", canvas="h",
                      items=[SceneItem(source="bg"), SceneItem(source="pp", x=10, scale=0.5)]),
                Scene(id="ss-v", name="Starting soon (vertical)", canvas="v", linked_to="ss",
                      items=[SceneItem(source="bg", y=5)]),
                Scene(id="only", name="Only sprigs", canvas="h", items=[SceneItem(source="pp")])],
        active_scenes={"h": "ss", "v": "ss-v"})
    made = col.wrap_blooms()
    assert [p.name for p in made] == ["Starting soon"]
    sprig = made[0]
    assert sprig.folder == next(f.id for f in col.part_folders() if f.name == "Nested Scenes")
    assert [(i.source, i.x, i.scale) for i in sprig.items] == [("bg", 0, 1.0), ("pp", 10, 0.5)]  # untouched
    show = col.scene("ss")
    assert len(show.items) == 1 and (show.items[0].x, show.items[0].scale) == (0, 1.0)  # full canvas
    vertical = col.shape_for(sprig, "v")
    assert vertical.shape_of == sprig.id and [(i.source, i.y) for i in vertical.items] == [("bg", 5)]
    assert col.bloom_sprig(col.scene("ss-v")) is sprig
    assert [i.source for i in col.scene("only").items] == ["pp"]  # already sprigs only
    assert col.wrap_blooms() == []  # once is enough


def test_screenshots_leave_out_what_is_only_for_show_however_deep(compositor):
    """Snap's polaroid is only for show: a screenshot taken while one is up (Snap sits in a sprig, maybe in a
    sprig) must be the stream without it, while the stream itself keeps showing it."""
    from sprigcast.render.engine import Engine

    col = _collection()
    col.sources.append(SourceConfig(id="show-off", kind="color", name="Polaroid",
                                    settings={"color": "#0000ffff", "width": 8, "height": 8}))
    col.scene("p-badge").items = [SceneItem(source="show-off", x=40, y=20)]  # inside the badge, inside the cam frame
    col.scene("show-h").items.append(SceneItem(source="show-off", x=20, y=20))  # and straight in the bloom
    engine = Engine(col)
    engine.wait_free = False  # read what was just drawn (the tick-late reads: test_nv12)
    engine._sync_sources(compositor)
    got = {}

    def tap(name):
        return lambda frame: got.setdefault(name, np.frombuffer(frame.data, dtype=np.uint8).reshape(36, 64, 4).copy())

    stream, plain = tap("stream"), tap("plain")
    engine.add_frame_tap("h", stream)
    engine.add_frame_tap("shot:h", plain)
    engine._tick(compositor, 1.0)
    assert got["stream"][24, 44][2] > 200 and got["stream"][24, 24][2] > 200  # the stream shows it
    assert got["plain"][24, 44][2] > 200  # nothing is marked: the screenshot is the stream as it is
    assert got["plain"][4, 4][0] > 200

    engine._sources["show-off"].in_screenshots = False  # what Snap says
    got.clear()
    shot = tap("shot")
    engine.add_frame_tap("shot:h", shot)
    engine._tick(compositor, 2.0)
    assert got["stream"][24, 44][2] > 200 and got["stream"][24, 24][2] > 200  # still on stream
    assert got["shot"][24, 44][2] < 50 and got["shot"][24, 24][2] < 50  # left out of the screenshot
    assert got["shot"][4, 4][0] > 200  # the rest of the sprig is there
    # The stream's own sprig textures are untouched by the screenshot's redraw.
    got.clear()
    engine.remove_frame_tap("shot:h", shot)
    engine.remove_frame_tap("shot:h", plain)
    engine._tick(compositor, 3.0)
    assert got["stream"][24, 44][2] > 200
    for source in engine._sources.values():
        source.stop()
    compositor.parts = {}


def test_delete_key_asks_before_removing_a_bloom_sprig_or_leaf(app, tmp_path, monkeypatch):
    """(user 2026-12-09) Delete opens the same Remove pop-up as right-click Remove."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QMessageBox

    from sprigcast.app import message as msgbox
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("PartsDelete")
    QSettings().clear()
    asked = []
    answer = [QMessageBox.StandardButton.No]
    monkeypatch.setattr(msgbox, "question", lambda *a, **k: (asked.append(a[1:]), answer[0])[1])
    from sprigcast.app import card

    # (0.7 build 8) one that's on both canvases asks which: Both is offered first
    monkeypatch.setattr(card, "ask_choice", lambda *a, **k: (
        asked.append(a[1:]), 0 if answer[0] == QMessageBox.StandardButton.Yes else None)[1])
    col = load_collection(tmp_path / "scenes.json")
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w.show()
        blooms = len(col.scenes)
        w._delete_key_in_list()  # nothing picked in the list: nothing asked
        w.scene_tree.setCurrentItem(next(it for it in _rows(w.scene_tree) if it.data(0, _role()) == "bloom"))
        w._delete_key_in_list()
        assert asked and len(col.scenes) == blooms  # asked, said No: still there
        # The key itself, in the list: Build's one Delete action hands it to the list (two shortcuts did neither)
        from PySide6.QtWidgets import QApplication

        monkeypatch.setattr(QApplication, "focusWidget", staticmethod(lambda: w.scene_tree))
        w.item_actions["remove"].trigger()
        assert len(asked) == 2 and len(col.scenes) == blooms
        monkeypatch.setattr(QApplication, "focusWidget", staticmethod(lambda: w.source_list))
        del asked[1:]
        scene = w._scene()
        if scene is not None and scene.items:
            w.source_list.setCurrentRow(0)
            before = len(scene.items)
            w.item_actions["remove"].trigger()
            assert len(asked) == 2 and len(scene.items) == before
            answer[0] = QMessageBox.StandardButton.Yes
            w.item_actions["remove"].trigger()
            assert len(scene.items) == before - 1
    finally:
        w.close()


def _role():
    from sprigcast.app.library import ROLE_ROW

    return ROLE_ROW


def _rows(tree):
    stack = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    while stack:
        item = stack.pop(0)
        yield item
        stack.extend(item.child(i) for i in range(item.childCount()))


def test_a_sprigs_add_to_menu_names_it_and_lists_every_bloom(app, tmp_path, monkeypatch):
    """(user 2026-12-09) right-clicking Starting Soon offered only "Add to “Be Right Back”" (the bloom on air), which
    read as if it were about Be Right Back: now "Add “Starting Soon” To ›" with every bloom under its canvas."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow
    from sprigcast.app.menu_look import V1Menu
    from sprigcast.core.scene import Scene

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("PartsAddTo")
    QSettings().clear()
    col = load_collection(tmp_path / "scenes.json")
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        part = Scene(id=col.new_id("part"), name="Starting Soon", canvas="horizontal", kind="part")
        col.scenes.append(part)
        bloom = col.scenes_for("horizontal")[0]
        w._add_part_source(part.id, bloom.id)
        menu = V1Menu("", w)
        w._fill_add_to(menu, part)
        names = [a.text() for a in menu.actions() if not a.isSeparator()]
        for canvas in col.canvases:
            for b in col.scenes_for(canvas.id):
                assert b.name in names
        placed = next(a for a in menu.actions() if a.text() == bloom.name)
        assert not placed.isEnabled()  # already in it
        others = [a for a in menu.actions() if a.text() not in (bloom.name, "") and a.isEnabled()]
        assert others
    finally:
        w.close()


def test_split_a_sprigs_other_layout_into_its_own_sprig():
    """(user 2026-12-09) "Split Vertical Into Its Own Sprig": the vertical layout becomes "X (Vertical)", the
    vertical blooms place it; the horizontal side keeps the main sprig."""
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=64, height=36), Canvas(id="vertical", width=36, height=64)],
        sources=[SourceConfig(id="red", kind="color", name="Red", settings={"color": "#ff0000ff", "width": 8, "height": 8}),
                 SourceConfig(id="cam", kind="scene", name="Starting Soon", settings={"scene": "p"}),
                 SourceConfig(id="cam2", kind="scene", name="Starting Soon", settings={"scene": "p"})],
        scenes=[Scene(id="h1", name="Gaming", canvas="horizontal", items=[SceneItem(source="cam")]),
                Scene(id="v1", name="Gaming (Vertical)", canvas="vertical", items=[SceneItem(source="cam2", scale=0.5)]),
                Scene(id="v2", name="Chatting (Vertical)", canvas="vertical", items=[SceneItem(source="cam")]),
                Scene(id="p", name="Starting Soon", canvas="horizontal", kind="part", folder=None,
                      items=[SceneItem(source="red")])],
        active_scenes={"horizontal": "h1", "vertical": "v1"},
    )
    part = col.scene("p")
    shape = col.add_shape(part, "vertical", "p-v")
    spot = col.scene("v1").items[0].model_copy()
    assert col.split_shape(part) is None  # the main layout isn't split off
    assert col.split_shape(shape) is shape
    assert shape.shape_of is None and shape.name == "Starting Soon (Vertical)"
    assert col.parts() == [shape, part] or col.parts() == [part, shape]
    assert col.shapes(part) == [part] and col.shapes(shape) == [shape]
    assert col.source("cam2").settings["scene"] == "p-v" and col.source("cam2").name == "Starting Soon (Vertical)"
    assert col.source("cam").settings["scene"] == "p"  # the horizontal bloom keeps the main sprig
    own = col.source(col.scene("v2").items[0].source)  # "cam" was shown on both sides: vertical got its own copy
    assert own.id != "cam" and own.settings["scene"] == "p-v"
    assert col.scene("v1").items[0] == spot  # same spot and size
    assert col.split_shape(shape) is None
    SceneCollection.model_validate(col.model_dump())  # saves and loads




def test_parts_inside_lists_a_sprig_once_without_comparing_whole_sprigs(monkeypatch):
    """Maple, Mac build 22 (2026-12-20): "part not in out" compared sprigs field by field (pydantic __eq__) on the
    render thread every frame."""
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="h", width=1920, height=1080)],
        sources=[SourceConfig(id="cam", kind="color", name="Cam", settings={}),
                 SourceConfig(id="pp", kind=PART_KIND, name="Webcam", settings={"scene": "web"}),
                 SourceConfig(id="pp2", kind=PART_KIND, name="Webcam", settings={"scene": "web"}),
                 SourceConfig(id="pq", kind=PART_KIND, name="Other", settings={"scene": "other"})],
        scenes=[Scene(id="web", name="Webcam", canvas="h", kind="part", items=[SceneItem(source="cam")]),
                Scene(id="other", name="Other", canvas="h", kind="part", items=[SceneItem(source="cam")]),
                Scene(id="show", name="Show", canvas="h",
                      items=[SceneItem(source="pp"), SceneItem(source="pp2"), SceneItem(source="pq")])],
        active_scenes={"h": "show"})

    def no_compare(self, other):
        raise AssertionError("compared whole sprigs")

    monkeypatch.setattr(Scene, "__eq__", no_compare)
    assert [p.id for p in col.parts_inside(col.scene("show"))] == ["web", "other"]


def test_a_garden_no_one_uses_is_let_go():
    """Each edit sends the engine a copy of the garden. The look-ups by id kept up to 17 of them for good."""
    import gc
    import weakref

    from sprigcast.core import scene as core
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=640, height=360)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")])
    copy = col.snapshot()
    assert copy._by_id()[1]["a"] is copy.scenes[0] and col._by_id()[1]["a"] is col.scenes[0]
    key, scene = id(copy), weakref.ref(copy.scenes[0])
    del copy
    gc.collect()
    assert scene() is None and key not in core._BY_ID
    assert col._by_id()[1]["a"] is col.scenes[0]  # the garden in use keeps its answers
