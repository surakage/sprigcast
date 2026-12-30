"""The Twitch extension's new parts (user 2026-12-23: "1-6", and Critter Bingo): Viewer Requests, Acorn Toss, Critter
Memes, Critter Bingo and Next Stream's week."""

import os
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module", autouse=True)
def _put_away(tmp_path_factory):
    """The store plugins loaded here leave with the file: other tests expect none added."""
    had = {n for n in sys.modules if n.startswith("sprigcast_plugin_")}
    yield
    from sprigcast import plugin_store

    for name in [n for n in sys.modules if n.startswith("sprigcast_plugin_") and n not in had]:
        plugin_store.remove(tmp_path_factory.getbasetemp(), name.removeprefix("sprigcast_plugin_"))


def _plugin(name):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    import sprigcast.store
    from sprigcast.plugins import load_plugin_file

    load_plugin_file(Path(sprigcast.store.__path__[0]) / f"{name}.py")
    return sys.modules[f"sprigcast_plugin_{name}"]


@pytest.fixture
def requests(monkeypatch, tmp_path):
    """Viewer Requests in a folder of its own, with points kept in a dict and chat kept in a list."""
    from sprigcast import community, viewer_requests

    wallet = {"twitch:1": 1000, "twitch:2": 50}
    said = []
    monkeypatch.setattr(community, "account_file", lambda name: tmp_path / name)
    monkeypatch.setattr(community, "say", said.append)

    def charge(key, cost, place="twitch"):
        if wallet.get(key, 0) < cost:
            return "Not enough points."
        wallet[key] = wallet.get(key, 0) - cost
        return ""

    monkeypatch.setattr(viewer_requests, "charge", charge)
    monkeypatch.setattr(viewer_requests, "give_back", lambda key, cost, name="": wallet.__setitem__(key, wallet[key] + cost))
    viewer_requests.forget()
    yield viewer_requests, wallet, said
    viewer_requests.forget()


def test_a_request_takes_its_points_and_a_no_gives_them_back(requests):
    vr, wallet, said = requests
    vr.set_settings(True, "Sing a song, 300\nHydrate!, 100\nSay hi", True)
    assert [(i["name"], i["cost"]) for i in vr.items()] == [("Sing a song", 300), ("Hydrate!", 100), ("Say hi", 0)]
    song = vr.items()[0]["id"]
    assert vr.request("twitch:1", "Fern", song, "please") == "Sent! The streamer will say yes or no."
    assert wallet["twitch:1"] == 700
    assert vr.request("twitch:2", "Moss", song) == "Not enough points."
    assert vr.request("twitch:1", "Fern", "gone") == "That request isn't on the list anymore."
    first = vr.waiting()[0]
    assert vr.decline(first["n"]) and wallet["twitch:1"] == 1000 and "points are back" in said[-1]
    vr.request("twitch:1", "Fern", song)
    assert vr.approve(vr.waiting()[0]["n"]) and wallet["twitch:1"] == 700 and "is a yes" in said[-1]
    assert vr.waiting() == []
    for _ in range(4):
        vr.request("twitch:1", "Fern", vr.items()[1]["id"])
    assert len(vr.waiting()) == 3  # three each at most


def test_viewer_requests_off_shows_no_list(requests):
    vr, _wallet, _said = requests
    vr.set_settings(False, "Sing a song, 300")
    assert vr.items() == []


def test_acorn_toss_throws_from_the_extension_with_a_cooldown_and_a_storm(requests, monkeypatch):
    _vr, wallet, _said = requests
    acorns = _plugin("acorn_toss")
    acorns._SETTINGS.clear()
    acorns._SETTINGS.update({**acorns.AcornTossSource.defaults, "storm_goal": 100, "say_storm": False})
    acorns.THROWS.clear()
    acorns._LAST.clear()
    acorns.STORM.update(spent=0, until=0.0, bar_until=0.0)
    assert [row[0] for row in acorns.menu(acorns._SETTINGS)][:5] == ["acorn", "berry", "pinecone", "leaves", "mud"]
    assert acorns.from_viewer("twitch:1", "Fern", "acorn", 0.4, 0.6, now=1000.0) == "Your Acorn is on its way!"
    assert wallet["twitch:1"] == 950 and len(acorns.THROWS) == 1
    assert acorns.extension_view(acorns._SETTINGS, 1000.0)["wait"] == 3
    assert acorns.from_viewer("twitch:1", "Fern", "rocket", 0.4, 0.6, now=1001.0).startswith("That isn't")
    # (user 2026-12-26: "a purchased item"; "Some land but then nothing after") a paid throw never waits
    assert acorns.from_viewer("twitch:1", "Fern", "acorn", 0.5, 0.5, now=1002.0) == "Your Acorn is on its way!"
    assert wallet["twitch:1"] == 900 and len(acorns.THROWS) == 2
    assert acorns.storm_on(1003.0)  # 100 thrown: the storm blows
    assert "rest" in acorns.from_viewer("twitch:1", "Fern", "mud", 0.5, 0.5, now=1004.0)  # free ones wait their turn
    assert "free" in acorns.from_viewer("twitch:1", "Fern", "mud", 0.5, 0.5, now=1020.0)
    assert wallet["twitch:1"] == 900  # the mud ball was free


def test_a_tiktok_gift_throws_what_its_row_names(requests, monkeypatch):
    """(user 2026-12-30, Peony) a TikTok Gifts row throws its thing, a streak once; never while paused or off stream,
    never what's turned off; no Leaves, Storm or medals; a nickname with a blocked word throws with no name."""
    from sprigcast.events import StreamEvent

    acorns = _plugin("acorn_toss")
    monkeypatch.setattr(acorns, "GIFTS_ON", True)
    monkeypatch.setattr(acorns, "_GIFTS_SEEN", set())
    monkeypatch.setattr(acorns, "showing", lambda: True)
    said = []
    monkeypatch.setattr(acorns, "_tiktok_say", said.append)
    acorns._SETTINGS.clear()
    acorns._SETTINGS.update({**acorns.AcornTossSource.defaults, "on_mud": False, "blocked": "badword",
                             "tiktok_gifts": "rose | pinecone\ndoughnut | mud\nhand hearts | sp:chime\n"
                                             "lion | berry\nlion | acorn\ngalaxy | mud\ngalaxy | acorn"})
    acorns.THROWS.clear()
    acorns.STORM.update(spent=0, until=0.0, bar_until=0.0)
    _, wallet, _said = requests

    def gift(name, ref, user="Fernwhistlelongname", platform="tiktok"):
        return StreamEvent(kind="cheer", platform=platform, user=user, user_id="7", amount=10, reward=name, id=ref)

    assert acorns.from_gift(gift("Rose ×10", "r1"), now=50.0) == "pinecone"
    assert acorns.from_gift(gift("Rose ×10", "r1"), now=50.0) == "seen"  # heard twice: once
    assert len(acorns.THROWS) == 1 and acorns.THROWS[0].name == "Fernwhistlelongname"
    assert said == ["Fernwhistlelongname threw a Pinecone with Rose!"]
    assert acorns.STORM["spent"] == 0 and wallet == {"twitch:1": 1000, "twitch:2": 50}
    assert acorns.from_gift(gift("Doughnut", "d1"), now=51.0) == "not on"  # Mud is turned off
    assert acorns.from_gift(gift("Corgi", "c1"), now=51.0) == ""  # no row names it
    assert acorns.from_gift(gift("Lion", "l1"), now=51.0) == "berry+acorn"  # never by chance: both, in table order
    assert said[-1] == "Fernwhistlelongname threw a Berry and an Acorn with Lion!"
    assert acorns.from_gift(gift("Galaxy", "g1"), now=51.0) == "acorn"  # Mud is off: the Acorn alone
    assert acorns.from_gift(gift("Rose", "b1", platform="twitch"), now=51.0) == ""
    assert acorns.from_gift(gift("Rose", "n1", user="mrbadwordguy"), now=52.0) == "pinecone"
    assert acorns.THROWS[-1].name == ""
    assert acorns.from_gift(gift("Hand Hearts", "h1"), now=53.0) == "sp:chime"
    acorns.pause(True, now=54.0)
    try:
        assert acorns.from_gift(gift("Rose", "p1"), now=55.0) == "paused"
    finally:
        acorns.pause(False, now=56.0)
    monkeypatch.setattr(acorns, "showing", lambda: False)
    assert acorns.from_gift(gift("Rose", "o1"), now=57.0) == "not on stream"
    monkeypatch.setattr(acorns, "GIFTS_ON", False)
    assert acorns.from_gift(gift("Rose", "w1"), now=58.0) == ""


def test_acorn_toss_shows_tiktok_gifts_only_while_tikfinity_is_on(monkeypatch):
    from sprigcast.chat import tikfinity

    acorns = _plugin("acorn_toss")
    cls = acorns.AcornTossSource
    monkeypatch.setattr(acorns, "GIFTS_ON", True)
    monkeypatch.setattr(tikfinity, "enabled", lambda: True)
    names = [step for step, _keys in cls.steps]
    assert names.index("TikTok Gifts") == names.index("Prices for All") - 1 and "tiktok_gifts" not in cls.unshown
    monkeypatch.setattr(tikfinity, "enabled", lambda: False)
    assert "TikTok Gifts" not in [step for step, _keys in cls.steps] and "tiktok_gifts" in cls.unshown
    assert [row[0] for row in acorns.gift_choices()][0] == "" and ("sp:chime", "Chimeling Says") in acorns.throw_choices()


def test_a_meme_with_a_link_or_a_blocked_word_never_shows(requests):
    memes = _plugin("critter_memes")
    settings = {**memes.CritterMemesSource.defaults, "blocked": "badword, worse thing"}
    assert memes.blocked("go to www.example.com", settings) and memes.blocked("A BADWORD here", settings)
    assert memes.blocked("the worse thing", settings) and not memes.blocked("when the stream starts", settings)
    assert memes.pictures(settings)[0][0].startswith("c:")


def test_a_meme_waits_for_the_streamers_yes(requests):
    vr, wallet, _said = requests
    memes = _plugin("critter_memes")
    memes._SETTINGS.clear()
    memes._SETTINGS.update(memes.CritterMemesSource.defaults)
    memes.QUEUE.clear()
    memes._LAST.clear()
    memes._ON.add("memes-1")
    told = memes.from_viewer("twitch:1", "Fern", "c:moplet", "When the stream", "starts on time")
    assert told == "Sent! It shows once the streamer says yes." and wallet["twitch:1"] == 700 and not memes.QUEUE
    vr.approve(vr.waiting()[0]["n"])
    assert memes.QUEUE and memes.QUEUE[-1]["top"] == "When the stream"


