"""Critter Faces: face filters that follow the streamer's face (user 2026-12-23), and the faces they're handed."""

import math
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core import drawn, faces, painted

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def cf(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "critter_faces")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_critter_faces"]
    monkeypatch.setattr(module, "_file", lambda: tmp_path / "critter-faces.json")  # (never the real settings folder)
    module._SAVED.clear()
    module._ASKED.clear()
    module.WEARERS.clear()
    del module._CAMERAS[:]
    module._SETTINGS.clear()
    module._SETTINGS.update(module.CritterFaces.defaults)
    module.PICK.clear()
    said = []
    monkeypatch.setattr(module.community, "say", said.append)
    module.said = said
    module.HELD_FOR = module.HOLD_S
    monkeypatch.setattr(module, "HOLD_S", 0.5)  # these draw a look a few tenths of a second after its face came
    faces.forget()
    yield module
    faces.forget()


def worn(cf, now=10.0, found=(), camera="cam-1", size=(1920, 1080), **settings):
    """The filter drawn on a camera once, as the engine asks for it (core/worn.py): -> (its Wearer, what it drew)."""
    cf._SETTINGS.update(settings)
    wearer = cf.WEARERS.setdefault(camera, cf.Wearer(camera))
    return wearer, wearer.draw([dict(f, time=now) for f in found], *size, now)


def face(x=0.5, y=0.42, gap=0.08, roll=0.0, **more):
    """A face as the finder hands it over (0 to 1 of the canvas)."""
    a = math.radians(roll)
    dx, dy = math.cos(a) * gap / 2, math.sin(a) * gap / 2 * 16 / 9
    up = (math.sin(a) * 9 / 16, -math.cos(a))
    out = {"box": (x - gap, y - gap, 2 * gap, 3 * gap), "eyes": ((x - dx, y - dy), (x + dx, y + dy)),
           "top": (x + up[0] * 0.15, y + up[1] * 0.15), "chin": (x - up[0] * 0.28, y - up[1] * 0.28),
           "mouth": (x - up[0] * 0.15, y - up[1] * 0.15), "score": 0.9, "id": 1}
    out.update(more)
    return out


def test_faces_keep_what_filters_follow_with():
    mesh = [(0.5 + i / 10000, 0.4, 0.01) for i in range(468)]
    faces.publish([face(roll=10, yaw=12.0, mouth_open=0.4, eye_open=(1.0, 0.2), skin=0.38, mesh=mesh)], now=1.0)
    got = faces.latest(now=1.1)[0]
    assert got["yaw"] == 12.0 and got["mouth_open"] == 0.4 and got["eye_open"] == (1.0, 0.2)
    assert got["skin"] == 0.38 and len(got["mesh"]) == 468 and got["id"] == 1 and "top" in got
    faces.publish([face(mesh=mesh[:10], yaw=500)], now=2.0)  # a short mesh and a yaw that can't be are left out
    got = faces.latest(now=2.0)[0]
    assert "mesh" not in got and "yaw" not in got


def test_the_mesh_is_asked_for_only_while_a_filter_needs_it():
    faces.want(1.5, now=10.0)
    assert faces.wanted(now=10.5) and not faces.DETAIL and faces.RATE == faces.CALM
    faces.want(1.5, now=10.0, detail=True)
    assert faces.wanted(now=11.0) and faces.DETAIL and faces.RATE == faces.QUICK
    assert not faces.wanted(now=12.0) and not faces.DETAIL


def test_filters_by_name(cf):
    assert cf.filter_named("sloth") == "sloth"
    assert cf.filter_named("Heart Eyes") == "hearts"
    assert cf.filter_named("!face apple please") == "apple"
    assert cf.filter_named("Heart Freckles") == "love" and cf.filter_named("mustache") == "stache"
    assert cf.filter_named("spaceship") is None
    assert {cf.kind_of(n) for n in ("fox", "apple", "glasses")} == {"paint", "fruit", "props"}


def test_the_one_euro_filter_stays_still_and_keeps_up():
    from sprigcast.store.critter_faces import OneEuro

    f = OneEuro()
    rng = np.random.default_rng(1)
    still = [f(np.array([100.0]) + rng.normal(0, 1.0, 1), i / 30)[0] for i in range(60)]
    assert np.std(still[30:]) < 0.5  # the finder's jitter, calmed
    moved = [f(np.array([100.0 + 20 * i]), 2 + i / 30)[0] for i in range(30)]
    assert moved[-1] > 100 + 20 * 29 - 40  # a quick turn isn't left behind


def test_ears_grow_from_the_top_of_the_head(cf):
    look = cf.Look()
    look.follow(face(roll=12), 0.0, cf.W, cf.H)
    d = drawn.Drawn(cf.W, cf.H)
    assert cf.draw_filter(d, "bunny", look, 0.3, extras=False)
    top = look.v["top"]
    ears = [p for p in d.places if "ear-bunny" in p.key]
    assert len(ears) == 2
    for place in ears:  # each ear's base is above the top of the face, along the face's own up
        bx, by = place.transform[4], place.transform[5]
        rise = (np.array([bx, by]) - top) @ look.v["up"]
        assert 0 < rise < look.v["tall"] * 0.4
    across = sorted((np.array([p.transform[4], p.transform[5]]) - top) @ look.v["right"] for p in ears)
    assert across[0] < 0 < across[1] and abs(across[0] + across[1]) < 5  # either side of the middle, evenly


def test_props_follow_the_eyes_and_tilt(cf):
    look = cf.Look()
    look.follow(face(roll=-15), 0.0, cf.W, cf.H)
    d = drawn.Drawn(cf.W, cf.H)
    cf.draw_filter(d, "glasses", look, 0.4, extras=False)
    (prop,) = [p for p in d.places if "prop-glasses" in p.key]
    a, b = prop.transform[0], prop.transform[1]
    assert math.degrees(math.atan2(b, a)) == pytest.approx(-15, abs=2)


LEAF = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0))


def meshed(turn=0.0, x=0.5, **more):
    """A face with a rough mesh, turned `turn` degrees to the right of the picture, its middle at `x`."""
    from sprigcast.store.critter_faces import CHIN, LEFT_EYE, LEFT_SIDE, LIPS, RIGHT_EYE, RIGHT_SIDE, TOP

    a, r = math.radians(turn), 0.05
    mesh = [(x, 0.45, 0.0)] * 468
    mesh[TOP], mesh[CHIN] = (x, 0.3, 0.0), (x, 0.6, 0.0)
    mesh[LEFT_SIDE] = (x - r * math.cos(a), 0.45, -r * math.sin(a))
    mesh[RIGHT_SIDE] = (x + r * math.cos(a), 0.45, r * math.sin(a))
    for ring, dx, y in ((LEFT_EYE, -0.02, 0.42), (RIGHT_EYE, 0.02, 0.42), (LIPS, 0.0, 0.52)):
        for i in ring:
            mesh[i] = (x + dx * math.cos(a), y, 0.0)
    return face(x=x, mesh=mesh, local={"mesh": mesh}, leaf=LEAF, source="cam", canvas="b", **{"skin": 0.5, **more})


def drawn_with(cf, monkeypatch, name, one, able=True, background="room"):
    monkeypatch.setattr(drawn, "ENGINE", True)
    monkeypatch.setattr(drawn, "FACES", able)
    look = cf.Look()
    look.follow(one, 0.0, cf.W, cf.H)
    d = drawn.Drawn(cf.W, cf.H)
    if name in cf.FRUIT:
        cf.behind_fruit(d, [look], 0.4, background)
    cf.draw_filter(d, name, look, 0.4, extras=False)
    return d, look


def test_paint_and_fruit_wait_for_the_engine(cf, monkeypatch):
    d, _ = drawn_with(cf, monkeypatch, "apple", meshed(), able=False)
    assert not d.places and not d.faces  # nobody can be taken out: no fruit floating on the streamer
    d, _ = drawn_with(cf, monkeypatch, "fox", meshed(), able=False)
    assert d.places and not d.faces  # the ears, not the paint


def test_paint_goes_on_the_face_under_the_ears_own_pictures(cf, monkeypatch):
    d, look = drawn_with(cf, monkeypatch, "fox", meshed())
    (paint,) = d.faces
    assert paint.kind == 1 and paint.key == "cf:paint-fox.webp"
    assert np.allclose(paint.points, look.mesh)


def test_you_become_the_fruit(cf, monkeypatch):
    """The person is covered first, then the fruit, then their own eyes and mouth inside it."""
    d, look = drawn_with(cf, monkeypatch, "apple", meshed())
    hide, parts = d.faces
    assert (hide.kind, hide.before if hasattr(hide, "before") else 0) == (3, 0) and parts.kind == 2
    fruit = d.places[0]
    a, b, c, e, x, y = fruit.transform
    across = [(x + a * fruit.x, y + e * fruit.y), (x + a * (fruit.x + fruit.w), y + e * (fruit.y + fruit.h))]
    features = parts.points[list(cf.LEFT_EYE + cf.RIGHT_EYE + cf.LIPS), :2]
    assert (features > across[0]).all() and (features < across[1]).all()
    assert across[1][1] - across[0][1] < 0.91 * cf.H  # whole


@pytest.mark.parametrize("turn", (-30, 30))
def test_the_fruit_turns_with_the_head(cf, monkeypatch, turn):
    ahead, _ = drawn_with(cf, monkeypatch, "lemon", meshed())
    d, look = drawn_with(cf, monkeypatch, "lemon", meshed(turn))
    assert look.yaw == pytest.approx(turn, abs=1)
    assert any(f"{turn:+03d}" in p.key for p in d.places)
    moved = d.faces[1].points[list(cf.LIPS), 0].mean() - ahead.faces[1].points[list(cf.LIPS), 0].mean()
    assert moved * turn > 0  # the face goes round with it


