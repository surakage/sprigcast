"""Points games in chat (chat_games, user 2026-12-17): bets, the house games, duels and pots."""

from __future__ import annotations

import random

import pytest

from sprigcast import chat_games as g


class _Bank:
    def __init__(self, **points):
        self.points = dict(points)
        self.saved = 0

    def points_of(self, key):
        return self.points.get(key, 0)

    def add(self, key, amount, name=""):
        self.points[key] = max(0, self.points.get(key, 0) + amount)
        return self.points[key]

    def save(self):
        self.saved += 1

    def bank(self):
        return g.Bank(self.points_of, self.add, self.save, "Leaves")


@pytest.fixture(autouse=True)
def table():
    g.TABLE.reset()
    g.TABLE.given.clear()  # (kept per day, not per stream)
    g.show("", "")
    yield
    g.TABLE.reset()
    g.show("", "")


def games(**over):
    return g.clean({"enabled": True, **over})


class _Rnd:
    """random with set answers: random() from `rolls`, choice() picks from `picks` in order."""

    def __init__(self, rolls=(0.0,), picks=()):
        self.rolls, self.picks = list(rolls), list(picks)

    def random(self):
        return self.rolls.pop(0) if self.rolls else 0.0

    def choice(self, seq):
        return self.picks.pop(0) if self.picks else seq[0]


def play(game, args, key="twitch:1", name="Fern", bank=None, rnd=None, now=100.0, live=True, settings=None,
         find=lambda name: ("twitch:2", "Moss")):
    said = []
    out = g.play(game, args, key, name, "twitch", False, settings or games(), bank.bank(), now, live, said.append,
                 find, rnd or _Rnd())
    return out, said


def test_clean_keeps_words_apart_and_bets_in_range():
    data = g.clean({"enabled": True, "words": {"slots": "roulette"}, "min_bet": 50, "max_bet": 5})
    assert data["words"]["slots"] == "slots"  # a word used twice falls back
    assert data["min_bet"] == 50 and data["max_bet"] == 50
    assert g.words(g.clean({})) == {}  # off by default
    assert set(g.words(games())) == {"roulette", "slots", "coinflip", "duel", "pot", "heist", "emotebingo", "give",
                                     "trade", "bigwins", "accept"}


def test_bets_read_numbers_all_half_and_percent():
    s = games(max_bet=1000)
    assert g.bet_of("250", 900, s) == 250 and g.bet_of("1,200", 5000, s) == 1000
    assert g.bet_of("all", 300, s) == 300 and g.bet_of("half", 300, s) == 150 and g.bet_of("10%", 300, s) == 30
    assert g.bet_of("lots", 300, s) is None


def test_roulette_wins_doubles_and_losses_take_the_bet():
    bank = _Bank(**{"twitch:1": 200})
    out, _ = play("roulette", ["100"], bank=bank, rnd=_Rnd([0.1]))
    assert bank.points["twitch:1"] == 300 and "won 100" in out
    out, _ = play("roulette", ["100"], bank=bank, rnd=_Rnd([0.9]), now=200.0)
    assert bank.points["twitch:1"] == 200 and "lost 100" in out


def test_cooldown_short_and_live_only():
    bank = _Bank(**{"twitch:1": 50})
    assert "smallest bet" in play("roulette", ["5"], bank=bank)[0]
    assert "you have 50" in play("roulette", ["60"], bank=bank, now=100.0 + g.HINT_GAP_S)[0]
    play("roulette", ["20"], bank=bank, rnd=_Rnd([0.9]))
    assert play("roulette", ["20"], bank=bank, now=110.0)[0] == ""  # the spam gate keeps it quiet
    assert "when the stream is live" in play("slots", ["20"], bank=bank, now=500.0, live=False)[0]


