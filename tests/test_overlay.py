"""The Overlay: a sprig drawn on top of every bloom, on every canvas."""

import numpy as np
import pytest

from sprigcast.core.scene import LAID_OVER, OVERLAY_SOURCE, Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _garden(**more):
    return SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36), Canvas(id="v", width=36, height=64)],
        sources=[
            SourceConfig(id="red", kind="color", name="Red", settings={"color": "#ff0000ff", "width": 8, "height": 8}),
            SourceConfig(id="blue", kind="color", name="Blue", settings={"color": "#0000ffff", "width": 64, "height": 36}),
        ],
        scenes=[
            Scene(id="main", name="Main", canvas="h", items=[SceneItem(source="blue", align="top_left")]),
            Scene(id="brb", name="BRB", canvas="h", overlay=False),
            Scene(id="tall", name="Main (v)", canvas="v"),
            Scene(id="p-top", name="Logo", canvas="h", kind="part",
                  items=[SceneItem(source="red", x=56, y=0, align="top_left")]),
        ],
        active_scenes={"h": "main", "v": "tall"}, **more)


def test_the_overlay_rides_on_top_of_every_bloom_that_keeps_it():
    col = _garden(overlay="p-top")
    sent = col.snapshot().with_overlay()
    assert OVERLAY_SOURCE not in {s.id for s in col.sources}  # never in the garden being edited or saved
    assert [i.source for i in sent.scene("main").items] == ["blue", OVERLAY_SOURCE]  # last: on top
    assert sent.scene("brb").items == []  # this bloom leaves it out
    assert [i.source for i in sent.scene("p-top").items] == ["red"]  # sprigs don't get it
    top = sent.scene("main").items[-1]
    assert (top.x, top.y, top.scale) == (0, 0, 1)
    tall = sent.scene("tall").items[-1]  # laid out for the wide canvas: fitted whole and centered on the tall one
    assert tall.scale == 36 / 64 and tall.x == 0 and abs(tall.y - (64 - 36 * 36 / 64) / 2) < 1e-6
    assert sent.part_of(next(s for s in sent.sources if s.id == OVERLAY_SOURCE)).id == "p-top"
    again = sent.with_overlay()  # asked twice: placed once
    assert [i.source for i in again.scene("main").items] == ["blue", OVERLAY_SOURCE]


def test_no_overlay_changes_nothing_and_a_removed_sprig_lets_go():
    col = _garden()
    assert col.snapshot().with_overlay().model_dump() == col.model_dump()
    gone = _garden(overlay="p-top")
    dump = gone.model_dump()
    dump["scenes"] = [s for s in dump["scenes"] if s["id"] != "p-top"]
    assert SceneCollection.model_validate(dump).overlay is None
    assert SceneCollection.model_validate({**_garden().model_dump(), "overlay": "main"}).overlay is None  # a bloom


@pytest.fixture(scope="module")
def compositor():
    pytest.importorskip("moderngl")
    from sprigcast.render.compositor import Compositor

    try:
        comp = Compositor()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"no OpenGL context: {exc}")
    yield comp
    comp.release()


def test_engine_draws_the_overlay_over_the_bloom(compositor):
    from sprigcast.render.engine import Engine

    engine = Engine(_garden(overlay="p-top").snapshot().with_overlay())
    engine.wait_free = False
    engine._sync_sources(compositor)
    try:
        engine._tick(compositor, 1.0)
        frame = engine.frames["h"].take()
        img = np.frombuffer(frame.data, dtype=np.uint8).reshape(36, 64, 4)
        assert img[4, 60][0] > 200 and img[4, 60][2] < 50  # the sprig's red square, over the bloom's blue
        assert img[20, 20][2] > 200 and img[20, 20][0] < 50  # the bloom shows everywhere else
    finally:
        for source in engine._sources.values():
            source.stop()
        compositor.parts = {}


