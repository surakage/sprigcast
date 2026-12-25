"""Record My Screen's bar (Petal's Build pop-ups s16, user OK 2026-12-22 2:56 PM CT).

    ● Recording My Screen  03:12  · Mic On   [❚❚ Pause] [■ Stop]
              This Bar Is Never in the Recording · Drag It Anywhere

While Record My Screen runs, a small bar says so, with the time, whether the mic is on, Pause and Stop. Drag it
anywhere.

Where it can be kept out of the recording (Windows 10 2004 or newer: SetWindowDisplayAffinity), it floats over the
screen on top of everything. Elsewhere it sits on SprigCast's own window, because nothing keeps it out of the
picture there (Linux has no such switch; on macOS 15.4 and newer, ScreenCaptureKit records windows marked
"sharing none" anyway). Its hint says which, so it never claims what isn't true.

Light: made when the recording starts and gone when it stops; one 1 s timer for the time while it shows.
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from sprigcast.app import icons, privacy, theme
from sprigcast.core.lang import tr, tt

MIC_KIND = "audio_input"
PAUSE_AMBER = "#f2c230"  # Pause, bright on both themes (theme.WARN is brown in Light)
PAUSE_HOVER = "#f7d461"  # Pause under the mouse: lighter amber, the words still dark
UNDER_HEADER = 66  # on SprigCast's window when no card is found: just under the header
INSIDE = 8  # (Petal) fully inside the top card, this far below its top edge


def clock(seconds: float) -> str:
    whole = max(0, int(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def mic_on(collection) -> bool:
    """A mic that records: one in the garden that isn't muted (Record My Screen adds the default mic if none)."""
    return any(c.kind == MIC_KIND and not c.settings.get("muted", False) for c in collection.sources)


def mic_picture(on: bool, ratio: float = 1.0, size: int = 16):
    """(Petal) a green mic while it records; a red mic with a slash when muted."""
    from PySide6.QtGui import QColor, QPainter, QPen

    colour = theme.ACCENT if on else theme.CLOSE_RED
    picture = icons.icon("mic", colour, size).pixmap(size, size)
    if not on:
        p = QPainter(picture)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(colour), 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(2, 2, size - 2, size - 2)
        p.end()
    return picture


