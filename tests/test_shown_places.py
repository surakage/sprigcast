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


OPENED = []


@pytest.fixture(autouse=True)
def _pop_ups_gone():
    """Closed isn't gone: the ~270 pop-ups this file opens stayed alive, and the next file's theme change restyled every
    one of them until CI's 5 minutes were up (exit code 139 in test_slider_handle, PR 3151, 2026-12-31)."""
    yield
    from PySide6.QtCore import QCoreApplication, QEvent

    while OPENED:
        d = OPENED.pop()
        d.deleteLater()
        QCoreApplication.sendPostedEvents(d, QEvent.Type.DeferredDelete)


def opened(cls, settings=None):
    from sprigcast.app.settings_dialog import SettingsDialog

    OPENED.append(SettingsDialog(cls.label, dict(cls.defaults), {**cls.defaults, **(settings or {})}, None, cls=cls))
    return OPENED[-1]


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


@pytest.mark.parametrize("name, cls", PLUGINS, ids=[n for n, _ in PLUGINS])
def test_signed_out_only_the_reward_lists_are_locked_and_one_line_says_sign_in(sign_in, monkeypatch, name, cls):
    """Petal 12-31: Fan Crown, First Five, Roll Call and Punishments locked their title and left the rewards open,
    while the rest locked nothing. One rule for all of them."""
    from sprigcast.app import shown_places

    monkeypatch.setitem(sys.modules, cls.__module__, MODULES[name])
    picks = {k: place for k, (place, _held) in (getattr(cls, "reward_picks", None) or {}).items()}
    sign_in()
    d = opened(cls, {k: f"r-{k}" for k in picks})
    try:
        for key, box in d.fields.items():
            if key in picks:
                assert not box.isEnabled() and shown_places.NAMES[picks[key]] in box.toolTip(), (name, key)
        assert all(row.isEnabled() for row in d.rows.values() if row is not None), name
        wanted = bool(getattr(d, "stepped", False) and shown_places.sign_in_for(cls))
        assert len(getattr(d, "sign_in_buttons", [])) == wanted, name
        assert {**d._kept, **d.values()}.items() >= {k: f"r-{k}" for k in picks}.items()  # a locked pick stays saved
    finally:
        d.close()
    sign_in(*ALL)
    d = opened(cls)
    try:
        assert not getattr(d, "sign_in_buttons", []) and all(d.fields[k].isEnabled() for k in picks), name
    finally:
        d.close()


def test_the_title_stays_open_on_a_platform_the_plugin_has_no_reward_on(sign_in):
    """Signed in to YouTube alone, Fan Crown's whole first step was gone: its rewards are, its title isn't."""
    cls = _plugin("fan_crown").FanCrownSource
    sign_in("youtube")
    d = opened(cls)
    try:
        assert "title" in d.fields and "reward_id" not in d.fields and len(d.sign_in_buttons) == 1
    finally:
        d.close()


def test_a_punishments_rewards_are_locked_signed_out_and_the_rest_open(sign_in):
    from sprigcast.app import punishment_cards

    cls = _plugin("punishments").PunishmentsSource
    for mine, open_ in (((), False), (("twitch", "kick"), True)):
        sign_in(*mine)
        d = opened(cls)
        try:
            page = punishment_cards.of(d)
            assert page.reward.isEnabled() is open_ and page.kick.isEnabled() is open_
            assert page.points.isEnabled() and page.chat.isEnabled() and page.name.isEnabled()
        finally:
            d.close()


def test_one_box_for_several_platforms_is_unlocked_again(sign_in):
    from PySide6.QtWidgets import QComboBox

    from sprigcast.app import shown_places

    sign_in("kick")
    box = QComboBox()
    shown_places.lock(box, "twitch")
    assert not box.isEnabled()
    shown_places.lock(box, "kick")
    assert box.isEnabled()
