"""What Sapwood draws, looked at pixel by pixel: items, sprigs, colours, transitions and what an encoder gets.
tests/test_native_compositor.py compares whole blooms with the stored pictures; these say why a pixel is right."""

import numpy as np
import pytest

from sprigcast.core.filters import VideoEffects
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig, Transition


RED, GREEN, BLUE = (255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255)
CLEAR = (0, 0, 0, 0)


def flat(size, colour):
    return np.full((size[1], size[0], 4), colour, dtype=np.uint8)


def bloom(canvas, *items):
    return Scene(id="s", name="s", canvas=canvas.id, items=list(items))


def drawn(drawing, canvas, scene, sizes, **more):
    drawing.render(canvas, scene, sizes, **more)
    return drawing.read(canvas.id)


def test_items_draw_at_position_back_to_front(drawing):
    canvas = Canvas(id="h", width=64, height=36)
    drawing.upload("red", flat((64, 36), RED))
    drawing.upload("green", flat((10, 10), GREEN))
    sizes = {"red": (64, 36), "green": (10, 10)}
    img = drawn(drawing, canvas, bloom(canvas, SceneItem(source="red"), SceneItem(source="green", x=4, y=2)), sizes)
    assert tuple(img[0, 0]) == RED and tuple(img[20, 30]) == RED
    assert tuple(img[3, 5]) == GREEN  # row 3, column 5 is inside the green box (top rows first)
    hidden = drawn(drawing, canvas, bloom(canvas, SceneItem(source="red", visible=False)), sizes)
    assert tuple(hidden[10, 10]) == CLEAR  # see-through, black once alpha is dropped


def test_a_vertical_canvas_is_drawn_on_its_own(drawing):
    canvas = Canvas(id="v", width=36, height=64)
    drawing.upload("green", flat((10, 10), GREEN))
    img = drawn(drawing, canvas, bloom(canvas, SceneItem(source="green", x=0, y=54)), {"green": (10, 10)})
    assert img.shape == (64, 36, 4) and tuple(img[60, 5]) == GREEN and tuple(img[5, 5]) == CLEAR


def test_every_channel_order_gives_the_right_colours(drawing):
    canvas = Canvas(id="b", width=6, height=4)
    whole = bloom(canvas, SceneItem(source="cap"))
    bgr = np.zeros((4, 6, 3), dtype=np.uint8)
    bgr[..., 0] = 255  # 6 x 3 bytes: rows are not 4-byte aligned
    for picture, order, want in ((flat((6, 4), (0, 0, 255, 255)), "BGRA", RED), (bgr, "BGR", BLUE),
                                 (bgr, "RGB", RED), (flat((6, 4), GREEN), "RGBA", GREEN)):
        drawing.upload("cap", picture, order)
        assert tuple(drawn(drawing, canvas, whole, {"cap": (6, 4)})[2, 5]) == want, order


def test_painted_pictures_are_not_darkened_twice(drawing):
    """Death count and Snap hand over QPainter's own pixels: colours already times alpha."""
    canvas = Canvas(id="pm", width=8, height=8)
    whole = bloom(canvas, SceneItem(source="dc"))
    drawing.upload("dc", flat((8, 8), (0, 0, 128, 128)), "pBGRA")  # 50% red
    r, g, b, a = (int(v) for v in drawn(drawing, canvas, whole, {"dc": (8, 8)})[4, 4])
    assert abs(r - 128) <= 3 and g == b == 0 and abs(a - 128) <= 3
    drawing.upload("dc", flat((8, 8), (0, 0, 255, 128)), "BGRA")  # the same red, straight again
    r, g, b, a = (int(v) for v in drawn(drawing, canvas, whole, {"dc": (8, 8)})[4, 4])
    assert abs(r - 128) <= 3 and g == b == 0 and abs(a - 128) <= 3


def test_a_color_fills_its_size_from_a_tiny_picture(drawing):
    from sprigcast.core.source import create_source

    canvas = Canvas(id="h", width=64, height=36)
    source = create_source("color", "panel", {"color": "#3ddc84", "width": 32, "height": 18})
    drawing.upload("panel", source.video_frame())
    img = drawn(drawing, canvas, bloom(canvas, SceneItem(source="panel", x=16, y=9, crop=(8, 0, 0, 0))),
                {"panel": source.size})
    for row, col in ((9, 16), (26, 39), (17, 28)):  # corners and middle of the 24 x 18 box: full colour to the edge
        assert tuple(img[row, col]) == (0x3D, 0xDC, 0x84, 255)
    for row, col in ((8, 20), (27, 20), (17, 15), (17, 40)):  # just outside it
        assert tuple(img[row, col]) == CLEAR


