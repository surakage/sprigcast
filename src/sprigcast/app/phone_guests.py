"""Tools › Phone & Guests (0.7 batch 2, user OK 2026-12-22): the phone and guest windows in one, with a rail like
Settings and Sound.

- Your Phones: each paired phone on its own card, connected or when it was last seen (with its battery while the
  app says it), Forget, and the Companion app's Camera From Anywhere switch. Used In lists the garden's Phone
  leaves and the bloom each shows in.
- Add a Phone: Phone Companion's pairing (its QR code and one-time code, the Turn On button, firewall notes), as
  it was (app/phone_chat_window.py). The code only runs while this page shows.
- Guest Link: the Guest Link card (app/co_stream_card.GuestLinkCard), lent to this page while the window is
  open and handed back when it closes: the link and its call keep going, and a guest asking to join brings the
  card up by itself as before.

Only what's real is shown: no switch for something the PC can't change (the phone keeps its own log and USB
choices)."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.rail_window import RULE, RailWindow
from sprigcast.core.lang import label_case, tr, tt

LOOK_MS = 1000  # who's connected, each switch, the battery: looked at once a second while Your Phones shows
TILE = 40
SMALL_QR = 150  # the guest link's QR code on a short screen


WIDE_FROM = 1100  # (Petal big-guest, user OK 12-25) the window's width that takes Guest Link's two panes
STEPS = (("Send the Link", "They open it on a phone or a computer. No account, nothing to install."),
         ("They Ask to Join", "Their name shows up here with Let In and Turn Away."),
         ("You Let Them In", "Their camera and mic arrive as a Guest sprig you can place in any bloom."))


class CoStreamPicture(QWidget):
    """(Petal big-guest) the Co-Stream bloom's layout, drawn on the well shade: both screens on top, both cameras
    below. Painted from plain fills, nothing loaded."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMinimumSize(280, 180)
        self.setAccessibleName(tr("Co-Stream layout: both screens on top, both cameras below"))

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QFont, QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        well = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(theme.PANE_LINE), 1))
        p.setBrush(QColor(theme.BG))
        p.drawRoundedRect(well, 12, 12)
        inside = well.adjusted(14, 14, -14, -14)
        gap = 10
        w = (inside.width() - gap) / 2
        top_h = (inside.height() - gap) * 0.56
        font = QFont(self.font())
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        boxes = ((0, 0, top_h, "Your Screen", theme.RAISED), (1, 0, top_h, "Guest's Screen", theme.RAISED),
                 (0, top_h + gap, inside.height() - top_h - gap, "Your Camera", theme.PANEL),
                 (1, top_h + gap, inside.height() - top_h - gap, "Guest's Camera", theme.PANEL))
        for col, y, h, words, fill in boxes:
            box = QRectF(inside.x() + col * (w + gap), inside.y() + y, w, h)
            p.setPen(QPen(QColor(theme.PANE_LINE), 1))
            p.setBrush(QColor(fill))
            p.drawRoundedRect(box, 8, 8)
            p.setPen(QColor(theme.TEXT_BRIGHT))
            p.drawText(box, int(Qt.AlignmentFlag.AlignCenter) | int(Qt.TextFlag.TextWordWrap), tt(words))
        p.end()


