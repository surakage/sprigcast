"""App sound: one kind of sound (games, music, voice chat, ...) captured from just those apps.

Windows 10 2004+ can capture the sound of one process tree on its own ("process loopback",
VAD\\Process_Loopback through ActivateAudioInterfaceAsync). SprigCast uses it so each type of
sound gets its own row, volume and mute: Music catches Spotify and friends, Voice chat catches
Discord, Games follows the full-screen app in front, and so on.

Settings:
    preset     "games" | "music" | "sfx" | "tts" | "voice" | "browser" | "custom"
    apps       exe names to catch (case doesn't matter); empty = the preset's usual apps
    apps_own   apps is the list as App Split left it: empty means no apps, not the usual ones
    pids       instead of apps: process ids to catch, each with everything it started. An app that launches a
               program for a moment (StreamBridge's raid clip Edge window, with its own profile) catches just
               that one, not every program with the same name (the streamer's own Edge tabs).
    auto_game  also catch the full-screen app in front (the Games preset turns this on)
    device     instead of apps: an output to take this sound from, e.g. "Game (Elgato Virtual Audio)"
               when Elgato Wave Link already sorts sound into channels
    volume_db, muted  as for every sound

Everything here is plain data except `_ProcessCapture`, the WASAPI part, which only runs on Windows. A Mac
taps the app's processes with Core Audio (sources/mac_desktop_sound.AppCapture, macOS 14.2+) and Linux reads
the app's own sound streams from PulseAudio or PipeWire (sources/pulse.AppCapture). App names are matched
without ".exe" and case, so "spotify.exe" on Windows is "Spotify" on a Mac and "spotify" on Linux.
"""

from __future__ import annotations

import functools
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any

import numpy as np

from sprigcast.core.source import Source, register
from sprigcast.sources.audio import CHANNELS, SAMPLE_RATE, AudioRing
from sprigcast.winver import windows_build

log = logging.getLogger(__name__)

SCAN_SECONDS = 2.0  # how often to look for the apps starting or closing
RETRY_FIRST_S, RETRY_MAX_S = 10.0, 300.0  # an app Windows won't hand over: ask again later and later


@dataclass(frozen=True)
class SoundType:
    key: str
    name: str  # what the row is called
    hint: str  # the usual apps, short, for the picker
    apps: tuple[str, ...]  # exe names, lower case
    auto_game: bool = False


SOUND_TYPES: tuple[SoundType, ...] = (
    SoundType("games", "Games", "Full-screen game in front", (), auto_game=True),
    SoundType("music", "Music", "Spotify, Apple Music, VLC…",
              ("spotify.exe", "applemusic.exe", "itunes.exe", "foobar2000.exe", "musicbee.exe", "vlc.exe",
               "tidal.exe", "amazon music.exe", "deezer.exe", "aimp.exe", "winamp.exe", "pandora.exe",
               "youtube music desktop app.exe")),
    SoundType("sfx", "SFX", "Streamer.bot, Soundpad, TikFinity…",
              ("streamer.bot.exe", "soundpad.exe", "tikfinity.exe", "mixitup.exe", "firebot v5.exe",
               "sammi panel.exe", "lioranboard.exe", "voicemeeter macrobuttons.exe")),
    SoundType("tts", "Text to speech", "Speaker.bot, TTS Voice Wizard…",
              ("speaker.bot.exe", "ttsvoicewizard.exe", "tts voice wizard.exe", "balcon.exe")),
    SoundType("voice", "Voice chat", "Discord, TeamSpeak, Mumble…",
              ("discord.exe", "discordptb.exe", "discordcanary.exe", "ts3client_win64.exe", "teamspeak.exe",
               "mumble.exe", "guilded.exe", "zoom.exe", "slack.exe", "ms-teams.exe", "skype.exe", "vesktop.exe")),
    SoundType("browser", "Browser", "Chrome, Edge, Firefox…",
              ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe",
               "librewolf.exe", "zen.exe")),
)
# The same apps' names on a Mac and Linux where they differ from Windows' (matched without .exe and case)
_ELSEWHERE = {"music": ("music", "rhythmbox", "audacious", "strawberry", "lollypop", "spotify-launcher"),
              "voice": ("zoom.us", "teamspeak", "teamspeak3", "webcord"),
              "browser": ("google chrome", "google chrome helper", "microsoft edge", "brave browser", "safari",
                          "chromium", "chromium-browser", "opera", "vivaldi-bin", "firefox-esr")}
SOUND_TYPES = tuple(SoundType(t.key, t.name, t.hint, t.apps + _ELSEWHERE.get(t.key, ()), t.auto_game)
                    for t in SOUND_TYPES)
TYPES = {t.key: t for t in SOUND_TYPES}


def plain_app(name: str) -> str:
    """An app's name as it's matched: lower case, without ".exe"."""
    low = str(name).strip().lower()
    return low[:-4] if low.endswith(".exe") else low


def sound_types() -> tuple[SoundType, ...]:
    """The kinds offered here: "the full-screen game in front" is Windows' (elsewhere pick the game by name)."""
    from sprigcast.core import systems

    return tuple(t for t in SOUND_TYPES if not t.auto_game or systems.has("game_capture"))

