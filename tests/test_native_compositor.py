"""The native compositor against today's (docs/native-engine.md, phase 2), and the snapshot it draws from.

The pictures in tests/native_golden are today's compositor's drawing of the cases in tests/native_cases.py.
The engine must draw the same; today's compositor must still draw them too, or they are remade."""

import ctypes
import re
import sys
import time

import numpy as np
import pytest
from PIL import Image

from sprigcast import sprigcore
from sprigcast.core.filters import VideoEffects
from sprigcast.core.scene import Scene, SceneItem, Transition
from sprigcast.render import native_snapshot
from tests import native_cases as nc

CASES = nc.cases(nc.GOLDEN)
IDS = [c.name for c in CASES]


def golden(case) -> np.ndarray:
    return np.asarray(Image.open(nc.GOLDEN / f"{case.name}.png").convert("RGBA"))


# ---- the snapshot (no engine needed) ---------------------------------------------------------------------------

def test_snapshot_keeps_visible_items_in_order_with_shared_effects():
    fx = VideoEffects(blur=2.0)
    scene = Scene(id="b", name="b", canvas="h", items=[
        SceneItem(source="a"), SceneItem(source="hidden", visible=False), SceneItem(source="c", scale_y=0.5,
                                                                                     align="bottom_right")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (64, 36), {"c": 0.25})],
                                  {"a": fx, "c": fx}, {("c", "b"): "sprig"})
    s = built.struct
    assert (s.scene_count, s.item_count, s.effects_count) == (1, 2, 1)
    a, c = s.items[0], s.items[1]
    assert a.source == sprigcore.key("a") and a.part == 0 and a.scale_y == -1.0 and a.fade == 1.0
    assert c.part == sprigcore.key("sprig") and c.scale_y == 0.5 and c.fade == 0.25 and c.align == 8
    assert a.effects == c.effects == 0 and s.effects[0].blur == 2.0
    assert s.scenes[0].width == 64 and s.scenes[0].first_item == 0 and s.scenes[0].item_count == 2


def test_untouched_effects_are_left_out():
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (8, 8))], {"a": VideoEffects()})
    assert built.struct.effects_count == 0 and built.struct.items[0].effects == -1


def test_looks_and_shape_pictures_are_listed():
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (8, 8))],
                                  {"a": VideoEffects(lut="look:warm", shape=7, mask="m.png")})
    assert built.looks == {"look:warm"} and built.masks == {"m.png"}


def test_an_items_shader_goes_into_the_snapshot_with_its_numbers():
    import struct

    from sprigcast.core import shader_files

    shader, _why = shader_files.load("look:duotone")
    numbers = shader_files.values(shader, {"u_mix_amount": 0.5})
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a"), SceneItem(source="c")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (8, 8))],
                                  {"a": VideoEffects(shader="look:duotone", shader_values=numbers),
                                   "c": VideoEffects(shader="look:rainbow"), "x": VideoEffects(shader="no-such-file")})
    assert built.shaders == {"look:duotone", "look:rainbow"}
    still, moving = built.struct.effects[0], built.struct.effects[1]
    assert still.shader == sprigcore.key("shader:look:duotone") and not still.shader_live
    assert moving.shader == sprigcore.key("shader:look:rainbow") and moving.shader_live  # it turns with the time
    slots = bytes(still.shader_numbers)
    assert len(slots) == sprigcore.SHADER_SLOTS * 16
    names = [p.name for p in shader.params]
    at = names.index("mix_amount") * 16
    assert struct.unpack_from("<f", slots, at)[0] == 0.5
    unreadable = native_snapshot.effects_struct(VideoEffects(shader="no-such-file"))
    assert unreadable.shader == 0  # drawn as it is


def test_keys_are_stable_and_never_zero():
    assert sprigcore.key("horizontal") == sprigcore.key("horizontal") != sprigcore.key("vertical")
    assert all(sprigcore.key(str(i)) for i in range(1000))


# ---- today's compositor still draws the pictures -----------------------------------------------------------------

@pytest.fixture(scope="module")
def python_compositor():
    pytest.importorskip("moderngl")
    from sprigcast.render.compositor import Compositor

    try:
        comp = Compositor()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"no OpenGL context: {exc}")
    yield comp
    comp.release()


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_golden_pictures_match_todays_compositor(python_compositor, case):
    stats = nc.compare(nc.draw_python(python_compositor, case), golden(case))
    assert nc.close_enough(stats), f"{case.name}: {stats}; if the change is meant, run python tests/native_cases.py"


@pytest.mark.parametrize("shape", nc.NV12_SHAPES, ids=[n for n, _s, _h in nc.NV12_SHAPES])
def test_golden_nv12_matches_todays_compositor(python_compositor, shape):
    name, size, how = shape
    want = np.asarray(Image.open(nc.GOLDEN / f"{name}.png").convert("L"))
    stats = nc.compare(nc.draw_python(python_compositor, CASES[0], (size, how))[..., None], want[..., None])
    assert nc.close_enough(stats), f"{name}: {stats}; if the change is meant, run python tests/native_cases.py"


# ---- the native engine draws the same ----------------------------------------------------------------------------

needs_engine = pytest.mark.skipif(not sprigcore.available(), reason="sprigcore.dll isn't built here")
# Device and Canvas: the engine on Windows, its OpenGL compositor on macOS and Linux (docs/native-engine.md).
needs_drawing = pytest.mark.skipif(not sprigcore.drawing_available(), reason="libsprigcore isn't built here")
@pytest.fixture(scope="module")
def device():
    with sprigcore.Device(warp=True) as dev:
        yield dev


@needs_drawing
@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_native_engine_draws_like_todays_compositor(device, case, tmp_path):
    got = nc.draw_native(device, case)
    stats = nc.compare(got, golden(case))
    if not nc.close_enough(stats):
        Image.fromarray(got, "RGBA").save(tmp_path / f"{case.name}-native.png")
    assert nc.close_enough(stats), f"{case.name}: {stats} (native picture in {tmp_path})"


@needs_drawing
def test_a_picture_made_bigger_keeps_its_edges(device):
    """An edge eight times as big: plain smooth reading climbs it evenly, 25 a pixel; the sharper curve is steeper in
    the middle. At the picture's own size every pixel is the picture's own."""
    pic = np.zeros((16, 16, 4), np.uint8)
    pic[..., 3] = 255
    pic[:, 8:, :3] = 200
    device.upload("edge", pic)
    draws = [native_snapshot.SceneDraw(k, Scene(id=k, name=k, canvas="h", items=[
        SceneItem(source="edge", scale=scale, align="top_left")]), (128, 128)) for k, scale in (("big", 8), ("own", 1))]
    device.set_snapshot(native_snapshot.build(draws, {}).struct)
    with sprigcore.Canvas(device, 128, 128) as canvas:
        canvas.render("big", 0.0)
        row = np.frombuffer(canvas.read_bgra(), np.uint8).reshape(128, 128, 4)[64, :, 0].astype(int)
        canvas.render("own", 0.0)
        own = np.frombuffer(canvas.read_bgra(), np.uint8).reshape(128, 128, 4)[:16, :16]
    device.forget("edge")
    assert np.diff(row).max() >= 30, row[50:78]
    assert row[:40].max() == 0 and row[88:].min() == 200  # flat away from the edge, right to the picture's own rim
    assert (own[..., :3] == pic[..., :3]).all()


