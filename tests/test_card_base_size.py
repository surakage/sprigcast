"""(user 2026-12-08, from Dew's PC pass: "the scaling you did make that the base size from now on, shape that is")
The overlay family's cards start one width: 480 on a 1920 x 1080 canvas, 508 x PORTRAIT_GROW on a 1080 x 1920 one
(user 2026-12-25: overlays were too small on vertical), their height following each card's own shape."""

import importlib

import pytest

from sprigcast.core.scene import CARD_START, PORTRAIT_GROW, Canvas, Scene, SceneCollection, SourceConfig

CARDS = {"ad_break": "ad_break", "break_guard": "break_guard", "fan_crown": "fan_crown",
         "first_five": "first_five", "roll_call": "roll_call", "goal_tracker": "goal_tracker",
         "countdown": "countdown", "hydration": "hydration", "punishments": "punishments"}


def _cls(module: str):
    mod = importlib.import_module(f"sprigcast.store.{module}")
    return next(c for c in vars(mod).values()
                if isinstance(c, type) and c.__module__ == mod.__name__ and getattr(c, "own_sprig", None))


@pytest.mark.parametrize("module", sorted(CARDS))
def test_a_family_card_starts_480_wide_on_1080p_and_bigger_on_vertical(module):
    cls = _cls(module)
    assert cls.own_sprig_height == CARD_START
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080),
                                    Canvas(id="vertical", width=1080, height=1920)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")], active_scenes={"horizontal": "a"})
    col.sources.append(SourceConfig(id="card", kind=module, name="Card", settings={}))
    part = col.own_sprig(Scene(id="", name="", canvas="horizontal"), "card", tuple(cls.own_sprig), "Card",
                         cls.own_sprig_corner, cls.own_sprig_height, canvases=["horizontal", "vertical"])
    widths = {s.canvas: cls.own_sprig[0] * s.items[0].scale for s in col.shapes(part)}
    assert widths["horizontal"] == pytest.approx(480)
    assert widths["vertical"] == pytest.approx(508 * PORTRAIT_GROW)


def test_its_box_is_the_family_cards_own_shape():
    from sprigcast.core import cards

    from sprigcast.core import people_card

    assert _cls("roll_call").own_sprig == (700, people_card.TALL)  # (user 2026-12-09) the row of pictures
    assert _cls("fan_crown").own_sprig == (780, cards.H)
    assert _cls("ad_break").own_sprig == (569, cards.H)  # 440 x 170


def _horizontal_card(module: str):
    cls = _cls(module)
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080),
                                    Canvas(id="vertical", width=1080, height=1920)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")], active_scenes={"horizontal": "a"})
    col.sources.append(SourceConfig(id="card", kind=module, name="Card", settings={}))
    part = col.own_sprig(Scene(id="", name="", canvas="horizontal"), "card", tuple(cls.own_sprig), "Card",
                         cls.own_sprig_corner, cls.own_sprig_height, canvases=["horizontal"])
    return cls, col, part


def test_a_vertical_layout_made_later_starts_the_card_as_add_does():
    """(user 2026-12-25, picture of Follows and Subs on both canvases: "scaling issue between horizontal and
    vertical") a layout made for the vertical canvas afterwards shrank the card with the canvas (0.56x): it now
    starts as + Add starts it there."""
    cls, col, part = _horizontal_card("goal_tracker")
    tall = col.add_shape(part, "vertical", "card-v")
    assert cls.own_sprig[0] * tall.items[0].scale == pytest.approx(508 * PORTRAIT_GROW)


def test_a_garden_with_a_small_vertical_card_grows_it_once():
    cls, col, part = _horizontal_card("goal_tracker")
    tall = col.add_shape(part, "vertical", "card-v")
    item = tall.items[0]
    item.scale, item.x, item.y = 0.48, 760.0, 60.0  # as an older layout left it, near the top right
    before_right = item.x + cls.own_sprig[0] * item.scale
    assert col.fit_cards() == ["Card"]
    assert cls.own_sprig[0] * item.scale == pytest.approx(508 * PORTRAIT_GROW)
    assert item.x + cls.own_sprig[0] * item.scale == pytest.approx(min(before_right, 1080))  # kept its right edge
    assert item.y == pytest.approx(60.0)
    item.scale = 0.48  # made small again by hand: left alone from now on
    assert col.fit_cards() == [] and item.scale == 0.48
