"""File → Export report: one .zip a tester can send back when something goes wrong.

Inside:

* ``about.txt``: SprigCast's version, the PC (Windows build, CPU, GPU and driver, memory, screens) and
  the settings that matter (canvases, destinations, encoder, recording, sound, what the garden holds).
* ``logs/``: the day logs and stream reports of the last few days, the end of ``crash.log``, and where the newest
  crash dump says it crashed (``crash dump.txt``, app/dump_summary.py; the dump itself stays on the PC).

Nothing private leaves the PC: every file goes through `Scrubber`, which hides stream keys, the API
password and device keys, sign-in tokens, the user name in folder paths, the PC's name, e-mail
addresses and public IP addresses. Stream servers keep only their host. Chat messages are never
written to the logs in the first place.
"""

from __future__ import annotations

import io
import json
import logging
import os
import platform
import re
import sys
import time
import zipfile
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

DAYS = 7  # how far back the report reaches
MAX_LOG_BYTES = 24 * 2**20  # newest first; older files are left out past this
CRASH_TAIL = 256 * 1024

# Settings whose names say they hold a secret; their values are hidden and also scrubbed from every file.
SECRET_NAME = re.compile(r"password|token|secret|cookie|oauth|(?:^|[/_])key$|control/devices", re.I)
# Settings that name the person (their channel or account): shown only as set / not set.
PERSONAL_NAME = re.compile(r"channel|handle|username|account|email|login|chat/names|chat/link|docks/custom", re.I)


def default_name(now: datetime | None = None) -> str:
    return f"SprigCast report {(now or datetime.now()):%Y-%m-%d %H-%M}.zip"


def default_folder() -> Path:
    try:
        from PySide6.QtCore import QStandardPaths

        desktop = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
        if desktop:
            return Path(desktop)
    except Exception:
        pass
    return Path.home()


# Hiding what's private ---------------------------------------------------------------------------------


# The scrubbing itself lives in core/privacy.py: the logs use the same one.
from sprigcast.core.privacy import HIDDEN, Scrubber, _private_ip  # noqa: E402, F401


def _leaves(value) -> list[str]:
    """Every string inside a JSON value (a saved device list holds its keys somewhere inside)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _leaves(v)] + [k for k in value if len(k) >= 16]
    if isinstance(value, list):
        return [s for v in value for s in _leaves(v)]
    return []


def known_secrets(settings=None, collection=None) -> list[str]:
    """The actual secret values on this PC, so they can be hidden wherever they turn up: stream keys
    (from the Windows credential store), the API password and keys, paired devices, sign-ins."""
    found: list[str] = []
    if settings is not None:
        from sprigcast.control import secret_store

        for key in settings.allKeys():
            if not SECRET_NAME.search(key):
                continue
            value = settings.value(key)
            if not isinstance(value, str) or not value:
                continue
            try:
                value = secret_store.unprotect(value)
            except Exception:
                pass
            found.append(value)
            try:
                found += _leaves(json.loads(value))
            except (ValueError, TypeError):
                pass
    if collection is not None:
        from sprigcast.output.keys import get_key
        from sprigcast.output.twitch_auth import TOKEN_REF

        for ref in [o.key_ref for o in collection.outputs if o.key_ref] + [TOKEN_REF]:
            try:
                key = get_key(ref)
            except Exception:
                key = None
            if not key:
                continue
            found.append(key)
            try:
                found += _leaves(json.loads(key))  # the Twitch sign-in: access and refresh tokens
            except (ValueError, TypeError):
                pass
    return found


# About this PC -----------------------------------------------------------------------------------------


def _system_word() -> str:
    """The summary line's first word: "Windows" there, "System" on Linux and macOS."""
    return "Windows" if sys.platform == "win32" else "System"


def _windows() -> str:
    if sys.platform == "darwin":
        return f"macOS {platform.mac_ver()[0]} ({platform.machine()})"
    if sys.platform != "win32":
        try:  # the distribution's own name ("Ubuntu 24.04.1 LTS"), then the kernel
            distro = platform.freedesktop_os_release().get("PRETTY_NAME", "")
        except OSError:
            distro = ""
        desktop = os.environ.get("XDG_SESSION_TYPE", "")  # wayland or x11: capture and hotkeys differ
        return ", ".join(part for part in (distro, f"{platform.system()} {platform.release()}", desktop) if part)
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
            def get(name, default=""):
                try:
                    return winreg.QueryValueEx(k, name)[0]
                except OSError:
                    return default

            build = int(get("CurrentBuildNumber", "0") or 0)
            product = str(get("ProductName", "Windows"))
            if build >= 22000:
                product = product.replace("Windows 10", "Windows 11")  # the registry still says 10
            return f"{product} {get('DisplayVersion', '')}, build {build}.{get('UBR', 0)}".replace("  ", " ")
    except OSError:
        return f"Windows {platform.version()}"