@needs_drawing
@pytest.mark.parametrize("shape", nc.NV12_SHAPES, ids=[n for n, _s, _h in nc.NV12_SHAPES])
def test_native_nv12_is_what_todays_compositor_gives_encoders(device, shape, tmp_path):
    name, size, how = shape
    want = np.asarray(Image.open(nc.GOLDEN / f"{name}.png").convert("L"))
    got = nc.draw_native(device, CASES[0], (size, how))
    stats = nc.compare(got[..., None], want[..., None])
    if not nc.close_enough(stats):
        Image.fromarray(got, "L").save(tmp_path / f"{name}-native.png")
    assert nc.close_enough(stats), f"{name}: {stats} (native picture in {tmp_path})"


@needs_drawing
def test_a_shader_file_the_card_wont_take_says_why_and_the_picture_is_drawn_as_it_is(device, tmp_path):
    """The reader passes anything shaped like a shader; the graphics card's compiler has the last word."""
    bad = tmp_path / "bad.shader"
    bad.write_text("float4 mainImage(VertData v_in) : TARGET { return image.Sample(textureSampler, v_in.uv) * nothing; }")
    pic = nc.picture(32, 32)
    scene = Scene(id="h", name="h", canvas="h", items=[SceneItem(source="a", align="top_left")])
    resources = native_snapshot.Resources()
    drawn = []
    for fx in (VideoEffects(), VideoEffects(shader=str(bad))):
        device.upload("a", pic, "RGBA", None)
        built = native_snapshot.build([native_snapshot.SceneDraw("h", scene, (32, 32))], {"a": fx})
        native_snapshot.hand_over(device, built, resources)
        with sprigcore.Canvas(device, 32, 32) as canvas:
            canvas.render("h", 0.0)
            drawn.append(bytes(canvas.read_bgra()))
    assert "can't read yet" in resources.load_errors[str(bad)] and "nothing" in resources.load_errors[str(bad)]
    assert drawn[0] == drawn[1]
    device.forget("a")


@needs_drawing
@pytest.mark.parametrize("kind", [1, 2])
def test_a_fault_shuts_the_device_off_not_the_app(kind):
    """The crash gate: a C++ exception or an access violation inside the engine becomes an error, the device
    refuses further work, and a new device works."""
    dev = sprigcore.Device(warp=True)
    lib = sprigcore._lib() or sprigcore._gl_lib()
    assert lib.sc_debug_fault(dev.handle, kind) == -5
    with pytest.raises(sprigcore.NativeError) as e:
        sprigcore.Canvas(dev, 8, 8)
    assert e.value.code == sprigcore.FAULTED
    dev.close()
    with sprigcore.Device(warp=True) as fresh, sprigcore.Canvas(fresh, 8, 8) as c:
        c.clear(0, 1, 0)


@needs_drawing
def test_a_sprig_snapshot_is_the_engines_own_copy(device):
    """The engine draws from its copy: the arrays Python built can go right after handing over."""
    pic = nc.picture(16, 16)
    device.upload("a", pic)
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (16, 16))], {})
    device.set_snapshot(built.struct)
    del built
    import gc

    gc.collect()
    with sprigcore.Canvas(device, 16, 16) as c:
        c.render("b")
        got = np.frombuffer(c.read_bgra(), np.uint8).reshape(16, 16, 4)[..., [2, 1, 0, 3]]
    assert np.abs(got.astype(int) - pic.astype(int)).max() <= 1
    device.forget("a")


@needs_drawing
def test_a_held_copy_keeps_the_picture_while_the_source_moves_on(device):
    """Device.hold: a still copy of a source's picture, or of a sprig's drawing, as a source of its own (an item
    frozen on its own is drawn from it). The source itself goes on live."""
    first, second = nc.picture(16, 16, seed=1), nc.picture(16, 16, seed=5)

    def drawn(key):
        with sprigcore.Canvas(device, 16, 16) as c:
            c.render(key)
            return np.frombuffer(c.read_bgra(), np.uint8).reshape(16, 16, 4)[..., [2, 1, 0, 3]].astype(int)

    assert device.hold("still", source="a") is False  # nothing to copy yet
    device.upload("a", first)
    inner = native_snapshot.SceneDraw("inner", nc.scene("inner", [SceneItem(source="a", align="top_left")]), (16, 16))
    live = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a", align="top_left")])
    froze = Scene(id="f", name="f", canvas="h", items=[SceneItem(source="a", align="top_left")])
    sprig = Scene(id="s", name="s", canvas="h", items=[SceneItem(source="p", align="top_left")])
    draws = [inner, native_snapshot.SceneDraw("b", live, (16, 16)), native_snapshot.SceneDraw("f", froze, (16, 16)),
             native_snapshot.SceneDraw("s", sprig, (16, 16))]
    parts = {("p", "s"): "inner"}
    native_snapshot.hand_over(device, native_snapshot.build(draws, {}, parts), native_snapshot.Resources())
    assert device.hold("still", source="a") and device.hold("still-sprig", scene="inner")
    assert device.hold("none", scene="no such scene") is False
    device.upload("a", second)
    built = native_snapshot.build(draws, {}, parts, {"f/a": "still", "s/p": "still-sprig"})
    native_snapshot.hand_over(device, built, native_snapshot.Resources())
    assert np.abs(drawn("b") - second.astype(int)).max() <= 1  # live where it isn't frozen
    assert np.abs(drawn("f") - first.astype(int)).max() <= 1
    assert np.abs(drawn("s") - first.astype(int)).max() <= 2
    for gone in ("a", "still", "still-sprig"):
        device.forget(gone)


