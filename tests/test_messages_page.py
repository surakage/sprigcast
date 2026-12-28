"""The Chat window's Messages page (Petal seven-messages): one Sent By pick (Chat Bot / AI / Off), no switch, no
filter; AI rows read "Written by your AI"; an Off row or one that won't send as picked is gray, its why a tooltip."""

from PySide6.QtWidgets import QApplication

from sprigcast import chat_bot
from sprigcast.app import chat_messages


def _app():
    return QApplication.instance() or QApplication([])


def _rows():
    base = {"own_words": False, "ai_places": (), "why": ""}
    return [dict(base, kind="follow", name="Follow", words="Thanks, {user}!", on=True, by="bot", sent_by="bot", ai_ok=True),
            dict(base, kind="sub", name="Sub", words="Thanks!", on=True, by="ai", sent_by="ai", ai_ok=True),
            dict(base, kind="levels", name="Level Up", words="{user} up!", on=False, by="bot", sent_by="off", ai_ok=False,
                 why="levels_off")]


def test_one_pick_and_gray(monkeypatch):
    _app()
    rows = _rows()
    calls = []
    monkeypatch.setattr(chat_bot, "messages", lambda data=None: [dict(r) for r in rows])
    monkeypatch.setattr(chat_bot, "set_message", lambda kind, **what: calls.append((kind, what)) or {})
    page = chat_messages.MessagesPage(run=lambda job, back: back(job(), None))
    assert not hasattr(page, "filter")
    follow, sub, level = page.rows["follow"], page.rows["sub"], page.rows["levels"]
    assert list(follow.by.buttons) == ["bot", "ai", "off"] and follow.by.value() == "bot"
    assert not hasattr(follow, "on")
    assert sub.ai_words.isVisibleTo(page) and not sub.words.isVisibleTo(page)
    assert level.property("gray") and level.toolTip() and not level.by.buttons["ai"].isEnabled()
    assert not follow.property("gray")
    follow.by.buttons["off"].click()
    sub.by.buttons["bot"].click()
    assert calls[0] == ("follow", {"by": "off"}) and calls[1] == ("sub", {"on": True, "by": "bot"})
