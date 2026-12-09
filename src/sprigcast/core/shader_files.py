"""Shader files: read a pixel shader written for streaming apps' shader filters and make it ours to draw.

Streamers pass these around as .shader, .effect and .hlsl text files: a function `float4 mainImage(VertData v_in)`
in HLSL-like text, a handful of well-known inputs (`image`, `elapsed_time`, `uv_size`...) and the author's own
`uniform` settings, often with notes on how to show them (`<string label = "Speed"; float minimum = 0; ...>`).
This reader is SprigCast's own: it takes the text apart (read), lists the settings as filter fields, and writes
the shader out again for each engine: GLSL for the OpenGL compositor (glsl) and plain HLSL for the Direct3D one
(hlsl). Nothing here draws; render/compositor.py and the native engine do.

What it doesn't do: a file's own vertex shader is left out (the picture's corners stay where they are), and
extra pictures a file asks for (`uniform texture2d other`) get the source's own picture.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from typing import Any

FILE_TYPES = "Shader (*.shader *.effect *.hlsl)"
MAX_BYTES = 400_000  # a shader file is a few KB of text; anything bigger isn't one

# Inputs every such file may use without declaring what they mean. The engines fill them (see SLOTS).
BUILTIN = {
    "ViewProj": "float4x4", "image": "texture2d", "elapsed_time": "float", "uv_offset": "float2",
    "uv_scale": "float2", "uv_pixel_interval": "float2", "uv_size": "float2", "rand_f": "float",
    "rand_instance_f": "float", "rand_activation_f": "float", "loops": "int", "local_time": "float",
    "elapsed_time_start": "float", "elapsed_time_show": "float", "elapsed_time_active": "float",
    "elapsed_time_enable": "float",
}
# The Direct3D engine gets every number in 16-byte slots (four floats or ints). The first FIRST_USER slots are the
# built-in inputs, filled by the engine each frame; a file's own settings follow, one slot each.
#   0: elapsed_time, rand_f, rand_instance_f, rand_activation_f
#   1: uv_size.xy, uv_pixel_interval.xy
#   2: uv_offset.xy, uv_scale.xy
#   3: local_time, loops (int), elapsed_time_start, elapsed_time_show
#   4: elapsed_time_active, elapsed_time_enable
SLOTS = {
    "elapsed_time": (0, 0), "rand_f": (0, 1), "rand_instance_f": (0, 2), "rand_activation_f": (0, 3),
    "uv_size": (1, 0), "uv_pixel_interval": (1, 2), "uv_offset": (2, 0), "uv_scale": (2, 2),
    "local_time": (3, 0), "loops": (3, 1), "elapsed_time_start": (3, 2), "elapsed_time_show": (3, 3),
    "elapsed_time_active": (4, 0), "elapsed_time_enable": (4, 1),
}
FIRST_USER = 5
MAX_PARAMS = 27  # 32 slots in all (sprigcore.h SC_SHADER_SLOTS)

SIZES = {"float": 1, "int": 1, "bool": 1, "float2": 2, "float3": 3, "float4": 4, "int2": 2, "int3": 3, "int4": 4}


class ShaderError(ValueError):
    """The file can't be used; the message is for the streamer."""


@dataclass
class Param:
    """One of the file's own settings."""

    name: str
    type: str  # a key of SIZES
    default: tuple[float, ...]
    label: str = ""
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None
    choices: tuple[tuple[str, str], ...] = ()  # (value, label): a drop-down of whole numbers
    slot: int = 0

    widget: str = ""

    @property
    def is_color(self) -> bool:
        # (either spelling of the word in the file's own name for it)
        return self.type == "float4" and (self.widget == "color" or re.search("colou?r", self.name.lower()) is not None)


@dataclass
class Shader:
    params: list[Param] = field(default_factory=list)
    body: str = ""  # everything but the declarations taken out: helpers and the picture function
    entry: str = "mainImage"
    samplers: list[str] = field(default_factory=list)
    textures: list[str] = field(default_factory=list)  # extra pictures asked for (given the source's own)
    used: set[str] = field(default_factory=set)  # the built-in inputs the text mentions

    @property
    def moves(self) -> bool:
        """It changes by itself as time passes, so its picture is made anew every frame."""
        return bool(self.used & {"elapsed_time", "rand_f", "local_time", "loops", "elapsed_time_start",
                                 "elapsed_time_show", "elapsed_time_active", "elapsed_time_enable"})


