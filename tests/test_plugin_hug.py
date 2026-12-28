"""A new plugin card's sprig starts cropped to the card (user 2026-12-06: "crop the margins so you have more
control of the movements and able to resize"), so it drags and resizes like any leaf, and the crop follows the
card until the user crops it by hand."""

import pytest

from sprigcast.core.scene import HUG, HUG_PAD, Canvas, Scene, SceneCollection, SourceConfig


def _world(width=1920, height=1080):
    col = SceneCollection(canvases=[Canvas(id="c", width=width, height=height)],
                          scenes=[Scene(id="b", name="B", canvas="c")], active_scenes={"c": "b"})
    col.sources.append(SourceConfig(id="card", kind="no_such_plugin", name="Card"))
    part = col.own_sprig(col.scene("b"), "card", (400, 200), "Card", "top_left")
    placed = col.scene("b").items[-1]
    return col, part, placed


def _on_canvas(col, part, placed, size):
    """The card's box on the canvas: (left, top, right, bottom)."""
    inner = part.items[0]
    w, h = inner.drawn_size(size)
    left = placed.x + (inner.x - placed.crop[0]) * placed.scale
    top = placed.y + (inner.y - placed.crop[1]) * placed.sy
    return left, top, left + w * placed.scale, top + h * placed.sy


def test_a_new_card_sprig_hugs_its_card_and_stays_where_it_was():
    col, part, placed = _world()
    inner = part.items[0]
    w, h = inner.drawn_size((400, 200))
    left, top, right, bottom = placed.crop
    assert left > 0 and top >= 0 and right >= 0 and bottom > 0
    assert abs((1920 - left - right) - (w + 2 * HUG_PAD)) <= 2 and abs((1080 - top - bottom) - (h + 2 * HUG_PAD)) <= 2
    assert abs(placed.x - inner.x) <= HUG_PAD + 1 and abs(placed.y - inner.y) <= HUG_PAD + 1
    box = _on_canvas(col, part, placed, (400, 200))
    assert abs(box[0] - inner.x) < 0.01 and abs(box[1] - inner.y) < 0.01  # the card shows where own_sprig put it
    assert col.source(placed.source).settings[HUG] == list(placed.crop)


def test_the_crop_follows_the_card_as_it_grows_and_the_card_stays_put():
    col, part, placed = _world()
    placed.x += 50  # dragged a little, then made bigger
    placed.scale = 1.5
    before = _on_canvas(col, part, placed, (400, 200))
    assert col.hug_cards({"card": (520, 200)})
    after = _on_canvas(col, part, placed, (520, 200))
    assert abs(after[0] - before[0]) < 0.01 and abs(after[1] - before[1]) < 0.01
    assert 1920 - placed.crop[0] - placed.crop[2] >= 520 * part.items[0].scale
    assert not col.hug_cards({"card": (520, 200)})  # nothing new: nothing moves


def test_a_crop_set_by_hand_is_left_alone():
    col, part, placed = _world()
    placed.crop = (0, 0, 0, 0)  # uncropped by hand
    assert not col.hug_cards({"card": (520, 200)})
    assert placed.crop == (0, 0, 0, 0) and HUG not in col.source(placed.source).settings


def test_full_canvas_overlays_are_not_cropped():
    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="B", canvas="c")], active_scenes={"c": "b"})
    col.sources.append(SourceConfig(id="snap", kind="no_such_plugin", name="Snap"))
    col.own_sprig(col.scene("b"), "snap", (1920, 1080), "Snap")
    placed = col.scene("b").items[-1]
    assert placed.crop == (0, 0, 0, 0) and HUG not in col.source(placed.source).settings