def test_bingo_cards_are_the_same_in_sprigcast_and_the_extension():
    bingo = _plugin("critter_bingo")
    # the numbers the extension's JavaScript (frontend/app.js: fnv, mulberry, shuffled) makes for these
    assert bingo.fnv("abc") == 440920331
    assert bingo.pick(list(range(10)), 5, "abc") == [5, 6, 2, 9, 8]
    assert round(bingo.mulberry(bingo.fnv("x"))(), 12) == round(0.4801359330303967, 12)
    page = (Path(__file__).parents[1] / "integrations/twitch-extension/frontend/app.js").read_text(encoding="utf-8")
    assert "0x6d2b79f5" in page and "0x01000193" in page and "`${game.round}:pool`" in page


def test_bingo_checks_a_line_and_pays_the_winners_in_turn(monkeypatch):
    bingo = _plugin("critter_bingo")
    from sprigcast import chat_bot

    paid = []
    monkeypatch.setattr(chat_bot, "say", lambda *a, **k: None)
    monkeypatch.setattr(chat_bot, "reward", lambda key, amount, name="", why="": paid.append((key, amount)) or amount)
    bingo._SETTINGS.clear()
    bingo._SETTINGS.update({**bingo.CritterBingoSource.defaults, "winners": 2})
    assert bingo.start(now=0.0) == ""
    game = bingo.GAME
    assert len(game["pool"]) == 30 and len(set(game["pool"])) == 30
    assert "full line" in bingo.from_viewer("twitch:7", "Fern", game["round"], now=1.0)
    card = bingo.card_of(game["round"], "7", game["pool"], 4)
    assert len(card) == 16 and set(card) <= set(game["pool"])
    game["called"] = card[4:8]  # the second row
    assert bingo.from_viewer("twitch:7", "Fern", game["round"], now=2.0).startswith("BINGO! You're first")
    assert "already" in bingo.from_viewer("twitch:7", "Fern", game["round"], now=3.0)
    assert bingo.from_viewer("twitch:7", "Fern", "old", now=3.0).startswith("That card is from another game")
    other = bingo.card_of(game["round"], "8", game["pool"], 4)
    game["called"] += [other[i] for i in (0, 5, 10, 15)]  # corner to corner
    assert "second" in bingo.from_viewer("twitch:8", "Moss", game["round"], now=4.0)
    assert paid == [("twitch:7", 500), ("twitch:8", 250)] and game["closing"] and not game["over"]
    bingo._SEEN[0] = 4.0
    bingo.tick(now=4.0 + bingo.TIE_S)
    assert game["over"]  # two winners end it, once a tie from the same call has had its moment
    five = bingo.card_of("r", "1", list(range(1, 31)), 5)
    assert len(five) == 25 and five[12] == 0 and bingo.has_bingo(five, set(five[10:15]), 5)


def test_bingo_calls_every_few_seconds_only_while_its_scoreboard_is_up(monkeypatch):
    bingo = _plugin("critter_bingo")
    from sprigcast import chat_bot

    monkeypatch.setattr(chat_bot, "say", lambda *a, **k: None)
    bingo._SETTINGS.clear()
    bingo._SETTINGS.update({**bingo.CritterBingoSource.defaults, "call_s": 10})
    bingo.start(now=0.0)
    bingo._SEEN[0] = float("-inf")
    bingo.tick(now=20.0)
    assert bingo.GAME["called"] == []  # not on screen: nothing is called
    bingo._SEEN[0] = 20.0
    bingo.tick(now=20.0)
    bingo.tick(now=25.0)
    bingo.tick(now=30.0)
    assert len(bingo.GAME["called"]) == 2
    view = bingo.extension_view(30.0, 1_900_000_000.0)
    assert view["round"] == bingo.GAME["round"] and view["count"] == 30 and len(view["called"]) == 2


def _bingo_game(monkeypatch, **settings):
    bingo = _plugin("critter_bingo")
    from sprigcast import chat_bot

    said, paid = [], []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), **k: said.append((text, tuple(places))))
    monkeypatch.setattr(chat_bot, "reward", lambda key, amount, name="", why="": paid.append((key, amount)) or amount)
    bingo._SETTINGS.clear()
    bingo._SETTINGS.update({**bingo.CritterBingoSource.defaults, **settings})
    bingo.CHAT["out"].clear()
    assert bingo.start(now=0.0) == ""
    return bingo, said, paid


def test_bingo_ways_to_win():
    bingo = _plugin("critter_bingo")
    card = list(range(1, 17))
    assert bingo.has_bingo(card, {1, 4, 13, 16}, 4, "corners") and not bingo.has_bingo(card, {1, 2, 3, 4}, 4, "corners")
    assert bingo.has_bingo(card, {1, 6, 11, 16, 4, 7, 10, 13}, 4, "x") and not bingo.has_bingo(card, {1, 6, 11, 16}, 4, "x")
    assert bingo.has_bingo(card, set(card), 4, "full") and not bingo.has_bingo(card, set(card[1:]), 4, "full")
    assert bingo.done_at(card, [9, 1, 2, 3, 30, 4], 4, "line") == 6 and bingo.done_at(card, [1, 2], 4) == 0
    five = bingo.card_of("r", "1", list(range(1, 31)), 5)
    assert bingo.done_at(five, [five[i] for i in (10, 11, 13, 14)], 5) == 4  # the free middle counts


def test_a_slow_bingo_press_keeps_its_place_and_ties_share_it(monkeypatch):
    bingo, _said, paid = _bingo_game(monkeypatch, winners=3, call_s=10)
    game, settings = bingo.GAME, bingo._SETTINGS
    first, tie, later = list(range(1, 17)), [1, 2, 3, 4] + list(range(40, 52)), list(range(17, 33))
    game["called"], game["times"] = [1, 2, 3, 4, 17, 18, 19, 20], [float(i) for i in range(8)]
    # the later card's fast phone presses first; the slow one finished on call 4 and comes before it's too late
    assert bingo.claim("twitch:2", "Fast", later, 4, 8.0, settings)[0].startswith("BINGO! You're first")
    assert bingo.claim("twitch:1", "Slow", first, 4, 9.0, settings)[0].startswith("BINGO! You're first")
    assert bingo.claim("twitch:3", "Tie", tie, 4, 9.5, settings)[0].startswith("BINGO! You're first")  # same call
    assert paid == [("twitch:2", 500), ("twitch:1", 500), ("twitch:3", 500)] and game["closing"]
    assert game["last_done"] == 4
    # once a game has its winners, only a tie from that call still gets in
    assert "So close" in bingo.claim("twitch:4", "Next", later[4:] + later[:4], 4, 10.0, settings)[0]
    # a press long after its call counts from the call on now (no taking a place back much later)
    bingo.start(now=20.0)
    game["called"], game["times"] = [1, 2, 3, 4, 60, 61, 62], [20.0, 21.0, 22.0, 23.0, 33.0, 43.0, 53.0]
    assert bingo.claim("twitch:5", "Late", first, 4, 60.0, settings)[0].startswith("BINGO!")
    assert game["winners"][-1][2] == 7


def test_bingo_in_chat_deals_a_card_and_takes_a_bingo(monkeypatch):
    bingo, said, paid = _bingo_game(monkeypatch, winners=1)
    game = bingo.GAME
    assert bingo.chat_command("!bingo", "Kay", "youtube:UC1", "youtube", False, bingo._SETTINGS, 1.0) == "card"
    text, places = bingo.CHAT["out"][-1]
    assert places == ("youtube",) and text.startswith("@Kay your Bingo card:") and text.count("|") == 2
    assert len(text) <= 200  # YouTube's line length
    card = bingo.chat_card_of(game["round"], "youtube:UC1", game["pool"])
    assert bingo.chat_command("!bingo", "Kay", "youtube:UC1", "youtube", False, bingo._SETTINGS, 2.0) == "shown"
    game["called"], game["times"] = card[:3], [2.0, 2.0, 2.0]
    assert bingo.chat_command("!bingo", "Kay", "youtube:UC1", "youtube", False, bingo._SETTINGS, 3.0) == "claim"
    assert paid == [("youtube:UC1", 500)] and "BINGO!" in bingo.CHAT["out"][-1][0]
    assert all("youtube" not in p for _t, p in said)  # the game's own lines skip YouTube (its quota)
    # mods run the game from chat; viewers can't
    assert bingo.chat_command("!bingo stop", "Kay", "kick:9", "kick", False, bingo._SETTINGS, 4.0) != "stop"
    assert bingo.chat_command("!bingo stop", "Mod", "kick:5", "kick", True, bingo._SETTINGS, 4.0) == "stop"
    assert game["over"] and bingo.chat_command("!bingo start", "Mod", "kick:5", "kick", True, bingo._SETTINGS, 5.0) == "start"
    assert not game["over"]


def test_bingo_scoreboard_pops_a_few_frames_then_sits_still(monkeypatch):
    bingo, _said, _paid = _bingo_game(monkeypatch)
    bingo.call(bingo._SETTINGS, 10.0)
    keys = {bingo.board_view(10.0 + i / 100).get("pop") for i in range(200)}
    assert 3 <= len(keys) <= 6  # a handful of redraws per call, then none
    assert bingo.board_view(12.0).get("pop") is None
    sounds = bingo.sounds()
    assert set(sounds) == {"call", "bingo", "start"} and sum(s.nbytes for s in sounds.values()) < 1_000_000


SQUARES = "\n".join(["Rage quits", "Dies to the first boss", "Cat on the desk", "Says chat look", "Hydrate check",
                     "Someone raids", "Mic muted by mistake", "Rage quits", "Laughs at own joke", "Forgets the timer",
                     "New follower", "Song gets stuck", "Asks chat for help", "Spills a drink",
                     "A very long square that keeps going past the limit", "Snack break", "Wins a round"])


def test_your_own_squares_are_ticked_by_hand_not_called(monkeypatch):
    bingo, _said, paid = _bingo_game(monkeypatch, deck="own", squares=SQUARES, winners=1)
    assert "at least 16" in bingo.start({**bingo._SETTINGS, "squares": "one\ntwo"}, now=0.0)  # too few for 4 x 4
    squares = bingo.squares_of(bingo._SETTINGS)
    assert len(squares) == 16 and squares.count("Rage quits") == 1 and max(map(len, squares)) <= bingo.SQUARE_LONGEST
    assert bingo.start(bingo._SETTINGS, now=0.0) == ""
    game = bingo.GAME
    assert all(n > bingo.OWN for n in game["pool"]) and len(game["pool"]) == 16
    bingo._SEEN[0] = 100.0
    bingo.tick(now=100.0)
    assert game["called"] == []  # nothing calls itself
    assert bingo.mark("cat", now=101.0) == "" and bingo.label(game["called"][-1]) == "Cat on the desk"
    assert bingo.mark("the", now=102.0).startswith("Which one? Dies to the first boss")  # several have "the"
    assert "already" in bingo.mark("Cat on the desk", now=103.0)
    assert "No square" in bingo.mark("pizza", now=103.0)
    assert bingo.unmark("cat") == "" and game["called"] == [n for n in game["called"] if bingo.label(n) != "Cat on the desk"]
    # a viewer's card is made from the pool SprigCast sends; ticking its line wins
    view = bingo.extension_view(0, 0)
    assert view["pool"] == game["pool"] and view["squares"][str(game["pool"][0])] and len(str(view)) < 2500
    card = bingo.card_of(game["round"], "7", view["pool"], 4)
    game["called"], game["times"] = [], []
    for n in card[:4]:
        assert bingo.mark(str(n - bingo.OWN), now=200.0) == ""
    assert bingo.from_viewer("twitch:7", "Fern", game["round"], now=201.0).startswith("BINGO!") and paid


