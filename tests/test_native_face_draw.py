"""Pictures drawn on faces (core/drawn.py face_paint, face_parts, hide_person; native/core/src/face_draw.h): the list
Python hands over, and what both engines draw from it. The face here is the flat face map itself, so where each part
lands is known; nobody's picture is needed."""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage

from sprigcast import sprigcore
from sprigcast.core import drawn, painted
from sprigcast.core.scene import Scene, SceneItem
from sprigcast.render import native_bridge, native_faces, native_snapshot
from test_native_background import person

ROOT = Path(__file__).resolve().parents[1]
MAP = (ROOT / "native" / "core" / "src" / "face_map.h").read_text(encoding="utf-8")
W, H = 320, 180
LEAF = ((0, 0), (1, 0), (0, 1), (1, 1))
EYE = (33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246)  # one eye's rim
LIPS = (61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185)

needs_engine = pytest.mark.skipif(
    not (sprigcore.available() if sys.platform == "win32" else sprigcore.drawing_available()),
    reason="the engine isn't built here")


def numbers(name: str) -> np.ndarray:
    body = MAP.split(f"{name}[", 1)[1].split("{", 1)[1].split("}", 1)[0]
    return np.array([float(n) for n in re.findall(r"[-\d.]+", body)], np.float32)


PLACES = numbers("MAP_PLACES").reshape(-1, 2)


def mesh(x=0.25, y=0.1, w=0.4, h=0.8) -> np.ndarray:
    """A flat face looking at the camera, 0 to 1 on the leaf."""
    return np.column_stack([x + PLACES[:, 0] * w, y + PLACES[:, 1] * h, np.zeros(len(PLACES))]).astype(np.float32)


def face(at=None, **more) -> dict:
    return {"source": "cam", "canvas": "b", "skin": 0.5, "leaf": LEAF, "local": {"mesh": mesh() if at is None else at},
            **more}


def on_list(points, w=W, h=H) -> np.ndarray:
    return points * np.array((w, h, w), np.float32)


def picture(rgba, w=8, h=8) -> QImage:
    im = QImage(w, h, QImage.Format.Format_RGBA8888)
    im.fill(QColor(*rgba))
    return im


@pytest.fixture(autouse=True)
def faces_on(monkeypatch):
    monkeypatch.setattr(drawn, "FACES", True)


# ---- the list (no engine needed) --------------------------------------------------------------------------------

def test_the_face_map_is_whole():
    corners = numbers("MAP_CORNERS").astype(int)
    assert PLACES.shape == (468, 2) and 0 <= PLACES.min() and PLACES.max() <= 1
    assert len(corners) == 898 * 3 and set(corners) == set(range(468))


def test_without_the_engine_nothing_is_kept(monkeypatch):
    monkeypatch.setattr(drawn, "FACES", False)
    d = drawn.Drawn(W, H)
    d.face_paint("p", picture((255, 0, 0, 255)), face(), on_list(mesh()))
    d.face_parts(face(), on_list(mesh()))
    d.hide_person(face())
    assert d.faces == []


def test_points_go_through_the_lists_own_move_and_opacity():
    d = drawn.Drawn(W, H)
    d.translate(10, 20)
    d.scale(2, 2)
    d.setOpacity(0.5)
    d.face_paint("p", picture((255, 0, 0, 255)), face(), on_list(mesh()), opacity=0.5)
    (on,) = d.faces
    assert np.allclose(on.points[:, :2], on_list(mesh())[:, :2] * 2 + (10, 20), atol=1e-3)
    assert on.opacity == pytest.approx(0.25) and (on.camera, on.canvas) == ("cam", "b")
    assert np.allclose(on.seen, mesh()[:, :2])


def test_a_face_that_cant_be_drawn_is_left_out():
    d = drawn.Drawn(W, H)
    good = on_list(mesh())
    bad = good.copy()
    bad[5, 0] = np.nan
    d.face_parts(face(), bad)
    d.face_parts(face(), good[:100])
    d.face_parts(face(local={}), good)  # found without detail: no mesh
    d.face_parts(face(at=[]), good)
    d.face_parts(face(source=""), good)
    d.face_parts(face(), good, opacity=0)
    d.face_paint("p", None, face(), good)
    d.hide_person(face(leaf=None))
    assert d.faces == []


