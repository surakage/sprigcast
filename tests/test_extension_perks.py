"""Bits boosts and subscriber perks in the Twitch extension (user 2026-12-24)."""

import types

import pytest


@pytest.fixture
def perks(monkeypatch, tmp_path):
    from sprigcast import acorn_extras, community, extension_perks, viewer_requests

    monkeypatch.setattr(community, "account_file", lambda name: tmp_path / name)
    monkeypatch.setattr(acorn_extras, "save", lambda: None)
    for module in (acorn_extras, viewer_requests):
        module.forget()
    extension_perks._DATA.clear()
    extension_perks._TIERS.clear()
    yield extension_perks
    for module in (acorn_extras, viewer_requests):
        module.forget()
    extension_perks._DATA.clear()
    extension_perks._TIERS.clear()


@pytest.fixture
def wallet(monkeypatch):
    from sprigcast import chat_bot, viewer_requests

    points = {"twitch:7": 1000}
    monkeypatch.setattr(chat_bot, "points_of", lambda key: points.get(key, 0))
    monkeypatch.setattr(chat_bot, "refund", lambda key, n, name="": points.__setitem__(key, points.get(key, 0) + n))
    monkeypatch.setattr(chat_bot, "save_points", lambda: None)
    monkeypatch.setattr(viewer_requests, "_points", lambda place="twitch": (True, "leaves"))

    def charge(key, cost, place="twitch"):
        if points.get(key, 0) < cost:
            return "Not enough."
        points[key] -= cost
        return ""

    monkeypatch.setattr(viewer_requests, "charge", charge)
    monkeypatch.setattr(viewer_requests, "give_back", lambda key, cost, name="": points.__setitem__(key, points[key] + cost))
    return points


def test_twitch_says_who_is_subscribed_once_per_viewer_and_nobody_when_it_cant(perks, monkeypatch):
    asked = []

    def ask(uids):
        asked.append(sorted(uids))
        return {"7": 3, "8": 1}

    monkeypatch.setattr(perks, "_ask", ask)
    assert perks.tiers({"7", "8", "9", "not-an-id"}, now=0.0) == {"7": 3, "8": 1, "9": 0}
    assert perks.tiers({"7", "9"}, now=60.0) == {"7": 3, "9": 0} and len(asked) == 1  # kept ten minutes
    assert perks.tiers({"7"}, now=700.0) == {"7": 3} and len(asked) == 2
    assert [perks.back_of(t) for t in (0, 1, 2, 3, 9)] == [0, 10, 20, 30, 0]

    def away(uids):
        raise OSError("no network")

    monkeypatch.setattr(perks, "_ask", away)
    assert perks.tiers({"10"}, now=701.0) == {} and "couldn't be asked" in perks.WHY_NOT[0]
    perks.change(subs=False)
    assert perks.back_of(3) == 0 and perks.shown() is None and perks.tiers({"11"}, now=702.0) == {}
    perks.change(subs=True, back=[5, 99, "x"])
    assert perks.shown() == [10, 20, 30]  # nonsense: the usual numbers
    perks.change(back=[5, 99, 0])
    assert perks.shown() == [5, 50, 0]


def test_a_subscriber_gets_part_of_their_points_back_and_a_no_returns_only_the_rest(perks, wallet):
    from sprigcast import extension_acts, viewer_requests

    viewer_requests.load().update({"enabled": True, "list": "Sing a song, 400"})
    item = viewer_requests.items()[0]["id"]
    act = {"user": "7", "name": "Fern", "kind": "request", "id": item}
    told = extension_acts.handle([{**act, "tier": 2}], {})["7"]
    assert told.endswith("Subscriber perk: 80 leaves back.") and wallet["twitch:7"] == 680
    row = viewer_requests.waiting()[-1]
    assert row["cost"] == 320
    viewer_requests.decline(row["n"])
    assert wallet["twitch:7"] == 1000  # exactly what they had: nothing gained by asking
    told = extension_acts.handle([act], {})["7"]  # not subscribed (no tier from Twitch): the full price
    assert "perk" not in told and wallet["twitch:7"] == 600
    perks.change(subs=False)
    assert "perk" not in extension_acts.handle([{**act, "tier": 3}], {})["7"] and wallet["twitch:7"] == 200


