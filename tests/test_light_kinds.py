"""The light brands in Tools > Lights, each against a small stand-in for the real light (no network beyond this
computer): LIFX, WiZ, Govee, Yeelight over UDP/TCP on 127.0.0.1, Hue and Nanoleaf through a swapped web call."""

from __future__ import annotations

import io
import json
import socket
import struct
import threading
import urllib.error

import pytest

from sprigcast.light_kinds import KINDS, base, govee, hue, lifx, nanoleaf, wiz, yeelight
from sprigcast.light_kinds.base import Light, NotReady, Pairable, State


def _udp_light(answer, port=0):
    """A light on 127.0.0.1: answer(data) -> bytes to send back (or None). Returns (port, what it heard)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    sock.settimeout(5)
    heard = []

    def run():
        try:
            while True:
                data, who = sock.recvfrom(9000)
                heard.append(data)
                reply = answer(data)
                if reply is not None:
                    back = (who[0], govee.ANSWER_PORT) if port == govee.PORT else who
                    sock.sendto(reply, back)
        except OSError:
            pass

    threading.Thread(target=run, daemon=True).start()
    return sock, sock.getsockname()[1], heard


def test_every_brand_has_what_the_window_needs():
    for module in KINDS.values():
        for name in ("KIND", "LABEL", "PORT", "WARM_K", "COOL_K", "SETUP", "find", "read", "write"):
            assert hasattr(module, name), (module.__name__, name)
        assert module.WARM_K < module.COOL_K
    assert hasattr(hue, "pair") and hasattr(nanoleaf, "pair")


def test_lifx_reads_and_sets_white():
    state = {"power": 0, "bright": 0x8000, "kelvin": 3500}

    def answer(data):
        kind, _mac, payload = lifx.parse(data)
        if kind == lifx.SET_POWER:
            state["power"] = struct.unpack("<H", payload[:2])[0]
            return None
        if kind == lifx.SET_COLOR:
            _r, _h, sat, state["bright"], state["kelvin"], _d = struct.unpack("<BHHHHI", payload)
            assert sat == 0  # white
        body = struct.pack("<HHHHhH", 0, 0, state["bright"], state["kelvin"], 0, state["power"])
        body += b"Desk Lamp".ljust(32, b"\x00") + b"\x00" * 8
        return lifx.packet(lifx.LIGHT_STATE, body, b"\xd0\x73\xd5\x01\x02\x03\x00\x00")

    sock, port, _heard = _udp_light(answer)
    try:
        light = Light("lifx:d073d5010203", "LIFX", "127.0.0.1", port, "lifx", 2500, 9000, {"mac": "d073d5010203"})
        assert lifx.read(light) == State(False, 50, 3500)
        assert lifx.write(light, State(True, 80, 5000)) == State(True, 80, 5000)
        assert state["power"] == 65535
    finally:
        sock.close()


def test_lifx_header():
    p = lifx.packet(lifx.GET_SERVICE, tagged=True)
    assert len(p) == 36 and struct.unpack("<H", p[:2])[0] == 36
    assert struct.unpack("<H", p[2:4])[0] == 0x3400  # protocol 1024, addressable, tagged
    assert lifx.parse(p)[0] == lifx.GET_SERVICE
    assert lifx.parse(b"short") is None


def test_wiz_reads_and_sets():
    state = {"state": False, "dimming": 40, "temp": 3000}

    def answer(data):
        msg = json.loads(data)
        if msg["method"] == "setPilot":
            state.update(msg["params"])
            return json.dumps({"method": "setPilot", "result": {"success": True}}).encode()
        return json.dumps({"method": "getPilot", "result": {"mac": "a8bb50aabbcc", **state}}).encode()

    sock, port, _heard = _udp_light(answer)
    try:
        light = Light("wiz:a8bb50aabbcc", "WiZ", "127.0.0.1", port, "wiz", 2200, 6500)
        assert wiz.read(light) == State(False, 40, 3000)
        assert wiz.write(light, State(True, 5, 9000)) == State(True, 10, 6500)  # kept in what it can do
    finally:
        sock.close()


def test_govee_status_and_commands():
    state = {"onOff": 0, "brightness": 30, "colorTemInKelvin": 4000}
    try:
        sock, _port, heard = _udp_light(lambda d: (
            json.dumps({"msg": {"cmd": "devStatus", "data": state}}).encode()
            if json.loads(d)["msg"]["cmd"] == "devStatus" else None), govee.PORT)
    except OSError:
        pytest.skip("port 4003 is in use here")
    try:
        light = Light("govee:AA:BB", "Govee", "127.0.0.1", govee.PORT, "govee", 2000, 9000)
        assert govee.read(light) == State(False, 30, 4000)
        govee.write(light, State(True, 70, 5000))
        import time

        time.sleep(0.2)
        cmds = [json.loads(d)["msg"] for d in heard]
        assert {"cmd": "turn", "data": {"value": 1}} in cmds
        assert {"cmd": "brightness", "data": {"value": 70}} in cmds
        assert any(c["cmd"] == "colorwc" and c["data"]["colorTemInKelvin"] == 5000 for c in cmds)
    finally:
        sock.close()


def test_yeelight_over_tcp():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(4)
    port = server.getsockname()[1]
    state = {"power": "off", "bright": "25", "ct": "2700"}
    said = []

    def run():
        try:
            while True:
                conn, _ = server.accept()
                with conn:
                    msg = json.loads(conn.recv(4096).split(b"\r\n")[0])
                    said.append(msg["method"])
                    if msg["method"] == "set_power":
                        state["power"] = msg["params"][0]
                    elif msg["method"] == "set_bright":
                        state["bright"] = str(msg["params"][0])
                    elif msg["method"] == "set_ct_abx":
                        state["ct"] = str(msg["params"][0])
                    result = [state["power"], state["bright"], state["ct"]] if msg["method"] == "get_prop" else ["ok"]
                    conn.sendall(json.dumps({"id": 1, "result": result}).encode() + b"\r\n")
        except OSError:
            pass

    threading.Thread(target=run, daemon=True).start()
    try:
        light = Light("yeelight:0x1", "Yeelight", "127.0.0.1", port, "yeelight", 1700, 6500)
        assert yeelight.read(light) == State(False, 25, 2700)
        assert yeelight.write(light, State(True, 60, 4000)) == State(True, 60, 4000)
        assert said[-4:] == ["set_power", "set_bright", "set_ct_abx", "get_prop"]
    finally:
        server.close()


def test_yeelight_search_answer():
    raw = (b"HTTP/1.1 200 OK\r\nLocation: yeelight://192.168.1.50:55443\r\nid: 0x000000000015243f\r\n"
           b"model: color\r\nname: Desk\r\n")
    head = yeelight.headers(raw)
    assert head["location"] == "yeelight://192.168.1.50:55443" and head["name"] == "Desk"


class FakeWeb:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, request, timeout=None):
        body = json.loads(request.data) if request.data else None
        self.calls.append((request.get_method(), request.full_url, body))
        for (method, end), reply in self.routes.items():
            if request.get_method() == method and request.full_url.endswith(end):
                if isinstance(reply, Exception):
                    raise reply
                return io.BytesIO(json.dumps(reply(body) if callable(reply) else reply).encode()
                                  if reply is not None else b"")
        raise urllib.error.URLError("no route")


@pytest.fixture
def keys(monkeypatch):
    from sprigcast.control import secret_store

    monkeypatch.setattr(secret_store, "protect", lambda v: "p:" + v)
    monkeypatch.setattr(secret_store, "unprotect", lambda v: v.removeprefix("p:"))


def test_hue_needs_the_button_then_brings_its_lights(monkeypatch, keys):
    pressed = [False]
    web = FakeWeb({
        ("POST", "/api"): lambda b: ([{"success": {"username": "KEY"}}] if pressed[0]
                                     else [{"error": {"type": 101, "description": "link button not pressed"}}]),
        ("GET", "/api/KEY/config"): {"bridgeid": "ECB5FAFFFE0A1B2C"},
        ("GET", "/api/KEY/lights"): {"1": {"name": "Desk", "uniqueid": "00:17:88:01", "state": {"on": True, "bri": 254,
                                                                                               "ct": 366}},
                                     "2": {"name": "Plug", "state": {"on": False}}},
        ("GET", "/api/KEY/lights/1"): {"state": {"on": True, "bri": 127, "ct": 250}},
        ("PUT", "/api/KEY/lights/1/state"): [{"success": {}}],
    })
    monkeypatch.setattr(base, "http_open", web)
    bridge = Pairable("hue", "Hue Bridge", "192.168.1.20", 80, hue.HOW)
    with pytest.raises(NotReady):
        hue.pair(bridge)
    pressed[0] = True
    lights = hue.pair(bridge)
    assert [x.name for x in lights] == ["Desk"]  # the plug doesn't dim: left out
    desk = lights[0]
    assert desk.id == "hue:ECB5FAFFFE0A1B2C:00:17:88:01" and desk.extra["key"] == "p:KEY"
    assert hue.read(desk) == State(True, 50, 4000)
    hue.write(desk, State(True, 100, 2700))
    assert web.calls[-1][2] == {"on": True, "bri": 254, "ct": 370}
    hue.write(desk, State(False, 100, 2700))
    assert web.calls[-1][2] == {"on": False}


def test_nanoleaf_needs_the_hold_then_pairs(monkeypatch, keys):
    held = [False]

    def new(_body):
        if not held[0]:
            raise urllib.error.HTTPError("u", 403, "Forbidden", {}, None)
        return {"auth_token": "TOK"}

    routes = {("GET", "/api/v1/TOK/"): {"name": "Shapes 1A2B", "serialNo": "S19", "state": {
        "on": {"value": True}, "brightness": {"value": 60}, "ct": {"value": 4000, "min": 1200, "max": 6500}}},
        ("GET", "/api/v1/TOK/state"): {"on": {"value": False}, "brightness": {"value": 20}, "ct": {"value": 3000}},
        ("PUT", "/api/v1/TOK/state"): None}
    web = FakeWeb(routes)
    real = web.__call__

    def call(request, timeout=None):
        if request.full_url.endswith("/api/v1/new"):
            web.calls.append(("POST", request.full_url, None))
            return io.BytesIO(json.dumps(new(None)).encode())
        return real(request, timeout)

    monkeypatch.setattr(base, "http_open", call)
    panel = Pairable("nanoleaf", "Shapes 1A2B", "192.168.1.30", 16021, nanoleaf.HOW)
    with pytest.raises(NotReady):
        nanoleaf.pair(panel)
    held[0] = True
    (shapes,) = nanoleaf.pair(panel)
    assert shapes.id == "nanoleaf:S19" and (shapes.warm_k, shapes.cool_k) == (1200, 6500)
    assert nanoleaf.read(shapes) == State(False, 20, 3000)
    nanoleaf.write(shapes, State(True, 75, 5000))
    assert web.calls[-1][2] == {"on": {"value": True}, "brightness": {"value": 75}, "ct": {"value": 5000}}


def test_find_asks_every_brand_and_one_failing_stops_none(monkeypatch, tmp_path):
    from sprigcast import key_lights as kl

    monkeypatch.setattr(kl.community, "data_file", lambda name: tmp_path / name)
    monkeypatch.setattr(kl, "_STORE", None)
    for key, module in KINDS.items():
        if key == "wiz":
            monkeypatch.setattr(module, "find", lambda s: (_ for _ in ()).throw(OSError("boom")))
        elif key == "hue":
            monkeypatch.setattr(module, "find", lambda s: ([], [Pairable("hue", "Hue Bridge", "10.0.0.2", 80, "x")]))
        elif key == "lifx":
            monkeypatch.setattr(module, "find", lambda s: ([Light("lifx:1", "Lamp", "10.0.0.3", 56700, "lifx")], []))
        else:
            monkeypatch.setattr(module, "find", lambda s: ([], []))
    lights, pairables = kl.find(0.1)
    assert [x.name for x in lights] == ["Lamp"] and [p.name for p in pairables] == ["Hue Bridge"]


def test_color_words():
    from sprigcast.light_kinds import colors

    assert colors.words("Hot Pink") == ("color", "#ff69b4")
    assert colors.words("#0f0") == ("color", "#00ff00")
    assert colors.words("warm") == ("kelvin", 2900)
    assert colors.words("4000K") == ("kelvin", 4000)
    assert colors.words("#202020") == ("kelvin", 4800)  # a grey is white light
    assert colors.words("#400000") == ("color", "#ff0000")  # shown at full strength: no one makes it dark
    for refused in ("black", "#000000", "", "banana", "99999k", "<script>"):
        assert colors.words(refused) is None, refused
    kind, value = colors.words("random")
    assert kind == "color" and value.startswith("#") and len(value) == 7


def test_color_helpers_round_trip():
    assert base.hex_hs("#ff0000") == (0, 100)
    assert base.hs_hex(240, 100) == "#0000ff"
    assert base.full_rgb("#800080") == (255, 0, 255)


def test_lifx_sets_a_color():
    state = {"power": 65535, "hue": 0, "sat": 0, "bright": 0x8000, "kelvin": 3500}

    def answer(data):
        kind, _mac, payload = lifx.parse(data)
        if kind == lifx.SET_POWER:
            return None
        if kind == lifx.SET_COLOR:
            _r, state["hue"], state["sat"], state["bright"], state["kelvin"], _d = struct.unpack("<BHHHHI", payload)
        body = struct.pack("<HHHHhH", state["hue"], state["sat"], state["bright"], state["kelvin"], 0, state["power"])
        body += b"Strip".ljust(32, b"\x00") + b"\x00" * 8
        return lifx.packet(lifx.LIGHT_STATE, body, b"\xd0\x73\xd5\x01\x02\x03\x00\x00")

    sock, port, _heard = _udp_light(answer)
    try:
        light = Light("lifx:d073d5010203", "LIFX", "127.0.0.1", port, "lifx", 2500, 9000, {"mac": "d073d5010203"})
        got = lifx.write(light, State(True, 50, 4000, "#0000ff"))
        assert got.color == "#0000ff" and state["sat"] == 65535
    finally:
        sock.close()


def test_wiz_color_and_back_to_white():
    state = {"state": True, "dimming": 40, "temp": 3000}

    def answer(data):
        msg = json.loads(data)
        if msg["method"] == "setPilot":
            state.clear()
            state.update(msg["params"])
            return json.dumps({"method": "setPilot", "result": {"success": True}}).encode()
        return json.dumps({"method": "getPilot", "result": {"mac": "a8bb50aabbcc", **state}}).encode()

    sock, port, _heard = _udp_light(answer)
    try:
        light = Light("wiz:a8bb50aabbcc", "WiZ", "127.0.0.1", port, "wiz", 2200, 6500)
        assert wiz.write(light, State(True, 50, 3000, "#ff0000")).color == "#ff0000"
        assert (state["r"], state["g"], state["b"]) == (255, 0, 0) and "temp" not in state
        assert wiz.write(light, State(True, 50, 3000)).color == ""
    finally:
        sock.close()


def test_hue_nanoleaf_and_elgato_strip_bodies(monkeypatch, keys):
    from sprigcast.light_kinds import can_color, elgato

    web = FakeWeb({("PUT", "/lights/1/state"): {}, ("PUT", "/state"): {}})
    monkeypatch.setattr(base, "http_open", web)
    color_bulb = Light("hue:b:1", "Lamp", "127.0.0.1", 80, "hue", 2000, 6500, {"key": "p:k", "number": "1",
                                                                                "color": True})
    white_bulb = Light("hue:b:2", "Hall", "127.0.0.1", 80, "hue", 2000, 6500, {"key": "p:k", "number": "2",
                                                                               "color": False})
    assert can_color(color_bulb) and not can_color(white_bulb)
    hue.write(color_bulb, State(True, 50, 4000, "#00ff00"))
    assert web.calls[-1][2]["hue"] == 21845 and web.calls[-1][2]["sat"] == 254
    panel = Light("nanoleaf:1", "Panels", "127.0.0.1", 16021, "nanoleaf", 1200, 6500, {"key": "p:k"})
    nanoleaf.write(panel, State(True, 50, 4000, "#0000ff"))
    assert web.calls[-1][2]["hue"] == {"value": 240} and "ct" not in web.calls[-1][2]
    assert elgato.body(State(True, 50, 4000, "#ff0000"))["lights"][0] == {"on": 1, "brightness": 50, "hue": 0,
                                                                         "saturation": 100}
    assert not can_color(Light("elgato:x", "Key Light", "h"))  # a Key Light is white only


def test_mdns_question_asks_for_both_kinds_of_answer():
    import struct

    q = base.mdns_query("_elg._tcp.local")
    assert struct.unpack("!HHHHHH", q[:12])[2] == 2  # straight back (QU) and to the whole group (QM)
    assert q.count(b"\x00\x0c\x80\x01") == 1 and q.count(b"\x00\x0c\x00\x01") == 1


def test_this_computers_addresses_leave_out_loopback():
    for ip in base.local_ipv4s():
        assert not ip.startswith(("127.", "169.254."))


def test_elgato_find_falls_back_to_the_lights_port(monkeypatch):
    """(user 2026-12-21) Find Lights heard nothing while typing the address worked: mDNS blocked on the network."""
    from sprigcast.light_kinds import elgato

    monkeypatch.setattr(base, "mdns_browse", lambda *a, **k: [])
    monkeypatch.setattr(base, "port_sweep", lambda port, seconds=3.0, adapters=None: ["10.0.0.7", "10.0.0.8"])
    monkeypatch.setattr(elgato, "info", lambda host, port=9123: base.Light(f"elgato:{host}", "Key Light", host, port))
    found, pair = elgato.find(0.1)
    assert [x.host for x in found] == ["10.0.0.7", "10.0.0.8"] and pair == []


def test_port_sweep_finds_an_open_port_on_this_network():
    import socket

    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(4)
    try:
        port = server.getsockname()[1]
        assert "127.0.0.1" in base.port_sweep(port, 1.0, adapters=["127.0.0.250"])
    finally:
        server.close()


def test_the_lights_window_is_gone_once_closed(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    from sprigcast.app import lights_window
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")], active_scenes={"horizontal": "b"})
    w = MainWindow(col, tmp_path / "s.json", tmp_path / "plugins")
    try:
        first = lights_window.open_lights(w)
        first.done(0)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert w._lights_window is None  # (Hemlock) nothing hidden left behind
        again = lights_window.open_lights(w)
        assert again.isVisible() and lights_window.open_lights(w) is again
        again.done(0)
    finally:
        w.close()
