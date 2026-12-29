"""One Sprout on the Sprouts window's right (Petal's sprouts-page, -blocks and -test): When, Only If and Do. A row opens
its settings under itself, one at a time; blocks hold their own steps in an inset box; a grip drags a step anywhere it
may go. What's changed is written to the Sprout at once and saved a moment later (the window's commit)."""

from __future__ import annotations

import copy
import time
from typing import Any

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from sprigcast import sprouts
from sprigcast.app import sprout_boxes as boxes
from sprigcast.app import sprout_look as look
from sprigcast.app import sprout_words as words
from sprigcast.app import theme
from sprigcast.app.sprout_picker import line, pick_step, pick_when, scroll_area
from sprigcast.core.lang import tr, tt

SAVE_MS = 350
NO_SETTINGS = ("clip", "leave", "next", "end", "random", "together", "try")
_TESTED = ("reward", "command", "word", "money", "gift", "follow", "sub", "raid", "first", "share", "likes")


class Steps:
    """One list of steps on the page: where a dragged step can land."""

    def __init__(self, steps: list[dict], frame: QWidget, inside: tuple[str, ...]):
        self.steps, self.frame, self.inside, self.rows = steps, frame, inside, []


class StepRow(look.Row):
    """Grip, icon, name, what it's set to, Test, switch, arrow."""

    def __init__(self, page: Page, step: dict[str, Any], home: Steps, where: str, first: bool):
        super().__init__(look.ROW_H, first)
        self.page, self.step, self.home, self.where = page, step, home, where
        self.open = page.opened is step
        off = bool(step.get("off"))
        dim = theme.mix(theme.MUTED, theme.PANE_FILL, 0.35) if off else None
        self.grip = look.Mark("grip", 14, theme.MUTED)
        self.grip.setToolTip(tr("Drag to move"))
        self.grip.setCursor(Qt.CursorShape.OpenHandCursor)
        self.grip.installEventFilter(self)
        self.line.addWidget(self.grip)
        self.line.addWidget(look.Mark(words.step_icon(step), 17, dim))
        self.name = look.Words(words.step_label(step), "rowName")
        self.said = look.Words("", "rowWords", stretch=True)
        for label in (self.name, self.said):
            label.setProperty("off", "true" if off else "false")
        self.line.addWidget(self.name)
        self.line.addWidget(self.said, 1)
        self.marked = QLabel()  # how a test went for it
        self.marked.hide()
        self.line.addWidget(self.marked)
        self.fix = look.pill("Fix", high=26)
        self.fix.hide()
        self.fix.clicked.connect(self._fix)
        self.line.addWidget(self.fix)
        self.usual: list[QWidget] = []
        if step["kind"] in sprouts.BLOCKS and step["kind"] != "switch":
            self.usual.append(look.plus("Add", "Add a Step Inside", lambda: page.add_step(step["do"], (*home.inside, step["kind"]))))
        if self.open:
            copy_it, gone = look.bare("copy", "Duplicate"), look.bare("trash", "Delete")
            copy_it.clicked.connect(lambda: page.copy_step(self))
            gone.clicked.connect(lambda: page.delete_step(self))
            self.usual += [copy_it, gone]
        self.play = look.PlayButton("Test This Step")
        self.play.clicked.connect(lambda: page.test(only=self.where))
        self.switch = boxes.switch_box(not off, self._switched)
        self.switch.setAccessibleName(self.name.full)
        self.usual += [self.play, self.switch]
        for widget in self.usual:
            self.line.addWidget(widget)
        self.arrow = look.arrow_button("chevron-up" if self.open else "chevron-down", "Settings")
        self.arrow.clicked.connect(lambda: page.toggle(step))
        self.line.addWidget(self.arrow)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda: page.toggle(step))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda at: page.step_menu(self, self.mapToGlobal(at)))
        self.refresh()

    def refresh(self) -> None:
        """What it says, from the step as it is now."""
        plugin = sprouts.needs(self.step)
        said, missing = words.summary(self.step, self.page.garden)
        if plugin:
            said, missing = tt("Needs {plugin}", plugin=plugin), True
            self.fix.setText(tt("Add Plugin"))
        self.missing, self.plugin = missing, plugin
        if self.open and not plugin:
            said = ""
        self.said.say(said)
        name = "rowWarn" if missing and not self.step.get("off") else "rowWords"
        if self.said.objectName() != name:
            self.said.setObjectName(name)
            self.said.style().unpolish(self.said)
            self.said.style().polish(self.said)
        self.name.say(words.step_label(self.step))
        self.fix.setVisible(bool(plugin))

    def show_mark(self, mark: dict[str, Any] | None) -> None:
        went = (mark or {}).get("went", "")
        left = (mark or {}).get("until", 0) - time.monotonic()
        if went == "done" and left > 0.3:
            went = "run"
        self.tell("went", went if went in ("run", "bad") else "")
        for widget in self.usual:
            widget.setVisible(not went)
        self.refresh()
        self.marked.setVisible(went in ("run", "done"))
        dim = "true" if went == "left" or self.step.get("off") else "false"
        for label in (self.name, self.said):
            if label.property("off") != dim:
                label.setProperty("off", dim)
                label.style().unpolish(label)
                label.style().polish(label)
        if went == "run":
            self.marked.setText(tt("{n} s Left", n=max(1, round(left))) if left > 0.3 else "")
            self._style(self.marked, "rowName")
        elif went == "done":
            self.marked.setPixmap(look.icon("check", 17, theme.ACCENT).pixmap(17, 17))
        elif went in ("bad", "skip"):
            self._say(words.reason(mark.get("why", "")), "rowBad" if went == "bad" else "rowWarn")
            if not self.plugin:
                has_file = bool(self.step.get("file"))
                self.fix.setText(tt("Find It") if has_file else tt("Fix"))
                self.fix.setVisible(self.step["kind"] not in NO_SETTINGS and (has_file or self.missing))
        elif went == "left":
            self._say(tt("Left Out of Tests"), "rowWords")

    def _say(self, text: str, name: str) -> None:
        self.said.say(text)
        self._style(self.said, name)

    @staticmethod
    def _style(label: QLabel, name: str) -> None:
        if label.objectName() != name:
            label.setObjectName(name)
            label.style().unpolish(label)
            label.style().polish(label)

    def _fix(self) -> None:
        if self.plugin:
            self.page.add_plugin(self.plugin)
        elif self.step.get("file"):
            button = boxes.FileButton("text" if self.step["kind"] in ("line", "add_line") else self.step["kind"], self.step["file"])
            button.setParent(self)
            button.picked.connect(lambda _w, path: (self.step.update(file=path), self.page.changed(), self.page.redraw()))
            button.pick_file()
        elif self.page.opened is not self.step:
            self.page.toggle(self.step)

    def _switched(self, on: bool) -> None:
        if on:
            self.step.pop("off", None)
        else:
            self.step["off"] = True
        self.page.changed()
        self.page.redraw()

    def eventFilter(self, watched, event) -> bool:
        kind = event.type()
        if watched is self.grip and kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self.page.drag_from(self)
            return True
        if watched is self.grip and kind == QEvent.Type.MouseMove and self.page.dragging is self:
            self.page.drag_to(event.globalPosition().toPoint())
            return True
        if watched is self.grip and kind == QEvent.Type.MouseButtonRelease and self.page.dragging is self:
            self.page.drop()
            return True
        return super().eventFilter(watched, event)


