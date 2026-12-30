"""The Streamer Punishments store plugin: screen effects and exercises bought with SprigCast-made rewards."""

import sys
from types import SimpleNamespace

import pytest

from sprigcast import community, plugin_hooks, plugin_store
from sprigcast.chat import ChatMessage
from sprigcast.chat.feed import FEED
from sprigcast.control.native import ApiError
from sprigcast.core import painted
from sprigcast.core.source import create_source, known_kinds
from sprigcast.events import StreamEvent

pytest.importorskip("PySide6.QtWidgets")
_THIS_ACCOUNTS, _ON_THIS_ACCOUNT = community._this_accounts, community.on_this_account


class Api:
    def __init__(self, missing=()):
        self.ran = []
        self.missing = set(missing)
        self.on_air = {"horizontal": {"id": "scene-1", "name": "Game"}}

    def run(self, name, data):
        self.ran.append((name, data))
        if name == "bloom.current":
            return {"onAir": self.on_air}
        if name == "bloom.show":
            self.on_air = {"horizontal": {"id": data["bloom"], "name": data["bloom"]}}
            return {}
        if data.get("source") in self.missing or data.get("sprig") in self.missing:
            raise ApiError("not_found", "No such thing.")
        return {}


@pytest.fixture
def pu(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "punishments")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_punishments"]
    module.TRACK = module.Tracker(tmp_path / "pu.json")
    module.REWARDS.clear()
    for title in ("Curtain", "10 Pushups", "20 Squats"):
        module.REWARDS[title] = community.OwnReward(title, 100)
        module.REWARDS[title].id = title
    module._SETTINGS.clear()
    module._SETTINGS.update({**module.PunishmentsSource.defaults, "exercise_bloom": "Chatting", "grace": 30,
                             "most_exercises": 2})
    module._SEEN[:] = [-1, None]
    FEED.clear()
    calls = []
    monkeypatch.setattr(community, "twitch_call", lambda job, *args: calls.append((job.__name__, args)))
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "connected_account", lambda: "me")
    module.calls = calls
    yield module
    module._SETTINGS.clear()
    plugin_hooks.output_changed("stream", None)
    FEED.clear()
    plugin_store.remove(tmp_path / "plugins", "punishments")
    assert "punishments" not in known_kinds()


def buy(title, user="Fern", ref="x"):
    return StreamEvent("redeem", "twitch", user=user, user_id="1", reward_id=title, ref=ref)


def said(pu):
    return [c[1][1] for c in pu.calls if c[0] == "send_chat"]


def test_lines_are_read(pu):
    assert pu.parse_effects("Curtain | blackout | Game | 10 | 500\nbad line\nX | nope | Game") == [
        pu.Effect("Curtain", "blackout", "Game", 10, 500)]
    assert pu.parse_exercises("Pushups | 10 | 1000\nSquats") == [pu.Exercise("Pushups", 10, 1000),
                                                                pu.Exercise("Squats", 10, 1000)]


def test_an_effect_runs_then_waits_its_turn(pu):
    api = Api()
    assert pu.heard(buy("Curtain")) == "effect"
    assert pu.heard(buy("Curtain", ref="w")) == "yours is still waiting"  # one waiting effect per viewer
    assert ("settle", ("Curtain", "w", False)) in pu.calls
    assert pu.heard(buy("Curtain", user="Moss", ref="y")) == "effect"
    pu.tick(api, pu._SETTINGS, 100.0)
    assert [r for r in api.ran if r[0] != "filters.list"][0] == ("hide.blackout", {"seconds": 10, "source": "Game"})
    assert ("settle", ("Curtain", "x", True)) in pu.calls
    assert said(pu)[-1] == "Fern hit the stream with Curtain for 10s!"
    pu.tick(api, pu._SETTINGS, 105.0)
    assert len([r for r in api.ran if r[0] == "hide.blackout"]) == 1  # still running
    pu.tick(api, pu._SETTINGS, 111.0)
    assert len([r for r in api.ran if r[0] == "hide.blackout"]) == 2


def test_an_effect_that_cant_run_is_refunded(pu):
    api = Api(missing={"Game"})
    pu.heard(buy("Curtain"))
    pu.tick(api, pu._SETTINGS, 100.0)
    assert ("settle", ("Curtain", "x", False)) in pu.calls
    assert said(pu) == ["Fern, Curtain couldn't run: there's no Game. Your points are back."]


def test_an_exercise_counts_down_switches_and_comes_back_on_done(pu):
    api = Api()
    assert pu.heard(buy("10 Pushups"), now=100.0) == "owed"
    assert pu.TRACK.now["phase"] == "grace"
    assert pu.card_words(pu._SETTINGS, 100.0) == ("10 Pushups in 0:30", "from Fern")
    pu.tick(api, pu._SETTINGS, 131.0)
    assert ("bloom.show", {"bloom": "Chatting"}) in api.ran and pu.TRACK.now["phase"] == "doing"
    assert pu.TRACK.card == ("10 Pushups!", "from Fern · a mod types !done")
    assert pu.command("!done", boss=False, settings=pu._SETTINGS, api=api) == ""  # viewers can't
    FEED.push(ChatMessage("twitch", "Mod", "!done", badges=("moderator",)))
    pu.read_chat(api, pu._SETTINGS)  # the first look only notes where chat is
    FEED.push(ChatMessage("twitch", "Mod", "!done", badges=("moderator",)))
    pu.read_chat(api, pu._SETTINGS)
    assert pu.TRACK.now is None and pu.TRACK.totals == {"Pushups": 10}
    assert api.ran[-1] == ("bloom.show", {"bloom": "scene-1"})


def test_done_starts_the_next_owed_exercise(pu):
    """User 2026-12-19: "when multiple is redeemed it only shows one and when i press done for that it does not
    trigger the next one"."""
    api = Api()
    pu.heard(buy("10 Pushups"), now=100.0)
    pu.heard(buy("20 Squats", user="Moss", ref="b"), now=101.0)
    assert pu.TRACK.now["name"] == "Pushups" and [o["name"] for o in pu.TRACK.owed] == ["Squats"]
    pu.tick(api, pu._SETTINGS, 131.0)
    assert pu.command("!done", boss=True, settings=pu._SETTINGS, api=api) == "done"
    assert pu.TRACK.now["name"] == "Squats" and pu.TRACK.now["phase"] == "grace" and pu.TRACK.owed == []
    app = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="punishments", settings={})]), run=api.run)
    assert pu._done(app, {})["month"] == {"Pushups": 10, "Squats": 20}  # punish.done (a Stream Deck key) too
    assert pu.TRACK.now is None


