"""Settings → My Setup: one line that says whether you're ready to stream, then a card for each part of your setup with its
main settings right there (user 12-29 "redo the my setup"). A part is ready when it really is, read from what's set up
now; one that isn't has an amber edge and a green Set Up, which opens the page that does it."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget

from sprigcast.app import theme
from sprigcast.app.card import ARROW_W, FIELD_SIDES, ElideCombo, _metrics, snug_combo
from sprigcast.app.live_stage import Switch
from sprigcast.app.menu_look import line_mark
from sprigcast.app.segmented import Segmented
from sprigcast.app.settings_parts import CardGrid, CardRow, PictureCard
from sprigcast.core import lang
from sprigcast.core.lang import tr, tt

log = logging.getLogger(__name__)

ORDER = ("stream", "picture", "recording", "sound", "look", "connections")  # across, then down


@dataclass
class Part:
    key: str
    name: str
    icon: str
    opens: str  # the Settings page (and tab) that sets it up
    ready: bool = False
    detail: str = ""


def parts() -> list[Part]:
    return [
        Part("stream", "Going Live", "live", "Going Live/Destinations"),
        Part("sound", "Sound", "mixer", "Sound/Devices"),
        Part("picture", "Canvas", "monitor", "Canvas/Canvases"),
        Part("look", "Look", "palette", "Look/Theme"),
        Part("recording", "Recording", "record", "Recording/What to Record"),
        Part("connections", "Connections", "plug", "Connections/Apps"),
    ]


def _names(names: list[str], most: int = 3) -> str:
    seen = list(dict.fromkeys(names))
    return " · ".join(seen[:most]) + (f" +{len(seen) - most}" if len(seen) > most else "")


def stream_state(collection) -> tuple[bool, str]:
    """Ready: a place that's on can go live as it is (its key and server are there, its canvas is on)."""
    from sprigcast.app.destinations import problem
    from sprigcast.output.keys import probably_has_key
    from sprigcast.output.stream import SERVICES

    places = [o for o in collection.outputs if o.type == "stream" and o.service]
    label = lambda o: tr(SERVICES.get(o.service, SERVICES["custom"]).label)  # noqa: E731
    good = [o for o in places if o.enabled and problem(o, collection, probably_has_key) is None]
    if good:
        return True, _names([label(o) for o in good])
    if not places:
        return False, tr("No Destinations Yet")
    on = [o for o in places if o.enabled]
    if not on:
        return False, tr("Every Destination Is Off")
    return False, f"{label(on[0])}: {tt(problem(on[0], collection, probably_has_key) or '')}"


def sound_state(collection) -> tuple[bool, str]:
    kinds = {source.kind for source in collection.sources}
    found = [tr(name) for kind, name in (("audio_input", "Mic"), ("audio_output", "Desktop"), ("app_audio", "Apps"))
             if kind in kinds]
    return bool(found), " · ".join(found) or tr("No Mic or Desktop Sound Yet")


def folder_state(folder: Path) -> tuple[bool, str]:
    """Ready: recordings can be written there (a folder not made yet counts once the one above it can take it).
    Read on a worker: a drive that's asleep or unplugged can take a while to answer."""
    import os

    there = folder
    while not there.exists() and there.parent != there:
        there = there.parent
    if not there.is_dir():
        return False, tr("Folder Not Found")
    if not os.access(there, os.W_OK):
        return False, tr("Can't Save There")
    return True, crumb(folder)


def recording_state(collection, folder: tuple[bool, str]) -> tuple[bool, str]:
    """Ready: the folder takes recordings AND a canvas is ticked to record (Dew's settings review 12-23: a green tick
    on Recording while Record could record nothing, the user's Main path for a week)."""
    ready, detail = folder
    if not ready:
        return ready, detail
    settings = getattr(collection, "recording", None)
    if settings is not None and getattr(settings, "sound_only", "off") == "off":
        ticked = [c for c in collection.canvases if c.enabled and c.id in settings.canvases]
        if not ticked:
            return False, tr("No Canvas Ticked")
    return ready, detail


def crumb(folder: Path) -> str:
    """The folder's last two names: "Videos › SprigCast"."""
    names = [p for p in folder.parts if p != folder.anchor]
    return " › ".join(names[-2:]) if names else str(folder)


