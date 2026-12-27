"""(Petal plugins10, user "Looks good" 12-27) a step that is a list of events, and one event opened.

    ┌ Twitch Alerts ───────────────────────────────────────────────┐     ┌ ‹ Twitch Alerts · Follow ──────────────┐
    │ (●) Follow   [{name} followed!     ] [Chime    ⌄]          › │ ──▶ │ Big Message        [{name} followed! ] │
    │ (●) Sub      [{name} subscribed!   ] [Fanfare  ⌄]          › │     │ Sound              [Chime ⌄]           │
    │ ( ) Redeem   [{name} redeemed …    ] [None     ⌄]          › │     │ More     Layout, text style, shadow  › │
    └──────────────────────────────────────────────────────────────┘     └────────────────────────────────────────┘

A plugin names it on its source class, by step title:

    event_lists = {"Twitch": ("Twitch Alerts", (
        {"name": "Follow", "on": "follow_on", "text": "follow_text", "sound": "follow_sound",
         "keys": ("follow_volume", "follow_media", "follow_comes"),      # the opened event's everyday rows
         "more": ("follow_layout", "follow_text_style"),                 # folded under More
         "more_words": "Layout, text style, shadow, position",           # More's short summary (else its first names)
         "volume": "follow_volume",                                      # how loud Play plays the sound
         "sample": "twitch:follow"},                                     # what the Preview plays while it's open
        ...))}

The step's own keys (in `steps`) should hold every key named here, so none falls to the pop-up's More step.

Every box is still the pop-up's own field (SettingsDialog._field), so values, Save and the Preview work as before. In
the list, the switch is the event's own one; the message and the sound are a second box tied both ways to the
real one, which stands in the opened event as its Big Message and Sound rows. The title of an opened event is the
way back to its list.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt

ROW_H = 52  # an event's row in the list
NAME_W = 104  # its name, beside the switch (then as wide as the list's longest name)
NAME_LEAST = 64
SOUND_W = 144  # its sound pick
ARROW_W = 30
SOUND_CHIP_W = 100  # a file sound's small button in the list: the message takes the rest
BACK_ICON = 16  # the back link's chevron


def lists_of(cls: type) -> dict[str, tuple[str, tuple]]:
    return dict(getattr(cls, "event_lists", None) or {})


def page_keys(event: dict[str, Any]) -> list[str]:
    """The opened event's rows: its message and sound first, then its own keys (each once)."""
    out: list[str] = []
    for key in (event.get("text"), event.get("sound"), *(event.get("keys") or ())):
        if key and key not in out:
            out.append(key)
    return out


def lazy_keys(cls: type) -> set[str]:
    """Keys of every list's opened pages and More folds (not the list rows' switch, message and sound): made the
    first time their event opens."""
    out: set[str] = set()
    for _title, (_list, events) in lists_of(cls).items():
        for event in events:
            shown = {event.get("on"), event.get("text"), event.get("sound")}
            out.update(k for k in (*page_keys(event), *(event.get("more") or ())) if k and k not in shown)
    return out


def keys_of(events) -> list[str]:
    """Every key a list's events use, each once."""
    out: list[str] = []
    for event in events:
        for key in (event.get("on"), *page_keys(event), *(event.get("more") or ())):
            if key and key not in out:
                out.append(key)
    return out


def _inner(widget: QWidget, kind):
    if isinstance(widget, kind):
        return widget
    return widget.findChild(kind) if widget is not None else None


