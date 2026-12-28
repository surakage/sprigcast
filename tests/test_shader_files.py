"""Shader files (core/shader_files.py): read as streamers pass them around, written out for each engine,
and drawn by the OpenGL compositor."""

from pathlib import Path

import numpy as np
import pytest

from sprigcast.core import shader_files as sf
from sprigcast.core.filters import VideoEffects
from sprigcast.core.scene import Canvas, Scene, SceneItem

SWAP = """
// swaps red and blue, with the usual trimmings such files carry
uniform float4x4 ViewProj;
uniform texture2d image;
uniform float elapsed_time;
uniform float2 uv_size;
uniform string notes<string widget_type = "info";> = "Swaps red and blue; not much else.";
uniform float strength<
    string label = "Strength";
    string widget_type = "slider";
    float minimum = 0.0;
    float maximum = 1.0;
    float step = 0.01;
> = 1.0;
uniform int mode<string label = "Mode"; string widget_type = "select";
    int option_0_value = 0; string option_0_label = "Swap";
    int option_1_value = 1; string option_1_label = "Leave";> = 0;
uniform float4 edge_color = {1.0, 0.0, 0.0, 1.0};
uniform float2 nudge = {0.0, 0.0};

sampler_state textureSampler {
    Filter = Linear;
    AddressU = Border;
    AddressV = Border;
    BorderColor = 00000000;
};

struct VertData {
    float4 pos : POSITION;
    float2 uv : TEXCOORD0;
};

VertData mainTransform(VertData v_in)
{
    VertData vert_out;
    vert_out.pos = mul(float4(v_in.pos.xyz, 1.0), ViewProj);
    vert_out.uv = v_in.uv;
    return vert_out;
}

static const float HALF = 0.5;

float3 swapped(float3 c) { return lerp(c, c.bgr, saturate(strength)); }

float4 mainImage(VertData v_in) : TARGET
{
    float4 c = image.Sample(textureSampler, v_in.uv + nudge);
    float3 one = 1.0;
    if (mode == 1)
        return c;
    float keep = (float)mode + frac(HALF + HALF) + fmod(4.0, 2.0);
    return float4(swapped(c.rgb) * one + keep, c.a);
}

technique Draw
{
    pass
    {
        vertex_shader = mainTransform(v_in);
        pixel_shader = mainImage(v_in);
    }
}
"""


def test_a_file_is_taken_apart_into_its_settings_and_its_picture_function():
    shader = sf.read(SWAP)
    assert [(p.name, p.type) for p in shader.params] == [("strength", "float"), ("mode", "int"),
                                                         ("edge_color", "float4"), ("nudge", "float2")]
    strength, mode, color, nudge = shader.params
    assert (strength.label, strength.minimum, strength.maximum, strength.step, strength.default) == \
        ("Strength", 0.0, 1.0, 0.01, (1.0,))
    assert mode.choices == (("0", "Swap"), ("1", "Leave")) and color.is_color and color.default == (1, 0, 0, 1)
    assert shader.entry == "mainImage" and shader.samplers == ["textureSampler"]
    assert "mainTransform" not in shader.body and "technique" not in shader.body and "uniform" not in shader.body
    assert not shader.moves  # elapsed_time is declared but never used
    assert sf.defaults(shader) == {"u_strength": 1.0, "u_mode": "0", "u_edge_color": "#ff0000", "u_nudge_x": 0.0,
                                   "u_nudge_y": 0.0}
    numbers = sf.values(shader, {"u_strength": 0.25, "u_edge_color": "#00ff00", "u_nudge_y": 2})
    assert numbers == (("strength", (0.25,)), ("mode", (0.0,)), ("edge_color", (0.0, 1.0, 0.0, 1.0)),
                       ("nudge", (0.0, 2.0)))
    assert len(sf.slots(shader, numbers)) == 16 * 4


def test_what_is_not_a_shader_says_so_plainly():
    with pytest.raises(sf.ShaderError, match="no mainImage"):
        sf.read("float4 other(float2 uv) { return float4(uv, 0, 1); }")
    with pytest.raises(sf.ShaderError, match="too big"):
        sf.read("x" * (sf.MAX_BYTES + 1))
    with pytest.raises(sf.ShaderError, match="missing its"):
        sf.read("float4 mainImage(VertData v_in) : TARGET { technique Draw { ")
    assert sf.load("/no/such/file.shader")[1].startswith("Can't open that file")


