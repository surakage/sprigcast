"""Phone chat (Tools → Phone Chat): chat lines out to apps, chat.recent, the /phone page and its window."""

import re

import pytest
from PySide6.QtCore import QObject, Signal
from test_control_api import FakeHost, _collection, _qt

from sprigcast.chat import ChatMessage, to_apps
from sprigcast.control import spec, web
from sprigcast.control.native import FEATURES, ApiError, NativeApi


class Hub(QObject):
    message = Signal(object)
    deleted = Signal(str, str)
    cleared = Signal(str, str)
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.reasons: set[str] = set()
        self.states = {"twitch": "live", "kick": "waiting"}
        self.readers = {"twitch": object()}

    def want(self, reason, on):
        (self.reasons.add if on else self.reasons.discard)(reason)


@pytest.fixture
def wired():
    _qt()
    to_apps.LINES.clear()
    hub, sent = Hub(), []
    apps = to_apps.ChatToApps(hub, lambda name, data: sent.append((name, data)))
    yield hub, apps, sent
    to_apps.LINES.clear()
    to_apps.STATES.clear()
    to_apps.MESSAGES.clear()
    to_apps.HUB = None


def _say(hub, text, user="leaf", platform="twitch", id="m1", user_id="u1"):
    hub.message.emit(ChatMessage(platform=platform, user=user, text=text, id=id, user_id=user_id, at=12.5,
                                 badges=("vip",), amount="100 bits", kind="Cheer"))


def test_nothing_is_read_or_sent_until_an_app_asks_but_lines_read_are_kept(wired):
    """A phone opened mid-stream starts with the chat so far (user 2026-12-09: "the chat does not show on phone"):
    lines the Chat panel read are kept for chat.recent, but no app is sent anything and nothing more is read."""
    hub, apps, sent = wired
    _say(hub, "hi")
    assert not sent and not hub.reasons and [k["text"] for k in to_apps.LINES] == ["hi"]
    apps.wanted(True)
    assert hub.reasons == {"apps"}
    _say(hub, "hi")
    assert sent == [("chat.received", {"platform": "twitch", "id": "m1", "user": "leaf", "userId": "u1",
                                       "text": "hi", "color": "", "badges": ["vip"], "action": False,
                                       "notice": False, "kind": "Cheer", "amountText": "100 bits", "time": 12.5,
                                       "first": False, "parts": [{"text": "hi"}], "room": "", "who": "viewer",
                                       "badgeInfo": [{"id": "vip", "title": "VIP", "url": ""}]})]
    apps.wanted(False)
    assert not hub.reasons and len(to_apps.LINES) == 2  # the last app left: reading stops, the lines stay
    _say(hub, "later")
    assert len(sent) == 1  # nobody to send to


def test_deletes_and_clears_follow_the_kept_lines(wired):
    hub, apps, sent = wired
    apps.wanted(True)
    _say(hub, "one", id="a", user_id="u1")
    _say(hub, "two", id="b", user_id="u2")
    _say(hub, "three", id="c", user_id="u1", platform="kick")
    hub.deleted.emit("twitch", "a")
    assert [k["id"] for k in to_apps.LINES] == ["b", "c"] and sent[-1] == ("chat.deleted", {"platform": "twitch", "id": "a"})
    hub.cleared.emit("kick", "u1")
    assert [k["id"] for k in to_apps.LINES] == ["b"] and sent[-1][0] == "chat.cleared"
    _say(hub, "four", id="d", user_id="u3")
    hub.cleared.emit("twitch", "")  # a whole chat cleared
    assert not to_apps.LINES
    assert to_apps.recent(1) == [] and to_apps.recent(0) == []


def test_chat_recent_answers_the_last_lines(wired):
    hub, apps, _ = wired
    apps.wanted(True)
    for n in range(60):
        _say(hub, f"line {n}", id=str(n))
    hub.changed.emit()
    api = NativeApi(FakeHost(_collection()))
    out = api.run("chat.recent", {"count": 3})
    assert [k["text"] for k in out["lines"]] == ["line 57", "line 58", "line 59"]
    assert out["reading"] == {"twitch": "live"}  # only chats being read
    assert len(api.run("chat.recent", {})["lines"]) == to_apps.KEEP
    with pytest.raises(ApiError):
        api.run("chat.recent", {"count": 99})


def test_chat_events_and_answer_are_in_the_spec():
    for name in ("chat.received", "chat.deleted", "chat.cleared"):
        assert spec.EVENTS[name]["group"] == "chat"
    assert "chat.recent" in spec.ANSWERS and "events.chat" in FEATURES


