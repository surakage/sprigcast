"""Which speakers and microphone Windows uses as the default right now.

PortAudio learns the default devices once, when it starts, and can only look again by restarting, which is
unsafe while any sound is being captured. So a "Default" desktop sound kept capturing the old speakers after
someone switched Windows to their headphones, until SprigCast restarted (OBS follows the switch). This asks
Windows directly (the Core Audio device enumerator, over plain COM calls) for the default device's ID and
name; the audio sources compare it every couple of seconds and move over when it changes.

Off Windows, or if Windows won't say, default_endpoint() returns None and nothing changes.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import uuid

log = logging.getLogger(__name__)

E_RENDER, E_CAPTURE = 0, 1  # EDataFlow
E_CONSOLE = 0  # ERole: Windows' "Default Device" (eMultimedia follows it on every PC we know of)
VT_LPWSTR = 31
_RPC_E_CHANGED_MODE = -2147417850  # 0x80010106: COM already started on this thread another way (fine)


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text: str) -> _GUID:
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


class _PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_uint32)]


class _PROPVARIANT(ctypes.Structure):  # only the string case is read; 24 bytes on 64-bit Windows
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("pwszVal", ctypes.c_void_p), ("pad", ctypes.c_void_p)]


CLSID_MMDeviceEnumerator = _GUID.of("BCDE0395-E52F-467C-8E3D-C4579291692E")
IID_IMMDeviceEnumerator = _GUID.of("A95664D2-9614-4F35-A746-DE8DB63617E6")
PKEY_Device_FriendlyName = _PROPERTYKEY(_GUID.of("A45C254E-DF1C-4EFD-8020-67D146A850E0"), 14)
CLSCTX_ALL = 0x17
STGM_READ = 0

_local = threading.local()
_protos: dict = {}


def _method(obj: ctypes.c_void_p, index: int, *argtypes):
    """The COM method at this place in obj's table, callable with obj first. Prototypes are made once each
    (a ctypes type made per call is never freed)."""
    key = (index, argtypes)
    proto = _protos.get(key)
    if proto is None:
        proto = _protos[key] = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)  # type: ignore[attr-defined]
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return proto(table[index])


def _release(obj: ctypes.c_void_p) -> None:
    if obj:
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(obj)  # type: ignore[attr-defined]


def _com_ready() -> bool:
    if getattr(_local, "ready", None) is None:
        try:
            ctypes.oledll.ole32.CoInitializeEx(None, 0)  # type: ignore[attr-defined]  # COINIT_MULTITHREADED
            _local.ready = True
        except OSError as exc:
            _local.ready = getattr(exc, "winerror", None) == _RPC_E_CHANGED_MODE
    return bool(_local.ready)


def default_endpoint(render: bool) -> tuple[str, str] | None:
    """(Windows' ID, name) of the default speakers (render=True) or microphone, or None if there is none or it
    can't be asked. The name is the one PortAudio lists (desktop sound adds " [Loopback]")."""
    if sys.platform != "win32" or not _com_ready():
        return None
    ole32 = ctypes.oledll.ole32  # type: ignore[attr-defined]
    enumerator, device, store = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole32.CoCreateInstance(ctypes.byref(CLSID_MMDeviceEnumerator), None, CLSCTX_ALL,
                               ctypes.byref(IID_IMMDeviceEnumerator), ctypes.byref(enumerator))
        _method(enumerator, 4, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(
            enumerator, E_RENDER if render else E_CAPTURE, E_CONSOLE, ctypes.byref(device))
        raw_id = ctypes.c_void_p()
        _method(device, 5, ctypes.POINTER(ctypes.c_void_p))(device, ctypes.byref(raw_id))
        device_id = ctypes.wstring_at(raw_id.value) if raw_id.value else ""
        ctypes.windll.ole32.CoTaskMemFree(raw_id)  # type: ignore[attr-defined]  # returns nothing: not oledll
        _method(device, 4, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p))(device, STGM_READ, ctypes.byref(store))
        value = _PROPVARIANT()
        _method(store, 5, ctypes.POINTER(_PROPERTYKEY), ctypes.POINTER(_PROPVARIANT))(
            store, ctypes.byref(PKEY_Device_FriendlyName), ctypes.byref(value))
        name = ctypes.wstring_at(value.pwszVal) if value.vt == VT_LPWSTR and value.pwszVal else ""
        ole32.PropVariantClear(ctypes.byref(value))
        return (device_id, name) if device_id else None
    except OSError as exc:  # no device of that kind (E_NOTFOUND), or Windows audio not running
        log.debug("default %s device: %s", "output" if render else "input", exc)
        return None
    finally:
        for obj in (store, device, enumerator):
            _release(obj)


IID_IAudioSessionManager2 = _GUID.of("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
IID_IAudioSessionControl2 = _GUID.of("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")
DEVICE_STATE_ACTIVE = 1
IID_IAudioMeterInformation = _GUID.of("C02216F6-8C67-4B5B-9D00-D008E73E0064")
SESSION_EXPIRED = 2  # AudioSessionState: the program closed its sound


def session_peaks() -> dict[int, float] | None:
    """Each program's loudest sound session now (0 to 1, Windows' own meter, before any capture), or None if Windows
    can't be asked. Audio Split checks with it that an app split off really plays while the sound catching it hears
    nothing (Zoosie, build 15: Apex split off into Game, nothing of it in the mix for a 54-minute stream)."""
    peaks: dict[int, float] = {}
    return peaks if session_pids(peaks) is not None else None


def session_pids(peaks: dict[int, float] | None = None) -> set[int] | None:
    """The process of every sound session on every active output (what Windows' volume mixer lists, open or
    idle), or None if Windows can't be asked. Audio Split's "everything else" desktop sound catches these, less
    the apps split off (sources/app_audio.rest_targets). The system sounds session (process 0) is left out: no
    process loopback can catch it."""
    if sys.platform != "win32" or not _com_ready():
        return None
    ole32 = ctypes.oledll.ole32  # type: ignore[attr-defined]
    enumerator, devices = ctypes.c_void_p(), ctypes.c_void_p()
    found: set[int] = set()
    try:
        ole32.CoCreateInstance(ctypes.byref(CLSID_MMDeviceEnumerator), None, CLSCTX_ALL,
                               ctypes.byref(IID_IMMDeviceEnumerator), ctypes.byref(enumerator))
        _method(enumerator, 3, ctypes.c_int, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p))(
            enumerator, E_RENDER, DEVICE_STATE_ACTIVE, ctypes.byref(devices))  # EnumAudioEndpoints
        count = ctypes.c_uint32()
        _method(devices, 3, ctypes.POINTER(ctypes.c_uint32))(devices, ctypes.byref(count))
        for index in range(count.value):
            found |= _device_sessions(devices, index, peaks)
        return found
    except OSError as exc:  # Windows audio not running
        log.debug("sound sessions: %s", exc)
        return None
    finally:
        for obj in (devices, enumerator):
            _release(obj)


def _session_peak(control: ctypes.c_void_p) -> float:
    """A session's meter now (IAudioMeterInformation::GetPeakValue), 0 when it can't be read."""
    meter = ctypes.c_void_p()
    try:
        _method(control, 0, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p))(
            control, ctypes.byref(IID_IAudioMeterInformation), ctypes.byref(meter))  # QueryInterface
        value = ctypes.c_float()
        _method(meter, 3, ctypes.POINTER(ctypes.c_float))(meter, ctypes.byref(value))  # GetPeakValue
        return float(value.value)
    except OSError:
        return 0.0
    finally:
        _release(meter)


