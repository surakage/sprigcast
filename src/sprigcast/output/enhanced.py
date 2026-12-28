"""Twitch Enhanced Broadcasting (multitrack video).

How it works, following Amazon IVS's public "multitrack video broadcast software integration"
guide and OBS Studio's implementation (both GPL-compatible references; this is a fresh Python
version for SprigCast):

1. Before going live, POST a description of this PC (GPU, CPU, memory, Windows version) and the
   canvases to Twitch's GetClientConfiguration endpoint, authenticated with the stream key.
2. Twitch answers with the qualities ("encoder configurations") to send: size, frame rate,
   bitrate and encoder settings for each, which canvas each comes from (index 0 = horizontal,
   1 = vertical for dual-format streams), the audio settings and the ingest URL.
3. Encode every quality at once with keyframes at the same instants, and send them over one
   Enhanced RTMP connection: the first quality as a classic FLV video track, the rest as
   multitrack packets with a track id. FFmpeg's FLV muxer (FFmpeg 8+) writes exactly that layout.
4. Before every keyframe on every track, add "broadcast performance metrics" (BPM): three small
   SEI messages with timestamps and frame counters. Twitch disconnects streams without them.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone

log = logging.getLogger(__name__)

TWITCH_CONFIG_URL = "https://ingest.twitch.tv/api/v3/GetClientConfiguration"
SCHEMA_VERSION = "2025-01-25"
CLIENT_NAME = "sprigcast"
REQUEST_TIMEOUT = 5  # seconds, like OBS
# Sending the vertical canvas to Twitch too (dual format), when the place's "Additional canvas" is set. The one
# try on 2026-11-21 dropped seven times in its first two minutes: it went through Python's own FLV muxer, which
# wrote the vertical as a second classic video stream ("more than one video stream"), with every place encoding
# 1080p at 267 ms a frame. The engine now packs and sends Enhanced streams itself (writer.cpp ESend), every
# quality after the first as a multitrack track, as the two horizontal qualities have gone out since.
# SPRIGCAST_TWITCH_VERTICAL=0 turns it off again (the row hides, a saved choice is kept but not used).
VERTICAL_ENV = "SPRIGCAST_TWITCH_VERTICAL"


def vertical_allowed() -> bool:
    """Whether Twitch Enhanced may send the vertical canvas too (see VERTICAL_ENV)."""
    return os.environ.get(VERTICAL_ENV, "").strip() != "0"


def sends_vertical(output) -> bool:
    """This place's Twitch Enhanced stream carries the vertical canvas too."""
    return bool(getattr(output, "enhanced", False) and getattr(output, "enhanced_vertical", False)
                and vertical_allowed())


class EnhancedError(Exception):
    """Going live with Enhanced Broadcasting isn't possible right now; worded for the user."""


# This PC ---------------------------------------------------------------------------------


def _gpus_windows() -> list[dict]:
    """Display adapters from the registry: model, PCI ids, video memory and driver version.

    This is the same information OBS reads through DXGI. The driver version is the Windows form
    (for example 32.0.15.6094), which is also what DXGI reports.
    """
    import winreg

    gpus = []
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
        for i in range(64):
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            if not sub.isdigit():
                continue
            try:
                with winreg.OpenKey(root, sub) as key:
                    values = {}
                    for name in ("DriverDesc", "DriverVersion", "MatchingDeviceId", "HardwareInformation.qwMemorySize",
                                 "HardwareInformation.MemorySize"):
                        try:
                            values[name] = winreg.QueryValueEx(key, name)[0]
                        except OSError:
                            pass
            except OSError:
                continue
            match = re.search(r"VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})", str(values.get("MatchingDeviceId", "")), re.I)
            if not match or "DriverDesc" not in values:
                continue  # virtual adapters (remote desktop, Microsoft Basic Display) have no PCI ids
            memory = values.get("HardwareInformation.qwMemorySize") or values.get("HardwareInformation.MemorySize") or 0
            if isinstance(memory, bytes):
                memory = int.from_bytes(memory[:8], "little")
            gpus.append({
                "model": str(values["DriverDesc"]),
                "vendor_id": int(match.group(1), 16),
                "device_id": int(match.group(2), 16),
                "dedicated_video_memory": int(memory),
                "shared_system_memory": 0,
                "driver_version": str(values.get("DriverVersion", "")),
            })
    # Discrete NVIDIA first: that's the GPU SprigCast encodes on.
    gpus.sort(key=lambda g: (g["vendor_id"] != 0x10DE, -g["dedicated_video_memory"]))
    return gpus


