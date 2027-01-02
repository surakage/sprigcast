"""Tools › Twitch Extension (0.7, Petal's ext-* mockups): pair the SprigCast Twitch extension in three steps, then
see what it shows viewers. Settings › Connections keeps the small ExtensionCard; both use extension_link.

Not paired: 1 add the extension on Twitch (Open on Twitch), 2 copy the code from its setup page, 3 type it and
Connect. Paired: Paired With Your Twitch Channel + Disconnect, and It Shows: only the parts that are really sent
(the plugins added in your blooms that have a tab, the Chat Bot's commands and points). On the right, What Viewers
See: the extension's tabs as they'll be, with your real points board (nothing made up).

Viewer Requests, Earnings and Waiting for You (extension_card, when that build has them) get a rail page each once
paired. The window isn't modal, so the code can be read off the Twitch page meanwhile."""

from __future__ import annotations

import logging

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast import extension_link, phone_viewers
from sprigcast.app import extension_card, icons, theme
from sprigcast.app.live_stage import Switch
from sprigcast.app.rail_window import RailWindow
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

TWITCH_EXTENSIONS = "https://dashboard.twitch.tv/extensions"
TWITCH_PURPLE = "#9146ff"
SIDE_BY_SIDE = 1100  # window width for the two columns side by side
BOARD_ROWS = 4  # What Viewers See: the top of your real points board
# kind: (what the extension shows for it, where: its group, or "Group › Page"). Only those in extension_link.KINDS are
# ever sent. (Heather PR 2621, 12-26) the extension's four tabs along the bottom: Home (On Stream Now, Chat Commands,
# Boards, Quotes), Play, Shop and Critters; each row's page is named as the extension names it.
PARTS = {
    "critter_catch": ("Their Field Journal and this month's board", "Critters › Critter Dex"),
    "chat_walkers": ("Viewers pick the critter that walks for them", "Critters › Partner And Moves"),
    "fan_crown": ("This month's board", "Home › Boards"),
    "roll_call": ("This month's board", "Home › Boards"),
    "first_five": ("This month's board", "Home › Boards"),
    "word_bloom": ("This month's board", "Home › Boards"),
    "acorn_toss": ("Throw things at your stream with Leaves or Bits", "Shop › Acorn Toss"),
    "critter_bingo": ("Free bingo cards that mark themselves", "Play › Critter Bingo"),
    "critter_memes": ("Viewers caption a critter picture", "Shop › Critter Memes"),
    "doodle_patch": ("Viewers draw a picture; you say yes first", "Play › Doodle Patch"),
    "wheel_puzzle": ("Viewers tap a letter and send the answer, free", "Play › Lucky Leaf Wheel"),
    "canopy_quiz": ("The board, scores and private Final Bloom answers", "Play › Canopy Quiz"),
    "next_stream": ("Countdown and week schedule, shown while you're offline", "Home"),
    "punishments": ("The list, the one counting down and what's owed", "Shop › Punish The Streamer"),
    "break_guard": ("The next break, the end and the raid", "Home › On Stream Now"),
    # Mallow's stream games (Heather 12-23): boards that list names only, on the Boards tab; {unit} = the points' name
    "tier_vote": ("Who matched the chat's picks most this month", "Home › Boards"),
    "picture_peek": ("{unit} won guessing the hidden picture", "Home › Boards"),
    "letter_race": ("{unit} won racing to the word", "Home › Boards"),
    "pond_cast": ("{unit} won fishing the pond", "Home › Boards"),
}
ICONS = {"critter_catch": "target", "chat_walkers": "walkers", "fan_crown": "star", "roll_call": "people",
         "first_five": "flag", "word_bloom": "type", "acorn_toss": "target", "punishments": "skull",
         "break_guard": "hourglass", "Commands": "chat", "points": "star", "tier_vote": "bars", "picture_peek": "picture",
         "letter_race": "type", "pond_cast": "drop", "chat_games": "cup",
         "critter_bingo": "target", "critter_memes": "picture", "next_stream": "calendar",
         "doodle_patch": "picture", "wheel_puzzle": "gamepad", "canopy_quiz": "info"}
