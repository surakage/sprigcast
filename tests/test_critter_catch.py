"""The Critter Catch store plugin: Village Critters visit while live, viewers throw Jars, Field Journals fill."""

import random
import sys
import time

import numpy as np
import pytest

from sprigcast import community, plugin_hooks, plugin_store
from sprigcast.chat import ChatMessage
from sprigcast.chat.feed import FEED
from sprigcast.core import painted
from sprigcast.core.source import create_source, known_kinds
from sprigcast.events import StreamEvent

pytest.importorskip("PySide6.QtWidgets")


class Rolls(random.Random):
    """random with chosen catch rolls: each random() call takes the next of `rolls` (0..1)."""

    def __init__(self, rolls=(), flee=99):
        super().__init__(7)
        self.rolls = list(rolls)
        self.flee = flee

    def random(self):
        return self.rolls.pop(0) if self.rolls else super().random()

    def randrange(self, *args, **kwargs):
        if args and args[0] == 100:
            return self.flee
        return super().randrange(*args, **kwargs)


@pytest.fixture
def cc(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    from sprigcast import ignored  # an Ignore List of its own: another file's tests leave names on the shared one

    monkeypatch.setattr(ignored, "_path", lambda: tmp_path / "ignored.json")
    monkeypatch.setitem(ignored._CACHE, "data", None)
    plugin = next(p for p in plugin_store.catalog() if p.id == "critter_catch")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_critter_catch"]
    module._TIMER.stop()  # its own look each second would meet the tests' stand-ins, in this file and the next ones
    module.JOURNAL = module.Journal(tmp_path / "cc.json")
    from sprigcast import partners  # partners of its own: theirs are put in the Field Journal (join_partners)

    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(tmp_path / "partners.json"))
    real = module.no_starter  # (the starter-first tests put it back: everyone else here has picked theirs)
    monkeypatch.setattr(module, "no_starter", lambda key: False)
    monkeypatch.setattr(module, "starter_needed", real, raising=False)
    module.STATE = module.State()
    module.REWARDS.clear()
    module.KICK_REWARDS.clear()
    module._OPEN.clear()
    for jar in module.JARS:
        module.REWARDS[jar] = community.OwnReward(jar, 100)
        module.REWARDS[jar].id = jar
    module._SETTINGS.clear()
    module._SETTINGS.update(module.CritterCatchSource.defaults)
    module._SETTINGS["migrations"] = False  # (a random Migration would change the waits; its own test turns it on)
    module._SETTINGS["levels"] = False  # (a rolled level would change the lines and the odds; its own tests turn it on)
    module._SETTINGS["follow_chat"] = False  # (the waits in the older tests are the plain ones)
    module._SETTINGS["basket_bag"] = False  # (typed throws are free in the older tests; the bag has its own)
    module._SETTINGS["tell_misses"] = False  # (a miss is said by default; the older tests count the other lines)
    module._SEEN[:] = [-1, None]
    FEED.clear()
    calls = []
    monkeypatch.setattr(community, "twitch_call", lambda job, *args: calls.append((job.__name__, args)))
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "connected_account", lambda: "me")
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "me")
    module.calls = calls
    from sprigcast import critter_items

    monkeypatch.setattr(critter_items, "_path", lambda: None)  # (every partner starts whole; nothing is written)
    critter_items.forget()
    yield module
    critter_items.forget()
    module._SETTINGS.clear()
    plugin_hooks.output_changed("stream", None)
    FEED.clear()
    plugin_store.remove(tmp_path / "plugins", "critter_catch")
    assert "critter_catch" not in known_kinds()


def plain() -> str:
    """A critter that still has only the 26 standing pictures (no "stand" loop of its own, so no turn before a bolt).
    Each rebuilt critter gains one; all 151 have since 2026-12-25, so this is now Moplet and those tests check the new
    moves (the old path is tried with a made-up film where a test needs it)."""
    from sprigcast import critter_stage

    critter_stage.info("-")
    return next((name for name, known in sorted(critter_stage._INDEX.items())
                 if name != "-" and not name.startswith("basket-") and "stand" not in dict(known["actions"])), "moplet")


def said(cc, now=float("inf")):
    """What chat was told by now: a throw's result is held until its Basket has played out (say_due)."""
    cc.say_due(cc._SETTINGS, now)
    return [c[1][1] for c in cc.calls if c[0] == "send_chat"]


def test_all_151_critters_and_their_pictures_are_there(cc):
    village = cc.village()
    assert len(village) == 151 and village[0].name == "Moplet" and village[-1].rarity == "guardian"
    from PySide6.QtGui import QImage

    for critter in village:
        for glimmer in (False, True):
            assert cc._picture(critter.art, glimmer) is not None, critter.name
    assert isinstance(QImage(str(cc._assets() / "moplet.webp")), QImage)


def test_catch_chance_and_rarity_picks(cc):
    s = cc._SETTINGS
    moplet = cc.find("moplet")
    assert moplet.rate == 35 and cc.find("#1") is moplet and cc.find("nobody") is None
    assert cc.chance(moplet, "jar", False, s) == 35
    assert cc.chance(moplet, "moon", False, s) == 87.5
    assert cc.chance(moplet, "moon", True, s) == 70  # a Glimmer is a little harder
    wispurr = cc.find("Wispurr")
    assert cc.chance(wispurr, "moon", False, s) == 10 and cc.chance(cc.find("Moplet"), "moon", False,
                                                                     {**s, "catch_cap": 50}) == 50
    rng = random.Random(3)
    picks = [cc.pick({**s, "common_share": 0, "uncommon_share": 0, "rare_share": 0}, 0, rng) for _ in range(5)]
    assert {c.rarity for c in picks} == {"guardian"}
    # after the month's Guardians only the others come
    picks = [cc.pick({**s, "common_share": 0, "uncommon_share": 0, "rare_share": 1}, 3, rng) for _ in range(20)]
    assert {c.rarity for c in picks} == {"rare"}


def test_a_test_only_stream_brings_no_critters_and_says_nothing(cc):
    """Dew 2026-12-23: a Twitch Test Only stream had Critter Catch post 22 lines in the real chat."""
    s = cc._SETTINGS
    plugin_hooks.output_changed("stream", 1.0)
    plugin_hooks.viewers_changed(False)  # every place is Test Only
    for minute in range(0, 60):
        cc.tick(s, 10.0 + minute * 60)
    assert cc.STATE.next_at is None and cc.STATE.visit is None
    assert said(cc) == [] and not [c for c in cc.calls if c[0] == "change_reward" and c[1][-1]]
    plugin_hooks.viewers_changed(True)  # a real place came on too: live for viewers
    cc.tick(s, 4000.0)
    assert cc.STATE.next_at is not None


def test_a_visit_comes_while_live_and_leaves(cc):
    s = cc._SETTINGS
    cc.tick(s, 0.0)
    assert cc.STATE.next_at is None  # offline: nothing planned
    plugin_hooks.output_changed("stream", 1.0)
    cc.tick(s, 10.0)
    assert 10 + 6 * 60 <= cc.STATE.next_at <= 10 + 12 * 60
    assert ("change_reward", ("jar", None, None, False, False)) in cc.calls  # a new reward starts shown: hidden till a visit
    cc.calls.clear()
    cc.tick(s, cc.STATE.next_at)
    visit = cc.STATE.visit
    assert visit is not None and visit.status == "wild"
    assert said(cc)[-1].startswith("A wild ") or said(cc)[-1].startswith("A shimmering")
    assert ("change_reward", ("jar", None, None, False, True)) in cc.calls  # the Jars show with a critter on screen
    name, chip = cc.STATE.card[2:4]  # (user 2026-12-08) the stage's name plate: no card, no hint on screen
    assert name.startswith(("A wild", "Glimmer")) and " · " in chip
    assert "with your channel points" in said(cc)[-1]  # how to catch it is said in chat
    cc.tick(s, visit.ends + 0.1)
    assert visit.status == "left" and said(cc)[-1].endswith("Watch for the next visitor!")
    assert ("change_reward", ("jar", None, None, False, False)) in cc.calls  # gone again with the critter
    assert cc.STATE.moves[-1][0] == "run"  # it walks off
    cc.tick(s, visit.ends + 10)
    assert cc.STATE.card == () and cc.STATE.visit is None


def test_paused_keeps_the_jars_hidden_and_a_critter_already_out_keeps_them_shown(cc):
    s = cc._SETTINGS
    plugin_hooks.output_changed("stream", 1.0)
    cc.tick(s, 10.0)
    cc.tick(s, cc.STATE.next_at)
    visit = cc.STATE.visit
    cc.calls.clear()
    assert cc.boss_command("pause", "", s, visit.ends - 5) == "pause"
    cc.tick(s, visit.ends - 4)
    assert not [c for c in cc.calls if c[0] == "change_reward"]  # the critter on screen can still be caught
    cc.tick(s, visit.ends + 0.1)
    assert ("change_reward", ("jar", None, None, False, False)) in cc.calls
    cc.calls.clear()
    for t in range(1, 30):
        cc.tick(s, visit.ends + 60 * t)  # paused: no visit, so the Jars stay hidden and Twitch isn't asked again
    assert cc.STATE.visit is None and not [c for c in cc.calls if c[0] == "change_reward"]


def test_the_first_catch_ends_the_visit_by_default(cc):
    """(user 2026-12-17) A caught critter came straight back: the first catch now ends the visit by default."""
    s = cc._SETTINGS
    assert cc.CritterCatchSource.defaults["first_catch_only"] is True
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    assert cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.0])) == "caught"
    assert cc.STATE.visit.status == "caught"
    assert cc.throw(s, "kick:9", "Pal", "jar", 2.0, paid=False, rng=Rolls([0.0])) == "in a basket"


def test_an_older_leaf_that_saved_the_old_default_gets_the_new_one(cc):
    """(Dew, build 18) older leaves saved "first_only": False (the old default): the new key isn't in them, so the
    first catch ends their visit too."""
    s = {k: v for k, v in cc._SETTINGS.items() if k != "first_catch_only"}
    s["first_only"] = False
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    assert cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.0])) == "caught"
    assert cc.STATE.visit.status == "caught"


def test_throws_catch_miss_cooldown_and_journal(cc):
    s = cc._SETTINGS
    s["first_catch_only"] = False  # everyone may catch it once a visit
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    assert cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.9])) == "missed"
    assert cc.throw(s, "twitch:1", "Fern", "jar", 5.0, paid=False, rng=Rolls([0.0])) == "cooldown"
    assert said(cc)[-1] == "Fern, catch your breath. You can throw again in 26s."
    assert cc.throw(s, "twitch:1", "Fern", "jar", 31.0, paid=False, rng=Rolls([0.0])) == "caught"
    assert said(cc)[-2] == "Fern caught Moplet with a Basket! Field Journal: 1 of 151."
    assert said(cc)[-1].startswith("Field Journal #001 Moplet: ")
    assert cc.throw(s, "twitch:1", "Fern", "jar", 62.0, paid=False) == "already"
    assert cc.throw(s, "kick:9", "Pal", "jar", 63.0, paid=False, rng=Rolls([0.0])) == "caught"
    assert not said(cc)[-1].startswith("Field Journal")  # the entry is said once a visit
    cc.end(s, 64.0)
    assert [m[3:5] for m in cc.STATE.moves if m[0] == "throw"][-1] == ("caught", "Pal")  # played one after another
    assert cc.JOURNAL.top(3)[0]["name"] == "Fern"
    # the journal is kept in its file
    again = cc.Journal(cc.JOURNAL.path)
    assert cc.Journal.count(again.keepers["twitch:1"]) == 1 and again.keepers["kick:9"]["month"] == 1


def test_a_miss_can_scare_it_off(cc):
    s = cc._SETTINGS
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    assert cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.99], flee=0)) == "fled"
    assert cc.STATE.visit.status == "fled" and said(cc)[-1].endswith("scurried off into the woods.")
    assert cc.STATE.moves[-1][3] == "fled"


def test_jar_rewards_throw_and_refund(cc):
    s = cc._SETTINGS
    event = StreamEvent("redeem", "twitch", user="Fern", user_id="1", reward_id="honey", ref="r1")
    assert cc.heard(event, now=0.0) == "none"
    assert ("settle", ("honey", "r1", False)) in cc.calls
    assert said(cc)[-1] == "Fern, your Honey Basket wasn't thrown: no critter is here right now. Your points are back."
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    random.seed(1)
    result = cc.heard(StreamEvent("redeem", "twitch", user="Fern", user_id="1", reward_id="honey", ref="r2"), now=1.0)
    assert result in ("caught", "missed", "fled") and ("settle", ("honey", "r2", True)) in cc.calls
    assert cc.heard(StreamEvent("redeem", "twitch", user="Fern", user_id="1", reward_id="other"), now=2.0) is None


def test_chat_commands(cc, monkeypatch):
    s = cc._SETTINGS
    monkeypatch.setitem(cc.FLEE, "guardian", 0)  # Pal's throw below never scares it off
    FEED.push(ChatMessage("twitch", "Fern", "!catch", user_id="1"))
    cc.read_chat(s, 0.0)  # the first look only notes where chat is
    FEED.push(ChatMessage("twitch", "Viewer", "!catch spawn", user_id="2"))
    cc.read_chat(s, 1.0)
    assert cc.STATE.visit is None  # viewers can't send one
    FEED.push(ChatMessage("kick", "Mod", "!catch spawn Wispurr", user_id="3", badges=("moderator",)))
    cc.read_chat(s, 1.5)
    assert cc.STATE.visit is None  # Kick chat is left alone (Kick rewards later)
    FEED.push(ChatMessage("youtube", "Mod", "!catch spawn Wispurr", user_id="3", badges=("moderator",)))
    cc.read_chat(s, 2.0)
    assert cc.STATE.visit.critter.name == "Wispurr"  # (user 2026-12-08) YouTube catches by chat
    FEED.push(ChatMessage("twitch", "Pal", "!catch", user_id="4"))
    cc.read_chat(s, 2.5)
    assert "twitch:4" not in cc.STATE.visit.last_throw  # Twitch throws by its Jar rewards
    FEED.push(ChatMessage("youtube", "Pal", "!catch", user_id="4"))
    cc.read_chat(s, 3.0)
    assert "youtube:4" in cc.STATE.visit.last_throw
    assert cc.command("!catch journal", "Pal", "twitch:9", False, s, 4.0) == "journal"
    assert said(cc)[-1] == ("Pal's Field Journal: 0 of 151 critters (0/52 Common, 0/55 Uncommon, 0/40 Rare, "
                            "0/4 Guardian), 0 Glimmer. 0 caught this month.")
    assert cc.command("!catch top", "Pal", "twitch:9", False, s, 4.0) == "top"
    assert cc.command("!catch info Moplet", "Pal", "twitch:9", False, s, 4.0) == "not caught"
    cc.JOURNAL.record("twitch:9", "Pal", cc.find("Moplet"), False, 1.0)
    assert cc.command("!catch info moplet", "Pal", "twitch:9", False, s, 4.0) == "info"
    assert said(cc)[-2].startswith("#001 Moplet (Uncommon Moss): ")
    assert said(cc)[-1] == ("Moplet is strong against Stone, Night, weak to Bloom, Ember, "
                            "and neutral to Moss, Brook, Spirit.")  # its type's matchups
    assert cc.command("!catch pause", "Mod", "youtube:3", True, s, 5.0) == "pause" and cc.STATE.paused
    assert cc.command("!catch end", "Mod", "youtube:3", True, s, 5.0) == "end"
    assert cc.command("hello", "Pal", "kick:9", False, s, 5.0) == ""


def test_the_stream_ending_sends_it_away_quietly(cc):
    s = cc._SETTINGS
    plugin_hooks.output_changed("stream", 1.0)
    cc.tick(s, 0.0)
    visit = cc.spawn(s, 1.0, cc.find("Moplet"), rng=Rolls())
    before = len(said(cc))
    plugin_hooks.output_changed("stream", None)
    cc.tick(s, 2.0)
    assert visit.status == "left" and len(said(cc)) == before and cc.STATE.next_at is None


def test_the_stage_paints_the_critter_and_its_name_plate(cc, monkeypatch):
    """User 2026-12-08: StreamBridge's spawn, no card: the critter at the bottom right, its plate above it (the Name
    and Timer look)."""
    s = {**cc._SETTINGS, "look": "card"}
    monkeypatch.setattr(cc.time, "monotonic", lambda: 1.0)
    source = create_source("critter_catch", "cc-1", dict(s))
    assert source.size == (cc.W, cc.TALL)
    frame = source.video_frame()
    assert frame is not None and not frame.any()  # nothing on screen: clear, once
    assert source.video_frame() is None
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves = []  # its walk-in done: standing still
    cc.STATE.card = cc.card_now(s, 1.0)
    frame = source.video_frame()
    assert frame.shape == (cc.TALL, cc.W, 4)
    assert np.asarray(frame)[cc.TALL - cc.ART // 2, cc.W - cc.ART // 2, 3] > 0  # the critter
    assert np.asarray(frame)[: cc.TALL - cc.ART, cc.W - cc.ART:, 3].any()  # its name plate above it
    assert not np.asarray(frame)[:, : cc.W - int(cc.FIELD_W), 3].any()  # no card anywhere
    assert source.video_frame() is None  # unchanged: nothing painted again
    assert source.status == "Moplet is here"


def test_a_chat_whose_stream_has_ended_is_not_told_of_critters(cc, monkeypatch):
    """(the user's New Year live, build 17) Kick's stream ended at 22:24 and Twitch's went on: Kick's chat was still
    told at 22:41 and 22:42 that a critter came and left."""
    from sprigcast import chat_bot, chat_extras

    told = []
    monkeypatch.setattr(cc, "_places", lambda settings: ["twitch", "youtube", "kick", "tiktok"])
    monkeypatch.setattr(cc, "_say", lambda settings, text, place="twitch": told.append(place))
    monkeypatch.setattr(chat_bot, "_tiktok_live", lambda: False)
    on = {"twitch", "kick"}
    monkeypatch.setattr(chat_extras, "live_places", lambda: on)
    s = dict(cc._SETTINGS)

    def come_and_go() -> list[str]:
        told.clear()
        cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
        came = list(told)
        told.clear()
        cc.end(s, 1.0)
        assert told == came  # its leaving is told where its coming was
        return came

    cc.live(True, s, 0.0)
    cc.live(True, s, 0.0)
    assert come_and_go() == ["twitch", "kick"]
    on = {"twitch"}
    assert come_and_go() == ["twitch"]
    monkeypatch.setattr(chat_bot, "_tiktok_live", lambda: True)  # live there from TikTok LIVE Studio
    assert come_and_go() == ["twitch", "tiktok"]
    for unknown in (None, {"custom"}):  # can't tell (a custom place may pass the stream on): all of them, as before
        on = unknown
        assert come_and_go() == ["twitch", "youtube", "kick", "tiktok"]
    on = {"twitch"}
    cc.live(True, s, 2.0)
    cc.STATE.session["caught"] = ["Moplet"]
    on = set()  # the stream's end: the recap goes where it was on last
    told.clear()
    cc.live(False, s, 3.0)
    assert told == ["twitch"]


def test_nothing_about_the_critter_is_told_once_the_whole_stream_has_stopped(cc, monkeypatch):
    """(the same live, its end) only the recap goes out then: news held for a move's end is dropped, and a viewer's
    own answer is still given."""
    from sprigcast import chat_bot, chat_extras

    told = []
    monkeypatch.setattr(cc, "_places", lambda settings: ["twitch", "kick"])
    monkeypatch.setattr(cc, "_say", lambda settings, text, place="twitch": told.append((place, text)))
    monkeypatch.setattr(chat_bot, "_tiktok_live", lambda: False)
    on = {"twitch", "kick"}
    monkeypatch.setattr(chat_extras, "live_places", lambda: on)
    s = dict(cc._SETTINGS)
    cc.live(True, s, 0.0)
    cc.live(True, s, 0.0)
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.session["caught"] = ["Moplet"]
    told.clear()
    for where in ("twitch", "kick"):
        cc._say_later(s, 2.0, "the critter is worn out", where, news=True)
    cc._say_later(s, 2.0, "your Basket missed", "kick")
    on = set()
    cc.live(False, s, 1.0)
    assert told == [("twitch", cc.recap_line()), ("kick", cc.recap_line())]
    told.clear()
    cc.say_due(s, 3.0)
    cc.live(False, s, 4.0)
    assert told == [("kick", "your Basket missed")]


def test_chat_message_only_keeps_the_stage_and_its_sounds_off(cc, monkeypatch):
    """(user 2026-12-13) "if you dont have the space for the overlay you can still have the message work"."""
    cc.STATE.live = True  # (on air: spawns are said in chat)
    from sprigcast.core import showing

    s = {**cc._SETTINGS, "on_screen": showing.CHAT}
    monkeypatch.setattr(cc.time, "monotonic", lambda: 1.0)
    monkeypatch.setattr(showing, "EDITING", True)  # not even in Build
    monkeypatch.setattr(showing, "SAMPLES", {"cc-1"})  # its Show Sample on too
    source = create_source("critter_catch", "cc-1", dict(s))
    before = len(said(cc))
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves = []
    cc.STATE.card = cc.card_now(s, 1.0)
    assert not source.video_frame().any() and source.video_frame() is None
    assert not source.read_block(256).any()  # no calls or moves heard
    assert len(said(cc)) > before  # chat still tells viewers


def test_the_critter_dex_and_ones_already_caught(cc):
    """User 2026-12-05: guide entries, a critter dex of what each viewer caught, and say when they have it."""
    s = cc._SETTINGS
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    assert cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.0])) == "caught"
    assert said(cc)[-1].startswith("Field Journal #001 Moplet: ")  # its guide entry, new to Fern
    cc.end(s, 2.0)
    cc.tick(s, 30.0)
    cc.spawn(s, 40.0, cc.find("Moplet"), rng=Rolls())
    assert cc.throw(s, "twitch:1", "Fern", "jar", 41.0, paid=False, rng=Rolls([0.0])) == "have it"
    assert said(cc)[-1] == "Fern, Moplet is already in your Field Journal (#001). Let someone else catch it!"
    event = StreamEvent("redeem", "twitch", user="Fern", user_id="1", reward_id="jar", ref="r9")
    assert cc.heard(event, now=42.0) == "have it" and ("settle", ("jar", "r9", False)) in cc.calls
    assert said(cc)[-1] == "Fern, your Basket wasn't thrown: Moplet is already in your Field Journal. Your points are back."
    s["catch_again"] = True
    assert cc.throw(s, "twitch:1", "Fern", "jar", 80.0, paid=False, rng=Rolls([0.0])) == "caught"
    assert said(cc)[-1] == "Fern caught Moplet again with a Basket! It's already in their Field Journal (1 of 151)."
    assert cc.command("!catch dex", "Fern", "twitch:1", False, s, 81.0) == "journal"
    assert said(cc)[-1].startswith("Fern's Field Journal: 1 of 151 critters (0/")
    assert "1/" in said(cc)[-1] and "Uncommon" in said(cc)[-1]