def test_parts_split_words_and_emote_pictures():
    message = ChatMessage(platform="twitch", user="leaf", text="hi Kappa there wide",
                          emotes=[(3, 7, "25"), (15, 18, "7tv:w")], images={"7tv:w": "https://x/w.webp"},
                          ratios={"7tv:w": 2.0}, badges=("first", "subscriber"))
    assert to_apps.parts(message) == [
        {"text": "hi "}, {"emote": "Kappa", "url": to_apps.EMOTE_URL.format(id="25"), "w": 28, "h": 28},
        {"text": " there "}, {"emote": "wide", "url": "https://x/w.webp", "w": 56, "h": 28}]
    out = to_apps.line(message)
    assert out["first"] is True and out["badges"] == ["first", "subscriber"]
    assert [b["title"] for b in out["badgeInfo"]] == ["First Time Chatter", "Subscriber"]
    kick = ChatMessage(platform="kick", user="a", text="ok emote", emotes=[(3, 7, "9"), (0, 99, "bad")])
    assert to_apps.parts(kick) == [{"text": "ok "}, {"text": "emote"}]  # no picture known; outside the words: text


def test_chat_status_says_how_each_chat_is_read(wired):
    hub, apps, sent = wired
    api = NativeApi(FakeHost(_collection()))
    assert api.run("chat.status", {})["places"] == [
        {"platform": "twitch", "state": "connected"}, {"platform": "youtube", "state": "off"},
        {"platform": "kick", "state": "off"}]
    apps.wanted(True)
    hub.readers["kick"] = object()
    hub.states["kick"] = "waiting: not live yet"
    hub.states["youtube"], hub.readers["youtube"] = "offline: Sign in again", object()
    hub.changed.emit()
    assert sent[-1] == ("chat.status", {"places": [
        {"platform": "twitch", "state": "connected"},
        {"platform": "youtube", "state": "failed", "why": "Sign in again"},
        {"platform": "kick", "state": "connecting", "why": "not live yet"}]})
    count = len(sent)
    hub.changed.emit()  # nothing changed: nothing sent
    assert len(sent) == count


def test_tiktok_is_there_only_while_tikfinity_is_linked(wired, monkeypatch):
    """User 2026-12-22: TikTok's chat shows on the phone when TikFinity is linked; writing there needs its own switch."""
    from sprigcast.chat import tikfinity, tikfinity_send

    hub, _, _ = wired
    assert [p["platform"] for p in to_apps.status()] == ["twitch", "youtube", "kick"]
    monkeypatch.setattr(tikfinity, "enabled", lambda: True)
    monkeypatch.setattr(tikfinity_send, "wanted", lambda: False)
    assert to_apps.status()[-1] == {"platform": "tiktok", "state": "connecting", "send": False}
    hub.readers["tiktok"], hub.states["tiktok"] = object(), "live"
    monkeypatch.setattr(tikfinity_send, "wanted", lambda: True)
    assert to_apps.status()[-1] == {"platform": "tiktok", "state": "connected", "send": True}


