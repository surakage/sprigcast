"""A plugin's settings as one page of numbered steps (user 2026-12-22, Petal's PLUGIN-PAGES.md): What It Shows, Pick A
Look, then More, instead of tabs and sub-tabs.

A store plugin that lists `steps` on its source class gets this page:

    steps = (("Put It On Screen", ()), ("What It Shows", ("lead", "before_text")), ("Pick a Look", ("last_color",)))

Rules (agreed with Bramble): a key sits in one step only; the look keys (colours, font, size, corners) go to the
Pick a Look step even when not listed; any setting in no step still shows, under More at the bottom, so nothing is
lost; a step with nothing in it is left out and the rest are numbered again. Plugins without `steps` keep the
tabbed pop-up exactly as it was.

Made from SprigCast's own pieces (settings_parts' raised rows with a 1 px edge, the section cards, the Looks card
and the look tiles), so a plugin page looks like the new Settings. Every control is the pop-up's own field
(SettingsDialog._field), so values, Save and the Preview work as before. Light: one page, built once when the
pop-up opens, no timers of its own; More's rows are made with the rest but stay hidden until it's opened.
"""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QLocale, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import alerts_page, event_list, settings_parts, step_cards, theme
from sprigcast.app.card import section
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

LOOK_KEYS = ("text_color", "card_color", "accent_color", "font", "text_scale", "corners")
COLOR_LOOK = ("text_color", "card_color", "accent_color")
MORE_ALWAYS = ("custom_look",)  # Style Rules: for those who want them, folded away


def _advanced_fold(dialog, inner, rows: list) -> None:
    """(Petal, build 16 row 35) Pick a Look's Font File and Style Rules under one Advanced line, folded: Style Rules,
    a box for typed codes, took a third of the step in most plugins. Open from the start when either is in use."""
    from PySide6.QtWidgets import QFrame

    from sprigcast.app import icons

    head = QFrame()
    head.setObjectName("setRow")
    line = QHBoxLayout(head)
    line.setContentsMargins(2, 0, 0, 0)
    head.setFixedHeight(40)
    name = QLabel(tt("Advanced"))
    name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
    line.addWidget(name, 1)
    fold = QPushButton()
    fold.setObjectName("advancedFold")
    fold.setFixedSize(30, 30)
    fold.setIconSize(QSize(16, 16))
    fold.setAutoDefault(False)
    fold.setCursor(Qt.CursorShape.PointingHandCursor)
    fold.setAccessibleName(tt("Advanced"))
    fold.setStyleSheet("QPushButton { background: transparent; border: none; min-height: 0; padding: 0; }")
    line.addWidget(fold)
    inner.addWidget(head)
    # (Petal) the folded rows sit in one holder, and the holder is what's hidden: SettingsDialog._show_rows sets
    # every row's own visibility as the pop-up is built and on each change, which showed Style Rules again
    holder = QWidget()
    holder.setObjectName("advancedRows")
    holder.setStyleSheet("#advancedRows { background: transparent; }")
    box = QVBoxLayout(holder)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(inner.spacing() if inner.spacing() >= 0 else 0)
    for row in rows:
        box.addWidget(row)
    inner.addWidget(holder)
    edit = dialog.fields.get("custom_look") if hasattr(dialog, "fields") else None
    font = getattr(getattr(getattr(dialog, "extras", None), "font_file", None), "path", "")
    in_use = bool((edit.toPlainText().strip() if edit is not None and hasattr(edit, "toPlainText") else "") or font)

    def show(on: bool) -> None:
        holder.setVisible(on)
        fold.setIcon(icons.icon("chevron-up" if on else "chevron-down", theme.TEXT_BRIGHT, 16))
        fold.setToolTip(tt("Hide") if on else tt("Show"))
        fold.setProperty("open", on)

    fold.clicked.connect(lambda: show(not fold.property("open")))
    head.mousePressEvent = lambda _e: show(not fold.property("open"))
    show(in_use)
    dialog.advanced_fold = fold
    dialog.advanced_rows = holder
    log.debug("plugin steps: Advanced %s, %d rows in its holder (%s)", "open" if not holder.isHidden() else "shut",
              len(rows), ", ".join(r.objectName() or type(r).__name__ for r in rows))
LOOK_TITLE = "Pick a Look"
MORE_TITLE = "More"
NARROW_LEFT = 270  # the Preview's column on a screen under 1600 wide (TAB_LEFT, 340, on bigger ones)


QUICK_START = "Quick Start"


def wanted(cls: type) -> bool:
    """Every store plugin's pop-up is one frame of steps (user 12-27 "even if its one page make sure it all stay the
    same"): one with no steps of its own gets a single Quick Start. Alerts' one list keeps its own layout."""
    if getattr(cls, "steps", None):
        return True
    from sprigcast.app import alert_list

    return not alert_list.wanted(cls)


def own_steps(cls: type):
    """The plugin's steps, or one Quick Start holding everything for a plugin that names none."""
    return getattr(cls, "steps", None) or ((QUICK_START, None),)


def plan(cls: type, keys: list[str]) -> list[tuple[str, list[str]]]:
    """The steps as (title, keys), only keys the pop-up has, each once, the look keys in Pick a Look, the rest in More
    (the last step). Steps left empty are dropped."""
    have = list(keys)
    placed: set[str] = set()
    out: list[tuple[str, list[str]]] = []
    for title, members in own_steps(cls):
        mine = []
        if members is None:  # Quick Start: every key that isn't a look or More's
            members = [k for k in have if k not in LOOK_KEYS]
        for k in members:
            if k in have and k not in placed and k not in MORE_ALWAYS:
                mine.append(k)
                placed.add(k)
        out.append((str(title), mine))
    looks = [k for k in have if k in LOOK_KEYS and k not in placed]
    placed.update(looks)
    look_step = next((i for i, (t, _m) in enumerate(out) if t == LOOK_TITLE), None)
    # (Petal check 421, Hickory/Violet) Style Rules at the foot of Pick a Look, so More goes when nothing else is left
    looks += [k for k in MORE_ALWAYS if k in have and k not in placed]
    placed.update(looks)
    if look_step is None:
        out.append((LOOK_TITLE, looks))
    else:
        out[look_step][1].extend(looks)
    rest = [k for k in have if k not in placed]
    out.append((MORE_TITLE, rest))
    tiles = bool(getattr(cls, "looks", None) or getattr(cls, "tile_key", None))  # Pick a Look's ready-made looks
    drawn = getattr(cls, "own_pages", None) or ()  # steps the plugin's own page draws (alerts_page): no keys here
    steps = [(t, m) for t, m in out if m or (t == LOOK_TITLE and tiles) or t in drawn]
    if not steps:
        _say_empty(cls)
    return steps


_EMPTY_SAID: set[str] = set()


def _say_empty(cls: type) -> None:
    """Once per kind: a pop-up with no step to show is "Steps" over nothing (Lichen and Dew, builds 15 and 16: Random
    Clip Player's frame, whose settings are the player's, opened that way from Add, the gear and a double-click)."""
    kind = str(getattr(cls, "kind", "") or getattr(cls, "__name__", "?"))
    if kind not in _EMPTY_SAID:
        _EMPTY_SAID.add(kind)
        log.warning("settings: %s's pop-up has no step to show (nothing in it can be set)", kind)


def grid_later(cls: type, keys: list[str], skip: set[str]) -> dict[str, list[str]]:
    """{lead: its keys} of every thing in a grid but its first: their rows are made when one is picked, or a box of
    theirs is asked for (Dew, build 12: Acorn Toss made 69 things' rows on each opening, a second, to show four).
    skip: keys that must be made with the pop-up. A thing another setting's rules read is made with it too."""
    groups = dict(getattr(cls, "row_groups", None) or {})
    if not groups:
        return {}
    have = set(keys)
    follows = getattr(cls, "follows", None)
    reads: dict[str, set[str]] = {}  # key -> the settings its rules read
    for key, rule in (getattr(cls, "shows_when", None) or {}).items():
        reads.setdefault(key, set()).update(settings_parts.rule_reads(rule))
    for key, (source, _) in (follows.items() if isinstance(follows, dict) else ()):
        reads.setdefault(key, set()).add(source)
    for rules in (getattr(cls, "greys_when", None) or {}, getattr(cls, "notes", None) or {}):
        for key, (sources, _) in rules.items():
            reads.setdefault(key, set()).update(sources)
    out: dict[str, list[str]] = {}
    for _title, members in plan(cls, keys):
        leads = [k for k in members if k in groups]
        if len(leads) < GRID_LEAST:
            continue
        for lead in leads[1:]:
            own = [lead, *(k for k in groups[lead] if k in have)]
            if skip.isdisjoint(own) and not any(reads[k] & set(own) for k in reads if k not in own):
                out[lead] = own
    return out


def _number(n: int) -> QLabel:
    chip = QLabel(str(n))
    chip.setFixedSize(26, 26)
    chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
    chip.setStyleSheet(f"background: {theme.ACCENT}; color: {theme.ACCENT_TEXT}; border-radius: 13px;"
                       " font-weight: 800; font-size: 14px;")
    return chip


def _step_card(n: int | None, title: str):
    frame, box = section("")
    head = QHBoxLayout()
    head.setContentsMargins(0, 0, 0, 0)
    head.setSpacing(10)
    if n is not None:
        frame.number_chip = _number(n)
        head.addWidget(frame.number_chip)
    words = QLabel(tt(title))
    words.setObjectName("sectionTitle")  # (0.8 flat) the bar's title
    words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                        " background: transparent;")
    head.addWidget(words, 1)
    frame.title_words, frame.title_head = words, head
    box.addLayout(head)
    return frame, box, head


BOARD_MOST = 10  # viewers a leaderboard shows
STAR = "\u2605"  # the leader's gold star (Petal pc-08 plugins9)


class _NameCell(QLabel):
    """A viewer's name on the board: ends in "…" when the row hasn't room, the whole name in its tooltip (Violet:
    a 25-letter leader was cut hard at the star at 1033 px)."""

    def __init__(self, text: str):
        super().__init__(text)
        self._full = text
        self.setToolTip(text)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    def minimumSizeHint(self):  # noqa: N802 (it may shrink to a few letters and "…")
        hint = super().minimumSizeHint()
        hint.setWidth(40)
        return hint

    def sizeHint(self):  # noqa: N802 (its words' width, so a short name doesn't stretch)
        hint = super().sizeHint()
        hint.setWidth(self.fontMetrics().horizontalAdvance(self._full) + 2)
        return hint

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().setText(self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, event.size().width()))


def _board_label(text: str, colour: str, weight: int = 600, name: bool = False) -> QLabel:
    label = _NameCell(text) if name else QLabel(text)
    label.setStyleSheet(f"color: {colour}; font-weight: {weight}; background: transparent;")
    return label


