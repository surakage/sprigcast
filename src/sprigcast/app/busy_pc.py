"""Say so when the PC itself is busy, and name the other apps keeping it busy.

On the user's PC (2026-11-15) the CPU sat at 55-81% with two copies of OBS, Meld Studio, Camera Hub and
Streamfog open, and a recording dropped 3,489 frames in bursts that looked like SprigCast's fault.
When the whole PC's CPU or graphics card stays above BUSY_PCT for BUSY_FOR_S, SprigCast names the
heaviest other apps once (then at most every WARN_EVERY_S).
"""

from __future__ import annotations

import os
import sys
import time

from sprigcast.core.systems import MACHINE  # what the streamer calls it: Mac, PC or computer (re-exported)

BUSY_PCT = 80.0
BUSY_FOR_S = 60.0
WARN_EVERY_S = 600.0
# For the log only: the CPU pinned for a few seconds, and who had it. On the user's PC (live, 2026-11-21) the CPU
# sat at 100% for three minutes with SprigCast at 15%; viewers heard choppy voice and the log couldn't say why.
SPIKE_PCT = 90.0
SPIKE_FOR_S = 5.0
SPIKE_EVERY_S = 60.0

# Process names (lower case) of apps people stream with, by the name they know them as.
KNOWN = {
    "obs64.exe": "OBS", "obs32.exe": "OBS", "obs": "OBS",
    "meld studio.exe": "Meld Studio", "meldstudio.exe": "Meld Studio", "meld.exe": "Meld Studio",
    "streamlabs obs.exe": "Streamlabs", "streamlabs desktop.exe": "Streamlabs",
    "camera hub.exe": "Camera Hub", "elgatocamerahub.exe": "Camera Hub",
    "streamfog.exe": "Streamfog",
    "tiktok live studio.exe": "TikTok LIVE Studio", "tiktoklivestudio.exe": "TikTok LIVE Studio",
    "xsplit.core.exe": "XSplit", "twitch studio.exe": "Twitch Studio",
    "nvidia broadcast.exe": "NVIDIA Broadcast", "wavelink.exe": "Wave Link",
}
# Work Windows does by itself that can wait until after a stream, by the name people know it as, and what to do
# about it. On the user's PC (live, 2026-11-21) a Defender scan held the CPU at 100% and the voice went choppy.
BACKGROUND = {
    "msmpeng.exe": "Windows Defender", "mpcmdrun.exe": "Windows Defender", "mrt.exe": "Windows Defender",
    "tiworker.exe": "Windows Update", "trustedinstaller.exe": "Windows Update", "wuauclt.exe": "Windows Update",
    "musnotification.exe": "Windows Update", "usoclient.exe": "Windows Update",
    "searchindexer.exe": "Windows Search", "searchprotocolhost.exe": "Windows Search",
    "searchfilterhost.exe": "Windows Search",
}
ADVICE = {
    "Windows Defender": "schedule its scans outside stream hours",
    "Windows Update": "let it finish before you go live",
    "Windows Search": "let it finish before you go live",
}
BACKGROUND_PCT = 10.0  # of the whole PC: a background job using this much is worth saying
BLAME_PCT = 25.0  # ... once it uses this much, or more than any other app (a tester's note blamed Defender at 10%
# of a CPU pinned by other things, 2026-11-27)
HEAVY_PCT = 25.0  # any other program using this much is named in the Stream doctor
IGNORE = {"system idle process", "idle", "system", "sprigcast.exe", "sprigcast", "python.exe",
          "pythonw.exe"}


class BusyWatch:
    """feed() a reading every few seconds; it says when a warning is due."""

    def __init__(self, clock=time.monotonic, pct: float = BUSY_PCT, for_s: float = BUSY_FOR_S,
                 every_s: float = WARN_EVERY_S):
        self._clock = clock
        self._since: float | None = None
        self._warned = float("-inf")
        self.pct, self.for_s, self.every_s = pct, for_s, every_s

    def feed(self, cpu: float | None, gpu: float | None) -> bool:
        now = self._clock()
        if max(cpu or 0.0, gpu or 0.0) < self.pct:
            self._since = None
            return False
        if self._since is None:
            self._since = now
        if now - self._since < self.for_s or now - self._warned < self.every_s:
            return False
        self._warned = now
        return True


def friendly(name: str) -> str:
    key = name.lower()
    return KNOWN.get(key) or BACKGROUND.get(key) or (name[:-4] if key.endswith(".exe") else name)


