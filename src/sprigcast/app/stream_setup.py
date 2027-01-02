"""Stream Setup (Petal CHAT-SETUP-SPEC, user OK 2026-12-29): one window for everything a stream needs, in four steps.

    Channels      each platform once: signed in, what works there (Stream, Chat, Alerts), and whether you go live on it
    Your Stream   title, category and tags, the same on every channel or one by one
    Picture       Smooth, Best for This PC (Optimize's own answer) or Sharp; the shape; an upload test
    Ready         what's still missing, each with the button that fixes it, and a hidden test on Twitch

First start, the Chat panel, Settings and Live's + Add all open it (MainWindow.open_stream_setup). The steps open in
any order and Next is never held back. Done saves and never goes live. Cancel leaves the switches as they were;
signing in, and what a channel's own pop-up saved, stay.

Everything slow runs on workers that get plain values only, never this window (stream_details_dialog.Jobs).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QSettings, QStringListModel, Qt, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, optimize, platform_logos, theme
from sprigcast.app.card import FIELD_STYLE, CardDialog
from sprigcast.app.chat_connect import link_button
from sprigcast.app.go_live_sheet import OWN_TITLE, own_title, with_shared
from sprigcast.app.live_stage import Switch
from sprigcast.app.moderation_pages import Card, button, words, wrapped
from sprigcast.app.segmented import Segmented
from sprigcast.app.signin_dialog import FOOT_SHAPE, tick
from sprigcast.app.stream_details_dialog import SEARCH_WAIT_MS, Jobs, best_first
from sprigcast.core.lang import tr, tt
from sprigcast.output import stream_details as sd
from sprigcast.output.stream import SERVICES, SHOW_ALL, TOP_SERVICES

log = logging.getLogger(__name__)

STEPS = ("Destinations", "Your Stream", "Picture", "Ready")  # (Petal B5 18) one word for where a stream goes
CHANNELS, STREAM, PICTURE, READY = range(4)
FIRST = ("twitch", "youtube", "kick", "tiktok")  # always listed, set up or not
WIDE, TALL, RAIL = 880, 402, 184
CHANNEL_H, ROW_H, PICK_H = 60, 56, 78
SMOOTH, SHARP = (720, 60), (1080, 60)


def fps_words(step: tuple[int, int]) -> str:
    return f"{step[0]}p · {step[1]} FPS"


def picture_cards(best: tuple[int, int] | None) -> list[tuple[str, tuple[int, int] | None]]:
    """(name, step), lightest first. Smooth is always lighter than Best and Sharp always more, so one that would
    be Best over again isn't shown. best None: this PC is still being checked."""
    if best is None:
        return [("Smooth", SMOOTH), ("Best for This PC", None), ("Sharp", SHARP)]
    at = optimize.LADDER.index(best)
    lower = SMOOTH if at < optimize.LADDER.index(SMOOTH) else \
        optimize.LADDER[at + 1] if at + 1 < len(optimize.LADDER) else None
    cards: list[tuple[str, tuple[int, int] | None]] = []
    if lower is not None:
        cards.append(("Smooth" if lower[1] >= 60 else "Lighter", lower))
    cards.append(("Best for This PC", best))
    if best != SHARP:
        cards.append(("Sharp", SHARP))
    return cards


def check_pc(p: optimize.PcProfile) -> optimize.PcProfile:
    """(On a worker.) Optimize's own checks, without the upload test. One that fails never stops the rest."""
    for check in optimize.CHECKS:
        if check.background and check.key != "upload" and check.when(p):
            try:
                check.run(p)
            except Exception:  # noqa: BLE001
                log.warning("stream setup: the %s check failed", check.key, exc_info=True)
    return p


def test_upload(p: optimize.PcProfile) -> int | None:
    """(On a worker.) Optimize's upload test: kbps, or None when it couldn't be measured."""
    check = next(c for c in optimize.CHECKS if c.key == "upload")
    p.upload_kbps = None
    check.run(p)
    return p.upload_kbps


def test_twitch(collection) -> str:
    """(On a worker.) A few seconds of Twitch's own bandwidth test: it takes the stream and viewers never see it.
    "" when Twitch got it, "key" when there's no key to send with, "sent" when Twitch didn't take the stream."""
    from sprigcast.output import upload_test

    key = upload_test.twitch_key(collection)
    if not key:
        return "key"
    return "" if upload_test.twitch_upload(key) else "sent"


def send_details(service: str, title: str, category: str, tags: str, key_ref: str | None) -> str:
    """(On a worker.) What was typed, to one platform. "" when it's there now; the category's name when that
    platform has none called that (the rest was sent). Raises DetailsError with words for the person."""
    details = sd.load(service, key_ref)
    new = with_shared(service, details, title, category, tags, sd.search_categories)
    if not tags.strip() and details.tags:  # emptied here, so emptied there
        new = new or sd.Details(**{**details.__dict__, "note": ""})
        new.tags = []
    if new is not None:
        sd.save(service, new, "", key_ref)
    now = (new or details).category or ""
    missed = category and service in ("twitch", "kick") and now.lower() != category.lower()
    return category if missed else ""


def _picture(name: str, colour: str, size: int) -> QLabel:
    mark = QLabel()
    mark.setPixmap(icons.pixmap(name, colour, size))
    mark.setStyleSheet("background: transparent;")
    return mark


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


def _end(rows: list[QFrame]) -> None:
    """No line under the last row that shows."""
    shown = [row for row in rows if not row.isHidden()]
    for row in shown:
        name = "modRowLast" if row is shown[-1] else "modRow"
        if row.objectName() != name:
            row.setObjectName(name)
            row.style().unpolish(row)
            row.style().polish(row)


def _row(last: bool = False, height: int = ROW_H) -> tuple[QFrame, QHBoxLayout]:
    row = QFrame()
    row.setObjectName("modRowLast" if last else "modRow")
    row.setFixedHeight(height)
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(10)
    return row, line


class _Works(QWidget):
    """One of a channel's three: a ✓ and its name when it works, a quiet dash when it doesn't yet."""

    def __init__(self, name: str, on: bool, width: int):
        super().__init__()
        self.on = on
        self.setFixedWidth(width)
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(7)
        mark = QLabel()
        mark.setPixmap(tick(13) if on else icons.pixmap("minus", theme.MUTED, 13))
        mark.setFixedWidth(15)
        mark.setStyleSheet("background: transparent;")
        line.addWidget(mark)
        line.addWidget(words(tt(name), 13, 700, theme.TEXT_BRIGHT if on else theme.MUTED))
        line.addStretch(1)
        self.setAccessibleName(f"{tt(name)}: {tr('On') if on else tr('Off')}")


