"""Moderation › Filters (Petal pc-08 mod-filters-*.png, mod-filter-settings-*.png; user "Build" 2026-12-28).

Twelve cards, four across: each filter's name and switch, its limit, what it does to a caught line, and Settings.
Settings opens the shared plugin pop-up (steps left, settings middle, a preview of two chat lines right, Cancel and
Save in the foot, Reset puts back this filter's own defaults). Under them Repeat Offenders, the warning-first ladder.

Auto Mod keeps everything (chat/automod.py, Fir); a filter's Settings only edit that filter's keys."""

from __future__ import annotations

import logging
from typing import Any, Callable

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app.modal import modal
from sprigcast.app.moderation_pages import AMBER, BAR_H, CARD_GAP, ModPage, automod, button, card_style, words, wrapped
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

# (Petal) the cards in their order: rule -> (name, line icon, the keys its Settings edit, its list key or "")
FILTERS: dict[str, tuple[str, str, tuple[str, ...], str]] = {
    "bot": ("Spam Bots", "pack:skull", ("bot_ban",), "bot_phrases"),
    "sales": ("Seller's Words", "pack:ticker", (), "bot_sales"),
    "word": ("Blocked Words", "pack:block", (), "words"),
    "site": ("Blocked Sites", "pack:globe", (), "sites"),
    "links": ("Links", "pack:link", ("max_links",), ""),
    "first_link": ("First Link", "pack:link", (), ""),
    "caps": ("Shouting", "pack:type", ("caps_percent", "caps_min_letters"), ""),
    "letters": ("Stretched Letters", "pack:type", ("max_repeat_letters",), ""),
    "long": ("Walls of Text", "pack:slides", ("max_length",), ""),
    "repeat": ("Same Line Again", "pack:replay", ("repeat_count", "repeat_window_s"), ""),
    "emotes": ("Emotes", "pack:smile", ("max_emotes",), ""),
    "symbols": ("Symbols", "pack:shapes", ("symbols_percent", "symbols_min"), ""),
}
ACTIONS = (("observe", "Hide on Stream"), ("warn", "Warn"), ("delete", "Delete"), ("timeout", "Timeout"),
           ("ban", "Ban"))
ACTION_WORDS = dict(ACTIONS)
LIST_WORDS = {"bot_phrases": ("{n} lines", "1 line"), "bot_sales": ("{n} phrases", "1 phrase"),
              "words": ("{n} words", "1 word"), "sites": ("{n} sites", "1 site")}
TRUST_KEYS = ("trust_subs", "trust_regulars", "regular_streams")
LABELS = {"max_links": "Links Over", "caps_percent": "Capitals Over", "caps_min_letters": "Only Lines Over",
          "max_repeat_letters": "One Letter Over", "max_length": "Letters Over", "repeat_count": "Same Line",
          "repeat_window_s": "Within", "max_emotes": "Emotes Over", "symbols_percent": "Symbols Over",
          "symbols_min": "Only Lines With", "bot_ban": "Ban at Once", "then": "", "warning": "Warning",
          "seconds": "For", "trust_subs": "Subscribers", "trust_regulars": "Regulars",
          "regular_streams": "Regular After", "bot_phrases": "Lines", "bot_sales": "Phrases", "words": "Words",
          "sites": "Sites"}
UNITS = {"caps_percent": "%", "caps_min_letters": "letters", "max_repeat_letters": "in a row",
         "max_length": "letters", "repeat_count": "times", "repeat_window_s": "s", "symbols_percent": "%",
         "symbols_min": "symbols", "seconds": "s", "regular_streams": "streams"}
# (Petal) each filter's preview: a line that passes, then one it catches (who, place, words)
SAMPLES = {
    "bot": ("viewz_now", "twitch", "Best viewers on bigviews.example"),
    "sales": ("growfast", "kick", "I can help you grow, add me on discord"),
    "word": ("angry_one", "youtube", "you are a [blocked word]"),
    "site": ("viewz_now", "twitch", "bigviews.example"),
    "links": ("linky", "twitch", "a.example b.example c.example"),
    "first_link": ("newhere", "kick", "first time! check my.example"),
    "caps": ("loudpebble", "kick", "WHY IS THIS SO HARD"),
    "letters": ("acornhat", "twitch", "nooooooooooooooooo"),
    "long": ("wordy", "youtube", "So here is the whole story of my day from the start, " * 3),
    "repeat": ("gravel_path", "twitch", "first! first! first!"),
    "emotes": ("emote_fan", "twitch", "😂😂😂😂😂😂😂😂😂😂😂😂😂"),
    "symbols": ("symbolic", "kick", "$$$ !!! ### @@@ %%% ^^^"),
}
DONE_SHOWN = {"observe": "Hidden||one message", "warn": "Warned", "delete": "Deleted||one message",
              "timeout": "Timeout", "ban": "Banned"}


