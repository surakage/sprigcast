"""Add a Destination: the one window every + Add opens (Live, Settings > Going Live, Stream Setup).

(User 2027-01-02 "Yes to all", Petal pick 1; drawing petal/overnight-2027-01-02/destinations.png, "Suggested".)
Twitch, YouTube, Kick and TikTok on top, each saying where it stands: signed in (a check and the account, then a
quiet Settings), a key typed in but no sign-in ("Stream Key", Settings), or nothing yet (Sign In, the sign-in makes
the destination; TikTok's Get Key). More Places opens the whole list inside the same window, the big four and My
Own Server in it too (a second Twitch is added there). Done closes; signing in keeps it open for the next one.

The window only reaches what is already there: the sign-in is the chat panel's one Sign In (it makes the
destination and fills its key, main_window._signed_in_from_chat), a new place is main_window._new_destination and
its own window main_window._open_place. A new place closed without Save goes again (_settle_new_place).
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.card import CardDialog
from sprigcast.app.moderation_pages import button, words
from sprigcast.core.lang import tr, tt
from sprigcast.output.stream import SERVICES

log = logging.getLogger(__name__)

BIG_FOUR = ("twitch", "youtube", "kick", "tiktok")
ROW_H, LOGO = 60, 30
WIDE = 520
NAME_LETTERS = 22  # a longer account name is cut with "…" (the tip has it whole)

# where a platform stands, as its row says it
SIGNED_IN, KEY, NEW, WAITING = "signed in", "stream key", "not set up", "waiting"


def _short(name: str) -> str:
    return name if len(name) <= NAME_LETTERS else name[:NAME_LETTERS - 1].rstrip() + "…"


class PlaceRow(QFrame):
    """A platform: logo, name, and on the right what it is now and the one thing to press."""

    def __init__(self, window: AddDestination, service: str):
        super().__init__()
        self.window_, self.service = window, service
        self.setObjectName("destRow")
        self.setFixedHeight(ROW_H)
        self.setStyleSheet(f"#destRow {{ background: transparent; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        line = QHBoxLayout(self)
        line.setContentsMargins(24, 0, 20, 0)
        line.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(platform_logos.tile(service, LOGO))
        logo.setFixedSize(LOGO, LOGO)
        logo.setStyleSheet("background: transparent;")
        line.addWidget(logo)
        label = SERVICES[service].label
        self.name = words(tr(label), 15, 800, theme.TEXT_BRIGHT)
        line.addWidget(self.name)
        line.addStretch(1)
        self.said = QLabel()
        self.said.setTextFormat(Qt.TextFormat.RichText)
        line.addWidget(self.said)
        self.press = QPushButton()
        self.press.setAutoDefault(False)
        self.press.setCursor(Qt.CursorShape.PointingHandCursor)
        self.press.clicked.connect(lambda _=False: QTimer.singleShot(0, self, self._pressed))
        line.addWidget(self.press)
        self.state = ""
        self.setAccessibleName(tr(label))

    def show_state(self, state: str, who: str = "") -> None:
        """state: SIGNED_IN (who = the account), KEY, NEW or WAITING."""
        self.state = state
        label = tr(SERVICES[self.service].label)
        if state == SIGNED_IN:
            self.said.setText(f"<span style='color:{theme.ACCENT}; font-size:14px; font-weight:700'>✓&nbsp; "
                              f"{_escape(_short(who))}</span>")
            self.said.setToolTip(tr("Signed in as {name}", name=who))
            does, kind = "Settings", "plain"
        elif state == KEY:
            self.said.setText(f"<span style='color:{theme.LABEL}; font-size:14px; font-weight:700'>"
                              f"{_escape(tt('Stream key'))}</span>")
            self.said.setToolTip("")
            does, kind = "Settings", "plain"
        elif state == WAITING:
            self.said.setText(f"<span style='color:{theme.LABEL}; font-size:14px; font-weight:700'>"
                              f"{_escape(tt('Waiting for Your Browser'))}</span>")
            self.said.setToolTip("")
            does, kind = "", ""  # (Petal) no button: the sign-in's own card, over this window, has the Cancel
        else:
            self.said.setText("")
            self.said.setToolTip("")
            does, kind = ("Get Key", "sky") if self.service == "tiktok" else ("Sign In", "good")
        self.said.setVisible(bool(self.said.text()))
        self.press.setVisible(bool(does))
        if not does:
            return
        styled = button(does, kind, 32)
        self.press.setText(styled.text())
        self.press.setStyleSheet(styled.styleSheet())
        styled.deleteLater()
        self.press.setFixedHeight(32)
        self.press.setAccessibleName(f"{self.press.text()}: {label}")

    def _pressed(self) -> None:
        self.window_.pressed(self)


def _escape(text: str) -> str:
    import html

    return html.escape(text)


class AddDestination(CardDialog):
    """modal(AddDestination(host)) with host the main window (collection, chat_panel, _new_destination,
    _open_place, _settle_new_place). changed: something was added or signed in while it was open."""

    def __init__(self, host, parent: QWidget | None = None):
        super().__init__("Add a Destination", parent or (host if isinstance(host, QWidget) else None), width=WIDE)
        self.host = host
        self.changed = False
        self.flat_shell()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.pages = QStackedWidget()
        self.pages.setStyleSheet("background: transparent;")
        self.body.addWidget(self.pages)
        # 1. the big four and More Places
        top = QWidget()
        rows = QVBoxLayout(top)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        self.rows = {s: PlaceRow(self, s) for s in BIG_FOUR}
        for row in self.rows.values():
            rows.addWidget(row)
        self.more = QPushButton()
        self.more.setObjectName("destMore")
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.setAutoDefault(False)
        self.more.setFixedHeight(ROW_H - 4)
        self.more.setStyleSheet(f"QPushButton#destMore {{ background: transparent; border: none; text-align: left;"
                                f" padding: 0px; }} QPushButton#destMore:hover {{ background: {theme.RAISED}; }}")
        more = QHBoxLayout(self.more)
        more.setContentsMargins(24, 0, 20, 0)
        more.setSpacing(8)
        for label in (words(tt("More Places"), 15, 800, theme.TEXT_BRIGHT),):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            more.addWidget(label)
        more.addStretch(1)
        self.more_hint = words(tr("Facebook, Restream, your own server"), 13, 600, theme.LABEL)
        self.more_hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        more.addWidget(self.more_hint)
        arrow = QLabel()
        arrow.setPixmap(icons.pixmap("chevron-right", theme.LABEL, 14))
        arrow.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        arrow.setStyleSheet("background: transparent;")
        more.addWidget(arrow)
        self.more.setAccessibleName(tt("More Places"))
        self.more.clicked.connect(lambda _=False: self.show_list())
        rows.addWidget(self.more)
        self.pages.addWidget(top)
        # 2. every place, inside the same window
        from sprigcast.app.place_picker import PlaceList

        every = QWidget()
        box = QVBoxLayout(every)
        box.setContentsMargins(24, 10, 20, 12)
        box.setSpacing(8)
        back = QPushButton(tt("Back"))
        back.setIcon(icons.icon("chevron-left", theme.TEXT, 14))
        back.setAutoDefault(False)
        back.setCursor(Qt.CursorShape.PointingHandCursor)
        back.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.TEXT};"
                           " font-weight: 700; padding: 2px 0px; text-align: left; }")
        back.clicked.connect(lambda _=False: self.show_top())
        self.back = back
        box.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        self.places = PlaceList()
        self.places.chosen.connect(lambda key: QTimer.singleShot(0, self, lambda: self.add_from_list(key)))
        self.places.ready.connect(lambda ok: self.foot_button.setEnabled(ok or self.pages.currentIndex() == 0))
        box.addWidget(self.places, 1)
        # the list takes the rows' room and runs down to the foot's line: the window doesn't jump (a stack sizes
        # itself by the pages that don't ignore their height, so the rows' page alone sets it)
        from PySide6.QtWidgets import QSizePolicy

        every.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Ignored)
        self.pages.addWidget(every)
        self.foot_button = self.add_buttons("Done", None)
        self.foot_button.clicked.disconnect()
        self.foot_button.clicked.connect(self._done_pressed)
        self._foot_sheet = self.foot_button.styleSheet()
        self.refresh()
        log.info("add a destination: opened (%s)", ", ".join(f"{s} {r.state}" for s, r in self.rows.items()))

    # what each row says -------------------------------------------------------------------------------------

    def _places(self, service: str) -> list:
        return [o for o in self.host.collection.outputs if o.type == "stream" and (o.service or "") == service]

    def where(self, service: str) -> tuple[str, str]:
        """(state, account) for a platform's row. Signed in only once the platform has answered: never before."""
        from sprigcast.output import stream_details

        places = self._places(service)
        who = stream_details.account(service)  # (a name kept on a place after a sign-out is not signed in)
        if who:
            return SIGNED_IN, who
        has_key = getattr(self.host, "_has_key", None)
        if any(o.key_ref and has_key is not None and has_key(o.key_ref) for o in places):
            return KEY, ""
        return NEW, ""

    def refresh(self) -> None:
        for service, row in self.rows.items():
            if row.state != WAITING:
                row.show_state(*self.where(service))

    # what a press does ----------------------------------------------------------------------------------------

    def pressed(self, row: PlaceRow) -> None:
        service = row.service
        if row.state in (SIGNED_IN, KEY):
            places = self._places(service)
            if places:
                log.info("add a destination: %s Settings pressed, so its window opens", service)
                self._open(places[0].id)
            else:  # signed in, with no destination yet: one is made for it
                log.info("add a destination: %s is signed in with no destination yet, so one is made", service)
                self._make(service)
        elif service == "tiktok":
            self._get_key()
        else:
            self._sign_in(row)

    def _sign_in(self, row: PlaceRow) -> None:
        panel = getattr(self.host, "chat_panel", None)
        if panel is None:
            self._make(row.service)
            return
        log.info("add a destination: Sign In pressed for %s, waiting for the browser", row.service)
        row.show_state(WAITING)
        try:
            panel.sign_in(row.service, self)  # the one Sign In: it makes the destination and fills its key
        finally:
            row.state = ""
        state, who = self.where(row.service)
        row.show_state(state, who)
        if state == SIGNED_IN:
            self.changed = True
            log.info("add a destination: %s signed in; the window stays open for the next one", row.service)
        else:
            log.info("add a destination: %s sign-in ended without an account", row.service)

    def _get_key(self) -> None:
        places = self._places("tiktok")
        if places:
            log.info("add a destination: TikTok Get Key pressed, so its window opens on Get Key")
            self._open(places[0].id, get_key=True)
        else:
            log.info("add a destination: TikTok Get Key pressed, so a TikTok destination is made")
            self._make("tiktok", get_key=True)

    def _make(self, service: str, get_key: bool = False) -> None:
        """A new destination for `service` and its own window; closed without Save, nothing is left behind."""
        before = {o.id for o in self.host.collection.outputs}
        self.host._new_destination(service)
        made = next((o.id for o in self.host.collection.outputs if o.id not in before), None)
        if made is None:
            return
        self.changed = True
        saved = self._open(made, get_key=get_key)
        settle = getattr(self.host, "_settle_new_place", None)
        if settle is not None:
            settle(made, saved)
        if not any(o.id == made for o in self.host.collection.outputs):
            log.info("add a destination: the new %s was closed without Save, so it's gone", service)
        self.refresh()

    def _open(self, output_id: str, get_key: bool = False) -> bool:
        opened = self.host._open_place(output_id, "stream", self, get_key=get_key)
        self.changed = self.changed or bool(opened)
        self.refresh()
        return bool(opened)

    # More Places -------------------------------------------------------------------------------------------------

    def show_list(self) -> None:
        log.info("add a destination: More Places opened the full list")
        self.pages.setCurrentIndex(1)
        self.foot_button.setText(tt("Add"))
        from sprigcast.app.card import SAVE_PILL

        self.foot_button.setStyleSheet(SAVE_PILL)
        self.foot_button.setEnabled(self.places.current() is not None)
        self.places.search.setFocus()

    def show_top(self) -> None:
        self.pages.setCurrentIndex(0)
        self.foot_button.setText(tt("Done"))
        self.foot_button.setStyleSheet(self._foot_sheet)
        self.foot_button.setEnabled(True)
        self.refresh()

    def add_from_list(self, key: str) -> None:
        log.info("add a destination: %s picked from More Places", key)
        self.show_top()
        self._make(key)

    def _done_pressed(self) -> None:
        if self.pages.currentIndex() == 1:
            key = self.places.current()
            if key:
                self.add_from_list(key)
            return
        self.accept()


def open_add_destination(host, parent: QWidget | None = None) -> bool:
    """The window, modal; True when something was added, saved or signed in while it was open."""
    from sprigcast.app.modal import modal

    window = AddDestination(host, parent)
    modal(window)
    return window.changed
