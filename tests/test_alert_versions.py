"""(user 2026-12-29 "there is no option to create custom and different variations of an alert", "Add all five") Which
version of an alert an event gets, Exact Bits carried over, My Alerts and the Hype Train."""

import sys
import time
from types import SimpleNamespace

import pytest

from sprigcast import plugin_store
from sprigcast.chat import ChatMessage
from sprigcast.core import alert_versions as av
from sprigcast.core import painted
from sprigcast.events import StreamEvent, simulated

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def al(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "alerts")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_alerts"]
    module._PAUSED[0] = False
    monkeypatch.setattr(module.AlertsSource, "_ready_place", lambda self, showing, now: True)
    yield module
    module._WALLS.clear()
    plugin_store.remove(tmp_path / "plugins", "alerts")


def ev(kind, platform="twitch", **more):
    return StreamEvent(kind=kind, platform=platform, user=more.pop("user", "Fern"), user_id="7", **more)


def row(which, rule, value="", **parts):
    return {"id": f"{rule}{value}", "for": which, "rule": rule, "value": value, "set": parts}


def got(rows, event):
    found = av.pick({"versions": rows}, event)
    return found and found["id"]


def test_the_closest_version_plays():
    bits = [row("twitch:cheer", "at_least", 100), row("twitch:cheer", "at_least", 1000), row("twitch:cheer", "exactly", 1500),
            row("twitch:cheer", "random"), row("youtube:cheer", "at_least", 1)]
    assert got(bits, ev("cheer", amount=1500)) == "exactly1500"  # exact before the highest amount
    assert got(bits, ev("cheer", amount=1499)) == "at_least1000"
    assert got(bits, ev("cheer", amount=999)) == "at_least100"
    assert got(bits, ev("cheer", amount=99)) in (None, "random")
    assert got(bits, ev("cheer", "youtube", amount=99)) == "at_least1"  # each place has its own
    assert got(bits, ev("raid", amount=1500)) is None


def test_tier_months_and_reward():
    subs = [row("twitch:sub", "tier", "3"), row("twitch:sub", "tier", "prime")]
    assert [got(subs, ev("sub", tier=t)) for t in ("1", "3", "prime")] == [None, "tier3", "tierprime"]
    resubs = [row("twitch:resub", "at_least", 12), row("twitch:resub", "tier", "3")]
    assert got(resubs, ev("resub", tier="3", amount=12)) == "at_least12"
    assert got(resubs, ev("resub", tier="3", amount=2)) == "tier3"
    redeems = [row("twitch:redeem", "reward", "abc"), row("twitch:redeem", "reward", "Hydrate!")]
    assert got(redeems, ev("redeem", reward="Dance", reward_id="abc")) == "rewardabc"
    assert got(redeems, ev("redeem", reward="hydrate!", reward_id="x")) == "rewardHydrate!"
    assert got(redeems, ev("redeem", reward="Other", reward_id="y")) is None
    assert "tier" not in av.rules_for("kick", "sub")


def test_random_ones_share_with_the_everyday_alert_and_stay_put():
    follows = [{**row("twitch:follow", "random"), "id": n} for n in ("a", "b")]
    picks = [got(follows, ev("follow", id=str(n))) for n in range(600)]
    assert all(150 < picks.count(which) < 250 for which in (None, "a", "b"))
    assert picks == [got(follows, ev("follow", id=str(n))) for n in range(600)]  # one event: always the same one


@pytest.mark.parametrize("bad", [None, "x", [None, 3, {}], [{"id": "a", "for": "twitch:cheer", "rule": "nope"}],
                                 [{"id": "a", "for": "twitch:cheer", "rule": "exactly", "value": "lots", "set": 4}]])
def test_a_broken_list_is_no_versions(bad):
    assert av.pick({"versions": bad}, ev("cheer", amount=5)) is None
    assert av.mine({"my_alerts": bad if not isinstance(bad, list) else [b for b in bad if not (isinstance(b, dict) and b.get("id"))]}) == []


def test_names_come_from_the_rule():
    rows = [row("twitch:cheer", "at_least", 1000), row("twitch:cheer", "exactly", 69), row("twitch:cheer", "exactly", 69),
            row("twitch:resub", "at_least", 6), row("twitch:resub", "exactly", 1), row("twitch:sub", "tier", "prime"),
            row("twitch:redeem", "reward", "id1"), row("twitch:redeem", "reward", ""), row("twitch:follow", "random")]
    assert av.names(rows, {"id1": "Hydrate!"}) == ["1,000 or More", "Exactly 69", "Exactly 69 2", "6 Months or More",
                                                 "Exactly 1 Month", "Prime", "Hydrate!", "Pick a Reward", "Random"]


