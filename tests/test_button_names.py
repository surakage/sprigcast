"""(Dew, trial 3 on the PC) every button in Settings has a name a screen reader can say. The nameless one was Qt's
own clear × in the search boxes (and the magnifier beside it): every box with either calls a11y.name_field."""
import os
import pathlib
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from test_settings_window import _collection, _window, app  # noqa: E402,F401


def test_every_box_with_a_clear_or_search_button_names_them():
    src = pathlib.Path(__file__).resolve().parents[1] / "src" / "sprigcast"
    unnamed = []
    for path in src.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if re.search(r"setClearButtonEnabled\(True\)|addAction\((QAction\()?icons\.icon\(\"search\"", text) \
                and "name_field(" not in text:
            unnamed.append(str(path.relative_to(src)))
    assert unnamed == [], f"call a11y.name_field(box) so its × and magnifier have names: {unnamed}"


def test_every_settings_button_has_a_name(app):  # noqa: F811
    from PySide6.QtGui import QAccessible
    from PySide6.QtWidgets import QAbstractButton

    window = _window(_collection())
    window.show()
    nameless = []
    for row in range(window.tabs.count()):
        window.tabs.setCurrentRow(row)
        for _ in range(20):
            app.processEvents()
        for button in window.findChildren(QAbstractButton):
            if not button.isVisibleTo(window):
                continue
            face = QAccessible.queryAccessibleInterface(button)
            if not (face.text(QAccessible.Text.Name) if face else "").strip():
                nameless.append((window.tabs.item(row).data(0x0100) or row, type(button).__name__,
                                 type(button.parent()).__name__, button.parent().objectName()))
    assert nameless == []


def test_a_nameless_button_is_logged(app, caplog):  # noqa: F811
    import logging

    from PySide6.QtWidgets import QToolButton, QWidget

    from sprigcast.app.settings_window import _say_nameless

    page = QWidget()
    QToolButton(page)
    with caplog.at_level(logging.INFO):
        _say_nameless("Look", page)
    assert "1 button(s) on Settings' Look page have no name" in caplog.text
