"""Critter Memes 71 (user 2026-12-23 "implemement 1-10", "make the critters have random poses and funny expression so
they can be meme worthy", "also allow users to take a picture of my webcam and create memes with them", "make sure it
is lightweight")."""

import json
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWidgets")

from test_extension_plugins import _plugin, _put_away, requests  # noqa: E402,F401 (shared fixtures)


@pytest.fixture
def memes(requests):  # noqa: F811
    vr, wallet, said = requests
    m = _plugin("critter_memes")
    with m._LOCK:
        m.QUEUE.clear()
        m._NOW.clear()
        m._SNAPS.clear()
    m._LAST.clear()
    m._ON.clear()
    m._ON.add("memes-1")
    m._SETTINGS.clear()
    m._SETTINGS.update(m.CritterMemesSource.defaults)
    m._PREVIEWS.clear()
    yield m, vr, wallet, said
    m._ON.clear()


def _settle(m, row, timeout=10.0):
    """Wait for a queued meme's picture (made on the pictures lane)."""
    end = time.monotonic() + timeout
    while row.get("picture") is None and time.monotonic() < end:
        time.sleep(0.02)
    return row.get("picture")


def test_a_full_line_refuses_a_meme_before_its_points_go(memes):
    m, _vr, wallet, _said = memes
    m._SETTINGS.update(ask_first=False, wait_s=0, cost=10)
    with m._LOCK:
        m.QUEUE.extend({"id": "c:moplet", "top": "x", "picture": False} for _ in range(m.QUEUE_MOST))
    told = m.from_viewer("twitch:1", "Fern", "c:moplet", "hi", "there")
    assert "in line already" in told and wallet["twitch:1"] == 1000  # nothing taken, nothing dropped
    assert len(m.QUEUE) == m.QUEUE_MOST


def test_a_yes_while_critter_memes_is_off_gives_the_points_back(memes):
    m, vr, wallet, _said = memes
    assert m.from_viewer("twitch:1", "Fern", "c:moplet", "When the stream", "starts") == \
        "Sent! It shows once the streamer says yes."
    assert wallet["twitch:1"] == 700
    m._ON.clear()  # taken off meanwhile
    vr.approve(vr.waiting()[0]["n"])
    assert wallet["twitch:1"] == 1000 and not m.QUEUE


def test_viewer_requests_still_behave_the_same(memes):
    """(Heather) the meme hooks never touch a request: a yes keeps its points spent, a no gives them back."""
    _m, vr, wallet, said = memes
    vr.set_settings(True, "Sing a song, 300", True)
    song = vr.items()[0]["id"]
    vr.request("twitch:1", "Fern", song)
    assert vr.approve(vr.waiting()[0]["n"]) and wallet["twitch:1"] == 700 and "is a yes" in said[-1]
    vr.request("twitch:1", "Fern", song)
    assert vr.decline(vr.waiting()[0]["n"]) and wallet["twitch:1"] == 700 and "points are back" in said[-1]


def test_each_viewer_waits_between_memes_and_ignored_accounts_cant_send(memes, monkeypatch):
    m, _vr, _wallet, _said = memes
    m._SETTINGS.update(wait_s=60)
    assert m.from_viewer("twitch:1", "Fern", "c:moplet", "a", "b", now=100.0).startswith("Sent!")
    assert m.from_viewer("twitch:1", "Fern", "c:moplet", "a", "b", now=130.0) == "You can send another meme in 31 s."
    assert m.from_viewer("twitch:1", "Fern", "c:moplet", "a", "b", now=161.0).startswith("Sent!")
    from sprigcast import ignored

    monkeypatch.setattr(ignored, "is_ignored", lambda place, name, *a, **k: name == "SpamBot")
    assert m.from_viewer("twitch:2", "SpamBot", "c:moplet", "a", "b") == "Memes can't be sent from this account."


def test_every_critter_can_be_captioned_and_the_list_sent_stays_small(memes):
    m, _vr, _wallet, _said = memes
    ids = [row[0] for row in m.pictures({**m._SETTINGS, "templates": False})]
    assert len(ids) == 151 and all(i.startswith("c:") for i in ids)
    menu = m.menu(m._SETTINGS)
    assert menu["critters"] and menu["pics"] == [] and not menu["cam"]
    assert [i for i, _n in menu["moods"]][:3] == ["random", "shocked", "angry"]
    assert len(json.dumps(menu)) < 2000  # (the free templates are about 1 KB of it; the 16 KB is shared)
    assert m.from_viewer("twitch:1", "Fern", "c:zephyrling", "a", "b").startswith(("Sent!", "That picture"))


