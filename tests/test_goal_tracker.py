"""Goal tracker (store/goal_tracker.py): up to three goals, counted from chat events, in one small card."""

import sys
import types

import pytest

from sprigcast import plugin_hooks, plugin_store
from sprigcast.chat import ChatMessage
from sprigcast.core import painted
from sprigcast.core.source import create_source

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def gt(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "goal_tracker")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    yield sys.modules["sprigcast_plugin_goal_tracker"]
    plugin_store.remove(tmp_path / "plugins", "goal_tracker")


class Host:
    def __init__(self):
        self.saved = []

    def commit_settings(self, sources):
        self.saved.append([dict(s.settings) for s in sources])


def api_with(source):
    return types.SimpleNamespace(col=types.SimpleNamespace(sources=[source]), host=Host())


class Config:
    def __init__(self, settings, kind="goal_tracker"):
        self.kind, self.settings, self.id, self.name = kind, settings, "g1", "Goals"


def test_goals_off_one_leaves_its_line_out(gt):
    rows = gt.goals({"goal_1": "follows", "goal_1_target": 50, "goal_1_count": 12, "goal_2": "", "goal_3": "own",
                     "goal_3_name": "Push-ups", "goal_3_count": 30, "goal_3_target": 20})
    assert [r["n"] for r in rows] == [1, 3]
    assert rows[0]["name"] == "Follows" and rows[0]["share"] == pytest.approx(0.24)
    assert rows[1]["name"] == "Push-ups" and rows[1]["done"] and rows[1]["share"] == 1.0
    assert gt.line_text(rows[0]) == "12 / 50"


def test_events_count_for_the_right_goals(gt):
    settings = {"goal_1": "follows", "goal_1_from": "all", "goal_2": "subs", "goal_2_from": "twitch",
                "goal_3": "bits", "goal_3_from": "all"}
    after = gt.heard(settings, "Follow", "kick", 1)
    assert after["goal_1_count"] == 1 and "goal_2_count" not in after
    assert gt.heard(settings, "Gift Subs", "youtube", 5) is None  # goal 2 is Twitch's subs only
    after = gt.heard(after, "Gift Subs", "twitch", 5)
    assert after["goal_2_count"] == 5  # five gifted subs count five
    assert gt.heard(after, "Cheer", "twitch", 100)["goal_3_count"] == 100
    assert gt.heard(after, "Raid", "twitch", 1) is None
    assert gt.heard(after, "Sub", "twitch", 0) is None  # a "gifting 5" summary: the five lines after it count


def test_a_chat_event_saves_the_new_count(gt):
    source = Config({"goal_1": "subs", "goal_1_from": "all", "goal_1_count": 3, "goal_1_target": 10})
    api = api_with(source)
    plugin_hooks.event_heard(api, ChatMessage(platform="kick", user="", text="x gifted 2 subs", notice=True,
                                              kind="Gift Subs", count=2))
    assert source.settings["goal_1_count"] == 5 and api.host.saved
    plugin_hooks.event_heard(api, ChatMessage(platform="kick", user="a", text="hi"))  # plain chat: nothing
    assert len(api.host.saved) == 1


def test_chats_are_read_only_for_goals_chats_tell(gt):
    own = types.SimpleNamespace(sources=[Config({"goal_1": "own", "goal_2": "", "goal_3": ""})])
    follows = types.SimpleNamespace(sources=[Config({"goal_1": "follows"})])
    assert not plugin_hooks.chat_wanted(own)
    assert plugin_hooks.chat_wanted(follows)
    assert not plugin_hooks.chat_wanted(types.SimpleNamespace(sources=[]))


def test_apps_and_hotkeys_change_a_goal(gt):
    source = Config({"goal_1": "own", "goal_1_count": 0, "goal_1_target": 10, "goal_2": "", "goal_3": ""})
    api = api_with(source)
    assert gt._add(api, {"goal": 1, "amount": 4})["goals"][0]["count"] == 4
    assert gt._set(api, {"goal": 1, "count": "7", "target": 8})["goals"][0] == {
        "goal": 1, "name": "My own", "tracks": "own", "from": "all", "count": 7, "target": 8, "done": False,
        "real": False, "parts": {}, "unread": [], "raiseBy": 0}
    assert gt._set(api, {"goal": 1, "raiseBy": 5})["goals"][0]["raiseBy"] == 5  # Raise Target By (deck update)
    assert source.settings["goal_1_raise"] == 5
    gt._run_hotkey(api, "goal:1:add")
    assert source.settings["goal_1_count"] == 8
    gt._add(api, {"goal": 1, "amount": -20})
    assert source.settings["goal_1_count"] == 0  # never below 0
    with pytest.raises(Exception):
        gt._add(api, {"goal": 4})


