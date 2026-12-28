"""Viewers playing from the SprigCast phone app (user 2026-12-25): the switch, who a viewer is, what goes to the helper
and what a phone can do."""

import json

import pytest

from sprigcast import community, extension_acts, partners, phone_viewers
from sprigcast import extension_link as ext

YT = "youtube:UC" + "a" * 22


@pytest.fixture
def kept(tmp_path, monkeypatch):
    monkeypatch.setattr(community, "account_file", lambda name: tmp_path / name)
    monkeypatch.setattr(phone_viewers, "_KEPT", {"path": None, "data": None, "at": -1e9})
    link = ext.Link()
    monkeypatch.setattr(ext, "LINK", link)
    monkeypatch.setattr(link, "auth", lambda: "123.key")
    return link


@pytest.fixture
def posts(kept, monkeypatch):
    from sprigcast.core import workers

    sent = []
    monkeypatch.setattr(workers, "run", lambda job, name="": job())
    monkeypatch.setattr(ext, "_post", lambda path, auth, body, method="POST": sent.append((path, body)) or {})
    monkeypatch.setattr(phone_viewers, "share_body",
                        lambda: {"on": phone_viewers.sharing(), "name": "Fern", "places": {}, "keys": 2})
    return sent


def test_who_a_viewer_is(kept):
    assert phone_viewers.key_of("42") == "twitch:42" and phone_viewers.key_of(YT) == YT
    assert phone_viewers.key_of("kick:678") == "kick:678"
    for bad in ("", None, "twitch:42", "kick:name", "youtube:UCshort", "tiktok:1", "٣", "kick:1\n"):
        assert phone_viewers.key_of(bad) == ""
    assert phone_viewers.uid_of("twitch:42") == "42" and phone_viewers.uid_of(YT) == ""  # off: Twitch viewers only
    phone_viewers.share(True)
    assert phone_viewers.uid_of(YT) == YT and phone_viewers.uid_of("kick:678") == "kick:678"
    assert phone_viewers.uid_of("kick:fernfan") == phone_viewers.uid_of("tiktok:1") == ""


def test_other_places_go_up_only_while_the_switch_is_on(kept, tmp_path, monkeypatch):
    keepers = {"twitch:1": {"name": "Ann", "v": "2"}, YT: {"name": "Bo", "v": "4"}, "kick:7": {"name": "Cy", "v": "6"}}
    book = partners.Partners(tmp_path / "p.json")
    monkeypatch.setattr(partners, "PARTNERS", book)
    for key in keepers:
        book.choose_starter(key, "x", 1)
    assert set(ext.twitch_journals(keepers)) == {"1"} == set(ext.partner_views())
    phone_viewers.share(True)
    assert set(ext.twitch_journals(keepers)) == {"1", YT, "kick:7"} == set(ext.partner_views())


def test_the_helper_hears_only_when_it_has_to(kept, posts):
    kept.send_share(100.0)
    assert posts == []  # never turned on: nothing at all is said
    phone_viewers.share(True)
    kept.send_share(101.0)
    kept.send_share(200.0)
    assert [(p, b["on"], b["keys"]) for p, b in posts] == [("/v1/share", True, 2)]  # once, not every look
    assert phone_viewers.told_on()
    phone_viewers.share(False)
    kept.send_share(201.0)
    assert posts[-1][1]["on"] is False and not phone_viewers.told_on()
    kept._last_share = None
    kept.send_share(400.0)
    assert len(posts) == 2


def test_switching_off_is_said_again_until_the_helper_took_it(kept, posts, monkeypatch):
    phone_viewers.share(True)
    kept.send_share(100.0)
    took = ext._post

    def down(*_a, **_k):
        raise OSError("off line")

    monkeypatch.setattr(ext, "_post", down)
    phone_viewers.share(False)
    kept.send_share(101.0)
    assert phone_viewers.told_on()  # (kept in the file: a restart tries again too)
    monkeypatch.setattr(ext, "_post", took)
    kept._share_at = float("-inf")
    kept.send_share(102.0)
    assert posts[-1][1]["on"] is False and not phone_viewers.told_on()


def test_a_phone_never_pays_with_bits_and_plays_the_critters_only(kept, monkeypatch):
    got = []
    monkeypatch.setattr(extension_acts, "_loaded", lambda kind: None)
    monkeypatch.setattr(extension_acts, "_kept", lambda *a, **k: got.append(a) or "kept")
    act = {"user": YT, "name": "Bo", "from": "phone", "kind": "catch", "bits": 500}
    told = extension_acts.handle([act, {**act, "user": "42", "from": ""}, {**act, "user": "kick:9", "kind": "punish"},
                                  {**act, "user": "nobody"}], {})
    assert [a[0] for a in got] == ["twitch:42"]  # the Twitch viewer's own Bits are still kept
    assert told[YT] == extension_acts.NOT_ON["critter_catch"] and told["kick:9"] == phone_viewers.NOT_YET
    assert "nobody" not in told