def test_exact_bits_carry_over():
    old = {"bits1_amount": 69, "bits1_text": "Nice, {name}!", "bits3_amount": "420", "bits2_text": "unused"}
    before = [r["set"] for r in av.versions(old, "twitch", "cheer")]
    saved = {**old, **av.adopt(old)}
    assert [(r["rule"], r["value"]) for r in av.versions(saved, "twitch", "cheer")] == [("exactly", 69), ("exactly", 420)]
    assert [r["set"] for r in av.versions(saved, "twitch", "cheer")] == before == [{"text": "Nice, {name}!"}, {}]
    assert av.adopt(saved) == {}


def test_a_version_has_its_own_words_sound_picture_and_time(al):
    s = {**al.AlertsSource.defaults, "min_bits": 500, "cheer_sound": "/x/ding.mp3", "cheer_volume": 80,
         "versions": [row("twitch:cheer", "at_least", 100, text="Wow {name}", media="/x/a.gif", sound="", show_for=12,
                          layout="above", volume=30)]}
    big, small = ev("cheer", amount=100), ev("cheer", amount=99)
    assert al.wanted(big, s) and not al.wanted(small, s)  # an amount with its own alert shows under Fewest Bits
    drawn = al.event_settings(s, big)
    assert al.words(big, drawn)[0] == "Wow Fern" and drawn["layout"] == "above" and al.media_of(s, big) == "/x/a.gif"
    assert al.stays_up(s, big) == 12 and al.stays_up(s, small) == 6
    own = al.with_version(s, big)
    assert own["cheer_sound"] == "" and own["cheer_volume"] == 30  # a part emptied on purpose stays empty
    assert al.with_version(s, small)["cheer_sound"] == "/x/ding.mp3"


def test_add_copies_the_picked_version_whole(al):
    s = {**al.AlertsSource.defaults, "cheer_text": "Hi {name}", "cheer_scene": "Snowy Pines", "show_for": 9}
    copied = al.parts_of(s, "twitch", "cheer")
    assert (copied["text"], copied["scene"], copied["show_for"]) == ("Hi {name}", "Snowy Pines", 9)
    made = av.new_version("twitch", "cheer", copied)
    s["versions"] = [made]
    event = ev("cheer", amount=made["value"])
    plain = {k: v for k, v in s.items() if k != "versions"}
    a, b = al.event_settings(s, event), al.event_settings(plain, event)
    assert {p: a.get(p) for p in al.PER_ALERT} == {p: b.get(p) for p in al.PER_ALERT}
    assert set(al.parts_of(s, "twitch", "cheer", made)) == set(al.VERSION_PARTS)
    s["versions"] = [{**made, "set": {**copied, "text": "Mine"}}]
    assert al.parts_of(s, "twitch", "cheer", s["versions"][0])["text"] == "Mine"


def test_test_plays_the_version_picked(al):
    s = {**al.AlertsSource.defaults, "versions": [row("youtube:cheer", "at_least", 50, text="Big"),
                                                  row("twitch:follow", "random", text="Lucky"),
                                                  row("twitch:sub", "tier", "3", text="Three")]}
    ids = {sid: label for sid, label, _place in al.AlertsSource.simulations(s)}
    assert ids["youtube:cheer:#at_least50"] == "Super Chat: 50 or More" and "twitch:hype" not in ids
    event = al.made_event("youtube:cheer:#at_least50", s)
    assert (event.amount, event.money) == (50, "$50.00") and al.words(event, al.event_settings(s, event))[0] == "Big"
    for _ in range(20):  # never the random one's turn by chance, nor the everyday one's
        lucky, plain = al.made_event("twitch:follow:#random", s), al.made_event("twitch:follow", s)
        assert al.words(lucky, al.event_settings(s, lucky))[0] == "Lucky"
        assert al.words(plain, al.event_settings(s, plain))[0] == "SprigTester followed!"
    assert al.made_event("twitch:sub:#tier3", s).tier == "3"


def test_gifts_that_add_up_reach_their_version(al):
    wall = al.AlertsSource("a", {**al.AlertsSource.defaults,
                                 "versions": [row("twitch:gift", "at_least", 10, sound="/x/horns.mp3")]})
    try:
        for n in range(2):
            wall.offer(ev("gift", amount=5, id=str(n)))
        (waiting,) = wall._waiting
        assert waiting.event.amount == 10 and waiting.sound == "/x/horns.mp3"
    finally:
        wall.stop()


