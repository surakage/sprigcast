"""YouTube viewers' names are read again within 30 days or deleted (youtube_names.py)."""

import json

import pytest

from sprigcast import (
    acorn_extras,
    chat_bot,
    community,
    critter_items,
    forget_viewer,
    partners,
)
from sprigcast import extension_link as ext
from sprigcast import youtube_names as yn

NOW = 1_800_000_000.0
DAY = yn.DAY_S
ANN, BO, CY = (f"youtube:UC{c * 22}" for c in "abc")


class Rows:
    def __init__(self, path=None):
        self.path, self.data = path, community.load_json(path)


@pytest.fixture
def home(tmp_path, monkeypatch):
    here = tmp_path / "accounts" / "twitch-me"
    here.mkdir(parents=True)
    monkeypatch.setattr(community, "account_file", lambda name: here / name)
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    monkeypatch.setattr(yn, "_path", lambda: tmp_path / yn.FILE)
    monkeypatch.setattr(community, "_BOARDS", [])
    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(here / partners.FILE))
    community.board(partners.FILE, partners.PARTNERS, partners.Partners.reload)
    monkeypatch.setattr(ext, "LINK", ext.Link())
    monkeypatch.setattr(ext, "_loaded", lambda kind: None)
    monkeypatch.setattr(chat_bot, "_ledger_path", lambda: tmp_path / "points.json")
    monkeypatch.setattr(chat_bot, "_signed_in", lambda place: "me" if place != "kick" else "")
    monkeypatch.setattr(chat_bot, "_OWNERS", {"at": -1e9, "now": None})
    monkeypatch.setattr(chat_bot, "_LEDGER", {})
    monkeypatch.setattr(chat_bot, "_STORE", {})
    acorn_extras.forget()
    critter_items.forget()
    yield tmp_path
    acorn_extras.forget()
    critter_items.forget()


def points(home, **accounts):
    (home / "points.json").write_text(json.dumps({"month": community.month_of(NOW), "accounts": {
        owner.replace("_", ":"): rows for owner, rows in accounts.items()}}))


def row(name, days_ago=None, n=5):
    return {"name": name, "points": n, **({} if days_ago is None else {"last": int(NOW - days_ago * DAY)})}


def board(home, name, data, account="twitch-me"):
    path = home / "accounts" / account / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data))
    return community.board(name, Rows(path), Rows.__init__) if account == "twitch-me" else path


def run(signed_in=True, at=NOW, asks=None):
    asked = []

    def answer(ids):
        asked.append(ids)
        return (asks or (lambda _ids: {}))(ids)

    for change in yn.look(signed_in, at, answer):
        change()
    return asked


def of(names):
    """An answer with these channels (others are closed)."""
    return lambda ids: {i: names[f"youtube:{i}"] for i in ids if f"youtube:{i}" in names}


def kept(home):
    return json.loads((home / yn.FILE).read_text())


