"""Doodle Patch 1 (user 2026-12-24: viewers draw in the Twitch extension, "yes and bits for sure if possible",
"replace small corner bits with points and the rest bits"). Twitch's rules: Bits pay for a showing SprigCast sets
out, never the picture (6.2.8), and every picture waits for the streamer's yes (7.2). Bits are never lost."""

import base64
import time

import pytest

pytest.importorskip("PySide6.QtWidgets")

from test_extension_plugins import _plugin, _put_away, requests  # noqa: E402,F401 (shared fixtures)


@pytest.fixture
def doodles(requests, monkeypatch):  # noqa: F811
    vr, wallet, said = requests
    d = _plugin("doodle_patch")
    from sprigcast import acorn_extras

    acorn_extras.forget()
    with d._LOCK:
        d.QUEUE.clear()
        d._NOW.clear()
        d._PICS.clear()
    d._LAST.clear()
    d._ON.clear()
    d._ON.add("doodles-1")
    d._SETTINGS.clear()
    d._SETTINGS.update({**d.DoodlePatchSource.defaults, "corner_cost": 300})
    yield d, vr, wallet, said, acorn_extras
    d._ON.clear()
    acorn_extras.forget()


def _url(image, kind="PNG") -> str:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice

    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, kind)
    return f"data:image/{kind.lower()};base64," + base64.b64encode(bytes(data)).decode()


def _settle(row, timeout=10.0):
    end = time.monotonic() + timeout
    while row.get("card") is None and time.monotonic() < end:
        time.sleep(0.02)
    return row["card"]


def test_a_small_corner_takes_points_waits_for_a_yes_and_a_no_gives_them_back(doodles):
    d, vr, wallet, said, _pouch = doodles
    drawing = _url(d.sample_drawing())
    assert d.from_viewer("twitch:1", "Fern", "corner", drawing, now=100.0) == "Sent! It shows once the streamer says yes."
    assert wallet["twitch:1"] == 700 and not d.QUEUE  # nothing shows before the yes
    row = vr.waiting()[0]
    assert row["kind"] == "drawing" and row["style"] == "corner" and "picture" not in str(row)  # never written to disk
    assert d.preview(row, 160).width() == 160
    assert "another Small Corner in" in d.from_viewer("twitch:1", "Fern", "corner", drawing, now=110.0)
    vr.decline(row["n"])
    assert wallet["twitch:1"] == 1000 and not d._PICS  # a no throws the drawing away
    d.from_viewer("twitch:1", "Fern", "corner", drawing, now=200.0)
    vr.approve(vr.waiting()[0]["n"])
    assert wallet["twitch:1"] == 700 and d.QUEUE
    card = _settle(d.QUEUE[-1])
    assert card and card.width() == d.STYLES["corner"][2]


def test_bits_pay_only_for_a_big_card_or_spotlight_and_are_never_lost(doodles):
    d, vr, wallet, _said, pouch = doodles
    drawing = _url(d.sample_drawing(), "WEBP")
    assert d.from_viewer("twitch:2", "Moss", "card", drawing) == "A Big Card is for Bits."
    told = d.from_viewer("twitch:2", "Moss", "corner", drawing, bits=250)
    assert "Small Corner is for points" in told and pouch.pouch("twitch:2") == {"draw:card": 1}  # kept, not lost
    assert d.from_viewer("twitch:2", "Moss", "spotlight", drawing, bits=500).startswith("Sent!")
    row = vr.waiting()[0]
    assert row["paid"] and row["cost"] == 0 and wallet["twitch:2"] == 50  # Bits: no points taken
    vr.decline(row["n"])
    assert pouch.pouch("twitch:2") == {"draw:card": 1, "draw:spotlight": 1}  # a no saves the turn
    assert d.from_viewer("twitch:2", "Moss", "spotlight", drawing, saved=True).startswith("Sent!")
    assert pouch.pouch("twitch:2") == {"draw:card": 1}
    d._ON.clear()  # SprigCast lost it (closed, or the plugin taken off) before the yes: the turn comes back
    vr.approve(vr.waiting()[0]["n"])
    assert pouch.pouch("twitch:2") == {"draw:card": 1, "draw:spotlight": 1}
    assert d.from_viewer("twitch:2", "Moss", "spotlight", drawing, saved=True, bits=0).endswith("still yours.")


