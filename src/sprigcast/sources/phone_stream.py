"""A phone's own stream into the engine (/mnt/project-files/oak/phone-direct-stream.md, user 2026-12-09: Phone Screen
lighter than iPhone Mirroring). The companion app sends hardware H.264 and AAC in MPEG-TS; phone_server relays the
bytes to a 127.0.0.1 port for the leaf (PhoneServer.stream_port), and the engine's player reads that port as a live
input: decoded on the graphics card (VideoToolbox, D3D11VA, VA-API) with its sound played as it comes, no page and
no WebRTC. A phone app that doesn't stream this way keeps the leaf's page, as before.

SPRIGCAST_NO_NATIVE_PHONE=1 keeps the page (and the USB phone screen in Python)."""

from __future__ import annotations

import logging
import os

from sprigcast import sprigcore

log = logging.getLogger(__name__)

# The player starts on the first bytes and holds none back: a live picture, newest first.
OPTIONS = "analyzeduration=0:probesize=32768:fflags=nobuffer"


def use_engine() -> bool:
    """The engine reads a phone's own stream wherever it reads cameras itself, unless switched off."""
    if os.environ.get("SPRIGCAST_NO_NATIVE_PHONE"):
        return False
    try:
        return sprigcore.use_native_camera()
    except Exception:  # noqa: BLE001 (no engine: the page shows the phone)
        return False


def port_for(code: str) -> int | None:
    """The port phone_server relays this leaf's phone stream to, or None while the phone hasn't streamed this way.
    Never starts the server (phone_camera.sync does that for leaves that need it)."""
    from sprigcast.app import phone_camera

    srv = phone_camera._server
    get = getattr(srv, "stream_port", None) if srv is not None else None
    try:
        return get(code) if get is not None else None
    except Exception:  # noqa: BLE001 (the server is stopping)
        return None


def live(code: str) -> bool:
    """The phone is streaming this way now (PhoneServer.stream_live: a /stream open, or a piece within 5 s). A
    server without it: once streamed, always."""
    from sprigcast.app import phone_camera

    srv = phone_camera._server
    get = getattr(srv, "stream_live", None) if srv is not None else None
    try:
        return bool(get(code)) if get is not None else True
    except Exception:  # noqa: BLE001 (the server is stopping)
        return False


class PhoneStream:
    """The engine's player reading one leaf's phone stream."""

    def __init__(self, source_id: str, port: int):
        self.port = port
        self.said_size: tuple[int, int] | None = None  # the size last told to the server (told when it changes)
        self.player = sprigcore.MediaPlayer(playing=True)
        self.player.set_decode(not os.environ.get("SPRIGCAST_NO_PHONE_CARD_DECODE"))
        self.player.set_device("mpegts", [(f"tcp://127.0.0.1:{port}", OPTIONS)])
        log.info("phone %s: the engine reads the phone's own stream (no page)", source_id)

    @property
    def size(self) -> tuple[int, int] | None:
        """The phone's picture as it comes now (turned as the phone is held), once it has one."""
        try:
            info = self.player.info()
        except Exception:  # noqa: BLE001 (closed)
            return None
        return (int(info.width), int(info.height)) if info.width > 0 and info.height > 0 else None

    def close(self) -> None:
        try:
            self.player.close()
        except Exception:  # noqa: BLE001 (already closed)
            pass
