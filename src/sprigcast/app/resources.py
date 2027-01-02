"""What SprigCast costs the PC right now: its CPU share, its memory, and how busy the GPU is.

Shown in the status bar every two seconds so any change (a new source, Eco settings) shows its
effect straight away. The GPU reading comes from nvidia-smi on a background thread, since it can
take a moment; without an NVIDIA card it is simply left out.
"""

from __future__ import annotations

import functools

import os
import sys
import threading
import time
from sprigcast.core.lang import tr

try:
    import psutil
except ImportError:  # optional: the meter shows nothing without it
    psutil = None

GPU_EVERY_S = 3.0
MB = 2 ** 20  # what Task Manager and Activity Monitor call a MB: in millions of bytes SprigCast read 5% more than they did
HELPERS_EVERY_S = 10.0  # how often the list of SprigCast's helper processes is looked up again



def _child_pids(process) -> set[int]:
    """The processes SprigCast started, its children's children too. On Windows from one shared process snapshot
    (sources/app_audio.running_processes, about a millisecond): psutil's children() asks Windows about every
    process while holding Python's lock, and every HELPERS_EVERY_S that made the engine's frames about 30 ms late
    (Dew, build 39, 2026-12-03)."""
    if sys.platform == "win32":
        from sprigcast.sources.app_audio import running_processes, tree

        return tree(running_processes(), process.pid) - {process.pid}
    return {child.pid for child in process.children(recursive=True)}

class ResourceMeter:
    def __init__(self, gpu: bool = True):
        self._process = psutil.Process(os.getpid()) if psutil else None
        self._cores = (psutil.cpu_count() or 1) if psutil else 1
        if self._process is not None:
            self._process.cpu_percent()  # the first call only starts the measurement
        self.gpu_pct: float | None = None
        # SprigCast's own helpers (capture, pages, plugins, sounds): counted in, or the numbers read low. Garden
        # check said "CPU 4%, 312 MB" while the page and capture helpers used as much again (user 2026-12-03:
        # nothing told to streamers may mislead). Looked up on a thread, read here.
        self._helpers: dict[int, object] = {}
        self._helpers_at = float("-inf")
        self._helpers_job: threading.Thread | None = None
        self._stop = threading.Event()
        self._gpu_thread = None
        if gpu:
            self._gpu_thread = threading.Thread(target=self._poll_gpu, name="sprigcast-gpu-meter", daemon=True)
            self._gpu_thread.start()

    def _poll_gpu(self) -> None:
        from sprigcast.app.doctor import gpu_load

        while True:
            self.gpu_pct = gpu_load()
            if self.gpu_pct is None or self._stop.wait(GPU_EVERY_S):
                return  # no NVIDIA tools, or stopping

    def stop(self) -> None:
        self._stop.set()

    def _ram_bytes(self) -> int:
        return _private_working_set(self._process)

    def _look_up_helpers(self) -> None:
        """Every HELPERS_EVERY_S, on a thread: the processes SprigCast started, kept so their CPU use is measured
        between readings (a Process object remembers its last reading)."""
        now = time.monotonic()
        if now - self._helpers_at < HELPERS_EVERY_S or (self._helpers_job is not None and self._helpers_job.is_alive()):
            return
        self._helpers_at = now

        def look() -> None:
            try:
                pids = _child_pids(self._process)
            except (psutil.Error, OSError):
                return
            kept = {}
            for pid in pids:
                proc = self._helpers.get(pid)
                if proc is None:
                    try:
                        proc = psutil.Process(pid)
                    except (psutil.Error, OSError):
                        continue
                kept[pid] = proc
            for pid, proc in kept.items():
                if pid not in self._helpers:
                    try:
                        proc.cpu_percent()  # starts its measurement; counted from the next reading
                    except (psutil.Error, OSError):
                        pass
            self._helpers = kept

        self._helpers_job = threading.Thread(target=look, name="sprigcast-helper-meter", daemon=True)
        self._helpers_job.start()

    def _helpers_use(self) -> tuple[float, float]:
        """(CPU % of one core, memory in bytes) of SprigCast's helper processes, as last measured."""
        cpu = ram = 0.0
        for pid, proc in list(self._helpers.items()):
            try:
                cpu += proc.cpu_percent()
                ram += _helper_ram(pid, proc)
            except (psutil.Error, OSError):
                continue
        return cpu, ram

    def sample(self) -> dict:
        """{"cpu": % of the whole PC, "ram_mb": memory, "gpu": % or None}; {} without psutil.

        cpu and ram_mb are SprigCast with its helper processes; own_cpu and own_ram_mb are the main process alone.
        "gpu" is the whole graphics card (games and other apps too)."""
        if self._process is None:
            return {}
        try:
            own_cpu = self._process.cpu_percent() / self._cores
            own_ram = self._ram_bytes() / MB
        except (psutil.Error, OSError):
            return {}
        self._look_up_helpers()
        helper_cpu, helper_ram = self._helpers_use()
        from sprigcast.app.gpu_usage import windows_encoder_load

        return {"cpu": own_cpu + helper_cpu / self._cores, "ram_mb": own_ram + helper_ram / MB,
                "own_cpu": own_cpu, "own_ram_mb": own_ram, "helpers": len(self._helpers),
                "gpu": self.gpu_pct, "encoder": windows_encoder_load(), "at": time.monotonic()}