def test_the_card_grows_with_its_goals_and_stays_small(gt):
    one = create_source("goal_tracker", "g1", {"goal_1": "follows", "goal_2": "", "goal_3": ""})
    three = create_source("goal_tracker", "g3", {"goal_1": "follows", "goal_2": "subs", "goal_3": "bits"})
    f1, f3 = one.video_frame(), three.video_frame()
    assert f1 is not None and f3 is not None
    assert f1.shape[1] == f3.shape[1] == gt.W
    # (user 2026-12-09, back to the original goal card) a line per goal: it grows by one line each
    assert f1.shape[0] == gt.card_height(1) < f3.shape[0] == gt.card_height(3)
    assert f3[:, :, 3].any()
    assert three.video_frame() is None  # nothing changed: nothing drawn


@pytest.mark.parametrize("look", ["Night Canopy", "Night Canopy Pixel", "Village Post", "Glass", "Christmas",
                                  "Seasonal (Auto)", "Fall"])
def test_every_look_draws_the_line_card(gt, look):
    """User 2026-12-09: the seasonal looks were "stuck in one style"; every look draws the original goal card (a
    line and bar per goal), at its height, with any Corners."""
    from sprigcast.core import style

    base = {**gt.GoalTrackerSource.defaults, "goal_3": "bits"}
    settings = style.apply_look(dict(base), style.LOOKS[look], base)
    rows = gt.goals(settings)
    for corners in ("round", "leaf", "square"):
        image = gt.paint({**settings, "corners": corners}, rows)
        assert (image.width(), image.height()) == (gt.W, gt.card_height(3))


def test_a_goal_with_each_place_under_its_bar_gets_room_for_it(gt, monkeypatch):
    monkeypatch.setitem(gt.READINGS, ("follows", "all"), {"total": 1600, "parts": {"twitch": 1120}, "unread": [],
                                                          "heard": 0})
    settings = {**gt.GoalTrackerSource.defaults, "goal_1_real": True}
    rows = gt.goals(settings)
    image = gt.paint(settings, rows)
    assert image.height() == gt.card_height([True, False]) == gt.card_height(2) + gt.SPLIT


def test_a_goal_can_start_from_your_real_count(gt, monkeypatch):
    """User 2026-12-08: 11 subs with a goal of 20 shows 11 / 20, not 0 / 20, per place or all added together."""
    monkeypatch.setitem(gt.TOTALS, "twitch", lambda tracks: {"subs": 11, "follows": 300}[tracks])
    monkeypatch.setitem(gt.TOTALS, "kick", lambda tracks: 4)

    def hidden(tracks):
        raise ValueError("your channel hides its subscriber count")

    monkeypatch.setitem(gt.TOTALS, "youtube", hidden)
    monkeypatch.setattr(gt, "_signed_in", lambda place: True)
    gt.READINGS.clear()
    settings = {"goal_1": "subs", "goal_1_from": "twitch", "goal_1_real": True, "goal_1_count": 0,
                "goal_1_target": 20, "goal_2": "subs", "goal_2_from": "all", "goal_2_real": True,
                "goal_2_target": 30, "goal_3": "follows", "goal_3_from": "all", "goal_3_real": True}
    assert gt.goals(settings)[0]["count"] == 0  # nothing read yet: the count you set
    for key in (("subs", "twitch"), ("subs", "all"), ("follows", "all")):
        gt._store_reading(key, gt.read_real(*key))
    one, both, follows = gt.goals(settings)
    assert gt.line_text(one) == "11 / 20"
    assert both["count"] == 15 and both["parts"] == {"twitch": 11, "kick": 4}
    assert both["unread"] == ["YouTube doesn't share a member count"]
    assert follows["count"] == 300 and set(follows["unread"]) == {
        "YouTube: your channel hides its subscriber count", "Kick doesn't share a follower count"}
    assert gt._heard_real("Sub", "twitch", 1)  # a sub heard in chat adds on top until the next reading
    assert [g["count"] for g in gt.goals(settings)][:2] == [12, 16]
    gt._store_reading(("subs", "twitch"), gt.read_real("subs", "twitch"))
    assert gt.goals(settings)[0]["count"] == 11  # the platform's own number wins again
    monkeypatch.setattr(gt, "_signed_in", lambda place: False)
    gt._store_reading(("subs", "twitch"), gt.read_real("subs", "twitch"))
    assert gt.goals(settings)[0]["count"] == 11  # nothing read this time: the last good reading stays
    assert gt.read_real("subs", "twitch")["unread"] == ["Sign in to Twitch in Settings › Going Live › Destinations to read it"]
    assert not gt.goals({**settings, "goal_1": "bits"})[0]["real"]  # bits have no total to read
    gt.READINGS.clear()


