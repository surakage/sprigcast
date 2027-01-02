"""Help → Send Feedback: "Help SprigCast Grow" (V1)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import feedback_card, problem_report  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def card(app, monkeypatch):
    monkeypatch.setattr(problem_report, "auto_summary", lambda window=None: ["Log · No Warnings", "Windows 11 · 2560×1440",
                                                                            "Beta 0.5", "Facecam MK.2"])
    made = feedback_card.FeedbackCard(None, "idea")
    yield made
    made.deleteLater()


def _picture(path):
    image = QImage(32, 24, QImage.Format.Format_RGB32)
    image.fill(0x3366AA)
    image.save(str(path))
    return path


def test_the_picked_kind_is_ringed_and_says_what_it_is_for(card):
    assert card.kind == "idea" and card.tiles["idea"].isChecked()
    card.tiles["question"].click()
    assert card.kind == "question" and not card.tiles["idea"].isChecked()
    assert "real person" in card.tiles["question"].toolTip()  # (flat, Petal set 6) its line under the name, its tip


def test_send_waits_for_a_note(card):
    assert not card.send_button.isEnabled()
    card.note.setPlainText("   ")
    assert not card.send_button.isEnabled()
    card.note.setPlainText("Chat on the phone screen, please")
    assert card.send_button.isEnabled()


def test_pictures_are_capped_and_click_to_remove(card, tmp_path):
    pictures = [_picture(tmp_path / f"p{n}.png") for n in range(feedback_card.MAX_PICTURES + 2)]
    card.add_pictures(pictures + [tmp_path / "notes.txt"])
    assert card.pictures == pictures[:feedback_card.MAX_PICTURES]
    assert not card.shot.isEnabled()  # full: no more screenshots
    card._drop_picture(pictures[0])
    assert len(card.pictures) == feedback_card.MAX_PICTURES - 1 and card.shot.isEnabled()


def test_sending_hands_everything_to_problem_report(card, tmp_path, monkeypatch):
    sent = {}
    monkeypatch.setattr(problem_report, "send_report",
                        lambda window, note, include, crash=None, **kw: sent.update(note=note, **kw) or "thread")
    picture = _picture(tmp_path / "shot.png")
    card.add_pictures([picture])
    card.clip = tmp_path / "clip.mp4"
    card.title_box.setText("Chat on the phone screen")
    card.note.setPlainText("It would help on TikTok")
    card.accept()
    assert sent == {"note": "It would help on TikTok", "kind": "idea", "title": "Chat on the phone screen",
                    "images": [picture], "clip": tmp_path / "clip.mp4"}


def test_closing_stops_a_running_clip_and_sends_nothing(card, monkeypatch):
    stopped = []

    class Clip:
        def stop(self):
            stopped.append(True)

    monkeypatch.setattr(problem_report, "send_report", lambda *a, **k: pytest.fail("sent"))
    card.recording = Clip()
    card.reject()
    assert stopped == [True]


def test_long_chips_never_widen_the_card(card):
    card.show()
    QApplication.processEvents()
    assert card._scroll.widget().width() <= card._scroll.viewport().width()


def _settle(card, until, seconds=3.0):
    import time

    end = time.time() + seconds
    while time.time() < end and not until():
        QApplication.processEvents()
        time.sleep(0.01)
    assert until()


def test_my_reports_hides_until_the_backend_is_there(card):
    if not feedback_card.has_reports():
        assert card.tabs.isHidden()


@pytest.fixture
def reports(app, monkeypatch):
    sent = []
    listed = [{"id": "SC-A", "kind": "bug", "title": "Camera goes black", "status": "answered",
               "date": "2026-12-04T09:12:00", "unread": True},
              {"id": "SC-B", "kind": "idea", "title": "Chat on the phone screen", "status": "in_review",
               "date": "2026-12-02T08:00:00", "unread": False}]
    thread = {"status": "answered", "messages": [{"from": "you", "text": "It goes black", "at": "2026-12-04T09:12:00"},
                                                 {"from": "slothbloom", "text": "Fixed in the next build",
                                                  "at": "2026-12-04T11:05:00"}]}
    monkeypatch.setattr(problem_report, "my_reports", lambda: [dict(r) for r in listed], raising=False)
    monkeypatch.setattr(problem_report, "report_thread", lambda i: thread, raising=False)
    monkeypatch.setattr(problem_report, "reply", lambda i, t: sent.append((i, t)), raising=False)
    monkeypatch.setattr(problem_report, "auto_summary", lambda window=None: [])
    # The card fetches on the shared worker pool (4 threads). An earlier test in the same CI batch can leave those
    # busy, and then the list never came within the wait: these fetches get a pool of their own.
    from concurrent.futures import ThreadPoolExecutor

    from sprigcast.core import workers

    own = ThreadPoolExecutor(max_workers=2, thread_name_prefix="test-feedback")
    monkeypatch.setattr(workers, "_pool", own)
    yield sent
    own.shutdown(wait=False)


def test_my_reports_lists_opens_and_replies(app, reports):
    card = feedback_card.FeedbackCard(None, "bug")
    try:
        assert not card.tabs.isHidden()
        _settle(card, lambda: card.reports is not None)  # fetched once, as the card opened
        assert card.reports_tab.text().endswith("· 1")  # (Petal set 6) "My Reports · 1"
        card.reports_tab.click()
        assert card.reports_page.isVisibleTo(card) and not card.send_page.isVisibleTo(card)
        assert not card.send_button.isVisibleTo(card)  # Send to SlothBloom is the other page's
        assert card.close_button.isVisibleTo(card)  # Close stays in the foot
        assert card.rows.count() == 2
        card.open_report(card.reports[0])
        assert card.reports_tab.text() == "My Reports"  # read now
        _settle(card, lambda: card.bubbles.count() == 2)
        assert not card.reply_button.isEnabled()
        card.reply_box.setPlainText("Thanks, works now")
        card.reply_button.click()
        _settle(card, lambda: reports == [("SC-A", "Thanks, works now")] and not card.reply_box.toPlainText())
        card.show_list()
        assert card.list_card.isVisibleTo(card) and card.chat_card.isHidden()
    finally:
        card.deleteLater()


def test_no_reports_yet(app, reports, monkeypatch):
    monkeypatch.setattr(problem_report, "my_reports", lambda: [], raising=False)
    card = feedback_card.FeedbackCard(None, "bug")
    try:
        _settle(card, lambda: card.reports == [])
        card.reports_tab.click()
        assert card.rows.count() == 1  # the napping sloth's "No Reports Yet"
        assert card.pick_note.isHidden()  # (Dew G9) said once: no "Pick a report" beside it
    finally:
        card.deleteLater()


def test_when_reads_kindly():
    from datetime import datetime

    now = datetime.now().replace(hour=9, minute=5, second=0, microsecond=0)
    assert feedback_card.when(now.isoformat()) == "Today, 9:05 AM"
    assert feedback_card.when("not a date") == "not a date"
    assert feedback_card.status_word("in_review") == "in review"
