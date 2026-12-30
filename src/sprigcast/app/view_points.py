"""Viewers › Points & Games › Points (Petal pc-08 view-points-*.png, VIEWERS-SPEC.md; user "looks good" 2026-12-28).

A card per kind of points across the top (the main one, up to three more, and a dashed + Add Points); the picked
kind's settings under them beside Chat Words; Earn More (subscribers, VIPs and mods earn more) at the bottom.

The points are the Chat Bot's (sprigcast/chat_bot.py points, with Fir's extra kinds and Earn More); they keep in the
Chat Bot's settings, like the Games tab. Not built yet, so not shown: Earn More's "Everyone, Right Now"."""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from sprigcast.app import theme
from sprigcast.app.moderation_pages import CARD_GAP, Card, place_chip, words, mini_x
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PLACE_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok"}
MAIN_ROWS = (("name", "Name", "", None), ("amount", "Give", "", (0, 100000, 5)),
             ("every_min", "Every", "min", (1, 120, 1)), ("active_min", "Counts as Watching", "min", (1, 240, 1)),
             ("per_message", "Per Message", "", (0, 1000, 1)))
EXTRA_ROWS = (("name", "Name", "", None), ("word", "Chat Word", "", None), ("amount", "Give", "", (0, 100000, 5)),
              ("per_message", "Per Message", "", (0, 1000, 1)))
WORD_ROWS = (("points_word", "Check Points"), ("top_word", "Top List"), ("give_word", "Give to Someone"),
             ("stats_word", "Watch Time"))
EARN_MORE = (("subscribers", "Subscribers"), ("vips", "VIPs"), ("moderators", "Mods"))
KIND_H = 76


def points() -> dict[str, Any]:
    from sprigcast import chat_bot

    return dict(chat_bot.load()["points"])


def spin_box(value: int, limits: tuple, width: int = 80) -> QSpinBox:
    from sprigcast.app.settings_dialog import CENTRED

    spin = QSpinBox()
    spin.setRange(limits[0], limits[1])
    spin.setSingleStep(limits[2])
    spin.setGroupSeparatorShown(True)
    spin.setValue(int(value))
    spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
    spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
    spin.setStyleSheet(CENTRED)
    spin.setFixedSize(QSize(width, 32))
    return spin


def text_box(value: str, most: int, word: bool = False) -> QLineEdit:
    field = QLineEdit(("!" if word else "") + str(value))
    field.setMaxLength(most + (1 if word else 0))
    field.setFixedSize(QSize(200, 34))
    from sprigcast.app.settings_dialog import FIELD_STYLE

    field.setStyleSheet(FIELD_STYLE)  # (Petal) the same field as the number boxes, both looks
    return field


def unit(text: str) -> QLabel:
    return words(text, 13, 600, theme.MUTED)


class KindCard(QFrame):
    """(Petal) one kind of points: its name, how it's earned, Main (the first) or a small x (the others)."""

    picked = Signal(str)
    removed = Signal(str)

    def __init__(self, key: str, name: str, line: str, main: bool, on: bool):
        super().__init__()
        from sprigcast.app import icons

        self.key = key
        self.setObjectName("kindCard")
        edge = theme.ACCENT if on else theme.PANE_LINE
        self.setStyleSheet(f"#kindCard {{ background: {theme.PANE_FILL}; border: {2 if on else 1}px solid {edge};"
                           " border-radius: 12px; }")
        self.setFixedHeight(KIND_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 8, 12, 10)
        box.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(icons.pixmap("leaf", theme.TEXT, 18))
        mark.setStyleSheet("background: transparent;")
        top.addWidget(mark)
        title = words(name, 15, 800, theme.TEXT_BRIGHT)
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(title, 1)
        if main:
            chip = QLabel(tt("Main"))
            chip.setObjectName("mainPill")
            chip.setStyleSheet(f"#mainPill {{ color: {theme.ACCENT}; border: 1px solid {theme.PANE_LINE};"
                               " border-radius: 12px; padding: 1px 10px; font-size: 13px; font-weight: 800;"
                               " background: transparent; }")
            top.addWidget(chip)
        else:
            out = mini_x()
            out.setCursor(Qt.CursorShape.PointingHandCursor)
            out.setToolTip(tr("Remove {name}", name=name))
            out.setAccessibleName(tr("Remove {name}", name=name))
            out.setFixedSize(QSize(24, 24))
            out.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.MUTED};"
                              " font-size: 16px; min-height: 22px; max-height: 22px; padding: 0px; margin: 0px; }")
            out.clicked.connect(lambda: self.removed.emit(key))
            top.addWidget(out)
        box.addLayout(top)
        said = words(line, 14, 600, theme.MUTED)
        said.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        box.addWidget(said)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.picked.emit(self.key)
        super().mousePressEvent(event)


