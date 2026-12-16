"""Tools → Chat Bot → Sap (user 2026-12-16, mockup bramble/287): the Sap tab, Add a Sap's three steps, Insert Sap in
Write Replies. Fetching is chat_sap's (Fir); here the window asks it on its runner and shows the fields."""

import time

import pytest

chat_bot = pytest.importorskip("sprigcast.chat_bot")
chat_sap = pytest.importorskip("sprigcast.chat_sap")

APEX = {"global": {"rank": {"rankScore": 12394, "rankName": "Gold II"}, "level": 312},
        "legends": {"selected": {"LegendName": "Wraith"}}}


@pytest.fixture
def window(monkeypatch):
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastSapTest")
    QSettings().clear()
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    monkeypatch.setattr(chat_bot, "_bot_tokens", lambda: None)
    keys = {}
    monkeypatch.setattr(chat_sap, "save_key", lambda name, key: keys.update({name: key}))
    chat_sap.reset()
    data = chat_bot.defaults()
    apex = chat_sap.from_preset("apex", "apex", {"player": "Sura", "platform": "PC"})
    data["saps"] = [apex]
    chat_bot.save(data, taken={})
    chat_sap._CACHE[apex["url"]] = (time.monotonic(), APEX, "apex")

    def run(job, back):
        try:
            back(job(), None)
        except Exception as exc:  # noqa: BLE001
            back(None, exc)

    from sprigcast.app.chat_bot_window import ChatBotWindow

    w = ChatBotWindow(None, run=run, page="sap")
    w.keys = keys
    yield w
    w._keep_later.stop()
    w.deleteLater()
    chat_sap.reset()


def test_the_tab_is_after_timed_actions(window):
    from sprigcast.app.chat_bot_window import PAGES

    assert [k for k, _ in PAGES][:4] == ["account", "commands", "timed", "sap"]
    assert window.pages.currentWidget() is window.sap_page


def test_a_ready_made_sap_shows_its_short_names(window):
    page = window.sap_page
    assert page.picked == "apex" and page.editor_title.text() == "Apex Legends"
    keys = [c.key for c in page.fields.items]
    assert keys[:4] == ["rp", "rank", "level", "legend"]
    assert page.code.text() == "{sap:apex.rp}"
    page._pick_field("rp", "gained")
    assert page.code.text() == "{sap:apex.rp.gained}"


def test_tapping_a_card_chip_copies_its_fill_in(window):
    from PySide6.QtGui import QGuiApplication

    from sprigcast.app.sap_page import Chip

    card = window.sap_page.rows.itemAt(0).widget()
    chip = next(c for c in card.findChildren(Chip) if c.key == "rank")
    chip.click()
    assert QGuiApplication.clipboard().text() == "{sap:apex.rank}"


def test_apply_keeps_the_keep_time_and_a_new_key(window):
    page = window.sap_page
    page.keep.setCurrentIndex(page.keep.findData(60))
    page.key.setText("secret")
    page._apply()
    sap = chat_bot.load()["saps"][0]
    assert sap["cache_s"] == 60 and sap["has_key"] and window.keys == {"apex": "secret"}
    assert page.key.text() == ""  # never left on screen


def test_test_asks_the_backend_and_shows_the_fields(window, monkeypatch):
    asked = []
    monkeypatch.setattr(chat_sap, "fields", lambda sap, key="": asked.append(sap) or
                        {"fields": {"global.rank.rankScore": "13,000"}, "error": ""})
    window.sap_page._test()
    assert asked == ["apex"]
    assert [(c.key, c.value) for c in window.sap_page.fields.items] == [("rp", "13,000")]


def test_add_a_sap_from_a_link(window, monkeypatch):
    from sprigcast.app.sap_page import LINK, AddSapDialog

    monkeypatch.setattr(chat_sap, "fields", lambda sap, key="": {"fields": {"season.wins": "142"}, "error": ""})
    d = AddSapDialog(window, window.run, taken={"apex"})
    d.pick_kind(LINK)
    assert d.link_row.isVisibleTo(d) and not d.key_row.isVisibleTo(d)
    d.link.setText("https://api.example.com/p/sura")
    d.name.setText("mygame")
    d._look()
    assert d.code.text() == "{sap:mygame.season.wins}" and "142" in d.sees.text()
    d._make()
    sap, key = d.made
    assert sap["name"] == "mygame" and sap["url"] == "https://api.example.com/p/sura" and key == ""


def test_add_a_ready_made_one_asks_who_and_takes_the_key(window, monkeypatch):
    from sprigcast.app.sap_page import AddSapDialog

    seen = []
    monkeypatch.setattr(chat_sap, "fields", lambda sap, key="": seen.append(key) or
                        {"fields": {"global.rank.rankScore": "1"}, "error": ""})
    d = AddSapDialog(window, window.run, taken={"apex"})
    assert d.name.text() == "apex2"  # apex is taken
    d._look()
    assert "Fill in every box" in d.problem.text() and not seen
    for box in d.ask_fields.values():
        box.setText("Sura")
    d.key.setText("k")
    d._look()
    assert seen == ["k"] and d.code.text() == "{sap:apex2.rp}"
    d._make()
    sap, key = d.made
    assert sap["preset"] == "apex" and key == "k" and sap["has_key"]


def test_a_name_must_be_new_and_plain(window):
    from sprigcast.app.sap_page import AddSapDialog

    d = AddSapDialog(window, window.run, taken={"apex"})
    d.name.setText("apex")
    d._make()
    assert d.made is None and "already" in d.problem.text()
    d.name.setText("Bad Name!")
    d._make()
    assert d.made is None


def test_insert_sap_in_write_replies(window):
    from PySide6.QtWidgets import QPushButton

    from sprigcast.app.chat_bot_window import RepliesDialog

    r = RepliesDialog(window, {"twitch": ""}, ["twitch"], name="rp")
    button = next(b for b in r.findChildren(QPushButton) if b.text() == "Insert Sap")
    button.menu().aboutToShow.emit()
    texts = [a.text() for a in button.menu().actions() if a.text()]
    assert any(t.startswith("apex.rp") and "12,394" in t for t in texts)
    next(a for a in button.menu().actions() if a.text().startswith("apex.rank")).trigger()
    assert r.boxes["twitch"].toPlainText() == "{sap:apex.rank}"
    r.deleteLater()


def test_remove_takes_it_away(window):
    window.sap_page._remove()
    assert chat_bot.load()["saps"] == [] and window.sap_page.empty.isVisibleTo(window.sap_page)


def test_the_own_pc_line_gives_way_to_a_note(window):
    assert window.own_pc.isVisibleTo(window)
    window._say("Kept.")
    assert not window.own_pc.isVisibleTo(window)
    window._say("")
    assert window.own_pc.isVisibleTo(window)