def test_a_sharp_picture_with_more_pixels_fills_the_same_box(drawing):
    canvas = Canvas(id="d", width=40, height=20)
    big = flat((80, 40), RED)  # drawn at twice its 40 x 20 box: left half red, right half green
    big[:, 40:] = GREEN
    drawing.upload("sharp", big)
    img = drawn(drawing, canvas, bloom(canvas, SceneItem(source="sharp")), {"sharp": (40, 20)})
    assert tuple(img[10, 5]) == RED and tuple(img[10, 35]) == GREEN


@pytest.mark.parametrize("fmt,colorspace,color_range", [("yuv420p", 2, 0), ("yuva420p", 1, 0), ("yuv420p", 1, 2)])
def test_a_videos_colours_come_out_like_ffmpegs(drawing, fmt, colorspace, color_range):
    """Video files hand over packed YUV planes (sources.media.pack_i420)."""
    av = pytest.importorskip("av")
    from sprigcast.sources.media import pack_i420

    w, h = 64, 36
    frame = av.VideoFrame(w, h, fmt)
    for i, plane in enumerate(frame.planes):
        rows = h if i in (0, 3) else h // 2
        ramp = np.linspace(40 + 30 * i, 200 - 20 * i, plane.line_size)  # smooth, like real pictures
        data = np.tile(ramp, (rows, 1)) + np.linspace(0, 20, rows)[:, None]
        if i == 3:
            data[:] = 255  # opaque: what is read back is then the colour itself
        plane.update(np.clip(data, 0, 255).astype(np.uint8).tobytes())
    frame.colorspace, frame.color_range = colorspace, color_range
    packed, order = pack_i420(frame, (w, h))
    want = frame.reformat(format="rgba").to_ndarray().astype(int)
    canvas = Canvas(id="yuv", width=w, height=h)
    drawing.upload("vid", packed, order)
    got = drawn(drawing, canvas, bloom(canvas, SceneItem(source="vid")), {"vid": (w, h)}).astype(int)
    assert np.abs(got - want).max() <= 8, order


def test_scaling_for_an_encoder_keeps_flat_colour_and_differs_on_detail(drawing):
    canvas = Canvas(id="c", width=64, height=36)
    whole = bloom(canvas, SceneItem(source="s"))
    stripes = flat((64, 36), (0, 0, 0, 255))
    stripes[:, ::2, :3] = 255  # fine stripes: each way blends them differently
    drawing.upload("s", stripes)
    drawing.render(canvas, whole, {"s": (64, 36)})
    ways = {how: drawing.luma("c", (32, 18), how) for how in ("bilinear", "area", "bicubic", "lanczos")}
    assert abs(int(ways["area"].mean()) - 126) < 12  # half white, half black
    assert len({way.tobytes() for way in ways.values()}) >= 2
    drawing.upload("s", flat((64, 36), (120, 120, 120, 255)))
    drawing.render(canvas, whole, {"s": (64, 36)})
    for how in ("bicubic", "lanczos"):
        grey = drawing.luma("c", (32, 18), how)
        assert abs(int(grey.mean()) - int(grey[0, 0])) <= 1 and grey.std() < 1.0


# Transitions ----------------------------------------------------------------------------------------


def _red_and_green(drawing, canvas):
    size = (canvas.width, canvas.height)
    drawing.upload("red", flat(size, RED))
    drawing.upload("green", flat(size, GREEN))
    return (bloom(canvas, SceneItem(source="red")), bloom(canvas, SceneItem(source="green")),
            {"red": size, "green": size})


def test_a_fade_blends_and_leaves_no_black_where_the_old_bloom_was_empty(drawing):
    canvas = Canvas(id="h", width=64, height=36)
    drawing.upload("red", flat((64, 36), RED))
    drawing.upload("blue", flat((32, 36), BLUE))
    old = bloom(canvas, SceneItem(source="blue"))  # the left half only
    new = bloom(canvas, SceneItem(source="red"))
    sizes = {"red": (64, 36), "blue": (32, 36)}
    img = drawn(drawing, canvas, new, sizes, previous=old, progress=0.25)
    assert tuple(img[10, 50]) == RED  # the right half: only the new bloom
    r, g, b, a = (int(v) for v in img[10, 10])
    assert abs(r - 64) <= 2 and abs(b - 191) <= 2 and a == 255
    assert tuple(drawn(drawing, canvas, new, sizes, previous=old, progress=1.0)[0, 0]) == RED
    assert tuple(drawn(drawing, canvas, new, sizes, previous=old, progress=0.0)[35, 0]) == BLUE