def test_the_engine_draws_a_hugged_card_straight_onto_the_bloom():
    """No whole-canvas picture of the sprig each frame (light, user 2026-11-22): the card's item goes into the
    bloom moved and scaled; a crop set by hand still draws the sprig whole so the cut shows."""
    from sprigcast import sprigcore
    from sprigcast.render import native_snapshot as ns

    col, part, placed = _world()
    placed.scale, placed.x = 0.5, 100.0
    hug = tuple(col.source(placed.source).settings[HUG])
    draws = [ns.SceneDraw("b", col.scene("b"), (1920, 1080)), ns.SceneDraw("p", part, (1920, 1080))]
    parts = {(placed.source, "b"): "p"}
    built = ns.build(draws, {}, parts, hugs={placed.source: hug}).struct
    bloom = built.scenes[0]
    first = built.items[bloom.first_item]
    assert bloom.item_count == 1 and first.part == 0 and first.source == sprigcore.key("card")
    inner = part.items[0]
    assert abs(first.x - (100 + (inner.x - hug[0]) * 0.5)) < 1e-3 and abs(first.scale - inner.scale * 0.5) < 1e-4
    placed.crop = (0, 0, 0, 0)  # cropped by hand: the sprig is drawn whole
    built = ns.build(draws, {}, parts, hugs={placed.source: hug}).struct
    assert built.items[built.scenes[0].first_item].part == sprigcore.key("p")


def test_the_crop_follows_a_card_that_got_shorter():
    """User 2026-12-08 ("why is the outline longer than the actual overlay"): a card redrawn shorter (the new card
    family) has its box shrink with it, so the outline never runs past the card."""
    col, part, placed = _world()
    before = _on_canvas(col, part, placed, (400, 200))
    assert col.hug_cards({"card": (400, 140)})
    left, top, right, bottom = placed.crop
    inner = part.items[0]
    assert abs((1080 - top - bottom) - (140 * inner.scale + 2 * HUG_PAD)) <= 2
    after = _on_canvas(col, part, placed, (400, 140))
    assert abs(after[0] - before[0]) < 0.01 and abs(after[1] - before[1]) < 0.01


def test_the_app_lets_the_crop_follow_the_card():
    """hug_cards is called each time the engine says what size the pictures are (it was lost once in a merge)."""
    from pathlib import Path

    import sprigcast.app.main_window as main_window

    text = Path(main_window.__file__).read_text(encoding="utf-8")
    assert "card_sizes = measured_sizes(event)" in text and "self.collection.hug_cards(card_sizes)" in text


def test_a_plugin_sprig_placed_by_hand_hugs_its_card(monkeypatch):
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow
    from sprigcast.core import source as source_mod
    from sprigcast.core.scene import PART_KIND, SceneItem

    monkeypatch.setattr(source_mod, "source_class", lambda kind: SimpleNamespace(own_sprig_corner="top_left"))
    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="B", canvas="c")], active_scenes={"c": "b"})
    col.sources.append(SourceConfig(id="card", kind="fan_crown", name="Card"))
    part = col.own_sprig(col.scene("b"), "card", (400, 200), "Card", "top_left", canvases=["c"])
    config = SourceConfig(id="p", kind=PART_KIND, name="Card", settings={"scene": part.id})
    col.sources.append(config)
    col.scene("b").items.append(SceneItem(source="p"))
    window = SimpleNamespace(collection=col, source_sizes={"card": (400, 200)}, _changed=lambda: None)
    MainWindow._hug_placed(window, config, part, col.scene("b"))
    placed = col.scene("b").items[-1]
    assert placed.crop != (0, 0, 0, 0) and config.settings[HUG] == list(placed.crop)
    w = 1920 - placed.crop[0] - placed.crop[2]
    assert abs(w - (400 * part.items[0].scale + 2 * HUG_PAD)) <= 2


def test_a_corner_card_wider_than_its_shape_stays_on_the_canvas(monkeypatch):
    # (sweep 2026-12-16) a Hydration card set bottom right is wider than its own_sprig shape: it ran off the right
    from types import SimpleNamespace

    from sprigcast.core import source as source_mod

    cls = SimpleNamespace(own_sprig=(400, 200), own_sprig_corner="bottom_right", own_sprig_height=None,
                          own_sprig_band=None)
    monkeypatch.setattr(source_mod, "source_class", lambda kind: cls if kind == "x_card" else None)
    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="B", canvas="c")], active_scenes={"c": "b"})
    col.sources.append(SourceConfig(id="card", kind="x_card", name="Card"))
    part = col.own_sprig(col.scene("b"), "card", (400, 200), "Card", "bottom_right")
    placed = col.scene("b").items[-1]
    right = _on_canvas(col, part, placed, (400, 200))[2]
    assert right <= 1920
    sizes = {"card": (600, 200)}  # its words made it wider
    col.keep_cards_put(sizes)
    col.hug_cards(sizes)
    assert _on_canvas(col, part, placed, (600, 200))[2] == pytest.approx(right)  # its right edge kept
    assert col.keep_cards_put(sizes) == (False, [])