def background_jobs(apps: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """Of (name, % of the whole PC) pairs: Windows' own jobs that can wait (Defender, Update, Search) using
    BLAME_PCT or more, or BACKGROUND_PCT and more than any other app, heaviest first."""
    names = set(BACKGROUND.values())
    most = max((pct for _n, pct in apps), default=0.0)
    return sorted(((n, pct) for n, pct in apps
                   if n in names and pct >= BACKGROUND_PCT and (pct >= BLAME_PCT or pct >= most)),
                  key=lambda a: -a[1])


def job_message(name: str, pct: float) -> str:
    """One background job, said plainly: "Windows Defender is using 38% of the CPU: schedule its scans outside
    stream hours." """
    return f"{name} is using {pct:.0f}% of the CPU: {ADVICE.get(name, 'let it finish before you go live')}."


def spike_watch(clock=time.monotonic) -> BusyWatch:
    """The log-only watch: the CPU at SPIKE_PCT or more for SPIKE_FOR_S (feed it the CPU only)."""
    return BusyWatch(clock, SPIKE_PCT, SPIKE_FOR_S, SPIKE_EVERY_S)


def cpu_by_app(wait: float = 1.0) -> dict[str, float] | None:
    """Each other app's CPU over `wait` seconds, in % of one core, by the name people know. Two looks at everything
    running (core/processes.py), one call each; None where it can't be asked that way (Linux)."""
    from sprigcast.core import processes

    try:
        before = {p.pid: p for p in processes.snapshot()}
        began = time.monotonic()
        time.sleep(wait)
        after = processes.snapshot()
        took = max(0.001, time.monotonic() - began)
    except OSError:
        return None
    mine = _own_family(os.getpid(), {p.pid: p.parent for p in after})
    use: dict[str, float] = {}
    for proc in after:
        if proc.pid in mine or not proc.name or proc.name.lower() in IGNORE:
            continue
        was = before.get(proc.pid)
        # One that started during the look used all of its time in it. Skipping those named "make 1%" while the
        # compilers it started every second had the Mac's CPU (Maple, 0.6 build 3).
        used = proc.cpu_s if was is None or was.name != proc.name else proc.cpu_s - was.cpu_s
        label = friendly(proc.name)
        use[label] = use.get(label, 0.0) + 100.0 * max(0.0, used) / took
    return use


def _own_family(me: int, parents: dict[int, int]) -> set[int]:
    """SprigCast and every program it started (its page helper QtWebEngineProcess, capture and sound helpers): never
    "another app" to close. The doctor told a Linux PC to close QtWebEngineProcess, SprigCast's own (row 179)."""
    mine = {me}
    grew = True
    while grew:
        grew = False
        for pid, parent in parents.items():
            if parent in mine and pid not in mine and pid != parent:
                mine.add(pid)
                grew = True
    return mine


def _cpu_by_app_psutil(wait: float) -> dict[str, float]:
    import psutil

    me = os.getpid()
    try:
        mine = {me, *(child.pid for child in psutil.Process(me).children(recursive=True))}
    except (psutil.Error, OSError):
        mine = {me}
    procs = []
    for proc in psutil.process_iter(["name"]):
        try:
            if proc.pid not in mine:
                proc.cpu_percent()  # starts the measurement
                procs.append(proc)
        except (psutil.Error, OSError):
            continue
    time.sleep(wait)
    use: dict[str, float] = {}
    seen = {proc.pid for proc in procs} | mine
    for proc in psutil.process_iter(["name"]):  # started during the look: all of its time was in it
        try:
            if proc.pid not in seen and (proc.info.get("name") or "").lower() not in IGNORE:
                times = proc.cpu_times()
                label = friendly(proc.info.get("name") or "")
                if label:
                    use[label] = use.get(label, 0.0) + 100.0 * (times.user + times.system) / wait
        except (psutil.Error, OSError):
            continue
    for proc in procs:
        try:
            name = proc.info.get("name") or ""
            if name.lower() in IGNORE:
                continue
            label = friendly(name)
            use[label] = use.get(label, 0.0) + proc.cpu_percent()
        except (psutil.Error, OSError):
            continue
    return use


def heavy_apps(limit: int = 3, wait: float = 1.0, with_use: bool = False) -> list:
    """The other apps using the most CPU right now, by the names people know (takes `wait` seconds).
    with_use: (name, % of the whole PC) pairs, heaviest first, whatever they are."""
    use = cpu_by_app(wait)
    if use is None:  # Linux: one process at a time
        try:
            use = _cpu_by_app_psutil(wait)
        except ImportError:
            return []
    cores = os.cpu_count() or 1
    ranked = sorted(use.items(), key=lambda kv: kv[1], reverse=True)
    if with_use:
        return [(name, pct / cores) for name, pct in ranked[:limit]]
    known = set(KNOWN.values())
    # Streaming apps first when they are busy at all, then whatever else is heaviest.
    heavy = [n for n, pct in ranked if pct / cores >= 2.0]
    waiting = {n for n, _pct in background_jobs([(n, pct / cores) for n, pct in ranked])}
    heavy = [n for n in heavy if n in waiting or n not in ADVICE]  # a job of Windows' own using little isn't named
    heavy.sort(key=lambda n: (n not in waiting, n not in known, -use[n]))  # a scan that can wait is said first
    return heavy[:limit]


# Parts of Windows nobody can close, by the names friendly() gives them. They were named as "using it too.
# Closing them helps" on a PC whose graphics card SprigCast itself had at 95% (Mikedog151, 2026-11-27: "audiodg and
# dwm", "Memory Compression, svchost and backgroundTaskHost").
WINDOWS_PARTS = {"audiodg", "dwm", "memory compression", "svchost", "backgroundtaskhost", "system", "csrss",
                 "registry", "fontdrvhost", "runtimebroker", "sihost", "taskhostw", "wininit", "winlogon", "lsass",
                 "services", "smss", "conhost", "dllhost", "ctfmon", "searchhost", "startmenuexperiencehost",
                 "shellexperiencehost", "textinputhost", "wmiprvse", "system interrupts", "explorer"}
# The same for Linux and Mac: the desktop itself and its sound and window servers. Stream Doctor told an Ubuntu VM
# to close gnome-shell, Ubuntu's own desktop (Lichen, build 21).
DESKTOP_PARTS = {"gnome-shell", "plasmashell", "xwayland", "xorg", "mutter", "kwin_x11", "kwin_wayland", "kwin",
                 "gnome-session-binary", "gnome-session", "gsd-xsettings", "gnome-software", "tracker-miner-fs-3",
                 "pipewire", "pipewire-pulse", "wireplumber", "pulseaudio", "systemd", "systemd-journald", "dbus-daemon",
                 "dbus-broker", "xdg-desktop-portal", "xdg-desktop-portal-gnome", "xdg-desktop-portal-kde", "kworker",
                 "ksoftirqd", "kswapd0", "windowserver", "kernel_task", "coreaudiod", "launchd", "mds", "mds_stores",
                 "mdworker", "mdworker_shared", "dock", "finder", "systemuiserver", "loginwindow"}
SYSTEM_PARTS = WINDOWS_PARTS | DESKTOP_PARTS


def system_part(name: str) -> bool:
    """A part of the system nobody can close (by the name friendly() gives it)."""
    return name.lower().removesuffix(".exe") in SYSTEM_PARTS


def busy_message(apps: list[str], cpu: float | None, gpu: float | None, own: float | None = None) -> str:
    """`own`: SprigCast's share of the whole CPU with its helpers. When SprigCast itself is most of a busy CPU, that
    is said, not "dropped frames come from other apps, not from SprigCast" (user 2026-12-03: nothing told to
    streamers may mislead)."""
    apps = [a for a in apps if a in ADVICE or not system_part(a)]
    cpu_busy = cpu is not None and cpu >= BUSY_PCT
    if cpu_busy and own is not None and own >= cpu / 2:
        return (f"Your {MACHINE} is busy (CPU {cpu:.0f}%), and SprigCast is {100 * own / cpu:.0f}% of that. Optimize can pick "
                f"lighter settings for this {MACHINE}.")
    parts = []
    if cpu is not None and cpu >= BUSY_PCT:
        parts.append(f"CPU {cpu:.0f}%")
    if gpu is not None and gpu >= BUSY_PCT:
        parts.append(f"graphics card {gpu:.0f}%")
    load = " and ".join(parts) or "busy"
    if gpu is not None and gpu >= BUSY_PCT and not (cpu is not None and cpu >= BUSY_PCT):
        # Only the graphics card is busy: Windows' own jobs (a Defender scan, updates) are found by CPU and don't
        # draw, so they aren't named (tester CRGPlays, 2026-11-27: "Windows Defender is using it" at graphics
        # 100%, while SprigCast drew on the laptop's small chip). Other apps (games, OBS) may well be drawing.
        apps = [a for a in apps if a not in ADVICE]
        if not apps:
            return (f"Your {MACHINE} is busy ({load}). Turning Preview off (right-click a canvas) or using fewer canvases "
                    "gives it room.")
    if not apps:
        return f"Your {MACHINE} is busy ({load}) with other work, which can cost SprigCast frames."
    if apps[0] in ADVICE:  # Windows' own job (heavy_apps puts it first): what to do about that one
        advice = ADVICE[apps[0]]
        return f"Your {MACHINE} is busy ({load}): {apps[0]} is using it. {advice[:1].upper()}{advice[1:]}."
    names = apps[0] if len(apps) == 1 else ", ".join(apps[:-1]) + " and " + apps[-1]
    verb = "is" if len(apps) == 1 else "are"
    return (f"Your {MACHINE} is busy ({load}): {names} {verb} using it too. "
            "Closing them helps if frames start dropping.")


def spike_line(apps: list[tuple[str, float]], cpu: float | None) -> str:
    """The log line for a pinned CPU: who had it."""
    who = ", ".join(f"{name} {pct:.0f}%" for name, pct in apps) or "no single app stood out"
    return f"{MACHINE[:1].upper()}{MACHINE[1:]} CPU {cpu or 0:.0f}% for {SPIKE_FOR_S:.0f} s or more; heaviest beside SprigCast: {who}"


# Another app using the graphics card in bursts while SprigCast misses frames. On the user's PC (2026-12-05, build
# 46) Streamer.bot's Speech to Text ran Whisper on the card every 5 s, even in silence: 293 frames went undrawn in
# 10 idle minutes with it on, none with it off, while the whole card read far from busy and SprigCast's own work
# stayed quick. Nothing said why. GpuHogWatch lines up the GPU meter's per-app reads (every few seconds, already
# taken) with the frames the engine left undrawn, and names an app only when it was using the card at most of the
# moments frames were missed, over several minutes: never a guess.
HOG_PCT = 3.0  # an app at this share of an engine, in a meter read, counts as using the card then
HOG_WINDOW_S = 300.0  # reads looked at
HOG_MIN_BEHIND = 6  # reads with frames undrawn needed before anyone is named
HOG_MATCH = 0.7  # the share of those reads the app must have been using the card in
HOG_EVERY_S = 1800.0  # said at most this often
# A DLL of these names in the app: it runs speech to text on the graphics card (whisper.cpp's GPU builds).
SPEECH_DLLS = ("whisper", "ggml-vulkan", "ggml-cuda")


class GpuHogWatch:
    """feed() each new GPU meter read; it returns (pid, frames undrawn in the window, reads behind) when an app is
    due to be named, else None."""

    def __init__(self, clock=time.monotonic, me: int | None = None):
        self._clock = clock
        self._me = os.getpid() if me is None else me
        self._reads: list[tuple[float, int, frozenset[int]]] = []  # (when, frames undrawn, pids using the card)
        self._said = float("-inf")
        self.ignore: set[int] = set()  # SprigCast's own helpers and Windows' parts, once found to be the one

    def let_off(self, pid: int) -> None:
        """Not an app to name (SprigCast's own helper, a part of Windows): left out from now on, and another
        app may be named at once."""
        self.ignore.add(pid)
        self._reads = [(when, frames, pids - {pid}) for when, frames, pids in self._reads]
        self._said = float("-inf")

    def feed(self, undrawn: int, processes: list[tuple[int, str, float]]) -> tuple[int, int, int] | None:
        now = self._clock()
        using = frozenset(pid for pid, _kind, pct in processes if pct >= HOG_PCT and pid != self._me and pid not in self.ignore)
        self._reads.append((now, max(0, int(undrawn)), using))
        self._reads = [r for r in self._reads if now - r[0] <= HOG_WINDOW_S]
        if now - self._said < HOG_EVERY_S:
            return None
        behind = [r for r in self._reads if r[1] > 0]
        if len(behind) < HOG_MIN_BEHIND:
            return None
        counts: dict[int, int] = {}
        for _when, _frames, pids in behind:
            for pid in pids:
                counts[pid] = counts.get(pid, 0) + 1
        if not counts:
            return None
        pid, hits = max(counts.items(), key=lambda kv: kv[1])
        if hits < HOG_MATCH * len(behind):
            return None
        self._said = now
        return pid, sum(r[1] for r in behind), len(behind)


def runs_speech_on_card(pid: int) -> bool:
    """Whether the app has a GPU speech-to-text library loaded (Windows lists each DLL it mapped)."""
    try:
        import psutil

        return any(any(part in os.path.basename(m.path).lower() for part in SPEECH_DLLS)
                   for m in psutil.Process(pid).memory_maps(grouped=True))
    except Exception:  # noqa: BLE001 (gone, or not allowed to look: then it isn't said)
        return False


def hog_message(name: str, frames: int, minutes: float, speech: bool) -> str:
    """"Streamer.bot keeps using your graphics card in bursts, and SprigCast missed 290 frames over the last 5
    minutes at those moments. Its speech to text runs on the graphics card: ..." """
    text = (f"{name} keeps using your graphics card in bursts, and SprigCast missed {frames} frames at those "
            f"moments over the last {minutes:.0f} minutes.")
    if speech:
        return text + (" Its speech to text runs on the graphics card: turn it off, switch it to the CPU or a "
                       "smaller model, or use SprigCast's own.")
    return text + " Closing it, or pausing what it's doing, gives SprigCast the card back."
