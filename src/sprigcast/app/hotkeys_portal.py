"""Global hotkeys on Linux under Wayland: the desktop's Global Shortcuts portal
(org.freedesktop.portal.GlobalShortcuts), so a hotkey reaches SprigCast while a game or another app has focus.

Wayland gives no app the keyboard of another, so SprigCast asks the desktop to bind its combos instead. The desktop
may show its own question the first time ("Allow SprigCast to use these shortcuts?") and may change a key the person
already uses elsewhere; what it bound is said once in the log. KDE Plasma (5.27 and later) and GNOME (48 and later)
have the portal. Where it's missing (GNOME 46 on Ubuntu 24.04, for one) the constructor raises and the hotkeys work
while SprigCast is focused, as before.

Binding waits for the person's answer, so it runs on a thread of its own, as do the presses after it. Until it's
bound (or if it never is) the same combos also work while SprigCast is focused (`also_window`); a bound combo is the
desktop's, so it doesn't reach the window twice.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
from typing import Callable

from sprigcast.app.hotkeys_x11 import keysym_name, split

log = logging.getLogger(__name__)

PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
SHORTCUTS = "org.freedesktop.portal.GlobalShortcuts"
REQUEST = "org.freedesktop.portal.Request"
REGISTRY = "org.freedesktop.host.portal.Registry"
ANSWER_SECONDS = 600  # how long the desktop's question may stay open
MODIFIERS = {"ctrl": "CTRL", "alt": "ALT", "shift": "SHIFT", "meta": "LOGO"}  # the XDG shortcuts spec's names


_found: bool | None = None  # whether this desktop has the portal: learned by the first Grabber or available()


def available(connect=None) -> bool:
    """Whether this desktop has the Global Shortcuts portal (asked once a run)."""
    global _found
    if _found is None:
        try:
            Grabber({}, connect=connect).stop()
        except Exception:  # noqa: BLE001 (no portal, no session bus)
            _found = False
    return bool(_found)


def trigger(combo: str) -> str | None:
    """Qt's "Ctrl+Alt+F5" in the XDG shortcuts spec's words ("CTRL+ALT+F5"), or None when it can't be said."""
    parts = split(combo)
    if parts is None:
        return None
    key = keysym_name(parts[1])
    if key is None:
        return None
    return "+".join([MODIFIERS[mod] for mod in parts[0]] + [key])


def shortcut_id(combo: str) -> str:
    """The same id for the same combo every run, so the desktop remembers what the person allowed."""
    return "sprigcast-" + re.sub(r"[^a-z0-9]+", "-", combo.lower()).strip("-")


