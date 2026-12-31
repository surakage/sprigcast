"""Critter Battles (user 2026-12-26, plan "Team battles: three critters a side"): viewer against viewer in chat, three
critters a side, what it costs kept on each critter, the winner paid once and the loser nothing."""

import random
import sys

import pytest

from sprigcast import community, plugin_hooks, plugin_store
from sprigcast.chat import ChatMessage
from sprigcast.chat.feed import FEED
from sprigcast.core import drawn
from sprigcast.core.source import create_source, known_kinds

pytest.importorskip("PySide6.QtWidgets")

A, B = "twitch:1", "twitch:2"


@pytest.fixture
def cb(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "critter_battles")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_critter_battles"]
    from sprigcast import chat_bot, critter_items, partners, team_battle

    monkeypatch.setattr(critter_items, "_path", lambda: None)
    critter_items.forget()
    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(tmp_path / "critter-partners.json"))
    monkeypatch.setattr(partners, "_EARNED", {})
    for key, name, nums in ((A, "MossyMaple", (4, 7, 25)), (B, "NightOwlNia", (1, 13, 40))):
        partners.PARTNERS.choose_starter(key, name, nums[0])
        for num in nums[1:]:
            partners.PARTNERS.give(key, name, num, False, 20)
    paid = []
    monkeypatch.setattr(chat_bot, "reward", lambda key, amount, name, why: paid.append((key, amount)) or amount)
    said = []
    monkeypatch.setattr(community, "say", said.append)
    from sprigcast import walker_chat

    monkeypatch.setattr(walker_chat, "INLINE", [True])  # (lines go out on their own thread in the app)
    team_battle.BATTLES.clear()
    team_battle.BATTLES.seen.clear()
    module.said, module.paid = said, paid
    FEED.clear()
    yield module
    team_battle.BATTLES.clear()
    critter_items.forget()
    FEED.clear()
    plugin_hooks.output_changed("stream", None)
    plugin_store.remove(tmp_path / "plugins", "critter_battles")
    assert "critter_battles" not in known_kinds()


def _play(battles, now: float, rnd, until: float = 400.0) -> tuple[float, list[str]]:
    said = []
    t = now
    while battles.battle is not None and t < now + until:
        t += 0.1
        said += [line for line, _viewers in battles.tick(t, rnd, 50)]
    return t - now, said


def test_a_challenge_is_accepted_and_three_a_side_fight_it_out(cb):
    from sprigcast import critter_items, partners, team_battle

    battles = team_battle.Battles()
    said = []

    def say(line, viewers=()):
        said.append((line, viewers))

    cb.heard(battles, B, "NightOwlNia", "hi all", 0.0, {}, say)
    assert "hasn't chatted" in cb.heard(battles, A, "MossyMaple", "!battle @Nobody", 1.0, {}, say)
    assert "challenges you" in cb.heard(battles, A, "MossyMaple", "!battle @nightowlnia", 1.0, {}, say)
    assert said[-1][1] == (A, B)  # (the one challenged hears it too)
    assert cb.heard(battles, "twitch:3", "Fern", "!accept", 2.0, {}, say) == ""  # (nobody asked Fern)
    assert "Critter Battle: MossyMaple vs NightOwlNia" in cb.heard(battles, B, "NightOwlNia", "!accept", 3.0, {}, say)
    battle = battles.battle
    before = {v: dict(partners.PARTNERS.viewers[v]["own"]) for v in (A, B)}
    assert [len(battle.teams[v]) for v in (A, B)] == [3, 3]
    assert battle.teams[A][0]["num"] == 4  # the partner leads, then the highest-level caught ones
    assert "already" in battles.challenge(A, "MossyMaple", "NightOwlNia", 4.0)  # one at a time for each viewer

    long, said = _play(battles, 3.0, random.Random(5))
    assert battles.battle is None and long < 140
    winner = battle.winner
    loser = battle.foe(winner)
    assert any("wins the Critter Battle" in line for line in said)
    assert cb.paid == [(winner, 50)]  # once, and only the winner
    assert battle.paid["xp"] > 0 and partners.PARTNERS.viewers[loser]["own"] == before[loser]  # "Loser gains nothing"
    assert partners.PARTNERS.viewers[winner]["own"] != before[winner]
    for f in battle.teams[loser]:  # every one of them was knocked out, and heals with time, not at once
        who = critter_items.of(loser, f["num"])
        assert critter_items.health(who, now=0.0 + 1e6) == 1.0 or critter_items.health(who) < 0.05


