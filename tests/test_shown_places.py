"""(user 2026-12-30) a plugin's settings show the signed-in platforms only: "if twitch only show twitch, if kick only
that, tiktok if signed in and connected to tikfinity"."""
import itertools
import sys
from pathlib import Path

import pytest

import sprigcast
from sprigcast import plugin_store
from test_plugin_steps import _plugin

ALL = ("twitch", "youtube", "kick", "tiktok")
MIXES = [set(m) for n in range(5) for m in itertools.combinations(ALL, n)]


@pytest.fixture
def sign_in(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import accounts_page
    from sprigcast.chat import tikfinity

    QApplication.instance() or QApplication([])
    mine = set()
    monkeypatch.setattr(accounts_page, "signed_in_as", lambda p: p if p in mine else "")
    monkeypatch.setattr(tikfinity, "SUPPORTED", True)
    monkeypatch.setattr(tikfinity, "enabled", lambda: "tiktok" in mine)

    def signed(*places):
        mine.clear()
        mine.update(places)

    return signed


MODULES = {}


def classes():
    for path in sorted((Path(sprigcast.__file__).parent / "store").glob("[a-z]*.py")):
        module = _plugin(path.stem)
        if len((getattr(module, "PLUGIN", None) or {}).get("platforms") or ()) > 1 or path.stem in ("live_count", "goal_tracker"):
            for cls in vars(module).values():
                if isinstance(cls, type) and cls.__module__ == module.__name__ and isinstance(getattr(cls, "defaults", None), dict):
                    MODULES[path.stem] = module
                    yield path.stem, cls
                    break


def opened(cls, settings=None):
    from sprigcast.app.settings_dialog import SettingsDialog

    return SettingsDialog(cls.label, dict(cls.defaults), {**cls.defaults, **(settings or {})}, None, cls=cls)


PLUGINS = list(classes())


@pytest.mark.parametrize("name, cls", PLUGINS, ids=[n for n, _ in PLUGINS])
def test_only_signed_in_platforms_show_and_the_rest_stay_saved(sign_in, monkeypatch, name, cls):
    from sprigcast.app import shown_places

    monkeypatch.setitem(sys.modules, cls.__module__, MODULES[name])  # (another test may have taken it out since)

    picks = {k: f"r-{k}" for k in getattr(cls, "reward_picks", None) or {}}
    for mine in ({"twitch"}, {"kick"}, {"youtube"}, {"tiktok"}, {"twitch", "kick"}, set(ALL), set()):
        sign_in(*mine)
        d = opened(cls, picks)
        try:
            shown = {p for k in d.fields if (p := shown_places.place_of(cls, k)) and k in {*cls.defaults, *picks}}
            if mine - {"tiktok"} and not getattr(cls, "place_tabs", False):  # (Live Count can't read TikTok)
                assert shown <= mine, (name, mine, shown)
                assert all(d.rows.get(k) is None for k in d.places_away)
            saved = d.saved_settings() if hasattr(d, "saved_settings") else {**d._kept, **d.values()}
            for key, value in {**cls.defaults, **picks}.items():
                if key in d.places_away:
                    assert saved.get(key, value) == value, (name, mine, key)
            assert all(saved[k] == v for k, v in picks.items())
        finally:
            d.close()


def test_nothing_signed_in_shows_every_platform_and_one_line_to_sign_in(sign_in):
    module = _plugin("letter_race")
    cls = module.LetterRaceSource
    for mine, buttons in ((set(), 1), ({"kick"}, 0)):
        sign_in(*mine)
        d = opened(cls)
        try:
            assert len(getattr(d, "sign_in_buttons", [])) == buttons
            assert ("play_twitch" in d.fields) is not bool(mine) and "play_kick" in d.fields
        finally:
            d.close()


def test_a_basket_card_and_a_places_list_follow_whats_signed_in(sign_in):
    from sprigcast.app import shown_places

    cls = _plugin("critter_catch").CritterCatchSource
    sign_in("kick")
    d = opened(cls, {"jar_reward_id": "mine"})
    try:  # the Baskets cards open by their Twitch reward: Kick's stands in for it
        assert "kick_jar_reward_id" in d.fields and "jar_reward_id" not in d.fields
        assert "kick_jars" in d.fields and "jar_rewards" not in d.fields  # by their names: Kick Rewards, Twitch Rewards
        assert any(getattr(grid, "kind", "") == "page" for grid in d.card_grids)
        assert d.canvas_choices()["jar_reward_id"] == "mine"
    finally:
        d.close()
    places = [("all", "All Places"), ("twitch", "Twitch"), ("kick", "Kick")]
    assert [p for p, _ in shown_places.offered(places, "all")] == ["all", "kick"]
    assert shown_places.offered(places, "twitch") == places  # the picked one is never dropped
    assert shown_places.offered([("a", "A"), ("kick", "K")], "a") == [("a", "A"), ("kick", "K")]


def test_a_table_leaves_out_a_hidden_platforms_column_and_keeps_its_part(sign_in):
    from sprigcast.app.table_editor import TableEditor

    columns = (("Name", "text", ""), ("Reward", "reward", ("twitch", "")), ("Kick Reward", "reward", ("kick", "")))
    table = TableEditor("sloth | t1 | k1\nfox", columns, gone={"twitch"})
    assert [c[0] for c in table.columns] == ["Name", "Kick Reward"] and table.text() == "sloth | t1 | k1\nfox"


def test_a_punishments_ways_follow_whats_signed_in(sign_in):
    from sprigcast.app import punishment_cards

    cls = _plugin("punishments").PunishmentsSource
    for mine, hidden in (({"twitch"}, {"kick", "gift"}), ({"kick", "tiktok"}, {"reward", "ext"})):
        sign_in(*mine)
        d = opened(cls)
        try:
            page = punishment_cards.of(d)
            assert {n for n in ("reward", "kick", "ext", "gift") if page.rows[n].isHidden()} == hidden
        finally:
            d.close()


def test_a_goal_counts_only_what_a_signed_in_platform_gives(sign_in):
    cls = _plugin("goal_tracker").GoalTrackerSource
    sign_in("kick")
    d = opened(cls, {"goal_2": "gifts"})
    try:
        first, second = ({d.fields[k].itemData(i) for i in range(d.fields[k].count())} for k in ("goal_1", "goal_2"))
        assert not {"bits", "gifts"} & first and "subs" in first
        assert "gifts" in second and d.values()["goal_2"] == "gifts"  # (picked before: it stays)
    finally:
        d.close()


def test_alerts_has_a_step_only_for_signed_in_platforms(sign_in):
    cls = _plugin("alerts").AlertsSource
    places = {"Twitch", "YouTube", "Kick", "TikTok"}
    for mine, shown in ((("kick",), {"Kick"}), (("twitch", "tiktok"), {"Twitch", "TikTok"}), ((), places)):
        sign_in(*mine)
        d = opened(cls, {"youtube_follow_text": "Mine"})
        try:
            assert places & set(d.step_cards) == shown and "My Alerts" in d.step_cards
            assert d.canvas_choices()["youtube_follow_text"] == "Mine"
        finally:
            d.close()
