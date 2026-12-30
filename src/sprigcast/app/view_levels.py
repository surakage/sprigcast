"""Viewers › Levels & Leaderboards (Petal pc-08 view-levels-*.png, view-boards-*.png, VIEWERS-SPEC.md; user "looks
good" 2026-12-28).

Levels: Earn XP, Level Up and Titles as cards. Leaderboards: Top Chatters (This Month / All Time); a click on a viewer
shows their stats and Change Points beside the list (nobody picked: a Find a Viewer box there); Back Up, Restore and
Start Fresh in the window's foot.

The levels and points are the Chat Bot's (chat_levels.py, chat_bot.py's points ledger with Fir's viewer stats).
Petal's "Count Levels: All Together / Per Place" isn't a setting SprigCast has (each place's viewers already level
apart), so that row is Places: where levels count."""

from __future__ import annotations

import logging
import time
from typing import Any

from PySide6.QtCore import QSettings, QSize, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from sprigcast.app import theme
from sprigcast.app.moderation_pages import CARD_GAP, Card, ModPage, button, logo, place_chip, words, mini_x
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

SUB = "chat_window/sub/levels"
EARN_ROWS = (("per_message", "Per Message", "XP", (0, 1000, 1)), ("message_gap_s", "Once Every", "s", (0, 3600, 5)),
             ("per_watch", "Watching", "XP", (0, 10000, 5)), ("per_game", "Each Game", "XP", (0, 10000, 5)),
             ("per_reward", "Thank-Yous", "XP", (0, 10000, 5)))
PLACE_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick"}
BOARD_ROWS = 10
ROW_H = 44


def unit(text: str) -> QLabel:
    return words(text, 13, 600, theme.MUTED)


def bot_data() -> dict[str, Any]:
    from sprigcast import chat_bot

    return chat_bot.load()


def keep(page: QWidget, data: dict[str, Any]) -> dict[str, Any]:
    """Saves the Chat Bot's settings; a word another command owns says so and changes nothing."""
    from sprigcast import chat_bot

    try:
        kept = chat_bot.save(data)
    except ValueError as exc:
        from sprigcast.app.message import information

        information(page, tr("Levels"), str(exc))
        return {}
    signal = getattr(page, "saved", None)
    if signal is not None:
        signal.emit(kept)
    return kept


def watched(minutes: int) -> str:
    hours = int(minutes) // 60
    return tr("{n} h", n=f"{hours:,}") if hours else tr("{n} min", n=int(minutes))


def day(at: float) -> str:
    return time.strftime("%b %-d", time.localtime(at)) if at else "—"


# Levels -------------------------------------------------------------------------------------------------------


