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
    if module._TIMER is not None:  # (a slow run let its half-second look switch the plugin off mid-test)
        module._TIMER.stop()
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
    module.real_look_up = module.look_up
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
    assert vr.heard(StreamEvent("redeem", "twitch", user="Moss", reward_id="R", ref="x", text="https://example.com/x")) == \
        "no link"
    assert vr.settled[-1] == ("twitch", "x", False) and "send a YouTube video link" in vr.said[-1][1]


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


def test_the_player_gets_its_address_with_no_undo_step_and_keeps_it_all_run(vr, monkeypatch, caplog):
    """Dew's PC, build 17: every switch to Main gave the page a new port and wrote it as an edit, which packed an Undo
    step (396 ms on the window's thread) that put back a dead address."""
    from types import SimpleNamespace

    from sprigcast.core.scene import SourceConfig

    config = SourceConfig(id="vr-1", kind=vr.KIND, name="Video Requests", settings={"player": "browser-1"})
    player = SourceConfig(id="browser-1", kind="browser", name=vr.PLAYER_NAME,
                          settings={"url": "http://localhost:1/vr", "width": 1280})
    light = []

    class Host:
        def commit_settings(self, sources):
            light.append([s.id for s in sources])

        def commit(self, what):
            raise AssertionError("an Undo step")

    monkeypatch.setattr(vr, "read_chat", lambda settings: None)
    for reward in (vr.REWARD, vr.KICK_REWARD):
        monkeypatch.setattr(reward, "ensure", lambda picked=None: None)
    main = SimpleNamespace(col=SimpleNamespace(sources=[config, player]), host=Host())
    other = SimpleNamespace(col=SimpleNamespace(sources=[]), host=Host())
    with caplog.at_level("INFO", logger=vr.log.name):
        vr.look_now(main)
        address = vr.page_address()
        assert player.settings == {"url": address, "width": 1280} and light == [["browser-1"]]
        vr.look_now(other)  # a garden without it, and back
        vr.look_now(main)
    assert player.settings["url"] == address == vr.page_address() and len(light) == 1
    assert caplog.text.count("the player has this run's page address (browser-1), with no Undo step") == 1


# Song requests (user 2026-12-28) --------------------------------------------------------------------------------------

@pytest.fixture
def chat(vr, monkeypatch):
    """chat(platform, name, text, badges): one line of chat, read, and YouTube's answer taken in."""
    from sprigcast.chat import ChatMessage
    from sprigcast.chat.feed import FEED

    FEED.clear()
    vr._SEEN[:] = [-1, None]
    vr._CHECKING.clear()
    vr._SETTINGS.update(vr.VideoRequestsSource.starts_with(None))
    vr.read_chat(vr._setting())

    def say(platform, name, text, badges=(), take_in=True):
        FEED.push(ChatMessage(platform, name, text, user_id=name.lower(), badges=badges))
        vr.read_chat(vr._setting())
        if take_in:
            run_later(vr)

    yield say
    FEED.clear()


@pytest.fixture
def wallet(monkeypatch):
    """The Chat Bot's points, on Twitch only."""
    from sprigcast import chat_bot, viewer_requests

    held = {"twitch:fern": 150}

    def spend(key, amount, why=""):
        if held.get(key, 0) < amount:
            return False
        held[key] -= amount
        return True

    monkeypatch.setattr(viewer_requests, "_points", lambda place="twitch": (place == "twitch", "leaves"))
    monkeypatch.setattr(chat_bot, "spend", spend)
    monkeypatch.setattr(chat_bot, "points_of", lambda key: held.get(key, 0))
    monkeypatch.setattr(chat_bot, "refund", lambda key, amount, name="": held.update({key: held.get(key, 0) + amount}))
    monkeypatch.setattr(chat_bot, "save_points", lambda: None)
    return held


def videos(vr):
    return [e["video"] for e in vr.queue()]


def test_sr_takes_a_link_in_every_chat(vr, chat):
    chat("twitch", "Fern", "!sr https://youtu.be/aaaaaaaaaaa")
    chat("kick", "Moss", "!SR https://youtu.be/ccccccccccc")
    chat("youtube", "Ivy", "!vr https://youtu.be/bbbbbbbbbbb")  # your own command works beside it
    assert videos(vr) == ["aaaaaaaaaaa", "ccccccccccc", "bbbbbbbbbbb"]
    chat("twitch", "Fern", "!sr lofi beats")  # by link only: YouTube's rules allow no search by name
    assert vr.said[-1] == ("twitch", "Fern, send a YouTube video link: songs can't be found by name.")
    chat("twitch", "Fern", "!sr")
    assert vr.said[-1][1] == "Fern, type !sr and a YouTube link."
    vr._SETTINGS.update(chat_kick=False)
    chat("kick", "Moss", "!sr https://youtu.be/ddddddddddd")  # off there
    assert len(videos(vr)) == 3