def _windows_version() -> dict:
    import winreg

    info = {"name": "Windows", "version": platform.version(), "build": 0, "release": "", "revision": "0"}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
            def read(name, default=""):
                try:
                    return winreg.QueryValueEx(key, name)[0]
                except OSError:
                    return default

            build = int(read("CurrentBuildNumber", "0") or 0)
            info["build"] = build
            info["release"] = str(read("DisplayVersion" if build > 19041 else "ReleaseId", ""))
            info["revision"] = str(read("UBR", 0))
            major, minor = read("CurrentMajorVersionNumber", 10), read("CurrentMinorVersionNumber", 0)
            info["version"] = f"{major}.{minor}"
    except OSError:
        pass
    return info


_PROCESSOR: list[str] = []  # platform.processor(), asked once: on Windows it's a WMI query (~0.3 s)


def processor_name() -> str:
    """The processor's name, kept for the run. Asked on the warm-up worker at start (warm_this_pc), so going live
    doesn't freeze the window while Windows looks it up (Dew, build 50: 0.3 s at stream start)."""
    if not _PROCESSOR:
        _PROCESSOR.append(platform.processor() or "")
    return _PROCESSOR[0]


# Macs (Maple, Mac build 21, 2026-12-19: the 24/7 stream wants Twitch's vertical from a Mac). Twitch's Enhanced
# Broadcasting takes Macs with an Apple chip, where the chip is the CPU and the graphics in one (Apple's vendor id,
# device 0); Intel Macs aren't on its list. SPRIGCAST_TRY_ENHANCED=1 asks Twitch anyway, to test an Intel Mac hidden.
APPLE_VENDOR = 0x106B
MAC_RELEASES = {11: "Big Sur", 12: "Monterey", 13: "Ventura", 14: "Sonoma", 15: "Sequoia", 26: "Tahoe"}
INTEL_MAC = "Twitch's Enhanced Broadcasting works on Macs with an Apple chip. This Mac has an Intel chip."


_CHIP: list[bool] = []  # asked once a run (sysctl)


def apple_chip(machine: str | None = None) -> bool:
    if machine is not None:
        return machine.lower() in ("arm64", "aarch64")
    if not _CHIP:
        from sprigcast import update_unix

        _CHIP.append(update_unix._apple_chip())  # an arm64 Mac, also when SprigCast runs under Rosetta
    return _CHIP[0]


def mac_offer(machine: str | None = None, environ=None) -> str:
    """"" when this Mac can ask Twitch for Enhanced Broadcasting, else why not (said where the switch would be)."""
    environ = os.environ if environ is None else environ
    if apple_chip(machine) or environ.get("SPRIGCAST_TRY_ENHANCED") == "1":
        return ""
    return INTEL_MAC


def _mac_system(version: str | None = None) -> dict:
    version = version or platform.mac_ver()[0] or "0"
    try:
        major = int(version.split(".")[0])
    except ValueError:
        major = 0
    return {"name": "macOS", "version": version, "release": MAC_RELEASES.get(major, "unknown"), "build": 0,
            "revision": "0", "bits": 64, "arm": apple_chip(), "armEmulation": False}


def _mac_gpus(chip: str) -> list[dict]:
    """The graphics Twitch is told about: on an Apple chip the chip itself; on an Intel Mac (tried by hand) the
    chips IOKit lists, by name."""
    if apple_chip():
        return [{"model": chip or "Apple", "vendor_id": APPLE_VENDOR, "device_id": 0}]
    try:
        from sprigcast.app import lowend

        names = lowend.gpu_names_shown()
    except Exception:  # noqa: BLE001 (no names: Twitch is told none)
        names = []
    vendors = {"intel": 0x8086, "amd": 0x1002, "radeon": 0x1002, "nvidia": 0x10DE}
    return [{"model": n, "vendor_id": next((v for k, v in vendors.items() if k in n.lower()), 0), "device_id": 0}
            for n in names]