def stream_line(collection) -> str:
    """What the first place that's on gets: "1080p · 60 fps · 5,000 kbps"."""
    places = [o for o in collection.outputs if o.type == "stream" and o.service]
    first = next((o for o in places if o.enabled), None)
    canvas = next((c for c in collection.canvases if first is not None and c.id == first.canvas), None)
    if first is None or canvas is None:
        return ""
    w, h = first.size or canvas.output_size()
    rate = tr("Set by Twitch") if first.enhanced else tr("{value} kbps", value=f"{first.bitrate_kbps:,}")
    return f"{min(w, h)}p · {first.fps or canvas.fps} fps · {rate}"


def computer_facts(found: dict | None) -> list[tuple[str, str]]:
    """This Computer: what the last Optimize check found, as it said it (nothing is measured here)."""
    if not found:
        return []
    from sprigcast.output.recorder import ENCODER_NAMES

    threads = int(found.get("threads") or 0)
    cpu = str(found.get("cpu") or "").strip()
    processor = " · ".join(x for x in (cpu, tr("{n} Threads", n=threads) if threads else "") if x) or "—"
    gpus = [g for g in found.get("gpus") or [] if g]
    codec = str(found.get("codec") or "")
    graphics = " · ".join(x for x in (gpus[0] if gpus else "", tr(ENCODER_NAMES.get(codec, codec)) if codec else "") if x)
    memory = found.get("memory_gb")
    upload = found.get("upload_kbps")
    return [(tt("Processor"), processor), (tt("Graphics Card"), graphics or "—"),
            (tt("Memory"), tr("{value} GB", value=f"{memory:g}") if memory else "—"),
            (tt("Upload"), tr("{value} Mbps", value=f"{upload / 1000:.1f}".rstrip("0").rstrip(".")) if upload
             else tr("Not Measured"))]


def checked_words(found: dict | None) -> str:
    """When Optimize last checked this computer, in a few words."""
    if not found:
        return tr("Not checked yet")
    from PySide6.QtCore import QDateTime, QLocale

    at = QDateTime.fromSecsSinceEpoch(int(found["when"])).date()
    if at == QDateTime.currentDateTime().date():
        return tr("Checked today")
    english = lang.chosen() == lang.ENGLISH
    names = QLocale(QLocale.Language.English if english else lang.LOCALES[lang.chosen()])
    return tr("Checked {day}", day=names.toString(at, "MMM d" if english else "d MMM"))  # "Dec 23", es "23 dic"


class StatusStrip(QFrame):
    """Over the cards: "Ready to Stream" or what's left, and this computer's last check with Optimize Now."""

    optimize = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("setupStrip")
        self.setFixedHeight(62)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 0, 16, 0)
        row.setSpacing(12)
        self.dot = QLabel()
        self.dot.setFixedSize(12, 12)
        self.count = QLabel()
        self.count.setObjectName("stripName")
        self.count.setWordWrap(True)
        mark = QLabel()
        mark.setFixedSize(24, 24)
        line_mark(mark, "monitor", 24)
        self.computer, self.when = QLabel(tt("This Computer")), QLabel()
        self.computer.setObjectName("stripComputer")
        self.when.setObjectName("stripWhen")
        self.again = QPushButton(tt("Optimize Now"))
        self.again.setAutoDefault(False)
        self.again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.again.setStyleSheet(theme.SMALL_PILL_STYLE + theme.APPLY_COLORS)
        self.again.clicked.connect(self.optimize)
        row.addWidget(self.dot)
        row.addWidget(self.count, 1)
        for widget in (mark, self.computer, self.when, self.again):
            row.addWidget(widget)
        self.setStyleSheet(
            f"QFrame#setupStrip {{ background: {theme.PANE_FILL}; border: 1px solid {theme.PANE_LINE};"
            " border-radius: 14px; }"
            f"QLabel#stripName {{ color: {theme.TEXT_BRIGHT}; font-size: 17px; font-weight: 900; background: transparent; }}"
            f"QLabel#stripComputer {{ color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 700; background: transparent; }}"
            f"QLabel#stripWhen {{ color: {theme.MUTED}; font-size: 13px; font-weight: 700; background: transparent; }}")

    def show_state(self, left: list[str], checking: bool = False) -> None:
        if len(left) == 1:
            words = tr("1 Thing Left: {part}", part=left[0])
        elif left:
            words = tr("{n} Things Left: {parts}", n=len(left), parts=", ".join(left))
        else:
            words = tr("Checking…") if checking else tr("Ready to Stream")
        self.count.setText(words)
        colour = theme.WARN if left else theme.MUTED if checking else theme.ACCENT
        self.dot.setStyleSheet(f"background: {colour}; border: none; border-radius: 6px;")

    def show_check(self, found: dict | None) -> None:
        self.when.setText(checked_words(found))
        self.again.setText(tt("Optimize Again") if found else tt("Optimize Now"))
        facts = "\n".join(f"{name}: {value}" for name, value in computer_facts(found))
        for label in (self.computer, self.when):
            label.setToolTip(facts)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.when.setVisible(event.size().width() >= 780)


