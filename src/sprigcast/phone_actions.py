"""Approve from the phone and hand the stream to the phone (user 2027-01-01, Honeysuckle's thread: "All of the
suggestions", phases 2 and 3 "All of it"). Both are SprigCast API actions, so a phone linked at home or from
anywhere (control/anywhere.py's allow-list) asks for them like any app.

Needs You from the phone:
    {"do": "needs.list"}            -> {"count", "items": [{id, kind, name, what, cost, at}], "lists": [...]}
    {"do": "needs.allow", "id": 7}  -> the same as Allow in SprigCast's Waiting for You list (viewer_requests.approve)
    {"do": "needs.skip", "id": 7}   -> the same as Skip there (viewer_requests.decline: the points go back)
    event "needs.changed"           -> {"count", "waiting"} each time something comes in or is answered
    alert "needs"                   -> each new one on the shared list, to a phone linked from anywhere (came_in)

"items" is the shared waiting list (requests, memes, webcam snaps, drawings, Bingo squares), oldest first; a viewer
who sent theirs anonymously has name "". "lists" are plugins' own waiting lists (Tier Vote ideas...), counts only:
those are answered in SprigCast. Only what the phone shows goes out, never a file's path.

Hand-off, the stream moves to the phone:
    {"do": "handoff.start", "held": true}  -> {"endsIn": 5, "bloom", "details": [...]}
    {"do": "handoff.cancel"}               -> {"canceled", "bloom"}: stay live on the PC (only before the end);
                                           the bloom that was on air before Be Right Back comes back
    {"do": "handoff.start", "held": true, "dry": true}  -> the same, but the stream never ends: ENDS_IN_S later the
                                           bloom that was on air comes back (a test nobody notices but the BRB)

handoff.start puts Be Right Back on air (Away mode's bloom when one is set, else a bloom named "Be Right Back" or
"BRB"; none: what's on air stays) and ends the stream ENDS_IN_S later, so viewers see Be Right Back while the phone
starts. "youtube" (only when the PC is live there): {"broadcastId", "streamId"} of the broadcast viewers watch, for
the phone to send to that same key (it keeps that broadcast from stopping itself); null when YouTube shows none.
"details" are the title, category and tags of each signed-in platform SprigCast streams to (details.get's
shape), for the phone to go live with the same ones; null when asked from a step list or a hotkey (they wait for the
platforms' answers). The phone needs its one-second hold for it (control/anywhere.py NEEDS_HOLD).

The log says counts and kinds only, never a viewer's name, a title or a key.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

log = logging.getLogger(__name__)

ENDS_IN_S = 5
BRB_NAMES = ("be right back", "brb")
_state: dict[str, Any] = {"server": None, "soon": False, "timer": None, "handoff": None}
_LOCK = threading.Lock()


# Needs You -------------------------------------------------------------------------------------------------


def _item(row: dict[str, Any]) -> dict[str, Any]:
    return {"id": int(row["n"]), "kind": str(row.get("kind", "")), "name": "" if row.get("anon") else
            str(row.get("name", "")), "what": str(row.get("what", "")), "cost": int(row.get("cost") or 0),
            "at": float(row.get("at") or 0)}


def needs_list() -> dict[str, Any]:
    from sprigcast import needs_you, viewer_requests

    items = [_item(row) for row in viewer_requests.waiting()]
    lists = [{"key": key, "title": title, "count": many} for key, title, many, _open in needs_you.lists()
             if key != "waiting"]
    return {"count": len(items) + sum(entry["count"] for entry in lists), "items": items, "lists": lists}


def _number(data: dict[str, Any]) -> int:
    from sprigcast.control.native import ApiError

    value = data.get("id")
    if isinstance(value, bool) or not isinstance(value, (int, str)) or not str(value).isdigit():
        raise ApiError("bad_request", "id is the number needs.list gave.", field="id", reason="missing")
    return int(value)


def _answer(data: dict[str, Any], yes: bool, api=None) -> dict[str, Any]:
    from sprigcast import viewer_requests
    from sprigcast.control.native import ApiError

    n = _number(data)
    row = next((w for w in viewer_requests.waiting() if int(w["n"]) == n), None)
    done = (viewer_requests.approve if yes else viewer_requests.decline)(n)
    if not done:
        # Answered already (in SprigCast, or by a second phone), or it timed out: the phone's list was old
        raise ApiError("not_found", "That one was already answered.", reason="answered")
    kind = row.get("kind", "request") if row else "request"
    if getattr(getattr(api, "caller", None), "anywhere", False):  # (Petal PC) a phone away from home answered it
        log.info("needs: answered from a phone (anywhere): a %s %s", kind, "allowed" if yes else "skipped")
    else:
        log.info("needs you: a %s %s from an app", kind, "allowed" if yes else "skipped")
    return needs_list()


def came_in(row: dict[str, Any]) -> None:
    """A new one on the shared waiting list: its alert for a phone linked from anywhere (anywhere_alerts.needs
    does nothing while none is). what: request, meme, snap (a meme with a webcam snap), drawing or bingo."""
    kind = str(row.get("kind", ""))
    what = "snap" if kind == "meme" and row.get("snap") else kind
    words = row.get("note") or " / ".join(str(row[k]) for k in ("top", "bottom") if row.get(k)) or row.get("what", "")
    try:
        from sprigcast import anywhere_alerts

        anywhere_alerts.needs(str(row["n"]), what, "" if row.get("anon") else str(row.get("name", "")), str(words))
    except Exception:  # noqa: BLE001 - a phone not told never stops the request itself
        log.exception("needs you: the phone's alert for a %s failed", what)


def changed() -> None:
    """Something came in or was answered (any thread): one needs.changed for a burst of them."""
    state = _state  # the burst belongs to this state (and its server): a later attach starts its own
    if state["server"] is None:
        return
    with _LOCK:
        if state["soon"]:
            return
        state["soon"] = True
    from PySide6.QtCore import QCoreApplication, QTimer

    app = QCoreApplication.instance()
    if app is None:
        state["soon"] = False
        return
    QTimer.singleShot(0, app, lambda: _tell(state))  # (to the window's thread: the timer and sockets live there)


def _tell(state: dict[str, Any]) -> None:
    from PySide6.QtCore import QTimer

    QTimer.singleShot(200, lambda: _send(state))  # a burst (Skip All, a raid of memes) is one event


def _send(state: dict[str, Any]) -> None:
    from sprigcast.control.native import send_event

    with _LOCK:
        state["soon"] = False
    if state is not _state:  # attached again since (a new window, or a test): that one tells its own apps
        return
    server = state["server"]
    if server is None or getattr(server, "native", None) is None:
        return
    now = needs_list()
    try:
        send_event(server.native, "needs.changed", {"count": now["count"], "waiting": len(now["items"])})
    except Exception:  # noqa: BLE001 - a phone not told never stops the list itself
        log.exception("needs you: couldn't tell the apps")


# Hand-off ---------------------------------------------------------------------------------------------------


def _brb_bloom(api) -> str:
    from sprigcast import away_mode

    chosen = str(away_mode.settings().get("bloom") or "")
    if chosen:
        return chosen
    try:
        blooms = api.run("blooms.list", {}).get("blooms") or []
    except Exception:  # noqa: BLE001
        return ""
    for bloom in blooms:
        name = str(bloom.get("name") or "")
        if name.strip().lower() in BRB_NAMES:
            return name
    return ""


def _places(api) -> list[str]:
    """The signed-in platforms SprigCast streams to (Twitch, YouTube, Kick), as Stream Details edits them."""
    from sprigcast.app.stream_details_dialog import places_for
    from sprigcast.output import stream_details as sd

    out = []
    for place in places_for(api.col.outputs):
        if place.service in sd.SERVICES and sd.account(place.service) and place.service not in out:
            out.append(place.service)
    return out


def _live_places(api) -> list[str]:
    """The platforms this PC's stream is sent to right now (Twitch, YouTube, Kick, TikTok...), by the outputs the live
    session really streams to. The phone goes live on these only (Dew 01-01: the PC live on hidden Twitch only, the
    phone went live on YouTube and Kick too, from switched-off places)."""
    ids = set((getattr(api.host, "stream_places", lambda: {})() or {}).keys())
    out: list[str] = []
    for output in api.col.outputs:
        if output.id in ids and output.service and output.service not in out:
            out.append(output.service)
    return out


def _twitch_test(api) -> bool:
    """The PC's live Twitch is Test Only (bandwidthtest: never shown to viewers). The phone follows it (Dew 01-01)."""
    ids = set((getattr(api.host, "stream_places", lambda: {})() or {}).keys())
    return any(o.id in ids and o.service == "twitch" and getattr(o, "bandwidth_test", False)
               for o in api.col.outputs)


