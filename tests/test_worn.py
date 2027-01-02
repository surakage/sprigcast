"""Something drawn on a camera's own picture (core/worn.py): inside the camera's frame, under what is over the camera,
wherever the camera shows."""

from __future__ import annotations

import time
from types import SimpleNamespace

import numpy as np
import pytest

from sprigcast import sprigcore
from sprigcast.core import drawn, faces, worn
from sprigcast.core.filters import VideoEffects, with_flips
from sprigcast.core.scene import Scene, SceneItem, Transition
from sprigcast.render import move, native_bridge, native_faces, native_snapshot
from sprigcast.render.worn_feed import WornFeed, list_id
import test_native_bridge as bridge_tests
from test_native_face_draw import (EYE, LIPS, face, faces_on, grey, mesh, needs_engine, on_list, person,  # noqa: F401
                                   picture, skin_with_grain, slope)
from test_native_faces import _Lib, _Reader, astronaut  # noqa: F401 (the fixture)

W, H = 320, 180
HAT = list_id("cam", "hats")


@pytest.fixture(autouse=True)
def nothing_on():
    worn._WORN.clear()
    faces.forget()
    yield
    worn._WORN.clear()
    faces.forget()


class Native:
    def __init__(self):
        self.sent = []

    def draw_list(self, name, d):
        self.sent.append((name, d))


def tick(feed, native, shown=("cam",), still=(), found=None, keep=False, size=(W, H)):
    return feed.tick(native, {"cam": size}, set(shown), still, found or {}, 1.0, keep=keep)


# ---- who is wearing what ----------------------------------------------------------------------------------------

def test_a_drawing_goes_to_the_engine_only_while_its_camera_shows():
    asked = []

    def draw(found, w, h, now):
        asked.append((found, w, h, now))
        return drawn.Drawn(w, h)

    feed, native = WornFeed(), Native()
    assert not tick(feed, native) and not faces.wanted()
    worn.put("hats", "cam", draw)
    assert not tick(feed, native, shown=())
    assert not asked
    assert tick(feed, native, found={"cam": ["a face"]})
    assert asked == [(["a face"], W, H, 1.0)] and native.sent[0][0] == HAT and faces.wanted()
    assert feed.layers == {"cam": ((W, H), ((HAT, W, H),))} and feed.ids() == {HAT}
    worn.take_off("hats")
    assert not tick(feed, native) and feed.layers == {}


def test_nothing_picked_costs_nothing():
    worn.put("hats", "cam", lambda *a: None)
    feed, native = WornFeed(), Native()
    assert not tick(feed, native)
    assert native.sent == [] and feed.layers == {} and not faces.wanted()


def test_the_camera_waits_for_its_face_only_while_something_is_on():
    """Critter Faces stays on every camera picked, filter on or off: off, it must not keep the webcam late."""
    drew, held = [None], []
    native = Native()
    native.behind = lambda camera, seconds: held.append(camera)
    native.shown_at = lambda camera: 0.9
    worn.put("hats", "cam", lambda found, w, h, now: drew[0])
    feed = WornFeed()
    tick(feed, native), tick(feed, native)
    assert held == [] and worn.shown("cam") is None
    drew[0] = drawn.Drawn(W, H)
    tick(feed, native), tick(feed, native)
    assert held == ["cam"] and worn.shown("cam") == 0.9


def test_a_drawing_that_fails_is_taken_off_and_the_others_stay(caplog):
    worn.put("bad", "cam", lambda *a: 1 / 0)
    worn.put("hats", "cam", lambda found, w, h, now: drawn.Drawn(w, h))
    feed, native = WornFeed(), Native()
    assert tick(feed, native)
    assert [w.owner for w in worn.all_on()] == ["hats"] and "bad failed" in caplog.text
    assert [name for name, *_ in feed.layers["cam"][1]] == [HAT]