def test_slots_pay_pairs_triples_and_the_jackpot():
    assert g.spin(_Rnd(picks=["🍃", "🍃", "🌸"]))[1] == g.PAIR_PAYS
    assert g.spin(_Rnd(picks=["🌸"] * 3))[1] == g.THREE_PAYS
    assert g.spin(_Rnd(picks=["🦥"] * 3))[1] == g.JACKPOT_PAYS
    assert g.spin(_Rnd(picks=["🍃", "🌸", "🍯"]))[1] == 0
    bank = _Bank(**{"twitch:1": 100})
    out, _ = play("slots", ["100"], bank=bank, rnd=_Rnd(picks=["🦥"] * 3))
    assert bank.points["twitch:1"] == 1500 and "JACKPOT" in out
    # over many spins the slots come out about even, so points don't run away
    rnd = random.Random(7)
    paid = sum(g.spin(rnd)[1] for _ in range(20000)) / 20000
    assert 0.9 < paid < 1.1


def test_coinflip_needs_a_side():
    bank = _Bank(**{"twitch:1": 100})
    assert "heads|tails" in play("coinflip", ["50"], bank=bank)[0]
    out, _ = play("coinflip", ["tails", "50"], bank=bank, rnd=_Rnd(picks=["tails"]))
    assert bank.points["twitch:1"] == 150 and "won 50" in out


def test_a_duel_waits_for_accept_and_the_winner_takes_the_bet():
    bank = _Bank(**{"twitch:1": 100, "twitch:2": 80})
    out, _ = play("duel", ["@Moss", "50"], bank=bank)
    assert "challenges Moss" in out and bank.points == {"twitch:1": 100, "twitch:2": 80}
    said = []
    assert "beats" in g.play("accept", [], "twitch:2", "Moss", "twitch", False, games(), bank.bank(), 105.0, True,
                             said.append, lambda n: ("", ""), _Rnd([0.1]))
    assert bank.points == {"twitch:1": 150, "twitch:2": 30}


def test_an_unanswered_duel_ends_quietly():
    bank = _Bank(**{"twitch:1": 100, "twitch:2": 80})
    play("duel", ["@Moss", "50"], bank=bank)
    said = []
    g.tick(100.0 + g.DUEL_ASK_S + 1, bank.bank(), lambda text, place: said.append(text))
    assert "didn't answer" in said[0] and not g.TABLE.duels and bank.points["twitch:1"] == 100


def test_a_pot_pays_one_winner_by_share_and_needs_two():
    bank = _Bank(**{"twitch:1": 300, "twitch:2": 100, "twitch:3": 100})
    s = games(pot_join_s=30)
    assert "opened a pot" in play("pot", ["300"], bank=bank, settings=s)[0]
    assert "in the pot" in play("pot", ["100"], key="twitch:2", name="Moss", bank=bank, settings=s)[0]
    said = []
    g.tick(140.0, bank.bank(), lambda text, place: said.append(text), _Rnd([0.5]))  # 0.5 of 400 = Fern's share
    assert "Fern wins the pot of 400" in said[0] and "75% chance" in said[0]
    assert bank.points == {"twitch:1": 400, "twitch:2": 0, "twitch:3": 100}
    play("pot", ["50"], key="twitch:3", name="Ivy", bank=bank, settings=s, now=300.0)
    said.clear()
    g.tick(400.0, bank.bank(), lambda text, place: said.append(text))
    assert "Nothing was lost" in said[0] and bank.points["twitch:3"] == 100


def test_a_player_who_spent_their_points_gives_only_what_is_left():
    bank = _Bank(**{"twitch:1": 100, "twitch:2": 100})
    play("pot", ["100"], bank=bank)
    play("pot", ["100"], key="twitch:2", name="Moss", bank=bank)
    bank.points["twitch:2"] = 20  # spent on something else meanwhile
    said = []
    g.tick(1000.0, bank.bank(), lambda text, place: said.append(text), _Rnd([0.99]))
    assert bank.points == {"twitch:1": 0, "twitch:2": 120}