# Never treated as "the game in front": the desktop, SprigCast and the other kinds' apps.
NOT_GAMES = {"explorer.exe", "sprigcast.exe", "python.exe", "pythonw.exe", "searchhost.exe",
             "shellexperiencehost.exe", "startmenuexperiencehost.exe", "applicationframehost.exe",
             "textinputhost.exe", "lockapp.exe", "obs64.exe", "tiktok live studio.exe", "steamwebhelper.exe"}
for _t in SOUND_TYPES:
    NOT_GAMES.update(_t.apps)


def wanted_apps(settings: dict[str, Any]) -> set[str]:
    """The app names this sound catches (plain_app: lower case, no ".exe")."""
    apps = [plain_app(a) for a in settings.get("apps") or [] if str(a).strip()]
    if apps or settings.get("apps_own"):  # App Split took the last one out: none (Spotify came back with 18 more)
        return set(apps)
    kind = TYPES.get(str(settings.get("preset", "")))
    return {plain_app(a) for a in kind.apps} if kind else set()


def wanted_pids(settings: dict[str, Any]) -> set[int]:
    """The process ids this sound catches (settings "pids"), or none: then it goes by exe names."""
    out = set()
    for p in settings.get("pids") or []:
        try:
            if int(p) > 0:
                out.add(int(p))
        except (TypeError, ValueError):
            continue
    return out


def follows_game(settings: dict[str, Any]) -> bool:
    if settings.get("device") or wanted_pids(settings):
        return False
    if "auto_game" in settings:
        return bool(settings["auto_game"])
    kind = TYPES.get(str(settings.get("preset", "")))
    return bool(kind and kind.auto_game and not settings.get("apps") and not settings.get("apps_own"))


def describe(settings: dict[str, Any]) -> str:
    """'Spotify, Apple Music, VLC…' or 'Full-screen game in front' or the picked apps, or the output."""
    if settings.get("device"):
        from sprigcast.sources.audio import device_label

        return device_label(str(settings["device"]))
    if wanted_pids(settings):
        return "Programs an app picked"
    apps = [str(a) for a in settings.get("apps") or []]
    if apps:
        names = [a[:-4] if a.lower().endswith(".exe") else a for a in apps]
        return ", ".join(names[:3]) + ("…" if len(names) > 3 else "")
    kind = TYPES.get(str(settings.get("preset", "")))
    return kind.hint if kind else "No apps picked"


def root_processes(processes: list[tuple[int, int, str]], names: set[str]) -> dict[int, str]:
    """pid -> name for each wanted app whose parent isn't the same app (one capture covers its tree).

    `processes` is (pid, parent pid, exe name) for everything running. Six App sound rows asked this of the same
    shared list at the same moment, each lower-casing all ~450 names, and the window waited 413 and 663 ms right
    after (Dew's PC, 2026-12-10): the plain names are worked out once per list, and each answer kept for it.
    """
    wanted = frozenset(plain_app(n) for n in names)
    with _roots_lock:
        global _roots_for
        if _roots_for is None or _roots_for[0] is not processes:
            _roots_for = (processes, {pid: plain_app(name) for pid, _parent, name in processes}, {})
        _list, by_pid, answers = _roots_for
        found = answers.get(wanted)
        if found is None:
            found = answers[wanted] = {pid: name for pid, parent, name in processes
                                       if by_pid[pid] in wanted and by_pid.get(parent) not in wanted}
    return dict(found)


# The list root_processes last worked on: (that list, pid -> plain name, plain names wanted -> answer)
_roots_for: tuple[list, dict[int, str], dict[frozenset, dict[int, str]]] | None = None
_roots_lock = threading.Lock()


SHARE_SECONDS = 1.9  # every App sound row scans every 2 s; within this they share one list (row 184)
_shared: tuple[float, list[tuple[int, int, str]]] | None = None
_shared_lock = threading.Lock()


def running_processes() -> list[tuple[int, int, str]]:
    """(pid, parent pid, exe name) of everything running, shared by every App sound row for a second."""
    global _shared
    with _shared_lock:
        if _shared is None or time.monotonic() - _shared[0] > SHARE_SECONDS:
            listed = _list_processes()
            # Aged from when the listing ended: aged from its start, a slow listing (a busy PC) left the next row,
            # waking 2 s after its own scan, just past SHARE_SECONDS, so the rows each listed (Mike, build 11).
            _shared = (time.monotonic(), listed)
        return _shared[1]


def _list_processes() -> list[tuple[int, int, str]]:
    if sys.platform == "darwin":
        try:  # one `ps` run: psutil's walk froze the Mac's window 3-4 s (core/processes.py)
            from sprigcast.core import processes

            return [(p.pid, p.parent, p.name) for p in processes.snapshot() if p.name]
        except OSError as exc:
            log.debug("ps failed, asking psutil: %s", exc)
    if sys.platform == "win32":
        try:
            # One call to Windows for all of them. The snapshot walk below asks once per process, ~450 times every
            # two seconds: with the PC's CPU pinned, that walk was in every "the window didn't answer" line (PC
            # 2026-11-21).
            from sprigcast.core import processes

            found = [(p.pid, p.parent, p.name) for p in processes.snapshot() if p.name]
            if found:
                return found
        except OSError as exc:
            log.debug("the one-call process list failed, walking a snapshot: %s", exc)
        try:
            return _toolhelp_processes()
        except OSError as exc:
            log.info("process snapshot failed, asking psutil: %s", exc)
    if sys.platform.startswith("linux"):
        try:
            return _proc_processes()
        except OSError as exc:
            log.debug("reading /proc failed, asking psutil: %s", exc)
    # psutil finds each parent with its own walk over every process on Windows (17 ms with the GIL
    # held, times ~450 processes: 8 s per scan), so it's only the fallback there.
    import psutil

    out = []
    for proc in psutil.process_iter(["pid", "ppid", "name"]):
        info = proc.info
        if info.get("name"):
            out.append((int(info["pid"]), int(info.get("ppid") or 0), str(info["name"])))
    return out