def test_a_saved_one_keeps_taking_chat_requests_on_youtube_only(vr):
    s = vr.VideoRequestsSource.defaults
    assert (s["chat_twitch"], s["chat_requests"], s["chat_kick"]) == (False, True, False)


def test_one_check_at_a_time_for_a_viewer(vr, chat):
    chat("twitch", "Fern", "!sr https://youtu.be/aaaaaaaaaaa", take_in=False)
    chat("twitch", "Fern", "!sr https://youtu.be/bbbbbbbbbbb")
    assert videos(vr) == ["aaaaaaaaaaa"]
    chat("twitch", "Fern", "!sr https://youtu.be/bbbbbbbbbbb")
    assert videos(vr) == ["aaaaaaaaaaa", "bbbbbbbbbbb"]


def test_wrongsong_takes_back_the_newest(vr, chat):
    vr.request("aaaaaaaaaaa", "Fern", "twitch", "fern", "r1")
    run_later(vr)
    chat("twitch", "Fern", "!sr https://youtu.be/bbbbbbbbbbb")
    chat("twitch", "Moss", "!sr https://youtu.be/ccccccccccc")
    chat("twitch", "Fern", "!wrongsong")
    assert videos(vr) == ["aaaaaaaaaaa", "ccccccccccc"] and vr.said[-1][1] == "Fern, Lofi is off the list."
    chat("twitch", "Fern", "!wrongsong")
    assert vr.settled == [("twitch", "r1", False)] and vr.said[-1][1].endswith("Your points are back.")
    chat("twitch", "Fern", "!wrongsong")
    assert vr.said[-1][1] == "Fern, you have nothing waiting in the list." and videos(vr) == ["ccccccccccc"]


def test_chat_requests_cost_points_once_and_give_them_back(vr, chat, wallet):
    vr._SETTINGS.update(points_cost=100, per_viewer=5)
    vr.answers["bbbbbbbbbbb"] = {"ok": False, "why": "not embeddable"}
    chat("twitch", "Fern", "!sr https://youtu.be/bbbbbbbbbbb")
    assert wallet["twitch:fern"] == 150 and "points" not in vr.said[-1][1]  # refused: never taken
    chat("twitch", "Fern", "!sr https://youtu.be/aaaaaaaaaaa")
    assert wallet["twitch:fern"] == 50
    chat("twitch", "Fern", "!sr https://youtu.be/ccccccccccc")
    assert videos(vr) == ["aaaaaaaaaaa"] and vr.said[-1][1] == "@Fern That takes 100 leaves, and you have 50."
    chat("twitch", "Fern", "!wrongsong")
    assert wallet["twitch:fern"] == 150 and vr.said[-1][1] == "Fern, Lofi is off the list. Your points are back."
    for undo in (vr.clear, lambda: vr.remove(vr.queue()[0]["id"])):
        chat("twitch", "Fern", "!sr https://youtu.be/aaaaaaaaaaa")
        assert wallet["twitch:fern"] == 50
        undo()
        assert wallet["twitch:fern"] == 150
    chat("twitch", "Fern", "!sr https://youtu.be/aaaaaaaaaaa")
    vr.next_video()
    vr.page_report("playing", "aaaaaaaaaaa", duration=200)
    run_later(vr)
    vr.skip()
    assert wallet["twitch:fern"] == 50  # it played: kept


def test_a_free_request_too_long_stops_as_it_starts(vr, chat):
    vr.answers["aaaaaaaaaaa"] = {**ABOUT, "seconds": 0}
    chat("twitch", "Fern", "!sr https://youtu.be/aaaaaaaaaaa")
    vr.next_video()
    vr.page_report("playing", "aaaaaaaaaaa", duration=3600)
    run_later(vr)
    assert vr.current() is None and vr.said[-1][1] == "Fern, that video is longer than 10 minutes."


@pytest.fixture
def backup(vr, monkeypatch):
    vr._PLAYER[0] = True
    vr._BACKUP.update(text=None, videos=[], order=[], bad=set(), tried=-1e9, last="")
    monkeypatch.setattr(vr, "read_backup", lambda text: [{"video": v * 11, "title": v.upper()} for v in text])
    vr._SETTINGS.update(backup_on=True, backup_list="xyz", backup_shuffle=False)

    def play():  # one look: the playlist is read, then its next one starts
        for _ in range(2):
            if vr.QUEUE.now is None and (entry := vr._take_next()) is not None:
                vr._start(entry)
            run_later(vr)
        return (vr.current() or {}).get("video")

    yield play
    vr._PLAYER[0] = False