def capabilities() -> dict:
    """What GetClientConfiguration wants to know about this PC."""
    import psutil

    cpu = {
        "physical_cores": psutil.cpu_count(logical=False) or os.cpu_count() or 1,
        "logical_cores": psutil.cpu_count(logical=True) or os.cpu_count() or 1,
    }
    try:
        freq = psutil.cpu_freq()
        if freq and freq.max:
            cpu["speed"] = int(freq.max)
    except Exception:
        pass
    name = processor_name()
    if name:
        cpu["name"] = name
    memory = psutil.virtual_memory()
    caps: dict = {"cpu": cpu, "memory": {"total": int(memory.total), "free": int(memory.available)}}
    machine = platform.machine().lower()
    system = {"version": platform.version(), "name": platform.system(), "build": 0, "release": platform.release(),
              "revision": "0", "bits": 64 if platform.architecture()[0] == "64bit" else 32,
              "arm": machine.startswith(("arm", "aarch")), "armEmulation": False}
    if platform.system() == "Windows":
        system.update(_windows_version())
        try:
            gpus = _gpus_windows()
            for gpu in gpus:
                gpu["shared_system_memory"] = int(memory.total) // 2  # Windows lets a GPU borrow half of RAM
            caps["gpu"] = gpus
        except OSError as exc:
            log.warning("could not read the GPU list: %s", exc)
    elif platform.system() == "Darwin":
        system = _mac_system()
        from sprigcast.app import lowend

        chip = lowend.cpu_name()  # "Apple M2 Pro"; platform.processor() says only "arm" there
        if chip:
            cpu["name"] = chip
        if apple_chip():
            cpu.pop("speed", None)  # an Apple chip doesn't report one
        caps["gpu"] = _mac_gpus(chip)
    caps["system"] = system
    return caps


# The request and the answer -------------------------------------------------------------


@dataclass
class CanvasInfo:
    width: int
    height: int
    fps: int
    out_size: tuple[int, int] | None = None  # the place's own size (1280x720 of a 1080p canvas): none bigger is sent


def place_size(size, canvas) -> tuple[int, int] | None:
    """The place's own size when it is smaller than its canvas (even on both sides), else None."""
    if not size:
        return None
    w, h = int(size[0]) // 2 * 2, int(size[1]) // 2 * 2
    return (w, h) if 0 < w <= canvas.width and 0 < h <= canvas.height and (w, h) != (canvas.width, canvas.height) else None


def extra_size(size, main, extra) -> tuple[int, int] | None:
    """The size the additional (vertical) canvas goes out at: the place's own size carried over, its short side
    the same as the place's, its shape the vertical canvas's own. A Twitch place at 720p sent the vertical at
    1080x1920 because only the horizontal canvas took the place's size (live 2026-11-23: the user streams 720p60
    everywhere). None when the place has no size of its own or it isn't smaller than the vertical canvas."""
    own = place_size(size, main)
    if own is None:
        return None
    short = min(own)
    long_side, short_side = max(extra.width, extra.height), min(extra.width, extra.height)
    if short >= short_side:
        return None
    scaled = round(long_side * short / short_side / 2) * 2
    return (short, scaled) if extra.height > extra.width else (scaled, short)


def asked_line(request: dict) -> str:
    """What SprigCast told Twitch, for the log (no key): "canvas 0 1280x720@60 of 1920x1080, canvas 1 ...;
    at most 4 tracks, bandwidth auto". The canvases told weren't in the log (stream review 2026-11-23)."""
    prefs = request.get("preferences", {})
    parts = []
    for i, c in enumerate(prefs.get("canvases", [])):
        fps = c.get("framerate", {})
        rate = fps.get("numerator", 0) / max(1, fps.get("denominator", 1)) if isinstance(fps, dict) else fps
        parts.append(f"canvas {i} {c.get('width')}x{c.get('height')}@{rate:g} of {c.get('canvas_width')}x"
                     f"{c.get('canvas_height')}")
    tracks = prefs.get("maximum_video_tracks")
    bps = prefs.get("maximum_aggregate_bitrate")
    kbps = int(bps) // 1000 if bps else 0
    return (", ".join(parts) or "no canvases") + (f"; at most {tracks} tracks" if tracks else "") + \
        (f", {kbps} kbps at most" if kbps else ", bandwidth auto")


