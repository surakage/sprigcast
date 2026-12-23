"""(user 2026-12-20) Alerts as Streamlabs lays them out: a picture and big outlined words in a layout or by X and Y,
moving scenes, text styles and animations, and Exact Bits alerts. Nothing is ever drawn outside the box."""

import sys

import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core import painted
from sprigcast.core.source import create_source
from sprigcast.events import StreamEvent

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def st():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.core import alert_stage

    return alert_stage


@pytest.fixture
def al(tmp_path, monkeypatch, st):
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "alerts")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_alerts"]
    module._PAUSED[0] = False
    module.ready_place = module.AlertsSource._ready_place
    monkeypatch.setattr(module.AlertsSource, "_ready_place", lambda self, showing, now: True)  # (tested on its own)
    yield module
    module._WALLS.clear()
    plugin_store.remove(tmp_path / "plugins", "alerts")


def ev(kind, **kw):
    return StreamEvent(kind, "twitch", **{"user": "Fern", "user_id": "1", **kw})


def _picture(w=240, h=360):
    pixels = np.zeros((h, w, 4), dtype=np.uint8)
    pixels[...] = (40, 200, 250, 255)  # premultiplied BGRA, solid
    return pixels


def _pixels(image):
    from PySide6.QtGui import QImage

    image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    w, h = image.width(), image.height()
    return np.frombuffer(image.constBits(), np.uint8).reshape(h, image.bytesPerLine())[:, :w * 4].reshape(h, w, 4)


def _touches_edge(image) -> int:
    """How many pixels in the box's outer 2 px rim have anything drawn: a part cut by the box would."""
    a = _pixels(image)[..., 3]
    return int((a[:2] > 8).sum() + (a[-2:] > 8).sum() + (a[:, :2] > 8).sum() + (a[:, -2:] > 8).sum())


LONG = ("xX_SuperLongTwitchName_Xx just gifted 50 subs to the whole community!",
        "a long message from a viewer that goes on and on, to see it wrap and fit inside the box")


@pytest.mark.parametrize("scene", ["", "Sunny Beach", "Snowy Pines", "Firefly Canopy", "Falling Leaves",
                                   "Confetti Party", "Starry Night"])
def test_nothing_is_drawn_outside_the_box(st, scene):
    """(user 2026-12-20 "make sure nothing is clipping or showing outside the box") every layout, animation and
    a long name and message, at the start, midway (moving most) and at the end, with and without a picture."""
    anims = ("pop", "bounce", "wiggle", "pulse", "wave")
    turn = 0
    for layout in ("over", "above", "below", "left", "manual"):
        for big, small in (("Fern followed!", ""), LONG):
            for picture in (_picture(), _picture(700, 300), None):
                for xy in (0, 100):
                    turn += 1
                    anim = anims[turn % len(anims)]  # each animation, in turn, through the rest
                    setup = st.Setup(layout=layout, scene=scene, text_anim=anim, comes="zoom",
                                     picture_x=xy, picture_y=xy, text_x=100 - xy, text_y=xy,
                                     text_size=200 if small else 100)
                    size = (picture.shape[1], picture.shape[0]) if picture is not None else None
                    plan = st.plan(setup, size, big, small, "New Follower")
                    reach = st.SCENES[scene].reach if scene in st.SCENES else None
                    # (user 2026-12-21) a scene's stage is cut to its banner and what it draws past it
                    if reach:
                        assert plan[0].w == st.BANNER[2] + reach[0] + reach[2]
                    else:
                        assert plan[0].w <= st.STAGE_W + 2 * st.PAD
                    if plan[0].picture:  # (user 2026-12-22) right to the box's edges, never past them
                        x, y, w, h = plan[0].picture
                        assert x >= 0 and y >= 0 and x + w <= plan[0].w and y + h <= plan[0].h
                    for gone in (0.3, 1.1, 2.6):
                        image = st.paint(setup, plan, picture if reach else None, big, small, "New Follower", gone, 8.0)
                        assert _touches_edge(image) == 0, (scene, layout, anim, big[:5], xy, gone)


def test_the_words_fit_their_room_smaller_then_on_two_lines(st):
    style = st.TEXT_STYLES["Sunny"]
    short = st.fit_words("Fern followed!", "", style, "", 1.0, 860)
    assert short.lines == ["Fern followed!"] and short.px == st.BIG_PX
    long = st.fit_words(LONG[0], LONG[1], style, "", 1.0, 400)
    assert len(long.lines) <= 2 and len(long.small) <= 2 and long.w <= 400
    assert long.px < st.BIG_PX