def _device_sessions(devices: ctypes.c_void_p, index: int, peaks: dict[int, float] | None = None) -> set[int]:
    device, manager, sessions = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    found: set[int] = set()
    try:
        _method(devices, 4, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p))(devices, index, ctypes.byref(device))
        _method(device, 3, ctypes.POINTER(_GUID), ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
            device, ctypes.byref(IID_IAudioSessionManager2), CLSCTX_ALL, None, ctypes.byref(manager))  # Activate
        _method(manager, 5, ctypes.POINTER(ctypes.c_void_p))(manager, ctypes.byref(sessions))  # GetSessionEnumerator
        count = ctypes.c_int()
        _method(sessions, 3, ctypes.POINTER(ctypes.c_int))(sessions, ctypes.byref(count))
        for i in range(count.value):
            control, control2 = ctypes.c_void_p(), ctypes.c_void_p()
            try:
                _method(sessions, 4, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(sessions, i, ctypes.byref(control))
                state = ctypes.c_int()
                _method(control, 3, ctypes.POINTER(ctypes.c_int))(control, ctypes.byref(state))  # GetState
                if state.value == SESSION_EXPIRED:
                    continue
                _method(control, 0, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p))(
                    control, ctypes.byref(IID_IAudioSessionControl2), ctypes.byref(control2))  # QueryInterface
                pid = ctypes.c_uint32()
                _method(control2, 14, ctypes.POINTER(ctypes.c_uint32))(control2, ctypes.byref(pid))  # GetProcessId
                if pid.value:
                    found.add(int(pid.value))
                    if peaks is not None:
                        peaks[int(pid.value)] = max(peaks.get(int(pid.value), 0.0), _session_peak(control))
            except OSError as exc:  # a session closing meanwhile (or a multi-process session: no single pid)
                log.debug("sound session %d: %s", i, exc)
            finally:
                for obj in (control2, control):
                    _release(obj)
    except OSError as exc:
        log.debug("sound sessions of output %d: %s", index, exc)
    finally:
        for obj in (sessions, manager, device):
            _release(obj)
    return found
