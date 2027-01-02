"""Tools → Chat Bot (user 2026-12-08, layout sheet 176): SprigCast's own small chat bot in one V1 window.

Seven pages under pill tabs, as Rewards: Bot Account (a second sign-in for the bot on Twitch, YouTube and Kick), Commands (a list and the
picked one's editor, made here only: chat never makes or changes commands), Timed Actions (messages sent while
live), Points, Leaderboards and Ignore List (user 2026-12-08, mockup "Ignore List": one list every plugin that reads
chat or events leaves out; the list itself is sprigcast/ignored.py, Root) and Auto Mod (user 2026-12-13, app/automod_page.py on Root's chat/automod.py). Done alone at the bottom. The bot itself is sprigcast/chat_bot.py (Root); this file
only shows and changes its settings. Sign-in calls run on a worker thread; nothing else runs on a timer.
"""

from __future__ import annotations

import logging
import re
import threading
from types import SimpleNamespace
from typing import Any, Callable

from PySide6.QtCore import QEvent, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.card import FIELD_STYLE, PRIMARY_PILL, CardDialog, combo, screen_room, section
from sprigcast.app.leaf_pops import _number, field_label
from sprigcast.app.live_stage import Switch
from sprigcast.app.media_dialog import Choice
from sprigcast.app.rewards_window import TEXT_BOX, _counted, _Runner, _switch_row, _tile_button
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

THANKS_NAMES = {"follow": "Follow", "sub": "Sub", "resub": "Resub", "gift": "Gift Subs", "raid": "Raid",
                "cheer": "Cheer"}

PAGES = (("account", "Bot Account"), ("commands", "Commands"), ("timed", "Timed Actions"), ("sap", "Sap"),
         ("points", "Points"), ("games", "Games"), ("quotes", "Quotes"), ("levels", "Levels"), ("walkons", "Walk-Ons"),
         ("leaders", "Leaderboards"), ("ignore", "Ignore List"), ("unfollows", "Unfollows"), ("automod", "Auto Mod"))
PLACES = (("twitch", "Twitch"), ("kick", "Kick"), ("youtube", "YouTube"))
BOT_PLACES = (("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"))  # A-Z after Twitch, as Settings
# The Ignore List's place pick: All first (a name for every place), then the places as the other tabs list them
IGNORE_PLACES = (("", "All"), *PLACES)
# (user 2026-12-20) the tabs' two rows: the bot itself, then the viewers' side, the second set in by TAB_OFFSET
TAB_ROWS = (("account", "commands", "timed", "sap", "automod", "ignore"),
            ("points", "games", "quotes", "levels", "walkons", "leaders", "unfollows"))
TAB_OFFSET = 28
BOX_ROW_H = 34  # a number box's row (the Titles list)
WALK_NAME_W, WALK_PLACE_W = 150, 128  # a walk-on row: "suraruisuh" whole, "Any Place" with its logo room
LEVEL_TABS = (("shared", "Shared"), ("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"))
# (user 2026-12-20) a command's editor tabs: what it says, who can use it, its waits and cost, what else it does
# (user 2026-12-16) commands and timed messages can answer in TikTok chat too, through TikFinity: its logo is offered
# always, and only takes a click while Tools → TikFinity sends TikTok chat (tiktok_ready). Points stay PLACES.
def _say_places():
    from sprigcast.chat import tikfinity

    return (*PLACES, ("tiktok", "TikTok")) if tikfinity.SUPPORTED else PLACES  # TikFinity: Windows only


SAY_PLACES = _say_places()


def _start() -> list[str]:
    from sprigcast.app import shown_places

    return shown_places.start()


def _point_places():
    """Where points are given: TikTok too where TikFinity works (Windows), off until picked."""
    from sprigcast.chat import tikfinity

    return (*PLACES, ("tiktok", "TikTok")) if tikfinity.SUPPORTED else PLACES


def _tiktok_points_on() -> bool:
    """Tools › TikFinity is on, so TikTok chat earns points (chat_bot.owners() holds "tiktok" only then)."""
    try:
        return "tiktok" in _bot().owners()
    except Exception:  # noqa: BLE001 (no chat bot yet: greyed)
        return False


def tiktok_waiting() -> bool:
    """Sending is on, but TikFinity hasn't linked yet (it does with the first chat or alert of a LIVE)."""
    from sprigcast.chat import tikfinity_send

    return tikfinity_send.STATUS[0] != "connected"


_READY: list = [-1e9, False]  # (when read, the answer): read once per window build, not once per row of chips
READY_KEPT_S = 2.0


def tiktok_ready() -> bool:
    """Send TikTok Chat is on. Two settings reads, kept READY_KEPT_S: each command and timed message builds its own
    logos, and on Windows each settings read is a registry read (build 18: 471 ms opening the Chat Bot)."""
    import time

    from sprigcast.chat import tikfinity_send

    now = time.monotonic()
    if now - _READY[0] >= READY_KEPT_S:
        try:
            _READY[1] = tikfinity_send.ready()
        except Exception:  # noqa: BLE001 (no settings yet: locked)
            _READY[1] = False
        _READY[0] = now
    return _READY[1]
# What leaves ignored accounts out (the mockup's Used By card): plugin names as the store shows them, A-Z
IGNORE_USERS = ("Alerts", "Chat Bot Points", "Chat on Stream", "Chat Walkers", "Critter Catch", "Emote Wall",
                "Fan Crown", "First Five", "Punishments", "Roll Call", "Text to Speech", "Word Count")
TAG_CSS = (f"color: {theme.LABEL}; background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 9px;"
           " padding: 1px 8px; font-size: 11px; font-weight: 900; letter-spacing: 1px;")
WHO = (("everyone", "Everyone"), ("subscribers", "Subscribers"), ("vips", "VIPs"), ("moderators", "Moderators"))
WHERE = (("start", "At the Start"), ("anywhere", "Anywhere"), ("exact", "Whole Line"))
SEND_AS = (("bot", "Bot"), ("main", "You"))
# Also Does that act on something of yours (chat_bot.TARGET_KINDS): picked from your garden by name
TARGET_PICKS = (("sound", "Play a Sound…"), ("card", "Show a Card…"), ("bloom", "Switch Bloom…"),
                ("filter", "Turn On a Filter…"))
TARGET_SAYS = {"sound": "Play {name}", "card": "Show {name}", "bloom": "Switch to {name}", "filter": "Turn On {name}"}
TARGET_NONE = {"sound": "No sound files in your garden yet. Add a sound or video sprig first.",
               "card": "Nothing in your garden to show yet.", "bloom": "No blooms yet.",
               "filter": "No filters in your garden yet. Add one to a sprig first (its Filters)."}
FILTER_SPLIT = " / "  # (Fir PR 2091) a filter item's target: "<source> / <filter>", as chat_actions.FILTER_SPLIT
LIST_W, EDIT_W = 470, 470
# The window around the two columns: the card's shadow (2 x 20), the scroll area's bar and edge (24) and the body's
# margins (24 + 20). (user 2026-12-17, Games tab picture: "make sure this does not clip") it used to count 56, so
# every tab's cards and the tab row ran 52 px past the window's edge.
FRAME_W = 2 * 20 + 24 + 24 + 20
WIDTH = LIST_W + EDIT_W + 16 + FRAME_W
# (U1 size check, 1024x768: the window met the screen's edge and its body showed 960 px of 1000) on a narrow
# screen the list gives up 44 px (its rows' columns sit closer: CommandRow.cols) and the editor 48, so the window
# stays 972 wide and its body fits inside
SNUG_W = 426
SNUG_EDIT_W = 420  # (es/fr at 1024x768: 422 left the Commands page 1 px wider than the window shows)


def _widths(parent: QWidget | None) -> tuple[int, int]:
    page_room = getattr(parent, "page_room", None)
    if callable(page_room) and page_room() < LIST_W + EDIT_W + 16:  # (the Chat window's page beside its full rail)
        return SNUG_W, SNUG_EDIT_W
    room = screen_room(parent)
    # (One Chat) inside the Chat window its rail takes HOST_SIDE px of the screen's width too
    if room is not None and room.width() - getattr(parent, "HOST_SIDE", 0) < WIDTH + 2 * 24:
        return SNUG_W, SNUG_EDIT_W
    return LIST_W, EDIT_W
NOTE_CSS = "background: transparent; font-weight: 700;"
REFUSED_CHECK_MS = 5000  # how often an open window looks for a place that turned the last line down (a dict read)


def refused_words(refused: dict | None) -> str:
    """"Kick refused the last one: Kick doesn't take links from the bot here." One line a place (Fir's
    chat_bot.refusals(); cleared once a line goes through there)."""
    names = dict(SAY_PLACES)
    return "\n".join(tr("{place} refused the last one: {why}", place=names.get(p, p.title()), why=str(why).strip())
                     for p, why in sorted((refused or {}).items()))


def _refused_note() -> QLabel:
    note = QLabel()
    note.setObjectName("refusedNote")
    note.setStyleSheet(NOTE_CSS + f"color: {theme.WARN}; font-size: 12px;")
    note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # never widens its list
    note.hide()
    return note


def _bot_refusals() -> dict:
    """chat_bot.refusals(), or {} on a SprigCast whose chat bot doesn't keep them yet."""
    try:
        return dict(getattr(_bot(), "refusals", dict)() or {})
    except Exception:  # noqa: BLE001 - a note never gets in the way
        return {}
QUIET = f"color: {theme.LABEL}; font-size: 12px; font-weight: 700; background: transparent;"
NAME_CSS = f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;"
SMALL_PILL = ("QPushButton { border-radius: 16px; padding: 6px 20px; font-size: 14px; font-weight: 800;"
              " min-height: 18px; }")


# (Petal, build 16 review row 21) the fill-ins in six short menus: one long list was 1,336 px wide at 1024x768
FILL_GROUPS = (
    ("Viewer", ("{user}", "{target}", "{args}", "{1}", "{points}", "{followage}", "{targetgame}", "{platform}",
                "{streak}", "{join}")),
    ("Stream", ("{commands}", "{uptime}", "{game}", "{title}", "{viewers}", "{channel}", "{place}", "{bloom}",
                "{recording}", "{time}", "{raffle}")),
    ("Counters", ("{count}", "{deaths}", "{count:name}", "{math:2+2}")),
    ("Quotes", ("{quote}", "{addquote}", "{editquote}", "{subquote}")),
    ("Random", ("{randomuser}", "{random:1-100}", "{random:1-12:keep}", "{pick:yes|no|maybe}", "{fact}")),
    ("Sap", ("{sap:name.field}", "{sap:https://...}")),
)
_FILL_SAID: set = set()


def fill_groups(fills=None) -> list[tuple[str, list[tuple[str, str]]]]:
    """FILL_GROUPS filled with chat_bot.FILLS' words; a fill-in no group names goes in Stream's (and the log says)."""
    fills = list(_bot().FILLS if fills is None else fills)
    about = dict(fills)
    placed = {text for _name, texts in FILL_GROUPS for text in texts}
    groups = [(name, [(t, about[t]) for t in texts if t in about]) for name, texts in FILL_GROUPS]
    loose = [(t, a) for t, a in fills if t not in placed]
    if loose:
        groups[1][1].extend(loose)
        new = {t for t, _a in loose} - _FILL_SAID
        if new:
            _FILL_SAID.update(new)
            log.warning("chat bot: fill-ins in no group of the menu (put in Stream): %s", ", ".join(sorted(new)))
    return [(name, items) for name, items in groups if items]


def _fill_menu(button: QPushButton, put) -> None:
    """(user 2026-12-13 "it will also need variables") the bot's fill-ins (chat_bot.FILLS) in a menu on `button`, a
    short menu per kind: picking one puts it in at the cursor (put(text))."""
    from sprigcast.app.menu_look import V1Menu

    menu = V1Menu("", button)
    menu.setProperty("menuPlain", True)  # a list of names: no job tiles
    for name, items in fill_groups():
        inner = V1Menu(tt(name), menu)
        inner.setProperty("menuPlain", True)
        for text, about in items:
            action = inner.addAction(f"{text}    {tr(about)}")
            action.triggered.connect(lambda _c=False, t=text: put(t))
        menu.addMenu(inner)
    button.setMenu(menu)


def fill_button(put, small: bool = False) -> QPushButton:
    """Add a Fill-in (a small pill; small: just "{ }" for a timed message's row)."""
    button = QPushButton("{ }" if small else tt("Add a Fill-in"))
    button.setStyleSheet(theme.button_style(14, "6px 14px") + SMALL_PILL
                         + ("QPushButton { padding: 4px 10px; } QPushButton::menu-indicator { width: 0; }" if small
                            else "QPushButton::menu-indicator { width: 0; }"))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.setToolTip(tr("Put in a fill-in: who used it, the name after the command, your commands, a random number…"))
    button.setAccessibleName(tr("Add a Fill-in"))
    _fill_menu(button, put)
    return button


# Test: what a fill-in shows that's only known live, or only asked of the web as the reply goes out
TEST_SAMPLES = {"title": "Cozy games and chill", "game": "Stardew Valley", "viewers": "42", "targetgame": "Celeste",
                "followage": "1 year, 2 months"}


def place_note(text: str, place: str) -> tuple[str, bool]:
    """A place's count under its limit: ("393 / 200 · 2 messages", over the limit)."""
    bot = _bot()
    limit, parts = bot.CHAT_LIMITS.get(place, 500), len(bot.parts_for(text, place)) if text else 0
    words = f"{len(text)} / {limit}"
    if parts > 1:
        words += " · " + tr("{count} messages", count=parts)
    return words, len(text) > limit


def sample_fill(template: str, place: str, name: str = "command", count: int = 1) -> str:
    """A reply as if Moplet typed "!name Fern" on `place`, with samples for what's only known live (Test)."""
    from sprigcast.chat import ChatMessage

    bot = _bot()
    template = re.sub(r"\{randomuser\}", "Moss", template, flags=re.IGNORECASE)  # who chatted: not known here
    try:
        signed_in = bool(bot._channel(place))
    except Exception:  # noqa: BLE001
        signed_in = False
    if not signed_in:
        template = re.sub(r"\{channel\}", tr("YourChannel"), template, flags=re.IGNORECASE)
    for key, sample in TEST_SAMPLES.items():  # asked of the web as it goes out, or not read yet (not live)
        if key in ("targetgame", "followage") or not bot._info(place, key):
            template = re.sub(r"\{" + key + r"\}", tr(sample), template, flags=re.IGNORECASE)
    # a preview: nothing is saved, joined or drawn ({addquote}, {join}, {raffle} run for real in fill())
    return bot.dry_fill(template, ChatMessage(platform=place, user="Moplet", text=f"!{name} Fern"), ["Fern"], count)


class RepliesDialog(CardDialog):
    """(user 2026-12-13 "a pop up that shows each platform with its character limit, and fill them in
    separately") one box per place the command (or timed message) is on, each with its limit, the fill-ins and
    what viewers there will see. A box left empty says the first place's words."""

    BOX_H = 84

    def __init__(self, parent: QWidget | None, texts: dict[str, str], places, name: str = "", timed: bool = False,
                 group: str = "", groups=()):
        heading = tr("Timed Message") if timed else (tr("Replies for !{name}", name=name) if name
                                                       else tr("Replies"))
        super().__init__(heading, parent, width=640)
        self.name, self.timed = name or "command", timed
        on = [p for p, _ in SAY_PLACES if p in (places or ())] or ["twitch"]
        self.places = on
        hint = QLabel(tr("Each place gets its own message, under its own limit. A longer one goes out in pieces. "
                         "Leave a box empty to send the first place's words there."))
        hint.setWordWrap(True)
        hint.setStyleSheet(NOTE_CSS + f"color: {theme.LABEL};")
        self.body.addWidget(hint)
        self.group = None
        if timed:  # (user 2026-12-13 "do the same for timed actions organize them by type")
            self.group = _group_box(groups)
            self.group.clear()
            self.group.addItems(sorted({g for g in groups if g}, key=str.lower))
            self.group.lineEdit().setPlaceholderText(tr("My Messages"))
            self.group.setEditText(group)
            pick = QHBoxLayout()
            pick.addLayout(_column("Group", self.group, fill=True), 1)
            pick.addStretch(1)
            self.body.addLayout(pick)
        self.boxes: dict[str, QPlainTextEdit] = {}
        self.counts: dict[str, QLabel] = {}
        self.previews: dict[str, QLabel] = {}
        for place in on:
            self._place_box(place, texts.get(place, ""))
        self.go_flat(("reply", "teal"))  # (0.8 flat, Hemlock 12-25)
        self.done_button = self.add_buttons("Save")
        self._refresh()

    def _place_box(self, place: str, text: str) -> None:
        frame, box = section("", 8)
        head = QHBoxLayout()
        head.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(platform_logos.tile(place, 22))
        logo.setStyleSheet("background: transparent;")
        head.addWidget(logo)
        name = QLabel(tr(dict(SAY_PLACES)[place]))
        name.setStyleSheet(NAME_CSS)
        head.addWidget(name)
        head.addStretch(1)
        count = QLabel()
        head.addWidget(count)
        box.addLayout(head)
        edit = QPlainTextEdit(text)
        edit.setStyleSheet(TEXT_BOX + theme.SCROLL_BARS)
        edit.setFixedHeight(self.BOX_H)
        edit.setAccessibleName(tr("{place} reply", place=tr(dict(SAY_PLACES)[place])))
        edit.textChanged.connect(self._refresh)
        box.addWidget(edit)
        tools = QHBoxLayout()
        tools.setSpacing(8)

        def put(fill_in: str, edit=edit) -> None:
            edit.insertPlainText(fill_in)
            edit.setFocus()

        tools.addWidget(fill_button(put))
        from sprigcast.app import sap_page

        owner = self.parent()
        tools.addWidget(sap_page.insert_button(lambda: list(getattr(owner, "data", {}).get("saps") or []), put,
                                               add=getattr(getattr(owner, "sap_page", None), "add_sap", None)))
        copy = sap_page.plain_pill("Copy to Others", "Put these words in every other place's box")
        copy.clicked.connect(lambda _c=False, p=place: self.copy_from(p))
        copy.setVisible(len(self.places) > 1)
        tools.addWidget(copy)
        tools.addStretch(1)
        box.addLayout(tools)
        preview = QLabel()
        preview.setWordWrap(True)
        preview.setTextFormat(Qt.TextFormat.PlainText)
        preview.setStyleSheet(f"color: {theme.TEXT}; background: {theme.SELECT_BG}; border-radius: 10px;"
                              " padding: 6px 10px; font-weight: 700;")
        preview.setToolTip(tr("What viewers there see, as if Moplet typed it with a name after it"))
        box.addWidget(preview)
        if place == "kick":
            # (Fir, owner's build 19 log: Kick refused 7 of 8 timed messages for their links) said beside the box
            self.kick_note = QLabel()
            self.kick_note.setWordWrap(True)
            self.kick_note.setStyleSheet(NOTE_CSS + f"color: {theme.WARN};")
            self.kick_note.hide()
            box.addWidget(self.kick_note)
        self.body.addWidget(frame)
        self.boxes[place], self.counts[place], self.previews[place] = edit, count, preview

    def group_name(self) -> str:
        return self.group.currentText().strip()[:_bot().GROUP_MAX] if self.group is not None else ""

    def copy_from(self, place: str) -> None:
        words = self.boxes[place].toPlainText()
        for other, edit in self.boxes.items():
            if other != place:
                edit.setPlainText(words)

    def texts(self) -> dict[str, str]:
        """Each place's own words, as typed (empty ones left out)."""
        return {p: e.toPlainText().strip()[:_bot().REPLY_MAX] for p, e in self.boxes.items()
                if e.toPlainText().strip()}

    def _refresh(self) -> None:
        typed = self.texts()
        first = next(iter(typed.values()), "")
        first_place = next(iter(typed), "")
        for place, edit in self.boxes.items():
            own = edit.toPlainText().strip()
            edit.setPlaceholderText(tr("Empty: sends the same as {place}", place=tr(dict(SAY_PLACES)[first_place]))
                                    if first and not own else tr("Join us on Discord: …"))
            words = own or first
            note, over = place_note(words, place)
            self.counts[place].setText(note)
            self.counts[place].setStyleSheet(QUIET.replace(theme.LABEL, theme.WARN) if over else QUIET)
            preview = self.previews[place]
            if not words:
                preview.setText(tr("Nothing to send yet."))
                continue
            try:
                filled = (_bot().fill_words(words, place) if self.timed
                          else sample_fill(words, place, self.name))
            except Exception as exc:  # noqa: BLE001 (shown in the box)
                preview.setText(str(exc))
                continue
            if place == "kick":
                filled = self._kick_view(filled, own_words=bool(own))
            parts = _bot().parts_for(filled, place)
            preview.setText("\n".join(f"{n}. {part}" for n, part in enumerate(parts, 1)) if len(parts) > 1
                            else filled)
        self.done_button.setEnabled(bool(first))

    def _kick_view(self, filled: str, own_words: bool) -> str:
        """What Kick gets: without its links when the bot isn't a Kick moderator, with a note that says so."""
        note = getattr(self, "kick_note", None)
        safe = kick_without_links(filled)
        if note is None:
            return filled
        if safe == filled:
            note.hide()
            return filled
        note.setText(tr("Kick doesn't let a bot that isn't a moderator post links, so Kick gets this without the "
                        "link. Make the bot a Kick moderator to keep it.") if own_words else
                     tr("Kick doesn't let a bot that isn't a moderator post links, so Kick gets this without the "
                        "link. Add Kick wording, or make the bot a Kick moderator."))
        note.show()
        return safe or filled


def kick_without_links(text: str) -> str:
    """The line as Kick takes it from a bot that isn't a moderator (chat.moderation.kick_safe, Fir's PR 2041); the
    line as it is until that's in."""
    from sprigcast.chat import moderation

    safe = getattr(moderation, "kick_safe", None)
    return safe(text, {"links"}) if safe is not None else text


def split_texts(texts: dict[str, str], places) -> tuple[str, dict[str, str]]:
    """The pop-up's boxes as kept: (the shared words, each place's own where they differ)."""
    on = [p for p, _ in SAY_PLACES if p in (places or ())] or ["twitch"]
    first = next((texts[p] for p in on if texts.get(p)), "")
    own = {p: texts[p] for p in on if texts.get(p) and texts[p] != first}
    return first, own


def summary_text(shared: str, own: dict[str, str], places) -> list[tuple[str, str, bool]]:
    """(place, its count, over) for the page's line under Replies."""
    return [(p, *place_note(own.get(p) or shared, p)) for p, _ in SAY_PLACES if p in (places or ())]


