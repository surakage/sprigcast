"""Phones keep finding this PC: the home address (VPNs, a router's new one), the advert, phones that left without a
word, and Camera From Anywhere's switch on the phone's own row (user 2026-12-22, "better connection")."""

import time
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QWidget
from test_control_api import _collection, _qt

from sprigcast.app import phone_away, phone_server
from sprigcast.app import phone_chat_window as pcw
from sprigcast.app import phone_mdns as mdns
from sprigcast.app.phone_server import pick_address, through_vpn
from sprigcast.control.pairing import Pairing
from sprigcast.core.scene import SourceConfig

HOME = {"Wi-Fi": [("192.168.1.20", "255.255.255.0")]}


def test_the_address_is_the_home_one_even_with_a_vpn_on():
    assert pick_address("192.168.1.20", HOME) == "192.168.1.20"
    vpn = {"NordLynx": [("10.5.0.2", "255.255.0.0")], **HOME}
    assert pick_address("10.5.0.2", vpn) == "192.168.1.20" and through_vpn("10.5.0.2", vpn)
    unnamed = {"Work": [("10.8.0.3", "255.255.255.255")], **HOME}  # a tunnel by its mask
    assert pick_address("10.8.0.3", unnamed) == "192.168.1.20"
    assert pick_address("10.5.0.2", {"NordLynx": vpn["NordLynx"]}) == "10.5.0.2"  # nothing better: as before
    assert not through_vpn("192.168.1.20", vpn)


def test_virtual_adapters_are_never_picked_and_no_internet_is_fine():
    machine = {"vEthernet (Default Switch)": [("172.20.0.1", "255.255.240.0")],
               "VirtualBox Host-Only Network": [("192.168.56.1", "255.255.255.0")],
               "Loopback Pseudo-Interface 1": [("127.0.0.1", "255.0.0.0")],
               "Ethernet": [("169.254.3.4", "255.255.0.0")]}
    assert pick_address(None, machine) is None
    assert pick_address(None, {**machine, **HOME}) == "192.168.1.20"  # a home network without internet
    hyper_v = {"NordLynx": [("10.5.0.2", "255.255.0.0")], "Lab": [("10.9.9.1", "255.255.255.0")],
               "vEthernet (WSL (Hyper-V firewall))": [("172.30.0.1", "255.255.240.0")],
               "vEthernet (External)": [("192.168.1.20", "255.255.255.0")]}
    assert pick_address("10.5.0.2", hyper_v) == "192.168.1.20"  # an external switch is the home adapter itself
    assert pick_address("8.8.4.4", {}) is None  # a public address: not a home network
    assert pick_address("192.168.1.20", {}) == "192.168.1.20"  # the adapters couldn't be listed


def test_the_qr_code_follows_a_new_home_address(tmp_path, monkeypatch):
    now = {"address": None}
    monkeypatch.setattr(phone_server, "lan_address", lambda: now["address"])
    monkeypatch.setattr(phone_server, "ADDRESS_S", 0.0)
    srv = phone_server.PhoneServer(tmp_path)
    try:
        srv.use(["code1"])
        assert srv.phone_url("code1") == ""  # opened before the Wi-Fi was up
        now["address"] = "192.168.1.20"
        assert srv.phone_url("code1") == f"https://192.168.1.20:{srv.phone_port}/phone/code1"
        now["address"] = "192.168.1.77"  # the router gave another: looked up on a worker (Mike SC-QEEB52)
        for _ in range(250):
            if "//192.168.1.77:" in srv.phone_url("code1"):
                break
            time.sleep(0.02)
        assert "//192.168.1.77:" in srv.phone_url("code1")
    finally:
        srv.stop()


def test_the_advert_joins_again_and_a_refused_port_is_said_once(monkeypatch):
    calls = []

    class Fake(mdns.Advert):
        ok = False

        def start(self):
            calls.append("start")
            return self.ok

        def rejoin(self):
            calls.append("rejoin")

        def stop(self):
            calls.append("stop")

    from sprigcast.app import phone_camera

    monkeypatch.delenv("SPRIGCAST_NO_MDNS", raising=False)
    monkeypatch.setattr(mdns, "Advert", Fake)
    monkeypatch.setattr(mdns, "_advert", None)
    monkeypatch.setattr(mdns, "_refused", None)
    monkeypatch.setattr(phone_server, "lan_address", lambda: "192.168.1.20")
    monkeypatch.setattr(phone_camera, "server", lambda: SimpleNamespace(phone_port=0, pc_id=lambda: "ab",
                                                                         fingerprint=lambda: ""))
    mdns.sync(True, 4455)
    mdns.sync(True, 4455)
    assert calls == ["start"]
    Fake.ok = True
    monkeypatch.setattr(phone_server, "lan_address", lambda: "192.168.1.77")
    mdns.sync(True, 4455)
    mdns.sync(True, 4455)
    assert calls == ["start", "start", "rejoin"]
    mdns.sync(False, 0)
    assert calls[-1] == "stop"