class ScreenRecordBar(QWidget):
    """The bar and its hint. floating: its own window over the screen, kept out of captures."""

    def __init__(self, window, floating: bool | None = None):
        self.floating = privacy.supported() if floating is None else floating
        if self.floating:
            super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                             | Qt.WindowType.WindowStaysOnTopHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        else:
            super().__init__(window)
        self.window_ = window
        self._drag: QPoint | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        bar = QFrame()
        bar.setObjectName("screenBar")
        bar.setStyleSheet(f"#screenBar {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                          " border-radius: 22px; }")
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 7, 7, 7)
        row.setSpacing(10)
        dot = QLabel()
        dot.setPixmap(icons.icon("record", theme.CLOSE_RED, 18).pixmap(18, 18))
        dot.setStyleSheet("background: transparent;")
        row.addWidget(dot)
        self.words = QLabel(tt("Recording My Screen"))
        self.words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 15px; background: transparent;")
        row.addWidget(self.words)
        self.time = QLabel("00:00")
        self.time.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 900; font-size: 15px; background: transparent;")
        self.time.setMinimumWidth(self.time.fontMetrics().horizontalAdvance("00:00") + 4)
        row.addWidget(self.time)
        rule = QFrame()  # (0.8 flat, Petal set 15) a hairline between the clock and the mic
        rule.setFixedSize(1, 22)
        rule.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        row.addWidget(rule)
        self.mic_icon = QLabel()
        self.mic_icon.setStyleSheet("background: transparent;")
        row.addWidget(self.mic_icon)
        self.mic = QLabel()
        self.mic.setStyleSheet(f"color: {theme.MUTED}; font-weight: 700; font-size: 13px; background: transparent;")
        row.addSpacing(-6)
        row.addWidget(self.mic)
        self.pause = QPushButton()
        self.pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pause.setStyleSheet(theme.button_style(16, "6px 16px") + theme.raise_up(
                                 f"QPushButton {{ background: {theme.lit_fill(PAUSE_AMBER)};"
                                 f" color: #1d1a0e; border: 1px solid {theme.shade(PAUSE_AMBER, -0.25)}; font-weight: 900; }}")
                                 # (Lichen, 0.7-3) on hover the theme's own fill took the amber away and the dark
                                 # words went unreadable: a lighter amber, the same dark words
                                 + f"QPushButton:hover {{ background: {theme.lit_fill(PAUSE_HOVER)}; color: #1d1a0e; }}"
                                 f"QPushButton:pressed {{ background: {PAUSE_AMBER}; }}")
        self.pause.clicked.connect(lambda: self.window_.pause_recording(None))
        row.addWidget(self.pause)
        self.stop = QPushButton(tt("Stop"))
        self.stop.setIcon(icons.icon("pack:stop", "#ffffff", 14))
        self.stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop.setStyleSheet(theme.button_style(16, "6px 16px") + theme.raise_up(
                                f"QPushButton {{ background: {theme.lit_fill(theme.CLOSE_RED)};"
                                f" color: #ffffff; border: 1px solid {theme.shade(theme.CLOSE_RED, -0.25)};"
                                " font-weight: 900; }")
                                + f"QPushButton:hover {{ background: {theme.lit_fill(theme.shade(theme.CLOSE_RED, 0.08))};"
                                " color: #ffffff; }"
                                f"QPushButton:pressed {{ background: {theme.CLOSE_RED}; }}")
        self.stop.setToolTip(tr("Stops and saves it"))
        self.stop.clicked.connect(lambda: self.window_._record_my_screen_clicked())
        row.addWidget(self.stop)
        outer.addWidget(bar, 0, Qt.AlignmentFlag.AlignHCenter)
        self.hint = QLabel(tr("This Bar Is Never in the Recording · Drag It Anywhere") if self.floating else
                           tr("Drag It Anywhere · It Shows in the Recording When SprigCast Is on That Screen"))
        self.hint.setStyleSheet(f"QLabel {{ background: {theme.PANE_FILL}; color: {theme.TEXT_BRIGHT}; font-weight: 700;"
                                f" font-size: 12px; border: 1px solid {theme.PANE_LINE}; border-radius: 10px;"
                                " padding: 4px 12px; }")
        outer.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignHCenter)
        if self.floating:
            QTimer.singleShot(6000, self, self.hint.hide)  # said once; the bar stays
        else:  # (Lichen, 0.7-3) inside the window it covered "Starting the recording…": said on the bar's tip instead
            self.hint.hide()
            bar.setToolTip(self.hint.text())
        for part in (bar, self.words, self.time, self.mic, dot):
            part.setCursor(Qt.CursorShape.OpenHandCursor)
        self._tick = QTimer(self, interval=1000)
        self._tick.timeout.connect(self.refresh)
        self.refresh()

    def start(self) -> None:
        self.adjustSize()
        if self.floating:
            screen = self.window_.screen().availableGeometry() if self.window_.screen() else None
            if screen is not None:
                self.move(screen.center().x() - self.width() // 2, screen.top() + 12)
            self.show()
            privacy.apply_to(self, True)  # out of every capture, this recording's too
        else:
            top = UNDER_HEADER
            for name in ("live_stage", "build_stage"):  # the big card on screen now: the bar sits inside it
                stage = getattr(self.window_, name, None)
                card = stage.findChild(QFrame, "stageCard") if isinstance(stage, QWidget) else None
                card = card or stage  # the card itself, not the stage's margin around it
                if isinstance(card, QWidget) and card.isVisible():
                    top = card.mapTo(self.parentWidget(), QPoint(0, 0)).y() + INSIDE
                    break
            self.move((self.parentWidget().width() - self.width()) // 2, top)
            self.show()
            self.raise_()
        self._tick.start()

    def refresh(self) -> None:
        session = getattr(self.window_, "recording", None)
        paused = bool(session is not None and getattr(session, "paused", False))
        self.time.setText(clock(getattr(session, "elapsed", 0.0) if session is not None else 0.0))
        on = mic_on(self.window_.collection)
        self.mic.setText(tt("Mic On") if on else tt("Mic Muted"))
        if on != getattr(self, "_mic_drawn", None):  # drawn again only when it changes
            self._mic_drawn = on
            self.mic_icon.setPixmap(mic_picture(on, self.devicePixelRatioF()))
        self.pause.setText(tt("Resume") if paused else tt("Pause"))
        self.pause.setIcon(icons.icon("pack:play" if paused else "pack:pause", "#1d1a0e", 14))
        self.pause.setEnabled(session is not None and hasattr(session, "pause"))
        self.words.setText(tt("Paused") if paused else tt("Recording My Screen"))

    # Drag it anywhere (inside SprigCast's window when it sits there)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.pos() if self.floating else \
                event.position().toPoint()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag is None:
            return
        if self.floating:
            self.move(event.globalPosition().toPoint() - self._drag)
        else:
            at = self.mapToParent(event.position().toPoint()) - self._drag
            room = self.parentWidget().rect()
            self.move(max(0, min(at.x(), room.width() - self.width())), max(0, min(at.y(), room.height() - self.height())))

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._drag = None

    def finish(self) -> None:
        self._tick.stop()
        self.hide()
        self.deleteLater()


def show(window) -> ScreenRecordBar | None:
    if not isinstance(window, QWidget):  # (a stand-in window in a test: no bar)
        return None
    bar = ScreenRecordBar(window)
    bar.start()
    return bar
