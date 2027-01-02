"""Tools → Twitch Extension (and the same card in Settings → Connections): pair the SprigCast Twitch extension
(extension_link), no plugin needed. The extension's setup page on Twitch sends streamers to Tools → Twitch Extension.

Not paired: the 6-letter code from the extension's setup page on Twitch, and Connect. Paired: what viewers see, and
Disconnect. Chat Walkers' own Twitch Extension card pairs the same link; whichever is used, both show it paired.

The window also has Viewer Requests (the list viewers spend Chat Bot points on, viewer_requests) and Waiting for You:
each request and Critter Memes' meme, with Yes and No (No gives the points back).
"""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy,
                               QVBoxLayout, QWidget)

from sprigcast import acorn_extras, extension_link, viewer_requests
from sprigcast.app import theme
from sprigcast.app.badged import BadgedGroup
from sprigcast.app.card import SAVE_PILL, CardDialog
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

WAIT_MS = 300  # Connect takes a moment: the card looks again this often
WAIT_S = 15.0  # and gives up looking after this long (the link says why on its own)
# Yes beside No: the same small pill as Remove's, in Save's green
YES_PILL = ("QPushButton { border-radius: 15px; padding: 5px 16px; min-height: 20px; font-weight: 800; }"
            + theme.SAVE_COLORS)
PLAIN = ("connected", "not connected: get a code from the extension's setup page")  # said by the badge alone


def _pill(text: str, style: str | None = None) -> QPushButton:
    button = QPushButton(tt(text))
    button.setStyleSheet(style or theme.PILL_STYLE)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setMinimumWidth(78)
    return button


def status_words() -> tuple[bool, str]:
    """(paired, a line to show or "") from the link: a plain "connected" or "not connected" goes in the badge only."""
    link = extension_link.LINK
    link.auth()  # the saved key, read once a run: paired shows as paired off air too
    status = link.status
    return status.startswith("connected"), "" if status in PLAIN else status[:1].upper() + status[1:]


class ExtensionLink:
    """What pairing does, for a card with `code`, `connect_button`, `disconnect_button` and refresh()."""

    def start_link(self) -> None:
        self.code.returnPressed.connect(self._connect)
        self.connect_button.clicked.connect(self._connect)
        self.disconnect_button.clicked.connect(self._disconnect)
        self._wait = QTimer(self, interval=WAIT_MS)
        self._wait.timeout.connect(self._waited)
        self._until = 0.0
        self.refresh()

    def _connect(self) -> None:
        extension_link.LINK.pair(self.code.text())
        self._until = time.monotonic() + WAIT_S
        self.refresh()
        self._wait.start()

    def _waited(self) -> None:
        if extension_link.LINK.status.startswith("connecting") and time.monotonic() < self._until:
            return
        self._wait.stop()
        if extension_link.LINK.status == "connected":
            self.code.clear()
        self.refresh()

    def _disconnect(self) -> None:
        extension_link.LINK.forget()
        self.refresh()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()  # paired in Chat Walkers' card meanwhile, or the helper said something new


class ExtensionCard(ExtensionLink, BadgedGroup):
    def __init__(self, parent: QWidget | None = None):
        BadgedGroup.__init__(self, tt("Twitch extension"), "", theme.SELECT_TEXT, parent, chip=True)
        box = QVBoxLayout(self)
        box.setSpacing(12)
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.about.setObjectName("setRowHint")  # (Soft Panels, Petal) the row's hint: muted, on the title's edge
        self.about.setStyleSheet(f"color: {theme.MUTED}; background: transparent; padding-left: 2px;")
        box.addWidget(self.about)

        self.code_row = QWidget()
        row = QHBoxLayout(self.code_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.code = QLineEdit()
        self.code.setPlaceholderText(tr("6-letter code"))  # (Lichen, build 19: the long one was cut; the card says where it comes from)
        self.code.setAccessibleName(tr("Twitch extension code"))
        self.code.setMaxLength(12)  # "K7M-2QX" and spaces are fine: the link keeps the letters
        row.addWidget(self.code, 1)
        self.connect_button = _pill("Connect", theme.PILL_STYLE + theme.SAVE_COLORS)  # (Petal 12-23) a connect job: green
        self.connect_button.setToolTip(tr("Pair SprigCast with the extension on your channel"))
        row.addWidget(self.connect_button)
        box.addWidget(self.code_row)

        self.disconnect_button = _pill("Disconnect", theme.REMOVE_PILL)
        self.disconnect_button.setToolTip(tr("The extension shows nothing new until you connect again"))
        self.disconnect_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)  # its own width
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.line = QLabel()
        self.line.setWordWrap(True)
        self.line.setStyleSheet(f"color: {theme.WARN}")
        bottom.addWidget(self.line, 1)
        bottom.addStretch(0)  # with no line shown, Disconnect still keeps to the right at its own width
        bottom.addWidget(self.disconnect_button, 0, Qt.AlignmentFlag.AlignTop)
        box.addLayout(bottom)

        self.start_link()

    def refresh(self) -> None:
        paired, line = status_words()
        self.badge.set_on(paired)
        self.set_badge("Connected" if paired else "Not Connected")
        self.about.setText(tr(
            "While you're live, viewers see your leaderboards, Chat Bot points and commands in the SprigCast"
            " extension on Twitch." if paired else
            "Show viewers your leaderboards, Chat Bot points and commands on Twitch: add the SprigCast extension"
            " to your channel, get a code on its setup page, type it here and press Connect."))
        self.code_row.setVisible(not paired)
        self.disconnect_button.setVisible(paired)
        self.line.setText(tr(line))
        self.line.setVisible(bool(line))