def test_the_stream_limit_refunds(pu):
    pu.heard(buy("10 Pushups"), now=1.0)
    pu.heard(buy("20 Squats", ref="b"), now=2.0)
    assert pu.heard(buy("10 Pushups", ref="c"), now=3.0) == "none left"
    assert ("settle", ("10 Pushups", "c", False)) in pu.calls
    assert [o["name"] for o in pu.TRACK.owed] == ["Squats"]


def test_mod_commands_and_stream_end(pu):
    pu.heard(buy("10 Pushups"), now=1.0)
    pu.heard(buy("20 Squats", ref="b"), now=2.0)
    assert pu.command("!punish off", True, pu._SETTINGS) == "off"
    assert [o["name"] for o in pu.TRACK.owed] == ["Pushups", "Squats"]
    assert pu.command("!punish next", True, pu._SETTINGS) == "next" and pu.TRACK.now["name"] == "Pushups"
    pu.live(True, pu._SETTINGS)
    pu.live(False, pu._SETTINGS)  # the stream ends: back on the list
    assert pu.TRACK.now is None and [o["name"] for o in pu.TRACK.owed] == ["Pushups", "Squats"]
    pu.command("!punishments", False, pu._SETTINGS)
    assert said(pu)[-1] == "Owed: 10 Pushups, 20 Squats. This month: none yet."
    assert pu.command("!punish clear", True, pu._SETTINGS) == "clear" and pu.TRACK.owed == []


def test_the_card_and_apps(pu):
    source = create_source("punishments", "p", {})
    assert not source.video_frame()[..., 3].any()
    pu.heard(buy("10 Pushups"), now=1.0)
    pu.TRACK.card = pu.card_words(pu._SETTINGS, 1.0)
    assert source.video_frame()[..., 3].any()
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="punishments", settings={})]),
                          run=Api().run)
    with pytest.raises(ApiError):
        pu._get(SimpleNamespace(col=SimpleNamespace(sources=[])), {})
    assert pu._get(api, {})["now"]["name"] == "Pushups"
    assert pu._done(api, {})["month"] == {"Pushups": 10}
    with pytest.raises(ApiError):
        pu._done(api, {})


def test_reset_each_month_and_by_hand(pu):
    """User 2026-12-05: leaderboard plugins get the monthly reset, and a reset by hand."""
    from datetime import datetime
    from types import SimpleNamespace

    may, june = datetime(2026, 5, 10).timestamp(), datetime(2026, 6, 2).timestamp()  # noqa: DTZ001
    pu.TRACK.month, pu.TRACK.totals = "2026-05", {"Pushups": 10}
    pu._SETTINGS["monthly_reset"] = False
    pu.TRACK.turn_month(june)
    assert pu.TRACK.totals == {"Pushups": 10}  # keeps adding up
    pu._SETTINGS["monthly_reset"] = True
    pu.TRACK.turn_month(june)
    assert pu.TRACK.totals == {} and pu.TRACK.month == "2026-06"
    pu.TRACK.totals = {"Squats": 20}
    pu.TRACK.owed = [{"name": "Squats", "reps": 20, "viewer": "Fern"}]
    pu.TRACK.reset_month(may)
    assert pu.TRACK.totals == {} and pu.TRACK.owed  # what's owed stays
    added = []
    pu._menu(None, SimpleNamespace(kind="punishments"), lambda label, job: added.append(label))
    assert added == ["Reset This Month"]
    assert pu._hotkeys(SimpleNamespace(sources=[SimpleNamespace(kind="punishments")])) == [
        ("punishments:reset_month", "Streamer Punishments: Reset This Month")]


@pytest.fixture
def qapp_lists():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _cards(pu, qapp_lists, monkeypatch, effects, filters=None, two=False):
    from sprigcast.app import plugin_steps, punishment_cards
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core.scene import Canvas, Filter, Scene, SceneCollection, SceneItem, SourceConfig

    monkeypatch.setattr(plugin_steps, "_needs_sign_in", lambda *a, **k: None)
    cls = pu.PunishmentsSource
    garden = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)] + (
        [Canvas(id="vertical", width=1080, height=1920)] if two else []))
    garden.sources = [
        SourceConfig(id="phone", kind="color", name="A Phone"),
        SourceConfig(id="cam", kind="color", name="Facecam", filters=[
            Filter(id="f1", kind="blur", name="Foggy", settings={"amount": 7}), Filter(id="f2", kind="color", name="Red")])]
    if two:  # each canvas has a sprig of its own
        garden.scenes = [Scene(id="h", name="Main", canvas="horizontal", items=[SceneItem(source="cam")]),
                         Scene(id="v", name="Main", canvas="vertical", items=[SceneItem(source="phone")])]
    saved = {**cls.defaults, "effects": effects}
    dialog = SettingsDialog("Punishments", dict(cls.defaults), saved, None, cls=cls, collection=garden)
    dialog.show()
    qapp_lists.processEvents()
    return dialog, punishment_cards.of(dialog), garden