def kind_line(row: dict[str, Any], every_min: int) -> str:
    if row.get("amount"):
        return tr("{n} every {m} min", n=f"{row['amount']:,}", m=every_min)
    if row.get("per_message"):
        return tr("{n} a message", n=row["per_message"])
    return tr("Only from you and mods")


class PointsTab(QWidget):
    """The Points tab's body (the page's head, with Points On and the tabs, is Points & Games')."""

    saved = Signal(dict)  # the Chat Bot's settings as kept

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self._picked = ""  # "" = the main points, else an extra kind's key
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        self.inner = QWidget()
        self.inner.setObjectName("pointsPage")
        self.inner.setStyleSheet("#pointsPage { background: transparent; }")
        scroll.setWidget(self.inner)
        outer.addWidget(scroll)
        self.box = QVBoxLayout(self.inner)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(CARD_GAP)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        from sprigcast.app.view_run import clear

        clear(self.box)
        p = points()
        if self._picked and not any(k["key"] == self._picked for k in p["extra"]):
            self._picked = ""
        self.box.addLayout(self._kinds(p))
        middle = QHBoxLayout()
        middle.setSpacing(CARD_GAP)
        for card in (self._kind_card(p), self._words_card(p)):
            card.body.addStretch(1)
            middle.addWidget(card, 1)
        self.box.addLayout(middle)
        self.box.addWidget(self._earn_more(p))
        self.box.addStretch(1)

    # The kinds across the top --------------------------------------------------------------------------------

    def _kinds(self, p: dict[str, Any]) -> QHBoxLayout:
        from sprigcast import chat_bot

        row = QHBoxLayout()
        row.setSpacing(CARD_GAP)
        cards = [KindCard("", p["name"], kind_line(p, p["every_min"]), True, self._picked == "")]
        cards += [KindCard(k["key"], k["name"], kind_line(k, p["every_min"]), False, self._picked == k["key"])
                  for k in p["extra"]]
        for card in cards:
            card.picked.connect(self._pick)
            card.removed.connect(self._remove)
            row.addWidget(card, 1)
        if len(p["extra"]) < chat_bot.EXTRA_KINDS_MOST:
            add = QPushButton("+ " + tt("Add Points"))
            add.setObjectName("addKind")
            add.setCursor(Qt.CursorShape.PointingHandCursor)
            add.setStyleSheet(f"#addKind {{ background: transparent; border: 1px dashed {theme.MUTED};"
                              f" border-radius: 12px; color: {theme.ACCENT}; font-size: 15px; font-weight: 800;"
                              f" min-height: {KIND_H - 2}px; max-height: {KIND_H - 2}px; padding: 0px; margin: 0px; }}")
            add.setFixedHeight(KIND_H)
            add.clicked.connect(self._add)
            row.addWidget(add, 1)
        for _ in range(chat_bot.EXTRA_KINDS_MOST - len(p["extra"]) - 1):  # keeps the cards one size
            row.addStretch(1)
        return row

    def _pick(self, key: str) -> None:
        self._picked = key
        self.refresh()

    def _add(self) -> None:
        p = points()
        taken = {k["key"] for k in p["extra"]}
        name = next(n for n in (tr("Sunbeams"), tr("Acorns"), tr("Petals"), tr("Pebbles"))
                    if "".join(ch for ch in n.lower() if ch.isalnum()) not in taken)
        p["extra"] = [*p["extra"], {"name": name, "word": "", "per_message": 0, "amount": 0}]
        kept = self._keep(p)
        if kept:
            self._picked = kept["points"]["extra"][-1]["key"]
            self.refresh()

    def _remove(self, key: str) -> None:
        from sprigcast.app.message import confirm

        p = points()
        kind = next((k for k in p["extra"] if k["key"] == key), None)
        if kind is None or not confirm(self, tr("Remove {name}?", name=kind["name"]),
                                       tr("Viewers keep what they have, but no one earns or spends {name} again.",
                                          name=kind["name"]), tr("Remove"), tr("Keep It")):
            return
        p["extra"] = [k for k in p["extra"] if k["key"] != key]
        self._keep(p)

    # The picked kind -------------------------------------------------------------------------------------------

    def _kind_card(self, p: dict[str, Any]) -> Card:
        main = self._picked == ""
        kind = p if main else next(k for k in p["extra"] if k["key"] == self._picked)
        card = Card(kind["name"])
        for n, (key, name, what, limits) in enumerate(MAIN_ROWS if main else EXTRA_ROWS):
            last = n == len(MAIN_ROWS if main else EXTRA_ROWS) - 1
            if limits is None:
                field = text_box(kind[key], 20, word=key == "word")
                field.editingFinished.connect(lambda k=key, f=field: self._set_kind(k, f.text()))
                card.row(name, field, last=last)
            else:
                spin = spin_box(kind[key], limits)
                spin.editingFinished.connect(lambda k=key, s=spin: self._set_kind(k, int(s.value())))
                card.row(name, spin, *([unit(tr(what))] if what else []), last=last)
        return card

    def _set_kind(self, key: str, value: Any) -> None:
        p = points()
        if isinstance(value, str):
            value = value.strip().lstrip("!")
            if not value:
                self.refresh()
                return
        index = -1
        if self._picked == "":
            if p.get(key) == value:
                return
            p[key] = value
        else:
            rows = [dict(k) for k in p["extra"]]
            index = [k["key"] for k in rows].index(self._picked)
            if rows[index].get(key) == value:
                return
            rows[index][key] = value
            p["extra"] = rows
        kept = self._keep(p, quiet=True)
        if kept and index >= 0 and key == "name":  # an extra kind's key is made from its name
            extra = kept["points"]["extra"]
            self._picked = extra[index]["key"] if index < len(extra) else ""
        if kept:
            self.refresh()  # the card's title and the kind card's words follow

    # Chat Words and Places -------------------------------------------------------------------------------------

    def _words_card(self, p: dict[str, Any]) -> Card:
        from sprigcast import chat_bot
        from sprigcast.app import shown_places

        card = Card("Chat Words")
        for key, name in WORD_ROWS:
            field = text_box(p[key], 25, word=True)
            field.editingFinished.connect(lambda k=key, f=field: self._set_word(k, f.text()))
            extra = [unit(tr("Mods"))] if key == "give_word" else []
            card.row(name, *extra, field)
            if key == "top_word":
                shows = spin_box(p["top_count"], (1, 10, 1))
                shows.editingFinished.connect(lambda s=shows: self._set_word("top_count", int(s.value())))
                card.row("Top List Shows", shows, unit(tr("viewers")))
        places = set(p["places"])
        chips = {place: place_chip(place, PLACE_NAMES.get(place, place.title()), place in places,
                                   lambda on, pl=place: self._set_place(pl, on)) for place in chat_bot.POINT_PLACES}
        card.row("Places", *chips.values(), last=True)
        shown_places.show_mine(chips)
        return card

    def _set_word(self, key: str, value: Any) -> None:
        p = points()
        if isinstance(value, str):
            value = value.strip().lstrip("!").lower()
            if not value:
                self.refresh()
                return
        if p.get(key) == value:
            return
        p[key] = value
        self._keep(p)

    def _set_place(self, place: str, on: bool) -> None:
        from sprigcast import chat_bot

        p = points()
        now = set(p["places"]) | {place} if on else set(p["places"]) - {place}
        p["places"] = [pl for pl in chat_bot.POINT_PLACES if pl in now]
        self._keep(p, quiet=True)

    # Earn More -------------------------------------------------------------------------------------------------

    def _earn_more(self, p: dict[str, Any]) -> Card:
        from sprigcast import chat_bot

        card = Card("Earn More")
        row = QHBoxLayout()
        row.setContentsMargins(0, 8, 0, 10)
        row.setSpacing(0)
        for n, (key, name) in enumerate(EARN_MORE):
            if n:
                line = QFrame()
                line.setObjectName("earnLine")
                line.setFixedWidth(1)
                line.setStyleSheet(f"#earnLine {{ background: {theme.PANE_LINE}; border: none; }}")
                row.addWidget(line)
            cell = QVBoxLayout()
            cell.setSpacing(6)
            label = unit(tt(name))
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.addWidget(label)
            spin = spin_box(p["earn_more"][key], (1, chat_bot.EARN_MORE_MOST, 1))
            spin.setAccessibleName(tr("{who} earn this many times the points", who=tt(name)))
            spin.editingFinished.connect(lambda k=key, s=spin: self._set_more(k, int(s.value())))
            line = QHBoxLayout()
            line.addStretch(1)
            line.addWidget(spin)
            line.addWidget(unit("x"))
            line.addStretch(1)
            cell.addLayout(line)
            row.addLayout(cell, 1)
        card.body.addLayout(row)
        return card

    def _set_more(self, key: str, value: int) -> None:
        p = points()
        if p["earn_more"].get(key) == value:
            return
        p["earn_more"] = {**p["earn_more"], key: value}
        self._keep(p, quiet=True)

    # Keeping -----------------------------------------------------------------------------------------------------

    def set_on(self, on: bool) -> None:
        p = points()
        p["enabled"] = bool(on)
        self._keep(p, quiet=True)

    def _keep(self, p: dict[str, Any], quiet: bool = False) -> dict[str, Any]:
        """Saves the points; quiet: the page as shown is already right (a switch or box changed), so nothing is
        rebuilt under the pointer."""
        from sprigcast import chat_bot

        data = chat_bot.load()
        data["points"] = p
        try:
            kept = chat_bot.save(data)
        except ValueError as exc:  # a chat word another command or plugin owns
            from sprigcast.app.message import information

            information(self, tr("Points"), str(exc))
            self.refresh()
            return {}
        self.saved.emit(kept)
        if not quiet:
            self.refresh()
        return kept
