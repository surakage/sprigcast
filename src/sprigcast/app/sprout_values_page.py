"""Sprouts > My Values (Petal's sprouts-values): everything a Sprout can remember, what it is now, and + Add. A click on
a row opens its name, type and how long it's kept. What it is now is changed right there."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from sprigcast import sprout_values, sprouts
from sprigcast.app import sprout_boxes as boxes
from sprigcast.app import sprout_look as look
from sprigcast.app import sprout_words as words
from sprigcast.app import theme
from sprigcast.app.card import CardDialog
from sprigcast.app.sprout_picker import line, scroll_area
from sprigcast.chat_actions import ActionError
from sprigcast.core.lang import tr, tt

NAME_W, TYPE_W, KEEP_W = 220, 130, 100
FAR = 1e15


def _kinds() -> list[tuple[str, str]]:
    return [(k, tt(w)) for k, w in words.KIND_WORDS.items()]


def _lasts() -> list[tuple[str, str]]:
    return [(k, tt(w)) for k, w in words.LASTS_WORDS.items()]


def now_box(kind: str, value: str, on, wide: int = 250) -> QWidget:
    """A value in the box its type needs."""
    if kind == "yesno":
        return boxes.switch_box(value == "yes", lambda yes: on("yes" if yes else "no"))
    if kind in ("whole", "decimal"):
        return boxes.number_box(sprout_values.number(value, 0), -FAR, FAR, lambda v: on(words.number(v)), kind == "whole", 90)
    return boxes.text_box(value, on, wide=wide)


class _Form(CardDialog):
    """A flat pop-up: a name, rows between hairlines, Cancel and the green button."""

    def __init__(self, title: str, parent: QWidget | None):
        super().__init__(title, parent, width=500)
        self.flat_shell()
        self._card.setStyleSheet(self._card.styleSheet() + look.sheet("#popCard"))
        for scroll in self._card.findChildren(QScrollArea):  # its "background: transparent" reached every field inside it
            scroll.viewport().setStyleSheet("#qt_scrollarea_viewport { background: transparent; }")
        self.body.setContentsMargins(16, 6, 16, 6)
        self.body.setSpacing(0)
        self.why = QLabel()
        self.why.setObjectName("rowWarn")
        self.why.setWordWrap(True)
        self.why.hide()

    def row(self, name: str, box: QWidget, last: bool = False) -> QWidget:
        holder = look.clear_widget()
        holder.setMinimumHeight(52)
        across = QHBoxLayout(holder)
        across.setContentsMargins(0, 0, 0, 0)
        across.addWidget(look.Words(tt(name), "fieldName", stretch=True), 1)
        across.addWidget(box)
        self.body.addWidget(holder)
        if not last:
            self.body.addWidget(line())
        return holder

    def say(self, why: str) -> None:
        self.why.setText(words.reason(why))
        self.why.setVisible(bool(why))


class AddValue(_Form):
    """+ Add: Name, Type, Starts As, Each Viewer, Keep. made is its name after accept()."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Add a Value", parent)
        self.given: dict[str, Any] = {"name": "", "kind": "whole", "start": "", "each": False, "lasts": "always"}
        self.made = ""
        self.name = boxes.text_box("", lambda v: self.given.update(name=v), wide=210, most=40)
        self.row("Name", self.name)
        self.row("Type", boxes.pick_box(_kinds(), "whole", self._kind, wide=210))
        self.start = QWidget()
        self.start.setObjectName("sproutClear")
        self.start_line = QHBoxLayout(self.start)
        self.start_line.setContentsMargins(0, 0, 0, 0)
        self.start_row = self.row("Starts As", self.start)
        self.row("Each Viewer", boxes.switch_box(False, lambda on: self.given.update(each=on)))
        self.row("Keep", boxes.pick_box(_lasts(), "always", lambda v: self.given.update(lasts=v), wide=210), last=True)
        self.body.addWidget(self.why)
        self.add_buttons("Add")
        self._kind("whole")
        self.name.setFocus()

    def _kind(self, kind: str) -> None:
        self.given.update(kind=kind, start=sprout_values.STARTS[kind])
        look.empty_box(self.start_line)
        self.start_line.addWidget(now_box(kind, self.given["start"], lambda v: self.given.update(start=v), 210))
        self.start_row.setVisible(kind != "list")

    def accept(self) -> None:
        name = sprout_values.plain(self.given["name"])
        if name in {r["name"] for r in sprout_values.rows() if sprout_values.made(r["name"])}:
            self.say("another value is called that")
            return
        try:
            sprout_values.make(name, self.given["kind"], self.given["start"], self.given["each"], self.given["lasts"])
        except ActionError as exc:
            self.say(str(exc))
            return
        self.made = name
        super().accept()