LIGHT_TRACKS = 2  # qualities a canvas asks Twitch for when the place leaves it on Auto


def build_request(stream_key: str, canvases: list[CanvasInfo], version: str, *,
                  max_tracks: int | None = None, max_bitrate_kbps: int | None = None) -> dict:
    """The JSON body for GetClientConfiguration. canvases[0] is the main (horizontal) canvas."""
    preferences: dict = {
        "vod_track_audio": False,
        "composition_gpu_index": 0,
        "audio_samples_per_sec": 48000,
        "audio_channels": 2,
        "audio_max_buffering_ms": 960,
        "audio_fixed_buffering": False,
        "canvases": [
            # width x height: the size sent at most (the place's, when it is set smaller than its canvas: a place
            # at 720p got 1080p qualities, each made and encoded for nothing the user asked for).
            {"width": (c.out_size or (c.width, c.height))[0], "height": (c.out_size or (c.width, c.height))[1],
             "canvas_width": c.width, "canvas_height": c.height,
             "framerate": {"numerator": c.fps, "denominator": 1}}
            for c in canvases
        ],
    }
    if max_tracks:
        preferences["maximum_video_tracks"] = int(max_tracks)
    if max_bitrate_kbps:
        preferences["maximum_aggregate_bitrate"] = int(max_bitrate_kbps) * 1000
    return {
        "service": "IVS",
        "schema_version": SCHEMA_VERSION,
        "authentication": stream_key,
        "client": {"name": CLIENT_NAME, "version": version, "supported_codecs": ["h264"]},
        "capabilities": capabilities(),
        "preferences": preferences,
    }


@dataclass
class TrackConfig:
    canvas_index: int
    width: int
    height: int
    fps: int
    bitrate_kbps: int
    keyint_sec: int
    encoder: str  # FFmpeg encoder name
    options: dict[str, str]
    max_b_frames: int
    settings: dict = field(default_factory=dict, repr=False)  # Twitch's own, so the options can be made again


@dataclass
class EnhancedConfig:
    tracks: list[TrackConfig]
    server: str  # rtmp(s)://host/app
    key: str  # stream key plus query (clientConfigId, bandwidthtest)
    audio_kbps: int = 160
    audio_channels: int = 2
    config_id: str = ""
    warning: str = ""  # shown to the user, streaming continues
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def url(self) -> str:
        return f"{self.server.rstrip('/')}/{self.key}"

    def describe(self) -> str:
        return ", ".join(f"{t.width}×{t.height}@{t.fps} {t.bitrate_kbps} kbps" for t in self.tracks)


def _plain(html_text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html_text or "")).strip()


def _fps(value) -> int:
    if isinstance(value, dict) and value.get("numerator"):
        return max(1, round(value["numerator"] / max(1, value.get("denominator", 1))))
    return 0


def engine_sends() -> bool:
    """Whether the engine packs and sends Enhanced Broadcasting (writer.cpp ESend): only it sends HEVC. The sender
    thread here (eflv.py) knows H.264 alone."""
    try:
        from sprigcast import sprigcore

        if os.environ.get("SPRIGCAST_NO_NATIVE_ESEND") or not sprigcore.use_native_media():
            return False
        lib = sprigcore._media_lib()
        return lib is not None and hasattr(lib, "sc_esend_open")
    except Exception:
        return False