def test_a_drawing_that_isnt_a_picture_or_is_blank_never_waits(doodles):
    d, vr, _wallet, _said, pouch = doodles
    from PySide6.QtGui import QImage

    white = QImage(480, 270, QImage.Format.Format_ARGB32)
    white.fill(0xFFFFFFFF)
    assert d.from_viewer("twitch:1", "Fern", "corner", _url(white)) == "Draw something first."
    assert "couldn't be read" in d.from_viewer("twitch:1", "Fern", "corner", "data:image/png;base64,AAAA")
    assert "couldn't be read" in d.from_viewer("twitch:1", "Fern", "corner", "https://example.com/a.png")
    huge = QImage(2000, 1200, QImage.Format.Format_ARGB32)
    huge.fill(0xFF112233)
    assert "couldn't be read" in d.from_viewer("twitch:1", "Fern", "corner", _url(huge))
    told = d.from_viewer("twitch:2", "Moss", "card", "data:image/png;base64,AAAA", bits=250)
    assert "Thanks for the 250 Bits" in told and pouch.pouch("twitch:2") == {"draw:card": 1}
    assert not vr.waiting() and not d._PICS


def test_the_extension_act_and_a_paid_drawing_with_the_plugin_off(doodles, monkeypatch):
    d, vr, _wallet, _said, pouch = doodles
    from sprigcast import extension_acts

    monkeypatch.setattr(extension_acts, "_loaded", lambda part: d if part == "doodle_patch" else None)
    act = {"user": "1", "name": "Fern", "kind": "drawing", "style": "corner", "picture": _url(d.sample_drawing())}
    assert extension_acts.handle([act], {"doodle_patch": {}}) == {"1": "Sent! It shows once the streamer says yes."}
    paid = {"user": "3", "name": "Bram", "kind": "drawing", "style": "spotlight", "bits": 500, "id": "x" * 16}
    told = extension_acts.handle([paid], {})  # Doodle Patch isn't in the garden
    assert "saved" in told["3"] and pouch.pouch("twitch:3") == {"draw:spotlight": 1}
    assert extension_acts.kept_all([{**paid, "user": "4"}])["4"].startswith("Thanks for the 500 Bits")
    assert pouch.pouch("twitch:4") == {"draw:spotlight": 1}


def test_the_draw_page_gets_its_prices_and_the_card_fits_the_longest_name(doodles):
    d, _vr, _wallet, _said, _pouch = doodles
    assert d.extension_view({"corner_cost": 0, "card_bits": "100", "spotlight_bits": "0"}) == \
        {"corner": 0, "card": 100, "spotlight": 0, "wait": 60}
    assert d.price({"card_bits": "999"}, "card") == 0  # (user 12-27 card) only the set list, each a draw product
    assert d.price({"card_bits": "1500"}, "card") == 1500 and d.price({"card_on": False}, "card") == 0
    long = "W" * 25
    for style in d.STYLES:
        card = d.make(d.sample_drawing(), long, style, 500 if style != "corner" else 0)
        assert card.width() == d.STYLES[style][2] and card.height() < 1080
        x, y = d.spot(d._SETTINGS, style, card.width(), card.height())
        assert 0 <= x and x + card.width() <= d.W and 0 <= y and y + card.height() <= d.H


def test_the_leaf_shows_a_drawing_in_turn_and_take_down_clears_it(doodles):
    d, vr, _wallet, said, _pouch = doodles
    source = d.DoodlePatchSource("doodles-2", {})
    try:
        assert source.simulate("twitch:card")
        _settle(d.QUEUE[-1])
        frame = source.video_frame()
        assert frame is not None and d.showing() and not said  # (Dew 12-31) a Preview never reaches the real chat
        assert d.take_down() and not d.showing()
        with d._LOCK:
            d._PICS["real"] = d._small(d.sample_drawing())
        assert d.show({"pic": "real", "style": "card", "name": "Fern", "bits": 250})
        _settle(d.QUEUE[-1])
        source.video_frame()
        assert said == ["Fern's drawing is on screen!"]  # a viewer's is still said
        assert d.take_down()
        assert source.video_frame() is not None  # the clear frame
        assert source.read_block(256).shape == (256, 2)
        assert d.DoodlePatchSource.sample({}).width() > 0
    finally:
        source.stop()


