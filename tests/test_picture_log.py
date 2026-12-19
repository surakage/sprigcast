"""The picture lines (output/picture_log.py) and Garden Check's soft capture card: Mikedog151 (2026-12-16) streamed
720p30 at 5,000 kbps and it still wasn't "crystal clear compared to OBS"; his capture card was read at 640x480."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from sprigcast.core.scene import (
    Canvas,
    Scene,
    SceneCollection,
    SceneItem,
    SourceConfig,
)
from sprigcast.output import picture_log


def test_x264_ultrafast_names_what_obs_keeps():
    line = picture_log.encoder_line("Twitch", "libx264", {"preset": "ultrafast", "profile": "high", "maxrate": "5000k"},
                                    (1280, 720), (1280, 720), 30, 5000, 0, 2, "cbr")
    assert line.startswith("picture: Twitch sends 1280x720 at 30 fps (the canvas's own size) on 5000 kbps (0.181")
    assert "preset ultrafast" in line and "maxrate" not in line
    assert "x264 preset ultrafast (OBS: veryfast): no deblocking" in line
    assert "carries" not in line  # 5,000 kbps is plenty for 720p30


def test_veryfast_with_a_shrunk_canvas_is_no_softer_than_obs():
    line = picture_log.encoder_line("Kick", "libx264", {"preset": "veryfast"}, (1920, 1080), (1280, 720), 60, 6000,
                                    0, 2, "cbr", "bicubic")
    assert "from the 1920x1080 canvas (shrunk 1.5x, bicubic)" in line
    assert line.endswith("nothing softer than OBS's defaults")


def test_too_little_bitrate_says_what_carries_the_size():
    line = picture_log.encoder_line("Twitch", "h264_amf", {"quality": "speed", "usage": "transcoding"},
                                    (1920, 1080), (1920, 1080), 60, 2400, 0, 2, "cbr")
    assert "kbps carries 1080p60 cleanly" in line and "AMF quality speed (OBS: quality)" in line


def _garden(card_w=640, card_h=480):
    card = SourceConfig(id="card", kind="camera", name="Game", settings={"name": "fifine Video Capture",
                                                                       "width": card_w, "height": card_h})
    cam = SourceConfig(id="cam", kind="camera", name="Face", settings={"name": "USB Camera", "width": 640,
                                                                      "height": 480})
    # Fitted to the canvas as SprigCast does: stretched to fill (bounds), the camera a small corner
    full = SceneItem(source="card", bounds="stretch", bounds_size=(1280.0, 720.0))
    corner = SceneItem(source="cam", scale=0.4)
    return SceneCollection(canvases=[Canvas(id="horizontal", width=1280, height=720, fps=30)],
                           sources=[card, cam], scenes=[Scene(id="s1", name="Gaming", canvas="horizontal",
                                                              items=[full, corner])],
                           active_scenes={"horizontal": "s1"})


def test_a_small_capture_card_on_a_bigger_canvas_is_named_soft_and_stretched():
    garden = _garden()
    soft = picture_log.soft_leaves(picture_log.flat_items(garden, garden.scenes[0]),
                                   {"card": (640, 480), "cam": (640, 480)}, {"card": "Game", "cam": "Face"},
                                   (1280, 720), (1280, 720))
    assert len(soft) == 1
    words = soft[0][1]
    assert words.startswith("Game gives 640x480, drawn 1280x720 in the picture sent (2x bigger: soft)")
    assert "stretched 1.33 to 1.78" in words
    line = picture_log.leaves_line("horizontal", "Gaming", soft)
    assert line.startswith("picture leaves: horizontal (Gaming): Game gives 640x480")


def test_leaves_at_their_own_size_say_so():
    assert picture_log.leaves_line("horizontal", "Gaming", []).endswith("drawn at or under its own size")


def test_garden_check_names_the_soft_capture_card():
    pytest.importorskip("PySide6.QtWidgets")
    from sprigcast.app.doctor import Checkup, _undersized_cards

    found = _undersized_cards(Checkup(collection=_garden(), has_key=lambda ref: True))
    said = ("Game is read at 640 x 480 but filled into a 1280 x 720 picture, so it looks soft and smeared: set its "
            "Size to 1280 x 720 or 1920 x 1080.")
    assert [f.text for f in found] == [said]
    assert _undersized_cards(Checkup(collection=_garden(1920, 1080), has_key=lambda ref: True)) == []


def test_a_bigger_canvas_takes_its_small_capture_card_along():
    from sprigcast.sources.camera import grow_small_cards, small_cards

    garden = _garden()
    canvas = garden.canvases[0]
    assert [s.id for s in small_cards(garden, canvas)] == ["card"]  # the webcam isn't a capture card
    assert grow_small_cards(garden, canvas) == ["card"]
    card = garden.source("card")
    assert (card.settings["width"], card.settings["height"]) == (1280, 720)
    assert grow_small_cards(garden, canvas) == []
    custom = _garden()
    custom.source("card").settings["capture_mode"] = "custom"  # a device mode picked by hand stays
    assert small_cards(custom, custom.canvases[0]) == []


def test_garden_check_offers_the_size_in_one_click():
    pytest.importorskip("PySide6.QtWidgets")
    from sprigcast.app.doctor import Checkup, _undersized_cards

    changed = []
    found = _undersized_cards(Checkup(collection=_garden(), has_key=lambda ref: True,
                                      set_source=lambda sid, changes: changed.append((sid, changes))))
    words, run = found[0].act
    assert words == "Use 1280 x 720"
    run()
    assert changed == [("card", {"width": 1280, "height": 720})]


def test_a_new_card_size_keeps_each_leafs_box():
    """Mike (12-16): 640x480 -> 1280x720 and the game, scaled 2x to fill, came out twice the canvas."""
    from sprigcast.sources.camera import keep_leaf_boxes

    garden = _garden()
    scene = garden.scenes[0]
    scene.items.append(SceneItem(source="card", scale=2.0, crop=(10, 0, 10, 0)))  # 2x of 640 wide: the canvas
    stretched = SceneItem(source="card", scale=2.0, scale_y=1.5)  # pulled to 1280x720 by hand
    scene.items.append(stretched)
    assert keep_leaf_boxes(garden, "card", (640, 480), (1280, 720)) == 3
    plain = scene.items[2]
    assert plain.scale == 1.0 and plain.scale_y is None and plain.crop == (20, 0, 20, 0)
    assert plain.drawn_size((1280, 720))[0] == 1240.0  # the same width as before: (640 - 20) x 2
    assert stretched.drawn_size((1280, 720)) == (1280.0, 720.0)
    assert scene.items[0].bounds_size == (1280.0, 720.0)  # a box with bounds keeps its own
    assert keep_leaf_boxes(garden, "card", (1280, 720), (1280, 720)) == 0


def _sprig_garden():
    """The real garden (Dew, build 18): the capture card sits in a sprig placed in the bloom at scale 3."""
    from sprigcast.core.scene import PART_KIND

    garden = _garden()
    card = garden.scenes[0].items[0]
    card.bounds, card.bounds_size = None, None
    sprig = Scene(id="p1", name="Game Sprig", canvas="horizontal", kind="part", items=[card])
    placed = SourceConfig(id="part-src-53", kind=PART_KIND, name="Game Sprig", settings={"scene": "p1"})
    garden.sources.append(placed)
    garden.scenes[0].items = [SceneItem(source="part-src-53", scale=3.0)]
    garden.scenes.append(sprig)
    return garden


def test_a_capture_card_inside_a_sprig_is_found():
    garden = _sprig_garden()
    flat = picture_log.flat_items(garden, garden.scenes[0])
    assert [(i.source, k) for i, k in flat] == [("card", 3.0)]


def test_garden_check_names_a_card_inside_a_sprig_and_doesnt_ask_for_less():
    pytest.importorskip("PySide6.QtWidgets")
    from sprigcast.app import doctor

    c = doctor.Checkup(collection=_sprig_garden(), has_key=lambda ref: True)
    c.camera_sizes = {"card": ((2560, 1440), (640, 480))}  # the console sends 1440p; the card is read at 640x480
    small = set()
    assert [f.text.split(" is read")[0] for f in doctor._undersized_cards(c, small)] == ["Game"]
    assert small == {"card"} and doctor._oversized(c, small) == []
