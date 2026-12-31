"""Tools → AI (0.7 groundwork, user 2026-12-19 "AI is 0.7, lay the groundwork now"): its own section, not inside the
Chat Bot, on Fir's sprigcast/chat_ai.py.

Five tabs:
- AI Replies: the free runner on this computer (address, model, Test) beside how the bot answers (persona, names,
  who, places, waits). The setup steps sit on top until a Test worked; they tick off by themselves, and Download has
  Ollama fetch the model, so nobody needs a terminal.
- Chat Bot: which of the Chat Bot's messages the AI sends instead (one sender each, never both).
- Join In (user 2026-12-22): the bot now and then answers a viewer or asks chat a question by itself.
- Chat Summary: sum up the last 10, 30 or 60 minutes of chat, just for you, and the !recap switch for viewers.
- Memory: one locked file only the AI reads and writes (user 2026-12-19): how much it holds, Back Up… and Clear
  Memory, and Learn From Chat. Single notes are never shown or edited here.

(user 2026-12-20 "if they already have an account for the known AI ... have the option to add there settings") Your
AI picks Free on This PC or My Own Account: a service from chat_ai.PROVIDERS (OpenAI, Anthropic, Gemini, Groq,
OpenRouter, Mistral), the person's own key (kept in the system's password store by chat_ai.set_key, never shown
again) and a model. On a computer that can't run a model (chat_ai.can_run() on a worker, once), only the free part
is grayed and says why; My Own Account still works. SlothBloom AI is the paid one (slothbloom_ai.py): sign in with
Discord, then it shows what's left this month.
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
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, theme
from sprigcast.app.card import CardDialog, combo, section, section_title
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
from sprigcast.app.leaf_pops import _number
from sprigcast.app.media_dialog import Choice
from sprigcast.app.rewards_window import TEXT_BOX, _Runner, _switch_row
from sprigcast.core import lang
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PAGES = (("replies", "AI Replies"), ("bot", "Chat Bot"), ("join", "Join In"), ("summary", "Chat Summary"), ("memory", "Memory"))
SUMMARY_MINUTES = ((10, "10 min"), (30, "30 min"), (60, "60 min"))
OLLAMA_PAGE = "https://ollama.com/download"
LOOK_EVERY_MS = 4000  # while the steps are showing: is Ollama open yet, and has it a model
WIDTH = 940
# Take Over From the Chat Bot: (chat_ai.VOICE kind, "thanks" for all its THANKS, words, tip, an example of the message, who's in it)
VOICE_ROWS = (
    ("first", "First-Time Hellos", "Someone's very first line in your chat", "Welcome to the stream, Fern! 🌱", ("Fern",)),
    ("back", "Welcome Backs", "A regular's first line of a stream", "Welcome back Fern, 5 streams in a row! 🔥", ("Fern",)),
    ("thanks", "Thank-Yous", "Follows, subs, gifts, raids and cheers", "Thanks for the follow, Mossy! 💚", ("Mossy",)),
    ("levels", "Level-Ups", "New levels and titles", "🎉 Fern reached level 10!", ("Fern",)),
    ("shoutouts", "Shoutouts", "!so and any command that gives a shoutout", "Go check out Rowan! They were last playing "
     "Celeste 💚", ("Rowan",)),
)
USES = (("local", "Free"), ("own", "My Own Account"), ("member", "SlothBloom AI"))

METERS = (("replies", "Replies"), ("summaries", "Summaries"), ("notes", "Memory Notes"))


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
        self.member_state: dict[str, Any] | None = None

        self.tabs = Choice(PAGES, page, pill=True, stretch=False)
        self.body.insertWidget(1, self.tabs, 0, Qt.AlignmentFlag.AlignLeft)
        self.spec_note = _words_label(tr("Checking whether this computer can run a model…"))
        self.body.insertWidget(2, self.spec_note)
        self.pages = QStackedWidget()
        self.pages.setStyleSheet("QStackedWidget { background: transparent; }")
        self.body.addWidget(self.pages, 1)  # before its pages: put in after, all five were styled once more
        for maker in (self._replies_page, self._bot_page, self._join_page, self._summary_page, self._memory_page):
            self.pages.addWidget(maker())
        self.tabs.group.idClicked.connect(self.show_page)

        self.note = _words_label()
        self.note.hide()
        self.done_button = self.add_buttons("Done", cancel=None, close=True)
        self.done_button.setAutoDefault(False)
        if getattr(self, "_cross", None) is not None:
            self._cross.hide()
        self.button_row.insertWidget(0, self.note, 10)
        self.where_note = QLabel()
        self.where_note.setStyleSheet(NOTE_CSS + f"color: {theme.LABEL};")
        self.button_row.insertWidget(0, self.where_note)
        self.where_icon = QLabel()  # (Petal, One Chat) the app's own icon beside the note, no emoji
        self.where_icon.setStyleSheet("background: transparent;")
        self.button_row.insertWidget(0, self.where_icon)

        self._keep_later = QTimer(self)
        self._keep_later.setSingleShot(True)
        self._keep_later.setInterval(500)
        self._keep_later.timeout.connect(self._keep)
        self.runner: list[str] | None = None  # the models the free runner has; None: nobody answered there
        self._looking = self._tested = False  # (asking the runner now; a Test worked)
        self._stop_pull: Any = None
        self._share: float | None = None  # how much of the model is downloaded (written by the helper thread)
        self._look_again = QTimer(self)
        self._look_again.setInterval(LOOK_EVERY_MS)
        self._look_again.timeout.connect(self._look_for_runner)
        self._pull_shown = QTimer(self)
        self._pull_shown.setInterval(500)
        self._pull_shown.timeout.connect(self._show_pull)

        self.fill()
        self._show_state()
        self._show_use()
        self.show_page(next((i for i, (key, _w) in enumerate(PAGES) if key == page), 0))
        self.run(lambda: _ai().can_run(), self._spec_known)
        self._look_for_runner()
        self._look_again.start()

    # Pages --------------------------------------------------------------------------------------------------

    def _replies_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        # (Petal, build 16) beside narrow Chat's slim rail its two cards sit one above the other, never cut sideways
        stacked = bool(getattr(self.parentWidget(), "stacks_columns", lambda: False)())
        if stacked:
            log.info("ai: Your AI's two cards are stacked (narrow Chat window)")
        row = QVBoxLayout(page) if stacked else QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        frame, box = section("", 10)
        box.setContentsMargins(18, 10, 18, 16)  # its title level with the card beside it, over a taller button
        head = QHBoxLayout()
        head.addWidget(section_title("Your AI"), 1)
        self.guide = QPushButton(tt("Setup Guide"))  # quiet: the steps' own buttons are the ones to press
        self.guide.setStyleSheet(theme.LINK_STYLE)
        self.guide.setCursor(Qt.CursorShape.PointingHandCursor)
        self.guide.setAutoDefault(False)
        self.guide.setToolTip(tr("How to set up free AI, and what it costs your stream"))
        self.guide.clicked.connect(self._open_guide)
        head.addWidget(self.guide)
        box.addLayout(head)
        self.use = Choice(USES, "local", pill=True, stretch=True)
        self.use.group.idClicked.connect(lambda _i: (self._show_use(), self._show_join(), self._changed()))
        box.addWidget(self.use)
        self.own_box = self._own_part()
        box.addWidget(self.own_box)
        self.member_box = self._member_part()
        box.addWidget(self.member_box)
        self.local_box = QWidget()
        self.local_box.setStyleSheet("background: transparent;")
        local = QVBoxLayout(self.local_box)
        local.setContentsMargins(0, 0, 0, 0)
        local.setSpacing(10)
        box.addWidget(self.local_box)
        outer, box = box, local
        self.steps = QWidget()
        self.steps.setStyleSheet("background: transparent;")
        steps = QVBoxLayout(self.steps)
        steps.setContentsMargins(0, 0, 0, 0)
        steps.setSpacing(8)
        self.get_ollama = _pill("Get Ollama", theme.INFO_COLORS, "Free, from ollama.com. Install it and leave it open.",
                                small=True)
        self.get_ollama.clicked.connect(self._open_ollama)
        self.download = _pill("Download", theme.APPLY_COLORS, "Ollama downloads the model picked below, one time",
                              small=True)
        self.download.clicked.connect(self._download)
        self.pulling = QProgressBar()
        self.pulling.setTextVisible(False)
        self.pulling.setFixedHeight(6)
        self.pulling.setAccessibleName(tt("Download"))
        self.pulling.setStyleSheet(f"QProgressBar {{ background: {theme.TRACK}; border: none; border-radius: 3px; }}"
                                   f"QProgressBar::chunk {{ background: {theme.ACCENT}; border-radius: 3px; }}")
        self.pulling.hide()
        self.step_marks, self.step_words = [], []
        for button, bar in ((self.get_ollama, None), (self.download, self.pulling)):
            steps.addWidget(self._step_row(button, bar))
        box.addWidget(self.steps)
        self.url = _line(_ai().DEFAULT_URL)
        self.url.setToolTip(tr("Ollama on this computer is http://127.0.0.1:11434, LM Studio http://127.0.0.1:1234. "
                               "Another computer at home works too."))
        self.url.editingFinished.connect(self._address_changed)
        box.addLayout(_column("Address", self.url, fill=True))
        self.model = combo(12)
        self.model.setEditable(True)
        self.model.lineEdit().setPlaceholderText(_ai().DEFAULT_MODEL)
        self.model.currentTextChanged.connect(lambda _name: (self._changed(), self._show_steps()))
        box.addLayout(_column("Model", self.model, fill=True))
        self.spec_notes = _words_label(css=QUIET)
        self.spec_notes.hide()
        box.addWidget(self.spec_notes)
        box.addStretch(1)  # with the steps gone, the rest stays together at the top
        box = outer
        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self.test_button = _pill("Test", theme.TEST_COLORS, "The bot asks the model to say hi. Nothing goes to chat.")
        self.test_button.clicked.connect(self._test)
        test_row.addWidget(self.test_button, 0, Qt.AlignmentFlag.AlignTop)
        self.test_words = _words_label()
        test_row.addWidget(self.test_words, 1)
        box.addLayout(test_row)
        box.addStretch(1)
        row.addWidget(frame, 1)

        frame, box = section(tt("How It Answers"), 8)
        self.ai_on = _switch_row(box, "AI Replies", "Answers lines that talk to your bot, like "
                                 "\"@yourbot what game is this?\"")
        self.ai_on.toggled.connect(self._changed)
        self.state_words = _words_label()
        box.addWidget(self.state_words)
        names = QHBoxLayout()
        names.setSpacing(12)
        self.name = _line("Example: Sprout")
        self.name.setMaxLength(_ai().NAME_LEN)
        self.name.setToolTip(tr("What the AI is called. Empty: your bot account's name."))
        self.name.editingFinished.connect(self._changed)
        names.addLayout(_column("Name", self.name, fill=True), 1)
        box.addLayout(names)
        self.persona = QPlainTextEdit()
        self.persona.setStyleSheet(TEXT_BOX + theme.SCROLL_BARS)
        self.persona.setFixedHeight(96)  # the four lines it starts with, none cut
        self.persona.setTabChangesFocus(True)
        self.persona.setToolTip(tr("{bot} is the bot's name, {channel} yours. Keep it short and ask for one "
                                   "sentence."))
        self.persona.textChanged.connect(self._changed)
        box.addLayout(_column("Persona", self.persona, fill=True))
        self.names = _line("Example: sprout, bot")
        self.names.setToolTip(tr("Other names it answers to, split by commas (up to 5). Your bot account's name "
                                 "always counts."))
        self.names.editingFinished.connect(self._changed)
        names.addLayout(_column("Also Answers To", self.names, fill=True), 1)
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
        waits.addLayout(_column("Each Viewer Waits", self.cooldown, unit="s"))
        self.timeout = _number(30, *_ai().TIMEOUT_S)
        self.timeout.setToolTip(tr("A reply slower than this is dropped quietly"))
        self.timeout.valueChanged.connect(self._changed)
        waits.addLayout(_column("Time Limit", self.timeout, unit="s"))
        self.max_words = _number(30, *_ai().MAX_WORDS)
        self.max_words.setToolTip(tr("The longest reply, in words"))
        self.max_words.valueChanged.connect(self._changed)
        waits.addLayout(_column("Longest Reply", self.max_words, unit="words"))
        for at in range(waits.count()):  # (Poppy 12-27: in French the three names side by side made the Chat window
            col = waits.itemAt(at).layout()  # 4 px wider than a 1024 screen shows) a long name goes onto two lines,
            col.itemAt(0).widget().setWordWrap(True)  # the boxes stay level along the foot
            col.insertStretch(0, 1)
        box.addLayout(waits)
        box.addStretch(1)
        row.addWidget(frame, 1)
        return page

    def _step_row(self, button: QPushButton, bar: QProgressBar | None) -> QFrame:
        """One setup step: its number (a tick once it's done), a few words (over its progress bar), and its button."""
        tile = QFrame()
        tile.setObjectName("setupStep")
        tile.setStyleSheet(f"#setupStep {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                           " border-radius: 14px; }")
        tile.setFixedHeight(48)  # the same with its button and without
        row = QHBoxLayout(tile)
        row.setContentsMargins(12, 0, 8, 0)
        row.setSpacing(10)
        mark = QLabel()
        mark.setFixedSize(24, 24)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        words = QLabel()
        words.setWordWrap(True)  # (Lichen b4) whole on two lines, never cut by the button beside it
        words.setMinimumWidth(1)
        words.setStyleSheet(f"QLabel {{ {NOTE_CSS} color: {theme.TEXT_BRIGHT}; }}"
                            f" QLabel:disabled {{ color: {theme.LABEL}; }}")
        row.addWidget(mark)
        column = QVBoxLayout()
        column.setSpacing(5)
        column.addStretch(1)
        column.addWidget(words)
        if bar is not None:
            column.addWidget(bar)
        column.addStretch(1)
        row.addLayout(column, 1)
        button.setFixedWidth(118)
        row.addWidget(button)
        self.step_marks.append(mark)
        self.step_words.append(words)
        return tile

    def _own_part(self) -> QWidget:
        """My Own Account: the service, the key (kept in the password store, never shown again) and the model."""
        part = QWidget()
        part.setStyleSheet("background: transparent;")
        box = QVBoxLayout(part)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        self.service = combo(14)
        for key, info in _ai().PROVIDERS.items():
            self.service.addItem(info["name"], key)
        self.service.currentIndexChanged.connect(self._service_changed)
        self.get_key = _pill("Get a Key", theme.INFO_COLORS, "Make a key on the service's own site", small=True)
        self.get_key.clicked.connect(self._open_keys)
        box.addLayout(_column("Service", self.service, self.get_key, fill=True))
        from PySide6.QtWidgets import QLineEdit

        self.key = _line("Paste your key")
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setToolTip(tr("Kept in your system's password store, never in SprigCast's files, and never shown "
                               "again"))
        self.key.editingFinished.connect(self._keep_key)
        self.forget_key = _remove_pill("Forget Key", small=True)
        self.forget_key.setToolTip(tr("Remove this service's key from this computer"))
        self.forget_key.clicked.connect(self._forget_key)
        box.addLayout(_column("API Key", self.key, self.forget_key, fill=True))
        self.own_model = combo(12)
        self.own_model.setEditable(True)
        self.own_model.currentTextChanged.connect(self._changed)
        self.load_models = _pill("Load Models", theme.APPLY_COLORS, "Ask the service which models your key can use",
                                 small=True)
        self.load_models.clicked.connect(self._find_models)
        box.addLayout(_column("Model", self.own_model, self.load_models, fill=True))
        self.own_words = _words_label(tr("Uses your own account: the service bills you for it, and chat lines the AI "
                                         "answers go to it."), css=QUIET)
        box.addWidget(self.own_words)
        return part

    def _member_part(self) -> QWidget:
        """SlothBloom AI: Sign In With Discord, then what's left this month."""
        part = QWidget()
        part.setStyleSheet("background: transparent;")
        box = QVBoxLayout(part)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        box.addWidget(_words_label(tr("Claude, already set up. No key and nothing to install, on any computer. "
                                      "{price} a month, because it costs money to run.", price="$3")))
        self.member_words = _words_label()
        box.addWidget(self.member_words)
        self.meters = QWidget()
        self.meters.setStyleSheet("background: transparent;")
        meters = QVBoxLayout(self.meters)
        meters.setContentsMargins(0, 0, 0, 0)
        meters.setSpacing(8)
        self.meter: dict[str, tuple[QLabel, QProgressBar]] = {}
        for key, words in METERS:
            row = QHBoxLayout()
            name, count = QLabel(tt(words)), QLabel()
            for label in (name, count):
                label.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT};")
            row.addWidget(name, 1)
            row.addWidget(count)
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            bar.setAccessibleName(tt(words))
            bar.setStyleSheet(f"QProgressBar {{ background: {theme.FIELD}; border: none; border-radius: 4px; }}"
                              f"QProgressBar::chunk {{ background: {theme.ACCENT}; border-radius: 4px; }}")
            meters.addLayout(row)
            meters.addWidget(bar)
            self.meter[key] = (count, bar)
        box.addWidget(self.meters)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.discord_in = _pill("Sign In With Discord", theme.APPLY_COLORS, "SprigCast only sees which SprigCast "
                                "Discord roles you have", small=True)
        self.discord_in.clicked.connect(self._discord_sign_in)
        self.check_again = _pill("Check Again", theme.APPLY_COLORS, "Ask Discord again, after you join on Ko-fi",
                                 small=True)
        self.check_again.clicked.connect(lambda: self._look_for_member(True))
        self.get_member = _pill("Get It on Ko-fi", theme.INFO_COLORS, "Opens the memberships page", small=True)
        self.get_member.clicked.connect(self._open_join)
        self.discord_out = _remove_pill("Sign Out", small=True)
        self.discord_out.clicked.connect(self._discord_sign_out)
        for button in (self.discord_in, self.check_again, self.get_member, self.discord_out):
            row.addWidget(button)
        row.addStretch(1)
        box.addLayout(row)
        self._show_member(None)
        return part

    def _member(self) -> bool:
        return self.use.value() == "member"

    def _show_member(self, found: dict[str, Any] | None) -> None:
        """found: slothbloom_ai.status(), or None while it's being looked up."""
        self.member_state = found
        usage = (found or {}).get("usage")
        signed, active = bool(found and found["signed_in"]), bool(found and found["member"])
        warn = False
        if found is None:
            words = tr("Checking your membership…")
        elif found["why"]:
            words, warn = tr(found["why"]), True
        elif not signed:
            words = tr("Join on Ko-fi, connect your Discord there, then sign in with the same Discord here.")
        elif usage and usage.get("paused"):
            words, warn = tr("Paused for everyone right now. The free AI and My Own Account still work."), True
        else:
            words = tr("Active.")
            if usage and usage.get("renews"):
                from sprigcast import slothbloom_ai

                words = tr("Active. Starts over on {date}.", date=slothbloom_ai.day(usage["renews"]))
        self.member_words.setText(words)
        self.member_words.setStyleSheet(NOTE_CSS + f"color: {theme.WARN if warn else theme.TEXT};")
        self.meters.setVisible(bool(usage))
        for key, (count, bar) in self.meter.items():
            left, most = ((usage or {}).get(part, {}).get(key, 0) for part in ("left", "limits"))
            count.setText(tr("{left} of {most} left", left=f"{left:,}", most=f"{most:,}"))
            bar.setRange(0, max(1, most))
            bar.setValue(left)
        self.discord_in.setVisible(found is not None and not signed)
        self.check_again.setVisible(signed and not active)
        self.get_member.setVisible(found is not None and not active)
        self.discord_out.setVisible(signed)

    def _look_for_member(self, fresh: bool = False) -> None:
        from sprigcast import slothbloom_ai

        self._show_member(None)

        def back(found, error) -> None:
            if error is not None or not isinstance(found, dict):
                found = {"signed_in": False, "member": False, "usage": None, "why": str(error or "")}
            self._show_member(found)
            self._show_blocked()

        self.run(lambda: slothbloom_ai.status(fresh), back)

    def _discord_sign_in(self) -> None:
        from sprigcast import slothbloom_ai
        from sprigcast.app.signin_dialog import SignInDialog

        dialog = SignInDialog("discord", self, begin=slothbloom_ai.begin, label="Discord")
        try:
            done = dialog.exec() and dialog.fetched is not None
        finally:
            dialog.deleteLater()
        if done:
            self._look_for_member(True)

    def _discord_sign_out(self) -> None:
        from sprigcast import slothbloom_ai

        self.run(slothbloom_ai.sign_out, lambda _found, _error: self._look_for_member())

    def _open_join(self) -> None:
        from sprigcast import slothbloom_ai
        from sprigcast.app.signin_dialog import open_in_browser

        open_in_browser(slothbloom_ai.JOIN_URL)

    def _own(self) -> bool:
        return self.use.value() == "own"

    def _provider(self) -> str:
        return str(self.service.currentData() or "openai")

    def _show_use(self) -> None:
        own, member = self._own(), self._member()
        self.own_box.setVisible(own)
        self.member_box.setVisible(member)
        self.local_box.setVisible(not own and not member)
        self.guide.setVisible(not own and not member)
        if hasattr(self, "test_button"):
            self._show_blocked()
            self._look_for_runner()
            self._show_steps()
        name = _ai().PROVIDERS[self._provider()]["name"]
        if own:
            self.where_icon.setPixmap(icons.pixmap("key", theme.LABEL, 14))
            self.where_note.setText(tr("Uses your {service} account.", service=name))
            self.where_note.setToolTip(tr("Chat lines the AI answers go to {service}, which bills your account.",
                                          service=name))
        elif member:
            self.where_icon.setPixmap(icons.pixmap("leaf", theme.LABEL, 14))
            self.where_note.setText(tr("Runs on Claude, through SlothBloom."))
            self.where_note.setToolTip(tr("Chat lines the AI answers go to Anthropic through SlothBloom, which keeps "
                                          "counts only, never chat."))
        else:
            self.where_icon.setPixmap(icons.pixmap("lock", theme.LABEL, 14))
            self.where_note.setText(tr("Runs on your PC. No account, no key, no cost."))
            self.where_note.setToolTip(tr("The model runs on this computer or one at home. Chat goes nowhere else."))
        self.test_words.clear()
        if own:
            self._look_for_key()
        if member and self.member_state is None:
            self._look_for_member()

    def _service_changed(self, *_args) -> None:
        if self._filling:
            return
        self._filling = True
        try:
            model = self.data["accounts"][self._provider()]["model"]
            self.own_model.clear()
            self.own_model.addItem(model)
            self.own_model.setCurrentText(model)
        finally:
            self._filling = False
        self._show_use()
        self._changed()

    def _look_for_key(self) -> None:
        provider = self._provider()

        def back(found, error) -> None:
            if provider != self._provider():
                return
            have = bool(found) and error is None
            self.key.setPlaceholderText(tr("Key saved. Paste to change it") if have
                                        else tr("Paste your key"))
            self.forget_key.setVisible(have)

        self.run(lambda: _ai().has_key(provider), back)

    def _keep_key(self) -> None:
        key, provider = self.key.text().strip(), self._provider()
        if not key:
            return
        self.key.clear()

        def back(_found, error) -> None:
            if error is not None:
                self._say(str(error), theme.WARN)
                return
            self._say(tr("Key saved for {service}.", service=_ai().PROVIDERS[provider]["name"]))
            self._look_for_key()

        self.run(lambda: _ai().set_key(provider, key), back)

    def _forget_key(self) -> None:
        provider = self._provider()

        def back(_found, error) -> None:
            if error is not None:
                self._say(str(error), theme.WARN)
                return
            self._say(tr("Key removed."))
            self._look_for_key()

        self.run(lambda: _ai().set_key(provider, ""), back)

    def _open_keys(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl(_ai().PROVIDERS[self._provider()]["keys"]))

    def _count_down(self) -> None:
        """After a Test: the month as the service last told it, without asking again."""
        from sprigcast import slothbloom_ai

        if self.member_state and self.member_state.get("usage"):
            self._show_member({**self.member_state, "usage": {**self.member_state["usage"], **slothbloom_ai.MONTH}})

    def _bot_page(self) -> QWidget:
        """(user 2026-12-22 "integration with shoutouts, welcome messages alerts responses so that it is unique for each
        also remembering level up titles ... integrate it seamlessly with the chatbot")"""
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        frame, box = section(tt("Works With Your Chat Bot"), 12)
        self.voice_on = _switch_row(box, "Take Over From the Chat Bot", "The AI sends the messages you pick, and the "
                                    "Chat Bot stops sending its own")
        self.voice_how = _words_label()
        box.addWidget(self.voice_how)
        self.knows = _switch_row(box, "Knows Your Viewers", "Uses levels, titles, points, streaks, your game, title and "
                                 "commands in its answers")
        box.addWidget(_words_label(tr("Its answers know a viewer's level, title, points and streak, and your game, "
                                      "stream title and commands."), QUIET))
        self.example = _pill("Show an Example", theme.APPLY_COLORS, "Nothing goes to chat", small=True)
        self.example.clicked.connect(self._example)
        box.addWidget(self.example, 0, Qt.AlignmentFlag.AlignLeft)
        self.example_words = _words_label()
        self.example_words.setMinimumHeight(54)
        self.example_words.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        box.addWidget(self.example_words)
        box.addStretch(1)
        row.addWidget(frame, 1)
        frame, box = section(tt("Which Messages"), 10)
        self.voice: dict[str, Any] = {}
        self.voice_off: dict[str, QLabel] = {}
        for kind, words, tip, _example, _who in VOICE_ROWS:
            self.voice[kind] = _switch_row(box, words, tip)
            self.voice_off[kind] = _words_label(css=QUIET)
            box.addWidget(self.voice_off[kind])
        box.addStretch(1)
        row.addWidget(frame, 1)
        for switch in (self.voice_on, self.knows, *self.voice.values()):
            switch.toggled.connect(lambda _on: (self._show_voice(), self._changed()))
        return page

    def _show_voice(self) -> None:
        from sprigcast import chat_bot

        on, bot = self.voice_on.isChecked(), chat_bot.load()
        missing = {"levels": "" if bot["enabled"] and bot["levels"]["enabled"] else tr("Turn on Levels in the Chat Bot first."),
                   "shoutouts": "" if bot["enabled"] and any(c["enabled"] and chat_bot._shout_target(c, ["x"])
                                                             for c in bot["commands"])
                   else tr("Add a !so command in the Chat Bot first.")}
        for kind, _words, tip, _example, _who in VOICE_ROWS:
            self.voice[kind].setEnabled(on)
            self.voice_off[kind].setText(missing.get(kind) or tr(tip))
        words = tr("Each message has one sender: the AI for the ones you pick, the Chat Bot for the rest. Never both.") + " "
        words += tr("The free model sends your message from the Chat Bot with a line of its own after it, different "
                    "each time.") if self.use.value() == "local" else tr(
                        "The AI says your message from the Chat Bot a new way each time. If it gets a name or number "
                        "wrong, yours goes out as written.")
        if self._member():
            words += " " + tr("Each one counts as a reply.")
        self.voice_how.setText(words)

    def _example(self) -> None:
        import random

        setting = _ai().clean(self.setting(), _ai().PLACES, _ai().WHO)
        kinds = [r for r in VOICE_ROWS if self.voice[r[0]].isChecked()] or list(VOICE_ROWS)
        _kind, _words, _tip, words, who = random.choice(kinds)
        bot, channel = _names()
        self.example.setEnabled(False)
        self.example_words.setStyleSheet(NOTE_CSS + f"color: {theme.LABEL};")
        self.example_words.setText(tr("Asking the model…"))

        def back(found, error) -> None:
            self.example.setEnabled(True)
            good = bool(found) and error is None
            self.example_words.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT if good else theme.WARN};")
            self.example_words.setText(f"“{found}”" if good else str(error or tr(
                "The model didn't answer well enough, so chat would get your message as written: “{words}”", words=words)))

        self.run(lambda: _ai().own_words(setting, _ai().persona_for(setting, bot, channel), words, who), back)

    def _join_page(self) -> QWidget:
        """(user 2026-12-22 "it randomly respond to viewers messages with actual answers and questions, just to keep
        chat engaged... but not every message so it does not go over cap")"""
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        frame, box = section(tt("Join In"), 12)
        self.join_on = _switch_row(box, "Join In by Itself", "Now and then the bot says something in chat without "
                                   "being asked, only while you're live")
        box.addWidget(_words_label(tr("Now and then the bot picks something a viewer just said, or asks chat a "
                                      "question, to keep the conversation going. Only while you're live and AI "
                                      "Replies is on.")))
        self.join_minutes = combo(20)
        for value in _ai().JOIN_MINUTES:
            self.join_minutes.addItem(tr("About every {minutes} minutes", minutes=value), value)
        box.addLayout(_column("How Often", self.join_minutes))
        self.join_uses = _words_label(css=QUIET)
        box.addWidget(self.join_uses)
        box.addStretch(1)
        row.addWidget(frame, 1)
        frame, box = section(tt("What It Does"), 12)
        self.join_answers = _switch_row(box, "Answers Viewers", "Picks one line someone just said and replies to it")
        box.addWidget(_words_label(tr("Replies to one thing someone just said, with a real answer or a short "
                                      "question back."), QUIET))
        self.join_asks = _switch_row(box, "Asks Chat Questions", "Asks everyone something easy to answer")
        box.addWidget(_words_label(tr("Asks everyone something easy to answer about what chat is talking about."),
                                   QUIET))
        box.addWidget(_words_label(tr("It waits until viewers said at least 3 new lines, and stays quiet when a line "
                                      "is private, sad or an argument. It never answers bots or your own account."),
                                   QUIET))
        box.addStretch(1)
        row.addWidget(frame, 1)
        for switch in (self.join_on, self.join_answers, self.join_asks):
            switch.toggled.connect(lambda _on: (self._show_join(), self._changed()))
        self.join_minutes.currentIndexChanged.connect(lambda _i: (self._show_join(), self._changed()))
        return page

    def _show_join(self) -> None:
        on = self.join_on.isChecked()
        for part in (self.join_minutes, self.join_answers, self.join_asks):
            part.setEnabled(on)
        times = round(240 / (self.join_minutes.currentData() or 10))
        words = tr("The moments are random, so it never feels like a timer. That's up to about {count} messages in a "
                   "4-hour stream.", count=times)
        if self._member():
            words += " " + tr("They count as replies. The last {count} replies of the month are kept for viewers who "
                              "ask.", count="1,000")
        self.join_uses.setText(words)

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
        self.sum_up = _pill("Sum Up Chat", theme.APPLY_COLORS, small=True)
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
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)  # words never grow the window
        box.addWidget(scroll, 1)
        self.summary_count = QLabel()
        self.summary_count.setStyleSheet(QUIET)
        box.addWidget(self.summary_count)
        self.auto_on = _switch_row(box, "Automatic Summary", "Sums up chat every so often while AI Replies is on. "
                                   "Only you see it, here.")
        self.auto_minutes = combo(14)
        for value in _ai().AUTO_MINUTES:
            self.auto_minutes.addItem(tr("Every {minutes} minutes", minutes=value), value)
        self.auto_minutes.currentIndexChanged.connect(self._changed)
        box.itemAt(box.count() - 1).layout().insertWidget(1, self.auto_minutes)  # beside its switch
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
        box.addLayout(_column("Everyone Waits", self.recap_wait, unit="s"))
        box.addWidget(_words_label(tr("A Chat Bot command of your own named !recap wins over this one."), QUIET))
        self.auto_post = _switch_row(box, "Automatic Recap", "The bot posts a one-line recap in chat with each "
                                     "Automatic Summary, only while you're live")
        self.auto_post.toggled.connect(self._changed)
        box.addWidget(_words_label(tr("Posts a recap in chat with each Automatic Summary while you're live."), QUIET))
        self.auto_on.toggled.connect(lambda on: (self.auto_minutes.setEnabled(on), self.auto_post.setEnabled(on)))
        self.auto_on.toggled.connect(self._changed)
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
        self.learn = _switch_row(box, "Learn From Chat", "Every 150 lines, or every 30 minutes in a quieter chat, the model keeps a few short notes "
                                 "worth remembering. Off: no new notes, the ones it has are still used.")
        self.learn.toggled.connect(self._changed)
        tile = QFrame()
        tile.setObjectName("memoryFile")
        tile.setStyleSheet(f"#memoryFile {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                           " border-radius: 14px; }")
        line = QHBoxLayout(tile)
        line.setContentsMargins(14, 12, 14, 12)
        line.setSpacing(12)
        lock = QLabel()
        lock.setPixmap(icons.pixmap("lock", theme.LABEL, 22))
        lock.setStyleSheet("background: transparent;")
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
        elif PAGES[index][0] == "summary":
            self._show_auto()
        elif PAGES[index][0] == "bot":
            self._show_voice()

    def _show_auto(self) -> None:
        """The newest summary made by itself, unless one you asked for is shown."""

        last = _ai().AUTO
        if not last or self.summary.text():
            return
        at = lang.clock(last["at"])
        if last.get("summary"):
            self.summary.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT};")
            self.summary.setText(last["summary"].replace("- ", "•  "))
            self.summary_count.setText(tr("Made by itself at {time}, from {count} chat lines", time=at,
                                          count=last["lines"]))
        else:
            self.summary.setStyleSheet(NOTE_CSS + f"color: {theme.WARN};")
            self.summary.setText(tr(last["why"]))
            self.summary_count.setText(tr("Tried by itself at {time}", time=at))

    # Filling and keeping ------------------------------------------------------------------------------------

    def fill(self) -> None:
        self._filling = True
        try:
            d = self.data
            self.url.setText(d["url"])
            if self.model.findText(d["model"]) < 0 and d["model"]:
                self.model.addItem(d["model"])
            self.model.setCurrentText(d["model"])
            hosted = _ai().hosted(d)
            self.use.set_value("own" if hosted else "member" if _ai().member(d) else "local")
            at = self.service.findData(d["provider"]) if hosted else 0
            self.service.setCurrentIndex(max(0, at))
            model = d["accounts"][self._provider()]["model"]
            self.own_model.clear()
            self.own_model.addItem(model)
            self.own_model.setCurrentText(model)
            self.ai_on.setChecked(d["enabled"])
            self.name.setText(d["name"])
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
            auto = d["auto"]
            self.auto_on.setChecked(auto["enabled"])
            self.auto_minutes.setCurrentIndex(max(0, self.auto_minutes.findData(auto["minutes"])))
            self.auto_post.setChecked(auto["post"])
            self.auto_minutes.setEnabled(auto["enabled"])
            self.auto_post.setEnabled(auto["enabled"])
            join = d["join"]
            self.join_on.setChecked(join["enabled"])
            self.join_minutes.setCurrentIndex(max(0, self.join_minutes.findData(join["minutes"])))
            self.join_answers.setChecked(join["answers"])
            self.join_asks.setChecked(join["asks"])
            self._show_join()
            voice = d["voice"]
            self.voice_on.setChecked(voice["enabled"])
            for kind, switch in self.voice.items():
                switch.setChecked(any(voice[k] for k in self._kinds(kind)))
            self.knows.setChecked(d["knows"])
            self._show_voice()
        finally:
            self._filling = False

    def setting(self) -> dict[str, Any]:
        """The window's settings, as chat_ai keeps them."""
        accounts = dict(self.data.get("accounts") or {})
        provider = self._provider()
        accounts[provider] = {**accounts.get(provider, {}), "model": self.own_model.currentText().strip()}
        return {**self.data, "enabled": self.ai_on.isChecked(), "url": self.url.text().strip(),
                "provider": provider if self._own() else _ai().SLOTHBLOOM if self._member() else _ai().LOCAL,
                "accounts": accounts,
                "model": self.model.currentText().strip(), "persona": self.persona.toPlainText().strip(),
                "name": self.name.text().strip(),
                "names": [n.strip() for n in self.names.text().split(",") if n.strip()],
                "who": self.who.currentData(), "places": self.places.places(),
                "cooldown_s": self.cooldown.value(), "timeout_s": self.timeout.value(),
                "max_words": self.max_words.value(), "learn": self.learn.isChecked(),
                "recap": {"enabled": self.recap_on.isChecked(), "who": self.recap_who.currentData(),
                          "cooldown_s": self.recap_wait.value()},
                "auto": {"enabled": self.auto_on.isChecked(), "minutes": self.auto_minutes.currentData(),
                         "post": self.auto_post.isChecked()},
                "join": {"enabled": self.join_on.isChecked(), "minutes": self.join_minutes.currentData(),
                         "answers": self.join_answers.isChecked(), "asks": self.join_asks.isChecked()},
                "voice": {"enabled": self.voice_on.isChecked(),
                          **self._voice_picked()},
                "knows": self.knows.isChecked()}

    @staticmethod
    def _kinds(row: str) -> tuple[str, ...]:
        return _ai().THANKS if row == "thanks" else (row,)

    def _voice_picked(self) -> dict[str, bool]:
        """Every kind's sender. The Thank-Yous switch only touches the single ones when it was changed itself."""
        kept, picked = self.data["voice"], {}
        for row, switch in self.voice.items():
            kinds = self._kinds(row)
            same = switch.isChecked() == any(kept[k] for k in kinds)
            picked.update({k: kept[k] if same else switch.isChecked() for k in kinds})
        return picked

    def _changed(self, *_args) -> None:
        if not self._filling:
            self._keep_later.start()

    def _keep(self) -> bool:
        self._keep_later.stop()
        before = self.data["voice"]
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
        self._turn_on_taken(before)
        if not self._pull_shown.isActive():
            self._say(tr("Saved."))
        self._show_state()
        return True

    def _turn_on_taken(self, before: dict) -> None:
        """A message the AI just took over goes out: its switch in the Chat Bot is turned on with it."""
        from sprigcast import chat_bot

        now = self.data["voice"]
        fresh = [k for k in _ai().VOICE if now["enabled"] and now[k] and not (before["enabled"] and before[k])]
        for row in chat_bot.messages():
            if row["kind"] in fresh and not row["on"] and row["why"] not in ("no_command", "levels_off"):
                chat_bot.set_message(row["kind"], on=True)

    def _show_state(self) -> None:
        """(user 2026-12-22 "AI does not work even when setting up ollama") whether chat gets answers right now, how
        to ask, and what went wrong last time, so a missing switch or name never looks like a broken model."""
        from sprigcast import chat_bot

        warn = True
        if not self.data["enabled"]:
            words = tr("Off: no replies, summaries or new memories.")
        elif not (names := chat_bot.ai_answers_to()):
            words = tr("Nobody can ask yet: add a name under Also Answers To, or sign in a bot account.")
        elif why := _ai().LAST.get("why"):
            words = tr("Last question got no answer: {why}", why=tr(why))
        else:
            words, warn = tr("On. Viewers ask with @{name}. Your own account and bots get no answer.", name=names[0]), False
        self.state_words.setText(words)
        self.state_words.setStyleSheet(NOTE_CSS + f"color: {theme.WARN if warn else theme.TEXT};")

    def _say(self, words: str, colour: str | None = None) -> None:
        self.note.setStyleSheet(NOTE_CSS + f"color: {colour or theme.TEXT};")
        self.note.setText(words)
        self.note.setVisible(bool(words))

    def done(self, result: int) -> None:  # Done / × / Esc keep anything still waiting
        if self._keep_later.isActive():
            self._keep()
        self._look_again.stop()
        self._pull_shown.stop()
        if self._stop_pull is not None:
            self._stop_pull.set()  # Ollama keeps what it has, and goes on from there next time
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
                                                                       "your stream."))
                                   + " " + tr("A model on another computer at home works: put its address below."))
            self.spec_note.setStyleSheet(NOTE_CSS + f"color: {theme.WARN};")
            self.spec_note.show()
            self._show_blocked()  # My Own Account, and a runner on another computer at home, still work here
            return
        self._show_blocked()
        self._look_for_runner()
        self.spec_note.hide()
        notes = [str(n) for n in spec.get("notes") or [] if str(n).strip()]
        self.spec_notes.setText("\n".join(notes))
        self.spec_notes.setVisible(bool(notes))

    def _blocked(self) -> bool:
        """The free part is picked on a computer that can't run a model: nothing there can be tried."""
        return (self.use.value() == "local" and bool(self.spec) and self.spec.get("ok") is False
                and not _ai().elsewhere(_ai().runner_address(self.url.text().strip() or _ai().DEFAULT_URL)))

    def _can_test(self) -> bool:
        return bool((self.member_state or {}).get("member")) if self._member() else not self._blocked()

    def _show_blocked(self) -> None:
        """(Lichen, 0.7 build 1: the steps kept their colours and Test stayed lit) a free part that can't run is
        faded as a whole, and Test waits for My Own Account."""
        blocked = self._blocked()
        # (Hemlock 12-25) off as every off part is, by its own off colours: a fade on top of them made Get Ollama
        # unreadable (1.6 to 1), and an opacity effect redraws the whole part off screen
        for part in (self.steps, self.model):  # (the address stays: another computer can run it)
            part.setEnabled(not blocked)
        self.test_button.setEnabled(self._can_test())
        self.test_button.setToolTip(tr("This computer can't run a free model. Pick My Own Account to test one.")
                                    if blocked else tr("The bot asks the model to say hi. Nothing goes to chat."))

    # Runner, model and Test ---------------------------------------------------------------------------------

    def _open_guide(self) -> None:
        from sprigcast.app.help_window import open_help

        window = self.parent()
        if window is not None:
            open_help(window, "ai", slug="ai")

    def _open_ollama(self) -> None:
        from sprigcast.app.signin_dialog import open_in_browser

        open_in_browser(OLLAMA_PAGE)

    def _address_changed(self) -> None:
        typed = self.url.text().strip() or _ai().DEFAULT_URL
        address = _ai().runner_address(typed)
        if not _ai().local(address):
            self._say(tr("Use an address on this computer or your home network."), theme.WARN)
            return  # (kept as typed, so it can be fixed; nothing is saved)
        self.url.setText(address)
        self._changed()
        self._show_blocked()
        self._look_for_runner()

    def _look_for_runner(self) -> None:
        """Whether Ollama is open and what it has, by itself, so the steps tick off as you do them and the model picked
        is always one that's there. Only while the free AI is shown."""
        if self._looking or self._stop_pull is not None or self.use.value() != "local" or self._blocked():
            return
        self._looking, where = True, self.url.text().strip() or _ai().DEFAULT_URL

        def back(found, error) -> None:
            self._looking = False
            if where != (self.url.text().strip() or _ai().DEFAULT_URL):
                self._look_for_runner()  # another address since
                return
            had, self.runner = self.runner, list(found) if error is None and found is not None else None
            if self.runner and self.runner != had:
                self._offer_models(self.model, self.runner)
            self._show_steps()

        self.run(lambda: _ai().models(where, 3.0), back)

    def _offer_models(self, box, found: list[str]) -> None:
        """The models there, keeping the one picked. "llama3.2" is Ollama's llama3.2:latest; one that isn't there
        would only ever fail, so another that is gets picked."""
        picked = box.currentText().strip()
        same = next((name for name in found if name in (picked, f"{picked}:latest")), "")
        same = same or next((name for name in found if picked and name.partition(":")[0] == picked.partition(":")[0]), "")
        self._filling = True  # (the steps are shown again by whoever asked)
        try:
            box.clear()
            box.addItems(found)
            box.setCurrentText(same or found[0])
        finally:
            self._filling = False
        if box.currentText() != picked:
            self._changed()

    def _show_steps(self) -> None:
        name, busy = self.model.currentText().strip() or _ai().DEFAULT_MODEL, self._stop_pull is not None
        there = bool(self.runner) and (name in self.runner or f"{name}:latest" in self.runner)
        done = (self.runner is not None, there and not busy)
        share = "" if self._share is None else f" {round(self._share * 100)}%"
        words = (tr("Ollama is open") if done[0] else tr("Install and open Ollama"),
                 tr("Downloading{share}", share=share or "…") if busy else tr("Model ready") if there
                 else tr("Download the model ({size} GB)", size=_ai().MODEL_GB[name]) if name in _ai().MODEL_GB
                 else tr("Download the model"))
        for n, (mark, label) in enumerate(zip(self.step_marks, self.step_words)):
            label.setText(words[n])
            mark.setText("✓" if done[n] else str(n + 1))
            mark.setStyleSheet(f"background: {theme.ACCENT if done[n] else theme.TRACK}; border-radius: 12px; font-weight: 800;"
                               f" color: {theme.ACCENT_TEXT if done[n] else theme.TEXT_BRIGHT};")
        self.get_ollama.setVisible(not done[0])
        self.download.setVisible(done[0] and not done[1])  # its turn comes once Ollama is open
        self.download.setEnabled(busy or done[0])
        self.download.setText(tt("Cancel") if busy else tt("Download"))
        self.pulling.setVisible(busy)
        self.steps.setVisible(not (self._tested and all(done)))  # it works: nothing left to do

    def _download(self) -> None:
        """Ollama downloads the picked model, so nobody has to open a terminal."""
        import threading

        if self._stop_pull is not None:
            self._stop_pull.set()
            return
        stop = self._stop_pull = threading.Event()
        model = self.model.currentText().strip() or _ai().DEFAULT_MODEL
        setting = {"url": self.url.text().strip() or _ai().DEFAULT_URL, "model": model}
        self._share = None
        self._show_pull()
        self._pull_shown.start()
        self._show_steps()

        def heard(share: float | None) -> None:
            self._share = share

        def back(_found, error) -> None:
            self._stop_pull = None
            self._pull_shown.stop()
            if error is None:
                self._say(tr("Downloaded. Press Test."))
            else:
                self._say(tr(str(error)) if str(error) else tr("Stopped. Download goes on from there next time."),
                          theme.WARN if str(error) else None)
            self._show_steps()
            self._look_for_runner()

        self.run(lambda: _ai().pull(setting, heard, stop), back)

    def _show_pull(self) -> None:
        self.pulling.setRange(0, 0 if self._share is None else 100)
        self.pulling.setValue(round((self._share or 0) * 100))
        self._show_steps()

    def _find_models(self) -> None:
        """Load Models: what your key can use. (The free runner's models show by themselves.)"""
        where = self.setting()
        self.load_models.setEnabled(False)
        self._say(tr("Asking {service}…", service=_ai().PROVIDERS[self._provider()]["name"]))

        def back(found, error) -> None:
            self.load_models.setEnabled(True)
            if error is not None:
                self._say(str(error), theme.WARN)
                return
            if not found:
                self._say(tr("Your key can't use any models yet."), theme.WARN)
                return
            self._offer_models(self.own_model, found)
            self._say(tr("Found {count} models.", count=len(found)))

        self.run(lambda: _ai().models(where), back)

    def _test(self) -> None:
        setting = _ai().clean(self.setting(), _ai().PLACES, _ai().WHO)
        bot, channel = _names()
        self.test_button.setEnabled(False)
        self.test_words.setStyleSheet(NOTE_CSS + f"color: {theme.LABEL};")
        self.test_words.setText(tr("Asking the model…"))

        def back(found, error) -> None:
            self.test_button.setEnabled(self._can_test())
            found = found if isinstance(found, dict) else {"ok": False, "why": str(error or "")}
            if found.get("ok"):
                self.test_words.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT};")
                self.test_words.setText(tr("“{reply}”  ({seconds} s)", reply=found["reply"],
                                           seconds=f"{found.get('ms', 0) / 1000:.1f}"))
                self._tested = True
                self._show_steps()
                if not self.ai_on.isChecked():
                    self._say(tr("It works. Now turn on AI Replies."))
                if self._member():
                    self._count_down()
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
        found = _ai().memory_stats()
        size = found["bytes"]
        shown = f"{size / 2**20:.1f} MB" if size >= 2**20 else f"{max(1, round(size / 1024)) if size else 0} KB"
        self.memory_size.setText(tr("{count} notes · {size}", count=found["count"], size=shown)
                                 if found["count"] else tr("Empty. The first notes need at least 20 chat lines and AI Replies on."))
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
            _ai().backup(path)
        except OSError as exc:
            self._say(tr("Couldn't save the copy: {why}", why=exc.strerror or str(exc)), theme.WARN)
            return
        self._say(tr("Backed up."))

    def _clear_memory(self) -> None:
        from sprigcast.app.message import confirm

        count = _ai().memory_stats()["count"]
        if not confirm(self, tr("Clear Memory"), tr("Forget all {count} notes? The AI starts learning your chat "
                                                     "again from nothing. Back it up first to keep a copy.",
                                                     count=count), tr("Clear"), tr("Keep")):
            return
        gone = _ai().clear()
        self.fill_memory()
        self._say(tr("Cleared {count} notes.", count=gone))


def open_ai(window, page: str = "replies") -> AIWindow:
    from sprigcast.app.modal import modal

    card = AIWindow(window, page=page)
    modal(card)
    return card
