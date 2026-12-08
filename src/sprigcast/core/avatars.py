"""Viewers' profile pictures for on-stream cards (user 2026-12-08: "does it show the profile picture?", "look how
streamerbot does it"). As Streamer.bot does: Twitch's from Helix /users (profile_image_url, 300 x 300), YouTube's
from the chat item that brought the event (authorPhoto), Kick's from the webhook's user (profile_picture).

Light: asked for once per viewer on a helper thread when the event arrives, kept small in memory (up to KEEP
pictures, 160 px), never written to disk. Until one is ready, or when there is none, the card shows a Village Critter.
"""

from __future__ import annotations

import logging
import threading
import urllib.request
from collections import OrderedDict
from typing import Any

log = logging.getLogger(__name__)

KEEP = 64  # pictures kept in memory
SIDE = 160  # each one scaled down to this (the alert's circle is 124 box units)
_LOCK = threading.Lock()
_PICTURES: OrderedDict[tuple[str, str], Any] = OrderedDict()  # (platform, who) -> QImage, or None: none to be had
_ASKED: set[tuple[str, str]] = set()
ON = [True]  # tests turn it off: nothing is fetched


def _key(event) -> tuple[str, str]:
    return (str(event.platform or "twitch"), str(event.user_id or event.user or "").lower())


def ready(event):
    """The viewer's picture (a QImage) when it's here, else None (not yet, or none to be had)."""
    key = _key(event)
    with _LOCK:
        picture = _PICTURES.get(key)
        if picture is not None:
            _PICTURES.move_to_end(key)
        return picture


def want(event) -> None:
    """Start reading the viewer's picture (once per viewer), if it can be had."""
    key = _key(event)
    if not ON[0] or not key[1] or getattr(event, "test", False):
        return
    with _LOCK:
        if key in _ASKED or key in _PICTURES:
            return
        _ASKED.add(key)
    from sprigcast.core import workers

    workers.run(_fetch, event, key, name="profile picture")


def _url(event) -> str:
    url = str(getattr(event, "picture", "") or "")
    if url or (event.platform or "twitch") != "twitch":
        return url
    import urllib.parse

    from sprigcast.output import twitch_auth

    if event.user_id:
        path = f"/users?id={urllib.parse.quote(str(event.user_id))}"
    else:
        path = f"/users?login={urllib.parse.quote(str(event.user).lower())}"
    rows = twitch_auth.helix_get(lambda _uid: path).get("data") or []
    return str(rows[0].get("profile_image_url") or "") if rows else ""


def _fetch(event, key: tuple[str, str]) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    picture = None
    try:
        url = _url(event)
        if url.startswith("https://"):
            request = urllib.request.Request(url, headers={"User-Agent": "SprigCast"})
            with urllib.request.urlopen(request, timeout=8) as reply:
                data = reply.read(2_000_000)
            image = QImage.fromData(data)
            if not image.isNull():
                picture = image.scaled(SIDE, SIDE, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                       Qt.TransformationMode.SmoothTransformation)
    except Exception as exc:  # noqa: BLE001 (no picture: the critter shows)
        log.info("profile picture not read (%s)", type(exc).__name__)
    with _LOCK:
        if picture is not None:
            _PICTURES[key] = picture
            while len(_PICTURES) > KEEP:
                old, _ = _PICTURES.popitem(last=False)
                _ASKED.discard(old)
        # (none to be had: asked once a run, so a viewer without one isn't asked again)


def forget() -> None:
    with _LOCK:
        _PICTURES.clear()
        _ASKED.clear()
