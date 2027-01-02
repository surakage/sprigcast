"""Viewers › Points & Games › Games (Petal pc-08 view-games-*.png, VIEWERS-SPEC.md; user "looks good" 2026-12-28 on
"today's is a long list").

Three columns of game cards (Play Alone, With Others, Whole Chat), then Items and Wins as one-line cards, then Every
Game: the bets, wait and loss limit set once for all of them. A card: its icon, name, chat word and switch, the one
number that matters, and Settings (the shared pop-up: the chat word and that game's own numbers only).

The games are the Chat Bot's (sprigcast/chat_games.py, Hickory); they keep in the Chat Bot's settings."""

from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.moderation_pages import CARD_GAP, button, card_style, words, wrapped
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

# (Petal) the columns, and each game: (key, line icon). Emote Combo and Pyramid join Whole Chat once they're built.
COLUMNS = (("Play Alone", "pack:smile", (("roulette", "pack:target"), ("slots", "pack:star"),
                                          ("coinflip", "pack:refresh"))),
           ("With Others", "pack:people", (("duel", "pack:swords"), ("pot", "pack:cup"), ("heist", "pack:lock"))),
           ("Whole Chat", "pack:chat", (("bingo", "pack:smile"), ("combo", "pack:ribbon"), ("pyramid", "pack:shapes"))))
# (Fir, chat_emote_games) played with emotes, so no chat word: a switch, how many it takes, and the prize
EMOTE_GAMES = {"combo": ("Emote Combo", "Lines", (3, 100, 1)), "pyramid": ("Emote Pyramid", "Wide", (2, 10, 1))}
ITEMS = (("give", "pack:share"), ("trade", "pack:undo"), ("wins", "pack:bars"))
EVERY = (("min_bet", "Smallest Bet", ""), ("max_bet", "Biggest Bet", ""), ("cooldown_s", "Wait Between Plays", "s"),
         ("loss_limit", "Loss Limit per Stream", ""))
# Each game's own Settings: the keys after its chat word
OWN_KEYS = {"roulette": ("win_chance",), "pot": ("pot_join_s",), "heist": ("heist_join_s", "heist_chance"),
            "bingo": ("bingo_prize", "bingo_s")}
LABELS = {"word": "Chat Word", "win_chance": "Win Chance", "pot_join_s": "Pot Open For",
          "heist_join_s": "Crew Gathers For", "heist_chance": "Win Chance", "bingo_prize": "Prize", "bingo_s": "Lasts",
          "bingo_emotes": "Emotes"}
UNITS = {"win_chance": "%", "pot_join_s": "s", "heist_join_s": "s", "heist_chance": "%", "bingo_s": "s"}
TYPED = {"win_chance": (1, 99, 1), "pot_join_s": (15, 600, 5), "heist_join_s": (15, 600, 5),
         "heist_chance": (1, 90, 1), "bingo_prize": (1, 10 ** 6, 10), "bingo_s": (15, 900, 5)}


def game_name(game: str) -> str:
    if game in EMOTE_GAMES:
        return EMOTE_GAMES[game][0]
    from sprigcast import chat_games

    return chat_games.GAME_NAMES[game]


def emote_games() -> dict[str, dict[str, Any]]:
    from sprigcast import chat_emote_games

    return chat_emote_games.one().get()


def games() -> dict[str, Any]:
    from sprigcast import chat_bot

    return dict(chat_bot.load()["games"])


def line_for(game: str, g: dict[str, Any]) -> str:
    """(Petal) the one number that matters on a card."""
    if game == "roulette":
        return tr("{n}% Win", n=g["win_chance"])
    if game == "slots":
        return tr("Up to 15x")
    if game == "coinflip":
        return tr("Heads or Tails")
    if game == "duel":
        if walkers_duel():
            return tr("Chat Walkers")  # (Petal) its !duel answers while its own duels are on
        return tr("Winner Takes All")
    if game == "pot":
        return tr("Winner Takes All")
    if game == "heist":
        return tr("{n}% Win", n=g["heist_chance"])
    if game == "bingo":
        return tr("Wins {n}", n=f"{g['bingo_prize']:,}")
    return ""


def game_reset(game: str, own: tuple) -> dict[str, Any]:
    """What a game's Reset puts back: its chat word and own numbers as SprigCast comes."""
    from sprigcast import chat_games

    base = chat_games.clean({})
    out = {"word": "!" + str(base["words"].get(game, game)), **{k: base[k] for k in own if k in base}}
    if game == "bingo":
        out["bingo_emotes"] = "\n".join(str(base["bingo_emotes"]).split())
    return out


