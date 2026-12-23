"""All the Numbers (Ctrl+Shift+S): the This PC and Picture cards, Each Place, Copy Numbers."""

import os
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app.stats_panel import HISTORY_S, StatsPanel  # noqa: E402
from sprigcast.core.events import Stats  # noqa: E402


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


class Job:
    def __init__(self, dropped=0, pilot=None, kbps=4500.0):
        self.autopilot = pilot
        self._kbps = kbps
        self._st = dict(frames=1000, dropped=dropped, dropped_pct=100 * dropped / (1000 + dropped), encode_ms=4.0,
                        budget_ms=16.7, network_pct=1.0, longest_stall_s=0.2, megabytes=2700.0, backlog_s=0.3,
                        size="1280×720", fps=60)

    def stats(self):
        return self._st

    def measure_kbps(self):
        return self._kbps


def test_numbers_and_places(qapp, tmp_path: Path):
    panel = StatsPanel()
    for i in range(40):
        panel.remember(cpu=10 + i, frame_ms=5.0)
    assert len(panel.frame_history) == HISTORY_S and len(panel.cpu_history) == HISTORY_S // 2
    pilot = NS(current_kbps=2600, target_kbps=3000, steps_down=1, lowered=True)
    outputs = [("Twitch", Job(), "twitch"), ("TikTok", Job(12, pilot), "tiktok"), ("Recording", Job(kbps=12000))]
    canvas = NS(width=1920, height=1080)
    panel.refresh(Stats(fps=60, render_ms=10.2, dropped_ticks=0, readbacks=2), outputs, tmp_path,
                  resources={"cpu": 34.0, "ram_mb": 1210.0}, word="Smooth", clock="Live 1:24:08", canvas=canvas,
                  drawing_fps=60)
    assert panel.status.text() == "Smooth · Live 1:24:08"
    assert panel.pc.values["SprigCast CPU"].text() == "34%"
    assert panel.pc.values["SprigCast Memory"].text() == "1.2 GB"
    assert panel.picture.values["Render"].text() == "10.2 ms of 16.7"
    assert panel.picture.note.text() == "1920×1080 · 60 fps"
    rows = [r for r in panel.rows if not r.isHidden()]
    assert [r.name.text() for r in rows] == ["Twitch", "TikTok", "Recording"]
    assert rows[0].cells[3].text() == "4,500 kbps"
    assert rows[1].cells[3].text() == "Auto-Pilot 2,600"
    assert rows[2].cells[1].text() == "—"  # a recording has no send buffer
    assert rows[2].cells[2].text() == "1% Disk" and rows[0].cells[2].text() == "1%"
    assert panel.none.isHidden()
    assert "TikTok (1280×720 at 60 fps)" in panel.text_now and "Live 1:24:08" in panel.text_now
    panel.copy_numbers()
    from PySide6.QtGui import QGuiApplication

    assert QGuiApplication.clipboard().text() == panel.text_now


def test_nothing_going_out(qapp, tmp_path: Path):
    panel = StatsPanel()
    panel.refresh(None, [], tmp_path)
    assert not panel.none.isHidden()
    assert panel.picture.values["Encoding per Frame"].text() == "—"
    assert panel.picture.values["Render"].text() == "—"
