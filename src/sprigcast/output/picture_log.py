"""What decides how sharp the stream looks, said in the log: once when an encoder opens, and for the leaves on air
whenever that changes.

Mikedog151 (2026-12-16): "streaming but it is not crystal clear compared to OBS", soft smeared HUD text at 720p.
His log said the encoder (x264) and nothing about the rest: what size each place sends from which canvas, the bits
each pixel gets, the encoder's options next to what OBS uses by default, and whether a leaf is drawn bigger than
its source gives (an earlier log of his read a capture card at 640x480 onto a 1280x720 canvas). Pure functions:
the recorder and the window call them and log the line.
"""

from __future__ import annotations

from collections.abc import Iterable

UPSCALED = 1.2  # a leaf drawn this much bigger than its source gives (in pixels sent) looks soft
STRETCHED = 1.06  # its width and height scaled this differently: squashed or pulled
LEAVES_SAID = 4  # the leaves named in the line (the biggest upscales first)

# OBS Studio's defaults for the same encoders (ideas only, no OBS code): what each would use at this bitrate.
OBS_X264_PRESET = "veryfast"
X264_SPEED = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow")
# What x264's fastest presets leave out, which veryfast keeps (x264's own preset table)
X264_LEFT_OUT = {
    "ultrafast": "no deblocking (edges and text break into blocks), no CABAC (about 10-15% more bits for the same "
                 "picture), no adaptive quantization, no B-frames, simplest motion search",
    "superfast": "simpler motion search and fewer reference frames (about 5% more bits for the same picture)",
}
NVENC_OBS_PRESET = "p5"  # OBS's "Quality" on new NVENC; p1-p3 are its faster, softer steps
AMF_OBS_QUALITY = "quality"  # OBS's default AMF preset ("Quality")
QSV_OBS_PRESET = "balanced"


def bits_a_pixel(kbps: int, size: tuple[int, int], fps: int) -> float:
    """The bits each pixel of each frame gets: under ~0.06 moving games look smeared on H.264."""
    w, h = size
    return kbps * 1000 / max(1, w * h * max(1, fps))


def obs_gaps(codec: str, opts: dict[str, str], b_frames: int, keyint_s: float) -> list[str]:
    """What this encoder's options leave out that OBS's defaults keep, each with what it costs the picture. Empty:
    nothing softer than OBS at the same bitrate."""
    gaps = []
    if codec == "libx264":
        preset = opts.get("preset", "veryfast")
        if preset in X264_SPEED and X264_SPEED.index(preset) < X264_SPEED.index(OBS_X264_PRESET):
            gaps.append(f"x264 preset {preset} (OBS: {OBS_X264_PRESET}): {X264_LEFT_OUT.get(preset, 'less search')}")
        if opts.get("aq-mode") == "0" and preset != "ultrafast":
            gaps.append("adaptive quantization off (OBS: on): flat areas and dark scenes band and smear")
        if opts.get("tune") == "zerolatency":
            gaps.append("tune zerolatency (OBS: none): no look-ahead or B-frames, more bits for the same picture")
        lookahead = opts.get("rc-lookahead")
        if lookahead is not None and int(lookahead) < 10:
            gaps.append(f"look-ahead {lookahead} frames (OBS veryfast: 10)")
    elif "nvenc" in codec:
        preset = opts.get("preset", "")
        if preset[:1] == "p" and preset[1:].isdigit() and int(preset[1:]) < int(NVENC_OBS_PRESET[1:]):
            gaps.append(f"NVENC preset {preset} (OBS: {NVENC_OBS_PRESET} Quality): faster, softer")
        if opts.get("tune") in ("ll", "ull"):
            gaps.append(f"NVENC tuning {opts['tune']} (OBS: hq): low latency gives up picture quality")
        if b_frames < 2 and "h264" in codec:
            gaps.append(f"{b_frames} B-frames (OBS: 2): fewer bits go to the picture viewers see")
    elif "amf" in codec:
        quality = opts.get("quality", "")
        if quality and quality != AMF_OBS_QUALITY:
            gaps.append(f"AMF quality {quality} (OBS: {AMF_OBS_QUALITY})")
        if opts.get("usage") == "lowlatency":
            gaps.append("AMF usage lowlatency (OBS: transcoding)")
    elif "qsv" in codec:
        preset = opts.get("preset", "")
        if preset in ("veryfast", "faster", "fast"):
            gaps.append(f"Quick Sync preset {preset} (OBS: {QSV_OBS_PRESET})")
    if keyint_s and keyint_s < 2:
        gaps.append(f"a keyframe every {keyint_s:g} s (OBS: 2 s): keyframes cost the most bits")
    return gaps