# My Alerts --------------------------------------------------------------------------------------------------

HYPE = {"id": "h1", "name": "Hype Time", "on": True, "command": "!Hype", "who": "everyone", "wait": 30,
        "set": {"text": "{alert}!", "show_for": 8}}


def _say(text, user="Fern", badges=(), **more):
    from sprigcast.chat.feed import FEED

    FEED.push(ChatMessage("twitch", user, text, user_id=user, badges=badges, **more))
    time.sleep(0.002)


def test_a_chat_command_plays_your_own_alert(al):
    rows = [HYPE, {**HYPE, "id": "m", "name": "Mods", "command": "boo", "who": "moderators", "wait": 0},
            {**HYPE, "id": "off", "name": "Off", "command": "nope", "on": False}]
    wall = al.AlertsSource("a", {**al.AlertsSource.defaults, "my_alerts": rows})
    try:
        _say("!hype")
        assert wall._asked() == []  # said before Alerts came on air
        _say("!hype let's go")
        _say("!hype again")  # still waiting between uses
        _say("!nope")
        _say("!boo")
        _say("!boo", user="Moss", badges=("moderator",))
        _say("!boo", user="Bot", badges=("moderator",), ignored="bot")
        _say("hype")
        asked = wall._asked()
        assert [(e.reward, e.user, e.text) for e in asked] == [("Hype Time", "Fern", "let's go"), ("Mods", "Moss", "")]
        assert wall._asked() == []
        event = asked[0]
        assert al.wanted(event, wall.settings) and al.stays_up(wall.settings, event) == 8
        assert al.words(event, al.event_settings(wall.settings, event)) == ("Hype Time!", "let's go")
    finally:
        wall.stop()


def test_your_own_alert_is_drawn_and_named(al):
    s = {**al.AlertsSource.defaults, "my_alerts": [{**HYPE, "set": {}}]}
    card = al.alert_card(al.made_event("mine:h1", s), al.event_settings(s, al.made_event("mine:h1", s)))
    assert (card.name, card.line, card.place) == ("Hype Time", "SprigTester started it", "")
    assert ("mine:h1", "Hype Time", "") in al.AlertsSource.simulations(s)
    assert al.AlertsSource.sample(s, 1.0, "mine:h1") is not None
    with pytest.raises(ValueError):
        al.made_event("mine:gone", s)


def test_apps_hotkeys_and_sprouts_play_it_by_name(al):
    from sprigcast.control.native import ApiError

    wall = al.AlertsSource("a", {**al.AlertsSource.defaults, "my_alerts": [HYPE, {**HYPE, "id": "x", "name": "Quiet", "on": False}]})
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="alerts", settings=wall.settings)]))
    try:
        assert al._get(api, {})["alerts"] == [{"name": "Hype Time", "on": True}, {"name": "Quiet", "on": False}]
        assert al._play(api, {"name": "hype time", "viewer": "Moss"}) == {"played": "Hype Time"}
        assert wall._waiting[-1].event.user == "Moss"
        assert al._hotkeys(api.col) == [("alerts:play:h1", "Alerts: Hype Time")]
        assert al._run_hotkey(api, "alerts:play:h1") == "Alerts: played Hype Time."
        for name in ("Quiet", "Gone", ""):
            with pytest.raises(ApiError):
                al._play(api, {"name": name})
        assert al._chat_wanted(api.col)
        wall.settings["my_alerts"] = [{**HYPE, "command": ""}]
        assert not al._chat_wanted(api.col)
    finally:
        wall.stop()


def test_the_chat_bot_knows_its_word():
    from sprigcast import chat_bot

    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="alerts", settings={"my_alerts": [HYPE]})]))
    assert chat_bot.plugin_words(api)["hype"] == "Alerts"


def test_a_hype_train_shows_only_once_switched_on(al):
    train = StreamEvent("hype", "twitch", amount=1, id="t")
    s = dict(al.AlertsSource.defaults)
    assert not al.wanted(train, s) and not al.wanted(train, {})
    s["hype_on"] = True
    assert al.wanted(train, s) and al.words(train, s)[0] == "A Hype Train is here!"
    card = al.alert_card(train, al.event_settings(s, train))
    assert (card.name, card.top, card.line) == ("Hype Train", "Hype Train", "Just left the station. All aboard!")
    assert simulated("twitch:hype").user == ""
