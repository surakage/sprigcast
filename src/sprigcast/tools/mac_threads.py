"""A Mac's threads for tools/cpuwhere.py: each one's CPU time by the id Python knows it by, and its own name.

psutil numbers a Mac's threads by their place in the list, so none could be told by name, and when one ended the
times of all after it were compared with another thread's.
"""

from __future__ import annotations

import ctypes

THREAD_IDENTIFIER_INFO, THREAD_EXTENDED_INFO = 4, 5


class Identifier(ctypes.Structure):
    """thread_identifier_info."""

    _fields_ = [("thread_id", ctypes.c_uint64), ("handle", ctypes.c_uint64), ("dispatch_queue", ctypes.c_uint64)]


class Extended(ctypes.Structure):
    """thread_extended_info: times in nanoseconds."""

    _fields_ = [("user_time", ctypes.c_uint64), ("system_time", ctypes.c_uint64),
                *((name, ctypes.c_int32) for name in ("cpu_usage", "policy", "run_state", "flags", "sleep_time",
                                                      "priority_now", "priority", "priority_most")),
                ("name", ctypes.c_char * 64)]


def _threads() -> dict[int, tuple[float, str]]:
    """{thread id (threading's native_id): (CPU seconds, name)} for this process's threads."""
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    u32, u32_p = ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)
    lib.task_threads.argtypes = [u32, ctypes.POINTER(u32_p), u32_p]
    lib.thread_info.argtypes = [u32, u32, ctypes.c_void_p, u32_p]
    lib.mach_port_deallocate.argtypes = [u32, u32]
    lib.vm_deallocate.argtypes = [u32, ctypes.c_size_t, ctypes.c_size_t]
    me = u32.in_dll(lib, "mach_task_self_").value
    ports, count = u32_p(), u32()
    if lib.task_threads(me, ctypes.byref(ports), ctypes.byref(count)) != 0:
        raise OSError("no thread list")
    found: dict[int, tuple[float, str]] = {}
    try:
        for i in range(count.value):
            port = ports[i]
            try:
                who, what = Identifier(), Extended()
                if all(lib.thread_info(port, flavor, ctypes.byref(out), ctypes.byref(u32(ctypes.sizeof(out) // 4))) == 0
                       for flavor, out in ((THREAD_IDENTIFIER_INFO, who), (THREAD_EXTENDED_INFO, what))):
                    found[who.thread_id] = ((what.user_time + what.system_time) / 1e9,
                                            what.name.decode("utf-8", "replace"))
            finally:
                lib.mach_port_deallocate(me, port)
    finally:
        lib.vm_deallocate(me, ctypes.cast(ports, ctypes.c_void_p).value, count.value * ctypes.sizeof(u32))
    return found


_names: dict[int, str] = {}  # as of the last thread_times()


def thread_times() -> dict[int, float]:
    """{thread id: CPU seconds}."""
    global _names
    found = _threads()
    _names = {tid: name for tid, (_seconds, name) in found.items()}
    return {tid: seconds for tid, (seconds, _name) in found.items()}


def thread_name(tid: int) -> str | None:
    """The thread's own name, None when it has none."""
    return _names.get(tid) or None