def test_an_older_corner_card_is_only_noted(monkeypatch):
    # one placed before its places followed its width may have been set right by hand since: never moved
    from types import SimpleNamespace

    from sprigcast.core import source as source_mod
    from sprigcast.core.scene import CARD_W, SceneItem

    cls = SimpleNamespace(own_sprig=(400, 200), own_sprig_corner="bottom_right")
    monkeypatch.setattr(source_mod, "source_class", lambda kind: cls if kind == "x_card" else None)
    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          sources=[SourceConfig(id="card", kind="x_card", name="Card")],
                          scenes=[Scene(id="b", name="B", canvas="c", items=[SceneItem(source="card", x=1300)])],
                          active_scenes={"c": "b"})
    moved, touched = col.keep_cards_put({"card": (600, 200)})
    assert not moved and col.scene("b").items[0].x == 1300 and col.source("card").settings[CARD_W] == 600


def test_a_leaf_never_goes_into_a_plugins_own_sprig(monkeypatch):
    from types import SimpleNamespace

    from sprigcast.core import source as source_mod
    from sprigcast.core.scene import PART_KIND, SceneItem

    card = SimpleNamespace(own_sprig=(400, 200), own_sprig_corner="top_left")
    monkeypatch.setattr(source_mod, "source_class", lambda kind: card if kind == "break_guard" else None)

    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          sources=[SourceConfig(id="g", kind="break_guard", name="Guard"),
                                   SourceConfig(id="p", kind=PART_KIND, name="Guard", settings={"scene": "guard"})],
                          scenes=[Scene(id="b", name="BRB", canvas="c", items=[SceneItem(source="p")]),
                                  Scene(id="guard", name="Guard", canvas="c", kind="part",
                                        items=[SceneItem(source="g")])],
                          active_scenes={"c": "b"})
    assert col.bloom_sprig(col.scene("b")).id == "guard"  # what the bloom shows
    assert col.leaf_sprig(col.scene("b")) is None  # but a new camera gets a sprig of the bloom's own
    col.scene("guard").folder = col.plugins_folder("c").id
    col.sources.append(SourceConfig(id="cam", kind="color", name="Cam"))
    col.scene("guard").items.append(SceneItem(source="cam"))
    assert col.leaf_sprig(col.scene("b")) is None  # filed in Plugins: still the plugin's
    col.scene("guard").name = "BRB"
    assert col.leaf_sprig(col.scene("b")).id == "guard"  # named after the bloom: it's the bloom's


def test_a_saved_card_with_room_is_not_moved_when_it_is_measured_again(monkeypatch):
    # (Maple, build 16) showing T Plugins re-measured Chat Word Counter: it moved from x 320 to 198
    from types import SimpleNamespace

    from sprigcast.core import source as source_mod
    from sprigcast.core.scene import CARD_W, SceneItem

    cls = SimpleNamespace(own_sprig=(560, 200), own_sprig_corner="top_left")
    monkeypatch.setattr(source_mod, "source_class", lambda kind: cls if kind == "x_card" else None)
    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          sources=[SourceConfig(id="card", kind="x_card", name="Card", settings={CARD_W: 560.0})],
                          scenes=[Scene(id="b", name="B", canvas="c", items=[SceneItem(source="card", x=320)])],
                          active_scenes={"c": "b"})
    moved, _touched = col.keep_cards_put({"card": (804, 200)})  # wider: still well inside the canvas
    assert not moved and col.scene("b").items[0].x == 320 and col.source("card").settings[CARD_W] == 804
    moved, _ = col.keep_cards_put({"card": (536, 200)})  # narrower: stays too
    assert not moved and col.scene("b").items[0].x == 320
    moved, _ = col.keep_cards_put({"card": (1700, 200)})  # would run off the right: pulled in just enough
    assert moved and col.scene("b").items[0].x == pytest.approx(220)


