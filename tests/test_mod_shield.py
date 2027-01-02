"""The Chat panel's shield button and its card (Petal pc-08 mod-shield-*)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from sprigcast.app import mod_shield  # noqa: E402
from sprigcast.app import moderation_pages as mp  # noqa: E402

app = QApplication.instance() or QApplication([])


class FakeMod:
    def __init__(self, **s):
        self.s = {"on": True, "level": "balanced", "places": [], "act": False, **s}

    def get(self):
        return dict(self.s)

    def apply(self, s):
        self.s = dict(s)


def _rows(n):
    return [{"kind": "held", "platform": "twitch", "user": f"viewer{i}", "text": "free followers at bit.ly/x",
             "id": str(i)} for i in range(n)]


def test_pill_states(monkeypatch):
    mod = FakeMod()
    monkeypatch.setattr(mp, "automod", lambda: mod)
    monkeypatch.setattr(mp, "needs_count", lambda: 3)
    pill = mod_shield.ShieldButton()
    pill.show_state()
    assert pill.word.text() == "Balanced" and pill.count.text() == "3" and not pill.count.isHidden()
    pill.show_state(0)
    assert pill.count.isHidden()
    mod.s["on"] = False
    pill.show_state(0)
    assert pill.word.text() == "Off"


def test_card_pieces(monkeypatch):
    mod = FakeMod()
    monkeypatch.setattr(mp, "automod", lambda: mod)
    monkeypatch.setattr(mp, "needs_rows", lambda: _rows(5))
    monkeypatch.setattr(mp, "needs_store", lambda: None)
    opened = []
    cleared = []
    card = mod_shield.ShieldCard(lambda: opened.append(1), clear_chat=lambda: cleared.append(1))
    card._run = lambda job, done=None: None  # (no web calls)
    card.refresh()
    assert card.width() == mod_shield.CARD_W
    assert card.needs_box.count() == 5 and card.needs_badge.text() == "5"
    assert card.needs_scroll.height() <= mod_shield.NEEDS_MOST * mod_shield.NEED_ROW_H
    assert set(card.mode_buttons) == {k for k, _n, _t in mp.MODES}
    card.on.setChecked(False)
    assert mod.s["on"] is False
    card.level.picked.emit("strict")
    assert mod.s["level"] == "strict"
    card.clear_button.click()
    assert not cleared and card.clear_button.text() == "Sure?"
    card.clear_button.click()
    assert cleared == [1]


def test_card_sits_beside_chat(monkeypatch):
    mod = FakeMod()
    monkeypatch.setattr(mp, "automod", lambda: mod)
    monkeypatch.setattr(mp, "needs_rows", lambda: [])
    monkeypatch.setattr(mp, "needs_store", lambda: None)
    panel = QWidget()
    panel.setGeometry(900, 100, 340, 700)
    panel.show()
    card = mod_shield.ShieldCard(lambda: None)
    card._run = lambda job, done=None: None
    card.place_beside(panel)
    try:
        app.processEvents()
        assert card.needs.isHidden()  # nothing waits: no Needs You
        assert card.geometry().right() < panel.mapToGlobal(panel.rect().topLeft()).x()  # never over chat
    finally:
        card.close()
        panel.close()


def test_a_quick_mode_press_says_so_with_undo_once_twitch_answers(monkeypatch):
    """(Dew, build 18, F1; Petal) one press acts; "Slow Mode On" with Undo once Twitch answers; a refusal puts the
    button back and says so, with no Undo."""
    mod = FakeMod()
    monkeypatch.setattr(mp, "automod", lambda: mod)
    monkeypatch.setattr(mp, "needs_rows", lambda: [])
    monkeypatch.setattr(mp, "needs_store", lambda: None)
    card = mod_shield.ShieldCard(lambda: None)
    ran = []
    card._run = lambda job, done=None: ran.append(done)
    monkeypatch.setattr(card, "_twitch_channel", lambda: "moss")
    card.mode_buttons["slow_mode"].click()
    assert card.mode_buttons["slow_mode"].isChecked() and len(ran) == 1
    assert card.mode_said.isHidden(), "nothing is said before Twitch answers"
    ran[0]({"slow_mode": True}, "")
    assert not card.mode_said.isHidden() and card.mode_said_words.text() == "Slow Mode On"
    assert not card.mode_undo.isHidden()
    card.mode_undo.click()
    assert not card.mode_buttons["slow_mode"].isChecked() and len(ran) == 2 and card.mode_said.isHidden()
    ran[1]({}, "")
    assert card.mode_said.isHidden(), "Undo says nothing more"
    card.mode_buttons["emote_mode"].click()
    ran[2]({}, "403 not a moderator")
    assert not card.mode_buttons["emote_mode"].isChecked()
    assert card.mode_said_words.text() == "Twitch Didn't Change It" and card.mode_undo.isHidden()
    card.mode_buttons["subscriber_mode"].click()
    ran[3](None, "")  # changed, but the read back failed
    assert card.mode_buttons["subscriber_mode"].isChecked() and card.mode_said_words.text() == "Subs Only On"