def test_only_a_real_file_is_read_and_never_past_the_limit(tmp_path, monkeypatch):
    """A device says it is 0 bytes long and never ends: /dev/zero filled the memory (Dew's row 97, 2026-11-28)."""
    import os

    with pytest.raises(sf.ShaderError, match="isn't a shader file"):
        sf.source_text(str(tmp_path))  # a folder
    if os.path.exists("/dev/zero"):
        with pytest.raises(sf.ShaderError, match="isn't a shader file"):
            sf.source_text("/dev/zero")
        assert sf.load("/dev/zero") == (None, "That isn't a shader file.")
    big = tmp_path / "big.shader"
    big.write_bytes(b"x" * (sf.MAX_BYTES + 5))
    with pytest.raises(sf.ShaderError, match="too big"):
        sf.source_text(str(big))
    grows = tmp_path / "grows.shader"
    grows.write_bytes(b"x" * (sf.MAX_BYTES + 5))
    real = os.stat(grows)
    monkeypatch.setattr(type(grows), "stat", lambda self, **kw: os.stat_result((real.st_mode, *real[1:6], 10, *real[7:])))
    with pytest.raises(sf.ShaderError, match="too big"):  # it said 10 bytes, then was longer
        sf.source_text(str(grows))
    with pytest.raises(sf.ShaderError, match="Can't open"):
        sf.source_text(str(tmp_path / "missing.shader"))


def test_a_file_saved_as_unicode_by_notepad_is_read(tmp_path):
    text = "float4 mainImage(VertData v_in) : TARGET { return image.Sample(textureSampler, v_in.uv); }"
    for name, encoding in (("le.shader", "utf-16"), ("be.shader", "utf-16-be"), ("bom.shader", "utf-8-sig")):
        path = tmp_path / name
        path.write_bytes((b"\xfe\xff" if encoding == "utf-16-be" else b"") + text.encode(encoding))
        assert sf.source_text(str(path)) == text
        assert sf.read(sf.source_text(str(path))) is not None


def test_the_direct3d_text_keeps_the_file_and_gives_every_number_a_slot():
    text = sf.hlsl(sf.read(SWAP))
    assert "float strength : packoffset(c5);" in text and "float2 nudge : packoffset(c8);" in text
    assert "float elapsed_time : packoffset(c0.x);" in text and "int loops : packoffset(c3.y);" in text
    assert "#define textureSampler sc_sampler" in text and "float4 sc_main(VertData v) : SV_Target" in text
    assert "sampler_state" not in text and "uniform" not in text and ": TARGET" not in text


def test_every_ready_made_look_reads_and_has_labelled_settings():
    folder = Path(sf.__file__).with_name("shaders")
    assert sorted(p.stem for p in folder.glob("*.shader")) == sorted(name for name, _ in sf.LOOKS)
    for name, _label in sf.LOOKS:
        shader, why = sf.load(f"look:{name}")
        assert shader is not None, why
        assert shader.params and all(p.label for p in shader.params)
        assert sf.hlsl(shader)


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


def _draw(comp, fx, frame=None, order="RGBA"):
    canvas = Canvas(id="sh", width=16, height=8)
    frame = np.full((8, 16, 4), (255, 0, 0, 255), dtype=np.uint8) if frame is None else frame
    comp.upload("pic", frame, order)
    comp.effects = {"pic": fx} if fx is not None else {}
    comp.render(canvas, Scene(id="s", name="s", canvas="sh", items=[SceneItem(source="pic")]), {"pic": (16, 8)})
    comp.effects = {}
    return np.frombuffer(comp.read("sh"), dtype=np.uint8).reshape(8, 16, 4)


def test_every_look_compiles_for_opengl_and_draws(compositor):
    for name, _label in sf.LOOKS:
        img = _draw(compositor, VideoEffects(shader=f"look:{name}", active=True))
        assert f"look:{name}" not in compositor.load_errors, compositor.load_errors
        assert img[4, 8, 3] == 255  # still a picture there


def test_a_streamers_file_is_drawn_with_its_settings(compositor, tmp_path):
    path = tmp_path / "swap.shader"
    path.write_text(SWAP, encoding="utf-8")
    shader, _ = sf.load(str(path))
    img = _draw(compositor, VideoEffects(shader=str(path), shader_values=sf.values(shader, {}), active=True))
    assert str(path) not in compositor.load_errors, compositor.load_errors
    assert tuple(img[4, 8]) == (0, 0, 255, 255)  # red came out blue
    left = _draw(compositor, VideoEffects(shader=str(path), shader_values=sf.values(shader, {"u_mode": "1"}),
                                          active=True))
    assert tuple(left[4, 8]) == (255, 0, 0, 255)  # "Leave" leaves it
    bgra = _draw(compositor, VideoEffects(shader=str(path), shader_values=sf.values(shader, {}), active=True),
                 np.full((8, 16, 4), (0, 0, 255, 255), dtype=np.uint8), "BGRA")
    assert tuple(bgra[4, 8]) == (0, 0, 255, 255)  # a BGRA source's red is still red to the shader


