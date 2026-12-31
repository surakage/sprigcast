"""Show templates: the blooms Get started makes come laid out for the show, so nobody builds from scratch.

(user 2026-12-04 "make sure the blooms that are created have the sprigs and leaves setup as placeholders ... the
correct names for blooms, proper nested sprigs ... and placements on blooms are set"; "get started should be a
quick setup so they dont have to build from scratch")

Built the way stream designers lay a show out (Elgato's Stream Design 101, OBS's scene guide, StreamYard and
Riverside layouts, Restream's lower thirds): a Starting Soon / Be Right Back / Ending screen, a "talking" bloom
with the camera filling the screen and chat on the side, a game or screen bloom with the camera in a corner, a
side-by-side bloom for two people (podcasts, casters), and lower thirds for names and topics.

    Bloom "Podcast"                      (Main Scenes: what you switch to)
      └ sprig "Podcast"                  (Nested Blooms: the bloom's own sprig, where its parts are edited)
          ├ Background                   leaf
          ├ Webcam  (left half)          shared sprig ┐
          ├ Guest   (right half)         shared sprig │ Shared Sprigs: made once, placed in every bloom that
          ├ Lower Third (bottom)         shared sprig │ uses them, so restyling one changes them all
          └ Socials Bar · Alerts         shared sprig ┘

Each shared sprig holds its own leaves (a frame and the camera, a bar and its words...), laid out from the top
left of its canvas; every placement crops it to that size and fits it into its spot. Spots are shares of the
canvas, so 720p and 1080p look the same, and portrait spots keep clear of where TikTok, Shorts and Reels draw
their buttons and captions. What only a live show needs (chat, alerts) is left out of a recording-only setup,
and the chat box only comes when a place with chat in SprigCast (Twitch, YouTube, Kick) was picked.

Plain data in, data out: `LAYOUTS` also draws the little previews in Get started (`preview_boxes`).
"""

from __future__ import annotations

from dataclasses import dataclass

from sprigcast.core.edit import cover
from sprigcast.core.scene import NESTED_FOLDER, PART_KIND, Scene, SceneCollection, SceneItem, SourceConfig

Box = tuple[float, float, float, float]  # x, y, width, height as shares of the canvas

CHAT_PLACES = {"twitch", "youtube", "kick"}  # places whose chat SprigCast shows (TikTok chat was taken out)
ACCENT = "#2fae6bff"  # the frame round a camera: SprigCast green, easy to restyle in the Webcam sprig
BAR = "#0e1311d9"  # bars behind words: dark and a little see-through
PLACEHOLDER = "#24332cff"  # where something of yours goes (a guest's window, a camera not picked yet)
TEXT_LIGHT = "#ffffffff"
TEXT_SOFT = "#bfe9d0ff"

# Each shared sprig's size at 1920 wide (grown or shrunk with the canvas).
PIECES: dict[str, tuple[int, int]] = {
    "Webcam": (960, 540),
    "Guest": (960, 540),
    "Chat Box": (420, 600),
    "Alerts": (720, 200),
    "Socials Bar": (640, 64),
    "Lower Third": (760, 128),
    "Now Playing": (560, 84),
    "Scoreboard": (720, 92),
    "Topic Bar": (760, 72),
}
LIVE_ONLY = {"Chat Box", "Alerts"}  # nobody chats or follows during a recording


@dataclass(frozen=True)
class Spot:
    piece: str
    land: Box | None  # where it sits on a landscape canvas (None: not on this shape)
    port: Box | None  # and on a portrait one


@dataclass(frozen=True)
class Layout:
    fill: str  # what fills the bloom: "title" (words and the sloth), "camera", "game" or "duo" (two people)
    spots: tuple[Spot, ...]
    game_port: Box = (0.0, 0.40, 1.0, 0.60)  # portrait: where the game sits under the camera band