def test_reset_each_month_and_by_hand(cc):
    """User 2026-12-05: leaderboard plugins get the monthly reset, and a reset by hand; Field Journals stay."""
    from datetime import datetime
    from types import SimpleNamespace

    june = datetime(2026, 6, 2).timestamp()  # noqa: DTZ001
    cc.JOURNAL.month = "2026-05"
    cc.JOURNAL.keepers["1"] = {"name": "Fern", "v": "1", "g": "", "catches": 3, "month": 3, "at": 1}
    cc._SETTINGS["monthly_reset"] = False
    cc.JOURNAL.turn_month(june)
    assert cc.JOURNAL.keepers["1"]["month"] == 3 and cc.JOURNAL.month == "2026-05"
    cc._SETTINGS["monthly_reset"] = True
    cc.JOURNAL.turn_month(june)
    assert cc.JOURNAL.keepers["1"]["month"] == 0 and cc.JOURNAL.hall[-1]["name"] == "Fern"
    cc.JOURNAL.keepers["1"]["month"] = 2
    cc.JOURNAL.reset_month(june)
    assert cc.JOURNAL.keepers["1"]["month"] == 0 and cc.JOURNAL.keepers["1"]["v"] == "1"  # journal kept
    added = []
    cc._menu(None, SimpleNamespace(kind="critter_catch"), lambda label, job: added.append(label))
    assert added == ["Open Critter Catch…", "Show Recap", "Reset This Month"]
    assert cc._hotkeys(SimpleNamespace(sources=[SimpleNamespace(kind="critter_catch")])) == [
        ("critter_catch:recap", "Critter Catch: Show Recap"),
        ("critter_catch:reset_month", "Critter Catch: Reset This Month")]


def test_no_visits_without_twitch(cc, monkeypatch):
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "")
    plugin_hooks.output_changed("stream", 1.0)
    cc.tick(cc._SETTINGS, 10.0)
    assert not cc.STATE.live and cc.STATE.next_at is None  # live elsewhere, not signed in to Twitch: no critters


def test_moves_are_drawn_frame_by_frame_then_the_stage_stands_still(cc, monkeypatch):
    """User 2026-12-08 "the spawn like streambridge ... with the same animation": walk-in, Jar throws one after
    another, then still."""
    s = cc._SETTINGS
    clock = [100.0]
    monkeypatch.setattr(cc.time, "monotonic", lambda: clock[0])
    source = create_source("critter_catch", "cc-1", dict(s))
    cc.spawn(s, clock[0], cc.find("Moplet"), rng=Rolls())
    cc.STATE.card = cc.card_now(s, clock[0])
    assert cc.moving()[0] == "spawn"
    seen = []
    for at in (0.6, 1.0, 1.4):
        clock[0] = 100.0 + at
        seen.append(np.asarray(source.video_frame()).copy())
    assert not np.array_equal(seen[0], seen[2])  # it walks in
    assert source.video_frame() is None  # the same frame step: nothing painted again
    clock[0] = 103.0
    assert cc.moving() == ()
    still = source.video_frame()
    assert np.asarray(still)[cc.TALL - cc.ART // 2, cc.W - cc.ART // 2, 3] > 0 and source.video_frame() is None
    cc._queue("throw", "honey", "caught", "Fern")
    cc._queue("throw", "jar", "missed", "Pal")  # waits for Fern's
    assert cc.STATE.moves[1][1] == 103.0 + cc._move_length("throw", "caught")
    for at in (0.5, 1.5, 2.0, 3.0, cc.PRE_S + 3 * 0.9 + 0.5):
        clock[0] = 103.0 + at
        frame = source.video_frame()
        assert frame is not None and np.asarray(frame).any()
    clock[0] = 103.0 + cc._move_length("throw", "caught") + 0.1
    assert cc.moving()[4] == "Pal"
    clock[0] += cc._move_length("throw", "missed")
    assert cc.moving() == ()


def test_a_critter_that_walks_off_leaves_the_stage(cc, monkeypatch):
    s = cc._SETTINGS
    clock = [50.0]
    monkeypatch.setattr(cc.time, "monotonic", lambda: clock[0])
    cc.spawn(s, clock[0], cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves = []
    cc.end(s, clock[0], "left")
    assert cc.moving()[0] == "run"
    assert cc.card_now(s, clock[0])[6] is False  # still drawn while it walks off
    clock[0] += cc._move_length("run") + 0.1
    assert cc.card_now(s, clock[0]) == () and cc.STATE.visit is None


def test_each_critter_has_its_own_call_played_once(cc):
    moplet, other = cc.find("Moplet"), next(c for c in cc.village() if c.name != "Moplet")
    one, again = cc.call_of(moplet), cc.call_of(moplet)
    assert one is again and one.dtype == np.float32 and one.shape[1] == 2 and 0.1 < np.abs(one).max() <= 0.5
    assert one.shape != cc.call_of(other).shape or not np.allclose(one, cc.call_of(other))
    assert not np.array_equal(cc.call_of(moplet, glimmer=True)[: len(one)], one)
    s = cc._SETTINGS
    source = create_source("critter_catch", "cc-1", dict(s))
    assert not source.read_block(512).any()  # nothing yet
    cc.spawn(s, 0.0, moplet, rng=Rolls())
    heard = np.concatenate([source.read_block(512) for _ in range(len(one) // 512 + 2)])
    assert np.abs(heard).max() > 0.05
    assert not source.read_block(512).any()  # once
    quiet = create_source("critter_catch", "cc-2", {**s, "spawn_sound": False})
    cc.spawn(s, 0.0, moplet, rng=Rolls())
    assert not quiet.read_block(512).any()


def test_kick_jars_throw_and_settle_on_kick(cc):
    """User 2026-12-08: Kick throws by Kick channel rewards (Root's community.KickReward, PR 1367)."""
    from types import SimpleNamespace

    settled = []
    cc.KICK_REWARDS["jar"] = SimpleNamespace(id="kj", settle=lambda ref, keep: settled.append((ref, keep)))
    s = cc._SETTINGS
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    event = StreamEvent("redeem", "kick", user="Kat", user_id="5", reward_id="kj", ref="r1")
    assert cc.heard(event, now=1.0) in ("caught", "missed", "fled")
    assert settled == [("r1", True)] and "kick:5" in cc.STATE.visit.last_throw
    assert cc._how(s, "kick").startswith('Redeem "Throw a Basket" in Kick')


def test_just_the_critter_breathes_blinks_and_calls(cc, monkeypatch):
    """User 2026-12-08 "i want it to feel alive": it breathes, looks about, blinks, and now and then calls out while
    it waits; a new picture only when its film has one."""
    s = cc._SETTINGS
    assert s.get("look", "critter") == "critter"
    clock = [70.0]
    monkeypatch.setattr(cc.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(cc, "_standing", lambda now: int(now))
    monkeypatch.setattr(cc, "_stand", lambda art, now: None)  # (its own standing loop has its own test below)
    source = create_source("critter_catch", "cc-1", dict(s))
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves = []
    cc.STATE.card = cc.card_now(s, 1.0)
    cc._standing = lambda now: 0 if now < 71 else 4
    first = np.asarray(source.video_frame()).copy()
    assert source.video_frame() is None  # the same moment: nothing painted again
    clock[0] = 71.0
    assert not np.array_equal(first, np.asarray(source.video_frame()))  # breathing
    cc.STATE.next_call = 0.0
    count = cc.STATE.call[0]
    cc.tick(s, 5.0)
    assert cc.STATE.call[0] == count + 1 and cc.STATE.moves[-1][0] == "call"


def test_waiting_it_mostly_breathes_and_once_a_round_looks_about_and_blinks(cc):
    seen = [cc._standing(i / 100) for i in range(int(cc.ROUND_S * 1000))]
    assert set(range(8)) <= set(seen) and set(range(8, 24)) <= set(seen) and max(seen) == 24
    looking, blinking = sum(8 <= i < 24 for i in seen) / len(seen), seen.count(24) / len(seen)
    assert 0.15 < looking < 0.25 and 0.015 < blinking < 0.03
    # each picture it asks for is one its film has
    film = cc.critter_stage.film("moplet")
    assert film.count("idle") == 26


def test_a_critter_with_a_standing_film_of_its_own_plays_it_as_one_loop_from_where_its_last_move_ended(cc, monkeypatch):
    # (user 2026-12-24, of eight breathing pictures shown over 2.2 s: "the idle animation, looks robotic")
    known = {"actions": [["idle", 26], ["run", 16]]}
    monkeypatch.setattr(cc.critter_stage, "info", lambda name: known)
    assert cc._stand("pilfurr", 5.0) is None  # the 26 idle pictures only
    known["actions"].append(["stand", 72])
    monkeypatch.setattr(cc.STATE, "still", 10.0)
    assert [cc._stand("pilfurr", 10.0 + i / cc.IDLE_FPS + 0.001) for i in (0, 1, 2, 71, 72)] == [0, 1, 2, 71, 0]
    assert cc._stand("pilfurr", 3.0) == 0  # (a clock behind the move's end)
    assert cc._pose(("pilfurr",), (), now=10.51).act == ("stand", 6)
    monkeypatch.setattr(cc.motion, "_light", [True])  # Light plug-in motion: every other picture
    assert [cc._stand("pilfurr", 10.0 + i / cc.IDLE_FPS + 0.001) for i in range(5)] == [0, 0, 2, 2, 4]


def test_a_rebuilt_critter_that_bolts_from_standing_turns_first(cc):
    # (user 2026-12-24: "update the running, escape and other animation for critter catch")
    pose = cc._Pose()
    cc._scurry(pose, 0.0, True)
    assert pose.act == ("look", 8) and pose.critter[0] == 0
    cc._scurry(pose, cc.TURN_S - 0.001, True)
    assert pose.act == ("look", 14)
    cc._scurry(pose, cc.TURN_S, True)
    assert pose.act == ("run", 0)
    cc._scurry(pose, 0.0)
    assert pose.act == ("run", 0)  # a flat one's look doesn't end turned: it just runs


def test_only_critter_catch_reads_a_films_standing_loop(cc):
    """(Violet 2026-12-24) Acorn Toss holds five films at once and draws no "stand": it mustn't pay for it."""
    import time

    stage = cc.critter_stage
    if not any(move == "stand" for move, _n in stage.info("pilfurr")["actions"]):
        return
    plain, whole = stage.film("pilfurr"), stage.film("pilfurr", stand=True)
    assert plain is not whole and "stand" not in plain.first and whole.count("stand") == 72
    until = time.monotonic() + 20
    while not (plain.done and whole.done) and time.monotonic() < until:
        time.sleep(0.05)
    assert len(plain.pictures) == 116 and len(whole.pictures) == 188 and plain.bytes < whole.bytes * 0.7
    stage.rest()


def test_every_moment_of_every_move_has_its_picture(cc):
    """Each move, start to end: the film has the picture asked for, and nothing leaves the stage's right edge."""
    card = (plain(), False, "A wild Moplet", "Uncommon · Moss", "uncommon", 0.5, True)
    critter = dict(cc.critter_stage.info(card[0])["actions"])
    basket = dict(cc.critter_stage.info("basket-jar")["actions"])
    used, baskets = set(), set()
    for look in ("critter", "card"):
        cc.STATE.look = look
        for kind, result in (("spawn", ""), ("call", ""), ("run", ""), ("throw", "caught"), ("throw", "missed"),
                             ("throw", "fled")):
            for i in range(int(cc._move_length(kind, result) * 60)):
                pose = cc._pose(card, (kind, i / 60, "jar", result, "Fern"), look, 0.0)
                move, picture = pose.act
                assert 0 <= picture < critter[move], (kind, i, move, picture)
                used.add(move)
                if pose.basket:
                    assert 0 <= pose.basket[5] < basket[pose.basket[4]], (kind, i, pose.basket)
                    baskets.add(pose.basket[4])
    # (a critter with a "stand" loop of its own stands by that, so its "idle" pictures are the ones never asked for)
    own = {"stand", "idle"} if "stand" in critter else set()
    assert used - own == set(critter) - own and baskets == set(basket)


def test_a_film_that_cannot_be_read_leaves_the_still_picture(cc, monkeypatch):
    s = {"look": "critter"}
    card = ("moplet", False, "A wild Moplet", "Uncommon · Moss", "uncommon", 0.5, True)
    monkeypatch.setattr(cc.critter_stage, "film", lambda *a, **k: None)
    shown = painted.Frame()(cc.paint(card, s, 0.5, (), 0.0))
    assert np.asarray(shown)[..., 3].any()
    assert not np.asarray(painted.Frame()(cc.paint(card, s, 0.5, ("throw", 3.0, "jar", "caught", "F"), 0.0)))[..., 3].max() > 200


def test_the_basket_breaks_before_the_critter_shows_again(cc):
    """User 2026-12-08: the Basket falls from the sky; on a break-out it breaks first (never flies away: user 2026-12-23), then the
    critter springs back from small; a fled one hops off only once it's back."""
    cc.spawn(cc._SETTINGS, 0.0, cc.find("Moplet"), rng=Rolls())
    card = cc.card_now(cc._SETTINGS, 1.0)
    start = cc._pose(card, ("throw", 0.05, "jar", "missed", "Fern"))
    assert start.basket[1] - cc.BASKET_H < -100  # above the stage: it comes from the sky
    out = cc.PRE_S + cc.STRUGGLE_WAIT_S + cc.STRUGGLE_S
    breaking = cc._pose(card, ("throw", out + 0.3, "jar", "fled", "Fern"))
    assert not breaking.shown  # the critter isn't out yet
    assert breaking.basket[4] == "burst" and breaking.basket[0] == start.basket[0]  # it breaks where it stands
    grown = cc._pose(card, ("throw", out + cc.BREAK_S + cc.OUT_GAP_S + 0.1, "jar", "fled", "Fern"))
    assert grown.shown and grown.basket is None and grown.critter[2] < 1  # growing
    assert grown.critter[0] == 0  # still where it was: no running off yet
    hop = cc._pose(card, ("throw", out + cc.BREAK_S + cc.OUT_GAP_S + cc.GROW_S + cc.OUT_HOLD_S + 0.3, "jar",
                          "fled", "Fern"))
    assert hop.critter[0] < 0
    names = [n for _, n in cc.cues("throw", "fled")]
    assert names.index("crack") < names.index("pop") < names.index("escape")
    assert [n for _, n in cc.cues("throw", "caught")][-1] == "caught"


def test_a_throw_plays_its_sounds_as_it_goes(cc, monkeypatch):
    s = cc._SETTINGS
    clock = [100.0]
    monkeypatch.setattr(cc.time, "monotonic", lambda: clock[0])
    source = create_source("critter_catch", "cc-1", dict(s))
    cc.spawn(s, clock[0], cc.find("Moplet"), rng=Rolls())
    for _ in range(200):  # the spawn sparkle and call, played through
        source.read_block(512)
    cc.STATE.moves = []
    cc._queue("throw", "jar", "caught", "Fern", now=clock[0])
    clock[0] += 0.01
    assert np.abs(source.read_block(512)).max() > 0.01  # the whoosh as it falls
    for _ in range(60):
        source.read_block(512)
    assert not source.read_block(512).any()  # quiet until the beam
    clock[0] += cc.FALL_S
    assert np.abs(source.read_block(512)).max() > 0.01  # the hum


def test_looking_again_makes_no_new_jar_rewards(cc, monkeypatch):
    """(Dew, build 21 idle 8 h) each look, once a second, made fresh OwnRewards that joined community._REWARDS for
    good: about 34,000 more Python objects an hour."""
    monkeypatch.setattr(community, "settings_of", lambda api, kind, defaults: dict(defaults))
    monkeypatch.setattr(cc, "tick", lambda *a: None)
    cc.look_now(object())
    before = len(community._REWARDS)
    for _ in range(5):
        cc.look_now(object())
    assert len(community._REWARDS) == before


def test_a_jar_thrown_just_before_times_up_plays_out_before_it_runs(cc):
    """(user 2026-12-19) !catch as time ran out: chat said it wandered off while the Jar still fell, then it ran."""
    s = cc._SETTINGS
    visit = cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves.clear()
    thrown = visit.ends - 0.5
    assert cc.throw(s, "twitch:1", "Fern", "jar", thrown, paid=False, rng=Rolls([0.99])) == "missed"
    cc.calls.clear()
    cc.tick(s, visit.ends + 0.1)  # time's up while the Jar is still playing: it waits
    assert visit.status == "wild" and not [m for m in cc.STATE.moves if m[0] == "run"]
    assert not any("wandered off" in line for line in said(cc))
    assert cc.throw(s, "twitch:2", "Pal", "jar", visit.ends + 0.2, paid=False) == "too late"  # no more throws
    assert any(line.startswith("Pal, too late: Moplet already wandered off") for line in said(cc))
    done = thrown + cc._move_length("throw", "missed")
    cc.tick(s, done + 0.1)
    assert visit.status == "left"
    run = [m for m in cc.STATE.moves if m[0] == "run"]
    assert run and run[0][1] >= done
    assert any("wandered off" in line for line in said(cc))


def test_a_catch_right_as_or_after_it_wanders_off_is_told_too_late_and_throws_nothing(cc):
    """(user 2026-12-19 "also if its thrown after the message or right as the message is sent")"""
    cc.STATE.live = True  # (on air: spawns are said in chat)
    s = cc._SETTINGS
    visit = cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves.clear()
    cc.calls.clear()
    assert cc.throw(s, "twitch:1", "Fern", "jar", visit.ends, paid=False) == "too late"  # as the time runs out
    lines = said(cc)
    assert visit.status == "left" and any("wandered off. Watch" in line for line in lines)
    assert any(line.startswith("Fern, too late") for line in lines)
    assert not [m for m in cc.STATE.moves if m[0] == "throw"]  # no Jar plays: it only runs off
    cc.calls.clear()
    assert cc.throw(s, "twitch:2", "Pal", "jar", visit.ends + 3, paid=False) == "too late"  # just after
    assert said(cc) == ["Pal, too late: Moplet already wandered off, so no Basket was thrown. Watch for the next visitor!"]
    assert not [m for m in cc.STATE.moves if m[0] == "throw"]
    cc.calls.clear()
    assert cc.throw(s, "twitch:3", "Ivy", "jar", visit.ends + cc.TOO_LATE_S + 1, paid=False) == "none"
    assert said(cc)[0].startswith("Ivy, no critter is wandering about")


def test_chat_says_caught_only_once_the_basket_has_played_out(cc):
    """(user 2026-12-20 "chat message shows before animation start .. chat said i caught before animation ended")"""
    s = cc._SETTINGS
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves.clear()
    cc.calls.clear()
    assert cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.0])) == "caught"
    done = 1.0 + cc._move_length("throw", "caught")
    assert said(cc, 1.0) == [] and said(cc, done - 0.1) == []  # the Basket still falls, rocks and settles
    cc.tick(s, done)
    assert said(cc, done)[0] == "Fern caught Moplet with a Basket! Field Journal: 1 of 151."
    assert said(cc, done)[1].startswith("Field Journal #001 Moplet: ")


def test_a_second_throw_is_said_after_its_own_turn_on_stage(cc):
    """Jars play one after another, so the second Keeper's result waits for both."""
    s = cc._SETTINGS
    s["first_catch_only"] = False
    s["tell_misses"], s["partner_help"] = True, False
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves.clear()
    cc.calls.clear()
    assert cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.99])) == "missed"
    assert cc.throw(s, "twitch:2", "Pal", "jar", 1.5, paid=False, rng=Rolls([0.0])) == "caught"
    first = 1.0 + cc._move_length("throw", "missed")
    second = first + cc._move_length("throw", "caught")
    assert len(said(cc, first)) == 1 and "Fern" in said(cc, first)[0]
    assert len(said(cc, second - 0.1)) == 1
    assert said(cc, second)[1].startswith("Pal caught Moplet")


