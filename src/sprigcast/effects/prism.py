"""Prism: run a source's picture through a shader. Six ready-made looks, or any shader file you already have.

Add Prism in a source's Filters window and pick a look:
    Old Tube        a curved glass tube with scan lines and a soft glow
    Worn Tape       colour bleeding sideways, a wobble, rolling noise
    Pocket Pixels   big square pixels in only a few shades
    Color Split     red and blue pulled apart
    Color Wheel     every colour turning round the wheel
    Two Tone        the picture in just two colours

Or pick "From a shader file…" and choose a .shader, .effect or .hlsl file: the text files streamers share for
shader filters (a `mainImage` function, with `image`, `elapsed_time`, `uv_size` and friends). The file's own
settings show up as sliders, switches and colours under it. Edit the file and it is read again.

Not carried over from such files: their own vertex shader (the picture's corners stay put) and extra pictures.

Built into SprigCast (user 2026-12-27): it sits in every leaf's Filters list, no plugin to add.
"""

from __future__ import annotations

from sprigcast.core import shader_files
from sprigcast.core.filters import Field, register_filter
from sprigcast.core.looks import FROM_FILE

PLUGIN = {"id": "prism", "name": "Prism", "version": 70, "adds": "Effect",
          "works_with": "Any Leaf or sprig",
          "about": "Shader looks for any source: old TV tube, worn tape, big pixels, color split and more. "
                   "Or load the shader files you already use.",
          "new": "Tidier names, the same as every 0.7 plugin (version 70)."}


def _key(settings: dict) -> str:
    if settings.get("look", shader_files.LOOKS[0][0]) == FROM_FILE:
        return str(settings.get("file", "")).strip()
    return f"look:{settings.get('look', shader_files.LOOKS[0][0])}"


def _title(name: str) -> str:
    return name.replace("_", " ").strip().capitalize() or name


def own_fields(settings: dict) -> list[Field]:
    """The picked shader's own settings as filter fields: sliders, switches, lists and colours."""
    key = _key(settings)
    shader = shader_files.load(key)[0] if key else None
    if shader is None:
        return []
    usual = shader_files.defaults(shader)
    out = []
    for p in shader.params:
        keys = shader_files.field_keys(p)
        label = p.label or _title(p.name)
        if p.is_color or p.type == "bool":
            out.append(Field(keys[0], label, usual[keys[0]]))
        elif p.choices:
            out.append(Field(keys[0], label, usual[keys[0]], choices=p.choices))
        else:
            whole = p.type.startswith("int")
            for n, key_ in enumerate(keys):
                value = usual[key_]
                low = p.minimum if p.minimum is not None else min(0.0, value * 4)
                high = p.maximum if p.maximum is not None else max(1.0, abs(value) * 4)
                step = p.step if p.step else (1.0 if whole else max((high - low) / 200, 0.001))
                name = label if len(keys) == 1 else f"{label} {'XYZW'[n]}"
                if whole:
                    out.append(Field(key_, name, int(value), int(low), int(max(high, low + 1)), max(1, int(step))))
                else:
                    out.append(Field(key_, name, float(value), float(low), float(high), float(step)))
    return out


register_filter("shader", "Shader", "video", [
    Field("look", "Look", shader_files.LOOKS[0][0],
          choices=tuple(sorted(shader_files.LOOKS, key=lambda look: look[1])) + ((FROM_FILE, "From a shader file…"),)),
    Field("file", "Shader File", "", file_types=shader_files.FILE_TYPES, show_when=("look", (FROM_FILE,))),
], more=own_fields)(None)
