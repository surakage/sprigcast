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

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.core.lang import tr, tt

ROW_H = 52  # an event's row in the list
NAME_W = 104  # its name, beside the switch
SOUND_W = 144  # its sound pick
ARROW_W = 30


def lists_of(cls: type) -> dict[str, tuple[str, tuple]]:
    return dict(getattr(cls, "event_lists", None) or {})


def page_keys(event: dict[str, Any]) -> list[str]:
    """The opened event's rows: its message and sound first, then its own keys (each once)."""
    out: list[str] = []
    for key in (event.get("text"), event.get("sound"), *(event.get("keys") or ())):
        if key and key not in out:
            out.append(key)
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
        row.setSpacing(12)
        self.switch, self.text, self.sound = switch, text, sound
        if switch is not None:
            row.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self.words = QLabel(tt(name))
        self.words.setFixedWidth(NAME_W)
        self.words.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-weight: 700; background: transparent;")
        row.addWidget(self.words)
        if text is not None:
            row.addWidget(text, 1)
        else:
            row.addStretch(1)
        if sound is not None:
            sound.setFixedWidth(SOUND_W)
            row.addWidget(sound)
        self.arrow = _arrow("chevron-right", tr("Open {name}").replace("{name}", tt(name)))
        self.arrow.clicked.connect(opened)
        row.addWidget(self.arrow)


class EventList:
    """A step's event list and its opened events, in the step's own panel (the dialog keeps it by step title)."""

    def __init__(self, dialog, frame: QWidget, head: QHBoxLayout, inner: QVBoxLayout, title: str, events, made,
                 label):
        from sprigcast.app import plugin_steps

        self.dialog, self.frame, self.title, self._made = dialog, frame, title, made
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
            f"#eventBack {{ background: transparent; border: none; padding: 0px; text-align: left;"
            f" color: {theme.TEXT_BRIGHT}; font-weight: 800; font-size: {theme.SECTION_TITLE_PX}px; }}"
            f"#eventBack:hover {{ color: {theme.ACCENT}; }}")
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
            row = EventRow(event["name"], switch, mirror(made.get(event.get("text") or "")),
                           mirror(made.get(event.get("sound") or "")), lambda _=False, n=i: self.open(n))
            rows.addWidget(row)
            self.rows.append(row)
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(0, 0, 0, 0)
            from sprigcast.app import settings_parts

            lay.setSpacing(settings_parts.ROW_GAP)
            for key in page_keys(event):
                if key in made:
                    lay.addWidget(plugin_steps._row(dialog, key, made[key], label))
            more = [k for k in (event.get("more") or ()) if k in made]
            self.folds.append(self._fold(lay, event, more, label) if more else None)
            page.hide()
            inner.addWidget(page)
            self.pages.append(page)
        self.shown: int | None = None
        frame.event_list = self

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
        held = QWidget()
        rows = QVBoxLayout(held)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(settings_parts.ROW_GAP)
        for key in more:
            rows.addWidget(plugin_steps._row(self.dialog, key, self._made[key], label))
        held.hide()
        lay.addWidget(held)

        def toggled(on: bool) -> None:
            held.setVisible(on)
            summary.setVisible(not on)
            chevron.setPixmap(icons.pixmap("chevron-down" if on else "chevron-right", theme.LABEL, 14))
            self._refit()
        bar.toggled.connect(toggled)
        return bar, held

    def open(self, index: int) -> None:
        """The event's own rows in the panel; its title goes back to the list. The Preview plays that event."""
        if not 0 <= index < len(self.pages):
            return
        self.list_page.hide()
        for i, page in enumerate(self.pages):
            page.setVisible(i == index)
        event = self.events[index]
        self.back_link.setText("‹ " + tt(self.title) + " · " + tt(event["name"]))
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
