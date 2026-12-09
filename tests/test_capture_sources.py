"""Screen capture sources: how a Mac screen is captured at the size it is shown."""


def test_a_mac_screen_shown_small_is_captured_small_and_keeps_its_size(monkeypatch):
    """A Retina screen shown at half size is captured at half (28 MB a picture took 86 ms to wake in a transition,
    2018 MacBook Pro, row 215); the leaf keeps the screen's own size so its place doesn't change."""
    from sprigcast.sources import capture, mac_screen

    assert capture.mac_shrunk((3360, 2100), 1.0) == (0, 1.0)
    assert capture.mac_shrunk((3360, 2100), 0.5) == (1050, 2.0)
    assert capture.mac_shrunk((3360, 2100), 0.25) == (525, 4.0)
    assert capture.mac_shrunk((3360, 2100), 0.5, own_most=720) == (720, 1.0)  # smaller by hand: its own size
    assert capture.mac_shrunk((0, 0), 0.5) == (0, 1.0)  # size not known yet: full size first

    monkeypatch.setattr(mac_screen, "here", lambda: True)
    source = capture.DisplayCaptureSource("screen", {"monitor": 1})
    assert source.shrinks
    source._thread = object()  # as if capturing
    source.set_shrink(0.5)
    assert source.shrink == 0.5 and source._restart.is_set()
    source._restart.clear()
    source.set_shrink(0.5)
    assert not source._restart.is_set()  # the same step: no restart
    source.update({"monitor": 2})
    assert source.shrink == 1.0  # another screen: its size is learnt at full size again
    monkeypatch.setattr(mac_screen, "here", lambda: False)
    assert not source.shrinks  # Windows and Linux capture as before


def test_a_mac_screen_captured_small_keeps_the_screens_own_size(monkeypatch):
    """The leaf is laid out by the screen's own size, and the next shrink is worked out from it: the shrunk
    picture's size there made each shrink shrink again (768x480, 192x120, 48x30) and the leaf with it (2018
    MacBook Pro, 0.6 test build 3)."""
    import threading

    import numpy as np

    from sprigcast.sources import capture, mac_screen

    stop = threading.Event()
    asked = []

    class Small:
        feed = None
        alive = True

        def __init__(self, target, fps, cursor, max_height=0):
            asked.append(max_height)
            self.size = (840, 525)
            self._given = False

        def take(self):
            if self._given:
                stop.set()
                return None
            self._given = True
            return np.zeros((525, 840, 4), np.uint8)

        def exit_code(self):
            return None

        def close(self):
            pass

    monkeypatch.setattr(mac_screen, "Capture", Small)
    source = capture.DisplayCaptureSource("screen", {"monitor": 1})
    source._size, source.shrink = (3360, 2100), 0.25
    assert source._grab_mac({"mac_display": 1}, stop) == ""
    assert asked == [525] and source._size == (3360, 2100)
    stop.clear()
    assert source._grab_mac({"mac_display": 1}, stop) == ""
    assert asked == [525, 525]  # the same size again, not a quarter of a quarter
