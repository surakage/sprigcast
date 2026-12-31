"""Overlay: Hide, Chat Only (user 2026-12-30 "for slower computers it can be for chat only"): Pond Cast, Word Bloom,
Letter Race and Critter Bingo draw nothing and play no sounds, and chat gets the whole game."""

import random
import time
from types import SimpleNamespace

import pytest

from sprigcast.core import showing

HIDE = {"on_screen": showing.CHAT}


def _plugins():
    from sprigcast.store import critter_bingo, letter_race, pond_cast, word_bloom

    return ((pond_cast, pond_cast.PondCastSource), (word_bloom, word_bloom.WordBloomSource),
            (letter_race, letter_race.LetterRaceSource), (critter_bingo, critter_bingo.CritterBingoSource))


@pytest.fixture()
def said(monkeypatch):
    from sprigcast import chat_bot

    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, *a, **k: lines.append(text))
    monkeypatch.setattr(chat_bot, "reward", lambda key, amount, *a, **k: amount)
    return lines


@pytest.fixture()
def bingo(monkeypatch, said):
    from sprigcast.store import critter_bingo as cb

    kept = (dict(cb.GAME), dict(cb._SETTINGS), list(cb._SEEN), dict(cb.CHAT))
    monkeypatch.setattr(cb, "read_chat", lambda settings, now: None)
    yield cb
    for old, into in zip(kept[:2], (cb.GAME, cb._SETTINGS)):
        into.clear()
        into.update(old)
    cb._SEEN[:] = kept[2]
    cb.CHAT.update(kept[3])
    cb.CHAT["players"].clear()


def _api(cls, **more):
    return SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind=cls.kind, settings={**HIDE, **more})]))


def test_the_games_show_unless_they_are_set_to_chat_only():
    for _module, cls in _plugins():
        assert cls.defaults["on_screen"] == showing.STAY and not showing.chat_only(cls.defaults)
        assert cls.choices["on_screen"] == [("stay", "Show"), ("chat", "Hide, Chat Only")]
        assert cls.labels["on_screen"] == "Overlay" and "on_screen" in dict(cls.steps)["Quick Start"]


