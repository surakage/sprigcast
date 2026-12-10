"""Reused memory for preview pictures (next-level engine item 17): the ring, Engine.take_into and
UnlockedGL.read_buffer_into fill the same buffers again instead of asking for fresh pages each frame."""

import time

import numpy as np
import pytest

from sprigcast import sprigcore
from sprigcast.core.scene import Scene, SceneItem
from sprigcast.render import native_snapshot, picture_ring
from sprigcast.render.picture_ring import PictureRing


def test_a_buffer_nobody_holds_is_handed_out_again():
    ring = PictureRing()
    first = ring.get(64)
    first_id = id(first)
    del first
    assert id(ring.get(64)) == first_id
    assert ring.made == 1


def test_a_buffer_still_held_is_never_handed_out():
    ring = PictureRing(keep=3)
    shown = ring.get(64)
    view = memoryview(ring.get(64))  # a picture made over it holds it too
    third = ring.get(64)
    assert len({id(shown), id(view.obj), id(third)}) == 3
    del third
    again = ring.get(64)
    assert again is not shown and again is not view.obj
    assert ring.made == 3


def test_past_its_keep_the_ring_still_answers_but_keeps_no_more():
    ring = PictureRing(keep=2)
    held = [ring.get(16) for _ in range(4)]
    assert len({id(b) for b in held}) == 4 and ring.kept_bytes() == 2 * 16


def test_old_sizes_are_let_go_once_a_few_newer_ones_come():
    ring = PictureRing()
    for n in range(1, picture_ring.SIZES + 3):
        ring.get(n * 8)
    assert len(ring._pool) == picture_ring.SIZES and 8 not in ring._pool


def test_the_off_switch_hands_out_new_memory_every_time(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_REUSED_PREVIEWS", "1")
    ring = PictureRing()
    ring.get(64)
    ring.get(64)
    assert ring.made == 2 and ring.kept_bytes() == 0


def test_a_shown_preview_is_never_written_over_while_the_next_one_fills():
    ring = PictureRing()
    shown = ring.get(4)
    shown[:] = b"AAAA"
    for _ in range(10):
        nxt = ring.get(4)
        nxt[:] = b"BBBB"
        assert shown == b"AAAA"
        shown, nxt = nxt, None
        shown[:] = b"AAAA"


# ---- the engine fills a buffer it is handed ------------------------------------------------------------------------

needs_engine = pytest.mark.skipif(not sprigcore.available(), reason="the native engine isn't built here")


@needs_engine
def test_take_into_fills_the_buffer_in_place_and_only_with_a_newer_picture():
    pic = np.full((16, 16, 4), 200, np.uint8)
    scene = Scene(id="b", name="b", canvas="h", items=[SceneItem(source="a", align="top_left")])
    built = native_snapshot.build([native_snapshot.SceneDraw("b", scene, (16, 16))], {})
    with sprigcore.Engine(warp=True, fps=(30, 1)) as eng:
        eng.upload("a", pic, keep=True)
        eng.set_snapshot(built.struct)
        eng.set_canvas(0, 16, 16)
        eng.show(0, "b")
        eng.watch(0, 8, 8, 30)
        buf = bytearray(8 * 8 * 4)
        got, deadline = None, time.monotonic() + 3
        while got is None and time.monotonic() < deadline:
            got = eng.take_into(0, buf, 8, 8)
            time.sleep(0.01)
        assert got is not None and got[:2] == (8, 8) and got[2] >= 1
        assert any(buf)  # the picture is in the caller's own buffer
        with pytest.raises(ValueError):
            eng.take_into(0, bytearray(10), 8, 8)  # too small: never written past its end
        with pytest.raises((ValueError, TypeError)):
            eng.take_into(0, bytes(8 * 8 * 4), 8, 8)  # can't be written
        arr = np.zeros((8, 8, 4), np.uint8)
        later, deadline = None, time.monotonic() + 3
        while later is None and time.monotonic() < deadline:
            later = eng.take_into(0, arr, 8, 8)  # a numpy array works too
            time.sleep(0.01)
        assert later is not None and later[2] > got[2] and arr.tobytes() == bytes(buf)


# ---- the Python compositor reads a frame back into a reused buffer -------------------------------------------------

def test_read_buffer_into_matches_read_buffer_and_reuses_the_ring():
    try:
        from sprigcast.render.compositor import Compositor

        comp = Compositor()
    except Exception as exc:
        pytest.skip(f"no OpenGL context: {exc}")
    try:
        gl, ctx = comp.gl, comp.ctx
        data = bytes(range(256)) * 16
        buffer = ctx.buffer(data)
        ring = PictureRing()
        first = gl.read_buffer_reused(buffer, ring)
        assert bytes(first) == gl.read_buffer(buffer) == data
        first_owner = id(first.obj)
        first.release()
        del first
        second = gl.read_buffer_reused(buffer, ring)
        assert id(second.obj) == first_owner and bytes(second) == data and ring.made == 1
        with pytest.raises(ValueError):
            gl.read_buffer_into(buffer, bytearray(10))
        buffer.release()
    finally:
        comp.release()


def test_the_engine_takes_previews_into_reused_memory():
    """E2-7110 PC in Build: a new block for each preview picture. The engine's preview takes go into a ring now,
    and a buffer still held by whoever shows it is never filled again."""
    from sprigcast.render.engine import Engine

    class Native:
        n = 0

        def watched_size(self, key):
            return (4, 2)

        def take_into(self, key, buffer):
            Native.n += 1
            buffer[:] = bytes([Native.n]) * len(buffer)
            return (4, 2, Native.n)

        def take(self, key):
            raise AssertionError("take_into is there")

    engine = Engine.__new__(Engine)
    data, w, h = engine._take_preview(Native(), "horizontal")
    assert (w, h, len(data), data[0]) == (4, 2, 32, 1)
    again, _w, _h = engine._take_preview(Native(), "horizontal")
    assert again is not data and data[0] == 1 and again[0] == 2  # data still held: another buffer
    del data
    third, _w, _h = engine._take_preview(Native(), "horizontal")
    assert third[0] == 3 and engine._preview_ring.made == 2  # the first one, let go, filled again

    class Old:
        def take(self, key):
            return b"x" * 32, 4, 2

    assert engine._take_preview(Old(), "horizontal") == (b"x" * 32, 4, 2)
