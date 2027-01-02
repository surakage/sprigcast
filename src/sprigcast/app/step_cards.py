"""Cards in a plugin's settings steps (Petal's pattern for games with many settings, user 2026-12-27: Tier Vote "looks
a lot better", Word Bloom and Lucky Leaf Wheel "looks good"): short steps of cards instead of one long list.

A plugin names them on its Source class. Each setting keeps its own saved value, its name (`labels`), its tooltip
(`hints`) and its `shows_when`; a card that's hidden leaves no hole.
  switch_cards = {"auto_spin": "refresh", "teams": ("people", "Second Line")}
                                an on/off as a card: its icon, its switch, its name. Cards named one after another in
                                `steps` stand together, three across (two when there are two or four). A second line
                                may count something: ("edit", ("own_puzzles", count(text), "{n} Puzzles", "1 Puzzle"))
  place_cards = ("twitch", "youtube", "kick")
                                where chat plays, as one row of small cards with each place's logo (`row_places` says
                                which place a key with another name is about)
  pick_cards = {"mode": {"solo": ("star", "Second Line"), "teams": "people"}}
                                a short fixed list (`choices`) as a card for each pick
  setups = {"step": "Quick Start", "cards": (("Full Show", "3 Puzzles", "star", {"puzzles": 3, "teams": False}),)}
                                ready-made setups at the top of a step: a press fills its settings in; one is ringed
                                while every setting it names is as it left it
  edit_words = {"say_levels": ("level_words", "done_words")}
                                an Edit Words button before that switch; it opens those boxes in the same panel
  opens = {"sound_spin": ("Each Sound", "Choose", ("sound_spin", "sound_win"))}
                                a row with a button, at its first setting's place, that opens those rows
  page_cards = {"jar_twitch": (("Basket", "folder", ("jar_twitch", "jar_kick"), "Pick a Reward"), ...)}
                                a card for each of a few fixed things, at that setting's place; it opens to its rows.
                                Its second line is what's picked in it, or the last words
  number_pairs = {"visit_least": ("visit_most", "to")}
                                two numbers on one row ("6 to 12 min"), under the first one's name
  keep_one = (("kind_animals", "kind_food"),)
                                on/offs of which one always stays on: the last one on can't be turned off
  tile_grid = {"wedges": {"across": 6, "count": 24, "kinds": (("points", "Points"), ("wilt", "Wilt")),
               "short": {"free": "Free"}, "number": (1, 100000, 50), "start": "wilt, 500", "colors": colors(text),
               "edit": "This Wedge", "reset": "Reset Wedges", "least": 1}}
                                a text of items (numbers, or a kind's name) as tiles with a colour strip each; a press
                                picks one, the row under them changes it. `least`: number tiles that must stay
  word_tiles = {"squares": {"across": 3, "most": 40, "pictures": "folder"}}
                                a text of lines as word tiles with a dashed Add; a press opens the line's card
                                under them (app/word_tiles.py has the rest)
  fills = {"difficulty": {"hard": {"level_time": 120}, ...}}
                                a pick that fills other settings in when it's made (typed over afterwards, they stay)

An icon is a name of the icon pack ("star") or of app/icons, or a picture's path.
"""

from __future__ import annotations

import os
from typing import Any

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import card as card_look
from sprigcast.app import icon_pack, icons, settings_parts, theme
from sprigcast.core.lang import tr, tt

PAIR_PICK_W = 104  # each of two picks on one row
SWITCH_H, PLACE_H, WIDE_H, TILE_H = 84, 48, 60, 38
GAP = 10


def _spec(cls, name: str) -> dict:
    return dict(getattr(cls, name, None) or {})