# Common spots (landscape, portrait). Portrait keeps out of the top bar (above 11%), the side buttons (right
# edge, middle) and the captions (below 78%) that TikTok, Shorts and Reels draw (app/safe_zones.py).
SOCIALS = Spot("Socials Bar", (0.014, 0.905, 0.34, 0.07), (0.04, 0.745, 0.6, 0.032))
SOCIALS_TITLE = Spot("Socials Bar", (0.014, 0.905, 0.34, 0.07), (0.08, 0.5, 0.6, 0.032))  # under the title
ALERTS_TOP = Spot("Alerts", (0.3, 0.03, 0.4, 0.17), (0.1, 0.125, 0.8, 0.1))
ALERTS_GAME = Spot("Alerts", (0.3, 0.03, 0.4, 0.17), (0.1, 0.42, 0.8, 0.09))  # over the game, under the camera
CHAT_SIDE = Spot("Chat Box", (0.765, 0.07, 0.22, 0.6), (0.04, 0.38, 0.46, 0.26))
WEBCAM_CORNER = Spot("Webcam", (0.736, 0.725, 0.25, 0.25), (0.0, 0.11, 1.0, 0.29))
NAMES = Spot("Lower Third", (0.014, 0.75, 0.4, 0.13), (0.04, 0.655, 0.8, 0.06))

TITLE = Layout("title", (SOCIALS_TITLE, ALERTS_TOP))
TITLE_END = Layout("title", (SOCIALS_TITLE,))
TALK = Layout("camera", (CHAT_SIDE, ALERTS_TOP, SOCIALS))
GAME = Layout("game", (WEBCAM_CORNER, ALERTS_GAME))

# Layouts by bloom (the starter's own names: "Just Chatting" is the camera bloom, "Gaming" the screen one),
# with a show's own take where it has one.
LAYOUTS: dict[str, Layout] = {
    "Starting soon": TITLE,
    "Be right back": TITLE,
    "Ending": TITLE_END,
    "Just Chatting": TALK,
    "Gaming": GAME,
    # Music: what's playing, bottom left above the socials
    "music/Just Chatting": Layout("camera", (CHAT_SIDE, ALERTS_TOP, SOCIALS,
                                             Spot("Now Playing", (0.014, 0.81, 0.29, 0.08), (0.04, 0.66, 0.7, 0.045)))),
    # Podcasts and casters: two people side by side (stacked on a phone), names in a lower third
    "podcasts/Just Chatting": Layout("duo", (
        Spot("Webcam", (0.02, 0.15, 0.47, 0.6), (0.0, 0.11, 1.0, 0.31)),
        Spot("Guest", (0.51, 0.15, 0.47, 0.6), (0.0, 0.43, 1.0, 0.31)),
        Spot("Lower Third", (0.3, 0.775, 0.4, 0.11), None),
        Spot("Alerts", (0.3, 0.015, 0.4, 0.12), None),
        SOCIALS)),
    "esports/Just Chatting": Layout("duo", (
        Spot("Webcam", (0.02, 0.15, 0.47, 0.6), (0.0, 0.11, 1.0, 0.31)),
        Spot("Guest", (0.51, 0.15, 0.47, 0.6), (0.0, 0.43, 1.0, 0.31)),
        Spot("Lower Third", (0.3, 0.775, 0.4, 0.11), None),
        Spot("Alerts", (0.3, 0.015, 0.4, 0.12), None),
        SOCIALS)),
    # Esports and sports: the score along the top, alerts in the top right instead
    "esports/Gaming": Layout("game", (WEBCAM_CORNER, Spot("Scoreboard", (0.31, 0.02, 0.38, 0.085),
                                                          (0.06, 0.415, 0.88, 0.06)),
                                      Spot("Alerts", (0.735, 0.03, 0.25, 0.14), None))),
    "sports/Gaming": Layout("game", (WEBCAM_CORNER, Spot("Scoreboard", (0.31, 0.02, 0.38, 0.085),
                                                         (0.06, 0.415, 0.88, 0.06)),
                                     Spot("Alerts", (0.735, 0.03, 0.25, 0.14), None))),
    "sports/Just Chatting": Layout("camera", (CHAT_SIDE, ALERTS_TOP, SOCIALS,
                                              NAMES)),
    # Tutorials: what today's lesson is, bottom left of the screen; the intro names you
    "tutorials/Gaming": Layout("game", (WEBCAM_CORNER, ALERTS_GAME,
                                        Spot("Topic Bar", (0.014, 0.9, 0.4, 0.07), None))),
    "tutorials/Just Chatting": Layout("camera", (CHAT_SIDE, ALERTS_TOP, SOCIALS,
                                                 NAMES)),
    "other/Gaming": Layout("game", (WEBCAM_CORNER, ALERTS_GAME, Spot("Topic Bar", (0.014, 0.9, 0.4, 0.07), None))),
}

