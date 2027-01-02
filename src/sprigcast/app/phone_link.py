"""Phone + PC link, the PC's screens (Petal pc-08/link/LINK-SPEC.md, user OK 2027-01-01 05:12Z).

Tools > Phone & Guests > Your Phones is two columns of Settings cards: a card per paired phone (Control From
Anywhere, Camera From Anywhere, Forget) and Used In on the left; Away Mode and Phone Alerts on the right. The link
itself is app/anywhere_link.py (Links.set_on/state/changed), Away is sprigcast/away_mode.py and the alerts
sprigcast/anywhere_alerts.py: this file only shows them and passes the presses on.

The log says what was pressed, never a key or a secret."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QLabel, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import label_case, tr, tt

log = logging.getLogger(__name__)

ANYWHERE_WORDS = {"off": "", "connecting": "Connecting", "ready": "Ready", "in use": "Connected From Anywhere",
                  "no internet": "No Internet", "taken over": "In Use on Another PC"}


def links_of(window):
    """The control server's Links (Control From Anywhere), or None while it isn't running."""
    return getattr(getattr(window, "control", None), "anywhere", None)


def anywhere_state(window, device_id: str) -> str:
    links = links_of(window)
    if links is None:
        return "off"
    try:
        return links.state(device_id)
    except Exception:  # noqa: BLE001 - a link in trouble never stops the page
        log.exception("phone link: couldn't read a phone's state")
        return "off"


def anywhere_on(device_id: str) -> bool:
    from sprigcast.app import anywhere_link

    return anywhere_link.is_on(device_id)


def set_anywhere(window, device_id: str, on: bool, where: str = "Your Phones") -> bool:
    """Control From Anywhere on or off for a paired phone. False when the link isn't running (nothing changed)."""
    links = links_of(window)
    if links is None:
        log.info("phone link: Control From Anywhere couldn't be switched %s from %s (the link isn't running)",
                 "on" if on else "off", where)
        return False
    links.set_on(device_id, on)
    log.info("phone link: Control From Anywhere switched %s from %s", "on" if on else "off", where)
    return True


def away_words(settings: dict) -> str:
    """What Away does, in a few words: "Camera hidden, mic muted, timer paused"."""
    said = []
    if settings.get("hide"):
        said.append(tr("camera hidden") if len(settings["hide"]) == 1 else tr("cameras hidden"))
    if settings.get("mute"):
        said.append(tr("mic muted") if len(settings["mute"]) == 1 else tr("mics muted"))
    if settings.get("guard"):
        said.append(tr("timer paused"))
    if settings.get("bloom"):
        said.append(tr("shows {bloom}", bloom=settings["bloom"]))
    if not said:
        return tr("Nothing changes yet. Pick what does in Settings.")
    words = ", ".join(said)
    return words[:1].upper() + words[1:]