def test_a_pose_and_its_marks_come_from_the_seed():
    m = _plugin("critter_memes")
    from sprigcast import meme_moods

    one = meme_moods.pose("moplet", "shocked", 5)
    two = meme_moods.pose("moplet", "shocked", 5)
    assert one is not None and one[0].size() == two[0].size() and one[0] == two[0]
    assert meme_moods.pick("random", 1) == meme_moods.pick("random", 1) and meme_moods.pick("love", 9) == "love"
    for mood in meme_moods.MOOD_IDS:
        assert meme_moods.pose("burrbit", mood, 2) is not None
    assert meme_moods.pose("not-a-critter", "shocked", 1) is None
    del m


@pytest.mark.parametrize("look", ["classic", "bubble", "polaroid"])
def test_each_look_paints_a_meme(look):
    m = _plugin("critter_memes")
    image = m.make({**m.SAMPLE, "look": look}, m._all({}))
    assert (image.width(), image.height()) == (m.CARD, m.CARD + 56)
    corner = image.pixelColor(m.CARD // 2, m.CARD // 2)
    assert corner.alpha() > 0


def test_a_yes_card_shows_the_meme_made_off_the_window_thread(memes):
    m, _vr, _wallet, _said = memes
    row = {**m.SAMPLE, "n": 7}
    assert m.preview(row, 72) is None  # on its way
    end = time.monotonic() + 10
    while m._PREVIEWS[7][1] is None and time.monotonic() < end:
        time.sleep(0.02)
    picture = m.preview(row, 72)
    assert picture is not None and max(picture.width(), picture.height()) == 72


def test_a_shown_meme_is_made_before_its_turn_and_pops(memes):
    m, _vr, _wallet, _said = memes
    src = m.CritterMemesSource("memes-2", {"say_chat": False})
    assert m.show({**m.SAMPLE, "seed": 4})
    assert _settle(m, m.QUEUE[0]) not in (None, False)
    frame = src.video_frame()
    assert frame is not None and m._NOW
    block = src.read_block(480)
    assert float(np.abs(block).max()) > 0.1  # the pop
    quiet = src.read_block(480 * 40)
    assert quiet.shape == (480 * 40, 2)
    src.stop()


def test_the_meme_wall_keeps_each_meme_and_lets_the_oldest_go(memes, tmp_path, monkeypatch):
    m, _vr, _wallet, _said = memes
    monkeypatch.setattr(m, "WALL_MOST", 2)
    picture = m.make(m.SAMPLE, m._all({}))
    settings = {"wall_folder": str(tmp_path)}
    from datetime import datetime

    for k in range(3):
        assert m.save_to_wall(picture, "Fern/../x", settings, datetime(2026, 12, 23, 10, 0, k)) is not None
    kept = sorted(p.name for p in tmp_path.iterdir())
    assert kept == ["2026-12-23 10-00-01 by Fernx.png", "2026-12-23 10-00-02 by Fernx.png"]


def test_meme_in_chat_reads_a_critter_a_mood_and_two_lines(memes):
    m, _vr, _wallet, _said = memes
    s = m._all({})
    assert m.parse_command("!meme moplet shocked when the stream / starts on time", s) == \
        ("c:moplet", "shocked", "when the stream", "starts on time")
    assert m.parse_command("!meme Moplet In Love hi", s)[:2] == ("c:moplet", "random")  # "In" isn't a mood word
    assert m.parse_command("!meme Moplet love hi", s)[:3] == ("c:moplet", "love", "hi")
    picked = m.parse_command("!meme nobody knows | why", s)
    assert picked[0].startswith("c:") and picked[2:] == ("nobody knows", "why")
    assert m.parse_command("!meme", s) is None and m.parse_command("!meme moplet", s) is None
    assert m.parse_command("!meme cam hi", s)[0] != m.CAM  # the webcam is off


def test_meme_in_youtube_chat_pays_with_youtube_points_and_answers_there(memes, monkeypatch):
    m, vr, wallet, _said = memes
    from sprigcast import chat_bot
    from sprigcast.chat import ChatMessage
    from sprigcast.chat.feed import Line

    places, replies = [], []
    monkeypatch.setattr(vr, "charge", lambda key, cost, place="twitch": places.append(place) or "")
    monkeypatch.setattr(chat_bot, "say", lambda text, where=("twitch",), *a, **k: replies.append((text, where)))
    lines = [Line(ChatMessage("youtube", "Moss", "!meme moplet hyped we did it / chat", user_id="UC1"), 5.0)]
    feed = SimpleNamespace(version=1, snapshot=lambda: (1, lines))
    monkeypatch.setattr(m, "FEED", feed)
    m._CHAT.update(version=-1, seen=1.0)
    m.read_chat(None, 100.0)
    assert places == ["youtube"] and replies[-1][1] == ("youtube",) and "Sent!" in replies[-1][0]
    row = vr.waiting()[-1]
    assert (row["id"], row["mood"], row["top"], row["bottom"]) == ("c:moplet", "hyped", "we did it", "chat")


class _Api:
    """A window with a camera on stream (or not), handing its next picture back as the engine would."""

    def __init__(self, on_air: bool):
        self.col = SimpleNamespace(sources=[SimpleNamespace(kind="camera", id="cam-1", name="Facecam", settings={})])
        self.on_air = on_air
        self.grabbed = []

    def grab_picture(self, source_id, callback):
        self.grabbed.append(source_id)
        callback(np.full((90, 160, 4), 200, np.uint8))


def test_a_webcam_meme_snaps_only_a_camera_on_stream_and_always_waits_for_a_yes(memes, monkeypatch):
    m, vr, wallet, _said = memes
    from sprigcast import chat_extras, plugin_hooks

    m._SETTINGS.update(webcam=True, ask_first=False, snap_bits="0")  # (Leaves; Bits: the test below)
    assert m.pictures(m._SETTINGS)[0] == [m.CAM, "Your Webcam"] and m.menu(m._SETTINGS)["cam"]
    monkeypatch.setattr(chat_extras, "on_break", lambda: False)
    hidden = _Api(False)
    monkeypatch.setattr(plugin_hooks, "on_air_sources", lambda col: {"cam-1"} if api_now[0].on_air else set())
    api_now = [hidden]
    assert m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=hidden) == \
        "The streamer's webcam isn't on stream right now."
    assert hidden.grabbed == [] and wallet["twitch:1"] == 1000
    live = _Api(True)
    api_now[0] = live
    monkeypatch.setattr(chat_extras, "on_break", lambda: True)  # BRB on air: refused too
    assert "isn't on stream" in m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=live)
    monkeypatch.setattr(chat_extras, "on_break", lambda: False)
    told = m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=live)
    assert told == "Sent! It shows once the streamer says yes."  # Ask Me First is off, a webcam meme still asks
    assert live.grabbed == ["cam-1"] and not m.QUEUE and len(m._SNAPS) == 1
    row = vr.waiting()[-1]
    vr.decline(row["n"])
    assert not m._SNAPS and wallet["twitch:1"] == 1000  # a no throws the still away
    m._LAST.clear()
    m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=live)
    vr.approve(vr.waiting()[-1]["n"])
    assert m.QUEUE and not m._SNAPS and _settle(m, m.QUEUE[-1]) not in (None, False)