def _youtube_sending(api) -> list[tuple[str, str]]:
    """(canvas, key ref) of each YouTube place the PC's stream really sends to, horizontal first. Briar 01-02: with a
    horizontal place set up but only the vertical one live, the horizontal key was looked up and nothing found."""
    ids = set((getattr(api.host, "stream_places", lambda: {})() or {}).keys())
    out = [(str(getattr(o, "canvas", "") or ""), o.key_ref) for o in api.col.outputs
           if o.id in ids and o.service == "youtube" and getattr(o, "key_ref", None)]
    return sorted(out, key=lambda p: p[0] != "horizontal")


def _youtube_live(sending: list[tuple[str, str]]) -> dict[str, str] | None:
    """The YouTube broadcast the PC is live in now and the stream (key) it's bound to: {"broadcastId", "streamId"},
    so the phone sends to that same key and viewers stay on the same watch page (Dew 01-01, Private test 4: the
    phone made a new broadcast, the PC's page stayed on Be Right Back). sending: _youtube_sending, the first that
    YouTube shows live is named (the phone carries on one stream; the others end with the PC). None when YouTube
    shows none. A worker."""
    from sprigcast.output import stream_details as sd
    from sprigcast.output.keys import get_key

    keys = [(canvas, get_key(ref)) for canvas, ref in sending]
    keys = [(canvas, key) for canvas, key in keys if key]
    if not keys:
        log.info("hand-off: no YouTube key to look the live stream up by")
        return None

    def call(token: str) -> tuple[str, dict[str, str]] | None:
        streams = sd._youtube_streams_for_keys(token, *[key for _c, key in keys])
        for (canvas, _key), stream in zip(keys, streams):
            if not stream or not stream.get("id"):
                continue
            found = sd._youtube_broadcast(token, stream["id"])
            if found and (found.get("status") or {}).get("lifeCycleStatus") in ("live", "liveStarting"):
                return canvas, {"broadcastId": str(found.get("id") or ""), "streamId": str(stream["id"])}
        return None

    try:
        found = sd._with_token("youtube", call)
    except Exception as exc:  # noqa: BLE001 - the phone then starts its own, as before
        log.info("hand-off: YouTube's live stream couldn't be looked up (%s)", type(exc).__name__)
        return None
    if found is None:
        log.info("hand-off: YouTube shows no live stream on the PC's key%s, the phone starts its own",
                 "s" if len(keys) > 1 else "")
        return None
    canvas, out = found
    others = [c for c, _k in keys if c != canvas]
    log.info("hand-off: the phone joins the PC's YouTube stream (the %s place)%s", canvas or "only",
             f"; the {' and '.join(others)} one ends with the PC" if others else "")
    return out


