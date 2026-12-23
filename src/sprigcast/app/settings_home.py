"""Settings → My Setup: your setup as a plant in a pot, a leaf for each part of it. A leaf is green once that part
really is ready (read from what's set up now, never from a wizard having been finished); one that isn't is a dashed
outline with Set Up, which opens the page that does it."""

from __future__ import annotations


from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from sprigcast.app import icons, theme
from sprigcast.core.lang import tr, tt

GREEN, STEM = "#5fdd97", "#2a9a5c"  # the plant keeps its own greens in every theme, as the pot its clay
POT, POT_EDGE = "#b0683c", "#7a4a0c"
WIDE, HIGH = 900, 560  # the plant's own drawing size
CARD_W, CARD_H = 300, 72


@dataclass
class Part:
    key: str
    name: str
    icon: str
    opens: str  # the Settings page (and tab) that sets it up
    leaf: tuple[int, int, int]  # where its leaf leaves the stem, and which way it grows (1 right, -1 left)
    card_y: int
    ready: bool = False
    detail: str = ""


def parts() -> list[Part]:
    """From the pot up."""
    return [
        Part("stream", "Going Live", "broadcast", "Going Live/Destinations", (450, 420, 1), 354),
        Part("sound", "Sound", "mixer", "Sound/Devices", (450, 360, -1), 294),
        Part("picture", "Canvas", "monitor", "Canvas/Canvases", (450, 285, 1), 219),
        Part("look", "Look", "palette", "Look/Theme", (450, 220, -1), 154),
        Part("recording", "Recording", "record", "Recording/What to Record", (450, 150, 1), 84),
        Part("connections", "Connections", "plug", "Connections/Apps", (450, 95, -1), 24),
    ]


def _names(names: list[str], most: int = 3) -> str:
    seen = list(dict.fromkeys(names))
    return " · ".join(seen[:most]) + (f" +{len(seen) - most}" if len(seen) > most else "")


def stream_state(collection) -> tuple[bool, str]:
    """Ready: a place that's on can go live as it is (its key and server are there, its canvas is on)."""
    from sprigcast.app.destinations import problem
    from sprigcast.output.keys import probably_has_key
    from sprigcast.output.stream import SERVICES

    places = [o for o in collection.outputs if o.type == "stream" and o.service]
    label = lambda o: tr(SERVICES.get(o.service, SERVICES["custom"]).label)  # noqa: E731
    good = [o for o in places if o.enabled and problem(o, collection, probably_has_key) is None]
    if good:
        return True, _names([label(o) for o in good])
    if not places:
        return False, tr("No Destinations Yet")
    on = [o for o in places if o.enabled]
    if not on:
        return False, tr("Every Destination Is Off")
    return False, f"{label(on[0])}: {tt(problem(on[0], collection, probably_has_key) or '')}"


def sound_state(collection) -> tuple[bool, str]:
    kinds = {source.kind for source in collection.sources}
    found = [tr(name) for kind, name in (("audio_input", "Mic"), ("audio_output", "Desktop"), ("app_audio", "Apps"))
             if kind in kinds]
    return bool(found), " · ".join(found) or tr("No Mic or Desktop Sound Yet")


def picture_state(collection) -> tuple[bool, str]:
    canvas = next((c for c in collection.canvases if c.enabled), None)
    if canvas is None:
        return False, tr("Every Canvas Is Off")
    return True, f"{min(canvas.width, canvas.height)}p · {canvas.fps} fps"


def look_state() -> tuple[bool, str]:
    return True, tr(theme.THEMES.get(theme.chosen_theme(), ""))


def folder_state(folder: Path) -> tuple[bool, str]:
    """Ready: recordings can be written there (a folder not made yet counts once the one above it can take it).
    Read on a worker: a drive that's asleep or unplugged can take a while to answer."""
    import os

    there = folder
    while not there.exists() and there.parent != there:
        there = there.parent
    if not there.is_dir():
        return False, tr("Folder Not Found")
    if not os.access(there, os.W_OK):
        return False, tr("Can't Save There")
    return True, crumb(folder)


def recording_state(collection, folder: tuple[bool, str]) -> tuple[bool, str]:
    """Ready: the folder takes recordings AND a canvas is ticked to record (Dew's settings review 12-23: a green tick
    on Recording while Record could record nothing, the user's Main path for a week)."""
    ready, detail = folder
    if not ready:
        return ready, detail
    settings = getattr(collection, "recording", None)
    if settings is not None and getattr(settings, "sound_only", "off") == "off":
        ticked = [c for c in collection.canvases if c.enabled and c.id in settings.canvases]
        if not ticked:
            return False, tr("No Canvas Ticked")
    return ready, detail