def test_the_top_of_the_picture_is_the_top_to_a_shader(compositor, tmp_path):
    path = tmp_path / "top.shader"
    path.write_text("float4 mainImage(VertData v_in) : TARGET {\n"
                    "    return v_in.uv.y < 0.5 ? float4(1, 1, 1, 1) : image.Sample(textureSampler, v_in.uv);\n}\n")
    img = _draw(compositor, VideoEffects(shader=str(path), active=True))
    assert tuple(img[1, 8]) == (255, 255, 255, 255) and tuple(img[6, 8]) == (255, 0, 0, 255)


def test_a_file_the_card_will_not_take_leaves_the_picture_alone_and_says_why(compositor, tmp_path):
    path = tmp_path / "bad.shader"
    path.write_text("float4 mainImage(VertData v_in) : TARGET { return not_a_thing(v_in.uv); }\n")
    img = _draw(compositor, VideoEffects(shader=str(path), active=True))
    assert tuple(img[4, 8]) == (255, 0, 0, 255)
    assert "can't read yet" in compositor.load_errors[str(path)]


def test_a_shader_too_slow_to_draw_live_is_switched_off_until_its_file_changes(compositor, tmp_path, monkeypatch):
    """A very long loop per pixel held every frame, and the window, for 10 to 70 s (Dew's row 98, 2026-11-28)."""
    import os

    from sprigcast.render import compositor as comp

    path = tmp_path / "slow.shader"
    path.write_text("float4 mainImage(VertData v_in) : TARGET { return float4(0.0, 1.0, 0.0, 1.0); }\n")
    fx = VideoEffects(shader=str(path), active=True)
    # (a busy CI runner timed the first draw past the real limit) "quick" here means under any limit
    monkeypatch.setattr(comp, "SHADER_TOO_SLOW_S", 60.0)
    assert tuple(_draw(compositor, fx)[4, 8]) == (0, 255, 0, 255)  # quick: drawn
    assert str(path) not in compositor.load_errors
    path.write_text("float4 mainImage(VertData v_in) : TARGET { return float4(0.0, 0.0, 1.0, 1.0); }\n")
    os.utime(path, (1, 1))  # the file changed: read and timed again
    monkeypatch.setattr(comp, "SHADER_TOO_SLOW_S", -1.0)  # every frame counts as too slow
    assert tuple(_draw(compositor, fx)[4, 8]) == (255, 0, 0, 255)  # the picture as it is
    assert "too slow" in compositor.load_errors[str(path)]
    monkeypatch.setattr(comp, "SHADER_TOO_SLOW_S", 60.0)
    assert tuple(_draw(compositor, fx)[4, 8]) == (255, 0, 0, 255)  # stays off: not tried again every frame
    os.utime(path, (2, 2))
    assert tuple(_draw(compositor, fx)[4, 8]) == (0, 0, 255, 255)  # changed again: tried again, and quick
    assert str(path) not in compositor.load_errors
    for frame in range(comp.SHADER_TIMED_FRAMES + 2):
        compositor.time = 1.0 + frame  # a new frame each time
        _draw(compositor, fx)
    compositor.time = 0.0
    assert compositor._shader_timed[str(path)][1] == comp.SHADER_TIMED_FRAMES  # then no more waiting on the card


def test_the_native_opengl_text_reads_every_number_from_the_direct3d_slots():
    """glsl_engine: the OpenGL engine fills the same 16-byte slots as the Direct3D one, so one copy of the numbers
    serves both; floats are read by their bits, ints and bools as they are."""
    text = sf.glsl_engine(sf.read(SWAP))
    assert "uniform uvec4 sc_slots[32];" in text
    assert "#define strength uintBitsToFloat(sc_slots[5].x)" in text and "#define mode int(sc_slots[6].x)" in text
    assert "#define edge_color uintBitsToFloat(sc_slots[7].xyzw)" in text
    assert "#define nudge uintBitsToFloat(sc_slots[8].xy)" in text
    assert "#define loops int(sc_slots[3].y)" in text and "#define uv_size uintBitsToFloat(sc_slots[1].xy)" in text
    assert "uniform float strength;" not in text and "uniform sampler2D image;" in text
