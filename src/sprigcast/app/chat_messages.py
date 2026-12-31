"""The Chat window's two new pages (0.8 flat, Petal pc-08 "One Chat window", settings-07 item 1):

- MessagesPage: one row per message the Chat Bot or the AI sends (hellos, thank-yous, Level Up, Shoutout), each with
  its words, who sends it (Chat Bot or AI, never both: Fir's rule) and its own switch. chat_bot.messages() and
  set_message() (Fir PR 2213) keep it: the switch and words with the Chat Bot's settings, the sender with the AI's.
- SharedDefaults (Setup): who, places and waits set once, for new commands and the AI's replies (chat_bot.shared() and
  set_shared()). Commands you already have keep their own.

Every save is a file write: it runs on a worker (run(job, back)), never on the window's thread."""

from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout,
                               QWidget)

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

EDGE = 14  # the columns' room left and right, inside the bar and the lines (as All Sounds)
NAME_W = 190  # "Thank You (Gift)" whole
ROW_H = 56
ROW_SNUG = 40
TAB_KEY = "chat_window/sub/messages"
WORDS_MAX = 520
WHY_TIPS = {"ai_off": "AI Replies is off or not set up, so the Chat Bot sends this one",
            "bot_off": "The Chat Bot is off. Turn it on in Setup",
            "levels_off": "Levels is off. Turn it on in Levels & Leaderboards",
            "no_command": "Turning this on adds the !so command"}


def _bot():
    from sprigcast import chat_bot

    return chat_bot


def _runner(owner: QWidget, run: Callable | None) -> Callable:
    if run is not None:
        return run
    from sprigcast.app.rewards_window import _Runner

    return _Runner(owner)


def _style() -> str:
    t = theme
    head = t.LABEL if t.mode_in_use == "light" else t.MUTED
    gray = t.shade(t.MUTED, 0.2) if t.mode_in_use == "light" else t.MUTED  # an Off row reads as resting (Petal)
    return (f"QFrame#msgBar {{ background: {t.PANE_TITLE}; border: none; border-top: 1px solid {t.PANE_LINE};"
            f" border-bottom: 1px solid {t.PANE_LINE}; }}"
            f"QFrame#msgRow {{ background: transparent; border: none; border-bottom: 1px solid {t.PANE_LINE}; }}"
            "QFrame#msgRowLast { background: transparent; border: none; }"
            f"QLabel#msgAi {{ color: {t.MUTED}; font-weight: 600; background: transparent; }}"
            f"QLabel#msgName[gray=\"true\"], QLabel#msgAi[gray=\"true\"] {{ color: {gray}; }}"
            f"QLineEdit#msgWords[gray=\"true\"] {{ color: {gray}; }}"
            f"QLabel#msgHead {{ color: {head}; font-size: 12px; font-weight: 700; background: transparent; }}"
            f"QLabel#msgName {{ color: {t.TEXT_BRIGHT}; font-weight: 800; background: transparent; }}"
            f"QLabel#msgWhy {{ color: {t.LABEL}; font-size: 12px; font-weight: 600; background: transparent; }}"
            # the words read as words; a box only when you point at them or type
            f"QLineEdit#msgWords {{ background: transparent; color: {t.TEXT}; border: 1px solid transparent;"
            " border-radius: 9px; padding: 4px 8px; font-weight: 600; }"
            f"QLineEdit#msgWords:hover {{ border-color: {t.FIELD_EDGE}; }}"
            f"QLineEdit#msgWords:focus {{ background: {t.FIELD}; border-color: {t.ACCENT}; color: {t.TEXT_BRIGHT}; }}")


def _head_row(*columns) -> QFrame:
    bar = QFrame()
    bar.setObjectName("msgBar")
    bar.setFixedHeight(34)
    row = QHBoxLayout(bar)
    row.setContentsMargins(EDGE, 0, EDGE, 0)
    row.setSpacing(16)
    for text, width in columns:
        head = QLabel(tt(text))
        head.setObjectName("msgHead")
        if text == "Words":
            head.setIndent(9)  # over the words, inside their box's edge and padding
        if width:
            head.setFixedWidth(width)
            row.addWidget(head)
        else:
            row.addWidget(head, 1)
    return bar


