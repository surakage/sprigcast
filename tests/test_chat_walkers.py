"""Chat Walkers store plugin (user 2026-12-05): chatters walk the bottom of the stream as Village Critters."""

import random

import numpy as np
import sys
from types import SimpleNamespace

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
    plugin = next(p for p in plugin_store.catalog() if p.id == "chat_walkers")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_chat_walkers"]
    module.PICKS = module.Picks(tmp_path / "walkers.json")
    module.JOURNALS = module.Journals(tmp_path / "critter-catch.json")
    said = []
    monkeypatch.setattr(community, "say", said.append)
    module.said = said
    FEED.clear()
    yield module
    FEED.clear()
    plugin_hooks.output_changed("stream", None)
    plugin_store.remove(tmp_path / "plugins", "chat_walkers")
    assert "chat_walkers" not in known_kinds()


def settings(cw, **more):
    return {**cw.ChatWalkersSource.defaults, **more}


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
    assert w.state == "jump" and cw.pose(w, 0.4)[0] > 0
    cw.step(w, 1.0, 0.1, 1920)
    assert w.state in ("walk", "idle")
    assert cw.heard(crowd, "kick:5", "Moss", "!walker Moplet", 1.0, s) == "not caught"
    community.save_json(cw.JOURNALS.path, {"keepers": {"kick:5": {"v": format(1 << 1, "x"), "g": ""}}})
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

    def points_of(self, key):
        return self.points.get(key, 0)

    def add_points(self, key, amount, name=""):
        self.points[key] = max(0, self.points.get(key, 0) + amount)
        return self.points[key]


@pytest.fixture
def arena(monkeypatch):
    from sprigcast import walker_arena

    walker_arena.ARENA = walker_arena.Arena()
    bank = _Bank()
    monkeypatch.setattr(walker_arena, "_bank", lambda: bank)
    monkeypatch.setattr(walker_arena, "_points_word", lambda: "Leaves")
    yield walker_arena, bank
    walker_arena.ARENA = walker_arena.Arena()


def test_duels_are_off_unless_turned_on_and_need_an_accept(cw, arena):
    """User 2026-12-08 (mockup 173): !duel @name 50, !accept, they bump, the winner takes the stake."""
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
    cw.settle_arena(crowd, on, 102.0 + walker_arena.FIGHT_S, random.Random(3))
    state = cw.arena(105.0)
    winner, loser = state["winner"], state["out"][0]
    assert state["phase"] == "done" and {winner, loser} == {"twitch:1", "twitch:2"}
    assert bank.points == {"twitch:1": 40 + (20 if winner == "twitch:1" else -20),
                           "twitch:2": 30 + (20 if winner == "twitch:2" else -20)}
    assert {c["key"]: c["amount"] for c in state["changes"]} == {winner: 20, loser: -20}
    assert "wins the duel" in cw.said[-1] and "takes 20 Leaves" in cw.said[-1]
    assert crowd.walkers[winner].state == "jump" and crowd.walkers[loser].state == "sleep"
    cw.settle_arena(crowd, on, 120.0)
    assert cw.arena(120.0)["mode"] == ""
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
    assert bank.points[state["winner"]] == 100 + 30 and all(bank.points[k] == 90 for k in state["out"])
    assert "last walker standing" in cw.said[-1] and "30 Leaves" in cw.said[-1]


def test_too_few_for_a_royale(cw, arena):
    walker_arena, _bank = arena
    crowd = cw.Crowd()
    on = settings(cw, royale=True)
    cw.heard(crowd, "twitch:1", "Fern", "!royale", 0.0, on, boss=True)
    cw.heard(crowd, "twitch:1", "Fern", "!join", 1.0, on)
    cw.settle_arena(crowd, on, 61.0)
    assert "Not enough walkers" in cw.said[-1] and cw.arena(61.0)["mode"] == ""


def test_walkers_come_from_chat_only_while_live_and_are_drawn(cw, monkeypatch):
    monkeypatch.setattr(drawn, "wanted", lambda: True)
    source = create_source("chat_walkers", "w", {})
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
    assert isinstance(frame, drawn.Drawn) and len(frame.items()) == 3  # critter, name, bubble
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
        assert "paste its code" in walkers._off_air_words() and walkers._off_air_words().startswith("Waiting")
        extension_link.LINK.status = "connected"
        assert "paired" in walkers._off_air_words()
    finally:
        extension_link.LINK.status = was


def test_extension_card_status_says_connected_or_what_the_link_says(monkeypatch):
    from sprigcast import extension_link
    from sprigcast.store import chat_walkers

    assert chat_walkers.ChatWalkersSource.card_status["Twitch Extension"] is chat_walkers.extension_card_status
    monkeypatch.setattr(extension_link.LINK, "status", "connected")
    assert chat_walkers.extension_card_status() == (True, "")
    monkeypatch.setattr(extension_link.LINK, "status", "connected, but the helper answered 500")
    assert chat_walkers.extension_card_status() == (True, "Connected, but the helper answered 500")
    monkeypatch.setattr(extension_link.LINK, "status", "not connected: get a code from the extension's setup page")
    linked, words = chat_walkers.extension_card_status()
    assert not linked and words.startswith("Not connected")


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
    assert chat_walkers.extension_card_status() == (True, "")
    assert "paired" in chat_walkers._off_air_words()