def memory_tip(sample: dict | None) -> str:
    """The same words wherever SprigCast's memory is shown (status pill, Garden check, All the Numbers): it is the
    main program with its helpers, and helpers come and go (a web page leaf, a capture), so the number moves
    with them (Dew, 0.7 test build 3: 252, 168 and 436 MB in four minutes read as three different things)."""
    if not sample or sample.get("ram_mb") is None:
        return ""
    own = sample.get("own_ram_mb")
    if own is None:
        return tr("SprigCast and its helpers")
    words = tr("SprigCast {own} MB, its helpers (web pages, captures) {helpers} MB",
               own=format(own, ".0f"), helpers=format(max(0.0, sample["ram_mb"] - own), ".0f"))
    if sys.platform == "win32":  # which of Windows' numbers it is (Dew, build 18: 313 here, 942 as "private")
        words += "\n" + tr("In use now, as Task Manager's Memory column counts it")
    return words


def _helper_ram(pid: int, proc) -> float:
    """A helper's memory as Task Manager's "Memory" column shows it, like the main process's own: on Windows its
    private working set. Private bytes counted memory that was only set aside (Dew, 0.7 build 3 stream: the
    captions helper had 662 MB committed but 145 MB in RAM, and SprigCast read 2,569 MB with the main program at
    about 850)."""
    if sys.platform == "win32":
        fast = windows_private_working_set(pid)
        if fast is not None:
            return float(fast)
    return _helper_bytes(proc.memory_info())


def _helper_bytes(info) -> float:
    """A helper's own memory, without the libraries every process shares (counting those once per helper made the
    page helpers read as hundreds of MB more than they hold): Windows' private bytes, Linux's resident less shared."""
    private = getattr(info, "private", None)
    if private:
        return float(private)
    return float(max(0, info.rss - (getattr(info, "shared", 0) or 0)))


def memory_text(process) -> str:
    """SprigCast's memory as Task Manager's "Memory" column shows it, plus everything in RAM (shared files too)."""
    own = _private_working_set(process) / MB
    try:
        everything = process.memory_info().rss / MB
    except (psutil.Error, OSError):
        return f"{own:.0f} MB"
    return f"{own:.0f} MB ({everything:.0f} MB with shared)" if everything > own + 1 else f"{own:.0f} MB"


def _private_working_set(process) -> int:
    """What Task Manager's "Memory" column shows on Windows (private working set); RSS elsewhere.

    RSS also counts shared files such as GPU driver DLLs and fonts, which other apps share and Windows
    can drop at any time, so it reads higher than Task Manager.

    Windows keeps this number ready (GetProcessMemoryInfo), so reading it is instant. psutil's USS
    walks every page of the process instead, which held up the render thread long enough to leave
    an empty frame in recordings every time the meter refreshed (every two seconds).
    """
    if sys.platform == "win32":
        fast = windows_private_working_set()
        if fast is not None:
            return fast
        try:
            return process.memory_full_info().uss
        except (psutil.Error, OSError):
            pass
    return process.memory_info().rss


@functools.cache
def _counters_type():
    """PROCESS_MEMORY_COUNTERS_EX2 (Windows 10 1809 and later), made once: it's read every second."""
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (name, ctypes.c_size_t)
            for name in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                         "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage",
                         "PeakPagefileUsage", "PrivateUsage", "PrivateWorkingSetSize", "SharedCommitUsage")
        ]

    return Counters


PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def windows_private_working_set(pid: int | None = None) -> int | None:
    """A process's private working set in bytes from PROCESS_MEMORY_COUNTERS_EX2, or None: this one, or the helper
    with that pid (Task Manager's "Memory" column for it)."""
    import ctypes
    from ctypes import wintypes

    Counters = _counters_type()

    try:
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        get_info = kernel32.K32GetProcessMemoryInfo
        get_info.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
        get_info.restype = wintypes.BOOL
        counters = Counters(cb=ctypes.sizeof(Counters))
        if pid is not None:
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not handle:
                return None
            try:
                if not get_info(handle, ctypes.byref(counters), counters.cb):
                    return None
            finally:
                kernel32.CloseHandle(handle)
        elif not get_info(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return None  # older Windows without the EX2 layout
        # Windows 10 22H2 takes the EX2 layout and leaves its new numbers at zero: the status bar said
        # "RAM 0 MB" there and the memory warning could never fire (sim PC, build 22). The whole working set
        # is the next best number that is just as quick to read.
        return int(counters.PrivateWorkingSetSize) or int(counters.WorkingSetSize) or None
    except (AttributeError, OSError):
        return None


def describe(sample: dict) -> str:
    """"CPU 4% · RAM 312 MB · GPU 18%" for the status bar."""
    if not sample:
        return ""
    text = tr("CPU {cpu}% · RAM {ram} MB", cpu=format(sample["cpu"], ".0f"), ram=format(sample["ram_mb"], ".0f"))
    if sample.get("gpu") is not None:
        text += tr(" · GPU {gpu}%", gpu=format(sample["gpu"], ".0f"))
    return text


HIGH_RAM_MB = 2000  # SprigCast normally sits well under this, even recording both canvases with replay on


def ram_warning(sample: dict) -> str:
    """A short warning when SprigCast's memory is unusually high, else "". The main process alone, as the limit
    was set for (helpers such as the page process are counted in the numbers shown, not in this warning)."""
    ram = (sample.get("own_ram_mb", sample.get("ram_mb")) if sample else None)
    if ram is None or ram < HIGH_RAM_MB:
        return ""
    return (f"SprigCast is using {ram / 1000:.1f} GB of memory, more than usual. If it keeps climbing, "
            "please save the log and tell us what was running.")