def walkers_duel() -> bool:
    try:
        from sprigcast import chat_bot

        return "duel" in chat_bot.plugin_words()
    except Exception:  # noqa: BLE001
        return False


def chat_picture(lines: list[tuple[str, str, str]]):
    """(Petal's game pop-ups) a few made-up chat lines, as the Preview: [(who, place, text)]."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath

    from sprigcast.app import platform_logos

    scale, w, h = 2, 220, 190
    image = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    frame = QPainterPath()
    frame.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 10, 10)
    p.fillPath(frame, QColor(theme.CHROME))
    p.setPen(QColor(theme.PANE_LINE))
    p.drawPath(frame)
    font = QFont()
    font.setPixelSize(11)
    top = 12.0
    for who, place, text in lines:
        if platform_logos.has_logo(place):
            p.drawPixmap(QRectF(14, top + 1, 12, 12).toRect(), platform_logos.tile(place, 12))
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(32, top - 1, w - 44, 16), Qt.AlignmentFlag.AlignVCenter, who)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT))
        box = p.boundingRect(QRectF(14, top + 16, w - 28, 200), Qt.TextFlag.TextWordWrap, text)
        p.drawText(QRectF(14, top + 16, w - 28, box.height()), Qt.TextFlag.TextWordWrap, text)
        top += 16 + box.height() + 12
    p.end()
    return image


def game_sample(game: str, values: dict[str, Any]):
    """The Preview for a game's Settings: someone plays, the bot answers (names and numbers made up)."""
    word = "!" + (str(values.get("word") or game).strip().lstrip("!") or game)
    unit = "Leaves"
    try:
        from sprigcast import chat_bot

        unit = chat_bot.load()["points"]["name"]
    except Exception:  # noqa: BLE001
        pass
    if game == "heist":
        return chat_picture([("mossy_fern", "twitch", f"{word} 100"), ("riverotter", "kick", f"{word} 50"),
                             ("sprout_helper", "twitch", f"mossy_fern made it out with 160 {unit}!")])
    if game == "bingo":
        emote = (str(values.get("bingo_emotes") or "").split() or ["🍯"])[0]
        prize = int(values.get("bingo_prize") or 200)
        return chat_picture([("CozyFern", "twitch", word), ("Juniper", "youtube", emote),
                             ("sprout_helper", "twitch", f"Juniper found it and wins {prize:,} {unit}!")])
    if game in EMOTE_GAMES:
        least = int(values.get("min") or 5)
        prize = int(values.get("prize") or 10)
        said = (f"🔥 {least}x 🐸 combo! Everyone in it gets {prize:,} {unit}." if game == "combo"
                else f"mossy_fern built a {least}-wide 🐸 pyramid and wins {prize:,} {unit}!")
        return chat_picture([("mossy_fern", "twitch", "🐸"), ("acornhat", "twitch", "🐸 🐸"),
                             ("sprout_helper", "twitch", said)])
    return chat_picture([("mossy_fern", "twitch", f"{word} 100"),
                         ("sprout_helper", "twitch", f"mossy_fern plays and wins 200 {unit}!")])


