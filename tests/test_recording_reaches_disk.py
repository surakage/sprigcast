"""A recording cut short (a crash, a power cut, a desktop session ending under SprigCast) loses a moment, not
the last seconds: an MKV held up to 5 s of packets in memory (sim PC, sign-out while recording, 2026-11-28)."""
import shutil

import av
import numpy as np

from sprigcast.output.recorder import CONTAINERS, muxing_options
from sprigcast.output.replay import MKV_CLUSTER_MS
from sprigcast.output.replay import FRAGMENTED


def test_options_per_container():
    assert muxing_options("mkv") == {"flush_packets": "1", "cluster_time_limit": str(MKV_CLUSTER_MS)}
    assert muxing_options("mp4") == {"flush_packets": "1", "movflags": FRAGMENTED}
    assert muxing_options("flv") == {"flush_packets": "1"}
    assert MKV_CLUSTER_MS <= 1000


def test_an_mkv_that_is_never_closed_keeps_all_but_the_last_second(tmp_path):
    path, fps, frames = tmp_path / "cut.mkv", 30, 150
    out = av.open(str(path), "w", format=CONTAINERS["mkv"], options=muxing_options("mkv"))
    video = out.add_stream("libx264", rate=fps)
    video.width, video.height, video.pix_fmt = 320, 180, "yuv420p"
    video.options = {"preset": "ultrafast", "tune": "zerolatency", "g": "15"}
    picture = np.zeros((180, 320, 3), dtype=np.uint8)
    for i in range(frames):
        picture[:, :, 0] = i
        for packet in video.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")):
            out.mux(packet)
    cut = tmp_path / "as-left-on-disk.mkv"
    shutil.copy(path, cut)  # what is on disk while the recording is still open
    out.close()
    with av.open(str(cut)) as left:
        kept = sum(1 for packet in left.demux(video=0) if packet.size)
    assert kept >= frames - fps - 15  # a second at most (and the keyframe gap) is missing, not five
