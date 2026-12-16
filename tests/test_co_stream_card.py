"""Guest Link card and Co-Stream Bloom asker (user 2026-12-11: two people, two cameras, two screens)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from sprigcast.app import co_stream_card as cs  # noqa: E402
from sprigcast.app import guest  # noqa: E402

app = QApplication.instance() or QApplication([])


class Session:
    guest_url, room, key = "https://guest.slothbloom.com/j/abc", "abc", "k"


class Window(QWidget):
    def __init__(self, fail=False):
        super().__init__()
        self._guest_session, self.fail, self.made, self.ended = None, fail, [], 0
        self.whys, self.gone, self.placed = [], [], 0

    def start_guest_link(self):
        if self.fail:
            raise guest.GuestError("Select a scene first.")
        self._guest_session = Session()
        return self._guest_session

    def end_guest_link(self, why="the streamer ended it"):
        self._guest_session = None
        self.ended += 1
        self.whys.append(why)

    def guest_link_ended(self, why):
        self._guest_session = None
        self.gone.append(why)

    def add_guest_here(self):
        self.placed += 1
        return self.placed == 1

    def make_co_stream_bloom(self, **kw):
        self.made.append(kw)


def no_reads(monkeypatch):
    monkeypatch.setattr(cs._Reader, "ask", lambda self: None)


@pytest.fixture(autouse=True)
def _no_cards_left():
    """A card keeps reading its link while it has one: none may go on after its test (and reach the real service).
    Stopped, not deleted: deleting a card here, under its test window, crashed a later test's clean-up (CI 2026-12-14)."""
    yield
    for widget in QApplication.allWidgets():
        if isinstance(widget, cs.GuestLinkCard):
            widget._timer.stop()
            widget.reader = None
    app.processEvents()


def test_share_words():
    assert cs.share_words({"camera": True, "mic": True, "screen": True}) == "Camera, mic and screen."
    assert cs.share_words({"camera": True}) == "Camera."
    assert cs.share_words({}) == ""


def test_card_makes_a_link_copies_and_ends_it(monkeypatch):
    no_reads(monkeypatch)
    window = Window()
    card = cs.GuestLinkCard(window)
    assert card.link.text() == Session.guest_url and card.end.isVisibleTo(card)
    card._copy()
    assert QGuiApplication.clipboard().text() == Session.guest_url
    card._show_state({"state": "connected", "words": guest.words("connected", "Jamie"), "camera": 1, "screen": 1})
    assert "Jamie is on." in card.status.text() and "Camera and screen." in card.status.text()
    card._end()
    assert window.ended == 1 and card.link.text() == "" and card.again.isVisibleTo(card)


def test_card_says_why_there_is_no_link(monkeypatch):
    no_reads(monkeypatch)
    card = cs.GuestLinkCard(Window(fail=True))
    assert card.status.text() == "Select a scene first." and card.again.isVisibleTo(card)


def test_failed_call_shows_the_tips(monkeypatch):
    no_reads(monkeypatch)
    card = cs.GuestLinkCard(Window())
    card._show_state({"state": "failed", "words": guest.FAILED, "tips": list(guest.TIPS)})
    assert card.tips.isVisibleTo(card) and guest.TIPS[0] in card.tips.text()


def test_co_stream_here_passes_the_picked_gear():
    window = Window()
    card = cs.CoStreamCard(window, cs.HERE, cameras=["Facecam", "Elgato HD60 X"], mics=["Yeti"])
    assert [card.capture.itemData(i) for i in range(card.capture.count())] == ["", "Elgato HD60 X"]
    card._make()
    assert window.made == [{"partner": "here", "camera": "Facecam", "mic": "Yeti", "capture": "Elgato HD60 X"}]


def test_co_stream_by_link_hides_the_gear(monkeypatch):
    shown = []
    monkeypatch.setattr(cs, "open_guest_link", lambda w: shown.append(w))
    window = Window()
    window._guest_session = Session()
    card = cs.CoStreamCard(window, cs.LINK, cameras=[], mics=[])
    assert not card.here_frame.isVisibleTo(card) and card.link_note.isVisibleTo(card)
    card._make()
    app.processEvents()
    assert window.made == [{"partner": "link"}] and shown == [window]  # the link shown to send


def test_co_stream_without_the_maker_says_so():
    window = QWidget()
    card = cs.CoStreamCard(window, cs.HERE, cameras=[], mics=[])
    card._make()
    assert card.error.isVisibleTo(card)


# Tools → Guest Link (user 2026-12-14) ---------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def wait_for(check, ms=5000):
    from PySide6.QtCore import QElapsedTimer

    timer = QElapsedTimer()
    timer.start()
    while not check() and timer.elapsed() < ms:
        app.processEvents()
    return check()