def _board_bar(words: str) -> QLabel:
    """A panel's tinted title bar with its hairlines (Petal pc-08 plugins9: December, Reset, Past Winners)."""
    bar = QLabel(words)
    bar.setObjectName("boardBar")
    bar.setStyleSheet(f"#boardBar {{ background: {theme.PANE_TITLE}; color: {theme.TEXT_BRIGHT}; font-weight: 800;"
                      f" padding: 9px 4px; border: none; border-top: 1px solid {theme.PANE_LINE};"
                      f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
    return bar


def _board_table(head: list[str] | None, rows: list[list[str]], star: bool) -> QWidget:
    """A flat table: the head row in muted words, then a row per viewer with a hairline over it; the leader's name
    is followed by a gold star. The first column is muted (place or month), the second the name, the rest sit right."""
    from PySide6.QtWidgets import QFrame, QGridLayout

    table = QWidget()
    table.setStyleSheet("background: transparent;")
    grid = QGridLayout(table)
    grid.setContentsMargins(4, 4, 4, 0)
    grid.setHorizontalSpacing(18)
    grid.setVerticalSpacing(0)
    r = 0
    if head:
        for col, words in enumerate(head):
            cell = _board_label(tt(words), theme.LABEL, 600)
            cell.setContentsMargins(0, 4, 0, 8)
            grid.addWidget(cell, r, col, Qt.AlignmentFlag.AlignRight if col > 1 else Qt.AlignmentFlag.AlignLeft)
        r += 1
    for n, row in enumerate(rows, 1):
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
        grid.addWidget(line, r, 0, 1, len(row))
        r += 1
        for col, words in enumerate(row):
            colour = theme.LABEL if col == 0 else theme.TEXT_BRIGHT
            weight = 800 if col == 1 else 600
            if col == 1 and star and n == 1:
                cell = QWidget()
                cell.setStyleSheet("background: transparent;")
                inner = QHBoxLayout(cell)
                inner.setContentsMargins(0, 9, 0, 9)
                inner.setSpacing(6)
                inner.addWidget(_board_label(words, colour, weight, name=True))
                inner.addWidget(_board_label(STAR, theme.WARN, 800))
                inner.addStretch(1)
            else:
                cell = _board_label(words, colour, weight, name=col == 1)
                cell.setContentsMargins(0, 9, 0, 9)
            grid.addWidget(cell, r, col, Qt.AlignmentFlag.AlignRight if col > 1 else Qt.AlignmentFlag.AlignLeft)
        r += 1
    grid.setColumnStretch(1, 1)
    return table


def _board_top(dialog, board, above: list | None = None) -> QWidget:
    """(user 2026-12-27 "these should have a leaderboard within the plugin option to track the leader and also the
    option to reset each month or not") the month's panel: its bar says the month, or All Time while Reset Each
    Month is off, over the table. The Reset panel comes under it (build: Reset Each Month, then _board_bottom).
    Read once, as the pop-up opens."""
    from sprigcast import community

    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    lay = QVBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    monthly = bool((getattr(dialog, "_opened_with", None) or {}).get("monthly_reset", True))
    month = community.month_name(community.month_of(time.time())).split(" ")[0]
    # (Petal, Mallow) the board card's own bar says it
    holder.month = tt(month + "||month") if monthly else tr("All Time")
    try:
        rows = list(board.rows() or [])[:BOARD_MOST]
    except Exception:  # noqa: BLE001 - a board that can't be read shows as empty, never stops the pop-up
        rows = []
    if rows:
        lay.addWidget(_board_table(["#", getattr(board, "first", "Viewer"), *board.columns],
                                   [[str(n), *map(str, row)] for n, row in enumerate(rows, 1)], star=True))
    else:
        empty = _board_label(tt("Nobody Yet"), theme.LABEL)
        empty.setContentsMargins(4, 12, 0, 12)
        lay.addWidget(empty)
    for row in above or ():  # (Mallow, Petal) a plugin's `board_above` rows sit in the board's card, over Reset
        lay.addWidget(row)
    dialog.board_rows = rows
    return holder


def _ask_twice(button: QPushButton, words: str, then) -> None:
    """A button that asks first: the first click turns it into "Click Again to Confirm", a second click within 4 s
    does it."""
    armed = {"on": False}

    def press() -> None:
        if not armed["on"]:
            armed["on"] = True
            button.setText(tt("Click Again to Confirm"))
            QTimer.singleShot(4000, button, lambda: (armed.update(on=False), button.setText(tt(words))))
            return
        armed["on"] = False
        button.setText(tt(words))
        then()
    button.clicked.connect(press)


def _board_bottom(dialog, board, made: dict) -> QWidget:
    """In the Reset panel, under Reset Each Month: Start This Month Over with a red Reset Now (asks first). The month's
    winners before go on `past`, for a card of their own (_winners_card)."""
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    lay = QVBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    if board.reset_now is not None:
        from PySide6.QtWidgets import QFrame

        from sprigcast.app.settings_dialog import NAME_CSS

        row = QFrame()  # (Petal) a row like the card's others: the bold name, the hairline above it
        row.setObjectName("setRow")
        row.setStyleSheet("QFrame#setRow { border: none; background: transparent; }")
        row.setMinimumHeight(EVEN_ROW_H)  # (Petal) as tall as the card's other rows, its name on their left edge
        line = QHBoxLayout(row)
        line.setContentsMargins(2, 7, 2, 7)
        words = QVBoxLayout()
        words.setSpacing(3)
        name = QLabel(tt("Start This Month Over"))
        name.setStyleSheet(NAME_CSS)
        words.addWidget(name)
        # (Dew, build 18) a garden made for testing cleared the real month, and nothing said what goes
        what = QLabel(tr("Clears everyone's counts for this month, in every garden."))
        what.setObjectName("resetNote")
        what.setWordWrap(True)
        what.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        words.addWidget(what)
        line.addLayout(words, 1)
        button = QPushButton(tt("Reset Now"))
        button.setAutoDefault(False)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setObjectName("boardReset")
        # (Petal, build 16 row 41) the same red as Clear Data beside it, not a second red
        button.setStyleSheet(theme.CLEAR_LINE.replace("QPushButton", "QPushButton#boardReset"))
        _ask_twice(button, "Reset Now", board.reset_now)
        line.addWidget(button)
        lay.addWidget(row)
    try:
        past = list(board.winners() or []) if board.winners is not None else []
    except Exception:  # noqa: BLE001
        past = []
    holder.past = past  # (Petal) Past Winners is a rounded card of its own under Reset (_winners_card)
    return holder


def _winners_card(dialog, column, frame: QWidget, past: list, made: dict) -> None:
    """(Petal, Daisy's check) Past Winners as its own rounded card under Reset, shown only while Reset Each Month is
    on."""
    inner = _next_panel(dialog, column, frame, tt("Past Winners"))
    inner.addWidget(_board_table(None, [[tt(str(m).split(" ")[0] + "||month"), str(who), str(v)]
                                        for m, who, v in past[:12]], star=False))
    held = dialog.__dict__["step_panels"][frame][-1]
    held.setVisible(bool((getattr(dialog, "_opened_with", None) or {}).get("monthly_reset", True)))
    signal = getattr(made.get("monthly_reset"), "toggled", None)
    if signal is not None:
        signal.connect(held.setVisible)


def _set_keys(dialog, frame: QWidget) -> bool:
    """A step is set once a box in it is set away from the plugin's own default (Petal's ✓): changed now or
    saved so before. A step left on its defaults has no ✓, so the ✓ says what you made your own."""
    keys = getattr(frame, "step_keys", ())
    defaults = getattr(dialog, "defaults", None) or {}
    opened = getattr(dialog, "_opened_with", None) or {}
    shown = getattr(dialog, "_shown_values", None)
    if shown is None:
        return False  # still being made
    now = dialog.values()

    def default_shown(k):  # the default as its box shows it ("" voice shows as Default Voice)
        return shown.get(k) if opened.get(k, defaults.get(k)) == defaults.get(k) else defaults.get(k)
    return any(k in defaults and k in now and now[k] != default_shown(k) for k in keys)


def _go_to_step(dialog, index: int, frame: QWidget) -> None:
    """A click on a step: its tab when the steps are tabs, else the right side scrolls to it (More opens)."""
    step_cards.close(dialog)
    listed = getattr(frame, "event_list", None)
    if listed is not None and listed.shown is not None:  # (Petal plugins10) a step's line goes back to its list
        listed.back()
    if getattr(getattr(frame, "alert_step", None), "opened", None) is not None:
        frame.alert_step.back()
    stack = getattr(dialog, "step_stack", None)
    page = frame.parentWidget()
    if stack is not None and page is not None and stack.indexOf(page) >= 0:
        stack.setCurrentIndex(stack.indexOf(page))
        if getattr(dialog, "step_pill", None) is not None:
            dialog.step_pill.set_value(stack.indexOf(page))
        _mark_step(dialog, index)
        _rest_on_step(dialog, index, page)
        if getattr(dialog._cls, "tab_samples", None):
            dialog._focus_preview()  # (Aster 2026-12-31) only the pill's own click did: the Steps list never did
        return
    toggle = getattr(dialog, "more_toggle", None)
    if frame is dialog.step_cards.get(MORE_TITLE) and toggle is not None and not toggle.isChecked():
        toggle.setChecked(True)
    scroll = getattr(dialog, "mid_scroll", None) or getattr(dialog, "_scroll", None)
    if scroll is not None and scroll.widget() is not None and scroll.widget().isAncestorOf(frame):
        scroll.verticalScrollBar().setValue(frame.mapTo(scroll.widget(), frame.rect().topLeft()).y() - 8)
    _mark_step(dialog, index)


def _rest_on_step(dialog, index: int, page: QWidget) -> None:
    """(Petal 12-31) hiding a page hands the keyboard to the next box, whose words were then selected: a key pressed
    by mistake wiped them. The step itself keeps it; Tab goes on into the page."""
    held = dialog.focusWidget()
    lines = getattr(dialog, "step_lines", [])
    if held is not None and page.isAncestorOf(held) and 0 <= index < len(lines):
        log.info("settings %r: step %d kept the keyboard, not its %s", dialog.windowTitle(), index + 1,
                 type(held).__name__)
        lines[index][0].setFocus(Qt.FocusReason.OtherFocusReason)


def sync_steps(dialog, shown: dict) -> None:
    """(Petal 12-31) `steps_when_filled = ("Voice",)`: a step whose settings are all hidden leaves the list, and the
    ones after it count on without a gap. The step you're on stays."""
    asked = tuple(getattr(dialog._cls, "steps_when_filled", None) or ())
    lines = getattr(dialog, "step_lines", None)
    if not asked or not lines:
        return
    titles = {frame: title for title, frame in dialog.step_cards.items()}
    n = 0
    for line, _tick, frame in lines:
        empty = titles.get(frame) in asked and not any(shown.get(k, True) for k in frame.step_keys)
        line.setVisible(not empty or line.isChecked())
        if not line.isHidden():
            n += 1
            line.number.setText(str(n))


def _mark_step(dialog, index: int) -> None:
    lines = getattr(dialog, "step_lines", [])
    for i, (line, tick, frame) in enumerate(lines):
        line.setChecked(i == index)
        tick.setVisible(not getattr(dialog, "_flat", False) and _set_keys(dialog, frame))
    count = getattr(dialog, "steps_count", None)
    if count is not None:
        numbered = [f for _l, _t, f in lines if f is not dialog.step_cards.get(MORE_TITLE)]
        on = lines[index][2] if 0 <= index < len(lines) else None
        count.setText(tt("{at} of {count}", at=numbered.index(on) + 1, count=len(numbered)) if on in numbered else "")


class _StepLine(QPushButton):
    """A step's line: as tall as its words need (a long name wraps onto two lines on a narrow column)."""

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return self.layout().sizeHint() if self.layout() is not None else super().sizeHint()

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()


def _tick_pixmap(colour: str, size: int, ratio: float = 1.0):
    """A ✓ drawn as two strokes (the font's ✓ came from a fallback font, cut on some systems)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

    pixmap = QPixmap(round(size * max(1.0, ratio)), round(size * max(1.0, ratio)))
    pixmap.setDevicePixelRatio(max(1.0, ratio))
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(colour), 2.2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    path = QPainterPath(QPointF(size * 0.18, size * 0.52))
    path.lineTo(QPointF(size * 0.42, size * 0.76))
    path.lineTo(QPointF(size * 0.84, size * 0.26))
    p.drawPath(path)
    p.end()
    return pixmap


def _steps_card(dialog, numbered: list[tuple[str, QWidget]], tabs: bool) -> QWidget:
    """(Petal 12-23, the user's 12-06 rule "the Preview and a list of tabs on the left") under the Preview, every
    step: its number, its name and a ✓ once it's set; the one you're on in the grey pick; a click goes there."""
    from PySide6.QtWidgets import QButtonGroup

    from sprigcast.app.card import section_title

    frame, box = section("", spacing=6)
    head = QHBoxLayout()  # (user 12-27 "One Bar") "Steps" with where you are ("2 of 5") at the bar's right
    head.setContentsMargins(0, 0, 0, 0)
    head.addWidget(section_title(tt("Steps")))
    head.addStretch(1)
    dialog.steps_count = QLabel("")
    dialog.steps_count.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;"
                                     " padding-right: 20px;")
    head.addWidget(dialog.steps_count)
    box.addLayout(head)
    group = QButtonGroup(frame)
    group.setExclusive(True)
    dialog.step_lines = []
    n = 0
    for i, (title, step) in enumerate(numbered):
        line = _StepLine()
        line.setCheckable(True)
        line.setAutoDefault(False)
        line.setCursor(Qt.CursorShape.PointingHandCursor)
        line.setObjectName("stepLine")
        line.setStyleSheet(
            f"QPushButton#stepLine {{ background: transparent; border: 1px solid transparent; border-radius: 12px;"
            f" padding: 0px; min-height: 34px; text-align: left; }}"
            f"QPushButton#stepLine:hover {{ background: {theme.RAISED}; }}"
            f"QPushButton#stepLine:checked {{ background: {theme.SELECT_BG}; border-color: {theme.SECTION_EDGE}; }}")
        row = QHBoxLayout(line)
        row.setContentsMargins(8, 4, 10, 4)
        row.setSpacing(10)
        n += 1  # (Petal spec) More is a numbered step like the rest
        line.number = _number(n)
        row.addWidget(line.number)
        words = QLabel(tt(title))
        line.setAccessibleName(tr("Step {n}: {name}", n=n, name=tt(title)))  # (Petal, build 16) read as nothing
        words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        # (Thyme's plugin check 2026-12-25) a long step name ("Where Emotes Come From") wraps on a small screen's
        # narrow column instead of losing its last letters; the line grows to hold it
        words.setWordWrap(True)
        line.setMinimumHeight(34)
        row.addWidget(words, 1)
        tick = QLabel()
        # (user 12-26: a ✓ showed half cut beside Pick a Look) drawn, not the font's ✓, so it's whole and crisp on
        # every system; it marks a step changed from the plugin's own defaults
        tick.setPixmap(_tick_pixmap(theme.ACCENT, 14, line.devicePixelRatioF()))
        tick.setFixedSize(16, 16)
        tick.setStyleSheet("background: transparent;")
        tick.setToolTip(tr("Changed From the Plugin's Defaults"))
        tick.setAccessibleName(tr("Changed From the Plugin's Defaults"))
        row.addWidget(tick)
        for part in (words, tick):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        line.clicked.connect(lambda _=False, at=i, f=step: _go_to_step(dialog, at, f))
        group.addButton(line)
        box.addWidget(line)
        dialog.step_lines.append((line, tick, step))
    _follow_steps(dialog, tabs)
    _mark_step(dialog, 0)
    return frame


def _follow_steps(dialog, tabs: bool) -> None:
    """The step you're on stays lit as the right side scrolls, and a box changed puts its step's ✓ on."""
    from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit, QSpinBox

    def ticks(*_):
        for line, tick, frame in getattr(dialog, "step_lines", []):
            tick.setVisible(not getattr(dialog, "_flat", False) and _set_keys(dialog, frame))
    for widget in getattr(dialog, "fields", {}).values():
        signal = (widget.currentIndexChanged if isinstance(widget, QComboBox) else
                  widget.valueChanged if isinstance(widget, (QSpinBox, QDoubleSpinBox)) else
                  widget.toggled if isinstance(widget, QCheckBox) else
                  widget.textChanged if isinstance(widget, (QLineEdit, QPlainTextEdit)) else
                  getattr(widget, "changed", None))
        if signal is not None:
            try:
                signal.connect(ticks)
            except (RuntimeError, TypeError):
                pass
    scroll = getattr(dialog, "_scroll", None)
    if tabs or scroll is None or scroll.widget() is None:
        return

    def on(value: int) -> None:
        lines = getattr(dialog, "step_lines", [])
        at = 0
        for i, (_line, _tick, frame) in enumerate(lines):
            if frame.isVisible() and frame.mapTo(scroll.widget(), frame.rect().topLeft()).y() <= value + 60:
                at = i
        if lines and not lines[at][0].isChecked():
            lines[at][0].setChecked(True)
    scroll.verticalScrollBar().valueChanged.connect(on)


class _ShownStack(QWidget):
    """The tabbed steps, one page shown, as big as that page. (A QStackedWidget is as tall as its tallest page,
    even through height-for-width, so a short tab left an empty patch under its card.) The pages not shown are
    hidden, so Qt neither lays them out nor paints them."""

    currentChanged = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self._pages: list[QWidget] = []
        self._at = -1
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

    def addWidget(self, page: QWidget) -> None:  # noqa: N802 (QStackedWidget's names)
        self._pages.append(page)
        self.layout().addWidget(page)
        page.setVisible(len(self._pages) == 1)
        if self._at < 0:
            self._at = 0

    def count(self) -> int:
        return len(self._pages)

    def widget(self, index: int) -> QWidget | None:
        return self._pages[index] if 0 <= index < len(self._pages) else None

    def indexOf(self, page: QWidget) -> int:  # noqa: N802
        return self._pages.index(page) if page in self._pages else -1

    def currentIndex(self) -> int:  # noqa: N802
        return self._at

    def currentWidget(self) -> QWidget | None:  # noqa: N802
        return self.widget(self._at)

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        if index == self._at or not 0 <= index < len(self._pages):
            return
        self._pages[self._at].setVisible(False)
        self._pages[index].setVisible(True)
        self._at = index
        self.currentChanged.emit(index)


def _fit_height(dialog) -> None:
    """As tall as its taller column, at most the screen, its top kept where it is (only once it's on screen)."""
    if not dialog.isVisible():
        return
    from sprigcast.app.card import keep_on_screen

    top_left = dialog.pos()
    if dialog.layout() is not None:
        dialog.layout().activate()
    dialog.adjustSize()
    dialog.move(top_left)
    keep_on_screen(dialog)
    # (Lichen, 0.7 build 5, Ubuntu) the window manager centred the pop-up again after each new height, so its top
    # jumped 100 px between steps and the Steps list moved under the pointer: the top is put back once it has
    from PySide6.QtCore import QTimer

    kept = dialog.pos()

    def put_back() -> None:
        import shiboken6

        if shiboken6.isValid(dialog) and dialog.isVisible() and dialog.pos() != kept:
            dialog.move(kept)
            keep_on_screen(dialog)  # (it may have grown since: never back to where its foot is off the screen)

    for wait in (0, 80):
        QTimer.singleShot(wait, dialog, put_back)


def _step_tabs(dialog, column: QVBoxLayout, tabbed: list, names: dict) -> None:
    """A long page's steps as tabs (user 2026-12-23): a pill of short names over the steps, one step shown at a
    time; More stays under them. The steps not shown are hidden, so Qt skips laying them out and painting them."""
    from sprigcast.app.leaf_pops import crisp_pill
    from sprigcast.app.media_dialog import Choice

    pill = crisp_pill(Choice([(i, names.get(t, t)) for i, (t, _f) in enumerate(tabbed)], 0, pill=True))
    for chip in pill.group.buttons():
        chip.setMinimumHeight(30)

    stack = dialog.step_stack
    for _t, frame in tabbed:
        frame.parentWidget().layout().addStretch(1)  # as tall as its rows, at the top: never stretched

    stack.currentChanged.connect(lambda _i: (stack.updateGeometry(), _fit_height(dialog)))

    def show(index: int) -> None:
        stack.setCurrentIndex(index)
        if getattr(dialog, "preview_focus", None) is not None or getattr(dialog._cls, "tab_samples", None):
            dialog._focus_preview()  # `tab_samples`: the Preview follows the open tab (Punishments' effects)

    pill.group.idClicked.connect(show)
    column.insertWidget(0, pill)
    dialog.step_pill = pill
    dialog.step_tab_titles = [t for t, _f in tabbed if t != MORE_TITLE]


def _tab_stack(titles: list[str], homes: dict) -> QWidget:
    """The steps' stack with an empty tab for each, its layout in homes[title].

    (Petal 12-23) The stack is as tall as the tab shown, so a short tab leaves no empty patch: the pop-up then follows
    the taller column (often the Steps card). It grows and shrinks downward from where its top sits, so the Steps list
    (the tab list) never moves under the pointer (Lichen, 0.7-3: Chat Walkers' tab bar jumped)."""
    stack = _ShownStack()
    stack.setStyleSheet("background: transparent;")
    for title in titles:
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        homes[title] = QVBoxLayout(holder)
        homes[title].setContentsMargins(0, 0, 0, 0)
        homes[title].setSpacing(0)
        stack.addWidget(holder)
    return stack


WIDE_ROOM = 1240  # (Petal pc-08 rule B) a screen this wide gives a tall step two columns (the pop-up 860+ wide)
WIDE_PAGE = 880  # the steps' side then, at most
STEP_CHROME = 300  # the pop-up's title, foot, a step's bar and margins, over the step's own rows


def _go_wide(dialog, room, side: int, built: list) -> int:
    """(Petal pc-08 rule B, user 12-25 "so that we dont have a long scrolling issue") a step taller than the screen
    lets its rows flow into two columns, split by a hairline, and a grid gets four roomy cells: the steps' side
    grows (on a screen WIDE_ROOM or wider) so nothing scrolls. Returns the new width of the steps' side, or 0."""
    if room is None or room.width() < WIDE_ROOM:
        return 0
    limit = room.height() - STEP_CHROME
    tall = [(rows, inner, f) for _t, f, rows, inner, grid in built
            if not grid and not getattr(rows, "board", False) and rows.sizeHint().height() > limit]  # (board: whole)
    if not tall and not any(grid for *_r, grid in built):
        return 0
    width = min(WIDE_PAGE, room.width() - side - 150)
    for rows, inner, frame in tall:
        _two_columns(rows, inner, (width - 30) // 2)
        frame.two_columns = True
    for _t, _f, rows, inner, grid in built:
        if grid:
            for holder in rows.findChildren(QWidget, "thingHolder"):
                holder.fit_across(width - 40)
                _beside_editor(holder, inner, (width - 30) // 2)
    return width


def _beside_editor(holder: QWidget, inner: QVBoxLayout, column: int) -> None:
    """On a wide pop-up the step's own rows ("For All Specials") sit beside the picked thing's rows, not under."""
    from PySide6.QtWidgets import QFrame

    at = inner.indexOf(holder)
    rest = []
    while inner.count() > at + 1:
        item = inner.takeAt(at + 1)
        if item.widget() is not None:
            rest.append(item.widget())
    if not rest:
        return
    box = holder.layout()
    pair = QHBoxLayout()
    pair.setContentsMargins(0, 8, 0, 0)
    pair.setSpacing(0)
    left = QWidget()
    left.setStyleSheet("background: transparent;")
    left.setMinimumWidth(column - 20)
    lay = QVBoxLayout(left)
    lay.setContentsMargins(0, 0, 12, 0)
    lay.setSpacing(0)
    for wrap in holder.grid_editors.values():
        box.removeWidget(wrap)
        wrap.layout().setContentsMargins(0, 0, 0, 0)
        lay.addWidget(wrap)
    lay.addStretch(1)
    right = QWidget()
    right.setStyleSheet("background: transparent;")
    right.setMinimumWidth(column - 20)
    side = QVBoxLayout(right)
    side.setContentsMargins(12, 0, 0, 0)
    side.setSpacing(inner.spacing())
    for part in rest:
        for wide in part.findChildren(_Wide):
            wide.WIDTH = column - 40
            wide.setMinimumWidth(column - 40)
        side.addWidget(part)
    side.addStretch(1)
    line = QFrame()
    line.setFixedWidth(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    pair.addWidget(left, 1, Qt.AlignmentFlag.AlignTop)
    pair.addWidget(line)
    pair.addWidget(right, 1, Qt.AlignmentFlag.AlignTop)
    box.addLayout(pair)


def _two_columns(rows: QWidget, inner: QVBoxLayout, column: int) -> None:
    """The step's rows in two columns: as even as their heights allow, in order, a hairline between."""
    from PySide6.QtWidgets import QFrame

    parts = []
    while inner.count():
        item = inner.takeAt(0)
        if item.widget() is not None:
            parts.append(item.widget())
    for part in parts:
        for wide in part.findChildren(_Wide):
            wide.WIDTH = column - 40
            wide.setMinimumWidth(column - 40)
    heights = [p.sizeHint().height() for p in parts]
    half, run, at = sum(heights) / 2, 0, len(parts)
    for i, h in enumerate(heights):
        if run + h / 2 > half:
            at = max(1, i)
            break
        run += h
    pair = QHBoxLayout()
    pair.setContentsMargins(0, 0, 0, 0)
    pair.setSpacing(0)
    for n, chunk in enumerate((parts[:at], parts[at:])):
        side = QWidget()
        side.setStyleSheet("background: transparent;")
        side.setMinimumWidth(column - 20)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(12 if n else 0, 0, 0 if n else 12, 0)
        lay.setSpacing(inner.spacing())
        for part in chunk:
            lay.addWidget(part)
        lay.addStretch(1)
        if n:
            line = QFrame()
            line.setFixedWidth(1)
            line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
            pair.addWidget(line)
        pair.addWidget(side, 1, Qt.AlignmentFlag.AlignTop)  # (Petal) even halves, both to their edges
    inner.addLayout(pair)
    rows.two_columns = True


def _split_tall(dialog, column: QVBoxLayout, built: list, tabbed: list, tab_names: dict, limit: int) -> None:
    """(Petal pc-08 rule B) on a screen too narrow for two columns, a step taller than the screen becomes more
    numbered steps ("Goals and Extras", "Goals and Extras, Part 2"), cut between its rows, each short enough."""
    split = False
    for title, frame, rows, inner, grid in built:
        if rows.sizeHint().height() <= limit or getattr(rows, "board", False):  # (a Leaderboard stays whole)
            continue
        parts = [inner.itemAt(i).widget() for i in range(inner.count()) if inner.itemAt(i).widget() is not None]
        chunks, run = [[]], 0
        for part in parts:
            h = part.sizeHint().height() + inner.spacing()
            if chunks[-1] and run + h > limit:
                chunks.append([])
                run = 0
            chunks[-1].append(part)
            run += h
        if len(chunks) < 2:
            continue
        split = True
        after = frame
        keys = list(getattr(frame, "step_keys", ()))

        def owned(chunk) -> tuple:
            return tuple(k for k in keys if any(p is dialog.rows.get(k) or (dialog.rows.get(k) is not None
                                                                              and p.isAncestorOf(dialog.rows[k])) for p in chunk))

        frame.step_keys = owned(chunks[0])
        for n, chunk in enumerate(chunks[1:], start=2):
            name = tr("{title}, Part {n}").format(title=tt(title), n=n)
            card, box, _head = _step_card(0, name)
            if getattr(dialog, "_flat", False):  # flat and in place while empty (Dew, 0.7 build 5)
                from sprigcast.app.card import flatten_section

                card.setProperty("flatDone", True)
                flatten_section(card)
            column.insertWidget(column.indexOf(after) + 1, card)
            more = QWidget()
            lay = QVBoxLayout(more)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(inner.spacing())
            box.addWidget(more)
            for part in chunk:
                inner.removeWidget(part)
                lay.addWidget(part)
            card.step_keys = owned(chunk)
            dialog.step_parent = {**getattr(dialog, "step_parent", {}), name: title}
            order = list(dialog.step_cards.items())
            at = [f for _t, f in order].index(after) + 1
            dialog.step_cards = dict(order[:at] + [(name, card)] + order[at:])
            if tabbed:
                at = [f for _t, f in tabbed].index(after) + 1
                tabbed.insert(at, (name, card))
                tab_names[name] = f"{tt(tab_names.get(title, title))} {n}"
            after = card
    if split:  # the numbers follow the new order
        for n, card in enumerate((f for t, f in dialog.step_cards.items() if t != MORE_TITLE), start=1):
            chip = getattr(card, "number_chip", None)
            if chip is not None:
                chip.setText(str(n))


SHORT_SCREEN = 900  # below this tall, the rows sit closer together


def _tables_full(page: QWidget) -> None:
    """(Petal, Daisy's check) a table in a step shows every row, so only the middle scrolls (never a list scrolling
    inside the step that scrolls); its add is the bold plus with no ring."""
    from sprigcast.app.card import plus_button
    from sprigcast.app.table_editor import TableEditor

    for table in page.findChildren(TableEditor):
        table.rows_scroll.show_rows = 10_000
        table.rows_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.rows_scroll.updateGeometry()
        old = table.add
        new = plus_button(old.toolTip() or "Add")
        new.clicked.connect(old.click)
        layout = old.parentWidget().layout() if old.parentWidget() is not None else None
        if layout is not None and layout.indexOf(old) >= 0:
            layout.replaceWidget(old, new)
            old.hide()
            table.add_shown = new


def _short_screen_rows(dialog, page: QWidget) -> None:
    """(user 12-25 "so that we dont have a long scrolling issue") on a short screen (1280x800, 1366x768) the rows
    are 8 px shorter, so a step a little taller than the screen fits without scrolling."""
    from PySide6.QtGui import QGuiApplication

    parent = dialog.parentWidget()
    screen = (parent.screen() if parent is not None else None) or QGuiApplication.primaryScreen()
    if screen is None or screen.availableGeometry().height() >= SHORT_SCREEN:
        return
    for row in page.findChildren(settings_parts.SetRow):
        box = row.layout()
        if box is None:
            continue
        m = box.contentsMargins()
        box.setContentsMargins(m.left(), max(0, m.top() - 4), m.right(), max(0, m.bottom() - 4))
        row.setMinimumHeight(settings_parts.ROW_H - 8)
    from sprigcast.app.table_editor import TableEditor

    for table in page.findChildren(TableEditor):
        if table.stacked:  # a stacked row is tall: two of them show, the rest scroll in the list's own box
            table.rows_scroll.show_rows = 2
            table.rows_scroll.updateGeometry()


def build(dialog, cls: type, made: dict[str, QWidget], off_form: set) -> None:
    """Lay out the pop-up as steps. made: key -> the field's widget as _field gave it (in the pop-up's own order)."""
    from sprigcast.app.settings_dialog import TAB_LEFT, TAB_RIGHT, _label

    # (Bramble) on a smaller screen the Preview's column is narrower and the steps get the width; the pop-up keeps
    # its size
    from sprigcast.app.card import screen_room

    room = screen_room(dialog.parentWidget() or dialog)
    side = NARROW_LEFT if room is not None and room.width() < 1600 else TAB_LEFT
    # (user 12-27 picked "Preview on the Right") a slim Steps list at the left, the settings in the middle, the
    # Preview and Test in a column at the right; under FOLD_BELOW wide the Preview folds under the Steps list
    dialog.preview_right = bool(getattr(dialog, "_flat", False)) and (room is None or room.width() >= FOLD_BELOW)
    steps_w = STEPS_W if dialog.preview_right else side
    dialog.right_w = alerts_page.SIDE_W if alerts_page.wanted(cls) else RIGHT_W
    right_w = (dialog.right_w + 1) if dialog.preview_right else 0
    _Wide.WIDTH = TAB_RIGHT + TAB_LEFT - side - 70  # a row's inside: the page less the cards' and rows' padding
    waits = {k for own in getattr(dialog, "grid_later", {}).values() for k in own}  # (made when picked, _thing_grid)
    keys = [k for k in (*made, *waits) if k not in off_form]
    if any(k in made and hasattr(made[k], "pick_value") for k in keys) and "every_bloom" in keys:
        keys.remove("every_bloom")  # Shows In holds the Every Bloom switch in its panel
        made["every_bloom"].setParent(None)
        made["every_bloom"].hide()
    steps = plan(cls, keys)
    if getattr(cls, "place_tabs", False):  # (Alerts) a step for each platform: only the ones you're signed in to
        from sprigcast.app import shown_places

        gone = shown_places.hidden()
        steps = [(title, members) for title, members in steps if title.lower() not in gone]
    linked = linked_keys(dialog, cls, keys, made)
    if linked:  # (Petal plugins6) the first panel of step 1 is always Linked To: what it's tied to in the garden
        steps = [(t, [k for k in m if k not in linked]) for t, m in steps]
        first = next((i for i, (t, _m) in enumerate(steps) if t != MORE_TITLE), None)
        if first is None:
            steps.insert(0, (QUICK_START, []))
            first = 0
        dialog.linked_keys = linked
    # (Dew, 0.7 build 5) made where it will sit, so the filled page isn't moved under the pop-up's style at the end
    page = QWidget(dialog.body.parentWidget())
    page.setObjectName("settingsWindow")  # settings_parts' rows are styled under this name
    # the panels paint the lines between their rows (one each), said here once: said on each row, it was styled again
    page.setStyleSheet(settings_parts.style() + PANEL_ROWS)
    # (user 2026-12-28, build 7: "opening plugin settings also freezes the screen") and its scroll holds it from the
    # start too: put there once filled, every box on it was styled a second time
    mid = _mid_well(dialog, page) if getattr(dialog, "_flat", False) else None
    column = QVBoxLayout(page)
    column.setContentsMargins(0, 0, 6, 0)
    column.setSpacing(14)
    dialog.step_cards = {}
    tab_names = dict(getattr(cls, "step_tabs", None) or {})  # (user 2026-12-23 "Tabs for long pages only")
    numbered = sum(1 for title, _m in steps if title != MORE_TITLE)
    if not tab_names and (numbered >= 2 or numbered and any(t == MORE_TITLE for t, _m in steps)):
        # (Thyme 12-27) one Quick Start and More: More is its own page too, never a Show bar under Quick Start
        # (user 2026-12-25 "when it is numbered only show that section ... use the numbers as tabs so that the
        # plugin settings is not long") every numbered pop-up: the Steps list picks the one step shown
        tab_names = {title: title for title, _m in steps if title != MORE_TITLE}
    tabbed: list[tuple[str, QWidget]] = []
    homes: dict[str, QVBoxLayout] = {}  # each step's own tab, there before its card: a filled card is never moved
    if tab_names and steps:
        dialog.step_stack = _tab_stack([title for title, _m in steps], homes)
        column.addWidget(dialog.step_stack)
    page_column = column
    from sprigcast.app import shown_places

    sign_in = shown_places.sign_in_for(cls)
    # (Break & End Guard) a plugin that works without the platform says it on the step that's about it
    about = next(iter(shown_places.step_of(cls)), None)
    sign_in_step = (about or next((t for t, _m in steps if t != MORE_TITLE), MORE_TITLE)) if sign_in else None
    built: list[tuple] = []  # each numbered step: (its card, its rows, their layout, holds a grid)
    n = 0
    for title, members in steps:
        column = homes.get(title, page_column)
        more = title == MORE_TITLE
        if not more:
            n += 1
        frame, box, head = _step_card(None if more else n, title)
        # (Dew, 0.7 build 5: adding Acorn Toss froze the window 4 s) the card and its rows go into the page while
        # they're still empty: moving a filled card under the page's style sheet restyled every box in it again
        if getattr(dialog, "_flat", False):  # flat while it's empty: restyling a filled card cost 20 ms a card
            from sprigcast.app.card import flatten_section

            frame.setProperty("flatDone", True)
            flatten_section(frame)
        column.addWidget(frame)
        named = (getattr(cls, "panel_titles", None) or {}).get(title)
        if named:  # (Petal plugins10) the step's panel says what it holds ("Goals"); the Steps list keeps "Quick Start"
            bar_words = frame.findChild(QLabel, "sectionTitle")
            if bar_words is not None:
                bar_words.setText(tt(named))
        rows = QWidget()
        inner = QVBoxLayout(rows)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(settings_parts.ROW_GAP)
        box.addWidget(rows)
        row_spec = getattr(cls, "row_list", None)
        if row_spec and title == row_spec.get("step"):
            inner.addWidget(_row_list(dialog, row_spec, made))
        if title == LOOK_TITLE:
            _look_extras(dialog, inner)
            if dialog.tile_key:  # (Petal 12-31) the tiles are one card, what they set is a second one under it
                if getattr(frame, "title_words", None) is not None:
                    frame.title_words.setText(tt("Looks"))
                inner = _next_panel(dialog, column, frame, getattr(cls, "look_panel", "Details"))
                rows.board = True  # (as a Leaderboard: kept whole, never two columns)
        if linked and n == 1 and not more:  # (Petal plugins10) Linked To: its own panel, over step 1's
            link_frame, link_box, _h = _step_card(None, "Linked To")
            if getattr(dialog, "_flat", False):
                from sprigcast.app.card import flatten_section

                link_frame.setProperty("flatDone", True)
                flatten_section(link_frame)
            column.insertWidget(column.indexOf(frame), link_frame)
            link_rows = QWidget()
            link_inner = QVBoxLayout(link_rows)
            link_inner.setContentsMargins(0, 0, 0, 0)
            link_inner.setSpacing(settings_parts.ROW_GAP)
            link_box.addWidget(link_rows)
            m = link_frame.layout().contentsMargins()  # (the 12 px gap under it is the space between the panels)
            link_frame.layout().setContentsMargins(m.left(), m.top(), m.right(), 4)
            for key in linked:
                link_inner.addWidget(_row(dialog, key, made[key], _label, link_inner.parentWidget()))
            dialog.linked_panel = (link_frame, frame)
        if title == sign_in_step:  # (Petal 12-31) once, at the top of the first card
            (link_inner if linked and n == 1 else inner).insertWidget(0, _sign_in_row(dialog, sign_in))

        if alerts_page.wanted(cls) and title in cls.own_pages:  # (Petal, Alerts' makeover) its alerts as cards
            frame.alert_step = alerts_page.build(dialog, title, column, frame, head, inner)
            rows.board = True
            built.append((title, frame, rows, inner, False))
            frame.step_keys = ()
            dialog.step_cards[title] = frame
            tabbed.append((title, frame))
            continue
        listed = event_list.lists_of(cls).get(title) if not more else None
        if listed:  # (Petal plugins10) the step is a list of events, each opens to its own rows
            from sprigcast.app.settings_dialog import _label as _lbl

            event_list.build(dialog, frame, head, inner, listed, {k: made[k] for k in members if k in made}, _lbl)
            members_shown = set(event_list.keys_of(listed[1]))
            for key in members:  # what the step holds besides its events: rows under the list
                if key not in members_shown and key in made:
                    inner.addWidget(_row(dialog, key, made[key], _label, inner.parentWidget()))
            rows.board = True  # one list: never split into two columns on a wide screen
            built.append((title, frame, rows, inner, False))
            frame.step_keys = tuple((list(linked) if linked and n == 1 else []) + list(members))
            dialog.step_cards[title] = frame
            if tab_names:
                tabbed.append((title, frame))
            continue
        cards = getattr(cls, "punishment_cards", None)
        if cards and title == cards[0]:  # (Petal plugins13) every punishment a card that opens to its own rows
            from sprigcast.app.punishment_cards import PunishmentCards

            frame.punishment_cards = PunishmentCards(dialog, column, frame, head, inner, made[cards[1]], made[cards[2]])
            members = [k for k in members if k not in cards[1:]]
        board = getattr(cls, "leaderboard", None)
        # a board with no table (only files, for the data foot's Back Up / Clear Data) draws nothing in its step
        on_board = board is not None and title == board.step and callable(getattr(board, "rows", None))
        if on_board:  # (user 2026-12-27) the plugin's own leaderboard, at the top of its step
            above = [k for k in (getattr(cls, "board_above", None) or ()) if k in members and k in made]
            top_part = _board_top(dialog, board, [_row(dialog, k, made[k], _label) for k in above])
            inner.addWidget(top_part)
            if getattr(frame, "title_words", None) is not None:
                frame.title_words.setText(top_part.month)
            # (Petal, Mallow) Reset is a rounded card of its own under the board's, as step_bars' cards
            inner = _next_panel(dialog, column, frame, tt("Reset"))
            board_keys = set(above)
            rows.board = True  # (Bramble's new frame keeps a Leaderboard step whole, never two columns)
        else:
            board_keys = set()
        # (Petal 01-02) a plugin's own fine settings, folded under Advanced too (Live Captions' step scrolled 504 px)
        fine = [k for k in getattr(cls, "advanced_keys", ()) if k in members] if title == LOOK_TITLE else []
        colours = [k for k in members if (k in COLOR_LOOK or k == "color" or k.endswith("_color")) and k not in fine]
        if len(colours) == 1:  # one colour: a plain row of its own, not a Colors card holding one (Petal)
            colours = []
        groups = dict(getattr(cls, "row_groups", None) or {})
        grouped = {k for lead, under in groups.items() if lead in members for k in under} | board_keys
        things = [k for k in members if k in groups]
        if len(things) >= GRID_LEAST:  # (Petal pc-08 rule A) many of the same thing: one grid, one editor
            # (Petal 12-31) each thing a card of its own; the picked one's rows in a panel under them, named after it
            under = _next_panel(dialog, column, frame, dialog._name(things[0]))
            _thing_grid(dialog, things, groups, made, _label, head, into=inner, under=under,
                        named=dialog.step_panels[frame][-1].panel.title_words)
            grouped |= set(things)
            if any(k not in grouped and k not in colours for k in members):
                # (Petal) what covers the whole step is a panel of its own, not under the picked thing's
                rest = (getattr(cls, "grid_rest", None) or {}).get(title, "For All of Them")
                inner = _next_panel(dialog, column, frame, tt(rest))
        heads = {}
        if row_spec and title == row_spec.get("details"):
            heads = _detail_panels(dialog, row_spec, made, column, frame)
        if row_spec and title == row_spec.get("step"):  # (drawn by _row_list above, one line each)
            grouped |= {k for pair in row_spec["rows"] for k in pair}
        pairs = {a: b for a, b in (getattr(cls, "pair_rows", None) or {}).items() if a in made and b in made}
        grouped |= set(pairs.values())
        from sprigcast.app import shown_places

        bars = shown_places.leads(dict(getattr(cls, "step_bars", None) or {}),
                                  list(dict(own_steps(cls)).get(title) or ()), members)
        first_shown = next((k for k in members if k not in colours and k not in grouped), None)
        cards_here = step_cards.Step(dialog, frame, title, made, _label)  # (Petal, games as cards)
        cards_here.start(inner)
        panel_words = frame.title_words.text()
        colour_home = None
        last_rows: list[str] = []
        for key in members:
            if colours and key == colours[0]:
                colour_home = inner  # (Mallow) the Colors row stays in the card its keys are listed in
            if heads.get(key) is not None:  # (Petal 12-27) each goal's own panel, named after what it counts
                inner = heads[key]
            if key in colours or key in grouped:
                continue
            if key in bars:  # (Petal 12-27, user "don't leave gaps at the sides") a long step as panels
                if key == first_shown:  # the step's own panel takes the first one's name ("Levels")
                    if getattr(frame, "title_words", None) is not None:
                        frame.title_words.setText(tt(bars[key]))
                else:
                    inner = _next_panel(dialog, column, frame, bars[key], key)
                panel_words = tt(bars[key])
            if key in groups:
                _group_row(dialog, key, [k for k in groups[key] if k in made], made, _label, into=inner)
                continue
            if key in fine:
                continue  # (in their own order, over Style Rules)
            if key in MORE_ALWAYS and title == LOOK_TITLE:
                last_rows.append(key)  # (Petal check 421) Style Rules last, under Colors and Font File
                continue
            if key in pairs:
                if key == next(iter(pairs)):
                    inner.addWidget(_pair_heads(cls))
                inner.addWidget(_pair_row(dialog, key, pairs[key], made))
                continue
            if cards_here.put(key, inner, panel_words):
                continue
            inner.addWidget(_row(dialog, key, made[key], _label, inner.parentWidget()))
        if colours:
            (colour_home or inner).addWidget(_colour_row(dialog, colours, made, _label))
        if on_board:
            bottom = _board_bottom(dialog, board, made)
            inner.addWidget(bottom)
            if bottom.past:
                _winners_card(dialog, column, frame, bottom.past, made)
        cards_here.finish(column)
        # (Petal 12-25) a step's drop-downs share one width (Beauty and Behind the Fruit were narrower than Filter)
        # ("6 AM to 7 PM", two on a row, keep their own small width)
        two = {k for a, (b, _word) in cards_here.pairs.items() for k in (a, b)}
        picks = [made[k] for k in members
                 if isinstance(made.get(k), QComboBox) and k not in grouped and k not in pairs and k not in two]
        if len(picks) > 1:
            widest = max(pick.sizeHint().width() for pick in picks)
            for pick in picks:
                pick.setMinimumWidth(widest)
        own_page = more and bool(tab_names)  # (user 12-27) More is its own page from the Steps list, no Show bar
        font_here = title == LOOK_TITLE or (more and not any(t == LOOK_TITLE for t, _m in steps))
        advanced = []  # (Petal, build 16 row 35) Font File and Style Rules, folded under one Advanced line
        if font_here:  # (Petal check 421) Font File at the foot of Pick a Look, with Style Rules
            if dialog.extras is not None:  # Font File: a card plugin's own font from a file
                from PySide6.QtWidgets import QFrame

                line = QFrame()
                line.setObjectName("setRow")  # its own "Font File" name and button, on a row like the rest
                file_row = dialog.extras.font_file_row()
                file_row.setContentsMargins(2, 8, 0, 10)  # (on the other rows' left edge)
                line.setLayout(file_row)
                advanced.append(line)
        for key in [k for k in fine if k in made] + last_rows:
            advanced.append(_row(dialog, key, made[key], _label, inner.parentWidget()))
        other = (getattr(cls, "see_also", None) or {}).get(title)
        if other is not None:
            inner.addWidget(_see_also_row(dialog, *other))
        if advanced:
            _advanced_fold(dialog, inner, advanced)
        if more and not own_page:
            toggle = QPushButton(tt("Show"))
            toggle.setCheckable(True)
            toggle.setAutoDefault(False)
            toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle.setStyleSheet(theme.button_style(13, "4px 12px"))
            toggle.toggled.connect(lambda on, r=rows, b=toggle: (r.setVisible(on), b.setText(tt("Hide" if on else "Show"))))
            head.addWidget(toggle)
            rows.hide()
            dialog.more_toggle = toggle
        if not more:
            built.append((title, frame, rows, inner, len(things) >= GRID_LEAST))
        frame.step_keys = tuple((list(linked) if linked and n == 1 and not more else []) + list(members))
        dialog.step_cards[title] = frame
        if tab_names and (not more or own_page):
            tabbed.append((title, frame))
    column = page_column
    if not getattr(dialog, "_flat", False):  # (user 12-27 "squeezed together") flat: rows keep their height,
        _short_screen_rows(dialog, page)      # the middle scrolls on its own instead
    _tables_full(page)
    page_width = TAB_RIGHT + TAB_LEFT - side
    if event_list.lists_of(cls):  # (Petal 12-27) room for an event's whole message in the list, where the screen has it
        from sprigcast.app.card import screen_room

        here = screen_room(dialog)
        page_width += max(0, min(EVENTS_WIDER, here.width() - 1040)) if here is not None else 0
    # (Petal spec, user 12-27) flat: one column of even rows, the middle scrolls (two columns made Text to Speech
    # open 1,389 px wide)
    wide = 0 if getattr(dialog, "_flat", False) else _go_wide(dialog, room, steps_w + right_w, built)
    if wide:
        page_width = wide
    # (Petal 12-27) a tall step is never split into "Part 2" steps on a short screen: the middle scrolls, so the
    # Steps list is the same at every size
    if getattr(dialog, "_slider_boxes", None):
        by_tab = [m for _t, m in steps]
        _snug_boxes(dialog, by_tab if tabbed else [[k for m in by_tab for k in m]])
    if tabbed:
        _step_tabs(dialog, column, tabbed, tab_names)
    panel = getattr(dialog, "linked_panel", None)
    if panel is not None and not tabbed:  # one page: the gap between the two panels on it
        column.insertSpacing(column.indexOf(panel[1]), LINKED_GAP)
    if panel is not None and tabbed:  # on step 1's tab, over its panel
        link_frame, first_frame = panel
        holder_lay = first_frame.parentWidget().layout() if first_frame.parentWidget() is not None else None
        if holder_lay is not None and holder_lay is not column:
            holder_lay.insertSpacing(holder_lay.indexOf(first_frame), LINKED_GAP)  # (Petal plugins6) a 12 px gap
    for held, frame in getattr(dialog, "event_more_panels", []):  # an event's More panel: under its step, on its tab
        lay = frame.parentWidget().layout() if frame.parentWidget() is not None else None
        if lay is not None and lay is not column and lay.indexOf(held) < 0:
            column.removeWidget(held)
            lay.insertWidget(lay.indexOf(frame) + 1, held)
    for frame, panels in getattr(dialog, "step_panels", {}).items():  # a step's own panels: on its tab, in order
        lay = frame.parentWidget().layout() if frame.parentWidget() is not None else None
        if lay is not None and lay is not column:
            at = lay.indexOf(frame)
            for i, held in enumerate(panels):
                column.removeWidget(held)
                lay.insertWidget(at + 1 + i, held)
    column.addStretch(1)

    page.setFixedWidth(page_width)  # the pop-up's own scroll takes a page taller than the screen

    left = QVBoxLayout()
    left.setSpacing(14)
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    holder.setFixedWidth(steps_w)
    holder.setLayout(left)
    row = QHBoxLayout()
    row.setSpacing(16)
    row.addWidget(holder, 0, Qt.AlignmentFlag.AlignTop)
    row.addWidget(mid or page, 0 if tabbed else 1, Qt.AlignmentFlag.AlignTop)
    if tabbed:  # the scroll bar's kept room sits at the right, so nothing slides when it comes and goes
        row.addStretch(1)
    dialog.body.addLayout(row)
    dialog.preview_home = left
    dialog._tab_parts = (dialog.body, row, holder, page)
    # the Preview always heads the left column here, beside the steps (a wide card's Preview across the top would
    # push the steps under it and make the pop-up taller than a small screen)
    dialog.preview_across = lambda frame, _view, _shape: left.insertWidget(0, frame)
    dialog.step_left = (holder, left)
    # (Petal 12-23) a tabbed pop-up keeps a scroll bar's room all the time, so a tall tab never jumps it wider
    bar = dialog._scroll.verticalScrollBar().sizeHint().width() if tabbed and getattr(dialog, "_scroll", None) else 0
    dialog._card.setFixedWidth(steps_w + page_width + 16 + 48 + bar + right_w)
    dialog.step_page = page
    numbered = [(title, frame) for title, frame in dialog.step_cards.items()]
    # (Petal 12-23) the Steps card at every width: the Preview column stays on small screens too, so chips would
    # leave an empty patch under the Preview. Chips only if that column ever folds away (none does today).
    left.addWidget(_steps_card(dialog, numbered, bool(tabbed)))
    if tabbed:  # the Steps card is the tab list now
        dialog.step_pill.hide()
    left.addStretch(1)
    if getattr(dialog, "_flat", False):
        dialog.breathe()
        _go_flat(dialog, row, left, column, holder)
        dialog.breathe()
        _middle_scrolls(dialog, row, page, mid)
    for frame in dialog.step_cards.values():
        box = frame.layout()
        if getattr(frame, "two_columns", False) and box is not None:
            m = box.contentsMargins()  # a two-column step is near the screen's height: a little closer to its foot
            box.setContentsMargins(m.left(), m.top(), m.right(), max(0, m.bottom() - 6))


def _go_flat(dialog, row: QHBoxLayout, left: QVBoxLayout, column: QVBoxLayout, holder: QWidget) -> None:
    """(0.8 flat, Hemlock 12-25) the Preview and the Steps list one pane at the left, the steps a pane at the right,
    one hairline between; each card a tinted bar over its rows; the step you're on a flat pick, side to side."""
    from PySide6.QtWidgets import QFrame

    from sprigcast.app.card import flatten_all

    dialog.body.setContentsMargins(0, 0, 0, 0)
    dialog.body.setSpacing(0)
    row.setSpacing(0)
    line = QFrame()
    line.setFixedWidth(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    row.insertWidget(1, line)
    left.setSpacing(0)
    left.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(0)
    column.setContentsMargins(0, 0, 0, 0)
    page = dialog.step_page
    # the card's old gaps and side margins go to the steps; at least that wide, and on to the pop-up's right edge
    # (user 12-27: the step's bar stopped 14 px short of the edge, a gap at the end)
    page.setMinimumWidth(page.maximumWidth() + 16 + 48 - 1)
    page.setMaximumWidth(16777215)
    for i in reversed(range(row.count())):  # the room kept for a scroll bar goes to the steps too
        if row.itemAt(i).spacerItem() is not None:
            row.takeAt(i)
    flatten_all(holder, edge=True)
    flatten_all(dialog.step_page)
    _even_bars(holder, dialog.step_page)
    dialog.breathe()
    dialog.flat_bar_h = FLAT_BAR_H  # (the Preview comes in later: source_preview gives its bar this height too)
    # (user 12-27 cleared Petal's plugins5 C / plugins10-12, PLUGIN-POPUP-SPEC.md) the step's panel says only its name
    # (its number is in the list); the Steps list has no bar and no count, its rows rounded picks
    for title, card in dialog.step_cards.items():
        chip = getattr(card, "number_chip", None)
        if chip is not None:
            chip.hide()
    _steps_column(dialog)
    column.setContentsMargins(MID_PAD, MID_PAD, MID_PAD, MID_PAD)
    _panel_cards(dialog)
    dialog.breathe()
    _preview_under_steps(dialog, left)
    if getattr(dialog, "preview_right", False):
        _preview_column(dialog, row)
    _fit_step_lines(dialog)


PANEL_ROWS = "#settingsWindow QFrame#setRow { border: none; background: transparent; }"
MID_PAD = 14  # (Petal spec) the middle well's padding round its panels
PANEL_BAR = 36  # a panel's tinted title bar
PANEL_RADIUS = 12
STEP_LINE_H = 34


def _steps_column(dialog) -> None:
    """(Petal spec) the Steps list starts straight with its rows (no bar, no "1 of 6"): each row 34 high, 2 apart,
    a 20 px disc with its number, then the name; the picked row a rounded raised fill with a solid green disc."""
    lines = getattr(dialog, "step_lines", [])
    if not lines:
        return
    frame = lines[0][0].parentWidget()
    box = frame.layout() if frame is not None else None
    if box is not None:
        title = getattr(frame, "flat_title", None)
        if title is not None:
            title.hide()  # (paint_flat_bar paints no bar for a hidden title)
        count = getattr(dialog, "steps_count", None)
        if count is not None:
            count.hide()
        first = box.itemAt(0)
        if first is not None and first.layout() is not None:
            box.takeAt(0)
        if box.count() and box.itemAt(0).spacerItem() is not None:
            box.takeAt(0)
        box.setContentsMargins(14, 12, 14, 12)
        box.setSpacing(2)
    for line, tick, _frame in lines:
        tick.hide()
        line.setStyleSheet(
            "QPushButton#stepLine { background: transparent; border: none; border-radius: 9px; padding: 0px;"
            f" min-height: {STEP_LINE_H}px; text-align: left; }}"
            f"QPushButton#stepLine:hover {{ background: {theme.RAISED}; }}"
            f"QPushButton#stepLine:checked {{ background: {theme.RAISED}; }}")
        line.layout().setContentsMargins(8, 0, 8, 0)
        line.setMinimumHeight(STEP_LINE_H)
        numbers = [w for w in line.findChildren(QLabel) if w.text().isdigit()]
        names = [w for w in line.findChildren(QLabel) if w.wordWrap()]
        for w in numbers:
            w.setFixedSize(20, 20)

        def disc(on: bool, numbers=numbers, names=names) -> None:
            for w in numbers:
                w.setStyleSheet(f"background: {theme.ACCENT}; color: {theme.ACCENT_TEXT}; border-radius: 10px;"
                                " font-weight: 800; font-size: 12px;" if on else
                                f"background: transparent; color: {theme.LABEL}; border: 1.5px solid {theme.LABEL};"
                                " border-radius: 10px; font-weight: 800; font-size: 12px;")
            for w in names:
                w.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 13px; font-weight: {800 if on else 700};"
                                " background: transparent;")
        line.toggled.connect(disc)
        disc(line.isChecked())


class _PanelCardPainter(QObject):
    """(Petal spec) a step's panel as a rounded card in the well: pane fill, a 1 px line, a 36 px tinted bar."""

    def eventFilter(self, frame, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent

        if event.type() == QEvent.Type.Paint:
            paint_panel_card(frame)
            return True
        return False


def paint_panel_card(frame) -> None:
    """The card itself: drawn here, and by lift for a panel that holds raised buttons."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

    p = QPainter(frame)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = QRectF(frame.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
    path = QPainterPath()
    path.addRoundedRect(rect, PANEL_RADIUS, PANEL_RADIUS)
    p.fillPath(path, QColor(theme.PANE_FILL))
    if getattr(frame, "flat_title", None) is not None:  # (an opened event's back link stands in its words' place)
        bar = frame.property("flatBarH") or PANEL_BAR
        p.save()
        p.setClipPath(path)
        p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), bar), QColor(theme.PANE_TITLE))
        p.fillRect(QRectF(rect.left(), bar, rect.width(), 1), QColor(theme.PANE_LINE))
        p.restore()
    # (user 12-27 "visual separation ... not blending together n evenly spaced") a hairline between the panel's
    # rows, inside its 14 px sides; none under the last
    rows = []
    for row in getattr(frame, "panel_rows", ()):
        try:
            if row.isVisibleTo(frame) and row.height() > 0:
                rows.append((row.mapTo(frame, row.rect().bottomLeft()).y(), row))
        except RuntimeError:
            continue
    rows.sort(key=lambda r: r[0])
    p.setPen(QPen(QColor(theme.PANE_LINE), 1))
    lines = [y for y, _row in rows[:-1]]
    for holder in getattr(frame, "panel_grids", ()):  # (Petal, Acorn Toss) and between the picked thing's own rows
        for wrap in holder.grid_editors.values():
            if wrap.isVisibleTo(frame):
                own = [r for r in wrap.findChildren(QWidget, "setSubRow") if r.isVisibleTo(frame) and r.height() > 0]
                lines += sorted(r.mapTo(frame, r.rect().bottomLeft()).y() for r in own)[:-1]
    for y in lines:
        p.drawLine(14, y + 1, frame.width() - 14, y + 1)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.end()


_panel_card_painter = None


def panel_card(frame: QWidget) -> None:
    """A flattened step section made a Petal panel card: its bar 36 px, the title 14 px, rows inside 14 px sides."""
    global _panel_card_painter
    from sprigcast.app import card as card_mod

    if frame.property("panelCard"):
        return
    if _panel_card_painter is None:
        _panel_card_painter = _PanelCardPainter()
    frame.setProperty("panelCard", True)
    frame.paint_bar = paint_panel_card
    if card_mod._flat_bar_painter is not None:
        frame.removeEventFilter(card_mod._flat_bar_painter)
    frame.installEventFilter(_panel_card_painter)
    frame.setProperty("flatBarH", PANEL_BAR)
    box = frame.layout()
    title = getattr(frame, "flat_title", None)
    if box is None:
        return
    if title is not None:
        title.setMinimumHeight(26)
        title.setMaximumHeight(26)
        title.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; background: transparent;"
                            " padding: 0px;")
        box.setContentsMargins(14, 5, 14, 8)
        for i in range(box.count()):
            item = box.itemAt(i)
            if item.layout() is not None:  # a step not shown yet keeps the title's old height otherwise
                item.layout().invalidate()
            if item.spacerItem() is not None:  # the gap under the bar: rows start 4 px under it
                item.spacerItem().changeSize(0, max(0, PANEL_BAR + 4 - 5 - 26 - 2 * box.spacing()))
                box.invalidate()
                break
    else:
        box.setContentsMargins(14, 8, 14, 8)


def _panel_cards(dialog) -> None:
    """Every step panel in the middle (each step's own, its step_bars panels, an opened More) a rounded card."""
    from PySide6.QtWidgets import QFrame

    from sprigcast.app.card import SECTION_NAME

    page = dialog.step_page
    cards = list(dialog.step_cards.values())
    for held in [h for panels in (getattr(dialog, "step_panels", None) or {}).values() for h in panels]:
        cards.append(getattr(held, "panel", None))
    linked = getattr(dialog, "linked_panel", None)
    if linked is not None:  # (Thyme) Linked To is a card like the rest
        cards.append(linked[0])
    for held, _frame in getattr(dialog, "event_more_panels", None) or []:
        cards.extend(held.findChildren(QFrame, SECTION_NAME))
    for frame in cards:
        if frame is not None and frame.objectName() == SECTION_NAME:
            panel_card(frame)
    for row in page.findChildren(QFrame, "setRow"):  # (PANEL_ROWS, for a row with a style of its own)
        if row.styleSheet():
            row.setStyleSheet(row.styleSheet() + " QFrame#setRow { border: none; background: transparent; }")
    panel_rows(page)


def panel_rows(root: QWidget) -> None:
    """Each panel card's own rows (not a row inside a row), for the hairlines it paints between them."""
    from PySide6.QtWidgets import QFrame

    for row in root.findChildren(QFrame, "setRow"):
        up = row.parentWidget()
        while up is not None and not up.property("panelCard") and up.objectName() != "setRow":
            up = up.parentWidget()
        if up is not None and up.property("panelCard"):
            rows = up.__dict__.setdefault("panel_rows", [])
            if row not in rows:
                rows.append(row)
    for holder in root.findChildren(QWidget, "thingHolder"):
        up = next(iter(holder.grid_editors.values())).parentWidget()  # the panel the picked thing's rows are in
        while up is not None and not up.property("panelCard"):
            up = up.parentWidget()
        if up is not None and holder not in up.__dict__.setdefault("panel_grids", []):
            up.panel_grids.append(holder)


MID_CHROME = 196  # the pop-up around its middle pane: the head, the foot, the card's edges (only the middle scrolls)


class _MidScroll(QScrollArea):
    """(Petal 12-27) only the middle pane scrolls: the Steps list and the Preview stay put. As tall as the page,
    up to what the screen has room for. With steps (`stack`), as tall as the tallest of them on every one (Dew, 0.7
    build 6: the pop-up changed height on each step, so the Steps list moved under the mouse and Save ran off the
    screen); a step that grows while it's open (a setting that shows more) is kept room for too."""

    def __init__(self, page: QWidget, cap: int, stack: QWidget | None = None):
        super().__init__()
        self.cap = cap
        self.stack = stack
        self.steady = 0
        self._over: int | None = None
        self.keeps_room = False  # the scroll bar's room is always kept (a page that grows and shrinks as it's used)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.viewport().setStyleSheet("background: transparent;")
        self.viewport().setAutoFillBackground(False)
        self.page = page

    def fill(self) -> None:
        """Takes its page, once it's styled and in its place: a filled page was styled again for each of those
        steps (a quarter of the time a pop-up took to open)."""
        self.setWidget(self.page)
        self.page.installEventFilter(self)
        self.verticalScrollBar().rangeChanged.connect(lambda *_range: self._bar_room())

    def _bar_room(self) -> None:
        """(Petal 12-28) where one step scrolls, the scroll bar's room is kept on the others too, so the panels'
        right edge doesn't shift from step to step."""
        bar = self.verticalScrollBar()
        spare = bar.sizeHint().width() if (self.keeps_room or self.steady >= self.cap) and bar.maximum() == 0 else 0
        if self.viewportMargins().right() != spare:
            self.setViewportMargins(0, 0, spare, 0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._bar_room()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent

        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return super().eventFilter(watched, event)

    def sizeHint(self):  # noqa: N802
        from PySide6.QtCore import QSize

        import time

        began = time.perf_counter()
        page = self.page
        tall = page.sizeHint().height() if page is not None else 0
        if self.stack is not None and self.stack.count():
            heights = [self.stack.widget(i).sizeHint().height() for i in range(self.stack.count())]
            # what the page holds besides its steps: the least seen, since the page's own hint can be a turn behind
            # the stack's as a step opens (Petal row 35: Pick a Look shrank 63 px as it opened, and the pop-up grew
            # by that much, its old height counted as room round the steps)
            over = tall - self.stack.sizeHint().height()
            self._over = over if self._over is None else min(self._over, over)
            tall = self.steady = max(self.steady, min(self.cap, self._over + max(heights)))
        took = 1000 * (time.perf_counter() - began)
        if took >= 50:  # (Dew, build 16: Alerts' pop-up held 292 ms coming up; every step measured once is part of it)
            import logging

            logging.getLogger(__name__).info("plugin pop-up: measuring its %d steps took %.0f ms",
                                             self.stack.count() if self.stack is not None else 1, took)
        return QSize(page.minimumWidth() if page is not None else 0, min(tall, self.cap))

    def minimumSizeHint(self):  # noqa: N802
        from PySide6.QtCore import QSize

        hint = self.sizeHint()
        return QSize(hint.width(), min(hint.height(), 160))


def _give_back(mid: "_MidScroll", over: int) -> None:
    """(Petal, build 16 row 36) the whole pop-up scrolled a little (Acorn Toss, Clip Player, Live Captions, PNGtuber:
    48 px at 1920 x 1080), so the steps and the Preview moved and two scroll bars showed: the head and foot took more
    than MID_CHROME. The middle gives that room back and scrolls on its own instead."""
    from shiboken6 import isValid

    if over <= 0 or not isValid(mid) or mid.cap <= 240:
        return
    # (Dew, build 17 trial 2: Random Clip Player opened from its sprig shrank its middle twice, 836 to 568 to 385, while
    # from Plugins it was whole) the pop-up's own scroll counts only once the pop-up is as tall as it can be: on its
    # way there (still growing to fit), the scroll it would need is passing, and the middle keeps its room
    from sprigcast.app.card import screen_room

    window = mid.window()
    room = screen_room(window.parentWidget() or window)
    if room is not None and window.height() < min(room.height(), window.maximumHeight()) - 8:
        log.info("plugin steps: the pop-up would scroll %d px while still %d tall of %d: its middle keeps %d", over,
                 window.height(), room.height(), mid.cap)
        return
    was = mid.cap
    mid.cap = max(240, mid.cap - over)
    mid.steady = min(mid.steady, mid.cap)
    mid.updateGeometry()
    log.info("plugin steps: the pop-up would scroll %d px: its middle is %d tall, not %d", over, mid.cap, was)


def _give_back_soon(mid: "_MidScroll", outer, tries: int = 20) -> None:
    """(Dew, build 17 trials 2 and 3: Clip Player reopened from the inspector cut its middle twice in the same
    millisecond, 836 to 568 to 385, before it was on screen; the second fit measured against the first one's result)
    the scroll the pop-up would need is read once, a turn later, and only once the pop-up is on screen."""
    from PySide6.QtCore import QTimer
    from shiboken6 import isValid

    if getattr(mid, "_give_back_asked", False):
        return
    mid._give_back_asked = True

    def look(left: int = tries) -> None:
        if not (isValid(mid) and isValid(outer)):
            return
        if not mid.window().isVisible() and left > 0:  # (still being built: looked at again once it's up)
            QTimer.singleShot(50, mid, lambda: look(left - 1))
            return
        mid._give_back_asked = False
        _give_back(mid, outer.verticalScrollBar().maximum())

    QTimer.singleShot(0, mid, look)


def _mid_well(dialog, page: QWidget) -> "_MidScroll":
    """The middle pane's scroll, as tall as the screen allows (the pop-up's own scroll then never has to), holding
    its page while that's still empty."""
    from sprigcast.app.card import screen_room

    room = screen_room(dialog.parentWidget() or dialog)
    cap = max(240, (room.height() if room is not None else 900) - MID_CHROME)
    mid = _MidScroll(page, cap)
    mid.setParent(dialog.body.parentWidget())
    # (Petal spec) the middle is a darker well under its panel cards
    mid.setObjectName("midWell")  # (by name: a bare "background" reached every box inside, Thyme's dark block)
    mid.viewport().setObjectName("midWellView")
    mid.setStyleSheet(f"#midWell {{ background: {theme.BG}; border: none; }}")
    mid.viewport().setStyleSheet(f"#midWellView {{ background: {theme.BG}; }}")
    mid.fill()
    return mid


def _middle_scrolls(dialog, row: QHBoxLayout, page: QWidget, mid: "_MidScroll") -> None:
    """The middle pane in a scroll of its own: its scroll bar sits inside the pane, left of the Preview's column."""
    at, cap = row.indexOf(mid), mid.cap
    row.removeWidget(mid)
    bar = dialog._scroll.verticalScrollBar().sizeHint().width() if getattr(dialog, "_scroll", None) else 12
    least = page.minimumWidth()
    page.setMinimumWidth(max(0, least - bar))  # room for its own scroll bar when it shows
    mid.stack = getattr(dialog, "step_stack", None)
    mid.setMinimumWidth(least)
    row.insertWidget(at, mid, 1)
    dialog.mid_scroll = mid
    outer = getattr(dialog, "_scroll", None)
    if outer is not None:  # (Petal, build 16 row 36) only the middle scrolls, never the whole pop-up
        outer.verticalScrollBar().rangeChanged.connect(lambda _lo, _hi, m=mid, o=outer: _give_back_soon(m, o))
    _even_rows(page)
    _chances(dialog)
    _even_units(page)
    holder = getattr(dialog, "step_left", (None, None))[0]
    if not getattr(dialog, "preview_right", False) and holder is not None and row.indexOf(holder) >= 0:
        # (Petal 12-27) a small screen: the Steps list and the folded Preview scroll on their own too, so the head
        # and the Done foot always stay on screen and the pop-up itself never scrolls
        wide = holder.width() if holder.minimumWidth() == holder.maximumWidth() else holder.sizeHint().width()
        at = row.indexOf(holder)
        row.removeWidget(holder)
        holder.setMinimumWidth(max(120, wide - bar))  # (Petal) the bars reach the column's edge while nothing scrolls
        holder.setMaximumWidth(wide)
        side = _MidScroll(holder, cap)
        side.setFixedWidth(wide)
        side.setStyleSheet(side.styleSheet() + f" QScrollArea {{ background: {theme.PANE_FILL}; }}")
        row.insertWidget(at, side, 0)
        side.fill()
        dialog.left_scroll = side


EVEN_ROW_H = 56  # (user 12-27 "space a little more") every one-line row


def _even_rows(page: QWidget) -> None:
    """(Petal 12-27) every one-line row of the page one height (a slider row was 46, a switch row 40), so a long
    page reads in an even rhythm. A row that wraps or stacks keeps the height it needs."""
    rows = [r for r in page.findChildren(settings_parts.SetRow) if isinstance(r.layout(), QHBoxLayout)]
    plain = [r for r in rows if r.sizeHint().height() <= settings_parts.ROW_H + 8]
    if not plain:
        return
    tall = max(EVEN_ROW_H, max(r.sizeHint().height() for r in plain))
    for r in plain:  # (Petal 12-27) exactly one height, the control centred
        r.setFixedHeight(tall)


def _even_typed(page: QWidget) -> None:
    """(user 2026-12-27, typed numbers) per card, the typed number boxes one width and their units ("points",
    "Bits") one width, so the boxes stand in one straight line."""
    groups: dict[int, list] = {}
    for words in page.findChildren(QLabel, "typedUnit"):
        up = words.parentWidget()
        while up is not None and not up.property("panelCard"):
            up = up.parentWidget()
        groups.setdefault(id(up), []).append(words)
    for labels in groups.values():
        pairs = []
        for words in labels:
            line = words.parentWidget().layout()
            box = line.itemAt(0).widget() if line is not None and line.count() else None
            if box is not None:
                pairs.append((box, words))
        if len(pairs) < 2:
            continue
        for _box, words in pairs:
            words.ensurePolished()
        unit_w = max(w.fontMetrics().horizontalAdvance(w.text()) for _b, w in pairs) + 4
        box_w = max(max(b.width(), b.sizeHint().width()) for b, _w in pairs)
        for box, words in pairs:
            words.setFixedWidth(unit_w)
            box.setFixedWidth(box_w)


def _even_units(page: QWidget) -> None:
    """(Petal 12-27) the units after the slider boxes ("s", "leaves", "%") in one column as wide as the widest, so
    every number box stands in one straight line."""
    from PySide6.QtWidgets import QAbstractSpinBox, QSlider

    units, bare, seen = [], [], set()
    for box in [*page.findChildren(QSlider), *page.findChildren(QAbstractSpinBox)]:
        holder = box.parentWidget()
        line = holder.layout() if holder is not None else None
        if not isinstance(line, QHBoxLayout) or line.count() < 2:
            continue
        last = line.itemAt(line.count() - 1).widget()
        if isinstance(last, QLabel) and last is not box:
            if id(last) not in seen:
                seen.add(id(last))
                units.append(last)
        elif last is box and isinstance(box, QAbstractSpinBox) and holder.objectName() == "setRow":
            bare.append(box)  # (Thyme) a number box with no unit at all: it is padded into the column instead
    _even_typed(page)
    _even_boxes(page)
    groups: dict[int, tuple] = {}  # (user 12-27 "aligned properly") per card: "leaves" on another step doesn't
    for u, kind in [*((u, 0) for u in units), *((b, 1) for b in bare)]:
        up = u.parentWidget()
        while up is not None and not up.property("panelCard"):
            up = up.parentWidget()
        groups.setdefault(id(up), ([], []))[kind].append(u)
    page.unit_columns = []
    for units, bare in groups.values():
        shown = [u for u in units if u.text().strip()]
        if not shown:
            for u in units:  # no unit in this card: its boxes end on the right edge (hidden: no gap kept)
                u.setFixedWidth(0)
                u.hide()
            continue
        for u in shown:
            u.ensurePolished()
        for u in units:
            u.setProperty("snug", True)  # (fit_texts leaves it: one width for the card's column)
            if not u.text().strip():
                u.show()  # an empty one keeps its room, so its box stays in line
        page.unit_columns.append((units, shown, bare))
    fit_units(page)


def fit_units(page: QWidget, away: tuple = ()) -> None:
    """Each card's units as wide as the widest one you can see (Petal 12-31: "s" stopped 20 px short of the edge for a
    hidden "points" row). away: the rows hidden now by a setting, told whenever one changes (SettingsDialog._show_rows);
    a row hidden any other way (a card not open) still counts, so its unit is never cut once it shows."""
    def off(unit: QWidget) -> bool:  # a number whose switch is off (step_controls.off_switch): it refits as it's turned
        up = unit.parentWidget()
        while up is not None and up is not page and not up.property("offAtZero"):
            up = up.parentWidget()
        return up is not None and up is not page and up.isHidden()

    for units, named, bare in getattr(page, "unit_columns", ()):
        seen = [u for u in named if not off(u) and not any(row.isAncestorOf(u) for row in away)] or named
        widest = max(u.fontMetrics().horizontalAdvance(u.property("widest") or u.text()) for u in seen) + 4
        for u in units:
            u.setFixedWidth(widest)
        gap = max(u.parentWidget().layout().spacing() for u in named)
        for u in units:  # (Petal 12-31, Audio Visualizer) one gap too: a typed box's row and a slider's had 8 and 12
            u.parentWidget().layout().setSpacing(gap)
        for b in bare:
            line = b.parentWidget().layout()
            m = line.contentsMargins()
            base = b.property("unitPadBase")
            if base is None:
                base = m.right()
                b.setProperty("unitPadBase", base)
            line.setContentsMargins(m.left(), m.top(), base + widest + max(0, gap), m.bottom())


def _even_boxes(page: QWidget) -> None:
    """(Petal's drawing, Dahlia) a card's typed number boxes are one width, so both their edges stand in line."""
    from PySide6.QtWidgets import QAbstractSpinBox, QSlider

    groups: dict[int, list] = {}
    for box in page.findChildren(QAbstractSpinBox):
        holder = box.parentWidget()
        if holder is None or any(not s.isHidden() for s in holder.findChildren(QSlider)):
            continue  # (a slider's own box)
        if len(holder.findChildren(QAbstractSpinBox, options=Qt.FindChildOption.FindDirectChildrenOnly)) > 1:
            continue  # ("6 to 12 min": two on a row)
        up = holder
        while up is not None and up.objectName() not in ("setRow",):
            up = up.parentWidget()
        while up is not None and not up.property("panelCard"):
            up = up.parentWidget()
        if up is not None:
            groups.setdefault(id(up), []).append(box)
    for boxes in groups.values():
        wide = max(b.minimumWidth() or b.sizeHint().width() for b in boxes)
        for b in boxes:
            b.setFixedWidth(wide)


FOLD_BELOW = 1100  # (Petal plugins6) a screen narrower than this folds the Preview column under the Steps list
STEPS_W = 200  # (Petal spec) the slim Steps list when the Preview has its own column at the right
RIGHT_W = 218  # that column: a 190 px Preview with 14 px either side


def _preview_column(dialog, row: QHBoxLayout) -> None:
    """(user 12-27 "preview on the right, steps left settings in the middle") the column at the pop-up's right, one
    hairline from the settings: the live Preview (it comes in once the pop-up is built) and a sky Test under it."""
    from PySide6.QtWidgets import QFrame

    line = QFrame()
    line.setFixedWidth(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    side = QWidget()
    side.setObjectName("previewSide")
    side.setStyleSheet("#previewSide { background: transparent; }")
    side.setFixedWidth(getattr(dialog, "right_w", RIGHT_W))
    box = QVBoxLayout(side)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(0)
    box.addStretch(1)
    row.addWidget(line)
    row.addWidget(side, 0, Qt.AlignmentFlag.AlignTop)
    dialog.preview_side = (side, box, line)

    class _Right:
        def insertWidget(self, _index: int, widget: QWidget) -> None:  # noqa: N802 (QBoxLayout's name)
            box.insertWidget(0, widget)

    dialog.preview_home = _Right()
    dialog.preview_across = lambda frame, _view, _shape: box.insertWidget(0, frame)


FRAME_HOOKS: dict = {}  # set by the Plugins window round opening a plugin's pop-up: {"on": bool, "switch": fn(on),
#                         "remove": fn()}, so the frame's head has the card's On switch and trash


def frame_head(dialog, icon: str) -> None:
    """(Petal plugins6) the head bar: the plugin's line icon before its name; from its card in Tools > Plugins its
    On switch and a red trash; the red round × at the far right, which leaves without keeping anything."""
    from sprigcast.app.menu_look import line_mark

    head = getattr(dialog, "_head", None)
    line = head.layout() if head is not None else None
    if line is None:
        return
    # (Petal spec) a 48 px tinted head: an 18 px line icon, the name at 15 px, then On, trash and the close disc
    head.setStyleSheet(f"#popHead {{ background: {theme.PANE_TITLE}; border: none;"
                       f" border-bottom: 1px solid {theme.PANE_LINE};"
                       " border-top-left-radius: 17px; border-top-right-radius: 17px; }")
    head.setFixedHeight(48)
    line.setContentsMargins(16, 0, 12, 0)
    heading = getattr(dialog, "heading", None)
    if heading is not None:
        heading.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800;"
                              " background: transparent;")
    mark = QLabel()
    mark.setFixedSize(20, 20)
    line_mark(mark, icon, 18, theme.TEXT_BRIGHT)
    mark.setStyleSheet("background: transparent;")
    line.insertWidget(0, mark)
    hooks = dict(FRAME_HOOKS)
    if "remove" in hooks:
        from PySide6.QtCore import QTimer

        trash = QPushButton(tt("Remove"))  # (Dew, build 18: a bin with no words, right beside the On switch)
        trash.setObjectName("frameTrash")
        trash.setToolTip(tr("Remove Plugin"))
        trash.setAccessibleName(tr("Remove Plugin"))
        trash.setCursor(Qt.CursorShape.PointingHandCursor)
        trash.setAutoDefault(False)
        trash.setStyleSheet(theme.CLEAR_LINE.replace("QPushButton", "QPushButton#frameTrash"))
        remove = hooks["remove"]
        trash.clicked.connect(lambda _=False: (dialog.reject(), QTimer.singleShot(0, remove)))
        line.addWidget(trash)
        if "switch" in hooks:
            line.addSpacing(theme.CLEAR_GAP - max(0, line.spacing()))
        dialog.frame_trash = trash
    # (user 12-27) the On switch at the far right, where the × was (Cancel in the foot closes now)
    if "switch" in hooks:
        from sprigcast.app.live_stage import Switch

        words = QLabel(tt("On||state"))
        words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;")
        line.addWidget(words)
        switch = Switch()
        switch.setChecked(bool(hooks.get("on")))
        switch.setCursor(Qt.CursorShape.PointingHandCursor)
        switch.setAccessibleName(tt("On||state"))
        if not hasattr(getattr(dialog, "_cls", None), "load_settings"):  # (a tool, Discord, shows nothing there)
            switch.setToolTip(tr("Shows on stream"))
        switch.toggled.connect(hooks["switch"])
        line.addWidget(switch)
        dialog.frame_switch = switch


def linked_keys(dialog, cls: type, keys: list[str], made: dict) -> list[str]:
    """What ties the plugin to the platforms and devices, in the pop-up's order: the rewards it picks, its camera, and
    any the plugin names in `link_keys` (Critter Faces: the camera only). (user 12-27 "Sprig only") never the blooms
    it shows in: a plugin is placed by adding its sprig to the blooms you want, so a plugin with no reward or camera
    has no Linked To panel."""
    own = set(getattr(cls, "link_keys", None) or ())
    picks = set(getattr(dialog, "reward_picks", None) or ())
    cams = set(getattr(dialog, "camera_keys", None) or ())
    linked = [k for k in keys if k in own or k in picks or k in cams]
    # (Petal 12-27) Linked To sits on Quick Start only for one or two links the plugin needs to run; more (Critter
    # Catch's six basket rewards) stay in the step the plugin lists them in
    # (a Kick pick left out until Kick is signed in counts too, so nothing changes step when it is)
    away = set(getattr(cls, "reward_picks", None) or ()) - picks
    return linked if len(linked) + len(away) <= 2 else []


def _linked_bar(words: str) -> QLabel:
    """A small muted heading inside step 1's panel (Linked To, then the step's own Settings)."""
    bar = QLabel(words)
    bar.setObjectName("linkedBar")
    bar.setStyleSheet(f"#linkedBar {{ color: {theme.LABEL}; font-weight: 800; font-size: 12px; padding: 6px 2px 2px 2px;"
                      " background: transparent; }")
    return bar


def place_test(dialog) -> None:
    """(Petal plugins6) the Preview's play menu becomes a sky Test under the picture, as wide as it: a pick plays
    that event in the Preview with made-up data (nothing reaches a platform or chat)."""
    small = getattr(dialog, "simulate_button", None)
    view = getattr(dialog, "preview", None)
    if view is None or getattr(dialog, "test_button", None) is not None:
        return
    from sprigcast.app import icons

    test = QPushButton(tt("Test"))
    test.setObjectName("previewTest")
    test.setIcon(icons.icon("pack:play", "#081a33", 14))
    test.setStyleSheet(theme.button_style(14, "6px 14px") + theme.APPLY_COLORS)
    test.setCursor(Qt.CursorShape.PointingHandCursor)
    test.setAutoDefault(False)
    sims = list(getattr(small, "sims", None) or [])
    test.setToolTip(tr("Play it in the Preview with made-up data. Nothing is sent anywhere."))
    test.sims = sims

    def played(_action=None) -> None:
        from sprigcast.app.source_preview import SIMULATE_S

        # (a menu says a pick was made before the pick itself is told: what plays is known a moment later)
        # (row 38) with the Larger Preview open, the pick plays there
        QTimer.singleShot(0, view, lambda: (getattr(dialog, "big_preview", None) or view).play(
            getattr(view.fetch, "seconds", lambda: SIMULATE_S)()))
    grab = view.fetch
    if alerts_page.of(dialog) is not None:  # the open alert, as it's set now
        test.clicked.connect(lambda _=False: alerts_page.of(dialog).test())
    elif len(sims) > 1:  # several events (by platform): pick one
        test.setMenu(small.sim_menu)
        small.sim_menu.triggered.connect(played)
    elif sims and hasattr(grab, "simulate"):  # one event: Test plays it (or the opened card), no menu
        test.clicked.connect(lambda _=False: (grab.simulate(getattr(grab, "focus", None) or sims[0][0]), played()))
    else:  # no platform event: Test plays the card coming in as it does on stream
        test.clicked.connect(lambda _=False: played())
    if small is not None:
        small.hide()
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    lay = QHBoxLayout(holder)
    lay.setContentsMargins(16, 12, 16, 16)
    lay.addStretch(1)  # (Petal plugins9) a compact pill, centred under the picture
    lay.addWidget(test)
    lay.addStretch(1)
    parts = getattr(dialog, "preview_side", None)
    frame = dialog.preview.parentWidget() if getattr(dialog, "preview", None) is not None else None
    if parts is not None:
        parts[1].insertWidget(1, holder)
        if frame is not None and getattr(frame, "flat_title", None) is not None:
            # (Petal spec) no "Preview" bar: the column starts straight with the picture, Test centred under it
            frame.flat_title.hide()
            row_ = getattr(frame, "flat_row", None)
            if row_ is not None and frame.layout() is not None:
                frame.layout().removeItem(row_)
            box = frame.layout()
            if box is not None:
                for i in range(box.count()):
                    if box.itemAt(i).spacerItem() is not None:
                        box.itemAt(i).spacerItem().changeSize(0, 0)
                        break
                box.setContentsMargins(14, 14, 14, 0)
        lay.setContentsMargins(14, 12, 14, 14)
    elif frame is not None and getattr(frame, "flat_title", None) is not None:
        # (Petal) folded under the Steps list: Test rides at the right end of the Preview's bar, never cut
        row_ = getattr(frame, "flat_row", None)
        box = frame.layout()
        if row_ is None and box is not None:
            at = box.indexOf(frame.flat_title)
            box.removeWidget(frame.flat_title)
            row_ = QHBoxLayout()
            row_.setContentsMargins(0, 0, 0, 0)
            row_.addWidget(frame.flat_title, 1)
            box.insertLayout(max(0, at), row_)
            frame.flat_row = row_
        lay.setContentsMargins(0, 0, 0, 0)
        lay.takeAt(lay.count() - 1)  # (the stretches: the pill sits at the bar's right end)
        lay.takeAt(0)
        row_.addWidget(holder)
    elif frame is not None and frame.parentWidget() is not None and frame.parentWidget().layout() is not None:
        outer = frame.parentWidget().layout()  # folded: Test under the Preview, under the Steps list
        outer.insertWidget(outer.indexOf(frame) + 1, holder)
    dialog.test_button = test


def _preview_under_steps(dialog, left: QVBoxLayout) -> None:
    """(One Bar) the Steps bar heads the left column, level with the step's title; the Preview (which comes in
    once the pop-up is built) goes under the list."""
    steps = next((left.itemAt(i).widget() for i in range(left.count())
                  if left.itemAt(i).widget() is not None and left.itemAt(i).widget().objectName() == "sectionCard"), None)
    if steps is None:
        return

    class _AfterSteps:
        def insertWidget(self, _index: int, widget: QWidget) -> None:  # noqa: N802 (QBoxLayout's name)
            left.insertWidget(left.indexOf(steps) + 1, widget)

    dialog.preview_home = _AfterSteps()
    dialog.preview_across = lambda frame, _view, _shape: dialog.preview_home.insertWidget(0, frame)


FLAT_BAR_H = 44  # every title bar in the pop-up, left and right (user 12-27: Steps' bar and the step's didn't line up)
FLAT_TITLE_H = 26  # a bar's words (or a step's number) this tall, 9 px from its top


def _even_bars(*roots: QWidget) -> None:
    """The Preview, Steps and each step's title bars one height, so bars side by side line up edge for edge."""
    from PySide6.QtWidgets import QFrame

    from sprigcast.app.card import SECTION_NAME

    for root in roots:
        for frame in root.findChildren(QFrame, SECTION_NAME):
            title = getattr(frame, "flat_title", None)
            if title is None:
                continue
            title.setMinimumHeight(FLAT_TITLE_H)
            frame.setProperty("flatBarH", FLAT_BAR_H)


STEPS_SIDE_CHROME = 140 + 232 + 40  # the pop-up's title and foot, the Preview card, the Steps bar


def _fit_step_lines(dialog) -> None:
    """(Dew, 0.7 build 5 PC, 1083x644: Critter Catch's More was half cut at the foot of the Steps list) on a short
    screen the step lines are as tall as leaves room for all of them under the Preview, never under 26 px."""
    from sprigcast.app.card import screen_room

    lines = getattr(dialog, "step_lines", [])
    room = screen_room(dialog.parentWidget() or dialog)
    if not lines or room is None:
        return
    each = (room.height() - STEPS_SIDE_CHROME) // len(lines)
    if each >= STEP_LINE_H + 2:
        return
    tall = max(26, each)
    box = lines[0][0].parentWidget().layout() if lines[0][0].parentWidget() is not None else None
    if box is not None:
        box.setSpacing(0)  # the lines meet, as the flat list's rows do
    for line, _tick, _frame in lines:
        line.setStyleSheet(line.styleSheet().replace(f"min-height: {STEP_LINE_H}px;", f"min-height: {tall}px;"))
        line.layout().setContentsMargins(8, 1, 8, 1)
        line.setMinimumHeight(tall)


def _shut_panel(panel: QWidget, head: QHBoxLayout, rows: QWidget) -> None:
    """(Petal 12-27, `step_shut`: first keys of step_bars panels) a panel that starts folded shut: its bar alone, a
    chevron at the bar's right opens it (Wheel's "Each Sound", nine volume rows)."""
    from sprigcast.app import icons
    from sprigcast.app.event_list import _arrow

    fold = _arrow("chevron-down", tr("Show"))
    head.addWidget(fold)
    box = panel.layout()

    def shown(on: bool) -> None:
        rows.setVisible(on)
        fold.setIcon(icons.icon("chevron-up" if on else "chevron-down", theme.LABEL, 14))
        fold.setToolTip(tr("Hide") if on else tr("Show"))
        fold.setAccessibleName(fold.toolTip())
        if box is not None:
            m = box.contentsMargins()
            box.setContentsMargins(m.left(), m.top(), m.right(), 8 if on else 0)
    fold.setCheckable(True)
    fold.toggled.connect(shown)
    rows.setVisible(False)
    panel.shut_fold = fold


def _next_panel(dialog, column: QVBoxLayout, frame: QWidget, title: str, key: str = "") -> QVBoxLayout:
    """(Petal 12-27) `step_bars = {first key: "Panel Name"}`: a long step goes on as another panel under its own, its
    tinted bar edge to edge like every panel's, 12 px between. Returns the new panel's rows layout."""
    held = QWidget()
    held.setStyleSheet("background: transparent;")
    wrap = QVBoxLayout(held)
    wrap.setContentsMargins(0, LINKED_GAP, 0, 0)
    panel, box, head = _step_card(None, title)
    if getattr(dialog, "_flat", False):
        from sprigcast.app.card import flatten_section

        panel.setProperty("flatDone", True)
        flatten_section(panel)
    wrap.addWidget(panel)
    held.panel = panel
    rows = QWidget()
    inner = QVBoxLayout(rows)
    inner.setContentsMargins(0, 0, 0, 0)
    inner.setSpacing(settings_parts.ROW_GAP)
    box.addWidget(rows)
    if (key and key in (getattr(dialog._cls, "step_shut", None) or ())) or \
            title in (getattr(dialog._cls, "step_folds", None) or ()):  # (by first key, or by the panel's name)
        _shut_panel(panel, head, rows)
    panels = dialog.__dict__.setdefault("step_panels", {}).setdefault(frame, [])
    after = panels[-1] if panels else frame
    above = after.panel if panels else frame  # the panel over this one
    if above is not None and above.layout() is not None:  # (as Linked To) its foot small: the 12 px is the gap
        m = above.layout().contentsMargins()
        above.layout().setContentsMargins(m.left(), m.top(), m.right(), 4)
    column.insertWidget(column.indexOf(after) + 1, held)
    panels.append(held)
    return inner


PAIR_W = 236  # each box of a pair, both the same: a reward's whole name, in most (Dew, build 18)


def _two(left: QWidget, right: QWidget) -> QWidget:
    both = QWidget()
    both.setStyleSheet("background: transparent;")
    line = QHBoxLayout(both)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(8)
    for one in (left, right):
        one.setFixedWidth(PAIR_W)
        one.setProperty("snug", True)  # (a long reward name ends in "…", so the two columns stay in line)
        line.addWidget(one)
    return both


def _pair_heads(cls: type) -> QWidget:
    """The names over a pair_rows list's two columns (`pair_heads`)."""
    names = []
    for words in getattr(cls, "pair_heads", ("", "")):
        name = QLabel(tt(words))
        name.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        names.append(name)
    head = QWidget()
    head.setStyleSheet("background: transparent;")
    line = QHBoxLayout(head)
    line.setContentsMargins(2, 6, 2, 0)
    line.addStretch(1)
    line.addWidget(_two(*names))
    return head


def _pair_row(dialog, key: str, other: str, made: dict[str, QWidget]) -> QWidget:
    """(Petal 2026-12-30, First Five) `pair_rows = {key: other}`: two picks of the same thing side by side on one line,
    rather than two long lists."""
    from PySide6.QtWidgets import QComboBox

    for box, column in zip((made[key], made[other]), getattr(dialog._cls, "pair_heads", ("", ""))):
        box.setMinimumContentsLength(4)
        box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        box.setAccessibleName(f"{dialog._name(key)}, {tt(column)}")
    row = settings_parts.SetRow(dialog._name(key), _two(made[key], made[other]), beside=True)
    dialog.rows[key] = dialog.rows[other] = row
    return row


def _row(dialog, key: str, widget: QWidget, label, home: QWidget | None = None) -> QWidget:
    """One setting's row. home: where it goes, so it's made there and its boxes are styled once, not once more when
    the whole row moves in."""
    from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit

    dialog.breathe()
    if getattr(widget, "own_row", False):  # a list of rows: the whole width, no name beside it (Petal's spec)
        dialog.rows[key] = widget
        return widget
    if key == "folder" or key.endswith("_folder"):  # (Petal 12-27) one plain "Choose a Folder", as Choose a File
        widget = event_list.choose_file(key, widget) or widget
    unit = (getattr(dialog._cls, "units", None) or {}).get(key) or ("%" if key == "text_scale" else None)
    if unit is None and isinstance(widget, QAbstractSpinBox):
        from sprigcast.app.settings_dialog import _label_unit

        unit = _label_unit(key)  # (Petal 12-31) the shared one: Sound Level's "%"
    if unit and key not in dialog.ranges:  # units outside the box (user 2026-12-03)
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(widget)
        words = QLabel(tr(unit))  # (as a slider's unit: "points", "s", in the same ink)
        words.setObjectName("typedUnit")  # (_even_units: a card's typed boxes and units in one column)
        shown_css = f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 700; background: transparent;"
        words.setStyleSheet(shown_css)
        line.addWidget(words)
        if key in (getattr(dialog._cls, "zero_words", None) or {}) and hasattr(widget, "valueChanged"):
            gone_css = shown_css.replace(f"color: {theme.TEXT_BRIGHT};", "color: transparent;")  # "Off", not "Off points"
            widget.valueChanged.connect(lambda v, w=words: w.setStyleSheet(gone_css if v == 0 else shown_css))
            words.setStyleSheet(gone_css if widget.value() == 0 else shown_css)
        widget = holder
    elif key in (getattr(dialog._cls, "tables", None) or {}):
        widget = _Wide(widget, grow=True)
    elif hasattr(widget, "pick_value"):  # Shows In: its name says what's picked, the Pick Blooms button at the right
        pass
    elif isinstance(widget, QLineEdit) and key not in (getattr(dialog._cls, "long_text", None) or ()):
        widget.setFixedWidth(SHORT_TEXT_W)  # (Petal 12-27) a short words box beside its name, as the other rows
    elif isinstance(widget, (QLineEdit, QPlainTextEdit)):
        widget = _Wide(widget, grow=True)  # words get the card's whole width, under the name (Petal 12-27)
    elif isinstance(widget, QComboBox):
        # (Petal) a pick shows whole ("Everything on Stream", "Finds a Break or BRB bloom"), up to a sensible width
        words = [widget.itemText(i) for i in range(widget.count())]
        if widget.isEditable() and widget.lineEdit() is not None:
            words.append(widget.lineEdit().placeholderText())
        longest = max((len(w) for w in words), default=0)
        widget.setMinimumContentsLength(min(26, max(widget.minimumContentsLength(), longest)))
        if key in (getattr(dialog, "reward_picks", None) or ()):  # as a bloom pick: a long name ends in "…"
            widget.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            widget.setProperty("snug", True)
        if key in (getattr(dialog._cls, "bloom_keys", None) or ()) or key in (getattr(dialog, "reward_picks", None) or ()):
            # (Petal 12-27) a bloom pick stands beside its
            while widget.sizeHint().width() > settings_parts.BESIDE and widget.minimumContentsLength() > 8:  # name
                widget.setMinimumContentsLength(widget.minimumContentsLength() - 1)
            widget.setMinimumWidth(settings_parts.BESIDE)
    name = getattr(widget, "name", None) if hasattr(widget, "pick_value") else None
    lead = (getattr(dialog._cls, "joined", None) or {}).get(key)
    if lead:  # a row of pills goes by its own name; the switches in it keep theirs
        name = tt(lead[0])
    row = settings_parts.SetRow(name or dialog._name(key), widget, parent=home)  # the plugin's own name for it, Title Case
    if not lead:  # one place's logo doesn't stand for the whole row
        _logo(row, key, dialog._cls)
    if key in (getattr(dialog._cls, "quiet_names", None) or ()):  # (Petal 12-30) the card's own name says it: the
        row.label.setVisible(False)  # name is for screen readers only (SetRow gives the control it)
    hint = (getattr(dialog._cls, "hints", None) or {}).get(key)
    if hint:  # (Petal 12-27, the cleared drawing has no hint lines) a hint is the row's tooltip only
        row.setToolTip(tr(hint))
        row.label.setToolTip(tr(hint))
    if key in (getattr(dialog._cls, "off_at_zero", None) or {}):
        from sprigcast.app import step_controls

        row = step_controls.off_switch(dialog, key, row)
    dialog.rows[key] = row
    if key in (getattr(dialog, "notes", None) or {}):  # `notes`: a small line under the row, words from fn(values)
        holder = QWidget()
        stack = QVBoxLayout(holder)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(2)
        stack.addWidget(row)
        note = QLabel()
        action = (getattr(dialog._cls, "note_buttons", None) or {}).get(key)
        note.setWordWrap(not action)
        note.setContentsMargins(14, 0, 0 if action else 12, 0)
        note.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; background: transparent;")
        note.setVisible(False)
        beside = getattr(widget, "choose", None) if action else None
        if beside is not None:  # (Petal 12-27, Critter Memes) a folder's Open on its own row, a slate button
            button = _note_button(dialog, key, *action)  # beside Choose a Folder; the note keeps its own line
            button.setStyleSheet(theme.button_style(14, "6px 14px"))
            button.setMinimumHeight(beside.sizeHint().height())
            button.setMaximumHeight(16777215)
            widget.layout().addWidget(button)
            note.setWordWrap(True)
            note.setContentsMargins(14, 0, 12, 0)
            stack.addWidget(note)
        elif action:  # (Petal) a green button beside the line: {key: (word, tooltip, fn(dialog), shown(values))}
            # (Petal 12-31) a row like the others: the words at the left edge, the button at the right one
            note.setContentsMargins(0, 0, 0, 0)
            stack.addWidget(settings_parts.SetRow(note, _note_button(dialog, key, *action)))
        else:
            stack.addWidget(note)
        dialog.note_labels[key] = note
        dialog.rows[key] = holder
        return holder
    return row


def _restyle(widget: QWidget) -> None:
    """Styled again by its new name: a box renamed once it's in the pop-up keeps the look of its old name."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def _group_row(dialog, lead: str, under: list[str], made: dict[str, QWidget], label, into=None) -> QWidget:
    """`row_groups` {lead: (key, ...)} (Petal 2026-12-23, Acorn Toss): one raised row per thing: the lead's name and
    switch on top, its other boxes under it on plain lines. Each line is still the pop-up's own row, so shows_when
    and greys_when work on it as before; the whole row follows the lead's shows_when."""
    from PySide6.QtWidgets import QFrame

    group = QFrame()
    group.setObjectName("setRow")
    box = QVBoxLayout(group)
    box.setContentsMargins(0, 0, 0, 4)
    box.setSpacing(0)
    if into is not None:  # in its place before its lines come: each line is styled once (Dew, 0.7 build 5)
        into.addWidget(group)
    for key in (lead, *under):
        line = _row(dialog, key, made[key], label)
        short = (getattr(dialog._cls, "row_labels", None) or {}).get(key)  # under its heading: "Paid With"
        for row in (line, *line.findChildren(QFrame, "setRow")):
            if row.objectName() == "setRow":
                row.setObjectName("setSubRow")  # no edge of its own: the group's raised row holds it
                if short and isinstance(getattr(row, "label", None), QLabel):
                    row.label.setText(tt(short))
        box.addWidget(line)  # named first: the style sheet styles it by its name as it comes in
    dialog.rows[lead] = group
    return group


GRID_LEAST = 6  # a step with this many of the same thing shows them as one grid (Petal pc-08 rule A)
GRID_ACROSS = 4


GRID_GAP = 8  # between the cards of a step's things


class _Cell(QPushButton):
    """One thing in the grid: its name and its price (or "Off"), a small card; the picked one is ringed."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("thingCell")
        line = QHBoxLayout(self)
        line.setContentsMargins(10, 6, 10, 6)
        line.setSpacing(6)
        self.name = QLabel(name)
        self.name.setWordWrap(True)  # names are never cut
        self.value = QLabel()
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        for label in (self.name, self.value):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        line.addWidget(self.name, 1)
        line.addWidget(self.value, 0)
        self.setMinimumHeight(36)
        from PySide6.QtWidgets import QSizePolicy

        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)  # fills its row: lines meet

    def sizeHint(self):  # noqa: N802 (Qt's name)
        hint = self.layout().sizeHint()
        hint.setHeight(max(hint.height(), self.minimumHeight()))  # a two-line name's row (fit_across)
        return hint

    def minimumSizeHint(self):  # noqa: N802
        hint = self.layout().minimumSize()
        hint.setHeight(max(hint.height(), self.minimumHeight()))
        return hint

    def show_value(self, text: str, on: bool) -> None:
        if (text, on) == getattr(self, "_said", None):  # asked on every change in the pop-up: only a new one is drawn
            return
        self._said = (text, on)
        self.value.setText(text.split(" ")[0] if on else text)  # (Petal's drawing) the number; its words in the tip
        self.setToolTip(f"{self.name.text()}: {text}" if text else self.name.text())
        colour = theme.TEXT_BRIGHT if on else theme.MUTED
        self.name.setStyleSheet(f"color: {colour}; font-weight: 700; background: transparent;")
        self.value.setStyleSheet(f"color: {theme.LABEL if on else theme.MUTED}; background: transparent;")


def chance_words(weights: list[float]) -> list[str]:
    """Each weight's part of them all: "55%", "<1%" for a small one that still can come, "0%" for none.
    All at 0 says nothing: the game then picks any of them."""
    total = sum(weights)
    if total <= 0:
        return [""] * len(weights)
    out = []
    for w in weights:
        part = 100.0 * w / total
        out.append("<1%" if 0 < part < 1 else f"{min(99, round(part)) if 99 < part < 100 else round(part)}%")
    return out


def _chances(dialog) -> None:
    """(Petal 12-31) `chances = {key: the switch it needs, or ""}`: weights that needn't add up to 100. After each box,
    in its unit's place, the real chance it gives, as it's typed; one whose switch is off counts for nothing."""
    spec = dict(getattr(dialog._cls, "chances", None) or {})
    boxes = {k: dialog.fields[k] for k in spec if k in dialog.fields}
    words = {k: _unit_of(b) for k, b in boxes.items()}
    if not boxes or any(w is None for w in words.values()):
        return
    switches = {k: dialog.fields.get(s) for k, s in spec.items() if s}

    def say(*_args) -> None:
        weights = [0.0 if switches.get(k) is not None and not switches[k].isChecked() else float(b.value())
                   for k, b in boxes.items()]
        for w, line in zip(words.values(), chance_words(weights)):
            w.setText(line)

    for w in words.values():
        w.setProperty("widest", "100%")
        w.setToolTip(tt("Chance"))
    _head_over(next(iter(words.values())), tt("Chance"))
    log.info("%s settings: weights %s give chances %s", dialog._cls.kind, [b.value() for b in boxes.values()],
             chance_words([0.0 if switches.get(k) is not None and not switches[k].isChecked() else float(b.value())
                           for k, b in boxes.items()]))
    for part in (*boxes.values(), *(s for s in switches.values() if s is not None)):
        (part.toggled if hasattr(part, "toggled") else part.valueChanged).connect(say)
    say()


def _head_over(part: QWidget, words: str) -> None:
    """A column's name at the right end of its panel's bar, over the column."""
    card = part.parentWidget()
    while card is not None and getattr(card, "flat_title", None) is None:
        card = card.parentWidget()
    box = card.layout() if card is not None else None
    if box is None:
        return
    line, at = getattr(card, "flat_row", None), box.indexOf(card.flat_title)
    if line is None and at < 0:
        return
    if line is None:
        box.removeWidget(card.flat_title)
        line = card.flat_row = QHBoxLayout()
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(card.flat_title, 1)
        box.insertLayout(at, line)
    name = QLabel(words)
    name.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; font-weight: 700; background: transparent;")
    line.addWidget(name)


def _unit_of(box: QWidget) -> QLabel | None:
    """The unit after a slider's number box ("%", or the room kept for one)."""
    line = box.parentWidget().layout() if box.parentWidget() is not None else None
    last = line.itemAt(line.count() - 1).widget() if line is not None and line.count() > 1 else None
    return last if isinstance(last, QLabel) else None


def _as_built(dialog, part: QWidget, like: QWidget) -> None:
    """Rows made after the pop-up was: what it does to every row once they're all in, sized as `like`'s."""
    from PySide6.QtWidgets import QAbstractSpinBox, QFrame, QSlider

    from sprigcast.app.settings_dialog import _bold_combos

    if hasattr(dialog, "name_fields"):  # (a step made later: its number boxes get names too)
        dialog.name_fields()
    for row in part.findChildren(QFrame, "setRow"):
        if row.styleSheet():  # (PANEL_ROWS, for a row with a style of its own)
            row.setStyleSheet(row.styleSheet() + " QFrame#setRow { border: none; background: transparent; }")
    _bold_combos(part)
    fresh = [b for b in part.findChildren(QAbstractSpinBox) if b in dialog._slider_boxes]
    dialog._slider_boxes = [b for b in dialog._slider_boxes if b not in fresh]  # settled here, as _snug_boxes does
    wide = [b.width() for b in like.findChildren(QAbstractSpinBox) if b.property("snug")]
    units = [u for u in (_unit_of(b) for b in like.findChildren(QAbstractSpinBox)) if u is not None]
    for box in fresh:
        if wide:
            freed = max(0, box.width() - wide[0])
            box.setProperty("snug", True)
            box.setFixedWidth(wide[0])
            for slider in box.parentWidget().findChildren(QSlider):
                slider.setMinimumWidth(slider.sizeHint().width() + freed)
        unit = _unit_of(box)
        if unit is not None and units:
            unit.setFixedWidth(units[0].maximumWidth())
    tall = [r.height() for r in like.findChildren(settings_parts.SetRow) if r.minimumHeight() == r.maximumHeight()]
    for row in part.findChildren(settings_parts.SetRow):
        if tall and isinstance(row.layout(), QHBoxLayout) and row.sizeHint().height() <= settings_parts.ROW_H + 8:
            row.setFixedHeight(tall[0])


def _thing_grid(dialog, leads: list[str], groups: dict, made: dict[str, QWidget], label, head, into=None,
                under=None, named: QLabel | None = None) -> QWidget:
    """(Petal pc-08 rule A, user 12-25 "so that we dont have a long scrolling issue") every thing of a step as a small
    card (name and price, or "Off"); in the panel `under` them ONE set of rows edits the picked thing. The other
    things' rows are made the same way and kept hidden, so saving, shows_when and greys_when work as before."""
    from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QButtonGroup, QComboBox, QFrame, QGridLayout

    holder = QWidget()
    box = QVBoxLayout(holder)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(0)
    sheet = QFrame()
    sheet.setObjectName("thingGrid")
    grid = QGridLayout(sheet)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(GRID_GAP)
    look = (
        f"QPushButton#thingCell {{ background: {theme.RAISED}; border: 1px solid {theme.EDGE_STRONG};"
        f" border-radius: 10px; text-align: left; padding: 0; }}"
        f" QPushButton#thingCell:hover, QPushButton#thingCell:focus {{ border-color: {theme.MUTED}; }}"
        f" QPushButton#thingCell:checked {{ border: 2px solid {theme.ACCENT}; }}"
        f" QFrame#thingGrid {{ background: transparent; border: none; }}")
    sheet.setStyleSheet(look)
    # (Dew, 0.7 build 5: Acorn Toss froze the window 4 s) the grid and its boxes go in empty, so each row is styled
    # once as it comes in, not again with everything around it when the filled grid is put in its card
    if into is not None:
        into.addWidget(holder)
    box.addSpacing(6)
    box.addWidget(sheet)
    editing = under if under is not None else box
    picks = QButtonGroup(holder)
    picks.setExclusive(True)
    cells: dict[str, _Cell] = {}
    editors: dict[str, QWidget] = {}
    later = getattr(dialog, "grid_later", {})

    def fill(lead: str) -> None:
        """The thing's own rows, into its box."""
        rows = _group_row(dialog, lead, [k for k in groups[lead] if k in made], made, label,
                          into=editors[lead].layout())
        first = rows.layout().itemAt(0).widget() if rows.layout().count() else None
        if first is not None and named is not None:  # (the panel says its name: its switch needs no name again)
            for words in first.findChildren(QLabel):
                if words.text() == dialog._name(lead) and isinstance(dialog.fields.get(lead), QAbstractButton):
                    words.setText(tt("Viewers Can Use It"))
        rows.setObjectName("thingRows")
        _restyle(rows)

    def fill_later(lead: str) -> None:
        """A thing picked (or one of its boxes asked for) for the first time: its rows, as the first thing's look."""
        waiting = dialog._lazy_values
        for key in later[lead]:
            made[key] = dialog._field(key, dialog.defaults[key], waiting[key])
        fill(lead)
        if getattr(dialog, "ok", None) is not None:  # the pop-up is whole: what it did to every row once it was
            _as_built(dialog, editors[lead], editors[leads[0]])
        wire(lead)
        dialog._show_rows()

    for n, lead in enumerate(leads):
        cell = _Cell(dialog._name(lead))
        cells[lead] = cell
        picks.addButton(cell, n)
        wrap = QWidget()  # its own box: shows_when shows and hides the rows inside, the grid picks the box
        wrap_box = QVBoxLayout(wrap)
        wrap_box.setContentsMargins(0, 0, 0, 0)
        wrap_box.setSpacing(0)
        editing.addWidget(wrap)
        wrap.setVisible(n == 0)
        editors[lead] = wrap
        if lead in later:
            name = f"thing:{lead}"
            dialog._unbuilt[name] = lambda lead=lead: fill_later(lead)
            dialog._planned[name] = later[lead]
            dialog._card_of_key.update(dict.fromkeys(later[lead], name))
        else:
            fill(lead)

    def lines_in(cell: "_Cell", room: int) -> int:
        """How many lines the name takes in `room` px, wrapping between words (0: a word doesn't fit)."""
        metrics = cell.name.fontMetrics()
        lines, run = 1, 0
        for word in cell.name.text().split():
            w = metrics.horizontalAdvance(word)
            if w > room:
                return 0
            if run and run + metrics.horizontalAdvance(" ") + w > room:
                lines, run = lines + 1, w
            else:
                run = run + (metrics.horizontalAdvance(" ") if run else 0) + w
        return lines

    def fit_across(width: int) -> None:
        """As many across as keep every name and price whole (names are never cut: a long one takes two lines,
        as in Spanish and French), at most four."""
        value = max(c.value.fontMetrics().horizontalAdvance("2500") for c in cells.values())
        across, tall = 2, {}
        for tries in range(GRID_ACROSS, 1, -1):
            room = width // tries - 32 - GRID_GAP - value
            got = {lead: lines_in(c, room) for lead, c in cells.items()}
            if all(0 < n <= 2 for n in got.values()):
                across, tall = tries, got
                break
        else:
            room = width // 2 - 32 - GRID_GAP - value
            tall = {lead: max(1, lines_in(c, room)) for lead, c in cells.items()}
        # (Petal 12-27) every row one height, none stretched to fill: two lines' height for all when any name
        # needs two (the app's button style sets a min-height, so it goes in each cell's style)
        two = any(n > 1 for n in tall.values())
        for lead, cell in cells.items():
            cell.setStyleSheet(f"QPushButton#thingCell {{ min-height: {40 if two else 18}px; }}")
            cell.setFixedHeight(48 if two else 38)
        for n, lead in enumerate(leads):
            grid.removeWidget(cells[lead])
        for n, lead in enumerate(leads):
            grid.addWidget(cells[lead], n // across, n % across)
        for col in range(GRID_ACROSS):
            grid.setColumnStretch(col, 1 if col < across else 0)
            grid.setColumnMinimumWidth(col, width // across - GRID_GAP if col < across else 0)  # even columns

    holder.setObjectName("thingHolder")
    holder.fit_across = fit_across
    count = QLabel()
    count.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
    if head is not None:
        head.addWidget(count)

    def waiting_value(lead: str) -> tuple[str, bool]:
        """`value_of` for a thing whose rows aren't made yet, from its settings."""
        waiting = dialog._lazy_values
        if isinstance(waiting[lead], bool) and not waiting[lead]:
            return tt("Off"), False
        for key in later[lead][1:]:
            rule = dialog.shows_when.get(key)
            if rule is not None and not settings_parts.rule_met(rule, lambda k: waiting[k] if k in waiting else dialog._value_of(k)):
                continue
            spec = dialog.ranges.get(key) or ()
            options = dialog.choices.get(key)
            if options is not None:
                words = next((tt(str(name)) for data, name in options if data == waiting[key]), "")
                if any(c.isdigit() for c in words):
                    return words, True
            elif isinstance(waiting[key], int) and not isinstance(waiting[key], bool) and spec and spec[3] != "%":
                from sprigcast.app.settings_dialog import takes_commas

                here = QLocale()  # (as its box will write it: with_commas)
                none = QLocale.NumberOption.OmitGroupSeparator
                here.setNumberOptions(here.numberOptions() & ~none if takes_commas(spec[1], spec[3]) else none)
                return here.toString(waiting[key]), True
        return "", True

    def value_of(lead: str) -> tuple[str, bool]:
        if f"thing:{lead}" in getattr(dialog, "_unbuilt", {}) and lead in dialog._lazy_values:
            return waiting_value(lead)
        switch = dialog.fields.get(lead, made.get(lead))
        on = switch.isChecked() if isinstance(switch, QAbstractButton) else True
        if not on:
            return tt("Off"), False
        for key in groups[lead]:  # its price: the first shown number that isn't a percent (a volume)
            field = dialog.fields.get(key)
            row = dialog.rows.get(key)
            if row is not None and row.isHidden():
                continue
            spec = dialog.ranges.get(key) or ()
            if isinstance(field, QAbstractSpinBox) and not (len(spec) > 3 and spec[3] == "%"):
                return field.text().strip(), True
            if isinstance(field, QComboBox) and any(c.isdigit() for c in field.currentText()):
                return field.currentText(), True  # "25 Bits"
        return "", True

    def refresh(*_a) -> None:
        on = 0
        for lead, cell in cells.items():
            text, lit = value_of(lead)
            cell.show_value(text, lit)
            on += lit
        count.setText(tr("{on} of {count} On").format(on=on, count=len(cells)))

    def pick(n: int) -> None:
        dialog._build_card(f"thing:{leads[n]}")  # (nothing when it's made)
        for i, wrap in enumerate(editors.values()):
            wrap.setVisible(i == n)
        if named is not None:
            named.setText(dialog._name(leads[n]))
        refresh()

    def wire(lead: str) -> None:
        for key in (lead, *groups[lead]):
            field = dialog.fields.get(key)
            if isinstance(field, QAbstractButton):
                field.toggled.connect(refresh)
            elif isinstance(field, QAbstractSpinBox) and hasattr(field, "valueChanged"):
                field.valueChanged.connect(refresh)
            elif isinstance(field, QComboBox):
                field.currentIndexChanged.connect(lambda *_a: QTimer.singleShot(0, holder, refresh))

    for lead in leads:
        if lead not in later:
            wire(lead)
    picks.idClicked.connect(pick)
    fit_across(_Wide.WIDTH + 40)
    cells[leads[0]].setChecked(True)
    refresh()
    holder.refresh = refresh  # again each time rows show or hide (`_show_rows`): a hidden price isn't the thing's own
    holder.grid_cells = cells
    holder.grid_editors = editors
    dialog.thing_grids = [*getattr(dialog, "thing_grids", []), holder]
    return holder


def _note_button(dialog, key: str, word: str, tip: str, press, wanted) -> QPushButton:
    button = QPushButton(tt(word))
    button.setStyleSheet(theme.PRIMARY_STYLE + theme.SAVE_COLORS + "QPushButton { border-radius: 11px; padding: 2px 12px;"
                         " font-size: 12px; font-weight: 800; min-height: 0; }")
    button.setFixedHeight(24)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.setToolTip(tr(tip))
    button.clicked.connect(lambda: press(dialog))
    button.wanted = wanted
    button.setVisible(False)
    dialog.note_actions = {**getattr(dialog, "note_actions", {}), key: button}
    return button


def _snug_boxes(dialog, groups: list[list[str]]) -> None:
    """(user rule 2026-12-03, Petal 2026-12-23) the slider rows' number boxes as wide as the widest value among those
    seen together (a tab's own, or the whole page's) and no wider, still one straight column; the slider gets the
    room that frees."""
    from PySide6.QtGui import QFont, QFontMetrics
    from PySide6.QtWidgets import QSlider

    for keys in groups:
        boxes = [dialog.fields[k] for k in keys if k in dialog.ranges and dialog.fields.get(k) in dialog._slider_boxes]
        if not boxes:
            continue
        font = QFont(boxes[0].font())
        font.setPixelSize(15)
        font.setWeight(QFont.Weight.Bold)
        metrics = QFontMetrics(font)
        widest = max(metrics.horizontalAdvance(b.textFromValue(v)) for b in boxes for v in (b.minimum(), b.maximum()))
        # (Mallow) a zero word ("No Delay") whole in its box, not cut to "Io Delay"
        widest = max([widest] + [metrics.horizontalAdvance(b.specialValueText()) + 12 for b in boxes
                                 if hasattr(b, "specialValueText") and b.specialValueText()])
        width = max(60, widest + 28)
        for box in boxes:
            freed = max(0, box.width() - width)
            box.setProperty("snug", True)  # sized from its own widest value: card.fit_texts leaves it alone
            box.setFixedWidth(width)
            for slider in box.parentWidget().findChildren(QSlider):
                slider.setMinimumWidth(slider.sizeHint().width() + freed)
    dialog._slider_boxes = []  # settled here: the pop-up's own evening-out would widen them to one width again


SHORT_TEXT_W = 260
EVENTS_WIDER = 60  # a pop-up with an event list, over the others
LINKED_GAP = 12


class _Wide(QWidget):
    """A box of words as wide as the row, so SetRow puts it under its name."""

    WIDTH = 430

    def __init__(self, inside: QWidget, grow: bool = False):
        super().__init__()
        line = QVBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(inside)
        self.setMinimumWidth(self.WIDTH)
        if grow:  # (Petal 12-27) a table takes the panel's whole width: its text columns stretch, never cut
            from PySide6.QtWidgets import QSizePolicy

            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def sizeHint(self):  # noqa: N802
        hint = super().sizeHint()
        hint.setWidth(self.WIDTH)
        return hint


def _colour_row(dialog, keys: list[str], made: dict[str, QWidget], label) -> QWidget:
    """Every colour in one card row, two across (Text, Card, Accent and the plugin's own, like Last Seconds)."""
    from PySide6.QtWidgets import QGridLayout

    holder = QWidget()
    grid = QGridLayout(holder)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(10)
    grid.setVerticalSpacing(6)
    grid.setColumnStretch(0, 1)
    grid.setColumnStretch(1, 1)
    cells = []
    for key in keys:
        name = QLabel(dialog._name(key))
        name.setObjectName("setRowName")
        cell = QWidget()  # (Petal 12-27) a colour hidden by shows_when takes its name with it
        lay = QVBoxLayout(cell)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(name)
        lay.addWidget(made[key])
        dialog.rows[key] = cell
        cells.append(cell)
    _two_across(grid, cells)
    row = settings_parts.SetRow(QLabel(tt("Colors")), _Wide(holder))  # (Bramble) two across, the row's full width
    row.colour_cells = cells
    watch = _GroupWatch(row, cells, lambda: _two_across(grid, cells))
    for cell in cells:
        cell.installEventFilter(watch)
    row.group_watch = watch
    return row


def _two_across(grid, cells: list[QWidget]) -> None:
    """(Petal 01-02) the colours that show, two across and closed up: a hidden one kept its place, so Now Playing's
    Text Color sat alone at the right of a gap."""
    shown = [c for c in cells if not c.isHidden()]
    for i, cell in enumerate(shown + [c for c in cells if c.isHidden()]):  # (hidden ones last: they take no room)
        at = grid.indexOf(cell)
        if at < 0 or grid.getItemPosition(at)[:2] != (i // 2, i % 2):
            grid.removeWidget(cell)
            grid.addWidget(cell, i // 2, i % 2)


class _GroupWatch(QObject):
    """(Petal 12-27) a group whose rows a pick hides all hides with them, its heading too: never labels alone."""

    def __init__(self, group: QWidget, parts: list[QWidget], moved=None):
        super().__init__(group)
        self.group, self.parts, self.moved = group, parts, moved

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        from PySide6.QtCore import QEvent

        if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            self.group.setVisible(any(not p.isHidden() for p in self.parts))
            if self.moved is not None:
                self.moved()
        return False


def _look_extras(dialog, box: QVBoxLayout) -> None:
    """The ready-made looks first: the plugin's own drawn tiles, or the shared card Looks."""
    from sprigcast.app import look_tiles

    if dialog.tile_key:
        dialog.look_tiles = look_tiles.tiles(
            dialog, dialog._cls, dialog.tile_key, dialog._opened_with.get(dialog.tile_key), dialog._use_look)
        box.addWidget(dialog.look_tiles)
        return
    if getattr(dialog, "looks", None):  # the plugin's own ready-made looks (no pictures): a button each
        _look_buttons(dialog, box)
    if dialog.extras is not None:  # (Bramble) on one row like Font: the name, then the list and its ⋯
        extras = dialog.extras
        card = extras.looks_card()  # makes the list, its ⋯ and its note; only they are kept
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(extras.picker)
        line.addWidget(extras.more)
        box.addWidget(settings_parts.SetRow("Looks", holder))
        box.addWidget(extras.note)
        card.deleteLater()


def _look_buttons(dialog, box: QVBoxLayout) -> None:
    """A plugin's own ready-made looks with no pictures to draw: a button each, three across."""
    from PySide6.QtWidgets import QGridLayout

    holder = QWidget()
    grid = QGridLayout(holder)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(8)
    dialog.look_buttons = {}
    for i, (name, values) in enumerate(dialog.looks.items()):
        button = QPushButton(tt(name))
        button.setStyleSheet(theme.button_style(14, "6px 10px") + "QPushButton { font-weight: 700; }")
        button.setAutoDefault(False)  # Enter means Save
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _=False, v=values: dialog._use_look(v))
        dialog.look_buttons[name] = button
        grid.addWidget(button, i // 3, i % 3)
    name = "Ready-Made" if dialog.extras is not None else "Looks"  # beside the shared card Looks: its own name
    box.addWidget(settings_parts.SetRow(QLabel(tt(name)), _Wide(holder)))


def label_of(key: str) -> str:
    """For tests: the words a step's row shows."""
    from sprigcast.app.settings_dialog import _label

    return tr(_label(key))




PREVIEW_TALLEST = (260, 380)  # the Preview picture's most height: a screen under 1000 px high, a taller one
PREVIEW_H = 160  # its least, and its height under the Steps list
STAGE_DARK = True  # (Petal) the stage stays dark in every theme: it's what viewers see


def no_preview(dialog) -> None:
    """No Preview for this plugin here (no sample, or no engine to draw it): the steps take the left column's
    room too, rather than leave it empty beside them (Lichen, 0.7 test build 3: Ad Break Countdown, Audio
    Visualizer and Chat Walkers kept an empty 280 px column)."""
    parts = getattr(dialog, "step_left", None)
    page = getattr(dialog, "step_page", None)
    if parts is None or page is None:
        return
    holder, _left = parts
    side = getattr(dialog, "preview_side", None)
    if side is not None:  # the right column goes, and the pop-up is that much narrower
        side[0].hide()
        side[2].hide()
        dialog._card.setFixedWidth(dialog._card.width() - getattr(dialog, "right_w", RIGHT_W) - 1)
    if getattr(dialog, "step_lines", None):
        return  # (Petal) the Steps card has the column: it lists the steps, nothing empty is left
    holder.hide()
    page.setFixedWidth(page.width() + holder.width() + 16)


def fit_preview(dialog, grab=None) -> None:
    """(Petal 2026-12-22) the Preview fills its column: the picture as wide as the column and as tall as the
    plugin's own shape asks (taller on a tall screen), on a dark stage, and it stays in view while the steps
    scroll (one margin moved as the pop-up scrolls: no repaint timers)."""
    view = getattr(dialog, "preview", None)
    parts = getattr(dialog, "preview_side", None) or getattr(dialog, "step_left", None)
    if view is None or parts is None:
        return
    holder, left = parts[:2]
    from sprigcast.app.card import screen_room
    from sprigcast.app.source_preview import shown

    view.dark_stage = STAGE_DARK
    inner = holder.width() - 28  # the card's padding
    try:
        rgba = shown(grab, dialog._cls, {**dialog._kept, **dialog.values()})
    except Exception:  # noqa: BLE001
        rgba = None
    room = screen_room(dialog.parentWidget() or dialog)
    tallest = PREVIEW_TALLEST[1 if room is not None and room.height() >= 1000 else 0]
    if room is not None and room.height() < SHORT_SCREEN:  # (user 12-25 no scrolling) 1280x800: a little shorter
        tallest -= 20
    # (Petal) never taller than the steps beside it: the buttons stay just under the last card
    tallest = max(PREVIEW_H, min(tallest, dialog.step_page.sizeHint().height() - 90))
    if getattr(dialog, "preview_side", None) is None and getattr(dialog, "step_lines", None):
        tallest = PREVIEW_H  # (Petal 12-31) under the steps: one box in every plugin (Critter Catch's made them scroll)
    if rgba is not None and rgba.shape[1]:
        h, w = rgba.shape[:2]
        view.setFixedHeight(max(PREVIEW_H, min(tallest, round(inner * h / w))))
    else:
        view.setFixedHeight(min(tallest, max(view.height(), round(inner * 9 / 16))))
    _stick(dialog, holder, left)


def _stick(dialog, holder, left) -> None:
    from PySide6.QtWidgets import QScrollArea

    scroll = getattr(dialog, "_scroll", None)
    if not isinstance(scroll, QScrollArea):
        return
    page = dialog.step_page

    def follow(value: int) -> None:
        first = left.itemAt(0).widget() if left.count() else None
        if first is None:
            return
        if not scroll.widget().isAncestorOf(holder):
            return
        top = holder.mapTo(scroll.widget(), holder.rect().topLeft()).y() - left.contentsMargins().top()
        tall = sum(left.itemAt(i).widget().height() + left.spacing() for i in range(left.count())
                   if left.itemAt(i).widget() is not None and left.itemAt(i).widget().isVisible())
        room = max(0, page.height() - tall)  # the Preview and the Steps card under it stay in view together
        offset = max(0, min(room, value - top))
        if offset != left.contentsMargins().top():
            left.setContentsMargins(0, offset, 0, 0)

    scroll.verticalScrollBar().valueChanged.connect(follow)
    dialog.preview_follow = follow


def _see_also_row(dialog, words: str, plugin_id: str, name: str) -> QWidget:
    """(Petal 01-02, E23) a plugin's `see_also` {step: (what the other one does, its id, its name)}: a row that opens
    the other one's settings, so Break & End Guard (starts ads) and Ad Break Countdown (shows them) lead to each
    other."""
    button = QPushButton(tt(name).replace("&", "&&"))  # (a button's own & underlines the next letter)
    button.setObjectName("seeAlso")
    button.setStyleSheet(theme.button_style(14, "6px 16px"))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.clicked.connect(lambda: _open_other(dialog, plugin_id))
    return settings_parts.SetRow(QLabel(tt(words)), button)


def _open_other(dialog, plugin_id: str) -> None:
    """This pop-up closes, asking about changes first, and the other plugin's opens."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    window = next((w for w in QApplication.topLevelWidgets() if hasattr(w, "open_plugin_settings")), None)
    if window is None:
        return
    shown = getattr(dialog, "_shown_values", None) or {}
    keep = False
    if any(v != shown.get(k) for k, v in dialog.values().items()):
        from PySide6.QtWidgets import QMessageBox

        from sprigcast.app import message

        yes, no, back = (QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No,
                         QMessageBox.StandardButton.Cancel)
        picked = message.question(dialog, "Save Changes?", "Save what you changed here first?", yes | no | back)
        if picked not in (yes, no):
            return
        keep = picked == yes
    dialog.accept() if keep else dialog.reject()
    log.info("plugins: %s's settings opened from another plugin's row", plugin_id)
    QTimer.singleShot(0, window, lambda: window.open_plugin_settings(plugin_id))


def _sign_in_row(dialog, places: tuple[str, ...]) -> QWidget:
    """None of a plugin's platforms is signed in yet: this line says which. Sign In closes the pop-up (nothing saved)
    and opens Settings › Going Live › Destinations."""
    from sprigcast.app import shown_places

    names = [shown_places.NAMES[p] for p in places]
    button = QPushButton(tt("Sign In"))
    button.setStyleSheet(theme.button_style(14, "6px 16px") + theme.SAVE_COLORS)  # (Petal) Save's own green, rounded
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.setToolTip(tr("Settings › Going Live › Destinations"))
    button.clicked.connect(lambda: _open_sign_in(dialog))
    dialog.sign_in_buttons = [*getattr(dialog, "sign_in_buttons", []), button]
    words = {1: "Sign in to {}", 2: "Sign in to {} or {}", 3: "Sign in to {}, {} or {}"}[len(names)]
    return settings_parts.SetRow(QLabel(tr(words).format(*names)), button)


def _open_sign_in(dialog) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    opener = next((w._open_settings for w in QApplication.topLevelWidgets() if hasattr(w, "_open_settings")), None)
    dialog.reject()
    if opener is not None:
        QTimer.singleShot(0, lambda: opener("Stream"))


def _logo(row, key: str, cls: type | None = None) -> None:
    """(Petal) a place's on/off (Twitch, YouTube, Kick) starts with that place's small logo tile. A saved key whose
    name doesn't say its place names it in the plugin's `row_places` {key: place} (Violet: "chat_throws")."""
    from sprigcast.app.settings_dialog import _platform_of

    place = _platform_of(key) or (getattr(cls, "row_places", None) or {}).get(key, "")
    if not place or not isinstance(row.layout(), QHBoxLayout):
        return
    from sprigcast.app import platform_logos

    if not platform_logos.has_logo(place):
        return
    logo = QLabel()
    logo.setPixmap(platform_logos.tile(place, 20))
    logo.setStyleSheet("background: transparent;")
    row.layout().insertWidget(0, logo, 0, Qt.AlignmentFlag.AlignVCenter)


def _row_list(dialog, listed: dict, made: dict[str, QWidget]) -> QWidget:
    """(Petal plugins10, user OK 2026-12-27 "Looks good") a list of the same thing, one line each: its pick, a
    joining word, its number and a bin; "+ Add a Goal" brings back the next one that's off. A thing set to `off`
    ("" = Off) is hidden here; the bin sets it off. The boxes are the pop-up's own (made), so Save reads them."""
    from PySide6.QtWidgets import QComboBox, QFrame

    from sprigcast.app.step_controls import add_button, bin_button

    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    lay = QVBoxLayout(holder)
    lay.setContentsMargins(0, 2, 0, 0)
    lay.setSpacing(8)
    off = listed.get("off", "")
    lines: list[tuple[QWidget, QComboBox]] = []
    for lead, number in listed["rows"]:
        pick, box = made.get(lead), made.get(number)
        if not isinstance(pick, QComboBox) or box is None:
            continue
        line = QFrame()
        line.setObjectName("listLine")
        line.setStyleSheet("#listLine { background: transparent; border: none; }")
        row = QHBoxLayout(line)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        at_off = pick.findData(off)
        if at_off >= 0:  # Off is the bin's job here, not a choice in the list
            pick.view().setRowHidden(at_off, True)
        pick.setMinimumContentsLength(max(pick.minimumContentsLength(), 10))
        row.addWidget(pick)
        joiner = QLabel(tt(listed.get("joiner", "to")).lower())
        joiner.setStyleSheet(f"color: {theme.LABEL}; font-weight: 600; background: transparent;")
        row.addWidget(joiner)
        box.setMaximumWidth(120)
        row.addWidget(box)
        row.addStretch(1)
        bin_ = bin_button()
        bin_.setToolTip(tt(listed.get("remove", "Remove")))
        bin_.setAccessibleName(tt(listed.get("remove", "Remove")))
        row.addWidget(bin_)
        lay.addWidget(line)
        lines.append((line, pick))

        def remove(_=False, pick=pick) -> None:
            at = pick.findData(off)
            if at >= 0:
                pick.setCurrentIndex(at)
            show()
        bin_.clicked.connect(remove)
        pick.currentIndexChanged.connect(lambda _i: show())
    add = add_button(listed.get("add", "Add").lstrip("+ "))  # (Petal 2026-12-30) the plain green one, as every list
    add_line = QHBoxLayout()
    add_line.setContentsMargins(0, 2, 0, 0)
    add_line.addWidget(add)
    add_line.addStretch(1)
    lay.addLayout(add_line)

    def show() -> None:
        for line, pick in lines:
            line.setVisible(pick.currentData() != off)
        add.setVisible(any(pick.currentData() == off for _l, pick in lines))

    def add_one() -> None:
        for _line, pick in lines:
            if pick.currentData() == off:
                taken = {p.currentData() for _l, p in lines}
                choices = [pick.itemData(i) for i in range(pick.count()) if pick.itemData(i) != off]
                fresh = next((c for c in choices if c not in taken), choices[0] if choices else off)
                pick.setCurrentIndex(pick.findData(fresh))
                break
        show()
    add.clicked.connect(add_one)
    show()
    dialog.row_lines = lines
    return holder


def _detail_panels(dialog, listed: dict, made: dict[str, QWidget], column, frame) -> dict[str, QVBoxLayout | None]:
    """In the details step, a panel for each thing's own rows, named after it ("Follows") and shown while that thing
    is on. The first row's key -> its rows' layout (None: the step's own panel, the first thing's). A box in
    `named` shows the thing's name while it's empty."""
    from PySide6.QtWidgets import QComboBox, QLineEdit

    out: dict[str, QVBoxLayout | None] = {}
    off = listed.get("off", "")
    for (lead, _number), under in zip(listed["rows"], listed.get("detail_rows", ())):
        pick = made.get(lead)
        first = next((k for k in under if k in made), None)
        if not isinstance(pick, QComboBox) or first is None:
            continue
        if not out:
            out[first], held, panel = None, frame, frame
        else:
            out[first] = _next_panel(dialog, column, frame, "", first)
            held = dialog.step_panels[frame][-1]
            panel = held.panel
        boxes = [event_list._inner(made[k], QLineEdit) for k in under if k in made and k in listed.get("named", ())]

        def name(_i=0, held=held, panel=panel, pick=pick, boxes=boxes) -> None:
            panel.title_words.setText(pick.currentText())
            held.setVisible(pick.currentData() != off)
            for box in boxes:
                box.setPlaceholderText(pick.currentText())
        pick.currentIndexChanged.connect(name)
        name()
    return out