def test_the_fruit_nods_with_the_head(cf, monkeypatch):
    """user 2026-12-24: "model every fruit for more freedom": a picture of it bent the way the head is comes in."""
    for bow, row in ((cf.LEVEL + 24, "+25"), (cf.LEVEL - 24, "-25"), (cf.LEVEL, None)):
        monkeypatch.setattr(drawn, "ENGINE", True)
        monkeypatch.setattr(drawn, "FACES", True)
        look = cf.Look()
        look.follow(meshed(), 0.0, cf.W, cf.H)
        look.bow = bow
        d = drawn.Drawn(cf.W, cf.H)
        cf.draw_filter(d, "tomato", look, 0.4, extras=False)
        keys = [p.key for p in d.places]
        assert any(k.endswith("+00+00.webp") for k in keys) or row
        assert [k for k in keys if not k.endswith("+00.webp")] == ([f"cf:fruit-tomato+00{row}.webp"] if row else [])


@pytest.mark.parametrize("mirrored", (False, True))
def test_a_plain_colour_behind_the_fruit_covers_just_the_camera(cf, monkeypatch, mirrored):
    leaf = ((0.25, 0.5), (0.75, 0.5), (0.25, 1.0), (0.75, 1.0))
    one = meshed()
    one["leaf"] = (leaf[1], leaf[0], leaf[3], leaf[2]) if mirrored else leaf
    d, _ = drawn_with(cf, monkeypatch, "apple", one, background="green")
    assert [on.kind for on in d.faces] == [2]  # nobody needs cutting out
    p = d.places[0]
    a, b, c, e, x, y = p.transform
    ends = [(x + a * u + c * v, y + b * u + e * v) for u, v in ((p.x, p.y), (p.x + p.w, p.y + p.h))]
    assert np.allclose(ends, [(0.25 * cf.W, 0.5 * cf.H), (0.75 * cf.W, cf.H)], atol=1)


def test_ears_stay_whole_near_the_top(cf):
    for y in (0.42, 0.38):
        look = cf.Look()
        look.follow(face(y=y), 0.0, cf.W, cf.H)
        d = drawn.Drawn(cf.W, cf.H)
        cf.draw_filter(d, "bunny", look, 0.3, extras=False)
        ears = [p for p in d.places if "ear-bunny" in p.key]
        assert len(ears) == 2 and all(p.transform[5] + p.transform[3] * p.y >= 0 for p in ears)


def test_faces_keep_where_the_camera_is():
    faces.publish([meshed()], now=1.0)
    got = faces.latest(now=1.0)[0]
    assert got["leaf"] == LEAF and len(got["local"]["mesh"]) == 468 and got["source"] == "cam"


def test_skin_picks_the_whisker_colour(cf):
    info = cf.ARTWORK.info()
    assert "bunny@deep" in info["paint"] and "bunny" in info["paint"]


def test_a_viewer_picks_a_filter_for_leaves(cf, monkeypatch):
    from sprigcast import chat_bot, viewer_requests

    charged = []
    monkeypatch.setattr(viewer_requests, "charge", lambda key, cost: charged.append((key, cost)) or "")
    monkeypatch.setattr(chat_bot, "viewer_key", lambda m: f"twitch:{m.user}")
    msg = SimpleNamespace(text="!face bunny", user="Fern", badges=(), platform="twitch")
    assert "Bunny" in cf.from_chat(msg, now=100.0)
    assert charged == [("twitch:Fern", 200)]
    assert cf.on_now(cf._SETTINGS, now=101.0) == "bunny"
    assert cf.from_chat(SimpleNamespace(text="!face fox", user="Moss", badges=(), platform="twitch"), 103.0) == ""
    assert cf.on_now(cf._SETTINGS, now=200.0) == "sloth"  # the pick ran out: the streamer's own is back
    assert "Sloth Face" in cf.from_chat(SimpleNamespace(text="!face", user="Moss", badges=(), platform="twitch"), 300)


def test_every_filter_has_a_preview(cf):
    for key, _label in cf.FILTERS:
        image = cf.CritterFacesSource.sample({"filter": key}, 0.25)
        assert not image.isNull()


def test_whats_worn_on_the_face_wraps_round_it(cf, monkeypatch):
    """user 2026-12-27: "a lot of the filters sit weird on my face and does not wrap or form to the face": glasses and
    the leaf mask are laid out on the face map and stretched over the face's mesh, not put on flat at the eyes. An
    engine that can't paint faces, and a face with no mesh, still get the flat picture."""
    info = cf.ARTWORK.info()
    assert set(cf.ON_FACE) <= set(info["paint"]) and set(cf.ON_FACE) <= set(info["props"])
    d, look = drawn_with(cf, monkeypatch, "shades", meshed(20))
    (paint,) = d.faces
    assert paint.kind == 1 and paint.key == "cf:paint-shades.webp" and np.allclose(paint.points, look.mesh)
    assert not any("prop-shades" in getattr(p, "key", "") for p in d.places)
    d, _ = drawn_with(cf, monkeypatch, "shades", meshed(20), able=False)
    assert not d.faces and any("prop-shades" in p.key for p in d.places)
    d, _ = drawn_with(cf, monkeypatch, "shades", face())  # (no mesh)
    assert not d.faces and any("prop-shades" in p.key for p in d.places)


def test_the_filter_waits_for_a_face_and_costs_nothing_when_off(cf):
    wearer, out = worn(cf, filter="glasses")
    assert isinstance(out, drawn.Drawn) and not out.places and "looking for your face" in wearer.status
    worn(cf, 10.1, [face()])
    wearer, out = worn(cf, 10.4, [face()])  # (it fades in)
    assert out.places and wearer.status == "showing Round Specs"
    wearer, out = worn(cf, 10.5, [face()], filter="", beauty="")
    assert out is None and wearer.status == "no filter on" and not wearer.looks  # the camera isn't searched for faces


def test_a_beauty_look_goes_under_the_filter_and_never_on_the_fruit(cf, monkeypatch):
    calls = []

    class Canvas(drawn.Drawn):
        def face_beauty(self, face, points, **how):
            calls.append(("beauty", how))

        def face_paint(self, key, image, face, points, opacity=1.0, light=0.4):
            calls.append((key, round(opacity, 2)))

        def face_parts(self, *_a, **_k):
            calls.append("parts")

    monkeypatch.setattr(drawn, "FACES", True)
    monkeypatch.setattr(drawn, "ENGINE", True)
    monkeypatch.setattr(drawn, "BEAUTY", True, raising=False)
    look = cf.Look()
    look.follow(meshed(skin=0.3), 0.0, cf.W, cf.H)
    cf.draw_filter(Canvas(cf.W, cf.H), "fox", look, 0.3, beauty="glam", amount=0.5)
    assert [c[0] for c in calls] == ["beauty", "cf:paint-glam@deep.webp", "cf:paint-fox.webp"]  # deep skin's own shades
    assert calls[0][1] == {"smooth": 0.5, "eyes": 0.5, "under": 0.5, "glow": 0.5} and calls[1][1] == 0.5
    calls.clear()
    cf.draw_filter(Canvas(cf.W, cf.H), "", look, 0.3, beauty="soft")  # with no filter on
    assert calls == [("beauty", {"smooth": 0.7})]
    calls.clear()
    cf.draw_filter(Canvas(cf.W, cf.H), "apple", look, 0.3, beauty="glam")
    assert calls == ["parts"]


def test_an_engine_without_beauty_says_so(cf, monkeypatch):
    monkeypatch.setattr(drawn, "BEAUTY", False, raising=False)
    wearer, out = worn(cf, found=[meshed()], filter="glasses", beauty="fresh")
    assert out is not None
    assert "Round Specs and Fresh" in wearer.status and "newer SprigCast engine" in wearer.status


def test_every_filter_has_its_pictures(cf):
    info = cf.ARTWORK.info()
    for key, _name in cf.FILTERS:
        kind = cf.kind_of(key)
        if key in cf.REACTIONS + cf.SHAPES:  # nothing worn
            continue
        assert key in info[{"paint": "paint", "fruit": "fruit", "props": "props"}[kind]], key
    assert {"glam", "glam@deep"} <= set(info["paint"]) and "lion" in info["props"]


def test_pictures_no_longer_drawn_are_let_go(cf):
    """user 2026-12-24: "to make this lighter": a filter that was tried doesn't stay in memory for the whole run."""
    art = cf._Art()
    file = art.info()["fruit"]["apple"]["turns"]["0"]
    assert art.image(file) is not None and art.image("stand-in.webp") is not None
    start = cf.time.monotonic()
    assert art.tidy(start + 6) == 0 and len(art._images) == 2  # still in use a moment ago
    art._used["stand-in.webp"] = start + 30
    assert art.tidy(start + 40) == 1 and list(art._images) == ["stand-in.webp"]
    assert art.image(file) is not None  # and it's read again when it's wanted


def reaction(cf, monkeypatch, name, change):
    look = cf.Look()
    look.follow(meshed(), 0.0, cf.W, cf.H)
    look.started = -1.0
    change(look)
    d = drawn.Drawn(cf.W, cf.H)
    cf.draw_filter(d, name, look, 0.4)
    return [p.key for p in d.places]


def test_reactions_wait_for_the_face_to_do_something(cf, monkeypatch):
    """user 2026-12-24: "the more filters": an open mouth pours a rainbow, a blink sends up hearts, raised brows spark."""
    for name in cf.REACTIONS:
        assert reaction(cf, monkeypatch, name, lambda look: None) == [], name
    assert reaction(cf, monkeypatch, "rainbow", lambda look: setattr(look, "pour", 1.0))
    assert reaction(cf, monkeypatch, "blinks", lambda look: setattr(look, "blink_at", 0.2))
    assert reaction(cf, monkeypatch, "sparks", lambda look: setattr(look, "brow_up", 1.0))