def add_value(parent: QWidget | None) -> str:
    """The new value's name ("" when it was left)."""
    from sprigcast.app.modal import modal

    card = AddValue(parent)
    modal(card)
    card.deleteLater()
    return card.made


class Many(_Form):
    """What each viewer has, or what's in a list, to look through and change. rows() after accept()."""

    SHOWN = 100

    def __init__(self, title: str, given: list[tuple[str, str]], kind: str, parent: QWidget | None = None):
        super().__init__(title, parent)
        from sprigcast.app.sound_pickers import search_field

        self.kind = kind
        self.given = [list(g) for g in given]  # [key, value]; a list's items have no key
        self.items = kind == "list"
        top = QHBoxLayout()
        top.setContentsMargins(0, 8, 6, 8)  # (the rows' own right edge, beside the scroll bar)
        self.search = search_field("Search")
        self.search.textChanged.connect(lambda _t: self.fill())
        top.addWidget(self.search, 1)
        if self.items:
            top.addWidget(look.plus("Add", "Add to the List", self._add))
        self.body.addLayout(top)
        holder = look.clear_widget()
        self.list = QVBoxLayout(holder)
        self.list.setContentsMargins(0, 0, 6, 0)
        self.list.setSpacing(0)
        self.area = scroll_area()
        self.area.setWidget(holder)
        self.area.setFixedHeight(300)
        self.body.addWidget(self.area)
        self.add_buttons("Save")
        self.fill()

    def fill(self) -> None:
        look.empty_box(self.list)
        asked = self.search.text().lower().strip()
        shown = [g for g in self.given if asked in f"{g[0]} {g[1]}".lower()][:self.SHOWN]
        for n, one in enumerate(shown):
            row = look.Row(46, n == 0, 0, 0)
            if self.items:
                row.line.addWidget(boxes.text_box(one[1], lambda v, o=one: o.__setitem__(1, v.replace(",", "")), wide=380))
                row.line.addStretch(1)
                out = look.cross()
                out.clicked.connect(lambda _c=False, o=one: self._out(o))
                row.line.addWidget(out)
            else:
                row.line.addWidget(look.Words(one[0].partition(":")[2], "fieldName", stretch=True), 1)
                row.line.addWidget(now_box(self.kind, one[1], lambda v, o=one: o.__setitem__(1, v), 180))
            self.list.addWidget(row)
        if not shown:
            self.list.addWidget(look.Words(tt("Nothing Yet") if not asked else tt("Nothing Found")))
        self.list.addStretch(1)

    def _add(self) -> None:
        self.given.insert(0, ["", ""])
        self.search.clear()
        self.fill()

    def _out(self, one: list[str]) -> None:
        self.given = [g for g in self.given if g is not one]
        self.fill()

    def rows(self) -> list[tuple[str, str]]:
        return [(k, v) for k, v in self.given if k or v.strip()]


class ValuesPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        from sprigcast.app.sound_pickers import search_field

        self.opened = ""
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar = QWidget()
        bar.setObjectName("sproutPane")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        bar.setFixedHeight(50)
        top = QHBoxLayout(bar)
        top.setContentsMargins(16, 0, 10, 0)
        self.search = search_field("Search")
        self.search.setFixedWidth(240)
        self.search.setMinimumHeight(32)
        self.search.textChanged.connect(lambda _t: self.fill())
        top.addWidget(self.search)
        top.addStretch(1)
        self.add_button = look.plus("Add", "Add a Value", self.add)
        top.addWidget(self.add_button)
        outer.addWidget(bar)
        outer.addWidget(line())
        self.scroll = scroll_area(theme.BG)
        outer.addWidget(self.scroll, 1)
        well = QWidget()
        well.setObjectName("sproutWell")
        well.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        col = QVBoxLayout(well)
        col.setContentsMargins(14, 14, 14, 14)
        self.table = look.Panel()
        col.addWidget(self.table)
        col.addStretch(1)
        self.scroll.setWidget(well)
        self.back_up, self.restore_button, self.clear_button = look.pill("Back Up", high=34), look.pill("Restore", high=34), \
            look.pill("Clear", high=34)
        self.back_up.clicked.connect(self._back_up)
        self.restore_button.clicked.connect(self._restore)
        self.clear_button.clicked.connect(self._clear)

    def foot(self) -> list[QWidget]:
        """What goes at the foot's left while this page shows."""
        return [self.back_up, self.restore_button, self.clear_button]

    def fill(self) -> None:
        at = self.scroll.verticalScrollBar().value()
        self.setUpdatesEnabled(False)
        look.empty_box(self.table.box)
        asked = self.search.text().lower().split()
        rows = [r for r in sprout_values.rows() if all(w in r["name"] for w in asked)]
        if rows:
            head = look.Row(34, True, 45, 12)
            head.line.setSpacing(14)
            for name, wide in (("Name", NAME_W), ("Type", TYPE_W), ("Now", 0), ("Keep", KEEP_W)):
                label = look.Words(tt(name), stretch=not wide)
                if wide:
                    label.wide(wide)
                head.line.addWidget(label, 0 if wide else 1)
            ends = QWidget()  # (over the cross and the arrow)
            ends.setFixedWidth(look.cross().width() + 14 + look.arrow_button("chevron-down", "Settings").width())
            head.line.addWidget(ends)
            self.table.box.addWidget(head)
            for row in rows:
                self._row(row)
        else:
            none = look.Row(50, True, 14, 12)
            none.line.addWidget(look.Words(tt("Nothing Found") if asked else tt("No Values Yet"), "rowWords"))
            none.line.addStretch(1)
            self.table.box.addWidget(none)
        self.clear_button.setEnabled(bool(sprout_values.rows()))
        self.setUpdatesEnabled(True)
        self.scroll.widget().adjustSize()
        self.scroll.verticalScrollBar().setValue(at)

    def _row(self, row: dict[str, Any]) -> None:
        name, kind, opened = row["name"], row["kind"], self.opened == row["name"]
        line_ = look.Row(50, False, 14, 12)
        line_.line.setSpacing(14)
        line_.line.addWidget(look.Mark(words.KIND_ICONS[kind], 17))
        called = look.Words(words.value_label(name), "rowName", stretch=True)
        called.wide(NAME_W)
        typed = look.Words(tt(words.KIND_WORDS[kind]))
        typed.wide(TYPE_W)
        line_.line.addWidget(called)
        line_.line.addWidget(typed)
        line_.line.addWidget(self._now(row))
        line_.line.addStretch(1)
        keep = look.Words(tt(words.LASTS_WORDS[row["lasts"]]))
        keep.wide(KEEP_W)
        line_.line.addWidget(keep)
        out = look.cross("Delete")
        out.clicked.connect(lambda: self._forget(name))
        line_.line.addWidget(out)
        arrow = look.arrow_button("chevron-up" if opened else "chevron-down", "Settings")
        arrow.clicked.connect(lambda: self._toggle(name))
        line_.line.addWidget(arrow)
        line_.setCursor(Qt.CursorShape.PointingHandCursor)
        line_.clicked.connect(lambda: self._toggle(name))
        self.table.box.addWidget(line_)
        if opened:
            self.table.box.addWidget(self._settings(row))

    def _now(self, row: dict[str, Any]) -> QWidget:
        name, kind = row["name"], row["kind"]
        if row["each"]:
            button = look.pill("Viewers", high=28)
            button.setText(tt("{n} Viewers", n=words.count(row["viewers"])) if row["viewers"] != 1 else tt("1 Viewer"))
            button.clicked.connect(lambda: self._viewers(row))
            return button
        if row["lasts"] == "run":  # it's gone when its Sprout ends
            return self._start(row, 250)
        if kind == "list":
            many = sprout_values.items(row["now"])
            button = look.pill("Items", high=28)
            button.setText(tt("{n} Items", n=words.count(len(many))) if len(many) != 1 else tt("1 Item"))
            button.clicked.connect(lambda: self._items(row, many))
            return button
        return now_box(kind, row["now"], lambda v: self._set(name, v))

    def _set(self, name: str, value: str) -> None:
        try:
            sprouts.set_value(name, value)
        except ActionError:
            self.fill()  # (what it was)

    def _settings(self, row: dict[str, Any]) -> QWidget:
        form = boxes.Boxes(48)
        name, kind = row["name"], row["kind"]

        def make(**new: Any) -> None:
            self._make({**row, **new})
        called = boxes.text_box(words.value_label(name), lambda _v: None, wide=180, most=40)
        called.editingFinished.connect(lambda: self._rename(name, called.text()))
        form.add("Name", called)
        form.add("Type", boxes.pick_box(_kinds(), kind, lambda v: self._retype(row, v), wide=180))
        if kind != "list":
            form.add("Starts As", self._start(row, 180))
        form.add("Keep", boxes.pick_box(_lasts(), row["lasts"], lambda v: make(lasts=v), wide=180))
        if row["lasts"] != "run":
            form.add("Each Viewer", boxes.switch_box(row["each"], lambda on: self._each(row, on)))
        return form

    def _start(self, row: dict[str, Any], wide: int) -> QWidget:
        """The box for how it starts."""
        kind = row["kind"]
        start = now_box(kind, row["start"], lambda _v: None, wide)
        if kind == "yesno":
            start.toggled.connect(lambda on: self._make({**row, "start": "yes" if on else "no"}))
        elif kind in ("text", "list"):
            start.editingFinished.connect(lambda: start.text() != row["start"] and self._make({**row, "start": start.text()}))
        else:
            start.valueChanged.connect(lambda v: self._make({**row, "start": words.number(v)}))
        return start

    def _make(self, row: dict[str, Any]) -> None:
        try:
            sprout_values.make(row["name"], row["kind"], row["start"], row["each"], row["lasts"])
        except ActionError:
            pass  # (it stays as it was)
        self._later()

    def _later(self) -> None:
        QTimer.singleShot(0, self, self.fill)

    def _rename(self, old: str, new: str) -> None:
        new = sprout_values.plain(new)
        if new and new != old:
            try:
                sprouts.rename_value(old, new)
                self.opened = new
            except ActionError:
                pass  # (another has that name: this one keeps its own)
        self._later()

    def _asks(self, title: str, name: str, go: str, always: bool = True) -> bool:
        """Before something is lost, naming the Sprouts that use it."""
        from sprigcast.app import message

        used = sprouts.users_of(name) if name else []
        if not always and not used:
            return True
        said = tr("Used in: {names}", names=", ".join(used[:6])) if used else tr("No Sprout uses it.") if name else \
            tr("Every value goes back to how it starts.")
        return message.confirm(self.window(), title, said, tt(go), tt("Cancel"))

    def _retype(self, row: dict[str, Any], kind: str) -> None:
        name = row["name"]
        held = [row["now"]] if not row["each"] else list(sprout_values.of_viewers(name).values())
        lost = False
        for one in held:
            try:
                sprout_values.fit(kind, one or "")
            except ActionError:
                lost = True
        if not lost or self._asks("Change Its Type", name, "Change"):
            start = row["start"]
            try:
                sprout_values.fit(kind, start)
            except ActionError:
                start = sprout_values.STARTS[kind]
            self._make({**row, "kind": kind, "start": start})
        else:
            self._later()

    def _each(self, row: dict[str, Any], on: bool) -> None:
        if (row["viewers"] if row["each"] else row["now"] not in ("", row["start"])) and not self._asks("Start Over", row["name"], "Start Over"):
            self._later()
            return
        self._make({**row, "each": on})

    def _toggle(self, name: str) -> None:
        self.opened = "" if self.opened == name else name
        self._later()

    def _forget(self, name: str) -> None:
        if self._asks("Delete Value", name, "Delete"):
            sprout_values.forget(name)
            self._later()

    def add(self) -> None:
        name = add_value(self.window())
        if name:
            self.fill()

    def _viewers(self, row: dict[str, Any]) -> None:
        from sprigcast.app.modal import modal

        theirs = sprout_values.of_viewers(row["name"])
        most_first = sorted(theirs.items(), key=lambda kv: -sprout_values.number(kv[1], 0))
        card = Many(words.value_label(row["name"]), most_first, row["kind"], self.window())
        if modal(card):
            for key, value in card.rows():
                if value != theirs.get(key):
                    try:
                        sprout_values.keep_theirs(row["name"], key, sprout_values.fit(row["kind"], value))
                    except ActionError:
                        continue
        card.deleteLater()
        self.fill()

    def _items(self, row: dict[str, Any], many: list[str]) -> None:
        from sprigcast.app.modal import modal

        card = Many(words.value_label(row["name"]), [("", w) for w in many], "list", self.window())
        if modal(card):
            self._set(row["name"], ", ".join(v.strip() for _k, v in card.rows()))
        card.deleteLater()
        self.fill()

    def _back_up(self) -> None:
        got, _ = QFileDialog.getSaveFileName(self.window(), tt("Back Up"), "My Values.json", f"{tt('Files')} (*.json)")
        if got:
            sprout_values.back_up(got)

    def _restore(self) -> None:
        from sprigcast.app import message

        got, _ = QFileDialog.getOpenFileName(self.window(), tt("Restore"), "", f"{tt('Files')} (*.json)")
        if not got or not message.confirm(self.window(), "Restore Values", tr("The back-up takes the place of your values now."),
                                          tt("Restore"), tt("Cancel")):
            return
        try:
            sprout_values.restore(got)
        except ActionError as exc:
            message.warning(self.window(), tt("Restore Values"), words.reason(str(exc)))
        self.fill()

    def _clear(self) -> None:
        if self._asks("Clear Values", "", "Clear"):
            sprout_values.clear()
            self.fill()