def test_the_preview_shows_the_real_count_once_read(gt, monkeypatch):
    """(user, build 9: Follows from Twitch with Start From My Real Count showed "1 / 1") the Preview asks for the
    real count too, and shows it as read instead of a made-up count part way to the target."""
    from sprigcast.core import workers

    asked, painted_rows = [], []
    monkeypatch.setattr(workers, "run", lambda job, *a, name="": asked.append(name))
    monkeypatch.setattr(gt, "paint", lambda s, rows, detail=1.0: painted_rows.append(rows))
    gt._ASKED.clear()
    gt.READINGS.clear()
    settings = {"goal_1": "follows", "goal_1_from": "twitch", "goal_1_real": True, "goal_1_count": 0,
                "goal_1_target": 500, "goal_2": "subs", "goal_2_target": 10}
    cls = next(c for c in vars(gt).values() if isinstance(c, type) and hasattr(c, "sample")
               and getattr(c, "defaults", None) and "goal_1_real" in c.defaults)
    painted_rows.clear()
    cls.sample(settings)
    assert asked == ["goal-real-count"]  # read on a worker, rarely
    assert painted_rows[-1][0]["count"] == round(500 * 0.64)  # nothing read yet: the made-up count
    gt.READINGS[("follows", "twitch")] = {"total": 1234, "parts": {"twitch": 1234}, "unread": [], "heard": 0}
    cls.sample(settings)
    assert painted_rows[-1][0]["count"] == 1234 and painted_rows[-1][1]["count"] == 4
    gt.READINGS.clear()
    gt._ASKED.clear()


def test_real_counts_are_asked_for_rarely(gt, monkeypatch):
    from sprigcast.core import workers

    asked = []
    monkeypatch.setattr(workers, "run", lambda job, *a, name="": asked.append(name))
    gt._ASKED.clear()
    settings = {"goal_1": "follows", "goal_1_from": "kick", "goal_1_real": True, "goal_2": "own"}
    gt.ask_real(settings, now=0.0)
    gt.ask_real(settings, now=60.0)
    gt.ask_real(settings, now=gt.READ_EVERY_S + 1)
    gt.ask_real({**settings, "goal_1_real": False}, now=10_000.0)
    assert len(asked) == 2
    gt._ASKED.clear()


def test_a_real_count_from_all_places_shows_each_place_under_the_bar(monkeypatch):
    """User 2026-12-08 ("Please do"): each place's own count under the bar; places that can't tell are left out,
    and one not read yet shows a dash, so the card keeps its size."""
    from sprigcast.store import goal_tracker as g

    monkeypatch.setitem(g.READINGS, ("follows", "all"), {"total": 1600, "parts": {"twitch": 1120}, "unread": [],
                                                         "heard": 0})
    rows = g.goals({"goal_1": "follows", "goal_1_target": 2500, "goal_1_real": True, "goal_1_from": "all"})
    assert g.split_places(rows[0]) == [("twitch", "1,120"), ("youtube", "—")]  # Kick shares no follower count
    rows = g.goals({"goal_1": "follows", "goal_1_target": 2500, "goal_1_real": True, "goal_1_from": "twitch"})
    assert g.split_places(rows[0]) == []


