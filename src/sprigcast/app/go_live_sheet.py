"""The Go Live sheet (Petal settings-07 "Batch 3", flat in pc-08 set 14; user OK 2026-12-22 and 12-24).

One sheet before going live, for those who turned on "Before going live" (Settings › Going Live): the stream's title,
category and tags once for every place, a Ready Check with what Garden Check knows, where it goes, and what starts
with it. A place can keep a title of its own: its pencil opens that place's Stream Details.

Nothing here talks to a platform on the window's thread: the shared title is sent by apply_shared (a worker of the
main window's, so it carries on once the sheet has closed and the stream is starting).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtWidgets import QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from sprigcast.app import icons, platform_logos, theme
from sprigcast.app.card import FIELD_STYLE, CardDialog, flat_section
from sprigcast.app.live_stage import Switch
from sprigcast.core.lang import tr, tt
from sprigcast.output import stream_details as sd
from sprigcast.output.stream import SERVICES

log = logging.getLogger(__name__)

OWN_TITLE = "golive/own_title/{}"  # QSettings: this platform keeps the title set in its own Stream Details
START_IN = "golive/start_in"  # QSettings: the bloom the stream starts in ("" = the one on air)
LINE = f"border: none; border-bottom: 1px solid {theme.PANE_LINE};"
QUIET = f"color: {theme.LABEL}; background: transparent; font-weight: 600;"
NAME = f"color: {theme.TEXT_BRIGHT}; background: transparent; font-weight: 800;"


def own_title(service: str) -> bool:
    return QSettings().value(OWN_TITLE.format(service), False, type=bool)


def shared_places(outputs) -> list[str]:
    """The platforms the shared title goes to: on, signed in for Stream Details, and not keeping their own."""
    out: list[str] = []
    for output in outputs:
        service = sd.base_service(output.service or "")
        if output.enabled and service in sd.SERVICES and service not in out and sd.account(service) \
                and not own_title(service):
            out.append(service)
    return out


def with_shared(service: str, details: sd.Details, title: str, category: str, tags: str,
                search: Callable[[str, str], list] = sd.search_categories) -> sd.Details | None:
    """`details` with the sheet's title, category and tags, or None when nothing differs. The category is only
    changed to one the platform itself finds by that exact name (never a guess)."""
    new = sd.Details(**{**details.__dict__, "tags": list(details.tags), "note": ""})
    if title:
        new.title = title[:sd.TITLE_MAX.get(service, 100)]
    if category and service in ("twitch", "kick") and category.lower() != (details.category or "").lower():
        found = next(((cid, name) for cid, name in search(service, category) if name.lower() == category.lower()), None)
        if found is not None:
            new.category_id, new.category = found
    if tags.strip():
        if service == "twitch":
            cleaned = sd.clean_tags(tags)
            if not sd.tag_problem(cleaned):
                new.tags = cleaned
        elif service == "youtube":
            split = sd.split_tags(tags)
            if not sd.youtube_tag_problem(split):
                new.tags = split
        elif service == "kick":
            new.tags = sd.split_tags(tags)
    same = (new.title, new.category_id, new.category, new.tags) == \
        (details.title, details.category_id, details.category, list(details.tags))
    return None if same else new


def apply_shared(service: str, title: str, category: str, tags: str, key_ref: str | None = None) -> bool:
    """(On a worker.) Read the platform's details, put the sheet's in, save. True when something was sent."""
    details = sd.load(service, key_ref)
    new = with_shared(service, details, title, category, tags)
    if new is None:
        return False
    sd.save(service, new, "", key_ref)
    return True


def _mark(name: str, colour: str, size: int = 16) -> QLabel:
    mark = QLabel()
    mark.setPixmap(icons.pixmap(name, colour, size))
    mark.setFixedSize(size + 2, size + 2)
    mark.setStyleSheet("background: transparent;")
    return mark


class GoLiveSheet(CardDialog):
    """modal(GoLiveSheet(window)) → Accepted: go live (the sheet has saved its switches; shared() says what to send)."""

    WIDE = 900

    def __init__(self, window, snapshot=None, load: Callable = sd.load):
        super().__init__("Go Live", window, width=self.WIDE)
        self.window_ = window
        self.collection = window.collection
        self.flat_shell(("live", "green"))
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        self.outputs = [o for o in self.collection.outputs if o.type == "stream"]
        snap = snapshot if snapshot is not None else window._garden_snapshot()

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(0)
        top.addWidget(self._your_stream(), 1)
        ready = self._ready_check(snap)
        ready.setStyleSheet(ready.styleSheet() + f"#flatSection {{ border-left: 1px solid {theme.PANE_LINE}; }}")
        top.addWidget(ready, 1)
        self.body.addLayout(top)
        self.body.addWidget(self._where())
        self.body.addWidget(self._also())
        self.go = self.add_buttons("Go Live")
        self._count()
        self._jobs = None
        first = next(iter(shared_places(self.outputs)), None) or next(
            (s for s in (sd.base_service(o.service or "") for o in self.outputs) if s in sd.SERVICES and sd.account(s)),
            None)
        if first is not None:  # the fields start as that platform has them now (read off the window's thread)
            from sprigcast.app.stream_details_dialog import Jobs

            self._jobs = Jobs(self)
            self._jobs.run(load, first, self._key_ref(first), done=self._loaded)

    # Your Stream ------------------------------------------------------------------------------------------------

    def _field(self, hint: str, name: str) -> QLineEdit:
        edit = QLineEdit()
        edit.setPlaceholderText(tr(hint))
        edit.setStyleSheet(FIELD_STYLE)
        edit.setFixedHeight(36)
        edit.setAccessibleName(tt(name))
        return edit

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(tt(text))
        label.setStyleSheet(QUIET)
        return label

    def _your_stream(self) -> QFrame:
        frame, box = flat_section("Your Stream", 6, (24, 12, 20, 14))
        self.title = self._field("What's today's stream?", "Title")
        self.category = self._field("Just Chatting", "Category")
        self.tags = self._field("Cozy, English", "Tags")
        box.addWidget(self._label("Title"))
        box.addWidget(self.title)
        grid = QGridLayout()
        grid.setContentsMargins(0, 6, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        grid.addWidget(self._label("Category"), 0, 0)
        grid.addWidget(self._label("Tags"), 0, 1)
        grid.addWidget(self.category, 1, 0)
        grid.addWidget(self.tags, 1, 1)
        box.addLayout(grid)
        self.told = QLabel()
        self.told.setWordWrap(True)
        self.told.setStyleSheet(QUIET)
        box.addWidget(self.told)
        # (Petal, build 18 B4) "Sign in under Destinations, or use a place's pencil" named a way and gave none
        self.sign_in = QPushButton(tt("Sign In"))
        self.sign_in.setStyleSheet(theme.button_style(14, "0px 14px") + theme.SAVE_COLORS
                                   + "QPushButton { min-height: 26px; max-height: 26px; font-weight: 800; }")
        self.sign_in.setFixedHeight(28)
        self.sign_in.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sign_in.setAutoDefault(False)
        self.sign_in.clicked.connect(self._sign_in)
        box.addWidget(self.sign_in, 0, Qt.AlignmentFlag.AlignLeft)
        box.addStretch(1)
        self._say_shared()
        return frame

    def _say_shared(self) -> None:
        names = [sd.LABELS[s] for s in shared_places(self.outputs)]
        if names:
            places = names[0] if len(names) == 1 else tr("{some} and {last}", some=", ".join(names[:-1]), last=names[-1])
            self.told.setText(tr("Goes to {places} when you go live.", places=places))
        else:
            self.told.setText(tr("No place takes a title from here. Sign in, or use a place's pencil."))
        if hasattr(self, "sign_in"):
            self.sign_in.setVisible(not names)

    def _sign_in(self) -> None:
        log.info("go live sheet: Sign In pressed, so Settings opens on Destinations")
        self.reject()
        self.window_._open_settings("Going Live/Destinations")

    def _fix_place(self, output_id: str, key: bool = False) -> None:
        log.info("go live sheet: Fix pressed for place %s, so it opens%s", output_id, " on its key" if key else "")
        self.reject()
        self.window_._open_place(output_id, key_open=key)

    def _loaded(self, details, error) -> None:
        if error is not None or details is None:
            return
        for edit, value in ((self.title, details.title), (self.category, details.category),
                            (self.tags, ", ".join(details.tags))):
            if not edit.text() and value:
                edit.setText(value)

    def _key_ref(self, service: str) -> str | None:
        if service != "youtube":
            return None
        from sprigcast.app.stream_details_dialog import places_for

        return next((p.key_ref for p in places_for(self.outputs) if p.service == "youtube"), None)

    def shared(self) -> list[tuple[str, str, str, str, str | None]]:
        """What to send once live starts: (service, title, category, tags, key_ref) per place that shares the title."""
        title, category, tags = self.title.text().strip(), self.category.text().strip(), self.tags.text().strip()
        if not (title or category or tags):
            return []
        return [(s, title, category, tags, self._key_ref(s)) for s in shared_places(self.outputs)]

    # Ready Check ------------------------------------------------------------------------------------------------

    def _ready_check(self, snap) -> QFrame:
        from sprigcast.app.garden_check import disk_low

        frame, box = flat_section("Ready Check", 0, (0, 0, 0, 0))
        rows: list[tuple[str, bool | None, str, Callable | None]] = [(tt(label), ok, tip, None)
                                                                    for label, ok, tip in snap.checks]
        if snap.disk_gb is not None:
            low = disk_low(snap.disk_gb, snap.disk_hours)
            rows.append((tr("{n} GB Left for Recordings", n=f"{snap.disk_gb:.0f}"), not low,
                         tr("Free space where your recordings go"), self._fix_disk if low else None))
        for name, detail, level, word in snap.rows:
            if level == "warning":  # (Petal, build 18 B4) "Twitch: Needs a Stream Key" gets a Fix, as Stream Setup's
                place = next((o for o in self.outputs if tr(SERVICES.get(o.service or "custom",
                                                                          SERVICES["custom"]).label) == tr(name)
                              and o.canvas.capitalize() == detail), None)
                key = "Key" in word or "Server" in word  # (Petal pick 1) its folded key boxes open
                fix = (lambda _=False, oid=place.id, k=key: self._fix_place(oid, k)) if place is not None else None
                rows.append((f"{tr(name)}: {tr(word)}", False, "", fix))
        if not rows:
            rows.append((tr("Nothing to Check Yet"), None, "", None))
        self.ready_rows = rows
        for i, (label, ok, tip, fix) in enumerate(rows):
            row = QFrame()
            row.setObjectName("readyRow")
            row.setStyleSheet(f"#readyRow {{ background: transparent; {LINE if i < len(rows) - 1 else 'border: none;'} }}")
            row.setMinimumHeight(44)
            line = QHBoxLayout(row)
            line.setContentsMargins(20, 6, 20, 6)
            line.setSpacing(10)
            if ok:
                tick = QLabel("✓")
                tick.setFixedWidth(18)
                tick.setStyleSheet(f"color: {theme.ACCENT}; background: transparent; font-weight: 900;")
                line.addWidget(tick)
            elif ok is None:
                line.addWidget(_mark("minus", theme.LABEL))
            else:
                line.addWidget(_mark("warning", theme.WARN))
            words = QLabel(tt(label))
            words.setStyleSheet(NAME)
            words.setToolTip(tr(tip))
            line.addWidget(words, 1)
            if fix is not None:
                button = QPushButton(tt("Fix"))
                button.setStyleSheet(theme.button_style(14, "0px 14px") + theme.APPLY_COLORS
                                     + "QPushButton { min-height: 26px; max-height: 26px; font-weight: 800; }")
                button.setFixedHeight(28)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setAutoDefault(False)
                button.clicked.connect(fix)
                line.addWidget(button)
            box.addWidget(row)
        box.addStretch(1)
        return frame

    def _fix_disk(self) -> None:
        self.reject()
        self.window_._open_settings("Recording")

    # Where ------------------------------------------------------------------------------------------------------

    def _where(self) -> QFrame:
        frame, box = flat_section("Destinations", 0, (0, 0, 0, 0))  # (Petal B5 18) was "Where"
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        self.place_switches: dict[str, Switch] = {}
        self.place_words: dict[str, QLabel] = {}
        twice = [o.service for o in self.outputs]
        last_row = (len(self.outputs) - 1) // 2
        for i, output in enumerate(self.outputs):
            service = SERVICES.get(output.service or "custom", SERVICES["custom"])
            cell = QFrame()
            cell.setObjectName("placeCell")
            edges = "" if i // 2 == last_row else f"border-bottom: 1px solid {theme.PANE_LINE};"
            if i % 2 == 0:
                edges += f" border-right: 1px solid {theme.PANE_LINE};"
            cell.setStyleSheet(f"#placeCell {{ background: transparent; border: none; {edges} }}")
            cell.setMinimumHeight(52)
            line = QHBoxLayout(cell)
            line.setContentsMargins(24 if i % 2 == 0 else 16, 6, 20, 6)
            line.setSpacing(12)
            logo = QLabel()
            logo.setPixmap(platform_logos.tile(output.service, 30))
            logo.setFixedSize(30, 30)
            logo.setStyleSheet("background: transparent;")
            line.addWidget(logo)
            words = QVBoxLayout()
            words.setSpacing(0)
            label = tr(service.label)
            if twice.count(output.service) > 1:
                label = f"{label} {tr(output.canvas.capitalize())}"
            name = QLabel(label)
            name.setStyleSheet(NAME)
            under = QLabel()
            under.setStyleSheet(QUIET)
            words.addWidget(name)
            words.addWidget(under)
            line.addLayout(words, 1)
            self.place_words[output.id] = under
            if sd.base_service(output.service or "") in sd.SERVICES:
                pencil = QPushButton()
                pencil.setIcon(icons.press_tile_icon("edit", None, 26))
                pencil.setIconSize(QSize(26, 26))
                pencil.setFixedSize(30, 30)
                pencil.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0px; }")
                pencil.setCursor(Qt.CursorShape.PointingHandCursor)
                pencil.setAutoDefault(False)
                tip = tr("{place}: Its Own Title and Details", place=tr(service.label))
                pencil.setToolTip(tip)
                pencil.setAccessibleName(tip)
                pencil.clicked.connect(lambda _=False, o=output: self._own(o))
                line.addWidget(pencil)
            switch = Switch()
            switch.setChecked(bool(output.enabled))
            switch.setAccessibleName(tr("Go live on {place}", place=label))
            switch.toggled.connect(lambda on, o=output: self._place_on(o, on))
            line.addWidget(switch)
            self.place_switches[output.id] = switch
            grid.addWidget(cell, i // 2, i % 2)
        if len(self.outputs) % 2:  # the odd one out keeps its half
            grid.addWidget(QWidget(), len(self.outputs) // 2, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        if not self.outputs:
            none = QLabel(tr("No places yet. Add one under Destinations."))
            none.setStyleSheet(QUIET)
            none.setContentsMargins(24, 12, 20, 12)
            box.addWidget(none)
        box.addLayout(grid)
        self._say_places()
        return frame

    def _say_places(self) -> None:
        for output in self.outputs:
            service = sd.base_service(output.service or "")
            if not output.enabled:
                text = "Off"
            elif service not in sd.SERVICES:
                text = output.canvas.capitalize()  # its title is set in its own app: nothing claimed here
            elif not sd.account(service):
                text = "Not Signed In for Titles"
            else:
                text = "Own Title" if own_title(service) else "Same Title"
            self.place_words[output.id].setText(tr(text))

    def _place_on(self, output, on: bool) -> None:
        self.window_._on_stream_toggled(output.id, on)
        self._say_places()
        self._say_shared()
        self._count()

    def _own(self, output) -> None:
        """The pencil: this place's own Stream Details. Saved there, it keeps its own title from then on; the pencil
        of a place with its own title also offers the shared one back."""
        from PySide6.QtGui import QCursor

        service = sd.base_service(output.service or "")
        if own_title(service):
            from sprigcast.app.menu_look import V1Menu

            menu = V1Menu("", self)  # (Petal, build 16 row 22) the shared menu
            edit = menu.addAction(tr("Edit Its Details…"))
            same = menu.addAction(tr("Use the Same Title"))
            picked = menu.exec(QCursor.pos())
            if picked is same:
                QSettings().setValue(OWN_TITLE.format(service), False)
                self._say_places()
                self._say_shared()
            if picked is not edit:
                return
        if self._edit_details(service):
            QSettings().setValue(OWN_TITLE.format(service), True)
        self._say_places()
        self._say_shared()

    def _edit_details(self, service: str) -> bool:
        """That platform's Stream Details card; True when something was saved there."""
        from sprigcast.app.modal import modal
        from sprigcast.app.stream_details_dialog import StreamDetailsDialog, places_for

        card = StreamDetailsDialog(self, [p for p in places_for(self.outputs) if p.service == service])
        saved = {"yes": False}
        inner = card._saved

        def note(pane, details, error) -> None:
            saved["yes"] = saved["yes"] or error is None
            inner(pane, details, error)

        card._saved = note
        modal(card)
        return saved["yes"]

    # Also -------------------------------------------------------------------------------------------------------

    def _also(self) -> QFrame:
        from sprigcast.app import features
        from sprigcast.app.settings_window import REPLAY_ON_LIVE

        frame, box = flat_section("Also", 0, (24, 10, 20, 10))
        line = QHBoxLayout()
        line.setSpacing(12)
        self.record = Switch()
        self.record.setChecked(bool(self.collection.recording.record_when_live))
        self.record.setAccessibleName(tt("Record"))
        self.record.setToolTip(tr("Recording starts with the stream and stops when it ends."))
        name = QLabel(tt("Record"))
        name.setStyleSheet(NAME)
        line.addWidget(name)
        line.addWidget(self.record)
        self.clips = None
        if features.on("clips"):
            bar = QFrame()
            bar.setFixedSize(1, 22)
            bar.setStyleSheet(f"background: {theme.PANE_LINE};")
            line.addWidget(bar)
            self.clips = Switch()
            self.clips.setChecked(QSettings().value(REPLAY_ON_LIVE, False, type=bool))
            self.clips.setAccessibleName(tt("Clips"))
            self.clips.setToolTip(tr("Clips keeps the last moments ready to save while you're live."))
            name = QLabel(tt("Clips"))
            name.setStyleSheet(NAME)
            line.addWidget(name)
            line.addWidget(self.clips)
        line.addStretch(1)
        name = QLabel(tt("Start In"))
        name.setStyleSheet(NAME)
        line.addWidget(name)
        self.start_in = QComboBox()
        self.start_in.setAccessibleName(tt("Start In"))
        self.start_in.setMinimumWidth(170)
        self.start_in.setFixedHeight(36)
        from sprigcast.app.starter import combo_style

        self.start_in.setStyleSheet(combo_style())
        self.start_in.addItem(tr("The Bloom on Now"), "")
        for scene in self.collection.scenes:
            self.start_in.addItem(scene.name, scene.id)
        at = self.start_in.findData(QSettings().value(START_IN, "", type=str))
        self.start_in.setCurrentIndex(max(0, at))
        line.addWidget(self.start_in)
        box.addLayout(line)
        return frame

    # Go ---------------------------------------------------------------------------------------------------------

    def _count(self) -> None:
        on = sum(1 for o in self.outputs if o.enabled)
        self.go.setText(tr("Go Live on {n}", n=on) if on > 1 else tt("Go Live"))  # (Petal B4) one: plain Go Live
        self.go.setEnabled(on > 0)

    def accept(self) -> None:
        from sprigcast.app.settings_window import REPLAY_ON_LIVE

        self.collection.recording.record_when_live = self.record.isChecked()
        if self.clips is not None:
            QSettings().setValue(REPLAY_ON_LIVE, self.clips.isChecked())
        QSettings().setValue(START_IN, self.start_in.currentData() or "")
        super().accept()

    def done(self, result: int) -> None:  # noqa: D401 (Qt override)
        if self._jobs is not None:
            self._jobs.stop()
        super().done(result)