def test_a_card_pushed_in_from_the_edge_goes_back_when_it_shrinks(monkeypatch):
    # (Dew, 0.7 build 3 PC) Ad Break's Ads Playing grew the card from 560 to 638: x 1402 -> 1336, and it stayed at
    # 1336 when the card shrank again, so each growth could push it further left
    from types import SimpleNamespace

    from sprigcast.core import source as source_mod
    from sprigcast.core.scene import CARD_PUSHED, CARD_W, SceneItem

    cls = SimpleNamespace(own_sprig=(560, 200), own_sprig_corner="top_right")
    monkeypatch.setattr(source_mod, "source_class", lambda kind: cls if kind == "x_card" else None)
    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          sources=[SourceConfig(id="card", kind="x_card", name="Card", settings={CARD_W: 560.0})],
                          scenes=[Scene(id="b", name="B", canvas="c", items=[SceneItem(source="card", x=1340)])],
                          active_scenes={"c": "b"})
    item = col.scene("b").items[0]
    moved, _ = col.keep_cards_put({"card": (638, 200)})  # past the right edge: pushed in
    assert moved and item.x == pytest.approx(1262)  # on the right: its right edge kept
    moved, _ = col.keep_cards_put({"card": (560, 200)})  # back to its size: back where it was
    assert moved and item.x == pytest.approx(1340) and CARD_PUSHED not in col.source("card").settings
    for _ in range(3):  # growing and shrinking again and again doesn't walk it left
        col.keep_cards_put({"card": (638, 200)})
        col.keep_cards_put({"card": (560, 200)})
    assert item.x == pytest.approx(1340)
    col.keep_cards_put({"card": (638, 200)})
    item.x = 1000  # then dragged left by hand: it stays where it was put
    col.keep_cards_put({"card": (560, 200)})
    assert item.x == 1000 and CARD_PUSHED not in col.source("card").settings


@pytest.mark.parametrize("where, keeps", [(320, "left"), (760, "center"), (1500, "right")])
def test_a_card_in_its_own_corner_sprig_keeps_the_edge_nearest_where_it_shows(monkeypatch, where, keeps):
    # (Maple, build 18) Chat Word Counter sits top right in its own sprig; once T Plugins drew it, it measured
    # 576 wide (was 520) and the card the user had set on the left moved from x 320 to 198
    from types import SimpleNamespace

    from sprigcast.core import source as source_mod

    cls = SimpleNamespace(own_sprig=(520, 120), own_sprig_corner="top_right")
    monkeypatch.setattr(source_mod, "source_class", lambda kind: cls if kind == "x_card" else None)
    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="B", canvas="c")], active_scenes={"c": "b"})
    col.sources.append(SourceConfig(id="card", kind="x_card", name="Card"))
    part = col.own_sprig(col.scene("b"), "card", (520, 120), "Card", "top_right")
    placed = col.scene("b").items[-1]
    col._mark_card_box("card", (520, 120))
    placed.scale = 0.5  # set smaller by the user, then dragged
    shift = where - _on_canvas(col, part, placed, (520, 120))[0]
    placed.x += shift
    before = _on_canvas(col, part, placed, (520, 120))

    moved, _ = col.keep_cards_put({"card": (576, 120)})
    col.hug_cards({"card": (576, 120)})
    after = _on_canvas(col, part, placed, (576, 120))
    assert after[1] == pytest.approx(before[1], abs=0.01)
    assert after[2] - after[0] == pytest.approx((576 * part.items[0].scale) * placed.scale, abs=0.5)
    edge = {"left": (after[0], before[0]), "right": (after[2], before[2]),
            "center": ((after[0] + after[2]) / 2, (before[0] + before[2]) / 2)}[keeps]
    assert edge[0] == pytest.approx(edge[1], abs=0.6)


def test_a_card_moved_in_its_sprig_still_moves_on_the_canvas():
    col, part, placed = _world()
    before = _on_canvas(col, part, placed, (400, 200))
    part.items[0].x += 100  # moved in the sprig editor: same size
    assert col.hug_cards({"card": (400, 200)})
    after = _on_canvas(col, part, placed, (400, 200))
    assert after[0] == pytest.approx(before[0] + 100, abs=0.01)