def with_eyes(**more):
    """meshed(), its eyes and brows as a face has them (eye corners apart, lids open, brows over them)."""
    found = meshed(**more)
    mesh = [list(p) for p in found["mesh"]]
    for middle, inner, outer, up, down, brows in ((0.48, 133, 33, 159, 145, (105, 66)), (0.52, 362, 263, 386, 374, (334, 296))):
        side = 1 if middle > 0.5 else -1
        mesh[inner], mesh[outer] = [middle - side * 0.01, 0.42, 0.0], [middle + side * 0.012, 0.42, 0.0]
        mesh[up], mesh[down] = [middle, 0.413, 0.0], [middle, 0.427, 0.0]
        for brow in brows:
            mesh[brow] = [middle, 0.385, 0.0]
    return {**found, "mesh": [tuple(p) for p in mesh], "local": {"mesh": [tuple(p) for p in mesh]}}


def followed(cf, change, looks=90, every=1 / 30, **extra):
    """A Look that has followed the mesh for a while, then `change(mesh, i)` for each of the next looks."""
    look, at = cf.Look(), 100.0
    rest = np.array([(p[0], p[1], p[2]) for p in with_eyes()["mesh"]])
    out = []
    for i in range(looks):
        m = rest.copy()
        if i >= 30:
            change(m, i - 30)
        look.follow({**with_eyes(), "mesh": [tuple(p) for p in m], "time": at + i * every, **extra}, at + i * every, 1280, 720)
        out.append((look.blink_at, look.brow_up, look.pour))
    return look, out[30:]


def test_a_blink_is_read_from_the_lids_and_sets_off_only_the_hearts(cf):
    """(the user, 2026-12-28: "reactions ... are buggy") On their webcam a real blink left the finder's eye_open at 0.95,
    so Heart Blink missed it, and pulled the lids from the brows, so Spark Brows took it for a raise."""
    def blink(m, i):
        if i in (20, 21):
            for up, down in ((159, 145), (386, 374)):
                m[up, 1] = m[down, 1] - (m[down, 1] - m[up, 1]) * 0.5

    look, out = followed(cf, blink, eye_open=(1.0, 0.95))
    blinks = sorted({b for b, _up, _pour in out if b > 0})
    assert len(blinks) == 1 and blinks[0] == pytest.approx(100 + 50 / 30)
    assert max(up for _b, up, _pour in out) == 0


def test_raised_brows_spark_until_they_come_down(cf):
    def raise_brows(m, i):
        if 10 <= i < 30:
            for brow in set(cf.BROWS):
                m[brow, 1] -= 0.012

    _look, out = followed(cf, raise_brows)
    ups = [up for _b, up, _pour in out]
    assert ups[9] == 0 and max(ups[14:30]) > 0.8 and ups[-1] < 0.05
    assert all(b < 0 for b, _up, _pour in out)


def test_a_face_without_its_mesh_does_not_blink_or_shut_its_mouth(cf):
    """The finder gives eyes and mouth as 0 on a look without the mesh (a fast move): that is not a blink."""
    look = cf.Look()
    look.follow({**with_eyes(), "mouth_open": 0.5, "time": 100.0}, 100.0, 1280, 720)
    look.follow({**with_eyes(), "mouth_open": 0.5, "time": 100.03}, 100.03, 1280, 720)
    was = look.v["open"]
    bare = {**with_eyes(), "detail": False, "eye_open": (0.0, 0.0), "mouth_open": 0.0, "time": 100.07}
    bare.pop("mesh")
    look.follow(bare, 100.07, 1280, 720)
    assert look.blink_at < 0 and look.v["open"] == was > 0.2


def test_the_rainbow_waits_for_a_wide_open_mouth(cf):
    """Talking (up to 0.23 on the user's webcam) pours nothing; wide open pours, and it runs out again after."""
    look, at = cf.Look(), 100.0
    seen = {}
    for i in range(120):
        opened = 0.22 if i < 40 else 0.4 if i < 80 else 0.05
        look.follow({**meshed(), "mouth_open": opened, "time": at + i / 30}, at + i / 30, 1280, 720)
        seen[i] = look.pour
    assert seen[39] == 0 and seen[60] == 1 and 0 < seen[86] < 1 and seen[119] == 0


def test_a_reshaped_face_is_taken_from_where_it_is_now(cf, monkeypatch):
    """(the user, 2026-12-28: "face shapes are buggy") On a moving head the face was cut from where the finder had seen
    it and drawn where it is now, so the room and shoulders round it moved along. Both are the same place now."""
    monkeypatch.setattr(drawn, "FACES", True)
    monkeypatch.setattr(drawn, "WARP", True, raising=False)
    monkeypatch.setattr(drawn, "ENGINE", True)
    look, at = cf.Look(), 100.0
    leaf = ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0))
    for i in range(12):  # moving right, looks at 15 a second
        m = [(p[0] + i * 0.02, p[1], p[2]) for p in meshed()["mesh"]]
        found = {**meshed(), "mesh": m, "local": {"mesh": m}, "leaf": leaf, "source": "cam", "canvas": "h", "time": at + i / 15}
        look.follow(found, at + i / 15, 1280, 720)
    look.follow(found, at + 11 / 15 + 0.05, 1280, 720)  # drawn a little after the finder saw it
    d = drawn.Drawn(1280, 720)
    cf.touch_up(d, "", look, 1.0, "bigeyes")
    on, = d.faces
    assert np.allclose(on.seen * (1280, 720), np.asarray(on.came_from)[:, :2], atol=0.05)
    assert on.seen[1, 0] > m[1][0] + 0.005  # led on, past where the finder saw it
    # a mirrored leaf in part of the drawing: the same spot of the camera's own picture
    corners = ((0.8, 0.1), (0.2, 0.1), (0.8, 0.7), (0.2, 0.7))
    got = cf.Look._in_picture({"leaf": corners}, np.array([[0.5 * 1280, 0.4 * 720, 0], [0.8 * 1280, 0.1 * 720, 0]]), 1280, 720)
    assert np.allclose(got[:, :2], [(0.5, 0.5), (0, 0)])


def test_a_guest_wears_a_filter_of_their_own(cf, monkeypatch):
    """The biggest face is the streamer's; a second one wears the guest's filter, if one is picked."""
    seen = []
    monkeypatch.setattr(cf, "draw_filter", lambda d, name, look, *a, **k: seen.append((name, round(look.v["tall"]))))
    for guest, wants in (("witch", ["crown", "witch"]), ("", ["crown", "crown"]), ("apple", ["crown", "crown"])):
        seen.clear()
        both = [face(x=0.2, gap=0.04, id=2, top=(0.2, 0.34), chin=(0.2, 0.56), mouth=(0.2, 0.5)), face()]
        worn(cf, found=both, camera=f"cam-{guest}", filter="crown", guest=guest)
        assert [name for name, _gap in sorted(seen, key=lambda w: -w[1])] == wants


def test_face_shapes_move_the_face_and_take_the_touch_up_with_them(cf, monkeypatch):
    """The engine reshapes the camera's own face (drawn.WARP). With a beauty look on, both go in one call."""
    calls = []

    class Canvas(drawn.Drawn):
        def face_warp(self, face, points, moved, opacity=1.0):
            calls.append(("warp", float(abs(moved - points).max())))

        def face_beauty(self, face, points, moved=None, **how):
            calls.append(("beauty", moved is not None))

    monkeypatch.setattr(drawn, "ENGINE", True)
    monkeypatch.setattr(drawn, "FACES", True)
    monkeypatch.setattr(drawn, "BEAUTY", True, raising=False)
    look = cf.Look()
    look.follow(meshed(), 0.0, cf.W, cf.H)
    look.started = -1.0
    monkeypatch.setattr(drawn, "WARP", False, raising=False)
    cf.draw_filter(Canvas(cf.W, cf.H), "bigeyes", look, 0.4)
    assert calls == []  # an engine that can't: the face is left alone
    monkeypatch.setattr(drawn, "WARP", True, raising=False)
    for name in cf.SHAPES:
        calls.clear()
        cf.draw_filter(Canvas(cf.W, cf.H), name, look, 0.4)
        assert [c[0] for c in calls] == ["warp"] and (calls[0][1] > 3 or name == "bigeyes"), name
    calls.clear()
    cf.draw_filter(Canvas(cf.W, cf.H), "tiny", look, 0.4, beauty="soft")
    assert calls == [("beauty", True)]
    moved = cf.shaped("tiny", look.mesh, look.v["gap"])
    assert np.ptp(moved[:, 0]) == pytest.approx(np.ptp(look.mesh[:, 0]) * 0.8, rel=0.01)  # never under 0.8
    points = np.zeros((468, 3), np.float32)  # big eyes: what's near an eye moves out from its middle, the rest stays
    points[:, 0] = 1000
    points[list(cf.LEFT_EYE), :2] = [(100 + 10 * math.cos(i), 100 + 10 * math.sin(i)) for i in range(16)]
    grown = cf.shaped("bigeyes", points, 60.0)
    middle = points[list(cf.LEFT_EYE), :2].mean(0)
    before = np.linalg.norm(points[list(cf.LEFT_EYE), :2] - middle, axis=1)
    after = np.linalg.norm(grown[list(cf.LEFT_EYE), :2] - middle, axis=1)
    assert (after > before * 1.3).all() and (grown[0] == points[0]).all()