def test_a_jar_that_breaks_out_and_scares_it_off_is_said_after_it_plays(cc):
    s = cc._SETTINGS
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves.clear()
    cc.calls.clear()
    assert cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.99], flee=0)) == "fled"
    assert said(cc, 1.5) == []
    assert said(cc, 1.0 + cc._move_length("throw", "fled"))[-1].endswith("scurried off into the woods.")


def test_every_critter_and_basket_has_its_stage_film(cc):
    """Every picture every move needs, small enough to ship, and none left over."""
    from sprigcast import critter_models, critter_stage

    critter_stage.info("-")
    index = {name: known for name, known in critter_stage._INDEX.items() if name != "-"}
    critter_models.info("-")
    baskets = {f"basket-{kind}" for kind in cc.BASKETS}
    assert set(index) == {n for n in critter_models._INDEX if n != "-"} | baskets
    files = {f.stem: f.stat().st_size for f in critter_stage.folder().glob("*.webm")}
    assert set(files) == set(index)
    moves = {name: dict(known["actions"]) for name, known in index.items()}
    plain_moves = {move: count for move, count in moves[plain()].items() if move != "stand"}
    for name, had in moves.items():
        had = {move: count for move, count in had.items() if move != "stand"}  # (a rebuilt critter's own, critter_catch._stand)
        assert had == (moves["basket-jar"] if name in baskets else plain_moves), name
        assert files[name] < (300 if name in baskets else 240) * 1024, f"{name}'s film is too big"
    assert sum(files.values()) < 20e6


def test_a_critter_caught_never_comes_back_on_stage(cc, monkeypatch):
    """(user 2026-12-23 "when you catch successfully the critter respawns") played through as the leaf draws it."""
    s = cc._SETTINGS
    clock = [100.0]
    monkeypatch.setattr(cc.time, "monotonic", lambda: clock[0])
    leaf = cc.CritterCatchSource("a", dict(s))
    cc.spawn(s, 100.0, cc.find("Moplet"), rng=Rolls())
    clock[0] = 103.0
    assert cc.throw(s, "twitch:1", "Fern", "jar", 103.0, paid=False, rng=Rolls([0.0])) == "caught"
    pulled_in = 103.0 + cc.FALL_S + cc.BEAM_S + cc.PULL_S + 0.05
    while clock[0] < 120.0:
        if clock[0] % 1 < 0.05:
            cc.tick(s, clock[0])
        move = cc.moving()
        if clock[0] > pulled_in and cc.STATE.card:
            assert not cc._pose(cc.STATE.card, move, "critter", clock[0]).shown, clock[0]
        clock[0] += 0.05
    assert cc.STATE.visit is None and cc.STATE.card == ()
    # and the Simulate button's catch the same
    assert leaf.simulate("youtube:chat")
    clock[0] += cc._move_length("throw", "caught") - 0.02
    card = leaf._trial.now()
    assert card and not cc._pose(card, leaf._sim_move(), "critter", clock[0]).shown
    clock[0] += 0.05
    assert leaf._trial.now() is None


def test_one_sent_by_hand_waits_for_the_last_ones_move(cc):
    s = cc._SETTINGS
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves.clear()
    cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.0]))
    assert cc.boss_command("spawn", "Pilfurr", s, 3.0) == "spawn"
    assert cc.STATE.visit.critter.name == "Moplet" and cc.STATE.moves[0][0] == "throw"  # the catch isn't cut off
    cc.calls.clear()
    assert cc.throw(s, "twitch:2", "Pal", "jar", 3.5, paid=False) == "in a basket"
    assert said(cc, 3.5) == ["Pal, Moplet is in a Basket right now. Watch the stream!"]
    done = 1.0 + cc._move_length("throw", "caught")
    cc.tick(s, done + 0.1)
    assert cc.STATE.visit.critter.name == "Pilfurr" and cc.STATE.card[0] == "pilfurr"  # drawn from its first moment


def test_one_that_some_caught_still_runs_off_when_times_up(cc):
    s = cc._SETTINGS
    s["first_catch_only"] = False
    visit = cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves.clear()
    cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.0]))
    cc.tick(s, visit.ends + 0.1)
    assert visit.status == "left" and cc.STATE.moves[-1][0] == "run" and cc.STATE.card[6] is False


def test_a_rush_of_throws_never_drops_the_one_playing(cc):
    s = cc._SETTINGS
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves.clear()
    for i in range(20):
        assert cc.throw(s, f"twitch:{i}", f"V{i}", "jar", 1.0, paid=False, rng=Rolls([0.99])) == "missed"
    assert cc.STATE.moves[0][4] == "V0" and cc.moving(1.5)[4] == "V0" and len(cc.STATE.moves) == cc.QUEUE_MOST
    assert cc.throw(s, "twitch:99", "Fern", "jar", 1.0, paid=False, rng=Rolls([0.0])) == "caught"
    assert cc.STATE.moves[-1][3:5] == ("caught", "Fern")


def test_after_a_move_it_never_starts_halfway_through_a_look(cc):
    turn = next(n for n in range(50) if cc._standing(n * cc.ROUND_S + 2.0) in range(10, 22))
    now = turn * cc.ROUND_S + 2.0
    cc.STATE.still = now - 0.05
    assert cc._standing(now) < 8


def test_the_words_over_the_stage_come_at_their_moment_and_are_never_cut_short(cc):
    card = (plain(), False, "A wild Moplet", "Common · Moss", "common", 0.5, False)
    cc.STATE.look = "card"
    for result, word in (("caught", "Caught!"), ("missed", "Broke free!"), ("fled", "It ran off!")):
        length = cc._move_length("throw", result)
        shown = [(t, pose) for t in (i / 30 for i in range(int(length * 30) + 1)) if t < length
                 if (pose := cc._pose(card, ("throw", t, "jar", result, "Fern"), "card", 0.0)).banner]
        assert {pose.banner[0] for _, pose in shown} == {word}
        assert max(pose.banner[3] / pose.banner[4] for _, pose in shown) > 0.97  # it rises away before the move ends
        if result == "fled":
            assert shown[0][1].act[0] in ("run", "look")  # (a rebuilt critter turns to go first: its "look")
            turned = cc.TURN_S if shown[0][1].act[0] == "look" else 0.0  # (its run starts that much later)
            assert min(age for _, age in shown[-1][1].dust) > 0.7 - turned  # no new dust once it's gone


def test_a_critter_still_there_never_blinks_out(cc):
    s = cc._SETTINGS
    gone = ("moplet", False, "A wild Moplet", "Uncommon · Moss", "uncommon", 0.0, False)  # its visit is over
    assert cc._pose(gone, ("call", 0.3, "", "", ""), "critter", 0.0).shown  # time ran out as it called
    end = cc._move_length("throw", "caught") - 0.1
    assert not cc._pose(gone, ("throw", end, "jar", "caught", "Fern", False)).shown  # caught for good
    assert cc._pose(gone, ("throw", end, "jar", "caught", "Fern", True)).shown  # it has another move to play yet
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc._queue("run", now=0.5)
    assert cc.moving(0.6)[5] is True


def test_too_late_is_still_said_once_it_has_run_off_the_stage(cc):
    s = cc._SETTINGS
    visit = cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves.clear()
    cc.tick(s, visit.ends + 0.1)
    cc.tick(s, visit.ends + 4.0)
    assert cc.STATE.visit is None and cc.STATE.card == ()
    assert cc.throw(s, "twitch:1", "Fern", "jar", visit.ends + 5.0, paid=False) == "too late"
    assert cc.throw(s, "twitch:1", "Fern", "jar", visit.ends + cc.TOO_LATE_S + 1, paid=False) == "none"


def test_taken_off_the_garden_with_a_critter_out_hides_its_rewards(cc, monkeypatch):
    s = cc._SETTINGS
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.open_rewards(s)
    assert cc._OPEN["jar"] is True
    told = []
    monkeypatch.setattr(community.OwnReward, "change", lambda self, **what: told.append(what))
    monkeypatch.setattr(community, "settings_of", lambda *a: None)
    cc.look_now(object())
    assert told == [{"paused": False, "enabled": False}] * 3 and cc.STATE.card == () and cc.STATE.visit is None
    cc.look_now(object())
    assert len(told) == 3  # told once


def test_the_tallest_critters_and_biggest_paws_fit_the_stage(cc):
    """Drawn as they stand and as they leap in: nothing cut off below, and the name above the antlers."""
    s = {"look": "critter"}
    for name in ("mosslow", "shellskip", "oakenhart"):
        card = (name, False, "A wild One", "Rare · Moss", "rare", 0.5, True)
        film = cc.critter_stage.film(name)
        deadline = time.time() + 10
        while not film.at("run", 15) and time.time() < deadline:
            time.sleep(0.01)
        for move in ((), ("spawn", 0.2, "", "", ""), ("run", 1.5, "", "", "")):
            alpha = np.asarray(painted.Frame()(cc.paint(card, s, 0.25, move, 0.0)))[..., 3]
            assert alpha[-1].max() < 150, (name, move)


def test_a_look_changed_as_it_walks_in_waits_for_the_next_move(cc):
    s = cc._SETTINGS
    s["look"] = "card"
    cc.tick(s, 0.0)
    cc.spawn(s, 0.5, cc.find("Moplet"), rng=Rolls())
    cc.throw(s, "twitch:1", "Fern", "jar", 0.6, paid=False, rng=Rolls([0.99]))
    s["look"] = "critter"
    cc.tick(s, 1.0)
    (_, began, *_), (_, thrown, *_) = cc.STATE.moves
    assert thrown == pytest.approx(began + cc._move_length("spawn"))  # no gap: it never blinks out between them


def test_rarer_critters_pay_more_leaves(cc):
    """User 2026-12-23: a catch pays by rarity (Common x1 .. Guardian x10), a Glimmer twice that; off: flat."""
    s = cc._SETTINGS
    common = next(c for c in cc.village() if c.rarity == "common")
    guardian = next(c for c in cc.village() if c.rarity == "guardian")
    assert cc.pays(common, False, s) == 25 and cc.pays(cc.find("Moplet"), False, s) == 50
    assert cc.pays(guardian, False, s) == 250 and cc.pays(guardian, True, s) == 500
    assert cc.pays(guardian, True, {**s, "rarer_pays_more": False}) == 25


def test_field_journal_milestones_give_titles_once(cc, monkeypatch):
    from sprigcast import chat_bot

    given = []
    monkeypatch.setattr(chat_bot, "reward", lambda key, amount, name="", why="": given.append((why, amount)) or amount)
    s = cc._SETTINGS
    keeper = cc.JOURNAL.keeper("twitch:1", "Fern")
    for c in cc.village()[:24]:
        keeper["v"] = cc._with(keeper["v"], c.num)
    critter = cc.village()[30]
    cc.spawn(s, 0.0, critter, rng=Rolls())
    assert cc.throw(s, "twitch:1", "Fern", "moon", 1.0, paid=True, rng=Rolls([0.0])) == "caught"
    lines = said(cc)
    assert any("is now a Sprout Keeper! +100 Leaves." in line for line in lines), lines
    assert ("Critter Catch milestone", 100) in given and cc.JOURNAL.keepers["twitch:1"]["title"] == "Sprout Keeper"
    assert cc.milestones(cc.JOURNAL.keepers["twitch:1"], 25) == []  # once only
    cc.command("!catch journal", "Fern", "twitch:1", False, s, 30.0)
    assert said(cc)[-1].endswith("Title: Sprout Keeper.")


def test_a_migration_brings_three_soon_with_better_rare_odds(cc):
    cc.STATE.live = True  # (on air: spawns are said in chat)
    s = {**cc._SETTINGS, "migrations": True, "migration_odds": 2}
    rng = random.Random(4)
    while cc.STATE.migration == 0:  # roll until one starts
        cc.STATE.visit = None
        cc.spawn(s, 0.0, rng=rng)
    assert cc.STATE.migration == cc.MIGRATION_SIZE - 1
    assert any("Critter Migration" in line for line in said(cc))
    cc.end(s, 10.0)
    assert 10.0 + 20 <= cc.STATE.next_at <= 10.0 + 40  # the next one comes soon
    cc.STATE.visit = None
    cc.spawn(s, 50.0, rng=rng)
    cc.STATE.visit = None
    cc.spawn(s, 90.0, rng=rng)
    assert cc.STATE.migration == 0
    cc.end(s, 100.0)  # back to the usual wait (unless a new one starts with the next visit)
    assert cc.STATE.next_at >= 100.0 + 6 * 60


def test_seasonal_critters_turn_up_more(cc, monkeypatch):
    s = cc._SETTINGS
    monkeypatch.setattr(cc, "season_type", lambda wall: "Night")
    rng = random.Random(9)
    picks = [cc.pick({**s, "uncommon_share": 0, "rare_share": 0, "guardian_share": 0}, 0, rng) for _ in range(400)]
    share = sum("Night" in c.type for c in picks) / len(picks)
    plain = [cc.pick({**s, "seasonal": False, "uncommon_share": 0, "rare_share": 0, "guardian_share": 0}, 0, rng)
             for _ in range(400)]
    assert share > 1.6 * sum("Night" in c.type for c in plain) / len(plain)
    assert cc.season_type(__import__("datetime").datetime(2026, 12, 23).timestamp()) == "Night"


def test_stream_recap_card_and_chat(cc):
    s = cc._SETTINGS
    cc.live(True, s, 0.0)
    cc.spawn(s, 1.0, cc.find("Moplet"), rng=Rolls())
    assert cc.throw(s, "twitch:1", "Fern", "moon", 2.0, paid=True, rng=Rolls([0.0])) == "caught"
    title, lines = cc.recap_lines()
    assert title == "Stream Recap" and lines[0] == "1 visit, 1 caught" and lines[1] == "Top Keepers: Fern 1"
    cc.show_recap(100.0)
    source = create_source("critter_catch", "cc-recap", dict(s))
    cc.STATE.visit = None
    cc.STATE.card = ()
    cc.STATE.moves = []
    cc.STATE.recap = (time.monotonic() + 5, title, tuple(lines))
    frame = source.video_frame()
    assert frame is not None and frame[..., 3].max() > 0  # the card is on the stage
    cc.STATE.recap = (time.monotonic() - 1, title, tuple(lines))
    frame = source.video_frame()
    assert cc.STATE.recap == ()  # its time is up: gone
    from sprigcast import critter_stage

    for timer in critter_stage._SOON:  # (the empty stage set a let-go timer; it isn't this test's business)
        timer.cancel()
    cc.live(False, s, 200.0)
    assert "Critter Catch this stream: 1 visit, 1 caught. Top Keeper: Fern." in said(cc)


def test_kept_films_stay_under_their_size_but_one_being_drawn_stays(monkeypatch):
    import time

    from sprigcast import critter_stage

    monkeypatch.setattr(critter_stage, "_FILMS", critter_stage.OrderedDict())
    monkeypatch.setattr(critter_stage, "_SOON", [])  # an earlier test's timer still running would be taken for this one

    class Kept:
        def __init__(self, used):
            self.bytes, self.used, self.done, self.pictures = 30 * 2**20, used, True, [1]

    now = time.monotonic()
    critter_stage._FILMS["old"] = Kept(now - 60)
    critter_stage._FILMS["drawn"] = Kept(now)  # drawn just now: kept even past the cap
    critter_stage._FILMS["new"] = Kept(now)
    critter_stage._trim()
    assert list(critter_stage._FILMS) == ["drawn", "new"]
    critter_stage._FILMS["drawn"].used = now - 60
    critter_stage._trim()
    assert list(critter_stage._FILMS) == ["new"]
    critter_stage._FILMS["new"].used = now - 60
    critter_stage.rest_soon(0.01)
    critter_stage._SOON[0].join(2)
    assert not critter_stage._FILMS


