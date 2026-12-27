"""Tools → Chat (0.8, Petal settings-07 item 1 + pc-08 "One Chat window", user OK 2026-12-23 10:03 PM CT): ONE window
for the Chat Bot, the AI and Rewards, with a rail in five groups (Start, Chat Bot, AI, Viewers, Safety).

The pages are today's: the Chat Bot, AI and Rewards windows still make them (all their saving and checking stays
theirs), but none of those windows opens any more. Each is made the first time one of its pages is picked, never
shown, and its card is put on the picked page; Done here keeps what each still has waiting. Two pages are new to
this window: Setup's shared defaults (chat_bot.shared / set_shared, Fir PR 2213) and Messages (chat_bot.messages /
set_message), so who, places and waits are set once for the Chat Bot and the AI, and each message says who sends it.

Light (user 2026-12-22 9:51 AM CT): only the page that opens first is made; the others when first picked; one window
instead of three, so only one is alive; closing frees all of it."""

from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import placed_in
from sprigcast.app import size_limits
from sprigcast.app.rail_window import RailWindow, heading
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)

START, BOT, AI, VIEWERS, SAFETY = "lime", "green", "teal", "amber", "slate"  # each group's tile colour

PAGES = (
    heading("Start"),
    ("setup", "Setup", ("target", START)),
    ("messages", "Messages", ("chat", START)),
    heading("Chat Bot"),
    ("commands", "Commands", ("info", BOT)),
    ("timed", "Timed Actions", ("clock", BOT)),
    ("sap", "Sap", ("refresh", BOT)),
    heading("AI"),
    ("ai", "Your AI", ("star", AI)),
    ("replies", "AI Replies", ("reply", AI)),
    ("summary", "Chat Summary", ("captions", AI)),
    ("memory", "Memory", ("target", AI)),
    heading("Viewers"),
    ("points", "Points & Games", ("star", VIEWERS)),
    ("levels", "Levels & Leaderboards", ("bars", VIEWERS)),
    ("walkons", "Walk-Ons & Quotes", ("note", VIEWERS)),
    ("rewards", "Rewards", ("cup", VIEWERS)),
    heading("Safety"),
    ("automod", "Auto Mod", ("health", SAFETY)),
    ("ignore", "Ignore & Unfollows", ("block", SAFETY)),
)

# Each page: the window that makes it, then its own pages (two: a pick at the top of the page switches them)
HOSTED = {
    "setup": ("bot", (("account", "Bot Account"),)),
    "commands": ("bot", (("commands", "Commands"),)),
    "timed": ("bot", (("timed", "Timed Actions"),)),
    "sap": ("bot", (("sap", "Sap"),)),
    "ai": ("ai", (("replies", "Your AI"),)),
    "replies": ("ai", (("bot", "With Your Chat Bot"), ("join", "Join In"))),
    "summary": ("ai", (("summary", "Chat Summary"),)),
    "memory": ("ai", (("memory", "Memory"),)),
    "points": ("bot", (("points", "Points"), ("games", "Games"))),
    "levels": ("bot", (("levels", "Levels"), ("leaders", "Leaderboards"))),
    "walkons": ("bot", (("walkons", "Walk-Ons"), ("quotes", "Quotes"))),
    "rewards": ("rewards", ()),
    "automod": ("bot", (("automod", "Auto Mod"),)),
    "ignore": ("bot", (("ignore", "Ignore List"), ("unfollows", "Unfollows"))),
}
# The old windows' page names, as Tools, links and help pages still ask for them
OLD_PAGES = {"account": "setup", "games": "points", "quotes": "walkons", "leaders": "levels", "unfollows": "ignore",
             "join": "replies", "bot": "replies", "replies_ai": "ai"}
SUB_KEY = "chat_window/sub/"  # + page: which of its two parts was open last


