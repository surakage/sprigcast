"""Change by bloom: a video, image or color that shows another file or color in some blooms.

    ╭ File per bloom ──────────────────────────────╮
    │ Change by bloom                         (●)  │
    │ Starting Soon   starting.webm      Choose… × │
    │ Just Chatting   chatting.webm      Choose… × │
    │ [ + Add bloom ]                              │
    ╰──────────────────────────────────────────────╯

values() gives settings["per_bloom_on"] and settings["per_bloom"] ({bloom id: {"path"| "color": ...}}), the keys
SceneCollection.bloom_settings reads. A bloom left out shows the source's own file or colour.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app.open_folder import pick_start
from sprigcast.app import theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.card import FIELD_STYLE, CardDialog
from sprigcast.app.live_stage import Switch
from sprigcast.core.scene import PER_BLOOM, PER_BLOOM_KEYS, PER_BLOOM_ON
from sprigcast.core.lang import tr, tt

CHIP = theme.button_style(15, "7px 14px")
LABEL_WIDTH = 132
IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)"


def section(title: str) -> tuple[QFrame, QVBoxLayout]:
    """(V1 mockup 45) A titled section card with its edge, the bold title as every pop-up's."""
    from sprigcast.app.card import section as card_section

    return card_section(tt(title), 12)


def name_label(text: str) -> QLabel:
    label = QLabel(tt(text))
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
    label.setFixedWidth(LABEL_WIDTH)
    return label


TITLE_TINTS = {"image": ("picture", "ACCENT"), "media": ("film", "#e8873a"), "browser": ("globe", "#3aa0d8"),
               "chat": ("chat", "#a77bf3"), "gradient": ("stripes", "#f0609e"),
               "pngtuber": ("face", "#f2b83a")}  # (mockup 49)


def title_icon(kind: str) -> tuple[str, str]:
    """(mockup 48) the small coloured mark after an Image, Video File or Browser pop-up's title."""
    name, tint = TITLE_TINTS[kind]
    return name, getattr(theme, tint) if tint.isupper() else tint


def file_detail(path: str) -> str:
    """'PNG · 1920×1080' for a picture, 'MP4' for a video: what the tile says under the file's name."""
    import os

    from PySide6.QtGui import QImageReader

    ext = os.path.splitext(path)[1].lstrip(".").upper()
    if not path:
        return tr("No file yet")
    if not os.path.exists(path):
        return f"{ext} · {tr('Not found')}" if ext else tr("Not found")
    size = QImageReader(path).size()
    return f"{ext} · {size.width()}×{size.height()}" if size.isValid() else ext


