def test_private_working_set_is_cheap_and_safe_off_windows():
    import sys

    from sprigcast.app import resources

    if sys.platform != "win32":
        assert resources.windows_private_working_set() is None  # no kernel32: falls back quietly
    else:
        value = resources.windows_private_working_set()
        assert value is not None and value > 10_000_000


def test_windows_10_leaves_the_private_number_at_zero_and_the_whole_working_set_stands_in(monkeypatch):
    """Windows 10 22H2 accepts the EX2 layout and fills only the old numbers: "RAM 0 MB" in the status bar
    (Dew's row 59)."""
    import ctypes

    from sprigcast.app import resources

    filled = {"WorkingSetSize": 321_000_000, "PrivateWorkingSetSize": 0}

    class Kernel32:
        class GetCurrentProcess:
            restype = None

            def __call__(self):
                return 1

        GetCurrentProcess = GetCurrentProcess()

        class K32GetProcessMemoryInfo:
            argtypes = restype = None

            def __call__(self, _handle, ref, _size):
                counters = ref._obj
                for name, value in filled.items():
                    setattr(counters, name, value)
                return 1

        K32GetProcessMemoryInfo = K32GetProcessMemoryInfo()

    monkeypatch.setattr(ctypes, "WinDLL", lambda name: Kernel32, raising=False)
    monkeypatch.setattr(ctypes.wintypes, "HANDLE", ctypes.c_void_p, raising=False)
    assert resources.windows_private_working_set() == 321_000_000
    filled["PrivateWorkingSetSize"] = 150_000_000
    assert resources.windows_private_working_set() == 150_000_000
    filled.update(WorkingSetSize=0, PrivateWorkingSetSize=0)
    assert resources.windows_private_working_set() is None
