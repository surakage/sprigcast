"""Ready-Made Commands as cards (Petal seven-ready, the shared pop-up look): the groups on the left, the group's
commands as cards three across in the middle, and a chat sample of the last one picked on the right.

Click a card to pick it; "Added" = already yours, "Mods" = only moderators can use it (left out in Mod Tools, where
all are). The old notes become tooltips. Fir's Stream Helpers words (!soall, !raiders, !timer, !timers, !nextad, !fact,
!slothfact, !critterfact) are built-in words, not rows in the commands list: their card turns the helper's switch on,
and "Added" means that switch is on."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr, tt

ACROSS = 3
MOST_ROWS = 7
CARD_H = 46
GROUP_ORDER = ("Fun", "Chat Basics", "Mod Tools")

# (word, group, who, Fir's switch, sample [(who, place, text)], tooltip)
HELPER_WORDS = (
    ("fact", "Fun", "everyone", "facts", [("mossy_fern", "twitch", "!fact"),
                                          ("sprout_helper", "twitch", "Otters hold hands while they sleep.")],
     "A fun fact about sloths or critters"),
    ("slothfact", "Fun", "everyone", "facts", [("mossy_fern", "twitch", "!slothfact"),
                                               ("sprout_helper", "twitch", "Sloths can swim faster than they walk.")],
     "A fun fact about sloths"),
    ("critterfact", "Fun", "everyone", "facts", [("mossy_fern", "twitch", "!critterfact"),
                                                 ("sprout_helper", "twitch", "Hedgehogs have about 5,000 quills.")],
     "A fun fact about a critter"),
    ("nextad", "Chat Basics", "everyone", "next_ad", [("mossy_fern", "twitch", "!nextad"),
                                                       ("sprout_helper", "twitch", "The next ad break is in 12 minutes.")],
     "When the next ad break is (Twitch)"),
    ("soall", "Mod Tools", "moderators", "group_shoutout",
     [("CozyFern", "twitch", "!soall riverotter juniper"),
      ("sprout_helper", "twitch", "Go give these streamers a follow: twitch.tv/riverotter twitch.tv/juniper")],
     "Shout out several streamers at once"),
    ("raiders", "Mod Tools", "moderators", "raid_thanks",
     [("CozyFern", "twitch", "!raiders"), ("sprout_helper", "twitch", "Thank you for the raids today: riverotter, juniper")],
     "Thank everyone who raided today (Twitch)"),
    ("timer", "Mod Tools", "moderators", "timers",
     [("CozyFern", "twitch", "!timer 10m snack break"), ("sprout_helper", "twitch", "Snack break is over!")],
     "A countdown: !timer 10m and its name"),
    ("timers", "Mod Tools", "moderators", "timers",
     [("CozyFern", "twitch", "!timers"), ("sprout_helper", "twitch", "Snack break: 6 min left")],
     "The countdowns running now"),
)


def _style() -> str:
    t = theme
    side = t.PANE_FILL
    return (f"QFrame#readySide {{ background: {side}; border: none; }}"
            f"QFrame#readyMid {{ background: {t.BG}; border: none; border-left: 1px solid {t.PANE_LINE};"
            f" border-right: 1px solid {t.PANE_LINE}; }}"
            f"QPushButton#readyGroup {{ background: transparent; color: {t.TEXT}; border: none; border-radius: 8px;"
            " padding: 0px 10px; text-align: left; font-size: 13px; font-weight: 700;"
            " min-height: 34px; max-height: 34px; }"
            f"QPushButton#readyGroup:hover {{ background: {t.RAISED_HOVER}; }}"
            f"QPushButton#readyGroup:checked {{ background: {t.RAISED}; color: {t.TEXT_BRIGHT}; font-weight: 800; }}"
            f"QPushButton#readyCard {{ background: {t.PANE_FILL}; border: 1px solid {t.PANE_LINE}; border-radius: 8px;"
            f" min-height: {CARD_H - 2}px; max-height: {CARD_H - 2}px; padding: 0px; }}"
            f"QPushButton#readyCard:hover {{ border-color: {t.FIELD_EDGE}; }}"
            f"QPushButton#readyCard:checked {{ background: {t.pick_fill()}; border-color: {t.shade(t.PICK_FILL, -0.3)}; }}"
            f"QPushButton#readyCard:disabled {{ background: {t.PANE_FILL}; border-color: {t.PANE_LINE}; }}")


class ReadyCard(QPushButton):
    """One command: its !word left; Added, Mods or a tick right."""

    def __init__(self, word: str, tag: str, owned: bool, tip: str):
        super().__init__()
        self.setObjectName("readyCard")
        self.setStyleSheet(_style())  # (its own sheet: the pop-up's sheet for every button would win otherwise)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(CARD_H)
        self.setAccessibleName("!" + word)
        self.owned = owned
        if tip:
            self.setToolTip(tr(tip))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(8)
        self.name = QLabel("!" + word)
        self.tag = QLabel(tr("Added") if owned else tr(tag) if tag else "")
        for label in (self.name, self.tag):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.name)
        lay.addStretch(1)
        lay.addWidget(self.tag)
        self.tick = QLabel()
        self.tick.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.tick)
        if owned:
            self.setEnabled(False)
        self.toggled.connect(lambda _on: self._look())
        self._look()

    def _look(self) -> None:
        picked = self.isChecked()
        ink = theme.PICK_TEXT if picked else theme.MUTED if self.owned else theme.TEXT_BRIGHT
        self.name.setStyleSheet(f"color: {ink}; font-size: 14px; font-weight: 800; background: transparent;")
        self.tag.setStyleSheet(f"color: {theme.PICK_TEXT if picked else theme.MUTED}; font-size: 12px;"
                               " font-weight: 600; background: transparent;")
        self.tag.setVisible(not picked and bool(self.tag.text()))
        self.tick.setVisible(picked)
        if picked:
            self.tick.setText("✓")
            self.tick.setStyleSheet(f"color: {theme.PICK_TEXT}; font-size: 16px; font-weight: 800;"
                                    " background: transparent;")


class ReadyMadeDialog(CardDialog):
    def __init__(self, parent: QWidget | None, have: set[str], helpers_on: dict[str, bool] | None = None):
        from sprigcast import chat_bot
        from sprigcast.app.chat_bot_window import sample_fill

        super().__init__(tr("Ready-Made Commands"), parent, width=980)
        self.flat_shell(None)
        from sprigcast.app.menu_look import line_icon

        mark = QLabel()  # (Petal) the plain line icon, as the other pop-ups
        mark.setPixmap(line_icon("chat", 18, theme.TEXT_BRIGHT).pixmap(18, 18))
        mark.setFixedSize(18, 18)
        mark.setStyleSheet("background: transparent;")
        self._head.layout().insertWidget(0, mark)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        helpers_on = helpers_on or {}
        notes = getattr(chat_bot, "PRESET_NOTES", {})
        self.groups: dict[str, list[dict[str, Any]]] = {}
        for name, reply, who, group, places, _action in chat_bot.PRESETS:
            try:
                answer = sample_fill(reply, (places or ("twitch",))[0], name)
            except Exception:  # noqa: BLE001
                answer = reply
            asker = "CozyFern" if who == "moderators" else "mossy_fern"
            self.groups.setdefault(group, []).append(
                {"word": name, "who": who, "owned": name in have, "switch": "", "tip": notes.get(name, ""),
                 "sample": [(asker, "twitch", "!" + name), ("sprout_helper", "twitch", answer)]})
        for word, group, who, switch, sample, tip in HELPER_WORDS:
            if word in have:  # a command of the streamer's with the same name wins (Fir)
                continue
            self.groups.setdefault(group, []).append(
                {"word": word, "who": who, "owned": bool(helpers_on.get(switch)), "switch": switch, "tip": tip,
                 "sample": sample})
        order = [g for g in GROUP_ORDER if g in self.groups] + sorted(g for g in self.groups if g not in GROUP_ORDER)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        side = QFrame()
        side.setObjectName("readySide")
        side.setStyleSheet(_style())
        side.setFixedWidth(200)
        left = QVBoxLayout(side)
        left.setContentsMargins(10, 12, 10, 12)
        left.setSpacing(2)
        self.group_buttons: dict[str, QPushButton] = {}
        for group in order:
            b = QPushButton()
            b.setObjectName("readyGroup")
            b.setStyleSheet(_style())
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            line = QHBoxLayout(b)
            line.setContentsMargins(10, 0, 10, 0)
            name = QLabel(tt(group))
            count = QLabel(str(len(self.groups[group])))
            for label in (name, count):
                label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: 700;"
                                    " background: transparent;")
            count.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; font-weight: 600; background: transparent;")
            line.addWidget(name)
            line.addStretch(1)
            line.addWidget(count)
            b.clicked.connect(lambda _=False, g=group: self.show_group(g))
            left.addWidget(b)
            self.group_buttons[group] = b
        left.addStretch(1)
        row.addWidget(side)

        mid = QFrame()
        mid.setObjectName("readyMid")
        mid.setStyleSheet(_style())
        mid_box = QVBoxLayout(mid)
        mid_box.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.scroll.viewport().setStyleSheet("background: transparent;")
        mid_box.addWidget(self.scroll)
        rows = max(-(-len(v) // ACROSS) for v in self.groups.values()) if self.groups else 1
        mid.setFixedHeight(min(rows, MOST_ROWS) * (CARD_H + 12) + 16)  # (Petal) one height for every group; more scroll
        row.addWidget(mid, 1)

        right = QFrame()
        right.setObjectName("readySide")
        right.setStyleSheet(_style())
        right.setFixedWidth(250)
        right_box = QVBoxLayout(right)
        right_box.setContentsMargins(14, 14, 14, 14)
        self.sample = QLabel()
        self.sample.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        self.sample.setStyleSheet("background: transparent;")
        right_box.addWidget(self.sample)
        right_box.addStretch(1)
        row.addWidget(right)
        self.body.addLayout(row)

        self.cards: dict[str, ReadyCard] = {}
        self.entries: dict[str, dict[str, Any]] = {}
        self.add_button = self.add_buttons("Add")
        self._picked_last = ""
        self.pages: dict[str, QWidget] = {}
        if order:
            self.show_group(order[0])
        self._count()

    def show_group(self, group: str) -> None:
        for name, b in self.group_buttons.items():
            b.setChecked(name == group)
        page = self.pages.get(group)
        if page is None:
            page = self.pages[group] = self._page(group)
        self.scroll.takeWidget()
        self.scroll.setWidget(page)
        shown = next((e for e in self.groups[group] if e["word"] == self._picked_last), self.groups[group][0])
        self._show_sample(shown)

    def _page(self, group: str) -> QWidget:
        page = QWidget()
        page.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(14, 14, 14, 14)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for column in range(ACROSS):
            grid.setColumnStretch(column, 1)
        for n, entry in enumerate(self.groups[group]):
            tag = "Mods" if entry["who"] == "moderators" and group != "Mod Tools" else ""
            card = ReadyCard(entry["word"], tag, entry["owned"], entry["tip"])
            card.toggled.connect(lambda on, e=entry: self._picked(e, on))
            grid.addWidget(card, n // ACROSS, n % ACROSS)
            self.cards[entry["word"]] = card
            self.entries[entry["word"]] = entry
        outer.addLayout(grid)
        outer.addStretch(1)
        return page

    def _picked(self, entry: dict[str, Any], on: bool) -> None:
        if on:
            self._picked_last = entry["word"]
            self._show_sample(entry)
        self._count()

    def _show_sample(self, entry: dict[str, Any]) -> None:
        from sprigcast.app.view_games import chat_picture

        self.sample.setPixmap(QPixmap.fromImage(chat_picture(entry["sample"])))
        self.sample.setFixedSize(QSize(222, 192))

    def chosen(self) -> list[str]:
        """The ready-made commands picked (they join the list)."""
        return [w for w, c in self.cards.items() if c.isChecked() and not self.entries[w]["switch"]]

    def chosen_switches(self) -> list[str]:
        """Fir's helper switches to turn on for the helper words picked."""
        picked = [self.entries[w]["switch"] for w, c in self.cards.items() if c.isChecked() and self.entries[w]["switch"]]
        return list(dict.fromkeys(picked))

    def _count(self) -> None:
        n = sum(1 for c in self.cards.values() if c.isChecked())
        self.add_button.setText(tr("Add {count}", count=n) if n else tt("Add"))
        self.add_button.setEnabled(bool(n))
