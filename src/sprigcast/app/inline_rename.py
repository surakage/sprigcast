"""(user 2026-12-03) Renaming right where the name is: a bloom, sprig or folder in Build's library, or a leaf in
Inside, a bloom tile on Live, or a sound's name at the top of its pop-up turns into a text box right there, like a
sound's strip. Enter or clicking away keeps it, Esc puts the
old name back. Nothing pops up."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QAbstractScrollArea, QWidget

from sprigcast.app import theme

EDIT_H = 30


def edit_style(px: int = 13) -> str:
    """The rename box's look: a field with the accent edge, bold bright words, the gray pick behind selected text."""
    return (f"QLineEdit {{ background: {theme.FIELD}; border: 1px solid {theme.ACCENT}; border-radius: 9px;"
            f" color: {theme.TEXT_BRIGHT}; selection-background-color: {theme.SELECT_BG};"
            f" selection-color: {theme.SELECT_TEXT}; font-weight: 700; font-size: {px}px; padding: 2px 8px; }}")


def rename_in_place(view: QWidget, row: QRect, left: int, text: str, done: Callable[[str], None],
                    name: str = "Name"):
    """Open the text box over `row` (the viewport's coordinates for a list, else the widget's own) from `left` on.
    done(new name) runs only when the name really changed. Returns the box."""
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

    host = view.viewport() if isinstance(view, QAbstractScrollArea) else view
    edit = _NameEdit(host, finished)
    view._renaming = edit
    edit.setText(text)
    edit.setAccessibleName(name)
    edit.setStyleSheet(edit_style())
    top = row.center().y() - EDIT_H // 2
    edit.setGeometry(QRect(row.left() + left, top, max(80, row.right() - 8 - (row.left() + left)), EDIT_H))
    edit.show()
    edit.selectAll()
    edit.setFocus(Qt.FocusReason.OtherFocusReason)
    return edit


def finish_rename(view: QWidget) -> None:
    """Keep a rename that's open on `view`, as clicking away does: the canvas or the Blooms | Sprigs tab switched
    under it, so its row is gone and the box was left floating over an empty list (user 2026-12-09)."""
    edit = getattr(view, "_renaming", None)
    if edit is not None:
        edit.finish(edit.text())