def test_off_air_a_critter_says_nothing_in_chat(cc):
    """Maple 2026-12-23: a test critter sent off air posted "A wild ..." in the real Twitch chat."""
    cc.spawn(cc._SETTINGS, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.end(cc._SETTINGS, 5.0)
    assert said(cc) == []


def test_films_nobody_draws_are_let_go_by_themselves(monkeypatch):
    """An Acorn Toss special's critters were kept for the rest of the stream (72 MB, measured 2026-12-24): the keeper
    lets go of a film nobody has drawn from for QUIET_S, whoever asked for it, and stops watching once it holds none."""
    import time

    from sprigcast import critter_stage

    critter_stage.rest()  # (every film: an earlier test's pretend clock can leave one "used" in the future)
    assert critter_stage.held() == 0
    for t in critter_stage._WATCH:
        t.cancel()
    critter_stage._WATCH.clear()
    monkeypatch.setattr(critter_stage, "QUIET_S", 0.4)
    film = critter_stage.film("moplet")
    end = time.monotonic() + 20
    while not film.done and time.monotonic() < end:
        time.sleep(0.05)
    assert critter_stage.held() > 0
    film.at("idle" if "idle" in film.first else next(iter(film.first)), 0)  # drawn now: it stays past the first look
    time.sleep(0.25)
    assert critter_stage.held() > 0
    end = time.monotonic() + 5
    while critter_stage.held() and time.monotonic() < end:
        time.sleep(0.05)
    assert critter_stage.held() == 0, [(k, f.done, time.monotonic() - f.used) for k, f in critter_stage._FILMS.items()] + [critter_stage._WATCH, critter_stage.QUIET_S]
    time.sleep(0.5)
    assert not (critter_stage._WATCH and critter_stage._WATCH[0].is_alive())  # nothing kept, nothing ticking


def test_critters_turn_up_at_levels_by_how_grown_they_are(cc):
    """(user 2026-12-24) "caught at different levels not just level 1": Sprouts low, Elders high, a Guardian 50."""
    rng = random.Random(3)
    for critter in cc.village():
        low, high = cc.level_range(critter)
        rolls = [cc.roll_level(critter, rng) for _ in range(40)]
        assert low <= min(rolls) and max(rolls) <= high
    sprout, elder = cc.find("Moplet"), next(c for c in cc.village() if c.stage == "Elder")
    # ("each as different levels to evolve not set one specific level") Moplet grows at 16, Mosslow at 36
    assert cc.level_range(sprout) == (2, 15) and cc.level_range(cc.find("Mosslow")) == (16, 35)
    assert cc.level_range(elder) == (36, 48) and elder.name == "Grandbough"
    assert cc.level_range(cc.find("Dandelet")) == (2, 11) and cc.level_range(cc.find("Puffpaw")) == (12, 32)
    from sprigcast import critter_growth

    by_num = {c.num: c for c in cc.village()}
    for num, at in critter_growth.GROWS.items():  # a wild one is never past its own growing, nor under the last
        grown = by_num[num + 1]
        assert cc.level_range(by_num[num])[1] == at - 1 and cc.level_range(grown)[0] == at
        assert (by_num[num].stage, grown.stage) in (("Sprout", "Bloomed"), ("Bloomed", "Elder"))
    assert all(low <= high for low, high in map(cc.level_range, cc.village()))
    assert cc.level_range(next(c for c in cc.village() if c.rarity == "guardian")) == (50, 50)
    many = [cc.roll_level(elder, rng) for _ in range(2000)]
    assert sum(v < 43 for v in many) > sum(v >= 43 for v in many) * 2  # high levels are the finds
    s = {**cc._SETTINGS, "levels": True}
    cc.STATE.live = True
    visit = cc.spawn(s, 0.0, sprout, rng=random.Random(2))
    assert 2 <= visit.level <= 15
    assert cc.card_now(s, 1.0)[3].endswith(f" · Lv {visit.level}")
    assert f"(Uncommon, Lv {visit.level})" in said(cc)[-1]
    assert cc.extension_view(1.0, 1000.0, s)["level"] == visit.level
    assert "levels" not in cc.CritterCatchSource.defaults  # (user 2026-12-24 "Levels should be set n can't change")
    shown = [k for _title, keys in cc.CritterCatchSource.cards + cc.CritterCatchSource.steps for k in keys]
    assert "levels" not in shown


def test_a_higher_level_is_harder_and_a_better_basket_helps(cc):
    """"some are easier to catch with the basic, while other are harder ... not impossible but harder and would
    need to use a better basket": each level over a Basket's comfort takes 3% off, never under a quarter."""
    s = {**cc._SETTINGS, "levels": True}
    elder = next(c for c in cc.village() if c.stage == "Elder")  # rate 15
    assert cc.chance(elder, "jar", False, s, 15) == 15.0  # at its comfort: as before
    assert cc.chance(elder, "jar", False, s, 30) == pytest.approx(15 * 0.55, abs=0.06)
    assert cc.chance(elder, "jar", False, s, 45) == pytest.approx(15 * 0.25, abs=0.06)  # the floor: never impossible
    assert cc.chance(elder, "honey", False, s, 30) == 22.5  # the Honey Basket holds 30 with no trouble
    assert cc.chance(elder, "honey", False, s, 45) == pytest.approx(22.5 * 0.55, abs=0.06)
    assert cc.chance(elder, "moon", False, s, 45) == 37.5  # the Moon Basket holds any
    assert cc.chance(elder, "jar", False, s, 45) < cc.chance(elder, "honey", False, s, 45) < cc.chance(elder, "moon", False, s, 45)
    assert cc.chance(elder, "jar", False, {**s, "levels": False}, 45) == 15.0  # off: today's odds
    guardian = next(c for c in cc.village() if c.rarity == "guardian")
    assert cc.chance(guardian, "jar", False, s, 50) >= 1.0
    sprout = cc.find("Moplet")
    assert cc.chance(sprout, "jar", False, s, 15) == cc.chance(sprout, "jar", False, s, 2) == 35.0  # Moplet is always easy


def test_a_catch_keeps_its_level_and_a_stronger_one_can_be_caught_again(cc):
    s = {**cc._SETTINGS, "levels": True}
    heard = []
    cc.ON_CATCH.append(lambda *a: heard.append(a))
    cc.ON_CATCH.append(lambda *a: 1 / 0)  # another part's trouble never loses the catch
    try:
        moplet = cc.find("Moplet")
        cc.spawn(s, 0.0, moplet).level = 5
        assert cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=True, rng=Rolls([0.0])) == "caught"
        assert "Fern caught Moplet Lv 5 with a Basket!" in " ".join(said(cc))
        assert cc.kept_level(cc.JOURNAL.keepers["twitch:1"], moplet.num) == 5
        assert heard == [("twitch:1", "Fern", moplet, False, 5)]
        cc.STATE = cc.State()
        cc.spawn(s, 100.0, moplet).level = 4  # no stronger than theirs: it's in their Field Journal
        assert cc.throw(s, "twitch:1", "Fern", "jar", 101.0, paid=True, rng=Rolls([0.0])) == "have it"
        cc.STATE = cc.State()
        cc.spawn(s, 200.0, moplet).level = 9  # a stronger one: worth a Basket, the count stays
        assert cc.throw(s, "twitch:1", "Fern", "jar", 201.0, paid=True, rng=Rolls([0.0])) == "caught"
        keeper = cc.JOURNAL.keepers["twitch:1"]
        assert cc.kept_level(keeper, moplet.num) == 9 and cc.JOURNAL.count(keeper) == 1
        assert heard[-1][-1] == 9
        assert cc.Journal(cc.JOURNAL.path).keepers["twitch:1"]["lv"] == {str(moplet.num): 9}  # saved
    finally:
        cc.ON_CATCH.clear()


class Dice(random.Random):
    """Partner moves with chosen luck: no swing, and the wild critter hits back only when asked."""

    def __init__(self, back=False):
        super().__init__(3)
        self.back = back

    def uniform(self, a, b):
        return 0.0

    def randrange(self, *args, **kwargs):
        return 0 if self.back else 1


@pytest.fixture
def team(cc, tmp_path, monkeypatch):
    """Viewers' partners in a file of their own: Fern's Cinderpup (Ember, strong against Moss), Pal's small Moplet."""
    from sprigcast import partners

    book = partners.Partners(tmp_path / "partners.json")
    monkeypatch.setattr(cc.partners, "PARTNERS", book)
    monkeypatch.setattr(cc.partners, "earn", lambda *a: 0, raising=False)
    for key, name, critter, level in (("twitch:1", "Fern", "Cinderpup", 14), ("twitch:2", "Pal", "Moplet", 3)):
        num = cc.find(critter).num
        book.give(key, name, num, False, level)
        book.switch(key, name, num, False)
    return book


def test_a_partner_wears_the_wild_critter_down_and_every_basket_works_better(cc, team):
    """User 2026-12-25: "have level n other things in play, moveset and also how to catch ... a true partner
    critter". Lower health: a better chance, up to twice at a sliver; viewers never knock it out."""
    s = cc._SETTINGS
    cc.STATE.live = True
    wild = cc.find("Seedlet")  # Moss, rate 45 or so
    visit = cc.spawn(s, 0.0, wild, rng=Rolls())
    full = visit.health_max
    assert visit.health == full == cc.critter_battle.stats_at(wild.num, visit.level or 1)[0] and cc.worn(visit) == 0.0
    plain = cc.chance(wild, "jar", False, s, 0, cc.worn(visit))
    assert cc.send_partner(s, "twitch:1", "Fern", 5.0, rng=Dice())[0] == "helped"
    took = full - visit.health
    assert took > 0 and visit.helpers == {"twitch:1": took}
    assert plain < cc.chance(wild, "jar", False, s, 0, cc.worn(visit)) < plain * 2
    # the move itself isn't said unless asked (Say Partner Moves In Chat); who struck first always is
    assert said(cc)[1:] == ["Fern's Cinderpup struck first! Only Fern can throw for the next 8s."]
    # the same viewer's partner needs a breath; then it goes again, and again: never under the sliver
    assert cc.send_partner(s, "twitch:1", "Fern", 6.0, rng=Dice())[0] == "cooldown"
    assert "catching its breath" in said(cc)[-1] and visit.health == full - took
    now = 5.0
    while visit.health > cc.sliver(full):
        now += cc.HELP_EVERY_S
        visit.ends = now + 60  # (it would have wandered off by now)
        result = cc.send_partner(s, "twitch:1", "Fern", now, rng=Dice())[0]
    assert result == "worn" and visit.health == cc.sliver(full) >= 1 and cc.worn(visit) == 1.0
    assert said(cc)[-1] == "Seedlet is worn out! Every Basket works twice as well now."
    assert cc.chance(wild, "jar", False, s, 0, cc.worn(visit)) == min(90.0, plain * 2)
    now += cc.HELP_EVERY_S
    assert cc.send_partner(s, "twitch:1", "Fern", now, rng=Dice())[0] == "worn" and visit.health == cc.sliver(full)
    assert said(cc).count("Seedlet is worn out! Every Basket works twice as well now.") == 1  # said once
    # a Basket's roll uses the better chance: a roll that misses a fresh one lands now
    assert plain < 70 < cc.chance(wild, "jar", False, s, 0, 1.0)
    assert cc.throw(s, "twitch:2", "Pal", "jar", now + 1, paid=True, rng=Rolls([0.70])) == "caught"


def test_a_type_that_is_strong_takes_more_health_and_the_shared_sums_decide(cc, team):
    s = cc._SETTINGS
    wild = cc.find("Seedlet")
    hits = {}
    for key, name in (("twitch:1", "Fern"), ("twitch:2", "Pal")):
        visit = cc.spawn(s, 0.0, wild, rng=Rolls())
        visit.level = 6
        visit.health = visit.health_max = cc.critter_battle.stats_at(wild.num, 6)[0]
        cc.send_partner(s, key, name, 1.0, rng=Dice())
        hits[name] = visit.health_max - visit.health
        cc.STATE.visit = None
    num, _g, level = team.partner("twitch:1")
    mine, theirs = cc.critter_battle.stats_at(num, level), cc.critter_battle.stats_at(wild.num, 6)
    best = max(cc.critter_battle.damage(m, level, mine[1], theirs[2], "Ember", wild.type)
               for m in cc.critter_battle.moves_at(num, level))
    assert hits["Fern"] == best > hits["Pal"] >= 1


def test_the_wild_critter_hits_back_and_a_knocked_out_partner_sits_out_that_visit(cc, team):
    s = cc._SETTINGS
    cc.STATE.live = True
    strong = next(c for c in cc.village() if c.rarity == "guardian")
    visit = cc.spawn(s, 0.0, strong, rng=Rolls())
    from sprigcast import critter_items

    hurt = critter_items.of("twitch:2", *cc.partners.PARTNERS.partner("twitch:2")[:2])
    critter_items.set_health(hurt, 0.21)  # (hurt from before, whatever the shared numbers are: it's kept now)
    result, text = cc.send_partner(s, "twitch:2", "Pal", 1.0, rng=Dice(back=True))
    assert result == "helped" and "hit back with" in text and "sits out the rest of this visit" in text
    assert visit.out == {"twitch:2"} and text in said(cc)  # a knock-out is always said
    assert cc.send_partner(s, "twitch:2", "Pal", 40.0, rng=Dice())[0] == "out"
    assert "sits out this visit" in said(cc)[-1]
    assert cc.send_partner(s, "twitch:1", "Fern", 40.0, rng=Dice())[0] == "helped"  # someone else's still can
    assert cc.throw(s, "twitch:2", "Pal", "jar", 41.0, paid=True, rng=Rolls([0.999])) == "missed"  # and Pal can throw
    cc.STATE.visit = None
    cc.STATE.moves = []
    cc.spawn(s, 500.0, cc.find("Seedlet"), rng=Rolls())
    assert cc.send_partner(s, "twitch:2", "Pal", 501.0, rng=Dice())[0] == "out"  # still hurt: it's kept now
    assert "too hurt to fight" in said(cc)[-1]
    critter_items.set_health(hurt, 1.0)  # healed (with time, or an item)
    assert cc.send_partner(s, "twitch:2", "Pal", 502.0, rng=Dice())[0] == "helped"  # back in


def test_sending_a_partner_needs_one_a_wild_critter_and_the_setting(cc, team):
    s = cc._SETTINGS
    assert cc.command("!catch send", "Fern", "twitch:1", False, s, 1.0) == "none"
    cc.spawn(s, 2.0, cc.find("Seedlet"), rng=Rolls())
    assert cc.command("!catch send", "Juniper", "twitch:9", False, s, 3.0) == "no partner"
    assert "Pick one with !starter" in said(cc)[-1]
    assert cc.throw(s, "twitch:9", "Juniper", "jar", 3.0, paid=True, rng=Rolls([0.0])) == "caught"  # no partner needed
    cc.spawn(s, 400.0, cc.find("Seedlet"), rng=Rolls())
    assert cc.command("!catch send", "Fern", "twitch:1", False, {**s, "partner_help": False}, 401.0) == "off"
    assert cc.STATE.visit.health == cc.STATE.visit.health_max
    assert cc.card_now({**s, "partner_help": False}, 401.0)[7:] == ()  # and no health bar is drawn
    assert cc.command("!catch send", "Fern", "twitch:1", False, s, 402.0) in ("helped", "worn")
    card = cc.card_now(s, 404.0)  # (once its strike has landed)
    assert 0 < card[7] < 1 and card[8] is True and card[9] == ("Moss",)
    view = cc.extension_view(402.5, 0.0, s)
    assert view["types"] == ["Moss"] and view["health"] == [cc.STATE.visit.health, cc.STATE.visit.health_max]
    assert cc.extension_help(s, "twitch:1", "Fern", 403.0) == "Cinderpup is catching its breath."
    assert cc.extension_help(s, "twitch:9", "Juniper", 403.0) == "Pick a partner critter first."
    struck = cc.extension_help(s, "twitch:2", "Pal", 403.0)
    assert struck.startswith("Moplet struck") and len(struck) <= 60
    longest = max(len(cc.community.words(line, partner="Glimmer Thunderquill", health=100))
                  for line in (*cc.HELP_SAYS.values(), cc.HELP_SAYS_BACK))
    assert longest <= 60  # (Heather) one toast in the extension's panel
    assert "health" not in cc.extension_view(402.5, 0.0, {**s, "partner_help": False})


def test_every_moment_of_a_partners_move_has_its_pictures_and_baskets_never_wait_behind_partners(cc, team):
    s = cc._SETTINGS
    cc.STATE.look = "card"
    visit = cc.spawn(s, 0.0, cc.find("Seedlet"), rng=Rolls())
    start = cc._move_length("spawn") + 1.0
    cc.moving(start)
    cc.send_partner(s, "twitch:2", "Pal", start, rng=Dice(back=True))
    kind, begun, told, result, keeper = cc.STATE.moves[-1]
    assert kind == "help" and begun == start and keeper == "Pal's Moplet" and "back" in result
    wild, partner = dict(cc.critter_stage.info("seedlet")["actions"]), dict(cc.critter_stage.info("moplet")["actions"])
    card = cc.card_now(s, start)
    length = cc._move_length("help", result)
    seen = set()
    for i in range(int(length * 60)):
        pose = cc._pose(card, ("help", i / 60, told, result, keeper), "card", 0.0)
        assert pose.shown and 0 <= pose.act[1] < wild[pose.act[0]], (i, pose.act)
        art, _g, x, _dy, act, op, _right, _squash = pose.partner
        assert art == "moplet" and 0 <= act[1] < partner[act[0]] and 0 <= op <= 1, (i, act)
        assert -cc.FIELD_W + cc.ART * 0.1 <= cc._spot(card)[0] + x - cc.W <= 0  # inside the stage's field
        seen.add((pose.act[0], act[0]))
    assert {("alarm", "call"), ("call", "alarm")} <= seen and any(a == "run" for _w, a in seen)
    assert np.asarray(painted.Frame()(cc.paint(card, {**s, "look": "card"}, 0.5,
                                               ("help", cc.HELP_HIT_S + 0.1, told, result, keeper), 0.0)))[..., 3].any()
    assert [c[1] for c in cc.cues("help", "hit back out")] == ["whoosh", "thud", "angry", "thud", "pop"]
    # more partners while moves wait: their damage counts, but they aren't drawn, so a Basket is never held up
    before = visit.health
    team.give("twitch:5", "Wren", cc.find("Cinderpup").num, False, 10)
    team.switch("twitch:5", "Wren", cc.find("Cinderpup").num, False)
    cc._queue("call", now=start)
    cc.send_partner(s, "twitch:5", "Wren", start, rng=Dice())
    assert visit.health < before and [m[0] for m in cc.STATE.moves].count("help") == 1


def test_helping_pays_even_when_someone_elses_basket_lands(cc, team, monkeypatch):
    """User 2026-12-25: "So the person who attacks first might lose the chance to catch it?" They are named and
    earn half the catch's points."""
    from sprigcast import chat_bot

    paid = []
    monkeypatch.setattr(chat_bot, "reward", lambda key, amount, name="", why="": paid.append((key, amount, name, why)) or amount)
    s = cc._SETTINGS
    cc.STATE.live = True
    wild = cc.find("Seedlet")
    cc.spawn(s, 0.0, wild, rng=Rolls())
    cc.send_partner(s, "twitch:1", "Fern", 1.0, rng=Dice())
    cc.send_partner(s, "twitch:2", "Pal", 2.0, rng=Dice())
    assert cc.throw(s, "twitch:2", "Pal", "jar", 30.0, paid=True, rng=Rolls([0.0])) == "caught"
    whole = cc.pays(wild, False, s)
    assert ("twitch:2", whole, "Pal", "Critter Catch") in paid  # the catcher: the catch, not a helper's share too
    assert [p for p in paid if p[3] == "Critter Catch assist"] == [("twitch:1", max(1, round(whole / 2)), "Fern", "Critter Catch assist")]
    caught = next(line for line in said(cc) if "Pal caught Seedlet" in line)
    assert caught.endswith(" With help from Fern's Cinderpup.")