def test_each_canvas_keeps_its_own_faces():
    # (Dew, 0.7 test build 4) the camera sits elsewhere on the vertical canvas, so its faces are its own
    faces.forget()
    faces.publish([face(x=0.5)], now=10.0, canvas="main")
    faces.publish([face(x=0.2)], now=10.0, canvas="tall", tall=True)
    assert faces.latest(now=10.1, canvas="main")[0]["mouth"][0] == pytest.approx(0.5)
    assert faces.latest(now=10.1, canvas="tall")[0]["mouth"][0] == pytest.approx(0.2)
    assert faces.latest(now=10.1, tall=True)[0]["mouth"][0] == pytest.approx(0.2)
    assert faces.latest(now=10.1, tall=False)[0]["mouth"][0] == pytest.approx(0.5)
    assert faces.latest(now=10.1)[0]["mouth"][0] == pytest.approx(0.5)  # asked plainly: the main canvas first
    faces.publish([], now=10.2, canvas="main")  # nobody on the main canvas: the first canvas that shows a face
    assert faces.latest(now=10.3)[0]["mouth"][0] == pytest.approx(0.2)
    assert faces.latest(now=10.3, canvas="main") == [] and faces.latest(now=11.0, canvas="tall") == []
    faces.publish([face()], now=13.0, canvas="main")  # the vertical canvas stopped being published: dropped
    assert faces.latest(now=13.0, tall=True) == [] and "tall" not in faces._CANVASES
    faces.forget()
    faces.publish([face(x=0.2)], now=13.1, canvas="tall", tall=True, order=1)  # main was off, and came back second
    faces.publish([face(x=0.5)], now=13.1, canvas="main", order=0)
    assert faces.latest(now=13.2)[0]["mouth"][0] == pytest.approx(0.5)  # ...and is still asked first
    faces.forget()
    faces.publish([face(x=0.4)], now=20.0)  # an engine that names no canvas
    assert faces.latest(now=20.1)[0]["mouth"][0] == pytest.approx(0.4)
    assert faces.latest(now=20.1, tall=False)[0]["mouth"][0] == pytest.approx(0.4)
    faces.forget()


def test_the_filter_is_drawn_in_the_cameras_own_picture(cf):
    """(user 2026-12-27: "it should be a filter that is placed on the webcam ... instead of the entire screen cause the
    filter overlaps and covers the overlay") The drawing is the camera's size, whatever the canvas, with the face where
    it is in the camera's picture: the engine puts it on the camera, in its frame, on every canvas."""
    for size, (x, y) in (((1280, 720), (0.5, 0.4)), ((640, 480), (0.3, 0.2))):
        wearer, out = worn(cf, found=[face(x=x, y=y)], camera=f"cam-{size[0]}", size=size, filter="shades")
        assert (out.width, out.height) == size and wearer.status == "showing Sunset Shades"
        look = next(iter(wearer.looks.values()))
        assert look.v["mid"][0] == pytest.approx(x * size[0], abs=size[0] * 0.03)
        assert look.v["mid"][1] == pytest.approx(y * size[1], abs=size[1] * 0.06)
    assert not hasattr(cf.CritterFaces, "tall_twin") and cf.PLUGIN["adds"] == "Tool" and cf.TOOL is cf.CritterFaces


def test_it_is_worn_on_the_camera_picked_in_its_settings(cf):
    """user 2026-12-27: "do not add it as a sprig, if installed it goes into tools, plugin and then we adjust the settings
    there", "and link it to the webcam from there"."""
    from sprigcast.core import worn as on_camera

    for one in on_camera.all_on():
        on_camera.take_off(one.owner)
    garden = SimpleNamespace(sources=[SimpleNamespace(id="cam-1", kind="camera"), SimpleNamespace(id="pic", kind="image"),
                                      SimpleNamespace(id="cam-2", kind="camera")])
    assert cf.cameras_of(garden) == ["cam-1", "cam-2"]
    assert cf.put_on(cf.cameras_of(garden)) == ["cam-1", "cam-2"]  # "Any Camera"
    assert sorted(w.camera for w in on_camera.all_on()) == ["cam-1", "cam-2"]
    cf.CritterFaces.save_settings({**cf.settings(), "cameras": ["cam-2"], "filter": "fox"})
    assert [w.camera for w in on_camera.all_on()] == ["cam-2"] and cf.settings()["filter"] == "fox"
    assert cf.CritterFaces.load_settings()["cameras"] == ["cam-2"] and cf._file().exists()
    cf.change("cameras", ["gone"])  # a camera that isn't in the garden: kept, and worn by nothing
    assert on_camera.all_on() == [] and cf.settings()["cameras"] == ["gone"]
    cf.change("cameras", [])
    assert len(on_camera.all_on()) == 2
    assert cf.put_on([]) == [] and on_camera.all_on() == []  # the garden has no camera any more
    assert cf.CritterFaces.camera_keys == {"cameras"} and cf.CritterFaces.defaults["cameras"] == []


def test_a_drawing_that_fails_is_tried_again(cf, monkeypatch, caplog):
    wearer, _ = worn(cf, filter="glasses")
    monkeypatch.setattr(cf, "draw_filter", lambda *a, **k: 1 / 0)
    assert wearer.draw([dict(face(), time=11.0)], 1920, 1080, 11.0) is None  # (the engine would drop one that raised)
    monkeypatch.undo()
    assert sum("couldn't be drawn" in r.getMessage() for r in caplog.records) == 1


def test_gardens_from_before_it_was_a_tool_lose_the_leaf_and_keep_its_settings(cf):
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    c = SceneCollection(canvases=[Canvas(id="main", width=1920, height=1080), Canvas(id="tall", width=1080, height=1920)])
    c.sources += [SourceConfig(id="faces-1", kind="critter_faces", name="Critter Faces", settings={"filter": "fox", "size": 120}),
                  SourceConfig(id="faces-2", kind="critter_faces", name="Critter Faces (vertical)",
                               settings={"filter": "sloth", "follows": "faces-1"}),
                  SourceConfig(id="cam", kind="camera", name="Camera"),
                  SourceConfig(id="own", kind="scene", name="Critter Faces", settings={"scene": "part-1"}),
                  SourceConfig(id="own-2", kind="scene", name="Critter Faces", settings={"scene": "part-1"})]
    own = Scene(id="part-1", name="Critter Faces", canvas="main", kind="part", items=[SceneItem(source="faces-1")])
    tall = Scene(id="part-2", name="Critter Faces", canvas="tall", kind="part", shape_of="part-1", items=[SceneItem(source="faces-2")])
    mixed = Scene(id="part-3", name="Cameras", canvas="main", kind="part", items=[SceneItem(source="cam"), SceneItem(source="faces-1")])
    mixed_src = SourceConfig(id="mixed", kind="scene", name="Cameras", settings={"scene": "part-3"})
    c.sources.append(mixed_src)
    bloom = Scene(id="show-1", name="Just Chatting", canvas="main", items=[SceneItem(source="mixed"), SceneItem(source="own")])
    bloom_tall = Scene(id="show-2", name="Just Chatting (Vertical)", canvas="tall", items=[SceneItem(source="own-2")])
    c.scenes += [own, tall, mixed, bloom, bloom_tall]
    assert c.retire_leaves() == ["Critter Faces", "Critter Faces (vertical)"]
    assert not any(s.kind == "critter_faces" for s in c.sources)
    assert {s.id for s in c.scenes} == {"part-3", "show-1", "show-2"}  # its own sprig went, in both shapes
    assert [i.source for i in mixed.items] == ["cam"] and [i.source for i in bloom.items] == ["mixed"] and not bloom_tall.items
    assert not any(s.id in ("own", "own-2") for s in c.sources)
    assert c.retired == {"critter_faces": {"filter": "fox", "size": 120}}
    assert c.retire_leaves() == []  # once
    again = SceneCollection.from_json(c.model_dump_json())
    assert again.retired == c.retired
    # the tool carries on with what the leaf had, once: what's saved after that stays
    cf.read_chat(SimpleNamespace(col=again), 5.0)
    assert cf.settings()["filter"] == "fox" and cf.settings()["size"] == 120 and cf.settings()["cameras"] == []
    assert sorted(cf.WEARERS) == ["cam"]
    cf.change("filter", "bear")
    cf.read_chat(SimpleNamespace(col=again), 6.0)
    assert cf.settings()["filter"] == "bear"


def test_a_face_that_stops_coming_is_gone_quickly(cf, monkeypatch):
    # (the user, 2026-12-25: "when i move off screen the filter leaves a ghost effect ... floating as a mirage")
    monkeypatch.setattr(cf, "HOLD_S", cf.HELD_FOR)
    look = cf.Look()
    for tenth in range(11):
        look.follow(face(), tenth / 10, cf.W, cf.H)
    assert look.fade(1.06) == 1.0  # a look or two the finder missed at 30 a second: still on
    assert 0 < look.fade(1.16) < 1 and look.fade(1.3) == 0.0
    assert cf.HOLD_S + cf.FADE_S <= 0.25


def test_a_face_handed_over_again_is_not_a_new_look(cf, monkeypatch):
    # (the user's first real camera test, 2026-12-27: the mask stayed up where the face had been) the finder's last
    # face keeps being handed over for a while after it lost the face: only a new look keeps the filter on
    monkeypatch.setattr(cf, "HOLD_S", cf.HELD_FOR)
    look, last = cf.Look(), None
    for tenth in range(11):
        last = face(time=tenth / 10)
        look.follow(last, tenth / 10, cf.W, cf.H)
    for sixtieth in range(1, 30):
        look.follow(last, 1.0 + sixtieth / 60, cf.W, cf.H)
    assert look.seen == 1.0 and look.fade(1.5) == 0.0


def test_a_fast_move_never_throws_the_filter_off_the_face(cf):
    # (the user, 2026-12-27: "if i move too fast it jumps off my face then blows up on the screen") led on as one
    # piece, by a tenth of the face's width at most, and not at all once the looks stop coming
    look = cf.Look()
    x = 0.3
    for i in range(12):  # 30 looks a second, the head crossing a third of the picture in 0.2 s
        x = 0.3 + min(1.0, i / 6) * 0.35
        look.follow(meshed(x=x, time=i / 30), i / 30 + 0.02, cf.W, cf.H)
    one = meshed(x=0.75, time=12 / 30)
    look.follow(one, 12 / 30 + 0.02, cf.W, cf.H)
    wide = float(np.linalg.norm(look.mesh[cf.RIGHT_SIDE] - look.mesh[cf.LEFT_SIDE]))
    for late in (0.03, 0.06, 0.09, 0.2):  # the same look, drawn again later and later
        look.follow(one, 12 / 30 + late, cf.W, cf.H)
        at = float(look.mesh[[cf.LEFT_SIDE, cf.RIGHT_SIDE], 0].mean())
        assert abs(at - 0.75 * cf.W) <= 0.25 * wide
        assert abs(float(np.linalg.norm(look.mesh[cf.RIGHT_SIDE] - look.mesh[cf.LEFT_SIDE])) / wide - 1) < 0.02


