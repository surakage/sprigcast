"""Android phones plugged in by USB reach SprigCast without the home network (user "All", 2026-12-10, phone link).

While the garden has a Phone leaf and Google's adb server is already running on this PC (Android Studio, scrcpy, or
SprigCast's own Android Screen leaf started it), each phone that allows USB debugging gets `adb reverse` for the
phone page's port and the Control API's port. The companion app then finds SprigCast at 127.0.0.1 on the phone,
over the cable: no Wi-Fi, no firewall, steady even when the router hands out new addresses.

Light by design: nothing starts adb (an adb server is a process of its own, and asking for one costs a second or
two); a look is a 0.2 s connect to adb's port 5037, every LOOK_S seconds, on a thread of its own, and `adb devices`
runs only while that port answers. SPRIGCAST_NO_PHONE_USB=1 turns it off.
"""
from __future__ import annotations

import logging
import os
import socket
import threading

log = logging.getLogger(__name__)

ADB_PORT = 5037  # where Google's adb server listens when it runs
LOOK_S = 5.0


def adb_server_up(timeout: float = 0.2) -> bool:
    """True when an adb server is listening on this PC (it is never started from here)."""
    try:
        socket.create_connection(("127.0.0.1", ADB_PORT), timeout=timeout).close()
        return True
    except OSError:
        return False


class UsbLink:
    """Keeps `adb reverse` set for the given ports on every ready phone, and says which phones have it."""

    def __init__(self, run=None, find_adb=None, server_up=adb_server_up, on_change=None) -> None:
        from sprigcast.sources import android_screen

        self._run = run or android_screen._run
        self._find_adb = find_adb or android_screen.find_adb
        self._server_up = server_up
        self.on_change = on_change  # (usb, model): the phone.usb event (any thread)
        self.ports: tuple[int, ...] = ()
        self.linked: dict[str, tuple[int, ...]] = {}  # phone serial -> ports reversed on it
        self._wake = threading.Event()
        self._stop = threading.Event()  # this loop's own: a loop started after a stop never sees an old one's
        self._thread: threading.Thread | None = None

    def use(self, ports) -> None:
        """Reverse these ports (the phone page's and the Control API's); an empty list stops."""
        ports = tuple(sorted({int(p) for p in ports if p}))
        if ports == self.ports and (self._thread is not None) == bool(ports):
            return
        self.ports = ports
        if not ports:
            self.stop()
            return
        if self._thread is None:
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._loop, args=(self._stop,), name="phone-usb", daemon=True)
            self._thread.start()
        self._wake.set()

    def stop(self, wait: bool = False) -> None:
        """Stops looking and lets the phones go. Off the window's thread (Dew build 13: a garden switch held the
        window 337 ms here, joining the look and running `adb reverse --remove`): `wait` only for tests and exit."""
        self._stop.set()
        self._wake.set()
        thread, self._thread = self._thread, None
        linked, self.linked = self.linked, {}

        def finish() -> None:
            if thread is not None and thread is not threading.current_thread():
                thread.join(timeout=3)
            self._let_go(linked)
        if wait:
            finish()
        else:
            # handed to a pool worker: Thread.start() waits until the new thread runs, and with the page helper
            # starting at the same time a garden switch still held the window 352 ms on it (Dew, build 16)
            from sprigcast.core import workers

            workers.run(finish, name="phone-usb-stop")

    def usb(self) -> bool:
        """A phone is linked by cable right now."""
        return bool(self.linked)

    def _loop(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.look()
            except Exception:  # noqa: BLE001 (a look that fails tries again next time)
                log.exception("phone by USB: look failed")
            if stop.is_set():
                return
            self._wake.wait(LOOK_S)
            self._wake.clear()

    def look(self) -> None:
        """One look: phones that came get the ports reversed, phones that went are forgotten."""
        if not self.ports or not self._server_up():
            if self.linked:
                log.info("phone by USB: adb stopped; %d phone(s) no longer linked by cable", len(self.linked))
                self._tell(False, "")
            self.linked = {}
            return
        adb = self._find_adb()
        if not adb:
            return
        from sprigcast.sources.android_screen import parse_devices

        ready = {d["serial"]: d.get("model", "") for d in parse_devices(self._run([adb, "devices", "-l"]))
                 if d["state"] == "device"}
        for serial in list(self.linked):
            if serial not in ready:
                del self.linked[serial]
                log.info("phone by USB: a phone was unplugged")
                self._tell(False, "")
        for serial, model in ready.items():
            if self.linked.get(serial) == self.ports:
                continue
            for port in self.ports:
                self._run([adb, "-s", serial, "reverse", f"tcp:{port}", f"tcp:{port}"])
            listed = self._run([adb, "-s", serial, "reverse", "--list"])
            if all(f"tcp:{port}" in listed for port in self.ports):
                self.linked[serial] = self.ports
                log.info("phone by USB: %s reaches SprigCast over the cable (ports %s)", model or "a phone",
                         ", ".join(map(str, self.ports)))
                self._tell(True, model)

    def _tell(self, usb: bool, model: str) -> None:
        if self.on_change is not None:
            try:
                self.on_change(usb, model)
            except Exception:  # noqa: BLE001 (the window is closing)
                pass

    def _let_go(self, linked: dict[str, tuple[int, ...]] | None = None) -> None:
        if linked is None:
            linked, self.linked = self.linked, {}
        if not linked or not self._server_up():
            return
        adb = self._find_adb()
        if not adb:
            return
        for serial, ports in linked.items():
            for port in ports:
                self._run([adb, "-s", serial, "reverse", "--remove", f"tcp:{port}"])


_link: UsbLink | None = None


def sync(ports) -> None:
    """Called when the garden's Phone leaves or the ports change: ports empty stops (and lets the phones go)."""
    global _link
    ports = [p for p in ports if p] if not os.environ.get("SPRIGCAST_NO_PHONE_USB") else []
    if not ports and _link is None:
        return
    if _link is None:
        _link = UsbLink(on_change=_tell_apps)
    _link.use(ports)


def _tell_apps(usb: bool, model: str) -> None:
    """phone.usb to the apps, through the phone server's event hook (queued to the window's thread)."""
    from sprigcast.app import phone_camera

    srv = getattr(phone_camera, "_server", None)
    if srv is not None:
        srv.tell("phone.usb", {"usb": usb, "model": model})


def usb() -> bool:
    return _link is not None and _link.usb()