class ChannelRow(QFrame):
    """A platform (or one of your destinations). A click anywhere but its own button opens what it's set to."""

    def __init__(self, setup: StreamSetup, service: str, output, label: str):
        super().__init__()
        self.setup, self.service, self.output = setup, service, output
        self.setObjectName("channelRow")
        self.setFixedHeight(CHANNEL_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setStyleSheet(f"#channelRow {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
                           f" }} #channelRow:hover, #channelRow:focus {{ background: {theme.RAISED}; }}")
        line = QHBoxLayout(self)
        line.setContentsMargins(14, 0, 14, 0)
        line.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(platform_logos.tile(service, 28))
        logo.setFixedSize(28, 28)
        logo.setStyleSheet("background: transparent;")
        line.addWidget(logo)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addStretch(1)
        text.addWidget(words(label, 14, 800, theme.TEXT_BRIGHT))
        who = setup.account_of(service, output)
        if who:
            under = words("", 12, 600, theme.LABEL)
            under.setTextFormat(Qt.TextFormat.PlainText)
            under.setText(under.fontMetrics().elidedText(who, Qt.TextElideMode.ElideRight, 210))
            under.setToolTip(who)
            text.addWidget(under)
        text.addStretch(1)
        line.addLayout(text, 1)
        self.works: dict[str, _Works] = {}
        for name, on in setup.works(service, output).items():
            self.works[name] = _Works(name, on, setup.tick_width(name))
            line.addWidget(self.works[name])
        self.switch = self.press = None
        side = QHBoxLayout()
        side.setContentsMargins(0, 0, 0, 0)
        side.addStretch(1)
        if setup.key_ready(service, output):
            self.switch = Switch()
            self.switch.setChecked(output is not None and bool(output.enabled))
            self.switch.setAccessibleName(tr("Go live on {place}", place=label))
            self.switch.setToolTip(tr("Go live on {place}", place=label))
            self.switch.toggled.connect(lambda on: setup.switched(self, on))
            side.addWidget(self.switch)
        else:
            signs = setup.can_sign_in(service)
            self.press = button("Sign In" if signs else "Add Key", "good" if signs else "plain")
            self.press.setAutoDefault(False)
            self.press.setAccessibleName(f"{self.press.text()}: {label}")
            self.press.clicked.connect(lambda _=False: setup.sign_in(service) if signs else setup.open_channel(service, output))
            side.addWidget(self.press)
        holder = QWidget()
        holder.setLayout(side)
        holder.setMinimumWidth(setup.side_width())
        line.addWidget(holder)
        self.setAccessibleName(label)

    def opened(self) -> None:
        if self.output is None and self.setup.can_sign_in(self.service) and self.press is not None:
            self.setup.sign_in(self.service)
        elif self.output is not None or self.press is not None:
            self.setup.open_channel(self.service, self.output)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            QTimer.singleShot(0, self, self.opened)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            event.accept()
            QTimer.singleShot(0, self, self.opened)
            return
        super().keyPressEvent(event)


class PictureCard(QPushButton):
    def __init__(self, name: str, step: tuple[int, int] | None):
        super().__init__()
        self.step = step
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(PICK_H)
        self.setObjectName("pictureCard")
        self.setStyleSheet(
            f"QPushButton#pictureCard {{ background: {theme.RAISED}; border: 1px solid {theme.CARD_EDGE};"
            f" border-radius: 12px; min-height: {PICK_H - 2}px; max-height: {PICK_H - 2}px; padding: 0px; }}"
            f"QPushButton#pictureCard:hover {{ background: {theme.RAISED_HOVER}; }}"
            f"QPushButton#pictureCard:checked {{ border: 2px solid {theme.ACCENT}; }}"
            f"QPushButton#pictureCard:focus {{ border-color: {theme.ACCENT}; }}")
        box = QVBoxLayout(self)
        box.setContentsMargins(14, 0, 10, 0)
        box.setSpacing(3)
        box.addStretch(1)
        self.name = wrapped(tt(name), 14, 800, theme.TEXT_BRIGHT)
        self.under = words(fps_words(step) if step else tr("Checking…"), 13, 600, theme.LABEL)
        for label in (self.name, self.under):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            box.addWidget(label)
        box.addStretch(1)
        self.setAccessibleName(f"{self.name.text()}: {self.under.text()}")


class StreamSetup(CardDialog):
    """modal(StreamSetup(main window, step)) → Accepted when Done saved."""

    GIVES_BACK = True

    def __init__(self, host, step: int = CHANNELS, first: bool = False, record: bool = False):
        super().__init__("Stream Setup", host if isinstance(host, QWidget) else None, width=WIDE + 40)
        self.host, self.collection, self.first = host, host.collection, first
        self.records = record or bool(self.collection.recording.record_when_live)
        self.had_streams = bool(self._streams())
        self.jobs = Jobs(self)
        self.was_on = {o.id: bool(o.enabled) for o in self._streams()}
        self.made: list[str] = []  # destinations a switch made here: gone again on Cancel
        self.paste_link = False  # closed by Paste a Chat Link: the Chat panel asks for it then
        self._sending = 0
        self._failed: list[str] = []
        self._missed: list[str] = []
        self._closing = False
        self.flat_shell()
        self._head.layout().insertWidget(0, _picture("broadcast", theme.TEXT, 22))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        whole = QFrame()
        whole.setFixedHeight(TALL)
        line = QHBoxLayout(whole)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        line.addWidget(self._rail())
        self.pages = QStackedWidget()
        self.pages.setObjectName("setupWell")
        self.pages.setStyleSheet(f"#setupWell {{ background: {theme.BG}; border: none; }}")
        line.addWidget(self.pages, 1)
        self.body.addWidget(whole)
        self.boxes = [self._page() for _ in STEPS]
        self._foot()
        self._channels_page()
        self._stream_page()
        self._picture_page()
        self._ready_page()
        self.go(step)
        if first:
            self._check_pc()  # a new setup gets Best for This PC, even if Picture is never opened

    # The frame ----------------------------------------------------------------------------------------------

    def _rail(self) -> QFrame:
        rail = QFrame()
        rail.setObjectName("setupRail")
        rail.setFixedWidth(RAIL)
        rail.setStyleSheet(f"#setupRail {{ background: transparent; border: none; border-right: 1px solid {theme.PANE_LINE}; }}"
                           "QPushButton#setupStep { background: transparent; border: 1px solid transparent;"
                           " border-radius: 10px; padding: 0px; min-height: 32px; max-height: 32px; }"
                           f"QPushButton#setupStep:hover {{ background: {theme.RAISED}; }}"
                           f"QPushButton#setupStep:checked {{ background: {theme.RAISED}; border-color: {theme.CARD_EDGE}; }}"
                           f"QPushButton#setupStep:focus {{ border-color: {theme.ACCENT}; }}")
        box = QVBoxLayout(rail)
        box.setContentsMargins(8, 12, 8, 12)
        box.setSpacing(2)
        group = QButtonGroup(rail)
        self.steps: list[QPushButton] = []
        self._numbers: list[QLabel] = []
        for n, name in enumerate(STEPS):
            step = QPushButton()
            step.setObjectName("setupStep")
            step.setCheckable(True)
            step.setAutoDefault(False)
            step.setCursor(Qt.CursorShape.PointingHandCursor)
            step.setAccessibleName(tt(name))
            line = QHBoxLayout(step)
            line.setContentsMargins(8, 0, 6, 0)
            line.setSpacing(9)
            number = QLabel(str(n + 1))
            number.setFixedSize(20, 20)
            number.setAlignment(Qt.AlignmentFlag.AlignCenter)
            line.addWidget(number)
            label = words(tt(name), 13, 700, theme.TEXT_BRIGHT)
            line.addWidget(label, 1)
            for part in (number, label):
                part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            step.clicked.connect(lambda _=False, n=n: self.go(n))
            group.addButton(step)
            box.addWidget(step)
            self.steps.append(step)
            self._numbers.append(number)
        box.addStretch(1)
        return rail

    def _page(self) -> QVBoxLayout:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea, #setupPage { background: transparent; border: none; }"
                             " QScrollArea > QWidget#qt_scrollarea_viewport { background: transparent; }"
                             + theme.SCROLL_BARS)
        page = QWidget()
        page.setObjectName("setupPage")
        box = QVBoxLayout(page)
        box.setContentsMargins(14, 14, 14, 14)
        box.setSpacing(10)
        scroll.setWidget(page)
        self.pages.addWidget(scroll)
        return box

    def _foot(self) -> None:
        self.next_button = self.add_buttons("Next")
        self.next_button.clicked.disconnect()
        self.next_button.clicked.connect(lambda _=False: self._next())
        self.back_button = self.button_row.itemAt(1).widget()
        self.back_button.clicked.disconnect()
        self.back_button.clicked.connect(lambda _=False: self._back())
        self.test_button = QPushButton(tt("Test Twitch"))
        self.test_button.setStyleSheet(theme.button_style(17, "7px 18px") + theme.APPLY_COLORS)
        self.test_button.setAutoDefault(False)
        self.test_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.test_button.setToolTip(tr("Sends a few seconds that viewers never see."))
        self.test_button.clicked.connect(lambda _=False: self._test_twitch())
        self.button_row.insertWidget(0, self.test_button)
        self.told = words("", 13, 700, theme.WARN)
        self.told.setWordWrap(True)
        self.button_row.insertWidget(1, self.told, 1)
        for press in (self.next_button, self.back_button, self.test_button):
            press.setStyleSheet(press.styleSheet() + FOOT_SHAPE)

    @property
    def step(self) -> int:
        return self.pages.currentIndex()

    def go(self, step: int) -> None:
        self._say("")
        self.pages.setCurrentIndex(step)
        for n, (line, number) in enumerate(zip(self.steps, self._numbers)):
            here = n == step
            line.setChecked(here)
            number.setStyleSheet(
                f"background: {theme.ACCENT}; color: {theme.ACCENT_TEXT}; border: none; border-radius: 10px;" if here else
                f"background: transparent; color: {theme.LABEL}; border: 1px solid {theme.LABEL}; border-radius: 10px;")
            number.setStyleSheet(number.styleSheet() + " font-size: 11px; font-weight: 800;")
        self.back_button.setText(tt("Cancel") if step == CHANNELS else tt("Back"))
        self.next_button.setText(tt("Done") if step == READY else tt("Next"))
        self.test_button.setVisible(step == READY and self._twitch_ready())
        {CHANNELS: self.show_channels, STREAM: self.show_stream, PICTURE: self.show_picture, READY: self.show_ready}[step]()

    def _next(self) -> None:
        if self.step < READY:
            self.go(self.step + 1)
        else:
            self.save()

    def _back(self) -> None:
        if self.step == CHANNELS:
            self.reject()
        else:
            self.go(self.step - 1)

    def _say(self, text: str, good: bool = False) -> None:
        self.told.setStyleSheet(f"color: {theme.ACCENT if good else theme.WARN}; font-size: 13px; font-weight: 700;"
                                " background: transparent;")
        self.told.setText(text)

    def _streams(self) -> list:
        return [o for o in self.collection.outputs if o.type == "stream"]

    def _busy(self) -> bool:
        """Live, recording or keeping clips: the picture stays as it is until that stops."""
        return any(getattr(self.host, name, None) is not None for name in ("streaming", "recording", "replay"))

    # 1 Channels ---------------------------------------------------------------------------------------------

    def _channels_page(self) -> None:
        box = self.boxes[CHANNELS]
        self.channels = Card("Destinations")
        self.channels.body.setContentsMargins(0, 0, 0, 0)
        box.addWidget(self.channels)
        links = QHBoxLayout()
        links.setSpacing(18)
        self.names_link = link_button(tr("Chat Names"))
        self.names_link.clicked.connect(lambda _=False: self._chat_names())
        self.paste_button = link_button(tr("Paste a Chat Link"))
        self.paste_button.clicked.connect(lambda _=False: self._paste())
        links.addStretch(1)
        links.addWidget(self.names_link)
        links.addWidget(self.paste_button)
        links.addStretch(1)
        box.addLayout(links)
        box.addStretch(1)
        self.rows: list[ChannelRow] = []

    def _listed(self) -> list[tuple[str, object, str]]:
        """(platform, its destination or None, its name): yours in your own order, then the ones not set up yet."""
        streams = self._streams()
        services = [o.service or "custom" for o in streams]
        out = []
        for output, service in zip(streams, services):
            label = tr(SERVICES.get(service, SERVICES["custom"]).label)
            if services.count(service) > 1:
                label += " · " + (tt("Vertical") if output.canvas == "vertical" else tt("Horizontal"))
            out.append((service, output, label))
        return out + [(s, None, tr(SERVICES[s].label)) for s in FIRST if s not in services]

    def show_channels(self) -> None:
        self._reading = self._chats()
        _clear(self.channels.body)
        self.rows = []
        for service, output, label in self._listed():
            row = ChannelRow(self, service, output, label)
            self.rows.append(row)
            self.channels.body.addWidget(row)
            row.show()
        foot = QFrame()
        line = QHBoxLayout(foot)
        line.setContentsMargins(8, 5, 14, 5)
        self.add = link_button("+ " + tt("Add"))
        self.add.setAccessibleName(tr("Add a Destination"))
        self.add.clicked.connect(lambda _=False: self._add_menu())
        line.addWidget(self.add)
        line.addStretch(1)
        self.channels.body.addWidget(foot)
        foot.show()

    def _chats(self) -> dict[str, str]:
        """Platform -> channel for every chat being read, less those waiting for a sign-in."""
        panel = getattr(self.host, "chat_panel", None)
        if panel is None:
            return {}
        needs = panel.needs()
        return {p: n for p, n in panel.reading().items() if not (p in needs and needs[p][1])}

    def tick_width(self, name: str) -> int:
        probe = words(tt(name), 13, 700)
        probe.ensurePolished()
        return max(82, probe.sizeHint().width() + 34)

    def side_width(self) -> int:
        return max(button(name).sizeHint().width() for name in ("Sign In", "Add Key"))

    def account_of(self, service: str, output) -> str:
        name = (output.account if output is not None else "") or sd.account(service) or self._reading.get(service, "")
        if name.startswith(("v:", "channel/")) or (service == "tiktok" and not name.startswith("@")):
            return ""  # an id, or TikFinity's own name for it: nothing you'd know it by
        return name

    def key_ready(self, service: str, output) -> bool:
        """It could go live: only its switch is left."""
        if output is None:
            return service == "twitch" and bool(sd.account(service))  # its account gives the key
        from sprigcast.app.destinations import problem

        return not (problem(output, self.collection, self.host._has_key) or "").startswith("Needs")

    def works(self, service: str, output) -> dict[str, bool]:
        """What works there now. Chat and Alerts only where SprigCast can read them; alerts come with the chat."""
        out = {"Stream": self.key_ready(service, output)}
        if service in FIRST:
            out["Chat"] = out["Alerts"] = service in self._reading
        return out

    def can_sign_in(self, service: str) -> bool:
        from sprigcast.output import service_signin

        # (signing in to TikTok only says who you are: its key is still pasted)
        return service == "twitch" or service in ("youtube", "kick") and service_signin.available(service)

    def switched(self, row: ChannelRow, on: bool) -> None:
        output = row.output
        if output is None:
            before = {o.id for o in self._streams()}
            self.host._new_destination(row.service)
            made = [o for o in self._streams() if o.id not in before]
            self.made += [o.id for o in made]
            QTimer.singleShot(0, self, self.show_channels)
        elif getattr(self.host, "streaming", None) is not None:
            self.host._on_stream_toggled(output.id, on)  # live: it starts or stops there and then
            self.was_on[output.id] = on
        else:
            output.enabled = on

    def sign_in(self, service: str) -> None:
        self.host.chat_panel.sign_in(service, self)
        self._after_change()

    def open_channel(self, service: str, output) -> None:
        """Today's pop-up for that destination: key, server and the rest. One that isn't there yet is made first."""
        if output is not None:
            ready = self.key_ready(service, output)
            self.host._open_place(output.id, None if ready else "stream", self, key_open=not ready)
        else:
            made = self.host._new_destination(service)
            if made is not None:
                saved = self.host._open_place(made, "stream", self)
                self.host._settle_new_place(made, saved)
                if saved and SERVICES[service].canvas == "vertical" and self.shape.value() == "horizontal":
                    self.shape.set_value("both")  # (user 2026-12-04) TikTok gets a tall picture; the rest stay wide
        self._after_change()

    def _after_change(self) -> None:
        """Something was saved elsewhere: what it says now is what Cancel goes back to."""
        now = {o.id: bool(o.enabled) for o in self._streams()}
        self.was_on = {i: self.was_on.get(i, on) for i, on in now.items() if i not in self.made}
        self._loaded.clear()
        self.go(self.step)

    def _add_menu(self) -> None:
        """+ Add: the Add a Destination window (user 01-02, Petal pick 1), as on Live and in Settings."""
        if hasattr(self.host, "_new_destination") and hasattr(self.host, "_open_place"):
            from sprigcast.app.add_destination import open_add_destination

            log.info("stream setup: + Add opens Add a Destination")
            open_add_destination(self.host, self)
            self._after_change()
            return
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        for key in (*TOP_SERVICES, "custom"):
            label = SERVICES[key].label
            menu.addAction(platform_logos.icon(key, 18, "RT" if key == "custom" else label[:2]), tr(label)).triggered.connect(
                lambda _=False, k=key: QTimer.singleShot(0, self, lambda: self._add_place(k)))
        menu.addSeparator()
        menu.addAction(tt(SHOW_ALL)).triggered.connect(lambda: QTimer.singleShot(0, self, self._add_any))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.add.mapToGlobal(self.add.rect().bottomLeft()))
        self.add_menu = menu

    def _add_any(self) -> None:
        from sprigcast.app.place_picker import pick_place

        key = pick_place(self)
        if key:
            self._add_place(key)

    def _add_place(self, service: str) -> None:
        if service in FIRST and self.can_sign_in(service) and not any(o.service == service for o in self._streams()):
            self.sign_in(service)  # the sign-in makes its destination
        else:
            self.open_channel(service, None)

    def _chat_names(self) -> None:
        self.host.chat_panel.ask_names(self)
        self.show_channels()

    def _paste(self) -> None:
        self.paste_link = True
        self.reject()

    # 2 Your Stream ------------------------------------------------------------------------------------------

    def _stream_page(self) -> None:
        box = self.boxes[STREAM]
        self.stream_card = Card("Your Stream")
        box.addWidget(self.stream_card)
        self.pick_holder, line = _row(height=ROW_H)
        line.addWidget(words(tt("Channel"), 14, 700, theme.TEXT_BRIGHT))
        line.addStretch(1)
        self.pick_line = line
        self.pick: Segmented | None = None
        self.stream_card.body.addWidget(self.pick_holder)
        self.title, self.title_row = self._field("Title", "What's today's stream?", 340)
        self.category, self.category_row = self._field("Category", "Just Chatting", 230)
        self.tags, self.tags_row = self._field("Tags", "Cozy, English", 230)
        same, line = _row(last=True)
        line.addWidget(words(tt("Same on Every Channel"), 14, 700, theme.TEXT_BRIGHT))
        line.addStretch(1)
        self.same = Switch()
        self.same.setAccessibleName(tt("Same on Every Channel"))
        line.addWidget(self.same)
        self.same_row = same
        self.stream_card.body.addWidget(same)
        self.nobody = QFrame()
        line = QHBoxLayout(self.nobody)
        line.setContentsMargins(0, 13, 0, 9)
        line.addWidget(words(tr("Sign In on Channels First"), 14, 700, theme.TEXT_BRIGHT), 1)
        to = button("Destinations")
        to.setAutoDefault(False)
        to.clicked.connect(lambda _=False: self.go(CHANNELS))
        line.addWidget(to)
        self.stream_card.body.addWidget(self.nobody)
        box.addStretch(1)

        self._model = QStringListModel(self)
        completer = QCompleter(self._model, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.activated.connect(lambda _: QTimer.singleShot(0, self, self._typed))  # (once the box holds the pick)
        self.category.setCompleter(completer)
        self.category.textEdited.connect(lambda _: self._look.start())
        self._look = QTimer(self)
        self._look.setSingleShot(True)
        self._look.setInterval(SEARCH_WAIT_MS)
        self._look.timeout.connect(self._search)
        for field in (self.title, self.category, self.tags):
            field.textEdited.connect(lambda _: self._typed())
        # what each platform has, read once; what was typed, by platform ("" = every channel)
        self._loaded: dict[str, sd.Details | None] = {}
        self.typed: dict[str, tuple[str, str, str]] = {}
        self._mine = ""
        self.same.setChecked(not any(own_title(s) for s in sd.SERVICES))
        self.same.toggled.connect(lambda _: self._same_changed())

    def _field(self, name: str, hint: str, width: int) -> tuple[QLineEdit, QFrame]:
        row, line = _row()
        line.addWidget(words(tt(name), 14, 700, theme.TEXT_BRIGHT))
        line.addStretch(1)
        edit = QLineEdit()
        edit.setPlaceholderText(tr(hint))
        edit.setStyleSheet(FIELD_STYLE)
        edit.setFixedSize(width, 34)
        edit.setAccessibleName(tt(name))
        line.addWidget(edit)
        self.stream_card.body.addWidget(row)
        return edit, row

    def signed(self) -> list[str]:
        """The platforms whose title can be set: signed in, and one you go live on (or any, before you've picked)."""
        able = [s for s in sd.SERVICES if sd.account(s)]
        on = {sd.base_service(o.service or "") for o in self._streams() if o.enabled}
        return [s for s in able if s in on] or able

    def show_stream(self) -> None:
        signed = self.signed()
        same = self.same.isChecked() or len(signed) < 2
        self.nobody.setVisible(not signed)
        self.same_row.setVisible(len(signed) > 1)
        self.pick_holder.setVisible(not same)
        if self._mine not in signed:
            self._mine = signed[0] if signed else ""
        if self.pick is None or list(self.pick.buttons) != signed:
            if self.pick is not None:
                self.pick.hide()
                self.pick.deleteLater()
                self.pick = None
            if len(signed) > 1:
                self.pick = Segmented([(s, sd.LABELS[s]) for s in signed], self._mine)
                self.pick.picked.connect(self._other)
                self.pick_line.addWidget(self.pick)
        about = signed if same else [self._mine]
        has_category = any(s in ("twitch", "kick") for s in about)  # YouTube's own list is in its Stream Details
        self.category_row.setVisible(has_category)
        for row in (self.title_row, self.tags_row):
            row.setVisible(bool(signed))
        _end([self.pick_holder, self.title_row, self.category_row, self.tags_row, self.same_row])
        for service in signed:
            if service not in self._loaded:
                self._loaded[service] = None
                self.jobs.run(sd.load, service, self._key_ref(service),
                              done=lambda got, error, s=service: self._got(s, got, error))
        self._fill()

    def _key_ref(self, service: str) -> str | None:
        from sprigcast.app.stream_details_dialog import places_for

        return next((p.key_ref for p in places_for(self._streams()) if p.service == service), None) \
            if service == "youtube" else None

    def _got(self, service: str, details, error) -> None:
        if error is not None or details is None:
            self._loaded.pop(service, None)  # asked again the next time the step opens
            if isinstance(error, sd.NeedsSignIn):
                return
            if self.step == STREAM and error is not None:
                self._say(str(error))
            return
        self._loaded[service] = details
        if self.step == STREAM:
            self._fill()

    def _about(self) -> str:
        """Whose values the boxes hold: "" = every channel's."""
        return "" if self.same.isChecked() or len(self.signed()) < 2 else self._mine

    def _fill(self) -> None:
        """The boxes: what was typed for them, else what the platform has now. Never over a box being typed in."""
        about = self._about()
        values = self.typed.get(about)
        if values is None:
            have = self._loaded.get(about) if about else next(
                (d for d in (self._loaded.get(s) for s in self.signed()) if d is not None and d.title), None)
            values = (have.title, have.category, ", ".join(have.tags)) if have is not None else ("", "", "")
            if not values[1] and not about:  # the first has none (YouTube): the one that does
                values = (values[0], next((d.category for d in self._loaded.values() if d is not None and d.category), ""),
                          values[2])
        for field, value in zip((self.title, self.category, self.tags), values):
            if field.text() != value:
                field.setText(value)

    def _typed(self) -> None:
        self.typed[self._about()] = (self.title.text().strip(), self.category.text().strip(), self.tags.text().strip())

    def _other(self, service: str) -> None:
        self._mine = service
        self.show_stream()

    def _same_changed(self) -> None:
        if self.same.isChecked():  # what's in front of you now goes to every channel
            self.typed[""] = (self.title.text().strip(), self.category.text().strip(), self.tags.text().strip())
        self.show_stream()

    def _search(self) -> None:
        text = self.category.text().strip()
        about = [self._about()] if self._about() else self.signed()
        service = next((s for s in about if s in ("twitch", "kick")), None)
        if len(text) >= 2 and service is not None:
            self.jobs.run(sd.search_categories, service, text, done=lambda found, error: self._found(text, found, error))

    def _found(self, text: str, found, error) -> None:
        if error is not None or self.category.text().strip() != text:
            return
        self._model.setStringList(best_first([name for _, name in found or []], text))
        if found and self.category.hasFocus():
            completer = self.category.completer()
            completer.setCompletionPrefix(text)
            completer.complete()

    def to_send(self) -> list[tuple[str, str, str, str, str | None]]:
        """(platform, title, category, tags, key_ref) for what was changed here. Nothing typed: nothing sent."""
        out = []
        same = self.same.isChecked() or len(self.signed()) < 2
        for service in self.signed():
            values = self.typed.get("" if same else service)
            if values is not None:
                out.append((service, *values, self._key_ref(service)))
        return out

    # 3 Picture ----------------------------------------------------------------------------------------------

    def _picture_page(self) -> None:
        box = self.boxes[PICTURE]
        card = Card("Picture")
        box.addWidget(card)
        self.profile: optimize.PcProfile | None = None
        self.best: tuple[int, int] | None = None
        self.picked: tuple[int, int] | None = None  # by you, here: it's put to use on Done
        self.checking = False
        self.cards_holder = QFrame()
        self.cards_line = QHBoxLayout(self.cards_holder)
        self.cards_line.setContentsMargins(0, 12, 0, 12)
        self.cards_line.setSpacing(10)
        self.cards_holder.setObjectName("modRow")
        card.body.addWidget(self.cards_holder)
        self.cards: list[PictureCard] = []
        self.still = words(tr("Stop streaming and recording to change these."), 13, 700, theme.WARN)
        self.still.setContentsMargins(0, 8, 0, 8)
        card.body.addWidget(self.still)
        shape, line = _row()
        line.addWidget(words(tt("Shape"), 14, 700, theme.TEXT_BRIGHT))
        line.addStretch(1)
        self.shape = Segmented([("horizontal", "Horizontal"), ("vertical", "Vertical"), ("both", "Both")], self.host.canvas_choice())
        line.addWidget(self.shape)
        shape.setVisible({c.id for c in self.collection.canvases} >= {"horizontal", "vertical"})
        self.shape_row = shape
        card.body.addWidget(shape)
        upload, line = _row()
        line.addWidget(words(tt("Check My Upload Speed"), 14, 700, theme.TEXT_BRIGHT))
        line.addStretch(1)
        self.speed = words("", 13, 700, theme.LABEL)
        line.addWidget(self.speed)
        self.speed_button = button("Test", "sky")
        self.speed_button.setAutoDefault(False)
        self.speed_button.clicked.connect(lambda _=False: self._test_speed())
        line.addWidget(self.speed_button)
        self.upload_row = upload
        card.body.addWidget(upload)
        hand, line = _row(last=True)
        line.addWidget(words(tt("Set It by Hand"), 14, 700, theme.TEXT_BRIGHT))
        line.addStretch(1)
        self.hand_size = words("", 13, 700, theme.LABEL)
        line.addWidget(self.hand_size)
        self.hand_button = button("Open")
        self.hand_button.setAutoDefault(False)
        self.hand_button.clicked.connect(lambda _=False: self._by_hand())
        line.addWidget(self.hand_button)
        self.hand_row = hand
        card.body.addWidget(hand)
        box.addStretch(1)
        self._show_cards()

    def show_picture(self) -> None:
        busy = self._busy()
        self.still.setVisible(busy)
        self.shape.setEnabled(not busy)
        self.hand_row.setVisible(bool(self._streams()))
        _end([self.cards_holder, self.shape_row, self.upload_row, self.hand_row])
        self.speed_button.setEnabled(not busy and not self.speed_testing)
        if self.profile is None:
            self._check_pc()
        self._show_cards()

    speed_testing = False

    def _check_pc(self) -> None:
        if self.checking or self.profile is not None or self._busy():
            return
        self.checking = True
        p = optimize.PcProfile(wants_stream=True, wants_record=self.records)
        p.extra["collection"] = self.collection
        p.extra["proven_kbps"] = optimize.load_proven(QSettings())
        p.extra["stream_history"] = optimize.load_history(QSettings())
        p.extra[optimize.SAMPLES] = []
        known = int(QSettings().value(optimize.MEASURED, 0) or 0)
        p.upload_kbps = known or None
        if known:
            self._say_speed(known)
        for check in optimize.CHECKS:  # which encoder this PC has: read on this thread, as Optimize does
            if not check.background and check.when(p):
                try:
                    check.run(p)
                except Exception:  # noqa: BLE001
                    log.warning("stream setup: the %s check failed", check.key, exc_info=True)
        self._sampler = QTimer(self)
        self._sampler.setInterval(1000)
        self._sampler.timeout.connect(lambda: p.extra[optimize.SAMPLES].append(dict(self.host._load_now())))
        self._sampler.start()
        self.jobs.run(check_pc, p, done=self._checked)

    def _checked(self, profile, error) -> None:
        self._sampler.stop()
        self.checking = False
        if profile is None:
            log.warning("stream setup: the PC check failed: %s", error)
            return
        self.profile = profile
        self._work_out()
        if self._closing:
            self._closing = False
            self.save()

    def _work_out(self) -> None:
        self.best = optimize.recommended_step(self.profile, self.collection)
        if (self.first or not self.had_streams) and self.picked is None:
            self.picked = self.best
        log.info("stream setup: best for this PC is %s", fps_words(self.best))
        self._show_cards()

    def _plan(self, step: tuple[int, int]) -> optimize.Plan:
        """Optimize's plan with that card picked: what it would change, for these destinations."""
        from sprigcast.app import lowend

        self.profile.extra[optimize.QUALITY] = step
        try:
            return optimize.plan(self.profile, self.collection, lowend.waiting_fps())
        finally:
            self.profile.extra.pop(optimize.QUALITY, None)

    def sizes(self) -> list[tuple[int, int]]:
        """(short side, fps) your destinations send now, each once."""
        canvases = {c.id: c for c in self.collection.canvases}
        out = {}
        for o in self._streams():
            canvas = canvases.get(o.canvas)
            if canvas is not None:
                out[min(o.size or canvas.output_size()), o.fps or canvas.fps] = True
        return list(out)

    def in_use(self) -> tuple[int, int] | None:
        """The card your destinations are set to now. None: sizes no card has, or nowhere to go yet."""
        sizes = self.sizes()
        steps = [step for _, step in picture_cards(self.best)]
        return sizes[0] if len(sizes) == 1 and sizes[0] in steps else None

    def _show_cards(self) -> None:
        _clear(self.cards_line)
        now = self.picked or self.in_use()
        self._say_sizes(now)
        self.cards = []
        for name, step in picture_cards(self.best):
            card = PictureCard(name, step)
            card.setChecked(step is not None and step == now)
            card.setEnabled(not self._busy() and self.profile is not None)
            card.clicked.connect(lambda _=False, s=step: self.pick_picture(s))
            self.cards_line.addWidget(card, 1)
            card.show()
            self.cards.append(card)

    def pick_picture(self, step: tuple[int, int]) -> None:
        self.picked = step
        self._say_sizes(step)
        for card in self.cards:
            card.setChecked(card.step == step)

    def _say_sizes(self, card: tuple[int, int] | None) -> None:
        """What you send now, beside Set It by Hand, while none of the cards says it."""
        self.hand_size.setText("" if card or self.profile is None else ", ".join(fps_words(s) for s in self.sizes()))

    def _say_speed(self, kbps: int | None) -> None:
        self.speed.setText(f"{kbps / 1000:.0f} Mbps" if kbps and kbps >= 10000 else f"{kbps / 1000:.1f} Mbps" if kbps
                           else tr("Couldn't Test"))

    def _test_speed(self) -> None:
        p = self.profile
        if p is None:  # this PC is still being checked: that profile is the worker's until it's back
            p = optimize.PcProfile()
            p.extra["collection"] = self.collection
        self.speed_testing = True
        self.speed.setText(tr("Testing…"))
        self.speed_button.setEnabled(False)
        self.jobs.run(test_upload, p, done=self._speed_known)

    def _speed_known(self, kbps, error) -> None:
        self.speed_testing = False
        self.speed_button.setEnabled(not self._busy())
        self._say_speed(kbps if error is None else None)
        if self.profile is not None:
            self.profile.upload_kbps = kbps or None
            self._work_out()

    def _by_hand(self) -> None:
        places = [row for row in self._listed() if row[1] is not None]
        if len(places) == 1:
            self._open_by_hand(places[0][1])
            return
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu("", self)
        theme.rounded_menus(menu)
        for service, output, label in places:
            menu.addAction(platform_logos.icon(service, 18, label[:2]), label).triggered.connect(
                lambda _=False, o=output: QTimer.singleShot(0, self, lambda: self._open_by_hand(o)))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.hand_button.mapToGlobal(self.hand_button.rect().bottomLeft()))
        self.hand_menu = menu

    def _open_by_hand(self, output) -> None:
        if self.host._open_place(output.id, "stream", self, key_open=True):
            self.picked = None  # what was set by hand stays
        self._after_change()

    # 4 Ready ------------------------------------------------------------------------------------------------

    def _ready_page(self) -> None:
        box = self.boxes[READY]
        self.ready = Card("Ready Check")
        self.again = button("Check Again", "sky", 26)
        self.again.setAutoDefault(False)
        self.again.clicked.connect(lambda _=False: self.show_ready())
        self.ready.bar.addStretch(1)
        self.ready.bar.addWidget(self.again)
        box.addWidget(self.ready)
        box.addStretch(1)
        self.checks: list[tuple[str, bool | None, str, Callable[[], None] | None]] = []

    def _twitch_ready(self) -> bool:
        return not self._busy() and any(o.service == "twitch" and self.key_ready("twitch", o) for o in self._streams())

    def _shape_allows(self, output) -> bool:
        shape = self.shape.value() or "both"
        return shape == "both" or output.canvas == shape or self._can_move(output, shape)

    def _can_move(self, output, shape: str) -> bool:
        """A destination on the shape that's going off can go to the one that stays: not one the site only takes
        tall (TikTok), nor a second one for the same site."""
        service = SERVICES.get(output.service or "custom", SERVICES["custom"])
        twin = any(o is not output and o.service == output.service and o.canvas == shape for o in self._streams())
        return not twin and not (service.canvas == "vertical" and shape == "horizontal")

    def _all_checks(self) -> list[tuple[str, bool | None, str, Callable[[], None] | None]]:
        """(words, fine | needs you | just so you know, its button's words, what the button does)."""
        out: list = []
        # (Dew, build 18, B1) TikTok's sign-in counts too: "Signed In to Twitch, YouTube and Kick" left it out
        signed = [sd.LABELS[s] for s in (*sd.SERVICES, "tiktok") if sd.account(s)]
        if signed:
            places = signed[0] if len(signed) == 1 else tr("{some} and {last}", some=", ".join(signed[:-1]), last=signed[-1])
            out.append((tr("Signed In to {places}", places=places), True, "", None))
        listed = [row for row in self._listed() if row[1] is not None]
        if not any(o.enabled for _, o, _ in listed):
            out.append((tr("No Destination to Go Live On"), False, "Destinations", lambda: self.go(CHANNELS)))
        for service, output, label in listed:
            if not output.enabled:
                continue
            if not self.key_ready(service, output):
                from sprigcast.app.destinations import problem

                server = "server" in (problem(output, self.collection, self.host._has_key) or "")
                signs = self.can_sign_in(service)
                text = tr("{place} Needs a Server URL", place=label) if server else tr("{place} Needs a Stream Key", place=label)
                out.append((text, False, "Sign In" if signs else "Set Up" if server else "Add Key",
                            (lambda s=service: self.sign_in(s)) if signs
                            else (lambda s=service, o=output: self.open_channel(s, o))))
            elif not self._shape_allows(output):
                text = tr("{place} Needs the Vertical Shape", place=label) if output.canvas == "vertical" \
                    else tr("{place} Needs the Horizontal Shape", place=label)
                out.append((text, False, "Picture", lambda: self.go(PICTURE)))
        panel = getattr(self.host, "chat_panel", None)
        for service, (why, signs) in (panel.needs() if panel is not None else {}).items():
            if signs:
                out.append((why, False, "Sign In", lambda s=service: self.sign_in(s)))
        for label, ok, _tip in self.host._garden_checks(self.host._garden_snapshot()):
            if label.startswith(("Mic ", "Camera ")):
                on_air = getattr(self.host, "_cameras_on_air", None)
                if label.startswith("Camera") and on_air is not None:
                    # (Dew, build 18, B1) which camera, and whether the bloom on air has one
                    names, sending = on_air()
                    if ok is None:
                        out.append((tr("No Camera in the Bloom on Air"), None, "", None))
                    elif ok:
                        out.append((tr("{names} On", names=", ".join(sending)), True, "", None))
                    else:
                        out.append((tr("No Picture From {names}", names=", ".join(names)), False, "", None))
                    continue
                if label.startswith("Camera") and not ok:
                    label = "No Picture From Your Camera"
                if label == "Mic quiet":  # (B1) said with what to do: open Sound to check it
                    out.append((tt("Mic Quiet"), None, "Sound", lambda: self._open_sound()))
                    continue
                out.append((tt(label), ok, "", None))
        return out

    def _open_sound(self) -> None:
        """(B1) Mic Quiet's button: Sound's devices, over this window, to see and hear the mic."""
        log.info("stream setup: Mic Quiet opened Sound")
        self.host.open_sound(parent=self)

    def show_ready(self) -> None:
        self.checks = self._all_checks()
        _clear(self.ready.body)
        for n, (text, ok, does, run) in enumerate(self.checks):
            row, line = _row(last=n == len(self.checks) - 1)
            line.setSpacing(12)
            mark = QLabel()
            mark.setPixmap(tick(14) if ok else icons.pixmap("minus", theme.MUTED, 14) if ok is None
                           else icons.pixmap("info", theme.WARN, 18))
            mark.setFixedWidth(18)
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            mark.setStyleSheet("background: transparent;")
            line.addWidget(mark)
            line.addWidget(words(text, 14, 700, theme.TEXT_BRIGHT if ok is not None else theme.LABEL), 1)
            if run is not None:
                press = button(does, "good" if does == "Sign In" else "plain")
                press.setAutoDefault(False)
                press.setAccessibleName(f"{press.text()}: {text}")
                press.clicked.connect(lambda _=False, r=run: QTimer.singleShot(0, self, r))
                line.addWidget(press)
            self.ready.body.addWidget(row)
            row.show()

    def _test_twitch(self) -> None:
        self.test_button.setEnabled(False)
        self.told.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px; font-weight: 700; background: transparent;")
        self.told.setText(tr("Testing…"))
        self.jobs.run(test_twitch, self.collection, done=self._twitch_tested)

    def _twitch_tested(self, missed, error) -> None:
        self.test_button.setEnabled(True)
        if self.step == READY:
            account = any(o.service == "twitch" and o.twitch_account for o in self._streams())
            why = "sent" if error is not None else missed
            self._say(tr("Twitch Got It") if not why
                      else tr("Sign In to Twitch Again") if why == "key" and account
                      else tr("Add Your Twitch Key") if why == "key"
                      else tr("Twitch Didn't Answer. Check Your Internet") if account
                      else tr("Check Your Twitch Key and Internet"), good=not why)

    # Done ---------------------------------------------------------------------------------------------------

    def save(self) -> None:
        """Done: the titles go first (a platform that says no keeps the window open), then the rest is saved."""
        self.next_button.setEnabled(False)
        self.back_button.setEnabled(False)
        if self.first and self.checking:  # a moment more: Best for This PC isn't known yet
            self._closing = True
            self.told.setText(tr("Checking This PC…"))
            return
        self._failed, self._missed = [], []
        sending = self.to_send()
        self._sending = len(sending)
        if not sending:
            self._finish()
            return
        self.told.setText(tr("Saving…"))
        for service, title, category, tags, key_ref in sending:
            self.jobs.run(send_details, service, title, category, tags, key_ref,
                          done=lambda missed, error, s=service, n=len(sending): self._sent(s, missed, error, n))

    def _sent(self, service: str, missed, error, total: int) -> None:
        self._sending -= 1
        if error is not None:
            log.warning("stream setup: %s didn't take the details: %s", service, error)
            self._failed.append(f"{sd.LABELS[service]}: {error}")
        elif missed:
            self._missed.append(tr("{place} has no category called {name}.", place=sd.LABELS[service], name=missed))
        if self._sending:
            return
        # one platform without that category is fine while another took it: they don't share one list
        takers = sum(1 for s in self.signed() if s in ("twitch", "kick"))
        if self._failed or (self._missed and len(self._missed) >= takers) or (self._missed and not self.same.isChecked()):
            self.next_button.setEnabled(True)
            self.back_button.setEnabled(True)
            self.go(STREAM)
            self._say((self._failed + self._missed)[0])
            return
        self._finish()

    def _finish(self) -> None:
        same = self.same.isChecked()
        for service in sd.SERVICES:  # the Go Live sheet's own word for it: these keep the title set for them here
            if service in self.signed() and len(self.signed()) > 1:
                QSettings().setValue(OWN_TITLE.format(service), not same)
        if not self._busy():
            self._use_shape()
            if self.picked is not None and self.profile is not None:
                self.host.apply_picture(self._plan(self.picked))
        self.host.streams_changed()
        self.accept()

    def _use_shape(self) -> None:
        shape = self.shape.value() or "both"
        if shape == self.host.canvas_choice() or not self.host.show_canvases(shape):
            return
        for output in self._streams():
            if shape != "both" and output.canvas != shape and self._can_move(output, shape):
                output.canvas, output.size = shape, None  # (the old size was for the other shape)

    def reject(self) -> None:
        for output in self._streams():
            if output.id in self.was_on and getattr(self.host, "streaming", None) is None:
                output.enabled = self.was_on[output.id]
        for output_id in self.made:
            self.host._place_action(output_id, "remove")
        self.host.streams_changed()
        super().reject()

    def done(self, result: int) -> None:
        self.jobs.stop()
        self._look.stop()
        sampler = getattr(self, "_sampler", None)
        if sampler is not None:
            sampler.stop()
        super().done(result)
