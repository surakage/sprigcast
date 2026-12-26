"""The shared pictures of the critters' moves: every move draws, differently, and stays near the two critters."""
import math

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast import critter_battle as cb  # noqa: E402
from sprigcast import critter_move_fx as fx  # noqa: E402

SIZE, START, END = 80, (150.0, 150.0), (330.0, 150.0)


@pytest.fixture(scope="module", autouse=True)
def app():
    yield QApplication.instance() or QApplication([])


def painted(move, t, start=START, end=END):
    image = QImage(480, 300, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    going = fx.draw(painter, move, t, start, end, SIZE)
    painter.end()
    alpha = np.frombuffer(image.constBits(), np.uint8).reshape(300, image.bytesPerLine())[:, 3:480 * 4:4]
    return going, alpha.copy()


def test_every_move_draws_and_stays_within_reach_of_the_two_critters():
    edge = math.ceil(SIZE * fx.REACH) + 1
    for move, known in cb.moves().items():
        assert 0.85 <= fx.length(move) <= 1.55 and 0 < fx.lands(move) < fx.length(move), move
        seen = 0
        for part in range(1, 12):
            going, alpha = painted(move, fx.length(move) * part / 12)
            assert going, move
            seen += int(alpha.any())
            assert not alpha[:, :int(START[0]) - edge].any() and not alpha[:, int(END[0]) + edge:].any(), (move, part)
            assert not alpha[:int(START[1]) - edge].any() and not alpha[int(START[1]) + edge:].any(), (move, part)
            if known["kind"] not in ("strike", "weaken"):  # its own move: nothing near the foe
                assert not alpha[:, int(START[0]) + edge:].any(), (move, part)
        assert seen >= 8, move
        assert not painted(move, fx.length(move) + 0.01)[0] and not painted(move, -0.1)[0], move


def test_moves_look_different_and_a_stronger_one_is_bigger_and_longer():
    assert {fx.look(m) for m in cb.moves()} == {"throw", "swipe", "spray", "drop", "rush", "storm", "shield", "rise",
                                                "streak", "motes", "cloud"}
    for move in fx.LOOKS:
        assert cb.moves()[move]["kind"] == "strike", move
    assert all(m in fx.LOOKS or fx.look(m) == known["look"] for m, known in cb.moves().items() if known["kind"] == "strike")
    assert fx.length("Ancient Grove") > fx.length("Leaf Swipe") and fx.strength("Tackle") == 0.0
    middle = {move: painted(move, fx.length(move) * 0.45)[1] for move in ("Leaf Swipe", "Vine Whip", "Spark", "Splash")}
    assert (middle["Leaf Swipe"] != middle["Vine Whip"]).any()  # two moves of one type and one look
    assert (middle["Spark"] != middle["Splash"]).any()
    assert int(painted("Ancient Grove", 0.3)[1].astype(bool).sum()) > int(painted("Leaf Swipe", 0.3)[1].astype(bool).sum())
    assert (painted("Spark", 0.4)[1] == painted("Spark", 0.4)[1]).all()  # the same picture for the same moment


def test_kept_pictures_are_small_placed_right_and_dropped_on_rest():
    fx.rest()
    assert fx.steps("Spark") == math.ceil(fx.length("Spark") / fx.STEP_S)
    got = fx.picture("Fire Slam", 7, SIZE, 180, 0)
    assert got is not None and got == fx.picture("Fire Slam", 7, SIZE, 181, 1)  # kept, and nearby places share it
    key, image, x, y = got
    assert key.startswith("move-fx:Fire Slam:7:") and image.width() <= 2.2 * SIZE and image.height() <= 2.2 * SIZE
    assert 180 - SIZE * fx.REACH - 2 <= x and x + image.width() <= 180 + SIZE * fx.REACH + 2  # around the foe
    assert fx.picture("Fire Slam", 99, SIZE, 180, 0) is None and fx.picture("Brace", 3, SIZE) is not None
    for step in range(fx.steps("Inferno Roar")):
        for far in range(0, 400, 40):
            fx.picture("Inferno Roar", step, SIZE, far, 0)
    assert sum(image.sizeInBytes() for image, _x, _y in fx._KEPT.values() if image is not None) <= fx.KEEP_BYTES
    assert fx._HELD[0] == sum(image.sizeInBytes() for image, _x, _y in fx._KEPT.values() if image is not None)
    fx.picture("Fire Slam", 7, SIZE, 180, 0)  # used again: it is kept last, so filling up drops others first
    assert next(reversed(fx._KEPT)) == key
    fx.rest()
    assert not fx._KEPT and fx._HELD[0] == 0


def test_every_effect_has_a_badge():
    for effect in cb.effects():
        image = QImage(40, 40, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        assert fx.badge(painter, effect, 20, 20, 32, 0.5)
        painter.end()
        key, kept = fx.badge_picture(effect, 32)
        assert key == f"effect-badge:{effect}:32" and kept.width() == 36
    image = QImage(40, 40, QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    assert not fx.badge(painter, "Hungry", 20, 20, 32) and fx.badge_picture("Hungry", 32) is None
    painter.end()
    fx.rest()


def test_every_effect_moves_on_the_critter_and_stays_close_to_it():
    edge = math.ceil(SIZE * 0.75) + 1
    for effect in cb.effects():
        frames = []
        for part in range(8):
            image = QImage(300, 300, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(0)
            painter = QPainter(image)
            assert fx.effect(painter, effect, fx.EFFECT_LOOP_S * part / 8, 150, 150, SIZE)
            painter.end()
            alpha = np.frombuffer(image.constBits(), np.uint8).reshape(300, image.bytesPerLine())[:, 3:300 * 4:4].copy()
            assert alpha.any(), (effect, part)
            assert not alpha[:150 - edge].any() and not alpha[150 + edge:].any(), (effect, part)
            assert not alpha[:, :150 - edge].any() and not alpha[:, 150 + edge:].any(), (effect, part)
            frames.append(alpha)
        assert any((frames[0] != other).any() for other in frames[1:]), effect  # it moves
        key, kept, x, y = fx.effect_picture(effect, 3, SIZE)
        assert key == f"effect-fx:{effect}:3:{SIZE}" and -edge <= x and x + kept.width() <= edge + 1
        assert fx.effect_picture(effect, 3 + fx.effect_steps(), SIZE)[0] == key  # the loop wraps
    image = QImage(10, 10, QImage.Format.Format_ARGB32_Premultiplied)
    painter = QPainter(image)
    assert not fx.effect(painter, "Hungry", 0.0, 5, 5, SIZE) and fx.effect_picture("Hungry", 0, SIZE) is None
    painter.end()
    fx.rest()


def test_a_signature_move_throws_its_own_thing():
    from PySide6.QtGui import QImage, QPainter

    def shot(move):
        image = QImage(360, 240, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        p = QPainter(image)
        assert fx.draw(p, move, fx.length(move) * 0.3, (100, 120), (260, 120), 120)
        p.end()
        return bytes(image.constBits())

    seen = set()
    for name, known in cb.moves().items():
        if "only" not in known:
            continue
        piece = known.get("piece", known["type"]).partition(":")[0]
        assert piece in fx.SHAPES or piece in fx.SHADES, name
        seen.add(piece)
    assert set(fx.SHAPES) <= seen  # no shape drawn for nobody
    assert shot("Coin Flick") != shot("Favorite Pebble") != shot("Special Delivery")  # same look, different things
    assert len({shot(cb.signature(num)) for num in range(1, 152)}) == 151