def request_lines(cards: list[tuple[str, str]]) -> str:
    """The typed list written back from the cards ("name, price" a line), in the file as before (user 2027-01-02:
    "Yes to all", Petal's picks part 4). No price keeps the line as it was (a name alone); a name that ends in a
    number gets ", 0" so it isn't read back as its own price."""
    out = []
    for name, price in cards:
        name = " ".join(str(name).split())
        if not name:
            continue
        digits = "".join(ch for ch in str(price) if ch.isdigit())
        if digits:
            out.append(f"{name}, {int(digits)}")
        elif viewer_requests.parse(name)[0]["name"] != name[:60]:
            out.append(f"{name}, 0")
        else:
            out.append(name)
    return "\n".join(out)


def request_cards(text: str) -> list[tuple[str, str]]:
    """The typed list as cards: (name, price as typed, or "" for a line with no price, which is free). Nothing is
    dropped, not even a line the old list would have read twice."""
    out = []
    for line in str(text or "").splitlines():
        if not line.strip():
            continue
        name, cost = viewer_requests.split_line(line)
        out.append((name[:60], "" if cost is None else str(cost)))
    return out[:viewer_requests.LIST_MOST]


def _green_add() -> QPushButton:
    """The green "+ Add" of Petal's list pages (as Commands' empty page has it)."""
    add = QPushButton(tt("+ Add"))
    add.setStyleSheet(theme.button_style(15, "0px 16px") + theme.SAVE_COLORS
                      + "QPushButton { min-height: 30px; max-height: 30px; font-weight: 800; }")
    add.setFixedHeight(32)
    add.setAccessibleName(tt("Add a Request"))
    add.setCursor(Qt.CursorShape.PointingHandCursor)
    add.setAutoDefault(False)
    return add


class RequestTile(QFrame):
    """One request: its name, its price (typed) with your points' name after it, and a bin."""

    def __init__(self, name: str, price: str, unit: str, changed, remove, parent: QWidget | None = None):
        from PySide6.QtGui import QIntValidator

        from sprigcast.app.step_controls import bin_button

        super().__init__(parent)
        self.setObjectName("requestTile")
        self.setStyleSheet(f"#requestTile {{ background: {theme.CARD}; border: 1px solid {theme.PANE_LINE};"
                           " border-radius: 12px; }")
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 10, 10, 10)
        box.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.name = QLineEdit(name)
        self.name.setMaxLength(60)
        self.name.setAccessibleName(tr("Request"))
        self.name.setPlaceholderText(tr("Sing a song"))
        self.name.setCursorPosition(0)  # a long name shows its start, not its end
        self.name.textChanged.connect(self._mark)
        self.name.textChanged.connect(changed)
        top.addWidget(self.name, 1)
        self.bin = bin_button()
        self.bin.clicked.connect(lambda: remove(self))
        top.addWidget(self.bin, 0, Qt.AlignmentFlag.AlignVCenter)
        box.addLayout(top)
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(QLabel(tt("Price")), 1)
        self.price = QLineEdit(f"{int(price):,}" if price else "")
        self.price.setValidator(QIntValidator(0, 10_000_000, self.price))
        self.price.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.price.setFixedWidth(84)
        self.price.setAccessibleName(tr("Price"))
        self.price.setPlaceholderText(tt("Free"))  # (the placeholder's quiet colour)
        self.price.textChanged.connect(changed)
        self.price.editingFinished.connect(self._tidy)
        line.addWidget(self.price)
        self.unit = QLabel(unit)
        self.unit.setStyleSheet(f"color: {theme.LABEL};")
        line.addWidget(self.unit)
        box.addLayout(line)
        self._mark()

    def _tidy(self) -> None:
        digits = self.price_digits()
        if digits:
            self.price.blockSignals(True)
            self.price.setText(f"{int(digits):,}")
            self.price.blockSignals(False)

    def price_digits(self) -> str:
        return "".join(ch for ch in self.price.text() if ch.isdigit())

    def _mark(self) -> None:
        """(Petal) no price is free, as the typed list always was; a card with no name can't be saved, so its name box
        is outlined in red until it has one (or the card is removed)."""
        self.name.setStyleSheet(f"QLineEdit {{ border: 2px solid {theme.BAD}; }}" if self.nameless() else "")

    def nameless(self) -> bool:
        return not self.name.text().strip()

    def value(self) -> tuple[str, str]:
        return self.name.text(), self.price_digits()