class FileTile(QFrame):
    """(V1 mockup 48) The Default card's file: a small picture of it, its name, what it is, and Change. The path
    is kept in `edit`, a hidden field, as the pop-ups always read it."""

    def __init__(self, edit: QLineEdit, kind: str, choose: Callable[[], None], parent: QWidget | None = None):
        super().__init__(parent)
        self.edit, self.kind = edit, kind
        edit.hide()
        self.setObjectName("fileTile")
        self.setStyleSheet(f"#fileTile {{ background: {theme.RAISED}; border-radius: 12px; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 10, 10, 10)
        row.setSpacing(12)
        self.thumb = QLabel()
        self.thumb.setFixedSize(72, 46)
        row.addWidget(self.thumb)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.name = QLabel()
        self.name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        self.detail = QLabel()
        self.detail.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;")
        words.addStretch(1)
        words.addWidget(self.name)
        words.addWidget(self.detail)
        words.addStretch(1)
        row.addLayout(words, 1)
        from sprigcast.app.card import browse_look

        self.change = browse_look(QPushButton())  # a file pick: the app's one Browse look
        self.change.setCursor(Qt.CursorShape.PointingHandCursor)
        self.change.setAutoDefault(False)
        self.change.clicked.connect(choose)
        row.addWidget(self.change)
        edit.textChanged.connect(lambda _t: self.refresh())
        self.refresh()

    def refresh(self) -> None:
        import os

        from PySide6.QtGui import QPixmap

        path = self.edit.text().strip()
        self.name.setText(os.path.basename(path) or tt("Choose a file"))
        self.name.setToolTip(path)
        self.detail.setText(file_detail(path))
        self.change.setText(tt("Change") if path else tt("Choose…"))
        ratio = self.devicePixelRatioF() or 1.0
        w, h = self.thumb.width(), self.thumb.height()
        pix = QPixmap(round(w * ratio), round(h * ratio))
        pix.setDevicePixelRatio(ratio)
        pix.fill(Qt.GlobalColor.transparent)
        from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath

        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(0, 0, w, h, 8, 8)
        p.setClipPath(clip)
        picture = QPixmap(path) if path and self.kind == "image" and os.path.exists(path) else QPixmap()
        if not picture.isNull():
            scaled = picture.scaled(round(w * ratio), round(h * ratio), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                    Qt.TransformationMode.SmoothTransformation)
            scaled.setDevicePixelRatio(ratio)
            p.drawPixmap(round((w - scaled.width() / ratio) / 2), round((h - scaled.height() / ratio) / 2), scaled)
        else:  # no picture to show: the mockup's soft colour, the kind's mark on it
            grad = QLinearGradient(0, 0, w, h)
            start, end = (("#3e8a63", "#7fd3a4") if self.kind == "image" else ("#5b3f8f", "#f08a4b"))
            grad.setColorAt(0, QColor(start))
            grad.setColorAt(1, QColor(end))
            p.fillRect(0, 0, w, h, grad)
            from sprigcast.app import icons

            from sprigcast.sources.media import is_sound_file

            mark = "picture" if self.kind == "image" else "note" if path and is_sound_file(path) else "film"
            icons.paint_icon(p, QRectF(w / 2 - 9, h / 2 - 9, 18, 18), mark, "#ffffff")
        p.end()
        self.thumb.setPixmap(pix)


def swatch_style(colour: str) -> str:
    return (f"QPushButton {{ background: {colour[:7]}; border: 1px solid {theme.EDGE_STRONG}; border-radius: 10px;"
            " min-height: 30px; }")


def pick_colour(parent: QWidget, current: str) -> str | None:
    """The colour picker: "#rrggbbaa", or None when closed."""
    from sprigcast.app.color_picker import pick_color

    colour = pick_color(str(current or "#000000"), parent, tr("Color"))
    if not colour.isValid():
        return None
    return f"#{colour.red():02x}{colour.green():02x}{colour.blue():02x}{colour.alpha():02x}"


class ByBloom(QFrame):
    """The File per bloom (or Color per bloom) card. `kind`: "media", "image" or "color"."""

    def __init__(self, kind: str, blooms: list[tuple[str, str]], settings: dict[str, Any],
                 file_filter: str = IMAGE_FILTER, parent: QWidget | None = None):
        super().__init__(parent)
        self.kind, self.key = kind, PER_BLOOM_KEYS[kind]
        self.blooms = dict(blooms)  # id -> name, in the garden's order
        self.order = [b for b, _ in blooms]
        self.file_filter = file_filter
        from PySide6.QtCore import QSize

        from sprigcast.app import icons
        from sprigcast.app.card import SECTION_NAME, SECTION_STYLE, section_title

        self.setObjectName(SECTION_NAME)  # (V1 mockup 45) a titled card with its edge, like the one above it
        self.setStyleSheet(SECTION_STYLE)
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 14, 18, 16)
        box.setSpacing(12)
        top = QHBoxLayout()
        self.files = kind != "color"  # (mockup 48) a file's card: Per Bloom with its switch, + under the rows
        top.addWidget(section_title(tt("Per bloom") if self.files else tt("Color per bloom")))
        top.addStretch(1)
        # The green Add tile in the title picks a bloom to change (it was a "+ Add bloom" button under the rows)
        self.add = QPushButton()
        self.add.setIcon(icons.press_tile_icon("add", theme.TOOL_TILES["add"], 26))
        self.add.setIconSize(QSize(26, 26))
        self.add.setFixedSize(30, 30)
        self.add.setStyleSheet(theme.BARE_ICON_STYLE)
        self.add.setToolTip(tt("Add bloom"))
        self.add.setAccessibleName(tt("Add bloom"))
        self.add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add.clicked.connect(self._add_menu)
        self.on = Switch()
        self.on.setChecked(bool(settings.get(PER_BLOOM_ON)))
        self.on.setCursor(Qt.CursorShape.PointingHandCursor)
        self.on.setAccessibleName(tt("Change by bloom"))
        self.on.toggled.connect(self._show)
        if self.files:
            top.addWidget(self.on)
            # the green Add tile under the rows adds the next bloom, its file still to choose (user 2026-12-03:
            # the app's own Add, not a plain round +)
            pass
        else:
            top.addWidget(self.add)
        box.addLayout(top)
        if not self.files:
            line = QHBoxLayout()
            line.setSpacing(14)
            changes = name_label("Change by bloom")
            changes.setFixedWidth(QLabel().fontMetrics().horizontalAdvance(changes.text()) + 24)
            line.addWidget(changes)
            line.addStretch(1)
            line.addWidget(self.on)
            box.addLayout(line)
        self.list = QVBoxLayout()
        self.list.setSpacing(8)
        box.addLayout(self.list)
        if self.files:
            box.addWidget(self.add, 0, Qt.AlignmentFlag.AlignLeft)
        self.rows: dict[str, tuple[QWidget, Callable[[], str]]] = {}
        per = settings.get(PER_BLOOM) or {}
        for bloom in self.order:  # the garden's order, blooms since deleted left out
            value = (per.get(bloom) or {}).get(self.key)
            if value not in (None, ""):
                self._add_row(bloom, str(value))
        self._show()

    def _show(self) -> None:
        on = self.on.isChecked()
        for row, _ in self.rows.values():
            row.setVisible(on)
        self.add.setEnabled(len(self.rows) < len(self.order))  # every bloom has its own already: nothing to add
        if self.files:
            self.add.setVisible(on)

    def _add_menu(self) -> None:
        self.on.setChecked(True)  # adding a bloom turns Change by bloom on
        if self.files:  # (mockup 48) the next bloom without its own file; its drop-down picks another
            free = [b for b in self.order if b not in self.rows]
            if free:
                self._add_row(free[0], "")
            return
        menu = V1Menu("", self)
        for bloom in self.order:
            if bloom not in self.rows:
                menu.addAction(self.blooms[bloom], lambda b=bloom: self._add_row(b, "", pick=True))
        menu.exec(self.add.mapToGlobal(self.add.rect().bottomLeft()))

    def _add_row(self, bloom: str, value: str, pick: bool = False) -> None:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        if self.files:
            self._file_row(row, line, bloom, value)
            return
        line.addWidget(name_label(self.blooms.get(bloom, bloom)))
        line.addSpacing(6)  # lines up with the rows below (14 between a name and its setting)
        if self.kind == "color":
            held = [value or "#000000ff"]
            swatch = QPushButton()
            swatch.setStyleSheet(swatch_style(held[0]))
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)

            def choose_colour() -> None:
                picked = pick_colour(self, held[0])
                if picked:
                    held[0] = picked
                    swatch.setStyleSheet(swatch_style(picked))

            swatch.clicked.connect(choose_colour)
            line.addWidget(swatch, 1)
            read = lambda: held[0]  # noqa: E731
            choose = choose_colour
        else:
            path = QLineEdit(value)
            path.setPlaceholderText(tr("Main file"))
            path.setStyleSheet(FIELD_STYLE)
            path.setMinimumHeight(34)
            path.setCursorPosition(0)
            from sprigcast.app.card import browse_look

            button = browse_look(QPushButton(tt("Choose…")))
            button.setCursor(Qt.CursorShape.PointingHandCursor)

            def choose_file() -> None:
                picked, _ = QFileDialog.getOpenFileName(self, tr("Choose a file"), pick_start(path.text(), "video"),
                                                        tr(self.file_filter))
                if picked:
                    path.setText(picked)
                    path.setCursorPosition(0)

            button.clicked.connect(choose_file)
            line.addWidget(path, 1)
            line.addWidget(button)
            read = lambda: path.text().strip()  # noqa: E731
            choose = choose_file
        remove = theme.make_cross(QPushButton(), 26)
        remove.setCursor(Qt.CursorShape.PointingHandCursor)
        remove.setToolTip(tr("Use the main one here"))
        remove.clicked.connect(lambda: self._remove(bloom))
        line.addWidget(remove)
        self.list.addWidget(row)
        self.rows[bloom] = (row, read)
        self._show()
        if pick:
            choose()

    def _file_row(self, row: QWidget, line: QHBoxLayout, bloom: str, value: str) -> None:
        """(mockup 48) [Bloom ▾] [📁 file.png] ×: the bloom's drop-down, its file as a chip, and × to drop it."""
        from PySide6.QtCore import QSize

        from sprigcast.app import icons
        from sprigcast.app.card import combo

        held = {"bloom": bloom, "path": value}
        which = combo(8)
        for b in self.order:
            which.addItem(self.blooms[b], b)
        which.setCurrentIndex(max(0, which.findData(bloom)))
        which.setAccessibleName(tr("Bloom"))

        def moved(_i: int) -> None:
            new = which.currentData()
            if new == held["bloom"]:
                return
            if new in self.rows:  # that bloom has its own row already: stay
                which.blockSignals(True)
                which.setCurrentIndex(which.findData(held["bloom"]))
                which.blockSignals(False)
                return
            self.rows[new] = self.rows.pop(held["bloom"])
            held["bloom"] = new

        which.currentIndexChanged.connect(moved)
        chip = QPushButton()
        chip.setIconSize(QSize(14, 14))
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setAutoDefault(False)

        def show() -> None:
            import os

            path = held["path"]
            chip.setText(os.path.basename(path) if path else tt("Choose a file…"))
            chip.setToolTip(path)
            ink = theme.WARN if path else theme.ACCENT
            chip.setIcon(icons.icon("folder", ink, 14))
            edge = f"1px solid {theme.EDGE}" if path else f"1px dashed {theme.ACCENT}"
            chip.setStyleSheet(f"QPushButton {{ background: {theme.RAISED}; color: "
                               f"{theme.TEXT_BRIGHT if path else theme.ACCENT}; border: {edge}; border-radius: 12px;"
                               " padding: 6px 12px; font-weight: 700; text-align: left; }"
                               f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; }}")

        def choose_file() -> None:
            picked, _ = QFileDialog.getOpenFileName(self, tr("Choose a file"), held["path"], tr(self.file_filter))
            if picked:
                held["path"] = picked
                show()

        chip.clicked.connect(choose_file)
        show()
        line.addWidget(which, 1)
        line.addWidget(chip, 1)
        remove = theme.make_cross(QPushButton(), 26)
        remove.setCursor(Qt.CursorShape.PointingHandCursor)
        remove.setToolTip(tr("Use the main one here"))
        remove.clicked.connect(lambda: self._remove(held["bloom"]))
        line.addWidget(remove)
        self.list.addWidget(row)
        self.rows[bloom] = (row, lambda: held["path"].strip())
        self._show()

    def _remove(self, bloom: str) -> None:
        row, _ = self.rows.pop(bloom)
        row.hide()
        row.deleteLater()
        self._show()

    def values(self) -> dict[str, Any]:
        per = {bloom: {self.key: read()} for bloom, (_, read) in self.rows.items() if read()}
        return {PER_BLOOM_ON: bool(self.on.isChecked() and per), PER_BLOOM: per}


