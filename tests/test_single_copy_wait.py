"""A launch that finds SprigCast still starting waits for it instead of opening a second copy (tester PC 2026-11-22)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtCore")

from sprigcast.app import single_instance  # noqa: E402


def test_waits_until_the_starting_copy_answers():
    answers = iter([False, False, False, True])  # listening only from the fourth try
    waited = []
    assert single_instance.wait_for_first_copy(lambda: next(answers), lambda ms: waited.append(ms) or False)
    assert waited == [500, 500, 500, single_instance.ENDED_CHECK_MS]  # answered, and still running


def test_opens_when_the_other_copy_closes_meanwhile():
    # Settings' Restart now: the old copy stops listening, then lets go of the mutex as it ends
    assert not single_instance.wait_for_first_copy(lambda: False, lambda ms: True)


def test_opens_anyway_when_the_other_copy_never_answers():
    assert not single_instance.wait_for_first_copy(lambda: False, lambda ms: False, longest_s=0.0)


def test_off_windows_a_lock_file_says_who_is_first(monkeypatch, tmp_path):
    import os

    from PySide6.QtCore import QLockFile

    monkeypatch.setattr(single_instance.sys, "platform", "linux")
    monkeypatch.setattr(single_instance, "_lock", None)
    name = f"SprigCastLockTest{os.getpid()}"
    held = QLockFile(single_instance.lock_path(name))
    assert held.tryLock(0)  # the copy that's running (or closing)
    try:
        assert not single_instance.claim(name)
        assert not single_instance._wait_turn(50)
        held.unlock()  # it ended
        assert single_instance._wait_turn(500)
    finally:
        single_instance._lock.unlock()
        monkeypatch.setattr(single_instance, "_lock", None)


def test_a_copy_that_takes_the_call_but_never_answers_is_waited_for():
    """Row 109: closed a moment ago, still finishing. The launch waits for it to end, then opens."""
    single_instance.last_silent = False

    def silent() -> bool:
        single_instance.last_silent = True
        return False

    turns = iter([False, False, True])
    said = []
    assert not single_instance.wait_for_first_copy(silent, lambda ms: next(turns),
                                                   waiting=lambda: said.append(single_instance.last_silent))
    assert said == [True, True]


def test_a_copy_that_stays_silent_and_never_ends_is_not_opened_beside():
    def silent() -> bool:
        single_instance.last_silent = True
        return False

    assert single_instance.wait_for_first_copy(silent, lambda ms: False, longest_s=0.0)


def test_waiting_is_said_while_the_other_copy_starts():
    answers = iter([False, False, True])
    said = []
    assert single_instance.wait_for_first_copy(lambda: next(answers), lambda ms: False, waiting=lambda: said.append(1))
    assert said == [1, 1]


def test_the_cards_fit_their_words():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.starting import WIDTH, StartingCard

    QApplication.instance() or QApplication([])
    plain = StartingCard()
    long = StartingCard(None, "SprigCast is still starting", "It opens by itself. Please wait")
    closing = StartingCard(None, "SprigCast is still closing", "It opens again by itself. Please wait")
    told = StartingCard(None, "SprigCast is already open", "It only runs once. Its window is in front.", dots=False,
                        ok=True)
    assert plain.width() == WIDTH and long.width() >= WIDTH and closing.width() >= WIDTH
    assert told.ok_button is not None and told.ok_button.geometry().right() < told.width()
    for card in (plain, long, closing, told):
        card.done()


def test_the_splash_shows_slothbloom_then_sprigcast_and_waits_its_six_seconds():
    # user 2026-12-22: "a splash screen showing the slothbloom logo for 3 secs then the sprigcast logo for 3 secs",
    # with a catch phrase under each
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.starting import EACH_S, SplashCard

    app = QApplication.instance() or QApplication([])
    card = SplashCard(None)
    card.show()
    assert card._step == 0 and card._sloth is not None  # the SlothBloom logo ships with the app
    card._began -= EACH_S + 0.1
    card.tick()
    assert card._step == 1
    card.done()  # the window is up before the 6 s are over: the splash stays until then
    assert card.isVisible() and card._closing
    card._began -= EACH_S
    card.tick()
    app.processEvents()
    assert not card.isVisible()