def test_a_boost_plays_for_bits_and_is_saved_when_it_cant_be_played(perks, wallet, monkeypatch):
    from sprigcast import acorn_extras, extension_acts

    played = []

    def boost(key, name, item):
        if item != "hint":
            return False, "No round is on."
        played.append((key, name, item))
        return True, "A letter is shown!"

    game = types.SimpleNamespace(extension_boost=boost)
    monkeypatch.setattr(extension_acts, "_loaded", lambda kind: game if kind == "word_bloom" else None)
    found = {"word_bloom": {}}
    act = {"user": "7", "name": "Fern", "kind": "boost", "part": "word_bloom", "id": "hint"}
    assert extension_acts.handle([act], found)["7"] == "That one is for Bits."  # no receipt, nothing saved
    assert extension_acts.handle([{**act, "bits": 50}], found)["7"] == "A letter is shown!" and len(played) == 1
    told = extension_acts.handle([{**act, "id": "skip", "bits": 50}], found)["7"]
    assert told.startswith("No round is on.") and "saved for you" in told
    assert acorn_extras.pouch("twitch:7") == {"boost:word_bloom:skip": 1}
    told = extension_acts.handle([{**act, "part": "pond_cast", "id": "cast", "bits": 100}], found)["7"]  # not added
    assert "isn't on" in told and acorn_extras.pouch("twitch:7")["boost:pond_cast:cast"] == 1
    acorn_extras.pouch_add("twitch:7", "boost:word_bloom:hint", 1, "Fern")
    assert extension_acts.handle([{**act, "saved": True}], found)["7"] == "A letter is shown!"  # the saved one
    assert "boost:word_bloom:hint" not in acorn_extras.pouch("twitch:7") and len(played) == 2
    assert extension_acts.handle([{**act, "part": "roulette", "bits": 50}], found) == {}  # not a game with boosts
    kept = extension_acts.kept_all([{**act, "bits": 50}])["7"]  # off air: kept too
    assert "saved for you" in kept and acorn_extras.pouch("twitch:7")["boost:word_bloom:hint"] == 1


def test_the_snapshot_says_what_subscribers_get_back_only_with_points_on(perks):
    import json

    from sprigcast import extension_link as el

    live = {"subs": perks.shown(), "bot": {"board": {"rows": [], "unit": "leaves"}}}
    assert json.loads(el.snapshot({el.BOT}, {}, {}, live))["subs"] == [10, 20, 30]
    assert "subs" not in json.loads(el.snapshot(set(), {}, {}, live))


def test_the_streamers_card_saves_the_switch_and_the_three_numbers(perks):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.extension_card import PerksCard

    card = PerksCard()
    assert card.on.isChecked() and [spin.value() for spin in card.back] == [10, 20, 30]
    card.back[0].setValue(15)
    card.on.setChecked(False)
    card._save()
    assert perks.load()["subs"] is False and perks.load()["back"] == [15, 20, 30] and perks.shown() is None


def test_each_twitch_viewers_fish_dex_is_sent_small_and_the_cast_boost_is_in_the_snapshot():
    import json

    from sprigcast import extension_link as el
    from sprigcast import pond_game

    kinds = list(pond_game.DEX)
    fish = {"twitch:7": {kinds[0]: {"cm": 12, "n": 3}, kinds[4]: {"cm": 40, "n": 1}}, "youtube:abc": {kinds[1]: {"cm": 9}},
            "twitch:8": {}, "twitch:not-an-id": {kinds[2]: {"cm": 5}}}
    rows = el.pond_dexes(fish)
    assert rows == {"7": {"v": "11", "n": 2, "of": len(kinds), "best": [5, 40]}}
    everything = el.pond_dexes({"twitch:9": {kind: {"cm": 500} for kind in kinds}})["9"]
    assert len(json.dumps(everything, separators=(",", ":"))) < 200 and everything["n"] == len(kinds)
    link = el.Link()
    live = {"pond": {"boosts": [["cast", "Cast Now", 100]]}}
    assert json.loads(el.snapshot({"pond_cast"}, {}, {}, live))["pond"] == live["pond"]
    assert "pond" not in json.loads(el.snapshot(set(), {}, {}, live))
    assert link._last_pond == {}


