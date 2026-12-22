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
    ("word", "Blocked Words", "Whole words or phrases you don't want in your chat", ("words",)),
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
# (user 2026-12-15 "organize it as well ... utilize spacing so it's not so cluttered", "entire mod page") the rules
# in three cards of their own, by what they catch
GROUPS = (("Bots and Sellers", ("bot", "sales")), ("Words and Links", ("word", "site", "first_link", "links")),
          ("How It's Typed", ("caps", "letters", "long", "repeat")))
LIST_NAMES = {"bot_phrases": "Spam Bot Lines", "bot_sales": "Seller's Words", "words": "Blocked Words",
              "sites": "Blocked Sites"}
LIST_TIPS = {
    "bot_phrases": "A line with any of these bans its account at once. Fancy letters, accents and spaced-out "
                   "words count too.",
    "bot_sales": "With a link or a seller name in the same line these count as a spam bot. On their own the line "
                 "is only deleted.",
    "words": "Whole words or phrases. A * at the end also catches longer words (spam* catches spammer).",
    "sites": "Links to these sites and their subdomains.",
}
RULE_GAP = 18  # between one rule and the next in a card
CARD_GAP = 14  # between cards


def _mod():
    from sprigcast.chat import automod

    return automod


def _floods():
    """Fir's follow flood watch, or None in a build without it."""
    try:
        from sprigcast.chat import follow_flood
    except ImportError:
        return None
    return follow_flood


def _words_box(height: int = 52) -> QPlainTextEdit:
    box = QPlainTextEdit()
    box.setStyleSheet(TEXT_BOX + theme.SCROLL_BARS)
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


def _tip(words: str) -> QLabel:
    label = QLabel(tr(words))
    label.setWordWrap(True)
    label.setStyleSheet(QUIET)
    return label


def _column() -> QWidget:
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    box = QVBoxLayout(holder)
    box.setContentsMargins(0, 0, 10, 0)  # the scroll bar keeps clear of the cards
    box.setSpacing(CARD_GAP)
    return holder


def _scroll(holder: QWidget):
    from sprigcast.app.chat_bot_window import _scroller

    holder.layout().addStretch(1)
    area = _scroller(holder)
    area.setStyleSheet(area.styleSheet() + theme.SCROLL_BARS)
    return area


def _unit(words: str) -> QLabel:
    label = QLabel(tr(words))
    label.setStyleSheet(QUIET)
    return label