def test_chat_only_paints_nothing_and_is_silent(monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    for module, cls in _plugins():
        for name in ("paint", "paint_board"):
            if hasattr(module, name):
                monkeypatch.setattr(module, name, lambda *a, **k: pytest.fail(f"{module.KIND} painted"))
        source = cls("one", {**cls.defaults, **HIDE, "music": True})
        first = source.video_frame()
        assert first is not None and not first.any(), module.KIND  # one clear picture, then nothing new
        assert [source.video_frame() for _ in range(3)] == [None] * 3
        cues = getattr(getattr(module, "GAME", None), "cues", None)
        if cues is not None:
            module.GAME.cue("find")
        elif hasattr(module, "_cue"):
            module._cue("call")
        assert not source.read_block(480).any() and not source._playing, module.KIND
        # (idle_life off: a fish jumping on the quiet pond at just this moment is a new sound, not one kept for later)
        source.update({**cls.defaults, **HIDE, "on_screen": showing.STAY, "idle_life": False})
        assert not showing.chat_only(source.settings) and not source.read_block(480).any()  # nor made up for later


def test_word_bloom_says_what_the_card_would_show(monkeypatch, said):
    from sprigcast import word_bloom as wb
    from sprigcast.store import word_bloom as plugin

    monkeypatch.setattr(plugin, "BOOK", wb.Book())
    monkeypatch.setattr(plugin.BOOK, "save", lambda *a: None, raising=False)
    monkeypatch.setattr(plugin, "GAME", wb.Game(random.Random(4)))
    monkeypatch.setattr(plugin, "_blocked", lambda: set())
    monkeypatch.setattr(plugin, "live_for_viewers", lambda: 1.0)
    monkeypatch.setattr(plugin, "FEED", SimpleNamespace(version=1, snapshot=lambda: (1, [])))
    monkeypatch.setattr(plugin, "_STATE", {"held": False, "seen": None, "version": -1, "mixed": 0.0, "settings": {}})
    settings = plugin._settings_of(_api(plugin.WordBloomSource, say_levels=False, daily_bloom=False))
    assert settings["say_levels"]  # chat is all there is
    plugin.tick(settings, 0.0)
    level = plugin.GAME.level
    assert "Type any word" in said[-1] and len(level.hiddens) == 1
    plugin.command("!bloom", "Fern", "twitch:1", "twitch", False, settings, 1.0)
    assert " Left: " in said[-1] and "letters" in said[-1] and "seconds to go" in said[-1]
    assert plugin.extension_boost("twitch:1", "Fern", "hint", 1.0) == (False, "No level is being played right now.")
    plugin._STATE["settings"] = settings
    assert plugin.extension_boost("twitch:1", "Fern", "hint", 1.0)[0]
    assert "_" in said[-1].rpartition("(")[2]  # the letter that showed on the card, in its place in the word
    now = 1.0
    while level.hiddens and now < level.ends - 5:
        now += 1.0
        plugin.tick(settings, now)
    assert "a hidden petal opened!" in said[-1] and " ".join(c.upper() for c in level.letters) in said[-1]
    lines = len(said)
    plugin._say_unseen(level, 1, 0, {**settings, "on_screen": showing.STAY})
    assert len(said) == lines  # with the card showing, chat isn't told


def test_pond_cast_goes_on_in_chat_and_sells_no_pranks(monkeypatch, said, tmp_path):
    from sprigcast.store import pond_cast as pc

    settings = {**pc.PondCastSource.defaults, **HIDE, "fights": False}
    pond = pc.pg.Pond(random.Random(3))
    monkeypatch.setattr(pc, "POND", pond)
    monkeypatch.setattr(pc, "_landed", lambda cast, s: said.append(f"caught {cast['key']}"))
    monkeypatch.setattr(pc, "_old_books", lambda: None)
    monkeypatch.setattr(pc, "daily_said", lambda *a: None)
    monkeypatch.setattr(pc, "READER", SimpleNamespace(new=lambda *a: [], reset=lambda: None))
    monkeypatch.setattr(pc.sg, "live_now", lambda: True)
    for n in range(3):
        assert pond.cast(f"twitch:{n}", f"V{n}", "twitch", 0.0, settings, paid=True) == "cast"
    second = 0
    while sum(line.startswith("caught") for line in said) < 3 and second < 60:
        second += 1
        pc.tick(settings, float(second))
    assert second <= 3 * (pc.pg.CAST_S + pc.pg.BITE_S[1] / 0.7 + 3)  # no seven seconds of a catch card in between
    monkeypatch.setattr(pc, "_STATE", dict(pc._STATE, sheet=None, prank=None))
    pc._show(1.0, {"kind": "book", "rows": ()}, settings)
    assert pc._STATE["sheet"] is None
    offered = {row[0] for row in pc.extension_boosts(settings)}
    assert "frenzy" in offered and not {"prank_splash", "prank_fish"} & offered
    assert not pc.bits_event("twitch:1", "Fern", "prank_fish", settings, 1.0)[0]  # kept for them, not used up
    assert {"prank_splash", "prank_fish"} <= {row[0] for row in pc.extension_boosts({**settings, "on_screen": "stay"})}


def test_letter_race_says_its_rounds(monkeypatch, said):
    from sprigcast.store import letter_race as lr

    seen = []
    monkeypatch.setattr(lr, "tick", lambda settings, now: seen.append(settings))
    lr.lw.load()  # a worker reads the answers at the first look, and the game is looked at from the next one on
    lr.look_now(_api(lr.LetterRaceSource, say_rounds=False))
    assert seen[0]["say_rounds"] is True


def test_bingo_is_called_in_chat_with_its_board_away(bingo, said, monkeypatch):
    monkeypatch.setattr(bingo, "live_for_viewers", lambda: None)
    api = _api(bingo.CritterBingoSource, call_s=5, say_chat=False, again=True, again_s=15)
    now = time.monotonic()
    bingo._SEEN[0] = float("-inf")  # nothing has drawn it
    bingo.tick(api, now)
    assert bingo.start(None, now) == ""
    for second in range(1, 60):
        bingo.tick(api, now + second)
    calls = [line for line in said if line.startswith("Critter Bingo called: ")]
    assert len(bingo.GAME["called"]) >= 8 and len(calls) == len(bingo.GAME["called"]) // 4
    assert "?" not in calls[0] and "Type !bingo" in calls[0] and calls[0].count(",") == 3
    bingo.end(now + 60, "test")
    game = bingo.GAME["round"]
    bingo.tick(api, now + 90)
    assert bingo.GAME["round"] == game  # off air it doesn't start again by itself
    monkeypatch.setattr(bingo, "live_for_viewers", lambda: 1.0)
    bingo.tick(api, now + 91)
    assert bingo.GAME["round"] != game