def test_a_new_drawing_put_on_as_the_old_one_fails_stays():
    def draw(*_a):
        worn.put("hats", "cam", lambda *a: None)
        raise ValueError

    worn.put("hats", "cam", draw)
    tick(WornFeed(), Native())
    assert len(worn.all_on()) == 1


def test_a_frozen_camera_keeps_what_it_had_and_a_transition_keeps_all():
    worn.put("hats", "cam", lambda found, w, h, now: drawn.Drawn(w, h))
    feed, native = WornFeed(), Native()
    assert not tick(feed, native, still={"cam"})  # frozen before it had anything on
    tick(feed, native)
    before = feed.layers
    assert tick(feed, native, still={"cam"}) and feed.layers == before and len(native.sent) == 1
    worn.take_off("hats")
    assert tick(feed, native, keep=True) and feed.layers == before
    assert not tick(feed, native)


# ---- the faces, in the camera's own picture ---------------------------------------------------------------------

def test_faces_come_in_the_whole_cameras_picture_never_from_before_it_was_whole(monkeypatch):
    collection = SimpleNamespace(
        canvases=[SimpleNamespace(id="h", enabled=True, width=1920, height=1080)],
        sources=[SimpleNamespace(id="cam", kind="camera", name="Facecam", settings={"name": "Facecam"})])
    lib = _Lib(sprigcore.key("cam"), {sprigcore.key(native_bridge.canvas_key("h")): (.5, 0, 1, 0, .5, .5, 1, .5)})
    inside = [0]
    was, got = lib.sc_faces_where, lib.sc_faces_get

    def where(source, scene, parent, corners):
        parent._obj.value = inside[0]
        return was(source, scene, parent, corners)

    def get(source, scene, max_age, out, most, when):
        when._obj.value = 10.0  # looked at just now
        return got(source, scene, max_age, out, most, when)

    lib.sc_faces_where, lib.sc_faces_get = where, get
    native_faces._typed[id(lib)] = True
    feed = native_faces.FaceFeed(lib)
    feed._faces = _Reader(True)
    feed.tick(collection)
    assert feed.on_camera == {}  # nothing on it
    feed.wear({"worn:cam"}, {"cam"}, time.monotonic())
    feed.tick(collection)
    assert feed.on_camera == {}  # that look was of the leaf, cropped
    inside[0] = sprigcore.key("worn:cam")
    feed.tick(collection)
    (one,) = feed.on_camera["cam"]
    assert one["nose"] == pytest.approx((0.5, 0.5)) and (one["source"], one["canvas"]) == ("cam", "h")
    assert one["leaf"] == native_faces.WHOLE
    assert feed._faces.got[-1][1][0]["nose"] == pytest.approx((0.75, 0.25))  # and still on the canvas, for the memes
    inside[0] = 0  # a camera that fills the canvas is drawn straight onto it
    feed.wear({"worn:cam"}, {"cam"}, time.monotonic())
    feed._worn_since["cam"] -= 1
    feed.tick(collection)
    assert len(feed.on_camera["cam"]) == 1
    feed.wear(set(), {}, time.monotonic())
    feed.tick(collection)
    assert feed.on_camera == {}


def test_the_engine_hands_over_what_is_on_and_takes_it_off_again():
    engine, fake = bridge_tests._engine(), bridge_tests.FakePictures()
    engine._sources["cam"] = bridge_tests.EngineVideo()
    engine.previews = frozenset({"h"})
    engine._collection.scenes[0].items.append(SceneItem(source="cam"))
    asked = []

    def draw(found, w, h, now):
        asked.append((w, h))
        return drawn.Drawn(w, h)

    worn.put("hats", "cam", draw)
    bridge_tests._run(engine, fake, seconds=0.2)
    assert engine._native.worn == {"cam": ((8, 8), ((HAT, 8, 8),))} and set(asked) == {(8, 8)}
    assert HAT in engine._native.lists
    worn.take_off("hats")
    bridge_tests._run(engine, fake, seconds=0.2)
    assert engine._native.worn == {}


