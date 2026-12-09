"""Guest link (P4): one guest's camera and mic in the stream from a plain link, free.

The picture and sound go straight from the guest's browser to SprigCast (WebRTC, peer to peer). Our free
Cloudflare Worker (integrations/guest-link, https://guest.slothbloom.com) only passes the few messages the two
need to find each other. There is NO TURN relay (user 2026-12-09: "if its not free then we will hold off on
this"), so on a network that blocks direct calls the call can't connect, and both sides say so plainly:
FAILED and TIPS here, the same words on the guest's page.

How it's used (Bramble's window calls these):
    session = guest.start(collection, scene)   # a new link; the guest leaf is added to that bloom
    session.guest_url                          # what the streamer sends the guest
    guest.state(session)                       # {"state", "guest", "here", "words"}; poll every few seconds
    guest.end(collection, session)             # ends the link and removes the leaf

The leaf is a web page leaf showing the host page, which draws only the guest's picture (nothing else on
stream). Its sound goes to its own strip in Sound (audio_to_mixer). It is there only while a link is in use:
end() removes it, and tidy() removes any left from a link that ended while SprigCast was closed.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

log = logging.getLogger(__name__)

SERVER = "https://guest.slothbloom.com"
TIMEOUT_S = 8
POLL_S = 3  # how often a window showing the call reads its state (one tiny request; only while it's open)

FAILED = "Couldn't connect: this network blocks direct calls."
TIPS = (
    "Try another network, like home Wi-Fi instead of work or school.",
    "Turn off any VPN.",
    "Use your phone's hotspot.",
)
WORDS = {  # what the streamer sees for each state the host page reports
    "waiting": "Waiting for your guest to open the link.",
    "connecting": "Connecting to {name}…",
    "connected": "{name} is on.",
    "failed": FAILED,
    "left": "{name} left. The link still works if they come back.",
    "ended": "This guest link has ended.",
    "unknown": "Can't reach the guest link right now. Trying again.",
}


class GuestError(Exception):
    """A plain sentence for the streamer: why there's no link."""


@dataclass(frozen=True)
class Session:
    room: str
    key: str
    guest_url: str
    host_url: str
    source_id: str = ""


Opener = Callable[..., Any]


def _request(method: str, path: str, key: str = "", opener: Opener = urllib.request.urlopen,
             server: str = SERVER) -> tuple[int, dict]:
    from sprigcast import __version__

    headers = {"User-Agent": f"SprigCast/{__version__}", "Accept": "application/json"}
    if key:
        headers["x-host-key"] = key
    request = urllib.request.Request(f"{server}{path}", method=method, headers=headers,
                                     data=b"" if method == "POST" else None)
    try:
        with opener(request, timeout=TIMEOUT_S) as reply:
            return int(getattr(reply, "status", 200)), json.loads(reply.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read() or b"{}")
        except ValueError:
            body = {}
        return int(exc.code), body


def new_link(opener: Opener = urllib.request.urlopen, server: str = SERVER) -> Session:
    """A new guest link from the Worker (no leaf yet)."""
    try:
        status, body = _request("POST", "/v1/rooms", opener=opener, server=server)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        log.warning("guest link: no new link (%s)", exc)
        raise GuestError("Couldn't make a guest link: check the internet connection and try again.") from exc
    if status == 429:
        raise GuestError("Too many guest links just now. Wait a minute and try again.")
    if status != 200 or not body.get("room") or not body.get("key"):
        log.warning("guest link: server said %s %s", status, body.get("error", ""))
        raise GuestError("The guest link service didn't answer properly. Try again in a minute.")
    log.info("guest link: new link %s", body["room"])
    return Session(room=str(body["room"]), key=str(body["key"]), guest_url=str(body["guest_url"]),
                   host_url=str(body["host_url"]))


def is_guest(config) -> bool:
    return getattr(config, "kind", "") == "browser" and bool((getattr(config, "settings", None) or {}).get("guest"))


def leaf_settings(session: Session, width: int = 1280, height: int = 720) -> dict[str, Any]:
    """A web page leaf showing only the guest's picture; its sound to its own strip in Sound."""
    from sprigcast.sources.browser import DEFAULTS

    return {**DEFAULTS, "url": session.host_url, "width": int(width), "height": int(height),
            "audio_to_mixer": True, "keep_running": True, "never_rest": True, "guest": session.room,
            "volume_db": 0.0, "muted": False}


def add_leaf(collection, scene, session: Session, name: str = "Guest") -> Session:
    """Put the guest leaf in this bloom or sprig (16:9, two thirds of the canvas, centred)."""
    from sprigcast.core.scene import SceneItem, SourceConfig

    canvas = collection.canvas(scene.canvas)
    width, height = 1280, 720
    config = SourceConfig(id=collection.new_source_id("browser"), kind="browser", name=name,
                          settings=leaf_settings(session, width, height))
    collection.sources.append(config)
    scale = min(canvas.width / width, canvas.height / height) * 2 / 3
    scene.items.append(SceneItem(source=config.id, x=(canvas.width - width * scale) / 2,
                                 y=(canvas.height - height * scale) / 2, scale=scale))
    return Session(**{**session.__dict__, "source_id": config.id})


def start(collection, scene, opener: Opener = urllib.request.urlopen, server: str = SERVER) -> Session:
    """A new guest link with its leaf in this bloom. Raises GuestError with words for the streamer."""
    return add_leaf(collection, scene, new_link(opener, server))


def remove_leaves(collection, room: str | None = None) -> list[str]:
    """Take guest leaves out of every bloom and sprig (just this link's, or all). Returns their ids."""
    gone = [c.id for c in collection.sources if is_guest(c) and (room is None or c.settings.get("guest") == room)]
    if not gone:
        return []
    for scene in collection.scenes:
        scene.items = [item for item in scene.items if item.source not in gone]
    collection.sources = [c for c in collection.sources if c.id not in gone]
    return gone


def end(collection, session: Session, opener: Opener = urllib.request.urlopen, server: str = SERVER) -> list[str]:
    """End the link (the guest is told) and remove its leaf. The leaf goes even if the Worker can't be reached:
    the link then runs out by itself within 12 hours."""
    try:
        _request("DELETE", f"/v1/rooms/{session.room}", key=session.key, opener=opener, server=server)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        log.info("guest link: couldn't tell the server it ended (%s); it runs out by itself", exc)
    log.info("guest link: ended %s", session.room)
    return remove_leaves(collection, session.room)


def tidy(collection) -> list[str]:
    """At start: a guest leaf left from before belongs to a link nobody is using now, so it goes."""
    gone = remove_leaves(collection)
    if gone:
        log.info("guest link: removed %d leftover guest leaf(s)", len(gone))
    return gone


def words(state: str, guest: str = "") -> str:
    return WORDS.get(state, WORDS["unknown"]).format(name=guest or "Your guest")


def state(session: Session, opener: Opener = urllib.request.urlopen, server: str = SERVER) -> dict[str, Any]:
    """The call as the host page last reported it, with the words to show the streamer."""
    try:
        status, body = _request("GET", f"/v1/rooms/{session.room}", key=session.key, opener=opener, server=server)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        status, body = 0, {}
    if status == 404:
        now = "ended"
    elif status != 200:
        now = "unknown"
    else:
        now = str(body.get("state", "waiting"))
    guest = str(body.get("guest", "") or "")
    return {"state": now, "guest": guest, "here": bool(body.get("here")), "words": words(now, guest),
            "tips": list(TIPS) if now == "failed" else [], "ends_in_s": int(body.get("ends_in_s", 0) or 0)}