def test_card_shows_the_links_qr_code(monkeypatch):
    no_reads(monkeypatch)
    card = cs.GuestLinkCard(Window())
    assert card.qr.isVisibleTo(card)
    assert wait_for(lambda: card.qr.pixmap() is not None and not card.qr.pixmap().isNull())
    card._end()
    assert not card.qr.isVisibleTo(card)


def test_a_guest_asking_to_join_is_let_in_from_the_card(monkeypatch):
    no_reads(monkeypatch)
    asked = []
    monkeypatch.setattr(guest, "admit", lambda session: asked.append(("admit", session.room)) or True)
    monkeypatch.setattr(guest, "turn_away", lambda session: asked.append(("refuse", session.room)) or True)
    card = cs.GuestLinkCard(Window())
    assert not card.ask_row.isVisibleTo(card)
    card._show_state({"state": "asking", "here": True, "words": guest.words("asking", "Moss")})
    assert card.ask_row.isVisibleTo(card) and "Moss wants to join." in card.status.text()
    card.let_in.click()
    assert wait_for(lambda: asked == [("admit", "abc")] and card.let_in.isEnabled())
    card.turn_away.click()
    assert wait_for(lambda: len(asked) == 2 and not card.ask_row.isVisibleTo(card))
    card._show_state({"state": "connected", "here": True, "words": guest.words("connected", "Moss")})
    assert not card.ask_row.isVisibleTo(card)


def test_let_in_that_did_not_go_through_says_so(monkeypatch):
    no_reads(monkeypatch)
    monkeypatch.setattr(guest, "admit", lambda session: False)
    card = cs.GuestLinkCard(Window())
    card._show_state({"state": "asking", "here": True, "words": guest.words("asking")})
    card.let_in.click()
    assert wait_for(lambda: card.place_note.isVisibleTo(card))
    assert "didn't go through" in card.place_note.text() and card.ask_row.isVisibleTo(card)


def test_closed_card_comes_up_when_a_guest_asks(monkeypatch):
    no_reads(monkeypatch)
    card = cs.GuestLinkCard(Window())
    card.hide()
    assert card._timer.isActive()  # the link is still read with the card closed
    card._show_state({"state": "asking", "here": True, "words": guest.words("asking")})
    assert card.isVisible()
    card.hide()


def test_a_link_nobody_joins_turns_off_after_idle_s(monkeypatch):
    no_reads(monkeypatch)
    clock = Clock()
    window = Window()
    card = cs.GuestLinkCard(window, clock=clock)
    clock.now += 30
    card._show_state({"state": "waiting", "here": False, "words": guest.words("waiting")})
    assert window.ended == 0 and "Turns off in 30 s" in card.idle_note.text()
    clock.now += guest.IDLE_S - 30
    card._show_state({"state": "waiting", "here": False, "words": guest.words("waiting")})
    assert window.ended == 1 and "nobody joined" in window.whys[0]
    assert card.session is None and card.again.isVisibleTo(card) and not card._timer.isActive()
    assert card.status.text() == guest.words("off") and "turned off" in card.status.text()


def test_a_link_with_its_guest_on_never_turns_off(monkeypatch):
    no_reads(monkeypatch)
    clock = Clock()
    window = Window()
    card = cs.GuestLinkCard(window, clock=clock)
    card._show_state({"state": "connected", "here": True, "words": guest.words("connected", "Moss")})
    clock.now += guest.IDLE_S * 10
    card._show_state({"state": "connected", "here": True, "words": guest.words("connected", "Moss")})
    assert window.ended == 0 and card.session is not None and not card.idle_note.isVisibleTo(card)


def test_a_link_the_service_turned_off_takes_its_leaf_and_says_why(monkeypatch):
    no_reads(monkeypatch)
    window = Window()
    card = cs.GuestLinkCard(window)
    card._show_state({"state": "off", "words": guest.words("off")})
    assert window.gone == ["nobody joined in time"] and window.ended == 0
    assert card.session is None and card.status.text() == guest.words("off")


def test_add_to_this_bloom(monkeypatch):
    no_reads(monkeypatch)
    window = Window()
    card = cs.GuestLinkCard(window)
    card._add_here()
    assert card.place_note.text() == "Your guest is in this bloom."
    card._add_here()
    assert card.place_note.text() == "Your guest is already in this bloom."


def test_open_guest_link_shows_the_link_in_use_or_makes_one(monkeypatch):
    no_reads(monkeypatch)
    window = Window()
    card = cs.open_guest_link(window)
    try:
        assert card.session is window._guest_session
        card._end()
        card.hide()
        again = cs.open_guest_link(window)  # opened again with no link: a new one at once
        assert again is card and card.session is not None and card.link.text() == Session.guest_url

        class Other(Session):
            guest_url, room = "https://guest.slothbloom.com/g/xyz", "xyz"

        window._guest_session = Other()  # one a Co-Stream bloom made meanwhile
        cs.open_guest_link(window)
        assert card.session.room == "xyz" and card.link.text() == Other.guest_url
    finally:
        card.hide()