class LevelsTab(QWidget):
    saved = Signal(dict)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setObjectName("levelsPage")
        inner.setStyleSheet("#levelsPage { background: transparent; }")
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(CARD_GAP)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        from sprigcast.app.view_run import clear

        clear(self.box)
        levels = bot_data()["levels"]
        top = QHBoxLayout()
        top.setSpacing(CARD_GAP)
        for card in (self._earn(levels), self._level_up(levels)):
            card.body.addStretch(1)
            top.addWidget(card, 1)
        self.box.addLayout(top)
        self.box.addWidget(self._titles(levels))
        self.box.addStretch(1)

    def _set(self, **changes) -> None:
        data = bot_data()
        if all(data["levels"].get(k) == v for k, v in changes.items()):
            return
        data["levels"] = {**data["levels"], **changes}
        if not keep(self, data):
            self.refresh()

    def _earn(self, levels: dict[str, Any]) -> Card:
        from sprigcast.app.view_points import spin_box

        card = Card("Earn XP")
        for n, (key, name, what, limits) in enumerate(EARN_ROWS):
            spin = spin_box(levels[key], limits)
            spin.editingFinished.connect(lambda k=key, s=spin: self._set(**{k: int(s.value())}))
            card.row(name, spin, unit(tr(what)), last=n == len(EARN_ROWS) - 1)
        return card

    def _level_up(self, levels: dict[str, Any]) -> Card:
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.view_points import spin_box, text_box

        card = Card("Level Up")
        first = spin_box(levels["base"], (10, 100000, 10))
        first.editingFinished.connect(lambda: self._set(base=int(first.value())))
        card.row("Level 1", first, unit(tr("XP")))
        nxt = spin_box(levels["growth"], (0, 100000, 10))
        nxt.editingFinished.connect(lambda: self._set(growth=int(nxt.value())))
        card.row("Each Next", nxt, unit(tr("more")))
        word = text_box(levels["level_word"], 30, word=True)
        word.editingFinished.connect(lambda: self._set(level_word=word.text().strip().lstrip("!").lower()
                                                       or levels["level_word"]))
        card.row("Check Level", word)
        titles = Switch()
        titles.setChecked(bool(levels["titles_in_replies"]))
        titles.setAccessibleName(tr("Titles in Replies"))
        titles.toggled.connect(lambda on: self._set(titles_in_replies=bool(on)))
        card.row("Titles in Replies", titles)
        at = int(levels["platforms"]["twitch"].get("vip_level", 0))
        vip = spin_box(at or 25, (1, 1000, 1))
        vip.setToolTip(tr("Reaching this level makes a Twitch viewer a VIP of your channel, once."))
        vip.setVisible(bool(at))
        vip.editingFinished.connect(lambda: self._set_place("twitch", vip_level=int(vip.value())))
        vip_on = Switch()
        vip_on.setChecked(bool(at))
        vip_on.setAccessibleName(tr("Twitch VIP at a Level"))
        vip_on.toggled.connect(lambda on: (vip.setVisible(bool(on)),
                                           self._set_place("twitch", vip_level=int(vip.value()) if on else 0)))
        from sprigcast.app import shown_places

        line = card.row("Twitch VIP at Level", vip, vip_on)
        line.setHidden("twitch" in shown_places.chat_hidden())
        chips = {place: place_chip(place, name, levels["platforms"][place]["enabled"],
                                   lambda on, p=place: self._set_place(p, enabled=bool(on))) for place, name in PLACE_NAMES.items()}
        card.row("Places", *chips.values(), last=True)
        shown_places.show_mine(chips)
        return card

    def _set_place(self, place: str, **changes) -> None:
        data = bot_data()
        platforms = {k: dict(v) for k, v in data["levels"]["platforms"].items()}
        if all(platforms[place].get(k) == v for k, v in changes.items()):
            return
        platforms[place].update(changes)
        data["levels"] = {**data["levels"], "platforms": platforms}
        keep(self, data)

    def _titles(self, levels: dict[str, Any]) -> Card:
        from sprigcast import chat_levels

        card = Card("Titles")
        card.body.setContentsMargins(14, 12, 14, 12)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        titles = levels["titles"]
        for n, row in enumerate(titles):
            grid.addWidget(self._title_card(row), n // 3, n % 3)
        if len(titles) < chat_levels.MOST_TITLES:
            add = QPushButton("+ " + tt("Add Title"))
            add.setObjectName("addTitle")
            add.setCursor(Qt.CursorShape.PointingHandCursor)
            add.setStyleSheet(f"#addTitle {{ background: transparent; border: 1px dashed {theme.MUTED};"
                              f" border-radius: 10px; color: {theme.ACCENT}; font-size: 14px; font-weight: 800;"
                              " min-height: 46px; max-height: 46px; padding: 0px; margin: 0px; }")
            add.setFixedHeight(48)
            add.clicked.connect(lambda: self._edit_title(None))
            n = len(titles)
            grid.addWidget(add, n // 3, n % 3)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        card.body.addLayout(grid)
        return card

    def _title_card(self, row: dict[str, Any]) -> QFrame:
        from sprigcast.app import icons

        tile = QFrame()
        tile.setObjectName("titleTile")
        tile.setStyleSheet(f"#titleTile {{ background: {theme.RAISED}; border: 1px solid {theme.PANE_LINE};"
                           " border-radius: 10px; }")
        tile.setFixedHeight(48)
        lay = QHBoxLayout(tile)
        lay.setContentsMargins(10, 0, 8, 0)
        lay.setSpacing(10)
        disc = QLabel(str(row["level"]))
        disc.setObjectName("levelDisc")
        disc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        disc.setFixedSize(QSize(32, 32))
        disc.setStyleSheet(f"#levelDisc {{ border: 2px solid {theme.ACCENT}; border-radius: 16px; color: {theme.TEXT_BRIGHT};"
                           " font-size: 13px; font-weight: 900; background: transparent; }")
        lay.addWidget(disc)
        name = words(row["title"], 15, 800, theme.TEXT_BRIGHT)
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(name, 1)
        for kind, tip, act in (("pencil", tr("Change {title}", title=row["title"]), lambda: self._edit_title(row)),
                               ("x", tr("Remove {title}", title=row["title"]), lambda: self._remove_title(row))):
            b = (mini_x() if kind == "x" else QPushButton())
            if kind == "pencil":
                b.setIcon(icons.icon("pencil", theme.MUTED, 16))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setFixedSize(QSize(26, 26))
            b.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.MUTED};"
                            " font-size: 16px; min-height: 24px; max-height: 24px; padding: 0px; margin: 0px; }")
            b.clicked.connect(act)
            lay.addWidget(b)
        return tile

    def _edit_title(self, row: dict[str, Any] | None) -> None:
        from sprigcast import chat_levels
        from sprigcast.app.mod_filter_settings import keys_popup

        titles = bot_data()["levels"]["titles"]
        start = row or {"level": (max((t["level"] for t in titles), default=0) + 10), "title": ""}
        got = keys_popup(self, tr("Title") if row else tr("New Title"), "pack:crown",
                         {"level": start["level"], "title": start["title"]}, (("Quick Start", ("level", "title")),),
                         {"level": "At Level", "title": "Title"}, typed={"level": (1, chat_levels.MAX_LEVEL, 1)})
        if got is None:
            return
        values = got[0]
        title = " ".join(str(values["title"]).split())[:chat_levels.TITLE_LEN]
        if not title:
            return
        kept = [t for t in titles if t is not row and t != row and t["level"] != int(values["level"])]
        self._set(titles=sorted([*kept, {"level": int(values["level"]), "title": title}], key=lambda t: t["level"]))
        self.refresh()

    def _remove_title(self, row: dict[str, Any]) -> None:
        titles = bot_data()["levels"]["titles"]
        self._set(titles=[t for t in titles if t != row])
        self.refresh()


