"""Records one canvas plus the mixed audio to a video file.

Video is H.264 from the graphics card's own encoder (NVIDIA NVENC, AMD AMF, Intel Quick Sync, or
whatever Windows Media Foundation offers), or x264 on the CPU when none of them works.
Audio is AAC, 48 kHz stereo, from the mixer. MKV is the default container because a
crash or power cut still leaves a playable file; MP4 is lost if the app dies mid-recording.

Each Recorder owns one thread. The render thread and the mixer hand it frames and audio
blocks through small queues; when a queue is full the item is dropped and counted rather
than ever making the render thread wait.
"""

from __future__ import annotations

import logging
import math
import os
import queue
import sys
import threading
import time
from datetime import datetime
from fractions import Fraction
from pathlib import Path

import numpy as np

from sprigcast.sources.audio import SAMPLE_RATE

log = logging.getLogger(__name__)

OPENING_QUEUE = 2  # frames kept while the encoder is still opening
# Recording eases off instead of dropping: when the encoder's queue stays this full for EASE_AFTER_S,
# only every other frame is encoded (60 -> 30 fps, each shown twice as long; MKV and MP4 carry that
# fine) until the queue has been back under EASE_CLEAR for EASE_CLEAR_S. A busy PC (a game, other
# streaming apps) gave 3,489 dropped frames in bursts on 2026-11-15; half the frames for a few
# seconds looks smooth where bursts of drops stutter.
EASE_FULL = 2 / 3
EASE_AFTER_S = 2.0
EASE_CLEAR = 1 / 3
EASE_CLEAR_S = 5.0
EASE_MIN_FPS = 48  # only from 50/60 fps: 30 -> 15 would look worse than a few drops
FLOW_STALL_S = 2.0  # no frame written this long while running: the output's feed has stopped (check_flow)
# A longer hole in the feed (a stuck frame, the engine rebuilding) is filled up to this long, with the picture that
# ends it, so files and streams keep their timing; longer than this is left as a gap (counted as dropped).
FILL_LONG_S = 5.0
FLOW_REPEAT_S = 10.0  # a feed still stopped is said again this often (and the caller tries again to put it right)
VIDEO_QUEUE = 15  # frames waiting for the encoder (a quarter second at 60 fps); NV12 at output size, so at most ~45 MB at 1080p
AUDIO_QUEUE = 256  # mixer blocks (about 5 s)
WRITER_QUEUE = 8  # pictures the engine's writer keeps waiting (sprigcore.Writer): its own copies, on top of VIDEO_QUEUE
WRITER_ROOM_S = 1.0  # longest wait for room in the writer's queue before a picture is handed over anyway
CARD_BACK_S = 3.0  # after the engine lost its graphics device: how long before an encoder goes back to it (faults
#                    can come several in a row, and each move opens an encoder)
CARD_MOVE_S = 15.0  # an encoder that isn't there by then stays where it is
CARD_BACK_MOST = 5  # times a recording's encoder goes back
WRITER_OPEN_S = 10.0  # the writer's encoder and file opening (a graphics card's encoder can take a second)
WRITER_FINISH_S = 30.0  # what's queued written and the file closed, at stop
CONTAINERS = {"mkv": "matroska", "mp4": "mp4", "mov": "mov", "flv": "flv"}

def muxing_options(container_kind: str) -> dict[str, str]:
    """How a recording's file is written (output/replay.py muxing_options)."""
    from sprigcast.output.replay import muxing_options as options

    return options(container_kind)


TRACK_TITLES = {"stream": "Stream", "recording": "Everything", "vod": "VOD-safe", "voice": "Voice", "clips": "Clips",
                "track4": "Track 4", "track5": "Track 5"}

_nvenc_ok: bool | None = None


_checks = threading.RLock()  # encoders open on several threads at once; each check runs once, the rest wait


# A graphics-card encoder is only tried on a PC with that maker's card: opening one that isn't there still costs
# seconds (NVENC on an AMD-only PC held the window 4.8 s opening stream settings: Mikedog151, SC-LYWWRD).
_MAKERS = {"_nvenc": ("nvidia",), "_amf": ("amd", "radeon", "ati "), "_qsv": ("intel",)}
_gpus: tuple[str, ...] | None = None


def no_card_for(codec: str) -> bool:
    """True when Windows lists its graphics cards and none is made by this encoder's maker (NVENC with no NVIDIA
    card). False when the cards can't be read (Mac, Linux, a registry error): then the encoder is tried as before."""
    global _gpus
    makers = next((m for end, m in _MAKERS.items() if codec.endswith(end)), None)
    if makers is None:
        return False
    if _gpus is None:
        try:
            from sprigcast.app import lowend

            _gpus = tuple(n.lower() for n in lowend.gpu_names())
        except Exception:
            _gpus = ()
    return bool(_gpus) and not any(m in name for name in _gpus for m in makers)


def nvenc_works() -> bool:
    """True when NVENC can open and encode a frame on this machine. Checked once per run.

    SprigCast's own encoder is tried first: it needs no CUDA, so a PC that only streams and records
    without B-frames never loads FFmpeg's CUDA side at all. A PC with no NVIDIA card isn't tried at all.
    """
    global _nvenc_ok
    with _checks:
        if _nvenc_ok is None and no_card_for("h264_nvenc"):
            _nvenc_ok = False
            log.info("NVENC not tried: no NVIDIA card here")
        if _nvenc_ok is None:
            _nvenc_ok = (nvenc_device() == "direct" and direct_nvenc_ok()) or _try_encoder("h264_nvenc")
        return _nvenc_ok


_shared_gpu_ok: dict[str, bool] = {}  # NVENC codec -> whether it runs on the shared CUDA context here
SHARED_CONTEXT_CODECS = ("h264_nvenc", "hevc_nvenc", "av1_nvenc")


def nvenc_hwaccel(codec: str = "h264_nvenc"):
    """Settings that make an NVENC encoder use CUDA's one shared ("primary") context, or None.

    Left to itself, each h264_nvenc encoder creates its own CUDA context, and on Windows each one
    costs about 250 MB of RAM. Recording both canvases plus the replay buffer is four encoders, so
    sharing one context saves most of a gigabyte. The frames are uploaded to the GPU once per encoder
    either way. Checked once per run by encoding a test frame; if that fails (old driver, an FFmpeg
    build without CUDA) every encoder falls back to its own context as before.
    HEVC and AV1 share it too: before, each of them made its own context, so a HEVC recording with a
    source record held two (~810 MB on the user's PC) and CUDA stayed loaded after it ended.
    Set SPRIGCAST_NVENC_OWN_CONTEXT=1 to turn this off.
    """
    if nvenc_device() == "own" or codec not in SHARED_CONTEXT_CODECS:
        return None
    with _checks:
        if codec not in _shared_gpu_ok:
            _shared_gpu_ok[codec] = nvenc_works() and _try_encoder(codec, _make_hwaccel())
    return _make_hwaccel() if _shared_gpu_ok[codec] else None


def nvenc_device() -> str:
    """How NVENC encoders reach the GPU (SPRIGCAST_NVENC_DEVICE):
    "cuda" (default): CUDA's one shared context; "d3d11": a Direct3D 11 device, like OBS, no CUDA at all;
    "own": FFmpeg's default, a CUDA context per encoder. `sprigcast-memcheck --encoders` compares them.
    """
    if os.environ.get("SPRIGCAST_NVENC_OWN_CONTEXT"):
        return "own"
    choice = os.environ.get("SPRIGCAST_NVENC_DEVICE", "direct").strip().lower()
    return choice if choice in ("direct", "cuda", "d3d11", "own") else "direct"


_direct_ok: bool | None = None
_direct_hevc_ok: bool | None = None


