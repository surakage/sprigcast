"""The Filters window for one source: add, remove, reorder, switch on/off and tune its filters."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QLineF,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import a11y
from sprigcast.app import theme
from sprigcast.app.menu_look import V1Menu
from sprigcast.app.card import CardWindow
from sprigcast.core import looks
from sprigcast.core.filters import (
    Field,
    fields_for,
    filter_kind,
    filter_kinds,
    settings_for,
    shown_name,
    switch,
)
from sprigcast.core.scene import Filter, SourceConfig, canvas_shared, new_filter_id
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)


def _unshown(flt: Filter) -> dict:
    """What a filter keeps that isn't a field in its form (a barrel roll's count of runs, a VST plugin's own
    settings): editing keeps it."""
    hidden = {f.key for f in fields_for(flt.kind, flt.settings) if f.hidden}
    return {k: v for k, v in flt.settings.items() if k == "run" or k in hidden}


AUDIO_KINDS = {"audio_input", "audio_output", "app_audio"}


def media_of(source: SourceConfig) -> str:
    if source.kind == "media":  # a sound file takes sound filters; a video, picture filters
        from sprigcast.sources.media import is_sound_file

        return "audio" if is_sound_file(source.settings.get("path", "")) else "video"
    return "audio" if source.kind in AUDIO_KINDS else "video"


# Copied filters (user 2026-11-26): one filter or all of a leaf's, from the Filters window or the Leaves menu,
# pasted onto another leaf. Kept for the whole session, shared by every Filters window.
COPIED_FILTERS: list[Filter] = []


def copy_filters(filters: list[Filter]) -> int:
    COPIED_FILTERS[:] = [f.model_copy(deep=True) for f in filters]
    return len(COPIED_FILTERS)


def filter_media(flt: Filter) -> str | None:
    info = filter_kind(flt.kind)
    return info.media if info is not None else None  # from a plugin that isn't loaded: not pasted


def pasteable(medias: set[str], own_canvas: bool = False) -> list[Filter]:
    """The copied filters that fit here: the right kind of filter (picture or sound), and on a canvas's own
    list none of the ones that change the source itself."""
    return [f for f in COPIED_FILTERS if filter_media(f) in medias and not (own_canvas and canvas_shared(f.kind))]


def paste_filters(target: list[Filter], medias: set[str], own_canvas: bool = False) -> int:
    """The copied filters onto `target`, a leaf's list. A picture effect the leaf already has takes the copied
    settings in its place (one of each effect per leaf); anything else goes on the end. Returns how many."""
    pasted = 0
    for copied in pasteable(medias, own_canvas):
        flt = copied.model_copy(deep=True, update={"id": new_filter_id()})
        same = next((i for i, f in enumerate(target) if f.kind == flt.kind), None)
        if filter_media(flt) == "video" and same is not None:
            target[same] = flt.model_copy(update={"id": target[same].id})
        else:
            names, base, n = {f.name for f in target}, flt.name, 2
            while flt.name in names:
                flt.name, n = f"{base} {n}", n + 1
            target.append(flt)
        pasted += 1
    return pasted


def looks_folder() -> Path:
    """Documents\\SprigCast\\Looks: where SprigCast saves looks you make, and where it looks first for .cube files."""
    from PySide6.QtCore import QStandardPaths

    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return Path(docs or Path.home() / "Documents") / "SprigCast" / "Looks"


def file_problem(path: str) -> str:
    """Why a picked file can't be used, or "" if it's fine (or nothing is picked yet)."""
    if not path:
        return ""
    if not Path(path).is_file():
        return "That file isn't there any more."
    if path.lower().endswith(".cube"):
        try:
            looks.read_cube(path)
        except looks.LutError as exc:
            return str(exc)
    if path.lower().endswith((".shader", ".effect", ".hlsl")):
        from sprigcast.core import shader_files

        return shader_files.load(path)[1]
    return ""



_CHECKER: tuple | None = None  # (the theme's two colours, the brush) so a theme change makes a new one


def _checker_brush():
    """A soft 12 px checkerboard as one brush tile."""
    global _CHECKER
    from PySide6.QtGui import QBrush, QPixmap

    colors = (theme.CARD, theme.PANEL)
    if _CHECKER is None or _CHECKER[0] != colors:
        cell = 12
        tile = QPixmap(cell * 2, cell * 2)
        tile.fill(QColor(theme.PANEL))
        painter = QPainter(tile)
        painter.fillRect(cell, 0, cell, cell, QColor(theme.CARD))
        painter.fillRect(0, cell, cell, cell, QColor(theme.CARD))
        painter.end()
        _CHECKER = (colors, QBrush(tile))
    return _CHECKER[1]

class FilterForm(QWidget):
    """Sliders, checkboxes and color buttons for one filter's fields. Emits `changed` on every edit."""

    changed = Signal()
    acted = Signal(str)  # an "..._action" field's button, by its key

    def __init__(self, fields: list[Field], values: dict, parent: QWidget | None = None,
                 sounds: list[tuple[str, str]] | None = None):
        super().__init__(parent)
        self.fields = fields
        self.sounds = sounds or []  # (id, name): what a "sound" field (Ducking's "When this plays") offers
        self.getters: dict[str, Callable[[], object]] = {}
        self.setters: dict[str, Callable[[object], None]] = {}
        self.rows: dict[str, QWidget] = {}
        self.form = form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)  # (Petal 414) the rows on the bar's left edge
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(14)
        for f in fields:
            if f.hidden:
                continue
            self.rows[f.key] = self._widget(f, values.get(f.key, f.default))
            label = QLabel(tr(f.label))
            label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")  # the theme's text, not Qt's dark
            form.addRow(tr(label), self.rows[f.key])
        self.changed.connect(self._show_rows)
        self._show_rows()

    def paintEvent(self, event) -> None:  # noqa: N802
        """(0.8 flat, Petal 414) a hairline between the shown rows, halfway down the gap, as in the other flat pop-ups."""
        rows = []
        for i in range(self.form.rowCount()):
            item = self.form.itemAt(i, QFormLayout.ItemRole.FieldRole) or self.form.itemAt(i, QFormLayout.ItemRole.SpanningRole)
            widget = item.widget() if item is not None else None
            if widget is not None and widget.isVisible():
                rows.append(widget.geometry())
        if len(rows) < 2:
            return
        p = QPainter(self)
        gap = self.form.verticalSpacing() // 2
        for above in rows[:-1]:
            p.fillRect(QRect(0, above.bottom() + gap, self.width(), 1), QColor(theme.PANE_LINE))
        p.end()

    def _show_rows(self) -> None:
        """Show only the rows that matter for the current choices (a file row only when "from a file")."""
        for f in self.fields:
            if f.show_when is not None and f.key in self.rows:
                key, wanted = f.show_when
                getter = self.getters.get(key)
                self.form.setRowVisible(self.rows[f.key], getter is not None and getter() in wanted)

    def _widget(self, f: Field, value) -> QWidget:
        kind = f.kind
        if kind == "action":
            button = QPushButton(str(f.default))
            button.setObjectName(f"action_{f.key}")
            button.setStyleSheet(RAISED_PILL)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda: self.acted.emit(f.key))
            return button
        if kind == "bool":
            box = QCheckBox()
            box.setChecked(bool(value))
            box.toggled.connect(self.changed)
            self.getters[f.key], self.setters[f.key] = box.isChecked, lambda v: box.setChecked(bool(v))
            return box
        if kind in ("choice", "sound"):
            combo = QComboBox()
            combo.setObjectName("filterPick")
            choices = f.choices if kind == "choice" else [("", "Pick a sound"), *self.sounds]
            for data, label in choices:
                combo.addItem(tr(label), data)
            combo.setCurrentIndex(max(0, combo.findData(value)))
            combo.currentIndexChanged.connect(self.changed)
            self.getters[f.key] = combo.currentData
            self.setters[f.key] = lambda v: combo.setCurrentIndex(max(0, combo.findData(v)))
            return combo
        if kind == "color":
            button = QPushButton()
            button.setMinimumWidth(120)

            def show(text: str) -> None:
                button.setProperty("color", text)
                button.setText(tr(text))
                fg = "#000" if QColor(text[:7]).lightness() > 128 else "#fff"
                button.setStyleSheet(f"background: {text[:7]}; color: {fg}; padding: 4px;")

            def pick() -> None:
                from sprigcast.app.color_picker import pick_color

                color = pick_color(str(button.property("color"))[:7], self, tr(f.label), alpha=False)
                if color.isValid():
                    show(color.name())
                    self.changed.emit()

            show(str(value))
            button.clicked.connect(pick)
            self.getters[f.key], self.setters[f.key] = (lambda: str(button.property("color"))), lambda v: show(str(v))
            return button
        if kind in ("int", "float"):
            return self._slider(f, value)
        if kind == "file":
            return self._file(f, str(value))
        from PySide6.QtWidgets import QLineEdit

        edit = QLineEdit(str(value))
        edit.textChanged.connect(self.changed)
        self.getters[f.key], self.setters[f.key] = edit.text, lambda v: edit.setText(str(v))
        return edit

    def _file(self, f: Field, value: str) -> QWidget:
        """The picked file's name, a Choose… pill, and a note if the file can't be used."""
        from PySide6.QtWidgets import QFileDialog

        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(8)
        name = QLabel()
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 600; background: transparent;")
        from sprigcast.app.card import browse_look

        choose = browse_look(QPushButton(tt("Choose…")))  # a file pick: the app's one Browse look
        choose.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(name, 1)
        row.addWidget(choose)
        col.addLayout(row)
        note = QLabel()
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.WARN}; background: transparent;")
        col.addWidget(note)
        box.setProperty("path", value)

        def show(path: str) -> None:
            box.setProperty("path", path)
            name.setText((Path(path).name if path else tr("Nothing picked yet")))
            name.setToolTip(path)
            problem = file_problem(path)
            note.setText(tr(problem))
            note.setVisible(bool(problem))

        def pick() -> None:
            current = str(box.property("path") or "")
            start = str(Path(current).parent) if current else str(looks_folder() if f.key == "file" else Path.home())
            path, _ = QFileDialog.getOpenFileName(self, tr(f.label), start, f.file_types or tr("All files (*)"))
            if path:
                show(path)
                self.changed.emit()

        show(value)
        choose.clicked.connect(pick)
        self.getters[f.key] = lambda: str(box.property("path") or "")
        self.setters[f.key] = lambda v: show(str(v))
        return box

    def _slider(self, f: Field, value) -> QWidget:
        is_int = f.kind == "int"
        scale = 1 if is_int else round(1 / f.step) if f.step < 1 else 1
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(round(f.minimum * scale), round(f.maximum * scale))
        spin: QSpinBox | QDoubleSpinBox
        if is_int:
            spin = QSpinBox()
            spin.setRange(int(f.minimum), int(f.maximum))
        else:
            spin = QDoubleSpinBox()
            spin.setRange(f.minimum, f.maximum)
            spin.setDecimals(2 if f.step < 0.1 else 1 if f.step < 1 else 0)
        spin.setSingleStep(f.step)
        # (0.8 flat, Petal 414) the unit sits outside the box, in a slot every row keeps, so all boxes are one width
        # and the sliders end on one line
        # (user rule 2026-12-03, Petal 2026-12-23) as wide as its widest value and no wider, the number in the middle;
        # the room it frees goes to the slider
        from PySide6.QtGui import QFontMetrics

        bold = QFont(spin.font())
        bold.setWeight(QFont.Weight.Bold)
        ends = [spin.textFromValue(v) for v in (f.minimum, f.maximum)]
        widest = max(QFontMetrics(bold).horizontalAdvance(t) for t in ends)
        spin.setFixedWidth(max(NUMBER_BOX, widest + 10 * 2 + 2 + 14))  # its padding, its edge, a little air
        spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spin.setValue(value)
        slider.setValue(round(float(value) * scale))
        slider.valueChanged.connect(lambda v: spin.setValue(v if is_int else v / scale))

        def from_spin(v) -> None:
            slider.blockSignals(True)
            slider.setValue(round(v * scale))
            slider.blockSignals(False)
            self.changed.emit()

        spin.valueChanged.connect(from_spin)
        layout.addWidget(slider, 1)
        layout.addWidget(spin)
        unit = QLabel(f.suffix.strip())
        unit.setObjectName("filterUnit")
        unit.setFixedWidth(UNIT_SLOT)
        unit.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; font-size: 12px; background: transparent;")
        layout.addWidget(unit)
        self.getters[f.key] = spin.value
        self.setters[f.key] = lambda v: spin.setValue(v)
        return row

    def values(self) -> dict:
        return {key: get() for key, get in self.getters.items()}

    def set_values(self, values: dict) -> None:
        for key, value in values.items():
            if key in self.setters:
                self.setters[key](value)