def mirror(real: QWidget | None) -> QWidget | None:
    """A second box for the list row, kept in step with the real one both ways (a drop-down, else a words box)."""
    combo = _inner(real, QComboBox) if real is not None else None
    if combo is not None:
        twin = QComboBox()
        for i in range(combo.count()):
            twin.addItem(combo.itemIcon(i), combo.itemText(i), combo.itemData(i))
        twin.setCurrentIndex(combo.currentIndex())
        twin.setStyleSheet(combo.styleSheet())  # (Petal) the same line chevron as every other pick
        busy = [False]

        def follow(source: QComboBox, target: QComboBox):
            def go(index: int) -> None:
                if busy[0]:
                    return
                busy[0] = True
                target.setCurrentIndex(index)
                busy[0] = False
            return go
        combo.currentIndexChanged.connect(follow(combo, twin))
        twin.currentIndexChanged.connect(follow(twin, combo))
        twin.real = combo
        return twin
    edit = _inner(real, QLineEdit) if real is not None else None
    if edit is not None:
        twin = QLineEdit(edit.text())
        twin.setPlaceholderText(edit.placeholderText())
        if edit.maxLength() < 32767:
            twin.setMaxLength(edit.maxLength())
        twin.setCursorPosition(0)
        busy = [False]

        def copy(target: QLineEdit):
            def go(text: str) -> None:
                if busy[0] or target.text() == text:
                    return
                busy[0] = True
                target.setText(text)
                target.setCursorPosition(0)
                busy[0] = False
            return go
        edit.textChanged.connect(copy(twin))
        twin.textChanged.connect(copy(edit))
        twin.real = edit
        return twin
    return None


def _arrow(name: str, tip: str) -> QPushButton:
    from sprigcast.app import icons

    button = QPushButton()
    button.setObjectName("eventArrow")
    button.setIcon(icons.icon(name, theme.LABEL, 14))
    button.setFixedSize(ARROW_W, ARROW_W)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    button.setStyleSheet(f"#eventArrow {{ background: transparent; border: none; border-radius: {ARROW_W // 2}px; }}"
                         f"#eventArrow:hover {{ background: {theme.RAISED}; }}")
    return button