def set_shared_device(collection, kind: str, device: str) -> None:
    """The mic or desktop sound every bloom shares, as Tools › Sound › Devices saves it. NO_DEVICE takes it away; a
    device picked while there is none adds it."""
    from sprigcast.app.audio_page import NO_DEVICE, sound_name_is_ours
    from sprigcast.core.scene import SourceConfig

    audio = collection.audio
    ids = collection.global_device_ids()
    if audio.global_sources is None:  # pin the shared ones before anything moves
        audio.global_sources = ids
    source = next((s for s in collection.sources if s.id in ids and s.kind == kind), None)
    if device == NO_DEVICE:
        if source is not None and audio.global_devices:
            audio.global_sources = [i for i in audio.global_sources if i != source.id]
            collection.remove_source_if_unused(source.id, sounds_too=True)
        return
    base = "Desktop Sound" if kind == "audio_output" else "Mic"
    name = base if device == "default" else f"{base} ({device})"
    if source is None:
        source = SourceConfig(id=collection.new_source_id(kind), kind=kind, name=name,
                              settings={"device": device, "volume_db": 0.0, "muted": False})
        collection.sources.append(source)
        audio.global_sources = [*audio.global_sources, source.id]
    else:
        old = str(source.settings.get("device", "default") or "default")
        source.settings = {**source.settings, "device": device}
        if sound_name_is_ours(source.name, kind, old):  # a name you chose stays
            source.name = name
    if not audio.global_devices:  # they were off for every bloom: only the one picked here comes on
        audio.global_devices, audio.global_sources = True, [source.id]


def shared_device(collection, kind: str) -> str:
    from sprigcast.app.audio_page import NO_DEVICE

    ids = collection.global_device_ids() if collection.audio.global_devices else []
    source = next((s for s in collection.sources if s.id in ids and s.kind == kind), None)
    return NO_DEVICE if source is None else str(source.settings.get("device", "default") or "default")


def _button(words: str, colours: str = "") -> QPushButton:
    button = QPushButton(tt(words))
    button.setAutoDefault(False)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(theme.SMALL_PILL_STYLE + colours)
    return button


PLACES_MOST = 4  # destinations shown before "+2 More"


