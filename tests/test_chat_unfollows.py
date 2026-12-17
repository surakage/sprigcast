"""Unfollows (Twitch only, user 2026-12-17): who left your follower list, and who came back."""

import pytest

from sprigcast import chat_unfollows
from sprigcast.output import twitch_auth


def test_first_look_only_notes_who_follows_then_leavers_and_returners_show():
    account: dict = {}
    assert chat_unfollows.compare(account, {"1": "Fern", "2": "Moss", "3": "Ivy"}, 100) == []
    assert account["unfollows"] == []
    gone = chat_unfollows.compare(account, {"1": "Fern", "3": "Ivy"}, 200)
    assert gone == [{"id": "2", "name": "Moss", "left": 200, "back": 0}]
    chat_unfollows.compare(account, {"1": "Fern", "2": "Moss", "3": "Ivy", "4": "Oak"}, 300)
    assert account["unfollows"] == [{"id": "2", "name": "Moss", "left": 200, "back": 300}]
    assert account["checked"] == 300 and len(account["followers"]) == 4


def _pages(monkeypatch, pages, total):
    asked = []

    def helix_get(path_for, scope=None):
        asked.append(path_for("42"))
        assert scope == twitch_auth.FOLLOWERS_SCOPE
        return dict(pages[len(asked) - 1], total=total)

    monkeypatch.setattr(twitch_auth, "helix_get", helix_get)
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "suraruisuh")
    return asked


def test_reads_every_page(monkeypatch):
    asked = _pages(monkeypatch, [
        {"data": [{"user_id": "1", "user_name": "Fern"}], "pagination": {"cursor": "abc"}},
        {"data": [{"user_id": "2", "user_login": "moss"}], "pagination": {}},
    ], total=2)
    assert chat_unfollows.read_followers() == ("42", "suraruisuh", {"1": "Fern", "2": "moss"})
    assert asked[1].endswith("&after=abc") and "first=100" in asked[0]


def test_a_list_that_doesnt_add_up_is_thrown_away(monkeypatch):
    _pages(monkeypatch, [{"data": [{"user_id": "1"}], "pagination": {}}], total=500)
    with pytest.raises(chat_unfollows.Uneven):
        chat_unfollows.read_followers()


def test_check_saves_per_account_and_forget(monkeypatch):
    lists = iter([{"1": "Fern", "2": "Moss"}, {"1": "Fern"}])
    monkeypatch.setattr(chat_unfollows, "read_followers", lambda: ("42", "suraruisuh", next(lists)))
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "suraruisuh")
    chat_unfollows.check()
    assert [u["name"] for u in chat_unfollows.check()] == ["Moss"]
    shown = chat_unfollows.unfollows()
    assert shown["login"] == "suraruisuh" and shown["followers"] == 1 and shown["unfollows"][0]["id"] == "2"
    assert chat_unfollows.forget("2") == 1 and chat_unfollows.unfollows()["unfollows"] == []


def test_old_sign_in_says_connect_again(monkeypatch):
    def helix_get(path_for, scope=None):
        raise twitch_auth.MissingScope("old")

    monkeypatch.setattr(twitch_auth, "helix_get", helix_get)
    with pytest.raises(twitch_auth.MissingScope):
        chat_unfollows.check()
    assert "Connect Twitch again" in chat_unfollows.unfollows()["problem"]


def test_tick_off_does_nothing_on_looks_a_minute_later_on_a_worker(monkeypatch):
    from sprigcast.core import workers

    ran = []
    monkeypatch.setattr(workers, "run", lambda job, name="": ran.append(name) or job())
    monkeypatch.setattr(chat_unfollows, "check", list)
    chat_unfollows.tick(0.0)
    assert ran == []
    chat_unfollows.set_on(True)
    chat_unfollows.tick(10.0)
    assert ran == []  # not while SprigCast is starting
    chat_unfollows.tick(10.0 + chat_unfollows.FIRST_AFTER_S)
    assert ran == ["unfollows"]
    chat_unfollows.tick(20.0 + chat_unfollows.FIRST_AFTER_S)
    assert ran == ["unfollows"]  # the next one in 30 minutes
    chat_unfollows.check_now()
    chat_unfollows.tick(21.0 + chat_unfollows.FIRST_AFTER_S)
    assert ran == ["unfollows", "unfollows"]


def test_control_api(monkeypatch):
    from test_control_api import FakeHost, _collection

    from sprigcast.control.native import FEATURES, NativeApi

    api = NativeApi(FakeHost(_collection()))
    assert "chatbot.unfollows" in FEATURES
    assert api.run("chatbot.unfollows", {"track": True})["on"] is True
    assert chat_unfollows.is_on()
    assert api.run("chatbot.unfollows", {"track": False, "forget": "all"})["unfollows"] == []