def test_the_panel_says_a_card_wins_only_when_sprigcast_would(tmp_path):
    """The Bingo tab's "Your card wins" (app.js bingoShapes, bingoAway) against critter_bingo.has_bingo on the same
    cards: every way to win, every size, the FREE square on 5 x 5."""
    import random
    import re
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("no node here")
    bingo = _plugin("critter_bingo")
    source = (Path(__file__).parents[1] / "integrations/twitch-extension/frontend/app.js").read_text("utf-8")
    code = "".join(re.search(rf"^function {name}\(.*?^}}\n", source, re.S | re.M).group(0)
                   for name in ("bingoShapes", "bingoAway"))
    rng = random.Random(7)
    cases = []
    for size in (3, 4, 5):
        for win in ("line", "corners", "x", "full"):
            for share in (0.3, 0.6, 0.85, 1.0):
                for _ in range(40):
                    card = rng.sample(range(1, 60), size * size)
                    if size == 5:
                        card[12] = 0  # FREE
                    called = [n for n in card if n and rng.random() < share]
                    cases.append({"size": size, "win": win, "card": card, "called": called})
    script = tmp_path / "check.js"
    script.write_text(code + """
const cases = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
console.log(JSON.stringify(cases.map((c) => {
  const called = new Set(c.called);
  const got = bingoAway(c.size, c.win, c.card.map((n) => n === 0 || called.has(n)));
  return [got.away, bingoShapes(c.size, c.win).map((s) => s.slice().sort((a, b) => a - b))];
})));
""", "utf-8")
    (tmp_path / "cases.json").write_text(json.dumps(cases), "utf-8")
    out = json.loads(subprocess.run([node, str(script), str(tmp_path / "cases.json")], capture_output=True, text=True,
                                    check=True, timeout=60).stdout)
    wins = 0
    for case, (away, shapes) in zip(cases, out):
        ours = bingo.has_bingo(case["card"], set(case["called"]), case["size"], case["win"])
        assert (away == 0) == ours, case
        assert sorted(shapes) == sorted(sorted(s) for s in bingo.shapes(case["size"], case["win"]))
        wins += ours
    assert 100 < wins < len(cases) - 100  # both answers were really tried


def test_viewers_add_squares_in_chat_a_mod_oks_them_and_they_join_the_next_game(monkeypatch, tmp_path):
    from sprigcast import community, viewer_requests

    monkeypatch.setattr(community, "account_file", lambda name: tmp_path / name)
    viewer_requests._DATA.clear()
    bingo, _said, _paid = _bingo_game(monkeypatch, blocked="badword", say_chat=False)
    monkeypatch.setattr(bingo, "_chat_filter", lambda: __import__("re").compile(r"(?<!\w)chatban(?!\w)", 2))
    bingo.VIEWER["ok"] = None
    assert bingo.GAME["deck"] == "critters" and not bingo.GAME["squares"]

    def chat(line, who="Moss", mod=False):
        bingo.CHAT["out"].clear()
        bingo.CHAT["told"].clear()  # (a refusal is said at most every TELL_EVERY_S to each viewer)
        did = bingo.chat_command(line, who, f"twitch:{who}", "twitch", mod, bingo._SETTINGS, 10.0)
        return did, (bingo.CHAT["out"][-1][0] if bingo.CHAT["out"] else "")

    assert "waiting for a mod" in chat("!bingo add   Cat walks   by the cam")[1]
    assert "still waiting" in chat("!bingo add Another one")[1]  # one at a time each
    assert "no links" in chat("!bingo add go to spam.com now", "Pip")[1]
    assert "can't go on" in chat("!bingo add a BadWord here", "Pip")[1]  # Critter Bingo's own Blocked Words
    assert "can't go on" in chat("!bingo add says CHATBAN", "Pip")[1]  # the words chat blocks
    assert "already" in chat("!bingo add cat walks by the cam", "Pip")[1]
    assert "waiting" in chat("!bingo add The streamer sings along to every single song", "Pip")[1]
    # every idea is in Waiting for You (Tools > Twitch Extension) for a Yes or No, like requests and memes
    rows = viewer_requests.waiting()
    assert [r["kind"] for r in rows] == ["bingo", "bingo"] and rows[0]["what"] == "Bingo square: Cat walks by the cam"
    assert rows[1]["square"] == "The streamer sings along to"  # cut at a space, not in a word
    assert bingo.GAME["squares"] == {}  # nothing is on a card before an OK
    assert chat("!bingo ok", "Pip")[0] != "ok"  # not a mod
    assert "1. Cat walks by the cam (Moss)" in chat("!bingo ideas", "Mod", mod=True)[1]
    assert "OK" in chat("!bingo ok", "Mod", mod=True)[1]  # the oldest
    assert "Taken off" in chat("!bingo no sings", "Mod", mod=True)[1]
    assert viewer_requests.waiting() == [] and bingo.viewer_ok() == [["Cat walks by the cam", "Moss"]]
    assert json.loads((tmp_path / bingo.VIEWERS_FILE).read_text())["ok"] == [["Cat walks by the cam", "Moss"]]
    assert "waiting" in chat("!bingo add Lag spike", "Fern")[1]
    viewer_requests.approve(viewer_requests.waiting()[0]["n"])  # Yes in Waiting for You
    assert [w for w, _n in bingo.viewer_ok()] == ["Cat walks by the cam", "Lag spike"]
    bingo.end(11.0, "test")
    assert bingo.start(bingo._SETTINGS, now=12.0) == ""
    game = bingo.GAME
    assert game["deck"] == "mixed" and sorted(game["squares"].values()) == ["Cat walks by the cam", "Lag spike"]
    assert bingo.mark("cat walks", now=13.0) == ""  # ticked like your own
    bingo.VIEWER["ok"] = None  # read back from the file next time
    assert len(bingo.viewer_ok()) == 2
    assert "Taken off" in chat("!bingo no cat walks", "Mod", mod=True)[1] and len(bingo.viewer_ok()) == 1
    assert "are off" in bingo.suggest("Rain", "Moss", "twitch:Moss", {**bingo._SETTINGS, "viewer_squares": False})
    assert bingo.cut("A very long square that keeps going") == "A very long square that"
    assert bingo.cut("W" * 40) == "W" * bingo.SQUARE_LONGEST
    bingo.VIEWER["ok"] = []
    viewer_requests._DATA.clear()


def test_bingo_settings_are_short_steps_of_cards(monkeypatch, tmp_path):
    """User 2026-12-27 "looks better" (Petal's GAMES-SPEC): Quick Start has the card's size, the way to win, the
    command and where chat plays; Squares has what's on the cards as three cards and your squares as tiles; then The
    Game and Sound and Chat; the colors fall to Pick a Look. Every setting has one place and none is lost."""
    from sprigcast.app import plugin_steps

    bingo = _plugin("critter_bingo")
    cls = bingo.CritterBingoSource
    steps = dict(plugin_steps.plan(cls, list(cls.defaults)))
    assert list(steps) == ["Quick Start", "Squares", "The Game", "Sound and Chat", "Pick a Look"]
    assert steps["Quick Start"] == ["size", "win", "command", "on_screen", "play_twitch", "play_youtube", "play_kick"]
    assert steps["Squares"] == ["deck", "squares", "folder", "viewer_squares", "blocked"]
    assert steps["Sound and Chat"] == ["sounds", "sound_level", "say_chat", "chat_cards"]
    placed = [k for keys in steps.values() for k in keys]
    assert sorted(placed) == sorted(cls.defaults) and set(cls.step_tabs) == set(steps)
    assert not getattr(cls, "hints", None) and set(cls.labels) == set(cls.defaults)
    assert cls.place_cards == ("play_twitch", "play_youtube", "play_kick") and set(cls.pick_cards["deck"]) == set(
        dict(bingo.DECKS))
    assert cls.word_tiles["squares"]["pictures"] == "folder" and cls.word_tiles["squares"]["most"] == bingo.SQUARES_MOST
    assert cls.labels["again"] == "Restart on Its Own" and cls.labels["pool"] == "Critters per Game"  # the shared words
    assert cls.shows_when["again_s"] == ("again", (True,)) and cls.shows_when["blocked"] == ("viewer_squares", (True,))
    # the viewers' squares switch: "ask" and "off" saved by older versions still mean what they did
    assert bingo.viewers_add({}) and bingo.viewers_add({"viewer_squares": "ask"}) and bingo.viewers_add({"viewer_squares": True})
    assert not bingo.viewers_add({"viewer_squares": "off"}) and not bingo.viewers_add({"viewer_squares": False})
    # what it keeps (the viewers' squares you OKed) has Back Up, Restore and Clear Data, and no table
    assert cls.leaderboard.files == (bingo.VIEWERS_FILE,) and cls.leaderboard.rows is None
    # Change Picture may leave an older picture of another type: the newest is the square's
    old, new = tmp_path / "rage-quits.png", tmp_path / "Rage quits.webp"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, (1, 1))
    assert bingo.square_picture(str(tmp_path), "Rage quits") == str(new)


def test_bingo_in_chat_plays_only_where_quick_start_has_it_on(monkeypatch):
    from types import SimpleNamespace

    bingo, _said, _paid = _bingo_game(monkeypatch, play_youtube=False)

    def line(at, platform, text):
        message = SimpleNamespace(text=text, notice=False, ignored="", platform=platform, user_id=platform + "1",
                                  user="Moss", badges=())
        return SimpleNamespace(at=at, message=message)

    feed = SimpleNamespace(version=1, snapshot=lambda: (feed.version, feed.lines), lines=[])
    monkeypatch.setattr(bingo, "FEED", feed)
    bingo.CHAT.update(version=None, seen=None, same=[])
    bingo.read_chat(bingo._SETTINGS, 1.0)  # (what chat said before isn't read)
    feed.version, feed.lines = 2, [line(2.0, "youtube", "!bingo"), line(3.0, "kick", "!bingo")]
    bingo.read_chat(bingo._SETTINGS, 4.0)
    assert list(bingo.CHAT["players"]) == ["kick:kick1"]