def _proc_processes(root: str = "/proc") -> list[tuple[int, int, str]]:
    """Linux: each process's pid, parent and name from its /proc stat line, one small read each. psutil builds an
    object per process and parses all of stat in Python: on a 4-thread VM five App sound rows' scans held the
    window 9 s on the first bloom switch (Dew row 184, build 32)."""
    out = []
    with os.scandir(root) as entries:
        for entry in entries:
            if not entry.name.isdigit():
                continue
            try:
                with open(f"{root}/{entry.name}/stat", "rb") as fh:
                    line = fh.read(512)
            except OSError:
                continue  # ended meanwhile, or not ours to read
            start, end = line.find(b"("), line.rfind(b")")  # the name may hold spaces and brackets
            if start < 0 or end < start:
                continue
            fields = line[end + 2:].split(b" ", 2)
            if len(fields) < 2:
                continue
            name = line[start + 1:end].decode("utf-8", "replace")
            if len(name) == 15:  # the kernel cuts names at 15: the program's own, as psutil gives it
                try:
                    with open(f"{root}/{entry.name}/cmdline", "rb") as fh:
                        first = os.path.basename(fh.read(4096).split(b"\0", 1)[0].decode("utf-8", "replace"))
                    if first.startswith(name):
                        name = first
                except OSError:
                    pass
            out.append((int(entry.name), int(fields[1]), name))
    return out


@functools.cache
def _process_entry():
    """PROCESSENTRY32W, made once. A ctypes structure made inside a function that's then used with
    ctypes.POINTER() is never freed (ctypes keeps every pointer type): made on each once-a-second scan,
    that left ~33 objects a second, so Python's clean-up pauses grew from 36 ms to 289 ms overnight."""
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", wintypes.WCHAR * 260)]

    return PROCESSENTRY32W


def _toolhelp_processes() -> list[tuple[int, int, str]]:
    """Every process with its parent and exe name from one Windows snapshot (about a millisecond)."""
    import ctypes
    from ctypes import wintypes

    PROCESSENTRY32W = _process_entry()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snapshot in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    out = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.szExeFile:
                out.append((int(entry.th32ProcessID), int(entry.th32ParentProcessID), entry.szExeFile))
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return out


def tree(processes: list[tuple[int, int, str]], root: int) -> set[int]:
    """A process and everything it started (its children's children too)."""
    children: dict[int, list[int]] = {}
    for pid, parent, _name in processes:
        children.setdefault(parent, []).append(pid)
    found, todo = set(), [root]
    while todo:
        pid = todo.pop()
        if pid in found:
            continue
        found.add(pid)
        todo.extend(children.get(pid, ()))
    return found


# Programs that play other sound again (a mic you listen to, a mix): caught as "everything else" they brought the
# mic and every app back into desktop sound (user 2026-12-15, with Elgato Wave Link and NVIDIA Broadcast running).
SOUND_REPLAYERS = ("wavelink", "elgato wave link", "nvidia broadcast", "nvbroadcast", "voicemeeter", "voicemod",
                   "steelseriessonar", "audiorelay", "vb-audio", "equalizerapo", "fxsound")


def replays_sound(exe: str) -> bool:
    """A sound router or effects app (SOUND_REPLAYERS): what it plays is other sound again, never its own."""
    plain = plain_app(exe)
    return any(plain.startswith(r) for r in SOUND_REPLAYERS)


def rest_targets(processes: list[tuple[int, int, str]], playing: set[int], leave_apps: set[str],
                 leave_pids: set[int], own: int) -> dict[int, str]:
    """pid -> exe of what desktop sound catches as "everything else" once App Split has split apps off: each
    program playing sound (`playing`: its sound session's process) but SprigCast and what it started, and the apps
    another sound catches (by name, theirs or a program above them: Chrome's sound comes from a chrome.exe under
    chrome.exe) or by id (the game in front, an app's own programs). One capture covers a program's tree, so a
    program under another one kept is left to that one, and one with a split-off app under it is left out rather
    than heard twice. Windows' process loopback leaves out just one tree, so a
    plain "all but these" capture can't be had: Spotify put in Music played in Desktop (Game) too.
    """
    parent = {pid: up for pid, up, _name in processes}
    name = {pid: n for pid, _up, n in processes}
    leave = {plain_app(a) for a in leave_apps} | {plain_app(n) for n in name.values() if replays_sound(n)}
    mine = tree(processes, own)
    gone = set(mine)
    for pid in leave_pids:
        gone |= tree(processes, pid)

    def left_out(pid: int) -> bool:
        seen = set()
        while pid and pid not in seen:
            seen.add(pid)
            if pid in gone or plain_app(name.get(pid, "")) in leave:
                return True
            pid = parent.get(pid, 0)
        return False

    kept = {pid for pid in playing if pid > 0 and pid in name and not left_out(pid)}
    split_off = {pid for pid in playing if pid in name and left_out(pid) and pid not in mine}
    # A kept program whose tree holds a split-off app can't be caught whole (that app would be heard twice), so
    # only the ones without one are caught; a program under one of those is in its capture already. One under a
    # program left out for holding a split-off app is still caught on its own (Chrome under explorer.exe while
    # Spotify, also under it, is split off: found on review 2026-12-15, desktop sound caught nothing).
    whole = {pid for pid in kept if not split_off & tree(processes, pid)}

    def under_whole(pid: int) -> bool:
        seen, up = {pid}, parent.get(pid, 0)
        while up and up not in seen:
            if up in whole:
                return True
            seen.add(up)
            up = parent.get(up, 0)
        return False

    out = {pid: name[pid] for pid in sorted(whole) if not under_whole(pid)}
    return out