def crumb(folder: Path) -> str:
    """The folder's last two names: "Videos › SprigCast"."""
    names = [p for p in folder.parts if p != folder.anchor]
    return " › ".join(names[-2:]) if names else str(folder)


def connections_state(server) -> tuple[bool, str]:
    """Ready: an app is connected now, or a device is paired."""
    from sprigcast.app.connections_page import connected_apps

    names = [name for name, _how in connected_apps(server)]
    pairing = getattr(server, "pairing", None)
    names += [device.name for device in (pairing.devices if pairing is not None else [])]
    return bool(names), _names([tr(n) for n in names], 2) or tr("No Apps Yet")


class PartCard(QFrame):
    """One part of the setup: its tile, its name and what it is now, a tick or Set Up. A click opens its page."""

    opened = Signal(str)

    def __init__(self, part: Part, parent: QWidget | None = None):
        super().__init__(parent)
        self.part = part
        left = part.leaf[2] < 0
        self.setObjectName("setupPart")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(12)
        self.tile = QLabel()
        self.tile.setPixmap(icons.tile_icon(part.icon, size=38).pixmap(QSize(38, 38)))
        self.tile.setFixedSize(38, 38)
        words = QVBoxLayout()
        words.setSpacing(0)
        self.name, self.detail = QLabel(tt(part.name)), QLabel()
        self.name.setObjectName("tileName")
        self.detail.setObjectName("tileNote")
        side = Qt.AlignmentFlag.AlignRight if left else Qt.AlignmentFlag.AlignLeft
        for label in (self.name, self.detail):
            label.setAlignment(side | Qt.AlignmentFlag.AlignVCenter)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            words.addWidget(label)
        self.tick = QLabel()
        self.tick.setPixmap(_tick())
        self.tick.setFixedSize(24, 24)
        self.tick.setAccessibleName(tr("Ready"))
        self.button = QPushButton(tt("Set Up"))
        self.button.setAutoDefault(False)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
        self.button.clicked.connect(lambda: self.opened.emit(part.opens))
        end = QHBoxLayout()
        end.addWidget(self.tick)
        end.addWidget(self.button)
        if left:
            row.addLayout(end)
            row.addLayout(words, 1)
            row.addWidget(self.tile)
        else:
            row.addWidget(self.tile)
            row.addLayout(words, 1)
            row.addLayout(end)
        self.show_state()

    def show_state(self) -> None:
        ready, left = self.part.ready, self.part.leaf[2] < 0
        self.full = self.part.detail
        self.tick.setVisible(ready)
        self.button.setVisible(not ready)
        corners = "border-top-right-radius: 8px" if left else "border-top-left-radius: 8px"
        self.setStyleSheet(f"QFrame#setupPart {{ background: {theme.PANEL}; border: 2px solid"
                           f" {GREEN if ready else theme.SECTION_EDGE}; border-radius: 28px; {corners}; }}"
                           f"QFrame#setupPart:focus {{ border-color: {theme.TEXT_BRIGHT}; }}")
        self.setAccessibleName(f"{self.name.text()}: {tr('Ready') if ready else tr('Not set up')}, {self.part.detail}")
        self.setToolTip(self.part.detail)
        self._fit()

    def _fit(self) -> None:
        # (Lichen, 0.7-3 at 1085 wide) the name was cut ("Where You Strea") by Set Up: the name keeps its words
        # whole, and when there's no room Set Up becomes its icon with the words in its tip (small screens: icons)
        words = self.name.fontMetrics().horizontalAdvance(self.name.text()) + 4
        self.name.setMinimumWidth(words)
        full = self.button.fontMetrics().horizontalAdvance(tt("Set Up")) + 40
        tight = self.width() < 32 + 38 + 24 + words + full + 40
        if tight != (self.button.text() == ""):
            self.button.setText("" if tight else tt("Set Up"))
            self.button.setIcon(icons.icon("gear", theme.TEXT_BRIGHT, 16) if tight else QIcon())
            self.button.setToolTip(tt("Set Up") if tight else "")
        self.detail.setText(self.detail.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight,
                                                                 max(40, self.detail.width())))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self, self._fit)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.opened.emit(self.part.opens)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.opened.emit(self.part.opens)
            return
        super().keyPressEvent(event)