def handoff_start(api, data: dict[str, Any]) -> Any:
    from PySide6.QtCore import QTimer

    from sprigcast.control.native import ApiError, Later

    if api.host.stream_status() is None:
        raise ApiError("not_allowed", "Not live.")
    if _state["handoff"] is not None:
        raise ApiError("not_allowed", "The stream is already moving to the phone.", reason="busy")
    dry = data.get("dry") is True
    bloom = _brb_bloom(api)
    before: dict[str, dict[str, str]] = {}  # each canvas's own bloom (Dew 01-01: vertical got horizontal's)
    if bloom:  # kept for a dry run and for Cancel, which both put it back (Dew 01-01: Cancel left BRB up)
        try:
            on_air = (api.run("bloom.current", {}) or {}).get("onAir") or {}
            before = {shape: {"id": str(b.get("id") or ""), "name": str(b.get("name") or "")}
                      for shape, b in on_air.items() if isinstance(b, dict) and (b.get("id") or b.get("name"))}
        except ApiError:
            before = {}
    shown = False
    if bloom:
        try:
            api.run("bloom.show", {"bloom": bloom})
            shown = True
        except ApiError as exc:
            log.info("hand-off: Be Right Back didn't go on air (%s)", exc.code)
    timer = QTimer()
    timer.setSingleShot(True)
    _state["handoff"] = {"api": api, "timer": timer, "dry": dry, "before": before if shown else {},
                         "at": time.monotonic(), "asker": getattr(api, "caller", None)}
    timer.timeout.connect(_end)
    timer.start(ENDS_IN_S * 1000)
    live = _live_places(api)
    places = [p for p in _places(api) if p in live]
    log.info("hand-off: %s in %d s (Be Right Back %s, details of %d places asked)",
             "dry run, the stream stays live; the bloom comes back" if dry else "the stream ends", ENDS_IN_S,
             "on air" if shown else "not set", len(places) if api.later_ok else 0)
    twitch_test = "twitch" in live and _twitch_test(api)
    log.info("hand-off: the PC is live on %s%s", ", ".join(live) or "no known platform",
             " (Twitch Test Only)" if twitch_test else "")
    answer = {"endsIn": ENDS_IN_S, "bloom": bloom if shown else None, "details": None, "dry": dry, "live": live,
              "twitchTest": twitch_test}
    if "youtube" in live:
        answer["youtube"] = None  # filled in with the details (needs SprigCast's YouTube sign-in)
    if not api.later_ok or not places:
        if api.later_ok:
            answer["details"] = []
        return answer
    keys = {platform: api._details_keys(platform) for platform in places}
    youtube = _youtube_sending(api) if "youtube" in places else []

    def job():
        from sprigcast.output import stream_details as sd

        got = []
        for platform in places:
            try:
                got.append((platform, sd.load(platform, *keys[platform])))
            except Exception as exc:  # noqa: BLE001 - one platform not answering leaves the others
                log.info("hand-off: %s's details didn't come (%s)", platform, type(exc).__name__)
        return got, _youtube_live(youtube) if "youtube" in places else None

    def then(future):
        got, youtube = future.result()
        log.info("hand-off: details of %d places ready %.0f ms after the start", len(got),
                 1000 * (time.monotonic() - _state["handoff"]["at"]) if _state["handoff"] else 0)
        out = {**answer, "details": [api._details_out(platform, d) for platform, d in got]}
        if "youtube" in places:
            out["youtube"] = youtube
        return out

    return Later(job, then)


