"""Chat Walkers store plugin (user 2026-12-05): chatters walk the bottom of the stream as Village Critters."""

import json
import random
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from sprigcast import community, plugin_hooks, plugin_store
from sprigcast.chat import ChatMessage
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.core import drawn
from sprigcast.core.source import create_source, known_kinds

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def cw(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app import lowend

    monkeypatch.setattr(lowend, "weak_now", list)  # (a 4-thread test runner would count as weak)
    plugin = next(p for p in plugin_store.catalog() if p.id == "chat_walkers")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_chat_walkers"]
    module.PICKS = module.Picks(tmp_path / "walkers.json")
    module.JOURNALS = module.Journals(tmp_path / "critter-catch.json")
    from sprigcast import ignored, partners

    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(tmp_path / "critter-partners.json"))
    monkeypatch.setattr(partners, "_TAKING", {})
    monkeypatch.setattr(partners, "_INVITED", {"stream": None, "keys": set()})
    monkeypatch.setattr(ignored, "_path", lambda: tmp_path / "ignored.json")  # a Hidden Accounts name moves to the
    monkeypatch.setitem(ignored._CACHE, "data", None)  # Ignore List: never into the next test file's
    said = []
    monkeypatch.setattr(community, "say", said.append)
    from sprigcast import walker_chat

    monkeypatch.setattr(walker_chat, "INLINE", [True])  # (lines go out on their own thread in the app)
    monkeypatch.setattr(module, "_chat_live", lambda: True)  # chat lines go out only while live
    module.said = said
    FEED.clear()
    yield module
    FEED.clear()
    plugin_hooks.output_changed("stream", None)
    plugin_store.remove(tmp_path / "plugins", "chat_walkers")
    assert "chat_walkers" not in known_kinds()


def settings(cw, **more):
    """A leaf's settings. Starter Critters off unless asked: these tests are about walkers, not partners (those are
    at the end)."""
    return {**cw.ChatWalkersSource.defaults, "starters": False, **more}


def test_walkers_keep_chat_read_and_know_the_151_critters(cw):
    assert "chat_walkers" in CHAT_READERS
    assert len(cw.village()) == 151 and cw.find("moplet").num == 1 and cw.find("#1").name == "Moplet"


def test_a_chatter_walks_in_with_a_common_critter_of_their_own(cw):
    crowd = cw.Crowd()
    rnd = random.Random(1)
    assert cw.heard(crowd, "twitch:1", "Fern", "hello", 0.0, settings(cw), rnd) == "chat"
    w = crowd.walkers["twitch:1"]
    assert cw.find(str(w.num)).rarity == "common" and w.bubble == "hello"
    again = cw.Crowd()
    cw.heard(again, "twitch:1", "Fern", "back", 0.0, settings(cw), rnd)
    assert again.walkers["twitch:1"].num == w.num  # the same critter next stream


def test_most_walkers_and_idle_ones_leave(cw):
    crowd = cw.Crowd()
    s = settings(cw, most_walkers=2, idle_minutes=1)
    for i in range(3):
        cw.heard(crowd, f"twitch:{i}", f"V{i}", "hi", float(i), s)
    assert set(crowd.walkers) == {"twitch:1", "twitch:2"}  # the quietest made room
    crowd.tidy(s, 61.5)
    assert set(crowd.walkers) == {"twitch:2"}


def test_emotes_and_picking_only_caught_critters(cw):
    crowd = cw.Crowd()
    s = settings(cw)
    assert cw.heard(crowd, "kick:5", "Moss", "!jump", 0.0, s) == "jump"
    w = crowd.walkers["kick:5"]
    cw.step(w, 0.4, 0.1, 1920)
    action, frame, lift = cw.pose(w, 0.4)
    assert w.state == "jump" and action == "jump" and lift > 0 and 0 < frame < 7
    cw.step(w, 1.0, 0.1, 1920)
    assert w.state in ("walk", "idle")
    assert cw.heard(crowd, "kick:5", "Moss", "!walker Moplet", 1.0, s) == "not caught"
    community.save_json(cw.JOURNALS.path, {"season": community.SEASON,
                                             "keepers": {"kick:5": {"v": format(1 << 1, "x"), "g": ""}}})
    assert cw.heard(crowd, "kick:5", "Moss", "!walker Moplet", 2.0, s) == "picked"
    assert w.num == 1 and cw.PICKS.rows["kick:5"]["num"] == 1
    assert cw.heard(crowd, "kick:5", "Moss", "!walker Moplet Glimmer", 3.0, s) == "not caught"
    assert cw.heard(crowd, "kick:5", "Moss", "!walker Nobody", 3.0, s) == "no such"
    assert cw.heard(crowd, "kick:5", "Moss", "!walker", 3.0, s) == "who"
    assert "You can pick from 1 critter with" in cw.said[-1]
    assert cw.heard(crowd, "kick:5", "Moss", "!walker Mosslow", 4.0, settings(cw, only_caught=False)) == "picked"


class _Bank:
    """The chat bot's Points, as walker_arena uses them."""

    def __init__(self, **points):
        self.points = dict(points)
        self.earned = {}

    def points_of(self, key):
        return self.points.get(key, 0)

    def add_points(self, key, amount, name="", earned=True):
        self.points[key] = max(0, self.points.get(key, 0) + amount)
        if amount > 0 and earned:
            self.earned[key] = self.earned.get(key, 0) + amount
        return self.points[key]


@pytest.fixture
def arena(monkeypatch):
    from sprigcast import walker_arena

    walker_arena.ARENA = walker_arena.Arena()
    monkeypatch.setattr(walker_arena, "WINS_BOARD", walker_arena.Wins(None))
    bank = _Bank()
    monkeypatch.setattr(walker_arena, "_bank", lambda: bank)
    monkeypatch.setattr(walker_arena, "_points_word", lambda: "Leaves")
    yield walker_arena, bank
    walker_arena.ARENA = walker_arena.Arena()


def test_duels_are_off_unless_turned_on_and_need_an_accept(cw, arena):
    """User 2026-12-08 (mockup 173): !duel @name 50, !accept, they fight, the winner takes the stake."""
    walker_arena, bank = arena
    bank.points.update({"twitch:1": 40, "twitch:2": 30})
    crowd = cw.Crowd()
    for key, name in (("twitch:1", "Fern"), ("twitch:2", "Moss"), ("twitch:3", "Ivy")):
        cw.heard(crowd, key, name, "hi", 0.0, settings(cw))
    assert cw.heard(crowd, "twitch:1", "Fern", "!duel @Moss", 100.0, settings(cw)) == "chat"
    on = settings(cw, duels=True, duel_max_stake=50)
    assert cw.heard(crowd, "twitch:1", "Fern", "!duel @Moss 90", 100.0, on) == "short"  # kept to 50; Fern has 40
    assert cw.heard(crowd, "twitch:1", "Fern", "!duel @Moss 20", 100.0, on) == "asked"
    assert "for 20 Leaves" in cw.said[-1] and "!accept" in cw.said[-1]
    assert cw.heard(crowd, "twitch:3", "Ivy", "!duel @Fern", 101.0, on) == "busy"  # one at a time
    assert cw.heard(crowd, "twitch:3", "Ivy", "!accept", 101.0, on) == "nothing"  # not the one asked
    assert cw.heard(crowd, "twitch:2", "Moss", "!accept", 102.0, on) == "fight"
    state = cw.arena(102.5)
    assert state["mode"] == "duel" and state["phase"] == "fight" and state["pairs"] == [["twitch:1", "twitch:2"]]
    assert "Fern (Lv " in cw.said[-2] and "1 " in cw.said[-2] and "Type a number" in cw.said[-1]  # their moves
    now, rnd, planned = 102.0, random.Random(3), ""
    while cw.arena(now)["phase"] == "fight":  # turn by turn, until one is knocked out
        planned = cw.arena(now)["bouts"][0]["loser"] or planned
        now += 0.25
        cw.settle_arena(crowd, on, now, rnd)
    state = cw.arena(now)
    winner, loser = state["winner"], state["out"][0]
    assert loser == planned  # the one the picture showed going down
    assert state["phase"] == "done" and {winner, loser} == {"twitch:1", "twitch:2"}
    win = 20 + walker_arena.BONUS_DEFAULT  # the stake, plus the Win Bonus (user 2026-12-17)
    assert bank.points == {"twitch:1": 40 + (win if winner == "twitch:1" else -20),
                           "twitch:2": 30 + (win if winner == "twitch:2" else -20)}
    assert {c["key"]: c["amount"] for c in state["changes"]} == {winner: win, loser: -20}
    assert "wins the duel" in cw.said[-1] and f"gets {win} Leaves" in cw.said[-1]
    assert crowd.walkers[winner].state == "jump" and crowd.walkers[loser].state == "sleep"
    cw.settle_arena(crowd, on, now + walker_arena.DONE_S)
    assert cw.arena(now + walker_arena.DONE_S)["mode"] == ""
    assert cw.heard(crowd, "twitch:1", "Fern", "!duel @Ivy", 130.0, on) == "too soon"  # a minute between


def test_an_unanswered_duel_ends_and_without_points_it_is_friendly(cw, arena, monkeypatch):
    walker_arena, _bank = arena
    monkeypatch.setattr(walker_arena, "_bank", lambda: None)
    crowd = cw.Crowd()
    on = settings(cw, duels=True)
    for key, name in (("kick:1", "Fern"), ("kick:2", "Moss")):
        cw.heard(crowd, key, name, "hi", 0.0, on)
    assert cw.heard(crowd, "kick:1", "Fern", "!duel @Moss 50", 1.0, on) == "asked"
    assert cw.arena(1.0)["stake"] == 0 and "Leaves" not in cw.said[-1]  # Points off: no stake
    cw.settle_arena(crowd, on, 1.0 + walker_arena.DUEL_ASK_S)
    assert "didn't answer" in cw.said[-1] and cw.arena(40.0)["mode"] == ""


def test_battle_royale_from_a_mod_last_walker_standing_takes_the_pot(cw, arena):
    walker_arena, bank = arena
    names = ["Fern", "Moss", "Ivy", "Oak", "Elm"]
    bank.points.update({f"twitch:{i}": 100 for i in range(5)})
    bank.points["twitch:4"] = 5  # too few to join
    crowd = cw.Crowd()
    on = settings(cw, royale=True, royale_join_s=20)
    for i, name in enumerate(names):
        cw.heard(crowd, f"twitch:{i}", name, "hi", 0.0, on)
    assert cw.heard(crowd, "twitch:0", "Fern", "!royale 10", 1.0, on) == "chat"  # not a mod
    assert cw.heard(crowd, "twitch:0", "Fern", "!royale 10", 1.0, on, boss=True) == "open"
    assert "!join" in cw.said[-1] and "entry 10 Leaves" in cw.said[-1]
    for i in range(5):
        cw.heard(crowd, f"twitch:{i}", names[i], "!join", 2.0, on)
    assert cw.arena(2.0)["fighters"] == ["twitch:0", "twitch:1", "twitch:2", "twitch:3"]  # Elm is short
    rnd = random.Random(7)
    now = 21.0
    cw.settle_arena(crowd, on, now, rnd)
    assert cw.arena(now)["round"] == 1 and len(cw.arena(now)["pairs"]) == 2
    while cw.arena(now)["phase"] != "done":
        now += walker_arena.FIGHT_S
        cw.settle_arena(crowd, on, now, rnd)
    state = cw.arena(now)
    assert len(state["out"]) == 3 and state["pot"] == 30 and state["round"] == 2
    assert bank.points[state["winner"]] == 100 + 30 + walker_arena.BONUS_DEFAULT and all(bank.points[k] == 90 for k in state["out"])
    assert "last walker standing" in cw.said[-1] and "80 Leaves" in cw.said[-1]
    assert bank.earned[state["winner"]] == walker_arena.BONUS_DEFAULT  # the pot came from viewers: not earned


