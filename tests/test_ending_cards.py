"""Ending cards (user 2026-12-08, mockup 175): the ending told in order, from Break & End Guard's steps."""

import pytest

pytest.importorskip("PySide6")

from sprigcast.store import ending_cards as ec  # noqa: E402


def test_each_step_has_its_card():
    words = {}
    assert ec.shown({"step": None}, 0, words) is None and ec.shown({"step": "stopped"}, 0, words) is None
    assert ec.shown({"step": "start", "since": 0, "seconds": 10}, 1, words)["eyebrow"] == "THAT'S A WRAP"
    ad = ec.shown({"step": "ad", "since": 0, "seconds": 60}, 21, words)
    assert ad["kind"] == "ring" and ad["left"] == "0:39"
    raid = {"step": "raid", "since": 0, "seconds": 90, "raid": "Hootlet", "game": "Cozy Grove", "viewers": 12}
    card = ec.shown(raid, 30, words)
    assert card["kind"] == "raid" and card["big"] == "Hootlet" and card["pill"] == "RAID IN 1:00"
    assert "Cozy Grove" in card["small"] and "12" in card["small"]
    sent = ec.shown(raid, 95, words)
    assert sent["eyebrow"] == "RAID SENT" and "Hootlet" in sent["big"]
    assert ec.shown({"step": "offline", "since": 0, "seconds": 95}, 1, words)["pill"] == "OFFLINE"
    assert ec.shown({"step": "start", "since": 0}, 1, {"start_big": "Bye all"})["big"] == "Bye all"


def test_a_countdown_redraws_once_a_second():
    raid = {"step": "raid", "since": 0, "seconds": 90, "raid": "A"}
    assert ec.shown(raid, 30.1, {}) == ec.shown(raid, 30.8, {})


def test_guard_steps_arrive_through_community(monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(ec, "NOW", dict(ec.NOW))
    ec._heard({"step": "ad", "seconds": 30})
    assert ec.NOW["step"] == "ad" and ec.NOW["seconds"] == 30.0
    leaf = ec.EndingCardsSource("e", {})
    frame = leaf.video_frame()
    assert frame is not None and frame.shape[:2] == (ec.H, ec.W) and frame[..., 3].any()
    ec._heard({"step": "stopped"})
    leaf.video_frame()
    assert ec.shown(ec.NOW, 0, {}) is None


def test_the_preview_paints():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    image = ec.EndingCardsSource.sample({})
    # (user 2026-12-24) the Preview is the card itself with a dimmed border, not the whole canvas
    assert 0 < image.width() < ec.W and 0 < image.height() < ec.H
    assert image.width() > image.height()
    corner = image.pixelColor(2, 2)
    assert corner.alpha() == 150  # the dimmed stream round the card
    plain = ec.EndingCardsSource.sample({"dim": False})
    assert plain.width() < image.width() and plain.pixelColor(0, plain.height() // 2).alpha() > 0


def test_braces_the_raid_words_dont_know_stay_as_typed():
    """(Dew, 0.7) {user} or a lone { in the raid card's words stopped the card drawing, on stream too."""
    from sprigcast.store import ending_cards as ec

    words = {"raid_small": "{user} loves {game} {", "sent_big": "Bye {who}", "sent_small": "{viewers} } went to {name}"}
    raid = {"step": "raid", "since": 0, "seconds": 90, "raid": "Fern", "game": "Chess", "viewers": 12}
    assert ec.shown(raid, 5, words)["small"] == "{user} loves Chess {"
    gone = ec.shown(raid, 95, words)
    assert gone["big"] == "Bye {who}" and gone["small"] == "12 } went to Fern"
