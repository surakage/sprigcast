"""Live to several places on a PC that can't make every frame (report SC-QEEB52): said once, with what helps."""

from types import SimpleNamespace

from sprigcast.app import keep_up


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def _place(name, shared=None, fps=30):
    st = SimpleNamespace(name=name, connected=True, fps=fps, shared=shared, short=0, live=0.0)
    st.frames_short = lambda: st.short
    st.live_seconds = lambda: st.live
    return st


def _run(watch, clock, places, seconds, short_per_s, cpu=99.0, step=2.0):
    said = []
    for _ in range(int(seconds / step)):
        clock.t += step
        for _canvas, st in places:
            st.live += step
            st.short += short_per_s * step
        got = watch.feed(places, cpu)
        if got:
            said.append(got)
    return said


def test_three_places_on_one_busy_encoder_are_said_once():
    clock, encoder = Clock(), object()
    places = [("horizontal", _place(n, encoder)) for n in ("YouTube", "Kick", "Twitch")]
    watch = keep_up.KeepUpWatch(clock)
    said = _run(watch, clock, places, 300, short_per_s=3)  # 3 of 30 frames a second never made: 10%
    assert len(said) == 1
    title, detail = said[0]
    assert "keep up with 3 places" in title and "About 10%" in detail and "Turn a place off to free it up" in detail


def test_places_on_their_own_encoders_are_told_to_share_one():
    clock = Clock()
    places = [("horizontal", _place("YouTube")), ("horizontal", _place("Twitch"))]  # one encoder each
    said = _run(keep_up.KeepUpWatch(clock), clock, places, 90, short_per_s=3)
    assert len(said) == 1 and "same size and frame rate" in said[0][1]


def test_nothing_is_said_when_frames_keep_up_or_the_pc_isnt_busy_or_one_place():
    for short, cpu, count in ((0.5, 99.0, 3), (3, 60.0, 3), (3, 99.0, 1)):
        clock, encoder = Clock(), object()
        places = [("horizontal", _place(str(n), encoder)) for n in range(count)]
        assert not _run(keep_up.KeepUpWatch(clock), clock, places, 120, short_per_s=short, cpu=cpu)


def test_one_place_behind_on_its_own_network_doesnt_count_against_the_pc():
    clock, encoder = Clock(), object()
    fine, behind = _place("Twitch", encoder), _place("YouTube", encoder)
    places = [("horizontal", fine), ("horizontal", behind)]
    watch = keep_up.KeepUpWatch(clock)
    for _ in range(60):
        clock.t += 2
        fine.live += 2
        behind.live += 2
        behind.short += 6  # its link fell behind, the encoder made every frame for Twitch
        assert watch.feed(places, 99.0) is None
