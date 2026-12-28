"""The ticket giveaway and bets on an outcome (chat_draws.py): points go in, and come back or get paid out."""

from __future__ import annotations

import random

from sprigcast import chat_bot, chat_draws
from sprigcast.chat import ChatMessage


class Purse:
    def __init__(self, **have):
        self.have = dict(have)
        self.wallet = chat_draws.Wallet(self.spend, self.give, "Leaves")

    def spend(self, key, amount, why=""):
        if self.have.get(key, 0) < amount:
            return False
        self.have[key] -= amount
        return True

    def give(self, key, amount, name=""):
        self.have[key] = self.have.get(key, 0) + amount


def who(name, boss=False, sub=False, vip=False, place="twitch"):
    return {"key": f"{place}:{name.lower()}", "name": name, "place": place, "boss": boss, "sub": sub, "vip": vip}


MOD = who("Mod", boss=True)


def say(book, purse, person, text):
    word, *args = text.lstrip("!").split()
    return chat_draws.command(word.lower(), args, person, purse.wallet, book)


def test_tickets_cost_points_and_each_one_is_a_chance():
    book, purse = chat_draws.Draws(path=None, rnd=random.Random(3)), Purse(**{"twitch:ann": 100, "kick:ben": 30})
    ann, ben = who("Ann"), who("Ben", place="kick")
    assert say(book, purse, ann, "!ticket") == "" and say(book, purse, ann, "!giveaway") == ""  # none running
    assert say(book, purse, ann, "!giveaway open") == ""  # a viewer can't
    assert "10 Leaves a ticket, up to 3 each" in say(book, purse, MOD, "!giveaway open 10 3")
    assert "Type !ticket to enter (10 Leaves each, up to 3)" in say(book, purse, ann, "!giveaway")
    assert say(book, purse, ann, "!ticket 2") == "Ann holds 2 tickets. 🎟️" and purse.have["twitch:ann"] == 80
    assert say(book, purse, ann, "!ticket 5") == "Ann holds 3 tickets. 🎟️" and purse.have["twitch:ann"] == 70
    assert "the most tickets" in say(book, purse, ann, "!ticket")
    assert say(book, purse, ben, "!ticket 3") == "Ben holds 3 tickets. 🎟️"
    assert say(book, purse, ben, "!tickets") == "Ben, you hold 3 tickets."
    assert say(book, purse, who("Poor"), "!ticket") == "Poor, a ticket costs 10 Leaves."
    assert say(book, purse, ann, "!ticket lots") == "Ann, type !ticket or !ticket 5."
    assert say(book, purse, MOD, "!giveaway").startswith("6 tickets from 2 viewers")
    assert "closed" in say(book, purse, MOD, "!giveaway close") and "closed" in say(book, purse, who("Late"), "!ticket")
    first = say(book, purse, MOD, "!giveaway draw")
    second = say(book, purse, MOD, "!giveaway draw")  # a winner's tickets leave: the next draw is someone else
    assert {first, second} == {"🎉 The winner is Ann, with 3 tickets!", "🎉 The winner is Ben (Kick), with 3 tickets!"}
    assert say(book, purse, MOD, "!giveaway draw") == "Nobody holds a ticket."
    assert "over" in say(book, purse, MOD, "!giveaway end") and book.giveaway is None
    assert say(book, purse, MOD, "!giveaway draw").startswith("No giveaway is running")


def test_cancel_gives_every_ticket_back_and_luck_makes_a_ticket_count_for_more(tmp_path):
    book, purse = chat_draws.Draws(path=tmp_path / "draws.json"), Purse(**{"twitch:ann": 50, "twitch:sue": 50})
    book.apply({"sub_luck": 10, "ticket_cost": 5, "ticket_most": 4})
    say(book, purse, MOD, "!giveaway open")
    say(book, purse, who("Ann"), "!ticket 4")
    say(book, purse, who("Sue", sub=True), "!ticket 1")
    again = chat_draws.Draws(path=tmp_path / "draws.json", rnd=random.Random(1))  # a restart keeps the tickets
    assert again.get()["giveaway"] == {"open": True, "cost": 5, "most": 4, "people": 2, "tickets": 5}
    wins = {"Ann": 0, "Sue": 0}
    for _ in range(300):
        tickets = {k: dict(v) for k, v in again.giveaway["tickets"].items()}
        wins[again.draw()["name"]] += 1
        again.giveaway["tickets"] = tickets
    assert wins["Sue"] > wins["Ann"] * 1.5  # 1 ticket at 10 times the luck against 4 plain ones
    assert "cancelled" in say(again, purse, MOD, "!giveaway cancel") and purse.have == {"twitch:ann": 50, "twitch:sue": 50}
    again.backup(tmp_path / "copy.json")
    assert (tmp_path / "copy.json").exists()