def _tick():
    """A dark tick on a green dot."""
    from PySide6.QtGui import QGuiApplication, QPixmap

    screen = QGuiApplication.primaryScreen()
    ratio = max(2.0, screen.devicePixelRatio() if screen is not None else 1.0)
    pix = QPixmap(round(24 * ratio), round(24 * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(GREEN))
    p.drawEllipse(QRectF(1, 1, 22, 22))
    p.setPen(QPen(QColor("#0b130f"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPolyline([QPointF(7.4, 12.4), QPointF(10.7, 15.6), QPointF(16.6, 8.8)])
    p.end()
    return pix


class SetupPage(QWidget):
    """The plant and its six cards. It fits the room it has: a short or narrow window draws all of it smaller."""

    opened = Signal(str)

    def __init__(self, collection, folder: Path, server=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.collection, self.folder, self.server = collection, folder, server
        self.parts = parts()
        self.count = QLabel(self)
        self.count.setObjectName("setupCount")
        self.count.setStyleSheet(f"QLabel#setupCount {{ background: {theme.pick_fill()}; color: {theme.PICK_TEXT};"
                                 " border-radius: 13px; padding: 6px 18px; font-weight: 800; }")
        self.cards: dict[str, PartCard] = {}
        for part in self.parts:
            card = self.cards[part.key] = PartCard(part, self)
            card.opened.connect(self.opened)
        self.setMinimumSize(640, 430)
        self.refresh()

    # What's ready -----------------------------------------------------------------

    def refresh(self) -> None:
        self._put("stream", *stream_state(self.collection))
        self._put("sound", *sound_state(self.collection))
        self._put("picture", *picture_state(self.collection))
        self._put("look", *look_state())
        self._put("connections", *connections_state(self.server))
        self._ask_folder()
        self._say()

    def _put(self, key: str, ready: bool, detail: str) -> None:
        card = self.cards[key]
        card.part.ready, card.part.detail = ready, detail
        card.show_state()

    def _ask_folder(self) -> None:
        from sprigcast.core import workers

        asked = self._asked = workers.run(lambda: folder_state(self.folder), name="recordings-folder")
        self._put("recording", False, tr("Checking…"))
        self.cards["recording"].button.hide()

        def look() -> None:
            if asked is not self._asked:
                return
            if not asked.done():
                QTimer.singleShot(60, self, look)
                return
            try:
                self._put("recording", *recording_state(self.collection, asked.result()))
            except Exception:  # noqa: BLE001 (a drive that can't be read)
                self._put("recording", False, tr("Folder Not Found"))
            self._say()

        look()

    def _say(self) -> None:
        self.count.setText(tr("{ready} of {all} Ready", ready=sum(p.ready for p in self.parts), all=len(self.parts)))
        self.count.adjustSize()
        self.update()

    # Drawing ----------------------------------------------------------------------

    def _scale(self) -> tuple[float, float, float]:
        top = self.count.height() + 6
        k = min((self.height() - top) / HIGH, self.width() / (2 * (92 + CARD_W) + 12), 1.12)
        return k, self.width() / 2 - WIDE / 2 * k, top + max(0.0, (self.height() - top - HIGH * k) / 2)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place()

    def _place(self) -> None:
        self.count.move(0, 0)
        k, x0, y0 = self._scale()
        middle = x0 + WIDE / 2 * k
        away = 90 * k
        width = round(min(CARD_W * max(1.0, k), self.width() / 2 - away - 4))
        for part in self.parts:
            x = middle + away if part.leaf[2] > 0 else middle - away - width
            center = y0 + (part.card_y + CARD_H / 2) * k
            self.cards[part.key].setGeometry(round(x), round(center - CARD_H / 2), width, CARD_H)

    def paintEvent(self, _event) -> None:  # noqa: N802
        k, x0, y0 = self._scale()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(x0, y0)
        p.scale(k, k)
        stem = QPainterPath(QPointF(450, 500))
        stem.cubicTo(446, 420, 458, 330, 450, 250)
        stem.cubicTo(442, 170, 446, 110, 450, 50)
        p.setPen(QPen(QColor(STEM), 10, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(stem)
        for part in self.parts:
            x, y, way = part.leaf
            leaf = QPainterPath(QPointF(x, y))
            leaf.quadTo(x + way * 28, y - 36, x + way * 74, y - 30)
            leaf.quadTo(x + way * 64, y + 10, x, y)
            leaf.closeSubpath()
            pen = QPen(QColor(STEM if part.ready else theme.MUTED), 3)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            if not part.ready:
                pen.setDashPattern([2, 2])
            p.setPen(pen)
            p.setBrush(QColor(GREEN) if part.ready else Qt.BrushStyle.NoBrush)
            p.drawPath(leaf)
        pot = QPainterPath(QPointF(395, 492))
        for x, y in ((505, 492), (491, 550), (409, 550)):
            pot.lineTo(x, y)
        pot.closeSubpath()
        pen = QPen(QColor(POT_EDGE), 3)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(QColor(POT))
        p.drawPath(pot)
        p.end()
