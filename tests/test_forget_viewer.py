"""Delete My Data in the phone app: everything about that viewer goes, and nobody else's."""

import json

import pytest

from sprigcast import acorn_extras, chat_bot, community, critter_items, extension_acts, forget_viewer, partners, phone_viewers
from sprigcast import extension_link as ext


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(community, "account_file", lambda name: tmp_path / name)
    monkeypatch.setattr(phone_viewers, "_KEPT", {"path": None, "data": None, "at": -1e9})
    monkeypatch.setattr(ext, "LINK", ext.Link())
    monkeypatch.setattr(community, "_BOARDS", [])
    book = partners.Partners(tmp_path / partners.FILE)
    monkeypatch.setattr(partners, "PARTNERS", book)
    community.board(partners.FILE, book, partners.Partners.reload)
    monkeypatch.setattr(ext, "_loaded", lambda kind: None)
    monkeypatch.setattr(chat_bot, "_ledger_path", lambda: tmp_path / "points.json")
    monkeypatch.setattr(chat_bot, "_signed_in", lambda place: "me")
    monkeypatch.setattr(chat_bot, "_OWNERS", {"at": -1e9, "now": None})
    monkeypatch.setattr(chat_bot, "_LEDGER", {})
    monkeypatch.setattr(chat_bot, "_STORE", {})
    acorn_extras.forget()
    critter_items.forget()
    yield tmp_path
    acorn_extras.forget()
    critter_items.forget()


class Rows:
    def __init__(self, path=None):
        self.path, self.data = path, community.load_json(path)


def put(home, name, data):
    (home / name).write_text(json.dumps(data))
    return community.board(name, Rows(home / name), Rows.__init__)


def test_everything_of_theirs_goes_and_nobody_elses(home):
    for key, name in (("twitch:42", "Ann"), ("kick:42", "Bo")):
        partners.PARTNERS.choose_starter(key, name, 4)
        chat_bot.add_points(key, 100, name)
        acorn_extras.pouch_add(key, "acorn", 2, name)
    catch = put(home, "critter-catch.json", {"keepers": {"twitch:42": {"name": "Ann", "lv": {"42": 9}},
                                                         "kick:42": {"name": "Bo", "lv": {"42": 7}}},
                                             "hall": [{"month": "2026-11", "name": "Ann"}, {"month": "2026-10", "name": "Bo"}]})
    pond = put(home, "pond_cast.json", {"rows": {"twitch:42": {"score": 3}, "kick:42": {"score": 4}}, "extra": {
        "log": {"names": {"twitch:42": "Ann"}, "fish": {"kick:42": {"pike": {"n": 1, "helped": ["Ann", "Cy"]}}}},
        "records": {"pike": {"cm": 9, "name": "Ann", "key": "twitch:42"}, "carp": {"cm": 8, "name": "Bo", "key": "kick:42"}}}})
    five = put(home, "first_five.json", {"rows": {"42": {"name": "Ann"}, "7": {"name": "Di"}},
                                         "places": [{"id": "42", "name": "Ann"}, {"id": "7", "name": "Di"}]})
    owed = put(home, "punishments.json", {"owed": [{"name": "Squats", "viewer": "Ann", "key": "twitch:42"}]})
    (home / "canopy_quiz-wins.json").write_text(json.dumps({"rows": {"twitch:42": {"points": 1}, "kick:42": {"points": 2}}}))

    told = extension_acts.handle([{"user": "42", "kind": "forget", "from": "phone"}], {})
    assert told == {}
    assert set(partners.PARTNERS.viewers) == {"kick:42"} == set(chat_bot._ledger()["viewers"])
    assert acorn_extras.pouch("twitch:42") == {} and acorn_extras.pouch("kick:42") == {"acorn": 2}
    assert catch.data == {"keepers": {"kick:42": {"name": "Bo", "lv": {"42": 7}}}, "hall": [{"month": "2026-10", "name": "Bo"}]}
    assert pond.data == {"rows": {"kick:42": {"score": 4}}, "extra": {
        "log": {"names": {}, "fish": {"kick:42": {"pike": {"n": 1, "helped": ["Cy"]}}}},
        "records": {"carp": {"cm": 8, "name": "Bo", "key": "kick:42"}}}}
    assert five.data == {"rows": {"7": {"name": "Di"}}, "places": [{"id": "7", "name": "Di"}]}
    assert owed.data["owed"]  # the streamer's own list stays
    assert json.loads((home / "canopy_quiz-wins.json").read_text()) == {"rows": {"kick:42": {"points": 2}}}
    assert "Ann" not in "".join(p.read_text() for p in home.glob("*.json") if p.name != "punishments.json")


def test_their_critters_health_moves_and_effects_go_too(home):
    for key in ("twitch:42", "twitch:421"):
        who = critter_items.of(key, 4)
        critter_items.set_health(who, 0.4)
        critter_items.use_move(who, "Tackle", 5)
        critter_items.set_effect(who, "Singed")
        critter_items.add(key, "honey", 2)
    extension_acts.handle([{"user": "42", "kind": "forget", "from": "phone"}], {})
    critter_items.forget()  # (as after a restart)
    gone, kept = critter_items.of("twitch:42", 4), critter_items.of("twitch:421", 4)
    assert critter_items.health(gone) == 1.0 and not critter_items.tired(gone) and not critter_items.effect(gone)
    assert critter_items.inventory("twitch:42") == {} and critter_items.inventory("twitch:421") == {"honey": 2}
    assert critter_items.health(kept) < 0.5 and critter_items.tired(kept) == ["Tackle"]
    assert critter_items.effect(kept) == "Singed"
    assert "twitch:42#" not in (home / critter_items.FILE).read_text()


def test_only_the_phone_app_can_ask_and_one_bad_part_never_stops_the_rest(home, monkeypatch, caplog):
    chat_bot.add_points("twitch:42", 100, "Ann")
    for act in ({"user": "42", "kind": "forget"}, {"user": "nobody", "kind": "forget", "from": "phone"}):
        extension_acts.handle([act], {})
    assert chat_bot.points_of("twitch:42") == 100

    def broken(_key):
        raise OSError("disk")

    monkeypatch.setattr(forget_viewer, "_boards", broken)
    with caplog.at_level("INFO"):
        extension_acts.handle([{"user": "42", "kind": "forget", "from": "phone"}], {})
    assert chat_bot.points_of("twitch:42") == 0
    assert "Ann" not in caplog.text and "42" not in caplog.text.replace("line 42", "")


def test_it_goes_off_air_too(home, monkeypatch):
    from types import SimpleNamespace

    from sprigcast import plugin_hooks

    asked = []
    monkeypatch.setattr(plugin_hooks, "live_for_viewers", lambda: None)
    monkeypatch.setattr(forget_viewer, "forget", asked.append)
    link = ext.LINK
    for name in ("setup_due", "schedule_due", "sign_off_due"):
        monkeypatch.setattr(link, name, lambda now: False)
    monkeypatch.setattr(link, "auth", lambda: "123.key")
    link.acts.append({"user": "kick:9", "kind": "forget", "from": "phone"})
    ext.look(SimpleNamespace(col=SimpleNamespace(sources=[])))
    assert asked == ["kick:9"]