TAB_ORDER = ("Home", "Play", "Shop", "Critters")


def group_of(where: str) -> str:
    """The extension tab a row sits under: "Critters" for "Critters › Critter Dex"."""
    return where.split(" › ")[0]


def where_words(where: str) -> str:
    """The extension's own tab names ("Critters › Critter Dex"), kept in English in every language (Poppy, 12-26): the Twitch
    extension viewers see is English only, so the path names the tabs as they really read there."""
    return where


# Hickory's cards (PR 2305), each on its own page once paired: (key, rail name, icon, class name in extension_card)
EXTRA_PAGES = (("requests", "Viewer Requests", "note", "RequestsCard"),
               ("earnings", "Earnings", "star", "EarningsCard"),
               ("waiting", "Waiting for You", "hourglass", "WaitingCard"),
               ("perks", "Subscriber Perks", "cup", "PerksCard"))  # (Heather PR 2374, user 2026-12-24)


def _card(title: str) -> tuple[QGroupBox, QVBoxLayout]:
    card = QGroupBox(tt(title) if title else "")
    box = QVBoxLayout(card)
    box.setSpacing(12)
    return card, box


def _row_frame(flat: bool = False) -> QFrame:
    """A row inside a card: raised, with the section edge; flat (0.8, Petal set 5): a row over a hairline, edge to
    edge in its pane."""
    frame = QFrame()
    frame.setObjectName("extRow")
    if flat:
        frame.setStyleSheet(f"#extRow {{ background: transparent; border: none;"
                            f" border-bottom: 1px solid {theme.PANE_LINE}; border-radius: 0px; }}")
        return frame
    frame.setStyleSheet(f"#extRow {{ background: {theme.RAISED}; border: 1px solid {theme.SECTION_EDGE};"
                        " border-radius: 14px; }")
    return frame


def _words(title: str, under: str) -> QVBoxLayout:
    words = QVBoxLayout()
    words.setSpacing(2)
    top = QLabel(title)
    top.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800; background: transparent;")
    words.addWidget(top)
    if under:
        low = QLabel(under)
        low.setWordWrap(True)
        low.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        words.addWidget(low)
    return words


def _disc(number: int) -> QLabel:
    disc = QLabel(str(number))
    disc.setFixedSize(30, 30)
    disc.setAlignment(Qt.AlignmentFlag.AlignCenter)
    disc.setStyleSheet(f"background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; border: 1px solid"
                       f" {theme.SECTION_EDGE}; border-radius: 15px; font-weight: 800;")
    return disc


def _tile(name: str, kind: str | None = None, size: int = 34) -> QLabel:
    mark = QLabel()
    mark.setPixmap(icons.tile_icon(name, kind, size=size).pixmap(QSize(size, size)))
    mark.setFixedSize(size, size)
    mark.setStyleSheet("background: transparent;")
    return mark


def _chip(text: str, good: bool) -> QLabel:
    """(Petal) a quiet status chip, as Get Started's Connected: the mark and word in its colour, an edge, no fill,
    so it never reads as a button (and red stays Close and Remove's)."""
    chip = QLabel(("✓  " if good else "●  ") + tt(text))
    chip.setStyleSheet(f"QLabel {{ background: transparent; color: {theme.ACCENT if good else theme.BAD};"
                       f" font-weight: 700; border: 1px solid {theme.EDGE_STRONG}; border-radius: 13px;"
                       " padding: 4px 12px; }")
    chip.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return chip


def _memes_has_pictures(settings: dict) -> bool:
    """Critter Memes' tab shows in the extension only with a picture to pick (app.js memePicks): the webcam, the
    templates, our critters or your own pictures. Unknown (not loaded): shown, as before."""
    memes = extension_link._loaded("critter_memes")
    if memes is None or not hasattr(memes, "menu"):
        return True
    try:
        menu = memes.menu(settings)
    except Exception:  # noqa: BLE001
        return True
    return bool(menu.get("cam") or menu.get("templates") or menu.get("critters") or menu.get("pics"))