def test_a_look_far_away_is_a_new_start_and_a_freak_one_is_passed_over(cf):
    look = cf.Look()
    for i in range(6):
        look.follow(meshed(time=i / 30), i / 30, cf.W, cf.H)
    wide = look.v["broad"]
    big = meshed(time=6 / 30)
    big["mesh"] = [((px - 0.5) * 1.6 + 0.5, (py - 0.45) * 1.6 + 0.45, pz * 1.6) for px, py, pz in big["mesh"]]
    look.follow(big, 6 / 30, cf.W, cf.H)  # the finder's slip on a blurred picture: half as big again for one look
    assert abs(look.v["broad"] / wide - 1) < 0.01
    look.follow(meshed(x=0.8, time=7 / 30), 7 / 30, cf.W, cf.H)  # found again far away: there at once, no glide
    assert abs(float(look.mesh[[cf.LEFT_SIDE, cf.RIGHT_SIDE], 0].mean()) - 0.8 * cf.W) < 2


def test_a_face_found_again_under_a_new_id_keeps_its_look(cf):
    # (the user's recording, 2026-12-27: two lion masks, one fading where the head had been)
    looks = {}
    for key, one in cf._match(looks, [face(id=4)], cf.W, cf.H):
        looks.setdefault(key, cf.Look()).follow(one, 0.0, cf.W, cf.H)
    first = looks[4]
    for key, one in cf._match(looks, [face(x=0.8, id=9)], cf.W, cf.H):
        looks.setdefault(key, cf.Look()).follow(one, 0.1, cf.W, cf.H)
    assert list(looks) == [9] and looks[9] is first
    for key, one in cf._match(looks, [face(x=0.8, id=9), face(x=0.2, id=11)], cf.W, cf.H):  # a guest: a look of their own
        looks.setdefault(key, cf.Look()).follow(one, 0.2, cf.W, cf.H)
    assert set(looks) == {9, 11} and looks[9] is first


def test_the_fruit_is_one_picture_at_a_time(cf, monkeypatch):
    # (the user, 2026-12-25: "the banana ... a mirage effect with a shadow copy when i move around")
    monkeypatch.setattr(drawn, "ENGINE", True)
    monkeypatch.setattr(drawn, "FACES", True)
    look = cf.Look()
    shown = []
    for tenth in range(5, 10):
        look.follow(meshed(), tenth / 10, cf.W, cf.H)
    for i, yaw in enumerate((0, 5, 9, 12, 20, 31, 24, 22, 40)):
        now = 1.0 + i * 0.1
        look.follow(meshed(), now, cf.W, cf.H)
        look.yaw, look.bow = float(yaw), cf.LEVEL
        cf.draw_filter(drawn.Drawn(cf.W, cf.H), "lemon", look, now, extras=False)  # (it may change here)
        now += 0.095
        d = drawn.Drawn(cf.W, cf.H)
        cf.draw_filter(d, "lemon", look, now, extras=False)
        fruit = [p.key for p in d.places if "fruit-lemon" in p.key]
        assert len(fruit) == 1, (yaw, fruit)  # settled: one banana, whole
        shown.append(fruit[0])
    assert shown[0] == shown[1] == shown[2] and shown[3] != shown[2], shown  # held past halfway (7.5), then the next
    assert shown[6] == shown[7] == shown[5]  # ...and not flicking back and forth near a halfway mark (22.5)
    look.yaw, look.bow = 60.0, cf.LEVEL
    cf.draw_filter(drawn.Drawn(cf.W, cf.H), "lemon", look, now + 0.01, extras=False)
    d = drawn.Drawn(cf.W, cf.H)
    cf.draw_filter(d, "lemon", look, now + 0.05, extras=False)
    # (the user's first real camera test, 2026-12-27: even a short fade showed as a second fruit) the next is there at once
    (only,) = [p for p in d.places if "fruit-lemon" in p.key]
    assert only.key != shown[-1] and only.opacity == pytest.approx(1.0)


def test_the_face_stays_on_a_thin_fruit_when_the_head_turns_further_than_it(cf, monkeypatch):
    # (the user's first real camera test, 2026-12-27: the eyes hung off the side of the banana)
    monkeypatch.setattr(drawn, "ENGINE", True)
    monkeypatch.setattr(drawn, "FACES", True)
    spans = []
    for turn in (0, 50):
        look = cf.Look()
        look.follow(meshed(turn=turn), 0.0, cf.W, cf.H)
        d = drawn.Drawn(cf.W, cf.H)
        cf.draw_filter(d, "banana", look, 0.4, extras=False)
        (parts,) = [f for f in d.faces if f.kind == 2]
        pts = np.asarray(parts.points)[:, :2]
        spans.append(float(np.linalg.norm(pts[cf.RIGHT_EYE[0]] - pts[cf.LEFT_EYE[0]])) / max(1e-6, math.cos(math.radians(turn))))
    assert spans[1] == pytest.approx(spans[0], rel=0.15)  # as big turned as facing the camera, not half as big again
    assert all(file in cf.ARTWORK.info()["fruit"]["banana"]["rows"] for file in cf.ARTWORK.info()["fruit"]["banana"]["turns"].values())


def test_a_face_is_led_on_between_the_finders_looks(cf):
    # (the user on a real webcam, 2026-12-25: "the filters do not sit on my face right like it struggles to align")
    look, speed = cf.Look(), 0.15  # of the canvas a second, to the right
    for i in range(30):
        seen = 1.0 + i / 30
        look.follow(face(x=0.3 + speed * (seen - 1.0), time=seen), seen + 0.045, cf.W, cf.H)  # it arrives 45 ms late
    now = seen + 0.045
    where = (0.3 + speed * (now - 1.0)) * cf.W  # where the head is by now
    assert abs(look.v["mid"][0] - where) < 4  # (it trailed by 20 pixels and more before)
    one = dict(look.face)
    look.follow(one, now, cf.W, cf.H)
    at = look.v["mid"][0]
    look.follow(one, now + 1 / 60, cf.W, cf.H)  # the same look, a frame later: carried on, not held
    assert look.v["mid"][0] - at == pytest.approx(speed * cf.W / 60 * cf.LEAD, rel=0.35)
    still = cf.Look()
    for i in range(30):
        still.follow(face(x=0.5, time=1.0 + i / 30), 1.045 + i / 30, cf.W, cf.H)
    assert still.v["mid"][0] == pytest.approx(0.5 * cf.W, abs=0.5)  # a still head stays still


@pytest.mark.parametrize("kind", ["tilt", "turn"])
def test_headwear_stays_on_a_head_that_tilts_or_turns(cf, kind):
    # (the user, 2027-01-01: "the face filters need to tighten a bit more the sit ok but still float off especially the
    # ears for a few filters or thing supposed to be on the head")
    model = np.zeros((468, 3))
    model[:, 1] = np.linspace(-6, 6, 468)
    model[list(cf.HEAD_AT)] = cf.HEAD_IS
    model[cf.LEFT_SIDE], model[cf.RIGHT_SIDE] = (-7.5, 0, 3), (7.5, 0, 3)

    def head(t):
        a = math.radians(20 if kind == "tilt" else 28) * math.sin(t * 2 * math.pi * 0.7)
        c, s = math.cos(a), math.sin(a)
        by = [[c, -s, 0], [s, c, 0], [0, 0, 1]] if kind == "tilt" else [[c, 0, s], [0, 1, 0], [-s, 0, c]]
        return (model @ np.array(by, float).T) * 15 + (640, 360, 0)

    look, off, leans = cf.Look(), [], []
    for n in range(60 * 6):  # drawn 60 times a second, looked at 30 times, and each look comes 45 ms late
        t = n / 60
        seen = math.floor((t - 0.045) * 30) / 30
        if seen < 0:
            continue
        if 100 + seen != look.stamp:
            one = face(mesh=[tuple(p) for p in head(seen) / (1280, 720, 1280)], time=100 + seen)
        look.follow(one, 100 + t, 1280, 720)
        if n < 60:
            continue
        level, middle, _shows = cf.head_fit(head(t))
        off.append(float(np.linalg.norm(look.v["top"] + look.v["back"] * look.v["broad"] - middle)) / look.v["broad"])
        leans.append(abs(math.degrees(look.v["level"] - level)))
    assert np.mean(off) < 0.03 and np.mean(leans) < 2.0  # (0.037 and 0.06 off before)


def test_the_log_says_how_far_off_a_moving_head_the_filter_was(cf, caplog):
    import logging

    look = cf.Look()
    with caplog.at_level(logging.INFO, logger=cf.log.name):
        for i in range(400):
            t = i / 30
            look.follow(meshed(x=0.5 + 0.15 * math.sin(t * 4), time=100 + t), 100 + t, 1280, 720)
    said = [r.message for r in caplog.records if "on a moving head" in r.message]
    assert len(said) == 1 and "30 a second" in said[0]  # once in five minutes


