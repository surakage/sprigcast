"""Guest Link card and Co-Stream Bloom asker (user 2026-12-11: two people, two cameras, two screens)."""

import os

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

    def start_guest_link(self):
        if self.fail:
            raise guest.GuestError("Select a scene first.")
        self._guest_session = Session()
        return self._guest_session

    def end_guest_link(self):
        self._guest_session = None
        self.ended += 1

    def make_co_stream_bloom(self, **kw):
        self.made.append(kw)


def no_reads(monkeypatch):
    monkeypatch.setattr(cs._Reader, "ask", lambda self: None)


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