def shown_parts(collection) -> list[tuple[str, str, str, str]]:
    """What the extension really shows viewers now: [(name, what, tab, icon)], plugins first (once each), then the
    Chat Bot's commands and points as extension_link sends them."""
    from sprigcast.core.source import source_class

    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    unit = tr("Points")
    try:
        from sprigcast import chat_bot

        unit = str((chat_bot.load().get("points") or {}).get("name") or unit)
    except Exception:  # noqa: BLE001
        pass
    for source in getattr(collection, "sources", None) or []:
        kind = source.kind
        if kind in extension_link.KINDS and kind not in seen:
            seen.add(kind)
            if kind == "critter_memes" and not _memes_has_pictures(getattr(source, "settings", None) or {}):
                continue  # (as the extension decides) the Memes tab shows only with something to caption
            cls = source_class(kind)
            name = str(getattr(cls, "label", "") or kind.replace("_", " ").title())
            # A kind the extension shows that has no row words yet still gets its row (Heather 12-23: new kinds
            # come from other offices), told only what is sure: the extension shows it
            what, tab = PARTS.get(kind, ("Shown in the extension while it's on", "Home"))
            if kind == "critter_catch":  # (Heather PR 2621) its Basket button is under Play while a critter is out
                out.append((tt("Critter Catch"), tr("Viewers throw a Basket at the critter that's out"),
                            "Play › Critter Catch", "target"))
            if kind == "word_bloom":  # its game under Play, its board under Home
                out.append((tt("Word Bloom"), tr("Viewers guess the word on stream"), "Play › Word Bloom", "type"))
            out.append((tt(name), tr(what, unit=unit) if "{unit}" in what else tr(what), tab, ICONS.get(kind, "plug")))
            if kind == "chat_walkers":  # (Heather PR 2347) its wins board, as extension_link sends it with the plugin
                out.append((tt("Walker Wins"), tr("Duel, royale and cup wins this month"), "Home › Boards", "walkers"))
            if kind == "pond_cast":  # (Heather PRs 2383, 2642) bait under Shop, each viewer's Fishing Book under Critters
                out.append((tt("Pond Cast"), tr("Viewers buy bait with {unit} and change the whole pond with Bits", unit=unit),
                            "Shop › Pond Cast", "drop"))
                out.append((tt("Fishing Book"), tr("Each viewer's own Fishing Book"), "Critters › Fishing Book", "drop"))
    try:
        from sprigcast import chat_bot

        data = chat_bot.load()
        if data.get("enabled", True) and extension_link.bot_commands(data):
            out.append((tt("Commands"), tr("Your Chat Bot commands viewers can use on Twitch"), "Home › Chat Commands",
                        "chat"))
        points = data.get("points") or {}
        if data.get("enabled", True) and points.get("enabled") and "twitch" in (points.get("places") or ()):
            out.append((tt(unit), tr("Each viewer sees their own place and what they have to spend"), "Home › Boards",
                        "star"))
            # The points games' Biggest Wins board (Tansy, Heather 12-23): on with the games on, as extension_link
            # sends it
            if (data.get("games") or {}).get("enabled"):
                out.append((tt("Biggest Wins"), tr("This month's biggest points-game wins, by name"), "Home › Boards", "cup"))
    except Exception:  # noqa: BLE001 (no Chat Bot settings yet: nothing of its shows)
        log.debug("twitch extension: chat bot parts not read", exc_info=True)
    # (Heather 12-24, as the extension decides) Quotes shows with one quote or more in the Chat Bot's book; Requests
    # with one thing or more on your Viewer Requests list
    try:
        from sprigcast import chat_quotes

        if chat_quotes.listing("", 0, 1, newest_first=True).get("quotes"):
            out.append((tt("Quotes"), tr("The Chat Bot's latest quotes"), "Home › Quotes", "chat"))
    except Exception:  # noqa: BLE001 (no quote book yet)
        pass
    try:
        from sprigcast import viewer_requests

        if viewer_requests.items():
            out.append((tt("Requests"), tr("Viewers use points on your list, you say yes or no"), "Shop › Requests",
                        "note"))
    except Exception:  # noqa: BLE001
        pass
    return out