def test_no_team_no_answer_and_a_challenge_runs_out(cb):
    from sprigcast import team_battle

    battles = team_battle.Battles()
    battles.heard(A, "MossyMaple")
    assert "pick a starter" in battles.challenge("twitch:9", "Newbie", "MossyMaple", 0.0)
    battles.heard("twitch:9", "Newbie")
    assert "has no critter" in battles.challenge(A, "MossyMaple", "Newbie", 0.0)
    battles.heard(B, "NightOwlNia")
    assert "challenges you" in battles.challenge(A, "MossyMaple", "@NightOwlNia", 0.0, accept_s=30)
    assert battles.tick(10.0, random.Random(1)) == []
    line, viewers = battles.tick(31.0, random.Random(1))[0]
    assert "didn't accept" in line and viewers == (A, B)
    assert battles.accept(B, 32.0) == "" and battles.battle is None
    assert "Moplet" in battles.challenge(B, "NightOwlNia", "", 33.0)  # !battle alone: your team and how it is


def test_a_second_battle_waits_in_line(cb):
    from sprigcast import partners, team_battle

    for key, name in (("twitch:3", "Fern"), ("twitch:4", "Reed")):
        partners.PARTNERS.choose_starter(key, name, 7)
    battles = team_battle.Battles()
    for key, name in ((A, "MossyMaple"), (B, "NightOwlNia"), ("twitch:3", "Fern"), ("twitch:4", "Reed")):
        battles.heard(key, name)
    battles.challenge(A, "MossyMaple", "NightOwlNia", 0.0)
    battles.accept(B, 1.0)
    battles.challenge("twitch:3", "Fern", "Reed", 2.0)
    assert "next in line" in battles.accept("twitch:4", 3.0)
    first = battles.battle
    _play(battles, 3.0, random.Random(2), until=200)
    assert battles.battle is None or battles.battle is not first
    assert not battles.line


def test_a_fighters_number_is_its_move_and_nobodys_else(cb):
    from sprigcast import team_battle

    battles = team_battle.Battles()
    battles.heard(B, "NightOwlNia")
    battles.challenge(A, "MossyMaple", "NightOwlNia", 0.0)
    battles.accept(B, 0.0)
    bout = battles.battle.bout
    t = bout["opened"] + 0.5
    assert battles.pick("twitch:3", "1", t) == ""
    move = battles.pick(A, "2", t)
    assert move and bout["picks"][f"{A}#0"] == move


def test_the_leaf_draws_only_while_a_battle_is_on(cb, monkeypatch):
    from sprigcast import critter_rig, team_battle

    monkeypatch.setattr(critter_rig, "ready", critter_rig.strip)
    monkeypatch.setattr(drawn, "wanted", lambda: True)
    clock = [100.0]
    monkeypatch.setattr(cb.time, "monotonic", lambda: clock[0])
    source = create_source("critter_battles", "b", {})
    assert source.video_frame() is not None  # one clear frame
    clock[0] += 1
    assert source.video_frame() is None
    plugin_hooks.output_changed("stream", 1.0)
    FEED.push(ChatMessage("twitch", "NightOwlNia", "hello", user_id="2"))
    clock[0] += 1
    source.video_frame()
    FEED.push(ChatMessage("twitch", "MossyMaple", "!battle @NightOwlNia", user_id="1"))
    clock[0] += 1
    source.video_frame()
    assert "challenges you" in cb.said[-1]
    FEED.push(ChatMessage("twitch", "NightOwlNia", "!accept", user_id="2"))
    clock[0] += 1
    source.video_frame()
    clock[0] += 3
    frame = source.video_frame()
    assert isinstance(frame, drawn.Drawn) and len(frame.items()) > 8  # place, critters, plates, words
    team_battle.BATTLES.clear()


