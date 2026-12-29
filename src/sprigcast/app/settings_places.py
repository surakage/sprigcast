"""Settings › Going Live › Destinations → Destinations: the places you stream to as cards, each with its switch (or what it still needs).
A card opens that place's own page; its All Places button comes back here."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QSize, Qt, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.live_stage import Switch
from sprigcast.app.settings_parts import ROW_GAP
from sprigcast.core.lang import tr, tt

GAP = 12
PLACE_MIME = "application/x-sprigcast-place"
LEAST = 300  # a card narrower than this: one a row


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


class PlaceCard(QFrame):
    opened = Signal(str)
    switched = Signal(str, bool)
    dropped = Signal(str, str)  # another place's id, dropped on this one's
    stepped = Signal(str, int)  # Alt and an arrow: a spot back (-1) or on (1)

    def __init__(self, output, name: str, state: tuple[bool, str, str], live: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.output_id = output.id
        self._pressed = None
        self.setAcceptDrops(True)
        self.setToolTip(tr("Drag to reorder, or Alt and the arrow keys"))
        ready, words, needs = state
        self.setObjectName("placeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(f"{name}, {tt(words)}")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 11, 14, 11)
        row.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(platform_logos.tile(output.service, 38))
        logo.setFixedSize(38, 38)
        row.addWidget(logo)
        col = QVBoxLayout()
        col.setSpacing(0)
        title, note = QLabel(name), QLabel(tt("Live now") if live else tt(words))
        title.setObjectName("tileName")
        title.setTextFormat(Qt.TextFormat.PlainText)
        note.setObjectName("tileNote")
        note.setProperty("good", "true" if ready or live else "false")
        for label in (title, note):
            label.setWordWrap(True)
            col.addWidget(label)
        self.title, self.note = title, note
        row.addLayout(col, 1)
        self.switch = self.button = None
        if needs:
            self.button = QPushButton(tt(needs))
            self.button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
            self.button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.button.setAutoDefault(False)
            self.button.clicked.connect(lambda: self.opened.emit(self.output_id))
            row.addWidget(self.button)
        else:
            self.switch = Switch()
            self.switch.setChecked(output.enabled)
            self.switch.setEnabled(not live)
            self.switch.setCursor(Qt.CursorShape.PointingHandCursor)
            self.switch.setAccessibleName(tr("Go live on {place}", place=name))
            self.switch.setToolTip(tr("On: this destination goes live with Go Live"))
            self.switch.toggled.connect(lambda on: self.switched.emit(self.output_id, on))
            row.addWidget(self.switch)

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


class PlaceGrid(QWidget):
    """The cards, two a row (one when it's narrow), and Add Place after the last."""

    opened = Signal(str)
    switched = Signal(str, bool)
    add_wanted = Signal()
    setup_wanted = Signal()
    moved = Signal(str, int)  # a place, and its new spot

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(ROW_GAP)
        self.grid = QGridLayout()
        self.grid.setSpacing(GAP)
        for column in (0, 1):
            self.grid.setColumnStretch(column, 1)
        col.addLayout(self.grid)
        from sprigcast.app.moderation_pages import button

        self.setup_button = button("Stream Setup")
        self.setup_button.setAutoDefault(False)
        self.setup_button.clicked.connect(lambda _=False: self.setup_wanted.emit())
        col.addSpacing(12)
        col.addWidget(self.setup_button, 0, Qt.AlignmentFlag.AlignLeft)
        col.addStretch(1)
        self.cards: list[PlaceCard] = []
        self.columns = 2
        self.add_button = QPushButton(tt("Add Destination"))
        self.add_button.setObjectName("addPlaceCard")
        self.add_button.setIcon(icons.icon("plus", theme.LABEL, 18))
        self.add_button.setIconSize(QSize(18, 18))
        self.add_button.setAutoDefault(False)
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.setStyleSheet(
            f"QPushButton#addPlaceCard {{ background: transparent; color: {theme.LABEL}; border: 2px dashed"
            f" {theme.FIELD_EDGE}; border-radius: 14px; font-weight: 800; min-height: 58px; }}"
            f"QPushButton#addPlaceCard:hover {{ color: {theme.TEXT_BRIGHT}; border-color: {theme.LABEL}; }}")
        self.add_button.clicked.connect(self.add_wanted)

    def show_places(self, page) -> None:
        """page: the StreamPage whose places (its unsaved changes too) these are."""
        from sprigcast.output.stream import SERVICES

        for card in self.cards:
            self.grid.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.cards = []
        for output in page.outputs:
            unpicked = output.id in page._unpicked
            name = tr("New Destination") if unpicked or not output.service else \
                tr(SERVICES.get(output.service, SERVICES["custom"]).label)
            card = PlaceCard(output, name, place_state(output, page.collection, unpicked, page.keys),
                             output.id in page.live_ids, self)
            card.opened.connect(self.opened)
            card.switched.connect(self.switched)
            card.dropped.connect(self._dropped, Qt.ConnectionType.QueuedConnection)  # once the drag is over: the
            card.stepped.connect(self._stepped, Qt.ConnectionType.QueuedConnection)  # cards are made again
            self.cards.append(card)
        self._lay_out()

    def _spot(self, output_id: str) -> int:
        return next((i for i, card in enumerate(self.cards) if card.output_id == output_id), -1)

    def _dropped(self, output_id: str, on: str) -> None:
        if self._spot(output_id) >= 0 and self._spot(on) >= 0:
            self.moved.emit(output_id, self._spot(on))

    def _stepped(self, output_id: str, step: int) -> None:
        to = self._spot(output_id) + step
        if 0 <= to < len(self.cards):
            self.moved.emit(output_id, to)

    def _lay_out(self) -> None:
        for i, widget in enumerate([*self.cards, self.add_button]):
            self.grid.removeWidget(widget)
            self.grid.addWidget(widget, i // self.columns, i % self.columns)
            widget.show()
        self.grid.setColumnStretch(1, 1 if self.columns == 2 else 0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        columns = 2 if event.size().width() >= 2 * LEAST + GAP else 1
        if columns != self.columns:
            self.columns = columns
            self._lay_out()