def test_the_biggest_bingo_still_fits_the_extension_next_to_everything_else(monkeypatch):
    """40 own squares of 28 letters, all ticked, on a 5 x 5 card, beside full boards, a long Punishments menu and the
    Acorn Storm: the snapshot stays under the helper's 4 KB (over it, every viewer's view stops) and keeps Bingo."""
    from sprigcast import extension_link as ext

    squares = "\n".join(f"{i:02d} " + "w" * (28 - 3) for i in range(40))
    bingo, _said, _paid = _bingo_game(monkeypatch, deck="own", squares=squares, size=5, winners=10)
    for n in range(1, 41):
        assert bingo.mark(str(n), now=float(n)) == ""
    view = bingo.extension_view(now=50.0, wall=1_000_000.0)
    assert len(view["pool"]) == 40 and len(view["called"]) == 40 and view["size"] == 5
    acorns = _plugin("acorn_toss")
    storm = acorns.storm_view({"storm_goal": 5000, "storm_bits_goal": 1000}, now=0.0)
    menu = [[f"Effect number {i:02d} with a long name", 500, "effect"] for i in range(20)]
    owed = [{"name": "Pushups with a very long name here", "reps": 10, "viewer": "v" * 25} for _ in range(10)]
    live = {"punish": ext.punish_view(menu, None, owed, {f"E{i}": 5 for i in range(10)}, 0.0, 0.0),
            "storm": storm, "acorn": acorns.extension_view({"golden_goal": 500}, 0.0), "bingo": view}
    big = [{"name": f"viewer{i:03d}" * 2, "points": 100 - i, "count": 100 - i, "month": 100 - i} for i in range(10)]
    files = {k: {"month": "2026-12", "board": {str(i): r for i, r in enumerate(big)},
                 "rows": {str(i): r for i, r in enumerate(big)}} for k in ("fan_crown", "roll_call", "first_five")}
    on = {"punishments", "fan_crown", "roll_call", "first_five", "acorn_toss", "critter_bingo"}
    text = ext.snapshot(on, files, {k: True for k in files}, live)
    assert len(text.encode()) <= ext.MAX_SNAPSHOT
    shown = json.loads(text)
    assert shown["bingo"]["squares"] == view["squares"] and shown["storm"] and shown["acorn"]


def test_mods_tick_squares_in_chat_and_mixed_games_call_only_critters(monkeypatch):
    bingo, _said, _paid = _bingo_game(monkeypatch, deck="mixed", squares=SQUARES, call_s=5)
    game = bingo.GAME
    own = [n for n in game["pool"] if n > bingo.OWN]
    assert len(own) == 16 and len(game["pool"]) >= 30
    bingo._SEEN[0] = 0.0
    for t in range(6, 60, 5):
        bingo._SEEN[0] = float(t)
        bingo.tick(now=float(t))
    assert game["called"] and all(n <= bingo.OWN for n in game["called"])
    assert bingo.chat_command("!bingo mark snack", "Kay", "kick:9", "kick", False, bingo._SETTINGS, 61.0) != "mark"
    assert bingo.chat_command("!bingo mark snack", "Mod", "kick:5", "kick", True, bingo._SETTINGS, 61.0) == "mark"
    assert bingo.label(game["called"][-1]) == "Snack break"
    assert bingo.chat_command("!bingo unmark snack", "Mod", "kick:5", "kick", True, bingo._SETTINGS, 62.0) == "unmark"
    assert bingo.label(game["called"][-1]) != "Snack break"
    bingo.chat_command("!bingo", "Kay", "youtube:UC1", "youtube", False, bingo._SETTINGS, 63.0)
    assert len(bingo.CHAT["out"][-1][0]) <= 200  # YouTube's line length, with squares' words on the card
    hotkeys = dict(bingo._hotkeys(type("C", (), {"sources": [type("S", (), {"kind": bingo.KIND})()]})()))
    assert hotkeys["bingo:mark:3"] == "Critter Bingo: tick Cat on the desk"


def test_next_stream_sends_the_whole_week_soonest_first():
    nxt = _plugin("next_stream")
    now = datetime(2026, 12, 23, 12, 0)  # a Wednesday
    times = nxt.schedule({"when": "Friday 7 PM", "week": "Monday 7 PM, Wed 8:30 PM, nonsense", "label": "Next"}, now)
    assert [datetime.fromtimestamp(t).strftime("%a %H:%M") for t in times["slots"]] == ["Wed 20:30", "Fri 19:00",
                                                                                        "Mon 19:00"]
    assert times["next"] == times["slots"][0] and times["label"] == "Next"
    assert nxt.schedule({"when": "", "week": ""}, now) is None


def test_bits_throws_fly_at_once_with_no_points_and_can_be_bits_only(requests):
    _vr, wallet, said = requests
    acorns = _plugin("acorn_toss")
    acorns._SETTINGS.clear()
    acorns._SETTINGS.update({**acorns.AcornTossSource.defaults, "pay_points": False, "pay_acorn": "both", "pay_mud": "bits"})
    acorns.THROWS.clear()
    acorns._LAST.clear()
    rows = {row[0]: row for row in acorns.menu(acorns._SETTINGS)}
    assert rows["acorn"][2:4] == [-1, 10] and rows["mud"][3] == 50
    assert "Bits only" in acorns.from_viewer("twitch:1", "Fern", "acorn", 0.5, 0.5, now=10.0)
    assert "Thanks for the 10 Bits" in acorns.from_viewer("twitch:1", "Fern", "acorn", 0.5, 0.5, now=10.0, bits=10)
    assert "Thanks" in acorns.from_viewer("twitch:1", "Fern", "acorn", 0.5, 0.5, now=10.5, bits=10)  # no wait
    assert len(acorns.THROWS) == 2 and wallet["twitch:1"] == 1000 and "10 Bits" in said[-1]
    assert acorns.drawn_art("item", "acorn", 64) is not None and acorns.drawn_art("splat", "mud", 64, seed=5) is not None


def test_the_catch_button_throws_for_bits_and_saves_a_basket_it_cant_throw(monkeypatch):
    catch = _plugin("critter_catch")
    from sprigcast import community

    monkeypatch.setattr(community, "say", lambda text: None)
    thrown = []
    monkeypatch.setattr(catch, "throw", lambda s, key, name, jar, now, paid, after=None: thrown.append((jar, paid)) or results.pop(0))
    from sprigcast import acorn_extras

    acorn_extras.forget()
    monkeypatch.setattr(acorn_extras, "save", lambda: None)
    settings = {**catch.CritterCatchSource.defaults}
    assert "channel points" in catch.extension_throw(settings, "twitch:1", "Fern", now=1.0)  # no Bits: never free
    results = ["none", "caught"]
    assert "saved" in catch.extension_throw(settings, "twitch:1", "Fern", now=2.0, bits=50)
    assert acorn_extras.pouch("twitch:1") == {"basket": 1}
    assert catch.extension_throw(settings, "twitch:1", "Fern", now=3.0) == catch.EXTENSION_SAYS["caught"]
    assert acorn_extras.pouch("twitch:1") == {} and thrown == [("honey", True), ("honey", True)]


def test_each_throwable_is_paid_with_leaves_bits_or_both():
    acorns = _plugin("acorn_toss")
    settings = {**acorns.AcornTossSource.defaults}
    rows = {row[0]: row[2:4] for row in acorns.menu(settings)}
    # (user 2026-12-26) what is thrown starts for Leaves, every special for Bits
    assert all(rows[i] == [cost, 0] for i, _n, cost, _s in acorns.ITEMS)
    assert all(rows[f"sp:{sid}"][0] == -1 and rows[f"sp:{sid}"][1] > 0 for sid in acorns.acorn_specials.IDS)
    settings.update(pay_mud="bits", pay_pinecone="both")
    rows = {row[0]: row[2:4] for row in acorns.menu(settings)}
    assert rows["acorn"] == [50, 0] and rows["mud"] == [-1, 50] and rows["pinecone"] == [100, 25]
    settings.update(pay_mud="leaves", bits_mud="0", pay_acorn="bits", bits_acorn="0")
    rows = {row[0]: row[2:4] for row in acorns.menu(settings)}
    assert "acorn" not in rows and rows["mud"] == [200, 0]  # Bits only with no Bits price: not shown


@pytest.fixture
def ledger(monkeypatch):
    from sprigcast import acorn_extras

    acorn_extras.forget()
    monkeypatch.setattr(acorn_extras, "save", lambda: None)
    yield acorn_extras
    acorn_extras.forget()


def test_bundles_wait_in_the_pouch_and_bits_are_never_lost(requests, ledger):
    _vr, wallet, said = requests
    acorns = _plugin("acorn_toss")
    acorns._SETTINGS.clear()
    acorns._SETTINGS.update({**acorns.AcornTossSource.defaults, "say_medals": False})
    acorns.THROWS.clear()
    acorns._LAST.clear()
    told = acorns.from_viewer("twitch:1", "Fern", "acorn", 0, 0, now=10.0, n=10)
    assert "10 Acorns are in your Pouch, for 450" in told and wallet["twitch:1"] == 550 and not acorns.THROWS
    assert "9 more" in acorns.from_viewer("twitch:1", "Fern", "acorn", 0.5, 0.5, now=11.0, pouch=True)
    assert ledger.pouch("twitch:1") == {"acorn": 9} and len(acorns.THROWS) == 1 and wallet["twitch:1"] == 550
    acorns._SETTINGS.clear()  # Acorn Toss isn't on screen: a Bits Owl Swoop waits in the Pouch
    assert "in your Pouch" in acorns.from_viewer("twitch:2", "Moss", "sp:owl", 0.5, 0.5, now=12.0, bits=100)
    assert ledger.pouch("twitch:2") == {"sp:owl": 1}
    assert ledger.earnings()["bits"] == 100 and ledger.earnings()["leaves"] == 450


def test_specials_play_with_their_message_and_medals_count(requests, ledger):
    _vr, _wallet, said = requests
    acorns = _plugin("acorn_toss")
    acorns._SETTINGS.clear()
    acorns._SETTINGS.update({**acorns.AcornTossSource.defaults, "blocked": "darn", "cost_acorn": 0})
    acorns.PLAYING.clear()
    acorns._LAST.clear()
    acorns.from_viewer("twitch:1", "Fern", "sp:chime", 0.5, 0.5, now=1.0, bits=100, note="darn it, see www.x.com")
    assert acorns.PLAYING[-1].note == "*** it, see (link)"
    for n in range(5):
        acorns._LAST.clear()
        acorns.from_viewer("twitch:1", "Fern", "acorn", 0.5, 0.5, now=100.0 + n)
    assert ledger.medals("twitch:1")[0] == ["acorn", "bronze", 5] and "Bronze Acorn medal" in said[-1]
    for n in range(3):  # three at once: the third waits for the first to end
        acorns.special("bark", 0.5, 0.5, now=500.0)
    assert acorns.PLAYING[-1].born > 500.0