def test_a_webcam_meme_whose_still_is_gone_gives_its_points_back(memes):
    m, vr, wallet, _said = memes
    m._SETTINGS.update(webcam=True)
    vr.ask("meme", "twitch:1", "Fern", "Meme: Your Webcam", 300, id=m.CAM, top="a", bottom="b", snap="cam1", seed=1,
           mood="random", look="classic")
    assert wallet["twitch:1"] == 700
    vr.approve(vr.waiting()[-1]["n"])  # SprigCast was restarted: the still lived in memory only
    assert wallet["twitch:1"] == 1000 and not m.QUEUE


def test_meme_pictures_share_the_helpers_one_limit():
    from sprigcast import extension_link

    url = "data:image/webp;base64," + "A" * 11000
    throws = {f"my:T{i}": url for i in range(8)}
    memes = {f"my:M{i}": url for i in range(8)}
    text = extension_link.pictures_text(throws, memes)
    assert len(text) <= extension_link.MAX_PICTURES
    sent = json.loads(text)
    assert len(sent["throws"]) == 8 and 0 < len(sent["memes"]) < 8
    assert json.loads(extension_link.pictures_text(throws)) == {"throws": throws}


def test_a_viewer_can_leave_their_name_off(memes):
    """(user 2026-12-23 "give them the option add there name or not")"""
    m, vr, _wallet, said = memes
    assert m.split_credit("!meme anon moplet hi / there") == ("!meme moplet hi / there", False)
    assert m.split_credit("!meme moplet anon / there") == ("!meme moplet anon / there", True)  # only right after !meme
    m._LAST.clear()
    m.QUEUE.clear()
    m.from_viewer("twitch:1", "Fern", "c:moplet", "hi", "there", credit=False)
    row = [r for r in vr.waiting() if r.get("key") == "twitch:1"][-1]
    assert row["name"] == "Fern" and row["anon"] is True  # you still see who sent it
    assert m.show(row) and m.QUEUE[-1]["name"] == ""  # the meme doesn't
    m.CritterMemesSource._started(type("S", (), {"settings": dict(m._SETTINGS)})(), {"name": ""})
    assert said[-1] == "A new meme is on screen!"