class Grabber:
    """Binds `bindings` ({combo: (on_press, on_release or None)}) with the desktop until stop(). `names` gives each
    combo the words the desktop shows beside it (its action)."""

    also_window = True

    def __init__(self, bindings: dict[str, tuple[Callable[[], None], Callable[[], None] | None]],
                 names: dict[str, str] | None = None, connect=None):
        names = names or {}
        self._calls: dict[str, tuple[Callable[[], None], Callable[[], None] | None]] = {}
        self._shortcuts = []
        self.grabbed: list[str] = []
        for combo, calls in bindings.items():
            wanted = trigger(combo)
            if wanted is None:
                log.info("hotkey %r can't be given to the desktop; it works while SprigCast is focused", combo)
                continue
            sid = shortcut_id(combo)
            self._calls[sid] = calls
            self._shortcuts.append((sid, {"description": ("s", names.get(combo) or combo),
                                          "preferred_trigger": ("s", wanted)}))
            self.grabbed.append(combo)
        if connect is not None:
            self._conn = connect()
        else:
            from jeepney.io.blocking import open_dbus_connection

            self._conn = open_dbus_connection(bus="SESSION")
        try:  # a desktop app outside a sandbox says who it is first (newer portals); older ones don't know the call
            self._call("Register", "sa{sv}", ("sprigcast", {}), interface=REGISTRY)
        except Exception:  # noqa: BLE001
            pass
        global _found
        try:
            self.version = int(self._property("version"))
        except Exception as exc:
            _found = False
            self._conn.close()
            raise RuntimeError(f"the desktop has no global shortcuts portal ({exc})") from None
        _found = True
        self._session = ""
        self._down: set[str] = set()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="hotkeys-portal", daemon=True)
        if self._shortcuts:
            self._thread.start()

    # D-Bus plumbing (jeepney, as for the screen-share portal) ----------------------------------------------------

    def _property(self, name: str):
        from jeepney import DBusAddress, Properties
        from jeepney.wrappers import unwrap_msg

        msg = Properties(DBusAddress(PORTAL_PATH, bus_name=PORTAL, interface=SHORTCUTS)).get(name)
        return unwrap_msg(self._conn.send_and_get_reply(msg, timeout=3))[0][1]

    def _call(self, method: str, signature: str, body: tuple, interface: str = SHORTCUTS, path: str = PORTAL_PATH):
        from jeepney import DBusAddress, new_method_call
        from jeepney.wrappers import unwrap_msg

        address = DBusAddress(path, bus_name=PORTAL, interface=interface)
        return unwrap_msg(self._conn.send_and_get_reply(new_method_call(address, method, signature, body), timeout=10))

    def _request(self, method: str, signature: str, args: tuple, options: dict, wait: float = 30) -> dict:
        """A portal call answered later by its Request's Response: the results, or RuntimeError."""
        from jeepney import MatchRule, message_bus
        from jeepney.io.blocking import Proxy

        token = "sprigcast" + secrets.token_hex(6)
        sender = self._conn.unique_name.lstrip(":").replace(".", "_")
        path = f"{PORTAL_PATH}/request/{sender}/{token}"
        rule = MatchRule(type="signal", interface=REQUEST, member="Response", path=path)
        Proxy(message_bus, self._conn).AddMatch(rule)
        with self._conn.filter(rule) as queue:
            self._call(method, signature, (*args, {**options, "handle_token": ("s", token)}))
            waited = 0.0
            while True:
                if self._stop.is_set():
                    raise RuntimeError("stopped")
                try:
                    answer = self._conn.recv_until_filtered(queue, timeout=1.0)
                    break
                except TimeoutError:
                    waited += 1.0
                    if waited >= wait:
                        raise RuntimeError("the desktop didn't answer") from None
        code, results = answer.body
        if code != 0:
            raise RuntimeError("canceled" if code == 1 else "refused")
        return {key: value[1] for key, value in results.items()}

    # The thread: bind, then hand on each press and let-go ---------------------------------------------------------

    def _run(self) -> None:
        from jeepney import MatchRule, message_bus
        from jeepney.io.blocking import Proxy
        from jeepney.low_level import HeaderFields

        try:
            created = self._request("CreateSession", "a{sv}", (), {
                "session_handle_token": ("s", "sprigcast" + secrets.token_hex(6))})
            self._session = str(created.get("session_handle", ""))
            rule = MatchRule(type="signal", interface=SHORTCUTS, path=PORTAL_PATH)
            Proxy(message_bus, self._conn).AddMatch(rule)
            with self._conn.filter(rule) as queue:
                bound = self._request("BindShortcuts", "oa(sa{sv})sa{sv}", (self._session, self._shortcuts, ""), {},
                                      wait=ANSWER_SECONDS)
                given = {str(sid): str(props.get("trigger_description", ("s", ""))[1])
                         for sid, props in bound.get("shortcuts", [])}
                log.info("global hotkeys (the desktop's shortcuts portal, version %d): %d of %d bound%s", self.version,
                         len(given), len(self._shortcuts),
                         "".join(f"; {sid}: {words}" for sid, words in given.items() if words))
                while not self._stop.is_set():
                    try:
                        msg = self._conn.recv_until_filtered(queue, timeout=0.5)
                    except TimeoutError:
                        continue
                    member = msg.header.fields.get(HeaderFields.member)
                    session, sid = str(msg.body[0]), str(msg.body[1])
                    if session != self._session:
                        continue
                    self._handle(member, sid)
        except Exception as exc:  # noqa: BLE001 (turned down, the desktop went away, or stopped)
            if not self._stop.is_set():
                log.info("global hotkeys through the desktop stopped (%s); they work while SprigCast is focused", exc)

    def _handle(self, member: str, sid: str) -> None:
        calls = self._calls.get(sid)
        if calls is None:
            return
        if member == "Activated":
            if sid in self._down:
                return
            self._down.add(sid)
            calls[0]()
        elif member == "Deactivated":
            self._down.discard(sid)
            if calls[1] is not None:
                calls[1]()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2)
        try:
            if self._session:
                self._call("Close", "", (), interface="org.freedesktop.portal.Session", path=self._session)
        except Exception:  # noqa: BLE001 (the desktop already ended it)
            pass
        try:
            self._conn.close()
        except Exception:  # noqa: BLE001
            pass