def test_a_test_battle_keeps_no_record_and_pays_nobody(cb, monkeypatch):
    from sprigcast import critter_items, team_battle

    monkeypatch.setattr(drawn, "wanted", lambda: True)
    clock = [50.0]
    monkeypatch.setattr(cb.time, "monotonic", lambda: clock[0])
    source = create_source("critter_battles", "b", {})
    cb._test(None, {})
    source.video_frame()  # (off air: it still plays, to see how it looks)
    battle = team_battle.BATTLES.battle
    assert battle is not None and battle.a == "test:a"
    assert all(not f["who"] for f in battle.teams["test:a"])
    _play(team_battle.BATTLES, clock[0], random.Random(4))
    assert cb.paid == [] and not cb.said
    num = battle.teams["test:a"][0]["num"]
    assert critter_items.health(critter_items.of("test:a", num)) == 1.0


def test_a_test_battle_with_no_leaf_on_air_says_so(cb):
    from sprigcast import team_battle

    cb._ON.clear()
    out = cb._test(None, {})
    assert out["started"] is False and "No Critter Battles sprig" in out["why"] and not cb._TEST
    source = create_source("critter_battles", "b", {})
    assert cb._test(None, {}) == {"started": True}
    source.sleep()  # off air again
    cb._TEST.clear()
    assert cb._test(None, {})["started"] is False and team_battle.BATTLES.battle is None


def test_the_picture_opens_out_of_a_swirl_and_the_place_is_drawn_once(cb):
    from sprigcast import team_battle

    battle = team_battle.start("test:a", "test:b", {"test:a": "A", "test:b": "B"}, 0.0,
                               {"test:a": [(5, False, 20)], "test:b": [(8, False, 20)]})
    assert cb.open_at(battle, 0.0) == 0.0 and cb.open_at(battle, 0.45) == pytest.approx(0.5)
    assert len(cb.draw(battle, 0.0).items()) == 0
    first, later = cb.draw(battle, 3.0), cb.draw(battle, 3.5)
    assert first.items()[0][0] == later.items()[0][0]  # the place: one kept picture
    assert cb.lines_at(battle, 0.5)[0] == "A vs B!"


def test_a_battle_typed_as_it_opens_counts_and_who_chatted_while_hidden_is_known(cb, monkeypatch):
    """(Alder, 24/7 test 12-26) the first line after it's shown again was skipped, and viewers who only chatted while
    it was hidden "hadn't chatted yet"."""
    from sprigcast import team_battle

    clock = [100.0]
    monkeypatch.setattr(cb.time, "monotonic", lambda: clock[0])
    plugin_hooks.output_changed("stream", 1.0)
    source = create_source("critter_battles", "b", {})
    source.video_frame()
    source.sleep()
    clock[0] = 101.0  # (the chat feed reads the same clock)
    FEED.push(ChatMessage("twitch", "NightOwlNia", "hi while it's hidden", user_id="2"))  # (nobody reads it now)
    clock[0] = 102.0
    source.wake()
    clock[0] = 102.1
    FEED.push(ChatMessage("twitch", "MossyMaple", "!battle @NightOwlNia", user_id="1"))  # (right as it opens)
    clock[0] = 103.0
    source.video_frame()
    assert cb.said and "challenges you" in cb.said[-1]
    assert team_battle.BATTLES.asked
    team_battle.BATTLES.clear()