def test_snap_the_streamer_takes_bits_and_a_no_saves_the_snap(memes, monkeypatch):
    """(user 2026-12-23 "make taking a pic of the streamer use bits"): Bits can't go back, so the snap is kept."""
    m, vr, wallet, _said = memes
    from sprigcast import acorn_extras, chat_extras, plugin_hooks

    pouch: dict = {}

    def add(key, item, n=1, name=""):
        mine = pouch.setdefault(key, {})
        mine[item] = mine.get(item, 0) + n

    def take(key, item):
        if pouch.get(key, {}).get(item, 0) < 1:
            return False
        pouch[key][item] -= 1
        return True

    monkeypatch.setattr(acorn_extras, "pouch", lambda key: dict(pouch.get(key, {})))
    monkeypatch.setattr(acorn_extras, "pouch_add", add)
    monkeypatch.setattr(acorn_extras, "pouch_take", take)
    monkeypatch.setattr(chat_extras, "on_break", lambda: False)
    on_air = [False]
    monkeypatch.setattr(plugin_hooks, "on_air_sources", lambda col: {"cam-1"} if on_air[0] else set())
    m._SETTINGS.update(webcam=True, snap_bits="100")
    api = _Api(True)
    assert m.menu(dict(m._SETTINGS))["snap_bits"] == 100
    assert "takes Bits" in m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=api)
    assert wallet["twitch:1"] == 1000 and not vr.waiting()  # no Leaves for a snap on Twitch
    told = m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=api, bits=100)  # webcam off stream
    assert "saved for next time" in told and pouch["twitch:1"]["snap"] == 1
    assert "Bits only pay" in m.from_viewer("twitch:1", "Fern", "c:moplet", "x", "y", bits=100)
    assert pouch["twitch:1"]["snap"] == 2
    assert m.from_viewer("twitch:1", "Fern", "c:moplet", "x", "y", saved=True) == "A saved snap is for Snap the Streamer."
    on_air[0] = True
    assert m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=api, saved=True).startswith("Sent!")
    assert pouch["twitch:1"]["snap"] == 1 and wallet["twitch:1"] == 1000
    row = vr.waiting()[-1]
    assert row["paid"] and row["cost"] == 0 and "saved snap" in row["what"]
    vr.decline(row["n"])
    assert pouch["twitch:1"]["snap"] == 2 and not m._SNAPS  # a no: the still goes, the snap stays theirs
    m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=api, bits=100)
    vr.approve(vr.waiting()[-1]["n"])
    assert pouch["twitch:1"]["snap"] == 2 and m.QUEUE  # a yes: shown, nothing saved
    # YouTube and Kick: Leaves, like any meme
    m._LAST.clear()
    assert m.from_viewer("youtube:1", "Fern", m.CAM, "me", "irl", place="youtube", api=api).startswith(("Sent!", "Not"))
    assert m.snap_bits({"snap_bits": "0"}) == 0 and m.snap_bits({"snap_bits": "7"}) == 100
    # the receipt has to match the Snap Price now; a saved snap needs one in the Pouch
    m._LAST.clear()
    waiting = len(vr.waiting())
    told = m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=api, bits=25)
    assert told.endswith("25 of 100 toward your next snap.") and pouch["twitch:1"]["snap_bits"] == 25
    assert pouch["twitch:1"]["snap"] == 2 and len(vr.waiting()) == waiting  # the price went up: not shown, kept
    told = m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=api, bits=50)
    assert "75 of 100" in told
    told = m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=api, bits=50)
    assert "made a saved snap" in told and pouch["twitch:1"]["snap"] == 3 and pouch["twitch:1"]["snap_bits"] == 25
    pouch["twitch:1"]["snap"] = 0
    assert m.from_viewer("twitch:1", "Fern", m.CAM, "me", "irl", api=api, saved=True) == "You don't have a saved snap."
    assert len(vr.waiting()) == waiting


