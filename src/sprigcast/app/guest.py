"""Guest link (P4): one guest's camera and mic in the stream from a plain link, free.

The picture and sound go straight from the guest's browser to SprigCast (WebRTC, peer to peer). Our free
Cloudflare Worker (integrations/guest-link, https://guest.slothbloom.com) only passes the few messages the two
need to find each other. There is NO TURN relay (user 2026-12-09: "if its not free then we will hold off on
this"), so on a network that blocks direct calls the call can't connect, and both sides say so plainly:
FAILED and TIPS here, the same words on the guest's page.

How it's used (Bramble's window and Tools → Guest Link call these):
    session = guest.start(collection, scene)   # a new link; the guest leaf is added to that bloom
    session.guest_url                          # what the streamer sends the guest
    guest.state(session)                       # {"state", "guest", "here", "words"}; poll every few seconds
    guest.admit(session) / guest.turn_away(session)   # a guest asked to join ("asking"): let them in or not
    guest.end(collection, session)             # ends the link and removes the leaf

Asked to join (user 2026-12-14 "a better gate on the link that is shared"): links are made with ?ask=1, so a guest
who opens one only knocks until the streamer lets them in from the card; the one let in gets a pass for that link
and comes back in by themselves after a reload. A link with nobody on it for IDLE_S turns off (the Worker ends it;
Quiet is this side's own clock for the same, so an older Worker behaves the same), and the card says so.

Logs name a link by short(room) only: the room is in the guest link, and logs go into Export report.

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

from sprigcast.core.lang import tr

log = logging.getLogger(__name__)

SERVER = "https://guest.slothbloom.com"
TIMEOUT_S = 8
POLL_S = 3  # how often the card reads the call's state (one tiny request; only while a link is in use)
IDLE_S = 60  # a link with nobody on it this long turns off (user 2026-12-14; the Worker's IDLE_MS)

FAILED = "Couldn't connect: this network blocks direct calls."
TIPS = (
    "Try another network, like home Wi-Fi instead of work or school.",
    "Turn off any VPN.",
    "Use your phone's hotspot.",
)
WORDS = {  # what the streamer sees for each state the host page reports
    "waiting": "Waiting for your guest to open the link.",
    "asking": "{name} wants to join.",
    "connecting": "Connecting to {name}…",
    "connected": "{name} is on.",
    "failed": FAILED,
    "left": "{name} left. The link still works if they come back.",
    "ended": "This guest link has ended.",
    "off": "Nobody joined for a minute, so the link turned off. Make a new one when you're ready.",
    "unknown": "Can't reach the guest link right now. Trying again.",
    # the guest is on the link but SprigCast's guest leaf isn't (removed, or its page still loading on a slow PC):
    # the call can't start without it (Mike's build 13 log 2026-12-13: links made and ended, no call ever started)
    "no_leaf": "{name} is waiting for your guest sprig to load. If it isn't in a bloom, press Add to This Bloom.",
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
    ask: bool = False  # the Worker asks the streamer before a guest joins (older Workers let them straight in)


Opener = Callable[..., Any]


def short(room: str) -> str:
    """A link as the logs name it: enough to follow one link through a log, too little to join it."""
    return (room or "")[:4] + "…"


class _Kept:
    """One HTTPS connection kept open for the status reads (every POLL_S while a link is in use). A fresh one each
    time meant a TLS handshake and a Windows certificate check every 3 s: on a 4 GB AMD E2 they overlapped 1-5 s
    stalls (Mike's build 13 log, 2026-12-13, "busy then: guest-state at do_handshake"). Used only for the plain
    case (no proxy set, the real opener); one read at a time (the card's reader asks again only when the last is
    back). A connection the server closed is opened again once."""

    def __init__(self):
        import threading

        self._lock = threading.Lock()
        self._conn = None
        self._host = ""
        self.opened = 0  # connections made (the log says how often, to see a server dropping them)

    def request(self, method: str, url: str, headers: dict) -> tuple[int, bytes]:
        import http.client
        from urllib.parse import urlsplit

        parts = urlsplit(url)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        with self._lock:
            for attempt in (0, 1):
                if self._conn is None or self._host != parts.netloc:
                    self.close_locked()
                    self._conn = http.client.HTTPSConnection(parts.netloc, timeout=TIMEOUT_S)
                    self._host = parts.netloc
                    self.opened += 1
                try:
                    self._conn.request(method, path, headers=headers)
                    reply = self._conn.getresponse()
                    body = reply.read()
                    if reply.will_close:
                        self.close_locked()
                    return int(reply.status), body
                except (http.client.HTTPException, OSError):
                    self.close_locked()
                    if attempt:
                        raise
            raise OSError("unreachable")

    def close_locked(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except OSError:
                pass
        self._conn = None

    def close(self) -> None:
        with self._lock:
            self.close_locked()


_kept = _Kept()


def _plain_network() -> bool:
    """No proxy set for https (urlopen would use it; a kept connection goes direct)."""
    try:
        return not urllib.request.getproxies().get("https")
    except Exception:  # noqa: BLE001 (unknown: let urlopen decide)
        return False


def _request(method: str, path: str, key: str = "", opener: Opener = urllib.request.urlopen,
             server: str = SERVER, keep: bool = False) -> tuple[int, dict]:
    from sprigcast import __version__

    headers = {"User-Agent": f"SprigCast/{__version__}", "Accept": "application/json"}
    if key:
        headers["x-host-key"] = key
    request = urllib.request.Request(f"{server}{path}", method=method, headers=headers,
                                     data=b"" if method == "POST" else None)
    if keep and opener is urllib.request.urlopen and server.startswith("https://") and _plain_network():
        status, raw = _kept.request(method, f"{server}{path}", headers)
        try:
            return status, json.loads(raw or b"{}")
        except ValueError:
            return status, {}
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
        status, body = _request("POST", "/v1/rooms?ask=1", opener=opener, server=server)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        log.warning("guest link: no new link (%s)", type(exc).__name__)
        raise GuestError("Couldn't make a guest link: check the internet connection and try again.") from exc
    if status == 429:
        log.warning("guest link: no new link (too many just now)")
        raise GuestError("Too many guest links just now. Wait a minute and try again.")
    if status != 200 or not body.get("room") or not body.get("key"):
        log.warning("guest link: server said %s %s", status, str(body.get("error", ""))[:40])
        raise GuestError("The guest link service didn't answer properly. Try again in a minute.")
    ask = bool(body.get("ask"))
    log.info("guest link %s: made (%s)", short(str(body["room"])),
             "guests ask to join" if ask else "older service: guests join straight away")
    return Session(room=str(body["room"]), key=str(body["key"]), guest_url=str(body["guest_url"]),
                   host_url=str(body["host_url"]), ask=ask)


def is_guest(config) -> bool:
    return getattr(config, "kind", "") == "browser" and bool((getattr(config, "settings", None) or {}).get("guest"))


TWO = ".2"  # host page hash ending: the guest's camera on top, their screen under it (one page, one call)
PART_W, PART_H = 1280, 720  # each half of a two-part page


def leaf_settings(session: Session, width: int = 1280, height: int = 720, two: bool = False) -> dict[str, Any]:
    """A web page leaf showing only the guest's picture (two: camera above, shared screen below); its sound to
    its own strip in Sound."""
    from sprigcast.sources.browser import DEFAULTS

    url = session.host_url + (TWO if two else "")
    # The guest's sound is under Browser on the Sound card with every other web page (user 2026-12-14)
    return {**DEFAULTS, "url": url, "width": int(width), "height": int(height),
            "audio_to_mixer": True, "keep_running": True, "never_rest": True, "guest": session.room,
            "volume_db": 0.0, "muted": False, "group": "Web Pages"}


def add_leaf(collection, scene, session: Session, name: str = "Guest") -> Session:
    """Put the guest leaf in this bloom or sprig (16:9, two thirds of the canvas, centred)."""
    from sprigcast.core.scene import SourceConfig

    width, height = 1280, 720
    config = SourceConfig(id=collection.new_source_id("browser"), kind="browser", name=name,
                          settings=leaf_settings(session, width, height))
    collection.sources.append(config)
    scene.items.append(_centred(collection, scene, config.id, width, height))
    return Session(**{**session.__dict__, "source_id": config.id})


def _centred(collection, scene, source_id: str, width: int, height: int):
    from sprigcast.core.scene import SceneItem

    canvas = collection.canvas(scene.canvas)
    scale = min(canvas.width / width, canvas.height / height) * 2 / 3
    return SceneItem(source=source_id, x=(canvas.width - width * scale) / 2,
                     y=(canvas.height - height * scale) / 2, scale=scale)


def place(collection, scene, session: Session) -> tuple[Session, bool]:
    """Tools → Guest Link's Add to This Bloom: the link's guest leaf in this bloom or sprig too (centred, two thirds
    of the canvas), or a new one if it was removed. Returns (session with its leaf, False when it was already
    there)."""
    config = next((c for c in collection.sources if is_guest(c) and c.settings.get("guest") == session.room), None)
    if config is None:
        log.info("guest link %s: leaf added again", short(session.room))
        return add_leaf(collection, scene, session), True
    session = Session(**{**session.__dict__, "source_id": config.id})
    if any(item.source == config.id for item in scene.items):
        return session, False
    settings = config.settings or {}
    two = str(settings.get("url", "")).endswith(TWO)
    width = int(settings.get("width", PART_W) or PART_W)
    height = PART_H if two else int(settings.get("height", PART_H) or PART_H)
    item = _centred(collection, scene, config.id, width, height)
    if two:  # a Co-Stream page: its camera half only
        item.crop = (0, 0, 0, PART_H)
    scene.items.append(item)
    log.info("guest link %s: leaf placed in another bloom", short(session.room))
    return session, True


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
    session = add_leaf(collection, scene, new_link(opener, server))
    log.info("guest link %s: leaf added", short(session.room))
    return session


def remove_leaves(collection, room: str | None = None) -> list[str]:
    """Take guest leaves out of every bloom and sprig (just this link's, or all). Returns their ids."""
    gone = [c.id for c in collection.sources if is_guest(c) and (room is None or c.settings.get("guest") == room)]
    if not gone:
        return []
    for scene in collection.scenes:
        scene.items = [item for item in scene.items if item.source not in gone]
    collection.sources = [c for c in collection.sources if c.id not in gone]
    return gone


def end(collection, session: Session, opener: Opener = urllib.request.urlopen, server: str = SERVER,
        why: str = "the streamer ended it", wait: bool = True) -> list[str]:
    """End the link (the guest is told) and remove its leaf. The leaf goes even if the Worker can't be reached:
    the link then runs out by itself (within a minute with nobody on it, else 12 hours). wait=False: the leaf goes
    now and the Worker is told on a worker thread (the window's End Link and auto-off: an unreachable Worker
    waits up to TIMEOUT_S, never on the window's thread)."""
    if not wait:
        from sprigcast.core import workers

        workers.run(_tell_ended, session, opener, server, name="guest link end")
    else:
        _tell_ended(session, opener, server)
    gone = remove_leaves(collection, session.room)
    log.info("guest link %s: ended (%s), %d leaf(s) removed", short(session.room), why, len(gone))
    return gone


def _tell_ended(session: Session, opener: Opener, server: str) -> None:
    _kept.close()  # no more status reads for this link
    try:
        status, _body = _request("DELETE", f"/v1/rooms/{session.room}", key=session.key, opener=opener,
                                 server=server)
        if status not in (200, 404):
            log.warning("guest link %s: server said %s on ending it", short(session.room), status)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        log.info("guest link %s: couldn't tell the server it ended (%s); it runs out by itself", short(session.room),
                 type(exc).__name__)


def gone(collection, session: Session, why: str) -> list[str]:
    """The link ended on the server (it turned off with nobody on it, ran out, or was ended elsewhere): its leaf goes,
    as end() does, with nothing to tell the server."""
    removed = remove_leaves(collection, session.room)
    _kept.close()
    log.info("guest link %s: ended by the service (%s), %d leaf(s) removed", short(session.room), why, len(removed))
    return removed


def _host_call(session: Session, what: str, opener: Opener, server: str) -> bool:
    try:
        status, body = _request("POST", f"/v1/rooms/{session.room}/{what}", key=session.key, opener=opener,
                                server=server)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        log.warning("guest link %s: couldn't %s the guest (%s)", short(session.room), what, type(exc).__name__)
        return False
    if status != 200:
        log.warning("guest link %s: %s said %s %s", short(session.room), what, status,
                    str(body.get("error", ""))[:40])
        return False
    return True


def admit(session: Session, opener: Opener = urllib.request.urlopen, server: str = SERVER) -> bool:
    """Let in the guest asking to join (state "asking"). False when it didn't go through (say so, try again)."""
    done = _host_call(session, "admit", opener, server)
    if done:
        log.info("guest link %s: guest let in", short(session.room))
    return done


def turn_away(session: Session, opener: Opener = urllib.request.urlopen, server: str = SERVER) -> bool:
    """Turn away the guest asking to join: they're told, and the link waits for someone else."""
    done = _host_call(session, "refuse", opener, server)
    if done:
        log.info("guest link %s: guest turned away", short(session.room))
    return done


def tidy(collection) -> list[str]:
    """At start: a guest leaf left from before belongs to a link nobody is using now, so it goes."""
    gone = remove_leaves(collection)
    if gone:
        log.info("guest link: removed %d leftover guest leaf(s)", len(gone))
    return gone


def words(state: str, guest: str = "") -> str:
    return tr(WORDS.get(state, WORDS["unknown"]), name=guest or tr("Your guest"))


def state(session: Session, opener: Opener = urllib.request.urlopen, server: str = SERVER) -> dict[str, Any]:
    """The call as the host page last reported it, with the words to show the streamer."""
    try:
        status, body = _request("GET", f"/v1/rooms/{session.room}", key=session.key, opener=opener, server=server,
                                keep=True)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        status, body = 0, {}
    if status == 404:
        now = "off" if body.get("why") == "idle" else "ended"
    elif status != 200:
        now = "unknown"
    else:
        now = str(body.get("state", "waiting"))
    guest = str(body.get("guest", "") or "")
    # host: the guest leaf's page is on the link (None from a Worker too old to say). Without it a guest who is in
    # just waits: say so rather than "Waiting for your guest" with the guest right there.
    host = body.get("host") if status == 200 else None
    if host is False and body.get("here") and now in ("waiting", "left"):
        now = "no_leaf"
    return {"state": now, "guest": guest, "here": bool(body.get("here")), "words": words(now, guest),
            "camera": bool(body.get("camera")), "mic": bool(body.get("mic")), "screen": bool(body.get("screen")),
            "tips": list(TIPS) if now == "failed" else [], "ends_in_s": int(body.get("ends_in_s", 0) or 0),
            "asking": now == "asking" or bool(body.get("asking")), "status": status, "host": host,
            "detail": str(body.get("detail", "") or "")[:120], "device": str(body.get("device", "") or "")[:40]}


class Quiet:
    """This side's clock for a link nobody is on (Tools → Guest Link): from when it was made, or since its guest
    left. seen() says when IDLE_S have gone by; a read that couldn't reach the service neither runs it out nor
    starts it again. A guest on the link, or asking to join, keeps it on."""

    BUSY = ("asking", "connecting", "connected", "failed", "no_leaf")

    def __init__(self, now: float, limit: float = IDLE_S):
        self.limit = limit
        self.since: float | None = now

    def seen(self, read: dict[str, Any], now: float) -> bool:
        """True when the link should turn off now."""
        state = str(read.get("state", "unknown"))
        if state in ("unknown", "ended", "off"):
            return False
        if read.get("here") or state in self.BUSY:
            self.since = None
            return False
        if self.since is None:
            self.since = now
        return now - self.since >= self.limit

    def left(self, now: float) -> int | None:
        """Whole seconds before it turns off (None while someone is on it)."""
        if self.since is None:
            return None
        return max(0, int(self.limit - (now - self.since) + 0.999))
