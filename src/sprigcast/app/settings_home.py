"""Settings → My Setup: a flat row for each part of your setup (0.8 flat; it was a plant in a pot). A row says Ready
once that part really is ready (read from what's set up now, never from a wizard having been finished); one that
isn't has a green Set Up, which opens the page that does it."""

from __future__ import annotations


from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QTransform
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from sprigcast.app import icons, theme
from sprigcast.app.menu_look import line_mark
from sprigcast.core.lang import tr, tt



@dataclass
class Part:
    key: str
    name: str
    icon: str
    opens: str  # the Settings page (and tab) that sets it up
    leaf: tuple[int, int, int]  # where its leaf leaves the stem, and which way it grows (1 right, -1 left)
    card_y: int
    ready: bool = False
    detail: str = ""


def parts() -> list[Part]:
    """From the pot up."""
    return [
        Part("stream", "Going Live", "broadcast", "Going Live/Destinations", (450, 420, 1), 354),
        Part("sound", "Sound", "mixer", "Sound/Devices", (450, 360, -1), 294),
        Part("picture", "Canvas", "monitor", "Canvas/Canvases", (450, 285, 1), 219),
        Part("look", "Look", "palette", "Look/Theme", (450, 220, -1), 154),
        Part("recording", "Recording", "record", "Recording/What to Record", (450, 150, 1), 84),
        Part("connections", "Connections", "plug", "Connections/Apps", (450, 95, -1), 24),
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


def picture_state(collection) -> tuple[bool, str]:
    canvas = next((c for c in collection.canvases if c.enabled), None)
    if canvas is None:
        return False, tr("Every Canvas Is Off")
    return True, f"{min(canvas.width, canvas.height)}p · {canvas.fps} fps"


def look_state() -> tuple[bool, str]:
    return True, tr(theme.THEMES.get(theme.chosen_theme(), ""))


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


def connections_state(server) -> tuple[bool, str]:
    """Ready: an app is connected now, or a device is paired."""
    from sprigcast.app.connections_page import connected_apps

    names = [name for name, _how in connected_apps(server)]
    pairing = getattr(server, "pairing", None)
    names += [device.name for device in (pairing.devices if pairing is not None else [])]
    return bool(names), _names([tr(n) for n in names], 2) or tr("No Apps Yet")


# Large screens (Petal pc-08 big-setup, user OK 12-25 "looks good"): each part's four facts, read from that page's own
# settings, as its own labels say them. Only what's cheap to read: the scene file, saved settings, nothing probed.

def _off(on: bool) -> str:
    return tr("On") if on else tr("Off")


def _canvas(collection, cid: str):
    return next((c for c in collection.canvases if c.id == cid), None)


def stream_facts(collection) -> list[tuple[str, str]]:
    from sprigcast.output.recorder import ENCODER_NAMES, _picked, codec_short
    from sprigcast.output.stream import SERVICES

    places = [o for o in collection.outputs if o.type == "stream" and o.service]
    on = [o for o in places if o.enabled] or places
    names = _names([tr(SERVICES.get(o.service, SERVICES["custom"]).label) for o in on]) if on else tr("None Yet")
    first = on[0] if on else None
    canvas = _canvas(collection, first.canvas) if first else next((c for c in collection.canvases if c.enabled), None)
    picture = bitrate = "—"
    if canvas is not None:
        w, h = first.size if first is not None and first.size else canvas.output_size()
        fps = first.fps if first is not None and first.fps else canvas.fps
        picture = f"{min(w, h)}p · {fps} fps"
    if first is not None:
        bitrate = tr("Set by Twitch") if first.enhanced else tr("{value} kbps", value=f"{first.bitrate_kbps:,}")
    codec = collection.stream_encoder.encoder
    if codec == "auto":
        encoder = tr("Automatic ({value})", value=codec_short(_picked).replace(" (CPU)", "")) if _picked else tr("Automatic")
    else:
        encoder = tr(ENCODER_NAMES.get(codec, codec))
    return [(tt("Destinations"), names), (tt("Picture"), picture), (tt("Bitrate"), bitrate), (tt("Encoder"), encoder)]


def canvas_facts(collection) -> list[tuple[str, str]]:
    def size(cid: str) -> str:
        canvas = _canvas(collection, cid)
        if canvas is None or not canvas.enabled:
            return tr("Off")
        return f"{canvas.width} × {canvas.height}"

    first = next((c for c in collection.canvases if c.enabled), None)
    sent = "—"
    if first is not None:
        w, h = first.output_size()
        sent = tr("Same as the Canvas") if (w, h) == (first.width, first.height) else f"{w} × {h}"
    return [(tt("Horizontal"), size("horizontal")), (tt("Vertical"), size("vertical")),
            (tt("Frame Rate"), f"{first.fps} fps" if first else "—"), (tt("Sent As"), sent)]


def recording_facts(collection, folder: Path) -> list[tuple[str, str]]:
    rec = collection.recording
    if rec.sound_only != "off":
        kind, quality = rec.sound_only.upper(), tr("Sound Only")
    else:
        kind = rec.container.upper()
        quality = tr("Same as the Stream") if rec.same_as_stream else tr("{value} kbps", value=f"{rec.bitrate_kbps:,}")
    return [(tt("Saved To"), crumb(folder)), (tt("File Type"), kind), (tt("Quality"), quality),
            (tt("Clips"), tr("Last {value} s", value=rec.replay_seconds))]


def sound_facts(collection) -> list[tuple[str, str]]:
    from sprigcast.core import systems
    from sprigcast.sources.audio import device_label

    ids = collection.global_device_ids()
    by_kind = {s.kind: s for s in collection.sources if s.id in ids}

    def device(kind: str) -> str:
        source = by_kind.get(kind)
        if source is None or not collection.audio.global_devices:
            return tr("None")
        name = str(source.settings.get("device", "default"))
        return tt(systems.default_device_label(kind)) if name == "default" else device_label(name)

    listen = collection.audio.monitor_device
    return [(tt("Mic"), device("audio_input")), (tt("Desktop sound"), device("audio_output")),
            (tt("Listen through"), device_label(listen) if listen else tt(systems.default_device_label())),
            (tt("App Split"), _off(collection.audio.split_on))]


def look_facts() -> list[tuple[str, str]]:
    return [(tt("Theme"), tr(theme.THEMES.get(theme.chosen_theme(), ""))),
            (tt("Colors"), tt(theme.COLOR_PRESETS[theme.chosen_colors()])),
            (tt("Text Size"), tr(theme.TEXT_SIZES[theme.chosen_text_size()][0])),
            (tt("Spacing"), tr(theme.SPACINGS[theme.chosen_spacing()][0]))]


def connections_facts(server) -> list[tuple[str, str]]:
    from PySide6.QtCore import QSettings

    from sprigcast.app.connections_page import connected_apps
    from sprigcast.app.control_server import ENABLED
    from sprigcast.chat import tikfinity

    apps = [name for name, how in connected_apps(server) if how != "Paired device" and name != "TikFinity"]
    pairing = getattr(server, "pairing", None)
    # (Dew, 0.7 build 5 PC: "Paired Devices 2" here, "1 Paired" on Phone & Guests, which counts phones only) what
    # they are, so the two agree: "Companion App · Stream Deck"
    from sprigcast.app.phone_chat_window import PHONE_NAMES

    kinds = [tr(PHONE_NAMES.get(d.name, d.name)) for d in (pairing.devices if pairing is not None else [])]
    paired = (f"{len(kinds)}: " + _names(kinds, 2)) if kinds else ""
    remote = QSettings().value(ENABLED, True, type=bool)  # the one switch, not the password in the keyring
    return [(tt("Remote control"), _off(remote)),
            (tt("Connected now"), _names([tr(a) for a in apps], 2) if apps else tt("None yet")),
            (tt("Paired devices"), paired or tt("None yet")),
            ("TikFinity", tr("Linked") if tikfinity.linked() else tr("Not Linked"))]


class PartCard(QFrame):
    """One part of the setup as a flat row (0.8 flat, user OK 12-24): its tile, its name and what it is now, a quiet
    Ready chip or a green Set Up. A click opens its page."""

    opened = Signal(str)

    def __init__(self, part: Part, parent: QWidget | None = None):
        super().__init__(parent)
        self.part = part
        self.setObjectName("setupPart")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 8, 2, 8)
        row.setSpacing(12)
        self.tile = QLabel()
        line_mark(self.tile, part.icon, 22)  # (user 12-26) plain line icons
        self.tile.setFixedSize(28, 28)
        words = QVBoxLayout()
        words.setSpacing(0)
        self.name, self.detail = QLabel(tt(part.name)), QLabel()
        self.name.setObjectName("setRowName")
        self.detail.setObjectName("tileNote")
        for label in (self.name, self.detail):
            label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            words.addWidget(label)
        self.tick = QLabel("● " + tr("Ready"))  # quiet: a status, not a button
        self.tick.setObjectName("setupReady")
        self.tick.setAccessibleName(tr("Ready"))
        self.tick.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.button = QPushButton(tt("Set Up"))
        self.button.setAutoDefault(False)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
        self.button.clicked.connect(lambda: self.opened.emit(part.opens))
        row.addWidget(self.tile, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(words, 1)
        row.addWidget(self.tick, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.show_state()

    def show_state(self) -> None:
        ready = self.part.ready
        self.full = self.part.detail
        self.tick.setVisible(ready)
        self.button.setVisible(not ready)
        self.setStyleSheet(
            f"QFrame#setupPart {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE};"
            " border-radius: 0px; }"
            f"QFrame#setupPart:hover {{ background: {theme.RAISED}; }}"
            f"QFrame#setupPart:focus {{ border-bottom: 1px solid {theme.TEXT_BRIGHT}; }}"
            f"QLabel#tileNote {{ color: {theme.LABEL}; font-size: 12px; background: transparent; }}"
            f"QLabel#setupReady {{ color: {theme.ACCENT}; background: transparent; font-size: 12px;"
            " font-weight: 800; padding: 0px 4px; }")
        self.setAccessibleName(f"{self.name.text()}: {tr('Ready') if ready else tr('Not set up')}, {self.part.detail}")
        self.setToolTip(self.part.detail)
        self._fit()

    def _fit(self) -> None:
        # (Lichen, 0.7-3 at 1085 wide) the name keeps its words whole, and when there's no room Set Up becomes its
        # icon with the words in its tip (small screens: icons)
        words = self.name.fontMetrics().horizontalAdvance(self.name.text()) + 4
        self.name.setMinimumWidth(words)
        full = self.button.fontMetrics().horizontalAdvance(tt("Set Up")) + 40
        tight = self.width() < 4 + 28 + 24 + words + full + 30
        if tight != (self.button.text() == ""):
            self.button.setText("" if tight else tt("Set Up"))
            self.button.setIcon(icons.icon("gear", theme.TEXT_BRIGHT, 16) if tight else QIcon())
            self.button.setToolTip(tt("Set Up") if tight else "")
        self.detail.setText(self.detail.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight,
                                                                 max(40, self.detail.width())))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self, self._fit)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.opened.emit(self.part.opens)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.opened.emit(self.part.opens)
            return
        super().keyPressEvent(event)