def test_a_move_carries_the_camera_with_its_drawing():
    collection = bridge_tests._collection()
    quad = [(0, 0, 0, 0), (8, 0, 1, 0), (0, 8, 0, 1), (8, 8, 1, 1)]
    running = SimpleNamespace(settings=Transition(kind="move"))
    keyed = VideoEffects(key_mode=1, brightness=0.25)
    name, _under, over = native_snapshot.worn_split("red", keyed)

    def spec(parts):
        got = native_bridge.NativeCanvases._move_spec(
            collection, {"red": keyed}, lambda r, c: ([], [move.Piece("red", "red", "red", "h", quad)]), running,
            collection.canvases[0], parts)
        return got.pieces[0], got.effects[0]

    piece, effects = spec({name})
    assert piece.part == sprigcore.key(name) and effects.key_mode == 0 and effects.brightness == pytest.approx(0.25)
    piece, effects = spec(set())
    assert piece.part == 0 and effects.key_mode == 1


# ---- the picture ------------------------------------------------------------------------------------------------

def test_what_cuts_the_camera_out_stays_on_the_camera_alone():
    split = native_snapshot.worn_split
    assert split("cam", None) == ("worn:cam", None, None)
    warm = VideoEffects(brightness=0.2)
    assert split("cam", warm) == ("worn:cam", None, warm)
    name, under, over = split("cam", VideoEffects(brightness=0.2, bg_mode=1, bg_edge=0.5, blur=3))
    assert under == VideoEffects(bg_mode=1, bg_edge=0.5) and over == VideoEffects(brightness=0.2, blur=3)
    other, _u, _o = split("cam", VideoEffects(bg_mode=1, bg_edge=0.6))
    assert name.startswith("worn:cam:") and other != name  # another cut: another sprig


def hats() -> drawn.Drawn:
    """A red square in the camera's top left quarter, and one hanging over its right edge."""
    d = drawn.Drawn(W, H)
    d.image("hat", picture((220, 30, 30, 255)), 80, 45, 40, 40)
    d.image("hat", picture((220, 30, 30, 255)), 300, 100, 60, 40)
    return d


CANVAS = (640, 360)


def show(items, effects=None, d=None, camera=None, settle=0.0, size=(W, H),
         key=native_bridge.canvas_key("b")) -> np.ndarray:
    """What the engine draws of a bloom whose camera has `d` on."""
    layers = {"cam": (size, ((HAT, *size),))}
    draws = [native_snapshot.SceneDraw(key, Scene(id="b", name="b", canvas="h", items=items), CANVAS)]
    if (lib := native_faces.library()) is not None:  # as WornFeed asks: the engine then keeps where the camera is
        lib.sc_faces_want(sprigcore.key("cam"), 10.0, 1, 1, 0)
    with sprigcore.Device(warp=True) as device:
        device.upload("cam", grey(128) if camera is None else camera)
        device.upload("over", np.full((40, 40, 4), (20, 60, 220, 255), np.uint8))
        bridge = native_bridge.NativeCanvases.__new__(native_bridge.NativeCanvases)
        bridge.engine, bridge.failed = SimpleNamespace(
            upload=lambda i, f, order="RGBA", size=None, keep=False: device.upload(i, f, order), draws=device.draws,
            forget=device.forget), False
        bridge._arts, bridge._last_upload, bridge._media, bridge._lists = {}, {}, {}, 0
        built = native_snapshot.build(draws, effects or {}, worn=layers)
        native_snapshot.hand_over(device, built, native_snapshot.Resources())
        with sprigcore.Canvas(device, *CANVAS) as canvas:
            ends = time.monotonic() + settle
            while True:
                bridge.draw_list(HAT, d or hats())
                canvas.render(key)
                if time.monotonic() >= ends:
                    break
                time.sleep(1 / 60)
            assert not bridge.failed
            return np.frombuffer(canvas.read_bgra(), np.uint8).reshape(CANVAS[1], CANVAS[0], 4)[..., [2, 1, 0]].astype(int)


