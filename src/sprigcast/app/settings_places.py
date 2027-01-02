"""Settings › Going Live › Destinations: the places you stream to, a line each with what it gets and its switch (or what
it still needs). A line opens that place's pop-up, the same pop-up as Live's."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QSize, Qt, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.live_stage import Switch
from sprigcast.app.settings_cards import SetCard, line
from sprigcast.app.settings_parts import CardRow
from sprigcast.core.lang import tr, tt

PLACE_MIME = "application/x-sprigcast-place"
LOGO = 32


def place_state(output, collection, unpicked: bool = False, typed_keys: dict | None = None) -> tuple[bool, str, str]:
    """(ready, words, what its button does). Signed In only when that account really is; a place that takes a key
    says so by its key. A key typed in this window counts before it's saved."""
    from sprigcast.app.accounts_page import signed_in_as
    from sprigcast.app.destinations import problem
    from sprigcast.output.keys import probably_has_key

    if unpicked or not output.service:
        return False, tr("Pick a service"), "Set Up"
    typed = typed_keys or {}

    def has_key(ref) -> bool:
        return bool(typed[ref]) if ref in typed else probably_has_key(ref)

    why = problem(output, collection, has_key)
    if why is None:
        account = output.service == "twitch" and output.twitch_account
        who = output.service in ("twitch", "youtube", "kick") and signed_in_as(output.service)
        return True, tr("Signed in") if account or who else tr("Key saved"), ""
    if why == "Needs a stream key":
        return False, tr(why), "Add Key"
    if why == "Needs a server URL":
        return False, tr(why), "Set Up"
    return False, tr(why), ""  # its canvas is off: the switch still says what happens next time


class PlaceRow(CardRow):
    opened = Signal(str)
    switched = Signal(str, bool)
    dropped = Signal(str, str)  # another place's id, dropped on this one's
    stepped = Signal(str, int)  # Alt and an arrow: a spot back (-1) or on (1)

    def __init__(self, output, name: str, state: tuple[bool, str, str], gets: str = "", live: bool = False):
        ready, words, needs = state
        logo = QLabel()
        logo.setPixmap(platform_logos.tile(output.service, LOGO, "RT"))
        logo.setFixedSize(LOGO, LOGO)
        self.switch = self.button = None
        if needs:
            control = self.button = QPushButton(tt(needs))
            control.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.setAutoDefault(False)
        else:
            control = self.switch = Switch()
            control.setChecked(output.enabled)
            control.setEnabled(not live)
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.setAccessibleName(tr("Go live on {place}", place=name))
            control.setToolTip(tr("On: this destination goes live with Go Live"))
        super().__init__(name, control, lead=logo)
        self.units = 1.12
        self.output_id = output.id
        self._pressed = None
        if needs:
            control.clicked.connect(lambda: self.opened.emit(self.output_id))
        else:
            control.toggled.connect(lambda on: self.switched.emit(self.output_id, on))
        said = tt("Live now") if live else words
        self.set_sub((f"{said} · {gets}" if live else gets) if ready or live else words)
        arrow = QLabel()
        arrow.setPixmap(icons.icon("chevron-right", theme.MUTED, 17).pixmap(QSize(17, 17)))
        self.layout().addWidget(arrow)
        self.setAcceptDrops(True)
        self.setToolTip(f"{said}\n" + tr("Drag to reorder, or Alt and the arrow keys"))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(f"{name}, {tt(said)}")

    # Drag a place to a new spot (the order Live's Destinations shows them in too); Alt and an arrow do the same
    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._pressed = event.position().toPoint() if event.button() == Qt.MouseButton.LeftButton else None

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._pressed is None or (event.position().toPoint() - self._pressed).manhattanLength() < \
                QApplication.startDragDistance():
            return
        start, self._pressed = self._pressed, None
        drag, data = QDrag(self), QMimeData()
        data.setData(PLACE_MIME, self.output_id.encode())
        drag.setMimeData(data)
        drag.setPixmap(self.grab())
        drag.setHotSpot(start)
        drag.exec(Qt.DropAction.MoveAction)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(PLACE_MIME) and bytes(event.mimeData().data(PLACE_MIME)).decode() != self.output_id:
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        self.dropped.emit(bytes(event.mimeData().data(PLACE_MIME)).decode(), self.output_id)
        event.acceptProposedAction()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        pressed, self._pressed = self._pressed, None
        if pressed is not None and self.rect().contains(event.pos()):
            self.opened.emit(self.output_id)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        step = {Qt.Key.Key_Up: -1, Qt.Key.Key_Left: -1, Qt.Key.Key_Down: 1, Qt.Key.Key_Right: 1}.get(event.key())
        if step and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.stepped.emit(self.output_id, step)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.opened.emit(self.output_id)
            return
        super().keyPressEvent(event)