def test_the_knocked_out_are_gone_until_its_over_and_the_winner_stays_put(cw, arena, monkeypatch):
    """(streamer 2026-12-22: the defeated slid across the screen once the winner was decided)"""
    monkeypatch.setattr(drawn, "wanted", lambda: True)
    clock = [100.0]
    monkeypatch.setattr(cw.time, "monotonic", lambda: clock[0])
    source = create_source("chat_walkers", "w", settings(cw, royale=True, royale_join_s=20, house_walkers=6,
                                                                 who_walks="house"))
    source.video_frame()
    say = []
    arena[0].open_royale(arena[0].ARENA, 0, clock[0], source.settings, say.append, house=True)
    where, seen_done = {}, False
    for _ in range(4000):
        clock[0] += 0.1
        source.video_frame()
        now = cw.arena(clock[0])
        if not now["mode"]:
            break
        seen_done |= now["phase"] == "done"
        for key in cw._lying(now):
            x = source.crowd.walkers[key].x
            assert where.setdefault(key, x) == x
    assert seen_done and len(where) == 6 and not cw.arena(clock[0])["mode"]
    back = [source.crowd.walkers[k] for k in where]
    assert sum(w.x < 0 or w.x > cw.W for w in back) == 5  # they stroll back in from the sides
    for _ in range(300):
        clock[0] += 0.1
        source.video_frame()
    assert all(0 < w.x < cw.W for w in back)


def test_too_few_for_a_royale(cw, arena):
    walker_arena, _bank = arena
    crowd = cw.Crowd()
    on = settings(cw, royale=True)
    cw.heard(crowd, "twitch:1", "Fern", "!royale", 0.0, on, boss=True)
    cw.heard(crowd, "twitch:1", "Fern", "!join", 1.0, on)
    cw.settle_arena(crowd, on, 61.0)
    assert "Not enough walkers" in cw.said[-1] and cw.arena(61.0)["mode"] == ""


def test_walkers_come_from_chat_only_while_live_and_are_drawn(cw, monkeypatch):
    monkeypatch.setattr(cw.critter_rig, "ready", cw.critter_rig.strip)  # (its moves there at once)
    monkeypatch.setattr(drawn, "wanted", lambda: True)
    source = create_source("chat_walkers", "w", {"starters": False})
    clock = [100.0]
    monkeypatch.setattr(cw.time, "monotonic", lambda: clock[0])
    assert source.video_frame() is not None  # one clear frame
    FEED.push(ChatMessage("twitch", "Fern", "hello", user_id="1"))
    clock[0] += 1
    assert source.video_frame() is None and not source.crowd.walkers  # off air: nobody comes
    plugin_hooks.output_changed("stream", 1.0)
    FEED.push(ChatMessage("twitch", "Fern", "hello again", user_id="1"))
    clock[0] += 1
    frame = source.video_frame()
    assert isinstance(frame, drawn.Drawn) and len(frame.items()) == 4  # its shadow, critter, name, bubble
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="chat_walkers")]))
    assert cw._get(api, {})["walkers"][0]["name"] == "Fern"
    cw._clear(api, {})
    clock[0] += 1
    source.video_frame()
    assert not source.crowd.walkers


def test_off_air_says_when_walkers_come_and_how_to_pair(cw):
    """V1 build 9 (user): off air read like a fault; say how to set it up with the Twitch extension instead."""
    from sprigcast import extension_link

    walkers = sys.modules["sprigcast_plugin_chat_walkers"]

    was = extension_link.LINK.status
    try:
        extension_link.LINK.status = "not connected"
        assert "Tools → Twitch Extension" in walkers._off_air_words() and walkers._off_air_words().startswith("Waiting")
        extension_link.LINK.status = "connected"
        assert "paired" in walkers._off_air_words()
    finally:
        extension_link.LINK.status = was


def test_extension_card_status_says_connected_or_what_the_link_says(monkeypatch):
    from sprigcast import extension_link
    from sprigcast.store import chat_walkers

    monkeypatch.setattr(extension_link.LINK, "auth", lambda: None)
    monkeypatch.setattr(extension_link.LINK, "status", "connected")
    assert chat_walkers.extension_card_status() == (True, "Paired. Change it in Tools → Twitch Extension.")
    monkeypatch.setattr(extension_link.LINK, "status", "connected, but the helper answered 500")
    assert chat_walkers.extension_card_status()[0]
    monkeypatch.setattr(extension_link.LINK, "status", "not connected: get a code from the extension's setup page")
    assert chat_walkers.extension_card_status() == (False, "Not paired. Pair it in Tools → Twitch Extension.")


def test_a_vertical_twin_draws_the_leaders_walkers_along_its_bottom(cw):
    """Dew, build 50: on the vertical canvas walkers walked in a 1080x608 band. The twin shows the same walkers on a
    tall picture; it reads no chat itself."""
    leader = cw.ChatWalkersSource("cwl", dict(cw.ChatWalkersSource.defaults))
    twin = cw.ChatWalkersSource("cwt", {"follows": "cwl"})
    assert twin.size == (cw.TALL_W, cw.TALL_H) and cw.ChatWalkersSource.tall_twin == (cw.TALL_W, cw.TALL_H)
    assert leader.simulate("twitch:chat")
    leader.video_frame()
    assert leader.crowd.walkers and not twin.crowd.walkers
    frame = twin.video_frame()
    picture = frame.paint() if hasattr(frame, "paint") else frame
    size = (picture.width(), picture.height()) if hasattr(picture, "width") else (picture.shape[1], picture.shape[0])
    assert size == (cw.TALL_W, cw.TALL_H)


def test_a_twin_draws_only_when_its_leader_stepped(cw):
    """Dew, 0.7 test build 4: the vertical twin drew 2,565 times in 2 minutes while its leader walked at 20 a second:
    a picture the same as the last one. It draws once for each step of its leader's walkers."""
    leader = cw.ChatWalkersSource("cwl3", dict(cw.ChatWalkersSource.defaults))
    twin = cw.ChatWalkersSource("cwt3", {"follows": "cwl3"})
    assert leader.simulate("twitch:chat")
    leader.video_frame()
    assert cw._LEADERS.get("cwl3") is leader
    leader.crowd.last = 100.0
    assert twin._follow(100.0) is not None
    assert twin._follow(100.04) is None  # the leader hasn't stepped since
    leader.crowd.last, twin._still = 100.05, None  # (as if a walker moved)
    assert twin._follow(100.07) is not None
    twin._still = None
    assert twin._follow(100.6) is not None  # a leader that stopped drawing: the twin goes on by itself

def test_a_twin_with_no_leader_on_any_bloom_draws_its_own_walkers(cw):
    """Dew, build 51: Chat Walkers added only from the Vertical view showed nothing: its twin followed a horizontal
    copy that no bloom shows. A twin with no running leader leads itself on the tall picture."""
    twin = cw.ChatWalkersSource("cwt2", {"follows": "nowhere"})
    assert twin.simulate("twitch:chat")
    frame = twin.video_frame()
    assert frame is not None and twin.crowd.walkers
    picture = frame.paint() if hasattr(frame, "paint") else frame
    size = (picture.width(), picture.height()) if hasattr(picture, "width") else (picture.shape[1], picture.shape[0])
    assert size == (cw.TALL_W, cw.TALL_H)


def test_a_paired_extension_says_connected_after_a_restart_off_air(monkeypatch):
    """Dew, V1 build 10: the card said "Not connected" after every restart though paired: the saved key was only
    read while live. The card and the off-air words read it."""
    from sprigcast import extension_link
    from sprigcast.app import settings_dialog
    from sprigcast.store import chat_walkers

    monkeypatch.setattr(extension_link, "LINK", extension_link.Link())
    monkeypatch.setattr(settings_dialog, "read_secret", lambda name: "123.key" if name == extension_link.SECRET else "")
    assert chat_walkers.extension_card_status()[0]
    assert "paired" in chat_walkers._off_air_words()


