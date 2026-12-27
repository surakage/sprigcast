"""The Overlay: a sprig drawn on top of every bloom, on every canvas."""

import numpy as np
import pytest

from sprigcast.core.scene import OVERLAY_SOURCE, Canvas, Scene, SceneCollection, SceneItem, SourceConfig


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


def test_a_plugin_that_is_on_everywhere_rides_on_every_bloom_that_does_not_show_it():
    """(user 2026-12-26: Acorn Toss "should be an overlay that can be used anytime")"""
    import sprigcast.store.acorn_toss as acorns

    def garden(**settings):
        col = _garden()
        col.sources.append(SourceConfig(id="toss", kind=acorns.KIND, name="Acorn Toss", settings=settings))
        col.scenes.append(Scene(id="p-toss", name="Acorn Toss", canvas="h", kind="part",
                                items=[SceneItem(source="toss", align="top_left")]))
        col.sources.append(SourceConfig(id="toss-in-main", kind="scene", name="Acorn Toss", settings={"scene": "p-toss"}))
        col.scene("main").items.append(SceneItem(source="toss-in-main", align="top_left"))
        return col

    col = garden()
    sent = col.snapshot().with_overlay()
    assert [i.source for i in col.scene("brb").items] == []  # never in the garden being edited or saved
    assert [i.source for i in sent.scene("main").items] == ["blue", "toss-in-main"]  # shown already: not twice
    assert [i.source for i in sent.scene("p-toss").items] == ["toss"]
    col.scenes.append(Scene(id="chat", name="Just Chatting", canvas="h"))
    sent = col.snapshot().with_overlay()
    assert sent.scene("brb").items == []  # a bloom that leaves the Overlay out stays clean of this too
    for bloom, (cw, ch) in (("chat", (64, 36)), ("tall", (36, 64))):  # every other bloom, on every canvas: on top
        top = sent.scene(bloom).items[-1]
        k = min(cw / acorns.W, ch / acorns.H)
        assert top.source == "toss" and top.locked and abs(top.scale - k) < 1e-9
        assert abs(top.x - (cw - acorns.W * k) / 2) < 1e-6 and abs(top.y - (ch - acorns.H * k) / 2) < 1e-6
    again = sent.with_overlay()  # asked twice: placed once
    assert [i.source for i in again.scene("chat").items] == ["toss"]
    off = garden(every_bloom=False).snapshot().with_overlay()  # the streamer's own switch
    assert off.scene("tall").items == []
    # (user 2026-12-27, the shared settings pop-up) Shows In: Only These Blooms, by bloom key
    picked = garden(every_bloom=False, only_blooms=["tall", "brb", "gone"])
    picked.scenes.append(Scene(id="chat", name="Just Chatting", canvas="h"))
    picked.scenes.append(Scene(id="chat-v", name="Just Chatting", canvas="v", linked_to="chat"))
    sent = picked.snapshot().with_overlay()
    assert [i.source for i in sent.scene("tall").items] == ["toss"] and sent.scene("chat").items == []
    assert sent.scene("brb").items == []  # ticked, but it leaves the Overlay out
    picked.source("toss").settings["only_blooms"] = ["chat"]  # a vertical twin follows the bloom it is linked to
    sent = picked.snapshot().with_overlay()
    assert [i.source for i in sent.scene("chat").items] == ["toss"] == [i.source for i in sent.scene("chat-v").items]
    assert sent.scene("tall").items == []
    assert garden(every_bloom=False, only_blooms=[]).snapshot().with_overlay().scene("tall").items == []
    assert garden(only_blooms=["main"]).snapshot().with_overlay().scene("tall").items  # Every Bloom on: the list waits
    both = garden()
    both.overlay = "p-top"  # with an Overlay too: the Overlay stays on top of it
    assert [i.source for i in both.snapshot().with_overlay().scene("tall").items] == ["toss", OVERLAY_SOURCE]


def test_a_card_ticked_under_shows_in_is_placed_on_those_blooms_too():
    """(user 2026-12-27 "the show in should be able to select multiple") A plugin card's own sprig also goes, locked
    and in the engine's copy only, on each bloom ticked under Shows In (Root's notes: the home placing copied whole;
    another canvas gets the sprig's layout made for it; a card sharing a sprig with other things is passed over)."""
    import importlib

    import sprigcast.store.goal_tracker as goal

    goal = importlib.reload(goal)  # its kind registered again: an earlier test may have loaded and removed a copy
    cls = goal.GoalTrackerSource
    col = SceneCollection(canvases=[Canvas(id="h", width=1920, height=1080), Canvas(id="v", width=1080, height=1920)],
                          sources=[SourceConfig(id="goals", kind=goal.KIND, name="Goal Tracker", settings={})],
                          scenes=[Scene(id="main", name="Main", canvas="h"), Scene(id="chat", name="Chat", canvas="h"),
                                  Scene(id="brb", name="BRB", canvas="h", overlay=False),
                                  Scene(id="tall", name="Tall", canvas="v")],
                          active_scenes={"h": "main", "v": "tall"})
    part = col.own_sprig(col.scene("main"), "goals", tuple(cls.own_sprig), "Goal Tracker", cls.own_sprig_corner,
                         cls.own_sprig_height)
    home = col.scene("main").items[-1]
    home.rotation, home.flip_x = 3.0, True  # the streamer's own turn and flip come along
    assert col.snapshot().with_overlay().scene("chat").items == []  # nothing ticked: as before
    col.source("goals").settings["only_blooms"] = ["chat", "brb", "tall", "gone"]
    sent = col.snapshot().with_overlay()
    assert col.scene("chat").items == [] and len(col.sources) == len(col.snapshot().sources)  # the garden is untouched
    copy = sent.scene("chat").items[-1]
    assert copy.locked and copy.model_dump(exclude={"locked"}) == home.model_dump(exclude={"locked"})
    assert sent.scene("brb").items == []  # it leaves the Overlay out
    tall = sent.scene("tall").items[-1]
    placed = sent.source(tall.source)
    assert placed.kind == "scene" and placed.settings["scene"] == part.id and tall.locked
    shape = sent.shape_for(sent.scene(part.id), "v")
    assert shape.canvas == "v" and tall.rotation == 3.0 and tall.crop != (0, 0, 0, 0)  # its own layout, hugged
    card = shape.items[0]
    assert card.scale * cls.own_sprig[0] > 0.4 * 1080  # readable on the vertical bloom, not shrunk
    assert col.also_shows_on("goals") == ["Chat", "BRB", "Tall"]
    again = sent.with_overlay()  # asked twice: placed once
    assert len(again.scene("chat").items) == 1
    other = col.snapshot().with_overlay()  # (Root) the next engine copy names everything the same
    assert other.scene("tall").items[-1].source == tall.source == f"{part.id}~on~v"
    assert other.shape_for(other.scene(part.id), "v").id == shape.id == f"{part.id}~v"
    col.sources.append(SourceConfig(id="logo", kind="color", name="Logo", settings={"color": "#ff0000ff"}))
    col.scene(part.id).items.append(SceneItem(source="logo"))  # a sprig with other things in it: left alone
    assert col.snapshot().with_overlay().scene("chat").items == []
