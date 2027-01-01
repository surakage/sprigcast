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

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QLabel, QStyledItemDelegate, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import placed_in
from sprigcast.app import size_limits
from sprigcast.app.rail_window import RULE, RailWindow, heading
from sprigcast.core.lang import tr

log = logging.getLogger(__name__)

MOD, BOT, AI, VIEWERS, START = "slate", "green", "teal", "amber", "lime"  # (kept for the tile colour slot)

# (user 2026-12-28 "Build", Petal pc-08 MODERATION-SPEC) sixteen pages: Moderation first, then Chat Bot, Viewers, AI,
# and Bot Account alone under a line. Plain line icons; every row shows with no scrolling at 1280 x 800.
PAGES = (
    heading("Moderation"),
    ("home", "Home", ("home", MOD)),
    ("filters", "Filters", ("funnel", MOD)),
    ("people", "People", ("people", MOD)),
    ("bots", "Bot Defense", ("outline:shield", MOD)),
    ("log", "Log", ("checklist", MOD)),
    heading("Chat Bot"),
    ("commands", "Commands", ("info", BOT)),
    ("timed", "Timed Messages", ("clock", BOT)),
    ("messages", "Messages", ("chat", BOT)),
    ("sap", "Sap", ("refresh", BOT)),
    heading("Viewers"),
    ("points", "Points & Games", ("gamepad", VIEWERS)),
    ("levels", "Levels & Leaderboards", ("bars", VIEWERS)),
    ("walkons", "Walk-Ons", ("note", VIEWERS)),
    ("rewards", "Rewards", ("cup", VIEWERS)),
    heading("AI"),
    ("ai", "Your AI", ("star", AI)),
    ("memory", "Summary & Memory", ("captions", AI)),
    RULE,
    ("setup", "Bot Account", ("smile", START)),
)
MODERATION = ("home", "filters", "people", "bots", "log")  # made here, not by an old window

# Each page: the window that makes it, then its own pages (two: a pick at the top of the page switches them)
HOSTED = {
    "setup": ("bot", (("account", "Bot Account"),)),
    "commands": ("bot", (("commands", "Commands"), ("quotes", "Quotes"))),
    "timed": ("bot", (("timed", "Timed Messages"),)),
    "sap": ("bot", (("sap", "Sap"),)),
    "ai": ("ai", (("replies", "Your AI"), ("join", "Join In"))),
    "memory": ("ai", (("summary", "Chat Summary"), ("memory", "Memory"))),
}
# The old pages' names, as Tools, links, help pages and the tour still ask for them
OLD_PAGES = {"account": "setup", "games": "points", "quotes": "commands", "leaders": "levels", "unfollows": "bots",
             "join": "ai", "bot": "ai", "replies": "ai", "replies_ai": "ai", "summary": "memory",
             "automod": "filters", "ignore": "people", "moderation": "home"}
SUB_KEY = "chat_window/sub/"  # + page: which of its two parts was open last


