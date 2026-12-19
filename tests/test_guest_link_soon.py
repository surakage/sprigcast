"""Dew, build 16: opening Guest Link held the window 491 ms on the call that makes the link. start_guest_link_soon
asks for it on a worker; the leaf is added and done() runs back on the window's thread."""

import threading
import time


def _wait(got, seconds=5.0):
    from PySide6.QtWidgets import QApplication

    end = time.monotonic() + seconds
    while not got and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def test_a_guest_link_is_made_off_the_window_thread(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import guest
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("GuestLinkSoonTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    window_thread = threading.current_thread()
    asked_on = []

    def new_link(*a, **k):
        asked_on.append(threading.current_thread())
        return guest.Session(room="room12345", key="k", guest_url="https://g/x", host_url="https://h/x", ask=True)

    monkeypatch.setattr(guest, "new_link", new_link)
    col = SceneCollection(canvases=[Canvas(id="h", width=1280, height=720)],
                          scenes=[Scene(id="s", name="Sprig", canvas="h", kind="part")])
    w = MainWindow(col, tmp_path / "s.json")
    try:
        w.selected_scene_id = "s"
        got = []
        w.start_guest_link_soon(lambda made: got.append((made, threading.current_thread())))
        _wait(got)
        session, on = got[0]
        assert asked_on and asked_on[0] is not window_thread and on is window_thread
        assert isinstance(session, guest.Session) and w._guest_session is session
        assert any(guest.is_guest(c) and c.settings.get("guest") == "room12345" for c in col.sources)
        again = []
        w.start_guest_link_soon(again.append)  # one link at a time: the open one
        assert again == [session] and len(asked_on) == 1

        w._guest_session = None
        monkeypatch.setattr(guest, "new_link", lambda *a, **k: (_ for _ in ()).throw(guest.GuestError("no net")))
        failed = []
        w.start_guest_link_soon(failed.append)
        _wait(failed)
        assert isinstance(failed[0], guest.GuestError) and str(failed[0]) == "no net"
    finally:
        w._guest_session = None
        w.close()
