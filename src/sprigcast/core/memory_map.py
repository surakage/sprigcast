"""Where SprigCast's committed memory is, beyond what Python itself can see: for the 10-minute memory line.

Task Manager's figure (the private working set) drops when Windows is handed unused pages at rest and climbs again
as pages are touched, so it alone can't tell "holds more" from "touched more". This walks the process's address
space (VirtualQuery) and says how much is committed privately, in how many blocks and how big the biggest are,
how much is shared or mapped (a browser page's frame block, the graphics driver's shared memory), and how much
the graphics card's driver says this process uses, on the card and in system memory (DXGI QueryVideoMemoryInfo).
The 2026-11-18 native engine start sat at about 1 GB committed with no way to say what held it.

Runs on its own thread: walking a few thousand regions takes some milliseconds.
"""

from __future__ import annotations

import collections
import logging
import sys
import threading
import time

from sprigcast.core import opening

log = logging.getLogger(__name__)

MEM_COMMIT = 0x1000
MEM_PRIVATE, MEM_MAPPED, MEM_IMAGE = 0x20000, 0x40000, 0x1000000
MB = 1024 * 1024
BIG = 16 * MB  # private blocks this size or more are counted on their own (frame buffers, driver memory)


def summarize(regions) -> str:
    """regions: (allocation base, size, state, type) for each region. A private block is everything committed with
    the same allocation base (one VirtualAlloc: a heap segment, a driver allocation, a big numpy array)."""
    private: dict[int, int] = collections.defaultdict(int)
    mapped = image = 0
    for base, size, state, kind, *_ in regions:
        if state != MEM_COMMIT:
            continue
        if kind == MEM_PRIVATE:
            private[base] += size
        elif kind == MEM_MAPPED:
            mapped += size
        elif kind == MEM_IMAGE:
            image += size
    blocks = sorted(private.values(), reverse=True)
    big = [b for b in blocks if b >= BIG]
    biggest = ", ".join(f"{b / MB:.0f}" for b in blocks[:6])
    return (f"private {sum(blocks) / MB:.0f} MB in {len(blocks):,} blocks (biggest {biggest or '-'} MB; "
            f"{sum(big) / MB:.0f} MB in {len(big)} of {BIG // MB} MB or more), shared {mapped / MB:.0f} MB, "
            f"program files {image / MB:.0f} MB")


PROTECT = {0x01: "no access", 0x02: "read-only", 0x04: "read-write", 0x08: "copy-on-write", 0x10: "execute",
           0x20: "execute-read", 0x40: "execute-read-write", 0x80: "execute-copy"}


def protect_name(protect: int) -> str:
    """PAGE_* in words. Write-combined is how a graphics driver maps memory the card reads (upload buffers)."""
    name = PROTECT.get(protect & 0xFF, f"protect {protect:#x}")
    if protect & 0x400:
        name += " write-combined"
    elif protect & 0x200:
        name += " uncached"
    if protect & 0x100:
        name += " guard"
    return name


def big_blocks(regions, heaps=frozenset(), top: int = 8) -> str:
    """The private blocks of BIG or more, biggest first, each with the protection it was allocated with and
    whether it is one of the process's heaps ("heap": its base is a GetProcessHeaps handle). Who made a block
    can't be read from here; the protection tells driver memory (write-combined), JIT code (execute-read-write)
    and ordinary allocations (read-write) apart."""
    sizes: dict[int, int] = collections.defaultdict(int)
    protects: dict[int, int] = {}
    for base, size, state, kind, *more in regions:
        if state == MEM_COMMIT and kind == MEM_PRIVATE:
            sizes[base] += size
            if more:
                protects.setdefault(base, more[0])
    big = sorted(((size, base) for base, size in sizes.items() if size >= BIG), reverse=True)[:top]
    parts = []
    for size, base in big:
        words = [f"{size / MB:.0f} MB"]
        if base in protects:
            words.append(protect_name(protects[base]))
        if base in heaps:
            words.append("heap")
        parts.append(" ".join(words))
    return ", ".join(parts)


def program_files(regions, name_of, top: int = 6) -> str:
    """The modules (DLLs) with the most committed image memory: "Qt6WebEngineCore.dll 180 MB, ..."."""
    sizes: dict[int, int] = collections.defaultdict(int)
    for base, size, state, kind, *_ in regions:
        if state == MEM_COMMIT and kind == MEM_IMAGE:
            sizes[base] += size
    named: dict[str, int] = collections.defaultdict(int)
    for base, size in sizes.items():
        named[name_of(base) or "unnamed"] += size
    biggest = sorted(named.items(), key=lambda kv: -kv[1])[:top]
    return ", ".join(f"{name} {size / MB:.0f} MB" for name, size in biggest)


