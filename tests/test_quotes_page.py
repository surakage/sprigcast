"""Chat Bot > Quotes (user 2026-12-21: "add a quote database to store quotes and read quotes"): the tab lists Fir's
chat_quotes book newest first, searches it, adds, changes and deletes quotes (asked first), shows more 50 at a time
and backs it up. Every call runs through `run` (here at once)."""

import pytest

pytest.importorskip("PySide6.QtWidgets")


def _now(job, back):
    try:
        result, error = job(), None
    except Exception as exc:  # noqa: BLE001
        result, error = None, exc
    back(result, error)


@pytest.fixture
def page():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.quotes_page import QuotesPage

    QApplication.instance() or QApplication([])
    said = []
    p = QuotesPage(say=lambda text, warn=False: said.append((text, warn)), run=_now)
    p.said = said
    p.fill()
    yield p
    p.deleteLater()


def _numbers(page):
    return [q["id"] for q in page.shown]


def test_it_adds_lists_newest_first_and_searches(page):
    from sprigcast import chat_quotes

    assert page.shown == [] and page.empty.isVisibleTo(page) and "No quotes yet" in page.empty.text()
    for words, game in (("I love cake", "Stardew Valley"), ("Sloths are fast", ""), ("More cake please", "")):
        page.words.setPlainText(words)
        page.game.setText(game)
        page._save()
    assert chat_quotes.count() == 3 and _numbers(page) == [3, 2, 1]
    assert page.count.text() == "3 quotes" and page.save.text() == "Add" and not page.words.toPlainText()
    page.search.setText("cake")
    page.fill()
    assert _numbers(page) == [3, 1] and "2 of 3" in page.count.text()
    page.search.setText("#2")
    page.fill()
    assert _numbers(page) == [2]


def test_empty_words_say_why(page):
    page.words.setPlainText("   ")
    page._save()
    assert page.said and page.said[-1][1] is True and page.shown == []


def test_change_and_delete_keep_numbers(page, monkeypatch):
    from sprigcast import chat_quotes
    from sprigcast.app import message

    for words in ("one", "two", "three"):
        chat_quotes.add(words)
    page.fill()
    page.start_editing(page.shown[1])
    assert page.editing == 2 and "#2" in page.form_title.text() and page.save.text() == "Save"
    assert page.cancel.isVisibleTo(page)
    page.words.setPlainText("two, changed")
    page._save()
    assert chat_quotes.get(2)["text"] == "two, changed" and page.editing is None
    answers = [False]
    monkeypatch.setattr(message, "confirm", lambda *a, **k: answers[0])
    page._delete(2)
    assert chat_quotes.get(2) is not None  # Keep
    answers[0] = True
    page._delete(2)
    assert _numbers(page) == [3, 1]  # #3 stays #3


def test_show_more_reads_the_next_fifty(page):
    from sprigcast import chat_quotes
    from sprigcast.app import quotes_page

    for n in range(quotes_page.PAGE + 5):
        chat_quotes.add(f"quote {n}")
    page.fill()
    assert len(page.shown) == quotes_page.PAGE and page.more.isVisibleTo(page)
    page.fill(more=True)
    assert len(page.shown) == quotes_page.PAGE + 5 and not page.more.isVisibleTo(page)


def test_back_up_writes_a_copy(page, tmp_path):
    from sprigcast import chat_quotes

    chat_quotes.add("keep me")
    page.fill()
    page.back_up_to(str(tmp_path / "copy.db"))
    assert (tmp_path / "copy.db").exists() and "1" in page.said[-1][0]


def test_the_chat_bot_window_has_the_tab(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast import chat_bot
    from sprigcast.app import chat_bot_window

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(chat_bot, "_bot_tokens", lambda: None)
    w = chat_bot_window.ChatBotWindow(None, run=_now, page="quotes")
    try:
        assert ("quotes", "Quotes") in chat_bot_window.PAGES and w.pages.currentWidget() is w.quotes_page
    finally:
        w._keep_later.stop()
        w.deleteLater()
