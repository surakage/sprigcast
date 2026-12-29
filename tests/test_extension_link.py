"""The Twitch extension link: what's sent (boards fit 4 KB, only Twitch journals, only changes) and picks applied."""

import json

from sprigcast import extension_link as ext


def test_next_reset_rolls_the_year():
    assert ext.next_reset("2026-12") == "Jan 1"
    assert ext.next_reset("2026-03") == "Apr 1"
    assert ext.next_reset("") == ""


def test_snapshot_shows_only_plugins_on_and_fits():
    files = {"fan_crown": {"month": "2026-12", "board": {str(i): {"name": f"Viewer{i}" * 3, "points": 1000 - i}
                                                          for i in range(40)}},
             "roll_call": {"month": "2026-12", "rows": {"a": {"name": "Ann", "count": 3}, "b": {"name": "Bo", "count": 0}}}}
    text = ext.snapshot({"fan_crown", "roll_call", "chat_walkers", "something_else"}, files,
                        {"fan_crown": True, "roll_call": False})
    shown = json.loads(text)
    assert len(text) <= ext.MAX_SNAPSHOT
    assert shown["on"] == ["chat_walkers", "fan_crown", "roll_call"]
    assert shown["boards"]["fan_crown"]["rows"][0] == ["Viewer0Viewer0Viewer0"[:25], 1000]
    assert len(shown["boards"]["fan_crown"]["rows"]) == ext.BOARD_ROWS
    assert shown["boards"]["fan_crown"]["resets"] == "Jan 1"
    assert shown["boards"]["roll_call"] == {"rows": [["Ann", 3]]}  # no zero rows; no reset when not monthly


def test_only_twitch_journals():
    keepers = {"twitch:123": {"name": "Ann", "v": "6", "g": "0"}, "youtube:UCx": {"name": "Bo", "v": "2"},
               "twitch:notanid": {"name": "C"}}
    assert ext.twitch_journals(keepers) == {"123": {"name": "Ann", "v": "6", "g": "0", "title": ""}}
    # the level each was caught at rides along, two hex digits a caught critter in number order
    keepers["twitch:123"]["lv"] = {"2": 31, "1": 5, "9": 77}
    assert ext.twitch_journals(keepers)["123"]["lv"] == "051f"
    assert ext.caught_levels({"v": "6", "lv": {"1": 0}}) == "" and ext.caught_levels({"v": "zz", "lv": {"1": 3}}) == ""


def test_jobs_send_only_what_changed(monkeypatch):
    files = {"critter-catch.json": {"season": 2, "keepers": {"twitch:1": {"name": "Ann", "v": "2", "g": "", "month": 1}}}}
    monkeypatch.setattr(ext.community, "account_file", lambda name: name)  # (the signed-in account's file)
    monkeypatch.setattr(ext.community, "load_json", lambda path: files.get(path, {}))
    link = ext.Link()
    first = link.jobs({"critter_catch", "chat_walkers"}, {}, True, True)
    assert [path for path, _body, _method in first] == ["/v1/snapshot", "/v1/journals", "/v1/picks"]
    assert first[1][1] == {"keepers": {"1": {"name": "Ann", "v": "2", "g": "", "title": ""}}}
    assert link.jobs({"critter_catch", "chat_walkers"}, {}, True, False) == []  # nothing changed
    files["critter-catch.json"]["keepers"]["twitch:2"] = {"name": "Bo", "v": "4", "g": ""}
    again = link.jobs({"critter_catch", "chat_walkers"}, {}, True, False)
    assert [path for path, _b, _m in again] == ["/v1/journals"]
    assert again[0][1] == {"keepers": {"2": {"name": "Bo", "v": "4", "g": "", "title": ""}}}


def test_tick_waits_without_a_key(monkeypatch):
    link = ext.Link()
    link._auth = ""
    sent = []
    monkeypatch.setattr(link, "_round", lambda *a: sent.append(a))
    link.tick({"chat_walkers"}, {}, now=100.0)
    assert sent == []


def test_pair_wants_six_letters():
    link = ext.Link()
    link.pair("ab-1")
    assert "6-letter" in link.status


def test_extension_picks_change_the_walker(monkeypatch, tmp_path):
    from sprigcast.store import chat_walkers as cw

    monkeypatch.setattr(cw, "PICKS", cw.Picks(tmp_path / "picks.json"))
    source = cw.ChatWalkersSource("w", {"starters": False})  # Starter Critters off: picks as before
    kind = cw.village()[3]
    w = source.crowd.come("twitch:42", "Ann", 0.0, source.settings)
    ext.LINK.picks[:] = [{"user": "42", "name": "Ann", "num": kind.num, "glimmer": True},
                         {"user": "x", "num": kind.num}, {"user": "7", "num": 99999}]
    source._extension_picks(0.0)
    assert (w.num, w.glimmer) == (kind.num, True)
    assert cw.PICKS.of("twitch:42", "Ann") == (kind.num, True)
    assert ext.LINK.picks == []


def test_extension_starter_pick_and_switch_with_starter_critters_on(monkeypatch, tmp_path):
    from sprigcast import partners
    from sprigcast.store import chat_walkers as cw

    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(tmp_path / "partners.json"))
    monkeypatch.setattr(cw, "JOURNALS", cw.Journals(tmp_path / "cc.json"))
    source = cw.ChatWalkersSource("w", {})
    ext.LINK.picks[:] = [{"user": "42", "name": "Ann", "num": 83}]  # an old Journal's walker isn't a starter
    source._extension_picks(0.0)
    assert partners.PARTNERS.partner("twitch:42") is None
    ext.LINK.picks[:] = [{"user": "42", "name": "Ann", "num": 83, "starter": True},  # not a starter: refused
                         {"user": "42", "name": "Ann", "num": 4, "starter": True}]
    source._extension_picks(0.0)
    assert partners.PARTNERS.partner("twitch:42") == (4, False, partners.START_LEVEL)
    assert partners.PARTNERS.viewers["twitch:42"]["via"] == "extension"
    ext.LINK.picks[:] = [{"user": "42", "name": "Ann", "num": 1, "starter": True}]  # only once
    source._extension_picks(0.0)
    assert partners.PARTNERS.partner("twitch:42")[0] == 4 and ext.LINK.picks == []