def _encoder(kind: str, codec: str) -> str:
    """OBS encoder ids in the answer ("obs_nvenc_h264_tex", "obs_nvenc_hevc_tex", "jim_nvenc", "obs_x264") → FFmpeg
    encoders. HEVC is used when this PC's NVENC makes it: Twitch asked HEVC for the vertical canvas's quality and
    got H.264 (PC test, 2026-11-23). Without it, or for AV1, the track falls back to H.264."""
    kind = (kind or "").lower()
    if "nvenc" in kind and "hevc" in kind:
        from sprigcast.output.recorder import encoder_works

        if engine_sends() and encoder_works("hevc_nvenc"):
            return "hevc_nvenc"
        return codec if codec.startswith("h264") else "h264_nvenc"
    if "nvenc" in kind and "av1" not in kind:
        return "h264_nvenc"
    if "videotoolbox" in kind or kind.startswith("com.apple"):  # an Apple chip's encoder (OBS's ids name it)
        if "hevc" in kind:
            from sprigcast.output.recorder import encoder_works

            if engine_sends() and encoder_works("hevc_videotoolbox"):
                return "hevc_videotoolbox"
        return "h264_videotoolbox"
    if "x264" in kind:
        return "libx264"
    return codec  # fall back to whatever SprigCast picked (NVENC when it works)


def encoder_options(encoder: str, settings: dict, bitrate_kbps: int) -> dict[str, str]:
    """Translate OBS-style encoder settings from the answer into FFmpeg options."""
    rate = {"maxrate": f"{bitrate_kbps}k", "bufsize": f"{bitrate_kbps}k"}
    if encoder in ("h264_nvenc", "hevc_nvenc"):
        profile = str(settings.get("profile") or ("main" if encoder == "hevc_nvenc" else "high"))
        if encoder == "hevc_nvenc" and profile not in ("main", "main10", "rext"):
            profile = "main"
        options = {
            "preset": str(settings.get("preset2") or "p5"),
            "tune": str(settings.get("tune") or "hq"),
            "rc": "cbr" if str(settings.get("rate_control", "CBR")).upper() == "CBR" else "vbr",
            "profile": profile,
            "no-scenecut": "1",  # keyframes only where we put them, so every track lines up
            "forced-idr": "1",
            **rate,
        }
        if options["rc"] == "cbr":
            options["cbr_padding"] = "1"  # filler data: still scenes still send the bitrate
        multipass = str(settings.get("multipass") or "")
        if multipass in ("qres", "fullres", "disabled"):
            options["multipass"] = multipass
        if settings.get("lookahead"):
            options["rc-lookahead"] = "16"
        if settings.get("psycho_aq", True):
            options["spatial-aq"] = "1"
        return options
    if encoder != "libx264":  # AMD, Intel or Media Foundation: SprigCast's own CBR options for that encoder
        from sprigcast.core.scene import EncoderSettings
        from sprigcast.output.recorder import video_options

        profile = str(settings.get("profile") or "high")
        enc = EncoderSettings(rate_control="cbr", b_frames=0,
                              profile=profile if profile in ("high", "main", "baseline") else "high")
        return video_options(encoder, enc, bitrate_kbps)
    return {"preset": "veryfast", "profile": str(settings.get("profile") or "high"), "nal-hrd": "cbr",
            "sc_threshold": "0", **rate}


