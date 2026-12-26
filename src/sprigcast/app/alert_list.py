"""(0.8 flat, Petal pc-08 set 14) a plugin's settings as one list, not rows of tabs: Alerts.

    ┌ ▣ Alerts ──────────────────────────────────────────────────────────────┐
    │ Twitch          │ Picture                          │ Preview           │
    │  Follow     ●   │  GIF, Picture or Video  [Browse] │ ┌───────────────┐ │
    │  Sub        ●   │ Words                            │ │               │ │
    │ YouTube         │  Big Message  Sub Message        │ └───────────────┘ │
    │  Subscriber ●   │ Sound and Motion                 │ [     Play      ] │
    │ All Alerts      │ Fonts and Colors               ⌄ │ [Copy Look to …]  │
    ├────────────────────────────────────────────────────────────────────────┤
    │ Edit Ignore List                                      [Cancel] [Save]  │
    └────────────────────────────────────────────────────────────────────────┘

The plugin names it: `listed = ((group, ((name, on key, ref, ((bar, (card title, ...), folded), ...)), ...)), ...)`.
Every card is the same one SettingsDialog makes (its boxes, its rules, what it saves); only where they stand changes.
A card is made the first time its alert is picked, as a tab's was."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt

LIST_W = 216  # the list of alerts
PREVIEW_W = 300  # the Preview's column (narrower on a small screen)
LEAST_WIDE = 960  # the widest rows (a file box with Browse, Before and After) need 446 in the middle pane
WIDE, TALL = 1180, 640  # the three panes at most; a smaller screen gets what fits
EDGE = 20  # one left edge: a bar's words, the rows under it
ROW_H = 44


def wanted(cls) -> bool:
    return bool(getattr(cls, "listed", None))


def _line(upright: bool = False) -> QFrame:
    line = QFrame()
    line.setFixedWidth(1) if upright else line.setFixedHeight(1)
    line.setStyleSheet(f"background: {theme.PANE_LINE}; border: none;")
    return line


def _bar_css(name: str, first: bool) -> str:
    top = "none" if first else f"1px solid {theme.PANE_LINE}"  # (the first sits right under the head's own line)
    return (f"#{name} {{ background: {theme.PANE_TITLE}; color: {theme.TEXT_BRIGHT}; font-weight: 800;"
            f" font-size: {theme.SECTION_TITLE_PX - 1}px; padding: 8px {EDGE}px 8px {EDGE}px; border: none;"
            f" border-radius: 0px; border-top: {top}; border-bottom: 1px solid {theme.PANE_LINE}; text-align: left; }}")


class _Row(QPushButton):
    """An alert in the list: its name, and its on/off at the right (the same switch its card had on its title)."""

    def __init__(self, name: str, switch: QWidget | None):
        super().__init__()
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(ROW_H)
        self.setAccessibleName(name)
        line = theme.PANE_LINE
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; border-bottom: 1px solid {line};"
            f" border-radius: 0px; min-height: {ROW_H - 1}px; max-height: {ROW_H - 1}px; padding: 0px; }}"
            f"QPushButton:hover {{ background: {theme.mix(theme.PANE_FILL, theme.RAISED, 0.5)}; }}"
            f"QPushButton:checked {{ background: {theme.RAISED}; }}")
        row = QHBoxLayout(self)
        row.setContentsMargins(EDGE, 0, 14, 0)
        row.setSpacing(8)
        from sprigcast.app.live_stage import Elided

        self.words = Elided(name)
        self.words.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        row.addWidget(self.words, 1)
        self.switch = switch
        if switch is not None:
            row.addWidget(switch)


def _group_row(name: str) -> QWidget:
    from sprigcast.app import platform_logos

    row = QWidget()
    row.setObjectName("alertGroup")
    row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    row.setFixedHeight(ROW_H - 4)
    row.setStyleSheet(f"#alertGroup {{ background: {theme.PANE_TITLE}; border: none;"  # (Petal 418) groups stand apart
                      f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
    line = QHBoxLayout(row)
    line.setContentsMargins(EDGE - 4, 0, 14, 0)
    line.setSpacing(8)
    if platform_logos.has_logo(name.lower()):
        logo = QLabel()
        logo.setPixmap(platform_logos.tile(name.lower(), 20))
        logo.setFixedSize(20, 20)
        logo.setStyleSheet("background: transparent;")
        line.addWidget(logo)
    words = QLabel(tt(name))
    words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; background: transparent;")
    line.addWidget(words, 1)
    return row


def _scroll(inner: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    area.viewport().setStyleSheet("background: transparent;")
    inner.setObjectName("alertPane")
    inner.setStyleSheet("#alertPane { background: transparent; }")
    area.setWidget(inner)
    return area


def _cards(d, cls) -> tuple[dict, list]:
    """Every card the pop-up made, by title, taken off the pages it stood on (as _tabify finds them); and the titles
    in the order made."""
    body = d.body
    style_page = None
    if d.tabs is not None:  # Settings | Style
        frames = d._section_frames(d._settings_box)
        style_page = d.tabs.widget(1)
    else:
        frames = [body.itemAt(i).widget() for i in range(body.count()) if body.itemAt(i).widget() is not None]
    if d._stash is not None:
        frames = d._section_frames(d._stash) + frames
    named = [(d._card_title(f), f) for f in frames]
    looks = [(d._card_title(f), f) for f in d._section_frames(style_page.layout())] if style_page else []
    keep = d._list_keep = QWidget(d)  # where a card waits, hidden, until its alert is picked
    keep.hide()
    for _title, frame in (*looks, *named):
        home = frame.parentWidget().layout() if frame.parentWidget() is not None else None
        if home is not None:
            home.removeWidget(frame)
        frame.setParent(keep)
    for widget in (getattr(d, "page_picker", None), d.tabs):
        if widget is not None:
            body.removeWidget(widget)
            widget.hide()
            widget.deleteLater()
    d.tabs = None
    return {**dict(looks), **dict(named)}, [t for t, _ in (*named, *looks)]


def build(d, cls, previewed: bool) -> None:
    """The pop-up's cards as a list of alerts, the picked one's settings, and the Preview."""
    from sprigcast.app.card import screen_room
    from sprigcast.app.live_stage import Switch

    by_title, made = _cards(d, cls)
    d._list_cards = by_title
    d._list_placed: set[str] = set()
    d._list_pages: dict[str, QWidget] = {}
    d._list_rows: dict[str, _Row] = {}
    d._list_entries: dict[str, tuple] = {}
    d._list_folds: dict[str, bool] = {}
    d._list_path: list[str] | None = None
    d._list_sub = dict(getattr(cls, "tab_names", None) or {})
    names = [group for group, _ in cls.listed if group]
    if getattr(cls, "place_tabs", False):
        d._registered_only(names)
    gone = getattr(d, "unregistered", set())
    values = d.values()

    room = screen_room(d)
    # never narrower than its widest rows need (the smallest screen SprigCast fits is 1024 wide)
    wide = max(LEAST_WIDE, min(WIDE, (room.width() if room is not None else 1280) - 24))
    tall = min(TALL, (room.height() if room is not None else 800) - 190)
    d._card.setFixedWidth(wide)
    d.body.setContentsMargins(0, 0, 0, 0)
    d.body.setSpacing(0)
    panes = QWidget()
    panes.setObjectName("alertPanes")
    panes.setStyleSheet("#alertPanes { background: transparent; }")
    panes.setFixedHeight(tall)
    across = QHBoxLayout(panes)
    across.setContentsMargins(0, 0, 0, 0)
    across.setSpacing(0)

    listing = QWidget()
    rows = QVBoxLayout(listing)
    rows.setContentsMargins(0, 0, 0, 0)
    rows.setSpacing(0)
    last_key = rest_key = ""
    for group, entries in cls.listed:
        if group in gone:
            continue
        if group:
            rows.addWidget(_group_row(group))
        for entry in entries:
            name, on_key, _ref, _sections = entry
            key = on_key or name
            switch = None
            if on_key:
                switch = Switch()
                switch.setChecked(bool(values.get(on_key, True)))
                switch.setCursor(Qt.CursorShape.PointingHandCursor)
                switch.setAccessibleName(tr("{name} on", name=f"{tt(group)} {tt(name)}".strip()))
                switch.toggled.connect(lambda on, k=on_key: _switched(d, k, on))
            row = _Row(tt(name), switch)
            if not group:
                row.words.setStyleSheet(row.words.styleSheet() + " font-weight: 800;")
            row.clicked.connect(lambda _=False, k=key: pick(d, k))
            rows.addWidget(row)
            d._list_rows[key] = row
            d._list_entries[key] = (group, entry)
            last_key = key
            if not on_key and not rest_key:
                rest_key = key  # the entry for all of them
    rows.addStretch(1)
    # anything the plugin didn't place (Show and Hide, a card added later) stands under the last entry, a bar each
    named = {c for _g, entries in cls.listed for _n, _k, _r, sections in entries for _b, cards, _f in sections
             for c in cards}
    d._list_rest = (rest_key or last_key, [t for t in made if t not in named and tt(t) not in {tt(n) for n in named}])
    side = d._list_side = _scroll(listing)
    side.setFixedWidth(LIST_W)
    across.addWidget(side)
    across.addWidget(_line(upright=True))

    middle = QWidget()
    d._list_middle = QVBoxLayout(middle)
    d._list_middle.setContentsMargins(0, 0, 0, 0)
    d._list_middle.setSpacing(0)
    d._list_scroll = _scroll(middle)
    across.addWidget(d._list_scroll, 1)

    column = d._list_column = QWidget()
    column.setObjectName("alertPreview")
    column.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    column.setStyleSheet(f"#alertPreview {{ background: {theme.BG}; border: none; }}")  # the well, in both looks
    column.setFixedWidth(PREVIEW_W if wide >= 1100 else 260)
    left = QVBoxLayout(column)
    left.setContentsMargins(18, 14, 18, 16)
    left.setSpacing(12)
    d.preview_home = left
    d.play = QPushButton(tt("Play"))
    d.play.setStyleSheet(theme.button_style(17, "7px 18px") + theme.APPLY_COLORS)  # (Petal set 14) Test and Play: sky
    d.play.setCursor(Qt.CursorShape.PointingHandCursor)
    d.play.setAutoDefault(False)
    d.play.clicked.connect(lambda _=False: _play(d))
    left.addWidget(d.play)
    d.copy_look = QPushButton(tt("Copy Look to All Alerts"))
    d.copy_look.setStyleSheet(theme.button_style(17, "7px 18px"))
    d.copy_look.setCursor(Qt.CursorShape.PointingHandCursor)
    d.copy_look.setAutoDefault(False)
    d.copy_look.clicked.connect(lambda _=False: _copy_look(d))
    d.copy_look.setVisible(callable(getattr(cls, "copy_look", None)))
    left.addWidget(d.copy_look)
    d.copied = QLabel()
    d.copied.setWordWrap(True)
    d.copied.setStyleSheet(f"color: {theme.LABEL}; font-size: 12px; background: transparent;")
    d.copied.hide()
    left.addWidget(d.copied)
    d._list_line = _line(upright=True)
    across.addWidget(d._list_line)
    across.addWidget(column)
    if not previewed:  # nothing to preview: the settings use the room
        column.hide()
        d._list_line.hide()
    d.body.addWidget(panes)
    d._listed_sync = lambda: _sync(d)
    first = next((k for k, (_g, e) in d._list_entries.items() if e[1]), next(iter(d._list_rows), None))
    if first is not None:
        pick(d, first)


def finish(d) -> None:
    """Once the Preview and the foot are in: the Preview flat on the well, filling its column over Play."""
    column = d._list_column
    left = d.preview_home
    view = getattr(d, "preview", None)
    if view is None or column.isHidden():
        if not column.isHidden():
            column.hide()
            d._list_line.hide()
        d.play.hide()
        if callable(getattr(d._cls, "copy_look", None)):  # beside the foot's buttons instead
            left.removeWidget(d.copy_look)
            d.button_row.insertWidget(max(0, d.button_row.count() - 3), d.copy_look)
        return
    frame = left.itemAt(0).widget()
    frame.setStyleSheet(f"#{frame.objectName()} {{ background: transparent; border: none; }}")
    frame.layout().setContentsMargins(0, 0, 0, 0)
    left.setStretchFactor(frame, 1)
    view.stage_fill = theme.BG  # (Petal 418) one well shade edge to edge, in both looks: no box in the pane
    view.setMinimumHeight(150)
    view.setMaximumHeight(16777215)
    frame.layout().setStretchFactor(view, 1)
    menu = getattr(d, "simulate_button", None)
    if menu is not None:  # Play, under the picture, shows the picked alert; no second play mark beside the title
        menu.hide()
    link = next((d.button_row.itemAt(i).widget() for i in range(d.button_row.count())
                 if isinstance(d.button_row.itemAt(i).widget(), QPushButton)
                 and d.button_row.itemAt(i).widget().objectName() == "ignoreLink"), None)
    if link is not None:  # (Petal 418) something to press: a plain raised button, as a bar's
        from sprigcast.app.card import BAR_BUTTON
        from PySide6.QtGui import QIcon

        link.setIcon(QIcon())
        link.setStyleSheet(theme.button_style(14, "0px 14px") + BAR_BUTTON)
    _sync(d)


def _sections(d, key: str) -> list[tuple[str, list[tuple[str, QWidget]], bool]]:
    _group, (_name, _on, _ref, sections) = d._list_entries[key]
    by_title = d._list_cards

    def find(title: str):
        for t in (title, tt(title)):  # SprigCast's own Style cards go by the words they show (as _tabify)
            if t in by_title and t not in d._list_placed:
                d._list_placed.add(t)
                return t, by_title[t]
        return None

    out = []
    for bar, cards, folded in sections:
        found = [f for f in (find(c) for c in cards) if f is not None]
        if found:
            out.append((bar, found, folded))
    rest_key, rest = d._list_rest
    if key == rest_key:
        out += [(title, [f], False) for title in rest for f in [find(title)] if f is not None]
    return out


def _flatten(d, title: str, frame: QWidget, sub: str | None) -> None:
    """A card with no card: its boxes on the pane. Its title goes (the bar over it says it), or becomes a small
    heading when several share a bar; the alert's own on/off is the list's."""
    frame.setStyleSheet(f"#{frame.objectName()} {{ background: transparent; border: none; }}")
    box = frame.layout()
    box.setContentsMargins(0, 0, 0, 0)
    head = box.itemAt(0).widget() if box.count() and box.itemAt(0).widget() is not None else None
    if head is None:  # a title line with buttons of its own (Style Rules' reset and fold): only its words go
        words = frame.findChild(QLabel, "sectionTitle")
        if words is not None and sub is None:
            words.hide()
        return
    label = head if isinstance(head, QLabel) else head.findChild(QLabel, "sectionTitle")
    if label is None or (isinstance(head, QLabel) and head.objectName() != "sectionTitle"):
        return
    if sub is None:  # the title line leaves the card (its switch, if it has one, stays the box that's saved)
        box.removeWidget(head)
        head.setParent(d._list_keep)
        return
    label.setText(tt(sub))
    label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; background: transparent;")


class _Pills:
    """An alert's step pills, one row or two, as one: chip(i) by step, chips() in order, one picked."""

    def __init__(self, rows: list) -> None:
        self.rows = rows

    def chips(self) -> list:
        return [chip for _s, pill in self.rows for chip in pill.group.buttons()]

    def chip(self, at: int):
        chips = self.chips()
        return chips[at] if 0 <= at < len(chips) else None

    def pick(self, at: int) -> None:
        for n, chip in enumerate(self.chips()):
            group = chip.group()
            group.setExclusive(False)
            chip.setChecked(n == at)
            group.setExclusive(True)

    def width(self) -> int:
        return max(pill.sizeHint().width() for _s, pill in self.rows)


