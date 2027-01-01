"""Tags as chips in one rounded field (Version 1, Stream details): each tag a small chip with ×, then "Add…".

Enter, a comma or leaving the field turns what was typed into a chip; Backspace in an empty box takes the last one
back to edit. text() and setText() read and write "Cozy, English", like the plain line it replaces, so saving
works as before (output/stream_details.py splits and checks the tags).
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
    QWidgetItem,
)

from sprigcast.app import a11y
from sprigcast.app import theme
from sprigcast.app.live_panel import FlowLayout
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)


class _Flow(FlowLayout):
    """The app's FlowLayout, with room round the edge (it lays out over the whole rect it is given)."""

    PAD = (6, 4, 6, 4)

    def setGeometry(self, rect) -> None:  # noqa: N802 (Qt naming)
        left, top, right, bottom = self.PAD
        super().setGeometry(rect.adjusted(left, top, -right, -bottom))

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt naming)
        left, top, right, bottom = self.PAD
        return super().heightForWidth(width - left - right) + top + bottom


CHIP_TEXT_MAX = 220  # px of a tag's words in its chip: under one row of the narrowest tag box, beside its count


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
        # (build 18, Kick's tags have no length of their own) a long tag is shortened to fit a row, whole in its tooltip:
        # at full length it ran past the pop-up's edge and widened it
        font = label.font()
        font.setWeight(QFont.Weight.DemiBold)
        shown = QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideMiddle, CHIP_TEXT_MAX)
        if shown != text:
            label.setText(shown)
            label.setToolTip(text)
            log.info("tags: a %d-letter tag is shown shortened", len(text))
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


# Twitch's own tag box (user 2026-12-02: "use the idea from twitch to better improve visibility of how tags are
# added ... with the maximum tag limit for each"): a find-style field (Enter adds), the tags as chips under it, a
# count at the right and the place's rules in a line below. The limits are each place's own (Twitch: 10 tags of
# up to 25 letters or numbers; YouTube: 500 characters for all tags together, as YouTube counts them).
# (Petal, build 18: less text) Twitch and Kick have no rules line: "3 / 10" says it, and the box itself keeps a Twitch
# tag to 25 letters or numbers. Kick takes 10 (Root PR 3231), spaces allowed.
TAG_RULES = {
    "youtube": "Tags help people find your stream. Up to 500 characters in all; a comma between tags counts.",
}
COUNTED = ("twitch", "kick")  # a number of tags, not letters in all (YouTube)


class TagBox(QWidget):
    """TagBox(service): the tags with Twitch's look. text(), setText(), tags() and edited as TagField's."""

    edited = Signal()

    def __init__(self, service: str, parent: QWidget | None = None):
        from PySide6.QtGui import QAction

        from sprigcast.app import icons
        from sprigcast.output import stream_details as sd

        super().__init__(parent)
        self.service = service
        self._sd = sd
        self.setObjectName("tagBox")
        self.setStyleSheet("#tagBox { background: transparent; }")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(0)
        self.box = QLineEdit()
        self.box.setPlaceholderText(tr("Use Enter after each tag"))
        self.box.addAction(QAction(icons.icon("search", theme.LABEL, 16), "", self.box),
                           QLineEdit.ActionPosition.LeadingPosition)
        a11y.name_field(self.box)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.box.setStyleSheet(
            f"QLineEdit {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
            f" border-radius: 10px; padding: 7px 8px;"
            f" color: {theme.TEXT_BRIGHT}; font-weight: 600; }}"
            f"QLineEdit:focus {{ border-color: {theme.ACCENT}; }}")
        if service == "twitch":
            self.box.setMaxLength(sd.TWITCH_TAG_LEN)
        # (user 2026-12-02: no Add Tag button; Enter adds the tag)
        self.box.setMinimumHeight(36)
        top.addWidget(self.box, 1)
        column.addLayout(top)
        chips_row = QHBoxLayout()
        chips_row.setSpacing(10)
        self.chip_area = QWidget()
        self.chip_area.setStyleSheet("background: transparent;")
        self.flow = FlowLayout(self.chip_area, spacing=6)
        chips_row.addWidget(self.chip_area, 1)
        self.count = QLabel()
        self.count.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        chips_row.addWidget(self.count, 0, Qt.AlignmentFlag.AlignTop)
        column.addLayout(chips_row)
        self.rules = QLabel(tr(TAG_RULES.get(service, "")))
        self.rules.setWordWrap(True)
        self.rules.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; background: transparent;")
        column.addWidget(self.rules)
        self.rules.setVisible(bool(self.rules.text()))
        self.chips: list[_Chip] = []
        self.box.returnPressed.connect(self._take)
        self.box.textEdited.connect(self._typed)
        self._show()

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
            self._add(tag, check=False)
        self._show()

    def _clean(self, tag: str) -> str:
        if self.service == "twitch":  # letters and numbers only, as Twitch takes them
            return "".join(ch for ch in tag.strip().lstrip("#") if ch.isalnum())[: self._sd.TWITCH_TAG_LEN]
        return " ".join(tag.replace("#", " ").split())

    def _used(self, tags: list[str]) -> int:
        if self.service in COUNTED:
            return len(tags)
        return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)

    def _limit(self) -> int:
        return {"twitch": self._sd.TWITCH_TAGS_MAX, "kick": self._sd.KICK_TAGS_MAX}.get(self.service,
                                                                                    self._sd.YOUTUBE_TAGS_MAX)

    def _add(self, tag: str, check: bool = True) -> bool:
        tag = self._clean(tag)
        if not tag or tag.lower() in (t.lower() for t in self.tags()):
            return False
        if check and self._used([*self.tags(), tag]) > self._limit():
            return False  # full: the count shows it, nothing is lost from the box
        chip = _Chip(tag, self.chip_area)
        chip.removed.connect(self._drop)
        self.chips.append(chip)
        self.flow.addWidget(chip)
        chip.show()
        return True

    def _drop(self, chip: _Chip, quiet: bool = False) -> None:
        if chip in self.chips:
            self.chips.remove(chip)
        for i in range(self.flow.count()):
            if self.flow.itemAt(i).widget() is chip:
                self.flow.takeAt(i)
                break
        chip.hide()
        chip.deleteLater()
        if not quiet:
            self._show()
            self.edited.emit()

    def _typed(self, text: str) -> None:
        if "," in text or (self.service == "twitch" and " " in text.strip()):
            *done, rest = text.replace(" ", ",").split(",") if self.service == "twitch" else text.split(",")
            for tag in done:
                self._add(tag)
            self.box.setText(rest.lstrip())
            self._show()
        self.edited.emit()

    def _take(self) -> None:
        if self.box.text().strip() and self._add(self.box.text()):
            self.box.clear()
            self._show()
            self.edited.emit()

    def _show(self) -> None:
        used, limit = self._used(self.tags()), self._limit()
        self.count.setText(f"{used} / {limit}")
        # (Petal: a full list isn't a fault) red only past the limit where tags are counted; YouTube's near its end
        full = used > limit if self.service in COUNTED else used > limit - 3
        self.count.setStyleSheet(f"color: {theme.BAD if full else theme.TEXT_BRIGHT}; font-weight: 700;"
                                 " background: transparent;")
        self.box.setEnabled(not (self.service in COUNTED and used >= limit))
        self.chip_area.setVisible(bool(self.chips))
        self.chip_area.setMinimumHeight(self.flow.heightForWidth(max(self.chip_area.width(), 240))
                                        if self.chips else 0)
        self.updateGeometry()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        if self.chips:
            self.chip_area.setMinimumHeight(self.flow.heightForWidth(self.chip_area.width()))