class RequestsCard(BadgedGroup):
    """Viewer Requests: the two switches, then each request as a card (name, typed price, bin), three across; the
    same "name, price" list is saved underneath (Petal's picks 2027-01-02, part 4). Saved with Save; a removed one
    can come back with Undo until then."""

    def __init__(self, parent: QWidget | None = None):
        from PySide6.QtWidgets import QGridLayout

        from sprigcast.app.live_stage import Switch

        super().__init__(tt("Viewer Requests"), "", theme.SELECT_TEXT, parent)
        box = QVBoxLayout(self)
        box.setSpacing(12)
        m = box.contentsMargins()  # (Petal 416) the words share the title's left edge, as on the other pages
        box.setContentsMargins(2, m.top(), 2, m.bottom())
        rows = QFrame()
        rows.setObjectName("requestRows")
        rows.setStyleSheet(f"#requestRows {{ background: {theme.CARD}; border: 1px solid {theme.PANE_LINE};"
                           " border-radius: 12px; }")
        inside = QVBoxLayout(rows)
        inside.setContentsMargins(12, 4, 12, 4)
        inside.setSpacing(0)

        def switch_line(label: str) -> Switch:  # (Petal) as on Subscriber Perks: the words, the switch at the right
            if inside.count():
                rule = QFrame()
                rule.setFixedHeight(1)
                rule.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
                inside.addWidget(rule)
            line = QHBoxLayout()
            line.setContentsMargins(0, 8, 0, 8)
            words = QLabel(tt(label))
            words.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")
            line.addWidget(words, 1)
            switch = Switch()
            switch.setAccessibleName(tt(label))
            line.addWidget(switch)
            inside.addLayout(line)
            return switch

        self.on = switch_line("Viewers Can Send Requests")
        self.say = switch_line("Say Yes and No in Chat")
        box.addWidget(rows)
        # (Petal's picks) with items in the Points Shop, viewers buy from the shop and this list isn't used
        self.shop_note = QFrame()
        note = QHBoxLayout(self.shop_note)
        note.setContentsMargins(0, 0, 0, 0)
        words = QLabel(tr("Your Points Shop has items, so viewers buy from it and this list isn't used."))
        words.setWordWrap(True)
        words.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600;")
        note.addWidget(words, 1)
        shop = _pill("Points Shop")
        shop.clicked.connect(self._open_shop)
        note.addWidget(shop, 0, Qt.AlignmentFlag.AlignVCenter)
        box.addWidget(self.shop_note)
        self.cards = QWidget()
        self.grid = QGridLayout(self.cards)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(10)
        box.addWidget(self.cards)
        self.empty_add = _green_add()  # (Petal) an empty page carries + Add in the middle
        self.empty_add.clicked.connect(self._add)
        box.addSpacing(8)
        box.addWidget(self.empty_add, 0, Qt.AlignmentFlag.AlignHCenter)
        box.addStretch(1)
        self.add_button = _green_add()  # in the page's head bar (extension_window), as the drawing has it
        self.add_button.clicked.connect(self._add)
        self.undo_button = _pill("Undo")  # in the foot beside Save, until Save
        self.undo_button.clicked.connect(self._undo)
        self.save_button = _pill("Save", SAVE_PILL)
        self.save_button.clicked.connect(self._save)
        self.tiles: list[RequestTile] = []
        self.removed: list[tuple[int, tuple[str, str]]] = []
        self._across = 3
        self.on.toggled.connect(self._changed)
        self.say.toggled.connect(self._changed)
        self.refresh()

    def _unit(self) -> str:
        from sprigcast.app.view_run import points_name

        return points_name()

    def refresh(self) -> None:
        data = viewer_requests.load()
        for switch, value in ((self.on, bool(data.get("enabled"))), (self.say, bool(data.get("say", True)))):
            switch.blockSignals(True)
            switch.setChecked(value)
            switch.blockSignals(False)
        shop = bool(data.get("shop"))
        self.shop_note.setVisible(shop)
        self.cards.setEnabled(not shop)
        self._fill(request_cards(str(data.get("list", ""))))
        self.removed.clear()
        count = len(viewer_requests.items())
        self.set_badge(tt("Points Shop") if shop else tr("{n} on the list", n=count) if count else
                       "" if data.get("enabled") else tt("Off"))
        self._saved = self._state()
        self._changed()

    def _fill(self, cards: list[tuple[str, str]]) -> None:
        for tile in self.tiles:
            tile.setParent(None)
            tile.deleteLater()
        unit = self._unit()
        self.tiles = [RequestTile(name, price, unit, self._changed, self._remove) for name, price in cards]
        self._lay()

    def _lay(self) -> None:
        while self.grid.count():
            self.grid.takeAt(0)
        for n, tile in enumerate(self.tiles):
            self.grid.addWidget(tile, n // self._across, n % self._across)
        for column in range(3):
            self.grid.setColumnStretch(column, 1 if column < self._across else 0)
        shop = self.shop_note.isVisibleTo(self)
        self.empty_add.setVisible(not self.tiles and not shop)
        self.add_button.setVisible(bool(self.tiles) and not shop)  # (an empty page has its + Add in the middle)
        self.add_button.setEnabled(len(self.tiles) < viewer_requests.LIST_MOST)  # (Petal) quiet at 30

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt) three across, two on a small screen
        across = 3 if self.width() >= 860 else 2
        if across != self._across:
            self._across = across
            self._lay()
        super().resizeEvent(event)

    def _add(self) -> None:
        if len(self.tiles) >= viewer_requests.LIST_MOST:
            return
        tile = RequestTile("", "", self._unit(), self._changed, self._remove)
        self.tiles.append(tile)
        self._lay()
        tile.name.setFocus()
        self._changed()

    def _remove(self, tile: RequestTile) -> None:
        """(Petal) gone at once, with Undo in the foot until Save."""
        n = self.tiles.index(tile)
        self.removed.append((n, tile.value()))
        self.tiles.pop(n)
        tile.setParent(None)
        tile.deleteLater()
        self._lay()
        self._changed()

    def _undo(self) -> None:
        if not self.removed:
            return
        n, (name, price) = self.removed.pop()
        tile = RequestTile(name, price, self._unit(), self._changed, self._remove)
        self.tiles.insert(min(n, len(self.tiles)), tile)
        self._lay()
        self._changed()

    def _state(self) -> tuple:
        return (self.on.isChecked(), self.say.isChecked(), request_lines([t.value() for t in self.tiles]))

    def _changed(self, *_args) -> None:
        self.undo_button.setVisible(bool(self.removed))
        # (Petal) a card with no name would be dropped on Save: Save waits until it has one or is removed
        self.save_button.setEnabled(self._state() != getattr(self, "_saved", None)
                                    and not any(tile.nameless() for tile in self.tiles))

    def _open_shop(self) -> None:
        from sprigcast.app import view_rewards
        from sprigcast.app.chat_window import open_chat

        QSettings().setValue(view_rewards.SUB, "shop")
        top = self.window()
        open_chat(getattr(top, "window_", top), "rewards")

    def _save(self) -> None:
        if any(tile.nameless() for tile in self.tiles):
            return
        on, say, text = self._state()
        viewer_requests.set_settings(on, text, say)
        rows = viewer_requests.parse(text)
        log.info("viewer requests: saved %d (%d free), %s, shop %s", len(rows), sum(1 for r in rows if not r["cost"]),
                 "on" if on else "off", "in use" if viewer_requests.load().get("shop") else "not in use")
        self.refresh()


