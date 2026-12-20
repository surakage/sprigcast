"""SprigCast 24/7 keeper: keeps the 24/7 stream going with nobody watching.

Run it with SprigCast's own Python (nothing to install):
    Mac:     /Applications/SprigCast.app/Contents/Resources/python/bin/python3.12 -B keeper_247.py
             (not "SprigCast --python": on the Mac that opens the whole app)
    Windows: "C:\\Program Files\\SprigCast\\SprigCast.exe" --python keeper_247.py
    Linux:   ./SprigCast --python keeper_247.py
Options: --config <keeper-247.json> (default: next to this script), --once (one check, then exit), --test-alert.

Every 30 seconds it:
  - opens SprigCast if it isn't running (and reopens it if it stops answering for 5 minutes),
  - goes live (stream.start) if SprigCast is open but not live,
  - restarts the stream once a day at a quiet time (Twitch ends any broadcast at 48 hours), and at 46 hours anyway,
  - sends you a Discord message when the stream drops, keeps reconnecting, SprigCast struggles, or Auto Mod acts,
  - sends a short daily summary (hours live, restarts, top commands),
  - turns on Auto Mod's 24/7 settings each time SprigCast opens (the "automod" setting; "" leaves Auto Mod alone).
It only uses SprigCast's password-protected control connection (Settings > Connections: Control on; web links can
stay off); in the garden it only shows and hides the two leaves in "turns", and of your settings only Auto Mod (see "automod"). Free: Discord webhooks cost nothing.

The Discord webhook link is private (anyone with it can post in that channel). Put it in the system key store:
    Mac:     security add-generic-password -a sprigcast -s sprigcast-247-discord -w '<webhook link>'
    Windows/Linux: the keyring entry "sprigcast-247-discord" / "webhook", or "discord_webhook" in keeper-247.json.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import platform
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent


# Mac copy: talks over SprigCast's password-protected control connection, so web links can stay off.
class Client:
    def __init__(self, info: dict, timeout: float = 60):
        self.n = 0
        self.sock = socket.create_connection(("127.0.0.1", info["port"]), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {info.get('path', '/sprigcast')} HTTP/1.1\r\nHost: 127.0.0.1:{info['port']}\r\n"
                           f"Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                           f"Sec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            c = self.sock.recv(1)
            if not c:
                raise ConnectionError("closed in handshake")
            head += c
        hello = self._recv()["hello"]
        msg = {"events": "none", "name": "24/7 keeper"}
        if hello.get("auth"):
            secret = base64.b64encode(hashlib.sha256((info["password"] + hello["auth"]["salt"]).encode()).digest())
            msg["auth"] = base64.b64encode(hashlib.sha256(secret + hello["auth"]["challenge"].encode()).digest()).decode()
        self._send(msg)
        self._recv()

    def _send(self, obj) -> None:
        data = json.dumps(obj).encode()
        mask, n = os.urandom(4), len(data)
        head = bytes([0x81, 0x80 | n]) if n < 126 else bytes([0x81, 0x80 | 126]) + struct.pack(">H", n)
        self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _exact(self, n: int) -> bytes:
        out = b""
        while len(out) < n:
            c = self.sock.recv(n - len(out))
            if not c:
                raise ConnectionError("closed")
            out += c
        return out

    def _recv(self):
        buf = b""
        while True:
            b1, b2 = self._exact(2)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exact(8))[0]
            payload = self._exact(n)
            if b1 & 0x0F == 8:
                raise ConnectionError("closed by SprigCast")
            if b1 & 0x0F in (0, 1):
                buf += payload
                if b1 & 0x80:
                    return json.loads(buf)

    def do(self, action: str, **fields):
        """(ok, result or error)."""
        self.n += 1
        rid = str(self.n)
        self._send({"id": rid, "do": action, **fields})
        while True:
            m = self._recv()
            if m.get("id") == rid:
                return (True, m.get("result")) if m.get("ok") else (False, m.get("error"))



DEFAULTS = {
    "launcher": "",  # SprigCast's program; empty: this Python's own SprigCast (sys.executable)
    "check_s": 30,
    "restart_at": "05:00",  # local time for the daily stream restart (quiet hours)
    "restart_after_h": 20,  # only if it has been live this long (so a fresh stream isn't cut)
    "force_restart_h": 46,  # Twitch ends broadcasts at 48 h: restart before that whatever the time
    "summary_at": "09:00",  # local time for the daily Discord summary ("" = off)
    # Mac copy: only ever goes live with exactly this open (see wrong_setup); empty means it never does.
    "garden": "",
    "path": "",
    "bloom": "",
    "test_only": True,  # refuse a Twitch place that isn't in Twitch's hidden test mode
    "places": ["twitch"],  # the services that must be switched on, each once, and nothing else (e.g. twitch, youtube)
    # YouTube keeps a live stream's recording only when it's under 12 hours ("If your stream exceeds 12 hours, it
    # may not be captured at all", YouTube Help: Archive live streams). So the YouTube place alone is stopped and
    # started again at this age, which the other places never notice. 0 = never.
    "youtube_restart_h": 11.75,
    "go_live": True,  # go live whenever SprigCast is open but not live
    "force_past_doctor": False,  # True: go live past Stream doctor's warnings (and say so); False: wait and alert
    "hung_after_s": 300,  # SprigCast running but not answering this long: close and reopen it
    "alert_every_s": 1800,  # the same alert at most this often
    "skipped_alert_pct": 5.0,  # frames skipped in a 5-minute window, % of frames sent
    "cpu_alert_pct": 90.0,  # SprigCast's CPU share, held for 5 minutes
    "discord_webhook": "",  # better in the key store (see above)
    "name": "SprigCast 24/7",
    # Word Bloom and the slides share one spot: the game for game_min minutes, then the slides for slides_min.
    "turns": {"on": False, "game": "word-bloom-1", "slides": "slideshow-1", "game_min": 10, "slides_min": 5},
    # Auto Mod for a stream nobody is watching (merged into SprigCast's own Auto Mod each time it opens; "" = leave
    # Auto Mod as it is). Spam bots are banned at once; other matches are deleted and the sender timed out 5 minutes.
    "automod": {"on": True, "act": True, "action": "timeout", "timeout_s": 300, "bot_ban": True,
                "warning": "Please keep chat friendly. This stream is unattended, so Auto Mod keeps it tidy.",
                "rules": {"bot": True, "sales": True, "word": True, "site": True, "first_link": True,
                          "links": True, "repeat": True, "letters": True, "caps": False, "long": False}},
}
STATE_FILE = HERE / "keeper-247-state.json"
LOG_FILE = HERE / "keeper-247.log"


def log(*words) -> None:
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} " + " ".join(str(w) for w in words)
    print(line, flush=True)
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 2_000_000:  # keep the log small
            LOG_FILE.replace(LOG_FILE.with_suffix(".old.log"))
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_config(path: Path) -> dict:
    cfg = dict(DEFAULTS)
    if path.is_file():
        cfg.update(json.loads(path.read_text("utf-8-sig")))
    for key, default in DEFAULTS.items():  # "false" typed as words still means false
        if isinstance(default, bool) and isinstance(cfg.get(key), str):
            cfg[key] = cfg[key].strip().lower() in ("1", "true", "yes", "on")
    return cfg


def webhook(cfg: dict) -> str:
    if cfg.get("discord_webhook"):
        return cfg["discord_webhook"]
    if platform.system() == "Darwin":
        try:
            return subprocess.run(["security", "find-generic-password", "-a", "sprigcast", "-s",
                                   "sprigcast-247-discord", "-w"], capture_output=True, text=True,
                                  timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    try:
        import keyring

        return keyring.get_password("sprigcast-247-discord", "webhook") or ""
    except Exception:
        return ""


def default_launcher() -> str:
    """SprigCast's own program, worked out from the Python running this script (SprigCast --python)."""
    if platform.system() == "Darwin":
        return "/Applications/SprigCast.app/Contents/MacOS/SprigCast"
    py = Path(sys.executable)
    for there in (py.parent.parent.parent / "SprigCast", py.parent / "SprigCast.exe", py.parent.parent / "SprigCast.exe"):
        if there.is_file():
            return str(there)
    return "SprigCast"


