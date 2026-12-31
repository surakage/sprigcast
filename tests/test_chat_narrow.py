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
