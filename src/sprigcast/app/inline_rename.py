"""(user 2026-12-03) Renaming right where the name is: a bloom, sprig or folder in Build's library, or a leaf in
Inside, turns into a text box on its own row, like a sound's strip. Enter or clicking away keeps it, Esc puts the
old name back. Nothing pops up."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QAbstractItemView

from sprigcast.app import theme

EDIT_H = 30


def rename_in_place(view: QAbstractItemView, row: QRect, left: int, text: str, done: Callable[[str], None],
                    name: str = "Name"):
    """Open the text box over `row` (viewport coordinates) from `left` on. done(new name) runs only when the name
    really changed. Returns the box."""
    from sprigcast.app.sound_strips import _NameEdit

    old = getattr(view, "_renaming", None)
    if old is not None:
        old.finish(None)
    keep = text

    def finished(value: str | None) -> None:
        edit = view._renaming
        view._renaming = None
        if edit is not None:
            edit.hide()
            edit.deleteLater()
        view.setFocus()
        new = (value or "").strip()
        if value is not None and new and new != keep:
            done(new)

    edit = _NameEdit(view.viewport(), finished)
    view._renaming = edit
    edit.setText(text)
    edit.setAccessibleName(name)
    edit.setStyleSheet(f"QLineEdit {{ background: {theme.FIELD}; border: 1px solid {theme.ACCENT}; border-radius: 9px;"
                       f" color: {theme.TEXT_BRIGHT}; selection-background-color: {theme.pick_gray()};"
                       f" selection-color: {theme.TEXT_BRIGHT}; font-weight: 700; font-size: 13px; padding: 2px 8px; }}")
    top = row.center().y() - EDIT_H // 2
    edit.setGeometry(QRect(row.left() + left, top, max(80, row.right() - 8 - (row.left() + left)), EDIT_H))
    edit.show()
    edit.selectAll()
    edit.setFocus(Qt.FocusReason.OtherFocusReason)
    return edit