def bloom_list(collection) -> list[tuple[str, str]]:
    """The blooms a file or colour can be set for: (id, name), twins of another left out."""
    return [(s.id, s.name) for s in collection.bloom_choices()] if collection is not None else []


class PictureCard:
    """An image's or colour's settings as one card: its file or colour, then File (Color) per bloom."""

    def __new__(cls, kind: str, title: str, settings: dict[str, Any], blooms: list[tuple[str, str]],
                parent: QWidget | None = None):
        from sprigcast.app.leaf_shell import LeafShell, leaf_name

        dialog = CardDialog(tt("Color") if kind == "color" else tt("Picture"), parent, width=600)
        # (0.8 flat, Petal set 11) the one leaf shape: what it shows in the well, its rows, the per-bloom ones in More
        shell = LeafShell(dialog, kind)
        look = QLabel()
        look.setFixedHeight(104)
        look.setAlignment(Qt.AlignmentFlag.AlignCenter)
        look.setAccessibleName(tr("Preview"))
        shell.picture(look)

        def show_look(value: str) -> None:
            if kind == "color":
                look.setStyleSheet(f"background: {value[:7] if len(value) >= 7 else value}; border-radius: 8px;")
                return
            from PySide6.QtGui import QPixmap

            pic = QPixmap(value) if value else QPixmap()
            look.setStyleSheet(f"background: {theme.PANE_FILL}; border-radius: 8px;")
            look.setPixmap(pic.scaled(186, 100, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation) if not pic.isNull() else QPixmap())

        row = QHBoxLayout()
        row.setSpacing(8)
        if kind == "color":
            held = [str(settings.get("color", "#000000ff"))]
            swatch = QPushButton()
            swatch.setStyleSheet(swatch_style(held[0]))
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)

            def choose() -> None:
                picked = pick_colour(dialog, held[0])
                if picked:
                    held[0] = picked
                    swatch.setStyleSheet(swatch_style(picked))
                    show_look(picked)

            swatch.clicked.connect(choose)
            swatch.setFixedWidth(160)
            row.addWidget(swatch)
            show_look(held[0])
            read = lambda: {"color": held[0]}  # noqa: E731
        else:
            path = dialog.line_edit("Pick an image")
            path.setText(str(settings.get("path", "") or ""))
            path.setCursorPosition(0)
            from sprigcast.app.card import browse_look

            button = browse_look(QPushButton(tt("Choose…")))
            button.setCursor(Qt.CursorShape.PointingHandCursor)

            def choose() -> None:
                picked, _ = QFileDialog.getOpenFileName(dialog, tr("Choose image"), pick_start(path.text(), "image"),
                                                        tr(IMAGE_FILTER))
                if picked:
                    path.setText(picked)
                    path.setCursorPosition(0)

            button.clicked.connect(choose)
            button.hide()
            path.hide()
            row.addWidget(path)
            # (Petal set 11) the file's name and Change; the picture itself is in the well
            import os

            file_name = QLabel()
            file_name.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
            file_name.setMaximumWidth(220)

            def show_name(value: str) -> None:
                words = os.path.basename(value) if value else tr("No picture yet")
                file_name.setText(file_name.fontMetrics().elidedText(words, Qt.TextElideMode.ElideMiddle, 220))
                file_name.setToolTip(value)

            row.addWidget(file_name)
            button.setText(tt("Change") if path.text().strip() else tt("Choose…"))
            button.show()
            row.addWidget(button)
            path.textChanged.connect(show_name)
            path.textChanged.connect(lambda *_: button.setText(tt("Change")))
            show_name(path.text())
            path.textChanged.connect(show_look)
            show_look(path.text())
            read = lambda: {"path": path.text().strip()}  # noqa: E731
        shell.row(tt("Color") if kind == "color" else tt("File"), row)
        if kind == "image":
            shell.filter_rows(backdrop=False)  # Shape: the picture's Frame filter
        per = ByBloom(kind, blooms, settings)
        per.setStyleSheet(f"#{per.objectName()} {{ background: transparent; border: none; }}")  # flat under More
        per.layout().setContentsMargins(0, 0, 0, 0)
        shell.more_layout().addWidget(per)
        shell.name(leaf_name() or (tt("Color") if kind == "color" else tt("Picture")))
        shell.finish(["Another Color in Some Blooms" if kind == "color" else "Another Picture in Some Blooms"])
        dialog.yes = dialog.add_buttons(tr("Save"))
        dialog.foot_edge(16)
        dialog.values = lambda: {**read(), **per.values()}
        dialog.by_bloom = per
        return dialog