class GameCard(QFrame):
    def __init__(self, game: str, icon: str, page: "GamesPage", one_line: bool = False):
        super().__init__()
        from sprigcast.app.live_stage import Switch

        self.game, self.icon, self.page = game, icon, page
        self.setObjectName("modCard")
        self.setStyleSheet(card_style())
        # (Petal) taller on a tall window: 83 to 112 (one-line cards 56 to 60), the room shared evenly (two-line names need 56: at 48 the rows
        # touched on a 768 high screen)
        self.setMinimumHeight(56 if one_line else 83)
        self.setMaximumHeight(60 if one_line else 112)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 6, 14, 6)
        box.setSpacing(2)
        top = QWidget()
        top.setStyleSheet("background: transparent;")
        line = QHBoxLayout(top)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        self.mark = QLabel()
        self.mark.setStyleSheet("background: transparent;")
        line.addWidget(self.mark)
        line.addWidget(wrapped(tt(game_name(game)), 15, 800, theme.TEXT_BRIGHT))
        self.word = words("", 13, 600, theme.MUTED)
        self.word.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.word.setMinimumWidth(0)
        self.word.installEventFilter(self)  # (its room changes with the name beside it, not only with the card)
        line.addWidget(self.word, 1)
        if one_line:
            pencil = QPushButton()
            from sprigcast.app import icons

            pencil.setIcon(icons.icon("pencil", theme.MUTED, 16))
            pencil.setFixedSize(QSize(28, 28))
            pencil.setCursor(Qt.CursorShape.PointingHandCursor)
            pencil.setToolTip(tr("Change the Chat Word"))
            pencil.setAccessibleName(tr("Change the Chat Word"))
            pencil.setStyleSheet("QPushButton { background: transparent; border: none; min-height: 26px; max-height: 26px; padding: 0px; margin: 0px; }")
            pencil.clicked.connect(lambda: page.open_settings(game))
            line.addWidget(pencil)
        self.switch = Switch()
        self.switch.setAccessibleName(tt(game_name(game)))
        self.switch.toggled.connect(lambda on: page.switched(game, bool(on)))
        line.addWidget(self.switch)
        box.addWidget(top)
        self.number = None
        if not one_line:
            foot = QWidget()
            foot.setStyleSheet("background: transparent;")
            low = QHBoxLayout(foot)
            low.setContentsMargins(0, 0, 0, 0)
            self.number = wrapped("", 14, 800, theme.TEXT_BRIGHT)
            low.addWidget(self.number, 1)
            more = button("Settings", height=30)
            more.clicked.connect(lambda: page.open_settings(game))
            low.addWidget(more)
            box.addWidget(foot)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self._fit_word()
        return False

    def _fit_word(self) -> None:
        """(Petal) the chat word shows whole or not at all, never cut ("!bigwir")."""
        text = self.word.property("full") or ""
        fits = self.word.fontMetrics().horizontalAdvance(text) <= self.word.width()
        self.word.setText(text if fits else "")

    def show_game(self, g: dict[str, Any]) -> None:
        from sprigcast.app import icons

        if self.game in EMOTE_GAMES:
            row = g["emote"][self.game]
            on = bool(row["enabled"])
            self.word.setProperty("full", "")
            self.word.setText("")
            number = tr("{n} {what} · Wins {prize}", n=row["min"], what=tt(EMOTE_GAMES[self.game][1]),
                        prize=f"{row['prize']:,}")
        else:
            on = bool(g["on"].get(self.game, True))
            self.word.setProperty("full", "!" + str(g["words"].get(self.game, self.game)))
            self._fit_word()
            number = line_for(self.game, g)
        self.switch.blockSignals(True)
        self.switch.setChecked(on)
        self.switch.blockSignals(False)
        self.mark.setPixmap(icons.pixmap(self.icon, theme.TEXT_BRIGHT if on else theme.MUTED, 18))
        if self.number is not None:
            self.number.setText(number)
            self.number.setStyleSheet(f"color: {theme.TEXT_BRIGHT if on else theme.MUTED}; font-size: 14px;"
                                      " font-weight: 800; background: transparent;")


def heading(text: str, icon: str) -> QWidget:
    from sprigcast.app import icons

    row = QWidget()
    row.setStyleSheet("background: transparent;")
    row.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)  # (the cards take a tall page's room)
    lay = QHBoxLayout(row)
    lay.setContentsMargins(2, 2, 0, 0)
    lay.setSpacing(10)
    mark = QLabel()
    mark.setPixmap(icons.pixmap(icon, theme.TEXT, 18))
    mark.setStyleSheet("background: transparent;")
    lay.addWidget(mark)
    lay.addWidget(words(tt(text), 15, 800, theme.TEXT_BRIGHT))
    lay.addStretch(1)
    return row