def test_punishments_and_break_tabs_go_in_the_snapshot_only_when_those_plugins_are_on():
    live = {
        "punish": ext.punish_view(
            [["Blackout", 500, "effect"], ["10 Pushups", 1000, "exercise"]],
            {"name": "Pushups", "reps": 10, "viewer": "Moss", "phase": "grace", "at": 130.0},
            [{"name": "Squats", "reps": 20, "viewer": "Pip"}], {"Pushups": 30, "Squats": 0}, 100.0, 1_000_000.0),
        "stream": ext.stream_view({"next_break": 400.0, "break_until": None, "end_at": 3700.4,
                                              "step": None, "raid": ""}, ["somebody"], 500, 100.0, 1_000_000.0),
    }
    assert live["punish"]["now"] == {"reps": 10, "name": "Pushups", "viewer": "Moss", "phase": "grace",
                                     "at": 1_000_030}
    assert live["punish"]["month"] == [["Pushups", 30]]  # nothing done yet isn't listed
    assert live["stream"] == {"next_break": 1_000_300, "end_at": 1_003_600, "pick_cost": 500, "picks": ["somebody"]}
    on = {"punishments", "break_guard"}
    shown = json.loads(ext.snapshot(on, {}, {}, live))
    assert shown["punish"]["owed"] == [[20, "Squats", "Pip"]] and shown["stream"]["next_break"] == 1_000_300
    assert "punish" not in json.loads(ext.snapshot({"break_guard"}, {}, {}, live))
    stopped = ext.stream_view({"step": "stopped", "raid": ""}, [], None, 0.0, 0.0)
    assert stopped == {}  # Stop pressed: nothing about an ending, no raid picks (off)


def test_a_long_punishment_list_is_trimmed_to_fit():
    menu = [[f"Effect number {i:02d} with a long name", 500, "effect"] for i in range(20)]
    owed = [{"name": "Pushups with a very long name here", "reps": 10, "viewer": "v" * 25} for _ in range(10)]
    live = {"punish": ext.punish_view(menu, None, owed, {f"E{i}": 5 for i in range(10)}, 0.0, 0.0)}
    on = {"punishments", "fan_crown", "roll_call", "first_five", "critter_catch"}
    big = [{"name": f"viewer{i:03d}" * 2, "points": 100 - i, "count": 100 - i, "month": 100 - i} for i in range(10)]
    files = {"fan_crown": {"board": {str(i): r for i, r in enumerate(big)}},
             "roll_call": {"rows": {str(i): r for i, r in enumerate(big)}},
             "first_five": {"rows": {str(i): r for i, r in enumerate(big)}}}
    text = ext.snapshot(on, files, {}, live)
    assert len(text) <= ext.MAX_SNAPSHOT and json.loads(text)["punish"]["menu"]


# The Chat Bot's part: its points board, each Twitch viewer's own place, the commands viewers can use -------------


def _bot_data(**points):
    from sprigcast import chat_bot

    data = chat_bot.defaults()
    data["points"].update(enabled=True, **points)
    data["commands"] = [
        {"name": "discord", "reply": "Join us at discord.gg/sprig, {user}!"},
        {"name": "hug", "reply": "{user} gives {target} a big warm hug {pick:a|b}", "who": "vips", "cost": 50},
        {"name": "ban", "reply": "{target} is banned.", "who": "moderators"},
        {"name": "off", "reply": "nope", "enabled": False},
        {"name": "kickonly", "reply": "hi", "places": ["kick"]},
        {"name": "wifi", "reply": "The password is hunter2"},
        {"name": "long", "reply": "word " * 60},
        {"name": "own", "reply": "shared", "replies": {"twitch": "Twitch's own words"}},
    ]
    return chat_bot.clean(data)


def test_commands_are_the_ones_viewers_can_use_on_twitch_in_plain_words():
    rows = {r[0]: r for r in ext.bot_commands(_bot_data())}
    assert set(rows) == {"discord", "hug", "long", "own", "points", "top"}  # no mods-only, off, Kick-only or secret
    assert rows["discord"] == ["discord", "Join us at discord.gg/sprig, @you!", "", 0]
    assert rows["hug"] == ["hug", "@you gives @someone a big warm hug …", "vips", 50]
    assert len(rows["long"][1]) <= ext.COMMAND_TEXT and rows["long"][1].endswith("…")
    assert rows["own"][1] == "Twitch's own words"
    assert rows["points"][1] == "Your Leaves and your place this month"
    assert [r[0] for r in ext.bot_commands(_bot_data())] == sorted(rows)
    off = _bot_data()
    off["enabled"] = False
    assert ext.bot_commands(off) == []
    many = [[f"c{i:02d}", "x" * 120, "", 0] for i in range(40)]
    text = ext.commands_text(many)
    assert len(text) <= ext.MAX_COMMANDS and 0 < len(json.loads(text)["commands"]) < 40


def test_the_points_board_and_each_twitch_viewers_place():
    ranked = [{"key": "kick:m", "name": "Moss", "score": 90}, {"key": "twitch:7", "name": "Fern" * 10, "score": 50},
              {"key": "twitch:ivy", "name": "Ivy", "score": 10}]
    balances = {"kick:m": 5, "twitch:7": 400, "twitch:ivy": 3, "twitch:8": 25, "twitch:9": 0}
    view = ext.bot_view(_bot_data(), ranked, balances, "2026-12")
    assert view["board"] == {"rows": [["Moss", 90], [("Fern" * 10)[:25], 50], ["Ivy", 10]], "unit": "Leaves",
                             "resets": "Jan 1"}
    # Twitch ids only (no names, nothing of other places), with a place this month or points to spend
    assert view["ranks"] == {"7": [2, 50, 400], "8": [0, 0, 25]}
    rows = [{"key": f"twitch:{i}", "name": f"Viewer{i}", "score": 1000 - i} for i in range(60)]
    assert len(ext.points_board(rows, "Leaves", "2026-12")["rows"]) == ext.POINTS_ROWS
    not_twitch = _bot_data(places=["kick"])
    assert "board" not in ext.bot_view(not_twitch, ranked, balances, "2026-12")
    assert ext.bot_view(not_twitch, ranked, balances, "2026-12")["commands"]  # the commands still show


def test_the_points_board_goes_in_the_snapshot_only_while_its_points_are_on():
    rows = [{"key": f"twitch:{i}", "name": f"Viewer number {i:03d}", "score": 1000 - i} for i in range(60)]
    live = {"bot": ext.bot_view(_bot_data(), rows, {}, "2026-12")}
    files = {"fan_crown": {"board": {str(i): {"name": f"Fan{i}" * 4, "points": 50 - i} for i in range(20)}}}
    text = ext.snapshot({"fan_crown", ext.BOT}, files, {}, live)
    shown = json.loads(text)
    assert len(text) <= ext.MAX_SNAPSHOT and shown["on"] == ["chat_points", "fan_crown"]
    assert shown["boards"]["chat_points"]["rows"][0] == ["Viewer number 000", 1000]
    assert len(shown["boards"]["chat_points"]["rows"]) == ext.POINTS_ROWS
    assert shown["boards"]["chat_points"]["unit"] == "Leaves"
    assert "chat_points" not in json.loads(ext.snapshot({"fan_crown"}, files, {}, live))["boards"]
    assert "ranks" not in text and "twitch:" not in text  # viewers' ids never go to every viewer


