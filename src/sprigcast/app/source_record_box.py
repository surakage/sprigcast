"""Settings → Recording: Leaf record (was Source record), a second file without the leaves you pick."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.audio_page import has_sound
from sprigcast.app.card import CardDialog
from sprigcast.core.lang import tr, tt
from sprigcast.core.scene import SceneCollection

SUMMARY_NAMES = 4  # names said on the page before "and N more"


def pickable(collection: SceneCollection) -> list:
    """What a source record can leave out: anything placed in a bloom (a whole sprig too) and every sound."""
    placed = {item.source for scene in collection.scenes if scene.kind == "show" for item in scene.items}
    return [s for s in collection.sources
            if s.id in placed or (has_sound(s) and not collection.device_off(s))]


def choices(collection: SceneCollection) -> list[tuple[str, list[str], bool]]:
    """(name, source ids, is a sound) per name. A bloom's horizontal and vertical parts (or a sprig in both shapes)
    are two sources with one name, and were listed twice (Lichen, Ubuntu V1 build 10): one choice leaves out all."""
    by_name: dict[str, list] = {}
    for source in pickable(collection):
        by_name.setdefault(source.name, []).append(source)
    return [(name, [s.id for s in group], any(has_sound(s) for s in group)) for name, group in by_name.items()]


def summary(names: list[str]) -> str:
    """What the page says is left out: every name when there are a few, else the first few and how many more."""
    if not names:
        return tr("Nothing left out yet. Pick what the copy shouldn't have.")
    if len(names) <= SUMMARY_NAMES:
        return tr("Left out: {names}", names=", ".join(names))
    return tr("Left out: {names} and {count} more", names=", ".join(names[:SUMMARY_NAMES]),
              count=len(names) - SUMMARY_NAMES)


class SourceRecordBox(QGroupBox):
    def __init__(self, collection: SceneCollection):
        super().__init__(tt("Leaf record"))
        from sprigcast.app.chat_bot_window import _pill
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.output_page import _hint

        settings = collection.recording
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 0, 12, 4)  # the group box itself keeps room for its title
        box.setSpacing(10)
        # (user 2026-12-15 "a short description on source record") what it is, on the page
        box.addWidget(_hint(tr("Saves a second file next to the recording without the leaves you pick, "
                               "e.g. game and camera with no alerts or music. It uses one more encoder.")))
        self.on = Switch()
        self.on.setAccessibleName(tr("Also record a copy without"))
        self.on.setChecked(settings.source_record)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(QLabel(tt("Also record a copy without")))
        top.addWidget(self.on)
        top.addSpacing(8)
        self.pick = _pill("", theme.RESET_COLORS, "Pick what the copy leaves out", small=True)
        self.pick.clicked.connect(self.open_picker)
        top.addWidget(self.pick)
        top.addStretch(1)
        box.addLayout(top)
        self.choices = choices(collection)
        known = {i for _name, ids, _sound in self.choices for i in ids}
        self.kept_unknown = [i for i in settings.source_record_hide if i not in known]  # not listed now
        hidden = set(settings.source_record_hide)
        self.left_out: set[str] = {name for name, ids, _sound in self.choices if any(i in hidden for i in ids)}
        # (user 2026-12-15 "a better selection for it since that list can get extremely long") a summary here and
        # the whole list, with Find, in a pop-up of its own like the Auto Mod lists
        self.said = _hint("")
        self.said.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(self.said)
        if not self.choices:
            self.pick.hide()
            self.said.setText(tr("Nothing to leave out yet."))
        else:
            self._say()
        self.on.toggled.connect(self._toggled)
        self._toggled(self.on.isChecked())

    def _say(self) -> None:
        names = [name for name, _ids, _sound in self.choices if name in self.left_out]
        self.said.setText(summary(names))
        self.pick.setText(tr("Pick Leaves ({count})", count=len(names)) if names else tr("Pick Leaves"))

    def _toggled(self, on: bool) -> None:
        self.pick.setEnabled(on)

    def picker(self) -> "SourcePickDialog":
        return SourcePickDialog(self.choices, self.left_out, self)

    def open_picker(self) -> None:
        from sprigcast.app.modal import modal

        dialog = self.picker()
        if modal(dialog):
            self.left_out = dialog.chosen()
            self._say()

    def apply_to(self, collection: SceneCollection) -> None:
        settings = collection.recording
        settings.source_record = self.on.isChecked()
        picked = [i for name, ids, _sound in self.choices if name in self.left_out for i in ids]
        settings.source_record_hide = self.kept_unknown + picked


class SourcePickDialog(CardDialog):
    """Source Record's whole list: sounds and what's on screen in two groups, a switch per name, Find for a long
    list, Clear All. Save hands the names back (chosen()); Cancel leaves them as they were."""

    SHOW_ROWS = 8
    ROW_H = 40

    def __init__(self, items: list[tuple[str, list[str], bool]], left_out: set[str], parent: QWidget | None = None):
        from sprigcast.app.chat_bot_window import _pill, _scroller
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.sound_pickers import search_field

        super().__init__(tr("Leave Out of the Copy"), parent, width=520)
        self.add_close()
        quiet = f"color: {theme.LABEL}; font-size: 12px; font-weight: 700; background: transparent;"
        name_style = f"color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 800; background: transparent;"
        tip = QLabel(tr("Switched on means it's left out of the copy. The recording itself keeps everything."))
        tip.setWordWrap(True)
        tip.setStyleSheet(quiet)
        self.body.addWidget(tip)
        self.find = search_field("Find a leaf")
        self.find.textChanged.connect(self._filter)
        self.find.setVisible(len(items) > self.SHOW_ROWS)
        self.body.addWidget(self.find)
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        rows = QVBoxLayout(holder)
        rows.setContentsMargins(0, 0, 10, 0)
        rows.setSpacing(6)
        self.switches: dict[str, Switch] = {}
        self.rows: dict[str, QWidget] = {}
        self.headings: list[tuple[QLabel, list[str]]] = []
        for heading, want_sound in (("Sounds", True), ("On Screen", False)):
            names = [name for name, _ids, sound in items if sound == want_sound]
            if not names:
                continue
            title = QLabel(tt(heading).upper())
            title.setStyleSheet(quiet + " letter-spacing: 1px; padding-top: 4px;")
            rows.addWidget(title)
            self.headings.append((title, names))
            for name in names:
                row = QWidget()
                row.setObjectName("pickRow")
                row.setFixedHeight(self.ROW_H - 6)
                row.setStyleSheet(f"#pickRow {{ background: {theme.FIELD}; border: 1px solid {theme.FIELD_EDGE};"
                                  " border-radius: 10px; }")
                line = QHBoxLayout(row)
                line.setContentsMargins(12, 0, 10, 0)
                words = QLabel()
                words.setTextFormat(Qt.TextFormat.PlainText)
                words.setText(name)
                words.setToolTip(name)
                words.setStyleSheet(name_style)
                line.addWidget(words, 1)
                switch = Switch()
                switch.setAccessibleName(tr("Leave {name} out of the copy", name=name))
                switch.setChecked(name in left_out)
                switch.toggled.connect(self._count)
                line.addWidget(switch)
                rows.addWidget(row)
                self.switches[name] = switch
                self.rows[name] = row
        rows.addStretch(1)
        self.area = _scroller(holder)
        self.area.setStyleSheet(self.area.styleSheet() + theme.SCROLL_BARS)
        self.area.setFixedHeight(min(holder.sizeHint().height(), self.SHOW_ROWS * self.ROW_H))
        self.body.addWidget(self.area)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.count = QLabel()
        self.count.setStyleSheet(quiet)
        foot.addWidget(self.count, 1)
        self.clear = _pill("Clear All", theme.RESET_COLORS, "Leave nothing out", small=True)
        self.clear.clicked.connect(self.clear_all)
        foot.addWidget(self.clear)
        self.body.addLayout(foot)
        self.save = self.add_buttons(tr("Save"))
        self._count()

    def chosen(self) -> set[str]:
        return {name for name, switch in self.switches.items() if switch.isChecked()}

    def clear_all(self) -> None:
        for switch in self.switches.values():
            switch.setChecked(False)

    def _count(self, *_args) -> None:
        picked = len(self.chosen())
        self.count.setText(tr("{count} left out", count=picked))
        self.clear.setVisible(picked > 0)

    def _filter(self, *_args) -> None:
        look = self.find.text().strip().lower()
        for title, names in self.headings:
            shown = 0
            for name in names:
                visible = not look or look in name.lower()
                self.rows[name].setVisible(visible)
                shown += visible
            title.setVisible(shown > 0)
