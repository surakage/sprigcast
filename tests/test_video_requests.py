"""The Video Requests store plugin: the list, requests checked and refunded, the player page's reports."""

import json
import sys
import urllib.request

import pytest

from sprigcast import community, plugin_store
from sprigcast.core import painted
from sprigcast.events import StreamEvent

pytest.importorskip("PySide6.QtWidgets")

ABOUT = {"ok": True, "title": "Lofi", "channel": "Beats", "seconds": 200, "live": False}


@pytest.fixture
def vr(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    monkeypatch.setattr(community, "GATE_ON", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "video_requests")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_video_requests"]
    module.QUEUE = module.Queue(tmp_path / "vr.json")
    module.REWARD.id = "R"
    module.KICK_REWARD.id = "K"
    module._SETTINGS.clear()
    module._SETTINGS.update({**module.VideoRequestsSource.defaults, "only_live": False})
    settled, said = [], []
    monkeypatch.setattr(module.REWARD, "settle", lambda ref, keep: settled.append(("twitch", ref, keep)))
    monkeypatch.setattr(module.KICK_REWARD, "settle", lambda ref, keep: settled.append(("kick", ref, keep)))
    monkeypatch.setattr(module, "_reply", lambda platform, text, settings: said.append((platform, text)))
    answers = {}
    monkeypatch.setattr(module, "look_up", lambda video: answers.get(video, ABOUT))

    class Now:  # the helper thread's check, run at once
        def __init__(self, target, **_):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(module, "_check_thread", Now)
    module.settled, module.said, module.answers = settled, said, answers
    yield module
    module._stop_page()
    plugin_store.remove(tmp_path / "plugins", "video_requests")


def run_later(module):
    with module._later_lock:
        jobs = list(module._later)
        module._later.clear()
    for job in jobs:
        job()


def test_links_are_read():
    from sprigcast.store import video_requests as m

    for link in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtu.be/dQw4w9WgXcQ?t=3",
                 "https://youtube.com/shorts/dQw4w9WgXcQ", "please play https://m.youtube.com/watch?feature=x&v=dQw4w9WgXcQ",
                 "dQw4w9WgXcQ", "https://music.youtube.com/watch?v=dQw4w9WgXcQ&list=x"):
        assert m.video_id(link) == "dQw4w9WgXcQ", link
    assert m.video_id("https://example.com/watch?v=dQw4w9WgXcQ") == ""
    assert m.video_id("hello") == ""


def test_a_redemption_goes_in_the_list_and_is_kept_when_it_plays(vr):
    event = StreamEvent("redeem", "twitch", user="Fern", user_id="1", reward_id="R", ref="r1",
                        text="https://youtu.be/aaaaaaaaaaa")
    assert vr.heard(event) == "checking"
    run_later(vr)
    assert [e["video"] for e in vr.queue()] == ["aaaaaaaaaaa"] and vr.queue()[0]["length"] == "3:20"
    assert vr.said[-1][1].startswith("Fern added Lofi")
    vr.next_video()
    assert vr.current()["video"] == "aaaaaaaaaaa" and vr.queue() == []
    vr.page_report("playing", "aaaaaaaaaaa", duration=200)
    run_later(vr)
    assert vr.settled == [("twitch", "r1", True)]
    vr.page_report("ended", "aaaaaaaaaaa")
    run_later(vr)
    assert vr.current() is None and vr.settled == [("twitch", "r1", True)]  # settled once


def test_refused_requests_are_refunded(vr):
    vr.answers["bbbbbbbbbbb"] = {"ok": False, "why": "not embeddable"}
    vr.answers["ccccccccccc"] = {**ABOUT, "seconds": 3600}
    vr.answers["eeeeeeeeeee"] = {**ABOUT, "live": True}
    cases = [("bbbbbbbbbbb", "not embeddable"), ("ccccccccccc", "too long"), ("eeeeeeeeeee", "live")]
    for n, (video, why) in enumerate(cases):
        vr.heard(StreamEvent("redeem", "kick", user="Moss", user_id="2", reward_id="K", ref=f"k{n}", text=video))
        run_later(vr)
        assert vr.settled[-1] == ("kick", f"k{n}", False), why
    assert vr.queue() == []
    assert vr.heard(StreamEvent("redeem", "twitch", user="Moss", reward_id="R", ref="x", text="no link here")) == \
        "no link"
    assert vr.settled[-1] == ("twitch", "x", False) and "isn't a YouTube" in vr.said[-1][1]


