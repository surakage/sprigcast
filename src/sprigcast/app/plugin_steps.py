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

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import settings_parts, theme
from sprigcast.app.card import section
from sprigcast.core.lang import tr, tt

LOOK_KEYS = ("text_color", "card_color", "accent_color", "font", "text_scale", "corners")
COLOR_LOOK = ("text_color", "card_color", "accent_color")
MORE_ALWAYS = ("custom_look",)  # Style Rules: for those who want them, folded away
LOOK_TITLE = "Pick a Look"
MORE_TITLE = "More"
NARROW_LEFT = 270  # the Preview's column on a screen under 1600 wide (TAB_LEFT, 340, on bigger ones)


def wanted(cls: type) -> bool:
    return bool(getattr(cls, "steps", None))


def plan(cls: type, keys: list[str]) -> list[tuple[str, list[str]]]:
    """The steps as (title, keys), only keys the pop-up has, each once, the look keys in Pick a Look, the rest in More
    (the last step). Steps left empty are dropped."""
    have = list(keys)
    placed: set[str] = set()
    out: list[tuple[str, list[str]]] = []
    for title, members in getattr(cls, "steps", None) or ():
        mine = []
        for k in members:
            if k in have and k not in placed and k not in MORE_ALWAYS:
                mine.append(k)
                placed.add(k)
        out.append((str(title), mine))
    looks = [k for k in have if k in LOOK_KEYS and k not in placed]
    placed.update(looks)
    look_step = next((i for i, (t, _m) in enumerate(out) if t == LOOK_TITLE), None)
    if look_step is None:
        out.append((LOOK_TITLE, looks))
    else:
        out[look_step][1].extend(looks)
    rest = [k for k in have if k not in placed]
    out.append((MORE_TITLE, rest))
    tiles = bool(getattr(cls, "looks", None) or getattr(cls, "tile_key", None))  # Pick a Look's ready-made looks
    return [(t, m) for t, m in out if m or (t == LOOK_TITLE and tiles)]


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
        head.addWidget(_number(n))
    words = QLabel(tt(title))
    words.setObjectName("sectionTitle")  # (0.8 flat) the bar's title
    words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px;"
                        " background: transparent;")
    head.addWidget(words, 1)
    box.addLayout(head)
    return frame, box, head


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
    stack = getattr(dialog, "step_stack", None)
    page = frame.parentWidget()
    if stack is not None and page is not None and stack.indexOf(page) >= 0:
        stack.setCurrentIndex(stack.indexOf(page))
        if getattr(dialog, "step_pill", None) is not None:
            dialog.step_pill.set_value(stack.indexOf(page))
        _mark_step(dialog, index)
        return
    toggle = getattr(dialog, "more_toggle", None)
    if frame is dialog.step_cards.get(MORE_TITLE) and toggle is not None and not toggle.isChecked():
        toggle.setChecked(True)
    scroll = getattr(dialog, "_scroll", None)
    if scroll is not None and scroll.widget() is not None and scroll.widget().isAncestorOf(frame):
        scroll.verticalScrollBar().setValue(frame.mapTo(scroll.widget(), frame.rect().topLeft()).y() - 8)
    _mark_step(dialog, index)


def _mark_step(dialog, index: int) -> None:
    lines = getattr(dialog, "step_lines", [])
    for i, (line, tick, frame) in enumerate(lines):
        line.setChecked(i == index)
        tick.setVisible(_set_keys(dialog, frame))


class _StepLine(QPushButton):
    """A step's line: as tall as its words need (a long name wraps onto two lines on a narrow column)."""

    def sizeHint(self):  # noqa: N802 (Qt's name)
        return self.layout().sizeHint() if self.layout() is not None else super().sizeHint()

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()


