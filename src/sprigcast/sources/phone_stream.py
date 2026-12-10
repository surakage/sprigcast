"""A phone's own stream into the engine (/mnt/project-files/oak/phone-direct-stream.md, user 2026-12-09: Phone Screen
lighter than iPhone Mirroring). The companion app sends hardware H.264 and AAC in MPEG-TS; phone_server relays the
bytes to a 127.0.0.1 port for the leaf (PhoneServer.stream_port), and the engine's player reads that port as a live
input: decoded on the graphics card (VideoToolbox, D3D11VA, VA-API) with its sound played as it comes, no page and
no WebRTC. A phone app that doesn't stream this way keeps the leaf's page, as before.

SPRIGCAST_NO_NATIVE_PHONE=1 keeps the page (and the USB phone screen in Python)."""

from __future__ import annotations

import logging
import os
import time

from sprigcast import sprigcore

log = logging.getLogger(__name__)

# The player starts on the first bytes and holds none back: a live picture, newest first.
OPTIONS = "analyzeduration=0:probesize=32768:fflags=nobuffer"
FIT_HOLD_S = 1.5  # a new shape's pictures wait at most this long for the leaf to turn to it
FIT_SLACK = 0.03  # shapes this close (even-number rounding) count as the same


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


_open: dict[str, "PhoneStream"] = {}  # source id -> its stream (the leaf's pop-up reads its health)


def for_source(source_id: str) -> "PhoneStream | None":
    return _open.get(source_id)


def health(source_id: str) -> dict | None:
    """How the leaf's phone pictures and sound are coming (MediaPlayer.live_health), or None (no engine stream,
    or an engine without it)."""
    stream = _open.get(source_id)
    get = getattr(getattr(stream, "player", None), "live_health", None)
    if get is None:
        return None
    try:
        return get()
    except Exception:  # noqa: BLE001 (closed meanwhile)
        return None