def tab_words(parts: list[tuple]) -> list[tuple[str, str]]:
    """The extension's tabs as viewers get them: [(group, its word)]. (Heather PR 2621) four tabs along the bottom,
    always there, whatever is on."""
    return [(group, group) for group in TAB_ORDER]


def top_points(count: int = BOARD_ROWS) -> list[tuple[str, int]]:
    """The top of the Chat Bot's points board this month, as viewers see it (empty with points off or none yet)."""
    try:
        from sprigcast import chat_bot

        points = chat_bot.load().get("points") or {}
        if not points.get("enabled") or "twitch" not in (points.get("places") or ()):
            return []
        return [(str(r["name"]), int(r["score"])) for r in chat_bot.leaders("month", count)]
    except Exception:  # noqa: BLE001
        return []


class ViewerPreview(QFrame):
    """What Viewers See: the extension's head, its tabs as they'll be, and your points board's top rows."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("extPreview")
        self.setStyleSheet(f"#extPreview {{ background: {theme.FIELD}; border: 1px solid {theme.SECTION_EDGE};"
                           " border-radius: 16px; }")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 12)
        box.setSpacing(10)
        head = QFrame()
        head.setObjectName("extHead")
        head.setStyleSheet(f"#extHead {{ background: {TWITCH_PURPLE}; border-top-left-radius: 15px;"
                           " border-top-right-radius: 15px; }")
        line = QHBoxLayout(head)
        line.setContentsMargins(14, 10, 14, 10)
        from sprigcast.app import platform_logos

        logo = QLabel()
        logo.setPixmap(platform_logos.tile("twitch", 24))
        logo.setStyleSheet("background: transparent;")
        line.addWidget(logo)
        name = QLabel("SprigCast")
        name.setStyleSheet("color: #ffffff; font-size: 15px; font-weight: 800; background: transparent;")
        line.addWidget(name, 1)
        box.addWidget(head)
        self.rows = QVBoxLayout()
        self.rows.setContentsMargins(12, 0, 12, 0)
        self.rows.setSpacing(6)
        box.addLayout(self.rows)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.note.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent; padding: 0 12px;")
        box.addWidget(self.note)
        # (Petal 12-26, Heather PR 2621) the extension's four tabs sit along its bottom, so they do here too
        self.tabs = QHBoxLayout()
        self.tabs.setContentsMargins(12, 0, 12, 0)
        self.tabs.setSpacing(6)
        box.addLayout(self.tabs)
        self._fade = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._fade)

    @staticmethod
    def _clear(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            gone = item.widget()
            if gone is not None:
                gone.hide()  # (gone now, not when the loop next deletes: no ghost rows behind the new ones)
                gone.deleteLater()

    def fill(self, paired: bool, parts: list[tuple], board: list[tuple[str, int]]) -> None:
        self._clear(self.tabs)
        self._clear(self.rows)
        tabs = tab_words(parts)
        picked = "Home"  # the boards are a page under Home
        for tab, word in tabs:
            pill = QLabel(tt(word))
            on = tab == picked
            pill.setStyleSheet(
                # (Petal 416) the picked tab is pearl, as picks are everywhere; green stays "do it"
                f"background: {theme.PICK_FILL if on else theme.RAISED};"
                f" color: {theme.PICK_TEXT if on else theme.TEXT_BRIGHT};"
                f" border: 1px solid {theme.PICK_FILL if on else theme.SECTION_EDGE}; border-radius: 10px;"
                " padding: 3px 10px; font-weight: 800;")
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tabs.addWidget(pill, 1)  # four across, evenly, as the extension's own
        for place, (who, score) in enumerate(board, 1):
            row = _row_frame()
            line = QHBoxLayout(row)
            line.setContentsMargins(12, 6, 12, 6)
            rank = QLabel(str(place))
            rank.setFixedWidth(22)
            rank.setStyleSheet(f"color: {theme.LABEL}; font-weight: 800; background: transparent;")
            name = QLabel(who)
            name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
            points = QLabel(f"{score:,}")
            points.setStyleSheet(f"color: {theme.ACCENT}; font-weight: 800; background: transparent;")
            line.addWidget(rank)
            line.addWidget(name, 1)
            line.addWidget(points)
            self.rows.addWidget(row)
        if not paired:
            self.note.setText(tr("Shows once you connect"))
        elif board:
            self.note.setText(tr("Your points board this month, top {n}").format(n=len(board)))
        else:
            self.note.setText(tr("Boards fill in as viewers earn while you're live"))
        self._fade.setOpacity(1.0 if paired else 0.55)


class ExtensionWindow(RailWindow):
    TITLE = "Twitch Extension"
    ICON = "people"
    SIZE = (1180, 720)
    EDGE_PAGES = frozenset({"link", "requests", "earnings", "waiting", "perks"})  # (0.8 flat) bars to the edges

    def __init__(self, window, page: str = "", parent: QWidget | None = None):
        extras = tuple((key, name, icon) for key, name, icon, cls in EXTRA_PAGES
                       if hasattr(extension_card, cls))
        self.PAGES = (("link", "Connect", "link"), *extras)
        self.window_ = window
        self.extras = {key: cls for key, _n, _i, cls in EXTRA_PAGES if hasattr(extension_card, cls)}
        self._saves: dict[str, QWidget] = {}  # each extra page's Save, in the foot bar
        self._undos: dict[str, QWidget] = {}  # and its Undo, where it has one
        super().__init__(page, parent if parent is not None else window)
        from sprigcast.app import platform_logos

        mark = self.top.itemAt(0).widget()  # the Twitch logo before the title, as every platform shows it
        mark.setPixmap(platform_logos.tile("twitch", 26))
        self.state_chip = QLabel()
        self.top.insertWidget(2, self.state_chip)
        self.foot_note = QLabel(tr("You can keep this open while you read the code on Twitch."))
        self.foot_note.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        self.foot.insertWidget(0, self.foot_note)  # (Petal set 5) only while it isn't connected
        m = self.foot.contentsMargins()
        self.foot.setContentsMargins(24, m.top(), m.right(), m.bottom())  # (Petal 420) on the bar titles' edge
        self.card = extension_card.ExtensionCard(self)  # the link's pairing logic and boxes, lent to the Connect page
        self.card.hide()
        self._paired: bool | None = None
        self._look = QTimer(self, interval=1000)
        self._look.timeout.connect(self._follow)
        self._look.start()
        self._follow()

    def make_page(self, key: str) -> QWidget:
        if key in self.extras:
            from sprigcast.app.settings_window import _page, _scrolled

            made = getattr(extension_card, self.extras[key])()
            # (0.8 flat, Hemlock 12-25) each page's card flat on the window's pane, as Settings' pages are: its title
            # over a hairline, no rounded box round it
            pane = QFrame()
            pane.setObjectName("extPane")
            pane.setStyleSheet("#extPane { background: transparent; border: none; }")
            inside = QVBoxLayout(pane)
            inside.setContentsMargins(0, 0, 0, 16)
            inside.setSpacing(0)
            inside.addWidget(self._flat_head(made))
            made.setTitle("")
            made.setStyleSheet("QGroupBox { background: transparent; border: none; margin: 0px; padding: 0px; }")
            made.layout().setContentsMargins(24, 12, 20, 0)
            inside.addWidget(made)
            save = getattr(made, "save_button", None)
            undo = getattr(made, "undo_button", None)
            if undo is not None:  # (Petal's picks) Undo for a removed card, left of Save, until Save
                undo.setParent(None)
                self.foot.insertWidget(self.foot.indexOf(self.done_button), undo)
                self._undos[key] = undo
                undo.setProperty("owner", made)
            if save is not None:  # (Petal 12-25) Save in the foot bar beside Done, shown with its own page
                save.setParent(None)
                self.foot.insertWidget(self.foot.indexOf(self.done_button), save)
                self._saves[key] = save
            self._show_save(key)
            scrolled = _scrolled(_page(pane))
            from PySide6.QtWidgets import QScrollArea

            for area in [scrolled, *scrolled.findChildren(QScrollArea)]:  # (Petal) the app's thin scroll bar
                if isinstance(area, QScrollArea):
                    area.setStyleSheet(area.styleSheet() + theme.SCROLL_BARS)
            return scrolled
        return super().make_page(key)

    # Connect ---------------------------------------------------------------------------------------------------

    def page_link(self) -> QWidget:
        """(0.8 flat, Petal set 5) the steps (or the link and It Shows) under tinted bars as flat rows, What Viewers
        See on the well in a pane of its own, split by one line."""
        from sprigcast.app import card as card_parts
        from sprigcast.app.rail_window import bar_note, edge_page

        card = self.card
        # not paired: the three steps
        self.steps, steps = card_parts.flat_section("Connect in Three Steps", spacing=0, margins=(0, 0, 0, 0))
        self.steps.bar.setStyleSheet(self.steps.bar.styleSheet().replace(
            f"border-top: 1px solid {theme.PANE_LINE};", ""))
        card_parts.flat_bar_row(self.steps)  # (every bar 40 px: level with What Viewers See's)
        one = self._step(1, tt("Add the SprigCast Extension to Your Channel"),
                         tr("Twitch › Creator Dashboard › Extensions"))
        self.open_twitch = QPushButton(tt("Open on Twitch"))
        self.open_twitch.setStyleSheet(theme.button_style(15, "6px 16px") + "QPushButton { font-weight: 800; }"
                                       + theme.INFO_COLORS)  # opens a web page to read
        self.open_twitch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_twitch.setAutoDefault(False)
        self.open_twitch.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(TWITCH_EXTENSIONS)))
        one.head.addWidget(self.open_twitch, 0, Qt.AlignmentFlag.AlignTop)
        steps.addWidget(one)
        steps.addWidget(self._step(2, tt("Copy the Code From Its Setup Page"),
                                   tr("A 6-letter code, like K7M2QX. It lasts 10 minutes.")))
        three = self._step(3, tt("Type It Here"), tr("It pairs this computer with your channel."))
        card.code_row.setParent(None)
        card.code.setFixedWidth(220)
        card.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.code.setStyleSheet("QLineEdit { font-size: 18px; font-weight: 800; letter-spacing: 3px; }")
        card.code_row.layout().setStretch(0, 0)
        card.code_row.layout().addStretch(1)
        three.words.addWidget(card.code_row)
        card.line.setParent(None)
        three.words.addWidget(card.line)
        steps.addWidget(three)

        # paired: who it's paired with, Disconnect, and what it shows
        self.paired_row = _row_frame(flat=True)
        line = QHBoxLayout(self.paired_row)
        line.setContentsMargins(24, 12, 20, 12)
        line.setSpacing(14)
        line.addWidget(_tile("link", "green", 36))
        line.addLayout(_words(tt("Paired With Your Twitch Channel"), tr("Viewers see it while you're live")), 1)
        card.disconnect_button.setParent(None)
        card.disconnect_button.setMinimumWidth(card.disconnect_button.sizeHint().width() + 8)  # never cut short
        line.addWidget(card.disconnect_button, 0, Qt.AlignmentFlag.AlignVCenter)
        # viewers playing from the phone app too (user 2026-12-25), off until the streamer turns it on
        self.phone_row = _row_frame(flat=True)
        line = QHBoxLayout(self.phone_row)
        line.setContentsMargins(24, 12, 20, 12)
        line.setSpacing(14)
        line.addWidget(_tile("phone", None, 36))
        line.addLayout(_words(tt("Let Viewers Play From the SprigCast App"),
                              tr("Viewers find you by name in the phone app. While it's on, their critters, points and"
                                 " Baskets are shared with it, and so are YouTube and Kick viewers'. Bits stay on"
                                 " Twitch.")), 1)
        self.phone_switch = Switch()
        self.phone_switch.setAccessibleName(tt("Let Viewers Play From the SprigCast App"))
        self.phone_switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.phone_switch.setToolTip(tr("Your channel names are shared too, so viewers can find you"))
        self.phone_switch.toggled.connect(phone_viewers.share)
        line.addWidget(self.phone_switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self.shows, self.shows_box = card_parts.flat_section("It Shows", spacing=0, margins=(0, 0, 0, 0))
        self.shows.bar.setStyleSheet(self.shows.bar.styleSheet().replace(
            f"border-top: 1px solid {theme.PANE_LINE};", ""))  # (the link's row draws the line over it)
        card_parts.flat_bar_row(self.shows)

        left_pane = QWidget()
        left = QVBoxLayout(left_pane)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)
        left.addWidget(self.steps)
        left.addWidget(self.paired_row)
        left.addWidget(self.phone_row)
        left.addWidget(self.shows)
        left.addStretch(1)
        viewers, vbox = card_parts.flat_section("What Viewers See", spacing=0, margins=(20, 16, 20, 16))
        viewers.bar.setStyleSheet(viewers.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        bar = card_parts.flat_bar_row(viewers)
        bar.addStretch(1)
        self.viewers_note = bar_note("")
        bar.addWidget(self.viewers_note)
        viewers.setObjectName("extWell")  # (Petal) the preview sits on the well shade
        viewers.setStyleSheet(f"#extWell {{ background: {theme.BG}; border: none; }}")
        self.preview = ViewerPreview()
        vbox.addWidget(self.preview)
        vbox.addStretch(1)
        self._split = QFrame()
        self._split.setFixedWidth(1)
        self._split.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        scroll, page = edge_page()
        columns = self._columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        page.layout().addLayout(columns, 1)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(0)
        columns.addWidget(left_pane, 3)
        columns.addWidget(self._split)
        columns.addWidget(viewers, 2)
        self._fit_columns()
        self._shown()
        return scroll

    def _fit_columns(self) -> None:
        """(no clipping) the steps and What Viewers See side by side on a wide window, one above the other else."""
        columns = getattr(self, "_columns", None)
        if columns is not None:
            wide = self.width() >= SIDE_BY_SIDE
            columns.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)
            if wide:
                self._split.setMinimumSize(1, 0)
                self._split.setMaximumSize(1, 16777215)
            else:  # (one above the other: the line runs across)
                self._split.setMinimumSize(0, 1)
                self._split.setMaximumSize(16777215, 1)
            columns.setStretch(0, 3 if wide else 0)  # stacked: each hugs its cards, no gap between them
            columns.setStretch(1, 2 if wide else 0)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt)
        super().resizeEvent(event)
        self._fit_columns()

    def _step(self, number: int, title: str, under: str) -> QFrame:
        frame = _row_frame(flat=True)
        row = QHBoxLayout(frame)
        row.setContentsMargins(24, 12, 20, 12)
        row.setSpacing(14)
        row.addWidget(_disc(number), 0, Qt.AlignmentFlag.AlignTop)
        frame.words = _words(title, under)
        frame.words.setSpacing(6)
        frame.head = row
        row.addLayout(frame.words, 1)
        return frame

    def _shown(self) -> None:
        """The page for the link as it is now (paired or not), It Shows from what's really sent."""
        paired, _line = extension_card.status_words()
        if not hasattr(self, "steps"):
            return
        self.steps.setVisible(not paired)
        self.paired_row.setVisible(paired)
        self.phone_row.setVisible(paired)
        self.phone_switch.blockSignals(True)  # (shown as kept: not a turn by the streamer)
        self.phone_switch.setChecked(phone_viewers.sharing())
        self.phone_switch.blockSignals(False)
        parts = shown_parts(getattr(self.window_, "collection", None))
        box = self.shows_box
        while box.count():
            item = box.takeAt(0)
            gone = item.widget()
            if gone is not None:
                gone.hide()  # (gone now, not when the loop next deletes: no ghost rows behind the new ones)
                gone.deleteLater()
        for name, what, where, icon in parts:
            row = _row_frame(flat=True)
            line = QHBoxLayout(row)
            line.setContentsMargins(24, 8, 20, 8)
            line.setSpacing(12)
            line.addWidget(_tile(icon, None, 34))
            line.addLayout(_words(name, what), 1)
            spot = QLabel(where_words(where))  # where viewers find it: "You › Walker"
            spot.setToolTip(tr("Where viewers find it in the extension"))
            spot.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
            line.addWidget(spot)
            on = QLabel("●  " + tt("On"))
            on.setStyleSheet(f"color: {theme.ACCENT}; font-weight: 800; background: transparent;")  # (deeper in Light)
            line.addWidget(on)
            box.addWidget(row)
        if not parts:
            note = QLabel(tr("Nothing yet. Add Critter Catch, Chat Walkers, Fan Crown, Streamer Punishments or Break"
                             " Guard to a bloom, or turn on Chat Bot points for Twitch, and its tab shows."))
            note.setWordWrap(True)
            note.setContentsMargins(24, 12, 20, 12)  # (on the rows' left edge, never against the pane's line)
            note.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")
            box.addWidget(note)
        self.shows.setVisible(paired)
        self.preview.fill(paired, parts, top_points() if paired else [])
        self.preview.note.setVisible(paired)  # (Petal set 5) not connected: the bar says it instead
        self.viewers_note.setText("" if paired else tt("Shows Once You Connect"))

    def _follow(self) -> None:
        """Once a second: the chip, the rail's extra pages (only once paired) and the Connect page follow the link
        (paired here, in Settings or in Chat Walkers' card)."""
        paired, _line = extension_card.status_words()
        if paired == self._paired:
            return
        self._paired = paired
        chip = _chip("Connected" if paired else "Not Connected", paired)
        self.state_chip.setText(chip.text())
        self.state_chip.setStyleSheet(chip.styleSheet())
        for key in self.extras:
            row = self._row_of(key)
            if row is not None:
                row.setHidden(not paired)
        if not paired and self.current_page() in self.extras:
            self.open_page("link")
        self._side.setVisible(paired and bool(self.extras))  # one page alone needs no rail
        self.foot_note.setVisible(not paired and self.current_page() == "link")  # (Petal, build 16) its page only
        self.card.refresh()
        self._shown()

    def _flat_head(self, made) -> QWidget:
        """(0.8 flat, Petal 12-25) the card's title on a tinted bar, as Settings' pages have, its status words at
        the bar's right end."""
        from sprigcast.app import card as card_parts

        frame, _box = card_parts.flat_section(made.title(), spacing=0, margins=(0, 0, 0, 0))
        frame.bar.setStyleSheet(frame.bar.styleSheet().replace(f"border-top: 1px solid {theme.PANE_LINE};", ""))
        line = card_parts.flat_bar_row(frame)
        line.addStretch(1)
        made._place = lambda: None  # the status rides in the bar now, not over the card's title line
        made.badge.setParent(None)
        line.addWidget(made.badge, 0, Qt.AlignmentFlag.AlignVCenter)
        add = getattr(made, "add_button", None)
        if add is not None:  # (Petal's picks 2027-01-02) a list page's green + Add at the head's right end
            line.addWidget(add, 0, Qt.AlignmentFlag.AlignVCenter)
        return frame

    def _show_save(self, key: str) -> None:
        for page, save in self._saves.items():
            save.setVisible(page == key)
        for page, undo in self._undos.items():
            made = undo.property("owner")
            undo.setVisible(page == key and bool(getattr(made, "removed", None)))

    def page_shown(self, key: str) -> None:
        if hasattr(self, "_saves"):
            self._show_save(key)
        if hasattr(self, "foot_note"):  # (Petal, build 16) "read the code on Twitch" only on the Connect page
            self.foot_note.setVisible(not self._paired and key == "link")
        if key == "link":
            self.card.refresh()
            self._shown()

    def done(self, result: int) -> None:
        self._look.stop()
        self.card._wait.stop()
        super().done(result)


def open_twitch_extension(window, page: str = "") -> ExtensionWindow:
    """Tools › Twitch Extension: one window, not modal, so the code can be read off the Twitch page meanwhile."""
    from shiboken6 import isValid

    card = getattr(window, "_extension_window", None)
    if card is None or not isValid(card):  # closed: a new one (no destroyed hook: one calling back into the
        # app window while that was being deleted crashed in tests)
        card = window._extension_window = ExtensionWindow(window, page)
        card.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    elif page:
        card.open_page(page)
    card.show()
    card.raise_()
    card.activateWindow()
    return card