def _steps_card(dialog, numbered: list[tuple[str, QWidget]], tabs: bool) -> QWidget:
    """(Petal 12-23, the user's 12-06 rule "the Preview and a list of tabs on the left") under the Preview, every
    step: its number, its name and a ✓ once it's set; the one you're on in the grey pick; a click goes there."""
    from PySide6.QtWidgets import QButtonGroup

    frame, box = section(tt("Steps"), spacing=6)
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
        if title == MORE_TITLE:
            dot = QLabel("…")
            dot.setFixedSize(26, 26)
            dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
            dot.setStyleSheet(f"color: {theme.LABEL}; font-weight: 800; background: transparent;")
            row.addWidget(dot)
        else:
            n += 1
            row.addWidget(_number(n))
        words = QLabel(tt(title))
        words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        # (Thyme's plugin check 2026-12-25) a long step name ("Where Emotes Come From") wraps on a small screen's
        # narrow column instead of losing its last letters; the line grows to hold it
        words.setWordWrap(True)
        line.setMinimumHeight(34)
        row.addWidget(words, 1)
        tick = QLabel("✓")
        tick.setStyleSheet(f"color: {theme.ACCENT}; font-weight: 900; background: transparent;")
        tick.setToolTip(tr("Set"))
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
            tick.setVisible(_set_keys(dialog, frame))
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

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        dialog = getattr(self, "dialog", None)
        if dialog is not None and getattr(dialog, "_tallest_tab", None) is None:
            QTimer.singleShot(0, self, lambda: _fit_height(dialog))  # (its tallest tab's height from the start)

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
    stack = getattr(dialog, "step_stack", None)
    if stack is not None and getattr(dialog, "_tallest_tab", None) is None:
        # (Lichen b4: Chat Walkers went 929, 668, 347 and 505 px, and moved, tab by tab) the pop-up takes its
        # tallest tab's height once, up to the screen, so changing tabs never resizes or moves it
        dialog._tallest_tab = 0
        at, tallest = stack.currentIndex(), 0
        stack.blockSignals(True)
        try:
            for index in range(stack.count()):
                stack.setCurrentIndex(index)
                dialog.layout().activate()
                tallest = max(tallest, dialog.sizeHint().height())
            stack.setCurrentIndex(at)
        finally:
            stack.blockSignals(False)
        screen = dialog.screen()
        if screen is not None:
            tallest = min(tallest, screen.availableGeometry().height() - 40)
        dialog._tallest_tab = tallest
        dialog.setMinimumHeight(tallest)
    dialog.adjustSize()
    dialog.move(top_left)
    keep_on_screen(dialog)


def _step_tabs(dialog, column: QVBoxLayout, tabbed: list, names: dict) -> None:
    """A long page's steps as tabs (user 2026-12-23): a pill of short names over the steps, one step shown at a
    time; More stays under them. The steps not shown are hidden, so Qt skips laying them out and painting them."""
    from sprigcast.app.leaf_pops import crisp_pill
    from sprigcast.app.media_dialog import Choice

    pill = crisp_pill(Choice([(i, names.get(t, t)) for i, (t, _f) in enumerate(tabbed)], 0, pill=True))
    for chip in pill.group.buttons():
        chip.setMinimumHeight(30)

    # (Petal 12-23) the stack is as tall as the tab shown, so a short tab leaves no empty patch: the pop-up then
    # follows the taller column (often the Steps card). It grows and shrinks downward from where its top sits,
    # so the Steps list (the tab list) never moves under the pointer (Lichen, 0.7-3: Chat Walkers' tab bar jumped)
    stack = _ShownStack()
    stack.dialog = dialog
    stack.setStyleSheet("background: transparent;")
    at = column.indexOf(tabbed[0][1])
    for _t, frame in tabbed:
        column.removeWidget(frame)
        frame.setVisible(True)
        holder = QWidget()  # each tab's card as tall as its rows, at the top: never stretched to the tallest tab
        holder.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(frame)
        lay.addStretch(1)
        stack.addWidget(holder)
    column.insertWidget(at, stack)

    stack.currentChanged.connect(lambda _i: (stack.updateGeometry(), _fit_height(dialog)))

    def show(index: int) -> None:
        stack.setCurrentIndex(index)
        if getattr(dialog, "preview_focus", None) is not None or getattr(dialog._cls, "tab_samples", None):
            dialog._focus_preview()  # `tab_samples`: the Preview follows the open tab (Punishments' effects)

    pill.group.idClicked.connect(show)
    column.insertWidget(0, pill)
    dialog.step_pill = pill
    dialog.step_tab_titles = [t for t, _f in tabbed]
    dialog.step_stack = stack