def test_answers_go_to_each_viewers_own_chat(cb, monkeypatch):
    from sprigcast import chat_bot, team_battle

    sent = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), **_: sent.append((text, places)))
    monkeypatch.setattr(cb, "live_for_viewers", lambda: object())
    battles = team_battle.Battles()
    battles.heard("youtube:UCa", "Rillfan", "youtube@vid1")
    battles.heard(B, "NightOwlNia", "twitch")
    assert cb.places_of(battles, ("youtube:UCa", B)) == ("youtube@vid1", "twitch")
    assert cb.places_of(battles, ("test:a",)) == ()
    cb._say({}, "hello", ("youtube@vid1",))
    assert sent == [("hello", ("youtube@vid1",))]
    cb._say({}, "plain", ("twitch",))  # (Twitch alone: the plugins' usual way)
    assert cb.said[-1] == "plain" and len(sent) == 1
    cb._say({"chat_replies": False}, "quiet", ("youtube@vid1",))
    assert len(sent) == 1


def test_the_sample_shows_its_critters_even_while_the_engine_draws(cb, monkeypatch):
    """(Dew 12-27, build 5 on a PC) with the engine drawing, the sample had plates and sky but no critters: it's drawn
    once, so its critters can't wait for the background painter."""
    from sprigcast import critter_rig

    monkeypatch.setattr(drawn, "wanted", lambda: True)
    monkeypatch.setattr(critter_rig, "ready", lambda *_a, **_k: None)  # (nothing painted in the background yet)
    asked = []
    real = critter_rig.strip
    monkeypatch.setattr(critter_rig, "strip", lambda *a, **k: asked.append(a[0]) or real(*a, **k))
    assert cb.CritterBattlesSource.sample({}) is not None
    # both critters, painted for the picture (a walker left by another test may ask for its own strip meanwhile)
    assert {"bellowhound", "kilnling"} <= set(asked)
    source = create_source("critter_battles", "b", {})
    assert source.simulate("twitch:battle") and not source.simulate("nowhere:nothing")


def test_a_strike_names_its_own_critter_while_it_flies(cb):
    """(Dew, build 6: "Lunatide used Water Jet!" was up while the jet flew from the other critter) a strike's words
    come up as it starts flying, and the animation before it stops when the next move starts."""
    from sprigcast import critter_move_fx, team_battle

    battle = team_battle.start("test:a", "test:b", {"test:a": "A", "test:b": "B"}, 0.0,
                               {"test:a": [(5, False, 20)], "test:b": [(8, False, 20)]})
    rnd, t, seen = random.Random(3), 0.0, []
    while not battle.winner and t < 200:
        t += 0.1
        team_battle.tick(battle, t, rnd)
        bout = battle.bout
        if bout is None:
            continue
        for blow in bout["blows"]:
            if blow[2] == "hit" and blow[3] and blow[0] < 1e5 and blow[0] - t > critter_move_fx.lands(blow[3]) * 0.5:
                seen.append((list(blow), bout))
        if seen:
            break
    assert seen, "no strike planned ahead"
    blow, bout = seen[0]
    at, key, _how, move = blow[:4]
    flying = at - critter_move_fx.lands(move) / 2
    name = cb._name(bout["fighters"][key])
    assert cb.lines_at(battle, flying)[0].startswith(f"{name} used {move}")


def test_one_or_two_critters_battle_a_full_team(cb):
    # (user 2026-12-30 "you do not need a full team to battle")
    from sprigcast import team_battle

    battle = team_battle.start("test:a", "test:b", {"test:a": "A", "test:b": "B"}, 0.0,
                               {"test:a": [(5, False, 22)], "test:b": [(8, False, 20), (9, False, 20), (10, False, 20)]})
    rnd, t = random.Random(2), 0.0
    while not battle.winner and t < 600:
        t += 0.1
        team_battle.tick(battle, t, rnd)
        cb.draw(battle, t)
    assert battle.winner in ("test:a", "test:b")
    assert "three" not in team_battle.CHALLENGE and "three" not in cb.lines_at(battle, 0.5)[1].lower()
