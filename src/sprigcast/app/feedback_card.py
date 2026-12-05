"""Help → Send feedback (V1, user 2026-12-04 "make it unique to us"): "Help SprigCast Grow".

    Help SprigCast Grow                                    (×)
    (sloth)  Love a new idea! Tell us what would make SprigCast better.
    ╭ What's On Your Mind? ─────────────────────────────────╮
    │ [Something Broke]   [An Idea]   [A Question]          │   big tiles, the picked one silver
    ╰───────────────────────────────────────────────────────╯
    ╭ Tell Us ─────────────╮  a title and what happened (needed)
    ╭ Show Us ─────────────╮  drop pictures (up to 10) · Screenshot · Record
    ╭ We'll Add For You ───╮  chips: log, system, version, cameras · See What's Sent
    [            Send to SlothBloom            ]

The sloth and its line follow the picked kind. Sending, the pictures and the clip are problem_report's
(send_report, grab_screenshot, start_clip, auto_summary); the crash card after a crash stays problem_report.ask.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, problem_report, theme
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

MAX_PICTURES = 10
PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
SHOT_HUE = "#8f5e3c"  # Screenshot's own cocoa (colour sheet)
REC_INK = "#e0303e"
# kind: (tile words, pack glyph, tile colour, sloth picture, its line)
KINDS = {
    "bug": ("Something Broke", "bug", "rose", "trouble",
            "Something broke? Tell us what happened and we'll fix it."),
    "idea": ("An Idea", "bulb", "yellow", "happy", "Love a new idea! Tell us what would make SprigCast better."),
    "question": ("A Question", "info", "blue", "welcome",
                 "Ask away. A real person on the SlothBloom team reads every note."),
}
CHIP_MARKS = ("🌿", "🖥", "🌱", "🎥")  # log, system, version, cameras


def _tile_style() -> str:
    return (f"QToolButton {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE}; border-radius: 16px;"
            f" padding: 8px 6px; color: {theme.TEXT}; font-weight: 800; }}"
            f"QToolButton:hover {{ border-color: {theme.EDGE_STRONG}; }}"
            + theme.pick_checked("QToolButton"))


def _chip_style() -> str:
    return (f"QLabel {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 11px;"
            f" padding: 3px 10px; color: {theme.TEXT}; font-size: 12px; font-weight: 600; }}")


class _Drop(QFrame):
    """The dashed box pictures are dropped on (or clicked to pick them)."""

    def __init__(self, card: FeedbackCard):
        super().__init__()
        self.card = card
        self.setObjectName("fbDrop")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_hot(False)

    def set_hot(self, hot: bool) -> None:
        edge = theme.ACCENT if hot else theme.EDGE_STRONG
        self.setStyleSheet(f"#fbDrop {{ background: {theme.FIELD}; border: 1.5px dashed {edge};"
                           " border-radius: 14px; }")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.card.pick_pictures()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if any(Path(u.toLocalFile()).suffix.lower() in PICTURE_TYPES for u in event.mimeData().urls()):
            event.acceptProposedAction()
            self.set_hot(True)

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self.set_hot(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self.set_hot(False)
        self.card.add_pictures([Path(u.toLocalFile()) for u in event.mimeData().urls()])
        event.acceptProposedAction()


class FeedbackCard(CardDialog):
    def __init__(self, window, kind: str = "bug"):
        super().__init__("Help SprigCast Grow", window, width=520)
        self.window_ = window
        self.pictures: list[Path] = []
        self.clip: Path | None = None
        self.recording = None
        self.sent = None
        self.add_close()
        # The sloth and a friendly line, both following the picked kind
        hello = QHBoxLayout()
        hello.setSpacing(14)
        self.sloth = QLabel()
        self.sloth.setStyleSheet("background: transparent;")
        self.sloth.setFixedWidth(64)
        hello.addWidget(self.sloth)
        self.hello = QLabel()
        self.hello.setWordWrap(True)
        self.hello.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px; background: transparent;")
        hello.addWidget(self.hello, 1)
        self.body.addLayout(hello)
        # What's on your mind: three tiles
        box = self.section("What's On Your Mind?", 8)
        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        self.kinds = QButtonGroup(self)
        self.tiles: dict[str, QToolButton] = {}
        for key, (words, glyph, hue, _art, _line) in KINDS.items():
            tile = QToolButton()
            tile.setText(tt(words))
            tile.setCheckable(True)
            tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            tile.setIcon(icons.tile_icon(glyph, hue, 34))
            tile.setIconSize(QSize(34, 34))
            tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            tile.setFixedHeight(78)
            tile.setStyleSheet(_tile_style())
            tile.setCursor(Qt.CursorShape.PointingHandCursor)
            tile.clicked.connect(lambda _on=False, k=key: self.set_kind(k))
            self.kinds.addButton(tile)
            self.tiles[key] = tile
            tiles.addWidget(tile, 1)
        box.addLayout(tiles)
        # Tell us
        tell = self.section("Tell Us", 8)
        self.title_box = QLineEdit()
        self.title_box.setMaxLength(problem_report.TITLE_MAX)
        self.title_box.setPlaceholderText(tr("A few words, like “Camera goes black”"))
        tell.addWidget(self.title_box)
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText(tr("What happened, and what did you expect? (needed)"))
        self.note.setFixedHeight(76)
        self.note.textChanged.connect(self._ready)
        tell.addWidget(self.note)
        # Show us: pictures, Screenshot, Record
        show = self.section("Show Us", 8)
        self.drop = _Drop(self)
        row = QHBoxLayout(self.drop)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(10)
        plus = QLabel()
        plus.setPixmap(icons.tile_icon("add", theme.TOOL_TILES["add"], 28).pixmap(28, 28))
        plus.setStyleSheet("background: transparent;")
        row.addWidget(plus)
        self.drop_words = QLabel()
        self.drop_words.setStyleSheet("background: transparent;")
        row.addWidget(self.drop_words, 1)
        self.shot = QPushButton()
        self.shot.setToolTip(tr("Add a screenshot of SprigCast"))
        self.shot.setAccessibleName(tr("Screenshot"))
        self.shot.setIcon(icons.icon("shutter", "#ffffff", 18))
        self.shot.setIconSize(QSize(18, 18))
        self.shot.setStyleSheet(theme.color_disc(36, SHOT_HUE))
        self.shot.setFixedSize(36, 36)
        self.shot.setCursor(Qt.CursorShape.PointingHandCursor)
        self.shot.clicked.connect(self._shot_menu)
        row.addWidget(self.shot)
        self.rec = QPushButton()
        self.rec.setAccessibleName(tr("Record"))
        self.rec.setIconSize(QSize(18, 18))
        self.rec.setStyleSheet(theme.pearl_disc(36))
        self.rec.setFixedSize(36, 36)
        self.rec.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rec.clicked.connect(self._record)
        row.addWidget(self.rec)
        show.addWidget(self.drop)
        self.attached = QHBoxLayout()  # what's been added, each with its ×
        self.attached.setSpacing(6)
        self.attached_box = QWidget()
        self.attached_box.setStyleSheet("background: transparent;")
        wrap = QVBoxLayout(self.attached_box)
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.addLayout(self.attached)
        show.addWidget(self.attached_box)
        # We'll add for you
        add = self.section("We'll Add For You", 8)
        chips = None
        try:
            words = problem_report.auto_summary(window)
        except Exception:  # noqa: BLE001  (chips are a nicety; the report still carries everything)
            log.warning("feedback: couldn't sum up what's sent", exc_info=True)
            words = []
        for at, (mark, text) in enumerate(zip(CHIP_MARKS, words, strict=False)):
            if at % 2 == 0:  # two to a row, so a long system line never pushes the card wider
                if chips is not None:
                    chips.addStretch(1)
                chips = QHBoxLayout()
                chips.setSpacing(6)
                add.addLayout(chips)
            short = text if len(text) <= 26 else text.split(" · ")[0]
            chip = QLabel(f"{mark} {short}")
            chip.setToolTip(text)
            chip.setStyleSheet(_chip_style())
            chips.addWidget(chip)
        if chips is not None:
            chips.addStretch(1)
        see = QLabel(f"<a style='color:{theme.ACCENT}; text-decoration:none' href='#'>{tr('See What’s Sent')}</a>"
                     f" <span style='color:{theme.LABEL}'>· {tr('never keys or passwords')}</span>")
        see.setStyleSheet("background: transparent; font-size: 12px; font-weight: 600;")
        see.linkActivated.connect(lambda _l: self._show_contents())
        add.addWidget(see)
        # Send, full width under the scrolling part
        self.send_button = self.add_buttons(tr("Send to SlothBloom"), None)
        self.button_row.takeAt(0)  # its stretch: the button fills the row
        self.send_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.send_button.setIcon(icons.icon("leaf", "#0c2b1a", 18))
        self.send_button.setIconSize(QSize(18, 18))
        self.send_button.setStyleSheet("QPushButton { border-radius: 16px; padding: 12px; font-size: 15px;"
                                       " font-weight: 900; }" + theme.SAVE_COLORS)
        self.finished.connect(self._closed)
        self.set_kind(kind if kind in KINDS else "bug")
        self._show_attached()
        self._record_look()
        self._ready()
        self.title_box.setFocus()

    # kind ---------------------------------------------------------------------------------------------------

    def set_kind(self, kind: str) -> None:
        self.kind = kind
        self.tiles[kind].setChecked(True)
        _words, _glyph, _hue, art, line = KINDS[kind]
        from sprigcast.app import empty

        picture = QPixmap(str(empty._file(art)))
        if not picture.isNull():
            ratio = self.devicePixelRatioF() or 1.0
            picture = picture.scaledToHeight(round(62 * ratio), Qt.TransformationMode.SmoothTransformation)
            picture.setDevicePixelRatio(ratio)
            self.sloth.setPixmap(picture)
        self.hello.setText(tr(line))

    def _ready(self) -> None:
        self.send_button.setEnabled(bool(self.note.toPlainText().strip()))

    # pictures and clip ----------------------------------------------------------------------------------

    def pick_pictures(self) -> None:
        picked, _ = QFileDialog.getOpenFileNames(self, tr("Add pictures"), str(Path.home()),
                                                 tr("Pictures") + " (" + " ".join("*" + t for t in PICTURE_TYPES)
                                                 + ")")
        self.add_pictures([Path(p) for p in picked])

    def add_pictures(self, paths: list[Path]) -> None:
        for path in paths:
            if path.suffix.lower() in PICTURE_TYPES and path not in self.pictures \
                    and len(self.pictures) < MAX_PICTURES:
                self.pictures.append(path)
        self._show_attached()

    def _shot_menu(self) -> None:
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        menu.addAction(tt("SprigCast Window")).triggered.connect(lambda: self._screenshot("window"))
        menu.addAction(tt("What's On Air")).triggered.connect(lambda: self._screenshot("canvas"))
        menu.popup(self.shot.mapToGlobal(self.shot.rect().bottomLeft()))
        self._menu = menu

    def _screenshot(self, which: str) -> None:
        if len(self.pictures) >= MAX_PICTURES:
            return
        path = problem_report.grab_screenshot(self.window_, which)
        if path is not None:
            self.add_pictures([path])

    def _record(self) -> None:
        if self.recording is not None:  # Stop
            self.recording.stop()
            return
        self._left = problem_report.CLIP_SECONDS
        self.recording = problem_report.start_clip(self.window_, problem_report.CLIP_SECONDS, self._clip_done)
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._count)
        self._tick.start(1000)
        self._record_look()

    def _count(self) -> None:
        self._left = max(0, self._left - 1)
        self._record_look()

    def _clip_done(self, path) -> None:
        if getattr(self, "_tick", None) is not None:
            self._tick.stop()
        self.recording = None
        if path is not None:
            self.clip = Path(path)
        self._record_look()
        self._show_attached()

    def _record_look(self) -> None:
        if self.recording is not None:
            self.rec.setIcon(icons.icon("stop" if "stop" in icons.NAMES else "record", REC_INK, 18))
            self.rec.setToolTip(tr("Recording: {seconds} s left. Click to stop", seconds=self._left))
        else:
            self.rec.setIcon(icons.icon("record", REC_INK, 18))
            self.rec.setToolTip(tr("Record a short clip of what's on air ({seconds} s)",
                                   seconds=problem_report.CLIP_SECONDS))

    def _show_attached(self) -> None:
        while self.attached.count():
            item = self.attached.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for path in self.pictures:
            self.attached.addWidget(self._thumb(path))
        if self.clip is not None:
            chip = QPushButton(f"🎬 {tr('Clip')}  ×")
            chip.setToolTip(tr("Remove the clip"))
            chip.setStyleSheet(_chip_style().replace("QLabel", "QPushButton"))
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(self._drop_clip)
            self.attached.addWidget(chip)
        self.attached.addStretch(1)
        self.attached_box.setVisible(bool(self.pictures) or self.clip is not None)
        left = MAX_PICTURES - len(self.pictures)
        self.drop_words.setText(
            f"<b style='color:{theme.TEXT_BRIGHT}'>{tr('Drop Pictures Here')}</b><br>"
            f"<span style='color:{theme.LABEL}; font-size:12px'>"
            + (tr("or click to pick · up to {n}", n=MAX_PICTURES) if not self.pictures
               else tr("{n} added · {left} more", n=len(self.pictures), left=left)) + "</span>")
        self.drop.setEnabled(left > 0)
        self.shot.setEnabled(left > 0)

    def _thumb(self, path: Path) -> QWidget:
        button = QPushButton()
        picture = QPixmap(str(path))
        if not picture.isNull():
            button.setIcon(picture.scaled(44, 44, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                          Qt.TransformationMode.SmoothTransformation))
        button.setIconSize(QSize(40, 40))
        button.setFixedSize(46, 46)
        button.setToolTip(tr("{name}: click to remove", name=path.name))
        button.setAccessibleName(tr("Remove {name}", name=path.name))
        button.setStyleSheet(f"QPushButton {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                             " border-radius: 10px; padding: 0; }"
                             f"QPushButton:hover {{ border-color: {theme.BAD}; }}")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda: self._drop_picture(path))
        return button

    def _drop_picture(self, path: Path) -> None:
        if path in self.pictures:
            self.pictures.remove(path)
        self._show_attached()

    def _drop_clip(self) -> None:
        self.clip = None
        self._show_attached()

    # see what's sent, send -------------------------------------------------------------------------------

    def _show_contents(self) -> None:
        from sprigcast.app import tester_report
        from sprigcast.app.modal import modal
        from sprigcast.core import workers

        folder = Path(tempfile.mkdtemp(prefix="sprigcast-report-"))
        try:
            path = workers.wait_answering(
                lambda: problem_report.make(folder / tester_report.default_name(), self.note.toPlainText(), True,
                                            None, self.window_, kind=self.kind, title=self.title_box.text(),
                                            images=list(self.pictures), clip=self.clip))
        except OSError as exc:
            log.warning("feedback: couldn't build it to show: %s", exc)
            return
        modal(problem_report.ContentsCard(path, self))

    def _closed(self, result: int) -> None:
        if self.recording is not None:
            self.recording.stop()
        if not result:
            log.info("feedback: closed without sending")
            return
        log.info("feedback: sending a %s (%d pictures%s)", self.kind, len(self.pictures),
                 ", a clip" if self.clip else "")
        self.sent = problem_report.send_report(self.window_, self.note.toPlainText(), True, kind=self.kind,
                                               title=self.title_box.text(), images=list(self.pictures),
                                               clip=self.clip)


def ask(window, kind: str = "bug") -> FeedbackCard:
    """Show the card without holding the window (the stream and canvases go on)."""
    card = FeedbackCard(window, kind)
    card.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    card.show()
    return card
