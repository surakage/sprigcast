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


TWO = ".2"  # host page hash ending: the guest's camera on top, their screen under it (one page, one call)
PART_W, PART_H = 1280, 720  # each half of a two-part page


def leaf_settings(session: Session, width: int = 1280, height: int = 720, two: bool = False) -> dict[str, Any]:
    """A web page leaf showing only the guest's picture (two: camera above, shared screen below); its sound to
    its own strip in Sound."""
    from sprigcast.sources.browser import DEFAULTS

    url = session.host_url + (TWO if two else "")
    return {**DEFAULTS, "url": url, "width": int(width), "height": int(height),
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


def co_stream_items(collection, session: Session, camera_box, screen_box, name: str = "Partner"):
    """Co-Stream (user 2026-12-11): one page and one call give two leaves, the guest's camera and the screen they
    share, each cut from its half of the page. Boxes are canvas pixels (x, y, w, h). Returns (items, session with
    its leaf's id). The screen half stays empty (see-through) until they share it."""
    from sprigcast.app.starter_templates import fit
    from sprigcast.core.edit import cover
    from sprigcast.core.scene import SceneItem, SourceConfig

    config = next((c for c in collection.sources if c.id == session.source_id and is_guest(c)), None)
    if config is not None:
        make_two(collection, config, session)  # the link already open (Guest Link card): its page splits in two
    else:
        config = SourceConfig(id=collection.new_source_id("browser"), kind="browser", name=f"{name} (Guest)",
                              settings=leaf_settings(session, PART_W, 2 * PART_H, two=True))
        collection.sources.append(config)
    (left, top, right, bottom), scale = cover((PART_W, PART_H), (round(camera_box[2]), round(camera_box[3])))
    camera = SceneItem(source=config.id, x=camera_box[0], y=camera_box[1], scale=scale,
                       crop=(left, top, right, bottom + PART_H))
    x, y, scale = fit((PART_W, PART_H), screen_box)
    screen = SceneItem(source=config.id, x=x, y=y, scale=scale, crop=(0, PART_H, 0, 0))
    return [camera, screen], Session(**{**session.__dict__, "source_id": config.id})


def make_two(collection, config, session: Session) -> None:
    """Turn a one-part guest leaf into Co-Stream's two-part page (camera on top, screen below). Where it's already
    placed it keeps showing just the camera: those placements are cut to the top half."""
    settings = dict(config.settings or {})
    if str(settings.get("url", "")).endswith(TWO):
        return
    settings.update(url=session.host_url + TWO, width=PART_W, height=2 * PART_H)
    old_h = int((config.settings or {}).get("height", PART_H) or PART_H)
    config.settings = settings
    for scene in collection.scenes:
        for item in scene.items:
            if item.source == config.id:
                left, top, right, bottom = item.crop
                # (its old page was old_h tall, all camera: the new one is the camera's PART_H, then the screen)
                item.crop = (left, top, right, bottom + 2 * PART_H - old_h)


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
            "camera": bool(body.get("camera")), "mic": bool(body.get("mic")), "screen": bool(body.get("screen")),
            "tips": list(TIPS) if now == "failed" else [], "ends_in_s": int(body.get("ends_in_s", 0) or 0)}