def test_the_group_is_joined_again_after_a_sleep_not_at_every_look(monkeypatch):
    now, joined = [1000.0], []
    monkeypatch.setattr(mdns.time, "time", lambda: now[0])
    advert = mdns.Advert("ab", 4455, "192.168.1.20", dict)
    advert._sock = SimpleNamespace(setsockopt=lambda *a: joined.append(now[0]))
    for _ in range(4):
        now[0] += 30
        advert.rejoin()
    assert not joined
    now[0] += 3600  # the computer slept
    advert.rejoin()
    assert joined == [now[0]] * 2  # left and joined


def test_a_phone_that_left_without_a_word_is_let_go(monkeypatch):
    _qt()
    from sprigcast.app import control_server as cs

    class Socket:
        def __init__(self, home=True):
            self.pings, self.gone = 0, False
            self.peerAddress = lambda: SimpleNamespace(isLoopback=lambda: not home, toString=lambda: "")

        def ping(self):
            self.pings += 1

        def abort(self):
            self.gone = True

    phone, deck = Socket(), Socket(home=False)
    server = SimpleNamespace(password="x", sessions={phone: None, deck: None}, _unheard={},
                             _advertise=lambda on: None, _who=lambda s: "the phone",
                             # the home address comes back on a worker: without this its callback raised later,
                             # inside another test's log (test_phone_server on CI, PR 3241)
                             _home_found=SimpleNamespace(emit=lambda address: None))
    for _ in range(cs.PINGS_MISSED):
        cs.ControlServer._look_home(server)
    assert phone.pings == cs.PINGS_MISSED and not phone.gone
    server._unheard.pop(phone)  # it answered (pong): starts over
    for _ in range(cs.PINGS_MISSED):
        cs.ControlServer._look_home(server)
    assert not phone.gone
    cs.ControlServer._look_home(server)
    assert phone.gone and not deck.pings and not deck.gone  # apps on this PC aren't asked


def test_a_paired_phone_remembers_its_leaf():
    saved = []
    pairing = Pairing([], on_change=lambda: saved.append(1))
    device = pairing.redeem(pairing.start(), "SprigCast Companion")
    saved.clear()
    pairing.feed(device.key, "abc123")
    pairing.feed(device.key, "abc123")  # each phone.update says it: saved once
    pairing.feed("", "zzz")
    assert saved == [1] and Pairing.devices_from_json(pairing.to_json())[0].feeds == "abc123"


def _window(monkeypatch, leaves, pairing, sessions=()):
    _qt()
    col = _collection()
    for code, name, kind in leaves:
        col.sources.append(SourceConfig(id=code, name=name, kind="browser",
                                        settings={"phone": code, "url": "", "phone_kind": kind}))
    parent = QWidget()
    parent.collection = col
    parent.control = SimpleNamespace(listening=True, port=4455, pairing=pairing, sessions=list(sessions))
    monkeypatch.setattr(pcw, "needs_turning_on", lambda settings: False)
    monkeypatch.setattr(phone_server, "vpn_on", lambda: False)
    card = pcw.PhoneChatWindow(parent, lan_address=lambda: "192.168.1.4")
    card.parent_kept = parent
    return card


def _switches(card):
    from sprigcast.app.live_stage import LabeledSwitch

    return [s for i in range(card.phones_box.count())
            for s in card.phones_box.itemAt(i).widget().findChildren(LabeledSwitch)]


def _words(card):
    from PySide6.QtWidgets import QLabel

    return " | ".join(s.text() for i in range(card.phones_box.count())
                      for s in card.phones_box.itemAt(i).widget().findChildren(QLabel))