def _put_back(api, before: dict[str, dict[str, str]]) -> bool:
    """Each canvas's bloom from before Be Right Back, on air again in that canvas only. False when one couldn't be."""
    back = True
    for shape, was in before.items():
        try:
            api.run("bloom.show", {"bloom": was["id"] or was["name"], "shape": shape})
        except Exception as exc:  # noqa: BLE001 - it may have been removed meanwhile
            log.info("hand-off: the %s bloom before Be Right Back couldn't come back (%s)", shape,
                     getattr(exc, "code", type(exc).__name__))
            back = False
    return back


def _first_name(before: dict[str, dict[str, str]]) -> str | None:
    was = before.get("horizontal") or next(iter(before.values()), None)
    return was["name"] if was else None


def _end() -> None:
    run = _state["handoff"]
    _state["handoff"] = None
    if run is None:
        return
    api = run["api"]
    took = 1000 * (time.monotonic() - run["at"])
    if run["dry"]:
        back = bool(run["before"]) and _put_back(api, run["before"])
        log.info("hand-off: dry run done after %.0f ms, the stream stays live (bloom %s)", took,
                 "back" if back else "left")
        return
    if api.host.stream_status() is None:
        log.info("hand-off: the stream had already ended")
        return
    if getattr(run.get("asker"), "left", False):
        # The phone's link went before the end: nobody would go live, so the PC stays on air (Dew 01-01 run C)
        back = bool(run["before"]) and _put_back(api, run["before"])
        log.info("hand-off: the phone's link went %.0f ms after the start, the stream stays live on the PC "
                 "(bloom %s)", took, "back" if back else "left")
        return
    api.host.stop_stream()
    log.info("hand-off: ended the stream on the PC %.0f ms after the start", took)


def handoff_cancel(api, data: dict[str, Any]) -> dict[str, Any]:
    run = _state["handoff"]
    _state["handoff"] = None
    if run is None:
        return {"canceled": False}
    run["timer"].stop()
    back = bool(run["before"]) and _put_back(run["api"], run["before"])
    log.info("hand-off: canceled, the stream stays live on the PC (bloom %s)",
             "back" if back else "left" if not run["before"] else "not back")
    return {"canceled": True, "bloom": _first_name(run["before"]) if back else None}


def register_actions() -> None:
    from sprigcast.control.native import register_action

    register_action("needs.list", "Everything waiting for your yes or no (Needs You): the shared list's items with "
                    "their id, and plugins' own lists as counts.", {}, lambda api, data: needs_list())
    register_action("needs.allow", "Allow one thing from needs.list, as Allow in SprigCast does.",
                    {"id": "its id from needs.list"}, lambda api, data: _answer(data, True, api))
    register_action("needs.skip", "Skip one thing from needs.list, as Skip in SprigCast does (its points go back).",
                    {"id": "its id from needs.list"}, lambda api, data: _answer(data, False, api))
    register_action("handoff.start", f"Move the stream to the phone: Be Right Back goes on air and the stream ends "
                    f"{ENDS_IN_S} s later; answers each platform's title, category and tags.", {}, handoff_start)
    register_action("handoff.cancel", "Stay live on the PC: stops a hand-off before the stream ends and puts back the bloom that was on air.", {},
                    handoff_cancel)


def attach(server) -> None:
    """The window's control server: needs.changed goes to its apps."""
    from sprigcast import needs_you, viewer_requests

    first = _state["server"] is None
    _state["server"] = server
    if first:
        viewer_requests.on_changed(changed)
        needs_you.on_ping(changed)
