"""The Critter Catch window (user 2026-12-25) and its facts (critter_book): the guide, each viewer's catches, controls."""
import json
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from sprigcast import critter_book, partners
from sprigcast.core.scene import Canvas, SceneCollection, SourceConfig


@pytest.fixture
def cc(tmp_path, monkeypatch):
    from sprigcast.core.source import source_class
    from sprigcast.store import critter_catch as cc

    monkeypatch.setattr(critter_book, "game", lambda: cc)
    assert source_class(critter_book.KIND) is not None
    monkeypatch.setattr(cc, "JOURNAL", cc.Journal(tmp_path / "catch.json"))
    monkeypatch.setattr(cc, "STATE", cc.State())
    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(tmp_path / "partners.json"))
    now = time.time()
    cc.JOURNAL.record("twitch:1", "Fern", cc.find("Cinderpup"), False, now, 9)
    cc.JOURNAL.record("twitch:1", "Fern", cc.find("Terracolossus"), True, now, 41)
    cc.JOURNAL.record("kick:2", "Moss", cc.find("Cinderpup"), False, now, 5)
    cc.JOURNAL.record("test:you", "Test", cc.find("Moplet"), False, now, 5)
    partners.PARTNERS.choose_starter("twitch:1", "Fern", 4)
    partners.PARTNERS.choose_starter("youtube:3", "Pebble", 7)
    return cc


@pytest.fixture
def window(cc):
    from PySide6.QtWidgets import QApplication, QWidget

    from sprigcast.app.critter_window import CritterWindow

    app = QApplication.instance() or QApplication([])
    main = QWidget()
    main.collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                                      sources=[SourceConfig(id="c", kind="critter_catch", name="Critter Catch")])
    made = CritterWindow(main)
    made.show()
    app.processEvents()
    yield made
    made.close()
    made.deleteLater()
    main.deleteLater()


def test_the_guide_has_every_critter_with_its_facts_and_picture():
    rows = critter_book.entries()
    assert [r["num"] for r in rows] == list(range(1, 152))
    for row in rows:
        assert row["entry"] and row["home"] and row["types"] and critter_book.picture(row["num"]).exists()
        more = critter_book.more(row["num"])
        assert more["moves"] and more["wild"][0] <= more["wild"][1] and row["num"] in [n for n, _at in more["family"]]
    assert critter_book.family(3) == critter_book.family(1) == [(1, 16), (2, 36), (3, None)]


def test_the_guide_finds_by_name_number_type_and_rarity():
    assert critter_book.guide("mople") == [1] == critter_book.guide("#1") == critter_book.guide("001")
    assert 1 in critter_book.guide("moss") and 4 not in critter_book.guide(kind="Moss")
    assert all(critter_book.entry(n)["rarity"] == "guardian" for n in critter_book.guide(rarity="guardian"))
    assert critter_book.guide("zzz") == []


def test_viewers_are_everyone_with_a_catch_or_a_partner(cc):
    rows = critter_book.viewers()
    assert [r["name"] for r in rows] == ["Fern", "Moss", "Pebble"]  # the streamer's own tests aren't a viewer
    assert (rows[0]["caught"], rows[0]["glimmers"], rows[0]["partner"][0]) == (2, 1, 4) and rows[1]["partner"] is None
    assert [r["name"] for r in critter_book.viewers("@peb")] == ["Pebble"]
    book = critter_book.book("twitch:1")
    assert book["caught"] == [4, 48] and book["glimmers"] == [48] and book["levels"] == {4: 9, 48: 41}
    assert critter_book.caught_by(4) == 2 and critter_book.caught_by(2) == 0
    assert critter_book.keepers_of(4) == ["Fern", "Moss"] and critter_book.keepers_of(4, 1) == ["Fern"]
    before = critter_book.version()
    cc.JOURNAL.record("kick:2", "Moss", cc.find("Moplet"), False, time.time(), 5)
    assert critter_book.version() != before
    json.dumps([critter_book.viewers(), book, critter_book.now_playing(), critter_book.more(48)])  # the phone's too


def test_catches_are_read_from_the_file_when_the_game_isnt_added(cc, tmp_path, monkeypatch):
    monkeypatch.setattr(critter_book, "game", lambda: None)
    monkeypatch.setattr(critter_book, "_FROM_FILE", {"stamp": None, "keepers": {}})
    monkeypatch.setattr(critter_book.community, "account_file", lambda name: tmp_path / "catch.json")
    assert critter_book.caught_by(4) == 2 and critter_book.now_playing() is None


def test_the_controls_do_what_the_game_does(window, cc):
    window._show("now")
    assert window.send.isEnabled() and not window.leave.isEnabled()
    window.which.setCurrentIndex(window.which.findData("Terracolossus"))
    window.send_critter()
    assert cc.STATE.visit.critter.name == "Terracolossus" and "Terracolossus" in window.now_name.text()
    assert not window.send.isEnabled() and window.leave.isEnabled()
    window.leave.click()
    assert cc.STATE.visit.status == "left" and window.send.isEnabled()
    window.pause.click()
    assert cc.STATE.paused and window.pause.text() == "Resume Visits"
    window.pause.click()
    assert not cc.STATE.paused
    window.window_.collection.sources.clear()  # taken out of the garden: it says how to add it
    window.look()
    assert window.now_stack.currentIndex() == 1


def test_the_viewers_page_follows_new_catches_and_opens_the_guide(window, cc):
    window.open_page("viewers")
    assert window.viewer == "twitch:1" and window.viewer_name.text() == "Fern"
    assert window.journal.have == {4, 48} and window.journal_note.text().startswith("2 of 151")
    cc.JOURNAL.record("twitch:1", "Fern", cc.find("Moplet"), False, time.time(), 5)
    window.look()
    assert window.journal.have == {1, 4, 48} and window.viewer == "twitch:1"
    window.viewer_search.setText("moss")
    assert window.viewer_name.text() == "Moss"
    window.viewer_search.setText("nobody")
    assert window.viewer_stack.currentIndex() == 0 and "No viewer" in window.viewer_name.text()
    window.journal.clicked.emit(window.journal.model().index(47))
    assert window.current_page() == "guide" and window.critter.num == 48


def test_a_filter_is_cleared_to_show_a_critter_it_hides(window):
    window.open_page("guide")
    window.guide_search.setText("moplet")
    assert window.grid.shown() == [1]
    window.open_critter(48)
    assert window.critter.num == 48 and len(window.grid.shown()) == 151


def test_a_narrow_window_fits_every_page(window):
    from PySide6.QtWidgets import QApplication

    for key in ("now", "viewers", "guide"):
        window.open_page(key)
    window.resize(720, 560)
    QApplication.processEvents()
    assert window.minimumSizeHint().width() <= 760


def test_it_opens_once(cc):
    from PySide6.QtWidgets import QApplication, QWidget

    from sprigcast.app.critter_window import open_critters

    QApplication.instance() or QApplication([])
    main = QWidget()
    card = open_critters(main)
    assert open_critters(main, "guide") is card
    card.close()
