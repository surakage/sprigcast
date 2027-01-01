"""Friendly empty states: a little sloth napping on a vine branch (art/sloth-napping.webp), with a line saying what goes here.

Used wherever a list or panel has nothing in it yet (Inside, the Sound card, Chat, filters, the
inspector), so an empty spot reads as "ready for you" instead of broken.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.open_folder import open_folder
from sprigcast.core.lang import tr, tt

ART_FOLDER = Path(__file__).with_name("art")
_pictures: dict[str, QPixmap] = {}
_images: dict[str, QImage] = {}
_shrunk: dict[tuple, QPixmap] = {}  # (name, width, height, screen scale): every picture of that size shares it


ART_MAX = 640  # kept this wide at most: the largest shows 260 px wide, so 2.5x screens still get every pixel
WARM_ART = ("welcome", "happy")  # what About, Getting started, the Garden check and Stream doctor open with


def _file(name: str) -> Path:
    """sloth-<name>.webp, or a Pip picture by its own name ("pip-hello": 300 px tall, for the tour)."""
    return ART_FOLDER / (f"{name}.webp" if name.startswith("pip-") else f"sloth-{name}.webp")


def _read(name: str) -> QImage:
    image = QImage(str(_file(name)))
    if image.width() > ART_MAX:  # 1.6 MB kept instead of the full picture's 4 MB
        image = image.scaledToWidth(ART_MAX, Qt.TransformationMode.SmoothTransformation)
    return image


def warm_art(names=WARM_ART) -> None:
    """Read the pop-ups' sloth pictures (1024 px) on a worker, a while after start: read when a pop-up first
    showed one, it was most of opening About (64 ms) on the PC while live (2026-11-18). Never raises."""
    for name in names:
        if name not in _images:
            _images[name] = _read(name)


def _image(name: str) -> QImage:
    if name not in _images:
        _images[name] = _read(name)
    return _images[name]


_sizes: dict[str, QSize] = {}
_reading: set[str] = set()


def _art_size(name: str) -> QSize:
    """A picture's size from its file's header alone (no decoding): enough to lay a widget out."""
    if name in _images:
        return _images[name].size()
    if name not in _sizes:
        from PySide6.QtGui import QImageReader

        _sizes[name] = QImageReader(str(_file(name))).size()
    return _sizes[name]


def _read_later(name: str) -> None:
    """Decode a picture on a worker (QImage is safe off the UI thread): a 1024 px PNG took 92 ms of the window's
    first frames on the PC (2026-11-18). Widgets waiting for it look again until it's there."""
    if name in _images or name in _reading:
        return
    _reading.add(name)

    def read():
        try:
            image = _read(name)
        except Exception:  # noqa: BLE001 (drawn without it)
            image = QImage()
        _images.setdefault(name, image)
        _reading.discard(name)

    import threading

    threading.Thread(target=read, name="sprigcast-art", daemon=True).start()


def art(name: str) -> QPixmap:
    """A picture from app/art (loaded once): "napping", "welcome", "live", "ending", "trouble", "happy"...

    Empty if it's missing."""
    if name not in _pictures:
        image = _image(name)
        _pictures[name] = QPixmap.fromImage(image) if not image.isNull() else QPixmap()
    return _pictures[name]