def playing_peaks() -> dict[int, float] | None:
    """The processes with a sound session on any output, with how loud each plays now (0 to 1, Windows' meter),
    or None where that can't be asked."""
    if sys.platform != "win32":
        return None
    from sprigcast.audio.default_device import session_peaks

    return session_peaks()


def playing_processes() -> set[int] | None:
    """The processes with a sound session on any output now (Windows' audio sessions: what the volume mixer
    lists), or None where that can't be asked."""
    if sys.platform != "win32":
        return None
    from sprigcast.audio.default_device import session_pids

    return session_pids()


def _other_apps() -> list[str]:
    """A Mac's apps (what runs from an .app bundle) or Linux's apps playing sound now, for "pick an app"."""
    names: dict[str, str] = {}
    if sys.platform.startswith("linux"):
        from sprigcast.sources import pulse

        by_pid = {pid: name for pid, _parent, name in running_processes()}
        for stream in pulse.app_streams():
            name = by_pid.get(int(stream["pid"])) or str(stream["app"])
            if name and int(stream["pid"]) != os.getpid():
                names[name.lower()] = name
    else:
        import psutil

        for proc in psutil.process_iter(["pid", "name", "exe"]):
            exe = str(proc.info.get("exe") or "")
            name = str(proc.info.get("name") or "")
            if ".app/Contents/MacOS/" in exe and "Helper" not in name and proc.info["pid"] != os.getpid() \
                    and "/System/" not in exe:
                names[name.lower()] = name
    return sorted(names.values(), key=str.lower)


def running_apps() -> list[str]:
    """Exe names of apps with a window open now (Windows), for "pick an app"; sorted, no duplicates."""
    if sys.platform != "win32":
        try:
            return _other_apps()
        except Exception as exc:  # noqa: BLE001
            log.info("apps couldn't be listed: %s", exc)
            return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    pids: set[int] = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0 and not user32.GetWindow(hwnd, 4):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pids.add(pid.value)
        return True

    user32.EnumWindows(each, 0)
    names = {}
    for pid, _parent, name in running_processes():
        if pid in pids and pid != os.getpid() and name.lower() not in {"explorer.exe", "textinputhost.exe",
                                                                      "applicationframehost.exe"}:
            names[name.lower()] = name
    return sorted(names.values(), key=str.lower)


# Where game launchers keep their games: a program run from under one of these is a game (user 2026-12-15: "pick up
# games played from steam, and other applications that utilizes sound on the pc easier").
GAME_FOLDERS = ("\\steamapps\\common\\", "\\epic games\\", "\\gog galaxy\\games\\", "\\gog games\\",
                "\\xboxgames\\", "\\windowsapps\\microsoft.", "\\riot games\\", "\\ea games\\",
                "\\ubisoft game launcher\\games\\", "\\battle.net\\", "\\itch\\apps\\")
GAME_HELPERS = ("steam", "steamwebhelper", "epicgameslauncher", "galaxyclient", "riotclientservices", "eadesktop",
                "upc", "battle.net", "itch")  # the launchers themselves: apps, not games


def is_game_path(path: str) -> bool:
    low = "\\" + str(path).replace("/", "\\").lower()
    if plain_app(low.rsplit("\\", 1)[-1]) in GAME_HELPERS:
        return False
    return any(folder in low for folder in GAME_FOLDERS)


def apps_to_pick() -> list[tuple[str, str]]:
    """(exe, "playing" | "game" | "open") for App Split's +: what plays sound now first, then games (run from a
    launcher's games folder: Steam, Epic, GOG, Xbox, Riot, EA, Ubisoft, Battle.net, itch), then other open apps.
    A game playing sound is a game. Off Windows: the open apps."""
    if sys.platform != "win32":
        return [(name, "open") for name in running_apps()]
    from sprigcast.sources.win32_enum import process_path

    processes = running_processes()
    playing = playing_processes() or set()
    windowed = {plain_app(n) for n in running_apps()}
    skip = {"explorer", "textinputhost", "applicationframehost", "sprigcast", "python", "pythonw", "audiodg",
            "svchost", "system", "shellexperiencehost", "searchhost", "startmenuexperiencehost"}
    out: dict[str, tuple[str, str]] = {}
    for pid, _parent, name in processes:
        plain = plain_app(name)
        if plain in skip or replays_sound(name) or pid == os.getpid():
            continue
        plays, shown = pid in playing, plain in windowed
        if not plays and not shown:
            continue
        group = "game" if is_game_path(process_path(pid)) else ("playing" if plays else "open")
        rank = {"playing": 0, "game": 1, "open": 2}
        had = out.get(plain)
        if had is None or rank[group] < rank[had[1]]:
            out[plain] = (name, group)
    return sorted(out.values(), key=lambda v: ({"playing": 0, "game": 1, "open": 2}[v[1]], v[0].lower()))


