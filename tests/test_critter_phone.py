"""critter_phone.py: what the phone app's Critter Catch page is told, and when it is told to look again."""

import base64
import json
import types

import pytest

from sprigcast import critter_book, critter_items, critter_phone, partners

KEEPERS = {
    "twitch:11": {"name": "Fern", "v": format(1 << 5 | 1 << 1, "x"), "g": format(1 << 5, "x"), "catches": 4,
                  "month": 1, "lv": {"5": 24}, "title": "Sprout Keeper"},
    "youtube:22": {"name": "Moss", "v": format(1 << 5, "x"), "g": "", "catches": 3, "month": 3, "lv": {}},
    "kick:33": {"name": "Ivy", "v": "", "g": "", "catches": 0, "month": 0},
}


@pytest.fixture(autouse=True)
def people(monkeypatch):
    kept = json.loads(json.dumps(KEEPERS))
    monkeypatch.setattr(critter_book, "_keepers", lambda: kept)
    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(None))
    partners.PARTNERS.choose_starter("twitch:11", "Fern", 4)
    critter_phone._PEOPLE.update(version=None, rows=[], ids={})
    monkeypatch.setattr(critter_phone, "_TOLD", [None])
    return kept


def test_keepers_are_paged_searched_and_sorted():
    got = critter_phone.keepers()
    assert [k["keeper"] for k in got["keepers"]] == ["Fern", "Moss", "Ivy"] and got["total"] == 3
    assert got["keepers"][0]["partner"] == {"number": 4, "glimmer": False, "level": partners.START_LEVEL}
    assert got["keepers"][1]["partner"] is None
    assert [k["keeper"] for k in critter_phone.keepers(offset=1, limit=1)["keepers"]] == ["Moss"]
    assert [k["keeper"] for k in critter_phone.keepers(search="@FE")["keepers"]] == ["Fern"]
    assert [k["keeper"] for k in critter_phone.keepers(sort="month")["keepers"]] == ["Moss", "Fern"]
    assert [k["keeper"] for k in critter_phone.keepers(sort="name")["keepers"]] == ["Fern", "Ivy", "Moss"]


def test_a_platform_id_never_leaves():
    assert "twitch:11" not in json.dumps(critter_phone.keepers()) and ":" not in critter_phone.keeper_id("twitch:11")


def test_one_keeper():
    got = critter_phone.keeper(critter_phone.keepers()["keepers"][0]["keeperId"])
    assert got["numbers"] == [1, 5] and got["glimmerNumbers"] == [5] and got["levels"] == {"5": 24}
    assert got["partner"]["growsAt"] == partners.grows_at(4) and got["partner"]["xpNeeded"] > 0
    assert critter_phone.keeper("nobody") is None
    partner = got["partner"]
    assert partner["health"] == 1.0 and partner["fullHealth"] > 0 and partner["effect"] == ""


def test_what_a_keeper_carries_and_the_shop(monkeypatch):
    monkeypatch.setattr(critter_book, "inventory", lambda key: {"honey": 3, "dewberry": 2})
    got = critter_phone.keeper(critter_phone.keeper_id("twitch:11"))
    # every Basket is listed, a healing item only when they have one
    assert [(i["id"], i["count"]) for i in got["items"] if i["kind"] != "basket"] == [("dewberry", 2)]
    assert dict((i["id"], i["count"]) for i in got["items"])["jar"] == 0
    monkeypatch.setattr(critter_book, "shop", lambda: critter_items.shop(False))
    shop = critter_phone.shop()
    assert shop["open"] is False and shop["items"][0] == {
        "id": "jar", "name": "Basket", "kind": "basket", "does": "A plain woven Basket.", "points": 50}


def test_who_has_a_critter():
    got = critter_phone.critter(5)
    assert got["count"] == 2 and [(k["keeper"], k["caughtLevel"]) for k in got["keepers"]] == [("Fern", 24), ("Moss", 0)]
    assert critter_phone.critter(9)["count"] == 0 and critter_phone.critter(999) is None


def test_the_guide_and_its_pictures():
    got = critter_phone.guide()
    assert [c["number"] for c in got["critters"]] == list(range(1, 152)) and got["pictures"]
    second = got["critters"][4]
    assert (second["growsFrom"], second["growsInto"]) == (4, 6) and got["critters"][3]["growsFrom"] is None
    json.dumps(got)
    for glimmer in (False, True):
        raw = base64.b64decode(critter_phone.picture(5, glimmer))
        assert raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" and len(raw) < 60_000
    assert critter_phone.picture(0) is None


def test_apps_hear_only_about_changes(monkeypatch, people):
    playing = {"critter": None, "paused": False, "live": True, "next": 90, "visits": 1, "caught": 0, "glimmers": 0,
               "top": []}
    monkeypatch.setattr(critter_book, "now_playing", lambda: dict(playing))
    monkeypatch.setattr(critter_book, "shop", lambda: {"open": False, "items": []})  # (another file may have opened it)
    assert critter_phone.changed() == []  # the first look
    playing["next"] = 40
    assert critter_phone.changed() == []  # a countdown isn't a change: the phone counts by itself
    playing["critter"] = {"num": 5, "glimmer": False, "left": 60, "health": 1.0, "caught_by": []}
    assert critter_phone.changed() == ["game"]
    playing["critter"] = {**playing["critter"], "left": 50}
    assert critter_phone.changed() == []
    people["kick:33"]["catches"] = 1
    assert critter_phone.changed() == ["keepers"]
    monkeypatch.setattr(critter_book, "shop", lambda: {"open": True, "items": []})  # opened: the prices page hears it
    assert critter_phone.changed() == ["keepers"]
    assert critter_phone.changed() == []
    assert critter_phone.game_now()["here"]["types"] == critter_book.entry(5)["types"]


def test_the_plugins_answers(monkeypatch):
    from sprigcast.control.native import ApiError
    from sprigcast.store import critter_catch as cc

    monkeypatch.setattr(cc, "_settings", lambda api: {})
    api = types.SimpleNamespace()
    assert cc._keepers(api, {"limit": 2})["total"] == 3
    for bad in ({"limit": 51}, {"limit": True}, {"offset": -1}, {"sort": "size"}):
        with pytest.raises(ApiError):
            cc._keepers(api, bad)
    with pytest.raises(ApiError):
        cc._keeper(api, {"keeperId": "nobody"})
    with pytest.raises(ApiError):
        cc._critter(api, {})
    assert cc._guide_picture(api, {"num": 5, "glimmer": True})["webp"]
    told = []
    monkeypatch.setattr(cc, "send_event", lambda _api, name, data: told.append((name, data)))
    monkeypatch.setattr(critter_phone, "changed", lambda: ["game"])
    cc._tell_apps(api)
    monkeypatch.setattr(critter_phone, "changed", lambda: [])
    cc._tell_apps(api)
    assert told == [("crittercatch.changed", {"what": ["game"]})]