@needs_drawing
def test_a_sprig_laid_over_the_whole_canvas_draws_as_its_items_would(device):
    """A sprig placed at 0, 0 at the canvas's size, untouched (what a nested scene from OBS becomes), is drawn
    straight onto the canvas: no picture of its own. The canvas must come out as if its items were placed there,
    sprigs inside it included, and the same sprig placed small elsewhere still gets its picture."""
    w, h = nc.W, nc.H
    uploads = [("bg", nc.picture(w, h, seed=9), "RGBA", None), ("a", nc.picture(64, 48, seed=1, alpha=True), "RGBA", None),
               ("e", nc.picture(48, 32, seed=2, alpha=True), "RGBA", None)]
    a = SceneItem(source="a", x=10, y=10, align="top_left")
    e = SceneItem(source="e", x=40, y=20, align="top_left")
    small = SceneItem(source="ps", x=80, y=40, scale=0.5, align="top_left")
    inner = native_snapshot.SceneDraw("inner", nc.scene("inner", [a]), (w, h))
    outer = native_snapshot.SceneDraw("outer", nc.scene("outer", [SceneItem(source="pi", align="top_left"), e]), (w, h))
    nested = nc.Case("laid_over", uploads,
                     [inner, outer, nc.bloom([SceneItem(source="bg", align="top_left"),
                                              SceneItem(source="po", align="top_left"), small])],
                     {}, {("pi", "outer"): "inner", ("po", "h"): "outer", ("ps", "h"): "inner"})
    flat = nc.Case("laid_over_flat", uploads,
                   [inner, nc.bloom([SceneItem(source="bg", align="top_left"), a, e, small])],
                   {}, {("ps", "h"): "inner"})
    got, want = nc.draw_native(device, nested), nc.draw_native(device, flat)
    assert np.abs(got.astype(int) - want.astype(int)).max() <= 2
    without = nc.Case("laid_over_bare", uploads, [nc.bloom([SceneItem(source="bg", align="top_left")])], {}, {})
    bare = nc.draw_native(device, without)
    assert np.abs(got[45:, 85:].astype(int) - bare[45:, 85:].astype(int)).max() > 16  # the small one is there
    # Faded, the whole sprig fades as one picture (not each item over the other): that keeps its own picture.
    faded = nc.Case("laid_over_faded", uploads,
                    [inner, outer, nc.bloom([SceneItem(source="bg", align="top_left"),
                                             SceneItem(source="po", align="top_left")], {"po": 0.5})],
                    {}, {("pi", "outer"): "inner", ("po", "h"): "outer"})
    half = nc.draw_native(device, faded).astype(int)
    full = nc.draw_native(device, nc.Case("laid_over_full", uploads, faded.scenes[:2] + [nc.bloom(
        [SceneItem(source="bg", align="top_left"), SceneItem(source="po", align="top_left")])], {},
        faded.parts)).astype(int)
    assert np.abs(half - (full + bare.astype(int)) // 2).max() <= 3


@needs_drawing
def test_a_sprig_that_only_wraps_one_picture_draws_as_that_picture_would(device):
    """OBS gardens wrap each browser page in a nested scene and cut, scale and place that: the sprig holds one
    source of its own size, untouched. Its placement is drawn straight from the source (no picture for the
    sprig), and must look as the source placed that way would: cut, scaled, turned, filtered, faded, and through
    a second wrapper too. A wrapper whose source is moved inside it is not one: it keeps its picture."""
    w, h = nc.W, nc.H
    uploads = [("bg", nc.picture(w, h, seed=9), "RGBA", None), ("page", nc.picture(w, h, seed=3, alpha=True), "RGBA", None)]
    how = {"x": 30, "y": 12, "scale": 0.59, "crop": (20, 6, 30, 10), "rotation": 8, "align": "top_left"}
    fx = {"placed": VideoEffects(shape=nc.SHAPE_IDS["circle"], border=2.0, opacity=0.8)}
    wrap = native_snapshot.SceneDraw("wrap", nc.scene("wrap", [SceneItem(source="page", align="top_left")]), (w, h))
    wrap2 = native_snapshot.SceneDraw("wrap2", nc.scene("wrap2", [SceneItem(source="inner", align="top_left")]), (w, h))
    bg = SceneItem(source="bg", align="top_left")
    wrapped = nc.Case("wrapped", uploads, [wrap, wrap2, nc.bloom([bg, SceneItem(source="placed", **how)], {"placed": 0.7})],
                      fx, {("inner", "wrap2"): "wrap", ("placed", "h"): "wrap2"})
    direct = nc.Case("wrapped_direct", uploads, [nc.bloom([bg, SceneItem(source="page", **how)], {"page": 0.7})],
                     {"page": fx["placed"]}, {})
    got, want = nc.draw_native(device, wrapped), nc.draw_native(device, direct)
    stats = nc.compare(got, want)
    assert stats["max"] <= 3, stats
    assert nc.compare(got, nc.draw_native(device, nc.Case("bare", uploads, [nc.bloom([bg])])))["mean"] > 1  # it shows
    moved = native_snapshot.SceneDraw("wrap", nc.scene("wrap", [SceneItem(source="page", x=40, y=0, align="top_left")]),
                                      (w, h))
    off = nc.draw_native(device, nc.Case("wrapped_moved", uploads, [moved, nc.bloom([bg, SceneItem(source="placed", **how)])],
                                         {}, {("placed", "h"): "wrap"}))
    plain = nc.draw_native(device, nc.Case("wrapped_plain", uploads, [wrap, nc.bloom([bg, SceneItem(source="placed", **how)])],
                                           {}, {("placed", "h"): "wrap"}))
    assert nc.compare(off, plain)["mean"] > 0.5  # the page sits 40 px to the right inside its sprig


def _nv12(i420_rows: np.ndarray, w: int, h: int) -> np.ndarray:
    """The same picture as NV12: Y rows, then U and V interleaved (UVUV...)."""
    uv = i420_rows[h:]
    inter = np.empty_like(uv)
    inter[:, 0::2], inter[:, 1::2] = uv[:, : w // 2], uv[:, w // 2:]
    return np.concatenate([i420_rows[:h], inter])


@needs_drawing
def test_an_nv12_picture_draws_exactly_as_its_i420_twin(device):
    """Zero-copy, step 1: an NV12 picture (repacked on the card, or here on a card that can't read NV12)
    lands in the compositor line for line the same as the I420 upload of it."""
    w, h = 48, 32
    i420 = nc.i420(nc.picture(w, h, seed=3))
    nv12 = _nv12(i420, w, h)
    drawn = []
    for key, rows, order in (("i", i420, "I420/709/tv"), ("n", nv12, "NV12/709/tv"), ("n", nv12, "NV12/709/tv")):
        device.upload(key, rows, order)
        scene = Scene(id="s" + key, name="s", canvas="h", items=[SceneItem(source=key, align="top_left")])
        built = native_snapshot.build([native_snapshot.SceneDraw("s" + key, scene, (w, h))], {})
        device.set_snapshot(built.struct)
        with sprigcore.Canvas(device, w, h) as c:
            c.render("s" + key)
            drawn.append(c.read_bgra())
    assert drawn[0] == drawn[1] == drawn[2]  # the second NV12 upload reuses the source's textures
    device.forget("i")
    device.forget("n")


# ---- the engine's own frame loop (phase 2, part 2) ------------------------------------------------------------------

STILL_CASES = [c for c in CASES if c.times == (0.0,) and c.transition is None]  # the engine draws at its own clock


@needs_engine
@pytest.mark.parametrize("case", STILL_CASES, ids=[c.name for c in STILL_CASES])
def test_the_engines_frame_loop_draws_like_todays_compositor(case, tmp_path):
    """The same cases, drawn by the engine's frame thread from work handed over without waiting."""
    main = case.scenes[-1]
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        for source_id, array, order, size in case.uploads:
            eng.upload(source_id, array, order, size, keep=True)
        native_snapshot.hand_over(eng, native_snapshot.build(case.scenes, case.effects, case.parts),
                                  native_snapshot.Resources())
        eng.set_canvas(0, *main.size)
        eng.show(0, main.key)
        bgra = np.frombuffer(eng.read_bgra(0), np.uint8).reshape(main.size[1], main.size[0], 4)
        stats = eng.stats()
    got = np.ascontiguousarray(bgra[..., [2, 1, 0, 3]])
    diff = nc.compare(got, golden(case))
    if not nc.close_enough(diff):
        Image.fromarray(got, "RGBA").save(tmp_path / f"{case.name}-engine.png")
    assert nc.close_enough(diff), f"{case.name}: {diff} (engine picture in {tmp_path})"
    assert stats["running"] and not stats["faulted"] and stats["ticks"] >= 2


@needs_engine
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="only Linux can be told its screens sleep")
def test_a_screenshot_is_drawn_while_every_screen_sleeps(monkeypatch):
    """Mac, build 4 (2026-12-26): each canvas waited 2 s for nothing, then Python drew the screenshot (4.9 s)."""
    monkeypatch.setenv("SPRIGCAST_TEST_SCREENS_ASLEEP", "1")
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.set_canvas(0, 64, 36)
        time.sleep(1.0)
        before = eng.stats()["ticks"]
        assert len(eng.read_bgra(0)) == 64 * 36 * 4
        time.sleep(0.5)
        after = eng.stats()["ticks"]
        time.sleep(0.5)
        assert before <= 1 and after > before and eng.stats()["ticks"] == after  # asleep again at once


@needs_engine
def test_the_engines_first_device_has_its_shaders_made_ready(caplog):
    """Every device the frame thread makes is warmed (a tiny bloom of each texture kind drawn once), its first one
    too: until build 9 only a device made again after a fault was, and a Mac's first bloom took 633 ms."""
    caplog.set_level("INFO", logger="sprigcast.native")
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and "shaders made ready" not in caplog.text:
            sprigcore.drain_log()
            time.sleep(0.05)
        assert eng.stats()["running"]
    if sys.platform != "win32":  # (Direct3D warms its shaders on its own thread, said in its own words)
        # In this system's own words: a software renderer (llvmpipe on CI) says the CPU draws (Lichen, build 19)
        assert ("the graphics card's shaders made ready in" in caplog.text
                or re.search(r"shaders made ready in \d+ ms \(the CPU's drawing \(\w", caplog.text)), caplog.text


@needs_engine
@pytest.mark.parametrize("keep", [True, False], ids=["still", "stream"])
def test_a_resting_picture_leaves_the_card_and_comes_back_the_same(keep):
    """Hemlock, 2026-12-25: 47 plugins off screen kept about 180 MB, their pictures and the engine's spare copies."""
    pic = np.zeros((360, 640, 4), np.uint8)  # a plugin's card: mostly see-through, so it packs
    pic[40:200, 60:400] = (30, 90, 200, 255)
    pic[80:90, 100:300] = (120, 120, 60, 128)
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (640, 360))], {})

    def note_until(words):
        deadline = time.monotonic() + 10
        while words not in (note := eng.memory_note()) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert words in note, note

    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("a", pic, keep=keep)
        eng.set_snapshot(built.struct)
        eng.set_canvas(0, 640, 360)
        eng.show(0, "b")
        want = eng.read_bgra(0)
        assert any(want)
        eng.rest("a", 3600)  # off screen for a moment: nothing changes
        assert eng.read_bgra(0) == want
        eng.shown_again("a")
        assert eng.read_bgra(0) == want
        eng.upload("a", pic, keep=keep)
        assert eng.read_bgra(0) == want
        eng.rest("a", 0)
        note_until("0 sources ")
        eng.shown_again("a")
        assert eng.read_bgra(0) == want
        note_until("1 sources ")
        # A new picture while it rests: that one shows, not the one it had.
        eng.rest("a", 0)
        note_until("0 sources ")
        eng.upload("a", pic[::-1].copy(), keep=keep)
        eng.shown_again("a")
        turned = eng.read_bgra(0)
        assert turned != want and any(turned)
        assert eng.stats()["rebuilds"] == 0