def _drawing(name: str, size: int) -> QPixmap:
    if os.sep in name or "/" in name:
        ratio = 2
        pic = QPixmap(name)
        if not pic.isNull():
            pic = pic.scaled(QSize(size * ratio, size * ratio), Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
            pic.setDevicePixelRatio(ratio)
        return pic
    return icons.pixmap(f"pack:{name}" if name in icon_pack.PATHS else name, theme.TEXT_BRIGHT, size, 2.0)


def _icon(name: str) -> QLabel:
    """The card's icon in a quiet square (a picture stands on its own)."""
    label = QLabel()
    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    picture = "/" in name or os.sep in name
    label.setPixmap(_drawing(name, 30 if picture else 16))
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setFixedSize(30, 30)
    label.setStyleSheet("background: transparent; border: none;" if picture else
                        f"background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE}; border-radius: 8px;")
    return label


class _Words(QLabel):
    """A line that ends in "…" when its card hasn't room. A name may take `lines` of them first."""

    def __init__(self, text: str, look: str, lines: int = 1):
        super().__init__(text)
        self.lines = lines
        self.full = text
        self.setStyleSheet(look + " background: transparent; border: none;")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def say(self, text: str) -> None:
        self.full = text
        self._fit()
        grid = self.parent().parent() if self.parent() is not None else None
        if isinstance(grid, Grid):  # (a longer second line may need a line more: the grid's cards grow together)
            grid.fit()

    def _fit(self) -> None:
        self.setText("\n".join(self.split(max(20, self.width()))))

    def split(self, width: int) -> list[str]:
        """The words as they stand in that width."""
        size = self.fontMetrics()

        def fits(words: list[str]) -> bool:
            # (Petal 01-02, Canopy Quiz in French) asked the way it's cut: a whole-number width said "fits" for words
            # a part of a pixel too long, and they were cut on one line instead of taking the second
            text = " ".join(words)
            return size.elidedText(text, Qt.TextElideMode.ElideRight, width) == text

        rest, out = self.full.split(), []
        while rest and len(out) < self.lines - 1 and not fits(rest):
            n = 1
            while n < len(rest) and fits(rest[:n + 1]):
                n += 1
            out.append(size.elidedText(" ".join(rest[:n]), Qt.TextElideMode.ElideRight, width))
            rest = rest[n:]
        if rest or not out:
            out.append(size.elidedText(" ".join(rest), Qt.TextElideMode.ElideRight, width))
        return out

    def sizeHint(self) -> QSize:  # noqa: N802 (one line's width, whatever it's cut to now)
        size = self.fontMetrics()
        return QSize(size.horizontalAdvance(self.full) + 2, size.height() * len(self.text().split("\n")))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(20, self.sizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()


def _name(text: str, lines: int = 1) -> _Words:
    return _Words(text, f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px;", lines)


def _note(text: str, lines: int = 1) -> _Words:
    return _Words(text, f"color: {theme.LABEL}; font-weight: 700; font-size: 12px;", lines)


class Card(QFrame):
    """A card you press (a click, Enter or Space). `ringed` marks the one that's picked."""

    pressed = Signal()

    def __init__(self, name: str, tip: str = "", tall: int = WIDE_H, tab: bool = True):
        super().__init__()
        self.setObjectName("stepCard")
        self.setFixedHeight(tall)
        self.setMinimumWidth(96)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if tab:
            self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(name)
        self.setToolTip(tip or name)
        self.ringed = None
        self.ring(False)

    def ring(self, on: bool) -> None:
        if on == self.ringed:
            return
        self.ringed = on
        edge = f"2px solid {theme.ACCENT}" if on else f"1px solid {theme.EDGE_STRONG}"
        self.setStyleSheet(f"#stepCard {{ background: {theme.RAISED}; border: {edge}; border-radius: 12px; }}"
                           f" #stepCard:hover, #stepCard:focus {{ border-color: {theme.ACCENT if on else theme.MUTED}; }}")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.pressed.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.pressed.emit()
        else:
            super().keyPressEvent(event)


def switch_card(switch: QCheckBox, name: str, icon: str, note: str = "", tip: str = "") -> Card:
    """An on/off: its icon and its switch over its name. A press anywhere on it turns it."""
    card = Card(name, tip, SWITCH_H, tab=False)  # (the switch in it takes the keyboard)
    box = QVBoxLayout(card)
    box.setContentsMargins(12, 10, 12, 10)
    box.setSpacing(3)
    top = QHBoxLayout()
    top.setContentsMargins(0, 0, 0, 0)
    top.addWidget(_icon(icon))
    top.addStretch(1)
    top.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
    box.addLayout(top)
    box.addStretch(1)
    card.words = _name(name, 2)  # (a long name, or another language's, takes a second line: Grid.fit)
    box.addWidget(card.words)
    card.note = _note(note) if note else None
    card.base, card.room = SWITCH_H + (18 if note else 0), 26
    if note:
        box.addWidget(card.note)
    switch.setAccessibleName(name)
    card.pressed.connect(lambda: switch.isEnabled() and switch.toggle())
    return card


def place_card(switch: QCheckBox, name: str, place: str, tip: str = "", noted: bool = False) -> Card:
    """Where chat plays: the place's logo, its name, its switch. noted: with a second line (`place_notes`)."""
    from sprigcast.app import platform_logos

    card = Card(name, tip, WIDE_H if noted else PLACE_H, tab=False)
    row = QHBoxLayout(card)
    row.setContentsMargins(10, 0, 10, 0)
    row.setSpacing(8)
    if place and platform_logos.has_logo(place):
        logo = QLabel()
        logo.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        logo.setPixmap(platform_logos.tile(place, 20))
        logo.setStyleSheet("background: transparent; border: none;")
        row.addWidget(logo)
    if noted:
        words = QVBoxLayout()
        words.setContentsMargins(0, 0, 0, 0)
        words.setSpacing(1)
        words.addStretch(1)
        card.note = _note(" ")
        words.addWidget(_name(name))
        words.addWidget(card.note)
        words.addStretch(1)
        row.addLayout(words, 1)
    else:
        row.addWidget(_name(name), 1)
    row.addWidget(switch)
    switch.setAccessibleName(name)
    card.pressed.connect(lambda: switch.isEnabled() and switch.toggle())
    return card


def wide_card(name: str, note: str = "", icon: str = "", tip: str = "") -> Card:
    """A pick, a setup or a thing that opens: its icon beside its name and second line."""
    card = Card(f"{name}, {note}" if note else name, tip or name)
    row = QHBoxLayout(card)
    row.setContentsMargins(11, 0, 11, 0)
    row.setSpacing(10)
    if icon:
        row.addWidget(_icon(icon))
    words = QVBoxLayout()
    words.setContentsMargins(0, 0, 0, 0)
    words.setSpacing(1)
    words.addStretch(1)
    card.words = _name(name, 2)
    card.base, card.room = WIDE_H, 24 + (40 if icon else 0)
    words.addWidget(card.words)
    # (Dew, build 6: a picked reward's name was cut, "Throw a Honey ...") the second line wraps once before it's cut
    card.note = _note(note, 2)
    if not note:  # (never shown before it's on its card: Qt makes a window of it for that moment)
        card.note.hide()
    words.addWidget(card.note)
    words.addStretch(1)
    row.addLayout(words, 1)
    return card


class Grid(QFrame):
    """Cards three across; the ones hidden (`shows_when`) leave no hole."""

    def __init__(self, kind: str):
        super().__init__()
        self.setObjectName("setRow")  # (the panel paints its line under it, as under any row)
        self.kind = kind
        self.cards: list[Card] = []
        self.dealt: list[Card] | None = None
        self.lay = QGridLayout(self)
        self.lay.setContentsMargins(0, 8, 0, 8)
        self.lay.setSpacing(GAP)

    def add(self, card: Card) -> None:
        card.setParent(self)
        card.show()  # (Qt hides a widget given a parent; it shows with its panel)
        self.cards.append(card)
        self.deal()

    def deal(self) -> None:
        shown = [c for c in self.cards if not c.isHidden()]
        if self.parentWidget() is not None or not shown:
            self.setVisible(bool(shown))
        else:  # (user, build 14: blinking) shown before it has a parent it flashed as a window of its own: a fresh
            self.setAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide, False)  # widget shows with its panel
            self.setAttribute(Qt.WidgetAttribute.WA_WState_Hidden, False)
        if shown == self.dealt:
            return
        self.dealt = shown
        for card in self.cards:
            self.lay.removeWidget(card)
        across = 2 if len(shown) in (2, 4) or self.kind == "place" and len(shown) < 4 else 3  # (Petal: a platform
        # alone keeps the width it has beside the others)
        for col in range(3):
            self.lay.setColumnStretch(col, 1 if col < across else 0)
        for n, card in enumerate(shown):
            self.lay.addWidget(card, *divmod(n, across))
        self.across = across
        self.fit()
        self.updateGeometry()

    def fit(self) -> None:
        """A grid's cards share one height, a line more when a name or a second line takes another one."""
        shown = [c for c in self.dealt or () if hasattr(c, "words")]
        if not shown:
            return
        width = (self.width() - GAP * (self.across - 1)) // self.across
        more = 0
        for card in shown:
            card.words.ensurePolished()
            if self.width() > 200:  # (laid out: before that its width says nothing)
                room = max(20, width - card.room)
                extra = card.words.fontMetrics().height() * (len(card.words.split(room)) - 1)
                note = getattr(card, "note", None)
                if note is not None and note.lines > 1 and not note.isHidden():
                    note.ensurePolished()
                    extra += note.fontMetrics().height() * (len(note.split(room)) - 1)
                more = max(more, extra)
        tall = max(c.base for c in shown) + more
        for card in shown:
            if card.height() != tall or card.minimumHeight() != tall:
                card.setFixedHeight(tall)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.fit()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.updateGeometry()  # cards that grew a line while their step was hidden: its panel hears of it only now


class _Tile(QAbstractButton):
    """One item of the grid: its colour strip and its words; ringed when it's the one being changed."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.colour, self.picked = "", False
        self.setFixedHeight(TILE_H)
        self.setMinimumWidth(48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(72, TILE_H)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        wide = 2.0 if self.picked else 1.0
        box = QRectF(self.rect()).adjusted(wide / 2, wide / 2, -wide / 2, -wide / 2)
        shape = QPainterPath()
        shape.addRoundedRect(box, 9, 9)
        painter.fillPath(shape, QColor(theme.RAISED))
        if self.colour:
            painter.save()
            painter.setClipPath(shape)
            painter.fillRect(QRectF(0, 0, 7, self.height()), QColor(self.colour))
            line = QColor(theme.TEXT_BRIGHT)  # (Petal) a thin edge, or a dark strip is lost on the dark theme
            line.setAlpha(70)
            painter.fillRect(QRectF(7, 0, 1, self.height()), line)
            painter.restore()
        lit = self.picked or self.hasFocus() or self.underMouse()
        painter.setPen(QPen(QColor(theme.ACCENT if self.picked else theme.MUTED if lit else theme.EDGE_STRONG), wide))
        painter.drawPath(shape)
        font = self.font()
        font.setPixelSize(13)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_BRIGHT))
        room = self.rect().adjusted(11, 0, -5, 0)
        words = painter.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, room.width())
        painter.drawText(room, Qt.AlignmentFlag.AlignCenter, words)

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()


class Tiles(QFrame):
    """A text of items ("wilt, 500, 300") as tiles; the row under them changes the picked one. The setting's own box
    (hidden) keeps the text, so Save and Reset find it where they always did."""

    def __init__(self, box, spec: dict):
        super().__init__()
        self.setObjectName("setRow")
        self.box, self.spec = box, spec
        self.names = dict(spec["kinds"])
        self.numbers = next(iter(self.names))  # (the first kind is the one with a number)
        self.at, self.busy = 0, False
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 8, 0, 10)
        grid.setSpacing(8)
        self.tiles = []
        for n in range(int(spec["count"])):
            tile = _Tile(self)
            tile.clicked.connect(lambda _on=False, n=n: self.pick(n))
            grid.addWidget(tile, *divmod(n, int(spec.get("across", 6))))
            self.tiles.append(tile)
        self.kind = card_look.combo(max(len(tt(words)) for _kind, words in spec["kinds"]))
        self.kind.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        for kind, words in spec["kinds"]:
            self.kind.addItem(tt(words), kind)
        from sprigcast.app.settings_dialog import _snug_number

        least, most, step = spec["number"]
        self.number = QSpinBox()
        self.number.setRange(least, most)
        self.number.setSingleStep(step)
        _snug_number(self.number, str(most), "")
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(self.kind)
        line.addWidget(self.number)
        self.row = settings_parts.SetRow(spec["edit"], holder)
        self.kind.setAccessibleName(tt(spec["edit"]))
        self.number.setAccessibleName(tt(spec["edit"]))
        self.kind.currentIndexChanged.connect(self._change)
        self.number.valueChanged.connect(self._change)
        changes(box).connect(self.show_all)
        self.show_all()

    def setVisible(self, on: bool) -> None:  # noqa: N802 (the row under it goes with it)
        super().setVisible(on)
        if getattr(self, "row", None) is not None:
            self.row.setVisible(on)

    def _text(self) -> str:
        return self.box.toPlainText() if hasattr(self.box, "toPlainText") else self.box.text()

    def items(self) -> list[str]:
        """The saved items, one for each tile (a missing or strange one is the ready-made wheel's)."""
        start = [x.strip() for x in str(self.spec["start"]).split(",")]
        now = [x.strip().lower() for x in self._text().split(",")]
        out = []
        for n in range(len(self.tiles)):
            item = now[n] if n < len(now) else ""
            out.append(item if item.isdigit() or (item in self.names and item != self.numbers) else start[n])
        return out

    def words(self, item: str) -> str:
        if item.isdigit():
            return f"{int(item):,}"
        return tt(dict(self.spec.get("short") or {}).get(item) or self.names[item])

    def show_all(self, *_args) -> None:
        items = self.items()
        colours = list(self.spec["colors"](", ".join(items))) if self.spec.get("colors") else []
        for n, (tile, item) in enumerate(zip(self.tiles, items)):
            tile.colour = colours[n] if n < len(colours) else ""
            tile.picked = n == self.at
            tile.setText(self.words(item))
            tile.setAccessibleName(f"{n + 1}, {self.words(item)}")
            tile.update()
        self.busy = True
        item = items[self.at]
        self.kind.setCurrentIndex(self.kind.findData(self.numbers if item.isdigit() else item))
        self.number.setVisible(item.isdigit())
        if item.isdigit() and self.number.value() != int(item):
            self.number.setValue(int(item))
        # the last number tiles stay numbers (a wheel with nothing to win has no game)
        self.kind.setEnabled(not item.isdigit() or
                             sum(i.isdigit() for i in items) > int(self.spec.get("least", 1)))
        self.busy = False

    def pick(self, n: int) -> None:
        self.at = n
        self.show_all()

    def _change(self, *_args) -> None:
        if self.busy:
            return
        items = self.items()
        kind = self.kind.currentData()
        items[self.at] = str(self.number.value()) if kind == self.numbers else kind
        self._put(", ".join(items))

    def reset(self) -> None:
        self._put(str(self.spec["start"]))

    def _put(self, text: str) -> None:
        if hasattr(self.box, "setPlainText"):
            self.box.setPlainText(text)
        else:
            self.box.setText(text)


def changes(box):
    """The signal a box sends when it's changed."""
    for name in ("currentIndexChanged", "toggled", "valueChanged", "textChanged", "changed"):
        signal = getattr(box, name, None)
        if signal is not None and hasattr(signal, "connect"):
            return signal
    return getattr(getattr(box, "group", None), "idToggled", None)


class Step:
    """One step's cards, while the pop-up is laid out: `put` takes each of its settings in turn."""

    def __init__(self, dialog, frame, title: str, made: dict[str, QWidget], label):
        cls = dialog._cls
        self.dialog, self.frame, self.title, self.made, self.label = dialog, frame, title, made, label
        self.switches, self.places = _spec(cls, "switch_cards"), tuple(getattr(cls, "place_cards", None) or ())
        self.picks, self.pairs = _spec(cls, "pick_cards"), _spec(cls, "number_pairs")
        self.words, self.opens, self.pages = (_spec(cls, "edit_words"), _spec(cls, "opens"), _spec(cls, "page_cards"))
        # (app/shown_places) a page's first setting can be a hidden platform's: the cards stand at the next one's place
        self.pages = {next((k for card in cards for k in card[2] if k in made), lead): cards
                      for lead, cards in self.pages.items()}
        self.setups, self.tiles = _spec(cls, "setups"), _spec(cls, "tile_grid")
        self.word_tiles = _spec(cls, "word_tiles")
        self.away = {k for keys in self.words.values() for k in keys}
        self.away |= {k for lead, (_n, _b, keys) in self.opens.items() for k in keys if k != lead}
        self.away |= {k for lead, cards in self.pages.items() for card in cards for k in card[2] if k != lead}
        self.away |= {second for second, _word in self.pairs.values()}
        self.away |= {spec["pictures"] for spec in self.word_tiles.values() if spec.get("pictures")}
        self.inners: list[QVBoxLayout] = []
        self.to_make: list[tuple[str, str, tuple]] = []  # (panel's name, the page's name, its settings, its opener)

    def start(self, inner: QVBoxLayout) -> None:
        """What stands over the step's first setting: its ready-made setups."""
        if self.setups and self.setups.get("step") == self.title:
            inner.addWidget(self._setups())

    def put(self, key: str, inner: QVBoxLayout, panel: str) -> bool:
        """True when the setting is drawn here (or on a page of its own), not as a plain row."""
        home = inner.parentWidget()
        if inner not in self.inners:
            self.inners.append(inner)
        if home is not None:
            self.dialog.__dict__.setdefault("card_panels", {}).setdefault(home, []).append(key)
        dialog, made = self.dialog, self.made
        if key in self.away:
            return True
        tip = tr(str(_spec(dialog._cls, "hints").get(key) or ""))
        if key in self.switches and isinstance(made[key], QCheckBox):
            icon = self.switches[key]
            icon, note = icon if isinstance(icon, tuple) else (icon, "")
            counted = note if isinstance(note, tuple) else None
            card = switch_card(made[key], dialog._name(key), icon, " " if counted else tt(note) if note else "", tip)
            if counted:
                self._follow_count(card, *counted)
            self._deal(inner, "switch", key, card)
        elif key in self.places and isinstance(made[key], QCheckBox):
            from sprigcast.app.settings_dialog import _platform_of

            place = _platform_of(key) or _spec(dialog._cls, "row_places").get(key, "")
            say = _spec(dialog._cls, "place_notes").get(key)
            card = place_card(made[key], dialog._name(key), place, tip, noted=say is not None)
            if say is not None:
                self._follow_place(card, say)
            self._deal(inner, "place", key, card)
        elif key in self.picks and isinstance(dialog.fields.get(key), QComboBox):
            grid = self._picks(key)
            dialog.rows[key] = grid
            inner.addWidget(grid)
        elif key in self.tiles:
            tiles = self._tiles(key, inner)
            inner.addWidget(tiles)
            inner.addWidget(tiles.row)
        elif key in self.word_tiles:
            inner.addWidget(self._word_tiles(key, inner))
        elif key in self.pairs:
            inner.addWidget(self._pair(key))
        elif key in self.words:
            row, texts = self._row(key), tuple(self.words[key])
            button = self._opener("Edit Words", panel, dialog._name(key), texts)
            row.layout().insertWidget(row.layout().count() - 1, button)
            self._hides_with(button, texts)
            inner.addWidget(row)
        elif key in self.opens:
            name, words, keys = self.opens[key]
            row = settings_parts.SetRow(tt(name), self._opener(words, panel, tt(name), tuple(keys)))
            self._hides_with(row, tuple(keys))
            inner.addWidget(row)
        elif key in self.pages:
            grid = self._grid("page")
            for name, icon, keys, blank in self.pages[key]:
                card = wide_card(tt(name), tt(blank), icon)
                card.pressed.connect(self._page(panel, tt(name), tuple(keys)))
                self._follow_note(card, tuple(keys), tt(blank))
                grid.add(card)
                self._hides_with(card, tuple(keys))
            inner.addWidget(grid)
        else:
            return False
        return True

    def _row(self, key: str) -> QWidget:
        from sprigcast.app.plugin_steps import _row

        return _row(self.dialog, key, self.made[key], self.label)

    def _grid(self, kind: str) -> Grid:
        grid = Grid(kind)
        self.dialog.__dict__.setdefault("card_grids", []).append(grid)
        return grid

    def _deal(self, inner: QVBoxLayout, kind: str, key: str, card: Card) -> None:
        """The card beside the ones before it, or first of a new grid after a row."""
        last = inner.itemAt(inner.count() - 1).widget() if inner.count() else None
        if not isinstance(last, Grid) or last.kind != kind:
            last = self._grid(kind)
            inner.addWidget(last)
        last.add(card)
        self.dialog.rows[key] = card

    def _picks(self, key: str) -> Grid:
        box, looks = self.dialog.fields[key], self.picks[key]
        grid = self._grid("pick")
        box.setParent(grid)
        box.hide()
        cards = {}
        for i in range(box.count()):
            look = looks.get(box.itemData(i), "")
            icon, note = look if isinstance(look, tuple) else (look, "")
            card = cards[i] = wide_card(box.itemText(i), tt(note) if note else "", icon)
            card.pressed.connect(lambda i=i: box.setCurrentIndex(i))
            grid.add(card)

        def ring(at: int) -> None:
            for i, card in cards.items():
                card.ring(i == at)
        box.currentIndexChanged.connect(ring)
        ring(box.currentIndex())
        return grid

    def _setups(self) -> Grid:
        dialog = self.dialog
        grid = self._grid("setup")
        cards = []
        for name, note, icon, values in self.setups["cards"]:
            card = wide_card(tt(name), tt(note) if note else "", icon)
            card.pressed.connect(lambda v=dict(values): fill(v))
            grid.add(card)
            cards.append((card, dict(values)))
        grid.busy = False

        def fill(values: dict) -> None:
            grid.busy = True
            try:
                for key, value in values.items():
                    if key in dialog.fields:
                        dialog._set(key, value)
            finally:
                grid.busy = False
            ring()

        def ring(*_args) -> None:
            if grid.busy:
                return
            now = dialog.values()
            for card, values in cards:
                card.ring(all(now.get(k) == v for k, v in values.items()))
        for key in {k for _card, values in cards for k in values}:
            signal = changes(dialog.fields.get(key))
            if signal is not None:
                signal.connect(ring)
        dialog.__dict__.setdefault("card_syncs", []).append(ring)
        return grid

    def _pair(self, key: str) -> QWidget:
        """Two numbers on one row, a word between them, their unit after."""
        dialog = self.dialog
        second, word = self.pairs[key]
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        look = f"color: {theme.LABEL}; font-weight: 700; background: transparent;"
        for k in (key, second):
            if isinstance(dialog.fields[k], QComboBox):  # (Petal 12-31, Pond Cast's hours) two short picks: "6 AM to 7 PM"
                dialog.fields[k].setMinimumContentsLength(4)
                dialog.fields[k].setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                dialog.fields[k].setFixedWidth(PAIR_PICK_W)
            line.addWidget(dialog.fields[k])
            dialog.fields[k].setAccessibleName(dialog._name(k))
            if k == key:
                between = QLabel(tr(word))
                between.setStyleSheet(look)
                line.addWidget(between)
            if self.made[k] is not dialog.fields[k]:
                self.made[k].hide()
                self.made[k].setParent(holder)
        unit = _spec(dialog._cls, "units").get(key) or (tuple(dialog.ranges.get(key) or ()) + ("",) * 4)[3]
        if unit:
            after = QLabel(tt(unit))
            after.setStyleSheet(look)
            line.addWidget(after)
        row = settings_parts.SetRow(dialog._name(key), holder)
        dialog.rows[key] = row
        return row

    # Rows on a page of their own, in the same place ------------------------------------------------------------

    def _opener(self, words: str, panel: str, name: str, keys: tuple) -> QPushButton:
        button = QPushButton(tt(words))
        button.setStyleSheet(theme.button_style(14, "6px 14px"))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAutoDefault(False)
        button.setAccessibleName(f"{tt(words)}, {name}")
        button.clicked.connect(self._page(panel, name, keys))
        return button

    def _page(self, panel: str, name: str, keys: tuple):
        spot = len(self.to_make)
        self.to_make.append((panel, name, tuple(k for k in keys if k in self.made)))
        return lambda *_: self.frame.card_pages.open(spot)

    def _follow_count(self, card: Card, key: str, count, many: str, one: str = "") -> None:
        """A second line that counts another setting ("6 Puzzles")."""
        def say(*_args) -> None:
            n = int(count(self.dialog.values().get(key)))
            card.note.say(tt(one) if n == 1 and one else tt(many).replace("{n}", f"{n:,}"))
        signal = changes(self.dialog.fields.get(key))
        if signal is not None:
            signal.connect(say)
        say()

    def _tiles(self, key: str, inner: QVBoxLayout) -> QWidget:
        """The setting's items as tiles, and its Reset button in the bar of the panel they're in."""
        dialog = self.dialog
        tiles = Tiles(dialog.fields[key], self.tiles[key])
        self.made[key].setParent(tiles)
        self.made[key].hide()
        dialog.rows[key] = tiles
        words = self.tiles[key].get("reset")
        if words:
            panels = getattr(dialog, "step_panels", {}).get(self.frame) or []
            held = next((h for h in panels if h.isAncestorOf(inner.parentWidget())), None)
            button = QPushButton(tt(words))
            button.setStyleSheet(theme.button_style(12, "3px 12px"))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoDefault(False)
            button.setFixedHeight(28)
            button.clicked.connect(tiles.reset)
            (held.panel if held is not None else self.frame).title_head.addWidget(button)
        return tiles

    def _word_tiles(self, key: str, inner: QVBoxLayout) -> QWidget:
        """The setting's lines as word tiles (app/word_tiles.py), and Add Pictures in the bar of their panel."""
        from sprigcast.app.word_tiles import WordTiles

        dialog, spec = self.dialog, self.word_tiles[key]
        tiles = WordTiles(dialog.fields[key], spec, dialog.fields.get(spec.get("pictures") or ""))
        for held in (key, spec.get("pictures")):
            if held in self.made:
                self.made[held].setParent(tiles)
                self.made[held].hide()
        dialog.rows[key] = tiles
        if tiles.bar_button is not None:
            panels = getattr(dialog, "step_panels", {}).get(self.frame) or []
            held = next((h for h in panels if h.isAncestorOf(inner.parentWidget())), None)
            (held.panel if held is not None else self.frame).title_head.addWidget(tiles.bar_button)
        return tiles

    def _hides_with(self, opener: QWidget, keys: tuple) -> None:
        """What opens a page goes while every row on it is hidden (`shows_when`)."""
        self.dialog.__dict__.setdefault("card_openers", []).append((opener, keys))

    def _follow_place(self, card: Card, note) -> None:
        """A place's second line, by the settings as they stand: how its viewers play ("By Rewards")."""
        dialog = self.dialog

        def say(*_args) -> None:
            card.note.say(tt(note({**dialog._kept, **dialog.values()})))
        for box in dialog.fields.values():
            if isinstance(box, (QCheckBox, QComboBox)):
                changes(box).connect(say)
        dialog.__dict__.setdefault("card_syncs", []).append(say)
        say()

    def _follow_note(self, card: Card, keys: tuple, blank: str) -> None:
        """A card's second line: what's picked in the first of its rows that has something."""
        boxes = [self.dialog.fields.get(k) for k in keys]

        def say(*_args) -> None:
            for box in boxes:
                if isinstance(box, QComboBox) and box.currentData():
                    words = box.currentText()
                    break
                if hasattr(box, "text") and not isinstance(box, (QComboBox, QCheckBox)) and box.text().strip():
                    words = box.text().strip()
                    break
            else:
                words = blank
            card.note.say(words)
        for box in boxes:
            signal = changes(box)
            if signal is not None:
                signal.connect(say)
        self.dialog.__dict__.setdefault("card_syncs", []).append(say)

    def _even(self) -> None:
        """(Petal) the same 12 px over and under a group of cards: its panel's own edge is part of it at the ends."""
        for inner in self.inners:
            for i in range(inner.count()):
                part = inner.itemAt(i).widget()
                if isinstance(part, (Grid, Tiles)) or type(part).__name__ == "WordTiles":
                    part.layout().setContentsMargins(0, 5 if i == 0 else 12, 0, 5 if i == inner.count() - 1 else 12)

    def finish(self, column: QVBoxLayout) -> None:
        """The pages the step's buttons and cards open, made once its own panels are."""
        self._even()
        if not self.to_make:
            return
        from sprigcast.app.plugin_steps import _next_panel

        pages = Pages(self.dialog, self.frame)
        above = (pages.panels[-1].panel if pages.panels else self.frame).layout()
        foot = above.contentsMargins()
        for panel, name, keys in self.to_make:
            inner = _next_panel(self.dialog, column, self.frame, name)
            for key in keys:
                inner.addWidget(self._row(key))
            pages.add(self.dialog.step_panels[self.frame][-1], panel, name)
        above.setContentsMargins(foot)  # (a page takes the panel's place, it doesn't stand under it)
        self.frame.card_pages = pages
        self.dialog.__dict__.setdefault("card_pages", []).append(pages)


def keep_ones(dialog) -> None:
    """`keep_one`: the last switch still on in a group is locked till another is on."""
    for keys in getattr(dialog._cls, "keep_one", None) or ():
        boxes = [b for b in (dialog.fields.get(k) for k in keys) if isinstance(b, QCheckBox)]

        def lock(*_args, boxes=boxes) -> None:
            on = [b for b in boxes if b.isChecked()]
            for box in boxes:
                box.setEnabled(len(on) > 1 or box not in on)
        for box in boxes:
            box.toggled.connect(lock)
        lock()


def follow_fills(dialog) -> None:
    """`fills`: a pick made by hand sets the settings it names."""
    for key, picks in _spec(dialog._cls, "fills").items():
        signal = changes(dialog.fields.get(key))
        if signal is None:
            continue
        last = {"was": dialog.values().get(key)}

        def fill(*_args, key=key, picks=picks, last=last) -> None:
            now = dialog.values().get(key)
            if now == last["was"]:
                return
            last["was"] = now
            for other, value in dict(picks.get(now) or {}).items():
                if other in dialog.fields:
                    dialog._set(other, value)
        signal.connect(fill)


class Pages:
    """A step's own panels, or one of its pages in their place with a link back."""

    def __init__(self, dialog, frame):
        self.dialog, self.frame = dialog, frame
        self.panels = list(getattr(dialog, "step_panels", {}).get(frame, []))
        self.pages: list[QWidget] = []
        self.shown: int | None = None

    def add(self, held: QWidget, panel: str, name: str) -> None:
        from sprigcast.app.event_list import BACK_ICON

        words = held.panel.title_words
        link = QPushButton(f"{panel} · {name}")
        link.setObjectName("eventBack")
        link.setCursor(Qt.CursorShape.PointingHandCursor)
        link.setAutoDefault(False)
        link.setToolTip(tr("Back to {list}").replace("{list}", panel))
        link.setStyleSheet(f"#eventBack {{ background: transparent; border: none; padding: 3px 0px 0px 0px;"
                           f" text-align: left; color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; }}"
                           f"#eventBack:hover {{ color: {theme.ACCENT}; }}")
        link.setFixedHeight(26)
        link.setIcon(icons.icon("chevron-left", theme.TEXT_BRIGHT, BACK_ICON))
        link.setIconSize(QSize(BACK_ICON, BACK_ICON))
        link.clicked.connect(self.back)
        head = held.panel.title_head
        head.insertWidget(max(0, head.indexOf(words)), link, 1)
        words.hide()
        held.back_link = link
        held.hide()
        self.pages.append(held)

    def open(self, spot: int) -> None:
        self.shown = spot
        self._show()

    def back(self) -> None:
        if self.shown is not None:
            self.shown = None
            self._show()

    def _show(self) -> None:
        away = self.shown is not None
        self.frame.setVisible(not away)
        for held in self.panels:
            held.setVisible(not away)
        for i, held in enumerate(self.pages):
            held.setVisible(i == self.shown)
            held.layout().setContentsMargins(0, 0, 0, 0)  # (alone on its step: no gap over it)
        for name in ("back_up_button", "restore_button", "clear_button"):  # the plugin's data stays with its steps
            button = getattr(self.dialog, name, None)
            if button is not None:
                button.setVisible(not away)
        sync(self.dialog)
        refit(self.dialog)


def close(dialog) -> None:
    """Every step back on its own panels (another step picked, or this one again)."""
    for pages in getattr(dialog, "card_pages", ()):
        pages.back()


def sync(dialog) -> None:
    """After rows are shown or hidden: the cards dealt again, and a panel with nothing left in it hidden."""
    for opener, keys in getattr(dialog, "card_openers", ()):
        rows = [r for r in (dict.get(dialog.rows, k) for k in keys) if r is not None]
        opener.setVisible(not rows or any(not r.isHidden() for r in rows))
    for grid in getattr(dialog, "card_grids", ()):
        grid.deal()
    for say in getattr(dialog, "card_syncs", ()):
        say()
    homes = getattr(dialog, "card_panels", None)
    if not homes:
        return
    for frame, panels in getattr(dialog, "step_panels", {}).items():
        pages = getattr(frame, "card_pages", None)
        if pages is not None and pages.shown is not None:
            continue
        for held in panels:
            keys = next((k for home, k in homes.items() if held.isAncestorOf(home)), None)
            if keys:
                rows = [dialog.rows[k] for k in keys if dict.get(dialog.rows, k) is not None]
                held.setVisible(not rows or any(not r.isHidden() for r in rows))


def refit(dialog) -> None:
    from PySide6.QtCore import QTimer

    from sprigcast.app import plugin_steps

    stack = getattr(dialog, "step_stack", None)
    if stack is not None:
        stack.updateGeometry()
    if hasattr(dialog, "step_page"):
        QTimer.singleShot(0, dialog, lambda: plugin_steps._fit_height(dialog))
