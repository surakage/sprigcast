"""app/art_fetch.py: a game's big pictures come when it's added, wait while live, and are tried again without internet."""
from __future__ import annotations

import errno
import json
import threading
import time
import urllib.error

import pytest
from PySide6.QtWidgets import QApplication

from sprigcast import art_packs
from sprigcast.app import art_fetch


@pytest.fixture()
def away(tmp_path, monkeypatch):
    """A build without the pictures: packs.json only."""
    QApplication.instance() or QApplication([])
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "packs.json").write_text(json.dumps(
        {p: {"file": f"{p}-aa.zip", "size": 12_000_000, "sha256": "", "url": ""} for p in art_packs.PACKS}))
    monkeypatch.setattr(art_packs, "ASSETS", assets)
    monkeypatch.setattr(art_packs, "home", lambda: tmp_path / "art")
    monkeypatch.setattr(art_packs, "asked", [])
    got = []

    def fetch(pack, progress, _cancel):
        got.append(pack)
        progress(5_000_000, 12_000_000)
        for name in art_packs.PACKS[pack][0]:
            (art_packs.home() / f"{pack}-aa" / name).mkdir(parents=True)
    monkeypatch.setattr(art_packs, "fetch", fetch)
    return got


@pytest.fixture()
def fetcher(away):
    live = []
    one = art_fetch.ArtFetcher(busy=lambda: bool(live))
    one.live = live
    yield one
    one.close()


def until(true, seconds=5.0):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.002)
    assert true()


def test_adding_a_game_fetches_what_it_draws_from_and_tells_the_games(fetcher, away, monkeypatch):
    told = []
    monkeypatch.setattr(art_packs, "_ready", {("a", "b"): lambda pack: told.append((pack, threading.current_thread()))})
    art_packs.added("picture_peek")
    until(lambda: not art_packs.needed_by("picture_peek") and len(told) == 2)
    assert sorted(away) == ["picture_peek", "pond_cast"]
    assert all(thread is threading.main_thread() for _pack, thread in told)
    assert fetcher.status("picture_peek") == ""


def test_a_plugin_without_big_pictures_asks_for_nothing(fetcher, away):
    art_packs.added("countdown")
    QApplication.processEvents()
    assert away == [] and fetcher.status("countdown") == ""


def test_live_holds_an_updates_pictures_but_not_a_game_just_added(fetcher, away):
    fetcher.live.append(1)
    fetcher.want("pond_cast")
    for _ in range(20):
        QApplication.processEvents()
    assert away == [] and fetcher.status("pond_cast") == "Gets its pictures once you stop."
    art_packs.added("critter_catch")
    until(lambda: not art_packs.needed_by("critter_catch"))
    until(lambda: not fetcher._getting)
    assert away == ["critters"]


def test_without_internet_it_says_so_and_tries_again(fetcher, away, monkeypatch):
    good, tries = art_packs.fetch, []

    def fetch(pack, progress, cancel):
        tries.append(pack)
        if len(tries) < 3:
            raise urllib.error.URLError("no route")
        good(pack, progress, cancel)
    monkeypatch.setattr(art_packs, "fetch", fetch)
    said = []
    fetcher.changed.connect(lambda: said.append(fetcher.status("pond_cast")))
    monkeypatch.setattr(art_fetch, "AGAIN_S", (0, 0))
    art_packs.added("pond_cast")
    until(lambda: not art_packs.needed_by("pond_cast"))
    assert len(tries) == 3 and "Its pictures need internet. SprigCast will try again." in said


def test_one_that_cant_come_never_holds_the_others(fetcher, away, monkeypatch):
    good = art_packs.fetch

    def fetch(pack, progress, cancel):
        if pack == "pond_cast":
            raise urllib.error.HTTPError("", 404, "Not Found", {}, None)
        good(pack, progress, cancel)
    monkeypatch.setattr(art_packs, "fetch", fetch)
    for game in ("pond_cast", "critter_catch", "picture_peek"):
        fetcher.want(game)
    until(lambda: art_packs.have("critters") and art_packs.have("picture_peek"))
    until(lambda: not fetcher._getting)
    assert fetcher.status("pond_cast") == "Couldn't get its pictures. SprigCast will try again."


def test_what_a_failed_try_says():
    assert "internet" in art_fetch.why(TimeoutError()) and "internet" in art_fetch.why(ConnectionResetError())
    assert "full" in art_fetch.why(OSError(errno.ENOSPC, "No space left"))
    assert art_fetch.why(ValueError("wrong hash")).startswith("Couldn't")


def test_the_store_card_says_how_far_and_then_its_own_words_again(fetcher, away, tmp_path, monkeypatch):
    from sprigcast import plugin_store
    from sprigcast.app import plugin_store_page as psp
    from sprigcast.plugins import PluginReport

    hold = threading.Event()
    good = art_packs.fetch

    def fetch(pack, progress, cancel):
        progress(5_000_000, 12_000_000)
        hold.wait(5)
        good(pack, progress, cancel)
    monkeypatch.setattr(art_packs, "fetch", fetch)
    page = psp.PluginStorePage(tmp_path / "plugins", PluginReport(), cards=True)
    page.finish()
    peek = next(p for p in plugin_store.catalog() if p.id == "pond_cast")
    page.install(peek)
    note = page.rows["pond_cast"].note
    until(lambda: note.text() == "Getting its pictures: 5 of 12 MB")
    hold.set()
    until(lambda: note.text().startswith("Added."))
    assert page.rows["critter_catch"].note.isHidden()


def test_pond_cast_forgets_what_it_drew_without_its_pictures():
    from sprigcast.store import pond_cast as pc

    keepers = [pc._SCENES, pc._BASES, pc._ROUND]
    for kept in keepers:
        kept[("painted",)] = object()
    art_packs.tell("pond_cast")
    assert not any(("painted",) in kept for kept in keepers)
