"""One flat shape for every leaf's settings pop-up (0.8 flat, Petal pc-08 set 11, user OK 2026-12-23).

    ╭ [tile] Camera ─────────────────────────────────────╮  the title bar
    │ ┌preview┐ │ Camera              [Logitech C920 ⌄]  │  everyday rows, a line between each
    │ └───────┘ │ Quality        [Light|Balanced|Sharp]  │
    │ Name      │ ...                                    │
    │ [Camera ] │ More  Size · Frame Rate · …          ⌄ │  the rest, folded (a tinted foot row)
    ├───────────┴────────────────────────────────────────┤
    │                                   [Cancel] [Save]  │  the foot bar
    ╰────────────────────────────────────────────────────╯

The left column is the well shade: the leaf's Preview (when the engine gives one) and its Name. The rows on the
right are the leaf's own settings; More holds everything else, nothing removed (settings-07 batch 4).

Shape and Backdrop are the leaf's Frame and Backdrop filters, no second system: the pop-up reads them from the
leaf (`editing`) and main_window applies what changed after Save (`take`), with the Name.
"""

from __future__ import annotations

import sys
from typing import Any

from PySide6.QtCore import QEvent, QObject, QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt

ROW_H = 44
LEFT_W = 210
SHAPES = (("full", "Full"), ("rounded", "Rounded"), ("circle", "Circle"))
BACKDROPS = (("keep", "Keep"), ("blur", "Blur"), ("remove", "Remove"))

_editing: Any = None  # the leaf (SourceConfig) whose pop-up is open, set by main_window
_taken: dict[str, Any] = {}  # what the last saved pop-up changed beyond its settings: name, shape, backdrop


def editing(config: Any) -> None:
    """main_window: the leaf whose settings pop-up opens next (None when done)."""
    global _editing
    _editing = config
    _taken.clear()


def take() -> dict[str, Any]:
    """What the pop-up just saved beyond its own settings (empty when it was cancelled or had none)."""
    got = dict(_taken)
    _taken.clear()
    return got


def shape_now(filters) -> str:
    frame = next((f for f in filters or [] if f.kind == "shape" and f.enabled), None)
    if frame is None:
        return "full"
    shape = str(frame.settings.get("shape", "rounded"))
    return shape if shape in ("rounded", "circle") else ""  # another shape (a star, a mask): none of the three


def backdrop_now(filters) -> str:
    from sprigcast.core.filters import BACKGROUND

    found = next((f for f in filters or [] if f.kind == BACKGROUND and f.enabled), None)
    if found is None:
        return "keep"
    mode = str(found.settings.get("mode", "blur"))
    return mode if mode in ("blur", "remove") else ""  # a picture behind: none of the three


def backdrop_here() -> bool:
    """(settings-07 batch 4: hide rows a computer can't do) the Backdrop finder runs in the Windows engine today."""
    return sys.platform == "win32"


def apply(config: Any, got: dict[str, Any]) -> bool:
    """Put a saved pop-up's Name, Shape and Backdrop on the leaf. True when anything changed."""
    from sprigcast.core.filters import BACKGROUND, filter_kind
    from sprigcast.core.scene import Filter, new_filter_id

    def new_filter(kind: str, settings: dict) -> Filter:
        info = filter_kind(kind)
        return Filter(id=new_filter_id({f.id for f in config.filters}), kind=kind, name=info.label if info else kind,
                      settings={**(dict(info.defaults) if info else {}), **settings})

    changed = False
    name = str(got.get("name", "") or "").strip()
    if name and name != config.name:
        config.name = name
        changed = True
    shape = got.get("shape")
    if shape and shape != shape_now(config.filters):
        frames = [f for f in config.filters if f.kind == "shape"]
        if shape == "full":
            for f in frames:
                f.enabled = False
        elif frames:
            frames[0].enabled = True
            frames[0].settings = {**frames[0].settings, "shape": shape}
        else:
            config.filters.append(new_filter("shape", {"shape": shape}))
        changed = True
    backdrop = got.get("backdrop")
    if backdrop and backdrop != backdrop_now(config.filters):
        found = [f for f in config.filters if f.kind == BACKGROUND]
        if backdrop == "keep":
            for f in found:
                f.enabled = False
        elif found:
            found[0].enabled = True
            found[0].settings = {**found[0].settings, "mode": backdrop}
        else:
            config.filters.append(new_filter(BACKGROUND, {"mode": backdrop}))
        changed = True
    return changed


def _label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
    return label