def test_the_first_attacker_throws_first_and_baskets_thrown_meanwhile_wait_in_line(cc, team, monkeypatch):
    """User 2026-12-25: "Yea first attacker gets a few seconds first", then "check whose throw comes in first and
    que them if the first fails"."""
    s = cc._SETTINGS
    cc.STATE.live = True
    settled = []
    monkeypatch.setattr(community.OwnReward, "settle", lambda self, ref, thrown: settled.append((ref, thrown)))
    visit = cc.spawn(s, 0.0, cc.find("Seedlet"), rng=Rolls())
    visit.ends = 12.0  # about to wander off
    cc.send_partner(s, "twitch:1", "Fern", 10.0, rng=Dice())
    until = 10.0 + cc.HELP_HIT_S + cc.FIRST_S
    assert visit.first == ("twitch:1", "Fern", until) and visit.ends == until  # it waits for them
    assert said(cc, 10.0 + cc.HELP_HIT_S - 0.01) == [said(cc, 0)[0]]  # said when the strike lands, not before
    assert said(cc, 10.0 + cc.HELP_HIT_S)[-1] == "Fern's Cinderpup struck first! Only Fern can throw for the next 8s."
    visit.ends = 100.0
    cc.send_partner(s, "twitch:2", "Pal", 11.0, rng=Dice())  # others' partners can still help
    assert visit.first[0] == "twitch:1" and len(visit.helpers) == 2
    # two Baskets come in meanwhile: they wait in line, in that order, and nothing is rolled or settled yet
    pal = StreamEvent("redeem", "twitch", user="Pal", user_id="2", reward_id="jar", ref="r-pal")
    wren = StreamEvent("redeem", "twitch", user="Wren", user_id="5", reward_id="honey", ref="r-wren")
    assert cc.heard(pal, now=12.0) == "queued" and cc.heard(wren, now=12.2) == "queued"
    assert "Your Basket is in line and goes right after" in said(cc, 12.0)[-2] and settled == []
    assert [row[2] for row in visit.waiting] == ["Pal", "Wren"] and not any(m[0] == "throw" for m in cc.STATE.moves)
    again = StreamEvent("redeem", "twitch", user="Pal", user_id="2", reward_id="jar", ref="r-pal2")
    assert cc.heard(again, now=12.4) == "first" and settled == [("r-pal2", False)]  # one place in line each
    view = cc.extension_view(12.5, 1000.0, s)
    assert view["first"] == ["Fern", int(1000.0 + until - 12.5), "1"]
    # the first attacker's Basket fails: the line goes at once, first come first
    monkeypatch.setattr(cc.random, "random", lambda: 0.999)
    assert cc.throw(s, "twitch:1", "Fern", "jar", 13.0, paid=True, rng=Rolls([0.999, 0.999, 0.0])) == "missed"
    assert visit.waiting == [] and settled[1:] == [("r-pal", True), ("r-wren", True)]
    throws = [(m[4], m[3]) for m in cc.STATE.moves if m[0] == "throw"]
    assert throws == [("Fern", "missed"), ("Pal", "missed"), ("Wren", "caught")]  # played in the order they came in
    assert visit.caught_by == ["Wren"]


def test_the_line_also_goes_when_the_first_attackers_time_is_up_and_is_given_back_if_they_catch_it(cc, team, monkeypatch):
    s = cc._SETTINGS
    settled = []
    monkeypatch.setattr(community.OwnReward, "settle", lambda self, ref, thrown: settled.append((ref, thrown)))
    monkeypatch.setattr(cc, "live_for_viewers", lambda: "twitch")
    visit = cc.spawn(s, 0.0, cc.find("Seedlet"), rng=Rolls())
    cc.send_partner(s, "twitch:1", "Fern", 10.0, rng=Dice())
    pal = StreamEvent("redeem", "twitch", user="Pal", user_id="2", reward_id="jar", ref="r-pal")
    assert cc.heard(pal, now=11.0) == "queued"
    monkeypatch.setattr(cc.random, "random", lambda: 0.0)
    cc.tick(s, visit.first[2] - 0.5)
    assert visit.waiting and settled == []  # still Fern's time
    cc.tick(s, visit.first[2] + 0.1)  # Fern never threw: the line goes by itself
    assert visit.waiting == [] and settled == [("r-pal", True)] and visit.caught_by == ["Pal"]
    # another visit: the first attacker catches it, so the Basket in line is given back
    cc.STATE.visit, cc.STATE.moves = None, []
    del settled[:]
    visit = cc.spawn(s, 500.0, cc.find("Mushmop"), rng=Rolls())
    cc.send_partner(s, "twitch:1", "Fern", 510.0, rng=Dice())
    assert cc.heard(StreamEvent("redeem", "twitch", user="Pal", user_id="2", reward_id="jar", ref="r2"), now=511.0) == "queued"
    assert cc.throw(s, "twitch:1", "Fern", "jar", 512.0, paid=True, rng=Rolls([0.0])) == "caught"
    assert settled == [("r2", False)] and any("Your points are back" in line for line in said(cc))


def test_health_shows_once_it_has_arrived_and_drops_when_the_strike_lands(cc, team):
    """User 2026-12-25: "when spawn the life shows before its spawn, and when attack the life goes down before
    being attack"."""
    s = cc._SETTINGS
    for look in ("card", "critter"):
        cc.STATE.visit, cc.STATE.moves = None, []
        cc.STATE.look = look
        visit = cc.spawn(s, 0.0, cc.find("Seedlet"), rng=Rolls())
        card = cc.card_now(s, 0.0)
        arriving = cc._move_length("spawn")
        for i in range(int(arriving * 30)):
            pose = cc._pose(card, ("spawn", i / 30, "", "", ""), look, 0.0)
            assert pose.health <= pose.plate, (look, i)  # never before its name plate (none at all while it walks in)
        assert cc._pose(card, ("spawn", 0.2, "", "", ""), look, 0.0).health == 0.0
        start = arriving + 1.0
        cc.moving(start)
        cc.send_partner(s, "twitch:1", "Fern", start, rng=Dice())
        took = visit.health_max - visit.health
        assert took > 0 and cc.health_shown(visit, start) == 1.0  # sent, not landed: the bar is still full
        assert cc.card_now(s, start + cc.HELP_HIT_S - 0.01)[7:9] == (1.0, False)
        halfway = cc.health_shown(visit, start + cc.HELP_HIT_S + cc.HEALTH_DROP_S / 2)
        after = cc.health_shown(visit, start + cc.HELP_HIT_S + cc.HEALTH_DROP_S)
        assert after == round(visit.health / visit.health_max, 3) < halfway < 1.0  # it slides down as it lands
        assert cc.card_now(s, start + 5.0)[7:9] == (after, True)


def test_critters_links_the_guide_once_even_with_chat_walkers_on(cc, monkeypatch):
    monkeypatch.setattr(cc.partners, "_GUIDED", {})
    s = cc._SETTINGS
    cc.STATE.live = False
    assert cc.command("!critters", "Fern", "twitch:1", False, s, 0.0) == ""
    cc.STATE.live = True
    assert cc.command("!critters moplet", "Fern", "twitch:1", False, s, 0.0) == "guide"
    assert said(cc)[-1].endswith("/critters/moplet")
    assert cc.command("!critters moplet", "Fern", "twitch:1", False, s, 0.0) == ""  # the other leaf's turn: said once


def test_a_viewer_picks_a_starter_before_they_can_catch(cc, monkeypatch, tmp_path):
    """(user 2026-12-25) "they have to pick there starters first before they can start catching": no Basket is
    thrown and nothing is spent until then; !starter is answered here too, so it works without Chat Walkers."""
    from sprigcast import acorn_extras, partners

    monkeypatch.setattr(cc, "no_starter", cc.starter_needed)
    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(tmp_path / "partners.json"))
    monkeypatch.setattr(acorn_extras, "_file", lambda: tmp_path / "pouch.json")
    monkeypatch.setattr(acorn_extras, "_DATA", {})
    said = []
    monkeypatch.setattr(cc, "_say", lambda settings, text, place="twitch": said.append(text))
    settings = dict(cc._SETTINGS)
    cc.STATE.live = True
    cc.spawn(settings, 0.0)
    assert cc.throw(settings, "twitch:1", "Fern", "jar", 1.0, False) == "no starter"
    assert "pick your starter critter before you catch: Moplet, Cinderpup, Puddlepip" in said[-1]
    assert cc.STATE.visit.status == "wild" and "twitch:1" not in cc.STATE.visit.keys
    assert not [move for move in cc.STATE.moves if move[0] == "throw"]
    # Bits can't be given back: that Basket waits in their Pouch, and is thrown once they have a starter
    assert cc.extension_throw(settings, "twitch:1", "Fern", 2.0, bits=50).startswith("Your Basket is saved. Pick your")
    assert acorn_extras.pouch("twitch:1").get(cc.SAVED_ITEM) == 1
    assert cc.extension_throw(settings, "twitch:1", "Fern", 2.5) == "Pick your starter critter first, then catch."
    assert acorn_extras.pouch("twitch:1").get(cc.SAVED_ITEM) == 1
    assert len(cc.EXTENSION_SAYS["no starter"]) <= 60 and "no starter" in cc.NO_THROW
    assert cc.extension_view(3.0, 1000.0, settings)["starter"] is True
    assert cc.throw(settings, "test:1", "Streamer", "jar", 3.0, False) != "no starter"  # the streamer's own test throw

    cc.STATE = cc.State()
    cc.STATE.live = True
    cc.spawn(settings, 100.0)
    assert cc.command("!starter", "Fern", "twitch:1", False, settings, 100.0) == "starter"
    assert "Moplet, Cinderpup, Puddlepip" in said[-1]
    assert cc.command("!starter cinderpup", "Fern", "twitch:1", False, settings, 101.0) == "starter"
    assert "picked Cinderpup" in said[-1] and partners.PARTNERS.partner("twitch:1")[0] == 4
    assert cc.command("!starter cinderpup", "Fern", "twitch:1", False, settings, 101.5) == ""  # (Chat Walkers heard it too)
    assert cc.throw(settings, "twitch:1", "Fern", "jar", 102.0, False) in ("caught", "missed", "fled")


def test_everyone_starts_as_new_once_and_a_copy_is_kept(cc, tmp_path):
    """(user 2026-12-25) "reset all captures for the new update as well so they all start as new", "so all my viewers
    reset to none caught": once per file; what is caught afterwards stays."""
    import json

    from sprigcast import partners

    old = {"month": "2026-12", "keepers": {"twitch:11": {"name": "Fern", "v": "6", "g": "2", "catches": 3, "month": 3},
                                           "youtube:UCx": {"name": "Bo", "v": "2", "g": "", "catches": 1, "month": 1}},
           "guardians": 2, "hall": [{"month": "2026-11", "name": "Fern", "catches": 9}]}
    path = tmp_path / "accounts" / "critter-catch.json"
    community.save_json(path, old)
    journal = cc.Journal(path)
    assert journal.keepers == {} and journal.guardians == 0 and journal.hall == old["hall"]
    assert json.loads((path.parent / "critter-catch.json.before-season-2").read_text("utf-8")) == old
    community.finish_saves()
    assert json.loads(path.read_text("utf-8"))["season"] == community.SEASON
    assert json.loads((path.parent / "extension-forget.json").read_text("utf-8")) == {"ids": ["11"]}

    journal.keepers["twitch:11"] = {"name": "Fern", "v": "2", "g": "", "catches": 1, "month": 1}
    journal.save()
    assert cc.Journal(path).keepers["twitch:11"]["v"] == "2"  # never again: what is caught now stays

    mates = tmp_path / "accounts" / "critter-partners.json"
    community.save_json(mates, {"viewers": {"twitch:12": {"name": "Ash", "now": "4", "own": {"4": 900}}}, "carried": False})
    book = partners.Partners(mates)
    assert book.partner("twitch:12") is None and book.carried  # old walker picks never come back as partners either
    assert (mates.parent / "critter-partners.json.before-season-2").exists()
    assert json.loads((mates.parent / "extension-forget.json").read_text("utf-8")) == {"ids": ["11", "12"]}
    book.choose_starter("twitch:12", "Ash", 1)
    again = partners.Partners(mates)
    assert again.partner("twitch:12")[0] == 1
    again.reload(mates)
    assert again.partner("twitch:12")[0] == 1


def test_no_copy_no_wipe(cc, tmp_path, monkeypatch):
    """(Fennel) When the copy of an old file can't be made, the file is left as it is: everyone still starts as new
    on screen, nothing is saved over it, and the next start tries again."""
    import json

    from sprigcast import partners

    old = {"keepers": {"twitch:11": {"name": "Fern", "v": "6", "g": "", "catches": 2, "month": 2}}}
    path = tmp_path / "critter-catch.json"
    community.save_json(path, old)
    mates = tmp_path / "critter-partners.json"
    community.save_json(mates, {"viewers": {"twitch:12": {"name": "Ash", "now": "4", "own": {"4": 900}}}})
    monkeypatch.setattr(community, "keep_copy", lambda path: False)
    journal = cc.Journal(path)
    journal.keepers["twitch:11"] = {"name": "Fern", "v": "2", "g": "", "catches": 1, "month": 1}
    journal.save()
    book = partners.Partners(mates)
    assert book.partner("twitch:12") is None
    book.choose_starter("twitch:12", "Ash", 1)
    book.flush()
    community.finish_saves()
    assert json.loads(path.read_text("utf-8")) == old and not (tmp_path / "extension-forget.json").exists()
    assert "twitch:12" in json.loads(mates.read_text("utf-8"))["viewers"] and "season" not in mates.read_text("utf-8")
    monkeypatch.undo()
    assert cc.Journal(path).keepers == {} and (tmp_path / "critter-catch.json.before-season-2").exists()

    # back on an older build for a while (it saves without "season"), then updated again: a second copy beside the first
    again = {"keepers": {"twitch:11": {"name": "Fern", "v": "e", "g": "", "catches": 3, "month": 3}}}
    community.save_json(path, again)
    journal = cc.Journal(path)
    assert journal.keepers == {} and journal.path == path
    assert json.loads((tmp_path / "critter-catch.json.before-season-2").read_text("utf-8")) == old
    assert json.loads((tmp_path / "critter-catch.json.before-season-2-b").read_text("utf-8")) == again
    community.finish_saves()
    assert json.loads(path.read_text("utf-8"))["season"] == community.SEASON


def test_a_film_is_kept_at_the_size_it_is_drawn(cc, monkeypatch):
    """(Hemlock 2026-12-25: up to 208 MB on air) A small leaf keeps its films small: a quarter of the memory at half
    size, drawn in the same place at the same size."""
    import time

    from sprigcast import critter_stage

    monkeypatch.setattr(critter_stage, "_FILMS", critter_stage.OrderedDict())
    monkeypatch.setattr(critter_stage, "_WEAK", [False])
    assert [critter_stage.shrink_for(d) for d in (0.2, 0.49, 0.7, 0.8, 1.1)] == [0.375, 0.5, 0.75, 1.0, 1.0]
    monkeypatch.setattr(critter_stage, "_WEAK", [True])  # a weak or older PC: never above half size
    assert [critter_stage.shrink_for(d) for d in (0.2, 0.49, 0.7, 1.1)] == [0.375, 0.5, 0.5, 0.5]
    monkeypatch.setattr(critter_stage, "_WEAK", [False])

    def read(shrink):
        film = critter_stage.film("moplet", False, False, shrink)
        until = time.monotonic() + 30
        while not film.done and time.monotonic() < until:
            time.sleep(0.02)
        return film

    whole, half = read(1.0), read(0.5)
    assert whole is not half and half.shrink == 0.5 and len(half.pictures) == len(whole.pictures)
    assert half.bytes < whole.bytes * 0.36
    for (big, x, y), (small, sx, sy) in zip(whole.pictures, half.pictures):
        # the same picture: cut on a grid of 8 around the full-size one, whole pixels at half size
        assert sx <= x and sy <= y and sx + small.width() / 0.5 >= x + big.width()
        assert sy + small.height() / 0.5 >= y + big.height() and x - sx < 8 and y - sy < 8
    critter_stage.rest(0)


def test_a_falling_basket_fades_in_at_the_top_never_cut_off(cc):
    """(Thyme 2026-12-26, checking every Test frame by frame: the Woven Basket starts above the stage and showed cut
    at the top of its box.) While it comes down, the top edge of the stage is clear and it fades in below."""
    import time

    import numpy as np

    from sprigcast import critter_stage

    critter = next(c for c in cc.village() if c.art == "moplet")
    card = ("moplet", False, f"A wild {critter.name}", "Common", critter.rarity, 0.6, True)
    settings = dict(cc.CritterCatchSource.defaults)
    film = critter_stage.film("basket-jar", shrink=critter_stage.shrink_for(cc.BASKET_UNIT))
    until = time.monotonic() + 30
    while film is not None and not film.done and time.monotonic() < until:
        time.sleep(0.02)
    for at in (0.05, 0.15, 0.25):
        pose = cc._pose(card, ("throw", at, "jar", "caught", "Fern"), "card", 3.0)
        assert pose.sky
        image = cc.paint(card, settings, 1.0, ("throw", at, "jar", "caught", "Fern"), 3.0)
        alpha = np.asarray(painted.Frame()(image))[..., 3]
        assert alpha[0].max() <= 8  # all but nothing on the top edge
        if at == 0.15:
            assert alpha[int(cc.SKY_FADE) + 4].any()  # ...and the Basket is there below it
    assert not cc._pose(card, ("throw", cc.FALL_S + 0.1, "jar", "caught", "Fern"), "card", 3.0).sky
    critter_stage.rest(0)


def test_a_typed_catch_is_told_where_rewards_throw_the_baskets(cc, monkeypatch, caplog):
    """(Dew's overnight check, build 18) Nothing said why !catch was quiet: on Twitch with no critter about, and on
    Kick at all. Once per viewer in a while, on air only, and never where throwing is off altogether."""
    s = cc._SETTINGS
    cc.STATE.live, cc.STATE.next_at = True, 300.0
    cc.calls.clear()
    assert cc.command("!catch", "Fern", "twitch:1", False, s, 0.0) == "how"
    assert said(cc) == ['Fern, no critter is about right now. When one comes, throw a Basket with the "Throw a Basket" '
                        'channel points reward. The next one comes in about 5 min.']
    assert cc.command("!catch", "Fern", "twitch:1", False, s, 1.0) == ""  # (told a moment ago)
    told = []
    monkeypatch.setattr(cc, "_say", lambda settings, text, place="twitch": told.append((place, text)))
    monkeypatch.setattr(cc, "kick_typed", lambda settings: False)
    assert cc.command("!catch", "Ivy", "kick:2", False, s, 0.0) == "" and told == []  # no reward on Kick: off there
    monkeypatch.setitem(cc.KICK_REWARDS, "jar", type("R", (), {"id": "k1"})())
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    told.clear()
    assert cc.command("!catch", "Ivy", "kick:2", False, s, 1.0) == "how"
    assert told == [("kick", 'Ivy, here Baskets are thrown with the "Throw a Basket" channel reward.')]
    told.clear()
    cc.read_chat(s, 1.0)
    for text in ("!catch journal", "!catch"):  # from the chat itself: only the plain word, its chat is off
        FEED.push(ChatMessage("kick", "Wren", text, user_id="4"))
        cc.read_chat(s, 2.0)
    assert [(place, text[:5]) for place, text in told] == [("kick", "Wren,")]
    with caplog.at_level("INFO"):  # once a stream for each place, without a name
        cc.STATE.session.pop("quiet", None)
        for user in ("5", "6"):
            cc.command("!catch", "Wren", f"kick:{user}", False, s, 3.0)
            cc.command("!catch", "Wren", f"tiktok:{user}", False, s, 3.0)
    lines = [r.getMessage() for r in caplog.records if "gets no Basket" in r.getMessage()]
    assert lines == ["critter catch: a typed catch on kick gets no Basket: its switch is off, rewards throw them there",
                     "critter catch: a typed catch on tiktok gets no Basket: its switch is off, no reward and no points there"]
    cc.STATE.live = False
    assert cc.command("!catch", "Moss", "kick:3", False, s, 2.0) == ""