def test_list_rules(vr):
    vr._SETTINGS.update(per_viewer=1, list_max=2)
    assert vr.request("aaaaaaaaaaa", "Fern", "twitch", "1", "r1") == ""
    run_later(vr)
    assert vr.request("aaaaaaaaaaa", "Moss", "twitch", "2", "r2") == "in list"
    assert vr.request("bbbbbbbbbbb", "Fern", "twitch", "1", "r3") == "per viewer"
    assert vr.request("bbbbbbbbbbb", "Moss", "twitch", "2", "r4") == ""
    run_later(vr)
    assert vr.request("ccccccccccc", "Ivy", "twitch", "3", "r5") == "full"
    assert vr.request("ccccccccccc", "You", mine=True) == ""  # your own: only the list's own rules
    run_later(vr)
    assert len(vr.queue()) == 3
    vr._SETTINGS.update(only_live=True)
    assert vr.request("ddddddddddd", "Ivy", "twitch", "3", "r6") == "closed"


def test_no_repeats_this_stream(vr):
    vr.request("aaaaaaaaaaa", "Fern", "twitch", "1")
    run_later(vr)
    vr.next_video()
    vr.skip()
    assert vr.request("aaaaaaaaaaa", "Moss", "twitch", "2") == "played"


def test_you_control_the_list(vr):
    for n, video in enumerate(("aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc")):
        vr.request(video, f"V{n}", "twitch", str(n), f"r{n}")
        run_later(vr)
    ids = [e["id"] for e in vr.queue()]
    assert vr.move(ids[2], 0) and [e["video"] for e in vr.queue()] == ["ccccccccccc", "aaaaaaaaaaa", "bbbbbbbbbbb"]
    assert vr.remove(ids[1]) and vr.settled[-1] == ("twitch", "r1", False)  # refunded
    assert vr.play_now(ids[0]) and vr.current()["video"] == "aaaaaaaaaaa"
    assert vr.pause() is True and vr.current()["paused"]
    vr.skip()  # paused: nothing starts
    assert vr.current() is None and vr.settled[-1] == ("twitch", "r0", True)
    assert vr.pause() is False and vr.current()["video"] == "ccccccccccc"
    seq = vr.QUEUE.seq
    assert vr.clear() == 0 and vr.QUEUE.seq == seq


def test_the_player_cant_play_it(vr):
    vr.request("aaaaaaaaaaa", "Fern", "twitch", "1", "r1")
    vr.request("bbbbbbbbbbb", "Moss", "twitch", "2", "r2")
    run_later(vr)
    vr.next_video()
    vr.page_report("error", "aaaaaaaaaaa", code=150)
    run_later(vr)
    assert vr.settled[-1] == ("twitch", "r1", False) and vr.current()["video"] == "bbbbbbbbbbb"
    vr._SETTINGS.update(max_minutes=1)  # its length wasn't known when asked
    vr.page_report("playing", "bbbbbbbbbbb", duration=600)
    run_later(vr)
    assert vr.settled[-1] == ("twitch", "r2", False) and vr.current() is None


def test_a_player_that_breaks_partway_isnt_called_not_embeddable(vr, monkeypatch):
    """Lichen, build 15: YouTube error 5 (its HTML5 player broke) 44-49 s in was told to chat as 'can't play
    outside YouTube'. 5 is the player's fault: said as such, and a video that had played keeps its points spent."""
    said = []
    monkeypatch.setattr(vr, "_refuse", lambda why, request, settings, points=None: said.append(why))
    vr.request("aaaaaaaaaaa", "Fern", "twitch", "1", "r1")
    vr.request("bbbbbbbbbbb", "Moss", "twitch", "2", "r2")
    run_later(vr)
    vr.next_video()
    vr.page_report("playing", "aaaaaaaaaaa", duration=60)
    vr.page_report("error", "aaaaaaaaaaa", code=5)
    run_later(vr)
    assert said == ["stopped"] and vr.settled[-1] == ("twitch", "r1", True)
    vr.page_report("error", "bbbbbbbbbbb", code=5)  # never played: its points come back
    run_later(vr)
    assert said == ["stopped", "player broke"] and vr.settled[-1] == ("twitch", "r2", False)