def build(dialog, cls: type, made: dict[str, QWidget], off_form: set) -> None:
    """Lay out the pop-up as steps. made: key -> the field's widget as _field gave it (in the pop-up's own order)."""
    from sprigcast.app.settings_dialog import TAB_LEFT, TAB_RIGHT, _label

    # (Bramble) on a smaller screen the Preview's column is narrower and the steps get the width; the pop-up keeps
    # its size
    from sprigcast.app.card import screen_room

    room = screen_room(dialog.parentWidget() or dialog)
    side = NARROW_LEFT if room is not None and room.width() < 1600 else TAB_LEFT
    _Wide.WIDTH = TAB_RIGHT + TAB_LEFT - side - 70  # a row's inside: the page less the cards' and rows' padding
    keys = [k for k in made if k not in off_form]
    steps = plan(cls, keys)
    page = QWidget()
    page.setObjectName("settingsWindow")  # settings_parts' rows are styled under this name
    page.setStyleSheet(settings_parts.style())
    column = QVBoxLayout(page)
    column.setContentsMargins(0, 0, 6, 0)
    column.setSpacing(14)
    dialog.step_cards = {}
    tab_names = dict(getattr(cls, "step_tabs", None) or {})  # (user 2026-12-23 "Tabs for long pages only")
    if not tab_names and sum(1 for title, _m in steps if title != MORE_TITLE) >= 2:
        # (user 2026-12-25 "when it is numbered only show that section ... use the numbers as tabs so that the
        # plugin settings is not long") every numbered pop-up: the Steps list picks the one step shown
        tab_names = {title: title for title, _m in steps if title != MORE_TITLE}
    tabbed: list[tuple[str, QWidget]] = []
    n = 0
    for title, members in steps:
        more = title == MORE_TITLE
        if not more:
            n += 1
        frame, box, head = _step_card(None if more else n, title)
        rows = QWidget()
        inner = QVBoxLayout(rows)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(settings_parts.ROW_GAP)
        if title == LOOK_TITLE:
            _look_extras(dialog, inner)
        colours = [k for k in members if k in COLOR_LOOK or k == "color" or k.endswith("_color")]
        if len(colours) == 1:  # one colour: a plain row of its own, not a Colors card holding one (Petal)
            colours = []
        groups = dict(getattr(cls, "row_groups", None) or {})
        grouped = {k for lead, under in groups.items() if lead in members for k in under}
        for key in members:
            if key in colours or key in grouped:
                continue
            if key in groups:
                inner.addWidget(_group_row(dialog, key, [k for k in groups[key] if k in made], made, _label))
                continue
            inner.addWidget(_row(dialog, key, made[key], _label))
        if colours:
            inner.addWidget(_colour_row(dialog, colours, made, _label))
        # (Petal 12-25) a step's drop-downs share one width (Beauty and Behind the Fruit were narrower than Filter)
        picks = [made[k] for k in members if isinstance(made.get(k), QComboBox) and k not in grouped]
        if len(picks) > 1:
            widest = max(pick.sizeHint().width() for pick in picks)
            for pick in picks:
                pick.setMinimumWidth(widest)
        if more:
            if dialog.extras is not None:  # Font File: a card plugin's own font from a file
                from PySide6.QtWidgets import QFrame

                line = QFrame()
                line.setObjectName("setRow")  # its own "Font File" name and button, on a row like the rest
                file_row = dialog.extras.font_file_row()
                file_row.setContentsMargins(14, 8, 12, 10)
                line.setLayout(file_row)
                inner.addWidget(line)
            toggle = QPushButton(tt("Show"))
            toggle.setCheckable(True)
            toggle.setAutoDefault(False)
            toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle.setStyleSheet(theme.button_style(13, "4px 12px"))
            toggle.toggled.connect(lambda on, r=rows, b=toggle: (r.setVisible(on), b.setText(tt("Hide" if on else "Show"))))
            head.addWidget(toggle)
            rows.hide()
            dialog.more_toggle = toggle
        platform = (getattr(cls, "step_platforms", None) or {}).get(title)
        if platform and not more:
            _needs_sign_in(dialog, platform, rows, head)
        box.addWidget(rows)
        frame.step_keys = tuple(members)
        dialog.step_cards[title] = frame
        if tab_names and not more:
            tabbed.append((title, frame))
        column.addWidget(frame)
    if getattr(dialog, "_slider_boxes", None):
        by_tab = [m for _t, m in steps]
        _snug_boxes(dialog, by_tab if tabbed else [[k for m in by_tab for k in m]])
    if tabbed:
        _step_tabs(dialog, column, tabbed, tab_names)
    column.addStretch(1)

    page.setFixedWidth(TAB_RIGHT + TAB_LEFT - side)  # the pop-up's own scroll takes a page taller than the screen

    left = QVBoxLayout()
    left.setSpacing(14)
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    holder.setFixedWidth(side)
    holder.setLayout(left)
    row = QHBoxLayout()
    row.setSpacing(16)
    row.addWidget(holder, 0, Qt.AlignmentFlag.AlignTop)
    row.addWidget(page, 0 if tabbed else 1, Qt.AlignmentFlag.AlignTop)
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
    dialog._card.setFixedWidth(TAB_LEFT + 16 + TAB_RIGHT + 48 + bar)
    dialog.step_page = page
    numbered = [(title, frame) for title, frame in dialog.step_cards.items()]
    # (Petal 12-23) the Steps card at every width: the Preview column stays on small screens too, so chips would
    # leave an empty patch under the Preview. Chips only if that column ever folds away (none does today).
    left.addWidget(_steps_card(dialog, numbered, bool(tabbed)))
    if tabbed:  # the Steps card is the tab list now
        dialog.step_pill.hide()
    left.addStretch(1)
    if getattr(dialog, "_flat", False):
        _go_flat(dialog, row, left, column, holder)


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
    page.setFixedWidth(page.maximumWidth() + 16 + 48 - 1)  # the card's old gaps and side margins go to the steps
    flatten_all(holder, edge=True)
    flatten_all(dialog.step_page)
    for line_, _tick, _frame in getattr(dialog, "step_lines", []):
        line_.setStyleSheet(
            "QPushButton#stepLine { background: transparent; border: none; border-radius: 0px; padding: 0px;"
            " min-height: 38px; text-align: left; }"
            f"QPushButton#stepLine:hover {{ background: {theme.RAISED}; }}"
            f"QPushButton#stepLine:checked {{ background: {theme.pick_fill()}; }}")
        line_.layout().setContentsMargins(20, 6, 20, 6)
        words = [w for w in line_.findChildren(QLabel) if w.text() not in ("✓", "…") and not w.text().isdigit()]

        def ink(on: bool, words=words) -> None:  # the picked step's words dark on its light pick
            for w in words:
                w.setStyleSheet(f"color: {theme.PICK_TEXT if on else theme.TEXT_BRIGHT}; font-weight: 700;"
                                " background: transparent;")
        line_.toggled.connect(ink)
        ink(line_.isChecked())