def test_a_card_that_has_not_drawn_yet_is_not_moved(monkeypatch):
    # (Maple, build 19) on every start, cards not drawn yet reported their start width (Hydration 640, Streamer
    # Punishments 900) and their places moved: Hydration x 320 to 216, Punishments x 320 to 0, for good
    from types import SimpleNamespace

    from sprigcast.app.main_window import measured_sizes
    from sprigcast.core import source as source_mod
    from sprigcast.core.events import SourceInfo

    cls = SimpleNamespace(own_sprig=(520, 120), own_sprig_corner="top_right")
    monkeypatch.setattr(source_mod, "source_class", lambda kind: cls if kind == "x_card" else None)
    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="B", canvas="c")], active_scenes={"c": "b"})
    col.sources.append(SourceConfig(id="card", kind="x_card", name="Card"))
    part = col.own_sprig(col.scene("b"), "card", (520, 120), "Card", "top_right")
    placed = col.scene("b").items[-1]
    col._mark_card_box("card", (520, 120))
    before = (placed.x, placed.y, tuple(placed.crop), dict(col.source("card").settings))

    event = SourceInfo(sizes={"card": (1700, 120), "cam": (1920, 1080)}, statuses={}, unmeasured=frozenset({"card"}))
    sizes = measured_sizes(event)
    assert sizes == {"cam": (1920, 1080)}
    moved, touched = col.keep_cards_put(sizes)
    assert not moved and not touched and not col.hug_cards(sizes)
    assert (placed.x, placed.y, tuple(placed.crop), dict(col.source("card").settings)) == before
    assert measured_sizes(SourceInfo(sizes={"card": (560, 120)}, statuses={})) == {"card": (560, 120)}


@pytest.fixture
def follows(monkeypatch):
    from types import SimpleNamespace

    from sprigcast.core import source as core_source

    monkeypatch.setattr(core_source, "source_class", lambda kind: SimpleNamespace(
        box_follows=kind == "no_such_plugin", own_sprig=(400, 200), own_sprig_corner="top_left"))


@pytest.mark.parametrize("x, share", [(20, 0.0), (760, 0.5), (1500, 1.0)])
def test_a_box_that_changes_from_alert_to_alert_never_walks(follows, x, share):
    """(user 2026-12-22) an alert's box is its own picture's: its place keeps its edge (or middle) through any number of
    sizes, and comes back to the very same spot."""
    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="B", canvas="c")], active_scenes={"c": "b"})
    col.sources.append(SourceConfig(id="card", kind="no_such_plugin", name="Card"))
    from sprigcast.core.scene import SceneItem

    item = SceneItem(source="card", x=float(x), y=440.0)
    col.scene("b").items.append(item)
    assert col.keep_cards_put({"card": (400, 200)}) == (False, [col.source("card")])  # noted, not moved
    held = x + 400 * share
    for size in ((900, 260), (360, 640), (1700, 300), (120, 900), (640, 360), (400, 200)) * 3:
        moved, _ = col.keep_cards_put({"card": size})
        assert moved and 0 <= item.x and item.x + size[0] <= 1920.01 and 0 <= item.y
        if size[0] < 700:
            assert abs(item.x + size[0] * share - held) < 0.01
        assert not col.keep_cards_put({"card": size})[0]
    assert (item.x, item.y) == (float(x), 440.0)


def test_a_stretch_made_for_the_last_picture_ends_with_it(follows):
    col, part, placed = _world()
    col.keep_cards_put({"card": (400, 200)})
    col.hug_cards({"card": (400, 200)})
    part.items[0].scale_y, placed.scale_y = 2.0, 3.0
    col.keep_cards_put({"card": (400, 200)})
    assert part.items[0].scale_y == 2.0  # the same picture: theirs to stretch
    col.keep_cards_put({"card": (640, 360)})
    col.hug_cards({"card": (640, 360)})
    assert part.items[0].scale_y is None and placed.scale_y is None
    before = placed.x, placed.y
    for size in ((300, 300), (900, 260), (640, 360)):
        col.keep_cards_put({"card": size})
        col.hug_cards({"card": size})
    assert abs(placed.x - before[0]) <= 1 and abs(placed.y - before[1]) <= 1