def test_help_lines_go_to_a_viewer_once_per_gap():
    """Typing a game wrong over and over can't flood chat: one help line per viewer per HINT_GAP_S."""
    bank = _Bank(**{"twitch:1": 50, "twitch:3": 50})
    assert "Use !slots <bet>" in play("slots", [], bank=bank, now=100.0)[0]
    assert play("slots", [], bank=bank, now=101.0)[0] == ""
    assert play("roulette", ["5"], bank=bank, now=102.0)[0] == ""  # any help line counts
    assert "Use !slots" in play("slots", [], key="twitch:3", bank=bank, now=102.0)[0]  # someone else still gets it
    assert "Use !slots" in play("slots", [], bank=bank, now=100.0 + g.HINT_GAP_S)[0]
    assert "when the stream is live" in play("slots", ["20"], bank=bank, now=500.0, live=False)[0]
    assert play("slots", ["20"], bank=bank, now=501.0, live=False)[0] == ""
    assert bank.points == {"twitch:1": 50, "twitch:3": 50}  # nothing was bet


def test_someone_with_a_duel_waiting_cannot_start_another():
    bank = _Bank(**{"twitch:1": 100, "twitch:2": 100, "twitch:3": 100})
    assert "challenges Moss" in play("duel", ["@moss", "10"], bank=bank)[0]
    # Moss was challenged: Moss can't challenge someone else meanwhile, and nobody can challenge Fern
    out, _ = play("duel", ["@rue", "10"], key="twitch:2", name="Moss", bank=bank, now=101.0,
                  find=lambda name: ("twitch:3", "Rue"))
    assert "already has a duel waiting" in out
    out, _ = play("duel", ["@fern", "10"], key="twitch:3", name="Rue", bank=bank, now=102.0,
                  find=lambda name: ("twitch:1", "Fern"))
    assert "already has a duel waiting" in out
    assert len(g.TABLE.duels) == 1


class _BoardBank(_Bank):
    def __init__(self, **points):
        super().__init__(**points)
        self.records = []

    def bank(self):
        return g.Bank(self.points_of, self.add, self.save, "Leaves", lambda k, net, name: self.records.append((k, net)),
                      lambda key: {"wins": [{"name": "Fern", "best": 900}, {"name": "Moss", "best": 300}],
                                   "streak": {"name": "Moss", "best": 4}, "mine": {"best": 300, "streak": 1}})


def test_each_play_is_recorded_for_the_board_and_wins_answers():
    bank = _BoardBank(**{"twitch:1": 500, "twitch:2": 500})
    play("roulette", ["100"], bank=bank, rnd=_Rnd([0.1]))
    play("roulette", ["50"], bank=bank, rnd=_Rnd([0.9]), now=200.0)
    assert bank.records == [("twitch:1", 100), ("twitch:1", -50)]
    play("duel", ["@moss", "40"], bank=bank, now=300.0)
    g.play("accept", [], "twitch:2", "Moss", "twitch", False, games(), bank.bank(), 301.0, True, lambda t: None,
           lambda n: ("", ""), _Rnd([0.9]))  # the second player wins
    assert bank.records[-2:] == [("twitch:2", 40), ("twitch:1", -40)]
    out, _ = play("wins", [], bank=bank, name="Moss", now=400.0)
    assert out.startswith("🏆 Biggest wins this month: 1. Fern 900 · 2. Moss 300 Leaves.")
    assert "Best streak: Moss, 4 in a row." in out and "Moss: best 300, 1 in a row now." in out and len(out) <= 200
    assert play("wins", [], bank=bank, now=401.0)[0] == ""  # once per HINT_GAP_S each
    assert "No wins yet" in play("wins", [], key="twitch:9", bank=_Bank())[0]


