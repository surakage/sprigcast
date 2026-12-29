"""One place says how much the computer can carry, and the parts that do less on a slower one ask it."""

import re
from pathlib import Path

import pytest

import sprigcast
from sprigcast.app import lowend
from sprigcast.core import engine_level

STRONG = lowend.PcFacts(16, 32.0, "h264_nvenc")
MIDDLE = lowend.PcFacts(8, 16.0, "h264_nvenc")
WEAK = lowend.PcFacts(4, 3.5, "libx264")


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv("SPRIGCAST_LEVEL", raising=False)
    monkeypatch.setattr(engine_level, "_said", "")


@pytest.mark.parametrize("facts, wanted", [(STRONG, "best"), (MIDDLE, "balanced"), (WEAK, "light")])
def test_the_level_follows_the_computer(monkeypatch, facts, wanted):
    monkeypatch.setattr(lowend, "pc_facts", lambda codec="": facts)
    monkeypatch.setattr(lowend, "_WEAK", {"it": lowend.weak_reasons(facts)})
    assert engine_level.level(facts.codec) == wanted
    assert engine_level.light() is (wanted == "light")
    assert engine_level.level() == ("light" if wanted == "light" else "balanced")  # before the encoder is known


def test_a_level_asked_for_counts_everywhere(monkeypatch):
    monkeypatch.setattr(lowend, "_WEAK", {"it": []})
    monkeypatch.setenv("SPRIGCAST_LEVEL", "light")
    assert engine_level.level("h264_nvenc") == "light" and engine_level.light()
    monkeypatch.setattr(lowend, "_WEAK", {"it": ["4 CPU threads"]})
    monkeypatch.setenv("SPRIGCAST_LEVEL", "best")
    assert engine_level.level() == "best" and not engine_level.light()
    monkeypatch.setenv("SPRIGCAST_LEVEL", "turbo")  # no such level: the computer's own
    assert engine_level.light()


def test_it_is_said_once_with_what_it_was_judged_by(monkeypatch, caplog):
    monkeypatch.setattr(lowend, "pc_facts", lambda codec="": WEAK)
    monkeypatch.setattr(lowend, "_WEAK", {"it": lowend.weak_reasons(WEAK)})
    with caplog.at_level("INFO"):
        engine_level.say("libx264")
        engine_level.say("libx264")
    lines = [r.message for r in caplog.records if "Sapwood engine" in r.message]
    assert len(lines) == 1 and "light" in lines[0] and "4 CPU threads" in lines[0]


def test_a_computer_that_cant_be_read_isnt_called_light(monkeypatch):
    monkeypatch.setattr(lowend, "weak_now", lambda: 1 / 0)
    assert engine_level.light() is False


def test_the_parts_ask_here_and_not_for_themselves():
    """New parts too: only the reasons shown to the streamer (Garden Check), and Chat Walkers, whose file also runs
    on older SprigCasts, read lowend.weak_now themselves (the same answer)."""
    root = Path(sprigcast.__file__).parent
    asking = {p.relative_to(root).as_posix() for p in root.rglob("*.py")
              if re.search(r"lowend\.weak_now\(\)", p.read_text(encoding="utf-8"))}
    assert asking == {"core/engine_level.py", "app/main_window.py", "store/chat_walkers.py"}


def test_the_short_test_is_quick_and_only_said(monkeypatch, caplog):
    monkeypatch.delenv("SPRIGCAST_NO_SHORT_TEST", raising=False)
    sort_ms, copy = engine_level.short_test()
    assert 0 < sort_ms < 5000 and copy > 0
    with caplog.at_level("INFO"):
        engine_level.say_test()
        monkeypatch.setenv("SPRIGCAST_NO_SHORT_TEST", "1")
        engine_level.say_test()
    assert [r.message.split(":")[1] for r in caplog.records] == [" short test"]