class EventRow(QWidget):
    """One event in the list: its switch, name, message and sound, and the arrow that opens it."""

    def __init__(self, name: str, switch: QWidget | None, text: QWidget | None, sound: QWidget | None, opened):
        super().__init__()
        self.setObjectName("eventRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"#eventRow {{ background: transparent; border: none;"
                           f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        self.setFixedHeight(ROW_H)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.switch, self.text, self.sound = switch, text, sound
        if switch is not None:
            row.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self.words = QLabel(tt(name))
        self.words.setFixedWidth(NAME_W)
        self.words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        row.addWidget(self.words)
        if text is not None:
            text.setMinimumWidth(0)
            if isinstance(text, QLineEdit):  # a long message shows whole on hover
                text.setToolTip(text.text())
                text.textChanged.connect(text.setToolTip)
            row.addWidget(text, 1)
        else:
            row.addStretch(1)
        if sound is not None:
            sound.setFixedWidth(SOUND_CHIP_W if isinstance(sound, QPushButton) else SOUND_W)
            row.addWidget(sound)
        self.arrow = _arrow("chevron-right", tr("Open {name}").replace("{name}", tt(name)))
        self.arrow.clicked.connect(opened)
        row.addWidget(self.arrow)


def sound_chip(real: QWidget | None) -> QPushButton | None:
    """(Thyme 12-27) a sound that is a file, in the list: a small button with the file's name (or "Add Sound") that
    opens the pop-up's own picker. The message gets the row's room; the path box stays in the opened event."""
    from pathlib import Path

    if real is None:
        return None
    edit = _inner(real, QLineEdit)
    browse = real.findChild(QPushButton) if not isinstance(real, QLineEdit) else None
    if edit is None:
        return None
    chip = QPushButton()
    chip.setObjectName("soundChip")
    chip.setStyleSheet(theme.button_style(13, "5px 12px"))
    chip.setCursor(Qt.CursorShape.PointingHandCursor)
    chip.setAutoDefault(False)
    if browse is not None:
        chip.clicked.connect(browse.click)

    def show(text: str) -> None:
        name = Path(text).stem if text.strip() else ""
        words = name or tt("Add Sound")
        chip.setText(chip.fontMetrics().elidedText(words, Qt.TextElideMode.ElideRight, SOUND_CHIP_W - 30))
        chip.setToolTip(text or tr("Pick a sound for this alert"))
    edit.textChanged.connect(show)
    show(edit.text())
    chip.real = edit
    return chip


def sound_path(cls, value) -> str:
    """The file a sound pick plays: the plugin's own `sound_file(value)` (a sound library), else the value when it
    is a file."""
    import os

    find = getattr(cls, "sound_file", None)
    if callable(find):
        try:
            return str(find(value) or "")
        except Exception:  # noqa: BLE001 (a sound that can't be found just can't be played)
            return ""
    return str(value) if value and os.path.isfile(str(value)) else ""


def _with_play(dialog, key: str, widget: QWidget, event: dict) -> QWidget:
    """(Petal plugins10) the opened event's Sound: its pick, and a sky Play beside it to hear it."""
    from sprigcast.app import icons

    play = QPushButton(tt("Play"))
    play.setObjectName("eventPlay")
    play.setIcon(icons.icon("pack:play", "#081a33", 12))
    play.setStyleSheet(theme.button_style(14, "6px 14px") + theme.APPLY_COLORS)
    play.setCursor(Qt.CursorShape.PointingHandCursor)
    play.setAutoDefault(False)
    play.setToolTip(tr("Hear this sound"))

    def value():
        return dialog.values().get(key)

    def ready(*_a) -> None:
        play.setEnabled(bool(sound_path(dialog._cls, value())))

    def hear() -> None:
        path = sound_path(dialog._cls, value())
        if not path:
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

        player = getattr(dialog, "_event_player", None)
        if player is None:  # made the first time Play is pressed, kept with the pop-up
            player = QMediaPlayer(dialog)
            player.setAudioOutput(QAudioOutput(player))
            dialog._event_player = player
        loud = dialog.values().get(event.get("volume") or "", 100)
        try:
            player.audioOutput().setVolume(max(0.0, min(1.0, float(loud) / 100)))
        except (TypeError, ValueError):
            player.audioOutput().setVolume(1.0)
        player.stop()
        player.setSource(QUrl.fromLocalFile(path))
        player.play()
    play.clicked.connect(hear)
    combo = _inner(widget, QComboBox)
    edit = _inner(widget, QLineEdit)
    if combo is not None:
        combo.currentIndexChanged.connect(ready)
    elif edit is not None:
        edit.textChanged.connect(ready)
    ready()
    holder = QWidget()
    line = QHBoxLayout(holder)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(10)
    line.addWidget(widget)
    line.addWidget(play)
    holder.play = play
    return holder


FILE_KEYS = ("media", "_sound", "_picture", "_video", "file", "path")  # a file row: its path box and Browse…


def choose_file(key: str, widget: QWidget | None) -> QWidget | None:
    """(Petal plugins10) a file row as one plain "Choose a File" button, showing the file's name once one is
    picked, with a small × to clear it. The path box stays (hidden): it is still the field that's saved."""
    from pathlib import Path

    folder = key == "folder" or key.endswith("_folder")
    if widget is None or isinstance(widget, (QComboBox, QLineEdit)) or not (folder or key.endswith(FILE_KEYS)):
        return None
    edit = widget.findChild(QLineEdit)
    browse = widget.findChild(QPushButton)
    if edit is None or browse is None:
        return None
    edit.hide()
    browse.hide()
    pick = QPushButton()
    pick.setObjectName("chooseFile")
    pick.setStyleSheet(theme.button_style(14, "6px 14px"))
    pick.setCursor(Qt.CursorShape.PointingHandCursor)
    pick.setAutoDefault(False)
    pick.clicked.connect(browse.click)  # the pop-up's own picker, with the same file types
    clear = QPushButton()
    clear.setObjectName("clearFile")
    theme.make_cross(clear, 26)  # the app's one × (a Clear keeps the plain disc)
    clear.setCursor(Qt.CursorShape.PointingHandCursor)
    clear.setAutoDefault(False)
    clear.setToolTip(tr("Clear"))
    clear.setAccessibleName(tr("Clear"))
    clear.clicked.connect(lambda _=False: edit.setText(""))

    def show(text: str) -> None:
        name = Path(text).name if text.strip() else ""
        pick.setText(name if name else tt("Choose a Folder" if folder else "Choose a File"))
        pick.setToolTip(text)
        clear.setVisible(bool(name))
    edit.textChanged.connect(show)
    show(edit.text())
    line = widget.layout()
    line.addStretch(1)
    line.addWidget(pick)
    line.addWidget(clear)
    widget.choose = pick
    widget.clear_file = clear
    return widget


class EventList:
    """A step's event list and its opened events, in the step's own panel (the dialog keeps it by step title)."""

    def __init__(self, dialog, frame: QWidget, head: QHBoxLayout, inner: QVBoxLayout, title: str, events, made,
                 label):

        self.dialog, self.frame, self.title, self._made, self._label = dialog, frame, title, made, label
        self.events = [e for e in events if e.get("name")]
        self.words = getattr(frame, "title_words", None)
        if self.words is not None:
            self.words.setText(tt(title))  # the panel's bar names the list ("Twitch Alerts"), not the step
        self.back_link = QPushButton()
        self.back_link.setObjectName("eventBack")
        self.back_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_link.setAutoDefault(False)
        self.back_link.setToolTip(tr("Back to {list}").replace("{list}", tt(title)))
        self.back_link.setStyleSheet(
            f"#eventBack {{ background: transparent; border: none; padding: 3px 0px 0px 0px; text-align: left;"
            f" color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: 14px; }}"
            f"#eventBack:hover {{ color: {theme.ACCENT}; }}")
        self.back_link.setFixedHeight(26)  # (Thyme) the panel title's own box (plugin_steps.panel_card), same line
        from sprigcast.app import icons

        self.back_link.setIcon(icons.icon("chevron-left", theme.TEXT_BRIGHT, BACK_ICON))  # (Petal) reads as a button
        self.back_link.setIconSize(QSize(BACK_ICON, BACK_ICON))
        self.back_link.clicked.connect(self.back)
        self.back_link.hide()
        at = head.indexOf(self.words) if self.words is not None else 0
        head.insertWidget(max(0, at), self.back_link, 1)

        self.list_page = QWidget()
        rows = QVBoxLayout(self.list_page)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        inner.addWidget(self.list_page)
        self.rows: list[EventRow] = []
        self.pages: list[QWidget] = []
        self.folds: list[tuple[QPushButton, QWidget] | None] = []
        for i, event in enumerate(self.events):
            switch = made.get(event.get("on") or "")
            real_sound = made.get(event.get("sound") or "")
            sound = mirror(real_sound) if _inner(real_sound, QComboBox) is not None else sound_chip(real_sound)
            row = EventRow(event["name"], switch, mirror(made.get(event.get("text") or "")), sound,
                           lambda _=False, n=i: self.open(n))
            rows.addWidget(row)
            self.rows.append(row)
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(0, 0, 0, 0)
            from sprigcast.app import settings_parts

            lay.setSpacing(settings_parts.ROW_GAP)
            page.hide()
            inner.addWidget(page)
            self.pages.append(page)
            self.folds.append(None)
            unmade = [k for k in (*page_keys(event), *(event.get("more") or ()))
                      if k not in made and k in getattr(dialog, "_lazy_values", {})]
            if unmade and hasattr(dialog, "_unbuilt"):
                # (Thyme 12-27: Alerts made 1,118 boxes and took 3.7 s to open) an event's page and its More are
                # made the first time it opens, or a box of it is asked for; values() keeps theirs till then
                name = f"event:{title}:{i}"
                dialog._unbuilt[name] = lambda n=i: self._fill(n)
                dialog._planned[name] = unmade
                for key in unmade:
                    dialog._card_of_key[key] = name
                page.lazy_name = name
            else:
                self._fill(i)
        if self.rows:  # the names' column as wide as the longest name here ("Partner Hello"), no wider
            from PySide6.QtGui import QFont, QFontMetrics

            bold = QFont(self.rows[0].words.font())
            bold.setWeight(QFont.Weight.Bold)
            widest = max(QFontMetrics(bold).horizontalAdvance(r.words.text()) for r in self.rows) + 6
            for r in self.rows:
                r.words.setFixedWidth(max(NAME_LEAST, widest))
        self.shown: int | None = None
        frame.event_list = self

    def _fill(self, index: int) -> None:
        """The event's own rows (and its More fold) into its page, its boxes made now if they weren't."""
        from sprigcast.app import plugin_steps

        dialog, made, event, page = self.dialog, self._made, self.events[index], self.pages[index]
        lazy = getattr(dialog, "_lazy_values", {})
        defaults = getattr(dialog._cls, "defaults", None) or {}
        for key in (*page_keys(event), *(event.get("more") or ())):
            if key not in made and key in lazy and key in defaults:
                made[key] = dialog._field(key, defaults[key], lazy[key])
        lay = page.layout()
        for key in page_keys(event):
            if key in made:
                widget = made[key]
                if key == event.get("sound"):
                    widget = _with_play(dialog, key, choose_file(key, widget) or widget, event)
                elif key != event.get("text"):
                    widget = choose_file(key, widget) or widget
                lay.addWidget(plugin_steps._row(dialog, key, widget, self._label))
        more = [k for k in (event.get("more") or ()) if k in made]
        self.folds[index] = self._fold(lay, event, more, self._label) if more else None
        if getattr(page, "lazy_name", None):  # made after the pop-up was: the panel look and even rows, as built
            holder = self.folds[index][1] if self.folds[index] is not None else None
            if holder is not None:
                for frame in holder.findChildren(QWidget, "sectionCard"):
                    plugin_steps.panel_card(frame)
            for part in (page, holder):
                if part is None:
                    continue
                for row in part.findChildren(QWidget, "setRow"):
                    row.setStyleSheet(row.styleSheet() + " QFrame#setRow { border: none; background: transparent; }")
                plugin_steps.panel_rows(self.frame.parentWidget() or part)
                plugin_steps._even_rows(part)
                plugin_steps._even_units(part)
            dialog._show_rows()

    def _fold(self, lay: QVBoxLayout, event: dict, more: list[str], label):
        """More, at the foot of an opened event: its short summary, and the rest under it once opened."""
        from sprigcast.app import plugin_steps, settings_parts

        bar = QPushButton()
        bar.setObjectName("eventMore")
        bar.setCheckable(True)
        bar.setAutoDefault(False)
        bar.setCursor(Qt.CursorShape.PointingHandCursor)
        bar.setStyleSheet("#eventMore { background: transparent; border: none; padding: 0px;"
                          " min-height: 46px; max-height: 46px; }")  # (as tall as the rows above it)
        line = QHBoxLayout(bar)
        line.setContentsMargins(2, 0, 4, 0)
        line.setSpacing(10)
        name = QLabel(tt("More"))
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        line.addWidget(name)
        line.addStretch(1)
        words = event.get("more_words") or ", ".join(self.dialog._name(k) for k in more[:4])
        summary = QLabel(tt(words) if event.get("more_words") else words)
        summary.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; background: transparent;")
        line.addWidget(summary)
        from sprigcast.app import icons

        chevron = QLabel()
        chevron.setPixmap(icons.pixmap("chevron-right", theme.LABEL, 14))
        line.addWidget(chevron)
        for part in (name, summary, chevron):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(bar)
        # (Petal) opened, More's rows stand in a panel of their own under the event's, with its own tinted bar
        held = QWidget()
        held.setStyleSheet("background: transparent;")
        wrap = QVBoxLayout(held)
        wrap.setContentsMargins(0, 0, 0, 0)  # (the event panel's own foot is the gap)
        panel, box, head = plugin_steps._step_card(None, "More")
        fold = _arrow("chevron-up", tr("Fold More"))  # (Petal) the folded row becomes this bar: it folds it again
        fold.clicked.connect(lambda _=False: bar.setChecked(False))
        head.addWidget(fold)
        if getattr(self.dialog, "_flat", False):
            from sprigcast.app.card import flatten_section

            panel.setProperty("flatDone", True)
            flatten_section(panel)
        wrap.addWidget(panel)
        inner = QWidget()
        rows = QVBoxLayout(inner)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(settings_parts.ROW_GAP)
        box.addWidget(inner)
        for key in more:
            rows.addWidget(plugin_steps._row(self.dialog, key, choose_file(key, self._made[key]) or self._made[key], label))
        held.hide()
        column = self.frame.parentWidget().layout() if self.frame.parentWidget() is not None else None
        if column is not None and column.indexOf(self.frame) >= 0:
            column.insertWidget(column.indexOf(self.frame) + 1, held)
        else:
            lay.addWidget(held)
        self.dialog.__dict__.setdefault("event_more_panels", []).append((held, self.frame))

        def toggled(on: bool) -> None:
            held.setVisible(on)
            bar.setVisible(not on)  # "More" once: open, it is the panel's own bar
            summary.setVisible(not on)
            chevron.setPixmap(icons.pixmap("chevron-down" if on else "chevron-right", theme.LABEL, 14))
            self._refit()
        bar.toggled.connect(toggled)
        return bar, held

    def open(self, index: int) -> None:
        """The event's own rows in the panel; its title goes back to the list. The Preview plays that event."""
        if not 0 <= index < len(self.pages):
            return
        name = getattr(self.pages[index], "lazy_name", None)
        if name and name in getattr(self.dialog, "_unbuilt", {}):
            self.dialog._build_card(name)
        self.list_page.hide()
        for i, page in enumerate(self.pages):
            page.setVisible(i == index)
        event = self.events[index]
        self.back_link.setText(tt(self.title) + " · " + tt(event["name"]))
        self.back_link.show()
        if self.words is not None:
            self.words.hide()
        self.shown = index
        sample = event.get("sample")
        if sample and getattr(self.dialog, "preview_focus", None) != sample:
            self.dialog.preview_focus = sample
            grab = getattr(self.dialog, "_grab", None)
            if grab is not None and hasattr(grab, "focus"):
                grab.focus = sample
        show_copy(self.dialog)
        self._refit()

    def back(self) -> None:
        """Back to the list (the opened event's More folds again)."""
        for page in self.pages:
            page.hide()
        for fold in self.folds:
            if fold is not None and fold[0].isChecked():
                fold[0].setChecked(False)
        self.list_page.show()
        self.back_link.hide()
        if self.words is not None:
            self.words.show()
        self.shown = None
        show_copy(self.dialog)
        self._refit()

    def _refit(self) -> None:
        from sprigcast.app import plugin_steps

        for part in (*self.pages, self.list_page, self.frame, getattr(self.dialog, "step_stack", None)):
            if part is not None:
                part.updateGeometry()  # as the tabs do when one changes: the step's new height reaches the pop-up
        QTimer.singleShot(0, self.dialog, lambda: plugin_steps._fit_height(self.dialog))  # (gone with the pop-up)


def build(dialog, frame: QWidget, head: QHBoxLayout, inner: QVBoxLayout, spec: tuple, made: dict, label) -> EventList:
    title, events = spec
    return EventList(dialog, frame, head, inner, title, events, made, label)


def copy_foot(dialog, cls) -> None:
    """Copy Look to All, a plain button at the left of the foot (Petal and Bramble, 12-27) while an event is open, for a
    plugin with copy_look(settings, the event's `sample`) -> {key: value}."""
    if not callable(getattr(cls, "copy_look", None)) or not lists_of(cls):
        return
    button = QPushButton(tt("Copy Look to All Alerts"))
    button.setStyleSheet(theme.button_style(14, "6px 14px"))
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAutoDefault(False)
    button.clicked.connect(lambda _=False: copy_look(dialog))
    at = 1 if getattr(dialog, "ignore_link", None) is not None else 0
    dialog.button_row.insertWidget(at, button)
    dialog.copied = QLabel("")  # says it's done, beside the button
    dialog.copied.setStyleSheet(f"color: {theme.LABEL}; font-weight: 700; background: transparent;")
    dialog.button_row.insertWidget(at + 1, dialog.copied)
    dialog.copy_look = button
    stack = getattr(dialog, "step_stack", None)
    if stack is not None:
        stack.currentChanged.connect(lambda _i: show_copy(dialog))
    show_copy(dialog)


def open_event(dialog) -> dict | None:
    """The event open on the step you're on, or None."""
    page = getattr(getattr(dialog, "step_stack", None), "currentWidget", lambda: None)()
    for frame in getattr(dialog, "step_cards", {}).values():
        events = getattr(frame, "event_list", None)
        if events is not None and events.shown is not None and (page is None or page.isAncestorOf(frame)):
            return events.events[events.shown]
    return None


def show_copy(dialog) -> None:
    button = getattr(dialog, "copy_look", None)
    if button is not None:
        button.setVisible(open_event(dialog) is not None)
        dialog.copied.hide()


def copy_look(dialog) -> None:
    """The open event's fonts and colours onto every other one (kept with Save)."""
    event = open_event(dialog)
    if event is None:
        return
    now = dialog.values()
    new: dict[str, Any] = dialog._cls.copy_look({**dialog._kept, **now}, event["sample"])
    for key, value in new.items():
        if key in now and now[key] != value:
            dialog.set_quietly(key, value)
    dialog.copied.setText(tt("Copied"))
    dialog.copied.show()
    dialog._show_rows()