_COMMENTS = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_UNIFORM = re.compile(r"\buniform\s+(\w+)\s+(\w+)\s*(<.*?>)?\s*(?:=\s*([^;]*?))?\s*;", re.S)
_NOTE = re.compile(r"(\w+)\s+(\w+)\s*=\s*(\"[^\"]*\"|[^;]+);")
_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+(?:[eE][-+]?\d+)?)")


def _block_end(text: str, start: int) -> int:
    """The index just past the brace block that opens at or after `start` (and a ; after it)."""
    at = text.find("{", start)
    if at < 0:
        raise ShaderError("A { is missing its }.")
    depth = 0
    for i in range(at, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                rest = re.match(r"\s*;", text[end:])
                return end + (rest.end() if rest else 0)
    raise ShaderError("A { is missing its }.")


def _cut(text: str, pattern: str) -> tuple[str, list[str]]:
    """Take every block that starts with `pattern` out of the text; the blocks come back too."""
    taken = []
    while True:
        found = re.search(pattern, text)
        if not found:
            return text, taken
        end = _block_end(text, found.start())
        taken.append(text[found.start():end])
        text = text[:found.start()] + "\n" + text[end:]


def _numbers(text: str | None, count: int, type_: str) -> tuple[float, ...]:
    if text is None:
        return (0.0,) * count
    text = text.strip()
    if type_ == "bool":
        return (1.0 if text.lower() in ("true", "1") else 0.0,)
    found = [float(n) for n in _NUMBER.findall(re.sub(r"\b(?:float|int|bool)[234]?\b", " ", text))]
    if not found:
        return (0.0,) * count
    if len(found) == 1:
        found *= count
    return tuple((found + [0.0] * count)[:count])


def read(text: str) -> Shader:
    """Take a shader file apart. Raises ShaderError with a plain reason when it isn't one we can use."""
    if len(text.encode("utf-8", "replace")) > MAX_BYTES:
        raise ShaderError("That file is too big to be a shader.")
    text = _COMMENTS.sub(" ", text.replace("\r\n", "\n"))
    shader = Shader()
    words: list[str] = []  # the text in quotes, set aside: a note may hold a ; or a > of its own

    def aside(found: re.Match) -> str:
        words.append(found.group(0))
        return f'"{len(words) - 1}"'

    text = re.sub(r'"[^"\n]*"', aside, text)

    def word(value: str) -> str:
        value = value.strip()
        return words[int(value[1:-1])].strip('"') if value.startswith('"') else value

    def declared(found: re.Match) -> str:
        type_, name, notes, default = found.group(1), found.group(2), found.group(3), found.group(4)
        type_ = type_.lower() if type_.lower() in ("texture2d", "string") else type_
        if name in BUILTIN:
            return ""
        if type_ == "string":
            return ""
        if type_ == "texture2d":
            shader.textures.append(name)
            return ""
        if type_ not in SIZES:
            raise ShaderError(f"The setting {name} is a {type_}, which SprigCast can't show yet.")
        said = {key: word(value) for _kind, key, value in _NOTE.findall(notes or "")}
        param = Param(name, type_, _numbers(default, SIZES[type_], type_), label=said.get("label", ""),
                      widget=said.get("widget_type", "").lower())
        for key in ("minimum", "maximum", "step"):
            try:
                setattr(param, key, float(said[key]))
            except (KeyError, ValueError):
                pass
        options = []
        for n in range(64):
            if f"option_{n}_value" not in said:
                break
            options.append((said[f"option_{n}_value"], said.get(f"option_{n}_label", said[f"option_{n}_value"])))
        param.choices = tuple(options)
        shader.params.append(param)
        return ""

    text = _UNIFORM.sub(declared, text)
    if len(shader.params) > MAX_PARAMS:
        raise ShaderError(f"That shader has {len(shader.params)} settings; SprigCast takes up to {MAX_PARAMS}.")
    for n, param in enumerate(shader.params):
        param.slot = FIRST_USER + n
    text, samplers = _cut(text, r"\bsampler_state\s+\w+")
    shader.samplers = [re.match(r"sampler_state\s+(\w+)", s).group(1) for s in samplers]
    text, techniques = _cut(text, r"\btechnique\s+\w+")
    for technique in techniques:
        named = re.search(r"pixel_shader\s*=\s*(\w+)\s*\(", technique)
        if named:
            shader.entry = named.group(1)
            break
    text, _ = _cut(text, r"\bstruct\s+VertData\b")
    text, _ = _cut(text, r"\bVertData\s+\w+\s*\(\s*VertData\s+\w+\s*\)")  # its own vertex shader: left out
    if not re.search(rf"\b{re.escape(shader.entry)}\s*\(", text):
        raise ShaderError("That file has no mainImage function, so it isn't a shader SprigCast can use.")
    shader.body = text.strip() + "\n"
    shader.used = {name for name in BUILTIN if re.search(rf"\b{name}\b", shader.body)}
    return shader


# OpenGL ----------------------------------------------------------------------------------------------------------

_GLSL_NAMES = {
    "float2": "vec2", "float3": "vec3", "float4": "vec4", "int2": "ivec2", "int3": "ivec3", "int4": "ivec4",
    "bool2": "bvec2", "bool3": "bvec3", "bool4": "bvec4", "uint2": "uvec2", "uint3": "uvec3", "uint4": "uvec4",
    "float2x2": "mat2", "float3x3": "mat3", "float4x4": "mat4", "half": "float", "half2": "vec2", "half3": "vec3",
    "half4": "vec4", "double": "float", "texture2d": "sampler2D", "Texture2D": "sampler2D",
    "frac": "fract", "lerp": "mix", "ddx": "dFdx", "ddy": "dFdy", "rsqrt": "inversesqrt", "fmod": "sc_fmod",
    "atan2": "atan", "saturate": "sc_saturate", "mul": "sc_mul", "clip": "sc_clip", "sincos": "sc_sincos",
    "mad": "sc_mad", "log10": "sc_log10", "trunc": "trunc",
}
_GLSL_HELPERS = """
float sc_saturate(float x) { return clamp(x, 0.0, 1.0); }
vec2 sc_saturate(vec2 x) { return clamp(x, 0.0, 1.0); }
vec3 sc_saturate(vec3 x) { return clamp(x, 0.0, 1.0); }
vec4 sc_saturate(vec4 x) { return clamp(x, 0.0, 1.0); }
float sc_fmod(float x, float y) { return x - y * trunc(x / y); }
vec2 sc_fmod(vec2 x, vec2 y) { return x - y * trunc(x / y); }
vec3 sc_fmod(vec3 x, vec3 y) { return x - y * trunc(x / y); }
vec4 sc_fmod(vec4 x, vec4 y) { return x - y * trunc(x / y); }
vec2 sc_fmod(vec2 x, float y) { return x - y * trunc(x / y); }
vec3 sc_fmod(vec3 x, float y) { return x - y * trunc(x / y); }
vec4 sc_fmod(vec4 x, float y) { return x - y * trunc(x / y); }
float sc_mad(float a, float b, float c) { return a * b + c; }
vec2 sc_mad(vec2 a, vec2 b, vec2 c) { return a * b + c; }
vec3 sc_mad(vec3 a, vec3 b, vec3 c) { return a * b + c; }
vec4 sc_mad(vec4 a, vec4 b, vec4 c) { return a * b + c; }
float sc_log10(float x) { return log(x) / 2.302585093; }
vec3 sc_log10(vec3 x) { return log(x) / 2.302585093; }
void sc_clip(float x) { if (x < 0.0) discard; }
void sc_clip(vec2 x) { if (any(lessThan(x, vec2(0.0)))) discard; }
void sc_clip(vec3 x) { if (any(lessThan(x, vec3(0.0)))) discard; }
void sc_clip(vec4 x) { if (any(lessThan(x, vec4(0.0)))) discard; }
void sc_sincos(float x, out float s, out float c) { s = sin(x); c = cos(x); }
#define sc_mul(a, b) ((a) * (b))
"""
_GLSL_TYPES = {"float": "float", "int": "int", "bool": "bool", "float2": "vec2", "float3": "vec3",
               "float4": "vec4", "int2": "ivec2", "int3": "ivec3", "int4": "ivec4"}
_WORD = re.compile(r"[A-Za-z_]\w*")


def _args(text: str, open_at: int) -> tuple[list[str], int]:
    """The arguments of the call whose ( is at open_at, and the index just past its )."""
    depth, start, out = 0, open_at + 1, []
    for i in range(open_at, len(text)):
        c = text[i]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                out.append(text[start:i].strip())
                return out, i + 1
        elif c == "," and depth == 1:
            out.append(text[start:i].strip())
            start = i + 1
    raise ShaderError("A ( is missing its ).")


_SAMPLE = re.compile(r"\b(\w+)\s*\.\s*(Sample|SampleLevel|SampleBias|SampleGrad|Load)\s*\(")


def _sampling(text: str) -> str:
    """`tex.Sample(sampler, uv)` and its relatives, as GLSL's texture calls."""
    while True:
        found = _SAMPLE.search(text)
        if not found:
            return text
        args, end = _args(text, found.end() - 1)
        tex, how = found.group(1), found.group(2)
        if how == "Load":
            call = f"texelFetch({tex}, ivec3({args[0]}).xy, 0)"
        elif how == "SampleLevel" and len(args) >= 3:
            call = f"textureLod({tex}, {args[1]}, {args[2]})"
        elif how == "SampleBias" and len(args) >= 3:
            call = f"texture({tex}, {args[1]}, {args[2]})"
        elif how == "SampleGrad" and len(args) >= 4:
            call = f"textureGrad({tex}, {args[1]}, {args[2]}, {args[3]})"
        elif len(args) >= 2:
            call = f"texture({tex}, {args[1]})"
        else:
            raise ShaderError(f"{tex}.{how} is used in a way SprigCast can't read.")
        text = text[:found.start()] + call + text[end:]


_CAST = re.compile(r"\(\s*(float[234]?|int[234]?|bool|uint|vec[234]|ivec[234])\s*\)\s*(?=[\w(.])")


def _casts(text: str) -> str:
    """`(float)x` as `float(x)`: the cast takes the one thing right after it."""
    while True:
        found = _CAST.search(text)
        if not found:
            return text
        i = found.end()
        j = i
        if text[j] == "(":
            _, j = _args(text, j)
        else:
            j = re.compile(r"[\w.]*").match(text, j).end()
            while j < len(text) and text[j] in "([":
                _, j = _args(text, j)
                j = re.compile(r"[\w.]*").match(text, j).end()
        text = f"{text[:found.start()]}{found.group(1)}({text[i:j]}){text[j:]}"


_PLAIN_INIT = re.compile(r"\b(vec[234]|ivec[234])\s+(\w+)\s*=\s*(" + _NUMBER.pattern + r")\s*([;,])")
_SEMANTIC = re.compile(r"\)\s*:\s*(?:TARGET|SV_Target\d*|SV_TARGET\d*|COLOR\d*)\b", re.I)


def glsl(shader: Shader) -> str:
    """The fragment shader for the OpenGL compositor. Its inputs: `uniform sampler2D image`, the built-ins and
    the file's own settings by their names, and `in vec2 sc_uv` (0, 0 at the picture's top left)."""
    body = _SEMANTIC.sub(")", shader.body)
    body = re.sub(r"\[\s*(?:loop|unroll|branch|flatten|fastopt)(?:\s*\([^)]*\))?\s*\]", " ", body)
    body = re.sub(r"\bstatic\s+", "", body)
    body = _sampling(body)
    body = _WORD.sub(lambda m: _GLSL_NAMES.get(m.group(0), m.group(0)), body)
    body = _casts(body)
    body = _PLAIN_INIT.sub(lambda m: f"{m.group(1)} {m.group(2)} = {m.group(1)}({m.group(3)}){m.group(4)}", body)
    lines = ["#version 330", "uniform sampler2D image;"]
    for name, type_ in BUILTIN.items():
        if type_ in _GLSL_TYPES:
            lines.append(f"uniform {_GLSL_TYPES[type_]} {name};")
    lines.append("const mat4 ViewProj = mat4(1.0);")
    lines += [f"#define {name} image" for name in shader.textures]
    lines += [f"uniform {_GLSL_TYPES[p.type]} {p.name};" for p in shader.params]
    lines += ["in vec2 sc_uv;", "out vec4 sc_color;", "struct VertData { vec4 pos; vec2 uv; };", _GLSL_HELPERS, body,
              "void main() {", "    VertData v;", "    v.pos = vec4(sc_uv * uv_size, 0.0, 1.0);", "    v.uv = sc_uv;",
              f"    sc_color = {shader.entry}(v);", "}"]
    return "\n".join(lines) + "\n"


_SLOT_PART = ("x", "xy", "xyz", "xyzw")


def _slot_read(type_: str, slot: int, first: int = 0) -> str:
    """How the OpenGL engine's GLSL reads a number from its slots (`sc_slots`: the Direct3D cbuffer's 16-byte slots,
    the same bytes, as uvec4s): floats by their bits, ints and bools as they are."""
    n = SIZES.get(type_, 1)
    part = "xyzw"[first:first + n]
    at = f"sc_slots[{slot}].{part}"
    if type_.startswith("float"):
        return f"uintBitsToFloat({at})"
    if type_ == "bool":
        return f"({at} != 0u)"
    return f"int({at})" if n == 1 else f"ivec{n}({at})"


def glsl_engine(shader: Shader) -> str:
    """The fragment shader for the native engine's OpenGL compositor (macOS, Linux): glsl()'s, but every number
    comes from `uniform uvec4 sc_slots[32]`, filled with the same bytes as the Direct3D engine's cbuffer (SLOTS,
    then slots()), so the engine sets them all with one call and needs no names."""
    text = glsl(shader)
    lines = text.split("\n")
    out = []
    for line in lines:
        m = re.match(r"uniform (\w+) (\w+);$", line)
        if m and m.group(2) in SLOTS:
            slot, part = SLOTS[m.group(2)]
            out.append(f"#define {m.group(2)} {_slot_read(BUILTIN[m.group(2)], slot, part)}")
            continue
        if m and m.group(2) != "image":
            continue  # the file's own settings: below
        if line == "in vec2 sc_uv;":
            out.append("uniform uvec4 sc_slots[32];")
            out += [f"#define {p.name} {_slot_read(p.type, p.slot)}" for p in shader.params]
        out.append(line)
    return "\n".join(out)


def engine_text(shader: Shader) -> str:
    """What the native engine compiles: HLSL on Windows (Direct3D), the OpenGL engine's GLSL elsewhere."""
    import sys

    return hlsl(shader) if sys.platform == "win32" else glsl_engine(shader)


GLSL_VERTEX = """
#version 330
out vec2 sc_uv;
void main() {
    vec2 corner = vec2(float(gl_VertexID & 1), float(gl_VertexID >> 1));
    sc_uv = corner;
    gl_Position = vec4(corner * 2.0 - 1.0, 0.0, 1.0);
}
"""

# Direct3D --------------------------------------------------------------------------------------------------------

_HLSL_OFFSET = "xyzw"


def hlsl(shader: Shader) -> str:
    """The pixel shader for the Direct3D engine: entry `sc_main`, numbers in cbuffer slots (see SLOTS), the
    picture in t0, one sampler (s0) under every sampler name the file used."""
    body = re.sub(r"\btexture2d\b", "Texture2D", shader.body)
    body = re.sub(r"\)\s*:\s*TARGET\b", ") : SV_Target", body, flags=re.I)
    lines = ["cbuffer Numbers : register(b0) {"]
    for name, (slot, part) in SLOTS.items():
        lines.append(f"    {BUILTIN[name]} {name} : packoffset(c{slot}.{_HLSL_OFFSET[part]});")
    for p in shader.params:
        lines.append(f"    {p.type} {p.name} : packoffset(c{p.slot});")
    lines += ["};", "static const float4x4 ViewProj = float4x4(1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1);",
              "Texture2D image : register(t0);", "SamplerState sc_sampler : register(s0);"]
    lines += [f"#define {name} sc_sampler" for name in dict.fromkeys(["textureSampler", *shader.samplers])]
    lines += [f"#define {name} image" for name in shader.textures]
    lines += ["struct VertData { float4 pos : SV_Position; float2 uv : TEXCOORD0; };", body,
              f"float4 sc_main(VertData v) : SV_Target {{ return {shader.entry}(v); }}"]
    return "\n".join(lines) + "\n"


LOOKS = (("crt", "Old Tube"), ("retro", "Pocket Pixels"), ("split", "Color Split"), ("vhs", "Worn Tape"),
         ("rainbow", "Color Wheel"), ("duotone", "Two Tone"))  # (file in core/shaders, name shown)
_read: dict[str, tuple[float, Shader | None, str]] = {}  # key -> (file time, what was read, why not)


def source_text(key: str) -> str:
    """The text behind "look:<name>" or a file's path. Raises ShaderError with a plain reason."""
    from pathlib import Path

    if key.startswith("look:"):
        path = Path(__file__).with_name("shaders") / f"{key[5:]}.shader"
    else:
        path = Path(key)
    import stat

    try:
        info = path.stat()
        # A device or a pipe says it is 0 bytes long and never ends: /dev/zero filled the memory until the
        # system ended SprigCast (Dew's row 97, 2026-11-28). Only a real file is read, and never past the limit,
        # so one that grows after the look at its size can't either.
        if not stat.S_ISREG(info.st_mode):
            raise ShaderError("That isn't a shader file.")
        if info.st_size > MAX_BYTES:
            raise ShaderError("That file is too big to be a shader.")
        with open(path, "rb") as file:
            data = file.read(MAX_BYTES + 1)
    except OSError as exc:
        raise ShaderError(f"Can't open that file: {exc.strerror or exc}") from None
    if len(data) > MAX_BYTES:
        raise ShaderError("That file is too big to be a shader.")
    for mark, encoding in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if data.startswith(mark):  # Notepad's "Unicode" is UTF-16: told by the mark it starts with
            return data.decode(encoding, errors="replace")
    return data.decode("utf-8", errors="replace")


def load(key: str) -> tuple[Shader | None, str]:
    """(the shader behind "look:<name>" or a path, "") or (None, why not). Read once per file change."""
    import os

    try:
        stamp = 0.0 if key.startswith("look:") else os.stat(key).st_mtime
    except OSError:
        stamp = -1.0
    known = _read.get(key)
    if known is not None and known[0] == stamp:
        return known[1], known[2]
    try:
        got: tuple[Shader | None, str] = (read(source_text(key)), "")
    except ShaderError as exc:
        got = (None, str(exc))
    if len(_read) > 64:
        _read.clear()
    _read[key] = (stamp, *got)
    return got


# Settings --------------------------------------------------------------------------------------------------------

def field_keys(param: Param) -> list[str]:
    """The filter-setting keys one of the file's settings is stored under."""
    if param.is_color:
        return [f"u_{param.name}" if param.name.lower().endswith("color") else f"u_{param.name}_color"]
    count = SIZES[param.type]
    if count == 1:
        return [f"u_{param.name}"]
    return [f"u_{param.name}_{'xyzw'[i]}" for i in range(count)]


def _hex(rgb: tuple[float, ...]) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, c)) * 255):02x}" for c in rgb[:3])