class GamesPage(QWidget):
    """The Games tab's body (the page's head, with Games On and the tabs, is Points & Games')."""

    saved = Signal(dict)  # the Chat Bot's settings as kept (the Chat Bot window, if made, takes them as its own)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        grid = QGridLayout()
        grid.setHorizontalSpacing(CARD_GAP)
        grid.setVerticalSpacing(8)
        self.cards: dict[str, GameCard] = {}
        for column, (title, icon, listed) in enumerate(COLUMNS):
            grid.addWidget(heading(title, icon), 0, column)
            for row, (game, game_icon) in enumerate(listed, start=1):
                card = GameCard(game, game_icon, self)
                grid.addWidget(card, row, column)
                self.cards[game] = card
        for column in range(3):
            grid.setColumnStretch(column, 1)
        # (Petal) Items and Wins in the same columns as the three above
        under = grid.rowCount()
        grid.addWidget(heading("Items and Wins", "pack:folder"), under, 0, 1, 3)
        for column, (game, icon) in enumerate(ITEMS):
            card = GameCard(game, icon, self, one_line=True)
            grid.addWidget(card, under + 1, column % 3)
            self.cards[game] = card
        box.addLayout(grid, 1)
        box.addWidget(self._every())
        box.addStretch(0)

    def _every(self) -> QFrame:
        from PySide6.QtWidgets import QSpinBox

        from sprigcast.app.live_stage import Switch
        from sprigcast.app.moderation_pages import Card
        from sprigcast.app.settings_dialog import CENTRED

        card = Card("Every Game")
        card.bar.addStretch(1)
        card.bar.addWidget(words(tt("Only While Live"), 14, 800, theme.TEXT_BRIGHT))
        self.live_only = Switch()
        self.live_only.setAccessibleName(tr("Only While Live"))
        self.live_only.toggled.connect(lambda on: self._keep(live_only=bool(on)))
        card.bar.addWidget(self.live_only)
        row = QHBoxLayout()
        row.setContentsMargins(0, 6, 0, 8)
        row.setSpacing(0)
        self.every: dict[str, QSpinBox] = {}
        for i, (key, name, unit) in enumerate(EVERY):
            if i:
                rule = QFrame()
                rule.setFixedWidth(1)
                rule.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
                row.addWidget(rule)
            cell = QVBoxLayout()
            cell.setSpacing(6)
            label = words(tt(name), 13, 600, theme.MUTED)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.addWidget(label)
            spin = QSpinBox()
            spin.setRange(0, 10 ** 9)
            spin.setGroupSeparatorShown(True)
            spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setStyleSheet(CENTRED)
            spin.setFixedSize(96, 32)
            spin.editingFinished.connect(lambda k=key, s=spin: self._keep(**{k: int(s.value())}))
            spin.setAccessibleName(tt(name))
            line = QHBoxLayout()
            line.addStretch(1)
            line.addWidget(spin)
            if unit:
                line.addWidget(words(unit, 13, 600, theme.MUTED))
            line.addStretch(1)
            cell.addLayout(line)
            row.addLayout(cell, 1)
            self.every[key] = spin
        card.body.addLayout(row)
        return card

    def refresh(self) -> None:
        g = {**games(), "emote": emote_games()}
        for card in self.cards.values():
            card.show_game(g)
        self.live_only.blockSignals(True)
        self.live_only.setChecked(bool(g["live_only"]))
        self.live_only.blockSignals(False)
        for key, spin in self.every.items():
            spin.blockSignals(True)
            spin.setValue(int(g[key]))
            spin.blockSignals(False)

    def _keep(self, **changes) -> dict[str, Any]:
        from sprigcast import chat_bot

        data = chat_bot.load()
        data["games"] = {**data["games"], **changes}
        try:
            kept = chat_bot.save(data)
        except ValueError as exc:  # a chat word a plugin owns
            log.info("games: not kept (%s)", exc)
            from sprigcast.app import message

            message.inform(self, tr("Games"), str(exc)) if hasattr(message, "inform") else None
            self.refresh()
            return {}
        self.saved.emit(kept)
        self.refresh()
        return kept

    def switched(self, game: str, on: bool) -> None:
        if game in EMOTE_GAMES:
            from sprigcast import chat_emote_games

            chat_emote_games.one().apply({game: {"enabled": bool(on)}})
            self.refresh()
            return
        self._keep(on={**games()["on"], game: on})

    def set_all(self, on: bool) -> None:
        self._keep(enabled=bool(on))

    def open_settings(self, game: str) -> None:
        from sprigcast import chat_games
        from sprigcast.app.mod_filter_settings import WordCards, keys_popup

        if game in EMOTE_GAMES:
            self._emote_settings(game)
            return
        g = games()
        own = OWN_KEYS.get(game, ())
        values: dict[str, Any] = {"word": "!" + str(g["words"].get(game, game)), **{k: g[k] for k in own}}
        steps: list = [("Quick Start", ("word", *own))]
        own_fields = {}
        if game == "bingo":
            values["bingo_emotes"] = "\n".join(str(g["bingo_emotes"]).split())
            steps.append(("The Emotes", ("bingo_emotes",)))
            own_fields["bingo_emotes"] = lambda text, _d: WordCards(text, "", across=4, big=True)
        icon = dict(ITEMS).get(game) or next(i for _t, _c, listed in COLUMNS for k, i in listed if k == game)
        from sprigcast.app.view_run import points_name

        units = {**UNITS, "bingo_prize": points_name()}  # (Petal) the prize box ends where the others do
        got = keys_popup(self, chat_games.GAME_NAMES[game], icon, values, tuple(steps), dict(LABELS), units,
                         {k: TYPED[k] for k in own}, on=bool(g["on"].get(game, True)),
                         panel_titles={"Quick Start": chat_games.GAME_NAMES[game]}, own_fields=own_fields,
                         sample=lambda v, gm=game: game_sample(gm, v), reset=game_reset(game, own))
        if got is None:
            return
        new, on = got
        word = str(new.pop("word", "") or "").strip().lstrip("!").lower()
        changes: dict[str, Any] = {k: new[k] for k in own if k in new}
        if game == "bingo" and "bingo_emotes" in new:
            changes["bingo_emotes"] = " ".join(str(new["bingo_emotes"]).split())
        changes["words"] = {**g["words"], game: word or g["words"].get(game, game)}
        changes["on"] = {**g["on"], game: bool(on)}
        self._keep(**changes)

    def _emote_settings(self, game: str) -> None:
        from sprigcast import chat_emote_games
        from sprigcast.app.mod_filter_settings import keys_popup

        name, what, limits = EMOTE_GAMES[game]
        row = emote_games()[game]
        icon = next(i for _t, _c, listed in COLUMNS for k, i in listed if k == game)
        labels = {"min": "Lines Needed" if game == "combo" else "Widest Line Needed", "prize": "Prize"}
        got = keys_popup(self, name, icon, {"min": row["min"], "prize": row["prize"]}, (("Quick Start", ("min", "prize")),),
                         labels, {"min": tt(what).lower()}, {"min": limits, "prize": (0, 10 ** 6, 10)},
                         on=bool(row["enabled"]), panel_titles={"Quick Start": name},
                         sample=lambda v, gm=game: game_sample(gm, v),
                         reset={k: v for k, v in __import__("sprigcast.chat_emote_games", fromlist=["x"]).DEFAULTS[game].items()
                                if k in ("min", "prize")})
        if got is None:
            return
        new, on = got
        chat_emote_games.one().apply({game: {"enabled": bool(on), "min": int(new["min"]), "prize": int(new["prize"])}})
        self.refresh()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()