def test_its_settings_follow_the_shared_pop_up():
    """User 2026-12-27 (the shared plugin pop-up, Petal's rules; "prices should be editable to add your own", "having
    off makes no sense", no sliders): Quick Start holds each way to show as a switch and its price (points typed, Bits from the set list) (Doodle Patch
    has no chat places or command), then On Stream (two panels, Drawings and Sounds); no slider, no "Off" in a box;
    every setting has one place."""
    from PySide6.QtWidgets import QApplication, QSlider

    from sprigcast.app import plugin_steps
    from sprigcast.app.settings_dialog import SettingsDialog

    QApplication.instance() or QApplication([])
    cls = _plugin("doodle_patch").DoodlePatchSource
    steps = dict(plugin_steps.plan(cls, list(cls.defaults)))
    assert list(steps) == ["Quick Start", "On Stream"]
    assert cls.step_bars == {"corner_on": "Small Corner", "card_on": "Big Card", "spotlight_on": "Spotlight",
                             "corner": "Drawings", "sound": "Sounds"} and steps["On Stream"][0] == "corner"
    assert steps["Quick Start"] == ["corner_on", "corner_cost", "card_on", "card_bits", "spotlight_on", "spotlight_bits"]
    assert sorted(k for keys in steps.values() for k in keys) == sorted(cls.defaults)
    assert not getattr(cls, "hints", None) and not any("(" in words for words in cls.labels.values())
    dialog = SettingsDialog("Doodle Patch", dict(cls.defaults), {**cls.defaults, "card_bits": "1500"}, None, cls=cls)
    assert not dialog.findChildren(QSlider)
    pick = dialog.fields["card_bits"]
    assert pick.count() == 16 and pick.currentText() == "1,500 Bits"
    assert dialog.values()["card_bits"] == "1500"
    dialog.close()


def test_the_settings_test_plays_the_card_picked(doodles):
    """(Dew, build 15) "A Small Corner" showed the Big Card. Each pick plays its own card where it lands, its time
    running down, and nothing goes in line, on screen or in chat."""
    d, *_ = doodles
    cls = d.DoodlePatchSource
    widths = []
    for style in ("corner", "card", "spotlight"):
        film = cls.film({"corner": "top_left"}, f"twitch:{style}")
        assert film.steady and film.seconds == d.FILM_S
        picture = film.picture(2.0)
        assert (picture.width(), picture.height()) == (480, 270)
        drawn_at = [x for x in range(3, picture.width() - 3) if picture.pixelColor(x, 135 if style == "spotlight" else 40).alpha()]
        widths.append(len(drawn_at))
        assert picture.pixelColor(1, 200).alpha()  # the canvas's edge
        assert (drawn_at[0] < 15) == (style != "spotlight")
        assert film.picture(1.0) != film.picture(3.0)  # the time bar
        assert (film.sound() is None) == (style == "corner")
        assert cls.film({"sound": False}, f"twitch:{style}").sound() is None
    assert widths[0] < widths[1] < widths[2]
    assert cls.film({}, "twitch:nothing") is None
    assert not d.QUEUE and not d.showing()


def test_a_long_line_waits_as_small_drawings_not_made_cards(doodles):
    """Each made card takes about 2 MB; a whole line of them was kept (long run of builds 17 and 18, 2027-01-02)."""
    d, _vr, _wallet, _said, _pouch = doodles
    source = d.DoodlePatchSource("doodles-3", {})
    try:
        for _ in range(8):
            assert source.simulate("twitch:corner")
        for row in list(d.QUEUE)[:d.READY_MOST]:
            assert _settle(row)
        assert [row["card"] is not None for row in d.QUEUE] == [True] * d.READY_MOST + [False] * (8 - d.READY_MOST)
        for left in range(7, -1, -1):  # each still comes in turn
            _settle(d.QUEUE[0])
            source.video_frame()
            assert d.showing() and len(d.QUEUE) == left
            d._NOW.clear()
    finally:
        source.stop()


def test_a_waiting_drawing_is_packed_small_and_comes_back_whole(doodles):
    """(Oak, build 19's long run) each waiting drawing held half a MB until its turn."""
    d = doodles[0]
    image = d.sample_drawing()
    packed = d._small(image)
    assert len(packed) < image.sizeInBytes() / 20
    assert d._whole(packed) == image
