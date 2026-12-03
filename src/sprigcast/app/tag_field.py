"""Tags as chips in one rounded field (Version 1, Stream details): each tag a small chip with ×, then "Add…".

Enter, a comma or leaving the field turns what was typed into a chip; Backspace in an empty box takes the last one
back to edit. text() and setText() read and write "Cozy, English", like the plain line it replaces, so saving
works as before (output/stream_details.py splits and checks the tags).
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QWidget, QWidgetItem

from sprigcast.app import theme
from sprigcast.app.live_panel import FlowLayout
from sprigcast.core.lang import tr


class _Flow(FlowLayout):
    """The app's FlowLayout, with room round the edge (it lays out over the whole rect it is given)."""

    PAD = (6, 4, 6, 4)

    def setGeometry(self, rect) -> None:  # noqa: N802 (Qt naming)
        left, top, right, bottom = self.PAD
        super().setGeometry(rect.adjusted(left, top, -right, -bottom))

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt naming)
        left, top, right, bottom = self.PAD
        return super().heightForWidth(width - left - right) + top + bottom


class _Chip(QFrame):
    removed = Signal(object)

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.text = text
        self.setObjectName("tagChip")
        self.setStyleSheet(f"#tagChip {{ background: {theme.RAISED}; border: 1px solid {theme.CARD_EDGE};"
                           " border-radius: 8px; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(9, 2, 3, 2)
        row.setSpacing(2)
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setStyleSheet(f"color: {theme.TEXT}; background: transparent; font-weight: 600;")
        row.addWidget(label)
        x = theme.make_cross(QPushButton(), 18, styled=False)  # the app's one drawn ×, small and flat
        x.setIconSize(QSize(8, 8))
        x.setToolTip(tr("Remove {tag}", tag=text))
        x.setAccessibleName(tr("Remove {tag}", tag=text))
        x.setStyleSheet(f"QPushButton {{ background: transparent; border: none; border-radius: 8px; padding: 0; }}"
                        f" QPushButton:hover {{ background: {theme.CARD_EDGE}; }}")
        x.clicked.connect(lambda: self.removed.emit(self))
        row.addWidget(x)


class _Box(QLineEdit):
    back = Signal()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.key() == Qt.Key.Key_Backspace and not self.text():
            self.back.emit()
            return
        super().keyPressEvent(event)


class TagField(QFrame):
    edited = Signal()

    def __init__(self, placeholder: str = "Add…", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("tagField")
        self._style(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.flow = _Flow(self, spacing=6)
        self.chips: list[_Chip] = []
        self.box = _Box()
        self.box.setPlaceholderText(tr(placeholder))
        self.box.setFrame(False)
        self.box.setMinimumWidth(80)
        self.box.setStyleSheet(f"QLineEdit {{ background: transparent; border: none; color: {theme.TEXT};"
                               " padding: 3px 4px; }")
        self.box.returnPressed.connect(self._take)
        self.box.textEdited.connect(self._typed)
        self.box.editingFinished.connect(self._take)
        self.box.back.connect(self._back)
        self.flow.addWidget(self.box)
        self.setFocusProxy(self.box)

    def _style(self, focus: bool) -> None:
        self.setStyleSheet(f"#tagField {{ background: {theme.FIELD}; border: 1px solid "
                           f"{theme.ACCENT if focus else theme.FIELD_EDGE}; border-radius: 10px; }}")

    def focusInEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().focusInEvent(event)
        self.box.setFocus()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self.box.setFocus()  # a click anywhere in the field types a new tag
        super().mousePressEvent(event)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt naming)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt naming)
        return self.flow.heightForWidth(width)

    def sizeHint(self):  # noqa: N802 (Qt naming)
        hint = super().sizeHint()
        hint.setHeight(max(36, self.flow.heightForWidth(max(self.width(), 200))))
        return hint

    def minimumSizeHint(self):  # noqa: N802 (Qt naming)
        hint = super().minimumSizeHint()
        hint.setHeight(36)
        return hint

    # The tags ---------------------------------------------------------------------------------------------

    def tags(self) -> list[str]:
        return [c.text for c in self.chips]

    def text(self) -> str:
        return ", ".join(self.tags() + ([self.box.text().strip()] if self.box.text().strip() else []))

    def setText(self, text: str) -> None:  # noqa: N802 (like QLineEdit)
        for chip in list(self.chips):
            self._drop(chip, quiet=True)
        self.box.clear()
        for tag in text.split(","):
            self._add(tag)
        self._grow()

    def _add(self, tag: str) -> None:
        tag = tag.strip()
        if not tag or tag.lower() in (t.lower() for t in self.tags()):
            return
        chip = _Chip(tag, self)
        chip.removed.connect(self._drop)
        self.chips.append(chip)
        # FlowLayout keeps a plain list: the chip goes in just before the typing box, which stays last.
        self.flow._items.insert(len(self.chips) - 1, QWidgetItem(chip))
        self.flow.invalidate()
        chip.show()

    def _drop(self, chip: _Chip, quiet: bool = False) -> None:
        if chip in self.chips:
            self.chips.remove(chip)
        for i in range(self.flow.count()):
            if self.flow.itemAt(i).widget() is chip:
                self.flow.takeAt(i)
                break
        chip.hide()
        chip.deleteLater()
        self.flow.invalidate()
        if not quiet:
            self._grow()
            self.edited.emit()

    def _typed(self, text: str) -> None:
        if "," in text:
            *done, rest = text.split(",")
            for tag in done:
                self._add(tag)
            self.box.setText(rest.lstrip())
            self._grow()
        self.edited.emit()

    def _take(self) -> None:
        if self.box.text().strip():
            self._add(self.box.text())
            self.box.clear()
            self._grow()
            self.edited.emit()

    def _back(self) -> None:
        if self.chips:
            chip = self.chips[-1]
            self._drop(chip, quiet=True)
            self.box.setText(chip.text)
            self._grow()
            self.edited.emit()

    def _grow(self) -> None:
        self.updateGeometry()
        self.setMinimumHeight(max(36, self.flow.heightForWidth(max(self.width(), 200))))
