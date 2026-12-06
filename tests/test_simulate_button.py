"""(user 2026-12-05) "a test button to just preview how it would look with filled in test data ... make it an icon
button at the side": the Preview card's Simulate icon lists a plugin's made-up events by platform, and a pick paints
the Preview with that event for a few seconds."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


class Fake:
    kind = "fake_alerts"
    defaults = {"text_color": "#ffffff"}

    @classmethod
    def simulations(cls, settings):
        return [("twitch:follow", "Follow", "twitch"), ("twitch:raid", "Raid", "twitch"),
                ("youtube:member", "Member", "youtube"), ("kick:follow", "Follow", "kick")]

    @classmethod
    def sample(cls, settings, detail=1.0, simulation=None):
        import numpy as np

        out = np.zeros((4, 4, 4), np.uint8)
        out[..., 3] = 255
        out[..., 0] = 200 if simulation == "twitch:raid" else 10
        return out


def test_simulate_lists_events_by_platform_and_paints_one():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.source_preview import SampleGrab, simulate_button, simulations_of

    sims = simulations_of(Fake, {})
    assert [s[0] for s in sims][:2] == ["twitch:follow", "twitch:raid"]
    grab = SampleGrab(Fake)
    button = simulate_button(sims, grab.simulate)
    texts = [a.text() for a in button.sim_menu.actions()]
    assert texts == ["TWITCH", "Follow", "Raid", "YOUTUBE", "Member", "KICK", "Follow"]
    got = []
    grab.show({})
    grab("x", got.append, False, 0)
    button.sim_menu.actions()[2].trigger()  # Twitch Raid
    grab("x", got.append, False, 0)
    mid = lambda f: f[f.shape[0] // 2, f.shape[1] // 2, 0]  # the sample sits inside a clear margin
    assert mid(got[0]) == 10 and mid(got[1]) == 200
    grab._simulate_until = 0  # its few seconds are up: the plain sample again
    grab("x", got.append, False, 0)
    assert mid(got[2]) == 10


def test_no_simulations_no_button():
    from sprigcast.app.source_preview import simulations_of

    class Plain:
        defaults = {}

    assert simulations_of(Plain) == []
