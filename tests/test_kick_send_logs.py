"""Build 17 (user's PC): Kick refused every timed message and the log only said "Bad Request"; sends that worked
left no line at all. Kick's own details are kept now, and a send that went says so (no words or names)."""

import logging

from sprigcast.chat import moderation, tikfinity_send
from sprigcast.output import stream_details as sd


def test_kicks_details_beside_bad_request_are_kept():
    raw = b'{"message": "Bad Request", "errors": {"content": ["The content field is invalid."]}, "data": {}}'
    assert sd._reason(raw) == "Bad Request (content: The content field is invalid.)"
    assert sd._reason(b'{"message": "Bad Request"}') == "Bad Request"
    google = b'{"error": {"message": "Nope", "errors": [{"reason": "forbidden"}]}}'
    assert sd._reason(google) == "Nope forbidden"


def test_a_kick_send_that_went_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(moderation, "_kick_say", lambda channel, text, account: None)
    with caplog.at_level(logging.INFO, logger=moderation.log.name):
        moderation.say("kick", "me", "hello there", as_bot=True)
    assert "kick chat: message sent as the bot (11 characters)" in caplog.text
    assert "hello" not in caplog.text


def test_tiktok_lines_say_when_they_went(monkeypatch, caplog):
    monkeypatch.setattr(tikfinity_send, "say", lambda text: True)
    with caplog.at_level(logging.INFO, logger=moderation.log.name):
        moderation.say("tiktok", "", "hi")
    assert "tiktok chat: message queued for TikFinity (2 characters)" in caplog.text