def _gpus() -> list[str]:
    if sys.platform != "win32":
        return []
    try:
        from sprigcast.output.enhanced import _gpus_windows

        lines = [f"{g['model']}, driver {g['driver_version']}, {g['dedicated_video_memory'] / 2**30:.0f} GB"
                 for g in _gpus_windows()]
    except Exception as exc:
        return [f"? ({exc})"]
    return lines + _cards_and_screens()


def _cards_and_screens() -> list[str]:
    """Which card the screens hang off and which one SprigCast draws on: a hybrid laptop's two chips (CRGPlays,
    2026-11-27: nothing said the screen was on the HD 630 while SprigCast drew on the GTX 1070)."""
    try:
        from sprigcast import sprigcore

        cards = [c for c in sprigcore.adapters() if not c.get("software")]
    except Exception:  # noqa: BLE001 (no engine here)
        return []
    lines = [f"{c['name']}: {c['screens']} screen{'' if c['screens'] == 1 else 's'} wired to it"
             for c in cards if "screens" in c]
    if getattr(sprigcore, "HYBRID", None):
        lines.append("hybrid laptop: SprigCast draws on {}, the screen is on {}".format(*sprigcore.HYBRID))
    return lines


def _screens() -> list[str]:
    try:
        from PySide6.QtGui import QGuiApplication

        return [f"{s.size().width()}x{s.size().height()} @ {s.refreshRate():.0f} Hz, scale "
                f"{s.devicePixelRatio():g}" for s in QGuiApplication.screens()]
    except Exception:
        return []


def _libraries() -> str:
    parts = [f"Python {platform.python_version()}"]
    try:
        import PySide6

        parts.append(f"PySide6 {PySide6.__version__}")
    except Exception:
        pass
    try:
        import av

        parts.append(f"PyAV {av.__version__}, FFmpeg {av.library_versions.get('libavcodec', ('?',))}")
    except Exception:
        pass
    return ", ".join(parts)


def pc_lines() -> list[str]:
    from sprigcast.app.logbook import _version

    from sprigcast.update import installed_dir

    # Installed: Setup's folder (its own Python, never a frozen exe): "(run from source)" was said on an installed
    # build (Mikedog151's report, 2026-11-23).
    from sprigcast.update import unix_download

    # A Mac or Linux download too: "(run from source)" was said on the Mac app (user's MacBook, row 117).
    installed = getattr(sys, "frozen", False) or installed_dir() is not None or unix_download()
    lines = [f"SprigCast {_version()}{'' if installed else ' (run from source)'}",
             f"{_system_word()}: {_windows()}"]
    try:
        from sprigcast.app.optimize import _cpu_name

        lines.append(f"CPU: {_cpu_name() or '?'}, {os.cpu_count() or '?'} threads")
    except Exception:
        lines.append(f"CPU: {os.cpu_count() or '?'} threads")
    try:
        import psutil

        memory = psutil.virtual_memory()
        lines.append(f"Memory: {memory.total / 2**30:.0f} GB, {memory.available / 2**30:.1f} GB free now")
    except Exception:
        pass
    lines += [f"GPU: {g}" for g in _gpus()]
    lines += [f"Screen: {s}" for s in _screens()]
    lines.append(f"Libraries: {_libraries()}")
    try:
        from sprigcast.core.pacing import memory_line

        lines.append(f"SprigCast now: {memory_line()}")
    except Exception:
        pass
    return lines


# Settings that matter ----------------------------------------------------------------------------------


def _plain(value):
    return value if isinstance(value, (str, int, float, bool)) or value is None else str(value)


def capture_lines() -> list[str]:
    """The cameras and capture cards opened since SprigCast started (sources/camera.py capture_lines). Read only
    when the cameras' code is loaded: a report never loads it."""
    camera = sys.modules.get("sprigcast.sources.camera")
    try:
        if camera is None:
            return ["Capture devices:", "  none opened since SprigCast started"]
        return camera.capture_lines()
    except Exception:  # noqa: BLE001 - a report without this section
        return ["Capture devices:", "  couldn't be read"]