class PlacesCard(SetCard):
    """The Destinations card: a line for each place, Add in its head."""

    place_opened = Signal(str)
    switched = Signal(str, bool)
    add_wanted = Signal()
    setup_wanted = Signal()
    moved = Signal(str, int)  # a place, and its new spot

    def __init__(self):
        self.add_button = QPushButton(tt("Add"))
        self.add_button.setAccessibleName(tt("Add Destination"))
        self.add_button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
        self.add_button.setIcon(icons.icon("plus", theme.PICK_TEXT if theme.mode_in_use == "light" else "#0c2b1a", 14))
        self.add_button.setIconSize(QSize(14, 14))
        self.add_button.setAutoDefault(False)
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.clicked.connect(lambda: self.add_wanted.emit())
        super().__init__("dest", "Destinations", action=self.add_button)
        self.cards: list[PlaceRow] = []

    def show_places(self, page, audio_kbps: int = 0) -> None:
        """page: the StreamPage whose places (its unsaved changes too) these are."""
        from sprigcast.app.going_live_cards import gets, upload_words
        from sprigcast.output.stream import SERVICES

        self.clear()
        self.cards = []
        ready: set[str] = set()  # places that can go live: only these count toward the upload (Dew, build 18: a
        for output in page.outputs:  # Custom RTMP place with no key added its bitrate, 10.3 to 16.5 Mbps)
            unpicked = output.id in page._unpicked
            name = tr("New Destination") if unpicked or not output.service else \
                tr(SERVICES.get(output.service, SERVICES["custom"]).label)
            state = place_state(output, page.collection, unpicked, page.keys)
            if state[0]:
                ready.add(output.id)
            row = PlaceRow(output, name, state, gets(output, page.collection.canvases), output.id in page.live_ids)
            row.opened.connect(self.place_opened)
            row.switched.connect(self.switched)
            row.dropped.connect(self._dropped, Qt.ConnectionType.QueuedConnection)  # once the drag is over: the
            row.stepped.connect(self._stepped, Qt.ConnectionType.QueuedConnection)  # lines are made again
            self.cards.append(row)
        # (its title, picture and checks in one window: Stream Setup)
        self.setup_button = QPushButton(tt("Open"))
        self.setup_button.setAccessibleName(tt("Stream Setup"))
        self.setup_button.setStyleSheet(theme.SMALL_PILL_STYLE)
        self.setup_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setup_button.setAutoDefault(False)
        self.setup_button.clicked.connect(lambda: self.setup_wanted.emit())
        self.add(*(self.cards or [line("No destinations yet")]), line("Stream Setup", self.setup_button))
        if self.isVisible():  # (made again while it's on screen: shown now, not a blank card until the next tick)
            for row in self.rows:
                row.show()
            self.layout().activate()
        words, much = upload_words(page.outputs, audio_kbps, ready)
        self.set_say(words)
        self.say.setStyleSheet(f"color: {theme.WARN};" if much else "")
        if self.lay_now is not None:
            self.lay_now()

    def _spot(self, output_id: str) -> int:
        return next((i for i, card in enumerate(self.cards) if card.output_id == output_id), -1)

    def _dropped(self, output_id: str, on: str) -> None:
        if self._spot(output_id) >= 0 and self._spot(on) >= 0:
            self.moved.emit(output_id, self._spot(on))

    def _stepped(self, output_id: str, step: int) -> None:
        to = self._spot(output_id) + step
        if 0 <= to < len(self.cards):
            self.moved.emit(output_id, to)
