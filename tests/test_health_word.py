"""The status word says what a viewer would notice, over several seconds (user 2026-12-03: "i want information
that is fed to streamers using it to be as accurate as possible")."""

from sprigcast.app.health_word import HealthJudge, Second


def _feed(judge, seconds):
    out = None
    for s in seconds:
        out = judge.feed(s)
    return out


def test_a_few_late_frames_while_the_stream_drops_none_is_not_struggling():
    """Mac build 38 (SC-6L7MSM): 56-60 fps with 1-2 late a second, 0 of 69,955 dropped, yet "Struggling"."""
    judge = HealthJudge(settle_s=0)
    calm = [Second(fps=60, target=60, late=1, render_ms=4, live=True, stream_frames=60)] * 8
    burst = [Second(fps=52, target=60, late=9, render_ms=9, live=True, stream_frames=60)]  # a move switch
    word, cause = _feed(judge, calm + burst + calm[:2])
    assert word in ("Smooth", "Busy") and "Struggling" not in word


def test_a_pc_that_keeps_drawing_slow_is_struggling_and_says_why():
    """Ubuntu test PC: 21 of 30 frames a second, for real."""
    judge = HealthJudge(settle_s=0)
    word, cause = _feed(judge, [Second(fps=21, target=30, late=9, render_ms=40)] * 5)
    assert word == "Struggling" and "drawing 21 of 30 frames a second" in cause
    word, _ = judge.feed(Second(fps=21, target=30))  # the start-up second alone never decides
    first = HealthJudge(settle_s=0).feed(Second(fps=10, target=30))
    assert first[0] != "Struggling"


def test_a_stream_dropping_frames_comes_first():
    judge = HealthJudge(settle_s=0)
    word, cause = _feed(judge, [Second(fps=60, target=60, live=True, stream_frames=55, stream_dropped=5)] * 3)
    assert word == "Struggling" and "the stream dropped 15 frames" in cause
    word, cause = HealthJudge(settle_s=0).feed(Second(fps=60, target=60, live=True, reconnecting=True))
    assert word == "Struggling" and "reconnecting" in cause


def test_a_recording_missing_frames_says_so():
    judge = HealthJudge(settle_s=0)
    word, cause = _feed(judge, [Second(fps=60, target=60, recording=True, record_due=60, record_lost=6)] * 3)
    assert word == "Struggling" and "the recording is missing 10%" in cause


def test_struggling_holds_until_five_fine_seconds_in_a_row():
    judge = HealthJudge(settle_s=0)
    _feed(judge, [Second(fps=60, target=60, live=True, stream_frames=50, stream_dropped=10)] * 2)
    assert judge.word == "Struggling"
    fine = Second(fps=60, target=60, live=True, stream_frames=60)
    for _ in range(4):
        assert judge.feed(fine)[0] == "Struggling"
    for _ in range(10):
        word, _ = judge.feed(fine)
    assert word == "Smooth"


def test_late_drawing_while_live_is_busy_not_struggling():
    """Mikedog151, build 39: Struggling several times with 0 stream frames dropped, from late-drawn frames. While live
    or recording only lost frames say Struggling; off air the drawing still can."""
    from sprigcast.app.health_word import HealthJudge, Second

    live, idle = HealthJudge(settle_s=0), HealthJudge(settle_s=0)
    for _ in range(12):
        word, cause = live.feed(Second(fps=18, target=30, late=10, live=True, stream_frames=30))
        idle_word, _ = idle.feed(Second(fps=18, target=30, late=10))
    assert word == "Busy" and "drawing" in cause
    assert idle_word == "Struggling"
    for _ in range(3):
        word, cause = live.feed(Second(fps=30, target=30, live=True, stream_frames=27, stream_dropped=3))
    assert word == "Struggling" and "dropped" in cause


def test_late_frames_alone_are_busy_not_struggling_when_idle():
    """The user's 2018 MacBook, idle at 60 fps: 42 late in 10 s (7%) from start-up and opening Settings said
    Struggling though it drew 57 of 60 a second and nothing was live (2026-12-04)."""
    judge = HealthJudge(settle_s=0)
    word, cause = _feed(judge, [Second(fps=57, target=60, late=5, render_ms=12)] * 10)
    assert word == "Busy" and "late" in cause