def parse_config(data: dict, user_key: str, fallback_codec: str, bandwidth_test: bool = False,
                 use_rtmps: bool = False) -> EnhancedConfig:
    """Turn GetClientConfiguration's answer into tracks and an ingest URL. Raises EnhancedError."""
    status = data.get("status") or {}
    result = str(status.get("result", "success")).lower()
    message = _plain(status.get("html_en_us", ""))
    if result == "error":
        raise EnhancedError(message or "Twitch refused Enhanced Broadcasting for this setup.")
    encoders = data.get("encoder_configurations") or []
    if not encoders:
        raise EnhancedError(message or "Twitch didn't send any stream qualities.")

    tracks = []
    for entry in encoders:
        settings = entry.get("settings") or {}
        kbps = int(settings.get("bitrate") or 0)
        if not kbps or not entry.get("width") or not entry.get("height"):
            raise EnhancedError("Twitch sent a quality SprigCast doesn't understand.")
        encoder = _encoder(entry.get("type", ""), fallback_codec)
        tracks.append(TrackConfig(
            canvas_index=int(entry.get("canvas_index", 0)),
            width=int(entry["width"]),
            height=int(entry["height"]),
            fps=_fps(entry.get("framerate")),
            bitrate_kbps=kbps,
            keyint_sec=int(settings.get("keyint_sec") or 2),
            encoder=encoder,
            options=encoder_options(encoder, settings, kbps),
            max_b_frames=int(settings.get("bf", 2) if settings.get("bf") is not None else 2),
            settings=dict(settings),
        ))

    endpoints = [e for e in data.get("ingest_endpoints") or [] if str(e.get("protocol", "")).upper().startswith("RTMP")]
    wanted = [e for e in endpoints if (str(e.get("protocol", "")).upper() == "RTMPS") == use_rtmps] or endpoints
    if not wanted:
        raise EnhancedError("Twitch didn't send a server to stream to.")
    endpoint = wanted[0]
    template = str(endpoint.get("url_template", ""))
    server = template.split("/{stream_key}")[0]
    key = str(endpoint.get("authentication") or user_key)

    meta = data.get("meta") or {}
    config_id = str(meta.get("config_id", ""))
    query = []
    if bandwidth_test:
        query.append(("bandwidthtest", "true"))
    if config_id:
        query.append(("clientConfigId", config_id))
    if query:
        key += "?" + urllib.parse.urlencode(query)

    audio = ((data.get("audio_configurations") or {}).get("live") or [{}])[0]
    audio_kbps = int(((audio.get("settings") or {}).get("bitrate")) or 160)
    return EnhancedConfig(
        tracks=tracks,
        server=server,
        key=key,
        audio_kbps=audio_kbps,
        audio_channels=int(audio.get("channels") or 2),
        config_id=config_id,
        warning=message if result == "warning" else "",
        raw=data,
    )


LOWEST_TRACK_KBPS = 300  # a quality is never lowered below this to fit the limit


def fit_to_limit(config: EnhancedConfig, limit_kbps: int) -> str:
    """Keep what goes out (every quality plus the sound) within the place's Most Bandwidth. Twitch takes the limit
    as a wish and may answer over it (Dew, build 6: 6,000 kbps asked, 7,500 + 500 + 5,000 + 500 answered, about
    13.5 Mbps sent), so each quality's bitrate is lowered by the same share until the total fits, none below
    LOWEST_TRACK_KBPS. Returns a line for the log ("" when it already fit)."""
    if not limit_kbps or not config.tracks:
        return ""
    sound = config.audio_kbps
    video = sum(t.bitrate_kbps for t in config.tracks)
    if video + sound <= limit_kbps:
        return ""
    room = max(limit_kbps - sound, LOWEST_TRACK_KBPS * len(config.tracks))
    before = config.describe()
    rates = {id(t): t.bitrate_kbps for t in config.tracks}
    floored: set[int] = set()
    while True:  # qualities that would drop below the lowest stay there; the others share what's left
        left = room - LOWEST_TRACK_KBPS * len(floored)
        free = [t for t in config.tracks if id(t) not in floored]
        share = left / max(1, sum(rates[id(t)] for t in free))
        low = [t for t in free if rates[id(t)] * share < LOWEST_TRACK_KBPS]
        if not low:
            break
        floored.update(id(t) for t in low)
    for track in config.tracks:
        track.bitrate_kbps = LOWEST_TRACK_KBPS if id(track) in floored else int(rates[id(track)] * share)
        track.options = encoder_options(track.encoder, track.settings, track.bitrate_kbps)
    total = sum(t.bitrate_kbps for t in config.tracks) + sound
    return (f"Twitch answered {video + sound} kbps over your {limit_kbps} kbps limit ({before}); "
            f"lowered to {total} kbps ({config.describe()})")


