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
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QSpinBox, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

EDGE = 14  # the columns' room left and right, inside the bar and the lines (as All Sounds)
NAME_W = 190  # "Thank You (Gift)" whole
BY_W = 168
ON_W = 52
WHY = {"ai_off": "AI is off: the Chat Bot sends it", "bot_off": "The Chat Bot is off",
       "levels_off": "Levels is off", "no_command": "On adds the !so command"}
WHY_TIPS = {"ai_off": "AI Replies is off or not set up, so the Chat Bot sends this one",
            "bot_off": "Turn the Chat Bot on in Setup", "levels_off": "Turn Levels on in Levels & Leaderboards",
            "no_command": "Turning this on adds the !so command"}
FILTERS = (("all", "All"), ("bot", "Chat Bot"), ("ai", "AI"))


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
    return (f"QFrame#msgBar {{ background: {t.PANE_TITLE}; border: none; border-top: 1px solid {t.PANE_LINE};"
            f" border-bottom: 1px solid {t.PANE_LINE}; }}"
            f"QFrame#msgRow {{ background: transparent; border: none; border-bottom: 1px solid {t.PANE_LINE}; }}"
            f"QLabel#msgHead {{ color: {head}; font-size: 12px; font-weight: 700; background: transparent; }}"
            f"QLabel#msgName {{ color: {t.TEXT_BRIGHT}; font-weight: 800; background: transparent; }}"
            f"QLabel#msgWhy {{ color: {t.LABEL}; font-size: 12px; font-weight: 600; background: transparent; }}"
            f"QLabel#msgTitle {{ color: {t.TEXT_BRIGHT}; font-size: 17px; font-weight: 800; background: transparent; }}"
            f"QLabel#msgHint {{ color: {t.LABEL}; font-weight: 600; background: transparent; }}"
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
    """One message: its name (and why it won't go as picked), its words, Sent By and its switch."""

    def __init__(self, page: "MessagesPage", data: dict[str, Any]):
        super().__init__()
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.segmented import Segmented, same_width

        self.page, self.kind = page, data["kind"]
        self.setObjectName("msgRow")
        row = QHBoxLayout(self)
        row.setContentsMargins(EDGE, 9, EDGE, 9)
        row.setSpacing(16)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.name = QLabel(tt(data["name"]))
        self.name.setObjectName("msgName")
        names.addWidget(self.name)
        self.why = QLabel()
        self.why.setObjectName("msgWhy")
        self.why.setWordWrap(True)
        names.addWidget(self.why)
        holder = QWidget()
        holder.setFixedWidth(NAME_W)
        holder.setStyleSheet("background: transparent;")
        holder.setLayout(names)
        names.setContentsMargins(0, 0, 0, 0)
        row.addWidget(holder)
        self.words = QLineEdit()
        self.words.setObjectName("msgWords")
        self.words.setAccessibleName(tr("Words for {name}", name=tt(data["name"])))
        self.words.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.words.editingFinished.connect(self._reworded)
        row.addWidget(self.words, 1)
        self.by = Segmented([("bot", "Chat Bot"), ("ai", "AI")], data["by"])
        same_width(list(self.by.buttons.values()))
        self.by.setFixedWidth(BY_W)
        self.by.setAccessibleName(tr("Who sends {name}", name=tt(data["name"])))
        self.by.picked.connect(lambda by: self.page.change(self.kind, by=by))
        row.addWidget(self.by, 0, Qt.AlignmentFlag.AlignVCenter)
        self.on = Switch()
        self.on.setAccessibleName(tr("{name} on", name=tt(data["name"])))
        self.on.toggled.connect(lambda on: self.page.change(self.kind, on=on))
        holder_on = QWidget()
        holder_on.setFixedWidth(ON_W)
        holder_on.setStyleSheet("background: transparent;")
        line = QHBoxLayout(holder_on)
        line.setContentsMargins(0, 0, 0, 0)
        line.addStretch(1)
        line.addWidget(self.on)
        row.addWidget(holder_on, 0, Qt.AlignmentFlag.AlignVCenter)
        self.show_row(data)

    def show_row(self, data: dict[str, Any]) -> None:
        self.data = data
        self.words.blockSignals(True)
        self.words.setText(data["words"])
        self.words.blockSignals(False)
        self.words.setToolTip(tr("Some places have their own words. Changing them here uses these words everywhere.")
                              if data["own_words"] else "")
        self.by.blockSignals(True)
        self.by.set_value(data["by"])
        self.by.blockSignals(False)
        self.on.blockSignals(True)
        self.on.setChecked(bool(data["on"]))
        self.on.blockSignals(False)
        why = WHY.get(data["why"], "")
        self.why.setText(tr(why) if why else "")
        self.why.setToolTip(tr(WHY_TIPS[data["why"]]) if why else "")
        self.why.setVisible(bool(why))

    def _reworded(self) -> None:
        text = self.words.text().strip()
        if text != self.data["words"].strip():
            self.page.change(self.kind, words=text)


class MessagesPage(QWidget):
    def __init__(self, run: Callable | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app.segmented import Segmented, same_width

        self.run = _runner(self, run)
        self.setStyleSheet(_style())
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 12)
        top.setSpacing(12)
        title = QLabel(tt("Messages"))
        title.setObjectName("msgTitle")
        top.addWidget(title)
        hint = QLabel(tr("What chat hears, and who says it"))
        hint.setObjectName("msgHint")
        top.addWidget(hint, 1)
        self.filter = Segmented(list(FILTERS), "all")
        same_width(list(self.filter.buttons.values()))
        self.filter.setAccessibleName(tr("Show messages sent by"))
        self.filter.picked.connect(lambda _v: self._filter())
        top.addWidget(self.filter)
        box.addLayout(top)
        box.addWidget(_head_row(("Message", NAME_W), ("Words", 0), ("Sent By", BY_W), ("On", ON_W)))
        # (Hemlock 12-25) the rows scroll under the heads: the page never asks for more height than the screen has
        from PySide6.QtWidgets import QScrollArea

        scroll = QScrollArea()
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
        self.note = QLabel()
        self.note.setObjectName("msgWhy")
        self.note.setWordWrap(True)
        self.note.hide()
        rows.addWidget(self.note)
        rows.addStretch(1)
        scroll.setWidget(inner)
        box.addWidget(scroll, 1)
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
        self._filter()

    def _filter(self) -> None:
        by = self.filter.value()
        for row in self.rows.values():
            row.setVisible(by == "all" or row.data["by"] == by)

    def change(self, kind: str, **what) -> None:
        """One row's switch, sender or words, saved on a worker; the row shows what was kept."""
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