def _row(dialog, key: str, widget: QWidget, label) -> QWidget:
    from PySide6.QtWidgets import QComboBox, QLineEdit, QPlainTextEdit

    unit = (getattr(dialog._cls, "units", None) or {}).get(key)
    if unit and key not in dialog.ranges:  # units outside the box (user 2026-12-03)
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(widget)
        words = QLabel(tt(unit))
        words.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
        line.addWidget(words)
        widget = holder
    elif isinstance(widget, (QLineEdit, QPlainTextEdit)) or key in (getattr(dialog._cls, "bloom_keys", None) or ()):
        widget = _Wide(widget)  # words and bloom pickers get the row's whole width, under the name (Petal)
    elif isinstance(widget, QComboBox):
        # (Petal) a pick shows whole ("Everything on Stream", "Finds a Break or BRB bloom"), up to a sensible width
        words = [widget.itemText(i) for i in range(widget.count())]
        if widget.isEditable() and widget.lineEdit() is not None:
            words.append(widget.lineEdit().placeholderText())
        longest = max((len(w) for w in words), default=0)
        widget.setMinimumContentsLength(min(26, max(widget.minimumContentsLength(), longest)))
    row = settings_parts.SetRow(dialog._name(key), widget)  # the plugin's own name for it (labels), Title Case
    _logo(row, key)
    hint = (getattr(dialog._cls, "hints", None) or {}).get(key)
    if hint:  # (Petal) a short grey line under a box that needs one: inside a stacked row, else just under it
        words = QLabel(tr(hint))  # (Petal 12-25) a hint is a sentence: sentence case, not Title Case
        words.setWordWrap(True)
        words.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; background: transparent;")
        if isinstance(row.layout(), QVBoxLayout):
            row.layout().addWidget(words)
        else:
            words.setContentsMargins(2, 0, 12, 0)  # (Petal 12-25) on the labels' left edge
            holder = QWidget()
            stack = QVBoxLayout(holder)
            stack.setContentsMargins(0, 0, 0, 0)
            stack.setSpacing(2)
            stack.addWidget(row)
            stack.addWidget(words)
            dialog.rows[key] = holder
            row = holder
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
        if action:  # (Petal) a green button beside the line: {key: (word, tooltip, fn(dialog), shown(values))}
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 12, 0)
            line.setSpacing(8)
            line.addWidget(note)
            line.addWidget(_note_button(dialog, key, *action))
            line.addStretch(1)
            stack.addLayout(line)
        else:
            stack.addWidget(note)
        dialog.note_labels[key] = note
        dialog.rows[key] = holder
        return holder
    return row


