"""(Petal, build 16) a narrow Chat window folded its rail to sixteen icons with no words and hid Bot Account below:
it keeps the words in a slim rail now, and the pages beside it stack their columns instead of being cut."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _pump(app, n=30):
    for _ in range(n):
        app.processEvents()


def test_a_narrow_chat_window_keeps_its_rails_words(monkeypatch):
    import keyring
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    from sprigcast import chat_bot

    monkeypatch.setattr(chat_bot, "save", lambda data, **kw: data, raising=False)
    from sprigcast.app.chat_window import ChatWindow

    window = ChatWindow("home")
    try:
        window.resize(984, 700)
        window.show()
        _pump(app)
        assert window._compact
        assert window._side.width() >= ChatWindow.NARROW_SIDE
        rows = [window.rail.item(i) for i in range(window.rail.count())]
        pages = [r for r in rows if r.data(Qt.ItemDataRole.UserRole)]
        assert pages and all(r.text() for r in pages)  # every page keeps its name
        assert window.heading.text() == "Chat"  # the rail names the page, so the title doesn't
        assert window.stacks_columns()
    finally:
        window.close()
        window.deleteLater()


def test_spanish_and_french_cards_keep_their_words_whole_at_1024(monkeypatch):
    """(Petal, build 18) at 1024 wide names lost their ends, and Filters ran 80 px past the window."""
    import keyring
    from PySide6.QtWidgets import QApplication, QLabel

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    from sprigcast.app.mod_filters import FiltersPage
    from sprigcast.app.view_games import GamesPage
    from sprigcast.core import lang

    def cut(page):
        out = []
        for label in page.findChildren(QLabel):
            if label.isVisible() and label.text() and label.wordWrap():
                need = label.heightForWidth(label.width())
                longest = max(label.fontMetrics().horizontalAdvance(w) for w in label.text().split(" "))
                if label.height() < need - 1 or label.width() < longest:
                    out.append(label.text())
        return out

    try:
        for code in ("es", "fr"):
            lang.use(code)
            filters, games = FiltersPage(), GamesPage()
            assert filters.minimumSizeHint().width() <= 790
            for page in (filters, games):
                page.resize(784 if page is filters else 750, 560)
                page.show()
                _pump(app)
                assert not cut(page), code
                page.close()
            widths = {c.width() for c in filters.cards.values()}
            assert max(widths) - min(widths) <= 1  # four columns of one width
    finally:
        lang.use("en")