def test_the_loss_limit_stops_a_viewer_going_further_down_this_stream():
    bank = _Bank(**{"twitch:1": 10_000})
    s = games(loss_limit=300, max_bet=1000)
    play("roulette", ["200"], bank=bank, rnd=_Rnd([0.9]), settings=s)  # lost 200: 100 of room left
    out, _ = play("roulette", ["150"], bank=bank, settings=s, now=200.0)
    assert "up to 100 more Leaves this stream" in out and bank.points["twitch:1"] == 9_800
    play("roulette", ["100"], bank=bank, rnd=_Rnd([0.9]), settings=s, now=300.0)  # now 300 down: the limit
    assert "the games' limit for this stream" in play("slots", ["10"], bank=bank, settings=s, now=400.0)[0]
    g.TABLE.lost["twitch:1"] -= 250  # a win gives room back (as _settle does)
    assert "lost 200" in play("roulette", ["200"], bank=bank, rnd=_Rnd([0.9]), settings=s, now=500.0)[0]
    g.TABLE.reset()  # a new stream
    assert g.room("twitch:1", s) == 300 and g.room("twitch:1", games(loss_limit=0)) is None


def test_the_card_hears_big_moments_only():
    bank = _Bank(**{"twitch:1": 5_000, "twitch:2": 5_000})
    play("roulette", ["100"], bank=bank, rnd=_Rnd([0.1]))
    assert g.SHOWN["kind"] == ""  # a small win isn't a moment
    play("slots", ["100"], bank=bank, rnd=_Rnd(picks=["🦥", "🦥", "🦥"]), now=200.0)
    assert g.SHOWN["kind"] == "jackpot" and g.SHOWN["small"] == "Three Sloths!" and g.SHOWN["at"] == 200.0
    play("pot", ["100"], bank=bank, now=300.0)
    assert g.SHOWN["kind"] == "pot" and g.SHOWN["ends"] == 300.0 + 60
    g.tick(400.0, bank.bank(), lambda text, place: None)  # nobody joined: the pot's card goes
    assert g.SHOWN["kind"] == ""


def test_a_partner_cheers_a_win_and_droops_at_a_loss_in_chat_and_on_the_card():
    pals = {"twitch:1": "moplet", "twitch:2": "pilfurr-glimmer"}

    class _PalBank(_Bank):
        def bank(self):
            return g.Bank(self.points_of, self.add, self.save, "Leaves",
                          partner=lambda key, won: {"critter": pals[key], "move": "cheer" if won else "droop",
                                                    "level": 5, "touch": None} if key in pals else None)

    bank = _PalBank(**{"twitch:1": 5_000, "twitch:2": 5_000, "twitch:3": 5_000})
    assert play("roulette", ["600"], bank=bank, rnd=_Rnd([0.1]))[0].endswith("now has 5,600! Moplet cheers!")
    assert g.SHOWN["partners"][0]["move"] == "cheer"
    assert play("roulette", ["100"], bank=bank, rnd=_Rnd([0.9]), now=200.0)[0].endswith("Moplet droops.")
    out, _ = play("roulette", ["100"], key="twitch:3", bank=bank, rnd=_Rnd([0.9]), now=300.0)
    assert out.endswith("now has 4,900.")  # no partner: no critter words
    play("duel", ["@moss", "40"], bank=bank, now=400.0)
    out = g.play("accept", [], "twitch:2", "Moss", "twitch", False, games(), bank.bank(), 401.0, True, lambda t: None,
                 lambda n: ("", ""), _Rnd([0.9]))
    assert out.endswith("Pilfurr cheers! Moplet droops.")
    assert [c["critter"] for c in g.SHOWN["partners"]] == ["pilfurr-glimmer", "moplet"]


# Heist, Emote Bingo, gifts and trades (user 2026-12-28, the chat bot review) ---------------------------------------


def _crew_bank(**points):
    bank = _Bank(**points)
    pals = {"twitch:2": {"critter": "moplet", "move": "cheer"}}
    return bank, g.Bank(bank.points_of, bank.add, bank.save, "Leaves", partner=lambda key, won: pals.get(key))