def test_the_free_templates_are_free_small_and_can_be_captioned(memes):
    """(user 2026-12-23 "commercial free meme templates as well just the image")"""
    m, vr, _wallet, _said = memes
    rows = m.templates()
    assert len(rows) >= 13 and len({t["id"] for t in rows}) == len(rows)
    notice = (m.TEMPLATES / "NOTICE.txt").read_text("utf-8")
    ours = [t for t in rows if t["id"].startswith("critter-")]
    assert len(ours) == 6 and rows[:6] == ours  # our own critters' scenes, seen first (user 2026-12-23, 12-26)
    for t in ours:
        assert t["licence"] == "SprigCast's own" and f"{t['name']}: our own critters" in notice, t["id"]
    for t in rows[6:]:
        assert t["artist"] and t["name"], t["id"]
        assert t["licence"].startswith(("CC0", "Public domain")), t["id"]
        assert t["source"].startswith("https://commons.wikimedia.org/") and t["source"] in notice, t["id"]
    assert {p.stem for p in m.TEMPLATES.glob("*.webp")} == (
        {t["id"] for t in rows} | {Path(t["moves"]).stem for t in rows if t.get("moves")})  # none without its source
    assert sum(p.stat().st_size for p in m.TEMPLATES.glob("*.webp")) < 1536 * 1024  # (the extension's zip has them too)
    listed = m.menu(m._SETTINGS)["templates"]
    assert ["t:scream", "The Scream"] in listed and not m.menu({**m._SETTINGS, "templates": False})["templates"]
    assert m.from_viewer("twitch:1", "Fern", "t:scream", "when chat", "is right").startswith("Sent!")
    vr.approve(vr.waiting()[-1]["n"])
    assert _settle(m, m.QUEUE[-1]) not in (None, False)


def test_a_gif_plays_lightly_and_goes_on_the_wall_as_a_gif(memes, tmp_path):
    """(user 2026-12-23 "also gifs as well")"""
    from PIL import Image

    m, _vr, _wallet, _said = memes
    frames = [Image.new("RGB", (900, 700), (i * 4, 80, 160)) for i in range(60)]
    frames[0].save(tmp_path / "Dance.gif", save_all=True, append_images=frames[1:], duration=50, loop=0)
    (tmp_path / "Broken.gif").write_bytes(b"GIF89a nope")
    frames[0].save(tmp_path / "Still.gif")
    arts, held = m.moves(tmp_path / "Dance.gif")
    assert len(arts) == m.MOVES_MOST and abs(held * len(arts) - 3.0) < 0.01  # its own speed, fewer pictures
    assert max(arts[0].width(), arts[0].height()) <= m.CARD
    assert m.moves(tmp_path / "Broken.gif") == ([], 0.0) and m.moves(tmp_path / "Still.gif") == ([], 0.0)
    wall = tmp_path / "wall"
    m._SETTINGS.update(folder=str(tmp_path), wall=True, wall_folder=str(wall))
    leaf = m.CritterMemesSource("memes-1", dict(m._SETTINGS))
    assert m.show({"id": "my:Dance", "top": "me", "bottom": "live", "name": "Fern", "look": "classic", "seed": 1})
    row = m.QUEUE[-1]
    _settle(m, row)
    assert "cards" not in row  # nothing is kept for a meme that only waits
    leaf.video_frame()
    end = time.monotonic() + 10
    while not list(wall.glob("*.gif")) and time.monotonic() < end:
        time.sleep(0.05)
    assert len(row["cards"]) == m.MOVES_MOST
    with Image.open(next(wall.glob("* by Fern.gif"))) as saved:
        assert saved.n_frames > 10
    seen = set()
    for _ in range(12):
        leaf.video_frame()
        seen.add(leaf._last_key[1])
        time.sleep(0.05)
    assert len(seen) > 2  # it moves
    assert m.thumbnails(m._SETTINGS)["my:Dance"].startswith("data:image/")
    m._SETTINGS.update(wall=False)
    leaf.stop()