def test_a_recordings_first_seconds_are_busy_at_most():
    """PC, build 40 (2026-12-04): Struggling for 1-2 s as a recording started, 4 frames not drawn in time while its
    encoder started and 0 dropped over 124 s."""
    judge = HealthJudge(settle_s=0)
    _feed(judge, [Second(fps=60, target=60)] * 5)
    word, cause = judge.feed(Second(fps=60, target=60, recording=True, record_due=36, record_lost=8,
                                    record_start=True))
    assert word == "Busy" and "recording" in cause
    word, _ = _feed(judge, [Second(fps=60, target=60, recording=True, record_due=120)] * 2)
    assert word in ("Busy", "Smooth")


def test_frames_missed_as_a_recording_starts_never_say_struggling():
    """PC, build 43 (2026-12-05): every recording's first 10 s said Struggling/Busy at 5-11% missing, with 0
    dropped over the whole 2 minutes: the loss was all in the encoder's start."""
    from sprigcast.app.health_word import _level

    start = [Second(fps=60, target=60, recording=True, record_due=60, record_lost=30, record_start=True)] * 2
    after = [Second(fps=60, target=60, recording=True, record_due=60)] * 8
    level, cause = _level(start + after)
    assert level == 1 and "as it started" in cause
    later = [Second(fps=60, target=60, recording=True, record_due=60, record_lost=20)] * 8
    assert _level(start + later)[0] == 2  # loss past the start still says Struggling


def test_a_stopped_recording_says_nothing_of_what_it_missed():
    """PC, build 43: "the recording missed N frames" stayed up to 10 s after the recording stopped."""
    from sprigcast.app.health_word import _level

    seconds = [Second(fps=60, target=60, recording=True, record_due=60, record_lost=5)] * 3
    assert "recording" in _level(seconds)[1]
    stopped = seconds + [Second(fps=60, target=60)]
    assert "recording" not in _level(stopped)[1]
    live = [Second(fps=60, target=60, live=True, stream_frames=60, stream_dropped=5)] * 3
    assert "stream" in _level(live)[1] and "stream" not in _level(live + [Second(fps=60, target=60)])[1]


def test_a_recording_never_misses_more_than_all_of_its_frames():
    """Frames found missing late, after a freeze, said "missing 123% of its frames" (Ubuntu VM, V1 build 5)."""
    from sprigcast.app.health_word import Second, _level

    seconds = [Second(fps=30, target=30, recording=True, record_due=30, record_lost=222 if i == 5 else 0)
               for i in range(6)]
    level, cause = _level(seconds)
    assert "nearly all" in cause and "%" not in cause.split("missing")[1].split("of")[0]
    assert "123" not in cause


def test_a_first_connect_is_not_called_reconnecting():
    """Mac, V1 build 6: "Struggling (the stream is reconnecting)" 0.5 s before the first connect finished."""
    import types

    import pytest

    pytest.importorskip("PySide6.QtWidgets")
    from sprigcast.app.main_window import MainWindow

    def window(streamer):
        session = types.SimpleNamespace(streamers=[("twitch", streamer)])
        return types.SimpleNamespace(streaming=session, recording=None, _out_before={})

    first = types.SimpleNamespace(connected=False, _connected_at=0.0, frames=0, dropped=0, delay_left=lambda: 0.0)
    assert MainWindow._output_second(window(first))["reconnecting"] is False
    lost = types.SimpleNamespace(connected=False, _connected_at=12.0, frames=900, dropped=0, delay_left=lambda: 0.0)
    assert MainWindow._output_second(window(lost))["reconnecting"] is True


def test_one_frame_missed_as_a_recording_starts_is_named_by_count_not_a_big_share():
    """PC, build 42: 1 frame not drawn a third of a second into a recording said "Busy (missing 6%)"."""
    from sprigcast.app.health_word import HealthJudge, Second

    judge = HealthJudge(settle_s=0)
    for _ in range(5):
        judge.feed(Second(fps=60, target=60))
    word, cause = judge.feed(Second(fps=60, target=60, recording=True, record_due=16, record_lost=1))
    assert word == "Busy" and "missed 1 frame " in cause and "%" not in cause


