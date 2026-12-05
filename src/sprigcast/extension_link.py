"""The link between SprigCast and the SprigCast Twitch extension (integrations/twitch-extension).

Paired once with a code from the extension's setup page (Chat Walkers → Twitch Extension → Connect). After that,
only while you're live and a Chat Walkers leaf is in your garden:
    every 5 s   what viewers see (which plugins are on, this month's leaderboards, Streamer Punishments' list and
                what's owed, Break & End Guard's next break, end and raid) is sent, if it changed (≤ 4 KB)
                Twitch viewers' Critter Catch Field Journals that changed are sent (Twitch ids, names, caught bits)
    every 10 s  walker picks viewers made in the extension are collected
The calls run on a helper thread. The key is kept like your other keys (encrypted on Windows). Nothing is sent
off air, and nothing else is sent.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from typing import Any

from sprigcast import community

log = logging.getLogger(__name__)

EBS = "https://extension.slothbloom.com"
SECRET = "chat_walkers/extension"
SNAPSHOT_EVERY_S = 5.0
PICKS_EVERY_S = 10.0
MAX_SNAPSHOT = 4096
BOARD_ROWS = 10
KINDS = ("critter_catch", "chat_walkers", "fan_crown", "roll_call", "first_five", "punishments", "break_guard")


def _post(path: str, auth: str, body: Any = None, method: str = "POST", timeout: float = 10.0) -> dict:
    data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    request = urllib.request.Request(f"{EBS}{path}", data=data, method=method,
                                     headers={"content-type": "application/json", "user-agent": "SprigCast",
                                              **({"authorization": f"Bearer {auth}"} if auth else {})})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # our own https address
        return json.loads(response.read() or b"{}")


def next_reset(month: str) -> str:
    """'Jan 1' for month '2026-12': when a monthly board starts again."""
    try:
        year, mon = (int(x) for x in month.split("-"))
    except ValueError:
        return ""
    year, mon = (year + 1, 1) if mon == 12 else (year, mon + 1)
    return date(year, mon, 1).strftime("%b 1")


def _rows(rows: list[tuple[str, int]]) -> list[list]:
    return [[str(name)[:25], int(value)] for name, value in rows if int(value) > 0][:BOARD_ROWS]


def boards(on: set[str], files: dict[str, dict], monthly: dict[str, bool]) -> dict[str, dict]:
    """This month's leaderboards from the plugins' own files, for the plugins that are on."""
    out: dict[str, dict] = {}

    def board(kind: str, rows: list[list], month: str) -> None:
        out[kind] = {"rows": rows, **({"resets": next_reset(month)} if monthly.get(kind, True) and month else {})}

    if "critter_catch" in on:
        data = files.get("critter_catch", {})
        keepers = sorted((k for k in (data.get("keepers") or {}).values() if int(k.get("month", 0)) > 0),
                         key=lambda k: (-int(k.get("month", 0)), k.get("at", 0)))
        board("critter_catch", _rows([(k.get("name", ""), k.get("month", 0)) for k in keepers]),
              str(data.get("month") or ""))
    if "fan_crown" in on:
        data = files.get("fan_crown", {})
        rows = sorted((data.get("board") or {}).values(), key=lambda r: (-r.get("points", 0), -r.get("captures", 0)))
        board("fan_crown", _rows([(r.get("name", ""), r.get("points", 0)) for r in rows]), str(data.get("month") or ""))
    if "roll_call" in on:
        data = files.get("roll_call", {})
        rows = sorted((data.get("rows") or {}).values(), key=lambda r: (-r.get("count", 0), r.get("first", 0)))
        board("roll_call", _rows([(r.get("name", ""), r.get("count", 0)) for r in rows]), str(data.get("month") or ""))
    if "first_five" in on:
        data = files.get("first_five", {})
        rows = sorted((data.get("rows") or {}).values(), key=lambda r: (-r.get("points", 0), -r.get("firsts", 0)))
        board("first_five", _rows([(r.get("name", ""), r.get("points", 0)) for r in rows]),
              str(data.get("month") or ""))
    return out


def wall(at: float | None, now_mono: float, now_wall: float) -> int | None:
    """A time.monotonic() moment as whole Unix seconds (viewers count down to it themselves)."""
    return None if at is None else int(round(now_wall + (at - now_mono)))


def punish_view(menu: list[list], now: dict | None, owed: list[dict], totals: dict[str, int],
                now_mono: float, now_wall: float) -> dict:
    """Streamer Punishments for viewers: what can be bought, the one in progress, what's owed, this month's totals."""
    out: dict[str, Any] = {"menu": [[str(n)[:45], int(c), str(k)] for n, c, k in menu][:20],
                           "owed": [[int(o.get("reps", 0)), str(o.get("name", ""))[:38], str(o.get("viewer", ""))[:25]]
                                    for o in owed][:10],
                           "month": [[str(n)[:38], int(r)] for n, r in totals.items() if int(r) > 0][:10]}
    if now:
        out["now"] = {"reps": int(now.get("reps", 0)), "name": str(now.get("name", ""))[:38],
                      "viewer": str(now.get("viewer", ""))[:25], "phase": str(now.get("phase", "")),
                      **({"at": wall(now.get("at"), now_mono, now_wall)} if now.get("phase") == "grace" else {})}
    return out


def stream_view(guard: dict, picks: list[str], pick_cost: int | None, now_mono: float, now_wall: float) -> dict:
    """Break & End Guard for viewers: when the next break comes (or the break ends), when the stream ends, the raid."""
    out: dict[str, Any] = {}
    for key in ("next_break", "break_until", "end_at"):
        at = wall(guard.get(key), now_mono, now_wall)
        if at is not None:
            out[key] = at
    if guard.get("step") not in (None, "", "stopped"):
        out["step"] = str(guard["step"])
    if guard.get("raid"):
        out["raid"] = str(guard["raid"])[:25]
    if pick_cost:
        out["pick_cost"] = int(pick_cost)
        out["picks"] = [str(p)[:25] for p in picks][:20]
    return out


def snapshot(on: set[str], files: dict[str, dict], monthly: dict[str, bool], live: dict | None = None) -> str:
    """What every viewer sees, as the JSON sent; trimmed to fit 4 KB. `live`: the "punish" and "stream" parts,
    made on the UI thread from the plugins' own state."""
    shown: dict[str, Any] = {"on": sorted(on & set(KINDS)), "boards": boards(on, files, monthly)}
    for key, kind in (("punish", "punishments"), ("stream", "break_guard")):
        if live and kind in on and live.get(key) is not None:
            shown[key] = live[key]
    text = json.dumps(shown, separators=(",", ":"))
    punish = shown.get("punish") or {}
    while len(text) > MAX_SNAPSHOT and any(punish.get(k) for k in ("menu", "owed", "month")):
        for k in ("month", "owed", "menu"):
            if punish.get(k):
                punish[k].pop()
        text = json.dumps(shown, separators=(",", ":"))
    while len(text) > MAX_SNAPSHOT and any(b["rows"] for b in shown["boards"].values()):
        for b in shown["boards"].values():
            if b["rows"]:
                b["rows"].pop()
        text = json.dumps(shown, separators=(",", ":"))
    return text