def settings() -> dict[str, Any]:
    return dict(automod().get())


def keep(values: dict[str, Any]) -> None:
    """Auto Mod's settings with these changed (its level is worked out again from them)."""
    mod = automod()
    whole = {**mod.get(), **values}
    whole.pop("level", None)
    mod.apply(whole)


def rule_action(s: dict[str, Any], rule: str) -> tuple[str, int]:
    """(action, seconds) a caught line of this filter gets now (Fir's automod.rule_action: its own action, else the
    ladder's first step while the ladder is on, else the everyday action)."""
    try:
        found = automod().rule_action(rule)
        return str(found.get("action") or "delete"), int(found.get("seconds") or 0)
    except Exception:  # noqa: BLE001 - an older Auto Mod: the everyday action
        return str(s.get("action", "delete")), int(s.get("timeout_s") or 0)


def limit_words(s: dict[str, Any], rule: str) -> str:
    listed = FILTERS[rule][3]
    if listed:
        n = len(s.get(listed) or [])
        many, one = LIST_WORDS[listed]
        return tr(one) if n == 1 else tr(many, n=n)
    return {
        "links": lambda: tr("Over {n}", n=s.get("max_links", 2)),
        "first_link": lambda: tr("First line only"),
        "caps": lambda: tr("Over {n}% capitals", n=s.get("caps_percent", 70)),
        "letters": lambda: tr("Over {n} in a row", n=s.get("max_repeat_letters", 12)),
        "long": lambda: tr("Over {n} letters", n=s.get("max_length", 400)),
        "repeat": lambda: tr("{n} times in {s} s", n=s.get("repeat_count", 3), s=s.get("repeat_window_s", 60)),
        "emotes": lambda: tr("Over {n}", n=s.get("max_emotes", 12)),
        "symbols": lambda: tr("Over {n}%", n=s.get("symbols_percent", 50)),
    }[rule]()


def action_words(action: str, seconds: int = 0) -> str:
    text = tt(ACTION_WORDS.get(action, action.title()))
    if action == "timeout" and seconds:
        text += " " + (f"{seconds // 60} min" if seconds >= 60 else f"{seconds} s")
    return text


# The page --------------------------------------------------------------------------------------------------------