def test_a_passed_goal_reads_reached_plus_the_extra(gt):
    """(Dew 12-08 sweep #31) "6 / 5" looked wrong: the target reached and the extra on top."""
    assert gt.line_text({"count": 6, "target": 5}) == "5 / 5 +1"
    assert gt.line_text({"count": 5, "target": 5}) == "5 / 5"
    assert gt.line_text({"count": 1200, "target": 1000}) == "1,000 / 1,000 +200"


def test_simulate_counts_a_made_up_event_on_its_goal_only(gt):
    """(sweep #31) Simulate: a follow, sub or bits per goal kind switched on; nothing saved."""
    cls = gt.GoalTrackerSource
    s = {**cls.defaults, "goal_1": "follows", "goal_1_from": "twitch", "goal_2": "bits", "goal_3": ""}
    ids = [sid for sid, _label, _place in cls.simulations(s)]
    assert ids == ["twitch:follow", "twitch:cheer"]  # follows only from Twitch; bits are Twitch's own
    rows = gt.simulated_rows({**s, "goal_1_count": 4, "goal_1_target": 5, "goal_2_count": 0}, "twitch:follow")
    assert (rows[0]["count"], rows[0]["done"], rows[1]["count"]) == (5, True, 0)
    src = create_source(gt.KIND, "g1", dict(s))
    before = src.settings["goal_1_count"]
    assert src.simulate("twitch:follow") and not src.simulate("kick:follow")
    assert src.video_frame() is not None and src.settings["goal_1_count"] == before
    pic, sim = cls.sample(s), cls.sample(s, simulation="twitch:follow")
    assert pic is not None and sim is not None and pic != sim


def test_a_long_goal_name_gets_smaller_instead_of_cut(gt, monkeypatch):
    """User 2026-12-11 ("check the other plugins"): words on cards are shown whole; a long name shrinks to fit."""
    from sprigcast.core import cards

    calls = []
    real = cards.fit_small
    monkeypatch.setattr(cards, "fit_small", lambda text, font, room, least=None: calls.append(text) or real(text, font, room, least))
    name = "New Webcam And A Mic"  # 20 letters, the most a Name takes
    settings = {**gt.GoalTrackerSource.defaults, "goal_1_name": name, "goal_1_count": 1600, "goal_1_target": 2000}
    image = gt.paint(settings, gt.goals(settings))
    assert image.width() == gt.W and any(name.lower() in c.lower() for c in calls)