@pytest.fixture
def moderated(wired, monkeypatch):
    from sprigcast.chat import moderation
    from sprigcast.core import workers

    hub, _, _ = wired
    hub.names = lambda: {"twitch": "mychannel", "kick": "mychannel"}
    done = []
    hub._deleted = lambda p, i: done.append(("deleted", p, i))
    hub._cleared = lambda p, u: done.append(("cleared", p, u))
    calls = []
    monkeypatch.setattr(moderation, "act", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setattr(workers, "run", lambda job, name="": job())
    yield hub, calls, done


def test_chat_moderation_actions(moderated):
    hub, calls, done = moderated
    _say(hub, "rude", id="m1", user_id="u1")
    api = NativeApi(FakeHost(_collection()))
    assert api.run("chat.delete", {"platform": "twitch", "id": "m1"}) == {"queued": "delete"}
    assert calls[-1] == (("twitch", "mychannel", "delete"),
                         {"user_id": "u1", "message_id": "m1", "seconds": 0, "text": "rude"})
    assert api.run("chat.timeout", {"platform": "twitch", "userId": "u1", "seconds": 600}) == {"queued": "timeout"}
    assert calls[-1][1]["seconds"] == 600
    api.later_ok = True  # a connected app's own message: answered once the place said yes
    later = api.run("chat.ban", {"platform": "twitch", "userId": "u1"})
    later.job()
    from concurrent.futures import Future

    future = Future()
    future.set_result(None)
    assert later.then(future) == {"done": "ban"} and done[-1] == ("cleared", "twitch", "u1")


def test_a_ban_can_be_undone(moderated, monkeypatch):
    """Petal 01-01 (phone review, user "looks good"): "{name} Banned" gets Undo. chat.ban gives YouTube's ban id,
    chat.unban lifts it."""
    from concurrent.futures import Future

    from sprigcast.chat import moderation

    hub, calls, done = moderated
    lifted = []
    monkeypatch.setattr(moderation, "unban", lambda *a, **k: lifted.append((a, k)))
    api = NativeApi(FakeHost(_collection()))
    api.later_ok = True
    later = api.run("chat.ban", {"platform": "twitch", "userId": "u1"})
    future = Future()
    future.set_result("yt-ban-7")  # what act() gives back on YouTube
    assert later.then(future) == {"done": "ban", "banId": "yt-ban-7"}
    later = api.run("chat.unban", {"platform": "twitch", "userId": "u1"})
    later.job()
    assert lifted[-1] == (("twitch", "mychannel"), {"user_id": "u1", "ban_id": ""})
    future = Future()
    future.set_result(None)
    assert later.then(future) == {"undone": True}
    api.run("chat.unban", {"platform": "youtube", "userId": "y1", "banId": "yt-ban-7"}).job()
    assert lifted[-1][1]["ban_id"] == "yt-ban-7"
    future = Future()
    future.set_exception(moderation.ModerationError("YouTube didn't give that ban an id"))
    with pytest.raises(ApiError):
        api.run("chat.unban", {"platform": "youtube", "userId": "y1"}).then(future)
    assert "chat.unban" in __import__("sprigcast.control.native", fromlist=["FEATURES"]).FEATURES


def test_chat_moderation_says_why_not(moderated, monkeypatch):
    from concurrent.futures import Future

    from sprigcast.chat import moderation

    hub, calls, _ = moderated
    api = NativeApi(FakeHost(_collection()))
    _say(hub, "hey", id="k1", user_id="u5", platform="kick")
    hub.message.emit(ChatMessage(platform="twitch", user="me", text="hello", id="o1", user_id="u0",
                                 badges=("broadcaster",)))

    def reason(name, data):
        with pytest.raises(ApiError) as caught:
            api.run(name, data)
        return caught.value.code, caught.value.extra.get("reason")

    assert reason("chat.delete", {"platform": "kick", "id": "k1"}) == ("not_allowed", "platform")
    assert reason("chat.ban", {"platform": "twitch", "userId": "u0"}) == ("not_allowed", "owner")
    assert reason("chat.ban", {"platform": "youtube", "userId": "y1"}) == ("not_allowed", "not_reading")
    assert reason("chat.delete", {"platform": "twitch", "id": "gone"})[0] == "not_found"
    assert reason("chat.timeout", {"platform": "kick", "userId": "u5", "seconds": 0})[0] == "bad_request"
    assert reason("chat.ban", {"platform": "tiktok", "userId": "u5"})[0] == "bad_request"
    assert not calls
    api.later_ok = True
    later = api.run("chat.timeout", {"platform": "kick", "userId": "u5", "seconds": 60})
    future = Future()
    future.set_exception(moderation.NeedsAllow("kick", "Sign in to Kick again to allow this."))
    with pytest.raises(ApiError) as caught:
        later.then(future)
    assert caught.value.extra["reason"] == "sign_in_again"


def test_chat_pin_and_unpin(wired, monkeypatch):
    from sprigcast.control import native

    hub, _, _ = wired
    _say(hub, "pin me", id="p1")
    api = NativeApi(FakeHost(_collection()))
    events = []
    api.plugin_event = lambda name, data: events.append((name, data))
    with pytest.raises(ApiError) as caught:
        api.run("chat.pin", {"platform": "twitch", "id": "p1"})
    assert caught.value.code == "plugin_missing"
    pinned = []
    monkeypatch.setitem(native._PLUGIN_ACTIONS, "pin.set", native.Action(
        "pin.set", {}, "", lambda a, d: pinned.append(d), "test"))
    monkeypatch.setitem(native._PLUGIN_ACTIONS, "pin.clear", native.Action(
        "pin.clear", {}, "", lambda a, d: pinned.append("cleared"), "test"))
    assert api.run("chat.pin", {"platform": "twitch", "id": "p1"}) == {"platform": "twitch", "id": "p1",
                                                                       "until": None}
    assert pinned == [{"text": "pin me", "user": "leaf"}] and events[-1][0] == "chat.pinned"
    assert api.run("chat.unpin", {}) == {"platform": "twitch", "id": "p1"}
    assert pinned[-1] == "cleared" and events[-1] == ("chat.unpinned", {"platform": "twitch", "id": "p1"})
    out = api.run("chat.pin", {"platform": "twitch", "id": "p1", "seconds": 30})
    assert out["until"] > 0
    with pytest.raises(ApiError):
        api.run("chat.pin", {"platform": "twitch", "id": "p1", "seconds": 9999})
    native.NativeApi._pin_until.clear()


def test_chat_upgrade_is_in_the_spec():
    for name in ("chat.status", "chat.pinned", "chat.unpinned"):
        assert spec.EVENTS[name]["group"] == "chat"
    assert {"first", "parts", "badgeInfo"} <= set(spec.EVENTS["chat.received"]["fields"])
    for name in ("chat.parts", "chat.moderate", "chat.pin", "chat.status"):
        assert name in FEATURES


def _page(path, method="GET"):
    request = web.parse(f"{method} {path} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
    return web.phone_page(request)


def test_phone_page_files():
    assert web.is_phone_page("/phone") and web.is_phone_page("/phone/phone.js")
    assert not web.is_phone_page("/phonebook") and not web.is_phone_page("/api/phone")
    index = _page("/phone")
    head, body = index.split(b"\r\n\r\n", 1)
    assert head.startswith(b"HTTP/1.1 200") and b"text/html" in head and b"frame-ancestors 'none'" in head
    assert b"phone.js" in body
    for name, kind in (("phone.js", b"text/javascript"), ("phone.css", b"text/css"), ("mark.svg", b"image/svg+xml")):
        assert kind in _page(f"/phone/{name}").split(b"\r\n\r\n", 1)[0]
    assert _page("/phone/", "HEAD").endswith(b"\r\n\r\n")  # HEAD: no body
    font = _page("/phone/fonts/Nunito-Black.ttf")  # the app's own font, for phones without it
    assert font.startswith(b"HTTP/1.1 200") and b"font/ttf" in font.split(b"\r\n\r\n", 1)[0]


@pytest.mark.parametrize("path", ["/phone/../control/web.py", "/phone/%2e%2e/web.py", "/phone/nope.js",
                                  "/phone/sub/phone.js", "/phone/.hidden.js", "/phone/phone.py",
                                  "/phone/fonts/Nunito-OFL.txt", "/phone/fonts/../../control/web.py",
                                  "/phone/fonts/PressStart2P-Regular.ttf"])
def test_phone_page_refuses_everything_else(path):
    assert _page(path).startswith(b"HTTP/1.1 404")


def test_phone_page_is_read_only():
    assert _page("/phone", "POST").startswith(b"HTTP/1.1 405")


def test_window_address_and_when_it_offers_turn_on():
    from sprigcast.app.phone_chat_window import needs_turning_on, page_address

    assert page_address("192.168.1.4", 4455, "123456") == "http://192.168.1.4:4455/phone#pair=123456"
    assert page_address("192.168.1.4", 4456) == "http://192.168.1.4:4456/phone"
    on = {"enabled": True, "lan": True, "use_password": True}
    assert not needs_turning_on(on)
    for key in on:
        assert needs_turning_on({**on, key: False})


def test_window_shows_a_code_and_ends_it_on_close():
    _qt()
    from PySide6.QtWidgets import QWidget

    from sprigcast.app import phone_chat_window as pcw
    from sprigcast.control.pairing import Pairing

    class Server:
        listening, port = True, 4455
        pairing = Pairing([])

    parent = QWidget()
    parent.control = Server()
    saved = pcw.needs_turning_on
    pcw.needs_turning_on = lambda settings: False
    try:
        card = pcw.PhoneChatWindow(parent, lan_address=lambda: "192.168.1.4")
    finally:
        pcw.needs_turning_on = saved
    assert pcw.APP_STORE_URL in card.get_app.text() and "iPhone (App Store)" in card.get_app.text()
    code = Server.pairing.code
    assert len(code) == 6 and card.code.text() == f"{code[:3]} {code[3:]}"
    assert card.address.text() == "http://192.168.1.4:4455/phone" and not card.on_card.isHidden()
    # The QR code is worked out on a worker (1.3 s on the window's thread on an AMD E2 laptop), then drawn
    import time

    from PySide6.QtWidgets import QApplication

    end = time.time() + 5
    while (card.qr.pixmap() is None or card.qr.pixmap().isNull()) and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)
    assert not card.qr.pixmap().isNull()
    # A phone uses the code: the QR card gives way to Connected and the code ends
    Server.pairing.redeem(code, "Galaxy S25 Ultra")
    card._tick()
    assert card.on_card.isHidden() and not card.joined_card.isHidden()
    assert "Galaxy S25 Ultra is connected." in card.joined.text() and Server.pairing.code == ""
    card._add_another()  # a fresh code for the next phone
    assert not card.on_card.isHidden() and card.joined_card.isHidden() and len(Server.pairing.code) == 6
    # Your Phones lists the app and the browser page, not other paired apps; Remove signs one out
    assert card.phones() == []
    Server.pairing.redeem(Server.pairing.code, "SprigCast Companion")
    card._tick()
    assert "Companion App is connected." in card.joined.text()
    assert [d.name for d in card.phones()] == ["SprigCast Companion"]
    card._remove(card.phones()[0].id)
    assert card.phones() == [] and [d.name for d in Server.pairing.devices] == ["Galaxy S25 Ultra"]
    card.reject()
    assert Server.pairing.code == ""  # closing the window ends the code


def test_phone_camera_actions(tmp_path, monkeypatch):
    """phone.cameras lists Phone Camera leaves; phone.cameraKey gives a key the leaf's phone page accepts."""
    _qt()
    from sprigcast.app import phone_camera
    from sprigcast.app.phone_server import PhoneServer
    from sprigcast.core.scene import SourceConfig

    srv = PhoneServer(tmp_path)
    monkeypatch.setattr(phone_camera, "_server", srv)
    host = FakeHost(_collection())
    host.collection.sources.append(SourceConfig(id="phone-1", name="Phone Cam", kind="browser",
                                                settings={"phone": "abc123", "url": ""}))
    api = NativeApi(host)
    out = api.run("phone.cameras", {})
    from sprigcast.app.phone_server import stream_caps

    assert out == {"cameras": [{"source": "Phone Cam", "sourceId": "phone-1", "name": "Phone Cam", "kind": "camera", "url": "",
                                "code": "abc123", "fingerprint": "", "live": False, "state": "", "paired": False,
                                "streamCaps": stream_caps(), "battery": None, "onAir": False,
                                "away": {"on": False, "room": "", "state": "off"}}], "pcId": srv.pc_id(), "usb": False}
    assert re.fullmatch(r"[0-9a-f]{16}", out["pcId"])  # (no certificate before the page first runs: no fingerprint)
    got = api.run("phone.cameraKey", {"source": "Phone Cam"})
    assert got["key"] and got["url"] == "" and got["pcId"] == out["pcId"]  # no page running here: no address yet
    with srv.lock:
        assert srv.knows("abc123", got["key"]) and not srv.knows("abc123", "other")
    assert api.run("phone.cameras", {})["cameras"][0]["paired"]
    srv.forget("abc123")  # the leaf's Forget phones cuts it off
    with srv.lock:
        assert not srv.knows("abc123", got["key"])
    with pytest.raises(ApiError):
        api.run("phone.cameraKey", {"source": "Mic"})  # not a Phone Camera leaf


def test_a_phone_adds_its_own_leaf(tmp_path, monkeypatch):
    """phone.addLeaf: a garden with no Phone Camera leaf gets one in the bloom on air; hidden while recording."""
    _qt()
    from sprigcast.app import phone_camera
    from sprigcast.app.phone_server import PhoneServer

    monkeypatch.setattr(phone_camera, "_server", PhoneServer(tmp_path))
    host = FakeHost(_collection())
    col = host.collection
    api = NativeApi(host)
    got = api.run("phone.addLeaf", {})
    on_air = {s.name for s in col.scenes if s.id in col.active_scenes.values()}
    assert got["kind"] == "camera" and got["visible"] and got["bloom"] in on_air
    listed = api.run("phone.cameras", {})["cameras"]
    assert [c["sourceId"] for c in listed] == [got["sourceId"]] and listed[0]["bloom"] == got["bloom"]
    assert api.run("phone.cameraKey", {"source": got["sourceId"]})["key"]
    host.rec = {"seconds": 3.0, "path": "", "paused": False}
    second = api.run("phone.addLeaf", {"kind": "screen"})
    assert second["kind"] == "screen" and not second["visible"]
    items = [i for s in col.scenes for i in s.items if i.source == second["sourceId"]]
    assert items and not any(i.visible for i in items)
    third = api.run("phone.addLeaf", {})
    assert third["name"] != got["name"]  # two leaves never share a name
    with pytest.raises(ApiError):
        api.run("phone.addLeaf", {"kind": "toaster"})


def test_phone_tally_says_when_the_leaf_is_on_air(tmp_path, monkeypatch):
    """Briar's phone list (user "All" 2026-12-10): the phone shows On Air while its leaf shows in a bloom on air
    and SprigCast is live or recording; not while it only sits in a bloom off air or nothing is sent."""
    _qt()
    from sprigcast.app import phone_camera
    from sprigcast.app.phone_server import PhoneServer
    from sprigcast.core.scene import SceneItem, SourceConfig

    monkeypatch.setattr(phone_camera, "_server", PhoneServer(tmp_path))
    host = FakeHost(_collection())
    col = host.collection
    col.sources.append(SourceConfig(id="phone-1", name="Phone Cam", kind="browser", settings={"phone": "abc123"}))
    col.sources.append(SourceConfig(id="phone-2", name="Phone Two", kind="browser", settings={"phone": "def456"}))
    next(s for s in col.scenes if s.id == "p-frame").items.append(SceneItem(source="phone-1"))  # in a sprig on air
    next(s for s in col.scenes if s.id == "brb-h").items.append(SceneItem(source="phone-2"))  # off air
    api = NativeApi(host)
    assert phone_camera.on_air_codes(col, False) == set()
    assert [c["onAir"] for c in api.run("phone.cameras", {})["cameras"]] == [False, False]  # nothing sent
    host.rec = {"seconds": 3.0, "path": "", "paused": False}
    assert phone_camera.on_air_codes(col, True) == {"abc123"}
    assert [c["onAir"] for c in api.run("phone.cameras", {})["cameras"]] == [True, False]
    col.active_scenes["horizontal"] = "brb-h"
    assert phone_camera.on_air_codes(col, True) == {"abc123", "def456"}  # (the vertical Chatting still shows the sprig)
    # bloom (Briar's leaf cards): the bloom on air showing it, else the first holding it; none: left out
    names = {s.id: s.name for s in col.scenes}
    cards = api.run("phone.cameras", {})["cameras"]
    assert cards[1]["bloom"] == names["brb-h"]
    assert cards[0]["bloom"] in {names[i] for i in col.active_scenes.values()}  # its sprig shows in one on air
    col.sources.append(SourceConfig(id="phone-3", name="Phone Three", kind="browser", settings={"phone": "ghi789"}))
    assert "bloom" not in api.run("phone.cameras", {})["cameras"][2]
    assert phone_camera.blooms_of(col, []) == {}


def test_phone_thumb_and_stream_marker(tmp_path, monkeypatch):
    """phone.thumb: a small JPEG of the leaf, made off the window's thread; stream.marker says where it went."""
    _qt()
    from sprigcast.app import phone_camera
    from sprigcast.app.phone_server import PhoneServer
    from sprigcast.control.native import Later
    from sprigcast.core.scene import SourceConfig

    monkeypatch.setattr(phone_camera, "_server", PhoneServer(tmp_path))
    host = FakeHost(_collection())
    host.collection.sources.append(SourceConfig(id="phone-1", name="Phone Cam", kind="browser",
                                                settings={"phone": "abc123"}))
    asked = []

    def phone_thumb_later(source_id, max_side):
        asked.append((source_id, max_side))
        return Later(lambda: {"width": 90, "height": 160, "jpeg": "AAA"}, lambda future: future.result())

    host.phone_thumb_later = phone_thumb_later
    api = NativeApi(host)
    api.later_ok = True
    later = api.run("phone.thumb", {"code": "abc123"})
    from concurrent.futures import Future

    done = Future()
    done.set_result(later.job())
    assert later.then(done) == {"width": 90, "height": 160, "jpeg": "AAA"} and asked == [("phone-1", 160)]
    with pytest.raises(ApiError):
        api.run("phone.thumb", {"code": "nope"})
    with pytest.raises(ApiError):
        api.run("phone.thumb", {"code": "abc123", "maxSide": 4000})
    nothing = Later(lambda: None, lambda future: future.result())
    host.phone_thumb_later = lambda _s, _m: nothing
    later = api.run("phone.thumb", {"code": "abc123"})
    done = Future()
    done.set_result(None)
    with pytest.raises(ApiError):
        later.then(done)  # not drawing: said
    marks = []
    host.mark_moment = lambda label: marks.append(label) or (None, ["recording", "twitch"])
    assert api.run("stream.marker", {"label": "Clutch"}) == {"ok": True, "where": ["recording", "twitch"]}
    host.mark_moment = lambda label: ("Not recording.", [])
    with pytest.raises(ApiError, match="Not live on Twitch or recording"):
        api.run("stream.marker", {})
    assert marks == ["Clutch"]


def test_phone_screen_leaves_say_so(tmp_path, monkeypatch):
    _qt()
    from sprigcast.app import phone_camera
    from sprigcast.app.phone_server import PhoneServer
    from sprigcast.core.scene import SourceConfig

    monkeypatch.setattr(phone_camera, "_server", PhoneServer(tmp_path))
    host = FakeHost(_collection())
    host.collection.sources.append(SourceConfig(id="phone-2", name="Phone Screen", kind="browser",
                                                settings={"phone": "def456", "phone_kind": "screen", "url": ""}))
    assert NativeApi(host).run("phone.cameras", {})["cameras"][0]["kind"] == "screen"


def test_phone_cameras_with_none(tmp_path, monkeypatch):
    from sprigcast.app import phone_camera
    from sprigcast.app.phone_server import PhoneServer

    srv = PhoneServer(tmp_path)
    monkeypatch.setattr(phone_camera, "_server", srv)
    api = NativeApi(FakeHost(_collection()))
    assert api.run("phone.cameras", {}) == {"cameras": [], "pcId": srv.pc_id(), "usb": False}  # (the app keeps it for mDNS)


def test_phone_log_keeps_lines_per_device(tmp_path, monkeypatch):
    """phone.log: the companion app's lines in its own rolling file, cleaned again, in the logs folder."""
    from types import SimpleNamespace

    from sprigcast.app import phone_logs
    from sprigcast.control.pairing import Device

    monkeypatch.setenv("SPRIGCAST_LOG_DIR", str(tmp_path))
    api = NativeApi(FakeHost(_collection()))
    pairing = SimpleNamespace(devices=[Device(id="d1", name="Companion", key="k1", added="2026-12-09")])
    api.caller = SimpleNamespace(pairing=pairing, key="k1", name="Phone chat")
    out = api.run("phone.log", {"lines": ["12:00:01 camera started", "two\nlines", "x" * 5000], "all": True})
    assert out == {"saved": 3}
    text = (tmp_path / "phone-companion.log").read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines[0] == "12:00:01 camera started" and lines[1] == "two lines" and len(lines[2]) == phone_logs.MAX_CHARS
    with pytest.raises(ApiError):
        api.run("phone.log", {"lines": ["a"] * (phone_logs.MAX_LINES + 1)})
    with pytest.raises(ApiError):
        api.run("phone.log", {"lines": [1, 2]})
    api.caller = None  # a web link: no paired name
    api.run("phone.log", {"lines": ["from a link"]})
    assert (tmp_path / "phone-app.log").is_file()
    assert "phone.log" in FEATURES


def test_phone_log_rolls_over_and_goes_into_reports(tmp_path, monkeypatch):
    from datetime import datetime

    from sprigcast.app import phone_logs, tester_report

    monkeypatch.setattr(phone_logs, "MAX_BYTES", 100)
    phone_logs.save("Companion", ["a" * 80, "b" * 80], tmp_path)
    phone_logs.save("Companion", ["c"], tmp_path)  # past 100 bytes: the old file becomes .1
    assert (tmp_path / "phone-companion.log.1").is_file()
    assert (tmp_path / "phone-companion.log").read_text() == "c\n"
    picked = tester_report._log_files(tmp_path, datetime.now(), 3)  # noqa: DTZ005 (the reports' own local time)
    assert tmp_path / "phone-companion.log" in picked


def test_the_window_sends_chat_to_apps(tmp_path, monkeypatch):
    """The chat panel is built before the control server: wired then, there was no server, so the phone chat page
    never got a line (user 2026-12-09: "the chat does not show on phone"). Wired once both are there."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings

    _qt()
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("PhoneChatWireTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    w = MainWindow(_collection(), tmp_path / "scenes.json")
    try:
        assert w.control is not None and w.chat_to_apps is not None
        assert w.control.on_chat_wanted == w.chat_to_apps.wanted
        sent = []
        monkeypatch.setattr(w.chat_to_apps, "send", lambda name, data: sent.append(name))
        w.chat_to_apps.wanted(True)
        assert "apps" in w.chat_panel.hub.reasons
        w.chat_panel.hub.message.emit(ChatMessage(platform="twitch", user="leaf", text="hi", id="m9", user_id="u9"))
        assert [n for n in sent if n != "chat.status"] == ["chat.received"]  # (reading starts: status may change)
        w.chat_to_apps.wanted(False)
    finally:
        w.close()
        QSettings().clear()


def test_the_phone_says_how_its_battery_is(tmp_path, monkeypatch):
    """Phone-link item 14 (user "All" 2026-12-10): the companion app sends its battery; the leaf shows it."""
    _qt()
    from sprigcast.app import phone_camera
    from sprigcast.app.phone_server import PhoneServer
    from sprigcast.core.scene import SourceConfig

    srv = PhoneServer(tmp_path)
    monkeypatch.setattr(phone_camera, "_server", srv)
    host = FakeHost(_collection())
    host.collection.sources.append(SourceConfig(id="phone-1", name="Phone Cam", kind="browser",
                                                settings={"phone": "abc123", "url": ""}))
    api = NativeApi(host)
    assert api.run("phone.cameras", {})["cameras"][0]["battery"] is None and srv.battery_words("abc123") == ""
    assert api.run("phone.update", {"code": "abc123", "battery": {"pct": 54.4, "charging": True}}) == {}
    assert api.run("phone.cameras", {})["cameras"][0]["battery"] == {"pct": 54, "charging": True}
    assert srv.battery_words("abc123") == "Battery 54%, charging"
    api.run("phone.update", {"code": "abc123", "battery": {"pct": 9}})
    assert srv.battery_words("abc123") == "Battery 9%"
    for bad in ({"code": "nope"}, {"code": "abc123", "battery": {"pct": 140}},
                {"code": "abc123", "battery": {"pct": True}}):
        with pytest.raises(ApiError):
            api.run("phone.update", bad)
    assert "phone.update" in FEATURES and "phone.link" in FEATURES


def test_thumb_is_a_small_jpeg():
    import base64

    import numpy as np

    _qt()
    from sprigcast.app import screenshot

    class Engine:
        def grab_source(self, source_id, back):
            picture = np.zeros((1280, 720, 4), np.uint8)
            picture[..., 0] = picture[..., 3] = 255
            back(picture)

    shot = screenshot.thumb(Engine(), "phone-1", 160)
    assert (shot["width"], shot["height"]) == (90, 160)
    assert base64.b64decode(shot["jpeg"])[:2] == b"\xff\xd8"  # JPEG


def test_chat_status_names_each_channel_for_reading_away_from_home(wired):
    """User 2027-01-01: chat on mobile data while the PC is live. chat.status names the public channel on each place,
    so the phone can read it itself off home Wi-Fi; one chosen video isn't a channel, and TikTok has none."""
    hub, apps, sent = wired
    apps.wanted(True)
    hub.names = lambda: {"twitch": "suraruisuh", "kick": "slothbloom", "youtube": "v:abcdefghijk"}
    places = NativeApi(FakeHost(_collection())).run("chat.status", {})["places"]
    assert places[0]["channel"] == "suraruisuh" and places[2]["channel"] == "slothbloom"
    assert "channel" not in places[1]
    hub.names = lambda: {"youtube": "@slothbloom"}
    assert to_apps.state_of("youtube")["channel"] == "@slothbloom"
    hub.names = lambda: (_ for _ in ()).throw(RuntimeError("settings busy"))
    assert "channel" not in to_apps.state_of("twitch")


def test_off_says_when_no_channel_is_named_and_check_now_looks_again(wired):
    """User 2026-12-10: the phone showed only Twitch. A chat that's read but has no channel named says so, and
    a phone that went live itself can make waiting chats look again (chat.checkNow)."""
    hub, apps, sent = wired
    apps.wanted(True)
    hub.names = lambda: {"twitch": "me"}
    looked = []
    hub.check_now = lambda: looked.append(True)
    api = NativeApi(FakeHost(_collection()))
    places = api.run("chat.status", {})["places"]
    assert places[1] == {"platform": "youtube", "state": "off", "why": to_apps.NOT_NAMED}
    assert api.run("chat.checkNow", {}) == {"checking": ["twitch"]} and looked == [True]
    to_apps.HUB = None
    assert api.run("chat.checkNow", {}) == {"checking": []}