def fullscreen_app() -> tuple[int, str] | None:
    """(pid, exe) of the full-screen window in front, if it isn't the desktop or a known non-game."""
    found = fullscreen_window()
    return (found[1], found[2]) if found else None


@functools.cache
def _monitor_info():
    import ctypes
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):  # made once: it's asked for every second
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

    return MONITORINFO


def fullscreen_window() -> tuple[int, int, str] | None:
    """(window handle, pid, exe) of the full-screen game in front, or None (the desktop, a known non-game)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))

    MONITORINFO = _monitor_info()
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    monitor = user32.MonitorFromWindow(hwnd, 2)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    m = info.rcMonitor
    if (rect.left, rect.top, rect.right, rect.bottom) != (m.left, m.top, m.right, m.bottom):
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return None
    name = next((n for p, _pp, n in running_processes() if p == pid.value), "")
    if not name or name.lower() in NOT_GAMES:
        return None
    return int(hwnd), pid.value, name


@register("app_audio")
class AppAudioSource(Source):
    """The sound of a few apps (by exe name), or of the full-screen game in front."""

    no_picture = True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._captures: dict[int, _ProcessCapture] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._rescan = threading.Event()
        self._thread: threading.Thread | None = None
        self._game: tuple[int, str] | None = None
        self._failed: dict[int, tuple[float, float]] = {}  # pid -> (try again at, last wait)
        self._device = None  # a DesktopAudioSource when the sound comes from an output (settings "device")
        self._engine_has_it = False  # the engine reads the apps (audio/native_mixer.py): no reader here
        # the process ids the engine should read now (sorted); None: an output's sound, no apps to name
        self.engine_apps: tuple[int, ...] | None = None if settings.get("device") else ()
        self.status = "starting"

    @property
    def engine_reads_here(self) -> bool:
        """Windows reads the apps in the engine (one thread for all of them), and an output device ("device") as it
        does Desktop Sound's; a Mac's and Linux's stay with Python's readers. SPRIGCAST_NO_NATIVE_APP_SOUND=1 keeps
        Windows' in Python too."""
        if sys.platform != "win32" or os.environ.get("SPRIGCAST_NO_NATIVE_APP_SOUND"):
            return False
        if self.settings.get("device"):
            return self._device is not None and self._device.engine_reads_here
        return windows_build() >= 19041

    def native_capture(self) -> tuple[str, int]:
        """The engine reads these apps' sound itself (sprigcore.APPS): Python had a reader thread per app, six on a
        4 GB PC and one of them busy through its freezes (Mikedog151, build 48)."""
        device = self._device
        if device is not None:
            return device.native_capture()
        from sprigcast.sprigcore import APPS

        return ("", APPS)

    def engine_captures(self, on: bool) -> None:
        """The engine reads the apps (on): Python's readers close, and open again when off."""
        device = self._device
        if device is not None:
            self._engine_has_it = on
            device.engine_captures(on)
            return
        if on != self._engine_has_it:
            self._engine_has_it = on
            log.info("%s: %s", self.id, "the engine reads the apps' sound; Python's readers close" if on
                     else "Python reads the apps' sound again")
            self._rescan.set()

    @property
    def size(self) -> tuple[int, int]:
        return (0, 0)

    @property
    def gain(self) -> float:
        if self.settings.get("muted"):
            return 0.0
        return float(10 ** (float(self.settings.get("volume_db", 0.0)) / 20))

    def read_block(self, n: int) -> np.ndarray:
        device = self._device
        if device is not None:
            self.status = device.status
            return device.read_block(n)
        with self._lock:
            captures = list(self._captures.values())
        if not captures:
            return np.zeros((n, CHANNELS), dtype=np.float32)
        out = captures[0].ring.read(n)
        for capture in captures[1:]:
            out += capture.ring.read(n)
        return out

    def start(self) -> None:
        self.engine_apps = None if self.settings.get("device") else ()
        if self.settings.get("device"):
            from sprigcast.sources.audio import DesktopAudioSource

            self._device = DesktopAudioSource(f"{self.id}-device", {"device": str(self.settings["device"])})
            self._device.start()
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name=f"app-audio-{self.id}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        device, self._device = self._device, None
        if device is not None:
            device.stop()
        self._stop.set()
        self._rescan.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None
        self._close_all()

    def needs_new(self, settings: dict[str, Any]) -> bool:
        """From apps to an output, back, or another output: a new source opens while this one closes (closing
        waits for its threads, which froze the picture when it happened on the render thread)."""
        return settings.get("device") != self.settings.get("device")

    def update(self, settings: dict[str, Any]) -> None:
        moved = settings.get("device") != self.settings.get("device")
        changed = any(settings.get(k) != self.settings.get(k)
                      for k in ("apps", "apps_own", "pids", "preset", "auto_game"))
        super().update(settings)
        if moved:  # from apps to an output or back, or another output: start again
            self.stop()
            self.start()
        elif changed:
            self._rescan.set()

    def targets(self, processes: list[tuple[int, int, str]]) -> dict[int, str]:
        """pid -> exe of what to capture now (the apps' root processes, plus the game in front)."""
        pids = wanted_pids(self.settings)
        if pids:  # just those processes (and what they started), while they run
            return {pid: name for pid, _parent, name in processes if pid in pids}
        found = root_processes(processes, wanted_apps(self.settings))
        if follows_game(self.settings):
            alive = {pid for pid, _p, _n in processes}
            front = fullscreen_app()
            if front is not None:
                self._game = front
            if self._game is not None and self._game[0] in alive:  # keep the game while you alt-tab
                found[self._game[0]] = self._game[1]
            else:
                self._game = None
        return found

    def _run(self) -> None:
        if sys.platform == "win32":
            if windows_build() < 19041:
                self.status = "unavailable: needs Windows 10 (2004) or newer"
                return
            _com_init()
        elif sys.platform.startswith("linux"):
            from sprigcast.sources import pulse

            if not pulse.available():
                self.status = "unavailable: " + pulse.NEEDS
                return
        try:
            while not self._stop.is_set():
                self._rescan.clear()
                try:
                    self._sync(self.targets(running_processes()))
                except Exception as exc:
                    log.info("%s: app sound scan failed: %s", self.id, exc)
                self._rescan.wait(SCAN_SECONDS)
        finally:
            self._close_all()

    def _sync(self, wanted: dict[int, str]) -> None:
        self.engine_apps = tuple(sorted(wanted))
        if self._engine_has_it:  # the engine opens them (audio/native_mixer.py hands it engine_apps)
            self._close_all()
            self._failed.clear()
            names = sorted(set(wanted.values()), key=str.lower)
            self._say(names)
            return
        for pid in set(self._failed) - set(wanted):
            del self._failed[pid]  # gone: a new process with that id starts fresh
        with self._lock:
            current = dict(self._captures)
        for pid in set(current) - set(wanted):
            current[pid].close()
            with self._lock:
                self._captures.pop(pid, None)
        for pid, name in wanted.items():
            capture = current.get(pid)
            if capture is not None and capture.alive:
                continue
            now = time.monotonic()
            if capture is not None:  # its stream ended while the app runs on: wait a little before asking again
                capture.close()
                with self._lock:
                    self._captures.pop(pid, None)
                if pid not in self._failed:
                    self._failed[pid] = (now + RETRY_FIRST_S, RETRY_FIRST_S / 2)
            failed = self._failed.get(pid)
            if failed is not None and now < failed[0]:
                continue  # it refused lately: asking Windows again every scan cost handles each time
            try:
                capture = _open_capture(pid, name, self.id)
            except Exception as exc:  # the app closed meanwhile, or Windows refused
                wait = min(RETRY_MAX_S, (failed[1] * 2) if failed else RETRY_FIRST_S)
                self._failed[pid] = (now + wait, wait)
                log.info("%s: can't catch %s (%d), trying again in %.0f s: %s", self.id, name, pid, wait, exc)
                continue
            self._failed.pop(pid, None)
            with self._lock:
                self._captures[pid] = capture
        with self._lock:
            names = sorted({c.name for c in self._captures.values()}, key=str.lower)
        self._say(names)

    def _say(self, names: list[str]) -> None:
        """The status: the apps heard now, or what it waits for."""
        if names:
            self.status = "capturing " + ", ".join(n[:-4] if n.lower().endswith(".exe") else n for n in names)
        elif follows_game(self.settings) and not wanted_apps(self.settings):
            self.status = "waiting for a full-screen game"
        else:
            self.status = "waiting for " + describe(self.settings)

    def _close_all(self) -> None:
        with self._lock:
            captures, self._captures = list(self._captures.values()), {}
        for capture in captures:
            capture.close()


