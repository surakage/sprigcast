"""app/phone_usb.py: a phone plugged in by cable reaches SprigCast through adb reverse, only while adb already runs."""
from sprigcast.app import phone_usb


class FakeAdb:
    def __init__(self):
        self.devices = "List of devices attached\nR5CX device usb:1 model:SM_S938U\nZY22 unauthorized usb:2\n"
        self.reversed: dict[str, set] = {}
        self.calls = []

    def run(self, args, timeout=5.0):
        self.calls.append(args[1:])
        if args[1:3] == ["devices", "-l"]:
            return self.devices
        serial, what = args[2], args[3]
        mine = self.reversed.setdefault(serial, set())
        if what == "reverse" and args[4] == "--list":
            return "".join(f"UsbFfs tcp:{p} tcp:{p}\n" for p in sorted(mine))
        if what == "reverse" and args[4] == "--remove":
            mine.discard(int(args[5].split(":")[1]))
        elif what == "reverse":
            mine.add(int(args[4].split(":")[1]))
        return ""


def test_a_ready_phone_gets_both_ports_once_and_lets_go_after():
    adb, up, told = FakeAdb(), [True], []
    link = phone_usb.UsbLink(run=adb.run, find_adb=lambda: "adb", server_up=lambda: up[0],
                             on_change=lambda usb, model: told.append((usb, model)))
    link.ports = (4455, 8443)
    link.look()
    assert adb.reversed == {"R5CX": {4455, 8443}} and link.usb()  # the unauthorized phone is left alone
    calls = len(adb.calls)
    link.look()
    assert len(adb.calls) == calls + 1  # already linked: only `adb devices` again
    adb.devices = "List of devices attached\n"
    link.look()
    assert not link.usb()  # unplugged
    adb.devices = "List of devices attached\nR5CX device usb:1 model:SM_S938U\n"
    link.look()
    link._let_go()
    assert adb.reversed["R5CX"] == set() and not link.usb()
    assert told == [(True, "SM S938U"), (False, ""), (True, "SM S938U")]  # phone.usb: once each change


def test_nothing_runs_adb_while_no_adb_server_is_up():
    adb = FakeAdb()
    link = phone_usb.UsbLink(run=adb.run, find_adb=lambda: "adb", server_up=lambda: False)
    link.ports = (4455,)
    link.look()
    assert adb.calls == [] and not link.usb()


def test_switched_off_by_env(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_PHONE_USB", "1")
    monkeypatch.setattr(phone_usb, "_link", None)
    phone_usb.sync([4455, 8443])
    assert phone_usb._link is None and not phone_usb.usb()


def test_the_adb_port_is_only_knocked_on():
    assert phone_usb.adb_server_up(timeout=0.05) in (True, False)


def test_stopping_lets_the_phones_go_off_the_callers_thread():
    """Dew build 13: a garden switch held the window 337 ms stopping the USB link."""
    import threading
    import time

    adb, slow = FakeAdb(), threading.Event()
    run = adb.run

    def slow_run(args):
        if "--remove" in args:
            slow.wait(2)
        return run(args)
    link = phone_usb.UsbLink(run=slow_run, find_adb=lambda: "adb", server_up=lambda: True)
    link.ports = (4455,)
    link.look()
    assert link.usb()
    t0 = time.monotonic()
    link.stop()
    assert time.monotonic() - t0 < 0.1 and not link.usb()
    slow.set()
    for _ in range(100):
        if adb.reversed["R5CX"] == set():
            break
        time.sleep(0.02)
    assert adb.reversed["R5CX"] == set()