class _Lined(QWidget):
    """Rows with a hairline under each, side to side."""

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtGui import QColor, QPainter

        p = QPainter(self)
        box = self.layout()
        for i in range(box.count()):
            w = box.itemAt(i).widget()
            if w is not None and w.isVisible():
                p.fillRect(0, w.geometry().bottom(), self.width(), 1, QColor(theme.PANE_LINE))
        p.end()


class _Follow(QObject):
    """A note's row shown and hidden with the note itself."""

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            row = getattr(watched, "visible_row", None)
            if row is not None:
                row.setVisible(not watched.isHidden())
        return False


_follow = _Follow()


def _layout_holding(layout, widget):
    if layout is None:
        return None
    if layout.indexOf(widget) >= 0:
        return layout
    for i in range(layout.count()):
        inner = layout.itemAt(i).layout()
        found = _layout_holding(inner, widget) if inner is not None else None
        if found is not None:
            return found
    return None


def units_outside(root: QWidget) -> None:
    """(Petal 423) the number alone in its box, its unit ("ms", "s", "px", "°") in quiet words just outside it,
    as the flat look does everywhere. The box keeps its value and range; only the suffix moves."""
    from PySide6.QtWidgets import QAbstractSpinBox

    for box in root.findChildren(QAbstractSpinBox):
        unit = box.suffix().strip() if hasattr(box, "suffix") else ""
        parent = box.parentWidget()
        layout = _layout_holding(parent.layout() if parent is not None else None, box)
        if not unit or layout is None:
            continue
        box.setSuffix("")
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        layout.replaceWidget(box, holder)
        line.addWidget(box)
        words = QLabel(unit)
        words.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        line.addWidget(words)
        line.addStretch(1)
        holder.setVisible(not box.isHidden())
        box.show()
        if getattr(box, "visible_row", None) is None:
            box.visible_row = holder
            box.installEventFilter(_follow)


class _Elided(QLabel):
    """More's list of what it holds; when the card is too narrow for all of it, the names that fit whole, then …"""

    def __init__(self, text: str):
        super().__init__(text)
        self.full = text
        self.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; font-weight: 600; background: transparent;")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # (Petal row 10: "Pause When Hid…") whole names only: as many as fit, then "…"; none when not even one fits
        room = max(0, self.width() - 2)
        metrics = self.fontMetrics()
        parts = self.full.split(" · ")
        shown = self.full
        if metrics.horizontalAdvance(shown) > room:
            shown = ""
            for n in range(len(parts) - 1, 0, -1):
                trial = " · ".join(parts[:n]) + " …"
                if metrics.horizontalAdvance(trial) <= room:
                    shown = trial
                    break
        if shown != self.text():
            self.setText(shown)


class _Bar(QFrame):
    """More's foot row: a click opens or folds it (a QFrame: a QPushButton's size ignores the row inside it)."""

    toggled = Signal(bool)

    def __init__(self):
        super().__init__()
        self._on = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(tr("More"))

    def isChecked(self) -> bool:  # noqa: N802
        return self._on

    def setChecked(self, on: bool) -> None:  # noqa: N802
        if on != self._on:
            self._on = on
            self.toggled.emit(on)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.setChecked(not self._on)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.setChecked(not self._on)
        else:
            super().keyPressEvent(event)