def test_a_free_request_that_stops_partway_says_so_without_points(vr):
    """Lichen, build 16: a video asked for with !vr in chat (no channel points) that stopped partway was told
    'couldn't play that video here. Your points are back.'"""
    vr.request("aaaaaaaaaaa", "Fern", "youtube", "1")
    vr.request("bbbbbbbbbbb", "Moss", "youtube", "2")
    run_later(vr)
    vr.next_video()
    vr.page_report("playing", "aaaaaaaaaaa", duration=60)
    vr.page_report("error", "aaaaaaaaaaa", code=5)
    run_later(vr)
    assert "stopped your video partway" in vr.said[-1][1] and "points" not in vr.said[-1][1]
    vr.page_report("error", "bbbbbbbbbbb", code=5)  # never played, and it cost nothing
    run_later(vr)
    assert "couldn't play that video" in vr.said[-1][1] and "points" not in vr.said[-1][1]


def test_youtube_chat_and_mods_skip(vr, monkeypatch):
    from sprigcast.chat import ChatMessage
    from sprigcast.chat.feed import FEED

    FEED.clear()
    vr._SEEN[:] = [-1, None]
    settings = vr._setting()
    vr.read_chat(settings)
    FEED.push(ChatMessage("youtube", "Fern", "!vr https://youtu.be/aaaaaaaaaaa", user_id="y1"))
    FEED.push(ChatMessage("twitch", "Moss", "!vr https://youtu.be/bbbbbbbbbbb", user_id="t1"))
    vr.read_chat(settings)
    run_later(vr)
    assert [e["video"] for e in vr.queue()] == ["aaaaaaaaaaa"]
    vr.next_video()
    FEED.push(ChatMessage("twitch", "Viewer", "!skip"))
    vr.read_chat(settings)
    assert vr.current() is not None
    FEED.push(ChatMessage("twitch", "Mod", "!skip", badges=("moderator",)))
    vr.read_chat(settings)
    assert vr.current() is None
    FEED.clear()


def test_saved_and_read_again(vr, tmp_path):
    vr.request("aaaaaaaaaaa", "Fern", "twitch", "1", "r1")
    run_later(vr)
    again = vr.Queue(tmp_path / "vr.json")
    again.load()
    assert [e["video"] for e in again.items] == ["aaaaaaaaaaa"]


def test_the_page_answers(vr):
    vr.request("aaaaaaaaaaa", "Fern", "twitch", "1", "r1")
    run_later(vr)
    vr.next_video()
    address = vr.page_address()
    assert address.startswith("http://localhost:") and address.endswith("/vr")
    page = urllib.request.urlopen(address, timeout=5).read().decode()
    assert "youtube.com/iframe_api" in page and "loadVideoById" in page
    now = json.loads(urllib.request.urlopen(address + "/now?id=aaaaaaaaaaa&t=12.5&d=200", timeout=5).read())
    assert now["id"] == "aaaaaaaaaaa" and now["volume"] == 60 and not now["paused"]
    assert vr.current()["position"] == 12.5
    urllib.request.urlopen(address + "/report?ev=ended&id=aaaaaaaaaaa", timeout=5).read()
    run_later(vr)
    assert vr.current() is None


def test_api_and_card(vr):
    from types import SimpleNamespace

    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="video_requests", id="v", settings={})]))
    vr._api_add(api, {"link": "https://youtu.be/aaaaaaaaaaa"})
    run_later(vr)
    listed = vr._state()["list"]
    assert listed[0]["video"] == "aaaaaaaaaaa" and listed[0]["by"] == "You"
    assert vr.VideoRequestsSource.sample({}) is not None


def test_added_as_a_sprig_with_the_player_and_its_card(vr):
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Chatting", canvas="horizontal")])
    config = SourceConfig(id="vr-1", kind="video_requests", name="Video Requests", settings={})
    col.sources.append(config)
    vr.VideoRequestsSource.place_new(col, col.scenes[0], config)
    part = next(s for s in col.scenes if s.kind == "part")
    player, card = part.items
    browser = col.source(player.source)
    assert browser.kind == "browser" and browser.name == vr.PLAYER_NAME and browser.settings["vod"] is False
    assert browser.settings["url"] == vr.page_address() and config.settings["player"] == browser.id
    assert card.source == "vr-1" and card.y > player.y
    assert col.source(col.scenes[0].items[-1].source).kind == PART_KIND