class ChatWindow(RailWindow):
    # (user 12-27 size limits) never narrower than it opened: it opens at its widest page's width (Messages 864 px,
    # French 882, more on a scaled 4K screen), so no page is cut sideways; it can still get shorter
    LEAST = (size_limits.OPENED, 560)
    TITLE = "Chat"
    ICON = "line:chat"  # (Petal) the title's plain chat line icon
    PAGES = PAGES
    ROW_H = 38  # at most: sixteen pages, four group names and a line share the rail's height (_fit_rail)
    EDGE_PAGES = frozenset(MODERATION) | {"points", "levels", "walkons", "rewards", "messages"}
    SIZE = (1240, 780)
    COMPACT_BELOW = 1040
    KEEP_WORDS = True  # (Petal, build 16) below 1040 the rail keeps its words in about 170 px and scrolls
    _noted = Signal()  # (Petal seven-golive) the go-live check found or dropped a mode: Home's badge again

    def __init__(self, page: str = "home", parent: QWidget | None = None, run: Callable | None = None):
        self._run = run
        self._hosts: dict[str, QDialog] = {}  # the old windows made so far, by name ("bot", "ai", "rewards")
        self._spots: dict[str, QVBoxLayout] = {}  # each page's place for a card
        self._subs: dict[str, object] = {}
        self._foot_owned: dict[str, list] = {}  # a page's own controls in the window's foot
        page = OLD_PAGES.get(page, page)
        super().__init__(page, parent)
        # The first page now, as the Chat Bot window made Commands: Pip's tour points at its + as the window shows
        first, self._first = self._first, ""
        self.rail.setItemDelegate(_BadgeRows(self.rail))
        self.rail.setStyleSheet(self.rail_sheet(bool(self._compact)))  # (rows of 28-38 px)
        from PySide6.QtCore import QSize

        for i in range(self.rail.count()):  # the line before Bot Account: 1 px in the middle of its row
            row = self.rail.item(i)
            if row not in self._headings and self.rail.itemWidget(row) is not None:
                self.swap_row_widget(row, _MiddleRule())
                row.setSizeHint(QSize(0, 20))
        self._show(first)
        self._show_badge()
        self._noted.connect(self._show_badge)
        from sprigcast.app import moderation_pages as mp

        aids = mp.helpers()
        if aids is not None:
            aids.on_note(self._go_live_noted)

    def _go_live_noted(self, _words: str) -> None:  # (any thread)
        try:
            self._noted.emit()
        except RuntimeError:  # this window is gone
            pass

    def page_room(self) -> int:
        """The page's width beside the full rail (its words at full size), as the window is now."""
        return self.width() - max(self._sw.SIDE_WIDTH, self._widest_row()) - 2 * 30

    def stacks_columns(self) -> bool:
        """(Petal, build 16) Commands' two columns can't sit beside the rail even at their snug widths: they stack."""
        from sprigcast.app.chat_bot_window import SNUG_EDIT_W, SNUG_W

        return self.page_room() < SNUG_W + SNUG_EDIT_W + 16

    def rail_sheet(self, narrow: bool) -> str:
        return super().rail_sheet(True) if narrow else "#settingsNav::item { padding: 2px 10px; margin: 1px 0px; }"

    def _rule_widget(self) -> QWidget:
        return _MiddleRule()  # (the old full-row block left grey patches over the icons-only rail)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_rail()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_rail()

    def _fit_rail(self) -> None:
        """(Petal) every row shows with no scrolling: the page rows share the rail's height, 28 to 40 px each."""
        from PySide6.QtCore import QSize

        rows = [self.rail.item(i) for i in range(self.rail.count())]
        pages = [r for r in rows if r.data(Qt.ItemDataRole.UserRole)]
        fixed = sum(r.sizeHint().height() for r in rows if not r.data(Qt.ItemDataRole.UserRole))
        room = self.rail.viewport().height() - fixed - 2
        height = max(28, min(self.ROW_H, room // max(1, len(pages))))
        if pages and pages[0].sizeHint().height() != height:
            for row in pages:
                row.setSizeHint(QSize(0, height))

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
        if key in MODERATION:
            return self._moderation_page(key)
        if key == "points":
            return self._points_page()
        if key == "walkons":
            from sprigcast.app.view_walkons import WalkOnsPage

            page = WalkOnsPage(self._sound_names)
            page.saved.connect(self._bot_saved)
            return page
        if key == "rewards":
            from sprigcast.app.view_rewards import RewardsPage

            if self._run is None:
                from sprigcast.app.rewards_window import _Runner

                self._rewards_runner = _Runner(self)  # done(result, error) back on the window's thread
            page = RewardsPage(self._run or self._rewards_runner, lambda: getattr(self.parent(), "collection", None))
            page.waiting.connect(lambda _n: self._show_badge())
            page.said.connect(self._said)
            for at, widget in enumerate(page.foot_widgets):  # (Petal) New Folder + Refresh, or Say Yes or No
                self.foot.insertWidget(at, widget)
                widget.hide()
            self._foot_owned["rewards"] = page.foot_widgets
            return page
        if key == "levels":
            from sprigcast.app.view_levels import LevelsPage

            page = LevelsPage()
            page.saved.connect(self._bot_saved)
            for at, widget in enumerate(page.foot_widgets):  # (Petal) the foot's left while Leaderboards shows
                self.foot.insertWidget(at, widget)
                widget.hide()
            self._foot_owned["levels"] = page.foot_widgets
            return page
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        if key == "messages":
            from sprigcast.app.chat_messages import MessagesPage

            box.addWidget(MessagesPage(run=self._run))
            return page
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

    def _moderation_page(self, key: str) -> QWidget:
        """(Petal pc-08) Moderation's pages: a head bar and cards on the well, to the pane's edges."""
        from sprigcast.app import moderation_pages as mp

        if key == "home":
            page = mp.HomePage(run=self._run_back, open_page=self.open_page)
            page.changed.connect(self._show_badge)
            return page
        if key == "filters":
            from sprigcast.app.mod_filters import FiltersPage

            return FiltersPage()
        if key == "log":
            page = mp.LogPage(run=self._run_back)
            for at, widget in enumerate(page.foot_widgets):  # (Petal) the foot's left while Log shows
                self.foot.insertWidget(at, widget)
                widget.hide()
            self._foot_owned["log"] = page.foot_widgets
            return page
        from sprigcast.app import mod_people

        if key == "people":
            page = mod_people.PeoplePage()
            page.open_log = self._open_log
            return page
        return mod_people.BotsPage()

    def _open_log(self, action: str = "") -> None:
        """People's See All: the Log, picked to that action."""
        self.open_page("log")
        page = self._built.get("log")
        pick = getattr(page, "picks", {}).get("action") if page is not None else None
        if pick is not None:
            at = pick.findData(action)
            pick.setCurrentIndex(max(0, at))

    def _points_page(self) -> QWidget:
        """(Petal view-games) Points & Games: Run Now, Games and Points as tabs in its head."""
        from sprigcast.app.view_games import PointsGamesPage

        page = PointsGamesPage()
        page.games.saved.connect(self._bot_saved)
        page.points.saved.connect(self._bot_saved)
        return page

    def _sound_names(self) -> list[str]:
        """Your garden's sound and video sprigs by name, A-Z (Walk-Ons' sounds)."""
        garden = getattr(self.parent(), "collection", None)
        if garden is None:
            return []
        quiet = ("audio_input", "audio_output", "app_audio")
        return sorted({c.name for c in garden.sources if c.kind == "media" and c.kind not in quiet}, key=str.lower)

    def _bot_saved(self, data: dict) -> None:
        """A page here kept the Chat Bot's settings: the Chat Bot window's copy (if made) is those now, so its own
        save later never puts back what it had."""
        made = self._hosts.get("bot")
        if made is not None:
            made.data = data

    def _said(self, text: str, warn: bool) -> None:
        from sprigcast.app.message import information

        information(self, tr("That Didn't Work") if warn else tr("Rewards"), text)

    def _run_back(self, job, done=None) -> None:
        """A web call for a Moderation page on a worker; done(result, error) on that worker."""
        from sprigcast.app import moderation_pages as mp

        mp._thread_run(job, done)

    def _show_badge(self) -> None:
        """(Petal) Home's amber count in the rail while something waits on you; never a 0."""
        from sprigcast.app import moderation_pages as mp

        row = self._row_of("home")
        if row is None:
            return
        row.setData(BADGE_ROLE, mp.needs_count())
        shop = self._row_of("rewards")
        if shop is not None:  # (Petal) the Points Shop's buys waiting for your OK
            from sprigcast.app.view_rewards import waiting_count

            shop.setData(BADGE_ROLE, waiting_count())

    def _sub_picked(self, key: str, part: str) -> None:
        from PySide6.QtCore import QSettings

        QSettings().setValue(SUB_KEY + key, part)
        self._put(key)

    def page_shown(self, key: str) -> None:
        for owner, widgets in self._foot_owned.items():
            for widget in widgets:  # (a page's tab can keep its own hidden: "tabHidden")
                widget.setVisible(owner == key and not widget.property("tabHidden"))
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
        if key == "setup" and not "shared_defaults" in made.__dict__:
            # In the page's own scroll: held above it, it left the accounts a strip to scroll in on a short window
            # and its heading was cut at the top (Dew, build 12)
            from sprigcast.app.chat_messages import SharedDefaults

            made.shared_defaults = SharedDefaults(run=self._run)
            made.account_top.insertWidget(0, made.shared_defaults)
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


class _MiddleRule(QWidget):
    """The rail's thin line, 1 px across the middle of its row (this rail's rows have little padding)."""

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event) -> None:  # noqa: N802
        from PySide6.QtGui import QColor, QPainter

        painter = QPainter(self)
        painter.fillRect(0, self.height() // 2, self.width(), 1, QColor(theme.PANE_LINE))
        painter.end()


BADGE_ROLE = Qt.ItemDataRole.UserRole + 40  # a rail row's waiting count (Home's Needs You)


class _BadgeRows(QStyledItemDelegate):
    """The rail's rows as Qt draws them, plus (Petal) an amber disc with the count at the right of a row whose
    BADGE_ROLE is above 0."""

    def paint(self, painter, option, index) -> None:
        super().paint(painter, option, index)
        waiting = int(index.data(BADGE_ROLE) or 0)
        if waiting <= 0:
            return
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QFont, QPainter

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = 20
        rect = option.rect
        disc = QRectF(rect.right() - side - 12, rect.center().y() - side / 2 + 1, side, side)
        if not index.data(Qt.ItemDataRole.DisplayRole):  # (Petal) icons only: a small disc at the icon's top right
            side = 14
            disc = QRectF(rect.left() + 26, rect.top() + 2, side, side)
        painter.setPen(Qt.PenStyle.NoPen)
        from sprigcast.app.moderation_pages import AMBER, AMBER_TEXT

        painter.setBrush(QColor(AMBER))
        painter.drawEllipse(disc)
        font = QFont(option.font)
        font.setPixelSize(12 if side > 14 else 9)
        font.setWeight(QFont.Weight.Black)
        painter.setFont(font)
        painter.setPen(QColor(AMBER_TEXT))
        painter.drawText(disc, Qt.AlignmentFlag.AlignCenter, str(waiting) if waiting < 100 else "99+")
        painter.restore()


AI_PAGES = {"replies": "ai", "bot": "ai", "join": "ai", "summary": "memory", "memory": "memory"}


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
        made_here = {row[0] for row in PAGES if isinstance(row, tuple)}
        page = old if old in made_here else OLD_PAGES.get(old, "commands")
    parts = dict(HOSTED.get(page, ("", ()))[1])
    tabs = {"games": "games", "leaders": "leaders"}  # Points & Games' and Levels & Leaderboards' own tabs
    return page, old if old in parts else tabs.get(old, "")


def open_chat(window, page: str = "home", part: str = "") -> ChatWindow:
    """part: which of a page's two parts shows ("games" on Points & Games)."""
    from PySide6.QtCore import QSettings

    from sprigcast.app.modal import modal

    if part:
        QSettings().setValue(SUB_KEY + page, part)
    card = ChatWindow(page, window)
    modal(card)
    return card