BIG_W, BIG_H = 900, 520  # (Petal big-setup) the page's size that takes six cells with their facts
BIG_ORDER = (("stream", "picture", "recording"), ("sound", "look", "connections"))  # rows of three


def _fact_style() -> str:
    return (f"QLabel#factName {{ color: {theme.LABEL}; font-size: 13px; font-weight: 600; background: transparent; }}"
            f"QLabel#factValue {{ color: {theme.TEXT_BRIGHT}; font-size: 14px; font-weight: 700;"
            " background: transparent; }")


class PartCell(QFrame):
    """(Petal big-setup, user OK 12-25 "looks good") one part on a large page: a tinted bar with its tile, name and
    Ready or Set Up and an arrow, then four facts read from that page's own settings. A click opens its page."""

    opened = Signal(str)

    def __init__(self, part: Part, parent: QWidget | None = None):
        super().__init__(parent)
        self.part = part
        self.setObjectName("setupCell")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        bar = self.bar = QFrame(self)
        bar.setObjectName("cellBar")
        bar.setFixedHeight(44)
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 0, 12, 0)
        row.setSpacing(10)
        tile = QLabel(bar)
        line_mark(tile, part.icon, 22)
        tile.setFixedSize(26, 26)
        self.name = QLabel(tt(part.name), bar)
        self.name.setObjectName("cellName")
        self.tick = QLabel("● " + tr("Ready"), bar)
        self.tick.setObjectName("setupReady")
        self.tick.setAccessibleName(tr("Ready"))
        self.button = QPushButton(tt("Set Up"), bar)
        self.button.setAutoDefault(False)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setStyleSheet(theme.SMALL_PILL_STYLE + theme.SAVE_COLORS)
        self.button.clicked.connect(lambda: self.opened.emit(part.opens))
        arrow = QLabel(bar)
        arrow.setPixmap(icons.icon("chevron-down", theme.MUTED, 14).pixmap(QSize(14, 14))
                        .transformed(QTransform().rotate(-90)))  # it opens the page: the arrow points right
        arrow.setFixedSize(14, 14)
        for label in (tile, self.name, self.tick, arrow):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(tile)
        row.addWidget(self.name, 1)
        row.addWidget(self.tick)
        row.addWidget(self.button)
        row.addWidget(arrow)
        col.addWidget(bar)
        self.rows: list[tuple[QLabel, QLabel]] = []
        for _ in range(4):
            line = QFrame(self)
            line.setObjectName("factLine")
            fact = QHBoxLayout(line)
            fact.setContentsMargins(16, 0, 12, 0)
            fact.setSpacing(12)
            name, value = QLabel(line), QLabel(line)
            name.setObjectName("factName")
            value.setObjectName("factValue")
            value.setWordWrap(True)  # (names are never cut) a long device name takes a second line
            for label in (name, value):
                label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            fact.addWidget(name, 2)
            fact.addWidget(value, 3)
            col.addWidget(line, 1)
            self.rows.append((name, value))
        self.setStyleSheet(
            f"QFrame#setupCell {{ background: transparent; border: none; border-right: 1px solid {theme.PANE_LINE};"
            f" border-bottom: 1px solid {theme.PANE_LINE}; border-radius: 0px; }}"
            f"QFrame#setupCell:hover {{ background: {theme.RAISED}; }}"
            f"QFrame#setupCell:focus {{ border-bottom: 1px solid {theme.TEXT_BRIGHT}; }}"
            f"QFrame#cellBar {{ background: {theme.PANE_TITLE}; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}"
            f"QLabel#cellName {{ color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800; background: transparent; }}"
            f"QLabel#setupReady {{ color: {theme.ACCENT}; background: transparent; font-size: 12px; font-weight: 800;"
            " padding: 0px 4px; }"
            f"QFrame#factLine {{ background: transparent; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}"
            + _fact_style())

    def show_state(self, facts: list[tuple[str, str]]) -> None:
        ready = self.part.ready
        self.tick.setVisible(ready)
        self.button.setVisible(not ready)
        for (name, value), (words, said) in zip(self.rows, list(facts) + [("", "")] * (4 - len(facts))):
            name.setText(words)
            value.setText(said)
        self.setAccessibleName(f"{self.name.text()}: {tr('Ready') if ready else tr('Not set up')}, {self.part.detail}")
        self.setToolTip(self.part.detail)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.opened.emit(self.part.opens)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.opened.emit(self.part.opens)
            return
        super().keyPressEvent(event)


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