def test_the_settings_only_say_where_the_extension_pairs(monkeypatch):
    """(user 2026-12-16 "remove the connect and disconnect so that it can stay in one location"; Petal's card drawing,
    user OK 12-27) Chat Walkers' settings have no code box, Connect, Disconnect or pairing line: Only Caught Critters
    is a card, and the extension pairs in Tools > Twitch Extension only."""
    from PySide6.QtWidgets import QApplication, QPushButton

    QApplication.instance() or QApplication([])
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import chat_walkers

    cls = chat_walkers.ChatWalkersSource
    dialog = SettingsDialog("Chat Walkers", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    assert not [b.text() for b in dialog.findChildren(QPushButton) if b.text() in ("Connect", "Disconnect", "Pair")]
    assert "extension_code" not in dialog.rows and "only_caught" in cls.switch_cards
    assert not getattr(cls, "notes", None) and not getattr(cls, "note_buttons", None)
    dialog.close()


def test_the_settings_are_steps_as_tabs_and_keep_every_choice(monkeypatch):
    """(user 2026-12-27 22:10Z, Petal's card drawing) Quick Start: the command, how many walk, then where chat plays
    as place cards; Walkers and Fights are switch cards with their numbers in panels under them, House Walkers in Walkers; then
    Leaderboard and Pick a Look. Every setting has one place, none is lost, no row has a grey line, and what's set
    comes back as it was."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app import plugin_steps
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.chat import tikfinity
    from sprigcast.store import chat_walkers

    monkeypatch.setattr(tikfinity, "SUPPORTED", True)  # (TikTok's card is Windows only: the page as it is there)
    monkeypatch.setattr("sprigcast.app.shown_places.signed_in", set)  # (nowhere: every platform shows)
    cls = chat_walkers.ChatWalkersSource
    steps = dict(plugin_steps.plan(cls, [k for k in cls.defaults if k not in cls.unshown]))
    assert list(steps) == ["Quick Start", "Walkers", "Fights", "Leaderboard", "Pick a Look"]
    assert steps["Quick Start"] == ["who_walks", "command", "most_walkers", "idle_minutes", "play_twitch", "play_youtube",
                                    "play_kick", "play_tiktok"]
    assert not getattr(cls, "hints", None)  # (no grey lines under rows)
    assert set(cls.place_cards) == {k for k in cls.defaults if k.startswith("play_")}
    for step, cards in (("Walkers", 6), ("Fights", 5)):  # switch cards first, their numbers in panels under them
        keys = steps[step]
        assert all(k in cls.switch_cards for k in keys[:cards]) and not any(k in cls.switch_cards for k in keys[cards:])
    assert all(k in placed_keys for k in cls.step_bars for placed_keys in [sum(steps.values(), [])])
    assert cls.shows_when["duel_max_stake"][0] == "duels" and cls.shows_when["viewer_royale_cost"][0] == "viewer_royale"
    placed = [k for keys in steps.values() for k in keys]
    assert len(placed) == len(set(placed)) and set(placed) == set(cls.defaults) - set(cls.unshown)
    placed = [k for _title, keys in cls.steps for k in keys]
    had = {**cls.defaults, "most_walkers": 7, "royale": True, "duel_max_stake": 40, "hidden_accounts": "Pal",
           "duels": True, "play_kick": False, "monthly_reset": False, "extension_code": "kept"}
    dialog = SettingsDialog("Chat Walkers", dict(cls.defaults), had, None, cls=cls)
    whole = [t for t in dialog.step_cards if ", Part " not in t and t != "More"]  # (Petal rule B) splits a tall step
    assert dialog.stepped and whole == [title for title, _keys in cls.steps]
    assert [t for t in dialog.step_tab_titles if ", Part " not in t and t != "More"] == list(cls.step_tabs)
    assert {k: v for k, v in dialog.values().items() if k in placed} == {k: had[k] for k in placed}
    assert dialog.fields["most_walkers"].width() == dialog.fields["idle_minutes"].width()  # one straight column
    chips = {c.text(): c for c in dialog.step_pill.group.buttons()}
    chips[cls.step_tabs["Fights"]].click()
    assert dialog.preview_focus == "tab:fights"
    chips[cls.step_tabs["Pick a Look"]].click()
    assert dialog.preview_focus == "tab:look"
    dialog.step_pill.group.buttons()[0].click()
    assert dialog.preview_focus == "tab:walkers"
    dialog.close()


def test_each_tabs_preview_shows_its_own_picture_and_touches_nothing(cw):
    from sprigcast import walker_arena

    cls = cw.ChatWalkersSource
    plain = cls.sample({})
    for tab in cls.tab_samples.values():
        for settings in ({}, {"size": 250}, {"size": 40, "house_walkers": 30, "names": False}):
            assert cls.sample(settings, simulation=tab).width() > 0
        assert cls.sample({}, simulation=tab) != plain
    small, big = (cls.sample({"size": size}, simulation="tab:look") for size in (100, 250))
    assert small.size() == big.size() and small != big  # Critter Size shows in the Preview
    assert not walker_arena.ARENA.busy()


def test_bots_and_listed_accounts_never_walk_and_long_lines_walk_quietly(cw):
    """(user 2026-12-08, walkers mockup) Hide These Accounts and Bubble Limit."""
    _random = random
    cw._OWN_BOT.update(names=frozenset({"slothbot", "sprigkick"}), at=0.0)
    crowd = cw.Crowd()
    s = settings(cw, hidden_accounts="Pal, @Bramble")
    rnd = _random.Random(1)
    assert cw.heard(crowd, "twitch:1", "Nightbot", "hello", 1.0, s, rnd) == "hidden"
    assert cw.heard(crowd, "twitch:2", "SlothBot", "hello", 1.0, s, rnd) == "hidden"  # your own chat bot
    assert cw.heard(crowd, "kick:6", "sprigkick", "hello", 1.0, s, rnd) == "hidden"  # your Kick chat bot
    assert cw.heard(crowd, "twitch:3", "bramble", "hello", 1.0, s, rnd) == "hidden"
    assert cw.heard(crowd, "kick:4", "Pal", "hello", 1.0, s, rnd) == "hidden"
    assert not crowd.walkers
    assert cw.heard(crowd, "twitch:5", "Fern", "good morning!", 1.0, s, rnd) == "chat"
    assert crowd.walkers["twitch:5"].bubble == "good morning!"
    cw.heard(crowd, "twitch:5", "Fern", "x" * 41, 2.0, s, rnd)  # past 40 letters: no new bubble
    assert crowd.walkers["twitch:5"].bubble == "good morning!"
    assert cw.heard(crowd, "twitch:1", "Nightbot", "hi", 3.0, {**s, "hide_bots": False}, rnd) == "chat"
    cw._OWN_BOT.update(names=frozenset(), at=-1e9)


def test_a_duel_is_drawn_with_its_banner_spark_and_points(cw, monkeypatch):
    """(user 2026-12-08, mockup 173; boxing 2026-12-22) the pair meets and trades blows, the loser goes to dust, points
    float up."""
    monkeypatch.setattr(cw, "crown_holder", lambda now=None: "")
    monkeypatch.setattr(drawn, "wanted", lambda: False)
    s = settings(cw)
    crowd = cw.Crowd()
    rnd = random.Random(2)
    a, b = crowd.come("twitch:1", "Fern", 0.0, s, rnd), crowd.come("twitch:2", "Hoot", 0.0, s, rnd)
    a.x, b.x = 300.0, 1500.0
    fight = {"mode": "duel", "phase": "fight", "fighters": ["twitch:1", "twitch:2"], "out": [],
             "pairs": [["twitch:1", "twitch:2"]], "names": {"twitch:1": "Fern", "twitch:2": "Hoot"}, "winner": "",
             "bouts": [{"a": "twitch:1", "b": "twitch:2", "loser": "twitch:2", "hearts": 3,
                        "blows": [[1.5, "twitch:1", "hit"], [2.5, "twitch:2", "hit"], [3.5, "twitch:1", "hit"],
                                  [5.5, "twitch:1", "hit"]], "finish": "slam"}],
             "round": 1, "pot": 0, "stake": 50, "left_s": 1.0, "phase_s": 1.55, "changes": []}
    assert cw.face_off(crowd, fight, s) == {"twitch:1", "twitch:2"}
    assert a.x < b.x and b.x - a.x < 400  # they meet in the middle, facing each other
    plain = cw.paint_walkers(list(crowd.walkers.values()), s, 10.0, 1920, 1080)
    drawn_fight = cw.paint_walkers(list(crowd.walkers.values()), s, 10.0, 1920, 1080, 1.0, fight)
    assert not np.array_equal(plain, drawn_fight)  # the banner and the spark
    done = {**fight, "phase": "done", "out": ["twitch:2"], "pairs": [], "winner": "twitch:1",
            "changes": [{"key": "twitch:1", "amount": 50, "age_s": 0.5}, {"key": "twitch:2", "amount": -50, "age_s": 0.5}]}
    cw.paint_walkers(list(crowd.walkers.values()), s, 11.0, 1920, 1080, 1.0, done)
    assert cw._fight_moves(done, [a, b], 11.0)[1] == {"twitch:2"}
    assert cw.face_off(crowd, {"mode": ""}, s) == set()  # over: everyone walks again
    does = {t: {k: v["do"] for k, v in cw._fight_moves({**fight, "phase_s": t}, [a, b], 10.0)[0].items()}
            for t in (1.55, 2.55, 4.6, 5.8, 6.9)}
    assert does == {1.55: {"twitch:1": "punch", "twitch:2": "hit"}, 2.55: {"twitch:1": "hit", "twitch:2": "punch"},
                    4.6: {"twitch:1": "jump", "twitch:2": "hit"}, 5.8: {"twitch:1": "jump", "twitch:2": "ko"},
                    6.9: {"twitch:1": "cheer", "twitch:2": "ko"}}
    hearts = cw._fight_moves({**fight, "phase_s": 3.6}, [a, b], 10.0)[0]
    assert hearts["twitch:1"]["hearts"] == 2 and hearts["twitch:2"]["hearts"] == 1


@pytest.fixture(autouse=True)
def _no_health_file(monkeypatch):
    """Every partner starts whole, and no fight writes the real critter-health.json."""
    from sprigcast import critter_items

    monkeypatch.setattr(critter_items, "_path", lambda: None)
    critter_items.forget()
    yield
    critter_items.forget()


def _fought(seed: int, a=(1, 12), b=(1, 12), mode: str = "duel", picks=()):
    """A whole turn-by-turn fight between critter a and b ((number, level)), nobody picking unless `picks`."""
    from sprigcast import walker_arena, walker_battle

    walker_battle.CRITTER_OF[0] = {"a": a, "b": b}.get
    rnd = random.Random(seed)
    bout = walker_arena._bout("a", "b", mode, rnd)
    t = 0.0
    while not bout["loser"] and t < 900:
        for key, number in picks:
            walker_battle.pick(bout, key, number)
        walker_battle.step(bout, t, rnd)
        t += 0.1
    return bout


def test_the_defeated_is_dust_before_the_fight_is_over_and_the_winner_winds_up_first():
    """(streamer 2026-12-22: the defeated dissolve, "the finishing move to win should be cooler to know they about to
    win"), now at the end of a turn-by-turn fight (user 2026-12-25)"""
    from sprigcast import walker_fight

    seen = set()
    for seed in range(40):
        bout = _fought(seed)
        end, loser = bout["blows"][-1][0], bout["loser"]
        winner = "b" if loser == "a" else "a"
        seen.add(bout["finish"])
        assert bout["end"] == end and bout["blows"][-2][0] <= end - walker_fight.CHARGE_S  # done before the wind-up
        assert walker_fight.dust_at(bout, end + 0.3) is None and walker_fight.dust_at(bout, end + 2.5) == 1
        wind_up = walker_fight.moves(winner, bout, end - 0.7, 5.0)
        assert wind_up["glow"] > 0.4 and walker_fight.moves(loser, bout, end - 0.7, 5.0)["dizzy"]
        last = None
        for i in range(int((end + 2.5) * 60)):  # nobody jumps from one place to another between two pictures
            at = [walker_fight.moves(k, bout, i / 60, i / 60) for k in "ab"]
            if last is not None:
                assert all(abs(x["dx"] - y["dx"]) < 0.3 and abs(x["lift"] - y["lift"]) < 0.32
                           for x, y in zip(at, last, strict=True)), (seed, bout["finish"], i / 60 - end)
            last = at
        over = walker_fight.moves(winner, bout, end + 2.5, end + 2.5)
        assert over["do"] == "cheer" and over["dx"] == over["lift"] == 0
    assert seen == set(walker_fight.FINISHES)


def test_a_fight_goes_turn_by_turn_with_levels_moves_and_types():
    """(user 2026-12-25 battle plan) Health goes down hit by hit to the knock-out; the same critter at the same level
    is an even fight, a much higher level nearly always wins, and a viewer's pick is the move used."""
    from sprigcast import walker_arena, walker_battle

    lost = 0
    for seed in range(120):
        bout = _fought(seed)
        whens = [blow[0] for blow in bout["blows"]]
        assert whens == sorted(whens) and whens[0] >= walker_arena.RUN_S
        winner = "b" if bout["loser"] == "a" else "a"
        assert bout["blows"][-1][1:3] == [winner, "hit"] and bout["fighters"][bout["loser"]]["hp"] == 0
        assert walker_battle.hp_at(bout, bout["loser"], bout["end"]) == (0, bout["fighters"][bout["loser"]]["most"])
        assert walker_battle.hp_at(bout, bout["loser"], 0.0)[0] == bout["fighters"][bout["loser"]]["most"]
        assert bout["turn"] >= 1
        lost += bout["loser"] == "a"
    assert 35 < lost < 85  # an even chance
    strong = sum(_fought(seed, a=(1, 40), b=(1, 10))["loser"] == "b" for seed in range(40))
    assert strong >= 38
    bout = _fought(1, picks=(("a", 1),))
    first = bout["fighters"]["a"]["moves"][0]
    assert set(bout["fighters"]["a"]["used"]) == {first}  # every turn the move it was told
    assert bout["fighters"]["a"]["level"] == 12 and bout["fighters"]["a"]["types"] == "Moss"
    house = _fought(2, a=(1, 0), b=(4, 20))  # no level: it fights at the other's
    assert house["fighters"]["a"]["level"] == 20 and house["fighters"]["a"]["auto"] is False


def test_a_fighter_picks_a_move_by_typing_its_number_and_moves_lists_them(cw, arena):
    walker_arena, _bank = arena
    crowd = cw.Crowd()
    on = settings(cw, duels=True)
    for key, name in (("twitch:1", "Fern"), ("twitch:2", "Moss")):
        cw.heard(crowd, key, name, "hi", 0.0, on)
    assert cw.heard(crowd, "twitch:1", "Fern", "!moves", 1.0, on) == "moves"
    assert "Fern's" in cw.said[-1] and "(Lv " in cw.said[-1] and "1 " in cw.said[-1]
    assert cw.heard(crowd, "twitch:1", "Fern", "!moves", 2.0, on) == "too soon"
    assert cw.heard(crowd, "twitch:1", "Fern", "2", 3.0, on) == "chat"  # no fight: just chat
    cw.heard(crowd, "twitch:1", "Fern", "!duel @Moss", 4.0, on)
    cw.heard(crowd, "twitch:2", "Moss", "!accept", 5.0, on)
    cw.settle_arena(crowd, on, 5.5)
    assert cw.heard(crowd, "twitch:1", "Fern", "2", 6.0, on) == "move"
    bout = walker_arena.ARENA.bouts[0]
    assert bout["picks"]["twitch:1"] == bout["fighters"]["twitch:1"]["moves"][1]
    assert cw.heard(crowd, "twitch:1", "Fern", "9", 6.1, on) == "chat"  # no such move
    state = cw.arena(6.2)
    words = cw._banner_words(state, "Leaves")
    assert words[0] == "Duel"
    cw.draw_walkers(list(crowd.walkers.values()), on, 6.2, 1920, 1080, fight=state)  # the moves panel and the bars


def test_preview_simulate_walk_in_changes_the_sample(cw):
    """(Dew 12-08 sweep #21) Simulate > Twitch > Chatters Walk In changed nothing in the pop-up's Preview."""
    cls = cw.ChatWalkersSource
    plain, walking = cls.sample({}), cls.sample({}, simulation="twitch:chat")
    assert plain != walking


def test_the_canvas_sample_draws_walkers_true_to_size(cw, monkeypatch):
    """(user 2026-12-10 "do they actually look like this live so big?") Build's canvas fitted the pop-up's close-up
    strip to the whole leaf: walkers about 3x too big. The canvas sample is the whole leaf, walkers at live size."""
    from sprigcast.app import main_window
    from sprigcast.app.main_window import sample_image

    monkeypatch.setattr(main_window, "source_class", lambda kind: cw.ChatWalkersSource)
    picture = sample_image(cw.KIND, {})
    assert (picture.width(), picture.height()) == (cw.W, cw.H)
    tall = sample_image(cw.KIND, {"follows": "cwl"})
    assert (tall.width(), tall.height()) == (cw.TALL_W, cw.TALL_H)
    # nothing drawn above the walkers' strip: a 72 px walker plus its name and bubble
    alpha = [picture.pixelColor(x, y).alpha() for y in range(0, cw.H - 200, 8) for x in range(0, cw.W, 16)]
    assert not any(alpha)
    strip = cw.ChatWalkersSource.sample({})  # the pop-up's Preview keeps its close-up
    assert strip.height() < cw.H / 2


def test_house_walkers_fill_the_hill_and_make_room_for_viewers(cw):
    crowd = cw.Crowd()
    on = settings(cw, most_walkers=5, house_walkers=4)
    rnd = random.Random(2)
    crowd.keep_house(4, 0.0, on, rnd)
    house = [w for w in crowd.walkers.values() if w.key.startswith(cw.HOUSE)]
    assert len(house) == 4 and all(w.name.endswith("(house)") for w in house)
    assert not cw.PICKS.rows  # nobody's pick
    crowd.keep_house(4, 3600.0, on, rnd)
    crowd.tidy(on, 3600.0)
    assert len(crowd.walkers) == 4  # they never go quiet
    for i in range(3):
        cw.heard(crowd, f"twitch:{i}", f"Viewer{i}", "hi", 3601.0, on, rnd)
        crowd.keep_house(4, 3601.0, on, rnd)
    assert len(crowd.walkers) == 5 and sum(k.startswith("twitch:") for k in crowd.walkers) == 3  # viewers first
    crowd.keep_house(0, 3602.0, on, rnd)
    assert not any(k.startswith(cw.HOUSE) for k in crowd.walkers)


def test_the_garden_opens_a_royale_and_house_walkers_battle_it_out_alone(cw, arena):
    walker_arena, bank = arena
    crowd = cw.Crowd()
    on = settings(cw, house_walkers=4, house_royale=True, house_royale_min=10, house_royale_max=20, royale_join_s=20)
    rnd = random.Random(5)
    crowd.keep_house(4, 0.0, on, rnd)
    assert crowd.house_royale(on, 0.0, False, rnd) == "off"  # only while live
    assert crowd.house_royale(on, 0.0, True, rnd) == "set" and 600 <= crowd.royale_at <= 1200
    assert crowd.house_royale(on, 599.0, True, rnd) == "waiting"
    now = crowd.royale_at
    assert crowd.house_royale(on, now, True, rnd) == "open" and "!join" in cw.said[-1] and crowd.royale_at > now
    cw.settle_arena(crowd, on, now + 5, rnd)
    assert cw.arena(now + 5)["fighters"] == []  # they wait for viewers until the join time is up
    now += 20
    cw.settle_arena(crowd, on, now, rnd)
    assert "house walkers battle it out" in cw.said[-1] and len(cw.arena(now)["fighters"]) == 4
    while cw.arena(now)["phase"] != "done":
        now += walker_arena.FIGHT_S
        cw.settle_arena(crowd, on, now, rnd)
    winner = cw.arena(now)["winner"]
    assert winner.startswith(cw.HOUSE) and not bank.points.get(winner) and "Leaves" not in cw.said[-1]
    assert "(house) is the last walker standing" in cw.said[-1]


def test_a_viewer_who_joins_a_garden_royale_fights_the_house_and_can_win_the_bonus(cw, arena):
    walker_arena, bank = arena
    bank.points["twitch:1"] = 10
    on = settings(cw, house_walkers=3, royale_join_s=20)
    for seed in range(40):
        walker_arena.ARENA.reset()
        crowd = cw.Crowd()
        rnd = random.Random(seed)
        crowd.keep_house(3, 0.0, on, rnd)
        cw.heard(crowd, "twitch:1", "Fern", "hi", 0.0, on, rnd)
        assert walker_arena.open_royale(walker_arena.ARENA, 0, 1.0, on, cw.said.append, house=True) == "open"
        assert cw.heard(crowd, "twitch:1", "Fern", "!join", 2.0, on, rnd) == "joined"
        now = 21.0
        cw.settle_arena(crowd, on, now, rnd)
        assert "The house walkers join in. 4 walkers" in cw.said[-1]
        while cw.arena(now)["phase"] != "done":
            now += walker_arena.FIGHT_S
            cw.settle_arena(crowd, on, now, rnd)
        if cw.arena(now)["winner"] == "twitch:1":
            assert bank.points["twitch:1"] == 10 + walker_arena.BONUS_DEFAULT
            return
        assert bank.points["twitch:1"] == 10  # lost to the house: nothing taken
    raise AssertionError("the viewer never won")


def test_house_walkers_mostly_rest_and_a_still_hill_is_not_drawn_again(cw):
    crowd = cw.Crowd()
    on = settings(cw, house_walkers=6)
    rnd = random.Random(4)
    crowd.keep_house(6, 0.0, on, rnd)
    walking = 0
    now = 0.0
    for _ in range(3000):  # ten minutes at 5 steps a second
        now += 0.2
        for w in crowd.walkers.values():
            cw.step(w, now, 0.2, cw.W, rnd)
            walking += w.state == "walk"
    assert walking / (3000 * 6) < 0.25  # resting most of the time
    for w in crowd.walkers.values():
        w.state, w.until, w.bubble = "sleep", now + 60, ""
    walkers = list(crowd.walkers.values())
    key = cw._still_key(walkers, {"mode": ""}, now)
    keys = [cw._still_key(walkers, {"mode": ""}, now + i / 15) for i in range(60)]  # four seconds of frames
    changes = sum(a != b for a, b in zip(keys, keys[1:], strict=False))
    assert key is not None and 0 < changes <= 4 * cw.REST_HZ * cw.critter_rig.BETWEEN + 1  # drawn again for a breath, not every frame
    walkers[0].state = "walk"
    assert cw._still_key(walkers, {"mode": ""}, now) is None
    viewer = cw.Walker("twitch:1", "Fern", 1, False, x=300, heading=1.0, seen=now)
    for _ in range(50):
        now += 0.2
        cw.step(viewer, now, 0.2, cw.W, rnd)
    assert viewer.state in ("walk", "idle")  # a viewer's walker still roams as before


def test_a_still_hill_draws_again_after_waking_or_a_settings_change(cw):
    walkers = [cw.Walker("house:0", "Moss (house)", 1, False, x=300, heading=1.0, seen=0.0, state="sleep", until=99.0)]
    a = cw._still_key(walkers, {"mode": ""}, 1.05, settings(cw))
    assert a == cw._still_key(walkers, {"mode": ""}, 1.15, settings(cw))
    assert a != cw._still_key(walkers, {"mode": ""}, 1.05, settings(cw, size=150))
    leaf = cw.ChatWalkersSource("walkers-1", settings(cw))
    leaf._still = a
    leaf.wake()
    assert leaf._still is None


def test_house_walkers_cant_be_challenged_and_a_timed_royale_waits_for_company(cw, arena):
    crowd = cw.Crowd()
    on = settings(cw, duels=True, house_royale=True, house_royale_min=1, house_royale_max=1)
    rnd = random.Random(1)
    crowd.keep_house(1, 0.0, on, rnd)
    cw.heard(crowd, "twitch:1", "Fern", "hi", 0.0, on, rnd)
    crowd.walkers["house:0"].name = "Moss"  # however its name is typed, a house walker isn't challenged
    assert cw.heard(crowd, "twitch:1", "Fern", "!duel @Moss", 1.0, on, rnd) == "no duel"
    lone = cw.Crowd()
    lone.keep_house(1, 0.0, on, rnd)
    assert lone.house_royale(on, 0.0, True, rnd) == "set"
    said = len(cw.said)
    assert lone.house_royale(on, 61.0, True, rnd) == "too few" and len(cw.said) == said


def test_more_chat_moves_play_the_fight_films_and_run_goes_somewhere(cw):
    """(user 2026-12-23 "more chat moves", "just make sure it is lightweight"): no new art, the fights' own moves."""
    crowd = cw.Crowd()
    s = settings(cw)
    for move in ("cheer", "guard", "dodge", "punch"):
        assert cw.heard(crowd, "kick:7", "Moss", f"!{move}", 0.0, s) == move
        w = crowd.walkers["kick:7"]
        for t in (0.0, 0.3, cw.EMOTE_S[move] - 0.05):
            action, frame, lift = cw.pose(w, t)
            assert action == move and 0 <= frame < 8 and lift == 0
        x = w.x
        cw.step(w, 0.2, 0.1, 1920)
        assert w.x == x  # these stay put
    assert cw.heard(crowd, "kick:7", "Moss", "!run", 10.0, s) == "run"
    w = crowd.walkers["kick:7"]
    x = w.x
    cw.step(w, 10.5, 0.5, 1920)
    assert abs(w.x - x) > 50 and cw.pose(w, 10.5)[0] == "run"
    cw.step(w, 13.0, 0.1, 1920)
    assert w.state in ("walk", "idle")


def test_a_viewer_pays_to_start_a_royale_and_waits_between(cw, arena):
    walker_arena, bank = arena
    bank.points.update({"twitch:1": 500, "twitch:2": 50})
    crowd = cw.Crowd()
    for key, name in (("twitch:1", "Fern"), ("twitch:2", "Moss")):
        cw.heard(crowd, key, name, "hi", 0.0, settings(cw))
    on = settings(cw, royale=True, viewer_royale=True, viewer_royale_cost=200, viewer_royale_wait=10)
    assert cw.heard(crowd, "twitch:1", "Fern", "!royale", 1.0, settings(cw, royale=True)) == "chat"  # not on
    assert cw.heard(crowd, "twitch:2", "Moss", "!royale", 1.0, on) == "short"
    assert cw.heard(crowd, "twitch:1", "Fern", "!royale 50", 1.0, on) == "open"
    state = cw.arena(1.0)
    assert bank.points["twitch:1"] == 300 and state["mode"] == "royale" and state["stake"] == 0
    assert state["fighters"] == ["twitch:1"] and any("spent 200 Leaves" in line for line in cw.said)
    walker_arena.ARENA.reset()
    assert cw.heard(crowd, "twitch:1", "Fern", "!royale", 302.0, on) == "wait" and "in 5 min" in cw.said[-1]
    assert cw.heard(crowd, "twitch:1", "Fern", "!royale", 602.0, on) == "open"


def test_a_team_battle_splits_chat_and_the_last_side_standing_shares_the_pot(cw, arena):
    walker_arena, bank = arena
    names = ["Fern", "Moss", "Ivy", "Oak", "Elm"]
    bank.points.update({f"twitch:{i}": 100 for i in range(5)})
    crowd = cw.Crowd()
    on = settings(cw, teams=True, royale_join_s=20)
    for i, name in enumerate(names):
        cw.heard(crowd, f"twitch:{i}", name, "hi", 0.0, on)
    assert cw.heard(crowd, "twitch:0", "Fern", "!teams 10", 1.0, settings(cw), boss=True) == "chat"  # off
    assert cw.heard(crowd, "twitch:0", "Fern", "!teams 10", 1.0, on, boss=True) == "open"
    assert "!join acorn" in cw.said[-1]
    for i in range(4):
        cw.heard(crowd, f"twitch:{i}", names[i], "!join dew", 2.0, on)  # everyone picks Dew
    cw.heard(crowd, "twitch:4", "Elm", "!join", 2.0, on)
    now = 21.0
    cw.settle_arena(crowd, on, now, random.Random(5))
    state = cw.arena(now)
    sides = [sum(1 for t in state["teams"].values() if t == i) for i in range(2)]
    assert sorted(sides) == [2, 3]  # moved over so it's a fair fight
    assert all(state["teams"][a] != state["teams"][b] for a, b in state["pairs"])
    assert "Team Acorn" in cw.said[-2]
    words = cw._banner_words(state, "Leaves")
    assert words[0] == "Team Battle" and "Acorn" in words[2] and "Dew" in words[2]
    rnd = random.Random(5)
    while cw.arena(now)["phase"] != "done":
        now += 0.5
        cw.settle_arena(crowd, on, now, rnd)
    state = cw.arena(now)
    won = state["teams"][state["winners"][0]]
    team = [k for k, t in state["teams"].items() if t == won]
    assert set(state["winners"]) == set(team) and "wins the Team Battle" in cw.said[-1]
    share = state["pot"] // len(team) + walker_arena.BONUS_DEFAULT
    for key in team:
        assert bank.points[key] in (100 + share, 100 - 10 + share)  # knocked out ones paid their entry, then share
        assert walker_arena.WINS_BOARD.of(key)["team"] == 1
    cw.draw_walkers(list(crowd.walkers.values()), on, now, 1920, 1080, fight=state)


def test_a_tournament_plays_a_bracket_one_match_at_a_time_with_byes(cw, arena, monkeypatch):
    monkeypatch.setattr(drawn, "wanted", lambda: True)
    walker_arena, bank = arena
    names = ["Fern", "Moss", "Ivy", "Oak", "Elm"]
    bank.points.update({f"twitch:{i}": 100 for i in range(5)})
    crowd = cw.Crowd()
    on = settings(cw, tourney=True, royale_join_s=20)
    for i, name in enumerate(names):
        cw.heard(crowd, f"twitch:{i}", name, "hi", 0.0, on)
    assert cw.heard(crowd, "twitch:0", "Fern", "!tourney 10", 1.0, on, boss=True) == "open"
    for i in range(5):
        cw.heard(crowd, f"twitch:{i}", names[i], "!join", 2.0, on)
    now, rnd, matches = 21.0, random.Random(9), 0
    cw.settle_arena(crowd, on, now, rnd)
    state = cw.arena(now)
    assert state["phase"] == "next" and len(state["bracket"][0]) == 5 and "First up" in cw.said[-2]
    tag, picture = cw._bracket_picture(state, 14)
    assert picture.width() > 50 and tag.startswith("walker-bracket:")
    cw.draw_walkers(list(crowd.walkers.values()), on, now, 1920, 1080, fight=state)
    seen = 0
    while cw.arena(now)["phase"] != "done":
        now += 0.5
        cw.settle_arena(crowd, on, now, rnd)
        state = cw.arena(now)
        if state["phase"] == "fight" and state["round"] != seen:
            seen = state["round"]
            matches += 1
            assert len(state["pairs"]) == 1 and "·" in cw._banner_words(state, "Leaves")[2]
            cw.draw_walkers(list(crowd.walkers.values()), on, now, 1920, 1080, fight=state)
    assert matches == 4 and len(state["out"]) == 4  # five walkers, four matches
    assert [len(r) for r in state["bracket"]] == [5, 3, 2, 1]
    champ = state["winner"]
    assert bank.points[champ] == 100 + 40 + walker_arena.BONUS_DEFAULT and "wins the Tournament" in cw.said[-1]
    assert walker_arena.WINS_BOARD.of(champ)["cup"] == 1


def test_wins_are_counted_and_chat_can_ask(cw, arena):
    walker_arena, _bank = arena
    board = walker_arena.WINS_BOARD
    crowd = cw.Crowd()
    s = settings(cw)
    cw.heard(crowd, "twitch:1", "Fern", "hi", 0.0, s)
    assert cw.heard(crowd, "twitch:1", "Fern", "!wins", 1.0, s) == "wins" and "no wins yet" in cw.said[-1]
    assert cw.heard(crowd, "twitch:1", "Fern", "!wins", 2.0, s) == "too soon"
    when = 1_798_000_000.0  # December 2026
    board.won("twitch:1", "Fern", "duel", when)
    board.won("twitch:1", "Fern", "royale", when)
    board.won("twitch:2", "Moss", "duel", when)
    walker_arena.count_win("house:1", "Moss (house)", "duel")  # the house never counts
    assert "house:1" not in board.rows
    assert [r["name"] for r in board.top(3, when)] == ["Fern", "Moss"]
    assert board.of("twitch:1", when + 40 * 86400)["month"] == 0  # a new month starts again
    assert board.rows["twitch:1"]["all"] == 2
    board.won("twitch:2", "Moss", "cup")
    assert "1. Moss (1)" in walker_arena.champions_line()
    assert "2 in all" in walker_arena.wins_line("twitch:1", "Fern")


def test_nothing_is_said_in_chat_off_air(cw, arena, monkeypatch):
    """(Maple, 0.7-3 Mac: a test royale posted "Battle Royale! Type !join" in the real Twitch chat off air)"""
    walker_arena, _bank = arena
    monkeypatch.setattr(cw, "_chat_live", lambda: False)
    before = len(cw.said)
    walker_arena.open_royale(walker_arena.ARENA, 0, 0.0, settings(cw, royale=True), lambda line: cw._say({}, line))
    assert walker_arena.ARENA.mode == "royale" and len(cw.said) == before


# Starter Critters (user 2026-12-24, partners.py) ------------------------------------------------------------------

def test_a_viewer_walks_only_once_they_pick_a_starter_and_is_told_once(cw):
    from sprigcast import partners

    cw._ASKED_STARTER.clear()
    crowd = cw.Crowd()
    on = settings(cw, starters=True)
    assert cw.heard(crowd, "twitch:1", "Fern", "hello", 0.0, on) == "no partner"
    assert not crowd.walkers and not cw.said  # the Chat Bot's welcome may say it: a moment first
    cw.say_asks(on, cw.ASK_WAIT_S)
    assert "!starter" in cw.said[-1] and "Moplet, Cinderpup, Puddlepip" in cw.said[-1]
    told = len(cw.said)
    cw.heard(crowd, "twitch:1", "Fern", "hello again", 1.0, on)
    assert len(cw.said) == told  # once a stream, not every line
    cw.heard(crowd, "twitch:1", "Fern", "!join", 2.0, on)  # a game they try to join tells them once more
    assert len(cw.said) == told + 1
    cw.heard(crowd, "twitch:1", "Fern", "!join", 3.0, on)
    assert len(cw.said) == told + 1
    assert cw.heard(crowd, "twitch:1", "Fern", "!starter cinderpup", 4.0, on) == "starter"
    assert "picked Cinderpup" in cw.said[-1]
    w = crowd.walkers["twitch:1"]
    assert (w.num, w.level) == (4, partners.START_LEVEL) and w.tag(on) == f"Fern Lv {partners.START_LEVEL}"
    assert w.tag(settings(cw, starters=True, show_levels=False)) == "Fern"
    cw.heard(crowd, "twitch:1", "Fern", "!critter", 5.0, on)
    assert "Fern's partner: Cinderpup" in cw.said[-1] and "Bellowhound" in cw.said[-1]
    house = cw.Crowd()
    house.keep_house(3, 0.0, on)
    assert len(house.walkers) == 3  # house walkers never need a partner


def test_a_partner_that_grows_changes_its_walker_with_a_sparkle(cw):
    from sprigcast import partners

    crowd = cw.Crowd()
    on = settings(cw, starters=True)
    cw.heard(crowd, "twitch:1", "Fern", "!starter moplet", 0.0, on)
    w = crowd.walkers["twitch:1"]
    crowd.follow_partners(on, 1.0)
    assert w.num == 1 and not cw.growing(w, 1.0)
    partners.PARTNERS.feed("twitch:1", partners.xp_for(partners.grows_at(1)))
    crowd.follow_partners(on, 2.0)
    assert w.num == 2 and w.level >= partners.grows_at(1) and cw.growing(w, 2.5) and not cw.growing(w, 2.0 + cw.GROW_S + 0.1)
    assert w.grew_from == 1
    assert cw._still_key([w], {}, 2.5) is None  # the hill draws while it evolves
    x = w.x
    cw.step(w, 3.0, 0.5, 1920)
    assert w.x == x  # and it stands where it is
    for at in (2.1, 2.0 + cw.GROW_AT[0] + 0.3, 2.0 + cw.GROW_AT[1] + 0.1, 2.0 + cw.GROW_AT[2] + 0.2, 2.0 + cw.GROW_S + 0.5):
        assert cw.draw_walkers([w], on, at, 640, 360) is not None  # every part of the evolution draws


def test_walker_switches_to_a_journal_critter_at_its_caught_level(cw, tmp_path):
    from sprigcast import partners

    crowd = cw.Crowd()
    on = settings(cw, starters=True)
    cw.heard(crowd, "twitch:1", "Fern", "!starter puddlepip", 0.0, on)
    w = crowd.walkers["twitch:1"]
    assert cw.pick(w, "pilfurr", on) == "not caught"
    cw.JOURNALS.keepers = {"twitch:1": {"v": format(1 << 83, "x"), "g": "", "lv": {"83": 21}}}
    cw.JOURNALS.path = None
    assert cw.pick(w, "pilfurr", on) == "picked"
    assert partners.PARTNERS.partner("twitch:1") == (83, False, 21) and w.level == 21
    assert cw.pick(w, "puddlepip", on) == "picked" and w.level == partners.START_LEVEL  # back to the starter


def test_a_mod_with_no_starter_still_opens_a_royale_and_anyone_can_ask_wins(cw):
    crowd = cw.Crowd()
    on = settings(cw, starters=True, royale=True)
    assert cw.heard(crowd, "twitch:9", "Mod", "!royale", 0.0, on, boss=True) == "open"
    assert cw.arena(0.0)["mode"] == "royale" and "twitch:9" not in crowd.walkers
    cw._WINS_ASKED.clear()
    assert cw.heard(crowd, "twitch:8", "Fern", "!wins", 1.0, on) == "wins"
    assert cw.heard(crowd, "twitch:8", "Fern", "!wins", 2.0, on) == "too soon"


def test_the_twitch_extension_sees_a_fighters_turn_and_can_pick_a_move(cw, arena):
    walker_arena, _bank = arena
    crowd = cw.Crowd()
    on = settings(cw, duels=True)
    for key, name in (("twitch:1", "Fern"), ("twitch:2", "Moss")):
        cw.heard(crowd, key, name, "hi", 0.0, on)
    assert walker_arena.fight_view(walker_arena.ARENA, "twitch:1", 1.0) is None
    cw.heard(crowd, "twitch:1", "Fern", "!duel @Moss", 1.0, on)
    cw.heard(crowd, "twitch:2", "Moss", "!accept", 2.0, on)
    cw.settle_arena(crowd, on, 2.1)
    view = walker_arena.fight_view(walker_arena.ARENA, "twitch:1", 4.0)
    assert view["you"]["name"] == "Fern" and view["foe"]["name"] == "Moss" and view["pick_s"] > 0
    assert len(view["moves"]) >= 1 and view["moves"][0]["number"] == 1 and view["picked"] == ""
    assert len(json.dumps(view)) < 1000
    move = view["moves"][0]["name"]
    assert walker_arena.extension_move(walker_arena.ARENA, "twitch:1", "old", move, 4.0) == "That fight is over."
    line = walker_arena.extension_move(walker_arena.ARENA, "twitch:1", view["fight"], move, 4.0)
    assert line == f"{move} it is!" and len(line) <= 60
    assert walker_arena.fight_view(walker_arena.ARENA, "twitch:1", 4.0)["picked"] == move
    assert "know" in walker_arena.extension_move(walker_arena.ARENA, "twitch:1", view["fight"], "Nope", 4.0)
    now, rnd = 4.0, random.Random(1)
    while walker_arena.fight_view(walker_arena.ARENA, "twitch:1", now)["pick_s"] > 0:  # the turn plays
        now += 0.1
        cw.settle_arena(crowd, on, now, rnd)
    view = walker_arena.fight_view(walker_arena.ARENA, "twitch:1", now)
    last = view["moves"][-1]["name"]
    assert walker_arena.extension_move(walker_arena.ARENA, "twitch:1", view["fight"], last, now) == f"{last} is next!"
    assert walker_arena.fight_view(walker_arena.ARENA, "twitch:1", now)["next"] == last
    while walker_arena.fight_view(walker_arena.ARENA, "twitch:1", now)["pick_s"] == 0:  # the next turn opens
        now += 0.1
        cw.settle_arena(crowd, on, now, rnd)
    view = walker_arena.fight_view(walker_arena.ARENA, "twitch:1", now)
    assert view["picked"] == last and view["next"] == ""  # used once, for that turn


def test_swap_changes_the_moves_a_fight_and_the_moves_line_use(cw):
    """(user 2026-12-25) "allow them to be able to swap moves if they have unlocked any": !swap, no walker needed."""
    from sprigcast import partners

    crowd, s = cw.Crowd(), settings(cw, starters=True)
    assert cw.heard(crowd, "twitch:1", "Fern", "!swap", 0.0, s, random.Random(1)) == "swap"
    assert "!starter" in cw.said[-1]
    partners.PARTNERS.give("twitch:1", "Fern", 2, False, 22)
    partners.PARTNERS.switch("twitch:1", "Fern", 2, False)
    assert cw.heard(crowd, "twitch:1", "Fern", "!swap 1 leaf swipe", 60.0, s, random.Random(1)) == "swap"
    assert cw.said[-1] == "Fern: Leaf Swipe is in for Quick Step!"
    cw.heard(crowd, "twitch:1", "Fern", "!moves", 120.0, s, random.Random(1))
    assert "1 Leaf Swipe" in cw.said[-1]
    said = len(cw.said)
    for i, move in enumerate(("scratch", "quick step", "leaf swipe")):  # swapping fast: one line, every swap counts
        cw.heard(crowd, "twitch:1", "Fern", f"!swap 1 {move}", 130.0 + i, s, random.Random(1))
    assert len(cw.said) == said + 1 and partners.moves_of("twitch:1", 2, 22)[0] == "Leaf Swipe"
    quiet = settings(cw, starters=True, chat_replies=False)
    before = len(cw.said)
    cw.heard(crowd, "twitch:1", "Fern", "!swap 1 scratch", 180.0, quiet, random.Random(1))
    assert len(cw.said) == before and partners.moves_of("twitch:1", 2, 22)[0] == "Scratch"


def test_team_chooses_who_fights_and_the_lead_walks(cw, monkeypatch):
    from sprigcast import partners

    monkeypatch.setattr(partners, "_TEAMED", {})
    crowd, s = cw.Crowd(), settings(cw, starters=True)
    partners.PARTNERS.choose_starter("twitch:1", "Fern", 1)
    partners.PARTNERS.give("twitch:1", "Fern", 7, False, 9)
    cw.heard(crowd, "twitch:1", "Fern", "hello", 0.0, s, random.Random(1))
    assert crowd.walkers["twitch:1"].num == 1
    assert cw.heard(crowd, "twitch:1", "Fern", "!team puddlepip, moplet", 60.0, s, random.Random(1)) == "team"
    assert cw.said[-1] == "Fern: Your team is ready. Puddlepip leads!"
    assert crowd.walkers["twitch:1"].num == 7
    assert cw.heard(crowd, "twitch:1", "Fern", "!team", 61.0, s, random.Random(1)) == "team"
    assert cw.said[-1].startswith("Fern's team: Puddlepip Lv 9, Moplet Lv 5. Puddlepip leads.")


def test_a_team_picks_from_the_field_journal(cw, monkeypatch):
    from sprigcast import partners

    monkeypatch.setattr(partners, "IN_JOURNAL", {"chat_walkers": cw.in_journal})
    monkeypatch.setattr(cw.JOURNALS, "keeper", lambda key: {"v": hex(1 << 48), "lv": {"48": 21}} if key == "twitch:1" else {})
    for key in ("twitch:1", "twitch:2"):
        partners.PARTNERS.choose_starter(key, "Fern", 1)
    assert partners.set_team("twitch:1", [(1, False), (48, False)]).startswith("Your team is ready")
    assert partners.team_of("twitch:1") == [(1, False, 5), (48, False, 21)]
    assert partners.set_team("twitch:1", [(48, True)]).startswith("You don't have")
    assert partners.set_team("twitch:2", [(48, False)]).startswith("You don't have")


def test_critters_links_the_guide_without_a_walker(cw, monkeypatch):
    from sprigcast import chat_bot, partners

    monkeypatch.setattr(partners, "_GUIDED", {})
    elsewhere = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=(): elsewhere.append((text, places)))
    crowd, s = cw.Crowd(), settings(cw, starters=True)
    assert cw.heard(crowd, "twitch:1", "Fern", "!critters Moplet", 0.0, s) == "critters"
    assert cw.said[-1].endswith("/critters/moplet") and not crowd.walkers
    cw.heard(crowd, "youtube:2", "Moss", "!critters", 0.0, s)
    assert elsewhere[-1][1] == ("youtube",) and len(cw.said) == 1
    monkeypatch.setattr(cw, "_chat_live", lambda: False)
    cw.heard(crowd, "twitch:3", "Pal", "!critters", 0.0, s)
    assert len(cw.said) == 1  # off air: nothing in chat


def test_a_weak_pc_starts_with_fewer_walkers_at_15_pictures_a_second(cw, monkeypatch):
    assert cw.ChatWalkersSource.defaults["most_walkers"] == 25 and cw.frame_rate(True) == 30 and cw.frame_rate(False) == 20
    from sprigcast.app import lowend

    monkeypatch.setattr(lowend, "weak_now", lambda: ["4 CPU threads"])
    assert cw.weak_pc()
    monkeypatch.setattr(cw, "WEAK", [True])
    assert cw.frame_rate(True) == cw.frame_rate(False) == cw.WEAK_FPS == 15
    crowd, rnd = cw.Crowd(), random.Random(1)
    for i in range(14):
        crowd.come(f"t:{i}", f"V{i}", float(i), {"starters": False}, rnd)  # (no Most Walkers saved: a weak PC's own default)
    assert len(crowd.walkers) == cw.WEAK_MOST == 10
    for i in range(14, 20):
        crowd.come(f"t:{i}", f"V{i}", float(i), {"starters": False, "most_walkers": 25}, rnd)  # the streamer raised it
    assert len(crowd.walkers) == 16


def test_the_starter_line_is_left_to_the_chat_bots_welcome(cw):
    """(user 2026-12-25) "send them a message along with there welcome message to pick a starter critter": one of the
    two says it, once."""
    from sprigcast import partners

    cw._ASKED_STARTER.clear()
    cw._ASK_SOON.clear()
    crowd, on = cw.Crowd(), settings(cw, starters=True)
    partners.takes_starters("chat_walkers")
    cw.heard(crowd, "twitch:1", "Fern", "hello", 0.0, on)
    assert "!starter Moplet, !starter Cinderpup or !starter Puddlepip" in partners.invite("twitch:1", "hello")
    cw.say_asks(on, 60.0)
    assert not cw.said  # the welcome told them
    cw.heard(crowd, "twitch:2", "Moss", "hello", 60.0, on)
    cw.heard(crowd, "twitch:2", "Moss", "!starter moplet", 61.0, on)
    said = len(cw.said)
    cw.say_asks(on, 120.0)
    assert len(cw.said) == said  # picked meanwhile
    cw.heard(crowd, "twitch:3", "Pal", "!join", 120.0, on)
    cw.say_asks(on, 180.0)
    assert len(cw.said) == said + 1 and partners.invite("twitch:3", "hi") == ""  # Chat Walkers told them


def test_a_vertical_canvas_draws_bigger_walkers(cw):
    """(user 2026-12-25, test build 4: "on vertical it seem the overlays are sized too small now") the vertical twin's
    walkers grow as the vertical canvas's cards do (scene.PORTRAIT_GROW): the drawing is scaled, so both canvases
    share one set of critter strips (their side stays the streamer's Critter Size)."""
    from sprigcast.core.scene import PORTRAIT_GROW

    assert cw.tall_grow(cw.TALL_W, cw.TALL_H) == PORTRAIT_GROW and cw.tall_grow(cw.W, cw.H) == 1.0
    sides = set()
    real = cw._strip
    cw._strip = lambda num, glimmer, side, *rest: (sides.add(side), real(num, glimmer, side, *rest))[1]
    try:
        cw.ChatWalkersSource.canvas_sample({"follows": "cwl"})
        cw.ChatWalkersSource.canvas_sample({})
    finally:
        cw._strip = real
    assert sides == {cw.SPRITE}

    def tallest(picture):
        rows = [y for y in range(picture.height()) if any(picture.pixelColor(x, y).alpha()
                                                          for x in range(0, picture.width(), 4))]
        return rows[-1] - rows[0]

    wide = cw.ChatWalkersSource.canvas_sample({})
    tall = cw.ChatWalkersSource.canvas_sample({"follows": "cwl"})
    assert tallest(tall) > tallest(wide) * 1.15


def test_a_partner_fights_as_it_is_and_what_the_fight_cost_stays_on_it():
    """(user 2026-12-26: "damage heals over time not full health, and effect carries over to other areas") A fight
    starts from the partner's record in critter_items and leaves its cost there; a hurt one still joins, at the
    floor; one out of uses fights with a Tackle that never runs out."""
    from sprigcast import critter_battle, critter_items, walker_battle

    bout = _fought(3)
    winner_spent = {k: dict(f["spent"]) for k, f in bout["fighters"].items()}
    walker_battle.settle(bout, now=1000.0)
    loser, winner = bout["loser"], "b" if bout["loser"] == "a" else "a"
    lost, won = critter_items.of(loser, 1), critter_items.of(winner, 1)
    assert critter_items.health(lost, now=1000.0) == 0.0  # knocked out: it heals from nothing, with time
    assert 0 < critter_items.health(lost, now=1000.0 + critter_items.HEAL_FULL_S / 2) < 1
    share = bout["fighters"][winner]["hp"] / bout["fighters"][winner]["most"]
    assert critter_items.health(won, now=1000.0) == pytest.approx(share, abs=0.01)
    spent = winner_spent[winner]
    assert bout["fighters"][winner]["spent"] == {}  # (settled: a survivor carries on from its record)
    move = max(spent, key=spent.get)
    full = critter_items.uses_of(critter_battle.moves()[move])
    assert critter_items.moves_left(won, move, full, now=1000.0) == full - spent[move]
    walker_battle.settle(bout, now=1000.0)  # (once)
    assert critter_items.moves_left(won, move, full, now=1000.0) == full - spent[move]

    again = walker_battle.fighter(loser, 12, now=1000.0)  # next fight: still in, at the floor
    assert again["hp"] == round(again["most"] * walker_battle.FLOOR_SHARE)
    walker_battle.CRITTER_OF[0] = {"a": (1, 12), "b": (1, 12)}.get
    tired = walker_battle.fighter("a", 12, now=1000.0)
    tired["left"] = {m: 0 for m in tired["moves"]}
    bout = {"fighters": {"a": tired, "b": walker_battle.fighter("b", 12)}, "picks": {"a": tired["moves"][0]}}
    assert walker_battle._choose(bout, "a", "b", False) == walker_battle.STRUGGLE  # (and its pick is refused)


def test_a_strong_strike_can_leave_an_effect_that_harms_and_is_shaken_off():
    """(user 2026-12-26 status effects) An effect lands on a hit, does its harm each turn without ever knocking out,
    and is shaken off in time; it's kept on the record after the fight. Fighters pick by plan(): the same fight
    played twice picks the same moves."""
    from sprigcast import critter_items, walker_battle

    landed = shaken = 0
    for seed in range(60):
        bout = _fought(seed, a=(4, 30), b=(1, 30))
        statuses = [blow for blow in bout["blows"] if blow[2] == "status"]
        landed += any(blow[5].endswith("!") and blow[4] == 0 and blow[5] not in walker_battle.OVER.values()
                      for blow in statuses)
        shaken += any(blow[5] in walker_battle.OVER.values() for blow in statuses)
        for at, who, _how, _name, lose, _word, *_ in statuses:
            if lose:
                assert walker_battle.hp_at(bout, who, at)[0] >= 1
    assert landed and shaken
    first, second = _fought(7, a=(4, 30), b=(1, 30)), _fought(7, a=(4, 30), b=(1, 30))
    assert first["fighters"]["a"]["used"] == second["fighters"]["a"]["used"]
    bout = next(b for b in (_fought(s, a=(4, 30), b=(1, 30)) for s in range(60))
                if any(f["effect"] for f in b["fighters"].values()))
    walker_battle.settle(bout, now=50.0)
    key = next(k for k, f in bout["fighters"].items() if f["effect"])
    assert critter_items.effect(critter_items.of(key, bout["fighters"][key]["num"])) == bout["fighters"][key]["effect"]


def test_a_name_at_the_edge_stays_whole_on_screen(cw):
    """(Alder, 24/7 test 12-26) a walker resting at the right edge had the end of "Moss (house)" cut off."""
    on = settings(cw)
    walkers = [cw.Walker("house:0", "Moss (house)", 1, False, x=1918.0, heading=1.0, seen=0.0, state="idle"),
               cw.Walker("house:1", "Fern (house)", 1, False, x=2.0, heading=-1.0, seen=0.0, state="idle")]
    d = cw.draw_walkers(walkers, on, 1.0, 1920, 1080)
    names = [item for item in d.items() if item[0].startswith("walker-name:")]
    assert len(names) == 2
    for _key, _image, x, _y, w, *_ in names:
        assert x >= 0 and x + w <= 1920


def test_the_preview_paints_again_until_every_critter_is_in(monkeypatch):
    """(Lichen, 0.7-6 on Ubuntu: the Preview showed five names and only Moplet) a sample drawn while the critters'
    moves are still being painted says so, and the pop-up's Preview doesn't keep that picture."""
    from sprigcast import critter_rig
    from sprigcast.app import source_preview
    from sprigcast.core import drawn
    from sprigcast.store import chat_walkers

    cls = chat_walkers.ChatWalkersSource
    monkeypatch.setattr(drawn, "wanted", lambda: True)
    painted = [False]
    real = critter_rig.strip
    monkeypatch.setattr(critter_rig, "ready", lambda *a, **k: real(*a, **k) if painted[0] else None)
    grab = source_preview.SampleGrab(cls)
    grab.show(dict(cls.defaults))
    grab("x", lambda _p: None, False, 0)
    assert cls.sample_waiting() and grab._key is None  # not kept: painted again on the next look
    painted[0] = True
    grab("x", lambda _p: None, False, 0)
    assert not cls.sample_waiting() and grab._key is not None


def test_who_walks_keeps_what_an_old_leaf_did_and_house_walkers_walk_only_when_picked(cw):
    # (user 2026-12-30) 1. house walkers walk with the viewers, 2. only viewers active in chat, 3. everyone in chat
    assert cw.who_walks({"house_walkers": 3}) == "house" and cw.who_walks({}) == "chat"
    assert cw.who_walks({"house_walkers": 3, "who_walks": "everyone"}) == "everyone"
    opened = cw.ChatWalkersSource.settings_opened({"house_walkers": 2})
    assert opened["who_walks"] == "house"  # opening and saving an old leaf changes nothing
    assert cw.ChatWalkersSource.settings_opened({"who_walks": "chat", "house_walkers": 2})["who_walks"] == "chat"
    assert cw.ChatWalkersSource.fills["who_walks"]["house"] == {"house_walkers": 3}
    assert cw.ChatWalkersSource.shows_when["house_walkers"] == ("who_walks", ("house",))


def test_everyone_in_chat_walks_lurkers_until_they_leave_and_chatters_come_first(cw, monkeypatch):
    from sprigcast import walker_lurkers

    walker_lurkers.reset()
    asked = []
    monkeypatch.setattr(walker_lurkers, "want", lambda now=None: asked.append(now))
    crowd = cw.Crowd()
    rnd = random.Random(3)
    on = settings(cw, who_walks="everyone", most_walkers=3, idle_minutes=10)
    walker_lurkers.put({"twitch:1": "Fern", "twitch:2": "Moss", "twitch:9": "Nightbot"}, now=0.0)
    assert crowd.keep_lurkers(on, 0.0, live=False) == "off" and not crowd.walkers  # only while live
    assert crowd.keep_lurkers(on, 0.0, live=True, rnd=rnd) == "kept" and asked
    assert set(crowd.walkers) == {"twitch:1", "twitch:2"}  # a chat bot never walks
    walker_lurkers.put({"twitch:1": "Fern", "twitch:2": "Moss"}, now=3000.0)
    crowd.keep_lurkers(on, 3000.0, live=True, rnd=rnd)
    crowd.tidy(on, 3000.0)
    assert set(crowd.walkers) == {"twitch:1", "twitch:2"}  # quiet for 50 minutes, still in chat: still walking
    walker_lurkers.put({"twitch:1": "Fern"}, now=3060.0)
    crowd.keep_lurkers(on, 3060.0, live=True, rnd=rnd)
    crowd.tidy(on, 3060.0)
    assert set(crowd.walkers) == {"twitch:1"}  # Moss left the chat
    cw.heard(crowd, "youtube:a", "Ash", "hi", 3061.0, on, rnd)
    cw.heard(crowd, "kick:b", "Birch", "hi", 3061.0, on, rnd)
    walker_lurkers.put({"twitch:1": "Fern", "twitch:5": "Wren"}, now=3062.0)
    crowd.keep_lurkers(on, 3062.0, live=True, rnd=rnd)
    assert "twitch:5" not in crowd.walkers  # the hill is full: a lurker only takes a free spot
    cw.heard(crowd, "youtube:c", "Cedar", "hi", 3063.0, on, rnd)
    assert "youtube:c" in crowd.walkers and len(crowd.walkers) == 3  # a chatter still gets in
    walker_lurkers.reset()
    assert crowd.keep_lurkers(on, 3064.0, live=True, rnd=rnd) == "no list"  # Twitch quiet: nobody sent away
    assert crowd.keep_lurkers(settings(cw, who_walks="chat"), 3064.0, live=True) == "off" and not crowd.lurking


def test_lurkers_with_no_starter_wait_quietly_and_twitch_off_keeps_them_out(cw, monkeypatch):
    from sprigcast import walker_lurkers

    monkeypatch.setattr(walker_lurkers, "want", lambda now=None: None)
    walker_lurkers.put({"twitch:7": "Sorrel"}, now=0.0)
    crowd = cw.Crowd()
    on = settings(cw, who_walks="everyone", starters=True)
    crowd.keep_lurkers(on, 0.0, live=True)
    assert not crowd.walkers and not cw.said  # no partner yet: no walker, and no "pick a starter" to a lurker
    off = settings(cw, who_walks="everyone", play_twitch=False)
    assert crowd.keep_lurkers(off, 0.0, live=True) == "off" and not crowd.walkers
    walker_lurkers.reset()


def test_the_chatter_list_is_asked_once_a_minute_and_leaves_you_out(monkeypatch):
    from sprigcast import walker_lurkers
    from sprigcast.output import twitch_auth

    walker_lurkers.reset()
    paths = []

    def helix_get(path_for, scope=None):
        assert scope == twitch_auth.CHATTERS_SCOPE and scope in twitch_auth.SCOPES.split()
        paths.append(path_for("42"))
        return {"data": [{"user_id": "42", "user_name": "Me"}, {"user_id": "7", "user_name": "Sorrel"}]}

    monkeypatch.setattr(twitch_auth, "helix_get", helix_get)
    started = []
    monkeypatch.setattr(walker_lurkers.threading, "Thread",
                        lambda target, **_: SimpleNamespace(start=lambda: started.append(target())))
    walker_lurkers.want(100.0)
    walker_lurkers.want(130.0)  # not due yet
    assert len(paths) == 1 and "broadcaster_id=42&moderator_id=42" in paths[0]
    assert walker_lurkers.chatters(130.0) == {"twitch:7": "Sorrel"}
    assert walker_lurkers.chatters(100.0 + walker_lurkers.STALE_S + 1) is None  # too old to say who left
    walker_lurkers.want(161.0)
    assert len(paths) == 2

    def refused(path_for, scope=None):
        raise twitch_auth.MissingScope("Connect Twitch again once to allow this.")

    monkeypatch.setattr(twitch_auth, "helix_get", refused)
    walker_lurkers.want(300.0)
    assert walker_lurkers.chatters(300.0) is None and "Connect Twitch again" in walker_lurkers.why_not()
    assert walker_lurkers.needs_sign_in()
    walker_lurkers.reset()


def test_an_old_leaf_opens_on_its_own_who_walks_and_picking_house_walkers_fills_the_hill():
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import chat_walkers

    cls = chat_walkers.ChatWalkersSource
    old = {k: v for k, v in cls.defaults.items() if k != "who_walks"} | {"house_walkers": 4}
    dialog = SettingsDialog("Chat Walkers", dict(cls.defaults), old, None, cls=cls)
    assert dialog.values()["who_walks"] == "house" and dialog.values()["house_walkers"] == 4
    fresh = SettingsDialog("Chat Walkers", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    assert fresh.values()["who_walks"] == "chat"
    box = fresh.fields["who_walks"]
    box.setCurrentIndex(box.findData("house"))
    assert fresh.values()["house_walkers"] == 3  # picking House Walkers puts three on the hill


def test_everyone_in_chat_says_twitch_only_and_why_lurkers_are_missing(cw, monkeypatch):
    # (user 2026-12-30 03:33Z "make sure it is specified")
    from sprigcast import walker_lurkers
    from sprigcast.app import names

    assert "Twitch Only" in cw.ChatWalkersSource.pick_cards["who_walks"]["everyone"][1]
    on = settings(cw, who_walks="everyone")
    walker_lurkers.reset()
    assert cw.lurk_status(on, True) == ""
    monkeypatch.setitem(walker_lurkers._STATE, "why", "Twitch didn't answer.")
    assert cw.lurk_status(on, True) == ""  # Twitch quiet: the plain status
    monkeypatch.setitem(walker_lurkers._STATE, "sign_in", True)
    assert cw.lurk_status(on, True) == cw.LURK_SIGN_IN
    assert cw.lurk_status(on, False) == "" and cw.lurk_status(settings(cw, who_walks="chat"), True) == ""
    trouble = getattr(names, "PLUGIN_TROUBLE", ())
    assert not any(word in cw.LURK_SIGN_IN.lower() for word in trouble)  # (Poppy) a calm note, not "something's wrong"
    walker_lurkers.reset()


def test_a_faulty_settings_opened_hook_still_opens_the_saved_settings():
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import chat_walkers

    class Broken(chat_walkers.ChatWalkersSource):
        @classmethod
        def settings_opened(cls, settings):
            raise RuntimeError("broken")

    class Nothing(chat_walkers.ChatWalkersSource):
        @classmethod
        def settings_opened(cls, settings):
            return None

    saved = dict(chat_walkers.ChatWalkersSource.defaults, most_walkers=7)
    for cls in (Broken, Nothing):
        assert SettingsDialog("Chat Walkers", dict(cls.defaults), saved, None, cls=cls).values()["most_walkers"] == 7


def test_a_tiktok_gift_makes_the_givers_walker_cheer(cw, monkeypatch):
    """(user 2026-12-30, Rosemary) TikTok Gift Cheers: off until switched on; a gift joins the giver like chat would,
    a hill full of viewers cheers for them instead, and a fighter cheers once the fight is over."""
    from sprigcast.events import StreamEvent

    monkeypatch.setattr(cw, "GIFTS_ON", True)
    monkeypatch.setattr(cw, "_GIFTS", [])
    monkeypatch.setattr(cw, "_GIFTS_SEEN", set())
    rose = dict(kind="cheer", platform="tiktok", user="Bramblefoxlongname", user_id="777", amount=1, reward="Rose")
    cw._heard(StreamEvent(**rose, id="a1"))
    cw._heard(StreamEvent(**rose, id="a1"))  # heard twice: once
    cw._heard(StreamEvent(kind="cheer", platform="twitch", user="bitsy", amount=100, id="b"))  # Bits aren't gifts
    assert [g[:2] for g in cw._GIFTS] == [("tiktok:777", "Bramblefoxlongname")]
    crowd = cw.Crowd()
    off = settings(cw)
    cw.read_gifts(crowd, off, cw._GIFTS[0][2], True)
    assert not crowd.walkers and not cw._GIFTS  # the switch is off: nothing walks
    on = settings(cw, tiktok_cheer=True)
    assert cw.gift_cheer(crowd, "tiktok:777", "Bramblefoxlongname", 10.0, on) == "cheer"
    assert crowd.walkers["tiktok:777"].state == "cheer"
    assert cw.gift_cheer(crowd, "tiktok:9", "nightbot", 10.0, on) == "hidden"  # Hide Chat Bots
    assert cw.gift_cheer(crowd, "tiktok:8", "someone", 10.0, {**on, "play_tiktok": False}) == "off"
    full = {**on, "most_walkers": 1}
    assert cw.gift_cheer(crowd, "tiktok:5", "late", 20.0, full) == "the hill cheers"
    assert list(crowd.walkers) == ["tiktok:777"] and crowd.walkers["tiktok:777"].started == 20.0
    arena = cw.walker_arena.ARENA
    monkeypatch.setattr(arena, "busy", lambda: True)
    monkeypatch.setattr(arena, "names", {"tiktok:777": "Bramblefoxlongname"})
    crowd.walkers["tiktok:777"].state = "idle"
    assert cw.gift_cheer(crowd, "tiktok:777", "Bramblefoxlongname", 30.0, on) == "after the fight"
    cw.read_gifts(crowd, on, 31.0, True)
    assert crowd.walkers["tiktok:777"].state == "idle"  # still fighting
    monkeypatch.setattr(arena, "busy", lambda: False)
    cw.read_gifts(crowd, on, 40.0, True)
    assert crowd.walkers["tiktok:777"].state == "cheer" and not crowd.after_fight
    monkeypatch.setattr(cw, "_GIFTS", [("tiktok:6", "slowpoke", 50.0)])
    cw.read_gifts(crowd, on, 61.0, True)  # heard 11 s ago, while no leaf drew: it cheers for no one
    assert "tiktok:6" not in crowd.walkers and not cw._GIFTS


def test_a_reinstalled_walkers_plugin_hears_a_gift_once(cw, tmp_path, monkeypatch):
    """(Rosemary) installed again, the plugin's listener replaces the old one: one gift, one cheer."""
    from sprigcast.events import EVENTS, StreamEvent

    plugin = next(p for p in plugin_store.catalog() if p.id == "chat_walkers")
    assert plugin_store.install(tmp_path / "again", plugin) is None
    again = sys.modules["sprigcast_plugin_chat_walkers"]
    monkeypatch.setattr(again, "GIFTS_ON", True)
    monkeypatch.setattr(again, "_GIFTS", [])
    ours = [f for f in EVENTS._listeners if getattr(f, "__module__", "") == "sprigcast_plugin_chat_walkers"]
    assert ours == [again._heard]
    for fn in ours:
        fn(StreamEvent(kind="cheer", platform="tiktok", user="giver", amount=1, reward="Rose"))
    assert len(again._GIFTS) == 1


def test_tiktok_gift_cheers_shows_only_while_tikfinity_is_on(cw, monkeypatch):
    from sprigcast.chat import tikfinity

    source = cw.ChatWalkersSource
    assert source.defaults["tiktok_cheer"] is False and source.labels["tiktok_cheer"] == "TikTok Gift Cheers"
    monkeypatch.setattr(cw, "GIFTS_ON", True)
    monkeypatch.setattr(tikfinity, "enabled", lambda: True)
    assert source.unshown == ("extension_code",)
    monkeypatch.setattr(tikfinity, "enabled", lambda: False)
    assert "tiktok_cheer" in source.unshown and "extension_code" in source.unshown
    monkeypatch.setattr(cw, "GIFTS_ON", False)
    monkeypatch.setattr(tikfinity, "enabled", lambda: True)
    assert "tiktok_cheer" in source.unshown


def test_a_new_leaf_reads_the_critters_on_a_worker_once(cw, monkeypatch):
    # (Oak, Mike's build 11 log: the first frame took 1,390 ms reading them on the canvas's thread)
    started = []
    monkeypatch.setattr(cw, "_WARM", [])
    import threading

    monkeypatch.setattr(threading, "Thread", lambda target, **kw: SimpleNamespace(start=lambda: started.append(kw)))
    cw.warm_critters()
    cw.warm_critters()
    assert [kw["name"] for kw in started] == ["walker-warm"]
    assert cw.find("1") is cw.find("#1") is cw.find("moplet") is cw.find("Moplet")


def test_a_strip_painted_while_the_films_arrive_is_not_kept(monkeypatch):
    # (Alder, 24/7 stream build 13: Frostlet stayed the old flat drawing one way round after the download)
    from sprigcast import critter_rig

    paint = critter_rig._painted

    def slow(*args):
        made = paint(*args)
        critter_rig._here("critters")  # the download ends while it's painting
        return made

    monkeypatch.setattr(critter_rig, "_painted", slow)
    monkeypatch.setattr(critter_rig, "_modelled", lambda *a: None)
    key = ("frostlet", False, 71, True, "sleep")  # (a size nothing else asks for: no other thread paints it)
    critter_rig._STRIPS.pop(key, None)
    turn = critter_rig._ART_TURN[0]
    made = critter_rig.strip(*key)
    assert made is not None and critter_rig._ART_TURN[0] > turn  # drawn this once
    assert critter_rig._STRIPS.get(key) is not made  # not kept: painted again next time (another thread may have)


def test_house_walkers_walk_on_before_resting_on_top_of_another(cw):
    # (Alder, 24/7 stream: the tomato was hidden behind the seal, six house walkers in three piles)
    rnd = random.Random(4)
    a = cw.Walker(f"{cw.HOUSE}0", "Puddle (house)", 1, False, x=500.0, heading=1.0, seen=0.0, state="walk", until=1.0)
    b = cw.Walker(f"{cw.HOUSE}1", "Pebble (house)", 2, False, x=520.0, heading=-1.0, seen=0.0, state="sleep", until=99.0)
    cw.step(a, 2.0, 0.0, cw.W, rnd, others=[a, b])
    assert a.state == "walk" and a.until > 2.0  # a few more steps first
    a.x = 900.0
    cw.step(a, a.until + 0.01, 0.0, cw.W, rnd, others=[a, b])
    assert a.state in ("idle", "sleep")  # room here: it rests
    full = [cw.Walker(f"{cw.HOUSE}{i}", "x", 1, False, x=60.0 * i, heading=1.0, seen=0.0, half=40.0) for i in range(20)]
    assert not cw.crowded(full[3], full)  # a hill with no gap left: they rest where they are


def test_a_wide_critter_turns_and_rests_wholly_on_the_canvas(cw):
    # (Alder: a lying seal's face went off the edge; walkers turned at SPRITE / 2 whatever their width)
    w = cw.Walker("twitch:1", "Fern", 1, False, x=cw.W - 50.0, heading=1.0, seen=0.0, state="walk", until=99.0,
                  half=90.0)
    cw.step(w, 1.0, 0.1, cw.W)
    assert w.x == cw.W - 90.0 and w.heading == -1.0
    from sprigcast import critter_rig

    made = critter_rig.strip("frostlet", False, 72, True, "sleep")
    assert cw._reach(made) >= made.half
    w.x, w.state, w.drawn_half = 10.0, "sleep", 0.0
    d = cw.draw_walkers([w], settings(cw), 1.0, cw.W, cw.H)
    assert w.drawn_half > 0 and w.half > 0
    d = cw.draw_walkers([w], settings(cw), 1.0, cw.W, cw.H)
    xs = [x for key, _image, x, *_ in d.items() if key.startswith("critter")]
    assert xs and min(xs) >= -0.5  # the whole critter on the picture


def test_chat_lines_go_out_off_the_canvas_thread_in_order(monkeypatch):
    # (Maple, 24/7 Mac build 14: community.say read the password store on the canvas's thread, 40-120 ms a line)
    import threading
    import time

    from sprigcast import walker_chat

    monkeypatch.setattr(walker_chat, "INLINE", [False])
    got, here = [], threading.get_ident()
    for i in range(5):
        walker_chat.send(lambda n: got.append((n, threading.get_ident())), i)
    for _ in range(200):
        if len(got) == 5:
            break
        time.sleep(0.01)
    assert [n for n, _ in got] == [0, 1, 2, 3, 4] and all(t != here for _, t in got)


def test_a_chat_bubble_is_as_dark_as_its_card_color(caplog):
    """(Petal 12-31) Qt reads "#151c19e0" see-through first, so bubbles came out about 8% blue."""
    from sprigcast.store import chat_walkers

    with caplog.at_level("INFO", logger=chat_walkers.__name__):
        image = chat_walkers._Pictures().label("Hello there", 20, True, ("#f2f7f3", "#151c19e0"))
    at = image.pixelColor(image.width() // 2, 2)
    assert at.alpha() == pytest.approx(0xE0, abs=2)
    assert (at.red(), at.green(), at.blue()) == pytest.approx((0x15, 0x1C, 0x19), abs=2)
    assert "bubbles in #151c19, 88% solid" in caplog.text


def test_frames_are_placed_on_the_canvas_row_and_drawn_at_an_even_share(monkeypatch):
    # (Maple, 24/7 Mac build 16: placed by the moment asked, and 20 a second on a 30 fps canvas, steps came uneven)
    import random

    from sprigcast.store import chat_walkers as cw

    monkeypatch.setattr(cw, "WEAK", [False])
    clock, rnd = cw.FrameClock(), random.Random(3)
    times = [clock.at(50.0 + i / 30 + rnd.uniform(-0.006, 0.006), 30) for i in range(300)]
    steps = [b - a for a, b in zip(times, times[1:])]
    assert all(abs(d - 1 / 30) < 1e-9 for d in steps[1:])
    late = [clock.at(60.0 + i / 30 + 0.012, 30) for i in range(400)]  # a canvas whose frames all come late
    assert abs(late[-1] - late[-2] - 1 / 30) < 1e-9
    assert [cw.frames_apart(m, f) for m, f in ((False, 30), (True, 30), (False, 60), (True, 60), (False, 25))] == [
        2, 1, 3, 2, 2]


def test_the_test_menu_has_every_place_walkers_come_from():
    # (Dew, overnight check E16: TikTok chat walks in through TikFinity, but the Test menu had no TikTok)
    from sprigcast.store import chat_walkers as cw

    places = [p for _sid, _label, p in cw.ChatWalkersSource.simulations({})]
    assert places == ["twitch", "youtube", "kick", "tiktok"] and set(places) <= set(cw.PLUGIN["platforms"])