def test_a_heist_gathers_a_crew_and_each_one_rolls_on_their_own():
    bank, b = _crew_bank(**{"twitch:1": 100, "twitch:2": 100})
    s = games(heist_join_s=30)
    said = []
    assert "planning a heist" in g.play("heist", ["100"], "twitch:1", "Fern", "twitch", False, s, b, 100.0, True,
                                        said.append, lambda n: ("", ""))
    assert "joins the heist" in g.play("heist", ["50"], "twitch:2", "Moss", "twitch", False, s, b, 101.0, True,
                                       said.append, lambda n: ("", ""))
    assert g.SHOWN["kind"] == "heist" and bank.points == {"twitch:1": 100, "twitch:2": 100}  # nothing moves yet
    out = []
    g.tick(131.0, b, lambda text, place: out.append(text), _Rnd([0.9, 0.1]), s)  # Fern caught, Moss out
    assert bank.points == {"twitch:1": 0, "twitch:2": 130}
    assert "Moss (+30)" in out[0] and "Caught: Fern" in out[0] and "Moplet cheers!" in out[0]
    assert g.SHOWN["kind"] == "heist_win" and not g.TABLE.heists


def test_heist_odds_grow_with_the_crew_and_a_partner_but_stay_under_even():
    s = games()
    assert g.heist_chance(s, 1, False) == 50
    assert g.heist_chance(s, 3, True) == 50 + 4 + g.PARTNER_BONUS
    best = g.heist_chance(s, 50, True)
    assert best == 50 + g.CREW_MOST + g.PARTNER_BONUS and best / 100 * g.HEIST_PAYS < 1.0


def test_emote_bingo_is_for_moderators_and_the_first_lone_emote_wins():
    bank, b = _crew_bank(**{"twitch:2": 10})
    s = games(bingo_emotes="Kappa 🦥 🍯", bingo_prize=150)
    said = []
    assert g.play("bingo", [], "twitch:1", "Fern", "twitch", False, s, b, 100.0, True, said.append,
                  lambda n: ("", "")) == ""  # a viewer can't start one
    assert "Emote Bingo!" in g.play("bingo", [], "twitch:9", "Boss", "twitch", True, s, b, 100.0, True, said.append,
                                    lambda n: ("", ""), _Rnd(picks=["🍯"]))
    assert g.bingo_heard("🦥 🦥", "twitch:2", "Moss", "twitch", s, b, 101.0) == ""  # the wrong one
    assert g.bingo_heard("Kappa 🍯", "twitch:2", "Moss", "twitch", s, b, 101.0) == ""  # two at once don't count
    won = g.bingo_heard("lol 🍯🍯", "twitch:2", "Moss", "twitch", s, b, 102.0)
    assert "BINGO! Moss" in won and bank.points["twitch:2"] == 160 and not g.TABLE.bingos


def test_an_emote_bingo_nobody_finds_tells_the_emote():
    bank, b = _crew_bank()
    s = games(bingo_s=30)
    g.play("bingo", [], "twitch:9", "Boss", "twitch", True, s, b, 100.0, True, lambda t: None, lambda n: ("", ""),
           _Rnd(picks=["🌙"]))
    out = []
    g.tick(131.0, b, lambda text, place: out.append(text), games=s)
    assert "was 🌙" in out[0] and g.SHOWN["kind"] == ""


class _Pouch:
    """critter_items' Bag and Pouch for the tests."""

    def __init__(self, monkeypatch, **have):
        from sprigcast import critter_items

        self.have = {k: dict(v) for k, v in have.items()}
        monkeypatch.setattr(critter_items, "inventory", lambda key: dict(self.have.get(key, {})))
        monkeypatch.setattr(critter_items, "take", self.take)
        monkeypatch.setattr(critter_items, "add", self.add)
        monkeypatch.setattr(g, "caught_one", lambda key: key not in self.fresh)
        self.fresh: set[str] = set()

    def take(self, key, item):
        if not self.have.get(key, {}).get(item):
            return False
        self.have[key][item] -= 1
        return True

    def add(self, key, item, n=1, name=""):
        mine = self.have.setdefault(key, {})
        mine[item] = mine.get(item, 0) + n
        return mine[item]


