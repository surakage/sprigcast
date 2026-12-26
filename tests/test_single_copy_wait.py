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


def test_a_window_hidden_by_another_app_is_shown_again():
    """Dew, build 4: something outside SprigCast hid the window at Windows level; opening SprigCast again logged
    "that window comes forward" but Qt thought it was showing, so nothing came back. Windows is asked itself."""
    from sprigcast.app.single_instance import _show_if_hidden_by_windows

    class Window:
        def winId(self):
            return 4242

    class User32:
        def __init__(self, visible):
            self.visible, self.shown = visible, []

        def IsWindowVisible(self, hwnd):
            return self.visible

        def ShowWindow(self, hwnd, how):
            self.shown.append((hwnd, how))

    hidden = User32(False)
    assert _show_if_hidden_by_windows(Window(), hidden) and hidden.shown == [(4242, 5)]
    showing = User32(True)
    assert not _show_if_hidden_by_windows(Window(), showing) and showing.shown == []


def test_the_hidden_watch_shows_the_window_after_two_misses():
    """Dew, build 4: the window kept disappearing with no tray icon to bring it back. Qt says shown, Windows says
    hidden, twice in a row: shown again. Minimised or hidden by SprigCast itself: left alone."""
    from sprigcast.app.single_instance import HiddenWatch

    class Window:
        visible, minimized = True, False

        def isVisible(self):
            return self.visible

        def isMinimized(self):
            return self.minimized

        def winId(self):
            return 77

    class User32:
        visible, shown = False, 0

        def IsWindowVisible(self, hwnd):
            return self.visible

        def ShowWindow(self, hwnd, how):
            self.shown += 1

    window, user32 = Window(), User32()
    watch = HiddenWatch(window, user32)
    assert not watch.check() and user32.shown == 0  # once could be a moment between hide and show
    assert watch.check() and user32.shown == 1
    window.minimized = True
    assert not watch.check() and not watch.check() and user32.shown == 1
    window.minimized, window.visible = False, False  # hidden to the tray by SprigCast: Qt knows
    assert not watch.check() and not watch.check() and user32.shown == 1