def red(pixel) -> bool:
    return pixel[0] > 150 and pixel[1] < 90 and pixel[2] < 90


@needs_engine
def test_it_stays_inside_the_cameras_frame_and_under_what_is_over_it():
    got = show([SceneItem(source="cam", x=100, y=50), SceneItem(source="over", x=200, y=95)])
    assert red(got[50 + 80, 100 + 85]) and red(got[50 + 120, 100 + 310])
    assert got[50 + 120, 100 + 325].max() == 0  # past the camera's edge: nothing
    assert got[50 + 55, 100 + 110][2] > 200  # the overlay is on top of the hat
    assert np.abs(got[50 + 20, 100 + 20] - 128).max() <= 1


@needs_engine
def test_the_leafs_crop_size_flip_and_colour_work_on_both_together():
    item = SceneItem(source="cam", x=0, y=0, scale=2.0, crop=(60, 25, 100, 55))
    got = show([item])
    assert red(got[2 * (45 - 25 + 20), 2 * (80 - 60 + 20)]) and got[2 * 101, 20].max() == 0
    cut = show([item.model_copy(update={"crop": (100, 0, 0, 0), "scale": 1.0})])
    assert red(cut[60, 10]) and not red(cut[60, 30])  # the hat cut through the middle, as the camera is
    flipped = show([SceneItem(source="cam", flip_x=True)],
                   {native_snapshot.item_key("b", "cam"): with_flips(VideoEffects(), True, False)})
    assert red(flipped[60, W - 100]) and not red(flipped[60, 100])
    dull = show([SceneItem(source="cam")], {"cam": VideoEffects(saturation=0.0)})
    assert np.ptp(dull[60, 100]) <= 3 and np.abs(dull[60, 100] - 128).max() > 20


@needs_engine
def test_a_green_screen_cuts_the_camera_and_not_the_hat():
    camera = grey(128)
    camera[:, :, :3] = (0, 255, 0)
    camera[100:, :100, :3] = 128
    d = drawn.Drawn(W, H)
    d.image("frog", picture((0, 250, 0, 255)), 80, 45, 40, 40)
    got = show([SceneItem(source="cam")], {"cam": VideoEffects(key_mode=1)}, d, camera)
    assert got[60, 100][1] > 230  # a green hat, on the green screen's own colour
    assert got[20, 200].max() <= 2 and np.abs(got[150, 50] - 128).max() <= 6


@needs_engine
def test_face_paint_follows_the_face_through_the_crop():
    d = drawn.Drawn(W, H)
    d.face_paint("p", picture((220, 30, 30, 255)), face(), on_list(mesh()), light=0.0)
    whole = show([SceneItem(source="cam")], d=d)
    cut = show([SceneItem(source="cam", x=30, y=20, crop=(100, 40, 20, 0))], d=d)
    assert red(whole[90, int(0.45 * W)])
    assert np.abs(cut[20:20 + 140, 30:30 + 200] - whole[40:180, 100:300]).max() <= 2


@needs_engine
def test_one_drawing_serves_two_canvases():
    layers = {"cam": ((W, H), ((HAT, W, H),))}
    draws = [native_snapshot.SceneDraw(k, Scene(id=k, name=k, canvas=k, items=[SceneItem(source="cam")]), CANVAS)
             for k in ("a", "b")]
    built = native_snapshot.build(draws, {}, worn=layers)
    assert built.worn == {"worn:cam"} and built.struct.scene_count == 3


