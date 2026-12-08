"""A new plugin card's sprig starts cropped to the card (user 2026-12-06: "crop the margins so you have more
control of the movements and able to resize"), so it drags and resizes like any leaf, and the crop follows the
card until the user crops it by hand."""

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
    assert "self.collection.hug_cards(event.sizes)" in text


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
