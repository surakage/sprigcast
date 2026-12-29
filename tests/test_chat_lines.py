"""The cleaner chat and the Live cards (user 12-29, Petal pc-08 LIVE2-SPEC)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QCoreApplication, QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from sprigcast import ignored  # noqa: E402
from sprigcast.chat import ChatMessage  # noqa: E402

AT = 1_700_000_000


@pytest.fixture
def app():
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("ChatLines")
    QSettings().clear()
    yield app
    QSettings().clear()


def _view(app, *messages, width=360, mixed=True):
    from sprigcast.app import chat_panel

    view = chat_panel.ChatView()
    view.mixed = mixed
    view.names = frozenset({"surakage"})
    view.resize(width, 500)
    view.show()
    for message in messages:
        view.add(message)
    view.flush()
    app.processEvents()
    return view


def _rows(view, n: int) -> list[str]:
    return view.document().findBlockByNumber(n).text().split("\u2028")


def test_the_name_is_over_the_words_and_the_same_person_has_no_second_name(app):
    view = _view(app, ChatMessage("twitch", "moss", "one", at=AT), ChatMessage("twitch", "moss", "two", at=AT + 20),
                 ChatMessage("youtube", "moss", "three", at=AT + 25), ChatMessage("youtube", "moss", "four", at=AT + 200))
    assert view.document().blockCount() == 4  # one block a message: everything else counts on it
    assert len(_rows(view, 0)) == 2 and _rows(view, 0)[1] == "one"
    assert _rows(view, 1) == ["two"]
    assert len(_rows(view, 2)) == 2  # another platform's moss
    assert len(_rows(view, 3)) == 2  # some minutes later


def test_a_line_that_says_your_name_keeps_its_name(app):
    view = _view(app, ChatMessage("twitch", "moss", "one", at=AT), ChatMessage("twitch", "moss", "@surakage hi", at=AT + 5))
    assert len(_rows(view, 1)) == 2


def test_a_bots_long_line_is_two_lines_until_more_is_pressed(app):
    words = "Commands: " + ", ".join(f"!command{i}" for i in range(30))
    bot = ChatMessage("twitch", "SlothBloom", words, at=AT, ignored=ignored.YOUR_BOT)
    view = _view(app, bot, ChatMessage("twitch", "moss", words, at=AT))
    for width in (240, 300, 360, 520):
        view.resize(width, 500)
        app.processEvents()
        view._recut.timeout.emit()
        block = view.document().findBlockByNumber(0)
        assert _rows(view, 0)[-1] == "More" and "…" in _rows(view, 0)[1]
        assert block.layout().lineCount() == 4, width  # name, two of words, More
    assert "command29" in _rows(view, 1)[1]  # a person's words are never cut
    view._opened.add(id(bot))
    view.redraw()
    assert "command29" in _rows(view, 0)[1] and _rows(view, 0)[-1] != "More"


def test_few_lines_sit_by_the_message_box(app):
    view = _view(app, ChatMessage("twitch", "moss", "one", at=AT))
    box = view.document().documentLayout().blockBoundingRect(view.document().firstBlock())
    assert box.top() > view.viewport().height() - 90
    for i in range(40):
        view.add(ChatMessage("twitch", f"a{i}", "hello", at=AT + i))
    view.flush()
    app.processEvents()
    assert view.at_bottom() and view.document().rootFrame().frameFormat().topMargin() < 20
    for size in ((300, 260), (420, 180), (360, 620)):  # popped out, or a smaller window: the newest line stays in sight
        view.resize(*size)
        app.processEvents()
        view._recut.timeout.emit()
        app.processEvents()
        assert view.at_bottom(), size


def test_the_cards_head_holds_the_chats_tools_and_gives_them_back(app):
    from sprigcast.app import chat_panel

    panel = chat_panel.ChatPanel()
    card = QWidget()
    tools = panel.give_tools(lambda: None, lambda: None)
    tools.setParent(card)
    names = [a.text() for a in panel.build_menu().actions()]
    assert "Pop Out" in names and "Close Chat" in names
    panel.take_tools()
    assert panel.source_strip.isAncestorOf(panel.head_tools)
    names = [a.text() for a in panel.build_menu().actions()]
    assert "Pop Out" not in names and "Close Chat" not in names
    panel.sleep()


def test_a_place_says_good_or_slow_only_while_live_and_the_foot_adds_up_the_upload(app):
    from sprigcast.app.live_stage import Destination, LiveSide

    side = LiveSide(lambda: None, lambda: None, lambda: None, lambda _id: None)
    side.show()
    places = [Destination(id="tw", name="Twitch", on=True, note="6000 kbps"),
              Destination(id="yt", name="YouTube", on=True, note="9000 kbps")]
    side.set_live(True)
    side.show_destinations(places, {"tw": "good", "yt": "warning"})
    assert [side.place_rows[k][2].text() for k in ("tw", "yt")] == ["Good", "Slow"]
    assert side.last_stream.upload == "15.0 Mbps" and not side.last_stream.isHidden()
    side.set_live(False)
    assert not side.last_stream.upload
    side.close()


def test_lives_two_pictures_are_as_tall_as_each_other(app):
    from sprigcast.app.preview import Preview

    wide, tall = Preview("h", "Horizontal", (16, 9)), Preview("v", "Vertical", (9, 16))
    for picture, size in ((wide, (597, 380)), (tall, (203, 380))):
        picture.live_look = True
        picture.show_title = False
        picture.resize(*size)
        picture.show()
    wide.beside, tall.beside = (tall,), (wide,)
    a, b = wide.canvas_rect(), tall.canvas_rect()
    assert abs(a.top() - b.top()) <= 1 and abs(a.height() - b.height()) <= 1
    wide.hide()
    assert tall.canvas_rect().height() > b.height()  # alone, it takes its room again
    tall.close()
