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


def test_every_plugins_test_shows_something():
    """(Dew, build 15) Doodle Patch's Test looked as if it did nothing: every pick showed the same card, still. A pick
    always has a picture, and a plugin with several shows more than one, or plays it moving (Source.film)."""
    import importlib
    import pkgutil

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast import store
    from sprigcast.app.source_preview import _as_rgba, has_sample
    from sprigcast.core.source import Source

    blank, same, seen = [], [], 0
    for info in pkgutil.iter_modules(store.__path__):
        module = importlib.import_module(f"sprigcast.store.{info.name}")
        for cls in list(vars(module).values()):
            if not (isinstance(cls, type) and cls.__module__ == module.__name__ and issubclass(cls, Source)
                    and has_sample(cls)):
                continue
            events = cls.simulations(dict(cls.defaults))
            picks = [pick for pick, _label, _platform in events]
            pictures = {pick: _as_rgba(cls, dict(cls.defaults), pick, wait=True) for pick in picks}
            seen += len(picks)
            blank += [(info.name, pick) for pick, picture in pictures.items() if picture is None]
            # (the same event on another platform may look the same)
            if len({label for _pick, label, _platform in events}) > 1 and len({p.tobytes() for p in pictures.values() if p is not None}) < 2 \
                    and cls.film(dict(cls.defaults), picks[0]) is None:
                same.append(info.name)
    assert seen > 40 and not blank and not same


def test_a_still_test_is_gone_for_a_moment_first():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.phone_camera import LiveView
    from sprigcast.app.source_preview import SampleGrab

    view = LiveView("x", SampleGrab(Fake))
    view.play(5.0)
    looks = {}
    for after in (0.1, 0.5, 2.0, 4.9):
        view._play_at -= after
        looks[after] = view._play_look()[0]
        view._play_at += after
    assert looks[0.1] == 0.0 and 0 < looks[0.5] < 1 and looks[2.0] == 1.0 and looks[4.9] < 0.5
    view.fetch.film = object()  # one that moves by itself starts right away
    view._play_at -= 0.1
    assert view._play_look()[0] > 0.0
    view._play_timer.stop()


def test_death_counts_test_flips_the_number_once_or_three_times():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.store.death_count import DeathCountSource

    for pick, last in (("death", 8), ("many", 10)):
        film = DeathCountSource.film({"count": 7}, pick)
        shown = []
        for step in range(int(film.seconds / 0.05)):
            assert film.picture(step * 0.05).width()
            number = film.source._showing(film.job, step * 0.05)
            if not shown or shown[-1] != number:
                shown.append(number)
        assert shown == list(range(7, last + 1))


def test_tests_that_belong_to_no_place_have_no_empty_title_row():
    """(Aster, build 16) Tier Vote's two tests have no place: its Test menu began with an empty title row."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.source_preview import simulate_button

    button = simulate_button([("start", "Start a Vote", ""), ("end", "End the Vote", "")], lambda _id: None)
    assert [a.text() for a in button.sim_menu.actions()] == ["Start a Vote", "End the Vote"]