def windows_heaps() -> frozenset[int]:
    """The base addresses of this process's heaps (GetProcessHeaps)."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined]
    get = kernel32.GetProcessHeaps
    get.restype, get.argtypes = wintypes.DWORD, [wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    count = get(0, None)
    if not count:
        return frozenset()
    handles = (ctypes.c_void_p * (count + 16))()
    count = min(get(len(handles), handles), len(handles))
    return frozenset(h for h in handles[:count] if h)


def own_heap() -> frozenset[int]:
    """The process's default heap (GetProcessHeap), the one Python and the C runtime allocate from. It lives as
    long as the process, so asking about it is safe from any thread; the other heaps GetProcessHeaps lists belong
    to DLLs that may destroy them at any moment, and HeapSummary on one destroyed between the list and the call
    crashed the app (Mikedog151, 0.6 build 9: access violation in windows_heap_use, idle, from the memory map
    thread)."""
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined]
    get = kernel32.GetProcessHeap
    get.restype, get.argtypes = ctypes.c_void_p, []
    heap = get()
    return frozenset({heap}) if heap else frozenset()


def windows_heap_use() -> list[tuple[int, int, int]]:
    """(heap base, bytes handed out, bytes committed) for the process's default heap (HeapSummary: no walk, no
    heap lock held for long). A heap that commits far more than it hands out is holding freed memory
    (compact_heaps may give it back); one where the two are close is holding what was asked of it."""
    import ctypes
    from ctypes import wintypes

    class Summary(ctypes.Structure):  # HEAP_SUMMARY
        _fields_ = [("cb", wintypes.DWORD), ("cbAllocated", ctypes.c_size_t), ("cbCommitted", ctypes.c_size_t),
                    ("cbReserved", ctypes.c_size_t), ("cbMaxReserve", ctypes.c_size_t)]

    kernel32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined]
    summary = kernel32.HeapSummary
    summary.restype, summary.argtypes = wintypes.BOOL, [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
    out = []
    for heap in sorted(own_heap()):  # never another DLL's heap: it can be destroyed mid-call (own_heap)
        info = Summary()
        info.cb = ctypes.sizeof(Summary)
        if summary(ctypes.c_void_p(heap), 0, ctypes.byref(info)):
            out.append((heap, int(info.cbAllocated), int(info.cbCommitted)))
    return out


def heap_line(use, top: int = 4) -> str:
    """"heaps 640 MB committed, 410 MB in use (biggest: 520 MB committed / 330 MB in use, ...)": whether the
    memory a bloom switch leaves committed is freed-but-kept (committed well above in use) or still held."""
    if not use:
        return ""
    committed = sum(c for _, _, c in use)
    used = sum(a for _, a, _ in use)
    biggest = sorted(use, key=lambda u: -u[2])[:top]
    each = ", ".join(f"{c / MB:.0f}/{a / MB:.0f}" for _, a, c in biggest if c >= MB)
    return (f"heaps {committed / MB:.0f} MB committed, {used / MB:.0f} MB in use"
            + (f" (biggest committed/in use: {each} MB)" if each else ""))


def compact_heaps() -> int:
    """At rest: ask each heap to give back its large free stretches (HeapCompact; what the C runtime's _heapmin
    does). Returns the bytes of commit given back, as far as HeapSummary can tell. After a stream the PC sat 1.3 GB
    committed above where it started though Task Manager showed 174 MB (stream review 2026-11-23), the biggest
    block an anonymous read-write one growing with each bloom switch (84 -> 174 MB)."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined]
    compact = kernel32.HeapCompact
    compact.restype, compact.argtypes = ctypes.c_size_t, [ctypes.c_void_p, wintypes.DWORD]
    before = sum(c for _, _, c in windows_heap_use())
    for heap in own_heap():  # (see own_heap: another DLL's heap can be destroyed mid-call)
        compact(ctypes.c_void_p(heap), 0)
    return max(0, before - sum(c for _, _, c in windows_heap_use()))


