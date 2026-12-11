"""Guest Link card and Co-Stream (user 2026-12-11): two people, two cameras, two screens, one stream.

- GuestLinkCard (Build > + Add > Guest Link): makes the link (MainWindow.start_guest_link), shows it with Copy Link
  and End Link, and a status line read from guest.state() every guest.POLL_S seconds while the card is open (on a
  worker thread: the request can wait up to guest.TIMEOUT_S, never on the window's thread). Closing the card keeps
  the link; End Link ends it.
- CoStreamCard (+ Add > Co-Stream Bloom, or Make Co-Stream Bloom on the Guest Link card): asks where the partner
  is. Here on This PC: their camera, mic and capture card are picked here. Joining by Link: their camera, mic and
  screen come from the guest link. Root's MainWindow.make_co_stream_bloom builds the bloom (both screens on top,
  both cameras below, every box a normal leaf).
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QWidget

from sprigcast.app import pop_look, theme
from sprigcast.app.card import CardDialog, combo, field_label, snug_combo
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

HERE, LINK = "here", "link"
NONE = ""  # "None" in a device pick
SHARES = (("camera", "camera"), ("mic", "mic"), ("screen", "screen"))


def share_words(state: dict[str, Any]) -> str:
    """What the guest shares, as the status line's second half: "Camera, mic and screen." (empty when unknown)."""
    parts = [word for key, word in SHARES if state.get(key)]
    if not parts:
        return ""
    text = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return text[0].upper() + text[1:] + "."


def status_colour(state: str) -> str:
    return {"connected": "#4fd08a", "connecting": "#f0b44a", "failed": "#e5484d", "ended": "#e5484d"}.get(
        state, theme.LABEL)


class _Reader(QObject):
    """guest.state() on a worker thread; read(state dict) back on the card's thread."""

    read = Signal(dict)

    def __init__(self, session, parent: QObject | None = None):
        super().__init__(parent)
        self.session = session
        self._busy = False

    def ask(self) -> None:
        if self._busy or self.session is None:
            return
        self._busy = True
        threading.Thread(target=self._run, name="guest-state", daemon=True).start()

    def _run(self) -> None:
        from sprigcast.app import guest

        try:
            state = guest.state(self.session)
        except Exception as exc:  # noqa: BLE001 (the line says "can't reach", the card stays)
            log.info("guest link: state read failed: %s", exc)
            state = {"state": "unknown", "words": guest.words("unknown")}
        self._busy = False
        self.read.emit(state)


