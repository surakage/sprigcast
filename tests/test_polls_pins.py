"""One poll everywhere, Twitch predictions (chat/polls.py), pins and announcements (chat/pins.py), and Auto Mod's
words kept in step with Twitch's blocked terms (chat/blocked_terms.py)."""

import time
from types import SimpleNamespace

import pytest

from sprigcast.chat import blocked_terms, pins, polls, twitch_events
from sprigcast.output import twitch_auth


@pytest.fixture
def twitch(monkeypatch):
    sent = []
    answers = {}

    def fake_send(method, path, body, token, cid):
        sent.append((method, path, body))
        for key, answer in answers.items():
            if key in path and method != "DELETE":
                return answer(method, path, body) if callable(answer) else answer
        return {}

    tokens = {"access_token": "t", "user_id": "1", "login": "me", "expires_at": time.time() + 999,
              "scope": list(twitch_auth.SCOPES.split())}
    monkeypatch.setattr(twitch_auth, "_send", fake_send)
    monkeypatch.setattr(twitch_auth, "_load", lambda: tokens)
    monkeypatch.setattr(twitch_auth, "client_id", lambda: "cid")
    return SimpleNamespace(sent=sent, answers=answers)


def line(platform, user, text):
    return SimpleNamespace(platform=platform, user=user, user_id=user, text=text, notice=False, kind="", badges=())


def test_permissions_and_events_are_asked_for():
    asked = set(twitch_auth.SCOPES.split())
    assert set(polls.SCOPES) <= asked and blocked_terms.SCOPE in asked
    kinds = {b["type"] for b in twitch_events.subscriptions("1", asked)[0]}
    assert twitch_events.VOTE_KINDS <= kinds


def test_one_poll_everywhere_adds_up(twitch, monkeypatch):
    twitch.answers["/polls"] = {"data": [{"id": "tp"}]}
    monkeypatch.setattr(polls, "_youtube_poll", lambda video, title, choices: "ym")
    monkeypatch.setattr(polls, "_youtube_close", lambda video, mid: [4, 1, 0])
    box = polls.Polls()
    out = box.start("Which game next?", ["Moss", "Bloom", "Sprig"], 60, youtube_videos=["v1"])
    assert out["open"] and set(out["places"]) == {"twitch", "youtube", "kick", "tiktok"}
    method, path, body = twitch.sent[0]
    assert (method, path) == ("POST", "/polls") and body["duration"] == 60 and len(body["choices"]) == 3
    assert body["broadcaster_id"] == "1"
    # Twitch's live event, and chat votes on Kick and TikTok (one each, numbers only, Ignore List left out)
    box.handle("channel.poll.progress", {"id": "tp", "choices": [{"id": "a", "votes": 2}, {"id": "b", "votes": 5},
                                                                 {"id": "c", "votes": 0}]})
    monkeypatch.setattr("sprigcast.ignored.skip", lambda m, commands=False: m.user == "bot")
    assert box.chat_line(line("kick", "ann", "1"))
    assert not box.chat_line(line("kick", "ann", "2"))  # one vote each
    assert box.chat_line(line("tiktok", "bo", "!vote 3"))
    assert not box.chat_line(line("kick", "bot", "1"))
    assert not box.chat_line(line("kick", "cy", "hello 1"))
    assert not box.chat_line(line("kick", "cy", "9"))  # no such choice
    assert not box.chat_line(line("twitch", "dee", "1"))  # Twitch votes in its own poll
    assert box.status()["poll"]["totals"] == [3, 5, 1]
    done = box.end()
    assert twitch.sent[-1] == ("PATCH", "/polls", {"broadcaster_id": "1", "id": "tp", "status": "TERMINATED"})
    assert done["totals"] == [7, 6, 1] and done["winners"] == [0] and not done["open"]
    assert done["byPlace"]["youtube"] == [4, 1, 0]


def test_a_place_that_cant_is_left_out(twitch):
    twitch.answers["/polls"] = {"data": [{"id": "tp"}]}
    box = polls.Polls()
    out = box.start("Pick", ["a", "b", "c", "d", "e"], 30, places=["twitch", "youtube"], youtube_videos=["v"])
    assert out["failed"] == {"youtube": "YouTube polls take 4 choices at most."}
    assert list(out["byPlace"]) == ["twitch"]
    with pytest.raises(polls.PollError):
        box.start("Again", ["a", "b"])  # one at a time


