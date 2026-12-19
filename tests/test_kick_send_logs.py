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


def test_kick_refusing_links_or_symbols_sends_once_more_without_them(monkeypatch, caplog):
    """Owner's build 19 stream: Kick answered NO_LINKS_ERROR and MAX_SPECIAL_CHARS_ERROR to the timed messages."""
    sent = []

    def call(method, url, token, body=None, **k):
        words = body["content"]
        sent.append(words)
        if "slothbloom.com" in words:
            raise sd.DetailsError("Kick said 400: Bad Request (code: NO_LINKS_ERROR).")
        if "🌿" in words:
            raise sd.DetailsError("Kick said 400: Bad Request (code: MAX_SPECIAL_CHARS_ERROR).")
        return {"data": {"is_sent": True}}

    monkeypatch.setattr(sd, "allowed", lambda account, scope: True)
    monkeypatch.setattr(sd, "_with_token", lambda account, call: call("tok"))
    monkeypatch.setattr(sd, "_call", call)
    monkeypatch.setattr(moderation, "_kick_broadcaster", lambda token, channel: 7)
    with caplog.at_level(logging.INFO, logger=moderation.log.name):
        moderation.say("kick", "me", "🌿🌿 Grab SprigCast free at https://slothbloom.com/links today 🌿", as_bot=True)
    assert sent[-1] == "Grab SprigCast free at today"
    assert "sent without them" in caplog.text


def test_a_kick_line_that_is_only_a_link_says_what_to_do(monkeypatch):
    def call(method, url, token, body=None, **k):
        raise sd.DetailsError("Kick said 400: Bad Request (code: NO_LINKS_ERROR).")

    monkeypatch.setattr(sd, "allowed", lambda account, scope: True)
    monkeypatch.setattr(sd, "_with_token", lambda account, call: call("tok"))
    monkeypatch.setattr(sd, "_call", call)
    monkeypatch.setattr(moderation, "_kick_broadcaster", lambda token, channel: 7)
    try:
        moderation.say("kick", "me", "Discord: discord.gg/abc", as_bot=True)
    except moderation.ModerationError as exc:
        assert "own Kick wording" in str(exc)
    else:
        raise AssertionError("it should have said why")


def test_a_twitch_send_that_went_is_logged(monkeypatch, caplog):
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "send_chat", lambda channel, text: None)
    with caplog.at_level(logging.INFO, logger=moderation.log.name):
        moderation.say("twitch", "me", "hello")
    assert "twitch chat: message sent (5 characters)" in caplog.text