class PerksCard(BadgedGroup):
    """Subscriber Perks (user 2026-12-24): subscribers get part of the points they use in the extension back, by
    tier. SprigCast asks Twitch who is subscribed (extension_perks); saved with Save."""

    def __init__(self, parent: QWidget | None = None):
        from PySide6.QtWidgets import QGridLayout, QSpinBox

        from sprigcast.app.live_stage import Switch

        super().__init__(tt("Subscriber Perks"), "", theme.SELECT_TEXT, parent)
        box = QVBoxLayout(self)
        box.setSpacing(10)
        m = box.contentsMargins()  # (Petal 416) the hint and rows share the title's left edge
        box.setContentsMargins(2, m.top(), 2, m.bottom())
        about = QLabel(tr("Your Twitch subscribers get part of the Chat Bot points they use in the SprigCast extension"
                          " back. SprigCast checks with Twitch who is subscribed."))
        about.setWordWrap(True)
        about.setStyleSheet(f"color: {theme.TEXT}")
        box.addWidget(about)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Subscribers Get Points Back")), 1)
        self.on = Switch()
        self.on.setAccessibleName(tr("Subscribers Get Points Back"))
        row.addWidget(self.on)
        box.addLayout(row)
        # (Petal 416) snug number boxes in one column right after the labels, the unit outside
        tiers = QGridLayout()
        tiers.setContentsMargins(0, 0, 0, 0)
        tiers.setHorizontalSpacing(10)
        tiers.setVerticalSpacing(8)
        self.back: list = []
        for tier in (1, 2, 3):
            tiers.addWidget(QLabel(tr("Tier {n}").format(n=tier)), tier - 1, 0)
            spin = QSpinBox()
            spin.setRange(0, 50)
            spin.setAccessibleName(tr("Tier {n}: percent back").format(n=tier))
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setProperty("snug", True)
            # (room for "50" in a snug box; Petal, build 16: the app's sheet kept room for arrows that aren't there, so
            # the number had 1 px and the boxes looked empty)
            # (NoButtons can't be used with the app's sheet: it left the number 1 px, see audio_page)
            spin.setStyleSheet("QSpinBox { padding: 0px 4px; } QSpinBox::up-button, QSpinBox::down-button"
                               " { subcontrol-origin: margin; width: 0px; height: 0px; border: none; }")
            spin.setFixedWidth(56)
            spin.valueChanged.connect(self._changed)
            tiers.addWidget(spin, tier - 1, 1)
            tiers.addWidget(QLabel("%"), tier - 1, 2)  # the unit sits outside the number box
            self.back.append(spin)
        tiers.setColumnMinimumWidth(0, 96)
        tiers.setColumnStretch(3, 1)
        box.addLayout(tiers)
        self.why = QLabel()
        self.why.setWordWrap(True)
        self.why.setStyleSheet(f"color: {theme.LABEL}")
        box.addWidget(self.why)
        box.addStretch(1)
        row = QHBoxLayout()  # the card's foot: Save at the right, faded until something changed
        row.addStretch(1)
        self.save_button = _pill("Save", SAVE_PILL)
        self.save_button.clicked.connect(self._save)
        row.addWidget(self.save_button)
        box.addLayout(row)
        self.on.toggled.connect(self._changed)
        self.refresh()

    def _saved(self) -> tuple:
        from sprigcast import extension_perks

        data = extension_perks.load()
        return bool(data["subs"]), tuple(int(n) for n in data["back"])

    def _changed(self, *_args) -> None:
        now = (self.on.isChecked(), tuple(spin.value() for spin in self.back))
        self.save_button.setEnabled(now != self._saved())

    def refresh(self) -> None:
        from sprigcast import extension_perks

        data = extension_perks.load()
        self.on.setChecked(bool(data["subs"]))
        for spin, n in zip(self.back, data["back"]):
            spin.setValue(int(n))
        self.why.setText(tr(extension_perks.WHY_NOT[0]) if data["subs"] else "")
        self.why.setVisible(bool(self.why.text()))
        on = bool(extension_perks.shown())
        paired, _line = status_words()
        lit = on and paired  # (Petal, build 16) not connected, nothing is on for viewers yet: it says when it will be
        # (Petal 416) the quiet chip with its dot, as the It Shows rows say On
        self.badge.setStyleSheet(f"background: transparent; color: {theme.ACCENT if lit else theme.LABEL}; border: none;"
                                 " padding: 2px 0px; font-weight: 800;")
        self.set_badge(("On" if paired else "On Once Connected") if on else "Off")
        self.badge.setText("●  " + self.badge.text())
        self.badge.adjustSize()
        self._place()
        self._changed()

    def _save(self) -> None:
        from sprigcast import extension_perks

        extension_perks.change(subs=self.on.isChecked(), back=[spin.value() for spin in self.back])
        self.refresh()


