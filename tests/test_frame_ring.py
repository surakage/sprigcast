import numpy as np

from sprigcast.core.mailbox import FrameRing


def test_newest_frame_wins_and_buffers_are_reused():
    ring = FrameRing()
    assert ring.take() is None
    seen = set()
    for i in range(20):
        ring.put(np.full((4, 6, 4), i, np.uint8))
        if i % 3 == 0:
            frame = ring.take()
            assert frame[0, 0, 0] == i
            seen.add(id(frame))
    assert len(ring._buffers) <= 2 and len(seen) <= 2
    assert ring.take()[0, 0, 0] == 19 and ring.take() is None


def test_the_frame_being_read_is_never_overwritten():
    ring = FrameRing()
    ring.put(np.full((2, 2), 1, np.uint8))
    held = ring.take()
    for i in range(10):  # the writer keeps going while the reader still uses `held`
        ring.put(np.full((2, 2), 50 + i, np.uint8))
    assert (held == 1).all()
    assert ring.take()[0, 0] == 59


def test_padded_rows_and_size_changes():
    ring = FrameRing()
    padded = np.arange(4 * 8, dtype=np.uint8).reshape(4, 8)[:, :6]  # rows with padding, like a capture buffer
    ring.put(padded)
    out = ring.take()
    assert out.flags.c_contiguous and (out == padded).all()
    ring.put(np.zeros((3, 3), np.uint8))
    assert ring.take().shape == (3, 3)
    assert all(b.shape == (3, 3) or b is out for b in ring._buffers)


def test_the_same_picture_isnt_handed_over_again_until_a_while_later():
    """A still screen, delivered 60 times a second, was drawn again each time (Lichen, build 16's Ubuntu PC)."""
    ring = FrameRing()
    still = np.zeros((50, 60, 4), np.uint8)
    assert ring.put_new(still, 0.0) and ring.take() is not None
    assert not ring.put_new(still.copy(), 0.1) and ring.take() is None
    one_dot = still.copy()
    one_dot[20, 30, 1] = 9  # not in a row looked at first
    assert ring.put_new(one_dot, 0.2) and ring.take()[20, 30, 1] == 9
    assert ring.put_new(still, 0.3) and ring.take()[20, 30, 1] == 0
    padded = np.zeros((50, 70, 4), np.uint8)[:, :60]  # rows with padding
    assert not ring.put_new(padded, 0.4) and ring.take() is None
    assert not ring.put_new(still, 0.4 + ring.SAME_AGAIN_S) and ring.take() is not None  # sent, but not a new one
    assert ring.put_new(still[:40], 5.0) and ring.take().shape == (40, 60, 4)


def test_a_picture_that_changed_while_unread_is_compared_with_the_newest():
    ring = FrameRing()
    pictures = [np.full((8, 8, 4), i, np.uint8) for i in range(4)]
    assert all(ring.put_new(picture, 0.0) for picture in pictures)
    assert not ring.put_new(pictures[3], 0.1) and ring.put_new(pictures[0], 0.2)
    assert (ring.take() == 0).all()