def test_the_name_box_takes_twenty_letters_and_count_greys_with_real_count(gt):
    """User 2026-12-11 "limit title characters so that it does not get clipped"; Count is read, not typed, while
    Start From My Real Count is on."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import SettingsDialog

    app = QApplication.instance()
    cls = gt.GoalTrackerSource
    dialog = SettingsDialog("Goal tracker", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    dialog.build_all_cards()
    dialog.show()
    app.processEvents()
    assert dialog.fields["goal_1_name"].maxLength() == gt.NAME_MOST == 20
    assert dialog.fields["goal_1_count"].isEnabled()
    dialog.fields["goal_1_real"].setChecked(True)
    app.processEvents()
    assert not dialog.fields["goal_1_count"].isEnabled() and dialog.fields["goal_1_target"].isEnabled()
    assert dialog.fields["goal_2_count"].isEnabled()
    dialog.fields["goal_1_real"].setChecked(False)
    app.processEvents()
    assert dialog.fields["goal_1_count"].isEnabled()
    dialog.close()
    long = {**cls.defaults, "goal_1_name": "A Name Typed Before The Limit Came In"}
    assert gt.goals(long)[0]["name"] == "A Name Typed Before"


def test_twenty_letters_fit_beside_a_big_count_uncut(gt, monkeypatch):
    from sprigcast.core import cards

    shown = []
    real = cards.fit_small
    monkeypatch.setattr(cards, "fit_small", lambda text, font, room, least=None:
                        shown.append(real(text, font, room, least)[0]) or real(text, font, room, least))
    for name in ("New Webcam And A Mic", "Road To Partner Goal", "Sub Goal Cozy Pajama"):
        settings = {**gt.GoalTrackerSource.defaults, "goal_1_name": name, "goal_1_count": 9_000,
                    "goal_1_target": 10_000}
        gt.paint(settings, gt.goals(settings))
    assert shown and not any("…" in line for line in shown)


def test_a_line_under_the_switch_says_why_a_count_is_short(gt, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import SettingsDialog

    monkeypatch.setitem(gt.READINGS, ("follows", "all"), {"total": 5, "parts": {"twitch": 5}, "heard": 0,
                                                          "unread": ["Kick doesn't share a follower count"]})
    app = QApplication.instance()
    cls = gt.GoalTrackerSource
    dialog = SettingsDialog("Goal tracker", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    dialog.build_all_cards()
    dialog.show()
    app.processEvents()
    note = dialog.note_labels["goal_1_real"]
    assert note.isHidden()  # switch off: nothing to say
    dialog.fields["goal_1_real"].setChecked(True)
    app.processEvents()
    assert note.text() == "Kick doesn't share a follower count" and not note.isHidden()
    dialog.close()


def test_goal_from_lists_only_places_that_can_give_the_number(gt):
    """(user 2026-12-10 "let goals from only show what can actually be pulled")"""
    ids = lambda tracks: [p for p, _label in gt.from_choices(tracks)]  # noqa: E731
    assert ids("follows") == ["all", "twitch", "youtube"]  # Kick shares no follower count
    assert ids("subs") == ["all", "twitch", "kick"]  # YouTube's members can't be read
    assert ids("bits") == ["twitch"]
    assert ids("own") == ["all", "twitch", "youtube", "kick"]
    cls = next(c for c in vars(gt).values() if isinstance(c, type) and getattr(c, "defaults", None)
               and "goal_1_real" in c.defaults)
    assert cls.follows["goal_2_from"] == ("goal_2", gt.from_choices)


def test_a_goal_raises_itself_once_it_is_met():
    """(user 2026-12-26: "yes" to a setting that raises a goal once it's met) Raise Target By 5: 10 / 10 shows met,
    the next one makes it 11 / 15; a jump past several steps raises as often as it takes; 0 keeps the target."""
    from sprigcast.store import goal_tracker as gt

    base = {"goal_1": "follows", "goal_1_target": 10, "goal_1_raise": 5, "goal_2": "", "goal_3": ""}
    shown = lambda count: (lambda g: (g["count"], g["target"], g["done"]))(gt.goals({**base, "goal_1_count": count})[0])
    assert shown(9) == (9, 10, False)
    assert shown(10) == (10, 10, True)
    assert shown(11) == (11, 15, False)
    assert shown(15) == (15, 15, True)
    assert shown(27) == (27, 30, False)
    assert gt.goals({**base, "goal_1_raise": 0, "goal_1_count": 27})[0]["target"] == 10
    assert gt.goals({**base, "goal_1_count": 3})[0]["target"] == 10  # set back: the target is back too


def test_each_goal_has_its_own_details_panel_named_after_what_it_counts(gt):
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    from sprigcast.app import theme
    from sprigcast.app.settings_dialog import SettingsDialog

    app = QApplication.instance() or QApplication([])
    theme.apply_theme(app)
    cls = gt.GoalTrackerSource
    d = SettingsDialog("Goal Tracker", dict(cls.defaults), dict(cls.defaults), None, cls=cls,
                       collection=SimpleNamespace(scenes=[], sources=[], bloom_key=lambda i: i))
    try:
        d.show()
        d.step_lines[1][0].click()
        frame = d.step_cards["Goal Details"]
        second, third = d.step_panels[frame]
        assert frame.title_words.text() == "Follows" and second.panel.title_words.text() == "Subs"
        assert third.isHidden() and d.fields["goal_2_name"].placeholderText() == "Subs"
        d.fields["goal_1"].setCurrentIndex(d.fields["goal_1"].findData(""))
        d.fields["goal_3"].setCurrentIndex(d.fields["goal_3"].findData("bits"))
        assert frame.isHidden() and third.panel.title_words.text() == "Bits" and not third.isHidden()
        d.step_lines[0][0].click()
        assert d.step_cards["Quick Start"].isVisible()
        d.step_lines[1][0].click()
        assert not frame.isVisible() and second.isVisible()
    finally:
        d.close()


def test_raising_the_target_is_a_switch(gt):
    """(user 2026-12-27) no 0 for off: a switch, and the number under it only while it's on."""
    from types import SimpleNamespace

    from sprigcast.app.settings_dialog import SettingsDialog

    cls = gt.GoalTrackerSource
    saved = {**cls.defaults, "goal_1_raise": 0, "goal_2_raise": 25}
    dialog = SettingsDialog("Goals", dict(cls.defaults), saved, None, cls=cls,
                            collection=SimpleNamespace(scenes=[], sources=[], bloom_key=lambda i: i))
    first, second = (dialog.rows[f"goal_{n}_raise"].switch for n in (1, 2))
    assert not first.isChecked() and second.isChecked()
    assert dialog.values()["goal_1_raise"] == 0 and dialog.values()["goal_2_raise"] == 25
    first.setChecked(True)
    second.setChecked(False)
    assert dialog.values()["goal_1_raise"] == 5 and dialog.values()["goal_2_raise"] == 0
    dialog.close()


def test_a_tiktok_coins_goal_counts_gift_coins_from_tiktok_only(gt):
    """(user 2026-12-30) TikTok gifts, through TikFinity: a goal counts their coins, a Rose ×10 adds 10; bits and
    other places' gifts don't count toward it, and it's only offered where TikFinity runs (Windows)."""
    from sprigcast.chat import tikfinity

    s = {**gt.GoalTrackerSource.defaults, "goal_1": "gifts", "goal_1_from": "all", "goal_1_count": 5,
         "goal_2": "bits", "goal_3": ""}
    message = tikfinity.message_from("gift", {"uniqueId": "fern", "giftName": "Rose", "diamondCount": 1,
                                              "repeatCount": 10, "giftType": 1, "repeatEnd": True})
    assert (message.kind, message.count) == ("Gift", 10)
    after = gt.heard(s, message.kind, message.platform, message.count)
    assert (after["goal_1_count"], after["goal_2_count"]) == (15, 0)
    assert gt.heard(s, "Gift", "twitch", 3) is None and gt.heard(s, "Cheer", "tiktok", 3)["goal_1_count"] == 5
    assert gt.from_choices("gifts") == [("tiktok", "TikTok")]
    assert gt.goals(s)[0]["name"] == "TikTok Coins"  # a saved one shows on every system
    assert ("gifts" in dict(gt.TRACKS)) == (sys.platform == "win32")
    ids = [sid for sid, _l, _p in gt.GoalTrackerSource.simulations(s)]
    assert ids == ["twitch:cheer", "tiktok:cheer"]
    rows = gt.simulated_rows(s, "tiktok:cheer")
    assert (rows[0]["count"], rows[1]["count"]) == (10, 0)


def test_a_saved_coins_goal_shows_its_name_and_big_targets_fit(gt, monkeypatch):
    """(Thyme) on Mac or Linux a coins goal saved on Windows shows as TikTok Coins, never offered to anyone else;
    (Petal) a 1,000,000 coins target is kept whole, not cut to the box's old 100,000 limit."""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication

    from sprigcast.app import theme
    from sprigcast.app.settings_dialog import SettingsDialog

    app = QApplication.instance() or QApplication([])
    theme.apply_theme(app)
    cls = gt.GoalTrackerSource
    monkeypatch.setattr(gt, "TRACKS", [t for t in gt._ALL_TRACKS if t[0] != "gifts"])
    monkeypatch.setattr(cls, "choices", {**cls.choices, **{gt._key(n, ""): gt.TRACKS for n in gt.GOALS}})
    s = {**cls.defaults, "goal_1": "gifts", "goal_1_from": "tiktok", "goal_1_target": 1_000_000,
         "goal_1_count": 125_000}
    d = SettingsDialog("Goal Tracker", dict(cls.defaults), s, None, cls=cls,
                       collection=SimpleNamespace(scenes=[], sources=[], bloom_key=lambda i: i))
    try:
        assert d.fields["goal_1"].currentText() == "TikTok Coins"
        assert d.fields["goal_2"].findData("gifts") < 0  # not offered where it wasn't picked
        assert d.fields["goal_1_target"].value() == 1_000_000 and d.fields["goal_1_count"].value() == 125_000
        assert d.fields["goal_1_target"].maximum() == gt.MOST
    finally:
        d.deleteLater()