def test_only_viewers_not_seen_lately_are_looked_up_and_their_name_changes_everywhere(home):
    points(home, youtube_me={ANN: row("Old Ann", 40), BO: row("Bo", 3)}, youtube_other={ANN: row("Old Ann", 60)},
           twitch_me={"twitch:7": row("Old Ann")})
    catch = board(home, "critter-catch.json", {"keepers": {ANN: {"name": "Old Ann", "lv": 3}, BO: {"name": "Older Bo"}},
                                               "hall": [{"month": "2026-11", "name": "Old Ann"}]})
    pond = board(home, "pond_cast.json", {"extra": {"log": {"names": {ANN: "Old Ann"}},
                                                    "records": {"pike": {"key": ANN, "name": "Old Ann", "cm": 9}}}})
    away = board(home, "pond_cast.json", {"rows": {ANN: {"name": "Old Ann"}}}, "twitch-second")
    acorn_extras.pouch_add(ANN, "acorn", 2, "Old Ann")
    (home / "chat-walkers.json").write_text(json.dumps({"season": 2, "picks": {ANN: {"name": "Old Ann", "num": 4}}}))

    asked = run(asks=of({ANN: ("New Ann", "newann")}))
    assert asked == [[ANN[8:]]]  # Bo chatted 3 days ago: no call for them
    viewers = chat_bot._ledger()["viewers"]
    assert viewers[ANN]["name"] == "New Ann" and viewers[ANN]["points"] == 5 and viewers["twitch:7"]["name"] == "Old Ann"
    assert chat_bot._STORE["youtube:other"][ANN]["name"] == "New Ann"
    assert catch.data == {"keepers": {ANN: {"name": "New Ann", "lv": 3}, BO: {"name": "Bo"}},  # (what chat said: free)
                          "hall": [{"month": "2026-11", "name": "New Ann"}]}
    assert pond.data["extra"] == {"log": {"names": {ANN: "New Ann"}}, "records": {"pike": {"key": ANN, "name": "New Ann", "cm": 9}}}
    assert json.loads(away.read_text()) == {"rows": {ANN: {"name": "New Ann"}}}
    assert acorn_extras.load()["names"][ANN] == "New Ann" and acorn_extras.pouch(ANN) == {"acorn": 2}
    assert json.loads((home / "chat-walkers.json").read_text())["picks"][ANN] == {"name": "New Ann", "num": 4}
    assert run(at=NOW + DAY) == []  # fresh for the next 25 days
    assert len(run(at=NOW + 26 * DAY, asks=of({ANN: ("New Ann", ""), BO: ("Bo", "")}))) == 1


def test_a_closed_channel_goes_on_the_second_look_only(home):
    points(home, youtube_me={ANN: row("Ann", 40), BO: row("Bo", 41)}, youtube_other={ANN: row("Ann", 40)})
    wins = board(home, "word_bloom.json", {"rows": {ANN: {"name": "Ann"}, BO: {"name": "Bo"}}})
    away = board(home, "word_bloom.json", {"rows": {ANN: {"name": "Ann"}, BO: {"name": "Bo"}}}, "twitch-second")
    there = of({BO: ("Bo", "")})
    run(asks=there)
    assert ANN in chat_bot._ledger()["viewers"] and kept(home)["missing"] == {ANN: int(NOW)}
    run(at=NOW + 3600, asks=there)
    assert ANN in chat_bot._ledger()["viewers"]
    run(at=NOW + DAY, asks=there)
    assert set(chat_bot._ledger()["viewers"]) == {BO} and set(chat_bot._STORE["youtube:other"]) == set()
    assert wins.data == {"rows": {BO: {"name": "Bo"}}} == json.loads(away.read_text())
    assert kept(home)["missing"] == {} and set(kept(home)["at"]) == {BO}


def test_one_who_chats_again_before_the_change_is_never_deleted(home, monkeypatch):
    points(home, youtube_me={ANN: row("Ann", 40), BO: row("Bo", 40)})
    run()
    todo = yn.look(True, NOW + DAY, lambda ids: {})
    monkeypatch.setattr(chat_bot.time, "time", lambda: NOW + DAY)
    chat_bot._stat(ANN, "Ann", lines=1)
    for change in todo:
        change()
    assert set(chat_bot._ledger()["viewers"]) == {ANN}


def test_a_failed_look_changes_nothing_and_is_tried_again_the_same_day(home, caplog):
    points(home, youtube_me={ANN: row("Ann", 40)})

    def broken(_ids):
        raise OSError("Ann is offline")

    for at in (NOW, NOW + DAY, NOW + 2 * DAY):
        with caplog.at_level("INFO"):
            run(at=at, asks=broken)
    assert chat_bot._ledger()["viewers"][ANN]["name"] == "Ann" and kept(home)["missing"] == {}
    assert kept(home)["looked"] == NOW + 2 * DAY - DAY + yn.RETRY_S
    assert "Ann" not in caplog.text and ANN[8:] not in caplog.text