class EarningsCard(BadgedGroup):
    """Earnings (user 2026-12-23, our take on Viewer Attack's Revenue page): the Bits and Leaves viewers spent in the
    extension each day for 30 days (Acorn Toss's throws, specials, bundles, stamps), and what they threw most."""

    DAYS = 30

    def __init__(self, parent: QWidget | None = None):
        super().__init__(tt("Earnings"), "", theme.SELECT_TEXT, parent)
        box = QVBoxLayout(self)
        box.setSpacing(10)
        m = box.contentsMargins()  # (the words share the title's left edge, as on the other pages)
        box.setContentsMargins(2, m.top(), 2, m.bottom())
        self.totals = QLabel()
        self.totals.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800")
        box.addWidget(self.totals)
        self.chart = _Bars()  # (as wide as the card, never a fixed 520 px with a gap beside it)
        box.addWidget(self.chart)
        self.top = QLabel()
        self.top.setWordWrap(True)
        self.top.setStyleSheet(f"color: {theme.TEXT}")
        box.addWidget(self.top)
        about = QLabel(tr("Twitch pays Bits to you as usual; SprigCast takes none. Counted on this computer."))
        about.setWordWrap(True)
        about.setStyleSheet(f"color: {theme.TEXT}; font-size: 11px")
        box.addWidget(about)
        self.refresh()

    def refresh(self) -> None:
        got = acorn_extras.earnings(self.DAYS)
        self.set_badge(f"{got['bits']:,} Bits" if got["bits"] else "Nothing yet")
        self.totals.setText(tr("Last {days} days: {bits} Bits and {leaves} Leaves").format(
            days=self.DAYS, bits=f"{got['bits']:,}", leaves=f"{got['leaves']:,}"))
        self.chart.days = list(got["days"])
        self.chart.update()
        if got["top"]:
            self.top.setText(tr("Thrown most: ") + ", ".join(f"{acorn_extras.thrown_name(i)} ({n:,})" for i, n in got["top"][:6]))
        else:
            self.top.setText(tr("Thrown most: nothing yet."))