def test_each_punishment_is_a_card_that_opens(pu, qapp_lists, monkeypatch):
    """(user 2026-12-27) "have them as cards like the plugin store ... one empty one you press it to add"."""
    effects = "Blackout | blackout | Game | 5 | 500"
    dialog, cards, _garden = _cards(pu, qapp_lists, monkeypatch, effects)
    count = 1 + len(pu.parse_exercises(pu.PunishmentsSource.defaults["exercises"]))
    assert len(cards.cards) == count + 1 and not cards.how_panel.isVisible()  # the last one adds
    cards.show_pick.group.button(1).click()  # Filters
    assert len(cards.cards) == 2
    cards.show_pick.group.button(0).click()
    cards.cards[0].clicked.emit()
    assert cards.how_panel.isVisible() and cards.delete_button.isVisible() and dialog.preview_focus == "filter:0"
    assert cards.filter.currentText() == "Curtain"  # an older one goes by its filter's name, and runs as it did
    assert dialog.values()["effects"] == effects  # looking changes nothing
    cards.seconds.setValue(8)
    assert dialog.values()["effects"] == "Blackout | blackout | Game | 8 | 500"
    cards.back_link.click()
    assert dialog.preview_focus is None and not cards.how_panel.isVisible()
    cards.cards[1].clicked.emit()
    assert cards.reps.isVisible() and not cards.leaf.isVisible()
    cards.delete_button.click()
    assert len(cards.cards) == count and cards.page == "cards"
    assert len(pu.parse_exercises(dialog.values()["exercises"])) == count - 2
    dialog.close()


def test_a_filter_card_lists_its_leafs_filters(pu, qapp_lists, monkeypatch):
    """(user 2026-12-27) "you select the leave, then it list the filters on it, and then you select it"."""
    dialog, cards, garden = _cards(pu, qapp_lists, monkeypatch, "")
    before = garden.model_dump()
    cards.cards[-1].clicked.emit()
    assert cards.page == "add" and not cards.delete_button.isVisible()
    cards.kinds["filter"].clicked.emit()
    assert [cards.leaf.itemText(i) for i in range(cards.leaf.count())] == ["Pick a Sprig", "Facecam", "A Phone"]
    cards.leaf.setCurrentIndex(2)
    assert not cards.none_here.isVisible() and cards.filter.findText("Curtain") == 0  # none of its own: ready-made ones
    cards.leaf.setCurrentIndex(1)
    assert not cards.none_here.isVisible() and pu.parse_effects(dialog.values()["effects"]) == []  # none picked yet
    cards.filter.setCurrentIndex(cards.filter.findText("Foggy"))
    assert cards.name.text() == "Foggy"  # its filter's name till you give it yours
    cards.name.setText("Fog | Me")
    effect = pu.parse_effects(dialog.values()["effects"])[0]
    assert (effect.name, effect.effect, effect.target, effect.filter, effect.kind) == ("Fog / Me", "filter", "cam", "f1", "blur")
    assert effect.chat and effect.reward == "none" and effect.ext == "off"
    cards.name.setText("")
    cards.back()
    assert pu.parse_effects(dialog.values()["effects"])[0].name == "New Filter"  # never lost for want of a name
    assert garden.model_dump() == before  # the leaf and its filters are only read
    dialog.close()


def test_a_sprigs_filter_goes_by_its_kind(pu):
    """Each place a sprig is in has a filter of its own, so its card keeps the filter's kind."""
    asked = []

    class Sprig(Api):
        def run(self, name, data):
            asked.append((name, data))
            if "source" in data:
                raise ApiError("not_found", "No such thing.")
            return {"filters": [{"id": "x9", "kind": "blur", "on": False, "settings": {}}]}
    assert pu._run_effect(Sprig(), pu.parse_effects("Foggy | filter | part-1 | 10 | 300 | none | off | chat | blur | blur")[0]) == ""
    assert asked[-1] == ("filter.set", {"sprig": "part-1", "filter": "blur", "on": True})


def test_a_rewards_price_and_the_points_price_stay_apart(pu):
    """(user 2026-12-27) a reward is only picked: its price on Twitch never lands on the line, and the line's points
    price (chat and the extension) never goes to Twitch."""
    from sprigcast.core.scene import SourceConfig

    line = "Barrel Roll | roll | Game | 10 | 150 | r1"
    source = SourceConfig(id="pu-1", kind=pu.KIND, name="Punishments",
                          settings={**pu.PunishmentsSource.defaults, "effects": line, "exercises": ""})
    api = SimpleNamespace(col=SimpleNamespace(sources=[source]), host=SimpleNamespace(commit=lambda *_: None),
                          run=lambda *a: {"onAir": {}})
    roll = community.OwnReward("Barrel Roll", 150)
    roll.id, roll.live_cost, roll._cost_given = "r1", 1000, 150
    pu.REWARDS["Barrel Roll"] = roll
    pu.look_now(api)
    assert source.settings["effects"] == line
    source.settings = {**source.settings, "effects": line.replace("150", "800")}
    pu.look_now(api)
    assert not [c for c in pu.calls if c[0] == "change_reward"]


class Garden(Api):
    """One leaf, Camera, with a Blur filter."""

    def __init__(self, on=False):
        super().__init__()
        self.blur = {"id": "f1", "name": "My Blur", "kind": "blur", "on": on, "settings": {"amount": 7}}

    def run(self, name, data):
        if name.startswith("filter"):
            if data.get("source") != "cam":
                raise ApiError("not_found", "No such thing.")
            if name == "filter.set":
                assert set(data) == {"source", "filter", "on"}  # never its settings
                self.blur["on"] = data["on"]
            return {"filters": [self.blur]}
        return super().run(name, data)


FILTER = "Foggy | filter | cam | 10 | 300 | none | both | chat | f1 | blur"


def test_a_filter_on_a_leaf_goes_on_then_off(pu):
    """(user 2026-12-27) "you select the leaf, then it list the filters on it ... triggers the filter for a period of
    time then deactivates it"."""
    pu._SETTINGS["effects"] = FILTER
    effect = pu.parse_effects(FILTER)[0]
    api = Garden()
    pu.TRACK.effects.append((effect, "Fern", ("points", "twitch:1", 300)))
    pu.tick(api, pu._SETTINGS, 100.0)
    assert api.blur["on"] and api.blur["settings"] == {"amount": 7}
    assert pu.community.load_json(pu.TRACK.path)["lit"]["filter"] == "f1"
    pu.tick(api, pu._SETTINGS, 109.0)
    assert api.blur["on"]
    pu.tick(api, pu._SETTINGS, 110.0)
    assert not api.blur["on"] and pu.TRACK.lit is None
    assert pu.parse_effects("Foggy | filter | cam | 10 | 300") == []  # no filter picked yet


