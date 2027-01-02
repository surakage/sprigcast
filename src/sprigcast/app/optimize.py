"""Optimize for this PC: check the PC, then suggest stream and recording settings that fit it.

Two lists drive the wizard (app/wizard.py), and both are open for more entries later:

* ``CHECKS``: each one looks at one thing (CPU, memory, encoder, upload...) and fills in the
  ``PcProfile``. Add a check with ``register_check``; it runs in a background thread, in order.
* ``RULES``: each one reads the profile and the scene collection and returns ``Change`` rows the user
  can tick or untick. Add a rule with ``register_rule``.

Nothing here changes the collection until a Change's ``apply`` runs. Canvas frame rates are the
exception to "right away": like Settings › Canvas they change at the next start (``Plan.fps``).
"""

from __future__ import annotations

import math
import logging
import time
from dataclasses import dataclass, field
from typing import Callable

from sprigcast.core.scene import EncoderSettings, SceneCollection
from sprigcast.core.lang import machine_words, tr

log = logging.getLogger(__name__)

# Quality steps, best first: (short side, fps). 720p60 comes before 1080p30: smoother motion reads
# better on stream than extra sharpness, and it costs a little less to encode.
LADDER: list[tuple[int, int]] = [(1080, 60), (720, 60), (1080, 30), (720, 30), (480, 30)]
# Bitrate each step needs to look clean on H.264 (roughly what Twitch and OBS suggest).
STEP_KBPS = {(1080, 60): 6000, (720, 60): 4500, (1080, 30): 4500, (720, 30): 3000, (480, 30): 1500}
UPLOAD_SHARE = 0.6  # use at most this share of the measured upload (the gauge's green, GREEN_PCT), the rest is headroom
CPU_BUDGET = 0.45  # x264 may use this share of the whole CPU (games need the rest) ...
CPU_BUDGET_WEAK = 0.35  # ... less on a PC with little to spare
CPU_FULL = 0.9  # the whole CPU busy past this share drops frames: the gauge's 100% when x264 adds to what's running
STRONG_PRESET = "p5"
RECORDING_KBPS = {1080: 12000, 720: 8000, 480: 4000, 360: 2500}
# The rungs a recording steps down through when it can't keep up; 360p is a recording-only last rung below
# Seed (Ubuntu test PC, build 33: 480p ultrafast still lost 74%, row 175).
RECORDING_RUNGS = (720, 480, 360)
DONE = "general/optimized"  # QSettings: the wizard was offered at first start
LAST_CHECK = "optimize/last_check"  # QSettings: what the last Optimize check found (My Setup's This Computer bar)


def save_last_check(profile: "PcProfile", settings=None) -> None:
    """What the check found, kept small, so My Setup can say it without checking again."""
    import json

    from PySide6.QtCore import QSettings

    from sprigcast.app.lowend import short_gpu

    found = {"when": time.time(), "cpu": profile.cpu_name, "threads": profile.threads,
             "memory_gb": round(profile.memory_gb, 1), "codec": profile.codec,
             "gpus": [short_gpu(g) for g in profile.extra.get("gpus") or ()], "upload_kbps": profile.upload_kbps}
    (settings or QSettings()).setValue(LAST_CHECK, json.dumps(found))


def last_check(settings=None) -> dict | None:
    import json

    from PySide6.QtCore import QSettings

    try:
        found = json.loads(str((settings or QSettings()).value(LAST_CHECK, "") or ""))
    except (TypeError, ValueError):
        return None
    return found if isinstance(found, dict) and found.get("when") else None


@dataclass
class PcProfile:
    """What the checks found. None means "not checked" or "couldn't tell"."""

    threads: int = 0
    memory_gb: float = 0.0
    cpu_name: str = ""
    codec: str = "libx264"
    x264_ms_720: float | None = None  # one 1280x720 frame on x264 veryfast, all threads (CPU encoding only)
    upload_kbps: int | None = None
    wants_stream: bool = True
    wants_record: bool = True
    extra: dict = field(default_factory=dict)  # room for later checks

    @property
    def hardware(self) -> bool:
        from sprigcast.output.recorder import is_hardware

        return is_hardware(self.used_codec)

    @property
    def cpu_encodes(self) -> bool:
        """Older built-in graphics: x264 on the CPU even though the chip has an encoder (lowend.cpu_encodes)."""
        from sprigcast.app import lowend

        return lowend.cpu_encodes(self.facts)

    @property
    def used_codec(self) -> str:
        """The encoder Optimize plans for: x264 where the CPU should encode, else the one found (an Intel Mac
        streams on Apple's encoder too since 2026-12-01, recorder.streams_here)."""
        from sprigcast.output.recorder import streams_here

        return "libx264" if self.cpu_encodes or not streams_here(self.codec) else self.codec

    @property
    def intel_mac(self) -> bool:
        """An Intel Mac (Apple's encoder without Apple Silicon): a laptop that slows down when it runs hot."""
        from sprigcast.output.recorder import apple_silicon, family

        return family(self.codec) == "videotoolbox" and not apple_silicon()

    @property
    def weak_reasons(self) -> list[str]:
        from sprigcast.app import lowend

        return lowend.weak_reasons(self.facts)

    @property
    def facts(self):
        from sprigcast.app import lowend

        return lowend.PcFacts(self.threads, self.memory_gb, self.codec, self.cpu_name,
                              tuple(self.extra.get("gpus", ())), str(self.extra.get("renderer", "")))

    @property
    def older(self) -> bool:
        """A PC from about 2015 or before, like a 2013 all-in-one: older CPU or older built-in graphics."""
        from sprigcast.app import lowend

        # (A PC whose CPU draws the picture too, with no graphics driver, is planned like one: one canvas. On a
        # 4 thread virtual PC both canvases were kept and it drew 16 of 30 frames; sim PC, 2026-11-28.)
        return bool(lowend.older_reasons(self.facts)) or bool(lowend.software_drawing(self.facts.renderer))


@dataclass
class Change:
    group: str  # "Video", "Stream", "Recording", "Encoder"
    label: str  # what it becomes, short: "Twitch: 1920×1080, 60 fps, 6000 kbps"
    now: str  # what it is now
    apply: Callable[[], None]
    fps: dict[str, int] = field(default_factory=dict)  # canvas frame rates queued for the next start
    size: dict[str, tuple[int, int]] = field(default_factory=dict)  # canvas sizes queued for the next start


@dataclass
class Plan:
    headline: str
    changes: list[Change]
    notes: list[str] = field(default_factory=list)
    quality: tuple[int, int] = LADDER[0]  # the one quality every stream and recording follows
    recommended: tuple[int, int] = LADDER[0]  # what fits this PC and upload
    limits: list[str] = field(default_factory=list)  # streams a site holds below the quality: "TikTok: 720p · 30 fps"
    recording: tuple[int, int] = LADDER[0]  # recordings use no upload, so they can sit above the stream quality

    def apply(self, chosen: list[Change] | None = None) -> dict[str, int]:
        """Apply the chosen changes (all by default); returns canvas frame rates to queue for the next start."""
        fps: dict[str, int] = {}
        for change in self.changes if chosen is None else chosen:
            change.apply()
            fps.update(change.fps)
        return fps

    def sizes(self, chosen: list[Change] | None = None) -> dict[str, tuple[int, int]]:
        """Canvas sizes the chosen changes queue for the next start (the blooms scale with them)."""
        sizes: dict[str, tuple[int, int]] = {}
        for change in self.changes if chosen is None else chosen:
            sizes.update(change.size)
        return sizes


# Checks -------------------------------------------------------------------------------


@dataclass
class Check:
    key: str
    label: str  # shown while it runs: "Testing upload"
    run: Callable[[PcProfile], str]  # fills in the profile, returns a short result: "16 threads"
    when: Callable[[PcProfile], bool] = lambda p: True
    background: bool = True  # False: must run on the UI thread (e.g. touches the GPU encoder cache)
    # The label for this run, when it depends on the setup (read on the window's thread: keep it light)
    describe: Callable[[PcProfile], str] | None = None

    def label_for(self, p: PcProfile) -> str:
        try:
            return self.describe(p) if self.describe is not None else self.label
        except Exception:  # noqa: BLE001 (a label never stops Optimize)
            return self.label


CHECKS: list[Check] = []


def register_check(check: Check, before: str | None = None) -> None:
    keys = [c.key for c in CHECKS]
    if check.key in keys:
        CHECKS[keys.index(check.key)] = check
    elif before in keys:
        CHECKS.insert(keys.index(before), check)
    else:
        CHECKS.append(check)


def _cpu_name() -> str:
    from sprigcast.app.lowend import cpu_name

    return cpu_name()


def _check_cpu(p: PcProfile) -> str:
    from sprigcast.core import systems

    p.threads = systems.usable_threads()
    p.cpu_name = _cpu_name()
    threads = f"{p.threads} thread{'s' if p.threads != 1 else ''}"
    return f"{p.cpu_name}, {threads}" if p.cpu_name else threads


def _check_memory(p: PcProfile) -> str:
    try:
        import psutil

        memory = psutil.virtual_memory()
        p.memory_gb = memory.total / 2**30
        p.extra[MEMORY_USED] = float(memory.percent)  # in use now, for Optimize's Memory gauge (Petal 0.7)
        free = memory.available / 2**30
    except Exception:
        return "Couldn't tell"
    return tr("{total} GB · {free} GB Free", total=round(p.memory_gb), free=round(free))