def _steps(parent: QWidget) -> QWidget:
    """Your Guest while nobody is on the link: the three steps, numbered, sharing the height."""
    box = QWidget(parent)
    col = QVBoxLayout(box)
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(0)
    for at, (title, words) in enumerate(STEPS, 1):
        line = QFrame(box)
        line.setObjectName("guestStep")
        top = f" border-top: 1px solid {theme.PANE_LINE};" if at > 1 else ""  # (Petal) the bar's own line is the first
        line.setStyleSheet(f"QFrame#guestStep {{ background: transparent; border: none;{top} }}"
                           " QLabel { background: transparent; }")
        row = QHBoxLayout(line)
        row.setContentsMargins(0, 10, 0, 10)
        row.setSpacing(14)
        number = QLabel(str(at), line)
        number.setFixedSize(28, 28)
        number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        number.setStyleSheet(f"color: {theme.ACCENT}; border: 2px solid {theme.ACCENT}; border-radius: 14px;"
                             " font-weight: 800; background: transparent;")
        words_col = QVBoxLayout()
        words_col.setSpacing(2)
        head = QLabel(tt(title), line)
        head.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800;")
        note = QLabel(tr(words), line)
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px;")
        words_col.addWidget(head)
        words_col.addWidget(note)
        row.addWidget(number, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(words_col, 1)
        col.addWidget(line, 1)
    return box


def _lent(inner: QWidget) -> QWidget:
    """A pop-up's cards on a page: the page's own edges, no pop-up padding."""
    inner.layout().setContentsMargins(0, 0, 0, 0)
    return inner


class PhoneGuestsWindow(RailWindow):
    TITLE = "Phone & Guests"
    ICON = "phone"
    PAGES = (("phones", "Your Phones", "phone"), ("add", "Add a Phone", "add"), RULE,
             ("guest", "Guest Link", "link"))
    EDGE_PAGES = frozenset({"phones", "add", "guest"})  # (0.8 flat, Hemlock 12-25) bars to the pane's edges
    SIZE = (1180, 760)

    def __init__(self, window, page: str = "", parent: QWidget | None = None, lan_address=None):
        self.window_ = window
        self._lan_address = lan_address
        self._pairer = None
        self._guest_card = None
        self._guest_body = None
        self._shown_phones: tuple | None = None
        if not page:
            page = "phones" if self.pairer.phones() else "add"
        super().__init__(page, parent or window)
        self._look = QTimer(self, interval=LOOK_MS)
        self._look.timeout.connect(self._look_again)

    # Phone Companion's pairing, kept as the one place phones are paired and removed ----------------------------

    @property
    def pairer(self):
        if self._pairer is None:
            from sprigcast.app.phone_chat_window import PhoneChatWindow

            self._pairer = PhoneChatWindow(self.window_, lan_address=self._lan_address)
        return self._pairer

    def _stop_code(self) -> None:
        """No code works while none shows."""
        pairer = self._pairer
        if pairer is None or pairer.on_card.isHidden():
            return
        pairer._timer.stop()
        if pairer.pairing is not None:
            pairer.pairing.cancel()
        pairer.on_card.hide()

    # Your Phones ----------------------------------------------------------------------------------------------

    def page_phones(self) -> QWidget:
        from sprigcast.app.rail_window import edge_page

        scroll, self._phones_page = edge_page()  # (0.8 flat, Petal set 5) bars and rows to the pane's edges
        self._fill_phones()
        return scroll

    def _signature(self) -> tuple:
        pairer = self.pairer
        return (pairer._signature(), tuple(self._battery(d) for d in pairer.phones()), self._leaves_line())

    def _battery(self, device) -> str:
        from sprigcast.app import phone_camera

        if not device.feeds or phone_camera._server is None:
            return ""
        return phone_camera._server.battery_words(device.feeds)

    def _phone_leaves(self) -> list:
        from sprigcast.app.phone_camera import is_phone

        sources = getattr(getattr(self.window_, "collection", None), "sources", None) or []
        return [s for s in sources if is_phone(s)]

    def _leaves_line(self) -> tuple:
        return tuple((s.id, s.name) for s in self._phone_leaves())

    def _fill_phones(self) -> None:
        from sprigcast.app.empty import EmptyState

        box = self._phones_page.layout()
        while box.count():
            item = box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._shown_phones = self._signature()
        here = self.pairer._here()
        phones = sorted(self.pairer.phones(), key=lambda d: d.key not in here)  # connected ones first
        # (0.8 flat, Petal set 5) a tinted bar with the paired count, a flat row a phone over a hairline
        from sprigcast.app import card as card_parts
        from sprigcast.app.rail_window import bar_note

        card, inside = card_parts.flat_section("Your Phones", spacing=0, margins=(0, 0, 0, 0))
        card.bar.setStyleSheet(card.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        if phones:
            line = card_parts.flat_bar_row(card)
            line.addStretch(1)
            line.addWidget(bar_note(tr("{n} Paired", n=len(phones))))
        for device in phones:
            inside.addWidget(self._phone_card(device, device.key in here))
        box.addWidget(card)
        if not phones:
            empty = QWidget()
            pad = QVBoxLayout(empty)
            pad.setContentsMargins(24, 12, 20, 12)
            pad.addWidget(EmptyState("No phones yet. Pair one and it comes back by itself after that.",
                                     "+ " + tt("Add a Phone"), lambda: self.open_page("add"), green=True))
            inside.addWidget(empty)
        box.addWidget(self._used_in_card(bool(phones)))
        box.addStretch(1)

    def _phone_card(self, device, connected: bool) -> QFrame:
        from sprigcast.app.connections_page import last_seen
        from sprigcast.app.phone_chat_window import PHONE_NAMES

        card = QFrame()
        card.setObjectName("phoneCard")
        card.setStyleSheet(f"QFrame#phoneCard {{ background: transparent; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        box = QVBoxLayout(card)
        box.setContentsMargins(24, 10, 20, 10)
        box.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(14)
        tile = QLabel()
        tile.setPixmap(icons.tile_icon("phone", size=TILE).pixmap(QSize(TILE, TILE)))
        tile.setStyleSheet("background: transparent;")
        top.addWidget(tile, 0, Qt.AlignmentFlag.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(2)
        name = QLabel(tr(PHONE_NAMES[device.name]))
        font = name.font()
        font.setPixelSize(15)
        font.setWeight(font.Weight.Black)
        name.setFont(font)
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        battery = self._battery(device) if connected else ""
        state = (tr("Connected") + (f" · {battery}" if battery else "")) if connected \
            else last_seen(getattr(device, "last_seen", "")) or tr("Not Connected")
        status = QLabel("● " + label_case(state))
        status.setObjectName("phoneStatus")
        colour = theme.ink_on(theme.ACCENT, theme.PANEL) if connected else theme.MUTED
        status.setStyleSheet(f"color: {colour}; background: transparent; font-weight: 800;")
        words.addWidget(name)
        words.addWidget(status)
        top.addLayout(words, 1)
        forget = QPushButton(tt("Forget"))
        forget.setObjectName("forgetPhone")
        forget.setStyleSheet(theme.REMOVE_PILL)
        forget.setCursor(Qt.CursorShape.PointingHandCursor)
        forget.setAutoDefault(False)
        forget.setToolTip(tr("It can't connect any more (connect it again to bring it back)"))
        forget.clicked.connect(lambda _=False, d=device.id: self._forget(d))
        top.addWidget(forget, 0, Qt.AlignmentFlag.AlignVCenter)
        box.addLayout(top)
        if PHONE_NAMES[device.name] == "Companion App":
            box.addWidget(self._away_row(device, connected))
        else:  # the phone's browser page: chat only
            note = QLabel(tr("Chat only. For its camera or screen, use the Companion app."))
            note.setWordWrap(True)
            note.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
            note.setIndent(0)
            note.setContentsMargins(TILE + 14, 0, 0, 0)  # (Petal 420) on the name's edge
            box.addWidget(note)
        return card

    def _away_row(self, device, connected: bool) -> QWidget:
        """Camera From Anywhere, as in Phone Companion and the app's Camera tab (user 2026-12-22)."""
        from sprigcast.app import phone_away
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.settings_parts import SetRow

        pairer = self.pairer
        leaf = pairer.leaf_of(device) if pairer._camera_leaves() else None
        state = pairer._away_state(leaf) if leaf is not None else phone_away.OFF
        code = leaf.settings["phone"] if leaf is not None else ""
        if state == phone_away.OFF or connected:
            pairer._unfinished.discard(code)
        if leaf is None:
            words = tr("Add a Phone Camera sprig and pick it in the app's Camera tab once, then switch this on.")
        elif state == phone_away.OFF:
            words = tr("Send this phone's camera to “{leaf}” over mobile data or any Wi-Fi.", leaf=leaf.name)
        elif code in pairer._unfinished:
            words = tr("Open the app on your home Wi-Fi once to finish.")
        else:
            words = f"{leaf.name}: {phone_away.state_words(state)}"
        switch = Switch()
        switch.setChecked(state != phone_away.OFF)
        switch.setEnabled(leaf is not None)
        switch.setCursor(Qt.CursorShape.PointingHandCursor)
        switch.toggled.connect(lambda on, c=code, here=connected: self._set_away(c, on, here))
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        col = QVBoxLayout(holder)
        col.setContentsMargins(TILE + 14, 0, 0, 0)  # (Petal set 5) the phone's option sits under its name
        col.setSpacing(2)
        row = SetRow("Camera From Anywhere", switch, words)
        row.setStyleSheet("#setRow { background: transparent; border: none; }")  # (inside the phone's row: no line)
        row.setMinimumHeight(0)
        m = row.layout().contentsMargins()
        row.layout().setContentsMargins(0, m.top(), 0, m.bottom())  # (Petal 420) on the name's edge
        row.label.setIndent(0)
        col.addWidget(row)
        note = QLabel(words)
        note.setObjectName("awayNote")
        note.setWordWrap(True)
        note.setStyleSheet(theme.MUTED_STYLE + "; background: transparent; padding-left: 0px;")
        note.setIndent(0)
        col.addWidget(note)
        return holder

    def _set_away(self, code: str, on: bool, connected: bool) -> None:
        self.pairer._set_away(code, on, connected)
        QTimer.singleShot(0, self, self._look_again)

    def _forget(self, device_id: str) -> None:
        self.pairer._remove(device_id)
        QTimer.singleShot(0, self, self._fill_phones)  # (not under the button's own click)

    def _used_in_card(self, line_over: bool = True) -> QWidget:
        """The garden's Phone leaves, each with the bloom it shows in: a tinted bar, the chips on the well."""
        from sprigcast.app import card as card_parts
        from sprigcast.app.live_panel import FlowLayout
        from sprigcast.app.phone_camera import blooms_of, phone_kind

        card, box = card_parts.flat_section("Used In", spacing=8, margins=(24, 12, 20, 14))
        if line_over:  # (the last phone row draws the line over it)
            card.bar.setStyleSheet(card.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        card.setObjectName("usedIn")
        card.setStyleSheet(f"#usedIn {{ background: {theme.BG}; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        leaves = self._phone_leaves()
        if not leaves:
            note = QLabel(tr("No Phone sprigs yet. In Build, + Add › Phone puts your phone's camera or screen in a "
                             "bloom."))
            note.setWordWrap(True)
            note.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
            box.addWidget(note)
            return card
        blooms = blooms_of(self.window_.collection, [s.id for s in leaves])
        chips = QWidget()
        chips.setStyleSheet("background: transparent;")
        flow = FlowLayout(chips, spacing=10)
        flow.setContentsMargins(0, 0, 0, 0)
        for leaf in leaves:
            chip = QLabel()
            chip.setObjectName("usedChip")
            kind = "screen" if phone_kind(leaf.settings) == "screen" else "camera"
            where = blooms.get(leaf.id)
            chip.setText(leaf.name + (f" · {where}" if where else " · " + tr("Not in a Bloom")))
            chip.setToolTip(tr("Phone Screen") if kind == "screen" else tr("Phone Camera"))
            chip.setStyleSheet(f"QLabel#usedChip {{ background: {theme.RAISED}; border: 1px solid "
                               f"{theme.SECTION_EDGE}; border-radius: 12px; padding: 7px 14px; "
                               f"color: {theme.TEXT_BRIGHT}; }}")
            flow.addWidget(chip)
        box.addWidget(chips)
        return card

    def _look_again(self) -> None:
        if self.current_page() != "phones" or "phones" not in self._built:
            return
        if self._signature() != self._shown_phones:
            self._fill_phones()

    # Add a Phone ----------------------------------------------------------------------------------------------

    def page_add(self) -> QWidget:
        from sprigcast.app.settings_window import _page, _scrolled

        pairer = self.pairer
        if not pairer._flat:
            pairer.go_flat(None)  # (0.8 flat, Hemlock 12-25) its cards tinted bars over flat rows
        inner = pairer._scroll.takeWidget()  # Phone Companion's cards, on this page now
        inner.removeEventFilter(pairer._scroll)
        pairer.heading.hide()
        if getattr(pairer, "_cross", None) is not None:
            pairer._cross.hide()
        pairer.phones_card.hide()  # (Your Phones has them)
        pairer.add_phone.hide()
        pairer.another.setText(tt("Pair Another Phone"))
        for i, words in enumerate((pairer.intro, pairer.get_app)):  # (Petal) inside the top of the card
            pairer.body.removeWidget(words)
            pairer.on_frame.insertWidget(i + 1, words)  # (under the card's title)
        return _scrolled(_page(_lent(inner), stretch=True))

    # Guest Link -----------------------------------------------------------------------------------------------

    def page_guest(self) -> QWidget:
        from sprigcast.app import co_stream_card
        from sprigcast.app.settings_window import _page, _scrolled

        card = self._guest_card = co_stream_card.guest_card(self.window_, start=False)
        card.hide()
        card.lent_to = self
        inner = self._guest_body = card._scroll.takeWidget()
        self._guest_margins = inner.layout().getContentsMargins()
        inner.removeEventFilter(card._scroll)
        if self._short_screen():  # (Petal) Your Guest's buttons stay in view on a 768 px screen
            card.qr.setFixedSize(SMALL_QR, SMALL_QR)
            if card.qr.pixmap() is not None and not card.qr.pixmap().isNull():
                card._draw_qr(getattr(card, "_qr_text", ""))
        card.heading.hide()
        if getattr(card, "_cross", None) is not None:
            card._cross.hide()
        if self.width() >= WIDE_FROM:
            return _scrolled(_page(self._two_panes(card, _lent(inner)), stretch=False))
        return _scrolled(_page(_lent(inner), stretch=True))

    def _two_panes(self, card, inner: QWidget) -> QWidget:
        """(Petal big-guest, user OK 12-25 "looks good") a wide window: Send This Link (the code beside the link) and
        Your Guest (the three steps while nobody is on it) on the left, Co-Stream with its layout on the right."""
        body = inner.layout()
        co = card.co_box.parentWidget()
        self._wide = {"co_at": body.indexOf(co)}
        body.removeWidget(co)
        send = card.send_box
        for widget in (card.send_note, card.link, card.qr):
            send.removeWidget(widget)
        send.removeItem(card.send_row)
        side = QHBoxLayout()
        side.setSpacing(20)
        side.addWidget(card.qr, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(10)
        words.addWidget(card.send_note)
        words.addWidget(card.link)
        words.addLayout(card.send_row)
        words.addStretch(1)
        side.addLayout(words, 1)
        send.addLayout(side)
        steps = _steps(inner)
        card.yours_box.insertWidget(1, steps, 12)
        card.yours_box.addStretch(1)  # with the steps put away (a guest asking), the room goes under the buttons
        body.setStretch(body.indexOf(card.yours_box.parentWidget()), 1)
        yours = card.yours_box.parentWidget()
        yours.setSizePolicy(yours.sizePolicy().horizontalPolicy(), QSizePolicy.Policy.Expanding)  # the steps share it
        picture = CoStreamPicture(co)
        card.co_box.insertWidget(card.co_box.count() - 1, picture, 1)  # under its words, over Make Co-Stream Bloom
        self._wide.update(side=side, words=words, steps=steps, picture=picture)

        from sprigcast.app import pop_look

        def told(now: str) -> None:
            steps.setVisible(now in ("", "waiting", "off", "unknown"))  # nobody on the link yet
            # (Petal) while a guest asks, Let In is the one step: the two Adds go plain beside it
            look = pop_look.PLAIN_PILL if now == "asking" else pop_look.GO_PILL
            for button in (card.add_here, card.tuber):
                if button is card.tuber and card._tuber_name() is not None:
                    continue  # (PNGtuber Settings is already plain)
                if button.property("pillLook") != look:
                    button.setProperty("pillLook", look)
                    button.setStyleSheet(look)
        card.state_said = told
        told(card.last_state)
        pane = QWidget()
        row = QHBoxLayout(pane)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(inner, 1)
        line = QFrame(pane)
        line.setFixedWidth(1)
        line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        row.addWidget(line)
        right = QWidget(pane)
        right_col = QVBoxLayout(right)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.addWidget(co, 1)
        row.addWidget(right, 1)
        return pane

    def _narrow_again(self, card, inner: QWidget) -> None:
        """Give the card its own one-column shape back (it shows as a pop-up later)."""
        wide = getattr(self, "_wide", None)
        if not wide:
            return
        self._wide = None
        card.state_said = None
        from sprigcast.app import pop_look

        card.add_here.setProperty("pillLook", None)
        card.add_here.setStyleSheet(pop_look.GO_PILL)
        card.tuber.setProperty("pillLook", None)
        card._show_tuber()
        side, words = wide["side"], wide["words"]
        for widget in (card.qr, card.send_note, card.link):
            side.removeWidget(widget)
            words.removeWidget(widget)
        words.removeItem(card.send_row)
        card.send_box.removeItem(side)
        card.send_box.addWidget(card.send_note)
        card.send_box.addWidget(card.link)
        card.send_box.addLayout(card.send_row)
        card.send_box.addWidget(card.qr, 0, Qt.AlignmentFlag.AlignHCenter)
        last = card.yours_box.itemAt(card.yours_box.count() - 1)
        if last is not None and last.spacerItem() is not None:
            card.yours_box.removeItem(last)
        for extra in (wide["steps"], wide["picture"]):
            extra.hide()
            extra.deleteLater()
        inner.layout().setStretch(inner.layout().indexOf(card.yours_box.parentWidget()), 0)
        co = card.co_box.parentWidget()
        inner.layout().insertWidget(max(0, wide["co_at"]), co)

    def _short_screen(self) -> bool:
        screen = self.screen()
        return screen is not None and screen.availableGeometry().height() < 900

    def _give_guest_back(self) -> None:
        from shiboken6 import isValid

        card, inner = self._guest_card, self._guest_body
        self._guest_card = self._guest_body = None
        if card is None or not isValid(card):
            return
        card.lent_to = None
        from sprigcast.app.co_stream_card import QR_SIZE

        if card.qr.width() != QR_SIZE:
            card.qr.setFixedSize(QR_SIZE, QR_SIZE)
            card._draw_qr(getattr(card, "_qr_text", ""))
        if inner is not None and isValid(inner):
            self._narrow_again(card, inner)
            inner.layout().setContentsMargins(*self._guest_margins)
            card._scroll.setWidget(inner)
        card.heading.show()
        if getattr(card, "_cross", None) is not None:
            card._cross.show()

    # The window -----------------------------------------------------------------------------------------------

    def page_shown(self, key: str) -> None:
        if key == "add":
            pairer = self.pairer
            if pairer.on_card.isHidden() and pairer.joined_card.isHidden() and pairer.off_card.isHidden():
                pairer._add_another()  # a fresh code, only now
        else:
            self._stop_code()
            if self._pairer is not None:
                self._pairer.joined_card.hide()
        if key == "phones":
            self._look_again()
            self._look.start()
        else:
            self._look.stop()

    def done(self, result: int) -> None:
        self._look.stop()
        self._give_guest_back()
        if self._pairer is not None:
            self._pairer._closed()  # the code on screen stops working with the window
            self._pairer.deleteLater()
            self._pairer = None
        super().done(result)


def open_phone_guests(window, page: str = "") -> PhoneGuestsWindow:
    """From Tools › Phone & Guests (page "" opens Your Phones, or Add a Phone while none is paired)."""
    from sprigcast.app.modal import modal

    card = PhoneGuestsWindow(window, page)
    modal(card)
    return card