def test_a_filter_left_on_by_a_closed_app_goes_off(pu):
    api = Garden()
    pu.TRACK.effects.append((pu.parse_effects(FILTER)[0], "Fern", ("points", "twitch:1", 300)))
    pu.tick(api, pu._SETTINGS, 100.0)
    pu.TRACK = pu.Tracker(pu.TRACK.path)  # started again
    pu.tick(api, pu._SETTINGS, 1.0)
    assert not api.blur["on"]


def test_blackout_plays_on_a_sprig_and_never_uncovers_what_you_hid(pu):
    """(user 2026-12-29 "does blackout n others work did streamer punishment now?")"""
    from sprigcast import effects
    from sprigcast.control.native import NativeApi
    from sprigcast.core.filters import video_effects
    from sprigcast.core.scene import Filter
    from test_control_api import FakeHost, _collection

    for one in ("hide_it", "freeze", "barrel_roll"):
        assert effects.load(one) is None
    col = _collection()
    api = NativeApi(FakeHost(col))
    sprig = next(s for s in col.sources if s.kind == "scene")
    name = col.part_of(sprig).name

    def line(text):
        return pu.parse_effects(text)[0]

    for kind in ("blackout", "pixelate"):
        assert pu._run_effect(api, line(f"Dark | {kind} | {name} | 10 | 5"), 100.0) == ""
        assert video_effects(sprig.filters).active and pu.TRACK.lit["until"] == 110.0
        pu.TRACK = pu.Tracker(pu.TRACK.path)  # closed in the middle of it, and opened again
        pu.tick(api, pu._SETTINGS, 1.0)
        assert not any(f.enabled for f in sprig.filters) and pu.TRACK.lit is None
    api.run("hide.blackout", {"sprig": name, "seconds": 0})  # the streamer's own
    assert pu._run_effect(api, line(f"Mosaic | pixelate | {name} | 10 | 5"), 100.0) == "it's hidden already"
    assert any(f.kind == "blackout" and f.enabled for f in sprig.filters) and pu.TRACK.lit is None
    cam = next(s for s in col.sources if s.kind != "scene" and s.name == "Cam")
    cam.filters = [Filter(id="s", kind="barrel_roll", name="Spin", settings={"seconds": 3.0, "speed": 0.5}),
                   Filter(id="z", kind="freeze", name="Freeze", enabled=False, settings={"seconds": 5.0}),
                   Filter(id="m", kind="move", name="Glide", enabled=False)]
    assert pu._run_effect(api, line(f"Spin | filter | {cam.id} | 20 | 5 |  | off | chat | s | barrel_roll"), 1.0) == ""
    assert video_effects(cam.filters).spin[:2] == (10.0, 20.0)  # the punishment's seconds, at the filter's own speed
    assert cam.filters[0].settings["seconds"] == 3.0
    api.run("filter.set", {"source": cam.id, "filter": "s", "on": False})
    api.run("filter.set", {"source": cam.id, "filter": "s", "on": True})
    assert video_effects(cam.filters).spin[:2] == (2.0, 3.0)  # switched on by hand: its own again
    import time

    assert pu._run_effect(api, line(f"Ice | filter | {cam.id} | 60 | 5 |  | off | chat | z | freeze"), 1.0) == ""
    assert cam.filters[1].settings["until"] > time.time() + 50 and cam.filters[1].settings["seconds"] == 5.0
    assert "can't be switched on" in pu._run_effect(api, line(f"Go | filter | {cam.id} | 5 | 5 |  | off | chat | m | move"), 1.0)


def test_effects_still_waiting_when_it_closed_give_the_points_back(pu, monkeypatch):
    from sprigcast import viewer_requests

    back = []
    monkeypatch.setattr(viewer_requests, "give_back", lambda *a: back.append(a))
    pu._SETTINGS["effects"] = "Curtain | blackout | Game | 5 | 500 | Curtain"
    assert pu.heard(buy("Curtain", ref="r1")) == "effect"
    assert pu._take(pu._SETTINGS, pu.parse_effects(FILTER)[0], "Moss", ("points", "twitch:2", 300), "Foggy")[0]
    pu.TRACK = pu.Tracker(pu.TRACK.path)
    pu.calls.clear()
    pu.tick(None, pu._SETTINGS, 1.0)
    assert ("settle", ("Curtain", "r1", False)) in pu.calls and back == [("twitch:2", 300, "Moss")]
    pu.TRACK = pu.Tracker(pu.TRACK.path)
    assert pu.TRACK.back == []  # once


def test_a_redeem_before_the_reward_list_is_read_still_plays(pu, monkeypatch):
    """(user 2026-12-29: redeems missed after a restart)"""
    from sprigcast import rewards

    monkeypatch.setattr(community, "_account", lambda: "me")
    monkeypatch.setattr(community, "_this_accounts", _THIS_ACCOUNTS)  # (conftest leaves accounts out)
    monkeypatch.setattr(community, "on_this_account", _ON_THIS_ACCOUNT)
    monkeypatch.setattr(community, "_PICKS_BY_ACCOUNT", {})
    community._REDEEMED.discard(("me", "r-early"))  # (the real set: a list of the same name had replaced it)
    monkeypatch.setattr(community, "_UNREADABLE", set())
    monkeypatch.setitem(rewards.LAST_FOR, "twitch", "")
    reward = community.OwnReward("Early", 5)
    reward.ensure(picked="r-early")
    assert reward.id == ""
    community._heard_redeem(buy("r-other"))
    assert reward.id == ""
    community._heard_redeem(buy("r-early"))
    assert reward.id == "r-early"
    reward.ensure(picked="r-early")
    assert reward.id == "r-early"  # and it stays, so the points can be kept or given back
    reward.ensure(picked="")
    assert reward.id == ""


def test_a_filter_added_from_the_card_starts_off(pu, qapp_lists, monkeypatch):
    from sprigcast.core.scene import Filter

    dialog, cards, garden = _cards(pu, qapp_lists, monkeypatch, "")
    cam, changed = garden.source("cam"), []
    had = {f.id for f in cam.filters}
    cam.filters += [Filter(id="new", kind="blackout", name="Curtain"), Filter(id="go", kind="move", name="Glide")]
    monkeypatch.setattr(dialog, "parent", lambda: type("W", (), {"_changed": staticmethod(lambda: changed.append(1))}))
    cards._switch_off_new("cam", had)
    assert [f.enabled for f in cam.filters] == [True, True, False, False] and changed == [1]
    from sprigcast.core import filter_list

    listed = next(row[2] for row in filter_list.sprigs(garden) if row[0] == "cam")
    assert [f[2] for f in listed] == ["blur", "color", "blackout"]  # one that only moves things can't be picked
    dialog.close()