def twitch_journals(keepers: dict[str, dict]) -> dict[str, dict]:
    """Critter Catch keepers by Twitch user id (only Twitch viewers can open a Twitch extension)."""
    out = {}
    for key, row in keepers.items():
        platform, _, uid = key.partition(":")
        if platform == "twitch" and uid.isdigit():
            out[uid] = {"name": str(row.get("name", ""))[:40], "v": str(row.get("v", "")), "g": str(row.get("g", ""))}
    return out


class Link:
    def __init__(self):
        self.status = "not connected: get a code from the extension's setup page"
        self._auth: str | None = None
        self._last_snapshot = ""
        self._last_journals: dict[str, dict] = {}
        self._snapshot_at = 0.0
        self._picks_at = 0.0
        self._busy = threading.Lock()
        self.picks: list[dict] = []  # collected, for the plugin to apply (appended on a helper thread)

    def auth(self) -> str:
        if self._auth is None:
            try:
                from sprigcast.app.settings_dialog import read_secret

                self._auth = read_secret(SECRET)
            except Exception:  # noqa: BLE001 (no Qt in some tests)
                self._auth = ""
            if self._auth:
                self.status = "connected"
        return self._auth

    def pair(self, code: str) -> None:
        """Swaps the setup page's code for this channel's key (on a helper thread)."""
        from sprigcast.core import workers

        typed = "".join(ch for ch in str(code or "").upper() if ch.isalnum())
        if len(typed) != 6:
            self.status = "type the 6-letter code from the extension's setup page"
            return
        self.status = "connecting…"

        def go() -> None:
            try:
                answer = _post("/v1/pair/finish", "", {"code": typed})
                auth = f"{answer['channel']}.{answer['key']}"
            except Exception as exc:  # noqa: BLE001
                log.info("twitch extension: pairing didn't work (%s)", type(exc).__name__)
                self.status = "that code didn't work: get a new one and try again"
                return
            from sprigcast.app.settings_dialog import save_secret

            save_secret(SECRET, auth)
            self._auth, self._last_snapshot, self._last_journals = auth, "", {}
            self.status = "connected"
            log.info("twitch extension: connected")

        workers.run(go, name="extension-pair")

    def forget(self) -> None:
        from sprigcast.app.settings_dialog import save_secret

        save_secret(SECRET, "")
        self._auth = ""
        self.status = "not connected: get a code from the extension's setup page"

    def tick(self, on: set[str], monthly: dict[str, bool], now: float | None = None, live: dict | None = None) -> None:
        """On the UI thread every few seconds while live: sends what changed, collects picks."""
        auth = self.auth()
        if not auth:
            return
        now = time.monotonic() if now is None else now
        send_snapshot = now - self._snapshot_at >= SNAPSHOT_EVERY_S
        take_picks = "chat_walkers" in on and now - self._picks_at >= PICKS_EVERY_S
        if not (send_snapshot or take_picks):
            return
        if not self._busy.acquire(blocking=False):
            return  # the last round is still going: this one waits for the next tick
        if send_snapshot:
            self._snapshot_at = now
        if take_picks:
            self._picks_at = now
        from sprigcast.core import workers

        workers.run(lambda: self._round(auth, set(on), dict(monthly), send_snapshot, take_picks, live),
                    name="extension-link")

    def jobs(self, on: set[str], monthly: dict[str, bool], send_snapshot: bool, take_picks: bool,
             live: dict | None = None) -> list:
        """What this round sends: the plugins' files are read here, on the helper thread."""
        jobs: list = []
        if send_snapshot:
            files = {kind: community.load_json(community.data_file(name)) for kind, name in
                     (("critter_catch", "critter-catch.json"), ("fan_crown", "fan_crown.json"),
                      ("roll_call", "roll_call.json"), ("first_five", "first_five.json"))}
            text = snapshot(on, files, monthly, live)
            if text != self._last_snapshot:
                self._last_snapshot = text
                jobs.append(("/v1/snapshot", text.encode(), "POST"))
            if "critter_catch" in on:
                journals = twitch_journals(files["critter_catch"].get("keepers") or {})
                changed = {uid: row for uid, row in journals.items() if self._last_journals.get(uid) != row}
                if changed:
                    self._last_journals = journals
                    jobs.append(("/v1/journals", {"keepers": changed}, "POST"))
        if take_picks:
            jobs.append(("/v1/picks", None, "GET"))
        return jobs

    def _round(self, auth: str, on: set[str], monthly: dict[str, bool], send_snapshot: bool,
               take_picks: bool, live: dict | None = None) -> None:
        try:
            for path, body, method in self.jobs(on, monthly, send_snapshot, take_picks, live):
                answer = _post(path, auth, body, method)
                if path == "/v1/picks":
                    self.picks.extend(p for p in answer.get("picks") or [] if isinstance(p, dict))
            self.status = "connected"
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                self.status = "not connected: get a new code from the extension's setup page"
                self._auth = ""
            else:
                self.status = f"connected, but the helper answered {exc.code}"
            self._last_snapshot, self._last_journals = "", {}
        except Exception as exc:  # noqa: BLE001
            log.info("twitch extension: couldn't reach the helper (%s)", type(exc).__name__)
            self.status = "connected, but the helper couldn't be reached"
            self._last_snapshot, self._last_journals = "", {}
        finally:
            self._busy.release()


LINK = Link()
