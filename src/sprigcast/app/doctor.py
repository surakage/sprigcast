"""Stream doctor: checks keys, upload, GPU, audio and sources before you go live, and says what to fix.

`examine()` is pure: it turns a `Checkup` (everything the doctor looked at) into findings, one sentence
each, worst first. The dialog gathers the checkup, listening to the mics for a few seconds first.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from sprigcast.core import systems
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, pop_look, theme
from sprigcast.app.card import CardWindow, keep_on_screen, screen_room
from sprigcast.app.destinations import problem
from sprigcast.app.names import from_a_plugin, plugin_trouble
from sprigcast.core.scene import SceneCollection
from sprigcast.output.stream import SERVICES
from sprigcast.core.lang import tr, tt

LEVELS = {"bad": 0, "warning": 1, "info": 2, "good": 3}
COLOURS = {"bad": theme.BAD, "warning": theme.WARN, "info": theme.INFO, "good": theme.ACCENT}
LISTEN_SECONDS = 3.0
SILENT_DB = -50.0  # a mic that never peaks above this while you talk is probably the wrong device
CLIPPING_DB = -1.0
LOW_DISK_GB = 10.0
# Statuses that are fine, by how they start (any case). paused: asleep while off screen (#87); listening,
# loading, getting: a plugin listening, or getting what it needs ready.
OK_STATUSES = ("ok", "idle", "starting", "capturing", "waiting", "paused", "listening", "loading", "getting")


@dataclass
class Finding:
    level: str  # "bad" | "warning" | "info" | "good"
    area: str  # "Keys", "Upload", "Encoder", "GPU", "Audio", "Sources", "Disk"
    text: str  # one sentence: what is wrong and what to do
    # A one-click fix, when there is one: (button words, what it does). Its card shows the button.
    act: tuple[str, Callable[[], None]] | None = field(default=None, compare=False)

    @property
    def title(self) -> str:
        """What's wrong, short: the part before the first colon."""
        head, _, _ = self.text.partition(": ")
        return head

    @property
    def fix(self) -> str:
        """What to do about it: the part after the first colon, capitalised (empty if none)."""
        _, _, tail = self.text.partition(": ")
        return tail[:1].upper() + tail[1:]


@dataclass
class LastStream:
    """How a destination's previous stream went, saved when it ends."""

    kbps: float  # what actually went out
    network_pct: float  # share of the time spent waiting to upload
    loss_pct: float  # frames dropped
    encode_pct: float  # encoding time as a share of the frame budget
    bitrate_kbps: int = 0  # the bitrate setting it ran with; lowering it below this clears the advice

    @classmethod
    def of(cls, streamer) -> LastStream | None:
        st = streamer.stats()
        running = max(1e-6, time.monotonic() - streamer.started_at)
        if not st["frames"]:
            return None
        return cls(kbps=streamer.bytes_out * 8 / 1000 / running, network_pct=st["network_pct"],
                   loss_pct=st["dropped_pct"], encode_pct=100 * st["encode_ms"] / max(1e-6, st["budget_ms"]),
                   bitrate_kbps=int(getattr(streamer, "bitrate_kbps", 0)))


@dataclass
class Checkup:
    collection: SceneCollection
    has_key: Callable[[str | None], bool]
    codec: str = "h264_nvenc"
    render_fps: float | None = None  # from the engine's last Stats, None before the first
    render_ms: float | None = None
    gpu_pct: float | None = None  # None when nvidia-smi isn't there
    loudest: dict[str, float] = field(default_factory=dict)  # audio source id -> loudest peak (dBFS) heard
    heard_at: dict[str, float] = field(default_factory=dict)  # audio source id -> when it was last heard (monotonic)
    now: float | None = None  # monotonic time of heard_at (None: now)
    statuses: dict[str, str] = field(default_factory=dict)  # source id -> engine status line
    last_streams: dict[str, LastStream] = field(default_factory=dict)  # output id -> previous stream
    free_gb: float | None = None  # in the recordings folder
    recording_kbps: int | None = None  # what a recording writes a second at its settings (None: unknown)
    recording_planned: bool = False
    upload_kbps: int | None = None  # what the upload carries (Optimize's test, or what a clean stream carried)
    # source id -> (the size its device delivers, the size the source uses); filled for cameras and capture cards
    camera_sizes: dict[str, tuple[tuple[int, int], tuple[int, int]]] = field(default_factory=dict)
    busy_apps: list[tuple[str, float]] | None = None  # other programs' CPU, (name, % of the whole PC); None: not asked
    unreachable: list[str] = field(default_factory=list)  # places whose server wouldn't connect (output/preflight.py)
    # (what, seconds): what has had Python draw the picture next to the native engine (render/engine.py slow_drawing)
    slow_drawing: tuple[str, float] | None = None
    slow_sources: dict[str, float] = field(default_factory=dict)  # source id -> ms per picture, drawn less often
    # (source id, changes): a mixer change made for you (a one-click fix), saved like the mixer's own
    set_sound: Callable[[str, dict], None] | None = None
    # (source id, settings changes): a source's settings changed for you (a one-click fix), saved and reopened
    set_source: Callable[[str, dict], None] | None = None
    weak: list[str] = field(default_factory=list)  # why this is a weak or older PC (lowend.weak_now), [] when not


