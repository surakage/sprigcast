"""Upgrade Q1: a muted mic that hears talking on air shows an amber "You're Muted" note on Live, with Unmute."""

import pytest

pytest.importorskip("PySide6.QtWidgets")


def test_muted_note_shows_unmutes_and_hides():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.live_stage import StageCard

    app = QApplication.instance() or QApplication([])
    card = StageCard()
    card.resize(1000, 600)
    card.show()
    done = []
    card.show_muted("Mic", lambda: done.append(True))
    app.processEvents()
    note = card.muted_note
    assert note.isVisible() and "Mic" in note.words.text() and note.timer.isActive()
    assert 0 <= note.x() and note.x() + note.width() <= card.width()
    note.unmute.click()
    assert done == [True] and not note.isVisible()
    card.show_muted("Mic")  # no way to unmute: no button
    assert note.isVisible() and note.unmute.isHidden()
    card.close()