def test_the_packed_extension_has_every_fish_in_number_order_with_a_small_picture():
    import importlib.util
    import json
    from pathlib import Path

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast import pond_game

    path = Path(__file__).resolve().parents[1] / "integrations" / "twitch-extension" / "tools" / "pack.py"
    spec = importlib.util.spec_from_file_location("extension_pack", path)
    pack = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pack)
    rows, facts, pictures = pack.fish()
    rows, facts = json.loads(rows), json.loads(facts)
    assert [r[0] for r in rows] == list(range(1, len(pond_game.DEX) + 1)) and all(len(r) == 6 and r[5] > 0 for r in rows)
    assert len(facts) == sum(r[4] for r in rows) and all(len(f) == 4 for f in facts.values())
    assert len(pictures) == len(rows) and max(len(data) for _name, data in pictures) < 12_000


def test_punishments_from_the_extension_for_points_and_bits(monkeypatch, tmp_path):
    """(user 2026-12-24) a punishment can be triggered from the extension for Chat Bot points or Bits. Bits only
    go to SprigCast's own names (Twitch's rule 6.2.8); points and Bits come back when one can't run."""
    from sprigcast import acorn_extras, viewer_requests
    from sprigcast.store import punishments as p

    monkeypatch.setattr(p, "TRACK", p.Tracker(tmp_path / "punish.json"))
    monkeypatch.setattr(p.community, "say", lambda text: None)
    took, back, pouch = [], [], []
    monkeypatch.setattr(viewer_requests, "charge", lambda key, cost, place="twitch": took.append((key, cost)) and "")
    monkeypatch.setattr(viewer_requests, "give_back", lambda key, cost, name="": back.append((key, cost)))
    monkeypatch.setattr(acorn_extras, "pouch_add", lambda key, item, n, name="": pouch.append((key, item)))
    settings = {**p.PunishmentsSource.defaults,
                "effects": "Lights Out | blackout | Game | 10 | 500 | none | both\nSecond | blackout | Cam | 5 | 100 |  | points"
                           "\nOld Line | roll | Game | 5 | 100\nIce | freeze | Game | 5 | 100 |  | bits",
                "exercises": "Push-Up | 10 | 1000 |  | bits\nSing a Song | 1 | 300 |  | both\nSquats | 5 | 50 |  | points",
                "most_exercises": 2, "ext_effect_bits": 90, "ext_exercise_bits": 250}
    monkeypatch.setattr(p, "_SETTINGS", settings)
    assert p.extension_menu(settings)[0] == ["Lights Out", 500, "effect", 1]
    assert [row[3] for row in p.extension_menu(settings)] == [1, 1, 0, 0, 0, 1, 1]  # a line from before the column: off
    # Bits: SprigCast's names, never the streamer's; the custom exercise isn't offered
    assert p.extension_boosts(settings) == [["blackout", "Curtain · 10s", 100], ["freeze", "Freeze · 5s", 100],
                                            ["pushups", "10 Pushups", 250]]
    # points: any line, at its cost; a changed list is refused before anything is taken
    assert "changed" in p.extension_buy("twitch:1", "Ann", 0, 499) and not took
    assert "on its way" in p.extension_buy("twitch:1", "Ann", 0, 500) and took == [("twitch:1", 500)]
    assert "still waiting" in p.extension_buy("twitch:1", "Ann", 1, 100) and back == [("twitch:1", 100)]
    assert "added" in p.extension_buy("twitch:2", "Bo", 5, 300) and p.TRACK.now["name"] == "Sing a Song"
    played, text = p.extension_boost("twitch:3", "Cy", "pushups")
    assert played and p.TRACK.owed[-1] == {"name": "Pushups", "reps": 10, "viewer": "Cy"}
    played, text = p.extension_boost("twitch:4", "Di", "pushups")  # the stream's limit: not played, so it's saved
    assert not played and "No exercises left" in text
    assert p.extension_boost("twitch:4", "Di", "sing")[0] is False
    # an effect that can't run gives back what it took
    p._undo(settings, ("points", "twitch:1", 500), "Ann", "Lights Out", "there's no Game")
    p._undo(settings, ("bits", "twitch:5", "boost:punishments:blackout"), "Eve", "Blackout", "there's no Game")
    assert back[-1] == ("twitch:1", 500) and pouch == [("twitch:5", "boost:punishments:blackout")]
    assert "isn't for points" in p.extension_buy("twitch:1", "Ann", 4, 1000)  # a Bits-only line


