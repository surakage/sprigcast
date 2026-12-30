"""Guest Link card and Co-Stream (user 2026-12-11): two people, two cameras, two screens, one stream.

- GuestLinkCard (Tools → Phone & Guests → Guest Link; user 2026-12-14 "a singular area for menu tools so that it can be easily setup
  there along with a qr code"): makes the link (MainWindow.start_guest_link) and shows it with Copy Link, its QR code
  and End Link. Your Guest says how the call is, read from guest.state() every guest.POLL_S seconds while a link is
  in use (on a worker thread: the request can wait up to guest.TIMEOUT_S, never on the window's thread). A guest who
  opens the link asks to join: Let In or Turn Away here (the card comes up by itself if it was closed). A link with
  nobody on it for guest.IDLE_S turns off and the card says so. Add to This Bloom puts the guest's leaf in the bloom
  open in Build. Add a PNGtuber (user 2026-12-16) gives the guest a PNGtuber that moves only when they talk (Root's
  MainWindow.add_guest_pngtuber) and opens its settings card; after that the button is PNGtuber Settings. Closing the card keeps the link; End Link ends it.
- CoStreamCard (+ Add > Co-Stream Bloom, or Make Co-Stream Bloom on the Guest Link card): asks where the partner
  is. Here on This PC: their camera, mic and capture card are picked here. Joining by Link: their camera, mic and
  screen come from the guest link. Root's MainWindow.make_co_stream_bloom builds the bloom (both screens on top,
  both cameras below, every box a normal leaf).
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from sprigcast.app import pop_look, theme
from sprigcast.app.card import CardDialog, combo, field_label, snug_combo
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

HERE, LINK = "here", "link"
NONE = ""  # "None" in a device pick
SHARES = (("camera", "camera"), ("mic", "mic"), ("screen", "screen"))
QR_SIZE = 168  # the link's QR code on the card, in screen pixels


def share_words(state: dict[str, Any]) -> str:
    """What the guest shares, as the status line's second half: "Camera, mic and screen." (empty when unknown)."""
    parts = [word for key, word in SHARES if state.get(key)]
    if not parts:
        return ""
    text = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    return text[0].upper() + text[1:] + "."


def status_colour(state: str) -> str:
    if theme.colors_in_use == "colorblind":  # (Petal's job set: no green beside red)
        good, wait, bad = theme.ACCENT, theme.WARN, theme.BAD
        return {"connected": good, "connecting": wait, "asking": wait, "no_leaf": wait, "failed": bad, "ended": bad,
                "off": bad}.get(state, theme.LABEL)
    return {"connected": "#4fd08a", "connecting": "#f0b44a", "asking": "#f0b44a", "no_leaf": "#f0b44a", "failed": "#e5484d",
            "ended": "#e5484d", "off": "#e5484d"}.get(state, theme.LABEL)


def _short(session) -> str:
    from sprigcast.app import guest

    return guest.short(str(getattr(session, "room", "") or ""))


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
            log.info("guest link %s: state read failed: %s", _short(self.session), type(exc).__name__)
            state = {"state": "unknown", "words": guest.words("unknown")}
        self._busy = False
        try:
            self.read.emit(state)
        except RuntimeError:  # the card went meanwhile
            pass


class _Doer(QObject):
    """Let In or Turn Away on a worker thread (a request that can wait guest.TIMEOUT_S); done(what, ok) back here."""

    done = Signal(str, bool)

    def run(self, what: str, job: Callable[[], bool]) -> None:
        def work() -> None:
            try:
                ok = bool(job())
            except Exception as exc:  # noqa: BLE001 (the card says it didn't go through)
                log.warning("guest link: %s failed: %s", what, type(exc).__name__)
                ok = False
            try:
                self.done.emit(what, ok)
            except RuntimeError:  # the card went meanwhile
                pass
        threading.Thread(target=work, name=f"guest-{what}", daemon=True).start()


class _Code(QObject):
    """Carries the link's worked-out QR code from the worker back to the card: (its text, its modules)."""

    done = Signal(str, list)