def fetch_config(request: dict, url: str = TWITCH_CONFIG_URL) -> dict:
    body = json.dumps(request).encode()
    http = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(http, timeout=REQUEST_TIMEOUT) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            data = json.loads(exc.read() or b"{}")
            if data.get("status"):
                return data  # the answer explains the problem in status.html_en_us
        except ValueError:
            pass
        raise EnhancedError(f"Twitch answered {exc.code} to the Enhanced Broadcasting request.") from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise EnhancedError(f"Couldn't get the Enhanced Broadcasting settings from Twitch: {exc}") from exc


def answer_summary(data: dict) -> str:
    """Twitch's answer for the log: every setting it asked for, the servers it offered (no key, no address
    past the host), so a stream Twitch drops can be checked against what it wanted."""
    parts = [f"config {(data.get('meta') or {}).get('config_id', '?')}"]
    status = data.get("status") or {}
    if status:
        parts.append(f"status {status.get('result', '?')}" + (f" ({_plain(status.get('html_en_us', ''))})"
                                                               if status.get("html_en_us") else ""))
    for i, entry in enumerate(data.get("encoder_configurations") or []):
        s = entry.get("settings") or {}
        keep = {k: s[k] for k in ("bitrate", "keyint_sec", "bf", "profile", "preset2", "tune", "rate_control",
                                  "multipass", "lookahead", "psycho_aq") if k in s}
        parts.append(f"track {i}: {entry.get('type', '?')} canvas {entry.get('canvas_index', 0)} "
                     f"{entry.get('width')}x{entry.get('height')}@{_fps(entry.get('framerate')) or '?'} {keep}")
    hosts = []
    for e in data.get("ingest_endpoints") or []:
        split = urllib.parse.urlsplit(str(e.get("url_template", "")))
        hosts.append(f"{e.get('protocol', '?')} {split.hostname or '?'}")
    parts.append("servers " + (", ".join(hosts) or "none"))
    audio = data.get("audio_configurations") or {}
    if audio:
        parts.append(f"audio {json.dumps(audio, sort_keys=True)[:200]}")
    return "; ".join(parts)


# Broadcast performance metrics (SEI messages) ----------------------------------------------

BPM_TS_UUID = bytes([0x0A, 0xEC, 0xFF, 0xE7, 0x52, 0x72, 0x4E, 0x2F, 0xA6, 0x2F, 0xD1, 0x9C, 0xD6, 0x1A, 0x93, 0xB5])
BPM_SM_UUID = bytes([0xCA, 0x60, 0xE7, 0x1C, 0x6A, 0x8B, 0x43, 0x88, 0xA3, 0x77, 0x15, 0x1D, 0xF7, 0xBF, 0x8A, 0xC2])
BPM_ERM_UUID = bytes([0xF1, 0xFB, 0xC1, 0xD5, 0x10, 0x1E, 0x4F, 0xB5, 0xA6, 0x1E, 0xB8, 0xCE, 0x3C, 0x07, 0xB8, 0xC0])
TS_RFC3339 = 1
EVENT_CTS, EVENT_FER, EVENT_FERC, EVENT_PIR = 1, 2, 3, 4


