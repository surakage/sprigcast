"""Show and Hide on a plugin's own Settings page and in a leaf's right-click menu (user 2026-12-09)."""

import pytest


@pytest.fixture
def app():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_the_card_writes_every_placement(app):
    from sprigcast.app.transition_card import TransitionCard
    from sprigcast.core.scene import LeafTransition, SceneItem

    a, b = SceneItem(source="ff"), SceneItem(source="ff")
    a.show_transition = LeafTransition(kind="slide", direction="up", duration_ms=400)
    card = TransitionCard([a, b])
    assert card.show.kind.value() == "slide" and card.show.side.currentData() == "up"
    assert card.show.time.value() == pytest.approx(0.4) and card.hide.kind.value() == "none"
    assert card.hide.side.isHidden()  # a side only for Slide and Swipe
    card.hide.kind.set_value("fade")
    card.hide.time.setValue(9.0)  # past the most: the box stops at 5 s
    assert card.apply()
    for item in (a, b):
        assert item.show_transition.kind == "slide" and item.show_transition.direction == "up"
        assert item.hide_transition.kind == "fade" and item.hide_transition.duration_ms == 5000
    assert not card.apply()  # nothing new


def test_the_menu_picks_and_keeps_the_time(app):
    from sprigcast.app.menu_look import V1Menu
    from sprigcast.app.transition_card import menu
    from sprigcast.core.scene import LeafTransition, SceneItem

    item = SceneItem(source="x")
    item.show_transition = LeafTransition(kind="fade", duration_ms=700)
    said = []
    m = V1Menu()
    menu(m, [item], lambda: said.append(1))
    show = m.actions()[0].menu()
    slide = [a for a in show.actions() if a.text() == "Slide"][0].menu()
    [a for a in slide.actions() if a.text() == "From Right"][0].trigger()
    assert item.show_transition.kind == "slide" and item.show_transition.direction == "right"
    assert item.show_transition.duration_ms == 700 and said == [1]
    [a for a in show.actions() if a.text() == "None"][0].trigger()
    assert item.show_transition is None