class PeakWatch:
    """Remembers each audio source's loudest peak over the last few seconds."""

    def __init__(self, window: float = LISTEN_SECONDS):
        self.window = window
        self._peaks: dict[str, deque[tuple[float, float]]] = {}

    def feed(self, levels: dict[str, tuple[float, float]], now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        oldest = now - self.window
        for sid, (peak, _rms) in levels.items():
            history = self._peaks.get(sid)
            if history is None:
                history = self._peaks[sid] = deque()
            history.append((now, peak))
            while history[0][0] < oldest:
                history.popleft()

    def loudest(self) -> dict[str, float]:
        return {sid: max(p for _, p in h) for sid, h in self._peaks.items() if h}


def examine(c: Checkup) -> list[Finding]:
    """Everything worth knowing before going live, worst first."""
    found: list[Finding] = []
    found += _keys(c)
    found += _upload(c)
    found += _encoder(c)
    found += _audio(c)
    found += _sources(c)
    small: set[str] = set()
    soft = _undersized_cards(c, small)
    found += _oversized(c, small)  # a card read too small isn't told to send less as well (Dew, build 18)
    found += soft
    found += _busy(c)
    found += _slow_drawing(c)
    found += _slow_sources(c)
    found += [Finding("warning", tr("Places"), tr(line)) for line in c.unreachable]
    from sprigcast.app.garden_check import disk_low, recording_hours

    # By how long a recording fits at its settings: a fixed 10 GB is 20 minutes at 70 Mbps and 9 hours at 2.5.
    hours = recording_hours(c.free_gb, c.recording_kbps)
    if c.recording_planned and disk_low(c.free_gb, hours):
        if hours is not None:
            found.append(Finding("warning", tr("Disk"), tr("{free_gb} GB free holds about {minutes} minutes of recording at your settings: clear some space or pick another folder in Settings → Recording.", free_gb=format(c.free_gb, '.1f'), minutes=format(hours * 60, '.0f'))))
        else:
            found.append(Finding("warning", tr("Disk"), tr("Only {free_gb} GB free for recordings: clear some space or pick another folder in Settings → Recording.", free_gb=format(c.free_gb, '.1f'))))
    if not any(f.level in ("bad", "warning") for f in found):
        # Only what was looked at: with no stream measured yet, the upload wasn't checked.
        if c.last_streams or c.upload_kbps:
            line = tr("Everything checks out: keys, upload, GPU, audio and sources look good.")
        else:
            line = tr("Everything checks out: keys, GPU, audio and sources look good.")
        found.insert(0, Finding("good", tr("All"), line))
    return sorted(found, key=lambda f: LEVELS[f.level])


def headline(findings: list[Finding]) -> str:
    """The verdict in a few words: ready, or how many things to fix or check."""
    bad = sum(1 for f in findings if f.level == "bad")
    warn = sum(1 for f in findings if f.level == "warning")
    if bad:
        fix = tr("{bad} things to fix", bad=bad) if bad > 1 else tr("1 thing to fix")
        return fix + (tr(", {warn} to check", warn=warn) if warn else "")
    if warn:
        return tr("{warn} things to check", warn=warn) if warn > 1 else tr("1 thing to check")
    return tr("Ready to go live")


def overall(findings: list[Finding]) -> str:
    worst = findings[0].level if findings else "good"
    return "good" if worst == "info" else worst


def _label(output) -> str:
    return SERVICES.get(output.service or "custom", SERVICES["custom"]).label


def _keys(c: Checkup) -> list[Finding]:
    outputs = [o for o in c.collection.outputs if o.type == "stream" and o.enabled]
    if not outputs:
        return [Finding("warning", tr("Keys"), tr("No destination is switched on: switch one on from the Destinations card."))]
    found = []
    for o in outputs:
        why = problem(o, c.collection, c.has_key)
        if why:
            found.append(Finding("bad", tr("Keys"), tr("{value} {value2}: fix it in its settings on the Destinations card.", value=_label(tr(o)), value2=why.lower())))
        service = SERVICES.get(o.service or "custom", SERVICES["custom"])
        if not o.ignore_recommendations and not o.enhanced and o.bitrate_kbps > service.max_kbps:
            found.append(Finding("info", tr("Keys"), tr("{label} caps the bitrate at {max_kbps} kbps: your {bitrate_kbps} kbps will be lowered to that.", label=service.label, max_kbps=service.max_kbps, bitrate_kbps=o.bitrate_kbps)))
    return found


def _upload(c: Checkup) -> list[Finding]:
    found = []
    for o in c.collection.outputs:
        if o.type != "stream" or not o.enabled:
            continue
        last = c.last_streams.get(o.id)
        if last is None or (last.bitrate_kbps and o.bitrate_kbps < last.bitrate_kbps):
            continue  # never measured, or already lowered since
        if last.loss_pct > 1 and last.network_pct > 50:
            suggest = int(max(1000, last.kbps * 0.8) // 500 * 500)
            found.append(Finding("bad", tr("Upload"), tr("Last stream to {value} dropped {loss_pct}% because the upload couldn't keep up: lower its bitrate to about {suggest} kbps.", value=_label(tr(o)), loss_pct=format(last.loss_pct, '.0f'), suggest=suggest)))
        elif last.network_pct > 50:
            found.append(Finding("warning", tr("Upload"), tr("Last stream to {value} was close to your upload limit: lower its bitrate a little for headroom.", value=_label(tr(o)))))
        elif last.loss_pct > 1 and last.encode_pct > 60:
            found.append(Finding("bad", tr("Encoder"), tr("Last stream to {value} dropped {loss_pct}% because encoding was too slow: lower its resolution or frame rate.", value=_label(tr(o)), loss_pct=format(last.loss_pct, '.0f'))))
    found += _all_places(c)
    found += _shared_higher(c)
    found += _too_little(c)
    if not c.last_streams and any(o.enabled and o.type == "stream" for o in c.collection.outputs):
        found.append(Finding("info", tr("Upload"), tr("No stream measured yet: a short test stream lets the doctor "
                                               "check your upload (Twitch has a bandwidth test mode in its settings).")))
    return found


def _too_little(c: Checkup) -> list[Finding]:
    """A place set to too little bitrate for its size and frame rate looks blurry whenever the picture moves: Twitch
    at 1080p60 on 2,400 kbps (Zoosie, build 15). Says what fixes it: more bitrate where the upload carries it, else
    a size and frame rate the bitrate carries."""
    from sprigcast.app.optimize import (
        bitrate_too_low,
        fits_kbps,
        needed_kbps,
        step_text,
    )

    outputs = [o for o in c.collection.outputs if o.type == "stream" and o.enabled and not o.enhanced]
    canvases = {cv.id: cv for cv in c.collection.canvases}
    audio = c.collection.stream_encoder.audio_kbps
    found = []
    for o in outputs:
        canvas = canvases.get(o.canvas)
        if canvas is None:
            continue
        size = o.size or (canvas.width, canvas.height)
        short, fps = min(size), o.fps or canvas.fps
        if not bitrate_too_low(short, fps, o.bitrate_kbps):
            continue
        need = min(needed_kbps(short, fps), SERVICES.get(o.service or "custom", SERVICES["custom"]).max_kbps)
        share = c.upload_kbps / len(outputs) - audio if c.upload_kbps else 0
        if share >= need:
            fix = tr("raise it to about {need} kbps (your upload carries that)", need=need)
        else:
            step = fits_kbps(max(o.bitrate_kbps, share))
            fix = tr("send {step} instead, or raise the bitrate to about {need} kbps if your upload allows",
                     step=step_text(step), need=need)
        found.append(Finding("warning", tr("Bitrate"), tr(
            "{label} sends {short}p at {fps} fps on {kbps} kbps, which looks blurry when the picture moves: {fix}.",
            label=_label(o), short=short, fps=fps, kbps=o.bitrate_kbps, fix=fix)))
    return found


def planned_kbps(collection: SceneCollection) -> int:
    """What every place that's on sends together, sound included. Enhanced Broadcasting counts its cap (or
    its fallback bitrate when Twitch decides)."""
    audio = collection.stream_encoder.audio_kbps
    total = 0
    for o in collection.outputs:
        if o.type == "stream" and o.enabled:
            video = o.enhanced_max_kbps if o.enhanced and o.enhanced_max_kbps else o.bitrate_kbps
            total += video + audio
    return total


def usable_upload(settings) -> int | None:
    """The upload to check against: the test's result with headroom, or what a clean stream carried."""
    from sprigcast.app.optimize import MEASURED, UPLOAD_SHARE, load_proven

    try:
        measured = int(settings.value(MEASURED, 0) or 0)
    except (TypeError, ValueError):
        measured = 0
    best = max(int(measured * UPLOAD_SHARE), load_proven(settings))
    return best or None


def _shared_higher(c: Checkup) -> list[Finding]:
    """A place that shares an encoder goes out at that encoder's bitrate, the highest of the group's: set at 4500 next
    to one at 6000, it sent 6000 (PC live 2026-11-21: four places at 5400-6000 with 4500 wanted)."""
    from types import SimpleNamespace

    from sprigcast.output.shared_stream import bitrate_groups

    by_canvas: dict[tuple, list] = {}
    for o in c.collection.outputs:
        if o.type != "stream" or not o.enabled or o.enhanced:
            continue
        service = SERVICES.get(o.service or "custom", SERVICES["custom"])
        kbps = o.bitrate_kbps if o.ignore_recommendations else min(o.bitrate_kbps, service.max_kbps)
        by_canvas.setdefault((o.canvas, o.size, o.fps), []).append(
            SimpleNamespace(bitrate_kbps=kbps, max_kbps=service.max_kbps, auto_bitrate=o.auto_bitrate, output=o))
    found = []
    for targets in by_canvas.values():
        for kbps, _auto, members in bitrate_groups(targets):
            lower = [m for m in members if m.bitrate_kbps < kbps]
            if lower and len(members) > 1:
                names = ", ".join(f"{_label(tr(m.output))} ({m.bitrate_kbps} kbps)" for m in lower)
                found.append(Finding("warning", tr("Upload"), tr("{names} share{value} one encoder with a place set higher, so {value2} out at {kbps} kbps: set the same bitrate on these places to send what you chose.", names=names, value='s' if len(lower) == 1 else '', value2='it goes' if len(lower) == 1 else 'they go', kbps=kbps)))
    return found


def _all_places(c: Checkup) -> list[Finding]:
    """Multistreaming: each place alone may fit, but together they share one upload."""
    if not c.upload_kbps:
        return []
    total = planned_kbps(c.collection)
    places = sum(1 for o in c.collection.outputs if o.type == "stream" and o.enabled)
    if total <= c.upload_kbps:
        return []
    many = f"Your {places} places add up to" if places > 1 else "This stream needs"
    fix = ("lower their bitrates or go live to fewer places" if places > 1 else "lower its bitrate")
    level = "bad" if total > c.upload_kbps * 1.25 else "warning"
    return [Finding(level, tr("Upload"), tr("{many} {value} Mbps and your upload carries about {value2} Mbps: {fix}.", many=many, value=format(total / 1000, '.1f'), value2=format(c.upload_kbps / 1000, '.1f'), fix=fix))]


def _encoder(c: Checkup) -> list[Finding]:
    found = []
    if c.codec == "libx264":
        # Info, not a warning: many PCs have no graphics-card encoder at all, and a CPU that keeps up is fine (the
        # encoder watch says when it doesn't). "Update the driver" told those PCs to fix what isn't broken.
        if sys.platform.startswith("linux"):  # (Lichen, Ubuntu build 21) no driver updates to chase on Linux
            found.append(Finding("info", tr("Encoder"), tr("Your CPU does the encoding, as no graphics-card encoder is "
                                                    "working: on Linux that takes NVIDIA's own driver (Ubuntu: Additional "
                                                    "Drivers), or VA-API for Intel and AMD graphics.")))
        else:
            found.append(Finding("info", tr("Encoder"), tr("Your CPU does the encoding, as no graphics-card encoder is "
                                                    "working: if your graphics card has one, updating its driver may bring it back.")))
    target = max((cv.fps for cv in c.collection.canvases if cv.enabled), default=60)
    from sprigcast.app import lowend

    cpu = c.codec == "libx264" or c.collection.stream_encoder.encoder == "libx264"
    if lowend.fps_too_high(target, cpu, c.weak):  # before going live: a stream that can't keep up is choppy throughout
        found.append(Finding("bad", tr("Frame rate"), tr("{target} fps is too much for this PC: with {why} and the CPU "
                                                         "encoding, set the canvas to {fps} fps in Settings › Canvas, or "
                                                         "press Optimize.", target=target, why=", ".join(c.weak),
                                                         fps=lowend.LIGHT_FPS)))
    if c.render_fps is not None and c.render_fps < 0.9 * target:
        found.append(Finding("bad", tr("GPU"), tr("The preview runs at {render_fps} of {target} fps: close games or heavy apps, or lower the canvas frame rate.", render_fps=format(c.render_fps, '.0f'), target=target)))
    elif c.render_ms is not None and c.render_ms > 0.7 * 1000 / target:
        found.append(Finding("warning", tr("GPU"), tr("Drawing a frame takes {render_ms} of {value} ms: there is little room left, so hide sources you don't need.", render_ms=format(c.render_ms, '.1f'), value=format(1000 / target, '.1f'))))
    if c.gpu_pct is not None and c.gpu_pct > 90:
        found.append(Finding("warning", tr("GPU"), tr("Your graphics card is {gpu_pct}% busy, SprigCast included: a game or browser may slow the stream down.", gpu_pct=format(c.gpu_pct, '.0f'))))
    return found


def _audio(c: Checkup) -> list[Finding]:
    found = []
    sources = [s for s in c.collection.sources if s.kind in ("audio_input", "audio_output", "app_audio")]
    from sprigcast.app import ready

    mics = ready.mics(sources)  # not a capture card's own sound
    if not mics:
        found.append(Finding("info", tr("Audio"), tr("No microphone added: add one with + in the Audio Mixer if you talk.")))
    for s in sources:
        if s.settings.get("muted"):
            if s.kind == "audio_input":
                found.append(Finding("warning", tr("Audio"), tr("{name} is muted in the mixer: click its speaker to unmute.", name=s.name)))
            continue
        peak = c.loudest.get(s.id)
        if peak is None:
            continue
        if peak >= CLIPPING_DB:
            found.append(Finding("warning", tr("Audio"), tr(systems.on_windows("{name} is clipping: lower its fader or the gain in Windows.", "{name} is clipping: lower its fader or the gain in the system's sound settings."), name=s.name),
                                 act=_lower_level(c, s, peak)))
        elif s in mics and ready.mic_state(s, c.heard_at, c.now or time.monotonic(), c.loudest) == ready.QUIET:
            # Not "heard nothing" while Garden check says "Mic heard": both ask ready.mic_state (sweep #25).
            found.append(Finding("warning", tr("Audio"), tr(systems.on_windows("{name} hasn't heard anything in the last two minutes: check it's the right device and not muted in Windows.", "{name} hasn't heard anything in the last two minutes: check it's the right device and not muted in the system's sound settings."), name=s.name)))
    return found


LEVEL_HEADROOM_DB = 3.0  # Fix Level leaves the loudest peak this far under 0 dB
LOWEST_FADER_DB = -60.0


def _lower_level(c: Checkup, source, peak: float):
    """Fix Level for a clipping sound: its fader down by its peak plus LEVEL_HEADROOM_DB (Mikedog151's mic at +7 dB,
    export 2026-12-09-1754: the warning said what to do, but not by how much, and nothing did it)."""
    if c.set_sound is None:
        return None
    step = round(max(0.0, peak) + LEVEL_HEADROOM_DB, 1)

    def lower() -> None:
        now = float(source.settings.get("volume_db", 0.0) or 0.0)
        c.set_sound(source.id, {"volume_db": round(max(LOWEST_FADER_DB, now - step), 1)})

    return tr("Lower by {db} dB", db=format(step, "g")), lower


def plain_why(status: str) -> str:
    """A source's status for the brackets of a finding: no "error:" in front, no error number, and no colon (a
    finding's title ends at its first colon; "Mic isn't working (error" was all that showed, tester row 83)."""
    import re

    why = re.sub(r"^(error|unavailable):\s*", "", status.strip(), flags=re.IGNORECASE)
    why = re.sub(r"\[(Errno|WinError) -?\d+\]\s*", "", why)
    why = why.replace(": ", ", ").strip(" .")
    if "invalid device" in why.lower():
        return "the device can't be opened"
    return why or "no reason given"


def _sources(c: Checkup) -> list[Finding]:
    found = []
    for s in c.collection.sources:
        status = c.statuses.get(s.id)
        if status == "No page set":  # an empty browser source shows nothing: a note, not a reason to stop
            found.append(Finding("info", tr("Sources"), tr("{name} has no page yet: it shows nothing until you add one.", name=s.name)))
            continue
        if status == "no file":  # an empty media source waits for a file (a raid clip, cleared on end): idle
            found.append(Finding("info", tr("Sources"), tr("{name} has no file yet: it shows nothing until one is set.", name=s.name)))
            continue
        if status and "isn't on " in status and status.endswith(" yet"):  # Linux, macOS: not built there yet
            found.append(Finding("warning", tr("Sources"), tr("{name} is left out: {value}.", name=s.name, value=status.removeprefix('unavailable: '))))
            continue
        if status and "needs Windows" in status:  # nothing to plug in: this Windows is too old for it
            found.append(Finding("bad", tr("Sources"), tr(systems.on_windows("{name} doesn't work on this Windows ({value}): remove it in Sources.", "{name} doesn't work on this system ({value}): remove it in Sources."), name=s.name, value=status.removeprefix('unavailable: '))))
            continue
        if status and status.startswith("Sound plays on desktop"):  # a page's note, not a problem
            continue
        if status and status.startswith("Reloaded itself: "):  # fixed on its own: worth knowing, nothing to do
            found.append(Finding("info", tr("Web pages"), tr("{name} stopped working and SprigCast loaded it again on its own ({why}).", name=s.name, why=tr(status.removeprefix('Reloaded itself: ')))))
            continue
        if status == "Page helper keeps stopping":  # every page is blank: one line for all of them
            if not any(f.area == tr("Web pages") for f in found):
                found.append(Finding("bad", tr("Web pages"), tr("Web pages can't show: SprigCast's page helper keeps stopping as it starts. Restart SprigCast, and send a report if it keeps happening.")))
            continue
        if status and status.startswith("Video can't play"):  # the page works; one video on it can't play
            what = "it's H.264 (MP4), which the page engine can't play yet" if "H.264" in status else \
                "its format isn't supported"
            found.append(Finding("warning", tr("Sources"), tr("{name}: a video on its page can't play ({what}). The rest of the page still shows.", name=s.name, what=what)))
            continue
        if status and not status.lower().startswith(OK_STATUSES) and from_a_plugin(getattr(s, "kind", "")):
            if plugin_trouble(status):
                found.append(Finding("warning", tr("Sources"), tr("{name} needs a look ({value}): open it in Sources.", name=s.name, value=plain_why(status))))
            continue
        if status and not status.lower().startswith(OK_STATUSES):
            found.append(Finding("bad", tr("Sources"), tr("{name} isn't working ({value}): check it's plugged in or open, or edit it in Sources.", name=s.name, value=plain_why(status))))
    return found


OVERSIZED = 2.5  # a device delivering this many times the pixels its source uses gets a hint (1440p for 720p: 4)


def _oversized(c: Checkup, skip: set[str] = frozenset()) -> list[Finding]:
    """A capture device sending a much bigger picture than its source uses: every picture is taken in whole and
    shrunk, for nothing (the PC's HD60 X sent 2560x1440 for a 1280x720 source, 2026-11-21)."""
    found = []
    for s in c.collection.sources:
        given, used = c.camera_sizes.get(s.id) or ((0, 0), (0, 0))
        if s.id in skip:
            continue
        if min(*given, *used) <= 0 or given[0] * given[1] < OVERSIZED * used[0] * used[1]:
            continue
        smaller = " or ".join(f"{p}p" for p in (1080, 720) if min(used) <= p < min(given)) or f"{min(used)}p"
        found.append(Finding("info", tr("Sources"), tr("{name} sends {value} x {value2} for a {value3} x {value4} source: set the device or console to output {smaller}.", name=s.name, value=given[0], value2=given[1], value3=used[0], value4=used[1], smaller=smaller)))
    return found


def _undersized_cards(c: Checkup, flagged: set[str] | None = None) -> list[Finding]:
    """A capture card asked for a smaller picture than it's drawn at in what's sent: blown up, soft and smeared
    however high the bitrate (Mikedog151: "fifine Video Capture" read at 640x480 on a 1280x720 canvas, 2026-12-16
    "not crystal clear compared to OBS"). Only capture cards, on a bloom on air: a small camera corner is fine."""
    from sprigcast.output.picture_log import UPSCALED, flat_items
    from sprigcast.sources.camera import is_capture_card

    cards = {s.id: s for s in c.collection.sources
             if s.kind == "camera" and is_capture_card(str((s.settings or {}).get("name") or s.name))}
    if not cards:
        return []
    sizes = {}
    for sid, s in cards.items():
        used = (c.camera_sizes.get(sid) or (None, None))[1]
        if not used:
            used = (int((s.settings or {}).get("width", 1280)), int((s.settings or {}).get("height", 720)))
        sizes[sid] = used
    found, said = [], set()
    for canvas in c.collection.canvases:
        scene_id = c.collection.active_scenes.get(canvas.id)
        if not canvas.enabled or not scene_id:
            continue
        try:
            items = [(i, k) for i, k in flat_items(c.collection, c.collection.scene(scene_id)) if i.source in cards]
        except KeyError:
            continue
        out = canvas.output_size()
        for item, k in items:
            sid = item.source
            sx, sy = item.picture_scale(sizes[sid])
            up = max(abs(sx), abs(sy)) * k * min(out[0] / max(1, canvas.width), out[1] / max(1, canvas.height))
            if sid in said or up < UPSCALED:
                continue
            said.add(sid)
            if flagged is not None:
                flagged.add(sid)
            w, h = sizes[sid]
            bigger = "1920 x 1080" if max(out) > 1280 else "1280 x 720 or 1920 x 1080"
            act = None
            if c.set_source is not None:
                from sprigcast.sources.camera import card_cover_size

                want = card_cover_size(out)
                act = (tr("Use {w} x {h}", w=want[0], h=want[1]),
                       lambda sid=sid, want=want: c.set_source(sid, {"width": want[0], "height": want[1]}))
            found.append(Finding("warning", tr("Sources"), tr("{name} is read at {w} x {h} but filled into a {ow} x {oh} picture, so it looks soft and smeared: set its Size to {bigger}.", name=cards[sid].name, w=w, h=h, ow=out[0], oh=out[1], bigger=bigger), act=act))
    return found


SLOW_LASTS_S = 10.0  # Python drawing next to the native engine this long is worth saying (a screenshot is a blink)
PASSING = ("a picture asked for", "a transition")  # over by themselves in a moment


def _slow_drawing(c: Checkup) -> list[Finding]:
    """Part of the picture drawn by Python next to the native engine, the way a filter window once made every
    preview lag (2026-11-30): it only showed in the log. Said in plain words, with what to close."""
    if c.slow_drawing is None:
        return []
    why, seconds = c.slow_drawing
    if seconds < SLOW_LASTS_S or why in PASSING:
        return []
    canvases = {canvas.id for canvas in c.collection.canvases}
    if why in ("the sprig open in Build", "Build's edited bloom"):
        text = tr("Build makes SprigCast work harder while it's open: close Build before you go live.")
    elif why.startswith("view:"):
        text = tr("A projector or preview window makes SprigCast work harder: close the ones you don't need while live.")
    elif why in canvases:
        text = tr("The {canvas} canvas makes SprigCast work harder than it should: restart SprigCast, and send a report from Help if this stays.", canvas=why)
    else:
        text = tr("Part of the picture makes SprigCast work harder than it should: restart SprigCast, and send a report from Help if this stays.")
    return [Finding("warning", tr("PC"), text)]


def _slow_sources(c: Checkup) -> list[Finding]:
    """Sources so slow to draw that they're drawn every 2nd-4th frame (render/engine.py _charge)."""
    names = {s.id: s.name for s in c.collection.sources}
    return [Finding("info", tr("Sources"), tr("{name} is slow to draw ({ms} ms a picture), so it moves less smoothly: turn off a filter on it or make it smaller.", name=names[sid], ms=format(ms, '.0f')))
            for sid, ms in sorted(c.slow_sources.items(), key=lambda kv: -kv[1]) if sid in names]


def _busy(c: Checkup) -> list[Finding]:
    """Other programs using a lot of the CPU right now: Windows' own jobs that can wait, then anything heavy."""
    from sprigcast.app import busy_pc

    apps = c.busy_apps or []
    jobs = busy_pc.background_jobs(apps)
    found = [Finding("warning", tr("PC"), busy_pc.job_message(name, pct)) for name, pct in jobs]
    named = {name for name, _pct in jobs}
    found += [Finding("info", tr("PC"), tr("{name} is using {pct}% of the CPU: close it if the stream doesn't need it.", name=name, pct=format(pct, '.0f')))
              for name, pct in apps if name not in named and pct >= busy_pc.HEAVY_PCT]
    return found


# Gathering ---------------------------------------------------------------------


_nvml = None  # (library, device handles) once NVML is up; False if it can't be used


def _nvml_load() -> float | None:
    """GPU busy % straight from the NVIDIA driver's NVML library, in this process. None if unavailable.

    Much cheaper than starting nvidia-smi (a whole new process, which itself loads NVML) every few seconds.
    """
    global _nvml
    import ctypes

    if _nvml is None:
        _nvml = False
        try:
            lib = ctypes.WinDLL("nvml.dll") if sys.platform == "win32" else ctypes.CDLL("libnvidia-ml.so.1")
            if lib.nvmlInit_v2() != 0:
                return None
            count = ctypes.c_uint()
            if lib.nvmlDeviceGetCount_v2(ctypes.byref(count)) != 0:
                return None
            handles = []
            for i in range(count.value):
                h = ctypes.c_void_p()
                if lib.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) == 0:
                    handles.append(h)
            if handles:
                _nvml = (lib, handles)
        except (OSError, AttributeError):
            return None
    if not _nvml:
        return None

    class Utilization(ctypes.Structure):
        _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

    lib, handles = _nvml
    best = None
    for h in handles:
        u = Utilization()
        if lib.nvmlDeviceGetUtilizationRates(h, ctypes.byref(u)) == 0:
            best = max(best or 0.0, float(u.gpu))
    return best


_MAC_BUSY = re.compile(r'"(?:Device Utilization %|GPU Activity\(%\))"\s*=\s*(\d+)')
_MAC_UTIL = re.compile(r'"Device Utilization %"\s*=\s*(\d+)')


def _mac_chip_busy(text: str) -> list[int]:
    """A chip's "Device Utilization %" when it has one (what Activity Monitor's GPU History shows, smoothed by
    macOS); "GPU Activity(%)" only when it doesn't. On a 2018 MacBook Pro's AMD 555X, GPU Activity jumps between 0
    and 100 within seconds whatever is drawn while Device Utilization sits at 13-19%: SprigCast said "graphics card
    at 98%" and cut the previews to 15 a second on a card doing a fifth of that (Maple and Oak, 0.6 build 5)."""
    util = _MAC_UTIL.findall(text)
    return [int(v) for v in (util or _MAC_BUSY.findall(text))]


def mac_gpu_load(ioreg_text: str | None = None) -> float | None:
    """How busy a Mac's graphics are, in percent: the busiest graphics chip's own figure, as Activity Monitor's GPU
    History shows it (macOS keeps it on each IOAccelerator; no special rights needed). Garden Check showed "GPU,
    all apps" with no number on the Mac (Bramble, build 41, 2026-12-04): this was Windows and NVIDIA only."""
    if ioreg_text is None:
        ioreg_text = _mac_cards_from_engine()
    if ioreg_text is None:
        try:
            ioreg_text = subprocess.run(["/usr/sbin/ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator"],
                                        capture_output=True, text=True, timeout=2).stdout
        except (OSError, subprocess.SubprocessError):
            return None
    global mac_cards
    cards = mac_card_loads(ioreg_text or "")
    mac_cards = cards
    found = [pct for _name, pct in cards]
    return float(min(100, max(found))) if found else None


def _mac_cards_from_engine() -> str | None:
    """ioreg's IOAccelerator figures read by the engine library in this process (sc_mac_gpu_cards), or None to start
    ioreg. Starting ioreg forks SprigCast's whole Python process, and each fork held the engine's frame thread up: 28
    of 28 late frames in a minute came right after one, every few seconds, worse as memory grew (Maple, build 18,
    2018 MacBook Pro). SPRIGCAST_GPU_LOAD_BY_IOREG=1 starts ioreg as before."""
    import os

    if sys.platform != "darwin" or os.environ.get("SPRIGCAST_GPU_LOAD_BY_IOREG"):
        return None
    try:
        import ctypes

        from sprigcast import sprigcore

        lib = sprigcore._media_lib()
        if lib is None or not hasattr(lib, "sc_mac_gpu_cards"):
            return None
        fn = lib.sc_mac_gpu_cards
        fn.restype, fn.argtypes = ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]
        buf = ctypes.create_string_buffer(8192)
        if fn(buf, len(buf)) <= 0:
            return None  # nothing read: ioreg says what it can
        return buf.value.decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 (only a reading: ioreg as before)
        return None


