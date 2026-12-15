"""Tools → Chat Bot → Auto Mod (user 2026-12-13 "need to integrate auto mod features in the chat bot like streambridge,
so if a bot account send a message to my channel i can auto ban them", "just overall moderation features", "for the
three platforms").

The checks and what they lead to are sprigcast/chat/automod.py (Root); this page only shows and changes its settings.
Rules at the left, each a switch with its own number or list beside it. At the right: Watch Chat, whose chats, what
a matched line gets (and whether SprigCast acts on the platform: asked first), repeat offenders, and Try It, which
checks a line you type against the rules without sending anything. Changes are kept half a second after the last one.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import CardDialog, combo, section
from sprigcast.app.leaf_pops import _number
from sprigcast.app.rewards_window import TEXT_BOX, _switch_row
from sprigcast.core.lang import tr, tt

# Each rule as the page names it, its tip, and the numbers or list beside it ((key, unit) or a list key)
RULES = (
    ("bot", "Spam Bots", "Lines only bot accounts post: seller names and their sales lines", ("bot_phrases",)),
    ("sales", "Seller's Words", "Buy viewers, cheap followers... With a link or a seller name in the same line it "
                                "counts as a spam bot; on its own the line is only deleted, never banned",
     ("bot_sales",)),
    ("word", "Blocked Words", "Whole words or phrases, one per line or split by commas", ("words",)),
    ("site", "Blocked Sites", "Links to these sites (and their subdomains)", ("sites",)),
    ("first_link", "First-Time Chatter Links", "A link in someone's first line in your chat", ()),
    ("links", "Too Many Links", "More links in one line than this", (("max_links", "links"),)),
    ("caps", "Too Many Capitals", "A line mostly in capitals (counted from this many letters)",
     (("caps_percent", "%"), ("caps_min_letters", "letters"))),
    ("letters", "Stretched Letters", "One letter repeated more times than this (sooooo)",
     (("max_repeat_letters", "in a row"),)),
    ("long", "Long Messages", "A line longer than this", (("max_length", "characters"),)),
    ("repeat", "Same Message Again", "The same line this many times within this long",
     (("repeat_count", "times"), ("repeat_window_s", "s"))),
)
ACTIONS = (("observe", "Only Hide It on Stream"), ("warn", "Warn in Chat"), ("delete", "Delete the Line"),
           ("timeout", "Time Them Out"), ("ban", "Ban Them"))
QUIET = f"color: {theme.LABEL}; font-size: 12px; font-weight: 700; background: transparent;"
NAME = f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;"
# (user 2026-12-15 "check all the known bot account phrases and add them as a default list n ban them when read in
# chat", plus StreamBridge Chat Guard's Kick AI list) the spam bot lists, each with a line saying what it does
RECENT_BANS = 20  # rows in Recent Bans


def _mod():
    from sprigcast.chat import automod

    return automod


def _words_box(height: int = 80) -> QPlainTextEdit:  # 3 whole lines in Nunito, none cut in half
    box = QPlainTextEdit()
    box.setStyleSheet(TEXT_BOX)
    box.setFixedHeight(height)
    box.setTabChangesFocus(True)
    return box


def _reveal_button():
    from PySide6.QtWidgets import QPushButton

    from sprigcast.app.chat_bot_window import SMALL_PILL
    from sprigcast.app.card import PRIMARY_PILL

    button = QPushButton()
    button.setStyleSheet(PRIMARY_PILL + theme.RESET_COLORS + SMALL_PILL)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.setToolTip(tr("The list holds hateful words, so it stays hidden until you open it"))
    return button


def _unit(words: str) -> QLabel:
    label = QLabel(tr(words))
    label.setStyleSheet(QUIET)
    return label


class AutoModPage(QWidget):
    """The Auto Mod tab. `say(text, warn)` puts a note beside Done (the window's own)."""

    def __init__(self, say=None, parent: QWidget | None = None, run=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self.say = say or (lambda *_a, **_k: None)
        from sprigcast.app.rewards_window import _Runner

        self.run = run or _Runner(self)  # Undo's unban is a web call: on a worker, its answer back here
        self._filling = False
        self.switches: dict[str, Any] = {}  # rule -> its switch
        self.numbers: dict[str, Any] = {}  # number key -> its box
        self.lists: dict[str, QPlainTextEdit] = {}  # list key -> its box
        self._keep_later = QTimer(self)
        self._keep_later.setSingleShot(True)
        self._keep_later.setInterval(500)
        self._keep_later.timeout.connect(self.keep)
        limits = _mod().LIMITS

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        # Rules ---------------------------------------------------------------------------------------------
        from sprigcast.app.chat_bot_window import _scroller

        frame, outer = section(tt("Rules"), 8)
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(0, 0, 8, 0)
        box.setSpacing(8)
        for rule, name, tip, extra in RULES:
            if rule not in _mod().RULES:  # a rule the backend doesn't have yet
                continue
            switch = _switch_row(box, name, tip)
            switch.toggled.connect(self.changed)
            self.switches[rule] = switch
            words = QLabel(tr(tip))
            words.setWordWrap(True)
            words.setStyleSheet(QUIET)
            box.addWidget(words)
            if rule == "bot":
                self.bot_ban = _switch_row(box, "Ban Spam Bots at Once", "A spam-bot line bans its account straight "
                                                                         "away, whatever a line gets below")
                self.bot_ban.toggled.connect(self.changed)
            numbers = [e for e in extra if isinstance(e, tuple)]
            if numbers:
                line = QHBoxLayout()
                line.setSpacing(6)
                for key, unit in numbers:
                    low, high = limits[key]
                    spin = _number(low, low, high)
                    spin.valueChanged.connect(self.changed)
                    self.numbers[key] = spin
                    line.addWidget(spin)
                    line.addWidget(_unit(unit))
                    line.addSpacing(10)
                line.addStretch(1)
                box.addLayout(line)
            for key in (e for e in extra if isinstance(e, str)):
                if key not in _mod().DEFAULTS:  # a list the backend doesn't keep yet (Root's bot_sales)
                    continue
                edit = _words_box()
                edit.setPlaceholderText(tr("One per line, or split by commas"))
                edit.textChanged.connect(self.changed)
                self.lists[key] = edit
                if key == "words":  # slurs and threats: not on screen until asked for (a shared screen, a stream)
                    self.show_words = _reveal_button()
                    self.show_words.clicked.connect(self._reveal_words)
                    box.addWidget(self.show_words, 0, Qt.AlignmentFlag.AlignLeft)
                    edit.hide()
                box.addWidget(edit)
            if rule == "sales" or (rule == "bot" and "sales" not in _mod().RULES):
                self.add_missing = _reveal_button()
                self.add_missing.setToolTip(tr("Puts back SprigCast's newest spam bot lines that your lists don't "
                                               "have yet. Your own lines stay."))
                self.add_missing.clicked.connect(self._add_missing)
                box.addWidget(self.add_missing, 0, Qt.AlignmentFlag.AlignLeft)
            box.addSpacing(4)
        box.addStretch(1)
        outer.addWidget(_scroller(inner), 1)
        row.addWidget(frame, 6)

        # What happens --------------------------------------------------------------------------------------
        side = QVBoxLayout()
        side.setSpacing(16)
        frame, box = section(tt("Auto Mod"), 8)
        self.on = _switch_row(box, "Watch Chat", "Matched lines stay off your stream and out of plugins")
        self.on.toggled.connect(self.changed)
        places = QHBoxLayout()
        places.setSpacing(8)
        places.addWidget(_unit("Chats"))
        from sprigcast.app.chat_bot_window import PlaceChips

        self.places = PlaceChips((), on_change=self.changed)
        places.addWidget(self.places)
        places.addStretch(1)
        box.addLayout(places)
        self.act = _switch_row(box, "Act on the Platform", "Also delete, time out or ban on Twitch, YouTube and "
                                                           "Kick (your account must be a moderator there)")
        self.act.toggled.connect(self._act_turned)
        pick = QHBoxLayout()
        pick.setSpacing(8)
        pick.addWidget(_unit("A Matched Line"))
        self.action = combo(16)
        for key, words in ACTIONS:
            self.action.addItem(tt(words), key)
        self.action.currentIndexChanged.connect(self.changed)
        pick.addWidget(self.action, 1)
        box.addLayout(pick)
        self.timeout_row = QWidget()
        line = QHBoxLayout(self.timeout_row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        line.addWidget(_unit("For"))
        self.timeout_s = _number(60, *limits["timeout_s"])
        self.timeout_s.valueChanged.connect(self.changed)
        line.addWidget(self.timeout_s)
        line.addWidget(_unit("s"))
        line.addStretch(1)
        box.addWidget(self.timeout_row)
        self.warning = _words_box(52)
        self.warning.setPlaceholderText(tr("What the warning says in chat"))
        self.warning.textChanged.connect(self.changed)
        box.addWidget(self.warning)
        self.trust_subs = _switch_row(box, "Trust Subscribers", "Subscribers and members are left alone, like mods "
                                                                "and VIPs always are")
        self.trust_subs.toggled.connect(self.changed)
        if "trust_regulars" in _mod().DEFAULTS:  # Root's regulars (counted by days chatted, so said that way)
            self.regulars = _switch_row(box, "Trust Regulars", "Anyone who chatted on this many different days "
                                                               "before today is left alone")
            self.regulars.toggled.connect(self.changed)
            self.regular_row = QWidget()
            line = QHBoxLayout(self.regular_row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(6)
            spin = _number(limits["regular_streams"][0], *limits["regular_streams"])
            spin.valueChanged.connect(self.changed)
            self.numbers["regular_streams"] = spin
            line.addWidget(_unit("Chatted on"))
            line.addWidget(spin)
            line.addWidget(_unit("different days"))
            line.addStretch(1)
            box.addWidget(self.regular_row)
        self.offender = _switch_row(box, "Time Out Repeat Offenders", "Someone matched this many times within this "
                                                                      "long is timed out")
        self.offender.toggled.connect(self.changed)
        self.offender_row = QWidget()
        line = QHBoxLayout(self.offender_row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        for key, unit in (("offender_count", "times in"), ("offender_window_s", "s, out for"),
                          ("offender_timeout_s", "s")):
            spin = _number(limits[key][0], *limits[key])
            spin.valueChanged.connect(self.changed)
            self.numbers[key] = spin
            line.addWidget(spin)
            line.addWidget(_unit(unit))
        line.addStretch(1)
        box.addWidget(self.offender_row)
        side.addWidget(frame)

        frame, box = section(tt("Try It"), 8)
        self.try_line = QPlainTextEdit()
        self.try_line.setStyleSheet(TEXT_BOX)
        self.try_line.setFixedHeight(44)
        self.try_line.setTabChangesFocus(True)
        self.try_line.setPlaceholderText(tr("Type a chat line to see what Auto Mod does with it"))
        self.try_line.textChanged.connect(self.try_it)
        box.addWidget(self.try_line)
        self.verdict = QLabel()
        self.verdict.setWordWrap(True)
        self.verdict.setStyleSheet(NAME)
        box.addWidget(self.verdict)
        self.counts = QLabel()
        self.counts.setWordWrap(True)
        self.counts.setStyleSheet(QUIET)
        box.addWidget(self.counts)
        # (Laurel's list 2026-12-15: "log every ban with the message and a one-click undo") its own pop-up: a
        # section of rows here pushed the window past small screens
        self.recent = _reveal_button()
        self.recent.setToolTip(tr("Who Auto Mod banned, why, and Undo for each"))
        self.recent.clicked.connect(self.open_bans)
        box.addWidget(self.recent, 0, Qt.AlignmentFlag.AlignLeft)
        side.addWidget(frame)
        side.addStretch(1)
        row.addLayout(side, 5)
        self.fill()

    # Settings ---------------------------------------------------------------------------------------------

    def fill(self) -> None:
        mod = _mod().one()
        s = mod.get()
        self._filling = True
        try:
            self.on.setChecked(s["on"])
            self.act.setChecked(s["act"])
            self.places.set_places(s["places"])
            self.action.setCurrentIndex(max(0, self.action.findData(s["action"])))
            self.timeout_s.setValue(s["timeout_s"])
            self.warning.setPlainText(s["warning"])
            self.trust_subs.setChecked(s["trust_subs"])
            if hasattr(self, "regulars"):
                self.regulars.setChecked(s["trust_regulars"])
            self.offender.setChecked(s["offender_timeout"])
            self.bot_ban.setChecked(s["bot_ban"])
            for rule, switch in self.switches.items():
                switch.setChecked(bool(s["rules"].get(rule)))
            for key, spin in self.numbers.items():
                spin.setValue(int(s[key]))
            for key, edit in self.lists.items():
                edit.setPlainText("\n".join(s[key]))
            self.show_words.setText(tr("Show and Edit the List ({count})", count=len(s["words"])))
        finally:
            self._filling = False
        self._fill_missing()
        self._fill_bans()
        self._show_parts()
        self.try_it()

    def wanted(self) -> dict[str, Any]:
        """The settings as the page shows them."""
        return {"on": self.on.isChecked(), "act": self.act.isChecked(), "places": self.places.places(),
                "action": self.action.currentData(), "timeout_s": self.timeout_s.value(),
                "warning": self.warning.toPlainText(), "trust_subs": self.trust_subs.isChecked(),
                **({"trust_regulars": self.regulars.isChecked()} if hasattr(self, "regulars") else {}),
                "offender_timeout": self.offender.isChecked(), "bot_ban": self.bot_ban.isChecked(),
                "rules": {rule: switch.isChecked() for rule, switch in self.switches.items()},
                **{key: spin.value() for key, spin in self.numbers.items()},
                **{key: edit.toPlainText() for key, edit in self.lists.items()}}

    def changed(self, *_args) -> None:
        if self._filling:
            return
        self._show_parts()
        self._keep_later.start()

    def keep(self) -> None:
        self._keep_later.stop()
        _mod().one().apply(self.wanted())
        self.try_it()

    def _show_parts(self) -> None:
        """Only what the picks use: a rule's numbers and list while it's on, For while timing out, the warning's
        words while warning, the offender numbers while that's on."""
        rules = {rule: switch.isChecked() for rule, switch in self.switches.items()}
        for rule, _name, _tip, extra in RULES:
            if rule not in rules:
                continue
            for item in extra:
                key = item[0] if isinstance(item, tuple) else item
                widget = self.numbers.get(key) or self.lists.get(key)
                if widget is not None:
                    widget.setEnabled(rules[rule])
        self.bot_ban.setEnabled(rules["bot"])
        self.add_missing.setEnabled(rules["bot"] or rules.get("sales", False))
        if hasattr(self, "regulars"):
            self.regular_row.setEnabled(self.regulars.isChecked())
        self.show_words.setEnabled(rules["word"])
        action = self.action.currentData()
        self.timeout_row.setVisible(action == "timeout")
        self.warning.setVisible(action == "warn")
        self.offender_row.setEnabled(self.offender.isChecked())
        acting = self.act.isChecked()
        self.action.setEnabled(acting)
        self.action.setToolTip("" if acting else tr("Turn on Act on the Platform first: until then a matched line "
                                                     "is only kept off your stream"))

    def _missing(self) -> dict[str, list[str]]:
        """The default spam bot lines each list doesn't have (Root's AutoMod.missing; none before it's there)."""
        one = _mod().one()
        if not hasattr(one, "missing"):
            return {}
        return {key: list(one.missing(key)) for key in ("bot_phrases", "bot_sales", "sites") if key in one.settings}

    def _fill_missing(self) -> None:
        count = sum(len(v) for v in self._missing().values())
        self.add_missing.setText(tr("Add Missing Defaults ({count})", count=count))
        self.add_missing.setVisible(count > 0)

    def _add_missing(self) -> None:
        self.keep()  # what's on the page first
        one = _mod().one()
        missing = self._missing()
        s = one.get()
        one.apply({key: list(s[key]) + words for key, words in missing.items()})
        self.fill()
        self.say(tr("Added {count} spam bot lines", count=sum(len(v) for v in missing.values())))

    def _bans(self) -> list[dict]:
        one = _mod().one()
        return list(one.bans()) if hasattr(one, "bans") else []  # Root's ban log; nothing before it's there

    def _fill_bans(self) -> None:
        self.recent.setVisible(hasattr(_mod().AutoMod, "bans"))
        self.recent.setText(tr("Recent Bans ({count})", count=len(self._bans())))

    def open_bans(self) -> None:
        from sprigcast.app.modal import modal

        modal(BansDialog(self._bans()[:RECENT_BANS], self.run, self.say, self))
        self._fill_bans()

    def _reveal_words(self) -> None:
        self.show_words.hide()
        self.lists["words"].show()
        self.lists["words"].setFocus()

    def _act_turned(self, on: bool) -> None:
        """Acting on the platform deletes, times out or bans real viewers: asked first (Root's backend note)."""
        if self._filling:
            return
        if on:
            from sprigcast.app.message import confirm

            if not confirm(self, "Act on the platform?",
                           "Auto Mod will delete lines, time out or ban accounts in your Twitch, YouTube and Kick "
                           "chats when they break a rule you turned on. Mods and VIPs are never touched.",
                           "Turn It On", "Not Now", danger=True, log_as="auto mod: act on the platform"):
                self.act.blockSignals(True)
                self.act.setChecked(False)
                self.act.blockSignals(False)
                return
        self.changed()

    # Try It -----------------------------------------------------------------------------------------------

    def try_it(self) -> None:
        mod = _mod()
        one = mod.one()
        text = self.try_line.toPlainText().strip()
        status = one.status()
        self.counts.setText(tr("Since SprigCast opened: {matched} matched, {acted} acted on, {failed} couldn't be "
                               "acted on.", matched=status.get("matched", 0), acted=status.get("acted", 0),
                               failed=status.get("failed", 0)))
        if not text:
            self.verdict.setText("")
            return
        if self._keep_later.isActive():  # the rules as shown, not as last kept
            one.apply(self.wanted())
            self._keep_later.stop()
        broken = one.rules_for(text)
        if not broken:
            self.verdict.setText(tr("Passes: this line stays in chat."))
            self.verdict.setStyleSheet(NAME + f"color: {theme.ACCENT};")
            return
        names = [mod.RULE_WORDS.get(rule, rule) for rule in broken]
        what = dict(ACTIONS).get(self.action.currentData(), "") if self.act.isChecked() else "Only Hide It on Stream"
        if broken[0] == "bot" and self.bot_ban.isChecked() and self.act.isChecked():
            what = "Ban Them"
        elif broken[0] == "sales" and self.act.isChecked():
            what = "Delete the Line"  # seller's words alone: never a ban (Root)
        self.verdict.setText(tr("Caught: {rules}. {what}.", rules=", ".join(names), what=tt(what)))
        self.verdict.setStyleSheet(NAME + f"color: {theme.LIVE_TEXT};")


class BansDialog(CardDialog):
    """Recent Bans: who Auto Mod banned, on which place, for which rule (the line itself on hover), each with
    Undo. Undo's unban is a web call: `run(job, back)` does it on a worker and answers here."""

    def __init__(self, bans: list[dict], run, say, parent: QWidget | None = None):
        from sprigcast.app.chat_bot_window import _scroller

        super().__init__(tr("Recent Bans"), parent, width=560)
        self.add_close()
        self.run, self.say = run, say
        self.undo_buttons: list[QPushButton] = []
        if not bans:
            self.body.addWidget(_unit("No bans yet. Each one shows here with Undo."))
        else:
            inner = QWidget()
            rows = QVBoxLayout(inner)
            rows.setContentsMargins(0, 0, 8, 0)
            rows.setSpacing(8)
            for ban in bans:
                rows.addLayout(self._row(ban))
            rows.addStretch(1)
            area = _scroller(inner)
            area.setMinimumHeight(min(len(bans), 6) * 40)
            self.body.addWidget(area, 1)
        self.add_buttons(tr("Close"), cancel=None, close=True).clicked.connect(self.accept)

    def _row(self, ban: dict) -> QHBoxLayout:
        from sprigcast.app import platform_logos
        from sprigcast.app.chat_bot_window import SMALL_PILL

        line = QHBoxLayout()
        line.setSpacing(8)
        for place in ban.get("places") or [ban.get("platform", "")]:  # a bot is banned everywhere it was seen
            logo = QLabel()
            logo.setPixmap(platform_logos.tile(str(place), 20))
            logo.setStyleSheet("background: transparent;")
            logo.setToolTip(str(place).title())
            line.addWidget(logo)
        name = str(ban.get("user", ""))
        words = QLabel()
        words.setTextFormat(Qt.TextFormat.PlainText)
        words.setText(name)
        words.setStyleSheet(NAME)
        words.setToolTip(str(ban.get("text", "")))  # the line that got them banned
        line.addWidget(words)
        rule = str(ban.get("rule", ""))
        why = _unit(_mod().RULE_WORDS.get(rule, rule))
        why.setToolTip(str(ban.get("text", "")))
        line.addWidget(why, 1)
        undo = QPushButton(tr("Undo"))
        undo.setStyleSheet(theme.button_style(16, "6px 20px") + theme.CANCEL_COLORS + SMALL_PILL)
        undo.setCursor(Qt.CursorShape.PointingHandCursor)
        undo.setAutoDefault(False)
        undo.setAccessibleName(tr("Undo the ban on {name}", name=name))
        undo.clicked.connect(lambda _=False, b=ban, u=undo: self._undo(b, u))
        if ban.get("undone"):
            undo.setText(tr("Unbanned"))
            undo.setEnabled(False)
        self.undo_buttons.append(undo)
        line.addWidget(undo)
        return line

    def _undo(self, ban: dict, button: QPushButton) -> None:
        button.setEnabled(False)
        button.setText(tr("Undoing…"))
        name = str(ban.get("user", ""))

        def back(done, _error) -> None:
            if done:
                button.setText(tr("Unbanned"))
                self.say(tr("{name} is unbanned", name=name))
            else:
                button.setEnabled(True)
                button.setText(tr("Undo"))
                self.say(tr("Couldn't unban {name}. Try again from the platform's own chat.", name=name), warn=True)

        self.run(lambda: _mod().one().undo(ban.get("id")), back)