def direct_nvenc_ok() -> bool:
    """True when SprigCast's own Direct3D 11 NVENC encoder (output/nvenc_d3d11.py) works here.

    It skips FFmpeg's CUDA context, the bulk of what NVENC costs in RAM (one encoder: ~26 MB instead of
    ~117 MB on the user's RTX card). Used for encoders without B-frames or lookahead (recording and the
    replay buffer by default); everything else stays on FFmpeg. Checked once per run with a test frame.
    SPRIGCAST_NVENC_DEVICE=cuda goes back to FFmpeg for everything.
    """
    global _direct_ok
    with _checks:  # a stream and a recording starting together used to race here: one saw False mid-check
        if _direct_ok is None:
            ok = False
            if sys.platform == "win32" and nvenc_device() == "direct":  # Direct3D: nothing to say elsewhere
                try:
                    from sprigcast.output.nvenc_d3d11 import D3D11Encoder

                    enc = D3D11Encoder(256, 256, 30)
                    try:
                        ok = bool(enc.encode(bytes(256 * 256 * 3 // 2), keyframe=True))
                    finally:
                        enc.close()
                except Exception as exc:  # not Windows, no NVIDIA driver, old driver, sessions in use, ...
                    log.info("direct NVENC unavailable, using FFmpeg's: %s", exc)
            _direct_ok = ok
        return _direct_ok


def direct_hevc_ok() -> bool:
    """True when SprigCast's own NVENC encoder can also make HEVC here (checked once, after H.264).

    FFmpeg's hevc_nvenc needs a CUDA context: on the user's PC a HEVC recording cost ~450 MB over idle
    against ~155 MB for H.264 on our own encoder, and a source record doubled that.
    """
    global _direct_hevc_ok
    if not direct_nvenc_ok():
        return False
    with _checks:
        if _direct_hevc_ok is None:
            ok = False
            try:
                from sprigcast.output.nvenc_d3d11 import D3D11Encoder

                enc = D3D11Encoder(256, 256, 30, codec="hevc")
                try:
                    ok = bool(enc.encode(bytes(256 * 256 * 3 // 2), keyframe=True))
                finally:
                    enc.close()
            except Exception as exc:  # a GPU without HEVC, sessions in use, ...
                log.info("direct NVENC HEVC unavailable, using FFmpeg's: %s", exc)
            _direct_hevc_ok = ok
        return _direct_hevc_ok


MEASURE_S = 5.0  # a 1 s window swings 5,000-9,000 at 6,000 kbps: keyframes every 2 s and bursty network writes


def measured_kbps(st, now: float) -> float:
    """Bytes `st` sent over about the last MEASURE_S seconds, as kbps (keeps its samples on `st`)."""
    samples = st.__dict__.setdefault("_measure_samples", [])
    samples.append((now, st.bytes_out))
    while len(samples) > 2 and now - samples[1][0] >= MEASURE_S:
        samples.pop(0)
    (t0, b0), (t1, b1) = samples[0], samples[-1]
    return 0.0 if t1 <= t0 else (b1 - b0) * 8 / 1000 / (t1 - t0)


class DirectVideo:
    """Video for a Recorder from SprigCast's own NVENC encoder instead of an FFmpeg one.

    FFmpeg still writes the file (or keeps the replay packets): the output stream is copied from a
    template that a tiny probe container reads off the encoder's first keyframe, which gives it the
    size and the SPS/PPS headers. Packets come out in Annex B form; the MKV, MP4 and FLV muxers
    convert those themselves.
    """

    def __init__(self, width: int, height: int, fps: int, bitrate_kbps: int, enc, codec: str = "h264_nvenc",
                 shared: bool = False, device=None):
        import io

        import av

        from sprigcast.output.nvenc_d3d11 import D3D11Encoder

        self.codec = codec
        raw = "hevc" if codec == "hevc_nvenc" else "h264"
        max_kbps, buffer_kbits = rate_limits(codec, enc, bitrate_kbps)
        self.width, self.height = width, height
        self.time_base = Fraction(1, fps)
        self.encoder = D3D11Encoder(
            width, height, fps, enc.preset, bitrate_kbps=bitrate_kbps, rate_control=enc.rate_control,
            max_kbps=max_kbps, buffer_kbits=buffer_kbits, cq_level=enc.cq_level,
            gop_frames=fps * (enc.keyint_sec or 2), tuning=enc.tuning, adaptive_quant=enc.adaptive_quant,
            filler=getattr(enc, "steady_bitrate", True),
            multipass=enc.multipass, codec=raw, shared=shared, device=device,
        )
        # Can also take frames on the card (encode_texture): the OpenGL hand-off's (render/gpu_share.py) or,
        # opened on the native engine's device, the native engine's (render/native_bridge.py CardFrame).
        self.shared = shared or device is not None
        self.device = getattr(device, "value", None)  # the native engine's device it was opened on (a pointer)
        self._enc = enc
        try:
            black = bytes(width * height) + bytes([128]) * (width * height // 2)
            first = self.encoder.encode(black, keyframe=True)  # only read for its headers, never written
            self._probe = av.open(io.BytesIO(first), "r", format=raw)
            self.template = self._probe.streams.video[0]
            if not self.template.codec_context.extradata:
                raise RuntimeError("the encoder's first frame had no parameter-set headers")
        except Exception:
            self.encoder.close()
            raise

    def set_bitrate(self, kbps: int) -> None:
        max_kbps, buffer_kbits = rate_limits(self.codec, self._enc, kbps)
        self.encoder.set_bitrate(kbps, max_kbps, buffer_kbits)

    def encode(self, nv12, pts: int, keyframe: bool) -> list:
        import av

        data, is_key = self.encoder.encode_frame(nv12, keyframe)
        if not data:
            return []
        packet = av.Packet(data)
        packet.pts = packet.dts = pts
        packet.time_base = self.time_base
        packet.is_keyframe = is_key
        return [packet]

    def encode_texture(self, frame, pts: int, keyframe: bool) -> list:
        """Like encode, for a GpuFrame (an NV12 texture on the card): nothing is copied through memory."""
        import av

        data, is_key = self.encoder.encode_texture(frame, keyframe)
        if not data:
            return []
        packet = av.Packet(data)
        packet.pts = packet.dts = pts
        packet.time_base = self.time_base
        packet.is_keyframe = is_key
        return [packet]

    def close(self) -> None:
        self.encoder.close()
        self._probe.close()


def nv12_bytes(vf) -> bytes:
    """An NV12 av.VideoFrame's pixels without row padding (Y rows, then interleaved UV rows)."""
    w, h = vf.width, vf.height
    parts = []
    for plane, rows in ((vf.planes[0], h), (vf.planes[1], h // 2)):
        if plane.line_size == w:
            parts.append(bytes(plane)[: w * rows])
        else:
            arr = np.frombuffer(plane, dtype=np.uint8).reshape(rows, plane.line_size)
            parts.append(arr[:, :w].tobytes())
    return b"".join(parts)


def _make_hwaccel():
    from av.codec.hwaccel import HWAccel

    if nvenc_device() == "d3d11":
        return HWAccel("d3d11va")
    return HWAccel("cuda", options={"primary_ctx": "1"})


def encoder_hwaccel(codec: str):
    """The hwaccel to pass to add_stream() for this codec: NVENC's shared context, or VA-API's graphics device
    (which takes pictures on the card only: PyAV uploads each NV12 picture to it)."""
    if family(codec) == "vaapi":
        return vaapi_hwaccel()
    return nvenc_hwaccel(codec) if codec in SHARED_CONTEXT_CODECS else None


def vaapi_device() -> str | None:
    """Linux: the first graphics render node (/dev/dri/renderD128 on most PCs), or None. SPRIGCAST_VAAPI_DEVICE
    picks another (a PC with two graphics chips)."""
    if not sys.platform.startswith("linux"):
        return None
    wanted = os.environ.get("SPRIGCAST_VAAPI_DEVICE", "").strip()
    if wanted:
        return wanted
    import glob

    nodes = sorted(glob.glob("/dev/dri/renderD*"))
    return nodes[0] if nodes else None


def vaapi_hwaccel():
    """VA-API on Linux (Intel and AMD graphics, as OBS uses there): the encoder's device, or None without one.
    No quiet CPU fallback inside it: SprigCast's own x264 takes over if it fails."""
    device = vaapi_device()
    if device is None:
        return None
    from av.codec.hwaccel import HWAccel

    return HWAccel("vaapi", device=device, allow_software_fallback=False)


def _try_encoder(codec_name: str, hwaccel=None, options: dict[str, str] | None = None) -> bool:
    import av

    if codec_name not in av.codecs_available:
        return False
    if hwaccel is None and family(codec_name) == "vaapi":
        hwaccel = vaapi_hwaccel()
        if hwaccel is None:
            return False  # no graphics device to encode on
    try:
        ctx = av.CodecContext.create(codec_name, "w", hwaccel=hwaccel)
        # A real stream's size for Apple's encoder: an Intel Mac's graphics chip may turn a tiny picture down, and
        # the 2018 MacBook Pro (Intel UHD 630) fell back to x264 for everything (user, 2026-11-29).
        side = (1280, 720) if family(codec_name) == "videotoolbox" else (256, 256)
        ctx.width, ctx.height = side
        ctx.pix_fmt = "yuv420p" if codec_name in PLANAR_ONLY else "nv12"
        ctx.time_base = Fraction(1, 30)
        ctx.framerate = 30
        if options is not None:
            ctx.bit_rate = 2_000_000
            ctx.options = options
        frame = av.VideoFrame.from_ndarray(np.zeros((side[1], side[0], 3), dtype=np.uint8), format="rgb24")
        from sprigcast.core.frames import reformat

        ctx.encode(reformat(frame, format=ctx.pix_fmt))
        ctx.encode(None)
        return True
    except Exception as exc:  # no NVIDIA GPU, old driver, encoder sessions all in use, ...
        log.info("%s unavailable%s: %s", codec_name, " with a shared GPU context" if hwaccel else "", exc)
        return False


# Graphics-card encoders, best first. NVIDIA, then AMD, then Intel, then whatever the system itself offers: Windows'
# Media Foundation (the same chips through the vendor's driver, a little less tunable) or a Mac's VideoToolbox
# (Apple's own encoder; before it, every Mac encoded on the CPU: user 2026-11-29, "carry what OBS uses").
HARDWARE_CODECS = ("h264_nvenc", "h264_amf", "h264_qsv", "h264_mf", "h264_videotoolbox", "h264_vaapi")
CODEC_LABELS = {
    "h264_nvenc": "NVIDIA NVENC (GPU)",
    "h264_amf": "AMD AMF (GPU)",
    "h264_qsv": "Intel Quick Sync (GPU)",
    "h264_mf": "Windows Media Foundation (GPU)",
    "h264_videotoolbox": "Apple VideoToolbox (GPU)",
    "h264_vaapi": "VA-API (GPU)",
    "libx264": "x264 (CPU, no GPU encoder found)",
}
CODEC_SHORT = {"h264_nvenc": "NVENC", "h264_amf": "AMF", "h264_qsv": "Quick Sync", "h264_mf": "Media Foundation",
               "h264_videotoolbox": "VideoToolbox", "h264_vaapi": "VA-API", "libx264": "x264 (CPU)"}
# Every encoder Settings → Stream → Quality can offer, grouped by chip. H.264 works everywhere; HEVC and AV1 make smaller
# files for the same quality and are offered for recordings and clips (most streaming sites want H.264).
ENCODER_FAMILIES = {
    "nvenc": ("h264_nvenc", "hevc_nvenc", "av1_nvenc"),
    "amf": ("h264_amf", "hevc_amf", "av1_amf"),
    "qsv": ("h264_qsv", "hevc_qsv", "av1_qsv"),
    "mf": ("h264_mf",),
    "videotoolbox": ("h264_videotoolbox", "hevc_videotoolbox", "prores_videotoolbox"),
    "vaapi": ("h264_vaapi", "hevc_vaapi"),  # Linux: Intel and AMD graphics through the system's VA-API driver
}
# Recording-only encoders on the CPU, offered after x264 where this FFmpeg has them (user 2026-11-29, "carry what
# OBS uses"): SVT-AV1 makes small AV1 files on any PC without an AV1 graphics card. Heavier than x264.
CPU_RECORDING_CODECS = ("libsvtav1",)
# Encoders that take planar 4:2:0 only, not the NV12 the GPU hands over: each picture is converted first.
PLANAR_ONLY = ("libx264", "libsvtav1")
# Encoders whose files only MKV holds (FFmpeg's MP4 has no ProRes): recorded as MKV whatever was picked.
MKV_ONLY = ("prores_videotoolbox",)
ENCODER_NAMES = {
    "h264_nvenc": "NVIDIA NVENC H.264", "hevc_nvenc": "NVIDIA NVENC HEVC (H.265)", "av1_nvenc": "NVIDIA NVENC AV1",
    "h264_amf": "AMD AMF H.264", "hevc_amf": "AMD AMF HEVC (H.265)", "av1_amf": "AMD AMF AV1",
    "h264_qsv": "Intel Quick Sync H.264", "hevc_qsv": "Intel Quick Sync HEVC (H.265)", "av1_qsv": "Intel Quick Sync AV1",
    "h264_mf": "Windows Media Foundation H.264",
    "h264_videotoolbox": "Apple VideoToolbox H.264", "hevc_videotoolbox": "Apple VideoToolbox HEVC (H.265)",
    "prores_videotoolbox": "Apple ProRes 422 (for editing)",
    "h264_vaapi": "VA-API H.264 (Intel/AMD GPU)", "hevc_vaapi": "VA-API HEVC (H.265)",
    "libx264": "x264 (CPU)",
    "libsvtav1": "SVT-AV1 (CPU, small files, heavy)",
}
X264_PRESET_NAMES = ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow")
X264_TUNES = ("", "film", "animation", "grain", "stillimage", "zerolatency")


def family(codec: str) -> str:
    """"nvenc", "amf", "qsv", "mf", "videotoolbox", "x264" or "svtav1"."""
    if codec.startswith("lib"):
        return codec[3:]
    return codec.rsplit("_", 1)[-1]


def on_cpu(codec: str) -> bool:
    return codec == "libx264" or codec in CPU_RECORDING_CODECS


def container_for(codec: str, container: str) -> str:
    """The container a recording with this encoder is written in: the one picked, but ProRes only in MKV or MOV
    (an MP4 can't hold it)."""
    return "mkv" if codec in MKV_ONLY and container not in ("mkv", "mov") else container


def has_encoder(codec: str) -> bool:
    """This FFmpeg has the encoder (not whether it opens here: encoder_works)."""
    try:
        import av

        return codec in av.codecs_available
    except Exception:  # noqa: BLE001
        return False


def is_h264(codec: str) -> bool:
    return codec.startswith("h264_") or codec == "libx264"


def encoder_choices(streaming: bool) -> list[str]:
    """The encoders to offer: this PC's graphics-card family (all its formats), then x264 on the CPU.

    Streams get H.264 only: every site takes it, and RTMP has no room for the others on most of them.
    """
    found = family(pick_codec())
    codecs = list(ENCODER_FAMILIES.get(found, ()))
    if streaming:
        return [c for c in codecs if is_h264(c) and streams_here(c)] + ["libx264"]
    return codecs + ["libx264"] + [c for c in CPU_RECORDING_CODECS if has_encoder(c)]


def apple_silicon() -> bool:
    import platform

    return sys.platform == "darwin" and platform.machine() == "arm64"


def streams_here(codec: str) -> bool:
    """Whether this encoder may stream. Every one may now (user 2026-12-01: lighter on older Macs): an Intel Mac's
    VideoToolbox has no CBR, so it streams with its bitrate held to the setting over each second (DataRateLimits,
    _videotoolbox_options), which sites take as well. Before, x264 streamed there and kept the CPU busy (the
    user's 2018 MacBook Pro). Kept as one place to say no again."""
    return True


def second_chip_codec() -> str | None:
    """On a laptop with two graphics chips: the built-in one's encoder, for recordings and clips (user 2026-12-22:
    "weaker jobs for integrated while the graphics card take on harder"). The card draws and makes the stream; what is
    only written to disk is encoded on the other chip. None on any other PC, or when that chip can't: the card does
    it all, as before. Only two makers' chips: with two AMD ones, AMF wouldn't say which it uses.
    SPRIGCAST_ONE_CHIP_ENCODES=1 turns it off; an encoder picked in Settings is always kept."""
    from sprigcast import sprigcore

    if sprigcore.HYBRID is None or os.environ.get("SPRIGCAST_ONE_CHIP_ENCODES") or not is_hardware(pick_codec()):
        return None

    def maker(name: str) -> str | None:
        return next((end for end, words in _MAKERS.items() if any(w in name.lower() for w in words)), None)

    card, screen = (maker(name) for name in sprigcore.HYBRID)
    if screen not in ("_qsv", "_amf") or screen == card or draws_only():
        return None
    global _second_said
    codec = "h264" + screen
    if not encoder_works(codec):
        return None
    if not _second_said:
        _second_said = True
        log.info("two graphics chips: recordings and clips are encoded on %s (%s), streams on %s", sprigcore.HYBRID[1],
                 codec_short(codec), sprigcore.HYBRID[0])
    return codec


_second_said = False


def resolve_codec(enc=None, streaming: bool = False) -> str:
    """The encoder a stream or recording uses: the one picked in Settings if it works here, else the best one."""
    wanted = getattr(enc, "encoder", "auto") or "auto"
    if wanted == "auto" or (streaming and not (is_h264(wanted) and streams_here(wanted))):
        picked = pick_codec()
        if not streaming:
            return second_chip_codec() or picked
        return picked if streams_here(picked) else "libx264"
    if wanted in ENCODER_NAMES and encoder_works(wanted):
        return wanted
    log.info("%s isn't available here: using %s", wanted, codec_label(pick_codec()))
    return pick_codec()


_works: dict[str, bool] = {}  # codec -> it opened and encoded a frame (checked once per run)
_plain: set[str] = set()  # codecs that only open without our options: video_options() gives them none
_picked: str | None = None


def is_hardware(codec: str) -> bool:
    return codec in HARDWARE_CODECS


def encoder_works(codec: str) -> bool:
    """True when this encoder opens and encodes a frame here, with the options SprigCast would give it."""
    if codec == "h264_nvenc":
        return nvenc_works()
    if codec not in _works and no_card_for(codec):
        _works[codec] = False
    if codec == "hevc_nvenc" and codec not in _works and nvenc_device() == "direct" and direct_hevc_ok():
        # SprigCast's own encoder makes HEVC here, so FFmpeg's needn't be tried. Trying it froze every
        # picture for ~1.7 s at the first HEVC recording: PyAV opens a codec without letting go of
        # Python's lock, and FFmpeg's NVENC spends that long setting up CUDA (which then stays loaded).
        _works[codec] = True
    if codec not in _works:
        from sprigcast.core.scene import EncoderSettings

        if on_cpu(codec) or codec.startswith(("hevc_nvenc", "av1_nvenc")):
            _works[codec] = _try_encoder(codec)
        elif _try_encoder(codec, options=video_options(codec, EncoderSettings(b_frames=0), 2000)):
            _works[codec] = True
        elif _try_encoder(codec, options=BASE_OPTIONS.get(codec, {})):
            log.info("%s only opens without SprigCast's options: using its defaults", codec)
            _plain.add(codec)
            _works[codec] = True
        else:
            _works[codec] = False
    return _works[codec]


def pick_codec() -> str:
    """The encoder to use on this PC: the first graphics-card encoder that works, else x264 on the CPU.

    SPRIGCAST_ENCODER=libx264 (or any name above) puts that one first, for testing or a misbehaving driver.
    """
    global _picked
    if not nvenc_works() and _picked == "h264_nvenc":
        _picked = None
    if _picked is None:
        forced = os.environ.get("SPRIGCAST_ENCODER", "").strip()
        order = ([forced] if forced in CODEC_LABELS else []) + ([] if draws_only() else list(HARDWARE_CODECS))
        _picked = next((c for c in order if encoder_works(c)), "libx264")
        log.info("video encoder: %s", codec_label(_picked))
    return _picked


_draws_only: bool | None = None


def draws_only() -> bool:
    """Older AMD built-in graphics (Radeon R2-R7, HD xxxxG/D): its encoder isn't tried, x264 encodes and the chip
    only draws. The chip shares the PC's memory: the AMF check held the whole app 45 s at start on a tester's R2
    while it drew, and the AMF stream showed viewers nothing until x264 took over (2026-11-22). Read once."""
    global _draws_only
    if _draws_only is None:
        try:
            from sprigcast.app import lowend

            _draws_only = bool(lowend.older_amd_gpu(lowend.gpu_names()))
        except Exception:
            _draws_only = False
    return _draws_only


def codec_label(codec: str) -> str:
    if codec == "libx264" and _picked is not None and not streams_here(_picked):
        return "x264 (CPU, streams on this Mac)"  # an Intel Mac: Apple's encoder records only (streams_here)
    if codec == "libx264" and _picked not in (None, "libx264"):
        return "x264 (CPU, picked in Settings)"  # a graphics-card encoder was found here (tester, 2026-11-22)
    if codec == "libx264" and _draws_only:
        return "x264 (CPU, the built-in graphics only draws)"
    return CODEC_LABELS.get(codec) or ENCODER_NAMES.get(codec, codec)


def codec_short(codec: str) -> str:
    if codec in CODEC_SHORT:
        return CODEC_SHORT[codec]
    fam = {"nvenc": "NVENC", "amf": "AMF", "qsv": "Quick Sync", "videotoolbox": "VideoToolbox",
           "vaapi": "VA-API"}.get(family(codec), codec)
    fmt = "HEVC" if codec.startswith("hevc") else "AV1" if codec.startswith("av1") else ""
    return f"{fam} {fmt}".strip()


def shrink_to(width: int, height: int, short_side: int | None) -> tuple[int, int] | None:
    """The size with the short side at `short_side`, same shape, even numbers; None when no smaller."""
    short = min(width, height)
    if not short_side or short <= short_side:
        return None
    scale = short_side / short
    return max(2, round(width * scale / 2) * 2), max(2, round(height * scale / 2) * 2)


def recording_path(folder: Path, canvas_id: str, when: datetime, container: str) -> Path:
    """`SprigCast 2026-11-10 19-30-05 horizontal.mkv` (pattern from Settings → Recording → File names), with a counter
    if that name is taken."""
    from sprigcast.output import naming

    return naming.unique(folder, naming.recording_name(canvas_id, when), container)


X264_PRESETS = {"p1": "ultrafast", "p2": "superfast", "p3": "veryfast", "p4": "veryfast", "p5": "veryfast",
                "p6": "faster", "p7": "fast"}  # CPU encoding: keep it light, games need the CPU too
LOOKAHEAD_FRAMES = 16
# x264 on the CPU keeps pictures in memory for every frame it looks ahead. A PC with four CPU threads or fewer (the
# 4 GB all-in-ones) looks at most X264_LIGHT_LOOKAHEAD frames ahead (720p medium: 184 -> 84 MB). The thread count
# stays x264's own: giving it one ("threads") made one canvas's recording come out 15 frames short next to the
# replay buffer (tests/test_packet_writer.py on a 4-thread machine, 2026-11-19), so it is not set until that is
# understood.
X264_LIGHT_CPUS = 4
X264_LIGHT_LOOKAHEAD = 10  # veryfast's own; the slower presets look 20-60 frames ahead
X264_NO_LOOKAHEAD = ("ultrafast", "superfast")  # these presets look at none: left alone


def x264_light(cpus: int | None = None) -> bool:
    return max(1, cpus or os.cpu_count() or 1) <= X264_LIGHT_CPUS
AMF_QUALITY = {"p1": "speed", "p2": "speed", "p3": "speed", "p4": "balanced", "p5": "balanced",
               "p6": "quality", "p7": "quality"}
QSV_PRESETS = {"p1": "veryfast", "p2": "veryfast", "p3": "faster", "p4": "fast", "p5": "medium",
               "p6": "slow", "p7": "slower"}
# What a codec needs whatever the settings: Media Foundation must use the chip, never its software encoder.
BASE_OPTIONS = {"h264_mf": {"hw_encoding": "1"}}


def _amf_options(enc, k: int) -> dict[str, str]:
    opts = {"usage": "lowlatency" if enc.tuning in ("ll", "ull") else "transcoding",
            "quality": AMF_QUALITY.get(enc.preset, "balanced"),
            "profile": "constrained_baseline" if enc.profile == "baseline" else enc.profile,
            "vbaq": "1" if enc.adaptive_quant else "0"}
    if enc.rate_control == "cqp":
        opts.update(rc="cqp", qp_i=str(enc.cq_level), qp_p=str(enc.cq_level))
    elif enc.rate_control == "cbr":
        # filler_data: a still scene still sends the bitrate; enforce_hrd: no bursts over it (as OBS does)
        opts.update(rc="cbr", maxrate=f"{k}k", bufsize=f"{k}k", enforce_hrd="1",
                    filler_data="1" if getattr(enc, "steady_bitrate", True) else "0")
    else:
        opts.update(rc="vbr_peak", maxrate=f"{int(k * 1.5)}k", bufsize=f"{k * 2}k")
    return opts


def _qsv_options(enc, k: int) -> dict[str, str]:
    opts = {"preset": QSV_PRESETS.get(enc.preset, "medium"), "profile": enc.profile,
            "look_ahead": "1" if enc.lookahead else "0"}
    if enc.tuning in ("ll", "ull"):
        opts["async_depth"] = "1"  # hand each frame back as soon as it's done
    if enc.rate_control == "cqp":
        opts["global_quality"] = str(enc.cq_level)  # Quick Sync's quality-based mode
    elif enc.rate_control == "cbr":
        opts.update(maxrate=f"{k}k", bufsize=f"{k}k")  # max rate equal to the bitrate selects CBR
    else:
        opts.update(maxrate=f"{int(k * 1.5)}k", bufsize=f"{k * 2}k")
    return opts


def _mf_options(enc, k: int) -> dict[str, str]:
    opts = dict(BASE_OPTIONS["h264_mf"])
    if enc.rate_control == "cqp":
        opts.update(rate_control="quality", quality=str(max(1, min(100, 100 - 2 * enc.cq_level))))
    elif enc.rate_control == "cbr":
        opts.update(rate_control="cbr", scenario="live_streaming")
    else:
        opts.update(rate_control="u_vbr")
    return opts


# SVT-AV1's speed for each Quality step (0 slowest, 13 fastest): real time at 1080p60 needs about 10 on a 6-core
# CPU, so even "Best" stays fast.
SVTAV1_PRESETS = {"p1": "13", "p2": "12", "p3": "12", "p4": "11", "p5": "10", "p6": "9", "p7": "8"}


# VA-API's speed for each Quality step (its "quality": 1 best and slowest; drivers read it their own way).
VAAPI_QUALITY = {"p1": "7", "p2": "6", "p3": "5", "p4": "4", "p5": "4", "p6": "2", "p7": "1"}


def _vaapi_options(codec: str, enc, k: int) -> dict[str, str]:
    """Linux VA-API: CBR for streams (max rate = the bitrate), VBR or constant quality for the rest."""
    opts = {"quality": VAAPI_QUALITY.get(enc.preset, "4")}
    if codec == "h264_vaapi":
        opts["profile"] = {"baseline": "constrained_baseline", "main": "main"}.get(enc.profile, "high")
    if enc.rate_control == "cqp":
        opts.update(rc_mode="CQP", qp=str(enc.cq_level))
    elif enc.rate_control == "cbr":
        opts.update(rc_mode="CBR", maxrate=f"{k}k", bufsize=f"{k}k")
    else:
        opts.update(rc_mode="VBR", maxrate=f"{int(k * 1.5)}k", bufsize=f"{k * 2}k")
    return opts


def _svtav1_options(enc) -> dict[str, str]:
    """CPU AV1 for recordings: the bitrate from the Quality row (FFmpeg asks SVT-AV1 for VBR), or a constant
    quality for CQP. One picture at a time, nothing waits on later ones (keeps memory down)."""
    opts = {"preset": SVTAV1_PRESETS.get(enc.preset, "10"), "svtav1-params": "lp=0:fast-decode=1"}
    if enc.rate_control == "cqp":
        opts["crf"] = str(max(1, min(63, int(enc.cq_level) + 8)))  # AV1's scale runs higher than H.264's
    return opts


def _videotoolbox_options(codec: str, enc, k: int) -> dict[str, str]:
    """Apple's encoder: on the graphics chip only (no quiet CPU fallback inside it: SprigCast's own x264 takes over
    if it fails), each frame handed back as soon as it's done. CBR needs Apple Silicon; an Intel Mac gets the
    bitrate as a ceiling over each second instead (streams_here)."""
    if codec == "prores_videotoolbox":
        return {"profile": "standard", "allow_sw": "0"}  # ProRes 422: a fixed quality, no bitrate to set
    opts = {"realtime": "1", "allow_sw": "0", "prio_speed": "1" if enc.preset in ("p1", "p2", "p3") else "0"}
    if codec == "h264_videotoolbox":
        opts["profile"] = enc.profile if enc.profile in ("baseline", "main", "high") else "high"
    if enc.rate_control == "cbr" and apple_silicon():
        opts["constant_bit_rate"] = "1"
    elif enc.rate_control == "cbr":  # an Intel Mac: never over the bitrate in any one second (streams_here)
        opts.update(maxrate=f"{k}k", bufsize=f"{k}k")
    elif enc.rate_control != "cqp":
        opts.update(maxrate=f"{int(k * 1.5)}k", bufsize=f"{k * 2}k")
    return opts


def rate_limits(codec: str, enc, bitrate_kbps: int) -> tuple[int, int]:
    """(max rate, buffer size) in kbps that video_options() sets for this bitrate; (0, 0) when none."""
    k = bitrate_kbps
    if enc.rate_control == "cbr":
        return k, k
    if enc.rate_control == "vbr" and family(codec) in ("nvenc", "amf", "qsv", "videotoolbox", "vaapi"):
        return int(k * 1.5), k * 2
    return 0, 0


def next_rate(codec: str, enc, applied: tuple[int, int, int], want_kbps: int) -> tuple[int, int, int] | None:
    """The (bitrate, max rate, buffer) in kbps to give the encoder before its next picture, or None for no change.

    FFmpeg hands x264 the max rate before the bitrate, so stepping down both at once had x264 see a max below
    the old average for a moment ("max bitrate less than average bitrate, assuming CBR" on every auto-pilot step
    down, Mikedog151 2026-11-24). Going down, the bitrate goes first with the old limits, and the limits follow
    on the next picture. `applied` is what the encoder has now."""
    peak, buffer = rate_limits(codec, enc, want_kbps)
    k, old_peak, old_buffer = applied
    if want_kbps != k:
        if want_kbps < k and peak and old_peak:
            return want_kbps, max(peak, old_peak), max(buffer, old_buffer)
        return want_kbps, peak, buffer
    if (peak, buffer) != (old_peak, old_buffer) and peak:
        return k, peak, buffer
    return None


def video_options(codec: str, enc, bitrate_kbps: int, hrd: bool = True) -> dict[str, str]:
    """FFmpeg encoder options for Settings › Going Live › Destinations → Quality's choices (core.scene.EncoderSettings).

    hrd=False leaves out x264's strict CBR signalling, which would stop the bitrate changing mid-stream.
    """
    k = bitrate_kbps
    if family(codec) == "nvenc":
        opts = {"preset": enc.preset, "tune": enc.tuning, "multipass": enc.multipass,
                "spatial-aq": "1" if enc.adaptive_quant else "0"}
        if codec == "h264_nvenc":
            opts["profile"] = enc.profile
        elif codec == "hevc_nvenc":
            opts["profile"] = "main"
        if enc.rate_control == "cqp":
            opts.update(rc="constqp", qp=str(enc.cq_level))
        elif enc.rate_control == "cbr":
            # cbr_padding: filler data, so a still scene still sends the bitrate (see nvenc_d3d11.FILLER_BIT)
            opts.update(rc="cbr", maxrate=f"{k}k", bufsize=f"{k}k")
            if getattr(enc, "steady_bitrate", True):
                opts["cbr_padding"] = "1"
        else:
            opts.update(rc="vbr", maxrate=f"{int(k * 1.5)}k", bufsize=f"{k * 2}k")
        if enc.lookahead:
            opts["rc-lookahead"] = str(LOOKAHEAD_FRAMES)
        elif not getattr(enc, "b_frames", 2):
            # Without B-frames or lookahead NVENC never needs to hold frames back: take each packet as soon
            # as it's done and keep two input surfaces instead of FFmpeg's default pool. Measured on an
            # RTX card: 26 MB less for two 1080p60 encoders, no extra dropped frames.
            opts.update(delay="0", surfaces="2")
            if os.environ.get("SPRIGCAST_NVENC_AHEAD") == "1":
                # A trial: each packet is taken once the next picture is in, so the thread never waits for the card
                # (one picture later, about 7 MB more). The writer's "a picture took" log line says what it saves.
                opts.update(delay="1", surfaces="3")
        return opts
    if codec in _plain:
        return dict(BASE_OPTIONS.get(codec, {}))
    if family(codec) == "amf":
        opts = _amf_options(enc, k)
        if codec != "h264_amf":
            opts.pop("profile", None)  # HEVC and AV1 have their own profiles: leave them to the driver
        return opts
    if family(codec) == "qsv":
        opts = _qsv_options(enc, k)
        if codec != "h264_qsv":
            opts.pop("profile", None)
        return opts
    if codec == "h264_mf":
        return _mf_options(enc, k)
    if family(codec) == "videotoolbox":
        return _videotoolbox_options(codec, enc, k)
    if family(codec) == "vaapi":
        return _vaapi_options(codec, enc, k)
    if codec == "libsvtav1":
        return _svtav1_options(enc)
    preset = getattr(enc, "x264_preset", "") or X264_PRESETS.get(enc.preset, "veryfast")
    opts = {"preset": preset if preset in X264_PRESET_NAMES else "veryfast", "profile": enc.profile}
    tune = getattr(enc, "x264_tune", "")
    if tune in X264_TUNES and tune:
        opts["tune"] = tune
    elif enc.tuning in ("ll", "ull"):
        opts["tune"] = "zerolatency"
    if enc.rate_control == "cqp":
        opts["crf"] = str(enc.cq_level)
    elif enc.rate_control == "cbr":
        opts.update({"maxrate": f"{k}k", "bufsize": f"{k}k"})
        if hrd and getattr(enc, "steady_bitrate", True):
            opts["nal-hrd"] = "cbr"
    if not enc.adaptive_quant:
        opts["aq-mode"] = "0"
    if x264_light() and opts["preset"] not in X264_NO_LOOKAHEAD and opts.get("tune") != "zerolatency":
        opts["rc-lookahead"] = str(X264_LIGHT_LOOKAHEAD)  # (zerolatency looks at none either)
    return opts


def _stir_render() -> None:
    from sprigcast.render import engine

    engine.stir()


EMPTY_BYTES = 4096  # under this a recording holds its header and no picture (875 bytes on the sim PC, row 119)
UNFINISHED = "recording/unfinished"  # recordings being written: one left here was cut by a crash or power cut
_unfinished_lock = threading.Lock()


def note_unfinished(path: Path, writing: bool, settings=None) -> None:
    """Remember a recording while it is written, and forget it once it closes."""
    from PySide6.QtCore import QSettings

    with _unfinished_lock:
        settings = settings if settings is not None else QSettings()
        paths = [str(p) for p in (settings.value(UNFINISHED) or []) if str(p) != str(path)]
        if writing:
            paths.append(str(path))
        settings.setValue(UNFINISHED, paths)
        if writing:  # on disk now: a hard kill seconds later must still find it (cloud sim, build 28, row 119)
            settings.sync()


def drop_if_empty(path: Path, why: str) -> bool:
    """Remove a recording that holds only its header: there is nothing in it to watch, and the file can't be
    opened (sim PC, build 25, row 119). Anything larger is left as it is."""
    try:
        if not path.is_file() or path.stat().st_size >= EMPTY_BYTES or _has_a_frame(path):
            return False
        path.unlink()
    except OSError as exc:
        log.info("recording: couldn't tidy an empty file (%s): %s", path.suffix or "no type", exc)
        return False
    log.info("recording: removed a file with no picture in it (%s)", why)
    return True


def _has_a_frame(path: Path) -> bool:
    """Whether a small file still holds a picture (a hard kill a moment in left a 3.5 KB file that plays: kept)."""
    try:
        import av

        with av.open(str(path)) as container:
            for _packet in container.demux(video=0):
                if _packet.size:
                    return True
    except Exception:  # noqa: BLE001 (can't be opened: only its header, or not even that)
        return False
    return False


def tidy_unfinished(settings=None) -> int:
    """At start: recordings a crash, a hard kill or a power cut left behind. One cut before its first frame
    holds only its header and can't be opened, so it is removed; one with pictures in it is kept. Returns how
    many were removed."""
    from PySide6.QtCore import QSettings

    settings = settings if settings is not None else QSettings()
    with _unfinished_lock:
        left = [Path(str(p)) for p in (settings.value(UNFINISHED) or [])]
        settings.remove(UNFINISHED)
    if left:
        log.info("recording: %d recording(s) were cut short the last time SprigCast ran", len(left))
    return sum(drop_if_empty(path, "cut short before its first frame") for path in left)


class Recorder:
    """Encodes frames handed to push_frame() and audio handed to push_audio() into one file."""

    def __init__(
        self,
        path: Path,
        width: int,
        height: int,
        fps: int,
        bitrate_kbps: int,
        codec: str,
        start_time: float,
        container: str = "mkv",
        out_size: tuple[int, int] | None = None,
        encoder=None,
        tracks: tuple[str, ...] = ("stream",),
    ):
        self.encoder = encoder or self.default_encoder()
        self.tracks = tuple(tracks) or ("stream",)  # the mixer's named tracks, one audio track each in the file
        self._extra_audio: list = []  # audio streams for tracks[1:]
        self.track_titles = dict(TRACK_TITLES)  # each audio track's name in the file (set before start())
        self.name_tracks = len(self.tracks) > 1  # one track is named too when set (a Leaf Record file's sound)
        self.path = path
        self.width, self.height, self.fps = width, height, fps  # canvas size; fps of the output
        self.out_width, self.out_height = out_size or (width, height)  # encoded size (scaled if different)
        self.bitrate_kbps = bitrate_kbps
        self.codec = codec
        self.container_kind = container_for(codec, container)
        self.start_time = start_time  # perf_counter() value that becomes timestamp 0
        self.frames = 0  # frames written
        self.dropped = 0  # frames the encoder could not keep up with
        self.peak_queue = 0  # most frames ever waiting at once (each one is a full frame in RAM)
        self.eased = 0  # frames left out on purpose while easing off (not drops)
        self.eased_seconds = 0.0  # time spent eased off, in all
        self._full_since: float | None = None  # when the queue went over EASE_FULL
        self._easing_since: float | None = None  # when easing started; None when not easing
        self._clear_since: float | None = None  # when the queue went back under EASE_CLEAR while easing
        self.skipped_opening = 0  # frames let go while the encoder was still opening (not drops)
        self._opening = False  # True from start() until the encoder is open
        self._opened = threading.Event()
        self.error: str | None = None
        self.bytes_out = 0  # bytes muxed so far, for the bitrate readout
        self.mux_seconds = 0.0  # time spent handing packets to the file or network
        self.encode_seconds = 0.0  # time spent converting and encoding video frames
        self.longest_stall = 0.0  # longest single wait to hand a packet to the file or network
        self.started_at = time.monotonic()
        self._video: queue.Queue = queue.Queue(VIDEO_QUEUE)
        self._audio: queue.Queue = queue.Queue(AUDIO_QUEUE)
        self._stop = threading.Event()
        self._last_pts = -1
        self._last_queued = -1
        self._samples = 0
        self._force_key = False  # make the next video frame a keyframe (set on the encoder thread)
        self._direct: DirectVideo | None = None  # SprigCast's own NVENC encoder, when used (see _open)
        self._thread = threading.Thread(target=self._run, name=f"sprigcast-{path.stem}", daemon=True)

    # Called from other threads ---------------------------------------------------

    opening_queue = OPENING_QUEUE  # tests feed frames faster than real time and raise this

    def start(self) -> None:
        from sprigcast.core.memory_map import around_encoder

        around_encoder(self._thread.name.removeprefix("sprigcast-"))
        self._opening = True
        self._thread.start()

    def wait_open(self, timeout: float = 10.0) -> bool:
        """Wait until the encoder is open (or failed to open). For tests and tools."""
        return self._opened.wait(timeout)

    def _slot(self, frame) -> int:
        """The output frame number this render belongs to.

        floor(x + 0.25) rather than round(): at half the render rate (30 from 60) it keeps every
        other frame evenly instead of alternating, and still tolerates a tick arriving a little late.
        """
        return math.floor((frame.time - self.start_time) * self.fps + 0.25)

    def _assign_pts(self, frame) -> int | None:
        """The output frame number for this render, or None when it isn't needed (call once per render).

        Renders are numbered one after another while they arrive roughly on time. Going by the clock
        alone left a hole now and then: a tick a millisecond late could land just past a slot boundary
        and skip a number (2-3% of frames in the user's recordings). Only a render that's really late
        (most of a frame) leaves a gap and puts the numbering back on the clock, so the video stays in
        step with the audio. A render well before its slot (the spare ones when a 60 fps canvas feeds
        a 30 fps output, or renders from before the start) is skipped.
        """
        x = (frame.time - self.start_time) * self.fps
        expected = self._last_queued + 1
        if x < expected - 0.4:
            return None
        if self._last_queued < 0:
            # The first frame sets the phase: later ticks sit near whole numbers. Rounding up from
            # x.5-x.6 put the next tick more than 0.4 early, so it was skipped as a spare render.
            pts = max(0, math.floor(x + 0.3))
        else:
            pts = expected if x < expected + 0.9 else round(x)
        self._last_queued = pts
        return pts

    paused_since: float | None = None  # perf_counter() when paused; frames and sound are left out until resume()

    def pause(self) -> None:
        if self.paused_since is None:
            self.paused_since = time.perf_counter()
        self._sound_pause(True)

    def resume(self) -> None:
        """Carry on in the same file, as if the pause never happened: picture times move up by the pause
        (sound is stamped by how much was written, so it carries on by itself)."""
        if self.paused_since is not None:
            self.start_time += time.perf_counter() - self.paused_since
            self.paused_since = None
        self._sound_pause(False)

    # Sound straight from the engine's mixer into the engine's writer (docs/native-engine.md "Sound into the
    # writers"): the mixer's thread asks sound_writer() once its blocks could go there, switches its tap over
    # and says so with sound_from_engine(); the writer's thread writes what was queued here before, then lets
    # the tap's blocks through (_writer_audio). From then on no sound of this output passes through Python.
    _sound_tap = None  # (the engine's mixer, its tap) feeding the writer
    _sound_held = False  # the tap waits for what is still queued here

    def sound_writer(self):
        """The engine's writer the mixer may feed itself, or None (not open yet, PyAV records, or switched off)."""
        writer = self.writer
        if writer is None or self._opening or self._stop.is_set() or self.error is not None \
                or type(self).push_audio is not Recorder.push_audio or os.environ.get("SPRIGCAST_NO_NATIVE_SOUND"):
            return None
        return writer

    def sound_from_engine(self, mixer, tap: int) -> None:
        self._sound_tap = (mixer, tap)
        self._sound_held = True
        if self.paused_since is not None or self._stop.is_set():
            self._sound_pause(True)

    def _sound_pause(self, paused: bool) -> None:
        _stir_render()  # frames linked by the engine: unlinked or linked again on the render thread's next tick
        fed = self._sound_tap
        if fed is not None:
            try:
                fed[0].tap_pause(fed[1], paused)
            except Exception as exc:  # noqa: BLE001 - the tap or the mixer is gone: nothing more comes from it
                log.debug("%s: the mixer's tap is gone: %s", self.path.stem, exc)

    def push_frame(self, frame) -> None:
        """frame has .data (RGBA bytes, top row first) and .time (perf_counter when rendered).

        Renders that fall in an output frame slot already taken (a 60 fps canvas feeding a 30 fps
        output) are skipped here, before the queue, so they neither take queue space nor count as drops.
        """
        if self.error is not None or self._stop.is_set() or self.paused_since is not None or self._frames_closed \
                or self.linked:
            return
        self.fed += 1
        before = self._last_queued
        pts = self._assign_pts(frame)
        if pts is None:
            return
        last, self._last_frame = getattr(self, "_last_frame", None), frame
        if last is not None and before >= 0 and 1 < pts - before <= max(1, self.fps // 2) \
                and not self._opening and getattr(self, "_easing_since", None) is None:
            # The canvas ran late and missed ticks. As OBS does with its lagged frames, the last picture fills
            # the missed slots, so viewers and the file get a steady frame rate (the heavy run on 2026-11-17
            # sent about 54 of 60 a second). Longer than half a second, or with the encoder's queue half full: left
            # as a gap, as before.
            for missing in range(before + 1, pts):
                if self._video.qsize() >= VIDEO_QUEUE // 2:
                    self.gaps += pts - missing  # left as a gap: counted, so the file's missing frames add up
                    break  # the encoder is busy: a repeat must never push out a real frame
                try:
                    self._video.put_nowait((missing, last))
                    self.repeated += 1
                except queue.Full:
                    self.gaps += pts - missing
                    break
        elif last is not None and before >= 0 and max(1, self.fps // 2) < pts - before <= FILL_LONG_S * self.fps \
                and not self._opening and getattr(self, "_easing_since", None) is None:
            # Whatever the queue holds (after a stall the engine hands over its waiting frames at once, and the PC's
            # stuck-frame retest left a 2.22 s hole that way): the encoder stops filling when real frames wait.
            # A long hole (crash run 3 on 2026-11-17: a stuck frame left 3.02 s missing from the file and the
            # stream). One queue item fills it: this picture for every slot up to its own. Not the picture before:
            # after an engine rebuild that one's texture may be on a device that's gone.
            try:
                self._video.put_nowait((range(before + 1, pts + 1), frame))
                self.repeated += pts - before - 1
                self.peak_queue = max(self.peak_queue, self._video.qsize())
                return
            except queue.Full:
                pass
        if self._opening:
            # The encoder is still opening (up to half a second for a GPU encoder): keep only the
            # newest couple of frames instead of filling the queue (~45 MB at 1080p) and then
            # dropping what no longer fits. These never count as drops: nothing was running yet.
            while self._video.qsize() >= self.opening_queue:
                try:
                    self._video.get_nowait()
                    self.skipped_opening += 1
                except queue.Empty:
                    break
        elif self.eases and self.fps >= EASE_MIN_FPS and self._ease(frame.time) and pts % 2:
            self.eased += 1  # easing off: every other frame only, the encoder catches up
            return
        try:
            self._video.put_nowait((pts, frame))
            self.peak_queue = max(self.peak_queue, self._video.qsize())
        except queue.Full:
            if self._counts_drops():
                self.dropped += 1

    repeated = 0  # missed ticks filled with the picture before (see push_frame)
    gaps = 0  # missed ticks left empty because the encoder was busy (see push_frame)
    eases = True  # recordings and clips ease off when the encoder falls behind; streams have their own steering

    def _ease(self, now: float) -> bool:
        """Whether to encode only every other frame now, from how full the encoder's queue is."""
        fill = self._video.qsize() / VIDEO_QUEUE
        if self._easing_since is None:
            if fill < EASE_FULL:
                self._full_since = None
                return False
            if self._full_since is None:
                self._full_since = now
            if now - self._full_since < EASE_AFTER_S:
                return False
            self._easing_since, self._clear_since = now, None
            log.info("%s: encoder behind (%d of %d frames waiting), easing to %d fps", self.path.stem,
                     self._video.qsize(), VIDEO_QUEUE, self.fps // 2)
            return True
        if fill > EASE_CLEAR:
            self._clear_since = None
            return True
        if self._clear_since is None:
            self._clear_since = now
        if now - self._clear_since < EASE_CLEAR_S:
            return True
        spent = now - self._easing_since
        self.eased_seconds += spent
        self._easing_since = self._full_since = None
        log.info("%s: recording eased to %d fps for %.0f s, back to %d fps", self.path.stem, self.fps // 2,
                 spent, self.fps)
        return False

    def _counts_drops(self) -> bool:
        return True

    fed = 0  # frames handed to push_frame while running (check_flow tells "none arrive" from "none are kept")
    stalls = 0  # times check_flow found the feed stopped
    _flow: tuple | None = None  # (when, frames written, frames fed, repeats) at the last change check_flow saw
    _stalled_since: float | None = None
    _stall_said = 0.0  # when check_flow last said this stall
    _stall_counted = 0  # frames of this stall already counted as dropped while it went on
    _writer_held = 0  # pictures the engine's writer held at its last count (_writer_numbers)

    def check_flow(self, now: float) -> str | None:
        """Call about once a second (time.monotonic()). Says, once, when no frame has been written for
        FLOW_STALL_S while running, and why: "no frames arrive" (the feed: the caller reattaches it), "frames
        arrive but none are kept" (their times: the numbering is put back on the clock here) or "the encoder
        is stuck" (with where). Said again every FLOW_REPEAT_S while it lasts. Past FILL_LONG_S (longer than
        push_frame fills) the missing frames count as dropped as it goes on, so a summary taken mid-stall is
        true; when frames flow again the rest of the hole is settled.

        The native heavy run (2026-11-17) streamed nothing for 77 s with the canvas at 60 fps and 0 dropped:
        the loss was silent, and nothing put it right. A crash run the same day froze a stream for good after one
        "no frames arrive" and still said 0 dropped: it was said once and counted only on recovery."""
        if self.error is not None or self._stop.is_set() or self.paused_since is not None or self._opening:
            self._flow, self._stalled_since = None, None
            return None
        mark = (self.frames, self.fed, self.repeated)
        if self._flow is None or mark[0] != self._flow[1]:
            if self._stalled_since is not None:
                gap = now - self._stalled_since
                filled = mark[2] - self._flow[3]  # repeats queued to fill the hole (not all written yet)
                lost = max(0, round(gap * self.fps) - (mark[0] - self._flow[1]) - filled)
                if self._counts_drops():
                    self.dropped += max(0, lost - self._stall_counted)
                log.warning("%s: frames are written again after %.1f s; %d filled with the picture that ended it, "
                            "%d counted as dropped", self.path.name, gap, filled, max(lost, self._stall_counted))
            self._flow, self._stalled_since, self._stall_counted = (now, *mark), None, 0
            return None
        if self._stalled_since is not None:
            gap = now - self._stalled_since
            if gap > FILL_LONG_S:  # too long for push_frame to fill: these are gone, count them now
                lost = round(gap * self.fps)
                if self._counts_drops() and lost > self._stall_counted:
                    self.dropped += lost - self._stall_counted
                self._stall_counted = max(self._stall_counted, lost)
            if now - self._stall_said < FLOW_REPEAT_S:
                return None
            self._stall_said = now
            return f"{self._stall_reason(mark)} (still, after {gap:.0f} s)"
        if now - self._flow[0] < FLOW_STALL_S:
            return None
        self._stalled_since, self._stall_said, self._stall_counted = self._flow[0], now, 0
        self.stalls += 1
        return self._stall_reason(mark)

    def _stall_reason(self, mark: tuple) -> str:
        if self._video.qsize() == 0:
            if mark[1] == self._flow[2]:
                return "no frames arrive"
            held = self._writer_held
            if self.writer is not None and held > 0:
                # The engine's writer holds them: its encoder is behind (Mike's E2-7110, 2026-12-16, CPU 100% while
                # Settings opened: three 4 s holes read "none are kept" and the numbering was put back for nothing).
                return f"the encoder is behind ({held} frames waiting in the engine's writer)"
            self._flow = (*self._flow[:2], mark[1], *self._flow[3:])  # fed since: a repeat tells afresh
            self._last_queued = math.floor((time.perf_counter() - self.start_time) * self.fps) - 1
            return "frames arrive but none are kept (their numbering is back on the clock now)"
        from sprigcast.core import pacing

        stack = pacing.thread_stacks().get(self._thread.ident or -1)  # (never the thread's frame: see there)
        where = pacing._told(stack, 4) if stack else "unknown"
        return f"the encoder is stuck ({self._video.qsize()} frames waiting; at {where})"

    def frames_lost(self, count: int) -> None:
        """The native engine finished `count` frames for this output that weren't taken in time (render
        thread late): they count as dropped, as the recording is that much shorter. The native simple run
        (2026-11-17) logged "0 frames dropped" for files ~370 frames short."""
        if count > 0 and self.error is None and not self._stop.is_set() and self.paused_since is None \
                and not self._opening and self._counts_drops():
            self.dropped += count

    _sound_from: int | None = None  # samples: where this encoder's first sound goes (sound_begins_now)

    def sound_begins_now(self) -> None:
        """Call just before the mixer first hands this encoder sound when its picture has been running without: sound
        is stamped by how much was written, so it would sit at the picture's start, early by all that time (clips
        from Enhanced Broadcasting's picture had it 0.8 s early on the PC, 2026-12-29)."""
        if self._samples == 0 and self._audio.empty() and self._sound_tap is None:
            now = self.paused_since if self.paused_since is not None else time.perf_counter()
            self._sound_from = max(0, round((now - self.start_time) * SAMPLE_RATE))

    def push_audio(self, block) -> None:
        """block is float32 of shape (n, 2) at 48 kHz, or a tuple of them, one per track in self.tracks."""
        if self.error is not None or self._stop.is_set() or self.paused_since is not None:
            return
        try:
            self._audio.put_nowait(block)
        except queue.Full:
            pass

    def stop(self, timeout: float = 15.0) -> None:
        """Finish the file. Waits for frames already queued to be encoded."""
        self._stop.set()
        self._sound_pause(True)  # as push_audio: no sound after the stop
        self._thread.join(timeout)

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def stats(self) -> dict:
        """Numbers for the stats panel."""
        total = self.frames + self.dropped
        running = max(1e-6, time.monotonic() - self.started_at)
        return {
            "frames": self.frames,
            "dropped": self.dropped,
            "dropped_pct": 100 * self.dropped / total if total else 0.0,
            "eased": self.eased,
            "encode_ms": 1000 * self.encode_seconds / max(1, self.frames),
            "budget_ms": 1000 / self.fps,
            "network_pct": 100 * self.mux_seconds / running,
            "longest_stall_s": self.longest_stall,
            "megabytes": self.bytes_out / 1e6,
            "backlog_s": getattr(self, "backlog_seconds", lambda: 0.0)(),
            "size": f"{self.out_width}×{self.out_height}",
            "fps": self.fps,
        }

    def measure_kbps(self) -> float:
        """Output bitrate over about the last few seconds (call it about once a second)."""
        return measured_kbps(self, time.monotonic())

    # Recorder thread ---------------------------------------------------------------

    def _open_container(self):
        import av

        self.path.parent.mkdir(parents=True, exist_ok=True)
        # An MP4 in fragments survives a crash (see PacketFile); naming.finish_mp4() makes it plain afterwards.
        # Every packet goes to the file as it is written, in MKV and FLV too: a recording of a still picture
        # had 0 bytes on disk after 45 s (FFmpeg held it all in memory), so a crash or power cut left an empty
        # file (sim PC, 2026-11-28). Windows still gathers the small writes before they reach the disk.
        options = muxing_options(self.container_kind)
        return av.open(str(self.path), "w", format=CONTAINERS[self.container_kind], options=options)

    @staticmethod
    def default_encoder():
        from sprigcast.core.scene import EncoderSettings

        return EncoderSettings(rate_control="vbr")

    def _video_options(self) -> dict[str, str]:
        return video_options(self.codec, self.encoder, self.bitrate_kbps)

    allow_direct = True  # SprigCast's own NVENC where the settings allow it (see uses_direct)

    def uses_direct(self) -> bool:
        """Whether this recorder's video goes through SprigCast's own NVENC encoder (see DirectVideo)."""
        enc = self.encoder
        if not self.allow_direct or enc.b_frames or enc.lookahead:
            return False
        if self.codec == "h264_nvenc":
            return direct_nvenc_ok()
        return self.codec == "hevc_nvenc" and direct_hevc_ok()

    _picture_said = False

    def _picture_options(self) -> dict[str, str]:
        """The encoder's options, said in the log the first time (output/picture_log.py)."""
        opts = self._video_options()
        self._say_picture(opts)
        return opts

    def _say_picture(self, opts: dict[str, str]) -> None:
        """Once per output: what size it sends from which canvas, on how many bits a pixel, with which encoder
        options, and what OBS's defaults would keep that these leave out (Mikedog151, 2026-12-16: "not crystal
        clear compared to OBS")."""
        if self._picture_said:
            return
        self._picture_said = True
        try:
            from sprigcast.output.picture_log import encoder_line

            label = getattr(self, "label", None) or getattr(self, "name", None) or getattr(self.path, "stem", "")
            log.info(encoder_line(
                str(label), self.codec, dict(opts or {}), (self.width, self.height),
                (self.out_width, self.out_height), self.fps, self.bitrate_kbps,
                max(0, min(4, self.encoder.b_frames)), self.encoder.keyint_sec or 2, self.encoder.rate_control,
                getattr(self, "downscale", "")))
        except Exception as exc:  # noqa: BLE001 - a log line never stops an output
            log.debug("picture line: %s", exc)

    def _open(self):
        from av.video.reformatter import VideoReformatter

        container = self._open_container()
        self._reformatter = VideoReformatter()
        if self.uses_direct():
            from sprigcast.render import gpu_share

            # With the native engine drawing, the encoder opens on its device and takes its frames there.
            device = gpu_share.native_device() if self.gpu_size is not None else None
            shared = device is not None or (gpu_share.usable() and self.gpu_size is not None)
            try:
                try:
                    self._direct = DirectVideo(self.out_width, self.out_height, self.fps, self.bitrate_kbps,
                                               self.encoder, self.codec, shared=shared and device is None,
                                               device=device)
                    log.info("%s: SprigCast's own NVENC%s", self.path.stem,
                             ", frames on the graphics card" + (" (native engine)" if device is not None else "")
                             if shared else "")
                except Exception as exc:
                    if not shared:
                        raise
                    if device is not None:
                        gpu_share.native_give_up(f"NVENC on the native engine's device: {exc}")
                    else:
                        gpu_share.give_up(f"NVENC on the shared device: {exc}")
                    self._direct = DirectVideo(self.out_width, self.out_height, self.fps, self.bitrate_kbps,
                                               self.encoder, self.codec)
            except Exception as exc:  # fall back to FFmpeg's encoder for this recording
                log.warning("direct NVENC failed to start (%s); using FFmpeg's", exc)
                self._direct = None
        if self._direct is not None:
            video = container.add_stream_from_template(self._direct.template)
            self._force_key = True  # the file starts with a keyframe
            return container, video, self._add_audio(container)
        video = container.add_stream(self.codec, rate=self.fps, hwaccel=encoder_hwaccel(self.codec))
        video.width, video.height = self.out_width, self.out_height
        # NV12 is what the GPU hands over (render/compositor.py read_nv12); x264 takes it too. SVT-AV1 takes
        # planar 4:2:0 only: each picture is converted in _encode_video.
        video.pix_fmt = "yuv420p" if self.codec == "libsvtav1" else "nv12"
        video.bit_rate = self.bitrate_kbps * 1000
        ctx = video.codec_context
        ctx.time_base = Fraction(1, self.fps)
        ctx.gop_size = self.fps * (self.encoder.keyint_sec or 2)  # 2 s is what streaming sites expect
        ctx.max_b_frames = max(0, min(4, self.encoder.b_frames))
        # Tag the colours so players read them as HD video (BT.709, limited range).
        ctx.colorspace, ctx.color_primaries, ctx.color_trc, ctx.color_range = 1, 1, 1, 1
        video.options = self._video_options()
        self._say_picture(dict(video.options))
        return container, video, self._add_audio(container)

    def _add_audio(self, container):
        """An AAC stream per named track; returns the first (the others are in self._extra_audio)."""
        streams = []
        for track in self.tracks:
            audio = container.add_stream("aac", rate=SAMPLE_RATE)
            audio.layout = "stereo"
            audio.bit_rate = self.encoder.audio_kbps * 1000
            if getattr(self, "name_tracks", len(self.tracks) > 1):
                audio.metadata["title"] = self.track_titles.get(track, track.title())
            streams.append(audio)
        self._extra_audio = streams[1:]
        return streams[0]

    file_kept = True  # a recording the person keeps; a stream and the replay buffer write elsewhere

    def _run(self) -> None:
        keep = self.file_kept and isinstance(self.path, Path)
        if keep:
            note_unfinished(self.path, True)
        try:
            self._session()
            if keep:  # stopped before any picture reached the disk (a full drive, row 119): nothing to keep
                drop_if_empty(self.path, "stopped before its first frame reached the disk")
        except Exception as exc:
            log.exception("recording %s failed", self.path)
            self.error = str(exc) or exc.__class__.__name__
            if keep:
                drop_if_empty(self.path, "the recording failed before its first frame")
        finally:
            if keep:
                note_unfinished(self.path, False)

    def _session(self) -> None:
        """Open the output, encode until stop() is called, then flush and close. Raises on failure."""
        from sprigcast.core.pacing import ABOVE_NORMAL, raise_thread_priority

        # Above the app's other threads (below the render thread): on a PC busy with a game and other
        # streaming apps the encoder was starved for whole bursts and frames dropped.
        raise_thread_priority(ABOVE_NORMAL)
        if self.uses_writer() and self._writer_session():
            return
        container, finished = None, False
        self._frames_closed = False  # a stream reconnecting runs a new session in the same recorder
        try:
            self._opening = True
            try:
                container, video, audio = self._open()
            finally:
                self._opening = False
                self._opened.set()
            while True:
                stopping = self._stop.is_set()
                self._write_audio(container, audio)
                try:
                    pts, frame = self._video.get(timeout=0.05)
                except queue.Empty:
                    if stopping:
                        break
                    continue
                if isinstance(pts, range):  # a hole filled with one picture (push_frame)
                    self._fill(container, video, audio, frame, pts)
                else:
                    self._write_video(container, video, frame, pts)
            self._write_audio(container, audio)
            if self._direct is None:  # SprigCast's own encoder holds nothing back (no B-frames)
                self._mux(container, video.encode(None))
            self._mux(container, audio.encode(None))
            for extra in self._extra_audio:
                self._mux(container, extra.encode(None))
            finished = True
        finally:
            self._let_go_of_frames()
            if self._direct is not None:
                self._direct.close()  # kept as it is: reports read which encoder ran
            if container is not None and self._before_close(container):
                try:
                    container.close()
                except Exception as exc:
                    if finished:
                        raise  # the file's ending could not be written (disk full, drive removed)
                    log.warning("closing %s failed: %s", self.path, exc)

    # The engine's own writer (native/core/src/writer.cpp) ----------------------------------------------------

    allow_writer = True  # outputs that write somewhere of their own (a stream, a replay buffer) turn it off
    packets_mode = False  # the writer only encodes: its packets come back here (_writer_after, output/replay.py)
    writer = None  # the sprigcore.Writer this recording goes through, while it does

    def uses_writer(self) -> bool:
        """Encode, mux and write on the engine's own thread (sprigcore.Writer) instead of through PyAV here: with
        the native engine (SPRIGCAST_ENGINE=native), for a file whose video isn't SprigCast's own NVENC (that one
        takes frames on the card). Encoding then never holds Python's lock: x264, AMF and Quick Sync recordings
        stop competing with the window and the render thread for it."""
        if not self.allow_writer or os.environ.get("SPRIGCAST_NO_WRITER"):
            return False
        if self.packets_mode and os.environ.get("SPRIGCAST_NO_PACKET_WRITER"):
            return False
        from sprigcast import sprigcore

        if not sprigcore.use_native_media():
            return False
        # SprigCast's own NVENC: through the writer too, with FFmpeg's NVENC taking the native engine's frames on
        # the card (_card_device), unless SPRIGCAST_NO_CARD_WRITER keeps it in Python (DirectVideo).
        return not self.uses_direct() or (self.gpu_size is not None and not os.environ.get("SPRIGCAST_NO_CARD_WRITER"))

    def _card_device(self):
        """For SprigCast's own NVENC through the writer: the native engine's device (a c_void_p with a reference
        of the caller's) for the writer's encoder, which then takes the engine's frames there. None: no NVENC of
        SprigCast's own here, or no device to share (the engine can't share frames, or is rebuilding)."""
        from sprigcast.render import gpu_share

        if not self.uses_direct():
            # NVENC with B-frames or look-ahead (Twitch Enhanced Broadcasting's qualities): FFmpeg's NVENC opened
            # with no device makes a CUDA context of its own, about 250 MB each (the PC, 2026-11-21: +490 MB as
            # Twitch's two encoders started). On a Direct3D device it needs none. Its frames still come from
            # memory and the writer copies them up: look-ahead holds more frames than the engine's pool of
            # textures has. SPRIGCAST_NO_CARD_UPLOAD=1: as before.
            if not self.codec.endswith("_nvenc") or self.gpu_size is None or self._no_card_upload or \
                    os.environ.get("SPRIGCAST_NO_CARD_UPLOAD"):
                return None
            device, self._device_held = gpu_share.encoder_device()
            if device is not None:
                self.card_upload = True
                self._card_lost = True  # never the engine's textures: memory frames, copied up by the writer
            return device
        return gpu_share.native_device()

    # the writer's encoder is on the engine's device, or the one Twitch's encoders share, and takes frames from memory
    card_upload = False  # (_card_device)
    _device_held = None  # keeps that shared one while this encoder runs (gpu_share.encoder_device)
    _no_card_upload = False  # that encoder couldn't start there: opened with no device, as before

    def _writer_session(self) -> bool:
        """_through_writer(), letting go of the device Twitch's encoders share at its end."""
        try:
            return self._through_writer()
        finally:
            self._device_held = None

    def _through_writer(self) -> bool:
        """The whole recording through the engine's writer. False when the writer couldn't start (before any
        frame was taken): the caller records through PyAV instead. Raises when it fails later."""
        from sprigcast import sprigcore

        packets = self.packets_mode
        if packets:
            target = self._streams_file()
            muxing = None
        else:
            target = str(self.path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            muxing = muxing_options(self.container_kind)  # as in _open_container: nothing waits in memory
        named = getattr(self, "name_tracks", len(self.tracks) > 1)
        titles = [self.track_titles.get(t, t.title()) for t in self.tracks] if named else None
        device = self._card_device()
        if self.uses_direct() and device is None:
            return False  # recorded through PyAV with SprigCast's own NVENC, as before
        self._opening = True
        while True:
            writer = None
            try:
                writer = sprigcore.Writer(
                    target, self.codec, self.out_width, self.out_height, fps=self.fps,
                    video_kbps=self.bitrate_kbps, keyframe_frames=self.fps * (self.encoder.keyint_sec or 2),
                    video_options=self._picture_options(), audio_tracks=len(self.tracks),
                    audio_kbps=self.encoder.audio_kbps, container=CONTAINERS[self.container_kind],
                    queue_frames=WRITER_QUEUE, container_options=muxing, track_titles=titles,
                    b_frames=max(0, min(4, self.encoder.b_frames)), device=device.value if device else None,
                    packets=packets)
                stats = self._writer_opened(writer)
                why = stats.error_text if stats.state_name == "failed" else ""
            except Exception as exc:  # noqa: BLE001 - PyAV records it instead
                why = str(exc) or type(exc).__name__
            finally:
                if device:
                    sprigcore.com_release(device.value)  # the writer holds a reference of its own
            if not (why and self.card_upload):
                break
            # Its encoder wouldn't start on the engine's device: once more with a device of its own, as before.
            log.warning("%s: the encoder couldn't start on %s graphics device (%s); it starts on its own",
                        self.path.stem, "the encoders'" if self._device_held else "the engine's", why)
            self._device_held = None
            self.card_upload, self._no_card_upload, self._card_lost, device = False, True, False, None
            if writer is not None:
                writer.close()
        if why:
            log.warning("%s: the engine's writer couldn't start (%s); recording through PyAV", self.path.stem, why)
            self.writer = None
            if writer is not None:
                writer.close()
            return False
        from sprigcast.output import cc608

        cc608.attach(writer)  # Live captions' closed captions go into the video (CEA-608), when it's on
        log.info("%s: written by the engine (%s, %dx%d at %d fps%s)", self.path.stem, self.codec, self.out_width,
                 self.out_height, self.fps, ", encoder on the encoders' own graphics device" if self.card_upload and self._device_held
                 else ", encoder on the engine's graphics device" if self.card_upload
                 else ", frames on the graphics card" if writer.on_card else "")
        self._opening = False
        self._opened.set()
        # Packets come back while it runs: taken often, so a stream sends them without a wait of its own.
        idle = 0.01 if packets else 0.05
        try:
            while True:
                stopping = self._stop.is_set()
                self._writer_before(writer)
                self._writer_audio(writer)
                try:
                    pts, frame = self._video.get(timeout=idle)
                except queue.Empty:
                    self._writer_numbers(writer)
                    self._writer_after(writer)
                    if stopping:
                        break
                    continue
                self._writer_video(writer, frame, pts if isinstance(pts, range) else range(pts, pts + 1))
                self._writer_numbers(writer)
                self._writer_after(writer)
            self._writer_audio(writer)
            if packets and not self._wants_last_packets():
                # Nobody takes them (a stream that ended): finishing would only encode its last frames for nothing.
                # Mike's E2-7110 (2026-12-16) spent 30 s at 100% CPU on that and logged "the file wasn't finished".
                log.info("%s: nothing takes its last packets; its encoder stops without finishing", self.path.stem)
                return True
            writer.finish()
            deadline = time.monotonic() + WRITER_FINISH_S
            while not writer.wait(0.05 if packets else WRITER_FINISH_S):
                self._writer_after(writer)  # its last packets: taken while it finishes, or it waits on them
                if time.monotonic() > deadline:
                    raise RuntimeError(f"the file wasn't finished within {WRITER_FINISH_S:.0f} s")
            self._writer_after(writer)
            stats = self._writer_numbers(writer)
            if stats.state_name == "failed":
                raise RuntimeError(stats.error_text or "the engine's writer failed")
        finally:
            self._let_go_of_frames()
            self.writer = None
            writer.close()
            if packets:
                self._writer_closed()
        return True

    def _streams_file(self) -> str:
        """Packets mode: where the writer puts its streams' file (codec headers, read by _writer_after)."""
        import tempfile

        fd, path = tempfile.mkstemp(prefix="sprigcast-streams-", suffix=".nut")
        os.close(fd)
        return path

    def _writer_before(self, writer) -> None:
        """Each turn of the writer loop, before its frames: a keyframe asked for goes to the writer."""
        if self._force_key:
            self._force_key = False
            writer.keyframe()

    def _wants_last_packets(self) -> bool:
        """Packets mode, at stop: whether anything still takes the packets the writer would finish with."""
        return True

    def _writer_after(self, writer) -> None:
        """Hook, each turn of the writer loop: packets mode takes the encoded packets here (output/replay.py)."""

    def _writer_closed(self) -> None:
        """Hook: packets mode, once the writer is gone (its packets all taken)."""

    linked = False  # the native engine hands this recording's frames to its writer itself (link_writer)

    def link_writer(self):
        """The writer the native engine may hand this recording's frames to itself, on its own thread, right now
        (render/native_bridge.py link_taps): no Python at all per frame. None while that can't be: no writer
        (PyAV records, or a stream or replay buffer), still opening, paused, stopping, failed, or (to start a
        link) frames of Python's still waiting to be written, which would come after the engine's."""
        writer = self.writer
        if writer is None or self._opening or self.error is not None or self._stop.is_set() \
                or self.paused_since is not None or self._frames_closed or os.environ.get("SPRIGCAST_NO_LINK"):
            return None
        if not self.linked and not self._video.empty():
            return None
        return writer

    def link_numbers(self) -> tuple[float, int, int, float]:
        """What the engine numbers this recording's frames by: (start in perf_counter seconds, frames a second,
        the last frame number queued, how long a hole it fills)."""
        return self.start_time, self.fps, self._last_queued, FILL_LONG_S

    _card_lost = False  # an encoder on the card through the writer, whose frames now come from memory

    _card_off = False  # its frames stay in memory for good (shared with another output, or the card refused them)
    _card_back_at = 0.0  # when to put its encoder back on the card, 0: nothing to do (_card_again)
    _card_moving = 0.0  # since when it's on its way there
    _card_tries = 0
    _card_left = 0  # Writer.left_card() last seen

    def card_lost(self, why: str, back: bool = False) -> None:
        """The native engine can't hand this recording's writer its frames on the card any more (render thread):
        from now on they come from memory, and the writer copies them up to its encoder's card. back: only until the
        engine has a graphics device again (_card_again)."""
        if back:
            self._card_back_at, self._card_moving = time.monotonic() + CARD_BACK_S, 0.0
        else:
            self._card_off = True
        if not self._card_lost:
            self._card_lost = True
            _stir_render()
            log.warning("%s: frames on the card stopped (%s); they come from memory now", self.path.stem, why)

    def _card_again(self, writer, stats) -> None:
        """The engine let go of the graphics device this encoder was on (a fault, or it was started again) and the
        encoder went on without it. A few seconds later it opens again on the device the engine has now, beside the
        one in use, and takes the engine's frames there as before. Left as it was, every picture went through memory
        until the file ended, and each encoder kept about 50 MB of the card of its own (Dew's fault run on 0.7 test
        build 12, 2026-12-30: +205 MB). SPRIGCAST_NO_CARD_BACK=1: never."""
        now = time.monotonic()
        left = getattr(writer, "left_card", int)()
        if left > self._card_left:
            self._card_left = left
            if self.card_upload or self._device_held is not None:  # its frames come from memory anyway
                self._card_back_at, self._card_moving = now + CARD_BACK_S, 0.0
            else:
                self.card_lost("the engine let go of its graphics device", back=True)
        if self._card_moving:
            if stats.on_card:
                self._card_moving = self._card_back_at = 0.0
                if self._device_held is None and not self.card_upload and not self._card_off:
                    self._card_lost = False
                    _stir_render()
                    log.info("%s: takes the engine's frames on the card again", self.path.stem)
            elif now - self._card_moving > CARD_MOVE_S:  # it didn't open there: the log says why
                self._card_moving = self._card_back_at = 0.0
            return
        if not self._card_back_at or now < self._card_back_at:
            return
        if self._card_tries >= CARD_BACK_MOST or os.environ.get("SPRIGCAST_NO_CARD_BACK"):
            self._card_back_at = 0.0
            return
        from sprigcast.render import gpu_share

        beside = self.card_upload or self._device_held is not None
        device, held = gpu_share.encoder_device() if beside else (gpu_share.native_device(), None)
        if device is None:  # the engine isn't back yet
            self._card_back_at = now + 1.0
            return
        try:
            moving = writer.to_card(device.value)
        except Exception as exc:  # noqa: BLE001 - the recording goes on as it is
            log.warning("%s: its encoder stays off the engine's graphics device (%s)", self.path.stem, exc)
            moving = False
        finally:
            gpu_share._release(device)
        self._card_tries += 1
        self._card_back_at, self._card_moving = 0.0, now if moving else 0.0
        if moving:
            self._device_held = held

    def leave_engines_device(self) -> bool:
        """Twitch Enhanced Broadcasting starts beside this encoder: it goes on on the device Twitch's encoders have
        (gpu_share.encoder_device), in the same file with the same settings, its frames from memory from then on.
        Two of them on the engine's own beside Twitch's four drew 16% of frames late (PC, RTX 5060 Ti, 2026-12-30).
        False when it stays where it is. SPRIGCAST_RECORDING_STAYS=1: always."""
        from sprigcast.render import gpu_share

        writer = self.writer
        if writer is None or self._opening or not getattr(writer, "on_card", False) or self._device_held is not None \
                or self.error is not None or self._stop.is_set() or os.environ.get("SPRIGCAST_RECORDING_STAYS"):
            return False
        device, held = gpu_share.encoder_device()
        try:
            if device is None or held is None or not writer.move_device(device.value):
                return False
        except Exception as exc:  # noqa: BLE001 - the recording goes on as it is
            log.warning("%s: its encoder stays on the engine's graphics device (%s)", self.path.stem, exc)
            return False
        finally:
            if device is not None:
                gpu_share._release(device)
        self._device_held = held
        if not self._card_lost:  # the engine's textures are another device's: frames from memory (card_lost)
            self._card_lost = True
            _stir_render()
        log.info("%s: its encoder goes on on the encoders' own graphics device, beside Twitch's", self.path.stem)
        return True

    def unlinked(self, last_pts: int) -> None:
        """The engine stopped handing frames over (render thread): Python's frames go on after ``last_pts``."""
        self.linked = False
        self._last_queued = max(self._last_queued, last_pts)
        self._last_pts = max(self._last_pts, last_pts)
        self._last_frame = None  # a picture from before the link: never used to fill a hole after it

    def _writer_opened(self, writer):
        """Wait for the writer's encoder and file to open (frames meanwhile keep only the newest few)."""
        self.writer = writer
        deadline = time.monotonic() + WRITER_OPEN_S
        while True:
            stats = writer.stats()
            if stats.state_name != "opening" or time.monotonic() > deadline or self._stop.is_set():
                return stats
            time.sleep(0.01)

    def _writer_video(self, writer, frame, slots: range) -> None:
        """One picture for these output frames (more than one: a hole filled with it)."""
        from sprigcast import sprigcore

        began = time.perf_counter()
        nv12 = self._writer_picture(frame)
        if nv12 is None:
            if self._counts_drops():
                self.dropped += len(slots)
            return
        for slot in slots:
            if slot <= self._last_pts:
                continue  # rendered before the start, or a second tick in the same output frame slot
            self._last_pts = slot
            # The writer's queue full: wait for room here, so this recorder's own queue fills up and eases off or
            # drops as it does with PyAV, instead of the writer dropping frames already taken.
            deadline = time.perf_counter() + WRITER_ROOM_S
            while writer.stats().queued >= WRITER_QUEUE and time.perf_counter() < deadline:
                time.sleep(0.002)
            code = writer.video(nv12, slot)
            if code == sprigcore.WRITER_REFUSED:
                raise RuntimeError(writer.stats().error_text or "the engine's writer stopped")
        self.encode_seconds += time.perf_counter() - began

    def _writer_picture(self, frame):
        """The NV12 bytes the writer takes, at the output's size; None for a frame it can't take."""
        fmt = getattr(frame, "fmt", "rgba")
        if fmt == "nv12" and (frame.width, frame.height) == (self.out_width, self.out_height):
            return frame.data
        if fmt != "rgba":
            return None  # a frame on the card: this recording doesn't take them (wants_gpu_frames)
        import av
        from av.video.reformatter import ColorRange, Colorspace

        rgba = np.frombuffer(frame.data, dtype=np.uint8).reshape(self.height, self.width, 4)
        vf = av.VideoFrame.from_ndarray(rgba, format="rgba")
        if getattr(self, "_reformatter", None) is None:
            from av.video.reformatter import VideoReformatter

            self._reformatter = VideoReformatter()
        vf = self._reformatter.reformat(vf, width=self.out_width, height=self.out_height, interpolation="BICUBIC",
                                        format="nv12", dst_colorspace=Colorspace.ITU709,
                                        dst_color_range=ColorRange.MPEG, threads=2)
        return nv12_bytes(vf)

    def _writer_audio(self, writer) -> None:
        held = self._sound_held  # (read first: every block Python took before the switch is queued by now)
        self._writer_queued_audio(writer)
        if held:
            self._sound_held = False
            mixer, tap = self._sound_tap
            try:
                mixer.tap_go(tap)
            except Exception as exc:  # noqa: BLE001 - the tap went meanwhile (the output is being taken down)
                log.debug("%s: the mixer's sound wasn't let through: %s", self.path.stem, exc)

    def _writer_queued_audio(self, writer) -> None:
        begins, self._sound_from = self._sound_from, None
        if begins and writer.sound_from(begins):
            self._samples = begins
        for _ in range(self._audio.qsize()):  # only what is queued now, so sound can never starve pictures
            try:
                block = self._audio.get_nowait()
            except queue.Empty:
                return
            blocks = block if isinstance(block, tuple) else (block,) * len(self.tracks)
            for track, one in enumerate(blocks[:len(self.tracks)]):
                writer.audio(one, track)
            self._samples += blocks[0].shape[0]

    def _writer_numbers(self, writer):
        """The writer's own counts become this recorder's: frames written, dropped, bytes, time writing."""
        stats = writer.stats()
        self.frames = int(stats.frames_written)
        taken, repeats = int(stats.frames_in), int(stats.frames_repeated)
        if self.linked:  # the engine feeds it: the flow check (check_flow) sees frames arrive
            self.fed += max(0, taken - getattr(self, "_writer_in", 0))
        self.repeated += max(0, repeats - getattr(self, "_writer_repeats", 0))
        self._writer_in, self._writer_repeats = taken, repeats
        lost = int(stats.frames_dropped) - getattr(self, "_writer_dropped", 0)
        if lost > 0:
            self._writer_dropped = int(stats.frames_dropped)
            if self._counts_drops():
                self.dropped += lost
        self.bytes_out = int(stats.bytes)
        self.encode_seconds = float(getattr(stats, "encode_seconds", 0.0))  # the engine encodes: its own timing
        if not self.packets_mode:  # in packets mode, writing them out is timed here (ReplayBuffer._take)
            self.mux_seconds = float(stats.write_seconds)
            self.longest_stall = float(stats.longest_write)
        self._writer_held = int(stats.queued)
        self.peak_queue = max(self.peak_queue, self._writer_held + self._video.qsize())
        if stats.state_name == "failed":
            raise RuntimeError(stats.error_text or "the engine's writer failed")
        if getattr(writer, "on_card", False):
            self._card_again(writer, stats)
        if getattr(writer, "on_card", False) and not getattr(stats, "on_card", 1) and not self._card_lost:
            # Its encoder on the card failed (a driver reset) and goes on from memory: frames come from memory.
            self.card_lost("its encoder on the graphics card failed and went on from memory")
        if getattr(stats, "recoveries", 0) and not getattr(self, "_recovery_said", False):
            self._recovery_said = True
            log.warning("%s: the video encoder failed once and started again; the file goes on", self.path.stem)
        return stats

    def _fill(self, container, video, audio, frame, slots: range) -> None:
        """Writes a hole's picture for each of its slots, then the picture's own slot. Stops filling when the real
        frames waiting meanwhile nearly fill the queue (a fill must never cost one): the rest stays a gap and
        counts as dropped. The PC's stuck-frame retest (2026-11-17) dropped 164 stream frames behind a fill."""
        for n, slot in enumerate(slots[:-1]):
            if self._video.qsize() >= VIDEO_QUEUE - 3:  # nearly full: the next real frame would be dropped
                left = len(slots) - 1 - n
                self.repeated -= left
                self.fill_cut += left
                if self._counts_drops():
                    self.dropped += left
                break
            self._write_video(container, video, frame, slot)
            self._write_audio(container, audio)
        self._write_video(container, video, frame, slots[-1])

    fill_cut = 0  # hole slots left unfilled because real frames were waiting (counted as dropped)
    _frames_closed = False  # the encoder has finished: frames pushed now are ignored
    _gpu_failed = False  # a frame on the card failed to encode: frames come through memory from then on

    def wants_gpu_frames(self) -> bool:
        """Asked by the render thread each tick: hand this output its frames on the card (render/gpu_share.py)?
        Only once SprigCast's NVENC is open on the shared device, and never after one failed."""
        writer = self.writer
        if writer is not None and getattr(writer, "on_card", False):
            # The engine hands them to the writer itself (native_bridge link_taps): only once it's open and
            # Python's own frames are written, so none of them comes here.
            return (not self._card_lost and not self._opening and not self._frames_closed and self.error is None
                    and not self._stop.is_set() and (self.linked or self._video.empty()))
        direct = self._direct
        return (direct is not None and direct.shared and not self._gpu_failed and not self._opening
                and not self._frames_closed
                and self.error is None and not self._stop.is_set())

    def _let_go_of_frames(self) -> None:
        """Drop the frames still queued (and the one kept for repeats): frames on the card hold a texture each
        until they're let go, and a finished recorder can stay around a while for its numbers."""
        self._frames_closed = True
        self._last_frame = None
        while True:
            try:
                self._video.get_nowait()
            except queue.Empty:
                break

    def _before_close(self, container) -> bool:
        """Hook for subclasses that write from another thread. Return False to skip closing."""
        return True

    def _mux(self, container, packets) -> None:
        for packet in packets:
            began = time.perf_counter()
            container.mux(packet)
            waited = time.perf_counter() - began
            self.mux_seconds += waited
            self.longest_stall = max(self.longest_stall, waited)
            self.bytes_out += packet.size

    @property
    def gpu_size(self) -> tuple[int, int] | None:
        """The size to ask the engine for NV12 frames at (converted and scaled on the GPU); None = RGBA."""
        if os.environ.get("SPRIGCAST_CPU_CONVERT"):
            return None  # escape hatch: convert on the CPU as before, in case a driver gets NV12 wrong
        w, h = self.out_width, self.out_height
        return (w, h) if w % 2 == 0 and h % 2 == 0 else None

    def _nv12_frame(self, frame):
        """An av.VideoFrame from the GPU's NV12 bytes, copying row by row only if the planes are padded."""
        import av

        w, h = frame.width, frame.height
        vf = av.VideoFrame(w, h, "nv12")
        y_size = w * h
        data = memoryview(frame.data)  # slices of a memoryview don't copy
        for plane, data, rows in ((vf.planes[0], data[:y_size], h), (vf.planes[1], data[y_size:], h // 2)):
            if plane.line_size == w:
                plane.update(data)
            else:
                padded = np.zeros((rows, plane.line_size), dtype=np.uint8)
                padded[:, :w] = np.frombuffer(data, dtype=np.uint8).reshape(rows, w)
                plane.update(padded.tobytes())
        return vf

    def _write_video(self, container, stream, frame, pts: int | None = None) -> None:
        import av
        from av.video.reformatter import ColorRange, Colorspace

        if pts is None:
            pts = self._slot(frame)
        if pts <= self._last_pts:
            return  # rendered before the start, or a second tick in the same output frame slot
        self._last_pts = pts
        began, muxed = time.perf_counter(), self.mux_seconds
        if getattr(frame, "fmt", "rgba") == "gpu":
            if self._encode_on_card(container, stream, frame, pts):
                self.frames += 1
                self.encode_seconds += (time.perf_counter() - began) - (self.mux_seconds - muxed)
            return
        if getattr(frame, "fmt", "rgba") == "nv12" and (frame.width, frame.height) == (self.out_width, self.out_height):
            if self._direct is not None:  # straight from the GPU readback into the encoder's buffer
                self._mux(container, self._encode_direct(stream, frame.data, pts))
                self.frames += 1
                self.encode_seconds += (time.perf_counter() - began) - (self.mux_seconds - muxed)
                return
            vf = self._nv12_frame(frame)  # already converted and scaled on the GPU: nothing to do here
            vf.pts = pts
            self._mux(container, self._encode_video(stream, vf))
            self.frames += 1
            self.encode_seconds += (time.perf_counter() - began) - (self.mux_seconds - muxed)
            return
        vf = av.VideoFrame(self.width, self.height, "rgba")
        if vf.planes[0].line_size == self.width * 4:
            vf.planes[0].update(frame.data)  # one memcpy: about 3x faster than going through NumPy at 1080p
        else:
            rgba = np.frombuffer(frame.data, dtype=np.uint8).reshape(self.height, self.width, 4)
            vf = av.VideoFrame.from_ndarray(rgba, format="rgba")
        vf = self._reformatter.reformat(
            vf,
            width=self.out_width,
            height=self.out_height,
            interpolation="BICUBIC",
            format="nv12",  # not stream.pix_fmt: with a shared GPU context that reads "cuda" once open
            dst_colorspace=Colorspace.ITU709,
            dst_color_range=ColorRange.MPEG,
            threads=2,  # FFmpeg's default is a pool as big as the CPU, per encoder
        )
        vf.pts = pts
        self._mux(container, self._encode_video(stream, vf))
        self.frames += 1
        # Time spent converting and encoding this frame, not counting waiting on the file or network.
        self.encode_seconds += (time.perf_counter() - began) - (self.mux_seconds - muxed)

    def _encode_on_card(self, container, stream, frame, pts: int) -> bool:
        """Encode a GpuFrame. False (the frame is lost, counted as dropped) when it can't be: the next frames
        come through memory instead (wants_gpu_frames turns False)."""
        direct = self._direct
        if direct is None or not direct.shared or self._gpu_failed or \
                (frame.width, frame.height) != (self.out_width, self.out_height):
            if self._counts_drops():
                self.dropped += 1
            return False
        key, self._force_key = self._force_key, False
        try:
            packets = direct.encode_texture(frame, pts, key)
        except Exception as exc:  # noqa: BLE001 (the driver refused the texture: back to the read-back path)
            from sprigcast.render import gpu_share

            native = str(getattr(frame, "key", ("",))[0]) == "native"
            if native and self._reopen_on_native_device(str(exc)):
                try:  # the same frame again, on the encoder opened on the engine's new device
                    packets = self._direct.encode_texture(frame, pts, True)
                except Exception as again:  # noqa: BLE001
                    exc = again
                else:
                    for packet in packets:
                        packet.stream = stream
                    self._mux(container, packets)
                    return True
            self._gpu_failed, self._force_key = True, True
            if native:  # this recording only: the engine may have
                log.warning("NVENC couldn't take the native engine's frame on the card (%s); this output's "
                            "frames go through memory", str(exc))  # rebuilt its device since the encoder opened
            else:
                gpu_share.give_up(f"NVENC couldn't take a frame on the card: {exc}")
            if self._counts_drops():
                self.dropped += 1
            return False
        for packet in packets:
            packet.stream = stream
        self._mux(container, packets)
        return True

    def _reopen_on_native_device(self, why) -> bool:
        """The native engine rebuilt its device (a lost graphics card, the crash gate): this output's NVENC,
        opened on the old one, can't take the new device's frames. Opened again on the new device, the output
        goes on taking frames on the card. Before, all four outputs of the PC crash run (2026-11-17) went
        through memory for good: CPU 13% -> 30%, a minute at 20 fps. False when there is no new device or
        it can't open there."""
        from sprigcast.render import gpu_share

        old = self._direct
        device = gpu_share.native_device()
        if old is None or device is None or device.value == getattr(old, "device", None):
            return False
        try:
            new = DirectVideo(self.out_width, self.out_height, self.fps, self.bitrate_kbps, self.encoder,
                              self.codec, device=device)
        except Exception as exc:  # noqa: BLE001
            log.warning("%s: NVENC couldn't open again on the native engine's new device (%s)", self.path.stem, exc)
            return False
        self._direct = new
        try:
            old.close()
        except Exception:  # noqa: BLE001 (the old device may be gone)
            pass
        log.warning("%s: NVENC opened again on the native engine's new device (the old session's last frame "
                    "failed: %s)", self.path.stem, why)
        return True

    def _encode_direct(self, stream, nv12, pts: int) -> list:
        key, self._force_key = self._force_key, False
        packets = self._direct.encode(nv12, pts, key)
        for packet in packets:
            packet.stream = stream
        return packets

    def _encode_video(self, stream, vf):
        if self._direct is not None:
            return self._encode_direct(stream, nv12_bytes(vf), vf.pts)
        if self.codec == "libsvtav1" and vf.format.name != "yuv420p":
            from sprigcast.core.frames import reformat

            pts = vf.pts
            vf = reformat(vf, format="yuv420p", threads=2)
            vf.pts = pts
        if self._force_key:
            from av.video.frame import PictureType

            vf.pict_type = PictureType.I
            self._force_key = False
        return stream.encode(vf)

    def _write_audio(self, container, stream) -> None:
        import av

        for _ in range(self._audio.qsize()):  # only what is queued now, so audio can never starve video
            try:
                block = self._audio.get_nowait()
            except queue.Empty:
                return
            streams = (stream, *self._extra_audio)
            blocks = block if isinstance(block, tuple) else (block,) * len(streams)
            for one, out in zip(blocks, streams):
                planar = np.ascontiguousarray(one.T, dtype=np.float32)  # (2, n)
                af = av.AudioFrame.from_ndarray(planar, format="fltp", layout="stereo")
                af.sample_rate = SAMPLE_RATE
                af.pts = self._samples
                self._mux(container, out.encode(af))
            self._samples += blocks[0].shape[0]


class RecordingSession:
    """Records the chosen canvases at once, each to its own file, sharing the mixed audio."""

    def __init__(self, engine, recorders: list[tuple[str, Recorder]]):
        self.engine = engine
        self.recorders = recorders  # (canvas id, recorder)
        self.started_at = time.monotonic()
        self._late_at_start = int(getattr(engine, "late_ticks", 0) or 0)

    @classmethod
    def start(
        cls,
        engine,
        canvases: list,
        folder: Path,
        bitrate_kbps: int,
        container: str = "mkv",
        codec: str | None = None,
        encoder=None,
        tracks: tuple[str, ...] = ("recording",),
    ) -> "RecordingSession":
        codec = codec or pick_codec()
        container = container_for(codec, container)
        now = datetime.now()
        start_time = time.perf_counter()
        recorders = []
        for canvas in canvases:
            path = recording_path(folder, canvas.id, now, container)
            rec = Recorder(path, canvas.width, canvas.height, canvas.fps, bitrate_kbps, codec, start_time, container,
                           encoder=encoder, tracks=tracks)
            rec.start()
            recorders.append((canvas.id, rec))
        session = cls(engine, recorders)
        for canvas_id, rec in recorders:
            engine.add_frame_tap(canvas_id, rec.push_frame, rec.gpu_size)
            engine.mixer.add_tap(rec.push_audio, rec.tracks)
        return session

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started_at

    @property
    def dropped(self) -> int:
        return sum(rec.dropped for _, rec in self.recorders)

    @property
    def eased(self) -> int:
        """Frames left out on purpose while the encoder was behind (every other frame), and slots left empty
        for the same reason. With `dropped`, what the file is short of: a 46 s recording said "100 frames
        dropped" and nothing of the 264 more that were left out (sim PC, 2026-11-28)."""
        return sum(int(getattr(rec, "eased", 0)) + int(getattr(rec, "gaps", 0)) for _, rec in self.recorders)

    def short_share(self) -> float:
        """Dropped and left-out frames as a share of the frames this recording should hold (0 to 1)."""
        due = sum(max(1.0, self.elapsed * getattr(rec, "fps", 30)) for _, rec in self.recorders) or 1.0
        return min(1.0, (self.dropped + self.eased) / due)

    @property
    def missed(self) -> int:
        """Frames the PC was too slow to draw while this recorded (the picture before stayed that much longer).
        Not the encoder's doing, so not in `dropped`: a PC drawing with its CPU recorded 733 frames in 45 s at
        30 fps and the log said "0 frames dropped" (sim PC, 2026-11-28)."""
        return max(0, int(getattr(self.engine, "late_ticks", 0) or 0) - self._late_at_start)

    def missed_share(self) -> float:
        """`missed` as a share of the frames this recording should hold (0 to 1)."""
        fps = max((rec.fps for _, rec in self.recorders), default=30)
        return min(1.0, self.missed / max(1.0, self.elapsed * fps))

    @property
    def errors(self) -> list[str]:
        return [f"{canvas_id}: {rec.error}" for canvas_id, rec in self.recorders if rec.error]

    @property
    def paths(self) -> list[Path]:
        return [rec.path for _, rec in self.recorders]

    def stop(self) -> None:
        for canvas_id, rec in self.recorders:
            self.engine.remove_frame_tap(canvas_id, rec.push_frame)
            self.engine.mixer.remove_tap(rec.push_audio)
        for _, rec in self.recorders:
            rec.stop()