def test_a_filter_already_on_or_gone_gives_the_points_back(pu, monkeypatch):
    from sprigcast import viewer_requests

    back = []
    monkeypatch.setattr(viewer_requests, "give_back", lambda *a: back.append(a))
    effect = pu.parse_effects(FILTER)[0]
    api = Garden(on=True)
    pu.TRACK.effects.append((effect, "Fern", ("points", "twitch:1", 300)))
    pu.tick(api, pu._SETTINGS, 100.0)
    assert back == [("twitch:1", 300, "Fern")] and pu.TRACK.lit is None and api.blur["on"]  # the streamer's: left on
    assert pu._run_effect(api, pu.replace(effect, filter="gone"), 0.0) == "its filter isn't on that sprig anymore"
    assert pu._run_effect(api, pu.replace(effect, target="nope"), 0.0) == "its sprig is gone"


def test_viewers_buy_with_points_in_chat(pu, monkeypatch):
    from sprigcast import viewer_requests

    paid, purse = [], {"twitch:7": 500}

    def charge(key, cost, place="twitch"):
        if purse.get(key, 0) < cost:
            return "That takes more."
        purse[key] -= cost
        paid.append((key, cost))
        return ""

    monkeypatch.setattr(viewer_requests, "charge", charge)
    pu._SETTINGS.update(effects=FILTER, exercises="Pushups | 10 | 100 | none | off | chat\nSquats | 20 | 100")
    fern = ChatMessage("twitch", "Fern", "", user_id="7")
    assert pu.command("!punish Foggy", False, pu._SETTINGS, None, fern) == "bought"
    assert pu.TRACK.effects[0][0].name == "Foggy" and paid == [("twitch:7", 300)]
    assert pu.command("!punish 10 pushups", False, pu._SETTINGS, None, fern) == "bought"
    assert pu.TRACK.now["name"] == "Pushups"
    assert pu.command("!punish squats", False, pu._SETTINGS, None, fern) == ""  # not switched on for chat
    purse.clear()
    assert pu.command("!punish pushups", False, pu._SETTINGS, None, fern) == "no points"
    assert pu.command("!punish clear", False, pu._SETTINGS, None, fern) == ""  # a mod's word
    assert pu.command("!punish clear", True, pu._SETTINGS, None, fern) == "clear"


def test_a_filter_for_bits_goes_by_its_own_name(pu):
    """Twitch doesn't let Bits go to things a streamer names."""
    pu._SETTINGS.update(effects=FILTER, exercises="", ext_effect_bits=100)
    from sprigcast.core.filters import filter_kind

    assert pu.extension_boosts() == [["f-blur", f"{filter_kind('blur').label} · 10s", 100]]
    assert pu.extension_boost("twitch:1", "Fern", "f-blur")[0] and pu.TRACK.effects[0][0].filter == "f1"


def test_rewards_show_only_while_a_bloom_on_air_holds_it(pu):
    """(user 2026-12-12) Starting Soon without Punishments: its rewards hidden on Twitch; Gameplay, with it inside a
    sprig: shown. Twitch is told only on a change."""
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="pun", kind="punishments", name="Punishments"),
                 SourceConfig(id="sprig-src", kind=PART_KIND, name="Plugins", settings={"scene": "plugins"})],
        scenes=[Scene(id="start", name="Starting", canvas="horizontal", kind="show"),
                Scene(id="game", name="Gameplay", canvas="horizontal", kind="show",
                      items=[SceneItem(source="sprig-src")]),
                Scene(id="plugins", name="Plugins", canvas="horizontal", kind="part", items=[SceneItem(source="pun")])],
        active_scenes={"horizontal": "start"})
    api = Api()
    api.col = col

    def told():
        out = [c[1] for c in pu.calls if c[0] == "change_reward"]
        pu.calls.clear()
        return out

    pu.open_rewards(api)
    assert {(a[0], a[-1]) for a in told()} == {(t, False) for t in pu.REWARDS}  # hidden, not just paused
    pu.open_rewards(api)
    assert told() == []  # no change, no call
    col.active_scenes["horizontal"] = "game"
    pu.open_rewards(api)
    assert {(a[0], a[-1]) for a in told()} == {(t, True) for t in pu.REWARDS}
    col.scenes[2].items[0].visible = False  # its eye off: not active
    pu.open_rewards(api)
    assert {a[-1] for a in told()} == {False}


def test_each_line_answers_to_the_reward_picked_in_its_reward_column(pu, monkeypatch, caplog):
    """User 2026-12-19: a Situps redeem "was not registered". Its reward was made in Tools → Rewards, but nothing
    linked it to the Situps line (Punishments had no reward drop-down), so the redeem looked like another app's.
    Each line now picks its reward; one picked for no line is left alone and said once in the log."""
    import logging

    from sprigcast.core.scene import SourceConfig

    assert pu.parse_exercises("Situps | 15 | 500 | rw-sit\nPushups | 10 | 1000 | none\nSquats | 20")[0].reward == "rw-sit"
    assert pu._pick("none", None, "x") == "" and pu._pick("rw", None, "x") == "rw"
    assert pu._pick("", None, "x") is None and pu._pick("", {"x": "old"}, "x") == "old"
    given = []
    monkeypatch.setattr(community.OwnReward, "ensure", lambda self, title=None, cost=None, picked=None:
                        (given.append((title, picked)), setattr(self, "id", picked or self.id or "")))
    settings = {**pu.PunishmentsSource.defaults, "effects": "", "exercises": "Situps | 15 | 500 | rw-sit\nPushups | 10 | 1000"}
    source = SourceConfig(id="pu-1", kind=pu.KIND, name="Punishments", settings=dict(settings))
    commits = []
    api = SimpleNamespace(col=SimpleNamespace(sources=[source], canvases=None),
                          host=SimpleNamespace(commit=commits.append), run=lambda *a: {"onAir": {}})
    monkeypatch.setattr(community, "settings_of", lambda *_a: dict(source.settings))
    pu.look_now(api)
    assert ("15 Situps", "rw-sit") in given and ("10 Pushups", None) in given  # older line: the one made before
    # the older line gets the reward it runs on written in, so the settings show it
    assert source.settings["exercises"] == "Situps | 15 | 500 | rw-sit\nPushups | 10 | 1000 | 10 Pushups"
    assert pu.heard(buy("rw-sit", ref="s1"), now=0.0) == "owed"
    assert pu.TRACK.now["name"] == "Situps"
    with caplog.at_level(logging.INFO, logger=pu.log.name):
        other = StreamEvent("redeem", "twitch", user="Fern", reward="Situps", reward_id="rw-other", ref="s2")
        assert pu.heard(other) is None and pu.heard(other) is None
    assert sum("isn't picked on any line" in r.message for r in caplog.records) == 1