def test_busy_does_not_flap_on_a_steady_trickle_of_late_frames():
    """V1 build 7 on the 2018 MacBook, idle: 4-12 late a 10 s flipped Busy/Smooth ~40 times in 5 minutes."""
    judge = HealthJudge(settle_s=0)
    words = []
    import random

    rnd = random.Random(5)
    for _ in range(300):  # 5 minutes hovering around the Busy line: 4-12 late frames per 10 s
        late = 1 if rnd.random() < 0.75 else 0
        words.append(judge.feed(Second(fps=60, target=60, late=late, render_ms=4))[0])
    flips = sum(1 for a, b in zip(words, words[1:]) if a != b)
    assert flips <= 2, words


def test_busy_lets_go_once_the_late_frames_really_stop():
    judge = HealthJudge(settle_s=0)
    assert _feed(judge, [Second(fps=60, target=60, late=2, render_ms=4)] * 10)[0] == "Busy"
    assert _feed(judge, [Second(fps=60, target=60, late=0, render_ms=4)] * 10)[0] == "Smooth"


def test_late_frames_on_a_barely_used_card_say_what_was_measured():
    """PC, 2026-12-05: "graphics card is behind" at about 12% card use once Streamer.bot's pages started. Said as
    measured, not a guess at whose work went first (Maple, Mac build 9: the guess ~200 times)."""
    word, cause = _feed(HealthJudge(settle_s=0), [Second(fps=59, target=60, late=5, render_ms=3, gpu=12)] * 10)
    assert word == "Busy" and cause == "50 frames drawn late in the last 10 s (the graphics card only 12% used)"
    # a card that's really busy, or no reading at all, keeps the plain words
    _, cause = _feed(HealthJudge(settle_s=0), [Second(fps=59, target=60, late=5, render_ms=3, gpu=90)] * 10)
    assert cause == "50 frames drawn late in the last 10 s"
    _, cause = _feed(HealthJudge(settle_s=0), [Second(fps=59, target=60, late=5, render_ms=3)] * 10)
    assert "another app" not in cause


def test_struggling_from_drawing_holds_until_clearly_better():
    """An Ubuntu VM drawing about 25 of 30 a second flipped Busy/Struggling every 20-30 s (Lichen, 0.6 build 5)."""
    from sprigcast.app.health_word import HealthJudge, Second

    judge = HealthJudge(settle_s=0)
    for _ in range(10):
        word, _ = judge.feed(Second(fps=24.0, target=30.0))
    assert word == "Struggling"
    for _ in range(12):  # 26 a second: past the Struggling bar (25.5) but not clearly better
        word, why = judge.feed(Second(fps=26.0, target=30.0))
    assert word == "Struggling" and "drawing 26 of 30" in why
    for _ in range(12):
        word, _ = judge.feed(Second(fps=28.0, target=30.0))
    assert word == "Busy"


def test_the_first_seconds_after_a_wake_or_start_say_nothing_of_the_drawing():
    """Maple, Mac build 9: "Struggling (drawing 49 of 60 frames a second)" 37 times, 33 just after a wake and 4 at
    start. Then Busy at most; now the drawing alone says nothing for SETTLE_S (the user's PC said Busy in the first
    seconds of 30 of 138 start-ups, gone a moment later), then Struggling if it still can't keep up."""
    from sprigcast.app import health_word

    now = [0.0]
    judge = HealthJudge(clock=lambda: now[0])
    slow = Second(fps=40, target=60)
    words = []
    for _ in range(12):
        now[0] += 1.0
        words.append(judge.feed(slow)[0])
    assert words[:7] == ["Smooth"] * 7 and words[-1] == "Struggling"  # settled at 8 s: still slow
    now[0] += 120.0  # the Mac slept
    word, cause = judge.feed(slow)
    assert word != "Struggling" and len(judge.seconds) == 1  # the window starts over after the wake
    assert health_word.SETTLE_S >= 5