# On a PANEL pop-up, pills use the shared button look and number boxes are one step lighter.
RAISED_PILL = theme.SMALL_PILL_STYLE
# (V1 mockup 15) the settings card's small buttons: Save as Look…, Defaults, and Remove in red
SMALL_BUTTON = theme.button_style(11, "4px 11px", extra="font-size: 13px; font-weight: 700; min-height: 18px;")
# (user 2026-12-03) Remove is the app's red pill and Defaults gets its own amber, at the small buttons' size
_SMALL_SHAPE = "QPushButton { border-radius: 11px; padding: 4px 11px; font-size: 13px; font-weight: 800; min-height: 18px; }"
REMOVE_SMALL = theme.REMOVE_PILL + _SMALL_SHAPE
RESET_SMALL = SMALL_BUTTON + theme.RESET_COLORS
# A part of the Filters window (the list, a filter's settings): a soft card on the window, so the parts read apart.
SECTION_STYLE = "#{name} {{ background: %s; border: 1px solid %s; border-radius: 18px; }}" % (theme.SECTION,
                                                                                         theme.SECTION_EDGE)


def flat_bar(top_line: bool = True, height: int = 40) -> tuple[QFrame, QHBoxLayout]:
    """(0.8 flat, Petal filters) a tinted title bar across its column, a hairline under it (and over it, unless it
    sits right under the head), its words 16 px in: the Filters window's one left edge."""
    bar = QFrame()
    bar.setObjectName("filtersBar")
    bar.setStyleSheet(f"#filtersBar {{ background: {theme.PANE_TITLE}; border: none; border-radius: 0px;"
                      + (f" border-top: 1px solid {theme.PANE_LINE};" if top_line else "")
                      + f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
    bar.setMinimumHeight(height)
    row = QHBoxLayout(bar)
    row.setContentsMargins(16, 0, 16, 0)
    row.setSpacing(8)
    return bar, row


FLAT_PART = "#{name} {{ background: transparent; border: none; border-radius: 0px; }}"
NUMBER_STYLE = (
    # (V1 mockup 15) the value boxes are fields: the field fill with its edge, green while typing in one
    f"QSpinBox, QDoubleSpinBox, QLineEdit, QComboBox {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT};"
    f" border: 1px solid {theme.FIELD_EDGE}; border-radius: 12px; padding: 5px 10px; }}"
    f"QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border-color: {theme.ACCENT}; }}"
    "QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button"
    " { subcontrol-origin: margin; width: 0px; height: 0px; border: none; }")


# Each filter's icon (app/icons.py), drawn sharp at every Windows scale.
KIND_ICONS = {
    "barrel_roll": "spin", "shader": "prism", "tilt": "tilt", "hang": "hang", "blackout": "curtain", "blur": "mist", "chroma_key": "greenscreen",
    "color_correction": "tone", "color_key": "colorcut", "lut": "mood", "freeze": "freeze", "glow": "glow",
    "luma_key": "lightcut", "pixelate": "mosaic", "scroll": "drift", "shadow": "shadow", "shape": "frame",
    "sharpen": "crisp", "stroke": "outline", "background_effect": "backdrop",
    "move": "pack:glide", "move_value": "pack:slide", "move_sound": "pack:bounce", "move_camera": "pack:panzoom",
}


def icon_name(kind: str) -> str:
    return KIND_ICONS.get(kind, "sliders")


# (V1 mockup 15) each filter's tile color, by its group: Color amber, Cut out green, Look violet, Motion blue
GROUP_TILES = {"Color": "amber", "Cut out": "green", "Look": "violet", "Motion": "blue", "More": "slate"}


def paint_filter_tile(p: QPainter, tile: QRectF, kind: str) -> None:
    """The filter's tile: its group's colour, a darker rim, and the filter's glyph in white."""
    from sprigcast.app import icon_pack, icons

    top, mid, edge = icon_pack.TILE[GROUP_TILES.get(KIND_GROUPS.get(kind, "More"), "slate")]
    # (user 2026-12-04: no glow on Build or in pop-ups) the button tiles' flat look with the darker rim
    icons.paint_bubble_tile(p, tile, top, mid, QColor(edge).darker(135).name(), max(1.0, p.device().devicePixelRatioF()),
                            bold=True, glow=False)
    name, inside = icon_name(kind), tile.adjusted(6, 6, -6, -6)
    if name.startswith("pack:"):  # from the icon pack: a picture at this screen's scale
        ratio = max(1.0, p.device().devicePixelRatioF())
        p.drawPixmap(inside.topLeft(), icons.pixmap(name, "#ffffff", round(inside.width()), ratio))
    else:
        icons.paint_icon(p, inside, name, "#ffffff", 1.6)


class FilterRow(QStyledItemDelegate):
    """One filter in the list: its icon, its name and an on/off switch, all painted (crisp at any scale).
    A click on the switch turns the filter on or off; a click anywhere else picks it."""

    HEIGHT = 44
    SWITCH = QSize(34, 20)

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(option.rect.width(), self.HEIGHT)

    def _switch_rect(self, rect: QRect) -> QRect:
        return QRect(rect.right() - 16 - self.SWITCH.width(), rect.center().y() - self.SWITCH.height() // 2 + 1,
                     self.SWITCH.width(), self.SWITCH.height())

    def paint(self, p: QPainter, option, index) -> None:
        from sprigcast.app import icons

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = option.rect  # (0.8 flat) a full-width row, a hairline under it
        picked = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        on = index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value or \
            index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked
        if picked or hover:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.RAISED if picked else theme.RAISED_HOVER))
            p.drawRect(r)
        p.fillRect(QRect(r.left(), r.bottom(), r.width(), 1), QColor(theme.PANE_LINE))
        kind = index.data(Qt.ItemDataRole.UserRole + 1) or ""
        info = filter_kind(kind)
        if info is not None and info.media == "audio":
            # (V1 mockup 42) a sound filter's place in the chain: a grip to drag it by, then its number
            tile = QRectF(r.left() + 12, r.top(), 40, r.height())
            p.setPen(QColor(theme.MUTED))
            p.setFont(option.font)
            p.drawText(QRectF(tile.left(), tile.top(), 14, tile.height()), Qt.AlignmentFlag.AlignCenter, "⠿")
            number = QFont(option.font)
            number.setWeight(QFont.Weight.Bold)
            p.setFont(number)
            p.setPen(QColor(theme.TEXT_BRIGHT if picked else theme.TEXT))
            p.drawText(QRectF(tile.left() + 16, tile.top(), 24, tile.height()), Qt.AlignmentFlag.AlignCenter,
                       str(index.row() + 1))
        else:
            # (V1 mockup 15) the filter's own colored tile, a white glyph on it; dimmed while the filter is off
            tile = QRectF(r.left() + 16, r.center().y() - 13, 26, 26)
            p.setPen(Qt.PenStyle.NoPen)
            if not on:
                p.setOpacity(0.55)
            paint_filter_tile(p, tile, kind)
            p.setOpacity(1.0)
        sw = self._switch_rect(r)
        text = QRect(int(tile.right()) + 10, r.top(), sw.left() - int(tile.right()) - 18, r.height())
        font = QFont(option.font)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT if on or picked else theme.LABEL))
        name = QFontMetrics(font).elidedText(index.data(Qt.ItemDataRole.DisplayRole) or "", Qt.TextElideMode.ElideRight,
                                             text.width())
        p.drawText(text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name)
        # on the picked row's green (Light) the switch kept its shape only by a thin edge in the row's ink
        # (user 2026-12-09 "toggles look too bright when selected") a calmer green, no white ring on the picked row
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.ACCENT) if on else QColor(theme.EDGE_STRONG))  # (Petal 414) the app's Switch
        p.drawRoundedRect(QRectF(sw), sw.height() / 2, sw.height() / 2)
        p.setPen(Qt.PenStyle.NoPen)
        knob = sw.height() - 6
        x = sw.right() - 2 - knob if on else sw.left() + 3
        p.setBrush(QColor("#ffffff" if on else theme.MUTED))  # (Petal 414) the white knob on green in both looks
        p.drawEllipse(QRectF(x, sw.top() + 3, knob, knob))
        p.restore()

    def editorEvent(self, event, model, option, index) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.MouseButtonRelease and \
                self._switch_rect(option.rect).adjusted(-6, -6, 6, 6).contains(event.position().toPoint()):
            now = index.data(Qt.ItemDataRole.CheckStateRole)
            on = now == Qt.CheckState.Checked or now == Qt.CheckState.Checked.value
            model.setData(index, Qt.CheckState.Unchecked if on else Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
            return True
        return super().editorEvent(event, model, option, index)


# Where each filter sits in the Add filter picker (A to Z inside each group; a plugin's lands in More).
KIND_GROUPS = {
    "color_correction": "Color", "lut": "Color",
    "background_effect": "Cut out", "chroma_key": "Cut out", "color_key": "Cut out", "luma_key": "Cut out",
    "sharpen": "Look", "shape": "Look", "glow": "Look", "blur": "Look", "pixelate": "Look", "stroke": "Look",
    "shadow": "Look",
    "shader": "Look", "blackout": "Motion", "scroll": "Motion", "freeze": "Motion", "barrel_roll": "Motion", "tilt": "Motion", "hang": "Motion",
    "move": "Motion", "move_value": "Motion", "move_sound": "Motion", "move_camera": "Motion",
}
GROUP_ORDER = ("Color", "Cut out", "Look", "Motion", "More")


class AddPicker(QFrame):
    """Add filter: a search box over every filter as an icon tile, grouped (Color, Cut out, Look, Motion).
    Type to narrow it, Enter adds the first match. A filter the source already has is greyed out."""

    picked = Signal(str)  # kind
    TILE = QSize(116, 92)
    INSET = 12  # room each side of a tile's name, so no name brushes the tile's edge

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setObjectName("addPicker")
        self.tiles: dict[str, QToolButton] = {}  # label -> tile
        self._groups: list[tuple[QLabel, list[QToolButton]]] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.box = QFrame()
        self.box.setObjectName("addPickerBox")
        edge = QColor(theme.ACCENT)
        edge.setAlpha(90)
        self.box.setStyleSheet(
            f"#addPickerBox {{ background: {theme.PANEL}; border: 1px solid {edge.name(QColor.NameFormat.HexArgb)};"
            " border-radius: 18px; }"
            f"QToolButton {{ background: {theme.CARD}; color: {theme.TEXT}; border: 1px solid {theme.EDGE_STRONG};"
            f" border-radius: 14px; padding: 8px {self.INSET}px 8px; font-weight: 550; }}"
            f"QToolButton:hover, QToolButton:focus {{ background: {theme.SELECT_BG}; border-color: {theme.ACCENT_DARK};"
            f" color: {theme.SELECT_TEXT}; }}"
            f"QToolButton:disabled {{ color: {theme.MUTED}; background: transparent; }}"
            f"QLineEdit {{ background: {theme.CHROME}; color: {theme.TEXT}; border: 1px solid {theme.FIELD_EDGE};"
            " border-radius: 12px; padding: 7px 10px; }"
            f"QLineEdit:focus {{ border-color: {theme.ACCENT}; }}"
            f"QLabel {{ color: {theme.MUTED}; font-weight: 600; background: transparent; }}"
            "QScrollArea { border: none; }" + theme.CLEAR_SCROLL)
        outer.addWidget(self.box)
        lay = QVBoxLayout(self.box)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        from sprigcast.app import icons

        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search"))
        self.search.addAction(icons.icon("search", theme.MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        a11y.name_field(self.search)  # (Dew, trial 3) its search and clear buttons named for screen readers
        self.search.textChanged.connect(self._narrow)
        self.search.returnPressed.connect(self._first)
        lay.addWidget(self.search)
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroller.setFrameShape(QScrollArea.Shape.NoFrame)
        lay.addWidget(self.scroller, 1)
        self.setFixedWidth(4 * self.TILE.width() + 3 * 8 + 32 + 4 + 24)  # 4 tiles, margins, the scroll bar

    def fill(self, kinds: list, used: set[str], media: str) -> None:
        """Tiles for these filter kinds; `used` kinds are greyed (one of each effect per source)."""
        from sprigcast.app import icons
        from sprigcast.core.filters import OLD_LABELS

        self.tiles.clear()
        self._groups.clear()
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 4, 0)
        col.setSpacing(8)
        grouped: dict[str, list] = {}
        for info in kinds:
            group = KIND_GROUPS.get(info.kind, "More") if media == "video" else "Sound"
            grouped.setdefault(group, []).append(info)
        for group in [g for g in (*GROUP_ORDER, "Sound") if g in grouped]:
            heading = QLabel(tr(group))
            col.addWidget(heading)
            grid = QGridLayout()
            grid.setSpacing(8)
            buttons = []
            for n, info in enumerate(sorted(grouped[group], key=lambda k: k.label.lower())):
                tile = QToolButton()
                tile.setParent(self.box)  # styled now, so its name is measured in the font it's drawn in
                tile.ensurePolished()
                tile.setText(self.fit_name(info.label, tile.font()).replace("&", "&&"))  # "Pan & Zoom", not a shortcut
                # greyed when already added; drawn once per run, not each time the window fills (row 201)
                tile.setIcon(icons.icon(icon_name(info.kind), theme.ACCENT, 22, greyed=theme.MUTED))
                tile.setIconSize(QSize(22, 22))
                tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                tile.setFixedSize(self.TILE)
                tile.setCursor(Qt.CursorShape.PointingHandCursor)
                tile.setProperty("kind", info.kind)
                tile.setProperty("words", f"{info.label} {OLD_LABELS.get(info.kind, '')} {group}".lower())
                if media == "video" and info.kind in used:
                    tile.setEnabled(False)
                    tile.setToolTip(tr("Already added"))
                tile.clicked.connect(lambda _=False, kind=info.kind: self._pick(kind))
                grid.addWidget(tile, n // 4, n % 4)
                buttons.append(tile)
                self.tiles[info.label] = tile
            grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            col.addLayout(grid)
            self._groups.append((heading, buttons))
        # (Dew, 0.7 test build 4) a search that matches nothing says so, not a blank list
        self.none = QLabel(tr("Nothing found. Try another word."))
        self.none.setWordWrap(True)
        self.none.setStyleSheet(f"color: {theme.MUTED}; background: transparent; padding: 8px 2px;")
        self.none.hide()
        col.addWidget(self.none)
        col.addStretch(1)
        self.scroller.setWidget(inner)
        self.search.clear()
        rows = sum((len(b) + 3) // 4 for _, b in self._groups)
        self.setFixedHeight(min(560, 16 * 2 + 40 + 10 + len(self._groups) * 30 + rows * (self.TILE.height() + 8) + 8))

    def name_font(self) -> QFont:
        font = QFont(self.font())
        font.setWeight(QFont.Weight(550))
        return font

    def fit_name(self, label: str, font: QFont | None = None) -> str:
        """A tile's name whole: on one line when it fits inside the tile's inset, else broken onto two lines
        at the space that keeps the longer line shortest (Noise / Suppression), never cut short with ....
        `font`: the tile's own, once styled (measured in a smaller font, GNOME's bigger text showed "Gree…reen",
        Lichen's Ubuntu, build 19)."""
        fonts = [QFontMetrics(self.name_font())] + ([QFontMetrics(font)] if font is not None else [])

        def width(text: str) -> int:  # the wider of the two, so it fits whichever the tile ends up drawn in
            return max(m.horizontalAdvance(text) for m in fonts)

        room = self.TILE.width() - 2 * self.INSET - 4
        if width(label) <= room or " " not in label:
            return label
        words = label.split(" ")
        splits = [(" ".join(words[:n]), " ".join(words[n:])) for n in range(1, len(words))]
        top, bottom = min(splits, key=lambda s: max(width(s[0]), width(s[1])))
        return f"{top}\n{bottom}"

    def _narrow(self, text: str) -> None:
        wanted = text.strip().lower()
        for heading, buttons in self._groups:
            any_shown = False
            for tile in buttons:
                show = not wanted or wanted in str(tile.property("words"))
                tile.setVisible(show)
                any_shown |= show
            heading.setVisible(any_shown)
        none = getattr(self, "none", None)
        if none is not None:
            none.setVisible(bool(wanted) and not any(not h.isHidden() for h, _b in self._groups))

    def _first(self) -> None:
        tile = next((t for _, b in self._groups for t in b if not t.isHidden() and t.isEnabled()), None)
        if tile is not None:
            self._pick(str(tile.property("kind")))

    def _pick(self, kind: str) -> None:
        self.hide()
        self.picked.emit(kind)

    def open_below(self, anchor: QWidget) -> None:
        from PySide6.QtGui import QGuiApplication

        spot = anchor.mapToGlobal(QPoint(0, anchor.height() + 6))
        screen = QGuiApplication.screenAt(spot) or QGuiApplication.primaryScreen()
        room = screen.availableGeometry()
        x = min(max(room.left(), spot.x()), room.right() - self.width())
        y = spot.y() if spot.y() + self.height() <= room.bottom() else anchor.mapToGlobal(QPoint(0, 0)).y() - self.height() - 6
        self.move(x, max(room.top(), y))
        self.show()
        self.search.setFocus()


def nv12_to_rgba(data: bytes, width: int, height: int):
    """An NV12 picture (BT.709, limited range, as the engine makes for encoders) as H x W x 4 RGBA."""
    import numpy as np

    y = np.frombuffer(data, np.uint8, width * height).reshape(height, width).astype(np.float32)
    uv = np.frombuffer(data, np.uint8, width * height // 2, width * height).reshape(height // 2, width // 2, 2)
    uv = uv.astype(np.float32).repeat(2, 0).repeat(2, 1) - 128.0
    luma = (y - 16.0) * (255.0 / 219.0)
    u, v = uv[..., 0] * (255.0 / 224.0), uv[..., 1] * (255.0 / 224.0)
    r = luma + 1.5748 * v
    g = luma - 0.1873 * u - 0.4681 * v
    b = luma + 1.8556 * u
    out = np.empty((height, width, 4), np.uint8)
    out[..., 0], out[..., 1], out[..., 2] = (np.clip(c, 0, 255) for c in (r, g, b))
    out[..., 3] = 255
    return out


LEAN_ROOM = 0.7  # how big a leaned picture (Tilt) is drawn in Before and after: its near side needs the rest


class EngineGrab:
    """The Filters window's pictures from the engine.

    While the engine draws, both come from it as two small views of the source alone (Engine.set_view): Before
    with no looks at all and After with the window's unapplied filters (Engine.set_view_effects), and the pictures come every frame, ready for the window to take
    15 times a second. Opened before the engine runs, it asks for single pictures (Engine.grab_source), 5 a second.
    stop() lets go of the views when the window closes.

    PC 2026-11-22: After showed nothing with Backdrop. Asking for Before let go of After's view every time, and the
    view showed the source's own filters, not the window's."""

    BEFORE, AFTER = "filters-before", "filters-after"
    LONG_SIDE = 480

    def __init__(self, engine, collection):
        self.engine, self.collection = engine, collection
        self.native = getattr(engine, "_native", None) is not None and hasattr(engine, "set_view_effects")
        self.every_ms = 66 if self.native else 200
        self.latest: dict[str, tuple] = {}  # view name -> (bytes, w, h, frame number), from the render thread
        self._made: dict[str, tuple] = {}  # view name -> (frame number, RGBA picture) last handed to the window
        self._count = 0
        self._tapped: str | None = None  # the source the views show
        self._looks: tuple | None = None  # what the After view's looks were made from
        self._room = 1.0  # under 1 while the draft leans (Tilt): both pictures drawn smaller, with room to lean

    def __call__(self, source_id: str, back: Callable, raw: bool, limit: int, filters: list | None = None) -> None:
        """filters: the window's unapplied copies, drawn instead of the source's own (After only)."""
        if filters is not None:  # (Before comes without them: it keeps the room After was last given)
            self._room = LEAN_ROOM if any(f.kind == "tilt" and f.enabled for f in filters) else 1.0
        if not self.native:
            self.engine.grab_source(source_id, back, raw, limit, filters=None if raw else filters, room=self._room)
            return
        if self._tapped != (source_id, self._room):
            self._tap(source_id)
        if not raw:
            if filters is None:  # (looked up only then: a pop-up's draft leaf isn't in the garden)
                source = next((s for s in self.collection.sources if s.id == source_id), None)
                filters = source.filters if source else []
            self._send_looks(source_id, filters)
        back(self._picture(self.BEFORE if raw else self.AFTER))

    def _picture(self, name: str):
        got = self.latest.get(name)
        if got is None:
            return None
        made = self._made.get(name)
        if made is not None and made[0] == got[3]:
            return made[1]  # no new frame since: the same picture, not converted again
        picture = nv12_to_rgba(got[0], got[1], got[2])
        self._made[name] = (got[3], picture)
        return picture

    def _send_looks(self, source_id: str, filters: list) -> None:
        from sprigcast.core.filters import VideoEffects, video_effects
        from sprigcast.core.scene import item_key

        looks = (source_id, tuple((f.kind, f.enabled, repr(sorted(f.settings.items()))) for f in filters))
        if looks == self._looks:
            return
        self._looks = looks
        self.engine.set_view_effects({item_key(f"view:{self.BEFORE}", source_id): VideoEffects(),
                                      item_key(f"view:{self.AFTER}", source_id): video_effects(filters)})

    def _tap(self, source_id: str) -> None:
        self.stop()
        canvases = [c for c in self.collection.canvases if c.enabled] or self.collection.canvases
        if not canvases:
            return
        canvas = max(canvases, key=lambda c: c.width / max(1, c.height))  # the widest: the window's picture is wide
        k = min(1.0, self.LONG_SIDE / max(canvas.width, canvas.height))
        size = (max(2, round(canvas.width * k) // 2 * 2), max(2, round(canvas.height * k) // 2 * 2))
        for name in (self.BEFORE, self.AFTER):
            self.engine.set_view(name, canvas.id, "draft", (source_id, self.LONG_SIDE, self._room))
            self.engine.add_frame_tap(f"view:{name}", self._taker(name), nv12_size=size)
        self._tapped = (source_id, self._room)

    def _taker(self, name: str) -> Callable:
        takers = self.__dict__.setdefault("_takers", {})
        if name not in takers:
            def take(frame, name=name) -> None:  # render thread: keep the newest, nothing more
                self._count += 1
                self.latest[name] = (bytes(frame.data), frame.width, frame.height, self._count)

            take.every_s = self.every_ms / 1000.0  # the window asks this often: the engine needn't hand over more
            takers[name] = take
        return takers[name]

    def stop(self) -> None:
        if self._tapped is None:
            return
        for name in (self.BEFORE, self.AFTER):
            self.engine.remove_frame_tap(f"view:{name}", self._taker(name))
            self.engine.set_view(name, None)
        self.engine.set_view_effects({})
        self._tapped, self._looks = None, None
        self.latest, self._made = {}, {}


class _Grabbed(QObject):
    """Carries a picture from the render thread to the window (queued). No parent: a grab that lands after the
    window closed reaches no one instead of a deleted widget."""

    got = Signal(object, bool)  # QImage or None, raw (Before)


class BeforeAfter(QWidget):
    """The source live, with its filters off on the left of the split and on to the right. Drag the split.
    Fixed height (a height that follows the width loops in a scroll area: the Transitions crash, #688)."""

    HEIGHT = 240
    EVERY_MS = 200  # 5 pictures a second of each side, small (LIMIT), only while the window shows

    LIMIT = 480

    def __init__(self, source_id: str, grab: Callable, parent: QWidget | None = None,
                 draft: Callable[[], list] | None = None):
        super().__init__(parent)
        self.source_id, self.fetch = source_id, grab
        self.draft = draft  # the window's unapplied filters (copies) for the After side
        self.before: QImage | None = None
        self.after: QImage | None = None
        self.split = 0.5
        self._waiting = 0
        self._dragging = False
        self.setFixedHeight(self.HEIGHT)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.setAccessibleName(tr("Before and after"))
        self.bridge = _Grabbed()
        self.bridge.got.connect(self._take)
        self.timer = QTimer(self)
        self.timer.setInterval(getattr(grab, "every_ms", self.EVERY_MS))  # the native engine's views: smoother
        self.timer.timeout.connect(self.ask)
        # The first pictures wait until the window is up. Asking straight away had the engine make its two
        # views in the same moment the window was being laid out and painted: one late frame of 148 ms the
        # first time Filters opened and 48 ms after (PC 2026-11-25). Apart, each fits in a frame or two.
        self.first = QTimer(self)
        self.first.setSingleShot(True)
        self.first.setInterval(self.FIRST_MS)
        self.first.timeout.connect(self._start)

    FIRST_MS = 150

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.first.start()

    def _start(self) -> None:
        if self.isVisible():
            self.ask()
            self.timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.first.stop()
        self.timer.stop()
        super().hideEvent(event)

    def ask(self) -> None:
        """Ask for the next pair, unless the last pair hasn't come back yet (a busy PC isn't asked for more)."""
        if self._waiting or not self.isVisible():
            return
        bridge = self.bridge
        for raw in (True, False):
            def back(picture, raw=raw):
                image = None
                if picture is not None and getattr(picture, "ndim", 0) == 3 and picture.shape[0] and picture.shape[1]:
                    h, w = picture.shape[:2]
                    image = QImage(picture.tobytes(), w, h, w * 4, QImage.Format.Format_RGBA8888_Premultiplied).copy()
                    if picture.shape[2] == 4 and not picture[..., 3].any():
                        image.setText("seeThrough", "1")  # nothing in it: said in words, not a dark box
                bridge.got.emit(image, raw)

            self._waiting += 1
            try:
                if self.draft is not None and not raw:
                    self.fetch(self.source_id, back, raw, self.LIMIT, filters=self.draft())
                else:
                    self.fetch(self.source_id, back, raw, self.LIMIT)
            except Exception:
                self._waiting = 0
                return

    def _take(self, image, raw: bool) -> None:
        self._waiting = max(0, self._waiting - 1)
        if raw:
            self.before = image
        else:
            self.after = image
        self.update()

    def _picture_rect(self, inner: QRectF) -> QRectF:
        image = self.after or self.before
        if image is None or image.isNull():
            return inner
        scale = min(inner.width() / image.width(), inner.height() / image.height())
        w, h = image.width() * scale, image.height() * scale
        return QRectF(inner.center().x() - w / 2, inner.center().y() - h / 2, w, h)

    def paintEvent(self, event) -> None:  # noqa: N802
        from sprigcast.app import icons

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(box, 14, 14)
        p.setClipPath(clip)
        p.fillRect(box, QColor(theme.CHROME))
        split_x = box.left() + box.width() * self.split
        # the After side on a soft checkerboard, so a key or cut-out shows what's see-through
        right = QRectF(split_x, box.top(), box.right() - split_x, box.height())
        # One tiled brush, not a fillRect per 12 px cell: thousands of Python calls a paint froze the window for
        # 2.4 s on a slow PC (Ubuntu build 36).
        p.fillRect(right, _checker_brush())
        picture = self._picture_rect(box.adjusted(10, 10, -10, -10))
        for image, side in ((self.before, QRectF(box.left(), box.top(), split_x - box.left(), box.height())),
                            (self.after, right)):
            if image is not None and not image.isNull():
                p.save()
                p.setClipRect(side, Qt.ClipOperation.IntersectClip)
                p.drawImage(picture, image)
                p.restore()
        def clear(image) -> bool:
            return image is None or image.isNull() or image.text("seeThrough") == "1"

        if self.before is None and self.after is None:
            p.setPen(QColor(theme.MUTED))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, tr("No picture yet"))
        elif clear(self.before) and clear(self.after):
            # Dew 0.7-3: a web page leaf with nothing drawn (an alert box between alerts, or a page asleep because no
            # bloom on screen shows it) left the box empty and dark, with no word why
            p.setPen(QColor(theme.MUTED))
            p.drawText(box.adjusted(24, 0, -24, 0), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       tr("Nothing to see yet: this sprig is see-through right now"))
        # the split, its round handle, and the two chips
        p.setPen(QPen(QColor(theme.TEXT_BRIGHT), 2))
        p.drawLine(QPointF(split_x, box.top()), QPointF(split_x, box.bottom()))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.TEXT_BRIGHT))
        p.drawEllipse(QPointF(split_x, box.center().y()), 15, 15)
        icons.paint_icon(p, QRectF(split_x - 8, box.center().y() - 8, 16, 16), "drift", theme.ACCENT_TEXT, 2.0)
        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        metrics = QFontMetrics(font)
        for text, left in (("Before", True), ("After", False)):
            w = metrics.horizontalAdvance(text) + 22
            chip = QRectF(box.left() + 12 if left else box.right() - 12 - w, box.top() + 12, w, 26)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(chip, 13, 13)
            p.setPen(QColor(theme.TEXT_BRIGHT))
            p.drawText(chip, Qt.AlignmentFlag.AlignCenter, tr(text))
        p.end()

    def _move_split(self, x: float) -> None:
        self.split = min(1.0, max(0.0, x / max(1, self.width())))
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._move_split(event.position().x())
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            self._move_split(event.position().x())
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._dragging = False
        event.accept()


# Sound filters -------------------------------------------------------------------------------------------
# User 2026-11-21: sound filters get their own live view, picked by what the filter does, so a change can be
# understood as you make it: a live curve for loudness filters, a spectrum for tone filters, a waveform for the
# rest. Before and after meters under it, and a Listen switch (Off, Before, After) to hear either side.

CURVE_KINDS = frozenset({"noise_gate", "compressor", "upward_compressor", "expander", "limiter"})
SPECTRUM_KINDS = frozenset({"eq3", "low_cut", "de_esser", "noise_suppression", "vst"})  # a VST: most change the tone
DB_LOW = -60.0  # the curve's and meters' quietest shown level
SPECTRUM_LOW = -96.0


def view_for(kind: str | None) -> str:
    """Which live view explains a filter best: "curve", "spectrum" or "waveform"."""
    if kind in CURVE_KINDS:
        return "curve"
    if kind in SPECTRUM_KINDS:
        return "spectrum"
    return "waveform"


def curve_out(kind: str, settings: dict, level_db: float) -> float:
    """What a loudness filter makes of a steady sound at level_db (its static curve, as drawn)."""
    s = settings
    if kind == "compressor":
        t, r = float(s["threshold_db"]), max(1.0, float(s["ratio"]))
        out = level_db if level_db <= t else t + (level_db - t) / r
        return out + float(s.get("output_db", 0.0))
    if kind == "limiter":
        return min(level_db, float(s["threshold_db"]))
    if kind == "expander":
        t, r = float(s["threshold_db"]), max(1.0, float(s["ratio"]))
        # FFmpeg's gate turns a sound down by 60 dB at most (range=0.001, core/filters.py Expander)
        return level_db if level_db >= t else max(level_db - 60.0, t + (level_db - t) * r)
    if kind == "upward_compressor":
        t, r = float(s["threshold_db"]), max(1.0, float(s["ratio"]))
        return level_db if level_db >= t else t + (level_db - t) / r
    if kind == "noise_gate":
        return level_db if level_db >= float(s["open_db"]) else -120.0
    return level_db


def bands(samples, count: int = 40, low_hz: float = 60.0, high_hz: float = 16000.0):
    """Loudness (dB) in `count` bands spaced like hearing (log), from the newest 4096 samples."""
    import numpy as np

    take = samples[-4096:]
    if len(take) < 4096:
        take = np.pad(take, (4096 - len(take), 0))
    window = np.hanning(len(take)).astype(np.float32)
    power = np.abs(np.fft.rfft(take * window)) / (len(take) / 4)
    freqs = np.fft.rfftfreq(len(take), 1 / 48000)
    edges = np.geomspace(low_hz, high_hz, count + 1)
    out = np.empty(count, np.float32)
    for i in range(count):
        picked = power[(freqs >= edges[i]) & (freqs < edges[i + 1])]
        level = float(picked.max()) if len(picked) else 0.0
        out[i] = 20 * np.log10(level) if level > 1e-6 else SPECTRUM_LOW
    return np.maximum(out, SPECTRUM_LOW)


def column_peaks(samples, columns: int):
    """The loudest sample in each of `columns` even slices, 0 to 1, in one NumPy step. A slice at a time in Python
    (np.array_split and a loop) held the window 0.6-1.9 s a paint on an AMD E2 (Mikedog151, 2026-11-24)."""
    import numpy as np

    data = np.abs(np.asarray(samples, dtype=np.float32))
    if columns <= 0:
        return np.zeros(0, np.float32)
    if len(data) < columns:
        data = np.pad(data, (columns - len(data), 0))
    per = len(data) // columns
    return np.minimum(1.0, data[len(data) - per * columns:].reshape(columns, per).max(axis=1))


class SoundView(QWidget):
    """The live view over a sound filter's settings: the curve, the spectrum or the waveform (by the picked
    filter), twin Before/After meters, and the Listen switch. Draws from preview.snapshot() 15 times a second,
    only while showing. Fixed height, as BeforeAfter."""

    HEIGHT = 262
    PANEL_HEIGHT = 178
    EVERY_MS = 66
    SLOWEST_MS = 500  # a slow PC: the view still moves, twice a second
    PAINT_BUDGET_MS = 12  # a paint that takes longer than this slows the view down

    def __init__(self, preview, selected: Callable[[], Filter | None], parent: QWidget | None = None):
        super().__init__(parent)
        self.preview = preview
        self.selected = selected
        self.setFixedHeight(self.HEIGHT)
        self.setAccessibleName(tr("Sound before and after"))
        self._held = [DB_LOW, DB_LOW]  # meter peaks, falling slowly
        # (V1 mockup 42) One titled card: "Before and After" with Listen Off | Before | After at the right of its
        # title, the view under it, and the two meters standing beside the view.
        self.bottom = QFrame(self)
        self.bottom.setObjectName("soundMeters")
        self.bottom.setStyleSheet(f"#soundMeters {{ background: transparent; border: none; border-radius: 0px;"
                                  f" border-bottom: 1px solid {theme.PANE_LINE}; }}")  # (0.8 flat)
        card = QVBoxLayout(self.bottom)
        card.setContentsMargins(18, 12, 14, 14)
        card.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(10)
        title = QLabel(tt("Before and after"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                            " background: transparent;")
        head.addWidget(title)
        head.addStretch(1)
        listen = QLabel(tt("Listen"))
        listen.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; font-weight: 700;")
        head.addWidget(listen)
        # (user 2026-12-09) the brand's own quick-pick pill, snug to its words, silver pick: it was a box of its own,
        # too big round its buttons, with a gray pick that read off-brand
        from sprigcast.app.segmented import Segmented

        seg = Segmented([("off", "Off"), ("before", "Before"), ("after", "After")], "off")
        seg.picked.connect(self.set_listen)
        self.listen_seg = seg
        self.listen_buttons: dict[str, QPushButton] = seg.buttons
        for mode, b in self.listen_buttons.items():
            b.setAccessibleName(tr("Listen off") if mode == "off" else tr("Listen {value}", value=mode))
        head.addWidget(seg)
        card.addLayout(head)
        body = QHBoxLayout()
        body.setSpacing(16)
        self.panel = QWidget()
        self.panel.setFixedHeight(self.PANEL_HEIGHT)
        self.panel.paintEvent = self._paint_panel  # type: ignore[method-assign]
        body.addWidget(self.panel, 1)
        self.meters = QWidget()
        self.meters.setFixedSize(92, self.PANEL_HEIGHT)
        self.meters.paintEvent = self._paint_meters  # type: ignore[method-assign]
        body.addWidget(self.meters)
        card.addLayout(body)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.addWidget(self.bottom)
        self.timer = QTimer(self)
        self.timer.setInterval(self.EVERY_MS)
        self.timer.timeout.connect(self._tick)

    def set_listen(self, mode: str) -> None:
        self.listen_seg.set_value(mode)
        self.preview.set_listen(mode)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        self.panel.update()
        self.meters.update()

    def _paced(self, took_ms: float) -> None:
        """Keep the view's paints a small share of the window's time: one over budget halves the rate (to twice
        a second at the slowest), and quick ones bring it back up. On a slow PC the view moves less smoothly
        instead of holding the window (Mikedog151's E2, 2026-11-24)."""
        now = self.timer.interval()
        if took_ms > self.PAINT_BUDGET_MS:
            wanted = min(self.SLOWEST_MS, max(now * 2, int(took_ms * 8)))
        elif took_ms < self.PAINT_BUDGET_MS / 3:
            wanted = max(self.EVERY_MS, now - 33)
        else:
            wanted = now
        if wanted != now:
            self.timer.setInterval(wanted)

    def view(self) -> str:
        flt = self.selected()
        return view_for(flt.kind if flt is not None else None)

    # Drawing ------------------------------------------------------------------------------------------

    def _chip(self, p: QPainter, box: QRectF, text: str, end: float | None = None, color: str | None = None,
              dot: bool = False) -> QRectF:
        """A dark chip in the top row: from the left, or ending at x=end. dot: a colored dot as its key."""
        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        w = QFontMetrics(font).horizontalAdvance(text) + (36 if dot else 22)
        chip = QRectF(end - w if end is not None else box.left() + 12, box.top() + 12, w, 26)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(chip, 13, 13)
        text_box = chip
        if dot:
            p.setBrush(QColor(color or theme.TEXT_BRIGHT))
            p.drawEllipse(QPointF(chip.left() + 15, chip.center().y()), 4, 4)
            text_box = chip.adjusted(14, 0, 0, 0)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(text_box, Qt.AlignmentFlag.AlignCenter, tr(text))
        return chip

    def _paint_panel(self, event) -> None:
        import time

        started = time.perf_counter()
        try:
            self._draw_panel(event)
        finally:
            self._paced((time.perf_counter() - started) * 1000)

    def _draw_panel(self, _event) -> None:
        before, after, levels = self.preview.snapshot()
        p = QPainter(self.panel)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.panel.rect())
        clip = QPainterPath()
        clip.addRoundedRect(box, 14, 14)
        p.setClipPath(clip)
        p.fillRect(box, QColor(theme.CHROME))
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        for i in range(1, 4):  # the mockup's grid behind every view
            x = box.left() + box.width() * i / 4
            y = box.top() + box.height() * i / 4
            p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
            p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
        inner = box.adjusted(16, 48, -16, -14)
        view = self.view()
        flt = self.selected()
        key: tuple = ()
        if view == "curve" and flt is not None:
            self._paint_curve(p, box.adjusted(4, 4, -4, -4), flt, levels)  # (mockup 42) the whole view, no chips
        elif view == "spectrum":
            self._paint_spectrum(p, inner, before, after)
            self._chip(p, box, "Spectrum")
            key = (("After", theme.ACCENT), ("Before", theme.MUTED))
        else:
            self._paint_wave(p, inner, before, after)
            self._chip(p, box, "Waveform")
            key = (("After", theme.ACCENT), ("Before", theme.MUTED))
        end = box.right() - 12
        for text, color in key:
            end = self._chip(p, box, text, end=end, color=color, dot=True).left() - 8
        p.end()

    def _paint_wave(self, p: QPainter, box: QRectF, before, after) -> None:
        mid = box.center().y()
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        p.drawLine(QPointF(box.left(), mid), QPointF(box.right(), mid))
        columns = max(1, int(box.width() / 3))
        step = box.width() / columns
        for samples, color, alpha in ((before, theme.MUTED, 110), (after, theme.ACCENT, 255)):
            c = QColor(color)
            c.setAlpha(alpha)
            p.setPen(QPen(c, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            levels = column_peaks(samples, columns)
            p.drawLines([QLineF(x, mid - h, x, mid + h) for x, h in
                         zip((box.left() + (i + 0.5) * step for i in range(columns)),
                             (max(1.0, float(v) * box.height() / 2) for v in levels))])

    def _paint_spectrum(self, p: QPainter, box: QRectF, before, after) -> None:
        low, high = SPECTRUM_LOW, 0.0
        b, a = bands(before), bands(after)
        n = len(b)
        width = box.width() / n
        grey = QColor(theme.MUTED)
        grey.setAlpha(90)
        for i in range(n):  # before: soft bars
            h = (b[i] - low) / (high - low) * box.height()
            p.fillRect(QRectF(box.left() + i * width + 1.5, box.bottom() - h, width - 3, h), grey)
        path = QPainterPath()  # after: a green line over them
        for i in range(n):
            y = box.bottom() - (a[i] - low) / (high - low) * box.height()
            point = QPointF(box.left() + (i + 0.5) * width, y)
            path.moveTo(point) if i == 0 else path.lineTo(point)
        p.setPen(QPen(QColor(theme.ACCENT), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setPen(QColor(theme.MUTED))
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() - 1.5))
        p.setFont(small)
        for label, frac in (("100 Hz", 0.093), ("1 kHz", 0.47), ("10 kHz", 0.85)):
            p.drawText(QRectF(box.left() + frac * box.width() - 30, box.bottom() - 16, 60, 16),
                       Qt.AlignmentFlag.AlignCenter, tr(label))

    def _paint_curve(self, p: QPainter, box: QRectF, flt: Filter, levels) -> None:
        area = box

        def at(level_in: float, level_out: float) -> QPointF:
            fx = (level_in - DB_LOW) / -DB_LOW
            fy = (min(0.0, max(DB_LOW, level_out)) - DB_LOW) / -DB_LOW
            return QPointF(area.left() + fx * area.width(), area.bottom() - fy * area.height())

        p.setPen(QPen(QColor(theme.MUTED), 1.2, Qt.PenStyle.DashLine))
        p.drawLine(at(DB_LOW, DB_LOW), at(0, 0))  # as it comes in
        settings = settings_for(flt.kind, flt.settings)
        path = QPainterPath()
        steps = 120
        for i in range(steps + 1):
            level = DB_LOW + (-DB_LOW) * i / steps
            point = at(level, curve_out(flt.kind, settings, level))
            path.moveTo(point) if i == 0 else path.lineTo(point)
        # off: the sound goes through untouched, so its curve is only shown faded (what it would do once on)
        p.setPen(QPen(QColor(theme.ACCENT if flt.enabled else theme.MUTED), 2.6,
                      Qt.PenStyle.SolidLine if flt.enabled else Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        threshold = settings.get("threshold_db", settings.get("open_db"))
        if threshold is not None:
            x = at(float(threshold), 0).x()
            p.setPen(QPen(QColor(theme.WARN), 1.2, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            tag = QFont(self.font())
            tag.setWeight(QFont.Weight.Bold)
            p.setFont(tag)
            p.setPen(QColor(theme.WARN))
            text = f"{float(threshold):g} dB".replace("-", "−")  # −18.5 stays −18.5, not rounded to −18
            room = QFontMetrics(tag).horizontalAdvance(text) + 6
            left = x + 6 if x + 6 + room <= area.right() else x - 6 - room  # near 0 dB: on the line's left
            p.drawText(QRectF(left, area.top() + 4, room, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       text)
        # The sound as it reaches this filter: one lower in the list hears what the ones above it made
        into = getattr(self.preview, "level_into", None)
        level_in = into(flt.id) if into is not None and flt.enabled else levels[0]
        if level_in > DB_LOW:  # the sound now: how loud it comes in, and where this filter's curve takes it
            level_in = min(0.0, level_in)
            # off, the filter lets the sound through as it is: the dot rides the straight line
            dot = at(level_in, curve_out(flt.kind, settings, level_in) if flt.enabled else level_in)
            glow = QColor(theme.ACCENT)
            glow.setAlpha(70)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(dot, 11, 11)
            p.setBrush(QColor(theme.TEXT_BRIGHT))
            p.drawEllipse(dot, 5, 5)

    def _paint_meters(self, _event) -> None:
        """(mockup 42) Two standing meters, Before and After, their names under them; a thin mark holds the
        peak and falls back gently."""
        from PySide6.QtGui import QLinearGradient

        _before, _after, levels = self.preview.snapshot()
        p = QPainter(self.meters)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.meters.rect())
        font = QFont(self.font())
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        label_h = 22
        for row, name in enumerate(("Before", "After")):
            level = levels[row]
            self._held[row] = max(level, self._held[row] - 1.5)
            column = QRectF(box.left() + row * box.width() / 2, box.top(), box.width() / 2, box.height())
            track = QRectF(column.center().x() - 6, column.top() + 2, 12, column.height() - label_h - 8)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.CHROME))
            p.drawRoundedRect(track, 6, 6)
            frac = max(0.0, min(1.0, (level - DB_LOW) / -DB_LOW))
            if frac > 0:
                grad = QLinearGradient(track.bottomLeft(), track.topLeft())
                grad.setColorAt(0.0, QColor(theme.ACCENT))
                grad.setColorAt(0.7, QColor(theme.ACCENT))
                grad.setColorAt(1.0, QColor(theme.WARN))
                p.setBrush(grad)
                h = track.height() * frac
                p.drawRoundedRect(QRectF(track.left(), track.bottom() - h, track.width(), h), 6, 6)
            held = max(0.0, min(1.0, (self._held[row] - DB_LOW) / -DB_LOW))
            if held > 0:
                p.setBrush(QColor(theme.TEXT_BRIGHT))
                p.drawRect(QRectF(track.left() - 1, track.bottom() - track.height() * held - 1, track.width() + 2, 2))
            p.setPen(QColor(theme.TEXT_BRIGHT))
            p.drawText(QRectF(column.left() - 4, column.bottom() - label_h, column.width() + 8, label_h),
                       Qt.AlignmentFlag.AlignCenter, tt(name))
        p.end()


class CanvasSwitch(QWidget):
    """Horizontal | Vertical over the filter list, when each canvas has its own filters."""

    def __init__(self, canvases: list[str], picked: Callable[[str], None], parent: QWidget | None = None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.buttons: dict[str, QPushButton] = {}
        for n, canvas in enumerate(canvases):
            button = QPushButton(canvas.capitalize())
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            first, last = n == 0, n == len(canvases) - 1
            corners = (("border-top-left-radius: 15px; border-bottom-left-radius: 15px;" if first else "")
                       + ("border-top-right-radius: 15px; border-bottom-right-radius: 15px;" if last else ""))
            button.setStyleSheet(
                f"QPushButton {{ background: {theme.RAISED}; color: {theme.TEXT}; border: none; {corners}"
                f" min-height: 30px; padding: 0 14px; }}"
                f"QPushButton:hover {{ background: {theme.RAISED_HOVER}; }}"
                + theme.pick_checked("QPushButton"))  # the brand's silver pick (user 2026-12-10)
            button.clicked.connect(lambda _=False, c=canvas: (self.pick(c), picked(c)))
            lay.addWidget(button, 1)
            self.buttons[canvas] = button
        if canvases:
            self.pick(canvases[0])

    def pick(self, canvas: str | None) -> None:
        for name, button in self.buttons.items():
            button.setChecked(name == canvas)


PREVIEW_TALL = 200
NUMBER_BOX = 76  # (Petal 414) every settings row's number box, so the sliders end on one line
UNIT_SLOT = 22  # its unit's place outside the box (°, %, px), kept empty when there's none
LEFT = 266  # the list's width (Petal 2026-12-23: Quick Looks' names whole, three across)
COLUMN = LEFT + 32  # (0.8 flat) the left column: Quick Looks' LEFT plus 16 px each side
_WHAT = {"camera": "Camera", "display_capture": "Screen", "window_capture": "Window", "game_capture": "Game",
         "image": "Picture", "media": "Video", "browser": "Page", "text": "Text", "color": "Color", "chat": "Chat",
         "scene": "Sprig", "android_screen": "Phone"}


def _what(source: SourceConfig, media: str) -> str:
    """What the list's filters are on, for "On This Camera" (Petal): its kind's plain name, Sound for sounds."""
    if media == "audio":
        return "Sound"
    return _WHAT.get(source.kind, "Sprig")


def _tile_pixmap(kind: str, size: int):
    from PySide6.QtGui import QPixmap

    pix = QPixmap(size * 2, size * 2)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint_filter_tile(p, QRectF(0, 0, size, size), kind)
    p.end()
    return pix


class FiltersDialog(CardWindow):
    """Edits `source.filters` in place and calls on_change(save=False) after every edit, so the
    preview updates live. Closing calls on_change(save=True).

    The Before and after design (user 2026-11-21): the filters with their icons and switches on the left, the
    source live with its filters off and on (drag the split) above the picked filter's settings on the right.
    grab(source_id, callback, raw, limit) is Engine.grab_source; without it (sound filters, tests) there's no
    picture. Sound filters get a SoundView instead: hear(source_id, filters) makes the audio/preview.py Preview
    that runs the window's draft filters on the sound as it comes in."""

    MARGINS = (4, 4, 4, 4)  # (0.8 flat, Petal 409) no drawn shadow round a flat pop-up, so no room kept for one

    def paintEvent(self, event) -> None:  # noqa: N802
        pass  # its 1 px edge only

    def __init__(self, source: SourceConfig, on_change: Callable[..., None], parent: QWidget | None = None,
                 media: str | None = None, sounds: list[tuple[str, str]] | None = None, collection=None,
                 grab: Callable | None = None, hear: Callable | None = None):
        self.media = media or media_of(source)  # a browser page has both: the Sound card asks for "audio"
        picture = grab is not None and self.media == "video"
        sound = self.media == "audio"
        live_sound = sound and hear is not None
        super().__init__(tr("Filters for “{name}”", name=source.name), parent,
                         (980, 720) if picture else (920, 760) if live_sound else (820, 540))  # (mockup 42) every setting shows
        # (0.8 flat) the pop-ups' flat card: its 1 px edge, no drawn shadow
        self.card.setStyleSheet(f"#windowCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG};"
                                " border-radius: 18px; }")
        # Preview first (user 2026-11-21): with a picture, the window edits a copy. Changes show only in the
        # After side until Save puts them on the source (and the stream); Cancel or × drops them. Sound filters
        # Sound filters too (user 2026-11-21): you hear the draft in the window (Listen After), not on the stream.
        self.real = source
        self.preview_first = picture or sound
        self.source = source.model_copy(deep=True) if self.preview_first else source
        self.applied = False
        self.sounds = [(sid, name) for sid, name in (sounds or []) if sid != source.id]
        # A placed sprig has a placement on each canvas: its filters follow there, unless it keeps its own.
        self.collection = collection if collection is not None and collection.filter_twins(source) else None
        # A source placed on both canvases (one page, capture or video: it runs once) may have each canvas's
        # own picture filters ("Same on both canvases" off). self.canvas is the canvas the list edits.
        showing = (collection.canvases_showing(source) if collection is not None and self.collection is None
                   and self.media == "video" and collection.part_of(source) is None else [])
        self.canvas_col = collection if len(showing) > 1 else None
        self.canvases = showing if self.canvas_col is not None else []
        self.main_canvas = collection.main_canvas() if self.canvas_col is not None else None
        self.canvas = self.main_canvas
        self._on_change = on_change

        def changed(save: bool = False) -> None:
            if self.preview_first:
                self.apply_button.setEnabled(True)  # something to apply
            else:
                if self.collection is not None:
                    self.collection.share_filters(source)
                on_change(save=save)
            if self.preview is not None:
                self.preview.ask()  # show the change now, not on the next tick
            if self.hearing is not None:
                self.hearing.set_filters(self._draft())  # heard (and drawn) from the next block

        self.preview: BeforeAfter | None = None
        self.hearing = None  # audio/preview.py's Preview, for sound filters
        self.sound_view: SoundView | None = None
        self.on_change = changed
        self.form: FilterForm | None = None
        from sprigcast.app import icons
        from sprigcast.app.audio_page import _pick_style

        # Header: what this is, whose filters, and a close button (a frameless window has no title bar ×).
        # (V1 mockup 15) the heavy title, whose filters, the green Add tile, and the red × far right
        heading = QLabel(tt("Filters"))
        font = heading.font()
        font.setPixelSize(22)
        font.setWeight(font.Weight.Black)
        heading.setFont(font)
        heading.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        whose = QLabel(source.name)
        whose.setStyleSheet(f"color: {theme.LABEL}; font-size: 17px; font-weight: 600; background: transparent;")
        close = QPushButton()
        close.setToolTip(tr("Close"))
        close.setAccessibleName(tr("Close"))
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        theme.make_cross(close, 30, red=True)
        close.clicked.connect(self.reject)
        header = QHBoxLayout()
        header.setSpacing(12)
        header.addWidget(heading)
        if self.media == "audio":  # (V1 mockup 42) the sound's own icon before its name, as on its strip
            from sprigcast.app.sound_strips import _kind_icon

            mark = QLabel()
            mark.setPixmap(icons.icon(_kind_icon(source.kind), theme.ACCENT, 18).pixmap(18, 18))
            mark.setStyleSheet("background: transparent;")
            header.addWidget(mark)
            header.addSpacing(-6)
        else:  # (Petal's Build pop-ups, user OK 2026-12-22) the leaf's own kind tile before the title
            from sprigcast.app.build_stage import kind_icon

            mark = QLabel()
            mark.setPixmap(kind_icon(source.kind, 26).pixmap(26, 26))
            mark.setStyleSheet("background: transparent;")
            header.insertWidget(0, mark)
        header.addWidget(whose)

        self.list = QListWidget()
        self.list.setFixedWidth(COLUMN)
        self.list.setItemDelegate(FilterRow(self.list))
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setStyleSheet("QListWidget { background: transparent; border: none; outline: none; padding: 0px; }"
                                "QListWidget::item { margin: 0px; padding: 0px; border: none; }")
        self.list.setSpacing(0)
        self.list.setViewportMargins(0, 0, 0, 0)
        if self.media == "audio":  # sound filters run top to bottom; effects run in a fixed order on the GPU
            self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
            self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
            self.list.model().rowsMoved.connect(self._dragged)
        self.list.currentRowChanged.connect(self._show_selected)
        self.list.itemChanged.connect(self._toggled)
        from PySide6.QtGui import QKeySequence, QShortcut

        rename = QShortcut(QKeySequence(Qt.Key.Key_F2), self)  # F2 renames the picked filter, as in the library
        rename.setContext(Qt.ShortcutContext.WindowShortcut)
        rename.activated.connect(self.rename_selected)
        for keys, slot in (("Ctrl+C", self.copy_selected), ("Ctrl+Shift+C", self.copy_all),
                           ("Ctrl+V", self.paste)):
            key = QShortcut(QKeySequence(keys), self)  # a text box being typed in keeps its own Ctrl+C and V
            key.setContext(Qt.ShortcutContext.WindowShortcut)
            key.activated.connect(slot)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._list_menu)
        self._picker: AddPicker | None = None  # made on first use: one less pop-up to build as the window opens
        self.add_button = add = QPushButton()  # (mockup 15) the green Add tile after the title
        add.setIcon(icons.press_tile_icon("add", theme.TOOL_TILES["add"], 26))
        add.setIconSize(QSize(26, 26))
        add.setFixedSize(30, 30)
        add.setStyleSheet(theme.BARE_ICON_STYLE)
        add.setToolTip(tt("Add filter"))
        add.setAccessibleName(tt("Add filter"))
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self._open_picker)
        header.addStretch(1)
        if self.preview_first:  # (Petal) Cancel is the one way out; the foot says nothing changes until Save
            close.hide()
        header.addWidget(close)
        self.empty = QLabel(tr("No filters yet"))
        self.empty.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)  # Paste into an empty list too
        self.empty.customContextMenuRequested.connect(
            lambda pos: self._list_menu(self.list.viewport().mapFromGlobal(self.empty.mapToGlobal(pos))))
        from sprigcast.app.live_stage import LabeledSwitch

        self.same = LabeledSwitch(tt("Same on both canvases"))  # a switch, not a tick box (user 2026-12-03)
        self.same.setCursor(Qt.CursorShape.PointingHandCursor)
        self.same.setVisible(self.collection is not None or self.canvas_col is not None)
        if self.canvas_col is not None:
            self.same.setChecked(not any(c in source.canvas_filters for c in self.canvases))
        else:
            self.same.setChecked(self.collection is None or self.collection.shares_filters(source))
        self.same.toggled.connect(self._same_toggled)
        self.canvas_switch = CanvasSwitch(self.canvases, self._pick_canvas)
        self.canvas_switch.setVisible(self.canvas_col is not None and not self.same.isChecked())
        # Each part of the window on a card of its own (user 2026-11-25: "they all blend into one").
        self.list_card = QFrame()
        self.list_card.setObjectName("filterListCard")
        self.list_card.setStyleSheet(FLAT_PART.format(name="filterListCard"))
        left = QVBoxLayout(self.list_card)
        left.setContentsMargins(0, 0, 0, 0)
        self.list_card.setFixedWidth(COLUMN)  # the list's width, whether or not there are filters yet
        left.setSpacing(0)
        # (Petal) "On This Camera 3" with the green Add tile at its end, in the column's title bar
        # (Petal 01-02) as tall as the bar across from it: the picked filter's 44 px bar when there's no picture, the
        # 40 px Before and After bar over one; the two head bands end on one line
        on_this_bar, on_this = flat_bar(top_line=False, height=40 if picture else 44)
        self.on_this = QLabel(tt("On This {what}", what=tt(_what(source, self.media))))
        self.on_this.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX - 1}px;"
                                   " background: transparent;")
        self.count = QLabel()
        self.count.setStyleSheet(f"color: {theme.LABEL}; font-weight: 800; font-size: 13px; background: transparent;")
        on_this.addWidget(self.on_this)
        on_this.addWidget(self.count)
        on_this.addStretch(1)
        on_this.addWidget(add)
        left.addWidget(on_this_bar)
        self.canvas_switch.setContentsMargins(16, 8, 16, 8)  # (in the column's edge, gone with it when hidden)
        left.addWidget(self.canvas_switch)
        left.addWidget(self.list, 1)
        # (Petal, build 18 B4) empty, the list had only the small + in its head: a green + Add under "No filters yet"
        self.empty_add = QPushButton(tt("+ Add"))
        self.empty_add.setStyleSheet(theme.button_style(15, "0px 16px") + theme.SAVE_COLORS
                                     + "QPushButton { min-height: 30px; max-height: 30px; font-weight: 800; }")
        self.empty_add.setFixedHeight(32)
        self.empty_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_add.setAutoDefault(False)
        self.empty_add.clicked.connect(self._open_picker)
        self.empty_box = QWidget()
        self.empty_box.setStyleSheet("background: transparent;")
        inside = QVBoxLayout(self.empty_box)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addStretch(1)
        inside.addWidget(self.empty)
        inside.addSpacing(10)
        inside.addWidget(self.empty_add, 0, Qt.AlignmentFlag.AlignHCenter)
        inside.addStretch(1)
        left.addWidget(self.empty_box, 1)
        # true of this list: sound filters run top to bottom (drag them); picture ones in their own fixed places
        self.hint = QLabel(tr("Top runs first. Drag to reorder.") if self.media == "audio"
                           else tr("Switch one off to see without it."))
        self.hint.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;")
        self.hint.setWordWrap(True)
        tail = QVBoxLayout()
        tail.setContentsMargins(16, 10, 16, 12)
        tail.setSpacing(10)
        tail.addWidget(self.hint)
        tail.addWidget(self.same)
        left.addLayout(tail)
        # Quick Looks (Petal, user OK): set the Tone filter (and Crisp) to a look; picture leaves only
        self.looks = None
        if picture and filter_kind("color_correction") is not None:
            from sprigcast.app.filter_looks import LookGrid

            self.looks_card = QFrame()
            self.looks_card.setObjectName("filterLooksCard")
            self.looks_card.setStyleSheet(FLAT_PART.format(name="filterLooksCard"))
            self.looks_card.setFixedWidth(COLUMN)
            looks_box = QVBoxLayout(self.looks_card)
            looks_box.setContentsMargins(0, 0, 0, 0)
            looks_box.setSpacing(0)
            looks_bar, looks_head = flat_bar()
            looks_title = QLabel(tt("Quick Looks"))
            looks_title.setStyleSheet(self.on_this.styleSheet())
            looks_note = QLabel(tt("Sets Tone"))
            looks_note.setToolTip(tr("A look sets the Tone filter (Crisp sets Crisp too); fine-tune it after"))
            looks_note.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;")
            looks_head.addWidget(looks_title)
            looks_head.addWidget(looks_note)
            looks_head.addStretch(1)
            looks_box.addWidget(looks_bar)
            self.looks = LookGrid(self.use_look)
            grid_pad = QVBoxLayout()
            grid_pad.setContentsMargins(16, 12, 16, 14)
            grid_pad.addWidget(self.looks)
            looks_box.addLayout(grid_pad)

        # The picked filter's name (and a plugin's note), over its settings.
        self.title = QLabel("")
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: {theme.SECTION_TITLE_PX - 1}px; font-weight: 800; background: transparent;")
        # A long note wraps under the name rather than widening the window (Dew row 162).
        self.title.setWordWrap(True)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        # A plugin filter that reports how it's doing ("Downloading 40%"): its note beside the name, kept fresh.
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(500)
        self._status_timer.timeout.connect(self._show_status)
        self.form_area = QScrollArea()
        self.form_area.setWidgetResizable(True)
        self.form_area.setFrameShape(QScrollArea.Shape.NoFrame)
        self.form_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.form_area.setStyleSheet(theme.CLEAR_SCROLL)
        self.reset_button = QPushButton(tt("Put Back"))  # (Petal) was Defaults: the same amber, the same job
        self.reset_button.setIcon(icons.icon("pack:undo", theme.TEXT, 14))
        self.reset_button.setStyleSheet(RESET_SMALL)
        self.reset_button.setToolTip(tr("Put this filter's settings back to their defaults"))
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_button.clicked.connect(self._reset)
        self.remove_button = QPushButton(tt("Remove"))
        # (user 2026-12-02: Remove buttons are red, the same red pill as the rest of the app)
        self.remove_button.setStyleSheet(REMOVE_SMALL)
        self.remove_button.setToolTip(tr("Remove this filter"))
        self.remove_button.setAccessibleName(tr("Remove the selected filter"))
        self.remove_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_button.clicked.connect(self._remove)
        # (user 2026-12-03: named for the Mood filter that loads it)
        self.save_look_button = QPushButton(tt("Save as mood…"))
        self.save_look_button.setStyleSheet(SMALL_BUTTON)
        self.save_look_button.setToolTip(tr("Save these colors as a mood (a .cube LUT): the Mood filter, or any app that opens LUTs, can use it"))
        self.save_look_button.clicked.connect(self._save_look)
        self.save_look_button.hide()
        self.settings_box = card = QWidget()  # the right side: picture, name, settings, buttons
        card.setObjectName("filterSettings")
        card.setStyleSheet(NUMBER_STYLE + _pick_style("filterPick"))
        right = QVBoxLayout(card)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        if picture:
            self.preview = BeforeAfter(source.id, grab,
                                       draft=lambda: [f.model_copy(deep=True) for f in self._drawn_filters()])
            # (Petal) the picture on a card of its own, saying what to do with it
            self.preview_card = QFrame()
            self.preview_card.setObjectName("filterPreviewCard")
            self.preview_card.setStyleSheet(FLAT_PART.format(name="filterPreviewCard"))
            seen = QVBoxLayout(self.preview_card)
            seen.setContentsMargins(0, 0, 0, 0)
            seen.setSpacing(0)
            seen_bar, seen_head = flat_bar(top_line=False)
            seen_title = QLabel(tt("Before and After"))
            seen_title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX - 1}px;"
                                     " background: transparent;")
            seen_note = QLabel(tt("Drag the Line"))
            seen_note.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;")
            seen_head.addWidget(seen_title)
            seen_head.addWidget(seen_note)
            seen_head.addStretch(1)
            seen.addWidget(seen_bar)
            picture_pad = QVBoxLayout()
            picture_pad.setContentsMargins(16, 12, 16, 12)
            picture_pad.addWidget(self.preview, 1)
            seen.addLayout(picture_pad)
            self.preview.setFixedHeight(PREVIEW_TALL)  # a little shorter in its card, so Tone's settings keep their room
            self.preview_card.setFixedHeight(40 + 12 + PREVIEW_TALL + 12)  # never squeezed: the picture whole
            right.addWidget(self.preview_card)
        if live_sound:
            try:
                self.hearing = hear(source.id, self._draft())
                self.hearing.start()
            except Exception:  # noqa: BLE001 - the window still edits; there's just nothing to hear
                import logging

                logging.getLogger(__name__).exception("filters: can't hear %s", source.id)
                self.hearing = None
        if self.hearing is not None:
            self.sound_view = SoundView(self.hearing, self._current)
            right.addWidget(self.sound_view)
        self.form_card = QFrame()
        self.form_card.setObjectName("filterFormCard")
        self.form_card.setStyleSheet(FLAT_PART.format(name="filterFormCard"))
        form_box = QVBoxLayout(self.form_card)
        form_box.setContentsMargins(0, 0, 0, 0)
        form_box.setSpacing(0)
        # the picked filter's bar: a line over it only under the picture (sound's view draws its own)
        title_bar, title_row = flat_bar(top_line=picture, height=44)
        title_row.setContentsMargins(16, 6, 16, 6)
        self.title_mark = QLabel()  # (Petal) the picked filter's tile before its name
        self.title_mark.setStyleSheet("background: transparent;")
        self.title_mark.setFixedSize(26, 26)
        title_row.addWidget(self.title_mark)
        title_row.addWidget(self.title, 1)
        title_row.addWidget(self.save_look_button)
        title_row.addWidget(self.reset_button)
        title_row.addWidget(self.remove_button)
        form_box.addWidget(title_bar)
        form_pad = QVBoxLayout()
        form_pad.setContentsMargins(16, 10, 8, 10)
        form_pad.addWidget(self.form_area, 1)
        form_box.addLayout(form_pad, 1)
        right.addWidget(self.form_card, 1)

        body = QHBoxLayout()
        body.setSpacing(0)
        # (0.8 flat) the left column on one hairline down its right side
        left_column = QFrame()
        left_column.setObjectName("filtersLeft")
        left_column.setStyleSheet(f"#filtersLeft {{ background: transparent; border: none; border-radius: 0px;"
                                  f" border-right: 1px solid {theme.PANE_LINE}; }}")
        left_column.setFixedWidth(COLUMN + 1)
        column = QVBoxLayout(left_column)
        column.setContentsMargins(0, 0, 1, 0)
        column.setSpacing(0)
        column.addWidget(self.list_card, 1)
        if self.looks is not None:
            column.addWidget(self.looks_card, 0)
        body.addWidget(left_column, 0)
        body.addWidget(card, 1)
        head = QWidget()  # (0.8 flat) the head bar over one hairline
        head.setObjectName("filtersHead")
        head.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        head.setStyleSheet(f"#filtersHead {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}")
        header.setContentsMargins(16, 12, 16, 12)
        head.setLayout(header)
        root = QVBoxLayout(self.card)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)
        root.addWidget(head)
        root.addLayout(body, 1)
        self.apply_button = QPushButton(tt("Save"))
        self.apply_button.setStyleSheet(theme.PRIMARY_STYLE + theme.SAVE_COLORS)
        self.apply_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self.apply)
        if self.preview_first:
            cancel = QPushButton(tt("Cancel"))
            cancel.setStyleSheet(RAISED_PILL + theme.CANCEL_COLORS)
            cancel.setCursor(Qt.CursorShape.PointingHandCursor)
            cancel.clicked.connect(self.reject)
            foot = QWidget()  # (0.8 flat) the foot bar under one hairline
            foot.setObjectName("filtersFoot")
            foot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            foot.setStyleSheet(f"#filtersFoot {{ background: transparent; border: none; border-top: 1px solid {theme.PANE_LINE}; }}")
            footer = QHBoxLayout(foot)
            footer.setContentsMargins(16, 10, 16, 10)
            promise = QLabel(tr("Nothing changes on stream until you press Save."))
            promise.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; font-size: 12px; background: transparent;")
            footer.addWidget(promise)
            footer.addStretch(1)
            footer.addWidget(cancel)
            footer.addWidget(self.apply_button)
            root.addWidget(foot)
        self._refresh(0)
        self.list.setFocus()  # (not the Add tile, which drew its focus ring as the window opened)

    def use_look(self, look) -> None:
        """A Quick Look: Tone (made if there's none, switched on) set to the look over its defaults; Crisp's sharpness
        too for Crisp. Nothing else changes, and nothing goes on stream until Save."""
        from sprigcast.app.filter_looks import CRISP, TONE, tone_for

        filters = self._editing()
        tone = next((f for f in filters if f.kind == TONE), None)
        if tone is None:
            tone = self.add(TONE)
        tone.settings = {**_unshown(tone), **tone_for(look)}
        tone.enabled = True
        if look.sharpness is not None:
            crisp = next((f for f in filters if f.kind == CRISP), None) or self.add(CRISP)
            crisp.settings = {**crisp.settings, "sharpness": look.sharpness}
            crisp.enabled = True
        self._refresh(self._shown().index(tone))
        self.on_change(save=False)

    def _draft(self) -> list[Filter]:
        return [f.model_copy(deep=True) for f in self.source.filters]

    def _editing(self) -> list[Filter]:
        """The list this window edits: the source's own, or the picked canvas's own list."""
        if self.canvas is not None and self.canvas != self.main_canvas and self.canvas in self.source.canvas_filters:
            return self.source.canvas_filters[self.canvas]
        return self.source.filters

    def _drawn_filters(self) -> list[Filter]:
        """What the picked canvas draws the source with (its own list and the shared ones)."""
        if self.canvas_col is None:
            return self.source.filters
        return self.canvas_col.filters_for(self.source, self.canvas)

    def _own_canvas(self) -> bool:
        return self._editing() is not self.source.filters

    def _pick_canvas(self, canvas_id: str) -> None:
        self.canvas = canvas_id
        self._refresh(0)
        if self.preview is not None:
            self.preview.ask()

    def apply(self) -> None:
        """Put the previewed filters on the source (and so on the stream), save, and close."""
        self.real.filters = [f.model_copy(deep=True) for f in self.source.filters]
        self.real.canvas_filters = {c: [f.model_copy(deep=True) for f in fl]
                                    for c, fl in self.source.canvas_filters.items()}
        if self.collection is not None:
            self.collection.share_filters(self.real)
        self.applied = True
        self.accept()

    # List ---------------------------------------------------------------------

    def _shown(self) -> list[Filter]:
        """This window's filters: sound filters in Sound filters, effects in Effects (a page has both)."""
        own = media_of(self.source)

        def media(flt: Filter) -> str:
            info = filter_kind(flt.kind)
            return info.media if info is not None else own  # from a plugin that isn't loaded

        return [f for f in self._editing() if media(f) == self.media]

    def _refresh(self, select: int | None = None) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        shown = self._shown()
        for flt in shown:
            item = QListWidgetItem(shown_name(flt.kind, flt.name))
            item.setData(Qt.ItemDataRole.UserRole, flt.id)
            item.setData(Qt.ItemDataRole.UserRole + 1, flt.kind)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if flt.enabled else Qt.CheckState.Unchecked)
            # (Dew C11, Petal) a picture effect can't be dragged: its tip says why, as the engine runs them (core/filters.py)
            item.setToolTip(tr("Drag to reorder") if self.media == "audio"
                            else tr("Effects run in a set order, whatever their place here."))
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.empty_box.setVisible(not shown)
        self.empty.setVisible(not shown)
        self.list.setVisible(bool(shown))
        self.count.setText(str(len(shown)) if shown else "")
        self.hint.setVisible(len(shown) > 1 or (bool(shown) and self.media != "audio"))
        if self.looks is not None:
            self.looks.mark(self._editing())
        if shown:
            self.list.setCurrentRow(max(0, min(select or 0, len(shown) - 1)))
        self._show_selected(self.list.currentRow())

    @property
    def picker(self) -> AddPicker:
        if self._picker is None:
            self._picker = AddPicker(self)
            self._picker.picked.connect(self.add)
        return self._picker

    def _fill_add_menu(self) -> None:
        """The Add filter picker's tiles: this window's kind of filter, plugins too."""
        kinds = filter_kinds(self.media)
        if self._own_canvas():  # a canvas's own list: not the ones that change the source itself
            kinds = [k for k in kinds if not canvas_shared(k.kind)]
        self.picker.fill(kinds, {f.kind for f in self._editing()}, self.media)

    def _open_picker(self) -> None:
        self._fill_add_menu()
        self.picker.open_below(self.add_button)

    def add(self, kind: str) -> Filter:
        info = filter_kind(kind)
        names = {f.name for f in self._editing()}
        name, n = info.label, 2
        while name in names:
            name, n = f"{info.label} {n}", n + 1
        flt = Filter(id=new_filter_id(), kind=kind, name=name, settings=dict(info.defaults))
        filters = self._editing()
        at = len(filters)
        if kind != "limiter":  # a Limiter stays last, the one that catches every peak (PC 2026-11-26)
            while at and filters[at - 1].kind == "limiter":
                at -= 1
        filters.insert(at, flt)
        self._refresh(self._shown().index(flt))
        self.on_change(save=False)
        return flt

    def rename_selected(self) -> bool:
        """F2 or a double-click: name the picked filter (the window's own copy; Save keeps it)."""
        from sprigcast.app import card as popups

        flt = self._current()
        if flt is None:
            return False
        text, ok = popups.ask_text(self, tr("Rename filter"), tr("Filter name"), shown_name(flt.kind, flt.name), "Rename")
        text = text.strip()
        if not ok or not text or text == shown_name(flt.kind, flt.name):
            return False
        flt.name = text
        self._refresh(self.list.currentRow())
        self.on_change(save=False)
        return True

    def copy_selected(self) -> None:
        flt = self._current()
        if flt is not None:
            copy_filters([flt])

    def copy_all(self) -> None:
        if self._shown():
            copy_filters(self._shown())

    def paste(self) -> int:
        """The copied filters into this window's list (Save still puts them on the stream)."""
        pasted = paste_filters(self._editing(), {self.media}, self._own_canvas())
        if pasted:
            self._refresh(len(self._shown()) - 1)
            self.on_change(save=False)
        return pasted

    def _list_menu(self, pos) -> None:
        menu = self.list_menu(pos)
        if menu.actions():
            theme.ui_burst()
            menu.exec(self.list.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def list_menu(self, pos):
        """The filter list's right-click menu: Copy (the filter under the pointer), Copy all, Paste."""
        from PySide6.QtGui import QKeySequence

        menu = V1Menu("", self)

        def entry(text: str, keys: str, slot) -> None:
            action = menu.addAction(tt(text))
            action.setShortcut(QKeySequence(keys))
            action.setShortcutVisibleInContextMenu(True)
            action.triggered.connect(lambda _=False: slot())

        on = self.list.itemAt(pos)
        if on is not None:
            self.list.setCurrentItem(on)
            entry("Copy", "Ctrl+C", self.copy_selected)
        if self._shown():
            entry("Copy all", "Ctrl+Shift+C", self.copy_all)
        count = len(pasteable({self.media}, self._own_canvas()))
        if count:
            entry("Paste" if count == 1 else f"Paste {count} filters", "Ctrl+V", self.paste)
        return menu

    def _current(self) -> Filter | None:
        row, shown = self.list.currentRow(), self._shown()
        return shown[row] if 0 <= row < len(shown) else None

    def _remove(self) -> None:
        row, flt = self.list.currentRow(), self._current()
        if flt is None:
            return
        self._editing().remove(flt)
        self._refresh(row)
        self.on_change(save=False)

    def _move(self, delta: int) -> None:
        """Swap with the next filter shown here (the other kind, hidden, keeps its place)."""
        row, shown = self.list.currentRow(), self._shown()
        new = row + delta
        if self._current() is None or not 0 <= new < len(shown):
            return
        filters = self._editing()
        a, b = filters.index(shown[row]), filters.index(shown[new])
        filters[a], filters[b] = filters[b], filters[a]
        self._refresh(new)
        self.on_change(save=False)

    def _set_title(self, text: str) -> None:
        """The picked filter's name (and a plugin's note), over its settings."""
        self.title.setText(tr(text))

    def _dragged(self, *_args) -> None:
        """A filter was dragged to a new place: the list's order is the new order (the other kind keeps its
        places among them)."""
        by_id = {f.id: f for f in self._shown()}
        order = [by_id[i] for i in (self.list.item(r).data(Qt.ItemDataRole.UserRole)
                                    for r in range(self.list.count())) if i in by_id]
        filters = self._editing()
        slots = [n for n, f in enumerate(filters) if f.id in by_id]
        if len(order) != len(slots) or [filters[n] for n in slots] == order:
            return
        for slot, flt in zip(slots, order, strict=True):
            filters[slot] = flt
        self.on_change(save=False)

    def _same_toggled(self, on: bool) -> None:
        if self.canvas_col is not None:
            for canvas in self.canvases:
                if canvas != self.main_canvas:
                    self.canvas_col.set_canvas_filters(self.source, canvas, not on)
            self.canvas_switch.setVisible(not on)
            self.canvas_switch.pick(self.main_canvas)
            self.canvas = self.main_canvas
            self._refresh(0)
            self.on_change(save=False)
            return
        if self.collection is not None:
            self.collection.set_shares_filters(self.real, on)
            if self.preview_first:
                self._on_change(save=False)  # a choice about the source, not a filter change: no Save needed
            else:
                self.on_change(save=False)

    def _toggled(self, item: QListWidgetItem) -> None:
        row, shown = self.list.row(item), self._shown()
        if 0 <= row < len(shown):
            switch(shown[row], item.checkState() == Qt.CheckState.Checked)
            self.on_change(save=False)

    # Settings -----------------------------------------------------------------

    def _show_selected(self, row: int) -> None:
        flt = self._current()
        self.reset_button.setVisible(flt is not None)
        self.remove_button.setVisible(flt is not None)
        # The before and after picture (or the sound view) only once there's a filter to show it for.
        for view in (self.preview, self.sound_view):
            if view is not None:
                view.setVisible(flt is not None)
        self.title_mark.setVisible(flt is not None)
        if flt is None:
            self.save_look_button.hide()
            self._set_title("")
            if self._shown():
                empty = QLabel("")
            else:
                from sprigcast.app.empty import EmptyState

                empty = EmptyState(tr("Add a filter to start"))
            self.form_area.setWidget(empty)
            self.form = None
            return
        info = filter_kind(flt.kind)
        self.title_mark.setPixmap(_tile_pixmap(flt.kind, 26))
        self.save_look_button.setVisible(flt.kind == "color_correction")
        self._set_title(info.label if info else flt.kind)
        self._show_status()
        if info is None:
            self.form_area.setWidget(QLabel(tr("The {kind} filter comes from a plugin that isn't loaded.", kind=repr(flt.kind))))
            self.form = None
            return
        fields = fields_for(flt.kind, flt.settings)
        self.form = FilterForm(fields, settings_for(flt.kind, flt.settings), sounds=self.sounds)
        self._form_keys = [f.key for f in fields]
        self.form.changed.connect(self._edited)
        self.form.acted.connect(self._acted)
        self.form_area.setWidget(self.form)

    def _show_status(self) -> None:
        flt = self._current()
        info = filter_kind(flt.kind) if flt is not None else None
        if info is None or (info.status is None and info.watch is None):
            self._status_timer.stop()
            return
        try:
            if info.watch is not None:
                note, changed = info.watch(flt)
                if changed and any(flt.settings.get(k) != v for k, v in changed.items()):
                    flt.settings = {**flt.settings, **changed}  # turned in the plugin's own window
                    self.on_change(save=False)
            else:
                note = info.status(self.source.id)
        except Exception:  # a plugin's note: never break the window for it
            log.exception("filters window: a filter's note failed")
            note = ""
        self._set_title(f"{info.label}  ·  {note}" if note else info.label)
        if not self._status_timer.isActive():
            self._status_timer.start()

    def _edited(self) -> None:
        flt = self._current()
        if flt is not None and self.form is not None:
            flt.settings = {**_unshown(flt), **self.form.values()}
            self.on_change(save=False)
            if self.looks is not None:
                self.looks.mark(self._editing())
            info = filter_kind(flt.kind)
            if info is not None and info.more is not None and \
                    [f.key for f in fields_for(flt.kind, flt.settings)] != self._form_keys:
                # Another shader file or look was picked: its own settings take the old one's place. After this
                # signal is done with, as the form being edited is the one replaced.
                QTimer.singleShot(0, self, lambda: self._show_selected(self.list.currentRow()))

    def _acted(self, key: str) -> None:
        flt = self._current()
        info = filter_kind(flt.kind) if flt is not None else None
        if info is None or info.act is None:
            return
        try:
            note = info.act(flt, key)
        except Exception:  # noqa: BLE001
            log.exception("filters window: a filter's button failed")
            note = tr("That didn't work")
        if note:
            self._set_title(f"{tr(info.label)}  ·  {tr(note)}")

    def _save_look(self, path: str | None = None) -> Path | None:
        """Bake the selected Color Correction into a .cube file (in Documents\\SprigCast\\Looks by default)."""
        flt = self._current()
        if flt is None or flt.kind != "color_correction":
            return None
        if path is None:
            from PySide6.QtWidgets import QFileDialog

            folder = looks_folder()
            folder.mkdir(parents=True, exist_ok=True)
            path, _ = QFileDialog.getSaveFileName(self, tr("Save as mood"), str(folder / f"{self.source.name} mood.cube"),
                                                  tr("LUT (*.cube)"))
            if not path:
                return None
        if not path.lower().endswith(".cube"):
            path += ".cube"
        table = looks.bake_color_correction(settings_for(flt.kind, flt.settings))
        saved = looks.write_cube(path, table, title=Path(path).stem)
        self._set_title(f"{filter_kind(flt.kind).label}  ·  saved {saved.name}")
        return saved

    def _reset(self) -> None:
        flt = self._current()
        info = filter_kind(flt.kind) if flt else None
        if info is None or self.form is None:
            return
        usual = {f.key: f.default for f in fields_for(flt.kind, flt.settings)}
        if info.more is not None:  # the look or file stays picked: its settings go back to their own
            usual = {**usual, **{f.key: flt.settings.get(f.key, f.default) for f in info.fields}}
        self.form.set_values(usual)
        flt.settings = {**_unshown(flt), **usual}
        self.on_change(save=False)

    def done(self, result: int) -> None:  # Qt override
        if self.preview is not None:
            self.preview.timer.stop()
            stop = getattr(self.preview.fetch, "stop", None)
            if stop is not None:
                stop()  # let go of the native view a Backdrop's After came from
        if self.sound_view is not None:
            self.sound_view.timer.stop()
        if self.hearing is not None:
            hearing, self.hearing = self.hearing, None
            import threading

            # it lets go of the sound at once; closing the Listen device can take a moment: not on the UI thread
            threading.Thread(target=hearing.stop, name="sprigcast-filter-preview-stop", daemon=True).start()
        if self.preview_first:
            self._on_change(save=True)  # applied filters, or nothing changed (Cancel): either way the garden is saved
        else:
            self.on_change(save=True)
        super().done(result)