def test_card_logs_the_leaf_page_the_guest_device_and_how_the_call_went(monkeypatch, caplog):
    import logging

    no_reads(monkeypatch)
    clock = Clock()
    window = Window()
    card = cs.GuestLinkCard(window, clock=clock)
    caplog.set_level(logging.INFO, logger="sprigcast.app.co_stream_card")
    card._show_state({"state": "waiting", "here": False, "host": False, "words": guest.words("waiting")})
    clock.now += 12
    card._show_state({"state": "waiting", "here": False, "host": True, "words": guest.words("waiting")})
    card._show_state({"state": "asking", "here": True, "host": True, "device": "Android, Chrome",
                      "words": guest.words("asking", "Moss")})
    detail = "connected: host/srflx udp, 40 ms; pc host 2 srflx 1; guest host 1 srflx 1"
    for _ in range(3):  # said once, not on every read
        card._show_state({"state": "connected", "here": True, "host": True, "device": "Android, Chrome",
                          "detail": detail, "words": guest.words("connected", "Moss")})
    text = caplog.text
    assert "page isn't on the link yet" in text and "page is on the link (12 s after" in text
    assert "asks to join (Android, Chrome)" in text and "screen off; Android, Chrome)" in text
    assert text.count("call " + detail) == 1
    assert "Moss" not in text and "k" * 32 not in text  # no names or keys in logs


def test_card_says_the_guest_waits_on_a_missing_guest_leaf(monkeypatch):
    no_reads(monkeypatch)
    window = Window()
    card = cs.GuestLinkCard(window)
    card._show_state({"state": "no_leaf", "here": True, "host": False, "words": guest.words("no_leaf", "Moss")})
    assert "Add to This Bloom" in card.status.text() and window.ended == 0


class _Config:
    def __init__(self, id, name):
        self.id, self.name = id, name


class TuberWindow(Window):
    """Root's add_guest_pngtuber / guest_pngtuber (PR 1934), with the leaf settings card recorded."""

    def __init__(self, guest_in=True):
        super().__init__()
        self.guest_in, self.opened = guest_in, []
        self.collection = type("C", (), {"sources": []})()

    def guest_pngtuber(self, guest_id=None):
        return next((c.name for c in self.collection.sources), None)

    def add_guest_pngtuber(self, idle=None, talk=None, guest_id=None):
        if not self.guest_in:
            raise guest.GuestError("There's no guest yet. Add your guest link to a bloom first.")
        self.collection.sources.append(_Config("pngtuber-2", "Jamie PNGtuber"))
        return "pngtuber-2"

    def _edit_source_settings(self, config=None):
        self.opened.append(config.id)
        return True


def test_add_a_pngtuber_makes_one_then_opens_its_settings(monkeypatch):
    no_reads(monkeypatch)
    window = TuberWindow()
    card = cs.GuestLinkCard(window)
    assert card.tuber.isVisibleTo(card) and card.tuber.text() == "Add a PNGtuber"
    card._add_tuber()
    app.processEvents()
    assert window.opened == ["pngtuber-2"]
    assert "Pick their pictures" in card.place_note.text()
    assert card.tuber.text() == "PNGtuber Settings"
    card._add_tuber()  # a second press opens the same one, never a second PNGtuber
    app.processEvents()
    assert window.opened == ["pngtuber-2", "pngtuber-2"] and len(window.collection.sources) == 1


def test_add_a_pngtuber_without_a_guest_says_why(monkeypatch):
    no_reads(monkeypatch)
    window = TuberWindow(guest_in=False)
    card = cs.GuestLinkCard(window)
    card._add_tuber()
    app.processEvents()
    assert window.opened == [] and "no guest yet" in card.place_note.text()
    assert card.tuber.text() == "Add a PNGtuber"


def test_a_new_link_is_made_without_holding_the_window():
    """(Dew, build 16) making the link held the window 491 ms: with start_guest_link_soon the card says "Making a
    link…" and fills in when the link is back."""
    from sprigcast.app import co_stream_card

    asked = []

    class Soon(Window):
        def start_guest_link_soon(self, done):
            asked.append(done)

    window = Soon()
    card = co_stream_card.GuestLinkCard(window)
    try:
        assert card.session is None and "Making a link" in card.status.text() and not card.again.isEnabled()
        card._start()
        assert len(asked) == 1  # one at a time
        window._guest_session = Session()
        asked[0](window._guest_session)
        assert card.session is window._guest_session and card.link.text() == Session.guest_url
        assert card.again.isEnabled()
    finally:
        card._timer.stop()
        card.deleteLater()