class GuestLinkCard(CardDialog):
    """Send This Link (the link, Copy Link, End Link, the guest's status) and Co-Stream (Make Co-Stream Bloom)."""

    def __init__(self, window, parent: QWidget | None = None):
        super().__init__(tt("Guest Link"), parent or window, width=460)
        self.add_close()
        self.window_ = window
        self.session = None
        self.reader: _Reader | None = None

        send = self.section("Send This Link")
        self.link = QLineEdit()
        self.link.setReadOnly(True)
        self.link.setMinimumHeight(34)
        self.link.setAccessibleName(tt("Guest Link"))
        send.addWidget(self.link)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.copy = pop_look.button("Copy Link", pop_look.PLAIN_PILL)
        self.copy.clicked.connect(self._copy)
        self.end = pop_look.button("End Link", pop_look.REMOVE_PILL)
        self.end.setToolTip(tr("End the link: your guest is told, and their leaf goes"))
        self.end.clicked.connect(self._end)
        self.again = pop_look.button("New Link", pop_look.GO_PILL)
        self.again.clicked.connect(self._start)
        for button in (self.copy, self.end, self.again):
            row.addWidget(button)
        row.addStretch(1)
        send.addLayout(row)
        status = QHBoxLayout()
        status.setSpacing(8)
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        status.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.status = pop_look.text("", pop_look.BODY)
        status.addWidget(self.status, 1)
        send.addLayout(status)
        self.tips = pop_look.text("", pop_look.NOTE)
        self.tips.hide()
        send.addWidget(self.tips)

        co = self.section("Co-Stream")
        co.addWidget(pop_look.text(tr("One bloom with both screens on top and both cameras below. Uses your camera "
                                      "and screen already in this garden."), pop_look.NOTE))
        make = pop_look.button("Make Co-Stream Bloom", pop_look.GO_PILL)
        make.clicked.connect(lambda: QTimer.singleShot(0, self, lambda: ask_co_stream(self.window_, LINK)))
        line = QHBoxLayout()
        line.addWidget(make)
        line.addStretch(1)
        co.addLayout(line)

        self._timer = QTimer(self)
        from sprigcast.app import guest

        self._timer.setInterval(guest.POLL_S * 1000)
        self._timer.timeout.connect(self._ask)
        self.session = getattr(window, "_guest_session", None)
        if self.session is None:
            self._start()
        else:
            self._show_session()

    # the link
    def _start(self) -> None:
        from sprigcast.app import guest

        try:
            self.session = self.window_.start_guest_link()
        except guest.GuestError as exc:
            self.session = None
            self._show_state({"state": "failed", "words": str(exc)})
        except Exception as exc:  # noqa: BLE001 (network: say so, offer New Link)
            log.warning("guest link: couldn't make one: %s", exc)
            self.session = None
            self._show_state({"state": "failed", "words": tr("Couldn't make a link right now. Try again.")})
        self._show_session()

    def _show_session(self) -> None:
        on = self.session is not None
        self.link.setText(self.session.guest_url if on else "")
        self.copy.setEnabled(on)
        self.end.setVisible(on)
        self.again.setVisible(not on)
        if on:
            self.reader = _Reader(self.session, self)
            self.reader.read.connect(self._show_state)
            from sprigcast.app import guest

            self._show_state({"state": "waiting", "words": guest.words("waiting")})
            self._ask()
            if self.isVisible():
                self._timer.start()
        else:
            self._timer.stop()

    def _copy(self) -> None:
        if self.session is not None:
            QGuiApplication.clipboard().setText(self.session.guest_url)
            self.copy.setText(tt("Copied"))
            QTimer.singleShot(1500, self.copy, lambda: self.copy.setText(tt("Copy Link")))

    def _end(self) -> None:
        self.window_.end_guest_link()
        self.session = None
        self.reader = None
        self._show_session()
        from sprigcast.app import guest

        self._show_state({"state": "ended", "words": guest.words("ended")})

    # its status
    def _ask(self) -> None:
        if self.reader is not None:
            self.reader.ask()

    def _show_state(self, state: dict) -> None:
        now = str(state.get("state", "unknown"))
        words = str(state.get("words", ""))
        shares = share_words(state) if now == "connected" else ""
        colour = status_colour(now)
        self.dot.setStyleSheet(f"background: {colour}; border-radius: 5px;")
        if now == "connected":
            self.status.setTextFormat(Qt.TextFormat.RichText)
            ink = theme.ink_on(colour, theme.PANEL)  # 4.5:1 on Morning Canopy too
            self.status.setText(f"<span style='color:{ink}; font-weight:800'>{_html(words)}</span>"
                                + (f" {_html(shares)}" if shares else ""))
        else:
            self.status.setTextFormat(Qt.TextFormat.PlainText)
            self.status.setText(words)
        tips = state.get("tips") or []
        self.tips.setText("\n".join(f"• {t}" for t in tips))
        self.tips.setVisible(bool(tips))
        if now == "ended" and self.session is not None:  # it ended on the server: offer a new one
            self.session = None
            self._show_session()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.session is not None:
            self._timer.start()  # only while the card is open

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def open_guest_link(window) -> GuestLinkCard:
    """Build > + Add > Guest Link: one card, left open beside the app (not modal)."""
    card = getattr(window, "_guest_link_card", None)
    if card is None:
        card = window._guest_link_card = GuestLinkCard(window)
    card.show()
    card.raise_()
    card.activateWindow()
    return card


def camera_names() -> list[str]:
    try:
        from sprigcast.sources import camera

        return [c.name for c in camera.list_cameras()]
    except Exception as exc:  # noqa: BLE001
        log.info("co-stream: couldn't list cameras: %s", exc)
        return []