@pytest.mark.parametrize("kind", ["fade", "slide", "swipe", "wipe", "leaf", "bloom"])
def test_kinds_go_from_old_to_new_on_both_shapes(drawing, kind):
    for canvas in (Canvas(id="h", width=64, height=36), Canvas(id="v", width=36, height=64)):
        old, new, sizes = _red_and_green(drawing, canvas)
        greens = [round(float(drawn(drawing, canvas, new, sizes, previous=old, progress=progress,
                                    transition=Transition(kind=kind))[..., 1].mean()) / 255, 3)
                  for progress in (0.0, 0.5, 0.999)]
        assert greens[0] == 0.0 and 0.0 < greens[1] < 1.0 and greens[2] >= 0.995, (kind, canvas.id, greens)


def test_slide_moves_the_way_it_says(drawing):
    canvas = Canvas(id="h", width=64, height=36)
    old, new, sizes = _red_and_green(drawing, canvas)
    left = drawn(drawing, canvas, new, sizes, previous=old, progress=0.5,
                 transition=Transition(kind="slide", direction="left"))
    assert tuple(left[18, 60]) == GREEN and tuple(left[18, 2]) == RED  # the new one comes in from the right
    down = drawn(drawing, canvas, new, sizes, previous=old, progress=0.5,
                 transition=Transition(kind="slide", direction="down"))
    assert tuple(down[2, 30]) == GREEN and tuple(down[33, 30]) == RED  # moving down: from the top


# Sprigs ---------------------------------------------------------------------------------------------


def _sprigs():
    return SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36), Canvas(id="v", width=36, height=64)],
        sources=[SourceConfig(id="red", kind="color", name="Red"), SourceConfig(id="blue", kind="color", name="Blue"),
                 SourceConfig(id="cam", kind="scene", name="Cam", settings={"scene": "p"}),
                 SourceConfig(id="cam2", kind="scene", name="Cam", settings={"scene": "p", "hide": ["blue"]})],
        scenes=[Scene(id="show", name="Show", canvas="h", items=[SceneItem(source="cam")]),
                Scene(id="show2", name="Show 2", canvas="h", items=[SceneItem(source="cam2")]),
                Scene(id="tall", name="Tall", canvas="v", items=[SceneItem(source="cam", scale=0.5)]),
                Scene(id="p", name="Cam", canvas="h", kind="part",
                      items=[SceneItem(source="red"), SceneItem(source="blue", x=20)])],
        active_scenes={"h": "show", "v": "tall"})


SIZES = {"red": (8, 8), "blue": (8, 8), "cam": (64, 36), "cam2": (64, 36)}


def test_a_sprig_shows_on_both_canvases_and_without_what_one_placement_hides(drawing):
    col = _sprigs()
    drawing.upload("red", flat((8, 8), RED))
    drawing.upload("blue", flat((8, 8), BLUE))
    part = col.scene("p")
    whole = drawing.render_part("p", (64, 36), part, SIZES)
    without = drawing.render_part("p~cam2", (64, 36), col.placement_view(col.source("cam2"), part), SIZES)
    drawing.parts = {("cam", "h"): whole, ("cam", "v"): whole, ("cam2", "h"): without}
    img = drawn(drawing, col.canvas("h"), col.scene("show"), SIZES)
    assert tuple(img[4, 4]) == RED and tuple(img[4, 24]) == BLUE and tuple(img[20, 40]) == CLEAR
    img = drawn(drawing, col.canvas("h"), col.scene("show2"), SIZES)
    assert tuple(img[4, 4]) == RED and tuple(img[4, 24]) == CLEAR
    img = drawn(drawing, col.canvas("v"), col.scene("tall"), SIZES)  # at half its size
    assert tuple(img[2, 2]) == RED and tuple(img[2, 12]) == BLUE and tuple(img[6, 6]) == CLEAR
    drawing.parts = {}


def test_a_see_through_or_fading_item_in_a_sprig_keeps_its_colour(drawing):
    col = _sprigs()
    drawing.upload("red", flat((8, 8), (255, 0, 0, 128)))
    drawing.upload("blue", flat((8, 8), BLUE))
    for effects in ({}, {"cam": VideoEffects(brightness=0.0, blur=0.01)}):  # laid straight onto the bloom, or as a picture
        drawing.effects = effects
        drawing.parts = {("cam", "h"): drawing.render_part("p", (64, 36), col.scene("p"), SIZES, {"blue": 0.5})}
        img = drawn(drawing, col.canvas("h"), col.scene("show"), SIZES).astype(int)
        assert abs(img[4, 4][0] - 128) <= 3  # half red, not darkened twice
        assert abs(img[4, 24][3] - 128) <= 3 and abs(img[4, 24][2] - 128) <= 3  # halfway in, colours times alpha
    drawing.effects, drawing.parts = {}, {}
