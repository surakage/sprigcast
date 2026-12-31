"""Co-Stream (user 2026-12-11, from viewer VoodooLilo's idea): one bloom for two people streaming together.

    "If you have 2 people on 1 stream can you do 2 cams and 2 screens in 1 stream"
    "...two webcams on one pc, and two mics on one pc, one streaming from the computer gaming off it while the
    other gaming from a console through a capture card"

Two ways the partner can be there:
- "here": on this PC. Their camera and mic are this PC's second camera and mic; their screen is a capture card
  (a console), yours is your game or screen capture.
- "link": joining from their own computer by the guest link (app/guest.py): their camera, mic and (if they
  share it) their screen come over one call, as two leaves cut from one page.

The bloom: both screens along the top, both cameras below them with name plates, chat between the cameras, and
the usual Alerts and Socials sprigs, all ordinary leaves and sprigs to move or restyle. What isn't there yet (no
second camera picked, no screen capture) gets a labelled spot to fill, like Get started's layouts.

    bloom = costream.make_bloom(collection, "here", camera=("Logitech C920", path), mic="Mic 2",
                                capture=("Elgato HD60 X", path))
    bloom = costream.make_bloom(collection, "link", session=guest.new_link())
"""

from __future__ import annotations

from typing import Any

from sprigcast.app import starter_templates as st
from sprigcast.core.edit import cover
from sprigcast.core.scene import NESTED_FOLDER, PART_KIND, Scene, SceneCollection, SceneItem, SourceConfig

NAME = "Co-Stream"
PARTNERS = ("here", "link")
SCREEN_KINDS = ("game_capture", "display_capture", "window_capture")

Box = tuple[float, float, float, float]  # shares of the canvas
# Landscape, both screens on top and both cameras under them (Petal/Bramble mockup, costream/co-stream-mockup.png)
SCREEN_1: Box = (0.01, 0.02, 0.485, 0.485)
SCREEN_2: Box = (0.505, 0.02, 0.485, 0.485)
CAMERA_1: Box = (0.05, 0.53, 0.33, 0.33)
CAMERA_2: Box = (0.62, 0.53, 0.33, 0.33)
PLATE_1: Box = (0.05, 0.87, 0.33, 0.07)
PLATE_2: Box = (0.62, 0.87, 0.33, 0.07)
CHAT: Box = (0.395, 0.645, 0.21, 0.245)
SOCIALS: Box = (0.395, 0.905, 0.21, 0.05)
ALERTS: Box = (0.395, 0.53, 0.21, 0.105)  # between the cameras: never over gameplay (layout rule)


class CoStreamError(Exception):
    """Words for the streamer: why the bloom wasn't made."""


def _px(box: Box, canvas) -> tuple[float, float, float, float]:
    return box[0] * canvas.width, box[1] * canvas.height, box[2] * canvas.width, box[3] * canvas.height


def _fill_item(source_id: str, size: tuple[int, int], box_px) -> SceneItem:
    """A leaf cut to fill its box (cameras: no bars)."""
    crop, scale = cover(size, (round(box_px[2]), round(box_px[3])))
    return SceneItem(source=source_id, x=box_px[0], y=box_px[1], crop=crop, scale=scale)


def _fit_item(source_id: str, size: tuple[int, int], box_px) -> SceneItem:
    """A leaf fitted whole in its box (screens: nothing of the game cut off)."""
    x, y, scale = st.fit(size, box_px)
    return SceneItem(source=source_id, x=x, y=y, scale=scale)


def _size(config: SourceConfig, default=(1280, 720)) -> tuple[int, int]:
    s = config.settings or {}
    try:
        w, h = int(s.get("width") or 0), int(s.get("height") or 0)
    except (TypeError, ValueError):
        w = h = 0
    return (w, h) if w > 0 and h > 0 else default


def _is_card(config: SourceConfig) -> bool:
    from sprigcast.sources.camera import is_capture_card

    return config.kind == "camera" and is_capture_card(str((config.settings or {}).get("name", "")))


def your_camera(collection: SceneCollection) -> SourceConfig | None:
    return next((c for c in collection.sources if c.kind == "camera" and not _is_card(c)), None)


def your_screen(collection: SceneCollection) -> SourceConfig | None:
    for kind in SCREEN_KINDS:
        found = next((c for c in collection.sources if c.kind == kind), None)
        if found is not None:
            return found
    return None


def _camera(collection: SceneCollection, device: tuple[str, str] | None, name: str) -> SourceConfig | None:
    """The camera leaf for this device: the one already made for it, else a new one."""
    if not device:
        return None
    dev_name, path = device
    have = next((c for c in collection.sources if c.kind == "camera"
                 and (c.settings or {}).get("name") == dev_name and (c.settings or {}).get("path", path) == path), None)
    if have is not None:
        return have
    config = SourceConfig(id=collection.new_id("camera"), kind="camera", name=name,
                          settings={"name": dev_name, "path": path, "width": 1280, "height": 720, "fps": 30})
    collection.sources.append(config)
    return config


def _mic(collection: SceneCollection, device: str | None) -> SourceConfig | None:
    """The partner's mic: its own strip in Sound (one already made for that device is kept)."""
    if not device:
        return None
    have = next((c for c in collection.sources if c.kind == "audio_input"
                 and str((c.settings or {}).get("device", "default")) == device), None)
    if have is not None:
        return have
    config = SourceConfig(id=collection.new_id("mic"), kind="audio_input", name="Partner Mic",
                          settings={"device": device, "volume_db": 0.0, "muted": False})
    collection.sources.append(config)
    return config