class ChatWindow(RailWindow):
    # (user 12-27 size limits) never narrower than it opened: it opens at its widest page's width (Messages 864 px,
    # French 882, more on a scaled 4K screen), so no page is cut sideways; it can still get shorter
    LEAST = (size_limits.OPENED, 560)
    TITLE = "Chat"
    ICON = ("chat", START)
    PAGES = PAGES
    ROW_H = 40  # fifteen pages and five group names: the whole rail fits with no scrolling
    SIZE = (1240, 780)
    COMPACT_BELOW = 1040

    def __init__(self, page: str = "messages", parent: QWidget | None = None, run: Callable | None = None):
        self._run = run
        self._hosts: dict[str, QDialog] = {}  # the old windows made so far, by name ("bot", "ai", "rewards")
        self._spots: dict[str, QVBoxLayout] = {}  # each page's place for a card
        self._subs: dict[str, object] = {}
        page = OLD_PAGES.get(page, page)
        super().__init__(page, parent)
        # The first page now, as the Chat Bot window made Commands: Pip's tour points at its + as the window shows
        first, self._first = self._first, ""
        self._show(first)
        if self._short:  # (Petal) at 1024 x 768 the rows are 31 px, so all twenty lines still fit
            from PySide6.QtCore import QSize

            for i in range(self.rail.count()):
                row = self.rail.item(i)
                if row.data(Qt.ItemDataRole.UserRole):
                    row.setSizeHint(QSize(0, 31))

    # The old windows, made when first needed ----------------------------------------------------------------

    HOST_SIDE = 236 + 24  # the rail and its gap: the Chat Bot pages pick their narrow widths by the room left

    def host(self, name: str, spot: QVBoxLayout) -> QDialog:
        """spot: where its card goes if it's made now."""
        made = self._hosts.get(name)
        if made is not None:
            return made
        look = "#popCard { background: transparent; border: none; }" + theme.v1_controls()
        with placed_in(spot, look):  # in its place from the start: styled once, not once more as it's moved here
            if name == "bot":
                from sprigcast.app.chat_bot_window import ChatBotWindow

                made = ChatBotWindow(self, run=self._run, page="commands")
                made.tab_rows.hide()  # the rail picks its pages now
            elif name == "ai":
                from sprigcast.app.ai_window import AIWindow

                made = AIWindow(self, run=self._run)
                made.tabs.hide()
            else:
                from sprigcast.app.rewards_window import RewardsWindow

                made = RewardsWindow(self, run=self._run)
        from PySide6.QtWidgets import QLayout

        line = next((lay for lay in made._card.findChildren(QLayout) if lay.indexOf(made.heading) >= 0), None)
        for at in range(line.count() if line is not None else 0):  # its name and tile: the rail names it now
            item = line.itemAt(at).widget()
            if isinstance(item, QLabel) and (item is made.heading or item.pixmap() is not None
                                             and not item.pixmap().isNull()):
                item.hide()
        made.heading.hide()
        done = getattr(made, "done_button", None)
        if done is not None:
            done.hide()  # Done is the window's own, once
        cross = getattr(made, "_cross", None)
        if cross is not None:
            cross.hide()
        made.body.setContentsMargins(0, 0, 0, 0)  # the page's own inset is enough
        card = made._card
        if card.layout() is not None:
            card.layout().setContentsMargins(0, 0, 0, 0)
        card.setMinimumWidth(0)
        card.setMaximumWidth(16777215)
        from sprigcast.app.card import FitScroll

        for scroll in card.findChildren(FitScroll):  # scrolls in the page's room, never asks for all of itself
            scroll.hosted = True
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._hosts[name] = made
        return made

    # Pages ---------------------------------------------------------------------------------------------------

    def make_page(self, key: str) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        if key == "messages":
            from sprigcast.app.chat_messages import MessagesPage

            box.addWidget(MessagesPage(run=self._run))
            return page
        if key == "setup":
            from sprigcast.app.chat_messages import SharedDefaults

            box.addWidget(SharedDefaults(run=self._run))
        parts = HOSTED[key][1]
        if len(parts) == 2:  # its two parts, as the old window's two tabs were
            from PySide6.QtCore import QSettings

            from sprigcast.app.segmented import Segmented, same_width

            last = str(QSettings().value(SUB_KEY + key, parts[0][0]) or parts[0][0])
            sub = Segmented(list(parts), last if last in dict(parts) else parts[0][0])
            same_width(list(sub.buttons.values()))
            sub.picked.connect(lambda part, k=key: self._sub_picked(k, part))
            self._subs[key] = sub
            box.addWidget(sub, 0, Qt.AlignmentFlag.AlignLeft)
        spot = QVBoxLayout()
        spot.setContentsMargins(0, 0, 0, 0)
        box.addLayout(spot, 1)
        self._spots[key] = spot
        return page

    def _sub_picked(self, key: str, part: str) -> None:
        from PySide6.QtCore import QSettings

        QSettings().setValue(SUB_KEY + key, part)
        self._put(key)

    def page_shown(self, key: str) -> None:
        if key in HOSTED:
            self._put(key)

    def _put(self, key: str) -> None:
        """The page's window card here, turned to the page's part."""
        name, parts = HOSTED[key]
        spot = self._spots.get(key)
        if spot is None:
            return
        made = self.host(name, spot)
        card = made._card
        if spot.indexOf(card) < 0:
            spot.addWidget(card, 1)
        card.show()
        if not parts:
            return
        sub = self._subs.get(key)
        part = sub.value() if sub is not None else parts[0][0]
        from sprigcast.app import ai_window, chat_bot_window

        keys = [k for k, _w in (chat_bot_window.PAGES if name == "bot" else ai_window.PAGES)]
        if part in keys:
            made.show_page(keys.index(part))
        flatten_cards(card)


    def __getattr__(self, name: str):
        """A part of the window that makes the page showing (Pip's tour asks for Chat Bot's editor, Rewards' list)."""
        hosts = self.__dict__.get("_hosts")
        if hosts is None or name.startswith("__"):
            raise AttributeError(name)
        page = self.current_page() if "rail" in self.__dict__ else ""
        first = HOSTED.get(page, ("bot", ()))[0]
        for host in [hosts.get(first), *hosts.values()]:
            if host is not None and hasattr(host, name):
                return getattr(host, name)
        raise AttributeError(name)

    def done(self, result: int) -> None:
        for made in self._hosts.values():  # each keeps what it still has waiting, then goes
            try:
                made.done(QDialog.DialogCode.Accepted)
            except Exception:  # noqa: BLE001 (one window's trouble never keeps this one open)
                log.exception("chat window: a page couldn't close")
            made.deleteLater()
        self._hosts.clear()
        super().done(result)


AI_PAGES = {"replies": "ai", "bot": "replies", "join": "replies", "summary": "summary", "memory": "memory"}


def flatten_cards(root: QWidget) -> None:
    """(0.8 flat, Petal's chatwin) the moved pages' rounded section cards made flat: each title on a tinted bar,
    the contents on the pane. Pages a window makes later are flattened when they first show."""
    from sprigcast.app.card import flatten_all

    flatten_all(root)


def page_for(old: str, ai: bool = False) -> tuple[str, str]:
    """(page, part) here for a page name of the old Chat Bot or AI window ("games" is Points & Games' Games)."""
    if ai:
        page = AI_PAGES.get(old, "ai")
    else:
        page = old if old in HOSTED or old == "messages" else OLD_PAGES.get(old, "commands")
    parts = dict(HOSTED.get(page, ("", ()))[1])
    return page, old if old in parts else ""


def open_chat(window, page: str = "messages", part: str = "") -> ChatWindow:
    """part: which of a page's two parts shows ("games" on Points & Games)."""
    from PySide6.QtCore import QSettings

    from sprigcast.app.modal import modal

    if part:
        QSettings().setValue(SUB_KEY + page, part)
    card = ChatWindow(page, window)
    modal(card)
    return card