def collection_lines(collection) -> list[str]:
    """Canvases, destinations, encoder, recording, sound and what the garden holds (counts, not names)."""
    lines = ["Canvases:"]
    for c in collection.canvases:
        out = "x".join(map(str, c.output_size())) if hasattr(c, "output_size") else "?"
        lines.append(f"  {c.id}: {c.width}x{c.height} @ {c.fps} fps, sent at {out} ({c.downscale}),"
                     f" {'on' if c.enabled else 'off'}")
    lines.append("Destinations:")
    for o in collection.outputs:
        if o.type != "stream":
            continue
        size = "x".join(map(str, o.size)) if o.size else "canvas size"
        flags = [name for name in ("enabled", "auto_bitrate", "enhanced", "enhanced_vertical", "bandwidth_test",
                                   "twitch_account", "ignore_recommendations") if getattr(o, name, False)]
        server = f", server {Scrubber()(o.server)}" if o.server else ""
        lines.append(f"  {o.service or 'custom'} on {o.canvas}: {o.bitrate_kbps} kbps, {size}, "
                     f"{o.fps or 'canvas'} fps, key {'saved' if o.key_ref else 'none'}{server}"
                     f"{', ' + ', '.join(flags) if flags else ''}")
    if not any(o.type == "stream" for o in collection.outputs):
        lines.append("  none")
    for title, model in (("Stream encoder", collection.stream_encoder), ("Recording", collection.recording),
                         ("Sound", collection.audio)):
        data = model.model_dump()
        if title == "Recording":
            data["folder"] = "custom" if data.get("folder") else "default"
        lines.append(f"{title}: " + ", ".join(f"{k} {_plain(v)}" for k, v in data.items()))
    transition = getattr(collection, "transition", None)
    if transition is not None:
        lines.append(f"Transition: {getattr(transition, 'kind', None) or getattr(transition, 'type', '?')}, "
                     f"{len(getattr(collection, 'transition_rules', []))} rule(s)")
    blooms = [s for s in collection.scenes if getattr(s, "kind", "scene") != "part"]
    sprigs = len(collection.scenes) - len(blooms)
    lines.append(f"Garden: {len(blooms)} blooms, {sprigs} sprigs, {len(collection.sources)} sources")
    kinds = Counter(s.kind for s in collection.sources)
    lines.append("  sources: " + ", ".join(f"{k} {n}" for k, n in sorted(kinds.items())))
    filters = Counter(f.kind if hasattr(f, "kind") else getattr(f, "type", "?")
                      for s in collection.sources for f in s.filters)
    if filters:
        lines.append("  filters: " + ", ".join(f"{k} {n}" for k, n in sorted(filters.items())))
    return lines


_SKIP_SETTING = re.compile(r"geometry|window_state|/state$|splitter|recent|last_dir|folder$", re.I)


def settings_lines(settings) -> list[str]:
    """Everything SprigCast keeps in its settings that is a plain value: secrets hidden, the person's
    channels and accounts shown only as set or not, window sizes and folders left out."""
    lines = []
    for key in sorted(settings.allKeys()):
        if _SKIP_SETTING.search(key):
            continue
        value = settings.value(key)
        if isinstance(value, (bytes, bytearray)) or type(value).__name__ in ("QByteArray", "QPoint", "QSize",
                                                                            "QRect", "QColor"):
            continue
        if SECRET_NAME.search(key) or PERSONAL_NAME.search(key):
            shown = "(set)" if value not in (None, "", []) else "(not set)"
        else:
            shown = str(value)
            if len(shown) > 160:
                shown = shown[:157] + "…"
        lines.append(f"  {key} = {shown}")
    return lines


def plugin_lines(plugins_dir: Path | None) -> list[str]:
    if plugins_dir is None or not plugins_dir.is_dir():
        return []
    names = sorted(p.stem for p in plugins_dir.glob("*.py") if not p.name.startswith("_"))
    return [f"Plugins: {', '.join(names) if names else 'none'}"]


# The report --------------------------------------------------------------------------------------------


def _log_files(folder: Path, now: datetime, days: int, limit: int = MAX_LOG_BYTES) -> list[Path]:
    """Day logs and stream reports from the last `days` days, newest first, within `limit` bytes."""
    from sprigcast.app import logbook

    logbook.flush()  # the lines still on their way to the file go in too
    cutoff = (now - timedelta(days=days)).timestamp()
    files = []
    from sprigcast.app.phone_logs import GLOB as PHONE_LOGS

    # (the companion app's own logs, phone.log, go in with the PC's)
    for path in [*folder.glob("sprigcast *.log"), *folder.glob("stream *.txt"), *folder.glob(PHONE_LOGS)]:
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_mtime >= cutoff:
            files.append((stat.st_mtime, stat.st_size, path))
    files.sort(reverse=True)
    picked, total = [], 0
    for _, size, path in files:
        if total + size > limit and picked:
            continue
        picked.append(path)
        total += size
    return picked


def _read(path: Path, tail: int | None = None) -> str:
    with path.open("rb") as f:
        if tail is not None:
            f.seek(0, io.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - tail))
        data = f.read()
    return data.decode("utf-8", errors="replace")