def test_the_golden_acorn_and_the_bits_storm(requests, ledger):
    acorns = _plugin("acorn_toss")
    acorns._SETTINGS.clear()
    acorns._SETTINGS.update({**acorns.AcornTossSource.defaults, "golden_goal": 150, "storm_bits_goal": 200,
                             "say_golden": False, "say_storm": False})
    acorns.THROWS.clear()
    acorns.GOLD["bits"] = 0
    acorns.STORM.update(spent=0, bits=0, until=0.0, bar_until=0.0)
    acorns.from_viewer("twitch:1", "Fern", "mud", 0.5, 0.5, now=1.0, bits=100)
    assert not any(t.item == "golden" for t in acorns.THROWS)
    acorns.from_viewer("twitch:2", "Moss", "mud", 0.5, 0.5, now=2.0, bits=100)
    assert any(t.item == "golden" and t.name == "Moss" for t in acorns.THROWS) and ledger.golden_of("twitch:2") == 1
    assert acorns.storm_on(3.0) and acorns.BANNER["words"].startswith("Moss threw the GOLDEN")


def test_a_full_stamp_card_wins_a_special_and_bits_fill_a_missed_day(requests, ledger):
    acorns = _plugin("acorn_toss")
    acorns._SETTINGS.clear()
    acorns._SETTINGS.update({**acorns.AcornTossSource.defaults, "stamp_goal": 3, "stamp_prize": "sp:owl",
                             "say_stamps": False})
    assert ledger.stamp("twitch:1", 3, day="2026-12-01") == ("stamped", 1)
    assert ledger.stamp("twitch:1", 3, day="2026-12-01") == ("already", 1)
    ledger.stamp("twitch:9", 3, day="2026-12-02")  # a stream day Fern missed
    assert ledger.stamp_view("twitch:1", 3, day="2026-12-03") == {"row": 0, "goal": 3, "today": False,
                                                                 "missed": "2026-12-02"}
    assert ledger.stamp("twitch:1", 3, bought=True, day="2026-12-03") == ("stamped", 2)
    assert ledger.stamp("twitch:1", 3, day="2026-12-03") == ("full", 3)
    assert ledger.stamp_view("twitch:1", 3, day="2026-12-03")["row"] == 0  # the card starts again
    assert acorns.from_stamp("twitch:5", "Fern", now=1.0) == "Stamped! 1 of 3 in a row."


def test_moderators_change_prices_and_turn_things_off_from_chat():
    acorns = _plugin("acorn_toss")
    settings = {**acorns.AcornTossSource.defaults}
    assert acorns.mod_command("!toss off mud ball", settings, 0.0)[0] == {"on_mud": False}
    # a Leaves price on a Bits-only special sells it for Leaves too (it did nothing before)
    assert acorns.mod_command("!toss price owl 500", settings, 0.0)[0] == {"cost_sp_owl": 500, "pay_sp_owl": "both"}
    assert acorns.mod_command("!toss bits acorns 25", settings, 0.0)[0] == {"bits_acorn": "25", "pay_acorn": "both"}
    assert "Bits can be" in acorns.mod_command("!toss bits acorn 7", settings, 0.0)[1]
    assert acorns.mod_command("hello", settings, 0.0) == ({}, "")


def test_the_streamer_sets_leaves_bits_or_free_for_anything():
    """(user 2026-12-23 "allow the streamer to modify the points, and the bits they want, they can set for free")"""
    acorns = _plugin("acorn_toss")
    s = {**acorns.AcornTossSource.defaults, "pay_acorn": "free", "pay_sp_owl": "free", "pay_custom": "free",
         "pay_points": False}
    rows = {r[0]: r for r in acorns.menu(s)}
    assert rows["acorn"][2:4] == [0, 0] and rows["sp:owl"][2:4] == [0, 0]  # free even with Leaves turned off
    assert "berry" not in rows  # Leaves off: a Leaves-only one can't be paid for, so it isn't shown
    assert acorns.bits_of(s, "acorn") == 0 and acorns.leaves_cost(s, "custom") == 0
    # Set Them All: one way and price for a group, prices only where that way uses them
    scares = acorns.parts_of("scare")
    assert scares and all(p.startswith("sp_") for p in scares)
    changes = acorns.set_all("scare", "both", 300, 50)
    assert all(changes[f"pay_{p}"] == "both" and changes[f"cost_{p}"] == 300 and changes[f"bits_{p}"] == "50"
               for p in scares)
    free = acorns.set_all("everything", "free", 300, 50)
    assert set(free) == {f"pay_{p}" for p in acorns.parts_of("everything")} and set(free.values()) == {"free"}
    assert acorns.set_all("custom", "leaves", 75, 0) == {"pay_custom": "leaves", "custom_cost": 75}
    rows = {r[0]: r for r in acorns.menu({**acorns.AcornTossSource.defaults, **free})}
    assert all(r[2] == 0 and r[3] == 0 for r in rows.values())
    # moderators: free, and prices for all at once
    d = {**acorns.AcornTossSource.defaults}
    assert acorns.mod_command("!toss free tomato", d, 0.0)[0] == {"pay_tomato": "free"}
    assert len(acorns.mod_command("!toss free all", d, 0.0)[0]) == len(acorns.parts_of("everything"))
    changes, said = acorns.mod_command("!toss price all 20", {**d, "pay_acorn": "free"}, 0.0)
    assert changes["cost_acorn"] == 20 and changes["pay_acorn"] == "leaves" and changes["custom_cost"] == 20
    assert "Everything" in said
    assert acorns.mod_command("!toss bits acorn 25", {**d, "pay_acorn": "free"}, 0.0)[0] == {
        "bits_acorn": "25", "pay_acorn": "bits"}


def test_a_bits_purchase_too_small_for_the_thing_asked_is_kept_as_credit(ledger, monkeypatch):
    """(Heather/Primrose 2026-12-23) a throw-10 receipt can't pay for a 100 Bits Owl Swoop: it goes in the Pouch as
    the best throwable 10 Bits buy; a price that just changed still takes the old one for two minutes."""
    acorns = _plugin("acorn_toss")
    played = []
    monkeypatch.setattr(acorns, "_launch", lambda *a, **k: played.append(a[3]))
    monkeypatch.setattr(acorns, "_SETTINGS", {**acorns.AcornTossSource.defaults, "say_medals": False})
    acorns._PRICES.clear()
    told = acorns.from_viewer("twitch:1", "Fern", "sp:owl", 0.5, 0.5, now=1000.0, bits=10)
    assert "100 Bits now" in told and "Pouch" in told and not played
    assert sum(ledger.pouch("twitch:1").values()) == 1 and "sp:owl" not in ledger.pouch("twitch:1")
    # the streamer raises the Owl to 250: a 100 Bits purchase in the next two minutes still plays
    acorns._SETTINGS["bits_sp_owl"] = "250"
    assert "on its way" in acorns.from_viewer("twitch:2", "Moss", "sp:owl", 0.5, 0.5, now=1010.0, bits=100)
    assert played == ["sp:owl"]
    # ...but not once the two minutes are up
    assert "250 Bits now" in acorns.from_viewer("twitch:3", "Ivy", "sp:owl", 0.5, 0.5, now=1200.0, bits=100)
    assert played == ["sp:owl"] and sum(ledger.pouch("twitch:3").values()) == 1
    # enough Bits play as before
    assert "on its way" in acorns.from_viewer("twitch:4", "Oak", "sp:owl", 0.5, 0.5, now=1201.0, bits=250)


def test_a_free_throw_needs_no_points_and_says_free(monkeypatch):
    acorns = _plugin("acorn_toss")
    from sprigcast import viewer_requests

    monkeypatch.setattr(viewer_requests, "_points", lambda: (False, "Leaves"))
    monkeypatch.setattr(acorns, "_SETTINGS", {**acorns.AcornTossSource.defaults, "pay_tomato": "free", "pay_pie": "bits",
                                             "cooldown": 0})
    monkeypatch.setattr(acorns, "_launch", lambda *a, **k: None)
    assert acorns.from_viewer("twitch:1", "Fern", "tomato", 0.5, 0.5, now=1000.0) == "Your free Tomato is on its way!"
    assert "Bits only" in acorns.from_viewer("twitch:1", "Fern", "pie", 0.5, 0.5, now=1001.0)  # pie: Bits only


def test_a_bits_act_for_a_plugin_that_isnt_on_waits_in_the_pouch(ledger):
    from sprigcast import extension_acts

    told = extension_acts.kept_all([{"user": "7", "name": "Fern", "kind": "throw", "id": "sp:bees", "bits": 100},
                                    {"user": "8", "name": "Moss", "kind": "catch", "bits": 50}])
    assert "Pouch" in told["7"] and "saved" in told["8"]
    assert ledger.pouch("twitch:7") == {"sp:bees": 1} and ledger.pouch("twitch:8") == {"basket": 1}
    rows = ledger.twitch_rows(["twitch:7", "youtube:x"], 5)
    assert list(rows) == ["7"] and rows["7"]["p"] == [["sp:bees", 1]] and rows["7"]["s"] == [0, 5, 0, 0]


def test_the_basket_shop_buys_and_throws_from_the_bag_and_bits_decide_the_pack(ledger, monkeypatch):
    """(user 2026-12-26 "shop should be in the mobile and twitch extension") What a Bits pack holds comes from the
    amount on Twitch's receipt, never from the kind or count the page sent."""
    from sprigcast import extension_acts

    catch = _plugin("critter_catch")
    calls = []
    monkeypatch.setattr(extension_acts, "_loaded", lambda kind: catch)
    monkeypatch.setattr(catch, "extension_buy", lambda s, key, name, jar, count=1, bits=0: calls.append(("buy", jar, count, bits)) or "Bought")
    monkeypatch.setattr(catch, "extension_throw", lambda s, key, name, now=None, bits=0, jar=None: calls.append(("throw", jar, bits)) or "Thrown")
    found = {"critter_catch": {}}
    one = lambda **act: extension_acts._one({"user": "7", "name": "Fern", "kind": "catch", **act}, found)  # noqa: E731
    assert one(buy="honey", n=2) == "Bought" and one(buy="honey", n=999) == "Bought" and one(jar="moon") == "Thrown"
    assert calls == [("buy", "honey", 2, 0), ("buy", "honey", 1, 0), ("throw", "moon", 0)]
    bits, kind, count = catch.SHOP_PACKS[0]
    other = next(k for k in catch.JARS if k != kind)
    told = one(buy=other, n=25, bits=bits)  # asks for another kind and more of them: gets the pack that amount buys
    assert f"{count} " in told and ledger.pouch("twitch:7") == {f"bag-{kind}": count}
    assert one(buy="moon", bits=7) == "Thrown" and calls[-1] == ("throw", None, 7)  # no such pack: a Bits Basket, never lost
    # the game is off, or SprigCast isn't live for viewers: the pack is in the bag all the same
    assert f"{count} " in extension_acts._one({"user": "8", "kind": "catch", "buy": kind, "bits": bits}, {})
    told = extension_acts.kept_all([{"user": "9", "kind": "catch", "buy": kind, "bits": bits}, {"user": "10", "kind": "catch", "bits": bits}])
    assert ledger.pouch("twitch:8") == ledger.pouch("twitch:9") == {f"bag-{kind}": count}
    assert ledger.pouch("twitch:10") == {"basket": 1} and "saved" in told["10"]


