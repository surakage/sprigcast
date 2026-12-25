"""Closed pop-ups leave nothing behind, and a page being made never shows a loose window (Hemlock, 2026-12-25)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _gone(app) -> None:
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def _new(before: list[QWidget]) -> list[QWidget]:
    return [w for w in QApplication.topLevelWidgets() if not any(w is old for old in before)]


def test_a_bare_pop_up_takes_its_unused_parts_with_it(app):
    from sprigcast.app.transitions_panel import PopUp

    before = QApplication.topLevelWidgets()  # (other tests' windows can go meanwhile: only new ones count)
    pop = PopUp("Garden check", None, bare=True)
    pop.add_tab("garden", "Garden check", QWidget())
    pop.show()
    app.processEvents()
    assert pop.title_label.isHidden() and pop.done_button.isHidden() and pop.tabs["garden"].isHidden()
    assert _new(before) == [pop]
    pop.accept()
    pop.deleteLater()
    _gone(app)
    assert _new(before) == []


def test_a_pop_up_made_for_a_page_puts_its_card_there_and_the_next_one_keeps_its_own(app):
    from sprigcast.app.card import CardDialog, placed_in

    page = QWidget()
    spot = QVBoxLayout(page)
    with placed_in(spot, "#popCard { background: transparent; }"):
        hosted = CardDialog("Rewards", page)
        own = CardDialog("Its own", page)
    after = CardDialog("Later", page)
    assert spot.indexOf(hosted._card) == 0 and hosted._card.isHidden()  # shown once it's filled
    assert hosted._card.styleSheet() == "#popCard { background: transparent; }"
    hosted.flat_shell()
    assert hosted._card.styleSheet() == "#popCard { background: transparent; }"  # not styled a second time
    assert own._card.window() is own and after._card.window() is after
    page.deleteLater()
    _gone(app)


class _Loose(QObject):
    """Every widget that comes up as a window of its own."""

    def __init__(self):
        super().__init__()
        self.seen: list[str] = []

    def eventFilter(self, thing, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Show and isinstance(thing, QWidget) and thing.isWindow():
            self.seen.append(type(thing).__name__)
        return False


def test_the_voice_store_never_shows_a_loose_button(app):
    from sprigcast.app.voices_window import VoicesWindow
    from sprigcast.core.scene import Canvas, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=[], scenes=[])
    loose = _Loose()
    app.installEventFilter(loose)
    try:
        window = VoicesWindow(col, "store", try_voice=lambda voice, seconds: None)
        for page in ("store", "yours", "make"):
            window._show(page)
    finally:
        app.removeEventFilter(loose)
    assert loose.seen == []
    cell = next(iter(window.cells.values()))
    assert not cell.try_it.isHidden()
    window.deleteLater()
    _gone(app)
