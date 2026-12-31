"""Viewers › Points & Games › Run Now (Petal pc-08 view-run-*.png, VIEWERS-SPEC.md; user "looks good" 2026-12-28).

One card each for Poll, Bet, Giveaway and Viewer Queue, two across, then Counters under them. A card with nothing
running shows its icon and a green New; running, it shows the live numbers and its own buttons. New opens a small
pop-up (Cancel, green Start).

What runs them: Root's polls (sprigcast/chat/polls.py: one poll on Twitch's and YouTube's own, Kick and TikTok vote by
number), Fir's ticket giveaway and bets (sprigcast/chat_draws.py, paid in Chat Bot points), viewer queue
(chat_queue.py) and counters (chat_counters.py). Not built yet, so not shown: a giveaway's prize and time, how long
bets stay open, betting Twitch Channel Points, and Run Again for bets and giveaways."""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable

from PySide6.QtCore import QRectF, QSettings, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from sprigcast.app import theme
from sprigcast.app.moderation_pages import CARD_GAP, Card, _thread_run, button, logo, place_chip, words, mini_x
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

PLACES = (("twitch", "Twitch"), ("youtube", "YouTube"), ("kick", "Kick"), ("tiktok", "TikTok"))
CARD_H = 194  # (Petal) the four cards' least height (they share what the page has beyond it)
LAST_POLL = "chat_window/run/last_poll"  # the last poll started here, for Run Again
QUEUE_SHOWN = 3  # rows before the queue scrolls inside its card
ORDINALS = ("Now", "Next")


def points_name() -> str:
    from sprigcast import chat_bot

    try:
        return str(chat_bot.load()["points"]["name"]) or tr("Points")
    except Exception:  # noqa: BLE001
        return tr("Points")


def wallet():
    from sprigcast import chat_bot

    return chat_bot._draws_wallet(chat_bot.load())


def left_words(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return tr("{t} Left", t=f"{seconds // 60}:{seconds % 60:02d}")


def ordinal(n: int) -> str:
    if n < len(ORDINALS):
        return tr(ORDINALS[n])
    n += 1
    end = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{end}"


def paint_pill(chip: QLabel, colour: str | None = None) -> None:
    """(Petal) the card's state at its bar's right: tinted, in its own colour (green while running)."""
    c = QColor(colour or theme.ACCENT)
    chip.setStyleSheet(f"#runPill {{ color: {c.name()}; background: rgba({c.red()}, {c.green()}, {c.blue()}, 30);"
                       f" border: 1px solid rgba({c.red()}, {c.green()}, {c.blue()}, 80); border-radius: 13px;"
                       " padding: 0px 10px; font-size: 13px; font-weight: 800; }")


class FillBar(QWidget):
    """A choice's row: its share as a lighter fill behind its name, the count and share at the right."""

    def __init__(self, name: str, right: str, share: float, lit: bool = False):
        super().__init__()
        self.name, self.right, self.share, self.lit = name, right, max(0.0, min(1.0, share)), lit
        self.setMinimumHeight(24)  # (Petal) 24 high with 4 between on a short window, up to 44 on a tall one
        self.setMaximumHeight(44)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumWidth(120)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QColor(theme.PANE_LINE))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 8, 8)
        if self.share > 0:  # (both looks) the share a little deeper than the card; the winner green
            fill = QColor(theme.ACCENT if self.lit else theme.TEXT)
            fill.setAlpha(80 if self.lit else 30)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.setClipRect(QRectF(r.x(), r.y(), r.width() * self.share, r.height()))
            p.drawRoundedRect(r, 8, 8)
            p.setClipping(False)
        font = p.font()
        font.setPixelSize(14)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_BRIGHT))
        text = r.adjusted(14, 0, -14, 0)
        right_w = p.fontMetrics().horizontalAdvance(self.right) + 12
        name = p.fontMetrics().elidedText(self.name, Qt.TextElideMode.ElideRight, int(text.width() - right_w))
        p.drawText(text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name)
        p.drawText(text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self.right)
        p.end()


def clear(box) -> None:
    while box.count():
        item = box.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            clear(item.layout())


