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


def test_the_picked_kind_is_silver_and_the_sloth_follows_it(card):
    assert card.kind == "idea" and card.tiles["idea"].isChecked()
    card.tiles["question"].click()
    assert card.kind == "question" and not card.tiles["idea"].isChecked()
    assert "real person" in card.hello.text()
    assert card.sloth.pixmap() is not None and not card.sloth.pixmap().isNull()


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
