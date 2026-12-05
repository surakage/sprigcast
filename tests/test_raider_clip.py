"""A raid while the Random clip player is on air plays one of the raider's clips in its frame, your own clips wait,
then go on (user 2026-12-05: SprigCast's clip player to replace StreamBridge's Raid Scout)."""

import time
import types

from sprigcast.chat.twitch import message_from_line
from sprigcast.store import clip_player


RAID = ("@badge-info=;badges=;color=#FF0000;display-name=LeafyFriend;emotes=;id=abc;login=leafyfriend;mod=0;"
        "msg-id=raid;msg-param-displayName=LeafyFriend;msg-param-login=leafyfriend;msg-param-viewerCount=12;"
        "room-id=1;system-msg=12\\sraiders\\sfrom\\sLeafyFriend\\shave\\sjoined!;tmi-sent-ts=1;user-id=4242 "
        ":tmi.twitch.tv USERNOTICE #me")


def test_a_raid_in_chat_names_the_raider():
    message = message_from_line(RAID)
    assert message.event == "raid" and clip_player.raid_from(message) == ("4242", "LeafyFriend")
    plain = message_from_line("@display-name=A;user-id=7;id=x :a!a@a PRIVMSG #me :hello")
    assert clip_player.raid_from(plain) is None


class Api:
    def __init__(self):
        player = types.SimpleNamespace(kind="clip_player", id="clips", name="Random clip player",
                                       settings={"raid_clips": True})
        self.col = types.SimpleNamespace(sources=[player], active_scenes={"h": "ending"})
        self.calls = []

    def layout_get(self, data):
        return {"shapes": {"h": {"items": [{"kind": "clip_player", "source": "clips",
                                            "box": {"x": 10, "y": 20, "width": 640, "height": 360}}]}}}

    def source_new(self, data):
        self.calls.append(("new", data["name"], data["settings"]["url"]))
        self.col.sources.append(types.SimpleNamespace(kind="browser", id="rc", name=data["name"], settings={}))
        return {"id": "rc"}

    def source_set(self, data):
        self.calls.append(("set", data["settings"]["url"]))

    def item_show(self, data):
        from sprigcast.control.native import ApiError

        raise ApiError("not_found", "not there yet")

    def item_add(self, data):
        self.calls.append(("add", data["bloom"]))

    def item_place(self, data):
        self.calls.append(("place", data["x"], data["y"], data["bounds_width"], data["bounds_height"]))

    def item_hide(self, data):
        self.calls.append(("hide", data["bloom"]))


def test_the_raiders_clip_plays_in_the_frame_and_your_clips_go_on_after(monkeypatch):
    api = Api()
    monkeypatch.setattr("sprigcast.plugin_hooks.on_air_sources", lambda col: {"clips"})
    monkeypatch.setattr(clip_player, "output_since", lambda what: 1.0 if what == "stream" else None)
    monkeypatch.setattr("sprigcast.output.clip_page.url", lambda cid: f"http://page/{cid}")
    monkeypatch.setattr("sprigcast.output.clip_page.stop", lambda: None)
    clip_player.hold(False)
    clip_player.show_raider_clip(api, {"id": "C1", "title": "Big jump", "seconds": 20}, "LeafyFriend")
    assert ("new", "Raider's clip", "http://page/C1") in api.calls and ("add", "ending") in api.calls
    assert ("place", 10, 20, 640, 360) in api.calls  # on the clip player's window
    assert clip_player.HOLD and clip_player.title_words(clip_player.NOW) == ("Big jump", "Raid from LeafyFriend")
    clip_player._raider["until"] = time.monotonic() - 1  # its time is up
    clip_player.look_now.__globals__["WATCH"] = types.SimpleNamespace(look=lambda api: None)
    clip_player.look_now(api)
    assert not clip_player.HOLD and ("hide", "ending") in api.calls and ("set", "about:blank") in api.calls


def test_no_clip_player_on_air_no_raid_clip(monkeypatch):
    api = Api()
    monkeypatch.setattr("sprigcast.plugin_hooks.on_air_sources", lambda col: set())
    started = []
    monkeypatch.setattr(clip_player.threading, "Thread", lambda **k: started.append(k) or types.SimpleNamespace(start=lambda: None))
    clip_player.heard(api, message_from_line(RAID))
    assert started == []
    api.col.sources[0].settings["raid_clips"] = False  # switched off
    monkeypatch.setattr("sprigcast.plugin_hooks.on_air_sources", lambda col: {"clips"})
    clip_player.heard(api, message_from_line(RAID))
    assert started == []