# The words a sprig starts with, by show (yours to change in the sprig).
LOWER_THIRD = {"podcasts": ("Your Podcast", "Episode: Today's Topic"),
               "esports": ("Caster Names", "Team A vs Team B"),
               "tutorials": ("Your Name", "Today: What You'll Learn"),
               "sports": ("Your Name", "Talking: Today's Game")}
GUEST = {"esports": "Co-Caster", "podcasts": "Guest"}


def layout_for(bloom: str, show: str) -> Layout:
    return LAYOUTS.get(f"{show}/{bloom}") or LAYOUTS.get(bloom, TALK)


def wanted(piece: str, live: bool, places: list[str] | None) -> bool:
    """Chat and alerts only on a live show; the chat box only with a place whose chat SprigCast shows."""
    if piece in LIVE_ONLY and not live:
        return False
    if piece == "Chat Box" and places is not None and not CHAT_PLACES & set(places):
        return False
    return True


def preview_boxes(bloom: str, show: str, live: bool = True, places: list[str] | None = None,
                  portrait: bool = False) -> tuple[str, list[tuple[str, Box]]]:
    """(what fills it, [(piece, box)...]) for drawing a little picture of a bloom's layout."""
    layout = layout_for(bloom, show)
    spots = [(s.piece, s.port if portrait else s.land) for s in layout.spots if wanted(s.piece, live, places)]
    return layout.fill, [(p, b) for p, b in spots if b is not None]


# Building ---------------------------------------------------------------------------------------------------

def fit(size: tuple[float, float], box: tuple[float, float, float, float]) -> tuple[float, float, float]:
    """(x, y, scale) that fit `size` inside `box` (canvas pixels), centred in it."""
    bx, by, bw, bh = box
    scale = min(bw / max(1.0, size[0]), bh / max(1.0, size[1]))
    return bx + (bw - size[0] * scale) / 2, by + (bh - size[1] * scale) / 2, scale


def text_size(settings: dict) -> tuple[int, int]:
    """How big SprigCast draws these words (a guess from the size when that can't be measured here)."""
    try:
        from sprigcast.sources.text import TextSource

        w, h = TextSource("size", dict(settings)).size
        if w > 0 and h > 0:
            return w, h
    except Exception:  # noqa: BLE001
        pass
    size = int(settings.get("size", 72))
    return int(len(str(settings.get("text", ""))) * size * 0.55), int(size * 1.3)


