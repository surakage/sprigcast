"""Starter kit: a ready set of blooms from a few choices, so a first stream needs no building.

    Camera  [Elgato Facecam ▾]     Screen  [Monitor 1 ▾]     Mic  [Default ▾]
    Desktop sound  (By type | All in one)   ● Games [Full-screen game ▾]  ● Music [Usual: Spotify… ▾] ...
    Blooms  ☑ Starting soon  ☑ Just Chatting  ☑ Gaming  ☑ Be right back  ☑ Ending
    ☑ Vertical versions too

Makes a "Main Scenes" folder (the Live folder) on each shape, a Webcam sprig used by the blooms
with a camera, and adds the mic and desktop sound once (sound plays in every bloom on both shapes).
`build_starter` does the work and is plain data in, data out, so it's tested without a screen.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import logging

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from sprigcast.core import systems
from sprigcast.app import theme
from sprigcast.core.device_makers import label as camera_label
from sprigcast.core.edit import cover
from sprigcast.core.scene import PART_KIND, Scene, SceneCollection, SceneItem, SourceConfig
from sprigcast.sources.audio import device_label as sound_label
from sprigcast.core.lang import tr, tt
from sprigcast.app.card import SAVE_PILL, CardDialog

log = logging.getLogger(__name__)

BLOOMS = ("Starting soon", "Just Chatting", "Gaming", "Be right back", "Ending")
TITLES = {"Starting soon": "Starting Soon", "Be right back": "Be Right Back", "Ending": "Thanks For Watching!"}
TITLE_FONT = "Nunito-ExtraBold.ttf"
WITH_CAMERA = {"Just Chatting", "Gaming"}
FULL_CAMERA = "Just Chatting"  # the camera fills this one; the others have it in a corner
ART = {"Starting soon": "sloth-starting.png", "Be right back": "sloth-brb.png", "Ending": "sloth-ending.png"}
BACKGROUND = "#16241dff"
DEFAULT_IDS = {"starting", "starting-v", "brb", "brb-v"}  # the example blooms a fresh install starts with


@dataclass
class StarterChoice:
    camera: dict | None = None  # camera source settings (name, path, width, height, fps, mirror)
    monitor: tuple[int, int, int] | None = None  # index, width, height
    mic: str | None = "default"  # device name, "default", or None for no mic
    desktop: str | bool | None = "default"  # speakers to capture: name, "default", or None/False for none
    # Sound by type instead (Games, Music, ...): type key -> exe names picked, or None for the usual apps.
    # When set, `desktop` is left out so nothing plays twice.
    app_sounds: dict[str, list[str] | None] | None = None
    blooms: list[str] = field(default_factory=lambda: list(BLOOMS))
    vertical: bool = True
    replace_example: bool = True
    names: dict[str, str] = field(default_factory=dict)  # a bloom's own name instead ("Gaming" -> "Screen")
    capture: dict | None = None  # a capture card (camera source settings): fills the Gaming bloom instead of the screen
    capture_audio: str | None = None  # the capture card's sound (an input device), added once like the mic
    # Get started's show ("podcasts", "gaming"...): blooms laid out for it, with shared sprigs (app/starter_templates)
    show: str | None = None
    live: bool = True  # going live (chat and alerts spots); False: recording only
    places: list[str] | None = None  # the places picked (the chat box needs one whose chat SprigCast shows)


def is_fresh(collection: SceneCollection) -> bool:
    """Only the example blooms that come with a new install (nothing of the person's own yet)."""
    shows = {s.id for s in collection.scenes if s.kind == "show"}
    # the example blooms' own sprigs (named after them, made when blooms began holding sprigs only) don't count
    own = {s.name for s in collection.scenes if s.id in DEFAULT_IDS}
    own |= {n.removesuffix(" (vertical)") for n in own}
    return shows <= DEFAULT_IDS and all(p.name in own for p in collection.parts())


def build_starter(collection: SceneCollection, choice: StarterChoice) -> list[str]:
    """Add the starter blooms to `collection` and return their ids (horizontal ones first)."""
    if choice.replace_example:
        _drop_example(collection)
    if choice.vertical:  # vertical versions: switch the vertical canvas on if it was off
        for canvas in collection.canvases:
            canvas.enabled = True
    canvases = [c for c in collection.canvases if c.enabled or c is collection.canvases[0]]
    main = canvases[0]
    if not choice.vertical:
        canvases = [main]
    camera_src = None
    if choice.camera is not None:
        camera_src = SourceConfig(id=collection.new_source_id("camera"), kind="camera", name="Camera",
                                  settings=dict(choice.camera))
        collection.sources.append(camera_src)
    webcam = None
    if camera_src is not None and choice.show is None:  # one Webcam sprig: move or restyle it once, every bloom follows
        cam_w, cam_h = int(choice.camera.get("width", 1280)), int(choice.camera.get("height", 720))
        scale = main.width * 0.3 / cam_w
        webcam = Scene(id=collection.new_id("part"), name="Webcam", canvas=main.id, kind="part", items=[
            SceneItem(source=camera_src.id, scale=scale, x=main.width - cam_w * scale - 40,
                      y=main.height - cam_h * scale - 40)])
        collection.scenes.append(webcam)
    capture_src = None
    if choice.capture is not None:
        capture_src = SourceConfig(id=collection.new_id("capture"), kind="camera", name="Capture card",
                                   settings=dict(choice.capture))
        collection.sources.append(capture_src)
        cap_w, cap_h = int(choice.capture.get("width", 1920)), int(choice.capture.get("height", 1080))
    screen_src = None
    if choice.monitor is not None and capture_src is None:
        index, _w, _h = choice.monitor
        screen_src = SourceConfig(id=collection.new_id("display"), kind="display_capture", name=f"Screen {index}",
                                  settings={"monitor": index, "cursor": True})
        collection.sources.append(screen_src)
    made: list[str] = []
    first_ids: dict[str, str] = {}
    pictures: dict[str, SourceConfig] = {}  # one sloth source per bloom name, shared by both shapes
    if choice.show is not None:
        made = _build_show(collection, choice, canvases, main, camera_src, capture_src, screen_src, pictures)
        canvases = []  # done: the plain starter below is for the Starter kit
    for canvas in canvases:
        folder = next((f for f in collection.folders_for(canvas.id) if f.name == "Main Scenes"), None) \
            or collection.add_folder(canvas.id, "Main Scenes")
        folder.live = True
        background = SourceConfig(id=collection.new_id("bg"), kind="color", name="Background",
                                  settings={"color": BACKGROUND, "width": canvas.width, "height": canvas.height})
        collection.sources.append(background)
        placement = None
        if webcam is not None:
            placement = SourceConfig(id=collection.new_id("part-src"), kind=PART_KIND, name="Webcam",
                                     settings={"scene": webcam.id})
            collection.sources.append(placement)
        for name in choice.blooms:
            items = [SceneItem(source=background.id)]
            if name == "Gaming" and capture_src is not None:  # the console fills the canvas (cropped to its shape)
                crop, scale = cover((cap_w, cap_h), (canvas.width, canvas.height))
                items.append(SceneItem(source=capture_src.id, crop=crop, scale=scale))
            elif name == "Gaming" and screen_src is not None:
                _w, _h = choice.monitor[1], choice.monitor[2]
                fit = min(canvas.width / max(1, _w), canvas.height / max(1, _h))
                items.append(SceneItem(source=screen_src.id, scale=fit, x=(canvas.width - _w * fit) / 2,
                                       y=(canvas.height - _h * fit) / 2))
            if name == FULL_CAMERA and camera_src is not None:
                # Just Chatting: the camera fills the whole canvas (cropped to its shape, no empty strips).
                crop, scale = cover((cam_w, cam_h), (canvas.width, canvas.height))
                items.append(SceneItem(source=camera_src.id, crop=crop, scale=scale))
            elif name in WITH_CAMERA and placement is not None:
                fit = min(canvas.width / main.width, canvas.height / main.height)
                items.append(SceneItem(source=placement.id, scale=fit))
            if name in TITLES:
                items.append(title_item(collection, name, canvas))
            if name in ART:
                items.append(_sloth_item(collection, pictures, name, canvas))
            shown = choice.names.get(name) or name
            label = shown if canvas is main else f"{shown} (vertical)"
            scene = Scene(id=collection.new_id("scene"), name=label, canvas=canvas.id, folder=folder.id,
                          items=items, linked_to=None if canvas is main else first_ids.get(name))
            collection.scenes.append(scene)
            made.append(scene.id)
            if canvas is main:
                first_ids[name] = scene.id
        if made:
            first = next(s for s in collection.scenes if s.id in made and s.canvas == canvas.id)
            collection.active_scenes[canvas.id] = first.id
    _add_sound(collection, "audio_input", choice.mic, "Mic")
    _add_sound(collection, "audio_input", choice.capture_audio, "Capture sound")
    if choice.app_sounds is not None:
        _add_app_sounds(collection, choice.app_sounds)
    else:
        desktop = "default" if choice.desktop is True else (choice.desktop or None)
        _add_sound(collection, "audio_output", desktop, "Desktop Sound")
    collection.wrap_blooms()  # each bloom shows one sprig named after it, where its parts are edited
    return made


def _build_show(collection, choice, canvases, main, camera_src, capture_src, screen_src, pictures) -> list[str]:
    from sprigcast.app.starter_templates import build_show

    def fills(name, canvas, box):
        bx, by, bw, bh = box
        if capture_src is not None:  # the console covers its box (cropped to its shape)
            size = (int(choice.capture.get("width", 1920)), int(choice.capture.get("height", 1080)))
            crop, scale = cover(size, (round(bw), round(bh)))
            return SceneItem(source=capture_src.id, crop=crop, scale=scale, x=bx, y=by)
        if screen_src is not None:
            _i, w, h = choice.monitor
            if canvas.height > canvas.width:  # a phone shape: the middle of the screen fills its box
                crop, scale = cover((w, h), (round(bw), round(bh)))
                return SceneItem(source=screen_src.id, crop=crop, scale=scale, x=bx, y=by)
            fit = min(bw / max(1, w), bh / max(1, h))
            return SceneItem(source=screen_src.id, scale=fit, x=bx + (bw - w * fit) / 2, y=by + (bh - h * fit) / 2)
        return None

    def title_items(name, canvas):
        items = []
        if name in TITLES:
            items.append(title_item(collection, name, canvas))
        if name in ART:
            items.append(_sloth_item(collection, pictures, name, canvas))
        return items

    return build_show(collection, choice, canvases, main, camera_src, fills, title_items)


def title_item(collection: SceneCollection, name: str, canvas) -> SceneItem:
    """The bloom's words in SprigCast's own font: left of the sloth on a wide canvas, across the middle of a tall one,
    inside the lines that keep them clear of a phone app's buttons (app/safe_zones.py)."""
    from sprigcast.app import safe_zones
    from sprigcast.sources.text import load_font

    words = TITLES[name]
    size = max(48, canvas.width // 18)
    x, y = canvas.width * 0.08, canvas.height * 0.42
    clear = safe_zones.clear_area(safe_zones.ALL, canvas.width, canvas.height)
    if clear is not None:
        wide = load_font(TITLE_FONT, 100).getlength(words) / 100  # how wide the words are, per size
        size = int(min(canvas.width / 9, clear[2] * 0.94 / wide))
        x, y = clear[0] + (clear[2] - wide * size) / 2, canvas.height * 0.36
    title = SourceConfig(id=collection.new_source_id("text"), kind="text", name=collection.free_name(words, "leaf"),
                         settings={"text": words, "font": TITLE_FONT, "size": size})
    collection.sources.append(title)
    return SceneItem(source=title.id, x=x, y=y)


def _sloth_item(collection: SceneCollection, pictures: dict[str, SourceConfig], name: str, canvas) -> SceneItem:
    """The bloom's sloth picture: bottom right of a wide canvas, in the lower middle of a tall one.

    Never drawn bigger than the picture itself, so it stays sharp."""
    from sprigcast.sources.image import ART_PREFIX, image_size, resolve

    config = pictures.get(name)
    if config is None:
        config = SourceConfig(id=collection.new_id("art"), kind="image", name=f"Sloth ({name})",
                              settings={"path": ART_PREFIX + ART[name]})
        collection.sources.append(config)
        pictures[name] = config
    w, h = image_size(resolve(config.settings["path"])) or (480, 480)
    if canvas.width >= canvas.height:
        scale = min(1.0, canvas.height * 0.5 / h)
        x, y = canvas.width * 0.94 - w * scale, canvas.height * 0.9 - h * scale  # bottom right, clear of the title
    else:
        scale = min(1.0, canvas.width * 0.6 / w, canvas.height * 0.3 / h)  # fits between the title and the bottom
        x, y = (canvas.width - w * scale) / 2, canvas.height * 0.77 - h * scale  # its feet above the captions
    if scale < 1.0:  # 1/2, 1/3...: each screen pixel then blends whole picture pixels, so the fur stays clean
        whole = 1.0 / math.ceil(1.0 / scale)
        if canvas.width >= canvas.height:
            x, y = x + w * (scale - whole), y + h * (scale - whole)  # keep the bottom-right corner
        else:
            x, y = (canvas.width - w * whole) / 2, y + h * (scale - whole)
        scale = whole
    return SceneItem(source=config.id, scale=scale, x=x, y=y)


def _add_app_sounds(collection: SceneCollection, picks: dict[str, list[str] | dict | None]) -> None:
    """One row per type of sound (Games, Music, ...), each catching only its apps (a list; None = the usual
    ones) or taking an output ({"device": name}, an Elgato Wave Link channel); skips types already there."""
    from sprigcast.sources.app_audio import TYPES

    have = {str(c.settings.get("preset")) for c in collection.sources if c.kind == "app_audio"}
    for key, apps in picks.items():
        kind = TYPES.get(key)
        if kind is None or key in have:
            continue
        if isinstance(apps, dict):  # an output, like Elgato Wave Link's channel for this sound
            settings = {"preset": key, "apps": [], "device": str(apps["device"]), "auto_game": False,
                        "volume_db": 0.0, "muted": False}
        else:
            settings = {"preset": key, "apps": list(apps or []), "volume_db": 0.0, "muted": False}
            if apps:
                settings["auto_game"] = False  # a game picked by name: just that one
        collection.sources.append(SourceConfig(id=collection.new_id(f"sound-{key}"), kind="app_audio",
                                               name=kind.name, settings=settings))


def _add_sound(collection: SceneCollection, kind: str, device: str | None, name: str) -> None:
    """Once only: an existing source for the same device already plays everywhere."""
    if device is None or any(c.kind == kind and str(c.settings.get("device", "default")) == device
                             for c in collection.sources):
        return
    collection.sources.append(SourceConfig(id=collection.new_id("mic" if kind == "audio_input" else "desktop"),
                                           kind=kind, name=name,
                                           settings={"device": device, "volume_db": 0.0, "muted": False}))


def _drop_example(collection: SceneCollection) -> None:
    gone = {s.id for s in collection.scenes if s.id in DEFAULT_IDS}
    if not gone:
        return
    names = {s.name for s in collection.scenes if s.id in gone}
    collection.scenes = [s for s in collection.scenes if s.id not in gone]
    # the example blooms' own sprigs (named after them, made when blooms began holding sprigs only) go too
    own = {p.id for p in collection.parts() if p.name in names and not collection.part_uses(p.id)}
    collection.scenes = [s for s in collection.scenes if s.id not in own and s.shape_of not in own]
    collection.sources = [c for c in collection.sources if str(c.settings.get("scene")) not in own
                          or c.kind != PART_KIND]
    collection.active_scenes = {c: s for c, s in collection.active_scenes.items() if s not in gone}
    used = {i.source for s in collection.scenes for i in s.items}
    collection.sources = [c for c in collection.sources
                          if c.id in used or c.kind in ("audio_input", "audio_output", "app_audio")]
    collection.transition_rules = [r for r in collection.transition_rules
                                   if r.from_scene not in gone and r.to_scene not in gone]


def combo_style() -> str:
    """Rounded pill boxes with a soft chevron (the plain drop-down button squares off the round end)."""
    try:
        arrow = f"QComboBox::down-arrow {{ image: url({theme.nature_pictures()['chevron']}); width: 12px; height: 12px; }}"
    except OSError:
        arrow = ""
    return (f"QComboBox {{ background: {theme.FIELD}; color: {theme.TEXT_BRIGHT}; border: 1px solid {theme.FIELD_EDGE};"
            " border-radius: 10px; padding: 6px 10px; min-height: 20px; font-weight: 700; }"
            f"QComboBox:focus, QComboBox:hover {{ border-color: {theme.ACCENT}; }}"
            f"QComboBox:disabled {{ color: {theme.MUTED}; background: transparent; border-color: {theme.EDGE}; }}"
            "QComboBox::drop-down { border: none; background: transparent; width: 30px; }" + arrow)


# (Petal, build 16) a chip per bloom: picked = the pick colour, not picked = a quiet outline
CHIP_STYLE = (f"QPushButton {{ background: transparent; color: {theme.TEXT_BRIGHT}; border: 1px solid {theme.EDGE_STRONG};"
              " border-radius: 17px; padding: 7px 16px; font-weight: 700; min-height: 18px; }"
              f"QPushButton:hover {{ border-color: {theme.ACCENT}; }}" + theme.pick_checked("QPushButton"))


def _ends_short(box: QComboBox) -> None:
    """A long device or app name ends in "…" inside its box's set width, the whole name on hover and for screen
    readers (Petal, build 16: "Elgato Cam Link 4K with a very l" was cut)."""
    from PySide6.QtWidgets import QStyle, QStyleOptionComboBox

    box.ensurePolished()  # (measured in its own bold words)
    option = QStyleOptionComboBox()
    box.initStyleOption(option)
    # (Petal, build 16: Camera ended in ".." because the box cut the last dot) the room the box really draws its words
    # in, its style sheet's padding and arrow taken off, less a pixel or two so Qt never cuts again
    field = box.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                       QStyle.SubControl.SC_ComboBoxEditField, box).width()
    room = min(box.width() - 44, field - 4) if field > 0 else box.width() - 44
    metrics = box.fontMetrics()
    cut = 0
    for i in range(box.count()):
        whole = box.itemData(i, Qt.ItemDataRole.ToolTipRole) or box.itemText(i)
        shown = metrics.elidedText(whole, Qt.TextElideMode.ElideRight, room)
        if shown != whole:
            cut += 1
            box.setItemData(i, whole, Qt.ItemDataRole.ToolTipRole)
            box.setItemData(i, whole, Qt.ItemDataRole.AccessibleTextRole)
            box.setItemText(i, shown)
    if not box.property("tipsWhole"):
        box.setProperty("tipsWhole", True)
        box.currentIndexChanged.connect(lambda i, b=box: b.setToolTip(b.itemData(i, Qt.ItemDataRole.ToolTipRole) or ""))
    box.setToolTip(box.itemData(box.currentIndex(), Qt.ItemDataRole.ToolTipRole) or box.toolTip())
    if cut:
        log.info("starter kit: %d long names in a box end in \u2026", cut)


TYPE_BOX_WIDTH = 214  # a desktop sound type's picker, its switch beside it
BOX_WIDTH = 250  # every picker in the Starter Kit, so their left edges line up


class _ChipFlow(QLayout):
    """The bloom chips, as many to a line as fit, then the next line (Petal's two rows at 936 wide)."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._items: list = []
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i: int):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i: int):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._lay(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._lay(rect, True)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        widest = max((item.sizeHint().width() for item in self._items), default=0)
        return QSize(widest, self.heightForWidth(max(widest, 1)))

    def _lay(self, rect, place: bool) -> int:
        x, y, line, gap = rect.x(), rect.y(), 0, CHIP_GAP
        for item in self._items:
            size = item.sizeHint()
            if x > rect.x() and x + size.width() > rect.right() + 1:
                x, y, line = rect.x(), y + line + gap, 0
            if place:
                item.setGeometry(QRect(QPoint(x, y), size))
            x += size.width() + gap
            line = max(line, size.height())
        return y + line - rect.y()


CHIP_GAP = 10


BOX_HEIGHT = 34  # every row of the form; pills keep their radius (16) under half this


class StarterDialog(CardDialog):
    """The few choices; the main window lists the devices and calls build_starter with the answer.

    (Petal, build 16 review row 11, user "good" 12-31) the standard flat pop-up: a title bar with its line icon, cards
    on the dark middle (Your Gear and Blooms to Make on the left, Desktop Sound on the right), and a foot with Not Now
    and the light green Make My Blooms. Same choices and defaults as before; the intro words went.
    """

    WIDTH = 936  # the card: fits a 1024 x 768 screen

    def __init__(self, cameras: list, monitors: list, mics: list[str], fresh: bool, both_shapes: bool,
                 parent: QWidget | None = None, speakers: list[str] | None = None,
                 running_apps: list[str] | None = None):
        from sprigcast.app import settings_window as sw
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.rail_window import title_icon
        from sprigcast.app.settings_cards import Block, SetCard, line
        from sprigcast.app.settings_parts import style as parts_style

        super().__init__("Starter kit", parent, width=self.WIDTH + 40)
        self.cameras, self.monitors = cameras, monitors
        self.flat_shell()
        mark = QLabel()
        mark.setPixmap(title_icon("sprig"))
        mark.setStyleSheet("background: transparent;")
        self._head.layout().insertWidget(0, mark)
        self.body.setContentsMargins(20, 18, 20, 18)
        inner = self._scroll.widget()
        # the darker well under its cards, as the plugin pop-ups' middle (by name: a bare "background" reaches every
        # box inside)
        inner.setStyleSheet(f"#popCardBody {{ background: {theme.BG}; }}")
        self._scroll.viewport().setObjectName("starterWell")
        self._scroll.viewport().setStyleSheet(f"#starterWell {{ background: {theme.BG}; }}")
        cards = QWidget()
        cards.setObjectName("settingsWindow")  # the Settings cards' look, on these cards only
        cards.setStyleSheet(sw.window_style() + parts_style() + "#settingsWindow { background: transparent; }")
        columns = QHBoxLayout(cards)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(18)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(18)
        right.setSpacing(18)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        self.body.addWidget(cards)

        style = combo_style()

        def box() -> QComboBox:
            made = QComboBox()
            made.setStyleSheet(style)
            made.setCursor(Qt.CursorShape.PointingHandCursor)
            made.setFixedHeight(BOX_HEIGHT)
            made.setFixedWidth(BOX_WIDTH)
            made.setProperty("snug", True)  # (card.fit_texts) a long device name ends in "…", the box keeps its width
            return made

        self.camera = box()
        self.camera.addItem(tr("No camera"), None)
        from sprigcast.sources.camera import is_virtual

        # (Dew, build 18, G6) a real camera first, virtual ones (Elgato Virtual Camera, OBS) after, as Get Started
        for cam in sorted(cameras, key=lambda c: is_virtual(c.name)):
            self.camera.addItem(camera_label(cam.name), cam)
        if cameras:
            self.camera.setCurrentIndex(1)
        self.screen_box = box()
        self.screen_box.addItem(tr("No screen"), None)
        for monitor in monitors:
            self.screen_box.addItem(tr(monitor.label), monitor)
        if monitors:
            self.screen_box.setCurrentIndex(1 + next((i for i, m in enumerate(monitors) if m.primary), 0))
        self.mic = box()
        # (Petal, build 16) the line already says Mic: "Default Mic (Follows the System)" was cut in its box
        self.mic.addItem(tt(systems.on_windows("Default (follows Windows)", "Default (follows the system)")),
                         "default")
        for name in mics:
            self.mic.addItem(sound_label(name), name)
        self.mic.addItem(tr("No mic"), None)
        for made in (self.camera, self.screen_box, self.mic):
            _ends_short(made)
        gear = SetCard("camera", "Your gear")
        gear.add(line("Camera", self.camera))
        if systems.has("screen_capture") and monitors:  # (Wayland lists none: the system asks later)
            gear.add(line("Screen", self.screen_box))
        else:  # no screen capture on this system yet: not asked (user 2026-11-29)
            self.screen_box.setCurrentIndex(0)
            self.screen_box.hide()
        gear.add(line("Mic", self.mic))
        left.addWidget(gear)

        # Which blooms: a chip each, picked in the pick colour, the count under the card's name
        blooms = self.blooms_card = SetCard("bloom", "Blooms to make")
        chips = QWidget()
        flow = _ChipFlow(chips)
        self.bloom_boxes: dict[str, QPushButton] = {}
        for name in BLOOMS:
            chip = QPushButton(tt(name))
            chip.setCheckable(True)
            chip.setStyleSheet(CHIP_STYLE)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setAutoDefault(False)
            chip.toggled.connect(lambda _on: self._count())
            self.bloom_boxes[name] = chip
            flow.addWidget(chip)
        blooms.add(Block(chips, top=14, bottom=10))
        self.vertical = Switch()
        self.vertical.setCursor(Qt.CursorShape.PointingHandCursor)
        self.vertical.setChecked(both_shapes)
        vertical_tip = "" if both_shapes else "Also switches on the vertical canvas, so you stream both shapes at once"
        blooms.add(line("Vertical versions", self.vertical, tip=vertical_tip or "TikTok, Shorts, Reels"))
        self.replace = Switch()
        self.replace.setCursor(Qt.CursorShape.PointingHandCursor)
        self.replace.setChecked(fresh)
        replace_row = line("Replace the example blooms", self.replace)
        blooms.add(replace_row)
        replace_row.setVisible(fresh)
        self.replace.setVisible(fresh)
        left.addWidget(blooms)
        left.addStretch(1)
        right.addWidget(self._desktop_section(style, speakers or [], running_apps or []))
        right.addStretch(1)
        for chip in self.bloom_boxes.values():
            chip.setChecked(True)

        self.go = self.add_buttons("Make my blooms", cancel="Not now")
        self.go.setStyleSheet(SAVE_PILL)  # (light green in both themes, the default button)
        self.foot = self.go.parentWidget()
        self._count()
        log.info("starter kit: %d cameras, %d screens, %d mics, %d outputs", len(cameras), len(monitors), len(mics),
                 len(speakers or []))

    def _desktop_section(self, style: str, speakers: list[str], running: list[str]) -> QWidget:
        """Desktop sound: a line per type (Games, Music, ...), its picker and its switch at the right, or all in one."""
        from sprigcast.app.live_stage import Switch
        from sprigcast.app.settings_cards import Block, SetCard, line
        from sprigcast.sources.app_audio import sound_types
        from sprigcast.sources.audio import is_mixer_app_device

        from sprigcast.app.segmented import Segmented, same_width

        pills = Segmented([("type", "By type"), ("one", "All in one")], "type")
        self.split, self.whole = pills.buttons["type"], pills.buttons["one"]
        same_width([self.split, self.whole])
        for b, tip in ((self.split, "Games, music, voice chat... each with its own volume and mute"),
                       (self.whole, "Everything your PC plays, as one sound")):
            b.setAutoDefault(False)
            b.setToolTip(tr(tip))
        self.split.setChecked(True)
        card = SetCard("sound", "Desktop sound", action=pills)
        self.type_rows: dict[str, tuple] = {}
        self._type_lines = []
        for kind in sound_types():
            switch = Switch()
            switch.setChecked(True)
            switch.setCursor(Qt.CursorShape.PointingHandCursor)
            pick = QComboBox()
            # (Hemlock 12-25) its own sheet sets the height: the app's min-height beat a fixed 30 px
            pick.setStyleSheet(style + "QComboBox { min-height: 18px; max-height: 18px; }")
            pick.setFixedWidth(TYPE_BOX_WIDTH)
            pick.setProperty("snug", True)
            pick.setCursor(Qt.CursorShape.PointingHandCursor)
            pick.setToolTip(tr("Where this sound comes from: an output (like an Elgato Wave Link channel), or with "
                               "Show desktop audio on, the usual apps or one app that's open now."))
            both = QHBoxLayout()
            both.setSpacing(14)
            both.addWidget(pick)
            both.addWidget(switch)
            row = line(kind.name, both)
            pick.setAccessibleName(tr(kind.name))
            switch.setAccessibleName(tr("{name} on", name=tr(kind.name)))

            def show(on: bool, r=row, p=pick) -> None:  # off: its picker faded and disabled (not while unpicked)
                r.label.setStyleSheet(f"color: {theme.TEXT_BRIGHT if on else theme.MUTED};")
                p.setEnabled(on or p.currentData() == "")

            def picked(_i: int, s=switch, p=pick, name=kind.name) -> None:  # an output picked turns its type on
                if p.currentData() != "" and not s.isChecked():
                    log.info("starter: %s's output picked, so it's on", name)
                    s.setChecked(True)

            switch.toggled.connect(show)
            pick.activated.connect(picked)
            show(True)
            card.add(row)
            self._type_lines.append(row)
            self.type_rows[kind.key] = (switch, pick)
        # Outputs are always offered (names differ from PC to PC, so every one is). Desktop audio, the usual apps or
        # one open app caught out of what the PC plays, joins the list with this switch: off by default when a mixer
        # app like Elgato Wave Link already sorts sound into outputs.
        self._speakers, self._running = list(speakers), list(running)
        self.show_desktop = Switch()
        self.show_desktop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_desktop.setChecked(not any(is_mixer_app_device(n) for n in speakers) or not speakers)
        self._show_row = line("Show desktop audio", self.show_desktop,
                              tip="Also list the usual apps and apps open now, caught out of desktop audio")
        card.add(self._show_row)
        self.show_desktop.toggled.connect(self._fill_type_picks)
        self._fill_type_picks()
        self.desktop = QComboBox()
        self.desktop.setStyleSheet(style)
        self.desktop.setFixedHeight(BOX_HEIGHT)
        self.desktop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.desktop.setAccessibleName(tr("Desktop sound"))
        self.desktop.addItem(tt("Mac sound (all apps)" if systems.is_mac() else systems.on_windows(
            "Default (follows Windows)", "Default (follows the system)")), "default")
        for name in speakers:
            self.desktop.addItem(sound_label(name), name)
        self.desktop.addItem(tr("No desktop sound"), None)
        whole_row = Block(self.desktop, top=12, bottom=12)
        card.add(whole_row)
        whole_row.hide()

        def split(on: bool) -> None:
            for row in (*self._type_lines, self._show_row):
                row.setVisible(on)
            whole_row.setVisible(not on)

        self.split.toggled.connect(split)
        return card

    def _fill_type_picks(self) -> None:
        """Each type's choices: the outputs, plus (Show desktop audio) its usual apps and the apps open now."""
        from sprigcast.sources.app_audio import TYPES
        from sprigcast.sources.audio import device_label

        desktop = self.show_desktop.isChecked()
        for key, (_switch, pick) in self.type_rows.items():
            kind, before = TYPES[key], pick.currentData()
            pick.blockSignals(True)
            pick.clear()
            if not desktop:
                pick.addItem((tt("Pick an output…") if self._speakers else tt("No outputs found")), "")
            for output in self._speakers:
                pick.addItem(device_label(output), {"device": output})
            if desktop:
                if self._speakers:
                    pick.insertSeparator(pick.count())
                pick.addItem((tr("Usual: {hint}", hint=kind.hint) if kind.apps else tr(kind.hint)), None)
                for app in self._running:
                    pick.addItem((tr(app[:-4]) if app.lower().endswith(".exe") else tr(app)), [app])
            found = next((i for i in range(pick.count()) if pick.itemData(i) == before), -1)
            if found >= 0 and before != "":
                pick.setCurrentIndex(found)
            elif desktop:
                pick.setCurrentIndex(pick.findData(None))  # the usual apps, as before
            _ends_short(pick)
            pick.blockSignals(False)
            switch = self.type_rows[key][0]
            off_here = getattr(self, "_off_unpicked", set())
            self._off_unpicked = off_here
            if pick.currentData() == "" and switch.isChecked():
                # (Dew, build 18, G6) each type was on while it said "Pick an output…": off until one is picked
                log.info("starter: %s has no output picked, so it starts off", key)
                off_here.add(key)
                switch.setChecked(False)
            elif pick.currentData() != "" and key in off_here:  # (Show desktop audio: the usual apps) on again
                off_here.discard(key)
                switch.setChecked(True)
            pick.setEnabled(switch.isChecked() or pick.currentData() == "")

    def app_sounds(self) -> dict[str, list[str] | None] | None:
        """Type -> picked apps (None = usual) for the types switched on; None when it's all in one."""
        if not self.split.isChecked():
            return None
        return {key: pick.currentData() for key, (switch, pick) in self.type_rows.items()
                if switch.isChecked() and pick.currentData() != ""}  # "" = no output picked yet: none made

    def _count(self) -> None:
        """"4 of 5" under Blooms to Make's name; nothing picked means nothing to make."""
        if len(getattr(self, "bloom_boxes", {})) < len(BLOOMS) or not hasattr(self, "blooms_card"):
            return
        on = sum(b.isChecked() for b in self.bloom_boxes.values())
        self.blooms_card.set_say(tr("{on} of {value}", on=on, value=len(BLOOMS)))
        if hasattr(self, "go"):
            self.go.setEnabled(on > 0)

    def choice(self, camera_settings) -> StarterChoice:
        """The answer. `camera_settings(device)` turns the picked camera into source settings."""
        cam = self.camera.currentData()
        monitor = self.screen_box.currentData()
        return StarterChoice(
            camera=camera_settings(cam) if cam is not None else None,
            monitor=(monitor.index, monitor.width, monitor.height) if monitor is not None else None,
            mic=self.mic.currentData(),
            desktop=self.desktop.currentData(),
            app_sounds=self.app_sounds(),
            blooms=[n for n, b in self.bloom_boxes.items() if b.isChecked()],
            vertical=self.vertical.isChecked(),
            replace_example=self.replace.isChecked() and not self.replace.isHidden(),
        )