def _loose_world(monkeypatch, own_sprig=(400, 200), corner="top_left", extra=None):
    """A bloom with a plugin's sprig placed whole, its card's size not known yet: + Add › Plugin Sprig."""
    from types import SimpleNamespace

    from sprigcast.core import source as source_mod
    from sprigcast.core.scene import PART_KIND, SceneItem

    monkeypatch.setattr(source_mod, "source_class", lambda kind: SimpleNamespace(
        own_sprig=own_sprig, own_sprig_corner=corner) if kind == "fan_crown" else SimpleNamespace())
    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="B", canvas="c")], active_scenes={"c": "b"})
    col.sources.append(SourceConfig(id="card", kind="fan_crown", name="Card"))
    part = col.own_sprig(col.scene("b"), "card", own_sprig, "Card", corner, canvases=["c"])
    config = SourceConfig(id="p", kind=PART_KIND, name="Card", settings={"scene": part.id})
    col.sources.append(config)
    if extra is not None:
        col.sources.append(extra)
        part.items.append(SceneItem(source=extra.id))
    col.scene("b").items.append(SceneItem(source="p"))
    return col, part, config, col.scene("b").items[-1]


def test_a_card_placed_before_its_size_is_known_gets_its_box(monkeypatch):
    """(user 2026-12-28) "the box to resize does not match the size of the overlay": 1920x1080 round a small card."""
    col, part, config, placed = _loose_world(monkeypatch)
    placed.scale, placed.x, placed.y = 0.8, 60.0, 40.0  # moved and resized in a garden saved that way
    before = _on_canvas(col, part, placed, (400, 200))
    assert col.fit_boxes({})  # nothing has drawn yet
    assert config.settings[HUG] == list(placed.crop)
    w, h = placed.drawn_size((1920, 1080))
    card_w, card_h = part.items[0].drawn_size((400, 200))
    assert abs(w - (card_w + 2 * HUG_PAD) * 0.8) <= 2 and abs(h - (card_h + 2 * HUG_PAD) * 0.8) <= 2
    after = _on_canvas(col, part, placed, (400, 200))
    assert all(abs(a - b) < 0.01 for a, b in zip(before, after))  # nothing moved on the canvas
    assert not col.fit_boxes({"card": (400, 200)})
    assert col.hug_cards({"card": (520, 200)})  # and it follows the card from now on


def test_a_plugin_that_fills_the_canvas_keeps_its_box(monkeypatch):
    col, _part, config, placed = _loose_world(monkeypatch, own_sprig=(1920, 1080), corner=None)
    assert not col.fit_boxes({"card": (1920, 1080)})
    assert placed.crop == (0, 0, 0, 0) and HUG not in config.settings


@pytest.mark.parametrize("change", [{"rotation": 10.0}, {"flip_x": True}, {"crop": (5, 0, 0, 0)},
                                    {"bounds": "fit", "bounds_size": (300.0, 300.0)}])
def test_a_place_the_user_shaped_is_left_alone(monkeypatch, change):
    col, _part, config, placed = _loose_world(monkeypatch)
    for key, value in change.items():
        setattr(placed, key, value)
    was = placed.model_copy(deep=True)
    assert not col.fit_boxes({"card": (400, 200)}) and placed == was and HUG not in config.settings


def test_a_sprig_waits_until_everything_in_it_has_a_size(monkeypatch):
    col, _part, _config, placed = _loose_world(monkeypatch, extra=SourceConfig(id="cam", kind="camera", name="Cam"))
    assert not col.fit_boxes({"card": (400, 200)}) and placed.crop == (0, 0, 0, 0)
    assert col.fit_boxes({"card": (400, 200), "cam": (640, 360)}) and any(placed.crop)


def test_uncropped_by_hand_stays_whole_until_reset(monkeypatch):
    col, _part, config, placed = _loose_world(monkeypatch)
    col.fit_boxes({})
    hug = placed.crop
    col.uncrop(placed)
    assert placed.crop == hug  # only the hug: Uncrop has nothing to bring back
    placed.crop = (0, 0, 0, 0)  # Alt-dragged open
    assert not col.hug_cards({"card": (400, 200)}) and not col.fit_boxes({"card": (400, 200)})
    assert placed.crop == (0, 0, 0, 0)
    col.uncrop(placed)
    assert col.fit_boxes({"card": (400, 200)}) and placed.crop == hug


