"""Twitch's own moderation (chat/twitch_mod.py): what waits on you, from the live events, and the Helix calls."""

import time

import pytest

from sprigcast.chat import twitch_events, twitch_mod
from sprigcast.output import twitch_auth


@pytest.fixture
def needs():
    found = twitch_mod.NeedsYou()
    heard = []
    found.listen(heard.append)
    found.heard = heard
    return found


def test_every_moderation_permission_is_asked_for():
    asked = set(twitch_auth.SCOPES.split())
    assert set(twitch_mod.SCOPES) <= asked
    bodies, missing = twitch_events.subscriptions("42", asked)
    kinds = {b["type"] for b in bodies}
    assert twitch_events.MODERATION_KINDS <= kinds and not missing
    moderate = next(b for b in bodies if b["type"] == "channel.moderate")
    assert moderate["version"] == "2" and moderate["condition"] == {"broadcaster_user_id": "42",
                                                                    "moderator_user_id": "42"}


def test_an_older_sign_in_leaves_moderation_out_quietly():
    old = set(twitch_auth.SCOPES.split()) - set(twitch_mod.SCOPES)
    bodies, missing = twitch_events.subscriptions("42", old)
    kinds = {b["type"] for b in bodies}
    assert not kinds & {"automod.message.hold", "channel.suspicious_user.message", "channel.moderate"}
    assert not missing  # the follows/subs words don't ask to connect again for these


def test_channel_moderate_needs_every_permission():
    asked = set(twitch_auth.SCOPES.split()) - {"moderator:read:vips", "channel:manage:vips"}
    kinds = {b["type"] for b in twitch_events.subscriptions("42", asked)[0]}
    assert "channel.moderate" not in kinds
    assert "automod.message.hold" in kinds


def test_held_line_comes_and_goes(needs):
    needs.handle("automod.message.hold", {"message_id": "m1", "user_id": "7", "user_name": "Pip",
                                          "message": {"text": "bad words"}, "reason": "automod",
                                          "automod": {"category": "swearing"}})
    held = needs.snapshot()["held"]
    assert held[0]["id"] == "m1" and held[0]["text"] == "bad words" and held[0]["why"] == "automod: swearing"
    assert needs.count() == 1 and needs.heard == ["held"]
    needs.handle("automod.message.update", {"message_id": "m1", "status": "approved"})
    assert needs.count() == 0


def test_blocked_term_and_expiry(needs, monkeypatch):
    needs.handle("automod.message.hold", {"message_id": "m2", "user_id": "7", "message": {"text": "x"},
                                          "reason": "blocked_term"})
    assert needs.snapshot()["held"][0]["why"] == "blocked term"
    later = time.time() + twitch_mod.HELD_KEEP_S + 1
    monkeypatch.setattr(twitch_mod.time, "time", lambda: later)
    assert needs.count() == 0


def test_unban_requests(needs):
    needs.handle("channel.unban_request.create", {"id": "u1", "user_id": "8", "user_login": "fern", "text": "sorry"})
    assert needs.snapshot()["unban"][0] == {**needs.snapshot()["unban"][0], "id": "u1", "user": "fern",
                                            "text": "sorry"}
    needs.handle("channel.unban_request.resolve", {"id": "u1", "status": "denied"})
    assert needs.snapshot()["unban"] == []


def test_suspicious_users(needs):
    line = {"user_id": "9", "user_name": "Evader", "low_trust_status": "restricted",
            "types": ["ban_evader_detector", "shared_channel_ban"], "ban_evasion_evaluation": "likely",
            "shared_ban_channel_ids": ["1", "2"]}
    for n in range(5):
        needs.handle("channel.suspicious_user.message", {**line, "message": {"text": f"line {n}"}})
    found = needs.snapshot()["suspicious"][0]
    assert found["why"] == ["ban evader", "shared ban"] and found["evader"] == "likely"
    assert found["shared_bans"] == 2 and found["lines"] == ["line 2", "line 3", "line 4"]
    needs.handle("channel.suspicious_user.message", {**line, "user_id": "10", "low_trust_status": "none"})
    assert len(needs.snapshot()["suspicious"]) == 1  # a line from an account nobody marked isn't kept
    needs.handle("channel.suspicious_user.update", {"user_id": "9", "low_trust_status": "none"})
    assert needs.snapshot()["suspicious"] == []


def test_warnings(needs):
    needs.handle("channel.warning.send", {"user_id": "5", "reason": "no spam"})
    assert needs.snapshot()["warned"] == 1
    needs.handle("channel.warning.acknowledge", {"user_id": "5"})
    assert needs.snapshot()["warned"] == 0


def test_not_moderation_is_left_alone(needs):
    assert needs.handle("channel.follow", {}) is False