class _Builder:
    def __init__(self, collection: SceneCollection, main, show: str, camera: SourceConfig | None,
                 camera_size: tuple[int, int], live: bool, places: list[str] | None):
        self.c, self.main, self.show = collection, main, show
        self.camera, self.camera_size = camera, camera_size
        self.live, self.places = live, places
        self.k = main.width / 1920
        self.pieces: dict[str, Scene] = {}
        self.shared = None

    def _source(self, kind: str, name: str, settings: dict) -> SourceConfig:
        config = SourceConfig(id=self.c.new_id(kind if kind != PART_KIND else "part-src"), kind=kind, name=name,
                              settings=settings)
        self.c.sources.append(config)
        return config

    def _color(self, name: str, color: str, w: float, h: float, x: float = 0, y: float = 0) -> SceneItem:
        src = self._source("color", name, {"color": color, "width": max(2, round(w)), "height": max(2, round(h))})
        return SceneItem(source=src.id, x=x, y=y)

    def _text(self, name: str, text: str, px: float, box: Box, color: str = TEXT_LIGHT, bold: bool = True,
              centre: bool = False, right: bool = False) -> SceneItem:
        """Words fitted into `box` (piece pixels), left or centred, and never bigger than their size."""
        settings = {"text": text, "size": max(12, round(px)), "color": color, "bold": bold}
        src = self._source("text", name, settings)
        w, h = text_size(settings)
        bx, by, bw, bh = box
        scale = min(1.0, bw / max(1, w), bh / max(1, h))
        x = bx + (bw - w * scale) / 2 if centre else bx + bw - w * scale if right else bx
        return SceneItem(source=src.id, x=x, y=by + (bh - h * scale) / 2, scale=scale)

    def piece(self, name: str) -> Scene:
        """A shared sprig, made the first time a bloom needs it."""
        if name in self.pieces:
            return self.pieces[name]
        if self.shared is None:
            self.shared = next((f for f in self.c.part_folders() if f.name == "Shared Sprigs"), None) \
                or self.c.add_folder(self.main.id, "Shared Sprigs", holds="part")
        k = self.k
        w, h = (v * k for v in PIECES[name])
        items: list[SceneItem] = []
        if name == "Webcam":
            edge = 8 * k
            items.append(self._color("Camera Frame", ACCENT, w, h))
            if self.camera is not None:
                crop, scale = cover(self.camera_size, (round(w - 2 * edge), round(h - 2 * edge)))
                items.append(SceneItem(source=self.camera.id, x=edge, y=edge, crop=crop, scale=scale))
            else:
                items.append(self._color("Camera Spot", PLACEHOLDER, w - 2 * edge, h - 2 * edge, edge, edge))
                items.append(self._text("Camera Label", "Your Camera", 56 * k, (0, 0, w, h), TEXT_SOFT, centre=True))
        elif name == "Guest":
            items.append(self._color("Guest Spot", PLACEHOLDER, w, h))
            who = GUEST.get(self.show, "Guest")
            items.append(self._text("Guest Label", f"{who}: Add Your Call Window", 44 * k, (40 * k, 0, w - 80 * k, h),
                                    TEXT_SOFT, centre=True))
        elif name == "Chat Box":
            chat = self._source("chat", "Chat", {"width": round(w), "height": round(h)})
            items.append(SceneItem(source=chat.id))
        elif name == "Alerts":
            # A spot to paste your alerts page into (Streamlabs, StreamElements...): no page is opened until then,
            # so nothing runs for it
            items.append(self._color("Alerts Spot", "#2fae6b33", w, h))
            items.append(self._text("Alerts Label", "Alerts: Add Your Alerts Link", 40 * k, (24 * k, 0, w - 48 * k, h),
                                    TEXT_SOFT, centre=True))
        elif name == "Socials Bar":
            items.append(self._color("Socials Bar", BAR, w, h))
            items.append(self._text("Socials", "@yourname", 34 * k, (24 * k, 0, w - 48 * k, h)))
        elif name == "Lower Third":
            top, bottom = LOWER_THIRD.get(self.show, ("Your Name", "Today's Topic"))
            items.append(self._color("Lower Third Bar", BAR, w, h))
            items.append(self._color("Lower Third Accent", ACCENT, 10 * k, h))
            items.append(self._text("Name", top, 44 * k, (34 * k, 10 * k, w - 60 * k, h * 0.5)))
            items.append(self._text("Topic", bottom, 30 * k, (34 * k, h * 0.52, w - 60 * k, h * 0.4), TEXT_SOFT,
                                    bold=False))
        elif name == "Now Playing":
            items.append(self._color("Now Playing Bar", BAR, w, h))
            items.append(self._text("Song", "♪  Song Title · Artist", 34 * k, (24 * k, 0, w - 48 * k, h)))
        elif name == "Scoreboard":
            items.append(self._color("Scoreboard Bar", BAR, w, h))
            items.append(self._text("Team A", "Team A", 36 * k, (24 * k, 0, w * 0.36, h)))
            items.append(self._text("Score", "0 – 0", 44 * k, (w * 0.4, 0, w * 0.2, h), centre=True))
            items.append(self._text("Team B", "Team B", 36 * k, (w * 0.62, 0, w * 0.38 - 24 * k, h), right=True))
        elif name == "Topic Bar":
            items.append(self._color("Topic Bar", BAR, w, h))
            items.append(self._color("Topic Accent", ACCENT, 10 * k, h))
            items.append(self._text("Topic", "Today: Your Topic", 34 * k, (34 * k, 0, w - 60 * k, h)))
        part = Scene(id=self.c.new_id("part"), name=name, canvas=self.main.id, kind="part", folder=self.shared.id,
                     items=items)
        self.c.scenes.append(part)
        self.pieces[name] = part
        return part

    def place(self, name: str, box: Box, canvas) -> SceneItem:
        """A placement of a shared sprig, cropped to what it holds and fitted into the spot."""
        part = self.piece(name)
        w, h = (v * self.k for v in PIECES[name])
        placement = self._source(PART_KIND, name, {"scene": part.id})
        pw, ph = self.main.width, self.main.height  # its canvas: what the placement is cropped from
        right, bottom = max(0, int(pw - w)), max(0, int(ph - h))
        x, y, scale = fit((pw - right, ph - bottom), (box[0] * canvas.width, box[1] * canvas.height,
                                                       box[2] * canvas.width, box[3] * canvas.height))
        return SceneItem(source=placement.id, x=x, y=y, scale=scale, crop=(0, 0, right, bottom))

    def spots(self, bloom: str, canvas) -> list[SceneItem]:
        portrait = canvas.height > canvas.width
        _fill, boxes = preview_boxes(bloom, self.show, self.live, self.places, portrait)
        return [self.place(piece, box, canvas) for piece, box in boxes]