def module_name(base: int) -> str | None:
    """The file name of the module loaded at `base` (an image's allocation base is its module handle)."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined]
    kernel32.GetModuleFileNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]
    path = ctypes.create_unicode_buffer(520)
    if not kernel32.GetModuleFileNameW(ctypes.c_void_p(base), path, 520):
        return None
    return path.value.rsplit("\\", 1)[-1]


def windows_regions():
    """(allocation base, size, state, type, allocation protect) for every region of this process's address
    space."""
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):  # MEMORY_BASIC_INFORMATION (64-bit)
        _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                    ("AllocationProtect", wintypes.DWORD), ("PartitionId", wintypes.WORD),
                    ("RegionSize", ctypes.c_size_t), ("State", wintypes.DWORD), ("Protect", wintypes.DWORD),
                    ("Type", wintypes.DWORD)]

    query = ctypes.WinDLL("kernel32").VirtualQuery  # type: ignore[attr-defined]
    query.restype = ctypes.c_size_t
    query.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    info, address, end = Info(), 0, 1 << 47
    for n in range(1_000_000):  # never endless, whatever Windows answers
        if n % 128 == 127:
            # A real pause, not just a turn: asking Windows about every region also holds what the other threads
            # need from it, and sleep(0) left them waiting (Dew, build 13: everything held 540-602 ms, four times).
            time.sleep(0.002)  # let the window's thread in: a long walk on a busy 2-core PC held it 1.7 s
        if address >= end or not query(ctypes.c_void_p(address), ctypes.byref(info), ctypes.sizeof(info)):
            break
        if not info.RegionSize:
            break
        yield info.AllocationBase or 0, info.RegionSize, info.State, info.Type, info.AllocationProtect
        address = (info.BaseAddress or 0) + info.RegionSize



def graphics_memory() -> tuple[int, int] | None:
    """(on the card, in system memory) bytes this process has with the graphics driver, all cards together, or
    None when Windows can't say (before Windows 10, or no DXGI 1.4)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import c_uint, c_uint64, c_void_p

    class Info(ctypes.Structure):  # DXGI_QUERY_VIDEO_MEMORY_INFO
        _fields_ = [("Budget", c_uint64), ("CurrentUsage", c_uint64), ("AvailableForReservation", c_uint64),
                    ("CurrentReservation", c_uint64)]

    class Guid(ctypes.Structure):
        _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

    def guid(a, b, c, *d):
        return Guid(a, b, c, (ctypes.c_ubyte * 8)(*d))

    factory_iid = guid(0x770AAE78, 0xF26F, 0x4DBA, 0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87)  # IDXGIFactory1
    adapter3_iid = guid(0x645967A4, 0x1392, 0x4310, 0xA7, 0x98, 0x80, 0x53, 0xCE, 0x3E, 0x93, 0xFD)  # IDXGIAdapter3

    def method(obj, index, *argtypes):
        vtable = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(c_void_p))[0], ctypes.POINTER(c_void_p))
        return ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, *argtypes)(vtable[index])  # type: ignore[attr-defined]

    def release(obj):
        if obj:
            method(obj, 2)(obj)

    try:
        create = ctypes.WinDLL("dxgi").CreateDXGIFactory1  # type: ignore[attr-defined]
    except (OSError, AttributeError):
        return None
    create.restype, create.argtypes = ctypes.c_long, [ctypes.c_void_p, ctypes.c_void_p]
    factory = c_void_p()
    if create(ctypes.byref(factory_iid), ctypes.byref(factory)) < 0 or not factory:
        return None
    local = system = 0
    found = False
    try:
        for index in range(8):
            adapter = c_void_p()
            if method(factory, 12, c_uint, c_void_p)(factory, index, ctypes.byref(adapter)) < 0:  # EnumAdapters1
                break
            three = c_void_p()
            try:
                if method(adapter, 0, c_void_p, c_void_p)(adapter, ctypes.byref(adapter3_iid), ctypes.byref(three)) < 0:
                    continue
                for group in (0, 1):  # DXGI_MEMORY_SEGMENT_GROUP_LOCAL, _NON_LOCAL
                    info = Info()
                    if method(three, 14, c_uint, c_uint, c_void_p)(three, 0, group, ctypes.byref(info)) >= 0:
                        found = True
                        if group == 0:
                            local += info.CurrentUsage
                        else:
                            system += info.CurrentUsage
            finally:
                release(three)
                release(adapter)
    finally:
        release(factory)
    return (local, system) if found else None


engine_holds = None  # () -> str: what the native engine holds for its sources (render/engine.py sets it)


def engine_note() -> str:
    """The engine's own account of its sources' memory: Gameplay's 34 browser pages added ~1 GB on its first wake
    (PC 2026-11-24) and the map alone couldn't say whose it was."""
    holds = engine_holds
    if holds is None:
        return ""
    try:
        return holds() or ""
    except Exception:  # noqa: BLE001 (a diagnostic: never in the way)
        return ""


def _mac_line(reason: str) -> str:
    from sprigcast.core import mac_memory

    try:
        parts = mac_memory.map_parts()
    except Exception as exc:  # noqa: BLE001 (a diagnostic: never in the way)
        parts = [f"unreadable ({exc})"]
    note = engine_note()
    if note:
        parts.append("engine " + note)
    return f"memory map{f' ({reason})' if reason else ''}: " + "; ".join(parts)