def _open_capture(pid: int, name: str, owner: str):
    """One app's sound, the way this system has: Windows' process loopback, a Mac's Core Audio tap or Linux's
    sound streams. Mac and Linux take the app's whole process tree (Windows does that by itself)."""
    if sys.platform == "win32":
        return _ProcessCapture(pid, name, owner)
    pids = tree(running_processes(), pid)
    if sys.platform == "darwin":
        from sprigcast.sources.mac_desktop_sound import AppCapture
    else:
        from sprigcast.sources.pulse import AppCapture
    return AppCapture(pids, name, owner)


# --- Windows: process loopback through WASAPI (ctypes COM) ---------------------------------------

def _com_init() -> None:
    import ctypes

    ctypes.windll.ole32.CoInitializeEx(None, 0x0)  # multithreaded; S_FALSE if already done is fine


def _guid(text: str):
    import ctypes
    import uuid

    class GUID(ctypes.Structure):
        _fields_ = [("data", ctypes.c_ubyte * 16)]

    g = GUID()
    ctypes.memmove(g.data, uuid.UUID(text).bytes_le, 16)
    return g


IID_IUNKNOWN = "00000000-0000-0000-C000-000000000046"
IID_IAGILE = "94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90"
IID_HANDLER = "41D949AB-9862-444A-80F6-C261334DA5EB"
IID_IAUDIOCLIENT = "1CB9AD4C-DBFA-4c32-B178-C2F568A703B2"
IID_CAPTURE = "C8ADBD64-E71E-48a0-A4DE-185C395CD317"
LOOPBACK_PATH = "VAD\\Process_Loopback"
FLAGS = 0x00020000 | 0x00040000 | 0x80000000 | 0x08000000  # loopback, event, auto-convert, good resampling
SILENT = 0x2
# What Windows holds for us between reads, in 100 ns units: 1 s. Shared mode still wakes the reader every device
# period (about 10 ms), so this adds no delay; it only lets a starved reader catch up instead of losing sound. At
# 20 ms, desktop sound ran dry for 3 minutes while Firefox and Windows Update held a 4 GB PC at 100%
# (Mikedog151, build 27, 2026-11-29).
BUFFER_HNS = 10_000_000