class PointsGamesPage(QWidget):
    """Viewers › Points & Games: the head (Games On, Run Now / Games / Points) over the picked tab."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QStackedWidget

        from sprigcast.app.live_stage import Switch
        from sprigcast.app.moderation_pages import ModPage
        from sprigcast.app.segmented import Segmented

        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.page = ModPage("Points & Games")
        box.addWidget(self.page)
        self.on_words = words(tt("Games On"), 14, 800, theme.TEXT_BRIGHT)
        self.page.head.addWidget(self.on_words)
        self.games_on = Switch()  # (Petal) Games On on Games, Points On on Points, none on Run Now
        self.games_on.setAccessibleName(tr("Games On"))
        self.page.head.addWidget(self.games_on)
        self.page.head.addSpacing(8)
        last = str(QSettings().value("chat_window/sub/points", "games") or "games")
        tabs = [("run", tt("Run Now")), ("games", tt("Games")), ("points", tt("Points"))]
        self.tabs = Segmented(tabs, last if last in dict(tabs) else "games")
        self.page.head.addWidget(self.tabs)
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background: transparent; }")
        self.page.well.addWidget(self.stack, 1)
        self.games = GamesPage()
        from sprigcast.app.view_points import PointsTab

        self.points = PointsTab()
        self.games_on.toggled.connect(self._switched)
        self.games.saved.connect(lambda _d: self._show_on())
        self.points.saved.connect(lambda _d: self._show_on())
        self._made: dict[str, QWidget] = {"games": self.games, "points": self.points}
        self.stack.addWidget(self.games)
        self.stack.addWidget(self.points)
        self.tabs.picked.connect(self._picked)
        self._picked(self.tabs.value())
        self._show_on()

    def _switched(self, on: bool) -> None:
        if self.tabs.value() == "points":
            self.points.set_on(on)
        else:
            self.games.set_all(on)

    def _show_on(self) -> None:
        from sprigcast.app.view_points import points

        on = points()["enabled"] if self.tabs.value() == "points" else games()["enabled"]
        self.games_on.blockSignals(True)
        self.games_on.setChecked(bool(on))
        self.games_on.blockSignals(False)

    def _picked(self, tab: str) -> None:
        from PySide6.QtCore import QSettings

        QSettings().setValue("chat_window/sub/points", tab)
        made = self._made.get(tab)
        if made is None:
            from sprigcast.app.view_run import RunNowPage

            made = RunNowPage()
            self._made[tab] = made
            self.stack.addWidget(made)
        self.stack.setCurrentWidget(made)
        name = {"games": "Games On", "points": "Points On"}.get(tab, "")
        self.on_words.setText(tt(name))
        self.games_on.setAccessibleName(tt(name))
        self.on_words.setVisible(bool(name))
        self.games_on.setVisible(bool(name))
        self._show_on()
