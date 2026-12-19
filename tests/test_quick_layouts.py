"""(user 2026-12-16 "get live faster") One-click layouts for each canvas's shape."""
from sprigcast.core import quick_layouts
from sprigcast.core.scene import Scene, SceneItem

KINDS = {"cam": "camera", "game": "game_capture", "pic": "image"}
SIZES = {"cam": (1280, 720), "game": (1920, 1080), "pic": (500, 500)}


def _scene():
    return Scene(id="b", name="Main", canvas="horizontal",
                 items=[SceneItem(source="cam"), SceneItem(source="pic"), SceneItem(source="game")])


def _box(item, size):
    w = (size[0] - item.crop[0] - item.crop[2]) * item.scale
    h = (size[1] - item.crop[1] - item.crop[3]) * item.scale
    return round(item.x), round(item.y), round(w), round(h)


def near(a, b):
    """cover() rounds its crop down: a pixel or two past the box rather than a hairline gap."""
    return all(abs(x - y) <= 3 for x, y in zip(a, b))


def test_roles_pick_the_camera_and_the_game_over_a_picture():
    s = _scene()
    assert quick_layouts.roles(s.items, KINDS, SIZES) == (0, 2)
    s.items[2].visible = False
    assert quick_layouts.roles(s.items, KINDS, SIZES) == (0, 1)
    assert quick_layouts.roles(s.items, KINDS, {}) == (None, None)  # no pictures yet: nothing to place


def test_cam_corner_wide_and_tall():
    s = _scene()
    assert quick_layouts.arrange(s, "cam_corner", (0, 0, 1920, 1080), KINDS, SIZES) == 2
    game, cam = s.items[1], s.items[2]  # the camera moved on top of the game
    assert (game.source, cam.source) == ("game", "cam")
    assert near(_box(game, SIZES["game"]), (0, 0, 1920, 1080))
    x, y, w, h = _box(cam, SIZES["cam"])
    assert x + w <= 1923 and y + h <= 1083 and x > 1300 and y > 700 and abs(w - 1920 * 0.26) <= 3
    s = _scene()
    quick_layouts.arrange(s, "cam_corner", (0, 0, 1080, 1920), KINDS, SIZES)
    x, y, w, h = _box(next(i for i in s.items if i.source == "cam"), SIZES["cam"])
    assert near((w, h), (432, 432)) and x + w <= 1083 and y < 300  # square, top right


def test_game_and_cam_stacked_on_a_tall_canvas_without_gaps():
    s = _scene()
    quick_layouts.arrange(s, "game_cam", (0, 0, 1080, 1920), KINDS, SIZES)
    game = next(i for i in s.items if i.source == "game")
    cam = next(i for i in s.items if i.source == "cam")
    gx, gy, gw, gh = _box(game, SIZES["game"])
    assert (gx, gw, gy + gh) == (0, 1080, 1920) and game.crop == (0, 0, 0, 0)  # the whole game across the bottom
    assert near(_box(cam, SIZES["cam"]), (0, 0, 1080, gy))  # the camera fills the rest


def test_game_and_cam_side_by_side_and_just_chatting():
    s = _scene()
    quick_layouts.arrange(s, "game_cam", (0, 0, 1920, 1080), KINDS, SIZES)
    game = next(i for i in s.items if i.source == "game")
    cam = next(i for i in s.items if i.source == "cam")
    assert _box(game, SIZES["game"])[2] == 1440 and _box(cam, SIZES["cam"])[0] == 1440
    pic = next(i for i in s.items if i.source == "pic")
    assert (pic.x, pic.y, pic.scale) == (0, 0, 1.0)  # everything else stays where it was
    s = _scene()
    assert quick_layouts.arrange(s, "just_chatting", (0, 0, 1920, 1080), KINDS, SIZES) == 1
    assert near(_box(s.items[0], SIZES["cam"]), (0, 0, 1920, 1080))
    assert quick_layouts.arrange(Scene(id="e", name="E", canvas="horizontal"), "cam_corner", (0, 0, 1920, 1080),
                                 KINDS, SIZES) == 0