def _check_graphics(p: PcProfile) -> str:
    from sprigcast.app.lowend import gpu_names_shown, short_gpu

    try:
        p.extra["gpus"] = gpu_names_shown()
    except Exception:
        p.extra["gpus"] = ()
    found = ", ".join(short_gpu(g) for g in p.extra["gpus"]) or "Couldn't tell"
    try:  # what really draws: with no graphics driver it is the CPU, whatever card is fitted
        from sprigcast.app.lowend import software_drawing
        from sprigcast.render import card

        p.extra["renderer"] = card.RENDERER
        if software_drawing(card.RENDERER):
            what = tr("No graphics driver")
            return tr("{what}: the CPU draws the picture ({how})", what=what, how=software_drawing(card.RENDERER))
    except Exception:
        pass
    return found


def _check_encoder(p: PcProfile) -> str:
    from sprigcast.output.recorder import codec_label, pick_codec

    p.codec = pick_codec()
    return codec_label(p.codec)


def x264_speed(frames: int = 40, width: int = 1280, height: int = 720) -> float | None:
    """Milliseconds x264 (veryfast) takes per frame here, using every thread like a real encode."""
    from fractions import Fraction

    import av
    import numpy as np

    try:
        ctx = av.CodecContext.create("libx264", "w")
        ctx.width, ctx.height, ctx.pix_fmt = width, height, "yuv420p"
        ctx.time_base = Fraction(1, 30)
        ctx.bit_rate = 4_500_000
        ctx.options = {"preset": "veryfast", "tune": "zerolatency"}
        ctx.open()
        # Moving noise over a gradient: about as hard as a busy game, unlike a flat test picture.
        rng = np.random.default_rng(1)
        base = np.add.outer(np.arange(height) // 3, np.arange(width) // 5).astype(np.uint8)
        noise = rng.integers(0, 40, (8, height, width), dtype=np.uint8)
        from sprigcast.core.frames import reformat

        pictures = [reformat(av.VideoFrame.from_ndarray(np.stack([base + noise[i % 8]] * 3, axis=-1), format="rgb24"),
                             format="yuv420p") for i in range(8)]
        for i in range(5):  # warm up: the first frames pay for setting up threads
            ctx.encode(pictures[i % 8])
        # Two halves, the slower one kept: one reading swung from 18.7 to 7.9 ms two minutes apart (start-up
        # work beside it on a 4 thread virtual PC, Dew row 166). Planning on the slower is the safe side.
        half, passes, n = max(1, frames // 2), [], 5
        for _ in range(2):
            start = time.perf_counter()
            for _ in range(half):
                pictures[n % 8].pts = n
                ctx.encode(pictures[n % 8])
                n += 1
            passes.append((time.perf_counter() - start) * 1000 / half)
        ctx.encode(None)
        log.info("x264 speed test: %s ms a 720p frame", " / ".join(f"{ms:.1f}" for ms in passes))
        return max(passes)
    except Exception as exc:
        log.info("x264 speed test failed: %s", exc)
        return None


def _check_x264(p: PcProfile) -> str:
    p.x264_ms_720 = x264_speed()
    if p.x264_ms_720 is None:
        return "Couldn't test"
    return f"{p.x264_ms_720:.1f} ms a 720p frame"


UPLOAD_URL = "https://speed.cloudflare.com/__up"  # Cloudflare's public speed test: takes bytes, keeps nothing
UPLOAD_SECONDS = 8.0
# Python's own "Python-urllib" name is refused by the test site (HTTP 403 on every connection, 2026-11-19): the
# test says who it is. A second shape, the one the site's own page sends, is tried when the first is refused.
UPLOAD_HEADERS = (
    {"User-Agent": "SprigCast upload test", "Accept": "*/*", "Content-Type": "application/octet-stream"},
    {"User-Agent": "SprigCast upload test", "Accept": "*/*", "Content-Type": "text/plain;charset=UTF-8",
     "Origin": "https://speed.cloudflare.com", "Referer": "https://speed.cloudflare.com/"},
    {"User-Agent": "Mozilla/5.0 (compatible; SprigCast upload test)", "Accept": "*/*",
     "Content-Type": "text/plain;charset=UTF-8",
     "Origin": "https://speed.cloudflare.com", "Referer": "https://speed.cloudflare.com/"},
)
UPLOAD_WARMUP_S = 1.5  # connecting and each connection's slow start don't count
UPLOAD_CONNECTIONS = 4  # at once, like streaming to several places: one connection alone reads the line low
UPLOAD_BODY = 24 * 2**20  # one request's size: longer than the test on most lines, so it's cut off, not awaited
UPLOAD_BUFFER = 256 * 1024  # each connection's send buffer: enough for 100+ Mbps over four, small next to the test
UPLOAD_PIECE = 32 * 1024  # handed to the connection at a time; each piece is counted as it goes


def _upload_shape(url: str, timeout: float = 6.0) -> dict | None:
    """The request shape the test site takes, found with one tiny request each. None when it can't be reached."""
    import urllib.error
    import urllib.request

    for headers in UPLOAD_HEADERS:
        request = urllib.request.Request(url, data=b"0", method="POST", headers=dict(headers))
        try:
            with urllib.request.urlopen(request, timeout=timeout) as reply:
                reply.read()
            return dict(headers)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                continue  # refused as it is: the next shape
            log.info("upload test stopped: %s", exc)
            return None
        except Exception as exc:
            log.info("upload test stopped: %s", exc)
            return None
    log.info("upload test stopped: the test site refused every request shape")
    return None


def _upload_sender(url: str, headers: dict):
    """Sends request after request on one connection until the deadline, counting each piece as it's handed
    over. A request still under way at the deadline is dropped: what counts is what left, not what was
    answered (waiting for each answer read 15 Mbps on a line that carries 23, PC check 2026-11-19)."""
    import http.client
    import socket
    import ssl
    import urllib.parse

    parts = urllib.parse.urlsplit(url)
    path = parts.path or "/"
    piece = bytes(UPLOAD_PIECE)

    def send(deadline: float, count) -> None:
        while time.monotonic() < deadline:
            if parts.scheme == "https":
                conn = http.client.HTTPSConnection(parts.netloc, timeout=5, context=ssl.create_default_context())
            else:
                conn = http.client.HTTPConnection(parts.netloc, timeout=5)
            try:
                conn.connect()
                # A fixed, small send buffer: one that grows during the test would count as speed.
                conn.sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, UPLOAD_BUFFER)
                conn.putrequest("POST", path)
                for name, value in headers.items():
                    conn.putheader(name, value)
                conn.putheader("Content-Length", str(UPLOAD_BODY))
                conn.endheaders()
                left = UPLOAD_BODY
                while left > 0 and time.monotonic() < deadline:
                    conn.send(piece[:left])
                    count(min(left, len(piece)))
                    left -= len(piece)
                if left > 0:
                    return  # time's up mid-request: dropped, never awaited
                try:
                    conn.getresponse().read()  # a fast line finished one: its answer, then the next
                except OSError:
                    pass  # a slow answer takes nothing away from what was sent
            finally:
                conn.close()

    return send


def upload_speed(url: str = UPLOAD_URL, seconds: float = UPLOAD_SECONDS, sender=None,
                 connections: int = UPLOAD_CONNECTIONS) -> int | None:
    """Upload speed in kbps: a few connections send at once for `seconds`, every piece counted as it leaves.

    What the line carries is every connection's bytes together over the time after the warm-up. One
    connection alone often tops out below the line (11.4 Mbps measured on a line that had carried three
    streams of 23 Mbps for an hour, 2026-11-19), and several streams are several connections.
    `sender(deadline, count)` sends until the deadline and calls count(bytes) for each piece.
    """
    import threading

    if sender is None:
        headers = _upload_shape(url)
        if headers is None:
            return None
        sender = _upload_sender(url, headers)
    began = time.monotonic()
    deadline = began + seconds
    pieces: list[tuple[float, int]] = []  # when, bytes (list.append is safe across threads)

    def count(size: int) -> None:
        pieces.append((time.monotonic(), size))

    def send() -> None:
        try:
            sender(deadline, count)
        except Exception as exc:
            log.info("upload test stopped: %s", exc)

    senders = [threading.Thread(target=send, name="upload-test", daemon=True) for _ in range(max(1, connections))]
    for one in senders:
        one.start()
    for one in senders:
        one.join(seconds + 15)
    counted = list(pieces)
    if not counted:
        return None
    # The steady part: after the warm-up (connecting, slow start, the send buffer filling), up to the last piece.
    first = min(when for when, _ in counted)
    last = min(max(when for when, _ in counted), deadline + 1.0)
    window_start = first + min(UPLOAD_WARMUP_S, seconds / 4)
    if last - window_start < min(1.0, seconds / 4):  # hardly anything after the warm-up: all of it counts
        window_start = began
    sent = sum(size for when, size in counted if window_start < when <= last)
    took = last - window_start
    return int(sent * 8 / 1000 / took) if took > 0 and sent else None


MEASURED = "upload/measured_kbps"  # QSettings: the upload Optimize's test measured (the Stream doctor checks with it)


def remember_measured(kbps: int | None) -> None:
    if kbps:
        from PySide6.QtCore import QSettings

        QSettings().setValue(MEASURED, int(kbps))  # QSettings is safe on any thread with its own instance


BUSY = "cpu_busy"  # PcProfile.extra: how much of the CPU everything on this PC is using right now, in percent
GPU_BUSY = "gpu_busy"  # PcProfile.extra: the same for the graphics card
DRAW_MS = "draw_ms"  # PcProfile.extra: how long SprigCast takes to draw one frame of the open garden, in ms
MEMORY_USED = "memory_used"  # PcProfile.extra: the share of memory in use right now, in percent
DRAWN = "drawn"  # PcProfile.extra: the share of its frames the open garden is drawing on time (1.0 = all of them)
SAMPLES = "samples"  # PcProfile.extra: readings the window adds while the checks run, one a second:
#   {"draw_ms": ..., "fps": ..., "target": ..., "gpu": ...}, each optional
# How busy the PC already is, before SprigCast sends anything. Half the CPU in use is already a busy PC: the user's
# Ryzen 7 at 66% with Camera Hub, a virtual PC and the rest open was still given 1080p60 (build 35, row 212).
SOME_BUSY_PC = 50   # CPU at or above this: one rung down, nothing above 720p
BUSY_PC = 85        # CPU at or above this: the PC is already full, 720p at 30 fps
SOME_BUSY_GPU = 60  # the graphics card (it draws the picture and encodes it): the same two steps
BUSY_GPU = 90
HELD = "held_raises"  # PcProfile.extra: places Optimize could raise but leaves as set (a note says what)
DRAW_SHARE = 0.7  # a frame may take this share of its time slot to draw (Stream doctor warns at the same point)
DRAWN_ENOUGH = 0.92  # drawing fewer of its frames than this, before anything is sent: it can't hold that rate


def cpu_busy(seconds: float = 3.0, samples: int = 6) -> float | None:
    """The CPU in use across the whole PC, in percent: the middle of a few readings, so one spike doesn't count."""
    try:
        import psutil

        seen = sorted(psutil.cpu_percent(interval=seconds / samples) for _ in range(samples))
    except Exception:  # noqa: BLE001
        return None
    return seen[len(seen) // 2]


def _middle(values: list[float]) -> float | None:
    values = sorted(values)
    return values[len(values) // 2] if values else None


def _check_load(p: PcProfile) -> str:
    """The PC as it is right now, with everything else that's open. The other checks say what the parts can do;
    a Ryzen 7 with a graphics-card encoder was given 1080p60 on four encoders "with room left for your game"
    while Camera Hub, a virtual PC and the rest had its CPU above 90% (user's PC, 2026-12-03)."""
    busy = cpu_busy()  # three seconds, while the window keeps adding its readings
    said = []
    if busy is not None:
        p.extra[BUSY] = busy
        said.append(f"Processor {busy:.0f}%")
    seen = [s for s in list(p.extra.get(SAMPLES) or ()) if isinstance(s, dict)]
    gpu = _middle([float(s["gpu"]) for s in seen if s.get("gpu") is not None])
    if gpu is not None:
        p.extra[GPU_BUSY] = gpu
        said.append(f"Graphics {gpu:.0f}%")
    draw = _middle([float(s["draw_ms"]) for s in seen if s.get("draw_ms")])
    if draw:
        p.extra[DRAW_MS] = draw
        said.append(f"{draw:.1f} ms a frame")
    kept = _middle([float(s["fps"]) / float(s["target"]) for s in seen if s.get("fps") and s.get("target")])
    if kept is not None:
        p.extra[DRAWN] = min(1.0, kept)
        p.extra["drawn_target"] = _middle([float(s["target"]) for s in seen if s.get("fps") and s.get("target")])
        if kept < DRAWN_ENOUGH:
            said.append(f"{kept * 100:.0f}% frames on time")
    # Short, so the line fits the Optimize window at any size without wrapping or cutting off (Lichen, build 48,
    # Ubuntu 1280x800: the longer words ran past the right edge).
    return " · ".join(said) or "Couldn't tell"


SPEED = "speed_test"  # PcProfile.extra: sprigcore.speed_test(1920, 1080), the engine's own drawing test, in ms


def _speed_test():
    """The engine's drawing speed test (Oak's sc_speed_test_run), or None on an engine from before it."""
    try:
        from sprigcast import sprigcore
    except Exception:  # noqa: BLE001
        return None
    return getattr(sprigcore, "speed_test", None)


def _check_drawing(p: PcProfile) -> str:
    """How fast this PC draws a typical bloom (a full-size background, a 720p camera, two overlays) at 1080p and
    makes it ready for the encoder, on a device of its own. Optimize is never open while live, so nothing on air
    waits for it. A garden that's empty or very light still gets a fair answer from it."""
    test = _speed_test()
    try:
        found = test(1920, 1080) if test is not None else None
    except Exception:  # noqa: BLE001
        found = None
    if not found or not found.get("draw_ms"):
        return "Couldn't tell"
    p.extra[SPEED] = dict(found)
    return f"{found['draw_ms']:.1f} ms a 1080p frame"


def test_draw_ms(p: PcProfile, short: int = 1080) -> float | None:
    """A typical frame at this height, from the speed test: drawn and made ready for the encoder (NV12)."""
    found = p.extra.get(SPEED)
    if not found or not found.get("draw_ms"):
        return None
    share = (short / 1080) ** 2  # it scales with the pixels drawn
    return (float(found["draw_ms"]) + float(found.get("nv12_ms") or 0)) * share


def measured_limits(p: PcProfile) -> tuple[int, int, list[str]]:
    """What the PC's load right now allows at most: (short side, fps, why). (1080, 60, []) when it has room."""
    short, fps, why = 1080, 60, []
    busy = p.extra.get(BUSY)
    if busy is not None and busy >= SOME_BUSY_PC:
        short = 720
        if busy >= BUSY_PC:
            fps = 30
        why.append(machine_words(f"this PC is already {busy:.0f}% busy"))
    gpu = p.extra.get(GPU_BUSY)
    if gpu is not None and gpu >= SOME_BUSY_GPU:
        short = 720
        # (Maple, Mac build 22: an Intel MacBook's Radeon at 57-80% drawing 30 a second was moved to 60, then ran at
        # 92-96% and SprigCast said the Mac was busy) twice the pictures is about twice the card's work: one that's
        # this busy at 30 a second stays at 30
        rate = p.extra.get("drawn_target")
        at_30 = rate is not None and float(rate) <= 31
        if gpu >= BUSY_GPU or at_30:
            fps = 30
        why.append(f"the graphics card is already {gpu:.0f}% busy" + (" at 30 frames a second" if at_30 else ""))
    draw = p.extra.get(DRAW_MS)
    tested = False
    if not draw:  # nothing drawn to read yet (no garden open): the speed test's typical bloom
        draw = test_draw_ms(p)
        tested = draw is not None
    slow = bool(draw and draw > DRAW_SHARE * 1000 / 60)
    kept = p.extra.get(DRAWN)
    behind = kept is not None and kept < DRAWN_ENOUGH
    if slow or behind:
        fps = 30
        # most of a 30 fps slot too, or already behind at 30: smaller as well
        if tested:  # sized from the test: the tallest that fits a 30 fps slot, 720 or 480
            fits = [h for h in (720, 480) if (test_draw_ms(p, h) or 0) <= DRAW_SHARE * 1000 / 30]
            if (draw or 0) > DRAW_SHARE * 1000 / 30:
                short = min(short, fits[0] if fits else 480)
        elif (draw and draw > DRAW_SHARE * 1000 / 30) or (behind and (p.extra.get("drawn_target") or 60) <= 30):
            short = 720
        why.append(f"the drawing test took {draw:.0f} ms a frame" if slow and tested else
                   f"drawing a frame takes {draw:.0f} ms" if slow else
                   f"only {kept * 100:.0f}% of frames are drawn on time")
    return short, fps, why


def _within_load(p: PcProfile, t: "Target") -> "Target":
    """`t`, stepped down to what the measured load allows."""
    short, fps, why = measured_limits(p)
    if not why:
        return t
    for step in LADDER[LADDER.index(t.step):]:
        if step[0] <= short and step[1] <= fps:
            return Target(step, t.preset, t.light)
    return Target(LADDER[-1], t.preset, t.light)


def _twitch_set_up(p: PcProfile) -> bool:
    """A Twitch place is set up, so the upload test would stream to it (and the streamer hasn't said no)."""
    collection = p.extra.get("collection")
    return (collection is not None and not p.extra.get("no_twitch_test")
            and any(o.type == "stream" and o.service == "twitch" for o in collection.outputs))


def _upload_label(p: PcProfile) -> str:
    """(Maple, Mac build 21: the test stream went to Twitch without a word) says so before it runs. Only whether a
    Twitch place is set up: its key is read on the worker, never here."""
    twitch = _twitch_set_up(p)
    return tr("Upload speed (a short hidden test stream to Twitch: viewers never see it)") if twitch \
        else tr("Upload speed")


TWITCH_TEST_OK = "optimize/twitch_test_ok"  # QSettings: the streamer said yes to Optimize's hidden Twitch test stream


def _check_upload(p: PcProfile) -> str:
    """Twitch's bandwidth test when a Twitch key is set (a real stream, never shown), else Cloudflare's. What it
    measures is kept only when Optimize is applied (OptimizeWizard): a cancelled Optimize keeps nothing (Dew,
    build 18: cancelled, it still lowered the saved upload from 36 to 30 Mbps)."""
    text = _measure_upload(p)
    p.extra["measured_kbps"] = p.upload_kbps
    return text


def _measure_upload(p: PcProfile) -> str:
    from sprigcast.output import upload_test

    collection = p.extra.get("collection")
    key = upload_test.twitch_key(collection) if collection is not None and not p.extra.get("no_twitch_test") else None
    twitch = upload_test.twitch_upload(key) if key else None
    if twitch and twitch >= upload_test.CEILING_KBPS * 0.9:  # as fast as the test sends: plenty
        p.upload_kbps = twitch
        p.extra["upload_source"] = "Twitch"
        return f"{upload_test.CEILING_KBPS / 1000:.0f}+ Mbps (Twitch test stream)"
    # Below that, the test stream may have found what one connection to Twitch carries, not the line: the
    # places to stream each get their own connection, so the line is measured too and the higher one counts.
    line = upload_speed()
    if twitch and twitch >= (line or 0):
        p.upload_kbps = twitch
        p.extra["upload_source"] = "Twitch"
        return f"{twitch / 1000:.1f} Mbps (Twitch test stream)"
    p.upload_kbps = line
    p.extra["upload_source"] = "Cloudflare" if line else None
    # (Dew, build 13: the line said Twitch when Twitch's key couldn't be used) the result says which test it was
    return f"{line / 1000:.1f} Mbps (speed test)" if line else "Couldn't test: type it in on the next page"


for _check in (
    Check("cpu", tr("CPU"), tr(_check_cpu)),
    Check("memory", tr("Memory"), tr(_check_memory)),
    Check("graphics", tr("Graphics"), tr(_check_graphics)),
    Check("encoder", tr("Video encoder"), tr(_check_encoder), background=False),
    Check("x264", tr("CPU encoding speed"), tr(_check_x264), when=lambda p: not p.hardware),
    Check("load", tr("How busy this PC is"), tr(_check_load)),
    Check("drawing", tr("Drawing speed"), tr(_check_drawing), when=lambda p: _speed_test() is not None),
    Check("upload", tr("Upload speed"), tr(_check_upload), when=lambda p: p.wants_stream and p.extra.get("test_upload", True),
          describe=_upload_label),
):
    register_check(_check)


# Rules ------------------------------------------------------------------------------------


@dataclass
class Target:
    """The quality the PC can carry: the best ladder step, the encoder preset and whether it's a light setup."""

    step: tuple[int, int]
    preset: str
    light: bool


def _cpu_cost(ms_720: float, step: tuple[int, int]) -> float:
    """Share of the whole CPU one x264 encode at this step takes."""
    short, fps = step
    return ms_720 * (short / 720) ** 2 * fps / 1000


PROVEN = "upload/proven_kbps"  # QSettings: the upload (bitrates + audio) the last clean stream carried
PROVEN_AT = "upload/proven_at"  # QSettings: when (time.time()) that was last carried cleanly
PROVEN_DAYS = 30  # a proof older than this proves nothing: the line, the router or what else uses it changes
PROVEN_MIN_S = 60  # a stream must run this long, untroubled, to count
CARRIED_CLOSE = 0.8  # a stream that averaged at least this much of its set bitrate proves the set bitrate
HISTORY = "upload/history"  # QSettings: the last streams' outcomes, JSON [{"when", "kbps", "ok"}], newest last
HISTORY_KEEP = 20
HISTORY_DAYS = 14  # Optimize reads the streams of the last two weeks
TROUBLE_LEAST = 2  # this many streams lost to the network, and at least as many as ran clean, lower the plan
TROUBLE_SHARE = 0.8  # then the plan stays under this share of the lightest stream that had trouble


def _carried_kbps(streamers, audio_kbps: int, seconds: float) -> int:
    """The upload these places used, bitrates and sound: what each was set to, or what it really carried when that
    was much less (a still "Starting soon" bloom averaged 204 kbps of a 6000 set; Maple, build 9 Mac, 2026-12-11)."""
    total = 0
    for st in streamers:
        planned = int(st.bitrate_kbps) + audio_kbps
        sent_bytes = getattr(st, "bytes_out", None)
        if isinstance(sent_bytes, (int, float)) and sent_bytes > 0 and seconds > 0:
            carried = int(sent_bytes * 8 / 1000 / seconds)
            if carried < planned * CARRIED_CLOSE:
                planned = carried
        total += planned
    return total


def _network_troubled(st) -> bool:
    pilot = _pilot(st)
    return bool(st.dropped > st.frames * 0.001 or st.reconnects or (pilot is not None and pilot.steps_down))


def proven_kbps(streamers, audio_kbps: int, seconds: float) -> int | None:
    """What a finished stream proved the upload carries: the sum of its bitrates when every destination ran
    clean (no drops, no reconnects, auto-pilot never stepped down). 0 when the network struggled, None when
    it proves nothing either way (too short, or nothing connected)."""
    if seconds < PROVEN_MIN_S or not streamers:
        return None
    sent = [st for st in streamers if st.frames]  # a place that never connected proves nothing, the others still do
    if not sent or pc_was_the_trouble(sent):
        return None
    # (a place on a shared encoder: that encoder's auto-pilot steered it; live 2026-11-21 it halved four places and
    # the stream still "proved" 33,800 kbps fits)
    if any(_network_troubled(st) for st in sent):
        return 0
    return _carried_kbps(sent, audio_kbps, seconds)


TROUBLE_LOSS = 0.01  # a stream that dropped this share of its frames had network trouble
TROUBLE_LOWERED = 0.05  # ... or sat under its bitrate this share of its time
OUTCOME_VERSION = 2  # history lines judged by share of the stream (builds 14-16 wrote any step-down as trouble)


def serious_trouble(st, seconds: float) -> bool:
    """Whether the network really held this place back over the stream, judged by share of its length: a 5 h 24/7
    stream with 14 auto-pilot dips of about 12 s each and 195 of 532,292 frames dropped (0.04%) was kept as
    trouble, and the upload was then said to carry 3.3 Mbps where it had carried 9.9 for 32 hours (Maple, Mac,
    build 16). A reconnect counts once an hour or more often."""
    seconds = max(1.0, float(seconds))
    if st.frames and st.dropped / max(1, st.frames + st.dropped) >= TROUBLE_LOSS:
        return True
    if st.reconnects and st.reconnects >= seconds / 3600:
        return True
    pilot = _pilot(st)
    return bool(pilot is not None and float(getattr(pilot, "lowered_s", 0.0) or 0.0) >= TROUBLE_LOWERED * seconds)


def stream_outcome(streamers, audio_kbps: int, seconds: float) -> dict | None:
    """One line of the stream history: {"when", "kbps", "ok", "v"}, or None when the stream says nothing about the
    upload (too short, nothing connected, or the PC was the trouble)."""
    if seconds < PROVEN_MIN_S or not streamers:
        return None
    sent = [st for st in streamers if st.frames]
    if not sent or pc_was_the_trouble(sent):
        return None
    ok = not any(serious_trouble(st, seconds) for st in sent)
    return {"when": time.time(), "kbps": _carried_kbps(sent, audio_kbps, seconds), "ok": ok, "v": OUTCOME_VERSION,
            "why": outcome_words(sent, seconds)}


def outcome_words(streamers, seconds: float) -> str:
    """Each place's share of trouble, for the log: "place 1: 0.04% dropped, 0 reconnects, 1% of the time lowered"."""
    seconds = max(1.0, float(seconds))
    bits = []
    for i, st in enumerate(streamers, 1):
        pilot = _pilot(st)
        lowered = float(getattr(pilot, "lowered_s", 0.0) or 0.0) / seconds if pilot is not None else 0.0
        lost = st.dropped / max(1, st.frames + st.dropped)
        bits.append(f"place {i}: {lost:.2%} dropped, {st.reconnects} reconnects, {lowered:.0%} of the time lowered")
    return "; ".join(bits)


def _pilot(st):
    own = getattr(st, "autopilot", None)
    return own if own is not None else getattr(getattr(st, "shared", None), "autopilot", None)


def pc_was_the_trouble(streamers) -> bool:
    """The PC, not the network: some place fell behind while the PC was too busy to send, and none dropped frames
    or reconnected. Then the stream says that first and proves nothing about the upload either way (report
    2026-12-13: an E2-7110 at 720p60 x264 opened with "this stream had network trouble", then said "not the
    network": the auto-pilot's early dips came from the same busy PC)."""
    sent = [st for st in streamers if getattr(st, "frames", 0)]
    if not sent or not any(getattr(_pilot(st), "pc_busy", 0) for st in sent):
        return False
    return not any(st.dropped > st.frames * 0.001 or st.reconnects for st in sent)


def network_trouble(streamers, started: float) -> list[str]:
    """Which places had trouble and when ("YouTube: auto-pilot lowered at 1:07:13 (to 4320 kbps), 2 times"), for the
    end-of-stream line: "this stream had network trouble" said neither (PC live 2026-11-21). `started` is the
    stream's start on time.monotonic()'s clock."""
    def at(t: float) -> str:
        s = max(0, int(t - started))
        return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"

    lines = []
    for st in streamers:
        bits = []
        if st.frames and st.dropped > st.frames * 0.001:
            bits.append(f"{st.dropped} frames dropped")
        if st.reconnects:
            bits.append(f"reconnected {st.reconnects} time{'s' if st.reconnects != 1 else ''}")
        own = getattr(st, "autopilot", None)
        pilot = own if own is not None else getattr(getattr(st, "shared", None), "autopilot", None)
        if pilot is not None and pilot.steps_down:
            first = ", ".join(f"{at(t)} (to {k} kbps)" for t, k in getattr(pilot, "down_at", [])[:3])
            shared = "" if own is not None else " (its shared encoder)"
            bits.append(f"auto-pilot lowered{shared} {pilot.steps_down} time{'s' if pilot.steps_down != 1 else ''}"
                        + (f", first at {first}" if first else ""))
        if pilot is not None and getattr(pilot, "pc_busy", 0):
            when = ", ".join(at(t) for t in getattr(pilot, "pc_busy_at", [])[:3])
            # One verdict per stream (Mike, build 21: "had network trouble: 92 frames dropped ... fell behind because
            # the PC was too busy to send, not the network"). With frames dropped or a reconnect the network did
            # have trouble; the busy moments were other times.
            other = bool((st.frames and st.dropped > st.frames * 0.001) or st.reconnects)
            bits.append(machine_words(("at other times it " if other else "") + "fell behind because the PC was too busy to send"
                        + ("" if other else ", not the network") + ", so the bitrate was kept"
                        + (" then" if other else "") + (f" (from {when})" if when else "")
                        + "; lighter settings would help: try Optimize"))
        if bits:
            lines.append(f"{getattr(st, 'name', '?')}: " + "; ".join(bits))
    return lines


def remember_proven(settings, value: int | None, outcome: dict | None = None) -> None:
    """Keep the most a clean stream has carried: a lighter clean stream proves nothing new, trouble forgets it.
    `outcome` (stream_outcome) joins the stream history Optimize reads."""
    if outcome is not None:
        remember_outcome(settings, outcome)
    if value is None:
        return
    if value:
        settings.setValue(PROVEN, max(value, load_proven(settings)))
        settings.setValue(PROVEN_AT, time.time())
    else:
        settings.remove(PROVEN)
        settings.remove(PROVEN_AT)


def load_proven(settings, now: float | None = None) -> int:
    """The most a clean stream carried, while that's recent: a month-old proof counted as today's upload, though
    the line or what else uses it may have changed (user 2026-12-30: Optimize should follow what is really
    happening). A proof saved before its time was kept counts until the next stream."""
    try:
        value = int(settings.value(PROVEN, 0) or 0)
    except (TypeError, ValueError):
        return 0
    try:
        at = float(settings.value(PROVEN_AT, 0) or 0)
    except (TypeError, ValueError):
        at = 0.0
    if value and at and (now if now is not None else time.time()) - at > PROVEN_DAYS * 86400:
        return 0
    return value


def load_history(settings) -> list[dict]:
    import json

    try:
        found = json.loads(str(settings.value(HISTORY, "") or "[]"))
    except (TypeError, ValueError):
        return []
    return [h for h in found if isinstance(h, dict) and h.get("when") and h.get("kbps")] if isinstance(found, list) else []


def remember_outcome(settings, outcome: dict) -> None:
    import json

    why = outcome.pop("why", "")  # for the log only, not kept
    settings.setValue(HISTORY, json.dumps((load_history(settings) + [outcome])[-HISTORY_KEEP:]))
    # What Optimize will read of this stream, and why (docs/log-lines.md)
    log.info("upload: the stream history keeps this stream as %s at %d kbps (%s); trouble is %.0f%% dropped, "
             "a reconnect an hour or %.0f%% of the time lowered", "clean" if outcome.get("ok") else "network trouble",
             int(outcome.get("kbps") or 0), why or "no numbers", TROUBLE_LOSS * 100, TROUBLE_LOWERED * 100)


def recent_streams(history: list[dict], now: float | None = None) -> list[dict]:
    """The last two weeks' streams. Trouble kept by builds 14-16 (any auto-pilot dip, however short) is left out:
    it called long clean 24/7 streams troubled."""
    now = time.time() if now is None else now
    return [h for h in history or () if 0 <= now - float(h.get("when", 0)) <= HISTORY_DAYS * 86400
            and (h.get("ok") or int(h.get("v", 1) or 1) >= OUTCOME_VERSION)]


def trouble_limit(history: list[dict], now: float | None = None) -> int | None:
    """The upload (kbps, bitrates and sound) the last two weeks of streams say not to plan past, or None.

    An upload test is 8 s to a nearby server; a stream is an hour to the site. When at least TROUBLE_LEAST streams
    lost frames or reconnected on the network, and no fewer ran clean at that rate or more, the plan stays under
    TROUBLE_SHARE of the lightest one that had trouble. One bad evening among many clean streams changes nothing."""
    recent = recent_streams(history, now)
    troubled = [int(h["kbps"]) for h in recent if not h.get("ok")]
    if len(troubled) < TROUBLE_LEAST:
        return None
    lightest = min(troubled)
    clean_at = [h for h in recent if h.get("ok") and int(h["kbps"]) >= lightest]
    if len(clean_at) > len(troubled):
        return None
    # Never under what a recent stream carried cleanly
    clean = max((int(h["kbps"]) for h in recent if h.get("ok")), default=0)
    return max(int(lightest * TROUBLE_SHARE), clean)


def history_note(history: list[dict], now: float | None = None) -> str:
    """What the last two weeks of streams showed, for Optimize's notes: the real numbers behind the plan."""
    recent = recent_streams(history, now)
    if not recent:
        return ""
    clean = [int(h["kbps"]) for h in recent if h.get("ok")]
    troubled = [int(h["kbps"]) for h in recent if not h.get("ok")]
    n = len(recent)
    text = f"Your last {n} stream{'s' if n != 1 else ''} (2 weeks): "
    bits = []
    if clean:
        bits.append(f"{len(clean)} ran clean at up to {max(clean) / 1000:.1f} Mbps")
    if troubled:
        bits.append(f"{len(troubled)} lost frames or reconnected on the network (at {min(troubled) / 1000:.1f}"
                    + (f" to {max(troubled) / 1000:.1f}" if max(troubled) != min(troubled) else "") + " Mbps)")
    text += " and ".join(bits) + "."
    limit = trouble_limit(history, now)
    if limit:
        text += f" So streams are planned under {limit / 1000:.1f} Mbps in all, whatever the speed test reads."
    return text


def usable_upload(p: PcProfile) -> int | None:
    """The upload to plan with: the test's result, or more when a past stream carried more without trouble.

    A clean stream of X kbps proves X fits inside the UPLOAD_SHARE headroom, so it counts as X / UPLOAD_SHARE.
    """
    proven = int(p.extra.get("proven_kbps") or 0)
    if not p.upload_kbps and not proven:
        return None
    usable = max(p.upload_kbps or 0, math.ceil(proven / UPLOAD_SHARE))
    limit = trouble_limit(p.extra.get("stream_history") or [])
    # Real streams that lost frames on the network outweigh a speed test: the user's PC read 36 Mbps on the test
    # while three streams at 13.7 Mbps to Twitch dropped frames and reconnected the same day (0.7 build 13).
    return min(usable, math.ceil(limit / UPLOAD_SHARE)) if limit else usable

QUALITY = "quality"  # PcProfile.extra key: the quality picked by hand in the wizard, overriding the suggestion


def target(p: PcProfile, encodes: int = 1, c: SceneCollection | None = None) -> Target:
    """The quality to use: picked by hand (PcProfile.extra["quality"]), else what the PC can carry."""
    t = pc_target(p, encodes, c)
    chosen = p.extra.get(QUALITY)
    return Target(tuple(chosen), t.preset, t.light) if chosen else t


SOFTWARE_DRAWING_SHARE = 0.5  # of the x264 budget left when the CPU also draws every picture (no graphics driver)


def software_drawn(p: PcProfile) -> bool:
    from sprigcast.app import lowend

    try:
        return bool(lowend.software_drawing(p.facts.renderer))
    except Exception:  # noqa: BLE001  (a profile without facts: a test, a tool)
        return False


GREEN_PCT = 60  # the gauges' green: Optimize suggests only what keeps both gauges at or under this


def pc_target(p: PcProfile, encodes: int = 1, c: SceneCollection | None = None) -> Target:
    """What one PC can carry for `encodes` encodes at once (streams plus recordings), as busy as it is now. With the
    collection: a step down at a time until both gauges (room) are in the green. 1080p60 was suggested at 67% of
    the PC, yellow, "with room left for your game" (user's PC, V1, 2026-12-03: "keeping everything in the green")."""
    t = _within_load(p, _parts_target(p, encodes))
    if c is None:
        return t
    # What even the lightest step reads (a PC already busy with other apps) can't be stepped away: green, or no
    # more than that.
    least_pc, least_upload = room(p, c, LADDER[-1])
    for step in LADDER[LADDER.index(t.step):]:
        pc, upload = room(p, c, step)
        if pc <= max(GREEN_PCT, least_pc) and (upload is None or upload <= max(GREEN_PCT, least_upload or 0)):
            return t if step == t.step else Target(step, t.preset, t.light)
    return Target(LADDER[-1], t.preset, t.light)


def _parts_target(p: PcProfile, encodes: int = 1) -> Target:
    """What the PC's parts can carry, before how busy it is."""
    from sprigcast.app.lowend import BARE_PRESET, CPU_PRESET, LIGHT_PRESET

    weak = bool(p.weak_reasons)
    encodes = max(1, encodes)
    if p.hardware:
        if weak:
            return Target((720, 30), LIGHT_PRESET, True)
        # An Intel Mac: Apple's encoder is fine, but a small built-in graphics chip draws every picture in a laptop
        # that slows down when it runs hot. Optimize put the user's 2018 MacBook Pro (Intel UHD 630) at 1080p60
        # (build 34, report SC-SEPVHW); it streams cleanly at 720p60.
        if p.intel_mac:
            return Target((720, 60), STRONG_PRESET, True)
        return Target(LADDER[0], STRONG_PRESET, False)
    if p.x264_ms_720 is None:
        return Target((720, 30), CPU_PRESET, True)
    budget = CPU_BUDGET_WEAK if weak else CPU_BUDGET
    if software_drawn(p):
        # The CPU draws the picture too: the speed test times the encode alone, and 720p30 picked from it left
        # the encoder behind within a second at "95% PC room used" (Ubuntu virtual PC, Dew row 167).
        budget *= SOFTWARE_DRAWING_SHARE
    small = p.threads <= 4 or 0 < p.memory_gb < 9 or p.older
    preset = CPU_PRESET if weak else "p3"  # superfast or veryfast
    speed = p.x264_ms_720 * (0.7 if weak else 1.0)  # superfast is about a third less work than veryfast
    for step in LADDER:
        # A small PC stops at 720p30 here as it does with a graphics-card encoder: the speed test times the encode
        # alone, not drawing 60 pictures a second beside it. A 4 thread, 4 GB virtual PC on fast cores was offered
        # 720p60 at 4500 kbps on both canvases (sim PC, 2026-11-28). (CPU encoding alone doesn't make a PC small.)
        if small and (step[0] > 720 or step[1] > 30):
            continue
        # An Intel Mac streaming with x264 in a laptop that slows down as it heats up: 720p at most. The speed test
        # put the user's 2018 MacBook Pro (6 cores) at 1080p60, 70% full before any game (2026-11-29).
        if p.intel_mac and p.used_codec == "libx264" and step[0] > 720:
            continue
        if _cpu_cost(speed, step) * encodes <= budget:
            return Target(step, preset, weak or step[0] < 1080 or step[1] < 60)
    # Too slow for even 480p30 on superfast: ultrafast, the lightest x264 has, so the bare minimum still streams
    # (user, 2026-11-29: "the bare minimum to stream is possible"). Softer pictures, about half the CPU.
    return Target(LADDER[-1], BARE_PRESET, True)


def _size_text(size: tuple[int, int]) -> str:
    return f"{size[0]}×{size[1]}"


def _stream_outputs(c: SceneCollection) -> list:
    streams = [o for o in c.outputs if o.type == "stream" and not o.enhanced]
    enabled = [o for o in streams if o.enabled]
    return enabled or streams


def _encodes(p: PcProfile, c: SceneCollection) -> int:
    """Encoders running at once. Places on one canvas that a site doesn't hold lower share one encoder
    (output/shared_stream.py), so Twitch, YouTube and Kick together are one, not three."""
    from sprigcast.output.stream import SERVICES

    n = 0
    if p.wants_stream:
        kinds = set()
        for o in _stream_outputs(c):
            service = SERVICES.get(o.service or "custom", SERVICES["custom"])
            kinds.add((o.canvas, service.fps, min(service.long_side, 1920)))
        n = len(kinds)
    if p.wants_record:
        n += sum(1 for cv in c.canvases if cv.enabled and cv.id in c.recording.canvases)
    return n


def _budget(p: PcProfile, c: SceneCollection, honour_choice: bool = True) -> float:
    """Upload per stream for video, in kbps. Unlimited when untested, or when a quality was picked by hand."""
    outputs = _stream_outputs(c)
    upload = usable_upload(p)
    if not upload or not outputs or (honour_choice and p.extra.get(QUALITY)):
        return float("inf")
    return upload * UPLOAD_SHARE / len(outputs) - c.stream_encoder.audio_kbps


class _Canvas1080:
    width, height = 1920, 1080


def recommended_step(p: PcProfile, c: SceneCollection) -> tuple[int, int]:
    """The one quality that fits this PC and upload, before any site's own limit."""
    from sprigcast.output.stream import SERVICES

    t = pc_target(p, _encodes(p, c), c)
    budget = _budget(p, c, honour_choice=False) if p.wants_stream else float("inf")
    return _best_step(t, SERVICES["custom"], _Canvas1080, budget)


def pc_step(p: PcProfile, c: SceneCollection) -> tuple[int, int]:
    """What this PC could carry with all the upload in the world."""
    return pc_target(p, _encodes(p, c), c).step


def upload_is_the_limit(p: PcProfile, c: SceneCollection) -> bool:
    """The suggestion sits below what the PC can do because of the upload, not the PC."""
    return p.wants_stream and LADDER.index(recommended_step(p, c)) > LADDER.index(pc_step(p, c))


def upload_note(p: PcProfile, c: SceneCollection) -> str:
    """With the upload as the limit: what it carries in all, shared by how many places, and what fewer
    places would get. The sites' own numbers (Twitch 6000 kbps at 1080p60, 4500 at 720p60, 3000 at 720p30;
    YouTube at least 6000, 5000 and 3000; Kick up to 8000) each take their own share of the upload, and the
    usual advice is to send no more than 70 to 80% of it."""
    from sprigcast.output.stream import SERVICES

    places = len(_stream_outputs(c))
    upload = usable_upload(p)
    if not upload or not places or not upload_is_the_limit(p, c):
        return ""
    video = int(upload * UPLOAD_SHARE)
    t = pc_target(p, _encodes(p, c), c)
    text = machine_words(f"Your upload ({upload / 1000:.1f} Mbps) is the limit, not your PC: it safely carries about {video} kbps")
    if places == 1:
        return text + "."
    text += f", shared by {places} places."
    for fewer in range(places - 1, 0, -1):
        step = _best_step(t, SERVICES["custom"], _Canvas1080, video / fewer - c.stream_encoder.audio_kbps)
        if LADDER.index(step) < LADDER.index(recommended_step(p, c)):
            what = "One place alone" if fewer == 1 else f"{fewer} places"
            text += f" {what} would get {step_text(step)}."
            if step == pc_step(p, c):
                break
    return text


def _best_step(t: Target, service, canvas, budget_kbps: float) -> tuple[int, int]:
    service_short = min(service.long_side * 9 // 16, min(canvas.width, canvas.height))
    for step in LADDER:
        if LADDER.index(step) < LADDER.index(t.step):
            continue  # more than the PC can carry
        if step[1] > service.fps or (step[0] > service_short and step[0] > 480):
            continue  # more than the service takes (TikTok: 720p30)
        if STEP_KBPS[step] * 0.65 > min(budget_kbps, service.max_kbps):
            continue  # more than the upload carries
        return step
    return LADDER[-1]


def stream_rule(p: PcProfile, c: SceneCollection) -> list[Change]:
    from sprigcast.output.recorder import shrink_to
    from sprigcast.output.stream import SERVICES

    if not p.wants_stream:
        return []
    outputs = _stream_outputs(c)
    if not outputs:
        return []
    t = target(p, _encodes(p, c), c)
    canvases = {cv.id: cv for cv in c.canvases}
    changes = []
    for o, step, kbps in _plan_streams(p, c, t, _budget(p, c)):
        canvas = canvases[o.canvas]
        service = SERVICES.get(o.service or "custom", SERVICES["custom"])
        size = shrink_to(canvas.width, canvas.height, step[0])
        fps = step[1]
        now_size = o.size or (canvas.width, canvas.height)
        new_size = size or (canvas.width, canvas.height)
        now_fps = o.fps or p.extra.get("waiting_fps", {}).get(canvas.id, canvas.fps)
        name = service.label if o.service in SERVICES else (o.service or "Stream")
        # Never sharper or more bitrate than the place is set to, unless a stage was picked by hand: Optimize's own
        # pick only lowers those. The user runs every place at 720p60 4500 kbps beside TikTok LIVE Studio, and
        # Optimize raised YouTube's vertical to 1080x1920 9000 kbps (build 35, row 212). A note says what it could
        # carry instead.
        was = _cut_from(o, now_size, now_fps)  # what Optimize lowered it from, if it's still as Optimize left it
        if was is not None:
            # it may come back up to what you had (fewer places on, a faster upload test) but never past it
            cap_size, cap_kbps = (was[0], was[1]), was[3]
            if min(new_size) > min(cap_size):
                size, new_size = (None if cap_size == (canvas.width, canvas.height) else cap_size), cap_size
            if kbps > cap_kbps:
                p.extra.setdefault(HELD, []).append(f"{name} could go up to {_size_text(new_size)}, {fps} fps, "
                                                    f"{kbps} kbps")
                kbps = cap_kbps
        elif not p.extra.get(QUALITY) and (min(new_size) > min(now_size) or kbps > o.bitrate_kbps):
            p.extra.setdefault(HELD, []).append(f"{name} could go up to {_size_text(new_size)}, {fps} fps, {kbps} kbps")
            if min(new_size) > min(now_size):
                size, new_size = o.size, now_size
            kbps = min(kbps, o.bitrate_kbps)
        if (now_size, now_fps, o.bitrate_kbps) == (new_size, fps, kbps) and o.auto_bitrate:
            continue

        def apply(o=o, size=size, fps=fps, kbps=kbps, now=(*now_size, now_fps, o.bitrate_kbps), new=(*new_size, fps, kbps),
                  was=was):
            o.size, o.bitrate_kbps, o.auto_bitrate = size, kbps, True
            # Always the place's own: "same as the canvas" drifted when the canvas change queued with it was
            # lost or another garden opened, 720p at 60 fps on 2600 kbps (PC, 2026-11-19). Never above the canvas.
            o.fps = fps
            _note_cut(o, list(was) if was is not None else list(now), list(new))

        changes.append(Change("Stream", f"{name}: {_size_text(new_size)}, {fps} fps, {kbps} kbps",
                              f"{_size_text(now_size)}, {now_fps} fps, {o.bitrate_kbps} kbps", apply))
    return changes


def to_480(c: SceneCollection) -> list:
    """The streams that could go down to 480p (30 fps at most) when the processor's encoder can't keep up even on
    its lightest preset (Mike, build 11: 960x540 on ultrafast was about a quarter of his PC). Only offered: the
    picture gets softer, so the streamer says yes. Each item: (place, apply)."""
    from sprigcast.output.recorder import shrink_to

    canvases = {cv.id: cv for cv in c.canvases}
    found = []
    for o in _stream_outputs(c):
        canvas = canvases.get(o.canvas)
        if canvas is None:
            continue
        now_size = o.size or (canvas.width, canvas.height)
        size = shrink_to(*now_size, 480)
        if size is None:
            continue  # already 480p or smaller
        now_fps = o.fps or canvas.fps
        fps, kbps = min(30, now_fps), min(o.bitrate_kbps, STEP_KBPS[(480, 30)])

        # What Optimize may bring it back up to later (never past it): what it was before any cut of Optimize's.
        before = _cut_from(o, now_size, now_fps)
        was = list(before) if before is not None else [*now_size, now_fps, o.bitrate_kbps]

        def apply(o=o, size=size, fps=fps, kbps=kbps, was=was):
            o.size, o.fps, o.bitrate_kbps = size, fps, kbps
            _note_cut(o, was, [*size, fps, kbps])

        found.append((o, apply))
    return found


def _cut_from(o, now_size, now_fps) -> tuple | None:
    """(width, height, fps, kbps) Optimize lowered this place from, while it's still as Optimize left it."""
    cut = o.optimize_cut or {}
    try:
        was, left = [int(v) for v in cut["was"]], [int(v) for v in cut["set"]]
    except (KeyError, TypeError, ValueError):
        return None
    if left != [*now_size, now_fps, o.bitrate_kbps]:
        return None  # changed by hand since: yours now
    return tuple(was)


def _note_cut(o, was: list, new: list) -> None:
    """Remember what Optimize lowered a place from (optimize_cut), or forget it once it's back there."""
    lower = min(new[:2]) < min(was[:2]) or new[2] < was[2] or new[3] < was[3]
    o.optimize_cut = {"was": was, "set": new} if lower else None


def _canvas_needs(p: PcProfile, c: SceneCollection, canvas) -> int | None:
    """The frame rate this canvas's own streams and recordings ask for; None when it has neither."""
    from sprigcast.output.stream import SERVICES

    t = target(p, _encodes(p, c), c)
    streams = [o for o in _stream_outputs(c) if o.canvas == canvas.id] if p.wants_stream else []
    budget = _budget(p, c)
    steps = [_best_step(t, SERVICES.get(o.service or "custom", SERVICES["custom"]), canvas, budget) for o in streams]
    if p.wants_record and canvas.id in c.recording.canvases:
        steps.append(t.step)
    return max(fps for _, fps in steps) if steps else None


def _canvas_fps(p: PcProfile, c: SceneCollection, canvas_id: str) -> int:
    """One frame rate for every canvas that's on: 60 when anything streams or records at 60, else 30.

    Never one canvas at 30 and the other at 60 (a canvas with nothing to send kept its own 60 next to a
    horizontal one set to 30, 2026-11-19): a part shown on both would be drawn at two rates.
    """
    needs = [n for n in (_canvas_needs(p, c, cv) for cv in c.canvases if cv.enabled) if n]
    if needs:
        return max(needs)
    return next(cv for cv in c.canvases if cv.id == canvas_id).fps


def video_rule(p: PcProfile, c: SceneCollection, waiting: dict[str, int] | None = None) -> list[Change]:
    waiting = waiting or {}
    sizes = light_canvas_sizes(p, c)
    changes = []
    for canvas in c.canvases:
        if not canvas.enabled:
            continue
        fps = _canvas_fps(p, c, canvas.id)
        now = waiting.get(canvas.id, canvas.fps)
        size = sizes.get(canvas.id)
        if size:  # one row: the size and the frame rate change at the same restart
            changes.append(Change("Video", f"{canvas.id.capitalize()} canvas: {_size_text(size)}, {fps} fps, blooms "
                                  "scaled to fit (after a restart)", f"{_size_text((canvas.width, canvas.height))}, "
                                  f"{now} fps", lambda: None, fps={canvas.id: fps} if fps != now else {},
                                  size={canvas.id: size}))
        elif fps != now:
            changes.append(Change("Video", f"{canvas.id.capitalize()} canvas: {fps} fps (after a restart)",
                                  f"{now} fps", lambda: None, fps={canvas.id: fps}))
    return changes


def light_canvas_sizes(p: PcProfile, c: SceneCollection) -> dict[str, tuple[int, int]]:
    """A light PC draws its canvases at 720p: a 1080p canvas cost a Radeon R2 most of its time just to draw, with
    streams sent at 480p anyway (tester PC, 2026-11-22). Only when nothing is meant to go out above 720p."""
    from sprigcast.app.lowend import light_size

    if not p.weak_reasons:
        return {}
    quality = tuple(p.extra.get(QUALITY) or recommended_step(p, c))
    if max(quality[0], target(p, _encodes(p, c), c).step[0]) > 720:
        return {}
    sizes = {}
    for canvas in c.canvases:
        smaller = light_size(canvas.width, canvas.height) if canvas.enabled else None
        if smaller:
            sizes[canvas.id] = smaller
    return sizes


def recording_rule(p: PcProfile, c: SceneCollection) -> list[Change]:
    from sprigcast.app.lowend import LIGHT_RECORDING_KBPS

    t = target(p, _encodes(p, c), c)
    if not p.wants_record and not t.light:
        return []  # (a light PC's recordings are fitted even when Get started said "stream": a 1080p recording
        # left at 12000 kbps lost 99% of its frames on one, Dew row 175, build 32)
    r = c.recording
    recorded = [cv for cv in c.canvases if cv.enabled and cv.id in r.canvases]
    if not recorded:
        return []
    canvas_short = max(min(cv.width, cv.height) for cv in recorded)
    short = None if t.step[0] >= canvas_short else t.step[0]
    shown_short = short or canvas_short
    sized = RECORDING_KBPS.get(min(shown_short, 1080), 12000)
    # A light PC's bitrate, but never more than its size needs: 480p was set to 8000 kbps (row 175, build 33).
    kbps = min(LIGHT_RECORDING_KBPS, sized) if t.light else sized
    if short == r.short_side and kbps == r.bitrate_kbps:
        return []

    def apply():
        r.short_side, r.bitrate_kbps = short, kbps

    now = f"{r.short_side or canvas_short}p, {r.bitrate_kbps} kbps"
    return [Change("Recording", f"Recordings and replays: {shown_short}p, {kbps} kbps", now, apply)]


def _encoder_wanted(p: PcProfile, t: Target, enc: EncoderSettings) -> dict:
    wanted: dict = {"b_frames": 0, "lookahead": False}  # SprigCast's own lighter NVENC path needs both off
    if t.light:
        wanted["multipass"] = "disabled"
    wanted["preset"] = t.preset  # on x264: p2 superfast, p3 veryfast
    if not p.hardware:
        # x264 follows its own "CPU usage preset" first (output/recorder.py), so the lighter one has to be set
        # there too: Optimize said "superfast" and the recording still ran veryfast (sim PC, 2026-11-28).
        from sprigcast.output.recorder import X264_PRESETS

        wanted["x264_preset"] = X264_PRESETS[t.preset]
    return {k: v for k, v in wanted.items() if getattr(enc, k) != v}


def encoder_rule(p: PcProfile, c: SceneCollection) -> list[Change]:
    from sprigcast.app import lowend
    from sprigcast.output.recorder import X264_PRESETS, codec_short

    t = target(p, _encodes(p, c), c)
    names = {"p1": "fastest", "p2": "faster", "p3": "fast", "p4": "medium", "p5": "quality",
             "p6": "higher quality", "p7": "best quality"}

    def preset_name(preset: str) -> str:
        return X264_PRESETS[preset] if not p.hardware else names[preset]

    changes = []
    for wanted_for, enc, on in (("Stream", c.stream_encoder, p.wants_stream),
                                ("Recording", c.recording.encoder, p.wants_record or t.light)):
        wanted = _encoder_wanted(p, t, enc) if on else {}
        if on and p.cpu_encodes and lowend.to_cpu(enc, p.codec):
            wanted["encoder"] = "libx264"
        if not wanted:
            continue
        bits = [f"{preset_name(t.preset)} preset"]
        if "b_frames" in wanted or "lookahead" in wanted:
            bits.append("no B-frames or look-ahead")
        if "multipass" in wanted:
            bits.append("no multipass")

        def apply(enc=enc, wanted=wanted):
            for k, v in wanted.items():
                setattr(enc, k, v)

        if "encoder" in wanted:  # older AMD built-in graphics: the chip only draws (lowend.cpu_encodes)
            changes.append(Change("Encoder", f"{wanted_for} encoder: x264 on the CPU, the built-in graphics only "
                                  f"draws, {', '.join(bits)}",
                                  codec_short(p.codec if enc.encoder == "auto" else enc.encoder), apply))
            continue
        changes.append(Change("Encoder", f"{wanted_for} encoder ({codec_short(p.used_codec)}): {', '.join(bits)}",
                              f"{preset_name(enc.preset)} preset, {enc.b_frames} B-frames", apply))
    return changes


def recording_drive_is_hdd(p: PcProfile, c: SceneCollection) -> bool:
    """Whether recordings land on a spinning hard drive (asked once, kept in PcProfile.extra)."""
    from sprigcast.app import lowend

    if "hdd" not in p.extra:
        try:
            p.extra["hdd"] = lowend.on_hard_drive(lowend.recordings_folder(c))
        except Exception:
            p.extra["hdd"] = None
    return bool(p.extra["hdd"])


def older_rule(p: PcProfile, c: SceneCollection) -> list[Change]:
    """An older PC (a 2013 all-in-one, say): one canvas, clips only when pressed, lighter browser
    sources; recordings on a hard drive: one MKV file."""
    from sprigcast.app import lowend

    hdd = p.wants_record and recording_drive_is_hdd(p, c)
    if not p.older and not hdd:
        return []
    return [Change(group, line, now, change)
            for group, line, now, change in lowend.older_changes(c, hdd=hdd, older=p.older)]


Rule = Callable[[PcProfile, SceneCollection], list[Change]]
RULES: list[Rule] = []


def register_rule(rule: Rule) -> None:
    if rule not in RULES:
        RULES.append(rule)


for _rule in (video_rule, stream_rule, recording_rule, encoder_rule, older_rule):
    register_rule(_rule)


def headline(p: PcProfile, c: SceneCollection) -> str:
    from sprigcast.output.recorder import codec_short

    short, fps = recommended_step(p, c)
    what = f"{short}p at {fps} fps on {codec_short(p.used_codec)}"
    if p.weak_reasons:
        return machine_words(f"This PC is on the light side ({', '.join(p.weak_reasons)}). Best fit: {what}.")
    busy = measured_limits(p)[2]
    if busy:
        return f"Right now {' and '.join(busy)}. Best fit: {what}."
    return machine_words(f"This PC can handle {what}.")


def plan(p: PcProfile, c: SceneCollection, waiting_fps: dict[str, int] | None = None) -> Plan:
    p.extra["waiting_fps"] = waiting_fps or {}  # canvas frame rates already queued for the next start
    p.extra[HELD] = []
    changes: list[Change] = []
    for rule in RULES:
        try:
            changes += video_rule(p, c, waiting_fps) if rule is video_rule else rule(p, c)
        except Exception:
            log.exception("optimize rule %s failed", getattr(rule, "__name__", rule))
    notes = []
    limit = upload_note(p, c) if not p.extra.get(QUALITY) else ""
    if limit:
        notes.append(limit)
    if p.wants_stream and not p.upload_kbps:
        notes.append("Upload not tested: stream bitrates use each site's usual value. Auto bitrate lowers it if needed.")
    if p.wants_stream and not _stream_outputs(c):
        notes.append("No stream set up yet. Add one in Settings › Going Live › Destinations, then run this again.")
    held = p.extra.get(HELD) or []
    if held:
        notes.append("Kept as you set them (Optimize only lowers): " + "; ".join(held) + ". Raise them in Settings › "
                     "Stream, or pick a bigger stage here.")
    if any(o.enhanced for o in c.outputs if o.type == "stream"):
        notes.append("Enhanced Broadcasting streams are left alone: Twitch picks their settings.")
    if p.wants_stream:
        seen = history_note(p.extra.get("stream_history") or [])
        if seen:
            notes.append(seen)
    recommended = recommended_step(p, c)
    quality = tuple(p.extra.get(QUALITY) or recommended)
    if LADDER.index(quality) < LADDER.index(recommended):
        notes.insert(0, machine_words("That's more than this PC or upload suits: watch for dropped frames."))
    return Plan(headline(p, c), changes, notes, quality, recommended, site_limits(p, c, quality),
                target(p, _encodes(p, c), c).step)


def needed_kbps(short: int, fps: int) -> int:
    """The bitrate a picture this size and frame rate needs to look clean (STEP_KBPS, by its nearest step)."""
    rung = 1080 if short >= 1000 else 720 if short >= 700 else 480
    fps = 60 if fps > 40 else 30
    return STEP_KBPS.get((rung, fps)) or STEP_KBPS[(480, 30)] * (2 if fps == 60 else 1)


TOO_LITTLE = 0.65  # under this share of needed_kbps a stream looks blurry whenever the picture moves


def bitrate_too_low(short: int, fps: int, kbps: int) -> bool:
    """Whether a stream this size and frame rate is set to too little to look sharp (Zoosie, build 15: Twitch at
    1080p60 on 2,400 kbps after Optimize split the upload four ways; viewers saw it fuzzy)."""
    return kbps < TOO_LITTLE * needed_kbps(short, fps)


def fits_kbps(kbps: float) -> tuple[int, int]:
    """The best step a bitrate carries cleanly."""
    for step in LADDER:
        if STEP_KBPS[step] * TOO_LITTLE <= kbps:
            return step
    return LADDER[-1]


def step_text(step: tuple[int, int]) -> str:
    return f"{step[0]}p · {step[1]} fps"


def site_limits(p: PcProfile, c: SceneCollection, quality: tuple[int, int]) -> list[str]:
    """Streams that a site keeps below the chosen quality, e.g. "TikTok: 720p · 30 fps (its limit)"."""
    from sprigcast.output.stream import SERVICES

    if not p.wants_stream:
        return []
    canvases = {cv.id: cv for cv in c.canvases}
    t = target(p, _encodes(p, c), c)
    lines = []
    for o in _stream_outputs(c):
        if o.canvas not in canvases:
            continue
        service = SERVICES.get(o.service or "custom", SERVICES["custom"])
        step = _best_step(t, service, canvases[o.canvas], _budget(p, c))
        if step != quality:
            lines.append(f"{service.label}: {step_text(step)} (its limit)")
    return list(dict.fromkeys(lines))


# Stages and room -------------------------------------------------------------------------------

# Quality steps by name, lightest first, for the wizard's Seed-to-Bloom row.
STAGES: list[tuple[str, tuple[int, int]]] = [
    ("Seed", (480, 30)), ("Sprout", (720, 30)), ("Leaf", (1080, 30)), ("Sprig", (720, 60)), ("Bloom", (1080, 60)),
]
STAGE_NAME = {step: name for name, step in STAGES}
# Graphics-card encoders: how many pixels a second count as "full", leaving room for a game. An estimate
# from the soak tests (stream, recording and replay at 1080p60 on NVENC used a small share of the chip).
_PX_1080P60 = 1920 * 1080 * 60
_PX_720P30 = 1280 * 720 * 30
HW_ROOM = 6 * _PX_1080P60
HW_ROOM_WEAK = 3 * _PX_720P30


def _px(step: tuple[int, int]) -> float:
    short, fps = step
    return short * short * 16 / 9 * fps


def _plan_streams(p: PcProfile, c: SceneCollection, t: Target, budget: float) -> list[tuple[object, tuple[int, int], int]]:
    """Each stream's (output, step, kbps) for target `t` within `budget` kbps of video per stream.

    Streams on the same canvas at the same step get one bitrate, the lowest of theirs, so they share one
    encoder (output/shared_stream.py): YouTube follows Twitch's 6000 instead of costing a second encode at 9000.
    """
    from sprigcast.output.stream import SERVICES

    canvases = {cv.id: cv for cv in c.canvases}
    optimize_top = Target(LADDER[0], t.preset, False)
    out = []
    for o in _stream_outputs(c):
        canvas = canvases.get(o.canvas)
        if canvas is None:
            continue
        service = SERVICES.get(o.service or "custom", SERVICES["custom"])
        step = _best_step(t, service, canvas, budget)
        ideal = STEP_KBPS[step]
        if step == _best_step(optimize_top, service, canvas, float("inf")) and \
                step[0] >= service.long_side * 9 // 16:
            # the service's own best at its full size: its usual bitrate (YouTube 9000). A 720p canvas keeps
            # 720p60's 4500: Twitch got 6000 there on the Mac (build 32, row 191).
            ideal = max(ideal, service.kbps)
        kbps = max(800, int(min(ideal, budget, service.max_kbps) // 100 * 100))
        out.append((o, step, kbps))
    shared: dict[tuple, int] = {}
    for o, step, kbps in out:
        if not getattr(o, "enhanced", False):
            key = (o.canvas, step)
            shared[key] = min(kbps, shared.get(key, kbps))
    return [(o, step, shared.get((o.canvas, step), kbps)) for o, step, kbps in out]


def stream_steps(p: PcProfile, c: SceneCollection, step: tuple[int, int],
                 budget: float = float("inf")) -> list[tuple[object, tuple[int, int], int]]:
    """Each stream at `step` (or its site's limit): (output, its step, kbps), the same as Apply would set."""
    if not p.wants_stream:
        return []
    return _plan_streams(p, c, Target(step, "p5", False), budget)


def room(p: PcProfile, c: SceneCollection, step: tuple[int, int]) -> tuple[int, int | None]:
    """How full this quality makes the PC and the upload, in percent (upload None when untested).

    100% on the PC means the most SprigCast should take next to a game: on x264 the CPU share the
    wizard allows, on a graphics-card encoder an estimate of its pixel rate.
    """
    streams = stream_steps(p, c, step, _budget(p, c))
    # Places on one canvas at one step and bitrate share an encoder: they cost the PC once (the gauge read
    # three places as three encoders, 83% on a PC that was carrying them at a few percent, 2026-11-19).
    steps = [s for _, s, _ in {(o.canvas, s, k): (o, s, k) for o, s, k in streams}.values()]
    if p.wants_record:
        steps += [step] * sum(1 for cv in c.canvases if cv.enabled and cv.id in c.recording.canvases)
    cpu_in_use = float(p.extra.get(BUSY) or 0) / 100
    if p.hardware:
        full = HW_ROOM_WEAK if p.weak_reasons else HW_ROOM
        pc = sum(_px(s) for s in steps) / full
    else:
        weak = bool(p.weak_reasons)
        ms = (p.x264_ms_720 or 12.0) * (0.7 if weak else 1.0)
        share = SOFTWARE_DRAWING_SHARE if software_drawn(p) else 1.0
        cost = sum(_cpu_cost(ms, s) for s in steps)  # of the whole CPU
        pc = cost / ((CPU_BUDGET_WEAK if weak else CPU_BUDGET) * share)
        # x264 adds its work to what the CPU already does: a PC 50% busy with 40% more to encode is nearly full,
        # where the larger of the two said "50%" (user 2026-12-03: nothing told to streamers may mislead).
        pc = max(pc, (cpu_in_use + cost) / CPU_FULL)
    # Never less than what is in use right now: "26% used" on a PC at 93% said there was room that isn't there.
    in_use = max(cpu_in_use, float(p.extra.get(GPU_BUSY) or 0) / 100)
    pc = max(pc, in_use)
    upload = None
    usable = usable_upload(p)
    if usable and p.wants_stream:
        sent = sum(k + c.stream_encoder.audio_kbps for _, _, k in streams)
        upload = round(100 * sent / usable)
    return round(100 * pc), upload


def step_down_recording(c: SceneCollection, codec: str = "") -> list[str]:
    """After a recording that lost most of its frames: the next one a whole step lighter. One rung smaller (1080p
    to 720p to 480p to 360p) with that size's bitrate, and the encoder one preset faster. A preset alone took a 1080p
    recording from 99% missing to 98% (Ubuntu VM, build 32, row 175). Returns what changed, in words."""
    from sprigcast.output.encoder_load import make_lighter

    r = c.recording
    recorded = [cv for cv in c.canvases if cv.enabled and cv.id in r.canvases]
    canvas_short = max((min(cv.width, cv.height) for cv in recorded), default=1080)
    now = min(r.short_side or canvas_short, canvas_short)
    done = []
    smaller = next((rung for rung in RECORDING_RUNGS if rung < now), None)
    if smaller is not None:
        r.short_side = smaller
        r.bitrate_kbps = min(r.bitrate_kbps, RECORDING_KBPS[smaller])
        done.append(f"{smaller}p at {r.bitrate_kbps} kbps")
    if make_lighter(c, ["recording"], {"recording": codec}):
        done.append("a faster preset")
    return done