@needs_engine
@pytest.mark.skipif(sys.platform != "win32", reason="the Windows engine's (Direct3D)")
def test_the_driver_is_asked_for_a_let_go_pictures_memory(monkeypatch, caplog):
    """The PC's driver kept 262 MB on the card after a plugin bloom's pictures were let go (0.7 test build 5)."""
    monkeypatch.setenv("SPRIGCAST_CARD_TIDY_MB", "2")
    caplog.set_level("INFO")
    big, small = np.full((720, 1280, 4), 200, np.uint8), np.full((90, 160, 4), (9, 90, 200, 255), np.uint8)
    items = [SceneItem(source="b", align="top_left"), SceneItem(source="s", x=50, y=60, align="top_left")]
    scene = Scene(id="b", name="b", canvas="h", items=items)
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (640, 360))], {})
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("b", big, keep=True)
        eng.upload("s", small, keep=True)
        eng.set_snapshot(built.struct)
        eng.set_canvas(0, 640, 360)
        eng.show(0, "b")
        want = eng.read_bgra(0)
        time.sleep(11)  # it looks every 10 s: once with the big picture held
        eng.rest("b", 0)
        deadline = time.monotonic() + 35
        while "for unused memory back" not in caplog.text and time.monotonic() < deadline:
            time.sleep(0.2)
            sprigcore.drain_log()
        assert "for unused memory back" in caplog.text
        eng.shown_again("b")
        assert eng.read_bgra(0) == want  # and it draws on as before
        assert eng.stats()["rebuilds"] == 0


@needs_engine
def test_a_sprig_nothing_shows_gives_back_its_picture_and_comes_back_the_same(monkeypatch):
    """24 sprigs' pictures, 8 MB each, stayed on the PC's card long after their bloom left (0.7 test build 4). One
    on the canvas, or inside one that is, stays; the others go after a while and are drawn again when shown."""
    monkeypatch.setenv("SPRIGCAST_SPRIGS_KEPT_S", "1")
    art = np.full((90, 160, 4), (200, 60, 40, 255), np.uint8)
    items = [SceneItem(source="a", x=20, y=30, align="top_left"), SceneItem(source="a", x=300, y=200, align="top_left")]
    sprig = Scene(id="s", name="s", canvas="h", items=items)
    shows = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="p", x=40, y=20, scale=0.5, align="top_left")])
    other = Scene(id="o", name="o", canvas="h", items=[SceneItem(source="a", align="top_left")])
    draws = [native_snapshot.SceneDraw(k.id, k, (640, 360)) for k in (sprig, shows, other)]
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        def note_until(words, seconds):
            deadline = time.monotonic() + seconds
            while words not in (note := eng.memory_note()) and time.monotonic() < deadline:
                time.sleep(0.05)
            assert words in note, note

        eng.upload("a", art, keep=True)
        native_snapshot.hand_over(eng, native_snapshot.build(draws, {}, {("p", "b"): "s"}), native_snapshot.Resources())
        eng.set_canvas(0, 640, 360)
        eng.show(0, "b")
        want = eng.read_bgra(0)
        assert any(want)
        note_until("sprigs 1 MB", 5)
        until = time.monotonic() + 2.5
        while time.monotonic() < until:  # drawn on the canvas: it stays, though nothing in it changes
            assert eng.read_bgra(0) == want
            time.sleep(0.1)
        assert "sprigs 1 MB" in eng.memory_note()
        eng.show(0, "o")
        assert eng.read_bgra(0) != want
        note_until("sprigs 0 MB", 25)  # Windows looks every 10 s
        eng.show(0, "b")
        assert eng.read_bgra(0) == want
        assert eng.stats()["rebuilds"] == 0


@needs_engine
def test_a_resting_list_lets_go_of_its_drawing_and_comes_back_the_same():
    """A plugin drawn from a list (core/drawn.py): its drawing goes, the pictures in it stay."""
    art = np.full((40, 60, 4), (200, 60, 40, 255), np.uint8)
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (640, 360))], {})
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("a/art", art, keep=True)
        eng.draws("a", 640, 360, [("a/art", 100, 50, 60, 40, 0, (0, 0, 0, 0), 1.0, 60, 40)])
        eng.set_snapshot(built.struct)
        eng.set_canvas(0, 640, 360)
        eng.show(0, "b")
        want = eng.read_bgra(0)
        assert any(want) and "drawn lists 1 MB" in eng.memory_note()
        eng.rest("a", 0)
        deadline = time.monotonic() + 10
        while "drawn lists 0 MB" not in (note := eng.memory_note()) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert "drawn lists 0 MB" in note and "1 sources " in note, note
        eng.shown_again("a")
        assert eng.read_bgra(0) == want


@needs_engine
def test_a_resting_photo_stays_on_the_card():
    """A picture that doesn't pack and that nothing else keeps can't come back from memory, so it isn't let go."""
    photo = np.random.default_rng(1).integers(0, 255, (300, 300, 4), np.uint8)
    photo[..., 3] = 255
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (300, 300))], {})
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("a", photo)
        eng.set_snapshot(built.struct)
        eng.set_canvas(0, 300, 300)
        eng.show(0, "b")
        want = eng.read_bgra(0)
        eng.rest("a", 0)
        for _ in range(3):
            assert eng.read_bgra(0) == want
        eng.shown_again("a")
        assert eng.read_bgra(0) == want