def _method(ptr, index: int, *argtypes):
    """A COM method from the object's vtable, called with the object as `this`. Raises on failure."""
    import ctypes

    vtable = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)
    fn = proto(vtable[index])
    return lambda *args: fn(ptr, *args)


def _release(ptr) -> None:
    import ctypes

    if ptr:
        vtable = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])(ptr)


# Every handler Windows was ever given, kept for good: Windows calls a handler's Release (and sometimes
# QueryInterface) on its own thread after the completion, at a moment of its choosing. A handler or its callbacks
# freed by then crashed SprigCast inside MMDevAPI.dll (Mikedog151, build 38 and Beta 0.5, both at start-up while app
# sounds opened: access violation at MMDevAPI+0x38fd6 -> libffi). Each is 8 bytes; the callbacks are made once.
_HANDLERS: list = []
_WAITING: dict[int, tuple[threading.Event, dict[str, Any]]] = {}  # handler address -> (done, result)
_WAITING_LOCK = threading.Lock()


@functools.cache
def _activation_types():
    """The structures _activate passes to Windows, made once (see _process_entry for why)."""
    import ctypes
    from ctypes import wintypes

    class LoopbackParams(ctypes.Structure):
        _fields_ = [("activation_type", ctypes.c_int), ("pid", wintypes.DWORD), ("mode", ctypes.c_int)]

    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.c_void_p)]

    class PropVariant(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                    ("r3", ctypes.c_ushort), ("blob", Blob)]

    QI = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    REF = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
    COMPLETED = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p)

    class VTable(ctypes.Structure):
        _fields_ = [("qi", QI), ("add", REF), ("release", REF), ("completed", COMPLETED)]

    class Handler(ctypes.Structure):
        _fields_ = [("vtable", ctypes.POINTER(VTable))]

    return LoopbackParams, Blob, PropVariant, QI, REF, COMPLETED, VTable, Handler


@functools.cache
def _callbacks():
    """The handler's methods, made once and kept for the life of SprigCast (see _HANDLERS): IUnknown that never
    frees anything, and ActivateCompleted, which hands the client to whichever _activate gave Windows that
    handler (by its address)."""
    import ctypes

    _LoopbackParams, _Blob, _PropVariant, QI, REF, COMPLETED, VTable, _Handler = _activation_types()
    known = {bytes(_guid(i).data) for i in (IID_IUNKNOWN, IID_IAGILE, IID_HANDLER)}

    def qi(this, riid, out):
        if bytes(ctypes.string_at(riid, 16)) in known:
            out[0] = this
            return 0
        out[0] = None
        return -2147467262  # E_NOINTERFACE

    def completed(this, operation):
        with _WAITING_LOCK:
            waiting = _WAITING.get(this)
        if waiting is None:
            return 0  # too late: _activate gave up waiting (its handler stays, unused)
        done, result = waiting
        try:
            hr = ctypes.c_long()
            unknown = ctypes.c_void_p()
            _method(operation, 3, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                ctypes.byref(hr), ctypes.byref(unknown))
            if hr.value < 0:
                result["error"] = OSError(f"Windows refused the app's sound (0x{hr.value & 0xFFFFFFFF:08X})")
            else:
                result["client"] = unknown.value
        except Exception as exc:  # noqa: BLE001 (handed to the waiting _activate)
            result["error"] = exc
        done.set()
        return 0

    return VTable(QI(qi), REF(lambda _this: 1), REF(lambda _this: 1), COMPLETED(completed))


def _activate(pid: int, exclude: bool = False):
    """IAudioClient for one process tree's sound, or (exclude) every sound but that tree's (blocks up to 5 s for
    Windows to hand it over)."""
    import ctypes
    from ctypes import wintypes

    LoopbackParams, Blob, PropVariant, _qi, _ref, _completed, _vtable, Handler = _activation_types()
    params = LoopbackParams(1, pid, 1 if exclude else 0)  # PROCESS_LOOPBACK, include (0) or exclude (1) the tree
    prop = PropVariant(vt=65, blob=Blob(ctypes.sizeof(params), ctypes.cast(ctypes.pointer(params), ctypes.c_void_p)))
    done = threading.Event()
    result: dict[str, Any] = {}
    HRESULT = ctypes.HRESULT
    handler = Handler(ctypes.pointer(_callbacks()))
    with _WAITING_LOCK:
        _HANDLERS.append((handler, params, prop))  # never freed: Windows may still call it (see _HANDLERS)
        _WAITING[ctypes.addressof(handler)] = (done, result)
    operation = ctypes.c_void_p()
    activate = ctypes.windll.mmdevapi.ActivateAudioInterfaceAsync
    activate.restype = HRESULT
    activate.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.POINTER(ctypes.c_void_p)]
    iid = _guid(IID_IAUDIOCLIENT)
    try:
        activate(LOOPBACK_PATH, ctypes.byref(iid), ctypes.byref(prop), ctypes.byref(handler),
                 ctypes.byref(operation))
        finished = done.wait(5)
    finally:
        with _WAITING_LOCK:
            _WAITING.pop(ctypes.addressof(handler), None)  # a completion after this finds nobody waiting
    _release(operation.value)
    if not finished:
        raise TimeoutError("Windows didn't hand over the app's sound")
    if "error" in result:
        raise result["error"]
    if not result.get("client"):
        raise RuntimeError("no audio client")
    return result["client"]


