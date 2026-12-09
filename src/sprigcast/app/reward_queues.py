"""Tools → Rewards → Queues (user 2026-12-08, layout sheet 176): which redemptions wait for each other.

The list of queues on the left (how many wait now, how many showed this session, a Paused switch), the picked one on
the right: One at a Time (Blocking), Paused, what is on screen in it, Remove. Changes are kept straight away
(sprigcast/community.py queues, Root's PR 1364). The counts are read again once a second only while this page shows.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from sprigcast import community
from sprigcast.app import theme
from sprigcast.app.card import PILL_SHAPE, section
from sprigcast.app.live_stage import Switch
from sprigcast.core.lang import tr, tt


def _shown(name: str) -> str:
    """A queue's name as shown: the built-in Redemptions queue in the chosen language, your own as you named it."""
    return tr(name) if name == community.MAIN_QUEUE else name


QUIET = f"color: {theme.LABEL}; font-size: 12px; font-weight: 700; background: transparent;"
NAME_CSS = f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;"
WORDS_CSS = f"color: {theme.TEXT}; font-weight: 600; background: transparent;"
COLS = (190, 70, 70)  # Queue, Waiting, Shown; then Paused at the right
LIST_W, EDIT_W = 520, 420
EVERY_MS = 1000


def _switch(tip: str, name: str) -> Switch:
    switch = Switch()
    switch.setToolTip(tr(tip))
    switch.setAccessibleName(tt(name))
    switch.setCursor(Qt.CursorShape.PointingHandCursor)
    return switch