def test_screen_shows_fill_the_screen_stay_light_and_flash_softly(ledger):
    """(user 2026-12-24 "also throw animations like rain, thunderstorm, fireworks that explode all over the screen in
    different colors, blizzard, etc")"""
    from sprigcast import acorn_specials, acorn_weather
    from sprigcast.core import drawn

    acorns = _plugin("acorn_toss")
    rows = {r[0]: r for r in acorns.menu({})}
    assert {"rain", "storm", "fireworks", "blizzard"} <= set(acorn_weather.GROUP)
    assert acorns.parts_of("show") == [f"sp_{sid}" for sid in acorn_weather.GROUP]
    assert acorns._thing("thunderstorm") == "sp_storm"
    for sid in acorn_weather.GROUP:
        assert rows[f"sp:{sid}"][4] == "show" and rows[f"sp:{sid}"][3] in (10, 25, 50, 100, 250, 500, 1000)
        sp = acorn_specials.make(sid, 0.6, 0.5, 0.0, "Fern")
        sp.seed = 7  # where things land comes from the seed: the same every run, so this can't fail by chance
        most, seen, left, right = 0, set(), 1280.0, 0.0
        for step in range(int(sp.seconds * 10)):
            d = drawn.Drawn(1280, 720)
            acorn_specials.draw(d, sp, step / 10, 1280, 720)
            most = max(most, len(d.places))
            seen |= {place.key for place in d.places}
            for place in d.places:
                if not place.key.startswith("fill:"):
                    left = min(left, place.transform[4] + place.x)
                    right = max(right, place.transform[4] + place.x + abs(place.w))
            for place in d.places:  # nothing lights the whole screen up brightly (easy on the eyes)
                if place.key.startswith("fill:") and place.w >= 1280:
                    r, g, b, a = (int(v) for v in place.key[5:].split(","))
                    assert a * place.opacity <= 140, place.key
                    assert sid != "storm" or min(r, g, b) < 200 or a <= acorn_weather.FLASH_MOST, place.key  # lightning
        assert 8 <= most <= 260, (sid, most)  # a full screen from a couple of hundred pictures at the very most
        assert len(seen) <= 40, sid  # and few different ones (each painted once and kept)
        assert left < 420 and right > 860, (sid, left, right)  # all over the screen through the show, not only at the spot
        for _at, name in acorn_specials.CUES[sid]:
            assert 0.2 < abs(acorn_specials.sfx(name)).max() <= 1.0, name
            assert len(acorn_specials.sfx(name)) <= 4 * 48000 + 8  # the long sounds are short ones, started again
        assert acorn_weather.icon(sid) is not None
    assert all(b - a >= 1.0 for a, b in zip(acorn_weather.STRIKES, acorn_weather.STRIKES[1:], strict=False))
    assert acorn_weather.FLASH_MOST <= 90


def test_scares_and_memes_draw_play_loud_and_stickers_dont_wait(ledger):
    """(user 2026-12-23 "add more throwables and louder sounds", "to scare", "and meme the streamer")"""
    from sprigcast import acorn_pranks, acorn_specials
    from sprigcast.core import drawn

    acorns = _plugin("acorn_toss")
    rows = {r[0]: r for r in acorns.menu({})}
    for item in ("tomato", "egg", "snowball", "pie", "balloon", "slime", "banana", "duck", "donut", "pillow", "glitter",
                 "spaghetti", "fish", "paint", "cupcake", "honey", "mushroom", "popcorn"):
        assert item in rows and acorns.drawn_art("item", item, 64) is not None
        assert acorns.drawn_art("splat", item, 64, 2) is not None
        assert abs(acorns.sfx(acorns.LAND_SOUND[item])).max() > 0.9
    assert rows["sp:ghost"][4] == "scare" and rows["sp:shades"][4] == "meme" and rows["sp:owl"][4] == "special"
    for sid in acorn_pranks.GROUP:
        sp = acorn_specials.make(sid, 0.5, 0.4, 0.0, "Fern")
        for share in (0.05, 0.3, 0.6, 0.95):
            d = drawn.Drawn(640, 360)
            acorn_specials.draw(d, sp, sp.seconds * share, 640, 360)
        for _at, name in acorn_specials.CUES[sid]:
            assert abs(acorn_specials.sfx(name)).max() > 0.6, name
        assert acorn_pranks.icon(sid) is not None or acorn_specials.STAR[sid]
    acorns.PLAYING.clear()
    acorns._SETTINGS.update({**acorns.AcornTossSource.defaults, "meme_size": "large"})
    acorns.special("bark", 0.5, 0.5, now=10.0)
    acorns.special("bark", 0.5, 0.5, now=10.0)
    sticker = acorns.special("shades", 0.5, 0.5, now=10.0)  # on the face at once, beside two specials
    assert sticker.born == 10.0 and sticker.size == 1.6
    assert acorns.special("ghost", 0.5, 0.5, now=10.0).born > 10.0
    assert acorns._thing("cool shades") == "sp_shades" and acorns._thing("tomato") == "tomato"


def test_memes_follow_the_face_the_webcam_sees_else_sit_where_tapped():
    """(user 2026-12-23 "face tracking if a webcam is available if not let them place it where ever")"""
    from sprigcast import acorn_pranks, acorn_specials
    from sprigcast.core import faces

    faces.forget()
    sp = acorn_specials.make("googly", 0.3, 0.3, 0.0)
    at = acorn_pranks.spot(sp, 1000, 1000, now=5.0)
    assert not at.tracked and at.nose == (300, 300)  # no webcam: where the viewer tapped
    assert faces.wanted(now=5.5) and not faces.wanted(now=7.0)  # the finder looks only while a meme is up
    face = {"box": (0.6, 0.2, 0.2, 0.3), "eyes": ((0.74, 0.32), (0.65, 0.3)), "nose": (0.7, 0.38), "mouth": (0.7, 0.44)}
    faces.publish([face], now=5.0)
    near = acorn_specials.make("googly", 0.66, 0.35, 0.0)
    at = acorn_pranks.spot(near, 1000, 1000, now=5.1)
    assert at.tracked and at.nose == (700, 380) and at.eyes[0][0] < at.eyes[1][0] and at.top[1] < 220
    assert abs(at.s - 92 / 0.44) < 2 and 10 < at.tilt < 15  # sized by the eyes' gap, turned with the head
    faces.publish([{**face, "box": (0.5, 0.2, 0.2, 0.3), "nose": (0.6, 0.38)}], now=5.2)
    moved = acorn_pranks.spot(near, 1000, 1000, now=5.25)
    assert 600 < moved.nose[0] < 700  # follows, smoothed
    gone = acorn_pranks.spot(near, 1000, 1000, now=9.0)
    assert gone.tracked and gone.nose == moved.nose  # out of sight: stays where it last was
    assert not acorn_pranks.spot(acorn_specials.make("googly", 0.1, 0.9, 0.0), 1000, 1000, now=5.25).tracked  # far away
    acorns = _plugin("acorn_toss")
    acorns._SETTINGS.update({**acorns.AcornTossSource.defaults, "follow_face": False})
    faces.publish([face], now=time.monotonic())
    assert not acorn_pranks.spot(acorns.special("stache", 0.66, 0.35), 1000, 1000).tracked
    acorns._SETTINGS.update(acorns.AcornTossSource.defaults)
    faces.forget()


def test_acorn_toss_lets_go_of_its_pictures_and_sounds_when_nothing_is_thrown(monkeypatch, ledger):
    """(user 2026-12-24 "make them lightweight, efficient and not bleed or store memory for long periods")"""
    from sprigcast import acorn_pranks, acorn_specials, acorn_weather

    acorns = _plugin("acorn_toss")
    clock = [1000.0]
    monkeypatch.setattr(acorns.time, "monotonic", lambda: clock[0])
    acorns.THROWS.clear()
    acorns.PLAYING.clear()
    acorns._SETTINGS.update(acorns.AcornTossSource.defaults)
    leaf = acorns.AcornTossSource("t", dict(acorns.AcornTossSource.defaults))
    leaf.wake()
    for kind in ("storm", "fireworks", "dark", "peck"):
        acorns.special(kind, 0.5, 0.5, now=clock[0]).born = clock[0]
    assert "thunder" in acorn_specials._SFX  # made as it was thrown, not later on the sound's own thread
    thunder = acorn_specials.sfx("thunder")
    assert thunder.shape[1] == 2 and thunder.base is not None and thunder.base.nbytes == thunder.shape[0] * 4  # kept once
    for _ in range(40):
        clock[0] += 0.25
        leaf.video_frame()
        leaf.read_block(480)
    held = (acorn_weather._PAINTED, acorn_pranks._PAINTED, acorn_specials._PAINTED, acorn_specials._SFX)
    assert all(held)
    clock[0] += 30  # all over: still kept for a while (another is likely soon), and nothing is drawn
    assert leaf.video_frame() is None and all(held)
    clock[0] += acorns.REST_S
    leaf.video_frame()
    assert not any(held) and not acorns.PICTURES._made and not acorns._SFX and not leaf._playing
    acorns.special("rain", 0.5, 0.5, now=clock[0])  # and it all comes back when the next one is thrown
    clock[0] += 0.2
    assert leaf.video_frame() is not None and acorn_weather._PAINTED and abs(leaf.read_block(480)).max() > 0
    leaf.sleep()  # off screen (another bloom): let go at once
    assert not any(held)
    acorns.PLAYING.clear()


@pytest.mark.parametrize("name", ["acorn_toss", "critter_memes", "critter_bingo", "next_stream"])
def test_each_new_leaf_can_be_made_and_draws(name):
    """Every new leaf can be added to a scene (a missing size once stopped Acorn Toss and Critter Memes being made)."""
    plugin = _plugin(name)
    cls = next(c for c in vars(plugin).values() if isinstance(c, type) and c.__name__.endswith("Source")
               and c.__module__ == plugin.__name__)
    leaf = cls("t", dict(cls.defaults))
    w, h = leaf.size
    assert w > 0 and h > 0
    leaf.wake()
    leaf.video_frame()
    leaf.close() if hasattr(leaf, "close") else None


def test_your_own_pictures_go_to_the_extension_small(tmp_path):
    from PySide6.QtGui import QColor, QImage

    from sprigcast import extension_link

    acorns = _plugin("acorn_toss")
    for name in ("Tomato", "Rubber Duck"):
        image = QImage(800, 600, QImage.Format.Format_ARGB32)
        image.fill(QColor("#d8342a"))
        image.save(str(tmp_path / f"{name}.png"))
    found = acorns.thumbnails({"folder": str(tmp_path)})
    assert set(found) == {"my:Tomato", "my:Rubber Duck"}
    assert all(u.startswith("data:image/") and len(u) <= acorns.THUMB_MOST for u in found.values())
    text = extension_link.pictures_text({f"my:{n}": "data:image/png;base64," + "A" * 11000 for n in range(20)})
    assert len(text) <= extension_link.MAX_PICTURES


