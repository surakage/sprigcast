"""The Activity tab: which chat lines become events, newest first, and the platform filter."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.app import activity_panel  # noqa: E402
from sprigcast.chat import ChatMessage  # noqa: E402
from sprigcast.chat.kick import message_from_event  # noqa: E402


def test_plain_chat_is_not_an_event():
    assert activity_panel.event_from(ChatMessage(platform="twitch", user="a", text="hi")) is None


def test_cheer_and_super_chat_details():
    cheer = activity_panel.event_from(ChatMessage(platform="twitch", user="sam", text="Cheer100 gg",
                                                  kind="Cheer", amount="100 bits"))
    assert (cheer.kind, cheer.detail) == ("Cheer", "sam · 100 bits")
    sc = activity_panel.event_from(ChatMessage(platform="youtube", user="ana", text="ana sent $5.00: great stream",
                                               notice=True, kind="Super Chat", amount="$5.00"))
    assert sc.detail == "ana · $5.00 “great stream”"


def test_kick_gift_subs_kind():
    m = message_from_event("channel.subscription.gifts", {"gifter": {"username": "zed"}, "giftees": [{}, {}]})
    assert (m.kind, m.text) == ("Gift Subs", "zed gifted 2 subs")


def test_ages():
    assert activity_panel.age(5) == "now"
    assert activity_panel.age(125) == "2m"
    assert activity_panel.age(7300) == "2h"


def test_add_filter_and_clear():
    app = QApplication.instance() or QApplication([])
    panel = activity_panel.ActivityPanel()
    panel.add(ChatMessage(platform="twitch", user="a", text="hi"))
    assert panel._cards() == []
    panel.add(ChatMessage(platform="twitch", user="", text="a subscribed", notice=True, kind="Sub"))
    panel.add(ChatMessage(platform="kick", user="", text="b subscribed", notice=True, kind="Sub"))
    cards = panel._cards()
    assert [c.item.platform for c in cards] == ["kick", "twitch"]  # newest on top
    panel.show_only("twitch")
    app.processEvents()
    live = [c for c in panel._cards() if c.item.platform == "twitch"]
    assert len(live) == 1
    panel.add(ChatMessage(platform="kick", user="", text="c subscribed", notice=True, kind="Sub"))
    assert len(panel.events) == 3
    panel.clear()
    assert panel.events == [] and not panel.empty.isHidden()
    panel.deleteLater()
    app.processEvents()
