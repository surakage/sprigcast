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