FOLDED_KEY = "chat_bot/folded_{what}"  # QSettings: the groups you folded shut, per list (commands / timed)


def _folded(what: str) -> set[str]:
    from PySide6.QtCore import QSettings

    value = QSettings().value(FOLDED_KEY.format(what=what), [])
    return set([value] if isinstance(value, str) else value or [])


def _keep_folded(what: str, groups: set[str]) -> None:
    from PySide6.QtCore import QSettings

    QSettings().setValue(FOLDED_KEY.format(what=what), sorted(groups))


class GroupHeader(QPushButton):
    """(user 2026-12-13 "ability to minimize and maximize type") a group's name over its rows: a click folds the
    group shut or opens it again, and the window remembers which are shut."""

    def __init__(self, name: str, count: int, folded: bool, on_toggle: Callable[[bool], None]):
        super().__init__()
        self.folded = folded
        self._on_toggle = on_toggle
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.setFixedHeight(30)
        self.setAccessibleName(tr("{group}, {count} in it", group=name, count=count))
        self.setStyleSheet("QPushButton { background: transparent; border: none; text-align: left;"
                           f" padding: 0 4px; color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: 800; }}"
                           f"QPushButton:hover {{ color: {theme.ACCENT}; }}"
                           f"QPushButton:focus {{ color: {theme.ACCENT}; }}")
        self.setText(f"{name}  ·  {count}")  # (Petal, One Chat) Title Case as the folder is named, as in search and menus
        self.setIconSize(QSize(16, 16))
        self._show()
        self.clicked.connect(self._toggle)

    def _show(self) -> None:
        from PySide6.QtGui import QPixmap, QTransform

        from sprigcast.app import icons

        picture = icons.icon("chevron-down", theme.LABEL, 16).pixmap(16, 16)
        if self.folded:
            picture = QPixmap(picture.transformed(QTransform().rotate(-90)))
        self.setIcon(QIcon(picture))
        self.setToolTip(tr("Open this group") if self.folded else tr("Fold this group shut"))

    def _toggle(self) -> None:
        self.folded = not self.folded
        self._show()
        self._on_toggle(self.folded)


def _group_box(groups):
    """A group picker you can also type a new group into."""
    box = combo(10)
    box.setEditable(True)
    box.lineEdit().setMaxLength(_bot().GROUP_MAX)
    box.lineEdit().setPlaceholderText(tr(_bot().NO_GROUP))
    box.addItems(sorted({g for g in groups if g} | {"Fun", "Chat Basics", "Mod Tools"}, key=str.lower))
    box.setCurrentIndex(-1)
    box.setToolTip(tr("The group it's listed under. Type a new name to start a group."))
    return box


def _cancelled(error: Exception) -> bool:
    """A browser sign-in stopped by Cancel (or by closing the window): nothing to say."""
    from sprigcast.output import service_signin

    return isinstance(error, service_signin.Cancelled)


def _bot():
    from sprigcast import chat_bot

    return chat_bot


def _pill(words: str, colours: str, tip: str = "", small: bool = False) -> QPushButton:
    button = QPushButton(tt(words))
    button.setStyleSheet(PRIMARY_PILL + colours + (SMALL_PILL if small else ""))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    if tip:
        button.setToolTip(tr(tip))
    return button


def _remove_pill(words: str, small: bool = False) -> QPushButton:
    button = QPushButton(tt(words))
    from sprigcast.app.card import PILL_SHAPE

    button.setStyleSheet(theme.REMOVE_PILL + (SMALL_PILL if small else PILL_SHAPE))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    return button


def _unit(words: str) -> QLabel:
    label = QLabel(tr(words))
    label.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
    return label


def _line(placeholder: str = "", width: int | None = None) -> QLineEdit:
    edit = QLineEdit()
    edit.setStyleSheet(FIELD_STYLE)
    edit.setFixedHeight(36)
    edit.setPlaceholderText(tr(placeholder))
    if width:
        edit.setFixedWidth(width)
    return edit


def _answer_as() -> str:
    """A new command's or timed message's Answer As (user 2026-12-19 "if its signed in uses the bot account", "no
    only if its signed out" for your own): Bot while a bot account is signed in on any place, else You."""
    bot = _bot()
    return "bot" if any(bot.bot_account(p) for p, _label in BOT_PLACES) else "main"


def _column(label: str, *widgets, unit: str = "", fill: bool = False) -> QVBoxLayout:
    """A field's name over its box (and a unit beside the box)."""
    col = QVBoxLayout()
    col.setSpacing(6)
    col.addWidget(field_label(label))
    row = QHBoxLayout()
    row.setSpacing(6)
    for widget in widgets:
        row.addWidget(widget)
    if unit:
        row.addWidget(_unit(unit))
    if not fill:
        row.addStretch(1)
    col.addLayout(row)
    return col


def _wrap_name(col: QVBoxLayout) -> QVBoxLayout:
    """A _column whose name goes onto two lines when its row is tight, its box level with the boxes beside it (the
    command editor is a fixed-width pane: in French "Attente des phrases" and "Aussi" ran past its edge, Poppy 12-27)."""
    col.itemAt(0).widget().setWordWrap(True)
    col.insertStretch(0, 1)
    return col


def _form(rows) -> QGridLayout:
    """(user 2026-12-20 "tidy up the settings") short settings as one line each: the name, its box, its unit."""
    grid = QGridLayout()
    grid.setHorizontalSpacing(8)
    grid.setVerticalSpacing(8)
    for r, (label, box, unit) in enumerate(rows):
        grid.addWidget(field_label(label), r, 0)
        grid.addWidget(box, r, 1)
        if unit:
            grid.addWidget(_unit(unit), r, 2)
    grid.setColumnStretch(3, 1)
    return grid


POINTS_WRAP = 90  # Points' names and units longer than this go onto two lines, so the page is never the Chat
# window's widest (Windows 1280x800 cut it at 879 px)


def _wrap_at(label: QLabel, most: int) -> QLabel:
    """A label that goes onto two lines rather than run wider than `most` px."""
    if label.sizeHint().width() > most:
        label.setWordWrap(True)
        label.setFixedWidth(most)
    return label


def _snug_form(rows, most: int = 0) -> QGridLayout:
    """Like _form, but each unit sits right after its own box (boxes of different widths share one column).
    most: on a narrow screen names and units longer than this go onto two lines."""
    grid = QGridLayout()
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(8)
    for r, (label, box, unit) in enumerate(rows):
        name = field_label(label)
        grid.addWidget(_wrap_at(name, most) if most else name, r, 0)
        line = QHBoxLayout()
        line.setSpacing(6)
        line.addWidget(box)
        if unit:
            words = _unit(unit)
            line.addWidget(_wrap_at(words, most) if most else words)
        line.addStretch(1)
        grid.addLayout(line, r, 1)
    grid.setColumnStretch(1, 1)
    return grid


