"""Dew's app sweep (0.6 test build 2, 2026-12-08): the backend's small fixes."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_tts_settings_never_wait_for_the_computers_voices(monkeypatch):
    from sprigcast.store import text_to_speech as tts

    started = []
    monkeypatch.setattr(tts, "_SYSTEM_VOICES", None)
    monkeypatch.setattr(tts, "_WARMING", False)
    monkeypatch.setattr(tts.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: started.append(kw)})())
    monkeypatch.setattr(tts, "_read_system_voices", lambda: pytest.fail("read on the window's thread"))
    assert tts.voices_listed() == [("", "Default Voice")] and len(started) == 1
    assert tts.voices_for("system") == [("", "Default Voice")] and len(started) == 1  # one reader, not one each
    monkeypatch.setattr(tts, "_SYSTEM_VOICES", [("v1", "Aria (en-US)")])
    assert tts.voices_listed() == [("", "Default Voice"), ("v1", "Aria (en-US)")]


def test_a_chat_with_no_messages_yet_says_waiting_for_chat():
    from sprigcast.app import names

    for kind in ("chat", "chat_ticker"):
        problem = names.plain_problem("waiting", kind)
        if problem is not None:
            assert problem[0] == "Waiting for chat."
    assert names.plain_problem("waiting", "camera")[0] == "Waiting for the camera to start."


def test_free_space_is_counted_as_explorer_and_settings_count_it(tmp_path, monkeypatch):
    import shutil
    from collections import namedtuple

    from sprigcast.app import doctor

    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: usage(0, 0, 634 * 10**9))
    assert doctor.free_space_gb(tmp_path) == pytest.approx(590.4, abs=0.1)  # as Settings > Recording says


def test_rewards_answer_after_the_window_closed_is_dropped_quietly():
    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import rewards_window

    app = QApplication.instance() or QApplication([])
    owner = QObject()
    runner = rewards_window._Runner(owner)
    import threading

    gate = threading.Event()
    ran = threading.Event()
    real = threading.Thread

    def held(*args, target=None, name=None, **kwargs):
        # threading.Thread is the whole process's while swapped: only the Rewards runner's thread is held, every
        # other one (the render engine closing its sources with args=...) starts as usual (CI 2026-12-11)
        if name != "rewards":
            return real(*args, target=target, name=name, **kwargs)

        def go():
            gate.wait(2)
            target()
            ran.set()
        return real(target=go, name=name, **kwargs)

    rewards_window.threading.Thread = held
    try:
        runner(lambda: 1, lambda *_: None)
        import shiboken6

        shiboken6.delete(runner)  # the window (and its runner) gone while the place still answers
        gate.set()
        assert ran.wait(3)  # no error in the thread
    finally:
        rewards_window.threading.Thread = real
    app.processEvents()