# Leaderboards -------------------------------------------------------------------------------------------------


class BoardsTab(QWidget):
    saved = Signal(dict)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app.segmented import Segmented

        self.setStyleSheet("background: transparent;")
        self._period = str(QSettings().value("chat_window/sub/boards", "month") or "month")
        self._picked = ""  # a viewer's key
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CARD_GAP)
        self.board = Card("Top Chatters")
        self.board.bar.addStretch(1)
        self.period = Segmented([("month", tt("This Month")), ("all", tt("All Time"))],
                                self._period if self._period in ("month", "all") else "month")
        self.period.picked.connect(self._pick_period)
        self.board.bar.addWidget(self.period)
        self.board.body.setContentsMargins(0, 0, 0, 0)
        self.rows = QVBoxLayout()
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(0)
        self.board.body.addLayout(self.rows)
        self.board.body.addStretch(1)
        row.addWidget(self.board, 3)
        self.side = QVBoxLayout()
        self.side.setSpacing(CARD_GAP)
        row.addLayout(self.side, 2)
        # (the window's foot, while this tab shows)
        self.foot_widgets = []
        for name, kind, act in (("Back Up", "plain", self._back_up), ("Restore", "plain", self._restore),
                                ("Start Fresh", "bad", self._start_fresh)):
            b = button(name, kind, height=34)
            b.clicked.connect(act)
            self.foot_widgets.append(b)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def _pick_period(self, period: str) -> None:
        self._period = period
        QSettings().setValue("chat_window/sub/boards", period)
        self.refresh()

    def refresh(self) -> None:
        from sprigcast import chat_bot, chat_levels
        from sprigcast.app.view_run import clear

        data = bot_data()
        unit_name = data["points"]["name"]
        clear(self.rows)
        self.rows.addWidget(self._line(("", tr("Viewer"), tr("Level"), unit_name, tr("Messages")), header=True))
        leaders = chat_bot.leaders(self._period, BOARD_ROWS)
        levels = data["levels"]
        for n, leader in enumerate(leaders, 1):
            stats = chat_bot.viewer_stats(leader["key"]) or {}
            level = chat_levels.level_of(int(stats.get("xp", 0)), levels) if levels["enabled"] else 0
            title = chat_levels.title_for(level, levels) if level else ""
            self.rows.addWidget(self._line((str(n), leader["name"], (level, title), f"{leader['score']:,}",
                                            f"{int(stats.get('lines', 0)):,}"), key=leader["key"],
                                           last=n == len(leaders)))
        if not leaders:
            empty = unit(tr("Nobody has earned {name} yet.", name=unit_name))
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setContentsMargins(0, 24, 0, 24)
            self.rows.addWidget(empty)
        self._fill_side(data)

    def _line(self, cells: tuple, header: bool = False, key: str = "", last: bool = False) -> QFrame:
        line = QFrame()
        line.setObjectName("boardRow")
        picked = bool(key) and key == self._picked
        edge = "transparent" if last else theme.PANE_LINE
        if picked:  # (Petal) the menu's picked row: raised, with its rim
            rim = theme.shade(theme.RAISED, 0.18 if theme.mode_in_use != "light" else -0.14)
            line.setStyleSheet(f"#boardRow {{ background: {theme.RAISED}; border: 1px solid {rim}; border-radius: 8px; }}")
        else:
            line.setStyleSheet(f"#boardRow {{ background: transparent; border: none; border-bottom: 1px solid {edge}; }}")
        line.setFixedHeight(36 if header else ROW_H)
        if key:
            line.setCursor(Qt.CursorShape.PointingHandCursor)
            line.mousePressEvent = lambda _e, k=key: self._pick(k)
        lay = QHBoxLayout(line)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(10)
        rank, name, level, score, lines = cells
        colour = theme.MUTED if header else theme.TEXT_BRIGHT
        first = words(rank, 14, 800, theme.ACCENT if rank in ("1", "2", "3") else colour)
        first.setFixedWidth(26)
        lay.addWidget(first)
        if key:
            lay.addWidget(logo(key.split(":", 1)[0], 22))
        else:
            lay.addSpacing(22)
        who = words(name, 13 if header else 15, 600 if header else 800, colour)
        who.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(who, 1)
        if isinstance(level, tuple):
            number, title = level
            cell = QLabel(f"<b>{number}</b>&nbsp;&nbsp;<span style='color:{theme.MUTED}'>{title}</span>" if number
                          else "—")
            cell.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 14px; background: transparent;")
        else:
            cell = words(level, 13, 600, colour)
        cell.setFixedWidth(130)
        lay.addWidget(cell)
        for text, width in ((score, 90), (lines, 90)):
            label = words(text, 13 if header else 14, 600 if header else 800, colour)
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            label.setFixedWidth(width)
            lay.addWidget(label)
        return line

    def _pick(self, key: str) -> None:
        self._picked = key
        self.refresh()

    # The viewer beside the list ------------------------------------------------------------------------------

    def _fill_side(self, data: dict[str, Any]) -> None:
        from sprigcast import chat_bot, chat_levels
        from sprigcast.app.view_run import clear

        clear(self.side)
        stats = chat_bot.viewer_stats(self._picked) if self._picked else None
        if stats is None:
            self._picked = ""
            self.side.addWidget(self._find_card())
            self.side.addStretch(1)
            return
        card = Card(stats["name"])
        card.title.setText(stats["name"])  # a viewer's name stays as they wrote it
        card.bar.insertWidget(1, logo(self._picked.split(":", 1)[0], 20))
        card.bar.addStretch(1)
        close = mini_x()
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setToolTip(tr("Close"))
        close.setAccessibleName(tr("Close"))
        close.setFixedSize(QSize(24, 24))
        close.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.MUTED};"
                            " font-size: 16px; min-height: 22px; max-height: 22px; padding: 0px; margin: 0px; }")
        close.clicked.connect(lambda: self._pick(""))
        card.bar.addWidget(close)
        levels = data["levels"]
        rows: list[tuple[str, str]] = []
        if levels["enabled"]:
            level = chat_levels.level_of(int(stats["xp"]), levels)
            title = chat_levels.title_for(level, levels)
            rows.append(("Level", f"{level} · {title}" if title else str(level)))
        rows.append((data["points"]["name"], f"{int(stats['points']):,}"))
        for kind in data["points"]["extra"]:
            rows.append((kind["name"], f"{int(stats['extra'].get(kind['key'], 0)):,}"))
        rows += [("Watched", watched(int(stats.get("watch_min", 0)))), ("Messages", f"{int(stats.get('lines', 0)):,}"),
                 ("First Seen", day(float(stats.get("first", 0))))]
        for n, (name, value) in enumerate(rows):
            card.row(name, words(value, 14, 800, theme.TEXT_BRIGHT), last=n == len(rows) - 1)
        self.side.addWidget(card)
        self.side.addWidget(self._change_card(data))
        self.side.addStretch(1)

    def _find_card(self) -> Card:
        from sprigcast import chat_bot

        card = Card("Find a Viewer")
        card.body.setContentsMargins(14, 10, 14, 10)
        card.body.setSpacing(6)
        box = QLineEdit()
        from sprigcast.app.settings_dialog import FIELD_STYLE

        box.setStyleSheet(FIELD_STYLE)
        box.setPlaceholderText(tr("Type a name"))
        box.setMinimumHeight(34)
        card.body.addWidget(box)
        found = QVBoxLayout()
        found.setSpacing(0)
        card.body.addLayout(found)

        def look(text: str) -> None:
            from sprigcast.app.view_run import clear

            clear(found)
            for row in chat_bot.find_viewers(text):
                b = QPushButton(row["name"])
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                from PySide6.QtGui import QIcon

                from sprigcast.app import platform_logos

                place = row["key"].split(":", 1)[0]
                if platform_logos.has_logo(place):
                    b.setIcon(QIcon(platform_logos.tile(place, 18)))
                b.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.TEXT_BRIGHT};"
                                " text-align: left; font-size: 14px; font-weight: 700; padding: 6px 2px;"
                                " min-height: 26px; max-height: 26px; padding: 0px; margin: 0px; }")
                b.clicked.connect(lambda _=False, k=row["key"]: self._pick(k))
                found.addWidget(b)

        box.textChanged.connect(look)
        return card

    def _change_card(self, data: dict[str, Any]) -> Card:
        from sprigcast.app.view_points import spin_box

        card = Card("Change Points")
        card.body.setContentsMargins(14, 12, 14, 12)
        card.body.setSpacing(10)
        top = QHBoxLayout()
        amount = spin_box(100, (1, 10 ** 6, 10), width=110)
        kind = QComboBox()
        kind.addItem(data["points"]["name"], "")
        for extra in data["points"]["extra"]:
            kind.addItem(extra["name"], extra["key"])
        kind.setMinimumHeight(34)
        top.addWidget(amount)
        top.addStretch(1)
        top.addWidget(kind, 1)
        card.body.addLayout(top)
        foot = QHBoxLayout()
        foot.addStretch(1)
        take = button("Take", height=34)
        give = button("Give", "good", height=34)
        take.clicked.connect(lambda: self._change(-amount.value(), kind.currentData()))
        give.clicked.connect(lambda: self._change(amount.value(), kind.currentData()))
        foot.addWidget(take)
        foot.addWidget(give)
        card.body.addLayout(foot)
        return card

    def _change(self, amount: int, kind: str) -> None:
        from sprigcast import chat_bot

        key = self._picked
        if not key:
            return
        if kind:
            chat_bot.add_extra(key, kind, amount)
        else:
            chat_bot.add_points(key, amount, earned=False, why="you")
        chat_bot.save_points()
        self.refresh()

    # The foot ------------------------------------------------------------------------------------------------

    def _back_up(self) -> None:
        from sprigcast import chat_bot

        where, _ = QFileDialog.getSaveFileName(self, tr("Back Up"), f"sprigcast-points-{time.strftime('%Y-%m-%d')}.json",
                                               tr("Points back-up (*.json)"))
        if not where:
            return
        try:
            chat_bot.backup_points(where)
        except (OSError, ValueError) as exc:
            from sprigcast.app.message import information

            information(self, tr("Back Up"), str(exc))

    def _restore(self) -> None:
        from sprigcast import chat_bot
        from sprigcast.app.message import confirm, information

        where, _ = QFileDialog.getOpenFileName(self, tr("Restore"), "", tr("Points back-up (*.json)"))
        if not where or not confirm(self, tr("Restore Points?"),
                                    tr("Everyone's points, levels and stats become the back-up's."), tr("Restore"),
                                    tr("Keep Today's")):
            return
        try:
            chat_bot.restore_points(where)
        except (OSError, ValueError) as exc:
            information(self, tr("Restore"), str(exc))
        self.refresh()

    def _start_fresh(self) -> None:
        from sprigcast import chat_bot
        from sprigcast.app.message import confirm

        month = self._period == "month"
        text = (tr("This month's list starts fresh. Everyone keeps the points they have.") if month
                else tr("Everyone's points, levels and lists go. This can't be undone."))
        if not confirm(self, tr("Start Fresh?"), text, tr("Start Fresh"), tr("Keep")):
            return
        chat_bot.reset_points("month" if month else "all")
        self._picked = ""
        self.refresh()