@pytest.mark.parametrize("reply", [{}, {"error": 1}, {"kind": "youtube#channelListResponse"}, []])
def test_an_odd_answer_is_a_failed_look(monkeypatch, reply):
    from sprigcast.output import stream_details as sd

    monkeypatch.setattr(sd, "_with_token", lambda service, call: call("t"))
    monkeypatch.setattr(sd, "_yt", lambda token, method, path: reply)
    with pytest.raises(yn.Odd):
        yn.ask([str(n) for n in range(5)])


def test_the_question_to_youtube(monkeypatch):
    from sprigcast.output import stream_details as sd

    paths = []
    monkeypatch.setattr(sd, "_with_token", lambda service, call: call("t"))
    monkeypatch.setattr(sd, "_yt", lambda token, method, path: paths.append((method, path)) or {
        "kind": "youtube#channelListResponse", "items": [{"id": "UCx", "snippet": {"title": "Ann", "customUrl": "@ann-1"}}]})
    assert yn.ask(["UCx", "UCy"]) == {"UCx": ("Ann", "ann-1")}
    assert paths == [("GET", "channels?part=snippet&maxResults=50&id=UCx,UCy")]


def test_the_name_stays_the_kind_chat_gives():
    assert yn.name_now({"ann-1"}, "Ann Lee", "Ann-1") == "Ann-1"
    assert yn.name_now({"Ann Lee"}, "Ann Lee", "ann-1") == "Ann Lee"
    assert yn.name_now({"oldann"}, "Ann Lee", "ann-1") == "ann-1"
    assert yn.name_now({"Old Ann"}, "Ann Lee", "ann-1") == "Ann Lee"
    assert yn.name_now({yn.NO_NAME}, "Ann Lee", "ann-1") == "Ann Lee"
    assert yn.name_now({"oldann"}, "Ann Lee", "") == "Ann Lee"


def test_a_month_signed_out_takes_the_names_and_keeps_the_points(home):
    points(home, youtube_me={ANN: row("Ann", 40), BO: row("Bo", 2)})
    wins = board(home, "word_bloom.json", {"rows": {ANN: {"name": "Ann", "score": 3}, CY: {"name": "Cy"}},
                                           "winners": [{"month": "2026-10", "name": "Ann"}, {"month": "2026-09", "name": "Di"}]})
    assert run(signed_in=False) == [] and wins.data["rows"][ANN]["name"] == "Ann"  # the 30 days start
    run(signed_in=False, at=NOW + 29 * DAY)
    assert wins.data["rows"][ANN]["name"] == "Ann"
    run(signed_in=False, at=NOW + 30 * DAY)
    viewers = chat_bot._ledger()["viewers"]
    assert viewers[ANN]["name"] == viewers[BO]["name"] == yn.NO_NAME and viewers[ANN]["points"] == 5
    assert wins.data == {"rows": {ANN: {"name": yn.NO_NAME, "score": 3}, CY: {"name": yn.NO_NAME}},
                         "winners": [{"month": "2026-10", "name": yn.NO_NAME}, {"month": "2026-09", "name": "Di"}]}
    chat_bot._ledger()["viewers"][ANN].update(name="Ann", last=int(NOW + 31 * DAY))  # they chat again
    chat_bot.save_points()
    run(signed_in=False, at=NOW + 32 * DAY)
    assert wins.data["rows"] == {ANN: {"name": "Ann", "score": 3}, CY: {"name": yn.NO_NAME}}
    assert wins.data["winners"][0]["name"] == yn.NO_NAME  # (no way to tell whose it was)


def test_a_month_of_failed_looks_takes_the_names_too_and_a_good_one_brings_them_back(home):
    points(home, youtube_me={ANN: row("Ann", 400), BO: row("Bo", 2)})

    def broken(_ids):
        raise OSError

    for day in (0, 29):  # (Ann was away long before the first look: counted from that look)
        run(at=NOW + day * DAY, asks=broken)
        assert chat_bot._ledger()["viewers"][ANN]["name"] == "Ann"
    run(at=NOW + 30 * DAY, asks=broken)
    viewers = chat_bot._ledger()["viewers"]
    assert viewers[ANN]["name"] == yn.NO_NAME and viewers[ANN]["points"] == 5
    run(at=NOW + 31 * DAY, asks=of({ANN: ("Ann Lee", ""), BO: ("Bo", "")}))
    assert chat_bot._ledger()["viewers"][ANN]["name"] == "Ann Lee"