def test_starter_critters_reach_the_panel(monkeypatch):
    """(user 2026-12-24, Starter Critters) the snapshot names the three starters while Chat Walkers asks for one,
    and each Twitch viewer's partner goes to the helper as its own row."""
    from sprigcast import extension_link as el
    from sprigcast import partners

    views = {"twitch:7": {"key": "cinderpup", "num": 4, "glimmer": False, "level": 3, "xp": [20, 90],
                          "next": "bellowhound", "at": 16}, "youtube:UCx": {"key": "moplet"}, "twitch:9": None}

    import threading

    class Fake:
        viewers = views
        lock = threading.RLock()

        @staticmethod
        def view(key):
            return views[key]

    monkeypatch.setattr(partners, "PARTNERS", Fake)
    assert el.partner_views() == {"7": views["twitch:7"]}
    assert el.live_parts({"chat_walkers": {}})["starters"] == partners.starters()
    assert "starters" not in el.live_parts({"chat_walkers": {"starters": False}})
    assert "starters" not in el.live_parts({})


def test_a_game_can_sell_a_boost_for_points_and_then_it_checks_and_charges_itself(perks, wallet, monkeypatch):
    """(user 2026-12-26: "cast uses points and cast on the extension uses points")"""
    from sprigcast import acorn_extras, extension_acts

    game = types.SimpleNamespace(extension_points=lambda key, name, item: f"{name} casts ({item}).")
    monkeypatch.setattr(extension_acts, "_loaded", lambda kind: game if kind == "pond_cast" else None)
    act = {"user": "7", "name": "Fern", "kind": "boost", "part": "pond_cast", "id": "cast", "points": True}
    assert extension_acts.handle([act], {"pond_cast": {}})["7"] == "Fern casts (cast)."
    assert "isn't on" in extension_acts.handle([act], {})["7"]
    assert acorn_extras.pouch("twitch:7") == {}  # nothing is kept: no Bits were used
    old = types.SimpleNamespace(extension_boost=lambda key, name, item: (True, "ok"))  # a game without a points way
    monkeypatch.setattr(extension_acts, "_loaded", lambda kind: old)
    assert extension_acts.handle([act], {"pond_cast": {}})["7"] == "That one is for Bits."


def test_bait_is_bought_with_points_through_pond_casts_own_shop(perks, wallet, monkeypatch):
    """(user 2026-12-26: "add bait to the shop to buy for fishing") The act carries a bait and a count; Pond Cast
    checks both and takes the Leaves."""
    from sprigcast import extension_acts

    asked = []
    source = types.SimpleNamespace(defaults={"bait_price": 100})
    game = types.SimpleNamespace(PondCastSource=source, extension_buy=lambda settings, key, name, item, n: (
        asked.append((settings, key, item, n)) or f"{name} got {n} {item}."))
    monkeypatch.setattr(extension_acts, "_loaded", lambda kind: game if kind == "pond_cast" else None)
    act = {"user": "7", "name": "Fern", "kind": "bait", "id": "worm", "n": 3}
    assert extension_acts.handle([act], {"pond_cast": {"bait_price": 50}})["7"] == "Fern got 3 worm."
    assert asked == [({"bait_price": 50}, "twitch:7", "worm", 3)]
    assert extension_acts.handle([{**act, "n": 999}], {"pond_cast": {}})["7"] == "Fern got 1 worm."  # a count out of range buys one
    assert extension_acts.handle([act], {})["7"] == "Pond Cast isn't on right now."
    monkeypatch.setattr(extension_acts, "_loaded", lambda kind: types.SimpleNamespace(PondCastSource=source))
    assert "yet" in extension_acts.handle([act], {"pond_cast": {}})["7"]  # an older Pond Cast without the shop


def test_perks_say_on_once_connected_while_the_extension_isnt(perks, monkeypatch):
    """(Petal, build 16) Subscriber Perks said On while the window's top said Not Connected."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app import extension_card

    monkeypatch.setattr(extension_card, "status_words", lambda: (False, "Not connected"))
    assert "On Once Connected" in extension_card.PerksCard().badge.text()
    monkeypatch.setattr(extension_card, "status_words", lambda: (True, "Connected"))
    assert extension_card.PerksCard().badge.text().endswith(" On")