def _group_row(dialog, lead: str, under: list[str], made: dict[str, QWidget], label) -> QWidget:
    """`row_groups` {lead: (key, ...)} (Petal 2026-12-23, Acorn Toss): one raised row per thing: the lead's name and
    switch on top, its other boxes under it on plain lines. Each line is still the pop-up's own row, so shows_when
    and greys_when work on it as before; the whole row follows the lead's shows_when."""
    from PySide6.QtWidgets import QFrame

    group = QFrame()
    group.setObjectName("setRow")
    box = QVBoxLayout(group)
    box.setContentsMargins(0, 0, 0, 4)
    box.setSpacing(0)
    for key in (lead, *under):
        line = _row(dialog, key, made[key], label)
        short = (getattr(dialog._cls, "row_labels", None) or {}).get(key)  # under its heading: "Paid With"
        for row in (line, *line.findChildren(QFrame, "setRow")):
            if row.objectName() == "setRow":
                row.setObjectName("setSubRow")  # no edge of its own: the group's raised row holds it
                if short and isinstance(getattr(row, "label", None), QLabel):
                    row.label.setText(tt(short))
        box.addWidget(line)
    dialog.rows[lead] = group
    return group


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
        width = max(60, widest + 28)
        for box in boxes:
            freed = max(0, box.width() - width)
            box.setProperty("snug", True)  # sized from its own widest value: card.fit_texts leaves it alone
            box.setFixedWidth(width)
            for slider in box.parentWidget().findChildren(QSlider):
                slider.setMinimumWidth(slider.sizeHint().width() + freed)
    dialog._slider_boxes = []  # settled here: the pop-up's own evening-out would widen them to one width again


