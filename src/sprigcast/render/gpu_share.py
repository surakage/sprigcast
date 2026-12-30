"""Encoders and the graphics device the engine draws on: SprigCast's own NVENC opens on it and takes finished frames there
(render/native_bridge.py CardFrame), nothing copied through memory. The encoders of a second group (Twitch's, beside a
recording's) get a device of their own (encoder_device)."""

from __future__ import annotations

import ctypes
import logging
import os
import threading
import weakref
from ctypes import POINTER, c_uint32, c_void_p

log = logging.getLogger(__name__)

DEV_REMOVED_REASON = 39  # ID3D11Device::GetDeviceRemovedReason in the COM table (Wine's d3d11.idl)

_lock = threading.Lock()
_native = None  # the native engine's bridge (render/native_bridge.py NativeCanvases) while it runs


def set_native(bridge) -> None:
    """The render thread says the native engine is drawing (or, with None, has stopped): encoders opened from
    now on take their frames on its device."""
    global _native
    _native = bridge


def native_device():
    """With the native engine drawing on an NVIDIA card: its Direct3D 11 device for an NVENC that takes frames on the
    card (a c_void_p holding a reference of the caller's), else None. Drawing on another maker's card (a PC with two,
    the other one chosen in Settings) there is no NVENC to open there: it opens on the NVIDIA card, and its frames
    come through memory."""
    global _elsewhere_said
    bridge = _native
    pointer = bridge.encoder_device() if bridge is not None else None
    if not pointer:
        return None
    device = c_void_p(pointer)
    if not _has_nvenc(device):
        _release(device)
        if not _elsewhere_said:
            _elsewhere_said = True
            log.info("NVENC: SprigCast draws on a card that isn't NVIDIA's; its frames reach the encoder through memory")
        return None
    return device


_elsewhere_said = False


class EncoderDevice:
    """The Direct3D device Twitch's encoders share, apart from the engine's (encoder_device). It goes when the last
    encoder holding this does."""

    def __init__(self, pointer: int, beside: int):
        self.pointer, self.beside = pointer, beside

    def alive(self) -> bool:
        return _method(c_void_p(self.pointer), DEV_REMOVED_REASON, ctypes.c_long)() == 0

    def __del__(self):
        from sprigcast import sprigcore

        pointer, self.pointer = self.pointer, 0
        if pointer:
            sprigcore.com_release(pointer)


encoders_apart = False  # set when going live: other encoders will run beside Twitch's (MainWindow)
_encoders = None  # weakref to the EncoderDevice in use


def encoder_device() -> tuple:
    """(device, holder) for an encoder that takes its pictures from memory: a device of the encoders' own on the
    engine's card, one for all of them, kept while a holder is. (the engine's, None) where there can't be one, unless
    encoders_apart (or SPRIGCAST_ENCODERS_APART=1), or with SPRIGCAST_ENCODERS_ON_ENGINE=1; (None, None) as native_device(). The device has a reference of the caller's.

    On the engine's own device Twitch's four encoders and two for clips or a recording held up its frame thread:
    23% of frames drawn late, 4% apart (PC, RTX 5060 Ti, 2026-12-29), 0.1% with only one of the two groups. The
    second device costs about 350 MB, so only when both groups will run."""
    global _encoders
    from sprigcast import sprigcore

    engine = native_device()
    apart = encoders_apart or os.environ.get("SPRIGCAST_ENCODERS_APART")
    if engine is None or not apart or os.environ.get("SPRIGCAST_ENCODERS_ON_ENGINE"):
        return engine, None
    with _lock:
        held = _encoders() if _encoders is not None else None
        try:
            if held is None or held.beside != engine.value or not held.alive():
                pointer = sprigcore.encoder_device(engine.value)
                if not pointer:
                    return engine, None
                held = EncoderDevice(pointer, engine.value)
                _encoders = weakref.ref(held)
                log.info("NVENC: a graphics device of their own for the stream's encoders, apart from the engine's")
            device = c_void_p(held.pointer)
            _method(device, 1, c_uint32)()  # AddRef: the caller's
        except Exception as exc:  # noqa: BLE001 - on the engine's, as before
            log.warning("NVENC: no graphics device of their own for the stream's encoders (%s); they use the engine's",
                        exc)
            return engine, None
    _release(engine)
    return device, held


def _has_nvenc(device) -> bool:
    """Whether NVENC could open on this device: an NVIDIA card, or one whose maker can't be read (tried, as before)."""
    from sprigcast.output import nvenc_d3d11

    try:
        vendor = nvenc_d3d11.device_vendor(device)
    except Exception:  # noqa: BLE001
        return True
    return vendor in (None, nvenc_d3d11.NVIDIA_VENDOR)


def native_give_up(reason: str) -> None:
    """An encoder couldn't open on the native engine's device or take its frames: they go through memory."""
    bridge = _native
    if bridge is not None and bridge.can_share:
        bridge.can_share = False
        log.warning("native engine: frames on the card turned off: %s (they go through memory)", reason)


# COM helpers ---------------------------------------------------------------------------------------


_PROTOTYPES: dict = {}


def _method(obj, index: int, restype, *argtypes):
    """obj's COM method at vtable position index, ready to call with the other arguments."""
    key = (restype, argtypes)
    proto = _PROTOTYPES.get(key)
    if proto is None:
        proto = _PROTOTYPES[key] = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)  # type: ignore[attr-defined]
    vtable = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    fn = proto(vtable[index])
    return lambda *args: fn(obj, *args)


def _release(obj) -> None:
    if obj:
        _method(obj, 2, c_uint32)()