# The page ---------------------------------------------------------------------------------------------------------


class LevelsPage(QWidget):
    """Viewers › Levels & Leaderboards: the head (Levels On, Levels / Leaderboards) over the picked tab."""

    saved = Signal(dict)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.segmented import Segmented

        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.page = ModPage("Levels & Leaderboards")
        box.addWidget(self.page)
        self.on_words = words(tt("Levels On"), 14, 800, theme.TEXT_BRIGHT)
        self.page.head.addWidget(self.on_words)
        self.levels_on = Switch()
        self.levels_on.setAccessibleName(tr("Levels On"))
        self.levels_on.toggled.connect(self._switched)
        self.page.head.addWidget(self.levels_on)
        self.page.head.addSpacing(8)
        last = str(QSettings().value(SUB, "levels") or "levels")
        self.tabs = Segmented([("levels", tt("Levels")), ("leaders", tt("Leaderboards"))],
                              last if last in ("levels", "leaders") else "levels")
        self.page.head.addWidget(self.tabs)
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background: transparent; }")
        self.page.well.addWidget(self.stack, 1)
        self.levels = LevelsTab()
        self.boards = BoardsTab()
        for tab in (self.levels, self.boards):
            tab.saved.connect(self.saved.emit)
            self.stack.addWidget(tab)
        self.foot_widgets = self.boards.foot_widgets
        self.tabs.picked.connect(self._picked)
        self._picked(self.tabs.value())

    def open_tab(self, tab: str) -> None:
        if tab in ("levels", "leaders"):
            self.tabs.set_value(tab)
            self._picked(tab)

    def _picked(self, tab: str) -> None:
        QSettings().setValue(SUB, tab)
        self.stack.setCurrentWidget(self.levels if tab == "levels" else self.boards)
        self.on_words.setVisible(tab == "levels")
        self.levels_on.setVisible(tab == "levels")
        for widget in self.foot_widgets:  # (Petal) Back Up, Restore and Start Fresh while Leaderboards shows
            widget.setProperty("tabHidden", tab != "leaders")
            if self.isVisible():
                widget.setVisible(tab == "leaders")
        self._show_on()

    def _show_on(self) -> None:
        self.levels_on.blockSignals(True)
        self.levels_on.setChecked(bool(bot_data()["levels"]["enabled"]))
        self.levels_on.blockSignals(False)

    def _switched(self, on: bool) -> None:
        data = bot_data()
        data["levels"] = {**data["levels"], "enabled": bool(on)}
        keep(self, data)
        self.levels.refresh()