@needs_engine
def test_the_engine_rebuilds_after_faults_and_its_kept_pictures_come_back(device):
    pic = nc.picture(16, 16)
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (16, 16))], {})
    device.upload("a", pic)
    device.set_snapshot(built.struct)
    with sprigcore.Canvas(device, 16, 16) as c:
        c.render("b")
        want = c.read_bgra()
    device.forget("a")
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("a", pic, keep=True)
        eng.set_snapshot(built.struct)
        eng.set_canvas(0, 16, 16)
        eng.show(0, "b")
        assert eng.read_bgra(0) == want
        for n, kind in enumerate((1, 3), start=1):  # a C++ exception, a lost graphics card
            eng.debug_fault(kind)
            deadline = time.monotonic() + 3
            while eng.stats()["rebuilds"] < n and time.monotonic() < deadline:
                time.sleep(0.02)
            stats = eng.stats()
            assert stats["rebuilds"] == n and not stats["faulted"]
            assert eng.read_bgra(0) == want
        eng.set_canvas(0, 0, 0)
        with pytest.raises(sprigcore.NativeError):
            eng.read_bgra(0)


@needs_engine
@pytest.mark.parametrize("still", ["card", "photo"])
def test_a_kept_still_is_packed_and_comes_back_the_same(device, still):
    pic = np.zeros((180, 320, 4), np.uint8)
    if still == "card":  # a card on nothing, as most stills are: packed
        pic[30:150, 40:280] = (40, 90, 60, 255)
        pic[60:90, 60:200] = np.random.default_rng(1).integers(0, 255, (30, 140, 4), np.uint8)
    else:  # no two pixels alike: kept as it came
        pic[...] = np.random.default_rng(2).integers(0, 255, pic.shape, np.uint8)
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (320, 180))], {})
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("a", pic, keep=True)
        eng.set_snapshot(built.struct)
        eng.set_canvas(0, 320, 180)
        eng.show(0, "b")
        want = eng.read_bgra(0)
        assert any(want[:4000]) or any(want)
        eng.debug_fault(3)
        deadline = time.monotonic() + 5
        while eng.stats()["rebuilds"] < 1 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert eng.stats()["rebuilds"] == 1 and eng.read_bgra(0) == want


@needs_engine
def test_an_empty_picture_is_one_dot_and_looks_the_same(device):
    """A plugin with nothing to show: its filters (a border round its box) come out as with the whole empty picture."""
    from sprigcast.core import painted
    from sprigcast.render.native_bridge import CLEAR_DOT

    empty = painted.clear_frame(200, 100)
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a", align="center")])
    fx = {"a": VideoEffects(shape=nc.SHAPE_IDS["circle"], border=4.0, opacity=0.8, border_color=(1.0, 0.5, 0.0))}
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (320, 180))], fx)
    shown = []
    for frame, size in ((np.asarray(empty), None), (CLEAR_DOT, (200, 100))):
        device.upload("a", frame, "RGBA", size)
        device.set_snapshot(built.struct)
        with sprigcore.Canvas(device, 320, 180) as c:
            c.render("b")
            shown.append(c.read_bgra())
        device.forget("a")
    assert shown[0] == shown[1]
    assert any(shown[0])  # (the border shows)


def _next_output_frame(eng, share: bool, within: float) -> bool:
    """Whether output slot 0 of canvas 0 hands over a frame within `within` seconds (given straight back)."""
    end = time.monotonic() + within
    while time.monotonic() < end:
        if share:
            state, frame, _dropped = eng.take_texture(0, 0)
            if state < 0:
                pytest.skip("this device can't keep output frames on the card")
            if frame is not None:
                texture, pool, entry, _drawn = frame
                sprigcore.com_release(texture)
                eng.give_back(0, 0, pool, entry)
                return True
        elif eng.take_output(0, 0, 64, 36) is not None:
            return True
        time.sleep(0.01)
    return False


@needs_engine
@pytest.mark.parametrize("share", [True, False], ids=["on-card", "memory"])
def test_outputs_made_again_while_a_frame_is_stuck_still_get_frames(share):
    """Stuck-frame crash run (2026-11-17): the outputs were made again while the frame thread was stuck; it came
    back to the same size under a new setting, kept its old texture pool, and the stream froze for good."""
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.set_canvas(0, 64, 36)
        eng.set_output(0, 0, 64, 36, share=share)
        assert _next_output_frame(eng, share, 5.0)
        eng.debug_fault(4)  # the next frame sticks for 3 s
        time.sleep(0.5)
        assert eng.stats()["running"]
        eng.set_output(0, 0, 0, 0)  # what reset_outputs and the next tick do, both inside the stuck frame
        eng.set_output(0, 0, 64, 36, share=share)
        time.sleep(3.0)
        assert _next_output_frame(eng, share, 5.0), "no frames after the stuck frame"
        assert not eng.stats()["faulted"]


@needs_engine
@pytest.mark.parametrize("shape", nc.NV12_SHAPES[:2], ids=[n for n, _s, _h in nc.NV12_SHAPES[:2]])
def test_the_engines_outputs_in_memory_are_the_picture(shape, tmp_path):
    """Virtual camera on native (PC, 2026-11-17): every frame flat dark green. Its frames come from an engine
    output read back to memory: those frames must be the canvas, as Python's compositor gives encoders."""
    name, size, how = shape
    case = CASES[0]
    main = case.scenes[-1]
    want = np.asarray(Image.open(nc.GOLDEN / f"{name}.png").convert("L"))
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        for source_id, array, order, layout in case.uploads:
            eng.upload(source_id, array, order, layout, keep=True)
        native_snapshot.hand_over(eng, native_snapshot.build(case.scenes, case.effects, case.parts),
                                  native_snapshot.Resources())
        eng.set_canvas(0, *main.size)
        eng.show(0, main.key)
        eng.read_bgra(0)  # drawn by now
        eng.set_output(0, 0, size[0], size[1], how)
        got, end = None, time.monotonic() + 5.0
        while time.monotonic() < end:
            frame = eng.take_output(0, 0, size[0], size[1])
            if frame is not None:
                got = frame[0]  # the newest one wins: the first may predate the picture
            elif got is not None:
                break
            time.sleep(0.05)
    assert got is not None, "no output frame"
    planes = nc.nv12_picture(got, size)
    stats = nc.compare(planes[..., None], want[..., None])
    if not nc.close_enough(stats):
        Image.fromarray(planes, "L").save(tmp_path / f"{name}-engine-output.png")
    assert nc.close_enough(stats), f"{name}: {stats} (engine output in {tmp_path})"



