"""A Moderation filter's Settings (Petal pc-08 mod-filter-settings-*.png): the shared plugin pop-up, built in.

Steps left (Quick Start: the numbers and what happens; a filter with a list gets the list as its own step of cards;
last, Who It Skips), settings middle, the preview right (two chat lines: one that passes, one it catches), the On
switch in the head and no trash (it's built in). Numbers are typed, never slid. The foot: Reset (this filter's own
defaults, shown to keep or not), Cancel, Save."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from sprigcast.app import theme
from sprigcast.app import mod_filters as mf
from sprigcast.app.moderation_pages import mini_x
from sprigcast.core.lang import tr, tt


class WordCards(QWidget):
    """(Petal "the list as cards") one card per line, two across, each with a small x; the last a dashed + Add that
    becomes a box. Holds the list as text, one entry a line (text(), setText(), textChanged), as the frame wants.
    covered: (Blocked Words) the list starts hidden under a Show button, as today's tab does."""

    textChanged = Signal(str)
    own_row = True  # (the frame) the whole width, no name beside it

    def __init__(self, text: str, icon: str = "pack:block", covered: bool = False, across: int = 2, big: bool = False):
        super().__init__()
        self._icon, self._across, self._big = icon, max(1, across), big
        self._items = [line.strip() for line in str(text or "").splitlines() if line.strip()]
        self.setStyleSheet(f"#wordCard {{ background: {theme.RAISED}; border: 1px solid {theme.PANE_LINE};"
                           " border-radius: 10px; }"
                           f"#wordAdd {{ background: transparent; border: 1px dashed {theme.MUTED};"
                           f" border-radius: 10px; color: {theme.ACCENT}; font-weight: 800; }}")
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 4, 0, 4)
        box.setSpacing(8)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(10)
        box.addLayout(self.grid)
        self.cover = None
        if covered:
            self.cover = QPushButton(tt("Show Words"))
            self.cover.setStyleSheet(theme.button_style(16, "0px 16px") + "QPushButton { min-height: 34px; max-height: 34px; }")
            self.cover.setFixedHeight(34)
            self.cover.setCursor(Qt.CursorShape.PointingHandCursor)
            note = QLabel(tr("{n} words, hidden so they're not on your screen.", n=len(self._items)))
            note.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; background: transparent;")
            self._note = note
            box.addWidget(note)
            box.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignLeft)
            self.cover.clicked.connect(self._uncover)
        self._fill()

    def _uncover(self) -> None:
        self.cover.hide()
        self._note.hide()
        self.cover = None
        self._fill()

    def text(self) -> str:
        return "\n".join(self._items)

    def setText(self, text: str) -> None:  # noqa: N802
        self._items = [line.strip() for line in str(text or "").splitlines() if line.strip()]
        self._fill()

    def _fill(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        if self.cover is not None:
            return
        for i, entry in enumerate(self._items):
            self.grid.addWidget(self._card(entry), i // self._across, i % self._across)
        add = QPushButton("+ " + tt("Add"))
        add.setObjectName("wordAdd")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.setFixedHeight(40)
        add.clicked.connect(lambda: self._adding(add))
        n = len(self._items)
        self.grid.addWidget(add, n // self._across, n % self._across)
        for column in range(self._across):
            self.grid.setColumnStretch(column, 1)

    def _card(self, entry: str) -> QFrame:
        from sprigcast.app import icons

        card = QFrame()
        card.setObjectName("wordCard")
        card.setFixedHeight(40)
        line = QHBoxLayout(card)
        line.setContentsMargins(12, 0, 6, 0)
        line.setSpacing(8)
        if self._icon:
            mark = QLabel()
            mark.setPixmap(icons.pixmap(self._icon, theme.TEXT, 16))
            mark.setStyleSheet("background: transparent;")
            line.addWidget(mark)
        name = QLabel(entry)
        size = 24 if self._big else 13  # (Petal) an emote reads at about 24 px
        name.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; font-size: {size}px; font-weight: 700; background: transparent;")
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        name.setMinimumWidth(40 if self._big else 120)
        name.setToolTip(entry)
        line.addWidget(name, 1)
        cross = mini_x()
        cross.setFixedSize(QSize(26, 26))
        cross.setCursor(Qt.CursorShape.PointingHandCursor)
        cross.setToolTip(tr("Take Off the List"))
        cross.setStyleSheet(f"QPushButton {{ background: transparent; border: none; color: {theme.MUTED};"
                            " font-size: 16px; font-weight: 700; min-height: 24px; max-height: 24px; padding: 0px; margin: 0px; }"
                            f"QPushButton:hover {{ color: {theme.TEXT_BRIGHT}; }}")
        cross.clicked.connect(lambda _=False, e=entry: self._remove(e))
        line.addWidget(cross)
        return card

    def _remove(self, entry: str) -> None:
        if entry in self._items:
            self._items.remove(entry)
            self._fill()
            self.textChanged.emit(self.text())

    def _adding(self, add: QPushButton) -> None:
        at = self.grid.indexOf(add)
        row, column, _rs, _cs = self.grid.getItemPosition(at)
        add.deleteLater()
        field = QLineEdit()
        field.setPlaceholderText(tt("Type, then press Enter"))
        field.setFixedHeight(40)
        self.grid.addWidget(field, row, column)
        field.setFocus()

        def done() -> None:
            words = field.text().strip()
            if words and words.lower() not in (e.lower() for e in self._items):
                self._items.append(words)
                self.textChanged.emit(self.text())
            self._fill()

        field.returnPressed.connect(done)


STEP_NAMES = {"bot_phrases": "Lines", "bot_sales": "Phrases", "words": "Words", "sites": "Sites"}
LIST_ICONS = {"bot_phrases": "pack:skull", "bot_sales": "pack:ticker", "words": "pack:block", "sites": "pack:globe"}


def filter_class(rule: str, s: dict[str, Any]) -> type:
    """The filter as a store plugin's class, so the shared frame lays it out (steps, typed numbers, preview)."""
    from sprigcast.chat import automod

    name, icon, keys, listed = mf.FILTERS[rule]
    own = (s.get("rule_actions") or {}).get(rule) or {}
    action, seconds = str(own.get("action") or "default"), int(own.get("seconds") or 0)
    values: dict[str, Any] = {k: s.get(k, automod.DEFAULTS.get(k)) for k in keys}
    values["then"] = action
    values["seconds"] = seconds or int(s.get("timeout_s") or 60)
    values["warning"] = str((s.get("rule_warnings") or {}).get(rule) or s.get("warning") or "")
    if listed:
        values[listed] = "\n".join(s.get(listed) or [])
    for k in mf.TRUST_KEYS:
        values[k] = s.get(k, automod.DEFAULTS.get(k))
    takes_own = rule in getattr(automod, "OWN_ACTION_RULES", ())
    quick = tuple(keys) + (("then", "seconds", "warning") if takes_own else ())
    steps = [("Quick Start", quick)]
    if listed:
        steps.append((STEP_NAMES[listed], (listed,)))
    steps.append(("Who It Skips", mf.TRUST_KEYS))
    typed = {k: (*automod.LIMITS[k], 1) for k in keys if k in automod.LIMITS}
    typed["seconds"] = (10, automod.LONGEST_TIMEOUT_S, 10)
    typed["regular_streams"] = (*automod.LIMITS["regular_streams"], 1)
    own_fields = {}
    if listed:
        own_fields[listed] = lambda text, _dialog, k=listed: WordCards(text, LIST_ICONS[k], covered=k == "words")

    def sample(cls, settings, simulation=None):
        return mf.two_lines(rule, settings)

    attrs = {
        "__module__": "sprigcast.store.mod_filters",  # (the shared frame is for store plugins' pop-ups)
        "label": tt(name), "kind": "mod_filter", "rule": rule, "defaults": values, "labels": dict(mf.LABELS),
        "units": dict(mf.UNITS), "typed": typed, "steps": tuple(steps),
        "panel_titles": {"Quick Start": "Catch", **({STEP_NAMES[listed]: name} if listed else {})},
        "step_bars": {"then": "Then"}, "own_fields": own_fields,
        "choices": {"then": [("default", "Repeat Offenders" if s.get("ladder") else "Default"), *mf.ACTIONS]},
        "shows_when": {"seconds": ("then", ("timeout",)), "warning": ("then", ("warn",))},
        "preview": True, "sample": classmethod(sample), "icon": icon, "sliders": (), "pick_pills": ("then",),
    }
    return type(f"Filter_{rule}", (), attrs)


def defaults_of(rule: str) -> dict[str, Any]:
    """This filter's own keys as Auto Mod comes (Reset)."""
    from sprigcast.chat import automod

    base = dict(automod.DEFAULTS)
    base["rules"] = dict(automod.DEFAULTS["rules"])
    return base


def to_settings(rule: str, values: dict[str, Any], on: bool) -> dict[str, Any]:
    """The pop-up's values back as Auto Mod's keys (this filter's own only)."""
    _name, _icon, keys, listed = mf.FILTERS[rule]
    s = mf.settings()
    out: dict[str, Any] = {k: values[k] for k in keys if k in values}
    for k in mf.TRUST_KEYS:
        if k in values:
            out[k] = values[k]
    if listed and listed in values:
        out[listed] = [line.strip() for line in str(values[listed]).splitlines() if line.strip()]
    rules = dict(s.get("rules") or {})
    rules[rule] = bool(on)
    out["rules"] = rules
    then = str(values.get("then") or "")
    from sprigcast.chat import automod

    if then and rule in getattr(automod, "OWN_ACTION_RULES", ()):  # (Fir) "default" takes the filter's own out
        out["rule_actions"] = {rule: {"action": then,
                                      "seconds": int(values.get("seconds") or 0) if then == "timeout" else 0}}
        out["rule_warnings"] = {rule: str(values.get("warning") or "") if then == "warn" else ""}
    return out


def _automod_defaults() -> dict[str, Any]:
    from sprigcast.chat import automod

    return automod.DEFAULTS


def open_filter(parent: QWidget, rule: str, start: dict[str, Any] | None = None) -> bool:
    """The filter's pop-up; True when it was saved."""
    from sprigcast.app import plugin_steps
    from sprigcast.app.modal import modal
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.app.source_preview import SampleGrab

    s = start or mf.settings()
    cls = filter_class(rule, s)
    on = {"value": bool((s.get("rules") or {}).get(rule))}
    plugin_steps.FRAME_HOOKS.clear()
    plugin_steps.FRAME_HOOKS.update(on=on["value"], switch=lambda now: on.update(value=bool(now)))
    try:
        dialog = SettingsDialog(cls.label, dict(cls.defaults), dict(cls.defaults), parent, cls=cls,
                                grab=SampleGrab(cls))
    finally:
        plugin_steps.FRAME_HOOKS.clear()
    _own_mark(dialog, cls.icon)
    reset = QPushButton(tt("Reset"))
    reset.setStyleSheet(theme.button_style(15, "0px 16px") + "QPushButton { min-height: 32px; max-height: 32px; }")
    reset.setFixedHeight(32)
    reset.setCursor(Qt.CursorShape.PointingHandCursor)
    reset.setAutoDefault(False)
    reset.setToolTip(tr("Put back this filter's own settings as SprigCast comes (nothing keeps until Save)"))
    asked = {"reset": False}
    reset.clicked.connect(lambda: (asked.update(reset=True), dialog.reject()))
    if getattr(dialog, "button_row", None) is not None:
        dialog.button_row.insertWidget(0, reset)
        dialog.button_row.insertStretch(1, 1)
    modal(dialog)
    if asked["reset"]:
        return open_filter(parent, rule, {**mf.settings(), **defaults_of(rule),
                                          "rules": {**(mf.settings().get("rules") or {})}})
    if dialog.result() != dialog.DialogCode.Accepted:
        return False
    mf.keep(to_settings(rule, dialog.values(), on["value"]))
    return True


def _own_mark(dialog, icon: str) -> None:
    """The head's line icon: the filter's own (the frame picks a store plugin's by its file name)."""
    from sprigcast.app.menu_look import line_mark

    head = getattr(dialog, "_head", None)
    line = head.layout() if head is not None else None
    mark = line.itemAt(0).widget() if line is not None and line.count() else None
    if isinstance(mark, QLabel):
        line_mark(mark, icon, 18, theme.TEXT_BRIGHT)


def open_ladder(parent: QWidget) -> bool:
    """Repeat Offenders' Settings: its steps, how long until they start over (Auto Mod's ladder keys)."""
    from sprigcast.app.modal import modal
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.chat import automod

    s = mf.settings()
    steps = list(s.get("ladder_steps") or automod.LADDER)
    values: dict[str, Any] = {"ladder_reset_s": int(s.get("ladder_reset_s") or 86400) // 3600,
                              "warning": str(s.get("warning") or "")}
    keys = []
    for i in range(4):
        step = steps[i] if i < len(steps) else {"action": "", "seconds": 0}
        values[f"step_{i}"] = str(step.get("action") or "")
        values[f"step_{i}_s"] = int(step.get("seconds") or 600)
        keys += [f"step_{i}", f"step_{i}_s"]
    picks = [("", "None")] + [(a, w) for a, w in mf.ACTIONS if a != "observe"]
    attrs = {
        "__module__": "sprigcast.store.mod_filters", "label": tt("Repeat Offenders"), "kind": "mod_filter",
        "defaults": values, "steps": (("Quick Start", tuple(keys)), ("Start Over", ("ladder_reset_s", "warning"))),
        "panel_titles": {"Quick Start": "Steps"},
        "labels": {**{f"step_{i}": mf._nth(i + 1) for i in range(4)},
                   **{f"step_{i}_s": "For" for i in range(4)}, "ladder_reset_s": "Start Over After",
                   "warning": "Warning"},
        "units": {**{f"step_{i}_s": "s" for i in range(4)}, "ladder_reset_s": "h"},
        "typed": {**{f"step_{i}_s": (10, automod.LONGEST_TIMEOUT_S, 10) for i in range(4)},
                  "ladder_reset_s": (1, 720, 1)},
        "choices": {f"step_{i}": picks for i in range(4)},
        "shows_when": {f"step_{i}_s": (f"step_{i}", ("timeout",)) for i in range(4)},
        "sliders": (),
    }
    cls = type("RepeatOffenders", (), attrs)
    dialog = SettingsDialog(cls.label, dict(values), dict(values), parent, cls=cls)
    _own_mark(dialog, "pack:stopwatch")
    modal(dialog)
    if dialog.result() != dialog.DialogCode.Accepted:
        return False
    got = dialog.values()
    new_steps = [{"action": got[f"step_{i}"], "seconds": int(got[f"step_{i}_s"]) if got[f"step_{i}"] == "timeout"
                  else 0} for i in range(4) if got.get(f"step_{i}")]
    mf.keep({"ladder_steps": new_steps or [dict(step) for step in automod.LADDER],
             "ladder_reset_s": int(got["ladder_reset_s"]) * 3600, "warning": str(got.get("warning") or "")})
    return True


def keys_popup(parent: QWidget, title: str, icon: str, values: dict[str, Any], steps: tuple, labels: dict[str, str],
               units: dict[str, str] | None = None, typed: dict[str, tuple] | None = None, on: bool | None = None,
               choices: dict | None = None, panel_titles: dict | None = None,
               own_fields: dict | None = None, sample=None, reset: dict[str, Any] | None = None,
               extra: dict[str, Any] | None = None, tweak=None, remove=None,
               remove_words: str = "Delete") -> tuple[dict[str, Any], bool] | None:
    """A card's Settings (Bot Defense, a game, a note) in the same frame: (values, on) when saved, else None.
    sample(values) -> QImage: a Preview with Test beside the steps. reset: what Reset puts back (Reset shows)."""
    from sprigcast.app import plugin_steps
    from sprigcast.app.modal import modal
    from sprigcast.app.settings_dialog import SettingsDialog

    attrs = {"__module__": "sprigcast.store.mod_filters", "label": tt(title), "kind": "mod_filter",
             "defaults": dict(values), "steps": steps, "labels": labels, "units": units or {}, "typed": typed or {},
             "choices": choices or {}, "panel_titles": panel_titles or {}, "sliders": (),
             "own_fields": own_fields or {}, **(extra or {})}  # extra: more frame names (off_at_zero, joined...)
    grab = None
    if sample is not None:
        attrs.update(preview=True, sample=classmethod(lambda cls, settings, simulation=None: sample(settings)))
    cls = type("ModCard", (), attrs)
    if sample is not None:
        from sprigcast.app.source_preview import SampleGrab

        grab = SampleGrab(cls)
    state = {"on": bool(on)}
    plugin_steps.FRAME_HOOKS.clear()
    if on is not None:
        plugin_steps.FRAME_HOOKS.update(on=bool(on), switch=lambda now: state.update(on=bool(now)))
    if remove is not None:  # remove(): a red trash beside On (Delete, after the pop-up closes)
        plugin_steps.FRAME_HOOKS["remove"] = remove
    try:
        dialog = SettingsDialog(cls.label, dict(values), dict(values), parent, cls=cls, grab=grab)
    finally:
        plugin_steps.FRAME_HOOKS.clear()
    _own_mark(dialog, icon)
    trash = getattr(dialog, "frame_trash", None)
    if trash is not None:
        trash.setToolTip(tr(remove_words))
        trash.setAccessibleName(tr(remove_words))
    if tweak is not None:  # tweak(dialog): a caller's own touch (a trash beside On, a box's thousands)
        tweak(dialog)
    asked = {"reset": False}
    if reset is not None and getattr(dialog, "button_row", None) is not None:
        again = QPushButton(tt("Reset"))
        again.setStyleSheet(theme.button_style(15, "0px 16px") + "QPushButton { min-height: 32px; max-height: 32px; }")
        again.setFixedHeight(32)
        again.setCursor(Qt.CursorShape.PointingHandCursor)
        again.setAutoDefault(False)
        again.setToolTip(tr("Put back the settings as SprigCast comes (nothing keeps until Save)"))
        again.clicked.connect(lambda: (asked.update(reset=True), dialog.reject()))
        dialog.button_row.insertWidget(0, again)
        dialog.button_row.insertStretch(1, 1)
    modal(dialog)
    if asked["reset"]:
        return keys_popup(parent, title, icon, {**values, **reset}, steps, labels, units, typed, state["on"]
                          if on is not None else None, choices, panel_titles, own_fields, sample, reset, extra, tweak,
                          remove, remove_words)
    if dialog.result() != dialog.DialogCode.Accepted:
        return None
    return dialog.values(), state["on"]
