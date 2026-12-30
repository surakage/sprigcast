"""Prism's looks on a color source: a color is a 2 x 2 picture stretched over its size,
and a look drawn at 2 x 2 had pixel steps as big as the picture (Dew's rows 101 and 102)."""

import numpy as np

from sprigcast.core import shader_files
from sprigcast.core.filters import VideoEffects
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


PINK = (230, 80, 160, 255)


def _drawn(drawing, look: str) -> np.ndarray:
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="pink", kind="color", name="Pink",
                              settings={"color": "#e650a0ff", "width": 64, "height": 36})],
        scenes=[Scene(id="s", name="S", canvas="h", items=[SceneItem(source="pink")])], active_scenes={"h": "s"})
    shader = shader_files.load(f"look:{look}")[0]
    drawing.effects = {"pink": VideoEffects(shader=f"look:{look}", shader_values=shader_files.values(shader, {}))}
    drawing.upload("pink", np.full((2, 2, 4), PINK, dtype=np.uint8))  # as sources/color.py makes it
    drawing.render(col.canvas("h"), col.scene("s"), {"pink": (64, 36)})
    drawing.effects = {}
    return drawing.read("h")


def test_pocket_pixels_draws_a_color(drawing):
    middle = _drawn(drawing, "retro")[18, 32]
    assert middle[3] == 255 and middle[0] > 150 and middle[2] > 100  # pink in fewer shades, not nothing


def test_color_split_keeps_red_and_blue_inside_the_picture(drawing):
    middle = _drawn(drawing, "split")[18, 32]
    assert tuple(middle[:3]) == PINK[:3]


def test_a_stretched_bigger_picture_gets_its_look_at_the_drawn_size(drawing):
    """A gradient is 256 wide stretched to its size: a look's pixel steps are screen pixels there too."""
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="g", kind="color", name="G", settings={"width": 64, "height": 36})],
        scenes=[Scene(id="s", name="S", canvas="h", items=[SceneItem(source="g")])], active_scenes={"h": "s"})
    shader = shader_files.load("look:split")[0]
    drawing.effects = {"g": VideoEffects(shader="look:split", shader_values=shader_files.values(shader, {}))}
    drawing.upload("g", np.full((9, 16, 4), PINK, dtype=np.uint8))  # smaller than drawn, not tiny
    drawing.render(col.canvas("h"), col.scene("s"), {"g": (64, 36)})
    drawing.effects = {}
    drawn = drawing.read("h")
    assert tuple(drawn[18, 32][:3]) == PINK[:3]