def test_looking_again_makes_no_new_rewards(pu):
    """(Dew, build 21 idle 8 h) each look made a fresh OwnReward that joined community._REWARDS for good: about
    34,000 more Python objects an hour, and every reward lookup slower."""
    from sprigcast.core.scene import SourceConfig

    settings = {**pu.PunishmentsSource.defaults, "effects": "Barrel Roll | roll | Game | 10 | 150 |",
                "exercises": "Pushups | 10 | 1000 | 10 Pushups"}
    source = SourceConfig(id="pu-1", kind=pu.KIND, name="Punishments", settings=dict(settings))
    api = SimpleNamespace(col=SimpleNamespace(sources=[source]), host=SimpleNamespace(commit=lambda *_: None),
                          run=lambda *a: {"onAir": {}})
    pu.look_now(api)
    before = len(community._REWARDS)
    for _ in range(5):
        pu.look_now(api)
    assert len(community._REWARDS) == before


def test_limits_and_bits_are_switches(pu):
    """(user 2026-12-27) no 0 for off: the exercise limit and the two Bits prices each have a switch."""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import SettingsDialog

    QApplication.instance() or QApplication([])
    cls = pu.PunishmentsSource
    dialog = SettingsDialog("Punishments", dict(cls.defaults), {**cls.defaults, "most_exercises": 0}, None, cls=cls,
                            collection=SimpleNamespace(scenes=[], sources=[], bloom_key=lambda i: i))
    assert not dialog.rows["most_exercises"].switch.isChecked()
    dialog.rows["most_exercises"].switch.setChecked(True)
    dialog.rows["ext_effect_bits"].switch.setChecked(False)
    values = dialog.values()
    assert (values["most_exercises"], values["ext_effect_bits"], values["ext_exercise_bits"]) == (5, 0, 250)
    dialog.close()


def test_one_list_of_filters_the_sprigs_own_then_ready_made(pu, qapp_lists, monkeypatch):
    """(user 2026-12-29) "find a way to make it integrate neatly": one list, one set of names, old lines the same."""
    from sprigcast.core.scene import Filter

    line = "Lights Out | blackout | cam | 5 | 500 | none | off | chat"
    dialog, cards, garden = _cards(pu, qapp_lists, monkeypatch, line)
    cards.cards[0].clicked.emit()

    def listed():
        return [cards.filter.itemText(i) for i in range(cards.filter.count()) if cards.filter.itemText(i)]

    assert listed() == ["Foggy", "Red", "Curtain", "Mosaic", "Spin", "Freeze", "Flip"]
    assert cards.filter.currentText() == "Curtain" and dialog.values()["effects"] == line
    cards.filter.setCurrentIndex(cards.filter.findText("Flip"))
    assert dialog.values()["effects"] == "Lights Out | flip | cam | 5 | 500 | none | off | chat |  | "
    cards.filter.setCurrentIndex(cards.filter.findText("Foggy"))
    assert dialog.values()["effects"] == "Lights Out | filter | cam | 5 | 500 | none | off | chat | f1 | blur"
    # once SprigCast has added one, it's the sprig's own, and the list says it once
    garden.source("cam").filters.append(Filter(id="f3", kind="blackout", name="Blackout", enabled=False))
    cards.items[0].parts = line.split(" | ")
    cards.open(cards.items[0])
    assert listed() == ["Foggy", "Red", "Curtain", "Mosaic", "Spin", "Freeze", "Flip"]
    assert cards.filter.currentData() == "f3" and dialog.values()["effects"] != ""
    dialog.close()


def test_a_new_punishment_takes_a_ready_made_ones_name(pu, qapp_lists, monkeypatch):
    from sprigcast.core.scene import SourceConfig

    dialog, cards, garden = _cards(pu, qapp_lists, monkeypatch, "")
    garden.sources.append(SourceConfig(id="mic", kind="audio_input", name="Mic"))
    cards.cards[-1].clicked.emit()
    cards.kinds["filter"].clicked.emit()
    cards.leaf.setCurrentIndex(cards.leaf.findText("A Phone"))  # none of its own: the ready-made ones are there
    assert cards.filter.itemText(0) == "Curtain" and cards.filter.currentIndex() == -1 and not cards.none_here.isVisible()
    cards.filter.setCurrentIndex(cards.filter.findText("Mosaic"))
    assert cards.name.text() == "Mosaic"
    cards.filter.setCurrentIndex(cards.filter.findText("Spin"))
    assert cards.name.text() == "Spin"  # it follows the pick till you type a name
    cards.leaf.setCurrentIndex(cards.leaf.findText("Mic"))
    assert cards.name.text() == "New Filter" and pu.parse_effects(dialog.values()["effects"]) == []  # a sound has none
    cards.leaf.setCurrentIndex(cards.leaf.findText("A Phone"))
    cards.filter.setCurrentIndex(0)
    cards.name.setText("Round We Go")
    cards.filter.setCurrentIndex(cards.filter.findText("Mosaic"))
    assert cards.name.text() == "Round We Go"
    assert pu.parse_effects(dialog.values()["effects"])[0].effect == "pixelate"
    dialog.close()