class ComputerBar(QFrame):
    """(Petal big-setup) "This Computer": the last Optimize check's four facts, with Optimize Again (sky)."""

    optimize = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("computerBar")
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        bar = QFrame(self)
        bar.setObjectName("cellBar")
        bar.setFixedHeight(44)
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 0, 12, 0)
        row.setSpacing(10)
        tile = QLabel(bar)
        line_mark(tile, "health", 22)  # (Petal big-setup) this computer's health
        tile.setFixedSize(26, 26)
        name = QLabel(tt("This Computer"), bar)
        name.setObjectName("cellName")
        self.when = QLabel(bar)
        self.when.setObjectName("factName")
        self.again = QPushButton(tt("Optimize Again"), bar)
        self.again.setAutoDefault(False)
        self.again.setCursor(Qt.CursorShape.PointingHandCursor)
        self.again.setStyleSheet(theme.SMALL_PILL_STYLE + theme.APPLY_COLORS)
        self.again.clicked.connect(self.optimize)
        row.addWidget(tile)
        row.addWidget(name)
        row.addWidget(self.when, 1)
        row.addWidget(self.again)
        col.addWidget(bar)
        facts = QFrame(self)
        facts.setObjectName("computerFacts")
        line = QHBoxLayout(facts)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(0)
        self.rows: list[tuple[QLabel, QLabel]] = []
        for at in range(4):
            box = QFrame(facts)
            box.setObjectName("computerFact" if at < 3 else "computerFactEnd")
            words = QVBoxLayout(box)
            words.setContentsMargins(16, 8, 12, 8)
            words.setSpacing(2)
            name_l, value = QLabel(box), QLabel(box)
            name_l.setObjectName("factName")
            value.setObjectName("factValue")
            value.setWordWrap(True)
            words.addWidget(name_l)
            words.addWidget(value)
            line.addWidget(box, 1)
            self.rows.append((name_l, value))
        col.addWidget(facts)
        self.setStyleSheet(
            f"QFrame#computerBar {{ background: transparent; border: none; }}"
            f"QFrame#cellBar {{ background: {theme.PANE_TITLE}; border: none; border-bottom: 1px solid {theme.PANE_LINE}; }}"
            f"QLabel#cellName {{ color: {theme.TEXT_BRIGHT}; font-size: 15px; font-weight: 800; background: transparent; }}"
            f"QFrame#computerFact {{ border: none; border-right: 1px solid {theme.PANE_LINE}; background: transparent; }}"
            f"QFrame#computerFactEnd {{ border: none; background: transparent; }}" + _fact_style())

    def show_check(self, found: dict | None) -> None:
        facts = computer_facts(found)
        if not facts:
            self.when.setText(tr("Optimize hasn't checked this computer yet."))
            self.again.setText(tt("Optimize Now"))
        else:
            from PySide6.QtCore import QDateTime, QLocale

            at = QDateTime.fromSecsSinceEpoch(int(found["when"]))
            day = (tr("today") if at.date() == QDateTime.currentDateTime().date()
                   else QLocale().toString(at.date(), QLocale.FormatType.ShortFormat))
            self.when.setText(tr("From your last Optimize check, {day} at {time}", day=day,
                                 time=QLocale().toString(at.time(), QLocale.FormatType.ShortFormat)))
            self.again.setText(tt("Optimize Again"))
        for (name, value), (words, said) in zip(self.rows, facts or [("", "")] * 4):
            name.setText(words)
            value.setText(said)
            name.parentWidget().setVisible(bool(facts))