def shrunk_art(name: str, width: int, height: int, ratio: float) -> QPixmap:
    """The picture shrunk once, by area averaging, to width x height device-independent pixels at `ratio`.

    Drawing a 1024 px picture straight into ~100 px skips pixels and leaves light specks in the fur. Kept for the
    run: each new pop-up shrank its own copy again."""
    key = (name, width, height, ratio)
    if key not in _shrunk:
        image = _image(name).scaled(round(width * ratio), round(height * ratio),
                                    Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(ratio)
        _shrunk[key] = pixmap
    return _shrunk[key]


_shrinking: set[tuple] = set()
_shrunk_images: dict[tuple, QImage] = {}


def shrunk_soon(name: str, width: int, height: int, ratio: float) -> QPixmap | None:
    """shrunk_art, with the shrinking done on a worker: None until it's there (the widget looks again). Shrinking
    the "You're live!" sloth on the window's thread stood it still 1,031 ms on an AMD E2-7110 (report 2026-12-13)."""
    key = (name, width, height, ratio)
    if key in _shrunk:
        return _shrunk[key]
    image = _shrunk_images.pop(key, None)
    if image is not None:
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(ratio)
        _shrunk[key] = pixmap
        return pixmap
    if key not in _shrinking:
        _shrinking.add(key)

        def shrink():
            try:
                done = _image(name).scaled(round(width * ratio), round(height * ratio),
                                           Qt.AspectRatioMode.IgnoreAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
            except Exception:  # noqa: BLE001 (drawn without it)
                done = QImage()
            _shrunk_images[key] = done
            _shrinking.discard(key)

        import threading

        threading.Thread(target=shrink, name="sprigcast-art", daemon=True).start()
    return None


def sloth_art() -> QPixmap:
    return art("napping")


class ArtPicture(QWidget):
    """One of the sloth pictures, `width` px wide, drawn smoothly at any screen scale."""

    def __init__(self, name: str, width: int, parent: QWidget | None = None, height: int | None = None):
        super().__init__(parent)
        self.box = (width, height)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.set_art(name)

    def set_art(self, name: str) -> None:
        """Show another picture; fits `width` (and `height`, if given) keeping its shape."""
        self.name = name
        size = _art_size(name)
        ratio = size.height() / size.width() if size.width() > 0 else 0.6
        width, height = self.box
        if height is None:
            self.setFixedSize(width, round(width * ratio))
        else:
            self.setFixedSize(width, height)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        picture = _images.get(self.name)
        if picture is None:  # decoded on a worker; drawn when it's there
            from PySide6.QtCore import QTimer

            _read_later(self.name)
            QTimer.singleShot(40, self.update)
            return
        if picture.isNull():
            return
        size = picture.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        shrunk = self._shrunk(picture, size)
        if shrunk is None:
            return
        p = QPainter(self)
        x, y = (self.width() - size.width()) / 2, (self.height() - size.height()) / 2
        p.drawPixmap(QPointF(x, y), shrunk)
        p.end()

    def _shrunk(self, picture, size) -> QPixmap | None:
        """The picture shrunk to the pixels it covers on this screen (shrunk_soon), None while it's being shrunk:
        then this widget is drawn again shortly."""
        shrunk = shrunk_soon(self.name, size.width(), size.height(), self.devicePixelRatioF())
        if shrunk is None:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(40, self.update)
        return shrunk


class NappingSloth(ArtPicture):
    """A sloth asleep on a leafy vine branch."""

    BASE = QSize(150, 96)

    def __init__(self, scale: float = 1.0, parent: QWidget | None = None):
        super().__init__("napping", round(self.BASE.width() * scale), parent)
        self.setFixedSize(round(self.BASE.width() * scale), round(self.BASE.height() * scale))


class EmptyState(QWidget):
    """The napping sloth, a short line, and an optional button for the first thing to do."""

    def __init__(self, text: str, action: str | None = None, on_action: Callable[[], None] | None = None,
                 scale: float = 1.0, parent: QWidget | None = None, green: bool = False, title: str = ""):
        """green: the button is the green Add pill (Add is green, Petal 2026-12-23), not a link. title: (0.8 flat,
        Petal set 15 "an empty pane") a short bold name over the line ("No Sounds Yet")."""
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 16, 12, 16)
        col.setSpacing(14)
        self.sloth = NappingSloth(scale)
        col.addWidget(self.sloth, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title = QLabel(tt(title) if title else "", self)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent; font-size: 16px;"
                                 " font-weight: 800;")
        self.title.setVisible(bool(title))
        col.addWidget(self.title)
        # the name and its line read as one; with no name the pull-up put the words over the sloth (Hemlock 12-25)
        from PySide6.QtWidgets import QSpacerItem

        self._tight = QSpacerItem(0, -8 if title else 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        col.addItem(self._tight)
        self.label = QLabel(tr(text))
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        col.addWidget(self.label)
        self.button = None
        if action and on_action is not None:
            self.button = QPushButton(tt(action))
            if green:
                from sprigcast.app.card import SAVE_PILL

                # Save's and Add's light green (Petal, build 16: "+ New Sprout" wore the accent's dark green in Light)
                self.button.setStyleSheet(SAVE_PILL)
                self.button.setAutoDefault(False)
            else:
                self.button.setStyleSheet(theme.LINK_STYLE)
            self.button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.button.clicked.connect(on_action)
            col.addWidget(self.button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.setMinimumHeight(self.sizeHint().height())  # never squeezed so the picture overlaps the words

    def set_title(self, title: str) -> None:
        self.title.setText(title)
        self.title.setVisible(bool(title))
        self._tight.changeSize(0, -8 if title else 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.layout().invalidate()

    def set_text(self, text: str, action: str | None = None) -> None:
        """action: the button's new words (Add a Sprig / Add a Leaf)."""
        self.label.setText(text)
        if action is not None and self.button is not None:
            self.button.setText(action)
        need = self.layout().totalHeightForWidth(self.width())
        self.setMinimumHeight(max(need, self.sizeHint().height()))

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        """Narrower means more lines of words: grow to hold them all, so the sloth never sits on the text
        (empty properties panel, Dew's V1 check row 9)."""
        super().resizeEvent(event)
        need = self.layout().totalHeightForWidth(self.width())
        if need > 0 and need != self.minimumHeight():
            self.setMinimumHeight(need)


class LiveCheer(QWidget):
    """"You're live!": the waving sloth with a softly pulsing live dot, shown a few seconds when a stream starts.

    A child of the Live screen, floating over its top centre. It fades away by itself, and a click
    sends it away at once.
    """

    SHOW_MS = 5000

    def __init__(self, parent: QWidget):
        from PySide6.QtCore import QPropertyAnimation, QTimer
        from PySide6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout

        super().__init__(parent)
        self.setObjectName("liveCheer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # (V1, user 2026-12-03) the pop-up cards' look: an edge, the 22 px heaviest title, words never faded
        self.setStyleSheet(f"#liveCheer {{ background: {theme.PANEL}; border: 1px solid {theme.CARD_EDGE};"
                           " border-radius: 24px; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 14, 28, 14)
        row.setSpacing(14)
        self.picture = _PulsingLive(96)
        row.addWidget(self.picture)
        self.still = ArtPicture("ending", 96, height=96)  # the goodbye sloth, after a stream ends
        self.still.hide()
        row.addWidget(self.still)
        words = QVBoxLayout()
        words.setSpacing(4)
        words.addStretch(1)
        self.title = QLabel(tr("You're live!"))
        font = self.title.font()
        font.setPixelSize(22)
        font.setWeight(font.Weight.Black)
        self.title.setFont(font)
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        self.where = QLabel("")
        self.where.setWordWrap(True)
        self.where.setMinimumWidth(170)
        self.where.setMaximumWidth(280)
        self.where.setStyleSheet(f"color: {theme.LABEL}; font-size: 14px; font-weight: 700; background: transparent;")
        words.addWidget(self.title)
        words.addWidget(self.where)
        words.addStretch(1)
        row.addLayout(words)
        self.fade = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.fade)
        self._anim = QPropertyAnimation(self.fade, b"opacity", self)
        self._anim.finished.connect(self._faded)
        self._timer = QTimer(self, singleShot=True, interval=self.SHOW_MS)
        self._timer.timeout.connect(lambda: self._fade_to(0.0, 600))
        self.hide()

    def cheer(self, where: str) -> None:
        self._card(True, "You're live!", f"On {where}" if where else "")

    def goodbye(self, line: str) -> None:
        """'Nice stream!' with the waving-goodnight sloth, when a stream ends."""
        self._card(False, "Nice stream!", line)

    def _card(self, live: bool, title: str, line: str) -> None:
        self.picture.setVisible(live)
        self.still.setVisible(not live)
        self.title.setText(tr(title))
        self.where.setText(tr(line))
        self.where.setVisible(bool(line))
        for w in (self, self.title, self.where):
            w.ensurePolished()  # sized with the 18 px bold title, not the plain font it has before it's styled
        if line:  # the line under it wraps rather than being cut off
            width = min(max(170, self.where.fontMetrics().horizontalAdvance(line) + 2), 280)
            self.where.setFixedWidth(width)
            self.where.setFixedHeight(self.where.heightForWidth(width))
        self.layout().invalidate()
        self.layout().activate()
        self.adjustSize()
        parent = self.parentWidget()
        self.move(max(0, (parent.width() - self.width()) // 2), 24)
        self.raise_()
        self.show()
        if live:
            self.picture.start()
        self._fade_to(1.0, 250, start=0.0)
        self._timer.start()

    def mousePressEvent(self, _event) -> None:  # noqa: N802 (Qt naming)
        self._timer.stop()
        self._fade_to(0.0, 250)

    def _fade_to(self, value: float, ms: int, start: float | None = None) -> None:
        self._anim.stop()
        self._anim.setDuration(ms)
        self._anim.setStartValue(self.fade.opacity() if start is None else start)
        self._anim.setEndValue(value)
        self._anim.start()

    def _faded(self) -> None:
        if self.fade.opacity() <= 0.01:
            self.hide()
            self.picture.stop()


class _PulsingLive(ArtPicture):
    """The waving sloth with SprigCast's own live dot by its paw, glowing in and out."""

    DOT = (1.02, 0.46)  # dot centre, as a share of the art's size: just right of the open claws
    DOT_ROOM = 0.09  # extra width to the right of the art so the dot and its glow fit

    def __init__(self, width: int):
        from PySide6.QtCore import QTimer

        super().__init__("live", width)
        self.art_width = width
        self.setFixedSize(width + round(width * self.DOT_ROOM), self.height())  # the dot sits just past the art
        self.phase = 0.0
        self._tick = QTimer(self, interval=50)
        self._tick.timeout.connect(self._step)

    def start(self) -> None:
        self._tick.start()

    def stop(self) -> None:
        self._tick.stop()

    def _step(self) -> None:
        self.phase = (self.phase + 0.05) % 1.0
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        import math

        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor

        p = QPainter(self)
        picture = _images.get(self.name)
        if picture is None:  # decoded on a worker (ArtPicture.paintEvent)
            from PySide6.QtCore import QTimer

            _read_later(self.name)
            QTimer.singleShot(40, self.update)
            picture = QImage()
        side = self.art_width
        if not picture.isNull():
            size = picture.size().scaled(QSize(side, self.height()), Qt.AspectRatioMode.KeepAspectRatio)
            shrunk = self._shrunk(picture, size)
            if shrunk is not None:
                p.drawPixmap(QPointF(0, (self.height() - size.height()) / 2), shrunk)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        centre = QPointF(side * self.DOT[0], self.height() * self.DOT[1])
        r = max(3.0, side * 0.034)
        glow = QColor(theme.LIVE)
        glow.setAlphaF(0.1 + 0.12 * (0.5 + 0.5 * math.sin(self.phase * 2 * math.pi)))
        p.setBrush(glow)
        p.drawEllipse(centre, r * 1.45, r * 1.45)
        p.setBrush(QColor(theme.LIVE))
        p.drawEllipse(centre, r, r)
        p.end()


class SavedNote(QWidget):
    """"Screenshot saved" / "Recording saved" / a heads-up: a note over the bottom of the window for a few seconds,
    so a save from a hotkey, the Stream Deck or a bot is easy to see. In the one look every note and pop-up wears
    (app/notice.py, user 2026-12-09): the kind's disc, the title, a line under it, and its buttons. A saved file
    gets Show in Explorer (Finder, Files), which opens its folder with the file picked, and Open."""

    SHOW_MS = 3000
    FILE_MS = 6000  # a saved file's note stays longer: there's a button to reach for
    MAX_W = 620  # wider than this, the words wrap (and never past the window's edges)

    def __init__(self, parent: QWidget):
        from PySide6.QtCore import QPropertyAnimation, QTimer
        from PySide6.QtWidgets import QGraphicsOpacityEffect, QHBoxLayout, QPushButton, QVBoxLayout

        from sprigcast.app import notice
        from sprigcast.app.card import PILL_SHAPE

        super().__init__(parent)
        self.setObjectName("savedNote")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(notice.card_style("savedNote"))
        # (user 2026-12-09 "align the icons") the icon sits on the title's line, the close × at its end; the
        # line under it and the buttons start under the title
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 12, 12, 14)
        column.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.tick = notice.disc("done", 30)
        top.addWidget(self.tick, 0, Qt.AlignmentFlag.AlignVCenter)
        self.title = QLabel("")
        self.title.setWordWrap(True)
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 16px; font-weight: 800; background: transparent;")
        top.addWidget(self.title, 1, Qt.AlignmentFlag.AlignVCenter)
        self.close_button = QPushButton()
        self.close_button.setToolTip(tr("Close"))
        self.close_button.setAccessibleName(tr("Close"))
        self.close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        theme.make_cross(self.close_button, 26, red=True)
        self.close_button.clicked.connect(lambda: self._fade_to(0.0, 200))
        top.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignVCenter)
        column.addLayout(top)
        words = QVBoxLayout()
        words.setContentsMargins(30 + 12, 0, 0, 0)  # under the title, not under the icon
        words.setSpacing(3)
        self.detail = QLabel("")  # a line under the title (the file's name, what's new in an updated plugin)
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet(f"color: {theme.MUTED}; font-weight: 600; background: transparent;")
        self.detail.hide()
        words.addWidget(self.detail)
        buttons = self.buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 8, 0, 0)
        buttons.setSpacing(8)
        small = (PILL_SHAPE.replace("padding: 9px 30px", "padding: 5px 18px").replace("font-size: 16px", "font-size: 14px")
                 .replace("border-radius: 20px", "border-radius: 15px"))  # (Qt drops a radius past half the height)
        self.show_file = QPushButton(tr(notice.reveal_label()))  # the folder, with the file picked
        self.show_file.setStyleSheet(theme.PRIMARY_STYLE + small)
        self.show_file.clicked.connect(self._show_file)
        self.open = QPushButton(tr("Open folder"))  # Open (the file), Open Folder, or the note's own link
        self.open.setStyleSheet(theme.button_style(15, "5px 18px") + small)
        self.open.clicked.connect(self._open)
        for button in (self.show_file, self.open):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # never takes a key press meant for the window
            buttons.addWidget(button)
        buttons.addStretch(1)
        words.addLayout(buttons)
        column.addLayout(words)
        self.folder = None
        self.file = None
        self.on_click = None
        self.fade = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.fade)
        self._anim = QPropertyAnimation(self.fade, b"opacity", self)
        self._anim.finished.connect(lambda: self.fade.opacity() <= 0.01 and self.hide())
        self._timer = QTimer(self, singleShot=True, interval=self.SHOW_MS)
        self._timer.timeout.connect(lambda: self._fade_to(0.0, 500))
        self.hide()

    def say(self, title: str, folder=None, detail: str = "", link: str = "", on_click=None, ms: int | None = None,
            kind: str = "done", file=None, icon: str | None = None) -> None:
        """Show the note. `file`: a file just saved (Show in Explorer picks it, Open opens it; its name goes under
        the title when there's no detail). Else Open Folder opens `folder`, or `link` runs `on_click`. kind:
        "done" (green ✓), "info", "warn" (amber !, the PC is busy) or "bad" (red ×)."""
        from pathlib import Path

        from sprigcast.app import notice

        if icon is None and file:
            icon = notice.icon_for_file(file)  # a picture, a film: what was saved
        elif icon is None and folder is not None and kind == "done":
            icon = "folder"
        notice.set_disc(self.tick, kind, 30, icon)
        self.title.setText(tt(tr(title)))  # Title Case, as every pop-up's title
        self.file = Path(file) if file else None
        if self.file is not None and not detail:
            detail = self.file.name
        self.detail.setText(tr(detail))
        self.detail.setVisible(bool(detail))
        self.folder = folder if folder is not None or self.file is None else self.file.parent
        self.on_click = on_click
        self.show_file.setVisible(self.file is not None)
        if self.file is not None:
            self.open.setText(tr("Open"))
        else:
            self.open.setText(tr(link or "Open Folder"))
        self.open.setVisible(self.file is not None or folder is not None or on_click is not None)
        self._timer.setInterval(ms or (self.FILE_MS if self.file is not None else self.SHOW_MS))
        self._fit()
        parent = self.parentWidget()
        self.move(max(0, (parent.width() - self.width()) // 2), max(0, parent.height() - self.height() - 48))
        self.raise_()
        self.show()
        self._fade_to(1.0, 200, start=0.0 if self.fade.opacity() <= 0.01 or not self.isVisible() else None)
        self._timer.start()

    def let_go(self, title: str) -> None:
        """Fade out now if it still says `title` (what it said is over, as a question answered or canceled)."""
        if self.isVisible() and self.title.text() == tt(tr(title)):
            self._timer.stop()
            self._fade_to(0.0, 300)

    def _fit(self) -> None:
        """As wide as its words and buttons, up to MAX_W (and the window less a margin each side); longer words
        wrap onto more lines, so nothing is ever cut off. Sized after its look is applied: the 16 px bold title
        is wider than the plain font a not-yet-styled label measures with."""
        for w in (self, self.tick, self.title, self.detail, self.open, self.show_file, self.close_button):
            w.ensurePolished()
        parent = self.parentWidget()
        limit = min(self.MAX_W, (parent.width() if parent is not None else self.MAX_W) - 64)
        margins = self.layout().contentsMargins()
        fixed = margins.left() + margins.right() + self.tick.width() + self.close_button.width() + 2 * 12
        room = max(120, limit - fixed)
        row = sum(b.sizeHint().width() + self.buttons.spacing() for b in (self.show_file, self.open)
                  if b.isVisibleTo(self))
        words = min(row, room)
        for label in (self.title, self.detail):
            label.setMinimumSize(0, 0)
            label.setMaximumSize(16777215, 16777215)
            if label.isHidden() and label is self.detail:
                continue
            natural = label.fontMetrics().horizontalAdvance(label.text()) + 2
            words = max(words, min(natural, room))
        for label in (self.title, self.detail):
            if label is self.detail and not self.detail.text():
                continue
            label.setFixedWidth(words)
            label.setFixedHeight(label.heightForWidth(words))
        self.layout().invalidate()
        self.layout().activate()
        self.adjustSize()

    def _show_file(self) -> None:
        from sprigcast.app import notice

        if self.file is not None:
            notice.reveal(self.file)
        self._done()

    def _open(self) -> None:
        from sprigcast.app import notice

        if self.file is not None:
            notice.open_file(self.file)
        elif self.on_click is not None:
            self.on_click()
        elif self.folder is not None:
            open_folder(self.folder)
        self._done()

    def _done(self) -> None:
        self._timer.stop()
        self._fade_to(0.0, 200)

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._timer.stop()  # stays while the pointer is on it, so a button can be reached
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self.isVisible() and self.fade.opacity() > 0.01:
            self._timer.start(2000)
        super().leaveEvent(event)

    def _fade_to(self, value: float, ms: int, start: float | None = None) -> None:
        self._anim.stop()
        self._anim.setDuration(ms)
        self._anim.setStartValue(self.fade.opacity() if start is None else start)
        self._anim.setEndValue(value)
        self._anim.start()