def health_words(h: dict | None) -> str:
    """The leaf's health line: "Live · 30 fps · 80 ms · sound on". The ms is how long SprigCast holds the phone's
    pictures before showing them (its share of the delay). Only what was measured is said."""
    from sprigcast.core.lang import tr

    if not h:
        return ""
    if not h.get("live") or not h.get("pictures"):
        return tr("Waiting for the phone's first picture")
    since = float(h.get("since_picture_ms") or 0)
    if since >= 2000:
        return tr("No picture for {s} s", s=int(since // 1000))
    parts = [tr("Live"), tr("{fps} fps", fps=round(float(h.get("fps") or 0)))]
    cushion = h.get("cushion_ms")
    if cushion is not None:
        parts.append(tr("{ms} ms", ms=int(round(float(cushion)))))
    if not h.get("sound"):
        parts.append(tr("no sound"))
    else:
        behind = h.get("sound_behind_ms")
        if behind is not None and abs(behind) >= SYNC_OK_MS:
            parts.append(tr("sound {ms} ms late", ms=int(round(behind))) if behind > 0
                         else tr("sound {ms} ms early", ms=int(round(-behind))))
        else:
            parts.append(tr("sound on"))
    return " · ".join(parts)


SYNC_OK_MS = 80  # sound this close to its picture is in step (people notice from about 100 ms late)


SMOOTH_FPS = 24  # pictures a second that look smooth


class PhoneTest:
    """Test Phone (phone link list, user "All" 2026-12-10): picture, sound, sync and turning in one go. take() a
    health reading and the picture's size every half second; lines() says what was seen, plainly."""

    def __init__(self) -> None:
        self.readings: list[dict] = []
        self.sizes: list[tuple[int, int]] = []

    def take(self, h: dict | None, size: tuple[int, int] | None) -> None:
        if h:
            self.readings.append(h)
        if size:
            self.sizes.append(size)

    def lines(self) -> list[tuple[bool | None, str]]:
        """(fine, words) for picture, sound, sync and turning; fine None: nothing to judge."""
        from sprigcast.core.lang import tr

        live = [h for h in self.readings if h.get("live") and h.get("pictures")]
        out: list[tuple[bool | None, str]] = []
        if not live:
            return [(False, tr("Picture: none came from the phone"))]
        rates = sorted(float(h.get("fps") or 0) for h in live)
        fps = round(rates[len(rates) // 2])
        gap = max(float(h.get("since_picture_ms") or 0) for h in live)
        if fps >= SMOOTH_FPS and gap < 500:
            out.append((True, tr("Picture: {fps} fps, smooth", fps=fps)))
        elif gap >= 500:
            out.append((False, tr("Picture: stopped for {ms} ms once. A stronger Wi-Fi signal (closer to the router, "
                                  "or 5 GHz) helps", ms=int(gap))))
        else:
            out.append((False, tr("Picture: {fps} fps, choppy. A stronger Wi-Fi signal helps", fps=fps)))
        if any(h.get("sound") for h in live):
            dry = int(live[-1].get("sound_ran_dry") or 0) - int(live[0].get("sound_ran_dry") or 0)
            out.append((dry == 0, tr("Sound: coming") if dry == 0 else
                        tr("Sound: coming, but ran out {n} times (gaps you may hear)", n=dry)))
            behind = next((h["sound_behind_ms"] for h in reversed(live) if h.get("sound_behind_ms") is not None), None)
            if behind is None:
                out.append((None, tr("Sync: not measured yet")))
            elif abs(behind) < SYNC_OK_MS:
                out.append((True, tr("Sync: sound and picture in step ({ms} ms)", ms=int(round(behind)))))
            else:
                out.append((False, tr("Sync: sound {ms} ms {way}", ms=int(round(abs(behind))),
                                      way=tr("late") if behind > 0 else tr("early"))))
        else:
            out.append((False, tr("Sound: none came (is the app's sound on?)")))
        shapes = {w > h for w, h in self.sizes}
        out.append((True, tr("Turning: the picture turned with the phone")) if len(shapes) > 1 else
                   (None, tr("Turning: not tried (turn the phone during the test to check it)")))
        return out


class PhoneStream:
    """The engine's player reading one leaf's phone stream."""

    def __init__(self, source_id: str, port: int):
        self.source_id = source_id
        self.port = port
        self.said_size: tuple[int, int] | None = None  # the size last told to the server (told when it changes)
        self._held = False  # the player holds its picture while the leaf turns (hold_until_fits)
        self._wrong_since: float | None = None
        self.player = sprigcore.MediaPlayer(playing=True)
        self.player.set_decode(not os.environ.get("SPRIGCAST_NO_PHONE_CARD_DECODE"))
        self.player.set_device("mpegts", [(f"tcp://127.0.0.1:{port}", OPTIONS)])
        log.info("phone %s: the engine reads the phone's own stream (no page)", source_id)
        _open[source_id] = self

    @property
    def size(self) -> tuple[int, int] | None:
        """The phone's picture as it comes now (turned as the phone is held), once it has one."""
        try:
            info = self.player.info()
        except Exception:  # noqa: BLE001 (closed)
            return None
        return (int(info.width), int(info.height)) if info.width > 0 and info.height > 0 else None

    def hold_until_fits(self, size: tuple[int, int] | None, box: tuple[int, int], follows: bool) -> None:
        """Render thread, each tick: while the phone's pictures come in a new shape and the leaf hasn't turned to
        it yet, the last picture in the old shape stays (the engine's player holds), so the picture and its box
        change in one step, never a squeezed picture first (user 2026-12-10). At most FIT_HOLD_S."""
        wrong = bool(follows and size and box[0] > 0 and box[1] > 0
                     and abs(size[0] / size[1] - box[0] / box[1]) > FIT_SLACK)
        now = time.monotonic()
        if wrong and self._wrong_since is None:
            self._wrong_since = now
        elif not wrong:
            self._wrong_since = None
        hold = wrong and now - self._wrong_since < FIT_HOLD_S
        if hold != self._held:
            self._held = hold
            try:
                self.player.set_hold(hold)
            except Exception:  # noqa: BLE001 (closed)
                pass

    def close(self) -> None:
        if _open.get(self.source_id) is self:
            del _open[self.source_id]
        try:
            self.player.close()
        except Exception:  # noqa: BLE001 (already closed)
            pass