def test_a_catch_command_always_gets_an_answer(cc, monkeypatch):
    """(user 2026-12-26, live test: "When I did !catch i did not battle") Their Basket missed without a word. A miss
    is said now, with how to send a partner in; the wandered-in line says it too; a Twitch chat that throws with
    rewards is told so; and with no critter about, when the next one comes."""
    s = cc._SETTINGS
    s["tell_misses"] = True
    monkeypatch.setattr(cc, "no_starter", lambda key: False)
    cc.STATE.live = True
    cc.calls.clear()
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    assert said(cc)[0].endswith("!catch send sends your partner in first.")
    cc.STATE.moves.clear()
    cc.calls.clear()
    assert cc.command("!catch", "Fern", "twitch:1", False, s, 1.0) == "how"  # typed throws are off on Twitch
    assert said(cc) == ['Fern, here Baskets are thrown with the "Throw a Basket" channel points reward. Type !catch '
                        'send to send your partner in first: a worn-down critter is easier to catch.']
    assert cc.command("!catch", "Fern", "twitch:1", False, s, 5.0) == "" and len(said(cc)) == 1  # not line for line
    cc.calls.clear()
    assert cc.throw(s, "twitch:2", "Ivy", "jar", 6.0, paid=False, rng=Rolls([0.99, 99])) == "missed"
    done = 6.0 + cc._move_length("throw", "missed")
    assert said(cc, done - 0.1) == []  # (once the Basket has played out)
    cc.tick(s, done)
    assert said(cc, done) == ["Moplet broke out of Ivy's Basket! Type !catch send and your partner wears it down first."]
    cc.end(s, done + 1)
    later = done + 1 + cc.TOO_LATE_S + 1
    cc.STATE.next_at = later + 300
    cc.calls.clear()
    cc.STATE.live = True  # (the tick follows the real stream, which is off here)
    assert cc.throw(s, "twitch:2", "Ivy", "jar", later, paid=False) == "none"
    assert said(cc) == ["Ivy, no critter is wandering about right now. Watch the stream! The next one comes in about 5 min."]
    assert cc.throw(s, "twitch:2", "Ivy", "jar", later + 9, paid=False) == "none" and len(said(cc)) == 1


def test_a_plain_catch_sends_the_partner_in_first(cc, monkeypatch):
    """(user 2026-12-26 "When I did !catch i did not battle" .. "Yes to weaken the critter") A viewer's first !catch of
    a visit sends their partner in to wear the critter down, and their Basket follows by itself (user 2026-12-30 "it
    should throw basket right after, because twitch block the person from typing !catch back to back"). Without a
    partner that can fight, it throws as before."""
    from sprigcast import partners

    s = cc._SETTINGS
    s["levels"] = True
    monkeypatch.setattr(partners.PARTNERS, "partner", lambda key: (4, False, 12) if key == "youtube:1" else None)
    monkeypatch.setattr(cc, "no_starter", lambda key: False)
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    visit = cc.STATE.visit
    full = visit.health
    cc.STATE.moves.clear()
    cc.calls.clear()
    result = cc.command("!catch", "Fern", "youtube:1", False, s, 1.0)
    assert result in ("caught", "missed", "fled")
    helped, thrown = cc.STATE.moves
    assert visit.health < full and (helped[0], thrown[0]) == ("help", "throw")  # it struck, then the Basket
    assert thrown[1] == pytest.approx(helped[1] + cc._move_length("help", helped[3]))  # once the partner has left
    assert cc.card_now(s, helped[1] + 0.5)[6]  # it stands there while it's struck, however the Basket ends
    assert visit.first == ("youtube:1", "Fern", 1.0)  # nobody waits for them to type again
    assert "youtube:1" in visit.partner_health  # the wild one hit back: their partner lost health
    first = cc.STATE.later[0]
    assert " hit back with " in first[1] and first[0] == pytest.approx(helped[1] + cc.HELP_HIT_S)  # as it strikes
    assert all(row[0] >= first[0] for row in cc.STATE.later)  # the Basket's words never come before it
    assert not any("again to throw" in row[1] or "Only Fern" in row[1] for row in cc.STATE.later)
    s["first_catch_only"] = False
    cc.STATE.visit = None
    cc.spawn(s, 100.0, cc.find("Moplet"), rng=Rolls())
    cc.STATE.moves.clear()
    assert cc.command("!catch", "Pal", "youtube:2", False, s, 101.0) in ("caught", "missed", "fled")  # no partner
    assert cc.command("!catch send", "Fern", "youtube:1", False, s, 102.0) in ("helped", "worn")  # sent by word
    # not twice: a Basket this time ("have it" when their first Basket above caught it)
    assert cc.command("!catch", "Fern", "youtube:1", False, s, 110.5) in ("caught", "missed", "fled", "have it")


def test_catching_one_you_have_teaches_your_partner_and_chat_says_so(cc, monkeypatch):
    """(user 2026-12-26 "if you catch a critter you already have it gives xp, so a feedback message for that too")"""
    from sprigcast import partners

    s = cc._SETTINGS
    s["catch_again"] = True
    monkeypatch.setattr(partners.PARTNERS, "partner", lambda key: (4, False, 12))
    monkeypatch.setattr(partners, "earn", lambda key, why, level, say: (say("Fern's Cinderpup reached Lv 13!"), 14)[1]
                        if why == "again" else 0)
    for at in (0.0, 100.0):
        cc.STATE.visit = None
        cc.spawn(s, at, cc.find("Moplet"), rng=Rolls())
        cc.STATE.moves.clear()
        cc.calls.clear()
        assert cc.throw(s, "twitch:1", "Fern", "jar", at + 1, paid=False, rng=Rolls([0.0])) == "caught"
        lines = said(cc, at + 1 + cc._move_length("throw", "caught"))
    assert lines[0] == ("Fern caught Moplet again with a Basket! It's already in their Field Journal (1 of 151). "
                        "Their Cinderpup learned from it: +14 XP (" + str(max(1, round(1400 / (partners.xp_for(13) - partners.xp_for(12))))) + "% of a level).")
    assert lines[-1] == "Fern's Cinderpup reached Lv 13!"


def test_the_basket_bag_and_shop(cc, monkeypatch, tmp_path):
    """(user 2026-12-26 "create a shop for baskets, when you pick a starter you start off with a set amount of starter
    baskets afterwards you got to buy with points or bits to get more") A typed throw uses a Basket from the bag;
    the starter comes with ten; !baskets shows them and buys more with Chat Bot Points."""
    from sprigcast import acorn_extras, chat_bot, partners

    s = cc._SETTINGS
    s["basket_bag"], s["partner_help"], s["first_catch_only"] = True, False, False
    monkeypatch.setattr(acorn_extras, "_file", lambda: tmp_path / "extras.json")
    acorn_extras.forget()
    monkeypatch.setattr(cc, "shop_open", lambda settings, key: bool(settings.get("basket_bag", True)))
    monkeypatch.setattr(cc, "no_starter", lambda key: False)
    monkeypatch.setattr(partners.PARTNERS, "partner", lambda key: (4, False, 12))
    points = {"youtube:1": 420}
    monkeypatch.setattr(chat_bot, "points_of", lambda key: points.get(key, 0))
    spent = []
    monkeypatch.setattr(chat_bot, "spend", lambda key, cost, why="": points.get(key, 0) >= cost and not spent.append(why)
                        and not points.__setitem__(key, points[key] - cost))
    monkeypatch.setattr(chat_bot, "save_points", lambda: None)
    cc.STATE.live = True
    assert cc.shop_command([], "Fern", "youtube:1", s) == (
        "Fern got 10 starter Baskets! Fern carries: 10 Basket. Type !baskets shop for prices.")
    assert cc.shop_command(["shop"], "Fern", "youtube:1", s) == (
        "Shop: Basket 50, Honey Basket 150, Moon Basket 400, Frost Basket 220, Ember Basket 220, Star Basket 300. "
        "Fern has 420 points. Type !baskets buy honey 2. "
        "More: !baskets shop heal, !baskets shop moves, !baskets shop cures.")
    # (user 2026-12-27 "need variation, heals 25 50 100 and full heal same with moves, 2 4 6 full and status effect
    # should have one item individually for each ailment") a part of the shop a line
    assert cc.shop_command(["shop", "heal"], "Fern", "youtube:1", s) == (
        "Shop: Dewdrop 40, Dewberry 70, Honeyberry 120, Sunpetal Tonic 200. Fern has 420 points. "
        "Type !baskets buy honey 2.")
    assert cc.shop_command(["shop", "moves"], "Fern", "youtube:1", s).startswith(
        "Shop: Zest Seed 30, Zest Sprig 55, Zestroot 80, Zest Bloom 150. ")
    assert cc.shop_command(["shop", "cures"], "Fern", "youtube:1", s).startswith(
        "Shop: Coolmint Leaf 80, Warmstone 80, Dry Moss 80, Snipvine Shears 80, Clearbell 80, Wakepepper 80, "
        "Bravenut 80, Meadow Balm 200. ")
    from sprigcast import critter_battle
    from sprigcast import critter_items as shelf
    each = {name for row in shelf.ITEMS if row["kind"] == "cure" for name in row["cures"]}
    assert each == set(critter_battle.effects())  # one remedy for each effect...
    assert all(len(row["cures"]) <= 1 for row in shelf.ITEMS if row["kind"] == "cure")  # ...and only that one
    assert cc.shop_command(["buy", "honey", "2"], "Fern", "youtube:1", s) == (
        "Fern bought 2 Honey Basket for 300 points. In the bag: 10 Basket, 2 Honey Basket.")
    assert cc.shop_command(["buy", "moon"], "Fern", "youtube:1", s) == (
        "Fern, 1 Moon Basket costs 400 points and you have 120.")
    assert spent == ["2 Honey Basket"]  # what for, kept in their last spends (the one that went through)
    # healing (user: "They heal over time slowly by ticks but to speed up they can use healing item")
    from sprigcast import critter_items

    monkeypatch.setattr(critter_items, "_path", lambda: tmp_path / "health.json")
    critter_items.forget()
    pup = critter_items.of("youtube:1", 4)  # health, moves and effects are kept per critter, for every game
    assert pup != critter_items.of("youtube:1", 4, True) != critter_items.of("youtube:1", 5)
    assert cc.heal_command([], "Fern", "youtube:1") == "Fern, Cinderpup is at full health."
    critter_items.set_health(pup, 0.1, now=1000.0)
    assert round(critter_items.health(pup, now=1000.0 + critter_items.HEAL_FULL_S / 2), 2) == 0.6  # with time
    critter_items.set_health(pup, 0.1)
    assert cc.heal_command([], "Fern", "youtube:1").startswith("Fern, you have no healing items (Cinderpup is at 10%")
    assert cc.shop_command(["buy", "dewberry"], "Fern", "youtube:1", s) == (
        "Fern bought 1 Dewberry for 70 points. In the bag: 10 Basket, 2 Honey Basket, 1 Dewberry.")
    full = critter_battle.stats_at(4, 12)[0]  # a Dewberry gives 50 health points, not a share
    assert cc.heal_command([], "Fern", "youtube:1") == (
        f"Fern's Cinderpup had a Dewberry: it's at {round(100 * (0.1 + 50 / full))}% health.")
    assert critter_items.inventory("youtube:1") == {"jar": 10, "honey": 2}
    critter_items.set_health(pup, 1.0)
    # (user: "want move limit that needs an item as well to refresh also heals over time" .. "Each moves as a set
    # number depending on the move and how strong it is")
    assert critter_items.uses_of({"power": 110}) == 5 and critter_items.uses_of({"power": 40}) == 30
    assert critter_items.uses_of({"power": 110, "uses": 2}) == 2
    for _ in range(3):
        assert critter_items.use_move(pup, "Big Hit", 3, now=5000.0)
    assert not critter_items.use_move(pup, "Big Hit", 3, now=5000.0)
    assert critter_items.moves_left(pup, "Small Hit", 12, now=5000.0) == 12  # each move counts for itself
    assert critter_items.moves_left(pup, "Big Hit", 3, now=5000.0 + critter_items.MOVES_FULL_S * 2 / 3) == 2
    critter_items.set_health(f"move|Big Hit|{pup}", 0.0)
    critter_items.add("youtube:1", "zestbloom", 1)
    assert cc.heal_command([], "Fern", "youtube:1") == "Fern's Cinderpup had a Zest Bloom: every move is fresh again."
    assert critter_items.moves_left(pup, "Big Hit", 3) == 3
    most = critter_items.uses_of(critter_battle.moves()["Tackle"])  # Zest Seed, Sprig and Root: 2, 4, 6 uses back
    critter_items.set_health(f"move|Tackle|{pup}", 0.0)
    critter_items.add("youtube:1", "zestseed", 1)
    assert cc.heal_command([], "Fern", "youtube:1") == "Fern's Cinderpup had a Zest Seed: each move got 2 uses back."
    assert critter_items.moves_left(pup, "Tackle", most) == 2
    critter_items.add("youtube:1", "zestroot", 1)
    assert cc.heal_command(["zestroot"], "Fern", "youtube:1").endswith("each move got 6 uses back.")
    assert critter_items.moves_left(pup, "Tackle", most) == 8
    critter_items.set_health(f"move|Tackle|{pup}", 1.0)
    # (user: "effect carries over to other areas") one effect per critter, kept for every game
    critter_items.set_effect(pup, "Singed")
    critter_items.forget()
    assert critter_items.effect(pup) == "Singed" and critter_items.effect(critter_items.of("youtube:1", 5)) == ""
    # (Briar) a phone or the extension buys and uses exactly the item tapped, and reads what a critter is missing
    assert cc.extension_buy(s, "youtube:1", "Fern", "nonsense") == "That isn't sold here."
    points["youtube:1"] = 200
    before = chat_bot.points_of("youtube:1")
    assert cc.extension_buy(s, "youtube:1", "Fern", "dewberry").startswith("Bought 1 Dewberry for 70 points.")
    assert chat_bot.points_of("youtube:1") == before - 70 and critter_items.inventory("youtube:1")["dewberry"] == 1
    assert cc.extension_use(s, "youtube:1", "Fern", "dewberry") == "Cinderpup is at full health."  # kept: not needed
    assert cc.extension_use(s, "youtube:1", "Fern", "jar") == "That can't be used on a partner."
    assert cc.extension_use(s, "youtube:1", "Fern", "sunpetal") == "You have no Sunpetal Tonic."
    assert critter_items.row_of(pup) == {"effect": "Singed"}
    assert critter_items.row_of(critter_items.of("youtube:1", 5)) == {}
    critter_items.set_health(pup, 0.5, now=7000.0)
    critter_items.use_move(pup, "Tackle", 30, now=7000.0)
    critter_items.set_effect(pup, "Soaked")
    assert critter_items.row_of(pup, now=7000.0) == {"hurt": [500, 7000], "used": [["Tackle", 33, 7000, 30]], "effect": "Soaked"}
    critter_items.set_effect(pup, "Singed")
    critter_items.set_health(f"move|Tackle|{pup}", 1.0)
    critter_items.set_health(pup, 0.5)
    assert cc.extension_use(s, "youtube:1", "Fern", "dewberry") == (
        f"Cinderpup is at {round(100 * min(1.0, 0.5 + 50 / full))}% health.")
    critter_items.set_health(pup, 1.0)
    assert "dewberry" not in critter_items.inventory("youtube:1") 
    shop = cc.extension_shop({**s, "basket_bag": True}, "youtube:1")
    assert shop is None or (shop["baskets"] == ["jar", "honey", "moon", "frost", "ember", "star"] and shop["prices"]["zestroot"] == 80)
    # remedies are sold because critters can get the effects they cure (and never without that)
    assert critter_items.item("balm") in critter_items.sold()
    with monkeypatch.context() as patch:
        patch.setattr(critter_items, "EFFECTS_LIVE", False)
        assert not any(row["kind"] == "cure" for row in critter_items.sold())
        assert cc.shop_command(["buy", "balm"], "Fern", "youtube:1", s).startswith("Shop: Basket 50")
    assert cc.heal_command(["warmstone"], "Fern", "youtube:1") == "Fern, a Warmstone won't help Cinderpup right now."
    critter_items.add("youtube:1", "warmstone", 1)
    assert not critter_items.cure_with("youtube:1", pup, "warmstone")  # the wrong remedy is kept
    critter_items.add("youtube:1", "balm", 1)
    assert cc.heal_command([], "Fern", "youtube:1") == "Fern's Cinderpup had a Meadow Balm: it's no longer Singed."
    assert critter_items.effect(pup) == "" and critter_items.inventory("youtube:1").get("warmstone") == 1
    assert critter_items.take("youtube:1", "warmstone")
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    monkeypatch.setattr(cc, "chance", lambda *args, **kwargs: 0.0)  # (this one misses and stays)
    monkeypatch.setattr(cc, "FLEE", dict.fromkeys(cc.FLEE, 0))
    assert cc.command("!catch honey", "Fern", "youtube:1", False, s, 1.0) == "missed"
    assert {k: v for k, v in cc.bag("youtube:1")[0].items() if v} == {"jar": 10, "honey": 1}  # the one thrown left the bag
    assert cc.command("!catch moon", "Fern", "youtube:1", False, s, 2.0) == "no baskets"
    assert cc.command("!catch", "Fern", "youtube:1", False, s, 3.0) == "cooldown"  # not thrown: not used
    assert cc.bag("youtube:1")[0]["jar"] == 10
    for item in ("jar", "honey"):
        while acorn_extras.pouch_take("youtube:1", cc.BAG_ITEM.format(jar=item)):
            pass
    assert cc.command("!catch", "Fern", "youtube:1", False, s, 60.0) == "no baskets"
    assert not any(cc.bag("youtube:1")[0].values())  # the starter Baskets come once
    # the extension's shop card (Heather): a Bits pack always lands in the bag; a bag Basket is thrown by kind
    assert cc.extension_shop(s)["packs"][0] == [100, "jar", 5] and cc.extension_view(60.0, 0.0, s)["shop"]["prices"]["moon"] == 400
    assert cc.extension_buy(s, "youtube:1", "Fern", "moon", 25, bits=100) == "5 Basket added. You have 5."  # by amount
    assert cc.extension_buy(s, "youtube:1", "Fern", "moon", 25, bits=25) == "That pack isn't sold here."
    assert cc.extension_throw(s, "youtube:1", "Fern", 70.0, jar="moon") == "No Moon Basket in your bag. Buy more in the shop."
    cc.extension_throw(s, "youtube:1", "Fern", 70.0, jar="jar")
    assert cc.bag("youtube:1")[0]["jar"] == 4
    # (user: "When they check in or send a message for the first time the get a free basket of 5 so they never run
    # out also a message to check the shop") once a day, said together after a moment
    before = cc.bag("twitch:7")[0]["jar"]
    cc.calls.clear()
    assert cc.daily_baskets(s, "twitch:7", "Ivy", 200.0) and not cc.daily_baskets(s, "twitch:7", "Ivy", 201.0)
    assert cc.daily_baskets(s, "twitch:8", "Pal", 202.0)
    assert cc.bag("twitch:7")[0]["jar"] == before + 5
    cc.daily_said(s, 210.0)
    assert said(cc) == []
    cc.daily_said(s, 221.0)
    assert said(cc) == ["Ivy, Pal got 5 free Baskets for stopping by today! Type !baskets to see your bag and the shop."]
    cc._DAILY["seen"].clear()
    assert not cc.daily_baskets(s, "twitch:7", "Ivy", 300.0)  # the Pouch remembers the day
    s["basket_bag"] = False
    assert cc.command("!catch", "Fern", "youtube:1", False, s, 100.0) != "no baskets"  # switch off: free as before
    acorn_extras.forget()
    critter_items.forget()


