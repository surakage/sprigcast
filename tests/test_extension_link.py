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
    assert ext.twitch_journals(keepers) == {"123": {"name": "Ann", "v": "6", "g": "0"}}


def test_jobs_send_only_what_changed(monkeypatch):
    files = {"critter-catch.json": {"keepers": {"twitch:1": {"name": "Ann", "v": "2", "g": "", "month": 1}}}}
    monkeypatch.setattr(ext.community, "data_file", lambda name: name)
    monkeypatch.setattr(ext.community, "load_json", lambda path: files.get(path, {}))
    link = ext.Link()
    first = link.jobs({"critter_catch", "chat_walkers"}, {}, True, True)
    assert [path for path, _body, _method in first] == ["/v1/snapshot", "/v1/journals", "/v1/picks"]
    assert first[1][1] == {"keepers": {"1": {"name": "Ann", "v": "2", "g": ""}}}
    assert link.jobs({"critter_catch", "chat_walkers"}, {}, True, False) == []  # nothing changed
    files["critter-catch.json"]["keepers"]["twitch:2"] = {"name": "Bo", "v": "4", "g": ""}
    again = link.jobs({"critter_catch", "chat_walkers"}, {}, True, False)
    assert [path for path, _b, _m in again] == ["/v1/journals"]
    assert again[0][1] == {"keepers": {"2": {"name": "Bo", "v": "4", "g": ""}}}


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
    source = cw.ChatWalkersSource("w", {})
    kind = cw.village()[3]
    w = source.crowd.come("twitch:42", "Ann", 0.0, source.settings)
    ext.LINK.picks[:] = [{"user": "42", "name": "Ann", "num": kind.num, "glimmer": True},
                         {"user": "x", "num": kind.num}, {"user": "7", "num": 99999}]
    source._extension_picks(0.0)
    assert (w.num, w.glimmer) == (kind.num, True)
    assert cw.PICKS.of("twitch:42", "Ann") == (kind.num, True)
    assert ext.LINK.picks == []