class QueueRow(QFrame):
    """One queue: its name, how many wait, how many showed, Paused. A click picks it."""

    def __init__(self, queue: dict, page: "QueuesPage"):
        super().__init__()
        self.name = queue["name"]
        self.page = page
        self.setObjectName("queueRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(46)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(8)
        words = QVBoxLayout()
        words.setSpacing(0)
        name = QLabel(_shown(queue["name"]))
        name.setStyleSheet(NAME_CSS)
        words.addWidget(name)
        if queue["built_in"]:
            words.addWidget(QLabel(tr("built in"), styleSheet=QUIET))
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        holder.setLayout(words)
        holder.setFixedWidth(COLS[0])
        row.addWidget(holder)
        self.waiting = QLabel()
        self.shown = QLabel()
        for label, width in ((self.waiting, COLS[1]), (self.shown, COLS[2])):
            label.setFixedWidth(width)
            label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
            row.addWidget(label)
        row.addStretch(1)
        self.paused = _switch("Paused: everything in it waits until you turn this off", "Paused")
        self.paused.toggled.connect(lambda on: page.pause(self.name, on))
        row.addWidget(self.paused)
        self.update_from(queue)
        self.show_picked(False)

    def update_from(self, queue: dict) -> None:
        self.waiting.setText(str(queue["waiting"]))
        self.shown.setText(str(queue["done"]))
        self.paused.blockSignals(True)
        self.paused.setChecked(queue["paused"])
        self.paused.blockSignals(False)

    def show_picked(self, picked: bool) -> None:
        fill = theme.pick_gray() if picked else theme.CHROME
        self.setStyleSheet(f"#queueRow {{ background: {fill}; border: 1px solid "
                           f"{theme.SECTION_EDGE if picked else theme.EDGE}; border-radius: 10px; }}")

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.page.pick(self.name)
        super().mousePressEvent(event)


class QueuesPage(QWidget):
    """The Queues tab. say(words, warn) writes the window's line beside Done."""

    def __init__(self, say=None):
        super().__init__()
        self.say = say or (lambda words, warn=False: None)
        self.picked = community.MAIN_QUEUE
        self.rows: dict[str, QueueRow] = {}
        self.setStyleSheet("background: transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        row.addWidget(self._list_card(), 5)
        row.addWidget(self._edit_card(), 4)
        self.timer = QTimer(self)
        self.timer.setInterval(EVERY_MS)
        self.timer.timeout.connect(self.refresh)

    def _list_card(self) -> QFrame:
        from sprigcast.app.rewards_window import _tile_button

        frame, box = section("", 10)
        frame.setMinimumWidth(LIST_W)
        top = QHBoxLayout()
        top.setSpacing(10)
        title = QLabel(tt("Queues"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                            " background: transparent;")
        top.addWidget(title)
        top.addStretch(1)
        words = QLabel(tt("Pause All"))
        words.setStyleSheet(NAME_CSS)
        top.addWidget(words)
        self.pause_every = _switch("Every queue waits until you turn this off", "Pause All")
        self.pause_every.toggled.connect(self._pause_all)
        top.addWidget(self.pause_every)
        top.addSpacing(6)
        self.add = _tile_button("add", theme.TOOL_TILES["add"], tr("Make a new queue"), tt("Add"))
        self.add.clicked.connect(self.add_queue)
        top.addWidget(self.add)
        box.addLayout(top)
        head = QHBoxLayout()
        head.setContentsMargins(12, 0, 12, 0)
        head.setSpacing(8)
        for words, width in (("Queue", COLS[0]), ("Waiting", COLS[1]), ("Shown", COLS[2])):
            label = QLabel(tt(words))
            label.setStyleSheet(QUIET)
            label.setFixedWidth(width)
            head.addWidget(label)
        head.addStretch(1)
        label = QLabel(tt("Paused"))
        label.setStyleSheet(QUIET)
        head.addWidget(label)
        box.addLayout(head)
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        self.list_box = QVBoxLayout(inner)
        self.list_box.setContentsMargins(0, 0, 0, 0)
        self.list_box.setSpacing(6)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setStyleSheet("QScrollArea { background: transparent; }")
        area.setWidget(inner)
        box.addWidget(area, 1)
        tip = QLabel(tr("Shown counts this session. Each redemption plugin picks its queue in its settings."))
        tip.setWordWrap(True)
        tip.setStyleSheet(QUIET)
        box.addWidget(tip)
        return frame

    def _edit_card(self) -> QFrame:
        frame, box = section("", 12)
        frame.setMinimumWidth(EDIT_W)
        self.title = QLabel()
        self.title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 18px; font-weight: 900;"
                                 " background: transparent;")
        box.addWidget(self.title)
        for attr, words, tip, about in (
                ("blocking", "One at a Time", "Blocking",
                 "On: each redemption waits for the one before it to finish. Off: they all run at once."),
                ("paused", "Paused", "Paused", "On: everything in this queue waits until you turn it off.")):
            tile = QFrame()
            tile.setObjectName("queueTile")
            tile.setStyleSheet(f"#queueTile {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                               " border-radius: 12px; }")
            tile_box = QVBoxLayout(tile)
            tile_box.setContentsMargins(14, 10, 12, 12)
            tile_box.setSpacing(6)
            line = QHBoxLayout()
            name = QLabel(tt(words))
            name.setStyleSheet(NAME_CSS)
            line.addWidget(name, 1)
            switch = _switch(tip, words)
            line.addWidget(switch)
            tile_box.addLayout(line)
            text = QLabel(tr(about))
            text.setWordWrap(True)
            text.setStyleSheet(WORDS_CSS)
            tile_box.addWidget(text)
            box.addWidget(tile)
            setattr(self, attr, switch)
        self.blocking.toggled.connect(lambda on: self._set(blocking=on))
        self.paused.toggled.connect(lambda on: self._set(paused=on))
        box.addWidget(QLabel(tt("On Screen Now"), styleSheet=NAME_CSS))
        self.on_now = QLabel()
        self.on_now.setStyleSheet(WORDS_CSS)
        box.addWidget(self.on_now)
        box.addStretch(1)
        buttons = QHBoxLayout()
        self.remove = QPushButton(tt("Remove"))
        self.remove.setStyleSheet(theme.REMOVE_PILL + PILL_SHAPE)
        self.remove.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove.setAutoDefault(False)
        self.remove.setToolTip(tr("Plugins that picked this queue use Redemptions instead"))
        self.remove.clicked.connect(self._remove)
        buttons.addWidget(self.remove)
        buttons.addStretch(1)
        box.addLayout(buttons)
        return frame

    # Showing ----------------------------------------------------------------------------------------------

    def start(self) -> None:
        self.fill()
        self.timer.start()

    def stop(self) -> None:
        self.timer.stop()

    def hideEvent(self, event) -> None:  # noqa: N802 (the window closed, or Rewards shown): no more reading
        self.timer.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self.timer.isActive():
            self.timer.start()

    def fill(self) -> None:
        while self.list_box.count():
            item = self.list_box.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        self.rows = {}
        found = community.queues()
        for queue in found:
            row = QueueRow(queue, self)
            self.list_box.addWidget(row)
            self.rows[queue["name"]] = row
        self.list_box.addStretch(1)
        if self.picked not in self.rows:
            self.picked = community.MAIN_QUEUE
        self.pick(self.picked, found)

    def refresh(self) -> None:
        """The counts and switches again (redemptions come and go while the page shows)."""
        found = community.queues()
        if [q["name"] for q in found] != list(self.rows):
            self.fill()
            return
        for queue in found:
            self.rows[queue["name"]].update_from(queue)
        self._show(next(q for q in found if q["name"] == self.picked))

    def pick(self, name: str, found: list | None = None) -> None:
        self.picked = name
        for key, row in self.rows.items():
            row.show_picked(key == name)
        found = community.queues() if found is None else found
        queue = next((q for q in found if q["name"] == name), None)
        if queue is not None:
            self._show(queue)

    def _show(self, queue: dict) -> None:
        self.title.setText(_shown(queue["name"]))
        for switch, value in ((self.blocking, queue["blocking"]), (self.paused, queue["paused"])):
            switch.blockSignals(True)
            switch.setChecked(value)
            switch.blockSignals(False)
        self.on_now.setText(queue["on"] or tr("Nothing right now."))
        self.remove.setVisible(not queue["built_in"])
        every = list(self.rows.values())
        self.pause_every.blockSignals(True)
        self.pause_every.setChecked(bool(every) and all(r.paused.isChecked() for r in every))
        self.pause_every.blockSignals(False)

    # Changing ---------------------------------------------------------------------------------------------

    def _set(self, **change) -> None:
        try:
            community.set_queue(self.picked, **change)
        except ValueError as exc:
            self.say(str(exc), True)
        self.refresh()

    def pause(self, name: str, on: bool) -> None:
        self.picked = name
        self._set(paused=on)
        self.pick(name)

    def _pause_all(self, on: bool) -> None:
        community.pause_all(on)
        self.refresh()
        self.say(tr("Every queue is paused.") if on else tr("Every queue runs again."))

    def add_queue(self) -> None:
        from sprigcast.app.card import ask_text

        name, ok = ask_text(self, tr("New Queue"), tr("Name"), primary=tr("Add"), placeholder=tr("Sounds"))
        if not ok:
            return
        try:
            community.add_queue(name)
        except ValueError as exc:
            self.say(str(exc), True)
            return
        self.picked = name.strip()[:40]
        self.fill()
        self.say(tr("Made the {name} queue. Pick it in a plugin's settings.", name=self.picked))

    def _remove(self) -> None:
        from sprigcast.app.message import confirm

        name = self.picked
        if not confirm(self, tr("Remove Queue"), tr("Remove {name}? Plugins that picked it use Redemptions.",
                                                     name=name), tr("Remove"), tr("Keep")):
            return
        try:
            community.remove_queue(name)
        except ValueError as exc:
            self.say(str(exc), True)
            return
        self.picked = community.MAIN_QUEUE
        self.fill()
        self.say(tr("Removed {name}.", name=name))
