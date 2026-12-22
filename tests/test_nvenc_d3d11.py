"""The ctypes structures must match nvEncodeAPI.h (SDK 12.1) byte for byte; sizes from the C header on x64."""

import ctypes
import sys

import pytest

from sprigcast.output import nvenc_d3d11 as n


def test_structures_match_the_sdk_header():
    assert ctypes.sizeof(n.OpenSessionParams) == 1552
    assert ctypes.sizeof(n.InitializeParams) == 1808
    assert ctypes.sizeof(n.CreateInputBuffer) == 776
    assert ctypes.sizeof(n.CreateBitstreamBuffer) == 776
    assert ctypes.sizeof(n.LockInputBuffer) == 1544
    assert ctypes.sizeof(n.LockBitstream) == 1552
    assert ctypes.sizeof(n.PicParams) >= 3360
    assert n.InitializeParams.tuningInfo.offset == 136 and n.InitializeParams.encodeConfig.offset == 88
    assert n.LockBitstream.bitstreamBufferPtr.offset == 56 and n.LockBitstream.bitstreamSizeInBytes.offset == 36
    assert n.PicParamsHead.pictureType.offset == 72
    # function pointer positions: offset in NV_ENCODE_API_FUNCTION_LIST = 8 + 8 * index
    assert [8 + 8 * i for i in (n.F_INITIALIZE, n.F_DESTROY_ENCODER, n.F_OPEN_SESSION_EX, n.F_LAST_ERROR)] == [
        96, 224, 240, 304]


def test_texture_input_structures_match_the_sdk_header():
    """NV_ENC_REGISTER_RESOURCE and NV_ENC_MAP_INPUT_RESOURCE (12.1 to 13.0, x64), for frames on the card."""
    assert ctypes.sizeof(n.RegisterResource) == 1536
    assert n.RegisterResource.resourceToRegister.offset == 24 and n.RegisterResource.registeredResource.offset == 32
    assert n.RegisterResource.bufferFormat.offset == 40 and n.RegisterResource.pInputFencePoint.offset == 48
    assert ctypes.sizeof(n.MapInputResource) == 1544
    assert n.MapInputResource.registeredResource.offset == 16 and n.MapInputResource.mappedResource.offset == 24
    assert n.MapInputResource.mappedBufferFmt.offset == 32
    # nvEncMapInputResource, nvEncUnmapInputResource, nvEncRegisterResource, nvEncUnregisterResource
    assert [n.F_MAP_INPUT, n.F_UNMAP_INPUT, n.F_REGISTER, n.F_UNREGISTER] == [25, 26, 30, 31]


def test_versions():
    assert n._struct_version(6, True) == (12 | 1 << 24 | 6 << 16 | 7 << 28 | 1 << 31)
    assert n._struct_version(7, True, (13, 0)) == (13 | 0 << 24 | 7 << 16 | 7 << 28 | 1 << 31)
    # NV_ENC_*_VER from nvEncodeAPI.h 12.1 / 12.2 / 13.0
    assert n.API_LAYOUTS[(12, 1)] == {"init": 6, "config": 8, "preset": 4, "pic": 6, "lock_bitstream": 1,
                                      "create_input": 1, "reconfigure": 1, "init_size": 1808, "register": 4,
                                      "map": 4}
    assert n.API_LAYOUTS[(13, 0)] == n.API_LAYOUTS[(12, 2)] == {
        "init": 7, "config": 9, "preset": 5, "pic": 7, "lock_bitstream": 2, "create_input": 2,
        "reconfigure": 2, "init_size": 1800, "register": 5, "map": 4}
    assert 8 + 8 * n.F_RECONFIGURE == 264  # nvEncReconfigureEncoder in NV_ENCODE_API_FUNCTION_LIST
    assert list(n.API_LAYOUTS) == sorted(n.API_LAYOUTS, reverse=True)  # newest first


def test_speaks_the_newest_version_and_falls_back_on_invalid_version(monkeypatch):
    """FFmpeg 8 speaks NVENC 13.0; a session open in another version fails until we switch (soak test)."""
    calls = []
    process_speaks = {"api": (13, 0)}  # what FFmpeg's CreateInstance left behind

    class Lib:
        @staticmethod
        def NvEncodeAPICreateInstance(functions):  # noqa: N802
            calls.append(("create", functions._obj.version & 0xFF, (functions._obj.version >> 24) & 0xFF))
            return 0

    monkeypatch.setattr(n, "_lib", Lib)
    monkeypatch.setattr(n, "_supported", (13, 1))
    monkeypatch.setattr(n, "_api", None)
    monkeypatch.setattr(n, "_api_for", None)
    monkeypatch.setattr(n, "_preferred", None)

    def fake_fn(index, *argtypes):
        def call(params, out):
            p = n.OpenSessionParams.from_address(params)
            api = (p.apiVersion & 0xFF, p.apiVersion >> 24)
            return 0 if api == process_speaks["api"] else 15  # 15 = INVALID_VERSION
        return call

    monkeypatch.setattr(n, "_fn", fake_fn)
    enc = n.D3D11Encoder.__new__(n.D3D11Encoder)
    enc.encoder, enc.device = ctypes.c_void_p(), ctypes.c_void_p()
    assert n.speakable() == [(13, 0), (12, 2), (12, 1)]
    enc._open_session()
    assert enc.api == (13, 0)
    process_speaks["api"] = (12, 1)  # an older FFmpeg
    enc._open_session()
    assert enc.api == (12, 1) and n._api_for == (12, 1)
    assert n.speakable()[0] == (12, 1)  # remembered for next time
    assert enc._v("pic", True) == n._struct_version(6, True, (12, 1))