def encoder_line(name: str, codec: str, opts: dict[str, str], canvas: tuple[int, int], out: tuple[int, int],
                 fps: int, kbps: int, b_frames: int, keyint_s: float, rate_control: str,
                 downscale: str = "") -> str:
    """One line on what an output sends and how: "picture: Twitch sends 1280x720 at 30 fps from the 1920x1080
    canvas (shrunk 1.5x, bicubic) on 1500 kbps (0.05 bits a pixel, needs about 2500 for this size), x264 cbr
    preset ultrafast ...; softer than OBS's defaults: ...". Encoder keys only (the stream key is never in them)."""
    from sprigcast.app.optimize import needed_kbps

    w, h = out
    cw, ch = canvas
    if (cw, ch) == (w, h) or not cw or not ch:
        size = f"{w}x{h} at {fps} fps (the canvas's own size)"
    else:
        k = max(cw / max(1, w), ch / max(1, h))
        how = "shrunk" if k >= 1 else "enlarged"
        size = (f"{w}x{h} at {fps} fps from the {cw}x{ch} canvas ({how} {max(k, 1 / k):.2g}x"
                + (f", {downscale}" if downscale and k > 1 else "") + ")")
        if abs((cw / ch) - (w / h)) > 0.02:
            size += f", shape changed from {cw / ch:.2f} to {w / h:.2f}"
    need = needed_kbps(min(w, h), fps)
    bpp = bits_a_pixel(kbps, out, fps)
    rate = f"{kbps} kbps ({bpp:.3f} bits a pixel" + (f"; about {need} kbps carries {min(w, h)}p{fps} cleanly"
                                                     if kbps < need and bpp < 0.1 else "") + ")"
    shown = ", ".join(f"{k} {v}" for k, v in sorted(opts.items()) if k not in ("maxrate", "bufsize"))
    line = (f"{size} on {rate}; encoder {codec} {rate_control}" + (f" ({shown})" if shown else "")
            + f", a keyframe every {keyint_s:g} s, {b_frames} B-frames")
    gaps = obs_gaps(codec, opts, b_frames, keyint_s)
    line += ("; softer than OBS's defaults at the same bitrate: " + "; ".join(gaps)) if gaps else \
        "; nothing softer than OBS's defaults"
    return f"picture: {name} sends {line}"


def soft_leaves(items: Iterable, sizes: dict[str, tuple[int, int]], names: dict[str, str],
                canvas: tuple[int, int], out: tuple[int, int]) -> list[tuple[float, str]]:
    """The leaves drawn bigger than their source gives in the pixels sent, or stretched: (how much, words).
    items: (SceneItem, extra scale) pairs, nested sprigs already flattened by the caller."""
    found = []
    shrink = min(out[0] / max(1, canvas[0]), out[1] / max(1, canvas[1]))
    for item, extra in items:
        size = sizes.get(item.source)
        if not size or not size[0] or not size[1]:
            continue
        sx, sy = item.picture_scale(size)
        sx, sy = abs(sx) * extra, abs(sy) * extra
        if not sx or not sy:
            continue
        up = max(sx, sy) * shrink
        pulled = max(sx, sy) / min(sx, sy)
        if up < UPSCALED and pulled < STRETCHED:
            continue
        cw, ch = item.cropped_size(size)
        words = f"{names.get(item.source, item.source)} gives {cw}x{ch}"
        if up >= UPSCALED:
            words += f", drawn {round(cw * sx * shrink)}x{round(ch * sy * shrink)} in the picture sent ({up:.2g}x " \
                     "bigger: soft)"
        if pulled >= STRETCHED:
            words += f", stretched {cw / ch:.2f} to {cw * sx / (ch * sy):.2f}"
        found.append((max(up, pulled), words))
    return sorted(found, key=lambda f: -f[0])


def leaves_line(canvas_name: str, bloom_name: str, soft: list[tuple[float, str]]) -> str:
    """"picture leaves: horizontal (Gaming): Capture Card gives 640x480, drawn 1280x720 ... (3 more)"."""
    if not soft:
        return f"picture leaves: {canvas_name} ({bloom_name}): every leaf on air is drawn at or under its own size"
    shown = "; ".join(words for _, words in soft[:LEAVES_SAID])
    more = len(soft) - LEAVES_SAID
    return f"picture leaves: {canvas_name} ({bloom_name}): {shown}" + (f" ({more} more)" if more > 0 else "")


def flat_items(collection, scene, extra: float = 1.0, depth: int = 0) -> list[tuple]:
    """The visible leaves of a bloom with any sprig inside it opened up (its own scale carried in)."""
    scenes = {s.id: s for s in collection.scenes}
    sources = {c.id: c for c in getattr(collection, "sources", [])}
    out = []
    for item in scene.items:
        if not item.visible:
            continue
        inner = scenes.get(item.source)
        source = sources.get(item.source)
        if inner is None and source is not None and hasattr(collection, "part_of"):
            part = collection.part_of(source)  # a placed sprig: its leaves, in the layout for this canvas
            inner = collection.shape_for(part, scene.canvas) if part is not None else None
        if inner is not None and depth < 4:
            out += flat_items(collection, inner, extra * abs(item.scale), depth + 1)
        else:
            out.append((item, extra))
    return out
