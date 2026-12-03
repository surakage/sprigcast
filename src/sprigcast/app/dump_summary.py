"""What a crash dump says, in plain text that can go in a report (app/tester_report.py).

A dump (app/crash_dump.py) holds memory from the PC, and the module list holds folder paths with the user's name, so
the dump itself isn't sent. This reads the few things that say where it crashed (the error, the module and offset it
happened in, and the crashing thread's stack as module + offset) and writes them as lines the report's scrubber can
check. A crash while live on Mikedog151's PC (build 38, 2026-12-03) said only "access violation in unknown": its
dump stayed on his PC.

Reads the minidump format directly (no extra library): the header, the stream directory, and the exception,
thread list and module list streams.
"""

from __future__ import annotations

import struct
from pathlib import Path

THREAD_LIST, MODULE_LIST, EXCEPTION = 3, 4, 6
CODES = {0xC0000005: "access violation", 0xC00000FD: "stack overflow", 0xC0000409: "stack buffer overrun",
         0xC0000374: "heap corruption", 0x80000003: "breakpoint", 0xC000001D: "illegal instruction",
         0xC0000094: "divide by zero", 0xE06D7363: "C++ exception", 0xC0000602: "fail fast"}
RIP, RSP = 0xF8, 0x98  # where each sits in Windows' x64 CONTEXT
STACK_FRAMES = 24  # return addresses kept from the crashing thread's stack
MOST_BYTES = 64 * 2**20  # a dump bigger than this isn't read


def _u32(data: bytes, at: int) -> int:
    return struct.unpack_from("<I", data, at)[0]


def _u64(data: bytes, at: int) -> int:
    return struct.unpack_from("<Q", data, at)[0]


def _name(data: bytes, rva: int) -> str:
    size = _u32(data, rva)
    return data[rva + 4: rva + 4 + size].decode("utf-16-le", errors="replace")


def _modules(data: bytes, rva: int) -> list[tuple[int, int, str]]:
    """(base, size, file name) for each loaded module: the file name only, never its folder."""
    out = []
    for i in range(_u32(data, rva)):
        at = rva + 4 + i * 108
        base, size, name_rva = _u64(data, at), _u32(data, at + 8), _u32(data, at + 20)
        out.append((base, size, _name(data, name_rva).replace("/", "\\").rsplit("\\", 1)[-1]))
    return sorted(out)


def where(modules: list[tuple[int, int, str]], address: int) -> str | None:
    for base, size, name in modules:
        if base <= address < base + size:
            return f"{name}+0x{address - base:x}"
    return None


def summary(path: Path) -> list[str]:
    """Lines saying where the dump at `path` crashed; [] when it can't be read."""
    try:
        if path.stat().st_size > MOST_BYTES:
            return [f"{path.name}: too big to read here"]
        data = path.read_bytes()
    except OSError:
        return []
    if data[:4] != b"MDMP":
        return []
    try:
        streams = {}
        count, directory = _u32(data, 8), _u32(data, 12)
        for i in range(count):
            kind, size, rva = struct.unpack_from("<III", data, directory + i * 12)
            streams.setdefault(kind, (size, rva))
        modules = _modules(data, streams[MODULE_LIST][1]) if MODULE_LIST in streams else []
        lines = [f"{path.name}: {len(modules)} modules loaded"]
        if EXCEPTION not in streams:
            return lines + ["no crash recorded in it"]
        at = streams[EXCEPTION][1]
        thread_id, code, address = _u32(data, at), _u32(data, at + 8), _u64(data, at + 24)
        params = [_u64(data, at + 40 + 8 * n) for n in range(min(15, _u32(data, at + 32)))]
        what = CODES.get(code, "error")
        lines.append(f"crash: {what} (0x{code:08X}) at {where(modules, address) or hex(address)}, thread {thread_id}")
        if code == 0xC0000005 and len(params) >= 2:
            kind = {0: "reading", 1: "writing", 8: "running"}.get(params[0], "touching")
            lines.append(f"  while {kind} address 0x{params[1]:x}")
        context_rva = _u32(data, at + 164)
        if THREAD_LIST in streams:
            lines += _stack(data, streams[THREAD_LIST][1], thread_id, context_rva, modules)
        return lines
    except (struct.error, IndexError, KeyError, ValueError):
        return [f"{path.name}: couldn't be read whole"]


def _stack(data: bytes, rva: int, thread_id: int, context_rva: int, modules) -> list[str]:
    """The crashing thread's stack, from its stack pointer: each word that points into a loaded module (most are
    return addresses), as module + offset."""
    for i in range(_u32(data, rva)):
        at = rva + 4 + i * 48
        if _u32(data, at) != thread_id:
            continue
        start, size, mem = _u64(data, at + 24), _u32(data, at + 32), _u32(data, at + 36)
        rsp = _u64(data, context_rva + RSP) if context_rva else start
        rip = _u64(data, context_rva + RIP) if context_rva else 0
        lines = [f"  stack of thread {thread_id}:"]
        if rip:
            lines.append(f"    {where(modules, rip) or hex(rip)}")
        offset = max(0, rsp - start) if start <= rsp < start + size else 0
        found = 0
        for word_at in range(mem + offset - offset % 8, mem + size - 7, 8):
            place = where(modules, _u64(data, word_at))
            if place:
                lines.append(f"    {place}")
                found += 1
                if found >= STACK_FRAMES:
                    break
        return lines
    return []


def newest(folder: Path, since: float) -> Path | None:
    """The newest crash dump in `folder` written after `since` (a time.time()), or None."""
    try:
        dumps = [p for p in folder.glob("crash *.dmp") if p.stat().st_mtime >= since]
    except OSError:
        return None
    return max(dumps, key=lambda p: p.stat().st_mtime, default=None)