mac_cards: list[tuple[str, int]] = []  # each graphics chip's load at the last read: the "by card" log lines


def mac_card_loads(ioreg_text: str) -> list[tuple[str, int]]:
    """(chip, busy %) for each IOAccelerator in `ioreg -c IOAccelerator` output. A 2018 MacBook Pro has two (Intel
    UHD 630 and AMD 555X); its log said "graphics card at 100% ... by card: unknown" on a quiet Mac, then "only 8%
    used" (Maple, 0.6 build 3), so the log now says which chip read what."""
    out: list[tuple[str, int]] = []
    for block in re.split(r"(?m)^[ |]*\+-o ", ioreg_text)[1:]:
        name = block.split(None, 1)[0] if block.strip() else "?"
        found = _mac_chip_busy(block)
        if found:
            out.append((_mac_chip_name(name.removesuffix("Accelerator") or name), min(100, max(found))))
    if not out:  # not ioreg's tree shape: just the figures
        out = [("graphics", min(100, v)) for v in _mac_chip_busy(ioreg_text)]
    # One chip can have more than one accelerator: the AMD card was listed twice under its driver's name, "by card:
    # AMDRadeonX4000_AMDBaffinGraphics 81%, AMDRadeonX4000_AMDBaffinGraphics 100%, Intel 0%" (Maple, build 9).
    merged: dict[str, int] = {}
    for chip, pct in out:
        merged[chip] = max(pct, merged.get(chip, 0))
    return list(merged.items())