WORDS_LEAST = 140  # a message's words box gives way to a narrow row down to this


class _ElidedEdit(QLineEdit):
    """(Petal, build 16) words too long for the box end in "…" while it isn't being typed in, whole on hover; the
    box itself, not a half letter at its edge."""

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtGui import QPainter
        from PySide6.QtWidgets import QStyle, QStyleOptionFrame

        text = self.text()
        room = self.contentsRect().adjusted(9, 0, -9, 0)  # the style sheet's padding
        if self.hasFocus() or self.fontMetrics().horizontalAdvance(text) <= room.width():
            super().paintEvent(event)
            return
        painter = QPainter(self)
        option = QStyleOptionFrame()
        self.initStyleOption(option)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_PanelLineEdit, option, painter, self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.setFont(self.font())
        shown = self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, room.width())
        painter.drawText(room, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), shown)
        painter.end()


class MessageRow(QFrame):
    """One message (Petal seven-messages): its name, its words with a pencil (or "Written by your AI"), and one
    Sent By pick, Chat Bot / AI / Off. A row that won't go as picked is gray, and says why in its tooltip (Fir)."""

    def __init__(self, page: "MessagesPage", data: dict[str, Any]):
        super().__init__()
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QPushButton

        from sprigcast.app import icons
        from sprigcast.app.segmented import Segmented, same_width

        self.page, self.kind = page, data["kind"]
        self.setObjectName("msgRow")
        self.setFixedHeight(ROW_H)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        self.name = QLabel(tt(data["name"]))
        self.name.setObjectName("msgName")
        self.name.setFixedWidth(NAME_W)
        row.addWidget(self.name)
        self.words = _ElidedEdit()
        self.words.setObjectName("msgWords")
        self.words.setAccessibleName(tr("Words for {name}", name=tt(data["name"])))
        self.words.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.words.editingFinished.connect(self._reworded)
        self.words.textChanged.connect(lambda _t: self._fit_words())
        pair = QHBoxLayout()  # the pencil sits right after the words (Petal)
        pair.setContentsMargins(0, 0, 0, 0)
        pair.setSpacing(2)
        pair.addWidget(self.words, 1)  # (Petal, build 16) the words take the room, so every pencil lines up
        row.addLayout(pair)
        self.pencil = QPushButton()
        self.pencil.setIcon(icons.icon("pencil", theme.MUTED, 16))
        self.pencil.setFixedSize(QSize(28, 28))
        self.pencil.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pencil.setToolTip(tr("Edit Words"))
        self.pencil.setAccessibleName(tr("Edit words for {name}", name=tt(data["name"])))
        self.pencil.setStyleSheet("QPushButton { background: transparent; border: none; min-height: 26px;"
                                  " max-height: 26px; padding: 0px; margin: 0px; }")
        self.pencil.clicked.connect(self._edit)
        pair.addWidget(self.pencil)
        self.ai_words = QLabel(tr("Written by your AI"))
        self.ai_words.setObjectName("msgAi")
        self.ai_words.setIndent(9)
        pair.addWidget(self.ai_words)
        pair.addStretch(0)  # (only an AI row's short line leaves room here)
        row.setStretchFactor(pair, 1)
        self.by = Segmented([("bot", "Chat Bot"), ("ai", "AI"), ("off", "Off")], data["sent_by"])
        same_width(list(self.by.buttons.values()))
        self.by.setAccessibleName(tr("Who sends {name}", name=tt(data["name"])))
        self.by.picked.connect(self._picked)
        row.addWidget(self.by, 0, Qt.AlignmentFlag.AlignVCenter)
        self.show_row(data)

    def show_row(self, data: dict[str, Any]) -> None:
        self.data = data
        sent_by = data.get("sent_by") or ("off" if not data["on"] else data["by"])
        self.words.blockSignals(True)
        self.words.setText(data["words"])
        self.words.setCursorPosition(0)  # a box narrower than its words shows their start, not their end
        self.words.blockSignals(False)
        self._fit_words()
        self.by.blockSignals(True)
        self.by.set_value(sent_by)
        self.by.blockSignals(False)
        ai_btn = self.by.buttons.get("ai")
        if ai_btn is not None:
            ai_btn.setEnabled(data.get("ai_ok", True))
            ai_btn.setToolTip("" if data.get("ai_ok", True) else tr("Only the Chat Bot sends this one"))
        by_ai = sent_by == "ai"
        self.words.setVisible(not by_ai)
        self.pencil.setVisible(not by_ai)
        self.ai_words.setVisible(by_ai)
        why = WHY_TIPS.get(data.get("why", ""), "")
        gray = sent_by == "off" or bool(why)
        if why:  # (Petal, build 16: Level Up read dimmed with no reason seen) a dimmed row always says why
            log.debug("chat messages: %s dimmed (%s)", data.get("kind"), data.get("why"))
        elif gray:
            log.debug("chat messages: %s dimmed (off)", data.get("kind"))
        self.setProperty("gray", gray)
        for widget in (self.name, self.words, self.ai_words):
            widget.setProperty("gray", gray)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        tip = tr(why) if why else ""
        if data["own_words"] and not by_ai:
            own = tr("Some places have their own words. Changing them here uses these words everywhere.")
            tip = f"{tip}\n{own}" if tip else own
        for widget in (self, self.name, self.words, self.ai_words, self.by):
            widget.setToolTip(tip)
        self._fit_words()

    def _fit_words(self) -> None:
        """The words read as a line of text, the pencil right after them (Petal); never wider than the room."""
        metrics = self.words.fontMetrics()
        # (Petal, build 16) every row's box the same width, so the pencils line up, and narrower when the row has
        # less room (beside Chat's slim rail at 1024 the rows ran 130 px past the page's edge): long words end in "…"
        del metrics
        self.words.setMaximumWidth(WORDS_MAX)
        self.words.setMinimumWidth(WORDS_LEAST)
        words = self.words.text()
        tip = self.toolTip()
        self.words.setToolTip(f"{words}\n\n{tip}" if tip and words else words or tip)

    def _edit(self) -> None:
        self.words.setFocus()
        self.words.selectAll()

    def _picked(self, by: str) -> None:
        if by == "off":
            self.page.change(self.kind, by="off")
        else:
            self.page.change(self.kind, on=True, by=by)

    def _reworded(self) -> None:
        text = self.words.text().strip()
        if text != self.data["words"].strip():
            self.page.change(self.kind, words=text)