class _Plates:
    def __init__(self, builder: st._Builder, canvas):
        self.b, self.canvas = builder, canvas

    def spot(self, label: str, box: Box) -> list[SceneItem]:
        """A labelled spot to fill later (no camera or screen for it yet)."""
        x, y, w, h = _px(box, self.canvas)
        k = self.b.k
        item = self.b._color(f"{label} Spot", st.PLACEHOLDER, w, h, x, y)
        words = self.b._text(f"{label} Label", label, 40 * k, (x + 24 * k, y, w - 48 * k, h), st.TEXT_SOFT,
                             centre=True)
        return [item, words]

    def plate(self, who: str, text: str, box: Box) -> list[SceneItem]:
        x, y, w, h = _px(box, self.canvas)
        k = self.b.k
        return [self.b._color(f"{who} Name Plate", st.BAR, w, h, x, y),
                self.b._color(f"{who} Name Accent", st.ACCENT, 8 * k, h, x, y),
                self.b._text(f"{who} Name", text, 34 * k, (x + 24 * k, y, w - 40 * k, h))]


def make_bloom(collection: SceneCollection, partner: str, *, camera: tuple[str, str] | None = None,
               mic: str | None = None, capture: tuple[str, str] | None = None, session=None,
               you: str = "You", them: str = "Partner") -> Scene:
    """Make the Co-Stream bloom on the main canvas and return it (not switched to). camera, capture: the partner's
    (device name, path) on this PC; mic: the partner's input device name ("here" only). session: the guest link
    ("link" only; its leaves are added here). Raises CoStreamError with words for the streamer."""
    if partner not in PARTNERS:
        raise CoStreamError("Pick where your partner is: here on this PC, or joining by link.")
    if partner == "link" and session is None:
        raise CoStreamError("No guest link to put in the bloom.")
    canvas = collection.canvas(collection.main_canvas())
    if canvas.height > canvas.width:
        raise CoStreamError("Co-Stream lays two people out side by side: switch to a landscape canvas first.")
    b = st._Builder(collection, canvas, "other", None, (1280, 720), True, None)
    plates = _Plates(b, canvas)
    background = b._source("color", "Background", {"color": "#16241dff", "width": canvas.width,
                                                   "height": canvas.height})
    items = [SceneItem(source=background.id)]

    # Your screen (left) and camera (under it)
    screen = your_screen(collection)
    items += [_fit_item(screen.id, _size(screen, (canvas.width, canvas.height)), _px(SCREEN_1, canvas))] \
        if screen is not None else plates.spot("Your Screen", SCREEN_1)
    cam = your_camera(collection)
    items += [_fill_item(cam.id, _size(cam), _px(CAMERA_1, canvas))] if cam is not None \
        else plates.spot("Your Camera", CAMERA_1)

    # Your partner's (right)
    if partner == "here":
        card = _camera(collection, capture, "Console") if capture else next(
            (c for c in collection.sources if _is_card(c)), None)
        items += [_fit_item(card.id, _size(card, (1920, 1080)), _px(SCREEN_2, canvas))] if card is not None \
            else plates.spot("Partner Screen", SCREEN_2)
        theirs = _camera(collection, camera, "Partner Camera")
        if theirs is not None and cam is not None and theirs.id == cam.id:
            raise CoStreamError("That's your own camera: pick your partner's camera.")
        items += [_fill_item(theirs.id, _size(theirs), _px(CAMERA_2, canvas))] if theirs is not None \
            else plates.spot("Partner Camera", CAMERA_2)
        _mic(collection, mic)
    else:
        from sprigcast.app import guest

        guest_items, _with_leaf = guest.co_stream_items(collection, session, _px(CAMERA_2, canvas),
                                                     _px(SCREEN_2, canvas), them)
        items += guest_items

    items += plates.plate("Your", you, PLATE_1) + plates.plate("Partner", them, PLATE_2)
    # The usual extras, as shared sprigs (the same ones Get started's blooms use)
    items += [b.place("Chat Box", CHAT, canvas), b.place("Socials Bar", SOCIALS, canvas),
              b.place("Alerts", ALERTS, canvas)]

    nested = next((f for f in collection.part_folders() if f.name == NESTED_FOLDER), None) \
        or collection.add_folder(canvas.id, NESTED_FOLDER, holds="part")
    name = _free_name(collection, canvas.id)
    sprig = Scene(id=collection.new_id("part"), name=name, canvas=canvas.id, kind="part", folder=nested.id,
                  items=items)
    collection.scenes.append(sprig)
    placement = b._source(PART_KIND, name, {"scene": sprig.id})
    folder = next((f for f in collection.folders_for(canvas.id) if f.name == "Main Scenes"), None) \
        or collection.add_folder(canvas.id, "Main Scenes")
    bloom = Scene(id=collection.new_id("scene"), name=name, canvas=canvas.id, folder=folder.id,
                  items=[SceneItem(source=placement.id)])
    collection.scenes.append(bloom)
    return bloom


def _free_name(collection: SceneCollection, canvas_id: str) -> str:
    taken = {s.name for s in collection.scenes if s.canvas == canvas_id}
    if NAME not in taken:
        return NAME
    n = 2
    while f"{NAME} {n}" in taken:
        n += 1
    return f"{NAME} {n}"