def _mac_chip_name(driver: str) -> str:
    """A graphics chip's plain name from its driver's ("AMDRadeonX4000_AMDBaffinGraphics" -> "AMD Radeon")."""
    low = driver.lower()
    for key, plain in (("amd", "AMD Radeon"), ("intel", "Intel"), ("nvidia", "NVIDIA"), ("agx", "Apple"),
                       ("apple", "Apple")):
        if low.startswith(key) or f"_{key}" in low:
            return plain
    return driver


def linux_gpu_load(drm: Path = Path("/sys/class/drm")) -> float | None:
    """AMD graphics on Linux say how busy they are in a file (gpu_busy_percent); others (Intel) don't, and NVIDIA's
    tools are tried after this."""
    found = []
    for f in drm.glob("card[0-9]*/device/gpu_busy_percent"):
        try:
            found.append(float(f.read_text().strip()))
        except (OSError, ValueError):
            continue
    return min(100.0, max(found)) if found else None


def gpu_load() -> float | None:
    """GPU utilisation in percent, or None when it can't be read.

    Windows' own counters first (any card, almost free); NVIDIA's NVML and nvidia-smi only if those
    aren't there.
    """
    from sprigcast.app.gpu_usage import windows_gpu_load

    if sys.platform == "darwin":
        return mac_gpu_load()
    if sys.platform.startswith("linux"):
        load = linux_gpu_load()
        if load is not None:
            return load
    load = windows_gpu_load()
    if load is not None:
        return load
    load = _nvml_load()
    if load is not None or _nvml:
        return load
    exe = shutil.which("nvidia-smi")
    if exe is None:
        return None
    try:
        from sprigcast.core.processes import run_light

        out = run_light([exe, "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=2,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0)
        return max(float(v) for v in out.stdout.split() if v.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def free_space_gb(folder: Path) -> float | None:
    try:
        existing = folder if folder.exists() else Path(folder.anchor or Path.home())
        return shutil.disk_usage(existing).free / 2**30  # GB as Explorer counts them (GiB)
    except OSError:
        return None


def save_last_streams(settings, streamers) -> None:
    """Remember how each destination's stream went (QSettings "doctor/last_streams")."""
    saved = load_last_streams(settings)
    for _, st in streamers:
        last = LastStream.of(st)
        if last is not None and getattr(st, "output_id", None):  # bandwidth tests count: that's what they're for
            saved[st.output_id] = last
    settings.setValue("doctor/last_streams", json.dumps({k: vars(v) for k, v in saved.items()}))


def load_last_streams(settings) -> dict[str, LastStream]:
    try:
        raw = json.loads(str(settings.value("doctor/last_streams", "{}") or "{}"))
        return {k: LastStream(**v) for k, v in raw.items()}
    except (ValueError, TypeError):
        return {}


# Dialog -------------------------------------------------------------------------


AREA_ICONS = {"Keys": "key", "Upload": "upload", "Encoder": "gear", "GPU": "monitor", "Audio": "mic", "Sources": "camera",
              "Disk": "disk", "PC": "monitor", "Places": "broadcast", "All": "leaf"}  # drawn by app/icons.py
BADGES = {"bad": "✕", "warning": "!", "good": "✓", "checking": "…"}
SUBTITLES = {
    "bad": "Fix the red ones before you go live.",
    "warning": "You can go live, but these may cause trouble.",
    "good": "Keys, upload, GPU, audio and sources all look good.",
    "checking": "Say something into your mic so the doctor can hear it.",
}
ONE_SUBTITLE = {
    "bad": "Fix this before you go live.",
    "warning": "You can go live, but this may cause trouble.",
}
# (V1 pass, user 2026-12-03) the same sizes as every V1 pop-up, in px: the verdict 22 px and heavy, names 14 px
# bold, the fix under each in the label colour (never the faded grey), and an area chip that reads.
STYLE = f"""
QFrame#doctorHeader {{ background: {theme.SECTION}; border: 1px solid {theme.SECTION_EDGE}; border-radius: 18px; }}
QFrame#doctorCard {{ background: {theme.SECTION}; border: 1px solid {theme.SECTION_EDGE}; border-radius: 14px; }}
QLabel#doctorTitle {{ font-size: {pop_look.TITLE_PX}px; font-weight: 900; }}
QLabel#doctorSub, QLabel#cardFix {{ {pop_look.NOTE} }}
QLabel#cardTitle {{ {pop_look.NAME} }}
QLabel#chip {{ color: {theme.TEXT_BRIGHT}; background: {theme.RAISED}; border: 1px solid {theme.BUTTON_EDGE};
              border-radius: 9px; padding: 1px 9px; font-size: 12px; font-weight: 800; }}
QLabel#sectionLabel {{ color: {theme.TEXT_BRIGHT}; font-size: {theme.SECTION_TITLE_PX}px; font-weight: 800; }}
QProgressBar {{ background: {theme.RAISED}; border: none; border-radius: 2px; max-height: 4px; }}
QProgressBar::chunk {{ background: {theme.ACCENT}; border-radius: 2px; }}
"""


class DoctorDialog(CardWindow):
    """Listens for a few seconds, then shows a verdict header and a card per finding."""

    def __init__(self, gather: Callable[[], Checkup], parent: QWidget | None = None, listen: float = LISTEN_SECONDS):
        super().__init__("Stream Doctor", parent)
        self.setStyleSheet(STYLE)
        self.card.setMinimumWidth(560)
        self._gather, self._listen = gather, listen
        self.findings: list[Finding] = []
        root = QVBoxLayout(self.card)
        root.setContentsMargins(18, 18, 18, 16)
        root.setSpacing(12)
        # (sweep #25, Q2) the pop-up's own name and the red ×, like every other V1 pop-up
        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        title_row.addWidget(pop_look.title("Stream Doctor"))
        title_row.addStretch(1)
        self.close_x = QPushButton()
        self.close_x.setToolTip(tt("Close"))
        self.close_x.setAccessibleName(tt("Close"))
        self.close_x.setCursor(Qt.CursorShape.PointingHandCursor)
        theme.make_cross(self.close_x, 30, red=True)
        self.close_x.setAutoDefault(False)  # never Enter's button: Done is
        self.close_x.clicked.connect(self.reject)
        title_row.addWidget(self.close_x)
        root.addLayout(title_row)

        header = QFrame()
        header.setObjectName("doctorHeader")
        # (No drop shadow: blurred in software on every paint, and the busy bar inside it repaints all the
        # while it listens; the first paint was most of the 96 ms the doctor took to open on the PC, 2026-11-18.)
        top = QHBoxLayout(header)
        top.setContentsMargins(16, 14, 16, 14)
        top.setSpacing(14)
        self.badge = QLabel()
        self.badge.setFixedSize(56, 56)
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(4)
        self.headline = QLabel()
        self.headline.setObjectName("doctorTitle")
        self.subtitle = QLabel()
        self.subtitle.setObjectName("doctorSub")
        self.subtitle.setWordWrap(True)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        words.addWidget(self.headline)
        words.addWidget(self.subtitle)
        words.addWidget(self.busy)
        top.addLayout(words, 1)
        from sprigcast.app.empty import ArtPicture

        self.sloth = ArtPicture("happy", 84, height=84)  # puzzled with a loose vine for trouble, waving when all good
        self.sloth.hide()
        top.addWidget(self.sloth, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(header)

        holder = QWidget()
        holder.setStyleSheet("background: transparent")
        self.rows = QVBoxLayout(holder)
        self.rows.setContentsMargins(2, 0, 2, 2)
        self.rows.setSpacing(8)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # cards wrap instead
        self.scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.scroll.viewport().setStyleSheet("background: transparent")
        self.scroll.setWidget(holder)
        root.addWidget(self.scroll, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.again = pop_look.button("↻  Check again")  # (Dew's V1 check) the same size as Done
        self.again.clicked.connect(self.start)
        done = pop_look.button("Done", pop_look.GO_PILL)
        done.setDefault(True)
        done.clicked.connect(self.accept)
        buttons.addWidget(self.again)
        buttons.addWidget(done)
        root.addLayout(buttons)
        self.start()

    def _set_verdict(self, level: str, title: str) -> None:
        colour = COLOURS.get(level, theme.ACCENT)
        self.badge.setText(tr(BADGES[level]))
        self.badge.setStyleSheet(
            f"background: qradialgradient(cx:0.35, cy:0.3, radius:0.9, stop:0 {QColor(colour).lighter(125).name()},"
            f" stop:1 {colour}); color: {theme.ACCENT_TEXT}; border-radius: 28px; font-size: 24pt; font-weight: 800;"
        )
        self.headline.setText(tr(title))
        self.headline.setStyleSheet(f"color: {colour if level != 'checking' else theme.TEXT_BRIGHT}")
        sub = SUBTITLES[level]
        if level in ("bad", "warning") and sum(f.level == level for f in self.findings) == 1:
            sub = ONE_SUBTITLE[level]  # "1 thing to check" over "these may cause trouble" read wrong (sweep #25)
        self.subtitle.setText(tr(sub))
        self.busy.setVisible(level == "checking")
        self.sloth.setVisible(level in ("bad", "warning", "good"))
        if level in ("bad", "warning", "good"):
            self.sloth.set_art("happy" if level == "good" else "trouble")

    def start(self) -> None:
        self.again.setEnabled(False)
        self.scroll.setVisible(False)
        self._set_verdict("checking", "Checking…")
        self._clear_rows()
        # Who has the CPU, looked up while the doctor listens (two looks a second apart, off this thread).
        from sprigcast.app import busy_pc
        from sprigcast.core import workers

        self._busy = workers.run(lambda: busy_pc.heavy_apps(limit=5, with_use=True), name="doctor-busy")
        QTimer.singleShot(int(self._listen * 1000), self, self.finish)  # not after the window is closed

    def finish(self) -> None:
        checkup = self._gather()
        busy = getattr(self, "_busy", None)
        if checkup.busy_apps is None and busy is not None and busy.done() and busy.exception() is None:
            checkup.busy_apps = busy.result()
        self.findings = examine(checkup)
        self._set_verdict(overall(self.findings), headline(self.findings))
        self._clear_rows()
        problems = [f for f in self.findings if f.level in ("bad", "warning")]  # the header covers all-clear
        tips = [f for f in self.findings if f.level == "info"]
        for f in problems:
            self.rows.addWidget(_finding_card(f))
        if tips:
            label = QLabel(tt("Good to know"))
            label.setObjectName("sectionLabel")
            self.rows.addSpacing(4)
            self.rows.addWidget(label)
            for f in tips:
                self.rows.addWidget(_finding_card(f))
        self.rows.addStretch(1)
        self.scroll.setVisible(bool(problems or tips))
        self.again.setEnabled(True)
        holder = self.scroll.widget()
        holder.adjustSize()
        wanted = min(520, holder.layout().totalHeightForWidth(max(500, self.scroll.viewport().width())))
        # Never past the free part of a small screen (92% of it, as fit_window): the findings came in after the
        # window was fitted, and its 520 px list made it 774 tall on a 768 screen, its bottom and Close off the edge
        # (Mac pictures at a 1024 x 768 size, 2026-12-04). The rest of the list scrolls inside.
        room = screen_room(self)
        if room is not None and not room.isEmpty():
            around = max(0, self.height() - (self.scroll.height() if self.scroll.isVisible() else 0))
            wanted = min(wanted, round(room.height() * 0.92) - around)
        self.scroll.setMinimumHeight(max(80, wanted))
        self.adjustSize()
        keep_on_screen(self)
        QTimer.singleShot(0, self, lambda: keep_on_screen(self))  # and once its new height has reached the screen

    def _clear_rows(self) -> None:
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()


def _finding_card(f: Finding) -> QWidget:
    colour = COLOURS[f.level]
    card = QFrame()
    card.setObjectName("doctorCard")
    card.setStyleSheet(f"QFrame#doctorCard {{ background: {theme.SECTION}; border: 1px solid {theme.SECTION_EDGE};"
                       f" border-left: 4px solid {colour}; border-radius: 14px; }}")
    layout = QHBoxLayout(card)
    layout.setContentsMargins(14, 10, 12, 10)
    layout.setSpacing(12)
    icon = QLabel()
    icon.setPixmap(icons.pixmap(AREA_ICONS.get(f.area, "dot"), colour, 16))
    icon.setFixedSize(34, 34)
    icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
    icon.setStyleSheet(f"background: {QColor(colour).darker(260).name()}; border: 1px solid {colour};"
                       " border-radius: 17px;")
    layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
    words = QVBoxLayout()
    words.setSpacing(2)
    title = QLabel(tr(f.title))
    title.setObjectName("cardTitle")
    title.setWordWrap(True)
    title.setMinimumWidth(340)  # so wrapped lines get their full height
    title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    words.addWidget(title)
    if f.fix:
        fix = QLabel(tr(f.fix))
        fix.setObjectName("cardFix")
        fix.setWordWrap(True)
        fix.setMinimumWidth(340)
        fix.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        words.addWidget(fix)
    layout.addLayout(words, 1)
    if f.act is not None:
        words_, run = f.act
        fix_button = pop_look.button(words_)  # (plain: green is Done, Save, Add and Send)

        def fixed() -> None:
            run()
            fix_button.setText(tr("Done"))
            fix_button.setEnabled(False)

        fix_button.clicked.connect(fixed)
        # (Dew, build 19) under the words, not beside them: beside, the words' width and the button pushed the area
        # chip off the card's right edge
        words.addSpacing(6)
        words.addWidget(fix_button, 0, Qt.AlignmentFlag.AlignLeft)
    chip = QLabel((tr(f.area) if f.area != "All" else tr("All clear")))
    chip.setObjectName("chip")
    layout.addWidget(chip, 0, Qt.AlignmentFlag.AlignTop)
    return card