def test_camera_from_anywhere_switches_on_from_the_phones_row(monkeypatch, tmp_path):
    from test_phone_away import _away

    away, _ = _away()
    monkeypatch.setattr(phone_away, "_away", away)
    pairing = Pairing([])
    phone = pairing.redeem(pairing.start(), "SprigCast Companion")
    pairing.redeem(pairing.start(), "Phone chat")  # the browser page has no camera: no switch
    card = _window(monkeypatch, [("abc123", "Phone Camera", "camera"), ("scr456", "Phone Screen", "screen")], pairing,
                   [SimpleNamespace(key=phone.key)])
    try:
        (switch,) = _switches(card)
        assert switch.isEnabled() and not switch.isChecked() and "Phone Camera" in _words(card)
        switch.click()
        QApplication.processEvents()
        assert away.state("abc123")["on"]
        (switch,) = _switches(card)
        assert switch.isChecked()
        import os

        if os.environ.get("SPRIGCAST_SHOTS"):
            card.show()
            QApplication.processEvents()
            card.grab().save(os.path.join(os.environ["SPRIGCAST_SHOTS"], "phone-companion-away.png"))
        card.window_.control.sessions.clear()  # the phone left: the row says so by itself
        card._look()
        assert "Connected" not in _words(card).split(" | ")
        away.turn_off("abc123")
        card._look()
        (switch,) = _switches(card)
        assert not switch.isChecked()
        switch.click()  # with the phone away: it needs to come home once for its key
        QApplication.processEvents()
        assert "home Wi-Fi once" in _words(card)
    finally:
        card.done(0)
        away.close()


def test_a_linked_phone_comes_first_and_the_code_only_when_asked(monkeypatch):
    pairing = Pairing([])
    pairing.redeem(pairing.start(), "SprigCast Companion")
    card = _window(monkeypatch, [], pairing)
    try:
        assert card.on_card.isHidden() and not card.add_phone.isHidden() and not pairing.code
        assert card.body.indexOf(card.phones_card) < card.body.indexOf(card.on_card)
        card.add_phone.click()
        assert not card.on_card.isHidden() and card.add_phone.isHidden() and len(pairing.code) == 6
    finally:
        card.done(0)


def test_two_leaves_wait_until_the_phone_says_which(monkeypatch):
    monkeypatch.setattr(phone_away, "_away", None)
    pairing = Pairing([])
    phone = pairing.redeem(pairing.start(), "SprigCast Companion")
    card = _window(monkeypatch, [("abc123", "Desk", "camera"), ("def456", "Door", "camera")], pairing)
    try:
        assert not _switches(card)[0].isEnabled()
        pairing.feed(phone.key, "def456")
        card._look()
        assert _switches(card)[0].isEnabled() and "Door" in _words(card)
    finally:
        card.done(0)


def test_no_phone_camera_leaf_no_switch(monkeypatch):
    pairing = Pairing([])
    pairing.redeem(pairing.start(), "SprigCast Companion")
    card = _window(monkeypatch, [], pairing)
    try:
        assert not _switches(card)
    finally:
        card.done(0)


def test_one_look_at_the_adapters_answers_for_a_few_seconds(monkeypatch):
    """(Dew, PC build 14) opening Phone & Guests walked Windows' adapters three times on the window's thread
    (371-499 ms): the address, the code and the VPN note now share one look."""
    from sprigcast.app import phone_server

    looks = []
    monkeypatch.setattr(phone_server, "_adapters", lambda: looks.append(1) or {"Wi-Fi": [("192.168.1.4", "255.255.255.0")]})
    monkeypatch.setattr(phone_server, "_route", lambda: "192.168.1.4")
    monkeypatch.setattr(phone_server, "_last_network", None)
    assert phone_server.lan_address() == "192.168.1.4" and not phone_server.vpn_on()
    phone_server.lan_address()
    assert len(looks) == 1
    monkeypatch.setattr(phone_server, "NETWORK_FOR_S", 0.0)  # a new home network shows on the next look
    phone_server.lan_address()
    assert len(looks) == 2


def test_a_phone_linked_from_anywhere_is_kept_past_many_looks(monkeypatch):
    """Dew 01-01 run C: every link from anywhere was let go ~100 s in (its Peer's pong reached nobody), and a
    hand-off then ended the stream unheard. The Peer answers its own pings; the room checks the phone."""
    _qt()
    from sprigcast.app import anywhere_link, control_server as cs

    link = SimpleNamespace(send_text=lambda text: None, peer_closed=lambda peer: None)
    peer = anywhere_link.Peer(link)
    monkeypatch.setattr(anywhere_link, "make_session", lambda *a: SimpleNamespace(hello=lambda: "{}"))
    server = SimpleNamespace(password="x", sessions={}, _unheard={}, _labels={}, ready=False, native=None,
                             pairing=None, watch=SimpleNamespace(start=lambda: None),
                             on_clients_changed=lambda n: None, _arrived=lambda s, t: None, _gone=lambda s: None,
                             _advertise=lambda on: None, _who=lambda s: "the phone",
                             # the home address comes back on a worker: without this its callback raised later,
                             # inside another test's log (test_phone_server on CI, PR 3241)
                             _home_found=SimpleNamespace(emit=lambda address: None))
    cs.ControlServer.adopt_anywhere(server, peer, SimpleNamespace(name="Pixel"))
    for _ in range(cs.PINGS_MISSED * 3):
        cs.ControlServer._look_home(server)
    assert not peer.closed