def test_a_bet_pays_the_pool_to_the_winning_side_by_what_each_put_in():
    book, purse = chat_draws.Draws(path=None), Purse(**{"twitch:ann": 300, "twitch:ben": 100, "twitch:cat": 200})
    ann, ben, cat = who("Ann"), who("Ben"), who("Cat")
    assert say(book, purse, ann, "!bet 1 50") == "" and say(book, purse, ann, "!bet open A | B | C") == ""
    assert say(book, purse, MOD, "!bet open Will we win?") == "Type !bet open Will we win? | Yes | No"
    opened = say(book, purse, MOD, "!bet open Will we win? | Yes | No")
    assert opened == "🎲 Will we win? [1] Yes [2] No · Type !bet 1 100 to put 100 Leaves on 1."
    assert "running already" in say(book, purse, MOD, "!bet open Again? | A | B")
    assert say(book, purse, ann, "!bet 1 200") == "Ann has 200 Leaves on Yes."
    assert say(book, purse, ann, "!bet 1 100") == "Ann has 300 Leaves on Yes." and purse.have["twitch:ann"] == 0
    assert say(book, purse, ann, "!bet 2 10") == "Ann, you're already on another choice."
    assert say(book, purse, ben, "!bet 1 100") == "Ben has 100 Leaves on Yes."
    assert say(book, purse, cat, "!bet 3 10") == "Cat, pick a number from 1 to 2."
    assert say(book, purse, cat, "!bet 2 999") == "Cat, you don't have that many Leaves."
    assert say(book, purse, cat, "!bet 2 200") == "Cat has 200 Leaves on No."
    assert say(book, purse, cat, "!bet") == "Will we win? [1] Yes (400) [2] No (200) · !bet 1 100"
    assert say(book, purse, MOD, "!bet lock") == "Bets are locked. Good luck!"
    assert say(book, purse, cat, "!bet 2 1") == "Bets are locked."
    assert say(book, purse, MOD, "!bet win") == "Type !bet win and the winning number (1 to 2)."
    paid = say(book, purse, MOD, "!bet win 1")
    assert paid == "Yes it is! 600 Leaves go to 2 winners. Biggest win: Ann with 450. 🎉"
    assert purse.have == {"twitch:ann": 450, "twitch:ben": 150, "twitch:cat": 0} and book.bet is None


def test_a_bet_nobody_won_or_one_that_is_cancelled_gives_the_points_back():
    book, purse = chat_draws.Draws(path=None), Purse(**{"twitch:ann": 100, "twitch:ben": 100})
    say(book, purse, MOD, "!bet open Boss down? | Yes | No | Draw")
    say(book, purse, who("Ann"), "!bet 1 70")
    say(book, purse, who("Ben"), "!bet 2 30")
    assert say(book, purse, MOD, "!bet win 3") == "Draw it is! Nobody picked it, so everyone's Leaves are back."
    assert purse.have == {"twitch:ann": 100, "twitch:ben": 100}
    say(book, purse, MOD, "!bet open Again? | Yes | No")
    say(book, purse, who("Ann"), "!bet 1 100")
    assert say(book, purse, MOD, "!bet cancel") == "The bet is cancelled. Everyone's Leaves are back."
    assert purse.have["twitch:ann"] == 100
    book.apply({"bets": False, "giveaway": False})
    assert say(book, purse, MOD, "!bet open A | B | C") is None and say(book, purse, MOD, "!giveaway open") is None


def test_in_chat_they_use_the_chat_bots_points_and_a_win_is_not_earned_again(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="": lines.append(text))
    monkeypatch.setitem(chat_draws._ONE, "it", chat_draws.Draws(path=None))
    monkeypatch.setattr(chat_bot, "owners", lambda: {"twitch": "twitch:me"})
    chat_bot.RUN.reset()
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    chat_bot.save(data, taken={})

    def msg(text, user, badges=()):
        return ChatMessage(platform="twitch", user=user, text=text, badges=tuple(badges), user_id=user.lower())

    chat_bot.add_points("twitch:ann", 100, "Ann")
    chat_bot.add_points("twitch:ben", 100, "Ben")
    earned = chat_bot._ledger()["viewers"]["twitch:ann"]["earned"]
    assert chat_bot.heard(msg("!bet open Win? | Yes | No", "Mod", ("moderator",))).startswith("🎲 Win?")
    assert "100" in chat_bot.heard(msg("!bet 1 100", "Ann")) and chat_bot.points_of("twitch:ann") == 0
    chat_bot.heard(msg("!bet 2 100", "Ben"))
    assert "Biggest win: Ann with 200" in chat_bot.heard(msg("!bet win 1", "Mod", ("moderator",)))
    assert chat_bot.points_of("twitch:ann") == 200 and chat_bot._ledger()["viewers"]["twitch:ann"]["earned"] == earned
    data["points"]["enabled"] = False
    chat_bot.save(data, taken={})
    assert chat_bot.heard(msg("!giveaway open", "Mod", ("moderator",))) in ("", None)  # points off: not a command