def test_the_log_says_when_a_face_is_found_and_when_it_goes(cf, caplog):
    # (Dew, build 5 on the PC: "the plugin writes no log line when the face finder starts or finds a face, so logs
    # can't tell whether it worked")
    import logging

    with caplog.at_level(logging.INFO, logger=cf.log.name):
        now = 100.0
        worn(cf, now, filter="glasses")
        now += 5
        for _ in range(3):  # drawn again and again: said once
            worn(cf, now, [face()])
            now += 0.03
        now += 5  # the face has stopped coming
        worn(cf, now)
        now += 0.5
        worn(cf, now, [face()])  # back within the wait: nothing more is said yet
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("critter faces:")]
    assert lines == ["critter faces: Round Specs on, no face in the picture (camera cam-1)",
                     "critter faces: Round Specs on a face (camera cam-1, 1 followed)",
                     "critter faces: Round Specs on, no face in the picture (camera cam-1)"]


def test_its_page_in_tools_plugins_has_the_camera_and_the_gallery(cf, monkeypatch):
    from sprigcast.app import plugins_window

    assert plugins_window.tool_class("critter_faces") is cf.CritterFaces
    assert cf.CritterFaces.page_buttons == (("Filter Gallery", "open_gallery"),)
    assert cf.CritterFaces.steps[0][1][0] == "cameras"
    opened = []
    monkeypatch.setattr(cf, "_open_gallery", opened.append)
    cf.CritterFaces.open_gallery("window")
    assert opened == ["window"]


def test_a_beard_is_hair_on_the_face_and_hangs_from_the_jaw(cf, monkeypatch):
    # (the user's first real camera test, 2026-12-27: "the beard is just a pic placed over my face it does not lock to
    # my mouth and move with it")
    monkeypatch.setattr(drawn, "ENGINE", True)
    monkeypatch.setattr(drawn, "FACES", True)
    info = cf.ARTWORK.info()
    assert {"beard", "stache"} <= set(info["paint"]) and "stache" not in info["props"]
    assert cf.kind_of("beard") == cf.kind_of("stache") == "paint"

    def worn(one):
        look = cf.Look()
        look.follow(one, 0.0, cf.W, cf.H)
        d = drawn.Drawn(cf.W, cf.H)
        cf.draw_filter(d, "beard", look, 0.4)
        return look, d

    front = meshed()
    jaw = list(front["mesh"])
    jaw[cf.JAW[0]], jaw[cf.JAW[1]] = (0.45, 0.55, 0.0), (0.55, 0.55, 0.0)
    front["mesh"] = jaw
    look, d = worn(front)
    assert [f.kind for f in d.faces] == [1]  # the hair, stretched over the face by the engine
    assert len(d.places) == 2  # what hangs below the chin, a half each side of it
    front = sum(p.w * abs(p.transform[0]) for p in d.places)
    turned = meshed(turn=40)
    jaw = list(turned["mesh"])
    jaw[cf.JAW[0]], jaw[cf.JAW[1]] = (0.47, 0.55, 0.0), (0.52, 0.55, 0.0)  # the far side of the jaw looks short
    turned["mesh"] = jaw
    _, d = worn(turned)
    sides = [p.w * abs(p.transform[0]) for p in d.places]
    assert sum(sides) < front and sides[0] != sides[1]


def test_headwear_goes_by_how_the_whole_head_sits(cf):
    # (user 2026-12-27: "a lot of the filters sit weird on my face": a head tilted 20 degrees read as nearly upright
    # from the ear-to-ear line alone, so hats and horns stood beside it)
    import math

    import numpy as np

    model = np.asarray(cf.HEAD_IS, float)
    for tilt, yaw in ((0.0, 0.0), (-20.0, 0.0), (15.0, 30.0)):
        a, b = math.radians(tilt), math.radians(yaw)
        roll = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        turn = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
        mesh = np.zeros((468, 3))
        mesh[list(cf.HEAD_AT)] = (model @ (roll @ turn).T) * 12 + (640, 360, 0)
        level, middle, (across, tall) = cf.head_fit(mesh)
        assert abs(math.degrees(level) - tilt) < 0.5
        assert abs(across - math.cos(b)) < 0.02 and abs(tall - 1) < 0.02  # narrower turned, as the head is
        top = (np.asarray(cf.HEAD_TOP) @ (roll @ turn).T) * 12 + (640, 360, 0)
        assert np.abs(middle - top[:2]).max() < 0.5
    mesh[list(cf.HEAD_AT), 0] = 1280 - mesh[list(cf.HEAD_AT), 0]  # a mirrored camera leans the other way
    assert abs(math.degrees(cf.head_fit(mesh)[0]) + 15.0) < 0.5


def test_a_first_garden_with_nothing_on_gives_way_to_the_next_ones_filter(cf, caplog):
    # (Dew, 0.7 test build 6: Main opened first with no filter, so Test Garden's Sloth Face was lost without a word)
    assert cf.adopt({"filter": "", "size": 120})
    assert cf.settings()["filter"] == "" and cf.settings()["size"] == 120
    with caplog.at_level("INFO"):
        assert cf.adopt({"filter": "sloth"})
        assert not cf.adopt({"filter": "fox"})  # one garden's choice is enough
    assert "Sloth" in caplog.text
    assert cf.settings()["filter"] == "sloth" and "keeps what is set" in caplog.text


def test_a_setting_the_streamer_changed_is_never_taken_over_by_an_old_leaf(cf):
    assert cf.adopt({"filter": ""})
    cf.change("size", 90)  # their own choice, with no filter on
    assert not cf.adopt({"filter": "sloth"})
    assert cf.settings()["filter"] == "" and cf.FROM_LEAF not in cf.settings()


def test_an_old_leaf_is_asked_about_once_not_every_second(cf, caplog):
    # (Dew, 0.7 test build 7: "a garden's old leaf had Sloth Face" came once a second while that garden was open)
    from types import SimpleNamespace

    cf.save({**cf.CritterFaces.defaults, "filter": "fox"})
    main, test = (SimpleNamespace(col=SimpleNamespace(sources=[], retired={cf.KIND: {"filter": f}})) for f in ("bear", "sloth"))
    with caplog.at_level("INFO"):
        for second, api in enumerate((test, test, test, main, main, test)):
            cf.read_chat(api, float(second))
    assert caplog.text.count("keeps what is set") == 2  # one line for each garden's leaf
    assert cf.settings()["filter"] == "fox"
    assert test.col.retired == {cf.KIND: {"filter": "sloth"}}  # the garden itself isn't changed


def test_it_is_worn_on_several_picked_cameras_at_once(cf):
    """(user 2026-12-28: "the option to add both vertical and horizontal so they both get trigger")"""
    import json

    from sprigcast.core import worn as on_camera

    for one in on_camera.all_on():
        on_camera.take_off(one.owner)
    cf.CritterFaces.save_settings({**cf.settings(), "cameras": ["wide", "tall"]})
    assert cf.put_on(["wide", "tall", "capture"]) == ["wide", "tall"]
    cf.wear("fox", "Fern")  # a viewer's pick shows on both
    for camera in ("wide", "tall"):
        cf.WEARERS[camera].draw([face()], 1280, 720, 10.0)
        assert "Fox" in cf.WEARERS[camera].status
    # the one camera picked in 0.7 test build 7 (v77) stays picked, and its Any Camera stays any
    for old, now in (("tall", ["tall"]), ("", [])):
        cf._file().write_text(json.dumps({"camera": old, "filter": "fox"}), "utf-8")
        cf._SAVED.clear()
        assert cf.settings()["cameras"] == now and cf.settings()["filter"] == "fox"
    cf.put_on([])


def test_a_filter_can_have_a_reward_of_its_own(cf, monkeypatch):
    """(user 2026-12-28: "option to add rewards for different filters")"""
    community = cf.community
    monkeypatch.setattr(community, "_this_accounts", lambda key, picked: picked)
    monkeypatch.setattr(community, "gated", lambda event, group, reward: "")
    settled = []
    monkeypatch.setattr(community.OwnReward, "settle", lambda self, ref, keep: settled.append((self.id, ref, keep)))
    before = len(community._REWARDS)
    s = {**cf.settings(), "reward_id": "typed",
         "filter_rewards": "sloth | r-sloth\nbanana | r-banana\nsloth | r-sloth-2\nfox | \nnot_a_filter | r-x"}
    cf._SETTINGS.update(s)
    cf.hold_rewards(s)
    cf.hold_rewards(s)  # (once a second) nothing piles up
    assert {k: r.id for k, r in cf.FILTER_REWARDS.items()} == {"sloth": "r-sloth", "banana": "r-banana", "sloth:2": "r-sloth-2"}
    assert len(community._REWARDS) == before + 3 and cf.REWARD.id == "typed"

    def redeem(reward, text="", platform="twitch"):
        return cf.heard(SimpleNamespace(kind="redeem", platform=platform, reward_id=reward, text=text, user="Fern", ref="1"))

    assert redeem("r-banana", "sloth") == "banana" and cf.PICK["name"] == "banana"  # its own filter, whatever is typed
    assert redeem("r-sloth-2") == "sloth" and settled == [("r-banana", "1", True), ("r-sloth-2", "1", True)]
    assert redeem("typed", "fox") == "fox" and redeem("someone-elses") is None and redeem("") is None
    assert redeem("r-sloth", platform="kick") is None
    s["filter_rewards"] = "banana | r-banana"  # rows taken out: those rewards do nothing any more
    cf.hold_rewards(s)
    assert redeem("r-sloth") is None and redeem("r-banana") == "banana" and len(community._REWARDS) == before + 1
    s["filter_rewards"] = ""
    cf.hold_rewards(s)