def test_the_biggest_wins_board_goes_along_only_while_the_games_are_on():
    """(user 2026-12-23) the points games' board in the extension: names and biggest wins, never ids."""
    ranked = [{"key": "twitch:7", "name": "Fern", "score": 50}]
    wins = [{"key": "twitch:7", "name": "Fern", "best": 900}, {"key": "kick:m", "name": "Moss", "best": 300}]
    assert "games_board" not in ext.bot_view(_bot_data(), ranked, {}, "2026-12", wins=wins)  # games off
    data = _bot_data()
    data["games"] = {**data["games"], "enabled": True}
    view = ext.bot_view(data, ranked, {}, "2026-12", wins=wins)
    assert view["games_board"] == {"rows": [["Fern", 900], ["Moss", 300]], "unit": "Leaves", "resets": "Jan 1"}
    shown = json.loads(ext.snapshot({ext.BOT, ext.GAMES}, {}, {}, {"bot": view}))
    assert shown["on"] == ["chat_games", "chat_points"] and shown["boards"]["chat_games"]["rows"][0] == ["Fern", 900]
    assert "twitch:" not in json.dumps(shown)


def test_commands_and_points_are_sent_only_when_they_change(monkeypatch):
    monkeypatch.setattr(ext.community, "data_file", lambda name: name)
    monkeypatch.setattr(ext.community, "load_json", lambda path: {})
    ranked = [{"key": "twitch:7", "name": "Fern", "score": 50}]
    live = {"bot": ext.bot_view(_bot_data(), ranked, {"twitch:7": 60, "twitch:8": 5}, "2026-12")}
    link = ext.Link()
    first = link.jobs({ext.BOT}, {}, True, False, live)
    assert [path for path, _b, _m in first] == ["/v1/snapshot", "/v1/commands", "/v1/points"]
    assert json.loads(first[1][1])["commands"][0][0] == "discord"
    assert first[2][1] == {"viewers": {"7": [1, 50, 60], "8": [0, 0, 5]}}
    assert link.jobs({ext.BOT}, {}, True, False, live) == []
    ranked[0]["score"] = 55
    live = {"bot": ext.bot_view(_bot_data(), ranked, {"twitch:7": 65}, "2026-12")}
    again = link.jobs({ext.BOT}, {}, True, False, live)
    assert [path for path, _b, _m in again] == ["/v1/snapshot", "/v1/points"]
    assert again[1][1] == {"viewers": {"7": [1, 55, 65], "8": [0, 0, 0]}}  # 8 is gone from the ledger: dropped
    many = {"bot": {"commands": [], "ranks": {str(i): [i, i, i] for i in range(1, ext.RANKS_PER_ROUND + 10)}}}
    sizes = [len(link.jobs(set(), {}, True, False, many)[-1][1]["viewers"]) for _ in range(2)]
    assert sizes[0] == ext.RANKS_PER_ROUND and sizes[1] > 0  # the rest go in the next round
    link._sent_nothing()  # a round that didn't go through: all of it again
    assert "/v1/commands" in [path for path, _b, _m in link.jobs(set(), {}, True, False, live)]


def test_the_link_sends_while_paired_without_a_chat_walkers_leaf(monkeypatch):
    """(user 2026-12-14) "this is not setup in sprigcast so i cant setup the extension": the link sent only while a
    Chat Walkers leaf was in the scene. It's SprigCast's own now: paired and live is enough."""
    from types import SimpleNamespace

    from sprigcast import chat_bot, plugin_hooks

    link = ext.Link()
    link._auth = "42.key"
    monkeypatch.setattr(ext, "LINK", link)
    ticks = []
    monkeypatch.setattr(link, "tick", lambda on, monthly, live=None: ticks.append((set(on), live)))
    live_since = [None]
    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: live_since[0])
    chat_bot.save(_bot_data(), taken={})
    chat_bot.add_points("twitch:7", 30, "Fern")
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="roll_call", settings={})]))
    ext.look(api)
    assert ticks == []  # off air: nothing
    live_since[0] = 1.0
    ext.look(api)
    on, live = ticks[-1]
    assert on == {"roll_call", ext.BOT}
    assert live["bot"]["board"]["rows"] == [["Fern", 30]] and live["bot"]["ranks"] == {"7": [1, 30, 30]}
    link._auth = ""
    ext.look(api)
    assert len(ticks) == 1  # not paired: nothing


