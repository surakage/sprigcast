"""(user 2026-12-03 "easier to set up instead of one box to type everything in") the Socials leaf's list as rows:
each a platform picked from a drop-down (its official icon in its brand colour) and the handle to show, with a red
trash to take it out and the green Add tile for one more.

It still keeps the plugin's own text, one "Platform: handle" line each (a second colon's Label words stay as they
were), so nothing about the Socials card or saved gardens changes. text() / setText() read and write that text.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import combo
from sprigcast.core.lang import tr, tt

ICON = 18


def _glyph(path: str, color: str, size: int = ICON) -> QPixmap:
    """A platform's shape filled with its brand colour (the store's art is white, made for the dark card)."""
    from PySide6.QtSvg import QSvgRenderer

    ratio = 2.0
    pix = QPixmap(int(size * ratio), int(size * ratio))
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(path).render(p, QRectF(0, 0, pix.width(), pix.height()))
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(pix.rect(), QColor(color))
    p.end()
    pix.setDevicePixelRatio(ratio)
    return pix


def platform_choices(module: Any) -> list[tuple[str, str, QIcon]]:
    """[(key, name, icon)] A to Z by name, one per name (Twitter and PSN are X and PlayStation), Website last."""
    folder = module._assets_dir()
    seen: dict[str, tuple[str, str, QIcon]] = {}
    for key, (name, icon, color) in module.PLATFORMS.items():
        if name not in seen:
            seen[name] = (name, name, QIcon(_glyph(str(folder / f"{icon}.svg"), color)))
    name, icon, color = module.WEBSITE
    rows = sorted(seen.values(), key=lambda row: row[1].lower())
    rows.append((name, name, QIcon(_glyph(str(folder / f"{icon}.svg"), color))))
    return rows


class _Row(QWidget):
    removed = Signal(object)
    changed = Signal()

    def __init__(self, choices, platform: str, handle: str, label: str, globe: QIcon, field_style: str = ""):
        super().__init__()
        self.label = label  # words of your own under the handle: kept, not shown here
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        self.platform = combo(9)
        self.platform.setIconSize(QSize(ICON, ICON))
        for key, name, icon in choices:
            self.platform.addItem(icon, name, key)
        at = self._find(platform)
        if at < 0 and platform:  # a place of your own (Discord): kept, with the globe
            self.platform.addItem(globe, platform, platform)
            at = self.platform.count() - 1
        self.platform.setCurrentIndex(max(0, at))
        self.platform.setFixedWidth(150)
        self.platform.setStyleSheet(self.platform.styleSheet() + " QComboBox { font-size: 14px; font-weight: 700; }")
        self.platform.setAccessibleName(tt("Platform"))
        self.platform.currentIndexChanged.connect(self.changed)
        self.handle = QLineEdit(handle)
        if field_style:
            self.handle.setStyleSheet(field_style)
        self.handle.setPlaceholderText(tr("@yourname"))
        self.handle.setAccessibleName(tt("Handle"))
        self.handle.setCursorPosition(0)
        self.handle.textChanged.connect(self.changed)
        from sprigcast.app import icons

        trash = QPushButton()
        trash.setIcon(QIcon(icons.pixmap("pack:trash", theme.BAD, 17, 2.0)))
        trash.setIconSize(QSize(17, 17))
        trash.setFixedSize(30, 30)
        trash.setStyleSheet(theme.BARE_ICON_STYLE)
        trash.setToolTip(tt("Remove"))
        trash.setAccessibleName(tt("Remove"))
        trash.setCursor(Qt.CursorShape.PointingHandCursor)
        trash.setAutoDefault(False)
        trash.clicked.connect(lambda: self.removed.emit(self))
        line.addWidget(self.platform)
        line.addWidget(self.handle, 1)
        line.addWidget(trash)

    def _find(self, platform: str) -> int:
        want = platform.strip().lower().replace(" ", "")
        aliases = {"twitter": "x", "psn": "playstation"}
        want = aliases.get(want, want)
        for i in range(self.platform.count()):
            if str(self.platform.itemData(i)).lower().replace(" ", "") == want:
                return i
        return -1

    def line(self) -> str:
        handle = self.handle.text().strip()
        if not handle:
            return ""
        out = f"{self.platform.currentData()}: {handle}"
        return f"{out}: {self.label}" if self.label else out


class SocialsEditor(QWidget):
    """The rows, then the green Add tile. text() is the plugin's own one-line-each list."""

    textChanged = Signal(str)  # noqa: N815 (Qt's name, so the form treats it like a text box)

    def __init__(self, text: str, module: Any, parent: QWidget | None = None, field_style: str = ""):
        super().__init__(parent)
        self.field_style = field_style
        self.module = module
        self.choices = platform_choices(module)
        self.globe = self.choices[-1][2]
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(8)
        box.addLayout(self.rows_box)
        from sprigcast.app.pngtuber_dialog import _add_tile

        self.add = _add_tile("Add a social")
        self.add.clicked.connect(lambda: self._add_row("Twitch", "", "", focus=True))
        box.addWidget(self.add, 0, Qt.AlignmentFlag.AlignLeft)
        self.rows: list[_Row] = []
        self.setText(text)

    def _add_row(self, platform: str, handle: str, label: str, focus: bool = False) -> None:
        row = _Row(self.choices, platform, handle, label, self.globe, self.field_style)
        row.removed.connect(self._remove)
        row.changed.connect(lambda: self.textChanged.emit(self.text()))
        self.rows.append(row)
        self.rows_box.addWidget(row)
        if focus:
            used = {r.platform.currentText() for r in self.rows[:-1]}
            free = next((i for i, (_k, name, _i) in enumerate(self.choices) if name not in used), 0)
            row.platform.setCurrentIndex(free)  # the next place not on the list yet
            row.handle.setFocus()
            self.textChanged.emit(self.text())
        self._fit()

    def _remove(self, row: _Row) -> None:
        self.rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        self.textChanged.emit(self.text())
        self._fit()

    def _fit(self) -> None:
        top = self.window()
        if top is not None and top is not self and top.isVisible():
            from PySide6.QtCore import QTimer

            QTimer.singleShot(0, top, top.adjustSize)

    def text(self) -> str:
        return "\n".join(line for line in (r.line() for r in self.rows) if line)

    def setText(self, text: str) -> None:  # noqa: N802
        for row in list(self.rows):
            row.setParent(None)
            row.deleteLater()
        self.rows = []
        for raw in str(text or "").splitlines():
            if ":" not in raw:
                continue
            platform, rest = raw.split(":", 1)
            if ":" in rest and not rest.strip().lower().startswith(("http", "//")):
                handle, label = rest.split(":", 1)
            else:
                handle, label = rest, ""
            if handle.strip():
                self._add_row(platform.strip(), handle.strip(), label.strip())
        if not self.rows:
            self._add_row("Twitch", "", "")