def test_the_layouts_put_the_parts_where_they_say(st):
    pic = (240.0, 360.0)
    above, _ = st.plan(st.Setup(layout="above"), pic, "Fern followed!", "")
    assert above.picture[1] < above.words[1]  # the picture's top above the words' top
    below, _ = st.plan(st.Setup(layout="below"), pic, "Fern followed!", "")
    assert below.words[1] < below.picture[1]
    left, _ = st.plan(st.Setup(layout="left"), pic, "Fern followed!", "")
    assert left.picture[0] + left.picture[2] < left.words[0]
    over, _ = st.plan(st.Setup(layout="over"), pic, "Fern followed!", "")
    assert over.h == pic[1]
    corner, _ = st.plan(st.Setup(layout="manual", picture_x=0, picture_y=0), pic, "Fern followed!", "")
    assert corner.picture[:2] == (0, 0)
    scene, _ = st.plan(st.Setup(scene="Sunny Beach"), pic, "Fern followed!", "", "New Follower")
    bx, by, bw, bh = scene.banner
    x, y, w, h = scene.picture
    assert bx <= x and x + w <= bx + bw and by <= y and y + h <= by + bh


def test_a_still_stage_is_not_drawn_again(st):
    setup = st.Setup(text_anim="pop")
    assert st.moving(setup, False, 0.1, 8) and not st.moving(setup, False, 3.0, 8)
    assert st.moving(setup, False, 7.9, 8)  # going out
    assert st.moving(st.Setup(scene="Snowy Pines"), False, 3.0, 8)
    assert st.moving(st.Setup(text_anim="bounce"), False, 3.0, 8)


def test_text_styles_are_a_starting_point(st):
    setup = st.Setup(scene="Snowy Pines")
    assert setup.style() is st.TEXT_STYLES["Snow"]  # Match the Scene
    assert st.Setup(scene="Snowy Pines", text_style="Neon").style() is st.TEXT_STYLES["Neon"]
    assert st.Setup().style() is st.TEXT_STYLES["Sunny"]
    image = st.paint(st.Setup(text_fill="#ff0000", text_edge="#00ff00", text_anim="none", comes="none"),
                     st.plan(st.Setup(), None, "WWWW", ""), None, "WWWW", "", "", 1.0, 8)
    a = _pixels(image)
    reds = ((a[..., 2] > 200) & (a[..., 1] < 60)).sum()
    greens = ((a[..., 1] > 200) & (a[..., 2] < 60)).sum()
    assert reds > 100 and greens > 100  # their own colour and outline over the style's


def test_outline_size_thins_thickens_or_drops_the_stroke(st):
    """(user 2026-12-20 "ability to adjust the outline size like the stroke") a % of the style's own outline."""
    def greens(size):
        setup = st.Setup(text_fill="#ff0000", text_edge="#00ff00", text_edge_size=size, text_anim="none",
                         comes="none")
        a = _pixels(st.paint(setup, st.plan(setup, None, "WWWW", ""), None, "WWWW", "", "", 1.0, 8))
        return ((a[..., 1] > 200) & (a[..., 2] < 60)).sum()

    none, thin, usual, thick = greens(0), greens(50), greens(100), greens(st.EDGE_MOST)
    assert none < 20 < thin < usual < thick
    assert st.Setup(text_edge_size=100).style() is st.TEXT_STYLES["Sunny"]
    assert st.Setup(text_edge_size=999).style().edge_w == st.TEXT_STYLES["Sunny"].edge_w * st.EDGE_MOST / 100
    # the thickest stroke still fits: fit_words leaves room for it
    big = st.Setup(text_edge_size=st.EDGE_MOST, text_anim="none", comes="none")
    plan, words = st.plan(big, None, "A rather long follower name", "")
    assert words.w <= st.STAGE_W


def test_text_shadow_falls_down_right_and_stays_in_the_box(st):
    """(user 2026-12-20 "what about shadows for text") off by default; a colour, distance and softness."""
    assert st.Setup().shadow() is None
    plain = st.Setup(text_fill="#ff0000", text_edge="#ff0000", text_anim="none", comes="none")
    shadowed = st.Setup(text_fill="#ff0000", text_edge="#ff0000", text_shadow="#00ff00", text_shadow_size=8,
                        text_anim="none", comes="none")

    def greens(setup):
        a = _pixels(st.paint(setup, st.plan(setup, None, "WWWW", ""), None, "WWWW", "", "", 1.0, 8))
        return ((a[..., 1] > 200) & (a[..., 2] < 60)).sum()

    assert greens(plain) < 20 < greens(shadowed)
    assert st.Setup(text_shadow_size=99, text_shadow_soft=99).shadow().distance == st.SHADOW_MOST
    big = st.Setup(text_shadow_size=st.SHADOW_MOST, text_shadow_soft=st.SOFT_MOST, text_anim="none", comes="none")
    _plan, words = st.plan(big, None, "A rather long follower name", "")
    assert words.w + big.shadow_room() <= st.STAGE_W