class LeafShell:
    """The flat leaf shape on a CardDialog: call after the dialog has made its widgets, then row() each everyday
    setting, more_row()/more_layout() the rest, then finish() before add_buttons."""

    def __init__(self, dialog, kind: str, key: str | None = None):
        """kind: the leaf's kind as + Add draws it (camera, capture_card, game_capture, ...): its tile heads the bar."""
        from sprigcast.app.add_leaf import _kind_pixmap

        self.dialog = dialog
        self.key = key or kind  # for More's open/closed memory
        dialog.flat_shell(None)
        mark = QLabel()
        mark.setPixmap(_kind_pixmap(kind, 28))
        mark.setFixedSize(28, 28)
        mark.setStyleSheet("background: transparent;")
        dialog._head.layout().insertWidget(0, mark)
        dialog.leaf_shell = self
        body = dialog.body
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.holder = QWidget()
        line = QHBoxLayout(self.holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        self.left = QFrame()
        self.left.setObjectName("leafWell")
        self.left.setFixedWidth(LEFT_W)
        self.left.setStyleSheet(f"#leafWell {{ background: {theme.BG}; border: none;"
                                f" border-right: 1px solid {theme.PANE_LINE}; }}")
        self.left_box = QVBoxLayout(self.left)
        self.left_box.setContentsMargins(12, 12, 12, 14)
        self.left_box.setSpacing(6)
        self.name_box: QLineEdit | None = None
        right = QWidget()
        right_box = QVBoxLayout(right)
        right_box.setContentsMargins(0, 0, 0, 0)
        right_box.setSpacing(0)
        self.rows = _Lined()
        self.rows_box = QVBoxLayout(self.rows)
        self.rows_box.setContentsMargins(0, 0, 0, 0)
        self.rows_box.setSpacing(0)
        right_box.addWidget(self.rows)
        self.more_bar: _Bar | None = None
        self.more = QWidget()
        self.more.setObjectName("leafMore")
        self.more.setStyleSheet("#leafMore { background: transparent; }")
        self.more_box = QVBoxLayout(self.more)
        self.more_box.setContentsMargins(16, 12, 16, 14)
        self.more_box.setSpacing(10)
        right_box.addWidget(self.more)
        right_box.addStretch(1)
        self.right_box = right_box
        line.addWidget(self.left)
        line.addWidget(right, 1)
        self.shape: Any = None
        self.backdrop: Any = None

    # the left column -----------------------------------------------------------------------------------------
    def name(self, text: str) -> QLineEdit:
        self.left_box.addWidget(_quiet(tt("Name")))
        self.name_box = QLineEdit(text)
        self._name_was = text
        self.name_box.setAccessibleName(tr("Name"))
        from sprigcast.app.card import FIELD_STYLE

        self.name_box.setStyleSheet(FIELD_STYLE)  # (Petal, 12-28) white in Light, not the well's tan
        self.left_box.addWidget(self.name_box)
        return self.name_box

    def picture(self, widget: QWidget) -> None:
        """The Preview (or the leaf's picture) at the top of the well."""
        self.left_box.insertWidget(0, widget)

    def preview(self, view: QWidget | None, tall: int = 104) -> None:
        """add_preview's Preview moved to the top of the well (its card dropped)."""
        if view is None:
            return
        frame = view.parentWidget()
        self.dialog.body.removeWidget(frame)
        view.setFixedHeight(tall)
        self.picture(view)
        frame.deleteLater()

    def note(self, label: QWidget) -> QWidget:
        """A line that says what the pick above does, under the rows (padded to their edge); shown with its row."""
        row = QWidget()
        box = QVBoxLayout(row)
        box.setContentsMargins(16, 8, 16, 8)
        box.addWidget(label)
        self.rows_box.addWidget(row)
        label.visible_row = row
        label.installEventFilter(_follow)  # the row comes and goes with its line
        row.setVisible(not label.isHidden())
        return row

    # the right column ----------------------------------------------------------------------------------------
    def lined_more(self) -> QVBoxLayout:
        """More's rows with the same lines between them as the everyday ones: row(..., into=this)."""
        rows = _Lined()
        box = QVBoxLayout(rows)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        self.more_box.setContentsMargins(0, 0, 0, 0)
        self.more_box.addWidget(rows)
        return box

    def row(self, label: str, widget: QWidget | QLayout | None = None, at: int | None = None,
            into: QVBoxLayout | None = None) -> QWidget:
        """One everyday setting: its name at the left, the control at the right, a line under it."""
        rows = into if into is not None else self.rows_box
        line = QWidget()
        line.setMinimumHeight(ROW_H)
        box = QHBoxLayout(line)
        box.setContentsMargins(16, 6, 14, 6)
        box.setSpacing(12)
        box.addWidget(_label(label))
        box.addStretch(1)
        if isinstance(widget, QLayout):
            box.addLayout(widget)
        elif widget is not None:
            if not widget.accessibleName():  # (Dew, build 18: the webcam's Mirror switch said nothing to a screen
                widget.setAccessibleName(label)  # reader) a control is named by its row, unless it has a name
            box.addWidget(widget)
        if at is None:
            rows.addWidget(line)
        else:
            rows.insertWidget(at, line)
        return line

    def filter_rows(self, shape: bool = True, backdrop: bool = True) -> None:
        """Shape and Backdrop: the leaf's Frame and Backdrop filters (only when main_window said which leaf)."""
        from sprigcast.app.segmented import Segmented

        filters = getattr(_editing, "filters", None)
        if filters is None:
            return
        if shape:
            self.shape = Segmented([(k, w) for k, w in SHAPES], shape_now(filters))
            self.shape.setToolTip(tr("The sprig's Frame filter: its other shapes are in Filters"))
            self.row(tt("Shape"), self.shape)
        if backdrop and backdrop_here():
            self.backdrop = Segmented([(k, w) for k, w in BACKDROPS], backdrop_now(filters))
            self.backdrop.setToolTip(tr("The sprig's Backdrop filter: its picture and edges are in Filters"))
            self.row(tt("Backdrop"), self.backdrop)

    def more_layout(self) -> QVBoxLayout:
        return self.more_box

    def more_row(self, label: str, widget: QWidget | QLayout) -> QWidget:
        """A setting under More: its name at the left, the control at the right."""
        line = QWidget()
        box = QHBoxLayout(line)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        box.addWidget(_label(label))
        box.addStretch(1)
        if isinstance(widget, QLayout):
            box.addLayout(widget)
        else:
            if not widget.accessibleName():
                widget.setAccessibleName(label)
            box.addWidget(widget)
        self.more_box.addWidget(line)
        return line

    def finish(self, more_words: list[str]) -> None:
        """The More foot row (its contents named, folded unless it was left open) and the holder in the body."""
        if self.more_box.count():
            bar = self.more_bar = _Bar()
            bar.setObjectName("leafMoreBar")
            bar.setFixedHeight(ROW_H)
            bar.setStyleSheet(f"#leafMoreBar {{ background: {theme.PANE_TITLE}; border: none;"
                              f" border-bottom: 1px solid {theme.PANE_LINE}; }}"
                              f"#leafMoreBar:hover {{ background: {theme.RAISED}; }}")
            inside = QHBoxLayout(bar)
            inside.setContentsMargins(16, 0, 14, 0)
            inside.setSpacing(10)
            inside.addWidget(_label(tt("More")))
            said = _Elided(" · ".join(tt(w) for w in more_words))
            said.setMinimumWidth(0)
            said.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # never widens the card
            bar.setToolTip(" · ".join(tt(w) for w in more_words))
            inside.addWidget(said, 1)
            self.chevron = QLabel()
            self.chevron.setStyleSheet("background: transparent;")
            inside.addWidget(self.chevron)
            self.right_box.insertWidget(1, bar)
            open_now = QSettings().value(f"leaf_more/{self.key}", False, bool)
            bar.toggled.connect(self._fold)
            bar._on = open_now
            self._fold(open_now, save=False)
        else:
            self.more.hide()
        units_outside(self.holder)
        self.left_box.addStretch(1)  # the picture and Name at the top of the well
        self.dialog.body.addWidget(self.holder, 1)
        self.drop_leftovers()

    def drop_leftovers(self) -> None:
        """The old shape's cards and titles whose rows moved into the shell stay children of the body, laid out
        nowhere (the size check found them at 0,0 640x480): hidden, so nothing shows outside its place."""
        from PySide6.QtCore import QTimer

        def drop():
            body = self.dialog.body
            holder = body.parentWidget()
            if holder is None:
                return
            for child in holder.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
                if child is not self.holder and _layout_holding(body, child) is None and not child.isWindow():
                    child.hide()

        drop()
        QTimer.singleShot(0, self.dialog, drop)  # and any a dialog drops after building its shell

    def _fold(self, on: bool, save: bool = True) -> None:
        self.more.setVisible(on)
        self.chevron.setPixmap(icons.pixmap("chevron-up" if on else "chevron-down",
                                            theme.LABEL, 14))
        if save:
            QSettings().setValue(f"leaf_more/{self.key}", on)
        if on and self.dialog.isVisible() and hasattr(self.dialog, "_widen_to_fit"):
            # (Poppy, French Text) what More holds can be wider than the closed card: the card grows to hold it
            # whole, as it does when it opens, never narrower than it was
            from sprigcast.app.card import fit_texts

            fit_texts(self.dialog)
            self.dialog._widen_to_fit()
        self.dialog.adjustSize()

    def keep(self) -> None:
        """On Save: the Name, Shape and Backdrop go to main_window (take)."""
        _taken.clear()
        if self.name_box is not None and self.name_box.text().strip() != self._name_was:  # only a name typed here:
            _taken["name"] = self.name_box.text()  # the pop-up's own renaming (a new camera's name) stays otherwise
        if self.shape is not None and self.shape.value():
            _taken["shape"] = self.shape.value()
        if self.backdrop is not None and self.backdrop.value():
            _taken["backdrop"] = self.backdrop.value()


def _quiet(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; font-weight: 600; background: transparent;")
    return label


def leaf_name() -> str:
    return str(getattr(_editing, "name", "") or "")