@pytest.mark.skipif(n.sys.platform == "win32", reason="checks the message elsewhere")
def test_says_why_it_cannot_run():
    with pytest.raises(n.NvencError, match="Windows"):
        n.D3D11Encoder(64, 64, 30)


def test_hevc_guid_and_idr_offsets():
    # NV_ENC_CODEC_HEVC_GUID {790CDC88-4522-4D7B-9425-BDA9975F7603}
    g = n.HEVC
    assert (g.Data1, g.Data2, g.Data3, bytes(g.Data4)) == (0x790CDC88, 0x4522, 0x4D7B, bytes.fromhex("9425BDA9975F7603"))
    # NV_ENC_CONFIG_H264: flags word, level, then idrPeriod; NV_ENC_CONFIG_HEVC: level, tier, minCUSize,
    # maxCUSize (enums), a flags word, then idrPeriod
    assert n.IDR_PERIOD == {"h264": 8, "hevc": 20}
    with pytest.raises(n.NvencError):
        n.D3D11Encoder(64, 64, 30, codec="av1")


def test_cbr_turns_on_filler_data():
    """CBR without filler is only a ceiling: a still scene went out at ~1,400 of 4,000 kbps on Twitch."""
    import struct

    for codec, (where, bit) in (("h264", (0, 17)), ("hevc", (16, 14))):
        buf = (ctypes.c_uint8 * n.PRESET_CONFIG_SIZE)()
        at = n.CONFIG_AT + n.CFG_H264 + where
        struct.pack_into("<I", buf, at, 0b101)  # flags the preset already set stay set
        n.set_filler(buf, codec)
        assert struct.unpack_from("<I", buf, at)[0] == 0b101 | 1 << bit
        # idrPeriod right after the flags is untouched
        assert struct.unpack_from("<I", buf, n.CONFIG_AT + n.CFG_H264 + n.IDR_PERIOD[codec])[0] == 0


def test_a_frame_goes_into_a_wider_input_buffer_row_by_row(monkeypatch):
    """The driver's input rows can be wider than the picture (pitch): one strided copy puts each row in place."""
    import ctypes

    import numpy as np

    from sprigcast.output import nvenc_d3d11 as n

    w, h, pitch = 6, 4, 8
    rows = h * 3 // 2
    driver = (ctypes.c_uint8 * (pitch * rows))(*([0xEE] * (pitch * rows)))

    def fake_fn(index, *argtypes):
        def call(encoder, arg):
            if index == n.F_LOCK_INPUT:
                lock = n.LockInputBuffer.from_address(arg)
                lock.bufferDataPtr, lock.pitch = ctypes.addressof(driver), pitch
            return 0
        return call

    monkeypatch.setattr(n, "_fn", fake_fn)
    enc = n.D3D11Encoder.__new__(n.D3D11Encoder)
    enc.width, enc.height, enc.api, enc.input, enc.encoder = w, h, (n.API_MAJOR, n.API_MINOR), None, None
    enc._check = lambda status, what: None
    frame = bytes(range(w * rows))
    assert enc._fill(frame) == pitch
    got = np.frombuffer(bytes(driver), np.uint8).reshape(rows, pitch)
    assert got[:, :w].tobytes() == frame
    assert (got[:, w:] == 0xEE).all()  # the padding past each row is left alone


def test_nvenc_opens_on_the_nvidia_card_of_a_pc_with_two():
    """Windows' default card is the one with the screen: a laptop's Intel or AMD chip, which has no NVENC."""
    intel = {"name": "Intel(R) UHD Graphics 630", "vendor_id": 0x8086, "dedicated_mb": 128}
    small = {"name": "NVIDIA GeForce GT 1030", "vendor_id": 0x10DE, "dedicated_mb": 2048}
    big = {"name": "NVIDIA GeForce GTX 1070", "vendor_id": 0x10DE, "dedicated_mb": 8192}
    assert n.nvidia_card([intel, big]) == 1
    assert n.nvidia_card([small, big, intel]) == 1  # two of them: the bigger one
    assert n.nvidia_card([small, big, intel], chosen=0) == 0  # or the one SprigCast draws on
    assert n.nvidia_card([small, big, intel], chosen=2) == 1  # drawing on the built-in chip
    assert n.nvidia_card([intel]) is None and n.nvidia_card([]) is None  # Windows' default


@pytest.mark.skipif(sys.platform != "win32", reason="Direct3D is Windows only")
def test_a_device_opens_on_a_named_card_and_says_its_maker():
    from sprigcast import sprigcore

    cards = sprigcore.adapters()
    if not cards:
        pytest.skip("sprigcore.dll isn't built here")
    for number, card in enumerate(cards):  # CI: the software renderer
        device = n.d3d11_device(number)
        try:
            assert n.device_vendor(device) == card["vendor_id"]
        finally:
            n._release(device)