def memory_map_line(reason: str = "") -> str | None:
    """"memory map: private ... ; big blocks ...; graphics driver: ... on the card, ... in system memory", a Mac's
    from core/mac_memory.py, or None on Linux. `reason` says when it was taken ("before Twitch's encoder opens")."""
    if sys.platform == "darwin":
        return _mac_line(reason)
    if sys.platform != "win32":
        return None
    parts = []
    try:
        regions = list(windows_regions())
        parts.append(summarize(regions))
        try:
            heaps = windows_heaps()
        except Exception:  # noqa: BLE001
            heaps = frozenset()
        blocks = big_blocks(regions, heaps)
        if blocks:
            parts.append("big blocks " + blocks)
        try:
            heap_use = heap_line(windows_heap_use())
        except Exception:  # noqa: BLE001
            heap_use = ""
        if heap_use:
            parts.append(heap_use)
        try:
            modules = program_files(regions, module_name)
        except Exception:  # noqa: BLE001 (the rest of the line still counts)
            modules = ""
        if modules:
            parts.append("biggest program files " + modules)
    except Exception as exc:  # noqa: BLE001 (a diagnostic: never in the way)
        parts.append(f"address space unreadable ({exc})")
    try:
        graphics = graphics_memory()
    except Exception:  # noqa: BLE001
        graphics = None
    if graphics is not None:
        parts.append(f"graphics driver {graphics[0] / MB:.0f} MB on the card, {graphics[1] / MB:.0f} MB in system memory")
    note = engine_note()
    if note:
        parts.append("engine " + note)
    return f"memory map{f' ({reason})' if reason else ''}: " + "; ".join(parts)


MAP_GAP_S = 600.0  # a map that isn't an encoder's pair waits this long after the last one (Dew, build 13: 78 in 3.5 h)
_map_done = [-1e9]


def log_memory_map(reason: str = "", after_s: float = 0.0, *, gap_s: float = 0.0) -> None:
    """Log the memory map from a thread of its own (the window never waits for the walk), `after_s` from now. With
    `gap_s`, skipped when a map was taken less than that long ago."""
    now = time.monotonic()
    if gap_s and now - _map_done[0] < gap_s:
        return
    _map_done[0] = now + after_s

    def run():
        if after_s > 0:
            time.sleep(after_s)
        try:
            line = memory_map_line(reason)
        except Exception:  # noqa: BLE001
            return
        if line:
            log.info(line)

    if sys.platform in ("win32", "darwin"):
        threading.Thread(target=run, name="memory map", daemon=True).start()


ENCODER_AFTER_S = 10.0  # the map again this long after an encoder starts: the driver's session is set up by then
_encoder_logged = 0.0


_encoder_first = ""  # the encoder the current pair is named after


def _weak_pc() -> bool:
    """A weak or older PC (core/engine_level.py): the encoder's memory maps are skipped there. An AMD E2-7110's window
    stood still 1,671 ms at go live while the map was walked (report 2026-12-13)."""
    if sys.platform != "win32":  # the maps are Windows' only
        return False
    from sprigcast.core import engine_level

    return engine_level.light()


SWITCH_QUIET_S = 10.0  # no encoder map this long after a garden or path switch (switched())
_switched_at = [-1e9]


def switched() -> None:
    """A garden or path switch: encoders opening in the next seconds (Clips, cameras) get no map. Clips restarting
    on a switch to Main walked the address space and held every thread (Dew, build 16: 840 ms)."""
    _switched_at[0] = time.monotonic()


def around_encoder(name: str, gap_s: float = 0.0) -> None:
    """An encoder is about to start: the map now and ENCODER_AFTER_S later, so a block can be tied to that moment
    (light-PC test 2026-11-19: going live added 32, 32 and 21 MB blocks nobody could name). Encoders starting
    together (a stream and its recording) share one pair."""
    global _encoder_logged, _encoder_first
    if _weak_pc():
        return  # going live on a weak PC: no diagnostic walk while the window and encoder need every moment
    if opening.too_soon_for_a_map():
        return  # SprigCast is still opening: the walk before Clips' encoder held everything 604 ms (Dew, build 14)
    now = time.monotonic()
    if now - _switched_at[0] < SWITCH_QUIET_S:
        log.info("memory map: %s starts %.1f s after a garden or path switch; no map now", name, now - _switched_at[0])
        return  # just switched: the window is busy with the new garden
    if now - _encoder_logged < 2.0:
        # Named, so its blocks aren't put down to the first one alone (two cameras opened in the same second:
        # only camera-2 had lines, build check 2026-11-24)
        log.info("memory map: %s starts too, in the %s pair", name, _encoder_first)
        return
    if gap_s and now - _map_done[0] < gap_s:
        return  # a camera opening at a garden switch: not again within gap_s of the last map (Dew, build 14)
    _encoder_logged, _encoder_first = now, name
    log_memory_map(f"before {name} starts")
    log_memory_map(f"{ENCODER_AFTER_S:.0f} s after {name} started", ENCODER_AFTER_S)
