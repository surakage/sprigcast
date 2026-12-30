"""Viewers › Walk-Ons (Petal pc-08 view-walkons-*.png, VIEWERS-SPEC.md; user "looks good" 2026-12-28).

A card per viewer: where they chat (a globe = any place), their sound and Play; click the card to change it; a dashed
+ Add Viewer. The sound plays on the viewer's first chat line each stream, while you're live (chat_bot.walk_on_for).
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from sprigcast.app import theme
from sprigcast.app.moderation_pages import CARD_GAP, ModPage, button, logo, words, mini_x
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PLACES = (("", "Any Place"), ("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"))
CARD_H = 96


def walk_ons() -> dict[str, Any]:
    from sprigcast import chat_bot

    return dict(chat_bot.load()["walk_ons"])


def place_mark(place: str, size: int = 22) -> QLabel:
    if place:
        return logo(place, size)
    from sprigcast.app import icons

    mark = QLabel()
    mark.setPixmap(icons.pixmap("pack:globe", theme.TEXT, size))
    mark.setStyleSheet("background: transparent;")
    mark.setFixedSize(QSize(size, size))
    mark.setToolTip(tr("Any Place"))
    return mark


class WalkCard(QFrame):
    """(Petal) one viewer: place and name, the x; the sound and Play under them. A click opens it."""

    def __init__(self, item: dict[str, Any], missing: bool, open_it: Callable, remove: Callable, play: Callable):
        super().__init__()
        from sprigcast.app import icons

        self.setObjectName("walkCard")
        self.setStyleSheet(f"#walkCard {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
                           " border-radius: 12px; }")
        self.setFixedHeight(CARD_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr("Change {name}'s walk-on", name=item["user"]))
        self._open = open_it
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 10, 12, 12)
        box.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(place_mark(item["platform"]))
        name = words(item["user"], 15, 800, theme.TEXT_BRIGHT)
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(name, 1)
        out = mini_x()
        out.setCursor(Qt.CursorShape.PointingHandCursor)
        out.setToolTip(tr("Remove {name}'s walk-on", name=item["user"]))
        out.setAccessibleName(tr("Remove {name}'s walk-on", name=item["user"]))
        out.setFixedSize(QSize(24, 24))
        out.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.MUTED};"
                          " font-size: 16px; min-height: 22px; max-height: 22px; padding: 0px; margin: 0px; }")
        out.clicked.connect(remove)
        top.addWidget(out)
        box.addLayout(top)
        low = QHBoxLayout()
        low.setSpacing(10)
        note = QLabel()
        note.setPixmap(icons.pixmap("note", theme.MUTED, 16))
        note.setStyleSheet("background: transparent;")
        low.addWidget(note)
        sound = words(tr("{name} (missing)", name=item["sound"]) if missing else item["sound"], 14, 600,
                      theme.WARN if missing else theme.MUTED)
        sound.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        low.addWidget(sound, 1)
        go = button("Play", "sky", height=30)
        go.setAccessibleName(tr("Play {name}'s walk-on", name=item["user"]))
        go.setEnabled(not missing)
        go.clicked.connect(play)
        low.addWidget(go)
        box.addLayout(low)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._open()
        super().mousePressEvent(event)


class WalkOnsPage(QWidget):
    """Walk-Ons: the head (Walk-Ons On) over the viewers' cards."""

    saved = Signal(dict)

    def __init__(self, sounds: Callable[[], list[str]], parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app.live_stage import Switch

        self._sounds = sounds
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.page = ModPage("Walk-Ons")
        box.addWidget(self.page)
        self.page.head.addWidget(words(tt("Walk-Ons On"), 14, 800, theme.TEXT_BRIGHT))
        self.on = Switch()
        self.on.setAccessibleName(tr("Walk-Ons On"))
        self.on.toggled.connect(lambda on: self._keep({**walk_ons(), "enabled": bool(on)}, quiet=True))
        self.page.head.addWidget(self.on)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setObjectName("walkPage")
        inner.setStyleSheet("#walkPage { background: transparent; }")
        scroll.setWidget(inner)
        self.page.well.addWidget(scroll, 1)
        outer = QVBoxLayout(inner)
        outer.setContentsMargins(0, 0, 0, 0)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(CARD_GAP)
        self.grid.setVerticalSpacing(CARD_GAP)
        for column in range(3):
            self.grid.setColumnStretch(column, 1)
        outer.addLayout(self.grid)
        outer.addStretch(1)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        from sprigcast import chat_bot
        from sprigcast.app.view_run import clear

        walk = walk_ons()
        self.on.blockSignals(True)
        self.on.setChecked(bool(walk["enabled"]))
        self.on.blockSignals(False)
        clear(self.grid)
        names = set(self._sounds())
        items = walk["items"]
        for n, item in enumerate(items):
            card = WalkCard(item, bool(names) and item["sound"] not in names, lambda i=item: self._edit(i),
                            lambda _=False, i=item: self._remove(i), lambda _=False, i=item: self._play(i))
            self.grid.addWidget(card, n // 3, n % 3)
        if len(items) < chat_bot.WALK_ONS_MAX:
            add = QPushButton("+ " + tt("Add Viewer"))
            add.setObjectName("addWalk")
            add.setCursor(Qt.CursorShape.PointingHandCursor)
            add.setStyleSheet(f"#addWalk {{ background: transparent; border: 1px dashed {theme.MUTED};"
                              f" border-radius: 12px; color: {theme.ACCENT}; font-size: 15px; font-weight: 800;"
                              f" min-height: {CARD_H - 2}px; max-height: {CARD_H - 2}px; padding: 0px; margin: 0px; }}")
            add.setFixedHeight(CARD_H)
            add.clicked.connect(lambda: self._edit(None))
            n = len(items)
            self.grid.addWidget(add, n // 3, n % 3)

    def _edit(self, item: dict[str, Any] | None) -> None:
        from sprigcast.app.view_run import StartPopup, line_box

        start = item or {"user": "", "platform": "", "sound": ""}
        pop = StartPopup(self, "Walk-On" if item else "New Walk-On", "Save", width=520, icon="note")
        panel = pop.panel("Viewer")
        name = line_box(start["user"], tr("Their name"), 60)
        name.setFixedWidth(220)
        panel.row("Name", name)
        place = QComboBox()
        from sprigcast.app import shown_places

        gone = shown_places.chat_hidden()
        for key, words_ in PLACES:
            if key not in gone or key == start["platform"]:
                place.addItem(tr(words_), key)
        place.setCurrentIndex(max(0, place.findData(start["platform"])))
        place.setFixedSize(QSize(220, 34))
        panel.row("Place", place)
        sound = QComboBox()
        names = self._sounds()
        if start["sound"] and start["sound"] not in names:
            sound.addItem(tr("{name} (missing)", name=start["sound"]), start["sound"])
        for n in names:
            sound.addItem(n, n)
        if not sound.count():
            sound.addItem(tr("No sounds in this garden"), "")
        sound.setCurrentIndex(max(0, sound.findData(start["sound"])))
        sound.setFixedSize(QSize(220, 34))
        panel.row("Sound", sound, last=True)

        def wrong() -> str:
            if not name.text().strip().lstrip("@"):
                return tr("Type the viewer's name.")
            if not sound.currentData():
                return tr("Add a sound sprig to your garden first.")
            return ""

        if not pop.run(wrong):
            return
        new = {"user": name.text().strip().lstrip("@").lower(), "platform": place.currentData() or "",
               "sound": sound.currentData()}
        walk = walk_ons()
        items = [i for i in walk["items"] if i != item and (i["user"], i["platform"]) != (new["user"], new["platform"])]
        at = walk["items"].index(item) if item in walk["items"] else len(items)
        items.insert(min(at, len(items)), new)
        self._keep({**walk, "items": items})

    def _remove(self, item: dict[str, Any]) -> None:
        walk = walk_ons()
        self._keep({**walk, "items": [i for i in walk["items"] if i != item]})

    def _play(self, item: dict[str, Any]) -> None:
        from sprigcast import chat_actions
        from sprigcast.core import workers

        def job() -> None:
            try:
                chat_actions.sound(None, [], target=item["sound"])
            except Exception as exc:  # noqa: BLE001 (no such sound sprig)
                log.info("walk-ons: sound didn't play (%s)", exc)

        workers.run(job, name="chat-bot")

    def _keep(self, walk: dict[str, Any], quiet: bool = False) -> None:
        from sprigcast import chat_bot

        data = chat_bot.load()
        data["walk_ons"] = walk
        try:
            kept = chat_bot.save(data)
        except ValueError as exc:
            from sprigcast.app.message import information

            information(self, tr("Walk-Ons"), str(exc))
            return
        self.saved.emit(kept)
        if not quiet:
            self.refresh()
