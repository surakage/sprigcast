"""The Needs You alert (needs_you.py) on SprigCast's window: only the streamer sees or hears it.

When a viewer sends something that waits for your yes (a drawing, a meme or webcam snap, a request, a Bingo square,
or any plugin's own list):

- a card slides in at the window's top right: "Fern sent a drawing", with Look Now (opens what's waiting) and
  Later. It goes by itself after CARD_S seconds and folds into a small chip, "3 waiting", that stays at the top right
  until everything is answered; a press on the chip opens it too
- a soft two-note chime plays on Settings › Sound's Listen through device (your headphones): never into the stream
- when SprigCast isn't in front, its taskbar button flashes; when it's hidden in the tray, the tray says so

Tools › Twitch Extension › Waiting for You has the two switches, Alert Card and Alert Chime (both on). The card and chip are part of SprigCast's own
window, never of the stream's picture.
"""

from __future__ import annotations

import logging
import threading
import time

import numpy as np
from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QSettings, QSize, Qt, QTimer
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast import needs_you
from sprigcast.app import icons, theme
from sprigcast.app.menu_look import row_icon
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

CARD_KEY = "alerts/needs_you_card"
CHIME_KEY = "alerts/needs_you_chime"
CARD_S = 8  # the card stays this long, then folds into the chip
QUIET_S = 4  # one chime at most this often (ten memes at once ring once)
MARGIN = 12  # from the window's right edge (Bramble)
CARD_W = 300  # at most: never wider than the right-hand panel under it (Petal), so canvas tools stay clear
TILE = 28


def card_on() -> bool:
    return QSettings().value(CARD_KEY, True, type=bool)


def chime_on() -> bool:
    return QSettings().value(CHIME_KEY, True, type=bool)


def chime_sound() -> np.ndarray:
    """A soft rising two-note chime, 48 kHz stereo float32 (made here: no sound file)."""
    rate = 48000
    t = np.arange(int(rate * 0.75), dtype=np.float32) / rate
    first = np.sin(2 * np.pi * 659.3 * t) * np.exp(-t * 7)
    late = np.maximum(t - 0.13, 0)
    second = np.sin(2 * np.pi * 987.8 * late) * np.exp(-late * 6) * (t > 0.13)
    mono = ((first + second) * 0.22).astype(np.float32)
    mono[:96] *= np.linspace(0, 1, 96, dtype=np.float32)  # no click
    return np.stack([mono, mono], axis=1)


def play_to_me(device: str | None) -> None:
    """The chime on your headphones (Listen through), on a thread of its own; never in the mixer, so never on stream."""
    def run() -> None:
        from sprigcast.audio.monitor import Monitor

        monitor = Monitor(device or None)
        try:
            monitor.start()
            sound = chime_sound()
            end = time.monotonic() + 1.5
            while monitor._ring is None and time.monotonic() < end:  # noqa: SLF001 (open yet?)
                time.sleep(0.02)
            for i in range(0, len(sound), 960):
                monitor.write(sound[i:i + 960])
            time.sleep(len(sound) / 48000 + 0.25)
        except Exception:  # noqa: BLE001 - no device: the card still shows
            log.info("needs you: the chime couldn't play")
        finally:
            monitor.stop()

    threading.Thread(target=run, name="sprigcast-needs-you-chime", daemon=True).start()


def file_sound(path: str, volume: float = 1.0, seconds: float = 15.0):
    """A sound file as 48 kHz stereo float32 (at most `seconds` of it), turned to `volume`."""
    import av

    from sprigcast.sources.audio import SAMPLE_RATE

    blocks = []
    with av.open(str(path)) as f:
        if not f.streams.audio:
            return np.zeros((0, 2), np.float32)
        resampler = av.AudioResampler(format="flt", layout="stereo", rate=SAMPLE_RATE)
        total = 0
        for frame in f.decode(f.streams.audio[0]):
            for out in resampler.resample(frame):
                block = out.to_ndarray().reshape(-1, 2)
                blocks.append(block)
                total += len(block)
            if total >= seconds * SAMPLE_RATE:
                break
        for out in resampler.resample(None):
            blocks.append(out.to_ndarray().reshape(-1, 2))
    sound = np.concatenate(blocks) if blocks else np.zeros((0, 2), np.float32)
    return (sound[: int(seconds * SAMPLE_RATE)] * float(volume)).astype(np.float32)