class _Bars(QWidget):
    """The 30 days' bars, drawn at the card's width; with no Bits yet, one quiet line says where they'll show."""

    def __init__(self):
        super().__init__()
        self.days: list = []
        self.setFixedHeight(110)

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt)
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QFont, QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height() - 18
        p.setPen(QPen(QColor(theme.EDGE_STRONG), 1))
        p.drawLine(0, h, w, h)
        font = QFont(self.font())
        font.setPixelSize(11)
        p.setFont(font)
        p.setPen(QColor(theme.LABEL))
        p.drawText(QRectF(0, h + 3, w / 2, 15), int(Qt.AlignmentFlag.AlignLeft), tr("30 days ago"))
        p.drawText(QRectF(w / 2, h + 3, w / 2, 15), int(Qt.AlignmentFlag.AlignRight), tr("Today"))
        most = max([d[1] for d in self.days] or [0])
        if not most:
            p.drawText(QRectF(0, 0, w, h), int(Qt.AlignmentFlag.AlignCenter),
                       tr("A bar a day shows here once viewers use Bits"))
            p.end()
            return
        width = w / 30
        p.setPen(QColor(0, 0, 0, 0))
        p.setBrush(QColor("#9147ff"))
        days = self.days[-30:]
        for n, (_day, bits, _leaves) in enumerate(days, start=30 - len(days)):
            tall = (h - 6) * bits / most
            if tall > 0:
                p.drawRoundedRect(QRectF(n * width + 1, h - tall, max(2.0, width - 3), tall), 2, 2)
        p.end()