def _make(d, key: str) -> QWidget:
    from sprigcast.app import icons

    page = QWidget()
    page.setObjectName("alertPage")
    page.setStyleSheet("#alertPage { background: transparent; }")
    col = QVBoxLayout(page)
    col.setContentsMargins(0, 0, 0, 0)
    col.setSpacing(0)
    page.sections = []
    page.tab = d._list_tab if hasattr(d, "_list_tab") else 0
    _group, (_name, on_key, _ref, _s) = d._list_entries[key]
    sections = _sections(d, key)
    if len(sections) > 1:
        # (Petal pc-08 rule B, user 12-25 "so that we dont have a long scrolling issue") the bars as numbered
        # steps: one shown at a time, so the alert's settings never run long
        from sprigcast.app.leaf_pops import crisp_pill
        from sprigcast.app.media_dialog import Choice

        # more than four steps (All Alerts has six) take two rows, so the page stays inside its column
        per = len(sections) if len(sections) <= 4 else -(-len(sections) // 2)
        picked = min(page.tab, len(sections) - 1)
        strip = QWidget()
        strip.setStyleSheet("background: transparent;")
        lines = QVBoxLayout(strip)
        lines.setContentsMargins(EDGE, 10, EDGE, 10)
        lines.setSpacing(6)
        pills = []
        for start in range(0, len(sections), per):
            part = sections[start:start + per]
            pill = crisp_pill(Choice([(start + i, f"{start + i + 1}  {tt(t)}") for i, (t, _c, _f) in enumerate(part)],
                                     picked if start <= picked < start + per else -1, pill=True))
            if not start <= picked < start + per:
                pill.group.setExclusive(False)
                for chip in pill.group.buttons():
                    chip.setChecked(False)
                pill.group.setExclusive(True)
            for chip in pill.group.buttons():
                chip.setMinimumHeight(30)
            line = QHBoxLayout()
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(pill)
            line.addStretch(1)
            lines.addLayout(line)
            pills.append((start, pill))
        col.addWidget(strip)
        page.step_pill = _Pills(pills)

        def to(i: int, page=page) -> None:
            page.tab = d._list_tab = i
            page.step_pill.pick(i)
            _sync(d)

        for start, pill in pills:
            pill.group.idClicked.connect(lambda local, start=start: to(start + local))
    for at, (bar_title, cards, folded) in enumerate(sections):
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        box = QVBoxLayout(inner)
        box.setContentsMargins(EDGE, 12, EDGE, 16)
        box.setSpacing(12)
        switches = getattr(d._cls, "card_switches", None) or {}
        if on_key and any(switches.get(t) == on_key for t, _f in cards):  # off, its words hide: say why, no gap
            page.off_note = QLabel(tr("This alert is off. Switch it on in the list to show it on stream."))
            page.off_note.setWordWrap(True)
            page.off_note.setStyleSheet(f"color: {theme.LABEL}; background: transparent;")
            box.addWidget(page.off_note)
        paged = folded and len(cards) > 1 and len(sections) > 1
        holders = []
        for n, (title, frame) in enumerate(cards):
            if title in getattr(d, "_unbuilt", {}):
                d._build_card(title)
            several = folded and len(cards) > 1
            _flatten(d, title, frame, d._list_sub.get(title, title) if several else None)  # (its title row holds Style's own switch)
            if paged:  # one card at a time, picked on a pill of their names (Fonts and Colors ran 500 px long)
                holder = QWidget()
                holder.setStyleSheet("background: transparent;")
                hold = QVBoxLayout(holder)
                hold.setContentsMargins(0, 0, 0, 0)
                hold.addWidget(frame)
                own = (getattr(d._cls, "card_switches", None) or {}).get(title)
                switch = d.fields.get(own) if own else None
                if switch is not None and hasattr(switch, "toggled"):
                    # (Petal) off, the page isn't a lone switch: one quiet line says what turning it on gives
                    note = QLabel(tr("Turn it on to give this alert its own text, card and accent colors."))
                    note.setWordWrap(True)
                    note.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; background: transparent;")
                    hold.addWidget(note)
                    note.setVisible(not switch.isChecked())
                    switch.toggled.connect(lambda on, note=note: note.setVisible(not on))
                holder.setVisible(n == 0)
                holders.append(holder)
                continue
            if n:
                box.addWidget(_line())
            box.addWidget(frame)
        if paged:
            from sprigcast.app.leaf_pops import crisp_pill
            from sprigcast.app.media_dialog import Choice

            sub = crisp_pill(Choice([(i, tt(d._list_sub.get(t, t))) for i, (t, _f) in enumerate(cards)], 0, pill=True))
            for chip in sub.group.buttons():
                chip.setMinimumHeight(28)
            sub.group.idClicked.connect(lambda i, hs=holders: [h.setVisible(j == i) for j, h in enumerate(hs)])
            box.addWidget(sub, 0, Qt.AlignmentFlag.AlignLeft)
            for holder in holders:
                box.addWidget(holder)
        if folded:
            bar = QPushButton(tt(bar_title))
            bar.setObjectName("alertFold")
            bar.setAutoDefault(False)
            bar.setCursor(Qt.CursorShape.PointingHandCursor)
            bar.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # the chevron at the right end
            bar.setIconSize(QSize(12, 12))
            bar.setStyleSheet(_bar_css("alertFold", at == 0).replace("text-align: left;", "text-align: right;"))
            opened = d._list_folds.get(bar_title, False)

            def show(on: bool, bar=bar, inner=inner, name=bar_title) -> None:
                d._list_folds[name] = on
                inner.setVisible(on)
                bar.setIcon(icons.pixmap("chevron-up" if on else "chevron-down", theme.TEXT_BRIGHT, 12))
                bar.setAccessibleName(tt(name))

            bar.clicked.connect(lambda _=False, show=show, name=bar_title: (show(not d._list_folds.get(name, False)),
                                                                          QTimer.singleShot(0, d, lambda: _sync(d))))
            show(opened)
        else:
            bar = QLabel(tt(bar_title))
            bar.setObjectName("alertBar")
            bar.setStyleSheet(_bar_css("alertBar", at == 0))
            bar.setIndent(0)  # (a label with a border indents its words 4 px: one left edge with the rows)
        col.addWidget(bar)
        col.addWidget(inner)
        page.sections.append((bar, inner, [f for _t, f in cards], bar_title if folded else None))
    col.addStretch(1)
    return page


def pick(d, key: str) -> None:
    """Show an alert's settings (made now, the first time) and have the Preview show that alert."""
    if key not in d._list_entries:
        return
    page = d._list_pages.get(key)
    fresh = page is None
    if fresh:
        page = d._list_pages[key] = _make(d, key)
        d._list_middle.addWidget(page)
    for k, other in d._list_pages.items():
        other.setVisible(k == key)
    for k, row in d._list_rows.items():
        row.setChecked(k == key)
    d._list_key = key
    group, (name, on_key, _ref, _sections) = d._list_entries[key]
    if on_key:  # (All Alerts keeps the last alert in the Preview)
        d._list_path = [group, name]
    if fresh:
        d._show_rows()  # its rows' own shown-or-not, now that they're made (this ends in _sync)
    else:
        _sync(d)
    d._list_scroll.verticalScrollBar().setValue(0)
    QTimer.singleShot(0, d, lambda: _show_row(d, key))
    QTimer.singleShot(0, d, lambda p=page: _fit_tight(d, p))


def _fit_tight(d, page: QWidget) -> None:
    """(Poppy, Spanish at 1024 x 768) words never cut: a step pill too wide drops its numbers and some padding,
    a Browse… with no room shows its folder alone, Copy Look to All Alerts gets smaller words."""
    import shiboken6

    if not shiboken6.isValid(d) or not shiboken6.isValid(page) or not page.isVisible():
        return
    pill = getattr(page, "step_pill", None)
    room = d._list_scroll.viewport().width() if getattr(d, "_list_scroll", None) is not None else page.width()
    if pill is not None and not getattr(pill, "numbers_only", False) and pill.width() > room - 2 * EDGE:
        for chip in pill.chips():  # first the numbers go, then the chips' padding; names stay whole
            chip.setText(chip.text().split("  ", 1)[-1])
            chip.setMinimumWidth(0)
            chip.setMinimumWidth(chip.sizeHint().width())
        if pill.width() > room - 2 * EDGE:
            for chip in pill.chips():
                chip.setStyleSheet(chip.styleSheet() + " QPushButton { padding-left: 6px; padding-right: 6px; }")
                chip.setMinimumWidth(0)
                chip.setMinimumWidth(chip.sizeHint().width())
        pill.numbers_only = True
        page.updateGeometry()
        QTimer.singleShot(0, d, lambda: _fit_tight(d, page))  # then the rest, at the page's real width
        return
    browse = {tr("Browse…"), tt("Browse…")}
    for button in page.findChildren(QPushButton):
        if button.text() in browse and button.isVisible() and button.width() < button.sizeHint().width():
            button.setToolTip(button.text())
            button.setText("")
    copy = getattr(d, "copy_look", None)
    if copy is not None and copy.isVisible() and copy.width() < copy.sizeHint().width():
        copy.setStyleSheet(theme.button_style(13, "6px 8px"))
        copy.setToolTip(copy.text())


def _show_row(d, key: str) -> None:
    import shiboken6

    if shiboken6.isValid(d) and key in d._list_rows:
        d._list_side.ensureWidgetVisible(d._list_rows[key], 0, ROW_H)


def _switched(d, on_key: str, on: bool) -> None:
    box = d.fields[on_key]  # (its card is made now if it wasn't: the switch on its title is the box that's saved)
    if bool(box.isChecked()) != on:
        box.setChecked(on)
    QTimer.singleShot(0, d, lambda: _sync(d))


def _sync(d) -> None:
    """After anything changed: a bar with nothing under it hides, a fold stays as it was left, the list's switches
    say what the form holds, and Play is for the alert picked."""
    import shiboken6

    if not shiboken6.isValid(d) or not hasattr(d, "_list_key"):
        return
    values = d.values()
    for key, row in d._list_rows.items():
        on_key = d._list_entries[key][1][1]
        if on_key and row.switch is not None and row.switch.isChecked() != bool(values.get(on_key, True)):
            row.switch.blockSignals(True)
            row.switch.setChecked(bool(values.get(on_key, True)))
            row.switch.blockSignals(False)
    page = d._list_pages.get(d._list_key)
    if page is not None:
        on_key = d._list_entries[d._list_key][1][1]
        note = getattr(page, "off_note", None)
        if note is not None:
            note.setVisible(not bool(values.get(on_key, True)))
        pill = getattr(page, "step_pill", None)
        for at, (bar, inner, frames, fold) in enumerate(page.sections):
            any_shown = any(not f.isHidden() for f in frames)
            if pill is not None:  # numbered steps: only the picked one, open (no folds)
                chip = pill.chip(at)
                if chip is not None:
                    chip.setVisible(any_shown)
                bar.setVisible(False)
                inner.setVisible(any_shown and at == page.tab)
                continue
            bar.setVisible(any_shown)
            inner.setVisible(any_shown and (fold is None or d._list_folds.get(fold, False)))
    d._focus_preview()
    path = d._list_path or []
    ref, on_key = next(((e[2], e[1]) for g, e in d._list_entries.values() if [g, e[0]] == path), ("", ""))
    off = bool(on_key) and not bool(values.get(on_key, True))
    if off and ref and d.preview_focus != ref:  # (Petal 418) the Preview shows the picked alert, faint while off
        d.preview_focus = ref
        if hasattr(getattr(d, "_grab", None), "focus"):
            d._grab.focus = ref
    view = getattr(d, "preview", None)
    if view is not None and getattr(view, "faded", None) is not off:
        view.faded = off
        view.update()
    play = getattr(d, "play", None)
    if play is not None:
        ready = bool(d.preview_focus) and not off and getattr(d, "_grab", None) is not None
        play.setEnabled(ready)
        what = " ".join(tt(p) for p in path)
        play.setToolTip(tr("Show a made-up {alert} in the Preview", alert=what) if ready
                        else tr("{alert} is off", alert=what) if path else "")


def _play(d) -> None:
    """The picked alert, with made-up data; one with amounts of its own (Exact Bits) asks which."""
    from sprigcast.app.source_preview import simulations_of

    focus, grab = d.preview_focus, getattr(d, "_grab", None)
    if not focus or grab is None:
        return
    sims = [s for s in simulations_of(d._cls, lambda: {**d._kept, **d.values()})
            if s[0] == focus or s[0].startswith(focus + ":")]
    if len(sims) < 2:
        grab.simulate(focus)
        return
    from sprigcast.app.menu_look import V1Menu

    menu = V1Menu("", d.play)
    menu.setProperty("menuPlain", True)
    for sim_id, label, _place in sims:
        menu.addAction(tt(label)).triggered.connect(lambda _=False, i=sim_id: grab.simulate(i))
    menu.exec(d.play.mapToGlobal(d.play.rect().bottomLeft()))


def _copy_look(d) -> None:
    """The picked alert's fonts and colours onto every other alert (kept once you Save)."""
    path = d._list_path
    if not path:
        return
    ref = next((entry[2] for group, entry in d._list_entries.values() if [group, entry[0]] == path), None)
    if ref is None:
        return
    new: dict[str, Any] = d._cls.copy_look({**d._kept, **d.values()}, ref)
    now = d.values()
    changed = {k: v for k, v in new.items() if k in now and now[k] != v}
    for key, value in changed.items():
        d.set_quietly(key, value)
    others = sum(1 for _g, e in d._list_entries.values() if e[1]) - 1
    d.copied.setText(tr("Copied {alert}'s fonts and colors to {n} alerts. Save keeps it.",
                        alert=" ".join(tt(p) for p in path), n=others))
    d.copied.show()
    d._show_rows()