def test_the_bridge_sends_faces_between_the_right_pictures(monkeypatch):
    """A place clipped away isn't sent, so what comes after it moves up one."""
    sent = []

    class Engine:
        def upload(self, source_id, frame, order="RGBA", size=None, keep=False):
            sent.append(source_id)

        def draws(self, source_id, w, h, items, faces=()):
            sent.append((items, faces))

    bridge = native_bridge.NativeCanvases.__new__(native_bridge.NativeCanvases)
    bridge.engine, bridge.failed = Engine(), False
    bridge._arts, bridge._last_upload, bridge._media, bridge._lists = {}, {}, {}, 0
    bridge._media_sizes, bridge._held = {}, set()
    d = drawn.Drawn(W, H)
    d.save()
    d.setClipRect(QRectF(0, 0, 10, 10))
    d.image("gone", picture((1, 2, 3, 255)), 100, 100, 8, 8)
    d.restore()
    d.image("under", picture((1, 2, 3, 255)), 0, 0, 8, 8)
    d.face_paint("paint", picture((9, 9, 9, 255)), face(), on_list(mesh()))
    d.image("over", picture((1, 2, 3, 255)), 0, 0, 8, 8)
    d.hide_person(face())
    bridge.draw_list("fx", d)
    items, faces = sent[-1]
    assert [i[0] for i in items] == ["fx/art/under", "fx/art/over"]
    assert [(f["kind"], f["before"], f["picture"]) for f in faces] == [
        (sprigcore.FACE_PAINT, 1, "fx/art/paint"), (sprigcore.FACE_HIDE, 2, "")]
    assert faces[0]["scene"] == native_bridge.canvas_key("b")


def test_a_face_on_the_canvas_keeps_its_leafs_corners():
    leaf = ((0.5, 0.5), (1.0, 0.5), (0.5, 1.0), (1.0, 1.0))
    spot = (0.5, 0.5)
    found = {"box": (0.4, 0.4, 0.2, 0.2), "eyes": (spot, (0.6, 0.5)), "nose": spot, "mouth": spot,
             "ears": (spot, spot), "top": spot, "chin": spot, "size": 0.2, "speed": (0.0, 0.0)}
    assert native_faces.on_canvas(found, leaf)["leaf"] == leaf


# ---- the engine -------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def device():
    with sprigcore.Device(warp=True) as dev:
        yield dev


def send(target, d: drawn.Drawn, **keep) -> None:
    """A list as the bridge sends it."""
    def art(key, image):
        target.upload(f"art/{key}", painted.Frame()(image), "pBGRA", **keep)
        return f"art/{key}"

    items = [(art(k, im), x, y, w, h, turn, crop, opacity, im.width(), im.height())
             for k, im, x, y, w, h, turn, crop, opacity in d.items()]
    faces = [{"kind": on.kind, "before": d.shown[on.before], "picture": art(on.key, on.image) if on.image else "",
              "camera": on.camera, "scene": on.canvas, "opacity": on.opacity, "light": on.light, "skin": on.skin,
              "soft": on.soft, "tint": on.tint, "amount": on.amount, "points": on.points, "seen": on.seen,
              "from_": on.came_from}
             for on in d.faces]
    target.draws("fx", d.width, d.height, items, faces)


def bloom(size):
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="cam", align="top_left"),
                                                       SceneItem(source="fx", align="top_left")])
    return native_snapshot.build([native_snapshot.SceneDraw("b", scene, size)], {})


def draw(device, camera: np.ndarray, d: drawn.Drawn, settle: float = 0.0) -> np.ndarray:
    size = (d.width, d.height)
    device.upload("cam", camera)
    device.upload("fx", np.zeros((4, 4, 4), np.uint8))
    native_snapshot.hand_over(device, bloom(size))
    with sprigcore.Canvas(device, *size) as canvas:
        canvas.render("b")  # the camera leaf's place is known from here
        ends = time.monotonic() + settle
        while True:
            send(device, d)
            canvas.render("b")
            if time.monotonic() >= ends:
                break
            time.sleep(1 / 60)
        got = np.frombuffer(canvas.read_bgra(), np.uint8).reshape(size[1], size[0], 4)[..., [2, 1, 0]].astype(int)
    device.forget("fx")
    device.forget("cam")
    return got