class PlaceChips(QWidget):
    """Twitch, Kick, YouTube and TikTok as logo tiles, each on (its colour tile) or off (the same tile in grey).
    (user 2026-12-17 "please go over everything that uses platform icons and fix them") one size and one on / off
    look for all four, TikTok a real tile, never squashed by a narrow row."""

    def __init__(self, picked=None, on_change: Callable[[], None] | None = None, size: int = 24):
        super().__init__()
        from sprigcast.app import shown_places

        picked = shown_places.start() if picked is None else picked
        self.setStyleSheet("background: transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.chips: dict[str, QPushButton] = {}
        box = size + 4  # the content box: the tile with 2 px either side; the 2 px focus edge makes size + 8
        for place, name in SAY_PLACES:
            chip = QPushButton()
            chip.setCheckable(True)
            chip.setIcon(platform_logos.toggle_icon(place, size))
            chip.setIconSize(QSize(size, size))
            chip.setFixedSize(size + 8, size + 8)
            chip.setAccessibleName(tr(name))
            chip.setAutoDefault(False)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            # (user 2026-12-16 "show only the icon not the black box behind it") the tile alone. Its own min size
            # in the sheet: min-*: 0 undid setFixedSize once polished, and a narrow row squashed the tiles (12-17).
            chip.setStyleSheet(
                "QPushButton { background: transparent; border: 2px solid transparent; border-radius: 8px;"
                f" padding: 0; min-height: {box}px; min-width: {box}px; max-height: {box}px; max-width: {box}px; }}"
                f"QPushButton:focus {{ border-color: {theme.ACCENT}; }}")
            chip.toggled.connect(lambda _on, c=chip, n=name: self._shade(c, n))
            if on_change is not None:
                chip.toggled.connect(lambda _on: on_change())
            row.addWidget(chip)
            self.chips[place] = chip
            chip.setProperty("place_name", name)
            if place == "tiktok" and not tiktok_ready():  # locked until linked, but kept if it was picked before
                chip.setEnabled(False)
        self.set_places(picked)
        shown_places.show_mine(self.chips)  # (user 12-30) only the places you're signed in to; the rest stay as saved
        self.setMinimumWidth(row.minimumSize().width())  # never narrower than its tiles

    def _shade(self, chip: QPushButton, name: str | None = None) -> None:
        """The tooltip says on or off (the icon already shows it: colour on, grey off)."""
        name = tr(name or chip.property("place_name") or "")
        if not chip.isEnabled():
            chip.setToolTip(tr("TikTok: turn on Send TikTok Chat in Tools › Chat › TikFinity first"))
        elif chip.property("place_name") == "TikTok" and tiktok_waiting():
            chip.setToolTip(tr("TikTok: TikFinity links with the first TikTok chat or alert of your LIVE. "
                               "Off-air, click Test Connection in TikFinity's Streamer.bot setup."))
        else:
            chip.setToolTip(tr("{place}: on", place=name) if chip.isChecked() else tr("{place}: off", place=name))

    def set_places(self, places) -> None:
        for place, chip in self.chips.items():
            chip.blockSignals(True)
            chip.setChecked(place in (places or ()))
            chip.blockSignals(False)
            self._shade(chip)

    def places(self) -> list[str]:
        return [p for p, chip in self.chips.items() if chip.isChecked()]


def _badges(places, styled: bool = True) -> QWidget:
    """The places a command or message goes to, as small logo tiles (read only). styled False: the list's one sheet
    (ROWS_STYLE) gives the clear background, so no sheet per tile."""
    holder = QWidget()
    if styled:
        holder.setStyleSheet("background: transparent;")
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(4)
    for place, name in SAY_PLACES:
        if place in places:
            mark = QLabel()
            mark.setPixmap(platform_logos.tile(place, 18))
            mark.setToolTip(tr(name))
            if styled:
                mark.setStyleSheet("background: transparent;")
            row.addWidget(mark)
    row.addStretch(1)
    return holder


EDIT_EDGE = 16  # the command editor's one left and right edge
EDIT_AROUND = 400  # the window around the editor's steps: its title and tabs, the pane's head and foot, Done
MORE_OPEN = "chat_bot/command_more_open"  # QSettings: the editor's More left unfolded


def editor_style() -> str:
    """The flat command editor's look, once for the pane (0.8, Petal pc-08 set 14)."""
    line = theme.PANE_LINE
    return (f"#cmdPane {{ background: {theme.PANE_FILL}; border: 1px solid {line}; border-radius: 14px; }}"
            "#cmdHead, #cmdBody, #cmdMore, #testCard { background: transparent; border: none; }"
            f"#stepBar {{ background: {theme.PANE_TITLE}; border: none; border-top: 1px solid {line};"
            f" border-bottom: 1px solid {line}; }}"
            f"#stepName {{ color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent; }}"
            f"#stepNumber {{ color: {theme.ACCENT}; border: 2px solid {theme.ACCENT}; border-radius: 11px;"
            " font-size: 12px; font-weight: 900; background: transparent; }"
            f"#cmdFold {{ background: transparent; border: none; border-top: 1px solid {line}; border-radius: 0px; }}"
            f"#cmdFold:hover {{ background: {theme.PANE_TITLE}; }}"
            f"#foldWords {{ color: {theme.LABEL}; font-weight: 600; background: transparent; }}"
            f"#cmdFoot {{ background: transparent; border: none; border-top: 1px solid {line}; }}")


def _step(body: QVBoxLayout, number: str, title: str) -> QVBoxLayout:
    """One numbered step of the command editor: its tinted bar, edge to edge, over the layout returned."""
    bar = QFrame()
    bar.setObjectName("stepBar")
    bar.setFixedHeight(40)
    line = QHBoxLayout(bar)
    line.setContentsMargins(EDIT_EDGE, 0, EDIT_EDGE, 0)
    line.setSpacing(10)
    mark = QLabel(number)
    mark.setObjectName("stepNumber")
    mark.setFixedSize(22, 22)
    mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
    line.addWidget(mark)
    name = QLabel(tt(title))
    name.setObjectName("stepName")
    line.addWidget(name, 1)
    body.addWidget(bar)
    box = QVBoxLayout()
    box.setContentsMargins(EDIT_EDGE, 10, EDIT_EDGE, 12)
    box.setSpacing(8)
    body.addLayout(box)
    return box


def rows_style() -> str:
    """One sheet on the command list for every row (Dew, build 15: Chat Bot froze 1.0-1.2 s opening, most of it six
    style sheets per command row, set as each row was made and again as the first one was picked)."""
    # (0.8 flat, Petal One Chat) flat rows on 1 px lines, like the Messages table; the picked one is raised
    return (f"#commandRow {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
            " border-radius: 0px; }"
            f"#commandRow[picked=\"true\"] {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE_STRONG};"
            " border-radius: 6px; }"
            f"#commandRow QWidget, #commandRow QLabel {{ background: transparent; }}"
            f"#commandRow QLabel#cmdName {{ color: {theme.ACCENT}; font-size: 14px; font-weight: 800; }}"
            f"#commandRow QLabel#cmdCell {{ color: {theme.TEXT_BRIGHT}; font-weight: 700; }}")


class CommandRow(QFrame):
    """One command in the list: its name, places, who, wait and an on/off. A click picks it. Its look comes from
    the list's rows_style()."""

    # Places fits all four tiles (user 2026-12-17), Wait fits "3600 s". A long list has a scroll bar too: rows wider
    # than what's left had their switch cut at the right (8 px at full width, 20 on a narrow screen)
    COLS = (106, 86, 90, 44)
    SNUG_COLS = (96, 84, 88, 42)  # a narrow screen's list (SNUG_W)
    GAP, SNUG_GAP = 6, 2
    EDGE, SNUG_EDGE = 10, 5  # a row's room at its left and right
    HIGH = 42
    NOTE_H = 18  # each refused line under it

    @classmethod
    def cols(cls, snug: bool) -> tuple[int, ...]:
        return cls.SNUG_COLS if snug else cls.COLS

    def __init__(self, command: dict, window: "ChatBotWindow", parent: QWidget | None = None):
        super().__init__(parent)  # (in its list from the start: never a window of its own for a moment)
        self.command = command
        self.window_ = window
        self.setObjectName("commandRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(self.HIGH)
        rows = QVBoxLayout(self)
        snug = getattr(window, "list_w", LIST_W) < LIST_W
        self.edge = self.SNUG_EDGE if snug else self.EDGE
        rows.setContentsMargins(self.edge, 0, self.edge, 0)
        rows.setSpacing(0)
        row = QHBoxLayout()
        rows.addLayout(row, 1)
        # (Fir 2026-12-19) a place that turned down this command's last reply says so, in amber, under the row
        self.refused = _refused_note()
        rows.addWidget(self.refused)
        cols = self.cols(snug)
        row.setSpacing(self.SNUG_GAP if snug else self.GAP)
        name = QLabel("!" + command["name"])
        name.setObjectName("cmdName")
        name.setFixedWidth(cols[0])
        if command["aliases"]:
            name.setToolTip(tr("Also: {names}", names=" ".join("!" + a for a in command["aliases"])))
        row.addWidget(name)
        places = _badges(command["places"], styled=False)
        places.setFixedWidth(cols[1])
        row.addWidget(places)
        who = QLabel(tr(dict(WHO)[command["who"]]))
        who.setObjectName("cmdCell")
        who.setFixedWidth(cols[2])
        row.addWidget(who)
        wait = QLabel(f"{command['cooldown_s']} s")
        wait.setObjectName("cmdCell")
        wait.setFixedWidth(cols[3])
        row.addWidget(wait)
        row.addStretch(1)
        self.on = Switch()
        self.on.setChecked(command["enabled"])
        self.on.setToolTip(tr("On: viewers can use it"))
        self.on.setAccessibleName(tr("On"))
        self.on.setCursor(Qt.CursorShape.PointingHandCursor)
        self.on.toggled.connect(lambda on: window.turn_command(command["name"], on))
        row.addWidget(self.on)
        self.setProperty("picked", False)

    def set_refused(self, refused: dict | None) -> None:
        """Show (or clear) what a place said when it turned the last reply down: one short line a place, the whole
        words in its tooltip, so the list keeps its columns."""
        words = refused_words(refused)
        if words == self.refused.toolTip():
            return
        lines = words.split("\n") if words else []
        self.refused.setToolTip(words)
        self._fit_refused()
        self.refused.setVisible(bool(lines))
        self.setFixedHeight(self.HIGH + (self.NOTE_H * len(lines) + 6 if lines else 0))
        self.layout().setContentsMargins(self.edge, 0, self.edge, 6 if lines else 0)

    def _fit_refused(self) -> None:
        """Each refused line cut to the row's width with "…" (the whole words are in its tooltip)."""
        room = max(40, self.width() - 2 * self.edge)
        metrics = self.refused.fontMetrics()
        self.refused.setText("\n".join(metrics.elidedText(line, Qt.TextElideMode.ElideRight, room)
                                       for line in self.refused.toolTip().split("\n") if line))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.refused.toolTip():
            self._fit_refused()

    def show_picked(self, picked: bool) -> None:
        if bool(self.property("picked")) == picked:
            return  # (only the rows that change are restyled)
        self.setProperty("picked", picked)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.window_.pick(self.command["name"])
        super().mousePressEvent(event)


def _list_head(*columns, gap: int | None = None, edge: int = 10) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setContentsMargins(edge, 0, edge, 0)
    row.setSpacing(8 if gap is None else gap)
    for words, width in columns:
        label = QLabel(tt(words))
        label.setStyleSheet(QUIET)
        if width:
            label.setFixedWidth(width)
            row.addWidget(label)
        else:
            row.addStretch(1)
            row.addWidget(label)
    return row


class _SnugStack(QStackedWidget):
    """A stack as tall as the page it shows, not its tallest page (user 2026-12-20 "tidy up the settings")."""

    def sizeHint(self) -> QSize:  # noqa: N802
        page = self.currentWidget()
        return page.sizeHint() if page is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        page = self.currentWidget()
        return page.minimumSizeHint() if page is not None else super().minimumSizeHint()

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return False  # QStackedLayout's height for a width is its tallest page's, which is what this stack avoids

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        page = self.currentWidget()  # the shown page's wrapped words may need more height at this width
        if page is not None and page.hasHeightForWidth() and page.heightForWidth(self.width()) > self.height():
            self.setMinimumHeight(page.heightForWidth(self.width()))


STACKED_ROWS = 8  # Commands' list when stacked: as tall as its rows up to this many, then it scrolls


class _RowsScroll(QScrollArea):
    """A list as tall as its rows, up to `most` px, then scrolling (Commands stacked above its editor)."""

    def __init__(self, inner: QWidget, most: int):
        super().__init__()
        self.most = most
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget"
                           " { background: transparent; }")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setWidget(inner)
        inner.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return False

    def sizeHint(self):  # noqa: N802
        inner = self.widget()
        high = min(inner.sizeHint().height() if inner is not None else 0, self.most)
        return QSize(super().sizeHint().width(), max(40, high))

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()


def _scroller(inner: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget"
                       " { background: transparent; }")
    area.setWidget(inner)
    return area


# Widgets made with a page that waits for its tab (ChatBotWindow.__getattr__ makes the page when one is asked for)
_PAGE_OF = {**dict.fromkeys(("bot_on", "bot_rows", "account", "sign_in", "sign_out", "open_page", "code_card",
                             "code_words", "code_hint", "sign_note", "typo_help", "streak_on", "streak_text",
                             "streak_ai", "first_ai", "thanks_ai",
                             "first_on", "first_text", "thanks_on", "thanks_text", "thanks_box"), "account"),
            **dict.fromkeys(("timed_on", "every", "min_lines", "shuffle", "skip_used", "pause_breaks", "timed_rows",
                             "no_timed"), "timed"),
            **dict.fromkeys(("points_on", "points_name", "amount", "give_every", "active", "per_message", "words",
                             "top_count", "point_places"), "points"),
            **dict.fromkeys(("levels_on", "level_rates", "level_base", "level_growth", "level_word", "titles_box",
                             "title_rows", "titles_replies", "level_places", "level_tabs", "level_stack"), "levels"),
            **dict.fromkeys(("walk_on", "walk_rows", "walk_box"), "walkons"),
            **dict.fromkeys(("games_on", "games_live", "min_bet", "max_bet", "game_wait", "loss_limit", "win_chance", "pot_open",
                             "heist_chance", "heist_open", "bingo_prize", "bingo_open", "bingo_emotes",
                             "game_switches", "game_words"), "games")}


class ChatBotWindow(CardDialog):
    """Tools → Chat Bot."""

    def __init__(self, parent: QWidget | None = None, run: Callable | None = None, page: str = "commands"):
        self.list_w, self.edit_w = _widths(parent)
        # (Petal, build 16) in a narrow Chat window, whose rail keeps its words, Commands' list and editor sit one
        # above the other instead of side by side and cut at the right
        self.stacked = bool(getattr(parent, "stacks_columns", lambda: False)())
        super().__init__("Chat Bot", parent, width=WIDTH - (LIST_W - self.list_w) - (EDIT_W - self.edit_w))
        self.add_close("pack:chat", theme.ACCENT)
        if getattr(self, "_scroll", None) is not None and not self._scroll.hosted:
            self._scroll.fills = True  # (Petal B5 24) one scroll bar: its pages fill the room, the lists scroll
        self.run = run or _Runner(self)
        self.data: dict[str, Any] = _bot().load()
        self.picked: str | None = None  # the command in the editor ("" = a new one)
        self.code = None  # the bot's Twitch sign-in code while it waits
        self.flows: dict[str, tuple[Any, threading.Event]] = {}  # YouTube/Kick browser sign-ins while they wait
        self._filling = False

        self.tabs = Choice(PAGES, "commands", pill=True, stretch=False)
        # (user 2026-12-20 "have this in two lines offset so it does not clip or get too long") the tabs sit on two
        # rows by what they're for: the bot itself on top, the viewers' side under it, set in a little. One button
        # group across both rows (show_page/idClicked by PAGES index); each row measured at the lit tab's bolder
        # weight so it never runs past the window on any screen
        from PySide6.QtGui import QFont, QFontMetrics

        from sprigcast.app.segmented import LIT_WEIGHT

        font = QFont(self.tabs.group.buttons()[0].font())
        font.setWeight(LIT_WEIGHT)
        sizes = QFontMetrics(font)
        keys = [key for key, _words in PAGES]
        rows = [[keys.index(key) for key in group if key in keys] for group in TAB_ROWS]
        texts = {i: sizes.horizontalAdvance(chip.text()) + 4 for i, chip in enumerate(self.tabs.group.buttons())}
        room = self.list_w + self.edit_w + 16 - TAB_OFFSET - 2 * 4 - 2  # the offset, the row's margins and edge
        side = max(4, min(14, min((room - sum(texts[i] for i in row)) // (2 * len(row)) - 1 for row in rows)))
        look = (f"#segmented {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE}; border-radius: 18px; }}"
                f"#segmented QPushButton {{ border: 1px solid transparent; border-radius: 14px; padding: 5px {side}px;"
                f" color: {theme.SEG_TEXT}; background: transparent; font-weight: 700; }}"
                f"#segmented QPushButton:hover {{ color: {theme.TEXT}; }}"
                + theme.pick_checked("#segmented QPushButton"))
        self.tab_rows = QWidget()
        self.tab_rows.setStyleSheet("background: transparent;")
        stack = QVBoxLayout(self.tab_rows)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(6)
        for n, row in enumerate(rows):
            strip = QWidget()
            strip.setObjectName("segmented")
            strip.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            strip.setStyleSheet(look)
            line = QHBoxLayout(strip)
            line.setContentsMargins(4, 4, 4, 4)
            line.setSpacing(0)
            for i in row:
                chip = self.tabs.group.button(i)
                chip.setMinimumHeight(30)
                chip.setMinimumWidth(texts[i] + 2 * side + 2)  # room for its bold text at this padding
                line.addWidget(chip)
            holder = QHBoxLayout()
            holder.setContentsMargins(TAB_OFFSET * n, 0, 0, 0)
            holder.addWidget(strip, 0)
            holder.addStretch(1)
            stack.addLayout(holder)
        self.tabs.setParent(self.tab_rows)
        self.tabs.hide()  # its buttons live in the two rows now; it keeps the group
        self.body.insertWidget(1, self.tab_rows, 0)

        self.pages = QStackedWidget()
        self.pages.setStyleSheet("QStackedWidget { background: transparent; }")
        # (Dew, build 20: Chat Bot still held 619-756 ms opening while live) the pages that fill themselves when they
        # show are made the first time they're opened, like Auto Mod (build 14). (Mike export 2026-12-19-1721: 7-11 s
        # opening on a 4 GB PC) Bot Account, Timed Actions, Points and Games wait for their tab too: only Commands is
        # made now
        # (Dew, 0.7 build 2) the window is put together from the outside in: Qt works out the style of everything in a
        # box again each time the box itself is placed, so filling Commands first styled it four times over
        self.body.addWidget(self.pages)
        self._made: dict[str, QWidget] = {}
        self._spots: dict[str, QWidget] = {}
        for key, _words in PAGES:
            spot = QWidget()
            self.pages.addWidget(spot)
            if key == "commands":
                self._made[key] = spot
                if page == "commands":  # in front before it's filled: turned to afterwards, it's laid out twice
                    self.pages.setCurrentWidget(spot)
                self._commands_page(spot)
            else:
                self._spots[key] = spot
        self.tabs.group.idClicked.connect(self.show_page)

        self.note = QLabel()
        self.note.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT};")
        self.note.hide()
        self.done_button = self.add_buttons("Done", cancel=None, close=True)
        self.done_button.setAutoDefault(False)
        if getattr(self, "_cross", None) is not None:  # Done is the way out: one, not two
            self._cross.hide()
        self.button_row.insertWidget(0, self.note, 1)
        # (user 2026-12-16, Chat Bot upgrades) what sets it apart, said once at the bottom: no account, no cloud
        self.own_pc = QLabel(tr("Runs on your PC. No account, no cloud."))  # (Petal, One Chat) the app's lock, no emoji
        self.own_pc.setStyleSheet(NOTE_CSS + f"color: {theme.LABEL};")
        self.own_pc.setToolTip(tr("Your commands, Saps and keys stay on this computer. Nothing goes through a "
                                  "SlothBloom server."))
        self.button_row.insertWidget(0, self.own_pc)
        self.own_pc_icon = QLabel()
        self.own_pc_icon.setPixmap(icons.pixmap("lock", theme.LABEL, 14))
        self.own_pc_icon.setStyleSheet("background: transparent;")
        self.button_row.insertWidget(0, self.own_pc_icon)

        self._poll = QTimer(self)
        self._poll.setSingleShot(True)
        self._poll.timeout.connect(self._check_sign_in)
        self._keep_later = QTimer(self)  # Points and timed settings are kept a moment after the last change
        self._keep_later.setSingleShot(True)
        self._keep_later.setInterval(500)
        self._keep_later.timeout.connect(self._keep_settings)

        self.fill_all()
        self.show_page(next((i for i, (key, _w) in enumerate(PAGES) if key == page), 1))
        self._refused_seen: dict | None = None
        self._refused_timer = QTimer(self)
        self._refused_timer.setInterval(REFUSED_CHECK_MS)
        self._refused_timer.timeout.connect(self.show_refused)
        self._refused_timer.start()
        self.show_refused()

    def show_refused(self, force: bool = False) -> None:
        """Put each place's refusal on its command or timed row; only when what's refused changed."""
        now = _bot_refusals()
        if now == self._refused_seen and not force:
            return
        self._refused_seen = now
        for name, row in getattr(self, "rows", {}).items():
            row.set_refused(now.get(f"command:{name}"))
        for key, row in getattr(self, "timed_by_id", {}).items():
            note = getattr(row, "refused", None)
            if note is None:
                continue
            words = refused_words(now.get(f"timer:{key}"))
            note.setText(words)
            note.setVisible(bool(words))

    # Pages ------------------------------------------------------------------------------------------------

    def _page(self, key: str) -> QWidget:
        """A page, made on first use and put in its place among the pages."""
        page = self._made.get(key)
        if page is None:
            page = self._make_page(key)
            self._made[key] = page
            spot = self._spots.pop(key)
            self.pages.insertWidget(self.pages.indexOf(spot), page)
            self.pages.removeWidget(spot)
            spot.deleteLater()
            if self.isVisible():  # the window's one look over its boxes ran as it showed: this page missed it
                from sprigcast.app.card import fit_texts, name_icon_buttons

                fit_texts(page)
                name_icon_buttons(page)
            if key == "leaders":
                self._name_points()
            filler = {"account": self._fill_account, "timed": self._fill_timed_settings,
                      "points": self._fill_points, "games": self._fill_games, "levels": self._fill_levels,
                      "walkons": self._fill_walk_ons}.get(key)
            if filler is not None:
                was, self._filling = self._filling, True
                try:
                    filler()
                finally:
                    self._filling = was
        return page

    def __getattr__(self, name: str):
        """A widget of a page not made yet (its tab never opened): the page is made then, so nothing finds it
        missing."""
        key = _PAGE_OF.get(name)
        if key is None or key in self.__dict__.get("_made", {}) or "_spots" not in self.__dict__:
            raise AttributeError(name)
        self._page(key)
        return self.__dict__[name]

    def _make_page(self, key: str) -> QWidget:
        if key == "sap":
            from sprigcast.app.sap_page import SapPage

            return SapPage(self)  # (user 2026-12-16: Sap lives only here, its own tab)
        if key == "unfollows":
            from sprigcast.app.unfollows_page import UnfollowsPage

            return UnfollowsPage()  # (user 2026-12-17) Twitch only, private, never on stream
        if key == "quotes":
            from sprigcast.app.quotes_page import QuotesPage

            # (user 2026-12-21 "a quote database to store quotes and read quotes") Fir's chat_quotes book
            return QuotesPage(say=lambda text, warn=False: self._say(text, warn=warn), run=self.run)
        if key == "automod":
            from sprigcast.app.automod_page import AutoModPage

            return AutoModPage(say=lambda text, warn=False: self._say(text, warn=warn))
        return {"leaders": self._leaders_page, "ignore": self._ignore_page, "account": self._account_page,
                "timed": self._timed_page, "points": self._points_page, "games": self._games_page,
                "levels": self._levels_page, "walkons": self._walk_ons_page}[key]()

    @property
    def sap_page(self):
        return self._page("sap")

    @property
    def unfollows_page(self):
        return self._page("unfollows")

    @property
    def quotes_page(self):
        return self._page("quotes")

    @property
    def automod(self):
        """The Auto Mod page, the biggest, made the first time it's opened (Dew build 14: Chat Bot took 1.1 s)."""
        return self._page("automod")

    def show_page(self, index: int) -> None:
        self.tabs.group.button(index).setChecked(True)
        self._page(PAGES[index][0])
        if PAGES[index][0] == "timed" and getattr(self, "_timed_due", False):
            self.fill_timed()
        self.pages.setCurrentIndex(index)
        # (Petal B5 24) the pages' stack as tall as the page showing: once Games was opened, every page, Quotes too,
        # scrolled 285 px, since a stack asks for its tallest page's height
        for at in range(self.pages.count()):
            page = self.pages.widget(at)
            tall = QSizePolicy.Policy.Preferred if at == index else QSizePolicy.Policy.Ignored
            if page.sizePolicy().verticalPolicy() != tall:
                page.setSizePolicy(page.sizePolicy().horizontalPolicy(), tall)
        self.pages.updateGeometry()
        if PAGES[index][0] == "leaders":
            self.fill_leaders()
        elif PAGES[index][0] == "ignore":
            self.fill_ignored(fresh=True)
        elif PAGES[index][0] == "automod":
            self.automod.fill()

    def _account_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        self.account_top = QVBoxLayout(page)  # (the Chat window puts "For New Commands" first here)
        self.account_top.setContentsMargins(0, 0, 0, 0)
        self.account_top.setSpacing(12)
        row = QHBoxLayout()
        row.setSpacing(16)
        self.account_top.addLayout(row, 1)
        frame, box = section(tt("Bot Accounts"), 12)
        hint = QLabel(tr("Sign each place in as your bot account, not your own. A private browser window keeps "
                         "you signed in as yourself; Google lets you pick the bot's channel."))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(hint)
        self.bot_rows: dict[str, SimpleNamespace] = {}
        for platform, label in BOT_PLACES:
            box.addWidget(self._bot_row(platform, label))
            if platform == "twitch":
                box.addWidget(self._code_card())
        self.sign_note = QLabel()
        self.sign_note.setWordWrap(True)
        self.sign_note.setStyleSheet(NOTE_CSS + f"color: {theme.TEXT};")
        self.sign_note.hide()
        box.addWidget(self.sign_note)
        box.addStretch(1)
        twitch = self.bot_rows["twitch"]  # Twitch's own names, kept (its sign-in is by code)
        self.account, self.sign_in, self.sign_out, self.open_page = (twitch.status, twitch.sign_in, twitch.sign_out,
                                                                     twitch.open_page)
        row.addWidget(frame, 3)

        frame, box = section(tt("Sending"), 12)
        self.bot_on = _switch_row(box, "Chat Bot On", "Off: no commands are answered and no timed messages go out")
        self.bot_on.toggled.connect(self._turn_bot)
        note = QLabel(tr("Where no bot is signed in, replies there come from your own account. Each command "
                         "picks Bot or You under Answer As."))
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(note)
        # (user 2026-12-16, mockup 5) "did you mean !discord?", and a hello for viewers back stream after stream
        self.typo_help = _switch_row(box, "Typo Help", "When a viewer types a command that's nearly right, like "
                                     "!discrod, the bot asks if they meant !discord")
        self.typo_help.toggled.connect(self._settings_changed)
        self.streak_on = _switch_row(box, "Welcome Back Regulars", "On a regular's first line, after 3 or more "
                                     "streams in a row, the bot says this")
        self.streak_on.toggled.connect(self._settings_changed)
        self.streak_on.toggled.connect(lambda on: self.streak_text.setVisible(on))
        self.streak_ai = QLabel()
        self.streak_ai.setWordWrap(True)
        self.streak_ai.setStyleSheet(QUIET)
        self.streak_ai.hide()
        box.addWidget(self.streak_ai)
        self.streak_text = _line(_bot().STREAK_TEXT)
        self.streak_text.setMaxLength(_bot().REPLY_MAX)
        self.streak_text.setToolTip(tr("{user} is their name, {streak} how many streams in a row"))
        self.streak_text.textEdited.connect(self._settings_changed)
        box.addWidget(self.streak_text)
        # (24/7 stream, Fir's first / thanks) a one-time hello for first-time chatters, and thank-yous
        self.first_on = _switch_row(box, "First-Time Hello", "The first time someone ever chats, the bot says "
                                    "this once")
        self.first_on.toggled.connect(self._settings_changed)
        self.first_on.toggled.connect(lambda on: self.first_text.setVisible(on))
        self.first_ai = QLabel()
        self.first_ai.setWordWrap(True)
        self.first_ai.setStyleSheet(QUIET)
        self.first_ai.hide()
        box.addWidget(self.first_ai)
        self.first_text = _line(_bot().FIRST_TEXT)
        self.first_text.setMaxLength(_bot().REPLY_MAX)
        self.first_text.setToolTip(tr("{user} is their name"))
        self.first_text.textEdited.connect(self._settings_changed)
        box.addWidget(self.first_text)
        self.thanks_on = _switch_row(box, "Thank-Yous", "The bot thanks viewers for follows, subs, gifts, raids "
                                     "and cheers. Leave a line empty to skip that one.")
        self.thanks_on.toggled.connect(self._settings_changed)
        self.thanks_on.toggled.connect(lambda on: self.thanks_box.setVisible(on))
        self.thanks_ai = QLabel()
        self.thanks_ai.setWordWrap(True)
        self.thanks_ai.setStyleSheet(QUIET)
        self.thanks_ai.hide()
        box.addWidget(self.thanks_ai)
        self.thanks_box = QWidget()
        self.thanks_box.setStyleSheet("background: transparent;")
        grid = QGridLayout(self.thanks_box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.thanks_text: dict[str, QLineEdit] = {}
        for at, kind in enumerate(_bot().THANKS_KINDS):
            grid.addWidget(field_label(THANKS_NAMES[kind]), at, 0)
            edit = _line(_bot().THANKS_TEXT[kind])
            edit.setMaxLength(_bot().REPLY_MAX)
            edit.setToolTip(tr("{user} is their name, {amount} how many, {what} what they gave"))
            edit.textEdited.connect(self._settings_changed)
            grid.addWidget(edit, at, 1)
            self.thanks_text[kind] = edit
        grid.setColumnStretch(1, 1)
        box.addWidget(self.thanks_box)
        box.addStretch(1)
        row.addWidget(frame, 2)
        return page

    def _bot_row(self, platform: str, label: str) -> QFrame:
        """One place's bot: its logo, name and who is signed in, then Sign In (or Sign Out) at the right.
        While a sign-in waits: Open Page (the browser again) and, for YouTube and Kick, Cancel."""
        card = QFrame()
        card.setObjectName("botRow")
        # (0.8 flat, Petal One Chat) a flat row on a 1 px line, not a box
        card.setStyleSheet(f"#botRow {{ background: transparent; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; border-radius: 0px; }}")
        line = QHBoxLayout(card)
        line.setContentsMargins(0, 6, 0, 10)
        line.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(platform_logos.tile(platform, 32))
        mark.setStyleSheet("background: transparent;")
        line.addWidget(mark)
        words = QVBoxLayout()
        words.setSpacing(0)
        name = QLabel(tr(label))
        name.setStyleSheet(NAME_CSS)
        words.addWidget(name)
        status = QLabel()
        status.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        words.addWidget(status)
        line.addLayout(words, 1)
        open_page = _pill("Open Page", theme.APPLY_COLORS, f"Open the {label} sign-in page again", small=True)
        open_page.clicked.connect(lambda: self._open_page(platform))
        open_page.hide()
        line.addWidget(open_page)
        cancel = _pill("Cancel", theme.CANCEL_COLORS, small=True)
        cancel.clicked.connect(lambda: self._cancel_sign_in(platform))
        cancel.hide()
        line.addWidget(cancel)
        sign_out = _remove_pill("Sign Out", small=True)
        sign_out.clicked.connect(lambda: self._sign_out(platform))
        line.addWidget(sign_out)
        sign_in = _pill("Sign In", theme.SAVE_COLORS, f"Sign the bot in on {label}", small=True)
        sign_in.clicked.connect(lambda: self._sign_in(platform))
        line.addWidget(sign_in)
        self.bot_rows[platform] = SimpleNamespace(status=status, sign_in=sign_in, sign_out=sign_out,
                                                  open_page=open_page, cancel=cancel)
        return card

    def _code_card(self) -> QFrame:
        """Twitch's code, shown under its row while it waits."""
        self.code_card = QFrame()
        self.code_card.setObjectName("codeCard")
        self.code_card.setStyleSheet(f"#codeCard {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                                     " border-radius: 14px; }")
        code_box = QVBoxLayout(self.code_card)
        code_box.setContentsMargins(16, 12, 16, 14)
        code_box.setSpacing(6)
        code_box.addWidget(field_label("Your Code"))
        self.code_words = QLabel()
        self.code_words.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.code_words.setStyleSheet(f"color: {theme.ACCENT}; font-size: 30px; font-weight: 900;"
                                      " letter-spacing: 3px; background: transparent;")
        code_box.addWidget(self.code_words)
        self.code_hint = QLabel()
        self.code_hint.setWordWrap(True)
        self.code_hint.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        code_box.addWidget(self.code_hint)
        self.code_card.hide()
        return self.code_card

    def _stats_card(self) -> QFrame:
        """Command Stats (user 2026-12-16, mockup 6): this stream's (else the last one's) most used commands, the
        timed messages sent, and the ones nobody used, with Turn Off Unused."""
        self.stats_card = QFrame()
        self.stats_card.setObjectName("statsCard")
        self.stats_card.setStyleSheet(f"#statsCard {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                                      " border-radius: 14px; }")
        box = QVBoxLayout(self.stats_card)
        box.setContentsMargins(12, 8, 12, 10)
        box.setSpacing(4)
        top = QHBoxLayout()
        self.stats_head = QLabel()
        self.stats_head.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 11px; font-weight: 900;"
                                      " letter-spacing: 1px; background: transparent;")
        top.addWidget(self.stats_head)
        top.addStretch(1)
        # a plain pill: turning off is no Cancel (slate) and no Remove (red); each command's switch turns it back on
        self.turn_off_unused = QPushButton(tt("Turn Off Unused"))
        self.turn_off_unused.setStyleSheet(theme.button_style(16, "6px 20px") + SMALL_PILL)
        self.turn_off_unused.setCursor(Qt.CursorShape.PointingHandCursor)
        self.turn_off_unused.setAutoDefault(False)
        self.turn_off_unused.setToolTip(tr("Turn off the commands nobody used. Their switch turns them back on."))
        self.turn_off_unused.clicked.connect(self._turn_off_unused)
        top.addWidget(self.turn_off_unused)
        box.addLayout(top)
        self.stats_lines = QLabel()
        self.stats_lines.setWordWrap(True)
        self.stats_lines.setStyleSheet(f"color: {theme.TEXT}; font-weight: 700; background: transparent;")
        box.addWidget(self.stats_lines)
        self.unused: list[str] = []
        self.stats_card.hide()
        return self.stats_card

    def fill_stats(self) -> None:
        try:
            got = _bot().stats()
        except Exception:  # noqa: BLE001 (no stats is no card)
            log.info("chat bot: no command stats", exc_info=True)
            got = {}
        shown, head = (got, "This Stream") if got.get("commands") else (got.get("last") or {}, "Last Stream")
        uses = shown.get("commands") or {}
        if not uses:
            self.stats_card.hide()
            return
        self.stats_head.setText(tr(head).upper())
        names = _bot().PLACE_NAMES
        lines = []
        for name, use in sorted(uses.items(), key=lambda kv: -int(kv[1].get("used") or 0))[:3]:
            used = int(use.get("used") or 0)
            count = tr("1 use") if used == 1 else tr("{n} uses", n=f"{used:,}")
            place = names.get(use.get("top") or "", "")
            lines.append(f"!{name}  {count}" + (" · " + tr("mostly {place}", place=place) if place else ""))
        sent = sum(int(n or 0) for n in (shown.get("timers") or {}).values())
        if sent:
            lines.append(tr("Timed messages went out {n} times", n=sent) if sent != 1 else
                         tr("Timed messages went out once"))
        on = {c["name"] for c in self.data["commands"] if c.get("enabled", True)}
        self.unused = [n for n in shown.get("never") or [] if n in on]
        if self.unused:
            more = len(self.unused) - 6
            lines.append(tr("Never used: {names}", names=", ".join("!" + n for n in self.unused[:6]))
                         + (" " + tr("and {n} more", n=more) if more > 0 else ""))
        self.stats_lines.setText("\n".join(lines))
        self.turn_off_unused.setVisible(bool(self.unused))
        self.stats_card.show()

    def _turn_off_unused(self) -> None:
        names = set(self.unused)
        if not names:
            return
        commands = [{**c, "enabled": False} if c["name"] in names else c for c in self.data["commands"]]
        if self._keep({**self.data, "commands": commands}):
            self.fill_commands(self.picked)
            self.fill_stats()
            self._say(tr("Turned off {n} unused commands.", n=len(names)) if len(names) != 1 else
                      tr("Turned off 1 unused command."))

    def _test_card(self) -> QFrame:
        """Try It (user 2026-12-16, mockup 3; flat in 0.8): a line as a viewer would type it, on one place, as one
        level; the bot's answer and what else it would do. Nothing is sent, and it reads your saved commands."""
        card = QFrame()
        card.setObjectName("testCard")
        outer = QVBoxLayout(card)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("stepBar")
        top = QHBoxLayout(bar)
        top.setContentsMargins(EDIT_EDGE, 0, EDIT_EDGE, 0)
        top.setSpacing(8)
        bar.setFixedHeight(40)
        head = QLabel(tt("Try It"))
        head.setObjectName("stepName")
        top.addWidget(head)
        quiet = QLabel(tr("Nothing is sent."))
        quiet.setStyleSheet(QUIET)
        top.addWidget(quiet)
        top.addStretch(1)
        self.test_places = PlaceChips(size=20)
        for place, chip in self.test_places.chips.items():  # one place at a time
            chip.clicked.connect(lambda _on=False, p=place: self.test_places.set_places([p]))
        top.addWidget(self.test_places)
        outer.addWidget(bar)
        box = QVBoxLayout()
        box.setContentsMargins(EDIT_EDGE, 10, EDIT_EDGE, 10)
        box.setSpacing(6)
        outer.addLayout(box)
        line = QHBoxLayout()
        line.setSpacing(8)
        self.test_line = _line("!discord")
        self.test_line.setAccessibleName(tr("Test chat line"))
        self.test_line.returnPressed.connect(self.test_chat)
        line.addWidget(self.test_line, 1)
        self.test_who = combo(9)
        for value, words in WHO:
            self.test_who.addItem(tr(words), value)
        self.test_who.setToolTip(tr("Test as a viewer of this level"))
        line.addWidget(self.test_who)
        # (Petal set 14) Test is sky blue, the apply and test colour
        self.test_button = _pill("Test", theme.APPLY_COLORS, "What the bot would answer to this line, from your saved "
                                 "commands (Apply first to try a change). Nothing goes to chat.", small=True)
        self.test_button.clicked.connect(self.test_chat)
        line.addWidget(self.test_button)
        box.addLayout(line)
        # (Petal 417) the answer wears the app's own chat icon, not an emoji
        from sprigcast.app import icons

        answer = QHBoxLayout()
        answer.setSpacing(8)
        self.test_mark = QLabel()
        self.test_mark.setPixmap(icons.tile_icon("chat", None, 20).pixmap(20, 20))
        self.test_mark.setFixedSize(20, 20)
        self.test_mark.hide()
        answer.addWidget(self.test_mark, 0, Qt.AlignmentFlag.AlignTop)
        self.test_reply = QLabel()
        self.test_reply.setWordWrap(True)
        self.test_reply.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.test_reply.hide()
        answer.addWidget(self.test_reply, 1)
        box.addLayout(answer)
        self.test_does = QLabel()
        self.test_does.setWordWrap(True)
        self.test_does.setStyleSheet(QUIET)
        self.test_does.hide()
        box.addWidget(self.test_does)
        return card

    def _commands_page(self, page: QWidget) -> None:
        """Fill Commands' page, already in its place in the window (each box here is placed before it's filled)."""
        page.setStyleSheet("background: transparent;")
        row = QVBoxLayout(page) if self.stacked else QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        if self.stacked:
            log.info("chat bot: Commands' list and editor are stacked (narrow Chat window)")

        frame, box = section("", 10)
        frame.setObjectName("cmdList")  # (Petal, One Chat) no card: the list starts at the page's left edge
        frame.setStyleSheet("#cmdList { background: transparent; border: none; }")
        box.setContentsMargins(0, 4, 0, 0)
        if self.stacked:  # (Petal, build 16) stacked, the list and the editor fill the page's width
            frame.setMinimumWidth(self.list_w)
        else:
            frame.setFixedWidth(self.list_w)
        row.addWidget(frame)
        top = QHBoxLayout()
        title = QLabel(tt("Commands"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                            " background: transparent;")
        top.addWidget(title)
        top.addStretch(1)
        self.ready_made = _pill("Ready-Made", theme.RESET_COLORS, "Commands any streamer can use as they are: "
                                "8ball, hug, love, lurk, uptime, shout-outs and more", small=True)
        self.ready_made.clicked.connect(self._add_presets)
        top.addWidget(self.ready_made)
        self.add_command = _tile_button("add", theme.TOOL_TILES["add"], tr("Add a command"), tt("Add"))
        self.add_command.clicked.connect(lambda: self.pick(""))
        top.addWidget(self.add_command)
        box.addLayout(top)
        snug = self.list_w < LIST_W
        cols = CommandRow.cols(snug)
        box.addLayout(_list_head(("Command", cols[0]), ("Places", cols[1]), ("Who", cols[2]), ("Wait", cols[3]),
                                 ("On", 0), gap=CommandRow.SNUG_GAP if snug else CommandRow.GAP,
                                 edge=CommandRow.SNUG_EDGE if snug else CommandRow.EDGE))
        inner = self.command_list = QWidget()
        inner.setStyleSheet(rows_style())
        self.command_rows = QVBoxLayout(inner)
        self.command_rows.setContentsMargins(0, 0, 0, 0)
        self.command_rows.setSpacing(0)
        if self.stacked:  # as tall as its rows, scrolling past about eight; only the page scrolls round the editor
            self.command_scroll = _RowsScroll(inner, STACKED_ROWS * CommandRow.HIGH + 2 * 28)  # (and two group lines)
        else:
            self.command_scroll = _scroller(inner)
        self.no_commands = QLabel(tr("No commands yet. Make your first, like !discord, or pick Ready-Made "
                                     "for ones like !8ball and !lurk."))
        self.no_commands.setWordWrap(True)
        self.no_commands.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(self.no_commands)
        # (Petal, build 18 B4) an empty page had only the small + at the top: a green + Add where the rows go
        no_commands_add = QPushButton(tt("+ Add"))
        no_commands_add.setStyleSheet(theme.button_style(15, "0px 16px") + theme.SAVE_COLORS
                                 + "QPushButton { min-height: 30px; max-height: 30px; font-weight: 800; }")
        no_commands_add.setFixedHeight(32)
        no_commands_add.setCursor(Qt.CursorShape.PointingHandCursor)
        no_commands_add.setAutoDefault(False)
        no_commands_add.clicked.connect(lambda: self.pick(""))
        self.no_commands_add = no_commands_add
        box.addWidget(no_commands_add, 0, Qt.AlignmentFlag.AlignLeft)
        # (Petal) empty, the line sits right under the list's head, not 40 px down under a hidden list
        box.addWidget(self.command_scroll, 0 if self.stacked else 1)
        if not self.stacked:
            box.addStretch(0)
        box.addWidget(self._stats_card())

        # (0.8 flat, Petal pc-08 set 14) the editor is one flat pane, read top to bottom as three steps: what a viewer
        # types, what it says, what else it does. The rest (who, waits, cost, where) folds under More; Try It and the
        # buttons stay in view at the foot. Every field of the five tabs it replaces is here.
        pane = QFrame()
        pane.setObjectName("cmdPane")
        if self.stacked:
            pane.setMinimumWidth(self.edit_w)
        else:
            pane.setFixedWidth(self.edit_w)
        pane.setStyleSheet(editor_style())
        row.addWidget(pane)
        shell = QVBoxLayout(pane)
        shell.setContentsMargins(1, 1, 1, 1)
        shell.setSpacing(0)
        head = QFrame()
        head.setObjectName("cmdHead")
        top = QHBoxLayout(head)
        top.setContentsMargins(EDIT_EDGE, 10, EDIT_EDGE, 10)
        top.setSpacing(10)
        self.edit_title = QLabel()
        self.edit_title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 18px; font-weight: 900;"
                                      " background: transparent;")
        top.addWidget(self.edit_title, 1)
        self.edit_on = Switch()
        self.edit_on.setToolTip(tr("On: viewers can use it"))
        self.edit_on.setAccessibleName(tr("On"))
        self.edit_on.setCursor(Qt.CursorShape.PointingHandCursor)
        self.edit_on.toggled.connect(self._turn_picked)
        top.addWidget(self.edit_on)
        shell.addWidget(head)
        inner = QWidget()
        inner.setObjectName("cmdBody")
        body = QVBoxLayout(inner)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.edit_scroll = _scroller(inner)
        shell.addWidget(self.edit_scroll, 1)

        # 1. When a viewer types: the command, its other names, and plain phrases that answer too
        box = _step(body, "1", "When a Viewer Types")
        pair = QHBoxLayout()
        pair.setSpacing(12)
        self.name = _line("discord")
        self.name.setMaxLength(25)
        self.aliases = _line("e.g. dc, invite")  # (Dew, build 4) an example, not a saved value
        self.aliases.setToolTip(tr("Other names for the same command, split by commas"))
        self.group = _group_box(())
        pair.addLayout(_wrap_name(_column("Command", self.name, fill=True)), 1)
        pair.addLayout(_wrap_name(_column("Also", self.aliases, fill=True)), 1)
        box.addLayout(pair)
        # (24/7 stream, Fir's Says) the command also answers plain chat lines holding one of these phrases
        says = QHBoxLayout()
        says.setSpacing(12)
        self.says = _line("e.g. what game is this, which game")
        self.says.setToolTip(tr("Phrases split by commas (up to {count}). A chat line holding one gets this "
                                "command's reply, without the !command.").format(count=_bot().SAYS_MAX))
        self.says.textEdited.connect(lambda _text: self._says_changed())
        says.addLayout(_wrap_name(_column("Also Answers When Chat Says", self.says, fill=True)), 1)
        self.says_wait = _number(_bot().SAYS_COOLDOWN_S, 0, 3600)
        self.says_wait.setToolTip(tr("Seconds before a phrase can answer again"))
        self.says_wait_col = QWidget()
        self.says_wait_col.setStyleSheet("background: transparent;")
        wait_col = _wrap_name(_column("Phrases Wait", self.says_wait, unit="s"))
        wait_col.setContentsMargins(0, 0, 0, 0)
        self.says_wait_col.setLayout(wait_col)
        says.addWidget(self.says_wait_col)
        box.addLayout(says)

        # 2. It says: (user 2026-12-13 "have these as a pop up that shows each platform with its character limit")
        # the words live in the Replies pop-up, one box per place; here, each place's count under its limit
        box = _step(body, "2", "It Says")
        self.shared, self.own = "", {}
        # (user 2026-12-17 "these need to be fixed": TikTok's count cut at the right edge) each place's logo with
        # its count as one piece, on their own line: pieces that don't fit wrap to the next line, never cut
        from sprigcast.app.live_panel import FlowLayout

        self.fills_box = QWidget()
        self.fills_box.setStyleSheet("background: transparent;")
        fills = FlowLayout(self.fills_box, spacing=10)
        self.write_button = _pill("Write Replies", theme.RESET_COLORS, "Each place's own message, under its own "
                                  "limit, with fill-ins and what viewers will see", small=True)
        self.write_button.clicked.connect(self._write_replies)
        # (user 2026-12-17 "move these into their own line") the button on its line, the counts on the next
        # (user 2026-12-20 "make sure nothing is clipped") Answer As beside the button, its name in front
        button_line = QHBoxLayout()
        button_line.setSpacing(8)
        button_line.addWidget(self.write_button)
        button_line.addStretch(1)
        self.answer_as_label = field_label("Answer As")
        self.answer_as_label.setWordWrap(True)  # (fr "Répondre en tant que") two lines before the pane cuts it
        button_line.addWidget(self.answer_as_label)
        box.addLayout(button_line)
        # (user 2026-12-13 "make the places the icons only") each place's logo, on or off, with its count beside
        self.places = PlaceChips(on_change=self._reply_changed)
        self.places.hide()  # its logos sit in this row, each with its count
        self.place_counts: dict[str, QLabel] = {}
        for place, _name in SAY_PLACES:
            chip = self.places.chips[place]
            piece = QWidget()
            piece.setStyleSheet("background: transparent;")
            pair = QHBoxLayout(piece)
            pair.setContentsMargins(0, 0, 0, 0)
            pair.setSpacing(4)
            pair.addWidget(chip)
            count = QLabel()
            count.setStyleSheet(QUIET)
            pair.addWidget(count)
            fills.addWidget(piece)
            piece.setHidden(chip.isHidden())
            self.place_counts[place] = count
        box.addWidget(self.fills_box)
        self.send_as = combo(3)
        for value, words in SEND_AS:
            self.send_as.addItem(tr(words), value)
        self.send_as.setToolTip(tr("Who answers: the bot account, or your own"))
        button_line.addWidget(self.send_as)

        # 3. It also does: (user 2026-12-13) the platform's shout-out, a clip, a marker, one timeout or ban on every
        # place; (user 2026-12-16, mockup 3b) a sound, a card or a bloom: "…" asks which one
        box = _step(body, "3", "It Also Does")
        does = QHBoxLayout()
        does.setSpacing(12)
        self.action = combo(8)
        for value in _bot().ACTIONS:
            self.action.addItem(tr(_bot().ACTION_NAMES[value]), value)
        self.action.insertSeparator(self.action.count())
        for value, words in TARGET_PICKS:
            self.action.addItem(tr(words), value)
        self.action.setToolTip(tr("Something it does besides the reply. Timeout and ban act on the name after the "
                                  "command, on every place that name chatted."))
        self.action.activated.connect(self._action_picked)
        self.action.setAccessibleName(tr("Also Does"))
        does.addWidget(self.action, 1)  # (Petal 417) no label: the bar above says "It Also Does"
        # (Fir 2026-12-20, sound commands) the quickest pick: a sound from your garden, one press
        self.play_sound = _tile_button("speaker", "orange", tr("Play a Sound: pick a sound or video from your garden "
                                                              "to play when the command is used"), tr("Play a Sound"))
        self.play_sound.clicked.connect(self._quick_sound)
        does.addWidget(self.play_sound)
        box.addLayout(does)
        self.also: list[dict] = []  # the command's Also Does: the first is edited here, the rest are kept
        self.also_target = ""
        five = QHBoxLayout()
        five.setSpacing(12)
        self.action_wait = _number(0, 0, 3600)
        self.action_wait.setToolTip(tr("Seconds before Also Does can happen again (the reply still answers)"))
        five.addLayout(_wrap_name(_column("Action Waits", self.action_wait, unit="s")))
        self.action_for = combo(7)
        for value, words in WHO:
            self.action_for.addItem(tr(words), value)
        self.action_for.setToolTip(tr("Who sets off Also Does. Others still get the reply."))
        five.addLayout(_wrap_name(_column("Action For", self.action_for, fill=True)), 1)
        box.addLayout(five)
        # (Fir 2026-12-19, for the 24/7 stream's !tour) a bloom or card Also Does can go back after a while: the
        # earlier bloom comes back, the card hides again. 0 = it stays. Shown only for those two.
        self.go_back = _number(0, 0, _bot().BACK_MAX_S)
        self.go_back.setToolTip(tr("Seconds before the earlier bloom comes back, or the card hides again. 0 keeps "
                                   "it."))
        self.go_back_box = QWidget()
        self.go_back_box.setStyleSheet("background: transparent;")
        back_line = QHBoxLayout(self.go_back_box)
        back_line.setContentsMargins(0, 0, 0, 0)
        back_line.setSpacing(10)
        back_line.addWidget(field_label("Go Back After"))
        back_line.addWidget(self.go_back)
        back_line.addWidget(_unit("s"))
        back_note = QLabel(tr("0 keeps it"))
        back_note.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        back_line.addWidget(back_note)
        back_line.addStretch(1)
        keeps = self.go_back_box.sizePolicy()
        keeps.setRetainSizeWhenHidden(True)  # its room is kept: the steps under it never jump
        self.go_back_box.setSizePolicy(keeps)
        box.addWidget(self.go_back_box)

        # More: who can use it, how long it waits, what it costs, and where it counts. The row says the three that
        # matter while it is folded.
        self.more_fold = QPushButton()
        self.more_fold.setObjectName("cmdFold")
        self.more_fold.setCheckable(True)
        self.more_fold.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more_fold.setAccessibleName(tr("More"))
        self.more_fold.setToolTip(tr("Who can use it, how long it waits, what it costs and where it works"))
        self.more_fold.setFixedHeight(40)
        fold = QHBoxLayout(self.more_fold)
        fold.setContentsMargins(EDIT_EDGE, 0, EDIT_EDGE, 0)
        fold.setSpacing(10)
        more_name = QLabel(tt("More"))
        more_name.setObjectName("stepName")
        self.more_words = QLabel()
        self.more_words.setObjectName("foldWords")
        self.more_chevron = QLabel()
        self.more_chevron.setFixedSize(16, 16)
        for part in (more_name, self.more_words, self.more_chevron):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        fold.addWidget(more_name)
        fold.addWidget(self.more_words, 1)
        fold.addWidget(self.more_chevron)
        body.addWidget(self.more_fold)
        self.more_box = QFrame()
        self.more_box.setObjectName("cmdMore")
        box = QVBoxLayout(self.more_box)
        box.setContentsMargins(EDIT_EDGE, 10, EDIT_EDGE, 12)
        box.setSpacing(8)
        body.addWidget(self.more_box)
        self.who = combo(7)
        for value, words in WHO:
            self.who.addItem(tr(words), value)
        self.works_in = combo(12)  # (Lichen, Ubuntu builds 21/22) "Every Bloom" whole, its last "m" too
        self.works_in.setToolTip(tr("The command answers only while this bloom is on air"))
        who_line = QHBoxLayout()
        who_line.setSpacing(12)
        who_line.addLayout(_column("Who Can Use It", self.who, fill=True), 1)
        who_line.addLayout(_column("Works In", self.works_in, fill=True), 1)
        box.addLayout(who_line)
        self.only_users = _line("Leave empty for everyone Who Can Use It allows.")
        self.only_users.setToolTip(tr("Names split by commas or spaces. kick:name, twitch:name or youtube:name keeps a "
                                      "name to one place. Up to 25 names. Leave empty for everyone Who Can Use It allows."))
        box.addLayout(_column("Only These Viewers", self.only_users, fill=True))
        waits = QHBoxLayout()
        waits.setSpacing(12)
        self.wait_all = _number(30, 0, 3600)
        self.wait_all.setToolTip(tr("Seconds before anyone can use it again"))
        waits.addLayout(_column("Everyone Waits", self.wait_all, unit="s"))
        self.wait_one = _number(5, 0, 3600)
        self.wait_one.setToolTip(tr("Seconds before the same viewer can use it again"))
        waits.addLayout(_column("Viewer Waits", self.wait_one, unit="s"))
        self.cost = _number(0, 0, 100000)
        self.cost.setToolTip(tr("Points a viewer spends to use it (0: free)"))
        self.cost_unit = _unit("points")
        self.cost_row = QWidget()
        self.cost_row.setStyleSheet("background: transparent;")
        cost = _column("Costs", self.cost)
        cost.setContentsMargins(0, 0, 0, 0)
        cost.itemAt(1).layout().insertWidget(1, self.cost_unit)
        self.cost_row.setLayout(cost)
        waits.addWidget(self.cost_row)
        waits.addStretch(1)
        box.addLayout(waits)
        self.where = combo(7)
        for value, words in WHERE:
            self.where.addItem(tr(words), value)
        self.where.setToolTip(tr("Where the command counts: the first word, any word, or the whole line"))
        where = QHBoxLayout()
        where.setSpacing(12)
        where.addLayout(_column("Where in Line", self.where, fill=True), 1)
        where.addLayout(_column("Group", self.group, fill=True), 1)
        box.addLayout(where)
        self.more_fold.setChecked(QSettings().value(MORE_OPEN, False, type=bool))
        self._show_more()
        self.more_fold.clicked.connect(self._more_clicked)
        for signal in (self.who.currentIndexChanged, self.works_in.currentIndexChanged, self.wait_all.valueChanged):
            signal.connect(lambda *_a: self._more_summary())
        # Try It: the last thing on the page, as drawn; what went wrong and the buttons stay in view under it
        body.addWidget(self._test_card())
        body.addStretch(1)

        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet(NOTE_CSS + f"color: {theme.WARN}; padding: 6px {EDIT_EDGE}px;")
        self.problem.hide()
        shell.addWidget(self.problem)
        foot = QFrame()
        foot.setObjectName("cmdFoot")
        buttons = QHBoxLayout(foot)
        buttons.setContentsMargins(EDIT_EDGE, 8, EDIT_EDGE, 8)
        buttons.setSpacing(8)
        self.delete_button = _remove_pill("Delete", small=True)
        self.delete_button.clicked.connect(self._delete_command)
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        self.apply_button = _pill("Apply", theme.APPLY_COLORS, "Keep this command. The window stays open.", small=True)
        self.apply_button.clicked.connect(self._apply_command)
        buttons.addWidget(self.apply_button)
        shell.addWidget(foot)
        self.editor = pane
        # As much of the steps in view as the screen has room for (the rest scrolls inside the pane): the window
        # around the steps (title, tabs, the pane's head and foot, Done) is about EDIT_AROUND px.
        room = screen_room(self.parentWidget())
        high = round((room.height() if room is not None and not room.isEmpty() else 1080) * 0.92) - EDIT_AROUND
        whole = inner.sizeHint().height()
        inner.resize(self.edit_w - 2, whole)
        inner.layout().activate()  # laid out now, so More's row can be found before the window shows
        steps = self.more_fold.geometry().bottom() + 1  # the three steps and More's row
        # (Petal 417) all of it when the screen has the room; else the steps and More's row, so the view ends on
        # More's own line and not a few pixels into Try It; else what fits (a short screen: the view scrolls).
        if self.stacked:  # (Petal, build 16) all of it: the page scrolls, not a box inside it
            self.edit_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.edit_scroll.setMinimumHeight(whole)
            return
        self.edit_scroll.setMinimumHeight(max(200, whole if high >= whole else steps if high >= steps else high))

    def _show_more(self) -> None:
        from sprigcast.app import icons

        opened = self.more_fold.isChecked()
        self.more_box.setVisible(opened)
        self.more_chevron.setPixmap(icons.pixmap("chevron-up" if opened else "chevron-down", theme.LABEL, 16))

    def _more_clicked(self) -> None:
        QSettings().setValue(MORE_OPEN, self.more_fold.isChecked())
        self._show_more()

    def _more_summary(self) -> None:
        """What More holds, in a few words: "Everyone · Waits 30 sec · Every Bloom"."""
        self.more_words.setText("  ·  ".join((self.who.currentText(), tr("Waits {n} s", n=self.wait_all.value()),
                                             self.works_in.currentText())))

    def _turn_picked(self, on: bool) -> None:
        """The editor's own switch: the same as the row's in the list, which follows it."""
        if self._filling or not self.picked:
            return
        self.turn_command(self.picked, on)
        row = getattr(self, "rows", {}).get(self.picked)
        if row is not None and row.on.isChecked() != on:
            row.on.blockSignals(True)
            row.on.setChecked(on)
            row.on.blockSignals(False)

    def _timed_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        frame, box = section("", 10)
        top = QHBoxLayout()
        top.setSpacing(8)
        title = QLabel(tt("Messages"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                            " background: transparent;")
        top.addWidget(title)
        top.addStretch(1)
        bring = _pill("Import From StreamBridge", theme.RESET_COLORS,
                      "Bring in StreamBridge's timed messages (its bridge.local.json file)", small=True)
        bring.clicked.connect(self._import_streambridge)
        top.addWidget(bring)
        add = _tile_button("add", theme.TOOL_TILES["add"], tr("Add a message"), tt("Add"))
        add.clicked.connect(self._add_timed)
        top.addWidget(add)
        box.addLayout(top)
        inner = QWidget()
        self.timed_rows = QVBoxLayout(inner)
        self.timed_rows.setContentsMargins(0, 0, 0, 0)
        self.timed_rows.setSpacing(6)
        self.timed_scroll = _scroller(inner)
        self.no_timed = QLabel(tr("No messages yet. Add one, or bring yours in from StreamBridge."))
        self.no_timed.setWordWrap(True)
        self.no_timed.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(self.no_timed)
        # (Petal, build 18 B4) an empty page had only the small + at the top: a green + Add where the rows go
        no_timed_add = QPushButton(tt("+ Add"))
        no_timed_add.setStyleSheet(theme.button_style(15, "0px 16px") + theme.SAVE_COLORS
                                 + "QPushButton { min-height: 30px; max-height: 30px; font-weight: 800; }")
        no_timed_add.setFixedHeight(32)
        no_timed_add.setCursor(Qt.CursorShape.PointingHandCursor)
        no_timed_add.setAutoDefault(False)
        no_timed_add.clicked.connect(self._add_timed)
        self.no_timed_add = no_timed_add
        box.addWidget(no_timed_add, 0, Qt.AlignmentFlag.AlignLeft)
        # (Petal) empty, the line and + Add sit right under Messages: the rows' scroller is hidden, not in the way
        box.addWidget(self.timed_scroll, 1)
        box.addStretch(0)
        row.addWidget(frame, 3)

        frame, box = section(tt("When They Send"), 12)
        self.timed_on = _switch_row(box, "Send Timed Messages", "Off: none go out")
        self.timed_on.toggled.connect(self._settings_changed)
        self.every = _number(15, 1, 240)
        self.every.valueChanged.connect(self._settings_changed)
        box.addLayout(_column("Every", self.every, unit="min"))
        self.min_lines = _number(5, 0, 500)
        self.min_lines.setToolTip(tr("Chat must be this busy since the last one (0: always send)"))
        self.min_lines.valueChanged.connect(self._settings_changed)
        box.addLayout(_column("After at Least", self.min_lines, unit="chat lines"))
        self.shuffle = _switch_row(box, "Random Order", "Never repeats until every message has been sent")
        self.shuffle.toggled.connect(self._settings_changed)
        # (user 2026-12-16, mockup 4) smarter timers: not right after a command said the same, not on a break
        self.skip_used = _switch_row(box, "Skip If Just Said", "Skips a message when a command said the same in the "
                                     "last 5 minutes")
        self.skip_used.toggled.connect(self._settings_changed)
        self.pause_breaks = _switch_row(box, "Pause on Break Blooms", "None go out while a Break, BRB or Ending "
                                        "bloom is on air")
        self.pause_breaks.toggled.connect(self._settings_changed)
        note = QLabel(tr("Only while you're live, and only to chats that are live."))
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(note)
        box.addStretch(1)
        row.addWidget(frame, 2)
        return page

    def _points_page(self) -> QWidget:
        """(user 2026-12-26 "anyway to improve the point layout") like Levels next door: Points On at the top, then
        cards that hug what they hold, one line per setting (name, box, unit), and a line that says what viewers get."""
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        col = QVBoxLayout(page)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(16)
        self.points_on = _switch_row(top_box := QVBoxLayout(), "Points On",
                                     "Viewers who chat while you're live earn points")
        self.points_on.toggled.connect(self._settings_changed)
        top.addLayout(top_box, 0)
        top.addStretch(1)
        col.addLayout(top)
        row = _WrapCards()  # (Poppy 12-27: three across asked 875 px in Spanish) Places goes under when they don't fit
        row.setStyleSheet("background: transparent;")
        col.addWidget(row)
        col.addStretch(1)  # cards sit at the top, as tall as the tallest one beside them

        frame, box = section(tt("Earning"), 12)
        self.points_name = _line("Leaves", 104)
        self.points_name.setMaxLength(20)
        self.points_name.textChanged.connect(self._settings_changed)
        self.amount = _number(10, 0, 100000)
        self.amount.valueChanged.connect(self._settings_changed)
        self.give_every = _number(5, 1, 120)
        self.give_every.valueChanged.connect(self._settings_changed)
        self.active = _number(15, 1, 240)
        self.active.setToolTip(tr("A viewer earns while their last chat line is this recent"))
        self.active.valueChanged.connect(self._settings_changed)
        self.per_message = _number(1, 0, 1000)
        self.per_message.valueChanged.connect(self._settings_changed)
        form = _snug_form((("Name", self.points_name, ""), ("Give", self.amount, "Leaves"),
                           ("Every", self.give_every, "min"), ("Counts as Watching", self.active, "min since last chat"),
                           ("Per Message", self.per_message, "Leaves")), POINTS_WRAP)
        # (Petal) Give's and Per Message's unit: the points name
        self.points_units = [form.itemAtPosition(r, 1).layout().itemAt(1).widget() for r in (1, 4)]
        for unit in self.points_units:  # a long points name wraps instead of widening the card
            unit.setWordWrap(True)
            unit.setFixedWidth(POINTS_WRAP)
        box.addLayout(form)
        self.points_sum = QLabel()
        self.points_sum.setWordWrap(True)
        self.points_sum.setStyleSheet(QUIET)
        box.addWidget(self.points_sum)
        for edit in (self.points_name,):
            edit.textChanged.connect(self._say_points)
        for number in (self.amount, self.give_every, self.active, self.per_message):
            number.valueChanged.connect(self._say_points)
        row.addWidget(frame, 1, Qt.AlignmentFlag.AlignTop)

        frame, box = section(tt("Chat Words"), 12)
        self.words: dict[str, QLineEdit] = {}
        rows = []
        for key, words, hint in (("points_word", "Check Points", "points"), ("top_word", "Top List", "top"),
                                 ("give_word", "Give to Someone", "givepoints")):
            edit = _line(hint, 104)
            edit.setMaxLength(25)
            edit.textChanged.connect(self._settings_changed)
            word = QWidget()
            word.setStyleSheet("background: transparent;")
            line = QHBoxLayout(word)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(4)
            bang = QLabel("!")
            bang.setStyleSheet(f"color: {theme.ACCENT}; font-size: 16px; font-weight: 900; background: transparent;")
            line.addWidget(bang)
            line.addWidget(edit)
            rows.append((words, word, ""))
            self.words[key] = edit
        self.top_count = _number(5, 1, 10)
        self.top_count.valueChanged.connect(self._settings_changed)
        count = QWidget()
        count.setStyleSheet("background: transparent;")
        line = QHBoxLayout(count)
        line.setContentsMargins(bang.sizeHint().width() + 4, 0, 0, 0)  # its box lines up with the word boxes
        line.addWidget(self.top_count)
        rows.append(("Top List Shows", count, "viewers"))
        box.addLayout(_snug_form(rows, POINTS_WRAP))
        numbers = (self.amount, self.give_every, self.active, self.per_message, self.top_count)
        even = max(max(b.minimumWidth(), b.minimumSizeHint().width(), b.sizeHint().width()) for b in numbers)
        for number in numbers:  # (Petal, One Chat) the page's number boxes one width
            number.setFixedWidth(even)
        tip = QLabel(tr("Give to Someone is for moderators."))
        tip.setWordWrap(True)
        tip.setStyleSheet(QUIET)
        box.addWidget(tip)
        row.addWidget(frame, 1, Qt.AlignmentFlag.AlignTop)

        frame, box = section(tt("Places"), 12)
        self.point_places: dict[str, Switch] = {}
        from sprigcast.app import shown_places

        lines = {}
        for place, words in _point_places():
            lines[place] = holder = QWidget()
            holder.setStyleSheet("background: transparent;")
            line = QHBoxLayout(holder)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(10)
            mark = QLabel()
            mark.setPixmap(platform_logos.tile(place, 24))
            mark.setStyleSheet("background: transparent;")
            line.addWidget(mark)
            name = QLabel(tr(words))
            name.setStyleSheet(NAME_CSS)
            line.addWidget(name, 1)
            switch = Switch()
            switch.setAccessibleName(tr(words))
            switch.setCursor(Qt.CursorShape.PointingHandCursor)
            switch.toggled.connect(self._settings_changed)
            line.addWidget(switch)
            box.addWidget(holder)
            self.point_places[place] = switch
            if place == "tiktok" and not _tiktok_points_on():
                # (user 12-26, Violet's thread: Baskets for TikTok points) through TikFinity only: kept as picked,
                # greyed while Tools › TikFinity is off; points wait meanwhile
                switch.setEnabled(False)
                name.setStyleSheet(NAME_CSS + f" color: {theme.MUTED};")
                note = QLabel(tr("Turn on Tools › TikFinity to give points in TikTok chat."))
                note.setWordWrap(True)
                note.setStyleSheet(QUIET)
                box.addWidget(note)
                self.tiktok_points_note = note
                note.setHidden("tiktok" in shown_places.chat_hidden())
        shown_places.show_mine(lines)
        row.addWidget(frame, 1, Qt.AlignmentFlag.AlignTop)
        self._say_points()
        return page

    def _say_points(self, *_args) -> None:
        """The Earning card's last line: what a viewer gets, in the streamer's own points name."""
        name = self.points_name.text().strip() or tr("Leaves")
        for unit in self.points_units:
            unit.setText(name)
        words = tr("While you're live, viewers who chatted in the last {active} min get {amount} {name} every "
                   "{every} min.").format(active=self.active.value(), amount=self.amount.value(), name=name,
                                          every=self.give_every.value())
        if self.per_message.value():
            words += " " + tr("Each message adds {each}.").format(each=self.per_message.value())
        # numbers stay with their words, so no line ends "the last 15" or starts with a lone "1."
        self.points_sum.setText(re.sub(r" (?=\d)|(?<=\d) ", "\u00a0", words))

    # Levels (0.7, user 2026-12-20) ---------------------------------------------------------------------

    def _levels_page(self) -> QWidget:
        """(user 2026-12-20 "make sure its tabbed for platform ... you can share the title and xp rate") Levels:
        a Shared tab (XP rates, the level curve, titles, !level) and a tab per place (on there, its level-up words,
        and on Twitch the level that gives VIP, so VIP is worked for)."""
        from sprigcast import chat_levels

        page = QWidget()
        page.setStyleSheet("background: transparent;")
        col = QVBoxLayout(page)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(16)
        self.levels_on = _switch_row(top_box := QVBoxLayout(), "Levels On",
                                     "Viewers earn XP beside their points and level up in chat")
        self.levels_on.toggled.connect(self._settings_changed)
        top.addLayout(top_box, 0)
        self.level_tabs = Choice(LEVEL_TABS, "shared", pill=True, stretch=False)
        self.level_tabs.setStyleSheet(self.level_tabs.styleSheet() + theme.pick_checked("#segmented QPushButton"))
        for place, _words in LEVEL_TABS[1:]:
            chip = self.level_tabs.chip(place)
            chip.setIcon(QIcon(platform_logos.tile(place, 18)))
            chip.setIconSize(QSize(18, 18))
        from PySide6.QtGui import QFont, QFontMetrics

        from sprigcast.app.segmented import LIT_WEIGHT

        font = QFont(self.level_tabs.chip("shared").font())
        font.setWeight(LIT_WEIGHT)
        for place, _words in LEVEL_TABS:  # room for the lit tab's bolder text beside its logo
            chip = self.level_tabs.chip(place)
            logo = 18 + 8 if place != "shared" else 0
            chip.setMinimumWidth(QFontMetrics(font).horizontalAdvance(chip.text()) + logo + 2 * 16 + 6)
        from sprigcast.app import shown_places

        shown_places.show_mine({place: self.level_tabs.chip(place) for place, _words in LEVEL_TABS})
        top.addWidget(self.level_tabs, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addStretch(1)
        col.addLayout(top)
        self.level_stack = _SnugStack()
        self.level_stack.setStyleSheet("QStackedWidget { background: transparent; }")
        self.level_stack.addWidget(self._levels_shared())
        self.level_places: dict[str, SimpleNamespace] = {}
        for place, words in LEVEL_TABS[1:]:  # in the tabs' own order
            self.level_stack.addWidget(self._levels_place(place, words, chat_levels))
        self.level_tabs.group.idClicked.connect(self.level_stack.setCurrentIndex)
        self.level_stack.currentChanged.connect(lambda _i: (self.level_stack.setMinimumHeight(0),
                                                            self.level_stack.updateGeometry()))
        # (user 2026-12-20 "tidy up the settings") the cards hug what they hold instead of running to the window's foot
        self.level_stack.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        col.addWidget(self.level_stack, 0)
        col.addStretch(1)
        return page

    def _levels_shared(self) -> QWidget:
        from sprigcast import chat_levels

        page = _WrapCards()  # (Poppy 12-27: three across asked 882 px in French, 875 in Spanish) Titles goes under
        page.setStyleSheet("background: transparent;")
        row = page
        frame, box = section(tt("XP Rates"), 12)
        self.level_rates: dict[str, object] = {}
        rates = []
        for key, words, unit, most in (("per_message", "Per Message", "XP", 1000),
                                       ("message_gap_s", "Once Every", "s", 3600),
                                       ("per_watch", "Watching", "XP", 10000),
                                       ("per_game", "Each Game", "XP", 10000),
                                       ("per_reward", "Thank-Yous", "XP", 10000)):
            box_ = _number(chat_levels.defaults()[key], 0, most)
            box_.valueChanged.connect(self._settings_changed)
            rates.append((words, box_, unit))
            self.level_rates[key] = box_
        box.addLayout(_form(rates))
        rule = QLabel(tr("A viewer's messages earn XP once per gap, so spamming earns nothing. Watching pays "
                         "with each Points payout. Thank-Yous come from plugins like First Five and Roll Call."))
        rule.setWordWrap(True)
        rule.setStyleSheet(QUIET)
        rule.setMinimumWidth(1)  # wraps to its card; never widens it
        box.addWidget(rule)
        box.addStretch(1)
        row.addWidget(frame, 2)

        frame, box = section(tt("Level Steps"), 12)
        self.level_base = _number(100, 10, 100000)
        self.level_base.valueChanged.connect(self._settings_changed)
        self.level_growth = _number(50, 0, 100000)
        self.level_growth.valueChanged.connect(self._settings_changed)
        self.level_word = _line("level", 120)
        self.level_word.setMaxLength(30)
        self.level_word.textChanged.connect(self._settings_changed)
        word = QWidget()
        word.setStyleSheet("background: transparent;")
        word_row = QHBoxLayout(word)
        word_row.setContentsMargins(0, 0, 0, 0)
        word_row.setSpacing(4)
        bang = QLabel("!")
        bang.setStyleSheet(f"color: {theme.ACCENT}; font-size: 16px; font-weight: 900; background: transparent;")
        word_row.addWidget(bang)
        word_row.addWidget(self.level_word)
        box.addLayout(_form((("Level 1", self.level_base, "XP"), ("Each Next", self.level_growth, "XP more"))))
        self.level_curve = QLabel()
        self.level_curve.setWordWrap(True)
        self.level_curve.setStyleSheet(QUIET)
        self.level_curve.setMinimumWidth(1)
        box.addWidget(self.level_curve)
        word_line = QHBoxLayout()
        word_line.setSpacing(8)
        word_line.addWidget(field_label("Check Level"))
        word_line.addWidget(word)
        word_line.addStretch(1)
        box.addSpacing(4)
        box.addLayout(word_line)
        box.addStretch(1)
        row.addWidget(frame, 2)

        frame, box = section(tt("Titles"), 12)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(_unit(tr("At level")), 0)
        head.addStretch(1)
        self.add_title = _tile_button("add", "green", tr("Add a title"), tr("Add a title"))
        self.add_title.clicked.connect(lambda: self._add_title_row({"level": 0, "title": ""}, focus=True))
        head.addWidget(self.add_title)
        box.addLayout(head)
        inner = QWidget()
        self.title_rows = QVBoxLayout(inner)
        self.title_rows.setContentsMargins(0, 0, 0, 0)
        self.title_rows.setSpacing(6)
        self.title_rows.addStretch(1)
        self.titles_box = _scroller(inner)
        self.titles_box.setFixedHeight(6 * (BOX_ROW_H + 6))  # six titles in view, more scroll
        # its rows never wider than the card: a level box, a title that holds "Ancient Sloth", the trash tile
        self.titles_box.setMinimumWidth(64 + 8 + 120 + 8 + 28 + 14)
        box.addWidget(self.titles_box, 0)
        self.titles_replies = _switch_row(box, "Titles in Replies", "The bot names viewers with their title")
        self.titles_replies.toggled.connect(self._settings_changed)
        box.addStretch(1)
        row.addWidget(frame, 3)
        return page

    def _levels_place(self, place: str, words: str, chat_levels) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        outer.addLayout(row)
        outer.addStretch(1)  # cards sit at the top, as tall as the tallest one beside them
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        frame, box = section(tr("Levels on {place}", place=tr(words)), 12)
        on = _switch_row(box, "On Here", "Viewers here earn XP and level up")
        on.toggled.connect(self._settings_changed)
        announce = _switch_row(box, "Say Level-Ups", "The bot says so in this chat when someone levels up")
        announce.toggled.connect(self._settings_changed)
        text = _line(chat_levels.LEVEL_TEXT)
        text.setMaxLength(300)
        text.textChanged.connect(self._settings_changed)
        box.addLayout(_column("Level-Up Words", text, fill=True))
        title_text = _line(chat_levels.TITLE_TEXT)
        title_text.setMaxLength(300)
        title_text.textChanged.connect(self._settings_changed)
        box.addLayout(_column("New Title Words", title_text, fill=True))
        fills = QLabel(tr("Fill-ins: {user}, {name}, {level}, and {title} in New Title Words."))
        fills.setWordWrap(True)
        fills.setStyleSheet(QUIET)
        box.addWidget(fills)
        box.addStretch(1)
        row.addWidget(frame, 2)
        frame, box = section(tt("Reward"), 12)
        vip = None
        if place in chat_levels.VIP_PLACES:
            vip = _number(0, 0, chat_levels.MAX_LEVEL)
            vip.setSpecialValueText(tr("Never"))
            vip.valueChanged.connect(self._settings_changed)
            box.addLayout(_column("VIP at Level", vip))
            why = tr("Reaching this level makes the viewer a VIP of your channel, once, so VIP is earned. "
                     "Never until you pick a level.")
        else:
            why = {"kick": tr("On Kick the title is the reward: Kick's API can't give VIP or OG."),
                   "youtube": tr("On YouTube the title is the reward: YouTube has no VIP.")}[place]
        note = QLabel(why)
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(note)
        box.addStretch(1)
        row.addWidget(frame, 1)
        self.level_places[place] = SimpleNamespace(on=on, announce=announce, text=text, title_text=title_text,
                                                   vip=vip)
        return page

    # Walk-On Sounds (user 2026-12-20, 0.7) ---------------------------------------------------------------------

    def _walk_ons_page(self) -> QWidget:
        """A sound for a viewer: it plays on their first chat line each stream, while you're live. One row per
        viewer (their name, which place, which sound from your garden), the green tile adds a row."""
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        outer.addLayout(row)
        outer.addStretch(1)
        frame, box = section(tt("Walk-On Sounds"), 12)
        self.walk_on = _switch_row(box, "Walk-Ons On", "A viewer's sound plays on their first line each stream")
        self.walk_on.toggled.connect(self._settings_changed)
        head = QHBoxLayout()
        head.setSpacing(8)
        for words, width in (("Viewer", WALK_NAME_W), ("Place", WALK_PLACE_W), ("Sound", 0)):
            label = _unit(tr(words))
            if width:
                label.setFixedWidth(width)
            head.addWidget(label, 0 if width else 1)
        add = _tile_button("add", "green", tr("Add a viewer"), tr("Add a viewer"))
        add.clicked.connect(lambda: self._add_walk_row({"user": "", "platform": "", "sound": ""}, focus=True))
        head.addWidget(add)
        box.addLayout(head)
        inner = QWidget()
        self.walk_rows = QVBoxLayout(inner)
        self.walk_rows.setContentsMargins(0, 0, 0, 0)
        self.walk_rows.setSpacing(6)
        self.walk_rows.addStretch(1)
        self.walk_box = _scroller(inner)
        self.walk_box.setFixedHeight(7 * (BOX_ROW_H + 6))  # seven viewers in view, more scroll
        self.walk_box.setMinimumWidth(WALK_NAME_W + WALK_PLACE_W + 140 + 3 * 8 + 32 + 14)
        box.addWidget(self.walk_box, 0)
        row.addWidget(frame, 3)
        frame, box = section(tt("When It Plays"), 12)
        for words in ("Once a stream: the viewer's first chat line, only while you're live.",
                      "A row for one place wins over Any Place for the same name.",
                      "Sounds are your garden's sound and video sprigs, by name.",
                      "Make a sound command on Commands: Also Does, or the speaker tile."):
            note = QLabel(tr(words))
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
            box.addWidget(note)
        box.addStretch(1)
        row.addWidget(frame, 2)
        return page

    def _add_walk_row(self, item: dict, focus: bool = False) -> None:
        if len(self._walk_lines()) >= _bot().WALK_ONS_MAX:
            self._say(tr("{n} walk-ons at most.", n=_bot().WALK_ONS_MAX), warn=True)
            return
        line = QWidget()
        line.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(line)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        user = _line(tr("Name"))
        user.setMaxLength(60)
        user.setFixedWidth(WALK_NAME_W)
        user.setText(item.get("user", ""))
        user.setCursorPosition(0)
        user.editingFinished.connect(self._settings_changed)
        from sprigcast.app import shown_places

        place = combo(9)
        place.setFixedWidth(WALK_PLACE_W)
        place.addItem(tr("Any Place"), "")
        for key, words in shown_places.offered(BOT_PLACES, item.get("platform"), gone=shown_places.chat_hidden()):
            place.addItem(platform_logos.icon(key, 16), tr(words), key)
        place.setCurrentIndex(max(0, place.findData(item.get("platform") or "")))
        place.activated.connect(self._settings_changed)
        sound = combo(12)
        sound.setMinimumWidth(140)
        names = self.target_names("sound")
        picked = item.get("sound") or ""
        if picked and picked not in names:  # a sound since renamed or removed: kept, and said so
            sound.addItem(tr("{name} (missing)", name=picked), picked)
        if not names and not picked:
            sound.addItem(tr("No sounds in this garden"), "")
        for name in names:
            sound.addItem(name, name)
        sound.setCurrentIndex(max(0, sound.findData(picked)))
        sound.activated.connect(self._settings_changed)
        remove = _tile_button("trash", "red", tr("Remove this walk-on"), tr("Remove"))
        remove.clicked.connect(lambda: (line.hide(), line.deleteLater(), self.walk_rows.removeWidget(line),
                                        self._settings_changed()))
        lay.addWidget(user)
        lay.addWidget(place)
        lay.addWidget(sound, 1)
        lay.addWidget(remove)
        line.user, line.place, line.sound = user, place, sound
        self.walk_rows.insertWidget(self.walk_rows.count() - 1, line)
        if focus:
            user.setFocus()

    def _walk_lines(self) -> list:
        return [w for i in range(self.walk_rows.count()) if (w := self.walk_rows.itemAt(i).widget()) is not None
                and hasattr(w, "sound") and not w.isHidden()]

    def _fill_walk_ons(self) -> None:
        walk = self.data.get("walk_ons") or {}
        self.walk_on.setChecked(bool(walk.get("enabled")))
        for line in self._walk_lines():
            self.walk_rows.removeWidget(line)
            line.deleteLater()
        for item in walk.get("items") or []:
            self._add_walk_row(item)

    def _walk_ons_values(self) -> dict:
        """Rows with a name and a sound; a row still being filled in waits on screen (chat_bot keeps only whole ones)."""
        items = [{"user": line.user.text().strip(), "platform": line.place.currentData() or "",
                  "sound": line.sound.currentData() or ""} for line in self._walk_lines()]
        return {"enabled": self.walk_on.isChecked(), "items": [i for i in items if i["user"] and i["sound"]]}

    def _add_title_row(self, item: dict, focus: bool = False) -> None:
        from sprigcast import chat_levels

        if self.title_rows.count() - 1 >= chat_levels.MOST_TITLES:
            self._say(tr("{n} titles at most.", n=chat_levels.MOST_TITLES), warn=True)
            return
        line = QWidget()
        line.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(line)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        level = _number(item.get("level") or 1, 1, chat_levels.MAX_LEVEL)
        level.setFixedWidth(64)
        level.valueChanged.connect(self._settings_changed)
        title = _line(tr("Title"))
        title.setMaxLength(chat_levels.TITLE_LEN)
        title.setMinimumWidth(120)  # "Ancient Sloth" whole on a 1024-wide screen
        title.setText(item.get("title", ""))
        title.setCursorPosition(0)
        title.editingFinished.connect(self._settings_changed)
        remove = _tile_button("trash", "red", tr("Remove this title"), tr("Remove"))
        remove.clicked.connect(lambda: (line.hide(), line.deleteLater(), self.title_rows.removeWidget(line),
                                        self._settings_changed()))
        lay.addWidget(level)
        lay.addWidget(title, 1)
        lay.addWidget(remove)
        line.level, line.title = level, title
        self.title_rows.insertWidget(self.title_rows.count() - 1, line)
        if focus:
            title.setFocus()

    def _title_lines(self) -> list:
        lines = []
        for i in range(self.title_rows.count()):
            widget = self.title_rows.itemAt(i).widget()
            if widget is not None and hasattr(widget, "title") and not widget.isHidden():
                lines.append(widget)
        return lines

    def _fill_levels(self) -> None:
        from sprigcast import chat_levels

        levels = chat_levels.clean(self.data.get("levels"))
        self.levels_on.setChecked(levels["enabled"])
        for key, box_ in self.level_rates.items():
            box_.setValue(levels[key])
        self.level_base.setValue(levels["base"])
        self.level_growth.setValue(levels["growth"])
        self.level_word.setText(levels["level_word"])
        self.titles_replies.setChecked(levels["titles_in_replies"])
        for line in self._title_lines():
            self.title_rows.removeWidget(line)
            line.deleteLater()
        for item in levels["titles"]:
            self._add_title_row(item)
        for place, parts in self.level_places.items():
            mine = levels["platforms"][place]
            parts.on.setChecked(mine["enabled"])
            parts.announce.setChecked(mine["announce"])
            taken = place in _bot().ai_took("levels")  # Tools > AI sends them there, once
            parts.announce.setToolTip(tr("The AI sends this here (Tools › Chat › AI), starting from your words.") if taken else
                                      tr("The bot says so in this chat when someone levels up"))
            parts.text.setText(mine["text"])
            parts.title_text.setText(mine["title_text"])
            for edit in (parts.text, parts.title_text):
                edit.setCursorPosition(0)
            if parts.vip is not None:
                parts.vip.setValue(mine.get("vip_level", 0))
        self._show_curve()

    def _show_curve(self) -> None:
        from sprigcast import chat_levels

        setting = {"base": self.level_base.value(), "growth": self.level_growth.value()}
        steps = ", ".join(tr("level {n}: {xp} XP", n=n, xp=f"{chat_levels.total(n, setting):,}") for n in (2, 5, 10))
        self.level_curve.setText(tr("Total to reach {steps}.", steps=steps))

    def _levels_values(self) -> dict:
        old = self.data.get("levels") or {}
        self._show_curve()
        return {**old, "enabled": self.levels_on.isChecked(),
                **{key: box_.value() for key, box_ in self.level_rates.items()},
                "base": self.level_base.value(), "growth": self.level_growth.value(),
                "level_word": self.level_word.text().strip().lstrip("!") or (old.get("level_word") or "level"),
                "titles_in_replies": self.titles_replies.isChecked(),
                "titles": [{"level": line.level.value(), "title": line.title.text().strip()}
                           for line in self._title_lines() if line.title.text().strip()],
                "platforms": {place: {"enabled": parts.on.isChecked(), "announce": parts.announce.isChecked(),
                                      "text": parts.text.text().strip(), "title_text": parts.title_text.text().strip(),
                                      **({"vip_level": parts.vip.value()} if parts.vip is not None else {})}
                              for place, parts in self.level_places.items()}}

    def _games_page(self) -> QWidget:
        """(user 2026-12-17) points games in chat: roulette, slots, coin flip, duels and pots (chat_games)."""
        from sprigcast import chat_games

        page = QWidget()
        page.setStyleSheet("background: transparent;")
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        frame, box = section(tt("Games"), 12)
        self.games_on = _switch_row(box, "Games On", "Viewers bet their points in chat (needs Points On)")
        self.games_on.toggled.connect(self._settings_changed)
        self.games_live = _switch_row(box, "Only While Live", "Games open only while you're streaming")
        self.games_live.toggled.connect(self._settings_changed)
        bets = QHBoxLayout()
        bets.setSpacing(6)
        self.min_bet = _number(10, 1, 1_000_000)
        self.min_bet.valueChanged.connect(self._settings_changed)
        self.max_bet = _number(1000, 1, 1_000_000)
        self.max_bet.valueChanged.connect(self._settings_changed)
        bets.addLayout(_column("Smallest Bet", self.min_bet))
        bets.addLayout(_column("Biggest Bet", self.max_bet))
        bets.addStretch(1)
        box.addLayout(bets)
        self.game_wait = _number(30, 0, 3600)
        self.game_wait.setToolTip(tr("Each viewer can play once this often"))
        self.game_wait.valueChanged.connect(self._settings_changed)
        box.addLayout(_column("Wait Between Plays", self.game_wait, unit="s"))
        self.loss_limit = _number(5000, 0, 1_000_000_000)
        self.loss_limit.setToolTip(tr("How far down a viewer can go in one stream (0 for no limit)"))
        self.loss_limit.valueChanged.connect(self._settings_changed)
        box.addLayout(_column("Loss Limit Per Stream", self.loss_limit))
        tip = QLabel(tr("Bets can be a number, all, half or 25%."))
        tip.setStyleSheet(QUIET)
        box.addWidget(tip)
        box.addStretch(1)
        row.addWidget(frame, 1)

        frame, box = section(tt("Chat Words"), 12)
        self.game_switches: dict[str, Switch] = {}
        self.game_words: dict[str, QLineEdit] = {}
        for game in chat_games.GAMES:
            line = QHBoxLayout()
            line.setSpacing(8)
            switch = Switch()
            switch.setAccessibleName(tr(chat_games.GAME_NAMES[game]))
            switch.setCursor(Qt.CursorShape.PointingHandCursor)
            switch.toggled.connect(self._settings_changed)
            bang = QLabel("!")
            bang.setStyleSheet(f"color: {theme.ACCENT}; font-size: 16px; font-weight: 900; background: transparent;")
            edit = _line(game, 150)
            edit.setMaxLength(25)
            edit.textChanged.connect(self._settings_changed)
            col = _column(chat_games.GAME_NAMES[game], bang, edit)
            line.addLayout(col, 1)
            line.addWidget(switch, 0, Qt.AlignmentFlag.AlignBottom)
            box.addLayout(line)
            self.game_switches[game], self.game_words[game] = switch, edit
        box.addStretch(1)
        row.addWidget(frame, 1)

        frame, box = section(tt("Odds"), 12)
        self.win_chance = _number(45, 1, 99)
        self.win_chance.valueChanged.connect(self._settings_changed)
        box.addLayout(_column("Roulette Win Chance", self.win_chance, unit="%"))
        self.pot_open = _number(60, 15, 600)
        self.pot_open.valueChanged.connect(self._settings_changed)
        box.addLayout(_column("Pot Stays Open", self.pot_open, unit="s"))
        # (user 2026-12-28, the chat bot review) Heist and Emote Bingo
        self.heist_chance = _number(50, 1, 90)
        self.heist_chance.setToolTip(tr("Each one's chance to make it out; a bigger crew and a partner critter add a little"))
        self.heist_chance.valueChanged.connect(self._settings_changed)
        box.addLayout(_column("Heist Chance", self.heist_chance, unit="%"))
        self.heist_open = _number(60, 15, 600)
        self.heist_open.valueChanged.connect(self._settings_changed)
        box.addLayout(_column("Heist Crew Gathers For", self.heist_open, unit="s"))
        self.bingo_prize = _number(200, 1, 1_000_000)
        self.bingo_prize.valueChanged.connect(self._settings_changed)
        box.addLayout(_column("Emote Bingo Prize", self.bingo_prize))
        self.bingo_open = _number(120, 15, 900)
        self.bingo_open.valueChanged.connect(self._settings_changed)
        box.addLayout(_column("Emote Bingo Lasts", self.bingo_open, unit="s"))
        self.bingo_emotes = _line(chat_games.BINGO_EMOTES, 150)
        self.bingo_emotes.setToolTip(tr("Your emotes or emoji, apart by spaces"))
        self.bingo_emotes.textChanged.connect(self._settings_changed)
        box.addLayout(_column("Bingo Emotes", self.bingo_emotes))
        for words in ("Slots: a pair pays 1.5x, three alike 5x, three sloths 15x.",
                      "Duel and Pot: the winner takes what the others put in.",
                      "With Chat Walkers duels on, its !duel answers instead."):
            note = QLabel(tr(words))
            note.setWordWrap(True)
            note.setStyleSheet(QUIET)
            box.addWidget(note)
        box.addStretch(1)
        row.addWidget(frame, 1)
        return page

    def _leaders_page(self) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        frame, box = section(tt("Top Chatters"), 10)
        self.period = Choice((("month", "This Month"), ("all", "All Time"), ("points", "Points")), "month",
                             pill=True, stretch=False)
        self.period.setStyleSheet(self.period.styleSheet() + theme.pick_checked("#segmented QPushButton"))
        self.period.group.idClicked.connect(lambda _i: self.fill_leaders())
        box.addWidget(self.period, 0, Qt.AlignmentFlag.AlignLeft)
        inner = QWidget()
        self.leader_rows = QVBoxLayout(inner)
        self.leader_rows.setContentsMargins(0, 0, 0, 0)
        self.leader_rows.setSpacing(6)
        box.addWidget(_scroller(inner), 1)
        row.addWidget(frame, 3)

        side = QVBoxLayout()
        side.setSpacing(16)
        frame, box = section(tt("Change Points"), 10)
        self.viewer = combo(14)
        self.viewer.setFixedWidth(260)
        self.viewer.setEditable(True)
        self.viewer.lineEdit().setPlaceholderText(tr("Pick or type a name"))  # (shorter: cut on Ubuntu, Lichen b19)
        box.addLayout(_column("Viewer", self.viewer))
        self.change = _number(100, 1, 100000)
        self.change_unit = _unit("points")
        box.addLayout(_column("Amount", self.change, self.change_unit))
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        give = _pill("Give", theme.SAVE_COLORS, small=True)
        give.clicked.connect(lambda: self._change_points(1))
        take = _remove_pill("Take", small=True)
        take.clicked.connect(lambda: self._change_points(-1))
        buttons.addWidget(give)
        buttons.addWidget(take)
        buttons.addStretch(1)
        box.addLayout(buttons)
        side.addWidget(frame)
        frame, box = section(tt("Start Fresh"), 10)
        words = QLabel(tr("The monthly list starts fresh on the 1st by itself."))
        words.setWordWrap(True)
        words.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(words)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        month = _pill("Reset This Month", theme.RESET_COLORS, small=True)
        month.clicked.connect(lambda: self._reset("month"))
        everything = _remove_pill("Reset Everything", small=True)
        everything.clicked.connect(lambda: self._reset("all"))
        buttons.addWidget(month)
        buttons.addWidget(everything)
        buttons.addStretch(1)
        box.addLayout(buttons)
        side.addWidget(frame)
        side.addStretch(1)
        row.addLayout(side, 2)
        return page

    def _ignore_page(self) -> QWidget:
        """(mockup "Ignore List") Ignored Accounts at the left: a name box with its place (All, Twitch, Kick,
        YouTube) and + to add, then your bots and the names you added. Also Ignore and Used By at the right."""
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        frame, box = section("", 10)
        top = QHBoxLayout()
        top.setSpacing(8)
        title = QLabel(tt("Ignored Accounts"))
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                            " background: transparent;")
        top.addWidget(title)
        top.addStretch(1)
        add = _tile_button("add", theme.TOOL_TILES["add"], tr("Add this name to the Ignore List"), tt("Add"))
        add.clicked.connect(self._add_ignored)
        top.addWidget(add)
        self.ignore_add = add
        box.addLayout(top)
        typed = QHBoxLayout()
        typed.setSpacing(8)
        self.ignore_name = _line("Type a name")
        self.ignore_name.setMaxLength(50)
        self.ignore_name.returnPressed.connect(self._add_ignored)
        typed.addWidget(self.ignore_name, 1)
        self.ignore_place = Choice(IGNORE_PLACES, "", pill=True, stretch=False)
        self.ignore_place.setStyleSheet(self.ignore_place.styleSheet() + theme.pick_checked("#segmented QPushButton"))
        self.ignore_place.chip("").setToolTip(tr("Every place"))
        from sprigcast.app import shown_places

        shown_places.show_mine({place: self.ignore_place.chip(place) for place, _words in IGNORE_PLACES})
        typed.addWidget(self.ignore_place)
        box.addLayout(typed)
        inner = QWidget()
        self.ignore_rows = QVBoxLayout(inner)
        self.ignore_rows.setContentsMargins(0, 0, 0, 0)
        self.ignore_rows.setSpacing(6)
        box.addWidget(_scroller(inner), 1)
        self.no_ignored = QLabel(tr("No names yet. Type one above and press + (or Enter)."))
        self.no_ignored.setWordWrap(True)
        self.no_ignored.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
        box.addWidget(self.no_ignored)
        note = QLabel(tr("Your bot accounts join by themselves when you sign them in on the Bot Account tab. "
                         "A name added for All matches on every place."))
        note.setWordWrap(True)
        note.setStyleSheet(QUIET)
        box.addWidget(note)
        row.addWidget(frame, 6)

        side = QVBoxLayout()
        side.setSpacing(16)
        frame, box = section(tt("Also Ignore"), 8)
        self.known_bots = _switch_row(box, "Known Chat Bots", "Nightbot, StreamElements and other chat bots")
        known = QLabel(tr("Nightbot, StreamElements, Streamlabs, Moobot, Fossabot, Sery_Bot, BotRix, Wizebot and "
                          "others. The list grows with updates."))
        known.setWordWrap(True)
        known.setStyleSheet(QUIET)
        box.addWidget(known)
        box.addSpacing(4)
        self.own_account = _switch_row(box, "My Own Account", "Your own lines don't count either")
        own = QLabel(tr("On: your own lines don't count either (no walker for you, no First Five spot). "
                        "Your commands still work."))
        own.setWordWrap(True)
        own.setStyleSheet(QUIET)
        box.addWidget(own)
        self.known_bots.toggled.connect(lambda on: self._keep_ignored({"known_bots": on}))
        self.own_account.toggled.connect(lambda on: self._keep_ignored({"own_account": on}))
        side.addWidget(frame)

        frame, box = section(tt("Used By"), 8)
        from PySide6.QtWidgets import QGridLayout

        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        for i, name in enumerate(IGNORE_USERS):
            used = QLabel(f"<span style='color:{theme.ACCENT}; font-weight:900'>✓</span>&nbsp; {tt(name)}")
            used.setObjectName("usedBy")
            used.setStyleSheet(f"#usedBy {{ color: {theme.TEXT_BRIGHT}; background: {theme.CHROME}; border: 1px solid"
                               f" {theme.EDGE}; border-radius: 10px; padding: 5px 10px; font-weight: 800; }}")
            grid.addWidget(used, i // 2, i % 2)
        box.addLayout(grid)
        more = QLabel(tr("Any new plugin that reads chat or alerts uses it too. The Chat panel still shows "
                         "their lines, and no one is blocked or banned."))
        more.setWordWrap(True)
        more.setStyleSheet(QUIET)
        box.addWidget(more)
        side.addWidget(frame)
        side.addStretch(1)
        row.addLayout(side, 5)
        return page

    def _ignored_row(self, entry: dict) -> QFrame:
        """One ignored account: its place's tile (All: a plain one), the name, its tag, and Remove when you added it."""
        card = QFrame()
        card.setObjectName("ignoredRow")
        card.setStyleSheet(f"#ignoredRow {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                           " border-radius: 10px; }")
        card.setFixedHeight(42)
        line = QHBoxLayout(card)
        line.setContentsMargins(10, 0, 8, 0)
        line.setSpacing(10)
        place = entry.get("place") or ""
        mark = QLabel()
        if place:
            mark.setPixmap(platform_logos.tile(place, 22))
        else:  # every place: the globe on a slate tile
            from sprigcast.app import icons

            mark.setPixmap(icons.tile_icon("globe", "slate", 22).pixmap(22, 22))
        mark.setToolTip(tr(dict(IGNORE_PLACES).get(place, "All")) if place else tr("All places"))
        mark.setStyleSheet("background: transparent;")
        line.addWidget(mark)
        name = QLabel(entry["name"])
        name.setStyleSheet(NAME_CSS)
        name.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        line.addWidget(name, 1)
        if not place:
            every = QLabel(tr("All places"))
            every.setStyleSheet(QUIET)
            line.addWidget(every)
        tag = QLabel(tr("YOUR BOT") if entry.get("tag") == "your bot" else tr("ADDED"))
        tag.setStyleSheet(TAG_CSS)
        tag.setFixedHeight(22)
        line.addWidget(tag, 0, Qt.AlignmentFlag.AlignVCenter)
        if entry.get("tag") != "your bot":
            remove = _remove_pill("Remove", small=True)
            remove.setToolTip(tr("Take {name} off the Ignore List", name=entry["name"]))
            remove.clicked.connect(lambda: self._remove_ignored(entry["name"], place))
            line.addWidget(remove)
        return card

    # Filling ----------------------------------------------------------------------------------------------

    def fill_all(self) -> None:
        self._filling = True
        try:
            self.fill_commands(self.picked)
            self.fill_stats()
            self._timed_due = True  # (Dew, build 19) the timed rows are made when Timed Actions shows
            for key, filler in (("account", self._fill_account), ("timed", self._fill_timed_settings),
                                ("points", self._fill_points), ("games", self._fill_games),
                                ("levels", self._fill_levels)):
                if key in self._made:  # a page not opened yet is filled when it's made
                    filler()
            if "timed" in self._made and PAGES[self.pages.currentIndex()][0] == "timed":
                self.fill_timed()
            self._name_points()
        finally:
            self._filling = False

    def _fill_account(self) -> None:
        self.bot_on.setChecked(self.data["enabled"])
        self._show_account()
        self.typo_help.setChecked(self.data.get("typo_help", True))
        streak = self.data.get("streak") or {}
        self.streak_on.setChecked(streak.get("enabled", True))
        self.streak_text.setText(streak.get("text") or _bot().STREAK_TEXT)
        self.streak_text.setVisible(self.streak_on.isChecked())
        first = self.data.get("first") or {}
        self.first_on.setChecked(first.get("enabled", False))
        self.first_text.setText(first.get("text") or _bot().FIRST_TEXT)
        self.first_text.setVisible(self.first_on.isChecked())
        thanks = self.data.get("thanks") or {}
        self.thanks_on.setChecked(thanks.get("enabled", False))
        for kind, edit in self.thanks_text.items():
            edit.setText(thanks.get(kind, _bot().THANKS_TEXT[kind]) or "")
        for edit in (self.streak_text, self.first_text, *self.thanks_text.values()):
            edit.setCursorPosition(0)  # (Lichen, Ubuntu build 21) a long line shows its start, not "elcome back"
        self.thanks_box.setVisible(self.thanks_on.isChecked())
        self._show_taken()

    def _show_taken(self) -> None:
        """(user 2026-12-22 "main thing is to not have overlaps") what Tools > AI sends says so here. The switch turns the
        message on or off whoever sends it, and the words stay yours: the AI starts from them."""
        for kinds, note in ((("back",), self.streak_ai), (("first",), self.first_ai),
                            (_bot().THANKS_KINDS, self.thanks_ai)):
            places = list(dict.fromkeys(place for kind in kinds for place in _bot().ai_took(kind)))
            note.setText(tr("The AI sends this on {places} (Tools › Chat › AI), starting from your words.",
                            places=", ".join(_bot().PLACE_NAMES.get(p, "TikTok") for p in places)))
            note.setVisible(bool(places))

    def _fill_timed_settings(self) -> None:
        timed = self.data["timed"]
        self.timed_on.setChecked(timed["enabled"])
        self.every.setValue(timed["every_min"])
        self.min_lines.setValue(timed["min_lines"])
        self.shuffle.setChecked(timed["shuffle"])
        self.skip_used.setChecked(bool(timed.get("skip_if_used_s", 300)))
        self.pause_breaks.setChecked(timed.get("pause_on_breaks", True))

    def _fill_points(self) -> None:
        points = self.data["points"]
        self.points_on.setChecked(points["enabled"])
        self.points_name.setText(points["name"])
        self.amount.setValue(points["amount"])
        self.give_every.setValue(points["every_min"])
        self.active.setValue(points["active_min"])
        self.per_message.setValue(points["per_message"])
        for key, edit in self.words.items():
            edit.setText(points[key])
        self.top_count.setValue(points["top_count"])
        for place, switch in self.point_places.items():
            switch.setChecked(place in points["places"])

    def _fill_games(self) -> None:
        games = self.data.get("games") or _bot().chat_games.clean({})
        self.games_on.setChecked(games["enabled"])
        self.games_live.setChecked(games["live_only"])
        self.min_bet.setValue(games["min_bet"])
        self.max_bet.setValue(games["max_bet"])
        self.game_wait.setValue(games["cooldown_s"])
        self.loss_limit.setValue(games["loss_limit"])
        self.win_chance.setValue(games["win_chance"])
        self.pot_open.setValue(games["pot_join_s"])
        self.heist_chance.setValue(games["heist_chance"])
        self.heist_open.setValue(games["heist_join_s"])
        self.bingo_prize.setValue(games["bingo_prize"])
        self.bingo_open.setValue(games["bingo_s"])
        self.bingo_emotes.setText(games["bingo_emotes"])
        for game, switch in self.game_switches.items():
            switch.setChecked(games["on"][game])
            self.game_words[game].setText(games["words"][game])

    def fill_ignored(self, fresh: bool = False) -> None:
        """The Ignore List tab from the list as kept (fresh: read the file and your bot names again)."""
        from sprigcast import ignored

        if fresh:
            ignored.forget()
        data = ignored.load()
        for switch, key in ((self.known_bots, "known_bots"), (self.own_account, "own_account")):
            switch.blockSignals(True)
            switch.setChecked(bool(data[key]))
            switch.blockSignals(False)
        self._clear(self.ignore_rows)
        shown = ignored.entries()
        for entry in shown:
            self.ignore_rows.addWidget(self._ignored_row(entry))
        self.ignore_rows.addStretch(1)
        self.no_ignored.setVisible(not shown)

    def _add_ignored(self) -> None:
        from sprigcast import ignored

        typed = self.ignore_name.text()
        name = ignored.clean(typed)
        if not name:
            if typed.strip():
                self._say(tr("That isn't a name SprigCast can match. Use letters, numbers, _ . or -"), warn=True)
            self.ignore_name.setFocus()
            return
        place = self.ignore_place.value()
        if not ignored.add(name, place):
            self._say(tr("{name} is already on the Ignore List.", name=name))
        else:
            self._say("")
            self.ignore_name.clear()
        self.fill_ignored()
        self.ignore_name.setFocus()

    def _remove_ignored(self, name: str, place: str) -> None:
        from sprigcast import ignored

        ignored.remove(name, place)
        self._say("")
        self.fill_ignored()

    def _keep_ignored(self, change: dict) -> None:
        from sprigcast import ignored

        ignored.save(change)

    def _name_points(self) -> None:
        name = self.data["points"]["name"]
        if "leaders" in self._made:  # (made on first use)
            self.period.chip("points").setText(name)
            from sprigcast.app.segmented import room_for_bold

            room_for_bold(self.period.chip("points"))
            self.change_unit.setText(name.lower())
        self.cost_unit.setText(name.lower())
        self.cost_row.setVisible(self.data["points"]["enabled"])

    def _show_account(self) -> None:
        if "account" not in self._made:
            return  # filled when Bot Account is first opened
        for platform, row in self.bot_rows.items():
            login = _bot().bot_account(platform)
            waiting = self.code is not None if platform == "twitch" else platform in self.flows
            row.status.setText(tr("Signed in as {name}", name=login) if login
                               else tr("Waiting for you to sign in…") if waiting else tr("Not signed in"))
            row.sign_out.setVisible(bool(login))
            row.sign_in.setVisible(not login and not (waiting and platform != "twitch"))
            row.sign_in.setEnabled(not waiting)
            row.open_page.setVisible(waiting)
            row.cancel.setVisible(waiting and platform != "twitch")
        self.code_card.setVisible(self.code is not None)

    def _clear(self, layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()

    def fill_commands(self, keep: str | None = None) -> None:
        shown = self.command_list.isVisible()
        if shown:  # rows made out of sight are laid out and styled once, as the list shows again
            self.command_list.hide()
        try:
            self._fill_commands(keep)
        finally:
            if shown:
                self.command_list.show()

    def _fill_commands(self, keep: str | None) -> None:
        self._clear(self.command_rows)
        self.rows: dict[str, CommandRow] = {}
        self.command_groups: dict[str, GroupHeader] = {}
        self.command_members: dict[str, list] = {}
        folded = _folded("commands")
        names = []
        for group, commands in _bot().grouped(self.data["commands"]):
            members = self.command_members[group] = []
            header = GroupHeader(tr(group) if group else tr(_bot().NO_GROUP), len(commands), group in folded,
                                 lambda shut, g=group, m=members: self._fold("commands", g, shut, m))
            self.command_rows.addWidget(header)
            self.command_groups[group] = header
            for command in commands:
                row = CommandRow(command, self, self.command_list)
                self.command_rows.addWidget(row)
                if group in folded:  # (shown ones show with the list: a setVisible each cost ~0.7 ms)
                    row.hide()
                self.rows[command["name"]] = row
                members.append(row)
                names.append(command["name"])
        self.command_rows.addStretch(1)
        self.no_commands.setVisible(not self.data["commands"])
        self.no_commands_add.setVisible(not self.data["commands"])
        self.command_scroll.setVisible(bool(self.data["commands"]))
        if keep is None or (keep and keep not in names):
            keep = names[0] if names else ""
        self.pick(keep)
        if hasattr(self, "_refused_timer"):
            self.show_refused(force=True)

    def _fold(self, what: str, group: str, shut: bool, members: list) -> None:
        for row in members:
            row.setVisible(not shut)
        folded = _folded(what)
        _keep_folded(what, folded | {group} if shut else folded - {group})

    def _add_presets(self) -> None:
        have = {w for c in self.data["commands"] for w in (c["name"], *c["aliases"])}
        from sprigcast.app.ready_made import ReadyMadeDialog

        try:
            helpers_on = _bot().helpers()
        except Exception:  # noqa: BLE001 - no Stream Helpers: the cards show the commands only
            helpers_on = {}
        pop = ReadyMadeDialog(self, have, helpers_on)  # (Petal seven-ready) cards, groups left, a sample right
        if not pop.exec():
            return
        switches = pop.chosen_switches()
        if switches:  # (Fir) a helper word is a switch, not a row in the list
            _bot().set_helpers(**{key: True for key in switches})
        data, added = _bot().add_presets(self.data, pop.chosen())
        if not added and switches:
            self._say(tr("Turned on {count} chat words.", count=len(switches)) if len(switches) > 1
                      else tr("Turned on that chat word."))
        if added and self._keep(data):
            self.fill_commands(added[0])
            self._say(tr("Added {count} commands.", count=len(added)) if len(added) > 1
                      else tr("Added !{name}.", name=added[0]))

    def fill_timed(self) -> None:
        self._page("timed")  # (made the first time it's asked for)
        self._timed_due = False
        self._clear(self.timed_rows)
        folded = _folded("timed")
        self.timed_groups: dict[str, GroupHeader] = {}
        self.timed_by_id: dict[str, QFrame] = {}
        for group, items in _bot().grouped(self.data["timed"]["items"], key="text"):
            members = []
            header = GroupHeader(tr(group) if group else tr("My Messages"), len(items), group in folded,
                                 lambda shut, g=group, m=members: self._fold("timed", g, shut, m))
            self.timed_rows.addWidget(header)
            self.timed_groups[group] = header
            for item in items:
                row = self._timed_row(item)
                self.timed_by_id[item["id"]] = row
                self.timed_rows.addWidget(row)  # placed first, then hidden if its group is folded (never a window)
                if group in folded:
                    row.hide()
                members.append(row)
        self.timed_rows.addStretch(1)
        self.no_timed.setVisible(not self.data["timed"]["items"])
        self.no_timed_add.setVisible(not self.data["timed"]["items"])
        self.timed_scroll.setVisible(bool(self.data["timed"]["items"]))
        if hasattr(self, "_refused_timer"):
            self.show_refused(force=True)

    def _timed_row(self, item: dict) -> QFrame:
        row = QFrame()
        row.setObjectName("timedRow")
        row.setStyleSheet(f"#timedRow {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                          " border-radius: 10px; }")
        # (user 2026-12-17 "check other areas") the message gets the whole first line; Edit, the place tiles, the
        # switch and remove sit on the line under it, so neither the words nor the four tiles are squeezed
        rows = QVBoxLayout(row)
        rows.setContentsMargins(8, 6, 8, 6)
        rows.setSpacing(6)
        first = QHBoxLayout()
        rows.addLayout(first)
        line = QHBoxLayout()
        line.setSpacing(8)
        rows.addLayout(line)
        text = QLineEdit(item["text"])
        text.setStyleSheet(FIELD_STYLE)
        text.setFixedHeight(34)
        text.setMaxLength(_bot().REPLY_MAX)
        text.setPlaceholderText(tr("Stay hydrated!"))
        text.setCursorPosition(0)
        first.addWidget(text, 1)

        # (user 2026-12-13) each place's own words in the Replies pop-up, as a command's
        edit = _pill("Edit", theme.RESET_COLORS, "Each place's own message, under its own limit, with fill-ins",
                     small=True)
        edit.setStyleSheet(edit.styleSheet() + "QPushButton { padding: 4px 14px; border-radius: 11px; }")
        line.addWidget(edit)
        chips = PlaceChips(item["places"], size=20)
        line.addWidget(chips)
        line.addStretch(1)
        on = Switch()
        on.setChecked(item["enabled"])
        on.setToolTip(tr("On: it's in the round"))
        on.setAccessibleName(tr("On"))
        on.setCursor(Qt.CursorShape.PointingHandCursor)
        line.addWidget(on)
        drop = QPushButton()
        theme.make_cross(drop, 26)
        drop.setToolTip(tr("Remove this message"))
        drop.setAccessibleName(tr("Remove"))
        drop.setAutoDefault(False)
        line.addWidget(drop)
        key = item["id"]

        def show_own() -> None:
            entry = next((i for i in self.data["timed"]["items"] if i["id"] == key), item)
            own = bool(entry.get("texts"))
            text.setReadOnly(own)  # different on each place: changed in the pop-up only
            places = chips.places() or _start()
            notes = [f"{dict(SAY_PLACES)[p]} {n}" for p, n, _over in summary_text(text.text().strip(),
                                                                                entry.get("texts") or {}, places)]
            # (Dew, build 18, F4; Petal) a long message was cut at the row's end with no way to read it: the tip
            # holds the whole of it
            import textwrap

            whole = text.text().strip()
            room = text.width() - 20 if text.width() > 100 else 300  # (not laid out yet: about a row's room)
            cut = bool(whole) and text.fontMetrics().horizontalAdvance(whole) > room
            head = (textwrap.fill(whole, 60) + "\n\n") if cut else ""
            text.setToolTip(head + (tr("Different on each place: press Edit.") + "\n" if own else "")
                            + "\n".join(notes))

        def changed() -> None:
            entry = next((i for i in self.data["timed"]["items"] if i["id"] == key), None)
            now = {"text": text.text().strip(), "places": chips.places() or _start(), "enabled": on.isChecked()}
            if entry is None or all(entry.get(k) == v for k, v in now.items()):
                show_own()
                return  # (focus leaving an unchanged box)
            entry.update(now)
            show_own()
            if now["text"]:
                self._keep_later.start()

        def write() -> None:
            entry = next((i for i in self.data["timed"]["items"] if i["id"] == key), None)
            if entry is None:
                return
            places = chips.places() or _start()
            shared = text.text().strip()
            own = entry.get("texts") or {}
            texts = {p: own.get(p) or shared for p in places if own.get(p) or shared}
            groups = {i.get("group") or "" for i in self.data["timed"]["items"]}
            pop = RepliesDialog(self, texts, places, timed=True, group=entry.get("group") or "", groups=groups)
            if not pop.exec():
                return
            shared, own = split_texts(pop.texts(), places)
            entry["texts"] = own
            if pop.group_name() != (entry.get("group") or ""):
                entry["group"] = pop.group_name()
                self._keep_later.start()
                QTimer.singleShot(0, self, self.fill_timed)  # it moves to its group
            text.setText(shared)
            text.setCursorPosition(0)
            entry["text"] = ""  # so changed() keeps it
            changed()

        edit.clicked.connect(write)

        text.editingFinished.connect(changed)
        for chip in chips.chips.values():
            chip.toggled.connect(lambda _on: changed())
        on.toggled.connect(lambda _on: changed())
        drop.clicked.connect(lambda: self._remove_timed(key))
        show_own()
        row.refused = _refused_note()  # (Fir 2026-12-19) a place turned its last one down
        row.refused.setWordWrap(True)
        rows.addWidget(row.refused)
        row.text_box = text
        row.edit_button = edit
        return row

    def fill_leaders(self) -> None:
        self._clear(self.leader_rows)
        period = self.period.value()
        rows = _bot().leaders(period, 10)
        for n, entry in enumerate(rows, 1):
            line = QFrame()
            line.setObjectName("leaderRow")
            line.setStyleSheet(f"#leaderRow {{ background: {theme.CHROME}; border: 1px solid {theme.EDGE};"
                               " border-radius: 10px; }")
            line.setFixedHeight(40)
            box = QHBoxLayout(line)
            box.setContentsMargins(12, 0, 14, 0)
            box.setSpacing(10)
            rank = QLabel(str(n))
            rank.setFixedWidth(22)
            gold = ({1: "#e8c25a", 2: "#c8d0cc", 3: "#d79a62"} if theme.mode_in_use != "light"
                    else {1: "#a8760a", 2: "#5d6a64", 3: "#9a5424"}).get(n, theme.LABEL)
            rank.setStyleSheet(f"color: {gold}; font-size: 15px; font-weight: 900; background: transparent;")
            box.addWidget(rank)
            name = QLabel(entry["name"])
            name.setStyleSheet(NAME_CSS)
            box.addWidget(name, 1)
            score = QLabel(f"{entry['score']:,}")
            score.setStyleSheet(f"color: {theme.ACCENT}; font-size: 14px; font-weight: 800; background: transparent;")
            box.addWidget(score)
            self.leader_rows.addWidget(line)
        if not rows:
            empty = QLabel(tr("No one yet. Viewers show up here once they earn {name} while you're live.",
                              name=self.data["points"]["name"].lower()))
            empty.setWordWrap(True)
            empty.setStyleSheet(f"color: {theme.TEXT}; font-weight: 600; background: transparent;")
            self.leader_rows.addWidget(empty)
        self.leader_rows.addStretch(1)
        typed = self.viewer.currentText()
        self.viewer.clear()
        for entry in _bot().leaders("points", 200):
            self.viewer.addItem(entry["name"], entry["key"])
        self.viewer.setEditText(typed)

    # Commands ---------------------------------------------------------------------------------------------

    def pick(self, name: str) -> None:
        """Show a command in the editor ("" = a new one)."""
        self.picked = name
        for key, row in getattr(self, "rows", {}).items():
            row.show_picked(key == name)
        command = next((c for c in self.data["commands"] if c["name"] == name), None)
        was, self._filling = self._filling, True
        try:
            if command is None:
                self.edit_title.setText(tt("New Command"))
                from sprigcast.app import shown_places

                start = _bot().shared()
                command = {"name": "", "aliases": [], "reply": "", **start,
                           "places": shown_places.with_mine(start.get("places")),
                           "cost": 0, "location": "start",
                           "send_as": _answer_as()}
            else:
                self.edit_title.setText("!" + command["name"])
            self.name.setText(command["name"])
            self.aliases.setText(", ".join(command["aliases"]))
            self.shared, self.own = command["reply"], dict(command.get("replies") or {})
            self.group.clear()
            self.group.addItems(sorted({c.get("group") or "" for c in self.data["commands"] if c.get("group")}
                                       | {"Fun", "Chat Basics", "Mod Tools"}, key=str.lower))
            self.group.setEditText(command.get("group") or "")
            self.also = [dict(a) for a in command.get("also") or []]
            self._show_also(self.also[0] if self.also else {"kind": command.get("action") or ""})
            self._fill_works_in(command.get("blooms") or [])
            self.who.setCurrentIndex(max(0, self.who.findData(command["who"])))
            self.only_users.setText(", ".join(command.get("users") or []))
            self.where.setCurrentIndex(max(0, self.where.findData(command["location"])))
            self.send_as.setCurrentIndex(max(0, self.send_as.findData(command["send_as"])))
            self.places.set_places(command["places"])
            self.wait_all.setValue(command["cooldown_s"])
            self.wait_one.setValue(command["viewer_cooldown_s"])
            self.cost.setValue(command["cost"])
            self.says.setText(", ".join(command.get("says") or []))
            self.says_wait.setValue(command.get("says_cooldown_s", _bot().SAYS_COOLDOWN_S))
            self.edit_on.setChecked(bool(command.get("enabled", True)))
            self.edit_on.setVisible(bool(name))
        finally:
            self._filling = was
        self._more_summary()
        self.delete_button.setVisible(bool(name))
        self.problem.hide()
        self._says_changed()
        self._reply_changed()

    def _says_phrases(self) -> list[str]:
        return [p.strip() for p in self.says.text().split(",") if p.strip()][:_bot().SAYS_MAX]

    def _says_changed(self) -> None:
        """Phrases Wait only means something once there is a phrase (its room is kept, so nothing jumps)."""
        self.says_wait_col.setEnabled(bool(self._says_phrases()))

    def draft(self) -> dict:
        """The editor's command, as chat_bot keeps one."""
        old = next((c for c in self.data["commands"] if c["name"] == self.picked), {})
        return {**old, "name": self.name.text().strip().lstrip("!"),
                "aliases": [a.strip().lstrip("!") for a in self.aliases.text().split(",") if a.strip()],
                "reply": self.shared, "replies": dict(self.own), "places": self.places.places() or _start(),
                "who": self.who.currentData(), "location": self.where.currentData(),
                "send_as": self.send_as.currentData(), "cooldown_s": self.wait_all.value(),
                "viewer_cooldown_s": self.wait_one.value(), "cost": self.cost.value(),
                "enabled": old.get("enabled", True), "count": old.get("count", 0),
                "group": self.group.currentText().strip(), "blooms": list(self.works_in.currentData() or []),
                "says": self._says_phrases(), "says_cooldown_s": self.says_wait.value(),
                "users": self._only_users(), **self._also_draft()}

    # Also Does, Works In and Test Chat (user 2026-12-16, Chat Bot upgrades) ------------------------------------

    def _also_draft(self) -> dict:
        """"also": the first one as the editor shows it, then the rest as they were; "action" the first an older
        build knows (chat_bot reads "also" first)."""
        kind = self.action.currentData() or ""
        first = [{"kind": kind, "target": self.also_target if kind in TARGET_SAYS else "",
                  "cooldown_s": self.action_wait.value(), "who": self.action_for.currentData(),
                  **({"back_s": self.go_back.value()}
                     if kind in _bot().BACK_KINDS and self.go_back.value() else {})}] if kind else []
        also = first + [dict(a) for a in self.also[1:]]
        return {"also": also, "action": next((a["kind"] for a in also if a["kind"] in _bot().ACTIONS), "")}

    def _show_also(self, first: dict) -> None:
        self._kind = first.get("kind") or ""
        self.also_target = first.get("target") or ""
        self.action.setCurrentIndex(max(0, self.action.findData(self._kind)))
        self.action_wait.setValue(int(first.get("cooldown_s") or 0))
        self.go_back.setValue(int(first.get("back_s") or 0))
        default = "moderators" if self._kind in ("bloom", "timeout", "ban") else "everyone"
        self.action_for.setCurrentIndex(max(0, self.action_for.findData(first.get("who") or default)))
        self._name_targets()

    def _name_targets(self) -> None:
        """The picked sound, card or bloom is named in its own choice; the others say "…" (asks which)."""
        for kind, words in TARGET_PICKS:
            index = self.action.findData(kind)
            picked = kind == self._kind and self.also_target
            self.action.setItemText(index, tr(TARGET_SAYS[kind], name=self.also_target) if picked else tr(words))
        acts = bool(self._kind)
        self.action_wait.setEnabled(acts)
        self.action_for.setEnabled(acts)
        self.go_back_box.setVisible(self._kind in _bot().BACK_KINDS)

    def _action_picked(self, index: int) -> None:
        kind = self.action.itemData(index) or ""
        if kind in TARGET_SAYS:
            name = self.ask_target(kind)
            if not name:  # nothing picked: as it was
                self.action.setCurrentIndex(max(0, self.action.findData(self._kind)))
                return
            self.also_target = name
        else:
            self.also_target = ""
        if kind != self._kind:  # bloom switches and mod actions start Moderators only (chat_bot's default too)
            default = "moderators" if kind in ("bloom", "timeout", "ban") else "everyone"
            self.action_for.setCurrentIndex(max(0, self.action_for.findData(default)))
        self._kind = kind
        self._name_targets()

    def _quick_sound(self) -> None:
        """The speaker tile beside Also Does: pick a sound and the command plays it (Also Does = Play a Sound)."""
        name = self.ask_target("sound")
        if not name:
            return
        if self._kind != "sound":
            self.action_for.setCurrentIndex(max(0, self.action_for.findData("everyone")))
        self._kind, self.also_target = "sound", name
        self.action.setCurrentIndex(max(0, self.action.findData("sound")))
        self._name_targets()

    def _only_users(self) -> list[str]:
        """Only These Viewers as typed: commas or spaces between names (chat_bot.save tidies them)."""
        return [n for n in self.only_users.text().replace(",", " ").split() if n][:25]

    def target_names(self, kind: str) -> list[str]:
        """Your garden's sound files (sound), other leaves (card) or blooms, one shape each (bloom), by name A-Z."""
        garden = getattr(self.parent(), "collection", None)
        if garden is None:
            return []
        if kind == "filter":  # "<source> / <filter>", each source's own filters (a canvas's own ones too)
            out = set()
            for c in garden.sources:
                lists = [getattr(c, "filters", None) or []] + list((getattr(c, "canvas_filters", None) or {}).values())
                for f in (f for one in lists for f in one):
                    out.add(f"{c.name}{FILTER_SPLIT}{f.name}")
            return sorted(out, key=str.lower)
        if kind == "bloom":
            shows = [s for s in garden.scenes if s.kind == "show"]
            ids = {s.id for s in shows}
            names = [s.name for s in shows if s.linked_to not in ids]  # a twin on the other canvas goes with it
        else:
            sounds = ("audio_input", "audio_output", "app_audio")
            names = [c.name for c in garden.sources
                     if c.kind not in sounds and (c.kind == "media") == (kind == "sound")]
        return sorted(set(names), key=str.lower)

    def ask_target(self, kind: str) -> str:
        """Which sound, card or bloom: a menu under Also Does. "" when there's none or nothing was picked."""
        names = self.target_names(kind)
        if not names:
            self._problem(tr(TARGET_NONE[kind]))
            return ""
        from sprigcast.app.menu_look import V1Menu

        menu = V1Menu(self)
        if kind == "filter":  # a source picker, then that source's filters (user/Fir: "a source then its filters")
            sources: dict[str, list[str]] = {}
            for name in names:
                source, _, filt = name.partition(FILTER_SPLIT)
                sources.setdefault(source, []).append(filt)
            for source, filters in sources.items():
                sub = V1Menu(menu)
                sub.setTitle(source)
                for filt in filters:
                    act = sub.addAction(filt)
                    act.setData(f"{source}{FILTER_SPLIT}{filt}")
                    if act.data() == self.also_target:
                        act.setCheckable(True)
                        act.setChecked(True)
                menu.addMenu(sub)
            chosen = menu.exec(self.action.mapToGlobal(self.action.rect().bottomLeft()))
            return str(chosen.data()) if chosen is not None else ""
        for name in names:
            act = menu.addAction(name)
            act.setData(name)
            if name == self.also_target:
                act.setCheckable(True)
                act.setChecked(True)
        chosen = menu.exec(self.action.mapToGlobal(self.action.rect().bottomLeft()))
        return str(chosen.data()) if chosen is not None else ""

    def _fill_works_in(self, blooms: list[str]) -> None:
        self.works_in.clear()
        self.works_in.addItem(tr("Every Bloom"), [])
        for name in self.target_names("bloom"):
            self.works_in.addItem(name, [name])
        if blooms:
            wanted = [b.lower() for b in blooms]
            at = next((i for i in range(self.works_in.count())
                       if [b.lower() for b in self.works_in.itemData(i) or []] == wanted), -1)
            if at < 0:  # more than one, or a bloom not in this garden: kept as it is
                self.works_in.addItem(", ".join(blooms), list(blooms))
                at = self.works_in.count() - 1
            self.works_in.setCurrentIndex(at)

    def test_chat(self) -> None:
        """chat_bot.try_line on a worker (a Sap reads the web); the answer under the line."""
        text = self.test_line.text().strip()
        if not text:  # empty: the command in the editor
            name = self.name.text().strip().lstrip("!")
            if not name:
                return
            text = "!" + name
            self.test_line.setText(text)
        place = (self.test_places.places() or _start())[0]
        who = self.test_who.currentData()
        bot = _bot()
        self.test_button.setEnabled(False)

        def back(result, error) -> None:
            self.test_button.setEnabled(True)
            if error is not None:
                result = {"reply": "", "does": [], "why": tr("Couldn't test it: {why}", why=str(error))}
            reply = result.get("reply") or ""
            if reply:
                self.test_reply.setText(reply)
                self.test_reply.setStyleSheet(NAME_CSS)
            else:
                self.test_reply.setText(tr(result.get("why") or "No answer."))
                self.test_reply.setStyleSheet(NOTE_CSS + f"color: {theme.LABEL};")
            self.test_mark.setVisible(bool(reply))
            self.test_reply.show()
            does = result.get("does") or []
            self.test_does.setText(tr("Also does: {what}", what=" · ".join(does)))
            self.test_does.setVisible(bool(does))

        from sprigcast import chat_extras

        taken, on_air = bot.plugin_words(), chat_extras.blooms_on_air()  # read here: the helper never reads the window
        deaths = bot.deaths_now()
        self.run(lambda: bot.try_line(text, place, who, taken=taken, on_air=on_air, deaths=deaths), back)

    def _reply_changed(self) -> None:
        if not hasattr(self, "places"):
            return
        places = self.places.places()
        notes = {p: (n, over) for p, n, over in summary_text(self.shared, self.own, places)} if self.shared else {}
        for place, count in self.place_counts.items():
            note, over = notes.get(place, ("", False))
            count.setText(note.split(" · ")[0])
            count.setStyleSheet(QUIET.replace(theme.LABEL, theme.WARN) if over else QUIET)
            count.setToolTip(tr("Goes out as {note}", note=note.split(" · ", 1)[-1]) if " · " in note else "")
        self.write_button.setToolTip(self.shared or tr("Each place's own message, under its own limit, with "
                                                       "fill-ins and what viewers will see"))
        self.write_button.setText(tt("Edit Replies") if self.shared else tt("Write Replies"))

    def _write_replies(self) -> None:
        places = self.places.places() or _start()
        texts = {p: self.own.get(p) or self.shared for p, _ in SAY_PLACES if p in places and (self.own.get(p) or self.shared)}
        pop = RepliesDialog(self, texts, places, self.name.text().strip().lstrip("!").lower())
        if pop.exec():
            self.shared, self.own = split_texts(pop.texts(), places)
            self.problem.hide()
            self._reply_changed()

    def _apply_command(self) -> None:
        command = self.draft()
        commands = [c for c in self.data["commands"] if c["name"] != self.picked] + [command]
        was = next((c for c in self.data["commands"] if c["name"] == self.picked), None)
        if self._keep({**self.data, "commands": commands}, self.problem):
            name = command["name"].lower()
            if not self._redo_row(was, name):
                self.fill_commands(name)
            self._say(tr("Saved !{name}.", name=name))

    def _redo_row(self, was: dict | None, name: str) -> bool:
        """(Dew, build 15: Apply froze 0.8 s rebuilding every row) the saved command's own row made again where it
        is, when its name and group stayed the same; False: the list needs filling again (a new name moves it)."""
        saved = next((c for c in self.data["commands"] if c["name"] == name), None)
        old = getattr(self, "rows", {}).get(name)
        if saved is None or old is None or was is None or was["name"] != name \
                or (was.get("group") or "") != (saved.get("group") or ""):
            return False
        members = self.command_members.get(saved.get("group") or "")
        index = self.command_rows.indexOf(old)
        if members is None or old not in members or index < 0:
            return False
        row = CommandRow(saved, self, self.command_list)
        row.setVisible(old.isVisibleTo(self.command_list))
        self.command_rows.insertWidget(index, row)
        members[members.index(old)] = row
        self.rows[name] = row
        self.command_rows.removeWidget(old)
        old.hide()
        old.deleteLater()
        self.pick(name)
        return True

    def _delete_command(self) -> None:
        name = self.picked
        if not name:
            return
        from sprigcast.app.message import confirm

        if not confirm(self, tr("Delete Command"), tr("Delete !{name}? Viewers can't use it any more.", name=name),
                       tr("Delete"), tr("Keep")):
            return
        if self._keep({**self.data, "commands": [c for c in self.data["commands"] if c["name"] != name]}):
            self.fill_commands()
            self._say(tr("Deleted !{name}.", name=name))

    def turn_command(self, name: str, on: bool) -> None:
        commands = [{**c, "enabled": on} if c["name"] == name else c for c in self.data["commands"]]
        if self._keep({**self.data, "commands": commands}):
            self._say(tr("!{name} is on.", name=name) if on else tr("!{name} is off.", name=name))

    # Timed ------------------------------------------------------------------------------------------------

    def _add_timed(self) -> None:
        items = self.data["timed"]["items"]
        key = f"t{len(items) + 1}"
        while any(i["id"] == key for i in items):
            key += "x"
        item = {"id": key, "text": "", "places": _start(), "enabled": True, "send_as": _answer_as(), "group": ""}
        items.append(item)
        self.fill_timed()  # a new one starts in My Messages, at the top of it (no words yet)
        row = self.timed_by_id[key]
        if not row.isVisible() and "" in self.timed_groups and self.timed_groups[""].folded:
            self.timed_groups[""].click()  # its group was folded shut: open it to type in
        self.no_timed.hide()
        self.no_timed_add.hide()
        self.timed_scroll.show()
        row.text_box.setFocus()

    def _remove_timed(self, key: str) -> None:
        self.data["timed"]["items"] = [i for i in self.data["timed"]["items"] if i["id"] != key]
        self._keep_settings()
        self.fill_timed()

    def _import_streambridge(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(self, tr("StreamBridge Settings"), "",
                                              tr("StreamBridge settings (bridge.local.json);;JSON (*.json)"))
        if not path:
            return
        try:
            brought = _bot().import_streambridge(path)
        except ValueError as exc:
            self._say(str(exc), warn=True)
            return
        added = len(brought["timed"]["items"]) - len(self.data["timed"]["items"])
        if self._keep({**self.data, "timed": brought["timed"]}):
            self.fill_all()
            self._say(tr("Brought in {n} messages from StreamBridge.", n=added))

    # Settings (Timed, Points, Bot on) ---------------------------------------------------------------------

    def _turn_bot(self, on: bool) -> None:
        if not self._filling and self._keep({**self.data, "enabled": on}):
            self._say(tr("The chat bot is on.") if on else tr("The chat bot is off."))

    def _settings_changed(self, *_args) -> None:
        if not self._filling:
            self._keep_later.start()

    def _keep_settings(self) -> None:
        self._keep_later.stop()
        made = self._made
        timed, points, games = self.data["timed"], self.data["points"], self.data.get("games") or {}
        if "timed" in made:  # a page never opened keeps its settings as saved
            timed = {**timed, "enabled": self.timed_on.isChecked(), "every_min": self.every.value(),
                     "min_lines": self.min_lines.value(), "shuffle": self.shuffle.isChecked(),
                     "skip_if_used_s": (timed.get("skip_if_used_s") or 300) if self.skip_used.isChecked() else 0,
                     "pause_on_breaks": self.pause_breaks.isChecked()}
        timed = {**timed, "items": [i for i in self.data["timed"]["items"] if i["text"].strip()]}
        if "points" in made:
            points = {**points, "enabled": self.points_on.isChecked(),
                      "name": self.points_name.text().strip() or points["name"],
                      "amount": self.amount.value(), "every_min": self.give_every.value(),
                      "active_min": self.active.value(), "per_message": self.per_message.value(),
                      "top_count": self.top_count.value(),
                      "places": [p for p, s in self.point_places.items() if s.isChecked()],
                      **{k: e.text().strip().lstrip("!") or points[k] for k, e in self.words.items()}}
        unsaved = [i for i in self.data["timed"]["items"] if not i["text"].strip()]
        extra = {}
        if "account" in made:
            extra = {"typo_help": self.typo_help.isChecked(),
                     "streak": {**(self.data.get("streak") or {}), "enabled": self.streak_on.isChecked(),
                                "text": self.streak_text.text().strip() or _bot().STREAK_TEXT},
                     "first": {"enabled": self.first_on.isChecked(),
                               "text": self.first_text.text().strip() or _bot().FIRST_TEXT},
                     "thanks": {**(self.data.get("thanks") or {}), "enabled": self.thanks_on.isChecked(),
                                **{kind: edit.text().strip() for kind, edit in self.thanks_text.items()}}}
        if "games" in made:
            old = games
            games = {**old, "enabled": self.games_on.isChecked(), "live_only": self.games_live.isChecked(),
                     "min_bet": self.min_bet.value(), "max_bet": max(self.min_bet.value(), self.max_bet.value()),
                     "cooldown_s": self.game_wait.value(), "win_chance": self.win_chance.value(),
                     "loss_limit": self.loss_limit.value(),
                     "pot_join_s": self.pot_open.value(),
                     "heist_chance": self.heist_chance.value(), "heist_join_s": self.heist_open.value(),
                     "bingo_prize": self.bingo_prize.value(), "bingo_s": self.bingo_open.value(),
                     "bingo_emotes": self.bingo_emotes.text(),
                     "on": {g: s.isChecked() for g, s in self.game_switches.items()},
                     "words": {g: e.text().strip().lstrip("!") or (old.get("words") or {}).get(g) or _bot().chat_games.DEFAULTS["words"][g]
                               for g, e in self.game_words.items()}}
        if "levels" in made:
            extra["levels"] = self._levels_values()
        if "walkons" in made:
            extra["walk_ons"] = self._walk_ons_values()
        if self._keep({**self.data, "timed": timed, "points": points, "games": games, **extra}):
            self.data["timed"]["items"] += unsaved  # a new message still being typed stays in the list
            self._name_points()
            self._say(tr("Saved."))

    # Points -----------------------------------------------------------------------------------------------

    def _change_points(self, sign: int) -> None:
        name = self.viewer.currentText().strip().lstrip("@")
        if not name:
            self._say(tr("Pick or type a viewer first."), warn=True)
            return
        index = self.viewer.findText(name, Qt.MatchFlag.MatchFixedString)
        key = self.viewer.itemData(index) if index >= 0 else f"twitch:{name.lower()}"
        left = _bot().add_points(key, sign * self.change.value(), name if index < 0 else "")
        _bot().save_points()
        unit = self.data["points"]["name"].lower()
        self._say(tr("{name} has {n} {unit} now.", name=name, n=f"{left:,}", unit=unit))
        self.fill_leaders()

    def _reset(self, what: str) -> None:
        from sprigcast.app.message import confirm

        text = (tr("Start this month's list fresh? Everyone keeps the points they have.") if what == "month"
                else tr("Take everyone's points away and empty every list? This can't be undone."))
        if not confirm(self, tr("Start Fresh"), text, tr("Reset"), tr("Keep")):
            return
        _bot().reset_points(what)
        self.fill_leaders()
        self._say(tr("This month's list starts fresh.") if what == "month" else tr("Everyone starts from zero."))

    # The bot account --------------------------------------------------------------------------------------

    def _sign_in(self, platform: str = "twitch") -> None:
        if platform != "twitch":
            self._sign_in_browser(platform)
            return
        self.sign_in.setEnabled(False)
        self._sign_say(tr("Asking Twitch for a code…"))

        def back(code, error) -> None:
            if error is not None:
                self.code = None
                self._show_account()
                self._sign_say(str(error), warn=True)
                return
            self.code = code
            self.code_words.setText(code.user_code)
            self.code_hint.setText(tr("Go to twitch.tv/activate, signed in as the bot, and type this code. "
                                      "SprigCast checks every few seconds."))
            self._sign_say("")
            self._show_account()
            self._poll.start(max(2, int(code.interval)) * 1000)

        self.run(lambda: _bot().sign_in_bot("twitch"), back)

    def _sign_in_browser(self, platform: str) -> None:
        """YouTube and Kick: the sign-in page opens in the browser; a worker waits for it to come back."""
        try:
            flow = _bot().sign_in_bot(platform)  # the UI thread: settings and the loopback server
        except Exception as exc:  # noqa: BLE001 (BotError, said in plain words)
            self._sign_say(str(exc), warn=True)
            return
        cancelled = threading.Event()
        self.flows[platform] = (flow, cancelled)
        QDesktopServices.openUrl(QUrl(flow.url))
        self._sign_say(tr("Pick the bot's channel on the Google page that opened. Not there? Press Open Page.")
                       if platform == "youtube" else
                       tr("Sign in as the bot on the Kick page that opened. Not there? Press Open Page."))
        self._show_account()

        def back(login, error) -> None:
            if self.flows.get(platform, (None,))[0] is not flow:
                return  # canceled, or the window closed
            self.flows.pop(platform, None)
            self.data = _bot().load()
            self._show_account()
            if error is None:
                self._sign_say(tr("The bot is signed in. Its replies come from {name} now.", name=login))
            elif _cancelled(error):
                self._sign_say("")
            else:
                self._sign_say(str(error), warn=True)

        self.run(lambda: _bot().finish_bot(flow, cancelled), back)

    def _cancel_sign_in(self, platform: str) -> None:
        waiting = self.flows.pop(platform, None)
        if waiting is not None:
            waiting[1].set()
        self._sign_say("")
        self._show_account()

    def _open_page(self, platform: str = "twitch") -> None:
        if platform == "twitch":
            if self.code is not None:
                QDesktopServices.openUrl(QUrl(self.code.verification_uri))
        elif platform in self.flows:
            QDesktopServices.openUrl(QUrl(self.flows[platform][0].url))

    def _check_sign_in(self) -> None:
        code = self.code
        if code is None or not self.isVisible():
            return

        def back(login, error) -> None:
            if self.code is not code:
                return
            if error is not None:
                from sprigcast.output import twitch_auth

                if isinstance(error, twitch_auth.Pending):
                    self._poll.start(max(2, int(code.interval)) * 1000)
                    return
                self.code = None
                self._show_account()
                self._sign_say(str(error), warn=True)
                return
            self.code = None
            self.data = _bot().load()
            self._show_account()
            self._sign_say(tr("The bot is signed in. Its replies come from {name} now.", name=login))

        self.run(lambda: _bot().poll_bot(code), back)

    def _sign_out(self, platform: str = "twitch") -> None:
        from sprigcast.app.message import confirm

        if not confirm(self, tr("Sign Out Bot"), tr("Sign the bot out? Replies come from your own account then."),
                       tr("Sign Out"), tr("Keep")):
            return
        if platform == "twitch":
            _bot().sign_out_bot("twitch")
            self.data = _bot().load()
            self._show_account()
            self._sign_say(tr("The bot is signed out."))
            return
        self.bot_rows[platform].sign_out.setEnabled(False)

        def back(_result, error) -> None:  # the place is asked to forget it too: a web call
            self.bot_rows[platform].sign_out.setEnabled(True)
            self.data = _bot().load()
            self._show_account()
            self._sign_say(str(error) if error is not None else tr("The bot is signed out."), warn=error is not None)

        self.run(lambda: _bot().sign_out_bot(platform), back)

    # Little things ----------------------------------------------------------------------------------------

    def _keep(self, data: dict, problem: QLabel | None = None) -> bool:
        """Save the bot's settings; a mistake is said in plain words (under the editor, or beside Done)."""
        try:
            self.data = _bot().save(data)
        except ValueError as exc:
            if problem is not None:
                self._problem(str(exc))
            else:
                self._say(str(exc), warn=True)
            return False
        if problem is not None:
            problem.hide()
        return True

    def _problem(self, words: str) -> None:
        self.problem.setText(words)
        self.problem.show()

    def _sign_say(self, words: str, warn: bool = False) -> None:
        self.sign_note.setText(words)
        self.sign_note.setStyleSheet(NOTE_CSS + f"color: {theme.WARN if warn else theme.TEXT};")
        self.sign_note.setVisible(bool(words))

    def _say(self, words: str, warn: bool = False) -> None:
        self.own_pc.setVisible(not words)  # a note takes its place while it shows
        self.note.setText(words)
        self.note.setStyleSheet(NOTE_CSS + f"color: {theme.WARN if warn else theme.TEXT};")
        self.note.setVisible(bool(words))

    def done(self, result: int) -> None:  # noqa: D401 (Qt naming)
        if self._keep_later.isActive():
            self._keep_settings()
        if "automod" in self._made and self.automod._keep_later.isActive():  # Auto Mod's last change, kept now
            self.automod.keep()
        self._poll.stop()
        self.code = None
        for _flow, cancelled in self.flows.values():
            cancelled.set()
        self.flows.clear()
        super().done(result)


from sprigcast.app.chat_bot_here import has_chat_bot  # noqa: E402,F401 (asked without this window: chat_bot_here)


def open_chat_bot(window, page: str = "commands") -> ChatBotWindow:
    from sprigcast.app.modal import modal

    card = ChatBotWindow(window, page=page)
    modal(card)
    return card


class _WrapCards(QWidget):
    """Cards side by side, each with its stretch (addWidget(card, stretch) as an QHBoxLayout takes them), the last
    one going under the others when the row hasn't room for all of them (Chat Bot › Levels › Shared: XP Rates,
    Level Curve and Titles). Its smallest width is the narrower layout's, so a window holding it (a QStackedWidget
    asks for its widest page even while it's hidden) never has to be as wide as three cards in a row."""

    GAP = 16

    def __init__(self, parent: QWidget | None = None):
        from PySide6.QtWidgets import QGridLayout

        super().__init__(parent)
        self._cards: list[tuple[QWidget, int, object]] = []
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(self.GAP)
        self._grid.setVerticalSpacing(self.GAP)
        self._grid.setSizeConstraint(QGridLayout.SizeConstraint.SetNoConstraint)  # its own minimumSizeHint rules
        self._under: bool | None = None

    def addWidget(self, card: QWidget, stretch: int = 0, alignment=None) -> None:  # noqa: N802 (as a box layout)
        self._cards.append((card, stretch, alignment))
        self._place(False, force=True)

    def _need(self) -> int:
        return sum(card.minimumSizeHint().width() for card, _s, _a in self._cards) + self.GAP * (len(self._cards) - 1)

    def _place(self, under: bool, force: bool = False) -> None:
        if under == self._under and not force:
            return
        self._under = under
        while self._grid.count():
            self._grid.takeAt(0)
        last = len(self._cards) - 1
        across = last if under and last > 0 else last + 1
        for column in range(4):
            self._grid.setColumnStretch(column, 0)
        for n, (card, stretch, _align) in enumerate(self._cards):
            if under and n == last and last > 0:
                self._grid.addWidget(card, 1, 0, 1, across, Qt.AlignmentFlag.AlignTop)
            else:
                self._grid.addWidget(card, 0, n, Qt.AlignmentFlag.AlignTop)
                self._grid.setColumnStretch(n, stretch or 1)
        self._grid.setRowStretch(2, 1)  # cards sit at the top

    def minimumSizeHint(self):  # noqa: N802
        from PySide6.QtCore import QSize

        hint = super().minimumSizeHint()
        if len(self._cards) < 2:
            return hint
        firsts = sum(c.minimumSizeHint().width() for c, _s, _a in self._cards[:-1]) + self.GAP * (len(self._cards) - 2)
        return QSize(max(firsts, self._cards[-1][0].minimumSizeHint().width()), hint.height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place(self.width() < self._need())