def test_the_special_baskets_each_have_a_perk(cc):
    """(user 2026-12-26 "create new basket variations with special perks n design in the same style n each basket as
    a different catch animation") Frost: it can't run off. Ember: breaking out costs it health, shown when it bursts
    out. Star: three times the chance on a Glimmer. Each has its own film, light and sparkle."""
    s = cc._SETTINGS
    s["first_catch_only"] = False
    moplet = cc.find("Moplet")
    assert all(kind in cc.CATCH_LOOK and kind in cc.COMFORT and kind not in cc.JARS for kind in cc.SPECIAL_BASKETS)
    plain, star = (cc.chance(moplet, kind, True, {**s, "catch_cap": 100, "levels": False}) for kind in ("jar", "star"))
    assert star > plain * 3 and cc.chance(moplet, "star", False, {**s, "levels": False}) == cc.chance(
        moplet, "jar", False, {**s, "levels": False})
    cc.spawn(s, 0.0, moplet, rng=Rolls())
    assert cc.throw(s, "twitch:1", "Fern", "jar", 1.0, paid=True, rng=Rolls([0.99], flee=0)) == "fled"  # it bolts...
    cc.STATE.visit = None
    cc.spawn(s, 100.0, moplet, rng=Rolls())
    s["tell_misses"], s["partner_help"] = True, False
    cc.STATE.live = True
    cc.calls.clear()
    assert cc.throw(s, "twitch:1", "Fern", "frost", 101.0, paid=True, rng=Rolls([0.99], flee=0)) == "missed"  # ...not here
    visit = cc.STATE.visit
    full = visit.health
    assert cc.throw(s, "twitch:2", "Ivy", "ember", 102.0, paid=True, rng=Rolls([0.99])) == "missed"
    assert cc.STATE.moves[-1][2].startswith("ember")  # its own film plays
    cc.STATE.live = True
    cc.tick(s, 130.0)  # (said once each Basket has played out, never before)
    assert said(cc, 130.0)[-2:] == [
        "Moplet broke out of Fern's Frost Basket! It tried to run, but the frost held it.",
        f"Moplet broke out of Ivy's Ember Basket! The heat wore it down to {round(100 * visit.health / full)}% health."]
    assert cc.extension_shop({**s, "basket_bag": True}, "test:") is None  # (the shop is shut for a test key)
    assert visit.health == full - max(1, round(visit.health_max * 0.15))
    burst = visit.scorched[-1][0]
    assert cc.health_shown(visit, burst - 0.1) == 1.0 and cc.health_shown(visit, burst + 1) < 1.0  # when it bursts out


def test_status_effects_in_a_visit(cc, monkeypatch, tmp_path):
    """(user 2026-12-26 "status effects certain moves can cause effects, that affects the critter until it heals it
    self through grit and friendship level, or by item" .. "effect carries over to other areas") One send is one
    turn. A partner's effect is the one critter_items keeps for every game; the wild one's lasts its visit."""
    from sprigcast import critter_items, partners

    s = cc._SETTINGS
    s["levels"] = True
    monkeypatch.setattr(critter_items, "_path", lambda: tmp_path / "health.json")
    critter_items.forget()
    monkeypatch.setattr(partners.PARTNERS, "partner", lambda key: (4, False, 30))  # a Cinderpup with Flame Burst
    monkeypatch.setattr(partners.PARTNERS, "bond", lambda key: 0)
    monkeypatch.setattr(cc, "no_starter", lambda key: False)
    pup = critter_items.of("youtube:1", 4)
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    visit = cc.STATE.visit
    visit.ends = 10_000.0  # (it stays for the whole test)
    # a strong strike can leave its effect on the wild one (Flame Burst: Singed, one time in ten)
    result, text = cc.send_partner(s, "youtube:1", "Fern", 1.0, rng=Rolls([0.5, 0.05, 0.5]), quiet=True)
    assert result == "helped" and visit.effect == "Singed" and " Moplet is singed!" in text
    # ...which costs it health on each turn after, with the strike, until it shakes it off
    before = visit.health
    result, text = cc.send_partner(s, "youtube:1", "Fern", 30.0, rng=Rolls([0.5, 0.9, 0.5]), quiet=True)
    assert " Being singed cost Moplet some health." in text and visit.effect == "Singed"
    assert before - visit.health > round(visit.health_max * 0.06)  # the strike and the singe
    result, text = cc.send_partner(s, "youtube:1", "Fern", 60.0, rng=Rolls([0.5, 0.0, 0.5]), quiet=True)
    assert " Moplet cooled off." in text and visit.effect == ""
    # a partner's own effect: Tangled may lose it the turn (and the turn still counts: it waits like any other)
    critter_items.set_health(pup, 1.0)
    critter_items.set_effect(pup, "Tangled")
    assert cc.send_partner(s, "youtube:1", "Fern", 90.0, rng=Rolls([0.99, 0.1]), quiet=True) == (
        "held", "Fern, Cinderpup is tangled and lost its turn. It may shake it off next time, or type !heal to use a "
                "remedy.")
    assert cc.send_partner(s, "youtube:1", "Fern", 95.0, quiet=True)[0] == "cooldown"
    assert cc.extension_help(s, "youtube:1", "Fern", 96.0) == "Cinderpup is catching its breath."
    # ...or it tears free by itself (grit, more with bond) and strikes as ever
    result, text = cc.send_partner(s, "youtube:1", "Fern", 120.0, rng=Rolls([0.0]), quiet=True)
    assert result in ("helped", "worn") and " Cinderpup tore free of the vines." in text
    assert critter_items.effect(pup) == ""
    # Dazed: its strike may miss (the move is used, nothing is taken)
    critter_items.set_health(pup, 1.0)
    critter_items.set_effect(pup, "Dazed")
    before = visit.health
    result, text = cc.send_partner(s, "youtube:1", "Fern", 150.0, rng=Rolls([0.99, 0.99, 0.5, 0.1]), quiet=True)
    assert result == "fumbled" and visit.health == before
    assert text.startswith("Fern's Cinderpup used ") and " on Moplet, but it is dazed and missed!" in text
    # Soaked: slower back on its feet (the wait between sends is longer)
    critter_items.set_effect(pup, "Soaked")
    assert cc.send_partner(s, "youtube:1", "Fern", 150.0 + cc.HELP_EVERY_S + 1, quiet=True)[0] == "cooldown"
    # the remedy that fits takes it away, in any game
    critter_items.add("youtube:1", "warmstone", 1)  # (Chilled's remedy: not this one)
    assert not cc.heal_command([], "Fern", "youtube:1").endswith("no longer Soaked.")
    critter_items.add("youtube:1", "drymoss", 1)
    assert cc.heal_command([], "Fern", "youtube:1") == "Fern's Cinderpup had a Dry Moss: it's no longer Soaked."
    assert cc.send_partner(s, "youtube:1", "Fern", 150.0 + cc.HELP_EVERY_S + 2, quiet=True)[0] in ("helped", "worn")
    critter_items.forget()


def test_a_paid_gift_puts_baskets_in_the_bag(cc, monkeypatch, tmp_path):
    """(user 2026-12-26 "Some are point based while others are bits for twitch, gifts n points for tiktok, points for
    YouTube n kick but if monetization is unlock then use those") Kicks and TikTok gift coins buy the same packs
    Bits do; any YouTube Super Chat is one pack of plain Baskets. Always into the bag, a stated number."""
    from sprigcast import acorn_extras

    s = cc._SETTINGS
    s["basket_bag"] = True
    monkeypatch.setattr(acorn_extras, "_file", lambda: tmp_path / "extras.json")
    acorn_extras.forget()
    said_in = []
    monkeypatch.setattr(cc, "_say", lambda settings, text, place="twitch": said_in.append((place, text)))
    assert [cc.paid_pack("kick", n) for n in (99, 100, 250, 499, 500, 9000)] == [
        None, ("jar", 5), ("honey", 5), ("honey", 5), ("moon", 5), ("moon", 5)]
    assert cc.paid_pack("tiktok", 250) == ("honey", 5) and cc.paid_pack("youtube", 2) == ("jar", 5)
    assert cc.paid_pack("twitch", 500) is None  # (Twitch's Bits are the extension's packs)

    def gift(platform, amount, money, user="Fern", **more):
        return cc.StreamEvent(kind="cheer", platform=platform, user=user, user_id="7", amount=amount, money=money, **more)

    assert cc.heard(gift("kick", 250, "250 Kicks")) == "paid"
    assert cc.heard(gift("youtube", 500, "¥500")) == "paid"  # whatever the currency: one pack
    assert said_in == [
        ("kick", "Fern got 5 Honey Baskets for 250 Kicks! They're in the bag: type !catch honey to throw one."),
        ("youtube", "Fern got 5 Baskets for ¥500! They're in the bag: type !catch to throw one.")]
    # (Elm) TikTok takes few lines: its gifts are thanked together, in one line of at most 150 characters
    for n, name in enumerate(("Fern", "Ivy", "Pal", "A_Very_Long_TikTok_Name_Indeed", "Moss", "Reed")):
        assert cc.heard(gift("tiktok", 120, "120 coins", user=name), now=1000.0 + n) == "paid"
    cc.paid_said(s, 1010.0)
    assert len(said_in) == 2  # (not yet)
    cc.paid_said(s, 1000.0 + cc.PAID_WAIT_S)
    cc.paid_said(s, 1100.0)  # ...and once
    assert said_in[2:] == [("tiktok", "Baskets for their gifts are in the bag for Fern, Ivy, Pal, A_Very_Long_TikTok_N "
                                      "and 2 more. Type !catch to throw one.")]
    assert all(len(text) <= 150 for place, text in said_in if place == "tiktok")
    assert acorn_extras.pouch("kick:7")[cc.BAG_ITEM.format(jar="honey")] == 5
    assert acorn_extras.pouch("tiktok:7")[cc.BAG_ITEM.format(jar="jar")] == 30  # (six gifts, one id in this test)
    for nothing in (gift("kick", 50, "50 Kicks"), gift("kick", 500, "500 Kicks", user=""),  # too small; nobody named
                    gift("kick", 500, "500 Kicks", test=True), gift("twitch", 500, "")):  # a test; Twitch chat Bits
        assert cc.heard(nothing) is None
    s["paid_baskets"] = False
    assert cc.heard(gift("kick", 500, "500 Kicks")) is None
    assert len(said_in) == 3 and acorn_extras.pouch("kick:7").get(cc.BAG_ITEM.format(jar="moon"), 0) == 0
    acorn_extras.forget()


def test_kick_chat_can_type_once_its_viewers_have_a_bag(cc, monkeypatch):
    """(user 2026-12-26 "points for YouTube n kick") Kick threw by its channel rewards only, so a Kick viewer had no
    way to their bag or the shop. Kick chat types the commands when Chat Bot Points count on Kick (their Baskets
    come from the bag) or when Kick Chat Throws Too is on; otherwise nothing changes for a Kick channel."""
    s = cc._SETTINGS
    s["partner_help"] = False
    monkeypatch.setattr(cc, "no_starter", lambda key: False)
    cc.STATE.live = True
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    assert not cc.kick_typed(s)
    assert cc.command("!catch", "Bo", "kick:1", False, s, 1.0) == ""  # as before: Kick's rewards throw
    assert cc._how_throw(s, "kick") == 'Redeem "Throw a Basket" in Kick\'s channel rewards to catch it.'
    s["kick_typed"] = True
    assert cc.kick_typed(s) and cc._how_throw(s, "kick") == "Type !catch to throw a Basket."  # (no rewards made here)
    assert cc.command("!catch", "Bo", "kick:1", False, s, 2.0) in ("caught", "missed", "fled")
    s["kick_typed"] = False
    monkeypatch.setattr(cc, "shop_open", lambda settings, key: key.startswith("kick:"))  # Points count on Kick
    assert cc.kick_typed(s)


def test_a_quiet_chat_means_fewer_visits(cc):
    """(user 2026-12-26 "the spawn should be based on traffic in chat ignored bots n your sign in accounts" .. "Less
    traffic the slower one spawns")"""
    from types import SimpleNamespace as Line

    s = cc._SETTINGS
    s["follow_chat"], s["wait_min"], s["wait_max"] = True, 10, 10
    cc.plan(s, 0.0, Rolls())
    assert cc.STATE.next_at == 10 * 60 * 3.0  # nobody chatting: three times the wait
    def line(user, badges=(), ignored=""):
        return Line(platform="twitch", user=user, user_id="", badges=badges, ignored=ignored, notice=False, text="hi")
    for n in range(6):
        cc.chatted(line(f"viewer{n}"), 100.0)
    cc.chatted(line("streamer", ("broadcaster",)), 100.0)  # your own account
    cc.chatted(line("nightbot", (), "bot"), 100.0)  # a bot the Ignore List marked
    assert cc.traffic(100.0) == 6 and cc.traffic_times(s, 100.0) == 1.0
    cc.plan(s, 100.0, Rolls())
    assert cc.STATE.next_at == 100.0 + 10 * 60
    assert cc.traffic(100.0 + cc.TRAFFIC_S + 1) == 0  # they went quiet
    s["follow_chat"] = False
    assert cc.traffic_times(s, 5000.0) == 1.0


def test_a_picked_starter_is_in_the_field_journal_at_once(cc, tmp_path, monkeypatch):
    """(user 2026-12-26 "the dex does not show the starter i pick as registered")"""
    from sprigcast import critter_book, extension_link, partners

    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(tmp_path / "p.json"))
    monkeypatch.setattr(partners, "_STARTED", {})
    partners.starter("twitch:1", "Ann", "Cinderpup")
    keeper = cc.JOURNAL.keepers["twitch:1"]
    assert cc._has(keeper["v"], 4) and cc.kept_level(keeper, 4) == partners.START_LEVEL
    assert keeper["catches"] == keeper["month"] == 0 and cc.JOURNAL.top() == []  # no catch on the month's board
    saved = community.load_json(tmp_path / "cc.json")["keepers"]
    assert extension_link.twitch_journals(saved)["1"]["v"] == "10"  # what the Twitch extension's Dex reads
    assert cc.Journal.count(keeper) == 1
    monkeypatch.setattr(critter_book, "_keepers", lambda: cc.JOURNAL.keepers)
    assert critter_book.book("twitch:1")["caught"] == [4]


def test_starters_picked_before_are_put_in_once(cc, tmp_path, monkeypatch):
    from sprigcast import partners

    book = partners.Partners(tmp_path / "p.json")
    monkeypatch.setattr(partners, "PARTNERS", book)
    monkeypatch.setattr(partners, "ON_PICK", {})  # (as before this update: nobody told the Journal)
    book.choose_starter("twitch:1", "Ann", 7)
    book.choose_starter("kick:2", "Bo", 1)
    book.viewers["kick:2"].update(now="2", own={"2": 5000})  # it has grown since
    cc.grown("kick:2", "Bo", 2, False)
    caught = cc.village()[29]
    cc.JOURNAL.record("twitch:3", "Cy", caught, False, 5.0, 12)  # caught one, no partner
    cc.join_partners()
    has = {key: [n for n in range(1, 152) if cc._has(k["v"], n)] for key, k in cc.JOURNAL.keepers.items()}
    assert has == {"twitch:1": [7], "kick:2": [1, 2], "twitch:3": [caught.num]}
    assert [k["name"] for k in cc.JOURNAL.top()] == ["Cy"]
    assert community.load_json(tmp_path / "cc.json")["keepers"]["twitch:1"]["v"] == "80"
    saves = []
    monkeypatch.setattr(cc.Journal, "save", lambda self: saves.append(1))
    cc.join_partners()  # looked through once, not every second
    cc._JOINED[0] = None
    cc.join_partners()  # nothing left to put in: nothing written
    assert saves == []


def test_a_move_plays_its_own_animation_and_an_effect_shows(cc, monkeypatch):
    """(user 2026-12-26 "Also need to animate the different moves to show the difference") A partner's help move
    carries the move it used: the stage plays that move's own picture, timed to land with the strike, the partner's
    body moves with it, and a status effect plays on the critter that has it with a sign at the health bar."""
    from sprigcast import critter_battle, critter_move_fx

    card = ("moplet", False, "A wild Moplet", "Common · Moss · Lv 5", "common", 0.6, True, 0.5, True, ("Moss",), "")
    looks = {}
    for name in critter_battle.moves():
        looks.setdefault(critter_move_fx.look(name), name)
    spots = {}
    for how in ("throw", "swipe", "spray", "drop", "rush", "storm"):
        used = looks[how]
        told = f"moplet|0|#7ac74f|12|{used}|"
        pose = cc._pose(card, ("help", cc.HELP_HIT_S - 0.02, told, "hit", "Fern's Moplet"), "critter", 3.0)
        assert pose.fx is not None and pose.fx[0] == used
        assert abs(pose.fx[1] - (critter_move_fx.lands(used) - 0.02)) < 1e-6  # it reaches the wild one as the strike lands
        assert not pose.sparks  # (the move's own picture, not the plain burst)
        starts = cc.HELP_HIT_S - critter_move_fx.lands(used)
        assert starts >= cc.HELP_RUN_S  # (user "the moves come out while the critter is spawning to attack": never)
        early = cc._pose(card, ("help", cc.HELP_RUN_S - 0.05, told, "hit", "Fern's Moplet"), "critter", 3.0)
        assert early.fx is None and early.partner[4][0] == "run"  # still running in: no move yet
        mid = cc._pose(card, ("help", starts + cc.HELP_STRIKE_S / 2, told, "hit", "Fern's Moplet"), "critter", 3.0)
        spots[how] = mid.partner[2:4] + (mid.partner[7],)
    assert len(set(spots.values())) == 6  # each kind of move moves the body its own way
    assert spots["rush"][0] > spots["throw"][0] and spots["drop"][1] < 0  # a rush goes right up to it; a drop hops
    bump = cc._pose(card, ("help", cc.HELP_HIT_S + 0.1, "moplet|0|#7ac74f|12", "hit", "Fern's Moplet"), "critter", 3.0)
    assert bump.fx is None and bump.sparks  # an older move (no name) and a bump keep the plain burst
    ill = (*card[:10], "Singed")
    assert cc._pose(ill, (), "critter", 3.0).ills[0][0] == "Singed"
    assert not cc._pose(card, (), "critter", 3.0).ills
    told = f"moplet|0|#7ac74f|12|{looks['throw']}|Dazed"
    both = cc._pose(ill, ("help", cc.HELP_HIT_S, told, "hit", "Fern's Moplet"), "critter", 3.0)
    assert [row[0] for row in both.ills] == ["Singed", "Dazed"]  # the wild one's, and the partner's own
    for row in (card, ill):  # and it paints: nothing of it on the stage's edge
        import numpy as np

        image = cc.paint(row, dict(cc.CritterCatchSource.defaults), 0.5, ("help", cc.HELP_HIT_S, told, "hit", "Fern"), 3.0)
        shot = np.asarray(cc.painted.Frame()(image))
        assert shot[0, :, 3].max() == 0 and shot[:, 0, 3].max() == 0 and shot[:, -1, 3].max() == 0


