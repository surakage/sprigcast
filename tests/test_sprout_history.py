"""What the Sprouts page needs behind it: off steps, Only If, folders, tests of one step or trigger, History, a file of
its own (user 2026-12-29 "Build")."""

import pytest
from test_sprout_flow import _run, _say, heard, kept_file  # noqa: F401 (fixtures)
from test_sprouts import _idle, _sprout, api, said  # noqa: F401 (fixtures)

from sprigcast import chat_extras, chat_sap, sprout_files, sprout_history, sprouts


def test_an_off_step_is_left_alone(heard):  # noqa: F811
    _run([{**_say("no"), "off": True}, _say("yes")])
    assert heard() == ["yes"]
    assert "off" not in sprouts.clean_step(_say("yes")) and sprouts.clean_step({**_say("no"), "off": True})["off"]


def test_only_if_leaves_it_out_and_history_says_why(heard, monkeypatch):  # noqa: F811
    on_air = [("gaming", "Gameplay")]
    monkeypatch.setattr(chat_extras, "blooms_on_air", lambda: on_air)
    asked = {"test": "bloom", "op": "is", "right": "gaming"}
    sprout = _sprout([_say("hi")], only=[asked], when=[{"kind": "follow"}])
    who = sprouts.Who("twitch", "Fern")
    assert sprouts.offer(sprouts.Run(sprout, "follow", who)) == ""
    _idle()
    on_air[0] = ("chat", "Just Chatting")
    assert sprouts.offer(sprouts.Run(sprout, "follow", sprouts.Who("twitch", "Moss")))
    assert heard() == ["hi"]
    left, worked = sprout_history.rows()
    assert (left["went"], left["asked"]["right"], left["who"]["user"]) == ("left", "gaming", "Moss")
    assert (worked["went"], worked["who"]["user"]) == ("worked", "Fern")
    assert sprouts.run_again({**left, "sprout": "gone"}) == "That Sprout is gone."


def test_run_again_is_for_the_same_viewer(heard, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sprouts, "_changed", lambda: None)
    sprout = sprouts.save(sprouts.clean({"do": [_say("{user} {amount}")], "only": [{"test": "platform", "right": "kick"}]}))
    assert sprouts.offer(sprouts.Run(sprout, "money", sprouts.Who("twitch", "Fern", amount=5)))
    assert sprouts.run_again(sprout_history.rows()[0]) == ""
    _idle()
    assert heard() == ["Fern 5"]


def test_history_keeps_a_problem_inside_a_block_and_clears(kept_file):  # noqa: F811
    _run([{"kind": "if", "test": "chance", "right": "100", "do": [{"kind": "sound"}]}])
    row = sprout_history.rows()[0]
    assert (row["went"], row["step"], row["why"]) == ("bad", "sound", "it has no sound picked")
    sprout_history.save(now=True)
    sprout_history.reset()
    assert sprout_history.rows()[0]["step"] == "sound"
    sprout_history.clear()
    sprout_history.reset()
    assert sprout_history.rows() == []


def test_a_test_says_how_each_step_went_also_inside_blocks():
    do = [{"kind": "wait", "seconds": 0.1}, _say("x"), {"kind": "if", "test": "chance", "right": "100", "do": [{"kind": "sound"}]}]
    sprout = _sprout(do)
    sprouts.try_it(sprout)
    _idle()
    marks = sprouts.RESULTS[sprout["id"]]["marks"]
    assert {at: m["went"] for at, m in marks.items()} == {"0": "done", "1": "left", "2": "done", "2.do.0": "bad"}
    assert sprout_history.rows() == [], "a test isn't kept"


def test_one_step_is_tested_alone():
    sprout = _sprout([{"kind": "wait", "seconds": 60}, {"kind": "repeat", "times": 1, "do": [{"kind": "wait", "seconds": 0.1, "off": True}]}])
    sprouts.try_it(sprout, only="1.do.0")
    _idle()
    assert {at: m["went"] for at, m in sprouts.RESULTS[sprout["id"]]["marks"].items()} == {"1.do.0": "done"}