def test_the_hug_lasts_through_another_canvas_size(monkeypatch):
    col, _part, config, placed = _loose_world(monkeypatch)
    col.fit_boxes({})
    col.resize_canvas("c", 1280, 720)
    assert col.hugging(placed) and config.settings[HUG] == list(placed.crop)


def test_the_app_fits_the_boxes():
    from pathlib import Path

    import sprigcast.app.main_window as main_window

    assert "self.collection.fit_boxes(card_sizes, event.sizes)" in Path(main_window.__file__).read_text(encoding="utf-8")


def _thing_world(*things):
    """A bloom with one sprig placed whole, holding things: (kind, x, y, item changes)."""
    from sprigcast.core.scene import PART_KIND, SceneItem

    col = SceneCollection(canvases=[Canvas(id="c", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="B", canvas="c"), Scene(id="part", name="S", canvas="c", kind="part")],
                          active_scenes={"c": "b"})
    part = col.scene("part")
    for n, (kind, x, y, more) in enumerate(things):
        col.sources.append(SourceConfig(id=f"t{n}", kind=kind, name=kind))
        part.items.append(SceneItem(source=f"t{n}", x=float(x), y=float(y), **more))
    config = SourceConfig(id="p", kind=PART_KIND, name="S", settings={"scene": "part"})
    col.sources.append(config)
    col.scene("b").items.append(SceneItem(source="p"))
    return col, part, config, col.scene("b").items[0]


def _corners(col, part, placed, n, size):
    """Where a thing in the sprig shows on the bloom, through its placement (turned and flipped too)."""
    import math

    canvas = col.canvas("c")
    w, h = placed.drawn_size((canvas.width, canvas.height))
    px, py = placed.pin((canvas.width, canvas.height))
    turn = math.radians(placed.rotation)
    out = []
    for x, y in part.items[n].box(size):
        x, y = (x - placed.crop[0]) * placed.scale, (y - placed.crop[1]) * placed.sy
        x, y = (w - x if placed.flip_x else x), (h - y if placed.flip_y else y)
        dx, dy = x + placed.x - px, y + placed.y - py
        out.append((px + dx * math.cos(turn) - dy * math.sin(turn), py + dx * math.sin(turn) + dy * math.cos(turn)))
    return out


def _same(a, b):
    return all(abs(p - q) < 0.01 for one, two in zip(a, b) for p, q in zip(one, two))


@pytest.mark.parametrize("kind", ["text", "color", "image", "camera"])
def test_one_thing_and_a_group_get_their_box(kind):
    """(user 2026-12-28 "fix all that does the same thing") a Text's box was 1920x1080 round 182x56."""
    col, part, _config, placed = _thing_world((kind, 100, 80, {}), ("color", 900, 500, {"scale": 0.5}))
    placed.x, placed.y, placed.scale = 40.0, 30.0, 0.8
    sizes = {"t0": (180, 56), "t1": (400, 300)}
    before = [_corners(col, part, placed, n, sizes[f"t{n}"]) for n in (0, 1)]
    assert col.fit_boxes(sizes)
    w, h = placed.drawn_size((1920, 1080))
    assert abs(w - (1000 + 2 * HUG_PAD) * 0.8) < 2 and abs(h - (570 + 2 * HUG_PAD) * 0.8) < 2
    assert all(_same(was, _corners(col, part, placed, n, sizes[f"t{n}"])) for n, was in enumerate(before))
    assert not col.fit_boxes(sizes) and not col.hug_cards(sizes)


@pytest.mark.parametrize("change", [{}, {"rotation": 30.0}, {"flip_x": True}, {"flip_y": True, "rotation": -90.0},
                                    {"align": "bottom_right", "rotation": 45.0}, {"scale_y": 0.4}])
def test_nothing_moves_as_a_things_box_follows_it(change):
    from sprigcast.core.scene import HUG_THING

    col, part, config, placed = _thing_world(("text", 700, 400, {}))
    assert col.fit_boxes({"t0": (200, 60)})
    for key, value in change.items():
        setattr(placed, key, value)
    placed.scale = 0.7
    for x, size in ((700, (520, 60)), (300, (520, 200)), (-50, (520, 200)), (300, (200, 60)), (300, (1900, 60))):
        part.items[0].x = float(x)
        before = _corners(col, part, placed, 0, size)
        col.hug_cards({"t0": size})
        assert _same(before, _corners(col, part, placed, 0, size))
        if x < 0:  # past the sprig's own edge: whole again, so the part past it stays cut
            assert placed.crop == (0, 0, 0, 0) and HUG not in config.settings and HUG_THING not in config.settings
            placed.rotation, placed.flip_x, placed.flip_y = 0.0, False, False
            part.items[0].x = 300.0
            assert col.fit_boxes({"t0": size})