def test_chat_and_the_phone_name_a_viewer_the_same_way(kept):
    """What each chat reader really makes of a line: the same person's key on a phone, never a second, empty one."""
    from sprigcast.chat import kick, twitch, youtube
    from sprigcast.chat_bot import viewer_key

    phone_viewers.share(True)
    line = kick.message_from_event("chat.message.sent", {"message_id": "a", "content": "hi",
                                                         "sender": {"user_id": 678, "username": "Fern"}})
    assert viewer_key(line) == "kick:678" == phone_viewers.key_of("kick:678") == phone_viewers.uid_of(viewer_key(line))
    line = youtube.message_from_api({"id": "m", "snippet": {"type": "textMessageEvent",
                                                            "textMessageDetails": {"messageText": "hi"}},
                                     "authorDetails": {"displayName": "Fern", "channelId": YT.partition(":")[2]}})
    assert viewer_key(line) == YT == phone_viewers.uid_of(viewer_key(line))
    line = twitch.message_from_line("@display-name=Fern;id=x;user-id=42 :fern!fern@fern.tmi.twitch.tv PRIVMSG #moss :hi")
    assert viewer_key(line) == "twitch:42" and phone_viewers.uid_of(viewer_key(line)) == "42"


def test_catch_on_a_phone_without_a_basket_picked_never_mentions_bits(kept, monkeypatch):
    import sprigcast.store.critter_catch as cc
    from sprigcast import acorn_extras

    monkeypatch.setattr(extension_acts, "_loaded", lambda kind: cc)
    monkeypatch.setattr(acorn_extras, "pouch", lambda key: {})
    act = {"user": "kick:678", "name": "Bo", "from": "phone", "kind": "catch"}
    assert extension_acts.handle([act], {"critter_catch": {}}) == {"kick:678": phone_viewers.PICK_A_BASKET}
    assert "Bits" in extension_acts.handle([{**act, "user": "42", "from": ""}], {"critter_catch": {}})["42"]


def test_acts_from_a_phone_come_in_with_the_name_on_their_pass(kept, monkeypatch):
    from sprigcast import extension_perks

    asked = []
    monkeypatch.setattr(extension_perks, "tiers", lambda uids: asked.append(uids) or {})
    monkeypatch.setattr(kept, "names_of", lambda uids: {"42": "Ann"} if "42" in uids else {})
    answer = {"picks": [], "acts": [
        {"user": YT, "name": "Bo", "from": "phone", "kind": "catch", "bits": 25},
        {"user": "42", "name": "Not Ann", "kind": "catch", "bits": 25}, {"user": "twitch:1", "kind": "catch"}]}
    monkeypatch.setattr(ext, "_post", lambda *a, **k: json.loads(json.dumps(answer)))
    kept._busy.acquire()
    kept._send("123.key", lambda: [("/v1/picks", None, "GET")])
    assert [(a["user"], a["name"], a["bits"]) for a in kept.take_acts()] == [(YT, "Bo", 0), ("42", "Ann", 25)]
    assert asked == [{"42"}]  # Twitch is only asked about Twitch viewers


def test_a_starter_picked_on_a_phone(kept, tmp_path, monkeypatch):
    import sprigcast.store.chat_walkers as cw

    book = partners.Partners(tmp_path / "p.json")
    monkeypatch.setattr(partners, "PARTNERS", book)
    monkeypatch.setattr(ext.LINK, "picks", [{"user": "kick:678", "name": "Cy", "num": 4, "starter": True, "from": "phone"}])
    cw.ChatWalkersSource("w", {})._extension_picks(0.0)
    assert book.viewers["kick:678"]["via"] == "phone" and book.viewers["kick:678"]["name"] == "Cy"


def test_the_switch_is_on_the_connect_page_once_paired(kept, monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QWidget

    from sprigcast.app.extension_window import ExtensionWindow
    from sprigcast.core.scene import Canvas, SceneCollection

    QApplication.instance() or QApplication([])
    main = QWidget()
    main.collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=[])
    kept.status = "connected"
    window = ExtensionWindow(main)
    window._show("link")
    window.ensure("link") if hasattr(window, "ensure") else None
    window._shown()
    assert window.phone_row.isVisibleTo(window) and not window.phone_switch.isChecked()  # off until turned on
    window.phone_switch.click()
    assert phone_viewers.sharing() and window.phone_switch.isChecked()
    window._shown()
    assert window.phone_switch.isChecked()
    window.close()