class Page(QWidget):
    """The three cards. sprout is a copy the boxes write to; edited fires SAVE_MS after the last change."""

    edited = Signal()
    wants_plugin = Signal(str)
    wants_sign_in = Signal()
    tested = Signal(str)  # a run began

    def __init__(self, garden: words.Garden, main=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.garden, self.main = garden, main
        self.sprout: dict[str, Any] = {"id": "", "name": "", "when": [], "do": [], "only": [], "only_any": False, "on": True}
        self.opened: Any = None  # the step, the trigger or "only" whose settings are open
        self.testing: dict | None = None  # the trigger whose Name, Amount and Message are open
        self.rows: list[StepRow] = []
        self.whens: list[tuple[dict, look.Words, look.Words]] = []
        self.lists: list[Steps] = []
        self.dragging: StepRow | None = None
        self.marks: dict[str, dict] = {}
        self._drop: tuple[Steps, int] | None = None
        self._drawing = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroller = scroll_area(theme.BG)
        outer.addWidget(self.scroller)
        well = QWidget()
        well.setObjectName("sproutWell")
        well.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.col = QVBoxLayout(well)
        self.col.setContentsMargins(14, 14, 14, 14)
        self.col.setSpacing(12)
        self.scroller.setWidget(well)
        self.when_box, self.only_box, self.do_box = look.Panel("When"), look.Panel("Only If"), look.Panel("Do")
        for panel in (self.when_box, self.only_box, self.do_box):
            self.col.addWidget(panel)
        self.col.addStretch(1)
        self.when_box.line.addStretch(1)
        self.add_when_button = look.plus("Add", "Add a When", self.add_when)
        self.when_box.line.addWidget(self.add_when_button)
        self.only_words = look.Words("", "rowWords", stretch=True)
        self.only_box.line.addWidget(self.only_words, 1)
        self.add_only_button = look.plus("Add", "Add a Question", self.add_only)
        self.only_box.line.addWidget(self.add_only_button)
        self.only_box.bar.mousePressEvent = lambda _e: self.toggle("only") if self.sprout["only"] else self.add_only()
        self.only_box.bar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.do_box.line.addStretch(1)
        self.add_step_button = look.plus("Add Step", "Add a Step", lambda: self.add_step(self.sprout["do"], ()))
        self.do_box.line.addWidget(self.add_step_button)
        self.place = QFrame(well)  # where a dragged step would land
        self.place.setStyleSheet(f"background: {theme.ACCENT}; border: none; border-radius: 1px;")
        self.place.hide()
        self.saver = QTimer(self)
        self.saver.setSingleShot(True)
        self.saver.setInterval(SAVE_MS)
        self.saver.timeout.connect(self.edited.emit)

    # The page is what the boxes know as ctx ----------------------------------------------------------------------

    def changed(self) -> None:
        """Something was set: say it, and save soon."""
        if self._drawing:
            return
        self.marks = {}
        for row in self.rows:
            if row.property("went") or row.marked.isVisibleTo(row):
                row.show_mark(None)
            else:
                row.refresh()
        for when, name, said in self.whens:
            self._say_when(when, name, said)
        self._say_only()
        self.saver.start()

    def redraw(self) -> None:
        """Draw it again once whoever asked is done (a box may be asking about itself)."""
        QTimer.singleShot(0, self, self.draw)

    def add_plugin(self, plugin: str) -> None:
        self.wants_plugin.emit(plugin)

    def sign_in(self) -> None:
        self.wants_sign_in.emit()

    # Drawing -----------------------------------------------------------------------------------------------------

    def show_sprout(self, sprout: dict[str, Any], opened: Any = None) -> None:
        self.sprout, self.opened, self.testing, self.marks = sprout, opened, None, {}
        self.draw()
        self.scroller.verticalScrollBar().setValue(0)

    def draw(self) -> None:
        at = self.scroller.verticalScrollBar().value()
        self._drawing = True
        self.setUpdatesEnabled(False)
        try:
            for panel in (self.when_box, self.only_box, self.do_box):
                look.empty_box(panel.box)
            self.rows, self.whens, self.lists = [], [], []
            self._draw_whens()
            self._draw_only()
            top = Steps(self.sprout["do"], self.do_box, ())
            self.lists.append(top)
            for n, step in enumerate(self.sprout["do"]):
                self.do_box.box.addWidget(self._step(step, top, str(n), first=n == 0))
            self.do_box.alone(not self.sprout["do"])
            self.when_box.alone(not self.sprout["when"])
            for row in self.rows:
                if row.where in self.marks:
                    row.show_mark(self.marks[row.where])
        finally:
            self._drawing = False
            self.setUpdatesEnabled(True)
        self.col.activate()
        self.scroller.widget().adjustSize()
        self.scroller.verticalScrollBar().setValue(at)

    def toggle(self, what: Any) -> None:
        self.opened = None if self.opened is what else what
        self.testing = None
        self.redraw()

    # When --------------------------------------------------------------------------------------------------------

    def _draw_whens(self) -> None:
        for n, when in enumerate(self.sprout["when"]):
            opened = self.opened is when
            row = look.Row(46, n == 0, 14, 12)
            row.line.addWidget(look.Mark(words.WHEN_ICONS[when["kind"]], 17, logo=words.when_logo(when)))
            name, said = look.Words(words.when_label(when["kind"]), "rowName"), look.Words("", "rowWords", stretch=True)
            row.line.addWidget(name)
            row.line.addWidget(said, 1)
            play, out = look.PlayButton("Test This Trigger"), look.cross()
            play.clicked.connect(lambda _c=False, w=when: self._test_when(w))
            out.clicked.connect(lambda _c=False, w=when: self._remove_when(w))
            row.line.addWidget(play)
            row.line.addWidget(out)
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            row.clicked.connect(lambda w=when: self.toggle(w))
            self.when_box.box.addWidget(row)
            self.whens.append((when, name, said))
            self._say_when(when, name, said)
            if self.testing is when:
                self.when_box.box.addWidget(self._made_up(when))
            elif opened:
                editor = boxes.Editor(self, when, False)
                if not editor.boxes.is_empty():
                    self.when_box.box.addWidget(editor.boxes)

    def _say_when(self, when: dict, name: look.Words, said: look.Words) -> None:
        text, missing = words.summary(when, self.garden, step=False)
        needs = sprouts.when_needs(when)
        problem = "" if missing or needs else sprouts.why_not({**self.sprout, "when": [when]})
        if needs or problem:
            text, missing = tr(needs or problem).rstrip("."), True
        if when["kind"] == "hotkey":
            keys = getattr(getattr(self.main, "collection", None), "hotkeys", None) or {}
            text = keys.get(f"sprout:{self.sprout['id']}", "")
            text, missing = text or tt("Pick a Key"), not text
        name.say(words.when_label(when["kind"]))
        said.say(text)
        StepRow._style(said, "rowWarn" if missing else "rowWords")

    def _remove_when(self, when: dict) -> None:
        self.sprout["when"] = [w for w in self.sprout["when"] if w is not when]
        self.changed()
        self.redraw()

    def add_when(self) -> None:
        if len(self.sprout["when"]) >= sprouts.MOST_WHENS:
            return
        got = pick_when(self, self.window())
        if got is None:
            return
        when = sprouts.clean_when(got)
        if when["kind"] == "command" and sprouts.is_big(self.sprout["do"]):
            when["who"] = "moderators"  # it switches blooms or goes live: Mods, until you pick others
        self.sprout["when"].append(when)
        self.opened = when
        self.changed()
        self.draw()

    def _test_when(self, when: dict) -> None:
        if when["kind"] not in _TESTED:
            self.test(when=when)
            return
        self.testing, self.opened = (None if self.testing is when else when), None
        self.redraw()

    def _made_up(self, when: dict) -> QWidget:
        """Name, Amount and Message for a test of this trigger, those that fit."""
        form = boxes.Boxes()
        kind = when["kind"]
        given: dict[str, Any] = {"user": "CozyFern"}
        form.add("Name", boxes.text_box(given["user"], lambda v: given.update(user=v)), key="user")
        if kind in boxes.WITH_AMOUNT and kind != "reward":
            given["amount"] = max(int(when.get("least") or 0), 5)
            form.add("Amount", boxes.number_box(given["amount"], 0, 1e6, lambda v: given.update(amount=int(v)), True, 90), key="amount")
        if kind in boxes.WITH_WORDS:
            word = when.get("word") or ""
            given["text"] = f"!{word}" if word else (when.get("words") or "Hello!").split(",")[0]
            form.add("Message", boxes.text_box(given["text"], lambda v: given.update(text=v)), key="text")
        go = look.pill("Test", theme.APPLY_COLORS)
        go.clicked.connect(lambda: self.test(when=when, **given))
        form.add("", go, key="go")
        return form

    # Only If -----------------------------------------------------------------------------------------------------

    def _draw_only(self) -> None:
        asked = self.sprout["only"]
        opened = self.opened == "only" and bool(asked)
        self.only_box.alone(not opened)
        self._say_only()
        if opened:
            holder = look.clear_widget()
            col = QVBoxLayout(holder)
            col.setContentsMargins(14, 2, 10, 4)
            col.addWidget(boxes.question_rows(self, asked, self.sprout["only_any"], "", (), self._only_any, None, self._only_out, True))
            self.only_box.box.addWidget(holder)

    def _say_only(self) -> None:
        asked = self.sprout["only"]
        self.only_words.say(words.questions(asked, self.sprout["only_any"], self.garden) if asked else tt("Always"))
        self.add_only_button.setVisible(len(asked) < sprouts._MOST_ASKED)

    def add_only(self) -> None:
        self.sprout["only"].append({"test": "live", "op": "is", "left": "", "right": ""})
        self.opened = "only"
        self.changed()
        self.redraw()

    def _only_any(self, any_of: bool) -> None:
        self.sprout["only_any"] = any_of
        self.changed()
        self.redraw()

    def _only_out(self, at: int) -> None:
        del self.sprout["only"][at]
        self.changed()
        self.redraw()

    # Do ----------------------------------------------------------------------------------------------------------

    def _step(self, step: dict, home: Steps, where: str, first: bool) -> QWidget:
        holder = look.clear_widget()
        col = QVBoxLayout(holder)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        row = StepRow(self, step, home, where, first)
        home.rows.append((row, holder))
        self.rows.append(row)
        col.addWidget(row)
        inside = (*home.inside, step["kind"])
        if step["kind"] in sprouts.BLOCKS or step["kind"] == "until":
            self._block(step, col, inside, where, row.open)
        elif row.open:
            editor = boxes.Editor(self, step, True, home.inside)
            if not editor.boxes.is_empty():
                col.addWidget(editor.boxes)
        return holder

    def _block(self, step: dict, col: QVBoxLayout, inside: tuple[str, ...], where: str, opened: bool) -> None:
        kind = step["kind"]
        body = QVBoxLayout()
        body.setContentsMargins(look.NEST_LEFT, 0, 10, 0)
        body.setSpacing(6)
        col.addLayout(body)
        if opened and kind in ("repeat", "each"):
            body.addWidget(boxes.Editor(self, step, True, inside[:-1], left=0).boxes)
        if opened and kind == "if":
            body.addWidget(self._asked(step, "If", inside[:-1]))
        if kind == "until":
            if opened:
                body.addWidget(self._asked(step, "Until", inside[:-1], (("At Most", boxes.number_box(
                    step["most_s"], 0.5, sprouts.LONGEST_S, lambda v: self._put(step, "most_s", v)), "s"),)))
            return
        if kind == "switch":
            self._cases(step, body, inside, where, opened)
        else:
            self._nest(step["do"], body, inside, f"{where}.do.")
        if kind == "while" and opened:
            body.addWidget(self._asked(step, "While", inside[:-1], (("At Most", boxes.number_box(
                step["times"], 1, 1000, lambda v: self._put(step, "times", v), True), "times"),)))
        if kind in ("if", "try", "switch"):
            name = {"if": "Else", "try": "If It Fails", "switch": "Anything Else"}[kind]
            if step["else"] or opened or kind != "if":
                if opened and kind == "switch":
                    body.addWidget(line())
                self._part(name, body, lambda: self.add_step(step["else"], inside))
                self._nest(step["else"], body, inside, f"{where}.else.")
        if kind == "switch" and opened and len(step["cases"]) < sprouts.MOST_CASES:
            more = look.plus("Add Case", "Add a Case", lambda: self._new_case(step))
            last = QHBoxLayout()
            last.addWidget(more)
            last.addStretch(1)
            body.addLayout(last)
        body.addSpacing(6)

    def _part(self, name: str, body: QVBoxLayout, on: Any) -> QHBoxLayout:
        head = QHBoxLayout()
        head.setContentsMargins(6, 2, 0, 0)
        head.setSpacing(8)
        head.addWidget(look.Words(tt(name), "fieldName", stretch=True), 1)
        head.addWidget(look.plus("Add", "Add a Step Inside", on))
        body.addLayout(head)
        return head

    def _put(self, row: dict, name: str, value: Any) -> None:
        row[name] = value
        self.changed()

    def _asked(self, step: dict, lead: str, inside: tuple[str, ...], extra: tuple = ()) -> QWidget:
        def add() -> None:
            step["also"].append({"test": "live", "op": "is", "left": "", "right": ""})
            self.changed()
            self.redraw()

        def out(at: int) -> None:
            del step["also"][at - 1]
            self.changed()
            self.redraw()

        def any_of(on: bool) -> None:
            self._put(step, "any", on)
            self.redraw()
        return boxes.question_rows(self, [step, *step["also"]], step["any"], lead, inside, any_of, add, out, extra=extra)

    def _cases(self, step: dict, body: QVBoxLayout, inside: tuple[str, ...], where: str, opened: bool) -> None:
        if opened:
            body.addWidget(self._look_at(step, inside[:-1]))
        for n, case in enumerate(step["cases"]):
            if opened:
                body.addWidget(line())
            head = QHBoxLayout()
            head.setContentsMargins(6 if not opened else 0, 2, 0, 0)
            head.setSpacing(8)
            if opened:
                head.addWidget(boxes.pick_box([(o, tt(words.OP_WORDS[o])) for o in sprouts._OPS], case["op"],
                                              lambda v, c=case: self._put(c, "op", v)))
                head.addWidget(boxes.InsertLine(self, case["is"], lambda v, c=case: self._put(c, "is", v), 140, inside=inside[:-1]))
                head.addStretch(1)
            else:
                head.addWidget(look.Words(f"{tt(words.OP_WORDS[case['op']])} {words.shown(case['is']) or '?'}", "fieldName", stretch=True), 1)
            head.addWidget(look.plus("Add", "Add a Step Inside", lambda c=case: self.add_step(c["do"], inside)))
            if opened:
                out = look.cross("Remove This Case")
                out.clicked.connect(lambda _c=False, c=case: self._case_out(step, c))
                head.addWidget(out)
            body.addLayout(head)
            self._nest(case["do"], body, inside, f"{where}.c{n}.")

    def _look_at(self, step: dict, inside: tuple[str, ...]) -> QWidget:
        """Switch's Look At: what Insert has, as a list."""
        rows = [("{" + what + "}", words.chip_label(what)) for what, _s in boxes.fill_ins(self, inside)]
        for one in boxes.value_rows(self):
            rows.append((f"{{value:{one['name']}}}", words.value_label(one["name"])))
        rows += [(f"{{sap:{ref}}}", label) for ref, label, _now in boxes.saps()]
        form = boxes.Boxes(0, 0)
        form.add("Look At", boxes.pick_box(rows, step["left"], lambda v: self._put(step, "left", v), words.shown(step["left"])
                                           or tt("Pick One")), key="left", wide=True)
        return form

    def _new_case(self, step: dict) -> None:
        step["cases"].append({"op": "is", "is": "", "do": []})
        self.changed()
        self.redraw()

    def _case_out(self, step: dict, case: dict) -> None:
        step["cases"] = [c for c in step["cases"] if c is not case]
        self.changed()
        self.redraw()

    def _nest(self, steps: list[dict], body: QVBoxLayout, inside: tuple[str, ...], at: str) -> None:
        frame = QFrame()
        frame.setObjectName("sproutNest")
        rows = QVBoxLayout(frame)
        rows.setContentsMargins(1, 1, 1, 1)
        rows.setSpacing(0)
        home = Steps(steps, frame, inside)
        self.lists.append(home)
        for n, step in enumerate(steps):
            rows.addWidget(self._step(step, home, f"{at}{n}", first=n == 0))
        if not steps:
            none = look.Row(34, True, 14, 10)
            none.line.addWidget(look.Words(tt("No Steps Yet")))
            rows.addWidget(none)
        body.addWidget(frame)

    def add_step(self, steps: list[dict], inside: tuple[str, ...]) -> None:
        if len(steps) >= sprouts.MOST_STEPS:
            return
        got = pick_step(self, self.window(), inside)
        if got is None:
            return
        self.insert_step(steps, got, inside)

    def insert_step(self, steps: list[dict], got: dict[str, Any], inside: tuple[str, ...] = ()) -> dict | None:
        """Put a new step at the end, with a start that makes sense, and open it."""
        kind = got["kind"]
        if kind in ("spin", "flip", "shake", "tint", "brightness", "blur", "pixelate", "freeze", "glide") and not got.get("on"):
            first = self.garden.cameras if kind == "glide" else self.garden.screens
            first = first or self.garden.screens or [i for i, _n in self.garden.leaves]
            if len(self.garden.leaves) == 1 or first:
                got.update(on_kind="source", on=first[0])
        if kind == "mute" and self.garden.mics:
            got["sound"] = self.garden.mics[0]
        if kind == "switch":
            got["cases"] = [{"op": "is", "is": "", "do": []}]
        step = sprouts.clean_step(got, len(inside))
        if step is None:
            return None
        steps.append(step)
        self.opened = None if kind in NO_SETTINGS else step
        self.changed()
        self.draw()
        return step

    def step_menu(self, row: StepRow, at: QPoint) -> None:
        from sprigcast.app.menu_look import V1Menu, danger, row_icon

        menu = V1Menu(parent=self)
        steps, n = row.home.steps, self._at(row)
        menu.addAction(row_icon("copy"), tt("Duplicate")).triggered.connect(lambda: self.copy_step(row))
        up, down = menu.addAction(row_icon("redo"), tt("Move Up")), menu.addAction(row_icon("undo"), tt("Move Down"))
        up.setIcon(look.icons.icon("chevron-up", theme.TEXT, 16))
        down.setIcon(look.icons.icon("chevron-down", theme.TEXT, 16))
        up.setEnabled(n > 0)
        down.setEnabled(n < len(steps) - 1)
        up.triggered.connect(lambda: self._move(row.home, n, row.home, n - 1))
        down.triggered.connect(lambda: self._move(row.home, n, row.home, n + 2))
        menu.addSeparator()
        danger(menu.addAction(row_icon("trash", True), tt("Delete"))).triggered.connect(lambda: self.delete_step(row))
        menu.exec(at)
        menu.deleteLater()

    @staticmethod
    def _at(row: StepRow) -> int:
        return next((n for n, s in enumerate(row.home.steps) if s is row.step), -1)

    def copy_step(self, row: StepRow) -> None:
        if len(row.home.steps) < sprouts.MOST_STEPS:
            row.home.steps.insert(self._at(row) + 1, copy.deepcopy(row.step))
            self.changed()
            self.redraw()

    def delete_step(self, row: StepRow) -> None:
        del row.home.steps[self._at(row)]
        if self.opened is row.step:
            self.opened = None
        self.changed()
        self.redraw()

    # Dragging a step ---------------------------------------------------------------------------------------------

    def drag_from(self, row: StepRow) -> None:
        self.dragging, self._drop = row, None
        row.grip.setCursor(Qt.CursorShape.ClosedHandCursor)

    def _may_land(self, home: Steps, step: dict) -> bool:
        """Never inside itself, nor deeper than blocks go."""
        inner = sprouts.every_step([step])
        lists = [x for s in inner for x in (s.get("do"), s.get("else"), *(c["do"] for c in s.get("cases") or [])) if x is not None]
        if any(home.steps is x for x in lists):
            return False
        return step["kind"] not in sprouts.BLOCKS or len(home.inside) + _tall(step) <= sprouts.DEEPEST

    def drag_to(self, at: QPoint) -> None:
        """Show where it would land: the innermost list under the pointer that may hold it."""
        well = self.scroller.widget()
        view = self.scroller.viewport()
        y_in_view = view.mapFromGlobal(at).y()
        bar = self.scroller.verticalScrollBar()
        if y_in_view < 28:
            bar.setValue(bar.value() - 14)
        elif y_in_view > view.height() - 28:
            bar.setValue(bar.value() + 14)
        best: Steps | None = None
        for home in self.lists:  # (inner lists come after the ones they're in)
            inside = home.frame.rect().contains(home.frame.mapFromGlobal(at))
            if inside and self._may_land(home, self.dragging.step) and (best is None or len(home.inside) >= len(best.inside)):
                best = home
        if best is None:
            self._drop = None
            self.place.hide()
            return
        n = next((i for i, (_r, holder) in enumerate(best.rows) if holder.mapFromGlobal(at).y() < holder.height() / 2), len(best.rows))
        self._drop = (best, n)
        if best.rows:
            holder = best.rows[min(n, len(best.rows) - 1)][1]
            y = holder.mapTo(well, QPoint(0, 0 if n < len(best.rows) else holder.height())).y()
        else:
            y = best.frame.mapTo(well, QPoint(0, best.frame.height() - 2)).y()
        left = best.frame.mapTo(well, QPoint(0, 0)).x()
        self.place.setGeometry(left + 6, y - 1, best.frame.width() - 12, 3)
        self.place.raise_()
        self.place.show()

    def drop(self) -> None:
        row, self.dragging = self.dragging, None
        self.place.hide()
        if row is None:
            return
        row.grip.setCursor(Qt.CursorShape.OpenHandCursor)
        if self._drop is not None:
            self._move(row.home, self._at(row), *self._drop)

    def _move(self, home: Steps, at: int, to: Steps, n: int) -> None:
        """Step `at` of home goes before step n of to."""
        if at < 0 or (home.steps is to.steps and n in (at, at + 1)) or (home.steps is not to.steps and len(to.steps) >= sprouts.MOST_STEPS):
            return
        step = home.steps.pop(at)
        if home.steps is to.steps and n > at:
            n -= 1
        to.steps.insert(n, step)
        self.changed()
        self.redraw()

    # Test --------------------------------------------------------------------------------------------------------

    def test(self, only: str = "", when: dict | None = None, **given: Any) -> None:
        sprouts.RESULTS.pop(self.sprout["id"], None)
        self.marks = {}
        for row in self.rows:
            row.show_mark(None)
        self.testing = None
        run = sprouts.try_it(self.sprout, only, when, given.get("user", ""), given.get("amount"), given.get("text"))
        self.tested.emit(run)

    def show_marks(self, marks: dict[str, dict]) -> None:
        self.marks = dict(marks)
        for row in self.rows:
            row.show_mark(self.marks.get(row.where))

    def settle_marks(self) -> bool:
        """Say the time left again; whether any step is still going."""
        now = time.monotonic()
        going = False
        for row in self.rows:
            mark = self.marks.get(row.where)
            if mark and mark["went"] in ("run", "done") and (row.property("went") == "run" or mark.get("until", 0) > now):
                row.show_mark(mark)
                going = going or mark.get("until", 0) > now
        return going


def _tall(step: dict[str, Any]) -> int:
    """How many blocks deep a step is itself."""
    if step["kind"] not in sprouts.BLOCKS:
        return 0
    kids = [*(step.get("do") or []), *(step.get("else") or []), *(s for c in step.get("cases") or [] for s in c["do"])]
    return 1 + max((_tall(s) for s in kids), default=0)