class AutoModPage(QWidget):
    """The Auto Mod tab. `say(text, warn)` puts a note beside Done (the window's own). Two columns, each a scroll of
    cards: the rules by what they catch at the left; what happens, who's left alone, repeat offenders and Try It
    at the right. Lists open in their own pop-up (Edit List)."""

    def __init__(self, say=None, parent: QWidget | None = None, run=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        self.say = say or (lambda *_a, **_k: None)
        from sprigcast.app.rewards_window import _Runner

        self.run = run or _Runner(self)  # Undo's unban is a web call: on a worker, its answer back here
        self._filling = False
        self.switches: dict[str, Any] = {}  # rule -> its switch
        self.numbers: dict[str, Any] = {}  # number key -> its box
        self.lists: dict[str, list[str]] = {}  # list key -> its lines, as the page will keep them
        self.list_buttons: dict[str, QPushButton] = {}  # list key -> its Edit List button
        self._keep_later = QTimer(self)
        self._keep_later.setSingleShot(True)
        self._keep_later.setInterval(500)
        self._keep_later.timeout.connect(self.keep)
        self._limits = _mod().LIMITS
        rules = {r[0]: r for r in RULES if r[0] in _mod().RULES}

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        # Rules, three cards ----------------------------------------------------------------------------------
        left = _column()
        for title, keys in GROUPS:
            mine = [rules[k] for k in keys if k in rules]
            if not mine:
                continue
            frame, box = section(tt(title), 10)
            for n, (rule, name, tip, extra) in enumerate(mine):
                if n:
                    box.addSpacing(RULE_GAP - 10)
                self._rule(box, rule, name, tip, extra)
            left.layout().addWidget(frame)
        row.addWidget(_scroll(left), 6)

        # What happens ----------------------------------------------------------------------------------------
        right = _column()
        side = right.layout()
        frame, box = section(tt("Auto Mod"), 10)
        self.on = _switch_row(box, "Watch Chat", "Matched lines stay off your stream and out of plugins")
        self.on.toggled.connect(self.changed)
        box.addWidget(_tip("Matched lines stay off your stream and out of plugins."))
        places = QHBoxLayout()
        places.setSpacing(8)
        places.addWidget(_unit("Chats"))
        from sprigcast.app.chat_bot_window import PlaceChips

        self.places = PlaceChips((), on_change=self.changed)
        places.addWidget(self.places)
        places.addStretch(1)
        box.addLayout(places)
        box.addSpacing(RULE_GAP - 10)
        self.act = _switch_row(box, "Act on the Platform", "Also delete, time out or ban on Twitch, YouTube and "
                                                           "Kick (your account must be a moderator there)")
        self.act.toggled.connect(self._act_turned)
        box.addWidget(_tip("Also delete, time out or ban. Your account must be a moderator there."))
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
        self.timeout_s = _number(60, *self._limits["timeout_s"])
        self.timeout_s.valueChanged.connect(self.changed)
        line.addWidget(self.timeout_s)
        line.addWidget(_unit("s"))
        line.addStretch(1)
        box.addWidget(self.timeout_row)
        self.warning = _words_box(52)
        self.warning.setPlaceholderText(tr("What the warning says in chat"))
        self.warning.textChanged.connect(self.changed)
        box.addWidget(self.warning)
        side.addWidget(frame)

        frame, box = section(tt("Left Alone"), 10)
        box.addWidget(_tip("Your mods, VIPs and known chat bots are never touched."))
        self.trust_subs = _switch_row(box, "Trust Subscribers", "Subscribers and members are left alone, like mods "
                                                                "and VIPs always are")
        self.trust_subs.toggled.connect(self.changed)
        if "trust_regulars" in _mod().DEFAULTS:  # Root's regulars (counted by days chatted, so said that way)
            box.addSpacing(RULE_GAP - 10)
            self.regulars = _switch_row(box, "Trust Regulars", "Anyone who chatted on this many different days "
                                                               "before today is left alone")
            self.regulars.toggled.connect(self.changed)
            self.regular_row = QWidget()
            line = QHBoxLayout(self.regular_row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(6)
            spin = _number(self._limits["regular_streams"][0], *self._limits["regular_streams"])
            spin.valueChanged.connect(self.changed)
            self.numbers["regular_streams"] = spin
            line.addWidget(_unit("Chatted on"))
            line.addWidget(spin)
            line.addWidget(_unit("different days"))
            line.addStretch(1)
            box.addWidget(self.regular_row)
        side.addWidget(frame)

        frame, box = section(tt("Repeat Offenders"), 10)
        self.offender = _switch_row(box, "Time Out Repeat Offenders", "Someone matched this many times within this "
                                                                      "long is timed out")
        self.offender.toggled.connect(self.changed)
        box.addWidget(_tip("Someone caught this many times within this long is timed out."))
        self.offender_row = QWidget()
        lines = QVBoxLayout(self.offender_row)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(8)
        for parts in ((("", "offender_count", "times within"), ("", "offender_window_s", "s")),
                      (("Timed out for", "offender_timeout_s", "s"),)):  # two short lines, never too wide
            line = QHBoxLayout()
            line.setSpacing(6)
            for before, key, unit in parts:
                if before:
                    line.addWidget(_unit(before))
                spin = _number(self._limits[key][0], *self._limits[key])
                spin.valueChanged.connect(self.changed)
                self.numbers[key] = spin
                line.addWidget(spin)
                line.addWidget(_unit(unit))
            line.addStretch(1)
            lines.addLayout(line)
        box.addWidget(self.offender_row)
        side.addWidget(frame)

        if _floods() is not None:
            side.addWidget(self._flood_card())

        frame, box = section(tt("Try It"), 10)
        self.try_line = QPlainTextEdit()
        self.try_line.setStyleSheet(TEXT_BOX + theme.SCROLL_BARS)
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
        # (Laurel's list 2026-12-15: "log every ban with the message and a one-click undo") its own pop-up
        self.recent = _reveal_button()
        self.recent.setToolTip(tr("Who Auto Mod banned, why, and Undo for each"))
        self.recent.clicked.connect(self.open_bans)
        box.addWidget(self.recent, 0, Qt.AlignmentFlag.AlignLeft)
        side.addWidget(frame)
        row.addWidget(_scroll(right), 5)
        self.fill()

    # Follow Floods (Fir's chat/follow_flood.py; user 2026-12-19 "auto mod ... spam bots and mass follows") ------

    def _flood_card(self) -> QWidget:
        """Follow Floods: its own card and its own file. Watch, how many follows how fast, hold their alerts, when a
        flood ends, then the two Twitch-only steps (off by default), and the last flood seen."""
        ff = _floods()
        limits = ff.LIMITS
        self.flood_numbers: dict[str, Any] = {}
        self.flood_switches: dict[str, Any] = {}
        self._flood_look = QTimer(self)  # a flood starts, grows and ends while the page is open
        self._flood_look.setInterval(2000)
        self._flood_look.timeout.connect(lambda: self.isVisible() and self._say_floods())
        self._flood_later = QTimer(self)
        self._flood_later.setSingleShot(True)
        self._flood_later.setInterval(500)
        self._flood_later.timeout.connect(self.keep_floods)

        def spin(key: str) -> Any:
            box = _number(ff.DEFAULTS[key], *limits[key])
            box.valueChanged.connect(self.flood_changed)
            self.flood_numbers[key] = box
            return box

        def switch(key: str, name: str, tip: str) -> Any:
            sw = _switch_row(box, name, tip)
            sw.toggled.connect(self.flood_changed)
            self.flood_switches[key] = sw
            return sw

        frame, box = section(tt("Follow Floods"), 10)
        switch("enabled", "Watch for Follow Floods", "Many follows from one place in a few seconds are follow bots")
        box.addWidget(_tip("Lots of follows at once from bot accounts. Raids never count."))
        self.flood_row = QWidget()
        line = QHBoxLayout(self.flood_row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        line.addWidget(spin("count"))
        line.addWidget(_unit("follows within"))
        line.addWidget(spin("window_s"))
        line.addWidget(_unit("s"))
        line.addStretch(1)
        box.addWidget(self.flood_row)
        box.addSpacing(RULE_GAP - 10)
        switch("hold", "Hold Their Alerts", "A flood's follows get no alert, no goal count and no thank-you")
        box.addWidget(_tip("No alerts, goal counts or thank-yous for a flood's follows."))
        self.flood_quiet_row = QWidget()
        line = QHBoxLayout(self.flood_quiet_row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        line.addWidget(_unit("Over after"))
        line.addWidget(spin("quiet_s"))
        line.addWidget(_unit("s with no more"))
        line.addStretch(1)
        box.addWidget(self.flood_quiet_row)
        box.addSpacing(RULE_GAP - 10)
        switch("shield", "Shield Mode While It Lasts", "Twitch only: Shield Mode turns on when a flood starts and "
                                                       "off again when it's over (only if SprigCast turned it on)")
        box.addWidget(_tip("Twitch only. Turned off again when the flood is over."))
        box.addSpacing(RULE_GAP - 10)
        switch("remove", "Remove New Accounts", "Twitch only: blocks the flood's accounts made in the last few "
                                                "days, which takes them off your followers. Older accounts are "
                                                "left alone")
        self.flood_switches["remove"].toggled.disconnect(self.flood_changed)
        self.flood_switches["remove"].toggled.connect(self._remove_turned)
        box.addWidget(_tip("Twitch only. Blocks them, which takes them off your followers."))
        self.flood_new_row = QWidget()
        line = QHBoxLayout(self.flood_new_row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        line.addWidget(_unit("Made in the last"))
        line.addWidget(spin("new_days"))
        line.addWidget(_unit("days"))
        line.addStretch(1)
        box.addWidget(self.flood_new_row)
        self.flood_last = QLabel()
        self.flood_last.setWordWrap(True)
        self.flood_last.setStyleSheet(QUIET)
        box.addWidget(self.flood_last)
        self.fill_floods()
        return frame

    def fill_floods(self) -> None:
        s = _floods().one().get()
        self._filling = True
        try:
            for key, sw in self.flood_switches.items():
                sw.setChecked(bool(s[key]))
            for key, box in self.flood_numbers.items():
                box.setValue(int(s[key]))
        finally:
            self._filling = False
        self._show_floods()
        self._flood_look.start()

    def wanted_floods(self) -> dict[str, Any]:
        return {**{k: sw.isChecked() for k, sw in self.flood_switches.items()},
                **{k: box.value() for k, box in self.flood_numbers.items()}}

    def flood_changed(self, *_args) -> None:
        if self._filling:
            return
        self._show_floods()
        self._flood_later.start()

    def keep_floods(self) -> None:
        self._flood_later.stop()
        _floods().one().apply(self.wanted_floods())

    def _show_floods(self) -> None:
        on = self.flood_switches["enabled"].isChecked()
        for key, sw in self.flood_switches.items():
            if key != "enabled":
                sw.setEnabled(on)
        self.flood_row.setEnabled(on)
        self.flood_quiet_row.setEnabled(on)
        self.flood_new_row.setEnabled(on and self.flood_switches["remove"].isChecked())
        self._say_floods()

    def _say_floods(self) -> None:
        """The card's line: the floods going on now (why alerts are quiet), else the last one, else none yet."""
        from sprigcast.chat_bot import PLACE_NAMES

        status = {}
        try:
            status = _floods().one().status()
        except Exception:
            pass
        last = status.get("last") or {}
        going = status.get("flood") or {}
        if going:
            held = _floods().one().get().get("hold")
            self.flood_last.setText("\n".join(
                tr("Holding follows on {place} now: {count} so far" if held else "Follow flood on {place} now: {count} so far",
                   place=PLACE_NAMES.get(place, place.title()), count=flood["follows"]) for place, flood in going.items()))
        elif last.get("follows"):
            place = last.get("platform", "")
            self.flood_last.setText(tr("Last flood: {count} follows on {place}", count=last["follows"],
                                       place=PLACE_NAMES.get(place, place.title())))
        else:
            self.flood_last.setText(tr("No follow floods seen yet."))

    def _remove_turned(self, on: bool) -> None:
        """Removing blocks real accounts: asked first, like Act on the Platform."""
        if self._filling:
            return
        if on:
            from sprigcast.app.message import confirm

            if not confirm(self, "Remove new accounts?",
                           "When a follow flood starts on Twitch, SprigCast blocks its accounts made in the last "
                           "few days. That takes them off your followers. Older accounts are left alone.",
                           "Turn It On", "Not Now", danger=True, log_as="follow floods: remove new accounts"):
                sw = self.flood_switches["remove"]
                sw.blockSignals(True)
                sw.setChecked(False)
                sw.blockSignals(False)
                return
        self.flood_changed()

    def _rule(self, box: QVBoxLayout, rule: str, name: str, tip: str, extra) -> None:
        """One rule: its name and switch, what it catches, then its numbers or Edit List buttons."""
        switch = _switch_row(box, name, tip)
        switch.toggled.connect(self.changed)
        self.switches[rule] = switch
        box.addWidget(_tip(tip))
        if rule == "bot":
            self.bot_ban = _switch_row(box, "Ban Them at Once", "A spam-bot line bans its account straight away, "
                                                                "whatever a line gets otherwise")
            self.bot_ban.toggled.connect(self.changed)
        numbers = [e for e in extra if isinstance(e, tuple)]
        if numbers:
            line = QHBoxLayout()
            line.setSpacing(6)
            for key, unit in numbers:
                low, high = self._limits[key]
                spin = _number(low, low, high)
                spin.valueChanged.connect(self.changed)
                self.numbers[key] = spin
                line.addWidget(spin)
                line.addWidget(_unit(unit))
                line.addSpacing(10)
            line.addStretch(1)
            box.addLayout(line)
        for key in (e for e in extra if isinstance(e, str)):
            if key not in _mod().DEFAULTS:  # a list the backend doesn't keep yet
                continue
            # (user 2026-12-15 "do it like commands n timed action, edit list button that brings up a pop up")
            # hateful words are only ever on screen in that pop-up
            button = _reveal_button()
            button.setToolTip(tr(LIST_TIPS.get(key, "Add or take away lines")))
            button.clicked.connect(lambda _=False, k=key: self.edit_list(k))
            self.list_buttons[key] = button
            box.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)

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
            for key in self.list_buttons:
                self.lists[key] = list(s[key])
                self._name_list(key)
        finally:
            self._filling = False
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
                **{key: list(words) for key, words in self.lists.items()}}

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
                widget = self.numbers.get(key) or self.list_buttons.get(key)
                if widget is not None:
                    widget.setEnabled(rules[rule])
        self.bot_ban.setEnabled(rules["bot"])
        if hasattr(self, "regulars"):
            self.regular_row.setEnabled(self.regulars.isChecked())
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
        return {key: list(one.missing(key)) for key in self.list_buttons if key in one.settings}

    def _name_list(self, key: str) -> None:
        self.list_buttons[key].setText(tr("Edit List ({count})", count=len(self.lists.get(key, []))))

    def edit_list(self, key: str) -> None:
        """Edit List: the list in its own pop-up (ListDialog); Save keeps it at once."""
        from sprigcast.app.modal import modal

        if self._keep_later.isActive():
            self.keep()  # what's on the page first
        dialog = ListDialog(tr(LIST_NAMES.get(key, "List")), tr(LIST_TIPS.get(key, "")), self.lists.get(key, []),
                            self._missing().get(key, []), self)
        if modal(dialog):
            self.lists[key] = dialog.words()
            self._name_list(key)
            self.keep()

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


class ListDialog(CardDialog):
    """Edit List (user 2026-12-15 "a pop up that can enter the list properly"): type a line and press Enter (or
    Add; commas split several), find in a long list, × takes one away, Add Missing Defaults puts back SprigCast's
    newer default lines. Save keeps it (words()); Cancel leaves the list as it was."""

    SHOW_ROWS = 7
    ROW_H = 40

    def __init__(self, title: str, hint: str, words: list[str], missing: list[str], parent: QWidget | None = None):
        from PySide6.QtWidgets import QLineEdit

        from sprigcast.app.card import FIELD_STYLE
        from sprigcast.app.chat_bot_window import _pill, _scroller
        from sprigcast.app.sound_pickers import search_field

        super().__init__(title, parent, width=560)
        self.add_close()
        self._words = list(words)
        self._missing = [w for w in missing if w not in self._words]
        self.row_widgets: dict[str, QWidget] = {}
        if hint:
            self.body.addWidget(_tip(hint))
        line = QHBoxLayout()
        line.setSpacing(8)
        self.entry = QLineEdit()
        self.entry.setStyleSheet(FIELD_STYLE)
        self.entry.setFixedHeight(36)
        self.entry.setMaxLength(400)
        self.entry.setPlaceholderText(tr("Type a line, then press Enter"))
        self.entry.returnPressed.connect(self.add_typed)
        line.addWidget(self.entry, 1)
        self.add = _pill("Add", theme.SAVE_COLORS, "Add it to the list (commas split several)", small=True)
        self.add.clicked.connect(self.add_typed)
        line.addWidget(self.add)
        self.body.addLayout(line)
        self.find = search_field("Find in the list")
        self.find.textChanged.connect(self._filter)
        self.body.addWidget(self.find)
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        self.rows = QVBoxLayout(holder)
        self.rows.setContentsMargins(0, 0, 10, 0)
        self.rows.setSpacing(6)
        self.area = _scroller(holder)
        self.area.setStyleSheet(self.area.styleSheet() + theme.SCROLL_BARS)
        self.area.setFixedHeight(self.SHOW_ROWS * self.ROW_H)
        self.body.addWidget(self.area)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.count = _unit("")
        foot.addWidget(self.count, 1)
        self.defaults = _reveal_button()
        self.defaults.setToolTip(tr("Puts back SprigCast's newest default lines this list doesn't have yet. "
                                    "Your own lines stay."))
        self.defaults.clicked.connect(self.add_defaults)
        foot.addWidget(self.defaults)
        self.body.addLayout(foot)
        self.save = self.add_buttons(tr("Save"))
        self._fill()
        self.entry.setFocus()

    def words(self) -> list[str]:
        return list(self._words)

    def add_typed(self) -> None:
        from sprigcast.chat import word_filter

        new = [w for w in word_filter.parse(self.entry.text()) if w not in self._words]
        self.entry.clear()
        if new:
            self._words.extend(new)
            self._missing = [w for w in self._missing if w not in new]
            self.find.clear()
            self._fill()
            bar = self.area.verticalScrollBar()
            QTimer.singleShot(0, bar, lambda: bar.setValue(bar.maximum()))  # once the new row is laid out
        self.entry.setFocus()

    def add_defaults(self) -> None:
        self._words.extend(w for w in self._missing if w not in self._words)
        self._missing = []
        self._fill()

    def take(self, word: str) -> None:
        if word in self._words:
            self._words.remove(word)
            self._fill()

    def _fill(self) -> None:
        from sprigcast.app.chat_bot_window import _remove_pill

        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)
                item.widget().deleteLater()
        self.row_widgets = {}
        for word in self._words:
            row = QWidget()
            row.setObjectName("listRow")
            row.setFixedHeight(self.ROW_H - 6)
            row.setStyleSheet(f"#listRow {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                              " border-radius: 10px; }")
            line = QHBoxLayout(row)
            line.setContentsMargins(12, 0, 6, 0)
            line.setSpacing(8)
            words = QLabel()
            words.setTextFormat(Qt.TextFormat.PlainText)
            words.setText(word)
            words.setToolTip(word)
            words.setStyleSheet(NAME)
            line.addWidget(words, 1)
            gone = _remove_pill("×", small=True)
            gone.setStyleSheet(gone.styleSheet() + "QPushButton { padding: 0px 10px; border-radius: 12px;"
                                                   " min-height: 24px; max-height: 24px; font-size: 15px; }")
            gone.setToolTip(tr("Take it off the list"))
            gone.setAccessibleName(tr("Take {word} off the list", word=word))
            gone.clicked.connect(lambda _=False, w=word: self.take(w))
            line.addWidget(gone)
            self.rows.addWidget(row)
            self.row_widgets[word] = row
        if not self._words:
            self.rows.addWidget(_unit("Nothing on the list yet."))
        self.rows.addStretch(1)
        self.count.setText(tr("{count} on the list", count=len(self._words)))
        self.defaults.setText(tr("Add Missing Defaults ({count})", count=len(self._missing)))
        self.defaults.setVisible(bool(self._missing))
        self.find.setVisible(len(self._words) > self.SHOW_ROWS)
        self._filter()

    def _filter(self, *_args) -> None:
        look = self.find.text().strip().lower()
        for word, row in self.row_widgets.items():
            row.setVisible(not look or look in word)