def test_the_ais_notes_about_youtube_viewers_go_after_a_month(tmp_path, monkeypatch):
    from sprigcast import chat_ai

    path = tmp_path / "memory.jsonl"
    path.write_text("".join(json.dumps({"id": str(n), "text": f"note {n}", "about": about, "at": NOW - days * DAY}) + "\n"
                            for n, (about, days) in enumerate((("youtube:ann", 31), ("youtube:ann", 29), ("twitch:di", 90), ("", 90)))))
    monkeypatch.setattr(chat_ai, "_memory_path", lambda: path)
    monkeypatch.setattr(chat_ai, "_MEM", [])
    monkeypatch.setattr(chat_ai, "_MEM_READ", [False])
    assert chat_ai.forget_old("youtube", NOW - 30 * DAY) == 1 and chat_ai.forget_old("youtube", NOW - 30 * DAY) == 0
    assert [json.loads(line)["id"] for line in path.read_text().splitlines()] == ["1", "2", "3"]


def test_a_name_two_viewers_share_stays_with_past_winners():
    data = {"rows": {ANN: {"name": "Ann"}, "twitch:1": {"name": "Ann"}}, "hall": [{"month": "2026-10", "name": "Ann"}]}
    assert yn.renamed(data, {ANN: "Di"}) == {"rows": {ANN: {"name": "Di"}, "twitch:1": {"name": "Ann"}},
                                             "hall": [{"month": "2026-10", "name": "Ann"}]}


def test_fifty_to_a_call_and_a_daily_most(home):
    points(home, youtube_me={f"youtube:UC{n:022d}": row(f"v{n}", 100 - n / 100) for n in range(1100)})
    asked = run(asks=lambda ids: {i: ("Same", "") for i in ids})
    assert len(asked) == yn.MOST_CALLS and {len(ids) for ids in asked} == {50} and asked[0][0].endswith("0" * 22)
    assert sum(map(len, run(at=NOW + DAY, asks=lambda ids: {i: ("Same", "") for i in ids}))) == 100


def test_the_clock_looks_once_a_day_on_a_worker_and_changes_one_thing_a_second(home, monkeypatch):
    from sprigcast.chat import youtube
    from sprigcast.core import workers

    points(home, youtube_me={ANN: row("Old Ann")})
    monkeypatch.setattr(workers, "run", lambda job, *args, name="": job())
    monkeypatch.setattr(yn.time, "time", lambda: NOW)
    calls = []
    monkeypatch.setattr(yn.look, "__defaults__", (lambda ids: calls.append(ids) or {ANN[8:]: ("Ann", "")},))
    monkeypatch.setattr(youtube, "quota_paused", lambda: 5.0)
    yn.tick(0.0)
    yn.tick(yn.FIRST_AFTER_S)
    yn.tick(yn.FIRST_AFTER_S + 1)
    assert not calls and not yn.RUN.todo  # today's YouTube limit is used up: tried again in a few hours
    yn.tick(4000.0)
    assert not calls
    monkeypatch.setattr(yn.time, "time", lambda: NOW + yn.RETRY_S)
    monkeypatch.setattr(youtube, "quota_paused", lambda: 0.0)
    yn.tick(8000.0)
    assert len(calls) == 1 and len(yn.RUN.todo) == 2 and chat_bot._ledger()["viewers"][ANN]["name"] == "Old Ann"
    yn.tick(8001.0)
    assert chat_bot._ledger()["viewers"][ANN]["name"] == "Ann"
    yn.tick(8002.0)
    yn.reset()  # a restart the same day
    yn.tick(0.0)
    yn.tick(9000.0)
    assert len(calls) == 1


def test_delete_my_data_still_says_why(home, caplog):
    with caplog.at_level("INFO"):
        forget_viewer.forget(ANN)
    assert "as they asked in the phone app" in caplog.text