class Keeper:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.launcher = cfg["launcher"] or default_launcher()
        self.hook = webhook(cfg)
        self.state = self._load_state()
        self.api_file: Path | None = None
        self.silent_since: float | None = None  # SprigCast running but not answering since
        self.window: list[tuple[float, int, int, float]] = []  # (time, frames, skipped, cpu) for the 5-min checks
        self.was_live = None
        self.reconnect_since: float | None = None
        self.opened_at = 0.0
        self.last_places: list[dict] = []
        self.automod_set = False  # once each time SprigCast opens

    # ---- state kept across keeper restarts ----------------------------------------------------------------------
    def _load_state(self) -> dict:
        try:
            return json.loads(STATE_FILE.read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    def save(self) -> None:
        try:
            STATE_FILE.write_text(json.dumps(self.state, indent=1), "utf-8")
        except OSError as exc:
            log("could not save state:", exc)

    # ---- talking to you ----------------------------------------------------------------------------------------
    def alert(self, kind: str, text: str, force: bool = False) -> None:
        log("ALERT", kind, text)
        sent = self.state.setdefault("alerts", {})
        now = time.time()
        if not force and now - sent.get(kind, 0) < self.cfg["alert_every_s"]:
            return
        sent[kind] = now
        self.save()
        if not self.hook:
            return
        body = json.dumps({"username": self.cfg["name"], "content": text[:1900],
                           "allowed_mentions": {"parse": []}}).encode()
        req = urllib.request.Request(self.hook, data=body, headers={"Content-Type": "application/json",
                                                                     "User-Agent": "SprigCast-247-keeper"})
        try:
            urllib.request.urlopen(req, timeout=15).close()
        except (urllib.error.URLError, OSError) as exc:
            log("Discord message failed:", exc)

    # ---- SprigCast ---------------------------------------------------------------------------------------------
    def find_api_file(self) -> Path | None:
        if self.api_file is None:  # SprigCast's settings folder (Qt's AppConfigLocation, org Slothbloom)
            system = platform.system()
            if system == "Darwin":  # asking SprigCast's Python opened the whole app on the Mac (Maple)
                self.api_file = Path.home() / "Library/Preferences/Slothbloom/SprigCast/api.json"
            elif system == "Windows":
                self.api_file = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "Slothbloom/SprigCast/api.json"
            else:
                self.api_file = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "Slothbloom/SprigCast/api.json"
            log("SprigCast's api.json:", self.api_file)
        return self.api_file

    def call(self, action: str, body: dict | None = None, timeout: float = 20):
        """(ok, result or error) from SprigCast; (None, why) when it can't be reached."""
        path = self.find_api_file()
        try:
            info = json.loads(path.read_text("utf-8-sig")) if path else None
        except (OSError, ValueError):
            info = None
        if not info:
            return None, "no api.json (SprigCast closed, or Control is off)"
        client = None
        try:
            client = Client(info, timeout=timeout)
            return client.do(action, **(body or {}))
        except (OSError, ValueError, KeyError) as exc:
            return None, str(exc) or type(exc).__name__
        finally:
            if client is not None:
                client.sock.close()

    def wrong_setup(self) -> str:
        """Why this isn't the 24/7 setup ("" when it is). Anything that can't be read counts as wrong."""
        want = self.cfg
        if not (want["garden"] and want["path"] and want["bloom"]):
            return "the settings don't name a garden, path and bloom"
        ok, res = self.call("gardens.list")
        if not ok or res.get("garden") != want["garden"]:
            return f"the open garden isn't {want['garden']}"
        ok, res = self.call("paths.list")
        if not ok or res.get("path") != want["path"]:
            return f"the path in use isn't {want['path']}"
        ok, res = self.call("bloom.current")
        if not ok or ((res.get("onAir") or {}).get("horizontal") or {}).get("name") != want["bloom"]:
            return f"the bloom on air isn't {want['bloom']}"
        ok, res = self.call("sources.list")
        if not ok:
            return "its leaves couldn't be read"
        if any(s.get("kind") in ("audio_input", "audio_output", "camera", "display_capture", "window_capture")
               for s in res["sources"]):
            return "the garden has a mic, camera, screen or desktop sound in it"
        ok, res = self.call("places.list")
        on = [p for p in res["places"] if p.get("on")] if ok else []
        wanted = sorted(str(w).strip().lower() for w in (want.get("places") or ["twitch"]))
        if sorted(str(p.get("service") or "").lower() for p in on) != wanted:
            return "the places switched on aren't exactly " + ", ".join(wanted)
        if want["test_only"] and any(p.get("service") == "twitch" and p.get("bandwidth_test") is not True for p in on):
            return "Twitch isn't in hidden test mode"
        return ""

    @staticmethod
    def app_pids() -> list[int]:
        """SprigCast's own processes, never this keeper's (it runs as "SprigCast --python ...")."""
        mine = {os.getpid(), os.getppid()}
        found: set[int] = set()
        try:
            if platform.system() == "Windows":
                out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SprigCast.exe", "/FO", "CSV", "/NH"],
                                     capture_output=True, text=True, timeout=15).stdout
                found = {int(line.split('","')[1]) for line in out.splitlines() if line.startswith('"SprigCast')}
            else:
                for how in (["pgrep", "-f", "sprigcast.app.main"], ["pgrep", "-x", "SprigCast"]):
                    found |= {int(p) for p in subprocess.run(how, capture_output=True, text=True,
                                                             timeout=15).stdout.split()}
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            return []
        return sorted(found - mine)

    def running(self) -> bool:
        return bool(self.app_pids())

    def open_app(self) -> None:
        log("opening SprigCast")
        self.opened_at = time.time()
        self.automod_set = False
        if platform.system() == "Darwin" and ".app/" in self.launcher:
            subprocess.Popen(["open", self.launcher.split(".app/")[0] + ".app"])
        else:
            subprocess.Popen([self.launcher], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)

    def close_app(self) -> None:
        log("closing SprigCast (not answering)")
        import signal

        for sig in (signal.SIGTERM, getattr(signal, "SIGKILL", signal.SIGTERM)):
            for pid in self.app_pids():
                try:
                    os.kill(pid, sig)
                except OSError as exc:
                    log("could not close", pid, exc)
            time.sleep(15)

    def go_live(self, why: str) -> None:
        wrong = self.wrong_setup()
        if wrong:
            self.alert("setup", f"Not going live: {wrong}.")
            return
        ok, res = self.call("stream.start", timeout=60)
        if ok is False and res.get("code") != "busy" and "doctor" in json.dumps(res).lower() \
                and self.cfg["force_past_doctor"]:
            warnings = str(res.get("doctor_warnings") or res.get("message") or "")
            warnings = warnings.replace("Not live: ", "").replace(" Send force: true to go ahead.", "").rstrip(". ")
            ok, res = self.call("stream.start", {"force": True}, timeout=60)
            self.alert("doctor", f"Stream doctor warned before going live ({why}): {warnings}. Went live anyway.")
        if ok:
            log("live:", why, [p.get("service") for p in res.get("places", [])])
            self.state["reconnects"] = {}
            self.state["places_on"] = {}
            self.state["frames"], self.state["stuck_since"] = {}, {}
            self.state["went_live"] = self.state.get("went_live", 0) + 1
            self.save()
        elif ok is False and res.get("code") != "busy":
            self.alert("golive", f"Couldn't go live ({why}): {res.get('message') or res}")

    # ---- the daily times ---------------------------------------------------------------------------------------
    def due(self, key: str, at: str) -> bool:
        """True once a day, at or after the local time `at` (HH:MM)."""
        if not at:
            return False
        now = dt.datetime.now()
        hh, mm = (int(x) for x in at.split(":"))
        if now < now.replace(hour=hh, minute=mm, second=0, microsecond=0):
            return False
        if self.state.get(key) == now.date().isoformat():
            return False
        self.state[key] = now.date().isoformat()
        self.save()
        return True

    def restart_stream(self, why: str) -> None:
        wrong = self.wrong_setup()
        if wrong:  # someone is streaming something else: never cut it off
            log("no restart:", wrong)
            return
        log("restarting the stream:", why)
        self.call("stream.stop")
        for _ in range(30):
            time.sleep(2)
            ok, res = self.call("stream.status")
            if ok and not res.get("on"):
                break
        time.sleep(10)
        self.go_live(why)
        self.state["restarts"] = self.state.get("restarts", 0) + 1
        self.save()

    def summary(self) -> None:
        day = self.state.get("day", {})
        hours = day.get("live_s", 0) / 3600
        ok, stats = self.call("chatbot.stats")
        top = ""
        if ok:
            used = sorted(((n, v.get("used", 0)) for n, v in (stats.get("commands") or {}).items()),
                          key=lambda x: -x[1])[:5]
            top = ", ".join(f"!{n} {u}" for n, u in used if u)
        ok, mod = self.call("automod.get")
        acted = (mod.get("done") or {}).get("acted", 0) if ok else "?"
        each = "; ".join(f"{name}: live {v.get('live_s', 0) / 3600:.1f} h, {v.get('blips', 0)} short dropouts fixed, "
                         f"{v.get('drops', 0)} stops restarted" + (f", {v['restarts']} fresh-recording restarts"
                                                                   if v.get("restarts") else "")
                         for name, v in (day.get("places") or {}).items())
        self.alert("summary", f"Daily summary: live {hours:.1f} h of the last day, {day.get('drops', 0)} whole-stream "
                   f"drops, {day.get('reopens', 0)} reopens, {self.state.get('restarts', 0)} planned restarts so far. "
                   f"{each or 'No places live.'}. Top commands: {top or 'none yet'}. Auto Mod acted {acted} times "
                   "since SprigCast opened.", force=True)
        self.state["day"] = {}
        self.save()

    # ---- one check ---------------------------------------------------------------------------------------------
    def rebooted(self) -> None:
        """Once at start: if the computer restarted since the last check while live, say so (with FileVault on, the
        Mac waits for a login first, and nothing can run before it)."""
        try:
            import psutil

            boot = psutil.boot_time()
        except Exception:
            return
        last, live = self.state.get("last_check", 0), self.state.get("last_live", False)
        if last and boot > last and live:
            down = (time.time() - last) / 60
            self.alert("reboot", f"The computer restarted at {dt.datetime.fromtimestamp(boot):%H:%M} and the stream "
                       f"was down about {down:.0f} min. Going live again.", force=True)

    def check(self) -> None:
        now = time.time()
        self.state["last_check"] = now
        day = self.state.setdefault("day", {})
        ok, status = self.call("stream.status")
        if ok is None:  # not answering
            if not self.running():
                if now - self.opened_at > 120:
                    if self.was_live:
                        self.alert("closed", "SprigCast closed while live. Opening it again and going live.")
                    if self.was_live is not None:
                        day["reopens"] = day.get("reopens", 0) + 1
                    self.open_app()
                    self.was_live = False  # the reopen already said so: no "ended by itself" as well
                self.silent_since = None
            else:
                self.silent_since = self.silent_since or now
                if now - self.silent_since > self.cfg["hung_after_s"] and now - self.opened_at > 180:
                    self.alert("hung", f"SprigCast stopped answering for {self.cfg['hung_after_s'] / 60:g} min. "
                               "Closing and reopening it.")
                    self.close_app()
                    day["reopens"] = day.get("reopens", 0) + 1
                    self.open_app()
                    self.was_live = False  # the reopen already said so
                    self.silent_since = None
            self.save()
            return
        self.silent_since = None
        if ok and not self.automod_set and self.cfg.get("automod"):
            done, res = self.call("automod.set", {"settings": self.cfg["automod"]})
            self.automod_set = bool(done)
            log("Auto Mod set for 24/7:" if done else "Auto Mod settings refused:", res if not done else "ok")
        if ok is False:
            log("stream.status refused:", status)
            return
        live = bool(status.get("on"))
        if self.was_live and not live:
            day["drops"] = day.get("drops", 0) + 1
            self.alert("drop", "The stream ended by itself. Going live again.")
        if live:
            day["live_s"] = day.get("live_s", 0) + self.cfg["check_s"]
            if status.get("reconnecting"):
                self.reconnect_since = self.reconnect_since or now
                if now - self.reconnect_since > 120:
                    self.alert("reconnect", "The stream has been reconnecting for over 2 minutes (internet or "
                               "Twitch trouble).")
            else:
                self.reconnect_since = None
            self.last_places = status.get("places") or []
            self.reconnects(status)
            seconds = float(status.get("seconds") or 0)
            if seconds > self.cfg["force_restart_h"] * 3600:
                self.restart_stream("close to Twitch's 48-hour limit")
            elif self.due("restart_day", self.cfg["restart_at"]) and seconds > self.cfg["restart_after_h"] * 3600:
                self.restart_stream("daily restart")
            self.health(status)
            self.take_turns()
        elif self.cfg["go_live"] and time.time() - self.opened_at > 45:  # let a fresh SprigCast warm up first
            self.go_live("SprigCast was open but not live")
        self.was_live = live
        self.state["last_live"] = live
        if self.due("summary_day", self.cfg["summary_at"]):
            self.summary()
        self.save()

    def take_turns(self) -> None:
        """Show Word Bloom or the slides by the clock, and put it right if SprigCast was reopened in between. A level
        being played ends first (pausing it would lose its scores), so the slides can come up to 3 minutes late."""
        t = self.cfg.get("turns") or {}
        if not t.get("on") or self.wrong_setup():
            return
        game_turn = (time.time() / 60) % (t["game_min"] + t["slides_min"]) < t["game_min"]
        shown = {}
        for key in ("game", "slides"):
            ok, res = self.call("item.status", {"item": t[key], "bloom": self.cfg["bloom"]})
            if not ok:
                log("turns: couldn't read", t[key], res)
                return
            shown[key] = res["visible"]
        ok, game = self.call("wordbloom.get")
        if not ok:
            log("turns: Word Bloom didn't answer:", game)
            return
        if shown == {"game": game_turn, "slides": not game_turn} and (game["state"] == "paused") != game_turn:
            return
        if not game_turn and game["state"] == "playing" and shown["game"]:
            left = game.get("secondsLeft") or 0
            if left > self.cfg["check_s"] + 5:
                return  # the level ends first; look again at the next check
            end = time.time() + left + 5
            while game["state"] == "playing" and time.time() < end:  # chat may finish it early
                time.sleep(1)
                ok, game = self.call("wordbloom.get")
                if not ok:
                    return
            time.sleep(3)  # its result shows for a moment
        show, hide = ("game", "slides") if game_turn else ("slides", "game")
        steps = [("item.show", {"item": t[show], "bloom": self.cfg["bloom"]}),
                 ("item.hide", {"item": t[hide], "bloom": self.cfg["bloom"]}),
                 ("wordbloom.resume" if game_turn else "wordbloom.pause", {})]
        for action, body in steps:
            ok, res = self.call(action, body)
            if not ok:
                log("turns:", action, "failed:", res)
                return
        log("turns: now showing", "Word Bloom" if game_turn else "the slides")

    def place_day(self, place: dict) -> dict:
        """Today's numbers for one place (by service name, so the summary reads "Twitch", "YouTube")."""
        name = str(place.get("name") or place.get("service") or place.get("id"))
        return self.state.setdefault("day", {}).setdefault("places", {}).setdefault(name, {})

    def reconnects(self, status: dict) -> None:
        """Each place on its own. A drop SprigCast fixed between two checks (a 3 s dropout) only shows as that place's
        reconnect count going up; a place that stopped while the stream goes on is started again."""
        seen = self.state.setdefault("reconnects", {})
        was_on = self.state.setdefault("places_on", {})
        for place in status.get("places") or []:
            key, count = str(place.get("id")), int(place.get("reconnects") or 0)
            name = place.get("name") or place.get("service") or key
            mine = self.place_day(place)
            if place.get("on"):
                mine["live_s"] = mine.get("live_s", 0) + self.cfg["check_s"]
            before = seen.get(key)
            seen[key] = count
            # Sending means: SprigCast calls it "live" (not connecting/reconnecting) AND its frame count went up since
            # the last check. A place stuck retrying (Maple, RTMPS stall) keeps "on" but sends nothing.
            # (At least 10 a second: each failed RTMPS try on the Mac still got 4 to 8 frames out, 2026-12-20.)
            frames = int(place.get("frames") or 0)
            last_frames = self.state.setdefault("frames", {}).get(key)
            self.state["frames"][key] = frames
            sending = bool(place.get("on")) and place.get("state", "live") == "live" and not place.get("reconnecting") \
                and (last_frames is None or frames - last_frames >= 10 * self.cfg["check_s"])
            stuck = self.state.setdefault("stuck_since", {})
            if place.get("on") and not sending:
                stuck.setdefault(key, time.time())
                gone = time.time() - stuck[key]
                if gone >= 60:
                    self.alert(f"stuck:{key}", f"{name} isn't sending: SprigCast has been retrying it for "
                               f"{gone / 60:.0f} min ({place.get('state') or 'reconnecting'}). Viewers there see nothing.")
            elif key in stuck:
                gone = time.time() - stuck.pop(key)
                if gone >= 60:
                    self.alert(f"back:{key}", f"{name} is sending again after {gone / 60:.0f} min.", force=True)
            if before is not None and count > before:
                mine["blips"] = mine.get("blips", 0) + count - before
                if sending and key not in stuck:  # only a dropout it got over: a stuck place is said above
                    self.alert(f"blip:{key}", f"{name} dropped and SprigCast reconnected by itself ({count - before} "
                               f"time{'s' if count - before > 1 else ''}; {count} this stream). Sending again.")
            wanted = str(place.get("service") or "").lower() in [str(w).lower() for w in self.cfg.get("places") or []]
            if was_on.get(key) and not place.get("on") and wanted:
                mine["drops"] = mine.get("drops", 0) + 1
                ok, res = self.call("place.start", {"place": key}, timeout=60)
                self.alert(f"drop:{key}", f"{name} stopped while the rest of the stream went on. "
                           + ("Started it again." if ok else f"Couldn't start it again: {res}"))
                if ok:
                    seen[key] = 0
            was_on[key] = bool(place.get("on"))
            limit = float(self.cfg.get("youtube_restart_h") or 0)
            if place.get("on") and place.get("service") in ("youtube", "custom") and limit \
                    and float(place.get("seconds") or 0) > limit * 3600:
                self.restart_place(place, "YouTube only keeps recordings of streams under 12 hours")

    def restart_place(self, place: dict, why: str) -> None:
        key, name = str(place.get("id")), place.get("name") or place.get("service")
        others = [p for p in self.last_places if p.get("on") and str(p.get("id")) != key]
        if not others:  # the only place: a whole-stream restart does the same
            self.restart_stream(why)
            return
        log(f"restarting {name} alone:", why)
        self.call("place.stop", {"place": key})
        time.sleep(10)
        ok, res = self.call("place.start", {"place": key}, timeout=60)
        mine = self.place_day(place)
        mine["restarts"] = mine.get("restarts", 0) + 1
        self.state.setdefault("reconnects", {})[key] = 0
        if not ok:
            self.alert(f"restart:{key}", f"Restarted {name} for a fresh recording, but it didn't start again: {res}")

    def health(self, status: dict) -> None:
        now = time.time()
        ok, stats = self.call("app.stats")
        cpu = float(stats.get("cpuUsage") or 0) if ok else 0.0
        self.window.append((now, int(status.get("frames") or 0), int(status.get("skipped") or 0), cpu))
        self.window = [w for w in self.window if now - w[0] <= 300]
        first, last = self.window[0], self.window[-1]
        if last[0] - first[0] >= 280:
            frames, skipped = last[1] - first[1], last[2] - first[2]
            if frames > 0 and skipped * 100 / frames > self.cfg["skipped_alert_pct"]:
                self.alert("skipped", f"The stream skipped {skipped * 100 / frames:.0f}% of its frames over the last "
                           "5 minutes; viewers may see stutter.")
            if min(w[3] for w in self.window) > self.cfg["cpu_alert_pct"]:
                self.alert("cpu", f"SprigCast has used over {self.cfg['cpu_alert_pct']:.0f}% CPU for 5 minutes.")
        ok, mod = self.call("automod.get")
        if ok:
            acted = int((mod.get("done") or {}).get("acted", 0))
            before = self.state.get("automod_acted")
            if before is not None and acted > before:
                self.alert("automod", f"Auto Mod acted on {acted - before} chat line(s) on the 24/7 stream.")
            self.state["automod_acted"] = acted


