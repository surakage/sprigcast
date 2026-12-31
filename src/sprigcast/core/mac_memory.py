"""The Mac's half of core/memory_map.py: what this process's memory is, as Apple's `footprint` and `vmmap` tell it.

Those tools pause the app they look at. This asks macOS about the process from inside, on the memory map's own thread:
the footprint (Activity Monitor's Memory) and the memory behind it by what it is for (malloc, the graphics driver,
windows' pictures), and how much of malloc's is in use. An 8 h idle run on an Intel MacBook Pro (0.7 test build 4,
2026-12-25) grew 184 MB with only Activity Monitor's figure in the log, so nothing said what grew.

`python mac_memory.py` prints the line for the Python that runs it.
"""

from __future__ import annotations

import collections
import ctypes
import sys

MB = 1024 * 1024
KERN_SUCCESS = 0
TASK_VM_INFO = 22

# mach/vm_statistics.h VM_MEMORY_*: who asked for the memory
MALLOC_TAGS = frozenset(range(1, 14))
TAGS = {0: "untagged", 21: "IOKit", 30: "stacks", 33: "libraries", 42: "CoreGraphics", 51: "CoreAnimation",
        52: "pictures (CGImage)", 54: "CoreGraphics", 88: "IOSurface", 90: "sound", 100: "graphics driver"}


class VmInfo(ctypes.Structure):
    """task_vm_info_data_t up to its first revision (phys_footprint)."""

    _pack_ = 4
    _layout_ = "ms"
    _fields_ = [("virtual_size", ctypes.c_uint64), ("region_count", ctypes.c_int32), ("page_size", ctypes.c_int32),
                *((name, ctypes.c_uint64) for name in (
                    "resident_size", "resident_size_peak", "device", "device_peak", "internal", "internal_peak",
                    "external", "external_peak", "reusable", "reusable_peak", "purgeable_volatile_pmap",
                    "purgeable_volatile_resident", "purgeable_volatile_virtual", "compressed", "compressed_peak",
                    "compressed_lifetime", "phys_footprint"))]


class Region(ctypes.Structure):
    """vm_region_submap_info_64."""

    _pack_ = 4
    _layout_ = "ms"
    _fields_ = [("protection", ctypes.c_int32), ("max_protection", ctypes.c_int32), ("inheritance", ctypes.c_uint32),
                ("offset", ctypes.c_uint64), ("user_tag", ctypes.c_uint32), ("pages_resident", ctypes.c_uint32),
                ("pages_shared_now_private", ctypes.c_uint32), ("pages_swapped_out", ctypes.c_uint32),
                ("pages_dirtied", ctypes.c_uint32), ("ref_count", ctypes.c_uint32), ("shadow_depth", ctypes.c_uint16),
                ("external_pager", ctypes.c_uint8), ("share_mode", ctypes.c_uint8), ("is_submap", ctypes.c_int32),
                ("behavior", ctypes.c_int32), ("object_id", ctypes.c_uint32), ("user_wired_count", ctypes.c_uint16),
                ("flags", ctypes.c_uint16), ("pages_reusable", ctypes.c_uint32), ("object_id_full", ctypes.c_uint64)]


class MallocUse(ctypes.Structure):
    """malloc_statistics_t."""

    _fields_ = [("blocks_in_use", ctypes.c_uint), ("size_in_use", ctypes.c_size_t),
                ("max_size_in_use", ctypes.c_size_t), ("size_allocated", ctypes.c_size_t)]


def _system():
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    lib.mach_vm_region_recurse.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint64),
                                           ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(ctypes.c_uint32),
                                           ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    lib.task_info.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    lib.malloc_zone_statistics.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.malloc_zone_statistics.restype = None
    return lib, ctypes.c_uint32.in_dll(lib, "mach_task_self_").value


def footprint(lib, task) -> tuple[int, int, int] | None:
    """(footprint, of it compressed, a page's size)."""
    info = VmInfo()
    count = ctypes.c_uint32(ctypes.sizeof(info) // 4)
    if lib.task_info(task, TASK_VM_INFO, ctypes.byref(info), ctypes.byref(count)) != KERN_SUCCESS:
        return None
    return info.phys_footprint, info.compressed, info.page_size


def regions(lib, task, page: int):
    """(user tag, bytes written to or compressed) for each piece of this process's memory."""
    at, size, depth = ctypes.c_uint64(0), ctypes.c_uint64(0), ctypes.c_uint32(0)
    while True:
        info = Region()
        count = ctypes.c_uint32(ctypes.sizeof(info) // 4)
        if lib.mach_vm_region_recurse(task, ctypes.byref(at), ctypes.byref(size), ctypes.byref(depth),
                                      ctypes.byref(info), ctypes.byref(count)) != KERN_SUCCESS:
            return
        if info.is_submap:
            depth.value += 1  # look inside it
            continue
        yield info.user_tag, (info.pages_dirtied + info.pages_swapped_out) * page
        at.value += size.value


def by_purpose(found, top: int = 8) -> str:
    """"malloc 520 MB, graphics driver 140 MB, ..." of (user tag, bytes)."""
    held: dict[str, int] = collections.defaultdict(int)
    for tag, size in found:
        held["malloc" if tag in MALLOC_TAGS else TAGS.get(tag, f"kind {tag}")] += size
    biggest = sorted(held.items(), key=lambda kv: -kv[1])[:top]
    return ", ".join(f"{name} {size / MB:.0f} MB" for name, size in biggest if size >= MB)


def map_parts() -> list[str]:
    lib, task = _system()
    parts = []
    whole = footprint(lib, task)
    page = whole[2] if whole else 4096
    if whole:
        parts.append(f"footprint {whole[0] / MB:.0f} MB, {whole[1] / MB:.0f} MB of it compressed")
    purposes = by_purpose(regions(lib, task, page))
    if purposes:
        parts.append("written to: " + purposes)
    use = MallocUse()
    lib.malloc_zone_statistics(None, ctypes.byref(use))  # (every zone together)
    # Not blocks_in_use: over every zone it grew 26 million an hour whatever the memory did (Maple, the 24/7 Mac).
    parts.append(f"malloc {use.size_in_use / MB:.0f} MB in use, {use.size_allocated / MB:.0f} MB set aside")
    return parts


if __name__ == "__main__":
    if sys.platform != "darwin":
        sys.exit("Only for macOS.")
    print("; ".join(map_parts()))