def away_minutes(since: float | None, now: float | None = None) -> str:
    """How long Away has been on, as the top bar shows it: 0:04, 12:04 (hours:minutes)."""
    if not since:
        return "0:00"
    gone = max(0, int(((now or time.time()) - float(since)) // 60))
    return f"{gone // 60}:{gone % 60:02d}"


def _api(window):
    return getattr(window, "api", None)


def start_away(window, where: str) -> bool:
    from sprigcast import away_mode

    try:
        done = away_mode.start(_api(window))
    except Exception:  # noqa: BLE001
        log.exception("phone link: Away couldn't start")
        return False
    log.info("phone link: Away started from %s", where)
    return bool(done)


def end_away(window, where: str) -> bool:
    from sprigcast import away_mode

    try:
        done = away_mode.back(_api(window))
    except Exception:  # noqa: BLE001
        log.exception("phone link: Back didn't work")
        return False
    log.info("phone link: Back from %s", where)
    return bool(done)


# Your Phones' cards ---------------------------------------------------------------------------------------------

def _switch(on: bool, changed: Callable[[bool], None], enabled: bool = True):
    from sprigcast.app.live_stage import Switch

    switch = Switch()
    switch.setChecked(on)
    switch.setEnabled(enabled)
    switch.setCursor(Qt.CursorShape.PointingHandCursor)
    switch.toggled.connect(changed)
    return switch


def phone_state_words(state: str, connected: bool, battery: str, last_seen: str) -> str:
    """Under the phone's name: "Connected From Anywhere · 82%", "Connected", "Last Used Dec 12"."""
    if state == "in use":
        words = tr("Connected From Anywhere")
    elif connected:
        words = tr("Connected")
    else:
        return label_case(last_seen) if last_seen else tr("Not Connected")
    return words + (f" · {battery}" if battery else "")


def phone_card(page, device, connected: bool):
    """A paired phone: its kind and state, Forget (red), and for the Companion app Control From Anywhere and
    Camera From Anywhere. A phone's browser page gets neither (it can't do either)."""
    from sprigcast.app.account_ui import _pill
    from sprigcast.app.connections_page import last_seen
    from sprigcast.app.phone_chat_window import PHONE_NAMES
    from sprigcast.app.settings_cards import SetCard, line

    window = page.window_
    forget = _pill("Forget")
    forget.setObjectName("forgetPhone")
    forget.setStyleSheet(theme.REMOVE_PILL)
    forget.setToolTip(tr("It can't connect any more (connect it again to bring it back)"))
    forget.clicked.connect(lambda _=False, d=device.id: page._forget(d))
    kind = PHONE_NAMES[device.name]
    state = anywhere_state(window, device.id)
    battery = page._battery(device) if connected or state == "in use" else ""
    card = SetCard("phone", tr(kind) if kind != "Companion App" else _phone_kind(device), "", forget)
    if card.name.text().lower() == "iphone":
        card.name.setText("iPhone")  # (a name, never Title Cased)
    card.set_say(phone_state_words(state, connected, battery, last_seen(getattr(device, "last_seen", ""))))
    card.device_id = device.id
    if kind != "Companion App":  # the phone's browser page: chat only
        only = line("Chat Only")
        only.set_sub(tr("For its camera or screen, or to control this PC from anywhere, use the Companion app."))
        card.add(only)
        return card

    def control(on: bool, d=device.id) -> None:
        set_anywhere(window, d, on)
        QTimer.singleShot(0, page, page._look_again)

    row = line("Control From Anywhere", _switch(anywhere_on(device.id), control, links_of(window) is not None))
    words = tr(ANYWHERE_WORDS.get(state, "")) if state not in ("off", "in use") else ""
    if words:
        row.set_sub(words)
    card.control_row = row
    card.add(row)
    card.add(_camera_row(page, device, connected))
    return card


def _wrap_say(card) -> None:
    """(Poppy) the Away summary wraps onto a second line instead of ending in "…": in Spanish and French it's longer,
    and "shows {bloom}" takes any name."""
    card.say.setWordWrap(True)
    card.say.setText(getattr(card, "_words", card.say.text()))
    card.say.setToolTip("")
    base = type(card).HEAD

    def fit() -> None:  # (Poppy) the head grows by the second line, so neither line touches an edge
        width = card.say.width()
        if width <= 0:
            return
        metrics = card.say.fontMetrics()
        lines = max(1, metrics.boundingRect(0, 0, width, 10_000, Qt.TextFlag.TextWordWrap, card.say.text())
                    .height() // max(1, metrics.lineSpacing()))
        high = base + (lines - 1) * metrics.lineSpacing()
        if high != card.HEAD:
            card.HEAD = high
            card.head.setFixedHeight(high)
            card.updateGeometry()
            card.update()
            told = getattr(card, "changed", None)  # (PageCards places the cards: it lays them out again)
            if callable(told):
                told()

    card._fit = fit

    class _Watch(QObject):  # the words' own width settles after the card's: measure again then
        def eventFilter(self, _watched, event) -> bool:  # noqa: N802
            if event.type() == QEvent.Type.Resize:
                fit()
            return False

    card._say_watch = _Watch(card)
    card.say.installEventFilter(card._say_watch)


def _phone_kind(device) -> str:
    """Android Phone or iPhone when the app said which, else Phone."""
    platform = str(getattr(device, "platform", "") or getattr(device, "os", "") or "").lower()
    if "android" in platform:
        return tt("Android Phone")
    if "ios" in platform or "iphone" in platform:
        return "iPhone"
    return tt("Phone")


def _camera_row(page, device, connected: bool):
    """Camera From Anywhere, today's switch with today's rules (app/phone_away.py)."""
    from sprigcast.app import phone_away
    from sprigcast.app.settings_cards import line

    pairer = page.pairer
    leaf = pairer.leaf_of(device) if pairer._camera_leaves() else None
    state = pairer._away_state(leaf) if leaf is not None else phone_away.OFF
    code = leaf.settings["phone"] if leaf is not None else ""
    if state == phone_away.OFF or connected:
        pairer._unfinished.discard(code)
    tip = ""
    if leaf is None:  # (Petal) one short line; the rest in the tooltip
        words = tr("Add a Phone Camera sprig first.")
        tip = tr("Then pick it in the app's Camera tab once, and switch this on.")
    elif state == phone_away.OFF:
        words = ""
    elif code in pairer._unfinished:
        words = tr("Open the app on your home Wi-Fi once to finish.")
    else:
        words = f"{leaf.name}: {phone_away.state_words(state)}"
    switch = _switch(state != phone_away.OFF, lambda on, c=code, here=connected: page._set_away(c, on, here),
                     leaf is not None)
    row = line("Camera From Anywhere", switch)
    if words:
        row.set_sub(words)
    if tip:
        row.setToolTip(tip)
    return row


def away_card(page):
    """Away Mode: what it does, Start (Back while it's on), and What Changes > Settings (the Away Mode pop-up)."""
    from sprigcast import away_mode
    from sprigcast.app.account_ui import _pill
    from sprigcast.app.settings_cards import SetCard, line

    window = page.window_
    on = away_mode.is_away()
    press = _pill("Back||away" if on else "Start||mode", theme.SAVE_COLORS)
    press.setAccessibleName(tt("Back||away") if on else tt("Start Away Mode"))
    card = SetCard("moon", "Away Mode", "", press)
    since = away_mode.status().get("since") if on else None
    card.set_say(tr("Away for {time}", time=away_minutes(since)) if on else away_words(away_mode.settings()))
    _wrap_say(card)

    def pressed() -> None:
        (end_away if away_mode.is_away() else start_away)(window, "Your Phones")
        QTimer.singleShot(0, page, page._fill_phones)

    press.clicked.connect(pressed)
    settings = _pill("Settings")
    settings.clicked.connect(lambda: open_away_settings(page))
    card.add(line("What Changes", settings))
    card.start_button = press
    return card


def alerts_card(page):
    """Phone Alerts: the main switch in the head, the six kinds, and Same Alert Again After (minutes)."""
    from sprigcast import anywhere_alerts
    from sprigcast.app.settings_cards import SetCard, line, number

    settings = anywhere_alerts.settings()
    main = _switch(settings["on"], lambda on: (anywhere_alerts.set_settings({"on": on}),
                                              QTimer.singleShot(0, page, page._fill_phones)))
    main.setAccessibleName(tt("Phone Alerts"))
    card = SetCard("bell", "Phone Alerts", "", main)
    rows = []
    names = {kind: (name, tip) for kind, name, tip in ALERTS}
    for kind in anywhere_alerts.KINDS:  # (Honeysuckle) the link's own list: a kind it adds gets its switch
        name, tip = names.get(kind, (kind.replace("_", " ").title(), ""))
        switch = _switch(settings["kinds"].get(kind, True),
                         lambda on, k=kind: anywhere_alerts.set_settings({"kinds": {k: on}}), settings["on"])
        row = line(name, switch, tip=tip)
        row.setEnabled(settings["on"])
        row.kind = kind
        rows.append(row)
        card.add(row)
    again = number(int(settings.get("again_minutes", 5)), 1, 60, tt("Same Alert Again After"))
    again.valueChanged.connect(lambda n: anywhere_alerts.set_settings({"again_minutes": int(n)}))
    again.setEnabled(settings["on"])
    minutes = QLabel(tr("min"))
    minutes.setStyleSheet(theme.MUTED_STYLE + "; background: transparent;")
    from sprigcast.app.settings_cards import held

    last = line("Same Alert Again After", held(again, minutes))
    last.setEnabled(settings["on"])
    card.add(last)
    card.alert_rows = rows
    return card


ALERTS = (("pc_offline", "PC Went Offline", "Can take up to 4 minutes"),
          ("frames", "Frames Dropping", "Only when the stream or recording really loses frames over several seconds"),
          ("platform", "Place Disconnected", ""),
          ("recording", "Recording Stopped", "Only when it stopped by itself"),
          ("mic_away", "Mic On While Away", ""),
          ("ends_soon", "Stream Ends in 5 Minutes", ""),
          ("needs", "Needs You", "Something waits for you to allow or skip it, from the phone"))


def open_away_settings(page) -> None:
    from sprigcast.app.away_settings import AwaySettings

    QTimer.singleShot(0, page, lambda: AwaySettings.ask(page.window_, page))


ROW_H_ALERTS = 56


def phones_page(page) -> QWidget:
    """The whole page: phones and Used In on the left, Away Mode and Phone Alerts on the right."""
    from sprigcast.app.settings_cards import PageCards

    here = page.pairer._here()
    phones = sorted(page.pairer.phones(), key=lambda d: d.key not in here)  # connected ones first
    left = [phone_card(page, device, device.key in here) for device in phones]
    if not phones:
        left.append(_no_phones(page))
    left.append(used_in_card(page))
    right = [away_card(page)]
    try:
        right.append(alerts_card(page))
    except Exception:  # noqa: BLE001 - (the alerts' settings come with the link)
        log.exception("phone link: Phone Alerts couldn't be shown")
    cards = PageCards(left, right, most=ROW_H_ALERTS, even=True)  # (Petal) phone rows as tall as the alert rows
    cards.phone_cards = left[:len(phones)]
    return cards


def _no_phones(page):
    from sprigcast.app.account_ui import _pill
    from sprigcast.app.settings_cards import SetCard

    add = _pill("+ " + tt("Add a Phone"), theme.SAVE_COLORS)
    add.clicked.connect(lambda: page.open_page("add"))
    card = SetCard("phone", "Your Phones", "", add)
    card.set_say(tr("No phones yet. Pair one and it comes back by itself after that."))
    return card


def used_in_card(page):
    """The garden's Phone leaves, each with the bloom it shows in."""
    from sprigcast.app.live_panel import FlowLayout
    from sprigcast.app.phone_camera import blooms_of, phone_kind
    from sprigcast.app.settings_cards import Block, SetCard

    card = SetCard("bloom", "Used In")
    leaves = page._phone_leaves()
    if not leaves:
        card.set_say(tr("No Phone sprigs yet. In Build, + Add › Phone puts your phone's camera or screen in a bloom."))
        return card
    blooms = blooms_of(page.window_.collection, [s.id for s in leaves])
    chips = QWidget()
    chips.setStyleSheet("background: transparent;")
    flow = FlowLayout(chips, spacing=10)
    flow.setContentsMargins(0, 0, 0, 0)
    for leaf in leaves:
        chip = QLabel(chips)
        chip.setObjectName("usedChip")
        kind = "screen" if phone_kind(leaf.settings) == "screen" else "camera"
        where = blooms.get(leaf.id)
        chip.setText(leaf.name + (f" · {where}" if where else " · " + tr("Not in a Bloom")))
        chip.setToolTip(tr("Phone Screen") if kind == "screen" else tr("Phone Camera"))
        chip.setStyleSheet(f"QLabel#usedChip {{ background: {theme.RAISED}; border: 1px solid "
                           f"{theme.SECTION_EDGE}; border-radius: 12px; padding: 7px 14px; "
                           f"color: {theme.TEXT_BRIGHT}; }}")
        flow.addWidget(chip)
    card.add(Block(chips, 4, 4))
    return card


# The top bar: the phone mark and the Away chip ----------------------------------------------------------------------

LOOK_MS = 5000  # the Away chip's minutes, and the phone mark between the link's own changes


class _PhoneMark(QWidget):
    """A round phone button with a blue dot: a phone is linked from anywhere. Press opens Your Phones."""

    SIZE = 38

    def __init__(self, parent: QWidget | None = None):
        from PySide6.QtWidgets import QToolButton

        super().__init__(parent)
        self.setFixedSize(self.SIZE + 4, self.SIZE)
        self.button = QToolButton(self)
        self.button.setFixedSize(self.SIZE, self.SIZE)
        self.button.setIconSize(self.button.size() * 0.47)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dot = _Dot(self)  # (Petal) drawn over the button, whole: the window's own paint sat under it
        self.dot.move(self.SIZE - 10, 0)
        self.dot.raise_()
        self._restyle()

    def _restyle(self) -> None:
        from sprigcast.app.menu_look import line_icon

        self.button.setStyleSheet(f"QToolButton {{ background: {theme.RAISED}; border: 1px solid {theme.SECTION_EDGE};"
                                  f" border-radius: {self.SIZE // 2}px; }}"
                                  f"QToolButton:hover {{ border-color: {theme.TEXT}; }}")
        self.button.setIcon(line_icon("phone", 18, theme.TEXT_BRIGHT))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.button.move(0, 0)
        self.button.lower()
        self.dot.raise_()


BLUE_DOT = "#4f9dff"


class _Dot(QWidget):
    """The phone mark's blue dot, a child of its own on top of the round button."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setFixedSize(12, 12)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event) -> None:  # noqa: N802
        from PySide6.QtGui import QColor, QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.PANEL), 2))
        p.setBrush(QColor(BLUE_DOT))
        p.drawEllipse(1, 1, 10, 10)
        p.end()


class LinkMarks(QWidget):
    """Left of Record: the Away chip (amber, the minutes and Back) while Away is on, and the phone mark while a phone
    is linked from anywhere. Neither shows otherwise, and neither folds on a narrow window."""

    def __init__(self, window):
        from PySide6.QtWidgets import QHBoxLayout, QSizePolicy

        super().__init__()
        self.window_ = window
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.chip = self._away_chip()
        row.addWidget(self.chip)
        self.phone = _PhoneMark(self)
        self.phone.button.clicked.connect(self._open_phones)
        row.addWidget(self.phone)
        self._shown: tuple | None = None
        self._timer = QTimer(self, interval=LOOK_MS)
        self._timer.timeout.connect(self.look)
        self._timer.start()
        self._watching = None
        from sprigcast import away_mode

        away_mode.on_changed(self._away_changed)
        self.look()

    def _away_changed(self, _on: bool) -> None:
        QTimer.singleShot(0, self, self.look)

    def _away_chip(self) -> QWidget:
        from PySide6.QtWidgets import QFrame, QHBoxLayout

        from sprigcast.app.account_ui import _pill
        from sprigcast.app.menu_look import line_mark

        chip = QFrame(self)
        chip.setObjectName("awayChip")
        chip.setStyleSheet(f"QFrame#awayChip {{ background: {theme.PANEL}; border: 2px solid {theme.WARN};"
                           f" border-radius: 19px; }} QFrame#awayChip QLabel {{ background: transparent; }}")
        chip.setFixedHeight(38)
        row = QHBoxLayout(chip)
        row.setContentsMargins(14, 0, 4, 0)
        row.setSpacing(8)
        moon = QLabel(chip)
        line_mark(moon, "moon", 18, theme.WARN)
        row.addWidget(moon)
        word = self.away_word = QLabel(tt("Away||mode"), chip)
        word.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800;")
        row.addWidget(word)
        self.minutes = QLabel(chip)
        self.minutes.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700;")
        row.addWidget(self.minutes)
        self.back = _pill("Back||away", theme.SAVE_COLORS)
        self.back.setParent(chip)
        self.back.clicked.connect(lambda: end_away(self.window_, "the top bar"))
        self.back.clicked.connect(lambda: QTimer.singleShot(0, self, self.look))
        row.addWidget(self.back)
        chip.hide()
        return chip

    def set_compact(self, level: int) -> None:
        """(the header's fit, a 1024-wide window) 1: the chip drops its word; 2: its minutes too (they move to its
        tooltip), so the account picture and Record keep their place (Petal, French at 1024). Its moon and Back stay,
        and its name still says Away for a screen reader."""
        level = int(level)
        self.away_word.setVisible(level < 1)
        self.minutes.setVisible(level < 2)
        self.chip.setToolTip(tt("Away {time}||mode", time=self.minutes.text()) if level >= 2 else "")

    def linked(self) -> list[str]:
        """The phones linked from anywhere right now, by kind."""
        links = links_of(self.window_)
        if links is None:
            return []
        if self._watching is not links:  # (the link starts after the window)
            self._watching = links
            links.changed.connect(self.look)
        out = []
        for link in list(getattr(links, "links", {}).values()):
            if getattr(link, "phones", None):
                out.append(_phone_kind(link.device))
        return out

    def look(self) -> None:
        from sprigcast import away_mode

        away = away_mode.status()
        phones = self.linked()
        shown = (away["away"], away_minutes(away.get("since")) if away["away"] else "", tuple(phones))
        if shown == self._shown:
            return
        was = self._shown
        self._shown = shown
        self.chip.setVisible(away["away"])
        self.minutes.setText(shown[1])
        if self.minutes.isHidden() and away["away"]:  # (the tightest header: its minutes live in the tooltip)
            self.chip.setToolTip(tt("Away {time}||mode", time=shown[1]))
        self.chip.setAccessibleName(tt("Away {time}||mode", time=shown[1]) if away["away"] else "")
        self.phone.setVisible(bool(phones))
        words = "\n".join(tr("{phone}, Connected From Anywhere", phone=p) for p in phones)
        self.phone.button.setToolTip(words)
        self.phone.button.setAccessibleName(words.replace("\n", ". "))
        if was is None or was[2] != shown[2]:
            log.info("phone link: %d phone%s linked from anywhere", len(phones), "" if len(phones) == 1 else "s")
        fit = getattr(self.window_, "_fit_header", None)
        if was is not None and callable(fit):  # (Record and Go Live ran off a 1024-wide bar when the chip came)
            QTimer.singleShot(0, self, fit)
        shown_now = away["away"] or bool(phones)
        action = getattr(self, "action", None)  # (in a tool bar its action shows it: the widget alone lost its place)
        if action is not None:
            action.setVisible(shown_now)
        else:
            self.setVisible(shown_now)

    def _open_phones(self) -> None:
        from sprigcast.app.phone_guests import open_phone_guests

        QTimer.singleShot(0, self, lambda: open_phone_guests(self.window_, "phones"))


# Let This Phone In? with Control From Anywhere on ------------------------------------------------------------------

def _main_window():
    from PySide6.QtWidgets import QApplication

    return next((w for w in QApplication.topLevelWidgets() if hasattr(w, "control") and hasattr(w, "collection")),
                None)


def let_in_anywhere(window, device_id: str) -> bool:
    """Allow with Control From Anywhere on: the phone the service names (Myrtle's PR 3205) is switched on at once
    (Honeysuckle pairs under that id). Without a name (an older service) it's left off and the log says so. Never
    logs the phone or the code."""
    window = window or _main_window()
    if not device_id:
        log.info("phone link: the phone was let in, but the service didn't name it: Control From Anywhere left off")
        return False
    return set_anywhere(window, device_id, True, "Let This Phone In?")