def mic_names() -> list[str]:
    try:
        from sprigcast.sources import audio

        return [d.name for d in audio.list_audio_devices(False, rescan=False)]
    except Exception as exc:  # noqa: BLE001
        log.info("co-stream: couldn't list mics: %s", exc)
        return []


class CoStreamCard(CardDialog):
    """Where's your partner? Here on This PC (pick their camera, mic, capture card) or Joining by Link."""

    def __init__(self, window, partner: str = HERE, cameras: list[str] | None = None,
                 mics: list[str] | None = None, parent: QWidget | None = None):
        super().__init__(tt("Co-Stream Bloom"), parent or window, width=460)
        self.window_ = window
        self.partner = partner if partner in (HERE, LINK) else HERE
        self.body.addWidget(pop_look.text(tr("Two people, two cameras, two screens, one stream. Every box is a normal "
                                             "leaf: move, resize or hide any of them."), pop_look.NOTE))
        self.body.addWidget(field_label("Partner Is"))
        from sprigcast.app.segmented import Segmented

        self.where = Segmented([(HERE, "Here on This PC"), (LINK, "Joining by Link")], self.partner)
        self.where.picked.connect(self._picked)
        row = QHBoxLayout()
        row.addWidget(self.where)
        row.addStretch(1)
        self.body.addLayout(row)

        cameras = camera_names() if cameras is None else cameras
        mics = mic_names() if mics is None else mics
        from sprigcast.sources.camera import is_capture_card

        self.here_box = here = self.section("Your Partner's Gear")
        self.camera = self._pick(here, "Their Camera", [n for n in cameras if not is_capture_card(n)])
        self.mic = self._pick(here, "Their Mic", mics)
        self.capture = self._pick(here, "Their Capture Card", [n for n in cameras if is_capture_card(n)],
                                  none="None (they play on this PC)")
        self.here_frame = self.here_box.parentWidget()
        self.link_note = pop_look.text(tr("Their camera, mic and screen come from the guest link. Send it from Guest "
                                          "Link; their boxes show once they join."), pop_look.NOTE)
        self.body.addWidget(self.link_note)
        self.error = pop_look.text("", pop_look.NOTE)
        self.error.setStyleSheet(pop_look.NOTE.replace(f"color: {theme.LABEL}", "color: #e5484d"))
        self.error.hide()
        self.body.addWidget(self.error)
        self.make = self.add_buttons("Make")
        self.make.clicked.disconnect()
        self.make.clicked.connect(self._make)
        self._picked(self.partner)

    def _pick(self, box, label: str, names: list[str], none: str = "None"):
        box.addWidget(field_label(label))
        pick = combo()
        pick.addItem(tr(none), NONE)
        for name in names:
            pick.addItem(name, name)
        if names:
            pick.setCurrentIndex(1)
        snug_combo(pick, 200)
        box.addWidget(pick)
        return pick

    def _picked(self, value) -> None:
        self.partner = value if value in (HERE, LINK) else HERE
        here = self.partner == HERE
        self.here_frame.setVisible(here)
        self.link_note.setVisible(not here)
        self.error.hide()

    def choices(self) -> dict[str, Any]:
        if self.partner == LINK:
            return {"partner": LINK}
        return {"partner": HERE, "camera": self.camera.currentData() or None, "mic": self.mic.currentData() or None,
                "capture": self.capture.currentData() or None}

    def _make(self) -> None:
        maker = getattr(self.window_, "make_co_stream_bloom", None)
        if maker is None:
            self._fail(tr("Co-Stream blooms come in the next build."))
            return
        try:
            maker(**self.choices())
        except Exception as exc:  # noqa: BLE001 (costream.CoStreamError / guest.GuestError carry words to show)
            self._fail(str(exc))
            return
        if self.partner == LINK:  # the link the maker made (or the one open): show it to send
            QTimer.singleShot(0, self.window_, lambda: open_guest_link(self.window_))
        self.accept()

    def _fail(self, words: str) -> None:
        self.error.setText(words)
        self.error.show()


def ask_co_stream(window, partner: str = HERE) -> CoStreamCard:
    from sprigcast.app.modal import modal

    card = CoStreamCard(window, partner)
    modal(card)
    return card
