"""Phones find the PC again by themselves (app/phone_mdns.py, user "All" 2026-12-10, phone-link item 3)."""

import socket
import struct
import time

import pytest

from sprigcast.app import phone_mdns as m


def _query(name: str, qtype: int, unicast: bool = False, compressed: bool = False) -> bytes:
    head = struct.pack("!HHHHHH", 7, 0, 1, 0, 0, 0)
    if compressed:  # the question's name as a pointer to a name earlier in the message
        body = m.name_bytes(name)
        return struct.pack("!HHHHHH", 7, 0, 2, 0, 0, 0) + body + struct.pack("!HH", qtype, 1) + \
            b"\xc0\x0c" + struct.pack("!HH", qtype, 0x8001 if unicast else 1)
    return head + m.name_bytes(name) + struct.pack("!HH", qtype, 0x8001 if unicast else 1)


def _parse(answer: bytes) -> dict:
    """{(name, type): data} of an mDNS answer (names with pointers followed)."""
    _id, flags, qd, an, ns, ar = struct.unpack("!HHHHHH", answer[:12])
    assert flags & 0x8000 and qd == 0
    out, at = {}, 12
    for _ in range(an):
        name, at = m.read_name(answer, at)
        rtype, _cls, ttl, size = struct.unpack("!HHIH", answer[at: at + 10])
        at += 10
        out[(name, rtype)] = (answer[at: at + size], ttl)
        at += size
    return out


def _advert(port=4455):
    return m.Advert("0123456789abcdef", port, "192.168.1.20", lambda: {"phone": "4466", "fp": "ab" * 32})


def test_it_answers_only_questions_about_sprigcast():
    a = _advert()
    assert a.asks_for_me(m.questions(_query("_sprigcast._tcp.local", m.PTR))) == (True, False)
    assert a.asks_for_me(m.questions(_query("_sprigcast._tcp.local", m.PTR, unicast=True))) == (True, True)
    assert a.asks_for_me(m.questions(_query("SprigCast-0123._sprigcast._tcp.local", m.TXT))) == (True, False)
    assert a.asks_for_me(m.questions(_query("sprigcast-0123.local", m.A))) == (True, False)
    assert a.asks_for_me(m.questions(_query("_googlecast._tcp.local", m.PTR)))[0] is False
    assert a.asks_for_me(m.questions(_query("_sprigcast._tcp.local", m.A)))[0] is False
    assert m.questions(b"\x00" * 5) == [] and m.questions(_query("x.local", 1)[:-3]) == []  # short: nothing
    assert len(m.questions(_query("_sprigcast._tcp.local", m.PTR, compressed=True))) == 2  # pointers followed


def test_the_answer_says_where_the_pc_is_and_which_pc():
    got = _parse(_advert().message())
    instance = "SprigCast-0123._sprigcast._tcp.local"
    assert m.read_name(got[("_sprigcast._tcp.local", m.PTR)][0], 0)[0] == instance
    srv = got[(instance, m.SRV)][0]
    assert struct.unpack("!HHH", srv[:6])[2] == 4455 and m.read_name(srv, 6)[0] == "sprigcast-0123.local"
    txt, items, at = got[(instance, m.TXT)][0], [], 0
    while at < len(txt):
        items.append(txt[at + 1: at + 1 + txt[at]].decode())
        at += 1 + txt[at]
    assert items == ["id=0123456789abcdef", "v=1", "phone=4466", "fp=" + "ab" * 32]
    assert socket.inet_ntoa(got[("sprigcast-0123.local", m.A)][0]) == "192.168.1.20"
    assert all(ttl == 0 for _data, ttl in _parse(_advert().message(ttl=0)).values())  # goodbye


def test_a_phone_asking_gets_an_answer_back():
    a = m.Advert("0123456789abcdef", 4455, "127.0.0.1", lambda: {"phone": "", "fp": ""})
    try:
        if not a.start():
            pytest.skip("no mDNS port here")
    except OSError:
        pytest.skip("no multicast here")
    try:
        asker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        asker.settimeout(0.3)
        got = None
        for _ in range(10):  # a one-shot asker (not port 5353) is answered straight back
            asker.sendto(_query("_sprigcast._tcp.local", m.PTR), ("127.0.0.1", m.PORT))
            try:
                while True:
                    data, _ = asker.recvfrom(9000)
                    if data[2] & 0x80:
                        got = data
                        break
            except socket.timeout:
                pass
            if got:
                break
            time.sleep(0.1)
        if got is None:
            pytest.skip("this machine's mDNS took the question first")
        assert ("_sprigcast._tcp.local", m.PTR) in _parse(got) and a.answered >= 1
    finally:
        a.stop()


def test_it_runs_only_while_the_api_listens_on_the_home_network(monkeypatch):
    started = []

    class Fake(m.Advert):
        def start(self):
            started.append((self.address, self.port, self.pc_id))
            return True

        def stop(self):
            started.append("stopped")

    class Srv:
        phone_port = 0

        def pc_id(self):
            return "0123456789abcdef"

        def fingerprint(self):
            return ""

    from sprigcast.app import phone_camera, phone_server

    monkeypatch.delenv("SPRIGCAST_NO_MDNS", raising=False)
    monkeypatch.setattr(m, "Advert", Fake)
    monkeypatch.setattr(m, "_advert", None)
    monkeypatch.setattr(phone_server, "lan_address", lambda: "192.168.1.20")
    monkeypatch.setattr(phone_camera, "server", lambda: Srv())
    m.sync(True, 4455)
    m.sync(True, 4455)  # the same: nothing new
    assert started == [("192.168.1.20", 4455, "0123456789abcdef")]
    m.sync(False, 0)
    assert started[-1] == "stopped" and m._advert is None
    monkeypatch.setattr(phone_server, "lan_address", lambda: None)  # no home network: nothing to say
    m.sync(True, 4455)
    assert m._advert is None