class WaitingCard(BadgedGroup):
    """Waiting for You: what viewers sent from the extension (drawings, memes and snaps, requests, Bingo squares),
    oldest first. Laid out like the window's other pages (user 2026-12-24: "it looks misplaced with all thats already
    there"): a line on what it is, the alert switches as label-and-switch lines (as Subscriber Perks), then one
    raised row each (as Connect's rows) with its picture or icon, who sent it and what, and Yes and No."""

    MOST_SHOWN = 20

    def __init__(self, parent: QWidget | None = None):
        from sprigcast.app import card, needs_you_alert  # Needs You: how SprigCast tells you something came in
        from sprigcast.app.live_stage import Switch

        super().__init__(tt("Waiting for You"), "", theme.SELECT_TEXT, parent)
        self.box = QVBoxLayout(self)
        self.box.setSpacing(10)
        m = self.box.contentsMargins()  # (Petal 416) the words and rows share the title's left edge
        self.box.setContentsMargins(2, m.top(), 2, m.bottom())
        about = QLabel(tr("What viewers send from the SprigCast extension waits here. Nothing shows on stream until"
                          " you say yes. A no gives their points back, and Bits come back as a saved turn."))
        about.setWordWrap(True)
        about.setStyleSheet(f"color: {theme.TEXT}")
        self.box.addWidget(about)
        for label, key, tip in (("Pop Up a Card When Something Comes In", needs_you_alert.CARD_KEY,
                                 "A card at the top right of SprigCast says what came in (only you see it)"),
                                ("Chime in My Headphones", needs_you_alert.CHIME_KEY,
                                 "A soft chime on your Listen through device, never on the stream")):
            line = QHBoxLayout()
            words = QLabel(tt(label))
            words.setToolTip(tr(tip))
            words.setStyleSheet(f"color: {theme.TEXT}")
            line.addWidget(words, 1)
            switch = Switch()
            switch.setAccessibleName(tt(label))
            switch.setToolTip(tr(tip))
            switch.setChecked(QSettings().value(key, True, type=bool))
            switch.toggled.connect(lambda on, key=key: QSettings().setValue(key, bool(on)))
            line.addWidget(switch)
            self.box.addLayout(line)
        # the list's own line, just above it: how many wait, and No to All (and Take Drawing Down while one is up),
        # never on the title's line, where a button sat over its hairline (user 2026-12-24)
        head = QHBoxLayout()
        head.setContentsMargins(0, 8, 14, 2)  # No to All lines up with the rows' No buttons
        head.setSpacing(8)
        self.count = QLabel()
        self.count.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800;")
        head.addWidget(self.count, 1)
        self.head = head
        self.box.addLayout(head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.box.addLayout(self.rows)
        self.empty = _waiting_frame()
        empty_line = QHBoxLayout(self.empty)
        empty_line.setContentsMargins(14, 16, 14, 16)
        nothing = QLabel(tr("Nothing waiting right now. When a viewer sends something, it shows here and SprigCast"
                            " lets you know."))
        nothing.setWordWrap(True)
        nothing.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nothing.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
        empty_line.addWidget(nothing)
        self.box.addWidget(self.empty)
        self.all_no = _pill("No to All", theme.REMOVE_PILL)
        self.all_no.setToolTip(tr("Say no to everything waiting: their points go back"))
        self.all_no.clicked.connect(lambda: (viewer_requests.decline_all(), self.refresh()))
        self.all_no.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.take_down = _pill("Take Drawing Down", theme.SMALL_PILL_STYLE)  # a raised pill, as tall as No to All
        self.take_down.setToolTip(tr("The viewer's drawing on stream goes now (Doodle Patch)"))
        self.take_down.clicked.connect(self._take_down)
        self.take_down.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.all_no.setStyleSheet(theme.REMOVE_PILL + card.BAR_BUTTON)
        self.take_down.setStyleSheet(theme.SMALL_PILL_STYLE + card.BAR_BUTTON)
        self.head.addWidget(self.take_down)
        self.head.addWidget(self.all_no)
        self.take_down.hide()
        self._seen = -1
        self._look = QTimer(self, interval=1000)  # what's waiting changes on the UI thread: shown within a second
        self._look.timeout.connect(self._looked)
        self.refresh()

    def _looked(self) -> None:
        if viewer_requests.VERSION[0] != self._seen:
            self.refresh()
        doodles = extension_link._loaded("doodle_patch")
        showing = bool(doodles is not None and doodles.showing())
        if showing != self.take_down.isVisible():
            self.take_down.setVisible(showing)

    def _take_down(self) -> None:
        doodles = extension_link._loaded("doodle_patch")
        if doodles is not None:
            doodles.take_down()
        self.take_down.hide()

    def refresh(self) -> None:
        self._seen = viewer_requests.VERSION[0]
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        waiting = viewer_requests.waiting()
        for row in waiting[: self.MOST_SHOWN]:
            self.rows.addWidget(self._row(row))
        self.empty.setVisible(not waiting)
        self.all_no.setVisible(len(waiting) > 1)
        self.count.setText(tr("{n} waiting for your yes or no").format(n=f"{len(waiting):,}") if waiting else "")
        self.count.setVisible(bool(waiting))
        self.set_badge(tt("{n} Waiting", n=f"{len(waiting):,}") if waiting else "None")

    def _row(self, row: dict) -> QWidget:
        frame = _waiting_frame()
        lay = QHBoxLayout(frame)
        lay.setContentsMargins(12, 10, 14, 10)
        lay.setSpacing(14)
        kind = row.get("kind")
        cost = int(row.get("cost") or 0)
        bits = int(row.get("bits") or 0)
        bits_text = tr("{n} Bits").format(n=f"{bits:,}")
        if kind == "meme":
            title, detail = tr("Meme"), f"\u201c{row.get('top', '')}\u201d / \u201c{row.get('bottom', '')}\u201d"
            if row.get("paid"):
                detail += " · " + tr("paid snap")  # Bits or a saved snap: a no saves it for the viewer again
            if row.get("anon"):
                detail += " · " + tr("no name shown")  # the viewer left their name off; only you see it here
            lay.addWidget(_slot(_meme_picture(row)), 0, Qt.AlignmentFlag.AlignVCenter)
        elif kind == "drawing":
            title, detail = tr("Drawing"), str(row.get("what", ""))
            if bits:
                detail += " · " + bits_text
            elif row.get("paid"):
                detail += " · " + tr("a saved turn")
            lay.addWidget(_slot(_drawing_picture(row)), 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            title = tr("Bingo Square") if kind == "bingo" else tr("Request")
            detail = str(row.get("square") or row.get("what", "")) if kind == "bingo" else str(row.get("what", ""))
            if row.get("note"):
                detail += f" ({row['note']})"
            lay.addWidget(_slot(None, "target" if kind == "bingo" else "note"), 0, Qt.AlignmentFlag.AlignVCenter)
        if cost:
            detail += " · " + tr("{n} points").format(n=f"{cost:,}")
        words = QVBoxLayout()
        words.setSpacing(3)
        who = QLabel(f"{_breakable(_plain(row.get('name', '')))}"
                     f"  <span style='color:{theme.LABEL}; font-weight: 700; font-size: 12px;'>{_plain(title)}</span>")
        who.setTextFormat(Qt.TextFormat.RichText)
        who.setWordWrap(True)
        who.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800; background: transparent;")
        what = QLabel(_plain(detail))
        what.setWordWrap(True)
        what.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        words.addStretch(1)  # the two lines sit together in the row's middle
        words.addWidget(who)
        words.addWidget(what)
        words.addStretch(1)
        lay.addLayout(words, 1)
        yes = _pill("Yes", YES_PILL)
        yes.setMinimumWidth(60)
        yes.clicked.connect(lambda _=False, n=row["n"]: (viewer_requests.approve(n), self.refresh()))
        no = _pill("No", theme.REMOVE_PILL)
        no.setMinimumWidth(60)
        no.setToolTip(tr("Their points go back"))
        no.clicked.connect(lambda _=False, n=row["n"]: (viewer_requests.decline(n), self.refresh()))
        if kind == "drawing":
            yes.setText(tr("Yes, Show It"))
            yes.setMinimumWidth(yes.sizeHint().width())  # a long name beside it never squeezes it
            no.setToolTip(tr("Points go back; a Big Card or Spotlight is saved as a turn for their next drawing"))
        lay.addWidget(yes, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(no, 0, Qt.AlignmentFlag.AlignVCenter)
        return frame

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()
        self._look.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._look.stop()


SLOT = (128, 72)  # every waiting row's picture place, so rows are one height and the words line up


def _waiting_frame() -> QFrame:
    """A waiting row: flat on the page, a 1 px line under it (the flat look: no box in a box, Petal)."""
    frame = QFrame()
    frame.setObjectName("waitRow")
    frame.setStyleSheet(f"#waitRow {{ background: transparent; border: none; border-bottom: 1px solid {theme.EDGE_STRONG};"
                        " border-radius: 0px; }")
    return frame


def _slot(picture: QWidget | None, icon: str = "") -> QWidget:
    """A row's picture, centred in one even place; a row with no picture gets its kind's icon tile there."""
    box = QWidget()
    box.setFixedSize(*SLOT)
    box.setStyleSheet("background: transparent;")
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    if picture is None and icon:
        from PySide6.QtCore import QSize

        from sprigcast.app import icons

        picture = QLabel()
        picture.setPixmap(icons.tile_icon(icon, None, size=40).pixmap(QSize(40, 40)))
        picture.setFixedSize(40, 40)
    if picture is not None:
        lay.addWidget(picture, 0, Qt.AlignmentFlag.AlignCenter)
    return box


def _meme_picture(row: dict) -> QLabel:
    """A waiting meme as it will show, small (Critter Memes makes it off this thread; until then a stand-in)."""
    label = QLabel()
    label.setFixedSize(64, 72)  # inside a waiting row's picture place (SLOT)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    module = extension_link._loaded("critter_memes")
    picture = module.preview(row, 64) if module is not None and hasattr(module, "preview") else None
    if picture is not None:
        from PySide6.QtGui import QPixmap

        label.setPixmap(QPixmap.fromImage(picture))
    else:  # its picture is still being made: the memes icon until then
        from PySide6.QtCore import QSize

        from sprigcast.app import icons

        label.setPixmap(icons.tile_icon("picture", None, size=40).pixmap(QSize(40, 40)))
        label.setToolTip(tr("The meme's picture is on its way"))
    return label


class _DrawingPicture(QLabel):
    """A waiting drawing, small; pressed, it opens big (View Big) to look at closely before saying yes."""

    def __init__(self, row: dict):
        super().__init__()
        self.row = row
        self.setFixedSize(*SLOT)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr("Press to see it big"))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        module = extension_link._loaded("doodle_patch")
        big = module.picture_of(self.row) if module is not None else None
        if big is None:
            return
        from PySide6.QtGui import QPixmap
        from PySide6.QtWidgets import QDialog, QVBoxLayout

        box = QDialog(self.window())
        box.setWindowTitle(tt("Drawing") + f" · {self.row.get('name', '')}")
        lay = QVBoxLayout(box)
        view = QLabel()
        view.setPixmap(QPixmap.fromImage(big.scaledToWidth(960, Qt.TransformationMode.SmoothTransformation)))
        lay.addWidget(view)
        box.show()


def _drawing_picture(row: dict) -> QLabel:
    """A viewer's waiting drawing (Doodle Patch keeps it in memory until yes or no)."""
    label = _DrawingPicture(row)
    module = extension_link._loaded("doodle_patch")
    picture = module.preview(row, SLOT[0]) if module is not None else None
    if picture is not None:
        from PySide6.QtGui import QPixmap

        label.setPixmap(QPixmap.fromImage(picture))
    else:
        label.setText(tr("Picture gone (SprigCast was closed): say no"))
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {theme.LABEL}; background: {theme.PANEL}; border: 1px dashed {theme.EDGE_STRONG};"
                            " border-radius: 8px; padding: 4px; font-size: 11px;")
    return label


def _breakable(text: str) -> str:
    """A 25-letter name with no spaces may break onto a second line (a zero-width space every 12 letters of a long
    word), so it never pushes the Yes and No buttons narrower."""
    import re

    return re.sub(r"(\S{12})(?=\S{4})", "\\1\u200b", text)


def _plain(text) -> str:
    """A viewer's words, never read as markup."""
    import html

    return html.escape(str(text or ""))


class ExtensionWindow(CardDialog):
    """Tools → Twitch Extension: the pairing card on its own, left open beside the app while you get a code on Twitch."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(tt("Twitch Extension"), parent, width=580)
        self.add_close()
        self.card = ExtensionCard()
        self.card.setTitle(tr("Pair With Your Channel"))  # the window's heading already says "Twitch Extension"
        self.body.addWidget(self.card)
        self.waiting = WaitingCard()
        self.body.addWidget(self.waiting)
        self.requests = RequestsCard()
        self.body.addWidget(self.requests)
        self.earnings = EarningsCard()
        self.body.addWidget(self.earnings)
        self.perks = PerksCard()
        self.body.addWidget(self.perks)


def open_twitch_extension(window) -> ExtensionWindow:
    """Tools → Twitch Extension: one window (not modal), so the code can be read off the Twitch page meanwhile."""
    card = getattr(window, "_extension_window", None)
    if card is None:
        card = window._extension_window = ExtensionWindow(window)
    card.card.refresh()
    card.earnings.refresh()
    card.show()
    card.raise_()
    card.activateWindow()
    return card