@needs_engine
def test_the_engine_finds_the_face_in_the_whole_picture_of_a_cropped_camera(astronaut):  # noqa: F811
    """The finder itself, on the engine: a camera cropped on the canvas is looked at whole once something is on it."""
    lib = native_faces.library()
    if lib is None:
        pytest.skip("no face finder here")
    h, w = astronaut.shape[:2]
    looks = [native_faces.look(astronaut, detail=True, source=77, at=i / 15) for i in range(6)]
    truth = looks[-1][0]
    key = native_bridge.canvas_key("h")
    collection = SimpleNamespace(
        canvases=[SimpleNamespace(id="h", enabled=True, width=640, height=640)],
        sources=[SimpleNamespace(id="cam", kind="camera", name="Facecam", settings={"name": "Facecam"})])
    scene = Scene(id="s", name="s", canvas="h", items=[SceneItem(source="cam", x=40, y=30, crop=(w // 8, 0, 0, h // 6))])
    faces.want(60, detail=True)
    feed = native_faces.FaceFeed(lib)
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("cam", astronaut, keep=True)
        eng.upload(HAT, np.zeros((4, 4, 4), np.uint8), keep=True)
        eng.draws(HAT, w, h, [], [])
        built = native_snapshot.build([native_snapshot.SceneDraw(key, scene, (640, 640))], {},
                                      worn={"cam": ((w, h), ((HAT, w, h),))})
        feed.wear(built.worn, {"cam"}, time.monotonic())
        feed.tick(collection)
        native_snapshot.hand_over(eng, built, native_snapshot.Resources())
        eng.set_canvas(0, 640, 640)
        eng.show(0, key)
        ends = time.monotonic() + 15
        looks = 0
        while time.monotonic() < ends and looks < 10:
            eng.upload("cam", astronaut, keep=True)
            eng.read_bgra(0)  # a canvas is drawn while somebody looks at it
            time.sleep(0.05)
            feed.tick(collection)
            looks += bool(feed.on_camera.get("cam"))
        assert looks == 10, native_faces.status(lib)
        got = feed.on_camera["cam"][0]
        assert got["nose"] == pytest.approx(truth["nose"], abs=0.02) and len(got["mesh"]) == 468
        on = faces.latest(canvas="h")[0]  # and on the canvas, for whatever follows it there
        x, y = truth["nose"]
        assert on["nose"] == pytest.approx(((40 + x * w - w // 8) / 640, (30 + y * h) / 640), abs=0.02)


# ---- every face call, through a worn camera ----------------------------------------------------------------------

def wearing(d, camera, settle=0.0, size=(W, H)):
    """A camera filling the canvas, wearing `d`, against the same camera plain."""
    return show([SceneItem(source="cam")], d=d, camera=camera, settle=settle, size=size)


@needs_engine
@pytest.mark.parametrize("crop", [(0, 0, 0, 0), (60, 10, 40, 0)], ids=["whole", "cropped"])
def test_eyes_shapes_and_touch_ups_draw_on_a_worn_camera(monkeypatch, crop):
    monkeypatch.setattr(drawn, "BEAUTY", True)
    monkeypatch.setattr(drawn, "WARP", True)
    at = on_list(mesh())
    left, top = crop[:2]

    def seen(d, camera):
        got = show([SceneItem(source="cam", crop=crop)], d=d, camera=camera, settle=0.1)  # (its place is known from the first)
        return got[:H - top - crop[3], :W - left - crop[2]]

    def plain(camera):
        return camera[top:H - crop[3], left:W - crop[2], :3].astype(int)

    d = drawn.Drawn(W, H)
    d.fill((250, 250, 250, 255), 0, 0, W, H)
    d.face_parts(face(), at, tint=(226, 72, 58))
    camera = slope()
    got = seen(d, camera)
    for part in (EYE, LIPS):  # the camera's own eye and lips, on the white that covers it
        x, y = (int(v) for v in at[list(part), :2].mean(0))
        assert np.abs(got[y - top, x - left] - camera[y, x, :3]).max() <= 4, part
    assert np.abs(got[2, 2] - 250).max() <= 1

    d = drawn.Drawn(W, H)
    moved = at.copy()
    moved[:, 0] += 12
    d.face_warp(face(), at, moved)
    camera = grey(60)
    camera[:, int(0.45 * W):, :3] = 200  # an edge down the middle of the face: it moves with the face
    got = seen(d, camera)
    y = int(H * 0.5) - top
    x = int(0.45 * W) + 5 - left
    assert plain(camera)[y, x][0] == 200 and got[y, x][0] < 90, got[y, x]

    tone = (150, 98, 70)
    d = drawn.Drawn(W, H)
    d.face_beauty(face(skin=float(np.dot(tone, (0.2126, 0.7152, 0.0722)) / 255)), at, smooth=1.0)
    camera = skin_with_grain(tone)
    got = seen(d, camera)
    cx, cy = (int(v) for v in at[205, :2])
    spot = slice(cy - top - 6, cy - top + 6), slice(cx - left - 6, cx - left + 6)
    assert got[spot].std(axis=(0, 1)).max() < plain(camera)[spot].std(axis=(0, 1)).max() * 0.75


@needs_engine
def test_a_covered_face_keeps_its_own_eyes_in_the_bloom_being_edited(monkeypatch):
    """A face found in a view off air is drawn there by that view's own name (native_bridge.scene_key)."""
    view = native_bridge.view_key("~next:b")
    at = on_list(mesh())
    d = drawn.Drawn(W, H)
    d.fill((250, 250, 250, 255), 0, 0, W, H)
    d.face_parts({**face(), "canvas": view}, at, tint=(226, 72, 58))
    camera = slope()
    got = show([SceneItem(source="cam")], d=d, camera=camera, settle=0.1, key=view)
    x, y = (int(v) for v in at[list(EYE), :2].mean(0))
    assert np.abs(got[y, x] - camera[y, x, :3]).max() <= 4


@needs_engine
def test_the_person_is_hidden_on_a_worn_camera():
    camera = person()
    h, w = camera.shape[:2]
    d = drawn.Drawn(w, h)
    d.hide_person(face())
    d.image("fruit", picture((226, 72, 58, 255)), 118, 40, 20, 20)
    got = wearing(d, camera, settle=1.5, size=(w, h))
    assert np.abs(got[50, 128] - (226, 72, 58)).max() <= 2  # the fruit is on top
    assert np.abs(got[25, 128] - np.array((70, 90, 120))).max() <= 25, got[25, 128]  # the wall, not the hair
    assert np.abs(got[10, 10] - camera[10, 10, :3]).max() <= 2


@needs_engine
@pytest.mark.parametrize("on", [False, True], ids=["plain", "worn"])
def test_both_canvases_have_the_face(astronaut, on):  # noqa: F811
    """A worn camera is drawn once for both canvases: the second one's faces come from that one look, placed there."""
    lib = native_faces.library()
    if lib is None:
        pytest.skip("no face finder here")
    h, w = astronaut.shape[:2]
    canvases = [SimpleNamespace(id="h", enabled=True, width=640, height=360),
                SimpleNamespace(id="v", enabled=True, width=360, height=640)]
    collection = SimpleNamespace(canvases=canvases, sources=[
        SimpleNamespace(id="cam", kind="camera", name="Facecam", settings={"name": "Facecam"})])
    spots = {"h": (20, 10, 1.0), "v": (40, 300, 0.5)}
    draws = [native_snapshot.SceneDraw(
        native_bridge.canvas_key(c.id),
        Scene(id=c.id, name=c.id, canvas=c.id,
              items=[SceneItem(source="cam", x=spots[c.id][0], y=spots[c.id][1], scale=spots[c.id][2])]),
        (c.width, c.height)) for c in canvases]
    lib.sc_faces_stop()
    faces.want(60, detail=True)
    feed = native_faces.FaceFeed(lib)
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("cam", astronaut, keep=True)
        eng.upload(HAT, np.zeros((4, 4, 4), np.uint8), keep=True)
        eng.draws(HAT, w, h, [], [])
        built = native_snapshot.build(draws, {}, worn={"cam": ((w, h), ((HAT, w, h),))} if on else None)
        feed.wear(built.worn, {"cam"} if on else (), time.monotonic())
        feed.tick(collection)
        native_snapshot.hand_over(eng, built, native_snapshot.Resources())
        for i, c in enumerate(canvases):
            eng.set_canvas(i, c.width, c.height)
            eng.show(i, native_bridge.canvas_key(c.id))
        ends, looks = time.monotonic() + 15, 0
        while time.monotonic() < ends and looks < 10:
            eng.upload("cam", astronaut, keep=True)
            eng.read_bgra(0)
            eng.read_bgra(1)
            time.sleep(0.05)
            feed.tick(collection)
            looks += bool(faces.latest(canvas="h") and faces.latest(canvas="v"))
        assert looks == 10, native_faces.status(lib)
    wide, tall = faces.latest(canvas="h")[0], faces.latest(canvas="v")[0]
    x, y = wide["nose"][0] * 640 - 20, wide["nose"][1] * 360 - 10  # on the camera's picture
    assert tall["nose"] == pytest.approx(((40 + x / 2) / 360, (300 + y / 2) / 640), abs=0.01)
    assert (wide["canvas"], tall["canvas"]) == ("h", "v") and len(tall["mesh"]) == 468


def test_a_bloom_being_edited_has_its_cameras_face_too(astronaut):  # noqa: F811
    """user 2027-01-02, a filter "not showing on my face" with a bloom without the webcam on air: "it should work for
    whatever bloom the sprig is set to". The view off air is looked at only while the camera isn't on air."""
    lib = native_faces.library()
    if lib is None:
        pytest.skip("no face finder here")
    h, w = astronaut.shape[:2]
    key, view = native_bridge.canvas_key("h"), native_bridge.view_key("~next:h")
    collection = SimpleNamespace(
        canvases=[SimpleNamespace(id="h", enabled=True, width=640, height=360)],
        sources=[SimpleNamespace(id="cam", kind="camera", name="Facecam", settings={"name": "Facecam"})])
    cam = [SceneItem(source="cam", x=40, y=30, crop=(w // 8, 0, 0, h // 6))]
    lib.sc_faces_stop()
    faces.want(60, detail=True)
    feed = native_faces.FaceFeed(lib)
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("cam", astronaut, keep=True)
        eng.upload(HAT, np.zeros((4, 4, 4), np.uint8), keep=True)
        eng.draws(HAT, w, h, [], [])
        for i, name in enumerate((key, view)):
            eng.set_canvas(i, 640, 360)
            eng.show(i, name)

        def until(on_air, good):
            built = native_snapshot.build(
                [native_snapshot.SceneDraw(key, Scene(id="a", name="a", canvas="h", items=cam if on_air else []), (640, 360)),
                 native_snapshot.SceneDraw(view, Scene(id="s", name="s", canvas="h", items=cam), (640, 360))],
                {}, worn={"cam": ((w, h), ((HAT, w, h),))})
            feed.wear(built.worn, {"cam"}, time.monotonic())
            native_snapshot.hand_over(eng, built, native_snapshot.Resources())
            ends, looks = time.monotonic() + 15, 0
            while time.monotonic() < ends and looks < 5:
                eng.upload("cam", astronaut, keep=True)
                eng.read_bgra(0)
                eng.read_bgra(1)
                time.sleep(0.05)
                feed.tick(collection, [view])
                looks += bool(good())
            assert looks == 5, native_faces.status(lib)

        seen = []
        until(False, lambda: seen.extend(feed.on_camera.get("cam", [])) or feed.on_camera.get("cam"))
        one = seen[-1]
        assert one["canvas"] == view and len(one["mesh"]) == 468
        assert not faces.latest(canvas="h")  # nothing for what follows a face on air: it isn't there
        seen.clear()
        until(True, lambda: seen.extend(feed.on_camera.get("cam", [])) or (feed.on_camera.get("cam") and not feed._views))
        assert seen[-1]["canvas"] == "h" and faces.latest(canvas="h")
