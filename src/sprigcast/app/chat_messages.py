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
WORDS_MAX = 520
WHY_TIPS = {"ai_off": "AI Replies is off or not set up, so the Chat Bot sends this one",
            "bot_off": "Turn the Chat Bot on in Setup", "levels_off": "Turn Levels on in Levels & Leaderboards",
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
        self.words = QLineEdit()
        self.words.setObjectName("msgWords")
        self.words.setAccessibleName(tr("Words for {name}", name=tt(data["name"])))
        self.words.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.words.editingFinished.connect(self._reworded)
        self.words.textChanged.connect(lambda _t: self._fit_words())
        pair = QHBoxLayout()  # the pencil sits right after the words (Petal)
        pair.setContentsMargins(0, 0, 0, 0)
        pair.setSpacing(2)
        pair.addWidget(self.words)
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
        row.addWidget(self.ai_words)
        row.addStretch(1)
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
        self.setProperty("gray", gray)
        for widget in (self.name, self.words, self.ai_words):
            widget.setProperty("gray", gray)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        tip = tr(why) if why else ""
        if data["own_words"] and not by_ai:
            own = tr("Some places have their own words. Changing them here uses these words everywhere.")
            tip = f"{tip}\n{own}" if tip else own
        for widget in (self, self.name, self.words, self.ai_words):
            widget.setToolTip(tip)

    def _fit_words(self) -> None:
        """The words read as a line of text, the pencil right after them (Petal); never wider than the room."""
        metrics = self.words.fontMetrics()
        self.words.setFixedWidth(min(metrics.horizontalAdvance(self.words.text() or " ") + 22, WORDS_MAX))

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
    """Petal's approved table: one card, Message | Words | Sent By. (Raids & Ads waits for the user's OK.)"""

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
        frame.well.addWidget(card)  # the card ends after its last row; the well's room goes below (Petal)
        self.note = QLabel()
        self.note.setObjectName("msgWhy")
        self.note.setWordWrap(True)
        self.note.hide()
        frame.well.addWidget(self.note)
        frame.well.addStretch(1)
        self.rows: dict[str, MessageRow] = {}
        self.run(lambda: _bot().messages(), self._filled)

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


WHO_NAMES = (("everyone", "Everyone"), ("subscribers", "Subscribers"), ("vips", "VIPs"), ("moderators", "Moderators"))


class SharedDefaults(QWidget):
    """Setup: who can use them, where they answer and how long they wait, once for new commands and AI Replies."""

    def __init__(self, run: Callable | None = None, parent: QWidget | None = None):
        super().__init__(parent)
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
        self.places = PlaceChips(now.get("places") or ["twitch"], on_change=lambda: self._keep(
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