def _item_play(game, args, key="twitch:1", name="Fern", now=100.0, live=False):
    said = []
    return g.play(game, args, key, name, "twitch", False, games(), _Bank().bank(), now, live, said.append,
                  lambda n: ("twitch:2", "Moss") if key == "twitch:1" else ("twitch:1", "Fern"))


def test_a_gift_waits_for_accept_even_off_stream(monkeypatch):
    pouch = _Pouch(monkeypatch, **{"twitch:1": {"honey": 3}})
    assert "wants to give Moss 2 Honey Basket" in _item_play("give", ["@Moss", "honey", "basket", "2"])
    assert pouch.have["twitch:1"]["honey"] == 3  # nothing moves before the yes
    assert "Moss got 2 Honey Basket from Fern" in _item_play("accept", [], "twitch:2", "Moss", now=110.0)
    assert pouch.have == {"twitch:1": {"honey": 1}, "twitch:2": {"honey": 2}}


def test_a_gift_of_what_they_dont_have_is_refused(monkeypatch):
    _Pouch(monkeypatch, **{"twitch:1": {"honey": 1}})
    assert "you have 1 Honey Basket" in _item_play("give", ["@Moss", "honey", "x3"])
    assert not g.TABLE.offers


def test_a_trade_swaps_both_or_nothing(monkeypatch):
    pouch = _Pouch(monkeypatch, **{"twitch:1": {"honey": 1}, "twitch:2": {"moon": 1}})
    assert "offers Moss 1 Honey Basket for 1 Moon Basket" in _item_play("trade", ["@Moss", "honey", "for", "moon"])
    pouch.have["twitch:2"]["moon"] = 0  # Moss used it meanwhile
    assert "nothing changed hands" in _item_play("accept", [], "twitch:2", "Moss", now=105.0)
    assert pouch.have["twitch:1"] == {"honey": 1}
    pouch.have["twitch:2"]["moon"] = 1
    _item_play("trade", ["@Moss", "honey", "for", "moon"], now=200.0)
    assert "Trade done" in _item_play("accept", [], "twitch:2", "Moss", now=205.0)
    assert pouch.have == {"twitch:1": {"honey": 0, "moon": 1}, "twitch:2": {"moon": 0, "honey": 1}}


def test_an_unanswered_offer_ends_and_nothing_moves(monkeypatch):
    pouch = _Pouch(monkeypatch, **{"twitch:1": {"honey": 1}})
    _item_play("give", ["@Moss", "honey"])
    out = []
    g.tick(100.0 + g.DUEL_ASK_S + 1, None, lambda text, place: out.append(text))
    assert "didn't answer Fern's gift" in out[0] and not g.TABLE.offers and pouch.have["twitch:1"]["honey"] == 1


def test_a_fresh_account_cant_hand_on_its_free_baskets(monkeypatch):
    pouch = _Pouch(monkeypatch, **{"twitch:1": {"jar": 10}})
    pouch.fresh.add("twitch:1")
    assert "catch a critter first" in _item_play("give", ["@Moss", "basket", "5"])
    assert not g.TABLE.offers


def test_one_viewer_hands_on_at_most_a_days_worth(monkeypatch):
    pouch = _Pouch(monkeypatch, **{"twitch:1": {"jar": 40}})
    _item_play("give", ["@Moss", "basket", "15"])
    _item_play("accept", [], "twitch:2", "Moss", now=105.0)
    assert g.given_today("twitch:1") == 15
    assert "5 more items today" in _item_play("give", ["@Moss", "basket", "10"], now=200.0)
    assert pouch.have["twitch:2"]["jar"] == 15


def test_nothing_changes_hands_mid_battle(monkeypatch):
    _Pouch(monkeypatch, **{"twitch:1": {"honey": 2}})
    monkeypatch.setattr(g, "in_battle", lambda *keys: True)
    assert "battle is over" in _item_play("give", ["@Moss", "honey"])