def test_a_clock_does_not_change_the_garden_every_second():
    col, _part, _config, placed = _thing_world(("text", 700, 400, {}))
    col.fit_boxes({"t0": (200, 60)})
    assert col.hug_cards({"t0": (212, 60)})
    crop = placed.crop
    for w in (205, 200, 212, 198, 210):
        assert not col.hug_cards({"t0": (w, 60)}) and placed.crop == crop
    assert col.hug_cards({"t0": (100, 60)}) and placed.crop != crop


def test_a_sprig_in_a_sprig_and_a_group_of_sprigs():
    """Video Requests and Random Clip Player put their player in a sprig of its own, inside theirs."""
    from sprigcast.core.scene import PART_KIND, SceneItem

    col, _part, _config, placed = _thing_world(("camera", 300, 200, {}))
    col.scenes.append(Scene(id="group", name="G", canvas="c", kind="part", items=[SceneItem(source="p")]))
    col.scene("b").items[0] = outer = SceneItem(source="g")
    col.sources.append(SourceConfig(id="g", kind=PART_KIND, name="G", settings={"scene": "group"}))
    assert col.fit_boxes({"t0": (640, 360)})  # both at once
    inner = col.scene("group").items[0]
    assert inner.drawn_size((1920, 1080)) == (644, 364) and outer.drawn_size((1920, 1080)) == (648, 368)
    assert not col.hug_cards({"t0": (640, 360)})  # (the engine's report may not name a sprig in it)


def test_what_is_hidden_here_or_has_live_states_is_left_out():
    col, part, config, placed = _thing_world(("text", 700, 400, {}), ("color", 100, 100, {}))
    config.settings = {**config.settings, "hide": ["t1"]}
    assert col.fit_boxes({"t0": (200, 60), "t1": (400, 300)}) and placed.drawn_size((1920, 1080)) == (204, 64)
    from sprigcast.core.scene import SprigState

    col, part, _config, placed = _thing_world(("text", 700, 400, {}))
    part.states.append(SprigState(name="One"))
    assert not col.fit_boxes({"t0": (200, 60)})


def test_a_copied_bloom_shares_the_box():
    col, _part, _config, placed = _thing_world(("text", 700, 400, {}))
    col.scenes.append(col.scene("b").model_copy(deep=True, update={"id": "b2", "name": "B copy"}))
    twin = col.scene("b2").items[0]
    assert col.fit_boxes({"t0": (200, 60)}) and any(placed.crop) and twin.crop == placed.crop and twin.x == placed.x
    twin.crop = (720, 410, 1000, 600)  # cropped by hand there: theirs, the other keeps following
    assert col.hug_cards({"t0": (400, 60)}) and col.hugging(placed) and twin.crop == (720, 410, 1000, 600)


def test_reset_crop_leaves_it_where_it_was():
    col, part, _config, placed = _thing_world(("text", 700, 400, {}))
    col.fit_boxes({"t0": (200, 60)})
    before = _corners(col, part, placed, 0, (200, 60))
    left, top, right, bottom = placed.crop
    placed.crop, placed.x = (left + 50, top, right, bottom), placed.x + 50  # its left side cut by hand
    col.hug_cards({"t0": (200, 60)})
    col.uncrop(placed)
    assert _same(before, _corners(col, part, placed, 0, (200, 60)))
    assert col.fit_boxes({"t0": (200, 60)}) and placed.crop == (left, top, right, bottom)


def test_the_box_does_not_limit_where_things_go_in_the_sprig():
    """Fit and Fill on a Text opened in its sprig use the canvas, not the box round the Text."""
    col, part, _config, _placed = _thing_world(("text", 700, 400, {}))
    col.fit_boxes({"t0": (200, 60)})
    assert col.view_region(part) == pytest.approx((1.0, 0.0, 0.0, 0.0, 0.0, 1920.0, 1080.0))