class _TableScroll(QScrollArea):
    """Asks for every row (its maximum height), and gives way to a short window: the card ends after Shoutout."""

    def sizeHint(self):  # noqa: N802 (Qt's name)
        hint = super().sizeHint()
        hint.setHeight(self.maximumHeight() if self.maximumHeight() < 16777215 else hint.height())
        return hint

    def minimumSizeHint(self):  # noqa: N802 (Qt's name)
        hint = super().minimumSizeHint()
        hint.setHeight(ROW_SNUG * 3)
        return hint


class MessagesPage(QWidget):
    """Petal's approved table: one card, Message | Words | Sent By; and the Raids & Ads tab (seven-raids)."""

    def __init__(self, run: Callable | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app.moderation_pages import Card, ModPage, words

        self.run = _runner(self, run)
        self.setStyleSheet(_style())
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        frame = ModPage("Messages")  # (Petal) the same head bar and dark well as Home, Filters and Rewards
        box.addWidget(frame)
        card = Card("Message")
        card.title.setFixedWidth(NAME_W)
        self.name_head = card.title
        for text, stretch in (("Words", 1), ("Sent By", 0)):
            head = words(tt(text), 14, 800, theme.TEXT_BRIGHT)
            if text == "Words":
                head.setIndent(9)
                card.bar.addSpacing(8)
                card.bar.addWidget(head, 1)
            else:
                self.by_head = head
                card.bar.addWidget(head)
        # (Hemlock 12-25) the rows scroll under the heads: the page never asks for more height than the screen has
        scroll = _TableScroll()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        rows = QVBoxLayout(inner)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        self.table = QVBoxLayout()
        self.table.setContentsMargins(0, 0, 0, 0)
        self.table.setSpacing(0)
        rows.addLayout(self.table)
        rows.addStretch(1)
        scroll.setWidget(inner)
        bar = scroll.verticalScrollBar()  # room for the scroll bar only while there is one: it never sits on Sent By
        self.table_scroll = scroll

        def room(_lo: int, hi: int) -> None:
            rows.setContentsMargins(0, 0, 14 if hi > 0 else 0, 0)
            card.bar.setContentsMargins(14, 0, 28 + bar.sizeHint().width() if hi > 0 else 14, 0)

        bar.rangeChanged.connect(room)
        card.body.setContentsMargins(14, 0, 14, 0)
        card.body.addWidget(scroll, 1)
        self.card = card
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QStackedWidget

        from sprigcast.app.segmented import Segmented, same_width

        table_part = QWidget()
        table_part.setStyleSheet("background: transparent;")
        part = QVBoxLayout(table_part)
        part.setContentsMargins(0, 0, 0, 0)
        part.setSpacing(0)
        part.addWidget(card)  # the card ends after its last row; the well's room goes below (Petal)
        self.note = QLabel()
        self.note.setObjectName("msgWhy")
        self.note.setWordWrap(True)
        self.note.hide()
        part.addWidget(self.note)
        part.addStretch(1)
        self.stack = QStackedWidget()
        self.stack.addWidget(table_part)
        self.raids = RaidsTab()
        self.stack.addWidget(self.raids)
        frame.well.addWidget(self.stack, 1)
        # (Petal seven-raids) Messages | Raids & Ads in the head bar
        self.tabs = Segmented([("messages", "Messages"), ("raids", "Raids && Ads")],
                              str(QSettings().value(TAB_KEY, "messages")))
        same_width(list(self.tabs.buttons.values()))
        self.tabs.picked.connect(self._tab)
        frame.head.addWidget(self.tabs)
        self._tab(self.tabs.value())
        self.rows: dict[str, MessageRow] = {}
        self.run(lambda: _bot().messages(), self._filled)

    def _tab(self, key: str) -> None:
        from PySide6.QtCore import QSettings

        QSettings().setValue(TAB_KEY, key)
        self.stack.setCurrentIndex(1 if key == "raids" else 0)
        if key == "raids":
            self.raids.show_settings()

    def _filled(self, rows, error) -> None:
        if error is not None:
            log.warning("chat messages: couldn't read them (%s)", error)
            self._say(tr("Couldn't read the messages. Close and open Chat again."), warn=True)
            return
        for data in rows:
            row = self.rows.get(data["kind"])
            if row is None:
                row = self.rows[data["kind"]] = MessageRow(self, data)
                self.table.addWidget(row)
            else:
                row.show_row(data)
        # (Petal, build 16) the Message column as wide as its longest name, so Words gets the room
        def wide(label: QLabel) -> int:  # (a set-width label's size hint is its set width, so measure the words)
            label.ensurePolished()
            return label.fontMetrics().horizontalAdvance(label.text()) + 2 * max(0, label.indent())

        widest = max((wide(row.name) for row in self.rows.values()), default=NAME_W)
        name_w = max(120, min(NAME_W, widest + 6))
        for row in self.rows.values():
            row.name.setFixedWidth(name_w)
        self.name_head.setFixedWidth(name_w)
        last = list(self.rows.values())[-1:]
        if last:  # Sent By's head stands over the picks, as wide as one
            self.by_head.setFixedWidth(last[0].by.sizeHint().width())
        self._fit_rows()
        for row in self.rows.values():
            row.setObjectName("msgRowLast" if row in last else "msgRow")
            row.style().unpolish(row)
            row.style().polish(row)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().showEvent(event)
        from PySide6.QtCore import QTimer

        QTimer.singleShot(0, self._fit_rows)  # once laid out: the scroll bar's room is known

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._fit_rows()

    def _fit_rows(self) -> None:
        """(Petal) the whole table shows at 1280 x 800: roomy rows on a tall window, snug ones on a short one."""
        room = self.height() - 52 - 28 - 44  # the head bar, the well's edges and the card's own bar
        height = max(ROW_SNUG, min(ROW_H, room // max(1, len(self.rows))))
        for row in self.rows.values():
            row.setFixedHeight(height)
        self.table_scroll.setMaximumHeight(max(height, height * len(self.rows)))
        self.table_scroll.updateGeometry()
        bar = self.table_scroll.verticalScrollBar()
        bar.rangeChanged.emit(bar.minimum(), bar.maximum())  # Sent By's head lines up from the first look

    def change(self, kind: str, **what) -> None:
        """One row's sender or words, saved on a worker; the row shows what was kept."""
        def back(data, error) -> None:
            if error is not None:
                log.info("chat messages: %s not changed (%s)", kind, error)
                self._say(str(error) if isinstance(error, ValueError) else tr("Couldn't save that. Try again."),
                          warn=True)
                if kind in self.rows:
                    self.rows[kind].show_row(self.rows[kind].data)
                return
            self._say("")
            self.run(lambda: _bot().messages(), self._filled)  # (one row can change another's why)

        self.run(lambda: _bot().set_message(kind, **what), back)

    def _say(self, words: str, warn: bool = False) -> None:
        self.note.setText(words)
        self.note.setStyleSheet(f"color: {theme.WARN if warn else theme.LABEL}; padding: 10px {EDGE}px;"
                                " font-weight: 600; background: transparent;")
        self.note.setVisible(bool(words))


# Raids & Ads (Petal seven-raids, Fir's Stream Helpers: chat_bot.helpers() / set_helpers()) -------------------------

AD_ROWS = (("ad_soon_text", "A Minute Before"), ("ad_start_text", "When Ads Start"), ("ad_end_text", "When Ads End"))
AD_WORDS_KEY = "chat/ad_words/"  # a notice turned off keeps its words here, so On brings them back


def _helpers() -> dict[str, Any]:
    return _bot().helpers()


def _keep_helpers(**values) -> None:
    try:
        _bot().set_helpers(**values)
    except Exception as error:  # noqa: BLE001 - a settings file that can't be written
        log.info("raids & ads: not saved (%s)", error)


class _WordsEdit(QWidget):
    """Words that read as a line of text, with a pencil right after them (as Messages); saved when you're done."""

    def __init__(self, key: str, name: str):
        super().__init__()
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QPushButton

        from sprigcast.app import icons

        self.key = key
        self.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.edit = QLineEdit()
        self.edit.setObjectName("msgWords")
        self.edit.setMaxLength(300)
        self.edit.setAccessibleName(tr("Words for {name}", name=tt(name)))
        self.edit.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.edit.textChanged.connect(lambda _t: self._fit())
        self.edit.editingFinished.connect(self._done)
        lay.addWidget(self.edit)
        pencil = QPushButton()
        pencil.setIcon(icons.icon("pencil", theme.MUTED, 16))
        pencil.setFixedSize(QSize(28, 28))
        pencil.setCursor(Qt.CursorShape.PointingHandCursor)
        pencil.setToolTip(tr("Edit Words"))
        pencil.setStyleSheet("QPushButton { background: transparent; border: none; min-height: 26px;"
                             " max-height: 26px; padding: 0px; margin: 0px; }")
        pencil.clicked.connect(lambda: (self.edit.setFocus(), self.edit.selectAll()))
        lay.addWidget(pencil)
        lay.addStretch(1)
        self.saved = ""

    def show_words(self, text: str) -> None:
        self.saved = text
        self.edit.blockSignals(True)
        self.edit.setText(text)
        self.edit.blockSignals(False)
        self._fit()

    def _fit(self) -> None:
        metrics = self.edit.fontMetrics()
        self.edit.setFixedWidth(min(metrics.horizontalAdvance(self.edit.text() or " ") + 22, WORDS_MAX))

    def _done(self) -> None:
        text = self.edit.text().strip()
        if text == self.saved:
            return
        self.saved = text
        aside = getattr(self, "aside", None)
        if aside is not None and aside(self.key, text):  # an Ad Notice that's off keeps its words aside only
            return
        _keep_helpers(**{self.key: text or None})  # (Fir) None puts ours back
        if not text:
            self.show_words(_helpers().get(self.key, ""))

    def set_gray(self, gray: bool) -> None:
        self.edit.setProperty("gray", gray)
        self.edit.style().unpolish(self.edit)
        self.edit.style().polish(self.edit)


class RaidsTab(QWidget):
    """Someone Raids You, Ads, You Raid Someone and Ad Notices: Twitch only, everything off at first."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.moderation_pages import CARD_GAP, Card, button, logo, words
        from sprigcast.app.view_points import spin_box

        self.setStyleSheet("background: transparent;")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(CARD_GAP)
        self.switches: dict[str, Any] = {}
        self.numbers: dict[str, QSpinBox] = {}
        self.texts: dict[str, _WordsEdit] = {}
        self.names: dict[str, QLabel] = {}

        def card(title: str) -> Card:
            made = Card(title)
            mark = logo("twitch", 20)
            mark.setToolTip(tr("Twitch only"))
            made.bar.addWidget(mark)
            made.bar.addStretch(1)
            return made

        def switch(key: str, name: str, tip: str = "") -> Any:
            made = Switch()
            made.setAccessibleName(tr(name))
            if tip:
                made.setToolTip(tr(tip))
            made.toggled.connect(lambda on, k=key: self._switched(k, on))
            self.switches[key] = made
            return made

        def number(key: str, name: str, limits: tuple, unit: str, scale: int = 1) -> QWidget:
            spin = spin_box(1, limits, 80)
            spin.setAccessibleName(tr(name))
            spin.editingFinished.connect(lambda k=key, sp=spin, f=scale: _keep_helpers(**{k: sp.value() * f}))
            self.numbers[key] = spin
            spin.scale = scale
            holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            lay = QHBoxLayout(holder)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(8)
            lay.addWidget(spin)
            unit_label = words(tr(unit), 13, 600, theme.MUTED)
            unit_label.setMinimumWidth(50)
            lay.addWidget(unit_label)
            return holder

        def named(made: Card, key: str, name: str, *right: QWidget, last: bool = False) -> None:
            line = made.row(name, *right, last=last)
            self.names[key] = line.findChild(QLabel)

        def worded(made: Card, key: str, text_key: str, name: str, last: bool = False) -> None:
            from sprigcast.app.moderation_pages import ROW_H

            line = QFrame()
            line.setObjectName("modRowLast" if last else "modRow")
            line.setFixedHeight(ROW_H)
            lay = QHBoxLayout(line)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(16)
            label = words(tt(name), 14, 700, theme.TEXT_BRIGHT)
            label.setObjectName("msgName")
            label.setFixedWidth(NAME_W)
            lay.addWidget(label)
            self.names[text_key] = label
            edit = self.texts[text_key] = _WordsEdit(text_key, name)
            lay.addWidget(edit, 1)
            lay.addWidget(self.switches[key])
            made.body.addWidget(line)

        top = QHBoxLayout()
        top.setSpacing(CARD_GAP)
        raided = card("Someone Raids You")
        named(raided, "raid_shoutout", "Shout Them Out",
              switch("raid_shoutout", "Shout Them Out", "Thank the raider in chat and send Twitch's shoutout"))
        named(raided, "raid_shoutout_least", "Smallest Raid",
              number("raid_shoutout_least", "Smallest Raid", (1, 100000, 1), "viewers"))
        named(raided, "raid_shoutout_wait_s", "Wait First",
              number("raid_shoutout_wait_s", "Wait First", (0, 300, 5), "s"), last=True)
        top.addWidget(raided, 1)
        ads = card("Ads")
        named(ads, "raid_snooze", "Snooze Ads on a Raid",
              switch("raid_snooze", "Snooze Ads on a Raid", "When someone raids you, push back an ad that's due soon"))
        named(ads, "raid_snooze_within_s", "If One Is Due Within",
              number("raid_snooze_within_s", "If One Is Due Within", (1, 15, 1), "min", 60))
        named(ads, "next_ad", "Answer !nextad",
              switch("next_ad", "Answer !nextad", "Viewers type !nextad to see when the next ad break is"), last=True)
        top.addWidget(ads, 1)
        box.addLayout(top)
        out = card("You Raid Someone")
        switch("raid_out", "Say Where We Raided", "Say in chat where you raided, with their link")
        worded(out, "raid_out", "raid_out_text", "Say Where We Raided")
        switch("raid_thanks", "Thank My Raiders", "Thank today's raiders when the stream ends; mods can type !raiders")
        worded(out, "raid_thanks", "raid_thanks_text", "Thank My Raiders", last=True)
        box.addWidget(out)
        notices = card("Ad Notices")
        for n, (text_key, name) in enumerate(AD_ROWS):
            switch(text_key, name)
            worded(notices, text_key, text_key, name, last=n == len(AD_ROWS) - 1)
            self.texts[text_key].aside = self._aside
        box.addWidget(notices)
        self.cards = (raided, ads, out, notices)
        self.out_line = QWidget()
        self.out_line.setStyleSheet("background: transparent;")
        line = QHBoxLayout(self.out_line)
        line.setContentsMargins(4, 0, 0, 0)
        line.setSpacing(12)
        line.addWidget(words(tr("Sign in to Twitch to use raid and ad helpers."), 14, 600, theme.TEXT))
        go = button("Sign In", "good", height=32)
        go.clicked.connect(self._sign_in)
        line.addWidget(go)
        line.addStretch(1)
        box.addWidget(self.out_line)
        box.addStretch(1)

    def _sign_in(self) -> None:
        main = self.window().parent()
        if hasattr(main, "_open_settings"):
            main._open_settings("Destinations")
            self.show_settings()

    @staticmethod
    def signed_in() -> bool:
        try:
            from sprigcast import community

            return bool(community._account())
        except Exception:  # noqa: BLE001
            return False

    def show_settings(self) -> None:
        from PySide6.QtCore import QSettings

        signed = self.signed_in()
        for made in self.cards:
            made.setVisible(signed)
        self.out_line.setVisible(not signed)
        h = _helpers()
        on = dict(h)
        for text_key, _name in AD_ROWS:  # a notice is on while its words are said
            kept = str(QSettings().value(AD_WORDS_KEY + text_key, "") or "")
            on[text_key] = bool(h.get("ad_notices") and h.get(text_key))
            self.texts[text_key].show_words(h.get(text_key) or kept or _bot_texts().get(text_key, ""))
        for key in ("raid_out_text", "raid_thanks_text"):
            self.texts[key].show_words(h.get(key, ""))
        for key, made in self.switches.items():
            made.blockSignals(True)
            made.setChecked(bool(on.get(key)))
            made.blockSignals(False)
        for key, spin in self.numbers.items():
            spin.blockSignals(True)
            spin.setValue(int(h.get(key, 0)) // spin.scale)
            spin.blockSignals(False)
        self._sprout_tip()
        self._gray()

    def _sprout_tip(self) -> None:
        """(Petal) a Sprout that already shouts out raiders says so on Shout Them Out (Fir PR 2804)."""
        try:
            from sprigcast import chat_aids

            check = getattr(chat_aids, "sprout_shouts_raiders", None)
            busy = bool(check("twitch")) if check is not None else False
        except Exception:  # noqa: BLE001
            busy = False
        tip = tr("A Sprout already shouts out raiders. It answers the raids it covers; this covers the rest.") \
            if busy else tr("Thank the raider in chat and send Twitch's shoutout")
        self.switches["raid_shoutout"].setToolTip(tip)
        label = self.names.get("raid_shoutout")
        if label is not None:
            label.setToolTip(tip if busy else "")

    def _switched(self, key: str, on: bool) -> None:
        from PySide6.QtCore import QSettings

        if key in dict(AD_ROWS):  # (Petal) every notice saved together: an off one is an empty line, its words aside
            values: dict[str, Any] = {}
            for k, _n in AD_ROWS:
                words_now = self.texts[k].edit.text().strip()
                if self.switches[k].isChecked():
                    QSettings().remove(AD_WORDS_KEY + k)
                    values[k] = words_now or None
                else:
                    QSettings().setValue(AD_WORDS_KEY + k, words_now)
                    values[k] = ""
            values["ad_notices"] = any(self.switches[k].isChecked() for k, _n in AD_ROWS)
            _keep_helpers(**values)
        else:
            _keep_helpers(**{key: bool(on)})
        self._gray()

    def _aside(self, key: str, text: str) -> bool:
        """New words for an Ad Notice that's off: kept aside until it's turned on (True = handled here)."""
        if self.switches[key].isChecked():
            return False
        from PySide6.QtCore import QSettings

        QSettings().setValue(AD_WORDS_KEY + key, text or _bot_texts().get(key, ""))
        return True

    def _gray(self) -> None:
        """(Petal) a number row is gray while its switch is off; so is a notice's name and words."""
        follows = {"raid_shoutout_least": "raid_shoutout", "raid_shoutout_wait_s": "raid_shoutout",
                   "raid_snooze_within_s": "raid_snooze"}
        for key, owner in follows.items():
            off = not self.switches[owner].isChecked()
            self.numbers[key].setEnabled(not off)
            self._gray_label(self.names.get(key), off)
        for text_key, owner in (("raid_out_text", "raid_out"), ("raid_thanks_text", "raid_thanks"),
                                *((k, k) for k, _n in AD_ROWS)):
            off = not self.switches[owner].isChecked()
            self.texts[text_key].set_gray(off)
            self._gray_label(self.names.get(text_key), off)

    @staticmethod
    def _gray_label(label: QLabel | None, gray: bool) -> None:
        if label is None:
            return
        colour = theme.shade(theme.MUTED, 0.2) if theme.mode_in_use == "light" and gray else (
            theme.MUTED if gray else theme.TEXT_BRIGHT)
        label.setStyleSheet(f"color: {colour}; font-size: 14px; font-weight: 700; background: transparent;")


def _bot_texts() -> dict[str, str]:
    from sprigcast import chat_aids

    return dict(chat_aids.TEXTS)


WHO_NAMES = (("everyone", "Everyone"), ("subscribers", "Subscribers"), ("vips", "VIPs"), ("moderators", "Moderators"))


class SharedDefaults(QWidget):
    """Setup: who can use them, where they answer and how long they wait, once for new commands and AI Replies."""

    def __init__(self, run: Callable | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app import shown_places
        from sprigcast.app.audio_page import flat_rows
        from sprigcast.app.chat_bot_window import PlaceChips
        from sprigcast.app.segmented import Segmented

        self.run = _runner(self, run)
        self.setStyleSheet(_style())
        self.setObjectName("sharedDefaults")
        box = QVBoxLayout(self)
        from PySide6.QtWidgets import QFormLayout

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setHorizontalSpacing(18)
        box.addLayout(form)
        now = _bot().shared()
        self.who = Segmented(list(WHO_NAMES), now.get("who", "everyone"))
        self.who.picked.connect(lambda who: self._keep(who=who))
        form.addRow(self._name("Who Can Use Them"), self.who)
        self.places = PlaceChips(shown_places.with_mine(now.get("places")), on_change=lambda: self._keep(
            places=self.places.places()))
        form.addRow(self._name("Where They Answer"), self._left(self.places))
        self.wait = self._seconds(now.get("cooldown_s", 30), "cooldown_s")
        form.addRow(self._name("Wait Between Uses"), self._with_unit(self.wait))
        self.viewer_wait = self._seconds(now.get("viewer_cooldown_s", 5), "viewer_cooldown_s")
        form.addRow(self._name("Each Viewer Waits"), self._with_unit(self.viewer_wait))
        said = QLabel(tr("New commands start with these, and AI Replies uses them too. Commands you already have "
                         "keep their own."))
        said.setObjectName("msgWhy")
        said.setWordWrap(True)
        said.setProperty("noLine", True)
        box.addWidget(said)
        flat_rows(self, tt("For New Commands and AI Replies"), top_line=True)

    @staticmethod
    def _name(text: str) -> QLabel:
        label = QLabel(tt(text))
        label.setObjectName("msgName")
        label.setStyleSheet("font-weight: 600;")
        return label

    def _seconds(self, value: int, key: str) -> QSpinBox:
        box = QSpinBox()
        box.setRange(0, 3600)
        box.setValue(int(value or 0))
        box.setKeyboardTracking(False)
        box.setFixedWidth(76)
        box.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        box.valueChanged.connect(lambda v, k=key: self._keep(**{k: int(v)}))
        return box

    @staticmethod
    def _left(widget: QWidget) -> QWidget:
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(widget)
        line.addStretch(1)
        return holder

    @staticmethod
    def _with_unit(box: QSpinBox) -> QWidget:
        from sprigcast.app.audio_page import with_unit

        return with_unit(box, "s")

    def _keep(self, **values) -> None:
        self.run(lambda: _bot().set_shared(**values),
                 lambda _kept, error: log.info("chat setup: not kept (%s)", error) if error is not None else None)
