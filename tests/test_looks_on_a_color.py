"""Prism's looks on a color source in the OpenGL compositor: a color is a 2 x 2 picture stretched over its size,
and a look drawn at 2 x 2 had pixel steps as big as the picture (Dew's rows 101 and 102)."""

import numpy as np
import pytest

moderngl = pytest.importorskip("moderngl")

from sprigcast.core import shader_files  # noqa: E402
from sprigcast.core.filters import VideoEffects  # noqa: E402
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig  # noqa: E402

PINK = (230, 80, 160, 255)


@pytest.fixture(scope="module")
def compositor():
    from sprigcast.render.compositor import Compositor

    try:
        comp = Compositor()
    except Exception as exc:
        pytest.skip(f"no OpenGL context: {exc}")
    yield comp
    comp.release()


def _drawn(compositor, look: str) -> np.ndarray:
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="pink", kind="color", name="Pink",
                              settings={"color": "#e650a0ff", "width": 64, "height": 36})],
        scenes=[Scene(id="s", name="S", canvas="h", items=[SceneItem(source="pink")])], active_scenes={"h": "s"})
    shader = shader_files.load(f"look:{look}")[0]
    compositor.effects = {"pink": VideoEffects(shader=f"look:{look}", shader_values=shader_files.values(shader, {}))}
    compositor.upload("pink", np.full((2, 2, 4), PINK, dtype=np.uint8))  # as sources/color.py makes it
    compositor.render(col.canvas("h"), col.scene("s"), {"pink": (64, 36)})
    compositor.effects = {}
    return np.frombuffer(compositor.read("h"), dtype=np.uint8).reshape(36, 64, 4)


def test_pocket_pixels_draws_a_color(compositor):
    middle = _drawn(compositor, "retro")[18, 32]
    assert middle[3] == 255 and middle[0] > 150 and middle[2] > 100  # pink in fewer shades, not nothing


def test_color_split_keeps_red_and_blue_inside_the_picture(compositor):
    middle = _drawn(compositor, "split")[18, 32]
    assert tuple(middle[:3]) == PINK[:3]


def test_a_stretched_bigger_picture_gets_its_look_at_the_drawn_size(compositor):
    """A gradient is 256 wide stretched to its size: a look's pixel steps are screen pixels there too."""
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="g", kind="color", name="G", settings={"width": 64, "height": 36})],
        scenes=[Scene(id="s", name="S", canvas="h", items=[SceneItem(source="g")])], active_scenes={"h": "s"})
    shader = shader_files.load("look:split")[0]
    compositor.effects = {"g": VideoEffects(shader="look:split", shader_values=shader_files.values(shader, {}))}
    compositor.upload("g", np.full((9, 16, 4), PINK, dtype=np.uint8))  # smaller than drawn, not tiny
    before = set(compositor._shader_targets)
    compositor.render(col.canvas("h"), col.scene("s"), {"g": (64, 36)})
    compositor.effects = {}
    made = [v for k, v in compositor._shader_targets.items() if k not in before and k[0] != "flat"]
    drawn = np.frombuffer(compositor.read("h"), dtype=np.uint8).reshape(36, 64, 4)
    assert tuple(drawn[18, 32][:3]) == PINK[:3]
    assert made and all(out.size == (64, 36) for out, *_ in made)  # the look's picture is the drawn size