class FilterCard(QFrame):
    """One filter: name and switch, its limit, its action (gray while off; Ban and Timeout amber), Settings."""

    def __init__(self, rule: str, opened: Callable[[str], None], switched: Callable[[str, bool], None]):
        super().__init__()
        from sprigcast.app.live_stage import Switch

        self.rule = rule
        self.setObjectName("modCard")
        self.setStyleSheet(card_style())
        self.setMinimumHeight(110)  # (Petal) 122 on a short window, up to 150 on a tall one (110: 677 high, Dew)
        self.setMaximumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 12, 14, 12)
        box.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.name = words(tt(FILTERS[rule][0]), 15, 800, theme.TEXT_BRIGHT)
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(self.name, 1)
        self.switch = Switch()
        self.switch.setAccessibleName(tt(FILTERS[rule][0]))
        self.switch.toggled.connect(lambda on: switched(rule, bool(on)))
        top.addWidget(self.switch)
        box.addLayout(top)
        self.limit = wrapped("", 14, 600, theme.MUTED)
        box.addWidget(self.limit)
        box.addStretch(1)
        foot = QWidget()  # (a button straight in the card frame was held to the window sheet's 20 px)
        foot.setStyleSheet("background: transparent;")
        low = QHBoxLayout(foot)
        low.setContentsMargins(0, 0, 0, 0)
        low.setSpacing(8)
        self.action = wrapped("", 14, 800, theme.TEXT_BRIGHT)
        for label in (self.limit, self.action):  # four columns of one width, whatever their words
            policy = QSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            policy.setHeightForWidth(True)
            label.setSizePolicy(policy)
        low.addWidget(self.action, 1)
        self.settings_button = button("Settings", height=32)
        self.settings_button.clicked.connect(lambda: opened(rule))
        low.addWidget(self.settings_button)
        box.addWidget(foot)
        self.settings_button.setAccessibleName(tr("Settings"))

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._fit_name()
        self._fit_foot()

    def _fit_name(self) -> None:
        """Narrow cards keep their names whole ("Stretched Letters"): all of them in the size the longest one needs."""
        narrow = self.width() < 200
        self.layout().setContentsMargins(12 if narrow else 16, 12, 10 if narrow else 14, 12)
        room = self.width() - (22 if narrow else 30) - 8 - self.switch.sizeHint().width()
        font = QFont(self.name.font())
        for px in range(15, 10, -1):
            font.setPixelSize(px)
            metrics = QFontMetrics(font)
            if max(metrics.horizontalAdvance(tt(entry[0])) for entry in FILTERS.values()) <= room + 2:  # (columns differ by 1 px)
                break
        if self.name.font().pixelSize() != px:
            self.name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: {px}px; font-weight: 800;"
                                    " background: transparent;")

    def _fit_foot(self) -> None:
        """A narrow card (1024) keeps its action whole ("Hide on Stream", "Timeout 10 min"): Settings becomes its gear."""
        from sprigcast.app import icons

        wide = self.settings_button.fontMetrics().horizontalAdvance(tt("Settings")) + 30
        room = self.width() - 30 - 8 - wide
        need = self.action.fontMetrics().horizontalAdvance(self.action.text())
        small = need > room
        if small == (self.settings_button.text() == ""):
            return
        if small:
            self.settings_button.setText("")
            self.settings_button.setIcon(icons.icon("gear", theme.TEXT, 16))
            self.settings_button.setFixedWidth(32)
            self.settings_button.setToolTip(tr("Settings"))
        else:
            self.settings_button.setIcon(QIcon())
            self.settings_button.setText(tt("Settings"))
            self.settings_button.setMinimumWidth(0)
            self.settings_button.setMaximumWidth(16777215)
            self.settings_button.setToolTip("")

    def show_settings(self, s: dict[str, Any]) -> None:
        on = bool((s.get("rules") or {}).get(self.rule))
        self.switch.blockSignals(True)
        self.switch.setChecked(on)
        self.switch.blockSignals(False)
        self.limit.setText(limit_words(s, self.rule))
        action, seconds = rule_action(s, self.rule)
        self.action.setText(action_words(action, seconds))
        colour = theme.MUTED if not on else AMBER if action in ("ban", "timeout") else theme.TEXT_BRIGHT
        if on and action in ("ban", "timeout") and theme.mode_in_use == "light":
            colour = theme.WARN  # (amber words read on Light's pale card in its deeper amber)
        self.action.setStyleSheet(f"color: {colour}; font-size: 14px; font-weight: 800; background: transparent;")
        self._fit_foot()


