"""The scripts' host in SprigCast (scripting/host.py) with the real helper process."""

import time

import pytest

pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.control.native import ApiError  # noqa: E402
from sprigcast.scripting.host import ScriptHost  # noqa: E402


class FakeNative:
    def __init__(self):
        self.ran = []

    def run(self, name, data):
        self.ran.append((name, data))
        if data.get("bloom") == "Nope":
            raise ApiError("not_found", "No bloom called 'Nope'.")
        return {"name": data.get("bloom"), "on_air": True}


class FakeControl:
    def __init__(self):
        self.native = FakeNative()
        self.listeners = []
        self.soons = 0

    def listen(self, fn):
        self.listeners.append(fn)

    def unlisten(self, fn):
        if fn in self.listeners:
            self.listeners.remove(fn)

    def soon(self):
        self.soons += 1


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("ScriptingHostTest")
    QSettings().clear()
    yield app
    QSettings().clear()


def _until(app, done, timeout=10.0):
    end = time.monotonic() + timeout
    while not done() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert done()


ROTATOR = '''"""Bloom Rotator: switches between blooms on a timer."""
import seed

seed.number("every", "Every", 30, low=1, high=3600, unit="seconds")

@seed.on("go")
def go(data):
    got = seed.do("bloom.show", bloom=data["bloom"])
    seed.note("Switched to", got["name"], got["onAir"])
'''


def test_nothing_runs_until_a_script_is_switched_on_and_it_stops_with_the_last_one(app, tmp_path):
    (tmp_path / "bloom_rotator.py").write_text(ROTATOR, encoding="utf-8")
    (tmp_path / "_notes.py").write_text("x = 1", encoding="utf-8")
    control = FakeControl()
    host = ScriptHost(tmp_path, control)
    try:
        assert [(e.id, e.title, e.state, e.on) for e in host.listed()] == [("bloom_rotator", "Bloom Rotator", "resting", False)]
        assert host.proc is None and not control.listeners  # no helper, no events worked out
        host.set_on("bloom_rotator", True)
        entry = host.entries["bloom_rotator"]
        _until(app, lambda: entry.fields)
        assert entry.about == "switches between blooms on a timer" and entry.fields[0]["key"] == "every"
        assert entry.values == {"every": 30} and entry.state == "growing" and len(control.listeners) == 1
        control.listeners[0]("go", {"bloom": "Gameplay"})
        _until(app, lambda: host.notes)
        assert control.native.ran == [("bloom.show", {"bloom": "Gameplay"})] and control.soons == 1
        assert host.notes[-1][1:] == ("Bloom Rotator", "Switched to Gameplay True")  # answers use the API's names
        proc = host.proc
        host.set_on("bloom_rotator", False)
        assert host.proc is None and not control.listeners and entry.state == "resting"
        proc.wait(5)
        again = ScriptHost(tmp_path, control)  # what was on is remembered; what was off stays off
        assert again.proc is None
        again.shutdown()
    finally:
        host.shutdown()


def test_a_refused_action_and_a_mistake_stop_only_that_script_with_the_reason(app, tmp_path):
    (tmp_path / "bloom_rotator.py").write_text(ROTATOR, encoding="utf-8")
    (tmp_path / "steady.py").write_text("import seed\n\n@seed.on('go')\ndef f(d):\n    seed.note('fine')\n", encoding="utf-8")
    control = FakeControl()
    host = ScriptHost(tmp_path, control)
    try:
        host.set_on("bloom_rotator", True)
        host.set_on("steady", True)
        _until(app, lambda: host.entries["bloom_rotator"].about)
        control.listeners[0]("go", {"bloom": "Nope"})
        bad = host.entries["bloom_rotator"]
        _until(app, lambda: bad.state == "wilted")
        assert bad.error == "Stopped at line 8: No bloom called 'Nope'."
        _until(app, lambda: any(n[1:] == ("Steady", "fine") for n in host.notes))
        assert host.entries["steady"].state == "growing" and host.proc is not None
        host.reload()  # after fixing the file: tried again
        assert bad.state == "growing" and bad.error == ""
    finally:
        host.shutdown()


def test_a_script_that_never_comes_back_is_left_out_when_the_helper_starts_again(app, tmp_path, monkeypatch):
    from sprigcast.scripting import host as host_module

    monkeypatch.setattr(host_module, "RESTART_MS", 50)
    (tmp_path / "stuck.py").write_text("import seed\n\n@seed.on('go')\ndef f(d):\n    while True:\n        pass\n", encoding="utf-8")
    (tmp_path / "steady.py").write_text("import seed\n\n@seed.on('go')\ndef f(d):\n    seed.note('fine')\n", encoding="utf-8")
    control = FakeControl()
    command = host_module.helper_command()
    command[3] = command[3].replace("serve()", "serve(hang_s=0.5)")
    host = ScriptHost(tmp_path, control, command=command)
    try:
        host.set_on("stuck", True)
        host.set_on("steady", True)
        _until(app, lambda: host.entries["steady"].state == "growing" and control.listeners)
        first = host.proc
        control.listeners[0]("go", {})
        stuck = host.entries["stuck"]
        _until(app, lambda: stuck.state == "wilted")
        assert "busy for over 0.5 seconds" in stuck.error
        _until(app, lambda: host.proc is not None and host.proc is not first and control.listeners)
        _until(app, lambda: host.entries["steady"].state == "growing")
        n = len(host.notes)
        control.listeners[0]("go", {})
        _until(app, lambda: len(host.notes) > n)
        assert host.notes[-1][1:] == ("Steady", "fine") and stuck.state == "wilted"
    finally:
        host.shutdown()


def test_the_server_hands_events_to_listeners_inside_sprigcast_with_no_app_connected(app):
    """ControlServer.listen: the Seeds' helper hears events with every door closed, and a listener that raises
    doesn't stop the others. The watch for changes runs only while someone listens."""
    from types import SimpleNamespace

    from sprigcast.app import control_server as cs

    looks, heard, watch = [], [], []
    server = cs.ControlServer.__new__(cs.ControlServer)
    server.sessions, server.local_listeners, server.ready = {}, [], True
    server._notify_queued, server._edited = False, False
    server.native = SimpleNamespace(changes=lambda full=True: looks.append(full) or [("bloom.shown", {"bloom": "Main"})])
    server.watch = SimpleNamespace(start=lambda: watch.append("start"), stop=lambda: watch.append("stop"))

    def broken(name, data):
        raise RuntimeError("no")

    server.notify()
    assert not looks  # nobody listens: nothing is worked out
    server.listen(broken)
    server.listen(lambda name, data: heard.append((name, data)))
    assert looks == [True] and watch == ["start", "start"]  # compared from now on
    server.notify()
    assert heard == [("bloom.shown", {"bloom": "Main"})]
    server.unlisten(broken)
    assert watch[-1] == "start"
    server.unlisten(server.local_listeners[0])
    assert watch[-1] == "stop" and not server.local_listeners
