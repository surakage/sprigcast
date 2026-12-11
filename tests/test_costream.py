"""Co-Stream (user 2026-12-11): one bloom for two people, both screens on top, both cameras below."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from test_guest import ROOM, opener_for  # noqa: E402

from sprigcast.app import costream, guest  # noqa: E402
from sprigcast.core.scene import PART_KIND, Canvas, SceneCollection, SourceConfig  # noqa: E402

app = QApplication.instance() or QApplication([])


def _garden(**more) -> SceneCollection:
    collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    collection.sources += [
        SourceConfig(id="cam", kind="camera", name="Facecam", settings={"name": "Facecam MK.2", "path": "p1",
                                                                       "width": 1920, "height": 1080}),
        SourceConfig(id="game", kind="game_capture", name="Game", settings={"width": 1920, "height": 1080}),
        *more.get("extra", []),
    ]
    return collection


def _sprig(collection, bloom):
    placement = next(c for c in collection.sources if c.kind == PART_KIND and c.id == bloom.items[0].source)
    return next(s for s in collection.scenes if s.id == placement.settings["scene"])


def _box(collection, item):
    size = costream._size(collection.source(item.source), (1280, 720))
    w, h = item.box_size(size) if hasattr(item, "box_size") else (0, 0)
    return item.x, item.y, w, h


def test_partner_here_gets_their_camera_mic_and_console_next_to_yours():
    collection = _garden()
    bloom = costream.make_bloom(collection, "here", camera=("C920", "p2"), mic="Mic 2",
                                capture=("Elgato HD60 X", "p3"))
    sprig = _sprig(collection, bloom)
    by_name = {collection.source(i.source).name: i for i in sprig.items}
    assert bloom.name == "Co-Stream" and bloom.canvas == "horizontal"
    for name in ("Facecam", "Game", "Partner Camera", "Console", "Your Name", "Partner Name"):
        assert name in by_name, name
    assert by_name["Game"].y < by_name["Facecam"].y and by_name["Console"].y < by_name["Partner Camera"].y  # screens on top
    assert by_name["Game"].x < by_name["Console"].x and by_name["Facecam"].x < by_name["Partner Camera"].x
    console = collection.source(by_name["Console"].source)
    assert console.kind == "camera" and console.settings["name"] == "Elgato HD60 X"
    mic = next(c for c in collection.sources if c.kind == "audio_input")
    assert mic.settings["device"] == "Mic 2" and mic.name == "Partner Mic"  # its own strip in Sound
    shared = {collection.source(i.source).name for i in sprig.items if collection.source(i.source).kind == PART_KIND}
    assert {"Chat Box", "Socials Bar", "Alerts"} <= shared
    again = costream.make_bloom(collection, "here", camera=("C920", "p2"), mic="Mic 2")
    assert again.name == "Co-Stream 2"
    assert len([c for c in collection.sources if c.kind == "audio_input"]) == 1  # the same mic is kept, not doubled
    assert len([c for c in collection.sources if c.settings.get("name") == "C920"]) == 1


def test_nothing_picked_leaves_labelled_spots():
    collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1280, height=720)])
    sprig = _sprig(collection, costream.make_bloom(collection, "here"))
    names = {collection.source(i.source).name for i in sprig.items}
    assert {"Your Screen Spot", "Your Camera Spot", "Partner Screen Spot", "Partner Camera Spot"} <= names


def test_an_existing_capture_card_is_the_partners_screen():
    card = SourceConfig(id="card", kind="camera", name="HD60", settings={"name": "Elgato HD60 X", "path": "p3"})
    collection = _garden(extra=[card])
    sprig = _sprig(collection, costream.make_bloom(collection, "here"))
    assert "card" in {i.source for i in sprig.items}
    assert costream.your_camera(collection).id == "cam"  # the capture card is never "your camera"


def test_partner_by_link_gets_two_leaves_cut_from_one_page():
    collection = _garden()
    session = guest.new_link(opener=opener_for({("POST", "/v1/rooms"): (ROOM, 200)}))
    bloom = costream.make_bloom(collection, "link", session=session)
    sprig = _sprig(collection, bloom)
    leaves = [c for c in collection.sources if guest.is_guest(c)]
    assert len(leaves) == 1  # one page, one call
    page = leaves[0]
    assert page.settings["url"].endswith(".2") and (page.settings["width"], page.settings["height"]) == (1280, 1440)
    camera, screen = [i for i in sprig.items if i.source == page.id]
    assert camera.crop[3] >= 720 and screen.crop == (0, 720, 0, 0)  # top half, bottom half
    assert screen.y < camera.y
    assert guest.remove_leaves(collection, session.room) == [page.id]
    assert not [i for i in sprig.items if i.source == page.id]


def test_wrong_asks_say_why():
    collection = _garden()
    with pytest.raises(costream.CoStreamError):
        costream.make_bloom(collection, "nowhere")
    with pytest.raises(costream.CoStreamError):
        costream.make_bloom(collection, "link")
    with pytest.raises(costream.CoStreamError):
        costream.make_bloom(collection, "here", camera=("Facecam MK.2", "p1"))  # that's your own camera
    tall = SceneCollection(canvases=[Canvas(id="vertical", width=1080, height=1920)])
    with pytest.raises(costream.CoStreamError):
        costream.make_bloom(tall, "here")


def test_guest_state_says_what_the_guest_shares():
    session = guest.Session(room=ROOM["room"], key=ROOM["key"], guest_url="", host_url="")
    body = {"state": "connected", "guest": "Jamie", "here": True, "camera": True, "mic": True, "screen": True}
    out = guest.state(session, opener=opener_for({("GET", f"/v1/rooms/{ROOM['room']}"): (body, 200)}))
    assert (out["camera"], out["mic"], out["screen"]) == (True, True, True)


def test_nothing_covers_the_screens():
    """Layout rule (user 2026-12-08): overlay cards never cover gameplay."""
    collection = _garden()
    canvas = collection.canvas("horizontal")
    sprig = _sprig(collection, costream.make_bloom(collection, "here", capture=("Elgato HD60 X", "p3")))
    screens_bottom = (costream.SCREEN_1[1] + costream.SCREEN_1[3]) * canvas.height
    for item in sprig.items:
        if collection.source(item.source).kind == PART_KIND:
            assert item.y >= screens_bottom, collection.source(item.source).name


def test_an_open_guest_link_is_reused_and_split_in_two():
    """Bramble's Guest Link card: the link is open (its leaf in a bloom) when Make Co-Stream Bloom is pressed."""
    collection = _garden()
    from sprigcast.core.scene import Scene

    talk = Scene(id="talk", name="Talking", canvas="horizontal")
    collection.scenes.append(talk)
    session = guest.start(collection, talk, opener=opener_for({("POST", "/v1/rooms"): (ROOM, 200)}))
    bloom = costream.make_bloom(collection, "link", session=session)
    leaves = [c for c in collection.sources if guest.is_guest(c)]
    assert [c.id for c in leaves] == [session.source_id]  # still one page, one call
    assert leaves[0].settings["url"].endswith(".2") and leaves[0].settings["height"] == 1440
    assert talk.items[0].crop[3] == 720  # where it already was: still just the camera (top half)
    assert len([i for i in _sprig(collection, bloom).items if i.source == session.source_id]) == 2