CHUNK_BYTES = 64 * 1024  # a log is read and cleaned this much at a time
CHUNK_PAUSE_S = 0.005  # with a pause between, so the window gets Python back
# ...and never less than the cleaning took: at most half of Python's time goes to a report. A report made while live
# on the AMD E2 laptop (0.6 build 5) made everything wait 7 s at _copy_scrubbed and the encoder fell behind, with
# 256 KB pieces and only the short pause.
CHUNK_SHARE = 1.0
LOW_MEMORY_LOG_BYTES = 8 * 2**20  # the newest logs only, on a PC with little memory (core/pacing.py low_memory)


def _copy_scrubbed(z: zipfile.ZipFile, name: str, path: Path, scrub, tail: int | None = None,
                   pause_s: float = CHUNK_PAUSE_S) -> None:
    """Write `path` into the zip as `name`, cleaned by `scrub` a whole number of lines at a time. Reading a 24 MB
    log whole and cleaning it in one go held Python's lock for seconds: Settings froze 25 s on a 4 GB PC with a
    hard drive while a report was made (Mikedog151, 2026-11-25). Every pattern scrub looks for is within a line."""
    with path.open("rb") as f, z.open(name, "w", force_zip64=True) as out:
        if tail is not None:
            f.seek(0, io.SEEK_END)
            f.seek(max(0, f.tell() - tail))
        rest = b""
        while True:
            data = f.read(CHUNK_BYTES)
            if not data:
                break
            data = rest + data
            cut = data.rfind(b"\n") + 1
            if cut == 0:  # no line end yet: keep reading
                rest = data
                continue
            rest = data[cut:]
            began = time.perf_counter()
            out.write(scrub(data[:cut].decode("utf-8", errors="replace")).encode("utf-8"))
            time.sleep(max(pause_s, (time.perf_counter() - began) * CHUNK_SHARE) if pause_s else 0)
        if rest:
            out.write(scrub(rest.decode("utf-8", errors="replace")).encode("utf-8"))


def build(target: Path, *, log_folder: Path | None = None, collection=None, settings=None,
          plugins_dir: Path | None = None, scrub: Scrubber | None = None, now: datetime | None = None,
          days: int = DAYS, about: list[str] | None = None) -> Path:
    """Write the report .zip to `target` and return it. Raises OSError if it can't be written."""
    from sprigcast.app.logbook import log_dir

    now = now or datetime.now()
    folder = log_folder or log_dir()
    if scrub is None:
        scrub = Scrubber.for_this_pc(known_secrets(settings, collection))
    sections = [f"SprigCast report, {now:%Y-%m-%d %H:%M}", ""]
    sections += about if about is not None else pc_lines()
    sections += plugin_lines(plugins_dir)
    if collection is not None:
        sections += ["", *collection_lines(collection)]
    sections += ["", *capture_lines()]
    if settings is not None:
        sections += ["", "Settings:", *settings_lines(settings)]
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".part")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("about.txt", scrub("\n".join(sections) + "\n"))
        if folder.is_dir():
            from sprigcast.core import pacing

            limit = LOW_MEMORY_LOG_BYTES if pacing.low_memory() else MAX_LOG_BYTES
            for path in _log_files(folder, now, days, limit):
                try:
                    _copy_scrubbed(z, f"logs/{path.name}", path, scrub)
                except OSError as exc:
                    log.info("report: skipped %s (%s)", path.name, exc)
            crash = folder / "crash.log"
            if crash.is_file():
                try:
                    _copy_scrubbed(z, "logs/crash.log", crash, scrub, CRASH_TAIL)
                except OSError:
                    pass
            # The newest crash dump, read here into a few lines (where it crashed, the crashing thread's stack): a
            # native crash said only "in unknown" and its dump stayed on the tester's PC (Mikedog151, build 38).
            from sprigcast.app import dump_summary

            dump = dump_summary.newest(folder, (now - timedelta(days=days)).timestamp())
            lines = dump_summary.summary(dump) if dump is not None else []
            if lines:
                z.writestr("logs/crash dump.txt", scrub("\n".join(lines) + "\n"))
        # A Mac: macOS's own report of the newest crash, read into a few lines (the crashing thread's native stack).
        # faulthandler names only a Python line, Qt's event loop for a crash inside Qt (SC-VKDEJ3, 2026-12-03).
        if sys.platform == "darwin":
            from sprigcast.app import mac_crash

            report = mac_crash.newest((now - timedelta(days=days)).timestamp())
            lines = mac_crash.summary(report) if report is not None else []
            if lines:
                z.writestr("logs/mac crash.txt", scrub("\n".join(lines) + "\n"))
    os.replace(tmp, target)
    return target