def test_viewers_pick_from_the_twitch_extension(cf, monkeypatch):
    """(user 2026-12-29) free ones and ones for Bits, one at a time; Bits are never spent on a filter nobody sees."""
    clock = [1000.0]
    monkeypatch.setattr(cf.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(cf, "engine_can", lambda: True)
    monkeypatch.setattr(cf, "warp_can", lambda: False)
    cf.WAITING.clear()
    cf._CHAT["last"] = cf.SEEN["at"] = float("-inf")
    s = cf._SETTINGS
    assert cf.extension_view(s) is None and cf.extension_boosts(s) == []  # off until the streamer turns it on
    assert not cf.extension_pick("twitch:1", "Fern", "crown")[0] and not cf.extension_boost("twitch:1", "Fern", "sloth")[0]
    s.update(extension=True, extension_prices="bear | 0\nfox | off\ncrown | 25\nnot_a_filter | 50\nlion | 7")
    view = cf.extension_view(s)
    prices = {row[0]: row[3] for row in view["faces"]}
    assert ["sloth", "Sloth Face", "Critters", 100] in view["faces"] and view["on"] is None and view["wait"] == 0
    assert prices["bear"] == 0 and prices["crown"] == 25 and prices["lion"] == 100 and "fox" not in prices
    assert prices["glasses"] == prices["love"] == prices["rainbow"] == 0 and prices["skull"] == prices["santa"] == 50
    assert prices["banana"] == prices["egg"] == 100 and "tiny" not in prices  # (this engine can't reshape a face)
    assert {row[0]: row[2] for row in cf.extension_boosts(s)} == {k: v for k, v in prices.items() if v}

    # the camera isn't showing: nothing goes on, and the extension keeps the Bits for the viewer
    assert view["shown"] is False and not cf.extension_boost("twitch:1", "Fern", "sloth")[0] and not cf.PICK
    cf.SEEN["at"] = clock[0]
    assert not cf.extension_pick("twitch:1", "Fern", "sloth")[0]  # not free
    assert cf.extension_pick("twitch:1", "Fern", "glasses") == (True, "Round Specs is on!") and "Round Specs" in cf.said[-1]
    view = cf.extension_view(s)
    assert view["on"][:2] == ["glasses", "Fern"] and view["wait"] == 30
    assert abs(view["on"][2] - (cf.time.time() + 30)) < 3
    assert not cf.extension_boost("twitch:2", "Moss", "sloth")[0] and not cf.extension_pick("twitch:2", "Moss", "bear")[0]

    clock[0] = cf.SEEN["at"] = 1031.0
    assert cf.extension_boost("twitch:2", "Moss", "sloth")[0] and cf.on_now(s, 1032.0) == "sloth"


def test_a_pick_made_with_bits_isnt_cut_short(cf, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(cf.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(cf.community, "gated", lambda event, group, reward: "")
    monkeypatch.setattr(cf.community.OwnReward, "settle", lambda self, ref, keep: None)
    from sprigcast import viewer_requests

    charged = []
    monkeypatch.setattr(viewer_requests, "charge", lambda key, cost: charged.append(cost) or "")
    cf.WAITING.clear()
    cf._CHAT["last"] = float("-inf")
    cf._SETTINGS.update(extension=True)
    cf.SEEN["at"] = clock[0]
    assert cf.extension_boost("twitch:2", "Moss", "santa")[0]
    chat = SimpleNamespace(text="!face fox", user="Fern", badges=(), platform="twitch", user_id="1")
    assert "Santa Hat is on for 30" in cf.from_chat(chat, 1000.0) and not charged
    monkeypatch.setattr(cf.REWARD, "id", "typed")
    event = SimpleNamespace(kind="redeem", platform="twitch", reward_id="typed", text="bunny", user="Fern", ref="1")
    assert cf.heard(event) == "bunny" and cf.on_now(cf._SETTINGS, 1029.0) == "santa"  # it waits its turn
    assert cf.on_now(cf._SETTINGS, 1031.0) == "bunny" and cf.PICK["by"] == "Fern"
    assert cf.on_now(cf._SETTINGS, 1062.0) == "sloth" and not cf.WAITING  # then the streamer's own


def test_without_its_pictures_yet_it_draws_nothing_and_never_fails(monkeypatch, tmp_path):
    """A build leaves them out (sprigcast/art_packs.py): from adding it until they're downloaded there are none."""
    from sprigcast.store import critter_faces as faces

    monkeypatch.setattr(faces, "_art_folder", lambda: tmp_path)
    monkeypatch.setattr(faces, "ARTWORK", faces._Art())
    for name in ("sloth", "banana", "glasses"):
        assert faces.CritterFaces.sample({"filter": name, "beauty": "soft"}, 0.25) is not None


def test_a_tiktok_gift_puts_its_filter_on_as_a_paid_pick(cf, monkeypatch):
    """(user 2026-12-30) a Filter Rewards row can name a TikTok gift (TikFinity, Windows): it goes on like a pick made
    with Bits, one sent during another paid pick waits its turn, and a row with only a gift holds no reward."""
    from sprigcast import chat_bot

    clock = [1000.0]
    monkeypatch.setattr(cf.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(cf, "GIFTS_ON", True)
    monkeypatch.setattr(cf.community, "ignored_event", lambda event: False)
    tiktok = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=None: tiktok.append((text, places)))
    cf.WAITING.clear()
    cf._GIFTS_SEEN.clear()
    s = cf._SETTINGS
    s["filter_rewards"] = "sloth | r1\nbunny |  | rose\nfox | r2 | money gun"
    assert cf.reward_rows(s) == [("sloth", "r1"), ("fox", "r2")]
    assert cf.gift_rows(s) == [("bunny", "rose"), ("fox", "money gun")]

    def sent(reward, who="Fern", ref=""):
        return SimpleNamespace(kind="cheer", platform="tiktok", reward=reward, user=who, user_id=who, id=ref)

    assert cf.heard(sent("Rose ×10", ref="a")) == "bunny" and cf.PICK["bits"] and cf.PICK["by"] == "Fern"
    assert tiktok[-1] == ("Fern gave the streamer Bunny!", ("tiktok",))
    assert cf.heard(sent("Rose ×10", ref="a")) == "seen"  # (the same gift heard twice)
    assert cf.heard(sent("Galaxy")) is None  # no row names it
    assert cf.heard(sent("Money Gun", "Moss", "b")) == "fox" and cf.on_now(s, 1010.0) == "bunny"  # it waits
    assert cf.heard(sent("Money Gun", "Moss", "c")) == "full"  # the same viewer and filter, already waiting
    assert "thanks for the Money Gun" in tiktok[-1][0]
    chat = SimpleNamespace(text="!face bear", user="Ash", badges=(), platform="twitch", user_id="9")
    assert "is on for" in cf.from_chat(chat, 1010.0)  # a free pick never cuts a gift's short
    clock[0] = 1031.0
    assert cf.on_now(s, 1031.0) == "fox" and cf.PICK["bits"] and cf.PICK["by"] == "Moss"
    cf.WAITING.clear()
    s["filter_rewards"] = "bear |  | lion\nsloth |  | lion"
    clock[0] = 2000.0
    assert cf.heard(sent("Lion", "Oak", "l1")) == "bear"  # (Peony) never by chance: the first row that names it
    monkeypatch.setattr(cf, "GIFTS_ON", False)
    assert cf.heard(sent("Rose", ref="d")) is None  # only where TikFinity runs
    names = [row[1] for row in cf.gift_choices()]
    assert names[0] == "None" and "Rose (1 coin)" in names


def test_a_saved_gift_stays_in_filter_rewards_where_it_isnt_offered(cf, monkeypatch):
    """On a Mac or Linux the table has no TikTok Gift column: a line saved with one on Windows comes out as it went in."""
    from sprigcast.app.table_editor import TableEditor

    columns = cf.CritterFaces.tables["filter_rewards"][:2]
    table = TableEditor("", columns)
    table.setText("bunny |  | rose\nsloth | r1")
    assert table.text().splitlines()[0].replace(" ", "") == "bunny||rose"
    wide = TableEditor("", (*columns, ("TikTok Gift", "choice", cf.gift_choices)))
    wide.setText("fox | r2 | my own gift")
    assert wide.text().split("|")[2].strip() == "my own gift".lower()


def test_a_long_gift_label_never_shows_a_cut_price(cf):
    """(Petal) in the narrow table "Money Gun (50…" read as 50 coins: closed, a label that won't fit is the name."""
    from PySide6.QtWidgets import QComboBox

    from sprigcast.app.table_editor import TableEditor

    table = TableEditor("", (*cf.CritterFaces.tables["filter_rewards"][:2], ("TikTok Gift", "choice", cf.gift_choices)))
    table.setText("banana |  | money gun")
    box = [b for b in table.findChildren(QComboBox) if b.currentData() == "money gun"][0]
    assert box.currentText() == "Money Gun (500 coins)" and box.itemData(box.currentIndex(), cf_short()) == "Money Gun"


def cf_short():
    from sprigcast.app.card import SHORT_ROLE

    return SHORT_ROLE


def test_a_gift_never_jumps_ahead_of_one_waiting(cf, monkeypatch):
    """(Marigold) a paid pick that ran out with nobody asking: the gift already waiting goes on first."""
    monkeypatch.setattr(cf, "GIFTS_ON", True)
    monkeypatch.setattr(cf.community, "ignored_event", lambda event: False)
    from sprigcast import chat_bot

    monkeypatch.setattr(chat_bot, "say", lambda text, places=None: None)
    cf.WAITING.clear()
    cf._GIFTS_SEEN.clear()
    s = {**cf._SETTINGS, "filter_rewards": "bunny |  | rose\nfox |  | galaxy"}

    def sent(reward, who):
        return SimpleNamespace(kind="cheer", platform="tiktok", reward=reward, user=who, user_id=who, id=who)

    assert cf.gift(sent("Rose", "A"), s, now=100.0) == "bunny"
    assert cf.gift(sent("Galaxy", "B"), s, now=101.0) == "fox" and len(cf.WAITING) == 1
    cf.gift(sent("Rose", "C"), s, now=131.0)
    assert cf.PICK["by"] == "B" and cf.WAITING == [("bunny", "C", True)]


def test_a_kick_reward_puts_its_filter_on_too(cf, monkeypatch):
    """(user 2026-12-30: "ones that have twitch rewards option, make sure it as a kick reward option as well")"""
    community = cf.community
    monkeypatch.setattr(community, "_this_accounts", lambda key, picked: picked)
    monkeypatch.setattr(community, "gated", lambda event, group, reward: "")
    settled, said = [], []
    for kind in (community.OwnReward, community.KickReward):
        monkeypatch.setattr(kind, "settle", lambda self, ref, keep: settled.append((self.id, keep)))
        monkeypatch.setattr(kind, "ensure", lambda self, picked=None, **_: setattr(self, "id", picked or ""))
    monkeypatch.setattr(community, "say_on", lambda place, text: said.append(place))
    before = len(community._REWARDS)
    s = {**cf.settings(), "reward_id": "typed", "kick_reward_id": "k-typed",
         "filter_rewards": "sloth | r-sloth | rose | k-sloth\nbanana |  |  | k-banana"}
    cf._SETTINGS.update(s)
    cf.WAITING.clear()
    cf.hold_rewards(s)
    cf.hold_rewards(s)
    assert cf.reward_rows(s) == [("sloth", "r-sloth")] and cf.gift_rows(s) == [("sloth", "rose")]
    assert {k: r.id for k, r in cf.KICK_FILTER_REWARDS.items()} == {"sloth": "k-sloth", "banana": "k-banana"}

    def redeem(reward, text="", platform="kick"):
        return cf.heard(SimpleNamespace(kind="redeem", platform=platform, reward_id=reward, text=text, user="Fern", ref="1"))

    assert redeem("k-banana") == "banana" and cf.PICK["name"] == "banana"
    assert redeem("k-typed", "fox") == "fox" and settled == [("k-banana", True), ("k-typed", True)]
    assert said == ["kick", "kick"]  # answered where it was redeemed
    assert redeem("k-banana", platform="twitch") is None and redeem("r-sloth") is None
    assert redeem("r-sloth", platform="twitch") == "sloth" and said[-1] == "twitch"
    cf.wear("bunny", "Moss", bits=True)  # a paid pick is on: the Kick one waits its turn
    assert redeem("k-banana") == "banana" and cf.PICK["name"] == "bunny" and cf.WAITING == [("banana", "Fern", False)]
    cf.WAITING.clear()
    s["filter_rewards"] = ""
    cf.hold_rewards(s)
    assert redeem("k-banana") is None and not cf.KICK_FILTER_REWARDS and len(community._REWARDS) == before


@pytest.mark.parametrize("gifts", [True, False])
def test_a_filter_rewards_line_keeps_all_four_parts(cf, monkeypatch, gifts):
    """Kick is the line's last part but the table's third column; TikTok Gift is only a column on Windows."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import table_editor

    QApplication.instance() or QApplication([])
    columns = cf.CritterFaces.tables["filter_rewards"][:3] + ((("TikTok Gift", "choice", cf.gift_choices, 2),) if gifts else ())
    old = "sloth | r1\nfox | r1 | rose\nbunny | r1 | rose | k1\nbanana |  |  | k1"
    table = table_editor.TableEditor(old, columns)
    assert [c[0] for c in table.columns][:3] == ["Filter", "Twitch Reward", "Kick Reward"]
    assert table.text() == old
    box = table.rows[0].boxes[2]
    box.addItem("Hydrate", "k9")
    box.setCurrentIndex(box.findData("k9"))
    assert [p.strip() for p in table.text().splitlines()[0].split("|")] == ["sloth", "r1", "", "k9"]
    table = table_editor.TableEditor(old, columns, gone={"kick", "tiktok"})  # no column for them, and nothing lost
    assert [c[0] for c in table.columns] == ["Filter", "Twitch Reward"] and table.text() == old


def test_no_kick_pick_without_kick_and_the_twitch_one_keeps_its_step(cf, monkeypatch):
    """(Poppy, PR 2972) signed out of Kick, its reward showed as an empty text box."""
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.app import accounts_page

    cls, steps = cf.CritterFaces, []
    for signed_in in ({"twitch", "kick"}, {"twitch"}):
        monkeypatch.setattr(accounts_page, "signed_in_as", lambda p, mine=signed_in: p if p in mine else "")
        d = SettingsDialog("Critter Faces", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
        try:
            assert ("kick_reward_id" in d.fields) is ("kick" in signed_in)
            assert d.values().get("kick_reward_id", "") == ""
            steps.append([title for title, card in d.step_cards.items() if card.isAncestorOf(d.fields["reward_id"])])
        finally:
            d.close()
    assert steps[0] == steps[1] and len(steps[0]) == 1


def test_a_typed_pick_is_answered_in_the_viewers_own_chat(cf, monkeypatch):
    """(Marigold, PR 2972) !face typed on Kick was answered on Twitch."""
    said = []
    monkeypatch.setattr(cf.community, "say_on", lambda place, text: said.append((place, text)))
    monkeypatch.setattr(cf, "hold_rewards", lambda s: None)
    message = SimpleNamespace(platform="kick", text="!face nothing_like_it", user="Fern", badges=(), notice=False)
    monkeypatch.setattr(cf, "FEED", SimpleNamespace(version=7, snapshot=lambda: (7, [SimpleNamespace(at=50.0, message=message)])))
    monkeypatch.setitem(cf._CHAT, "version", 6)
    monkeypatch.setitem(cf._CHAT, "seen", 40.0)
    cf.read_chat(None, 100.0)
    assert [place for place, _text in said] == ["kick"] and "nothing_like_it" in said[0][1]


def test_bunny_ears_are_set_into_the_head_however_it_tilts(cf):
    """The user's Bunny, 2027-01-02: on a tilted head one ear stood on the head's edge with a gap under it."""
    a, size, at = math.radians(35), 12.0, np.array([900.0, 500.0, 0.0])
    turn = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    mesh = np.zeros((468, 3))
    mesh[list(cf.HEAD_AT)] = np.array(cf.HEAD_IS) @ turn.T * size + at
    place = cf.head_pose(mesh)
    for spot in ((3.9, -9.5, 1.5), (-3.9, -9.5, 1.5)):  # a spot on the skull goes with the head
        assert place(spot) == pytest.approx((turn @ np.array(spot) * size + at)[:2], abs=0.01)
    mirrored = cf.head_pose(mesh * (-1, 1, 1))  # a mirrored camera: right in the picture is still right
    assert mirrored((3.9, -9.5, 1.5)) == pytest.approx(place((-3.9, -9.5, 1.5)) * (-1, 1), abs=0.01)
    bunny = {"side": 1, "size": 1.338, "spread": 0.326, "lift": 0.105, "box": [402, 37, 134, 320]}
    x, y, _ = cf.ear_spot(bunny)
    assert -10.5 < y < -7.5 and 3 < x < 4.5  # above the forehead, and inside the head's outline
    assert cf.ear_spot({**bunny, "side": -1})[0] == -x
    bear = cf.ARTWORK.info()["ears"]["bear"][1]
    assert cf.ear_spot(bear)[0] > x + 2  # a round ear: out at the side


def test_whiskers_dont_change_colour_by_turns(cf, monkeypatch):
    monkeypatch.setattr(cf, "engine_can", lambda: True)
    look, took = cf.Look(), []
    d = type("D", (), {"face_paint": lambda self, key, *a: took.append("deep" in key)})()
    look.mesh, look.live = [], None
    for skin in (0.52, 0.49, 0.51, 0.49, 0.53, 0.6, 0.52):  # the user's own cheeks, on the line between the two
        look.v = {"skin": skin}
        cf._paint(d, "bunny", look)
    assert took == [False, True, True, True, True, False, False]


def test_a_filter_is_as_dim_as_the_room(cf):
    from PySide6.QtGui import QColor, QImage

    assert cf.dim_for(None) == cf.dim_for(-1.0) == cf.dim_for(0.42) == 1.0  # not known, or a lit room: as it was drawn
    dim = cf.dim_for(0.21)
    assert 0.6 < dim < 0.72 and cf.dim_for(0.22, dim) == dim  # (a small change of light changes nothing)
    assert cf.dim_for(0.0) >= cf.DIM_MOST - cf.DIM_STEP
    white = QImage(8, 8, QImage.Format.Format_ARGB32_Premultiplied)
    white.fill(QColor(255, 255, 255))
    d = drawn.Drawn(100, 100)
    for key in ("cf:ear.webp", "cf:x:spark", "cf:paint-glam.webp"):
        d.image(key, white, 0, 0, 8, 8)
    cf.dimmed(d, dim)
    ear, spark, makeup = d.places
    assert ear.key != "cf:ear.webp" and abs(ear.image.pixelColor(4, 4).red() - 255 * dim) < 6
    assert spark.key == "cf:x:spark" and makeup.image.pixelColor(4, 4).red() == 255
    assert white.pixelColor(4, 4).red() == 255


def test_a_filter_switched_off_lets_its_pictures_go(cf, monkeypatch):
    from PySide6.QtGui import QImage

    ear = next(iter(cf.ARTWORK.info()["ears"]["bear"]))["file"]
    d = drawn.Drawn(100, 100)
    d.image(f"cf:{ear}", cf.ARTWORK.image(ear) or QImage(8, 8, QImage.Format.Format_ARGB32), 0, 0, 8, 8)
    cf.dimmed(d, 0.7)
    assert cf._DIMS and ear in cf.ARTWORK._images
    later = cf.time.monotonic() + cf.ARTWORK.KEEP_S + 1
    monkeypatch.setattr(cf.time, "monotonic", lambda: later)
    cf.read_chat(None, later)  # once a second, filter on or off
    assert not cf._DIMS and ear not in cf.ARTWORK._images


def test_the_gallery_says_when_no_face_is_found(cf):
    wearer, _ = worn(cf, now=10.0, filter="glasses")
    assert not cf.no_face(10.5)
    for i in range(50):
        worn(cf, now=10.0 + i / 10, filter="glasses")
    assert cf.no_face(15.0)
    worn(cf, now=15.1, found=[face()], filter="glasses")
    assert not cf.no_face(15.2)