def test_the_connections_page_pairs_the_extension(monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.extension_card import ExtensionCard
    from sprigcast.app.settings_apps import AppCards

    link = ext.Link()
    monkeypatch.setattr(ext, "LINK", link)
    monkeypatch.setattr(link, "auth", lambda: "")
    paired = []
    monkeypatch.setattr(link, "pair", lambda code: (paired.append(code), setattr(link, "status", "connecting…")))
    forgot = []
    monkeypatch.setattr(link, "forget", lambda: (forgot.append(1), setattr(link, "status", "not connected")))
    link.status = "not connected: get a code from the extension's setup page"
    page = AppCards()  # (Settings 0.8) Connections › Apps, For Your Viewers
    card = page.extension_card
    assert isinstance(card, ExtensionCard) and card.badge.text() == "Not Connected"
    assert card.code_row.isVisibleTo(card) and not card.disconnect_button.isVisibleTo(card)
    assert not card.line.isVisibleTo(card)
    card.code.setText("k7m 2qx")
    card.connect_button.click()
    assert paired == ["k7m 2qx"] and "Connecting" in card.line.text()
    link.status = "connected"
    card._waited()
    assert card.badge.text() == "Connected" and card.code.text() == ""
    assert not card.code_row.isVisibleTo(card) and card.disconnect_button.isVisibleTo(card)
    link.status = "connected, but the helper couldn't be reached"
    card.refresh()
    assert card.line.isVisibleTo(card) and "couldn't be reached" in card.line.text()
    card.disconnect_button.click()
    assert forgot == [1] and card.code_row.isVisibleTo(card)


def test_tools_twitch_extension_opens_one_pairing_window(monkeypatch):
    """The extension's setup page on Twitch says "SprigCast: Tools → Twitch Extension" (user 2026-12-15)."""
    from PySide6.QtWidgets import QApplication, QWidget

    QApplication.instance() or QApplication([])
    from sprigcast.app.extension_card import ExtensionCard
    from sprigcast.app.extension_window import open_twitch_extension

    link = ext.Link()
    monkeypatch.setattr(ext, "LINK", link)
    monkeypatch.setattr(link, "auth", lambda: "")
    link.status = "not connected: get a code from the extension's setup page"
    main = QWidget()
    window = open_twitch_extension(main)
    window._show("link")
    for _ in range(5):
        QApplication.processEvents()  # the page shows on the loop's next turn
    assert isinstance(window.card, ExtensionCard) and window.card.badge.text() == "Not Connected"
    assert window.card.code_row.isVisibleTo(window)
    assert open_twitch_extension(main) is window  # opened again: the same window
    window.close()


def test_the_setup_page_points_at_the_tools_item():
    from pathlib import Path

    page = Path(__file__).parents[1] / "integrations/twitch-extension/frontend/config.html"
    assert "Tools → Twitch Extension" in page.read_text(encoding="utf-8")
    main = Path(__file__).parents[1] / "src/sprigcast/app/main_window.py"
    assert 'tt("Twitch Extension"), self.open_twitch_extension' in main.read_text(encoding="utf-8")


def test_an_older_helper_without_the_points_part_still_gets_the_rest(monkeypatch):
    """Dew, build 16: "Connected, but the helper answered 404". A helper put up before the Chat Bot's commands and
    points answers 404 there: those wait (said once), the snapshot and journals still go."""
    import io
    import urllib.error

    sent = []

    def post(path, auth, body=None, method="POST", timeout=10.0):
        sent.append(path)
        if path in ("/v1/commands", "/v1/points"):
            raise urllib.error.HTTPError(path, 404, "Not Found", {}, io.BytesIO(b"{}"))
        return {}

    monkeypatch.setattr(ext, "_post", post)
    link = ext.Link()
    jobs = [("/v1/snapshot", b"{}", "POST"), ("/v1/commands", b"{}", "POST"), ("/v1/points", {}, "POST")]
    monkeypatch.setattr(link, "jobs", lambda *a, **k: list(jobs))
    link._busy.acquire()
    link._round("key", set(), {}, True, False)
    assert sent == ["/v1/snapshot", "/v1/commands", "/v1/points"]
    assert link.status.startswith("connected (") and "update" in link.status
    sent.clear()
    link._busy.acquire()
    link._round("key", set(), {}, True, False)
    assert sent == ["/v1/snapshot"]  # not asked again this run


def test_disconnect_tells_the_helper_so_the_setup_page_stops_saying_connected(monkeypatch):
    """User 2026-12-23: the extension's Configure page on Twitch says whether SprigCast is connected."""
    from sprigcast.app import settings_dialog
    from sprigcast.core import workers

    saved, sent = [], []
    monkeypatch.setattr(settings_dialog, "save_secret", lambda name, value: saved.append((name, value)))
    monkeypatch.setattr(workers, "run", lambda job, *a, **k: job())
    monkeypatch.setattr(ext, "_post", lambda path, auth, body=None, method="POST", timeout=10.0: sent.append((path, auth)))
    link = ext.Link()
    link._auth = "42.key"
    link.forget()
    assert sent == [("/v1/unpair", "42.key")] and saved == [(ext.SECRET, "")]
    assert link.auth() == "" and link.status.startswith("not connected")
    link.forget()  # nothing paired: nothing to tell
    assert len(sent) == 1

    def down(*_a, **_k):
        raise OSError("off line")

    monkeypatch.setattr(ext, "_post", down)
    link._auth = "42.key"
    link.forget()
    assert link.auth() == ""  # forgotten here all the same


def test_levels_board_titles_and_each_twitch_viewers_xp(monkeypatch):
    """User 2026-12-23: the extension shows XP, levels and titles."""
    from sprigcast import chat_bot, chat_levels

    monkeypatch.setattr(ext.community, "data_file", lambda name: name)
    monkeypatch.setattr(ext.community, "load_json", lambda path: {})
    data = _bot_data()
    everyone = [{"key": "kick:m", "name": "Moss", "xp": 5000}, {"key": "twitch:7", "name": "Fern", "xp": 260},
                {"key": "twitch:ivy", "name": "Ivy", "xp": 5}]
    assert "levels" not in ext.bot_view(data, [], {}, "2026-12", everyone)  # levels off: nothing of them
    data["levels"]["enabled"] = True
    data = chat_bot.clean(data)
    view = ext.bot_view(data, [], {}, "2026-12", everyone)
    level = chat_levels.level_of(5000, data["levels"])
    assert view["levels"]["rows"] == [["Moss", level], ["Fern", 2], ["Ivy", 0]]
    assert view["levels"]["titles"][0] == [5, "Seedling"]
    assert view["xp"] == {"7": [2, 2, 10, 200, 260]}  # 100 + 150 for two levels, 10 of 200 into the third
    assert ["level", "Your level, XP and title", "", 0] in view["commands"]
    text = ext.snapshot({ext.LEVELS}, {}, {}, {"bot": view})
    assert json.loads(text)["on"] == ["levels"] and "twitch:" not in text and "260" not in text
    link = ext.Link()
    sent = link.jobs({ext.LEVELS}, {}, True, False, {"bot": view})
    assert sent[-1][1] == {"viewers": {}, "levels": {"7": [2, 2, 10, 200, 260]}}
    assert link.jobs({ext.LEVELS}, {}, True, False, {"bot": view}) == []
    view = {**view, "xp": {}}
    assert link.jobs({ext.LEVELS}, {}, True, False, {"bot": view})[-1][1]["levels"] == {"7": [0] * 5}
    data["levels"]["places"] = ["kick"]
    assert "levels" not in ext.bot_view(data, [], {}, "2026-12", everyone)
    # the biggest round fits what the helper takes
    points = {str(10**9 + i): [5000, 10**6, 10**6] for i in range(ext.RANKS_PER_ROUND)}
    xp = {str(10**9 + i): [5000, 1000, 50000, 50000, 10**8] for i in range(ext.LEVELS_PER_ROUND)}
    assert len(json.dumps({"viewers": points, "levels": xp})) < 64 * 1024


def test_a_full_house_of_boards_still_fits(monkeypatch):
    from sprigcast import chat_bot

    data = _bot_data()
    data["levels"] = {"enabled": True, "titles": [{"level": i + 1, "title": "T" * 24} for i in range(20)]}
    data = chat_bot.clean(data)
    rows = [{"key": f"twitch:{i}", "name": "N" * 25, "score": 10**6 - i, "xp": 10**6 - i} for i in range(40)]
    view = ext.bot_view(data, rows, {}, "2026-12", rows)
    text = ext.snapshot({ext.BOT, ext.LEVELS, "fan_crown"}, {}, {}, {"bot": view})
    assert len(text) <= ext.MAX_SNAPSHOT and len(json.loads(text)["boards"]["levels"]["rows"]) >= 10


def test_the_configure_page_hears_whats_off_in_sprigcast_and_how_to_turn_it_on():
    """User 2026-12-23: "let them know its disabled until they install the plugin or turn on chatbot points or level"."""
    bot = _bot_data()
    found = {"fan_crown": {}, "critter_catch": {"jar_rewards": False}, "break_guard": {}, "punishments": {"effects": " "}}
    setup = ext.setup_of(found, {"fan_crown", "roll_call"}, bot, 3, True)
    assert set(setup) == {*ext.STORE_NAMES, "commands", ext.BOT, ext.LEVELS, "catch_button", ext.REQUESTS, "quotes",
                          "critter_faces", "voices"}
    assert setup["fan_crown"] == [True, ""] and setup["commands"] == [True, ""] and setup[ext.BOT] == [True, ""]
    assert setup["roll_call"] == [False, "Installed, but not in use yet. Add it to a bloom."]
    assert setup["first_five"][1] == "Not installed. Add First Five in Tools → Plugins → Store."
    assert setup["punishments"][0] is False and "effect or exercise" in setup["punishments"][1]
    assert setup["critter_catch"] == [True, "Baskets for channel points are off in its settings."]
    assert setup["break_guard"][0] and "Raid suggestions" in setup["break_guard"][1]
    assert setup[ext.LEVELS] == [False, "Levels are off. Turn them on in Tools → Chat → Chat Bot → Levels."]
    assert ext.setup_of(found, set(), bot, 0, False)["fan_crown"] == \
        [False, "Sign in to Twitch in SprigCast, so viewers can redeem it."]
    assert not ext.setup_of(found, set(), bot, 0, True)["commands"][0]
    assert "for Twitch" in ext.setup_of(found, set(), _bot_data(places=["kick"]), 1, True)[ext.BOT][1]
    bot["enabled"] = False
    off = ext.setup_of(found, set(), bot, 0, True)
    assert all(not off[p][0] and "Chat Bot is off" in off[p][1] for p in ("commands", ext.BOT, ext.LEVELS))
    assert all(len(words) <= 160 for _on, words in [*setup.values(), *off.values()])  # the helper keeps this much
    page = (__import__("pathlib").Path(__file__).parents[1]
            / "integrations/twitch-extension/frontend/config.js").read_text(encoding="utf-8")
    assert all(f'["{part}", ' in page for part in setup)


def test_whats_on_goes_off_air_too_but_only_when_it_changes(monkeypatch):
    import io
    import types
    import urllib.error

    from sprigcast import plugin_hooks
    from sprigcast.core import workers

    sent = []
    monkeypatch.setattr(workers, "run", lambda job, *a, **k: job())
    monkeypatch.setattr(ext, "_post", lambda path, auth, body=None, method="POST", timeout=10.0: sent.append((path, body)) or {})
    monkeypatch.setattr(plugin_hooks, "live_for_viewers", lambda: None)
    clock = [100.0]
    monkeypatch.setattr(ext.time, "monotonic", lambda: clock[0])
    link = ext.Link()
    link._auth = "42.key"
    monkeypatch.setattr(ext, "LINK", link)
    api = types.SimpleNamespace(col=types.SimpleNamespace(sources=[]))
    ext.look(api)
    assert [path for path, _b in sent] == ["/v1/setup", "/v1/schedule", "/v1/snapshot"]
    assert sent[0][1]["parts"]["fan_crown"][0] is False
    assert sent[1][1] == {"next": 0, "slots": [], "label": ""}  # no Next Stream: none (once)
    assert json.loads(sent[2][1]) == {"on": [], "boards": {}}  # signed off, once: nothing of a stream is left showing
    del sent[1:]
    for _ in range(4):
        clock[0] += 5
        ext.look(api)
    assert len(sent) == 1  # the same: not sent again
    api.col.sources.append(types.SimpleNamespace(kind="word_bloom", settings={}))
    clock[0] += 10
    ext.look(api)
    assert len(sent) == 2 and sent[1][1]["parts"]["word_bloom"] == [True, ""]

    def old(path, *_a, **_k):
        sent.append((path, None))
        raise urllib.error.HTTPError(path, 404, "Not Found", {}, io.BytesIO(b"{}"))

    monkeypatch.setattr(ext, "_post", old)
    api.col.sources.clear()
    for _ in range(3):
        clock[0] += 10
        ext.look(api)
    assert [p for p, _b in sent[2:]] == ["/v1/setup"] and link.status == "connected"  # an older helper: asked once, and nothing is said about it


def test_whats_on_waits_before_it_tries_a_helper_it_couldnt_reach_again(monkeypatch):
    from sprigcast.core import workers

    tried = []
    monkeypatch.setattr(workers, "run", lambda job, *a, **k: job())
    monkeypatch.setattr(ext, "_post", lambda *a, **k: tried.append(1) or (_ for _ in ()).throw(OSError("off line")))
    clock = [100.0]
    monkeypatch.setattr(ext.time, "monotonic", lambda: clock[0])
    link = ext.Link()
    link._auth = "42.key"
    link.send_setup({"levels": [True, ""]}, clock[0])
    clock[0] += ext.SETUP_RETRY_S - 1
    assert tried == [1] and not link.setup_due(clock[0])
    clock[0] += 1
    assert link.setup_due(clock[0])
    link.send_setup({"levels": [True, ""]}, clock[0])
    assert tried == [1, 1]


def test_the_new_parts_say_how_to_turn_them_on():
    """User 2026-12-23 ("1-6"): Catch button, Requests, Quotes, Next Stream, Acorn Toss and Critter Memes each have a
    switch, greyed with the step that turns it on."""
    bot = _bot_data()
    found = {"critter_catch": {"extension_button": False}, "next_stream": {"when": " "}, "acorn_toss": {}}
    setup = ext.setup_of(found, set(), bot, 0, True)
    assert setup["catch_button"][0] is False and "Catch Button" in setup["catch_button"][1]
    assert setup["next_stream"][0] is False and "When" in setup["next_stream"][1]
    assert setup[ext.REQUESTS][0] is False and setup["quotes"][0] is False
    assert setup["critter_memes"][1].startswith("Not installed")
    on = ext.setup_of({"critter_catch": {}, "acorn_toss": {}}, set(), bot, 0, True, requests=2, quotes=5)
    assert on["catch_button"] == [True, ""] and on[ext.REQUESTS] == [True, ""] and on["quotes"] == [True, ""]
    no_points = ext.setup_of({"acorn_toss": {}}, set(), _bot_data(places=["kick"]), 0, True, requests=1)
    assert "Free for now" in no_points["acorn_toss"][1] and "Free for now" in no_points[ext.REQUESTS][1]


def test_next_stream_times_go_once_each_time_they_change(monkeypatch):
    from sprigcast.core import workers

    sent = []
    monkeypatch.setattr(workers, "run", lambda job, *a, **k: job())
    monkeypatch.setattr(ext, "_post", lambda path, auth, body=None, method="POST", timeout=10.0: sent.append((path, body)) or {})
    link = ext.Link()
    link._auth = "42.key"
    times = {"next": 1900000000, "slots": [1900000000, 1900200000], "label": "Next stream"}
    link.send_schedule(times, 0.0)
    link.send_schedule(dict(times), 20.0)
    assert sent == [("/v1/schedule", times)]
    link.send_schedule(None, 40.0)
    assert sent[-1] == ("/v1/schedule", {"next": 0, "slots": [], "label": ""})


def test_the_lists_viewers_pick_from_fit_the_helper():
    big = {"requests": [["a", "A", 1]], "quotes": [[n, "q" * 300, "", ""] for n in range(80)],
           "memes": {"cost": 1, "ask": True, "pics": [[f"c:{n}", "x" * 30] for n in range(40)]}}
    text = ext.extras_text(big)
    assert len(text) <= ext.MAX_EXTRAS and '"requests"' in text


def test_viewers_acts_go_to_their_plugin_and_answer_them_alone(monkeypatch):
    import types

    from sprigcast import extension_acts, viewer_requests

    told_to = []
    catch = types.SimpleNamespace(CritterCatchSource=types.SimpleNamespace(defaults={"extension_button": True}),
                                  extension_throw=lambda s, key, name, bits=0: told_to.append((key, name, bits)) or "Thrown!")
    monkeypatch.setattr(extension_acts, "_loaded", lambda kind: catch if kind == "critter_catch" else None)
    monkeypatch.setattr(viewer_requests, "request", lambda key, name, item, note: f"asked {item}")
    acts = [{"user": "11", "name": "Fern", "kind": "catch", "bits": 50}, {"user": "12", "name": "Moss", "kind": "request", "id": "hug"},
            {"user": "13", "kind": "throw", "id": "acorn"}, {"user": "x", "kind": "catch"}]
    told = extension_acts.handle(acts, {"critter_catch": {}})
    assert told == {"11": "Thrown!", "12": "asked hug", "13": "Acorn Toss isn't on right now."}
    assert told_to == [("twitch:11", "Fern", 50)]


def test_the_stream_games_boards_go_to_viewers():
    from sprigcast import extension_link as el

    rows = {"twitch:1": {"name": "Fern", "score": 30, "first": 2}, "kick:2": {"name": "Ivy", "score": 90, "first": 1},
            "twitch:3": {"name": "Oak", "score": 0, "first": 3}}
    files = {kind: {"month": "2026-12", "rows": rows} for kind in el.GAME_BOARDS}
    shown = el.boards({"pond_cast", "tier_vote"}, files, {"tier_vote": False})
    assert set(shown) == {"pond_cast", "tier_vote"}
    assert shown["pond_cast"] == {"rows": [["Ivy", 90], ["Fern", 30]], "resets": "Jan 1"}
    assert "resets" not in shown["tier_vote"]


def test_walker_wins_board_shows_this_month_by_name_only(monkeypatch):
    """(user 2026-12-23, Rosemary's PR 2328) Chat Walkers' wins in the extension: this month, then all time."""
    month = ext.community.month_of(ext.time.time())
    files = {"chat_walkers": {"month": month, "rows": {
        "twitch:7": {"name": "Fern", "month": 2, "all": 9, "duel": 9},
        "kick:m": {"name": "Moss", "month": 2, "all": 12, "royale": 12},
        "youtube:x": {"name": "Ash", "month": 0, "all": 30}}}}
    board = ext.boards({"chat_walkers"}, files, {})["chat_walkers"]
    assert board["rows"] == [["Moss", 2], ["Fern", 2]] and "resets" in board
    assert "twitch:" not in json.dumps(board)
    files["chat_walkers"]["month"] = "2000-01"  # last month's file, before anyone won this month
    assert ext.boards({"chat_walkers"}, files, {})["chat_walkers"]["rows"] == []
    assert "chat_walkers" not in ext.boards(set(), files, {})


def test_walker_words_list_only_what_is_on():
    words = [row[0] for row in ext.walker_commands({})]
    assert {"jump", "cheer", "punch", "walker", "wins", "champions"} <= set(words)
    assert "duel" not in words and "royale" not in words and "teams" not in words and "tourney" not in words
    rows = {row[0]: row for row in ext.walker_commands({"duels": True, "royale": True, "viewer_royale": True,
                                                        "viewer_royale_cost": 50, "command": "!critter"})}
    assert rows["royale"][3] == 50 and "duel" in rows and "critter" in rows and "walker" not in rows
    assert "royale" not in {r[0] for r in ext.walker_commands({"royale": False, "viewer_royale": True})}
    assert "wins" not in {r[0] for r in ext.walker_commands({"chat_replies": False})}


def test_fighting_viewers_get_their_own_fight_and_a_move_button_plays_as_chat(monkeypatch):
    from sprigcast import extension_acts, walker_arena

    view = {"round": "1234-1-3", "fight": "1234-1", "turn": 4, "pick_s": 2.0, "picked": "", "next": "Tackle",
            "you": {"name": "fern", "level": 12, "types": ["Ember"], "hp": 30, "most": 55},
            "foe": {"name": "moth", "level": 14, "types": ["Moss", "Stone"], "hp": 41, "most": 60},
            "moves": [{"number": 1, "name": "Tackle", "type": "Plain", "kind": "strike", "power": 40}]}
    monkeypatch.setattr(walker_arena.ARENA, "bouts", [{"a": "twitch:7", "b": "kick:9"}, {"a": "twitch:x", "b": "twitch:8"}])
    monkeypatch.setattr(walker_arena, "fight_view", lambda arena, key, now: view if key == "twitch:7" else None)
    fights = ext.fight_views(0.0)
    assert fights == {"7": {"fight": "1234-1", "you": {"name": "fern", "level": 12, "types": ["Ember"]},
                            "foe": {"name": "moth", "level": 14, "types": ["Moss", "Stone"]},
                            "moves": [["Tackle", "Plain", "strike", 40]]}}  # no health, no turn: sent once a fight
    monkeypatch.setattr(ext.community, "account_file", lambda name: name)
    monkeypatch.setattr(ext.community, "load_json", lambda path: {})
    monkeypatch.setattr(ext, "partner_views", dict)
    link = ext.Link()
    live = {"fights": fights, "fight": {"id": "1234-1", "in": ["7"]}}
    assert json.loads(ext.snapshot({"chat_walkers"}, {}, {}, live))["fight"] == {"id": "1234-1", "in": ["7"]}
    sent = [job for job in link.jobs({"chat_walkers"}, {}, True, False, live) if job[0] == "/v1/points" and "fights" in job[1]]
    assert sent[0][1]["fights"] == fights
    assert not [j for j in link.jobs({"chat_walkers"}, {}, True, False, live) if j[0] == "/v1/points" and "fights" in j[1]]
    over = [j for j in link.jobs({"chat_walkers"}, {}, True, False, {"fights": {}}) if j[0] == "/v1/points" and "fights" in j[1]]
    assert over[0][1]["fights"] == {"7": None}  # the fight ended: the helper drops the row
    seen = []
    monkeypatch.setattr(walker_arena, "extension_move",
                        lambda arena, key, fight, move, now: seen.append((key, fight, move)) or f"{move} is next!")
    act = {"user": "7", "name": "fern", "kind": "move", "round": "1234-1", "move": "Tackle"}
    assert extension_acts.handle([act], {"chat_walkers": {}}) == {"7": "Tackle is next!"}
    assert seen == [("twitch:7", "1234-1", "Tackle")]
    assert extension_acts.handle([act], {}) == {"7": "Chat Walkers isn't on right now."}


def test_swapping_a_partners_move_from_the_extension_is_checked_by_sprigcast(monkeypatch):
    from sprigcast import extension_acts, partners

    seen = []
    monkeypatch.setattr(partners, "swap", lambda key, out, new: seen.append((key, out, new)) or "Vine Whip is in for Tackle!")
    ext.LINK._partners_at = 123.0
    act = {"user": "7", "name": "fern", "kind": "swap", "out": "Tackle", "in": "Vine Whip"}
    assert extension_acts.handle([act], {"chat_walkers": {}}) == {"7": "Vine Whip is in for Tackle!"}
    assert seen == [("twitch:7", "Tackle", "Vine Whip")]
    assert ext.LINK._partners_at == float("-inf")  # their card goes again with the next round
    assert extension_acts.handle([act], {}) == {"7": "Chat Walkers isn't on right now."}


def test_a_team_set_from_the_extension_is_checked_by_sprigcast(monkeypatch):
    """(user 2026-12-26, team battles) Up to three [number, glimmer], the lead first; partners.set_team decides."""
    from sprigcast import extension_acts, partners

    seen = []
    monkeypatch.setattr(partners, "set_team", lambda key, team: seen.append((key, team)) or "Your team is ready. Moplet leads!")
    ext.LINK._partners_at = 123.0
    act = {"user": "7", "name": "fern", "kind": "team", "team": [[1, False], [48, True]]}
    assert extension_acts.handle([act], {"chat_walkers": {}}) == {"7": "Your team is ready. Moplet leads!"}
    assert seen == [("twitch:7", [(1, False), (48, True)])]
    assert ext.LINK._partners_at == float("-inf")  # their card goes again with the next round
    for bad in ([], [[1, False]] * 4, [[1, "yes"]], [["1", False]], "moplet", [[True, False]]):
        assert extension_acts.handle([{**act, "team": bad}], {"chat_walkers": {}}) == {"7": "Pick one to three of your critters."}
    assert len(seen) == 1
    assert extension_acts.handle([act], {}) == {"7": "Chat Walkers isn't on right now."}
    phone = {**act, "user": "youtube:UC" + "a" * 22, "from": "phone"}  # the SprigCast app may set a team too
    assert "isn't in the SprigCast app" not in extension_acts.handle([phone], {"chat_walkers": {}})[phone["user"]]


def test_partner_cards_never_overfill_one_call(monkeypatch):
    monkeypatch.setattr(ext.community, "account_file", lambda name: name)
    monkeypatch.setattr(ext.community, "load_json", lambda path: {})
    views = {str(i): {"key": "moplet", "num": 1, "level": 5, "xp": [1, 2], "learned": [["Leaf Swipe", "Moss", "strike", 45]] * 20}
             for i in range(150)}
    monkeypatch.setattr(ext, "partner_views", lambda: views)
    link = ext.Link()
    sent: dict = {}
    for _ in range(4):
        link._partners_at = float("-inf")
        for path, body, _method in link.jobs({"chat_walkers"}, {}, True, False):
            if path == "/v1/points" and "partners" in body:
                assert len(json.dumps(body, separators=(",", ":"))) < 64 * 1024
                sent.update(body["partners"])
    assert sent == views


def test_a_reset_lets_go_of_journals_and_partner_cards_at_the_helper(monkeypatch):
    files: dict = {}
    monkeypatch.setattr(ext.community, "account_file", lambda name: name)
    monkeypatch.setattr(ext.community, "load_json", lambda path: files.get(path, {}))
    monkeypatch.setattr(ext.community, "save_json", lambda path, data: files.__setitem__(path, data))
    monkeypatch.setattr(ext, "partner_views", lambda: {"8": {"key": "moplet", "num": 1, "level": 5, "xp": [0, 9]}})
    ext.forget_viewers(["7", "8", "x"])
    ext.forget_viewers(["9"])
    assert files[ext.FORGET_FILE] == {"ids": ["7", "8", "9"]}
    files["critter-catch.json"] = {"season": 2, "keepers": {"twitch:9": {"name": "Wren", "v": "2", "g": "", "month": 1}}}
    link = ext.Link()
    jobs = link.jobs({"critter_catch", "chat_walkers"}, {}, True, False)
    empty = {"name": "", "v": "", "g": "", "title": ""}
    assert jobs[0] == ("/v1/journals", {"keepers": {"7": empty, "8": empty}}, "POST")  # 9 caught again since: kept
    assert jobs[1] == ("/v1/points", {"viewers": {}, "partners": {"7": None, "9": None}}, "POST")  # 8 picked again
    assert jobs[2][0] == "local:forgotten" and files[ext.FORGET_FILE]["ids"]  # still listed until the helper took it
    jobs[2][1]()
    assert files[ext.FORGET_FILE] == {"ids": []}
    assert not [j for j in link.jobs({"critter_catch", "chat_walkers"}, {}, True, False) if j[0] == "local:forgotten"]


def test_the_stream_s_own_parts_come_off_when_it_ends(monkeypatch, tmp_path):
    """(user 2026-12-25) Offline, the panel still said "Next stop: <last stream's raid>": going off air sends what
    viewers see once more without the raid, the break, the catch and the like; the boards stay."""
    import types

    from sprigcast import plugin_hooks
    from sprigcast.core import workers

    sent = []
    monkeypatch.setattr(workers, "run", lambda job, *a, **k: job())
    monkeypatch.setattr(ext, "_post", lambda path, auth, body=None, method="POST", timeout=10.0: sent.append((path, body)) or {})
    monkeypatch.setattr(ext.community, "account_file", lambda name: tmp_path / name)
    monkeypatch.setattr(ext, "live_bot", lambda: None)
    monkeypatch.setattr(ext, "setup_now", lambda api: {})
    clock = [100.0]
    monkeypatch.setattr(ext.time, "monotonic", lambda: clock[0])
    link = ext.Link()
    link._auth = "42.key"
    link._signed_off = True  # (as after an earlier look off air)
    monkeypatch.setattr(ext, "LINK", link)
    monkeypatch.setattr(link, "keep_link", lambda live: None)
    (tmp_path / "fan_crown.json").write_text(json.dumps({"month": "2026-12", "scores": {"twitch:1": {"name": "Ada", "points": 5}}}))
    live = {"stream": {"step": "raid", "raid": "mazion"}, "punish": {"menu": [], "owed": [], "month": []}}
    link.tick({"fan_crown", "break_guard"}, {}, now=clock[0], live=live)
    shown = json.loads([b for p, b in sent if p == "/v1/snapshot"][-1])
    assert shown["stream"] == {"step": "raid", "raid": "mazion"} and link._signed_off is False
    monkeypatch.setattr(plugin_hooks, "live_for_viewers", lambda: None)
    api = types.SimpleNamespace(col=types.SimpleNamespace(sources=[
        types.SimpleNamespace(kind="fan_crown", settings={}), types.SimpleNamespace(kind="break_guard", settings={})]))
    sent.clear()
    clock[0] += 5
    ext.look(api)
    off = [json.loads(b) for p, b in sent if p == "/v1/snapshot"]
    assert len(off) == 1 and "stream" not in off[0] and off[0]["on"] == ["break_guard", "fan_crown"]
    assert off[0]["boards"] == shown["boards"]  # the boards stay
    for _ in range(5):
        clock[0] += 5
        ext.look(api)
    assert len([p for p, _b in sent if p == "/v1/snapshot"]) == 1  # once

    def down(path, *_a, **_k):
        raise OSError("no internet")

    link._signed_off = False
    link._last_snapshot = ""
    link._off_at = float("-inf")
    tries = []
    monkeypatch.setattr(ext, "_post", lambda path, *a, **k: tries.append(path) or down(path))
    for _ in range(10):  # 50 s without internet: one try (again SETUP_RETRY_S later), not one every look
        clock[0] += 5
        ext.look(api)
    assert tries.count("/v1/snapshot") == 1


def test_an_empty_pairing_is_read_again_and_a_refused_key_is_not(monkeypatch):
    """(Mac 24/7, 2026-12-26: no pairing was read after a restart and the extension heard nothing all stream)"""
    from sprigcast.app import settings_dialog

    reads = []
    monkeypatch.setattr(settings_dialog, "read_secret", lambda name: reads.append(name) or ("" if len(reads) < 2 else "42.key"))
    clock = [1000.0]
    monkeypatch.setattr(ext.time, "monotonic", lambda: clock[0])
    link = ext.Link()
    assert link.auth() == "" and link.auth() == "" and len(reads) == 1  # not read on every look
    clock[0] += ext.AUTH_RECHECK_S
    assert link.auth() == "42.key" and link.status == "connected"
    link._auth, link._auth_refused = "", True  # the helper answered 4401
    clock[0] += 10 * ext.AUTH_RECHECK_S
    assert link.auth() == "" and len(reads) == 2


def test_face_filters_go_in_the_snapshot_small_and_a_free_pick_reaches_critter_faces(monkeypatch):
    """Critter Faces is a webcam tool with no leaf: its part comes from the loaded module, names stay in the zip."""
    import sys
    import types

    from sprigcast import extension_acts

    picked = []
    fake = types.SimpleNamespace(
        settings=lambda: {"extension": True},
        extension_view=lambda settings: {"faces": [["sloth", "Sloth Face", "Critters", 100], ["glasses", "Round Specs", "Wear", 0]],
                                         "on": ["sloth", "Fern", 2_000_000_000], "wait": 12, "shown": True},
        extension_pick=lambda key, name, face: (picked.append((key, name, face)) or (True, "Round Specs is on!")))
    monkeypatch.setitem(sys.modules, "sprigcast_plugin_critter_faces", fake)
    live = ext.live_parts({})
    assert live["faces"]["b"] == [["sloth", 100], ["glasses", 0]] and live["faces"]["on"] == ["sloth", "Fern", 2_000_000_000]
    assert live["faces"]["ready"] > 0 and live["faces"]["shown"] is True
    assert '"faces"' in ext.snapshot(set(), {}, {}, live)
    assert extension_acts._one({"kind": "face", "user": "U1", "name": "Moss", "id": "glasses"}, {}) == "Round Specs is on!"
    assert picked and picked[0][2] == "glasses"
    assert ext.setup_of({}, set(), {}, 0, True, 0, 0)["critter_faces"] == [True, ""]
    monkeypatch.delitem(sys.modules, "sprigcast_plugin_critter_faces")
    assert "faces" not in ext.live_parts({})
    assert extension_acts._one({"kind": "face", "user": "U1", "name": "Moss", "id": "glasses"}, {}) == \
        "Face filters aren't on right now."


def test_viewer_voices_go_in_the_snapshot_and_a_free_pick_and_a_boost_reach_voice_viewers(monkeypatch):
    """Viewer Voices (Tools → Voices) is part of SprigCast: its part is read from voice_viewers, names stay in the zip."""
    from sprigcast import extension_acts, voice_viewers

    picked, boosted = [], []
    monkeypatch.setattr(voice_viewers, "load", lambda: {"on": True, "seconds": 30, "bits": {}})
    monkeypatch.setattr(voice_viewers, "extension_view", lambda now: {
        "voices": [["deep", "Deep Voice", "Basics", "deep", "blue", 0], ["ghost", "Ghost", "Scary", "ghost", "slate", 50]],
        "on": ["ghost", "Fern", 2_000_000_000], "waiting": 2, "seconds": 30})
    monkeypatch.setattr(voice_viewers, "extension_pick", lambda key, name, voice: (picked.append(voice) or (True, "Deep Voice is on!")))
    monkeypatch.setattr(voice_viewers, "extension_boost", lambda key, name, voice: (boosted.append(voice) or (True, "Ghost is on!")))
    live = ext.live_parts({})
    assert live["voices"] == {"b": [["deep", 0], ["ghost", 50]], "on": ["ghost", "Fern", 2_000_000_000], "waiting": 2}
    assert '"voices"' in ext.snapshot(set(), {}, {}, live)
    assert extension_acts._one({"kind": "voice", "user": "U1", "name": "Moss", "id": "deep"}, {}) == "Deep Voice is on!"
    assert extension_acts._one({"kind": "boost", "user": "U1", "name": "Moss", "part": "voices", "id": "ghost", "bits": 50}, {}) == "Ghost is on!"
    assert picked == ["deep"] and boosted == ["ghost"]
    assert ext.setup_of({}, set(), {}, 0, True, 0, 0)["voices"] == [True, ""]
    monkeypatch.setattr(voice_viewers, "load", lambda: {"on": False, "seconds": 30, "bits": {}})
    assert ext.setup_of({}, set(), {}, 0, True, 0, 0)["voices"][0] is False