def test_a_trigger_is_tested_with_a_name_and_an_amount():
    seen = {}
    sprout = _sprout([{"kind": "value", "name": "x", "how": "set", "to": "{user} {amount} {message}"}], only=[{"test": "platform", "right": "kick"}])
    old = sprouts.Run.work

    def work(run):
        old(run)
        seen.update(run.values)

    sprouts.Run.work = work
    try:
        sprouts.try_it(sprout, when=sprouts.clean_when({"kind": "raid"}), user="Fern", amount=1200, text="hey")
        _idle()
    finally:
        sprouts.Run.work = old
    assert seen["x"] == "Fern 1,200 hey"


def test_folders_keep_their_order_and_their_sprouts(kept_file, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sprouts, "_changed", lambda: None)
    one = sprouts.save(sprouts.clean({"name": "One", "folder": "Fun"}))
    sprouts.set_folders(["Stream", "Fun"])
    assert sprouts.folders() == ["Stream", "Fun"]
    sprouts.rename_folder("Fun", "Party")
    assert sprouts.folders() == ["Stream", "Party"] and sprouts.get(one["id"])["folder"] == "Party"
    sprouts._DATA.clear()
    assert sprouts.folders() == ["Stream", "Party"]
    sprouts.set_folders(["Stream"])
    assert sprouts.get(one["id"])["folder"] == ""


def test_a_picture_file_shows_for_its_time_and_goes(api, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.host, "commit_quiet", lambda: api.host.commits.append("quiet"), raising=False)
    (tmp_path / "Bang.png").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("x")
    before = [len(s.items) for s in api.col.scenes]
    run = sprouts.Run(_sprout([{"kind": "picture", "file": str(tmp_path), "place": "top_left", "for_s": 0.3},
                               {"kind": "wait", "seconds": 0.1}]), "follow")
    seen = []
    old = sprouts.RUNNERS["wait"]
    monkeypatch.setitem(sprouts.RUNNERS, "wait", lambda r, s: (seen.append(
        [(x.name, x.settings["path"]) for x in api.col.sources if x.id.startswith(sprout_files.MARK)]), old(r, s)))
    sprouts._go(run)
    _idle()
    assert seen == [[("Bang", str(tmp_path / "Bang.png"))]]
    assert [len(s.items) for s in api.col.scenes] == before and "items" not in api.host.commits
    assert not [x for x in api.col.sources if x.id.startswith(sprout_files.MARK)]


def test_a_moved_file_says_so(api):  # noqa: F811
    run = _run([{"kind": "sound", "file": "/gone/Bang.mp3"}])
    assert run.problem == "the file was moved"


def test_a_file_a_save_caught_is_taken_out_at_the_next_start(api, tmp_path):  # noqa: F811
    (tmp_path / "a.png").write_bytes(b"x")
    source = sprout_files.put(api, tmp_path / "a.png", "picture", "full")
    assert any(i.source == source for s in api.col.scenes for i in s.items)
    sprouts.put_back_leftovers()
    assert not any(i.source == source for s in api.col.scenes for i in s.items)


def test_a_sap_that_goes_past_a_number_starts_it(heard, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sprouts, "_changed", lambda: None)
    sprouts.save(sprouts.clean({"do": [_say("top {message}")], "when": [{"kind": "sap", "sap": "apex.rp", "how": "reaches", "to": "100"}]}))
    said_now = ["90"]
    monkeypatch.setattr(chat_sap, "fill", lambda *_a, **_k: said_now[0])
    monkeypatch.setattr("sprigcast.core.workers.run", lambda job, *a, name="": job(*a))
    for at, value in enumerate(["90", "95", "100", "120"]):
        said_now[0] = value
        sprouts._sap_look(at * 100.0)
        _idle()
    assert heard() == ["top 100"]


@pytest.mark.parametrize("kind", ["share", "likes"])
def test_tiktok_shares_and_likes_start_one(heard, monkeypatch, kind):  # noqa: F811
    from sprigcast.events import StreamEvent

    monkeypatch.setattr(sprouts, "_changed", lambda: None)
    sprouts.save(sprouts.clean({"do": [_say(kind)], "when": [{"kind": kind}]}))
    sprouts.heard_event(StreamEvent(kind, "tiktok", "Fern", amount=1000))
    _idle()
    assert heard() == [kind]
