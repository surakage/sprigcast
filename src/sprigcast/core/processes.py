"""Every running process from one call to Windows (or one `ps` run on a Mac): id, parent, name and CPU time used.

psutil reads one process at a time, and for a process it may not open (Windows Defender, services) it falls back to
a walk over every process on the PC with Python's lock held, about 17 ms each. Naming the heaviest apps while the
PC's CPU was pinned took hundreds of those walks, and the window waited up to 3.4 s behind them (PC 2026-11-21, a
Defender scan). NtQuerySystemInformation gives all of it in one call that needs no rights and lets Python go on.
"""

from __future__ import annotations

import os
import struct
import sys
from typing import NamedTuple

SYSTEM_PROCESS_INFORMATION = 5
LENGTH_MISMATCH = 0xC0000004
# SYSTEM_PROCESS_INFORMATION on 64-bit Windows (the only kind SprigCast runs on): where each field starts.
NEXT, USER_TIME, KERNEL_TIME, NAME_LENGTH, NAME_BUFFER, PID, PARENT, ENTRY = 0, 40, 48, 56, 64, 80, 88, 96
# After each entry (256 bytes) come its threads, 80 bytes each: kernel and user time first, then whose and which it is.
THREADS, THREADS_AT, A_THREAD, THREAD_OF, THREAD_ID = 4, 256, 80, 40, 48


class Running(NamedTuple):
    pid: int
    parent: int
    name: str
    cpu_s: float  # CPU seconds used since it started, all cores added up