def test_an_old_name_still_answers_in_chat(pu, monkeypatch):
    from sprigcast import viewer_requests

    monkeypatch.setattr(viewer_requests, "charge", lambda key, cost: "")
    settings = {**pu._SETTINGS, "exercises": "", "effects": "Mosaic | pixelate | cam | 5 | 100 | none | off | chat\n"
                "My Spin | filter | cam | 5 | 100 | none | off | chat | f1 | barrel_roll"}
    for typed, who in (("hide it", "A"), ("Mosaic", "B"), ("barrel roll", "C"), ("spin", "D"), ("my spin", "E")):
        assert pu.chat_buy("twitch:1", who, typed, settings) == "bought", typed
    assert pu.chat_buy("twitch:1", "F", "blackout", settings) == ""


def test_the_sample_lines_keep_the_rewards_made_under_their_old_names(pu, monkeypatch):
    pu.REWARDS.clear()
    monkeypatch.setattr(community, "settings_of", lambda *_a: dict(pu.PunishmentsSource.defaults))
    monkeypatch.setattr(community.OwnReward, "ensure", lambda self, *a, **k: None)
    pu.look_now(None)
    assert pu.REWARDS["Curtain"].key == "Blackout" and pu.REWARDS["Freeze"].key == "Freeze Frame"


def test_a_flip_filter_lasts_the_punishments_seconds(pu, monkeypatch):
    """(user 2026-12-29 "If a filter already have a turn off option how would it work?") the punishment's time wins,
    and by hand the filter's own time counts again."""
    asked = []
    row = {"id": "f1", "kind": "hang", "on": False, "settings": {"seconds": 5}}
    monkeypatch.setattr(pu.time, "time", lambda: 1000.0)
    api = Api()
    api.run = lambda name, data: asked.append((name, data)) or {"filters": [row]}
    effect = pu.parse_effects("Over | filter | cam | 10 | 300 | none | off | chat | f1 | hang")[0]
    assert pu._run_effect(api, effect) == ""
    assert asked[-1] == ("hang.start", {"source": "cam", "seconds": 10}) and pu.TRACK.lit is None
    row.update(on=True, settings={"seconds": 5, "until": 900.0})  # closed in the middle: still on, its time is up
    assert pu._run_effect(api, effect) == ""
    row["settings"] = {"seconds": 5}  # by hand
    assert pu._run_effect(api, effect) == "it's on already"

    from sprigcast.core import filters
    from sprigcast.core.scene import Filter

    flip = Filter(id="f1", kind="hang", name="Flip", enabled=False, settings={"seconds": 5, "until": 900.0})
    filters.switch(flip, True)
    assert flip.enabled and "until" not in flip.settings


def _gift(name, user="Rosa", count=1):
    return StreamEvent("cheer", "tiktok", user=user, user_id="77", amount=count,
                       reward=f"{name} ×{count}" if count > 1 else name)


def test_tiktok_gifts_play_the_card_that_picked_them(pu, monkeypatch):
    """(user 2026-12-30 "Set it up to start using gifts") a gift picked on a card plays it."""
    from sprigcast import chat_bot

    tiktok = []
    monkeypatch.setattr(pu, "GIFTS_ON", True)
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), **_: tiktok.append((text, places)))
    pu._SETTINGS["effects"] = "Curtain | blackout | Game | 10 | 500 |  | off |  |  |  | Rose"
    pu._SETTINGS["exercises"] = "Pushups | 10 | 1000 |  | off |  | hand  hearts\nSquats | 20 | 1000"
    assert pu.parse_effects(pu._SETTINGS["effects"])[0].gift == "Rose"
    assert pu.parse_exercises(pu._SETTINGS["exercises"])[1].gift == ""
    assert pu.heard(_gift("Galaxy")) is None  # no card has it: just a gift
    assert pu.heard(_gift("Rose", count=10)) == "effect"  # a streak is one gift
    assert pu.heard(_gift("rose", count=3)) == "effect"  # a gift can't be given back: not one waiting each
    assert tiktok[0] == ("Rosa sent Rose: Curtain!", ("tiktok",))
    api = Api()
    pu.tick(api, pu._SETTINGS, 100.0)
    assert [r for r in api.ran if r[0] != "filters.list"][0] == ("hide.blackout", {"seconds": 10, "source": "Game"})
    assert pu.heard(_gift("Hand Hearts")) == "owed"
    started = pu.TRACK.now or pu.TRACK.owed[-1]  # nothing in progress: it starts at once
    assert (started["name"], started["reps"], started["viewer"]) == ("Pushups", 10, "Rosa")
    assert pu.heard(StreamEvent("cheer", "twitch", user="Fern", amount=100, reward="Rose")) is None  # Bits aren't gifts


def test_a_gift_effect_that_cant_run_is_said_on_tiktok(pu, monkeypatch):
    from sprigcast import chat_bot

    tiktok = []
    monkeypatch.setattr(pu, "GIFTS_ON", True)
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), **_: tiktok.append(text))
    pu._SETTINGS["effects"] = "Curtain | blackout | Game | 10 | 500 |  | off |  |  |  | Rose"
    pu.heard(_gift("Rose"))
    pu.tick(Api(missing={"Game"}), pu._SETTINGS, 100.0)
    assert tiktok[-1] == "Rosa, thanks for the Rose! Curtain couldn't run: there's no Game."
    assert not [c for c in pu.calls if c[0] == "settle"]  # nothing to give back


def test_tiktok_gifts_do_nothing_off_windows(pu, monkeypatch):
    monkeypatch.setattr(pu, "GIFTS_ON", False)
    pu._SETTINGS["effects"] = "Curtain | blackout | Game | 10 | 500 |  | off |  |  |  | Rose"
    assert pu.heard(_gift("Rose")) is None


def test_a_card_saves_its_gift_and_a_line_without_one_stays_as_it_was():
    from sprigcast.app import punishment_cards as pc

    old = pc.Punishment(pc.EXERCISE, ["Pushups", "10", "1000", "none", "off", "chat"])
    old.put("gift", "")
    assert old.line() == "Pushups | 10 | 1000 | none | off | chat"  # byte for byte
    old.put("gift", "Hand Hearts")
    assert old.line() == "Pushups | 10 | 1000 | none | off | chat | Hand Hearts"
    effect = pc.Punishment(pc.FILTER, ["Mosaic", "pixelate", "Game", "10", "500"])
    effect.put("gift", "Rose")
    assert effect.get("gift") == "Rose" and effect.line().endswith("| Rose") and effect.line().count("|") == 10


