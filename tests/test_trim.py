"""C1: trim a recording and export it as MP4, as it is or cropped to vertical."""

from fractions import Fraction

import av
import numpy as np
import pytest

from sprigcast.output import trim


@pytest.fixture
def clip(tmp_path):
    """10 s of 640x360 at 30 fps with sound, a keyframe every second."""
    path = tmp_path / "SprigCast 2026-12-09 horizontal.mkv"
    with av.open(str(path), "w") as out:
        v = out.add_stream("libx264", rate=30)
        v.width, v.height, v.pix_fmt = 640, 360, "yuv420p"
        v.options = {"g": "30", "preset": "ultrafast"}
        a = out.add_stream("aac", rate=48000, layout="stereo")
        samples = 0
        for i in range(300):
            img = np.zeros((360, 640, 3), np.uint8)
            img[:, : (i * 2) % 640] = 255
            frame = av.VideoFrame.from_ndarray(img, format="rgb24")
            frame.pts = i
            frame.time_base = Fraction(1, 30)
            for p in v.encode(frame):
                out.mux(p)
            sound = av.AudioFrame.from_ndarray(np.zeros((2, 1600), np.float32), format="fltp", layout="stereo")
            sound.sample_rate, sound.pts = 48000, samples
            samples += 1600
            for p in a.encode(sound):
                out.mux(p)
        for s in (v, a):
            for p in s.encode(None):
                out.mux(p)
    return path


def _length(path):
    with av.open(str(path)) as f:
        v = f.streams.video[0]
        times = [float(p.pts * p.time_base) for p in f.demux(v) if p.pts is not None]
        return min(times), max(times), v.codec_context.width, v.codec_context.height, len(f.streams.audio)


def test_trim_copy_keeps_from_the_keyframe_before_the_start(clip):
    assert 9.5 < trim.duration(clip) < 10.5
    out = trim.trim_copy(clip, 3.5, 6.0)
    assert out.name == "SprigCast 2026-12-09 horizontal trim.mp4"
    first, last, w, h, sounds = _length(out)
    assert first < 0.05 and 2.4 < last < 3.1  # from the keyframe at 3.0 to 6.0
    assert (w, h, sounds) == (640, 360, 1)


def test_trim_vertical_crops_to_9_16(clip):
    out = trim.trim_vertical(clip, 2.0, 4.0, x=0.0)
    first, last, w, h, sounds = _length(out)
    assert (w, h) == trim.VERTICAL and sounds == 1 and 1.8 < last - first < 2.1
    assert trim.crop_box(1920, 1080, 0.5) == (656, 0, 606, 1080)
    assert trim.crop_box(1920, 1080, 1.0)[0] == 1314


def test_a_cancelled_trim_leaves_nothing(clip):
    with pytest.raises(trim.Cancelled):
        trim.trim_copy(clip, 0, 9, cancel=lambda: True)
    assert not (clip.parent / f"{clip.stem} trim.mp4").exists()
    with pytest.raises(ValueError):
        trim.trim_copy(clip, 5, 2)