class SetupPage(QWidget):
    """(Petal pc-08 mysetup, user 12-29 "much better") one status line, then six cards whose rows change the setting
    right there. A row changed here changes the same control on its own page (made then if it wasn't), so Apply and Save
    write it the way they always do. Only the sound lists are kept here until Apply: Sound has a window of its own."""

    opened = Signal(str)
    optimize = Signal()  # This Computer's Optimize Now

    def __init__(self, collection, folder: Path, server=None, parent: QWidget | None = None, host=None):
        """host: the Settings window whose pages the rows change (None: they only show)."""
        super().__init__(parent)
        self.collection, self.folder, self.server, self.host = collection, folder, server, host
        self.parts = parts()
        self._part = {p.key: p for p in self.parts}
        self.sound_picks: dict[str, str] = {}  # audio_input / audio_output / listen -> what's picked, until Apply
        self._devices: dict[str, list[str]] | None = None
        self._loading = False
        self._folder_word: tuple[bool, str] | None = None
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 2, 0, 2)
        box.setSpacing(14)
        self.strip = StatusStrip(self)
        self.strip.optimize.connect(self.optimize)
        box.addWidget(self.strip)
        self.cards: dict[str, PictureCard] = {}
        for key in ORDER:
            part = self._part[key]
            card = self.cards[key] = PictureCard(part.icon, part.name)
            card.opened.connect(lambda at=part.opens: self.opened.emit(at))
        self.places: dict[str, CardRow] = {}
        self._canvas_rows()
        self._recording_rows()
        self._sound_rows()
        self._look_rows()
        self._connection_rows()
        self.grid = CardGrid([self.cards[key] for key in ORDER], self)
        box.addWidget(self.grid, 1)
        box.addStretch(0)
        self.refresh()

    # The pages' own controls ---------------------------------------------------------

    def _made(self, name: str):
        """A page's control if that page was made already (asking for it any other way would make it)."""
        return self.host.__dict__.get(name) if self.host is not None else None

    def _locked(self, *what: str) -> bool:
        return any(bool(getattr(self.host, name, False)) for name in what) if self.host is not None else False

    # Going Live ----------------------------------------------------------------------

    def _outputs(self) -> list:
        page = self._made("stream_page")  # (its places, the unsaved changes too)
        found = page.outputs if page is not None else self.collection.outputs
        return [o for o in found if o.type == "stream" and o.service]

    def _place_rows(self) -> None:
        from sprigcast.app import platform_logos
        from sprigcast.app.settings_places import place_state
        from sprigcast.output.stream import SERVICES

        card = self.cards["stream"]
        page = self._made("stream_page")
        typed = page.keys if page is not None else None
        places = self._outputs()
        live = getattr(self.host, "live_places", None) or set()
        now = [(o.id, o.service, o.enabled, place_state(o, self.collection, False, typed), o.id in live) for o in places]
        if now == getattr(self, "_places_shown", None):
            return
        self._places_shown = now
        card.clear()
        self.places = {}
        for output, (_id, _service, _on, (_ready, words, needs), sending) in list(zip(places, now))[:PLACES_MOST]:
            name = tr(SERVICES.get(output.service, SERVICES["custom"]).label)
            logo = QLabel()
            logo.setPixmap(platform_logos.tile(output.service, 24))
            logo.setFixedSize(24, 24)
            if needs:
                control = _button(needs, theme.SAVE_COLORS)
                control.clicked.connect(lambda _=False, at=output.id: self._open_place(at))
            else:
                control = Switch()
                control.setChecked(output.enabled)
                control.setEnabled(not sending)
                control.setAccessibleName(tr("Go live on {place}", place=name))
                control.toggled.connect(lambda on, at=output.id: self._place_on(at, on))
            control.setToolTip(tr("Live now") if sending else tt(words))
            row = self.places[output.id] = CardRow(name, control, lead=logo)
            card.add(row)
        if len(places) > PLACES_MOST:
            more = _button(tr("+{n} More", n=len(places) - PLACES_MOST))
            more.clicked.connect(lambda: self.opened.emit("Going Live/Destinations"))
            card.add(CardRow("", more))
        elif not places:
            add = _button("Add", theme.SAVE_COLORS)
            add.clicked.connect(self._add_place)
            card.add(CardRow(tr("Add a Destination"), add))

    def _open_place(self, output_id: str) -> None:
        self.opened.emit("Going Live/Destinations")
        if self.host is not None:
            self.host.open_place(output_id)

    def _add_place(self) -> None:
        if self.host is not None:
            self.host.add_place()
        else:
            self.opened.emit("Going Live/Destinations")

    def _place_on(self, output_id: str, on: bool) -> None:
        if self.host is None or self._loading:
            return
        page = self.host.stream_page
        page.set_enabled(output_id, on)
        self.host.show_places()
        self._places_shown = None  # (made again only the next time the page shows: this row already says it)
        self._say_stream()
        self._say()

    def _say_stream(self) -> None:
        from sprigcast.output import keys

        shown = SimpleNamespace(outputs=self._outputs(), canvases=self.collection.canvases)
        ready, detail = stream_state(shown)
        unknown = [o.key_ref for o in shown.outputs if o.type == "stream" and o.enabled and o.key_ref
                   and not keys.key_known(o.key_ref)]
        if ready and unknown and not getattr(self, "_keys_asked", False):
            # (Petal, build 18 B2) "Ready to Stream" came from a guess while Live said "Needs a Stream Key": until
            # the store answers, it says Checking, then what the store said
            self._keys_asked = True
            self._ask_keys(unknown)
        if getattr(self, "_keys_asking", None) is not None:
            self._put("stream", False, tr("Checking…"))
            return
        self._put("stream", ready, detail, stream_line(shown) if ready else detail)
        if not shown.outputs:  # its one row has the green Add: one way in is enough
            self.cards["stream"].button.hide()

    def _ask_keys(self, refs: list[str]) -> None:
        from sprigcast.core import workers
        from sprigcast.output import keys

        log.info("my setup: asking the store about %d stream key(s) before saying Ready", len(refs))
        asked = self._keys_asking = workers.run(lambda: keys.learn(refs), name="setup-stream-keys")

        def look() -> None:
            if asked is not self._keys_asking:
                return
            if not asked.done():
                QTimer.singleShot(60, self, look)
                return
            self._keys_asking = None
            self._say_stream()
            self._say()

        look()

    # Canvas --------------------------------------------------------------------------

    def _canvas_rows(self) -> None:
        card = self.cards["picture"]
        self.canvas_rows: dict[str, CardRow] = {}
        for canvas in self.collection.canvases:
            name = tt({"horizontal": "Horizontal", "vertical": "Vertical"}.get(canvas.id, canvas.id.title()))
            switch = Switch()
            switch.setToolTip(tr("Off: this canvas stops rendering and leaves the window right away"))
            switch.toggled.connect(lambda on, cid=canvas.id: self._canvas_on(cid, on))
            row = self.canvas_rows[canvas.id] = CardRow(name, switch)
            card.add(row)
        rates = sorted({30, 60, *(int(self._canvas_now(c)[3]) for c in self.collection.canvases)})
        self.fps = Segmented([(rate, str(rate)) for rate in rates])
        self.fps.picked.connect(self._fps_picked)
        card.add(CardRow(tt("Frame Rate"), self.fps))

    def _canvas_now(self, canvas) -> tuple[bool, int, int, int]:
        """On, width, height and frame rate as Canvas has them, saved or not."""
        fields = (self._made("video_fields") or {}).get(canvas.id)
        if fields is not None:
            return fields[0].isChecked(), fields[1].value(), fields[2].value(), int(fields[3].currentData())
        from sprigcast.app.settings_window import pending_video

        waits = pending_video().get(canvas.id, {})
        return (canvas.enabled, *(int(waits.get(key, getattr(canvas, key))) for key in ("width", "height", "fps")))

    def _canvas_on(self, cid: str, on: bool) -> None:
        if self._loading or self.host is None:
            return
        if not any(row.control.isChecked() for row in self.canvas_rows.values()):  # one always stays on
            self._loading = True
            self.canvas_rows[cid].control.setChecked(True)
            self._loading = False
            return
        self.host.video_fields[cid][0].setChecked(on)
        self._say_canvas()
        self._say()

    def _fps_picked(self, rate) -> None:
        if self.host is None:
            return
        for enabled, _w, _h, fps in self.host.video_fields.values():
            fps.set_value(int(rate))
            fps.picked.emit(int(rate))

    def _show_canvas(self) -> None:
        locked = self._locked("streaming", "recording")
        why = tr("Stop streaming and recording to change the canvases.") if locked else ""
        rate = None
        for canvas in self.collection.canvases:
            row = self.canvas_rows.get(canvas.id)
            on, width, height, fps = self._canvas_now(canvas)
            if on and rate is None:
                rate = fps
            if row is not None:
                row.control.setChecked(on)
                row.control.setEnabled(not locked)
                row.set_say(f"{width} × {height}")
                row.setToolTip(why)
        self.fps.set_value(rate)
        self.fps.setEnabled(not locked)
        self.fps.setToolTip(why)
        self._say_canvas()

    def _say_canvas(self) -> None:
        first = next((c for c in self.collection.canvases if self._canvas_now(c)[0]), None)
        if first is None:
            self._put("picture", False, tr("Every Canvas Is Off"))
            return
        w, h = first.output_size()
        self._put("picture", True, tr("Sent at full size") if (w, h) == (first.width, first.height)
                  else tr("Sent at {size}", size=f"{w} × {h}"))

    # Recording -----------------------------------------------------------------------

    def _recording_rows(self) -> None:
        from sprigcast.app.output_page import CLIP_SECONDS
        from sprigcast.app.recording_dialog import CONTAINER_LABELS, CONTAINER_SHORT
        from sprigcast.core.systems import is_mac

        open_it = _button("Open")
        open_it.clicked.connect(self._open_folder)
        self.folder_row = CardRow("", open_it)
        self.file_type = QComboBox()
        for key in CONTAINER_LABELS:
            if key != "mov" or is_mac():
                self.file_type.addItem(CONTAINER_SHORT[key], key)
                self.file_type.setItemData(self.file_type.count() - 1, tr(CONTAINER_LABELS[key]), Qt.ItemDataRole.ToolTipRole)
        snug_combo(self.file_type, 84)
        self.file_type.activated.connect(lambda _i: self._type_picked())
        self.clip = QSpinBox()
        self.clip.setRange(*CLIP_SECONDS)
        self.clip.setKeyboardTracking(False)  # (a typed 120 isn't 12 on its way)
        self.clip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.clip.setObjectName("cardNumber")  # (its arrows are hidden by the style: NoButtons hides the number too)
        self.clip.setProperty("snug", True)
        self.clip.setFixedWidth(60)
        self.clip.setAccessibleName(tr("Clip length in seconds"))
        self.clip.valueChanged.connect(self._clip_picked)
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(6)
        unit = QLabel("s")
        unit.setObjectName("cardRowSay")
        line.addWidget(self.clip)
        line.addWidget(unit)
        self.cards["recording"].add(self.folder_row, CardRow(tt("File Type"), self.file_type),
                                    CardRow(tt("Clip Length"), holder))

    def _folder_now(self) -> Path:
        page = self._made("recording_page")
        typed = page.folder.text().strip() if page is not None else ""
        return Path(typed) if typed else self.folder

    def _open_folder(self) -> None:
        there = self._folder_now()
        while not there.exists() and there.parent != there:  # not made until the first recording: the one above it
            there = there.parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(there)))

    def _type_picked(self) -> None:
        if self.host is not None:
            box = self.host.recording_page.container
            box.setCurrentIndex(max(0, box.findData(self.file_type.currentData())))

    def _clip_picked(self, seconds: int) -> None:
        if self._loading or self.host is None:
            return
        self.host.recording_cards.clip_seconds.setValue(seconds)

    def _show_recording(self) -> None:
        rec = self.collection.recording
        page, cards = self._made("recording_page"), self._made("recording_cards")
        kind = page.container.currentData() if page is not None else rec.container
        self.file_type.setCurrentIndex(max(0, self.file_type.findData(kind)))
        busy, sound_only = self._locked("recording"), rec.sound_only != "off"
        self.file_type.setEnabled(not busy and not sound_only)
        self.file_type.setToolTip(tr("Stop recording to change this.") if busy else tr("Sound Only") if sound_only else "")
        seconds = cards.clip_seconds.value() if cards is not None else rec.replay_seconds
        if not self.clip.hasFocus():
            self.clip.setValue(seconds)
        self.folder_row.label.setText(crumb(self._folder_now()))
        self.folder_row.label.setToolTip(str(self._folder_now()))

    # Sound ---------------------------------------------------------------------------

    def _sound_rows(self) -> None:
        self.sounds: dict[str, ElideCombo] = {}
        for key, name in (("audio_input", "Mic"), ("audio_output", "Desktop Sound"), ("listen", "Listen Through")):
            box = self.sounds[key] = ElideCombo()
            box.setProperty("snug", True)  # (a long device name takes the room its row has: _fit_sound)
            box.activated.connect(lambda _i, k=key: self._sound_picked(k))
            self.cards["sound"].add(CardRow(tt(name), box))

    def saved_sound(self) -> dict[str, str]:
        return {key: self.collection.audio.monitor_device if key == "listen" else shared_device(self.collection, key)
                for key in self.sounds}

    def sound_changed(self, before: dict[str, str]) -> None:
        """The Sound window was open over Settings and saves as you go: what it changed wins over a pick here."""
        for key, device in self.saved_sound().items():
            if device != before.get(key):
                self.sound_picks.pop(key, None)
        self.refresh()

    def _sound_now(self, key: str) -> str:
        return self.sound_picks[key] if key in self.sound_picks else self.saved_sound()[key]

    def _sound_picked(self, key: str) -> None:
        self.sound_picks[key] = self.sounds[key].currentData()
        self._fit_sound()
        self._say_sound()
        self._say()

    def _show_sound(self) -> None:
        from sprigcast.app.audio_page import NO_DEVICE
        from sprigcast.core import systems
        from sprigcast.sources.audio import device_label

        found = self._devices or {}
        for key, box in self.sounds.items():
            if box.view().isVisible():
                continue  # open under the pointer: left as it is
            current = self._sound_now(key)
            names = found.get("playback", found.get("audio_output", [])) if key == "listen" else found.get(key, [])
            whole = tt(systems.default_device_label("" if key == "listen" else key))
            box.clear()
            if key != "listen":
                box.addItem(tt("None"), NO_DEVICE)
            box.addItem(tt("Default") if whole.startswith(tt("Default")) else whole, "" if key == "listen" else "default")
            box.setItemData(box.count() - 1, whole, Qt.ItemDataRole.ToolTipRole)
            for name in dict.fromkeys(names):
                box.addItem(device_label(name), name)
            if box.findData(current) < 0:  # still being looked for, or unplugged
                words = device_label(current)
                box.addItem(tr("{current} (not connected)", current=words) if self._devices is not None else words, current)
            box.setCurrentIndex(box.findData(current))
            box.setToolTip(box.currentText())
            box.view().setMinimumWidth(min(420, snug_combo(box, 84)))
        self._fit_sound()
        self._say_sound()

    def _fit_sound(self) -> None:
        """Each sound list as wide as the name it shows, up to the room its row has beside its own name."""
        card = self.cards["sound"]
        for row in card.rows:
            box, words = row.control, row.label.fontMetrics().horizontalAdvance(row.label.text())
            room = max(180, card.width() - 32 - words - 14)
            box.setFixedWidth(min(room, _metrics(box).horizontalAdvance(box.currentText()) + FIELD_SIDES + ARROW_W))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, self, self._fit_sound)

    def _say_sound(self) -> None:
        from sprigcast.app.audio_page import NO_DEVICE

        ready, detail = sound_state(self.collection)
        picks = [self.sound_picks.get(k) for k in ("audio_input", "audio_output")]
        if any(p not in (None, NO_DEVICE) for p in picks):
            ready = True
        self._put("sound", ready, detail, (tr("Each app on its own") if self.collection.audio.split_on
                                           else tr("All in one mix")) if ready else detail)

    def _find_devices(self) -> None:
        """The devices' names, read on a worker from the last look (no rescan: that restarts the sound system)."""
        from sprigcast.core import workers

        def scan() -> dict[str, list[str]]:
            import sys

            from sprigcast.sources.audio import list_audio_devices

            found = {"audio_input": [d.name for d in list_audio_devices(loopback=False, rescan=False)],
                     "audio_output": [d.name for d in list_audio_devices(loopback=True, rescan=False)]}
            if sys.platform != "win32":
                from sprigcast.sources.audio import list_playback_devices

                found["playback"] = list_playback_devices()
            return found

        asked = workers.run(scan, name="setup-sound-devices")

        def look() -> None:
            if not asked.done():
                QTimer.singleShot(60, self, look)
                return
            try:
                self._devices = asked.result()
            except Exception:  # noqa: BLE001 (no sound system: what's picked still shows)
                logging.getLogger(__name__).debug("my setup: sound devices not read", exc_info=True)
                self._devices = {}
            self._show_sound()

        look()

    def apply_sound(self) -> None:
        for key, device in self.sound_picks.items():
            if key == "listen":
                self.collection.audio.monitor_device = device
            else:
                set_shared_device(self.collection, key, device)
        self.sound_picks.clear()

    # Look ----------------------------------------------------------------------------

    def _look_rows(self) -> None:
        self.looks: dict[str, QComboBox] = {}
        for key, name, choices in (("theme", "Theme", theme.THEMES),
                                   ("text_size", "Text Size", {k: v[0] for k, v in theme.TEXT_SIZES.items()}),
                                   ("spacing", "Spacing", {k: v[0] for k, v in theme.SPACINGS.items()})):
            box = self.looks[key] = QComboBox()
            for value, label in choices.items():
                box.addItem(tr(label), value)
            snug_combo(box, 84)
            box.activated.connect(lambda _i, k=key: self._look_picked(k))
            self.cards["look"].add(CardRow(tt(name), box))

    def _look_picked(self, key: str) -> None:
        if self.host is None:
            return
        value, box = self.looks[key].currentData(), getattr(self.host, key)
        if key == "theme":
            box.setCurrentIndex(max(0, box.findData(value)))
            self.host.theme_mode.set_value(theme.mode_of(value))
            self.host.theme_mode.picked.emit(theme.mode_of(value))  # its page shows that mode's themes
        else:
            box.set_value(value)
            self.host._show_look()

    def _show_look(self) -> None:
        picked = {"theme": self._made("theme"), "text_size": self._made("text_size"), "spacing": self._made("spacing")}
        saved = {"theme": theme.chosen_theme, "text_size": theme.chosen_text_size, "spacing": theme.chosen_spacing}
        for key, box in self.looks.items():
            made = picked[key]
            value = saved[key]() if made is None else made.currentData() if key == "theme" else made.value()
            box.setCurrentIndex(max(0, box.findData(value)))
        colours = self._made("color_preset")
        preset = (colours.value() if colours is not None else None) or theme.chosen_colors()
        words = {"default": "Default colors", "colorblind": "Color-Blind friendly", "contrast": "High contrast"}
        self._put("look", True, tr(words.get(preset, "Default colors")))

    # Connections ---------------------------------------------------------------------

    def _connection_rows(self) -> None:
        from sprigcast.chat import tikfinity

        self.remote = Switch()
        self.remote.setToolTip(tr("Let apps control SprigCast: stream tools, control decks and bots can switch"
                                  " blooms, mute sounds and go live"))
        self.remote.toggled.connect(self._remote_on)
        self.pair = _button("Add", theme.SAVE_COLORS)
        self.pair.clicked.connect(self._pair)
        self.tiktok = _button("Link||verb")
        self.tiktok.clicked.connect(self._tikfinity)
        self.tiktok_row = CardRow("TikFinity", self.tiktok)
        self.cards["connections"].add(CardRow(tt("Remote Control"), self.remote),
                                      CardRow(tr("Phone or Stream Deck"), self.pair))
        if tikfinity.SUPPORTED:
            self.cards["connections"].add(self.tiktok_row)

    def _remote_on(self, on: bool) -> None:
        if not self._loading and self.host is not None:
            self.host.connections_page.enabled.setChecked(on)

    def _pair(self) -> None:
        """Remote Control's page with its pairing code up."""
        self.opened.emit("Connections/Remote Control")
        if self.host is not None and self.remote.isChecked():
            self.host.connections_page._pair()

    def _tikfinity(self) -> None:
        if self.host is not None:
            self.host._app_opened("tikfinity")
            self.refresh()

    def _show_connections(self) -> None:
        from PySide6.QtCore import QSettings

        from sprigcast.app.control_server import ENABLED
        from sprigcast.chat import tikfinity

        page = self._made("connections_page")
        self.remote.setChecked(page.enabled.isChecked() if page is not None
                               else QSettings().value(ENABLED, True, type=bool))
        pairing = getattr(self.server, "pairing", None)
        self.pair.setEnabled(pairing is not None or self.host is None)
        count = len(pairing.devices) if pairing is not None else 0
        linked = tikfinity.linked()
        self.tiktok.setText(tt("Open") if linked else tt("Link||verb"))
        self.tiktok_row.set_say(tr("Linked") if linked else "")
        # (nothing here is needed to stream: this card never asks for Set Up)
        self._put("connections", True, tr("1 device paired") if count == 1 else tr("{n} devices paired", n=count) if count
                  else tr("No devices paired"))

    # What's ready -----------------------------------------------------------------

    def refresh(self) -> None:
        from sprigcast.app import optimize

        self._loading = True
        try:
            self._place_rows()
            self._say_stream()
            self._show_canvas()
            self._show_recording()
            self._show_sound()
            self._show_look()
            self._show_connections()
        finally:
            self._loading = False
        self.strip.show_check(optimize.last_check())
        self._ask_folder()
        self._say()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._devices is None:
            self._find_devices()
        self.refresh()  # another page may have changed what a row says

    def keep_typed(self) -> None:
        """A number still being typed counts (Save can be pressed without leaving its box)."""
        self.clip.interpretText()

    def _put(self, key: str, ready: bool, detail: str, line: str | None = None) -> None:
        part = self._part[key]
        part.ready, part.detail = ready, detail
        self.cards[key].set_say(detail if line is None else line, need=not ready)

    def _ask_folder(self) -> None:
        from sprigcast.core import workers

        folder = self._folder_now()
        asked = self._asked = workers.run(lambda: folder_state(folder), name="recordings-folder")
        if self._folder_word is not None:
            self._put_recording(self._folder_word)  # as it was, until the look is back
        else:
            self._part["recording"].ready = False
            self.cards["recording"].set_say(tr("Checking…"))

        def look() -> None:
            if asked is not self._asked:
                return
            if not asked.done():
                QTimer.singleShot(60, self, look)
                return
            try:
                self._folder_word = asked.result()
            except Exception:  # noqa: BLE001 (a drive that can't be read)
                self._folder_word = (False, tr("Folder Not Found"))
            self._put_recording(self._folder_word)
            self._say()

        look()

    def _put_recording(self, folder: tuple[bool, str]) -> None:
        ready, detail = recording_state(self.collection, folder)
        rec = self.collection.recording
        line = detail
        if ready:
            line = tr("Sound Only") if rec.sound_only != "off" else tr("Same quality as the stream") if rec.same_as_stream \
                else tr("{value} kbps", value=f"{rec.bitrate_kbps:,}")
        self._put("recording", ready, detail, line)

    def _say(self) -> None:
        checking = self._folder_word is None
        keys_checking = getattr(self, "_keys_asking", None) is not None
        self.strip.show_state([tt(self._part[key].name) for key in ORDER if not self._part[key].ready
                               and not (checking and key == "recording") and not (keys_checking and key == "stream")],
                              checking or keys_checking)
