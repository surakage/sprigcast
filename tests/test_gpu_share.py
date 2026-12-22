"""Frames handed to SprigCast's NVENC on the graphics card (render/gpu_share.py).

There's no Direct3D or NVIDIA card in CI: the texture pool is stood in for by plain lists, and the encoder by
x264 (as in test_direct_video.py), reading each "texture" from a dictionary. What's checked here is everything
around the card: who gets frames on the card, that every texture goes back to its pool, and that any failure
falls back to frames through memory for the rest of the run.
"""

import gc
import threading
import time
from types import SimpleNamespace

import av
import pytest

from sprigcast.output import nvenc_d3d11, recorder
from sprigcast.output.recorder import VIDEO_QUEUE, Recorder
from sprigcast.render import gpu_share
from sprigcast.render.engine import Engine, Frame, _wants_gpu

pytestmark = pytest.mark.skipif("libx264" not in av.codecs_available, reason="needs libx264 in PyAV")

PICTURES: dict = {}  # (pool id, index) -> the NV12 bytes "on the card"


def _pool(size=(320, 180)):
    pool = gpu_share.Pool.__new__(gpu_share.Pool)
    pool.id = next(gpu_share._ids)
    pool.size = size
    pool.textures = [SimpleNamespace(value=1000 + i) for i in range(gpu_share.POOL_SIZE)]
    pool.views = []
    pool._free = list(range(gpu_share.POOL_SIZE))
    pool._lock = threading.Lock()
    return pool