def test_main_window_sets_the_overlay_and_a_bloom_leaves_it_out(tmp_path, monkeypatch):
    """A sprig's menu makes it the Overlay; the engine's copy gets it, the garden being saved never does."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app import message as msgbox
    from sprigcast.app.library import ROLE_TAG
    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import ROLE_ID, MainWindow
    from sprigcast.render.engine import ReplaceCollection

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    monkeypatch.setattr(msgbox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("OverlayTest")
    QSettings().clear()
    col = load_collection(tmp_path / "scenes.json")
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        sent = []
        monkeypatch.setattr(w.engine, "send", sent.append)
        part = col.parts()[0]
        show = col.active_scene(col.canvases[0].id)
        w._set_overlay(part.id)
        assert col.overlay == part.id and OVERLAY_SOURCE not in {s.id for s in col.sources}
        got = [c.collection for c in sent if isinstance(c, ReplaceCollection)][-1]
        assert got.scene(show.id).items[-1].source == OVERLAY_SOURCE

        def rows(item):
            for i in range(item.childCount()):
                yield item.child(i)
                yield from rows(item.child(i))

        row = next(r for r in rows(w.scene_tree.invisibleRootItem()) if r.data(0, ROLE_ID) == part.id)
        assert row.data(0, ROLE_TAG) == "Overlay"
        w._keep_overlay(show.id, False)
        got = [c.collection for c in sent if isinstance(c, ReplaceCollection)][-1]
        assert OVERLAY_SOURCE not in [i.source for i in got.scene(show.id).items]
        saved = col.to_text()  # what is written: the choice, never the engine's placement
        assert SceneCollection.model_validate_json(saved).overlay == part.id and OVERLAY_SOURCE not in saved
        w._remove_part(part)
        assert col.overlay is None
    finally:
        w.close()
        QSettings().clear()


def test_a_plugin_once_laid_over_every_bloom_is_put_on_them_for_real_once():
    """(user 2026-12-27: "Sprig only ... the user would manually add it to the scenes they want") Acorn Toss was laid
    over every bloom by the engine alone. A garden from before gets its sprig really put on the blooms it showed
    on, once; after that it is where the streamer has it, and the engine adds nothing."""
    import sprigcast.store.acorn_toss as acorns

    def garden(**settings):
        col = _garden(sprigs_by_hand=0)  # as a file saved before reads (SceneCollection.load)
        col.sources.append(SourceConfig(id="toss", kind=acorns.KIND, name="Acorn Toss", settings=settings))
        col.scenes.append(Scene(id="p-toss", name="Acorn Toss", canvas="h", kind="part",
                                items=[SceneItem(source="toss", align="top_left")]))
        col.sources.append(SourceConfig(id="toss-in-main", kind="scene", name="Acorn Toss", settings={"scene": "p-toss"}))
        col.scene("main").items.append(SceneItem(source="toss-in-main", align="top_left"))
        col.scenes.append(Scene(id="chat", name="Just Chatting", canvas="h"))
        return col

    def shows(col, bloom):
        return col.contains(col.scene(bloom), "p-toss")

    col = garden(every_bloom=True, only_blooms=["main"], size_pick="huge")
    assert col.place_by_hand() == ["Main (v)", "Just Chatting"]
    assert shows(col, "main") and shows(col, "chat") and shows(col, "tall")
    assert not shows(col, "brb")  # a bloom that leaves the Overlay out stayed clean of it, and still does
    assert len(col.scene("main").items) == 2  # where it was already: not twice
    top = col.scene("chat").items[-1]  # on top, as a placed sprig the streamer can move, resize and take off
    assert col.source(top.source).kind == "scene" and not top.locked
    tall = col.scene("tall").items[-1]  # the vertical canvas: the sprig gets a layout of its own there and fills it
    assert tall.scale == 1 and (tall.x, tall.y) == (0, 0)
    assert [s.canvas for s in col.shapes(col.scene("p-toss"))] == ["h", "v"]
    assert top.scale == 1 and (top.x, top.y) == (0, 0)
    assert col.source("toss").settings == {"size_pick": "huge"} and col.sprigs_by_hand == 2
    col.scene("chat").items.clear()  # the streamer takes it off a bloom: it stays off
    assert col.place_by_hand() == [] and not shows(col, "chat")
    again = SceneCollection.model_validate_json(col.to_text())
    assert again.place_by_hand() == [] and not shows(again, "chat")
    assert [i.source for i in col.snapshot().with_overlay().scene("chat").items] == []  # the engine adds nothing

    picked = garden(every_bloom=False, only_blooms=["chat", "brb", "gone"])  # Shows In: Only These Blooms
    assert picked.place_by_hand() == ["Just Chatting"] and not shows(picked, "tall")
    off = garden(every_bloom=False)  # the switch off: it was only where its sprig was added
    assert off.place_by_hand() == [] and not shows(off, "chat") and off.source("toss").settings == {}

    # (Alder) inside a bigger sprig that holds a whole show: only Acorn Toss goes on the other blooms, in a sprig
    # of its own, never the show
    show = _garden(sprigs_by_hand=0)
    show.sources.append(SourceConfig(id="toss", kind=acorns.KIND, name="Acorn Toss"))
    show.scenes.append(Scene(id="p-show", name="Showcase", canvas="h", kind="part", items=[
        SceneItem(source="blue", align="top_left"), SceneItem(source="toss", align="top_left")]))
    show.sources.append(SourceConfig(id="show-in-main", kind="scene", name="Showcase", settings={"scene": "p-show"}))
    show.scene("main").items.append(SceneItem(source="show-in-main", align="top_left"))
    show.scenes.append(Scene(id="chat", name="Just Chatting", canvas="h"))
    assert show.place_by_hand() == ["Main (v)", "Just Chatting"]
    assert not show.contains(show.scene("chat"), "p-show") and len(show.scene("main").items) == 2
    own = show.part_of(show.source(show.scene("chat").items[-1].source))
    assert own is not None and own.id != "p-show"
    for shape in show.shapes(own):
        assert {show.source(i.source).kind for i in shape.items} == {acorns.KIND}
    assert show.part_of(show.source(show.scene("tall").items[-1].source)).id == own.id
    assert acorns.KIND in LAID_OVER and LAID_OVER[acorns.KIND] == (acorns.W, acorns.H)  # no plugin class is asked

    new = _garden()  # a garden made now never had one laid over: nothing is ever put anywhere
    assert new.sprigs_by_hand == 2
    twins = col.tall_twins()  # and on the vertical canvas a twin of its own fills that layout
    twin = next(s for s in col.sources if s.kind == acorns.KIND and s.settings.get("follows") == "toss")
    assert twins and [i.source for i in col.shape_for(col.scene("p-toss"), "v").items] == [twin.id]

    # (Lichen, 0.7 test build 6) two Acorn Toss leaves draw the same throws: the plugin counts as one, so a bloom
    # that shows either gets nothing more, and the rest get one sprig
    two = garden()
    two.sources.append(SourceConfig(id="toss-b", kind=acorns.KIND, name="Acorn Toss B"))
    two.scenes.append(Scene(id="p-group", name="Group", canvas="h", kind="part", items=[
        SceneItem(source="blue", align="top_left"), SceneItem(source="toss-b"), SceneItem(source="toss-b")]))
    two.sources.append(SourceConfig(id="group-in-chat", kind="scene", name="Group", settings={"scene": "p-group"}))
    two.scene("chat").items.append(SceneItem(source="group-in-chat"))
    assert two.place_by_hand() == ["Main (v)"]
    assert len(two.scene("chat").items) == 1 and len(two.scene("main").items) == 2
    assert two.part_of(two.source(two.scene("tall").items[-1].source)).id == "p-toss"

    # a garden that build 6 moved (1): its vertical bloom shows the horizontal layout small in the middle, with no
    # layout for the twin. It gets the layout, and fills the canvas
    moved = garden()
    moved.sprigs_by_hand = 1
    k = 36 / 64
    moved.sources.append(SourceConfig(id="toss-in-tall", kind="scene", name="Acorn Toss", settings={"scene": "p-toss"}))
    moved.scene("tall").items.append(SceneItem(source="toss-in-tall", x=0, y=(64 - 36 * k) / 2, scale=k, align="top_left"))
    assert moved.place_by_hand() == [] and moved.sprigs_by_hand == 2
    placed = moved.scene("tall").items[-1]
    assert abs(placed.scale - 1) < 1e-9 and abs(placed.x) < 1e-6 and abs(placed.y) < 1e-6
    assert moved.tall_twins() and moved.source(moved.shape_for(moved.scene("p-toss"), "v").items[0].source).settings.get("follows") == "toss"
    assert not shows(moved, "chat")  # nothing is placed anew


def test_a_garden_file_from_before_reads_as_not_yet_placed_by_hand(tmp_path):
    col = _garden()
    path = tmp_path / "garden.json"
    path.write_text(col.to_text().replace('"sprigs_by_hand": 2,', ""), encoding="utf-8")
    assert '"sprigs_by_hand"' not in path.read_text(encoding="utf-8")
    assert SceneCollection.load(path).sprigs_by_hand == 0
    assert SceneCollection.from_json(path.read_bytes()).sprigs_by_hand == 0  # a pack's garden comes as bytes
    col.save(path)
    assert SceneCollection.load(path).sprigs_by_hand == 2