def test_nowhere_to_run_fails(twitch):
    box = polls.Polls()
    with pytest.raises(polls.PollError):
        box.start("Q", ["a", "b"], places=["youtube"])
    assert box.poll is None
    with pytest.raises(polls.PollError):
        box.start("Q", ["only one"])


def test_votes_stop_when_time_runs_out(twitch, monkeypatch):
    box = polls.Polls()
    box.start("Q", ["a", "b"], 15, places=["kick"])
    later = time.time() + 16
    monkeypatch.setattr(polls.time, "time", lambda: later)
    assert box.ends_now()
    assert not box.chat_line(line("kick", "x", "1"))


def test_predictions(twitch):
    twitch.answers["/predictions"] = lambda m, p, b: {"data": [{"id": "pr", "outcomes": [
        {"id": "o1", "title": "Win"}, {"id": "o2", "title": "Lose"}]}]} if m == "POST" else {}
    box = polls.Polls()
    out = box.predict("Do I win this round?", ["Win", "Lose"], 60)
    assert out["id"] == "pr" and twitch.sent[0][2]["prediction_window"] == 60
    box.handle("channel.prediction.progress", {"id": "pr", "title": "Do I win this round?", "outcomes": [
        {"id": "o1", "title": "Win", "users": 3, "channel_points": 900}, {"id": "o2", "title": "Lose", "users": 1}]})
    assert box.status()["prediction"]["outcomes"][0]["points"] == 900
    box.settle("lock")
    assert twitch.sent[-1][2]["status"] == "LOCKED"
    box.settle("resolve", "Win")
    assert twitch.sent[-1][2] == {"broadcaster_id": "1", "id": "pr", "status": "RESOLVED", "winning_outcome_id": "o1"}
    with pytest.raises(polls.PollError):
        box.settle("cancel")


def test_pins_and_announcements(twitch):
    pins.pin("m1", 90)
    assert twitch.sent[-1] == ("PUT", "/chat/pins?broadcaster_id=1&moderator_id=1&message_id=m1&duration_seconds=90",
                               None)
    pins.pin("m1")
    assert "duration_seconds" not in twitch.sent[-1][1]  # until the stream ends
    pins.pin("m1", 5)
    assert twitch.sent[-1][1].endswith("duration_seconds=30")
    pins.unpin("m1")
    assert twitch.sent[-1][0] == "DELETE"
    pins.say_pinned("Welcome in!")
    assert twitch.sent[-1] == ("POST", "/chat/messages", {"broadcaster_id": "1", "sender_id": "1",
                                                          "message": "Welcome in!", "pin": True})
    pins.announce("Giveaway at 8", "green")
    assert twitch.sent[-1][2] == {"message": "Giveaway at 8", "color": "green"}
    with pytest.raises(pins.PinError):
        pins.announce("   ")


def test_blocked_terms_plan():
    up, down = blocked_terms.plan(["Bad  Word", "spam", "x"], ["bad word", "Twitch*Only"])
    assert up == ["spam"] and down == ["Twitch*Only"]  # "x" is too short for Twitch


def test_blocked_terms_sync(twitch, monkeypatch):
    twitch.answers["/moderation/blocked_terms"] = lambda m, p, b: (
        {"data": [{"id": "t1", "text": "theirs"}]} if m == "GET" else {})
    applied = {}

    class FakeMod:
        def get(self):
            return {"words": ["ours", "theirs"][:1]}

        def apply(self, data):
            applied.update(data)

    monkeypatch.setattr("sprigcast.chat.automod.one", lambda: FakeMod())
    out = blocked_terms.sync()
    assert out == {"toTwitch": 1, "fromTwitch": 1, "failed": 0}
    assert ("POST", "/moderation/blocked_terms?broadcaster_id=1&moderator_id=1", {"text": "ours"}) in twitch.sent
    assert applied == {"words": ["ours", "theirs"]}