def test_the_settings_window_shows_the_extension_card_with_connect_and_status(monkeypatch):
    """Dew, build 51: Chat Walkers' window had only the code box (its colours sent it to a Style tab layout that
    drops cards). Cards win: the Twitch Extension card has Connect, Disconnect and a status line."""
    from PySide6.QtWidgets import QApplication, QPushButton

    QApplication.instance() or QApplication([])
    from sprigcast import extension_link
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import chat_walkers

    monkeypatch.setattr(extension_link, "LINK", extension_link.Link())
    cls = chat_walkers.ChatWalkersSource
    dialog = SettingsDialog("Chat Walkers", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    assert "Twitch Extension" in dialog.card_frames
    frame = dialog.card_frames["Twitch Extension"][0]
    words = {b.text() for b in frame.findChildren(QPushButton)}
    assert {"Connect", "Disconnect"} <= words
    assert "Twitch Extension" in dialog.status_lines and "text_color" in dialog.fields


def test_bots_and_listed_accounts_never_walk_and_long_lines_walk_quietly(cw):
    """(user 2026-12-08, walkers mockup) Hide These Accounts and Bubble Limit."""
    _random = random
    cw._OWN_BOT.update(names=frozenset({"slothbot", "sprigkick"}), at=0.0)
    crowd = cw.Crowd()
    s = {**cw.ChatWalkersSource.defaults, "hidden_accounts": "Pal, @Bramble"}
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
    """(user 2026-12-08, mockup 173) the pair faces off and lunges, the loser goes gray, points float up."""
    from sprigcast import walker_arena

    monkeypatch.setattr(cw, "crown_holder", lambda now=None: "")
    monkeypatch.setattr(drawn, "wanted", lambda: False)
    s = settings(cw)
    crowd = cw.Crowd()
    rnd = random.Random(2)
    a, b = crowd.come("twitch:1", "Fern", 0.0, s, rnd), crowd.come("twitch:2", "Hoot", 0.0, s, rnd)
    a.x, b.x = 300.0, 1500.0
    fight = {"mode": "duel", "phase": "fight", "fighters": ["twitch:1", "twitch:2"], "out": [],
             "pairs": [["twitch:1", "twitch:2"]], "names": {"twitch:1": "Fern", "twitch:2": "Hoot"}, "winner": "",
             "round": 1, "pot": 0, "stake": 50, "left_s": 1.0, "phase_s": 1.5, "changes": []}
    assert cw.face_off(crowd, fight, s) == {"twitch:1", "twitch:2"}
    assert a.x < b.x and b.x - a.x < 400  # they meet in the middle, facing each other
    plain = cw.paint_walkers(list(crowd.walkers.values()), s, 10.0, 1920, 1080)
    drawn_fight = cw.paint_walkers(list(crowd.walkers.values()), s, 10.0, 1920, 1080, 1.0, fight)
    assert not np.array_equal(plain, drawn_fight)  # the banner and the spark
    done = {**fight, "phase": "done", "out": ["twitch:2"], "pairs": [], "winner": "twitch:1",
            "changes": [{"key": "twitch:1", "amount": 50, "age_s": 0.5}, {"key": "twitch:2", "amount": -50, "age_s": 0.5}]}
    cw.paint_walkers(list(crowd.walkers.values()), s, 11.0, 1920, 1080, 1.0, done)
    assert "twitch:2" in cw._KNOCKED
    assert cw.face_off(crowd, {"mode": ""}, s) == set() and not cw._KNOCKED  # over: everyone walks again
    assert walker_arena.FIGHT_S > 0


def test_preview_simulate_walk_in_changes_the_sample(cw):
    """(Dew 12-08 sweep #21) Simulate > Twitch > Chatters Walk In changed nothing in the pop-up's Preview."""
    cls = cw.ChatWalkersSource
    plain, walking = cls.sample({}), cls.sample({}, simulation="twitch:chat")
    assert plain != walking


def test_a_linked_extension_shows_a_connected_chip_and_no_code_box(monkeypatch):
    """(user 2026-12-10) "shows connected but still ask for the code": linked, the card shows the green
    "✓ Connected" chip with Disconnect beside it and no code box; not linked, the code box, the grey line, Connect."""
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast import extension_link
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store import chat_walkers

    link = extension_link.Link()
    monkeypatch.setattr(extension_link, "LINK", link)
    monkeypatch.setattr(link, "auth", lambda: None)
    cls = chat_walkers.ChatWalkersSource
    title = "Twitch Extension"

    def shown(dialog):
        dialog.build_all_cards()
        dialog._show_status(title)
        frame = dialog.card_frames[title][0]
        buttons = {b.text() for b in dialog.card_button_rows[title] if b.isVisibleTo(frame)}
        return (dialog.rows["extension_code"].isVisibleTo(frame), dialog.link_chips[title].isVisibleTo(frame),
                dialog.status_lines[title][1].isVisibleTo(frame), buttons)

    monkeypatch.setattr(link, "status", "not connected: get a code from the extension's setup page")
    dialog = SettingsDialog("Chat Walkers", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    assert shown(dialog) == (True, False, True, {"Connect"})
    monkeypatch.setattr(link, "status", "connected")
    assert shown(dialog) == (False, True, False, {"Disconnect"})
    assert "Connected" in dialog.link_chips[title].text()
    monkeypatch.setattr(link, "status", "not connected")  # Disconnect: the code box comes back
    assert shown(dialog)[0] and shown(dialog)[3] == {"Connect"}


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
