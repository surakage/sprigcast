"""Phone Alerts settings: the main switch, each kind, Same Alert Again After, and what the relay is told."""

import pytest

from sprigcast import anywhere_alerts as aa
from sprigcast import community


class FakeLinks:
    def __init__(self):
        self.links = {"phone": object()}
        self.sent = []
        self.rules = 0

    def alert(self, kind, details):
        self.sent.append((kind, details))

    def alert_rules(self):
        self.rules += 1

    def live(self, on):
        pass


class FakeServer:
    def __init__(self):
        self.anywhere = FakeLinks()

    def listen(self, fn):
        pass


@pytest.fixture
def links(tmp_path, monkeypatch):
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    aa.forget()
    server = FakeServer()
    aa.attach(server)
    yield server.anywhere
    aa.forget()
    aa._state["server"] = None


def test_all_on_to_start_and_details_not_words(links):
    assert aa.settings() == {"on": True, "kinds": {k: True for k in aa.KINDS}, "again_minutes": 5}
    aa.ends_soon(14.6 * 60)
    aa.recording_stopped_by_itself("disk")
    aa.recording_stopped_by_itself("oops")
    assert links.sent == [("ends_soon", {"minutes": 15}), ("recording", {"why": "disk"})]  # the 2nd: too soon


def test_frames_says_which_lost_them(links):
    aa.live_changed(True)
    aa.status_word("Struggling", stream_lost=False)
    assert links.sent == [("frames", {"what": "recording"})]


def test_switches_and_minutes(links, monkeypatch):
    aa.set_settings({"kinds": {"ends_soon": False, "made_up": True}, "again_minutes": 99})
    assert aa.settings()["again_minutes"] == 60 and "made_up" not in aa.settings()["kinds"]
    assert links.rules == 1
    aa.ends_soon(300)
    assert links.sent == []
    aa.set_settings({"on": False})
    aa.recording_stopped_by_itself("error")
    assert links.sent == [] and aa.relay_rules() == {"pc_offline": False, "again_s": 3600}
    aa.set_settings({"on": True, "again_minutes": 1})
    clock = [1000.0]
    monkeypatch.setattr(aa.time, "monotonic", lambda: clock[0])
    aa.recording_stopped_by_itself("error")
    clock[0] += 61
    aa.recording_stopped_by_itself("error")
    assert len(links.sent) == 2
    aa.forget()
    assert aa.settings()["kinds"]["ends_soon"] is False  # kept in the file