def test_acorn_toss_takes_nothing_for_a_throw_nobody_would_see(monkeypatch, ledger):
    """(user 2026-12-26 "tried buying in the twitch extension but there was no feedback") A leaf asleep in a bloom
    that is off stream can't show a throw: Bits are kept in the Pouch, points aren't taken, and the viewer is told."""
    import gc

    from sprigcast import acorn_extras

    acorns = _plugin("acorn_toss")
    gc.collect()
    clock = [5000.0]
    monkeypatch.setattr(acorns.time, "monotonic", lambda: clock[0])
    acorns.THROWS.clear()
    leaf = acorns.AcornTossSource("asleep", dict(acorns.AcornTossSource.defaults))
    assert not acorns.showing() and acorns.extension_view(leaf.settings, clock[0])["on"] is False  # never drawn yet
    said = acorns.from_viewer("twitch:9", "Pip", "acorn", 0.5, 0.5, bits=100)
    assert "saved in your Pouch" in said and "no more Bits" in said and not acorns.THROWS
    assert acorn_extras.pouch("twitch:9").get("acorn") == 1
    assert "nothing was taken" in acorns.from_viewer("twitch:9", "Pip", "acorn", 0.5, 0.5) and not acorns.THROWS
    leaf.wake()
    leaf.video_frame()  # the engine draws it: on stream
    assert acorns.showing() and acorns.extension_view(leaf.settings, clock[0])["on"] is True
    assert "on its way" in acorns.from_viewer("twitch:9", "Pip", "acorn", 0.5, 0.5, bits=100) and len(acorns.THROWS) == 1
    clock[0] += acorns.SEEN_S + 1  # the engine stopped asking (the bloom left the stream)
    assert not acorns.showing()
    leaf.video_frame()
    leaf.sleep()
    assert not acorns.showing()
    acorns.THROWS.clear()


def test_acorn_toss_trouble_sounds_block_the_view_and_messes_stay_until_wiped(monkeypatch, ledger):
    """(user 2026-12-26: it is "to annoy the streamer by throwing things at the stream to block his view or play
    sounds or cause stuff like that"; picked bigger splats, sound pranks, screen trouble, messes that stay)"""
    import numpy as np

    from sprigcast import acorn_specials, acorn_trouble
    from sprigcast.core.drawn import Drawn

    acorns = _plugin("acorn_toss")
    clock = [9000.0]
    monkeypatch.setattr(acorns.time, "monotonic", lambda: clock[0])
    acorns.THROWS.clear()
    acorns.PLAYING.clear()
    acorns._SETTINGS.clear()
    acorns._SETTINGS.update(acorns.AcornTossSource.defaults)
    assert acorns.size_px(acorns.AcornTossSource.defaults) >= 360 and acorns.AcornTossSource.defaults["stay"] >= 8
    for group, n in (("sound", 8), ("trouble", 5), ("mess", 3)):
        parts = acorns.parts_of(group)
        assert len(parts) == n and all(f"on_{p}" in acorns.AcornTossSource.defaults for p in parts)
    for sid, _name, _star, seconds, bits, _tip in acorn_trouble.ALL:  # each is drawn, and each is heard
        sp = acorn_specials.make(sid, 0.6, 0.5, 0.0)
        d = Drawn(1280, 720)
        acorn_specials.draw(d, sp, min(1.0, seconds / 2), 1280, 720)
        assert d.places, sid
        assert bits in (25, 50, 100, 250) and acorn_specials.CUES[sid]
        for _at, name in acorn_specials.CUES[sid]:
            sound = acorn_specials.sfx(name)
            assert sound.shape[1] == 2 and 0.2 < abs(sound).max() <= 1.0, name
    fly = acorn_specials.sfx("mosquito")  # (user "Fly sound should play in separate headphones") it goes ear to ear
    half = len(fly) // 12
    sides = [float(abs(fly[i:i + half, 0]).mean() - abs(fly[i:i + half, 1]).mean()) for i in range(0, len(fly) - half, half)]
    assert max(sides) > 0.05 and min(sides) < -0.05 and not np.shares_memory(fly[:, 0], fly[:, 1])
    assert np.shares_memory(*acorn_specials.sfx("alarm").T)  # the rest stay in the middle, kept once
    sp = acorn_specials.make("ink", 0.5, 0.5, 0.0)  # Ink Splash: most of the view is under ink
    d = Drawn(1280, 720)
    acorn_specials.draw(d, sp, 3.0, 1280, 720)
    assert sum(pl.w * pl.h for pl in d.places) > 2.5 * 1280 * 720
    # a mess stays (Messes Stay At Most), beside the rest, until the streamer wipes it off
    leaf = acorns.AcornTossSource("m", dict(acorns.AcornTossSource.defaults))
    leaf.wake()
    tar = acorns.special("tar", 0.5, 0.5, now=clock[0])
    assert tar.seconds == 120 and tar.born == clock[0]
    for kind in ("rain", "fog", "gum"):
        acorns.special(kind, 0.5, 0.5, now=clock[0])
    assert acorns.PLAYING[-1].born == clock[0]  # gum didn't wait for the two shows
    clock[0] += 60
    assert leaf.video_frame() is not None and tar in acorns.PLAYING
    acorns.throw("mud", 0.5, 0.5, "Pip", clock[0])
    assert acorns.wipe() == 3 and not acorns.THROWS  # the mud, the tar and the gum
    assert abs(tar.seconds - (60 + acorn_trouble.WIPE_S)) < 1e-6
    clock[0] += 1.0
    leaf.video_frame()
    assert tar not in acorns.PLAYING and acorns.wipe() == 0
    acorns._SETTINGS["mess_stay"] = 0  # 0: until wiped
    assert acorns.special("web", 0.1, 0.1, now=clock[0]).seconds == acorns.MESS_LONGEST_S
    assert acorns._run_hotkey(None, acorns.WIPE_HOTKEY) == "Acorn Toss: wiped."
    acorns.PLAYING.clear()


def test_acorn_toss_screen_trouble_is_done_by_the_engine_and_taken_off_again(monkeypatch, ledger):
    from types import SimpleNamespace

    from sprigcast.core.scene import Canvas, Filter, Scene, SceneCollection, SceneItem, SourceConfig

    acorns = _plugin("acorn_toss")
    clock = [100.0]
    monkeypatch.setattr(acorns.time, "monotonic", lambda: clock[0])
    acorns.PLAYING.clear()
    acorns._TROUBLE_WAITING.clear()
    acorns._TROUBLE_ON.clear()
    col = SceneCollection(
        canvases=[Canvas(id="h", width=64, height=36)],
        sources=[SourceConfig(id="game", kind="color", name="Game", settings={}),
                 SourceConfig(id="cam", kind="color", name="Camera", settings={},
                              filters=[Filter(id="mine", kind="hang", name="Hang", enabled=False)]),
                 SourceConfig(id="off", kind="color", name="Not on stream", settings={}),
                 SourceConfig(id="toss", kind=acorns.KIND, name="Acorn Toss", settings={}),
                 SourceConfig(id="toss-placed", kind="scene", name="Acorn Toss", settings={"scene": "p-toss"})],
        scenes=[Scene(id="main", name="Main", canvas="h", items=[SceneItem(source=i) for i in ("game", "cam", "toss-placed")]),
                Scene(id="brb", name="BRB", canvas="h", items=[SceneItem(source="off")]),
                Scene(id="p-toss", name="Acorn Toss", canvas="h", kind="part", items=[SceneItem(source="toss")])],
        active_scenes={"h": "main"})
    commits = []
    api = SimpleNamespace(col=col, host=SimpleNamespace(commit_quiet=lambda: commits.append(1)))
    kinds = lambda sid: [f.kind for f in col.source(sid).filters if f.id != "mine"]  # noqa: E731
    acorns.special("quake", 0.5, 0.5, now=clock[0])
    acorns.special("flip", 0.5, 0.5, now=clock[0])
    acorns.trouble(api, clock[0])
    assert kinds("game") == ["look_shake", "hang"] and len(commits) == 1
    assert kinds("cam") == ["look_shake"]  # the streamer's own Hang is left as it is
    assert not kinds("off") and not kinds("toss") and not kinds("toss-placed")  # what is thrown stays upright
    shake = col.source("game").filters[0]
    assert shake.enabled and shake.settings["seconds"] == 6.0 and shake.settings["size"] > 0.02
    clock[0] += 6.5  # the Earthquake is over, Upside Down (10 s) goes on
    acorns.trouble(api, clock[0])
    assert kinds("game") == ["hang"] and not kinds("cam") and len(commits) == 2
    clock[0] += 4
    acorns.trouble(api, clock[0])
    assert not kinds("game") and len(commits) == 3 and not acorns._TROUBLE_ON
    assert [f.id for f in col.source("cam").filters] == ["mine"]
    acorns.special("blurry", 0.5, 0.5, now=clock[0])
    clock[0] += 30  # nothing looked in time (the window was busy): it isn't started late
    acorns.trouble(api, clock[0])
    assert not kinds("game") and not acorns._TROUBLE_WAITING and len(commits) == 3
    acorns.PLAYING.clear()