def test_late_frames_with_the_cpu_full_name_the_cpu():
    """An AMD E2-7110 at 95-100% CPU (report 2026-12-13) said "waited on the graphics card while it was only 3%
    used" all stream: the drawing waited for its turn on a full CPU, so that is said instead."""
    word, cause = _feed(HealthJudge(settle_s=0), [Second(fps=59, target=60, late=5, render_ms=3, gpu=3, cpu=97)] * 10)
    assert word == "Busy" and cause == "50 frames drawn late in the last 10 s, with the CPU 97% busy"
    _w, cause = _feed(HealthJudge(settle_s=0), [Second(fps=59, target=60, late=5, render_ms=3, gpu=3, cpu=40)] * 10)
    assert cause == "50 frames drawn late in the last 10 s (the graphics card only 3% used, the CPU 40% busy)"


def test_dropped_frames_name_the_connection_when_picture_waited_to_be_sent():
    """Mikedog151, build 19: a 4 s backlog and 3.2 ms encodes said "(the connection or the encoder)"."""
    from sprigcast.core.systems import MACHINE

    live = dict(fps=30, target=30, live=True, stream_frames=29)
    _w, cause = _feed(HealthJudge(settle_s=0), [Second(**live, stream_dropped=2, stream_backlog=4.0)] * 10)
    assert cause == "the stream dropped 20 frames in the last 10 s (the connection: 4.0 s of picture waiting to be sent)"
    _w, cause = _feed(HealthJudge(settle_s=0), [Second(**live, stream_dropped=2)] * 10)
    assert cause == f"the stream dropped 20 frames in the last 10 s (the encoder or this {MACHINE} couldn't keep up)"
    # New Year live (build 17): TikTok skipped frames to catch up, its waiting picture already small, and it said Busy
    # "the encoder or this PC couldn't keep up" at 22 to 39% CPU
    _w, cause = _feed(HealthJudge(settle_s=0), [Second(**live, stream_dropped=2, stream_backlog=0.4,
                                                       stream_congested=True, stream_places=("TikTok",))] * 10)
    assert cause == ("the stream to TikTok dropped 20 frames in the last 10 s (the connection: it fell behind and "
                     "skips frames to catch up)")


def test_dropped_frames_and_reconnects_name_the_place():
    """Owner, build 19: only TikTok's connection dropped, and the word named no place."""
    live = dict(fps=30, target=30, live=True, stream_frames=29)
    _w, cause = _feed(HealthJudge(settle_s=0), [Second(**live, stream_dropped=2, stream_backlog=4.0,
                                                       stream_places=("TikTok",))] * 10)
    assert cause.startswith("the stream to TikTok dropped 20 frames in the last 10 s (the connection")
    _w, cause = _feed(HealthJudge(settle_s=0), [Second(**live, reconnecting=True,
                                                       reconnecting_places=("Twitch", "TikTok"))] * 3)
    assert cause == "the stream to Twitch and TikTok is reconnecting"


def test_start_up_hitches_say_nothing_but_a_stream_losing_frames_still_does():
    """User's PC, Dec 16-30: "Busy (each frame takes 11.2 ms of its 16.7)" 3-7 s after start, Smooth a second later.
    While settling, what viewers lose still counts."""
    now = [0.0]
    judge = HealthJudge(clock=lambda: now[0])
    words = []
    for _ in range(5):
        now[0] += 1.0
        words.append(judge.feed(Second(fps=55, target=60, late=3, render_ms=11.2))[0])
    assert words == ["Smooth"] * 5
    now[0] += 1.0
    word, cause = judge.feed(Second(fps=60, target=60, live=True, stream_frames=30, stream_dropped=30,
                                    stream_backlog=4.0))
    assert word == "Struggling" and "connection" in cause


def test_the_second_a_recordings_start_reaches_into_counts_as_its_start():
    """PC, build 15: frames missed at 2.5 s, read at 3.04 s, said "Struggling (the recording is missing 6%)"."""
    import types

    from sprigcast.app.main_window import MainWindow

    window = types.SimpleNamespace(streaming=None, _out_before={"rec_s": 2.04, "lost": 0}, recording=None)
    for elapsed, lost, start in ((3.04, 22, True), (4.04, 44, False)):
        window.recording = types.SimpleNamespace(elapsed=elapsed, dropped=lost, eased=0, missed=0,
                                                 recorders=[("horizontal", types.SimpleNamespace(fps=60))])
        out = MainWindow._output_second(window)
        assert out["record_lost"] == 22 and out["record_start"] is start