def foot_line(*parts) -> QWidget:
    """The card's foot: a hairline over one row (words at the left, buttons at the right; None = the gap)."""
    foot = QFrame()
    foot.setObjectName("runFoot")
    foot.setStyleSheet(f"#runFoot {{ background: transparent; border: none; border-top: 1px solid {theme.PANE_LINE}; }}")
    foot.setFixedHeight(40)
    row = QHBoxLayout(foot)
    row.setContentsMargins(16, 0, 16, 0)
    row.setSpacing(8)
    for part in parts:
        if part is None:
            row.addStretch(1)
        else:
            row.addWidget(part)
    return foot


def mark_label(icon: str, colour: str, size: int) -> QLabel:
    from sprigcast.app import icons

    mark = QLabel()
    mark.setPixmap(icons.pixmap(icon, colour, size))
    mark.setStyleSheet("background: transparent;")
    return mark


class RunCard(Card):
    """A Run Now card: icon + title, a state pill at the right of its bar, its insides, its foot."""

    def __init__(self, title: str, icon: str):
        super().__init__(title)
        self.icon = icon
        self.bar.insertWidget(0, mark_label(icon, theme.TEXT, 18))
        self.bar.addStretch(1)
        self.state = QLabel()
        self.state.setObjectName("runPill")
        self.state.setFixedHeight(26)
        self.state.hide()
        self.bar.addWidget(self.state)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.setMinimumHeight(CARD_H)
        self.holder = QWidget()
        self.holder.setObjectName("runInside")
        self.holder.setStyleSheet("#runInside { background: transparent; }")
        self.body.addWidget(self.holder, 1)
        self.foot = QVBoxLayout()
        self.foot.setContentsMargins(0, 0, 0, 0)
        self.body.addLayout(self.foot)
        self.inside: QVBoxLayout | None = None

    def show_state(self, text: str, colour: str | None = None) -> None:
        self.state.setVisible(bool(text))
        self.state.setText(text)
        paint_pill(self.state, colour)

    def fresh(self, margins=(16, 8, 16, 8)) -> None:
        """Empties the card for new insides (a new layout each time, so nothing old is left in it)."""
        old = self.holder
        self.holder = QWidget()
        self.holder.setObjectName("runInside")
        self.holder.setStyleSheet("#runInside { background: transparent; }")
        self.body.replaceWidget(old, self.holder)
        old.hide()
        old.deleteLater()
        self.inside = QVBoxLayout(self.holder)
        self.inside.setContentsMargins(*margins)
        self.inside.setSpacing(4)
        clear(self.foot)

    def idle(self, line: str) -> None:
        """(Petal) nothing running: the icon large and quiet, one line under it."""
        self.show_state("")
        self.inside.addStretch(1)
        mark = mark_label(self.icon, theme.MUTED, 36)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.inside.addWidget(mark)
        said = words(line, 14, 600, theme.MUTED)
        said.setAlignment(Qt.AlignmentFlag.AlignCenter)
        said.setWordWrap(True)
        self.inside.addWidget(said)
        self.inside.addStretch(1)

    def heading(self, text: str, *right: QWidget) -> None:
        top = QHBoxLayout()
        top.setSpacing(6)
        title = words(text, 16, 800, theme.TEXT_BRIGHT)
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(title, 1)
        for widget in right:
            top.addWidget(widget)
        self.inside.addLayout(top)


# The small New pop-up -------------------------------------------------------------------------------------------


class StartPopup:
    """(Petal "Run Now › New …") the shared pop-up shell: a tinted head bar with the line icon, panels on the dark
    well, and a foot bar with slate Cancel and the green Start."""

    def __init__(self, parent: QWidget, title: str, start: str, width: int = 580, icon: str = ""):
        from sprigcast.app.card import CardDialog

        self.dialog = CardDialog(tt(title), parent, width=width)
        self.dialog.flat_shell(None)
        head = self.dialog._head
        head.setStyleSheet(f"#popHead {{ background: {theme.PANE_TITLE}; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE};"
                           " border-top-left-radius: 17px; border-top-right-radius: 17px; }")
        if icon:
            head.layout().insertWidget(0, mark_label(icon, theme.TEXT, 20))
        self.dialog.heading.setStyleSheet(self.dialog.heading.styleSheet() + "font-size: 17px;")
        well = self.dialog.body.parentWidget()
        if well is not None:
            well.setObjectName("runWell")
            well.setStyleSheet(f"#runWell {{ background: {theme.BG}; }}")
        self.box = self.dialog.body
        self.box.setSpacing(12)
        self.start_words = start

    def panel(self, title: str) -> Card:
        card = Card(title)
        card.body.setContentsMargins(14, 8, 14, 10)
        card.body.setSpacing(8)
        self.box.addWidget(card)
        return card

    def run(self, check: Callable[[], str]) -> bool:
        """Shows it; True once Start is pressed and check() found nothing wrong (it says why on the pop-up)."""
        said = words("", 13, 700, theme.BAD)
        said.setWordWrap(True)
        said.hide()
        self.box.addWidget(said)
        go = self.dialog.add_buttons(self.start_words)
        go.clicked.disconnect()

        def pressed() -> None:
            wrong = check()
            if wrong:
                said.setText(wrong)
                said.show()
                return
            self.dialog.accept()

        go.clicked.connect(pressed)
        from sprigcast.app.modal import modal

        modal(self.dialog)
        return self.dialog.result() == self.dialog.DialogCode.Accepted