def _hand(pool, i, w=320, h=180, start=1000.0, fps=30):
    index = pool.take()
    assert index is not None, "the pool ran dry: a texture wasn't given back"
    PICTURES[(pool.id, index)] = bytes([(i * 8) % 256]) * (w * h) + bytes([128]) * (w * h // 2)
    return gpu_share.GpuFrame("horizontal", w, h, start + i / fps, pool, index)


@pytest.fixture
def card(monkeypatch):
    from test_direct_video import StandInEncoder

    class OnCard(StandInEncoder):
        fail_at = None

        def encode_texture(self, frame, keyframe=False):
            assert self.settings.get("shared") is True or self.settings.get("device") is not None
            if OnCard.fail_at is not None and self.n >= OnCard.fail_at:
                raise nvenc_d3d11.NvencError("NVENC mapping a texture failed: MAP_FAILED")
            return self.encode_frame(PICTURES[frame.key], keyframe)

    OnCard.made = StandInEncoder.made = []
    monkeypatch.setattr(nvenc_d3d11, "D3D11Encoder", OnCard)
    monkeypatch.setattr(recorder, "direct_nvenc_ok", lambda: True)
    monkeypatch.setattr(gpu_share, "turned_off", lambda: False)
    monkeypatch.setattr(gpu_share, "_gl_ok", True)
    monkeypatch.setattr(gpu_share, "_broken", None)
    return OnCard


def _recorder(tmp_path, name="g.mkv"):
    from sprigcast.core.scene import EncoderSettings

    return Recorder(tmp_path / name, 320, 180, 30, 3000, "h264_nvenc", 1000.0, "mkv",
                    encoder=EncoderSettings(rate_control="cbr", b_frames=0))


def _wait_queue(rec):
    while rec._video.qsize() > 1:
        time.sleep(0.001)


def test_a_recording_takes_its_frames_on_the_card_and_gives_every_texture_back(tmp_path, card):
    pool = _pool()
    rec = _recorder(tmp_path)
    assert not rec.wants_gpu_frames()  # nothing open yet: frames through memory until the encoder is ready
    rec.start()
    assert rec._opened.wait(10)
    assert rec.wants_gpu_frames() and card.made[0].settings["shared"] is True
    for i in range(45):
        rec.push_frame(_hand(pool, i))
        _wait_queue(rec)
    rec.stop()
    assert rec.error is None and rec.frames == 45 and rec.dropped == 0
    assert not rec.wants_gpu_frames()  # finished: nothing more on the card
    gc.collect()
    assert pool.in_use() == 0  # every texture back, the last frame kept for repeats too
    with av.open(str(tmp_path / "g.mkv")) as f:
        assert sum(1 for _ in f.decode(video=0)) == 45


def test_a_refused_texture_turns_sharing_off_and_frames_come_through_memory(tmp_path, card):
    card.fail_at = 10
    pool = _pool()
    rec = _recorder(tmp_path)
    rec.start()
    assert rec._opened.wait(10)
    for i in range(20):
        frame = _hand(pool, i) if rec.wants_gpu_frames() else \
            Frame("horizontal", 320, 180, PICTURES[(pool.id, 0)], 1000.0 + i / 30, "nv12")
        rec.push_frame(frame)
        _wait_queue(rec)
    rec.stop()
    # Only the refused frame is lost, and one already queued on the card behind it if the encoder was behind.
    assert rec.error is None and 1 <= rec.dropped <= 2 and rec.frames + rec.dropped == 20
    assert rec._gpu_failed and gpu_share.broken() and not gpu_share.usable()
    gc.collect()
    assert pool.in_use() == 0


class NativeBridge:
    """Stands in for render/native_bridge.py NativeCanvases: a device for encoders, and frames on it."""

    can_share = True
    device = 0x77

    def __init__(self):
        self.pool, self.back, self.out = None, [], 0

    def encoder_device(self):
        return self.device if self.can_share else None

    def hand(self, i, w=320, h=180):
        from sprigcast.render.native_bridge import CardFrame, CardPool

        self.pool = self.pool or CardPool(9)
        frame = CardFrame("horizontal", (w, h), 1000.0 + i / 30, self.pool, 5000 + i % 5, i % 5,
                          lambda pool, entry, texture: self.back.append((pool, entry, texture)))
        PICTURES[frame.key] = bytes([(i * 8) % 256]) * (w * h) + bytes([128]) * (w * h // 2)
        self.out += 1
        return frame


@pytest.fixture
def native(monkeypatch, card):
    monkeypatch.setattr(gpu_share, "_gl_ok", False)  # the OpenGL hand-off isn't what's used here
    monkeypatch.setattr(gpu_share, "_has_nvenc", lambda device: True)  # its device is only a number
    bridge = NativeBridge()
    gpu_share.set_native(bridge)
    yield bridge
    gpu_share.set_native(None)


def test_with_the_native_engine_the_encoder_opens_on_its_device_and_takes_its_frames(tmp_path, card, native):
    rec = _recorder(tmp_path)
    rec.start()
    assert rec._opened.wait(10)
    settings = card.made[0].settings
    assert rec.wants_gpu_frames() and settings["device"].value == 0x77 and settings["shared"] is False
    for i in range(30):
        rec.push_frame(native.hand(i))
        _wait_queue(rec)
    rec.stop()
    assert rec.error is None and rec.frames == 30 and rec.dropped == 0
    gc.collect()
    assert len(native.back) == native.out == 30  # every texture went back to the engine
    with av.open(str(tmp_path / "g.mkv")) as f:
        assert sum(1 for _ in f.decode(video=0)) == 30


def test_a_native_frame_the_encoder_refuses_sends_that_recording_through_memory(tmp_path, card, native):
    card.fail_at = 5  # as after the engine rebuilt its device: its new textures are no use to this session
    rec = _recorder(tmp_path)
    rec.start()
    assert rec._opened.wait(10)
    for i in range(12):
        frame = native.hand(i) if rec.wants_gpu_frames() else \
            Frame("horizontal", 320, 180, bytes(320 * 180 * 3 // 2), 1000.0 + i / 30, "nv12")
        rec.push_frame(frame)
        _wait_queue(rec)
    rec.stop()
    assert rec.error is None and rec._gpu_failed and 1 <= rec.dropped <= 2 and rec.frames + rec.dropped == 12
    assert native.can_share and gpu_share.broken() is None  # the next recording opens on the new device
    gc.collect()
    assert len(native.back) == native.out


def test_after_the_engine_rebuilds_its_device_the_encoder_opens_again_there(tmp_path, card, native):
    """PC crash run 2026-11-17 (a lost graphics card): every output went through memory for good afterwards,
    CPU 13% -> 30%. Now the encoder opens again on the new device and frames stay on the card."""
    real = card.encode_texture

    def on_its_device(self, frame, keyframe=False):  # a session takes only its own device's textures
        if self.settings["device"].value != native.device:
            raise nvenc_d3d11.NvencError("NVENC registering a texture failed: INVALID_CALL")
        return real(self, frame, keyframe)

    card.encode_texture = on_its_device
    rec = _recorder(tmp_path)
    rec.start()
    assert rec._opened.wait(10)
    for i in range(12):
        if i == 4:
            native.device = 0x78  # the engine rebuilt its device
        assert rec.wants_gpu_frames()
        rec.push_frame(native.hand(i))
        _wait_queue(rec)
    rec.stop()
    assert rec.error is None and not rec._gpu_failed and rec.frames == 12 and rec.dropped == 0
    assert [m.settings["device"].value for m in card.made] == [0x77, 0x78]
    gc.collect()
    assert len(native.back) == native.out


def test_no_native_device_and_the_encoder_opens_as_before(tmp_path, card, native):
    native.can_share = False
    rec = _recorder(tmp_path)
    rec.start()
    assert rec._opened.wait(10)
    assert not rec.wants_gpu_frames() and card.made[0].settings.get("device") is None
    rec.stop()


def test_an_encoder_opened_after_a_failure_stays_off_the_card(tmp_path, card):
    gpu_share.give_up("test")
    rec = _recorder(tmp_path)
    rec.start()
    assert rec._opened.wait(10)
    assert not rec.wants_gpu_frames() and card.made[0].settings["shared"] is False
    rec.stop()


def test_frames_pushed_after_the_end_are_let_go(tmp_path, card):
    pool = _pool()
    rec = _recorder(tmp_path)
    rec.start()
    assert rec._opened.wait(10)
    rec.stop()
    rec.push_frame(_hand(pool, 1, start=2000.0))  # a tick that raced the stop
    gc.collect()
    assert pool.in_use() == 0 and rec._video.qsize() == 0


def test_a_texture_goes_back_when_the_last_holder_lets_go():
    pool = _pool()
    a = _hand(pool, 0)
    b = a  # a repeat of the same frame in the queue
    assert pool.in_use() == 1
    del a
    assert pool.in_use() == 1
    del b
    assert pool.in_use() == 0
    for _ in range(gpu_share.POOL_SIZE):
        PICTURES.setdefault("held", []).append(_hand(pool, 0))
    assert pool.take() is None  # every texture out on loan: the caller sends that tick through memory
    PICTURES.pop("held")
    assert pool.in_use() == 0


class _Owner:
    def __init__(self, gpu):
        self.gpu, self.got = gpu, []

    def wants_gpu_frames(self):
        return self.gpu

    def push_frame(self, frame):
        self.got.append(frame)


def test_the_engine_hands_frames_on_the_card_only_to_encoders_that_want_them():
    shared, readbacks = [], []

    class Compositor:
        def share_nv12(self, canvas_id, size, now):
            shared.append(size)
            return SimpleNamespace(fmt="gpu", size=size)

    fake = SimpleNamespace(_frame=lambda c, canvas, size, now, made: readbacks.append(size) or
                           made.setdefault(size, SimpleNamespace(fmt="nv12")))
    canvas, comp, made = SimpleNamespace(id="horizontal"), Compositor(), {}
    on_card, on_card_too, through_memory = _Owner(True), _Owner(True), _Owner(False)
    a = Engine._output_frame(fake, comp, canvas, on_card.push_frame, (1280, 720), 1.0, made)
    b = Engine._output_frame(fake, comp, canvas, on_card_too.push_frame, (1280, 720), 1.0, made)
    c = Engine._output_frame(fake, comp, canvas, through_memory.push_frame, (1280, 720), 1.0, made)
    assert a is b and a.fmt == "gpu" and c.fmt == "nv12"
    assert shared == [(1280, 720)] and readbacks == [(1280, 720)]  # one hand-off and one read-back, shared
    # Only encoders asking: the read-back is skipped altogether.
    shared.clear(), readbacks.clear()
    Engine._output_frame(fake, comp, canvas, on_card.push_frame, (1280, 720), 2.0, {})
    assert shared == [(1280, 720)] and readbacks == []
    # Nothing on the card this tick (pool dry, or sharing off): the read-back frame instead.
    comp.share_nv12 = lambda *a: None
    assert Engine._output_frame(fake, comp, canvas, on_card.push_frame, (1280, 720), 3.0, {}).fmt == "nv12"
    # RGBA outputs (previews, the virtual camera) never ask.
    assert not _wants_gpu(lambda frame: None) and not _wants_gpu(print)


def test_sharing_is_off_where_it_cannot_work(monkeypatch):
    monkeypatch.setattr(gpu_share, "_broken", None)
    monkeypatch.setattr(gpu_share, "_gl_ok", True)
    monkeypatch.setenv("SPRIGCAST_NO_GPU_SHARE", "1")
    assert not gpu_share.usable()
    monkeypatch.delenv("SPRIGCAST_NO_GPU_SHARE")
    if gpu_share.sys.platform != "win32":
        assert not gpu_share.usable()  # Windows only
        assert gpu_share.probe() is False


def test_off_unless_asked_for(monkeypatch):
    """The first PC run drew ~10.4 ms a frame with it against ~5.8 ms without: off until it's faster."""
    monkeypatch.setattr(gpu_share.sys, "platform", "win32")
    monkeypatch.delenv("SPRIGCAST_NO_GPU_SHARE", raising=False)
    monkeypatch.delenv("SPRIGCAST_GPU_SHARE", raising=False)
    assert gpu_share.turned_off()
    monkeypatch.setenv("SPRIGCAST_GPU_SHARE", "1")
    assert not gpu_share.turned_off()
    monkeypatch.setenv("SPRIGCAST_NO_GPU_SHARE", "1")
    assert gpu_share.turned_off()


def test_a_registered_texture_is_held_until_it_is_unregistered(monkeypatch):
    """PC native run 2026-11-17 20:23:46: the engine made its outputs again and freed the old texture pool; the
    stream's next frame unregistered textures that were gone and the driver crashed. NVENC holds no reference of
    its own, so the encoder holds one per registered texture and lets go only after unregistering it."""
    import ctypes
    from types import SimpleNamespace

    from sprigcast.output import nvenc_d3d11 as nv

    calls = []

    def fn(index, *_argtypes):
        def call(_encoder, arg=None):
            calls.append(("fn", index))
            if index == nv.F_REGISTER:
                nv.RegisterResource.from_address(arg).registeredResource = 1000 + len(calls)
            return 0
        return call

    monkeypatch.setattr(nv, "_fn", fn)
    monkeypatch.setattr(nv, "_add_ref", lambda com: calls.append(("ref", com.value)))
    monkeypatch.setattr(nv, "_release", lambda com: calls.append(("release", com.value)))
    enc = nv.D3D11Encoder.__new__(nv.D3D11Encoder)
    enc.shared, enc.encoder, enc._registered, enc._pool = True, ctypes.c_void_p(1), {}, None
    enc.width, enc.height, enc.frame, enc.output = 64, 36, 0, ctypes.c_void_p(2)
    enc.api = (nv.API_MAJOR, nv.API_MINOR)
    old, new = object(), object()
    for pool, texture in ((old, 0x10), (old, 0x10), (new, 0x20)):
        frame = SimpleNamespace(pool=pool, key=(id(pool), texture), texture=texture, width=64, height=36)
        try:
            enc.encode_texture(frame)
        except Exception:  # noqa: BLE001 - reading a fake bitstream: only the order of calls matters here
            pass
    refs = [c for c in calls if c[0] in ("ref", "release")]
    assert refs == [("ref", 0x10), ("release", 0x10), ("ref", 0x20)]  # registered once, held, let go after
    unregister_at = calls.index(("fn", nv.F_UNREGISTER))
    assert unregister_at < calls.index(("release", 0x10))
    enc._unregister_all()
    assert calls[-1] == ("release", 0x20) and enc._registered == {}