def test_the_backup_playlist_plays_until_someone_asks(vr, backup):
    assert backup() == "xxxxxxxxxxx"
    now = vr.current()
    assert now["backup"] and vr.card_words(vr._setting()) == ("X", "From the Playlist")
    vr.request("aaaaaaaaaaa", "Fern", "twitch", "1")
    run_later(vr)
    assert vr.current()["video"] == "xxxxxxxxxxx"  # the song that's on finishes
    vr.page_report("ended", "xxxxxxxxxxx")
    run_later(vr)
    assert vr.current()["video"] == "aaaaaaaaaaa" and not vr.current()["backup"]
    vr.skip()
    assert vr.current()["video"] == "yyyyyyyyyyy"  # and it goes on from there
    assert vr.QUEUE.played == ["aaaaaaaaaaa"]  # No Repeats is about requests
    vr.page_report("playing", "yyyyyyyyyyy", duration=9000)  # yours may be any length
    run_later(vr)
    assert vr.current()["video"] == "yyyyyyyyyyy"


def test_a_backup_video_that_wont_play_is_passed_over(vr, backup):
    backup()
    for video in ("x", "y", "z"):
        vr.page_report("error", video * 11, code=150)
        run_later(vr)
    assert vr.current() is None and backup() is None and vr.said == []


def test_the_backup_playlist_stays_quiet(vr, backup):
    for change in ({"only_live": True}, {"backup_on": False}, {"backup_list": " "}):
        before = dict(vr._SETTINGS)
        vr._SETTINGS.update(change)
        assert backup() is None, change
        vr._SETTINGS.update(before)
    vr._PLAYER[0] = False  # its player isn't on air
    assert backup() is None
    vr._PLAYER[0] = True
    vr.pause(True)
    assert backup() is None
    vr.pause(False)
    assert backup() == "xxxxxxxxxxx"


def test_youtube_is_asked_through_its_api(vr, monkeypatch):
    from sprigcast.output import stream_details as sd

    assert vr.iso_seconds("PT3M20S") == 200 and vr.iso_seconds("PT2H0M1S") == 7201 and vr.iso_seconds("P1D") == 86400
    assert vr.iso_seconds("P0D") == 0 and vr.iso_seconds("") == 0 and vr.iso_seconds("soon") == 0
    asked = []
    pages = {"": {"items": [{"snippet": {"title": "A", "resourceId": {"videoId": "aaaaaaaaaaa"}}}], "nextPageToken": "n"},
             "n": {"items": [{"snippet": {"title": "Gone", "resourceId": {}}},
                             {"snippet": {"title": "B", "resourceId": {"videoId": "bbbbbbbbbbb"}}}]}}

    def yt(token, method, path, body=None):
        asked.append(path)
        if path.startswith("videos?"):
            return {"items": [{"contentDetails": {"duration": "PT4M"}, "snippet": {"liveBroadcastContent": "none"},
                               "status": {"embeddable": True}}]}
        return pages[path.partition("pageToken=")[2]]

    monkeypatch.setattr(sd, "account", lambda service: "Me")
    monkeypatch.setattr(sd, "_with_token", lambda service, call: call("t"))
    monkeypatch.setattr(sd, "_yt", yt)
    monkeypatch.setattr(vr, "_get", lambda url, most=0: (200, '{"title": "Lofi", "author_name": "Beats"}'))
    assert vr.read_backup("https://www.youtube.com/playlist?list=PLabcdefghijk\nhttps://youtu.be/bbbbbbbbbbb\n"
                          "https://www.youtube.com/watch?v=ccccccccccc&list=RDccccccccccc\nhello") == [
        {"video": "aaaaaaaaaaa", "title": "A"}, {"video": "bbbbbbbbbbb", "title": "B"},
        {"video": "ccccccccccc", "title": ""}]
    assert [p.split("?")[0] for p in asked] == ["playlistItems", "playlistItems"]
    assert vr.real_look_up("aaaaaaaaaaa") == {"ok": True, "why": "", "title": "Lofi", "channel": "Beats",
                                              "seconds": 240, "live": False}
    monkeypatch.setattr(sd, "account", lambda service: "")  # signed out: no playlist, a link still counts
    assert vr.read_backup("https://www.youtube.com/watch?v=ccccccccccc&list=PLabcdefghijk") == [
        {"video": "ccccccccccc", "title": ""}]
    assert vr.real_look_up("aaaaaaaaaaa")["seconds"] == 0  # the player checks its length
    assert len(asked) == 3


def test_what_viewers_see(vr, chat):
    vr._SETTINGS.update(points_cost=40)
    vr.request("aaaaaaaaaaa", "Fern", "twitch", "1", "r1")
    run_later(vr)
    assert vr.viewer_view() == {"open": True, "cost": 40, "names": False, "waiting": 1, "now": None,
                                "next": [{"title": "Lofi", "by": "Fern", "length": "3:20"}]}