def line_box(text: str = "", hint: str = "", most: int = 60) -> QLineEdit:
    field = QLineEdit(text)
    field.setPlaceholderText(hint)
    field.setMaxLength(most)
    field.setMinimumHeight(34)
    from sprigcast.app.settings_dialog import FIELD_STYLE

    field.setStyleSheet(FIELD_STYLE)  # (Petal) the same field as the number boxes, both looks
    return field


def number_box(value: int, low: int, high: int, step: int = 1) -> QSpinBox:
    from sprigcast.app.settings_dialog import CENTRED

    spin = QSpinBox()
    spin.setRange(low, high)
    spin.setSingleStep(step)
    spin.setValue(int(value))
    spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
    spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
    spin.setStyleSheet(CENTRED)
    spin.setFixedSize(QSize(80, 32))
    return spin


def unit(text: str) -> QLabel:
    return words(text, 13, 600, theme.MUTED)


def ask_once(parent: QWidget, title: str, said: str, yes: str) -> bool:
    from sprigcast.app.message import confirm

    return bool(confirm(parent, title, said, yes, tr("Not Yet"), danger=False))


def tell(parent: QWidget, text: str) -> None:
    from sprigcast.app.message import information

    information(parent, tr("That Didn't Work"), text)


# The page ---------------------------------------------------------------------------------------------------------