def main() -> None:
    args = sys.argv[1:]
    cfg_path = Path(args[args.index("--config") + 1]) if "--config" in args else HERE / "keeper-247.json"
    keeper = Keeper(load_config(cfg_path))
    if "--test-alert" in args:
        keeper.alert("test", "Test message from the SprigCast 24/7 keeper.", force=True)
        print("sent" if keeper.hook else "no Discord webhook set")
        return
    keeper.rebooted()
    log("guards: garden", repr(keeper.cfg["garden"]), "path", repr(keeper.cfg["path"]), "bloom",
        repr(keeper.cfg["bloom"]), "| places:", keeper.cfg["places"], "| Twitch hidden test mode only:", keeper.cfg["test_only"])
    log("keeper started; SprigCast:", keeper.launcher, "| Discord:", "on" if keeper.hook else "off")
    while True:
        try:
            fresh = load_config(cfg_path)  # edits to keeper-247.json apply at the next check, no restart
            if fresh != keeper.cfg:
                log("settings changed:", {k: v for k, v in fresh.items() if keeper.cfg.get(k) != v
                                          and "webhook" not in k})
                keeper.cfg = fresh
            keeper.check()
        except Exception as exc:  # keep going whatever happens
            log("check failed:", repr(exc))
        if "--once" in args:
            return
        time.sleep(keeper.cfg["check_s"])


if __name__ == "__main__":
    main()