def test_a_template_can_have_a_moving_picture_of_its_own(memes, tmp_path, monkeypatch):
    """(user 2026-12-23 "also gifs as well") its still in the lists, its moving one on stream and in the preview."""
    from PIL import Image

    m, _vr, _wallet, _said = memes
    frames = [Image.new("RGB", (320, 320), (i * 20, 90, 120)) for i in range(12)]
    frames[0].save(tmp_path / "boat.webp")
    frames[0].save(tmp_path / "boat-alive.webp", save_all=True, append_images=frames[1:], duration=200, loop=0)
    row = {"id": "boat", "name": "Boat", "file": "boat.webp", "moves": "boat-alive.webp"}
    monkeypatch.setattr(m, "TEMPLATES", tmp_path)
    monkeypatch.setattr(m, "_TEMPLATES", [[row, {"id": "still", "name": "Still", "file": "boat.webp"}]])
    assert m.menu(m._SETTINGS)["templates"] == [["t:boat", "Boat", 1], ["t:still", "Still"]]
    assert m._file_of("t:boat", {}).name == "boat.webp" and m._file_of("t:still", {}, moving=True).name == "boat.webp"
    arts, held = m.moves(m._file_of("t:boat", {}, moving=True))
    assert len(arts) == 12 and abs(held * len(arts) - 2.4) < 0.01


def test_open_makes_your_own_folder_and_says_what_is_in_it(memes, tmp_path, monkeypatch):
    """(user 2026-12-23 "the folder option for streamers who want to add there own")"""
    from PIL import Image
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QLineEdit

    m, _vr, _wallet, _said = memes
    opened = []
    monkeypatch.setattr(m, "_pictures_dir", lambda: tmp_path)
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()))
    dialog = SimpleNamespace(fields={"folder": QLineEdit()}, _show_rows=lambda: None)
    assert "Open Makes One" in m._folder_words({"folder": ""})
    m._open_folder(dialog)
    folder = dialog.fields["folder"].text()
    assert Path(folder).is_dir() and Path(opened[0]) == Path(folder)
    assert "Drop Pictures" in m._folder_words({"folder": folder})
    Image.new("RGB", (40, 40)).save(Path(folder) / "My Cat.png")
    assert m._folder_words({"folder": folder}).startswith("1 Picture Ready")
    assert ["my:My Cat", "My Cat"] in m.pictures({**m._SETTINGS, "folder": folder})
    assert "Isn't There" in m._folder_words({"folder": folder + "x"})


def test_its_settings_follow_the_shared_pop_up():
    """User 2026-12-27 (Petal's rule for every plugin's pop-up): step 1 is Quick Start with only what gets memes going;
    every setting keeps exactly one place, no label carries a hint in brackets, and long steps name their panels."""
    from sprigcast.app import plugin_steps

    cls = _plugin("critter_memes").CritterMemesSource
    plan = plugin_steps.plan(cls, list(cls.defaults))
    assert [title for title, _keys in plan] == ["Quick Start", "Sending", "Pictures", "On Screen", "Pick a Look"]
    assert plan[0][1] == ["chat", "ask_first"]
    placed = [k for _title, keys in plan for k in keys]
    assert sorted(placed) == sorted(cls.defaults) and len(set(placed)) == len(placed)
    assert not any("(" in label for label in cls.labels.values()) and not getattr(cls, "hints", None)
    assert set(cls.step_bars) <= set(placed) and set(cls.step_tabs) == {title for title, _keys in plan}