def build_show(collection: SceneCollection, choice, canvases, main, camera_src: SourceConfig | None,
               fills, title_items) -> list[str]:
    """Make the blooms for `choice.show` on each canvas; returns their ids, the main canvas's first.

    `fills(name, canvas, box)` gives the game or screen leaf for a box (canvas pixels), or None;
    `title_items(name, canvas)` the words and sloth of a Starting Soon / Be Right Back / Ending screen."""
    cam_size = (int(choice.camera.get("width", 1280)), int(choice.camera.get("height", 720))) \
        if choice.camera else (1280, 720)
    b = _Builder(collection, main, choice.show, camera_src, cam_size, choice.live, choice.places)
    nested = next((f for f in collection.part_folders() if f.name == NESTED_FOLDER), None) \
        or collection.add_folder(main.id, NESTED_FOLDER, holds="part")
    made: list[str] = []
    sprigs: dict[str, Scene] = {}  # bloom -> its own sprig (main shape)
    first_ids: dict[str, str] = {}
    for canvas in canvases:
        folder = next((f for f in collection.folders_for(canvas.id) if f.name == "Main Scenes"), None) \
            or collection.add_folder(canvas.id, "Main Scenes")
        folder.live = True
        background = b._source("color", "Background", {"color": "#16241dff", "width": canvas.width,
                                                       "height": canvas.height})
        portrait = canvas.height > canvas.width
        for name in choice.blooms:
            layout = layout_for(name, choice.show)
            items = [SceneItem(source=background.id)]
            if layout.fill == "camera" and camera_src is not None:
                crop, scale = cover(cam_size, (canvas.width, canvas.height))
                items.append(SceneItem(source=camera_src.id, crop=crop, scale=scale))
            elif layout.fill == "camera":  # no camera picked: the Webcam sprig's placeholder, full size
                items.append(b.place("Webcam", (0, 0, 1, 1), canvas))
            elif layout.fill == "game":
                box = layout.game_port if portrait else (0, 0, 1, 1)
                leaf = fills(name, canvas, (box[0] * canvas.width, box[1] * canvas.height,
                                            box[2] * canvas.width, box[3] * canvas.height))
                if leaf is not None:
                    items.append(leaf)
            elif layout.fill == "title":
                items += title_items(name, canvas)
            items += b.spots(name, canvas)
            shown = choice.names.get(name) or name
            main_sprig = sprigs.get(name)
            if main_sprig is None:
                sprig = Scene(id=collection.new_id("part"), name=shown, canvas=canvas.id, kind="part",
                              folder=nested.id, items=items)
                sprigs[name] = sprig
            else:  # the same sprig's layout for this shape
                sprig = Scene(id=collection.new_id(f"{main_sprig.id}-{canvas.id}"), name=main_sprig.name,
                              canvas=canvas.id, kind="part", shape_of=main_sprig.id, items=items)
            collection.scenes.append(sprig)
            placement = b._source(PART_KIND, shown, {"scene": (main_sprig or sprig).id})
            label = shown if canvas is main else f"{shown} (vertical)"
            scene = Scene(id=collection.new_id("scene"), name=label, canvas=canvas.id, folder=folder.id,
                          items=[SceneItem(source=placement.id)],
                          linked_to=None if canvas is main else first_ids.get(name))
            collection.scenes.append(scene)
            made.append(scene.id)
            if canvas is main:
                first_ids[name] = scene.id
        first = next((s for s in collection.scenes if s.id in made and s.canvas == canvas.id), None)
        if first is not None:
            collection.active_scenes[canvas.id] = first.id
    return made