class _Wide(QWidget):
    """A box of words as wide as the row, so SetRow puts it under its name."""

    WIDTH = 430

    def __init__(self, inside: QWidget):
        super().__init__()
        line = QVBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(inside)
        self.setMinimumWidth(self.WIDTH)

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
    for i, key in enumerate(keys):
        name = QLabel(dialog._name(key))
        name.setObjectName("setRowName")
        cell = QVBoxLayout()
        cell.setSpacing(4)
        cell.addWidget(name)
        cell.addWidget(made[key])
        grid.addLayout(cell, i // 2, i % 2)
        dialog.rows[key] = made[key]
    return settings_parts.SetRow(QLabel(tt("Colors")), _Wide(holder))  # (Bramble) two across, the row's full width


def _look_extras(dialog, box: QVBoxLayout) -> None:
    """The ready-made looks first: the plugin's own drawn tiles, or the shared card Looks."""
    from sprigcast.app import look_tiles

    if dialog.tile_key:
        frame, dialog.look_tiles = look_tiles.tiles_card(
            dialog, dialog._cls, dialog.tile_key, dialog._opened_with.get(dialog.tile_key), dialog._use_look)
        box.addWidget(frame)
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
    if getattr(dialog, "step_lines", None):
        return  # (Petal) the Steps card has the column: it lists the steps, nothing empty is left
    holder.hide()
    page.setFixedWidth(page.width() + holder.width() + 16)


def fit_preview(dialog) -> None:
    """(Petal 2026-12-22) the Preview fills its column: the picture as wide as the column and as tall as the
    plugin's own shape asks (taller on a tall screen), on a dark stage, and it stays in view while the steps
    scroll (one margin moved as the pop-up scrolls: no repaint timers)."""
    view = getattr(dialog, "preview", None)
    parts = getattr(dialog, "step_left", None)
    if view is None or parts is None:
        return
    holder, left = parts
    from sprigcast.app.card import screen_room
    from sprigcast.app.source_preview import _as_rgba, _with_air

    view.dark_stage = STAGE_DARK
    inner = holder.width() - 28  # the card's padding
    try:
        rgba = _with_air(_as_rgba(dialog._cls, {**dialog._kept, **dialog.values()}))
    except Exception:  # noqa: BLE001
        rgba = None
    room = screen_room(dialog.parentWidget() or dialog)
    tallest = PREVIEW_TALLEST[1 if room is not None and room.height() >= 1000 else 0]
    # (Petal) never taller than the steps beside it: the buttons stay just under the last card
    tallest = max(160, min(tallest, dialog.step_page.sizeHint().height() - 90))
    if rgba is not None and rgba.shape[1]:
        h, w = rgba.shape[:2]
        view.setFixedHeight(max(160, min(tallest, round(inner * h / w))))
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


PLATFORM_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok"}


def _needs_sign_in(dialog, platform: str, rows: QWidget, head: QHBoxLayout) -> None:
    """(Petal, the plugin platforms rule) a step for one platform: greyed, with a green Sign In, while nobody is
    signed in there. Sign In closes the pop-up (nothing saved) and opens Settings › Going Live › Destinations."""
    from sprigcast.app.accounts_page import signed_in_as

    if signed_in_as(platform):
        return
    from sprigcast.app.card import SMALL_SHAPE

    name = PLATFORM_NAMES.get(platform, platform.title())
    rows.setEnabled(False)
    from PySide6.QtWidgets import QGraphicsOpacityEffect

    fade = QGraphicsOpacityEffect(rows)  # (Petal) every box faded alike, not just the switches
    fade.setOpacity(0.45)
    rows.setGraphicsEffect(fade)
    rows.setToolTip(tr("Sign in to {} to use this step").format(name))
    button = QPushButton(tt("Sign In"))
    button.setStyleSheet(theme.PRIMARY_STYLE + theme.SAVE_COLORS + SMALL_SHAPE)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.setToolTip(tr("Sign in to {} in Settings › Going Live › Destinations").format(name))
    button.clicked.connect(lambda: _open_sign_in(dialog))
    head.addWidget(button)
    dialog.sign_in_buttons = [*getattr(dialog, "sign_in_buttons", []), button]


def _open_sign_in(dialog) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    opener = next((w._open_settings for w in QApplication.topLevelWidgets() if hasattr(w, "_open_settings")), None)
    dialog.reject()
    if opener is not None:
        QTimer.singleShot(0, lambda: opener("Stream"))


def _logo(row, key: str) -> None:
    """(Petal) a place's on/off (Twitch, YouTube, Kick) starts with that place's small logo tile."""
    from sprigcast.app.settings_dialog import _platform_of

    place = _platform_of(key)
    if not place or not isinstance(row.layout(), QHBoxLayout):
        return
    from sprigcast.app import platform_logos

    if not platform_logos.has_logo(place):
        return
    logo = QLabel()
    logo.setPixmap(platform_logos.tile(place, 20))
    logo.setStyleSheet("background: transparent;")
    row.layout().insertWidget(0, logo, 0, Qt.AlignmentFlag.AlignVCenter)