def grey(value=128, w=W, h=H) -> np.ndarray:
    pic = np.full((h, w, 4), value, np.uint8)
    pic[..., 3] = 255
    return pic


def slope() -> np.ndarray:
    """Red grows to the right, green down: a colour says where on the camera it came from."""
    pic = grey()
    pic[..., 0] = np.linspace(20, 235, W)[None, :]
    pic[..., 1] = np.linspace(20, 235, H)[:, None]
    pic[..., 2] = 60
    return pic


@pytest.fixture(scope="module", autouse=True)
def looking():
    """A plugin asks for the camera's faces, as Critter Faces does: the engine then keeps where its leaves are."""
    lib = native_faces.library()
    if lib is not None:
        lib.sc_faces_want(sprigcore.key("cam"), 600.0, 1, 1, 0)
    yield
    if lib is not None:
        lib.sc_faces_want(sprigcore.key("cam"), 0.0, 0, 0, 0)


@needs_engine
def test_the_engine_says_it_draws_on_faces():
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        assert eng.draws_faces()


@needs_engine
def test_paint_lands_where_the_face_map_says(device):
    quarters = np.zeros((64, 64, 4), np.uint8)  # four colours: the paint is neither turned nor flipped
    quarters[:32, :32], quarters[:32, 32:] = (200, 30, 30, 255), (30, 200, 30, 255)
    quarters[32:, :32], quarters[32:, 32:] = (30, 30, 200, 255), (200, 200, 30, 255)
    paint = QImage(quarters.tobytes(), 64, 64, QImage.Format.Format_RGBA8888).copy()
    d = drawn.Drawn(W, H)
    d.face_paint("p", paint, face(), on_list(mesh()), light=0.0)
    got = draw(device, grey(), d)
    for u, v in ((0.35, 0.35), (0.65, 0.35), (0.35, 0.65), (0.65, 0.65)):
        x, y = int((0.25 + u * 0.4) * W), int((0.1 + v * 0.8) * H)
        assert np.abs(got[y, x] - quarters[int(v * 64), int(u * 64), :3]).max() <= 2, (u, v, got[y, x])
    assert np.abs(got[5, 5] - 128).max() <= 1 and np.abs(got[90, 310] - 128).max() <= 1  # off the face: untouched