def test_exact_bits_get_their_own_alert(al):
    s = {**al.AlertsSource.defaults, "min_bits": 100, "bits1_amount": 69, "bits1_text": "Nice, {name}!",
         "bits1_media": "/x/nice.gif", "bits2_amount": 67}
    assert al.exact_bits(s, ev("cheer", amount=69)) == 1
    assert al.exact_bits(s, ev("cheer", amount=67)) == 2
    assert al.exact_bits(s, ev("cheer", amount=70)) is None
    assert al.exact_bits(s, ev("follow", amount=69)) is None
    assert al.wanted(ev("cheer", amount=69), s)  # below Fewest Bits, but it has an alert of its own
    assert not al.wanted(ev("cheer", amount=70), s)
    exact = al.event_settings(s, ev("cheer", amount=69))
    assert al.words(ev("cheer", amount=69), exact)[0] == "Nice, Fern!"
    assert al.media_of(s, ev("cheer", amount=69)) == "/x/nice.gif"
    assert al.media_of(s, ev("cheer", amount=67)) == ""  # an empty slot part keeps Bits'
    assert al.words(ev("cheer", amount=67), al.event_settings(s, ev("cheer", amount=67)))[0] == "Fern cheered 67 bits!"


def test_a_staged_alert_shows_then_rests_then_hides(al, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(al.time, "monotonic", lambda: clock[0])
    source = create_source("alerts", "a", {"follow_scene": "Snowy Pines", "show_for": 6})
    source.offer(ev("follow"))
    first = source.video_frame()
    from sprigcast.core import alert_stage

    assert first is not None and source.size == (first.shape[1], first.shape[0])
    clock[0] += 0.01
    assert source.video_frame() is None  # the same step: nothing new
    clock[0] += 0.1
    assert source.video_frame() is not None  # the snow falls
    clock[0] += 10
    gone = source.video_frame()
    assert gone is not None and not gone[..., 3].any()
    source.sleep()


def test_bad_saved_values_fall_back(al):
    setup = al.stage_setup({"layout": "sideways", "scene": "Mars", "text_anim": "spin", "text_size": "big",
                            "picture_x": 500})
    assert (setup.layout, setup.scene, setup.text_anim, setup.text_size, setup.picture_x) == ("over", "", "pop",
                                                                                               100, 100)


def test_the_preview_shows_the_stage(al, st, tmp_path):
    alert_stage = st
    from PIL import Image

    path = tmp_path / "pic.png"
    Image.new("RGBA", (200, 300), (250, 200, 40, 255)).save(path)
    shown = al.AlertsSource.sample({"resub_media": str(path), "resub_media_size": 300})
    assert shown.width() < 900 and shown.height() == 300  # cut to what shows
    scene = al.AlertsSource.sample({"resub_scene": "Confetti Party"})
    reach = alert_stage.SCENES["Confetti Party"].reach  # (user 2026-12-21) cut to the banner, its title above
    assert scene.height() == alert_stage.TITLE_ROOM + alert_stage.BANNER[3] + reach[3]
    assert scene.width() == alert_stage.BANNER[2] + reach[0] + reach[2]


def test_words_at_top_middle_or_bottom_of_the_picture(st):
    """(user 2026-12-21 "cant find the area to fix the location of the text") Text Over Picture's Words At."""
    tops = {}
    for place in ("top", "middle", "bottom"):
        made, words = st.plan(st.Setup(layout="over", text_place=place), (400, 400), "Fern subscribed!", "")
        tops[place] = made.words[1]
        x, y, w, h = made.picture
        assert y - 1 <= made.words[1] and made.words[1] + words.h <= y + h + 1  # on the picture
    assert tops["top"] < tops["middle"] < tops["bottom"]


def test_a_picked_picture_shows_its_layout_at_once(al):
    """(user 2026-12-21 "i had to close and reopen and tab through for it to finally show") typing or browsing a
    GIF shows Layout and Picture Size without reopening the pop-up."""
    import time

    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import SettingsDialog

    cls = al.AlertsSource
    d = SettingsDialog("Alerts", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    try:
        d.show()
        d._build_card_of("sub_media")
        for _ in range(300):  # every page made (each one made shows its rows again): only the box is left to do it
            QApplication.processEvents()
            if not getattr(d, "_steady_queue", None) and not getattr(d, "_waiting_pages", None):
                break
            time.sleep(0.01)
        d._follow()
        layout = d.rows.get("sub_layout")
        assert layout is not None and layout.isHidden()
        d.fields["sub_media"].setText("C:/clips/hello.gif")
        for _ in range(20):
            QApplication.processEvents()
            time.sleep(0.02)
        assert not d.rows["sub_layout"].isHidden() and not d.rows["sub_text_place"].isHidden()
    finally:
        d.deleteLater()


def test_the_box_is_the_picture_when_the_words_fit_in_it(st):
    """(user 2026-12-22 "make sure this adjusted to the image, gif, video that is added so that I don't have to
    manually unlink and adjust it myself")"""
    for size in ((640.0, 360.0), (360.0, 360.0), (202.0, 360.0)):
        plan, _words = st.plan(st.Setup(), size, "Hi!", "gg")
        assert (plan.w, plan.h) == size and plan.picture == (0, 0, *size)
    # words a little too wide come down to the picture's width...
    plan, words = st.plan(st.Setup(), (640.0, 360.0), "SprigTester subscribed for 6 months!", "Six months already!")
    assert (plan.w, plan.h) == (640.0, 360.0) and words.px >= st.BIG_PX * st.INSIDE_LEAST
    # ...and far too wide ones keep their size: the box takes them in
    plan, words = st.plan(st.Setup(), (120.0, 360.0), "SprigTester subscribed for 6 months!", "")
    assert plan.w > 400 and words.px == st.BIG_PX


def test_the_sub_message_matches_the_big_one_until_told_otherwise(st):
    """(user 2026-12-22 "the shadow and outline for big messages does not match the smaller ones")"""
    for name in st.TEXT_STYLES:
        for size in (0, 50, 100, 250):
            style = st.Setup(text_style=name, text_edge_size=size).style()
            assert style.small_edge_w == style.edge_w
    own = st.Setup(text_edge_size=200, text_shadow_size=8, sub_match=False, sub_edge_size=50)
    assert own.style().small_edge_w == own.style().edge_w / 4 and own.small_look().shadow is None
    assert not st.Setup(text_shadow_size=8).small_look().own
    wide = st.Setup(sub_match=False, sub_shadow_size=10, sub_shadow_soft=5)
    assert wide.shadow() is None and wide.shadow_room() == 30  # its own shadow gets its room too
    big = st.Setup(sub_size=200).words("Hi", "gg", st.TEXT_STYLES["Sunny"], 1.0, 800)
    assert big.small_px == 2 * st.SMALL_PX and big.px == st.BIG_PX


def test_the_sub_messages_words(al):
    s = dict(al.AlertsSource.defaults)
    said, silent = ev("resub", amount=6, text="Six {already}!"), ev("resub", amount=6)
    assert al.sub_words(said, s) == "Six {already}!" and al.sub_words(silent, s) == ""
    s["resub_sub_text"] = "{name} says: {message}"
    assert al.words(said, s)[1] == "Fern says: Six {already}!"
    s["resub_sub_text"] = '"{message}"'
    assert al.sub_words(silent, s) == ""  # no empty quotes
    s["resub_sub_text"] = "Thanks for {months}!"
    assert al.words(silent, s)[1] == "Thanks for 6 months!"
    s["resub_sub_text"] = ""
    assert al.sub_words(said, s) == ""


def test_an_alert_of_another_size_says_its_box_before_it_shows(al, monkeypatch, tmp_path):
    from PIL import Image

    clock = [100.0]
    monkeypatch.setattr(al.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(al.AlertsSource, "_ready_place", al.ready_place)
    monkeypatch.setattr("sprigcast.core.workers.run", lambda work, *a, name="", **k: work(*a))
    path = tmp_path / "wide.png"
    Image.new("RGB", (640, 360), (60, 110, 190)).save(path)
    source = create_source("alerts", "a", {"follow_media": str(path), "show_for": 6})
    source.offer(ev("follow"))
    hidden = source.video_frame()
    assert hidden is not None and not hidden[..., 3].any() and source.size == (640, 360) and source.measured
    clock[0] += al.PLACE_S / 2
    assert source.video_frame() is None and source._now is None
    clock[0] += al.PLACE_S
    shown = source.video_frame()
    assert shown is not None and source.size == (640, 360) == (shown.shape[1], shown.shape[0])
    clock[0] += 7
    source.video_frame()
    source.offer(ev("follow"))  # the same size again: no wait
    clock[0] += 1
    assert source.video_frame() is not None and source._now is not None
    source.sleep()


def test_saving_alerts_writes_only_what_was_changed(al):
    """Dew, PC 0.7-3: one Save of Alerts said it changed corners, follow_sound, follow_volume and font_file, none
    touched, and wrote 762 defaults into the garden. Now untouched boxes the leaf never had stay out."""
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = al.AlertsSource
    before = {"corners": "leaf", "show_for": 6}  # an older garden: Leaf corners (shown as Round now)
    d = SettingsDialog("Alerts", dict(cls.defaults), dict(before), None, cls=cls)
    saved = d.to_save(before)
    assert set(saved) == set(before)  # nothing new written
    d.fields["show_for"].setValue(9)
    assert d.to_save(before)["show_for"] == 9 and len(d.to_save(before)) == len(before)
    d.deleteLater()
