"""The quote book (chat_quotes.py, user 2026-12-21 "add a quote database to store quotes and read quotes")."""

from __future__ import annotations

import sqlite3

import pytest

import sprigcast.chat_actions  # noqa: F401 - the real runners first (see test_chat_bot)
from sprigcast import chat_bot, chat_extras, chat_quotes
from sprigcast.chat import ChatMessage


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(chat_extras, "_DATA", {"quotes": [], "viewers": {}, "streams": 0, "last_stats": {},
                                               "greeted": {}})
    monkeypatch.setattr(chat_extras, "_save", lambda: None)
    chat_quotes.use(tmp_path / "quotes.db")
    yield tmp_path / "quotes.db"
    chat_quotes.close()


def test_numbers_never_shift_and_search_finds_words(book):
    for words in ("I love cake", "Never trust a sloth", "Cake is a lie"):
        chat_quotes.add(words, "Fern", "twitch", "Stardew Valley")
    assert chat_quotes.delete(2) and not chat_quotes.delete(2)
    third = chat_quotes.add("A fourth one", "Moss")
    assert third["id"] == 4  # #2's number isn't reused
    assert chat_quotes.get(3)["text"] == "Cake is a lie"
    page = chat_quotes.listing("cake")
    assert page["total"] == 2 and page["all"] == 3 and [q["id"] for q in page["quotes"]] == [3, 1]
    assert chat_quotes.listing("#3")["quotes"][0]["id"] == 3
    assert chat_quotes.listing("100%")["total"] == 0  # % is a letter, not a wildcard
    assert chat_quotes.edit(3, "Cake is real", game="Minecraft")["game"] == "Minecraft"
    with pytest.raises(ValueError):
        chat_quotes.edit(2, "gone")
    with pytest.raises(ValueError):
        chat_quotes.add("   ")


def test_chat_reads_adds_changes_and_deletes(book):
    assert "No quotes yet" in chat_quotes.pick([])
    assert chat_quotes.chat_add(["Hello", "chat"], "Fern", "kick", "Celeste") == "Quote #1 added."
    assert chat_quotes.pick(["1"]) == '#1: "Hello chat" (Celeste, ' + chat_quotes.get(1)["at"] + ")"
    assert chat_quotes.pick(["#9"]) == "There's no quote #9."
    assert chat_quotes.pick(["hello"]).startswith("#1:")
    assert "No quote has" in chat_quotes.pick(["pizza"])
    assert chat_quotes.chat_edit(["1", "Hi", "chat"]) == "Quote #1 changed."
    assert chat_quotes.chat_edit(["one"]).startswith("Say the quote's number")
    assert chat_quotes.chat_delete(["#1"]) == "Quote #1 deleted."
    assert chat_quotes.chat_delete(["1"]) == "There's no quote #1."


def test_the_chat_bot_fill_ins_use_the_book(book, monkeypatch):
    monkeypatch.setattr(chat_bot, "_info", lambda platform, key: "Hades" if key == "game" else "")
    msg = ChatMessage(platform="twitch", user="Fern", text="!addquote x")
    assert chat_bot.fill("{addquote}", msg, ["Run", "it", "back"], 1) == "Quote #1 added."
    assert chat_quotes.get(1)["game"] == "Hades" and chat_quotes.get(1)["addedBy"] == "Fern"
    assert chat_bot.fill("{quote}", msg, ["1"], 1).startswith('#1: "Run it back" (Hades')
    assert chat_bot.dry_fill("{subquote}", msg, ["1"], 1) == "Quote #1 deleted."
    assert chat_quotes.get(1) is not None  # a preview deletes nothing
    assert chat_bot.fill("{editquote}", msg, ["1", "Go", "again"], 1) == "Quote #1 changed."
    assert chat_bot.fill("{subquote}", msg, ["1"], 1) == "Quote #1 deleted."
    names = {p[0] for p in chat_bot.PRESETS}
    assert {"quote", "addquote", "subquote"} <= names


def test_old_quotes_move_in_once_in_order(tmp_path, monkeypatch):
    saved = []
    monkeypatch.setattr(chat_extras, "_DATA", {"quotes": [{"text": "first", "by": "Fern", "at": "2026-12-16"},
                                                          {"text": "second", "by": "Moss", "at": "2026-12-17"}],
                                               "viewers": {}, "streams": 0, "last_stats": {}, "greeted": {}})
    monkeypatch.setattr(chat_extras, "_save", lambda: saved.append(list(chat_extras._DATA["quotes"])))
    chat_quotes.use(tmp_path / "q.db")
    try:
        assert [q["text"] for q in chat_quotes.listing(newest_first=False)["quotes"]] == ["first", "second"]
        assert chat_quotes.get(1)["addedBy"] == "Fern" and saved == [[]]
        out = tmp_path / "backup.db"
        assert chat_quotes.backup(out) == 2
        assert sqlite3.connect(out).execute("SELECT COUNT(*) FROM quotes").fetchone()[0] == 2
    finally:
        chat_quotes.close()


def test_the_api_reads_and_changes_the_book(book):
    from sprigcast.control.native import FEATURES, NativeApi

    assert "chatbot.quotes" in FEATURES
    api = NativeApi.__new__(NativeApi)
    added = api.chatbot_quotes({"add": "From the phone", "game": "Tetris"})
    assert added["changed"]["id"] == 1 and added["all"] == 1
    assert api.chatbot_quotes({"number": 1, "text": "From my phone"})["changed"]["text"] == "From my phone"
    assert api.chatbot_quotes({"number": 1, "delete": True})["all"] == 0


def test_a_number_no_book_could_hold_is_just_not_there(book):
    chat_quotes.add("Cake is great")
    long = "9" * 25
    for answer in (chat_quotes.pick([long]), chat_quotes.chat_delete([long]), chat_quotes.chat_edit([long, "new"])):
        assert answer.startswith("There's no quote #")
    assert chat_quotes.listing(f"#{long}")["total"] == 0
    assert chat_quotes.chat_delete(["²"]) == "Say the quote's number, like !subquote 12."
    assert chat_quotes.chat_edit(["²", "new"]).startswith("Say the quote's number")
    assert "No quote has" in chat_quotes.pick(["²"]) and chat_quotes.count() == 1


def test_the_raffle_answers_in_the_chat_it_was_asked_in(monkeypatch):
    said = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=(), **_k: said.append(places))
    monkeypatch.setattr(chat_extras, "open_raffle", lambda: None)
    line = ChatMessage(platform="youtube", user="Mod", text="!raffle open", badges=("moderator",), room="abc")
    chat_bot._raffle_gate(chat_bot.preset("raffle"), line, ["open"], True)
    assert said == [("youtube@abc",)]