def play_file_to_me(path: str, volume: float = 1.0, device: str | None = None) -> None:
    """A sound file on your headphones, never in the mixer (an event's Play in a plugin's settings)."""
    def run() -> None:
        from sprigcast.audio.monitor import Monitor

        monitor = Monitor(device or None)
        try:
            sound = file_sound(path, volume)
            monitor.start()
            end = time.monotonic() + 1.5
            while monitor._ring is None and time.monotonic() < end:  # noqa: SLF001 (open yet?)
                time.sleep(0.02)
            start = time.monotonic()
            for i in range(0, len(sound), 960):
                # in step with playback, a little ahead: the monitor keeps only 0.12 s and drops older sound
                wait = start + i / 48000 - 0.05 - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                monitor.write(sound[i:i + 960])
            time.sleep(0.3)
        except Exception as exc:  # noqa: BLE001 - no device, or a file it can't read
            log.info("event sound: couldn't play %s (%s)", path, exc)
        finally:
            monitor.stop()

    threading.Thread(target=run, name="sprigcast-event-sound", daemon=True).start()


class NeedsYouCard(QFrame):
    """The card that slides in: an hourglass, what came in, what else waits, Look Now and Later."""

    def __init__(self, parent: QWidget, look, later):
        super().__init__(parent)
        self.setObjectName("needsYouCard")
        self.setFixedWidth(CARD_W)
        self.setStyleSheet(
            f"#needsYouCard {{ background: {theme.PANEL}; border: 1px solid {theme.EDGE_STRONG}; border-radius: 12px; }}"
            f"#needsYouCard QLabel {{ background: transparent; border: none; }}")
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.mark = QLabel()  # the app's hourglass on an amber tile: amber is the waiting colour (Petal)
        self.mark.setPixmap(icons.tile_icon("hourglass", "amber", size=TILE).pixmap(QSize(TILE, TILE)))
        self.mark.setFixedSize(TILE, TILE)
        top.addWidget(self.mark, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        self.title = QLabel()  # the viewer's name, whole: a long one wraps, never cut (the user's rule, Petal)
        self.title.setWordWrap(True)
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px;")
        self.action = QLabel()  # "sent a drawing"
        self.action.setWordWrap(True)
        self.action.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px; font-weight: 700;")
        self.under = QLabel()
        self.under.setWordWrap(True)
        self.under.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
        words.addWidget(self.title)
        words.addWidget(self.action)
        words.addWidget(self.under)
        top.addLayout(words, 1)
        box.addLayout(top)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.later = QPushButton(tt("Later"))
        from sprigcast.app import card

        self.later.setStyleSheet(card.CANCEL_PILL + card.BAR_BUTTON)  # the flat pop-ups' raised pills, 28 px
        self.later.clicked.connect(later)
        self.look = QPushButton(tt("Look Now"))
        self.look.setStyleSheet(card.SAVE_PILL + card.BAR_BUTTON)
        self.look.clicked.connect(look)
        for b in (self.later, self.look):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(b)
        box.addLayout(buttons)
        self.hide()

    def fill(self, title: str, action: str, under: str, width: int = CARD_W) -> None:
        """title: the viewer's name (or what came in, with no name); action: "sent a drawing"; under: the count."""
        self.setFixedWidth(width)
        room = width - 28 - TILE - 10  # the card's margins, the hourglass and its gap
        # a 25-letter name with no space breaks onto the next line instead of running off the card
        self.title.setText(" ".join(w if len(w) <= 14 else "\u200b".join(w[i:i + 14] for i in range(0, len(w), 14))
                                    for w in title.split(" ")))
        self.action.setText(action)
        self.action.setVisible(bool(action))
        self.under.setText(under)
        self.under.setVisible(bool(under))
        for label in (self.title, self.action, self.under):
            label.setFixedWidth(room)
            label.setFixedHeight(label.heightForWidth(room))  # a wrapped name gets every line it needs
        self.resize(width, self.layout().totalHeightForWidth(width))


class NeedsYouAlert:
    """attach(window): looks for new pings each half second on the UI thread (needs_you.VERSION), and keeps the
    chip's count right while things wait."""

    def __init__(self, window, chime=play_to_me):
        self.window = window
        self.chime = chime
        self.seen = needs_you.VERSION[0]
        self.rung = 0.0
        self.card = NeedsYouCard(window, self.look, self.later)
        self.chip = QPushButton(window)
        self.chip.setObjectName("needsYouChip")
        self.chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chip.setStyleSheet(theme.button_style(14, "0px 12px") + "QPushButton { min-height: 26px; max-height: 26px;"
                                " font-size: 13px; font-weight: 800; }")  # a raised 28 px pill: it's pressed
        self.chip.setIcon(icons.tile_icon("hourglass", "amber", size=18))
        self.chip.setIconSize(QSize(18, 18))
        self.chip.clicked.connect(self.look)
        self.chip.hide()
        self.many = 0
        # no room on the header for even the icon and number: an amber count on the menu (≡) disc's corner, and
        # "Waiting for You (3)" first in that menu (menu_entry)
        self.badge = QLabel(window)
        self.badge.setObjectName("needsYouBadge")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.setStyleSheet("#needsYouBadge { background: #e09a2a; color: #2b1d00; border: 1px solid #7a4a0c;"
                                 " border-radius: 9px; padding: 0px 4px; font-size: 11px; font-weight: 900; }")
        self.badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # a press still opens the menu
        self.badge.hide()
        self.slide = QPropertyAnimation(self.card, b"pos", self.card)
        self.slide.setDuration(220)
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.fold = QTimer(self.card, singleShot=True)
        self.fold.timeout.connect(self.later)
        self.timer = QTimer(window, interval=500)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    # ---- what's waiting

    def lists(self):
        return needs_you.lists()

    def tick(self) -> None:
        if needs_you.VERSION[0] != self.seen:
            pings = needs_you.since(self.seen)
            self.seen = needs_you.VERSION[0]
            if pings:
                self.arrived(pings)
        self.place_chip()

    def arrived(self, pings) -> None:
        _n, kind, who, _w, _at = pings[-1]
        more = " " + tr("and {n} more").format(n=len(pings) - 1) if len(pings) > 1 else ""
        title = needs_you.words(kind, who)  # for the taskbar and tray
        if who:
            name, action = who, tr("sent {what}").format(what=needs_you.WORDS.get(kind, "something")) + more
        else:
            name, action = title + more, ""
        title += more
        rows = self.lists()
        many = sum(r[2] for r in rows)
        under = tr("{n} waiting for your yes or no.").format(n=many) if many > 1 else tr("It waits for your yes or no.")
        if card_on():
            self.card.fill(name, action, under, self.card_width())
            self.show_card()
        now = time.monotonic()
        if chime_on() and now - self.rung >= QUIET_S:
            self.rung = now
            self.chime(self.device())
        self.nudge(title)

    def device(self) -> str | None:
        collection = getattr(self.window, "collection", None)
        audio = getattr(collection, "audio", None)
        return getattr(audio, "monitor_device", "") or None

    def nudge(self, title: str) -> None:
        """SprigCast not in front: its taskbar button flashes; hidden in the tray: the tray says it."""
        window = self.window
        if window.isActiveWindow():
            return
        tray = getattr(window, "tray", None)
        icon = getattr(tray, "icon", None)
        if not window.isVisible() and icon is not None and icon.isVisible():
            icon.showMessage(tr("SprigCast"), title)
        else:
            QApplication.alert(window, 0)

    # ---- the card and the chip

    def header(self):
        from PySide6.QtWidgets import QToolBar

        return next((b for b in self.window.findChildren(QToolBar) if b.objectName() == "modeBar" and b.isVisible()),
                    None)

    def corner(self, widget: QWidget) -> QPoint:
        """Just under the header (Live | Build, search), at the right: never over the header's own buttons."""
        bar = self.header()
        top = bar.geometry().bottom() + 1 if bar is not None else 0
        return QPoint(self.window.width() - widget.width() - MARGIN, top + 10)

    def card_width(self) -> int:
        """CARD_W, or the right-hand panel's width when it's narrower, so the card never covers the canvas's tools."""
        bar = self.header()
        y = (bar.geometry().bottom() if bar is not None else 0) + 40
        spot = self.window.childAt(self.window.width() - 30, y)
        while spot is not None and spot.parentWidget() is not None and spot.parentWidget() is not self.window:
            parent = spot.parentWidget()
            if parent.width() > self.window.width() * 0.6:
                break
            spot = parent
        if spot is None or spot is self.card:
            return CARD_W
        left = spot.mapTo(self.window, QPoint(0, 0)).x()
        return max(240, min(CARD_W, self.window.width() - left - 2 * MARGIN + 4))

    def chip_spot(self) -> QPoint | None:
        """In the header, just right of the status pill ("Ready to go live"), when there's room before the next thing
        on the header; else under the header at the right."""
        bar = self.header()
        if bar is None:
            return self.corner(self.chip)  # (a window with no header: the tests' plain window)
        garden = getattr(getattr(self.window, "live_side", None), "garden", None)
        if bar is not None and garden is not None and garden.isVisible():
            from PySide6.QtWidgets import QAbstractButton

            box = garden.geometry().translated(garden.parentWidget().mapTo(self.window, QPoint(0, 0)))
            x = box.right() + 12
            # the next thing you can see on the header: a button or words (the spacers between them don't count)
            things = [w for w in bar.findChildren(QAbstractButton) + bar.findChildren(QLabel)
                      if w.isVisible() and w is not garden and not garden.isAncestorOf(w)
                      and (not isinstance(w, QLabel) or w.text() or w.pixmap() is not None and not w.pixmap().isNull())]
            lefts = [w.mapTo(self.window, QPoint(0, 0)).x() for w in things]
            nxt = min((left for left in lefts if left > box.right()), default=self.window.width())
            for words in (self.words, self.short):  # tight (Live's Record and Go Live): the icon and the number
                self.chip.setText(words)
                self.chip.adjustSize()
                if x + self.chip.width() + 12 <= nxt:
                    return QPoint(x, box.center().y() - self.chip.height() // 2 + 1)
        self.chip.setText(self.words)
        self.chip.adjustSize()
        return None  # no room on the header: the count goes on the menu disc's corner instead (Bramble)

    def show_card(self) -> None:
        self.chip.hide()
        end = self.corner(self.card)
        if not self.card.isVisible():
            self.card.move(end + QPoint(CARD_W + MARGIN, 0))
            self.card.show()
        self.card.raise_()
        self.slide.stop()
        self.slide.setStartValue(self.card.pos())
        self.slide.setEndValue(end)
        self.slide.start()
        self.fold.start(CARD_S * 1000)

    def later(self) -> None:
        self.fold.stop()
        self.card.hide()
        self.place_chip()

    def place_chip(self) -> None:
        if self.card.isVisible():
            if self.slide.state() != QPropertyAnimation.State.Running:
                self.card.move(self.corner(self.card))  # the window was resized
            return
        many = sum(r[2] for r in self.lists())
        self.many = many
        if not many:
            self.chip.hide()
            self.badge.hide()
            return
        self.words, self.short = tt("{n} Waiting", n=f"{many:,}"), f"{many:,}"
        self.chip.setText(self.words)
        self.chip.setToolTip(tr("{n} waiting for your yes or no. Press to look.").format(n=f"{many:,}"))
        self.chip.setAccessibleName(self.words)
        self.chip.adjustSize()
        spot = self.chip_spot()
        disc = getattr(self.window, "menu_button", None)
        if spot is None and disc is not None and disc.isVisible():
            self.chip.hide()
            self.badge.setText(f"{many:,}" if many < 100 else "99+")
            self.badge.adjustSize()
            self.badge.setFixedSize(max(18, self.badge.sizeHint().width()), 18)
            corner = disc.mapTo(self.window, QPoint(disc.width(), 0))
            self.badge.move(corner.x() - self.badge.width() + 4, corner.y() - 4)
            self.badge.setToolTip(tr("{n} waiting for your yes or no").format(n=f"{many:,}"))
            self.badge.show()
            self.badge.raise_()
            return
        self.badge.hide()
        self.chip.move(spot if spot is not None else self.corner(self.chip))
        self.chip.show()
        self.chip.raise_()

    def menu_entry(self, popup) -> None:
        """The menu (≡) list's first entry while anything waits: "Waiting for You (3)", then a separator."""
        many = sum(r[2] for r in self.lists())
        if not many:
            return
        first = popup.actions()[0] if popup.actions() else None
        entry = popup.addAction(row_icon("hourglass"),
                                tt("Waiting for You") + f" ({many:,})")
        entry.triggered.connect(self.look)
        if first is not None:
            popup.removeAction(entry)
            popup.insertAction(first, entry)
            popup.insertSeparator(first)

    def look(self) -> None:
        """Open what's waiting: the shared list (Tools › Twitch Extension › Waiting for You) or the one list there is."""
        self.later()
        rows = self.lists()
        own = [r for r in rows if r[3] is not None]
        if own and len(rows) == 1:
            own[0][3]()
            return
        from sprigcast.app.extension_window import open_twitch_extension

        open_twitch_extension(self.window, "waiting")


def attach(window) -> NeedsYouAlert:
    window.needs_you = NeedsYouAlert(window)
    return window.needs_you