class LadderCard(QFrame):
    """Repeat Offenders: its reset, Settings and switch in the bar; its steps across, the last one outlined red
    when it's a ban."""

    def __init__(self, opened: Callable[[], None], switched: Callable[[bool], None]):
        super().__init__()
        from sprigcast.app.live_stage import Switch

        self.setObjectName("modCard")
        self.setStyleSheet(card_style() + f"#ladderStep {{ background: {theme.PANE_TITLE};"
                           f" border: 1px solid {theme.PANE_LINE}; border-radius: 8px; }}"
                           f"#ladderBan {{ background: {theme.PANE_TITLE}; border: 1px solid {theme.BAD};"
                           " border-radius: 8px; }")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("modBar")
        bar.setFixedHeight(BAR_H + 6)
        line = QHBoxLayout(bar)
        line.setContentsMargins(16, 0, 14, 0)
        line.setSpacing(12)
        line.addWidget(words(tt("Repeat Offenders"), 15, 800, theme.TEXT_BRIGHT))
        self.reset = words("", 14, 600, theme.MUTED)
        line.addWidget(self.reset)
        line.addStretch(1)
        more = button("Settings", height=30)
        more.clicked.connect(opened)
        line.addWidget(more)
        self.switch = Switch()
        self.switch.setAccessibleName(tt("Repeat Offenders"))
        self.switch.toggled.connect(lambda on: switched(bool(on)))
        line.addWidget(self.switch)
        box.addWidget(bar)
        self.steps = QHBoxLayout()
        self.steps.setContentsMargins(16, 12, 16, 12)
        self.steps.setSpacing(8)
        box.addLayout(self.steps)

    def show_settings(self, s: dict[str, Any]) -> None:
        on = bool(s.get("ladder"))
        self.switch.blockSignals(True)
        self.switch.setChecked(on)
        self.switch.blockSignals(False)
        hours = int(s.get("ladder_reset_s", 86400) or 86400) // 3600
        self.reset.setText(tr("Resets After {n} h", n=hours) if hours else tr("Resets After {n} min",
                           n=int(s.get("ladder_reset_s", 600)) // 60))
        while self.steps.count():
            item = self.steps.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        steps = list(s.get("ladder_steps") or [])
        for i, step in enumerate(steps):
            if i:
                arrow = words("›", 18, 800, theme.MUTED)
                self.steps.addWidget(arrow)
            action = str(step.get("action", ""))
            cell = QFrame()
            cell.setObjectName("ladderBan" if action == "ban" else "ladderStep")
            cell.setMinimumHeight(38)
            inner = QHBoxLayout(cell)
            inner.setContentsMargins(10, 0, 10, 0)
            inner.setSpacing(8)
            inner.addStretch(1)
            inner.addWidget(words(_nth(i + 1), 14, 600, theme.MUTED))
            colour = theme.BAD if action == "ban" else theme.TEXT_BRIGHT
            inner.addWidget(wrapped(action_words(action, int(step.get("seconds") or 0)), 14, 800,
                                    colour if on else theme.MUTED))
            inner.addStretch(1)
            self.steps.addWidget(cell, 1)


def _nth(n: int) -> str:
    return tr({1: "1st", 2: "2nd", 3: "3rd"}.get(n, "{n}th"), n=n)


class FiltersPage(ModPage):
    """Moderation › Filters: your own chat's filters (no channel pick: Petal, filters are yours only)."""

    changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Filters", with_channel=False, parent=parent)
        from sprigcast.app.segmented import Segmented

        from sprigcast.app.moderation_pages import LEVELS

        self.level = Segmented([(k, tt(w)) for k, w in LEVELS] + [("custom", tt("Custom"))], "custom")
        self.level.buttons["custom"].setEnabled(False)
        self.level.picked.connect(self._level_picked)
        self.head.addWidget(self.level)
        tryout = button("Try a Line", "sky", 34)
        tryout.clicked.connect(self._try_a_line)
        self.head.addWidget(tryout)
        grid = QGridLayout()
        grid.setHorizontalSpacing(CARD_GAP)
        grid.setVerticalSpacing(CARD_GAP)
        self.cards: dict[str, FilterCard] = {}
        for i, rule in enumerate(FILTERS):
            card = FilterCard(rule, self.open_settings, self._switched)
            grid.addWidget(card, i // 4, i % 4)
            self.cards[rule] = card
        # (Dew, build 12: at the window's smallest the rows of cards touched) the gap stays, and the page scrolls
        inside = QWidget()
        inside.setObjectName("filtersInside")
        inside.setStyleSheet("#filtersInside { background: transparent; }")
        cards = QVBoxLayout(inside)
        cards.setContentsMargins(14, 14, 14, 14)
        cards.setSpacing(CARD_GAP)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }" + theme.SCROLL_BARS)
        scroll.setWidget(inside)
        scroll.viewport().setStyleSheet("background: transparent;")
        self.well.setContentsMargins(0, 0, 0, 0)
        self.well.addWidget(scroll)
        cards.addLayout(grid, 1)
        self.ladder = LadderCard(self.open_ladder, lambda on: self._apply(ladder=on))
        cards.addWidget(self.ladder)

    def refresh(self) -> None:
        s = settings()
        level = str(s.get("level") or "custom")
        self.level.buttons["custom"].setVisible(level == "custom")
        self.level.set_value(level)
        for card in self.cards.values():
            card.show_settings(s)
        self.ladder.show_settings(s)

    def _apply(self, **values) -> None:
        keep(values)
        self.refresh()
        self.changed.emit()

    def _switched(self, rule: str, on: bool) -> None:
        rules = dict(settings().get("rules") or {})
        rules[rule] = on
        self._apply(rules=rules)

    def _level_picked(self, level: str) -> None:
        if level != "custom":
            mod = automod()
            mod.apply({**mod.get(), "level": level})
            self.refresh()
            self.changed.emit()

    def open_settings(self, rule: str) -> None:
        from sprigcast.app.mod_filter_settings import open_filter

        if open_filter(self, rule):
            self.refresh()
            self.changed.emit()

    def open_ladder(self) -> None:
        from sprigcast.app.mod_filter_settings import open_ladder

        if open_ladder(self):
            self.refresh()
            self.changed.emit()

    def _try_a_line(self) -> None:
        modal(TryLine(self))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()


class TryLine(QWidget):
    """(Petal) Try a Line: a small box; type a chat line and it says which filters it would catch, nothing sent."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._parent = parent

    def exec(self) -> None:
        from sprigcast.app.card import CardDialog

        dialog = CardDialog(tt("Try a Line"), self._parent, width=460)
        box = dialog.body
        field = QLineEdit()
        field.setPlaceholderText(tt("Type a chat line"))
        field.setMinimumHeight(36)
        said = words(tr("Nothing sent anywhere: this only checks the line."), 14, 600, theme.MUTED)
        said.setWordWrap(True)

        def check(text: str) -> None:
            if not text.strip():
                said.setText(tr("Nothing sent anywhere: this only checks the line."))
                return
            broken = automod().rules_for(text)
            if not broken:
                said.setText(tr("Passes every filter that's on."))
                return
            names = ", ".join(tt(FILTERS[r][0]) for r in broken if r in FILTERS)
            action, seconds = rule_action(settings(), broken[0])
            said.setText(tr("Caught by {names}: {action}", names=names, action=action_words(action, seconds)))

        field.textChanged.connect(check)
        box.addWidget(field)
        box.addWidget(said)
        done = button("Done", height=32)
        done.clicked.connect(dialog.accept)
        box.addWidget(done, 0, Qt.AlignmentFlag.AlignRight)
        modal(dialog)


# The preview: two chat lines ----------------------------------------------------------------------------------


def two_lines(rule: str, values: dict[str, Any]) -> QImage:
    """(Petal) a line that passes, then the filter's own example and what it gets (Deleted struck through)."""
    from sprigcast.app import platform_logos

    scale = 2
    w, h = 220, 150
    image = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(scale)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 10, 10)
    p.fillPath(path, QColor(theme.CHROME))
    p.setPen(QColor(theme.PANE_LINE))
    p.drawPath(path)
    font = QFont()
    font.setPixelSize(11)

    def line(top: float, who: str, place: str, text: str, done: str = "", fill: str = "") -> None:
        if fill:
            box = QPainterPath()
            box.addRoundedRect(QRectF(6, top - 6, w - 12, 72), 8, 8)
            p.fillPath(box, QColor(fill))
        if platform_logos.has_logo(place):
            p.drawPixmap(QRectF(14, top, 12, 12).toRect(), platform_logos.tile(place, 12))
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        p.drawText(QRectF(32, top - 2, w - 44, 16), Qt.AlignmentFlag.AlignVCenter, who)
        font.setWeight(QFont.Weight.Medium)
        font.setStrikeOut(done in (DONE_SHOWN["delete"], DONE_SHOWN["observe"]))
        p.setFont(font)
        p.setPen(QColor(theme.MUTED if font.strikeOut() else theme.TEXT))
        shown = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, w - 28)
        p.drawText(QRectF(14, top + 16, w - 28, 16), Qt.AlignmentFlag.AlignVCenter, shown)
        font.setStrikeOut(False)
        if done:
            font.setWeight(QFont.Weight.Bold)
            p.setFont(font)
            amber = theme.WARN if theme.mode_in_use == "light" else AMBER
            colour = theme.BAD if done == "Banned" else amber if done in ("Warned", "Timeout") else theme.TEXT_BRIGHT
            p.setPen(QColor(colour))
            p.drawText(QRectF(14, top + 34, w - 28, 16), Qt.AlignmentFlag.AlignVCenter, tt(done))

    line(14, "CozyFern", "twitch", "gg everyone")
    who, place, text = SAMPLES.get(rule, SAMPLES["caps"])
    action = str(values.get("then") or "default")
    if action == "default":
        action = rule_action(settings(), rule)[0]
    if rule == "bot":
        action = "ban" if values.get("bot_ban") else "delete"
    on = bool(values.get("on", True))
    line(62, who, place, text, DONE_SHOWN.get(action, DONE_SHOWN["delete"]) if on else "", theme.PANE_FILL)
    p.end()
    return image
