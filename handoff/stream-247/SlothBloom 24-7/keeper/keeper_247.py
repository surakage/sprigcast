"""SprigCast 24/7 keeper: keeps the 24/7 stream going with nobody watching.

Run it with SprigCast's own Python (nothing to install):
    Mac:     /Applications/SprigCast.app/Contents/MacOS/SprigCast --python keeper_247.py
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
It only uses SprigCast's Control API web links (Settings > Connections: Control on, "Allow web links" on, and a
password); it never changes the garden, and of your settings only Auto Mod (see "automod"). Free: Discord webhooks cost nothing.

The Discord webhook link is private (anyone with it can post in that channel). Put it in the system key store:
    Mac:     security add-generic-password -a sprigcast -s sprigcast-247-discord -w '<webhook link>'
    Windows/Linux: the keyring entry "sprigcast-247-discord" / "webhook", or "discord_webhook" in keeper-247.json.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import platform
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULTS = {
    "launcher": "",  # SprigCast's program; empty: this Python's own SprigCast (sys.executable)
    "check_s": 30,
    "restart_at": "05:00",  # local time for the daily stream restart (quiet hours)
    "restart_after_h": 20,  # only if it has been live this long (so a fresh stream isn't cut)
    "force_restart_h": 46,  # Twitch ends broadcasts at 48 h: restart before that whatever the time
    "summary_at": "09:00",  # local time for the daily Discord summary ("" = off)
    "go_live": True,  # go live whenever SprigCast is open but not live
    "force_past_doctor": True,  # nobody is there to answer Stream doctor's warnings: go live anyway, and say so
    "hung_after_s": 300,  # SprigCast running but not answering this long: close and reopen it
    "alert_every_s": 1800,  # the same alert at most this often
    "skipped_alert_pct": 5.0,  # frames skipped in a 5-minute window, % of frames sent
    "cpu_alert_pct": 90.0,  # SprigCast's CPU share, held for 5 minutes
    "discord_webhook": "",  # better in the key store (see above)
    "name": "SprigCast 24/7",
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
        if self.api_file is None:
            code = ("from PySide6.QtCore import QCoreApplication as Q; Q.setOrganizationName('Slothbloom'); "
                    "Q.setApplicationName('SprigCast'); from sprigcast.app.main import config_dir; "
                    "print(config_dir() / 'api.json')")
            try:
                out = subprocess.run([self.launcher, "--python", "-c", code], capture_output=True, text=True,
                                     timeout=120).stdout.strip().splitlines()
                self.api_file = Path(out[-1]) if out else None
                log("SprigCast's api.json:", self.api_file)
            except (OSError, subprocess.SubprocessError, IndexError) as exc:
                log("could not find SprigCast's settings folder:", exc)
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
        port, key = info.get("port", 4455), info.get("password", "")
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/{action}",
                                     data=json.dumps(body or {}).encode(),
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                answer = json.loads(r.read().decode())
        except urllib.error.HTTPError as exc:
            try:
                answer = json.loads(exc.read().decode())
            except ValueError:
                return False, {"code": str(exc.code), "message": exc.reason}
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return None, str(exc)
        return (True, answer.get("result", {})) if answer.get("ok") else (False, answer.get("error", {}))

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
        ok, res = self.call("stream.start", timeout=60)
        if ok is False and res.get("code") != "busy" and "doctor" in json.dumps(res).lower() \
                and self.cfg["force_past_doctor"]:
            warnings = str(res.get("doctor_warnings") or res.get("message") or "")
            warnings = warnings.replace("Not live: ", "").replace(" Send force: true to go ahead.", "").rstrip(". ")
            ok, res = self.call("stream.start", {"force": True}, timeout=60)
            self.alert("doctor", f"Stream doctor warned before going live ({why}): {warnings}. Went live anyway.")
        if ok:
            log("live:", why, [p.get("service") for p in res.get("places", [])])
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
        self.alert("summary", f"Daily summary: live {hours:.1f} h of the last day, {day.get('drops', 0)} drops, "
                   f"{day.get('reopens', 0)} reopens, {self.state.get('restarts', 0)} planned restarts so far. "
                   f"Top commands: {top or 'none yet'}. Auto Mod acted {acted} times since SprigCast opened.",
                   force=True)
        self.state["day"] = {}
        self.save()

    # ---- one check ---------------------------------------------------------------------------------------------
    def check(self) -> None:
        now = time.time()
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
            seconds = float(status.get("seconds") or 0)
            if seconds > self.cfg["force_restart_h"] * 3600:
                self.restart_stream("close to Twitch's 48-hour limit")
            elif self.due("restart_day", self.cfg["restart_at"]) and seconds > self.cfg["restart_after_h"] * 3600:
                self.restart_stream("daily restart")
            self.health(status)
        elif self.cfg["go_live"] and time.time() - self.opened_at > 45:  # let a fresh SprigCast warm up first
            self.go_live("SprigCast was open but not live")
        self.was_live = live
        if self.due("summary_day", self.cfg["summary_at"]):
            self.summary()
        self.save()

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
    log("keeper started; SprigCast:", keeper.launcher, "| Discord:", "on" if keeper.hook else "off")
    while True:
        try:
            keeper.check()
        except Exception as exc:  # keep going whatever happens
            log("check failed:", repr(exc))
        if "--once" in args:
            return
        time.sleep(keeper.cfg["check_s"])


if __name__ == "__main__":
    main()