def test_tiktok_chat_can_catch_with_few_lines(cc, monkeypatch):
    """(user 2026-12-26 "gifts n points for tiktok") TikTok chat types the commands through TikFinity (Windows) when
    TikTok Chat Throws Too is on or Points count on TikTok. TikTok takes few lines (Elm): one every TIKTOK_EVERY_S,
    a few waiting, stale ones dropped, and a miss is never said there."""
    from sprigcast import chat_bot
    from sprigcast.chat import tikfinity

    s = cc._SETTINGS
    s["partner_help"], s["tell_misses"] = False, True
    monkeypatch.setattr(cc, "no_starter", lambda key: False)
    sent = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), *a, **k: sent.append((text, tuple(places))))
    monkeypatch.setattr(cc, "_tiktok_chat", lambda: True)
    monkeypatch.setattr(tikfinity, "SUPPORTED", True)
    cc._TIKTOK.update(sent=-1e9, waiting=[])
    cc.STATE.live = True
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    assert not cc.tiktok_typed(s) and "tiktok" not in cc._places(s)
    assert cc.command("!catch", "Bo", "tiktok:1", False, s, 1.0) == ""  # off: TikTok chat is left alone
    s["tiktok_typed"] = True
    assert cc.tiktok_typed(s) and "tiktok" in cc._places(s)
    monkeypatch.setattr(tikfinity, "SUPPORTED", False)
    assert not cc.tiktok_typed(s)  # a Mac or Linux has no TikFinity
    monkeypatch.setattr(tikfinity, "SUPPORTED", True)
    monkeypatch.setattr(cc, "chance", lambda *a, **k: 0.0)  # every Basket misses
    monkeypatch.setattr(cc, "FLEE", dict.fromkeys(cc.FLEE, 0))  # ...and it stays
    assert cc.command("!catch", "Bo", "tiktok:1", False, s, 2.0) == "missed"
    cc.say_due(s, 500.0)
    assert not [line for line in sent if "tiktok" in line[1] and "Bo" in line[0]]  # the miss is on the stream only
    sent.clear()
    for n in range(8):  # eight lines at once: one goes out, a few wait, the rest are dropped
        cc._tiktok_say(f"line {n}", 1000.0)
    assert [line[0] for line in sent] == ["line 0"] and len(cc._TIKTOK["waiting"]) == cc.TIKTOK_WAITING
    cc.tiktok_said(1001.0)
    assert len(sent) == 1  # not yet
    cc.tiktok_said(1000.0 + cc.TIKTOK_EVERY_S)
    assert [line[0] for line in sent] == ["line 0", "line 1"]
    cc.tiktok_said(1000.0 + cc.TIKTOK_STALE_S + 1)  # what waited too long is old news: dropped unsaid
    assert len(sent) == 2 and not cc._TIKTOK["waiting"]
    s["tiktok_typed"] = False
    monkeypatch.setattr(cc, "shop_open", lambda settings, key: key.startswith("tiktok:"))  # Points count on TikTok
    assert cc.tiktok_typed(s)
    assert cc._plays("tiktok_typed", s) == "!catch, with Points"  # and the settings card says so (Violet 12-31: it said "Off")
    monkeypatch.setattr(cc, "_tiktok_chat", lambda: False)
    assert cc._plays("tiktok_typed", {**s, "tiktok_typed": True}) == "Off"  # its chat isn't connected


def test_a_picked_reward_keeps_its_own_name_and_cost(cc, monkeypatch):
    """(user 2026-12-27 "dont allow plugins to set the reward cost for channel redemption .. only allow it to select
    the correct reward") Critter Catch only picks a reward: it never sends a name or a cost to Twitch or Kick, and
    it calls the reward by the name the streamer gave it."""
    from sprigcast import community, rewards

    changed = []
    api = type("Api", (), {"plugin_event": lambda self, *a, **k: None})()
    monkeypatch.setattr(community.OwnReward, "change", lambda self, **new: changed.append(new))
    kick = getattr(community, "KickReward", None)
    if kick is not None:
        monkeypatch.setattr(kick, "change", lambda self, **new: changed.append(new))
    monkeypatch.setattr(community, "_this_accounts", lambda key, picked: picked)
    monkeypatch.setattr(community, "_picked_cost", lambda platform, picked: 777)
    monkeypatch.setitem(rewards.LAST, "twitch", [rewards.Reward("twitch", id="r1", title="Basket Time", cost=777)])
    settings = {"jar_rewards": True, "kick_jars": True, "jar_reward_id": "r1", "kick_jar_reward_id": "k1",
                "jar_cost": 500, "jar_title": "Throw a Basket"}
    monkeypatch.setattr(community, "settings_of", lambda api, kind, defaults: {**defaults, **settings})
    cc.look_now(api)
    settings.update(jar_cost=900, jar_title="Something Else")  # old settings: saved, not used
    cc.look_now(api)
    assert changed and not any("title" in new or "cost" in new for new in changed)  # shown and hidden only
    assert cc.REWARDS["jar"].id == "r1" and cc.REWARDS["jar"].live_cost == 777
    assert cc._title(settings, "jar") == "Basket Time"
    assert cc._title(settings, "honey") == "Throw a Honey Basket"  # none picked: the plain name


def test_settings_are_sorted_for_the_shared_pop_up(cc):
    """(user 2026-12-27 "all plugin settings will need to have the same layout", Petal's rules) Quick Start holds only
    the command, where it shows and where chat can type it; no cost of a channel point reward is shown; no hint lines;
    every key a step or a panel names is a real setting."""
    cls = cc.CritterCatchSource
    steps = dict(cls.steps)
    assert list(steps)[0] == "Quick Start" and "Leaderboard" in steps
    assert set(steps["Quick Start"]) <= {"command", "on_screen", "look", "twitch_typed", "chat_throws", "kick_typed",
                                         "tiktok_typed"}
    named = [k for keys in steps.values() for k in keys]
    assert len(named) == len(set(named)) and all(k in cls.defaults or k.endswith("_reward_id") for k in named)
    assert not any(k.endswith(("_cost", "_title")) for k in named)
    assert all(first in named for first in cls.step_bars) and set(cls.step_tabs) == set(steps)
    assert not getattr(cls, "hints", None)


def test_the_settings_are_cards_and_every_setting_is_still_there(cc):
    """(user 2026-12-27 "will need to update this as well to be organized like the other"; Petal's drawing, "looks
    better") Each Basket is a card with its own picture that opens to its two rewards, extras are switch cards, the
    places chat plays are logo cards, a visit's two waits share a row. Nothing a streamer could set before is gone."""
    import os

    cls = cc.CritterCatchSource
    named = {k for _step, keys in cls.steps for k in keys}
    hidden = set(cls.form_hides) | {"text_color", "card_color", "accent_color", "font", "text_scale", "corners",
                                    "show_badge", "custom_look"}
    assert set(cls.defaults) - hidden <= named | {"tiktok_typed"}
    cards = cls.page_cards["jar_reward_id"]
    assert [c[0] for c in cards] == ["Basket", "Honey Basket", "Moon Basket"]
    assert all(os.path.exists(c[1]) for c in cards)
    assert {k for c in cards for k in c[2]} == set(cls.reward_picks)
    assert all(isinstance(cls.defaults[k], bool) for k in (*cls.switch_cards, *cls.place_cards))
    assert set(cls.switch_cards) | set(cls.place_cards) | set(cls.number_pairs) <= named | {"tiktok_typed"}
    assert cls.number_pairs == {"wait_min": ("wait_max", "to")}
    assert cls.shows_when["say_helps"] == ("partner_help", (True,))
    assert max(len(keys) for _step, keys in cls.steps) <= 13


def test_the_leaderboard_and_clear_data_leave_field_journals_alone(cc):
    """(user 2026-12-27 "a leaderboard within the plugin option", "all data should have a backup or clear option")
    The board is this month's catches; Reset Now and Clear Data never take a viewer's caught critters."""
    journal = cc.JOURNAL
    moplet = cc.find("Moplet")
    for n, (key, name) in enumerate((("twitch:1", "Ada"), ("twitch:2", "Bo"))):
        for _ in range(2 - n):
            journal.record(key, name, moplet, False, 100.0 + n)
    journal.hall.append({"month": "2026-11", "name": "Ada", "catches": 9})
    assert cc.board_rows() == [("Ada", "2", "1"), ("Bo", "1", "1")]
    assert cc.past_winners()[0][1:] == ("Ada", "9 Caught")
    cc.reset_month_now()
    assert cc.board_rows() == [] and journal.hall and journal.count(journal.keepers["twitch:1"]) == 1
    journal.record("twitch:2", "Bo", moplet, False, 200.0)
    cc.clear_board()
    assert cc.board_rows() == [] and journal.hall == []
    assert journal.count(journal.keepers["twitch:1"]) == 1 and journal.keepers["twitch:2"]["catches"] == 2


def test_the_critter_data_is_read_on_a_worker_before_the_first_spawn(cc, monkeypatch):
    """(report SC-QEEB52, a low-end PC: the first spawn held the window for 0.9 s reading the battle data) Setting
    Critter Catch up reads the data on a worker, once, and a read from two threads at once fills it only once."""
    import threading

    from sprigcast import critter_battle

    started, thread = [], threading.Thread

    class Worker:
        def __init__(self, target, **_kw):
            self.target = target

        def start(self):
            started.append(threading.current_thread().name)
            self.target()

    monkeypatch.setattr(cc.threading, "Thread", Worker)
    monkeypatch.setattr(cc, "_WARMED", [False])
    cc.warm()
    cc.warm()
    assert len(started) == 1 and critter_battle._READ[0] and len(cc.village()) == 151
    monkeypatch.setattr(critter_battle, "_READ", [False])
    reads = []
    real = critter_battle.json.loads
    monkeypatch.setattr(critter_battle.json, "loads", lambda text: reads.append(1) or real(text))
    both = [thread(target=critter_battle.warm) for _ in range(2)]
    for t in both:
        t.start()
    for t in both:
        t.join()
    assert len(reads) == 3 and len(critter_battle.moves()) > 151  # three files, once


def test_glimmers_and_guardians_have_their_own_switches(cc):
    """(Petal's check 421, the user's "it ask for numbers so having off makes no sense") Off is a switch, never a 0
    in a number box; a 0 saved before still means off."""
    import random

    cls = cc.CritterCatchSource
    assert cls.ranges["glimmer_odds"][0] >= 1 and cls.ranges["guardians_per_month"][0] >= 1
    assert cls.shows_when["glimmer_odds"] == ("glimmers", (True,))
    only_guardians = {"common_share": 0, "uncommon_share": 0, "rare_share": 1, "guardian_share": 1000}
    rng = random.Random(3)
    assert {cc.pick({**only_guardians}, 0, rng).rarity for _ in range(40)} >= {"guardian"}
    assert {cc.pick({**only_guardians, "guardians": False}, 0, rng).rarity for _ in range(40)} == {"rare"}
    assert {cc.pick({**only_guardians, "guardians_per_month": 0}, 0, rng).rarity for _ in range(40)} == {"rare"}


def test_hidden_the_game_is_played_in_chat_with_nothing_to_wait_for(cc, monkeypatch):
    """(user 2026-12-30 "allow them not to use overlay option to hide or show it so for slower computers it can be for
    chat only") Nothing is drawn or made to be heard, so an answer isn't held back for a Basket nobody sees fall."""
    from sprigcast import partners
    from sprigcast.core import showing

    s = cc._SETTINGS
    s.update(levels=True, tell_misses=True, on_screen=showing.CHAT)
    monkeypatch.setattr(partners.PARTNERS, "partner", lambda key: (4, False, 12))
    monkeypatch.setattr(cc, "chance", lambda *args, **kwargs: 0.0)
    monkeypatch.setattr(cc, "FLEE", dict.fromkeys(cc.FLEE, 0))
    monkeypatch.setattr(cc, "spawn_sound", lambda *args: pytest.fail("a call was made for nobody to hear"))
    cc.STATE.live = True
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    cc.calls.clear()
    assert cc.command("!catch", "Fern", "twitch:1", False, {**s, "twitch_typed": True}, 1.0) == "missed"
    assert cc.STATE.moves == [] and not cc.busy(1.0)
    lines = said(cc, 1.0)  # at once: the attack, then the Basket
    assert "'s Cinderpup used " in lines[0] and "broke out of Fern's Basket" in lines[1]
    cc.calls.clear()
    assert cc.command("!catch send", "Fern", "twitch:1", False, s, 40.0) in ("helped", "worn")
    assert "'s Cinderpup used " in said(cc, 40.0)[0]  # nothing on stage shows it, so chat always says it
    monkeypatch.setattr(cc, "chance", lambda *args, **kwargs: 100.0)
    assert cc.throw(s, "twitch:1", "Fern", "jar", 60.0, paid=False) == "caught"
    assert any("caught Moplet" in line for line in said(cc, 60.0)) and cc.card_now(s, 60.1) == ()
    assert cc.throw(s, "twitch:2", "Ivy", "jar", 61.0, paid=False) == "none"
    assert said(cc, 61.0)[-1].startswith("Ivy, no critter is wandering about right now.")
    assert "Watch the stream" not in said(cc, 61.0)[-1]


def test_twitch_chat_names_a_reward_only_when_one_is_picked(cc, monkeypatch):
    """(user 2026-12-30 "the message for critter catch in twitch shows redeem reward but it is not set, so leave it as
    !catch only so they use points the extension or mobile")"""
    from sprigcast import extension_link, phone_viewers

    monkeypatch.setattr(phone_viewers, "sharing", lambda: False)
    monkeypatch.setattr(extension_link.LINK, "status", "not connected")
    s = cc._SETTINGS
    assert cc._how_throw(s) == 'Redeem "Throw a Basket" with your channel points to catch it.'  # (picked in cc)
    cc.REWARDS["jar"].id = ""
    assert cc._how_throw(s).startswith('Redeem "Throw a Honey Basket" with')  # the one that is picked
    for reward in cc.REWARDS.values():
        reward.id = ""
    assert cc._how_throw(s) == "Type !catch to throw a Basket."
    cc.spawn(s, 0.0, cc.find("Moplet"), rng=Rolls())
    assert cc.command("!catch", "Fern", "twitch:1", False, s, 1.0) in ("caught", "missed", "fled")  # and it works
    monkeypatch.setattr(extension_link.LINK, "status", "connected")
    assert cc._how_throw(s) == "Type !catch to throw a Basket, or use the Twitch extension."
    monkeypatch.setattr(phone_viewers, "sharing", lambda: True)
    assert cc._how_throw(s) == "Type !catch to throw a Basket, or use the Twitch extension or the SprigCast app."
    assert not cc.twitch_typed({**s, "jar_rewards": False})  # both switched off by the streamer: left off


def test_the_engine_draws_the_stage_as_it_is_painted(cc, monkeypatch):
    """User 2026-12-30: the critters are drawn by the engine. The list shows what the painter showed, moves and all."""
    from sprigcast.core import drawn

    monkeypatch.setattr(drawn, "ENGINE", True)
    kind = next(iter(cc.critter_types.COLORS))
    card = ("moplet", False, "A wild Moplet", "Common", "common", 0.6, True, 0.7, True, (kind,), "")
    told = f"moplet|1|#ff8800|12|{next(iter(cc.critter_battle.moves()))}|"
    moments = [(), ("spawn", 0.5, "", "", ""), ("spawn", 1.8, "", "", ""), ("run", 1.4, "", "", ""),
               ("throw", 0.3, "jar", "caught", "Fern"), ("throw", 1.3, "jar", "caught", "Fern"),
               ("throw", 4.0, "jar", "caught", "Fern"), ("throw", cc.BROKE_OUT_S + 0.4, "jar", "fled", "Fern"),
               ("help", 0.3, told, "hit back", "Fern"), ("help", cc.HELP_HIT_S + 0.1, told, "hit back", "Fern"),
               ("help", cc.HELP_HIT_S + 1.5, told, "hit back", "Fern")]
    parts = drawn.Parts()
    for look in ("critter", "card"):
        for move in moments:
            for wild in (card, (*card[:1], True, *card[2:10], "Singed")):
                was = np.asarray(painted.Frame()(cc.paint(wild, {"look": look}, 1.0, move, 3.0))).astype(int)
                now = cc.listed(parts, wild, {"look": look}, 1.0, move, 3.0).picture().astype(int)
                off = np.abs(was - now).max(axis=2)
                assert (off > 24).mean() < 0.02, (look, move)
                assert off.mean() < 1.0, (look, move)


def test_a_waiting_critter_paints_its_plate_once(cc, monkeypatch):
    from sprigcast.core import drawn

    monkeypatch.setattr(drawn, "ENGINE", True)
    kind = next(iter(cc.critter_types.COLORS))
    card = ("moplet", False, "A wild Moplet", "Common", "common", 0.6, True, 0.7, True, (kind,), "")
    parts = drawn.Parts()
    lists = [cc.listed(parts, card, {"look": "card"}, 1.0, (), 2.0 + i / 12) for i in range(4)]
    said = [{p.key for p in d.places if not p.key.startswith("art:")} for d in lists]
    assert {k.partition(":")[0] for k in said[0]} == {"plate", "time left", "health", "shadow"}
    assert said[0] == said[1] == said[2] == said[3]  # only its film moves on
    later = cc.listed(parts, (*card[:5], 0.5, *card[6:]), {"look": "card"}, 1.0, (), 3.0)
    assert {p.key.partition(":")[0] for p in later.places if p.key not in said[0] and p.key[:4] != "art:"} == {"time left"}


def test_a_source_hands_the_engine_a_list(cc, monkeypatch):
    from sprigcast.core import drawn

    cc.spawn(cc._SETTINGS, time.monotonic() - 60, cc.find("Moplet"), rng=Rolls())
    monkeypatch.setattr(cc.STATE, "card", ("moplet", False, "A wild Moplet", "Common", "common", 0.6, True))
    monkeypatch.setattr(cc.STATE, "visit", None)
    monkeypatch.setattr(drawn, "ENGINE", True)
    source = cc.CritterCatchSource("cc-1", {})
    assert isinstance(source.video_frame(), drawn.Drawn)
    monkeypatch.setattr(cc, "PAINTED", True)  # SPRIGCAST_CATCH_PAINTED=1 goes back
    assert isinstance(source.video_frame(), np.ndarray)


def test_a_mirrored_picture_is_flipped_for_the_engine():
    """The engine turns pictures and never mirrors them: scale(-1, 1) came out upside down there."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter

    from sprigcast.core import drawn

    image = QImage(4, 2, QImage.Format.Format_ARGB32_Premultiplied)
    for x in range(4):
        for y in range(2):
            image.setPixel(x, y, 0xFF000000 | (x * 60) << 16 | y * 200)
    d, whole = drawn.Drawn(20, 10), QImage(20, 10, QImage.Format.Format_ARGB32_Premultiplied)
    whole.fill(0)
    p = QPainter(whole)
    for on in (d, p):
        on.translate(12, 3)
        on.scale(-1, 1)
        on.drawImage(QRectF(2, 1, 4, 2), image)
    p.end()
    ((_key, given, x, y, w, h, turn, crop, _op),) = d.items()
    assert (x, y, w, h, turn, crop) == (6, 4, 4, 2, 0.0, (0, 0, 0, 0))
    assert [given.pixel(i, 1) for i in range(4)] == [whole.pixel(6 + i, 5) for i in range(4)]