def test_a_punishment_plays_on_a_second_sprig_too(pu):
    """(user 2026-12-30) "Punishments should affect both canvases"."""
    from sprigcast import effects
    from sprigcast.control.native import NativeApi
    from sprigcast.core.scene import Filter
    from test_control_api import FakeHost, _collection

    for one in ("hide_it", "freeze", "barrel_roll"):
        assert effects.load(one) is None
    col = _collection()
    api = NativeApi(FakeHost(col))
    cam, tall = (next(s for s in col.sources if s.id == i) for i in ("cam", "alert"))

    def on():
        return [[f.kind for f in s.filters if f.enabled] for s in (cam, tall)]

    def play(line, now=100.0):
        effect = pu.parse_effects(line)[0]
        return pu._run_effect(api, effect, now)

    dark = "Dark | blackout | cam | 10 | 5 |  | off |  |  |  |  |  | alert"
    assert pu.parse_effects(dark)[0].also == "alert" and pu.parse_effects("Dark | blackout | cam")[0].also == ""
    assert play(dark) == "" and on() == [["blackout"], ["blackout"]]
    pu.tick(api, pu._SETTINGS, 109.0)
    assert on() == [["blackout"], ["blackout"]]
    pu.tick(api, pu._SETTINGS, 110.0)
    assert on() == [[], []] and pu.TRACK.lit is None
    assert play(dark) == ""
    pu.TRACK = pu.Tracker(pu.TRACK.path)  # closed in the middle of it, and opened again: both go off
    pu.tick(api, pu._SETTINGS, 1.0)
    assert on() == [[], []]
    # hidden by hand on one: it plays on the other, and the streamer's own stays
    api.run("hide.blackout", {"source": "cam", "seconds": 0})
    assert play(dark) == "" and on() == [["blackout"], ["blackout"]]
    pu.tick(api, pu._SETTINGS, 110.0)
    assert on() == [["blackout"], []]
    api.run("hide.blackout", {"source": "alert", "seconds": 0})
    assert play(dark) == "it's hidden already" and pu.TRACK.lit is None  # on neither: the points go back
    api.run("hide.show", {"source": "cam"})
    api.run("hide.show", {"source": "alert"})
    assert play(dark.replace("| cam |", "| gone |")) == "" and on() == [[], ["blackout"]]
    pu.tick(api, pu._SETTINGS, 110.0)
    # the sprig's own filter: the second one's of the same kind, by its own id; a ready-made one is added when missing
    cam.filters = [Filter(id="b1", kind="blur", name="B", enabled=False), Filter(id="d1", kind="blackout", name="D", enabled=False)]
    tall.filters = [Filter(id="b2", kind="blur", name="B", enabled=False)]
    for line in ("Fog | filter | cam | 10 | 5 |  | off |  | b1 | blur |  |  | alert",
                 "Dark | filter | cam | 10 | 5 |  | off |  | d1 | blackout |  |  | alert"):
        kind = line.split(" | ")[9]
        assert play(line) == "" and on() == [[kind], [kind]]
        pu.tick(api, pu._SETTINGS, 110.0)
        assert on() == [[], []] and pu.TRACK.lit is None
    assert play("Ice | freeze | cam | 10 | 5 |  | off |  |  |  |  |  | alert") == "" and on() == [["freeze"], ["freeze"]]


def test_a_card_picks_the_second_sprig(pu, qapp_lists, monkeypatch):
    line = "Dark | blackout | cam | 5 | 500 | none | off | chat"
    dialog, cards, _garden = _cards(pu, qapp_lists, monkeypatch, line)
    cards.cards[0].clicked.emit()
    assert not cards.also.isVisible()  # one canvas: nothing to ask
    dialog.close()
    dialog, cards, _garden = _cards(pu, qapp_lists, monkeypatch, line, two=True)
    cards.cards[0].clicked.emit()

    def listed():
        return [cards.also.itemText(i) for i in range(cards.also.count())]

    assert cards.also.isVisible() and listed() == ["None", "A Phone"] and dialog.values()["effects"] == line
    cards.also.setCurrentIndex(1)
    assert dialog.values()["effects"] == line + " |  |  |  |  | phone"
    assert pu.parse_effects(dialog.values()["effects"])[0].also == "phone"
    cards.back()
    assert cards._note(cards.items[0])[0] == "Facecam + A Phone"
    cards.cards[0].clicked.emit()
    assert cards.also.currentText() == "A Phone"
    cards.filter.setCurrentIndex(cards.filter.findText("Mosaic"))
    assert cards.also.currentText() == "A Phone"
    cards.filter.setCurrentIndex(cards.filter.findText("Foggy"))  # A Phone has none of that kind
    assert not cards.also.isVisible() and pu.parse_effects(dialog.values()["effects"])[0].also == ""
    cards.filter.setCurrentIndex(cards.filter.findText("Curtain"))
    cards.also.setCurrentIndex(1)
    _garden.scenes[1].items.append(_garden.scenes[0].items[0])  # Facecam on both canvases now
    cards.opened.put("also", "")
    cards._list_leaves(cards.opened)
    assert not cards.also.isVisible()
    cards.opened.put("also", "phone")
    cards.leaf.setCurrentIndex(cards.leaf.findText("A Phone"))  # never on itself twice
    assert pu.parse_effects(dialog.values()["effects"] or line)[0].also == ""
    cards.add("exercise")
    assert not cards.also.isVisible()
    dialog.close()


def test_a_sprig_on_both_canvases_needs_no_second_one():
    """The same sprig placed on both (or linked) gets its filters on both already."""
    from sprigcast.core import filter_list
    from test_control_api import _collection

    shown = filter_list.on_canvases(_collection())
    assert {"cam", "p-frame", "alert"} <= shown["horizontal"] and {"cam", "p-frame", "alert"} <= shown["vertical"]