@needs_engine
@pytest.mark.skipif(sys.platform == "win32", reason="a Mac screen helper's file: the OpenGL engine's")
def test_the_engine_shows_a_mac_screen_helpers_file_without_python_copying_it(tmp_path):
    """sources/mac_screen.py Feed: the helper's three BGRA slots (rows padded), mapped by the engine itself; Python
    only says which slot holds the newest picture."""
    import os

    w, h, stride = 16, 8, 16 * 4 + 64
    slot_bytes = stride * h
    path = tmp_path / "screen"
    data = np.zeros((3, h, stride), np.uint8)
    for slot, colour in enumerate(((255, 0, 0), (0, 255, 0), (0, 0, 255))):  # BGR: blue, green, red
        rows = data[slot, :, : w * 4].reshape(h, w, 4)
        rows[..., :3] = colour
        rows[..., 3] = 255
    path.write_bytes(data.tobytes())
    fd = os.open(path, os.O_RDONLY)
    os.unlink(path)  # as the Mac reader does: the engine maps its own copy of the descriptor
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="screen", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (w, h))], {})
    try:
        with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
            eng.set_snapshot(built.struct)
            eng.set_canvas(0, w, h)
            eng.show(0, "b")
            eng.attach_shared("screen", f"fd:{fd}:{os.fstat(fd).st_ino}")
            for slot, want in ((1, (0, 255, 0)), (2, (0, 0, 255))):
                eng.shared_frame("screen", slot, w, h, stride, slot_bytes)
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline:
                    bgra = np.frombuffer(eng.read_bgra(0), np.uint8).reshape(h, w, 4)
                    if tuple(bgra[h // 2, w // 2, :3]) == want:
                        break
                    time.sleep(0.02)
                assert tuple(bgra[h // 2, w // 2, :3]) == want, (slot, bgra[h // 2, w // 2])
            os.close(fd)  # Python's copy gone: the engine still shows what it mapped
            fd = -1
            eng.shared_frame("screen", 0, w, h, stride, slot_bytes)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                bgra = np.frombuffer(eng.read_bgra(0), np.uint8).reshape(h, w, 4)
                if tuple(bgra[h // 2, w // 2, :3]) == (255, 0, 0):
                    break
                time.sleep(0.02)
            assert tuple(bgra[h // 2, w // 2, :3]) == (255, 0, 0)
            eng.shared_frame("screen", 0, w, h, stride, slot_bytes * 9)  # a place past the file: left out, no fault
            time.sleep(0.1)
            assert not eng.stats()["faulted"]
            eng.attach_shared("screen", f"fd:999999:1")  # no such file: said once, keeps its picture
            time.sleep(0.1)
            assert not eng.stats()["faulted"]
    finally:
        if fd >= 0:
            os.close(fd)


@needs_engine
@pytest.mark.skipif(sys.platform == "win32", reason="a Mac screen helper's file: the OpenGL engine's")
def test_a_shrunk_mac_screen_picture_is_drawn_at_the_screens_own_size(tmp_path):
    """Maple (Mac, 0.6 test build 4): a screen shown small is captured small (mac_shrunk), and the engine drew that
    picture at its own size, a quarter of the leaf. Told the source's size (media_size), it fills the leaf."""
    import os

    w, h, stride = 8, 4, 8 * 4  # the shrunk picture; the screen itself is 16 x 8
    data = np.zeros((h, stride), np.uint8)
    rows = data[:, : w * 4].reshape(h, w, 4)
    rows[..., 1], rows[..., 3] = 255, 255  # green
    path = tmp_path / "screen"
    path.write_bytes(data.tobytes())
    fd = os.open(path, os.O_RDONLY)
    os.unlink(path)
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="screen", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (16, 8))], {})
    try:
        with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
            eng.set_snapshot(built.struct)
            eng.set_canvas(0, 16, 8)
            eng.show(0, "b")
            eng.media_size("screen", (16, 8))
            eng.attach_shared("screen", f"fd:{fd}:{os.fstat(fd).st_ino}")
            eng.shared_frame("screen", 0, w, h, stride, stride * h)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                bgra = np.frombuffer(eng.read_bgra(0), np.uint8).reshape(8, 16, 4)
                if bgra[1, 1, 1] == 255:
                    break
                time.sleep(0.02)
            assert bgra[1, 1, 1] == 255, "no picture"
            assert bgra[6, 14, 1] == 255 and bgra[6, 14, 3] == 255, bgra[6, 14]  # the far corner too, not a quarter
    finally:
        os.close(fd)


@needs_drawing
def test_a_move_is_drawn_by_the_card_where_python_puts_each_piece(device):
    """sc_canvas_render_move on every engine (OpenGL too since 2026-12-09): a piece in both blooms glides from where
    it was to where it goes, move.cpp's quads drawn straight onto the canvas."""
    pic = np.zeros((16, 16, 4), np.uint8)
    pic[...] = (255, 0, 0, 255)
    device.upload("a", pic)

    def quad(x):
        return [(x, 0, 0, 0), (x + 16, 0, 1, 0), (x, 16, 0, 1), (x + 16, 16, 1, 1)]

    spec = sprigcore.move_spec([("a", None, quad(0), 1.0, None)], [("a", None, quad(48), 1.0, None)], {0: 0},
                               "linear", "fade")
    with sprigcore.Canvas(device, 64, 16) as c:
        for progress, left in ((0.0, 0), (0.5, 24), (1.0, 48)):
            sprigcore._check(sprigcore._draw_lib().sc_canvas_render_move(c.handle, ctypes.byref(spec), ctypes.c_double(0.0),
                                                                               ctypes.c_float(progress)))
            got = np.frombuffer(c.read_bgra(), np.uint8).reshape(16, 64, 4)
            red = np.nonzero(got[8, :, 2] > 128)[0]
            assert red.size and abs(int(red.min()) - left) <= 1 and abs(int(red.max()) - (left + 15)) <= 1, \
                (progress, red)
    device.forget("a")


@needs_engine
def test_the_engines_frame_loop_draws_a_move_until_it_ends():
    """sc_engine_canvas_move on the frame thread: while the Move runs the piece is where it was (a long Move), and
    once a short one is over the canvas shows the new bloom."""
    pic = np.zeros((16, 16, 4), np.uint8)
    pic[...] = (255, 0, 0, 255)

    def quad(x):
        return [(x, 0, 0, 0), (x + 16, 0, 1, 0), (x, 16, 0, 1), (x + 16, 16, 1, 1)]

    old = Scene(id="old", name="old", canvas="h", items=[SceneItem(source="a", align="top_left")])
    new = Scene(id="new", name="new", canvas="h",
                items=[SceneItem(source="a", align="top_left", x=48)])
    draws = [native_snapshot.SceneDraw("old", old, (64, 16)), native_snapshot.SceneDraw("new", new, (64, 16))]
    spec = sprigcore.move_spec([("a", None, quad(0), 1.0, None)], [("a", None, quad(48), 1.0, None)], {0: 0},
                               "linear", "fade")

    def red_from(eng):
        got = np.frombuffer(eng.read_bgra(0), np.uint8).reshape(16, 64, 4)
        red = np.nonzero(got[8, :, 2] > 128)[0]
        return int(red.min()) if red.size else None

    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("a", pic, keep=True)
        native_snapshot.hand_over(eng, native_snapshot.build(draws, {}), native_snapshot.Resources())
        eng.set_canvas(0, 64, 16)
        eng.show(0, "old")
        assert red_from(eng) == 0
        eng.show(0, "new")
        eng.move(0, "old", 3600.0, spec)
        assert red_from(eng) is not None and red_from(eng) <= 1  # an hour-long Move: still where it was
        eng.move(0, "old", 0.001, spec)
        deadline = time.monotonic() + 3
        while red_from(eng) != 48 and time.monotonic() < deadline:
            pass
        assert red_from(eng) == 48
        assert not eng.stats()["faulted"]


@needs_drawing
@pytest.mark.parametrize(("mode", "swapped"), [(0, True), (1, False)])
def test_a_streamers_shader_file_is_drawn_by_the_engine_with_its_settings(device, tmp_path, mode, swapped):
    """An item's own shader on every engine (OpenGL too since 2026-12-09): the file's numbers, an int among them,
    reach the shader through the engine's slots."""
    from tests.test_shader_files import SWAP

    path = tmp_path / "swap.shader"
    path.write_text(SWAP)
    pic = np.zeros((16, 16, 4), np.uint8)
    pic[...] = (200, 40, 10, 255)
    device.upload("a", pic, "RGBA", None)
    scene = Scene(id="h", name="h", canvas="h", items=[SceneItem(source="a", align="top_left")])
    fx = VideoEffects(shader=str(path), shader_values=(("strength", (1.0,)), ("mode", (mode,))))
    resources = native_snapshot.Resources()
    native_snapshot.hand_over(device, native_snapshot.build([native_snapshot.SceneDraw("h", scene, (16, 16))],
                                                            {"a": fx}), resources)
    assert str(path) not in resources.load_errors
    with sprigcore.Canvas(device, 16, 16) as canvas:
        canvas.render("h", 0.0)
        got = np.frombuffer(canvas.read_bgra(), np.uint8).reshape(16, 16, 4)[8, 8, [2, 1, 0]].astype(int)
    want = (10, 40, 200) if swapped else (200, 40, 10)
    assert np.abs(got - np.array(want)).max() <= 2, got
    device.forget("a")


@needs_engine
def test_a_still_items_look_is_kept_and_drawn_again_when_its_picture_or_settings_change(tmp_path):
    """Next-level engine item 3: a look that reads no time on an item whose picture didn't change is kept from the
    frame before while something else on the canvas moves; a new picture, or new settings, draws it again."""
    from tests.test_shader_files import SWAP

    path = tmp_path / "swap.shader"
    path.write_text(SWAP)
    scene = Scene(id="h", name="h", canvas="h", items=[SceneItem(source="a", align="top_left"),
                                                       SceneItem(source="b", x=16, align="top_left")])

    def hand(eng, mode):
        fx = VideoEffects(shader=str(path), shader_values=(("strength", (1.0,)), ("mode", (mode,))))
        built = native_snapshot.build([native_snapshot.SceneDraw("h", scene, (32, 16))], {"a": fx})
        assert not built.struct.effects[0].shader_live
        native_snapshot.hand_over(eng, built, native_snapshot.Resources())

    def solid(rgb):
        pic = np.zeros((16, 16, 4), np.uint8)
        pic[...] = (*rgb, 255)
        return pic

    def a_shows(eng, want, seconds=3.0):
        deadline = time.monotonic() + seconds
        while True:
            eng.upload("b", solid((int(time.monotonic() * 1000) % 200, 0, 0)))  # something moves on the canvas
            got = np.frombuffer(eng.read_bgra(0), np.uint8).reshape(16, 32, 4)[8, 8, [2, 1, 0]].astype(int)
            if np.abs(got - np.array(want)).max() <= 2:
                return True
            if time.monotonic() > deadline:
                raise AssertionError(f"{got} not {want}")
            time.sleep(0.02)

    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("a", solid((200, 40, 10)), keep=True)
        hand(eng, 0)
        eng.set_canvas(0, 32, 16)
        eng.show(0, "h")
        assert a_shows(eng, (10, 40, 200))  # swapped by the look
        for _ in range(10):  # frames with only "b" changing: "a"'s look is kept, and still right
            assert a_shows(eng, (10, 40, 200))
        eng.upload("a", solid((30, 90, 220)), keep=True)  # a new picture: drawn through the look again
        assert a_shows(eng, (220, 90, 30))
        hand(eng, 1)  # new settings: drawn again (mode 1 leaves it as it is)
        assert a_shows(eng, (30, 90, 220))
        assert not eng.stats()["faulted"]


@needs_engine
def test_a_sprigs_picture_is_drawn_again_only_when_something_in_it_changes():
    """Next-level engine items 3 and 5: a sprig's picture is kept from the frame before (and shared by both
    canvases) while nothing in it changes, even as something else on the canvas moves; a new picture inside it,
    in a sprig inside it too, shows at once."""
    dot = SceneItem(source="c", x=14, y=14, scale=0.1, align="top_left")  # two items: a sprig with a picture of its own
    inner = Scene(id="inner", name="inner", canvas="h", items=[SceneItem(source="a", align="top_left"), dot])
    outer = Scene(id="outer", name="outer", canvas="h", items=[SceneItem(source="pi", align="top_left"), dot])
    main = Scene(id="h", name="h", canvas="h", items=[SceneItem(source="po", x=4, y=4, scale=0.5, align="top_left"),
                                                      SceneItem(source="b", x=16, align="top_left")])
    draws = [native_snapshot.SceneDraw("inner", inner, (16, 16)), native_snapshot.SceneDraw("outer", outer, (16, 16)),
             native_snapshot.SceneDraw("h", main, (32, 16))]
    parts = {("pi", "outer"): "inner", ("po", "h"): "outer"}

    def solid(rgb):
        pic = np.zeros((16, 16, 4), np.uint8)
        pic[...] = (*rgb, 255)
        return pic

    def shows(eng, want, seconds=3.0):
        deadline = time.monotonic() + seconds
        while True:
            eng.upload("b", solid((int(time.monotonic() * 1000) % 200, 0, 0)))  # something else moves
            got = np.frombuffer(eng.read_bgra(0), np.uint8).reshape(16, 32, 4)[8, 8, [2, 1, 0]].astype(int)
            if np.abs(got - np.array(want)).max() <= 2:
                return True
            if time.monotonic() > deadline:
                raise AssertionError(f"{got} not {want}")
            time.sleep(0.02)

    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("a", solid((200, 40, 10)), keep=True)
        eng.upload("c", solid((0, 0, 0)), keep=True)
        native_snapshot.hand_over(eng, native_snapshot.build(draws, {}, parts), native_snapshot.Resources())
        eng.set_canvas(0, 32, 16)
        eng.show(0, "h")
        assert shows(eng, (200, 40, 10))
        for _ in range(10):  # frames where only "b" changes: the sprigs' pictures are kept, and still right
            assert shows(eng, (200, 40, 10))
        for rgb in ((30, 90, 220), (90, 220, 30)):  # a new picture two sprigs deep: drawn again at once
            eng.upload("a", solid(rgb), keep=True)
            assert shows(eng, rgb)
        assert not eng.stats()["faulted"]


@needs_drawing
@pytest.mark.skipif(sys.platform == "win32", reason="the switch is the OpenGL engine's")
def test_the_switch_draws_items_with_a_shader_as_they_are(monkeypatch, tmp_path):
    from tests.test_shader_files import SWAP

    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_PRISM", "1")
    path = tmp_path / "swap.shader"
    path.write_text(SWAP)
    scene = Scene(id="h", name="h", canvas="h", items=[SceneItem(source="a", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("h", scene, (16, 16))],
                                  {"a": VideoEffects(shader=str(path))})
    assert not built.shaders


@needs_engine
@pytest.mark.skipif(sys.platform == "win32", reason="the GL engine's (Mac/Linux) start-up note; Windows' D3D engine "
                    "is unchanged")
def test_a_long_first_frame_is_told_as_start_up_and_a_later_one_as_stuck(caplog):
    """Lichen's VM (0.6 test build 3, llvmpipe): the first frame took 2.2 s while the driver built its shaders, and
    the log said ERROR "the frame thread is stuck". The first frames are told as start-up (INFO); later ones stay
    errors, or a WARNING that names the CPU on a software renderer (Lichen's VM, build 10)."""
    import logging

    caplog.set_level(logging.INFO)
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.debug_fault(4)  # the first frame drawn sticks for 3 s
        eng.set_canvas(0, 64, 36)
        time.sleep(3.6)
        sprigcore.drain_log()
        first = [r for r in caplog.records if "more than 2 s" in r.getMessage()]
        assert first and all(r.levelno == logging.INFO for r in first), [r.getMessage() for r in first]
        assert "first frames" in first[0].getMessage()
        caplog.clear()
        eng.read_bgra(0)
        time.sleep(0.5)  # a few frames drawn by now
        eng.debug_fault(4)
        time.sleep(3.6)
        sprigcore.drain_log()
        later = [r for r in caplog.records if "more than 2 s" in r.getMessage()]
        assert later, "no line for the later long frame"
        said = later[0].getMessage()
        if "on the CPU" in said:  # a software renderer (llvmpipe: Lichen's VM, build 10): slow, not stuck
            assert later[0].levelno == logging.WARNING and "no graphics card" in said, said
        else:
            assert later[0].levelno == logging.ERROR and "stuck" in said, said
        if "on the CPU" in said:  # another within the minute on the CPU: not said again (Lichen, build 15: 9 a minute)
            caplog.clear()
            eng.debug_fault(4)
            time.sleep(3.6)
            sprigcore.drain_log()
            again = [r.getMessage() for r in caplog.records
                     if "more than 2 s" in r.getMessage() or "going again" in r.getMessage()]
            assert again == [], again


SLOW = """
uniform float4x4 ViewProj;
uniform texture2d image;
uniform float elapsed_time;
sampler_state textureSampler { Filter = Linear; AddressU = Clamp; AddressV = Clamp; };
float4 mainImage(VertData v_in) : TARGET
{
    float4 c = image.Sample(textureSampler, v_in.uv);
    float t = elapsed_time + v_in.uv.x;
    for (int i = 0; i < 20000; i++)
        t = sin(t * 1.0001 + v_in.uv.y);
    return float4(c.b, c.g, c.r + t * 0.000001, c.a);
}
"""


@needs_drawing
@pytest.mark.skipif(sys.platform == "win32", reason="the guard is the OpenGL engine's (Mac/Linux)")
def test_a_look_too_slow_for_the_card_is_turned_off_and_a_quick_one_stays(device, tmp_path, caplog):
    """Engine list item 7: a streamer's look that takes most of a frame on the graphics card would slow the whole
    stream. After a few dozen frames the engine turns it off (the item drawn as it is) and says so; a quick look
    stays on."""
    import logging

    from tests.test_shader_files import SWAP

    caplog.set_level(logging.WARNING)
    slow, quick = tmp_path / "slow.shader", tmp_path / "quick.shader"
    slow.write_text(SLOW)
    quick.write_text(SWAP)
    pic = np.zeros((128, 128, 4), np.uint8)
    pic[...] = (200, 40, 10, 255)

    def red_after(path, frames):
        device.upload("a", pic, "RGBA", None)
        scene = Scene(id="h", name="h", canvas="h", items=[SceneItem(source="a", align="top_left")])
        resources = native_snapshot.Resources()
        native_snapshot.hand_over(device, native_snapshot.build(
            [native_snapshot.SceneDraw("h", scene, (128, 128))], {"a": VideoEffects(shader=str(path))}), resources)
        assert str(path) not in resources.load_errors
        reds = []
        with sprigcore.Canvas(device, 128, 128) as canvas:
            for _ in range(frames):
                canvas.render("h", 0.0)
                reds.append(int(np.frombuffer(canvas.read_bgra(), np.uint8).reshape(128, 128, 4)[64, 64, 2]))
        device.forget("a")
        return reds

    reds = red_after(slow, 45)
    sprigcore.drain_log()
    assert reds[0] < 20 and reds[-1] > 190, reds  # swapped while on, as it is once off
    said = [r.getMessage() for r in caplog.records if "it's turned off so the stream stays smooth" in r.getMessage()]
    assert len(said) == 1, said
    caplog.clear()
    reds = red_after(quick, 45)
    sprigcore.drain_log()
    assert reds[0] < 20, reds  # a quick look starts on
    if sprigcore.software_only():
        # The CPU draws here (Apple Software Renderer, llvmpipe on CI): its time per frame is the runner's load, not
        # the look's, so even the quick look can cross the budget on a busy runner (PRs 2043/2044/2049, Mac).
        return
    assert max(reds) < 20, reds
    assert not [r for r in caplog.records if "turned off" in r.getMessage()]


@needs_drawing
def test_the_speed_test_says_how_fast_this_pc_draws(caplog):
    """Next-level engine item 9: a typical bloom, the same blurred, an NV12 read back and the CPU's row work, timed
    on a device of the test's own, in ms, for Optimize. A blur costs the card more than none; nothing reads 0."""
    caplog.set_level("INFO", logger="sprigcast.native")
    got = sprigcore.speed_test(640, 360)
    assert got is not None and (got["width"], got["height"]) == (640, 360)
    assert all(got[k] >= 0 for k in ("draw_ms", "blur_ms", "nv12_ms", "cpu_rows_ms")), got
    assert got["nv12_ms"] > 0 and got["cpu_rows_ms"] > 0, got
    assert any("speed test at 640x360" in r.getMessage() for r in caplog.records)
    assert sprigcore.speed_test(63, 360) is None  # a size it can't use


@needs_drawing
def test_what_a_full_canvas_camera_hides_isnt_drawn_and_the_picture_is_the_same(device, caplog):
    """Next-level engine item 3: items under an opaque picture that covers the whole canvas (a camera or capture
    card full screen) aren't drawn. The canvas comes out exactly as the same bloom without them; a faded, cut or
    keyed cover, or one with see-through pixels, still lets them show."""
    w, h = nc.W, nc.H
    cam = nc.i420(nc.picture(w, h, seed=5))
    uploads = [("bg", nc.picture(w, h, seed=9), "RGBA", None),
               ("frame", nc.picture(64, 48, seed=1, alpha=True), "RGBA", None),
               ("cam", cam, "I420/709/tv", None),
               ("glass", nc.picture(w, h, seed=6, alpha=True), "RGBA", None),
               ("chat", nc.picture(48, 32, seed=2, alpha=True), "RGBA", None)]
    bg = SceneItem(source="bg", align="top_left")
    frame = SceneItem(source="frame", x=10, y=10, align="top_left")
    full = SceneItem(source="cam", align="top_left")
    chat = SceneItem(source="chat", x=40, y=20, align="top_left")
    caplog.set_level("INFO", logger="sprigcast.native")
    got = nc.draw_native(device, nc.Case("hidden_all", uploads, [nc.bloom([bg, frame, full, chat])]))
    want = nc.draw_native(device, nc.Case("hidden_none", uploads, [nc.bloom([full, chat])]))
    assert np.array_equal(got, want)
    sprigcore.drain_log()
    assert any("covers the whole canvas" in r.getMessage() for r in caplog.records)
    # what still lets the items under it show: it fades, it is cut, it is keyed, or its picture has see-through
    for name, item, fx in (
            ("faded", full, {"cam": VideoEffects(opacity=0.6)}),
            ("cut", SceneItem(source="cam", align="top_left", crop=(0, 0, 40, 0)), {}),
            ("keyed", full, {"cam": VideoEffects(key_mode=1)}),
            ("glass", SceneItem(source="glass", align="top_left"), {})):
        with_under = nc.draw_native(device, nc.Case(f"shows_{name}", uploads, [nc.bloom([bg, frame, item, chat])], fx))
        alone = nc.draw_native(device, nc.Case(f"alone_{name}", uploads, [nc.bloom([item, chat])], fx))
        assert nc.compare(with_under, alone)["mean"] > 0.5, name  # the background shows through


@needs_drawing
def test_a_transition_after_a_long_quiet_spell_looks_the_same(device):
    """Its two pictures are let go 30 s after the last one (33 MB on two 1080p canvases) and made again."""
    device.upload("a", nc.picture(32, 32))
    device.upload("b", nc.picture(32, 32)[::-1].copy())
    draws = [native_snapshot.SceneDraw(k, Scene(id=k, name=k, canvas="h", items=[SceneItem(source=k)]), (32, 32))
             for k in ("a", "b")]
    built = native_snapshot.build(draws, {})
    device.set_snapshot(built.struct)
    spec = sprigcore.transition_spec(Transition(kind="fade", duration_ms=1000))
    with sprigcore.Canvas(device, 32, 32) as canvas:
        canvas.render_transition("a", "b", spec, 0.5, 1.0)
        want = canvas.read_bgra()
        for at in (2.0, 40.0, 41.0):
            canvas.render("b", at)
        canvas.render_transition("a", "b", spec, 0.5, 42.0)
        assert canvas.read_bgra() == want