class RunNowPage(QWidget):
    """Run Now: Poll, Bet, Giveaway, Viewer Queue, then Counters. Reads what's running every second while shown."""

    _changed = Signal()
    _said = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()  # (a short window) the page scrolls rather than squeeze a card
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setObjectName("runPage")
        inner.setStyleSheet("#runPage { background: transparent; }")
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        box = QVBoxLayout(inner)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(CARD_GAP)
        grid = QGridLayout()
        grid.setHorizontalSpacing(CARD_GAP)
        grid.setVerticalSpacing(CARD_GAP)
        self.poll = RunCard("Poll", "pack:bars")
        self.bet = RunCard("Bet", "pack:target")
        self.giveaway = RunCard("Giveaway", "pack:nametag")
        self.queue = RunCard("Viewer Queue", "pack:people")
        for n, card in enumerate((self.poll, self.bet, self.giveaway, self.queue)):
            grid.addWidget(card, n // 2, n % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        box.addLayout(grid, 1)
        box.addWidget(self._counters_card())
        self._shown: dict[str, Any] = {}
        self._winner = ""
        self._changed.connect(self.refresh)
        self._said.connect(lambda text: tell(self, text))
        self._tick = QTimer(self)
        self._tick.setInterval(1000)
        self._tick.timeout.connect(self.refresh)
        self.refresh()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        from sprigcast.chat.polls import POLLS

        POLLS.listen(self._poll_heard)
        self._shown.clear()
        self.refresh()
        self._tick.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        from sprigcast.chat.polls import POLLS

        POLLS.unlisten(self._poll_heard)
        self._tick.stop()

    def _poll_heard(self, _kind: str) -> None:  # (any thread)
        self._changed.emit()

    def refresh(self) -> None:
        """Rebuilds a card only when what it shows changed (so a press never lands on a new button)."""
        from sprigcast import chat_counters, chat_draws, chat_queue
        from sprigcast.chat.polls import POLLS

        poll = POLLS.status()["poll"]
        if poll and poll["open"]:
            poll = {**poll, "left": int(max(0, poll["ends"] - time.time()))}
        draws = chat_draws.one().get()
        now = {"poll": poll, "bet": draws["bet"], "giveaway": (draws["giveaway"], self._winner),
               "queue": chat_queue.one().get(), "counters": chat_counters.one().all()}
        for key, fill in (("poll", self._fill_poll), ("bet", self._fill_bet), ("giveaway", self._fill_giveaway),
                          ("queue", self._fill_queue), ("counters", self._fill_counters)):
            if key not in self._shown or self._shown[key] != now[key]:
                self._shown[key] = now[key]
                fill(now[key])

    def _again(self) -> None:
        self._shown.clear()
        self.refresh()

    # Poll ---------------------------------------------------------------------------------------------------

    def _fill_poll(self, poll: dict | None) -> None:
        card = self.poll
        card.fresh((16, 14 if self.window().height() >= 900 else 4, 16, 4))  # (Petal 1920) room over the question
        if not poll:
            last = self._last_poll()
            card.idle(tr("Last: {title}", title=last["title"]) if last else tr("Nothing running"))
            parts = [None]
            if last:
                again = button("Run Again", height=34)
                again.clicked.connect(lambda: self._new_poll(last))
                parts.insert(0, again)
            new = button("New Poll", "good", height=34)
            new.clicked.connect(lambda: self._new_poll(None))
            card.foot.addWidget(foot_line(*parts, new))
            return
        marks = []
        for place in poll["places"]:
            mark = logo(place, 20)
            why = poll["failed"].get(place)
            if why:  # (Petal) a place that couldn't run it: dimmed, the reason as its tooltip
                from PySide6.QtWidgets import QGraphicsOpacityEffect

                dim = QGraphicsOpacityEffect(mark)
                dim.setOpacity(0.35)
                mark.setGraphicsEffect(dim)
                mark.setToolTip(why)
            marks.append(mark)
        card.heading(poll["title"], *marks)
        totals = poll["totals"]
        whole = sum(totals) or 1
        grid = QGridLayout()
        grid.setSpacing(4)
        two = len(poll["choices"]) > 3  # (Petal) four or five choices go two across
        for n, (choice, count) in enumerate(zip(poll["choices"], totals, strict=False)):
            share = count / whole
            bar = FillBar(choice, f"{count} · {round(share * 100)}%", share,
                          lit=not poll["open"] and n in poll["winners"])
            grid.addWidget(bar, n // 2 if two else n, n % 2 if two else 0)
        card.inside.addLayout(grid, 4)  # (Petal 1920) the bars grow first, to 44; what's left goes under them
        card.inside.addStretch(1)
        if poll["open"]:
            card.show_state(left_words(poll["left"]))
            end = button("End Poll", "bad", height=34)
            end.clicked.connect(self._end_poll)
            card.foot.addWidget(foot_line(None, end))
        else:
            card.show_state(tr("Ended"), theme.MUTED)
            again = button("Run Again", height=34)
            again.clicked.connect(lambda: self._new_poll(self._last_poll()))
            new = button("New Poll", "good", height=34)
            new.clicked.connect(lambda: self._new_poll(None))
            card.foot.addWidget(foot_line(again, None, new))

    def _last_poll(self) -> dict | None:
        try:
            last = json.loads(str(QSettings().value(LAST_POLL, "") or "null"))
        except ValueError:
            return None
        return last if isinstance(last, dict) and last.get("title") else None

    def _new_poll(self, start: dict | None) -> None:
        from sprigcast.app.mod_filter_settings import WordCards
        from sprigcast.chat import polls

        start = start or {}
        pop = StartPopup(self, "New Poll", "Start Poll", icon="pack:bars")
        ask = pop.panel("Question")
        question = line_box(start.get("title", ""), tr("What do we play next?"), polls.TITLE_MOST)
        ask.body.addWidget(question)
        picks = pop.panel("Choices")
        choices = WordCards("\n".join(start.get("choices", [])), "")
        picks.body.addWidget(choices)
        run = pop.panel("Run It")
        lasts = number_box(max(1, int(start.get("seconds", 120)) // 60), 1, polls.SECONDS_MOST // 60)
        run.row("Lasts", lasts, unit(tr("min")))
        from sprigcast.app import shown_places

        shown = [(p, n) for p, n in PLACES if p not in shown_places.chat_hidden()]  # (a poll runs now: nothing to keep)
        places = {p for p, _n in shown if p in (start.get("places") or [p])} or {p for p, _n in shown}
        chips = [place_chip(place, name, place in places,
                            lambda on, p=place: places.add(p) if on else places.discard(p)) for place, name in shown]
        run.row("Places", *chips, last=True)

        def picked() -> list[str]:
            return [c.strip() for c in choices.text().splitlines() if c.strip()]

        def wrong() -> str:
            if not question.text().strip():
                return tr("Give the poll a question.")
            if not 2 <= len(picked()) <= polls.CHOICES_MOST:
                return tr("A poll needs 2 to {n} choices.", n=polls.CHOICES_MOST)
            if not places:
                return tr("Pick at least one place.")
            return ""

        if not pop.run(wrong):
            return
        from sprigcast import chat_bot
        from sprigcast.chat import moderation

        want = {"title": question.text().strip(), "choices": picked(), "seconds": lasts.value() * 60,
                "places": [p for p, _n in PLACES if p in places]}
        QSettings().setValue(LAST_POLL, json.dumps(want))
        rooms = chat_bot.youtube_rooms() if "youtube" in places else []

        def job():
            videos = moderation.youtube_one_per_chat(rooms) if rooms else []
            return polls.POLLS.start(want["title"], want["choices"], want["seconds"], want["places"], 0, videos)

        _thread_run(job, self._worked)

    def _end_poll(self) -> None:
        from sprigcast.chat.polls import POLLS

        _thread_run(POLLS.end, self._worked)

    def _worked(self, _result, error) -> None:  # (a worker)
        if error is not None:
            self._said.emit(str(error))
        self._changed.emit()

    # Bet ----------------------------------------------------------------------------------------------------

    def _fill_bet(self, bet: dict | None) -> None:
        card = self.bet
        card.fresh((16, 18, 16, 8) if self.window().height() >= 900 else (16, 8, 16, 8))
        if not bet:
            card.idle(tr("Nothing running"))
            new = button("New Bet", "good", height=34)
            new.clicked.connect(self._new_bet)
            card.foot.addWidget(foot_line(None, new))
            return
        card.heading(bet["title"], unit(points_name()))
        pool = sum(c["points"] for c in bet["choices"])
        for n, choice in enumerate(bet["choices"]):
            line = QHBoxLayout()
            line.setSpacing(8)
            share = choice["points"] / pool if pool else 0
            line.addWidget(FillBar(choice["name"], tr("{points} · {n} viewers", points=f"{choice['points']:,}",
                                                       n=choice["people"]), share), 1)
            if bet["locked"]:
                won = button("Won", "good", height=28)
                won.clicked.connect(lambda _=False, i=n, name=choice["name"]: self._bet_won(i, name))
                line.addWidget(won)
            card.inside.addLayout(line, 2)
        card.inside.addStretch(1)
        card.show_state(tr("Locked") if bet["locked"] else tr("Open"), theme.WARN if bet["locked"] else None)
        said = unit(tr("The winning side shares {n}", n=f"{pool:,}"))
        cancel = button("Cancel Bet", height=34)
        cancel.clicked.connect(self._bet_cancel)
        parts = [said, None, cancel]
        if not bet["locked"]:
            lock = button("Lock", "sky", height=34)
            lock.clicked.connect(self._bet_lock)
            parts.append(lock)
        card.foot.addWidget(foot_line(*parts))

    def _new_bet(self) -> None:
        from sprigcast import chat_draws
        from sprigcast.app.mod_filter_settings import WordCards

        pop = StartPopup(self, "New Bet", "Start Bet", icon="pack:target")
        ask = pop.panel("Question")
        question = line_box("", tr("Do I beat the boss?"), 80)
        ask.body.addWidget(question)
        outs = pop.panel("Outcomes")
        outcomes = WordCards(tr("Yes") + "\n" + tr("No"), "", across=3)
        outs.body.addWidget(outcomes)

        def picked() -> list[str]:
            return [c.strip() for c in outcomes.text().splitlines() if c.strip()]

        def wrong() -> str:
            if not question.text().strip():
                return tr("Give the bet a question.")
            if not 2 <= len(picked()) <= chat_draws.MOST_CHOICES:
                return tr("A bet needs 2 to {n} outcomes.", n=chat_draws.MOST_CHOICES)
            return ""

        if not pop.run(wrong):
            return
        if not chat_draws.one().bet_open(question.text().strip(), picked()):
            tell(self, tr("A bet is already running."))
        self._again()

    def _bet_lock(self) -> None:
        from sprigcast import chat_draws

        chat_draws.one().bet_lock()
        self._again()

    def _bet_won(self, n: int, name: str) -> None:
        from sprigcast import chat_draws

        if not ask_once(self, tr("{name} Won?", name=name),
                        tr("The whole pool goes to those who bet on {name}.", name=name), tr("Won")):
            return
        chat_draws.one().bet_settle(n + 1, wallet())
        self._again()

    def _bet_cancel(self) -> None:
        from sprigcast import chat_draws

        chat_draws.one().bet_cancel(wallet())  # (Petal) Cancel asks nothing: every point goes back
        self._again()

    # Giveaway -----------------------------------------------------------------------------------------------

    def _fill_giveaway(self, state: tuple) -> None:
        giveaway, winner = state
        card = self.giveaway
        card.fresh()
        if not giveaway:
            card.idle(tr("Nothing running"))
            new = button("New Giveaway", "good", height=34)
            new.clicked.connect(self._new_giveaway)
            card.foot.addWidget(foot_line(None, new))
            return
        card.show_state(tr("Open") if giveaway["open"] else tr("Closed"), None if giveaway["open"] else theme.MUTED)
        stats = QHBoxLayout()
        stats.setSpacing(0)
        for n, (value, name) in enumerate(((giveaway["people"], tr("Viewers")), (giveaway["tickets"], tr("Tickets")),
                                           (giveaway["cost"], tr("{unit} Each", unit=points_name())))):
            if n:
                line = QFrame()
                line.setObjectName("statLine")
                line.setFixedWidth(1)
                line.setStyleSheet(f"#statLine {{ background: {theme.PANE_LINE}; border: none; }}")
                stats.addWidget(line)
            cell = QVBoxLayout()
            cell.setSpacing(0)
            big = words(f"{value:,}", 30, 900, theme.TEXT_BRIGHT)
            big.setAlignment(Qt.AlignmentFlag.AlignCenter)
            small = unit(name)
            small.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.addWidget(big)
            cell.addWidget(small)
            stats.addLayout(cell, 1)
        card.inside.addStretch(1)
        card.inside.addLayout(stats)
        card.inside.addStretch(1)
        if winner:
            card.inside.addWidget(words(tr("Winner: {name}", name=winner), 15, 800, theme.ACCENT))
        elif giveaway["open"]:
            card.inside.addWidget(unit(tr("Viewers type !ticket")))
        if winner:
            end = button("End", height=34)
            end.clicked.connect(self._giveaway_end)
        else:
            end = button("Cancel", height=34)
            end.clicked.connect(self._giveaway_cancel)
        draw = button("Draw Winner", "good", height=34)
        draw.clicked.connect(self._draw)
        draw.setEnabled(giveaway["tickets"] > 0)
        card.foot.addWidget(foot_line(None, end, draw))

    def _new_giveaway(self) -> None:
        from sprigcast import chat_draws

        settings = chat_draws.one().get()["settings"]
        pop = StartPopup(self, "New Giveaway", "Start Giveaway", width=520, icon="pack:nametag")
        tickets = pop.panel("Tickets")
        price = number_box(settings["ticket_cost"], 0, 1_000_000, 5)
        most = number_box(settings["ticket_most"], 1, chat_draws.MOST_TICKETS)
        tickets.row("Price", price, unit(points_name()))
        tickets.row("Most per Viewer", most, unit(tr("tickets")), last=True)
        if not pop.run(lambda: ""):
            return
        chat_draws.one().giveaway_open(price.value(), most.value())
        self._winner = ""
        self._again()

    def _draw(self) -> None:
        from sprigcast import chat_draws

        if not ask_once(self, tr("Draw a Winner?"),
                        tr("One ticket is picked. Their tickets leave, so a second draw picks someone else."),
                        tr("Draw Winner")):
            return
        chat_draws.one().giveaway_close()
        won = chat_draws.one().draw()
        self._winner = str(won["name"]) if won else ""
        self._again()

    def _giveaway_end(self) -> None:
        from sprigcast import chat_draws

        chat_draws.one().giveaway_end()
        self._winner = ""
        self._again()

    def _giveaway_cancel(self) -> None:
        from sprigcast import chat_draws

        chat_draws.one().giveaway_end(wallet())  # (Petal) Cancel asks nothing: points go back
        self._winner = ""
        self._again()

    # Viewer Queue -------------------------------------------------------------------------------------------

    def _fill_queue(self, queue: dict) -> None:
        from sprigcast import chat_queue

        card = self.queue
        if not queue["enabled"]:
            card.fresh()
            card.idle(tr("Nothing running"))
            settings = button("Settings", height=34)
            settings.clicked.connect(self._queue_settings)
            start = button("Open Queue", "good", height=34)
            start.clicked.connect(lambda: (chat_queue.one().apply(enabled=True, open=True), self._again()))
            card.foot.addWidget(foot_line(settings, None, start))
            return
        card.fresh((16, 2, 16, 2))
        people = queue["people"]
        state = tr("Open · {n}", n=len(people)) if queue["open"] else tr("Closed · {n}", n=len(people))
        card.show_state(state, None if queue["open"] else theme.MUTED)
        holder = QWidget()
        holder.setObjectName("queueRows")
        holder.setStyleSheet("#queueRows { background: transparent; }")
        rows = QVBoxLayout(holder)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        for n, person in enumerate(people):
            line = QFrame()
            line.setObjectName("queueRow")
            edge = theme.PANE_LINE if n < len(people) - 1 else "transparent"
            line.setStyleSheet(f"#queueRow {{ background: transparent; border: none; border-bottom: 1px solid {edge}; }}")
            line.setFixedHeight(40)
            lay = QHBoxLayout(line)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(10)
            lay.addWidget(logo(person["place"], 24))
            name = words(person["name"] or person["key"], 15, 800, theme.TEXT_BRIGHT)
            name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lay.addWidget(name, 1)
            lay.addWidget(words(ordinal(n), 14, 700, theme.ACCENT if n == 0 else theme.MUTED))
            out = mini_x()
            out.setCursor(Qt.CursorShape.PointingHandCursor)
            out.setToolTip(tr("Take Them Out"))
            out.setAccessibleName(tr("Take {name} out", name=person["name"]))
            out.setFixedSize(QSize(24, 24))
            out.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.MUTED};"
                              " font-size: 16px; min-height: 22px; max-height: 22px; padding: 0px; margin: 0px; }")
            out.clicked.connect(lambda _=False, k=person["key"]: (chat_queue.one().leave(k), self._again()))
            lay.addWidget(out)
            rows.addWidget(line)
        if not people:
            rows.addStretch(1)
            empty = unit(tr("Nobody yet"))
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            rows.addWidget(empty)
        rows.addStretch(1)
        if len(people) > QUEUE_SHOWN:  # (Petal) more than fit scroll inside the card
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setStyleSheet("QScrollArea { background: transparent; }")
            scroll.viewport().setStyleSheet("background: transparent;")
            scroll.setWidget(holder)
            card.inside.addWidget(scroll, 1)
        else:
            card.inside.addWidget(holder, 1)
        door = button("Close" if queue["open"] else "Open", height=34)
        door.clicked.connect(lambda: (chat_queue.one().apply(open=not queue["open"]), self._again()))
        door.setToolTip(tr("Stop new viewers joining") if queue["open"] else tr("Let viewers join again"))
        nxt = button("Next Viewer", "good", height=34)
        nxt.setEnabled(bool(people))
        nxt.clicked.connect(lambda: (chat_queue.one().next(1), self._again()))
        parts = [unit(tr("Viewers type !joinq")), None, door, nxt]
        if not queue["open"] and not people:  # closed and empty: it can go away until it's opened again
            off = button("End Queue", height=34)
            off.clicked.connect(lambda: (chat_queue.one().apply(enabled=False), self._again()))
            parts = [unit(tr("Viewers type !joinq")), None, off, door]
        card.foot.addWidget(foot_line(*parts))

    def _queue_settings(self) -> None:
        from sprigcast import chat_queue
        from sprigcast.app.mod_filter_settings import keys_popup

        q = chat_queue.one().get()
        got = keys_popup(self, "Viewer Queue", "pack:people", {"most": q["most"], "cost": q["cost"]},
                         (("Quick Start", ("most", "cost")),), {"most": "Most in the Queue", "cost": "Price to Join"},
                         units={"cost": points_name()},
                         typed={"most": (1, chat_queue.MOST, 1), "cost": (0, 1_000_000, 10)}, on=q["enabled"])
        if got is None:
            return
        values, on = got
        chat_queue.one().apply(enabled=on, most=int(values["most"]), cost=int(values["cost"]))
        self._again()

    # Counters -----------------------------------------------------------------------------------------------

    def _counters_card(self) -> Card:
        card = Card("Counters")
        add = QPushButton("+ " + tt("Add"))
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.ACCENT};"
                          " font-size: 14px; font-weight: 800; min-height: 26px; max-height: 26px; }")
        add.clicked.connect(self._add_counter)
        card.bar.addStretch(1)
        card.bar.addWidget(add)
        card.body.setContentsMargins(14, 8, 14, 8)
        self.counter_grid = QGridLayout()
        self.counter_grid.setHorizontalSpacing(12)
        self.counter_grid.setVerticalSpacing(10)
        for column in range(3):
            self.counter_grid.setColumnStretch(column, 1)
        card.body.addLayout(self.counter_grid)
        return card

    def _fill_counters(self, rows: list[dict]) -> None:
        from sprigcast import chat_counters

        clear(self.counter_grid)
        if not rows:
            self.counter_grid.addWidget(unit(tr("Count deaths, wins or anything. Viewers see it with !count.")), 0, 0,
                                        1, 3)
            return
        for n, row in enumerate(rows):
            tile = QFrame()
            tile.setObjectName("counterTile")
            tile.setStyleSheet(f"#counterTile {{ background: {theme.RAISED}; border: 1px solid {theme.PANE_LINE};"
                               " border-radius: 10px; }")
            tile.setFixedHeight(42)
            tile.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            tile.customContextMenuRequested.connect(lambda _p, name=row["name"], t=tile: self._counter_menu(t, name))
            lay = QHBoxLayout(tile)
            lay.setContentsMargins(14, 0, 10, 0)
            lay.setSpacing(8)
            name = words(row["name"].replace("_", " ").replace("-", " ").title(), 14, 800, theme.TEXT_BRIGHT)
            name.setToolTip(tr("Viewers see it with !count {name}", name=row["name"]))
            name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            lay.addWidget(name, 1)
            less = button("−", height=28)
            less.setFixedWidth(40)
            less.setAccessibleName(tr("One less {name}", name=row["name"]))
            less.clicked.connect(lambda _=False, k=row["name"]: (chat_counters.one().change(k, by=-1), self.refresh()))
            value = words(str(row["value"]), 18, 900, theme.TEXT_BRIGHT)
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setMinimumWidth(36)
            more = button("+", height=28)
            more.setFixedWidth(40)
            more.setAccessibleName(tr("One more {name}", name=row["name"]))
            more.clicked.connect(lambda _=False, k=row["name"]: (chat_counters.one().change(k, by=1), self.refresh()))
            lay.addWidget(less)
            lay.addWidget(value)
            lay.addWidget(more)
            self.counter_grid.addWidget(tile, n // 3, n % 3)

    def _counter_menu(self, tile: QWidget, name: str) -> None:
        from PySide6.QtGui import QCursor

        from sprigcast import chat_counters

        from sprigcast.app.menu_look import V1Menu, danger

        menu = V1Menu("", tile)  # (Petal, build 16 row 22) the shared menu: line icons, a red Remove
        menu.addAction(tt("Back to 0"), lambda: (chat_counters.one().change(name, to=0), self.refresh()))
        danger(menu.addAction(tt("Remove"), lambda: (chat_counters.one().remove(name), self.refresh())))
        menu.exec(QCursor.pos())

    def _add_counter(self) -> None:
        from sprigcast import chat_counters

        pop = StartPopup(self, "New Counter", "Add", width=440, icon="pack:counter")
        panel = pop.panel("Name")
        name = line_box("", tr("deaths"), 25)
        panel.body.addWidget(name)

        def wrong() -> str:
            try:
                chat_counters.one().add(name.text().strip())
            except ValueError as exc:
                return str(exc)
            return ""

        pop.run(wrong)
        self.refresh()
