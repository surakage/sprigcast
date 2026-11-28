"""app.stats: CPU use is right for a client that asks once (it was always 0.0; sim PC, 2026-11-28), and the
no-graphics message names the system it is on."""
from types import SimpleNamespace

from sprigcast.app import control_server
from sprigcast.core import systems
from sprigcast.render import compositor


class _Process:
    def __init__(self):
        self.used = 0.0

    def cpu_times(self):
        return SimpleNamespace(user=self.used * 0.75, system=self.used * 0.25)

    def create_time(self):
        return 1000.0


def test_cpu_share_is_since_the_start_first_and_since_the_last_reading_after(monkeypatch):
    monkeypatch.setattr(control_server, "_cpu_before", None)
    process = _Process()
    process.used = 30.0
    assert control_server.cpu_share(process, now=1020.0) == 150.0  # 30 s of CPU in the 20 s since it started
    process.used = 32.0
    assert control_server.cpu_share(process, now=1024.0) == 50.0
    process.used = 32.05
    assert control_server.cpu_share(process, now=1024.05) == 50.0  # asked again at once: the same reading
    process.used = 40.0
    assert control_server.cpu_share(process, now=1028.0) == 200.0


def test_the_no_graphics_message_names_this_system(monkeypatch):
    monkeypatch.setattr(systems, "is_linux", lambda: True)
    text = compositor.graphics_message("", "")
    assert "Linux is running without a graphics driver" in text and "Windows" not in text
    monkeypatch.setattr(systems, "is_linux", lambda: False)
    monkeypatch.setattr(systems, "is_mac", lambda: False)
    assert "Windows is running without a graphics driver" in compositor.graphics_message("1.1.0", "GDI Generic")