class GuestLinkCard(CardDialog):
    """Send This Link (the link, Copy Link, its QR code, End Link), Your Guest (how the call is, Let In or Turn Away,
    Add to This Bloom) and Co-Stream (Make Co-Stream Bloom)."""

    def __init__(self, window, parent: QWidget | None = None, clock: Callable[[], float] = time.monotonic,
                 start: bool = True):
        super().__init__(tt("Guest Link"), parent or window, width=460)
        self.window_ = window
        self.session = None
        self.reader: _Reader | None = None
        self.clock = clock
        self.lent_to = None  # Phone & Guests' window while its Guest Link page shows this card's parts
        self.quiet = None  # guest.Quiet: this side's clock for a link nobody is on
        self.last_state = ""

        send = self.send_box = self.section("Send This Link")
        self.send_note = pop_look.text(tr("Send your guest this link, or let them scan the code with their phone. "
                                          "They ask to join, and you let them in here."), pop_look.NOTE)
        send.addWidget(self.send_note)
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
        self.end.setToolTip(tr("End the link: your guest is told, and their sprig goes"))
        self.end.clicked.connect(self._end)
        self.again = pop_look.button("New Link", pop_look.GO_PILL)
        self.again.clicked.connect(self._start)
        for button in (self.copy, self.end, self.again):
            row.addWidget(button)
        row.addStretch(1)
        send.addLayout(row)
        self.send_row = row
        self.qr = QLabel()
        self.qr.setObjectName("guestQr")
        self.qr.setStyleSheet("QLabel#guestQr { background: #ffffff; border-radius: 12px; padding: 6px; }")
        self.qr.setFixedSize(QR_SIZE, QR_SIZE)
        self.qr.setAccessibleName(tr("QR code of the guest link"))
        self.qr.hide()
        send.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignHCenter)
        self._qr_text = ""
        # The worker-side helpers have no parent, as in the phone pop-up (phone_camera._Grabbed): a thread may still
        # be using one when the card goes, and a helper deleted with the card under a running thread crashed the app
        # (CI, 2026-12-14). Their queued signals reach the card's own methods, which Qt drops once the card is gone.
        self._qr_in = _Code()
        self._qr_in.done.connect(self._qr_ready, Qt.ConnectionType.QueuedConnection)

        yours = self.yours_box = self.section("Your Guest")
        self.state_said: Callable[[str], None] | None = None  # (Phone & Guests' wide page) told each new state
        status = QHBoxLayout()
        status.setSpacing(8)
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        self.status = pop_look.text("", pop_look.BODY)
        # (Petal) the dot centred on the words' first line, not on their top
        dot_box = QVBoxLayout()
        dot_box.setContentsMargins(0, max(0, (self.status.fontMetrics().height() - 10) // 2 + 1), 0, 0)
        dot_box.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignHCenter)
        dot_box.addStretch(1)
        status.addLayout(dot_box)
        status.addWidget(self.status, 1)
        yours.addLayout(status)
        self.idle_note = pop_look.text("", pop_look.NOTE)
        self.idle_note.hide()
        yours.addWidget(self.idle_note)
        self.tips = pop_look.text("", pop_look.NOTE)
        self.tips.hide()
        yours.addWidget(self.tips)
        self.ask_row = QWidget()
        asking = QHBoxLayout(self.ask_row)
        asking.setContentsMargins(0, 0, 0, 0)
        asking.setSpacing(10)
        self.let_in = pop_look.button("Let In", pop_look.GO_PILL)
        self.let_in.setToolTip(tr("Let your guest in: their camera and mic come into the stream"))
        self.let_in.clicked.connect(lambda: self._answer("admit"))
        self.turn_away = pop_look.button("Turn Away", pop_look.REMOVE_PILL)
        self.turn_away.setToolTip(tr("Not this one: they're told, and the link waits for someone else"))
        self.turn_away.clicked.connect(lambda: self._answer("refuse"))
        asking.addWidget(self.let_in)
        asking.addWidget(self.turn_away)
        asking.addStretch(1)
        self.ask_row.hide()
        yours.addWidget(self.ask_row)
        place = QHBoxLayout()
        self.add_here = pop_look.button("Add to This Bloom", pop_look.GO_PILL)  # (Petal) an Add job: green
        self.add_here.setToolTip(tr("Put your guest's picture in the bloom open in Build too"))
        self.add_here.clicked.connect(self._add_here)
        place.addWidget(self.add_here)
        # (user 2026-12-16 "guest PNGtubers, guest link first") a PNGtuber that talks only when the guest does;
        # once there is one, the same button opens its settings card (their pictures).
        self.tuber = pop_look.button("Add a PNGtuber", pop_look.GO_PILL)
        self.tuber.setToolTip(tr("Give your guest a PNGtuber that moves only when they talk"))
        self.tuber.clicked.connect(self._add_tuber)
        place.addWidget(self.tuber)
        place.addStretch(1)
        yours.addLayout(place)
        self.place_note = pop_look.text("", pop_look.NOTE)
        self.place_note.hide()
        yours.addWidget(self.place_note)
        self._doer = _Doer()
        self._doer.done.connect(self._answered, Qt.ConnectionType.QueuedConnection)

        co = self.co_box = self.section("Co-Stream")
        co.addWidget(pop_look.text(tr("One bloom with both screens on top and both cameras below. Uses your camera "
                                      "and screen already in this garden."), pop_look.NOTE))
        make = pop_look.button("Make Co-Stream Bloom", pop_look.GO_PILL)
        make.clicked.connect(lambda: QTimer.singleShot(0, self, lambda: ask_co_stream(self.window_, LINK)))
        line = QHBoxLayout()
        line.addWidget(make)
        line.addStretch(1)
        co.addLayout(line)
        self.go_flat(("people", "violet"))  # (0.8 flat, Hemlock 12-25)
        self.add_buttons("Done", None, close=True)

        self._timer = QTimer(self)
        from sprigcast.app import guest

        self._timer.setInterval(guest.POLL_S * 1000)
        self._timer.timeout.connect(self._ask)
        self.session = getattr(window, "_guest_session", None)
        if self.session is not None:
            self._show_session()
        elif start:
            self._start()
        else:
            self._wait()

    # the link
    def _wait(self) -> None:
        """No link until New Link is pressed: each one puts a Guest sprig in the bloom on air."""
        self._show_session()
        self._show_state({"state": "off", "words": ""})  # (the box says "No link right now.")

    def _start(self) -> None:
        """A new link. (Dew, build 16: making it held the window 491 ms) asked for on a worker when the window can,
        with "Making a link…" meanwhile; the card fills in when it's back."""
        from sprigcast.app import guest

        soon = getattr(self.window_, "start_guest_link_soon", None)
        if soon is None:
            try:
                made = self.window_.start_guest_link()
            except Exception as exc:  # noqa: BLE001 (said by _made)
                made = exc
            self._made(made)
            return
        if getattr(self, "_making", False):
            return
        self._making = True
        self.again.setEnabled(False)
        self._show_state({"state": "connecting", "words": tr("Making a link…")})
        soon(self._made)

    def _made(self, made) -> None:
        from shiboken6 import isValid

        from sprigcast.app import guest

        if not isValid(self):
            return
        self._making = False
        self.again.setEnabled(True)
        if isinstance(made, guest.GuestError):
            log.info("guest link: none made: %s", made)
            self.session = None
            self._show_state({"state": "failed", "words": str(made)})
        elif isinstance(made, Exception):  # network: say so, offer New Link
            log.warning("guest link: couldn't make one: %s", type(made).__name__)
            self.session = None
            self._show_state({"state": "failed", "words": tr("Couldn't make a link right now. Try again.")})
        else:
            self.session = made
        self._show_session()

    def _show_session(self) -> None:
        on = self.session is not None
        self.link.setText(self.session.guest_url if on else "")
        self.copy.setEnabled(on)
        # (Dew, 0.7 build 5 PC) after End Link, Copy Link still looked pressable beside an empty box: with no link
        # it goes, and the box says there's none
        self.copy.setVisible(on)
        self.link.setPlaceholderText("" if on else tr("No link right now."))
        self.end.setVisible(on)
        self.again.setVisible(not on)
        self.add_here.setVisible(on)
        self._show_tuber()
        self.place_note.hide()
        self.ask_row.hide()
        self._draw_qr(self.session.guest_url if on else "")
        if on:
            from sprigcast.app import guest

            reader = self.reader = _Reader(self.session)
            reader.read.connect(self._reader_said, Qt.ConnectionType.QueuedConnection)
            self.quiet = guest.Quiet(self.clock())
            self.last_state = ""
            self._show_state({"state": "waiting", "words": guest.words("waiting")})
            self._ask()
            self._timer.start()  # while a link is in use, open card or not: a guest may ask to join
        else:
            self._timer.stop()
            self.reader = None
            self.quiet = None
            self.idle_note.hide()
        if self.isVisible() and self.lent_to is None:
            # A link's own buttons came while the card was up: it was as wide as they need only when it opened with one
            QTimer.singleShot(0, self, self._widen_to_fit)

    def _draw_qr(self, text: str) -> None:
        """The link's QR code, worked out on a worker (1.3 s on the window's thread on an AMD E2 laptop), then drawn
        here. The link itself shows at once."""
        self._qr_text = text
        self.qr.clear()
        self.qr.setVisible(bool(text))
        if not text:
            return
        from sprigcast.core import workers
        from sprigcast.core.qr import encode

        carrier = self._qr_in

        def work() -> None:
            modules = encode(text)
            try:
                carrier.done.emit(text, modules)
            except RuntimeError:  # the card closed meanwhile
                pass
        workers.run(work, name="guest link QR code")

    def _reader_said(self, state: dict) -> None:
        # (a read still on its way when the link ended or a new one was made belongs to no link now)
        if self.reader is not None and self.sender() is self.reader:
            self._show_state(state)

    def _qr_ready(self, text: str, modules: list) -> None:
        if text != self._qr_text:
            return  # a newer link meanwhile
        from sprigcast.app.phone_camera import qr_picture

        self.qr.setPixmap(qr_picture(text, self.qr.width() - 12, modules))  # (smaller on a short screen's Guest Link page)

    def _copy(self) -> None:
        if self.session is not None:
            QGuiApplication.clipboard().setText(self.session.guest_url)
            log.info("guest link %s: copied", _short(self.session))
            self.copy.setText(tt("Copied"))
            QTimer.singleShot(1500, self.copy, lambda: self.copy.setText(tt("Copy Link")))

    def _end(self) -> None:
        self.window_.end_guest_link()
        self.session = None
        self._show_session()
        from sprigcast.app import guest

        self._show_state({"state": "ended", "words": guest.words("ended")})

    def _turned_off(self, state: str, why: str) -> None:
        """The link is over without End Link: it turned off (here or on the service) or ended there. Its leaf goes
        too, and the card says why in plain words."""
        from sprigcast.app import guest

        ended = getattr(self.window_, "guest_link_ended", None)
        if ended is not None:
            ended(why)
        self.session = None
        self._show_session()
        self._show_state({"state": state, "words": guest.words(state)})

    # the guest
    def _answer(self, what: str) -> None:
        """Let In ("admit") or Turn Away ("refuse"), on a worker."""
        if self.session is None:
            return
        from sprigcast.app import guest

        session = self.session
        self.let_in.setEnabled(False)
        self.turn_away.setEnabled(False)
        log.info("guest link %s: streamer chose %s", _short(session), "let in" if what == "admit" else "turn away")
        job = guest.admit if what == "admit" else guest.turn_away
        self._doer.run(what, lambda: job(session))

    def _answered(self, what: str, ok: bool) -> None:
        self.let_in.setEnabled(True)
        self.turn_away.setEnabled(True)
        if not ok:
            self.place_note.setText(tr("That didn't go through. Check the internet connection and try again."))
            self.place_note.show()
            return
        self.place_note.hide()
        if what == "refuse":
            self.ask_row.hide()
        self._ask()  # the new state at once

    def _add_here(self) -> None:
        from sprigcast.app import guest

        adder = getattr(self.window_, "add_guest_here", None)
        if adder is None:
            return
        try:
            added = adder()
        except guest.GuestError as exc:
            self.place_note.setText(str(exc))
        else:
            self.session = getattr(self.window_, "_guest_session", self.session)
            self.place_note.setText(tr("Your guest is in this bloom.") if added
                                    else tr("Your guest is already in this bloom."))
        self.place_note.show()

    def _tuber_name(self) -> str | None:
        finder = getattr(self.window_, "guest_pngtuber", None)
        try:
            return finder() if finder is not None else None
        except Exception:  # noqa: BLE001 (no PNGtuber plugin: the button just says Add)
            log.debug("guest link: couldn't look for the guest's PNGtuber", exc_info=True)
            return None

    def _show_tuber(self) -> None:
        """Add a PNGtuber (green, Add's colour) until the guest has one, then PNGtuber Settings (plain)."""
        there = self._tuber_name() is not None
        self.tuber.setVisible(self.session is not None or there)
        self.tuber.setText(tt("PNGtuber Settings") if there else tt("Add a PNGtuber"))
        self.tuber.setStyleSheet(pop_look.PLAIN_PILL if there else pop_look.GO_PILL)
        self.tuber.setToolTip(tr("Pick your guest's PNGtuber pictures") if there
                              else tr("Give your guest a PNGtuber that moves only when they talk"))

    def _tuber_config(self, name: str | None = None, source_id: str | None = None):
        collection = getattr(self.window_, "collection", None)
        if collection is None:
            return None
        return next((c for c in collection.sources if c.id == source_id or (name and c.name == name)), None)

    def _add_tuber(self) -> None:
        from sprigcast.app import guest

        name = self._tuber_name()
        if name is not None:
            config = self._tuber_config(name=name)
        else:
            adder = getattr(self.window_, "add_guest_pngtuber", None)
            if adder is None:
                return
            try:
                source_id = adder()
            except guest.GuestError as exc:
                self.place_note.setText(str(exc))
                self.place_note.show()
                return
            config = self._tuber_config(source_id=source_id)
            self.place_note.setText(tr("Your guest's PNGtuber is in this bloom, beside yours. It moves only when "
                                       "they talk. Pick their pictures next."))
            self.place_note.show()
            self._show_tuber()
        editor = getattr(self.window_, "_edit_source_settings", None)
        if config is not None and editor is not None:
            QTimer.singleShot(0, self, lambda: editor(config))

    # its status
    def _ask(self) -> None:
        if self.reader is not None:
            self.reader.ask()

    def _show_state(self, state: dict) -> None:
        now = str(state.get("state", "unknown"))
        words = str(state.get("words", ""))
        if self.session is not None and now != self.last_state:
            self._log_state(now, state)
        if self.session is not None:
            self._log_details(state)
        self.last_state = now
        if self.session is not None and now in ("ended", "off"):  # it ended on the service: say why, tidy up
            self._turned_off(now, "nobody joined in time" if now == "off" else "it ran out or ended elsewhere")
            return
        if self.session is not None and self.quiet is not None and self.quiet.seen(state, self.clock()):
            from sprigcast.app import guest

            log.info("guest link %s: nobody on it for %d s, turning it off", _short(self.session), guest.IDLE_S)
            self.window_.end_guest_link(why=f"nobody joined for {guest.IDLE_S} s")
            self.session = None
            self._show_session()
            self._show_state({"state": "off", "words": guest.words("off")})
            return
        shares = share_words(state) if now == "connected" else ""
        colour = status_colour(now)
        from sprigcast.app import status_mark

        status_mark.show(self.dot, {"connected": "on", "asking": "watch", "connecting": "watch", "no_leaf": "watch",
                                                  "failed": "bad", "ended": "bad"}.get(now, "off"), colour, 10)
        if now in ("connected", "asking"):
            self.status.setTextFormat(Qt.TextFormat.RichText)
            ink = theme.ink_on(colour, theme.PANEL)  # 4.5:1 on Morning Canopy too
            self.status.setText(f"<span style='color:{ink}; font-weight:800'>{_html(words)}</span>"
                                + (f" {_html(shares)}" if shares else ""))
        else:
            self.status.setTextFormat(Qt.TextFormat.PlainText)
            self.status.setText(words)
        self.dot.setVisible(bool(words))
        self.status.setVisible(bool(words))
        tips = state.get("tips") or []
        self.tips.setText("\n".join(f"• {t}" for t in tips))
        self.tips.setVisible(bool(tips))
        asking = self.session is not None and now == "asking"
        if asking and not self.ask_row.isVisibleTo(self):
            self.let_in.setEnabled(True)
            self.turn_away.setEnabled(True)
        self.ask_row.setVisible(asking)
        if asking and self.lent_to is not None:  # on Phone & Guests' Guest Link page: that page comes up
            self.lent_to.open_page("guest")
            self.lent_to.raise_()
        elif asking and not self.isVisible():  # someone is waiting at the door: bring the card up
            self.show()
            self.raise_()
        self._show_idle()
        if self.state_said is not None:
            self.state_said(now)

    def _show_idle(self) -> None:
        left = self.quiet.left(self.clock()) if self.session is not None and self.quiet is not None else None
        if left is None:
            self.idle_note.hide()
            return
        self.idle_note.setText(tr("Turns off in {value} s if nobody joins.", value=left))
        self.idle_note.show()

    def _log_state(self, now: str, state: dict) -> None:
        """Each step of the call once, as it happens (no names, keys or addresses: logs go into Export report)."""
        room = _short(self.session)
        if now == "connected":
            log.info("guest link %s: connected (camera %s, mic %s, screen %s; %s)", room, *(
                "on" if state.get(k) else "off" for k in ("camera", "mic", "screen")),
                state.get("device") or "device not said")
        elif now == "asking":
            log.info("guest link %s: a guest asks to join (%s)", room, state.get("device") or "device not said")
        elif now == "no_leaf":
            log.warning("guest link %s: the guest is in, but the guest leaf's page isn't on the link (the leaf was "
                        "removed, or its page hasn't loaded yet)", room)
        elif now == "unknown":
            log.info("guest link %s: can't read its state (status %s)", room, state.get("status", "?"))
        elif now == "failed":
            log.warning("guest link %s: the call couldn't connect (network blocks direct calls)", room)
        else:
            log.info("guest link %s: %s", room, now)


    def _log_details(self, state: dict) -> None:
        """What else changed, once each (user 2026-12-15 "update logs to track these much better to find issues
        faster"): the guest leaf's page reaching or leaving the link, and how a call went (the way it connected:
        candidate kinds and protocol, never addresses; or what each side could offer when it failed)."""
        room = _short(self.session)
        seen = getattr(self, "_seen", None)
        if seen is None or seen.get("room") != room:
            seen = self._seen = {"room": room, "host": None, "detail": "", "started": self.clock()}
        host = state.get("host")
        if host is not None and host != seen["host"]:
            after = int(self.clock() - seen["started"])
            if host:
                log.info("guest link %s: the guest leaf's page is on the link (%d s after the link was made)", room,
                         after)
            elif seen["host"] is not None:
                log.info("guest link %s: the guest leaf's page left the link", room)
            else:
                log.info("guest link %s: the guest leaf's page isn't on the link yet", room)
            seen["host"] = host
        detail = str(state.get("detail") or "")
        if detail and detail != seen["detail"]:
            # e.g. "connected: host/srflx udp, 40 ms; pc host 2 srflx 1; guest host 1 srflx 1"
            # (host = same network, srflx = through a router, relay; "none" from a side = it found no way out)
            log.info("guest link %s: call %s", room, detail)
        seen["detail"] = detail


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def open_guest_link(window) -> GuestLinkCard:
    """Tools → Phone & Guests → Guest Link: one card, left open beside the app (not modal). It shows the link in use (one Co-Stream
    made meanwhile too); opened again with none, it makes a new one straight away (user 2026-12-14 "easier way to
    get a link")."""
    card = guest_card(window)
    if card.lent_to is not None:  # on Phone & Guests' Guest Link page now
        card.lent_to.open_page("guest")
        card.lent_to.raise_()
        return card
    card.show()
    card.raise_()
    card.activateWindow()
    return card


def guest_card(window, start: bool = True) -> GuestLinkCard:
    """The one Guest Link card, showing the link in use, or a new link when none is. start False: none is made until
    New Link is pressed (Dew, build 12: looking at Phone & Guests' page made a real link and put a Guest sprig on air)."""
    card = getattr(window, "_guest_link_card", None)
    if card is None:
        card = window._guest_link_card = GuestLinkCard(window, start=start)
    else:
        now = getattr(window, "_guest_session", None)
        if now is not None and getattr(card.session, "room", None) != now.room:
            card.session = now
            card._show_session()
        elif now is None and card.session is None and not card.isVisible():
            if start:
                card._start()
            elif not getattr(card, "_making", False):
                card._wait()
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
                                             "sprig: move, resize or hide any of them."), pop_look.NOTE))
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
        self.link_note = pop_look.text(tr("Their camera, mic and screen come from the guest link. Send it from "
                                          "Tools › Phone & Guests › Guest Link; their boxes show once they join."), pop_look.NOTE)
        self.body.addWidget(self.link_note)
        self.error = pop_look.text("", pop_look.NOTE)
        self.error.setStyleSheet(pop_look.NOTE.replace(f"color: {theme.LABEL}", "color: #e5484d"))
        self.error.hide()
        self.body.addWidget(self.error)
        self.go_flat(("people", "teal"))  # (0.8 flat, Hemlock 12-25)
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