def test_mod_log_gets_twitchs_own_actions(monkeypatch):
    noted = []

    class FakeLog:
        @staticmethod
        def note(action, place, **kw):
            noted.append((action, place, kw))

    import sys

    monkeypatch.setitem(sys.modules, "sprigcast.chat.mod_log", FakeLog)
    monkeypatch.setattr("sprigcast.chat.mod_log", FakeLog, raising=False)
    twitch_mod.to_mod_log({"action": "ban", "broadcaster_user_id": "1", "moderator_user_id": "2",
                           "moderator_user_name": "ModMoss", "ban": {"user_name": "Spammer", "reason": "spam"}})
    twitch_mod.to_mod_log({"action": "slow", "broadcaster_user_id": "1", "moderator_user_id": "1"})
    twitch_mod.to_mod_log({"action": "vip", "broadcaster_user_id": "1", "moderator_user_id": "1"})
    assert noted[0] == ("ban", "twitch", {"by": "mod", "mod": "ModMoss", "user": "Spammer", "why": "spam",
                                          "seconds": 0})
    assert noted[1][0] == "slow" and noted[1][2]["by"] == "you" and len(noted) == 2


def test_events_link_hands_moderation_to_needs(monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    seen = []
    monkeypatch.setattr(twitch_mod.NEEDS, "handle", lambda kind, event: seen.append(kind) or True)
    link = twitch_events.TwitchEvents()
    link.handle({"metadata": {"message_type": "notification"},
                 "payload": {"subscription": {"type": "automod.message.hold"}, "event": {"message_id": "x"}}})
    assert seen == ["automod.message.hold"]


@pytest.fixture
def helix(monkeypatch):
    sent = []

    def fake_send(method, path, body, token, cid):
        sent.append((method, path, body))
        if "unban_requests" in path and method == "GET":
            return {"data": [{"id": "r1", "user_id": "3", "user_login": "a", "text": "pls",
                              "created_at": "2026-12-28T00:00:00Z"}]}
        return {}

    tokens = {"access_token": "t", "user_id": "1", "login": "me", "expires_at": time.time() + 999,
              "scope": list(twitch_auth.SCOPES.split())}
    monkeypatch.setattr(twitch_auth, "_send", fake_send)
    monkeypatch.setattr(twitch_auth, "_load", lambda: tokens)
    monkeypatch.setattr(twitch_auth, "client_id", lambda: "cid")
    return sent


def test_warn_call(helix):
    twitch_mod.warn("me", "9", "  stop   that " + "x" * 600)
    method, path, body = helix[0]
    assert method == "POST" and path == "/moderation/warnings?broadcaster_id=1&moderator_id=1"
    assert body["data"]["user_id"] == "9" and len(body["data"]["reason"]) == twitch_mod.WARN_MAX


def test_held_answer_call(helix, monkeypatch):
    twitch_mod.NEEDS.handle("automod.message.hold", {"message_id": "h1", "user_id": "2", "message": {"text": "x"}})
    twitch_mod.held_answer("h1", False)
    assert helix[0] == ("POST", "/moderation/automod/message", {"user_id": "1", "msg_id": "h1", "action": "DENY"})
    assert all(h["id"] != "h1" for h in twitch_mod.NEEDS.snapshot()["held"])


def test_unban_calls(helix):
    rows = twitch_mod.unban_requests()
    assert rows[0]["id"] == "r1" and "status=pending" in helix[0][1]
    assert any(u["id"] == "r1" for u in twitch_mod.NEEDS.snapshot()["unban"])
    twitch_mod.unban_answer("r1", True, "ok then")
    method, path, _ = helix[1]
    assert method == "PATCH" and "unban_request_id=r1" in path and "status=approved" in path
    assert "resolution_text=ok%20then" in path
    assert not any(u["id"] == "r1" for u in twitch_mod.NEEDS.snapshot()["unban"])


def test_suspicious_calls(helix):
    twitch_mod.mark_suspicious("4", "RESTRICTED")
    assert helix[0] == ("POST", "/moderation/suspicious_users?broadcaster_id=1&moderator_id=1",
                        {"user_id": "4", "status": "RESTRICTED"})
    twitch_mod.mark_suspicious("4", "")
    assert helix[1][0] == "DELETE" and helix[1][1].endswith("&user_id=4")
    with pytest.raises(ValueError):
        twitch_mod.mark_suspicious("4", "BANNED")


def test_an_old_sign_in_asks_to_connect_again(monkeypatch):
    from sprigcast.chat.moderation import NeedsAllow

    tokens = {"access_token": "t", "user_id": "1", "login": "me", "expires_at": time.time() + 999, "scope": []}
    monkeypatch.setattr(twitch_auth, "_load", lambda: tokens)
    with pytest.raises(NeedsAllow):
        twitch_mod.warn("me", "9", "x")
    with pytest.raises(NeedsAllow):
        twitch_mod.held_answer("h", True)