@needs_engine
def test_paint_takes_the_faces_own_light_whatever_its_skin(device):
    camera = grey(100)
    camera[:, W * 45 // 100:, :3] = 130  # the face's right half in more light
    left, right = (90, int(0.38 * W)), (90, int(0.52 * W))

    def painted_with(light, dim=1.0):
        d = drawn.Drawn(W, H)
        pic = camera.copy()
        pic[..., :3] = (pic[..., :3] * dim).astype(np.uint8)
        d.face_paint("p", picture((120, 120, 120, 255)), face(skin=115 / 255 * dim), on_list(mesh()), light=light)
        return draw(device, pic, d)

    flat = painted_with(0.0)
    assert np.abs(flat[left] - 120).max() <= 1 and np.abs(flat[right] - 120).max() <= 1
    lit = painted_with(1.0)
    assert lit[left][0] < 112 and lit[right][0] > 128
    dark = painted_with(1.0, dim=0.3)  # a much darker face: the same paint, not darker paint
    assert np.abs(dark[left] - lit[left]).max() <= 6 and np.abs(dark[right] - lit[right]).max() <= 6


@needs_engine
def test_parts_are_the_cameras_own_and_the_skin_round_them_is_tinted(device):
    small = mesh(0.3, 0.3, 0.2, 0.4)  # on the camera; drawn twice as big, elsewhere
    at = on_list(mesh(0.1, 0.05, 0.4, 0.8))
    d = drawn.Drawn(W, H)
    d.fill((250, 250, 250, 255), 0, 0, W, H)
    d.face_parts(face(at=small), at, tint=(226, 72, 58))
    camera = slope()
    got = draw(device, camera, d)
    for part in (EYE, LIPS):
        x, y = at[list(part), :2].mean(0)
        cx, cy = small[list(part), :2].mean(0) * (W, H)
        assert np.abs(got[int(y), int(x)] - camera[int(cy), int(cx), :3]).max() <= 4, part
    assert np.abs(got[5, 5] - 250).max() <= 1  # the picture under it is untouched elsewhere
    ex, ey = at[list(EYE), :2].mean(0)
    tall = np.ptp(at[list(EYE), 1])
    under = got[int(ey + tall * 0.68), int(ex)]  # the skin just under the eye
    assert under[0] > under[1] + 60 and under[0] > under[2] + 60, under  # tomato, not the camera's green


@needs_engine
def test_hiding_covers_the_person_with_the_room_and_goes_under_what_follows(device):
    camera = person()
    h, w = camera.shape[:2]
    d = drawn.Drawn(w, h)
    d.hide_person(face())
    d.image("fruit", picture((226, 72, 58, 255)), 118, 40, 20, 20)
    got = draw(device, camera, d, settle=1.5)
    wall = np.array((70, 90, 120))
    assert np.abs(got[50, 128] - (226, 72, 58)).max() <= 2  # the fruit is on top
    assert np.abs(got[25, 128] - wall).max() <= 25, got[25, 128]  # hair gone: a wall is there
    assert np.abs(got[75, 128] - wall).max() <= 45, got[75, 128]  # chin gone
    assert np.abs(got[10, 10] - camera[10, 10, :3]).max() <= 2  # the room itself as it was
    assert np.abs(got[130, 20] - camera[130, 20, :3]).max() <= 2


@needs_engine
def test_a_camera_that_isnt_there_draws_no_parts_and_no_fault(device):
    d = drawn.Drawn(W, H)
    d.face_parts(face(source="nobody"), on_list(mesh()))
    d.hide_person(face(source="nobody"))
    d.face_paint("p", picture((10, 200, 10, 255)), face(source="nobody"), on_list(mesh()), light=1.0)
    got = draw(device, grey(), d)
    assert np.abs(got[90, int(0.45 * W)] - (10, 200, 10)).max() <= 2  # paint needs no camera, only its light does


@needs_engine
def test_eyes_and_mouth_move_with_each_new_camera_picture():
    """The plugin sends its list 30 times a second at most; the eyes on it follow the camera itself."""
    d = drawn.Drawn(W, H)
    d.fill((0, 0, 0, 255), 0, 0, W, H)
    d.face_parts(face(), on_list(mesh()))
    x, y = (int(v) for v in on_list(mesh())[list(LIPS), :2].mean(0))

    def lips(eng, want):
        ends = time.monotonic() + 5
        while time.monotonic() < ends:
            got = np.frombuffer(eng.read_bgra(0), np.uint8).reshape(H, W, 4)[y, x, :3].astype(int)
            if np.abs(got - want).max() <= 2:
                return True
            time.sleep(0.02)
        return False

    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("cam", grey(90), keep=True)
        eng.upload("fx", np.zeros((4, 4, 4), np.uint8))
        native_snapshot.hand_over(eng, bloom((W, H)), native_snapshot.Resources())
        eng.set_canvas(0, W, H)
        eng.show(0, "b")
        assert lips(eng, 90)
        send(eng, d, keep=True)
        time.sleep(0.2)
        assert lips(eng, 90)
        corner = np.frombuffer(eng.read_bgra(0), np.uint8).reshape(H, W, 4)[2, 2, :3]
        assert corner.max() == 0  # the list covers the camera: the lips seen are the ones drawn on it
        eng.upload("cam", grey(200), keep=True)
        assert lips(eng, 200)
        assert not eng.stats()["faulted"]


@needs_engine
def test_wrong_calls_are_refused_not_crashed(device):
    one = {"kind": 1, "before": 0, "picture": "nobody", "camera": "cam", "scene": "b", "opacity": 1.0,
           "points": on_list(mesh()), "seen": mesh()[:, :2]}
    with pytest.raises(sprigcore.NativeError):
        device.draws("fx", W, H, [], [one] * 65)
    device.draws("fx", W, H, [], [one, {**one, "kind": 9}, {**one, "points": np.full((468, 3), np.nan)}])
    device.forget("fx")


# ---- touch-ups --------------------------------------------------------------------------------------------------

def test_touch_ups_wait_for_an_engine_that_has_them(monkeypatch):
    d = drawn.Drawn(W, H)
    d.face_beauty(face(), on_list(mesh()), smooth=1)
    monkeypatch.setattr(drawn, "BEAUTY", True)
    d.face_beauty(face(), on_list(mesh()))  # nothing asked for
    assert d.faces == []
    d.face_beauty(face(), on_list(mesh()), smooth=2, eyes=0.5, under=0.25, glow=-1)
    (on,) = d.faces
    assert (on.kind, on.soft, on.tint) == (sprigcore.FACE_BEAUTY, 1.0, (0.5, 0.25, 0.0))


def skin_with_grain(tone, beard=None) -> np.ndarray:
    """A face-coloured picture with blotches a few pixels wide, the chin darker when it has a beard."""
    spots = np.random.default_rng(3).normal(0, 1, (H // 3 + 1, W // 3 + 1)).repeat(3, 0).repeat(3, 1)[:H, :W]
    pic = np.array(tone, float)[None, None] * (1 + 0.04 * spots[..., None])
    if beard:
        low = int((0.1 + 0.8 * 0.85) * H)
        pic[low:] *= beard
    out = grey()
    out[..., :3] = np.clip(np.round(pic), 0, 255)
    return out


def touched(device, monkeypatch, camera, tone, **how):
    monkeypatch.setattr(drawn, "BEAUTY", True)
    d = drawn.Drawn(W, H)
    light = float(np.dot(tone, (0.2126, 0.7152, 0.0722)) / 255)
    d.face_beauty(face(skin=light), on_list(mesh()), **how)
    return draw(device, camera, d)


def round_point(pic, point, r=6):
    x, y = (int(v) for v in on_list(mesh())[point, :2])
    return pic[y - r:y + r, x - r:x + r, :3].astype(float)


@needs_engine
@pytest.mark.parametrize("tone", [(236, 198, 176), (150, 98, 70), (78, 50, 38)], ids=["light", "brown", "dark"])
def test_smoother_skin_keeps_its_own_colour_on_every_skin(device, monkeypatch, tone):
    camera = skin_with_grain(tone)
    got = touched(device, monkeypatch, camera, tone, smooth=1.0)
    for cheek in (205, 425):
        before, after = round_point(camera, cheek), round_point(got, cheek)
        assert after.std(axis=(0, 1)).max() < before.std(axis=(0, 1)).max() * 0.75, (before.std(), after.std())
        assert np.abs(after.mean((0, 1)) - before.mean((0, 1))).max() <= 2.5
    assert np.abs(got[:12] - camera[:12, :, :3].astype(int)).max() <= 1  # above the face: untouched


@needs_engine
def test_a_beard_stays_a_beard(device, monkeypatch):
    tone = (170, 115, 85)
    camera = skin_with_grain(tone, beard=0.25)
    got = touched(device, monkeypatch, camera, tone, smooth=1.0, glow=1.0, under=1.0)
    x = int(0.45 * W)
    chin = slice(int(0.84 * H), int(0.88 * H)), slice(x - 8, x + 8)
    assert np.abs(got[chin] - camera[chin][..., :3].astype(int)).max() <= 2


@needs_engine
def test_glow_and_clear_eyes_are_only_where_they_belong(device, monkeypatch):
    tone = (150, 98, 70)
    camera = grey()
    camera[..., :3] = tone
    glow = touched(device, monkeypatch, camera, tone, glow=1.0)
    assert 1.08 < round_point(glow, 50, 1).mean() / np.mean(tone) < 1.16
    assert np.abs(round_point(glow, 199, 1) - tone).max() <= 2  # the chin
    lids = touched(device, monkeypatch, camera, tone, eyes=1.0)
    assert np.abs(lids - np.array(tone)).max() <= 2  # all skin, as a shut eye is: nothing to clear
    x, y = (int(v) for v in on_list(mesh())[list(EYE), :2].mean(0))
    camera[y - 3:y + 3, x - 12:x + 12, :3] = 140  # the white of the eye, in this light
    clear = touched(device, monkeypatch, camera, tone, eyes=1.0)
    assert clear[y, x].mean() > 155


# ---- a face reshaped ----------------------------------------------------------------------------------------------

def scaled(points, by) -> np.ndarray:
    """The face made smaller or bigger round its own middle."""
    middle = (points.min(axis=0) + points.max(axis=0)) / 2
    return (middle + (points - middle) * by).astype(np.float32)


def places() -> np.ndarray:
    """A camera picture that says where each dot of it is: red across, green down."""
    out = grey()
    out[..., 0] = np.linspace(20, 235, W).round()[None]
    out[..., 1] = np.linspace(20, 235, H).round()[:, None]
    return out


def reshaped(device, monkeypatch, camera, at, by, **more):
    monkeypatch.setattr(drawn, "WARP", True)
    d = drawn.Drawn(W, H)
    d.face_warp(face(at, **more), on_list(at), scaled(on_list(at), by))
    return draw(device, camera, d)


def test_reshaping_waits_for_an_engine_that_has_it(monkeypatch):
    d = drawn.Drawn(W, H)
    at = on_list(mesh())
    d.face_warp(face(), at, scaled(at, 0.8))
    assert d.faces == []
    monkeypatch.setattr(drawn, "WARP", True)
    d.face_warp(face(), at[:100], scaled(at, 0.8))
    assert d.faces == []
    d.translate(10, 20)
    d.face_beauty(face(), at, smooth=0.5, moved=scaled(at, 0.8))
    (on,) = d.faces
    assert (on.kind, on.soft) == (sprigcore.FACE_WARP, 0.5)
    assert np.allclose(on.came_from, at[:, :2] + (10, 20), atol=1e-3)
    assert np.allclose(on.points[:, :2], scaled(at, 0.8)[:, :2] + (10, 20), atol=1e-3)


@needs_engine
def test_a_face_that_didnt_move_looks_as_it_was(device, monkeypatch):
    camera = places()
    got = reshaped(device, monkeypatch, camera, mesh(), 1.0)
    assert np.abs(got[..., :3].astype(int) - camera[..., :3]).max() <= 2


@needs_engine
@pytest.mark.parametrize("by", [0.75, 1.2], ids=["tiny", "big"])
def test_each_part_of_a_reshaped_face_goes_where_it_was_moved(device, monkeypatch, by):
    camera, at = places(), mesh(0.3, 0.2, 0.3, 0.6)
    got = reshaped(device, monkeypatch, camera, at, by)
    was, now = on_list(at), scaled(on_list(at), by)
    for point in (205, 425, 1, 152, 10, 33, 263):  # cheeks, nose, chin, forehead, eyes
        x, y = was[point, :2].astype(int).clip(0, (W - 1, H - 1))
        to_x, to_y = now[point, :2].astype(int)
        assert np.abs(got[to_y, to_x, :3].astype(int) - camera[y, x, :3]).max() <= 5, point
    assert np.abs(got[:, :30, :3].astype(int) - camera[:, :30, :3]).max() <= 1  # far from the face: untouched
    # and nothing torn between the face and the room: neighbours stay close all the way out
    across = got[int(was[:, 1].mean()), :, 0].astype(int)
    assert np.abs(np.diff(across)).max() <= 6


@needs_engine
def test_a_reshaped_face_at_the_leafs_edge_stays_inside_it(device, monkeypatch):
    """The camera's leaf is the whole canvas here, the face half out of it."""
    camera, at = places(), mesh(-0.12, 0.15, 0.35, 0.7)
    got = reshaped(device, monkeypatch, camera, at, 0.8)
    middle = got[H // 2, :, 0].astype(int)
    assert np.abs(np.diff(middle)).max() <= 25 and middle.min() >= 18  # no dark or smeared band