def rfc3339(wall_seconds: float) -> bytes:
    """"2024-05-31T12:26:03.591Z" plus the null terminator the format wants."""
    dt = datetime.fromtimestamp(wall_seconds, tz=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S").encode() + f".{dt.microsecond // 1000:03d}Z".encode() + b"\0"


def _escape(rbsp: bytes) -> bytes:
    """Add H.264 emulation prevention bytes: 00 00 0x (x ≤ 3) becomes 00 00 03 0x."""
    out, zeros = bytearray(), 0
    for byte in rbsp:
        if zeros >= 2 and byte <= 3:
            out.append(3)
            zeros = 0
        out.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return bytes(out)


def sei_nal(payload: bytes, hevc: bool = False) -> bytes:
    """One Annex-B SEI NAL unit carrying a user_data_unregistered (type 5) message: H.264's, or HEVC's prefix SEI
    (NAL type 39, a two-byte header)."""
    body = bytearray([5])
    size = len(payload)
    while size >= 255:
        body.append(255)
        size -= 255
    body.append(size)
    body += payload
    body.append(0x80)  # rbsp trailing bits
    return (b"\x00\x00\x00\x01\x4e\x01" if hevc else b"\x00\x00\x00\x01\x06") + _escape(bytes(body))


def with_sei(frame: bytes, sei: bytes, hevc: bool = False) -> bytes:
    """A frame (Annex-B H.264) with SEI NAL units put in front of its first picture slice.

    An SEI after the slice starts a new access unit as far as H.264 goes, so a strict reader sees a frame with
    no picture: SprigCast added the broadcast metrics after each keyframe's slice, and Twitch dropped the
    Enhanced Broadcasting connection about a second after going live, every time (PC, 2026-11-21). A frame not
    in Annex-B form (no start code) is left as it was, with the SEI after it."""
    at = 0
    while True:
        at = frame.find(b"\x00\x00\x01", at)
        if at < 0 or at + 3 >= len(frame):
            return frame + sei
        slice_ = (frame[at + 3] >> 1) & 0x3F < 32 if hevc else frame[at + 3] & 0x1F in (1, 5)
        if slice_:  # a picture slice: the SEI goes before its start code
            start = at - 1 if at > 0 and frame[at - 1] == 0 else at
            return frame[:start] + sei + frame[start:]
        at += 3


@dataclass
class TrackMetrics:
    """Counter values at the previous keyframe, so each report carries the change since then."""
    rendered: int = 0
    lagged: int = 0
    dropped: int = 0
    output: int = 0
    input: int = 0
    skipped: int = 0
    encoded: int = 0
    first: bool = True


def bpm_sei(metrics: TrackMetrics, *, cts: float, fer: float, ferc: float, pir: float,
            session: tuple[int, int, int, int], rendition: tuple[int, int, int], hevc: bool = False) -> bytes:
    """The three BPM SEI NAL units to add to a keyframe.

    cts/fer/ferc/pir: wall-clock times (seconds) when the frame was composed, sent to the encoder,
    came back encoded, and was handed to the network. session = totals (rendered, lagged,
    dropped, output); rendition = totals for this track (input, skipped, encoded).
    """
    rendered, lagged, dropped, output = session
    frames_in, skipped, encoded = rendition
    if metrics.first:  # the first report says 0 for every change, like OBS
        diffs_s, diffs_r = (0, 0, 0, 0), (0, 0, 0)
        metrics.first = False
    else:
        diffs_s = (rendered - metrics.rendered, lagged - metrics.lagged, dropped - metrics.dropped, output - metrics.output)
        diffs_r = (frames_in - metrics.input, skipped - metrics.skipped, encoded - metrics.encoded)
    metrics.rendered, metrics.lagged, metrics.dropped, metrics.output = session
    metrics.input, metrics.skipped, metrics.encoded = rendition

    stamps = [(EVENT_CTS, cts)]
    if fer > cts:
        stamps.append((EVENT_FER, fer))
        if ferc > fer:
            stamps.append((EVENT_FERC, ferc))
    stamps.append((EVENT_PIR, pir))
    ts = bytearray(BPM_TS_UUID) + bytes([(len(stamps) - 1) & 0x0F])
    for event, when in stamps:
        ts += bytes([TS_RFC3339, event]) + rfc3339(when)

    pir_stamp = bytes([0, TS_RFC3339, EVENT_PIR]) + rfc3339(pir)  # one timestamp
    sm = bytearray(BPM_SM_UUID) + pir_stamp + bytes([3])  # four counters
    for tag, value in zip((1, 2, 3, 4), diffs_s):
        sm += bytes([tag]) + (value & 0xFFFFFFFF).to_bytes(4, "big")
    erm = bytearray(BPM_ERM_UUID) + pir_stamp + bytes([2])  # three counters
    for tag, value in zip((1, 2, 3), diffs_r):
        erm += bytes([tag]) + (value & 0xFFFFFFFF).to_bytes(4, "big")
    return sei_nal(bytes(ts), hevc) + sei_nal(bytes(sm), hevc) + sei_nal(bytes(erm), hevc)


def wall_clock(perf: float) -> float:
    """Convert a time.perf_counter() value to wall-clock seconds."""
    return time.time() - (time.perf_counter() - perf)