def parse(raw, text_at) -> list[Running]:
    """The entries of a SystemProcessInformation answer. text_at(address, characters) reads a name."""
    out: list[Running] = []
    at = 0
    while at + ENTRY <= len(raw):
        step = struct.unpack_from("<I", raw, at + NEXT)[0]
        user, kernel = struct.unpack_from("<qq", raw, at + USER_TIME)
        length = struct.unpack_from("<H", raw, at + NAME_LENGTH)[0]
        buffer, = struct.unpack_from("<Q", raw, at + NAME_BUFFER)
        pid, parent = struct.unpack_from("<QQ", raw, at + PID)
        name = text_at(buffer, length // 2) if buffer and length else ""
        out.append(Running(int(pid), int(parent), name, (user + kernel) / 1e7))  # times are in 100 ns
        if not step:
            break
        at += step
    return out


def parse_threads(raw, pid: int) -> dict[int, float]:
    """{thread id: CPU seconds} of one process in a SystemProcessInformation answer. Raises OSError when the answer
    isn't laid out as expected or the process isn't in it."""
    at = 0
    while at + ENTRY <= len(raw):
        step, count = struct.unpack_from("<II", raw, at)
        if struct.unpack_from("<Q", raw, at + PID)[0] == pid:
            end = at + THREADS_AT + count * A_THREAD
            if not count or end > len(raw) or (step and end > at + step):
                break
            found = {}
            for one in range(at + THREADS_AT, end, A_THREAD):
                kernel, user = struct.unpack_from("<qq", raw, one)
                whose, tid = struct.unpack_from("<QQ", raw, one + THREAD_OF)
                if whose != pid:
                    raise OSError("the list of threads isn't laid out as expected")
                found[int(tid)] = (kernel + user) / 1e7
            return found
        if not step:
            break
        at += step
    raise OSError("this process's threads aren't in the list")


def cpu_seconds(text: str) -> float:
    """ps's TIME column ("[dd-][hh:]mm:ss[.cc]") in seconds."""
    days, _, rest = text.strip().rpartition("-")
    total = 0.0
    for part in rest.split(":"):
        total = total * 60 + float(part)
    return total + 86400 * int(days or 0)


def parse_ps(text: str) -> list[Running]:
    """`ps -axo pid=,ppid=,time=,comm=` lines: comm is the program's path (spaces and all), its last part the name."""
    out: list[Running] = []
    for line in text.splitlines():
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        try:
            pid, parent, cpu = int(parts[0]), int(parts[1]), cpu_seconds(parts[2])
        except ValueError:
            continue
        out.append(Running(pid, parent, parts[3].strip().rsplit("/", 1)[-1], cpu))
    return out


def run_light(args: list[str], **kw):
    """subprocess.run without forking SprigCast's big process: posix_spawn (vfork on Linux, a syscall on a Mac).
    Each fork copied the page tables of the whole app with the frame thread frozen meanwhile, and ioreg every 3 s
    put a late frame on the Mac after every run, worse as memory grew (Maple, build 18: all 28 late frames in 60 s
    came right after one). CPython spawns only with close_fds off and a path with a folder in it; Python's own
    files aren't inherited anyway (PEP 446). Windows has no fork: as it was."""
    import shutil
    import subprocess

    if sys.platform != "win32" and not kw.get("cwd") and not kw.get("start_new_session"):
        exe = args[0] if "/" in args[0] else shutil.which(args[0])
        if exe:
            args = [exe, *args[1:]]
            kw.setdefault("close_fds", False)
    check = kw.pop("check", False)
    return subprocess.run(args, check=check, **kw)


def _mac_snapshot() -> list[Running]:
    """A Mac: one `ps` run (about 20 ms, Python free meanwhile). psutil asks the system once per process with
    Python's lock held, and every App sound row's scan behind it froze the whole window for 3-4 s on the 2018
    MacBook Pro (Maple, 0.6 build 3)."""
    import subprocess

    try:
        done = run_light(["/bin/ps", "-axo", "pid=,ppid=,time=,comm="], capture_output=True, text=True, timeout=5)
    except (subprocess.SubprocessError, ValueError) as exc:
        raise OSError(f"ps failed: {exc}") from exc
    found = parse_ps(done.stdout)
    if not found:
        raise OSError(f"ps gave nothing (exit {done.returncode})")
    return found


_room = [1 << 20]  # bytes the next list is given: what the last one took and some more


def _ask():
    """Windows' answer as (the buffer, bytes used). Names in it point into the buffer: read them while it's alive."""
    if sys.platform != "win32" or struct.calcsize("P") != 8:
        raise OSError("only asked on 64-bit Windows and Macs")
    import ctypes

    ntdll = ctypes.WinDLL("ntdll")
    query = ntdll.NtQuerySystemInformation
    query.restype = ctypes.c_uint32
    query.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
    size = _room[0]
    for _ in range(6):
        buffer = ctypes.create_string_buffer(size)
        needed = ctypes.c_uint32(0)
        status = query(SYSTEM_PROCESS_INFORMATION, buffer, size, ctypes.byref(needed))
        if status == 0:
            used = min(needed.value or size, size)
            _room[0] = (used // (1 << 16) + 2) << 16
            return buffer, used
        if status != LENGTH_MISMATCH:
            raise OSError(f"NtQuerySystemInformation failed (0x{status:08X})")
        size = max(size * 2, needed.value + (1 << 16))
    raise OSError("the list of processes kept growing")


def snapshot() -> list[Running]:
    """Everything running now. Raises OSError where it can't be asked this way (Linux: psutil and /proc)."""
    if sys.platform == "darwin":
        return _mac_snapshot()
    buffer, used = _ask()
    import ctypes

    return parse(memoryview(buffer)[:used], ctypes.wstring_at)


def own_threads() -> dict[int, float]:
    """{thread id: CPU seconds} of this process's threads, in one call to Windows. Walking a snapshot of the PC's
    threads asked once for each of them, a few thousand times, and each time the walk had to wait for Python's lock
    again: on a PC with its CPU full the walks were in some of the window's pauses (Mike, build 17: SC-TTFPXD).
    Raises OSError elsewhere, or when Windows won't say."""
    buffer, used = _ask()
    return parse_threads(memoryview(buffer)[:used], os.getpid())
