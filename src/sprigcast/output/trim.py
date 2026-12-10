"""Trim and export (C1, user 2026-12-09): cut the start and end off a recording or replay and save it as an MP4,
as it is (horizontal) or cropped to vertical for Shorts, Reels and TikTok.

`trim_copy` doesn't re-encode: it copies the picture and sound from the keyframe at or before the start (so the
clip may begin up to a couple of seconds early) to the end. A few seconds of disk for an hour's file, no CPU or GPU.
`trim_vertical` crops a 9:16 strip (where `x` says, 0 left .. 0.5 middle .. 1 right), or lays out any box of the
picture with a round or square facecam over it (`layout`, plan_layout), shrinks it to 720x1280 and encodes it: exact to the frame, and as heavy as a short recording (x264 veryfast on 2 threads), so the caller
runs it on a thread. Both
call progress(share 0..1) and stop early when cancel() says so (the part-made file is removed).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path

log = logging.getLogger(__name__)

VERTICAL = (720, 1280)
VERTICAL_KBPS = 6000


class Cancelled(Exception):
    pass


def out_path(src: Path, kind: str) -> Path:
    """`<name> trim.mp4` or `<name> vertical.mp4` beside the file, never over another one."""
    from sprigcast.output.naming import unique

    return unique(src.parent, f"{src.stem} {kind}", "mp4")


def duration(src: Path) -> float:
    """The file's length in seconds (0 when it can't be read)."""
    import av

    try:
        with av.open(str(src)) as f:
            if f.duration:
                return f.duration / 1_000_000
            v = next((s for s in f.streams if s.type == "video"), None)
            return float(v.duration * v.time_base) if v is not None and v.duration else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def _check(start: float, end: float) -> None:
    if not (0 <= start < end):
        raise ValueError("the end must come after the start")


def trim_copy(src: Path, start: float, end: float, dest: Path | None = None,
              progress: Callable[[float], None] | None = None,
              cancel: Callable[[], bool] | None = None) -> Path:
    """Copy start..end (seconds) into an MP4, no re-encoding. Returns the new file."""
    import av

    _check(start, end)
    dest = dest or out_path(src, "trim")
    try:
        with av.open(str(src)) as f, av.open(str(dest), "w", format="mp4") as out:
            streams = [s for s in f.streams if s.type in ("video", "audio")]
            video = next((s for s in streams if s.type == "video"), None)
            pairs = {s.index: out.add_stream_from_template(s) for s in streams}
            if video is not None and start > 0:
                f.seek(int(start / video.time_base), stream=video, backward=True, any_frame=False)
            origin: float | None = None  # the first kept keyframe's time: 0 in the new file
            for packet in f.demux(*streams):
                if packet.size == 0 or packet.pts is None:
                    continue
                t = float(packet.pts * packet.time_base)
                if origin is None:
                    if packet.stream.type != "video" and video is not None:
                        continue  # sound before the first picture
                    if packet.stream.type == "video" and not packet.is_keyframe:
                        continue
                    origin = t
                if t < origin:
                    continue
                if t > end:
                    if packet.stream.type == "video" or video is None:
                        break
                    continue
                shift = int(round(origin / packet.time_base))
                packet.pts -= shift
                if packet.dts is not None:
                    packet.dts -= shift
                packet.stream = pairs[packet.stream.index]
                out.mux(packet)
                if progress is not None:
                    progress(min(1.0, (t - origin) / max(1e-6, end - origin)))
                if cancel is not None and cancel():
                    raise Cancelled
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    log.info("trim: %s %.1f-%.1f s -> %s (copied, no re-encode)", src.name, start, end, dest.name)
    return dest


def crop_box(width: int, height: int, x: float = 0.5) -> tuple[int, int, int, int]:
    """(left, top, w, h) of the 9:16 strip of a picture, `x` 0 left .. 1 right. Even numbers, as encoders like."""
    w = min(width, int(height * 9 / 16)) // 2 * 2
    h = height // 2 * 2
    left = int(round((width - w) * max(0.0, min(1.0, x)))) // 2 * 2
    return left, 0, w, h


LAYOUTS = ("full", "round", "square")
RING_PX = 6  # the white ring round a facecam
SOFT_PX = 4  # a round cam's soft edge
CORNER_PX = 24  # a square cam's rounded corners


def _fraction_box(box, width: int, height: int) -> tuple[int, int, int, int]:
    """(x, y, w, h) fractions 0..1 of a picture as whole pixels inside it, at least 2x2."""
    x, y, w, h = (max(0.0, min(1.0, float(v))) for v in box)
    left, top = int(round(x * width)), int(round(y * height))
    right, bottom = int(round(min(1.0, x + w) * width)), int(round(min(1.0, y + h) * height))
    left, top = min(left, width - 2), min(top, height - 2)
    return left, top, max(2, right - left), max(2, bottom - top)


def cover_box(box: tuple[int, int, int, int], aspect: float) -> tuple[int, int, int, int]:
    """The middle of a pixel box cut to `aspect` (w/h), so scaling it fills the frame with nothing squashed."""
    left, top, w, h = box
    if w / h > aspect:  # wider: the sides go
        cut = max(2, int(round(h * aspect)))
        return left + (w - cut) // 2, top, cut, h
    cut = max(2, int(round(w / aspect)))
    return left, top + (h - cut) // 2, w, cut


def plan_layout(layout: dict | None, width: int, height: int, x: float = 0.5) -> dict:
    """A vertical layout (Bramble's File > Trim and Export, user 2026-12-10: a light Shorts/TikTok maker) in pixels.

    layout: {"kind": "full" | "round" | "square",
             "game": (x, y, w, h) fractions of the source: what fills the 720x1280 frame (cut to 9:16 from its
                     middle, so nothing is squashed),
             "cam_src": (x, y, w, h) fractions of the source: the facecam (round and square only; a square from its
                        middle is used),
             "cam": (cx, cy, size): its centre as fractions of the output's width and height, and its size as a
                    fraction of the output's width}.
    None: today's 9:16 strip at `x`, full screen."""
    out_w, out_h = VERTICAL
    layout = dict(layout or {})
    kind = layout.get("kind") or "full"
    if kind not in LAYOUTS:
        raise ValueError(f"layout kind must be one of {', '.join(LAYOUTS)}")
    if layout.get("game") is None:
        left, top, w, h = crop_box(width, height, x)
        game = (left, top, w, h)
    else:
        game = cover_box(_fraction_box(layout["game"], width, height), out_w / out_h)
    plan = {"kind": kind, "game": game}
    if kind != "full":
        if layout.get("cam_src") is None:
            raise ValueError("a round or square cam needs cam_src, the facecam's box in the source")
        cam_src = cover_box(_fraction_box(layout["cam_src"], width, height), 1.0)
        cx, cy, size = (float(v) for v in (layout.get("cam") or (0.5, 0.2, 0.4)))
        side = max(16, min(out_w, int(round(size * out_w)))) // 2 * 2
        left = int(round(cx * out_w - side / 2))
        top = int(round(cy * out_h - side / 2))
        left, top = max(0, min(out_w - side, left)), max(0, min(out_h - side, top))
        plan.update(cam_src=cam_src, cam=(left, top, side), mask=cam_mask(kind, side))
    return plan


def cam_mask(kind: str, side: int):
    """(shape, ring) alpha arrays side x side x 1, float32: where the cam shows, and its white ring. Made once."""
    import numpy as np

    at = np.arange(side, dtype=np.float32) + 0.5
    xx, yy = np.meshgrid(at, at)
    half = side / 2
    if kind == "round":
        inside = half - np.hypot(xx - half, yy - half)  # px inside the edge (negative outside)
        shape = np.clip(inside / SOFT_PX, 0.0, 1.0)
        edge = SOFT_PX  # the ring stays a full 6 px inside the soft fade
    else:
        r = min(CORNER_PX, half)
        qx = np.abs(xx - half) - (half - r)
        qy = np.abs(yy - half) - (half - r)
        outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
        inside = -outside
        shape = np.clip(inside + 0.5, 0.0, 1.0)  # a one-pixel soft edge: corners without steps
        edge = 0.0
    ring = np.clip(edge + RING_PX + 0.5 - inside, 0.0, 1.0)
    return shape[..., None].astype(np.float32), ring[..., None].astype(np.float32)


def _scaled(rgb, size: tuple[int, int]):
    """An RGB array scaled to (w, h) by FFmpeg's scaler."""
    import av

    return av.VideoFrame.from_ndarray(rgb, format="rgb24").reformat(*size, format="rgb24").to_ndarray()


def compose_vertical(rgb, plan: dict):
    """One source picture (RGB array) laid out as the 720x1280 vertical picture, RGB."""
    import numpy as np

    left, top, w, h = plan["game"]
    picture = _scaled(np.ascontiguousarray(rgb[top:top + h, left:left + w]), VERTICAL)
    if plan["kind"] == "full":
        return picture
    sl, st, sw, sh = plan["cam_src"]
    cl, ct, side = plan["cam"]
    cam = _scaled(np.ascontiguousarray(rgb[st:st + sh, sl:sl + sw]), (side, side)).astype(np.float32)
    shape, ring = plan["mask"]
    under = picture[ct:ct + side, cl:cl + side].astype(np.float32)
    face = cam * (1.0 - ring) + 255.0 * ring
    picture = np.array(picture)  # (writable)
    picture[ct:ct + side, cl:cl + side] = (under * (1.0 - shape) + face * shape + 0.5).astype(np.uint8)
    return picture


def _video_codec() -> str:
    from sprigcast.output.recorder import has_encoder

    return "libx264" if has_encoder("libx264") else "h264"


def trim_vertical(src: Path, start: float, end: float, x: float = 0.5, dest: Path | None = None,
                  progress: Callable[[float], None] | None = None,
                  cancel: Callable[[], bool] | None = None, layout: dict | None = None) -> Path:
    """start..end at 720x1280, re-encoded (H.264 + AAC): the 9:16 strip at `x`, or a `layout` (plan_layout: full
    screen, or a round or square facecam over it). Returns the new file."""
    import av

    _check(start, end)
    dest = dest or out_path(src, "vertical")
    try:
        with av.open(str(src)) as f, av.open(str(dest), "w", format="mp4") as out:
            video = next(s for s in f.streams if s.type == "video")
            audio = next((s for s in f.streams if s.type == "audio"), None)
            fps = Fraction(video.average_rate or 30).limit_denominator(1001)
            vout = out.add_stream(_video_codec(), rate=fps)
            vout.width, vout.height = VERTICAL
            vout.pix_fmt = "yuv420p"
            vout.bit_rate = VERTICAL_KBPS * 1000
            vout.options = {"preset": "veryfast", "threads": "2"} if vout.codec_context.name == "libx264" else {}
            aout = out.add_stream("aac", rate=48000, layout="stereo") if audio is not None else None
            if aout is not None:
                aout.bit_rate = 160_000
            if start > 0:
                f.seek(int(start / video.time_base), stream=video, backward=True, any_frame=False)
            box = None
            frames = 0
            resampler = av.AudioResampler(format="fltp", layout="stereo", rate=48000) if aout is not None else None
            samples = 0
            for frame in f.decode(*[s for s in (video, audio) if s is not None]):
                t = frame.time
                if t is None or t < start:
                    continue
                if t > end:
                    if isinstance(frame, av.VideoFrame):
                        break
                    continue
                if isinstance(frame, av.VideoFrame):
                    if box is None:
                        box = plan_layout(layout, frame.width, frame.height, x)
                    if box["kind"] == "full":  # (as before layouts: the crop scaled straight to YUV)
                        left, top, w, h = box["game"]
                        rgb = frame.to_ndarray(format="rgb24")[top:top + h, left:left + w]
                    else:
                        rgb = compose_vertical(frame.to_ndarray(format="rgb24"), box)
                    picture = av.VideoFrame.from_ndarray(rgb, format="rgb24").reformat(*VERTICAL, format="yuv420p")
                    picture.pts = frames
                    picture.time_base = 1 / fps
                    frames += 1
                    for packet in vout.encode(picture):
                        out.mux(packet)
                    if progress is not None:
                        progress(min(1.0, (t - start) / (end - start)))
                    if cancel is not None and cancel():
                        raise Cancelled
                elif aout is not None:
                    frame.pts = None
                    for piece in resampler.resample(frame):
                        piece.pts = samples
                        samples += piece.samples
                        for packet in aout.encode(piece):
                            out.mux(packet)
            for packet in vout.encode(None):
                out.mux(packet)
            if aout is not None:
                for packet in aout.encode(None):
                    out.mux(packet)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    log.info("trim: %s %.1f-%.1f s -> %s (vertical %dx%d, %s)", src.name, start, end, dest.name, *VERTICAL,
             (layout or {}).get("kind") or f"x {x:.2f}")
    return dest
