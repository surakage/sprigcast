"""Tools → Rewards → Queues (user 2026-12-08): the list, pausing, adding and removing a queue."""

import pytest

from sprigcast import community


@pytest.fixture
def page(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    community._QUEUES.clear()
    from sprigcast.app.reward_queues import QueuesPage

    said = []
    p = QueuesPage(lambda words, warn=False: said.append((words, warn)))
    p.said = said
    p.fill()
    yield p
    p.stop()
    community._QUEUES.clear()


def test_redemptions_is_there_and_built_in(page):
    assert list(page.rows) == [community.MAIN_QUEUE]
    assert page.title.text() == community.MAIN_QUEUE and page.remove.isHidden()
    assert page.blocking.isChecked()


def test_add_pause_and_remove_a_queue(page, monkeypatch):
    from sprigcast.app import card, message

    monkeypatch.setattr(card, "ask_text", lambda *a, **k: ("Sounds", True))
    page.add_queue()
    assert list(page.rows) == [community.MAIN_QUEUE, "Sounds"] and page.picked == "Sounds"
    page.blocking.setChecked(False)
    page.rows["Sounds"].paused.setChecked(True)
    found = {q["name"]: q for q in community.queues()}
    assert found["Sounds"]["blocking"] is False and found["Sounds"]["paused"] is True
    page.pause_every.setChecked(True)
    assert all(q["paused"] for q in community.queues())
    monkeypatch.setattr(message, "confirm", lambda *a, **k: True)
    page._remove()
    assert list(page.rows) == [community.MAIN_QUEUE]


def test_a_used_name_is_said(page, monkeypatch):
    from sprigcast.app import card

    monkeypatch.setattr(card, "ask_text", lambda *a, **k: ("redemptions", True))
    page.add_queue()
    assert page.said[-1][1] is True and list(page.rows) == [community.MAIN_QUEUE]