def defaults(shader: Shader) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for p in shader.params:
        keys = field_keys(p)
        if p.is_color:
            out[keys[0]] = _hex(p.default)
        elif p.type == "bool":
            out[keys[0]] = bool(p.default[0])
        elif p.choices:
            out[keys[0]] = str(int(p.default[0]))
        else:
            for key, value in zip(keys, p.default):
                out[key] = int(value) if p.type.startswith("int") else float(value)
    return out


def values(shader: Shader, settings: dict[str, Any]) -> tuple[tuple[str, tuple[float, ...]], ...]:
    """Each of the file's settings with the numbers to draw with: what's saved, else the file's own."""
    base = defaults(shader)
    out = []
    for p in shader.params:
        keys = field_keys(p)
        if p.is_color:
            text = str(settings.get(keys[0], base[keys[0]])).lstrip("#")
            try:
                rgb = tuple(int(text[i:i + 2], 16) / 255 for i in (0, 2, 4))
            except ValueError:
                rgb = p.default[:3]
            out.append((p.name, (*rgb, p.default[3] if len(p.default) > 3 else 1.0)))
            continue
        numbers = []
        for key in keys:
            try:
                numbers.append(float(settings.get(key, base[key])))
            except (TypeError, ValueError):
                numbers.append(float(base[key]))
        out.append((p.name, tuple(numbers)))
    return tuple(out)


_LIVE = re.compile(r"\b(?:elapsed_time\w*|rand_f|local_time)\b")


def live(shader: Shader) -> bool:
    """True when its picture changes by itself from frame to frame: it reads the time or a new random number."""
    return bool(_LIVE.search(shader.body))


def slots(shader: Shader, numbers: tuple[tuple[str, tuple[float, ...]], ...]) -> bytes:
    """The file's settings as the Direct3D engine's slots FIRST_USER and up: 16 bytes each."""
    by_name = dict(numbers)
    out = bytearray()
    for p in shader.params:
        got = tuple(by_name.get(p.name, p.default)) + (0.0,) * 4
        if p.type.startswith(("int", "bool")):
            out += struct.pack("<4i", *(int(v) for v in got[:4]))
        else:
            out += struct.pack("<4f", *got[:4])
    return bytes(out)