def test_acorn_toss_barrage_throws_two_dozen_and_tar_drips_down_the_longer_it_stays(monkeypatch):
    """(user 2026-12-26) "they can throw multiple regular ones for bits ... like a barrage"; "does the tar drips down
    the screen"; "let me see how they look in 3d" then "looks good": the messes are models, not painted here."""
    acorns = _plugin("acorn_toss")
    from sprigcast import acorn_specials, acorn_trouble
    from sprigcast.core.drawn import Drawn

    clock = [9000.0]
    monkeypatch.setattr(acorns.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(acorns, "_SETTINGS", {**acorns.AcornTossSource.defaults, "sound": False, "on_mud": False})
    acorns.THROWS.clear()
    acorns.PLAYING.clear()
    row = next(row for row in acorns.menu(acorns._SETTINGS) if row[0] == "sp:barrage")
    assert row[1:] == ["Barrage", -1, 100, "trouble"]  # for Bits, like everything that takes over the stream
    acorns.special("barrage", 0.5, 0.5, "Fern", now=clock[0])
    thrown = list(acorns.THROWS)
    assert len(thrown) == acorn_trouble.BARRAGE == 24 and len({t.item for t in thrown}) > 5
    assert all(t.item != "mud" and t.name == "Fern" for t in thrown)  # only what the streamer left on
    assert all(0 < t.born - clock[0] <= 0.2 + acorn_trouble.BARRAGE_S for t in thrown)  # one after another
    assert all(0.05 < t.x < 0.95 and 0.05 < t.y < 0.95 for t in thrown)
    # the models are there, and kept only where rest() lets go of them
    for name in ("tar", "gum", "web", "ink0", "ink1", "ink2", *(s[0] for s in acorn_trouble.SOUNDS)):
        assert acorn_trouble._asset(name) is not None, name
    tar = acorn_specials.make("tar", 0.5, 0.3, 0.0)
    tar.lasts = 600

    def lowest(t: float) -> float:
        d = Drawn(1280, 720)
        acorn_specials.draw(d, tar, t, 1280, 720)
        assert len(d.places) <= 1 + 2 * acorn_trouble.DRIPS
        return max(pl.y + pl.h for pl in d.places if pl.transform[:4] == (1, 0, 0, 1))  # the drips: drawn upright

    assert lowest(5) < lowest(30) < lowest(120) < lowest(500) <= 0.3 * 720 + acorn_trouble.DRIP_FAR * 720 + 0.3 * 720
    acorn_specials.rest()
    assert not acorn_trouble._PAINTED


def test_acorn_toss_shows_who_threw_it_and_pausing_takes_nothing_from_anyone(monkeypatch, ledger):
    """(user 2026-12-27) the thrower's name sits beside a landed throw for a few seconds, whole inside the view, and
    the streamer's Pause Throws stops new ones: points stay, Bits go in the Pouch, and the panel is told."""
    from PySide6.QtWidgets import QApplication

    from sprigcast import acorn_extras
    from sprigcast.store import acorn_toss as toss

    _app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(toss, "_SETTINGS", dict(toss.AcornTossSource.defaults))
    monkeypatch.setattr(toss, "_LEAVES", {})
    monkeypatch.setattr(toss, "PAUSE", {"on": False})
    toss.THROWS.clear()
    toss.PLAYING.clear()
    try:
        t = toss.throw("mud", 0.99, 0.99, "A_Viewer_With_A_Long_Name1", now=100.0)
        tag = toss.name_tag(t.name)
        assert tag is not None and tag.width() > 100
        assert toss.tag_place(t, 100.1, 8, 720, tag.width(), tag.height()) is None  # still flying
        left, top, opacity = toss.tag_place(t, 100.0 + toss.FLY_S + 1.0, 8, 720, tag.width(), tag.height())
        assert opacity == 1.0 and left + tag.width() <= toss.W - 8 and top + tag.height() <= toss.H - 8
        assert toss.tag_place(t, 100.0 + toss.FLY_S + toss.TAG_S + 0.1, 8, 720, tag.width(), tag.height()) is None
        assert toss.name_tag("") is None
        toss.PLAYING.clear()
        toss.special("barrage", 0.5, 0.5, "Dana", now=200.0)
        assert all(not b.tag for b in toss.THROWS if b.born >= 200.0)  # one name, not two dozen
        toss.rest()
        assert not toss._TAGS

        assert toss.pause(True, now=201.0) is True and not toss.THROWS
        before = dict(acorn_extras.pouch("u1"))
        said = toss.from_viewer("u1", "Dana", "acorn", 0.5, 0.5, now=202.0)
        assert "paused" in said and "nothing was taken" in said and not toss.THROWS
        said = toss.from_viewer("u1", "Dana", "acorn", 0.5, 0.5, now=203.0, bits=25)
        assert "Pouch" in said and "paused" in said and not toss.THROWS
        assert acorn_extras.pouch("u1").get("acorn", 0) == before.get("acorn", 0) + 1
        view = toss.extension_view(toss._SETTINGS, 204.0)
        assert view["on"] is False and view["paused"] is True
        changes, reply = toss.mod_command("!toss resume", toss._SETTINGS, 205.0)
        assert changes == {} and "back on" in reply and toss.PAUSE["on"] is False
        assert "paused" not in toss.extension_view(toss._SETTINGS, 206.0)
        assert "on its way" in toss.from_viewer("u1", "Dana", "acorn", 0.5, 0.5, now=207.0, pouch=True)
        assert toss._run_hotkey(None, toss.PAUSE_HOTKEY).endswith("paused.") and toss.PAUSE["on"] is True
        assert toss._paused(False)(None, {}) == {"paused": False} and toss._paused(None)(None, {}) == {"paused": True}
        assert toss._state(None, {})["paused"] is True and toss._paused(True)(None, {}) == {"paused": True}
    finally:
        toss.PAUSE["on"] = False
        toss.THROWS.clear()
        toss.PLAYING.clear()
        toss.rest()


def test_acorn_toss_is_a_sprig_of_any_size_on_both_canvases_and_splats_stay_inside(monkeypatch):
    """(user 2026-12-27: "Sprig only", "make sure it size properly when resized", "Works for both horizontal n
    vertical") no Show on Every Bloom; a vertical twin draws the same throws for its own shape; a throw aimed at an
    edge lands far enough inside that the splat shows, whatever size the streamer gave the sprig."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.store import acorn_toss as toss

    _app = QApplication.instance() or QApplication([])
    cls = toss.AcornTossSource
    assert not getattr(cls, "everywhere", False) and "every_bloom" not in cls.defaults
    assert cls.steps[0][0] == "Quick Start" and cls.steps[0][1][0] == "size_pick" and cls.tall_twin == (toss.H, toss.W)
    clock = [9000.0]
    monkeypatch.setattr(toss.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(toss, "PAUSE", {"on": False})
    toss.THROWS.clear()
    toss.PLAYING.clear()
    leaf = cls("wide", {**cls.defaults, "size_pick": "small"})
    twin = cls("tall", {"follows": "wide"})
    try:
        assert leaf.size == (toss.W, toss.H) and twin.size == (toss.H, toss.W)
        assert twin.look["size_pick"] == "small" and toss._SETTINGS["size_pick"] == "small"  # the twin never speaks for it
        t = toss.throw("mud", 1.0, 0.0, "Pip", now=9000.0)
        keep = toss.size_px(leaf.settings) * toss.KEEP
        for size in ((toss.W, toss.H), (toss.H, toss.W)):
            x, y = toss.spot(t, size, keep)
            assert x == size[0] - keep and y == keep  # in from the corner by the splat's half width: it lands whole
            assert toss.place(t, 9000.0 + toss.FLY_S + 1, 8, size, keep)[1:3] == (x, y)
        assert toss.spot(t, (200, 100), 500) == (100.0, 50.0)  # no room for a whole one: the middle
        view = (960.0, 0.0, 1920.0, 1080.0)  # the streamer cropped the sprig to its right half
        assert toss.spot(t, (toss.W, toss.H), keep, view) == (1920.0 - keep, keep)
        t.x = 0.0
        assert toss.spot(t, (toss.W, toss.H), keep, view)[0] == 960.0 + keep
        at = toss.tag_place(t, 9000.0 + toss.FLY_S + 1, 8, 280, 300, 46, (toss.W, toss.H), keep, view)
        assert at is not None and at[0] >= 968  # the name stays inside what is in view too
        t.x = 1.0
        # what is in view, read from the garden: resized to a third and cropped on Build
        from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

        col = SceneCollection(canvases=[Canvas(id="h", name="Main", width=1920, height=1080)], sources=[
            SourceConfig(id="wide", kind=toss.KIND, name="Acorn Toss"),
            SourceConfig(id="placed", kind="scene", name="Acorn Toss", settings={"scene": "p"})], scenes=[
            Scene(id="p", name="Acorn Toss", canvas="h", kind="part", items=[SceneItem(source="wide", align="top_left")]),
            Scene(id="main", name="Main", canvas="h", items=[
                SceneItem(source="placed", align="top_left", scale=1 / 3, crop=(960, 0, 0, 80))])],
            active_scenes={"h": "main"})
        assert toss.boxes(col) == {"wide": (960.0, 0.0, 1920.0, 1000.0, 1 / 3)}
        monkeypatch.setattr(toss, "BOXES", toss.boxes(col))
        clock[0] = 9000.0 + toss.FLY_S + 1
        wide, tall = leaf.video_frame(), twin.video_frame()
        shape = lambda f: (f.width, f.height) if hasattr(f, "places") else (f.shape[1], f.shape[0])  # noqa: E731
        assert shape(wide) == (toss.W, toss.H) and shape(tall) == (toss.H, toss.W)
        assert toss.showing()
    finally:
        toss.BOXES.clear()
        toss.THROWS.clear()
        toss.PLAYING.clear()
        toss.rest()


def test_acorn_toss_previews_throw_real_things_and_every_kind_of_special(monkeypatch):
    """(Dew, 0.7 test build 6) Preview > A Viewer Throws showed nothing: it picked from the viewers' whole menu,
    specials included, and a special has no picture to throw. And no special could be seen before a viewer paid."""
    from PySide6.QtWidgets import QApplication

    from sprigcast import acorn_specials, acorn_trouble
    from sprigcast.store import acorn_toss as toss

    _app = QApplication.instance() or QApplication([])
    cls = toss.AcornTossSource
    monkeypatch.setattr(toss, "_soon", lambda: None)
    toss.THROWS.clear()
    toss.PLAYING.clear()
    leaf = cls("wide", dict(cls.defaults))
    try:
        sims = [s[0] for s in cls.simulations(dict(cls.defaults))]
        assert sims[0] == "twitch:throw" and len(sims) == 1 + len(toss.PREVIEWS) + len(toss.PREVIEW_GROUPS)
        for _ in range(20):
            assert leaf.simulate("twitch:throw")
        assert len(toss.THROWS) == 60 and all(t.item in toss.NAMES for t in toss.THROWS)
        toss.THROWS.clear()
        seen = set()
        for sim in sims[1:]:
            toss.PLAYING.clear()
            assert leaf.simulate(sim), sim
            seen.add(acorn_specials.GROUP[toss.PLAYING[-1].kind])
            if toss.PLAYING[-1].kind in acorn_trouble.STICKY:
                assert toss.PLAYING[-1].lasts == toss.PREVIEW_MESS_S  # a mess in a preview goes by itself
        assert seen == set(acorn_specials.GROUP.values())
        assert not leaf.simulate("twitch:sp:nope") and not leaf.simulate("twitch:other")
        # the specials, a kind to a step: every special's rows are in exactly one of the three
        rows = [k for name, keys in cls.steps if name in ("Specials and Shows", "Scares and Memes", "Pranks and Messes")
                for k in keys if k.startswith("on_sp_")]
        assert sorted(rows) == sorted(f"on_sp_{sid}" for sid in acorn_specials.IDS)
        assert max(sum(k.startswith("on_sp_") for k in keys) for _n, keys in cls.steps) <= 16

        class Api:
            col = type("Col", (), {"sources": [type("S", (), {"kind": toss.KIND})()]})()

        toss.PLAYING.clear()
        assert toss._special(Api, {"special": "rain"}) == {"played": "rain"} and toss.PLAYING[-1].kind == "rain"
        import pytest

        with pytest.raises(toss.ApiError):
            toss._special(Api, {"special": "acorn"})
    finally:
        toss.THROWS.clear()
        toss.PLAYING.clear()
        toss._TROUBLE_WAITING.clear()
        toss.rest()