class _ProcessCapture:
    """One app's sound (its whole process tree) as 48 kHz stereo float, read by its own thread."""

    def __init__(self, pid: int, name: str, owner: str, exclude: bool = False):
        import ctypes
        from ctypes import wintypes

        self.pid, self.name, self.owner = pid, name, owner
        self.ring = AudioRing()
        self._stop = threading.Event()
        self.alive = True
        self._client = _activate(pid, exclude)
        self._capture = None
        self._event = None
        try:
            class WaveFormat(ctypes.Structure):
                _pack_ = 1
                _fields_ = [("tag", ctypes.c_ushort), ("channels", ctypes.c_ushort), ("rate", ctypes.c_uint),
                            ("bytes_per_sec", ctypes.c_uint), ("block", ctypes.c_ushort),
                            ("bits", ctypes.c_ushort), ("extra", ctypes.c_ushort)]

            fmt = WaveFormat(3, CHANNELS, SAMPLE_RATE, SAMPLE_RATE * 4 * CHANNELS, 4 * CHANNELS, 32, 0)
            _method(self._client, 3, ctypes.c_int, wintypes.DWORD, ctypes.c_longlong, ctypes.c_longlong,
                    ctypes.c_void_p, ctypes.c_void_p)(0, FLAGS, BUFFER_HNS, 0, ctypes.byref(fmt), None)
            kernel32 = ctypes.windll.kernel32
            kernel32.CreateEventW.restype = wintypes.HANDLE
            self._event = kernel32.CreateEventW(None, False, False, None)
            _method(self._client, 13, wintypes.HANDLE)(self._event)
            capture = ctypes.c_void_p()
            iid = _guid(IID_CAPTURE)
            _method(self._client, 14, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                ctypes.byref(iid), ctypes.byref(capture))
            self._capture = capture.value
            _method(self._client, 10)()  # Start
        except Exception:
            self.close()
            raise
        self._thread = threading.Thread(target=self._read, name=f"app-audio-{owner}-{pid}", daemon=True)
        self._thread.start()

    def _read(self) -> None:
        import ctypes
        from ctypes import wintypes

        _com_init()
        from sprigcast.core.pacing import ABOVE_NORMAL, raise_thread_priority

        # Ahead of the app's other threads, below the render thread: at "highest" each app's sound reader drew
        # level with it, and cameras and capture cards turned laggy on the PC (build 29, 2026-11-30). The 1 s
        # buffer above is what keeps a starved reader from losing sound.
        raise_thread_priority(ABOVE_NORMAL)
        kernel32 = ctypes.windll.kernel32
        get_buffer = _method(self._capture, 3, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32),
                             ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p)
        release = _method(self._capture, 4, ctypes.c_uint32)
        next_size = _method(self._capture, 5, ctypes.POINTER(ctypes.c_uint32))
        data, frames, flags, packet = ctypes.c_void_p(), ctypes.c_uint32(), wintypes.DWORD(), ctypes.c_uint32()
        try:
            while not self._stop.is_set():
                kernel32.WaitForSingleObject(self._event, 100)
                next_size(ctypes.byref(packet))
                while packet.value and not self._stop.is_set():
                    get_buffer(ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags), None, None)
                    count = frames.value
                    if count:
                        if flags.value & SILENT or not data.value:
                            block = np.zeros((count, CHANNELS), dtype=np.float32)
                        else:
                            raw = ctypes.string_at(data.value, count * 4 * CHANNELS)
                            block = np.frombuffer(raw, dtype=np.float32).reshape(count, CHANNELS).copy()
                        self.ring.write(block)
                    release(count)
                    next_size(ctypes.byref(packet))
        except Exception as exc:  # the app closed: its stream goes invalid
            log.info("%s: %s (%d) stopped: %s", self.owner, self.name, self.pid, exc)
        self.alive = False
        if self._stop.is_set():
            self._free()  # close() may have given up waiting for this thread: what it reads is let go here

    CLOSE_WAIT_S = 1.0

    def close(self) -> None:
        """Stop reading and let go of Windows' objects, but never while the reading thread may still be inside
        them. It used to wait 1 s for that thread and free them regardless: on a PC stalled for 14 s (a 4 GB PC
        downloading an update) the thread was still reading, and SprigCast closed with "Access violation in
        mmdevapi.DLL", taking the update with it (Mikedog151, 2026-11-27). A thread that is slow to stop now
        frees them itself when it does."""
        self._stop.set()
        self.alive = False
        thread = getattr(self, "_thread", None)
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=self.CLOSE_WAIT_S)
            if thread.is_alive():
                log.info("%s: %s (%d) is slow to stop reading; it lets go of its sound when it does", self.owner,
                         self.name, self.pid)
                return
        self._free()

    def _free(self) -> None:
        import ctypes

        with self.__dict__.setdefault("_free_lock", threading.Lock()):
            client, capture, event = self._client, self._capture, self._event
            self._capture = self._client = self._event = None
        try:
            if client:
                _method(client, 11)()  # Stop
        except Exception:  # noqa: BLE001 - already stopped, or the app is gone
            pass
        _release(capture)
        _release(client)
        if event:
            ctypes.windll.kernel32.CloseHandle(event)