# (0.8 flat, Petal set13, user OK 12-24) left column, then right: what you send, then what shapes it
COLUMNS = (("stream", "picture", "recording"), ("sound", "look", "connections"))
TWO_FROM = 700  # the page's width that takes two columns of rows


class SetupPage(QWidget):
    """"5 of 6 Ready" over six flat rows in two columns (one on a narrow page), each row hugging its words."""

    opened = Signal(str)
    optimize = Signal()  # This Computer's Optimize Again

    def __init__(self, collection, folder: Path, server=None, parent: QWidget | None = None):
        super().__init__(parent)
        from PySide6.QtWidgets import QGridLayout, QProgressBar

        self.collection, self.folder, self.server = collection, folder, server
        self.parts = parts()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 6, 0, 0)
        box.setSpacing(0)
        self.count = QLabel()
        self.count.setObjectName("setupCount")
        self.count.setStyleSheet(f"QLabel#setupCount {{ color: {theme.TEXT_BRIGHT}; background: transparent;"
                                 f" font-size: 15px; font-weight: 800; padding: 4px 0px 8px 0px; }}")
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(14)
        head.addWidget(self.count)
        # (Petal big-setup) on a large page: how far along, and what a click does
        self.progress = QProgressBar(self)
        self.progress.setTextVisible(False)
        self.progress.setFixedSize(220, 6)
        self.progress.setRange(0, len(parts()))
        self.progress.setStyleSheet(f"QProgressBar {{ background: {theme.FIELD}; border: none; border-radius: 3px; }}"
                                    f"QProgressBar::chunk {{ background: {theme.ACCENT}; border-radius: 3px; }}")
        head.addWidget(self.progress, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addStretch(1)
        self.hint = QLabel(tr("Click an area to open its page."), self)
        self.hint.setStyleSheet(f"color: {theme.LABEL}; font-size: 13px; background: transparent;")
        head.addWidget(self.hint)
        self.head = QFrame(self)
        self.head.setObjectName("setupHead")
        self.head.setStyleSheet(f"QFrame#setupHead {{ background: transparent; border: none;"
                                f" border-bottom: 1px solid {theme.PANE_LINE}; }}")
        self.head.setLayout(head)
        box.addWidget(self.head)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(32)
        self.grid.setVerticalSpacing(0)
        box.addLayout(self.grid)
        self.cards: dict[str, PartCard] = {}
        for part in self.parts:
            card = self.cards[part.key] = PartCard(part, self)
            card.opened.connect(self.opened)
        # (Petal big-setup, user OK 12-25) a large page: six cells, three across, then This Computer
        self.big = QWidget(self)
        big = QVBoxLayout(self.big)
        big.setContentsMargins(0, 0, 0, 0)
        big.setSpacing(0)
        cells = QGridLayout()
        cells.setContentsMargins(0, 0, 0, 0)
        cells.setSpacing(0)
        self.cells: dict[str, PartCell] = {}
        for r, keys in enumerate(BIG_ORDER):
            for c, key in enumerate(keys):
                part = next(p for p in self.parts if p.key == key)
                cell = self.cells[key] = PartCell(part, self.big)
                cell.opened.connect(self.opened)
                cells.addWidget(cell, r, c)
            cells.setRowStretch(r, 1)
        for c in range(3):
            cells.setColumnStretch(c, 1)
        big.addLayout(cells, 1)
        self.computer = ComputerBar(self.big)
        self.computer.optimize.connect(self.optimize)
        big.addWidget(self.computer)
        box.addWidget(self.big, 1)
        self.stretch = QWidget(self)  # the small page's rows hug the top
        box.addWidget(self.stretch, 1)
        self.columns = 0
        self.large = None
        self._lay(2)
        self._size_up(False)
        self.refresh()

    def _size_up(self, large: bool) -> None:
        """Six cells with their facts on a large page, the six rows on a smaller one."""
        if large == self.large:
            return
        self.large = large
        for card in self.cards.values():
            card.setVisible(not large)
        self.big.setVisible(large)
        self.stretch.setVisible(not large)
        self.progress.setVisible(large)
        self.hint.setVisible(large)
        if large:
            self._fill_facts()

    def _lay(self, columns: int) -> None:
        if columns == self.columns:
            return
        self.columns = columns
        while self.grid.count():
            self.grid.takeAt(0)
        order = [key for col in COLUMNS for key in col]
        for at, key in enumerate(order):
            if columns == 2:
                self.grid.addWidget(self.cards[key], at % 3, at // 3)
            else:
                self.grid.addWidget(self.cards[key], at, 0)
        for col in range(2):
            self.grid.setColumnStretch(col, 1 if col < columns else 0)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        size = event.size()
        self._lay(2 if size.width() >= TWO_FROM else 1)
        self._size_up(size.width() >= BIG_W and size.height() >= BIG_H)

    # What's ready -----------------------------------------------------------------

    def refresh(self) -> None:
        self._put("stream", *stream_state(self.collection))
        self._put("sound", *sound_state(self.collection))
        self._put("picture", *picture_state(self.collection))
        self._put("look", *look_state())
        self._put("connections", *connections_state(self.server))
        self._ask_folder()
        self._say()

    def _put(self, key: str, ready: bool, detail: str) -> None:
        card = self.cards[key]
        card.part.ready, card.part.detail = ready, detail
        card.show_state()
        cell = getattr(self, "cells", {}).get(key)
        if cell is not None and self.large:
            cell.part.ready, cell.part.detail = ready, detail
            cell.show_state(self._facts(key))

    def _facts(self, key: str) -> list[tuple[str, str]]:
        """A part's four facts; a fact that can't be read just isn't shown (never a wrong one)."""
        import logging

        try:
            if key == "stream":
                return stream_facts(self.collection)
            if key == "picture":
                return canvas_facts(self.collection)
            if key == "recording":
                return recording_facts(self.collection, self.folder)
            if key == "sound":
                return sound_facts(self.collection)
            if key == "look":
                return look_facts()
            if key == "connections":
                return connections_facts(self.server)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).debug("my setup: %s facts not read", key, exc_info=True)
        return []

    def _fill_facts(self) -> None:
        from sprigcast.app import optimize

        for key, cell in self.cells.items():
            card = self.cards[key]
            cell.part.ready, cell.part.detail = card.part.ready, card.part.detail
            cell.show_state(self._facts(key))
        self.computer.show_check(optimize.last_check())

    def _ask_folder(self) -> None:
        from sprigcast.core import workers

        asked = self._asked = workers.run(lambda: folder_state(self.folder), name="recordings-folder")
        self._put("recording", False, tr("Checking…"))
        self.cards["recording"].button.hide()

        def look() -> None:
            if asked is not self._asked:
                return
            if not asked.done():
                QTimer.singleShot(60, self, look)
                return
            try:
                self._put("recording", *recording_state(self.collection, asked.result()))
            except Exception:  # noqa: BLE001 (a drive that can't be read)
                self._put("recording", False, tr("Folder Not Found"))
            self._say()

        look()

    def _say(self) -> None:
        ready = sum(p.ready for p in self.parts)
        self.count.setText(tr("{ready} of {all} Ready", ready=ready, all=len(self.parts)))
        self.progress.setValue(ready)
