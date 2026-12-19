"""Tools → AI (0.7 groundwork, user 2026-12-19 "AI is 0.7, lay the groundwork now"): its own section, not inside the
Chat Bot, on Fir's sprigcast/chat_ai.py.

Three tabs:
- AI Replies: the free runner on this computer (address, model, Test) beside how the bot answers (persona, names,
  who, places, waits). The setup steps from docs/help/ai.md sit on top until a Test worked.
- Chat Summary: sum up the last 10, 30 or 60 minutes of chat, just for you, and the !recap switch for viewers.
- Memory: one locked file only the AI reads and writes (user 2026-12-19): how much it holds, Back Up… and Clear
  Memory, and Learn From Chat. Single notes are never shown or edited here.

On a computer that can't run a model (chat_ai.can_run() on a worker, once), every tab is greyed and says why.
Every model call runs on a worker (_Runner), so the window never waits for the runner.
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.card import FIELD_STYLE, CardDialog, combo, section
from sprigcast.app.chat_bot_window import (
    NOTE_CSS,
    QUIET,
    WHO,
    PlaceChips,
    _column,
    _line,
    _pill,
    _remove_pill,
)
from sprigcast.app.leaf_pops import _number, field_label
from sprigcast.app.media_dialog import Choice
from sprigcast.app.rewards_window import _Runner, _switch_row
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PAGES = (("replies", "AI Replies"), ("summary", "Chat Summary"), ("memory", "Memory"))
SUMMARY_MINUTES = ((10, "10 min"), (30, "30 min"), (60, "60 min"))
SETUP_STEPS = (
    "Install Ollama (free) from ollama.com and leave it open.",
    "Download a small model: in a terminal type  ollama pull llama3.2:1b",
    "Pick the model here and press Test.",
)
WIDTH = 940


def _ai():
    from sprigcast import chat_ai

    return chat_ai


def _names() -> tuple[str, str]:
    """The bot's name and your channel, for the persona's {bot} and {channel} (Twitch first)."""
    try:
        from sprigcast import chat_bot

        bot = chat_bot.bot_account("twitch") or "the bot"
    except Exception:  # noqa: BLE001
        bot = "the bot"
    try:
        from sprigcast.output import twitch_auth

        channel = str(twitch_auth.connected_account() or "") or "this"
    except Exception:  # noqa: BLE001
        channel = "this"
    return bot, channel


def _words_label(text: str = "", css: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(css or (NOTE_CSS + f"color: {theme.TEXT};"))
    return label


class AIWindow(CardDialog):
    """Tools → AI."""

    def __init__(self, parent: QWidget | None = None, run: Callable | None = None, page: str = "replies"):
        super().__init__("AI", parent, width=WIDTH)
        self.add_close("pack:chat", theme.ACCENT)
        self.run = run or _Runner(self)
        self.data: dict[str, Any] = _ai().load()
        self.spec: dict[str, Any] | None = None
        self._filling = False

        self.tabs = Choice(PAGES, page, pill=True, stretch=False)
        self.body.insertWidget(1, self.tabs, 0, Qt.AlignmentFlag.AlignLeft)
        self.spec_note = _words_label(tr("Checking whether this computer can run a model…"))
        self.body.insertWidget(2, self.spec_note)
        self.pages = QStackedWidget()
        self.pages.setStyleSheet("QStackedWidget { background: transparent; }")
        for maker in (self._replies_page, self._summary_page, self._memory_page):
            self.pages.addWidget(maker())
        self.body.addWidget(self.pages, 1)
        self.tabs.group.idClicked.connect(self.show_page)

        self.note = _words_label()
        self.note.hide()
        self.done_button = self.add_buttons("Done", cancel=None, close=True)
        self.done_button.setAutoDefault(False)
        if getattr(self, "_cross", None) is not None:
            self._cross.hide()
        self.button_row.insertWidget(0, self.note, 1)
        own = QLabel("🔒  " + tr("Runs on your PC. No account, no key, no cost."))
        own.setStyleSheet(NOTE_CSS + f"color: {theme.LABEL};")
        own.setToolTip(tr("The model runs on this computer or one at home. Chat goes nowhere else."))
        self.button_row.insertWidget(0, own)

        self._keep_later = QTimer(self)
        self._keep_later.setSingleShot(True)
        self._keep_later.setInterval(500)
        self._keep_later.timeout.connect(self._keep)

        self.fill()
        self.show_page(next((i for i, (key, _w) in enumerate(PAGES) if key == page), 0))
        self.run(lambda: _ai().can_run(), self._spec_known)

    # Pages --------------------------------------------------------------------------------------------------

    def _replies_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        frame, box = section(tt("Your AI Runner"), 10)
        self.steps = QWidget()
        self.steps.setStyleSheet("background: transparent;")
        steps = QVBoxLayout(self.steps)
        steps.setContentsMargins(0, 0, 0, 0)
        steps.setSpacing(4)
        for n, words in enumerate(SETUP_STEPS, 1):
            steps.addWidget(_words_label(f"{n}.  " + tr(words)))
        guide = _pill("Read the Setup Guide", theme.INFO_COLORS, "How to set up free AI, and what it costs your "
                      "stream", small=True)
        guide.clicked.connect(self._open_guide)
        steps.addWidget(guide, 0, Qt.AlignmentFlag.AlignLeft)
        box.addWidget(self.steps)
        self.url = _line(_ai().DEFAULT_URL)
        self.url.setToolTip(tr("Ollama on this computer is http://127.0.0.1:11434, LM Studio http://127.0.0.1:1234. "
                               "Another computer at home works too."))
        self.url.editingFinished.connect(self._changed)
        box.addLayout(_column("Address", self.url, fill=True))
        self.model = combo(12)
        self.model.setEditable(True)
        self.model.lineEdit().setPlaceholderText(_ai().DEFAULT_MODEL)
        self.model.currentTextChanged.connect(self._changed)
        self.find_models = _pill("Find Models", theme.APPLY_COLORS, "Ask the runner which models it has",
                                 small=True)
        self.find_models.clicked.connect(self._find_models)
        box.addLayout(_column("Model", self.model, self.find_models, fill=True))
        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self.test_button = _pill("Test", theme.TEST_COLORS, "The bot asks the model to say hi. Nothing goes to chat.")
        self.test_button.clicked.connect(self._test)
        test_row.addWidget(self.test_button, 0, Qt.AlignmentFlag.AlignTop)
        self.test_words = _words_label()
        test_row.addWidget(self.test_words, 1)
        box.addLayout(test_row)
        self.spec_notes = _words_label(css=QUIET)
        self.spec_notes.hide()
        box.addWidget(self.spec_notes)
        box.addStretch(1)
        row.addWidget(frame, 1)

        frame, box = section(tt("How It Answers"), 10)
        self.ai_on = _switch_row(box, "AI Replies", "Answers lines that talk to your bot, like "
                                 "\"@yourbot what game is this?\"")
        self.ai_on.toggled.connect(self._changed)
        self.persona = QPlainTextEdit()
        self.persona.setStyleSheet(FIELD_STYLE)
        self.persona.setFixedHeight(76)
        self.persona.setToolTip(tr("{bot} is the bot's name, {channel} yours. Keep it short and ask for one "
                                   "sentence."))
        self.persona.textChanged.connect(self._changed)
        box.addLayout(_column("Persona", self.persona, fill=True))
        self.names = _line("sprout, sproutbot")
        self.names.setToolTip(tr("Other names it answers to, split by commas (up to 5). Your bot account's name "
                                 "always counts."))
        self.names.editingFinished.connect(self._changed)
        box.addLayout(_column("Also Answers To", self.names, fill=True))
        line = QHBoxLayout()
        line.setSpacing(12)
        self.who = combo(8)
        for value, words in WHO:
            self.who.addItem(tr(words), value)
        self.who.currentIndexChanged.connect(self._changed)
        line.addLayout(_column("Who", self.who, fill=True), 1)
        self.places = PlaceChips(on_change=self._changed)
        line.addLayout(_column("Places", self.places), 1)
        box.addLayout(line)
        waits = QHBoxLayout()
        waits.setSpacing(12)
        self.cooldown = _number(_ai().COOLDOWN_S, 5, 3600)
        self.cooldown.setToolTip(tr("Seconds before the same viewer gets another AI reply"))
        self.cooldown.valueChanged.connect(self._changed)
        waits.addLayout(_column("Each Viewer Waits", self.cooldown, unit="sec"))
        self.timeout = _number(12, *_ai().TIMEOUT_S)
        self.timeout.setToolTip(tr("A reply slower than this is dropped quietly"))
        self.timeout.valueChanged.connect(self._changed)
        waits.addLayout(_column("Time Limit", self.timeout, unit="sec"))
        self.max_words = _number(30, *_ai().MAX_WORDS)
        self.max_words.setToolTip(tr("The longest reply, in words"))
        self.max_words.valueChanged.connect(self._changed)
        waits.addLayout(_column("Longest Reply", self.max_words, unit="words"))
        box.addLayout(waits)
        box.addStretch(1)
        row.addWidget(frame, 1)
        return page

    def _summary_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        frame, box = section(tt("Chat Summary"), 10)
        box.addWidget(_words_label(tr("What chat talked about, questions still waiting and the mood, in a few "
                                      "short points. Only you see it.")))
        pick = QHBoxLayout()
        pick.setSpacing(10)
        self.minutes = Choice(SUMMARY_MINUTES, 30, pill=True, stretch=False)
        pick.addWidget(self.minutes)
        self.sum_up = _pill("Sum Up Chat", theme.APPLY_COLORS)
        self.sum_up.clicked.connect(self._sum_up)
        pick.addWidget(self.sum_up)
        pick.addStretch(1)
        box.addLayout(pick)
        self.summary = _words_label()
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.summary.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }" + theme.SCROLL_BARS)
        scroll.setWidget(self.summary)
        box.addWidget(scroll, 1)
        self.summary_count = QLabel()
        self.summary_count.setStyleSheet(QUIET)
        box.addWidget(self.summary_count)
        row.addWidget(frame, 3)

        frame, box = section(tt("!recap for Viewers"), 10)
        self.recap_on = _switch_row(box, "!recap", "Viewers who just came in type !recap and the bot says what's "
                                    "going on in one or two sentences")
        self.recap_on.toggled.connect(self._changed)
        self.recap_who = combo(8)
        for value, words in WHO:
            self.recap_who.addItem(tr(words), value)
        self.recap_who.currentIndexChanged.connect(self._changed)
        box.addLayout(_column("Who", self.recap_who, fill=True))
        self.recap_wait = _number(_ai().RECAP_COOLDOWN_S, 30, 3600)
        self.recap_wait.setToolTip(tr("Seconds before anyone can use !recap again"))
        self.recap_wait.valueChanged.connect(self._changed)
        box.addLayout(_column("Everyone Waits", self.recap_wait, unit="sec"))
        box.addWidget(_words_label(tr("A Chat Bot command of your own named !recap wins over this one."), QUIET))
        box.addStretch(1)
        row.addWidget(frame, 2)
        return page

    def _memory_page(self) -> QWidget:
        """(user 2026-12-19 "let the bot memory be locked to that... only can clear the memory or back it up") the
        notes live in one compact file only the AI reads and writes: here you see how much it holds, back it up or
        clear it, never edit single notes."""
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        frame, box = section(tt("Chat Memory"), 12)
        self.learn = _switch_row(box, "Learn From Chat", "Every 150 lines or so the model keeps a few short notes "
                                 "worth remembering. Off: no new notes, the ones it has are still used.")
        self.learn.toggled.connect(self._changed)
        tile = QFrame()
        tile.setObjectName("memoryFile")
        tile.setStyleSheet(f"#memoryFile {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                           " border-radius: 14px; }")
        line = QHBoxLayout(tile)
        line.setContentsMargins(14, 12, 14, 12)
        line.setSpacing(12)
        lock = QLabel("🔒")
        lock.setStyleSheet("background: transparent; font-size: 22px;")
        line.addWidget(lock, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(2)
        title = QLabel(tt("Memory File"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;")
        words.addWidget(title)
        self.memory_size = QLabel()
        self.memory_size.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT};")
        words.addWidget(self.memory_size)
        locked = _words_label(tr("Locked: only the AI reads and writes it. You can back it up or clear it."), QUIET)
        words.addWidget(locked)
        line.addLayout(words, 1)
        box.addWidget(tile)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.back_up = _pill("Back Up…", theme.APPLY_COLORS, "Save a copy of the memory file somewhere you choose")
        self.back_up.clicked.connect(self._back_up)
        buttons.addWidget(self.back_up)
        buttons.addStretch(1)
        self.clear_memory = _remove_pill("Clear Memory")
        self.clear_memory.clicked.connect(self._clear_memory)
        buttons.addWidget(self.clear_memory)
        box.addLayout(buttons)
        box.addWidget(_words_label(tr("Never keeps things that look private, like e-mail addresses, phone numbers or "
                                      "where someone lives. The file stays on this computer."), QUIET))
        box.addStretch(1)
        outer.addWidget(frame)
        return page

    def show_page(self, index: int) -> None:
        self.tabs.group.button(index).setChecked(True)
        self.pages.setCurrentIndex(index)
        if PAGES[index][0] == "memory":
            self.fill_memory()

    # Filling and keeping ------------------------------------------------------------------------------------

    def fill(self) -> None:
        self._filling = True
        try:
            d = self.data
            self.url.setText(d["url"])
            if self.model.findText(d["model"]) < 0:
                self.model.addItem(d["model"])
            self.model.setCurrentText(d["model"])
            self.ai_on.setChecked(d["enabled"])
            self.persona.setPlainText(d["persona"])
            self.names.setText(", ".join(d["names"]))
            self.who.setCurrentIndex(max(0, self.who.findData(d["who"])))
            self.places.set_places(d["places"])
            self.cooldown.setValue(d["cooldown_s"])
            self.timeout.setValue(d["timeout_s"])
            self.max_words.setValue(d["max_words"])
            self.learn.setChecked(d["learn"])
            recap = d["recap"]
            self.recap_on.setChecked(recap["enabled"])
            self.recap_who.setCurrentIndex(max(0, self.recap_who.findData(recap["who"])))
            self.recap_wait.setValue(recap["cooldown_s"])
        finally:
            self._filling = False

    def setting(self) -> dict[str, Any]:
        """The window's settings, as chat_ai keeps them."""
        return {**self.data, "enabled": self.ai_on.isChecked(), "url": self.url.text().strip(),
                "model": self.model.currentText().strip(), "persona": self.persona.toPlainText().strip(),
                "names": [n.strip() for n in self.names.text().split(",") if n.strip()],
                "who": self.who.currentData(), "places": self.places.places(),
                "cooldown_s": self.cooldown.value(), "timeout_s": self.timeout.value(),
                "max_words": self.max_words.value(), "learn": self.learn.isChecked(),
                "recap": {"enabled": self.recap_on.isChecked(), "who": self.recap_who.currentData(),
                          "cooldown_s": self.recap_wait.value()}}

    def _changed(self, *_args) -> None:
        if not self._filling:
            self._keep_later.start()

    def _keep(self) -> bool:
        self._keep_later.stop()
        try:
            self.data = _ai().save(self.setting())
        except ValueError as exc:
            self._say(str(exc), theme.WARN)
            self._filling = True
            try:
                self.ai_on.setChecked(False)  # refused: shown off, as it is
            finally:
                self._filling = False
            return False
        self._say(tr("Saved."))
        return True

    def _say(self, words: str, colour: str | None = None) -> None:
        self.note.setStyleSheet(NOTE_CSS + f"color: {colour or theme.TEXT};")
        self.note.setText(words)
        self.note.setVisible(bool(words))

    def done(self, result: int) -> None:  # Done / × / Esc keep anything still waiting
        if self._keep_later.isActive():
            self._keep()
        super().done(result)

    # Can this computer run it ---------------------------------------------------------------------------------

    def _spec_known(self, spec, error) -> None:
        if error is not None or not isinstance(spec, dict):
            log.info("ai window: couldn't look at this computer (%s)", error)
            self.spec_note.hide()
            return
        self.spec = spec
        if spec.get("ok") is False:
            self.spec_note.setText("⚠  " + str(spec.get("why") or tr("This computer can't run a model next to "
                                                                       "your stream.")))
            self.spec_note.setStyleSheet(NOTE_CSS + f"color: {theme.WARN};")
            self.spec_note.show()
            self.pages.setEnabled(False)
            return
        self.pages.setEnabled(True)
        self.spec_note.hide()
        notes = [str(n) for n in spec.get("notes") or [] if str(n).strip()]
        self.spec_notes.setText("\n".join(notes))
        self.spec_notes.setVisible(bool(notes))

    # Runner, model and Test ---------------------------------------------------------------------------------

    def _open_guide(self) -> None:
        from sprigcast.app.help_window import open_help

        window = self.parent()
        if window is not None:
            open_help(window, "ai")

    def _find_models(self) -> None:
        url = self.url.text().strip() or _ai().DEFAULT_URL
        self.find_models.setEnabled(False)
        self._say(tr("Asking the runner…"))

        def back(found, error) -> None:
            self.find_models.setEnabled(True)
            if error is not None:
                self._say(str(error), theme.WARN)
                return
            if not found:
                self._say(tr("The runner has no models yet. Download one first (step 2)."), theme.WARN)
                return
            picked = self.model.currentText()
            self._filling = True
            try:
                self.model.clear()
                self.model.addItems(found)
                self.model.setCurrentText(picked if picked in found else found[0])
            finally:
                self._filling = False
            self._changed()
            self._say(tr("Found {count} models.", count=len(found)))

        self.run(lambda: _ai().models(url), back)

    def _test(self) -> None:
        setting = _ai().clean(self.setting(), _ai().PLACES, _ai().WHO)
        bot, channel = _names()
        self.test_button.setEnabled(False)
        self.test_words.setStyleSheet(NOTE_CSS + f"color: {theme.LABEL};")
        self.test_words.setText(tr("Asking the model…"))

        def back(found, error) -> None:
            self.test_button.setEnabled(True)
            found = found if isinstance(found, dict) else {"ok": False, "why": str(error or "")}
            if found.get("ok"):
                self.test_words.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT};")
                self.test_words.setText(tr("“{reply}”  ({seconds} s)", reply=found["reply"],
                                           seconds=f"{found.get('ms', 0) / 1000:.1f}"))
                self.steps.hide()  # it works: the steps are done
            else:
                self.test_words.setStyleSheet(NOTE_CSS + f"color: {theme.WARN};")
                self.test_words.setText(str(found.get("why") or tr("The model didn't answer.")))

        self.run(lambda: _ai().test(setting, bot, channel), back)

    # Chat Summary -------------------------------------------------------------------------------------------

    def _sum_up(self) -> None:
        minutes = self.minutes.value()
        bot, channel = _names()
        self.sum_up.setEnabled(False)
        self.summary.setStyleSheet(NOTE_CSS + f"color: {theme.LABEL};")
        self.summary.setText(tr("Reading the last {minutes} minutes of chat…", minutes=minutes))
        self.summary_count.clear()

        def back(found, error) -> None:
            self.sum_up.setEnabled(True)
            found = found if isinstance(found, dict) else {"ok": False, "why": str(error or "")}
            if found.get("ok"):
                self.summary.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT};")
                self.summary.setText(found["summary"].replace("- ", "•  "))
            else:
                self.summary.setStyleSheet(NOTE_CSS + f"color: {theme.WARN};")
                self.summary.setText(str(found.get("why") or tr("The model didn't answer.")))
            if found.get("lines"):
                self.summary_count.setText(tr("From {count} chat lines", count=found["lines"]))

        self.run(lambda: _ai().summarize(minutes, bot, channel), back)

    # Memory -------------------------------------------------------------------------------------------------

    def fill_memory(self) -> None:
        found = _memory_stats()
        size = found["bytes"]
        shown = f"{size / 2**20:.1f} MB" if size >= 2**20 else f"{max(1, round(size / 1024)) if size else 0} KB"
        self.memory_size.setText(tr("{count} notes · {size}", count=found["count"], size=shown)
                                 if found["count"] else tr("Empty. Notes come as chat talks."))
        self.back_up.setEnabled(bool(found["count"]))
        self.clear_memory.setEnabled(bool(found["count"]))

    def _back_up(self) -> None:
        from datetime import date

        from PySide6.QtWidgets import QFileDialog

        from sprigcast.app.file_pick import quiet_file_pickers

        quiet_file_pickers()
        name = f"SprigCast Chat Memory {date.today().isoformat()}.jsonl"
        path, _kind = QFileDialog.getSaveFileName(self, tt("Back Up Chat Memory"), name,
                                                  tr("Chat memory (*.jsonl)"))
        if not path:
            return
        try:
            _back_up_memory(path)
        except OSError as exc:
            self._say(tr("Couldn't save the copy: {why}", why=exc.strerror or str(exc)), theme.WARN)
            return
        self._say(tr("Backed up."))

    def _clear_memory(self) -> None:
        from sprigcast.app.message import confirm

        count = _memory_stats()["count"]
        if not confirm(self, tr("Clear Memory"), tr("Forget all {count} notes? The AI starts learning your chat "
                                                     "again from nothing. Back it up first to keep a copy.",
                                                     count=count), tr("Clear"), tr("Keep")):
            return
        gone = _ai().forget()
        self.fill_memory()
        self._say(tr("Cleared {count} notes.", count=gone))


def _memory_stats() -> dict[str, Any]:
    """{"count", "bytes"} of the memory file: chat_ai.memory_stats() once Fir's storage lands, else counted here."""
    ai = _ai()
    if hasattr(ai, "memory_stats"):
        return dict(ai.memory_stats())
    try:
        size = ai._memory_path().stat().st_size
    except (OSError, AttributeError):  # no file yet (or no data folder)
        size = 0
    return {"count": len(ai.memory()), "bytes": size}


def _back_up_memory(path: str) -> None:
    """A plain copy of the memory, one note a line (chat_ai.backup() once Fir's storage lands)."""
    ai = _ai()
    if hasattr(ai, "backup"):
        ai.backup(path)
        return
    import json

    with open(path, "w", encoding="utf-8") as out:
        for note in reversed(ai.memory()):
            out.write(json.dumps(note, ensure_ascii=False) + "\n")


def open_ai(window, page: str = "replies") -> AIWindow:
    from sprigcast.app.modal import modal

    card = AIWindow(window, page=page)
    modal(card)
    return card
